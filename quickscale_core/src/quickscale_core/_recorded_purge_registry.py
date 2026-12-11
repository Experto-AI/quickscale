"""Live-tombstone table registry for routed media sync.

A module that records live organization tombstones registers its table and two
columns here from ``AppConfig.ready``.  A routed media sync reads a destination
database's tombstones through these declarations, so core never names the
owning module or imports its ORM model.
"""

from __future__ import annotations

from dataclasses import dataclass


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
    "RecordedPurgeSource",
    "register_recorded_purge_table",
    "registered_recorded_purge_sources",
    "registered_recorded_purge_tables",
]
