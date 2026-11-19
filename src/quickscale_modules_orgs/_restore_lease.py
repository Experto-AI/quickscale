"""Organization restore writes on the host's verified PostgreSQL lease."""

from datetime import datetime
from typing import Any
from uuid import UUID

from django.db import connections
from django.utils import timezone
from psycopg2 import sql
from psycopg2.extras import Json

from quickscale_core.runtime import PurgeAuthorityError, RestoreAttempt
from quickscale_modules_orgs._purge_history import (
    REPLAY_PENDING_ORGANIZATION_ID,
    REPLAY_PENDING_PURGE_ID,
    RESTORE_PROBE_APP,
)
from quickscale_modules_orgs._restore_reconciliation import (
    RESTORE_PROBE_TABLE,
    _attempt_history,
    _DETAIL_LIMIT,
)
from quickscale_modules_orgs.models import (
    OrganizationPurgeHistory,
    OrganizationRestoreAttempt,
    RESOLVED_RESTORE_ATTEMPT_OUTCOMES,
    RESTORE_ATTEMPT_OUTCOME_COMMITTED,
    RESTORE_ATTEMPT_OUTCOME_STARTED,
    RESTORE_ATTEMPT_OUTCOME_SUPERSEDED,
    RESTORE_ATTEMPT_OUTCOME_UNKNOWN,
)


def _relation(table: str) -> tuple[str, str] | None:
    """Resolve Django's relation independently of the backup role's search path."""
    with connections["default"].cursor() as cursor:
        cursor.execute(
            "SELECT n.nspname, c.relname FROM pg_catalog.pg_class c "
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.oid = pg_catalog.to_regclass(%s)",
            (table,),
        )
        return cursor.fetchone()


def _history_table() -> sql.Identifier:
    if (
        OrganizationPurgeHistory.objects.db != "default"
        or OrganizationRestoreAttempt.objects.db != "default"
    ):
        raise PurgeAuthorityError(
            "Restore control tables must use the restore database."
        )
    relation = _relation(OrganizationPurgeHistory._meta.db_table)
    if relation is None:
        raise PurgeAuthorityError("The restore database has no purge-history table.")
    return sql.Identifier(*relation)


def mark_organization_replay_on_lease(cursor: Any, attempt: RestoreAttempt) -> datetime:
    """Atomically record the attempt, probe and marker before running pg_restore."""
    history = _history_table()
    marker_id = str(REPLAY_PENDING_ORGANIZATION_ID)
    attempt_relation = _relation(OrganizationRestoreAttempt._meta.db_table)
    if attempt_relation is not None:
        _begin_on_lease(
            cursor, history, sql.Identifier(*attempt_relation), attempt, marker_id
        )
    token = timezone.now()
    upsert = sql.SQL(
        "INSERT INTO {} (organization_id, purge_id, completed_at, effects_completed_at, replay_pending) "
        "VALUES (%s, %s, %s, %s, TRUE) ON CONFLICT (organization_id) DO UPDATE SET "
        "purge_id = excluded.purge_id, completed_at = excluded.completed_at, "
        "effects_completed_at = excluded.effects_completed_at, replay_pending = TRUE"
    ).format(history)
    cursor.execute(upsert, (marker_id, str(REPLAY_PENDING_PURGE_ID), token, None))
    for row in _attempt_history(attempt):
        cursor.execute(
            upsert,
            (
                str(row.organization_id),
                str(row.purge_id),
                row.completed_at,
                row.effects_completed_at,
            ),
        )
    return token


def _supersede_problem(row: tuple, *, started_at: datetime) -> str | None:
    """Return why an earlier attempt cannot be superseded here, or ``None``."""
    if row[3] in RESOLVED_RESTORE_ATTEMPT_OUTCOMES:
        return None
    if row[2] is None or row[3] not in {
        RESTORE_ATTEMPT_OUTCOME_COMMITTED,
        RESTORE_ATTEMPT_OUTCOME_UNKNOWN,
    }:
        return (
            "An earlier restore attempt has not finished; its marker and "
            "evidence were kept."
        )
    if row[5]:
        return (
            "An earlier cross-database restore attempt's source history is "
            "not reconciled; its marker and evidence were kept."
        )
    if row[1] >= started_at:
        return (
            "An earlier restore attempt did not start before this restore; "
            "its marker and evidence were kept."
        )
    if row[2] >= started_at:
        return (
            "An earlier restore attempt finished after this restore started; "
            "its marker and evidence were kept."
        )
    return None


def _require_supersedable_chain(
    cursor: Any, table: sql.Identifier, attempt: RestoreAttempt
) -> None:
    """Refuse before the marker or runner when an earlier attempt blocks it."""
    cursor.execute(
        sql.SQL(
            "SELECT attempt_id::text, started_at, finished_at, outcome, detail, "
            "cross_database FROM {} "
            "ORDER BY started_at DESC, attempt_id DESC FOR UPDATE"
        ).format(table)
    )
    for row in cursor.fetchall():
        problem = _supersede_problem(row, started_at=attempt.started_at)
        if problem is not None:
            raise PurgeAuthorityError(problem)


def _begin_on_lease(
    cursor: Any,
    history: sql.Identifier,
    table: sql.Identifier,
    attempt: RestoreAttempt,
    marker_id: str,
) -> None:
    cursor.execute(
        sql.SQL(
            "SELECT EXISTS (SELECT 1 FROM {} WHERE organization_id = %s AND replay_pending) "
            "AND NOT EXISTS (SELECT 1 FROM {})"
        ).format(history, table),
        (marker_id,),
    )
    legacy_marker = cursor.fetchone()[0]
    _require_supersedable_chain(cursor, table, attempt)
    recorder = _relation(RESTORE_PROBE_TABLE)
    supported = bool(
        recorder
        and attempt.archive_tables
        and ".".join(recorder) in attempt.archive_tables
    )
    probe_name = f"qs-restore-{attempt.attempt_id.hex}" if supported else ""
    cursor.execute(
        sql.SQL(
            "INSERT INTO {} (attempt_id, started_at, source, target_database, cross_database, forward, "
            "probe_supported, probe_name, outcome, detail, legacy_marker, history) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, '', %s, %s)"
        ).format(table),
        (
            str(attempt.attempt_id),
            attempt.started_at,
            attempt.source,
            attempt.target_database,
            attempt.cross_database,
            attempt.forward,
            supported,
            probe_name,
            RESTORE_ATTEMPT_OUTCOME_STARTED,
            legacy_marker,
            Json([row.as_payload() for row in _attempt_history(attempt)]),
        ),
    )
    if supported and recorder is not None:
        cursor.execute(
            sql.SQL("INSERT INTO {} (app, name, applied) VALUES (%s, %s, %s)").format(
                sql.Identifier(*recorder)
            ),
            (RESTORE_PROBE_APP, probe_name, attempt.started_at),
        )


def clear_organization_replay_on_lease(
    cursor: Any, marker_token: object | None, attempt_id: UUID
) -> None:
    """Retire resolved evidence and clear pending replay in the host's transaction."""
    if not isinstance(marker_token, datetime):
        raise PurgeAuthorityError(
            "The restore did not supply a replay marker generation."
        )
    history = _history_table()
    marker_id = str(REPLAY_PENDING_ORGANIZATION_ID)
    cursor.execute(
        sql.SQL(
            "SELECT completed_at FROM {} WHERE organization_id = %s AND replay_pending FOR UPDATE"
        ).format(history),
        (marker_id,),
    )
    if cursor.fetchone() != (marker_token,):
        raise PurgeAuthorityError(
            "The replay marker changed; its marker and evidence were kept."
        )
    relation = _relation(OrganizationRestoreAttempt._meta.db_table)
    if relation is not None:
        _retire_attempts(cursor, sql.Identifier(*relation), marker_token, attempt_id)
    cursor.execute(
        sql.SQL("DELETE FROM {} WHERE organization_id = %s").format(history),
        (marker_id,),
    )
    cursor.execute(
        sql.SQL("UPDATE {} SET replay_pending = FALSE WHERE replay_pending").format(
            history
        )
    )


def _retire_attempts(
    cursor: Any, table: sql.Identifier, token: datetime, attempt_id: UUID
) -> None:
    """Resolve the recorded attempt chain for a completed restore.

    The completing restore proved its own replay under the verified lease, so
    it discharges every earlier attempt that *finished* as ``committed`` or
    ``unknown`` and started before it: those rows are recorded ``superseded``
    by the completing attempt and kept as history.  Resolved earlier rows and
    the completing row are removed.  An unfinished earlier attempt keeps the
    marker and its evidence: the lease does not fence its runner or replay on
    another connection, so a paused process could still replace the database.
    An unresolved cross-database attempt also keeps the marker unless the
    completing retry is itself a cross-database restore that re-read or
    acknowledged the source.  A row ordered ahead of the completing attempt
    (a late-skewed start) or one that did not start strictly earlier refuses
    the clear and keeps every row.  Every write runs on the caller's lease
    cursor, so a terminated backend or a competing restore rolls it back
    atomically.
    """
    cursor.execute(
        sql.SQL(
            "SELECT attempt_id::text, started_at, finished_at, outcome, detail, "
            "cross_database FROM {} "
            "ORDER BY started_at DESC, attempt_id DESC FOR UPDATE"
        ).format(table)
    )
    rows = cursor.fetchall()
    if not rows:  # Forward migration may have just created the evidence table.
        return
    current, *prior = rows
    if current[0] != str(attempt_id) or current[1] > token:
        raise PurgeAuthorityError(
            "A newer restore attempt superseded this completion; its marker and evidence were kept."
        )
    delete_ids = [current[0]]
    superseded: list[tuple[str, str]] = []
    for row in prior:
        if row[3] in RESOLVED_RESTORE_ATTEMPT_OUTCOMES:
            delete_ids.append(row[0])
            continue
        problem = _supersede_problem(row, started_at=current[1])
        if problem is not None:
            raise PurgeAuthorityError(problem)
        detail = f"superseded by {attempt_id}"
        if row[4]:
            detail = f"{detail}; {row[4]}"
        superseded.append((row[0], detail[:_DETAIL_LIMIT]))
    for attempt_text, detail in superseded:
        cursor.execute(
            sql.SQL(
                # The supersede writes outcome = 'superseded' (bound below).
                "UPDATE {} SET outcome = %s, "
                "finished_at = COALESCE(finished_at, %s), detail = %s "
                "WHERE attempt_id = %s::uuid"
            ).format(table),
            (RESTORE_ATTEMPT_OUTCOME_SUPERSEDED, token, detail, attempt_text),
        )
    cursor.execute(
        sql.SQL("DELETE FROM {} WHERE attempt_id = ANY(%s::uuid[])").format(table),
        (delete_ids,),
    )
