#!/usr/bin/env bash
set -euo pipefail

# `make retry` support for the overlapped coverage/integration stages.
#
# The paired CI command's aggregate exit status cannot say which stage failed.
# This wrapper re-runs the pair in overlap mode with the CI script's per-stage
# result file and exits with the integration stage's own status, so a passing
# integration run clears its retry record even when coverage fails
# independently.  The paired retry owns the integration stage's record: replay
# commands run with recording suppressed, so a coverage failure discovered
# during a paired retry is reported by that run and recorded by the next full
# stage run, not by the retry.  Only a completed 0/1 integration result is
# reported as the pair's outcome; a missing, skipped or interrupted result
# exits with a signal-derived status so the retry target restores the saved
# record.
#
# Usage: scripts/ci_handoff_retry.sh   (normally `make ci-handoff-retry`)

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
result=$(mktemp "${TMPDIR:-/tmp}/quickscale-ci-stage-result.XXXXXX") || {
    echo "ERROR: cannot allocate the paired-retry result file; leaving the saved failures untouched." >&2
    exit 130
}
trap 'rm -f "$result"' EXIT

status=0
_QS_CI_PARALLEL=1 \
_QS_CI_STAGE_RESULT_FILE="$result" \
_QS_CI_PAIRED_RETRY=1 \
    "$ROOT/scripts/provision_ci_postgres.sh" run --profile restricted -- \
    "$ROOT/scripts/check_ci_locally.sh" --only coverage,integration || status=$?

# A signal-derived aggregate exit means the pair did not finish.
if [ "$status" -ge 128 ]; then
    echo "ERROR: the paired retry was interrupted (exit ${status}); leaving the saved failures untouched." >&2
    exit "$status"
fi

integration_status=$(sed -n 's/^integration=//p' "$result" 2>/dev/null || true)
case "$integration_status" in
    0|1)
        ;;
    *)
        # A missing, skipped, interrupted or otherwise unusable stage result
        # means the pair did not complete.  Exit with a signal-derived status so
        # the retry target restores the saved record instead of reconciling the
        # ambiguous result.
        echo "ERROR: the paired retry recorded an interrupted or unusable integration status (${integration_status:-<missing>}); leaving the saved failures untouched." >&2
        case "$integration_status" in
            ''|*[!0-9]*) exit 130 ;;
            *)
                # Bash's exit wraps values above 255, so clamp the signal range
                # before passing it through; anything else is unusable.
                if [ "$integration_status" -ge 128 ] && [ "$integration_status" -le 255 ]; then
                    exit "$integration_status"
                fi
                exit 130
                ;;
        esac
        ;;
esac
exit "$integration_status"
