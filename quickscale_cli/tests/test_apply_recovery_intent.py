"""Pre-effect apply-intent enforcement and recovery binding."""

from __future__ import annotations

import os
from contextlib import ExitStack, contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, Mock, patch

import click
import pytest

import quickscale_cli.commands._split_refs as _split_refs
import quickscale_cli.commands._steps as _steps
from quickscale_cli.commands import _apply_intent
from quickscale_cli.commands._types import ApplyContext, EmbedModulesResult
from quickscale_cli.utils._railway_api import RailwayLink
from quickscale_cli.utils._railway_cli import RailwayLinkState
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
from quickscale_core.schema.delta import compute_delta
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
    first_provision: bool | None = False,
    docker_startup_attempted: bool = False,
    docker_evidence: dict[str, object] | None = None,
    confirm_contract_adoption: bool | None = None,
    acknowledge_contract_vintage: bool | None = None,
    operation_token: str | None = None,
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
            railway_deploy_tracking_format=1,
            first_provision=first_provision,
            docker_startup_attempted=docker_startup_attempted,
            docker_evidence=docker_evidence,
            confirm_contract_adoption=confirm_contract_adoption,
            acknowledge_contract_vintage=acknowledge_contract_vintage,
            operation_token=operation_token,
        )
    )
    return record


def _evidence(
    *,
    digest: str = "a" * 64,
    daemon_id: str = "daemon-id",
    project: str = "demo",
    volumes: list[dict[str, str]] | None = None,
    database: dict[str, str] | None = None,
    environment: dict[str, str] | None = None,
) -> dict[str, object]:
    """Return one current-format Docker evidence record."""
    evidence: dict[str, object] = {
        "version": 2,
        "captured_at": "2026-11-25T00:00:00+00:00",
        "compose": {"project": project, "digest": digest},
        "daemon": {"id": daemon_id},
        "volumes": volumes
        if volumes is not None
        else [
            {
                "key": "postgres_data",
                "name": "demo_postgres_data",
                "created_at": "2026-11-25T00:00:00Z",
                "driver": "local",
            }
        ],
        "environment": environment or {},
    }
    if database is not None:
        evidence["database"] = database
    return evidence


def _database_evidence() -> dict[str, str]:
    return {
        "service": "db",
        "container": "demo_db",
        "backend_container": "demo_backend",
        "backend_container_id": "backend-id",
        "database": "demo",
        "system_identifier": "7412345678901234567",
        "database_oid": "16384",
        "user": "postgres",
        "storage_volume": "demo_postgres_data",
        "storage_target": "/var/lib/postgresql",
        "data_directory": "/var/lib/postgresql/18/docker",
    }


def _ctx(
    tmp_path: Path,
    config: QuickScaleConfig,
    *,
    pending: bool = True,
    discard: bool = False,
    delta_changes: bool = True,
    existing_state: QuickScaleState | None = None,
    confirm_contract_adoption: bool = False,
    acknowledge_contract_vintage: bool = False,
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
        confirm_contract_adoption=confirm_contract_adoption,
        acknowledge_contract_vintage=acknowledge_contract_vintage,
    )


def _enforce(ctx: ApplyContext, *, no_modules: bool = False, no_docker: bool = False):
    return _apply_intent.enforce_apply_intent(
        ctx,
        no_modules=no_modules,
        no_docker=no_docker,
        split_ref_overrides=None,
    )


@pytest.fixture(autouse=True)
def _isolated_lock_home(tmp_path, monkeypatch):
    """Keep Compose namespace locks in the test's temporary directory."""
    monkeypatch.setenv("HOME", str(tmp_path))
    # Intent binding now reads the live Railway link state; simulate a
    # confirmed-unlinked provider so these recovery tests stay hermetic
    # (railway-link tests override this stub with their own state).
    monkeypatch.setattr(
        "quickscale_cli.utils._railway_cli.get_railway_link_state",
        lambda *args, **kwargs: RailwayLinkState.UNLINKED,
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


class TestAdoptionFlagCarry:
    """A staged recovery retry retains its contract-adoption flags."""

    def _arrange(
        self,
        tmp_path: Path,
        *,
        recorded_confirm: bool | None,
        recorded_acknowledge: bool | None,
    ) -> tuple[QuickScaleConfig, bytes]:
        config = _config(modules=_analytics())
        _seed_ledger(
            tmp_path,
            config=config,
            confirm_contract_adoption=recorded_confirm,
            acknowledge_contract_vintage=recorded_acknowledge,
            operation_token="op-token-1",
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=["sa201-throttling"],
            ),
        )
        StateManager(tmp_path).save(state)
        return config, (tmp_path / ".quickscale" / "state.yml").read_bytes()

    def test_fresh_bind_records_flags_and_checkpoints_carry_them(
        self, tmp_path: Path
    ) -> None:
        config = _config(modules=_analytics())
        ctx = _ctx(
            tmp_path,
            config,
            pending=False,
            confirm_contract_adoption=True,
        )

        _enforce(ctx)

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.confirm_contract_adoption is True
        assert ledger.acknowledge_contract_vintage is False

        _steps._apply.ApplyExecutor(tmp_path).checkpoint_step(
            APPLY_STEPS[0], checkpoint_tree_id="abc123"
        )

        reloaded = LedgerManager(tmp_path).load()
        assert reloaded is not None
        assert reloaded.confirm_contract_adoption is True
        assert reloaded.acknowledge_contract_vintage is False

    def test_retry_dropping_a_recorded_flag_refuses_before_any_write(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config, state_bytes = self._arrange(
            tmp_path, recorded_confirm=True, recorded_acknowledge=True
        )
        ledger_bytes = (tmp_path / ".quickscale" / "apply-recovery.yml").read_bytes()
        ctx = _ctx(tmp_path, config, pending=True)

        with pytest.raises(click.Abort):
            _enforce(ctx)

        error = capsys.readouterr().err
        assert "--confirm-contract-adoption" in error
        assert "--acknowledge-contract-vintage" in error
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (
            tmp_path / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes
        saved = StateManager(tmp_path).load()
        assert saved is not None
        assert saved.project.adopted_contract_steps == ["sa201-throttling"]

    def test_retry_retaining_flags_resumes_with_the_bound_token(
        self, tmp_path: Path
    ) -> None:
        config, _state_bytes = self._arrange(
            tmp_path, recorded_confirm=True, recorded_acknowledge=True
        )
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            confirm_contract_adoption=True,
            acknowledge_contract_vintage=True,
        )

        _enforce(ctx)

        assert ctx.apply_operation_token == "op-token-1"

    def test_retry_adding_a_flag_the_bound_run_did_not_pass_is_allowed(
        self, tmp_path: Path
    ) -> None:
        config, _state_bytes = self._arrange(
            tmp_path, recorded_confirm=False, recorded_acknowledge=False
        )
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            confirm_contract_adoption=True,
        )

        _enforce(ctx)

        assert ctx.apply_operation_token == "op-token-1"

    def test_older_ledger_without_flag_markers_stays_permissive(
        self, tmp_path: Path
    ) -> None:
        config, _state_bytes = self._arrange(
            tmp_path, recorded_confirm=None, recorded_acknowledge=None
        )
        ctx = _ctx(tmp_path, config, pending=True)

        _enforce(ctx)

        assert ctx.apply_operation_token == "op-token-1"

    def test_discard_rebinds_with_the_current_flags(self, tmp_path: Path) -> None:
        config, _state_bytes = self._arrange(
            tmp_path, recorded_confirm=True, recorded_acknowledge=False
        )
        ctx = _ctx(tmp_path, config, pending=True, discard=True)

        _enforce(ctx)

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.confirm_contract_adoption is False
        assert ledger.acknowledge_contract_vintage is False
        assert ledger.resume_checkpoint is None

    def test_flag_added_on_retry_becomes_binding_without_losing_progress(
        self, tmp_path: Path
    ) -> None:
        config, _state_bytes = self._arrange(
            tmp_path, recorded_confirm=False, recorded_acknowledge=False
        )
        before = LedgerManager(tmp_path).load()
        assert before is not None and before.resume_checkpoint is not None
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            confirm_contract_adoption=True,
        )

        _enforce(ctx)

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.confirm_contract_adoption is True
        assert ledger.acknowledge_contract_vintage is False
        assert ledger.intent == before.intent
        assert ledger.operation_token == before.operation_token
        assert ledger.resume_checkpoint == before.resume_checkpoint

        _steps._apply.ApplyExecutor(tmp_path).checkpoint_step(
            APPLY_STEPS[5], checkpoint_tree_id="abc123"
        )
        reloaded = LedgerManager(tmp_path).load()
        assert reloaded is not None
        assert reloaded.confirm_contract_adoption is True

        plain_retry = _ctx(tmp_path, config, pending=True)
        with pytest.raises(click.Abort):
            _enforce(plain_retry)

    def test_finalize_defers_clear_until_the_caller_clears(
        self, tmp_path: Path
    ) -> None:
        """A deferred finalize leaves the flag-bearing ledger in place."""
        from quickscale_cli.commands import _finalize as _finalize_module

        config, _state_bytes = self._arrange(
            tmp_path, recorded_confirm=True, recorded_acknowledge=False
        )
        state = StateManager(tmp_path).load()
        assert state is not None
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        ctx.delta = compute_delta(config, state)
        ctx.defer_recovery_clear = True

        _finalize_module._finalize_apply_state(ctx, state, checkpoint_tree_id="abc123")

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.confirm_contract_adoption is True

        ctx.defer_recovery_clear = False
        _finalize_module._finalize_apply_state(ctx, state, checkpoint_tree_id="abc123")

        assert LedgerManager(tmp_path).load() is None

    def test_interruption_at_finalize_retains_flags_for_the_retry(
        self, tmp_path: Path
    ) -> None:
        """A kill after the final save cannot lose the bound flags.

        The locked sequence defers the ledger clear until adoption
        recording is durable, so interrupting the runner right after the
        finalize save leaves a resumable ledger whose recorded flag a
        plain retry must retain.
        """
        import quickscale_cli.commands._finalize as _finalize_module
        import quickscale_cli.commands._steps_lock as _steps_lock

        config, _state_bytes = self._arrange(
            tmp_path, recorded_confirm=True, recorded_acknowledge=False
        )
        state = StateManager(tmp_path).load()
        assert state is not None
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )

        def _runner(runner_ctx, *_args, **_kwargs):
            _finalize_module._finalize_apply_state(
                runner_ctx, state, checkpoint_tree_id="abc123"
            )
            raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            _steps_lock._run_locked_apply_sequence(
                ctx,
                False,
                False,
                False,
                False,
                split_ref_overrides=None,
                split_refs_from_branches=False,
                non_interactive=True,
                locked_runner=_runner,
            )

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.confirm_contract_adoption is True

        plain_retry = _ctx(tmp_path, config, pending=True, existing_state=state)
        with pytest.raises(click.Abort):
            _enforce(plain_retry)


class TestPostWriteRecordedEvidence:
    """The post-write gate refuses recorded evidence on confirming runs."""

    def _package_step(self):
        from quickscale_cli.commands._contract_vintage_support import (
            load_declared_project_steps,
        )
        from quickscale_core.manifest import parse_version_tuple

        floor = parse_version_tuple("0.90.0")
        return next(
            step
            for step in load_declared_project_steps()
            if step.step_class == "package"
            and parse_version_tuple(step.minimum) >= floor
        )

    def _ctx(self, tmp_path: Path, state, *, confirm: bool, acknowledge: bool):
        StateManager(tmp_path).save(state)
        return SimpleNamespace(
            output_path=tmp_path,
            confirm_contract_adoption=confirm,
            acknowledge_contract_vintage=acknowledge,
        )

    def _state_with_recorded_package(self, tmp_path: Path):
        from quickscale_cli.commands._contract_vintage_tokens import (
            project_step_version_key,
        )

        package_step = self._package_step()
        return package_step, QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=[project_step_version_key(package_step)],
            ),
            modules={},
        )

    def test_confirming_post_write_refuses_broken_recorded_package_proof(
        self, tmp_path: Path
    ) -> None:
        """Deferred proof is rechecked after install, before destructive steps."""
        from quickscale_cli.commands import _context as _context_module

        package_step, state = self._state_with_recorded_package(tmp_path)
        ctx = self._ctx(tmp_path, state, confirm=True, acknowledge=False)

        with pytest.raises(click.ClickException) as raised:
            _context_module._enforce_post_write_adoption(ctx)

        assert package_step.id in str(raised.value)

    def test_plain_post_write_refuses_broken_recorded_lockstep_proof(
        self, tmp_path: Path
    ) -> None:
        """Post-write rechecks recorded lockstep proof on plain runs.

        Disjoint pins refuse at the locked gate outright; this disjoint
        fixture exercises the post-write helper directly, as a deferred
        missing declaration would after sync.
        """
        from quickscale_cli.commands import _context as _context_module
        from quickscale_cli.commands._contract_vintage_support import (
            load_declared_project_steps,
        )

        step = next(
            resolved
            for resolved in load_declared_project_steps()
            if resolved.id == "ui-kit-lockstep-adoption"
        )
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n'
            'quickscale-ui = ">=0.90.0,<0.91.0"\n',
            encoding="utf-8",
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=[step.id],
            ),
            modules={},
        )
        ctx = self._ctx(tmp_path, state, confirm=False, acknowledge=False)

        with pytest.raises(click.ClickException) as raised:
            _context_module._enforce_post_write_adoption(ctx)

        assert step.id in str(raised.value)

    def test_acknowledged_post_write_refuses_broken_recorded_lockstep_proof(
        self, tmp_path: Path
    ) -> None:
        """Acknowledgement keeps its gap bypass but not the lockstep bypass."""
        from quickscale_cli.commands import _context as _context_module
        from quickscale_cli.commands._contract_vintage_support import (
            load_declared_project_steps,
        )

        step = next(
            resolved
            for resolved in load_declared_project_steps()
            if resolved.id == "ui-kit-lockstep-adoption"
        )
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n'
            'quickscale-ui = ">=0.90.0,<0.91.0"\n',
            encoding="utf-8",
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=[step.id],
            ),
            modules={},
        )
        ctx = self._ctx(tmp_path, state, confirm=False, acknowledge=True)

        with pytest.raises(click.ClickException) as raised:
            _context_module._enforce_post_write_adoption(ctx)

        assert step.id in str(raised.value)

    def test_confirmed_adoption_only_refuses_broken_recorded_package_proof(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The adoption-only confirmed path applies the hard recorded policy.

        With an unrecorded manual gap outstanding, the shared gate admits
        confirmation, but the adoption-only record must refuse a broken
        recorded package proof instead of recording and reporting success.
        """
        from quickscale_cli.commands import _context as _context_module

        package_step, state = self._state_with_recorded_package(tmp_path)
        ctx = self._ctx(tmp_path, state, confirm=True, acknowledge=False)
        ctx.existing_state = state
        monkeypatch.setattr(
            _context_module,
            "_regenerate_managed_wiring_for_apply",
            lambda *_args, **_kwargs: True,
        )

        with pytest.raises(click.ClickException) as raised:
            _context_module._regenerate_and_record_adoption(ctx, automatic=False)

        assert package_step.id in str(raised.value)
        saved = StateManager(tmp_path).load()
        assert saved is not None
        assert saved.project.adopted_contract_steps == (
            state.project.adopted_contract_steps
        )

    def test_acknowledged_post_write_keeps_its_bypass(self, tmp_path: Path) -> None:
        from quickscale_cli.commands import _context as _context_module

        _step, state = self._state_with_recorded_package(tmp_path)
        ctx = self._ctx(tmp_path, state, confirm=False, acknowledge=True)

        _context_module._enforce_post_write_adoption(ctx)

    def test_confirming_post_write_refuses_broken_recorded_lockstep_proof(
        self, tmp_path: Path
    ) -> None:
        """After dependency sync, a broken recorded pin overlap still stops.

        Repairing the pins lets the same confirming run pass the
        post-write recorded check without rewriting legacy tokens.
        """
        from quickscale_cli.commands import _context as _context_module
        from quickscale_cli.commands._contract_vintage_support import (
            load_declared_project_steps,
        )
        from quickscale_cli.commands._contract_vintage_tokens import (
            project_step_version_key,
        )

        step = next(
            resolved
            for resolved in load_declared_project_steps()
            if resolved.id == "ui-kit-lockstep-adoption"
        )
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n'
            'quickscale-ui = ">=0.90.0,<0.91.0"\n',
            encoding="utf-8",
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=[project_step_version_key(step)],
            ),
            modules={},
        )
        ctx = self._ctx(tmp_path, state, confirm=True, acknowledge=False)

        with pytest.raises(click.ClickException) as raised:
            _context_module._enforce_post_write_adoption(ctx)

        assert step.id in str(raised.value)

        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n'
            'quickscale-ui = ">=0.91.0,<0.92.0"\n',
            encoding="utf-8",
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        _context_module._enforce_post_write_adoption(ctx)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes

    def test_confirming_post_write_allows_unrecorded_gaps(self, tmp_path: Path) -> None:
        from quickscale_cli.commands import _context as _context_module

        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=[],
            ),
            modules={},
        )
        ctx = self._ctx(tmp_path, state, confirm=True, acknowledge=False)

        _context_module._enforce_post_write_adoption(ctx)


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
        ctx = _ctx(tmp_path, _config(), pending=True)

        # The provider now reports the project linked (no local marker is
        # needed): the resume's intent differs from the bound deploy-free one.
        with (
            patch(
                "quickscale_cli.utils._railway_cli.get_railway_link_state",
                return_value=RailwayLinkState.LINKED,
            ),
            patch(
                "quickscale_cli.utils._railway_api.prove_railway_deploy_target",
                return_value=RailwayLink(
                    project_id="project-1",
                    environment_id="production",
                    environment_name="production",
                    environment_is_fork=False,
                    service_id="service-1",
                    service_name="demo",
                ),
            ),
            pytest.raises(click.Abort),
        ):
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
    """Patch the non-target collaborators of the outer apply-step entry.

    The locked gates re-run the vintage check on a pending-recovery
    retry, so callers arrange a confirming context (the posture the
    public command needs to reach the locked entry on these fixtures).
    """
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
                    "quickscale_cli.commands._context_provenance._attempt_provenance_repair_if_needed",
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
        # A tracking-format ledger (the format-1 fresh-bind shape)
        # for the changed-intent discard path; the format-2 stamp
        # governs submit-owing reconciled resumes, not this discard.
        from dataclasses import replace as _replace

        LedgerManager(tmp_path).save(
            _replace(
                LedgerManager(tmp_path).load(),
                railway_deploy_tracking_format=1,
            )
        )
        ctx = _ctx(
            tmp_path,
            _config(),
            pending=True,
            existing_state=state,
            discard=True,
            confirm_contract_adoption=True,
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
            confirm_contract_adoption=True,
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

    def test_plain_retry_rechecks_vintage_under_lock_before_locked_steps(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A plain pending-recovery retry is rejudged on refreshed state.

        The refreshed state carries no adopted evidence, so the locked
        vintage recheck refuses before the locked runner, any state
        write, or a fresh intent bind can happen.
        """
        config = _config(modules=_analytics())
        _seed_ledger(tmp_path, config=config)
        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                adopted_contract_steps=["sa201-throttling"],
            ),
            modules={},
        )
        StateManager(tmp_path).save(existing_state)
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        ledger_bytes = (tmp_path / ".quickscale" / "apply-recovery.yml").read_bytes()
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=existing_state,
        )
        with _patched_apply_entry():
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
        assert "Complete every adoption step before retrying" in capsys.readouterr().err
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (
            tmp_path / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes

    def test_confirming_retry_refuses_broken_recorded_package_proof(
        self, tmp_path: Path
    ) -> None:
        """Past the install step, a broken recorded package proof refuses.

        The shared gate skips recorded package proof while any adoption
        gap remains; on a migrations-stage retry no install step remains
        to repair the pins, so the locked recheck refuses before the
        locked runner despite the confirming flag and the manual gaps.
        """
        from quickscale_cli.commands._contract_vintage_support import (
            load_declared_project_steps,
        )
        from quickscale_cli.commands._contract_vintage_tokens import (
            project_step_version_key,
        )
        from quickscale_core.manifest import parse_version_tuple

        floor = parse_version_tuple("0.90.0")
        package_step = next(
            step
            for step in load_declared_project_steps()
            if step.step_class == "package"
            and parse_version_tuple(step.minimum) >= floor
        )
        config = _config(modules=_analytics())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[12].step_id,
            confirm_contract_adoption=True,
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=[project_step_version_key(package_step)],
            ),
            modules={"analytics": ModuleState(name="analytics")},
        )
        StateManager(tmp_path).save(state)
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        ledger_bytes = (tmp_path / ".quickscale" / "apply-recovery.yml").read_bytes()
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert package_step.id in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (
            tmp_path / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes

    def test_confirming_retry_refuses_failing_recorded_module_witness(
        self, tmp_path: Path
    ) -> None:
        """Past embedding, a failing recorded module witness refuses.

        The shared gate defers module-source failures because embedding
        may replace the source; a migrations-stage retry has no embed
        step left, so the locked recheck refuses before suffix effects
        while unrecorded gaps keep confirmation behavior.
        """
        from quickscale_cli.commands._contract_vintage_support import (
            load_declared_project_steps,
        )
        from quickscale_cli.commands._contract_vintage_tokens import (
            project_step_version_key,
        )
        from quickscale_core.manifest import parse_version_tuple

        floor = parse_version_tuple("0.90.0")
        module_step = next(
            step
            for step in load_declared_project_steps()
            if step.step_class == "manual"
            and parse_version_tuple(step.minimum) >= floor
            and step.content_check is not None
            and any(
                target.path.startswith("modules/")
                for target in step.content_check.targets
            )
        )
        assert module_step.content_check is not None
        module_name = module_step.content_check.targets[0].path.split("/")[1]
        config = _config(modules=_analytics())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[12].step_id,
            confirm_contract_adoption=True,
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=[project_step_version_key(module_step)],
            ),
            modules={module_name: ModuleState(name=module_name)},
        )
        StateManager(tmp_path).save(state)
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert module_step.id in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes

    def test_confirming_retry_ignores_retired_recorded_witness(
        self, tmp_path: Path
    ) -> None:
        """A retired pre-floor witness outside the adoption window is ignored.

        With the floor window completed, shared enforcement and the
        recorders judge only that window; a preserved legacy token for a
        retired step must not refuse the locked retry on its stale
        witness.
        """
        from quickscale_cli.commands._contract_vintage_support import (
            load_declared_project_steps,
        )
        from quickscale_core.manifest import parse_version_tuple

        floor = parse_version_tuple("0.90.0")
        retired_step = next(
            step
            for step in load_declared_project_steps()
            if step.step_class == "manual"
            and parse_version_tuple(step.minimum) < floor
            and step.content_check is not None
        )
        config = _config(modules=_analytics())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[12].step_id,
            confirm_contract_adoption=True,
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                contract_version="0.91.0",
                adopted_contract_steps=[retired_step.id],
            ),
            modules={},
        )
        StateManager(tmp_path).save(state)
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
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

    def test_early_retry_refuses_unrepairable_recorded_module_witness(
        self, tmp_path: Path
    ) -> None:
        """An early retry still refuses a witness no pending embed repairs.

        Embedding is ahead in the registry, but this invocation embeds
        nothing (Analytics is already installed and only its options
        changed), so no remaining step rewrites the failing Analytics
        source and the locked recheck refuses before suffix effects.
        """
        from quickscale_cli.commands._contract_vintage_support import (
            load_declared_project_steps,
        )
        from quickscale_cli.commands._contract_vintage_tokens import (
            project_step_version_key,
        )
        from quickscale_core.manifest import parse_version_tuple

        floor = parse_version_tuple("0.90.0")
        module_step = next(
            step
            for step in load_declared_project_steps()
            if step.step_class == "manual"
            and parse_version_tuple(step.minimum) >= floor
            and step.content_check is not None
            and step.content_check.targets
            and all(
                target.path.startswith("modules/analytics/")
                for target in step.content_check.targets
            )
        )
        config = _config(modules=_analytics())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[0].step_id,
            confirm_contract_adoption=True,
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=[project_step_version_key(module_step)],
            ),
            modules={"analytics": ModuleState(name="analytics")},
        )
        StateManager(tmp_path).save(state)
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert module_step.id in str(raised.value)

    def test_confirming_retry_ignores_recorded_project_only_witness_variant(
        self, tmp_path: Path
    ) -> None:
        """A recorded project-only witness is judged with recorder applicability.

        The operator replaced the literal whole-output COPY instruction
        with an equivalent per-folder layout after recording the step;
        the recorder accepts that state, so the locked retry must not
        refuse on the diagnostic literal recheck.
        """
        from quickscale_cli.commands._contract_vintage_support import (
            load_declared_project_steps,
        )
        from quickscale_cli.commands._contract_vintage_tokens import (
            project_step_version_key,
        )

        step = next(
            resolved
            for resolved in load_declared_project_steps()
            if resolved.id == "frontend-whole-output-copy"
        )
        (tmp_path / "Dockerfile").write_text(
            "COPY --from=frontend-builder --chown=django:django "
            "/app/static/frontend/assets /app/static/frontend/assets\n"
            "COPY --from=frontend-builder --chown=django:django "
            "/app/static/frontend/images /app/static/frontend/images\n",
            encoding="utf-8",
        )
        config = _config(modules=_analytics())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[12].step_id,
            confirm_contract_adoption=True,
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=[project_step_version_key(step)],
            ),
            modules={},
        )
        StateManager(tmp_path).save(state)
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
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

    def test_discard_retry_ignores_stale_recorded_region_witness(
        self, tmp_path: Path
    ) -> None:
        """Discard judges repairability from the fresh plan, not the old cursor.

        A recorded tenant-isolation step's project targets are absent or
        stale and the ledger cursor sits at migrations; an explicit
        discard rebinds at step one where wiring rerenders them, and the
        recorder's applicability does not refuse project-only targets.
        """
        from quickscale_cli.commands._contract_vintage_support import (
            load_declared_project_steps,
        )
        from quickscale_cli.commands._contract_vintage_tokens import (
            project_step_version_key,
        )

        step = next(
            resolved
            for resolved in load_declared_project_steps()
            if resolved.content_check is not None
            and any(
                target.path == "tests/test_tenant_isolation.py"
                for target in resolved.content_check.targets
            )
        )
        from test_contract_vintage_enforcement import _write_declared_content_checks

        _write_declared_content_checks(
            tmp_path, package="demo", modules=("orgs", "analytics")
        )
        (tmp_path / "Makefile").write_text(
            "# QuickScale module make targets (managed)\n"
            "stale-body\n"
            "# End QuickScale module make targets\n",
            encoding="utf-8",
        )
        config = _config(modules=_analytics())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[12].step_id,
            confirm_contract_adoption=True,
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=[project_step_version_key(step)],
            ),
            modules={"orgs": ModuleState(name="orgs")},
        )
        StateManager(tmp_path).save(state)
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            discard=True,
            existing_state=state,
            confirm_contract_adoption=True,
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

    def _kit_lockstep_arrange(
        self,
        tmp_path: Path,
        resume_step: str,
        *,
        confirm: bool = True,
        acknowledge: bool | None = None,
    ):
        from quickscale_cli.commands._contract_vintage_support import (
            load_declared_project_steps,
        )

        step = next(
            resolved
            for resolved in load_declared_project_steps()
            if resolved.id == "ui-kit-lockstep-adoption"
        )
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n'
            'quickscale-ui = ">=0.90.0,<0.91.0"\n',
            encoding="utf-8",
        )
        config = _config(modules=_analytics())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=resume_step,
            confirm_contract_adoption=confirm,
            acknowledge_contract_vintage=acknowledge,
        )
        # The bare legacy alias credits the step (dual read) and must
        # survive both the refusal and the repaired retry byte-for-byte.
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=[step.id],
            ),
            modules={},
        )
        StateManager(tmp_path).save(state)
        return config, state, step

    def test_confirming_retry_refuses_broken_recorded_lockstep_proof(
        self, tmp_path: Path
    ) -> None:
        """Past dependency sync, a broken recorded lockstep proof refuses.

        Neither content reader reruns the recorder's separate lockstep
        check, so the locked recheck must: with non-overlapping pins the
        migrations-stage confirming retry stops before the locked runner.
        """
        config, state, step = self._kit_lockstep_arrange(
            tmp_path, APPLY_STEPS[12].step_id
        )
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert step.id in str(raised.value)

        # Repairing the pin overlap lets the same staged retry reach the
        # suffix with its retained confirmation, legacy token unchanged.
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n'
            'quickscale-ui = ">=0.91.0,<0.92.0"\n',
            encoding="utf-8",
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked_retry:
                _steps._execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )

        locked_retry.assert_called_once()
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        saved = StateManager(tmp_path).load()
        assert saved is not None
        assert saved.project.adopted_contract_steps == [step.id]

    def test_lockstep_proof_refuses_at_dependency_sync_without_wheelhouse(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Without a wheelhouse the pending sync cannot repair disjoint pins."""
        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        config, state, step = self._kit_lockstep_arrange(
            tmp_path, APPLY_STEPS[8].step_id
        )
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert step.id in str(raised.value)

    def test_lockstep_proof_refuses_disjoint_wheelhouse_candidates(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Per-pin wheelhouse candidates cannot repair disjoint declared bounds.

        Each candidate satisfies its own declared pin, yet the resulting
        declarations stay disjoint, so the pending sync cannot restore the
        recorder's shared lockstep proof and the gate refuses up front.
        """
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
        (wheelhouse / "quickscale_ui-0.90.1-py3-none-any.whl").write_bytes(b"ui")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        config, state, step = self._kit_lockstep_arrange(
            tmp_path, APPLY_STEPS[8].step_id
        )
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert step.id in str(raised.value)

    def test_acknowledged_retry_refuses_broken_recorded_lockstep_proof(
        self, tmp_path: Path
    ) -> None:
        """Acknowledgement bypasses gaps, not the hard lockstep refusal."""
        config, state, step = self._kit_lockstep_arrange(
            tmp_path,
            APPLY_STEPS[12].step_id,
            confirm=False,
            acknowledge=True,
        )
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            acknowledge_contract_vintage=True,
        )
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert step.id in str(raised.value)

    def _blog_missing_lockstep_arrange(self, tmp_path: Path, *, ui_dependency: str):
        """Arrange a Blog retry whose root pyproject lacks the UI pin.

        The shipped Blog manifest (declaring ``quickscale-ui``) and every
        declared witness are materialized, then the root declaration is
        overwritten core-only and the embedded Blog pyproject declares
        the UI dependency as *ui_dependency*.
        """
        from test_contract_vintage_enforcement import _write_declared_content_checks

        _write_declared_content_checks(tmp_path, package="demo", modules=("blog",))
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n',
            encoding="utf-8",
        )
        blog_dir = tmp_path / "modules" / "blog"
        blog_dir.mkdir(parents=True, exist_ok=True)
        (blog_dir / "pyproject.toml").write_text(
            "[project]\n"
            'name = "quickscale-module-blog"\n'
            'version = "0.91.0"\n'
            'requires-python = ">=3.14,<3.15"\n'
            "\n"
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'djangorestframework = "^3.18.2"\n'
            'django-markdownx = "^4.0.11"\n'
            'Pillow = ">=13.0.0,<14.0.0"\n'
            'sqlparse = ">=0.6.0"\n'
            'quickscale-core = {path = "../../quickscale_core", develop = true}\n'
            f"quickscale-ui = {ui_dependency}\n"
            'django-vite = "^3.2.0"\n',
            encoding="utf-8",
        )
        config = _config(modules={"blog": ModuleConfig(name="blog", options={})})
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[8].step_id,
            confirm_contract_adoption=True,
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=["ui-kit-lockstep-adoption"],
            ),
            modules={"blog": ModuleState(name="blog")},
        )
        StateManager(tmp_path).save(state)
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        return config, state, ctx

    @staticmethod
    def _root_dependencies(tmp_path: Path) -> dict[str, object]:
        import tomllib

        document = tomllib.loads((tmp_path / "pyproject.toml").read_text())
        return document["tool"]["poetry"]["dependencies"]

    def test_missing_lockstep_declaration_is_repaired_by_real_dependency_sync(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The real sync adds the declared UI pin and the post-write gate passes.

        Blog is installed and embedded with the shipped path-style UI
        dependency, but the root pyproject declares only the core pin:
        the locked gate admits the retry, the real dependency sync adds
        the lockstep UI entry overlapping the core pin, and the
        post-write recorded check passes with the legacy token unchanged.
        """
        from quickscale_cli.commands import _context as _context_module
        from quickscale_cli.utils.module_dependency_sync import (
            sync_project_module_dependencies,
        )

        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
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
        result = sync_project_module_dependencies(tmp_path, {"blog": {}})
        assert "quickscale-ui" in result.added_package_dependencies
        assert self._root_dependencies(tmp_path)["quickscale-ui"] == (
            ">=0.91.0,<0.92.0"
        )
        _context_module._enforce_post_write_adoption(ctx)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        saved = StateManager(tmp_path).load()
        assert saved is not None
        assert saved.project.adopted_contract_steps == ["ui-kit-lockstep-adoption"]

    def test_missing_lockstep_without_a_declarer_refuses_at_locked_gate(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No installed module declares the UI pin, so nothing may defer.

        Analytics is installed and embedded without a UI declaration;
        the real sync adds no UI entry, and the locked gate refuses the
        retry before the locked runner with state and pyproject bytes
        unchanged by the gate.
        """
        from quickscale_cli.utils.module_dependency_sync import (
            sync_project_module_dependencies,
        )
        from test_contract_vintage_enforcement import _write_declared_content_checks

        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        _write_declared_content_checks(tmp_path, package="demo", modules=("analytics",))
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n',
            encoding="utf-8",
        )
        analytics_dir = tmp_path / "modules" / "analytics"
        analytics_dir.mkdir(parents=True, exist_ok=True)
        (analytics_dir / "pyproject.toml").write_text(
            "[project]\n"
            'name = "quickscale-module-analytics"\n'
            'version = "0.91.0"\n'
            'requires-python = ">=3.14,<3.15"\n'
            "\n"
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'posthog = ">=8.16.1,<9.0.0"\n'
            'certifi = ">=2026.10.19"\n'
            'urllib3 = ">=2.8.0"\n'
            'sqlparse = ">=0.6.0"\n'
            'quickscale-core = {path = "../../quickscale_core", develop = true}\n',
            encoding="utf-8",
        )
        config = _config(modules=_analytics())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[8].step_id,
            confirm_contract_adoption=True,
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="demo",
                package="demo",
                theme="showcase_react",
                project_contract="0.90.0",
                adopted_contract_steps=["ui-kit-lockstep-adoption"],
            ),
            modules={"analytics": ModuleState(name="analytics")},
        )
        StateManager(tmp_path).save(state)
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        result = sync_project_module_dependencies(tmp_path, {"analytics": {}})
        assert "quickscale-ui" not in result.added_package_dependencies
        assert "quickscale-ui" not in self._root_dependencies(tmp_path)
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "ui-kit-lockstep-adoption" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes

    def test_missing_lockstep_with_disjoint_added_spec_refuses_at_locked_gate(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A declarer whose added spec is disjoint never reaches the runner.

        Blog declares the UI dependency below the core pin's range: the
        locked gate refuses before any write even though the pending
        sync would add an entry, and that entry is indeed disjoint when
        the real sync runs it and the post-write gate refuses.
        """
        from quickscale_cli.commands import _context as _context_module
        from quickscale_cli.utils.module_dependency_sync import (
            sync_project_module_dependencies,
        )

        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='">=0.90.0,<0.91.0"',
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "ui-kit-lockstep-adoption" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes

        result = sync_project_module_dependencies(tmp_path, {"blog": {}})
        assert "quickscale-ui" in result.added_package_dependencies
        assert self._root_dependencies(tmp_path)["quickscale-ui"] == (
            ">=0.90.0,<0.91.0"
        )
        with pytest.raises(click.ClickException) as post_write:
            _context_module._enforce_post_write_adoption(ctx)
        assert "ui-kit-lockstep-adoption" in str(post_write.value)

    def test_missing_lockstep_refuses_when_embedded_pyproject_lacks_project_name(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Sync rejects a nameless embedded package, so the gate must refuse.

        The embedded Blog pyproject keeps a compatible UI dependency but
        drops its ``[project].name`` identity: real sync cannot add any
        declaration from it, so the retry refuses at the locked gate.
        """
        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        (tmp_path / "modules" / "blog" / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = {path = "../../quickscale_core", develop = true}\n'
            'quickscale-ui = {path = "../../quickscale_ui", develop = true}\n',
            encoding="utf-8",
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "ui-kit-lockstep-adoption" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes

    def test_missing_lockstep_refuses_undecodable_embedded_pyproject(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An undecodable embedded declaration refuses, naming the file.

        The locked gate reports the unreadable embedded Blog pyproject
        and its repair instead of leaking a decoding traceback, without
        entering the runner or changing state.
        """
        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        (tmp_path / "modules" / "blog" / "pyproject.toml").write_bytes(
            b"\xff\xfe invalid utf-8"
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "modules/blog/pyproject.toml" in str(raised.value)
        assert "Repair or replace" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes

    def test_missing_lockstep_refuses_when_wheel_pin_fails_recorder_proof(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A published fallback pass does not defer a failing wheel pin.

        With staged core 0.91.0 / UI 0.91.1 wheels, sync would write the
        UI wheel pin, which fails the recorder proof against the narrow
        core range even though the published fallback spec would pass;
        the gate refuses before any project write.
        """
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
        (wheelhouse / "quickscale_ui-0.91.1-py3-none-any.whl").write_bytes(b"ui")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.91.1"\n',
            encoding="utf-8",
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "ui-kit-lockstep-adoption" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes

    def test_missing_lockstep_refuses_table_core_replaced_by_wheel_pin(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A table-form core pin is replaced by its wheel in sync phase two.

        The root core declares a table-form bounded range and staged
        wheels carry core 0.91.1 / UI 0.91.0: module sync replaces the
        existing core entry with the wheel dict, so the added UI wheel
        is disjoint from the effective core and the gate refuses before
        any project write.
        """
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.1-py3-none-any.whl").write_bytes(b"core")
        (wheelhouse / "quickscale_ui-0.91.0-py3-none-any.whl").write_bytes(b"ui")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = {version = ">=0.91.0,<0.91.1"}\n',
            encoding="utf-8",
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "ui-kit-lockstep-adoption" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes

    def test_missing_lockstep_refuses_undecodable_embedded_with_wheelhouse(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Wheelhouse collectors cannot bypass the decode refusal.

        With a wheelhouse configured, prediction still refuses naming
        the unreadable embedded Blog pyproject instead of leaking a
        decoding traceback from the collector reads.
        """
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
        (wheelhouse / "quickscale_ui-0.91.0-py3-none-any.whl").write_bytes(b"ui")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        (tmp_path / "modules" / "blog" / "pyproject.toml").write_bytes(
            b"\xff\xfe invalid utf-8"
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "modules/blog/pyproject.toml" in str(raised.value)
        assert "Repair or replace" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes

    def _fresh_blog_missing_lockstep_ctx(self, tmp_path: Path, *, ui_dependency: str):
        """Arrange a fresh delta apply (no ledger) on a Blog project."""
        _config_obj, state, _ctx_obj = self._blog_missing_lockstep_arrange(
            tmp_path, ui_dependency=ui_dependency
        )
        (tmp_path / ".quickscale" / "apply-recovery.yml").unlink()
        state.modules["blog"].options = {"posts_per_page": 10}
        StateManager(tmp_path).save(state)
        fresh_config = _config(
            modules={"blog": ModuleConfig(name="blog", options={"posts_per_page": 20})}
        )
        ctx = _ctx(
            tmp_path,
            fresh_config,
            pending=False,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        return fresh_config, state, ctx

    def test_fresh_apply_missing_lockstep_with_disjoint_spec_refuses_under_lock(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A fresh delta apply refuses a disjoint missing pin before writes.

        No recovery ledger exists, but the option change makes this
        invocation reach dependency sync: Blog declares the UI pin below
        the core range, so the locked recheck refuses before the intent
        bind, leaving no ledger and unchanged state and pyproject bytes.
        """
        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        _config_obj, _state, ctx = self._fresh_blog_missing_lockstep_ctx(
            tmp_path, ui_dependency='">=0.90.0,<0.91.0"'
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "ui-kit-lockstep-adoption" in str(raised.value)
        assert LedgerManager(tmp_path).load() is None
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes

    def test_fresh_apply_missing_lockstep_with_repairable_spec_reaches_runner(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A fresh delta apply admits a missing pin sync will repair.

        Blog declares the UI pin through its shipped path entry, whose
        published spec overlaps the core pin, so the locked recheck
        admits the fresh invocation to the locked runner.
        """
        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        _config_obj, _state, ctx = self._fresh_blog_missing_lockstep_ctx(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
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

    def test_missing_lockstep_refuses_ambiguous_core_wheelhouse_with_wheel_pin(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An existing core wheel still settles against the wheelhouse.

        The root core pin is an on-disk wheel and the explicit
        wheelhouse stages two core candidates: real sync aborts on the
        ambiguity without adding the UI pin, so the gate refuses first.
        """
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core0")
        (wheelhouse / "quickscale_core-0.91.1-py3-none-any.whl").write_bytes(b"core1")
        (wheelhouse / "quickscale_ui-0.91.0-py3-none-any.whl").write_bytes(b"ui")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        wheels_dir = tmp_path / ".quickscale" / "wheels"
        wheels_dir.mkdir(parents=True, exist_ok=True)
        (wheels_dir / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core0")
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = {path = ".quickscale/wheels/'
            'quickscale_core-0.91.0-py3-none-any.whl"}\n',
            encoding="utf-8",
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "ui-kit-lockstep-adoption" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes

    def test_adoption_only_missing_lockstep_refuses_before_any_write(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A no-delta adoption-only apply refuses before normalization.

        No delta means no dependency sync will run, so a recorded kit
        step whose UI pin is missing refuses under the lock before the
        intent bind or any normalization write, with bytes unchanged.
        """
        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        _config_obj, state, _ctx_obj = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        (tmp_path / ".quickscale" / "apply-recovery.yml").unlink()
        ctx = _ctx(
            tmp_path,
            _config_obj,
            pending=False,
            delta_changes=False,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._context._context_needs_adoption_refresh",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands._steps._execute_apply_steps_locked",
                    Mock(),
                ) as locked:
                    with pytest.raises(click.ClickException) as raised:
                        _steps._execute_apply_steps(
                            ctx,
                            force=False,
                            no_docker=False,
                            no_modules=False,
                        )

        locked.assert_not_called()
        assert "ui-kit-lockstep-adoption" in str(raised.value)
        assert LedgerManager(tmp_path).load() is None
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes

    def test_discard_legacy_retry_refuses_before_publishing_snapshot(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A legacy discard retry refuses before snapshot publication.

        The legacy ledger carries the snapshot whose publication would
        rewrite ``state.yml``; with an unrepairable missing UI pin the
        locked recheck refuses on the merged in-memory snapshot first,
        leaving both state and ledger bytes untouched.
        """
        import yaml

        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        config, state, _ctx_obj = self._blog_missing_lockstep_arrange(
            tmp_path, ui_dependency='">=0.90.0,<0.91.0"'
        )
        # (tracking format set to 1 in the legacy document below so the
        # changed-intent discard refusal does not fire first)
        legacy_document = {
            "version": "1",
            "project": {
                "slug": "demo",
                "package": "demo",
                "theme": "showcase_react",
                "project_contract": "0.90.0",
                "adopted_contract_steps": ["ui-kit-lockstep-adoption"],
                "created_at": "2025-01-01T00:00:00",
                "last_applied": "2025-06-01T00:00:00",
            },
            "modules": {
                "blog": {
                    "name": "blog",
                    "version": "0.91.0",
                    "commit_sha": "c" * 40,
                    "embedded_at": "2025-01-01T00:00:00",
                    "options": {},
                }
            },
            "git_index_checkpoint": "abc123",
            # A tracking-format ledger (the format-1 fresh-bind shape)
            # for the changed-intent discard path, not a submit-owing
            # reconciled resume (which requires the format-2 stamp).
            "railway_deploy_tracking_format": 1,
        }
        (tmp_path / ".quickscale" / "apply-recovery.yml").write_text(
            yaml.safe_dump(legacy_document, sort_keys=False)
        )
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            discard=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        ledger_bytes = (tmp_path / ".quickscale" / "apply-recovery.yml").read_bytes()
        with (
            patch(
                "quickscale_cli.commands._state._warn_version_drift_for_apply",
                Mock(),
            ),
            patch(
                "quickscale_cli.commands._split_refs._validate_split_ref_override_coverage",
                Mock(),
            ),
            patch(
                "quickscale_cli.commands._context_provenance._attempt_provenance_repair_if_needed",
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
            patch("quickscale_core.advisory_lock.AdvisoryLock", Mock()),
            patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked,
        ):
            with pytest.raises(click.ClickException) as raised:
                _steps._execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )

        locked.assert_not_called()
        assert "ui-kit-lockstep-adoption" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (
            tmp_path / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes

    def test_discard_legacy_retry_with_repairable_pin_publishes_snapshot(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An accepted legacy discard publishes the merged snapshot.

        Blog is recorded only in the legacy snapshot (the authoritative
        state has no modules): with a repairable UI pin the discard is
        admitted on the merged view, the snapshot publishes after
        admission, and the retry reaches the locked runner.
        """
        import yaml

        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        config, state, _ctx_obj = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        # The authoritative state deliberately lacks the module: only
        # the legacy snapshot records Blog.
        state.modules = {}
        StateManager(tmp_path).save(state)
        legacy_document = {
            "version": "1",
            "project": {
                "slug": "demo",
                "package": "demo",
                "theme": "showcase_react",
                "project_contract": "0.90.0",
                "adopted_contract_steps": ["ui-kit-lockstep-adoption"],
                "created_at": "2025-01-01T00:00:00",
                "last_applied": "2025-06-01T00:00:00",
            },
            "modules": {
                "blog": {
                    "name": "blog",
                    "version": "0.91.0",
                    "commit_sha": "c" * 40,
                    "embedded_at": "2025-01-01T00:00:00",
                    "options": {},
                }
            },
            "git_index_checkpoint": "abc123",
            # A tracking-format ledger (the format-1 fresh-bind shape)
            # for the changed-intent discard path, not a submit-owing
            # reconciled resume (which requires the format-2 stamp).
            "railway_deploy_tracking_format": 1,
        }
        (tmp_path / ".quickscale" / "apply-recovery.yml").write_text(
            yaml.safe_dump(legacy_document, sort_keys=False)
        )
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            discard=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        with (
            patch(
                "quickscale_cli.commands._state._warn_version_drift_for_apply",
                Mock(),
            ),
            patch(
                "quickscale_cli.commands._split_refs._validate_split_ref_override_coverage",
                Mock(),
            ),
            patch(
                "quickscale_cli.commands._context_provenance._attempt_provenance_repair_if_needed",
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
            patch("quickscale_core.advisory_lock.AdvisoryLock", Mock()),
            patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked,
        ):
            _steps._execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )

        locked.assert_called_once()
        published = StateManager(tmp_path).load()
        assert published is not None
        assert published.project.last_applied == "2025-06-01T00:00:00"
        assert "blog" in published.modules

    def test_normalization_only_missing_lockstep_refuses_before_writing_yaml(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A normalization-only apply refuses before persisting YAML.

        No delta, no adoption work, and no provenance repair (Blog
        carries a commit SHA), but normalization is pending: the
        recorded lockstep failure refuses under the lock before the
        normalized configuration write, with YAML and state unchanged.
        Removing the normalization clause reopens this write path.
        """
        from quickscale_cli.commands._context import (
            _provenance_repair_might_be_needed,
        )

        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        _config_obj, state, _ctx_obj = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        (tmp_path / ".quickscale" / "apply-recovery.yml").unlink()
        state.modules["blog"].commit_sha = "c" * 40
        StateManager(tmp_path).save(state)
        (tmp_path / "quickscale.yml").write_text(
            "version: '1'\nproject: {slug: demo, package: demo}\n",
            encoding="utf-8",
        )
        ctx = _ctx(
            tmp_path,
            _config_obj,
            pending=False,
            delta_changes=False,
            existing_state=state,
            acknowledge_contract_vintage=True,
        )
        assert _provenance_repair_might_be_needed(ctx) is False
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        yaml_bytes = (tmp_path / "quickscale.yml").read_bytes()
        with _patched_apply_entry():
            with (
                patch(
                    "quickscale_cli.commands._config._normalization_pending",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.commands._steps._execute_apply_steps_locked",
                    Mock(),
                ) as locked,
            ):
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "ui-kit-lockstep-adoption" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "quickscale.yml").read_bytes() == yaml_bytes

    def test_provenance_only_missing_lockstep_refuses_before_any_write(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A provenance-only apply refuses before repair or persist.

        No delta, no adoption work, and no normalization pending, but
        Blog lacks a commit SHA so provenance repair would write: the
        recorded lockstep failure refuses first, YAML/state unchanged.
        """
        from quickscale_cli.commands._context import (
            _provenance_repair_might_be_needed,
        )

        monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
        _config_obj, state, _ctx_obj = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        (tmp_path / ".quickscale" / "apply-recovery.yml").unlink()
        (tmp_path / "quickscale.yml").write_text(
            "version: '1'\nproject: {slug: demo, package: demo}\n",
            encoding="utf-8",
        )
        ctx = _ctx(
            tmp_path,
            _config_obj,
            pending=False,
            delta_changes=False,
            existing_state=state,
            acknowledge_contract_vintage=True,
        )
        assert _provenance_repair_might_be_needed(ctx) is True
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        yaml_bytes = (tmp_path / "quickscale.yml").read_bytes()
        with _patched_apply_entry():
            with (
                patch(
                    "quickscale_cli.commands._config._normalization_pending",
                    return_value=False,
                ),
                patch(
                    "quickscale_cli.commands._steps._execute_apply_steps_locked",
                    Mock(),
                ) as locked,
            ):
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "ui-kit-lockstep-adoption" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "quickscale.yml").read_bytes() == yaml_bytes

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can read mode-000 files")
    def test_missing_lockstep_refuses_unreadable_wheelhouse_wheel(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An unreadable staged UI wheel refuses naming the wheel.

        The core candidate is readable and would be pinned first by the
        real sync; the unreadable UI candidate refuses at prediction
        instead, leaving project and ledger bytes unchanged.
        """
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
        ui_wheel = wheelhouse / "quickscale_ui-0.91.0-py3-none-any.whl"
        ui_wheel.write_bytes(b"ui")
        ui_wheel.chmod(0o000)
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        ledger_bytes = (tmp_path / ".quickscale" / "apply-recovery.yml").read_bytes()
        try:
            with _patched_apply_entry():
                with patch(
                    "quickscale_cli.commands._steps._execute_apply_steps_locked",
                    Mock(),
                ) as locked:
                    with pytest.raises(click.ClickException) as raised:
                        _steps._execute_apply_steps(
                            ctx,
                            force=False,
                            no_docker=False,
                            no_modules=False,
                        )
        finally:
            ui_wheel.chmod(0o644)

        locked.assert_not_called()
        assert "quickscale_ui-0.91.0" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes
        assert (
            tmp_path / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can write mode-0444 files")
    def test_missing_lockstep_refuses_readonly_cached_wheel_destination(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A differing read-only cached UI wheel refuses before sync.

        A stale UI wheel sits mode-0444 in the project cache: sync
        would have to overwrite it (identical bytes are reused), so
        prediction refuses naming the destination instead of admitting
        a sync that rewrites the core pin and then fails copying UI.
        """
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
        (wheelhouse / "quickscale_ui-0.91.0-py3-none-any.whl").write_bytes(b"ui")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        wheels_dir = tmp_path / ".quickscale" / "wheels"
        wheels_dir.mkdir(parents=True, exist_ok=True)
        cached_ui = wheels_dir / "quickscale_ui-0.91.0-py3-none-any.whl"
        cached_ui.write_bytes(b"stale")
        cached_ui.chmod(0o444)
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        ledger_bytes = (tmp_path / ".quickscale" / "apply-recovery.yml").read_bytes()
        try:
            with _patched_apply_entry():
                with patch(
                    "quickscale_cli.commands._steps._execute_apply_steps_locked",
                    Mock(),
                ) as locked:
                    with pytest.raises(click.ClickException) as raised:
                        _steps._execute_apply_steps(
                            ctx,
                            force=False,
                            no_docker=False,
                            no_modules=False,
                        )
        finally:
            cached_ui.chmod(0o644)

        locked.assert_not_called()
        assert "quickscale_ui-0.91.0" in str(raised.value)
        assert ".quickscale/wheels" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes
        assert (
            tmp_path / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can write mode-0444 files")
    def test_missing_lockstep_admits_identical_readonly_cached_wheel(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An identical read-only cached wheel is reused by real sync.

        The mode-0444 cached UI wheel carries the staged bytes: sync
        reuses it without reopening for write, so the gate admits and
        the real sync adds the UI pin without error.
        """
        from quickscale_cli.utils.module_dependency_sync import (
            sync_project_module_dependencies,
        )

        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
        (wheelhouse / "quickscale_ui-0.91.0-py3-none-any.whl").write_bytes(b"ui")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        wheels_dir = tmp_path / ".quickscale" / "wheels"
        wheels_dir.mkdir(parents=True, exist_ok=True)
        cached_ui = wheels_dir / "quickscale_ui-0.91.0-py3-none-any.whl"
        cached_ui.write_bytes(b"ui")
        cached_ui.chmod(0o444)
        try:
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
            result = sync_project_module_dependencies(tmp_path, {"blog": {}})
            assert "quickscale-ui" in result.added_package_dependencies
            assert self._root_dependencies(tmp_path)["quickscale-ui"] == {
                "path": ".quickscale/wheels/quickscale_ui-0.91.0-py3-none-any.whl"
            }
        finally:
            cached_ui.chmod(0o644)

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can write mode-0555 dirs")
    def test_missing_lockstep_refuses_uncreatable_cached_wheel_destination(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A non-writable cache directory refuses before any pin change.

        The core wheel is already cached writable so phase one leaves
        it alone, but the wheels directory is mode-0555 and no UI wheel
        is cached: sync could not create the UI destination, so the
        gate refuses naming it with project bytes unchanged.
        """
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
        (wheelhouse / "quickscale_ui-0.91.0-py3-none-any.whl").write_bytes(b"ui")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        wheels_dir = tmp_path / ".quickscale" / "wheels"
        wheels_dir.mkdir(parents=True, exist_ok=True)
        (wheels_dir / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = {path = ".quickscale/wheels/'
            'quickscale_core-0.91.0-py3-none-any.whl"}\n',
            encoding="utf-8",
        )
        wheels_dir.chmod(0o555)
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        try:
            with _patched_apply_entry():
                with patch(
                    "quickscale_cli.commands._steps._execute_apply_steps_locked",
                    Mock(),
                ) as locked:
                    with pytest.raises(click.ClickException) as raised:
                        _steps._execute_apply_steps(
                            ctx,
                            force=False,
                            no_docker=False,
                            no_modules=False,
                        )
        finally:
            wheels_dir.chmod(0o755)

        locked.assert_not_called()
        assert "quickscale_ui-0.91.0" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can write mode-0444 files")
    def test_two_declarers_reuse_readonly_staged_wheel_in_real_sync(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Two declarers copy the read-only staged wheel only once.

        Blog and Listings both declare the missing UI pin and the staged
        wheel is mode-0444 with no cached copy: the first sync copy
        creates the read-only destination, the second reuses it
        instead of failing after the core pin was rewritten.
        """
        from quickscale_cli.utils.module_dependency_sync import (
            sync_project_module_dependencies,
        )

        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
        ui_wheel = wheelhouse / "quickscale_ui-0.91.0-py3-none-any.whl"
        ui_wheel.write_bytes(b"ui")
        ui_wheel.chmod(0o444)
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        listings_dir = tmp_path / "modules" / "listings"
        listings_dir.mkdir(parents=True, exist_ok=True)
        repo_root = Path(__file__).resolve().parents[2]
        (listings_dir / "module.yml").write_text(
            (repo_root / "quickscale_modules/listings/module.yml").read_text()
        )
        (listings_dir / "pyproject.toml").write_text(
            (repo_root / "quickscale_modules/listings/pyproject.toml").read_text()
        )
        try:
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
            result = sync_project_module_dependencies(
                tmp_path, {"blog": {}, "listings": {}}
            )
            assert "quickscale-ui" in result.added_package_dependencies
            cached_ui = tmp_path / ".quickscale" / "wheels" / ui_wheel.name
            assert cached_ui.read_bytes() == b"ui"
        finally:
            ui_wheel.chmod(0o644)

    def test_missing_lockstep_refuses_directory_at_wheel_destination(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A directory at the wheel destination refuses before writes.

        ``copy2`` would copy the staged wheel into that directory and
        pin the directory itself: prediction refuses naming the path,
        leaving project and ledger bytes unchanged.
        """
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
        (wheelhouse / "quickscale_ui-0.91.0-py3-none-any.whl").write_bytes(b"ui")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        blocked = (
            tmp_path
            / ".quickscale"
            / "wheels"
            / "quickscale_ui-0.91.0-py3-none-any.whl"
        )
        blocked.mkdir(parents=True)
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        ledger_bytes = (tmp_path / ".quickscale" / "apply-recovery.yml").read_bytes()
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert "quickscale_ui-0.91.0" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes
        assert (
            tmp_path / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes

    @pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses directory modes")
    def test_missing_lockstep_refuses_untraversable_wheel_cache_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A mode-0600 cache directory refuses naming the destination.

        Write permission without search permission cannot create the
        cached wheels: prediction refuses before the runner instead of
        admitting a sync that fails copying the core wheel.
        """
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(b"core")
        (wheelhouse / "quickscale_ui-0.91.0-py3-none-any.whl").write_bytes(b"ui")
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
        _config_obj, _state, ctx = self._blog_missing_lockstep_arrange(
            tmp_path,
            ui_dependency='{path = "../../quickscale_ui", develop = true}',
        )
        wheels_dir = tmp_path / ".quickscale" / "wheels"
        wheels_dir.mkdir(parents=True, exist_ok=True)
        wheels_dir.chmod(0o600)
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()
        pyproject_bytes = (tmp_path / "pyproject.toml").read_bytes()
        try:
            with _patched_apply_entry():
                with patch(
                    "quickscale_cli.commands._steps._execute_apply_steps_locked",
                    Mock(),
                ) as locked:
                    with pytest.raises(click.ClickException) as raised:
                        _steps._execute_apply_steps(
                            ctx,
                            force=False,
                            no_docker=False,
                            no_modules=False,
                        )
        finally:
            wheels_dir.chmod(0o755)

        locked.assert_not_called()
        assert "quickscale" in str(raised.value)
        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (tmp_path / "pyproject.toml").read_bytes() == pyproject_bytes

    def test_lockstep_gate_refuses_undecodable_pyproject_without_crashing(
        self, tmp_path: Path
    ) -> None:
        """Invalid UTF-8 declarations refuse with the recorder diagnostic."""
        config, state, step = self._kit_lockstep_arrange(
            tmp_path, APPLY_STEPS[8].step_id
        )
        (tmp_path / "pyproject.toml").write_bytes(b"\xff\xfe invalid utf-8")
        ctx = _ctx(
            tmp_path,
            config,
            pending=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        with _patched_apply_entry():
            with patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked",
                Mock(),
            ) as locked:
                with pytest.raises(click.ClickException) as raised:
                    _steps._execute_apply_steps(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                    )

        locked.assert_not_called()
        assert step.id in str(raised.value)

    def test_discard_recovery_reaches_a_fresh_path(self, tmp_path: Path) -> None:
        _seed_ledger(tmp_path, config=_config(modules=_analytics(enabled=True)))
        current = _config(modules=_analytics(enabled=False))
        ctx = _ctx(
            tmp_path,
            current,
            pending=True,
            discard=True,
            existing_state=self._existing_state(),
            confirm_contract_adoption=True,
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
            confirm_contract_adoption=True,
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
            confirm_contract_adoption=True,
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

    @pytest.mark.parametrize(
        "failure", ["before-start", "unresolved", "invalid-input", "after-start"]
    )
    def test_docker_failure_stops_before_advancing_past_startup(
        self, tmp_path: Path, failure: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config = _config(docker_start=True)
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
        )
        StateManager(tmp_path).save(state)
        manager = LedgerManager(tmp_path)
        ctx = _ctx(tmp_path, config, pending=False, existing_state=state)
        _enforce(ctx)
        save = LedgerManager.save

        def save_checkpoint(manager, record):
            if failure == "before-start" and (
                record.resume_checkpoint.resume_step_id == APPLY_STEPS[11].step_id
            ):
                raise LedgerError("injected pre-start save failure")
            if failure == "after-start" and record.docker_evidence is not None:
                raise LedgerError("injected evidence save failure")
            save(manager, record)

        expected_error = (
            pytest.raises(click.Abort)
            if failure in {"unresolved", "invalid-input"}
            else pytest.raises(
                click.ClickException,
                match=(
                    "Docker was not started"
                    if failure == "before-start"
                    else "Could not save Docker startup evidence"
                ),
            )
        )
        with (
            patch.object(_steps, "_embed_modules_for_apply"),
            patch.object(
                _steps, "_resume_post_embed_state", return_value=(state, "abc123")
            ),
            patch.object(_steps, "_run_managed_artifact_steps"),
            patch.object(_steps, "_run_env_example_sync_steps"),
            patch.object(_steps, "_run_module_dependency_steps"),
            patch.object(_steps, "_run_dependency_setup_step"),
            patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
            patch(
                "quickscale_cli.commands._finalize._confirm_destructive_remote_phase"
            ),
            patch("quickscale_cli.commands._finalize._exec_step_apply_mutable_config"),
            patch(
                "quickscale_cli.utils.docker_utils.build_backend_compose_environment",
                side_effect=ValueError("invalid resource prefix")
                if failure == "invalid-input"
                else None,
                return_value={},
            ),
            patch(
                "quickscale_cli.utils._compose_identity.resolve_compose_identity",
                return_value=(
                    None
                    if failure == "unresolved"
                    else Mock(config_digest="a" * 64, project_name="demo")
                ),
            ) as resolve,
            patch(
                "quickscale_cli.commands._steps_docker._docker_ownership.established_target_conflict",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_ownership.namespace_witness",
                return_value=(None, None),
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_ownership.reset_admission",
                return_value=(False, None),
            ),
            patch(
                "quickscale_cli.utils._docker_evidence.first_start_volume_conflict",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._runtime._start_docker", return_value=True
            ) as start,
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.build_evidence",
                return_value=_evidence(),
            ),
            patch.object(_steps, "_run_migration_step") as migrate,
            patch.object(_steps, "_run_final_apply_steps") as suffix,
            patch.object(LedgerManager, "save", save_checkpoint),
            expected_error as caught,
        ):
            _steps._execute_apply_steps_locked(
                ctx, force=False, no_docker=False, no_modules=False
            )
        assert resolve.call_count == (failure in {"unresolved", "after-start"})
        assert start.call_count == (failure == "after-start")
        migrate.assert_not_called()
        suffix.assert_not_called()
        ledger = manager.load()
        assert ledger is not None and ledger.resume_checkpoint is not None
        assert (
            ledger.resume_checkpoint.resume_step_id
            == APPLY_STEPS[2 if failure == "before-start" else 11].step_id
        )
        assert ledger.docker_evidence is None
        assert APPLY_STEPS[11].step_id not in (ledger.step_progress or {})
        if failure == "unresolved":
            assert "Cannot resolve the Compose target" in capsys.readouterr().out
        elif failure == "invalid-input":
            assert "invalid resource prefix" in capsys.readouterr().out
        else:
            message = str(caught.value)
            assert ".quickscale/apply-recovery.yml" in message
            assert "Check that QuickScale can write" in message

    def test_fresh_start_resolves_with_nested_cli_environment(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from quickscale_cli.commands import _steps_docker

        monkeypatch.delenv("PYTHONPATH", raising=False)

        def resolve_model(_path, *, environment):
            return SimpleNamespace(
                config_digest=environment.get("PYTHONPATH", "default"),
                project_name="demo",
            )

        ctx = _ctx(tmp_path, _config(docker_start=True), pending=False)
        checkpoint = Mock()
        with (
            patch(
                "quickscale_cli.utils._docker_evidence.first_start_volume_conflict",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands.apply_support._build_quickscale_env",
                side_effect=lambda: {"PYTHONPATH": "/source-tree"},
            ),
            patch(
                "quickscale_cli.commands.apply_support._build_quickscale_env",
                side_effect=lambda: {"PYTHONPATH": "/source-tree"},
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.build_evidence",
                return_value=_evidence(),
            ),
            patch(
                "quickscale_cli.utils._compose_identity.resolve_compose_identity",
                side_effect=resolve_model,
            ),
            patch(
                "quickscale_cli.commands._git_ops._run_command", return_value=(True, "")
            ) as child,
        ):
            started, preflight = _steps_docker._run_docker_startup_step(
                ctx,
                post_embed_state=None,
                checkpoint_tree_id="abc123",
                should_auto_start_docker=True,
                verbose_docker=False,
                should_run=lambda _: True,
                checkpoint_step=checkpoint,
            )

        assert started is True
        assert preflight.fingerprint == "/source-tree"
        child.assert_called_once()
        assert child.call_args.kwargs["env"]["PYTHONPATH"] == "/source-tree"
        checkpoint.assert_called_once()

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
        ("next_step", "evidence"),
        [
            (APPLY_STEPS[12], None),
            (APPLY_STEPS[12], {"fingerprint": "digest", "environment": {}}),
            (APPLY_STEPS[13], None),
            (APPLY_STEPS[13], {"fingerprint": "digest", "environment": {}}),
        ],
        ids=[
            "migration-missing",
            "migration-legacy",
            "deploy-missing",
            "deploy-legacy",
        ],
    )
    def test_unverifiable_docker_target_blocks_before_any_step(
        self, tmp_path: Path, next_step, evidence
    ) -> None:
        config = _config(docker_start=True)
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=next_step.step_id,
            docker_evidence=evidence,
        )
        manager = LedgerManager(tmp_path)
        ledger = manager.load()
        assert ledger is not None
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
                "quickscale_cli.commands._steps_docker._resolve_startup_identity"
            ) as census,
            patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
            patch("quickscale_cli.commands._embedding._embed_modules_step") as embed,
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
        embed.assert_not_called()
        migrate.assert_not_called()
        deploy.assert_not_called()
        finalize.assert_not_called()
        assert manager.load() == ledger


class TestVerifiedDockerRetry:
    """A Docker resume proceeds only while its evidence matches the live target."""

    def _state(self) -> QuickScaleState:
        return QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={},
        )

    def _locked_run(self, tmp_path: Path, config, *, state):
        return _ctx(tmp_path, config, pending=True, existing_state=state)

    @contextmanager
    def _patch_common(self):
        with (
            patch("quickscale_cli.commands._steps._embed_modules_for_apply"),
            patch.object(
                _steps,
                "_resume_post_embed_state",
                return_value=(self._state(), "abc123"),
            ),
            patch.object(_steps, "_run_managed_artifact_steps"),
            patch.object(_steps, "_run_env_example_sync_steps"),
            patch.object(_steps, "_run_module_dependency_steps"),
            patch.object(_steps, "_run_dependency_setup_step"),
            patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
            patch(
                "quickscale_cli.commands._finalize._confirm_destructive_remote_phase"
            ),
            patch("quickscale_cli.commands._finalize._exec_step_apply_mutable_config"),
            patch.object(_steps, "_run_final_apply_steps"),
        ):
            yield

    def test_verified_evidence_resumes_migration_after_a_completed_startup(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        config = _config(docker_start=True)
        evidence = _evidence(database=_database_evidence())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[12].step_id,
            docker_evidence=evidence,
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, existing_state=state)
        identity = Mock(config_digest="a" * 64)
        migrate = Mock(return_value=True)
        with (
            patch(
                "quickscale_cli.commands._runtime._start_docker", return_value=True
            ) as start,
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker", migrate
            ) as run_migrations,
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                return_value=EvidenceCheck(
                    True, identity=identity, environment={"QS_RESOURCE_PREFIX": "run-a"}
                ),
            ) as verify,
            patch(
                "quickscale_cli.commands._steps_docker._development_up._handle_superuser_after_up"
            ),
            self._patch_common(),
        ):
            _steps._execute_apply_steps_locked(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                has_pending_post_embed_recovery=True,
            )

        assert verify.call_count >= 2
        start.assert_not_called()
        assert run_migrations.call_args.kwargs["docker_evidence"] == evidence
        run_migrations.assert_called_once()
        assert run_migrations.call_args.kwargs["docker_evidence"] == evidence
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.resume_checkpoint is not None
        assert ledger.resume_checkpoint.resume_step_id == APPLY_STEPS[13].step_id
        assert ledger.docker_evidence["database"] == _database_evidence()

    def test_restart_after_migration_reruns_the_idempotent_migration(
        self, tmp_path: Path
    ) -> None:
        """A crash after migration but before the checkpoint verifies and reruns."""
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.commands._steps_docker import _run_migration_step
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        config = _config(docker_start=True)
        evidence = _evidence(database=_database_evidence())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[12].step_id,
            docker_evidence=evidence,
        )
        ctx = _ctx(tmp_path, config, pending=True)
        identity = Mock(config_digest="a" * 64)
        checkpoint = Mock()
        migrate = Mock(return_value=True)
        with (
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                return_value=EvidenceCheck(True, identity=identity, environment={}),
            ),
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker", migrate
            ) as run_migrations,
        ):
            _run_migration_step(
                ctx,
                post_embed_state=None,
                checkpoint_tree_id="abc123",
                should_auto_start_docker=True,
                docker_started=True,
                should_run_local_migrations=False,
                should_run=lambda _: True,
                checkpoint_step=checkpoint,
                compose_preflight=StaleVolumePreflight(
                    True, identity, identity.config_digest, {}, evidence
                ),
                saved_evidence=evidence,
            )

        run_migrations.assert_called_once()
        assert run_migrations.call_args.kwargs["docker_evidence"] == evidence
        checkpoint.assert_called_once()

    def test_changed_live_evidence_blocks_before_migration(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        config = _config(docker_start=True)
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[12].step_id,
            docker_evidence=_evidence(database=_database_evidence()),
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, existing_state=state)
        with (
            patch("quickscale_cli.commands._runtime._start_docker") as start,
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker"
            ) as migrate,
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                return_value=EvidenceCheck(False, "the Docker daemon changed"),
            ),
            self._patch_common(),
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )
        start.assert_not_called()
        migrate.assert_not_called()

    def test_missing_database_evidence_blocks_before_startup(
        self, tmp_path: Path
    ) -> None:
        config = _config(docker_start=True)
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[12].step_id,
            docker_evidence=_evidence(),
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, existing_state=state)
        with (
            patch("quickscale_cli.commands._runtime._start_docker") as start,
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker"
            ) as migrate,
            self._patch_common(),
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )
        start.assert_not_called()
        migrate.assert_not_called()

    def test_legacy_pre_start_checkpoint_refuses_before_any_step(
        self, tmp_path: Path
    ) -> None:
        config = _config(docker_start=True)
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[11].step_id,
            first_provision=None,
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, existing_state=state)
        with (
            patch("quickscale_cli.commands._embedding._embed_modules_step") as embed,
            patch("quickscale_cli.commands._runtime._start_docker") as start,
        ):
            with pytest.raises(click.ClickException, match="predates"):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )
        embed.assert_not_called()
        start.assert_not_called()

    def test_resumed_first_provision_without_evidence_preserves_volumes(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.commands._steps_docker import _run_docker_startup_step

        config = _config(docker_start=True)
        ctx = _ctx(tmp_path, config, pending=True, existing_state=self._state())
        preflight = __import__(
            "quickscale_cli.commands._runtime", fromlist=["StaleVolumePreflight"]
        ).StaleVolumePreflight(
            True, Mock(volumes={}, project_name="demo"), "digest", {}
        )
        with (
            patch(
                "quickscale_cli.commands._steps_docker._resolve_startup_identity",
                return_value=preflight,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
                return_value="volume 'demo_postgres_data' already exists",
            ),
            patch("quickscale_cli.commands._runtime._start_docker") as start,
        ):
            with pytest.raises(click.Abort):
                _run_docker_startup_step(
                    ctx,
                    post_embed_state=None,
                    checkpoint_tree_id="abc123",
                    should_auto_start_docker=True,
                    verbose_docker=False,
                    should_run=lambda _: True,
                    checkpoint_step=Mock(),
                )
        start.assert_not_called()

    def test_resumed_first_provision_with_absent_volumes_starts(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.commands._steps_docker import _run_docker_startup_step

        config = _config(docker_start=True)
        ctx = _ctx(tmp_path, config, pending=True, existing_state=self._state())
        preflight = StaleVolumePreflight(
            True, Mock(volumes={}, project_name="demo"), "digest", {}
        )
        evidence = _evidence(database=_database_evidence())
        checkpoint = Mock()
        with (
            patch(
                "quickscale_cli.commands._steps_docker._resolve_startup_identity",
                return_value=preflight,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.build_evidence",
                return_value=evidence,
            ),
            patch(
                "quickscale_cli.commands._runtime._start_docker", return_value=True
            ) as start,
        ):
            started, carried = _run_docker_startup_step(
                ctx,
                post_embed_state=None,
                checkpoint_tree_id="abc123",
                should_auto_start_docker=True,
                verbose_docker=False,
                should_run=lambda _: True,
                checkpoint_step=checkpoint,
            )

        assert started is True
        assert carried.evidence == evidence
        start.assert_called_once()
        assert start.call_args.kwargs["first_start"] is True

    def test_startup_records_database_evidence_before_migration(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.commands._steps_docker import _run_docker_startup_step

        config = _config(docker_start=True)
        ctx = _ctx(tmp_path, config, pending=True, existing_state=self._state())
        evidence = _evidence(database=_database_evidence())
        checkpoint = Mock()
        preflight = StaleVolumePreflight(
            True, Mock(volumes={}, project_name="demo"), "digest", {}
        )
        with (
            patch(
                "quickscale_cli.commands._steps_docker._resolve_startup_identity",
                return_value=preflight,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.build_evidence",
                return_value=evidence,
            ),
            patch("quickscale_cli.commands._runtime._start_docker", return_value=True),
        ):
            started, carried = _run_docker_startup_step(
                ctx,
                post_embed_state=None,
                checkpoint_tree_id="abc123",
                should_auto_start_docker=True,
                verbose_docker=False,
                should_run=lambda _: True,
                checkpoint_step=checkpoint,
            )

        assert started is True
        assert carried.evidence == evidence
        assert checkpoint.call_args.kwargs["docker_evidence"] == evidence
        assert checkpoint.call_args.kwargs["first_provision"] is False
        assert checkpoint.call_args.kwargs["docker_evidence"]["database"] == (
            _database_evidence()
        )

    def test_stopped_target_refuses_without_attachment(self, tmp_path: Path) -> None:
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        config = _config(docker_start=True)
        evidence = _evidence(database=_database_evidence())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[12].step_id,
            docker_evidence=evidence,
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, existing_state=state)
        identity = Mock(config_digest="a" * 64)
        responses = iter(
            [
                EvidenceCheck(True, identity=identity, environment={}),
                EvidenceCheck(False, "the database target cannot be queried"),
            ]
        )

        with (
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                side_effect=lambda *a, **k: next(responses),
            ),
            patch("quickscale_cli.commands._runtime._start_docker") as start,
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker"
            ) as migrate,
            self._patch_common(),
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )
        start.assert_not_called()
        migrate.assert_not_called()

    def test_persisted_evidence_reloads_for_the_migration_stage(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.commands._steps_docker import _run_migration_step
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        config = _config(docker_start=True)
        evidence = _evidence(
            database=_database_evidence(),
            environment={"QS_RESOURCE_PREFIX": "run-a"},
        )
        manager = LedgerManager(tmp_path)
        manager.save(
            RecoveryLedger(
                git_index_checkpoint="abc123",
                first_provision=True,
            )
        )
        executor = _steps._apply.ApplyExecutor(tmp_path)
        executor.checkpoint_step(
            APPLY_STEPS[11],
            docker_evidence=evidence,
            first_provision=False,
        )
        reloaded = _steps._apply.ApplyExecutor(tmp_path).load_ledger()
        assert reloaded is not None
        assert reloaded.resume_checkpoint is not None
        assert reloaded.resume_checkpoint.resume_step_id == APPLY_STEPS[12].step_id
        assert reloaded.docker_evidence == evidence
        assert reloaded.first_provision is False

        ctx = _ctx(tmp_path, config, pending=True)
        seen: dict[str, object] = {}

        def _verify(candidate, path, *, base_environment=None, require_database):
            seen["evidence"] = candidate
            seen["environment"] = dict(base_environment or {})
            seen["require_database"] = require_database
            return EvidenceCheck(
                True,
                identity=Mock(config_digest="a" * 64),
                environment=dict(base_environment or {}),
            )

        with (
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                side_effect=_verify,
            ),
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker",
                return_value=True,
            ) as migrate,
            patch(
                "quickscale_cli.commands._steps_docker._development_up._handle_superuser_after_up"
            ),
        ):
            _run_migration_step(
                ctx,
                post_embed_state=None,
                checkpoint_tree_id="abc123",
                should_auto_start_docker=True,
                docker_started=True,
                should_run_local_migrations=False,
                should_run=lambda _: True,
                checkpoint_step=Mock(),
                saved_evidence=reloaded.docker_evidence,
            )

        assert seen["evidence"] == evidence
        assert seen["require_database"] is True
        assert seen["evidence"]["environment"]["QS_RESOURCE_PREFIX"] == "run-a"
        migrate.assert_called_once()
        assert migrate.call_args.kwargs["docker_evidence"] == evidence

    def test_first_provision_resume_runs_the_census_before_startup(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.commands._steps_docker import _run_docker_startup_step

        config = _config(docker_start=True)
        ctx = _ctx(tmp_path, config, pending=True, existing_state=self._state())
        preflight = StaleVolumePreflight(
            True, Mock(volumes={}, project_name="demo"), "digest", {}
        )
        with (
            patch(
                "quickscale_cli.commands._steps_docker._resolve_startup_identity",
                return_value=preflight,
            ) as resolve,
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
                return_value=None,
            ) as conflict,
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.build_evidence",
                return_value=_evidence(),
            ),
            patch(
                "quickscale_cli.commands._runtime._start_docker", return_value=True
            ) as start,
        ):
            started, carried = _run_docker_startup_step(
                ctx,
                post_embed_state=None,
                checkpoint_tree_id="abc123",
                should_auto_start_docker=True,
                verbose_docker=False,
                should_run=lambda _: True,
                checkpoint_step=Mock(),
            )

        assert started is True
        resolve.assert_called_once_with(ctx)
        conflict.assert_called_once_with(preflight.identity)
        assert start.call_args.kwargs["skip_migrations"] is True
        assert start.call_args.kwargs["first_start"] is True
        assert carried.evidence == _evidence()

    def test_first_start_refuses_an_existing_volume_before_attachment(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.commands._steps_docker import _run_docker_startup_step

        config = _config(docker_start=True)
        ctx = _ctx(tmp_path, config, pending=True, existing_state=self._state())
        preflight = StaleVolumePreflight(
            True, Mock(volumes={}, project_name="demo"), "digest", {}
        )
        with (
            patch(
                "quickscale_cli.commands._steps_docker._resolve_startup_identity",
                return_value=preflight,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
                return_value="volume 'demo_postgres_data' already exists",
            ),
            patch("quickscale_cli.commands._runtime._start_docker") as start,
        ):
            with pytest.raises(click.Abort):
                _run_docker_startup_step(
                    ctx,
                    post_embed_state=None,
                    checkpoint_tree_id="abc123",
                    should_auto_start_docker=True,
                    verbose_docker=False,
                    should_run=lambda _: True,
                    checkpoint_step=Mock(),
                )
        start.assert_not_called()


class TestEstablishedTargetBranch:
    """The runner selects the established branch for a no-ledger project.

    Live ownership behavior is exercised end to end by
    ``TestEstablishedRunnerOwnership`` in the Docker-evidence suite.
    """

    def _state(self) -> QuickScaleState:
        return QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={},
        )

    def _preflight(self):
        from quickscale_cli.commands._runtime import StaleVolumePreflight

        identity = Mock(project_name="demo", volumes={}, config_digest="a" * 64)
        return StaleVolumePreflight(True, identity, "a" * 64, {})

    @contextmanager
    def _environment(self, tmp_path: Path, *, evidence, established):
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        preflight = self._preflight()
        with (
            patch.object(_steps, "_embed_modules_for_apply"),
            patch.object(
                _steps,
                "_resume_post_embed_state",
                return_value=(self._state(), "abc123"),
            ),
            patch.object(_steps, "_run_managed_artifact_steps"),
            patch.object(_steps, "_run_env_example_sync_steps"),
            patch.object(_steps, "_run_module_dependency_steps"),
            patch.object(_steps, "_run_dependency_setup_step"),
            patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
            patch(
                "quickscale_cli.commands._finalize._confirm_destructive_remote_phase"
            ),
            patch("quickscale_cli.commands._finalize._exec_step_apply_mutable_config"),
            patch.object(_steps, "_run_final_apply_steps"),
            patch(
                "quickscale_cli.commands._steps_docker._resolve_startup_identity",
                return_value=preflight,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_ownership.established_target_conflict",
                return_value=established,
            ) as established_proof,
            patch(
                "quickscale_cli.commands._steps_docker._docker_ownership.reset_admission",
                return_value=(False, None),
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
                return_value=None,
            ) as first_start,
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.build_evidence",
                return_value=evidence,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._development_up._handle_superuser_after_up"
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                return_value=EvidenceCheck(
                    True,
                    identity=Mock(config_digest="a" * 64, project_name="demo"),
                    environment={},
                ),
            ),
        ):
            yield established_proof, first_start

    def test_established_apply_reuses_its_owned_target(self, tmp_path: Path) -> None:
        config = _config(docker_start=True)
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, pending=False, existing_state=state)
        _enforce(ctx)
        evidence = _evidence(database=_database_evidence())

        with (
            self._environment(tmp_path, evidence=evidence, established=None) as (
                proof,
                first_start,
            ),
            patch(
                "quickscale_cli.commands._runtime._start_docker", return_value=True
            ) as start,
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker",
                return_value=True,
            ) as migrate,
        ):
            _steps._execute_apply_steps_locked(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )

        proof.assert_called_once()
        first_start.assert_not_called()
        start.assert_called_once()
        assert start.call_args.kwargs["first_start"] is False
        assert start.call_args.kwargs["docker_evidence"] is None
        migrate.assert_called_once()
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.docker_evidence == evidence
        assert ledger.first_provision is False
        assert ledger.docker_startup_attempted is False

    def test_established_apply_refuses_a_foreign_target(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config = _config(docker_start=True)
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, pending=False, existing_state=state)
        _enforce(ctx)
        reason = "volume 'demo_postgres_data' was not created by this Compose project"

        with (
            self._environment(tmp_path, evidence=None, established=reason) as (
                proof,
                first_start,
            ),
            patch("quickscale_cli.commands._runtime._start_docker") as start,
            patch.object(_steps, "_run_migration_step") as migrate,
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )

        proof.assert_called_once()
        first_start.assert_not_called()
        start.assert_not_called()
        migrate.assert_not_called()
        output = capsys.readouterr().out
        assert "established Docker target" in output
        assert "not created by this Compose project" in output
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.docker_evidence is None
        assert ledger.docker_startup_attempted is False

    def test_retry_refuses_a_changed_database_before_startup(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config = _config(docker_start=True)
        evidence = _evidence(database=_database_evidence())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[11].step_id,
            first_provision=True,
            docker_evidence=evidence,
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, existing_state=state)

        with (
            self._environment(tmp_path, evidence=evidence, established=None),
            patch(
                "quickscale_cli.commands._steps_docker._docker_ownership.recorded_database_conflict",
                return_value="the database target changed since this apply started",
            ) as database_check,
            patch("quickscale_cli.commands._runtime._start_docker") as start,
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker"
            ) as migrate,
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )

        database_check.assert_called_once()
        start.assert_not_called()
        migrate.assert_not_called()
        assert "database target changed" in capsys.readouterr().out

    def test_retry_refuses_before_replacing_changed_database_evidence(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config = _config(docker_start=True)
        recorded = _evidence(database=_database_evidence())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[11].step_id,
            first_provision=True,
            docker_evidence=recorded,
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, existing_state=state)
        captured = _evidence(
            database={
                **_database_evidence(),
                "system_identifier": "9999999999999999999",
            }
        )

        with (
            self._environment(tmp_path, evidence=captured, established=None),
            patch(
                "quickscale_cli.commands._steps_docker._docker_ownership.recorded_database_conflict",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._runtime._start_docker", return_value=True
            ) as start,
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker"
            ) as migrate,
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )

        start.assert_called_once()
        migrate.assert_not_called()
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.docker_evidence == recorded
        assert ledger.docker_startup_attempted is True
        assert ledger.resume_checkpoint is not None
        assert ledger.resume_checkpoint.resume_step_id == APPLY_STEPS[11].step_id
        assert (
            "cannot replace this apply's recorded evidence" in capsys.readouterr().out
        )


class TestCompletedMigrationResume:
    """A checkpoint past migration re-proves the live target before trust."""

    def _state(self) -> QuickScaleState:
        return QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={},
        )

    def _seed(self, tmp_path: Path, config: QuickScaleConfig):
        evidence = _evidence(database=_database_evidence())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[13].step_id,
            docker_evidence=evidence,
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        return evidence, _ctx(tmp_path, config, existing_state=state)

    @contextmanager
    def _patches(self, finalize):
        with (
            patch.object(_steps, "_embed_modules_for_apply"),
            patch.object(
                _steps,
                "_resume_post_embed_state",
                return_value=(self._state(), "abc123"),
            ),
            patch.object(_steps, "_run_managed_artifact_steps"),
            patch.object(_steps, "_run_env_example_sync_steps"),
            patch.object(_steps, "_run_module_dependency_steps"),
            patch.object(_steps, "_run_dependency_setup_step"),
            patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
            patch(
                "quickscale_cli.commands._finalize._confirm_destructive_remote_phase"
            ),
            patch("quickscale_cli.commands._finalize._exec_step_apply_mutable_config"),
            patch.object(_steps, "_run_final_apply_steps", finalize),
        ):
            yield

    def test_matching_target_is_verified_under_namespace_admission(
        self, tmp_path: Path
    ) -> None:
        import fcntl

        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        config = _config(docker_start=True)
        evidence, ctx = self._seed(tmp_path, config)
        identity = Mock(config_digest="a" * 64)
        seen: dict[str, object] = {}

        def _verify(
            candidate,
            path,
            *,
            base_environment=None,
            require_database,
            database_attempts=None,
        ):
            assert require_database is True
            assert database_attempts == 1
            (lock_file,) = (tmp_path / ".cache/quickscale/locks").glob("*.lock")
            with lock_file.open("rb") as contender:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)
            seen["evidence"] = candidate
            return EvidenceCheck(True, identity=identity, environment={})

        finalize = Mock()
        with (
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                side_effect=_verify,
            ) as verify,
            self._patches(finalize),
        ):
            _steps._execute_apply_steps_locked(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                has_pending_post_embed_recovery=True,
            )

        assert seen["evidence"] == evidence
        assert verify.call_count == 1
        finalize.assert_called_once()
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.resume_checkpoint is not None
        assert ledger.resume_checkpoint.resume_step_id == APPLY_STEPS[13].step_id

    def test_changed_target_blocks_finalization_and_preserves_the_ledger(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        config = _config(docker_start=True)
        _evidence_value, ctx = self._seed(tmp_path, config)
        ledger_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        before = ledger_path.read_bytes()
        finalize = Mock()

        with (
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                return_value=EvidenceCheck(
                    False, "the database target changed since this apply started"
                ),
            ),
            self._patches(finalize),
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )

        finalize.assert_not_called()
        assert ledger_path.read_bytes() == before
        output = capsys.readouterr().out
        assert "Finalization and deploy did not run" in output
        assert "database target changed" in output

    def test_verification_deadline_expiry_aborts_and_releases_admission(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import time

        from quickscale_cli.utils._compose_start_lock import first_start_lock

        config = _config(docker_start=True)
        _evidence_value, ctx = self._seed(tmp_path, config)
        ledger_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        before = ledger_path.read_bytes()
        finalize = Mock()

        def _slow_daemon():
            time.sleep(1)
            raise AssertionError("the verification deadline did not interrupt")

        with (
            patch(
                "quickscale_cli.utils._compose_start_lock.VERIFICATION_BUDGET_SECONDS",
                0.05,
            ),
            patch(
                "quickscale_cli.utils._docker_evidence.resolve_compose_identity",
                return_value=Mock(
                    project_name="demo", config_digest="a" * 64, volumes={}
                ),
            ),
            patch(
                "quickscale_cli.utils._docker_evidence.daemon_identity",
                side_effect=_slow_daemon,
            ),
            self._patches(finalize),
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )

        finalize.assert_not_called()
        assert ledger_path.read_bytes() == before
        assert "verification budget expired" in capsys.readouterr().out
        with first_start_lock("demo", blocking=False):
            pass

    def test_verification_deadline_preserves_outer_alarm(self) -> None:
        import signal
        import time

        from quickscale_cli.utils._compose_start_lock import verification_deadline

        def _outer_handler(_signum: int, _frame: object) -> None:
            pass

        entry_remaining, entry_interval = signal.getitimer(signal.ITIMER_REAL)
        previous = signal.signal(signal.SIGALRM, _outer_handler)
        signal.setitimer(signal.ITIMER_REAL, 30)
        started = time.monotonic()
        try:
            with verification_deadline(10):
                pass
            remaining, _interval = signal.getitimer(signal.ITIMER_REAL)
            assert 0 < remaining <= 30
            assert signal.getsignal(signal.SIGALRM) is _outer_handler
            with verification_deadline(20):
                with verification_deadline(10):
                    pass
                nested_remaining, _nested_interval = signal.getitimer(
                    signal.ITIMER_REAL
                )
            assert 0 < nested_remaining <= 20
            assert signal.getsignal(signal.SIGALRM) is _outer_handler
        finally:
            signal.signal(signal.SIGALRM, previous)
            if entry_remaining > 0:
                restored = entry_remaining - (time.monotonic() - started)
                signal.setitimer(
                    signal.ITIMER_REAL, max(restored, 0.001), entry_interval
                )
            else:
                signal.setitimer(signal.ITIMER_REAL, 0)

    def test_verification_deadline_enforces_earlier_outer_alarm(self) -> None:
        import signal
        import time

        from quickscale_cli.utils._compose_start_lock import verification_deadline

        fired_at: list[float] = []
        started = time.monotonic()

        def _outer_handler(_signum: int, _frame: object) -> None:
            fired_at.append(time.monotonic() - started)

        entry_remaining, entry_interval = signal.getitimer(signal.ITIMER_REAL)
        previous = signal.signal(signal.SIGALRM, _outer_handler)
        signal.setitimer(signal.ITIMER_REAL, 0.04)
        try:
            with verification_deadline(10):
                time.sleep(0.15)
                assert fired_at and fired_at[0] < 0.15
            assert signal.getitimer(signal.ITIMER_REAL)[0] == 0
        finally:
            signal.signal(signal.SIGALRM, previous)
            if entry_remaining > 0:
                restored = entry_remaining - (time.monotonic() - started)
                signal.setitimer(
                    signal.ITIMER_REAL, max(restored, 0.001), entry_interval
                )
            else:
                signal.setitimer(signal.ITIMER_REAL, 0)

    def test_verification_deadline_resumes_inner_budget_after_returning_outer(
        self,
    ) -> None:
        import signal
        import time

        from quickscale_cli.utils._compose_start_lock import (
            VerificationTimeout,
            verification_deadline,
        )

        fired_at: list[float] = []
        started = time.monotonic()

        def _outer_handler(_signum: int, _frame: object) -> None:
            fired_at.append(time.monotonic() - started)

        entry_remaining, entry_interval = signal.getitimer(signal.ITIMER_REAL)
        previous = signal.signal(signal.SIGALRM, _outer_handler)
        signal.setitimer(signal.ITIMER_REAL, 0.03)
        try:
            with pytest.raises(VerificationTimeout):
                with verification_deadline(0.07):
                    time.sleep(0.5)
            assert fired_at and fired_at[0] < 0.07
        finally:
            signal.signal(signal.SIGALRM, previous)
            if entry_remaining > 0:
                restored = entry_remaining - (time.monotonic() - started)
                signal.setitimer(
                    signal.ITIMER_REAL, max(restored, 0.001), entry_interval
                )
            else:
                signal.setitimer(signal.ITIMER_REAL, 0)

    def test_unavailable_witness_aborts_and_releases_admission(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.utils._compose_start_lock import first_start_lock
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        config = _config(docker_start=True)
        _evidence_value, ctx = self._seed(tmp_path, config)
        ledger_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        before = ledger_path.read_bytes()
        finalize = Mock()

        with (
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                return_value=EvidenceCheck(
                    False, "the database target cannot be queried"
                ),
            ) as verify,
            self._patches(finalize),
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )

        assert verify.call_args.kwargs["database_attempts"] == 1
        finalize.assert_not_called()
        assert ledger_path.read_bytes() == before
        with first_start_lock("demo", blocking=False):
            pass

    def test_completed_migration_without_database_evidence_blocks_finalization(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        config = _config(docker_start=True)
        evidence = _evidence()
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[13].step_id,
            docker_evidence=evidence,
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, existing_state=state)
        finalize = Mock()
        seen: dict[str, object] = {}

        def _verify(
            candidate,
            path,
            *,
            base_environment=None,
            require_database,
            database_attempts=None,
        ):
            seen["require_database"] = require_database
            seen["has_database"] = "database" in candidate
            seen["database_attempts"] = database_attempts
            return EvidenceCheck(False, "no database evidence is recorded")

        with (
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                side_effect=_verify,
            ),
            self._patches(finalize),
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )

        assert seen == {
            "require_database": True,
            "has_database": False,
            "database_attempts": 1,
        }
        finalize.assert_not_called()


class TestPendingSettlementAdmission:
    """A retry preserves inputs and evidence until an earlier effect settles."""

    def _seed(self, tmp_path: Path) -> QuickScaleConfig:
        config = _config(docker_start=True)
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[13].step_id,
            docker_evidence=_evidence(database=_database_evidence()),
        )
        (tmp_path / "docker-compose.yml").write_text("services: {}\n")
        return config

    def _leave_settlement_marker(self) -> None:
        from quickscale_cli.utils._compose_start_lock import (
            first_start_lock,
            record_docker_effect,
        )

        with first_start_lock("demo"), pytest.raises(InterruptedError):
            with record_docker_effect("demo"):
                raise InterruptedError

    def _snapshot(self, tmp_path: Path) -> tuple[bytes, bytes]:
        return (
            (tmp_path / ".quickscale" / "apply-recovery.yml").read_bytes(),
            (tmp_path / "docker-compose.yml").read_bytes(),
        )

    def test_plain_retry_refuses_before_gate_writes_while_unsettled(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import quickscale_cli.commands._steps_lock as _steps_lock

        config = self._seed(tmp_path)
        self._leave_settlement_marker()
        ledger_before, compose_before = self._snapshot(tmp_path)
        ctx = _ctx(tmp_path, config, existing_state=None)
        runner = Mock()

        with pytest.raises(click.Abort):
            _steps_lock._run_locked_apply_sequence(
                ctx,
                False,
                False,
                False,
                False,
                split_ref_overrides=None,
                split_refs_from_branches=False,
                non_interactive=True,
                locked_runner=runner,
            )

        runner.assert_not_called()
        assert self._snapshot(tmp_path) == (ledger_before, compose_before)
        output = capsys.readouterr().out
        assert "may still be changing Docker" in output
        assert "were not changed" in output

    def test_discard_refuses_before_replacing_the_recovery_evidence(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import quickscale_cli.commands._steps_lock as _steps_lock

        config = self._seed(tmp_path)
        self._leave_settlement_marker()
        ledger_before, compose_before = self._snapshot(tmp_path)
        ctx = _ctx(tmp_path, config, discard=True, existing_state=None)
        runner = Mock()

        with pytest.raises(click.Abort):
            _steps_lock._run_locked_apply_sequence(
                ctx,
                False,
                False,
                False,
                False,
                split_ref_overrides=None,
                split_refs_from_branches=False,
                non_interactive=True,
                locked_runner=runner,
            )

        runner.assert_not_called()
        assert self._snapshot(tmp_path) == (ledger_before, compose_before)
        assert "were not changed" in capsys.readouterr().out

    def test_unsettled_effect_refuses_before_regeneration(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config = self._seed(tmp_path)
        self._leave_settlement_marker()
        ledger_before, compose_before = self._snapshot(tmp_path)
        ctx = SimpleNamespace(
            output_path=tmp_path,
            qs_config=config,
            has_pending_post_embed_recovery=True,
            discard_recovery=True,
            existing_state=None,
        )

        with patch.object(_steps._generation, "_prepare_apply_project") as prepare:
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps(ctx, True, False, False)

        prepare.assert_not_called()
        assert self._snapshot(tmp_path) == (ledger_before, compose_before)
        assert "may still be changing Docker" in capsys.readouterr().out

    def test_locked_admission_refuses_after_the_prelock_probe_passes(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        config = self._seed(tmp_path)
        self._leave_settlement_marker()
        ledger_before, compose_before = self._snapshot(tmp_path)
        ctx = SimpleNamespace(
            output_path=tmp_path,
            qs_config=config,
            has_pending_post_embed_recovery=True,
            discard_recovery=True,
            existing_state=None,
        )

        # Simulate a concurrent startup writing its binding and marker after
        # the pre-lock probe: the locked admission must still refuse before
        # regeneration touches the checkout or the recovery record.
        with (
            patch(
                "quickscale_cli.commands._steps_recovery._refuse_unsettled_recovery"
            ) as early_probe,
            patch.object(_steps._generation, "_prepare_apply_project") as prepare,
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps(ctx, True, False, False)

        early_probe.assert_called_once()
        prepare.assert_not_called()
        assert self._snapshot(tmp_path) == (ledger_before, compose_before)
        assert "may still be changing Docker" in capsys.readouterr().out

    def test_locked_admission_rereads_a_binding_published_at_the_boundary(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import quickscale_cli.commands._steps_recovery as _steps_recovery
        from quickscale_cli.utils._compose_start_lock import (
            first_start_lock,
            record_docker_effect,
        )

        config = _config(docker_start=True)
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[11].step_id,
            first_provision=True,
        )
        (tmp_path / "docker-compose.yml").write_text("services: {}\n")
        (tmp_path / "manage.py").write_text("# project\n")
        (tmp_path / "db").mkdir()
        (tmp_path / "db" / "init.sql").write_text("-- init\n")
        mounted = {
            name: (tmp_path / name).read_bytes()
            for name in ("docker-compose.yml", "manage.py", "db/init.sql")
        }
        ctx = SimpleNamespace(
            output_path=tmp_path,
            qs_config=config,
            has_pending_post_embed_recovery=True,
            discard_recovery=True,
            existing_state=None,
        )
        published: dict[str, bytes] = {}
        real_acquire = _steps._apply_lock._acquire_apply_lock
        real_refuse = _steps_recovery._refuse_unsettled_recovery

        def _stale_probe(probe_ctx):
            ledger = _steps._apply.ApplyExecutor(probe_ctx.output_path).load_ledger()
            assert ledger is not None
            assert ledger.docker_startup_attempted is False
            assert ledger.docker_namespace is None
            return real_refuse(probe_ctx)

        def _publish_then_acquire(*args, **kwargs):
            lock = real_acquire(*args, **kwargs)
            _steps._apply.ApplyExecutor(tmp_path).mark_docker_startup_attempted("demo")
            with first_start_lock("demo"), pytest.raises(InterruptedError):
                with record_docker_effect("demo"):
                    raise InterruptedError
            published["ledger"] = (
                tmp_path / ".quickscale" / "apply-recovery.yml"
            ).read_bytes()
            return lock

        with (
            patch(
                "quickscale_cli.commands._steps_recovery._refuse_unsettled_recovery",
                side_effect=_stale_probe,
            ) as early_probe,
            patch(
                "quickscale_cli.commands._apply_lock._acquire_apply_lock",
                side_effect=_publish_then_acquire,
            ),
            patch.object(_steps._generation, "_prepare_apply_project") as prepare,
        ):
            with pytest.raises(click.Abort):
                _steps._execute_apply_steps(ctx, True, False, False)

        early_probe.assert_called_once()
        prepare.assert_not_called()
        assert published["ledger"]
        assert (
            tmp_path / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == published["ledger"]
        for name, content in mounted.items():
            assert (tmp_path / name).read_bytes() == content
        assert "may still be changing Docker" in capsys.readouterr().out

    def test_unbound_attempt_refuses_retry_and_discard(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        from quickscale_cli.utils._compose_start_lock import (
            first_start_lock,
            record_docker_effect,
        )

        monkeypatch.setenv("COMPOSE_PROJECT_NAME", "replacement")
        config = _config(docker_start=True)
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[11].step_id,
            docker_startup_attempted=True,
        )
        (tmp_path / "docker-compose.yml").write_text("services: {}\n")
        (tmp_path / "manage.py").write_text("# project\n")
        (tmp_path / "db").mkdir()
        (tmp_path / "db" / "init.sql").write_text("-- init\n")
        mounted = {
            name: (tmp_path / name).read_bytes()
            for name in ("docker-compose.yml", "manage.py", "db/init.sql")
        }
        ledger_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        ledger_before = ledger_path.read_bytes()
        with first_start_lock("original"), pytest.raises(InterruptedError):
            with record_docker_effect("original"):
                raise InterruptedError

        for discard in (False, True):
            ctx = SimpleNamespace(
                output_path=tmp_path,
                qs_config=config,
                has_pending_post_embed_recovery=True,
                discard_recovery=discard,
                existing_state=None,
            )
            with (
                patch.object(_steps._generation, "_prepare_apply_project") as prepare,
                pytest.raises(click.Abort),
            ):
                _steps._execute_apply_steps(ctx, True, False, False)
            prepare.assert_not_called()
            assert ledger_path.read_bytes() == ledger_before
            for name, content in mounted.items():
                assert (tmp_path / name).read_bytes() == content
        assert "does not record which Compose namespace" in capsys.readouterr().out

    def test_legacy_evidence_discard_reaches_fresh_plan_without_compose(
        self, tmp_path: Path
    ) -> None:
        import quickscale_cli.commands._steps_docker as _steps_docker
        import quickscale_cli.commands._steps_lock as _steps_lock

        config = _config(docker_start=True)
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[12].step_id,
            docker_evidence={"fingerprint": "digest", "environment": {}},
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={},
        )
        StateManager(tmp_path).save(state)
        (tmp_path / "docker-compose.yml").write_text("project: [broken\n")
        ctx = _ctx(
            tmp_path,
            config,
            discard=True,
            existing_state=state,
            confirm_contract_adoption=True,
        )
        runner = Mock()

        def _unresolvable(_ctx):
            raise _steps_docker._StartupRefusal(
                "Cannot resolve the Compose target. Fix Docker configuration first."
            )

        with patch(
            "quickscale_cli.commands._steps_recovery._resolve_startup_identity",
            side_effect=_unresolvable,
        ) as resolve:
            _steps_lock._run_locked_apply_sequence(
                ctx,
                False,
                False,
                False,
                False,
                split_ref_overrides=None,
                split_refs_from_branches=False,
                non_interactive=True,
                locked_runner=runner,
            )

        runner.assert_called_once()
        resolve.assert_not_called()
        rebound = LedgerManager(tmp_path).load()
        assert rebound is not None
        assert rebound.resume_checkpoint is None
        assert rebound.docker_evidence is None

    def test_settled_effect_is_admitted_without_rewriting_evidence(
        self, tmp_path: Path
    ) -> None:
        import quickscale_cli.commands._steps_recovery as _steps_recovery

        config = self._seed(tmp_path)
        ledger_before, _compose_before = self._snapshot(tmp_path)
        ledger = _steps._apply.ApplyExecutor(tmp_path).load_ledger()
        assert ledger is not None

        with ExitStack() as lock:
            admitted = _steps_recovery._admit_pending_recovery_namespace(
                _ctx(tmp_path, config), ledger, lock
            )
            assert admitted == "demo"

        assert self._snapshot(tmp_path)[0] == ledger_before


class TestRealRunnerRestarts:
    """The real locked runner reloads its durable evidence across a restart."""

    def _state(self) -> QuickScaleState:
        return QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={},
        )

    @contextmanager
    def _runner_environment(self, tmp_path: Path, *, evidence):
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        preflight = StaleVolumePreflight(
            True, Mock(volumes={}, project_name="demo"), "digest", {}
        )
        with (
            patch.object(_steps, "_embed_modules_for_apply"),
            patch.object(
                _steps,
                "_resume_post_embed_state",
                return_value=(self._state(), "abc123"),
            ),
            patch.object(_steps, "_run_managed_artifact_steps"),
            patch.object(_steps, "_run_env_example_sync_steps"),
            patch.object(_steps, "_run_module_dependency_steps"),
            patch.object(_steps, "_run_dependency_setup_step"),
            patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
            patch(
                "quickscale_cli.commands._finalize._confirm_destructive_remote_phase"
            ),
            patch("quickscale_cli.commands._finalize._exec_step_apply_mutable_config"),
            patch.object(_steps, "_run_final_apply_steps"),
            patch(
                "quickscale_cli.commands._steps_docker._resolve_startup_identity",
                return_value=preflight,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.build_evidence",
                return_value=evidence,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._development_up._handle_superuser_after_up"
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                return_value=EvidenceCheck(
                    True, identity=Mock(config_digest="a" * 64), environment={}
                ),
            ),
        ):
            yield

    @pytest.mark.parametrize(
        ("discard", "first_provision"),
        [(False, True), (True, True), (True, None), (True, False)],
        ids=["retry", "discard", "discard-markerless", "discard-established"],
    )
    def test_pending_apply_keeps_existing_volumes_by_default(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        discard: bool,
        first_provision: bool | None,
    ) -> None:
        config = _config(docker_start=True)
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[10].step_id,
            first_provision=first_provision,
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, existing_state=state, discard=discard)
        if discard:
            _enforce(ctx)
        with (
            self._runner_environment(tmp_path, evidence=None),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
                return_value="an existing volume was found",
            ) as conflict,
            patch(
                "quickscale_cli.utils.docker_utils.compose_down",
            ) as down,
            patch("quickscale_cli.utils.docker_utils.remove_volumes") as remove,
            patch("quickscale_cli.commands._runtime._start_docker") as start,
            patch.object(_steps, "_run_migration_step") as migrate,
            pytest.raises(click.Abort),
        ):
            _steps._execute_apply_steps_locked(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                has_pending_post_embed_recovery=True,
                non_interactive=not discard,
            )

        conflict.assert_called_once()
        down.assert_not_called()
        remove.assert_not_called()
        assert "volumes were left untouched" in capsys.readouterr().out
        start.assert_not_called()
        migrate.assert_not_called()

    @pytest.mark.parametrize(
        ("docker_start", "no_docker"), [(True, False), (False, False), (True, True)]
    )
    def test_partial_embed_failure_keeps_first_provision_pending(
        self, tmp_path: Path, docker_start: bool, no_docker: bool
    ) -> None:
        modules = {**_analytics(), "blog": ModuleConfig(name="blog", options={})}
        config = _config(docker_start=docker_start, modules=modules)
        ctx = _ctx(tmp_path, config, pending=False)
        ctx.delta = compute_delta(config, None)
        _enforce(ctx, no_docker=no_docker)
        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=False, embedded_modules=["analytics"], failed_module="blog"
                ),
            ),
            pytest.raises(click.Abort),
        ):
            _steps._execute_apply_steps_locked(
                ctx, force=False, no_docker=no_docker, no_modules=False
            )
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.first_provision is True
        assert ledger.resume_checkpoint is None
        saved = StateManager(tmp_path).load()
        assert saved is not None and set(saved.modules) == {"analytics"}

        retry = _ctx(tmp_path, config, existing_state=saved)
        retry.delta = compute_delta(config, saved)
        _enforce(retry, no_docker=no_docker)
        assert LedgerManager(tmp_path).load() == ledger
        embed_for_apply = _steps._embed_modules_for_apply
        snapshot = _steps._state._build_project_state_snapshot(
            tmp_path, config, saved, ["blog"], retry.delta
        )
        with (
            self._runner_environment(tmp_path, evidence=None),
            patch.object(_steps, "_embed_modules_for_apply", embed_for_apply),
            patch.object(
                _steps, "_resume_post_embed_state", return_value=(snapshot, "tree")
            ),
            patch.object(_steps._git_ops, "_commit_pending_config_changes"),
            patch.object(
                _steps._embedding,
                "_embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True, embedded_modules=["blog"]
                ),
            ) as embed,
            patch("quickscale_cli.commands._runtime._start_docker") as start,
            patch(
                "quickscale_cli.commands._runtime._run_local_migrations",
                return_value=True,
            ) as local_migrate,
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
                return_value="an existing volume was found",
            ) as conflict,
        ):
            auto_start = docker_start and not no_docker
            with pytest.raises(click.Abort) if auto_start else nullcontext():
                _steps._execute_apply_steps_locked(
                    retry,
                    force=False,
                    no_docker=no_docker,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )
        embed.assert_called_once_with(
            tmp_path,
            ["blog"],
            False,
            saved,
            module_options={
                "analytics": {"enabled": True, "provider": "posthog"},
                "blog": {},
            },
            operation_token=ANY,
        )
        assert conflict.call_count == int(auto_start)
        start.assert_not_called()
        local_migrate.assert_not_called()
        saved = StateManager(tmp_path).load()
        assert saved is not None and set(saved.modules) == {"analytics", "blog"}

    @pytest.mark.parametrize(
        "first_provision", [True, False], ids=["fresh", "established"]
    )
    def test_startup_excludes_another_checkout_through_migration(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first_provision: bool
    ) -> None:
        import fcntl

        first, second = tmp_path / "first", tmp_path / "second"
        first.mkdir()
        second.mkdir()
        monkeypatch.setenv("HOME", str(tmp_path))
        config = _config(docker_start=True)
        evidence = _evidence(database=_database_evidence())
        state = self._state()
        for checkout in (first, second):
            _seed_ledger(
                checkout,
                config=config,
                resume_step=APPLY_STEPS[11].step_id,
                first_provision=first_provision,
            )
            StateManager(checkout).save(state)

        occupied = False

        def expect_lock_held():
            (lock_file,) = (tmp_path / ".cache/quickscale/locks").glob("*.lock")
            with lock_file.open("rb") as contender:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def census(identity):
            assert identity.project_name == "demo"
            expect_lock_held()
            return "an existing volume was found" if occupied else None

        def start_stack(path, *args, **kwargs):
            nonlocal occupied
            assert path == first and kwargs["first_start"]
            expect_lock_held()
            occupied = True
            return True

        def migrate_database(path, **kwargs):
            assert path == first and occupied
            expect_lock_held()
            return True

        with (
            self._runner_environment(first, evidence=evidence),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
                side_effect=census,
            ),
            patch(
                "quickscale_cli.commands._runtime._start_docker",
                side_effect=start_stack,
            ) as start,
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker",
                side_effect=migrate_database,
            ) as migrate,
            patch("quickscale_cli.utils.docker_utils.compose_down") as down,
            patch("quickscale_cli.utils.docker_utils.remove_volumes") as remove,
        ):
            for checkout in (first, second):
                with (
                    pytest.raises(click.Abort) if checkout == second else nullcontext()
                ):
                    _steps._execute_apply_steps_locked(
                        _ctx(checkout, config, existing_state=state),
                        force=False,
                        no_docker=False,
                        no_modules=False,
                        has_pending_post_embed_recovery=True,
                        non_interactive=True,
                    )
        start.assert_called_once()
        migrate.assert_called_once()
        down.assert_not_called()
        remove.assert_not_called()

    def test_restart_before_migration_uses_the_persisted_evidence(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        config = _config(docker_start=True)
        evidence = _evidence(database=_database_evidence())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[11].step_id,
            first_provision=True,
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, pending=True, existing_state=state)
        with self._runner_environment(tmp_path, evidence=evidence):
            with (
                patch(
                    "quickscale_cli.commands._runtime._start_docker", return_value=True
                ),
                patch.object(
                    _steps, "_run_migration_step", side_effect=KeyboardInterrupt
                ),
            ):
                with pytest.raises(KeyboardInterrupt):
                    _steps._execute_apply_steps_locked(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                        has_pending_post_embed_recovery=True,
                    )

        persisted = LedgerManager(tmp_path).load()
        assert persisted is not None
        assert persisted.resume_checkpoint is not None
        assert persisted.resume_checkpoint.resume_step_id == APPLY_STEPS[12].step_id
        assert persisted.docker_evidence == evidence
        assert persisted.first_provision is False

        second = _ctx(tmp_path, config, pending=True, existing_state=state)
        seen: dict[str, object] = {}

        def _verify(
            candidate,
            path,
            *,
            base_environment=None,
            require_database,
            database_attempts=None,
        ):
            seen["evidence"] = candidate
            seen["require_database"] = require_database
            return EvidenceCheck(
                True,
                identity=Mock(config_digest="a" * 64),
                environment={},
            )

        with self._runner_environment(tmp_path, evidence=evidence):
            with (
                patch(
                    "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                    side_effect=_verify,
                ),
                patch("quickscale_cli.commands._runtime._start_docker") as start,
                patch(
                    "quickscale_cli.commands._runtime._run_migrations_in_docker",
                    return_value=True,
                ) as migrate,
            ):
                _steps._execute_apply_steps_locked(
                    second,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )

        assert seen["evidence"] == evidence
        assert seen["require_database"] is True
        start.assert_not_called()
        migrate.assert_called_once()

    def test_restart_after_migration_before_checkpoint_replays(
        self, tmp_path: Path
    ) -> None:
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        config = _config(docker_start=True)
        evidence = _evidence(database=_database_evidence())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[11].step_id,
            first_provision=True,
        )
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = _ctx(tmp_path, config, pending=True, existing_state=state)
        original_checkpoint = _steps._apply.ApplyExecutor.checkpoint_step

        def _checkpoint(executor, step, **kwargs):
            if step == APPLY_STEPS[12]:
                raise KeyboardInterrupt
            return original_checkpoint(executor, step, **kwargs)

        with self._runner_environment(tmp_path, evidence=evidence):
            with (
                patch(
                    "quickscale_cli.commands._runtime._start_docker", return_value=True
                ),
                patch(
                    "quickscale_cli.commands._runtime._run_migrations_in_docker",
                    return_value=True,
                ) as first_migrate,
                patch.object(
                    _steps._apply.ApplyExecutor,
                    "checkpoint_step",
                    _checkpoint,
                ),
            ):
                with pytest.raises(KeyboardInterrupt):
                    _steps._execute_apply_steps_locked(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                        has_pending_post_embed_recovery=True,
                    )

        first_migrate.assert_called_once()
        persisted = LedgerManager(tmp_path).load()
        assert persisted is not None
        assert persisted.resume_checkpoint is not None
        assert persisted.resume_checkpoint.resume_step_id == APPLY_STEPS[12].step_id
        assert persisted.docker_evidence == evidence

        second = _ctx(tmp_path, config, pending=True, existing_state=state)
        with self._runner_environment(tmp_path, evidence=evidence):
            with (
                patch(
                    "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                    return_value=EvidenceCheck(
                        True, identity=Mock(config_digest="a" * 64), environment={}
                    ),
                ),
                patch(
                    "quickscale_cli.commands._runtime._run_migrations_in_docker",
                    return_value=True,
                ) as replay,
            ):
                _steps._execute_apply_steps_locked(
                    second,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )

        replay.assert_called_once()


class TestStartupAttemptMarker:
    """The pre-start marker distinguishes an untouched checkpoint from a crash."""

    def _state(self) -> QuickScaleState:
        return QuickScaleState(
            version="1",
            project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
            modules={},
        )

    def _ctx(self, tmp_path: Path, config) -> ApplyContext:
        state = self._state()
        StateManager(tmp_path).save(state)
        return _ctx(tmp_path, config, pending=True, existing_state=state)

    @contextmanager
    def _environment(self, tmp_path: Path, evidence):
        from quickscale_cli.commands._runtime import StaleVolumePreflight
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        preflight = StaleVolumePreflight(
            True, Mock(volumes={}, project_name="demo"), "digest", {}
        )
        with (
            patch.object(_steps, "_embed_modules_for_apply"),
            patch.object(
                _steps,
                "_resume_post_embed_state",
                return_value=(self._state(), "abc123"),
            ),
            patch.object(_steps, "_run_managed_artifact_steps"),
            patch.object(_steps, "_run_env_example_sync_steps"),
            patch.object(_steps, "_run_module_dependency_steps"),
            patch.object(_steps, "_run_dependency_setup_step"),
            patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
            patch(
                "quickscale_cli.commands._finalize._confirm_destructive_remote_phase"
            ),
            patch("quickscale_cli.commands._finalize._exec_step_apply_mutable_config"),
            patch.object(_steps, "_run_final_apply_steps"),
            patch(
                "quickscale_cli.commands._steps_docker._resolve_startup_identity",
                return_value=preflight,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.first_start_volume_conflict",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.build_evidence",
                return_value=evidence,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                return_value=EvidenceCheck(
                    True, identity=Mock(config_digest="a" * 64), environment={}
                ),
            ),
            patch(
                "quickscale_cli.commands._steps_docker._development_up._handle_superuser_after_up"
            ),
        ):
            yield

    def test_interrupted_before_the_marker_restarts_safely(
        self, tmp_path: Path
    ) -> None:
        config = _config(docker_start=True)
        evidence = _evidence(database=_database_evidence())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[11].step_id,
            first_provision=True,
        )
        ctx = self._ctx(tmp_path, config)
        with self._environment(tmp_path, evidence):
            with (
                patch.object(
                    _steps._apply.ApplyExecutor,
                    "mark_docker_startup_attempted",
                    side_effect=KeyboardInterrupt,
                ),
                patch("quickscale_cli.commands._runtime._start_docker") as start,
            ):
                with pytest.raises(KeyboardInterrupt):
                    _steps._execute_apply_steps_locked(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                        has_pending_post_embed_recovery=True,
                    )
        start.assert_not_called()
        persisted = LedgerManager(tmp_path).load()
        assert persisted is not None
        assert persisted.docker_startup_attempted is False

        second = self._ctx(tmp_path, config)
        with self._environment(tmp_path, evidence):
            with (
                patch(
                    "quickscale_cli.commands._runtime._start_docker", return_value=True
                ) as start,
                patch(
                    "quickscale_cli.commands._runtime._run_migrations_in_docker",
                    return_value=True,
                ) as migrate,
            ):
                _steps._execute_apply_steps_locked(
                    second,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )
        start.assert_called_once()
        migrate.assert_called_once()

    @pytest.mark.parametrize(
        ("failure", "start_ok", "expected_exception"),
        [
            ("interrupt", False, KeyboardInterrupt),
            ("startup", False, click.Abort),
            ("capture", True, click.Abort),
        ],
        ids=["interrupted", "startup-failed", "evidence-capture-failed"],
    )
    def test_failure_after_the_marker_refuses_plain_retry_before_attachment(
        self,
        tmp_path: Path,
        failure: str,
        start_ok: bool,
        expected_exception: type[BaseException],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        config = _config(docker_start=True)
        evidence = _evidence(database=_database_evidence())
        _seed_ledger(
            tmp_path,
            config=config,
            resume_step=APPLY_STEPS[11].step_id,
            first_provision=True,
        )
        ctx = self._ctx(tmp_path, config)
        with self._environment(tmp_path, None):
            with (
                patch(
                    "quickscale_cli.commands._runtime._start_docker",
                    return_value=start_ok,
                    side_effect=KeyboardInterrupt if failure == "interrupt" else None,
                ) as first_start,
                patch.object(_steps, "_run_migration_step") as first_migrate,
            ):
                with pytest.raises(expected_exception):
                    _steps._execute_apply_steps_locked(
                        ctx,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                        has_pending_post_embed_recovery=True,
                    )
        first_start.assert_called_once()
        first_migrate.assert_not_called()
        persisted = LedgerManager(tmp_path).load()
        assert persisted is not None
        assert persisted.docker_startup_attempted is True
        assert persisted.docker_evidence is None
        assert persisted.resume_checkpoint is not None
        assert persisted.resume_checkpoint.resume_step_id == APPLY_STEPS[11].step_id
        capsys.readouterr()

        second = self._ctx(tmp_path, config)
        with self._environment(tmp_path, evidence):
            with (
                patch("quickscale_cli.commands._runtime._start_docker") as start,
                patch.object(_steps, "_run_migration_step") as migrate,
            ):
                with pytest.raises(click.Abort):
                    _steps._execute_apply_steps_locked(
                        second,
                        force=False,
                        no_docker=False,
                        no_modules=False,
                        has_pending_post_embed_recovery=True,
                    )
        start.assert_not_called()
        migrate.assert_not_called()
        output = capsys.readouterr().out
        if start_ok and failure != "interrupt":
            assert "Docker startup was already attempted" in output
        else:
            assert "An earlier apply may still be changing Docker" in output
            assert ".pending" in output
        assert LedgerManager(tmp_path).load() == persisted
