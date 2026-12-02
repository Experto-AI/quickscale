"""Focused evidence-writer tests for the orgs restore attempt records."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from quickscale_core.runtime import RestoreAttempt
from quickscale_modules_orgs._restore_evidence import (
    RestoreAttemptEvidence,
    RestoreHistoryEntry,
    _parse_datetime,
    _require_datetime,
)
from quickscale_modules_orgs.models import RESTORE_ATTEMPT_OUTCOME_STARTED


def _attempt(*, archive_tables: frozenset[str] | None = None) -> RestoreAttempt:
    """Return one restore attempt with a probe-capable archive when available."""
    return RestoreAttempt(
        attempt_id=uuid.uuid4(),
        started_at=datetime.now(timezone.utc),
        source="test-source",
        target_database="test-target",
        archive_tables=archive_tables,
    )


def test_history_entry_payload_round_trip_and_refusals() -> None:
    """A stored history entry round-trips; malformed entries are refused."""
    entry = RestoreHistoryEntry(
        organization_id=uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        effects_completed_at=None,
    )
    assert RestoreHistoryEntry.from_payload(entry.as_payload()) == entry
    assert RestoreHistoryEntry.from_payload(None) is None
    assert RestoreHistoryEntry.from_payload({"organization_id": "not-a-uuid"}) is None
    assert (
        RestoreHistoryEntry.from_payload(
            {
                "organization_id": str(uuid.uuid4()),
                "purge_id": str(uuid.uuid4()),
                "completed_at": "2026-01-01T00:00:00",
                "effects_completed_at": None,
            }
        )
        is None
    )


def test_parse_datetime_refuses_missing_and_naive_values() -> None:
    """The timestamp helpers refuse a missing, non-string or naive value."""
    assert _parse_datetime(None, allow_none=True) is None
    with pytest.raises(ValueError):
        _parse_datetime(None, allow_none=False)
    with pytest.raises(ValueError):
        _parse_datetime(123, allow_none=False)
    with pytest.raises(ValueError):
        _parse_datetime("2026-01-01T00:00:00", allow_none=False)
    value = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert _require_datetime(value) is value
    with pytest.raises(ValueError):
        _require_datetime(None)


def test_attempt_evidence_refuses_unreadable_history() -> None:
    """An unreadable stored history snapshot refuses the evidence row."""
    row = SimpleNamespace(
        attempt_id=uuid.uuid4(),
        started_at=datetime.now(timezone.utc),
        finished_at=None,
        source="source",
        target_database="target",
        cross_database=False,
        forward=False,
        probe_supported=False,
        probe_name="",
        outcome=RESTORE_ATTEMPT_OUTCOME_STARTED,
        detail="",
        probe_found=None,
        legacy_marker=False,
        history=[{"bad": "payload"}],
    )
    with pytest.raises(ValueError, match="unreadable"):
        RestoreAttemptEvidence.from_model(row)
