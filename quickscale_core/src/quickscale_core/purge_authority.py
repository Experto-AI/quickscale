"""Database purge-history registry for the DR restore preflight.

The database purge-history table is the sole authority for a completed
organization purge.  Every dump excludes it, every capture carries its rows in
the artifact metadata, and a cross-database restore reads the source database's
current rows.  A restore therefore cannot rewind past a purge the recorded
history still names, and an unreadable history refuses the recovery instead of
resurrecting a purged organization.

A module that owns a purge-history table registers it with
:func:`register_purge_history_table`; the registration carries the owner's
reader and re-applier, so the DR engine excludes the table from dumps and
re-applies its rows without naming the owning module.  An owner that also
supports a durable replay-pending marker declares its marker and clear hooks,
so a restore that stops after ``pg_restore`` leaves the pending re-application
visible to the owner's deploy-blocking check.  The file journal that earlier
releases wrote is retired: a read-only legacy reader remains for the
:mod:`quickscale_modules_orgs` import command, but no restore path reads it and
no purge path writes it.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from quickscale_core._purge_authority_types import (
    PurgeAuthorityError as PurgeAuthorityError,
)


@dataclass(frozen=True)
class PurgeHistoryRecord:
    """One database purge-history row a restore re-applies.

    ``table_name`` names the registered source it was read from, so a record
    stays bound to its owning module's reader and re-applier without the DR
    engine naming that module.  ``purge_id`` is the purge identity the completed
    purge recorded, ``completed_at`` is the purge completion the recovery point
    is compared with, and ``effects_completed_at`` is when the deferred file
    deletion completed; ``None`` leaves the media proof unproven.
    """

    table_name: str
    organization_id: uuid.UUID
    purge_id: uuid.UUID
    completed_at: datetime
    effects_completed_at: datetime | None = None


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
    before the ordinary migration tries to create it again.  The paired
    ``mark_replay_pending`` hook runs immediately before ``pg_restore`` for
    every restore, including when the table has no known records, so the owner
    can record restore-level state; ``clear_replay_pending`` runs only after the
    re-application succeeds.
    """

    table_name: str
    read: Callable[[], Sequence[PurgeHistoryRecord]]
    reapply: Callable[[Sequence[PurgeHistoryRecord]], None]
    prepare_restore: Callable[[], None] | None = None
    mark_replay_pending: Callable[[Sequence[PurgeHistoryRecord]], None] | None = None
    clear_replay_pending: Callable[[], None] | None = None


_PURGE_HISTORY_TABLES: set[str] = set()
_PURGE_HISTORY_SOURCES: dict[str, PurgeHistorySource] = {}


def register_purge_history_table(
    table_name: str,
    *,
    read: Callable[[], Sequence[PurgeHistoryRecord]] | None = None,
    reapply: Callable[[Sequence[PurgeHistoryRecord]], None] | None = None,
    prepare_restore: Callable[[], None] | None = None,
    mark_replay_pending: (Callable[[Sequence[PurgeHistoryRecord]], None] | None) = None,
    clear_replay_pending: Callable[[], None] | None = None,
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

    An owner that can also record a durable replay-pending marker passes
    ``mark_replay_pending`` and ``clear_replay_pending``: the marker writer
    receives the table's known history, possibly empty, before ``pg_restore``,
    and the clearer runs after the re-application succeeds.  Every registered
    table's marker hook runs on every restore, so a source that records its
    first purge only after ``pg_restore`` still has a durable pending state.  A
    restore that carries history for a table without both hooks refuses before
    ``pg_restore``, because a crash after the restore could otherwise leave a
    purged organization served with nothing to detect it.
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
    if (mark_replay_pending is None) != (clear_replay_pending is None):
        raise TypeError(
            "a purge-history table declares both its replay-pending marker hooks, "
            "or neither"
        )
    if mark_replay_pending is not None and (read is None or reapply is None):
        raise TypeError(
            "a purge-history table declares replay-pending marker hooks only "
            "with its read and reapply hooks"
        )
    if mark_replay_pending is not None and not callable(mark_replay_pending):
        raise TypeError("a purge-history replay-pending marker must be callable")
    if clear_replay_pending is not None and not callable(clear_replay_pending):
        raise TypeError("a purge-history replay-pending clearer must be callable")
    _PURGE_HISTORY_TABLES.add(normalized)
    if read is not None and reapply is not None:
        _PURGE_HISTORY_SOURCES[normalized] = PurgeHistorySource(
            table_name=normalized,
            read=read,
            reapply=reapply,
            prepare_restore=prepare_restore,
            mark_replay_pending=mark_replay_pending,
            clear_replay_pending=clear_replay_pending,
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


def merge_purge_history(
    *histories: Sequence[PurgeHistoryRecord],
) -> tuple[PurgeHistoryRecord, ...]:
    """Return the union of history reads as one record per table and organization.

    The later purge completion wins.  The effects completion is the later
    non-null value seen for that organization, because a retried media deletion
    proves the captured set safe at its own time.  A caller that has no effects
    evidence keeps the other source's evidence instead of erasing it.
    """
    merged: dict[tuple[str, uuid.UUID], PurgeHistoryRecord] = {}
    for history in histories:
        for record in history:
            key = (record.table_name, record.organization_id)
            current = merged.get(key)
            if current is None:
                merged[key] = record
                continue
            chosen = record if record.completed_at >= current.completed_at else current
            effects = _latest_effects(
                current.effects_completed_at,
                record.effects_completed_at,
            )
            if chosen.effects_completed_at != effects:
                chosen = PurgeHistoryRecord(
                    table_name=chosen.table_name,
                    organization_id=chosen.organization_id,
                    purge_id=chosen.purge_id,
                    completed_at=chosen.completed_at,
                    effects_completed_at=effects,
                )
            merged[key] = chosen
    return tuple(
        merged[key] for key in sorted(merged, key=lambda item: (item[0], str(item[1])))
    )


def _latest_effects(
    left: datetime | None,
    right: datetime | None,
) -> datetime | None:
    """Return the later non-null effects completion."""
    if left is None:
        return right
    if right is None:
        return left
    return max(left, right)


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


def _grouped_purge_history(
    records: Sequence[PurgeHistoryRecord],
) -> dict[str, tuple[PurgeHistoryRecord, ...]]:
    """Return validated records grouped by table in stable organization order."""
    grouped: dict[str, dict[uuid.UUID, PurgeHistoryRecord]] = {}
    for record in merge_purge_history(records):
        validated = _validate_purge_history_record(
            record,
            table_name=getattr(record, "table_name", ""),
        )
        table_records = grouped.setdefault(validated.table_name, {})
        current = table_records.get(validated.organization_id)
        if current is None or validated.completed_at >= current.completed_at:
            table_records[validated.organization_id] = validated
    return {
        table_name: tuple(
            table_records[organization_id]
            for organization_id in sorted(table_records, key=str)
        )
        for table_name, table_records in grouped.items()
    }


def _registered_source_for(
    table_name: str,
    *,
    operation: str,
) -> PurgeHistorySource:
    """Return one table's registered source or refuse the operation."""
    source = _PURGE_HISTORY_SOURCES.get(table_name)
    if source is None:
        raise PurgeAuthorityError(
            f"the purge-history table {table_name!r} is no longer "
            f"registered, so its recorded purges cannot be {operation}"
        )
    return source


def reapply_purge_history(records: Sequence[PurgeHistoryRecord]) -> None:
    """Re-apply every recorded purge through its registered source.

    The caller reads the target's history before ``pg_restore`` and passes the
    same records here afterwards, inside the same guarded operation.  Each
    record goes back to its own table's re-applier, so the deletion and its
    tombstone stay owned by the module that recorded them.  A record whose
    table is no longer registered, or whose re-applier raises, fails the
    restore closed.
    """
    for table_name, ordered in sorted(_grouped_purge_history(records).items()):
        source = _registered_source_for(table_name, operation="re-applied")
        try:
            source.reapply(ordered)
        except PurgeAuthorityError:
            raise
        except Exception as exc:
            raise PurgeAuthorityError(
                "the recorded purges for the purge-history table "
                f"{table_name!r} could not be re-applied: {exc}"
            ) from exc


def mark_purge_history_replay_pending(
    records: Sequence[PurgeHistoryRecord],
) -> None:
    """Record the durable replay-pending marker for every registered table.

    Every registered table's marker hook runs, even when the table has no known
    records: a cross-database source can record its first purge only after
    ``pg_restore``, and the restore-level marker must already exist for that
    case.  A table with known records but no marker hook refuses the restore
    before the database is replaced; a table with neither records nor a hook
    has nothing to mark.
    """
    grouped = _grouped_purge_history(records)
    unregistered = sorted(set(grouped) - set(_PURGE_HISTORY_SOURCES))
    if unregistered:
        raise PurgeAuthorityError(
            f"the purge-history table {unregistered[0]!r} is no longer "
            "registered, so its recorded purges cannot be marked replay-pending"
        )
    for table_name in sorted(_PURGE_HISTORY_SOURCES):
        ordered = grouped.get(table_name, ())
        source = _PURGE_HISTORY_SOURCES[table_name]
        marker = source.mark_replay_pending
        if marker is None:
            if ordered:
                raise PurgeAuthorityError(
                    f"the purge-history table {table_name!r} cannot record a "
                    "replay-pending marker, so an interrupted restore would leave "
                    "a purged organization undetectable"
                )
            continue
        try:
            marker(ordered)
        except PurgeAuthorityError:
            raise
        except Exception as exc:
            raise PurgeAuthorityError(
                "the replay-pending marker for the purge-history table "
                f"{table_name!r} could not be recorded: {exc}"
            ) from exc


def clear_purge_history_replay_pending(
    records: Sequence[PurgeHistoryRecord],
) -> None:
    """Clear the durable replay-pending marker after a successful re-apply.

    Every registered table's clearer runs, even when the table has no known
    records, so a restore-level marker written for an empty history is removed.
    A marker that cannot be cleared fails the restore closed: leaving it set is
    safe, because the owner's check keeps refusing and a retry clears it, but
    reporting a clean restore would hide that the durable state is stale.
    """
    grouped = _grouped_purge_history(records)
    unregistered = sorted(set(grouped) - set(_PURGE_HISTORY_SOURCES))
    if unregistered:
        raise PurgeAuthorityError(
            f"the purge-history table {unregistered[0]!r} is no longer "
            "registered, so its replay-pending marker cannot be cleared"
        )
    for table_name in sorted(_PURGE_HISTORY_SOURCES):
        ordered = grouped.get(table_name, ())
        source = _PURGE_HISTORY_SOURCES[table_name]
        clear = source.clear_replay_pending
        if clear is None:
            if ordered:
                raise PurgeAuthorityError(
                    f"the purge-history table {table_name!r} declares no "
                    "replay-pending clearer, so its marker cannot be cleared"
                )
            continue
        try:
            clear()
        except PurgeAuthorityError:
            raise
        except Exception as exc:
            raise PurgeAuthorityError(
                "the replay-pending marker for the purge-history table "
                f"{table_name!r} could not be cleared: {exc}"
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
    effects_completed_at = record.effects_completed_at
    if effects_completed_at is not None and (
        not isinstance(effects_completed_at, datetime)
        or effects_completed_at.tzinfo is None
        or effects_completed_at.utcoffset() is None
    ):
        raise PurgeAuthorityError(
            f"the purge-history table {table_name!r} returned a record whose "
            "effects completion time is not timezone-aware"
        )
    return record


@dataclass(frozen=True)
class RecordedPurgeSource:
    """One module-owned table that records live organization tombstones.

    The source names the table and its two columns so a routed media sync can
    read a destination database's tombstones without core naming the owning
    module or importing its ORM model.  The owner registers it from
    ``AppConfig.ready`` beside its purge-history table.
    """

    table_name: str
    organization_column: str
    purged_at_column: str


_RECORDED_PURGE_SOURCES: dict[str, RecordedPurgeSource] = {}


def register_recorded_purge_table(
    table_name: str,
    *,
    organization_column: str = "organization_id",
    purged_at_column: str = "purged_at",
) -> None:
    """Declare one live-tombstone table a routed media sync must corroborate.

    Registration is idempotent.  The table and column names must be plain SQL
    identifiers, so a source cannot inject SQL through model metadata.
    """
    normalized = _validated_sql_identifier(table_name, label="purge-recorded table")
    organization = _validated_sql_identifier(
        organization_column,
        label="purge-recorded organization column",
    )
    purged_at = _validated_sql_identifier(
        purged_at_column,
        label="purge-recorded timestamp column",
    )
    _RECORDED_PURGE_SOURCES[normalized] = RecordedPurgeSource(
        table_name=normalized,
        organization_column=organization,
        purged_at_column=purged_at,
    )


def registered_recorded_purge_tables() -> tuple[str, ...]:
    """Return every declared live-tombstone table in stable order."""
    return tuple(sorted(_RECORDED_PURGE_SOURCES))


def registered_recorded_purge_sources() -> tuple[RecordedPurgeSource, ...]:
    """Return every declared live-tombstone source in stable order."""
    return tuple(
        _RECORDED_PURGE_SOURCES[name] for name in sorted(_RECORDED_PURGE_SOURCES)
    )


def _validated_sql_identifier(value: str, *, label: str) -> str:
    """Return a plain SQL identifier or refuse a malformed registration."""
    if not isinstance(value, str):
        raise TypeError(f"{label} must be a string")
    normalized = value.strip()
    if (
        not normalized
        or not normalized.replace("_", "").isalnum()
        or normalized[0].isdigit()
    ):
        raise ValueError(f"{label} must be a plain SQL identifier, got {value!r}")
    return normalized


__all__ = [
    "PurgeAuthorityError",
    "PurgeHistoryRecord",
    "PurgeHistorySource",
    "RecordedPurgeSource",
    "clear_purge_history_replay_pending",
    "mark_purge_history_replay_pending",
    "merge_purge_history",
    "register_recorded_purge_table",
    "registered_recorded_purge_sources",
    "registered_recorded_purge_tables",
    "prepare_purge_history_restore",
    "read_purge_history",
    "reapply_purge_history",
    "register_purge_history_table",
    "registered_purge_history_tables",
]
