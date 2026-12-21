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
import quickscale_cli.commands._steps as _steps
import quickscale_cli.commands._steps_stages as _steps_stages
from quickscale_cli.commands._types import ApplyContext, EmbedModulesResult
import quickscale_cli.utils._railway_api as _railway_api
import quickscale_cli.utils._railway_cli as _railway_cli
from quickscale_cli.utils._railway_api import RailwayApiError, RailwayLink
from quickscale_cli.utils._railway_cli import RailwayLinkState
from quickscale_core.apply import (
    ApplyIntentRecord,
    LedgerManager,
    RecoveryLedger,
    ResumeCheckpoint,
    build_apply_intent,
)
from quickscale_core.schema.config_schema import (
    DockerConfig,
    ModuleConfig,
    ProjectConfig,
    QuickScaleConfig,
)
from quickscale_core.schema.delta import compute_delta
from quickscale_core.schema.state_schema import (
    ModuleState,
    ProjectState,
    QuickScaleState,
    StateManager,
)

_REAL_PROVE_RAILWAY_DEPLOY_TARGET = _railway_api.prove_railway_deploy_target
_REAL_PERSIST_STATE_SNAPSHOT = _state._persist_state_snapshot
_DEPLOY_PATCH = "quickscale_cli.utils._railway_cli.deploy_railway_service"
_MARKER_TIME = "2026-12-13T10:00:00+00:00"


_PROVED_TARGET = RailwayLink(
    project_id="project-1",
    environment_id="production",
    environment_name="production",
    environment_is_fork=False,
    service_id="service-1",
    service_name="myapp",
)


@pytest.fixture(autouse=True)
def _linked_provider_state(monkeypatch: pytest.MonkeyPatch):
    """Default the simulated provider read to linked; cases override it."""
    monkeypatch.setattr(
        _railway_cli,
        "get_railway_link_state",
        lambda *args, **kwargs: RailwayLinkState.LINKED,
    )
    monkeypatch.setattr(
        _railway_api,
        "prove_railway_deploy_target",
        lambda *args, **kwargs: _PROVED_TARGET,
    )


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
            intent=ApplyIntentRecord(digest="a" * 64),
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

    def test_unlinked_project_skips_without_submit(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            _railway_cli,
            "get_railway_link_state",
            lambda *args, **kwargs: RailwayLinkState.UNLINKED,
        )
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
        intent.digest = record.digest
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
            intent.digest = record.digest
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
        record = ApplyIntentRecord(digest="a" * 64)
        previous = RecoveryLedger(
            git_index_checkpoint="tree-id",
            intent=record,
            railway_deploy_submitted_at=_MARKER_TIME,
        )
        ctx = SimpleNamespace(had_existing_state=True, output_path=Path("."))
        intent = Mock()
        intent.digest = record.digest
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


def _override_link_state(
    monkeypatch: pytest.MonkeyPatch, owner: object, state: RailwayLinkState
) -> None:
    monkeypatch.setattr(
        owner,
        "get_railway_link_state",
        lambda *args, **kwargs: state,
    )


class TestProviderLinkStateMatrix:
    """Simulated provider states decide submit, skip, or stop at step 14."""

    def test_linked_without_marker_submits_once(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        lookup = Mock(return_value=RailwayLinkState.LINKED)
        monkeypatch.setattr(_railway_cli, "get_railway_link_state", lookup)
        # No .railway directory at all: the CLI 5.x link lives in user config.
        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="tree-id", railway_deploy_tracking_format=1
            )
        )
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy):
            _run_final_steps(ctx, checkpointed)

        assert deploy.call_count == 1
        assert checkpointed == ["railway deploy"]
        assert lookup.call_args.args[0] == tmp_path

    def test_stale_marker_unlinked_skips_without_submit(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _override_link_state(monkeypatch, _railway_cli, RailwayLinkState.UNLINKED)
        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        deploy = Mock(side_effect=AssertionError("must not submit"))
        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy):
            _run_final_steps(ctx, checkpointed)

        deploy.assert_not_called()
        assert checkpointed == ["railway deploy"]

    def test_markerless_recorded_submission_refuses_before_lookup(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seed_ledger(tmp_path, submitted_at=_MARKER_TIME)
        # Remove the seeded marker directory: the recorded submission alone
        # is ambiguous evidence, whatever the link state now reads.
        (tmp_path / ".railway").rmdir()
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _run_final_steps(ctx, checkpointed)

        deploy.assert_not_called()
        assert checkpointed == []
        assert "ambiguous Railway deployment" in capsys.readouterr().out

    def test_changed_target_unlinked_after_request_aborts(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _override_link_state(monkeypatch, _railway_cli, RailwayLinkState.UNLINKED)
        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        ctx.railway_deploy_requested = True
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )

        deploy.assert_not_called()
        output = capsys.readouterr().out
        assert "now reports no linked project" in output
        assert "No deploy was submitted" in output

    def test_newly_linked_after_no_request_aborts(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        ctx.railway_deploy_requested = False
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )

        deploy.assert_not_called()
        output = capsys.readouterr().out
        assert "bound intent requested no Railway" in output
        assert "No deploy was submitted" in output

    def test_unknown_state_aborts_without_submit(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _override_link_state(monkeypatch, _railway_cli, RailwayLinkState.UNKNOWN)
        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        ctx.railway_deploy_requested = True
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )

        deploy.assert_not_called()
        output = capsys.readouterr().out
        assert "could not confirm whether" in output
        assert "no deploy was submitted" in output


class TestIntentRailwayDecision:
    """Intent binding records the provider-confirmed request, or refuses."""

    def test_linked_without_marker_requests_deploy(self, tmp_path: Path) -> None:
        ctx = SimpleNamespace(
            railway_deploy_requested=None,
            output_path=tmp_path,
            qs_config=SimpleNamespace(
                project=SimpleNamespace(slug="myapp"),
            ),
        )
        assert _apply_intent._railway_deploy_requested(ctx, tmp_path) is True
        assert ctx.railway_deploy_requested is True

    def test_stale_marker_unlinked_requests_no_deploy(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _override_link_state(monkeypatch, _railway_cli, RailwayLinkState.UNLINKED)
        railway_dir = tmp_path / ".railway"
        railway_dir.mkdir()
        (railway_dir / "legacy-link").write_text("{}\n", encoding="utf-8")
        ctx = SimpleNamespace(railway_deploy_requested=None, output_path=tmp_path)
        assert _apply_intent._railway_deploy_requested(ctx, tmp_path) is False
        assert ctx.railway_deploy_requested is False

    def test_unknown_state_refuses_before_any_request_is_recorded(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _override_link_state(monkeypatch, _railway_cli, RailwayLinkState.UNKNOWN)
        ctx = SimpleNamespace(railway_deploy_requested=None, output_path=tmp_path)
        with pytest.raises(click.Abort):
            _apply_intent._railway_deploy_requested(ctx, tmp_path)

        assert ctx.railway_deploy_requested is None

    def test_iac_project_never_reads_provider_state(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            _railway_cli,
            "get_railway_link_state",
            Mock(side_effect=AssertionError("must not read provider state")),
        )
        railway_dir = tmp_path / ".railway"
        railway_dir.mkdir()
        (railway_dir / "railway.py").write_text("# IaC\n", encoding="utf-8")
        ctx = SimpleNamespace(railway_deploy_requested=None, output_path=tmp_path)
        assert _apply_intent._railway_deploy_requested(ctx, tmp_path) is False
        assert ctx.railway_deploy_requested is False


class TestProvedRailwayTarget:
    """Step 14 submits only to the intent-bound project/environment/service."""

    def test_changed_environment_after_intent_aborts_without_submit(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        ctx.railway_deploy_requested = True
        ctx.railway_deploy_target = _PROVED_TARGET
        monkeypatch.setattr(
            _railway_api,
            "prove_railway_deploy_target",
            lambda *args, **kwargs: RailwayLink(
                project_id="project-1",
                environment_id="staging",
                environment_name="staging",
                environment_is_fork=False,
                service_id="service-1",
                service_name="myapp",
            ),
        )
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )

        deploy.assert_not_called()
        assert "target changed since this apply's intent was bound" in (
            capsys.readouterr().out
        )

    def test_disagreeing_provider_responses_abort_without_submit(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr(
            _railway_api,
            "prove_railway_deploy_target",
            _REAL_PROVE_RAILWAY_DEPLOY_TARGET,
        )
        # Status reports project A while the environment list still marks
        # project B's environment linked (a delayed response): the assembled
        # target is unproved, so step 14 submits nothing.
        import json as _json

        def run(args, timeout=30, cwd=None):
            if args == ["status", "--json"]:
                payload = {
                    "id": "project-a",
                    "services": {
                        "edges": [{"node": {"id": "service-1", "name": "myapp"}}]
                    },
                    "environments": {
                        "edges": [{"node": {"id": "env-a", "name": "production"}}]
                    },
                }
                return Mock(returncode=0, stdout=_json.dumps(payload), stderr="")
            if args == ["environment", "list", "--json"]:
                return Mock(
                    returncode=0,
                    stdout=_json.dumps(
                        {
                            "environments": [
                                {
                                    "id": "env-b",
                                    "name": "production",
                                    "isLinked": True,
                                }
                            ]
                        }
                    ),
                    stderr="",
                )
            raise AssertionError(f"unexpected Railway command: {args}")

        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with (
            patch.object(_railway_cli, "run_railway_command", run),
            patch(_DEPLOY_PATCH, deploy),
            pytest.raises(click.Abort),
        ):
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )

        deploy.assert_not_called()
        assert "absent from the project status" in capsys.readouterr().out

    def test_same_project_delayed_environment_response_aborts(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # Bound target is production; the first environment read is a delayed
        # production response, the corroborating read reports the link has
        # moved to staging in the same project.  Membership in the status
        # payload passes for both, so only the agreement check refuses.
        monkeypatch.setattr(
            _railway_api,
            "prove_railway_deploy_target",
            _REAL_PROVE_RAILWAY_DEPLOY_TARGET,
        )
        import json as _json

        env_reads = iter(
            [
                [{"id": "production", "name": "production", "isLinked": True}],
                [{"id": "staging", "name": "staging", "isLinked": True}],
            ]
        )

        def run(args, timeout=30, cwd=None):
            if args == ["status", "--json"]:
                payload = {
                    "id": "project-1",
                    "services": {
                        "edges": [{"node": {"id": "service-1", "name": "myapp"}}]
                    },
                    "environments": {
                        "edges": [
                            {"node": {"id": "production", "name": "production"}},
                            {"node": {"id": "staging", "name": "staging"}},
                        ]
                    },
                }
                return Mock(returncode=0, stdout=_json.dumps(payload), stderr="")
            if args == ["environment", "list", "--json"]:
                return Mock(
                    returncode=0,
                    stdout=_json.dumps({"environments": next(env_reads)}),
                    stderr="",
                )
            raise AssertionError(f"unexpected Railway command: {args}")

        _seed_ledger(tmp_path, submitted_at=None)
        ctx = _ctx(tmp_path)
        ctx.railway_deploy_requested = True
        ctx.railway_deploy_target = _PROVED_TARGET
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with (
            patch.object(_railway_cli, "run_railway_command", run),
            patch(_DEPLOY_PATCH, deploy),
            pytest.raises(click.Abort),
        ):
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )

        deploy.assert_not_called()
        assert "changed while proving the target" in capsys.readouterr().out

    def test_unproved_target_aborts_without_submit(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _seed_ledger(tmp_path, submitted_at=None)
        monkeypatch.setattr(
            _railway_api,
            "prove_railway_deploy_target",
            Mock(side_effect=RailwayApiError("no app service")),
        )
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )

        deploy.assert_not_called()
        assert "could not prove its project" in capsys.readouterr().out

    @pytest.mark.parametrize("confirmed", [False, True])
    def test_production_apply_consent_gates_pinned_submission(
        self, tmp_path: Path, confirmed: bool, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # Drive the production entry (_execute_apply_steps → locked gates →
        # late confirmation → step 14) with a real config and a simulated
        # markerless link: decline submits nothing, confirm submits once to
        # the intent-bound target, and the prompt names that environment.
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="myapp", theme="showcase_react"
            ),
            modules={
                "blog": ModuleConfig(
                    name="blog",
                    options={"posts_per_page": 20},
                )
            },
            docker=DockerConfig(start=False, build=True),
        )
        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "blog": ModuleState(
                    name="blog",
                    options={"posts_per_page": 10},
                )
            },
        )
        StateManager(tmp_path).save(existing_state)
        delta = compute_delta(config, existing_state)
        delta.has_changes = True
        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=delta,
            had_existing_state=True,
            confirm_contract_adoption=True,
        )
        assert ctx.delta.has_changes is True
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        patches = (
            patch(
                "quickscale_cli.commands._context._attempt_provenance_repair_if_needed",
                Mock(),
            ),
            patch(
                "quickscale_cli.commands._context._refresh_context_after_lock",
                Mock(),
            ),
            patch(
                "quickscale_cli.commands._context._handle_delta_and_existing_state",
                Mock(),
            ),
            patch(
                "quickscale_cli.commands._context._context_needs_adoption_refresh",
                Mock(return_value=False),
            ),
            patch(
                "quickscale_cli.commands._state._warn_version_drift_for_apply",
                Mock(),
            ),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True, embedded_modules=[], failed_module=None
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
                return_value=Mock(success=True),
            ),
            patch(
                "quickscale_cli.commands._state._persist_state_snapshot",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_analytics_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_billing_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._run_post_generation_steps",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._run_migrations",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._save_project_state",
                return_value=True,
            ),
            patch("quickscale_cli.commands._finalize._display_next_steps", Mock()),
            patch.object(_finalize._types, "_AF5_DESTRUCTIVE_CONFIRM_BYPASS", False),
            patch("click.confirm", return_value=confirmed),
            patch(_DEPLOY_PATCH, deploy),
        )
        from contextlib import ExitStack

        with ExitStack() as stack:
            for patcher in patches:
                stack.enter_context(patcher)
            if confirmed:
                _steps._execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )
            else:
                with pytest.raises(click.Abort):
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        output = capsys.readouterr().out
        assert "'production'" in output
        if not confirmed:
            deploy.assert_not_called()
            ledger = LedgerManager(tmp_path).load()
            assert ledger is not None and ledger.intent is not None
            expected = build_apply_intent(
                config,
                deploy_requested=True,
                deploy_target=("project-1", "production", "service-1"),
            )
            assert ledger.intent.digest == expected.digest
        else:
            deploy.assert_called_once_with(
                project_path=tmp_path,
                service_name="myapp",
                project_id="project-1",
                environment_id="production",
                service_id="service-1",
            )


class TestIntentGatesWithoutLedger:
    """No recorded ledger + no pending work never reads provider state."""

    def _real_ctx(self, tmp_path: Path) -> SimpleNamespace:
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="myapp", theme="showcase_react"
            ),
            modules={},
            docker=DockerConfig(start=False, build=True),
        )
        return SimpleNamespace(
            qs_config=config,
            output_path=tmp_path,
            delta=SimpleNamespace(has_changes=False),
            discard_recovery=False,
            confirm_contract_adoption=False,
            acknowledge_contract_vintage=False,
            had_existing_state=True,
        )

    def test_recorded_check_without_ledger_never_probes_provider(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            _railway_cli,
            "get_railway_link_state",
            Mock(side_effect=AssertionError("must not read provider state")),
        )
        _apply_intent.enforce_recorded_apply_intent(
            self._real_ctx(tmp_path),  # type: ignore[arg-type]
            no_modules=False,
            no_docker=False,
            split_ref_overrides=None,
        )

    def test_main_gate_without_ledger_or_delta_never_probes_provider(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            _railway_cli,
            "get_railway_link_state",
            Mock(side_effect=AssertionError("must not read provider state")),
        )
        _apply_intent.enforce_apply_intent(
            self._real_ctx(tmp_path),  # type: ignore[arg-type]
            no_modules=False,
            no_docker=False,
            split_ref_overrides=None,
        )
        assert LedgerManager(tmp_path).load() is None


class TestChangedIntentDiscardCarry:
    """An unresolved submission may not move onto a different intent."""

    def test_changed_intent_discard_refuses_with_unresolved_submission(
        self, tmp_path: Path
    ) -> None:
        _seed_ledger(tmp_path, submitted_at=_MARKER_TIME)
        previous = LedgerManager(tmp_path).load()
        assert previous is not None and previous.intent is not None
        intent = Mock()
        intent.digest = "b" * 64
        intent.to_record.return_value = previous.intent
        ctx = SimpleNamespace(had_existing_state=True, output_path=tmp_path)
        with pytest.raises(click.Abort):
            _apply_intent._discard_and_rebind(
                ctx,
                intent,
                previous=previous,  # type: ignore[arg-type]
            )

        assert _marker(tmp_path) == _MARKER_TIME

    def test_pre_tracking_changed_intent_refuses_until_operator_edit(
        self, tmp_path: Path
    ) -> None:
        from dataclasses import replace as _replace

        _seed_ledger(tmp_path, submitted_at=None, tracking_format=0)
        previous = LedgerManager(tmp_path).load()
        assert previous is not None and previous.intent is not None
        new_record = ApplyIntentRecord(digest="b" * 64)
        intent = Mock()
        intent.digest = new_record.digest
        intent.to_record.return_value = new_record
        ctx = SimpleNamespace(had_existing_state=True, output_path=tmp_path)
        with pytest.raises(click.Abort):
            _apply_intent._discard_and_rebind(
                ctx,
                intent,
                previous=previous,  # type: ignore[arg-type]
            )

        # Operator follows the refusal guidance on the current ledger:
        # dashboard proof recorded by setting the tracking format to 1.
        edited = _replace(
            LedgerManager(tmp_path).load(), railway_deploy_tracking_format=1
        )
        LedgerManager(tmp_path).save(edited)
        _apply_intent._discard_and_rebind(
            ctx,
            intent,
            previous=edited,  # type: ignore[arg-type]
        )

        loaded = LedgerManager(tmp_path).load()
        assert loaded is not None and loaded.intent is not None
        assert loaded.intent.digest == new_record.digest
        assert loaded.railway_deploy_tracking_format == 1

    def _production_ctx(self, tmp_path: Path, *, discard: bool) -> ApplyContext:
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="myapp", theme="showcase_react"
            ),
            modules={"blog": ModuleConfig(name="blog", options={"posts_per_page": 20})},
            docker=DockerConfig(start=False, build=True),
        )
        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={"blog": ModuleState(name="blog", options={"posts_per_page": 10})},
        )
        StateManager(tmp_path).save(existing_state)
        delta = compute_delta(config, existing_state)
        delta.has_changes = True
        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=delta,
            has_pending_post_embed_recovery=True,
            had_existing_state=True,
            confirm_contract_adoption=True,
            discard_recovery=discard,
        )
        return ctx

    def _locked_entry_patches(
        self, deploy: Mock, *, patch_refresh: bool = False, real_persist: bool = False
    ):
        from contextlib import ExitStack

        stack = ExitStack()
        patchers: tuple = ()
        if patch_refresh:
            patchers += (
                patch(
                    "quickscale_cli.commands._context._refresh_context_after_lock",
                    Mock(),
                ),
            )
        for patcher in patchers + (
            patch(
                "quickscale_cli.commands._context._attempt_provenance_repair_if_needed",
                Mock(),
            ),
            patch(
                "quickscale_cli.commands._context._handle_delta_and_existing_state",
                Mock(),
            ),
            patch(
                "quickscale_cli.commands._context._context_needs_adoption_refresh",
                Mock(return_value=False),
            ),
            patch(
                "quickscale_cli.commands._state._warn_version_drift_for_apply",
                Mock(),
            ),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True, embedded_modules=[], failed_module=None
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
                return_value=Mock(success=True),
            ),
            patch(
                "quickscale_cli.commands._state._persist_state_snapshot",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_analytics_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_billing_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._run_post_generation_steps",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._run_migrations",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._save_project_state",
                return_value=True,
            ),
            patch("quickscale_cli.commands._finalize._display_next_steps", Mock()),
            patch.object(_finalize._types, "_AF5_DESTRUCTIVE_CONFIRM_BYPASS", True),
            patch(_DEPLOY_PATCH, deploy),
        ):
            stack.enter_context(patcher)
        return stack

    def test_legacy_snapshot_not_published_when_discard_refused(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        import yaml as _yaml

        ctx = self._production_ctx(tmp_path, discard=True)
        # Let the real post-lock refresh reach the recorded gate: the
        # installed Blog manifest it loads must exist in the bare project.
        blog_dir = tmp_path / "modules" / "blog"
        blog_dir.mkdir(parents=True)
        (blog_dir / "module.yml").write_text(
            "name: blog\nversion: '0.91.0'\n", encoding="utf-8"
        )
        # The real snapshot write is restored inside the patch block below.
        legacy_document = {
            "version": "1",
            "project": {
                "slug": "myapp",
                "package": "myapp",
                "theme": "showcase_react",
                "created_at": "2025-01-01T00:00:00",
                "last_applied": "2025-01-01T00:00:00",
            },
            "modules": {},
            "git_index_checkpoint": "abc123",
        }
        (tmp_path / ".quickscale" / "apply-recovery.yml").write_text(
            _yaml.safe_dump(legacy_document, sort_keys=False)
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        ledger_bytes = (tmp_path / ".quickscale" / "apply-recovery.yml").read_bytes()
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with self._locked_entry_patches(deploy):
            # Leave the real snapshot write in place: if the refusal moved
            # after publication, state.yml bytes would change and fail below.
            # Plain assignment (the patch exit restores the real function);
            # monkeypatch here would leak the mock into later tests.
            _state._persist_state_snapshot = _REAL_PERSIST_STATE_SNAPSHOT
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )

        deploy.assert_not_called()
        assert "Cannot discard recovery while an earlier Railway submission" in (
            capsys.readouterr().err
        )
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (
            tmp_path / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes

    def test_reconciled_legacy_retry_finishes_without_submitting(
        self, tmp_path: Path
    ) -> None:
        from dataclasses import replace as _replace

        ctx = self._production_ctx(tmp_path, discard=False)
        old_record = build_apply_intent(
            ctx.qs_config, deploy_requested=True
        ).to_record()
        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="tree-id",
                resume_checkpoint=ResumeCheckpoint(
                    resume_step_id="railway deploy", checkpoint_tree_id="tree-id"
                ),
                intent=old_record,
                railway_deploy_tracking_format=0,
            )
        )
        # Operator edit prescribed by the legacy refusal, on dashboard proof
        # the old deployment exists: advance the cursor past step 14 and
        # stamp the tracking format. The plain retry must finish the old
        # operation without submitting again.
        edited = _replace(
            LedgerManager(tmp_path).load(),
            resume_checkpoint=ResumeCheckpoint(
                resume_step_id="authoritative state persistence",
                checkpoint_tree_id="tree-id",
            ),
            railway_deploy_tracking_format=1,
        )
        LedgerManager(tmp_path).save(edited)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with self._locked_entry_patches(deploy, patch_refresh=True):
            _steps._execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )

        deploy.assert_not_called()

    def test_reconciled_unidentified_ledger_finishes_without_submitting(
        self, tmp_path: Path
    ) -> None:
        from dataclasses import replace as _replace

        ctx = self._production_ctx(tmp_path, discard=False)
        # An unidentified ledger proves nothing about desired work, so it
        # may only finish when the delta is empty: align applied state
        # with the desired config before the retry.
        aligned = StateManager(tmp_path).load()
        assert aligned is not None
        aligned.modules["blog"].options = {"posts_per_page": 20}
        StateManager(tmp_path).save(aligned)
        ctx.existing_state = aligned
        ctx.delta = compute_delta(ctx.qs_config, aligned)
        assert ctx.delta.has_changes is False
        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="tree-id",
                resume_checkpoint=ResumeCheckpoint(
                    resume_step_id="railway deploy", checkpoint_tree_id="tree-id"
                ),
                railway_deploy_tracking_format=0,
            )
        )
        edited = _replace(
            LedgerManager(tmp_path).load(),
            resume_checkpoint=ResumeCheckpoint(
                resume_step_id="authoritative state persistence",
                checkpoint_tree_id="tree-id",
            ),
            railway_deploy_tracking_format=1,
        )
        LedgerManager(tmp_path).save(edited)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with self._locked_entry_patches(deploy, patch_refresh=True):
            _steps._execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )

        deploy.assert_not_called()

    def test_proved_negative_retry_submits_once_pinned(self, tmp_path: Path) -> None:
        from dataclasses import replace as _replace

        ctx = self._production_ctx(tmp_path, discard=False)
        old_record = build_apply_intent(
            ctx.qs_config, deploy_requested=True
        ).to_record()
        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="tree-id",
                resume_checkpoint=ResumeCheckpoint(
                    resume_step_id="railway deploy", checkpoint_tree_id="tree-id"
                ),
                intent=old_record,
                railway_deploy_tracking_format=0,
            )
        )
        # Proved-negative edit: stamp the format only, cursor stays at the
        # deploy step; the plain retry may submit to the bound target.
        edited = _replace(
            LedgerManager(tmp_path).load(), railway_deploy_tracking_format=1
        )
        LedgerManager(tmp_path).save(edited)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with self._locked_entry_patches(deploy, patch_refresh=True):
            _steps._execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )

        deploy.assert_called_once_with(
            project_path=tmp_path,
            service_name="myapp",
            project_id="project-1",
            environment_id="production",
            service_id="service-1",
        )

    def test_reconciled_retry_refuses_dropped_adoption_flag_before_writes(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        ctx = self._production_ctx(tmp_path, discard=False)
        ctx.confirm_contract_adoption = False
        old_record = build_apply_intent(
            ctx.qs_config, deploy_requested=True
        ).to_record()
        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="tree-id",
                resume_checkpoint=ResumeCheckpoint(
                    resume_step_id="authoritative state persistence",
                    checkpoint_tree_id="tree-id",
                ),
                intent=old_record,
                railway_deploy_tracking_format=1,
                confirm_contract_adoption=True,
            )
        )
        config_bytes = b"version: '1'\n"
        (tmp_path / "quickscale.yml").write_bytes(config_bytes)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with (
            self._locked_entry_patches(deploy, patch_refresh=True),
            patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked,
            pytest.raises(click.Abort),
        ):
            _steps._execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )

        locked.assert_not_called()
        deploy.assert_not_called()
        assert "--confirm-contract-adoption" in capsys.readouterr().err
        assert (tmp_path / "quickscale.yml").read_bytes() == config_bytes

    def test_stale_cursor_proved_negative_retry_submits(self, tmp_path: Path) -> None:
        from dataclasses import replace as _replace

        ctx = self._production_ctx(tmp_path, discard=False)
        old_record = build_apply_intent(
            ctx.qs_config, deploy_requested=True
        ).to_record()
        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="tree-id",
                resume_checkpoint=ResumeCheckpoint(
                    resume_step_id="database migrations",
                    checkpoint_tree_id="tree-id",
                ),
                intent=old_record,
                railway_deploy_tracking_format=0,
            )
        )
        edited = _replace(
            LedgerManager(tmp_path).load(), railway_deploy_tracking_format=1
        )
        LedgerManager(tmp_path).save(edited)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with self._locked_entry_patches(deploy, patch_refresh=True):
            _steps._execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )

        deploy.assert_called_once_with(
            project_path=tmp_path,
            service_name="myapp",
            project_id="project-1",
            environment_id="production",
            service_id="service-1",
        )

    def test_unidentified_reconciled_changed_config_refuses(
        self, tmp_path: Path
    ) -> None:
        ctx = self._production_ctx(tmp_path, discard=False)
        # _production_ctx leaves a real delta (posts_per_page 10 -> 20):
        # an unidentified ledger cannot prove that work belongs to the
        # interrupted operation, so finishing must refuse.
        assert ctx.delta.has_changes is True
        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="tree-id",
                resume_checkpoint=ResumeCheckpoint(
                    resume_step_id="authoritative state persistence",
                    checkpoint_tree_id="tree-id",
                ),
                railway_deploy_tracking_format=1,
            )
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with (
            self._locked_entry_patches(deploy, patch_refresh=True),
            pytest.raises(click.Abort),
        ):
            _steps._execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )

        deploy.assert_not_called()
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes

    def test_reconciled_negative_retry_rebinds_bound_target(
        self, tmp_path: Path
    ) -> None:
        from dataclasses import replace as _replace

        ctx = self._production_ctx(tmp_path, discard=False)
        old_record = build_apply_intent(
            ctx.qs_config, deploy_requested=True
        ).to_record()
        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="tree-id",
                resume_checkpoint=ResumeCheckpoint(
                    resume_step_id="railway deploy", checkpoint_tree_id="tree-id"
                ),
                intent=old_record,
                railway_deploy_tracking_format=0,
            )
        )
        edited = _replace(
            LedgerManager(tmp_path).load(), railway_deploy_tracking_format=1
        )
        LedgerManager(tmp_path).save(edited)
        _apply_intent.enforce_apply_intent(
            ctx,
            no_modules=False,
            no_docker=False,
            split_ref_overrides=None,
        )

        loaded = LedgerManager(tmp_path).load()
        assert loaded is not None and loaded.intent is not None
        expected = build_apply_intent(
            ctx.qs_config,
            deploy_requested=True,
            deploy_target=("project-1", "production", "service-1"),
        ).to_record()
        assert loaded.intent.digest == expected.digest
        assert loaded.resume_checkpoint is not None
        assert loaded.resume_checkpoint.resume_step_id == "railway deploy"

    def test_same_intent_discard_still_carries_submission(self, tmp_path: Path) -> None:
        _seed_ledger(tmp_path, submitted_at=_MARKER_TIME)
        previous = LedgerManager(tmp_path).load()
        assert previous is not None and previous.intent is not None
        intent = Mock()
        intent.digest = previous.intent.digest
        intent.to_record.return_value = previous.intent
        ctx = SimpleNamespace(had_existing_state=True, output_path=tmp_path)
        _apply_intent._discard_and_rebind(
            ctx,
            intent,
            previous=previous,  # type: ignore[arg-type]
        )

        assert _marker(tmp_path) == _MARKER_TIME


class TestLegacyRailwayConsistency:
    """One cached read decides legacy ambiguity across recovery and execution."""

    def test_unknown_recovery_read_refuses_despite_later_linked_read(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _seed_ledger(tmp_path, submitted_at=None, tracking_format=0)
        (tmp_path / ".railway").rmdir()
        lookup = Mock(side_effect=[RailwayLinkState.UNKNOWN, RailwayLinkState.LINKED])
        monkeypatch.setattr(_railway_cli, "get_railway_link_state", lookup)
        ctx = _ctx(tmp_path)
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        checkpointed: list[str] = []
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _run_final_steps(ctx, checkpointed)

        deploy.assert_not_called()
        assert checkpointed == []

    def test_exec_refuses_on_cached_unknown_despite_linked_reread(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seed_ledger(tmp_path, submitted_at=None, tracking_format=0)
        (tmp_path / ".railway").rmdir()
        ctx = _ctx(tmp_path)
        ctx.railway_link_state = RailwayLinkState.UNKNOWN
        deploy = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with patch(_DEPLOY_PATCH, deploy), pytest.raises(click.Abort):
            _finalize._exec_step_railway_deploy(
                ctx,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                checkpoint_tree_id="tree-id",
            )

        deploy.assert_not_called()
        assert "predates Railway submission tracking" in capsys.readouterr().out
