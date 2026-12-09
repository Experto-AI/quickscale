#!/usr/bin/env bash
set -euo pipefail

# Concurrent measurement-phase fan-out for `make test-cov`.
#
# Usage (from the repository root, normally through `make test-cov`):
#   PYTHON='poetry run python' \
#   COVERAGE_DIR=<mktemp -d path> \
#   COV_PHASE1_FILE=<path> COV_PHASE1_UI_FILE=<path> COV_PHASE2_FILE=<path> \
#   COV_PHASE1_TESTS='quickscale_core/tests quickscale_cli/tests' \
#   COV_UI_TESTS=quickscale_ui/tests \
#   PYTEST_XDIST_WORKERS=<total> [REQUIRE_BACKUPS_COVERAGE=1] \
#   scripts/run_coverage_phases.sh
#
# The core+CLI phase, the UI kit phase and the backups phase already write
# isolated COVERAGE_FILEs, so they run concurrently: Phase 1 gets one worker
# fewer than the requested budget and the UI kit phase takes that worker; a
# budget of 1 leaves Phase 1 serial, and `auto` leaves Phase 1 at pytest's
# auto count with the UI kit serial because none of it can be reserved.  The
# backups phase always stays serial (its settings pin one test database, so
# xdist worker suffixes would not match the backup URL).  Backups runs only when PostgreSQL
# and the DR tools are available; REQUIRE_BACKUPS_COVERAGE turns that skip into
# a phase failure.  The backups phase measures both quickscale_core and the
# backups module: the local-CI overlap hands this one run's data file to the
# integration stage, which reuses the module measurement instead of running the
# suite a second time.  Logs replay in phase order after the join, and every phase's
# exit code is written to $COVERAGE_DIR/phase-status for the caller's
# first-failure accounting.  Missing coverage data is not judged here: the
# caller owns the missing-data checks and the combined-report decision.
# INT/TERM/HUP terminate every phase worker tree before exiting.  The worker
# bookkeeping is shared with the other fan-out runners through
# scripts/_qs_jobs.sh.

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
# shellcheck source=./_qs_jobs.sh
source "$ROOT/scripts/_qs_jobs.sh"

PYTHON_COMMAND="${PYTHON:-poetry run python}"
COVERAGE_DIR="${COVERAGE_DIR:-}"
PHASE1_FILE="${COV_PHASE1_FILE:-}"
PHASE1_UI_FILE="${COV_PHASE1_UI_FILE:-}"
PHASE2_FILE="${COV_PHASE2_FILE:-}"
PHASE1_TESTS="${COV_PHASE1_TESTS:-}"
UI_TESTS="${COV_UI_TESTS:-}"
RAW_WORKERS="${PYTEST_XDIST_WORKERS:-}"
REQUIRE_BACKUPS="${REQUIRE_BACKUPS_COVERAGE:-}"

usage_error() {
    echo "Error: $*" >&2
    exit 2
}

[ -n "$COVERAGE_DIR" ] || usage_error "COVERAGE_DIR is required."
[ -d "$COVERAGE_DIR" ] || usage_error "COVERAGE_DIR does not exist: ${COVERAGE_DIR}"
[ -n "$PHASE1_FILE" ] || usage_error "COV_PHASE1_FILE is required."
[ -n "$PHASE1_UI_FILE" ] || usage_error "COV_PHASE1_UI_FILE is required."
[ -n "$PHASE2_FILE" ] || usage_error "COV_PHASE2_FILE is required."
[ -n "$PHASE1_TESTS" ] || usage_error "COV_PHASE1_TESTS is required."
[ -n "$UI_TESTS" ] || usage_error "COV_UI_TESTS is required."

read -r -a PYTHON_CMD <<< "$PYTHON_COMMAND"
[ "${#PYTHON_CMD[@]}" -gt 0 ] || usage_error "PYTHON is empty."
read -r -a PHASE1_TEST_DIRS <<< "$PHASE1_TESTS"
[ "${#PHASE1_TEST_DIRS[@]}" -gt 0 ] || usage_error "COV_PHASE1_TESTS is empty."

# Phase 1 leaves one worker for the UI kit phase; the backups phase stays
# serial.  The serial opt-out words force zero workers on every phase so an
# inherited PYTEST_ADDOPTS worker request cannot override them, and an unknown
# value passes through so pytest's own validation reports it.
PHASE1_XDIST=()
UI_XDIST=()
case "$RAW_WORKERS" in
    ''|0|off|serial|none)
        # An explicit serial request forces zero workers on every phase, so an
        # inherited PYTEST_ADDOPTS worker count cannot override it.
        PHASE1_XDIST=(-n 0)
        UI_XDIST=(-n 0)
        ;;
    auto)
        # No worker can be reserved from pytest's own auto count, so the UI
        # kit phase forces serial rather than adding one.
        PHASE1_XDIST=(-n auto --dist loadfile)
        UI_XDIST=(-n 0)
        ;;
    *[!0-9]*)
        PHASE1_XDIST=(-n "$RAW_WORKERS" --dist loadfile)
        UI_XDIST=(-n 0)
        ;;
    *)
        if [ "${#RAW_WORKERS}" -gt 6 ]; then
            # An absurd budget is not silently rewritten; pytest rejects it.
            PHASE1_XDIST=(-n "$RAW_WORKERS" --dist loadfile)
            UI_XDIST=(-n 0)
        else
            # Bash arithmetic reads a leading zero as octal; the make knob is decimal.
            phase1_workers=$((10#$RAW_WORKERS))
            if [ "$phase1_workers" -gt 1 ]; then
                PHASE1_XDIST=(-n "$((phase1_workers - 1))" --dist loadfile)
                UI_XDIST=(-n 1 --dist loadfile)
            elif [ "$phase1_workers" -eq 1 ]; then
                # One worker fewer is zero: force serial against inherited options.
                PHASE1_XDIST=(-n 0)
                UI_XDIST=(-n 1 --dist loadfile)
            else
                PHASE1_XDIST=(-n 0)
                UI_XDIST=(-n 0)
            fi
        fi
        ;;
esac

WORKER_TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/quickscale-test-cov-phases.XXXXXX")"
WORKER_PIDS=()
WORKER_ORDER=()
WORKER_WAIT_PID=""
PHASE1_EXIT=0
PHASE1_UI_EXIT=0
PHASE2_EXIT=0
PHASE2_ATTEMPTED=0

cleanup_temp_files() {
    if [ -n "${WORKER_TEMP_DIR:-}" ] && [ -d "$WORKER_TEMP_DIR" ]; then
        rm -rf "$WORKER_TEMP_DIR"
    fi
}

trap cleanup_temp_files EXIT
trap '_handle_worker_signal TERM 143' TERM
trap '_handle_worker_signal INT 130' INT
trap '_handle_worker_signal HUP 129' HUP

run_phase1() {
    echo "📦 Phase 1 — Running core + CLI unit tests with coverage..."
    COVERAGE_FILE="$PHASE1_FILE" "${PYTHON_CMD[@]}" -m pytest "${PHASE1_TEST_DIRS[@]}" \
        -q --tb=short -m "not e2e" \
        "${PHASE1_XDIST[@]}" \
        --cov=quickscale_core \
        --cov=quickscale_cli \
        --cov-report= \
        --cov-fail-under=0
}

run_phase1_ui() {
    echo "📦 Phase 1 — Running UI kit unit tests with coverage..."
    COVERAGE_FILE="$PHASE1_UI_FILE" "${PYTHON_CMD[@]}" -m pytest "$UI_TESTS" \
        -q --tb=short -m "not e2e and not browser" \
        "${UI_XDIST[@]}" \
        --cov=quickscale_ui/src/quickscale_ui \
        --cov-report= \
        --cov-fail-under=0
}

run_phase2() {
    local mod="quickscale_modules/backups"
    local module_pythonpath="$mod:."
    local dr_tools_missing=false
    local pg_available=false
    local tool
    local sibling
    if [ -d "$mod/src" ]; then
        module_pythonpath="$module_pythonpath:$mod/src"
    fi
    for sibling in quickscale_modules/*; do
        if [ "$sibling" != "$mod" ] && [ -d "$sibling/src" ]; then
            module_pythonpath="$module_pythonpath:$sibling/src"
        fi
    done
    for tool in pg_dump pg_restore; do
        if ! command -v "$tool" >/dev/null 2>&1; then
            echo "ℹ️  Required DR tool '$tool' not found in PATH"
            dr_tools_missing=true
        fi
    done
    if [ "$dr_tools_missing" = false ] && "${PYTHON_CMD[@]}" -c "import psycopg2; conn = psycopg2.connect(host='${_QS_BACKUPS_DB_HOST:-localhost}', port='${_QS_BACKUPS_DB_PORT:-5432}', dbname='postgres', user='${_QS_BACKUPS_DB_USER:-postgres}', password='${_QS_BACKUPS_DB_PASSWORD:-}'); conn.close()" >/dev/null 2>&1; then
        pg_available=true
    fi
    if [ "$pg_available" = true ]; then
        echo "📦 Phase 2 — Running backups-module tests with isolated coverage..."
        # The suite pins one test database; the explicit serial override also
        # defeats an inherited PYTEST_ADDOPTS worker request.
        : > "$WORKER_TEMP_DIR/phase2.attempted"
        QS_BACKUPS_DB_NAME="${_QS_BACKUPS_DB_NAME:-test_quickscale_backups}" \
        QS_BACKUPS_DB_USER="${_QS_BACKUPS_DB_USER:-postgres}" \
        QS_BACKUPS_DB_HOST="${_QS_BACKUPS_DB_HOST:-localhost}" \
        QS_BACKUPS_DB_PORT="${_QS_BACKUPS_DB_PORT:-5432}" \
        QS_BACKUPS_DB_PASSWORD="${_QS_BACKUPS_DB_PASSWORD:-}" \
        PYTHONPATH="$module_pythonpath" COVERAGE_FILE="$PHASE2_FILE" \
            "${PYTHON_CMD[@]}" -m pytest "$mod/tests/" \
            -q --tb=short -o "addopts=" -m "not e2e" -p pytest_django --ds=tests.settings \
            -n 0 \
            --cov=quickscale_core \
            --cov=quickscale_modules_backups \
            --cov-report= \
            --cov-fail-under=0
        return $?
    fi
    if [ -n "$REQUIRE_BACKUPS" ]; then
        echo "❌ REQUIRE_BACKUPS_COVERAGE is set but PostgreSQL or DR toolchain is not available."
        echo "   Ensure PostgreSQL 18 is running on localhost:5432 and the _QS_BACKUPS_DB_* environment variables point to a valid LOGIN CREATEDB NOINHERIT NOBYPASSRLS role."
        return 1
    fi
    echo "ℹ️ Phase 2 — PostgreSQL or DR toolchain not available — skipping module coverage (backups)"
    return 0
}

launch_worker() {
    local name="$1"
    shift
    WORKER_ORDER+=("$name")
    (
        # Background jobs inherit an ignored INT disposition; restore the
        # defaults so a phase's own signal handling behaves as in the foreground.
        trap - HUP INT TERM
        "$@"
    ) > "$WORKER_TEMP_DIR/log_${name}" 2>&1 &
    WORKER_PIDS+=("$!")
}

launch_worker phase1 run_phase1
launch_worker phase1_ui run_phase1_ui
launch_worker phase2 run_phase2

# Join in phase order, keeping every exit code.  Each PID leaves the pending
# set before its wait so the signal handler never targets a reaped PID.
for i in "${!WORKER_ORDER[@]}"; do
    WORKER_WAIT_PID="${WORKER_PIDS[$i]}"
    WORKER_PIDS[i]=""
    worker_exit=0
    wait "$WORKER_WAIT_PID" || worker_exit=$?
    WORKER_WAIT_PID=""
    case "${WORKER_ORDER[$i]}" in
        phase1) PHASE1_EXIT="$worker_exit" ;;
        phase1_ui) PHASE1_UI_EXIT="$worker_exit" ;;
        phase2) PHASE2_EXIT="$worker_exit" ;;
    esac
done
WORKER_PIDS=()

if [ -f "$WORKER_TEMP_DIR/phase2.attempted" ]; then
    PHASE2_ATTEMPTED=1
fi
# Publish the status atomically: a failed or truncated write must leave no
# status file, so the caller's completeness check fails the run instead of
# reading a partial one as success.
status_tmp="$COVERAGE_DIR/phase-status.tmp"
printf 'phase1_exit=%s\nphase1_ui_exit=%s\nphase2_attempted=%s\nphase2_exit=%s\n' \
    "$PHASE1_EXIT" "$PHASE1_UI_EXIT" "$PHASE2_ATTEMPTED" "$PHASE2_EXIT" \
    > "$status_tmp"
mv "$status_tmp" "$COVERAGE_DIR/phase-status"

_qs_replay_worker_logs "$WORKER_TEMP_DIR"

if [ "$PHASE1_EXIT" -ne 0 ] || [ "$PHASE1_UI_EXIT" -ne 0 ] || [ "$PHASE2_EXIT" -ne 0 ]; then
    echo ""
    echo "✗ Coverage measurement phase(s) failed:"
    if [ "$PHASE1_EXIT" -ne 0 ]; then
        echo "  ✗ phase 1 core + CLI (exit ${PHASE1_EXIT})"
    fi
    if [ "$PHASE1_UI_EXIT" -ne 0 ]; then
        echo "  ✗ phase 1 UI kit (exit ${PHASE1_UI_EXIT})"
    fi
    if [ "$PHASE2_EXIT" -ne 0 ]; then
        echo "  ✗ phase 2 backups (exit ${PHASE2_EXIT})"
    fi
    exit 1
fi

echo ""
echo "✓ All 3 coverage measurement phases passed"
