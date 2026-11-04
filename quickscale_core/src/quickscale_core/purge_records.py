"""Durable organization-purge records outside the restorable database.

One JSON record per purged organization lives under the project's private
``.quickscale/backups/purge-records/`` directory.  That directory sits outside
both the database dump and ``MEDIA_ROOT``, so restoring a pre-purge dump does
not erase the record; the restore re-application step reads it back.

The path is fixed rather than read from the optional backups module's policy:
the record must exist when that module is not installed, and the generated
project already ignores ``.quickscale/backups/``.  Callers pass the project's
``BASE_DIR``; this module names no module setting and imports no ``dr_engine``
internal.

A purge writes the record inside its own database transaction as
**provisional**, then marks it **committed** at the commit boundary.  A
provisional record is never returned as a completed purge, so a failed write,
an aborted transaction, or an interruption before the mark cannot silently
record a purge that did not happen.  A mark that wrote the committed byte but
failed its fsync may already be visible as committed; the command fails, and
the tombstone retry fsyncs the state file again before reporting success.  An
unmarked record remains recoverable through
:func:`read_provisional_purge_records`.  Destructive purges must be top-level;
the orgs boundary refuses a caller-owned outer transaction or disabled
autocommit before any destructive work, because a post-commit write could
otherwise fail after the outer commit.

Records are atomic (absent or complete), directories are 0700, and files are
0600.  The first committed record for an organization wins; an aborted
provisional record is replaced by the next attempt, so a retry after a restore
is idempotent.
"""

from __future__ import annotations

import json
import os
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

__all__ = [
    "PURGE_RECORD_SCHEMA_VERSION",
    "PurgeRecord",
    "PurgeRecordError",
    "PurgeRecordWrite",
    "commit_purge_record",
    "get_purge_record_directory",
    "read_provisional_purge_records",
    "read_purge_records",
    "remove_canonical_purge_record",
    "write_canonical_purge_record",
]

#: The record schema version this module writes and reads.
PURGE_RECORD_SCHEMA_VERSION: int = 1

_PROJECT_STATE_DIRECTORY_NAME = ".quickscale"
_DR_STATE_DIRECTORY_NAME = "backups"
_PURGE_RECORD_DIRECTORY_NAME = "purge-records"
_PRIVATE_DIRECTORY_MODE = 0o700
_PRIVATE_FILE_MODE = 0o600
_RECORD_KEYS = frozenset({"organization_id", "purged_at", "schema_version"})
_STATE_PROVISIONAL = 0
_STATE_COMMITTED = 1


class PurgeRecordError(RuntimeError):
    """Raised when a durable purge record cannot be read or written."""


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

    def to_dict(self) -> dict[str, object]:
        """Return the JSON payload for this record."""
        return {
            "organization_id": str(self.organization_id),
            "purged_at": self.purged_at.astimezone(timezone.utc).isoformat(),
            "schema_version": self.schema_version,
        }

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


@dataclass(frozen=True)
class PurgeRecordWrite:
    """A canonical provisional record written by one purge attempt."""

    path: Path
    created: bool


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


def write_canonical_purge_record(
    record: PurgeRecord,
    *,
    directory: str | Path,
) -> PurgeRecordWrite:
    """Write one provisional record in the caller's transaction.

    The caller invokes this inside the purge transaction, so a write failure
    raises before the transaction commits.  The record is provisional until
    :func:`commit_purge_record` marks it after the commit.  The first
    committed record wins; an existing provisional record is replaced with
    the current attempt's payload so the recorded timestamp matches the purge
    that actually commits.  A temporary plain-record file is published with a
    hard link and removed on failure.  If publication succeeds but a later
    durability step fails, this attempt's newly published record and state
    file are removed before the error propagates, so a rolled-back purge
    leaves no completed record.
    """
    if not isinstance(record, PurgeRecord):
        raise PurgeRecordError(
            f"record must be a PurgeRecord, got {type(record).__name__}"
        )
    resolved_directory = Path(directory)
    _ensure_private_directory(resolved_directory)
    target = resolved_directory / f"{record.organization_id}.json"
    if target.exists():
        existing = _read_record_file(target)
        if existing == record or _read_record_state(target) == _STATE_COMMITTED:
            return PurgeRecordWrite(path=target, created=False)
        replaced_temp = resolved_directory / (
            f".{record.organization_id}.{secrets.token_hex(8)}.canonical"
        )
        created = False
        try:
            _write_canonical_record_file(record, replaced_temp)
            os.replace(replaced_temp, target)
            created = True
            _fsync_directory(resolved_directory)
            return PurgeRecordWrite(path=target, created=True)
        except PurgeRecordError:
            if created:
                _remove_record_and_state(target)
            raise
        except OSError as exc:
            if created:
                _remove_record_and_state(target)
            raise PurgeRecordError(
                f"Could not replace durable purge record {target}: {exc}"
            ) from exc
        finally:
            _unlink_if_present(replaced_temp)

    canonical_temp = resolved_directory / (
        f".{record.organization_id}.{secrets.token_hex(8)}.canonical"
    )
    created = False
    try:
        _write_canonical_record_file(record, canonical_temp)
        try:
            _link_record(canonical_temp, target)
        except FileExistsError:
            _read_record_file(target)
            return PurgeRecordWrite(path=target, created=False)
        created = True
        _write_record_state(target, _STATE_PROVISIONAL)
        _fsync_directory(resolved_directory)
        return PurgeRecordWrite(path=target, created=True)
    except PurgeRecordError:
        if created:
            _remove_record_and_state(target)
        raise
    except OSError as exc:
        if created:
            _remove_record_and_state(target)
        raise PurgeRecordError(
            f"Could not write durable purge record {target}: {exc}"
        ) from exc
    finally:
        _unlink_if_present(canonical_temp)


def commit_purge_record(write: PurgeRecordWrite) -> None:
    """Mark one provisional record committed at the real commit boundary.

    An already committed record is re-fsynced rather than treated as a no-op,
    so a retry heals a previous failed state fsync.  A missing record fails.
    A state write failure may leave the record visible as committed but not
    durably flushed; the provisional reader is the recovery path when the
    committed byte was not written.
    """
    if not isinstance(write, PurgeRecordWrite):
        raise PurgeRecordError(
            f"write must be a PurgeRecordWrite, got {type(write).__name__}"
        )
    if not write.path.exists():
        raise PurgeRecordError(
            f"Durable purge record {write.path} is missing; cannot mark it committed"
        )
    _read_record_file(write.path)
    _write_record_state(write.path, _STATE_COMMITTED)
    try:
        _fsync_directory(write.path.parent)
    except OSError as exc:
        raise PurgeRecordError(
            f"Could not persist the committed state of durable purge record "
            f"{write.path}: {exc}"
        ) from exc


def remove_canonical_purge_record(write: PurgeRecordWrite) -> None:
    """Remove a record this failed attempt created, including its state file."""
    if not isinstance(write, PurgeRecordWrite):
        raise PurgeRecordError(
            f"write must be a PurgeRecordWrite, got {type(write).__name__}"
        )
    if not write.created:
        return
    try:
        _remove_record_and_state(write.path)
    except OSError as exc:
        raise PurgeRecordError(
            f"Could not remove durable purge record {write.path}: {exc}"
        ) from exc
    try:
        _fsync_directory(write.path.parent)
    except OSError as exc:
        raise PurgeRecordError(
            f"Could not persist the removal of durable purge record {write.path}: {exc}"
        ) from exc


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
    :func:`read_purge_records`; restore reconciliation must decide what to do
    with it explicitly.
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


def _write_canonical_record_file(record: PurgeRecord, path: Path) -> None:
    """Write one plain canonical record file for atomic publication."""
    descriptor = os.open(
        path,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
        _PRIVATE_FILE_MODE,
    )
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(
            (json.dumps(record.to_dict(), sort_keys=True) + "\n").encode("utf-8")
        )
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(path, _PRIVATE_FILE_MODE)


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
    if value == b"0":
        return _STATE_PROVISIONAL
    if value == b"1":
        return _STATE_COMMITTED
    raise PurgeRecordError(
        f"Durable purge record state {_state_path(record_path)} is malformed"
    )


def _write_record_state(record_path: Path, state: int) -> None:
    """Write one record's state sidecar, creating it when absent."""
    state_path = _state_path(record_path)
    if state not in {_STATE_PROVISIONAL, _STATE_COMMITTED}:
        raise PurgeRecordError(f"Unsupported purge-record state {state!r}")
    payload = b"1" if state == _STATE_COMMITTED else b"0"
    try:
        try:
            descriptor = os.open(
                state_path,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                _PRIVATE_FILE_MODE,
            )
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(state_path, _PRIVATE_FILE_MODE)
            return
        except FileExistsError:
            descriptor = os.open(
                state_path,
                os.O_RDWR | getattr(os, "O_NOFOLLOW", 0),
            )
            with os.fdopen(descriptor, "r+b") as handle:
                current = handle.read(1)
                if current not in {b"0", b"1"}:
                    raise PurgeRecordError(
                        f"Durable purge record state {state_path} is malformed"
                    )
                if current != payload:
                    handle.seek(0)
                    handle.write(payload)
                # A retry must fsync even when the visible byte already
                # matches; a previous attempt may have written the byte and
                # failed before its fsync completed.
                handle.flush()
                os.fsync(handle.fileno())
    except PurgeRecordError:
        raise
    except OSError as exc:
        raise PurgeRecordError(
            f"Could not write durable purge record state {state_path}: {exc}"
        ) from exc


def _remove_record_and_state(record_path: Path) -> None:
    """Remove a record and its state sidecar, ignoring missing entries."""
    for path in (_state_path(record_path), record_path):
        try:
            path.unlink()
        except FileNotFoundError:
            continue


def _ensure_private_directory(directory: Path) -> None:
    """Create or tighten one owner-only directory and persist every ancestor entry.

    The walk covers existing ancestors too: a previous attempt may have
    created a directory and failed before fsyncing its parent entry, so a
    retry must not treat visibility as durability.
    """
    if directory.is_symlink():
        raise PurgeRecordError(f"{directory} must not be a symlink")
    missing: list[Path] = []
    current = directory
    while not current.exists():
        missing.append(current)
        current = current.parent
    try:
        for path in reversed(missing):
            path.mkdir(exist_ok=True)
            os.chmod(path, _PRIVATE_DIRECTORY_MODE)
        os.chmod(directory, _PRIVATE_DIRECTORY_MODE)
        current = directory
        while True:
            _fsync_directory(current.parent)
            if current.parent == current:
                break
            current = current.parent
    except PurgeRecordError:
        raise
    except OSError as exc:
        raise PurgeRecordError(
            f"Could not create durable purge-record directory {directory}: {exc}"
        ) from exc


def _unlink_if_present(path: Path) -> None:
    """Remove *path* when it exists, without masking the failure it follows."""
    try:
        path.unlink()
    except OSError:
        return


def _link_record(source: Path, target: Path) -> None:
    """Publish a canonical record without replacing an existing one."""
    os.link(source, target)


def _fsync_directory(directory: Path) -> None:
    """Persist a directory entry change."""
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
