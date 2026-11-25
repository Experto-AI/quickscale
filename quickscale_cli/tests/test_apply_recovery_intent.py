"""Pre-effect apply-intent enforcement and recovery binding (SA347b)."""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import click
import pytest

import quickscale_cli.commands._split_refs as _split_refs
import quickscale_cli.commands._steps as _steps
from quickscale_cli.commands import _apply_intent
from quickscale_cli.commands._types import ApplyContext, EmbedModulesResult
from quickscale_core.apply import (
    APPLY_STEPS,
    ApplyIntentError,
    ApplyIntentRecord,
    LedgerManager,
    LedgerError,
    RecoveryLedger,
    ResumeCheckpoint,
    StepProgress,
    build_apply_intent,
)
from quickscale_core.project_state_hashes import hash_managed_file
from quickscale_core.schema.config_schema import (
    DockerConfig,
    ModuleConfig,
    ProjectConfig,
    QuickScaleConfig,
)
from quickscale_core.schema.state_schema import (
    ManagedFileRecord,
    ModuleState,
    ProjectState,
    QuickScaleState,
    StateManager,
)
from quickscale_core.utils.git_naming import resolve_split_branch


def _config(
    *,
    modules: dict[str, ModuleConfig] | None = None,
    docker_start: bool = False,
    docker_build: bool = True,
) -> QuickScaleConfig:
    return QuickScaleConfig(
        version="1",
        project=ProjectConfig(slug="demo", package="demo", theme="showcase_react"),
        modules=modules or {},
        docker=DockerConfig(start=docker_start, build=docker_build),
    )


def _analytics(enabled: bool = True) -> dict[str, ModuleConfig]:
    return {
        "analytics": ModuleConfig(
            name="analytics",
            options={"enabled": enabled, "provider": "posthog"},
        )
    }


def _seed_ledger(
    project_path: Path,
    *,
    config: QuickScaleConfig,
    execution: dict[str, object] | None = None,
    resume_step: str = APPLY_STEPS[4].step_id,
) -> ApplyIntentRecord:
    record = build_apply_intent(config, **(execution or {})).to_record()
    steps = [step for step in APPLY_STEPS if step.order < 5]
    LedgerManager(project_path).save(
        RecoveryLedger(
            git_index_checkpoint="abc123",
            resume_checkpoint=ResumeCheckpoint(
                resume_step_id=resume_step,
                checkpoint_tree_id="abc123",
            ),
            step_progress={
                step.step_id: StepProgress(step_id=step.step_id, status="completed")
                for step in steps
            },
            intent=record,
        )
    )
    return record


def _ctx(
    tmp_path: Path,
    config: QuickScaleConfig,
    *,
    pending: bool = True,
    discard: bool = False,
    delta_changes: bool = True,
    existing_state: QuickScaleState | None = None,
) -> ApplyContext:
    return ApplyContext(
        config_path=tmp_path / "quickscale.yml",
        qs_config=config,
        output_path=tmp_path,
        state_manager=Mock(),
        existing_state=existing_state,
        manifests={},
        delta=SimpleNamespace(has_changes=delta_changes, modules_to_add=[]),
        has_pending_post_embed_recovery=pending,
        had_existing_state=existing_state is not None,
        discard_recovery=discard,
    )


def _enforce(ctx: ApplyContext, *, no_modules: bool = False, no_docker: bool = False):
    return _apply_intent.enforce_apply_intent(
        ctx,
        no_modules=no_modules,
        no_docker=no_docker,
        split_ref_overrides=None,
    )


class TestIntentBinding:
    """A fresh invocation binds before its first effect."""

    def test_fresh_apply_binds_intent_without_a_checkpoint(
        self, tmp_path: Path
    ) -> None:
        config = _config(modules=_analytics())
        ctx = _ctx(tmp_path, config, pending=False)

        _enforce(ctx)

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.intent == build_apply_intent(config).to_record()
        assert ledger.resume_checkpoint is None
        assert ledger.step_progress is None
        assert ledger.git_index_checkpoint == "pending"
        assert ctx.has_pending_post_embed_recovery is False

    def test_no_delta_fresh_apply_leaves_no_recovery_artifact(
        self, tmp_path: Path
    ) -> None:
        ctx = _ctx(tmp_path, _config(), pending=False, delta_changes=False)

        _enforce(ctx)

        assert not LedgerManager(tmp_path).ledger_file.exists()

    def test_pending_recovery_without_state_cannot_be_regenerated(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        ctx = _ctx(tmp_path, _config(), pending=True, existing_state=None)
        user_file = tmp_path / "user-owned.txt"
        user_file.write_text("keep\n")

        with patch(
            "quickscale_cli.commands._generation._generate_new_project"
        ) as generate:
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps(
                    ctx,
                    force=True,
                    no_docker=False,
                    no_modules=False,
                )

        generate.assert_not_called()
        assert user_file.read_text() == "keep\n"
        assert "pending apply recovery" in capsys.readouterr().err.lower()

    def test_discard_allows_regeneration_with_a_pending_record(
        self, tmp_path: Path
    ) -> None:
        config = _config()
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=None,
            discard=True,
        )

        with (
            patch(
                "quickscale_cli.commands._generation._generate_new_project"
            ) as generate,
            patch("quickscale_cli.commands._git_ops._init_git_with_config"),
            patch("quickscale_cli.commands._state._warn_version_drift_for_apply"),
            patch("quickscale_core.advisory_lock.AdvisoryLock", Mock()),
            patch("quickscale_cli.commands._context._refresh_context_after_lock"),
            patch("quickscale_cli.commands._context._handle_delta_and_existing_state"),
            patch(
                "quickscale_cli.commands._context._context_needs_adoption_refresh",
                Mock(return_value=False),
            ),
            patch("quickscale_cli.commands._steps._execute_apply_steps_locked"),
        ):
            _steps._execute_apply_steps(
                ctx,
                force=True,
                no_docker=False,
                no_modules=False,
            )

        generate.assert_called_once()
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.intent == build_apply_intent(config).to_record()

    def test_bind_failure_aborts_before_effects(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        ctx = _ctx(tmp_path, _config(), pending=False)
        monkeypatch.setattr(
            _apply_intent._state, "_bind_apply_intent", lambda *a, **k: False
        )

        with pytest.raises(click.Abort):
            _enforce(ctx)

        assert "Failed to record the apply intent" in capsys.readouterr().err

    def test_intent_build_failure_aborts_before_effects(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        ctx = _ctx(tmp_path, _config(), pending=False)

        def _raise(*args, **kwargs):
            raise ApplyIntentError("unsupported value")

        monkeypatch.setattr(_apply_intent._apply, "build_apply_intent", _raise)

        with pytest.raises(click.Abort):
            _enforce(ctx)

        assert "Cannot prepare the apply intent" in capsys.readouterr().err

    def test_unreadable_or_downgraded_ledger_refuses_before_effects(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / ".quickscale").mkdir()
        (tmp_path / ".quickscale" / "apply-recovery.yml").write_text(
            "intent:\n"
            "  format: 99\n"
            f"  digest: {'a' * 64}\n"
            'git_index_checkpoint: "abc123"\n'
        )
        ctx = _ctx(tmp_path, _config(), pending=True)

        with pytest.raises(click.Abort):
            _enforce(ctx)

        error = capsys.readouterr().err
        assert "Failed to load .quickscale/apply-recovery.yml" in error
        assert "newer QuickScale" in error


class TestSameIntentResume:
    """Matching progress is accepted and left untouched."""

    def test_same_intent_is_accepted_without_rewriting_the_ledger(
        self, tmp_path: Path
    ) -> None:
        config = _config(modules=_analytics())
        record = _seed_ledger(tmp_path, config=config)
        before = LedgerManager(tmp_path).load()
        assert before is not None
        ctx = _ctx(tmp_path, config, pending=True)

        _enforce(ctx)

        after = LedgerManager(tmp_path).load()
        assert after is not None
        assert after.intent == record
        assert after.resume_checkpoint == before.resume_checkpoint
        assert after.step_progress == before.step_progress
        assert after.git_index_checkpoint == "abc123"
        assert ctx.has_pending_post_embed_recovery is True

    def test_same_intent_gate_preserves_state_hashes_and_user_edits(
        self, tmp_path: Path
    ) -> None:
        config = _config(modules=_analytics())
        _seed_ledger(tmp_path, config=config)
        managed = tmp_path / "demo" / "settings" / "modules.py"
        managed.parent.mkdir(parents=True)
        managed.write_text("# generated\n")
        user_file = tmp_path / "demo" / "views.py"
        user_file.write_text("# user-owned edit\n")
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=["sa201-throttling"],
            ),
            managed_files={
                "demo/settings/modules.py": ManagedFileRecord(
                    path="demo/settings/modules.py",
                    hash=hash_managed_file(managed),
                )
            },
        )
        StateManager(tmp_path).save(state)
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        ctx = _ctx(tmp_path, config, pending=True, existing_state=state)

        _enforce(ctx)

        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert managed.read_text() == "# generated\n"
        assert user_file.read_text() == "# user-owned edit\n"

    def test_bulk_split_refs_identical_resume_is_accepted(self, tmp_path: Path) -> None:
        config = _config(modules=_analytics())
        full_map = {
            module_name: resolve_split_branch(module_name)
            for module_name in sorted(config.modules)
        }
        _seed_ledger(tmp_path, config=config, execution={"split_refs": full_map})
        ctx = _ctx(tmp_path, config, pending=True)

        _apply_intent.enforce_apply_intent(
            ctx,
            no_modules=False,
            no_docker=False,
            split_ref_overrides={},
            split_refs_from_branches=True,
        )

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.intent is not None

    def test_explicit_split_ref_identical_resume_is_accepted(
        self, tmp_path: Path
    ) -> None:
        config = _config(modules=_analytics())
        refs = {"analytics": "splits/analytics-module"}
        _seed_ledger(tmp_path, config=config, execution={"split_refs": refs})
        ctx = _ctx(tmp_path, config, pending=True)

        _apply_intent.enforce_apply_intent(
            ctx,
            no_modules=False,
            no_docker=False,
            split_ref_overrides=refs,
        )

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.intent is not None

    def test_explicit_split_ref_change_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config = _config(modules=_analytics())
        _seed_ledger(
            tmp_path,
            config=config,
            execution={"split_refs": {"analytics": "splits/analytics-module"}},
        )
        ctx = _ctx(tmp_path, config, pending=True)

        with pytest.raises(click.Abort):
            _apply_intent.enforce_apply_intent(
                ctx,
                no_modules=False,
                no_docker=False,
                split_ref_overrides={"analytics": "feature/changed"},
            )

        assert "Cannot resume this apply" in capsys.readouterr().err


class TestRecoverySplitRefCoverage:
    """Explicit refs for already-embedded modules survive a recovery resume."""

    def _installed_state(self) -> QuickScaleState:
        return QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={"analytics": ModuleState(name="analytics")},
        )

    def test_recovery_resume_accepts_an_installed_explicit_ref(
        self, tmp_path: Path
    ) -> None:
        ctx = _ctx(
            tmp_path,
            _config(modules=_analytics()),
            pending=True,
            existing_state=self._installed_state(),
        )
        ctx.delta = SimpleNamespace(has_changes=False, modules_to_add=[])

        _split_refs._validate_split_ref_override_coverage(
            ctx,
            {"analytics": "splits/analytics-module"},
            no_modules=False,
        )

    def test_recovery_resume_rejects_an_unknown_explicit_ref(
        self, tmp_path: Path
    ) -> None:
        ctx = _ctx(
            tmp_path,
            _config(modules=_analytics()),
            pending=True,
            existing_state=self._installed_state(),
        )
        ctx.delta = SimpleNamespace(has_changes=False, modules_to_add=[])

        with pytest.raises(click.UsageError, match="unknown modules"):
            _split_refs._validate_split_ref_override_coverage(
                ctx,
                {"blog": "splits/blog-module"},
                no_modules=False,
            )


class TestChangedIntentRefusal:
    """Changed intent cannot reach suffix effects or success."""

    @pytest.mark.parametrize("step", APPLY_STEPS, ids=lambda step: step.step_id)
    def test_mutable_option_change_is_refused_at_every_boundary(
        self,
        tmp_path: Path,
        step,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _seed_ledger(
            tmp_path,
            config=_config(modules=_analytics(enabled=True)),
            resume_step=step.step_id,
        )
        ctx = _ctx(
            tmp_path,
            _config(modules=_analytics(enabled=False)),
            pending=True,
        )

        with pytest.raises(click.Abort):
            _enforce(ctx)

        error = capsys.readouterr().err
        assert "Cannot resume this apply" in error
        assert "--discard-recovery" in error

    def test_added_module_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seed_ledger(tmp_path, config=_config(modules=_analytics()))
        added = _analytics()
        added["blog"] = ModuleConfig(name="blog", options={})
        ctx = _ctx(tmp_path, _config(modules=added), pending=True)

        with pytest.raises(click.Abort):
            _enforce(ctx)

        assert "Cannot resume this apply" in capsys.readouterr().err

    def test_changed_execution_choice_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seed_ledger(tmp_path, config=_config())
        ctx = _ctx(tmp_path, _config(), pending=True)

        with pytest.raises(click.Abort):
            _enforce(ctx, no_docker=True)

        assert "Cannot resume this apply" in capsys.readouterr().err

    def test_changed_split_ref_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seed_ledger(tmp_path, config=_config(modules=_analytics()))
        ctx = _ctx(tmp_path, _config(modules=_analytics()), pending=True)

        with pytest.raises(click.Abort):
            _apply_intent.enforce_apply_intent(
                ctx,
                no_modules=False,
                no_docker=False,
                split_ref_overrides={"analytics": "splits/analytics-module"},
            )

        assert "Cannot resume this apply" in capsys.readouterr().err

    def test_new_railway_link_is_an_execution_choice_change(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seed_ledger(tmp_path, config=_config())
        (tmp_path / ".railway").mkdir()
        ctx = _ctx(tmp_path, _config(), pending=True)

        with pytest.raises(click.Abort):
            _enforce(ctx)

        assert "Cannot resume this apply" in capsys.readouterr().err

    def test_legacy_ledger_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="abc123",
                resume_checkpoint=ResumeCheckpoint(
                    resume_step_id=APPLY_STEPS[4].step_id
                ),
            )
        )
        ctx = _ctx(tmp_path, _config(), pending=True)

        with pytest.raises(click.Abort):
            _enforce(ctx)

        error = capsys.readouterr().err
        assert "does not identify the configuration" in error
        assert "--discard-recovery" in error


class TestDiscardRecovery:
    """The explicit fresh-plan path removes only the recovery pointer."""

    def test_discard_rebinds_the_current_intent_and_forces_step_one(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = _config(modules=_analytics(enabled=True))
        _seed_ledger(tmp_path, config=old)
        current = _config(modules=_analytics(enabled=False))
        ctx = _ctx(tmp_path, current, pending=True, discard=True)

        _enforce(ctx)

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.intent == build_apply_intent(current).to_record()
        assert ledger.resume_checkpoint is None
        assert ledger.step_progress is None
        assert ledger.git_index_checkpoint == "pending"
        assert ctx.has_pending_post_embed_recovery is True
        assert "Discarding the recorded apply recovery" in capsys.readouterr().out

    def test_discard_with_no_delta_still_forces_a_fresh_run(
        self, tmp_path: Path
    ) -> None:
        _seed_ledger(tmp_path, config=_config(modules=_analytics(enabled=True)))
        current = _config(modules=_analytics(enabled=False))
        ctx = _ctx(
            tmp_path,
            current,
            pending=True,
            discard=True,
            delta_changes=False,
        )

        _enforce(ctx)

        assert ctx.has_pending_post_embed_recovery is True
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.intent == build_apply_intent(current).to_record()


@contextmanager
def _patched_apply_entry(*, patch_split_coverage: bool = True):
    """Patch the non-target collaborators of the outer apply-step entry."""
    with ExitStack() as stack:
        yield {
            "drift": stack.enter_context(
                patch(
                    "quickscale_cli.commands._state._warn_version_drift_for_apply",
                    Mock(),
                )
            ),
            "refresh": stack.enter_context(
                patch(
                    "quickscale_cli.commands._context._refresh_context_after_lock",
                    Mock(),
                )
            ),
            "split_coverage": (
                stack.enter_context(
                    patch(
                        "quickscale_cli.commands._split_refs._validate_split_ref_override_coverage",
                        Mock(),
                    )
                )
                if patch_split_coverage
                else None
            ),
            "provenance": stack.enter_context(
                patch(
                    "quickscale_cli.commands._context._attempt_provenance_repair_if_needed",
                    Mock(),
                )
            ),
            "handle_delta": stack.enter_context(
                patch(
                    "quickscale_cli.commands._context._handle_delta_and_existing_state",
                    Mock(),
                )
            ),
            "adoption_refresh": stack.enter_context(
                patch(
                    "quickscale_cli.commands._context._context_needs_adoption_refresh",
                    Mock(return_value=False),
                )
            ),
            "lock": stack.enter_context(
                patch("quickscale_core.advisory_lock.AdvisoryLock", Mock())
            ),
        }


class TestLegacyRecoveryPreflight:
    """A legacy ledger is refused before its snapshot migration writes state."""

    def _legacy_ledger(self, tmp_path: Path) -> None:
        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="abc123",
                resume_checkpoint=ResumeCheckpoint(
                    resume_step_id=APPLY_STEPS[4].step_id
                ),
            )
        )

    def _state(self) -> QuickScaleState:
        return QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={},
        )

    def test_refused_before_refresh_and_state_is_byte_identical(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        state = self._state()
        StateManager(tmp_path).save(state)
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        self._legacy_ledger(tmp_path)
        ctx = _ctx(tmp_path, _config(), pending=True, existing_state=state)
        refresh = Mock()

        with (
            patch("quickscale_cli.commands._state._warn_version_drift_for_apply"),
            patch("quickscale_core.advisory_lock.AdvisoryLock", Mock()),
            patch(
                "quickscale_cli.commands._context._refresh_context_after_lock",
                refresh,
            ),
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )

        refresh.assert_not_called()
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert "does not identify" in capsys.readouterr().err

    def test_discard_keeps_the_legacy_migration_path(self, tmp_path: Path) -> None:
        state = self._state()
        StateManager(tmp_path).save(state)
        self._legacy_ledger(tmp_path)
        ctx = _ctx(
            tmp_path,
            _config(),
            pending=True,
            existing_state=state,
            discard=True,
        )
        refresh = Mock()

        with (
            patch("quickscale_cli.commands._state._warn_version_drift_for_apply"),
            patch("quickscale_core.advisory_lock.AdvisoryLock", Mock()),
            patch(
                "quickscale_cli.commands._context._refresh_context_after_lock",
                refresh,
            ),
            patch("quickscale_cli.commands._context._handle_delta_and_existing_state"),
            patch(
                "quickscale_cli.commands._context._context_needs_adoption_refresh",
                Mock(return_value=False),
            ),
            patch("quickscale_cli.commands._steps._execute_apply_steps_locked"),
        ):
            _steps._execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )

        refresh.assert_called_once()
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.intent == build_apply_intent(_config()).to_record()
        assert ledger.resume_checkpoint is None


class TestApplyEntryGate:
    """The real outer apply path reaches the gate before suffix work."""

    def _existing_state(self) -> QuickScaleState:
        return QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={},
        )

    def test_mismatched_intent_stops_before_locked_steps(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _seed_ledger(tmp_path, config=_config(modules=_analytics(enabled=True)))
        ctx = _ctx(
            tmp_path,
            _config(modules=_analytics(enabled=False)),
            pending=True,
            existing_state=self._existing_state(),
        )
        with _patched_apply_entry() as entry:
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.Abort):
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        entry["handle_delta"].assert_not_called()
        entry["provenance"].assert_not_called()
        assert "Cannot resume this apply" in capsys.readouterr().err

    def test_same_intent_reaches_the_resume_path(self, tmp_path: Path) -> None:
        config = _config(modules=_analytics())
        _seed_ledger(tmp_path, config=config)
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=self._existing_state(),
        )
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                _steps._execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )

        locked.assert_called_once()
        assert locked.call_args.kwargs["has_pending_post_embed_recovery"] is True

    def test_discard_recovery_reaches_a_fresh_path(self, tmp_path: Path) -> None:
        _seed_ledger(tmp_path, config=_config(modules=_analytics(enabled=True)))
        current = _config(modules=_analytics(enabled=False))
        ctx = _ctx(
            tmp_path,
            current,
            pending=True,
            discard=True,
            existing_state=self._existing_state(),
        )
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                _steps._execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )

        locked.assert_called_once()
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.intent == build_apply_intent(current).to_record()
        assert ledger.resume_checkpoint is None

    def test_bulk_split_ref_resume_passes_real_expansion_and_coverage(
        self, tmp_path: Path
    ) -> None:
        config = _config(modules=_analytics())
        full_map = {
            module_name: resolve_split_branch(module_name)
            for module_name in sorted(config.modules)
        }
        _seed_ledger(tmp_path, config=config, execution={"split_refs": full_map})
        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={"analytics": ModuleState(name="analytics")},
        )
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=existing_state,
        )
        ctx.delta = SimpleNamespace(has_changes=False, modules_to_add=[])

        with _patched_apply_entry(patch_split_coverage=False):
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                _steps._execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    split_refs_from_branches=True,
                )

        locked.assert_called_once()
        assert locked.call_args.kwargs["split_ref_overrides"] == {}

    def test_explicit_split_ref_resume_passes_real_coverage(
        self, tmp_path: Path
    ) -> None:
        config = _config(modules=_analytics())
        refs = {"analytics": "splits/analytics-module"}
        _seed_ledger(tmp_path, config=config, execution={"split_refs": refs})
        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={"analytics": ModuleState(name="analytics")},
        )
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=existing_state,
        )
        ctx.delta = SimpleNamespace(has_changes=False, modules_to_add=[])

        with _patched_apply_entry(patch_split_coverage=False):
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                _steps._execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    split_ref_overrides=refs,
                )

        locked.assert_called_once()
        assert locked.call_args.kwargs["split_ref_overrides"] == refs


class TestSameIntentLateConfirmation:
    """A same-intent resume still stops at the destructive/remote confirmation."""

    def test_failed_prestartup_checkpoint_prevents_docker(self, tmp_path: Path) -> None:
        config = _config(docker_start=True)
        _seed_ledger(tmp_path, config=config, resume_step=APPLY_STEPS[10].step_id)
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
        )
        StateManager(tmp_path).save(state)
        manager = LedgerManager(tmp_path)
        before = manager.ledger_file.read_bytes()
        ctx = _ctx(tmp_path, config, existing_state=state)
        with (
            patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
            patch(
                "quickscale_cli.commands._finalize._confirm_destructive_remote_phase"
            ),
            patch("quickscale_cli.commands._finalize._exec_step_apply_mutable_config"),
            patch("quickscale_cli.commands._steps._run_docker_startup_step") as startup,
            patch(
                "quickscale_core.apply.ApplyExecutor.checkpoint_step",
                side_effect=LedgerError("injected write failure"),
            ) as checkpoint,
        ):
            with pytest.raises(click.ClickException, match="Docker was not started"):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )
        assert checkpoint.call_args.args == (APPLY_STEPS[10],)
        startup.assert_not_called()
        assert manager.ledger_file.read_bytes() == before

    @pytest.mark.parametrize("image_changed", [False, True])
    def test_compose_model_digest_alone_does_not_authorize_resume(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, image_changed: bool
    ) -> None:
        from quickscale_cli.commands import _steps_docker
        from quickscale_cli.utils import docker_utils

        compose = tmp_path / "compose.yaml"
        compose.write_text('services:\n  backend:\n    image: "${TEST_IMAGE}"\n')
        monkeypatch.setenv("COMPOSE_FILE", str(compose))
        monkeypatch.setenv("TEST_IMAGE", "example:original")
        identity = docker_utils.resolve_compose_identity(
            tmp_path, environment=dict(os.environ)
        )
        assert identity is not None
        config = _config(docker_start=True)
        _seed_ledger(tmp_path, config=config, resume_step=APPLY_STEPS[12].step_id)
        manager = LedgerManager(tmp_path)
        ledger = manager.load()
        assert ledger is not None
        ledger.docker_evidence = {
            "fingerprint": identity.config_digest,
            "environment": {docker_utils.IMAGE_REFERENCE_ENV_VAR: "example:original"},
        }
        manager.save(ledger)
        ctx = _ctx(tmp_path, config)
        checkpoint = Mock()
        if image_changed:
            monkeypatch.setenv("TEST_IMAGE", "example:changed")
        current = docker_utils.resolve_compose_identity(
            tmp_path, environment=dict(os.environ)
        )
        assert current is not None
        assert (current.config_digest != identity.config_digest) == image_changed
        with patch(
            "quickscale_cli.commands._git_ops._run_command", return_value=(True, "")
        ) as child:
            with pytest.raises(click.Abort):
                _steps_docker._run_migration_step(
                    ctx,
                    post_embed_state=None,
                    checkpoint_tree_id="abc123",
                    should_auto_start_docker=True,
                    docker_started=None,
                    should_run_local_migrations=False,
                    should_run=lambda _: True,
                    checkpoint_step=checkpoint,
                )
            child.assert_not_called()
            checkpoint.assert_not_called()
        after = manager.load()
        assert after is not None and after.resume_checkpoint is not None
        assert after.resume_checkpoint.resume_step_id == APPLY_STEPS[12].step_id

    def test_missing_docker_evidence_does_not_advance(self, tmp_path: Path) -> None:
        from quickscale_cli.commands import _steps_docker

        config = _config(docker_start=True)
        _seed_ledger(tmp_path, config=config, resume_step=APPLY_STEPS[12].step_id)
        ctx = _ctx(tmp_path, config)
        checkpoint = Mock()
        with pytest.raises(click.Abort):
            _steps_docker._run_migration_step(
                ctx,
                post_embed_state=None,
                checkpoint_tree_id="abc123",
                should_auto_start_docker=True,
                docker_started=None,
                should_run_local_migrations=False,
                should_run=lambda _: True,
                checkpoint_step=checkpoint,
            )
        checkpoint.assert_not_called()
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None and ledger.resume_checkpoint is not None
        assert ledger.resume_checkpoint.resume_step_id == APPLY_STEPS[12].step_id

    def test_resumed_run_still_prompts_and_keeps_the_bound_intent(
        self, tmp_path: Path
    ) -> None:
        config = _config()
        record = _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[10].step_id,
        )
        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={},
        )
        StateManager(tmp_path).save(existing_state)
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=existing_state,
        )
        confirm = Mock()

        with (
            patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(success=True, embedded_modules=[]),
            ),
            patch(
                "quickscale_cli.commands._finalize._confirm_destructive_remote_phase",
                confirm,
            ),
            patch("quickscale_cli.commands._finalize._exec_step_apply_mutable_config"),
            patch(
                "quickscale_cli.commands._runtime._run_local_migrations",
                return_value=True,
            ),
            patch("quickscale_cli.commands._finalize._exec_step_railway_deploy"),
            patch("quickscale_cli.commands._finalize._finalize_apply_state"),
            patch("quickscale_cli.commands._finalize._display_next_steps"),
        ):
            _steps._execute_apply_steps_locked(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                has_pending_post_embed_recovery=True,
            )

        confirm.assert_called_once()
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.intent == record

    @pytest.mark.parametrize(
        ("next_step", "saved_evidence"),
        [(APPLY_STEPS[11], False), (APPLY_STEPS[12], True), (APPLY_STEPS[13], False)],
    )
    def test_unverified_docker_target_blocks_startup_migration_and_suffix(
        self, tmp_path: Path, next_step, saved_evidence: bool
    ) -> None:
        config = _config(docker_start=True)
        _seed_ledger(tmp_path, config=config, resume_step=next_step.step_id)
        manager = LedgerManager(tmp_path)
        ledger = manager.load()
        assert ledger is not None
        if saved_evidence:
            ledger.docker_evidence = {"fingerprint": "digest", "environment": {}}
            manager.save(ledger)
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={},
        )
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, existing_state=state)
        migrate = Mock(return_value=True)
        with (
            patch("quickscale_cli.commands._runtime._start_docker") as start,
            patch(
                "quickscale_cli.commands._runtime._preflight_stale_docker_volumes"
            ) as census,
            patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(success=True, embedded_modules=[]),
            ),
            patch(
                "quickscale_cli.commands._finalize._confirm_destructive_remote_phase"
            ),
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker", migrate
            ),
            patch(
                "quickscale_cli.commands._finalize._exec_step_railway_deploy"
            ) as deploy,
            patch(
                "quickscale_cli.commands._finalize._finalize_apply_state"
            ) as finalize,
            patch("quickscale_cli.commands._finalize._display_next_steps"),
        ):
            with pytest.raises(click.ClickException, match="cannot be proven"):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )
        census.assert_not_called()
        start.assert_not_called()
        migrate.assert_not_called()
        deploy.assert_not_called()
        finalize.assert_not_called()
        assert manager.load() == ledger
