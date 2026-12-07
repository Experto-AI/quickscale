#!/usr/bin/env bash
set -euo pipefail

# Concurrent section fan-out for `make test-unit` (SA607).
#
# Usage (from the repository root, normally through `make test-unit`):
#   PYTHON='poetry run python' \
#   UNIT_SECTIONS='core cli ui' \
#   PYTEST_XDIST_WORKERS=<total> \
#   PYTEST_TIMEOUT_ARGS='--timeout=120 --timeout-method=thread' \
#   WS_TESTS_core=quickscale_core/tests \
#   WS_TESTS_cli=quickscale_cli/tests \
#   WS_TESTS_ui=quickscale_ui/tests \
#   CORE_UNIT_COV_ARGS='...' CLI_UNIT_COV_ARGS='...' UI_UNIT_COV_ARGS='...' \
#   [QUIET=1] scripts/run_unit_sections.sh
#
# Each section is one pytest-xdist pool.  The total worker budget
# (PYTEST_XDIST_WORKERS) is split across the selected sections: the UI kit gets
# one worker, the CLI keeps at least three (its slowest file is loadfile-pinned
# and the rest of the suite needs two more workers to finish beside it), and
# core takes the remainder.  At least eight workers are required; below that
# the serial recipe is faster.  Every pool writes its own COVERAGE_FILE under a
# temp directory, so concurrent pytest-cov runs cannot erase each other's data,
# and its own --cov-report files come from the caller's per-section coverage
# arguments.  Logs replay in section order after the join; under QUIET only the
# failing sections' logs replay.  INT/TERM/HUP terminate every worker tree
# before exit.  The worker bookkeeping is shared with the other fan-out runners
# through scripts/_qs_jobs.sh.

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
# shellcheck source=./_qs_jobs.sh
source "$ROOT/scripts/_qs_jobs.sh"

PYTHON_COMMAND="${PYTHON:-poetry run python}"
TOTAL_WORKERS="${PYTEST_XDIST_WORKERS:-}"
SECTION_SPEC="${UNIT_SECTIONS:-}"
QUIET_REPLAY="${QUIET:-}"
CORE_UNIT_COV_ARGS="${CORE_UNIT_COV_ARGS:-}"
CLI_UNIT_COV_ARGS="${CLI_UNIT_COV_ARGS:-}"
UI_UNIT_COV_ARGS="${UI_UNIT_COV_ARGS:-}"
WS_TESTS_core="${WS_TESTS_core:-}"
WS_TESTS_cli="${WS_TESTS_cli:-}"
WS_TESTS_ui="${WS_TESTS_ui:-}"
UNIT_FAILED_SECTIONS_FILE="${UNIT_FAILED_SECTIONS_FILE:-}"

usage_error() {
    echo "Error: $*" >&2
    exit 2
}

[ -n "$SECTION_SPEC" ] || usage_error "UNIT_SECTIONS is required (core, cli, ui)."
case "$TOTAL_WORKERS" in
    ''|*[!0-9]*)
        usage_error "PYTEST_XDIST_WORKERS must be a positive integer, got '${TOTAL_WORKERS}'."
        ;;
esac
# Bash arithmetic reads a leading zero as octal; the make knob is decimal.
TOTAL_WORKERS=$((10#$TOTAL_WORKERS))
[ "$TOTAL_WORKERS" -ge 1 ] || usage_error \
    "PYTEST_XDIST_WORKERS must be a positive integer, got '${TOTAL_WORKERS}'."

read -r -a PYTHON_CMD <<< "$PYTHON_COMMAND"
[ "${#PYTHON_CMD[@]}" -gt 0 ] || usage_error "PYTHON is empty."
TIMEOUT_ARGS=()
if [ -n "${PYTEST_TIMEOUT_ARGS:-}" ]; then
    read -r -a TIMEOUT_ARGS <<< "$PYTEST_TIMEOUT_ARGS"
fi

SECTIONS=()
HAS_CORE=0
HAS_CLI=0
HAS_UI=0
for section in $SECTION_SPEC; do
    case "$section" in
        core) HAS_CORE=1 ;;
        cli) HAS_CLI=1 ;;
        ui) HAS_UI=1 ;;
        *) usage_error "unknown unit section '${section}'." ;;
    esac
    SECTIONS+=("$section")
done
[ "${#SECTIONS[@]}" -ge 2 ] || usage_error "needs at least two sections; use the serial target for one."
[ "$TOTAL_WORKERS" -ge 8 ] || usage_error \
    "needs at least 8 workers; the serial recipe is faster below that."
[ "$TOTAL_WORKERS" -ge "${#SECTIONS[@]}" ] || usage_error \
    "PYTEST_XDIST_WORKERS=${TOTAL_WORKERS} is below the ${#SECTIONS[@]} selected sections."

UI_WORKERS=0
if [ "$HAS_UI" = 1 ]; then
    UI_WORKERS=1
fi
REMAINING_WORKERS=$((TOTAL_WORKERS - UI_WORKERS))
[ "$REMAINING_WORKERS" -ge 1 ] || usage_error "no workers remain for core/CLI."

CORE_WORKERS=0
CLI_WORKERS=0
if [ "$HAS_CORE" = 1 ] && [ "$HAS_CLI" = 1 ]; then
    # Three CLI workers minimum: one carries the loadfile-pinned slow file and
    # two split the rest.  Core keeps the remainder.
    CLI_WORKERS=$((REMAINING_WORKERS / 3))
    if [ "$CLI_WORKERS" -lt 3 ]; then
        CLI_WORKERS=3
    fi
    if [ "$CLI_WORKERS" -ge "$REMAINING_WORKERS" ]; then
        CLI_WORKERS=$((REMAINING_WORKERS - 1))
    fi
    CORE_WORKERS=$((REMAINING_WORKERS - CLI_WORKERS))
elif [ "$HAS_CORE" = 1 ]; then
    CORE_WORKERS=$REMAINING_WORKERS
else
    CLI_WORKERS=$REMAINING_WORKERS
fi

workers_for() {
    case "$1" in
        core) printf '%s' "$CORE_WORKERS" ;;
        cli) printf '%s' "$CLI_WORKERS" ;;
        ui) printf '%s' "$UI_WORKERS" ;;
    esac
}

tests_for() {
    case "$1" in
        core) printf '%s' "$WS_TESTS_core" ;;
        cli) printf '%s' "$WS_TESTS_cli" ;;
        ui) printf '%s' "$WS_TESTS_ui" ;;
    esac
}

coverage_args_for() {
    case "$1" in
        core) printf '%s' "$CORE_UNIT_COV_ARGS" ;;
        cli) printf '%s' "$CLI_UNIT_COV_ARGS" ;;
        ui) printf '%s' "$UI_UNIT_COV_ARGS" ;;
    esac
}

markers_for() {
    case "$1" in
        core|cli) printf '%s' "not integration and not e2e" ;;
        ui) printf '%s' "not integration and not e2e and not browser" ;;
    esac
}

# Validate every selected section before launching a single worker, so a
# missing test directory cannot leave half a fan-out running.
for section in "${SECTIONS[@]}"; do
    [ -n "$(tests_for "$section")" ] || usage_error "WS_TESTS_${section} is empty."
done

WORKER_TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/quickscale-unit-sections.XXXXXX")"
WORKER_PIDS=()
WORKER_ORDER=()
WORKER_WAIT_PID=""
WATCHDOG_PID=""

cleanup_temp_files() {
    if [ -n "${WATCHDOG_PID:-}" ]; then
        kill "$WATCHDOG_PID" 2>/dev/null || true
        WATCHDOG_PID=""
    fi
    if [ -n "${WORKER_TEMP_DIR:-}" ] && [ -d "$WORKER_TEMP_DIR" ]; then
        rm -rf "$WORKER_TEMP_DIR"
    fi
}

trap cleanup_temp_files EXIT
trap '_handle_worker_signal TERM 143' TERM
trap '_handle_worker_signal INT 130' INT
trap '_handle_worker_signal HUP 129' HUP

cd "$ROOT"

for section in "${SECTIONS[@]}"; do
    cov_args=()
    read -r -a cov_args <<< "$(coverage_args_for "$section")"
    cmd=(
        "${PYTHON_CMD[@]}"
        -m pytest "$(tests_for "$section")"
        -q --tb=short
        -m "$(markers_for "$section")"
    )
    case "$section" in
        # The per-package addopts carried these; clearing addopts to isolate
        # the HTML report means restating them for the packages that had them.
        core|cli) cmd+=(--strict-markers --strict-config) ;;
    esac
    cmd+=(-n "$(workers_for "$section")" --dist loadfile)
    if [ "${#TIMEOUT_ARGS[@]}" -gt 0 ]; then
        cmd+=("${TIMEOUT_ARGS[@]}")
    fi
    # addopts carries the default HTML report (and, for core, the coverage
    # flags); clearing it here keeps each section's report in its own file.
    cmd+=(-o addopts=)
    if [ "${#cov_args[@]}" -gt 0 ]; then
        cmd+=("${cov_args[@]}")
    fi

    WORKER_ORDER+=("$section")
    (
        export COVERAGE_FILE="$WORKER_TEMP_DIR/coverage_${section}"
        exec "${cmd[@]}"
    ) > "$WORKER_TEMP_DIR/log_${section}" 2>&1 &
    WORKER_PIDS+=("$!")
done

# A supervisor that signals only the make process relies on make's own signal
# handling: make does not forward that signal to its recipe, so the run keeps
# waiting (the pre-existing sequential recipe behaves the same way).  The
# supported cancellation is the process group (Ctrl-C or the CI job signal),
# which reaches this runner and its TERM trap.  When make does exit early, this
# watch also terminates the run so workers cannot outlive it.
MAKE_PID=""
if [ -n "${PPID:-}" ] && command -v ps >/dev/null 2>&1; then
    MAKE_PID="$(ps -o ppid= -p "$PPID" 2>/dev/null | tr -d '[:space:]')"
    case "$MAKE_PID" in
        ''|*[!0-9]*|1) MAKE_PID="" ;;
    esac
fi
if [ -n "$MAKE_PID" ]; then
    (
        while kill -0 "$MAKE_PID" 2>/dev/null; do
            sleep 1
        done
        kill -TERM "$$" 2>/dev/null || true
    ) &
    WATCHDOG_PID="$!"
fi

# Join in section order, keeping every exit code.  Each PID leaves the pending
# set before its wait so the signal handler never targets a reaped PID.
SECTION_EXIT_CODES=()
for i in "${!WORKER_ORDER[@]}"; do
    WORKER_WAIT_PID="${WORKER_PIDS[$i]}"
    WORKER_PIDS[i]=""
    section_status=0
    wait "$WORKER_WAIT_PID" || section_status=$?
    SECTION_EXIT_CODES[i]="$section_status"
    WORKER_WAIT_PID=""
done
WORKER_PIDS=()

FAILED_SECTIONS=()
for i in "${!WORKER_ORDER[@]}"; do
    if [ "${SECTION_EXIT_CODES[$i]}" -ne 0 ]; then
        FAILED_SECTIONS+=("${WORKER_ORDER[$i]} (exit ${SECTION_EXIT_CODES[$i]})")
    fi
done

# A section that misses its coverage threshold fails without leaving a failing
# node id, so the recorder cannot derive it from the pytest cache.  Report the
# failed section names to the caller's recorder.
if [ -n "$UNIT_FAILED_SECTIONS_FILE" ]; then
    if : > "$UNIT_FAILED_SECTIONS_FILE" 2>/dev/null; then
        for i in "${!WORKER_ORDER[@]}"; do
            if [ "${SECTION_EXIT_CODES[$i]}" -ne 0 ]; then
                printf '%s\n' "${WORKER_ORDER[$i]}" \
                    >> "$UNIT_FAILED_SECTIONS_FILE" 2>/dev/null || true
            fi
        done
    else
        echo "Warning: could not write ${UNIT_FAILED_SECTIONS_FILE}; make retry will use the pytest caches only." >&2
    fi
fi

if [ -n "$QUIET_REPLAY" ]; then
    for i in "${!WORKER_ORDER[@]}"; do
        if [ "${SECTION_EXIT_CODES[$i]}" -ne 0 ]; then
            cat "$WORKER_TEMP_DIR/log_${WORKER_ORDER[$i]}"
        fi
    done
else
    _qs_replay_worker_logs "$WORKER_TEMP_DIR"
fi

if [ "${#FAILED_SECTIONS[@]}" -ne 0 ]; then
    echo ""
    echo "✗ ${#FAILED_SECTIONS[@]} of ${#WORKER_ORDER[@]} unit section(s) failed:"
    for entry in "${FAILED_SECTIONS[@]}"; do
        echo "  ✗ $entry"
    done
    exit 1
fi

if [ -z "$QUIET_REPLAY" ]; then
    echo ""
    echo "✓ All ${#WORKER_ORDER[@]} unit sections passed"
fi
