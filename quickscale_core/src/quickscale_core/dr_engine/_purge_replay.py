"""Re-apply the recorded purges across a database restore.

The preflight reads the target's database purge history before ``pg_restore``,
the retained snapshot reports of the same source and, for a copy, the artifact
and source database histories over the declared read-only source connection.
This module merges those reads (the union rule: a purge recorded by any read
still wins) and re-applies every record through its registered source after
the database is restored, inside the same guarded operation.  A failure is reported as a backup error instead of a warning: the
restored database may contain a purged organization, so the operator must retry
before serving it.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from quickscale_core.dr_engine._errors import BackupError
from quickscale_core.dr_engine._recovery_compatibility import RestoreWarning
from quickscale_core.dr_engine._safe_failures import BackupStageError
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine._safe_failures as _safe_failures
from quickscale_core._purge_authority_types import PurgeAuthorityError
from quickscale_core.runtime.redaction import mark_safe_restore_detail
from quickscale_core.purge_authority import (
    PurgeHistoryRecord,
    RestoreAttempt,
    begin_restore_attempt as _begin_restore_attempt,
    complete_restore_attempt as _complete_restore_attempt,
    clear_purge_history_replay_pending,
    finish_restore_attempt as _finish_restore_attempt,
    mark_purge_history_replay_pending,
    merge_purge_history as _merge_purge_history,
    prepare_purge_history_restore,
    reapply_purge_history,
)

logger = logging.getLogger(__name__)

#: The longest failure detail an owner stores for an attempt.  The detail is a
#: diagnostic, never a recovery decision.  It carries the safe-format marker
#: only when the current code wrote it; an unmarked legacy detail is withheld.
_RESTORE_ATTEMPT_DETAIL_LIMIT = 2000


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


def build_restore_attempt(
    *,
    source_label: str,
    target_database: str,
    cross_database: bool,
    forward: bool,
    archive_tables: frozenset[str] | None,
    history: Sequence[PurgeHistoryRecord],
) -> RestoreAttempt:
    """Return one attempt identity for the evidence an owner records.

    The attempt is minted inside the callback that runs after every restore
    validation and immediately before the marker write, so its start time
    brackets the destructive step.  ``archive_tables`` is the archive's table
    of contents when the host could read it; an owner records a target-database
    commit probe only when the archive carries the probe's table.
    """
    return RestoreAttempt(
        attempt_id=uuid.uuid4(),
        started_at=datetime.now(timezone.utc),
        source=str(source_label)[:512],
        target_database=str(target_database)[:255],
        cross_database=cross_database,
        forward=forward,
        archive_tables=archive_tables,
        history=tuple(history),
    )


def begin_restore_attempt(attempt: RestoreAttempt) -> None:
    """Offer the attempt to the owners before the marker write.

    An owner that stores the evidence fails closed: a restore that cannot keep
    its attempt durable must not reach ``pg_restore``, because a later retry
    could otherwise hide an unrecorded committed attempt from reconciliation.
    An owner on a target that predates the evidence table returns without
    recording and without raising; the durable marker write that follows stays
    the deploy-blocking state, and a successful restore clears it.
    """
    try:
        _begin_restore_attempt(attempt)
    except PurgeAuthorityError as exc:
        raise BackupError(
            "The database restore was refused before pg_restore because the "
            f"restore-attempt evidence could not be recorded: {exc}"
        ) from exc


def finish_restore_attempt(attempt: RestoreAttempt, error: BaseException) -> str | None:
    """Offer a failed attempt's classified safe detail to the owners.

    Only QuickScale-authored stage, preflight, tooling and lease messages are
    stored, marked as the current safe format; any other exception stores the
    fixed withheld message.  The owners derive the outcome from their own
    target-database probe and record it; nothing here clears the marker.  A
    recording failure logs a warning and returns a note for the original
    restore error.
    """
    detail = mark_safe_restore_detail(
        _primitives._redact_database_connection_urls(
            _safe_failures.safe_restore_failure_message(error)
        )
    )[:_RESTORE_ATTEMPT_DETAIL_LIMIT]
    try:
        _finish_restore_attempt(attempt, detail)
    except PurgeAuthorityError as exc:
        logger.warning("The restore-attempt outcome was not recorded: %s", exc)
        return str(exc)
    return None


def complete_restore_attempt(attempt: RestoreAttempt) -> None:
    """Record the attempt as completed after a successful replay.

    The owner marks its evidence row finished; a failure is a backup error
    because the success clear must not run while its own attempt is still
    marked in flight.
    """
    try:
        _complete_restore_attempt(attempt)
    except PurgeAuthorityError as exc:
        raise BackupError(
            "The database restore completed, but its restore-attempt evidence "
            f"could not be completed: {exc}. Retry the restore before deploying."
        ) from exc


def mark_replay_pending(
    history: Sequence[PurgeHistoryRecord],
    *,
    lease_cursor: Any = None,
    attempt: RestoreAttempt | None = None,
) -> dict[str, object]:
    """Record the durable replay-pending marker before ``pg_restore``.

    The restore calls this once it has the final known history and is about to
    replace the database.  The registry runs every registered table's marker,
    including with an empty history, so a source that records its first purge
    only after the restore still has a durable pending state.  A failure
    refuses the restore before ``pg_restore``: a restore that cannot leave a
    durable marker must not start, because a crash afterwards would serve the
    restored database with nothing to detect a missed re-application.  A
    project with no registered history table has nothing to mark.  The returned
    tokens bind the later clear to this marker generation.
    """
    try:
        return mark_purge_history_replay_pending(
            history, lease_cursor=lease_cursor, attempt=attempt
        )
    except PurgeAuthorityError as exc:
        raise BackupError(
            "The database restore was refused before pg_restore because the "
            f"replay-pending marker could not be recorded: {exc}"
        ) from exc


def clear_replay_pending(
    history: Sequence[PurgeHistoryRecord],
    marker_tokens: Mapping[str, object],
    attempt_id: uuid.UUID | None = None,
    *,
    lease_cursor: Any = None,
) -> None:
    """Clear the durable replay-pending marker after the re-application.

    The caller has already re-applied every record, or has no records to
    re-apply and is clearing the restore-level marker.  Each owner receives its
    generation token and the completing attempt id, so a lease loss cannot let
    this restore clear a newer marker.  A failure is reported as a backup error
    rather than a warning: the database is correct, but the durable state still
    says a re-application is pending, and the operator must retry the restore
    so the marker is cleared before a deploy.
    """
    try:
        clear_purge_history_replay_pending(
            history, marker_tokens, attempt_id, lease_cursor=lease_cursor
        )
    except PurgeAuthorityError as exc:
        raise BackupStageError(
            "The database restore completed and re-applied the recorded "
            "purges, but the replay-pending marker could not be cleared. Keep "
            "the deploy blocked and run quickscale_orgs_reconcile_restore before "
            "repeating the restore: a fully successful retry supersedes earlier "
            "`committed` or `unknown` attempts that started before it under the "
            "lifecycle lease, while an unfinished attempt, a late-skewed attempt, "
            "a lost lease or a competing restore keeps this state."
        ) from exc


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
        raise BackupStageError(
            "The database restore completed, but the preserved purge-history "
            "table could not be reconciled with the restored schema. Keep "
            "traffic off and run `manage.py quickscale_orgs_reconcile_restore`; "
            "retry only when its report names it."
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
        raise BackupStageError(
            "The database restore completed, but re-applying the recorded purge "
            "history failed. The restored database may contain a purged "
            "organization; keep traffic off and run `manage.py "
            "quickscale_orgs_reconcile_restore`; retry only when its report names "
            "it."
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
            "the target's and the retained backup reports' purge history; the "
            "source database was acknowledged lost and could not be read"
        )
    elif cross_database:
        history_scope = (
            "the target's, the retained backup reports' and the source "
            "database's purge history"
        )
    else:
        history_scope = (
            "the target's database purge history and the recorded backup reports"
        )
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
