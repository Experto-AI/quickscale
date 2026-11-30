"""Import the legacy file purge journal into the database purge history.

The import reads the append-only file journal without appending to, rewriting,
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
from pathlib import Path

from django.conf import settings
from django.db import IntegrityError, connection, transaction

from quickscale_core.runtime import (
    LegacyPurgeJournalState,
    PurgeAuthorityError,
    read_legacy_purge_journal,
)

from quickscale_modules_orgs._lifecycle import lifecycle_operation_lease
from quickscale_modules_orgs.models import OrganizationPurgeHistory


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
    """Hold the shared lease across the whole journal import.

    The journal's readers take no lock, and a purge appends its intent while
    holding the shared lifecycle lease.  Taking the same lease means a
    concurrent purge cannot append a pending intent between the pending and
    terminal reads, and a restore or media sync cannot read the database
    history this import is changing.
    """
    with lifecycle_operation_lease(
        _configured_base_dir(),
        connection.settings_dict,
        operation="purge-history import",
    ):
        yield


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
