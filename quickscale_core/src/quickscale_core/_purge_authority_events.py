"""Event parsing and folding for the durable purge-authority journal.

The filesystem adapter delegates every journal read to these helpers.  They are
private to the authority package and depend only on the shared intent types.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path

from quickscale_core._purge_authority_types import (
    PURGE_AUTHORITY_SCHEMA_VERSION,
    PurgeAuthorityError,
    PurgeEffects,
    PurgeIntent,
    PurgeIntentState,
    PurgeTerminal,
    _EVENT_EFFECTS,
    _EVENT_INTENT,
    _EVENT_STREAM,
    _EVENT_TERMINAL,
    _parse_timestamp,
    _parse_uuid,
)
from quickscale_core.purge_records import PurgeRecord

_HEADER_KEYS = frozenset({"event", "organization_id", "schema_version"})
_INTENT_KEYS = frozenset({"event", "intent_id", "organization_id", "recorded_at"})
_TERMINAL_KEYS = frozenset({"event", "intent_id", "organization_id", "completed_at"})
_EFFECTS_KEYS = frozenset({"event", "intent_id", "organization_id", "completed_at"})


def _parse_header(
    raw_line: str,
    *,
    path: Path,
    line: int,
    expected_organization_id: uuid.UUID,
) -> None:
    header = _decode_event(raw_line, path=path, line=line)
    _require_exact_keys(header, _HEADER_KEYS, path=path, line=line)
    if header["event"] != _EVENT_STREAM:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} line {line} must be the "
            "stream header"
        )
    header_organization_id = _parse_uuid(
        header["organization_id"],
        label="organization_id",
        path=path,
        line=line,
    )
    _require_event_organization(
        header_organization_id,
        expected_organization_id=expected_organization_id,
        path=path,
        line=line,
    )
    _require_schema_version(header["schema_version"], path=path, line=line)


def _require_schema_version(value: object, *, path: Path, line: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} line {line} schema_version "
            f"must be an integer, got {type(value).__name__}"
        )
    if value != PURGE_AUTHORITY_SCHEMA_VERSION:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} uses unsupported schema "
            f"version {value!r}; expected {PURGE_AUTHORITY_SCHEMA_VERSION}"
        )


def _require_event_organization(
    organization_id: uuid.UUID,
    *,
    expected_organization_id: uuid.UUID,
    path: Path,
    line: int,
) -> None:
    if organization_id != expected_organization_id:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} line {line} names "
            f"organization {organization_id} but its file name names "
            f"{expected_organization_id}"
        )


def _fold_events(
    lines: list[str],
    *,
    path: Path,
    expected_organization_id: uuid.UUID,
) -> tuple[PurgeIntentState, ...]:
    intents: dict[uuid.UUID, PurgeIntent] = {}
    terminals: dict[uuid.UUID, PurgeTerminal] = {}
    effects: dict[uuid.UUID, PurgeEffects] = {}
    for line_number, raw_line in enumerate(lines, start=2):
        event = _decode_event(raw_line, path=path, line=line_number)
        event_type = event.get("event")
        if event_type == _EVENT_INTENT:
            _record_intent_event(
                event,
                path=path,
                line=line_number,
                expected_organization_id=expected_organization_id,
                intents=intents,
            )
        elif event_type == _EVENT_TERMINAL:
            _record_terminal_event(
                event,
                path=path,
                line=line_number,
                expected_organization_id=expected_organization_id,
                intents=intents,
                terminals=terminals,
            )
        elif event_type == _EVENT_EFFECTS:
            _record_effects_event(
                event,
                path=path,
                line=line_number,
                expected_organization_id=expected_organization_id,
                intents=intents,
                effects=effects,
            )
        else:
            raise PurgeAuthorityError(
                f"Durable purge-authority journal {path} line {line_number} has "
                f"unknown event {event_type!r}"
            )
    return tuple(
        sorted(
            (
                PurgeIntentState(
                    intent=intent,
                    terminal=terminals.get(intent_id),
                    effects=effects.get(intent_id),
                )
                for intent_id, intent in intents.items()
            ),
            key=_state_sort_key,
        )
    )


def _record_intent_event(
    event: dict[str, object],
    *,
    path: Path,
    line: int,
    expected_organization_id: uuid.UUID,
    intents: dict[uuid.UUID, PurgeIntent],
) -> None:
    _require_exact_keys(event, _INTENT_KEYS, path=path, line=line)
    intent = _parse_intent_event(
        event,
        path=path,
        line=line,
        expected_organization_id=expected_organization_id,
    )
    existing = intents.get(intent.intent_id)
    if existing is not None and existing != intent:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} line {line} repeats intent "
            f"{intent.intent_id} with different content"
        )
    intents.setdefault(intent.intent_id, intent)


def _parse_intent_event(
    event: dict[str, object],
    *,
    path: Path,
    line: int,
    expected_organization_id: uuid.UUID,
) -> PurgeIntent:
    intent_id = _parse_uuid(
        event["intent_id"],
        label="intent_id",
        path=path,
        line=line,
    )
    organization_id = _parse_uuid(
        event["organization_id"],
        label="organization_id",
        path=path,
        line=line,
    )
    _require_event_organization(
        organization_id,
        expected_organization_id=expected_organization_id,
        path=path,
        line=line,
    )
    return PurgeIntent(
        intent_id=intent_id,
        organization_id=organization_id,
        recorded_at=_parse_timestamp(
            event["recorded_at"],
            label="recorded_at",
            path=path,
            line=line,
        ),
    )


def _record_terminal_event(
    event: dict[str, object],
    *,
    path: Path,
    line: int,
    expected_organization_id: uuid.UUID,
    intents: dict[uuid.UUID, PurgeIntent],
    terminals: dict[uuid.UUID, PurgeTerminal],
) -> None:
    _require_exact_keys(event, _TERMINAL_KEYS, path=path, line=line)
    terminal = _parse_terminal_event(
        event,
        path=path,
        line=line,
        expected_organization_id=expected_organization_id,
    )
    if terminal.intent_id not in intents:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} line {line} records a "
            f"terminal outcome for unrecorded intent {terminal.intent_id}"
        )
    existing = terminals.get(terminal.intent_id)
    if existing is not None and existing != terminal:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} line {line} repeats the "
            f"terminal outcome for intent {terminal.intent_id} with different "
            "content"
        )
    terminals.setdefault(terminal.intent_id, terminal)


def _parse_terminal_event(
    event: dict[str, object],
    *,
    path: Path,
    line: int,
    expected_organization_id: uuid.UUID,
) -> PurgeTerminal:
    intent_id = _parse_uuid(
        event["intent_id"],
        label="intent_id",
        path=path,
        line=line,
    )
    organization_id = _parse_uuid(
        event["organization_id"],
        label="organization_id",
        path=path,
        line=line,
    )
    _require_event_organization(
        organization_id,
        expected_organization_id=expected_organization_id,
        path=path,
        line=line,
    )
    return PurgeTerminal(
        intent_id=intent_id,
        organization_id=organization_id,
        completed_at=_parse_timestamp(
            event["completed_at"],
            label="completed_at",
            path=path,
            line=line,
        ),
    )


def _record_effects_event(
    event: dict[str, object],
    *,
    path: Path,
    line: int,
    expected_organization_id: uuid.UUID,
    intents: dict[uuid.UUID, PurgeIntent],
    effects: dict[uuid.UUID, PurgeEffects],
) -> None:
    _require_exact_keys(event, _EFFECTS_KEYS, path=path, line=line)
    effects_terminal = _parse_effects_event(
        event,
        path=path,
        line=line,
        expected_organization_id=expected_organization_id,
    )
    if effects_terminal.intent_id not in intents:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} line {line} records "
            f"effects completion for unrecorded intent "
            f"{effects_terminal.intent_id}"
        )
    existing = effects.get(effects_terminal.intent_id)
    if existing is not None and existing != effects_terminal:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} line {line} repeats the "
            f"effects completion for intent {effects_terminal.intent_id} with "
            "different content"
        )
    effects.setdefault(effects_terminal.intent_id, effects_terminal)


def _parse_effects_event(
    event: dict[str, object],
    *,
    path: Path,
    line: int,
    expected_organization_id: uuid.UUID,
) -> PurgeEffects:
    intent_id = _parse_uuid(
        event["intent_id"],
        label="intent_id",
        path=path,
        line=line,
    )
    organization_id = _parse_uuid(
        event["organization_id"],
        label="organization_id",
        path=path,
        line=line,
    )
    _require_event_organization(
        organization_id,
        expected_organization_id=expected_organization_id,
        path=path,
        line=line,
    )
    return PurgeEffects(
        intent_id=intent_id,
        organization_id=organization_id,
        completed_at=_parse_timestamp(
            event["completed_at"],
            label="completed_at",
            path=path,
            line=line,
        ),
    )


def _decode_event(
    raw_line: str,
    *,
    path: Path,
    line: int,
) -> dict[str, object]:
    try:
        payload = json.loads(raw_line)
    except json.JSONDecodeError as exc:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} line {line} is "
            f"unreadable or malformed: {exc}"
        ) from exc
    if not isinstance(payload, dict):
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} line {line} must be a "
            f"JSON object, got {type(payload).__name__}"
        )
    return payload


def _require_exact_keys(
    payload: dict[str, object],
    expected: frozenset[str],
    *,
    path: Path,
    line: int,
) -> None:
    if set(payload) != expected:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} line {line} keys must "
            f"be exactly {sorted(expected)}, got {sorted(payload)}"
        )


def _encode_event(payload: dict[str, object]) -> bytes:
    return (json.dumps(payload, sort_keys=True) + "\n").encode("utf-8")


def _state_sort_key(state: PurgeIntentState) -> tuple[datetime, str]:
    return (state.intent.recorded_at, str(state.intent.intent_id))


def _find_intent(
    states: tuple[PurgeIntentState, ...],
    intent_id: uuid.UUID,
) -> PurgeIntentState | None:
    for state in states:
        if state.intent.intent_id == intent_id:
            return state
    return None


def _legacy_state(record: PurgeRecord) -> PurgeIntentState:
    intent_id = uuid.uuid5(
        uuid.NAMESPACE_URL,
        (
            "quickscale:legacy-purge-record:"
            f"{record.organization_id}:"
            f"{record.purged_at.isoformat()}"
        ),
    )
    return PurgeIntentState(
        intent=PurgeIntent(
            intent_id=intent_id,
            organization_id=record.organization_id,
            recorded_at=record.purged_at,
            schema_version=record.schema_version,
        ),
        terminal=PurgeTerminal(
            intent_id=intent_id,
            organization_id=record.organization_id,
            completed_at=record.purged_at,
        ),
        legacy=True,
    )


def _legacy_provisional_state(record: PurgeRecord) -> PurgeIntentState:
    """Return one uncommitted v1 record as an unreconciled legacy state.

    The record's own state mark never confirmed the purge, so it has no
    terminal outcome and reads as pending evidence for reconciliation.
    """
    intent_id = uuid.uuid5(
        uuid.NAMESPACE_URL,
        (
            "quickscale:legacy-provisional-purge-record:"
            f"{record.organization_id}:"
            f"{record.purged_at.isoformat()}"
        ),
    )
    return PurgeIntentState(
        intent=PurgeIntent(
            intent_id=intent_id,
            organization_id=record.organization_id,
            recorded_at=record.purged_at,
            schema_version=record.schema_version,
        ),
        terminal=None,
        legacy=True,
    )
