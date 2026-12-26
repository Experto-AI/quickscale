"""The retired file purge journal fails closed on unusable input.

The reader is read-only and only called by the one-shot database import.  An
empty journal is unavailable authority, not an empty purge history, so it must
raise instead of reading as no events.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from quickscale_core import _purge_authority_journal as journal_module
from quickscale_core._purge_authority_files import _journal_organization_id
from quickscale_core._purge_authority_journal import (
    FilesystemPurgeAuthority,
    get_purge_authority,
    get_purge_authority_directory,
)
from quickscale_core._purge_authority_types import PurgeAuthorityError
from quickscale_core.purge_records import PurgeRecord, PurgeRecordError

_ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
_OTHER_ORG = uuid.UUID("22222222-2222-4222-8222-222222222222")
_INTENT = uuid.UUID("33333333-3333-4333-8333-333333333333")
_INTENT_LATER = uuid.UUID("44444444-4444-4444-8444-444444444444")
_RECORDED_AT = "2026-01-01T00:00:00+00:00"
_COMPLETED_AT = "2026-01-02T00:00:00+00:00"


def _event(payload: dict[str, Any]) -> str:
    return json.dumps(payload)


def _header(
    organization_id: uuid.UUID = _ORG,
    *,
    schema_version: Any = 1,
    event: str = "stream",
) -> str:
    return _event(
        {
            "event": event,
            "organization_id": str(organization_id),
            "schema_version": schema_version,
        }
    )


def _intent(
    intent_id: uuid.UUID = _INTENT,
    *,
    organization_id: uuid.UUID = _ORG,
    recorded_at: str = _RECORDED_AT,
) -> str:
    return _event(
        {
            "event": "intent",
            "intent_id": str(intent_id),
            "organization_id": str(organization_id),
            "recorded_at": recorded_at,
        }
    )


def _terminal(
    intent_id: uuid.UUID = _INTENT,
    *,
    organization_id: uuid.UUID = _ORG,
    completed_at: str = _COMPLETED_AT,
) -> str:
    return _event(
        {
            "event": "terminal",
            "intent_id": str(intent_id),
            "organization_id": str(organization_id),
            "completed_at": completed_at,
        }
    )


def _effects(
    intent_id: uuid.UUID = _INTENT,
    *,
    organization_id: uuid.UUID = _ORG,
    completed_at: str = _COMPLETED_AT,
) -> str:
    return _event(
        {
            "event": "effects",
            "intent_id": str(intent_id),
            "organization_id": str(organization_id),
            "completed_at": completed_at,
        }
    )


def _authority(
    tmp_path: Path, lines: list[str], *, trailing_newline: bool = True
) -> FilesystemPurgeAuthority:
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir(parents=True, exist_ok=True)
    content = "\n".join(lines) + ("\n" if trailing_newline else "")
    (journal_dir / f"{_ORG}.jsonl").write_text(content, encoding="utf-8")
    return FilesystemPurgeAuthority(base_dir=tmp_path, journal_directory=journal_dir)


def test_empty_journal_raises_instead_of_reading_as_no_events(
    tmp_path: Path,
) -> None:
    """An empty journal is a refusal, not an empty history."""
    (tmp_path / "organization.jsonl").write_text("", encoding="utf-8")
    authority = FilesystemPurgeAuthority(
        base_dir=tmp_path,
        journal_directory=tmp_path,
    )

    with pytest.raises(PurgeAuthorityError, match="is empty"):
        authority.read_pending()


def test_pending_intent_reads_through_the_reader(tmp_path: Path) -> None:
    authority = _authority(tmp_path, [_header(), _intent()])

    pending = authority.read_pending()

    assert len(pending) == 1
    assert pending[0].intent.intent_id == _INTENT
    assert pending[0].intent.organization_id == _ORG
    assert pending[0].terminal is None
    assert authority.read_terminal() == ()


def test_terminal_and_effects_fold_with_identical_repeats_tolerated(
    tmp_path: Path,
) -> None:
    authority = _authority(
        tmp_path,
        [
            _header(),
            _intent(),
            _intent(),
            _terminal(),
            _terminal(),
            _effects(),
            _effects(),
        ],
    )

    terminal = authority.read_terminal()

    assert len(terminal) == 1
    assert terminal[0].terminal is not None
    assert terminal[0].effects is not None
    assert terminal[0].has_effects_terminal is True
    assert authority.read_pending() == ()


def test_states_are_sorted_by_recorded_at(tmp_path: Path) -> None:
    authority = _authority(
        tmp_path,
        [
            _header(),
            _intent(_INTENT_LATER, recorded_at="2026-02-01T00:00:00+00:00"),
            _intent(),
        ],
    )

    pending = authority.read_pending()

    assert [state.intent.intent_id for state in pending] == [_INTENT, _INTENT_LATER]


@pytest.mark.parametrize(
    "header_line",
    [
        _header(event="intent"),
        _header(schema_version=True),
        _header(schema_version="1"),
        _header(schema_version=2),
        _header(organization_id=_OTHER_ORG),
    ],
)
def test_unusable_header_fails_closed(tmp_path: Path, header_line: str) -> None:
    authority = _authority(tmp_path, [header_line, _intent()])

    with pytest.raises(PurgeAuthorityError):
        authority.read_pending()


def test_header_with_wrong_keys_fails_closed(tmp_path: Path) -> None:
    payload = json.loads(_header())
    payload["extra"] = 1
    authority = _authority(tmp_path, [_event(payload), _intent()])

    with pytest.raises(PurgeAuthorityError, match="keys must be exactly"):
        authority.read_pending()


@pytest.mark.parametrize("bad_line", ["not json", "[1, 2]"])
def test_malformed_event_lines_fail_closed(tmp_path: Path, bad_line: str) -> None:
    authority = _authority(tmp_path, [_header(), bad_line])

    with pytest.raises(PurgeAuthorityError):
        authority.read_pending()


def test_unknown_event_type_fails_closed(tmp_path: Path) -> None:
    unknown = _event(
        {
            "event": "mystery",
            "intent_id": str(_INTENT),
            "organization_id": str(_ORG),
            "recorded_at": _RECORDED_AT,
        }
    )
    authority = _authority(tmp_path, [_header(), unknown])

    with pytest.raises(PurgeAuthorityError, match="unknown event"):
        authority.read_pending()


def test_intent_for_another_organization_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path, [_header(), _intent(organization_id=_OTHER_ORG)])

    with pytest.raises(PurgeAuthorityError, match="names organization"):
        authority.read_pending()


def test_intent_with_unusable_id_or_timestamp_fails_closed(tmp_path: Path) -> None:
    bad_id = _authority(
        tmp_path / "bad-id",
        [
            _header(),
            _event(
                {
                    "event": "intent",
                    "intent_id": "not-a-uuid",
                    "organization_id": str(_ORG),
                    "recorded_at": _RECORDED_AT,
                }
            ),
        ],
    )
    with pytest.raises(PurgeAuthorityError, match="intent_id is not a UUID"):
        bad_id.read_pending()

    naive = _authority(
        tmp_path / "naive",
        [_header(), _intent(recorded_at="2026-01-01T00:00:00")],
    )
    with pytest.raises(PurgeAuthorityError, match="timezone-aware"):
        naive.read_pending()


def test_repeated_intent_with_different_content_fails_closed(tmp_path: Path) -> None:
    authority = _authority(
        tmp_path,
        [_header(), _intent(), _intent(recorded_at="2026-03-01T00:00:00+00:00")],
    )

    with pytest.raises(PurgeAuthorityError, match="repeats intent"):
        authority.read_pending()


def test_terminal_for_unrecorded_intent_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path, [_header(), _terminal()])

    with pytest.raises(PurgeAuthorityError, match="unrecorded intent"):
        authority.read_pending()


def test_repeated_terminal_with_different_content_fails_closed(tmp_path: Path) -> None:
    authority = _authority(
        tmp_path,
        [
            _header(),
            _intent(),
            _terminal(),
            _terminal(completed_at="2026-04-01T00:00:00+00:00"),
        ],
    )

    with pytest.raises(PurgeAuthorityError, match="repeats the terminal outcome"):
        authority.read_pending()


def test_terminal_for_another_organization_fails_closed(tmp_path: Path) -> None:
    authority = _authority(
        tmp_path,
        [_header(), _intent(), _terminal(organization_id=_OTHER_ORG)],
    )

    with pytest.raises(PurgeAuthorityError, match="names organization"):
        authority.read_pending()


def test_effects_for_unrecorded_intent_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path, [_header(), _effects()])

    with pytest.raises(PurgeAuthorityError, match="unrecorded intent"):
        authority.read_pending()


def test_repeated_effects_with_different_content_fails_closed(tmp_path: Path) -> None:
    authority = _authority(
        tmp_path,
        [
            _header(),
            _intent(),
            _effects(),
            _effects(completed_at="2026-04-01T00:00:00+00:00"),
        ],
    )

    with pytest.raises(PurgeAuthorityError, match="repeats the effects completion"):
        authority.read_pending()


def test_journal_file_name_must_name_its_organization(tmp_path: Path) -> None:
    assert _journal_organization_id(tmp_path / f"{_ORG}.jsonl") == _ORG

    with pytest.raises(PurgeAuthorityError, match="no .jsonl suffix"):
        _journal_organization_id(tmp_path / f"{_ORG}.json")

    with pytest.raises(PurgeAuthorityError, match="not named for an organization UUID"):
        _journal_organization_id(tmp_path / "organization.jsonl")


def test_truncated_journal_fails_closed(tmp_path: Path) -> None:
    authority = _authority(tmp_path, [_header(), _intent()], trailing_newline=False)

    with pytest.raises(PurgeAuthorityError, match="is truncated"):
        authority.read_pending()


def test_missing_journal_directory_reads_as_no_journals(tmp_path: Path) -> None:
    authority = FilesystemPurgeAuthority(
        base_dir=tmp_path,
        journal_directory=tmp_path / "absent",
    )

    assert authority.read_pending() == ()
    assert authority.read_terminal() == ()


def test_journal_directory_must_be_a_directory(tmp_path: Path) -> None:
    not_a_dir = tmp_path / "file"
    not_a_dir.write_text("x", encoding="utf-8")
    authority = FilesystemPurgeAuthority(base_dir=tmp_path, journal_directory=not_a_dir)

    with pytest.raises(PurgeAuthorityError, match="is not a directory"):
        authority.read_pending()


def test_journal_entry_must_be_a_regular_file(tmp_path: Path) -> None:
    journal_dir = tmp_path / "journal"
    (journal_dir / f"{_ORG}.jsonl").mkdir(parents=True)
    authority = FilesystemPurgeAuthority(
        base_dir=tmp_path, journal_directory=journal_dir
    )

    with pytest.raises(PurgeAuthorityError, match="must be a regular file"):
        authority.read_pending()


def test_missing_journal_file_is_unavailable_authority(tmp_path: Path) -> None:
    authority = FilesystemPurgeAuthority(base_dir=tmp_path, journal_directory=tmp_path)

    with pytest.raises(PurgeAuthorityError, match="is missing"):
        authority._read_journal_content(tmp_path / f"{_ORG}.jsonl")


def test_directory_and_factory_helpers(tmp_path: Path) -> None:
    with pytest.raises(PurgeAuthorityError, match="base_dir must not be empty"):
        get_purge_authority_directory("  ")

    authority = get_purge_authority(tmp_path)
    assert authority.directory == get_purge_authority_directory(tmp_path)
    assert authority.legacy_directory.name == "purge-records" or (
        authority.legacy_directory.exists() is False
    )

    with pytest.raises(PurgeAuthorityError, match="legacy_directory must not be empty"):
        FilesystemPurgeAuthority(base_dir=tmp_path, legacy_directory=" ")
    with pytest.raises(
        PurgeAuthorityError, match="journal_directory must not be empty"
    ):
        FilesystemPurgeAuthority(base_dir=tmp_path, journal_directory="")


def test_unreadable_directory_stat_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir()
    authority = FilesystemPurgeAuthority(
        base_dir=tmp_path, journal_directory=journal_dir
    )

    def deny_stat(*args: Any, **kwargs: Any) -> Any:
        raise PermissionError("denied")

    monkeypatch.setattr(journal_module.os, "stat", deny_stat)
    with pytest.raises(PurgeAuthorityError, match="Could not read durable"):
        authority.read_pending()


def test_unreadable_directory_listing_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir()
    authority = FilesystemPurgeAuthority(
        base_dir=tmp_path, journal_directory=journal_dir
    )

    def deny_scandir(*args: Any, **kwargs: Any) -> Any:
        raise PermissionError("denied")

    monkeypatch.setattr(journal_module.os, "scandir", deny_scandir)
    with pytest.raises(PurgeAuthorityError, match="Could not read durable"):
        authority.read_pending()


def _record() -> PurgeRecord:
    return PurgeRecord(
        organization_id=_ORG,
        purged_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
    )


def test_legacy_terminal_records_read_as_terminal_states(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        journal_module, "read_purge_records", lambda **kwargs: (_record(),)
    )
    authority = FilesystemPurgeAuthority(base_dir=tmp_path)

    states = authority.read_legacy_terminal()

    assert len(states) == 1
    assert states[0].legacy is True
    assert states[0].is_terminal is True
    assert states[0].intent.organization_id == _ORG


def test_legacy_terminal_read_failure_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(**kwargs: Any) -> Any:
        raise PurgeRecordError("legacy unreadable")

    monkeypatch.setattr(journal_module, "read_purge_records", broken)
    authority = FilesystemPurgeAuthority(base_dir=tmp_path)

    with pytest.raises(
        PurgeAuthorityError, match="Could not read legacy purge records"
    ):
        authority.read_legacy_terminal()


def test_legacy_provisional_records_read_as_pending_states(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        journal_module,
        "read_provisional_purge_records",
        lambda **kwargs: (_record(),),
    )
    authority = FilesystemPurgeAuthority(base_dir=tmp_path)

    states = authority.read_legacy_provisional()

    assert len(states) == 1
    assert states[0].legacy is True
    assert states[0].is_pending is True
    assert states[0].terminal is None


def test_legacy_provisional_read_failure_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(**kwargs: Any) -> Any:
        raise PurgeRecordError("legacy unreadable")

    monkeypatch.setattr(journal_module, "read_provisional_purge_records", broken)
    authority = FilesystemPurgeAuthority(base_dir=tmp_path)

    with pytest.raises(PurgeAuthorityError, match="provisional legacy purge records"):
        authority.read_legacy_provisional()
