"""Typed DR adapter entrypoints for the single supported CLI-to-Django path: the CLI calls a function from ``ADAPTER_FUNCTIONS``, the backups app's ``quickscale_backups_dr_adapter_call`` bridge dispatches it inside Django, and each adapter lazily imports the service implementation then returns a JSON-serializable ``dict[str, Any]`` response with no hidden env-var transport layer."""

from __future__ import annotations

import subprocess  # noqa: F401 - patch seam for the post-restore migration child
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
from quickscale_core.dr_engine._adapter_post_restore import (
    _format_post_restore_check_message,  # noqa: F401 - re-exported for adapter callers/tests
    _resolve_post_restore_target,  # noqa: F401
    _restore_target_identity,  # noqa: F401
    _run_post_restore_check,  # noqa: F401
    _run_post_restore_migration,  # noqa: F401
    _safe_object_label,  # noqa: F401
)
from quickscale_core.dr_engine._adapter_restore import (
    _CatalogRestoreSource,  # noqa: F401 - re-exported for adapter callers/tests
    _RestoreSource,  # noqa: F401
    _SavedReportRestoreSource,  # noqa: F401
    _recorded_source_metadata_from_report,  # noqa: F401
    _run_catalog_admission_restore,  # noqa: F401
    _target_snapshot_is_tombstoned,  # noqa: F401
)
from quickscale_core.dr_engine.primitives import (
    BackupConfigurationError,
    BackupLookupError,
    BackupStageError,
)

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


def _run_post_restore_check_reported(
    restore_result: Any,
    *,
    target_identity: str,
) -> tuple[Any, str]:
    """Run the post-restore check on a finalized restore.

    The database was already replaced and the restore finalized when
    the check runs, so a failure is reported on the completed result
    as a ``post_restore_check_failed`` warning — never as a failed
    restore, which routed resume would retry destructively.  Callers
    that need a nonzero exit read the warning code on the completed
    surface instead of rewriting its status.
    """
    try:
        return restore_result, _run_post_restore_check(target_identity=target_identity)
    except BackupStageError as check_exc:
        from dataclasses import replace

        from quickscale_core.dr_engine.recovery import RestoreWarning

        enriched_result = replace(
            restore_result,
            warnings=(
                *restore_result.warnings,
                RestoreWarning(
                    code="post_restore_check_failed",
                    message=(
                        "The restore completed and the database was "
                        "replaced, but the post-restore system check "
                        f"failed: {check_exc} Do not re-run the restore. "
                        "Keep deployment blocked, fix the failing "
                        "system check, and follow the post-finalization "
                        "route in the deployment guide before serving "
                        "traffic again."
                    ),
                ),
            ),
        )
        return enriched_result, "Post-restore system check failed; see warnings."


def _with_restore_relink_failed_warning(
    restore_result: Any, relink_message: str
) -> Any:
    """Report a relink failure on the completed restore it followed.

    The database was already replaced when the checked relink after the
    catalog rewind failed, so the failure rides the completed result as a
    ``restore_relink_failed`` warning — never as a failed restore, which
    routed resume would retry destructively.  Callers that need a nonzero
    exit read the warning code on the completed surface, exactly as for
    ``post_restore_check_failed``.
    """
    from dataclasses import replace

    from quickscale_core.dr_engine.recovery import RestoreWarning

    return replace(
        restore_result,
        warnings=(
            *restore_result.warnings,
            RestoreWarning(code="restore_relink_failed", message=relink_message),
        ),
    )


def _with_post_replacement_failed_warning(restore_result: Any, cause: Any) -> Any:
    """Report a post-replacement failure on the completed restore it followed.

    The typed core error proves the replacement happened independently
    of diagnostic text; the warning carries only the safe classified
    detail of the original failure.
    """
    from dataclasses import replace

    from quickscale_core.dr_engine.recovery import RestoreWarning

    # The typed core error already classified its message through the
    # safe diagnostic boundary; the cause stays on its chain only.
    detail = str(cause)
    return replace(
        restore_result,
        warnings=(
            *restore_result.warnings,
            RestoreWarning(
                code="restore_post_replacement_failed",
                message=(
                    "The database restore completed and the database was "
                    f"replaced, but a later restore step failed: {detail} "
                    "Keep deployment blocked and reconcile the current "
                    "target state by hand before any retry. "
                    "Do not re-run the restore."
                ),
            ),
        ),
    )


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
    A checked-relink failure after the replacement returns the completed
    restore with a ``restore_relink_failed`` warning instead of raising, so
    routed resume never repeats the replacement; the caller still fails the
    run and stops for manual reconciliation.  A later restore step that
    fails after the replacement (the forward migration or a purge-replay
    finalization step) likewise returns the completed restore with a
    ``restore_post_replacement_failed`` warning carrying the safe failure
    diagnostic instead of raising; direct callers read the warning codes
    and fail their run the same way, while the engine's own
    ``restore_backup_source`` keeps the raised-error behaviour.
    Returns a dict with restore/migrate/check status messages.

    *allow_restore* is the owning module's destructive-restore decision for
    this request; omitting it refuses execution outside local ``DEBUG``.
    *source_lost_confirmation* is the typed acknowledgement of the recorded
    source database's name when that database is permanently lost; it is never
    implied by another flag.

    A snapshot present in this catalog restores from the artifact its
    admission resolved, after that artifact's identity is proved against
    this report.  A snapshot absent from this catalog restores as an
    explicit saved report by file path under the owning catalog's
    admission.  The modes never fall back into each other.
    """
    from quickscale_core.dr_engine.orchestration import restore_backup_source

    authoritative_dump = snapshot_report.get("authoritative_dump") or {}
    restore_file = str(authoritative_dump.get("local_path") or "").strip()
    confirmation_value = str(snapshot_report.get("confirmation_value") or "").strip()
    if not restore_file or not confirmation_value:
        catalog_snapshot_id = (
            str(snapshot_report.get("snapshot_id") or "").strip() or None
        )
        if catalog_snapshot_id:
            # A fresh report for a snapshot present without a linked dump
            # carries no file metadata; surface that catalog state's
            # refusal (with its manual next step) instead of the generic
            # missing-metadata refusal.  An absent snapshot keeps the
            # missing-metadata refusal: a saved report without a dump is
            # unusable in either mode.
            from quickscale_core.dr_engine._restore import (
                _SnapshotDumpNotLinkedError,
                _resolve_authoritative_snapshot_dump,
            )

            try:
                _resolve_authoritative_snapshot_dump(catalog_snapshot_id)
            except _SnapshotDumpNotLinkedError:
                raise
            except BackupLookupError, BackupConfigurationError:
                pass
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

    def _run_restore(source: _RestoreSource) -> Any:
        shared_kwargs: dict[str, Any] = {
            "confirmation": confirmation_value,
            "dry_run": False,
            "allow_production": allow_production,
            "allow_restore": allow_restore,
            "recorded_migration_hashes": _recorded_migration_hashes_from_report(
                snapshot_report
            ),
            "recorded_manifest_version": recorded_manifest_version,
            "recorded_project_migration_hashes": recorded_project_migration_hashes,
            "recorded_source_metadata": _recorded_source_metadata_from_report(
                snapshot_report
            ),
            "recovery_point": _recovery_point_from_report(snapshot_report),
            "allow_forward": True,
            "source_lost_confirmation": source_lost_confirmation,
            "guarded_connection_observer": guarded_connections.append,
            "post_restore": _advance_restored_schema,
        }
        if isinstance(source, _CatalogRestoreSource):
            return restore_backup_source(artifact=source.artifact, **shared_kwargs)
        return restore_backup_source(file_path=restore_file, **shared_kwargs)

    from quickscale_core.dr_engine._restore import (
        _RestorePostReplacementError,
        _RestoreRelinkFailedError,
    )

    restore_unfinished = False
    try:
        restore_result = _run_catalog_admission_restore(
            snapshot_report=snapshot_report,
            source_lost_confirmation=source_lost_confirmation,
            run_restore=_run_restore,
        )
    except _RestorePostReplacementError as post_exc:
        # A post-replacement step failed before finalization cleared
        # the replay marker, so the restore did not finish: the
        # finalized-only system check must not run (its pending-replay
        # failure would be misreported as post-finalization guidance).
        restore_unfinished = True
        restore_result = _with_post_replacement_failed_warning(
            post_exc.result, post_exc
        )
    except _RestoreRelinkFailedError as relink_exc:
        # The checked relink runs after the catalog rewind and before this
        # adapter returns, so a relink failure follows a completed
        # replacement: keep the executed result and report the failure as a
        # do-not-rerun warning.  The post-restore check below still runs and
        # may add its own warning; both codes stay on the completed surface.
        restore_result = _with_restore_relink_failed_warning(
            relink_exc.result, str(relink_exc)
        )

    if restore_unfinished:
        check_message = (
            "Post-restore system check skipped; the restore did not finalize."
        )
    else:
        # The forward migration already ran inside the restore, so purge
        # replay and artifact persistence saw the advanced schema.  The
        # health check runs in the serving process under the intended
        # role, bound to the same target.
        target_identity = post_restore.get("target_identity")
        if target_identity is None:
            target_connection = _resolve_post_restore_target(guarded_connections)
            target_identity = _restore_target_identity(target_connection)
        restore_result, check_message = _run_post_restore_check_reported(
            restore_result,
            target_identity=target_identity,
        )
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

    if resolution_mode is None:
        resolution_mode = RestoreSourceResolutionMode.REMOTE_FALLBACK

    result = restore_backup_source(
        artifact_id=artifact_id,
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
