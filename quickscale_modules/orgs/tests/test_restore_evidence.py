"""Focused evidence-writer tests for the orgs restore attempt records."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.db import connections
from django.db.migrations.recorder import MigrationRecorder

from quickscale_core.runtime import RestoreAttempt
from quickscale_modules_orgs._purge_history import RESTORE_PROBE_APP
from quickscale_modules_orgs._restore_evidence import (
    RestoreAttemptEvidence,
    RestoreHistoryEntry,
    _parse_datetime,
    _probe_exists,
    _probe_relation,
    _require_datetime,
    begin_restore_attempt,
    complete_restore_attempt,
    finish_restore_attempt,
    probe_found_for,
)
from quickscale_modules_orgs.models import (
    OrganizationRestoreAttempt,
    RESTORE_ATTEMPT_OUTCOME_COMPLETED,
    RESTORE_ATTEMPT_OUTCOME_ROLLED_BACK,
    RESTORE_ATTEMPT_OUTCOME_STARTED,
)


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


@pytest.mark.django_db(transaction=True)
def test_begin_records_attempt_and_probe() -> None:
    """The begin hook writes the attempt row, its probe and the started outcome."""
    relation = _probe_relation()
    assert relation is not None
    attempt = _attempt(archive_tables=frozenset({relation}))
    probe_name = f"qs-restore-{attempt.attempt_id.hex}"

    try:
        begin_restore_attempt(attempt)

        row = OrganizationRestoreAttempt.objects.get(attempt_id=attempt.attempt_id)
        assert row.outcome == RESTORE_ATTEMPT_OUTCOME_STARTED
        assert row.probe_supported is True
        assert row.probe_name == probe_name
        assert _probe_exists(row.probe_name) is True
        assert probe_found_for(RestoreAttemptEvidence.from_model(row)) is True

        finish_restore_attempt(attempt, "rolled back")

        row.refresh_from_db()
        assert row.outcome == RESTORE_ATTEMPT_OUTCOME_ROLLED_BACK
        assert row.finished_at is not None
        assert row.probe_found is True
    finally:
        # The migration recorder is not flushed by Django's transaction test
        # cleanup, so remove only this attempt's probe row.
        MigrationRecorder.Migration.objects.using(
            OrganizationRestoreAttempt.objects.db
        ).filter(app=RESTORE_PROBE_APP, name=probe_name).delete()


@pytest.mark.django_db(transaction=True)
def test_complete_marks_attempt_completed() -> None:
    """The complete hook moves a started attempt to its terminal outcome."""
    attempt = _attempt()
    begin_restore_attempt(attempt)

    complete_restore_attempt(attempt)

    row = OrganizationRestoreAttempt.objects.get(attempt_id=attempt.attempt_id)
    assert row.outcome == RESTORE_ATTEMPT_OUTCOME_COMPLETED
    assert row.finished_at is not None


@pytest.mark.django_db(transaction=True)
def test_begin_skips_without_evidence_table(monkeypatch) -> None:
    """A pre-0005 target without the evidence table returns without a write."""
    attempt = _attempt()
    monkeypatch.setattr(
        connections["default"].introspection,
        "table_names",
        lambda: [],
    )

    begin_restore_attempt(attempt)

    assert not OrganizationRestoreAttempt.objects.filter(
        attempt_id=attempt.attempt_id
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_complete_skips_the_evidence_query_without_evidence_table(
    monkeypatch,
) -> None:
    """The completion hook returns before querying an absent evidence table."""
    attempt = _attempt()
    monkeypatch.setattr(
        connections["default"].introspection,
        "table_names",
        lambda: [],
    )

    with patch.object(
        OrganizationRestoreAttempt.objects,
        "using",
        side_effect=AssertionError("completion queried the evidence table"),
    ):
        complete_restore_attempt(attempt)
