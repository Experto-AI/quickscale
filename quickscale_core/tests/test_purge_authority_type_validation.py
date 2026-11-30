"""Validation tests for the retired purge-journal record types."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

import quickscale_core._purge_authority_types as types_
from quickscale_core._purge_authority_types import (
    PURGE_AUTHORITY_SCHEMA_VERSION,
    PurgeAuthorityError,
    PurgeEffects,
    PurgeIntent,
    PurgeIntentState,
    PurgeTerminal,
)

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)
NAIVE = datetime(2026, 11, 17, 12, 0)  # noqa: DTZ001 - deliberately naive


def _intent(**overrides: object) -> PurgeIntent:
    values: dict[str, object] = {
        "intent_id": uuid.uuid4(),
        "organization_id": uuid.uuid4(),
        "recorded_at": NOW,
    }
    values.update(overrides)
    return PurgeIntent(**values)  # type: ignore[arg-type]


def _terminal(**overrides: object) -> PurgeTerminal:
    values: dict[str, object] = {
        "intent_id": uuid.uuid4(),
        "organization_id": uuid.uuid4(),
        "completed_at": NOW,
    }
    values.update(overrides)
    return PurgeTerminal(**values)  # type: ignore[arg-type]


def _effects(**overrides: object) -> PurgeEffects:
    values: dict[str, object] = {
        "intent_id": uuid.uuid4(),
        "organization_id": uuid.uuid4(),
        "completed_at": NOW,
    }
    values.update(overrides)
    return PurgeEffects(**values)  # type: ignore[arg-type]


def test_require_uuid_refuses_a_non_uuid() -> None:
    with pytest.raises(PurgeAuthorityError, match="value must be a UUID"):
        types_._require_uuid("not-a-uuid", label="value")


def test_require_aware_datetime_refuses_non_datetimes_and_naive_values() -> None:
    with pytest.raises(PurgeAuthorityError, match="value must be a datetime"):
        types_._require_aware_datetime("2026-11-17", label="value")
    with pytest.raises(PurgeAuthorityError, match="value must be timezone-aware"):
        types_._require_aware_datetime(NAIVE, label="value")


def test_timestamp_text_normalizes_to_utc() -> None:
    value = datetime(2026, 11, 17, 13, 0, tzinfo=timezone.utc)

    assert types_._timestamp_text(value) == "2026-11-17T13:00:00+00:00"


def test_parse_uuid_requires_a_string_and_a_uuid_value() -> None:
    path = Path("journal.jsonl")
    with pytest.raises(PurgeAuthorityError, match="must be a string"):
        types_._parse_uuid(42, label="intent_id", path=path, line=3)
    with pytest.raises(PurgeAuthorityError, match="is not a UUID"):
        types_._parse_uuid("not-a-uuid", label="intent_id", path=path, line=3)

    value = uuid.uuid4()
    assert types_._parse_uuid(str(value), label="intent_id", path=path, line=3) == value


def test_parse_timestamp_requires_an_aware_iso_value() -> None:
    path = Path("journal.jsonl")
    with pytest.raises(PurgeAuthorityError, match="must be an ISO-8601 string"):
        types_._parse_timestamp(42, label="recorded_at", path=path, line=4)
    with pytest.raises(PurgeAuthorityError, match="is not an ISO-8601 timestamp"):
        types_._parse_timestamp("not-a-time", label="recorded_at", path=path, line=4)
    with pytest.raises(PurgeAuthorityError, match="must be timezone-aware"):
        types_._parse_timestamp(
            "2026-11-17T12:00:00", label="recorded_at", path=path, line=4
        )

    assert (
        types_._parse_timestamp(
            "2026-11-17T12:00:00+00:00", label="recorded_at", path=path, line=4
        )
        == NOW
    )


def test_purge_intent_refuses_malformed_fields() -> None:
    with pytest.raises(PurgeAuthorityError, match="intent_id must be a UUID"):
        _intent(intent_id="not-a-uuid")
    with pytest.raises(PurgeAuthorityError, match="organization_id must be a UUID"):
        _intent(organization_id="not-a-uuid")
    with pytest.raises(PurgeAuthorityError, match="recorded_at must be timezone-aware"):
        _intent(recorded_at=NAIVE)
    with pytest.raises(PurgeAuthorityError, match="schema_version must be an integer"):
        _intent(schema_version=True)
    with pytest.raises(PurgeAuthorityError, match="Unsupported purge-authority schema"):
        _intent(schema_version=2)


def test_purge_intent_payload_names_its_event() -> None:
    intent = _intent()

    payload = intent.to_dict()

    assert payload["event"] == "intent"
    assert payload["intent_id"] == str(intent.intent_id)
    assert payload["organization_id"] == str(intent.organization_id)
    assert payload["recorded_at"] == "2026-11-17T12:00:00+00:00"


def test_purge_terminal_validates_its_fields_and_payload() -> None:
    with pytest.raises(PurgeAuthorityError, match="intent_id must be a UUID"):
        _terminal(intent_id="not-a-uuid")
    with pytest.raises(PurgeAuthorityError, match="organization_id must be a UUID"):
        _terminal(organization_id="not-a-uuid")
    with pytest.raises(
        PurgeAuthorityError, match="completed_at must be timezone-aware"
    ):
        _terminal(completed_at=NAIVE)

    terminal = _terminal()
    payload = terminal.to_dict()

    assert payload["event"] == "terminal"
    assert payload["completed_at"] == "2026-11-17T12:00:00+00:00"


def test_purge_effects_validates_its_fields_and_payload() -> None:
    with pytest.raises(PurgeAuthorityError, match="intent_id must be a UUID"):
        _effects(intent_id="not-a-uuid")
    with pytest.raises(PurgeAuthorityError, match="organization_id must be a UUID"):
        _effects(organization_id="not-a-uuid")
    with pytest.raises(
        PurgeAuthorityError, match="completed_at must be timezone-aware"
    ):
        _effects(completed_at=NAIVE)

    effects = _effects()
    payload = effects.to_dict()

    assert payload["event"] == "effects"
    assert payload["completed_at"] == "2026-11-17T12:00:00+00:00"


def test_intent_state_refuses_terminal_identity_mismatches() -> None:
    intent = _intent()
    with pytest.raises(PurgeAuthorityError, match="terminal intent_id does not match"):
        PurgeIntentState(
            intent=intent,
            terminal=_terminal(
                intent_id=uuid.uuid4(), organization_id=intent.organization_id
            ),
        )
    with pytest.raises(
        PurgeAuthorityError, match="terminal organization_id does not match"
    ):
        PurgeIntentState(
            intent=intent,
            terminal=_terminal(
                intent_id=intent.intent_id, organization_id=uuid.uuid4()
            ),
        )


def test_intent_state_refuses_effects_identity_mismatches() -> None:
    intent = _intent()
    with pytest.raises(PurgeAuthorityError, match="effects intent_id does not match"):
        PurgeIntentState(
            intent=intent,
            effects=_effects(
                intent_id=uuid.uuid4(), organization_id=intent.organization_id
            ),
        )
    with pytest.raises(
        PurgeAuthorityError, match="effects organization_id does not match"
    ):
        PurgeIntentState(
            intent=intent,
            effects=_effects(intent_id=intent.intent_id, organization_id=uuid.uuid4()),
        )


def test_intent_state_exposes_pending_terminal_and_effects_state() -> None:
    intent = _intent()
    pending = PurgeIntentState(intent=intent)

    assert pending.is_pending is True
    assert pending.is_terminal is False
    assert pending.has_effects_terminal is False

    terminal = _terminal(
        intent_id=intent.intent_id, organization_id=intent.organization_id
    )
    effects = _effects(
        intent_id=intent.intent_id, organization_id=intent.organization_id
    )
    complete = PurgeIntentState(intent=intent, terminal=terminal, effects=effects)

    assert complete.is_pending is False
    assert complete.is_terminal is True
    assert complete.has_effects_terminal is True
    assert complete.intent.schema_version == PURGE_AUTHORITY_SCHEMA_VERSION
