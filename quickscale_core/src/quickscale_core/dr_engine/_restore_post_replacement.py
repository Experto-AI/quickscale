"""Post-replacement restore completion: purge replay finalization and relink.

These steps run after ``pg_restore`` has replaced the database: advance
the restored schema, re-apply the recorded purges, clear the replay
marker, and relink the checked artifact.  A failure here is a
post-replacement failure, reported through the typed errors below
carrying the executed result, never as a retryable failed restore.
They are split out of ``_restore`` so the pipeline itself stays within
the quality gate's size and complexity ceilings without weakening any
proof.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime
from typing import Any

import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine._purge_replay as _purge_replay
import quickscale_core.dr_engine.persistence as _persistence
from quickscale_core.dr_engine._recovery_compatibility import (
    RestoreResult,
    RestoreWarning,
)
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
from quickscale_core.purge_authority import RestoreAttempt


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


def _prepend_restore_warnings(
    result: RestoreResult,
    *warning_groups: tuple[RestoreWarning, ...],
) -> RestoreResult:
    """Prepend each warning group in argument order; later groups come first.

    This preserves the sequential prepends the pipeline applied inline:
    a group passed later in the call ends up ahead of earlier groups.
    """
    combined = result
    for group in warning_groups:
        if group:
            combined = replace(combined, warnings=(*group, *combined.warnings))
    return combined


def _prepare_recorded_history_and_advance(
    *,
    purge_history: tuple[Any, ...],
    cross_database_history: Any,
    post_restore: Callable[[], None] | None,
) -> tuple[Any, ...]:
    """Prepare the recorded history, advance the schema, and merge fresh purges.

    The history table is preserved while the migration recorder is
    restored from the archive; reconcile it before a forward migration
    would try to recreate it.  A forward restore replaces the schema
    with the recovery point's older one, so advance it before
    current-model purge logic or persistence touches tables that may
    not have caught up yet.  A purge can complete on the source while
    ``pg_restore`` runs; it is not covered by the target's advisory
    lock, so re-read the source once the database is replaced, before
    re-applying the union, so the latest recorded purge still wins.
    Returns the merged history; on failure the caller's history is
    untouched.
    """
    _purge_replay.prepare_recorded_purge_history()
    if post_restore is not None:
        post_restore()
    try:
        return _purge_replay.merge_purge_history(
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


def _fallback_reapply_before_reraise(
    purge_history: tuple[Any, ...],
    error: BaseException,
) -> None:
    """Re-apply known purges after a post-replacement step failed.

    The database may already contain a purged organization, so re-apply
    every purge that was known before the failure.  The durable marker
    stays set even when this fallback replay succeeds: a failed source
    re-read may have missed a purge, so only a complete retry may clear
    it.  Returns normally when the caller should re-raise *error*; a
    fallback replay failure raises its own error from *error*.
    """
    if not purge_history:
        return
    try:
        _purge_replay.reapply_recorded_purges(purge_history)
    except _primitives.BackupError as replay_exc:
        replay_exc.add_note(
            "An earlier post-restore step also failed; its raw "
            "diagnostics are withheld."
        )
        raise replay_exc from error


def _finalize_replay(
    *,
    lease: _lock._PostgreSQLLease | _lock._FileLifecycleLease | None,
    purge_history: tuple[Any, ...],
    marker_tokens: Mapping[str, object],
    attempt: RestoreAttempt | None,
    captured_pins: Mapping[str, tuple[datetime, str] | None],
    mark_finalizing_on_lease: Callable[[], None],
) -> None:
    """Re-apply purges and pins, then clear the replay marker on the lease.

    The restore replaced the database with the recovery point, so a
    purge recorded after that point is no longer reflected in it:
    re-apply every recorded purge before the restore is reported
    complete.  *mark_finalizing_on_lease* fires at the exact point the
    failure writer must stop: a failed finalization leaves the
    pre-existing evidence intact and never runs the separate failure
    writer on another connection.
    """
    if purge_history:
        _purge_replay.reapply_recorded_purges(purge_history)
    if captured_pins:
        reapply_lookup = getattr(_persistence, "reapply_rollback_pins", None)
        if reapply_lookup is not None:
            reapply_lookup(captured_pins)
    mark_finalizing_on_lease()
    if attempt is None:
        raise _primitives.BackupError(
            "Restore returned without recording its replay marker."
        )
    if lease is None:
        raise _lock.BackupLockError("Restore requires a live lifecycle lease session.")
    with lease.verified_transaction() as cursor:
        _purge_replay.clear_replay_pending(
            purge_history,
            marker_tokens,
            attempt.attempt_id,
            lease_cursor=cursor,
        )


def _persist_restored_artifact_or_raise_relink(
    *,
    result: RestoreResult,
    artifact: Any,
    snapshot: Any,
    restored_at: datetime,
    metadata_updates_factory: Callable[[], dict[str, Any] | None],
    persist: Callable[..., tuple[RestoreWarning, ...]],
    media_warnings: tuple[RestoreWarning, ...],
    source_lost_warnings: tuple[RestoreWarning, ...],
) -> RestoreResult:
    """Persist the restored artifact metadata or raise the relink error.

    The replacement already executed and the replay marker already
    cleared, so a persistence failure must not read as a retryable
    failed restore: bind the executed result to the typed relink error
    the routed adapter turns into a completed-with-warning surface.
    The provider's atomic recreate/relink rolled back together, leaving
    the snapshot present but unlinked for manual reconciliation.  The
    error message is authored and carries no provider text: a
    persistence diagnostic may embed a restored row value, so it stays
    on the exception chain only.  Media and lost-source warnings are
    attached here so the completed result the adapter reports keeps
    them.  *persist* is the caller's metadata delegate, resolved by the
    caller at call time.
    """
    try:
        restore_warnings = persist(
            artifact,
            restored_at=restored_at,
            snapshot=snapshot,
            metadata_updates=metadata_updates_factory(),
        )
    except Exception as relink_exc:
        relink_result = _prepend_restore_warnings(
            result,
            media_warnings,
            source_lost_warnings,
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


def _convert_post_replacement_error(
    error: BaseException,
    *,
    result: RestoreResult,
    replay_completed: bool,
    purge_history: tuple[Any, ...],
    cross_database_history: Any,
    media_warnings: tuple[RestoreWarning, ...],
    source_lost_warnings: tuple[RestoreWarning, ...],
) -> _RestorePostReplacementError:
    """Bind a post-replacement failure to its executed result.

    Classification comes from the executed result the caller binds,
    never from message text.  The failure is classified through the
    safe diagnostic boundary before it becomes the trusted stage
    message: engine-authored backup errors keep their
    (address-redacted) message, while arbitrary exception text (a pin
    ORM error carrying row detail) is withheld and stays on the chain
    only.
    """
    converted_result = result
    if replay_completed:
        replay_warnings = _purge_replay.purge_replay_warnings(
            purge_history,
            executed=True,
            cross_database=cross_database_history.cross_database,
            source_lost=(cross_database_history.source_lost_database is not None),
        )
        converted_result = _prepend_restore_warnings(
            converted_result,
            replay_warnings,
        )
    converted_result = _prepend_restore_warnings(
        converted_result,
        media_warnings,
        source_lost_warnings,
    )
    from quickscale_core.dr_engine._safe_failures import (
        safe_restore_failure_message,
    )
    from quickscale_core.runtime.redaction import redact_addresses

    if isinstance(error, _primitives.BackupError):
        safe_text = redact_addresses(
            _primitives._redact_database_connection_urls(str(error))
        )
    else:
        safe_text = safe_restore_failure_message(error)
    return _RestorePostReplacementError(
        safe_text,
        result=converted_result,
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
