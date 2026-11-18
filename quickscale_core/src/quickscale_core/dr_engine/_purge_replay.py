"""Re-apply the recorded purges across a database restore.

The preflight reads the target's database purge history before ``pg_restore``
and, for a copy, the artifact and source database histories over the declared
read-only source connection.  This module merges those reads (the union rule:
a purge recorded by any read still wins) and re-applies every record through
its registered source after the database is restored, inside the same guarded
operation.  A failure is reported as a backup error instead of a warning: the
restored database may contain a purged organization, so the operator must retry
before serving it.
"""

from __future__ import annotations

from collections.abc import Sequence

from quickscale_core.dr_engine._recovery_compatibility import RestoreWarning
from quickscale_core.dr_engine.primitives import BackupError
from quickscale_core._purge_authority_types import PurgeAuthorityError
from quickscale_core.purge_authority import (
    PurgeHistoryRecord,
    merge_purge_history as _merge_purge_history,
    prepare_purge_history_restore,
    reapply_purge_history,
)


def merge_purge_history(
    *histories: Sequence[PurgeHistoryRecord],
) -> tuple[PurgeHistoryRecord, ...]:
    """Return the union of history reads as one record per table and organization.

    The restore reads the target's history before the first preflight and again
    inside the lifecycle lease.  Keeping the later completion for each key means
    a purge recorded by either read still wins, even when the archive overwrote
    the table's rows during ``pg_restore``; the later effects completion is kept
    so a media capture can prove its set postdates the deferred deletion.
    """
    return _merge_purge_history(*histories)


def prepare_recorded_purge_history() -> None:
    """Reconcile every preserved history table with the restored schema.

    A history table survives ``pg_restore`` while the migration recorder comes
    from the archive, so a pre-history-migration archive would otherwise make
    the forward migration recreate the existing table.  The owners'
    reconciliation hooks run before that migration; a failure is a backup
    error, not a warning, because the restore cannot safely continue.
    """
    try:
        prepare_purge_history_restore()
    except PurgeAuthorityError as exc:
        raise BackupError(
            "The database restore completed, but the preserved purge-history "
            f"table could not be reconciled with the restored schema: {exc}. "
            "Retry the restore before serving it."
        ) from exc


def reapply_recorded_purges(history: Sequence[PurgeHistoryRecord]) -> None:
    """Re-apply every recorded purge after the database restore.

    The caller holds the lifecycle lease for the whole restore, so the module
    re-applier takes no lease of its own.  An unavailable source, a malformed
    record, or a re-application failure raises :class:`BackupError`: the restore
    already replaced the database, so a silent success would leave a purged
    organization resurrected.
    """
    if not history:
        return
    try:
        reapply_purge_history(history)
    except PurgeAuthorityError as exc:
        raise BackupError(
            "The database restore completed, but re-applying the recorded purge "
            f"history failed: {exc}. The restored database may contain a purged "
            "organization; retry the restore before serving it."
        ) from exc


def purge_replay_warnings(
    history: Sequence[PurgeHistoryRecord],
    *,
    executed: bool,
    cross_database: bool = False,
    source_lost: bool = False,
) -> tuple[RestoreWarning, ...]:
    """Return the operator warning for one restore's replay scope.

    *cross_database* names the artifact and source database as history sources
    when the restore carried a copy's union instead of only the target's rows.
    *source_lost* says the copy skipped the source read because the request
    acknowledged that database as lost; the scope must not claim its history
    was read.
    """
    if not history:
        return ()
    organization_ids = sorted({str(record.organization_id) for record in history})
    count = len(organization_ids)
    noun = "purge" if count == 1 else "purges"
    if source_lost:
        history_scope = (
            "the target's and the backup's purge history; the source database "
            "was acknowledged lost and could not be read"
        )
    elif cross_database:
        history_scope = (
            "the target's, the backup's and the source database's purge history"
        )
    else:
        history_scope = "the target's database purge history"
    if executed:
        message = (
            f"This restore re-applied {count} recorded organization {noun} from "
            f"{history_scope} after the database restore."
        )
        code = "purge_history_reapplied"
    else:
        message = (
            f"This restore will re-apply {count} recorded organization {noun} "
            f"from {history_scope} after the database restore."
        )
        code = "purge_history_replay_planned"
    return (
        RestoreWarning(
            code=code,
            message=message,
            details={"organization_ids": ", ".join(organization_ids)},
        ),
    )
