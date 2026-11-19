"""Public database purge-history surface for the QuickScale runtime facade.

The database purge-history table is the sole authority for a completed
organization purge.  The DR engine excludes every registered table from dumps,
a capture records the source database's rows in the artifact metadata, and a
restore re-applies the union before the recovered database is served.  A module
that owns a history table registers it through
:func:`register_purge_history_table`, so core never names the module's table.

The file journal that earlier releases wrote is retired.  The generated
settings refuse its environment variable at startup, fresh projects carry no
journal setting, and an existing journal is imported once with
``quickscale_orgs_import_journal_history``.  A read-only legacy reader remains
in core's private journal module for that import; no restore path reads it.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from quickscale_core.purge_authority import (
    PurgeAuthorityError as PurgeAuthorityError,
    PurgeHistoryRecord as PurgeHistoryRecord,
    PurgeHistorySource as PurgeHistorySource,
    RecordedPurgeSource as RecordedPurgeSource,
    RestoreAttempt as RestoreAttempt,
    begin_restore_attempt as begin_restore_attempt,
    complete_restore_attempt as complete_restore_attempt,
    finish_restore_attempt as finish_restore_attempt,
    prepare_purge_history_restore as prepare_purge_history_restore,
    register_dump_excluded_table as register_dump_excluded_table,
    register_recorded_purge_table as register_recorded_purge_table,
    registered_dump_excluded_tables as registered_dump_excluded_tables,
    registered_recorded_purge_sources as registered_recorded_purge_sources,
    registered_recorded_purge_tables as registered_recorded_purge_tables,
    read_purge_history as read_purge_history,
    reapply_purge_history as reapply_purge_history,
    register_purge_history_table as register_purge_history_table,
    registered_purge_history_tables as registered_purge_history_tables,
)


@dataclass(frozen=True)
class LegacyPurgeJournalState:
    """One legacy file-journal attempt exposed for the database import.

    ``terminal_completed_at`` is ``None`` while the intent is pending or
    provisional.  ``effects_completed_at`` is the journal's deferred-file-effects
    completion when the attempt recorded one.  The import maps the latest
    terminal per organization into ``OrganizationPurgeHistory``; no production
    path treats this reader as purge authority.
    """

    intent_id: uuid.UUID
    organization_id: uuid.UUID
    recorded_at: datetime
    terminal_completed_at: datetime | None
    effects_completed_at: datetime | None
    legacy: bool


def read_legacy_purge_journal(
    base_dir: str | Path,
    journal_directory: str | Path,
) -> tuple[LegacyPurgeJournalState, ...]:
    """Read every attempt in a legacy file journal, read-only.

    The journal is retired, so this is the only sanctioned production reader:
    ``quickscale_orgs_import_journal_history`` calls it once before the old
    variables are deleted.  A missing, malformed or unreadable journal raises
    :class:`PurgeAuthorityError`; the reader never creates or writes a store.
    """
    from quickscale_core._purge_authority_journal import get_purge_authority

    authority = get_purge_authority(
        Path(base_dir),
        journal_directory=Path(journal_directory),
    )
    states = (
        *authority.read_pending(),
        *authority.read_terminal(),
        *authority.read_legacy_terminal(),
        *authority.read_legacy_provisional(),
    )
    return tuple(
        sorted(
            (
                LegacyPurgeJournalState(
                    intent_id=state.intent.intent_id,
                    organization_id=state.intent.organization_id,
                    recorded_at=state.intent.recorded_at,
                    terminal_completed_at=(
                        state.terminal.completed_at
                        if state.terminal is not None
                        else None
                    ),
                    effects_completed_at=(
                        state.effects.completed_at
                        if state.effects is not None
                        else None
                    ),
                    legacy=state.legacy,
                )
                for state in states
            ),
            key=lambda item: (item.recorded_at, str(item.intent_id)),
        )
    )


__all__ = [
    "LegacyPurgeJournalState",
    "PurgeAuthorityError",
    "PurgeHistoryRecord",
    "PurgeHistorySource",
    "RecordedPurgeSource",
    "RestoreAttempt",
    "begin_restore_attempt",
    "complete_restore_attempt",
    "finish_restore_attempt",
    "prepare_purge_history_restore",
    "register_dump_excluded_table",
    "register_recorded_purge_table",
    "registered_dump_excluded_tables",
    "registered_recorded_purge_sources",
    "registered_recorded_purge_tables",
    "read_legacy_purge_journal",
    "read_purge_history",
    "reapply_purge_history",
    "register_purge_history_table",
    "registered_purge_history_tables",
]
