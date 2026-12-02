"""Unit tests for the read-only legacy organization-purge record surface."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from quickscale_core import purge_records
from quickscale_core.purge_records import (
    PURGE_RECORD_SCHEMA_VERSION,
    PurgeRecord,
    PurgeRecordError,
    get_purge_record_directory,
    read_provisional_purge_records,
    read_purge_records,
)


def _record(
    *,
    organization_id: uuid.UUID | None = None,
    purged_at: datetime | None = None,
) -> PurgeRecord:
    return PurgeRecord(
        organization_id=organization_id or uuid.uuid4(),
        purged_at=purged_at or datetime(2026, 11, 4, 10, 30, tzinfo=timezone.utc),
    )


def _write_payload(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _write_record(record: PurgeRecord, directory: Path, *, committed: bool) -> Path:
    """Write one v1 record fixture exactly as a retired reader left it."""
    path = directory / f"{record.organization_id}.json"
    _write_payload(
        path,
        {
            "organization_id": str(record.organization_id),
            "purged_at": record.purged_at.astimezone(timezone.utc).isoformat(),
            "schema_version": record.schema_version,
        },
    )
    if committed:
        path.with_suffix(".state").write_bytes(b"1")
    return path


def _state_path(path: Path) -> Path:
    return path.with_suffix(".state")


def test_get_purge_record_directory_uses_the_ignored_state_area(
    tmp_path: Path,
) -> None:
    directory = get_purge_record_directory(tmp_path)
    assert directory == tmp_path / ".quickscale" / "backups" / "purge-records"


def test_get_purge_record_directory_rejects_an_empty_base() -> None:
    with pytest.raises(PurgeRecordError, match="base_dir"):
        get_purge_record_directory("  ")


def test_committed_record_reads_as_terminal(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    _write_record(record, directory, committed=True)

    assert read_purge_records(directory=directory) == (record,)
    assert read_provisional_purge_records(directory=directory) == ()


def test_missing_state_file_is_provisional(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    _write_record(record, directory, committed=False)

    assert read_purge_records(directory=directory) == ()
    assert read_provisional_purge_records(directory=directory) == (record,)


def test_empty_state_file_is_provisional(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    path = _write_record(record, directory, committed=False)
    _state_path(path).write_bytes(b"")

    assert read_purge_records(directory=directory) == ()
    assert read_provisional_purge_records(directory=directory) == (record,)


def test_corrupt_state_file_fails(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    path = _write_record(record, directory, committed=False)
    _state_path(path).write_bytes(b"2")

    with pytest.raises(PurgeRecordError, match="state .* is malformed"):
        read_purge_records(directory=directory)


def test_missing_directory_reads_empty(tmp_path: Path) -> None:
    assert read_purge_records(directory=tmp_path / "absent") == ()
    assert read_provisional_purge_records(directory=tmp_path / "absent") == ()


def test_non_record_files_are_ignored(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    directory.mkdir(parents=True)
    (directory / "notes.txt").write_text("not a record", encoding="utf-8")
    (directory / ".leftover.canonical").write_text("not a record", encoding="utf-8")

    assert read_purge_records(directory=directory) == ()
    assert read_provisional_purge_records(directory=directory) == ()


def test_malformed_json_fails(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    path = directory / f"{uuid.uuid4()}.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(PurgeRecordError, match="unreadable or malformed"):
        read_purge_records(directory=directory)


def test_unknown_schema_version_fails(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    organization_id = uuid.uuid4()
    _write_payload(
        directory / f"{organization_id}.json",
        {
            "organization_id": str(organization_id),
            "purged_at": "2026-11-04T10:30:00+00:00",
            "schema_version": 2,
        },
    )

    with pytest.raises(
        PurgeRecordError, match="Unsupported purge-record schema version"
    ):
        read_purge_records(directory=directory)


def test_filename_mismatch_fails(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    payload_id = uuid.uuid4()
    _write_payload(
        directory / f"{uuid.uuid4()}.json",
        {
            "organization_id": str(payload_id),
            "purged_at": "2026-11-04T10:30:00+00:00",
            "schema_version": PURGE_RECORD_SCHEMA_VERSION,
        },
    )

    with pytest.raises(PurgeRecordError, match="does not match its organization id"):
        read_purge_records(directory=directory)


def test_payload_requires_exact_keys(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    organization_id = uuid.uuid4()
    _write_payload(
        directory / f"{organization_id}.json",
        {
            "organization_id": str(organization_id),
            "purged_at": "2026-11-04T10:30:00+00:00",
            "schema_version": PURGE_RECORD_SCHEMA_VERSION,
            "extra": "unexpected",
        },
    )

    with pytest.raises(PurgeRecordError, match="keys must be exactly"):
        read_purge_records(directory=directory)


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"organization_id": uuid.uuid4(), "purged_at": "x", "schema_version": 1},
        {
            "organization_id": "not-a-uuid",
            "purged_at": "2026-11-04T10:30:00+00:00",
            "schema_version": 1,
        },
        {
            "organization_id": str(uuid.uuid4()),
            "purged_at": 123,
            "schema_version": 1,
        },
        {
            "organization_id": str(uuid.uuid4()),
            "purged_at": "not-a-date",
            "schema_version": 1,
        },
        {
            "organization_id": str(uuid.uuid4()),
            "purged_at": "2026-11-04T10:30:00+00:00",
            "schema_version": True,
        },
    ],
)
def test_from_dict_rejects_wrong_shapes(payload: object) -> None:
    with pytest.raises(PurgeRecordError):
        PurgeRecord.from_dict(payload)


def test_record_rejects_a_naive_timestamp() -> None:
    with pytest.raises(PurgeRecordError, match="timezone-aware"):
        PurgeRecord(
            organization_id=uuid.uuid4(),
            purged_at=datetime(2026, 11, 4, 10, 30),
        )


def test_record_rejects_a_non_uuid() -> None:
    with pytest.raises(PurgeRecordError, match="organization_id"):
        PurgeRecord(organization_id="not-a-uuid", purged_at=datetime.now(timezone.utc))  # type: ignore[arg-type]


def test_record_rejects_a_future_schema_version() -> None:
    with pytest.raises(PurgeRecordError, match="Unsupported"):
        PurgeRecord(
            organization_id=uuid.uuid4(),
            purged_at=datetime.now(timezone.utc),
            schema_version=2,
        )


def test_record_rejects_a_non_datetime_timestamp() -> None:
    with pytest.raises(PurgeRecordError, match="purged_at"):
        PurgeRecord(organization_id=uuid.uuid4(), purged_at="not-a-datetime")  # type: ignore[arg-type]


def test_read_rejects_a_symlinked_record(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    target = _write_record(record, directory, committed=True)
    symlink = directory / f"{uuid.uuid4()}.json"
    symlink.symlink_to(target)

    with pytest.raises(PurgeRecordError, match="regular file"):
        read_purge_records(directory=directory)


def test_read_rejects_a_file_path(tmp_path: Path) -> None:
    path = tmp_path / "record-directory"
    path.write_text("not a directory", encoding="utf-8")

    with pytest.raises(PurgeRecordError, match="not a directory"):
        read_purge_records(directory=path)


def test_writer_api_is_retired() -> None:
    """The retired v1 write surface is gone from both modules."""
    for name in (
        "PurgeRecordWrite",
        "commit_purge_record",
        "remove_canonical_purge_record",
        "write_canonical_purge_record",
    ):
        assert not hasattr(purge_records, name)


def test_facade_exposes_the_read_only_surface() -> None:
    from quickscale_core import runtime

    assert runtime.PURGE_RECORD_SCHEMA_VERSION is PURGE_RECORD_SCHEMA_VERSION
    assert runtime.PurgeRecord is PurgeRecord
    assert runtime.PurgeRecordError is PurgeRecordError
    assert runtime.get_purge_record_directory is get_purge_record_directory
    assert runtime.read_provisional_purge_records is read_provisional_purge_records
    assert runtime.read_purge_records is read_purge_records
    for name in (
        "PurgeRecordWrite",
        "commit_purge_record",
        "remove_canonical_purge_record",
        "write_canonical_purge_record",
    ):
        assert not hasattr(runtime, name)
