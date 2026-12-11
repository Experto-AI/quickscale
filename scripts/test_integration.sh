#!/usr/bin/env bash
# Run integration tests (module suites requiring PostgreSQL) in the repository.
# The provisioning helper owns the PostgreSQL 18 lifecycle for local runs.
# See scripts/test_isolation_conformance.sh for the restricted role pattern.
#
# NOTE: This script runs module integration tests only.
# @pytest.mark.e2e tests are explicitly excluded (they belong under test_e2e.sh).
# Unit tests (core + CLI) are run via scripts/test_unit.sh.
# E2E tests are run via scripts/test_e2e.sh.
#
# Per-module pytest-xdist worker counts are declared in
# scripts/integration_workers.toml; a module not listed there runs one worker.
#
# Prerequisites:
#   - provision_ci_postgres.sh has supplied a validated lifecycle lease
#   - Poetry installed, dependencies installed

set -e

SCRIPT_DIR="$(cd -- "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
VENV_BIN="$REPO_ROOT/.venv/bin"
# shellcheck source=./_python_requirement.sh
source "$REPO_ROOT/scripts/_python_requirement.sh"
# shellcheck source=./_qs_jobs.sh
source "$REPO_ROOT/scripts/_qs_jobs.sh"
REQUIRED_PYTHON_VERSION="$(quickscale_min_python_version "$REPO_ROOT")"
POETRY_AVAILABLE=false

SHOW_FULL_OUTPUT=false
# Repository policy is dual-threshold: protect floor quality per file while
# enforcing a 90% overall mean across the maintained test matrix.
COVERAGE_MEAN_THRESHOLD=90
FILE_COVERAGE_THRESHOLD=80

# Local-CI overlap handoff.  When check_ci_locally.sh overlaps the coverage and
# integration stages, the coverage stage's Phase 2 runs the backups suite once
# and leaves its coverage data behind; this runner skips its own backups worker
# and evaluates that single run for the module mean and the per-file floor.
BACKUPS_COVERAGE_HANDOFF_DIR="${_QS_BACKUPS_COVERAGE_DIR:-}"
BACKUPS_COVERAGE_HANDOFF=false
BACKUPS_COVERAGE_HANDOFF_TIMEOUT="${_QS_BACKUPS_COVERAGE_HANDOFF_TIMEOUT:-1800}"
if [ -n "$BACKUPS_COVERAGE_HANDOFF_DIR" ]; then
  BACKUPS_COVERAGE_HANDOFF=true
fi

# ---------------------------------------------------------------------------
# Known-failure quarantine for known integration-gate failures
# ---------------------------------------------------------------------------
# Each entry maps a module name to its owning ticket. When a module is
# quarantined, its test failures are excluded from the exit code and its
# coverage is excluded from the overall mean. Remove the entry when the
# owning ticket lands. Entries are removed independently as each owning
# ticket completes — not held for a single simultaneous closeout.
declare -A QUARANTINE_TICKETS

is_quarantined() {
  local mod_name="$1"
  [[ -n "${QUARANTINE_TICKETS[$mod_name]+exists}" ]]
}

get_quarantine_ticket() {
  local mod_name="$1"
  if [[ -n "${QUARANTINE_TICKETS[$mod_name]+exists}" ]]; then
    printf '%s\n' "${QUARANTINE_TICKETS[$mod_name]}"
  fi
}

PYTEST_EXTRA_ARGS=()
COVERAGE_RESULTS_FILE="$(mktemp)"

cleanup_temp_files() {
  rm -f "$COVERAGE_RESULTS_FILE"
  if [ -n "${WORKER_TEMP_DIR:-}" ] && [ -d "$WORKER_TEMP_DIR" ]; then
    rm -rf "$WORKER_TEMP_DIR"
  fi
}

trap cleanup_temp_files EXIT

# INT/TERM/HUP signal cleanup: terminate worker subprocess trees,
# reap workers, then clean temp files.  The EXIT trap handles the common
# cleanup path; these signal traps add worker-tree termination before exit.
trap '_handle_worker_signal TERM 143' TERM
trap '_handle_worker_signal INT 130' INT
trap '_handle_worker_signal HUP 129' HUP

if command -v poetry >/dev/null 2>&1; then
  POETRY_AVAILABLE=true
fi

get_repo_venv_python() {
  if [ -x "$VENV_BIN/python" ]; then
    printf '%s\n' "$VENV_BIN/python"
    return 0
  fi

  echo "❌ The repo-local .venv is incomplete: $VENV_BIN/python is missing or not executable." >&2
  echo "   This usually means the project was moved or copied without its virtualenv interpreter files." >&2

  local compatible_python
  compatible_python="$(quickscale_find_compatible_python "$REPO_ROOT" || true)"
  if [ -n "$compatible_python" ]; then
    echo "   Run ./scripts/bootstrap.sh to recreate .venv with $compatible_python." >&2
  else
    echo "   Install Python ${REQUIRED_PYTHON_VERSION}+ and then run ./scripts/bootstrap.sh to recreate .venv." >&2
  fi

  return 1
}

run_repo_tool() {
  local tool_name="$1"
  shift

  if [ "$POETRY_AVAILABLE" = true ]; then
    poetry run "$tool_name" "$@"
    return
  fi

  local venv_python
  venv_python="$(get_repo_venv_python)" || return 1
  "$venv_python" -m "$tool_name" "$@"
}

run_repo_python() {
  if [ "$POETRY_AVAILABLE" = true ]; then
    poetry run python "$@"
    return
  fi

  local venv_python
  venv_python="$(get_repo_venv_python)" || return 1
  "$venv_python" "$@"
}

run_with_pythonpath() {
  local pythonpath="$1"
  shift
  local original_pythonpath="${PYTHONPATH-}"

  export PYTHONPATH="$pythonpath"
  "$@"
  local command_exit=$?

  if [ -n "$original_pythonpath" ]; then
    export PYTHONPATH="$original_pythonpath"
  else
    unset PYTHONPATH
  fi

  return $command_exit
}

cd "$REPO_ROOT"

# SA-track3-ergonomics — _QS_TEST_MODULE scopes the run to one module suite.
# Validated the same way the `test`/`lint`/`typecheck` Make targets validate
# MODULE: an unknown module fails fast instead of silently running nothing
# (or, before this fix, silently running every module).
if [ -n "${_QS_TEST_MODULE:-}" ] && [ ! -d "quickscale_modules/${_QS_TEST_MODULE}" ]; then
  echo "Error: MODULE=${_QS_TEST_MODULE} does not exist." >&2
  exit 1
fi

persist_module_coverage_xml() {
  local stage_name="$1"
  local coverage_xml="$2"
  local mod_name=""

  case "$stage_name" in
    module\ *)
      mod_name="${stage_name#module }"
      ;;
    *)
      return 0
      ;;
  esac

  # The report root is overridable for hermetic controls; the default is the
  # module tree. A missing or empty report carries no evidence; never publish an
  # empty file over an existing report.
  local report_root="${_QS_COVERAGE_REPORT_DIR:-quickscale_modules}"
  local target_path="${report_root}/${mod_name}/coverage.xml"
  if [ -n "$target_path" ] && [ -s "$coverage_xml" ]; then
    mkdir -p "$(dirname "$target_path")"
    cp "$coverage_xml" "$target_path"
  fi
}

show_help() {
  echo "Usage: $0 [OPTIONS] [-- <pytest-args>]"
  echo ""
  echo "Options:"
  echo "  --full            Show full pytest output (per-file lines + coverage details)"
  echo "  --verbose, -v     Alias for --full"
  echo "  --help, -h        Show this help message"
  echo ""
  echo "Environment:"
  echo "  _QS_TEST_MODULE        Limit the run to quickscale_modules/<name>. Skips the"
  echo "                        cross-module coverage-mean gate (a single module's"
  echo "                        coverage is not representative of the repo mean);"
  echo "                        an unfocused run keeps the per-file 80% floor; a"
  echo "                        focused K=/ARGS= run disables coverage measurement."
  echo "  _QS_INTEGRATION_JOBS   Concurrency limit for module test workers."
  echo "                        0 or unset = unlimited (all eligible modules run concurrently)."
  echo "                        1 = serial (one module at a time)."
  echo "                        Positive N = at most N workers at once."
  echo "                        Must be a non-negative decimal integer with no leading zeros."
  echo "                        Values exceeding the number of eligible test modules are capped."
  echo "  Worker counts          An unfocused run uses a module's declared pytest-xdist"
  echo "                        count from scripts/integration_workers.toml; every other"
  echo "                        module, and every focused run, defaults to one worker."
  echo ""
  echo "  PYTEST_ADDOPTS         Ignored; pass pytest flags after \`--\`."
  echo ""
  echo "Required environment (PostgreSQL 18):"
  echo "  - A validated lease from provision_ci_postgres.sh"
  echo "  - The helper-emitted QS_*_DB_NAME/USER/HOST/PORT mappings"
  echo "  - Restricted role: LOGIN CREATEDB NOINHERIT NOBYPASSRLS NOSUPERUSER"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --full|--verbose|-v)
      SHOW_FULL_OUTPUT=true
      shift
      ;;
    --help|-h)
      show_help
      exit 0
      ;;
    --)
      shift
      PYTEST_EXTRA_ARGS+=("$@")
      break
      ;;
    *)
      PYTEST_EXTRA_ARGS+=("$1")
      shift
      ;;
  esac
done

COLLECT_ONLY=false
for arg in "${PYTEST_EXTRA_ARGS[@]}"; do
  case "$arg" in
    --version|--help|-h)
      echo "Error: informational pytest flags (--version, --help) are not a test run." >&2
      exit 1
      ;;
    --setup-plan|--setup-only)
      echo "Error: non-executing pytest modes (--setup-plan, --setup-only) are not a test run." >&2
      exit 1
      ;;
    --collect-only|--collectonly|--co)
      COLLECT_ONLY=true
      ;;
  esac
done

# The runner owns the pytest invocation; inherited PYTEST_ADDOPTS could change
# collection, execution or reporting without appearing in the caller's args.
unset PYTEST_ADDOPTS

# Hosted workflows run the restricted helper profile against their PostgreSQL
# service container. Local calls must enter through the repository authority;
# an inherited validation marker is revalidated against the live lease instead
# of being trusted as a standalone credential.
if [[ "${GITHUB_ACTIONS:-}" != true ]]; then
  lease_profile="${_QS_POSTGRES_PROFILE:-restricted}"
  [[ "$lease_profile" == restricted || "$lease_profile" == bypassrls ]] || {
    echo "ERROR: unsupported integration PostgreSQL profile: $lease_profile" >&2
    exit 1
  }
  if [[ -z "${_QS_POSTGRES_LEASE_TOKEN:-}" || "${_QS_POSTGRES_LEASE_VALIDATED:-}" != "$_QS_POSTGRES_LEASE_TOKEN" ]]; then
    if [[ "${QS_ALLOW_BYPASSRLS:-0}" == 1 ]]; then
      echo "ERROR: direct BYPASSRLS execution is not allowed; use make test-bypassrls" >&2
      exit 1
    fi
    exec "$REPO_ROOT/scripts/provision_ci_postgres.sh" run \
      --profile restricted -- "$REPO_ROOT/scripts/test_integration.sh" -- "${PYTEST_EXTRA_ARGS[@]}"
  fi
  "$REPO_ROOT/scripts/provision_ci_postgres.sh" validate --profile "$lease_profile"
fi

extract_coverage_percent() {
  local coverage_xml="$1"
  if [ ! -f "$coverage_xml" ]; then
    return 1
  fi

  local line_rate
  line_rate=$(
    awk -F'"' '/<coverage/{for (i = 1; i < NF; i++) {if ($i ~ /line-rate=/) {print $(i+1); exit}}}' \
      "$coverage_xml"
  )

  if [ -z "$line_rate" ]; then
    return 1
  fi

  awk -v rate="$line_rate" 'BEGIN { printf "%.2f", rate * 100 }'
}

extract_low_coverage_lines() {
  local coverage_report="$1"

  # Subset runs cover only part of each file — suppress the per-file gate too.
  if [ "${_QS_SKIP_COVERAGE_GATE:-}" = "1" ]; then
    return 0
  fi

  awk -v threshold="$FILE_COVERAGE_THRESHOLD" '
    /^Name[[:space:]]+Stmts[[:space:]]+Miss[[:space:]]+Cover/ {
      in_report = 1
      next
    }
    !in_report || /^-+/ || $1 == "TOTAL" {
      next
    }
    NF >= 4 {
      cover = $4
      gsub(/%/, "", cover)
      if ((cover + 0) < threshold) {
        print
      }
    }
  ' "$coverage_report"
}

build_module_pythonpath() {
  local module_path="$1"
  local sibling_path=""
  local -a path_entries=("$module_path")

  # Add the repo root so cross-module shared test helpers
  # (e.g. tests_shared.isolation) are importable from every module's tests.
  path_entries+=(".")

  if [ -d "$module_path/src" ]; then
    path_entries+=("$module_path/src")
  fi

  for sibling_path in quickscale_modules/*; do
    if [ "$sibling_path" = "$module_path" ] || [ ! -d "$sibling_path/src" ]; then
      continue
    fi
    path_entries+=("$sibling_path/src")
  done

  local IFS=:
  printf '%s' "${path_entries[*]}"
}

check_overall_mean_coverage() {
  # Subset runs (e.g. `make test-bypassrls`, which runs only `-m bypass_rls`
  # tests) legitimately cover a fraction of each module, so the mean-coverage
  # gate does not apply. Opt out explicitly via _QS_SKIP_COVERAGE_GATE=1.
  if [ "${_QS_SKIP_COVERAGE_GATE:-}" = "1" ]; then
    echo "📊 Coverage gate skipped (_QS_SKIP_COVERAGE_GATE=1 — subset run)."
    return 0
  fi
  # A single-module run (_QS_TEST_MODULE) is one module's coverage, not a
  # cross-module mean — the equal-weight package-mean gate does not apply.
  # The per-file 80% floor (extract_low_coverage_lines) still runs normally.
  if [ -n "${_QS_TEST_MODULE:-}" ]; then
    echo "📊 Coverage-mean gate skipped (_QS_TEST_MODULE=${_QS_TEST_MODULE} — single-module run)."
    return 0
  fi
  if [ ! -s "$COVERAGE_RESULTS_FILE" ]; then
    return 0
  fi

  local overall_mean
  overall_mean="$({
    awk -F'|' '{ sum += $2; count += 1 } END { if (count > 0) printf "%.2f", sum / count }' "$COVERAGE_RESULTS_FILE"
  })"

  echo "📊 Coverage policy summary:"
  awk -F'|' '{ printf "  → %s: %s%%\n", $1, $2 }' "$COVERAGE_RESULTS_FILE"
  echo "  → overall mean: ${overall_mean}% (minimum ${COVERAGE_MEAN_THRESHOLD}%)"

  if awk -v mean="$overall_mean" -v threshold="$COVERAGE_MEAN_THRESHOLD" 'BEGIN { exit (mean + 0 >= threshold ? 0 : 1) }'; then
    return 0
  fi

  echo "  → Overall mean coverage is below ${COVERAGE_MEAN_THRESHOLD}%."
  return 1
}

run_pytest_stage() {
  local stage_name="$1"
  local coverage_target="$2"
  local include_html_report="$3"
  local quarantine_ticket="${4:-}"
  shift 4
  local -a stage_cmd=("$@")

  local coverage_xml
  coverage_xml="$(mktemp)"
  local coverage_report
  coverage_report="$(mktemp)"
  local run_log
  run_log="$(mktemp)"
  local stage_exit=0
  local coverage_policy_exit=0
  local coverage_report_exit=0

  local -a shared_args=(
    --tb=long
    -ra
    -o "addopts="
  )

  if [ "${_QS_SKIP_COVERAGE_GATE:-}" = "1" ]; then
    # Focused/subset diagnostics are not a coverage measurement.
    shared_args+=(--no-cov)
  else
    shared_args+=(
      "--cov=${coverage_target}"
      "--cov-report=xml:${coverage_xml}"
      --cov-fail-under=0
    )
  fi

  if [ "$include_html_report" = true ]; then
    shared_args+=(--cov-report=html)
  fi

  local -a quiet_args=(
    -q
  )

  local -a full_args=(
    --cov-report=term-missing
  )

  local collected=0
  local collect_failed=0
  local collect_unavailable=0
  if [ "${_QS_REQUIRE_TESTS:-}" = "1" ] || [ "${_QS_REQUIRE_ANY_TESTS:-}" = "1" ]; then
    # A focused run must prove it collected a test: pytest can exit 0 before
    # collection (for example an informational invocation). This controlled
    # collect-only pass is the positive evidence: pytest exits 0 only when a
    # test is collected. Caller-owned reporting and collection flags are
    # excluded so they cannot hide or replace the count.
    local -a collect_args=()
    mapfile -t collect_args < <(qs_filter_pytest_args collection "${PYTEST_EXTRA_ARGS[@]}")
    local collect_log
    collect_log="$(mktemp)"
    set +e
    "${stage_cmd[@]}" --collect-only -q "${collect_args[@]}" -o "addopts=" --color=no > "$collect_log" 2>&1
    local collect_exit=$?
    set -e
    if [ "$collect_exit" -eq 0 ] && grep -Eq '^[0-9]+(/[0-9]+)? tests? collected' "$collect_log"; then
      collected=1
    elif [ "$collect_exit" -eq 0 ]; then
      collect_unavailable=1
      if [ -n "${_QS_COLLECT_FAILED_MARKER:-}" ]; then
        : > "$_QS_COLLECT_FAILED_MARKER"
      fi
      echo "  → Focused collection reported no count evidence for ${stage_name}." >&2
    elif [ "$collect_exit" -ne 5 ]; then
      collect_failed=1
      if [ -n "${_QS_COLLECT_FAILED_MARKER:-}" ]; then
        : > "$_QS_COLLECT_FAILED_MARKER"
      fi
      echo "  → Focused collection failed for ${stage_name} (exit ${collect_exit})." >&2
    fi
    rm -f "$collect_log"
  fi

  local -a exec_args=("${PYTEST_EXTRA_ARGS[@]}")
  if [ "${_QS_SKIP_COVERAGE_GATE:-}" = "1" ]; then
    # One focused-coverage policy: the runner owns coverage, so caller coverage
    # flags cannot conflict with the injected --no-cov under warnings-as-errors.
    mapfile -t exec_args < <(qs_filter_pytest_args coverage "${PYTEST_EXTRA_ARGS[@]}")
  fi

  if [ "$SHOW_FULL_OUTPUT" = true ]; then
    set +e
    "${stage_cmd[@]}" "${shared_args[@]}" "${full_args[@]}" "${exec_args[@]}"
    stage_exit=$?
    set -e
  else
    set +e
    "${stage_cmd[@]}" "${shared_args[@]}" "${quiet_args[@]}" "${exec_args[@]}" 2>&1 | tee "$run_log"
    stage_exit=${PIPESTATUS[0]}
    set -e
  fi

  # Subset runs legitimately match zero tests in modules that have none of the
  # selected marker; a single-module focused run needs the collect-only pass's
  # positive evidence. The shared helper owns the exit-5 decision.
  stage_exit="$(qs_subset_exit_status "$stage_exit")"
  if [ "${_QS_REQUIRE_TESTS:-}" = "1" ] && [ "$collected" -eq 0 ]; then
    if [ "$collect_failed" -eq 1 ]; then
      echo "  → Focused collection did not complete for the single-module selection." >&2
    elif [ "$collect_unavailable" -eq 1 ]; then
      echo "  → Focused collection reported no count evidence for the single-module selection." >&2
    else
      echo "  → No test was collected for the focused single-module selection." >&2
    fi
    stage_exit=1
  fi
  if [ "$collected" -gt 0 ] && [ -n "${_QS_TESTS_COLLECTED_MARKER:-}" ]; then
    : > "$_QS_TESTS_COLLECTED_MARKER"
  fi

  local coverage_pct=""
  if [ "${_QS_SKIP_COVERAGE_GATE:-}" != "1" ]; then
    coverage_pct="$(extract_coverage_percent "$coverage_xml" || true)"
    persist_module_coverage_xml "$stage_name" "$coverage_xml"
    if [ -n "$coverage_pct" ] && [ -z "$quarantine_ticket" ]; then
      printf '%s|%s\n' "$stage_name" "$coverage_pct" >> "$COVERAGE_RESULTS_FILE"
    fi

    set +e
    run_repo_tool coverage report -m --fail-under=0 > "$coverage_report"
    coverage_report_exit=$?
    set -e

    if [ $coverage_report_exit -eq 0 ]; then
      local low_coverage_lines
      low_coverage_lines="$(extract_low_coverage_lines "$coverage_report")"
      if [ -n "$low_coverage_lines" ]; then
        coverage_policy_exit=1
        echo "  → Files below ${FILE_COVERAGE_THRESHOLD}% coverage:"
        printf '%s\n' "$low_coverage_lines"
      fi
    fi

    if [ -n "$coverage_pct" ]; then
      if [ -n "$quarantine_ticket" ]; then
        echo "  → ${stage_name} coverage recorded: ${coverage_pct}% (quarantined — ${quarantine_ticket})"
      else
        echo "  → ${stage_name} coverage recorded: ${coverage_pct}%"
      fi
    fi
  fi

  rm -f "$coverage_xml" "$coverage_report" "$run_log"
  if [ $stage_exit -ne 0 ] || [ $coverage_policy_exit -ne 0 ]; then
    if [ -n "$quarantine_ticket" ]; then
      echo "  ⚠  ${stage_name}: known failures quarantined (${quarantine_ticket}) — excluded from gate"
      return 0
    fi
    return 1
  fi
  return 0
}

wait_for_backups_coverage_handoff() {
  local marker="$BACKUPS_COVERAGE_HANDOFF_DIR/coverage-stage.done"
  local deadline=$((SECONDS + BACKUPS_COVERAGE_HANDOFF_TIMEOUT))
  while [ ! -f "$marker" ]; do
    if [ "$SECONDS" -ge "$deadline" ]; then
      echo "  → backups coverage handoff did not arrive within ${BACKUPS_COVERAGE_HANDOFF_TIMEOUT}s"
      return 1
    fi
    sleep 2
  done
}

evaluate_backups_coverage_handoff() {
  # The coverage stage's Phase 2 measured quickscale_core and the backups
  # module in one run.  Rebuild the module-only XML/mean and per-file floor
  # from that data file, so the integration mean is the same value the module
  # worker would have produced without running the suite a second time.
  local handoff_dir="$1"
  local data_file=""
  local coverage_xml
  local coverage_report
  local handoff_pct
  local low_coverage_lines
  local coverage_policy_exit=0
  local quarantine_ticket=""

  wait_for_backups_coverage_handoff || return 1
  if [ ! -f "$handoff_dir/phase2-data-file" ]; then
    echo "  → backups coverage handoff is missing its data-file declaration"
    return 1
  fi
  IFS= read -r data_file < "$handoff_dir/phase2-data-file" || true
  if [ -z "$data_file" ] || [ ! -f "$data_file" ]; then
    echo "  → backups coverage handoff data file is missing: ${data_file:-<unset>}"
    return 1
  fi

  coverage_xml="$(mktemp)"
  coverage_report="$(mktemp)"
  if ! run_repo_tool coverage xml \
    --data-file="$data_file" \
    --include='quickscale_modules/backups/*' \
    --fail-under=0 \
    -o "$coverage_xml"; then
    echo "  → backups coverage handoff has no measurable module data"
    rm -f "$coverage_xml" "$coverage_report"
    return 1
  fi
  handoff_pct="$(extract_coverage_percent "$coverage_xml" || true)"
  if [ -z "$handoff_pct" ]; then
    echo "  → backups coverage handoff produced no readable coverage percentage"
    rm -f "$coverage_xml" "$coverage_report"
    return 1
  fi
  persist_module_coverage_xml "module backups" "$coverage_xml"

  if is_quarantined backups; then
    quarantine_ticket="$(get_quarantine_ticket backups)"
    echo "  → module backups coverage recorded: ${handoff_pct}% (quarantined — ${quarantine_ticket})"
  else
    printf 'module backups|%s\n' "$handoff_pct" >> "$COVERAGE_RESULTS_FILE"
    echo "  → module backups coverage recorded: ${handoff_pct}%"
    if [ "${_QS_SKIP_COVERAGE_GATE:-}" != "1" ]; then
      if run_repo_tool coverage report \
        --data-file="$data_file" \
        --include='quickscale_modules/backups/*' \
        -m --fail-under=0 > "$coverage_report"; then
        low_coverage_lines="$(extract_low_coverage_lines "$coverage_report")"
        if [ -n "$low_coverage_lines" ]; then
          coverage_policy_exit=1
          echo "  → Files below ${FILE_COVERAGE_THRESHOLD}% coverage:"
          printf '%s\n' "$low_coverage_lines"
        fi
      else
        coverage_policy_exit=1
        echo "  → backups coverage report failed for the handoff data"
      fi
    fi
  fi
  rm -f "$coverage_xml" "$coverage_report"
  return "$coverage_policy_exit"
}

echo "🧪 Running integration tests (module suites requiring PostgreSQL)..."
echo "  Required role attributes: LOGIN CREATEDB NOINHERIT NOBYPASSRLS NOSUPERUSER"
echo "  (see scripts/test_isolation_conformance.sh for role-creation pattern)"
echo ""
if [ "$POETRY_AVAILABLE" = false ] && [ -x "$VENV_BIN/python" ]; then
  echo "Execution environment: repo-local .venv (Poetry not found on PATH)"
fi
echo ""

if [ "$POETRY_AVAILABLE" = false ]; then
  get_repo_venv_python >/dev/null || exit 1
fi

# Track exit codes
EXIT_CODE=0

# Print quarantine banner if any modules are quarantined
if [ ${#QUARANTINE_TICKETS[@]} -gt 0 ]; then
  echo "🔒 Known-failure quarantine active — known failures excluded from gate."
  for mod_name in "${!QUARANTINE_TICKETS[@]}"; do
    echo "     ${mod_name}: ${QUARANTINE_TICKETS[$mod_name]}"
  done
  echo ""
fi

echo "📦 Testing quickscale_modules..."
# Test modules using ROOT poetry environment (centralized dependencies)
# Modules are installed in editable mode via root pyproject.toml
# PYTHONPATH keeps the current module root first and adds sibling module src dirs
# so cross-module imports like notifications -> forms resolve during bootstrap.
#
# NOTE: No blanket QS_ALLOW_BYPASSRLS=1 here — the boot guard
# stays active against the NOBYPASSRLS role.  Set the bypass hatch explicitly
# per-suite when BYPASSRLS-dependent tests need to run.
if [ -d "quickscale_modules" ]; then
  # Parse _QS_INTEGRATION_JOBS concurrency setting.
  #   0 or unset = unlimited (all eligible modules run concurrently)
  #   positive N = bound to N concurrent workers
  #   1 = effectively serial, still through the same worker subshell path
  # Validation rejects non-decimal, leading-zero, and overflowing values.
  # Capping to eligible worker count happens after WORKER_ORDER is built.
  _QS_JOBS="$(qs_validate_jobs "${_QS_INTEGRATION_JOBS:-}" 2>/dev/null)" || {
    # Re-run without suppressing stderr for the user-facing error message
    qs_validate_jobs "${_QS_INTEGRATION_JOBS:-}" >/dev/null
    exit 1
  }

  # Create temp directory for per-worker state (parallel execution)
  WORKER_TEMP_DIR="$(mktemp -d)"
  declare -a WORKER_PIDS=()
  declare -a WORKER_NAMES=()
  declare -a WORKER_ORDER=()

  # First pass: build WORKER_ORDER so we know the eligible worker count
  # before launching any workers.  Positive _QS_JOBS values that exceed the
  # eligible count are capped so a request for 100 workers on 12 modules
  # does not leave leftover slots idle.
  _qs_build_worker_order "$REPO_ROOT/quickscale_modules" "${_QS_TEST_MODULE:-}"

  # A _QS_TEST_MODULE that names a directory (satisfying the earlier -d check)
  # but no eligible suite -- e.g. a module with no tests/, or a value like
  # "blog/" or "." that passes -d but matches no worker's basename -- would
  # otherwise silently run zero tests and still report success.
  if [ -n "${_QS_TEST_MODULE:-}" ] && [ "${#WORKER_ORDER[@]}" -eq 0 ]; then
    echo "Error: MODULE=${_QS_TEST_MODULE} has no quickscale_modules/${_QS_TEST_MODULE}/tests directory." >&2
    exit 1
  fi

  # Cap _QS_JOBS at the eligible worker count for positive values.
  _qs_cap_at_eligible "${#WORKER_ORDER[@]}"

  # Load the per-module pytest-xdist counts.  The declaration is repository
  # tooling data (scripts/integration_workers.toml), not a module-tree file:
  # the release seals and candidate wheel identity bind each module tree, so a
  # test-runner setting must not stale a sealed module.
  module_worker_counts_file="$WORKER_TEMP_DIR/module_worker_counts"
  if ! run_repo_python "$REPO_ROOT/scripts/_integration_worker_counts.py" > "$module_worker_counts_file"; then
    echo "Error: could not read per-module integration worker counts." >&2
    exit 1
  fi
  _qs_load_module_worker_counts "$module_worker_counts_file" || exit 1

  # A focused run (K=/ARGS= or a direct `-- <args>`) keeps the runner's serial
  # default, so xdist does not reject flags such as `-x` or `--pdb`; an
  # explicit `-n` in the forwarded arguments still applies.  Worker output is
  # still captured, so interactive debugging is not supported.
  focused_run=0
  if [ "${#PYTEST_EXTRA_ARGS[@]}" -gt 0 ] || [ "${_QS_SKIP_COVERAGE_GATE:-}" = "1" ]; then
    focused_run=1
  fi

  for mod in quickscale_modules/*; do
    if [ -d "$mod" ]; then
      mod_name=$(basename "$mod")
      if [ -n "${_QS_TEST_MODULE:-}" ] && [ "$mod_name" != "$_QS_TEST_MODULE" ]; then
        continue
      fi
      if [ -d "$mod/tests" ]; then
        # WORKER_ORDER already populated in first pass; second pass launches
        # workers with the (possibly capped) _QS_JOBS bound.

        # In the local-CI overlap the coverage stage already ran this suite and
        # left its data behind; evaluate it after the other workers join
        # instead of dropping the shared database a second time.
        if [ "$mod_name" = "backups" ] && [ "$BACKUPS_COVERAGE_HANDOFF" = true ]; then
          if [ -z "${_QS_TEST_MODULE:-}" ] || [ "$_QS_TEST_MODULE" = "backups" ]; then
            continue
          fi
        fi

        quarantine_flag=""
        if is_quarantined "$mod_name"; then
          quarantine_flag="$(get_quarantine_ticket "$mod_name")"
        fi

        # Package name format: quickscale_modules_<name> (underscores, not hyphens)
        pkg_name="quickscale_modules_${mod_name}"
        worker_results="$WORKER_TEMP_DIR/results_${mod_name}"
        worker_log="$WORKER_TEMP_DIR/log_${mod_name}"

        # Launch worker in a background subshell — same path for all
        # concurrency levels (_QS_INTEGRATION_JOBS=1 runs one at a time
        # through the wait/remove loop below; 0 runs all concurrently).
        (
          if [ -n "$quarantine_flag" ]; then
            echo "  → Testing module: $mod_name [quarantined: ${quarantine_flag}]"
          else
            echo "  → Testing module: $mod_name"
          fi
          _qs_module_xdist_args "$mod_name" "$focused_run"
          if [ "${#XDIST_ARGS[@]}" -gt 0 ]; then
            echo "  → ${mod_name}: pytest ${XDIST_ARGS[*]}"
          fi

          # Each worker uses its own COVERAGE_RESULTS_FILE and COVERAGE_FILE
          # so concurrent coverage-append writes and .coverage data file
          # access do not collide across workers.
          COVERAGE_RESULTS_FILE="$worker_results"
          _QS_TESTS_COLLECTED_MARKER="$WORKER_TEMP_DIR/collected_${mod_name}"
          _QS_COLLECT_FAILED_MARKER="$WORKER_TEMP_DIR/collect_failed_${mod_name}"
          # COVERAGE_FILE must be exported so that coverage.py (run as a
          # subprocess via pytest-cov and the `coverage report` command)
          # reads it from os.environ rather than defaulting to the shared
          # `.coverage` path, which would race across parallel workers.
          # pytest-cov combines the module's xdist worker data into this one
          # file before the XML report and the per-file floor read it.
          export COVERAGE_FILE="$WORKER_TEMP_DIR/.coverage.${mod_name}"
          stage_command=(
            run_with_pythonpath "$(build_module_pythonpath "$mod")${PYTHONPATH:+:$PYTHONPATH}" run_repo_tool pytest "$mod/tests/" \
              -m "not e2e" -p pytest_django --ds=tests.settings
          )
          stage_command+=("${XDIST_ARGS[@]}")
          run_pytest_stage \
            "module ${mod_name}" \
            "$pkg_name" \
            false \
            "$quarantine_flag" \
            "${stage_command[@]}"
        ) > "$worker_log" 2>&1 &

        WORKER_NAMES+=("$mod_name")
        WORKER_PIDS+=($!)

        # Enforce concurrency bound: when at the limit, wait for the
        # oldest running worker to free a slot before launching more.
        _qs_enforce_worker_bound "$_QS_JOBS" || EXIT_CODE=1
      else
        echo "  → Skipping $mod_name (no tests/ directory)"
      fi
    fi
  done

  # Wait for remaining workers and capture exit codes
  _qs_join_workers || EXIT_CODE=1

  # An all-module focused run must match at least one test somewhere; a module
  # with no match is fine when another module collected one. Iterate the literal
  # directory so a TMPDIR containing glob metacharacters cannot hide a marker.
  any_collected=false
  for marker in "$WORKER_TEMP_DIR"/collected_*; do
    if [ -e "$marker" ]; then
      any_collected=true
      break
    fi
  done
  any_collect_failed=false
  for marker in "$WORKER_TEMP_DIR"/collect_failed_*; do
    if [ -e "$marker" ]; then
      any_collect_failed=true
      break
    fi
  done
  if [ "${_QS_REQUIRE_ANY_TESTS:-}" = "1" ] && [ "$any_collected" = false ]; then
    if [ "$any_collect_failed" = true ]; then
      echo "Error: focused collection failed in at least one module; the selection was not evaluated." >&2
    else
      echo "Error: the focused selection matched no tests in any module." >&2
    fi
    EXIT_CODE=1
  fi

  # The coverage stage's single backups run feeds this stage's mean and floor.
  if [ "$BACKUPS_COVERAGE_HANDOFF" = true ]; then
    if [ -z "${_QS_TEST_MODULE:-}" ] || [ "$_QS_TEST_MODULE" = "backups" ]; then
      (
        COVERAGE_RESULTS_FILE="$WORKER_TEMP_DIR/results_backups"
        evaluate_backups_coverage_handoff "$BACKUPS_COVERAGE_HANDOFF_DIR"
      ) > "$WORKER_TEMP_DIR/log_backups" 2>&1 || EXIT_CODE=1
    fi
  fi

  # Replay captured worker output in original module order so the
  # deterministic summary structure is preserved.
  _qs_replay_worker_logs "$WORKER_TEMP_DIR"

  # Merge per-module coverage results before the overall-mean check.
  _qs_merge_worker_results "$WORKER_TEMP_DIR" "$COVERAGE_RESULTS_FILE"
else
  echo "  → No quickscale_modules directory found"
fi

echo ""
if [ ${#QUARANTINE_TICKETS[@]} -gt 0 ]; then
  echo "  (coverage from quarantined modules excluded from mean)"
fi
if ! check_overall_mean_coverage; then
  EXIT_CODE=1
fi

echo ""
if [ $EXIT_CODE -eq 0 ]; then
  if [ "$COLLECT_ONLY" = true ]; then
    echo "✅ Integration test collection passed (no tests executed)."
  else
    echo "✅ Integration tests passed!"
  fi
else
  echo "❌ Some integration tests failed!"
  exit $EXIT_CODE
fi
