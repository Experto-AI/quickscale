"""Typed DR adapter entrypoints for the single supported CLI-to-Django path: the CLI calls a function from ``ADAPTER_FUNCTIONS``, the backups app's ``quickscale_backups_dr_adapter_call`` bridge dispatches it inside Django, and each adapter lazily imports the service implementation then returns a JSON-serializable ``dict[str, Any]`` response with no hidden env-var transport layer."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from typing import TYPE_CHECKING, Any

from quickscale_core.dr_engine._capture_outcome import (
    _capture_dump_details_from_error,
    _capture_dump_unusable_from_error,
    _capture_failure_stage_from_error,
    _capture_snapshot_from_error,
    _capture_state_failure_from_error,
    _classified_capture_failure,
    _finish_capture_report,
)
from quickscale_core.dr_engine.primitives import (
    BackupConfigurationError,
    BackupError,
    BackupStageError,
)
from quickscale_core.runtime.privilege import privileged_command_environment

if TYPE_CHECKING:
    from collections.abc import Sequence

# ---------------------------------------------------------------------------
# Adapter function registry
# ---------------------------------------------------------------------------

ADAPTER_FUNCTIONS: dict[str, Any] = {}


def _register(fn: Any) -> Any:
    """Register *fn* in ``ADAPTER_FUNCTIONS`` keyed by its ``__name__``."""
    ADAPTER_FUNCTIONS[fn.__name__] = fn
    return fn


# ---------------------------------------------------------------------------
# Snapshot capture
# ---------------------------------------------------------------------------


@_register
def capture_snapshot(
    *,
    trigger: str = "manual",
    resume_snapshot_id: str | None = None,
) -> dict[str, Any]:
    """Capture a stored snapshot and return its structured report.

    This is the adapter replacement for the ``quickscale_backups_create`` management
    command.  Parameters are explicit (no env-var protocol).  The report carries
    the capture attempt's owned ``capture_outcome`` and safe ``capture_failure``
    so every command surface propagates the same full-snapshot success or failure.
    """
    from quickscale_core.dr_engine.orchestration import (
        build_backup_snapshot_report,
        create_backup,
    )

    try:
        artifact = create_backup(
            trigger=trigger,
            resume_snapshot_id=resume_snapshot_id,
        )
    except Exception as exc:
        # Preserve the owning class for a preflight refusal with no snapshot;
        # a capture failure on a created snapshot returns its structured report.
        snapshot = _capture_snapshot_from_error(exc)
        if snapshot is None:
            raise
        return _finish_capture_report(
            snapshot,
            build_backup_snapshot_report(snapshot),
            classified_failure=_classified_capture_failure(exc),
            dump_unusable=_capture_dump_unusable_from_error(exc),
            capture_failed=True,
            ready_committed=bool(getattr(snapshot, "_capture_ready_committed", False)),
            state_failure=_capture_state_failure_from_error(exc),
            failure_stage=_capture_failure_stage_from_error(exc),
            unrecorded_dump=_capture_dump_details_from_error(exc),
        )

    snapshot = getattr(artifact, "authoritative_snapshot", None)
    if snapshot is None:
        raise BackupStageError("Created backup is missing its stored snapshot record.")

    return _finish_capture_report(snapshot, build_backup_snapshot_report(snapshot))


# ---------------------------------------------------------------------------
# Snapshot report fetching
# ---------------------------------------------------------------------------


@_register
def fetch_snapshot_report(
    snapshot_id: str,
    sidecar_payloads: Sequence[str] = (),
) -> dict[str, Any]:
    """Fetch a structured snapshot report, optionally including sidecar payloads.

    Adapter replacement for the ``quickscale_backups_report`` management command.
    """
    from quickscale_core.dr_engine.orchestration import report_backup_snapshot

    return report_backup_snapshot(
        snapshot_id,
        sidecar_payloads=tuple(sidecar_payloads),
    )


# ---------------------------------------------------------------------------
# Verification recording
# ---------------------------------------------------------------------------


@_register
def record_verification(
    *,
    snapshot_id: str,
    route: str,
    phase: str,
    status: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Record one route-specific plan or execute verification report.

    Adapter replacement for the ``quickscale_backups_record_verification`` management
    command.
    """
    from quickscale_core.dr_engine.orchestration import (
        record_backup_snapshot_verification,
    )

    return record_backup_snapshot_verification(
        snapshot_id,
        route=route,
        phase=phase,
        status=status,
        payload=payload,
    )


# ---------------------------------------------------------------------------
# Rollback pin management
# ---------------------------------------------------------------------------


@_register
def set_rollback_pin(
    *,
    snapshot_id: str,
    hours: int,
    reason: str,
) -> dict[str, Any]:
    """Set a time-bounded rollback pin on one stored snapshot.

    Adapter replacement for ``quickscale_backups_pin`` (set path).
    """
    from quickscale_core.dr_engine.orchestration import (
        set_backup_snapshot_rollback_pin,
    )

    return set_backup_snapshot_rollback_pin(
        snapshot_id,
        ttl_hours=hours,
        reason=reason,
    )


# ---------------------------------------------------------------------------
# Database plan (dry-run restore validation)
# ---------------------------------------------------------------------------


def _recorded_source_metadata_from_report(
    snapshot_report: dict[str, Any],
) -> dict[str, Any] | None:
    """Return the dump's capture-time source identity, history and start.

    The snapshot report carries the artifact capture-metadata contract for a
    restore that has no artifact row.  The dump's capture start is read
    separately from its row creation time, so a resumed dump's own report is
    compared with retained reports on the same capture-time basis.  A report
    that records neither capture key returns ``None`` so a pre-feature artifact
    keeps the in-place behavior.
    """
    authoritative_dump = snapshot_report.get("authoritative_dump")
    if not isinstance(authoritative_dump, dict):
        return None
    metadata: dict[str, Any] = {}
    identity = authoritative_dump.get("source_database_identity")
    if isinstance(identity, dict):
        metadata["source_database_identity"] = identity
    history = authoritative_dump.get("source_purge_history")
    if isinstance(history, list):
        metadata["source_purge_history"] = history
    capture_started_at = authoritative_dump.get("capture_started_at")
    if isinstance(capture_started_at, str) and capture_started_at.strip():
        metadata["created_at"] = capture_started_at
    return metadata or None


def _recorded_migration_hashes_from_report(
    snapshot_report: dict[str, Any],
) -> dict[str, dict[str, str]]:
    """Return the migration content identity recorded for the snapshot's dump.

    The identity is read from the dump artifact's own capture metadata, which
    is the schema actually restored: a snapshot resume recaptures the release
    sidecar under the then-current modules while reusing the original dump, so
    the sidecar's record can differ from the dump's.  A report that records
    none returns an empty mapping so the restore guard fails closed.
    """
    full_backup = snapshot_report.get("full_backup")
    if not isinstance(full_backup, dict):
        return {}
    provenance = full_backup.get("provenance")
    if not isinstance(provenance, dict):
        return {}
    authoritative_dump = provenance.get("authoritative_dump")
    if not isinstance(authoritative_dump, dict):
        return {}
    recorded_hashes = authoritative_dump.get("migration_hashes")
    if not isinstance(recorded_hashes, dict):
        return {}
    collected: dict[str, dict[str, str]] = {}
    for module_name, module_hashes in recorded_hashes.items():
        if not isinstance(module_hashes, dict):
            return {}
        collected[str(module_name)] = {
            str(filename): str(digest) for filename, digest in module_hashes.items()
        }
    return collected


def _recorded_manifest_identity_from_report(
    snapshot_report: dict[str, Any],
) -> tuple[int | None, dict[str, dict[str, str]] | None]:
    """Return the dump's manifest version and project migration identity.

    A report that records no usable identity returns ``(None, None)`` so the
    restore guard fails closed on an unversioned manifest.
    """
    full_backup = snapshot_report.get("full_backup")
    if not isinstance(full_backup, dict):
        return None, None
    provenance = full_backup.get("provenance")
    if not isinstance(provenance, dict):
        return None, None
    authoritative_dump = provenance.get("authoritative_dump")
    if not isinstance(authoritative_dump, dict):
        return None, None

    recorded_version = authoritative_dump.get("manifest_version")
    manifest_version = (
        None
        if isinstance(recorded_version, bool) or not isinstance(recorded_version, int)
        else recorded_version
    )

    recorded_hashes = authoritative_dump.get("project_migration_hashes")
    if not isinstance(recorded_hashes, dict):
        return manifest_version, None
    collected: dict[str, dict[str, str]] = {}
    for app_label, app_hashes in recorded_hashes.items():
        if not isinstance(app_hashes, dict):
            return manifest_version, None
        collected[str(app_label)] = {
            str(filename): str(digest) for filename, digest in app_hashes.items()
        }
    return manifest_version, collected


def _recovery_point_from_report(
    snapshot_report: dict[str, Any],
) -> datetime | None:
    """Return the report's conservative database-capture time.

    Only the snapshot's creation time starts the capture before the dump is
    written.  The authoritative dump's row creation time is later than the
    captured state and must not stand in for it; an absent or malformed
    snapshot time stays unknown so the purge-authority preflight fails closed.
    """
    candidates: list[object] = [snapshot_report.get("created_at")]
    for candidate in candidates:
        if not isinstance(candidate, str) or not candidate.strip():
            continue
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            continue
        if parsed.tzinfo is not None and parsed.utcoffset() is not None:
            return parsed
    return None


@_register
def build_database_plan(
    snapshot_report: dict[str, Any],
) -> dict[str, Any]:
    """Build a dry-run database restore plan from a snapshot report.

    Extracts restore file metadata from the report and validates through
    the guarded restore pipeline in dry-run mode.
    """
    from quickscale_core.dr_engine.orchestration import restore_backup_source

    authoritative_dump = snapshot_report.get("authoritative_dump") or {}
    restore_file = str(authoritative_dump.get("local_path") or "").strip()
    confirmation_value = str(snapshot_report.get("confirmation_value") or "").strip()
    if not restore_file or not confirmation_value:
        raise BackupConfigurationError(
            "Snapshot report is missing its authoritative restore file metadata."
        )

    (
        recorded_manifest_version,
        recorded_project_migration_hashes,
    ) = _recorded_manifest_identity_from_report(snapshot_report)
    result = restore_backup_source(
        file_path=restore_file,
        confirmation=confirmation_value,
        dry_run=True,
        recorded_migration_hashes=_recorded_migration_hashes_from_report(
            snapshot_report
        ),
        recorded_manifest_version=recorded_manifest_version,
        recorded_project_migration_hashes=recorded_project_migration_hashes,
        recorded_source_metadata=_recorded_source_metadata_from_report(snapshot_report),
        recovery_point=_recovery_point_from_report(snapshot_report),
        allow_forward=True,
    )

    return {
        "status": "ready",
        "message": result.message,
        "restore_file": restore_file,
        "confirmation_value": confirmation_value,
        "restore_scope": authoritative_dump.get("restore_scope"),
        "restore_scope_label": authoritative_dump.get("restore_scope_label"),
        "warnings": [
            {
                "code": warning.code,
                "message": warning.message,
                "details": warning.details,
            }
            for warning in result.warnings
        ],
    }


# ---------------------------------------------------------------------------
# Database restore execution
# ---------------------------------------------------------------------------


def _resolve_post_restore_target(guarded_connections: Sequence[Any]) -> Any:
    """Return the guarded connection the restore used for the post-restore steps.

    The restore resolves its target through the one guarded entry point.  The
    post-restore migration must run on that same database, so re-resolving the
    environment here would let a changed ``QS_BACKUPS_DB_URL`` bind the
    migration to another target after the restore already wrote the first one.
    """
    if not guarded_connections:
        raise BackupError(
            "Post-restore steps require the guarded connection the restore resolved."
        )
    return guarded_connections[0]


def _restore_target_identity(connection: Any) -> str:
    """Describe a restore target without exposing its credentials."""
    settings_dict = connection.settings
    engine = str(settings_dict.get("ENGINE") or "unknown engine").strip()
    host = str(settings_dict.get("HOST") or "").strip() or "local"
    port = str(settings_dict.get("PORT") or "").strip()
    name = str(settings_dict.get("NAME") or "").strip() or "default database"
    location = f"{host}:{port}" if port else host
    return f"{engine} {location}/{name}"


def _run_post_restore_migration(
    connection: Any,
    *,
    target_identity: str,
) -> str:
    """Run the post-restore forward migration in a fresh child process.

    The child is bound to the same restore target.  When the backup
    connection resolved a privileged URL, the launcher command mode
    (:func:`quickscale_core.runtime.privilege.privileged_command_environment`
    selects ``QS_PRIVILEGED_COMMAND=migrate`` and an explicitly blank
    ``QS_RUNTIME_DB_URL``) selects it.  A project that configures its
    already-privileged default connection directly inherits the same settings
    and connection configuration in the child instead.  Django's long-lived
    serving connection is never elevated or switched.
    """
    environment = os.environ.copy()
    environment.pop("QS_NON_DB_COMMAND", None)
    database_url = str(connection.url or "").strip()
    if database_url:
        environment.update(privileged_command_environment("migrate"))
        environment["DATABASE_URL"] = database_url
    else:
        # The project's own settings already define this privileged default
        # target; inherit them unchanged rather than inventing a URL.
        environment.pop("QS_PRIVILEGED_COMMAND", None)

    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [
                sys.executable,
                "-m",
                "django",
                "migrate",
                "--noinput",
                # The durable purge replay-pending marker is deliberately
                # present while this recovery migration runs, so the
                # deploy-blocking check that reports it must not stop the
                # restore's own schema step.  The post-restore system check
                # below runs the full check set once the purges are re-applied.
                "--skip-checks",
            ],
            capture_output=True,
            text=True,
            check=False,
            env=environment,
        )
    except OSError as exc:
        raise BackupStageError(
            f"Unable to launch the post-restore forward migration for target "
            f"{target_identity}; check the runtime's Python and PostgreSQL "
            "tooling."
        ) from exc

    if completed.returncode != 0:
        raise BackupStageError(
            f"Post-restore forward migration failed for target {target_identity} "
            f"(exit {completed.returncode}); raw diagnostics are withheld."
        )
    return "Post-restore forward migration completed."


def _safe_object_label(obj: Any) -> str:
    """Return verified Django model/field metadata, never an instance's text."""
    from django.db import models

    if isinstance(obj, models.Field):
        model = getattr(obj, "model", None)
        if model is None:
            # An unbound field (a check fixture, for example) has no verified
            # model label.  Omit the prefix and keep the check id.
            return ""
        meta = model._meta
        return f"{meta.app_label}.{meta.object_name}.{obj.name}"
    if isinstance(obj, models.Model):
        meta = obj._meta
        return f"{meta.app_label}.{meta.object_name}"
    if isinstance(obj, type) and issubclass(obj, models.Model):
        # Django's standard model checks (for example models.E015) pass the
        # model class itself, not an instance.
        meta = obj._meta
        return f"{meta.app_label}.{meta.object_name}"
    return ""


def _format_post_restore_check_message(message: Any) -> str:
    """Render only the structural object/code; the read-only check has the text."""
    label = _safe_object_label(message.obj)
    prefix = f"{label}: " if label else ""
    return (
        f"{prefix}({message.id}) see the documented read-only check output "
        "for the reason."
    )


def _run_post_restore_check(*, target_identity: str) -> str:
    """Run Django's system checks under the serving connection and return output."""
    from io import StringIO

    from django.core.management import call_command
    from django.core.management.base import SystemCheckError

    check_stdout = StringIO()
    check_stderr = StringIO()
    try:
        call_command(
            "check",
            stdout=check_stdout,
            stderr=check_stderr,
        )
    except SystemCheckError:
        # The exception carries rendered check text, not structured evidence.
        # Re-run the framework and render only structural object/id fields;
        # the read-only check carries the reason text.
        from django.core import checks

        try:
            issues = checks.run_checks()
        except Exception:
            issues = []
        serious = [
            message
            for message in issues
            if message.is_serious() and not message.is_silenced()
        ]
        message = f"Post-restore system check failed for target {target_identity}."
        if serious:
            message += "\n" + "\n".join(
                _format_post_restore_check_message(item) for item in serious
            )
        raise BackupStageError(message) from None
    except Exception:
        raise BackupStageError(
            f"Post-restore system check failed for target {target_identity}; "
            "run the documented read-only checks for the diagnosis."
        ) from None
    # Warning-only output is not rendered: a check's free text is untrusted
    # even when the command exits successfully.
    return "System check passed; run `manage.py check` for any warnings."


@_register
def execute_database_restore(
    snapshot_report: dict[str, Any],
    *,
    allow_production: bool = False,
    allow_restore: bool = False,
    source_lost_confirmation: str | None = None,
) -> dict[str, Any]:
    """Execute a guarded database restore, advance it, replay purges, then check.

    The forward migration runs inside the restore's lifecycle lease, in a fresh
    privileged command process bound to the restored target, before the DR
    engine re-applies the target's recorded purges and persists the artifact
    metadata against the restored schema.  The system check runs in the serving
    process under the restricted runtime role after the restore returns.
    Returns a dict with restore/migrate/check status messages.

    *allow_restore* is the owning module's destructive-restore decision for
    this request; omitting it refuses execution outside local ``DEBUG``.
    *source_lost_confirmation* is the typed acknowledgement of the recorded
    source database's name when that database is permanently lost; it is never
    implied by another flag.
    """
    from quickscale_core.dr_engine.orchestration import restore_backup_source

    authoritative_dump = snapshot_report.get("authoritative_dump") or {}
    restore_file = str(authoritative_dump.get("local_path") or "").strip()
    confirmation_value = str(snapshot_report.get("confirmation_value") or "").strip()
    if not restore_file or not confirmation_value:
        raise BackupConfigurationError(
            "Snapshot report is missing its authoritative restore file metadata."
        )

    (
        recorded_manifest_version,
        recorded_project_migration_hashes,
    ) = _recorded_manifest_identity_from_report(snapshot_report)
    guarded_connections: list[Any] = []
    post_restore: dict[str, str] = {}

    def _advance_restored_schema() -> None:
        """Migrate the restored target before purge replay touches its models."""
        target_connection = _resolve_post_restore_target(guarded_connections)
        target_identity = _restore_target_identity(target_connection)
        post_restore["target_identity"] = target_identity
        post_restore["migrate_message"] = _run_post_restore_migration(
            target_connection,
            target_identity=target_identity,
        )

    restore_result = restore_backup_source(
        file_path=restore_file,
        confirmation=confirmation_value,
        dry_run=False,
        allow_production=allow_production,
        allow_restore=allow_restore,
        recorded_migration_hashes=_recorded_migration_hashes_from_report(
            snapshot_report
        ),
        recorded_manifest_version=recorded_manifest_version,
        recorded_project_migration_hashes=recorded_project_migration_hashes,
        recorded_source_metadata=_recorded_source_metadata_from_report(snapshot_report),
        recovery_point=_recovery_point_from_report(snapshot_report),
        allow_forward=True,
        source_lost_confirmation=source_lost_confirmation,
        guarded_connection_observer=guarded_connections.append,
        post_restore=_advance_restored_schema,
    )

    # The forward migration already ran inside the restore, so purge replay and
    # artifact persistence saw the advanced schema.  The health check runs in
    # the serving process under the intended role, bound to the same target.
    target_identity = post_restore.get("target_identity")
    if target_identity is None:
        target_connection = _resolve_post_restore_target(guarded_connections)
        target_identity = _restore_target_identity(target_connection)
    check_message = _run_post_restore_check(target_identity=target_identity)
    migrate_message = post_restore.get("migrate_message", "")

    return {
        "status": "completed",
        "restore_message": restore_result.message,
        "migrate_message": migrate_message,
        "check_message": check_message,
        "confirmation_value": confirmation_value,
        "restore_file": restore_file,
        "warnings": [
            {
                "code": warning.code,
                "message": warning.message,
                "details": warning.details,
            }
            for warning in restore_result.warnings
        ],
    }


# ---------------------------------------------------------------------------
# Media sync
# ---------------------------------------------------------------------------


@_register
def sync_media(
    snapshot_id: str,
    *,
    dry_run: bool = False,
    target_runtime_settings: dict[str, str],
) -> dict[str, Any]:
    """Dry-run or execute media sync for one snapshot.

    ``target_runtime_settings`` is the required explicit runtime payload.
    """
    from quickscale_core.dr_engine.orchestration import sync_backup_snapshot_media

    return sync_backup_snapshot_media(
        snapshot_id,
        dry_run=dry_run,
        target_runtime_settings=target_runtime_settings,
    )


# ---------------------------------------------------------------------------
# Prune expired backups
# ---------------------------------------------------------------------------


@_register
def prune_backups(*, dry_run: bool = False) -> dict[str, Any]:
    """Prune expired backup artifacts per the active retention policy.

    With ``dry_run=True``, report how many artifacts would be deleted and
    write nothing.

    Adapter replacement for the ``quickscale_backups_prune`` management command.
    """
    from quickscale_core.dr_engine.orchestration import prune_expired_backups

    deleted_count = prune_expired_backups(dry_run=dry_run)
    return {"deleted_count": deleted_count}


# ---------------------------------------------------------------------------
# Artifact validation
# ---------------------------------------------------------------------------


@_register
def validate_artifact(
    artifact_id: int,
) -> dict[str, Any]:
    """Validate one backup artifact checksum and local availability.

    Adapter replacement for the ``quickscale_backups_validate`` management command.
    """
    from quickscale_core.dr_engine.orchestration import validate_backup_artifact
    from quickscale_core.dr_engine.persistence import get_backup_artifact

    artifact = get_backup_artifact(artifact_id)

    issues = validate_backup_artifact(artifact)
    return {
        "artifact_id": artifact_id,
        "issues": issues,
        "valid": len(issues) == 0,
    }


# ---------------------------------------------------------------------------
# Rollback pin clear
# ---------------------------------------------------------------------------


@_register
def clear_rollback_pin(
    *,
    snapshot_id: str,
) -> dict[str, Any]:
    """Clear any active rollback pin on one stored snapshot.

    Adapter replacement for the ``quickscale_backups_pin`` (clear path) management
    command.
    """
    from quickscale_core.dr_engine.orchestration import (
        clear_backup_snapshot_rollback_pin,
    )

    return clear_backup_snapshot_rollback_pin(snapshot_id)


# ---------------------------------------------------------------------------
# Admin restore (artifact / snapshot-id / file-path)
# ---------------------------------------------------------------------------


@_register
def restore_backup(
    *,
    artifact_id: int | None = None,
    snapshot_id: str | None = None,
    file_path: str | None = None,
    confirmation: str,
    dry_run: bool = False,
    allow_production: bool = False,
    allow_restore: bool = False,
    resolution_mode: Any | None = None,
    source_lost_confirmation: str | None = None,
) -> dict[str, Any]:
    """Validate or execute a guarded restore from one of three source types.

    Adapter replacement for the ``quickscale_backups_restore`` management command.

    When *resolution_mode* is ``None`` (the default), the underlying
    ``restore_backup_source`` uses its own default
    (``REMOTE_FALLBACK``).  Pass ``LOCAL_ONLY`` to forbid remote
    materialization.  *allow_restore* is the owning module's
    destructive-restore decision for this request; omitting it refuses
    execution outside local ``DEBUG``.  *source_lost_confirmation* is the
    typed acknowledgement of the recorded source database's name when that
    database is permanently lost.
    """
    from quickscale_core.dr_engine.recovery import RestoreSourceResolutionMode
    from quickscale_core.dr_engine.orchestration import restore_backup_source
    from quickscale_core.dr_engine.persistence import get_backup_artifact

    if resolution_mode is None:
        resolution_mode = RestoreSourceResolutionMode.REMOTE_FALLBACK

    artifact = None
    if artifact_id is not None:
        artifact = get_backup_artifact(artifact_id)

    result = restore_backup_source(
        artifact=artifact,
        file_path=file_path,
        snapshot_id=snapshot_id,
        confirmation=confirmation,
        dry_run=dry_run,
        allow_production=allow_production,
        allow_restore=allow_restore,
        resolution_mode=resolution_mode,
        source_lost_confirmation=source_lost_confirmation,
    )

    return {
        "message": result.message,
        "warnings": [{"code": w.code, "message": w.message} for w in result.warnings],
    }
