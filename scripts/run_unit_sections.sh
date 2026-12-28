#!/usr/bin/env bash
set -euo pipefail

# Concurrent section fan-out for `make test-unit`.
#
# Usage (from the repository root, normally through `make test-unit`):
#   PYTHON='poetry run python' \
#   UNIT_SECTIONS='core cli ui' \
#   PYTEST_XDIST_WORKERS=<total> \
#   PYTEST_TIMEOUT_ARGS='--timeout=120 --timeout-method=signal' \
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
# failing sections' logs replay. INT/TERM/HUP and the no-output limit keep the
# section logs and report their tails and last active tests.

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
IDLE_SECONDS="${_QS_UNIT_IDLE_SECONDS:-600}"

usage_error() {
    echo "Error: $*" >&2
    exit 2
}

[[ "$IDLE_SECONDS" =~ ^[1-9][0-9]{0,8}$ ]] || usage_error \
    "_QS_UNIT_IDLE_SECONDS must be a positive number of seconds."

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
WATCHDOG_PID=""
KEEP_LOGS=1
SECTION_EXIT_CODES=()
LAST_OUTPUT=()
LOG_SIZES=()

cleanup_temp_files() {
    if [ -n "${WATCHDOG_PID:-}" ]; then
        kill "$WATCHDOG_PID" 2>/dev/null || true
        WATCHDOG_PID=""
    fi
    if [ "$KEEP_LOGS" = 0 ]; then
        rm -rf "$WORKER_TEMP_DIR"
    fi
}

show_active_tests() {
    local section="$1" active nodeid found=0
    echo "Running tests ($section; last reported by workers):" >&2
    for active in "$WORKER_TEMP_DIR/running_${section}"/active_*; do
        [[ "$active" != *.tmp ]] || continue
        if { IFS= read -r nodeid < "$active"; } 2>/dev/null; then
            printf '  %s: %s\n' "${active##*/active_}" "$nodeid" >&2
            found=1
        fi
    done
    [ "$found" = 1 ] || echo "  (none reported)" >&2
}

show_log_tails() {
    local section log
    echo "Unit section logs retained in $WORKER_TEMP_DIR" >&2
    for section in "${SECTIONS[@]}"; do
        log="$WORKER_TEMP_DIR/log_${section}"
        [ -f "$log" ] || continue
        printf '\n--- %s (last 20 lines) ---\n' "$log" >&2
        tail -n 20 "$log" >&2
    done
}

stop_section() {
    local pid="$1"
    # Reach children that started their own session before the controller
    # exits and they are reparented. Escalate within the owned section group.
    _kill_descendants "$pid" TERM
    kill -TERM -- "-$pid" 2>/dev/null || true
    if kill -0 -- "-$pid" 2>/dev/null; then
        sleep 1
        kill -KILL -- "-$pid" 2>/dev/null || true
    fi
    wait "$pid" 2>/dev/null || true
}

section_is_unfinished() {
    local pid="$1" job
    while read -r job; do
        [ "$job" != "$pid" ] || return 0
    done < <(jobs -pr; jobs -ps)
    return 1
}

handle_signal() {
    local signal_name="$1" exit_code="$2" i
    trap '' TERM INT HUP
    KEEP_LOGS=1
    echo "Received SIG${signal_name}; stopping unit sections." >&2
    for i in "${!WORKER_PIDS[@]}"; do
        if [ -n "${WORKER_PIDS[i]}" ]; then
            show_active_tests "${WORKER_ORDER[i]}"
        fi
    done
    for i in "${!WORKER_PIDS[@]}"; do
        if [ -n "${WORKER_PIDS[i]}" ]; then
            stop_section "${WORKER_PIDS[i]}"
        fi
    done
    show_log_tails
    exit "$exit_code"
}

trap cleanup_temp_files EXIT
trap 'handle_signal TERM 143' TERM
trap 'handle_signal INT 130' INT
trap 'handle_signal HUP 129' HUP

cd "$ROOT"
set -m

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
    cmd+=(-n "$(workers_for "$section")" --dist loadfile -p _unit_section_progress)
    if [ "${#TIMEOUT_ARGS[@]}" -gt 0 ]; then
        cmd+=("${TIMEOUT_ARGS[@]}")
    fi
    # addopts carries the default HTML report (and, for core, the coverage
    # flags); clearing it here keeps each section's report in its own file.
    cmd+=(-o addopts=)
    if [ "${#cov_args[@]}" -gt 0 ]; then
        cmd+=("${cov_args[@]}")
    fi

    mkdir "$WORKER_TEMP_DIR/running_${section}"
    WORKER_ORDER+=("$section")
    LAST_OUTPUT+=("$SECONDS")
    LOG_SIZES+=(0)
    (
        export COVERAGE_FILE="$WORKER_TEMP_DIR/coverage_${section}"
        export _QS_UNIT_PROGRESS_DIR="$WORKER_TEMP_DIR/running_${section}"
        export PYTHONPATH="$ROOT/scripts${PYTHONPATH:+:$PYTHONPATH}"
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

TIMED_OUT=0
# Inspect every live section; an earlier slow section cannot hide a later
# silent one. Preserve section-order replay by keeping results by index.
while :; do
    pending=0
    for i in "${!WORKER_ORDER[@]}"; do
        pid="${WORKER_PIDS[i]}"
        [ -n "$pid" ] || continue
        section="${WORKER_ORDER[i]}"
        if ! section_is_unfinished "$pid"; then
            WORKER_PIDS[i]=""
            SECTION_EXIT_CODES[i]=0
            wait "$pid" || SECTION_EXIT_CODES[i]=$?
            continue
        fi
        pending=1
        size=$(wc -c < "$WORKER_TEMP_DIR/log_${section}")
        if [ "$size" -ne "${LOG_SIZES[i]}" ]; then
            LOG_SIZES[i]="$size"
            LAST_OUTPUT[i]="$SECONDS"
        elif [ "$((SECONDS - LAST_OUTPUT[i]))" -ge "$IDLE_SECONDS" ]; then
            echo "Unit section $section stopped: no output for $IDLE_SECONDS seconds." >&2
            show_active_tests "$section"
            stop_section "$pid"
            WORKER_PIDS[i]=""
            SECTION_EXIT_CODES[i]=124
            TIMED_OUT=1
        fi
    done
    [ "$pending" = 1 ] || break
    sleep 1
done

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

if [ "$TIMED_OUT" = 1 ]; then
    show_log_tails
elif [ -n "$QUIET_REPLAY" ]; then
    for i in "${!WORKER_ORDER[@]}"; do
        if [ "${SECTION_EXIT_CODES[$i]}" -ne 0 ]; then
            cat "$WORKER_TEMP_DIR/log_${WORKER_ORDER[$i]}"
        fi
    done
else
    _qs_replay_worker_logs "$WORKER_TEMP_DIR"
fi
if [ "$TIMED_OUT" = 0 ]; then
    KEEP_LOGS=0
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
