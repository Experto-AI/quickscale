"""Pure decision tests for the interrupted-restore reconciliation tool.

The database-backed acceptance lives in ``test_restore_replay_acceptance.py``;
these tests pin every clear/refuse branch without a database so a regression in
the evidence rules fails fast.
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from quickscale_modules_orgs.models import (
    RESOLVED_RESTORE_ATTEMPT_OUTCOMES,
    RESTORE_ATTEMPT_OUTCOMES,
)
from quickscale_modules_orgs._restore_evidence import (
    RestoreAttemptEvidence,
    RestoreHistoryEntry,
)
from quickscale_modules_orgs._restore_reconciliation import (
    current_attempt,
    evaluate_restore_reconciliation,
)

MARKER_TIME = datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)
TARGET = "quickscale_target"
ORGANIZATION_ID = uuid.uuid4()
PURGE_ID = uuid.uuid4()
ENTRY = RestoreHistoryEntry(
    organization_id=ORGANIZATION_ID,
    purge_id=PURGE_ID,
    completed_at=MARKER_TIME - timedelta(hours=1),
    effects_completed_at=MARKER_TIME - timedelta(minutes=50),
)


def _attempt(
    *,
    attempt_id: uuid.UUID | None = None,
    started_at: datetime | None = None,
    finished_at: datetime | None = None,
    probe_supported: bool = True,
    outcome: str = "rolled_back",
    cross_database: bool = False,
    history: tuple[RestoreHistoryEntry, ...] | None = None,
    target_database: str = TARGET,
    legacy_marker: bool = False,
) -> RestoreAttemptEvidence:
    return RestoreAttemptEvidence(
        attempt_id=attempt_id or uuid.uuid4(),
        started_at=started_at or MARKER_TIME - timedelta(minutes=1),
        finished_at=(
            finished_at
            if finished_at is not None
            else MARKER_TIME + timedelta(minutes=1)
        ),
        source="db-2026-11-19.dump",
        target_database=target_database,
        cross_database=cross_database,
        forward=False,
        probe_supported=probe_supported,
        probe_name="qs-restore-abc",
        outcome=outcome,
        detail="",
        probe_found=None,
        legacy_marker=legacy_marker,
        history=(history if history is not None else (ENTRY,)),
    )


def _report(attempts, **overrides):
    kwargs = {
        "target_database": TARGET,
        "marker_recorded_at": MARKER_TIME,
        "pending_organization_ids": (ORGANIZATION_ID,),
        "attempts": tuple(attempts),
        "probe_found": True,
        "live_purged_organization_ids": (),
        "current_history": (ENTRY,),
        "requested_attempt_id": None,
        "now": MARKER_TIME + timedelta(minutes=5),
    }
    kwargs.update(overrides)
    return evaluate_restore_reconciliation(**kwargs)


def test_a_proved_rollback_is_clearable() -> None:
    attempt = _attempt()
    report = _report((attempt,))
    assert report.clearable is True
    assert report.blockers == ()
    assert report.probe_status == "present"
    assert report.attempt_current is True
    assert report.current == attempt


def test_marker_without_attempt_evidence_refuses() -> None:
    report = _report((), probe_found=None)
    assert report.clearable is False
    assert report.probe_status == "none"
    assert "no restore-attempt evidence" in report.blockers[0]


def test_absent_probe_refuses_an_ambiguous_commit() -> None:
    report = _report((_attempt(outcome="committed"),), probe_found=False)
    assert report.clearable is False
    assert report.probe_status == "absent"
    assert any("may have committed" in blocker for blocker in report.blockers)
    # A fully successful retry supersedes the committed attempt.
    assert report.retry_eligible is True


def test_unsupported_probe_refuses() -> None:
    report = _report((_attempt(probe_supported=False),), probe_found=None)
    assert report.clearable is False
    assert report.probe_status == "unsupported"
    assert report.retry_eligible is True


def test_unconfirmed_probe_refuses() -> None:
    attempt = replace(_attempt(outcome="preparing"), finished_at=None)
    report = _report((attempt,), probe_found=None)
    assert report.clearable is False
    assert report.probe_status == "unconfirmed"
    assert report.retry_eligible is False


def test_stale_attempt_refuses() -> None:
    stale = _attempt(finished_at=MARKER_TIME - timedelta(seconds=1))
    report = _report((stale,))
    assert report.clearable is False
    assert report.attempt_current is False
    assert any("stale attempt" in blocker for blocker in report.blockers)


def test_attempt_started_after_the_marker_refuses() -> None:
    future = _attempt(started_at=MARKER_TIME + timedelta(seconds=1))
    report = _report((future,))
    assert report.clearable is False
    assert report.attempt_current is False


def test_requested_attempt_id_must_match() -> None:
    attempt = _attempt()
    report = _report((attempt,), requested_attempt_id=uuid.uuid4())
    assert report.clearable is False
    assert any("does not match" in blocker for blocker in report.blockers)


def test_live_purged_organization_refuses() -> None:
    report = _report(
        (_attempt(),),
        live_purged_organization_ids=(ORGANIZATION_ID,),
    )
    assert report.clearable is False
    assert any("E006" in blocker for blocker in report.blockers)


def test_live_purged_organization_is_reported_without_a_marker() -> None:
    report = _report(
        (),
        marker_recorded_at=None,
        probe_found=None,
        live_purged_organization_ids=(ORGANIZATION_ID,),
    )
    assert report.marker_present is False
    assert report.clearable is False
    assert any("E006" in blocker for blocker in report.blockers)


def test_cross_database_attempt_refuses() -> None:
    report = _report((_attempt(cross_database=True),))
    assert report.clearable is False
    assert any("cross-database" in blocker for blocker in report.blockers)


def test_changed_history_identity_refuses() -> None:
    report = _report((_attempt(),), current_history=())
    assert report.clearable is False
    assert any("purge history changed" in blocker for blocker in report.blockers)


def test_changed_history_timestamp_refuses() -> None:
    changed = RestoreHistoryEntry(
        organization_id=ENTRY.organization_id,
        purge_id=ENTRY.purge_id,
        completed_at=ENTRY.completed_at,
        effects_completed_at=ENTRY.effects_completed_at + timedelta(minutes=1),
    )
    report = _report((_attempt(),), current_history=(changed,))
    assert report.clearable is False
    assert any("purge history changed" in blocker for blocker in report.blockers)


def test_attempt_for_another_target_refuses() -> None:
    report = _report((_attempt(target_database="another_database"),))
    assert report.clearable is False
    assert any("another_database" in blocker for blocker in report.blockers)


def test_a_started_attempt_with_a_probe_is_not_terminal() -> None:
    """A process death leaves the probe visible but no recorded outcome."""
    started = replace(_attempt(outcome="started"), finished_at=None)
    report = _report((started,), probe_found=True)
    assert report.clearable is False
    assert any("not a proved rollback" in blocker for blocker in report.blockers)
    assert report.retry_eligible is False


def test_an_earlier_unknown_attempt_blocks_a_later_rollback() -> None:
    prior = _attempt(
        started_at=MARKER_TIME - timedelta(minutes=10),
        finished_at=MARKER_TIME - timedelta(minutes=9),
        outcome="unknown",
    )
    report = _report((prior, _attempt()))
    assert report.clearable is False
    assert any("Earlier restore attempt" in blocker for blocker in report.blockers)


def test_an_earlier_committed_attempt_blocks_a_later_rollback() -> None:
    prior = _attempt(
        started_at=MARKER_TIME - timedelta(minutes=10),
        finished_at=MARKER_TIME - timedelta(minutes=9),
        outcome="committed",
    )
    current = _attempt()
    report = _report((prior, current))
    assert report.clearable is False
    assert any("Earlier restore attempt" in blocker for blocker in report.blockers)
    # A retry that completes supersedes the earlier committed attempt.
    assert report.retry_eligible is True


def test_an_earlier_rolled_back_attempt_does_not_block_a_later_rollback() -> None:
    prior = _attempt(
        started_at=MARKER_TIME - timedelta(minutes=10),
        finished_at=MARKER_TIME - timedelta(minutes=9),
    )
    current = _attempt()
    report = _report((prior, current))
    assert report.clearable is True
    assert report.blockers == ()


def test_a_legacy_marker_blocks_the_chain() -> None:
    report = _report((_attempt(legacy_marker=True),))
    assert report.clearable is False
    assert any("predates" in blocker for blocker in report.blockers)


def test_unreadable_evidence_refuses() -> None:
    report = _report((), probe_found=None, evidence_readable=False)
    assert report.clearable is False
    assert any("could not be read" in blocker for blocker in report.blockers)


def test_pending_rows_without_a_generation_refuse() -> None:
    report = _report(
        (_attempt(outcome="rolled_back"),),
        marker_present=True,
        marker_recorded_at=None,
        probe_found=True,
    )
    assert report.marker_present is True
    assert report.clearable is False
    assert any(
        "no restore-level marker generation" in blocker for blocker in report.blockers
    )


def test_a_markerless_attempt_is_not_a_deploy_blocker() -> None:
    report = _report(
        (_attempt(outcome="started"),),
        marker_recorded_at=None,
        probe_found=None,
    )
    assert report.marker_present is False
    assert report.clearable is False
    assert report.blockers == ()


def test_unreadable_evidence_without_a_marker_is_not_a_deploy_blocker() -> None:
    report = _report(
        (),
        marker_recorded_at=None,
        probe_found=None,
        evidence_readable=False,
    )
    assert report.marker_present is False
    assert report.clearable is False
    assert report.blockers == ()


def test_no_marker_is_not_clearable_and_has_no_blockers() -> None:
    report = _report(
        (),
        marker_recorded_at=None,
        probe_found=None,
    )
    assert report.marker_present is False
    assert report.clearable is False
    assert report.blockers == ()


def test_a_combined_blocker_does_not_offer_a_retry() -> None:
    prior = _attempt(
        started_at=MARKER_TIME - timedelta(minutes=10),
        finished_at=MARKER_TIME - timedelta(minutes=9),
        outcome="unknown",
    )
    current = replace(_attempt(outcome="preparing"), finished_at=None)
    report = _report((prior, current), probe_found=None)
    # The latest attempt is unfinished: the lease does not fence its runner,
    # so a retry cannot clear this marker yet.
    assert report.retry_eligible is False
    assert all(
        "retry the restore" not in blocker.lower() for blocker in report.blockers
    )


def test_current_attempt_selects_the_latest_by_start() -> None:
    older = _attempt(started_at=MARKER_TIME - timedelta(minutes=10))
    newer = _attempt(started_at=MARKER_TIME - timedelta(minutes=1))
    assert current_attempt((newer, older)) == newer


def test_history_payload_round_trips_and_rejects_malformed_values() -> None:
    assert RestoreHistoryEntry.from_payload(ENTRY.as_payload()) == ENTRY
    assert RestoreHistoryEntry.from_payload(None) is None
    payload = ENTRY.as_payload()
    payload["completed_at"] = "not-a-timestamp"
    assert RestoreHistoryEntry.from_payload(payload) is None


def test_attempt_for_another_target_withholds_retry_advice() -> None:
    """Evidence bound to another database is not this target's retry to discharge."""
    report = _report((_attempt(target_database="another_database"),))
    assert report.retry_eligible is False


def test_a_superseded_prior_attempt_does_not_block_a_later_rollback() -> None:
    """A successful retry records the earlier attempt superseded, not resolved-by-proof."""
    prior = _attempt(
        started_at=MARKER_TIME - timedelta(minutes=10),
        finished_at=MARKER_TIME - timedelta(minutes=9),
        outcome="superseded",
    )
    current = _attempt()
    report = _report((prior, current))
    assert report.clearable is True
    assert report.blockers == ()


def test_outcome_vocabulary_is_one_complete_set() -> None:
    """Every stored outcome comes from the one vocabulary and has one resolved subset."""
    assert RESTORE_ATTEMPT_OUTCOMES == {
        "preparing",
        "started",
        "rolled_back",
        "committed",
        "unknown",
        "not_started",
        "completed",
        "superseded",
    }
    assert RESOLVED_RESTORE_ATTEMPT_OUTCOMES == {
        "rolled_back",
        "completed",
        "not_started",
        "superseded",
    }
    assert RESOLVED_RESTORE_ATTEMPT_OUTCOMES < RESTORE_ATTEMPT_OUTCOMES


def test_a_superseded_cross_database_attempt_does_not_block() -> None:
    """A discharged copy attempt no longer blocks a later separate rollback."""
    prior = _attempt(
        started_at=MARKER_TIME - timedelta(minutes=10),
        finished_at=MARKER_TIME - timedelta(minutes=9),
        outcome="superseded",
        cross_database=True,
    )
    report = _report((prior, _attempt()))
    assert report.clearable is True
    assert report.blockers == ()


def test_a_superseded_legacy_marker_does_not_block() -> None:
    """A discharged legacy-marker attempt no longer blocks a later rollback."""
    prior = _attempt(
        started_at=MARKER_TIME - timedelta(minutes=10),
        finished_at=MARKER_TIME - timedelta(minutes=9),
        outcome="superseded",
        legacy_marker=True,
    )
    report = _report((prior, _attempt()))
    assert report.clearable is True
    assert report.blockers == ()


def test_an_unresolved_cross_database_attempt_still_blocks() -> None:
    """Only a superseded row is historical; an active copy still refuses."""
    report = _report((_attempt(cross_database=True),))
    assert report.clearable is False
    assert any("cross-database" in blocker for blocker in report.blockers)


def test_a_future_dated_attempt_withholds_retry_advice() -> None:
    """A retry that starts before the recorded attempt cannot supersede it yet."""
    future = _attempt(started_at=MARKER_TIME + timedelta(minutes=1))
    report = _report((future,), now=MARKER_TIME)
    assert report.clearable is False
    assert report.retry_eligible is False


def test_an_attempt_dated_after_the_old_marker_is_retry_eligible() -> None:
    """Once the clock passes the attempt, the old marker no longer vetoes a retry."""
    attempt = _attempt(started_at=MARKER_TIME + timedelta(minutes=1))
    report = _report((attempt,), now=MARKER_TIME + timedelta(minutes=5))
    assert report.retry_eligible is True


def test_a_future_dated_attempt_and_marker_withhold_retry_advice() -> None:
    """A retry now would sort behind a future-dated attempt and marker."""
    future_marker = MARKER_TIME + timedelta(hours=2)
    future = _attempt(
        started_at=MARKER_TIME + timedelta(hours=1),
        finished_at=future_marker,
    )
    report = _report((future,), marker_recorded_at=future_marker, now=MARKER_TIME)
    assert report.retry_eligible is False


def test_a_prior_unfinished_attempt_withholds_retry_advice() -> None:
    """A finished current row cannot hide an earlier unfinished runner."""
    prior = _attempt(
        started_at=MARKER_TIME - timedelta(minutes=10),
        finished_at=MARKER_TIME - timedelta(minutes=9),
        outcome="committed",
    )
    prior = replace(prior, outcome="started", finished_at=None)
    report = _report((prior, _attempt()))
    assert report.retry_eligible is False


def test_an_unresolved_prior_copy_withholds_retry_advice() -> None:
    """A prior copy's source history keeps the retry advice off."""
    prior = _attempt(
        started_at=MARKER_TIME - timedelta(minutes=10),
        finished_at=MARKER_TIME - timedelta(minutes=9),
        outcome="committed",
        cross_database=True,
    )
    report = _report((prior, _attempt()))
    assert report.retry_eligible is False


def test_a_future_dated_resolved_attempt_withholds_retry_advice() -> None:
    """A resolved row that starts after the prospective retry sorts ahead of it."""
    future = _attempt(started_at=MARKER_TIME + timedelta(minutes=1))
    report = _report((future,), now=MARKER_TIME)
    assert report.retry_eligible is False


def test_a_prior_late_finish_withholds_retry_advice() -> None:
    """A prior row finishing after the prospective retry start blocks the advice."""
    prior = _attempt(
        started_at=MARKER_TIME - timedelta(minutes=10),
        finished_at=MARKER_TIME + timedelta(minutes=1),
        outcome="committed",
    )
    report = _report((prior, _attempt()), now=MARKER_TIME)
    assert report.retry_eligible is False
