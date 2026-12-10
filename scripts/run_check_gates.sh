#!/usr/bin/env bash
set -euo pipefail

# Concurrent repository-gate fan-out for `make check` (SA604).
#
# Usage: MAKE=<make> [QUIET=1] scripts/run_check_gates.sh <gate-target>...
#
# Every registry gate declares no dependency on another, so each target runs
# as its own `$MAKE <target>` worker.  Every worker starts before any is
# joined; all exit codes are kept, so several failing gates are all reported.
# Each worker's output goes to its own log, replayed in argument (registry)
# order after the join: every log normally, only the failing gates' logs under
# QUIET.  INT/TERM/HUP terminate every worker tree before exiting.  This
# reuses the worker bookkeeping `make ci`'s static fan-out uses
# (scripts/_qs_jobs.sh).

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
# shellcheck source=./_qs_jobs.sh
source "$ROOT/scripts/_qs_jobs.sh"

MAKE_COMMAND="${MAKE:-make}"
QUIET_REPLAY="${QUIET:-}"

if [ "$#" -eq 0 ]; then
    echo "Error: run_check_gates.sh needs at least one gate target." >&2
    exit 2
fi

WORKER_TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/quickscale-check-gates.XXXXXX")"
WORKER_PIDS=()
WORKER_ORDER=()
WORKER_WAIT_PID=""
GATE_EXIT_CODES=()

cleanup_temp_files() {
    if [ -n "${WORKER_TEMP_DIR:-}" ] && [ -d "$WORKER_TEMP_DIR" ]; then
        rm -rf "$WORKER_TEMP_DIR"
    fi
}

trap cleanup_temp_files EXIT
trap '_handle_worker_signal TERM 143' TERM
trap '_handle_worker_signal INT 130' INT
trap '_handle_worker_signal HUP 129' HUP

for target in "$@"; do
    WORKER_ORDER+=("$target")
    (
        # Background jobs inherit an ignored INT disposition; restore the
        # defaults so a gate's own signal handling behaves as in the foreground.
        trap - HUP INT TERM
        exec "$MAKE_COMMAND" "$target"
    ) > "$WORKER_TEMP_DIR/log_${target}" 2>&1 &
    WORKER_PIDS+=("$!")
done

# Join in declaration order, keeping every exit code.  Each PID leaves the
# pending set before its wait so the signal handler never targets a reaped PID.
for i in "${!WORKER_ORDER[@]}"; do
    WORKER_WAIT_PID="${WORKER_PIDS[$i]}"
    WORKER_PIDS[i]=""
    worker_exit=0
    wait "$WORKER_WAIT_PID" || worker_exit=$?
    GATE_EXIT_CODES[i]="$worker_exit"
    WORKER_WAIT_PID=""
done
WORKER_PIDS=()

failed=()
for i in "${!WORKER_ORDER[@]}"; do
    if [ "${GATE_EXIT_CODES[$i]}" -ne 0 ]; then
        failed+=("${WORKER_ORDER[$i]} (exit ${GATE_EXIT_CODES[$i]})")
    fi
done

if [ -n "$QUIET_REPLAY" ]; then
    for i in "${!WORKER_ORDER[@]}"; do
        if [ "${GATE_EXIT_CODES[$i]}" -ne 0 ]; then
            cat "$WORKER_TEMP_DIR/log_${WORKER_ORDER[$i]}"
        fi
    done
else
    _qs_replay_worker_logs "$WORKER_TEMP_DIR"
fi

if [ "${#failed[@]}" -ne 0 ]; then
    echo ""
    echo "✗ ${#failed[@]} of $# repository gate(s) failed:"
    for entry in "${failed[@]}"; do
        echo "  ✗ $entry"
    done
    exit 1
fi

if [ -z "$QUIET_REPLAY" ]; then
    echo "✓ All $# repository gates passed"
fi
