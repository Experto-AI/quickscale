"""Read-only legacy purge-record surface for the QuickScale runtime facade.

The orgs purge command records new purges in the database purge history;
these v1 records remain readable only as legacy history through the one-shot
``quickscale_orgs_import_journal_history --directory <journal path>`` import and
its ``read_legacy_purge_journal`` reader.  The read-only implementation lives in
:mod:`quickscale_core.purge_records`; module code imports these names through
``quickscale_core.runtime`` so it never names a ``dr_engine`` internal.  The
retired write API is removed; an older release's records are never rewritten.
"""

from quickscale_core.purge_records import (
    PURGE_RECORD_SCHEMA_VERSION as PURGE_RECORD_SCHEMA_VERSION,
    PurgeRecord as PurgeRecord,
    PurgeRecordError as PurgeRecordError,
    get_purge_record_directory as get_purge_record_directory,
    read_provisional_purge_records as read_provisional_purge_records,
    read_purge_records as read_purge_records,
)
