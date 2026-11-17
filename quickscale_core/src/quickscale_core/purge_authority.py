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
objects present in the archive, the live history survives a restore.

The port names no Django model, module setting, or ``dr_engine`` internal.  A
future object-store adapter implements the same protocol; this slice ships only
the local filesystem adapter.
"""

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

_PURGE_HISTORY_TABLES: set[str] = set()


def register_purge_history_table(table_name: str) -> None:
    """Declare one database purge-history table the DR engine must exclude.

    The module that owns the table calls this from its ``AppConfig.ready``, so
    the DR engine excludes the history without naming another module's table.
    Registration is idempotent, and a malformed name fails closed instead of
    producing a dump exclusion that cannot match the table it preserves.
    """
    if not isinstance(table_name, str):
        raise TypeError("a purge-history table name must be a string")
    normalized = table_name.strip()
    if not normalized:
        raise ValueError("a purge-history table name must not be empty")
    _PURGE_HISTORY_TABLES.add(normalized)


def registered_purge_history_tables() -> tuple[str, ...]:
    """Return every declared purge-history table in stable order."""
    return tuple(sorted(_PURGE_HISTORY_TABLES))


__all__ = [
    "PURGE_AUTHORITY_SCHEMA_VERSION",
    "FilesystemPurgeAuthority",
    "PurgeAuthorityError",
    "PurgeAuthorityPort",
    "PurgeEffects",
    "PurgeIntent",
    "PurgeIntentState",
    "PurgeTerminal",
    "get_purge_authority",
    "get_purge_authority_directory",
    "register_purge_history_table",
    "registered_purge_history_tables",
]
