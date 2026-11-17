"""Durable deletion-intent authority outside the restorable database.

The authority is a module-neutral port (:class:`PurgeAuthorityPort`) with one
filesystem adapter (:class:`FilesystemPurgeAuthority`).  The adapter keeps an
append-only JSON Lines journal per organization under the project's private
``.quickscale/backups/purge-authority/`` directory, which sits outside both the
database and ``MEDIA_ROOT``.  Restoring a pre-purge database dump therefore
does not erase the intent or its terminal outcome.

The journal is append-only.  Each append publishes the existing content plus
the new event by atomically replacing the journal file, so an interrupted
append leaves the previous complete journal readable.  Writes for one
organization are serialized by an advisory filesystem lock whose lock file
survives journal replacement, so concurrent writers cannot erase an
acknowledged event.  A stream header names
the organization and the schema version; each ``intent`` event records one
approved deletion intent, each ``terminal`` event records the completion of
one intent, and each ``effects`` event records that the intent's deferred file
effects completed.  A pending intent has no terminal event.  A retry appends a new intent instead of rewriting the
previous attempt.  Repeating an identical write is idempotent; repeating one
with different content fails closed, so the journal never silently changes
history.  The first terminal event for an intent wins and later conflicting
terminals are refused.

Storage is fail-closed.  A missing directory means no records, but an
unreadable, malformed, truncated, symlinked, or otherwise unexpected journal
raises :class:`PurgeAuthorityError` instead of being skipped.  The directory is
owner-only (``0700``) and each journal is owner-only (``0600``).  There is no
pruning or removal method: records are retained until an explicit future
retention decision establishes its own evidence across every retained recovery
point.  The first backup capture creates the directory when it is absent and
the project retains no recovery point, and the orgs purge command creates it
only when the project retains no recovery point; the adapter itself never
creates a missing store, so a configured project that cannot locate one treats
it as unavailable rather than as a fresh project.

The existing ``.quickscale/backups/purge-records/`` records remain readable as
legacy terminal history through :meth:`FilesystemPurgeAuthority.read_legacy_terminal`;
:meth:`FilesystemPurgeAuthority.read_legacy_provisional` exposes an unfinished
v1 attempt whose own terminal mark is missing.  This module does not convert,
rewrite, or prune the legacy records.  The orgs purge command is bound to this
port, and the DR restore preflight reads the journal and both legacy readers
before a destructive restore or media sync.

The organizations module also records each completed purge in a database table
beside the journal.  Its owner registers that table with
:func:`register_purge_history_table`; the DR engine excludes every registered
table from a database dump, and because ``pg_restore --clean`` drops only the
objects present in the archive, the live history survives a restore.  The
registration also carries the owner's reader and re-applier, so an in-place
restore reads the target's recorded purges before ``pg_restore`` and re-applies
them afterwards without the DR engine naming the owning module.

The port names no Django model, module setting, or ``dr_engine`` internal.  A
future object-store adapter implements the same protocol; this slice ships only
the local filesystem adapter.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from quickscale_core._purge_authority_journal import (
    FilesystemPurgeAuthority as FilesystemPurgeAuthority,
    get_purge_authority as get_purge_authority,
    get_purge_authority_directory as get_purge_authority_directory,
)
from quickscale_core._purge_authority_types import (
    PURGE_AUTHORITY_SCHEMA_VERSION as PURGE_AUTHORITY_SCHEMA_VERSION,
    PurgeAuthorityError as PurgeAuthorityError,
    PurgeAuthorityPort as PurgeAuthorityPort,
    PurgeEffects as PurgeEffects,
    PurgeIntent as PurgeIntent,
    PurgeIntentState as PurgeIntentState,
    PurgeTerminal as PurgeTerminal,
)


@dataclass(frozen=True)
class PurgeHistoryRecord:
    """One database purge-history row a restore re-applies.

    ``table_name`` names the registered source it was read from, so a record
    stays bound to its owning module's reader and re-applier without the DR
    engine naming that module.  ``purge_id`` is the purge-authority intent the
    completed purge recorded, and ``completed_at`` is the purge completion the
    recovery point is compared with.
    """

    table_name: str
    organization_id: uuid.UUID
    purge_id: uuid.UUID
    completed_at: datetime


@dataclass(frozen=True)
class PurgeHistorySource:
    """One registered purge-history table and its owner's restore hooks.

    The reader returns the table's current rows and fails closed instead of
    returning a partial history.  The re-applier receives the records a restore
    read before ``pg_restore`` and must put every one of them back in effect in
    the restored database: the purge's data deletion, its tombstone, and its
    history row.  It runs inside the caller's guarded operation, so it takes no
    lease of its own.  The optional ``prepare_restore`` hook runs after
    ``pg_restore`` and before a forward migration: the table is deliberately
    preserved, so the owner reconciles it with the restored migration state
    before the ordinary migration tries to create it again.
    """

    table_name: str
    read: Callable[[], Sequence[PurgeHistoryRecord]]
    reapply: Callable[[Sequence[PurgeHistoryRecord]], None]
    prepare_restore: Callable[[], None] | None = None


_PURGE_HISTORY_TABLES: set[str] = set()
_PURGE_HISTORY_SOURCES: dict[str, PurgeHistorySource] = {}


def register_purge_history_table(
    table_name: str,
    *,
    read: Callable[[], Sequence[PurgeHistoryRecord]] | None = None,
    reapply: Callable[[Sequence[PurgeHistoryRecord]], None] | None = None,
    prepare_restore: Callable[[], None] | None = None,
) -> None:
    """Declare one database purge-history table the DR engine must exclude.

    The module that owns the table calls this from its ``AppConfig.ready``, so
    the DR engine excludes the history without naming another module's table.
    Registration is idempotent, and a malformed name fails closed instead of
    producing a dump exclusion that cannot match the table it preserves.

    A declaration that expects an in-place restore to re-apply its history also
    passes ``read`` and ``reapply``: the owner's reader and its idempotent
    re-application.  A table declared without both hooks still participates in
    dump exclusion, but a restore refuses to proceed while a registered table
    declares no reader, because it cannot prove which purges must win.
    """
    if not isinstance(table_name, str):
        raise TypeError("a purge-history table name must be a string")
    normalized = table_name.strip()
    if not normalized:
        raise ValueError("a purge-history table name must not be empty")
    if (read is None) != (reapply is None):
        raise TypeError(
            "a purge-history table declares both its read and reapply hooks, or neither"
        )
    if read is not None and not callable(read):
        raise TypeError("a purge-history reader must be callable")
    if reapply is not None and not callable(reapply):
        raise TypeError("a purge-history replayer must be callable")
    if prepare_restore is not None and not callable(prepare_restore):
        raise TypeError("a purge-history restore preparer must be callable")
    _PURGE_HISTORY_TABLES.add(normalized)
    if read is not None and reapply is not None:
        _PURGE_HISTORY_SOURCES[normalized] = PurgeHistorySource(
            table_name=normalized,
            read=read,
            reapply=reapply,
            prepare_restore=prepare_restore,
        )


def registered_purge_history_tables() -> tuple[str, ...]:
    """Return every declared purge-history table in stable order."""
    return tuple(sorted(_PURGE_HISTORY_TABLES))


def read_purge_history() -> tuple[PurgeHistoryRecord, ...]:
    """Read every registered purge-history table before a destructive restore.

    A registered table without a reader is unavailable history, not an empty
    one: the restore cannot prove which purges must be re-applied.  A reader
    that raises or returns a malformed record also fails closed, so a partial
    history never decides a restore.  Records are de-duplicated per
    organization and table, keeping the latest completion, and returned in a
    stable order.
    """
    records: dict[tuple[str, uuid.UUID], PurgeHistoryRecord] = {}
    for table_name in sorted(_PURGE_HISTORY_TABLES):
        source = _PURGE_HISTORY_SOURCES.get(table_name)
        if source is None:
            raise PurgeAuthorityError(
                f"the registered purge-history table {table_name!r} declares no "
                "reader, so its recorded purges cannot be reconciled"
            )
        try:
            rows = tuple(source.read())
        except PurgeAuthorityError:
            raise
        except Exception as exc:
            raise PurgeAuthorityError(
                f"the purge-history table {table_name!r} cannot be read: {exc}"
            ) from exc
        for record in rows:
            validated = _validate_purge_history_record(
                record,
                table_name=table_name,
            )
            key = (table_name, validated.organization_id)
            current = records.get(key)
            if current is None or validated.completed_at >= current.completed_at:
                records[key] = validated
    return tuple(
        records[key]
        for key in sorted(records, key=lambda item: (item[0], str(item[1])))
    )


def prepare_purge_history_restore() -> None:
    """Run every owner's pre-migration reconciliation after ``pg_restore``.

    A purge-history table is excluded from every dump, so a restore preserves
    the live table while it replaces the migration recorder with the archive's
    older rows.  The owner's hook reconciles that preserved table with the
    restored migration state before the forward migration would try to create
    it again.  A hook that raises fails the restore closed.
    """
    for table_name in sorted(_PURGE_HISTORY_SOURCES):
        source = _PURGE_HISTORY_SOURCES[table_name]
        prepare_restore = source.prepare_restore
        if prepare_restore is None:
            continue
        try:
            prepare_restore()
        except PurgeAuthorityError:
            raise
        except Exception as exc:
            raise PurgeAuthorityError(
                f"the preserved purge-history table {table_name!r} could not be "
                f"reconciled with the restored schema: {exc}"
            ) from exc


def reapply_purge_history(records: Sequence[PurgeHistoryRecord]) -> None:
    """Re-apply every recorded purge through its registered source.

    The caller reads the target's history before ``pg_restore`` and passes the
    same records here afterwards, inside the same guarded operation.  Each
    record goes back to its own table's re-applier, so the deletion and its
    tombstone stay owned by the module that recorded them.  A record whose
    table is no longer registered, or whose re-applier raises, fails the
    restore closed.
    """
    grouped: dict[str, dict[uuid.UUID, PurgeHistoryRecord]] = {}
    for record in records:
        validated = _validate_purge_history_record(
            record,
            table_name=getattr(record, "table_name", ""),
        )
        table_records = grouped.setdefault(validated.table_name, {})
        current = table_records.get(validated.organization_id)
        if current is None or validated.completed_at >= current.completed_at:
            table_records[validated.organization_id] = validated
    for table_name in sorted(grouped):
        source = _PURGE_HISTORY_SOURCES.get(table_name)
        if source is None:
            raise PurgeAuthorityError(
                f"the purge-history table {table_name!r} is no longer "
                "registered, so its recorded purges cannot be re-applied"
            )
        ordered = tuple(
            grouped[table_name][organization_id]
            for organization_id in sorted(grouped[table_name], key=str)
        )
        try:
            source.reapply(ordered)
        except PurgeAuthorityError:
            raise
        except Exception as exc:
            raise PurgeAuthorityError(
                "the recorded purges for the purge-history table "
                f"{table_name!r} could not be re-applied: {exc}"
            ) from exc


def _validate_purge_history_record(
    record: PurgeHistoryRecord,
    *,
    table_name: str,
) -> PurgeHistoryRecord:
    """Return *record* unchanged or refuse a malformed history row."""
    if not isinstance(record, PurgeHistoryRecord):
        raise PurgeAuthorityError(
            f"the purge-history table {table_name!r} returned a record that is "
            "not a PurgeHistoryRecord"
        )
    if record.table_name != table_name:
        raise PurgeAuthorityError(
            f"the purge-history table {table_name!r} returned a record bound to "
            f"{record.table_name!r}"
        )
    if not isinstance(record.organization_id, uuid.UUID):
        raise PurgeAuthorityError(
            f"the purge-history table {table_name!r} returned a record with no "
            "organization UUID"
        )
    if not isinstance(record.purge_id, uuid.UUID):
        raise PurgeAuthorityError(
            f"the purge-history table {table_name!r} returned a record with no "
            "purge UUID"
        )
    completed_at = record.completed_at
    if (
        not isinstance(completed_at, datetime)
        or completed_at.tzinfo is None
        or completed_at.utcoffset() is None
    ):
        raise PurgeAuthorityError(
            f"the purge-history table {table_name!r} returned a record whose "
            "completion time is not timezone-aware"
        )
    return record


__all__ = [
    "PURGE_AUTHORITY_SCHEMA_VERSION",
    "FilesystemPurgeAuthority",
    "PurgeAuthorityError",
    "PurgeAuthorityPort",
    "PurgeEffects",
    "PurgeHistoryRecord",
    "PurgeHistorySource",
    "PurgeIntent",
    "PurgeIntentState",
    "PurgeTerminal",
    "get_purge_authority",
    "get_purge_authority_directory",
    "prepare_purge_history_restore",
    "read_purge_history",
    "reapply_purge_history",
    "register_purge_history_table",
    "registered_purge_history_tables",
]
