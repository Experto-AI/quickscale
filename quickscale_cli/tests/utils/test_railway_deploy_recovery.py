"""Fake-deploy controls for ambiguous step-14 submission recovery."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import click
import pytest

import quickscale_cli.commands._apply_intent as _apply_intent
import quickscale_cli.commands._finalize as _finalize
import quickscale_cli.commands._state as _state
import quickscale_cli.commands._steps_stages as _steps_stages
from quickscale_core.apply import (
    LedgerManager,
    RecoveryLedger,
    ResumeCheckpoint,
)
from quickscale_core.schema.config_schema import QuickScaleConfig

_DEPLOY_PATCH = "quickscale_cli.utils._railway_cli.deploy_railway_service"
_MARKER_TIME = "2026-12-13T10:00:00+00:00"


def _ctx(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        output_path=tmp_path,
        qs_config=SimpleNamespace(
            project=SimpleNamespace(slug="myapp"),
        ),
        existing_state=None,
        manifests={},
        delta=Mock(),
    )


def _seed_ledger(
    tmp_path: Path,
    *,
    submitted_at: str | None,
    first_provision: bool | None = None,
    tracking_format: int = 1,
) -> None:
    (tmp_path / ".railway").mkdir(exist_ok=True)
    LedgerManager(tmp_path).save(
        RecoveryLedger(
            git_index_checkpoint="tree-id",
            resume_checkpoint=ResumeCheckpoint(resume_step_id="railway deploy"),
            railway_deploy_submitted_at=submitted_at,
            railway_deploy_tracking_format=tracking_format,
            first_provision=first_provision,
        )
    )


def _marker(tmp_path: Path) -> str | None:
    ledger = LedgerManager(tmp_path).load()
    return ledger.railway_deploy_submitted_at if ledger is not None else None


def _run_final_steps(ctx: SimpleNamespace, checkpointed: list[str]) -> None:
    _steps_stages._run_final_apply_steps(
        ctx,  # type: ignore[arg-type]
        post_embed_state=None,  # type: ignore[arg-type]
        checkpoint_tree_id="tree-id",
        no_docker=True,
        docker_started=None,
        should_run=lambda step_id: step_id == "railway deploy",
        checkpoint_step=lambda step, **_kw: checkpointed.append(step.step_id),
    )


class TestAmbiguousRailwayDeployRecovery:
    """Retry controls: a recorded submission always refuses a second submit."""

    def test_interruption_after_acknowledgement_refuses_second_submit(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with patch(_DEPLOY_PATCH, deploy):
            # First run: submission acknowledged, then the process dies
            # before the step-14 checkpoint is written.
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )
            assert deploy.call_count == 1
            assert _marker(tmp_path) is not None

            checkpointed: list[str] = []
            with pytest.raises(click.Abort):
                _run_final_steps(ctx, checkpointed)

        assert deploy.call_count == 1
        assert checkpointed == []
        output = capsys.readouterr().out
        assert "ambiguous Railway deployment" in output
        assert "'myapp'" in output

    def test_lost_acknowledgement_timeout_refuses_second_submission(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        deploy = Mock(side_effect=TimeoutError("timed out"))
        with patch(_DEPLOY_PATCH, deploy):
            with pytest.raises(click.Abort):
                _finalize._exec_step_railway_deploy(
                    ctx,  # type: ignore[arg-type]
                    None,  # type: ignore[arg-type]
                    checkpoint_tree_id="tree-id",
                )
            assert deploy.call_count == 1
            # The timeout keeps the marker: the acknowledgement may have
            # been lost after Railway accepted the submission.
            assert _marker(tmp_path) is not None

            checkpointed: list[str] = []
            with pytest.raises(click.Abort):
                _run_final_steps(ctx, checkpointed)

        assert deploy.call_count == 1
        assert checkpointed == []
        output = capsys.readouterr().out
        assert "ambiguous Railway deployment" in output
        assert "'myapp'" in output
        assert _marker(tmp_path) is not None

    def test_interruption_during_submission_keeps_marker_and_refuses(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        deploy = Mock(side_effect=KeyboardInterrupt)
        with patch(_DEPLOY_PATCH, deploy):
            with pytest.raises(click.Abort):
                _finalize._exec_step_railway_deploy(
                    ctx,  # type: ignore[arg-type]
                    None,  # type: ignore[arg-type]
                    checkpoint_tree_id="tree-id",
                )
            assert deploy.call_count == 1
            # The interrupt keeps the marker: the acknowledgement may
            # have been lost after Railway accepted the submission.
            assert _marker(tmp_path) is not None

            checkpointed: list[str] = []
            with pytest.raises(click.Abort):
                _run_final_steps(ctx, checkpointed)

        assert deploy.call_count == 1
        assert checkpointed == []
        output = capsys.readouterr().out
        assert "unknown outcome" in output
        assert "deployment history in the Railway dashboard" in output
        assert "ambiguous Railway deployment" in output
        assert _marker(tmp_path) is not None

    def test_recorded_marker_refuses_before_any_submit(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # Whatever a deployment listing might show cannot prove which
        # submission created a deployment, so the retry never submits or
        # checkpoints on the strength of a readback.
        _seed_ledger(tmp_path, submitted_at=_MARKER_TIME)
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _run_final_steps(ctx, checkpointed)

        deploy.assert_not_called()
        assert checkpointed == []
        output = capsys.readouterr().out
        assert "ambiguous Railway deployment" in output
        assert "Keep the railway_deploy_* marker fields" in output
        assert _marker(tmp_path) == _MARKER_TIME

    @pytest.mark.parametrize("returncode", [1, -15])
    def test_failed_exit_retains_marker(self, tmp_path: Path, returncode: int) -> None:
        # A non-zero or signalled child cannot prove Railway did not accept
        # the submission, so the marker survives for manual reconciliation.
        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        deploy = Mock(
            return_value=Mock(returncode=returncode, stdout="", stderr="upload failed")
        )
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )

        assert _marker(tmp_path) is not None

    def test_missing_cli_clears_marker(self, tmp_path: Path) -> None:
        # A CLI that cannot even be launched proves nothing was dispatched.
        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        deploy = Mock(side_effect=FileNotFoundError("not installed"))
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )

        assert _marker(tmp_path) is None

    def test_no_marker_submits_once(self, tmp_path: Path) -> None:
        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy):
            _run_final_steps(ctx, checkpointed)

        assert deploy.call_count == 1
        assert checkpointed == ["railway deploy"]
        # The successful submission leaves its marker for the real
        # checkpoint to clear (the fake checkpoint here does not).
        assert _marker(tmp_path) is not None

    def test_iac_present_legacy_marker_skips_without_submit(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # A legacy link entry beside the generated IaC file must never make
        # apply upload unverified: only the guarded deploy may submit.
        _seed_ledger(tmp_path, submitted_at=None)
        railway_dir = tmp_path / ".railway"
        (railway_dir / "railway.py").write_text("# IaC\n", encoding="utf-8")
        (railway_dir / "legacy-link").write_text("{}\n", encoding="utf-8")
        ctx = _ctx(tmp_path)
        deploy = Mock(side_effect=AssertionError("must not submit"))
        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy):
            _run_final_steps(ctx, checkpointed)

        deploy.assert_not_called()
        assert checkpointed == ["railway deploy"]
        assert "Railway IaC project" in capsys.readouterr().out

    def test_unlinked_project_skips_without_submit(self, tmp_path: Path) -> None:
        LedgerManager(tmp_path).save(RecoveryLedger(git_index_checkpoint="tree-id"))
        ctx = _ctx(tmp_path)
        deploy = Mock(side_effect=AssertionError("must not submit"))
        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy):
            _run_final_steps(ctx, checkpointed)

        deploy.assert_not_called()
        assert checkpointed == ["railway deploy"]


class TestPartialEmbedCleanupRetainsMarker:
    """A failed embed after discard must not unlink a marked ledger."""

    def test_cleanup_retains_marker_and_retry_refuses(self, tmp_path: Path) -> None:
        _seed_ledger(tmp_path, submitted_at=_MARKER_TIME, first_provision=False)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with patch(_DEPLOY_PATCH, deploy):
            _state._finish_partial_embed_recovery(tmp_path, Mock(spec=QuickScaleConfig))
            assert _marker(tmp_path) == _MARKER_TIME

            checkpointed: list[str] = []
            with pytest.raises(click.Abort):
                _run_final_steps(_ctx(tmp_path), checkpointed)

        deploy.assert_not_called()
        assert checkpointed == []
        assert _marker(tmp_path) == _MARKER_TIME


class TestLegacyLedgerRefuses:
    """A pre-tracking ledger resumed at step 14 must not blind-submit."""

    def test_legacy_resume_at_railway_deploy_refuses(self, tmp_path: Path) -> None:
        _seed_ledger(tmp_path, submitted_at=None, tracking_format=0)
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _run_final_steps(ctx, checkpointed)

        deploy.assert_not_called()
        assert checkpointed == []


class TestLegacyDiscardAndStaleCursor:
    """Legacy ambiguity survives discard rebinds and replayed checkpoints."""

    def test_legacy_discard_retry_refuses(self, tmp_path: Path) -> None:
        from quickscale_core.apply import ApplyIntentRecord

        _seed_ledger(
            tmp_path, submitted_at=None, tracking_format=0, first_provision=False
        )
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        record = ApplyIntentRecord(digest="a" * 64)
        intent = Mock()
        intent.to_record.return_value = record
        previous = LedgerManager(tmp_path).load()
        ignore_ctx = SimpleNamespace(had_existing_state=True, output_path=tmp_path)
        _apply_intent._discard_and_rebind(
            ignore_ctx,
            intent,
            previous=previous,  # type: ignore[arg-type]
        )
        loaded = LedgerManager(tmp_path).load()
        assert loaded is not None
        assert loaded.railway_deploy_tracking_format == 0
        assert loaded.first_provision is False

        # A failed embed's cleanup must not unlink the legacy ledger: its
        # format-0 ambiguity is the only evidence against a resubmission.
        # Seeded established (first_provision=False), the only thing
        # retaining it is the format-0 branch under test.
        _state._finish_partial_embed_recovery(tmp_path, Mock(spec=QuickScaleConfig))
        loaded = LedgerManager(tmp_path).load()
        assert loaded is not None
        assert loaded.railway_deploy_tracking_format == 0
        assert loaded.first_provision is False

        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _run_final_steps(ctx, checkpointed)

        deploy.assert_not_called()
        assert checkpointed == []

    def test_stale_cursor_legacy_ledger_refuses(self, tmp_path: Path) -> None:
        (tmp_path / ".railway").mkdir(exist_ok=True)
        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="tree-id",
                resume_checkpoint=ResumeCheckpoint(
                    resume_step_id="database migrations"
                ),
                railway_deploy_tracking_format=0,
            )
        )
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _run_final_steps(ctx, checkpointed)

        deploy.assert_not_called()
        assert checkpointed == []

    def test_clearing_timestamp_only_allows_retry(self, tmp_path: Path) -> None:
        # The prescribed proved-negative edit removes only the timestamp
        # field; the tracking stamp stays, so the retry may submit.
        _seed_ledger(tmp_path, submitted_at=_MARKER_TIME, tracking_format=1)
        from quickscale_core.apply import ApplyExecutor

        ApplyExecutor(tmp_path).clear_railway_deploy_submitted()
        loaded = LedgerManager(tmp_path).load()
        assert loaded is not None
        assert loaded.railway_deploy_submitted_at is None
        assert loaded.railway_deploy_tracking_format == 1

        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy):
            _run_final_steps(ctx, checkpointed)

        assert deploy.call_count == 1
        assert checkpointed == ["railway deploy"]


class TestDiscardToCleanupToRetryEndToEnd:
    """One real ledger across submit, discard, failed embed, and retry."""

    def test_sequence_refuses_with_one_total_submit(self, tmp_path: Path) -> None:
        from quickscale_core.apply import ApplyIntentRecord

        (tmp_path / ".railway").mkdir(exist_ok=True)
        record = ApplyIntentRecord(digest="a" * 64)
        assert _state._bind_apply_intent(tmp_path, record, first_provision=False)
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with patch(_DEPLOY_PATCH, deploy):
            # First submission acknowledged; interrupt before checkpoint.
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )
            assert deploy.call_count == 1
            marker = _marker(tmp_path)
            assert marker is not None

            # Operator retries with --discard-recovery (real rebind), then
            # a module embed fails and partial-embed cleanup runs.
            intent = Mock()
            intent.to_record.return_value = record
            previous = LedgerManager(tmp_path).load()
            ignore_ctx = SimpleNamespace(had_existing_state=True, output_path=tmp_path)
            _apply_intent._discard_and_rebind(
                ignore_ctx,
                intent,
                previous=previous,  # type: ignore[arg-type]
            )
            _state._finish_partial_embed_recovery(tmp_path, Mock(spec=QuickScaleConfig))
            assert _marker(tmp_path) == marker

            checkpointed: list[str] = []
            with pytest.raises(click.Abort):
                _run_final_steps(ctx, checkpointed)

        assert deploy.call_count == 1
        assert checkpointed == []
        assert _marker(tmp_path) == marker


class TestDiscardRecoveryCarriesMarker:
    """--discard-recovery must not erase unresolved submission evidence."""

    def test_discard_and_rebind_carries_marker(self) -> None:
        previous = RecoveryLedger(
            git_index_checkpoint="tree-id",
            railway_deploy_submitted_at=_MARKER_TIME,
        )
        ctx = SimpleNamespace(had_existing_state=True, output_path=Path("."))
        intent = Mock()
        intent.to_record.return_value = Mock()
        with patch.object(
            _apply_intent._state, "_bind_apply_intent", return_value=True
        ) as bind:
            _apply_intent._discard_and_rebind(
                ctx,
                intent,
                previous=previous,  # type: ignore[arg-type]
            )

        _args, kwargs = bind.call_args
        assert kwargs["railway_deploy_submitted_at"] == _MARKER_TIME
