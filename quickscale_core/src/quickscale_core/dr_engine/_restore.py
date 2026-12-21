"""Django-backed restore wrappers and the guarded restore pipeline."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import django
import django.conf as _conf
import django.utils.timezone as _django_timezone

from quickscale_core.dr_engine._primitives import (
    BackupPolicySnapshot,
    ShellCommandRunner,
)
from quickscale_core.dr_engine._recovery_compatibility import (
    RemoteMaterializer,
    ResolvedRestoreSource,
    RestoreResult,
    RestoreSourceResolutionMode,
)
from quickscale_core.dr_engine._restore_admin import (
    _cleanup_admin_restore_upload_directory as _cleanup_admin_restore_upload_directory,
    _iter_admin_restore_upload_chunks as _iter_admin_restore_upload_chunks,
    _resolve_admin_uploaded_restore_artifact as _resolve_admin_uploaded_restore_artifact,
    _stage_admin_restore_upload as _stage_admin_restore_upload,
    restore_admin_uploaded_backup as restore_admin_uploaded_backup,
)
from quickscale_core.dr_engine._restore_diagnostics import (
    _RestoredCapture as _RestoredCapture,
    _SourceLostWindow as _SourceLostWindow,
    _collect_media_restore_warnings as _collect_media_restore_warnings,
    _collect_source_lost_restore_warnings as _collect_source_lost_restore_warnings,
    _lost_source_restore_capture as _lost_source_restore_capture,
    _source_lost_restore_record as _source_lost_restore_record,
    _source_lost_window as _source_lost_window,
)
from quickscale_core.dr_engine._restore_preflight import (
    _TARGET_SCHEMA_OBJECT_SQL as _TARGET_SCHEMA_OBJECT_SQL,
    _artifact_capture_recovery_point as _artifact_capture_recovery_point,
    _configured_base_dir as _configured_base_dir,
    _private_archive_copy as _private_archive_copy,
    _require_archive_catalog_identity as _require_archive_catalog_identity,
    _require_forward_restore_target_compatible as _require_forward_restore_target_compatible,
    _require_regular_artifact_file as _require_regular_artifact_file,
    _require_restore_client_tooling as _require_restore_client_tooling,
    _stable_archive as _stable_archive,
    _target_cursor as _target_cursor,
    _target_schema_object_names as _target_schema_object_names,
)
from quickscale_core.dr_engine._restore_guard import (
    _capture_catalog_state_before_replace,
    _merge_second_purge_decision,
    _require_lease_target_proof,
    _resolve_restore_snapshot_and_recovery_point,
)
from quickscale_core.dr_engine._restore_post_replacement import (
    _RestorePostReplacementError as _RestorePostReplacementError,
    _RestoreRelinkFailedError as _RestoreRelinkFailedError,
    _convert_post_replacement_error,
    _fallback_reapply_before_reraise,
    _finalize_replay,
    _persist_restore_artifact_metadata as _persist_restore_artifact_metadata,
    _persist_restored_artifact_or_raise_relink,
    _prepend_restore_warnings,
    _prepare_recorded_history_and_advance,
)
from quickscale_core.dr_engine._restore_resolution import (
    _SnapshotDumpNotLinkedError as _SnapshotDumpNotLinkedError,
    _ensure_postgresql_18_restore_runtime as _ensure_postgresql_18_restore_runtime,
    _get_restore_compatibility_issues as _get_restore_compatibility_issues,
    _resolve_authoritative_snapshot_dump as _resolve_authoritative_snapshot_dump,
    _resolve_restore_source as _resolve_restore_source,
    _restore_execution_allowed as _restore_execution_allowed,
    _validated_restore_source as _validated_restore_source,
)
from quickscale_core.dr_engine.recovery import (
    BackupRestoreBlocked,
    _execute_restore_for_resolved_source as _core_execute_restore_for_resolved_source,
)

import quickscale_core.dr_engine._connection as _connection
import quickscale_core.dr_engine._cross_database as _cross_database
import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine._restore_boundary as _restore_boundary
import quickscale_core.dr_engine._metadata as _metadata
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine._purge_barrier as _purge_barrier
import quickscale_core.dr_engine._purge_replay as _purge_replay
import quickscale_core.dr_engine._report as _report
import quickscale_core.dr_engine._state as _state  # noqa: F401 - patch seam for snapshot readers
import quickscale_core.dr_engine.persistence as _persistence  # noqa: F401 - patch seam for persistence readers
from quickscale_core.purge_authority import RestoreAttempt

if TYPE_CHECKING:
    pass


def _run_with_attempt_evidence(
    run: Callable[[], RestoreResult],
    record_failure: Callable[[BaseException], None],
) -> RestoreResult:
    """Run the restore body, recording a failed attempt before re-raising.

    The evidence records whether ``pg_restore`` committed; it never clears the
    marker.  A process kill leaves the same probe and attempt row for the
    operator command to inspect.
    """
    try:
        return run()
    except BaseException as error:
        record_failure(error)
        raise


@_restore_boundary.with_restore_boundary
def _execute_restore_for_resolved_source(
    restore_source: ResolvedRestoreSource,
    *,
    confirmation: str,
    dry_run: bool,
    allow_production: bool,
    shell_runner: ShellCommandRunner | None,
    allow_restore: bool = False,
    recorded_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_manifest_version: int | None = None,
    recorded_project_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_source_metadata: Mapping[str, Any] | None = None,
    recovery_point: datetime | None = None,
    allow_forward: bool = False,
    source_lost_confirmation: str | None = None,
    policy: BackupPolicySnapshot | None = None,
    guarded_connection_observer: (
        Callable[[_connection.ResolvedBackupConnection], None] | None
    ) = None,
    post_restore: Callable[[], None] | None = None,
    maintenance_lease: _lock._PostgreSQLLease | _lock._FileLifecycleLease | None = None,
) -> RestoreResult:
    """Run the guarded restore pipeline — Django-backed wrapper around core.

    *recovery_point* is the moment the restore source was captured.  An
    artifact-backed source derives the earliest recorded capture moment from
    its linked snapshot or artifact metadata; a restored report passes the
    recorded database-dump capture time.  The durable purge-authority
    preflight runs before any destructive primitive and refuses an
    unreconciled recovery point, except that a database restore carries the
    target's database purge history across the operation: the preflight reads
    that history, and the restore re-applies every record inside the same
    lifecycle lease after ``pg_restore``.  A purge with no database history
    still refuses, and an unreadable history refuses before any destructive
    step.  Immediately before ``pg_restore`` the owners record a durable
    restore-level replay-pending marker for the known history (and even when
    that history is empty), and it is cleared only after every record is
    re-applied; a failure after ``pg_restore`` re-applies the already-known
    history before it is reported, while the marker keeps the incomplete
    outcome detectable if the process stops or the replay is incomplete.

    An artifact captured from a different database contributes its captured
    history and requires the operator's read-only source declaration
    (``QS_BACKUPS_SOURCE_DB_URL``); the source's current history joins the same
    union and is re-read inside the lease.  An unreachable or unreadable source
    refuses before the database is replaced, because a purge recorded after the
    capture could otherwise return.  Every retained snapshot report of the
    artifact's recorded source contributes its captured history too, so a
    restore of an older point keeps purges recorded only in a newer capture; an
    unreadable retained report refuses before any destructive step.
    *source_lost_confirmation* is the typed acknowledgement of that source
    database's name when it is permanently lost; it skips the source read,
    keeps the captured history of every retained report, emits a warning that
    names the unrecoverable window — the newest readable same-source retained
    capture when it is strictly later than the restored capture, otherwise the
    restored capture — and records that window and its basis on the restored
    artifact's metadata.  *recorded_source_metadata* supplies the same capture
    keys for a source with no artifact row, such as a snapshot report restored
    by file path.

    The restore resolves its target through
    :func:`resolve_guarded_backup_connection`, so the identity guard also
    covers a dry run and the privilege guard covers execution.
    *guarded_connection_observer* receives that resolved connection so a
    caller can bind its post-restore work to the same database target.
    *allow_restore* is the owning module's destructive-restore decision for
    this request; omitting it refuses execution outside local ``DEBUG``.
    *post_restore* runs inside the lease after ``pg_restore`` and before the
    recorded purges are re-applied; a forward restore passes its schema
    advancement there so current-model purge logic never runs against the
    recovery point's older schema.  A forward restore also proves, before any
    destructive step, that the target's schema objects are all defined by the
    archive or that     the target is empty; a target-only object would survive
    ``pg_restore --clean`` while the migration recorder rolled back, and the
    migration that created it would then fail after the database was replaced.
    *maintenance_lease* is a catalog-maintenance lease already acquired by
    :func:`restore_backup_source`; direct callers leave it unset, and the
    non-dry-run boundary wrapper acquires the shared target and source
    boundaries before source validation and the stable-archive copy.  A dry
    run keeps its documented no-lease path.
    """
    lease = maintenance_lease
    _require_regular_artifact_file(restore_source)
    default_connection_settings = django.db.connections["default"].settings_dict

    restore_snapshot, resolved_recovery_point = (
        _resolve_restore_snapshot_and_recovery_point(restore_source, recovery_point)
    )
    captured_pins = _capture_catalog_state_before_replace(
        dry_run=dry_run,
        lease=lease,
        resolved_recovery_point=resolved_recovery_point,
    )
    cross_database_history = _cross_database.resolve_cross_database_history(
        artifact=restore_source.artifact,
        target_settings=default_connection_settings,
        recorded_metadata=recorded_source_metadata,
        source_lost_confirmation=source_lost_confirmation,
        retained_reports_loader=_report.collect_retained_report_metadata,
    )
    source_lost_window = _source_lost_window(
        cross_database_history,
        _lost_source_restore_capture(
            restore_source,
            resolved_recovery_point,
            recorded_source_metadata,
        ),
    )
    first_decision = _purge_barrier._require_restore_purge_barrier(
        recovery_point=resolved_recovery_point,
        operation="Restore",
        replay_allowed=True,
        external_history=cross_database_history.history,
    )
    purge_history: tuple[Any, ...] = first_decision.replay_history
    if not dry_run and allow_forward and purge_history and post_restore is None:
        raise BackupRestoreBlocked(
            "A forward database restore must advance the restored schema before "
            "it re-applies the target's recorded purges; pass the forward "
            "migration step as *post_restore*."
        )

    current_engine = str(default_connection_settings.get("ENGINE") or "").strip()
    backup_connection = _connection.resolve_guarded_backup_connection(
        default_connection_settings,
        operation="restore",
        verify_role=not dry_run,
    )
    _require_lease_target_proof(
        lease=lease,
        dry_run=dry_run,
        backup_connection=backup_connection,
        default_connection_settings=default_connection_settings,
    )
    if guarded_connection_observer is not None:
        guarded_connection_observer(backup_connection)

    media_warnings = _collect_media_restore_warnings(
        restore_source.artifact,
        restore_snapshot,
        recorded_manifest_version=recorded_manifest_version,
    )
    source_lost_warnings = _collect_source_lost_restore_warnings(
        cross_database_history,
        source_lost_window,
    )

    attempt: RestoreAttempt | None = None
    post_replacement_result: RestoreResult | None = None
    replay_completed = False
    marker_tokens: dict[str, object] = {}
    finalizing_on_lease = False

    def _require_lease() -> _lock._PostgreSQLLease | _lock._FileLifecycleLease:
        """Return the restore's live lease or refuse the destructive step."""
        if lease is None:
            raise _lock.BackupLockError(
                "Restore requires a live lifecycle lease session."
            )
        return lease

    def _record_replay_marker() -> None:
        """Record the attempt evidence and the durable marker before ``pg_restore``."""
        nonlocal attempt, marker_tokens
        active_lease = _require_lease()
        candidate = _purge_replay.build_restore_attempt(
            source_label=str(restore_source.confirmation_value),
            target_database=str(backup_connection.settings.get("NAME") or ""),
            cross_database=cross_database_history.cross_database,
            forward=allow_forward,
            archive_tables=_primitives._archive_table_names(
                execution_source.local_path
            ),
            history=purge_history,
        )
        # The attempt evidence is fail-closed when its table exists: a write
        # failure refuses the restore before pg_restore.  A pre-0005 owner
        # returns without evidence and keeps the marker write below.  The
        # attempt, marker and evidence share the verified lease transaction.
        with active_lease.verified_transaction() as cursor:
            marker_tokens = _purge_replay.mark_replay_pending(
                purge_history, lease_cursor=cursor, attempt=candidate
            )
        # Do not run the failure writer for an attempt never committed.
        attempt = candidate

    def _record_attempt_failure(error: BaseException) -> None:
        """Offer a failed attempt's outcome to the evidence owners."""
        if attempt is None or finalizing_on_lease:
            return
        note = _purge_replay.finish_restore_attempt(attempt, error)
        if note:
            error.add_note(f"The restore-attempt evidence was not recorded: {note}")

    def _mark_finalizing_on_lease() -> None:
        """Mark finalization as running on the held lease."""
        nonlocal finalizing_on_lease
        finalizing_on_lease = True

    def _run() -> RestoreResult:
        nonlocal purge_history, finalizing_on_lease, post_replacement_result
        nonlocal replay_completed
        _require_forward_restore_target_compatible(
            archive_path=execution_source.local_path,
            backup_format=execution_source.backup_format,
            connection=backup_connection,
            current_engine=current_engine,
            allow_forward=allow_forward,
        )
        _require_archive_catalog_identity(
            archive_path=execution_source.local_path,
            backup_format=execution_source.backup_format,
            current_engine=current_engine,
            artifact=execution_source.artifact,
        )
        result = _core_execute_restore_for_resolved_source(
            execution_source,
            confirmation=confirmation,
            dry_run=dry_run,
            allow_production=allow_production,
            shell_runner=shell_runner,
            current_engine=current_engine,
            connection_settings=backup_connection.settings,
            is_debug=_conf.settings.DEBUG,
            allow_restore=allow_restore,
            pg_contract_checker=_metadata._require_postgresql_18_contract,
            installed_migration_hashes=_metadata._collect_module_migration_hashes(),
            installed_project_migration_hashes=(
                _metadata._collect_project_migration_hashes()
            ),
            recorded_migration_hashes=recorded_migration_hashes,
            recorded_manifest_version=recorded_manifest_version,
            recorded_project_migration_hashes=recorded_project_migration_hashes,
            allow_forward=allow_forward,
            before_restore=None if dry_run else _record_replay_marker,
        )
        if result.executed:
            # From here on the replacement has happened: any later
            # failure is a post-replacement failure, whatever step
            # raised it.  The callsite binds this result to the typed
            # error so classification never depends on message text.
            post_replacement_result = result
            try:
                purge_history = _prepare_recorded_history_and_advance(
                    purge_history=purge_history,
                    cross_database_history=cross_database_history,
                    post_restore=post_restore,
                )
            except Exception as exc:
                # A step after pg_restore failed.  The database may already
                # contain a purged organization, so re-apply every purge that
                # was known before the failure.  The durable marker stays set
                # even when that fallback replay succeeds: a failed source
                # re-read may have missed a purge, so only a complete retry
                # may clear it.
                _fallback_reapply_before_reraise(purge_history, exc)
                raise
            _finalize_replay(
                lease=lease,
                purge_history=purge_history,
                marker_tokens=marker_tokens,
                attempt=attempt,
                captured_pins=captured_pins,
                mark_finalizing_on_lease=_mark_finalizing_on_lease,
            )
            # Replay evidence may claim success only from here on: a
            # failure above (including in the re-applier itself) never
            # completed the replay it describes.
            replay_completed = True
        replay_warnings = _purge_replay.purge_replay_warnings(
            purge_history,
            executed=result.executed,
            cross_database=cross_database_history.cross_database,
            source_lost=cross_database_history.source_lost_database is not None,
        )
        if replay_warnings:
            result = _prepend_restore_warnings(result, replay_warnings)

        if result.executed and restore_source.artifact is not None:
            restored_at = _django_timezone.now()

            def _metadata_updates() -> dict[str, Any] | None:
                return _source_lost_restore_record(
                    cross_database_history,
                    source_lost_window,
                    restored_at=restored_at,
                )

            result = _persist_restored_artifact_or_raise_relink(
                result=result,
                artifact=restore_source.artifact,
                snapshot=restore_snapshot,
                restored_at=restored_at,
                metadata_updates_factory=_metadata_updates,
                persist=_persist_restore_artifact_metadata,
                media_warnings=media_warnings,
                source_lost_warnings=source_lost_warnings,
            )
        return result

    result: RestoreResult | None = None
    # Validate after the purge preflight, so its refusal keeps precedence, and
    # before the private copy, so an unconfirmed source is never copied.  For a
    # non-dry-run both steps run while the catalog-maintenance boundary is held.
    _validated_restore_source(restore_source, confirmation)
    with _stable_archive(restore_source, dry_run=dry_run) as execution_source:
        if dry_run:
            result = _run()
        else:
            purge_history = _merge_second_purge_decision(
                purge_history=purge_history,
                allow_forward=allow_forward,
                post_restore=post_restore,
                cross_database_history=cross_database_history,
                resolved_recovery_point=resolved_recovery_point,
            )
            try:
                result = _run_with_attempt_evidence(
                    _run,
                    _record_attempt_failure,
                )
            except _RestoreRelinkFailedError, _RestorePostReplacementError:
                raise
            except Exception as post_exc:
                if post_replacement_result is None:
                    raise
                # The replacement already happened, so classification
                # comes from the executed flag, not the diagnostic
                # text: bind the executed result (with the warnings
                # normally prepended after _run) to the typed error.
                raise _convert_post_replacement_error(
                    post_exc,
                    result=post_replacement_result,
                    replay_completed=replay_completed,
                    purge_history=purge_history,
                    cross_database_history=cross_database_history,
                    media_warnings=media_warnings,
                    source_lost_warnings=source_lost_warnings,
                ) from post_exc

    assert result is not None  # noqa: S101 - both branches assign a result
    return _prepend_restore_warnings(result, media_warnings, source_lost_warnings)


def restore_backup_source(
    *,
    artifact: Any = None,
    artifact_id: int | None = None,
    file_path: str | Path | None = None,
    snapshot_id: str | None = None,
    confirmation: str,
    dry_run: bool = False,
    allow_production: bool = False,
    allow_restore: bool = False,
    resolution_mode: RestoreSourceResolutionMode = (
        RestoreSourceResolutionMode.REMOTE_FALLBACK
    ),
    shell_runner: ShellCommandRunner | None = None,
    policy: BackupPolicySnapshot | None = None,
    remote_materializer: RemoteMaterializer | None = None,
    recorded_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_manifest_version: int | None = None,
    recorded_project_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_source_metadata: Mapping[str, Any] | None = None,
    recovery_point: datetime | None = None,
    allow_forward: bool = False,
    source_lost_confirmation: str | None = None,
    guarded_connection_observer: (
        Callable[[_connection.ResolvedBackupConnection], None] | None
    ) = None,
    post_restore: Callable[[], None] | None = None,
) -> RestoreResult:
    """Run guarded restore validation or execution for one restore source.

    *recorded_migration_hashes*, *recorded_manifest_version*, and
    *recorded_project_migration_hashes* carry the manifest identity for a
    source that has no artifact row, such as a snapshot report restored by
    file path; a bare file that records none is refused.  The Django-backed
    restore path compares the identity with the installed modules and
    project-owned apps.  *recovery_point* carries the capture time for a
    source that has no artifact row; an artifact-backed source derives it from
    the artifact.  *recorded_source_metadata* carries that source's captured
    identity and purge history for a report restored by file path.  An artifact
    captured from a different database reads that database's current purge
    history over the read-only connection declared in
    ``QS_BACKUPS_SOURCE_DB_URL`` and refuses when it is unreachable; every
    retained report of the same source contributes its captured history, and a
    request that types the recorded source database name in
    *source_lost_confirmation* skips the source read when the database is lost.  Pass
    *allow_forward* only when the caller completes the forward migration; pass
    that step as *post_restore* so it runs inside the lease before the recorded
    purges are re-applied and the artifact metadata is persisted.  A forward
    restore is refused before any destructive step when the target has schema
    objects the archive does not define and the target is not empty; after
    review, remove those objects and their migration-recorder rows, then retry
    so the forward migration recreates them.  The engine preflight accepts an
    empty target, but a caller that reads its own catalog before this call must
    prepare that catalog first.  A caller
    that runs post-restore work on the same target passes
    *guarded_connection_observer* to receive the guarded connection instead of
    resolving it again.  *allow_restore* is the owning module's
    destructive-restore decision for this request; omitting it refuses
    execution outside local ``DEBUG``.
    """
    result: RestoreResult | None = None
    try:
        with _restore_boundary.restore_admission(
            artifact=artifact,
            artifact_id=artifact_id,
            snapshot_id=snapshot_id,
            file_path=file_path,
            recorded_source_metadata=recorded_source_metadata,
            source_lost_confirmation=source_lost_confirmation,
            dry_run=dry_run,
        ) as (lease, admitted_artifact):
            resolved_snapshot_id = (
                snapshot_id
                if dry_run
                or artifact is not None
                or artifact_id is not None
                or admitted_artifact is None
                else None
            )
            with _resolve_restore_source(
                artifact=admitted_artifact,
                file_path=file_path,
                snapshot_id=resolved_snapshot_id,
                resolution_mode=resolution_mode,
                policy=policy,
                remote_materializer=remote_materializer,
            ) as restore_source:
                result = _execute_restore_for_resolved_source(
                    restore_source,
                    confirmation=confirmation,
                    dry_run=dry_run,
                    allow_production=allow_production,
                    allow_restore=allow_restore,
                    shell_runner=shell_runner,
                    recorded_migration_hashes=recorded_migration_hashes,
                    recorded_manifest_version=recorded_manifest_version,
                    recorded_project_migration_hashes=recorded_project_migration_hashes,
                    recorded_source_metadata=recorded_source_metadata,
                    recovery_point=recovery_point,
                    allow_forward=allow_forward,
                    source_lost_confirmation=source_lost_confirmation,
                    policy=policy,
                    guarded_connection_observer=guarded_connection_observer,
                    post_restore=post_restore,
                    maintenance_lease=lease,
                )
    except _lock.BackupLockReleaseError as exc:
        assert result is not None  # noqa: S101 - raised only after the body
        return _restore_boundary._with_release_warning(result, exc)
    return result


def restore_backup_artifact(
    artifact: Any,
    *,
    confirmation: str,
    dry_run: bool = False,
    allow_production: bool = False,
    allow_restore: bool = False,
    resolution_mode: RestoreSourceResolutionMode = (
        RestoreSourceResolutionMode.REMOTE_FALLBACK
    ),
    shell_runner: ShellCommandRunner | None = None,
    policy: BackupPolicySnapshot | None = None,
    remote_materializer: RemoteMaterializer | None = None,
    source_lost_confirmation: str | None = None,
) -> RestoreResult:
    """Run guarded restore validation or execution for a backup artifact."""
    return restore_backup_source(
        artifact=artifact,
        confirmation=confirmation,
        dry_run=dry_run,
        allow_production=allow_production,
        allow_restore=allow_restore,
        resolution_mode=resolution_mode,
        shell_runner=shell_runner,
        policy=policy,
        remote_materializer=remote_materializer,
        source_lost_confirmation=source_lost_confirmation,
    )
