"""Intent survives the CLI recovery-ledger rewrites (SA347a)."""

from __future__ import annotations

from pathlib import Path

from quickscale_core.apply import (
    APPLY_STEPS,
    ApplyIntentRecord,
    LedgerManager,
    RecoveryLedger,
)
from quickscale_cli.commands import _state

_DIGEST = "a" * 64


def _seed_ledger(project_path: Path) -> ApplyIntentRecord:
    record = ApplyIntentRecord(digest=_DIGEST)
    LedgerManager(project_path).save(
        RecoveryLedger(git_index_checkpoint="abc123", intent=record)
    )
    return record


def _loaded_intent(project_path: Path) -> ApplyIntentRecord | None:
    ledger = LedgerManager(project_path).load()
    assert ledger is not None
    return ledger.intent


def test_mark_apply_in_progress_preserves_intent(tmp_path: Path) -> None:
    record = _seed_ledger(tmp_path)

    assert _state._mark_apply_in_progress(
        tmp_path,
        checkpoint_tree_id="abc123",
        resume_step_id=APPLY_STEPS[1].step_id,
    )

    assert _loaded_intent(tmp_path) == record


def test_save_apply_recovery_state_preserves_intent(tmp_path: Path) -> None:
    record = _seed_ledger(tmp_path)

    assert _state._save_apply_recovery_state(tmp_path, checkpoint_tree_id="abc123")

    assert _loaded_intent(tmp_path) == record
