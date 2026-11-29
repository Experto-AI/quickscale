"""
Validate or execute a guarded backup restore.

When an artifact carries Status.RESTORING, the command persists
restore_started_at on entry and transitions to Status.FAILED + restore_error
on failure. Admin-triggered background restores are observable through
the artifact's status and error fields.

The ``--local-only`` flag forces
``RestoreSourceResolutionMode.LOCAL_ONLY`` so the child never falls
back to remote materialization even when the local file disappears
after enqueue.

A restore into a different database also reads the source database's current
purge history over the read-only connection declared in
``QS_BACKUPS_SOURCE_DB_URL``; an unreachable source refuses before the target
database is replaced.  The restore also unions the captured history of every
retained report of the same source, so restoring an older point keeps a purge
recorded only in a newer capture; an unreadable retained report refuses.  When
the source database is permanently lost, the operator types its recorded name
in ``--source-lost`` instead: that explicit acknowledgement skips the source
read, applies the target's and every retained report's history, warns which
capture starts the unrecoverable window — the newest readable same-source
retained capture when one is strictly later than the restored capture,
otherwise the restored capture — and records the acknowledgement and that
window in the restored artifact's metadata
(``source_lost_acknowledgement``).

The admin parent now persists Status.RESTORING before
Popen (not after), so a fast child terminal update is never missed or
overwritten.  The failure handler here catches all ``Exception``
subclasses (not just ``BackupError``) so that fast failures and
non-BackupError crashes record ``Status.FAILED`` instead of
stranding ``Status.RESTORING``.  The handler refreshes DB state
unconditionally before writing to handle concurrent state changes.
"""

from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone as django_timezone
from quickscale_core.runtime import (
    ADAPTER_FUNCTIONS,
    BackupConfigurationError,
    mark_maintenance_job,
    safe_restore_failure_message,
)

from quickscale_modules_backups._restore_gate import (
    restore_execution_allowed,
    restore_gate_refusal,
)


def _require_single_restore_source(options: dict[str, Any]) -> None:
    """Refuse a restore invocation without exactly one source."""
    provided_source_count = sum(
        source is not None
        for source in (
            options["artifact_id"],
            options["snapshot_id"],
            options["file_path"],
        )
    )
    if provided_source_count == 0:
        raise CommandError("Provide either an artifact_id or --snapshot-id.")
    if provided_source_count > 1:
        raise CommandError(
            "Choose exactly one restore source: an artifact id or --snapshot-id."
        )


def _mark_restore_started(artifact_id: int | None) -> Any:
    """Load the target artifact and stamp a RESTORING row's start time.

    if this artifact was marked Status.RESTORING by the admin
    dispatch, track the lifecycle.
    """
    if artifact_id is None:
        return None

    from quickscale_modules_backups.models import BackupArtifact

    try:
        artifact = BackupArtifact.objects.get(pk=artifact_id)
    except BackupArtifact.DoesNotExist:
        return None
    if (
        artifact.status == BackupArtifact.Status.RESTORING
        and artifact.restore_started_at is None
    ):
        artifact.restore_started_at = django_timezone.now()
        artifact.save(update_fields=["restore_started_at", "updated_at"])
    return artifact


def _record_restore_failure(artifact: Any, exc: Exception) -> None:
    """Record a failed restore on a RESTORING artifact.

    Record failure for Status.RESTORING artifacts on
    any exception (BackupError, fast failures, generic crashes) so the
    status is never stranded.  Refresh DB state unconditionally before
    writing to handle concurrent status changes.
    """
    if artifact is None:
        return

    from quickscale_modules_backups.models import BackupArtifact

    try:
        artifact.refresh_from_db()
        if artifact.status != BackupArtifact.Status.RESTORING:
            return
        artifact.status = BackupArtifact.Status.FAILED
        artifact.restore_error = safe_restore_failure_message(exc)
        artifact.save(
            update_fields=[
                "status",
                "restore_error",
                "updated_at",
            ]
        )
    except BackupArtifact.DoesNotExist:
        pass


def _record_failed_restore(command: BaseCommand, artifact: Any, exc: Exception) -> None:
    """Record a failed restore, warning when the artifact cannot be updated."""
    try:
        _record_restore_failure(artifact, exc)
    except Exception:
        command.stderr.write(
            command.style.WARNING(
                "Warning: the backup artifact's failed status could not "
                "be recorded; inspect the artifact before retrying."
            )
        )


class Command(BaseCommand):
    """Management command for guarded restore execution."""

    help = "Validate or execute a guarded restore for a backup artifact or snapshot"

    # A restore is the recovery path that clears a durable purge
    # replay-pending marker, so it must not be blocked by the deploy-blocking
    # check that reports that marker.  The eager module checks still run from
    # ``AppConfig.ready()``, and the post-restore check runs the full set once
    # the recorded purges are re-applied.
    requires_system_checks: list[str] = []

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument(
            "artifact_id",
            nargs="?",
            type=int,
            help="BackupArtifact primary key",
        )
        parser.add_argument(
            "--snapshot-id",
            dest="snapshot_id",
            help="Stored snapshot locator for the authoritative dump artifact.",
        )
        parser.add_argument(
            "--file",
            dest="file_path",
            help=(
                "Operator-supplied restore file path. A file restore records no "
                "migration content identity and is always refused; use an "
                "artifact_id or --snapshot-id."
            ),
        )
        parser.add_argument(
            "--confirm",
            required=True,
            help=(
                "Must exactly match the artifact filename or file basename before "
                "restore may proceed."
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate the artifact and guardrails without executing restore.",
        )
        parser.add_argument(
            "--local-only",
            action="store_true",
            help=(
                "Forbid remote materialization — fail the restore if the "
                "local file is missing.  Used by the admin async dispatch "
                "to enforce the admin restore contract."
            ),
        )
        parser.add_argument(
            "--allow-production",
            action="store_true",
            help=(
                "Record explicit destructive-restore intent in CLI workflows; "
                "outside DEBUG mode QS_BACKUPS_ALLOW_RESTORE=true is "
                "still required."
            ),
        )
        parser.add_argument(
            "--source-lost",
            dest="source_lost_confirmation",
            metavar="SOURCE_DATABASE",
            default=None,
            help=(
                "Acknowledge the recorded source database is permanently lost by "
                "typing its exact recorded name. Skips the source read and warns "
                "which capture starts the unrecoverable window: the newest "
                "readable retained capture of that source when it is strictly "
                "newer than the restored capture, otherwise the restored capture. "
                "Never implied by another flag."
            ),
        )

    def handle(self, *args, **options) -> None:  # type: ignore[no-untyped-def]
        # This management command is the explicitly scoped operator job: it may
        # run inside a deployment whose web process declares itself serving.
        mark_maintenance_job("backups-restore")
        _require_single_restore_source(options)
        artifact = _mark_restore_started(options["artifact_id"])
        allow_restore = restore_execution_allowed()

        # Map --local-only to LOCAL_ONLY resolution mode so
        # the child never falls back to remote materialization.
        resolution_mode = "local_only" if options["local_only"] else None

        refusal = None
        if not options["dry_run"] and not settings.DEBUG and not allow_restore:
            refusal = restore_gate_refusal(
                allow_production=bool(options["allow_production"])
            )
        if refusal is not None:
            # A closed gate is an expected refusal: record the failed attempt
            # under the trusted configuration message, then report it through
            # the command's own error before any adapter work starts.
            gate_error = BackupConfigurationError(refusal)
            _record_failed_restore(self, artifact, gate_error)
            raise CommandError(safe_restore_failure_message(gate_error))

        try:
            result = ADAPTER_FUNCTIONS["restore_backup"](
                artifact_id=options["artifact_id"],
                snapshot_id=options["snapshot_id"],
                file_path=options["file_path"],
                confirmation=options["confirm"],
                dry_run=bool(options["dry_run"]),
                allow_production=bool(options["allow_production"]),
                allow_restore=allow_restore,
                resolution_mode=resolution_mode,
                source_lost_confirmation=options["source_lost_confirmation"],
            )
        except Exception as exc:
            _record_failed_restore(self, artifact, exc)
            raise CommandError(safe_restore_failure_message(exc)) from None

        self.stdout.write(self.style.SUCCESS(result["message"]))
        for warning in result.get("warnings", []):
            self.stdout.write(
                self.style.WARNING(f"Warning [{warning['code']}]: {warning['message']}")
            )
