"""Public durable purge-authority surface for the QuickScale runtime facade.

The module-neutral port records approved deletion intent, its terminal
outcome, and its deferred-file-effects completion outside the restorable
database; the filesystem adapter keeps an append-only journal under the
project's private ``.quickscale/backups/`` state area.  Restore reconciliation
reads the journal and the existing v1 purge records as legacy terminal history.
The implementation lives in
:mod:`quickscale_core.purge_authority`; module code imports these names through
``quickscale_core.runtime`` so it never names a ``dr_engine`` internal.
"""

from quickscale_core.purge_authority import (
    PURGE_AUTHORITY_SCHEMA_VERSION as PURGE_AUTHORITY_SCHEMA_VERSION,
    FilesystemPurgeAuthority as FilesystemPurgeAuthority,
    PurgeAuthorityError as PurgeAuthorityError,
    PurgeAuthorityPort as PurgeAuthorityPort,
    PurgeEffects as PurgeEffects,
    PurgeIntent as PurgeIntent,
    PurgeIntentState as PurgeIntentState,
    PurgeTerminal as PurgeTerminal,
    get_purge_authority as get_purge_authority,
    get_purge_authority_directory as get_purge_authority_directory,
)
