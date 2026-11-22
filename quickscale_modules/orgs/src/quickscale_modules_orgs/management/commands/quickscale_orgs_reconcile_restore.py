"""Inspect and reconcile an interrupted restore's replay marker.

A restore writes a durable replay-pending marker immediately before
``pg_restore`` and clears it only after every recorded purge is re-applied.  A
runner failure leaves the marker set, so ``quickscale_orgs.E005`` blocks
``manage.py check`` and the pre-deploy ``migrate``.  A non-zero ``pg_restore``
exit is not proof of a rollback, and a completed attempt can leave the same
marker state.

This command is read-only by default: it reports the marker, the recorded
restore attempts and their outcomes, the target-database commit probe, the
purge history and the live-organization (E006) invariant, and names every
reason deployment remains blocked.  ``--clear --attempt-id <uuid>`` is the
explicit reconciliation action.  It holds the target lifecycle lease,
rechecks the latest attempt and the whole retry chain, and removes the marker
and probes atomically only when the latest attempt is a proved rollback and
every earlier attempt is resolved.
An ambiguous commit, stale attempt, unconfirmed or unreadable probe, lease
contention, live purged organization (E006) or an unreconciled cross-database
history refuses without changing the marker or any purge record.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from quickscale_core.runtime import PurgeAuthorityError, safe_restore_detail
from quickscale_modules_orgs._restore_reconciliation import (
    RestoreReconciliationReport,
    reconcile_restore,
)

_PROBE_DESCRIPTIONS = {
    "present": "present (the pg_restore transaction did not commit)",
    "absent": "absent (pg_restore may have committed)",
    "unsupported": "unsupported (the archive's migration recorder was not verified)",
    "unconfirmed": "unconfirmed (the attempt did not confirm the probe write)",
    "unreadable": "unreadable (the probe could not be read)",
    "none": "none",
}


class Command(BaseCommand):
    help = (
        "Inspect an interrupted restore's purge replay-pending marker and, with "
        "--clear and the current attempt id, clear it only when the latest "
        "attempt is a proved rollback and every earlier attempt is resolved."
    )

    # The marker is the deploy-blocking E005 state this command exists to
    # reconcile, so the command must run while that system check is red.
    requires_system_checks: list[str] = []

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--clear",
            action="store_true",
            default=False,
            help=(
                "Clear the replay marker and its commit probes after rechecking "
                "the latest attempt and the retry chain under the target "
                "lifecycle lease. Requires --attempt-id; clears only a proved "
                "latest rollback with every earlier attempt resolved."
            ),
        )
        parser.add_argument(
            "--attempt-id",
            dest="attempt_id",
            type=str,
            default=None,
            help=(
                "The latest attempt identity printed by the read-only report. "
                "Required with --clear so the action names the evidence it was "
                "based on."
            ),
        )

    def handle(self, *args: object, **options: Any) -> None:
        del args
        clear = bool(options.get("clear", False))
        attempt_id = _parse_attempt_id(options.get("attempt_id"))
        if clear and attempt_id is None:
            raise CommandError(
                "--clear requires --attempt-id <uuid> from the read-only report."
            )
        if attempt_id is not None and not clear:
            raise CommandError("--attempt-id is only valid with --clear.")
        try:
            report = reconcile_restore(clear=clear, attempt_id=attempt_id)
        except PurgeAuthorityError as exc:
            raise CommandError(str(exc)) from exc
        self._write_report(report)
        if report.cleared:
            self.stdout.write(
                self.style.SUCCESS(
                    "The replay marker and its commit probes were cleared."
                )
            )
        elif clear:
            self.stdout.write(
                self.style.WARNING(
                    "No replay marker is present; nothing needed reconciling."
                )
            )

    def _write_report(self, report: RestoreReconciliationReport) -> None:
        """Write the operator report without changing any state."""
        if report.marker_present:
            self.stdout.write("Replay marker: PENDING")
            self.stdout.write(f"  Target database: {report.target_database}")
            self.stdout.write(
                "  Recorded at: " + _format_time(report.marker_recorded_at) + " UTC"
            )
            self.stdout.write(
                "  Pending organizations: "
                + _format_ids(report.pending_organization_ids)
            )
        else:
            self.stdout.write("Replay marker: none")
        self.stdout.write(
            "Restore attempts: "
            + (
                f"{len(report.attempts)} recorded"
                if report.attempts
                else "none recorded"
            )
        )
        if report.attempts:
            self.stdout.write(
                "  Outcomes: "
                + ", ".join(
                    f"{attempt.attempt_id}={attempt.outcome or 'unknown'}"
                    for attempt in report.attempts
                )
            )
        attempt = report.current
        if attempt is not None:
            self.stdout.write(f"Latest attempt: {attempt.attempt_id}")
            self.stdout.write(f"  Source: {attempt.source or 'unknown'}")
            self.stdout.write("  Started: " + _format_time(attempt.started_at) + " UTC")
            self.stdout.write(f"  Outcome: {attempt.outcome or 'unknown'}")
            if attempt.finished_at is not None:
                self.stdout.write(
                    "  Finished: " + _format_time(attempt.finished_at) + " UTC"
                )
            if attempt.detail:
                safe_detail = safe_restore_detail(attempt.detail)
                if safe_detail is not None:
                    self.stdout.write(f"  Detail: {safe_detail}")
                else:
                    # An unmarked detail was not written by the current safe
                    # contract (or embeds an earlier one), so no part of it is
                    # safe to show.  Withhold it whole; an already-safe legacy
                    # value is indistinguishable and remains a known limit.
                    self.stdout.write(
                        "  Detail: withheld (the stored detail is not in the "
                        "safe restore-failure form; run the documented "
                        "read-only checks for the diagnosis)"
                    )
        self.stdout.write(
            "Commit probe: "
            + _PROBE_DESCRIPTIONS.get(report.probe_status, report.probe_status)
        )
        self.stdout.write(
            "Purge history: "
            f"{report.history_rows_found} row(s) "
            f"(the latest attempt marked {report.history_rows_expected})"
        )
        self.stdout.write(
            "Live purged organizations (E006): "
            + _format_ids(report.live_purged_organization_ids)
        )
        if report.blockers:
            self.stdout.write(self.style.ERROR("Deployment blocked:"))
            for blocker in report.blockers:
                self.stdout.write(f"  - {blocker}")
        if not report.marker_present:
            if not report.evidence_readable:
                self.stdout.write(
                    "Restore-attempt evidence: unavailable (the target may "
                    "predate migration 0005); no replay marker is pending."
                )
            return
        if report.cleared:
            return
        if report.clearable:
            self.stdout.write(self.style.SUCCESS("Safe to clear: yes"))
            assert attempt is not None  # noqa: S101 - clearable requires evidence
            self.stdout.write(
                "Run: manage.py quickscale_orgs_reconcile_restore --clear "
                f"--attempt-id {attempt.attempt_id}"
            )
            return
        self.stdout.write(self.style.ERROR("Safe to clear: no"))
        if report.retry_eligible:
            self.stdout.write("Next step: retry the restore against the same target.")
        else:
            self.stdout.write(
                self.style.ERROR(
                    "Keep the deploy blocked and escalate; a retry cannot "
                    "clear this state."
                )
            )


def _parse_attempt_id(raw: object) -> uuid.UUID | None:
    """Parse the optional attempt identity or refuse a malformed value."""
    if raw is None:
        return None
    try:
        return uuid.UUID(str(raw).strip())
    except (ValueError, AttributeError) as exc:
        raise CommandError(
            f"Invalid --attempt-id value: {raw!r}. Must be a valid UUID."
        ) from exc


def _format_time(value: datetime | None) -> str:
    """Return one UTC timestamp for the operator report."""
    if value is None:
        return "unknown"
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _format_ids(values: Any) -> str:
    """Return a bounded comma-separated identity list."""
    rendered = [str(value) for value in values]
    if not rendered:
        return "none"
    shown = ", ".join(rendered[:10])
    remaining = len(rendered) - 10
    if remaining <= 0:
        return shown
    return f"{shown} and {remaining} more"
