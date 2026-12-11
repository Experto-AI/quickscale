"""Unit tests for the durable organization-purge record surface."""

from __future__ import annotations

import json
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from quickscale_core import purge_records
from quickscale_core.purge_records import (
    PURGE_RECORD_SCHEMA_VERSION,
    PurgeRecord,
    PurgeRecordError,
    PurgeRecordWrite,
    commit_purge_record,
    get_purge_record_directory,
    read_provisional_purge_records,
    read_purge_records,
    remove_canonical_purge_record,
    write_canonical_purge_record,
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


def _record_path(directory: Path, organization_id: uuid.UUID) -> Path:
    return directory / f"{organization_id}.json"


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


def test_write_is_provisional_until_commit(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()

    write = write_canonical_purge_record(record, directory=directory)

    assert write.created is True
    assert write.path == _record_path(directory, record.organization_id)
    assert read_purge_records(directory=directory) == ()
    assert read_provisional_purge_records(directory=directory) == (record,)
    assert _state_path(write.path).read_bytes() == b"0"
    assert stat.S_IMODE(write.path.stat().st_mode) == 0o600

    commit_purge_record(write)
    commit_purge_record(write)

    assert read_purge_records(directory=directory) == (record,)
    assert read_provisional_purge_records(directory=directory) == ()
    assert _state_path(write.path).read_bytes() == b"1"
    assert json.loads(write.path.read_text(encoding="utf-8")) == record.to_dict()


def test_existing_provisional_record_is_marked_committed(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    first = write_canonical_purge_record(record, directory=directory)
    second = write_canonical_purge_record(record, directory=directory)

    assert first.created is True
    assert second.created is False
    assert read_purge_records(directory=directory) == ()

    commit_purge_record(second)

    assert read_purge_records(directory=directory) == (record,)


def test_provisional_record_is_replaced_with_the_current_attempt(
    tmp_path: Path,
) -> None:
    directory = get_purge_record_directory(tmp_path)
    earlier = _record(purged_at=datetime(2026, 11, 3, 9, 0, tzinfo=timezone.utc))
    current = _record(
        organization_id=earlier.organization_id,
        purged_at=datetime(2026, 11, 4, 10, 0, tzinfo=timezone.utc),
    )
    first = write_canonical_purge_record(earlier, directory=directory)
    second = write_canonical_purge_record(current, directory=directory)

    assert first.created is True
    assert second.created is True
    assert read_provisional_purge_records(directory=directory) == (current,)
    commit_purge_record(second)
    assert read_purge_records(directory=directory) == (current,)


def test_failed_replacement_keeps_the_new_provisional_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = get_purge_record_directory(tmp_path)
    earlier = _record(purged_at=datetime(2026, 11, 3, 9, 0, tzinfo=timezone.utc))
    current = _record(
        organization_id=earlier.organization_id,
        purged_at=datetime(2026, 11, 4, 10, 0, tzinfo=timezone.utc),
    )
    write_canonical_purge_record(earlier, directory=directory)

    def fail_fsync(path: Path) -> None:
        if path == directory:
            raise OSError("directory sync failed")

    monkeypatch.setattr(purge_records, "_fsync_directory", fail_fsync)

    with pytest.raises(PurgeRecordError, match="Could not replace"):
        write_canonical_purge_record(current, directory=directory)

    assert read_purge_records(directory=directory) == ()
    assert read_provisional_purge_records(directory=directory) == (current,)
    assert list(directory.glob("*.canonical")) == []


def test_failed_state_fsync_keeps_the_previous_state_and_retry_commits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    write = write_canonical_purge_record(record, directory=directory)
    state_path = _state_path(write.path)
    real_fsync = purge_records.os.fsync
    fail_state = {"value": True}

    def flaky_fsync(descriptor: int) -> None:
        if fail_state["value"]:
            fail_state["value"] = False
            raise OSError("state fsync failed")
        real_fsync(descriptor)

    monkeypatch.setattr(purge_records.os, "fsync", flaky_fsync)

    with pytest.raises(
        PurgeRecordError, match="Could not write durable purge record state"
    ):
        commit_purge_record(write)

    assert state_path.read_bytes() == b"0"
    assert read_purge_records(directory=directory) == ()

    commit_purge_record(write)
    assert state_path.read_bytes() == b"1"
    assert read_purge_records(directory=directory) == (record,)


def test_existing_committed_record_wins(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    first = _record(purged_at=datetime(2026, 11, 4, 9, 0, tzinfo=timezone.utc))
    second = _record(
        organization_id=first.organization_id,
        purged_at=datetime(2026, 11, 4, 10, 0, tzinfo=timezone.utc),
    )
    first_write = write_canonical_purge_record(first, directory=directory)
    commit_purge_record(first_write)

    second_write = write_canonical_purge_record(second, directory=directory)
    commit_purge_record(second_write)

    assert read_purge_records(directory=directory) == (first,)


def test_missing_state_file_is_provisional(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    write = write_canonical_purge_record(record, directory=directory)
    _state_path(write.path).unlink()

    assert read_purge_records(directory=directory) == ()
    assert read_provisional_purge_records(directory=directory) == (record,)

    commit_purge_record(write)
    assert read_purge_records(directory=directory) == (record,)


def test_empty_state_file_is_provisional_and_rewritable(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    write = write_canonical_purge_record(record, directory=directory)
    _state_path(write.path).write_bytes(b"")

    assert read_purge_records(directory=directory) == ()
    assert read_provisional_purge_records(directory=directory) == (record,)

    commit_purge_record(write)
    assert read_purge_records(directory=directory) == (record,)


def test_corrupt_state_file_fails(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    write = write_canonical_purge_record(_record(), directory=directory)
    _state_path(write.path).write_bytes(b"2")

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


def test_write_failure_after_link_keeps_provisional_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = get_purge_record_directory(tmp_path)
    directory.mkdir(parents=True)
    record = _record()

    def fail_fsync(path: Path) -> None:
        if path == directory:
            raise OSError("directory sync failed")

    monkeypatch.setattr(purge_records, "_fsync_directory", fail_fsync)

    with pytest.raises(PurgeRecordError, match="Could not write"):
        write_canonical_purge_record(record, directory=directory)

    assert [path.name for path in directory.glob("*.json")] == [
        f"{record.organization_id}.json"
    ]
    assert list(directory.glob("*.state"))
    assert list(directory.glob("*.canonical")) == []
    assert read_purge_records(directory=directory) == ()
    assert read_provisional_purge_records(directory=directory) == (record,)


def test_commit_failure_leaves_provisional_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    write = write_canonical_purge_record(record, directory=directory)

    def fail_state(_path: Path, _state: int) -> None:
        raise PurgeRecordError("state write failed")

    monkeypatch.setattr(purge_records, "_write_record_state", fail_state)

    with pytest.raises(PurgeRecordError, match="state write failed"):
        commit_purge_record(write)

    assert read_purge_records(directory=directory) == ()
    assert read_provisional_purge_records(directory=directory) == (record,)


def test_cleanup_failure_does_not_commit_a_provisional_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    write = write_canonical_purge_record(record, directory=directory)

    def fail_remove(_path: Path) -> None:
        raise OSError("cleanup failed")

    monkeypatch.setattr(purge_records, "_remove_record_and_state", fail_remove)

    with pytest.raises(PurgeRecordError, match="Could not remove"):
        remove_canonical_purge_record(write)

    assert read_purge_records(directory=directory) == ()
    assert read_provisional_purge_records(directory=directory) == (record,)


def test_canonical_write_rejects_a_non_record(tmp_path: Path) -> None:
    with pytest.raises(PurgeRecordError, match="record must be a PurgeRecord"):
        write_canonical_purge_record("not-a-record", directory=tmp_path)  # type: ignore[arg-type]


def test_commit_rejects_invalid_write() -> None:
    with pytest.raises(PurgeRecordError, match="write must be a PurgeRecordWrite"):
        commit_purge_record("not-a-write")  # type: ignore[arg-type]


def test_commit_rejects_a_missing_record(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    write = write_canonical_purge_record(_record(), directory=directory)
    write.path.unlink()

    with pytest.raises(PurgeRecordError, match="is missing"):
        commit_purge_record(write)


def test_remove_keeps_a_record_this_attempt_did_not_create(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    first = write_canonical_purge_record(record, directory=directory)
    second = write_canonical_purge_record(record, directory=directory)

    assert first.created is True
    assert second.created is False
    remove_canonical_purge_record(second)

    assert first.path.exists()
    assert read_provisional_purge_records(directory=directory) == (record,)


def test_read_rejects_a_symlinked_record(tmp_path: Path) -> None:
    directory = get_purge_record_directory(tmp_path)
    record = _record()
    target = write_canonical_purge_record(record, directory=directory).path
    symlink = directory / f"{uuid.uuid4()}.json"
    symlink.symlink_to(target)

    with pytest.raises(PurgeRecordError, match="regular file"):
        read_purge_records(directory=directory)


def test_write_rejects_a_symlinked_directory(tmp_path: Path) -> None:
    real_directory = tmp_path / "real"
    real_directory.mkdir()
    symlink = tmp_path / "linked"
    symlink.symlink_to(real_directory)

    with pytest.raises(PurgeRecordError, match="must not be a symlink"):
        write_canonical_purge_record(_record(), directory=symlink)


def test_read_rejects_a_file_path(tmp_path: Path) -> None:
    path = tmp_path / "record-directory"
    path.write_text("not a directory", encoding="utf-8")

    with pytest.raises(PurgeRecordError, match="not a directory"):
        read_purge_records(directory=path)


def test_new_directory_ancestors_are_fsynced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[Path] = []

    def record_fsync(directory: Path) -> None:
        calls.append(directory)

    monkeypatch.setattr(purge_records, "_fsync_directory", record_fsync)
    target = tmp_path / "one" / "two" / "three"

    purge_records._ensure_private_directory(target)

    assert tmp_path in calls
    assert tmp_path / "one" in calls
    assert tmp_path / "one" / "two" in calls


def test_existing_directory_ancestors_are_fsynced_on_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "one" / "two"
    directory.mkdir(parents=True)
    calls: list[Path] = []

    def record_fsync(path: Path) -> None:
        calls.append(path)

    monkeypatch.setattr(purge_records, "_fsync_directory", record_fsync)

    purge_records._ensure_private_directory(directory)

    assert tmp_path / "one" in calls
    assert tmp_path in calls


def test_facade_exposes_the_purge_record_surface() -> None:
    from quickscale_core import runtime

    assert runtime.PURGE_RECORD_SCHEMA_VERSION is PURGE_RECORD_SCHEMA_VERSION
    assert runtime.PurgeRecord is PurgeRecord
    assert runtime.PurgeRecordError is PurgeRecordError
    assert runtime.PurgeRecordWrite is PurgeRecordWrite
    assert runtime.commit_purge_record is commit_purge_record
    assert runtime.get_purge_record_directory is get_purge_record_directory
    assert runtime.read_provisional_purge_records is read_provisional_purge_records
    assert runtime.read_purge_records is read_purge_records
    assert runtime.remove_canonical_purge_record is remove_canonical_purge_record
    assert runtime.write_canonical_purge_record is write_canonical_purge_record
