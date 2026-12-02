"""Read-only legacy organization-purge records outside the restorable database.

This is the retained v1 record surface.  The orgs purge command no longer
writes these records, the database purge history is the sole authority for
restore and media sync, and the writer API that earlier releases used is
retired.  The read helpers remain for the one-shot legacy journal import; the
DR barrier no longer reads these records.

One JSON record per purged organization lives under the project's private
``.quickscale/backups/purge-records/`` directory.  That directory sits outside
both the database dump and ``MEDIA_ROOT``.  A committed record reads as legacy
terminal history; an uncommitted record stays provisional evidence that the
import refuses rather than treating as a completed purge.

The path is fixed rather than read from the optional backups module's policy:
the record must exist when that module is not installed, and the generated
project already ignores ``.quickscale/backups/``.  Callers pass the project's
``BASE_DIR``; this module names no module setting and imports no ``dr_engine``
internal.

Records are atomic (absent or complete), and readers never create, rewrite, or
prune them.  An unmarked record remains recoverable through
:func:`read_provisional_purge_records` so the import can refuse it explicitly.
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

__all__ = [
    "PURGE_RECORD_SCHEMA_VERSION",
    "PurgeRecord",
    "PurgeRecordError",
    "get_purge_record_directory",
    "read_provisional_purge_records",
    "read_purge_records",
]

#: The record schema version this module reads.
PURGE_RECORD_SCHEMA_VERSION: int = 1

_PROJECT_STATE_DIRECTORY_NAME = ".quickscale"
_DR_STATE_DIRECTORY_NAME = "backups"
_PURGE_RECORD_DIRECTORY_NAME = "purge-records"
_RECORD_KEYS = frozenset({"organization_id", "purged_at", "schema_version"})
_STATE_PROVISIONAL = 0
_STATE_COMMITTED = 1


class PurgeRecordError(RuntimeError):
    """Raised when a durable purge record cannot be read."""


@dataclass(frozen=True)
class PurgeRecord:
    """One organization purge recorded outside the database."""

    organization_id: uuid.UUID
    purged_at: datetime
    schema_version: int = PURGE_RECORD_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not isinstance(self.organization_id, uuid.UUID):
            raise PurgeRecordError(
                "organization_id must be a UUID, "
                f"got {type(self.organization_id).__name__}"
            )
        if not isinstance(self.purged_at, datetime):
            raise PurgeRecordError(
                f"purged_at must be a datetime, got {type(self.purged_at).__name__}"
            )
        if self.purged_at.tzinfo is None or self.purged_at.utcoffset() is None:
            raise PurgeRecordError("purged_at must be timezone-aware")
        if self.schema_version != PURGE_RECORD_SCHEMA_VERSION:
            raise PurgeRecordError(
                f"Unsupported purge-record schema version {self.schema_version!r}; "
                f"expected {PURGE_RECORD_SCHEMA_VERSION}."
            )

    @classmethod
    def from_dict(cls, payload: object) -> PurgeRecord:
        """Build a record from one decoded JSON payload.

        The payload must carry exactly this schema's keys.  A missing,
        unknown, or mistyped key fails instead of being read as a default.
        """
        if not isinstance(payload, dict):
            raise PurgeRecordError(
                f"Purge record payload must be an object, got {type(payload).__name__}"
            )
        if set(payload) != _RECORD_KEYS:
            raise PurgeRecordError(
                "Purge record payload keys must be exactly "
                f"{sorted(_RECORD_KEYS)}, got {sorted(payload)}"
            )

        raw_organization_id = payload["organization_id"]
        if not isinstance(raw_organization_id, str):
            raise PurgeRecordError(
                "Purge record organization_id must be a string, "
                f"got {type(raw_organization_id).__name__}"
            )
        try:
            organization_id = uuid.UUID(raw_organization_id)
        except (AttributeError, TypeError, ValueError) as exc:
            raise PurgeRecordError(
                f"Purge record organization_id is not a UUID: {raw_organization_id!r}"
            ) from exc

        raw_purged_at = payload["purged_at"]
        if not isinstance(raw_purged_at, str):
            raise PurgeRecordError(
                "Purge record purged_at must be an ISO-8601 string, "
                f"got {type(raw_purged_at).__name__}"
            )
        try:
            purged_at = datetime.fromisoformat(raw_purged_at)
        except ValueError as exc:
            raise PurgeRecordError(
                f"Purge record purged_at is not an ISO-8601 timestamp: {raw_purged_at!r}"
            ) from exc

        schema_version = payload["schema_version"]
        if isinstance(schema_version, bool) or not isinstance(schema_version, int):
            raise PurgeRecordError(
                "Purge record schema_version must be an integer, "
                f"got {type(schema_version).__name__}"
            )

        return cls(
            organization_id=organization_id,
            purged_at=purged_at,
            schema_version=schema_version,
        )


def get_purge_record_directory(base_dir: str | Path) -> Path:
    """Return the project's durable purge-record directory.

    The directory lives under the project's private DR state area, which the
    generated project already ignores.  It is independent of the optional
    backups module and its configured local directory.
    """
    if not str(base_dir).strip():
        raise PurgeRecordError("base_dir must not be empty")
    return (
        Path(base_dir)
        / _PROJECT_STATE_DIRECTORY_NAME
        / _DR_STATE_DIRECTORY_NAME
        / _PURGE_RECORD_DIRECTORY_NAME
    )


def read_purge_records(*, directory: str | Path) -> tuple[PurgeRecord, ...]:
    """Return every committed record under *directory*.

    A missing directory means no purge was recorded and returns an empty
    tuple.  Provisional records are not completed purges and are excluded;
    use :func:`read_provisional_purge_records` to inspect them for recovery.
    Any present record that is unreadable, malformed, or named for a different
    organization fails the read instead of being skipped.
    """
    return _read_records_by_state(directory, committed=True)


def read_provisional_purge_records(
    *,
    directory: str | Path,
) -> tuple[PurgeRecord, ...]:
    """Return every provisional record under *directory* for reconciliation.

    A provisional record can come from an aborted transaction or from a
    committed purge whose state mark failed.  It is never returned by
    :func:`read_purge_records`; the legacy reader exposes it for callers that
    still inspect the v1 format, and the current DR restore preflight reads
    database history instead.
    """
    return _read_records_by_state(directory, committed=False)


def _read_records_by_state(
    directory: str | Path,
    *,
    committed: bool,
) -> tuple[PurgeRecord, ...]:
    resolved_directory = Path(directory)
    if not resolved_directory.exists():
        return ()
    if resolved_directory.is_symlink() or not resolved_directory.is_dir():
        raise PurgeRecordError(
            f"Durable purge-record path {resolved_directory} is not a directory"
        )
    try:
        entries = sorted(resolved_directory.iterdir(), key=lambda entry: entry.name)
    except OSError as exc:
        raise PurgeRecordError(
            f"Could not read durable purge-record directory {resolved_directory}: {exc}"
        ) from exc

    records: list[PurgeRecord] = []
    for entry in entries:
        if not entry.name.endswith(".json"):
            continue
        if entry.is_symlink() or not entry.is_file():
            raise PurgeRecordError(
                f"Durable purge record {entry} must be a regular file"
            )
        record = _read_record_file(entry)
        is_committed = _read_record_state(entry) == _STATE_COMMITTED
        if is_committed == committed:
            records.append(record)
    return tuple(
        sorted(
            records, key=lambda record: (record.purged_at, str(record.organization_id))
        )
    )


def _read_record_file(path: Path) -> PurgeRecord:
    """Read one canonical record file and verify its name matches its payload."""
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PurgeRecordError(
            f"Durable purge record {path} is unreadable or malformed: {exc}"
        ) from exc
    record = PurgeRecord.from_dict(payload)
    expected_name = f"{record.organization_id}.json"
    if path.name != expected_name:
        raise PurgeRecordError(
            f"Durable purge record {path} does not match its organization id "
            f"{record.organization_id} (expected {expected_name})"
        )
    return record


def _state_path(record_path: Path) -> Path:
    """Return the state sidecar path for one record."""
    return record_path.with_suffix(".state")


def _read_record_state(record_path: Path) -> int:
    """Return one record's state, treating a missing sidecar as provisional."""
    try:
        descriptor = os.open(
            _state_path(record_path),
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
        )
        with os.fdopen(descriptor, "rb") as handle:
            value = handle.read(2)
    except FileNotFoundError:
        return _STATE_PROVISIONAL
    except OSError as exc:
        raise PurgeRecordError(
            f"Durable purge record state {_state_path(record_path)} is unreadable: {exc}"
        ) from exc
    if value in {b"", b"0"}:
        # An empty sidecar is an interrupted initial publication; treating it
        # as provisional keeps the record recoverable and lets a retry rewrite
        # the state atomically instead of requiring manual filesystem repair.
        return _STATE_PROVISIONAL
    if value == b"1":
        return _STATE_COMMITTED
    raise PurgeRecordError(
        f"Durable purge record state {_state_path(record_path)} is malformed"
    )
