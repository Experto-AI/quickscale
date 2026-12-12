#!/usr/bin/env bash
set -euo pipefail

# Local CI check script — the single pre-push script to verify the primary local
# development checks with an owned PostgreSQL lifecycle.
#
# Usage:
#   ./scripts/check_ci_locally.sh          # Standard check (lint + type + unit tests)
#   ./scripts/check_ci_locally.sh --e2e    # Full check including E2E tests (slow)
#   ./scripts/check_ci_locally.sh --help   # Show help

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"

show_help() {
    echo "Usage: ./scripts/check_ci_locally.sh [OPTIONS]"
    echo ""
    echo "Options:"
    echo "  --e2e             Include E2E tests (slow, requires Docker)"
    echo "  --skip-install    Skip the dependency install stage"
    echo "  --from NAME       Run NAME and every stage after it"
    echo "  --only NAME[,...] Run only the named stages"
    echo "  --help            Show this help message"
    echo ""
    echo "Stage names for --from/--only: $STAGE_ORDER"
    echo "  (\"static\" is the whole registry-driven gate fan-out; individual"
    echo "   gates remain addressable directly, e.g. make check-core-compat)"
    echo ""
    echo "Any of --skip-install/--from/--only makes the run PARTIAL: it reports"
    echo "what it skipped and never claims a full pass. Re-running a later stage"
    echo "after editing code an earlier stage covers can show a false green."
    echo ""
    echo "Environment:"
    echo "  _QS_CI_PARALLEL=0  Run stages serially, including coverage before integration"
    echo "                     (default: static and database-stage concurrent fan-out)"
    echo ""
    echo "This script runs the primary local development checks:"
    echo "  1. Install dependencies"
    echo "  2. Lint (ruff check + format)"
    echo "  3. Module-to-core compatibility (check_module_core_compatibility)"
    echo "  4. Module-core import linter (check_module_core_imports)"
    echo "  6. Module app declaration and org-context primitives gates"
    echo "  7. Registered script suites, CSRF-exempt, dependency vulnerability, security static-analysis, security negative-probes, website-migration smoke, generated deploy posture, workflow security, generated workflow lint, migration hashes, and tree-and-history secret scanning gates"
    echo "  8. Type check (mypy)"
    echo "  9. Rendered frontend lint"
    echo "     (frontend lint runs when Node.js and pnpm are available)"
    echo " 10. Combined coverage checks (core + CLI + UI kit + backups module with dual-threshold policy)"
    echo " 11. Integration tests (requires PostgreSQL; overlaps coverage by default and reuses its backups measurement)"
    echo " 12. E2E tests (optional, with --e2e flag)"
    exit 0
}

# Parse help before registry or interpreter bootstrap so documentation remains
# available even when contributor tooling is not installed yet.
#
# Stages are addressed by name rather than by the "[N/M]" display number so a
# future reordering cannot silently change what "--from coverage" means.
# "static" covers the whole registry-driven fan-out as one unit: selection is
# applied at the call sites below and never inside run_static_gates_serial /
# run_static_gates_parallel, which both consume the single registry-derived
# LOCAL_CONFORMANCE_GATE_* inventory loaded in the declaration prefix.
STAGE_ORDER="install static coverage integration e2e"
RUN_E2E=false
PARTIAL_RUN=false
SKIP_INSTALL=false
FROM_STAGE=""
ONLY_STAGES=""

stage_is_known() {
    case " $STAGE_ORDER " in
        *" $1 "*) return 0 ;;
        *) return 1 ;;
    esac
}

require_known_stage() {
    if [ -z "$1" ] || ! stage_is_known "$1"; then
        echo "ERROR: unknown stage name: ${1:-<empty>}" >&2
        echo "Valid stages: $STAGE_ORDER" >&2
        exit 2
    fi
}

# Parsed from a copy of the argument list rather than by shifting "$@", so
# parsing never consumes positional parameters that the declaration prefix or
# a caller may still need.
declare -a _QS_CLI_ARGS=("$@")
qs_arg_index=0
while [ "$qs_arg_index" -lt "${#_QS_CLI_ARGS[@]}" ]; do
    qs_arg="${_QS_CLI_ARGS[$qs_arg_index]}"
    qs_arg_next="${_QS_CLI_ARGS[$((qs_arg_index + 1))]:-}"
    case $qs_arg in
        --e2e)
            RUN_E2E=true
            qs_arg_index=$((qs_arg_index + 1))
            ;;
        --skip-install)
            SKIP_INSTALL=true
            PARTIAL_RUN=true
            qs_arg_index=$((qs_arg_index + 1))
            ;;
        --from)
            if [ -z "$qs_arg_next" ]; then
                echo "ERROR: --from requires a stage name" >&2
                exit 2
            fi
            require_known_stage "$qs_arg_next"
            FROM_STAGE="$qs_arg_next"
            PARTIAL_RUN=true
            qs_arg_index=$((qs_arg_index + 2))
            ;;
        --only)
            if [ -z "$qs_arg_next" ]; then
                echo "ERROR: --only requires a stage name" >&2
                exit 2
            fi
            ONLY_STAGES="${qs_arg_next//,/ }"
            if [ -z "${ONLY_STAGES// /}" ]; then
                echo "ERROR: --only requires a stage name" >&2
                exit 2
            fi
            for requested_stage in $ONLY_STAGES; do
                require_known_stage "$requested_stage"
            done
            PARTIAL_RUN=true
            qs_arg_index=$((qs_arg_index + 2))
            ;;
        --help|-h)
            show_help
            ;;
        -*)
            echo "ERROR: unknown option: $qs_arg" >&2
            echo "Run './scripts/check_ci_locally.sh --help' for usage." >&2
            exit 2
            ;;
        *)
            qs_arg_index=$((qs_arg_index + 1))
            ;;
    esac
done

# Resolve the selection once, so every stage guard is a pure lookup.
SELECTED_STAGES=""
for candidate_stage in $STAGE_ORDER; do
    if [ -n "$ONLY_STAGES" ]; then
        case " $ONLY_STAGES " in
            *" $candidate_stage "*) ;;
            *) continue ;;
        esac
        if [ "$candidate_stage" = install ] && [ "$SKIP_INSTALL" = true ]; then
            continue
        fi
    else
        # e2e stays opt-in via --e2e, exactly as before.
        if [ "$candidate_stage" = e2e ] && [ "$RUN_E2E" != true ]; then
            continue
        fi
        if [ "$candidate_stage" = install ] && [ "$SKIP_INSTALL" = true ]; then
            continue
        fi
        if [ -n "$FROM_STAGE" ]; then
            case " $SELECTED_STAGES $candidate_stage " in
                *" $FROM_STAGE "*) ;;
                *) continue ;;
            esac
        fi
    fi
    SELECTED_STAGES="$SELECTED_STAGES $candidate_stage"
done
SELECTED_STAGES="${SELECTED_STAGES# }"

# --only e2e must still run the E2E stage even without --e2e.
case " $SELECTED_STAGES " in
    *" e2e "*) RUN_E2E=true ;;
esac

SKIPPED_STAGES=""
for candidate_stage in $STAGE_ORDER; do
    if [ "$candidate_stage" = e2e ] && [ "$RUN_E2E" != true ]; then
        continue
    fi
    case " $SELECTED_STAGES " in
        *" $candidate_stage "*) ;;
        *) SKIPPED_STAGES="$SKIPPED_STAGES $candidate_stage" ;;
    esac
done
SKIPPED_STAGES="${SKIPPED_STAGES# }"

stage_enabled() {
    case " $SELECTED_STAGES " in
        *" $1 "*) return 0 ;;
        *) return 1 ;;
    esac
}

# Marks where a stage began, so the failure recorder can ignore pytest caches
# that this run never touched (they would otherwise replay older failures).
# Each stage keeps its own start time: a coverage failure recorded after the
# integration stage started must still be bounded by the coverage stage's start.
#
# The caches are also cleared here.  pytest only rewrites lastfailed for the
# tests a run actually collected, so entries for deselected tests (every e2e
# test during a unit run, for instance) survive indefinitely; without the clear,
# a recorded stage would hand `make retry` a pile of failures from unrelated
# sessions.  Only ever called from the command tail, never from the declaration
# prefix that derives the registry inventory and must stay side-effect free.
declare -A STAGE_STARTED_AT=()
# `make ci-github` passes _QS_CI_STAGE_TRACE so its summary can name the stages
# a failing run never reached.  Tracing is a report only and never fails a run.
trace_stage() {
    [ -n "${_QS_CI_STAGE_TRACE:-}" ] || return 0
    printf '%s\n' "$1" >> "$_QS_CI_STAGE_TRACE" 2>/dev/null || true
}
mark_stage_start() {
    local stage="$1"
    trace_stage "$stage"
    STAGE_STARTED_AT["$stage"]="$(date +%s)"
    rm -f \
        "$ROOT"/.pytest_cache/v/cache/lastfailed \
        "$ROOT"/quickscale_core/.pytest_cache/v/cache/lastfailed \
        "$ROOT"/quickscale_cli/.pytest_cache/v/cache/lastfailed \
        "$ROOT"/quickscale_ui/.pytest_cache/v/cache/lastfailed \
        "$ROOT"/quickscale_modules/*/.pytest_cache/v/cache/lastfailed \
        2>/dev/null || true
}

# Snapshot the failing tests for `make retry`. Recording is a convenience and
# must never change the outcome, so every failure here is swallowed.  The
# recorder keeps one record per stage, so a coverage and an integration failure
# remain replayable together and a green retry can clear each stage's record.
record_stage_failure() {
    local stage="$1"
    if [ "${_QS_RETRY:-}" = "1" ]; then
        # The retry recipe owns the saved record while a replay runs; a child
        # run must not rewrite it before the outer reconciliation.
        return 0
    fi
    local since="${STAGE_STARTED_AT[$stage]:-}"
    local -a path_args=()
    local -a fallback_args=()
    # The coverage and integration stages overlap, so each records only the
    # test paths it owns: the coverage phase-1/UI caches plus the backups run
    # belong to coverage, and the other module workers belong to integration.
    case "$stage" in
        coverage)
            path_args=(--include-paths "quickscale_core/,quickscale_cli/,quickscale_ui/,quickscale_modules/backups/")
            # The stage's gate is the combined coverage policy.  Unless
            # `make test-cov` reported that it passed, the retry re-runs the
            # whole stage: a focused rerun of the failing tests alone would
            # never recheck the policy.
            if [ "$(cat "${COVERAGE_GATE_STATUS:-/nonexistent}" 2>/dev/null)" != passed ]; then
                fallback_args=(--always-fallback)
            fi
            ;;
        integration)
            path_args=(--include-paths "quickscale_modules/")
            if [ "$COVERAGE_HANDOFF_ENABLED" = true ]; then
                path_args+=(--exclude-paths "quickscale_modules/backups/")
                # A handoff failure must replay the paired path and report the
                # integration stage's own result; the standalone integration
                # run would start its own backups worker.
                fallback_args=(--fallback "scripts/ci_handoff_retry.sh" --always-fallback)
            fi
            ;;
    esac
    if [ -n "$since" ]; then
        "${REGISTRY_PYTHON[@]}" "$ROOT/scripts/record_failures.py" record \
            --stage "$stage" --since "$since" "${path_args[@]}" "${fallback_args[@]}" || true
    else
        "${REGISTRY_PYTHON[@]}" "$ROOT/scripts/record_failures.py" record \
            --stage "$stage" "${path_args[@]}" "${fallback_args[@]}" || true
    fi
}

# The registry is an input to local-CI execution. Keep this derivation in the
# declaration prefix, before any command side effects, so the fan-out inventory
# is a pure function of the registry.
GATE_REGISTRY="${GATE_REGISTRY:-$ROOT/scripts/gate_registry.json}"
if [ -n "${PYTHON3:-}" ]; then
    REGISTRY_PYTHON=("$PYTHON3")
elif command -v python3 >/dev/null 2>&1; then
    REGISTRY_PYTHON=("$(command -v python3)")
elif command -v poetry >/dev/null 2>&1; then
    REGISTRY_PYTHON=(poetry run python)
else
    echo "ERROR: unable to locate a supported Python interpreter for $GATE_REGISTRY" >&2
    exit 1
fi
# Read the integration worker declaration through the same interpreter
# selection the integration runner uses: Poetry when available, then the repo
# venv, then the registry interpreter.  The system registry interpreter may
# lack tomllib, and the provisioner's own PYTHON path input is untouched.
if command -v poetry >/dev/null 2>&1; then
    PROJECT_PYTHON=(poetry run python)
elif [ -x "$ROOT/.venv/bin/python" ]; then
    PROJECT_PYTHON=("$ROOT/.venv/bin/python")
else
    PROJECT_PYTHON=("${REGISTRY_PYTHON[@]}")
fi
declare -a LOCAL_CONFORMANCE_GATE_IDS=()
declare -a LOCAL_CONFORMANCE_GATE_TARGETS=()
declare -a LOCAL_CONFORMANCE_GATE_STAGES=()

load_local_conformance_gates() {
    local registry_rows
    if ! registry_rows=$("${REGISTRY_PYTHON[@]}" - "$GATE_REGISTRY" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as registry_file:
    registry = json.load(registry_file)

rows = []
errors = []
for registry_index, gate in enumerate(registry["gates"]):
    bindings = gate["bindings"]
    target = bindings.get("make_target")
    stage = bindings.get("local_ci_stage")
    local_contexts = sorted(
        context
        for context in gate.get("required_contexts", [])
        if context in ("local-serial", "local-parallel")
    )
    valid_target = isinstance(target, str) and bool(target)
    valid_stage = isinstance(stage, int) and not isinstance(stage, bool) and 3 <= stage <= 7
    if local_contexts and not valid_target:
        errors.append(
            f"{gate['id']}: declares {', '.join(local_contexts)} but has no Make target"
        )
    if local_contexts and not valid_stage:
        errors.append(
            f"{gate['id']}: declares {', '.join(local_contexts)} but local_ci_stage "
            f"{stage!r} is outside the executable stages 3-7"
        )
    if valid_target and valid_stage:
        rows.append((stage, registry_index, gate["id"], target))

if errors:
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    sys.exit(1)

for stage, _, gate_id, target in sorted(rows):
    print(f"{gate_id}\t{target}\t{stage}")
PY
    ); then
        echo "ERROR: unable to derive local conformance gates from $GATE_REGISTRY" >&2
        return 1
    fi

    while IFS=$'\t' read -r gate_id target stage; do
        if [ -z "$gate_id" ] || [ -z "$target" ] || [ -z "$stage" ]; then
            echo "ERROR: invalid local conformance gate row from $GATE_REGISTRY" >&2
            return 1
        fi
        LOCAL_CONFORMANCE_GATE_IDS+=("$gate_id")
        LOCAL_CONFORMANCE_GATE_TARGETS+=("$target")
        LOCAL_CONFORMANCE_GATE_STAGES+=("$stage")
    done <<< "$registry_rows"
}

load_local_conformance_gates

# Reuse the worker-pool process-tree and deterministic replay helpers used by
# the integration runner. Signal traps below are installed only while the
# static fan-out owns background workers; serial and post-static commands stay
# foreground commands with the shell's normal signal semantics.
# shellcheck source=./_qs_jobs.sh
source "$ROOT/scripts/_qs_jobs.sh"

WORKER_TEMP_DIR=""
COVERAGE_HANDOFF_DIR=""
DATABASE_STAGE_TEMP_DIR=""
COVERAGE_GATE_STATUS=""
declare -a WORKER_PIDS=()
declare -a WORKER_ORDER=()
WORKER_TRAP_TERM=""
WORKER_TRAP_INT=""
WORKER_TRAP_HUP=""
WORKER_SIGNAL_HANDLING=false
DB_SIGNAL_HANDLING=false
DB_STAGE_PIDS_READY=false
DB_PENDING_SIGNAL=""
KEEP_TEMP_FILES_ON_EXIT=false
WORKER_WAIT_PID=""
COVERAGE_STAGE_PID=""
INTEGRATION_STAGE_PID=""
DB_TRAP_TERM=""
DB_TRAP_INT=""
DB_TRAP_HUP=""

cleanup_temp_files() {
    if [ "$KEEP_TEMP_FILES_ON_EXIT" = true ]; then
        return 0
    fi
    if [ -n "${WORKER_TEMP_DIR:-}" ] && [ -d "$WORKER_TEMP_DIR" ]; then
        rm -rf "$WORKER_TEMP_DIR"
    fi
    if [ -n "${DATABASE_STAGE_TEMP_DIR:-}" ] && [ -d "$DATABASE_STAGE_TEMP_DIR" ]; then
        rm -rf "$DATABASE_STAGE_TEMP_DIR"
    fi
    if [ -n "${COVERAGE_HANDOFF_DIR:-}" ] && [ -d "$COVERAGE_HANDOFF_DIR" ]; then
        rm -rf "$COVERAGE_HANDOFF_DIR"
    fi
    if [ -n "${COVERAGE_GATE_STATUS:-}" ]; then
        rm -f "$COVERAGE_GATE_STATUS"
    fi
}

trap cleanup_temp_files EXIT

save_worker_traps() {
    WORKER_TRAP_TERM=$(trap -p TERM)
    WORKER_TRAP_INT=$(trap -p INT)
    WORKER_TRAP_HUP=$(trap -p HUP)
    trap '_handle_static_gate_signal TERM 143' TERM
    trap '_handle_static_gate_signal INT 130' INT
    trap '_handle_static_gate_signal HUP 129' HUP
}

restore_worker_traps() {
    if [ -n "$WORKER_TRAP_TERM" ]; then
        eval "$WORKER_TRAP_TERM"
    else
        trap - TERM
    fi
    if [ -n "$WORKER_TRAP_INT" ]; then
        eval "$WORKER_TRAP_INT"
    else
        trap - INT
    fi
    if [ -n "$WORKER_TRAP_HUP" ]; then
        eval "$WORKER_TRAP_HUP"
    else
        trap - HUP
    fi
    WORKER_TRAP_TERM=""
    WORKER_TRAP_INT=""
    WORKER_TRAP_HUP=""
}

_worker_pid_is_active() {
    local pid="$1"
    local active_pid

    while read -r active_pid; do
        if [ "$active_pid" = "$pid" ]; then
            return 0
        fi
    done < <(jobs -pr)
    return 1
}

_worker_pid_is_owned() {
    local pid="$1"
    local owned_pid

    while read -r owned_pid; do
        if [ "$owned_pid" = "$pid" ]; then
            return 0
        fi
    done < <(jobs -p)
    return 1
}

_collect_owned_descendants() {
    local pid="$1"
    local child

    while IFS= read -r child; do
        [ -n "$child" ] || continue
        printf '%s\n' "$child"
        _collect_owned_descendants "$child"
    done < <(pgrep -P "$pid" 2>/dev/null || true)
}

_pid_is_running() {
    local pid="$1"
    local stat

    stat="$(ps -o stat= -p "$pid" 2>/dev/null)" || return 1
    case "$stat" in
        ''|Z*) return 1 ;;
    esac
    return 0
}

_handle_static_gate_signal() {
    local signal_name="$1"
    local exit_code="$2"
    local pid
    local i

    # A second signal while this handler is reaping must not recursively
    # target a partially-cleared PID array.
    if [ "$WORKER_SIGNAL_HANDLING" = true ]; then
        return 0
    fi
    WORKER_SIGNAL_HANDLING=true
    echo "" >&2
    echo "⚠ Received SIG${signal_name}, terminating static gate workers..." >&2
    for pid in "${WORKER_PIDS[@]:-}"; do
        if [ -n "$pid" ] && _worker_pid_is_active "$pid"; then
            _kill_descendants "$pid" "$signal_name"
        fi
    done
    if [ -n "$WORKER_WAIT_PID" ] && _worker_pid_is_active "$WORKER_WAIT_PID"; then
        _kill_descendants "$WORKER_WAIT_PID" "$signal_name"
    fi
    for i in "${!WORKER_PIDS[@]}"; do
        pid="${WORKER_PIDS[$i]}"
        if [ -n "$pid" ] && _worker_pid_is_owned "$pid"; then
            wait "$pid" 2>/dev/null || true
        fi
        unset 'WORKER_PIDS[i]'
    done
    if [ -n "$WORKER_WAIT_PID" ] && _worker_pid_is_owned "$WORKER_WAIT_PID"; then
        wait "$WORKER_WAIT_PID" 2>/dev/null || true
    fi
    WORKER_WAIT_PID=""
    WORKER_PIDS=()
    WORKER_ORDER=()
    restore_worker_traps
    cleanup_temp_files
    WORKER_TEMP_DIR=""
    exit "$exit_code"
}

_handle_db_stage_signal() {
    local signal_name="$1"
    local pid
    local child
    local deadline
    local alive=1
    local -a owned_pids=()

    # The first signal is authoritative, including one deferred across worker
    # registration; a later different signal must not replace it.
    if [ -n "$DB_PENDING_SIGNAL" ] && [ "$signal_name" != "$DB_PENDING_SIGNAL" ]; then
        return 0
    fi
    if [ "$DB_STAGE_PIDS_READY" != true ]; then
        # A signal can land after a worker starts but before its PID is
        # recorded.  Remember it and handle it once both PIDs are registered,
        # so the launched worker is not left behind.
        if [ -z "$DB_PENDING_SIGNAL" ]; then
            DB_PENDING_SIGNAL="$signal_name"
        fi
        return 0
    fi
    # A second signal while reaping must not recurse.
    if [ "$DB_SIGNAL_HANDLING" = true ]; then
        return 0
    fi
    DB_SIGNAL_HANDLING=true
    echo "" >&2
    echo "⚠ Received SIG${signal_name}, terminating database stage workers..." >&2
    # Capture the whole tree before signalling: a wrapper can exit on the
    # signal while a descendant is still shutting down or ignoring it.
    for pid in "${COVERAGE_STAGE_PID:-}" "${INTEGRATION_STAGE_PID:-}"; do
        if [ -n "$pid" ] && _worker_pid_is_active "$pid"; then
            while IFS= read -r child; do
                owned_pids+=("$child")
            done < <(_collect_owned_descendants "$pid")
            owned_pids+=("$pid")
            _kill_descendants "$pid" "$signal_name"
        fi
    done
    for pid in "${COVERAGE_STAGE_PID:-}" "${INTEGRATION_STAGE_PID:-}"; do
        if [ -n "$pid" ] && _worker_pid_is_owned "$pid"; then
            wait "$pid" 2>/dev/null || true
        fi
    done
    deadline=$((SECONDS + 10))
    while [ "$SECONDS" -lt "$deadline" ]; do
        alive=0
        for pid in "${owned_pids[@]:-}"; do
            if [ -n "$pid" ] && _pid_is_running "$pid"; then
                alive=1
                break
            fi
        done
        [ "$alive" -eq 0 ] && break
        sleep 0.1
    done
    if [ "$alive" -eq 1 ]; then
        for pid in "${owned_pids[@]:-}"; do
            if [ -n "$pid" ]; then
                kill -KILL "$pid" 2>/dev/null || true
            fi
        done
        sleep 0.2
        for pid in "${owned_pids[@]:-}"; do
            if [ -n "$pid" ] && _pid_is_running "$pid"; then
                KEEP_TEMP_FILES_ON_EXIT=true
                echo "⚠ A database stage descendant (PID ${pid}) survived; keeping the stage logs and handoff for diagnosis." >&2
                break
            fi
        done
    fi
    COVERAGE_STAGE_PID=""
    INTEGRATION_STAGE_PID=""
    cleanup_temp_files
    # Keep the other signal traps armed while shutting down (a second signal is
    # ignored by the re-entry guard); then die by the first signal.
    trap - "$signal_name"
    kill -"$signal_name" "$$" 2>/dev/null || true
    exit 1
}

echo "╔════════════════════════════════════════╗"
echo "║   QuickScale Local CI Check            ║"
echo "╚════════════════════════════════════════╝"
echo ""

# Determine stage count: E2E adds one extra stage (12 total)
TOTAL_STAGES=11
if [ "$RUN_E2E" = true ]; then
    TOTAL_STAGES=12
fi

if [ "$PARTIAL_RUN" = true ]; then
    echo "⚠ PARTIAL run — stages: ${SELECTED_STAGES:-none} (skipped: ${SKIPPED_STAGES:-none})"
    echo "  A skipped stage may cover the code you changed. Not a substitute for a full run."
    echo ""
fi

# Hosted CI always lints the rendered frontend.  `make ci-github` sets
# _QS_REQUIRE_FRONTEND_LINT=1 so a missing Node.js or pnpm fails the run
# instead of skipping the lane.
run_frontend_lint() {
    local tool label
    for tool in node pnpm; do
        label="$tool"
        [ "$tool" = "node" ] && label="Node.js"
        if ! command -v "$tool" >/dev/null 2>&1; then
            if [ "${_QS_REQUIRE_FRONTEND_LINT:-}" = "1" ]; then
                echo "ERROR: rendered frontend lint needs $label (_QS_REQUIRE_FRONTEND_LINT=1)." >&2
                return 1
            fi
            echo "ℹ️ Skipping rendered frontend lint ($label is not available)."
            return 0
        fi
    done
    make lint-frontend
}

describe_local_conformance_gate() {
    local target="$1"

    case "$target" in
        # BEGIN GENERATED: local-gate-arms
        check-core-compat)
            LOCAL_GATE_DESCRIPTION="Running module-vs-core compatibility check..."
            LOCAL_GATE_SUCCESS="✓ Module-to-core compatibility passed"
            LOCAL_GATE_FAILURE_LABEL="Module-Core Compatibility"
            ;;
        check-module-core-imports)
            LOCAL_GATE_DESCRIPTION="Running module-core import linter..."
            LOCAL_GATE_SUCCESS="✓ Module-core import linter passed"
            LOCAL_GATE_FAILURE_LABEL="Module-Core Import Linter"
            ;;
        check-module-app-declaration)
            LOCAL_GATE_DESCRIPTION="Running module app declaration gate..."
            LOCAL_GATE_SUCCESS="✓ Evidence-bearing module app declarations are valid"
            LOCAL_GATE_FAILURE_LABEL="Module App Declaration Gate"
            ;;
        check-org-context-primitives)
            LOCAL_GATE_DESCRIPTION="Running org-context primitives gate..."
            LOCAL_GATE_SUCCESS="✓ No direct external use of privatized org-context primitives"
            LOCAL_GATE_FAILURE_LABEL="Org-Context Primitives Gate"
            ;;
        check-csrf-exempt)
            LOCAL_GATE_DESCRIPTION="Running CSRF-exempt gate..."
            LOCAL_GATE_SUCCESS="✓ All csrf_exempt callsites are protected"
            LOCAL_GATE_FAILURE_LABEL="CSRF-Exempt Gate"
            ;;
        check-commit-testimony)
            LOCAL_GATE_DESCRIPTION="Running behavioural commit testimony gate..."
            LOCAL_GATE_SUCCESS="✓ Behavioural commits carry required testimony"
            LOCAL_GATE_FAILURE_LABEL="Commit Testimony Gate"
            ;;
        check-project-contract-vintage)
            LOCAL_GATE_DESCRIPTION="Running project contract vintage gate..."
            LOCAL_GATE_SUCCESS="✓ Generated-project contract changes declare an adoption step id"
            LOCAL_GATE_FAILURE_LABEL="Project Contract Vintage Gate"
            ;;
        check-dependency-vulnerabilities)
            LOCAL_GATE_DESCRIPTION="Running dependency vulnerability gate..."
            LOCAL_GATE_SUCCESS="✓ Dependency vulnerability gate passed"
            LOCAL_GATE_FAILURE_LABEL="Dependency Vulnerability Gate"
            ;;
        check-security-static-analysis)
            LOCAL_GATE_DESCRIPTION="Running security static-analysis gate..."
            LOCAL_GATE_SUCCESS="✓ Security static-analysis gate passed"
            LOCAL_GATE_FAILURE_LABEL="Security Static-Analysis Gate"
            ;;
        check-gate-suites)
            LOCAL_GATE_DESCRIPTION="Running registered scripts test suites..."
            LOCAL_GATE_SUCCESS="✓ Registered scripts test suites passed"
            LOCAL_GATE_FAILURE_LABEL="Registered Script Test Suites"
            ;;
        check-generated-project-automation)
            LOCAL_GATE_DESCRIPTION="Running generated-project automation gate..."
            LOCAL_GATE_SUCCESS="✓ Generated-project CI test, migrate, and healthcheck executed cleanly"
            LOCAL_GATE_FAILURE_LABEL="Generated-Project Automation Gate"
            ;;
        check-workflow-security)
            LOCAL_GATE_DESCRIPTION="Running workflow security gate..."
            LOCAL_GATE_SUCCESS="✓ Workflow actions are pinned and permissions are declared"
            LOCAL_GATE_FAILURE_LABEL="Workflow Security Gate"
            ;;
        check-secret-scanning)
            LOCAL_GATE_DESCRIPTION="Running secret scanning gate..."
            LOCAL_GATE_SUCCESS="✓ No committed secrets found"
            LOCAL_GATE_FAILURE_LABEL="Secret Scanning Gate"
            ;;
        check-module-conventions)
            LOCAL_GATE_DESCRIPTION="Running module conventions conformance check..."
            LOCAL_GATE_SUCCESS="✓ Every covered Module Conventions rule passes"
            LOCAL_GATE_FAILURE_LABEL="Module Conventions Gate"
            ;;
        check-split-facade-imports)
            LOCAL_GATE_DESCRIPTION="Running split-facade import gate..."
            LOCAL_GATE_SUCCESS="✓ No private module imports its package's facade"
            LOCAL_GATE_FAILURE_LABEL="Split-Facade Import Gate"
            ;;
        quality)
            LOCAL_GATE_DESCRIPTION="Running quality thresholds gate..."
            LOCAL_GATE_SUCCESS="✓ Quality thresholds gate passed"
            LOCAL_GATE_FAILURE_LABEL="Quality Thresholds Gate"
            ;;
        check-migration-freeze)
            LOCAL_GATE_DESCRIPTION="Running migration freeze gate..."
            LOCAL_GATE_SUCCESS="✓ Frozen module migrations match their recorded content identity"
            LOCAL_GATE_FAILURE_LABEL="Migration Freeze Gate"
            ;;
        check-security-negative-probes)
            LOCAL_GATE_DESCRIPTION="Running security negative-probes gate..."
            LOCAL_GATE_SUCCESS="✓ Security negative-probes gate passed"
            LOCAL_GATE_FAILURE_LABEL="Security Negative-Probes Gate"
            ;;
        check-generated-workflow-lint)
            LOCAL_GATE_DESCRIPTION="Running generated workflow actionlint gate..."
            LOCAL_GATE_SUCCESS="✓ Generated workflows pass actionlint"
            LOCAL_GATE_FAILURE_LABEL="Generated Workflow Lint Gate"
            ;;
        check-migration-hashes)
            LOCAL_GATE_DESCRIPTION="Running migration hash manifest gate..."
            LOCAL_GATE_SUCCESS="✓ Module migration hash manifest is current"
            LOCAL_GATE_FAILURE_LABEL="Migration Hash Manifest Gate"
            ;;
        # END GENERATED: local-gate-arms
        *)
            LOCAL_GATE_DESCRIPTION="Running $target..."
            LOCAL_GATE_SUCCESS="✓ $target passed"
            LOCAL_GATE_FAILURE_LABEL="$target"
            ;;
    esac
}

run_serial_conformance_gate() {
    local gate_id="$1"
    local stage_number="$2"
    local target="$3"
    : "$gate_id"

    describe_local_conformance_gate "$target"
    echo ""
    echo "[$stage_number/${TOTAL_STAGES}] $LOCAL_GATE_DESCRIPTION"
    if ! make "$target"; then
        echo ""
        echo "╔════════════════════════════════════════╗"
        case "$target" in
            check-core-compat)
                echo "║   ✗ Module-Core Compatibility Failed   ║"
                ;;
            check-module-core-imports)
                echo "║   ✗ Module-Core Import Linter Failed   ║"
                ;;
            check-module-app-declaration)
                echo "║   ✗ Module App Declaration Gate Failed ║"
                ;;
            check-org-context-primitives)
                echo "║   ✗ Org-Context Primitives Gate Failed  ║"
                ;;
            check-csrf-exempt)
                echo "║   ✗ CSRF-Exempt Gate Failed            ║"
                ;;
            check-commit-testimony)
                echo "║   ✗ Commit Testimony Gate Failed        ║"
                ;;
            check-project-contract-vintage)
                echo "║   ✗ Project Contract Vintage Failed     ║"
                ;;
            check-dependency-vulnerabilities)
                echo "║   ✗ Dependency Vulnerability Gate Failed║"
                ;;
            check-security-static-analysis)
                echo "║   ✗ Security Static-Analysis Gate Failed║"
                ;;
            *)
                printf '║   ✗ %-36s║\n' "$target Failed"
                ;;
        esac
        echo "╚════════════════════════════════════════╝"
        exit 1
    fi
    echo "$LOCAL_GATE_SUCCESS"
}

run_static_gates_serial() {
    # The fail-fast alternative to the parallel fan-out, selected by
    # _QS_CI_PARALLEL=0: each stage runs to completion before the next, and the
    # first failure stops the run. The registry gates, including
    # check-gate-suites, still own the scripts harness suites.
    local FAILED=false

    echo "[2/${TOTAL_STAGES}] Running linters (ruff)..."
    make lint
    echo "✓ Linting passed"

    local i
    for i in "${!LOCAL_CONFORMANCE_GATE_TARGETS[@]}"; do
        run_serial_conformance_gate \
            "${LOCAL_CONFORMANCE_GATE_IDS[$i]}" \
            "${LOCAL_CONFORMANCE_GATE_STAGES[$i]}" \
            "${LOCAL_CONFORMANCE_GATE_TARGETS[$i]}"
    done

    echo ""
    echo "[8/${TOTAL_STAGES}] Running type checks (mypy)..."
    make typecheck
    echo "✓ Type checks passed"

    echo ""
    echo "[9/${TOTAL_STAGES}] Running rendered frontend lint..."
    run_frontend_lint || FAILED=true
    if [ "$FAILED" = true ]; then
        echo ""
        echo "╔════════════════════════════════════════╗"
        echo "║   ✗ Frontend Lint Failed               ║"
        echo "╚════════════════════════════════════════╝"
        exit 1
    fi
    echo "✓ Rendered frontend lint passed"
}

launch_static_gate() {
    local stage_id="$1"
    local stage_number="$2"
    local description="$3"
    local success_message="$4"
    local failure_label="$5"
    shift 5

    STATIC_STAGE_NAMES+=("$stage_id")
    STATIC_FAILURE_LABELS+=("$failure_label")
    WORKER_ORDER+=("$stage_id")
    (
        # Backgrounded Bash jobs inherit the parent's ignored INT disposition.
        # Restore normal signal defaults so the gate's own deterministic signal
        # tests can deliver INT to their foreground child process groups.
        trap - HUP INT TERM
        echo "[$stage_number/${TOTAL_STAGES}] $description"
        # run_static_gates_parallel is intentionally called in a conditional
        # so its aggregate status can be handled without set -e exiting before
        # all workers are joined. Capture each worker command explicitly.
        set +e
        "$@"
        gate_exit=$?
        set -e
        if [ "$gate_exit" -ne 0 ]; then
            exit "$gate_exit"
        fi
        echo "$success_message"
    ) > "$WORKER_TEMP_DIR/log_${stage_id}" 2>&1 &
    WORKER_PIDS+=("$!")
}

report_static_failure_banner() {
    case "$1" in
        lint)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Linting Failed                     ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        core-compat|check-core-compat)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Module-Core Compatibility Failed   ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        module-core-imports|check-module-core-imports)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Module-Core Import Linter Failed   ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        module-app-declaration|check-module-app-declaration)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Module App Declaration Gate Failed ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        org-context|check-org-context-primitives)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Org-Context Primitives Gate Failed  ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        csrf-exempt|check-csrf-exempt)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ CSRF-Exempt Gate Failed            ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        commit-testimony|check-commit-testimony)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Commit Testimony Gate Failed       ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        check-gate-suites)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Registered Script Suites Failed    ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        check-workflow-security)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Workflow Security Gate Failed      ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        check-secret-scanning)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Secret Scanning Gate Failed        ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        check-module-conventions)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Module Conventions Gate Failed     ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        quality)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Quality Thresholds Gate Failed     ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        typecheck)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Type Checks Failed                 ║"
            echo "╚════════════════════════════════════════╝"
            ;;
        frontend-lint)
            echo "╔════════════════════════════════════════╗"
            echo "║   ✗ Frontend Lint Failed               ║"
            echo "╚════════════════════════════════════════╝"
            ;;
    esac
}

run_static_gates_parallel() {
    local i
    local target
    local worker_exit
    local failed_count=0

    WORKER_TEMP_DIR="$(mktemp -d)"
    WORKER_PIDS=()
    WORKER_ORDER=()
    STATIC_STAGE_NAMES=()
    STATIC_FAILURE_LABELS=()
    STATIC_EXIT_CODES=()
    save_worker_traps

    # Every independent static gate is launched before any wait. Rendered
    # frontend lint is a separate stage-9 worker; its declaration order is kept
    # in replay/failure attribution. The scripts harness suites run only through
    # the registered check-gate-suites gate, so they are not separate workers.
    launch_static_gate lint 2 "Running linters (ruff)..." "✓ Linting passed" "Linting" \
        make lint
    for i in "${!LOCAL_CONFORMANCE_GATE_TARGETS[@]}"; do
        target="${LOCAL_CONFORMANCE_GATE_TARGETS[$i]}"
        describe_local_conformance_gate "$target"
        launch_static_gate "$target" "${LOCAL_CONFORMANCE_GATE_STAGES[$i]}" \
            "$LOCAL_GATE_DESCRIPTION" "$LOCAL_GATE_SUCCESS" "$LOCAL_GATE_FAILURE_LABEL" \
            make "$target"
    done
    launch_static_gate typecheck 8 "Running type checks (mypy)..." "✓ Type checks passed" \
        "Type Checks" \
        make typecheck
    launch_static_gate frontend-lint 9 "Running rendered frontend lint..." \
        "✓ Rendered frontend lint passed" "Frontend Lint" run_frontend_lint

    # Join in declaration order so every worker exit code is retained even
    # when several gates fail. Output is replayed only after all joins.
    for i in "${!WORKER_PIDS[@]}"; do
        WORKER_WAIT_PID="${WORKER_PIDS[$i]}"
        # Remove the PID from the pending-worker set before wait. The signal
        # handler tracks this one separately and checks actual shell job
        # ownership, so a signal delivered after reap cannot target a stale
        # array entry or a later PID reuse.
        unset 'WORKER_PIDS[i]'
        worker_exit=0
        wait "$WORKER_WAIT_PID" || worker_exit=$?
        STATIC_EXIT_CODES[$i]="$worker_exit"
        WORKER_WAIT_PID=""
    done
    WORKER_PIDS=()
    restore_worker_traps

    _qs_replay_worker_logs "$WORKER_TEMP_DIR"

    for i in "${!STATIC_STAGE_NAMES[@]}"; do
        if [ "${STATIC_EXIT_CODES[$i]}" -ne 0 ]; then
            failed_count=$((failed_count + 1))
        fi
    done

    if [ "$failed_count" -ne 0 ]; then
        echo ""
        echo "Static gate failure attribution:"
        for i in "${!STATIC_STAGE_NAMES[@]}"; do
            if [ "${STATIC_EXIT_CODES[$i]}" -ne 0 ]; then
                echo "  ✗ ${STATIC_FAILURE_LABELS[$i]} (exit ${STATIC_EXIT_CODES[$i]})"
                report_static_failure_banner "${STATIC_STAGE_NAMES[$i]}"
            fi
        done
        echo ""
        echo "✗ ${failed_count} static CI gate(s) failed; database-dependent stages will not run."
        cleanup_temp_files
        WORKER_TEMP_DIR=""
        WORKER_ORDER=()
        return 1
    fi

    cleanup_temp_files
    WORKER_TEMP_DIR=""
    WORKER_ORDER=()
}

echo "[1/${TOTAL_STAGES}] Installing dependencies..."
if stage_enabled install; then
    trace_stage install
    poetry install --with dev
else
    echo "  (skipped)"
fi

# Static stages are deliberately database-free. Keep the lifecycle lease in
# this parent for the coverage/integration tail, but do not leak it into the
# hermetic subprocess tests that make up the static fan-out.
SAVED_LEASE="${_QS_POSTGRES_LEASE-}"
SAVED_LEASE_TOKEN="${_QS_POSTGRES_LEASE_TOKEN-}"
SAVED_LEASE_VALIDATED="${_QS_POSTGRES_LEASE_VALIDATED-}"
SAVED_PGHOST="${PGHOST-}"
SAVED_PGPORT="${PGPORT-}"
unset _QS_POSTGRES_LEASE _QS_POSTGRES_LEASE_TOKEN \
    _QS_POSTGRES_LEASE_VALIDATED PGHOST PGPORT

if stage_enabled static; then
    trace_stage static
    if [ "${_QS_CI_PARALLEL:-1}" = "0" ]; then
        run_static_gates_serial
    else
        run_static_gates_parallel || exit 1
    fi
else
    echo ""
    echo "Skipping static gate stages (lint, typecheck, and the registered gates)."
fi

if [ -n "$SAVED_LEASE" ]; then export _QS_POSTGRES_LEASE="$SAVED_LEASE"; else unset _QS_POSTGRES_LEASE; fi
if [ -n "$SAVED_LEASE_TOKEN" ]; then export _QS_POSTGRES_LEASE_TOKEN="$SAVED_LEASE_TOKEN"; else unset _QS_POSTGRES_LEASE_TOKEN; fi
if [ -n "$SAVED_LEASE_VALIDATED" ]; then export _QS_POSTGRES_LEASE_VALIDATED="$SAVED_LEASE_VALIDATED"; else unset _QS_POSTGRES_LEASE_VALIDATED; fi
if [ -n "$SAVED_PGHOST" ]; then export PGHOST="$SAVED_PGHOST"; else unset PGHOST; fi
if [ -n "$SAVED_PGPORT" ]; then export PGPORT="$SAVED_PGPORT"; else unset PGPORT; fi

# Track overall status for the serial stages that follow the static fan-out.
FAILED=false

# --- Database-dependent stages: coverage and integration -------------------
#
# Both stages use the PostgreSQL lease and, today, the same backups test
# database.  When both are selected the coverage stage runs the backups suite
# once (its Phase 2 now measures core + backups) and hands the data to the
# integration stage, which rebuilds the module mean/floor from it instead of
# running the suite again.  That makes a safe overlap possible; the default is
# concurrent, and _QS_CI_PARALLEL=0 keeps the old serial order.
COVERAGE_HANDOFF_ENABLED=false
INTEGRATION_JOB_CAP=""
COMPUTED_COVERAGE_WORKERS=""
DB_STAGE_OVERLAP=true
DB_STAGE_OVERLAP_REASON=""
MAX_MODULE_WORKERS_UNREADABLE=false
MODULE_WORKER_COSTS=()
PAIRED_RETRY_COVERAGE_FAILED=false

compute_coverage_worker_budget() {
    local raw="${PYTEST_XDIST_WORKERS:-}"
    local cpus
    local memgb
    local budget
    case "$raw" in
        '')
            cpus="$(nproc 2>/dev/null || echo 4)"
            memgb="$(awk '/MemAvailable/{printf "%d", $2/1024/1024}' /proc/meminfo 2>/dev/null || echo 8)"
            budget="$cpus"
            [ "$memgb" -lt "$budget" ] && budget="$memgb"
            [ "$budget" -gt 16 ] && budget=16
            [ "$budget" -lt 1 ] && budget=1
            ;;
        0|off|serial|none)
            budget=0
            ;;
        auto|logical)
            budget="$(nproc 2>/dev/null || echo 4)"
            ;;
        *[!0-9]*)
            # pytest owns the error for an unknown value; assume one worker for
            # the overlap budget so the second stage is not over-subscribed.
            budget=1
            ;;
        *)
            budget=$((10#$raw))
            ;;
    esac
    printf '%s\n' "$budget"
}

read_module_worker_costs() {
    local counts
    local module
    local workers
    local tests_dir
    local -A declared=()
    MODULE_WORKER_COSTS=()
    if ! counts=$("${PROJECT_PYTHON[@]}" "$ROOT/scripts/_integration_worker_counts.py" 2>/dev/null); then
        MAX_MODULE_WORKERS_UNREADABLE=true
        return 0
    fi
    while read -r module workers _; do
        case "$workers" in ''|*[!0-9]*) continue ;; esac
        declared["$module"]="$workers"
    done <<< "$counts"
    for tests_dir in "$ROOT"/quickscale_modules/*/tests; do
        [ -d "$tests_dir" ] || continue
        module="$(basename "$(dirname "$tests_dir")")"
        # The coverage stage owns the single backups run when both stages are
        # selected; the integration stage never launches that worker then, so
        # its declaration must not consume the integration share.
        [ "$module" = "backups" ] && continue
        MODULE_WORKER_COSTS+=("${declared[$module]:-1}")
    done
    return 0
}

coverage_phase_processes() {
    local workers="$1"
    case "$workers" in
        0|1)
            # Phase 1, UI kit and backups each run one process concurrently.
            printf '3\n'
            ;;
        *)
            # run_coverage_phases.sh gives Phase 1 workers-1, the UI kit one
            # and backups one for normal values.  Its digit-count guard (more
            # than six digits) forwards an absurd value instead of splitting.
            # These are worker slots; pytest's controller processes are not
            # counted.
            if [ "${#workers}" -gt 6 ]; then
                printf '%s\n' "$((workers + 2))"
            else
                printf '%s\n' "$((workers + 1))"
            fi
            ;;
    esac
}

compute_db_stage_budgets() {
    local raw="${PYTEST_XDIST_WORKERS:-}"
    local coverage_budget
    local original_coverage_budget
    local coverage_processes
    local cpus
    local integration_available
    local max_module_workers=1
    local shortfall
    local cost
    local cost_sum
    local cap
    local -a sorted_costs=()
    case "$raw" in
        ''|auto|logical|off|serial|none) : ;;
        *[!0-9]*)
            # Leave the coverage lane to reject its own invalid value; keep the
            # integration lane from fanning out beside it.
            COMPUTED_COVERAGE_WORKERS=""
            INTEGRATION_JOB_CAP=1
            return 0
            ;;
    esac
    cpus="$(nproc 2>/dev/null || echo 4)"
    coverage_budget="$(compute_coverage_worker_budget)"
    original_coverage_budget="$coverage_budget"
    read_module_worker_costs
    for cost in "${MODULE_WORKER_COSTS[@]:-}"; do
        [ -n "$cost" ] || continue
        [ "$cost" -gt "$max_module_workers" ] && max_module_workers="$cost"
    done
    if [ "$MAX_MODULE_WORKERS_UNREADABLE" = true ]; then
        DB_STAGE_OVERLAP=false
        DB_STAGE_OVERLAP_REASON="integration worker declaration unreadable"
        COMPUTED_COVERAGE_WORKERS="$original_coverage_budget"
        INTEGRATION_JOB_CAP=""
        return 0
    fi
    coverage_processes="$(coverage_phase_processes "$coverage_budget")"
    integration_available=$((cpus - coverage_processes))
    if [ "$integration_available" -lt "$max_module_workers" ]; then
        # A module's declared xdist fan-out is the integration lane's floor;
        # take the shortfall from coverage so both stages fit the host.
        shortfall=$((max_module_workers - integration_available))
        coverage_budget=$((coverage_budget - shortfall))
        [ "$coverage_budget" -lt 1 ] && coverage_budget=1
        coverage_processes="$(coverage_phase_processes "$coverage_budget")"
        integration_available=$((cpus - coverage_processes))
    fi
    if [ $((coverage_processes + max_module_workers)) -gt "$cpus" ]; then
        # Even the smallest concurrent coverage lane plus one module's declared
        # fan-out cannot fit: keep the serial order, still handing the single
        # backups run from coverage to integration.
        DB_STAGE_OVERLAP=false
        DB_STAGE_OVERLAP_REASON="Host worker budget cannot fit both database stages at once"
        COMPUTED_COVERAGE_WORKERS="$original_coverage_budget"
        INTEGRATION_JOB_CAP=""
        return 0
    fi
    # `_QS_INTEGRATION_JOBS` counts modules, not their xdist workers.  Several
    # declared modules can run together, so the worst case is the sum of the
    # largest admitted fan-outs; take the largest module count whose costs fit.
    mapfile -t sorted_costs < <(printf '%s\n' "${MODULE_WORKER_COSTS[@]:-}" | sort -rn)
    cap=0
    cost_sum=0
    for cost in "${sorted_costs[@]:-}"; do
        [ -n "$cost" ] || continue
        if [ $((cost_sum + cost)) -le "$integration_available" ]; then
            cost_sum=$((cost_sum + cost))
            cap=$((cap + 1))
        else
            break
        fi
    done
    if [ "$cap" -lt 1 ]; then
        # Even the smallest module fan-out cannot fit beside coverage.
        DB_STAGE_OVERLAP=false
        DB_STAGE_OVERLAP_REASON="Host worker budget cannot fit both database stages at once"
        COMPUTED_COVERAGE_WORKERS="$original_coverage_budget"
        INTEGRATION_JOB_CAP=""
        return 0
    fi
    COMPUTED_COVERAGE_WORKERS="$coverage_budget"
    INTEGRATION_JOB_CAP="$cap"
    if [ -n "${_QS_INTEGRATION_JOBS:-}" ]; then
        case "$_QS_INTEGRATION_JOBS" in
            ''|*[!0-9]*) : ;;
            *)
                # A positive caller limit is an upper bound, never permission
                # to bypass the host-fit share; 0 keeps the computed share.
                if [ "$_QS_INTEGRATION_JOBS" -gt 0 ] && [ "$_QS_INTEGRATION_JOBS" -lt "$INTEGRATION_JOB_CAP" ]; then
                    INTEGRATION_JOB_CAP="$_QS_INTEGRATION_JOBS"
                fi
                ;;
        esac
    fi
    return 0
}

report_database_stage_failure() {
    local stage="$1"
    echo ""
    echo "╔════════════════════════════════════════╗"
    case "$stage" in
        coverage)
            echo "║   ✗ Coverage Checks Failed             ║"
            ;;
        integration)
            echo "║   ✗ Integration Tests Failed           ║"
            ;;
    esac
    echo "╚════════════════════════════════════════╝"
}

write_coverage_handoff_marker() {
    local coverage_exit="$1"
    if [ "$COVERAGE_HANDOFF_ENABLED" = true ]; then
        printf 'exit=%s\n' "$coverage_exit" > "$COVERAGE_HANDOFF_DIR/coverage-stage.done.tmp"
        mv "$COVERAGE_HANDOFF_DIR/coverage-stage.done.tmp" "$COVERAGE_HANDOFF_DIR/coverage-stage.done"
    fi
}

write_db_stage_results() {
    local coverage_result="$1"
    local integration_result="$2"
    if [ -n "${_QS_CI_STAGE_RESULT_FILE:-}" ]; then
        printf 'coverage=%s\nintegration=%s\n' "$coverage_result" "$integration_result" > "$_QS_CI_STAGE_RESULT_FILE.tmp"
        mv "$_QS_CI_STAGE_RESULT_FILE.tmp" "$_QS_CI_STAGE_RESULT_FILE"
    fi
}

run_coverage_stage() {
    if [ "$COVERAGE_HANDOFF_ENABLED" = true ]; then
        if [ -n "$COMPUTED_COVERAGE_WORKERS" ]; then
            # A command-line assignment is authoritative over the caller's
            # PYTEST_XDIST_WORKERS propagated through MAKEFLAGS; an environment
            # assignment would lose to a `make ci PYTEST_XDIST_WORKERS=...`.
            _QS_CI_COVERAGE_DIR="$COVERAGE_HANDOFF_DIR" \
                make test-cov REQUIRE_BACKUPS_COVERAGE=1 \
                PYTEST_XDIST_WORKERS="$COMPUTED_COVERAGE_WORKERS"
        else
            _QS_CI_COVERAGE_DIR="$COVERAGE_HANDOFF_DIR" make test-cov REQUIRE_BACKUPS_COVERAGE=1
        fi
    else
        make test-cov REQUIRE_BACKUPS_COVERAGE=1
    fi
}

run_integration_stage() {
    if [ "$COVERAGE_HANDOFF_ENABLED" = true ]; then
        _QS_BACKUPS_COVERAGE_DIR="$COVERAGE_HANDOFF_DIR" \
            _QS_INTEGRATION_JOBS="${INTEGRATION_JOB_CAP:-${_QS_INTEGRATION_JOBS:-}}" \
            ./scripts/test_integration.sh
    else
        ./scripts/test_integration.sh
    fi
}

# `make test-cov` reports here whether the coverage policy itself passed.
if stage_enabled coverage; then
    COVERAGE_GATE_STATUS="$(mktemp "${TMPDIR:-/tmp}/quickscale-ci-coverage-gate.XXXXXX")"
    export _QS_COVERAGE_GATE_STATUS="$COVERAGE_GATE_STATUS"
fi

if stage_enabled coverage && stage_enabled integration; then
    COVERAGE_HANDOFF_ENABLED=true
    COVERAGE_HANDOFF_DIR="$(mktemp -d "${TMPDIR:-/tmp}/quickscale-ci-coverage.XXXXXX")"
    if [ "${_QS_CI_PARALLEL:-1}" != "0" ]; then
        if [ -n "${_QS_INTEGRATION_JOBS:-}" ]; then
            if ! qs_validate_jobs "$_QS_INTEGRATION_JOBS" >/dev/null; then
                exit 2
            fi
        fi
        compute_db_stage_budgets
    fi
fi

if stage_enabled coverage && stage_enabled integration && [ "${_QS_CI_PARALLEL:-1}" != "0" ] && [ "$DB_STAGE_OVERLAP" = true ]; then
    echo ""
    echo "[10/${TOTAL_STAGES}] Running coverage checks (core + CLI + UI kit + backups)..."
    echo "[11/${TOTAL_STAGES}] Running integration tests..."
    echo "  The two stages overlap; the backups suite runs once in the coverage stage."
    if [ -n "$INTEGRATION_JOB_CAP" ]; then
        echo "  Integration module slots are capped at ${INTEGRATION_JOB_CAP} (with declared xdist fan-out) while coverage runs."
    fi
    mark_stage_start coverage
    mark_stage_start integration
    DB_STAGE_PIDS_READY=false
    DB_PENDING_SIGNAL=""
    DB_TRAP_TERM=$(trap -p TERM)
    DB_TRAP_INT=$(trap -p INT)
    DB_TRAP_HUP=$(trap -p HUP)
    trap '_handle_db_stage_signal TERM' TERM
    trap '_handle_db_stage_signal INT' INT
    trap '_handle_db_stage_signal HUP' HUP
    DATABASE_STAGE_TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/quickscale-ci-db.XXXXXX")"
    coverage_log="$DATABASE_STAGE_TEMP_DIR/coverage.log"
    integration_log="$DATABASE_STAGE_TEMP_DIR/integration.log"
    # Each stage gets its own session/process group.  The provisioner signals
    # the CI's process group on interruption; without this the wrappers would
    # die before the handler could observe their descendant trees.
    export COVERAGE_HANDOFF_ENABLED COMPUTED_COVERAGE_WORKERS COVERAGE_HANDOFF_DIR INTEGRATION_JOB_CAP
    export -f run_coverage_stage run_integration_stage
    if command -v setsid >/dev/null 2>&1; then
        setsid --wait env --default-signal=HUP --default-signal=INT --default-signal=TERM \
            bash -c 'set -euo pipefail; trap - HUP INT TERM; run_coverage_stage' > "$coverage_log" 2>&1 &
        COVERAGE_STAGE_PID=$!
        setsid --wait env --default-signal=HUP --default-signal=INT --default-signal=TERM \
            bash -c 'set -euo pipefail; trap - HUP INT TERM; run_integration_stage' > "$integration_log" 2>&1 &
        INTEGRATION_STAGE_PID=$!
    else
        ( trap - HUP INT TERM; run_coverage_stage ) > "$coverage_log" 2>&1 &
        COVERAGE_STAGE_PID=$!
        ( trap - HUP INT TERM; run_integration_stage ) > "$integration_log" 2>&1 &
        INTEGRATION_STAGE_PID=$!
    fi
    DB_STAGE_PIDS_READY=true
    if [ -n "$DB_PENDING_SIGNAL" ]; then
        _handle_db_stage_signal "$DB_PENDING_SIGNAL"
    fi
    coverage_pid="$COVERAGE_STAGE_PID"
    integration_pid="$INTEGRATION_STAGE_PID"
    coverage_exit=0
    wait "$coverage_pid" || coverage_exit=$?
    write_coverage_handoff_marker "$coverage_exit"
    integration_exit=0
    wait "$integration_pid" || integration_exit=$?
    write_db_stage_results "$coverage_exit" "$integration_exit"
    COVERAGE_STAGE_PID=""
    INTEGRATION_STAGE_PID=""
    if [ -n "$DB_TRAP_TERM" ]; then eval "$DB_TRAP_TERM"; else trap - TERM; fi
    if [ -n "$DB_TRAP_INT" ]; then eval "$DB_TRAP_INT"; else trap - INT; fi
    if [ -n "$DB_TRAP_HUP" ]; then eval "$DB_TRAP_HUP"; else trap - HUP; fi
    DB_TRAP_TERM=""
    DB_TRAP_INT=""
    DB_TRAP_HUP=""
    # Keep the DB handler authoritative until the original traps are back: a
    # signal in that window must not fall through to a success message.
    DB_STAGE_PIDS_READY=false
    cat "$coverage_log"
    cat "$integration_log"
    if [ "$coverage_exit" -ne 0 ] || [ "$integration_exit" -ne 0 ]; then
        echo ""
        echo "Database stage failure attribution:"
        if [ "$coverage_exit" -ne 0 ]; then
            echo "  ✗ Coverage Checks (exit ${coverage_exit})"
            report_database_stage_failure coverage
            record_stage_failure coverage
        fi
        if [ "$integration_exit" -ne 0 ]; then
            echo "  ✗ Integration Tests (exit ${integration_exit})"
            report_database_stage_failure integration
            record_stage_failure integration
        fi
        exit 1
    fi
    echo "✓ Combined coverage checks passed (90% equal-weight package mean, 80% per-file)"
    echo "✓ Integration tests passed"
else
    if stage_enabled coverage && stage_enabled integration && [ "${_QS_CI_PARALLEL:-1}" != "0" ]; then
        echo ""
        echo "  ${DB_STAGE_OVERLAP_REASON:-Host worker budget cannot fit both database stages at once}; keeping the serial order."
    fi
    if stage_enabled coverage; then
        echo ""
        echo "[10/${TOTAL_STAGES}] Running coverage checks (core + CLI + UI kit + backups)..."
        mark_stage_start coverage
        coverage_exit=0
        run_coverage_stage || coverage_exit=$?
        write_coverage_handoff_marker "$coverage_exit"
        write_db_stage_results "$coverage_exit" "skipped"

        if [ "$coverage_exit" -ne 0 ]; then
            FAILED=true
            record_stage_failure coverage
            report_database_stage_failure coverage
            if [ "${_QS_CI_PAIRED_RETRY:-0}" != "1" ]; then
                exit 1
            fi
            # A paired retry must still evaluate integration against the
            # single backups handoff; ordinary serial CI keeps its stop rule.
            PAIRED_RETRY_COVERAGE_FAILED=true
        else
            echo "✓ Combined coverage checks passed (90% equal-weight package mean, 80% per-file)"
        fi
    fi

    if stage_enabled integration; then
        echo ""
        echo "[11/${TOTAL_STAGES}] Running integration tests..."
        mark_stage_start integration
        integration_exit=0
        run_integration_stage || integration_exit=$?
        if [ "${coverage_exit:-}" != "" ]; then
            write_db_stage_results "$coverage_exit" "$integration_exit"
        else
            write_db_stage_results "skipped" "$integration_exit"
        fi
        if [ "$integration_exit" -ne 0 ]; then
            FAILED=true
            record_stage_failure integration
            report_database_stage_failure integration
            exit 1
        fi
        echo "✓ Integration tests passed"
    fi
    if [ "$PAIRED_RETRY_COVERAGE_FAILED" = true ]; then
        echo ""
        echo "Coverage failed independently; the paired retry still evaluated integration against the single backups handoff."
        exit 1
    fi
fi

# Optional E2E tests
if stage_enabled e2e; then
    echo ""
    echo "[12/${TOTAL_STAGES}] Running E2E tests (this may take several minutes)..."
    mark_stage_start e2e
    ./scripts/test_e2e.sh || FAILED=true

    if [ "$FAILED" = true ]; then
        record_stage_failure e2e
        echo ""
        echo "╔════════════════════════════════════════╗"
        echo "║   ✗ E2E Tests Failed                   ║"
        echo "╚════════════════════════════════════════╝"
        exit 1
    fi
    echo "✓ E2E tests passed"
else
    echo ""
    echo "Skipping E2E tests (use --e2e to include)"
fi

echo ""
if [ "$PARTIAL_RUN" = true ]; then
    echo "╔════════════════════════════════════════╗"
    echo "║   ⚠ PARTIAL CI — NOT a full pass       ║"
    echo "╚════════════════════════════════════════╝"
    echo ""
    echo "Stages run:     $SELECTED_STAGES"
    echo "Stages skipped: ${SKIPPED_STAGES:-none}"
    echo ""
    echo "A skipped stage may cover the code you just changed, so this result"
    echo "does not authorise a push. Run './scripts/check_ci_locally.sh' in full"
    echo "before pushing to GitHub."
else
    echo "╔════════════════════════════════════════╗"
    echo "║   ✓ All CI Checks Passed!              ║"
    echo "╚════════════════════════════════════════╝"
    echo ""
    echo "Ready to push to GitHub."
fi
