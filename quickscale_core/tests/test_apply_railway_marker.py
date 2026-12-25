"""Recovery-ledger marker for an ambiguous Railway deploy submission."""

from __future__ import annotations

from pathlib import Path

import pytest

from quickscale_core.apply import (
    ApplyExecutor,
    LedgerError,
    LedgerManager,
    RecoveryLedger,
    ResumeCheckpoint,
    step_by_id,
)

_SUBMITTED_AT = "2026-12-13T10:00:00+00:00"


def _seed_ledger(
    tmp_path: Path,
    *,
    submitted_at: str | None = _SUBMITTED_AT,
) -> RecoveryLedger:
    ledger = RecoveryLedger(
        git_index_checkpoint="tree-id",
        resume_checkpoint=ResumeCheckpoint(resume_step_id="railway deploy"),
        railway_deploy_submitted_at=submitted_at,
    )
    LedgerManager(tmp_path).save(ledger)
    return ledger


def test_marker_round_trips_through_ledger_file(tmp_path: Path) -> None:
    _seed_ledger(tmp_path)

    loaded = LedgerManager(tmp_path).load()

    assert loaded is not None
    assert loaded.railway_deploy_submitted_at == _SUBMITTED_AT


def test_absent_marker_loads_as_none(tmp_path: Path) -> None:
    _seed_ledger(tmp_path, submitted_at=None)

    loaded = LedgerManager(tmp_path).load()

    assert loaded is not None
    assert loaded.railway_deploy_submitted_at is None


def test_non_string_marker_is_rejected(tmp_path: Path) -> None:
    ledger_file = LedgerManager(tmp_path).ledger_file
    ledger_file.parent.mkdir(parents=True, exist_ok=True)
    ledger_file.write_text(
        "resume_checkpoint:\n"
        "  resume_step_id: railway deploy\n"
        "railway_deploy_submitted_at: 123\n"
        "git_index_checkpoint: tree-id\n",
        encoding="utf-8",
    )

    with pytest.raises(LedgerError, match="railway_deploy_submitted_at"):
        LedgerManager(tmp_path).load()


def test_mark_creates_pending_ledger_when_absent(tmp_path: Path) -> None:
    executor = ApplyExecutor(tmp_path)

    ledger = executor.mark_railway_deploy_submitted(_SUBMITTED_AT)

    assert ledger.railway_deploy_submitted_at == _SUBMITTED_AT
    loaded = LedgerManager(tmp_path).load()
    assert loaded is not None
    assert loaded.railway_deploy_submitted_at == _SUBMITTED_AT


def test_mark_and_clear_preserve_other_fields(tmp_path: Path) -> None:
    seeded = _seed_ledger(tmp_path, submitted_at=None)
    executor = ApplyExecutor(tmp_path)

    marked = executor.mark_railway_deploy_submitted(_SUBMITTED_AT)
    cleared = executor.clear_railway_deploy_submitted()

    assert marked.resume_checkpoint == seeded.resume_checkpoint
    assert marked.git_index_checkpoint == seeded.git_index_checkpoint
    assert cleared.railway_deploy_submitted_at is None
    assert cleared.resume_checkpoint == seeded.resume_checkpoint
    assert cleared.git_index_checkpoint == seeded.git_index_checkpoint


def test_checkpoint_of_other_step_carries_marker(tmp_path: Path) -> None:
    _seed_ledger(tmp_path)
    executor = ApplyExecutor(tmp_path)

    ledger = executor.checkpoint_step(step_by_id("database migrations"))

    assert ledger.railway_deploy_submitted_at == _SUBMITTED_AT


def test_checkpoint_of_railway_deploy_clears_marker(tmp_path: Path) -> None:
    _seed_ledger(tmp_path)
    executor = ApplyExecutor(tmp_path)

    ledger = executor.checkpoint_step(step_by_id("railway deploy"))

    assert ledger.railway_deploy_submitted_at is None
    assert ledger.resume_checkpoint is not None
    assert ledger.resume_checkpoint.resume_step_id == (
        "authoritative state persistence"
    )


def test_tracking_format_absent_loads_as_zero(tmp_path: Path) -> None:
    _seed_ledger(tmp_path)

    loaded = LedgerManager(tmp_path).load()

    assert loaded is not None
    assert loaded.railway_deploy_tracking_format == 0


def test_tracking_format_round_trips_and_checkpoint_preserves_legacy(
    tmp_path: Path,
) -> None:
    ledger = RecoveryLedger(
        git_index_checkpoint="tree-id",
        railway_deploy_tracking_format=1,
    )
    LedgerManager(tmp_path).save(ledger)
    loaded = LedgerManager(tmp_path).load()
    assert loaded is not None
    assert loaded.railway_deploy_tracking_format == 1

    # A checkpoint replay must never upgrade a legacy (format 0) ledger:
    # its cursor cannot prove the old CLI never dispatched at step 14.
    _seed_ledger(tmp_path, submitted_at=None)
    executor = ApplyExecutor(tmp_path)
    stamped = executor.checkpoint_step(step_by_id("database migrations"))
    assert stamped.railway_deploy_tracking_format == 0


def test_mark_docker_startup_preserves_marker(tmp_path: Path) -> None:
    _seed_ledger(tmp_path)
    executor = ApplyExecutor(tmp_path)

    ledger = executor.mark_docker_startup_attempted("myapp-namespace")

    assert ledger.railway_deploy_submitted_at == _SUBMITTED_AT
    assert ledger.docker_startup_attempted is True
