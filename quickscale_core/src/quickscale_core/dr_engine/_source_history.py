"""Read-only purge-history reads over a declared source connection.

A cross-database restore reads the source database's current history
over the operator-declared read-only ``QS_BACKUPS_SOURCE_DB_URL``
connection and every registered live-tombstone table over a routed
connection.  The source connection opens in a read-only session and
only reads the registered history tables; a missing, malformed,
unreachable or unreadable source refuses the restore before any
destructive step.  This module owns that read cluster so
``_cross_database`` keeps only the capture-metadata identity/history
resolution.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from quickscale_core._purge_authority_types import PurgeAuthorityError
from quickscale_core.dr_engine import _connection
from quickscale_core.dr_engine import _purge_replay
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
from quickscale_core.purge_authority import PurgeHistoryRecord
from quickscale_core.purge_authority import _validate_purge_history_record
from quickscale_core.purge_authority import registered_purge_history_tables

#: The operator declaration that names the source database's read-only login.
SOURCE_DB_URL_ENV_VAR = "QS_BACKUPS_SOURCE_DB_URL"


#: A restore-level replay-pending marker is stored under the nil organization
#: UUID.  It is never a real organization and never joins a purge-history read.
_RESTORE_MARKER_ORGANIZATION_ID = uuid.UUID(int=0)


def _safe_history_table_label(table_name: str) -> str:
    """Render a history table name only when the code registers that table.

    A captured purge history may name an arbitrary table, so its text is
    untrusted metadata.  An unregistered name is withheld rather than echoed
    into a classified refusal; the registered set is code-declared.
    """
    if table_name in registered_purge_history_tables():
        return repr(table_name)
    return "an unverified purge-history table"


def _parse_uuid(value: object) -> uuid.UUID:
    """Parse one metadata UUID, refusing a missing or malformed value."""
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value or ""))
    except (AttributeError, TypeError, ValueError) as exc:
        raise BackupRestoreBlocked(
            "Restore blocked because the backup artifact's captured purge "
            "history carries no valid UUID."
        ) from exc


def _parse_completed_at(value: object) -> datetime:
    """Parse one metadata completion time and require a timezone-aware value."""
    try:
        parsed = datetime.fromisoformat(str(value or ""))
    except ValueError as exc:
        raise BackupRestoreBlocked(
            "Restore blocked because the backup artifact's captured purge "
            "history carries no valid completion time."
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise BackupRestoreBlocked(
            "Restore blocked because the backup artifact's captured purge "
            "history carries a naive completion time."
        )
    return parsed


def _parse_optional_completed_at(value: object) -> datetime | None:
    """Parse an optional effects completion; a missing value stays unknown."""
    if value is None or str(value).strip() == "":
        return None
    return _parse_completed_at(value)


@contextmanager
def _read_only_source_cursor(
    connection: _connection.ResolvedBackupConnection,
) -> Iterator[Any]:
    """Yield a cursor on a read-only session over the declared source connection."""
    if not connection.url:
        raise BackupRestoreBlocked(
            f"Restore blocked because {SOURCE_DB_URL_ENV_VAR} did not resolve "
            "to a connection URL; the source purge history cannot be read."
        )
    try:
        import psycopg2
    except ImportError as exc:  # pragma: no cover - generated projects pin psycopg2
        raise BackupRestoreBlocked(
            f"{SOURCE_DB_URL_ENV_VAR} requires psycopg2 to read the source "
            "purge history."
        ) from exc

    try:
        database_connection = psycopg2.connect(connection.url)
    except psycopg2.Error:
        raise BackupRestoreBlocked(
            "Restore blocked because the declared read-only source connection "
            f"({SOURCE_DB_URL_ENV_VAR}) is unreachable; check the declared "
            "source connection, because a purge recorded after the capture "
            "could otherwise return."
        ) from None

    try:
        try:
            database_connection.set_session(readonly=True, autocommit=True)
        except psycopg2.Error:
            raise BackupRestoreBlocked(
                "Restore blocked because the declared source connection could "
                "not open a read-only session; the restore never writes to the "
                "source database, so check the declared source role."
            ) from None
        with database_connection.cursor() as cursor:
            yield cursor
    finally:
        database_connection.close()


def _require_read_only_session(cursor: Any) -> None:
    """Refuse a source cursor whose session is not read-only."""
    cursor.execute("SHOW transaction_read_only")
    row = cursor.fetchone()
    value = str(row[0]).strip().lower() if row else ""
    if value not in {"on", "true", "1"}:
        raise BackupRestoreBlocked(
            "Restore blocked because the declared source connection did not "
            "open a read-only transaction; the source purge history is read, "
            "never written."
        )


def _read_source_purge_history(
    connection: _connection.ResolvedBackupConnection,
    captured_history: Sequence[PurgeHistoryRecord],
    *,
    label: str = SOURCE_DB_URL_ENV_VAR,
) -> tuple[PurgeHistoryRecord, ...]:
    """Read every registered history table over the read-only connection."""
    table_names = sorted(
        {
            *registered_purge_history_tables(),
            *(record.table_name for record in captured_history),
        }
    )
    records: list[PurgeHistoryRecord] = []
    with _read_only_source_cursor(connection) as cursor:
        _require_read_only_session(cursor)
        for table_name in table_names:
            records.extend(_read_source_table(cursor, table_name, label=label))
    return _purge_replay.merge_purge_history(records)


def read_purge_history_over_connection(
    connection: _connection.ResolvedBackupConnection,
    *,
    label: str,
) -> tuple[PurgeHistoryRecord, ...]:
    """Read every registered history table over *connection*, read-only.

    A routed media sync uses this to read the destination database's history
    before it copies the captured set.  An unreachable or unreadable destination
    refuses the sync instead of treating the destination as purge-free.
    """
    return _read_source_purge_history(connection, (), label=label)


def read_recorded_purges_over_connection(
    connection: _connection.ResolvedBackupConnection,
    *,
    label: str,
) -> tuple[Any, ...]:
    """Read every registered live-tombstone table over *connection*.

    A routed media sync must corroborate the destination's tombstones against
    its history before copying.  A missing tombstone table means that database
    installs no module that records one; an unreadable table refuses the sync.
    """
    from psycopg2 import errors as pg_errors
    from psycopg2 import sql

    from quickscale_core.dr_engine.purge_barrier import RecordedPurge
    from quickscale_core._recorded_purge_registry import (
        registered_recorded_purge_sources,
    )

    sources = registered_recorded_purge_sources()
    if not sources:
        return ()
    records: list[Any] = []
    with _read_only_source_cursor(connection) as cursor:
        _require_read_only_session(cursor)
        for source in sources:
            statement = sql.SQL("SELECT {}, {} FROM {}").format(
                sql.Identifier(source.organization_column),
                sql.Identifier(source.purged_at_column),
                sql.Identifier(source.table_name),
            )
            try:
                cursor.execute(statement)
            except pg_errors.UndefinedTable:
                continue
            except Exception:
                raise BackupRestoreBlocked(
                    "Restore blocked because the recorded-purge table "
                    f"{source.table_name!r} could not be read over {label}; "
                    "the source history is unreadable."
                ) from None
            for organization_id, purged_at in cursor.fetchall():
                records.append(
                    RecordedPurge(
                        organization_id=_parse_uuid(organization_id),
                        purged_at=_parse_completed_at(purged_at),
                    )
                )
    return tuple(
        sorted(records, key=lambda item: (item.purged_at, str(item.organization_id)))
    )


def _read_source_table(
    cursor: Any,
    table_name: str,
    *,
    label: str = SOURCE_DB_URL_ENV_VAR,
) -> tuple[PurgeHistoryRecord, ...]:
    """Read one history table, refusing an absent or unreadable table."""
    try:
        from psycopg2 import errors as pg_errors
        from psycopg2 import sql
    except ImportError as exc:  # pragma: no cover - generated projects pin psycopg2
        raise BackupRestoreBlocked(
            f"{label} requires psycopg2 to read the purge history."
        ) from exc

    statement = sql.SQL(
        "SELECT organization_id, purge_id, completed_at, effects_completed_at FROM {}"
    ).format(sql.Identifier(table_name))
    try:
        cursor.execute(statement)
    except pg_errors.UndefinedColumn:
        # A source database from before the effects column existed is still
        # readable; its effects completion is unknown, so a media sync will
        # treat the purge as unproven while a database restore can replay it.
        cursor.execute(
            sql.SQL("SELECT organization_id, purge_id, completed_at FROM {}").format(
                sql.Identifier(table_name)
            )
        )
    except pg_errors.UndefinedTable:
        raise BackupRestoreBlocked(
            "Restore blocked because the database has no reachable "
            f"purge-history table {_safe_history_table_label(table_name)} over "
            f"{label}; the history is unresolved, so a "
            "recorded purge could return. Install the same history-producing "
            "modules on that database and confirm the role can resolve its "
            "schema."
        ) from None
    except Exception:
        raise BackupRestoreBlocked(
            "Restore blocked because the source purge-history table "
            f"{_safe_history_table_label(table_name)} could not be read over "
            f"{label}; the source history is unreadable."
        ) from None

    return tuple(
        _record_from_row(table_name, row)
        for row in cursor.fetchall()
        if row[0] != _RESTORE_MARKER_ORGANIZATION_ID
    )


def _record_from_row(
    table_name: str,
    row: Sequence[object],
) -> PurgeHistoryRecord:
    """Validate one source history row against the shared record contract."""
    if len(row) not in (3, 4):
        raise BackupRestoreBlocked(
            "Restore blocked because the source purge-history table "
            f"{_safe_history_table_label(table_name)} returned a row that does "
            "not carry an organization, purge ID, completion time and optional "
            "effects completion."
        )
    if len(row) == 3:
        organization_id, purge_id, completed_at = row
        effects_completed_at = None
    else:
        organization_id, purge_id, completed_at, effects_completed_at = row
    record = PurgeHistoryRecord(
        table_name=table_name,
        organization_id=_parse_uuid(organization_id),
        purge_id=_parse_uuid(purge_id),
        completed_at=completed_at,  # type: ignore[arg-type]
        effects_completed_at=effects_completed_at,  # type: ignore[arg-type]
    )
    try:
        return _validate_purge_history_record(record, table_name=table_name)
    except PurgeAuthorityError:
        raise BackupRestoreBlocked(
            "Restore blocked because the source purge-history table "
            f"{_safe_history_table_label(table_name)} returned a malformed "
            "row; recover or corroborate the retained evidence before "
            "restoring."
        ) from None
