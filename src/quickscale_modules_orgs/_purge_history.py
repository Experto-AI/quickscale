"""Read and re-apply the organization database purge history.

A completed purge writes one row per organization to the database purge
history.  The DR engine registers this module's reader and re-applier with the
core purge-history registry, so an in-place restore reads the target's recorded
purges before ``pg_restore`` and re-applies them afterwards inside the same
lifecycle lease.

The re-applier enforces a purge that already completed: it deletes the
restored organization with the same ownership plan the purge command uses, and
restores the history row (and the tombstone) if an archive overwrote them.  It
skips provider reconciliation and its guards because the original purge already
performed that work and the restored rows are pre-purge snapshots; repeating a
provider call or refusing on stale restored state would break the recovery.

The marker writer records a restore-level replay-pending row (under the
reserved nil organization UUID) and flags every known history row immediately
before ``pg_restore``; the restore-level row exists even when no purge row is
known, because a cross-database source can record its first purge only after
the restore.  The clearer removes both only after every recorded purge is
re-applied.  A restore that stops in between leaves the flag set, which the
orgs system check reports as a deploy-blocking error.

The importer reads the append-only file journal without appending to, rewriting,
or pruning it, and records each terminal purge in the same history table.  A
pending intent with no later terminal attempt means the journal cannot prove a
complete history, so the whole import refuses before any row is written.
"""

from __future__ import annotations

import os
import stat
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.db import IntegrityError, connection, connections, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.utils import timezone

from quickscale_core.runtime import (
    BackupError,
    LegacyPurgeJournalState,
    PurgeAuthorityError,
    PurgeHistoryRecord,
    lifecycle_lease,
    read_legacy_purge_journal,
)

from quickscale_modules_orgs.models import (
    Organization,
    OrganizationPurgeHistory,
    OrganizationTombstone,
)
from quickscale_modules_orgs._removal_types import RemovalBoundary
from quickscale_modules_orgs.removal import RemovalCoordinator


#: Every migration that creates or alters the purge-history table.  A
#: preserved table is reconciled against the archive's migration recorder by
#: these labels, so a migration added for the table must be added here.  A
#: migration that adds a column the restore reader does not already require is
#: recorded only when the preserved table really has that column; otherwise the
#: forward migration must add it.
_PURGE_HISTORY_MIGRATIONS: tuple[tuple[str, str], ...] = (
    ("quickscale_orgs", "0002_organizationpurgehistory"),
    ("quickscale_orgs", "0003_organizationpurgehistory_effects_completed_at"),
    ("quickscale_orgs", "0004_organizationpurgehistory_replay_pending"),
)

#: The reserved organization UUID of the restore-level replay-pending row.
#:
#: The row is not a purge: the nil organization UUID and the fixed purge ID
#: below can never belong to a real organization or a recorded purge.  The
#: reader filters it, so a marker written when no purge history is known is
#: still durable, still detectable, and never re-applied.
REPLAY_PENDING_ORGANIZATION_ID = uuid.UUID(int=0)
REPLAY_PENDING_PURGE_ID = uuid.UUID(int=1)


def prepare_organization_purge_history_restore() -> None:
    """Reconcile the preserved history table with the restored migration state.

    The table is excluded from every dump, so ``pg_restore`` preserves the live
    table while it restores the archive's older ``django_migrations`` rows.  An
    archive captured before the table's migration would make the forward
    migration try to create the existing table.  When the table is present, the
    migrations that own it are recorded as applied before that migration runs;
    the preserved rows stay untouched and the ordinary schema advancement only
    applies what the archive lacks.
    """
    table_name = OrganizationPurgeHistory._meta.db_table
    alias = OrganizationPurgeHistory.objects.db
    try:
        present_tables = connections[alias].introspection.table_names()
    except Exception as exc:
        raise PurgeAuthorityError(
            f"Could not inspect the restored database for {table_name}: {exc}"
        ) from exc
    if table_name not in present_tables:
        return
    try:
        with connections[alias].cursor() as cursor:
            columns = {
                column.name
                for column in connections[alias].introspection.get_table_description(
                    cursor,
                    table_name,
                )
            }
    except Exception as exc:
        raise PurgeAuthorityError(
            "Could not inspect the preserved organization purge history "
            f"table {table_name}'s columns: {exc}"
        ) from exc
    migrations_to_record = [
        (app_label, migration_name)
        for app_label, migration_name in _PURGE_HISTORY_MIGRATIONS
        if migration_name != "0004_organizationpurgehistory_replay_pending"
        or "replay_pending" in columns
    ]
    try:
        for app_label, migration_name in migrations_to_record:
            MigrationRecorder.Migration.objects.using(alias).get_or_create(
                app=app_label,
                name=migration_name,
            )
    except Exception as exc:
        raise PurgeAuthorityError(
            "Could not reconcile the preserved organization purge history "
            f"table {table_name} with the restored migration state: {exc}"
        ) from exc


def read_organization_purge_history() -> tuple[PurgeHistoryRecord, ...]:
    """Return every completed purge the database records, or refuse.

    A missing or unreadable table raises :class:`PurgeAuthorityError`, so a
    restore refuses before any destructive step instead of reading a partial
    history as a complete one.
    """
    table_name = OrganizationPurgeHistory._meta.db_table
    try:
        rows = tuple(
            row
            for row in OrganizationPurgeHistory.objects.values_list(
                "organization_id",
                "purge_id",
                "completed_at",
                "effects_completed_at",
            )
            if row[0] != REPLAY_PENDING_ORGANIZATION_ID
        )
    except Exception as exc:
        raise PurgeAuthorityError(
            f"Could not read the organization database purge history: {exc}"
        ) from exc
    return tuple(
        PurgeHistoryRecord(
            table_name=table_name,
            organization_id=organization_id,
            purge_id=purge_id,
            completed_at=completed_at,
            effects_completed_at=effects_completed_at,
        )
        for organization_id, purge_id, completed_at, effects_completed_at in rows
    )


def mark_organization_purge_replay_pending(
    records: Sequence[PurgeHistoryRecord],
) -> None:
    """Record the durable restore-level marker and the known history rows.

    The reserved marker row is written even when *records* is empty: a
    cross-database restore can discover a purge on the source only after
    ``pg_restore``, and a process that stops before that purge is written must
    still leave a detectable pending state.  The known rows also carry the
    flag so the check can name their organizations.
    """
    try:
        with transaction.atomic():
            OrganizationPurgeHistory.objects.update_or_create(
                organization_id=REPLAY_PENDING_ORGANIZATION_ID,
                defaults={
                    "purge_id": REPLAY_PENDING_PURGE_ID,
                    "completed_at": timezone.now(),
                    "effects_completed_at": None,
                    "replay_pending": True,
                },
            )
            for record in records:
                OrganizationPurgeHistory.objects.update_or_create(
                    organization_id=record.organization_id,
                    defaults={
                        "purge_id": record.purge_id,
                        "completed_at": record.completed_at,
                        "effects_completed_at": record.effects_completed_at,
                        "replay_pending": True,
                    },
                )
    except IntegrityError as exc:
        raise PurgeAuthorityError(
            "The replay-pending marker could not be written because the known "
            f"purge history conflicts with the target's recorded history: {exc}"
        ) from exc
    except Exception as exc:
        raise PurgeAuthorityError(
            f"The replay-pending marker could not be written: {exc}"
        ) from exc


def clear_organization_purge_replay_pending() -> None:
    """Clear the restore-level marker and every row's pending flag.

    Clearing every row is safe because the restore holds the lifecycle lease,
    so no purge can be writing history concurrently; a record the source
    re-read added after the marker was written is covered by the same clear.
    """
    try:
        with transaction.atomic():
            OrganizationPurgeHistory.objects.filter(
                organization_id=REPLAY_PENDING_ORGANIZATION_ID
            ).delete()
            OrganizationPurgeHistory.objects.update(replay_pending=False)
    except Exception as exc:
        raise PurgeAuthorityError(
            f"The replay-pending marker could not be cleared: {exc}"
        ) from exc


@dataclass(frozen=True)
class PurgeHistoryImportEntry:
    """One terminal purge the file journal records for one organization."""

    organization_id: uuid.UUID
    purge_id: uuid.UUID
    completed_at: datetime
    effects_completed_at: datetime | None


@dataclass(frozen=True)
class PurgeHistoryImportSummary:
    """The outcome of one file-journal import."""

    terminal_records: int
    organization_count: int
    created: int
    updated: int
    unchanged: int
    dry_run: bool


def import_organization_purge_history(
    *,
    directory: str | Path | None = None,
    dry_run: bool = False,
) -> PurgeHistoryImportSummary:
    """Import every terminal purge a legacy file journal records.

    *directory* names the legacy journal explicitly.  The retired project
    setting and environment variable are never read, so an operator unsets them
    first, keeps the journal path and volume, and runs this command with
    ``--directory``.  The journal is read exactly as the purge command wrote it
    and is never appended to, rewritten, or pruned.  A pending intent with no
    later terminal outcome makes the journal incomplete, so the whole import
    refuses before any database row is written.  A repeated run updates only a
    history row whose recorded purge identity or effects completion changed and
    leaves every other row untouched.

    One history row is written per organization: a retried purge appends a new
    intent and may carry several terminal records for that organization, and the
    latest terminal is the completed purge the database records.
    """
    journal_directory = _configured_journal_directory(directory)
    with _journal_import_lease():
        states = read_legacy_purge_journal(
            _configured_base_dir(),
            journal_directory,
        )
        pending_states = tuple(
            state for state in states if state.terminal_completed_at is None
        )
        terminal_states = tuple(
            state for state in states if state.terminal_completed_at is not None
        )
        latest_terminal = _latest_terminal_states(terminal_states)
        unreconciled = _unreconciled_pending_organization_ids(
            pending_states,
            latest_terminal,
        )
        if unreconciled:
            raise PurgeAuthorityError(
                "The file purge journal has pending intent(s) with no later terminal "
                "outcome for organization(s): "
                + ", ".join(str(item) for item in unreconciled)
                + ". Import refused; no purge-history rows were written."
            )
        entries = tuple(
            PurgeHistoryImportEntry(
                organization_id=organization_id,
                purge_id=latest_terminal[organization_id].intent_id,
                completed_at=_require_terminal(latest_terminal[organization_id]),
                effects_completed_at=latest_terminal[
                    organization_id
                ].effects_completed_at,
            )
            for organization_id in sorted(latest_terminal, key=str)
        )
        return _write_purge_history_entries(
            entries,
            terminal_records=len(terminal_states),
            dry_run=dry_run,
        )


def _configured_journal_directory(declared: str | Path | None) -> Path:
    """Return the journal directory the operator declares, refusing a miss.

    The retired environment variable and its project setting are no longer
    read.  An explicit ``--directory`` value is required: the operator removes
    the retired names from the environment, keeps the journal path, and names
    the legacy journal once.
    """
    if declared is None:
        raise PurgeAuthorityError(
            "The purge-history import needs --directory <journal path>: the "
            "retired QS_PURGE_AUTHORITY_DIRECTORY setting is no longer read."
        )
    text = str(declared).strip()
    if not text:
        raise PurgeAuthorityError(
            "The purge-history import needs a non-empty --directory value."
        )
    directory = Path(text).expanduser()
    if not directory.is_absolute():
        raise PurgeAuthorityError(
            f"The file purge journal directory must be absolute, got {str(directory)!r}."
        )
    try:
        directory_stat = os.stat(directory, follow_symlinks=False)
    except FileNotFoundError:
        raise PurgeAuthorityError(
            f"The durable purge-authority store is missing at {directory}; "
            "there is no file journal to import."
        ) from None
    except OSError as exc:
        raise PurgeAuthorityError(
            f"The durable purge-authority store at {directory} is unavailable: {exc}"
        ) from exc
    if stat.S_ISLNK(directory_stat.st_mode) or not stat.S_ISDIR(directory_stat.st_mode):
        raise PurgeAuthorityError(
            f"The durable purge-authority path {directory} is not a directory"
        )
    return directory


def _configured_base_dir() -> Path:
    """Return the project's ``BASE_DIR``, refusing an unavailable project root."""
    try:
        base_dir = settings.BASE_DIR
    except AttributeError as exc:
        raise PurgeAuthorityError(
            "The project declares no BASE_DIR, so the file purge journal cannot "
            "be located."
        ) from exc
    if base_dir is None or not str(base_dir).strip():
        raise PurgeAuthorityError(
            "The project declares no BASE_DIR, so the file purge journal cannot "
            "be located."
        )
    return Path(base_dir)


@contextmanager
def _journal_import_lease() -> Iterator[None]:
    """Hold the purge/restore/media-sync lease across the whole import.

    The journal's readers take no lock, and a purge appends its intent while
    holding the shared lifecycle lease.  Taking the same lease means a concurrent
    purge cannot append a pending intent between the pending and terminal reads,
    and a restore or media sync cannot read the database history this import is
    changing.
    """
    try:
        lease = lifecycle_lease(
            _configured_base_dir(),
            connection.settings_dict,
        )
        lease.__enter__()
    except (BackupError, OSError) as exc:
        raise PurgeAuthorityError(
            "The purge-history import was refused because another lifecycle "
            f"operation is running: {exc}"
        ) from exc
    try:
        yield
    except BaseException as body_error:
        try:
            lease.__exit__(
                type(body_error),
                body_error,
                body_error.__traceback__,
            )
        except (BackupError, OSError) as release_error:
            body_error.add_note(
                f"The lifecycle lease could not be released: {release_error}"
            )
        raise
    try:
        lease.__exit__(None, None, None)
    except (BackupError, OSError) as exc:
        raise PurgeAuthorityError(
            "The purge-history import completed, but its lifecycle lease could "
            f"not be released: {exc}"
        ) from exc


def _latest_terminal_states(
    terminal_states: Sequence[LegacyPurgeJournalState],
) -> dict[uuid.UUID, LegacyPurgeJournalState]:
    """Return the latest terminal state per organization.

    A retried purge appends a new intent, so one organization may carry several
    terminal records.  The latest attempt wins by its intent's recording time: a
    tombstone heal records a later intent but backdates its terminal to the
    original purge completion, so ordering by completion time would select the
    earlier normal terminal and undo the heal.

    Repeated heals share the same backdated intent and terminal times.  Each
    successful heal records its actual execution time as the deferred-effects
    completion before it marks the terminal, so that time orders repeated heals.
    """
    latest: dict[uuid.UUID, LegacyPurgeJournalState] = {}
    for state in terminal_states:
        organization_id = state.organization_id
        current = latest.get(organization_id)
        if current is None or _attempt_sort_key(state) > _attempt_sort_key(current):
            latest[organization_id] = state
    return latest


def _attempt_sort_key(
    state: LegacyPurgeJournalState,
) -> tuple[datetime, datetime, str]:
    """Return the deterministic order of one journal attempt."""
    effects_completed_at = (
        state.effects_completed_at
        if state.effects_completed_at is not None
        else state.recorded_at
    )
    return (
        state.recorded_at,
        effects_completed_at,
        str(state.intent_id),
    )


def _require_terminal(state: LegacyPurgeJournalState) -> datetime:
    """Return one state's terminal completion, refusing a pending state."""
    if state.terminal_completed_at is None:
        raise PurgeAuthorityError(
            "The file purge journal returned a terminal state without a terminal "
            "outcome."
        )
    return state.terminal_completed_at


def _unreconciled_pending_organization_ids(
    pending_states: Sequence[LegacyPurgeJournalState],
    latest_terminal: dict[uuid.UUID, LegacyPurgeJournalState],
) -> tuple[uuid.UUID, ...]:
    """Return organizations whose pending intent no later terminal reconciles.

    A retried purge leaves its earlier attempt pending beside a later terminal;
    the retry re-ran the same idempotent effects, so a terminal whose intent was
    recorded after the pending attempt proves it complete.  A heal backdates its
    intent to the original purge time, so an older terminal cannot reconcile a
    later failed heal; an equal or earlier terminal intent remains unreconciled.
    """
    unreconciled: set[uuid.UUID] = set()
    for state in pending_states:
        organization_id = state.organization_id
        terminal_state = latest_terminal.get(organization_id)
        if terminal_state is None:
            unreconciled.add(organization_id)
            continue
        if terminal_state.recorded_at <= state.recorded_at:
            unreconciled.add(organization_id)
    return tuple(sorted(unreconciled, key=str))


def _write_purge_history_entries(
    entries: Sequence[PurgeHistoryImportEntry],
    *,
    terminal_records: int,
    dry_run: bool,
) -> PurgeHistoryImportSummary:
    """Write one history row per entry, or report what a dry run would write."""
    organization_ids = [entry.organization_id for entry in entries]
    purge_ids = [entry.purge_id for entry in entries]
    if len(set(purge_ids)) != len(purge_ids):
        raise PurgeAuthorityError(
            "The file purge journal names one purge ID for more than one "
            "organization; import refused."
        )
    created = 0
    updated = 0
    unchanged = 0
    owners = {entry.purge_id: entry.organization_id for entry in entries}
    try:
        with transaction.atomic():
            existing = {
                row.organization_id: row
                for row in OrganizationPurgeHistory.objects.select_for_update().filter(
                    organization_id__in=organization_ids
                )
            }
            conflicting = tuple(
                sorted(
                    {
                        str(row.purge_id)
                        for row in OrganizationPurgeHistory.objects.filter(
                            purge_id__in=purge_ids
                        )
                        if owners[row.purge_id] != row.organization_id
                    }
                )
            )
            if conflicting:
                raise PurgeAuthorityError(
                    "The file purge journal reuses purge ID(s) already recorded "
                    "for another organization: "
                    + ", ".join(conflicting)
                    + "; import refused."
                )
            for entry in entries:
                current = existing.get(entry.organization_id)
                if current is None:
                    created += 1
                    completed_at = entry.completed_at
                    effects_completed_at = entry.effects_completed_at
                elif current.purge_id == entry.purge_id:
                    # The database already records this purge.  Its completion
                    # time is the purge transaction's, which is earlier than the
                    # journal's post-commit terminal; never advance it.  Newly
                    # supplied or later effects evidence is still an update.
                    completed_at = current.completed_at
                    effects_completed_at = _max_effects_completion(
                        current.effects_completed_at,
                        entry.effects_completed_at,
                    )
                    if effects_completed_at == current.effects_completed_at:
                        unchanged += 1
                    else:
                        updated += 1
                else:
                    # A heal re-points the row to its new intent while keeping
                    # the original purge completion the database already holds.
                    updated += 1
                    completed_at = current.completed_at
                    effects_completed_at = _max_effects_completion(
                        current.effects_completed_at,
                        entry.effects_completed_at,
                    )
                if dry_run:
                    continue
                OrganizationPurgeHistory.objects.update_or_create(
                    organization_id=entry.organization_id,
                    defaults={
                        "purge_id": entry.purge_id,
                        "completed_at": completed_at,
                        "effects_completed_at": effects_completed_at,
                    },
                )
    except IntegrityError as exc:
        raise PurgeAuthorityError(
            "The purge-history import conflicted with a concurrent history write; "
            "no rows were imported. Re-run the command."
        ) from exc
    return PurgeHistoryImportSummary(
        terminal_records=terminal_records,
        organization_count=len(entries),
        created=created,
        updated=updated,
        unchanged=unchanged,
        dry_run=dry_run,
    )


def _max_effects_completion(
    left: datetime | None,
    right: datetime | None,
) -> datetime | None:
    """Return the later non-null effects completion."""
    if left is None:
        return right
    if right is None:
        return left
    return max(left, right)


def reapply_organization_purges(records: Sequence[PurgeHistoryRecord]) -> None:
    """Put every recorded purge back in effect in the restored database.

    The caller holds the restore lifecycle lease, so no lease is taken here.
    A restored organization is deleted again with the purge command's
    ownership plan; an organization the archive already omits keeps its history
    row and tombstone.  Any failure propagates so the restore reports an
    incomplete re-application instead of a clean one.
    """
    from quickscale_modules_orgs.management.commands.quickscale_orgs_purge_organization import (
        Command,
    )

    command = Command(stdout=StringIO(), stderr=StringIO())
    command._force = True
    for record in records:
        if not Organization.objects.filter(pk=record.organization_id).exists():
            _restore_history_row(record)
            continue
        coordinator = RemovalCoordinator(RemovalBoundary.PURGE)
        command._execute_purge_transaction(
            record.organization_id,
            confirm=str(record.organization_id),
            replay_history=record,
        )
        command._delete_organization_media(
            record.organization_id,
            coordinator=coordinator,
        )
        command._record_purge_effects_completion(
            record.organization_id,
            completed_at=timezone.now(),
        )
        command._invalidate_organization_caches(
            record.organization_id,
            coordinator=coordinator,
        )


def _restore_history_row(record: PurgeHistoryRecord) -> None:
    """Keep one recorded purge's history and tombstone after a restore.

    An archive that contains the history table would replace its rows with the
    capture-time ones, so the pre-restore row is written back.  The tombstone
    is created only when it is absent; an existing one keeps its original
    completion time.
    """
    OrganizationPurgeHistory.objects.update_or_create(
        organization_id=record.organization_id,
        defaults={
            "purge_id": record.purge_id,
            "completed_at": record.completed_at,
            "effects_completed_at": record.effects_completed_at,
        },
    )
    OrganizationTombstone.objects.get_or_create(
        organization_id=record.organization_id,
    )
