"""Django-backed restore wrappers and the guarded restore pipeline."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import django
import django.conf as _conf
import django.utils.timezone as _django_timezone

from quickscale_core.dr_engine._primitives import (
    BackupPolicySnapshot,
    ShellCommandRunner,
)
from quickscale_core.dr_engine._recovery_compatibility import (
    ArtifactLike,
    RemoteMaterializer,
    ResolvedRestoreSource,
    RestoreResult,
    RestoreSourceResolutionMode,
    RestoreWarning,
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
from quickscale_core.dr_engine.recovery import (
    BackupRestoreBlocked,
    _execute_restore_for_resolved_source as _core_execute_restore_for_resolved_source,
    _get_restore_compatibility_issues as _core_get_restore_compatibility_issues,
    _get_restore_source_validation_issues as _core_get_restore_source_validation_issues,
    _require_restore_source_confirmation as _core_require_restore_source_confirmation,
    _resolve_restore_source as _core_resolve_restore_source,
    _restore_execution_allowed as _core_restore_execution_allowed,
)

import quickscale_core.dr_engine._connection as _connection
import quickscale_core.dr_engine._cross_database as _cross_database
import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine._restore_boundary as _restore_boundary
import quickscale_core.dr_engine._metadata as _metadata
import quickscale_core.dr_engine._policy as _policy
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine._purge_barrier as _purge_barrier
import quickscale_core.dr_engine._purge_replay as _purge_replay
import quickscale_core.dr_engine._remote as _remote
import quickscale_core.dr_engine._report as _report
import quickscale_core.dr_engine._state as _state
import quickscale_core.dr_engine.persistence as _persistence
from quickscale_core.purge_authority import RestoreAttempt

if TYPE_CHECKING:
    pass


def _get_restore_compatibility_issues(artifact: Any) -> list[str]:
    """Return restore guardrail issues — delegates to the core implementation."""
    current_engine = str(
        django.db.connections["default"].settings_dict.get("ENGINE") or ""
    ).strip()
    return _core_get_restore_compatibility_issues(
        artifact,
        current_engine,
        installed_migration_hashes=_metadata._collect_module_migration_hashes(),
    )


@contextmanager
def _resolve_restore_source(
    *,
    artifact: Any = None,
    file_path: str | Path | None = None,
    snapshot_id: str | None = None,
    resolution_mode: RestoreSourceResolutionMode = RestoreSourceResolutionMode.REMOTE_FALLBACK,
    policy: BackupPolicySnapshot | None = None,
    remote_materializer: RemoteMaterializer | None = None,
) -> Iterator[ResolvedRestoreSource]:
    """Resolve one restore source — Django-backed wrapper around core."""
    resolved_policy: BackupPolicySnapshot | None = policy

    def _policy_resolver(art: ArtifactLike) -> Any:
        nonlocal resolved_policy
        resolved_policy = _state._resolve_artifact_remote_policy(
            cast("Any", art),
            resolved_policy or _policy._load_active_policy_snapshot(),
        )
        return resolved_policy

    with _core_resolve_restore_source(
        artifact=artifact,
        file_path=file_path,
        snapshot_id=snapshot_id,
        resolution_mode=resolution_mode,
        remote_materializer=remote_materializer
        or _remote._materialize_private_remote_key,
        snapshot_resolver=_resolve_authoritative_snapshot_dump,
        policy_resolver=_policy_resolver,
    ) as restore_source:
        yield restore_source


class _RestoreRelinkFailedError(_primitives.BackupError):
    """The database was replaced, but the checked artifact relink failed.

    Raised only after ``pg_restore`` executed, purge replay and rollback-pin
    re-application ran, and the replay marker cleared: the replacement is
    complete even though the restored catalog could not prove the admitted
    artifact's snapshot linkage.  Carries the executed :class:`RestoreResult`
    so the routed adapter can report a completed restore with a
    do-not-rerun warning instead of a retryable failure.  Other callers keep
    the raised-error behaviour.
    """

    def __init__(self, message: str, *, result: RestoreResult) -> None:
        """Bind the failure message to the executed restore result."""
        super().__init__(message)
        self.result = result


class _RestorePostReplacementError(_primitives.BackupStageError):
    """A restore step failed after ``pg_restore`` already replaced the database.

    Carries the executed result so the routed adapter can report a
    completed restore with a do-not-rerun warning instead of a
    retryable failure, independently of the diagnostic text the
    failing step produced.  Other callers keep the raised-error
    behaviour (this type remains a stage error).
    """

    def __init__(self, message: str, *, result: RestoreResult) -> None:
        """Bind the failure message to the executed restore result."""
        super().__init__(message)
        self.result = result


class _SnapshotDumpNotLinkedError(BackupRestoreBlocked):
    """A present, non-deleted snapshot has no authoritative dump linked yet.

    A capture interrupted after its pending snapshot row was written, or a
    restore interrupted after the database was replaced but before artifact
    metadata was re-recorded, leaves exactly this state.  It is distinct
    from a deletion tombstone: catalog admission refuses it before any
    engine invocation, while a tombstoned snapshot keeps refusing in
    every mode.  Only a snapshot genuinely absent from the target
    catalog takes the explicit saved-report route.
    """


def _resolve_authoritative_snapshot_dump(snapshot_id: str) -> Any:
    """Resolve a snapshot id to its authoritative database dump artifact."""
    snapshot = _state.get_backup_snapshot(snapshot_id)
    if snapshot.status == "deleted":
        raise BackupRestoreBlocked(
            f"Restore blocked because snapshot '{snapshot.snapshot_id}' has been deleted or pruned."
        )

    artifact = snapshot.authoritative_dump
    if artifact is None:
        raise _SnapshotDumpNotLinkedError(
            "Restore blocked because the requested snapshot does not have an "
            "authoritative database dump artifact. The snapshot row is "
            "present in this catalog, so the saved-report route does not "
            "apply: if a restore already replaced the database, keep "
            "deployment blocked and follow the interrupted-restore runbook "
            "(with the orgs module: reconcile with `quickscale_orgs_reconcile_restore`; without it: keep deployment blocked and escalate to the rollback owner) to decide "
            "the manual next step before retrying; otherwise capture a "
            "fresh recovery point. A reconciliation retry instruction "
            "does not prove this catalog can admit the source; if the "
            "retry refuses the same way, stop and escalate instead of "
            "retrying again."
        )

    return artifact


def _ensure_postgresql_18_restore_runtime(current_engine: str) -> None:
    """Require the current restore runtime — delegates to core + Django-backed checker."""
    from quickscale_core.dr_engine.recovery import (
        _ensure_postgresql_18_restore_runtime as _core_ensure_runtime,
    )

    _core_ensure_runtime(
        current_engine,
        require_contract=_metadata._require_postgresql_18_contract,
    )


def _restore_execution_allowed(*, allow_restore: bool = False) -> bool:
    """Return whether destructive restore execution is permitted (Django-backed).

    *allow_restore* is the owning module's destructive-restore decision for
    this request; the engine itself never reads that module's environment.
    """
    return _core_restore_execution_allowed(
        is_debug=_conf.settings.DEBUG, allow_restore=allow_restore
    )


def _validated_restore_source(
    restore_source: ResolvedRestoreSource,
    confirmation: str,
) -> None:
    """Reject an unconfirmed or invalid source before the archive copy."""
    _core_require_restore_source_confirmation(restore_source, confirmation)
    source_issues = _core_get_restore_source_validation_issues(restore_source)
    if source_issues:
        raise BackupRestoreBlocked(
            "Restore blocked because backup validation failed: "
            + "; ".join(source_issues)
        )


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

        if result.executed:
            try:
                # The history table is preserved while the migration recorder is
                # restored from the archive; reconcile it before a forward
                # migration would try to recreate it.
                _purge_replay.prepare_recorded_purge_history()
                if post_restore is not None:
                    # A forward restore replaces the schema with the recovery
                    # point's older one.  Advance it before current-model purge
                    # logic or persistence touches tables that may not have
                    # caught up yet.
                    post_restore()
                # A purge can complete on the source while pg_restore runs; it is
                # not covered by the target's advisory lock.  Re-read the source
                # once the database is replaced, before re-applying the union, so
                # the latest recorded purge still wins.
                try:
                    purge_history = _purge_replay.merge_purge_history(
                        purge_history,
                        cross_database_history.refresh(),
                    )
                except BackupRestoreBlocked as exc:
                    raise _primitives.BackupStageError(
                        "The database restore completed, but the source database "
                        "purge history could not be re-read. Keep traffic off and "
                        "run `manage.py quickscale_orgs_reconcile_restore`; retry "
                        "only when its report names it."
                    ) from exc
            except Exception as exc:
                # A step after pg_restore failed.  The database may already
                # contain a purged organization, so re-apply every purge that
                # was known before the failure.  The durable marker stays set
                # even when that fallback replay succeeds: a failed source
                # re-read may have missed a purge, so only a complete retry
                # may clear it.
                if purge_history:
                    try:
                        _purge_replay.reapply_recorded_purges(purge_history)
                    except _primitives.BackupError as replay_exc:
                        replay_exc.add_note(
                            "An earlier post-restore step also failed; its raw "
                            "diagnostics are withheld."
                        )
                        raise replay_exc from exc
                raise
            if purge_history:
                # The restore replaced the database with the recovery point, so
                # a purge recorded after that point is no longer reflected in
                # it.  Re-apply every recorded purge before the restore is
                # reported complete.
                _purge_replay.reapply_recorded_purges(purge_history)
            if captured_pins:
                reapply_lookup = getattr(_persistence, "reapply_rollback_pins", None)
                if reapply_lookup is not None:
                    reapply_lookup(captured_pins)
            # A failed finalization leaves the pre-existing evidence intact:
            # do not run the separate failure writer on another connection.
            finalizing_on_lease = True
            if attempt is None:
                raise _primitives.BackupError(
                    "Restore returned without recording its replay marker."
                )
            with _require_lease().verified_transaction() as cursor:
                _purge_replay.clear_replay_pending(
                    purge_history,
                    marker_tokens,
                    attempt.attempt_id,
                    lease_cursor=cursor,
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
            result = replace(
                result,
                warnings=(*replay_warnings, *result.warnings),
            )

        if result.executed and restore_source.artifact is not None:
            restored_at = _django_timezone.now()
            try:
                restore_warnings = _persist_restore_artifact_metadata(
                    restore_source.artifact,
                    restored_at=restored_at,
                    snapshot=restore_snapshot,
                    metadata_updates=_source_lost_restore_record(
                        cross_database_history,
                        source_lost_window,
                        restored_at=restored_at,
                    ),
                )
            except Exception as relink_exc:
                # The replacement already executed and the replay marker
                # already cleared above, so this failure must not read as a
                # retryable failed restore: bind the executed result to a
                # typed error the routed adapter turns into a
                # completed-with-warning surface.  The provider's atomic
                # recreate/relink rolled back together, leaving the
                # snapshot present but unlinked for manual reconciliation.
                # The message is authored and carries no provider text: a
                # persistence diagnostic may embed a restored row value, so
                # it stays on the exception chain only.  Media and
                # lost-source warnings are normally prepended after _run
                # returns; attach them here so the completed result the
                # adapter reports keeps them.
                relink_result = result
                if media_warnings:
                    relink_result = replace(
                        relink_result,
                        warnings=(*media_warnings, *relink_result.warnings),
                    )
                if source_lost_warnings:
                    relink_result = replace(
                        relink_result,
                        warnings=(*source_lost_warnings, *relink_result.warnings),
                    )
                raise _RestoreRelinkFailedError(
                    "The database restore completed and the database was "
                    "replaced, but the checked artifact relink after the "
                    "catalog rewind could not be proved. "
                    "Keep deployment blocked and reconcile the restored "
                    "catalog by hand (with the orgs module: "
                    "`quickscale_orgs_reconcile_restore`; without it: keep "
                    "deployment blocked and escalate to the rollback owner) "
                    "before recording any completion. Do not re-run the restore.",
                    result=relink_result,
                ) from relink_exc
            if restore_warnings:
                result = replace(
                    result,
                    warnings=(*result.warnings, *restore_warnings),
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
                converted_result = post_replacement_result
                if replay_completed:
                    replay_warnings = _purge_replay.purge_replay_warnings(
                        purge_history,
                        executed=True,
                        cross_database=cross_database_history.cross_database,
                        source_lost=(
                            cross_database_history.source_lost_database is not None
                        ),
                    )
                    if replay_warnings:
                        converted_result = replace(
                            converted_result,
                            warnings=(*replay_warnings, *converted_result.warnings),
                        )
                if media_warnings:
                    converted_result = replace(
                        converted_result,
                        warnings=(*media_warnings, *converted_result.warnings),
                    )
                if source_lost_warnings:
                    converted_result = replace(
                        converted_result,
                        warnings=(*source_lost_warnings, *converted_result.warnings),
                    )
                # Classify the original failure through the safe
                # diagnostic boundary before it becomes the trusted
                # stage message: engine-authored backup errors keep
                # their (address-redacted) message, while arbitrary
                # exception text (a pin ORM error carrying row detail)
                # is withheld and stays on the chain only.
                from quickscale_core.dr_engine._safe_failures import (
                    safe_restore_failure_message,
                )
                from quickscale_core.runtime.redaction import redact_addresses

                if isinstance(post_exc, _primitives.BackupError):
                    safe_text = redact_addresses(
                        _primitives._redact_database_connection_urls(str(post_exc))
                    )
                else:
                    safe_text = safe_restore_failure_message(post_exc)

                raise _RestorePostReplacementError(
                    safe_text,
                    result=converted_result,
                ) from post_exc

    assert result is not None  # noqa: S101 - both branches assign a result
    if media_warnings:
        result = replace(result, warnings=(*media_warnings, *result.warnings))
    if source_lost_warnings:
        result = replace(result, warnings=(*source_lost_warnings, *result.warnings))
    return result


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


def _persist_restore_artifact_metadata(
    artifact: Any,
    *,
    restored_at: datetime,
    snapshot: Any = None,
    metadata_updates: dict[str, Any] | None = None,
) -> tuple[RestoreWarning, ...]:
    """Persist the restored artifact and snapshot metadata.

    The provider recreates the artifact row the restored database no longer
    contains and relinks its snapshot.  *metadata_updates* records a
    request-specific restore decision on the recreated artifact.  A metadata
    failure raises; it is never reported as a warning on an otherwise
    successful restore.

    Delegates to the persistence provider.
    """
    return _persistence.update_artifact_after_restore(
        artifact,
        restored_at=restored_at,
        snapshot=snapshot,
        metadata_updates=metadata_updates,
    )
