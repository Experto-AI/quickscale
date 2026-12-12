"""Internal types for the legacy purge-journal reader.

The file journal is retired; these records are used only to parse an existing
journal for the database-history import.  The types carry no filesystem or
Django dependency, so the reader can share the same intent, terminal, and state
records.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol, runtime_checkable

#: The journal schema version this contract writes and reads.
PURGE_AUTHORITY_SCHEMA_VERSION: int = 1

_EVENT_STREAM = "stream"
_EVENT_INTENT = "intent"
_EVENT_TERMINAL = "terminal"
_EVENT_EFFECTS = "effects"


class PurgeAuthorityError(RuntimeError):
    """Raised when the durable purge authority cannot be read."""


def _require_uuid(value: object, *, label: str) -> None:
    if not isinstance(value, uuid.UUID):
        raise PurgeAuthorityError(f"{label} must be a UUID, got {type(value).__name__}")


def _require_aware_datetime(value: object, *, label: str) -> None:
    if not isinstance(value, datetime):
        raise PurgeAuthorityError(
            f"{label} must be a datetime, got {type(value).__name__}"
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise PurgeAuthorityError(f"{label} must be timezone-aware")


def _parse_uuid(value: object, *, label: str, path: Path, line: int) -> uuid.UUID:
    if not isinstance(value, str):
        raise PurgeAuthorityError(
            f"Purge-authority journal {path} line {line} {label} must be a "
            f"string, got {type(value).__name__}"
        )
    try:
        return uuid.UUID(value)
    except (AttributeError, TypeError, ValueError) as exc:
        raise PurgeAuthorityError(
            f"Purge-authority journal {path} line {line} {label} is not a UUID: "
            f"{value!r}"
        ) from exc


def _parse_timestamp(
    value: object,
    *,
    label: str,
    path: Path,
    line: int,
) -> datetime:
    if not isinstance(value, str):
        raise PurgeAuthorityError(
            f"Purge-authority journal {path} line {line} {label} must be an "
            f"ISO-8601 string, got {type(value).__name__}"
        )
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise PurgeAuthorityError(
            f"Purge-authority journal {path} line {line} {label} is not an "
            f"ISO-8601 timestamp: {value!r}"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PurgeAuthorityError(
            f"Purge-authority journal {path} line {line} {label} must be timezone-aware"
        )
    return parsed


@dataclass(frozen=True)
class PurgeIntent:
    """One approved organization-deletion intent recorded outside the database."""

    intent_id: uuid.UUID
    organization_id: uuid.UUID
    recorded_at: datetime
    schema_version: int = PURGE_AUTHORITY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _require_uuid(self.intent_id, label="intent_id")
        _require_uuid(self.organization_id, label="organization_id")
        _require_aware_datetime(self.recorded_at, label="recorded_at")
        if isinstance(self.schema_version, bool) or not isinstance(
            self.schema_version, int
        ):
            raise PurgeAuthorityError(
                "schema_version must be an integer, "
                f"got {type(self.schema_version).__name__}"
            )
        if self.schema_version != PURGE_AUTHORITY_SCHEMA_VERSION:
            raise PurgeAuthorityError(
                f"Unsupported purge-authority schema version "
                f"{self.schema_version!r}; expected "
                f"{PURGE_AUTHORITY_SCHEMA_VERSION}."
            )


@dataclass(frozen=True)
class PurgeTerminal:
    """The terminal outcome of one purge intent."""

    intent_id: uuid.UUID
    organization_id: uuid.UUID
    completed_at: datetime

    def __post_init__(self) -> None:
        _require_uuid(self.intent_id, label="intent_id")
        _require_uuid(self.organization_id, label="organization_id")
        _require_aware_datetime(self.completed_at, label="completed_at")


@dataclass(frozen=True)
class PurgeEffects:
    """The terminal outcome of one purge's deferred file effects."""

    intent_id: uuid.UUID
    organization_id: uuid.UUID
    completed_at: datetime

    def __post_init__(self) -> None:
        _require_uuid(self.intent_id, label="intent_id")
        _require_uuid(self.organization_id, label="organization_id")
        _require_aware_datetime(self.completed_at, label="completed_at")


@dataclass(frozen=True)
class PurgeIntentState:
    """One intent together with its pending, terminal, or effects state."""

    intent: PurgeIntent
    terminal: PurgeTerminal | None = None
    effects: PurgeEffects | None = None
    legacy: bool = False

    def __post_init__(self) -> None:
        if self.terminal is not None:
            if self.terminal.intent_id != self.intent.intent_id:
                raise PurgeAuthorityError(
                    "terminal intent_id does not match the recorded intent"
                )
            if self.terminal.organization_id != self.intent.organization_id:
                raise PurgeAuthorityError(
                    "terminal organization_id does not match the recorded intent"
                )
        if self.effects is not None:
            if self.effects.intent_id != self.intent.intent_id:
                raise PurgeAuthorityError(
                    "effects intent_id does not match the recorded intent"
                )
            if self.effects.organization_id != self.intent.organization_id:
                raise PurgeAuthorityError(
                    "effects organization_id does not match the recorded intent"
                )

    @property
    def is_pending(self) -> bool:
        """Return whether this intent has no terminal outcome yet."""
        return self.terminal is None

    @property
    def is_terminal(self) -> bool:
        """Return whether this intent has a terminal outcome."""
        return self.terminal is not None

    @property
    def has_effects_terminal(self) -> bool:
        """Return whether the deferred file effects are durably complete."""
        return self.effects is not None


@runtime_checkable
class PurgeAuthorityPort(Protocol):
    """Module-neutral read-only view of a retired deletion-intent journal.

    The readers return pending or terminal intent state from an existing
    journal.  ``read_legacy_provisional`` exposes a v1 record whose own
    terminal mark is missing, so a reconciliation can refuse it instead of
    reading it as complete.  Implementations must fail closed when storage is
    unavailable or malformed, and they never create, rewrite, or prune the
    journal.
    """

    def read_pending(self) -> tuple[PurgeIntentState, ...]: ...

    def read_terminal(self) -> tuple[PurgeIntentState, ...]: ...

    def read_legacy_terminal(self) -> tuple[PurgeIntentState, ...]: ...

    def read_legacy_provisional(self) -> tuple[PurgeIntentState, ...]: ...
