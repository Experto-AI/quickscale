"""Legacy durable purge-record surface for the QuickScale runtime facade.

The orgs purge command now records new deletion intent through
:mod:`quickscale_core.runtime.purge_authority`; these v1 records remain
readable as legacy terminal history through the authority's
``read_legacy_terminal``.  The implementation lives in
:mod:`quickscale_core.purge_records`; module code imports these names through
``quickscale_core.runtime`` so it never names a ``dr_engine`` internal.
"""

from quickscale_core.purge_records import (
    PURGE_RECORD_SCHEMA_VERSION as PURGE_RECORD_SCHEMA_VERSION,
    PurgeRecord as PurgeRecord,
    PurgeRecordError as PurgeRecordError,
    PurgeRecordWrite as PurgeRecordWrite,
    commit_purge_record as commit_purge_record,
    get_purge_record_directory as get_purge_record_directory,
    read_provisional_purge_records as read_provisional_purge_records,
    read_purge_records as read_purge_records,
    remove_canonical_purge_record as remove_canonical_purge_record,
    write_canonical_purge_record as write_canonical_purge_record,
)
