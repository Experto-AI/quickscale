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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from quickscale_core._purge_authority_types import (
    PurgeAuthorityError as PurgeAuthorityError,
)

from quickscale_core._recorded_purge_registry import (
    RecordedPurgeSource as RecordedPurgeSource,
    register_recorded_purge_table as register_recorded_purge_table,
    registered_recorded_purge_sources as registered_recorded_purge_sources,
    registered_recorded_purge_tables as registered_recorded_purge_tables,
)

from quickscale_core._purge_authority_registration import (
    _validated_purge_history_registration as _validated_purge_history_registration,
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
class RestoreAttempt:
    """One destructive restore attempt and the evidence a host records for it.

    The DR engine builds one attempt immediately before ``pg_restore`` and
    hands it to every registered purge-history owner that declares the optional
    attempt hooks.  ``attempt_id`` is unique per attempt, ``started_at`` is
    timezone-aware, ``source`` names the restore source, and
    ``target_database`` names the database the operation targets.
    ``archive_tables`` is the archive's set of schema-qualified table
    definitions when the host could read its table of contents, or ``None``
    when it could not; an owner that records a commit probe uses it to prove
    the exact relation holding the probe is one the archive replaces.
    ``history`` is the exact union the marker writer is about to record, so the
    owner can compare the durable rows an operator later inspects with the rows
    this attempt marked.

    The evidence is additive: it feeds an operator's reconciliation action and
    never clears a replay marker by itself.
    """

    attempt_id: uuid.UUID
    started_at: datetime
    source: str
    target_database: str
    cross_database: bool = False
    forward: bool = False
    archive_tables: frozenset[str] | None = None
    history: tuple[PurgeHistoryRecord, ...] = ()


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
    can record restore-level state.  The marker hook returns a generation token
    (the owner's marker identity), and ``clear_replay_pending`` receives that
    token plus the completing attempt id, so the owner can clear only the
    generation the restore wrote even after a lease loss.  The optional
    ``begin_restore_attempt`` hook
    receives the attempt immediately before that marker write, so an owner can
    record additive per-attempt evidence and a target-database commit probe;
    ``finish_restore_attempt`` receives the same attempt with a redacted
    failure detail when a later step raises.  Neither hook may clear the
    marker.  A begin failure is fail-closed when the owner's evidence table
    exists, because an unrecorded committed attempt could never be reconciled;
    a finish failure is reported as a warning on the original error.
    """

    table_name: str
    read: Callable[[], Sequence[PurgeHistoryRecord]]
    reapply: Callable[[Sequence[PurgeHistoryRecord]], None]
    prepare_restore: Callable[[], None] | None = None
    mark_replay_pending: (
        Callable[[Sequence[PurgeHistoryRecord]], object | None] | None
    ) = None
    clear_replay_pending: Callable[[object | None, uuid.UUID | None], None] | None = (
        None
    )
    begin_restore_attempt: Callable[[RestoreAttempt], None] | None = None
    finish_restore_attempt: Callable[[RestoreAttempt, str], None] | None = None
    complete_restore_attempt: Callable[[RestoreAttempt], None] | None = None
    clear_on_lease: Callable[[Any, object | None, uuid.UUID], None] | None = None
    mark_on_lease: Callable[[Any, RestoreAttempt], object] | None = None


_PURGE_HISTORY_TABLES: set[str] = set()
_PURGE_HISTORY_SOURCES: dict[str, PurgeHistorySource] = {}
_DUMP_EXCLUDED_TABLES: set[str] = set()


def register_purge_history_table(
    table_name: str,
    *,
    read: Callable[[], Sequence[PurgeHistoryRecord]] | None = None,
    reapply: Callable[[Sequence[PurgeHistoryRecord]], None] | None = None,
    prepare_restore: Callable[[], None] | None = None,
    mark_replay_pending: (
        Callable[[Sequence[PurgeHistoryRecord]], object | None] | None
    ) = None,
    clear_replay_pending: (
        Callable[[object | None, uuid.UUID | None], None] | None
    ) = None,
    begin_restore_attempt: Callable[[RestoreAttempt], None] | None = None,
    finish_restore_attempt: Callable[[RestoreAttempt, str], None] | None = None,
    complete_restore_attempt: Callable[[RestoreAttempt], None] | None = None,
    clear_on_lease: Callable[[Any, object | None, uuid.UUID], None] | None = None,
    mark_on_lease: Callable[[Any, RestoreAttempt], object] | None = None,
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

    An owner that records per-attempt reconciliation evidence passes both
    ``begin_restore_attempt`` and ``finish_restore_attempt``.  The evidence
    never clears the marker; when the owner's evidence table exists, a host
    refuses the restore if the attempt cannot be recorded, because an
    unrecorded committed attempt could never be reconciled.  A target that
    predates the owner's table returns without evidence and keeps the marker
    write and the successful-restore clear.  A ``finish_restore_attempt``
    failure is reported as a warning on the original restore error: it never
    clears the marker and never masks that error. PostgreSQL restores require
    ``mark_on_lease`` and ``clear_on_lease`` with the existing marker hooks.
    They write the marker and attempt evidence using the supplied transaction cursor.
    The host owns the transaction; the hook never commits or reconnects.
    """
    normalized = _validated_purge_history_registration(
        table_name,
        read=read,
        reapply=reapply,
        prepare_restore=prepare_restore,
        mark_replay_pending=mark_replay_pending,
        clear_replay_pending=clear_replay_pending,
        begin_restore_attempt=begin_restore_attempt,
        finish_restore_attempt=finish_restore_attempt,
        complete_restore_attempt=complete_restore_attempt,
        mark_on_lease=mark_on_lease,
        clear_on_lease=clear_on_lease,
    )
    _PURGE_HISTORY_TABLES.add(normalized)
    if read is not None and reapply is not None:
        _PURGE_HISTORY_SOURCES[normalized] = PurgeHistorySource(
            table_name=normalized,
            read=read,
            reapply=reapply,
            prepare_restore=prepare_restore,
            mark_replay_pending=mark_replay_pending,
            clear_replay_pending=clear_replay_pending,
            begin_restore_attempt=begin_restore_attempt,
            finish_restore_attempt=finish_restore_attempt,
            complete_restore_attempt=complete_restore_attempt,
            clear_on_lease=clear_on_lease,
            mark_on_lease=mark_on_lease,
        )


def registered_purge_history_tables() -> tuple[str, ...]:
    """Return every declared purge-history table in stable order."""
    return tuple(sorted(_PURGE_HISTORY_TABLES))


def register_dump_excluded_table(table_name: str) -> None:
    """Declare one control-plane table every DR dump must exclude.

    A module that keeps control-plane evidence outside its purge-history table
    registers the table here.  The table joins the dump exclusion without
    joining the purge-history source set, so it needs no purge read or reapply
    hooks and a restore never mistakes it for purge authority.  Registration is
    idempotent, and a malformed name fails closed rather than producing an
    exclusion that cannot match the table it preserves.
    """
    if not isinstance(table_name, str):
        raise TypeError("a dump-excluded table name must be a string")
    normalized = table_name.strip()
    if not normalized:
        raise ValueError("a dump-excluded table name must not be empty")
    _DUMP_EXCLUDED_TABLES.add(normalized)


def registered_dump_excluded_tables() -> tuple[str, ...]:
    """Return every table the DR dump must exclude in stable order."""
    return tuple(sorted(_DUMP_EXCLUDED_TABLES))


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
                f"the purge-history table {table_name!r} cannot be read; raw "
                "database diagnostics are withheld"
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
                "reconciled with the restored schema; raw database diagnostics "
                "are withheld"
            ) from exc


def begin_restore_attempt(attempt: RestoreAttempt) -> None:
    """Offer one destructive restore attempt to every registered owner.

    The host calls this immediately before the marker write.  An owner that
    records additive per-attempt evidence accepts the attempt and a
    target-database commit probe; an owner without the hook is skipped.  The
    evidence never clears a marker.  A recording failure raises here and the
    host refuses the restore before ``pg_restore`` when the owner's evidence
    table exists, because an unrecorded committed attempt could never be
    reconciled; a pre-0005 owner returns without evidence and keeps the marker
    path.
    """
    for table_name in sorted(_PURGE_HISTORY_SOURCES):
        source = _PURGE_HISTORY_SOURCES[table_name]
        begin = source.begin_restore_attempt
        if begin is None:
            continue
        try:
            begin(attempt)
        except PurgeAuthorityError:
            raise
        except Exception as exc:
            raise PurgeAuthorityError(
                "the restore-attempt evidence for the purge-history table "
                f"{table_name!r} could not be recorded; raw database "
                "diagnostics are withheld"
            ) from exc


def finish_restore_attempt(attempt: RestoreAttempt, detail: str) -> None:
    """Offer one failed restore attempt's detail to every registered owner.

    The host calls this when a step after the attempt began raises, including
    the ``pg_restore`` runner itself.  An owner records the attempt's outcome
    from its own probe and the redacted *detail*; it never clears the marker.
    The hook is skipped when the restore fully succeeds, and a recording
    failure raises for the host's warning path.
    """
    for table_name in sorted(_PURGE_HISTORY_SOURCES):
        source = _PURGE_HISTORY_SOURCES[table_name]
        finish = source.finish_restore_attempt
        if finish is None:
            continue
        try:
            finish(attempt, detail)
        except PurgeAuthorityError:
            raise
        except Exception as exc:
            raise PurgeAuthorityError(
                "the restore-attempt outcome for the purge-history table "
                f"{table_name!r} could not be recorded; raw database "
                "diagnostics are withheld"
            ) from exc


def complete_restore_attempt(attempt: RestoreAttempt) -> None:
    """Record that a restore attempt completed after its replay succeeded.

    The host calls this on the full success path, before the marker clear.  An
    owner that keeps per-attempt evidence marks its row complete, so a later
    overlapping attempt's clear can distinguish a finished attempt from one
    still in flight.  The evidence never clears the marker.
    """
    for table_name in sorted(_PURGE_HISTORY_SOURCES):
        source = _PURGE_HISTORY_SOURCES[table_name]
        complete = source.complete_restore_attempt
        if complete is None:
            continue
        try:
            complete(attempt)
        except PurgeAuthorityError:
            raise
        except Exception as exc:
            raise PurgeAuthorityError(
                "the restore-attempt completion for the purge-history table "
                f"{table_name!r} could not be recorded; raw database "
                "diagnostics are withheld"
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
                f"{table_name!r} could not be re-applied; raw database "
                "diagnostics are withheld"
            ) from exc


def mark_purge_history_replay_pending(
    records: Sequence[PurgeHistoryRecord],
    *,
    lease_cursor: Any = None,
    attempt: RestoreAttempt | None = None,
) -> dict[str, object]:
    """Record the durable replay-pending marker for every registered table.

    Every registered table's marker hook runs, even when the table has no known
    records: a cross-database source can record its first purge only after
    ``pg_restore``, and the restore-level marker must already exist for that
    case.  A table with known records but no marker hook refuses the restore
    before the database is replaced; a table with neither records nor a hook
    has nothing to mark.  The returned per-table generation token is what the
    completing restore later passes to the clearer, so a lease loss cannot let
    it clear a newer marker.
    """
    grouped = _grouped_purge_history(records)
    unregistered = sorted(set(grouped) - set(_PURGE_HISTORY_SOURCES))
    if unregistered:
        raise PurgeAuthorityError(
            f"the purge-history table {unregistered[0]!r} is no longer "
            "registered, so its recorded purges cannot be marked replay-pending"
        )
    tokens: dict[str, object] = {}
    if lease_cursor is not None:
        for source in _PURGE_HISTORY_SOURCES.values():
            if (
                source.mark_replay_pending is not None
                or source.begin_restore_attempt is not None
            ) and (
                source.clear_on_lease is None
                or source.mark_on_lease is None
                or attempt is None
            ):
                raise PurgeAuthorityError(
                    f"the purge-history table {source.table_name!r} cannot finalize "
                    "on the restore lease; update the embedded module first"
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
            if lease_cursor is not None:
                assert source.mark_on_lease is not None and attempt is not None  # noqa: S101 - checked before any write
                token = source.mark_on_lease(lease_cursor, attempt)
            else:
                token = marker(ordered)
        except PurgeAuthorityError:
            raise
        except Exception as exc:
            raise PurgeAuthorityError(
                "the replay-pending marker for the purge-history table "
                f"{table_name!r} could not be recorded; raw database diagnostics "
                "are withheld"
            ) from exc
        if token is not None:
            tokens[table_name] = token
    return tokens


def clear_purge_history_replay_pending(
    records: Sequence[PurgeHistoryRecord],
    tokens: Mapping[str, object],
    attempt_id: uuid.UUID | None = None,
    *,
    lease_cursor: Any = None,
) -> None:
    """Clear the durable replay-pending marker after a successful re-apply.

    Every registered table's clearer runs, even when the table has no known
    records, so a restore-level marker written for an empty history is removed.
    Each clearer receives its table's generation token and the completing
    attempt id, so it clears only the generation this restore wrote.  A marker
    that cannot be cleared fails the restore closed: leaving it set is safe,
    because the owner's check keeps refusing and a retry clears it, but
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
            if lease_cursor is None:
                clear(tokens.get(table_name), attempt_id)
            elif source.clear_on_lease is not None and attempt_id is not None:
                source.clear_on_lease(lease_cursor, tokens.get(table_name), attempt_id)
            else:
                raise PurgeAuthorityError(
                    f"the purge-history table {table_name!r} cannot finalize on the restore lease"
                )
        except PurgeAuthorityError:
            raise
        except Exception as exc:
            raise PurgeAuthorityError(
                "the replay-pending marker for the purge-history table "
                f"{table_name!r} could not be cleared; raw database diagnostics "
                "are withheld"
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


__all__ = [
    "PurgeAuthorityError",
    "PurgeHistoryRecord",
    "PurgeHistorySource",
    "RecordedPurgeSource",
    "RestoreAttempt",
    "begin_restore_attempt",
    "clear_purge_history_replay_pending",
    "complete_restore_attempt",
    "finish_restore_attempt",
    "mark_purge_history_replay_pending",
    "merge_purge_history",
    "register_dump_excluded_table",
    "register_recorded_purge_table",
    "registered_dump_excluded_tables",
    "registered_recorded_purge_sources",
    "registered_recorded_purge_tables",
    "prepare_purge_history_restore",
    "read_purge_history",
    "reapply_purge_history",
    "register_purge_history_table",
    "registered_purge_history_tables",
]
