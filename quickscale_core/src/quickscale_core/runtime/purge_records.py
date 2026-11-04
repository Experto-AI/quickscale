"""Public durable purge-record surface for the QuickScale runtime facade.

``orgs`` writes a provisional record inside its organization-purge
transaction and marks it committed at the commit boundary; the future restore
re-application step is intended to read the committed and provisional records
back.  The
implementation lives in :mod:`quickscale_core.purge_records`; module code
imports these names through ``quickscale_core.runtime`` so it never names a
``dr_engine`` internal.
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
