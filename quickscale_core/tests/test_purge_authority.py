"""Unit tests for the durable organization purge-authority surface."""

from __future__ import annotations

import json
import os
import stat
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from quickscale_core import _purge_authority_journal, purge_records
from quickscale_core.purge_authority import (
    PURGE_AUTHORITY_SCHEMA_VERSION,
    FilesystemPurgeAuthority,
    PurgeAuthorityError,
    PurgeAuthorityPort,
    PurgeIntent,
    PurgeIntentState,
    PurgeTerminal,
    get_purge_authority,
    get_purge_authority_directory,
)

NOW = datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc)


def _intent(
    *,
    organization_id: uuid.UUID | None = None,
    intent_id: uuid.UUID | None = None,
    recorded_at: datetime | None = None,
) -> PurgeIntent:
    return PurgeIntent(
        intent_id=intent_id or uuid.uuid4(),
        organization_id=organization_id or uuid.uuid4(),
        recorded_at=recorded_at or NOW,
    )


def _authority(
    tmp_path: Path,
    *,
    create_store: bool = True,
) -> FilesystemPurgeAuthority:
    authority = FilesystemPurgeAuthority(base_dir=tmp_path)
    if create_store:
        authority.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    return authority


def _journal(directory: Path, organization_id: uuid.UUID) -> Path:
    return directory / f"{organization_id}.jsonl"


def _header(organization_id: uuid.UUID) -> str:
    return json.dumps(
        {
            "event": "stream",
            "organization_id": str(organization_id),
            "schema_version": PURGE_AUTHORITY_SCHEMA_VERSION,
        },
        sort_keys=True,
    )


def _write_journal(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_get_purge_authority_directory_uses_the_ignored_state_area(
    tmp_path: Path,
) -> None:
    directory = get_purge_authority_directory(tmp_path)
    assert directory == (tmp_path / ".quickscale" / "backups" / "purge-authority")


def test_get_purge_authority_directory_rejects_an_empty_base() -> None:
    with pytest.raises(PurgeAuthorityError, match="base_dir"):
        get_purge_authority_directory("  ")
    with pytest.raises(PurgeAuthorityError, match="base_dir"):
        get_purge_authority("  ")


def test_empty_legacy_directory_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(PurgeAuthorityError, match="legacy_directory"):
        FilesystemPurgeAuthority(base_dir=tmp_path, legacy_directory="  ")


def test_record_intent_is_pending_until_terminal(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    intent = _intent()

    pending = authority.record_intent(intent)

    assert pending == PurgeIntentState(intent=intent)
    assert authority.read_pending() == (pending,)
    assert authority.read_terminal() == ()
    assert stat.S_IMODE(authority.directory.stat().st_mode) == 0o700
    journal = _journal(authority.directory, intent.organization_id)
    assert stat.S_IMODE(journal.stat().st_mode) == 0o600
    assert journal.read_text(encoding="utf-8").splitlines()[0] == _header(
        intent.organization_id
    )

    completed_at = NOW + timedelta(minutes=1)
    terminal = authority.mark_terminal(intent, completed_at=completed_at)

    assert terminal == PurgeIntentState(
        intent=intent,
        terminal=PurgeTerminal(
            intent_id=intent.intent_id,
            organization_id=intent.organization_id,
            completed_at=completed_at,
        ),
    )
    assert authority.read_pending() == ()
    assert authority.read_terminal() == (terminal,)


def test_repeated_intent_write_is_idempotent(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    intent = _intent()

    first = authority.record_intent(intent)
    second = authority.record_intent(intent)

    assert first == second
    assert authority.read_pending() == (first,)
    journal = _journal(authority.directory, intent.organization_id)
    assert len(journal.read_text(encoding="utf-8").splitlines()) == 2


def test_repeated_terminal_write_is_idempotent(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    intent = _intent()
    authority.record_intent(intent)

    first = authority.mark_terminal(intent, completed_at=NOW)
    second = authority.mark_terminal(intent, completed_at=NOW)

    assert first == second
    assert authority.read_terminal() == (first,)
    journal = _journal(authority.directory, intent.organization_id)
    assert len(journal.read_text(encoding="utf-8").splitlines()) == 3


def test_journal_is_append_only(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    first = _intent()
    authority.record_intent(first)
    journal = _journal(authority.directory, first.organization_id)
    before = journal.read_bytes()

    second = _intent(
        organization_id=first.organization_id,
        recorded_at=NOW + timedelta(minutes=1),
    )
    authority.record_intent(second)
    after = journal.read_bytes()

    assert after.startswith(before)
    assert len(after) > len(before)


def test_retry_appends_a_new_intent(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    first = _intent()
    authority.record_intent(first)
    authority.mark_terminal(first, completed_at=NOW)

    second = _intent(
        organization_id=first.organization_id,
        recorded_at=NOW + timedelta(minutes=1),
    )
    authority.record_intent(second)

    assert [state.intent.intent_id for state in authority.read_pending()] == [
        second.intent_id
    ]
    assert [state.intent.intent_id for state in authority.read_terminal()] == [
        first.intent_id
    ]

    authority.mark_terminal(second, completed_at=NOW + timedelta(minutes=2))

    assert {state.intent.intent_id for state in authority.read_terminal()} == {
        first.intent_id,
        second.intent_id,
    }


def test_conflicting_terminal_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    intent = _intent()
    authority.record_intent(intent)
    authority.mark_terminal(intent, completed_at=NOW)

    with pytest.raises(PurgeAuthorityError, match="different terminal"):
        authority.mark_terminal(
            intent,
            completed_at=NOW + timedelta(minutes=1),
        )

    terminal = authority.read_terminal()
    assert len(terminal) == 1
    assert terminal[0].terminal is not None
    assert terminal[0].terminal.completed_at == NOW


def test_terminal_requires_a_recorded_intent(tmp_path: Path) -> None:
    authority = _authority(tmp_path)

    with pytest.raises(PurgeAuthorityError, match="is not recorded"):
        authority.mark_terminal(_intent(), completed_at=NOW)


def test_terminal_rejects_a_mismatched_intent_payload(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    recorded = _intent()
    authority.record_intent(recorded)
    mismatched = PurgeIntent(
        intent_id=recorded.intent_id,
        organization_id=recorded.organization_id,
        recorded_at=recorded.recorded_at + timedelta(seconds=1),
    )

    with pytest.raises(PurgeAuthorityError, match="does not match"):
        authority.mark_terminal(mismatched, completed_at=NOW)


def test_record_intent_rejects_a_conflicting_payload(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    recorded = _intent()
    authority.record_intent(recorded)
    conflicting = PurgeIntent(
        intent_id=recorded.intent_id,
        organization_id=recorded.organization_id,
        recorded_at=recorded.recorded_at + timedelta(seconds=1),
    )

    with pytest.raises(PurgeAuthorityError, match="conflicts"):
        authority.record_intent(conflicting)


def test_record_intent_rejects_a_non_intent(tmp_path: Path) -> None:
    authority = _authority(tmp_path)

    with pytest.raises(PurgeAuthorityError, match="PurgeIntent"):
        authority.record_intent("not-an-intent")  # type: ignore[arg-type]


def test_terminal_rejects_a_naive_timestamp(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    intent = _intent()
    authority.record_intent(intent)

    with pytest.raises(PurgeAuthorityError, match="timezone-aware"):
        authority.mark_terminal(
            intent,
            completed_at=datetime(2026, 11, 6, 12, 0),
        )


@pytest.mark.parametrize(
    "payload",
    [
        {
            "intent_id": "not-a-uuid",
            "organization_id": uuid.uuid4(),
            "recorded_at": NOW,
        },
        {
            "intent_id": uuid.uuid4(),
            "organization_id": "not-a-uuid",
            "recorded_at": NOW,
        },
        {
            "intent_id": uuid.uuid4(),
            "organization_id": uuid.uuid4(),
            "recorded_at": datetime(2026, 11, 6, 12, 0),
        },
        {
            "intent_id": uuid.uuid4(),
            "organization_id": uuid.uuid4(),
            "recorded_at": NOW,
            "schema_version": 2,
        },
        {
            "intent_id": uuid.uuid4(),
            "organization_id": uuid.uuid4(),
            "recorded_at": NOW,
            "schema_version": True,
        },
    ],
)
def test_intent_validation_rejects_wrong_shapes(payload: dict[str, object]) -> None:
    with pytest.raises(PurgeAuthorityError):
        PurgeIntent(**payload)  # type: ignore[arg-type]


def test_existing_empty_journal_is_not_reinitialized(tmp_path: Path) -> None:
    authority = _authority(tmp_path, create_store=False)
    intent = _intent()
    journal = _journal(authority.directory, intent.organization_id)
    journal.parent.mkdir(parents=True)
    journal.write_text("", encoding="utf-8")

    with pytest.raises(PurgeAuthorityError, match="empty"):
        authority.record_intent(intent)
    assert journal.read_text(encoding="utf-8") == ""
    with pytest.raises(PurgeAuthorityError, match="empty"):
        authority.read_pending()


def test_unreadable_directory_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    authority = _authority(tmp_path, create_store=False)
    authority.directory.mkdir(parents=True)

    def fail_scandir(_path: object) -> object:
        raise PermissionError("permission denied")

    monkeypatch.setattr(_purge_authority_journal.os, "scandir", fail_scandir)

    with pytest.raises(
        PurgeAuthorityError,
        match="Could not read durable purge-authority directory",
    ):
        authority.read_pending()
    with pytest.raises(
        PurgeAuthorityError,
        match="Could not read durable purge-authority directory",
    ):
        authority.read_terminal()


def test_missing_directory_reads_empty(tmp_path: Path) -> None:
    authority = _authority(tmp_path, create_store=False)

    assert authority.read_pending() == ()
    assert authority.read_terminal() == ()
    assert authority.read_legacy_terminal() == ()


def test_unavailable_directory_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path, create_store=False)
    authority.directory.parent.mkdir(parents=True, exist_ok=True)
    authority.directory.write_text("not a directory", encoding="utf-8")

    with pytest.raises(PurgeAuthorityError, match="not a directory"):
        authority.read_pending()
    with pytest.raises(PurgeAuthorityError):
        authority.record_intent(_intent())


def test_corrupt_journal_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    _write_journal(
        _journal(authority.directory, organization_id),
        [_header(organization_id), "not-json"],
    )

    with pytest.raises(PurgeAuthorityError, match="unreadable or malformed"):
        authority.read_pending()


def test_truncated_journal_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    journal = _journal(authority.directory, organization_id)
    journal.parent.mkdir(parents=True, exist_ok=True)
    journal.write_text(
        _header(organization_id) + "\n" + '{"event": "intent"',
        encoding="utf-8",
    )

    with pytest.raises(PurgeAuthorityError, match="truncated"):
        authority.read_pending()


def test_empty_journal_fails_closed_on_read(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    journal = _journal(authority.directory, uuid.uuid4())
    journal.parent.mkdir(parents=True, exist_ok=True)
    journal.write_text("", encoding="utf-8")

    with pytest.raises(PurgeAuthorityError, match="empty"):
        authority.read_pending()


def test_wrong_header_organization_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    other_organization_id = uuid.uuid4()
    _write_journal(
        _journal(authority.directory, organization_id),
        [_header(other_organization_id)],
    )

    with pytest.raises(PurgeAuthorityError, match="names organization"):
        authority.read_pending()


def test_unknown_event_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    _write_journal(
        _journal(authority.directory, organization_id),
        [_header(organization_id), json.dumps({"event": "other"})],
    )

    with pytest.raises(PurgeAuthorityError, match="unknown event"):
        authority.read_pending()


def test_extra_event_keys_fail_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    _write_journal(
        _journal(authority.directory, organization_id),
        [
            _header(organization_id),
            json.dumps(
                {
                    "event": "intent",
                    "intent_id": str(uuid.uuid4()),
                    "organization_id": str(organization_id),
                    "recorded_at": NOW.isoformat(),
                    "extra": 1,
                }
            ),
        ],
    )

    with pytest.raises(PurgeAuthorityError, match="keys must be exactly"):
        authority.read_pending()


def test_terminal_for_unrecorded_intent_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    _write_journal(
        _journal(authority.directory, organization_id),
        [
            _header(organization_id),
            json.dumps(
                {
                    "event": "terminal",
                    "intent_id": str(uuid.uuid4()),
                    "organization_id": str(organization_id),
                    "completed_at": NOW.isoformat(),
                }
            ),
        ],
    )

    with pytest.raises(PurgeAuthorityError, match="unrecorded intent"):
        authority.read_pending()


def test_conflicting_duplicate_intent_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    intent_id = uuid.uuid4()
    _write_journal(
        _journal(authority.directory, organization_id),
        [
            _header(organization_id),
            json.dumps(
                {
                    "event": "intent",
                    "intent_id": str(intent_id),
                    "organization_id": str(organization_id),
                    "recorded_at": NOW.isoformat(),
                }
            ),
            json.dumps(
                {
                    "event": "intent",
                    "intent_id": str(intent_id),
                    "organization_id": str(organization_id),
                    "recorded_at": (NOW + timedelta(seconds=1)).isoformat(),
                }
            ),
        ],
    )

    with pytest.raises(PurgeAuthorityError, match="different content"):
        authority.read_pending()


def test_identical_duplicate_intent_is_ignored(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    intent_id = uuid.uuid4()
    line = json.dumps(
        {
            "event": "intent",
            "intent_id": str(intent_id),
            "organization_id": str(organization_id),
            "recorded_at": NOW.isoformat(),
        }
    )
    _write_journal(
        _journal(authority.directory, organization_id),
        [_header(organization_id), line, line],
    )

    states = authority.read_pending()
    assert len(states) == 1
    assert states[0].intent.intent_id == intent_id


def test_conflicting_duplicate_terminal_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    intent_id = uuid.uuid4()
    terminal = {
        "event": "terminal",
        "intent_id": str(intent_id),
        "organization_id": str(organization_id),
    }
    _write_journal(
        _journal(authority.directory, organization_id),
        [
            _header(organization_id),
            json.dumps(
                {
                    "event": "intent",
                    "intent_id": str(intent_id),
                    "organization_id": str(organization_id),
                    "recorded_at": NOW.isoformat(),
                }
            ),
            json.dumps({**terminal, "completed_at": NOW.isoformat()}),
            json.dumps(
                {
                    **terminal,
                    "completed_at": (NOW + timedelta(seconds=1)).isoformat(),
                }
            ),
        ],
    )

    with pytest.raises(PurgeAuthorityError, match="different content"):
        authority.read_terminal()


def test_symlinked_journal_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    authority.directory.mkdir(parents=True, exist_ok=True)
    real = authority.directory / "real.jsonl"
    real.write_text(_header(organization_id) + "\n", encoding="utf-8")
    _journal(authority.directory, organization_id).symlink_to(real)

    with pytest.raises(PurgeAuthorityError, match="unreadable"):
        authority.read_pending()


def test_symlinked_directory_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path, create_store=False)
    real_directory = tmp_path / "real"
    real_directory.mkdir()
    authority.directory.parent.mkdir(parents=True, exist_ok=True)
    authority.directory.symlink_to(real_directory)

    with pytest.raises(PurgeAuthorityError, match="not a directory"):
        authority.read_pending()
    with pytest.raises(PurgeAuthorityError, match="not a directory"):
        authority.record_intent(_intent())


def test_journal_that_is_a_directory_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    journal = _journal(authority.directory, uuid.uuid4())
    journal.mkdir(parents=True)

    with pytest.raises(PurgeAuthorityError, match="regular file"):
        authority.read_pending()


def test_legacy_records_are_read_as_terminal_history(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    record = purge_records.PurgeRecord(
        organization_id=uuid.uuid4(),
        purged_at=NOW,
    )
    write = purge_records.write_canonical_purge_record(
        record,
        directory=authority.legacy_directory,
    )
    purge_records.commit_purge_record(write)
    before = write.path.read_bytes()

    states = authority.read_legacy_terminal()

    assert len(states) == 1
    state = states[0]
    assert state.legacy is True
    assert state.is_terminal
    assert state.intent.organization_id == record.organization_id
    assert state.terminal is not None
    assert state.terminal.completed_at == record.purged_at
    assert authority.read_pending() == ()
    assert authority.read_terminal() == ()
    assert write.path.read_bytes() == before


def test_effects_completion_is_append_only_and_idempotent(
    tmp_path: Path,
) -> None:
    authority = _authority(tmp_path)
    intent = _intent()
    authority.record_intent(intent)
    authority.mark_terminal(intent, completed_at=NOW)

    state = authority.mark_effects_complete(
        intent,
        completed_at=NOW + timedelta(seconds=1),
    )

    assert state.has_effects_terminal
    assert state.effects is not None
    assert state.effects.completed_at == NOW + timedelta(seconds=1)
    assert authority.read_terminal()[0].effects == state.effects
    repeated = authority.mark_effects_complete(
        intent,
        completed_at=NOW + timedelta(seconds=1),
    )
    assert repeated.effects == state.effects
    with pytest.raises(PurgeAuthorityError, match="different"):
        authority.mark_effects_complete(
            intent,
            completed_at=NOW + timedelta(seconds=2),
        )


def test_effects_completion_requires_a_recorded_intent(tmp_path: Path) -> None:
    authority = _authority(tmp_path)

    with pytest.raises(PurgeAuthorityError, match="not recorded"):
        authority.mark_effects_complete(
            _intent(),
            completed_at=NOW,
        )


def test_legacy_provisional_records_are_read_as_unreconciled(
    tmp_path: Path,
) -> None:
    authority = _authority(tmp_path)
    record = purge_records.PurgeRecord(
        organization_id=uuid.uuid4(),
        purged_at=NOW,
    )
    write = purge_records.write_canonical_purge_record(
        record,
        directory=authority.legacy_directory,
    )

    states = authority.read_legacy_provisional()

    assert len(states) == 1
    state = states[0]
    assert state.legacy is True
    assert state.is_pending
    assert state.intent.organization_id == record.organization_id
    assert state.intent.recorded_at == record.purged_at
    assert state.terminal is None
    assert authority.read_legacy_terminal() == ()
    assert authority.read_pending() == ()
    assert write.path.exists()


def test_legacy_corruption_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    authority.legacy_directory.mkdir(parents=True)
    (authority.legacy_directory / f"{uuid.uuid4()}.json").write_text(
        "{not json",
        encoding="utf-8",
    )

    with pytest.raises(PurgeAuthorityError, match="legacy purge records"):
        authority.read_legacy_terminal()


def test_port_protocol_conformance(tmp_path: Path) -> None:
    authority = _authority(tmp_path)

    assert isinstance(authority, PurgeAuthorityPort)
    for name in (
        "record_intent",
        "mark_terminal",
        "mark_effects_complete",
        "read_pending",
        "read_terminal",
        "read_legacy_terminal",
        "read_legacy_provisional",
    ):
        assert callable(getattr(authority, name))


def test_missing_store_refuses_to_recreate_the_journal(tmp_path: Path) -> None:
    authority = _authority(tmp_path, create_store=False)
    intent = _intent()

    with pytest.raises(PurgeAuthorityError, match="store is missing"):
        authority.record_intent(intent)

    assert not authority.directory.exists()
    assert not _journal(authority.directory, intent.organization_id).exists()


def test_journal_write_hardens_an_existing_store(tmp_path: Path) -> None:
    authority = _authority(tmp_path, create_store=False)
    authority.directory.mkdir(parents=True)
    os.chmod(authority.directory, 0o777)

    authority.record_intent(_intent())

    assert stat.S_IMODE(authority.directory.stat().st_mode) == 0o700


def test_journal_directory_override_relocates_only_the_journal(
    tmp_path: Path,
) -> None:
    journal_directory = tmp_path / "volume" / "purge-authority"
    journal_directory.mkdir(parents=True)
    authority = FilesystemPurgeAuthority(
        base_dir=tmp_path,
        journal_directory=journal_directory,
    )
    intent = _intent()

    authority.record_intent(intent)

    assert _journal(journal_directory, intent.organization_id).exists()
    assert authority.legacy_directory == (
        tmp_path / ".quickscale" / "backups" / "purge-records"
    )


def test_empty_journal_directory_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(PurgeAuthorityError, match="journal_directory"):
        FilesystemPurgeAuthority(base_dir=tmp_path, journal_directory="  ")


def test_short_writes_are_completed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    authority = _authority(tmp_path)
    intent = _intent()
    real_write = os.write

    def short_write(descriptor: int, payload: bytes) -> int:
        return real_write(descriptor, payload[:1])

    monkeypatch.setattr(_purge_authority_journal.os, "write", short_write)

    authority.record_intent(intent)

    assert authority.read_pending() == (PurgeIntentState(intent=intent),)


def test_failed_write_leaves_a_fail_closed_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    authority = _authority(tmp_path)
    intent = _intent()

    def fail_write(_descriptor: int, _payload: bytes) -> int:
        raise OSError("disk full")

    monkeypatch.setattr(_purge_authority_journal.os, "write", fail_write)

    with pytest.raises(PurgeAuthorityError, match="Could not create"):
        authority.record_intent(intent)
    assert authority.read_pending() == ()
    assert not _journal(authority.directory, intent.organization_id).exists()


def test_interrupted_append_keeps_the_previous_complete_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    authority = _authority(tmp_path)
    intent = _intent()
    authority.record_intent(intent)
    journal = _journal(authority.directory, intent.organization_id)
    before = journal.read_bytes()
    real_write = os.write
    event_writes = 0

    def fail_during_terminal_event(descriptor: int, payload: bytes) -> int:
        nonlocal event_writes
        data = bytes(payload)
        if b'"event": "terminal"' in data:
            event_writes += 1
            if event_writes == 1:
                return real_write(descriptor, data[:10])
            raise OSError("disk full")
        return real_write(descriptor, data)

    monkeypatch.setattr(
        _purge_authority_journal.os,
        "write",
        fail_during_terminal_event,
    )

    with pytest.raises(PurgeAuthorityError, match="Could not append"):
        authority.mark_terminal(intent, completed_at=NOW)

    assert journal.read_bytes() == before
    assert authority.read_pending() == (PurgeIntentState(intent=intent),)
    assert authority.read_terminal() == ()


def test_terminal_is_visible_after_a_failed_directory_fsync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    authority = _authority(tmp_path)
    intent = _intent()
    authority.record_intent(intent)
    real_fsync = _purge_authority_journal._fsync_directory

    def fail_authority_directory(directory: Path) -> None:
        if Path(directory) == authority.directory:
            raise OSError("directory fsync failed")
        real_fsync(directory)

    monkeypatch.setattr(
        _purge_authority_journal,
        "_fsync_directory",
        fail_authority_directory,
    )

    with pytest.raises(PurgeAuthorityError, match="Could not persist"):
        authority.mark_terminal(intent, completed_at=NOW)

    terminal = authority.read_terminal()
    assert len(terminal) == 1
    assert terminal[0].terminal is not None
    assert terminal[0].terminal.completed_at == NOW
    assert authority.read_pending() == ()

    monkeypatch.undo()
    assert authority.mark_terminal(intent, completed_at=NOW) == terminal[0]


def test_concurrent_writers_cannot_erase_acknowledged_events(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    first = _intent(organization_id=organization_id)
    second = _intent(organization_id=organization_id)
    third = _intent(organization_id=organization_id)
    authority.record_intent(first)

    real_replace = os.replace
    slow_started = threading.Event()
    fast_started = threading.Event()
    release_slow = threading.Event()

    def slow_replace(source: Path, target: Path) -> None:
        if threading.current_thread().name == "slow-writer":
            slow_started.set()
            assert release_slow.wait(timeout=5)
        real_replace(source, target)

    monkeypatch.setattr(_purge_authority_journal.os, "replace", slow_replace)

    results: dict[str, PurgeIntentState] = {}

    def slow_writer() -> None:
        results["slow"] = authority.record_intent(second)

    def fast_writer() -> None:
        fast_started.set()
        results["fast"] = authority.record_intent(third)

    slow = threading.Thread(target=slow_writer, name="slow-writer")
    fast = threading.Thread(target=fast_writer, name="fast-writer")
    slow.start()
    assert slow_started.wait(timeout=5)
    fast.start()
    assert fast_started.wait(timeout=5)
    release_slow.set()
    slow.join(timeout=5)
    fast.join(timeout=5)

    assert not slow.is_alive()
    assert not fast.is_alive()
    assert results["slow"].intent == second
    assert results["fast"].intent == third
    assert {state.intent.intent_id for state in authority.read_pending()} == {
        first.intent_id,
        second.intent_id,
        third.intent_id,
    }


def test_facade_exposes_the_purge_authority_surface() -> None:
    from quickscale_core import runtime

    assert runtime.PURGE_AUTHORITY_SCHEMA_VERSION is PURGE_AUTHORITY_SCHEMA_VERSION
    assert runtime.FilesystemPurgeAuthority is FilesystemPurgeAuthority
    assert runtime.PurgeAuthorityError is PurgeAuthorityError
    assert runtime.PurgeAuthorityPort is PurgeAuthorityPort
    assert runtime.PurgeIntent is PurgeIntent
    assert runtime.PurgeIntentState is PurgeIntentState
    assert runtime.PurgeTerminal is PurgeTerminal
    assert runtime.get_purge_authority is get_purge_authority
    assert runtime.get_purge_authority_directory is get_purge_authority_directory
