"""Deploy admission, lock lifetime and admitted-snapshot tests."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import click
import pytest
from click.testing import CliRunner

import quickscale_cli.commands.contract_vintage as _contract_vintage
from quickscale_cli.commands import _operation_admission
from quickscale_cli.commands._module_update_journal import (
    _ModuleUpdateTarget,
    _write_update_journal,
)
from quickscale_cli.commands.deployment_commands import railway
from quickscale_cli.utils._railway_api import RailwayLink
from quickscale_core.advisory_lock import AdvisoryLock, AdvisoryLockContentionError
from quickscale_core.apply import LedgerManager, RecoveryLedger
from quickscale_core.schema.state_schema import StateError, StateManager


def _railway_link() -> RailwayLink:
    """Return the verified link the stubbed settings step hands the upload."""
    return RailwayLink(
        project_id="project-id",
        environment_id="environment-id",
        environment_name="production",
        environment_is_fork=False,
        service_id="service-id",
        service_name="myapp",
    )


@pytest.fixture(autouse=True)
def _stub_service_settings_step():
    """Keep the API settings step off the network for every command-path test."""
    with (
        patch(
            "quickscale_cli.commands._deploy_service_config._apply_service_settings_step",
            return_value=_railway_link(),
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._prove_railway_target",
            return_value=_railway_link(),
        ),
    ):
        yield


def _seed_update_journal(project: Path) -> None:
    """Write a valid update journal that names one module target."""
    _write_update_journal(
        project,
        pre_update_head="b" * 40,
        targets=(
            _ModuleUpdateTarget(
                name="auth",
                version="0.90.0",
                branch="splits/auth-module",
                commit_sha="c" * 40,
            ),
        ),
    )


def _seed_apply_recovery(project: Path) -> None:
    """Write a valid pending apply recovery ledger."""
    LedgerManager(project).save(RecoveryLedger(git_index_checkpoint="a" * 40))


def _invoke_in(
    project: Path, args: list[str] | None = None, input_text: str | None = None
):
    # Deploy validates the admitted IaC file before remote setup; give every
    # fixture project a valid one naming the targeted app service unless the
    # test seeded its own.
    iac_file = project / ".railway" / "railway.py"
    if not iac_file.exists():
        service_name = project.name
        if args and "--project-name" in args:
            service_name = args[args.index("--project-name") + 1]
        iac_file.parent.mkdir(parents=True, exist_ok=True)
        iac_file.write_text(
            "from railway_sdk import define_railway, project, service\n"
            f'service("{service_name}", start="./start.sh")\n',
            encoding="utf-8",
        )
    with patch.object(Path, "cwd", return_value=project):
        return CliRunner().invoke(railway, args or [], input=input_text)


def _acquire_then(seed):
    """Return an ``AdvisoryLock.acquire`` replacement that seeds a record."""
    original = AdvisoryLock.acquire

    def acquire(lock: AdvisoryLock):
        metadata = original(lock)
        seed(lock.project_path)
        return metadata

    return patch.object(AdvisoryLock, "acquire", acquire)


def test_deploy_admits_a_settled_project(tmp_path: Path) -> None:
    _operation_admission.enforce_project_admission(tmp_path, operation="deploy")


def test_deploy_refuses_a_pending_update_journal(tmp_path: Path) -> None:
    _seed_update_journal(tmp_path)

    with pytest.raises(click.ClickException, match="interrupted module update"):
        _operation_admission.enforce_project_admission(tmp_path, operation="deploy")


def test_deploy_refuses_a_pending_apply_recovery(tmp_path: Path) -> None:
    _seed_apply_recovery(tmp_path)

    with pytest.raises(click.ClickException, match="interrupted apply"):
        _operation_admission.enforce_project_admission(tmp_path, operation="deploy")


def _seed_removal_record(project: Path, module: str = "auth") -> None:
    """Create one owner-only removal record with a moved module tree."""
    from quickscale_cli.commands import _remove_recovery

    (project / ".dockerignore").write_text(".quickscale/remove-recovery/\n")
    module_dir = project / "modules" / module
    module_dir.mkdir(parents=True)
    (module_dir / "__init__.py").write_text("")
    _remove_recovery.begin(
        project,
        module=module,
        project_package="myapp",
        targets=[("module-dir", f"modules/{module}", "move")],
    )


def test_deploy_refuses_a_pending_removal(tmp_path: Path) -> None:
    """A recorded removal owns the project until it is finished or undone."""
    _seed_removal_record(tmp_path)

    with pytest.raises(click.ClickException, match="interrupted removal"):
        _operation_admission.enforce_project_admission(tmp_path, operation="deploy")


def test_deploy_refuses_a_removal_created_after_the_early_check(
    tmp_path: Path,
) -> None:
    """A removal record that appears while the command waits for the lock refuses."""
    project = tmp_path / "myapp"
    project.mkdir()

    with (
        _acquire_then(_seed_removal_record),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project)

    assert result.exit_code == 1
    assert "interrupted removal" in result.output
    cli_step.assert_not_called()
    assert not (project / ".quickscale" / "state.lock").exists()


def test_deploy_refuses_an_unreadable_update_journal(tmp_path: Path) -> None:
    (tmp_path / ".quickscale").mkdir()
    (tmp_path / ".quickscale" / "update-journal.yml").write_text(
        "- not\n- a mapping\n", encoding="utf-8"
    )

    with pytest.raises(click.ClickException, match="could not be read"):
        _operation_admission.enforce_project_admission(tmp_path, operation="deploy")


def test_deploy_refuses_an_unreadable_apply_recovery(tmp_path: Path) -> None:
    (tmp_path / ".quickscale").mkdir()
    (tmp_path / ".quickscale" / "apply-recovery.yml").write_text(
        "- not\n- a mapping\n", encoding="utf-8"
    )

    with pytest.raises(click.ClickException, match="could not be read"):
        _operation_admission.enforce_project_admission(tmp_path, operation="deploy")


def test_deploy_refuses_a_journal_created_after_the_early_check(tmp_path: Path) -> None:
    """A journal that appears while the command waits for the lock refuses."""
    project = tmp_path / "myapp"
    project.mkdir()

    with (
        _acquire_then(_seed_update_journal),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project)

    assert result.exit_code == 1
    assert "interrupted module update" in result.output
    cli_step.assert_not_called()
    assert not (project / ".quickscale" / "state.lock").exists()


def test_deploy_refuses_a_recovery_ledger_created_after_the_early_check(
    tmp_path: Path,
) -> None:
    """An apply ledger that appears while the command waits for the lock refuses."""
    project = tmp_path / "myapp"
    project.mkdir()

    with (
        _acquire_then(_seed_apply_recovery),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project)

    assert result.exit_code == 1
    assert "interrupted apply" in result.output
    cli_step.assert_not_called()
    assert not (project / ".quickscale" / "state.lock").exists()


def test_deploy_refuses_a_competing_operation(tmp_path: Path) -> None:
    """A held project lock refuses the deployment before any remote step."""
    project = tmp_path / "myapp"
    project.mkdir()
    held = AdvisoryLock(project, operation="apply")
    held.acquire()
    try:
        with patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step:
            result = _invoke_in(project)
    finally:
        held.release()

    assert result.exit_code == 1
    assert "is already held" in result.output
    cli_step.assert_not_called()


def test_deploy_approval_flags_do_not_bypass_admission(tmp_path: Path) -> None:
    """The vintage approval flags cannot authorize work past admission."""
    project = tmp_path / "myapp"
    project.mkdir()

    with (
        _acquire_then(_seed_apply_recovery),
        patch(
            "quickscale_cli.commands.contract_vintage.record_confirmed_adoption"
        ) as record,
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(
            project,
            ["--acknowledge-contract-vintage", "--confirm-contract-adoption"],
        )

    assert result.exit_code == 1
    assert "interrupted apply" in result.output
    record.assert_not_called()
    cli_step.assert_not_called()


def test_deploy_refuses_a_changed_snapshot_before_dispatch(tmp_path: Path) -> None:
    """A desired-config change during preflight refuses before the first Railway call."""
    project = tmp_path / "myapp"
    project.mkdir()
    desired = project / "quickscale.yml"
    desired.write_text("version: '1'\n", encoding="utf-8")

    def _change_desired(*_args: object, **_kwargs: object) -> None:
        desired.write_text("version: '1'\nchanged: true\n", encoding="utf-8")

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._check_poetry_lock_step",
            side_effect=_change_desired,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert "quickscale.yml" in result.output
    cli_step.assert_not_called()
    assert not (project / ".quickscale" / "state.lock").exists()


def test_deploy_holds_the_lock_through_the_remote_phase(tmp_path: Path) -> None:
    """The admission acquisition is still held at the first remote step."""
    project = tmp_path / "myapp"
    project.mkdir()
    lock_path = project / ".quickscale" / "state.lock"
    seen: dict[str, bool] = {}

    def _stop_at_remote_phase() -> None:
        seen["lock_held"] = lock_path.exists()
        raise SystemExit(1)

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step",
            side_effect=_stop_at_remote_phase,
        ),
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert seen["lock_held"] is True
    assert not lock_path.exists()


def test_deploy_releases_the_lock_when_acquisition_is_interrupted(
    tmp_path: Path,
) -> None:
    """A cancellation after the acquisition registers ownership must not strand it."""
    project = tmp_path / "myapp"
    project.mkdir()
    lock_path = project / ".quickscale" / "state.lock"
    original = AdvisoryLock.acquire

    def _acquire_then_interrupt(lock: AdvisoryLock):
        original(lock)
        raise SystemExit(1)

    with patch.object(AdvisoryLock, "acquire", _acquire_then_interrupt):
        result = _invoke_in(project)

    assert result.exit_code == 1
    assert not lock_path.exists()


def test_deploy_refuses_a_state_change_before_adoption(tmp_path: Path) -> None:
    """An intervening state edit refuses the adoption and every Railway step."""
    project = tmp_path / "myapp"
    project.mkdir()

    def _create_state_during_the_prompt() -> None:
        (project / ".quickscale").mkdir(exist_ok=True)
        (project / ".quickscale" / "state.yml").write_text(
            "version: '1'\n", encoding="utf-8"
        )

    with (
        patch(
            "quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step",
            side_effect=_create_state_during_the_prompt,
        ),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch(
            "quickscale_cli.commands.contract_vintage.record_confirmed_adoption"
        ) as record,
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project, ["--confirm-contract-adoption"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert ".quickscale/state.yml" in result.output
    record.assert_not_called()
    cli_step.assert_not_called()
    assert not (project / ".quickscale" / "state.lock").exists()


def test_deploy_refuses_a_changed_preflight_input_before_dispatch(
    tmp_path: Path,
) -> None:
    """A deployment file edited after its check refuses before the first Railway call."""
    project = tmp_path / "myapp"
    project.mkdir()
    railway_json = project / "railway.json"
    railway_json.write_text("{}", encoding="utf-8")

    def _change_railway_json(*_args: object, **_kwargs: object) -> None:
        railway_json.write_text('{"changed": true}', encoding="utf-8")

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._check_poetry_lock_step",
            side_effect=_change_railway_json,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert "railway.json" in result.output
    cli_step.assert_not_called()


def test_deploy_refuses_a_change_during_remote_setup(tmp_path: Path) -> None:
    """A desired-config edit during login refuses before variables and source submission."""
    project = tmp_path / "myapp"
    project.mkdir()
    desired = project / "quickscale.yml"
    desired.write_text("version: '1'\n", encoding="utf-8")

    def _change_desired(*_args: object, **_kwargs: object) -> None:
        desired.write_text("version: '1'\nchanged: true\n", encoding="utf-8")

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_auth_step",
            side_effect=_change_desired,
        ),
        patch("quickscale_cli.commands._deploy_steps._init_railway_project_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._app_service_exists_step",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._existing_service_variables",
            return_value={},
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._setup_postgres_step",
            return_value="Postgres",
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._link_database_step",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._generate_domain_step",
            return_value="example.test",
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._configure_env_vars_step"
        ) as env_step,
        patch(
            "quickscale_cli.commands._deploy_service_config._deploy_app_step"
        ) as deploy_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    env_step.assert_not_called()
    deploy_step.assert_not_called()
    assert not (project / ".quickscale" / "state.lock").exists()


def test_deploy_holds_the_lock_through_source_submission(tmp_path: Path) -> None:
    """A real competing acquisition is refused at submission and succeeds after return."""
    project = tmp_path / "myapp"
    project.mkdir()
    seen: dict[str, bool] = {}

    def _competing_acquire_during_submission(*_args: object, **_kwargs: object) -> None:
        competing = AdvisoryLock(project, operation="apply")
        with pytest.raises(AdvisoryLockContentionError):
            competing.acquire()
        seen["refused"] = True

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_auth_step"),
        patch("quickscale_cli.commands._deploy_steps._init_railway_project_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._app_service_exists_step",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._existing_service_variables",
            return_value={},
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._setup_postgres_step",
            return_value="Postgres",
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._link_database_step",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._generate_domain_step",
            return_value="example.test",
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._configure_env_vars_step"
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._deploy_app_step",
            side_effect=_competing_acquire_during_submission,
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._verify_deployment_step",
            return_value=True,
        ),
        patch("quickscale_cli.commands._deploy_service_config._display_summary"),
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 0, result.output
    assert seen["refused"] is True
    assert not (project / ".quickscale" / "state.lock").exists()
    after = AdvisoryLock(project, operation="deploy")
    after.acquire()
    after.release()


def test_deploy_refuses_unapproved_poetry_lock_drift(tmp_path: Path) -> None:
    """A lockfile edit the Poetry step did not repair refuses before dispatch."""
    project = tmp_path / "myapp"
    project.mkdir()
    poetry_lock = project / "poetry.lock"
    poetry_lock.write_text("old-lock", encoding="utf-8")

    def _drift_without_repair(*_args: object, **_kwargs: object) -> None:
        poetry_lock.write_text("new-lock", encoding="utf-8")

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._check_poetry_lock_step",
            side_effect=_drift_without_repair,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert "poetry.lock" in result.output
    cli_step.assert_not_called()


def test_deploy_accepts_an_approved_poetry_lock_repair(tmp_path: Path) -> None:
    """The operator-approved Poetry repair is part of the admitted snapshot."""
    project = tmp_path / "myapp"
    project.mkdir()
    poetry_lock = project / "poetry.lock"
    poetry_lock.write_text("old-lock", encoding="utf-8")

    def _approved_repair(*_args: object, **_kwargs: object) -> bytes:
        poetry_lock.write_text("new-lock", encoding="utf-8")
        return b"new-lock"

    def _stop_at_cli_setup() -> None:
        raise SystemExit(1)

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._check_poetry_lock_step",
            side_effect=_approved_repair,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step",
            side_effect=_stop_at_cli_setup,
        ),
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert "project snapshot changed" not in result.output
    assert result.exit_code == 1
    assert not (project / ".quickscale" / "state.lock").exists()


def test_deploy_refuses_drift_after_variable_configuration(tmp_path: Path) -> None:
    """A desired-config edit after the variable write refuses before submission."""
    project = tmp_path / "myapp"
    project.mkdir()
    desired = project / "quickscale.yml"
    desired.write_text("version: '1'\n", encoding="utf-8")

    def _change_desired(*_args: object, **_kwargs: object) -> None:
        desired.write_text("version: '1'\nchanged: true\n", encoding="utf-8")

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_auth_step"),
        patch("quickscale_cli.commands._deploy_steps._init_railway_project_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._app_service_exists_step",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._existing_service_variables",
            return_value={},
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._setup_postgres_step",
            return_value="Postgres",
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._link_database_step",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._generate_domain_step",
            return_value="example.test",
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._configure_env_vars_step",
            side_effect=_change_desired,
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._deploy_app_step"
        ) as deploy_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    deploy_step.assert_not_called()


def test_deploy_refuses_a_lost_lock_before_mutating_setup(tmp_path: Path) -> None:
    """A lock lost during authentication refuses before project initialization."""
    project = tmp_path / "myapp"
    project.mkdir()

    def _lose_lock(*_args: object, **_kwargs: object) -> None:
        (project / ".quickscale" / "state.lock").unlink()

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_auth_step",
            side_effect=_lose_lock,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._init_railway_project_step"
        ) as init_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "no longer held" in result.output
    init_step.assert_not_called()


def test_deploy_refuses_a_non_regular_snapshot_input(tmp_path: Path) -> None:
    """A directory at an admitted input refuses without blocking the lock."""
    project = tmp_path / "myapp"
    project.mkdir()
    (project / "railway.json").mkdir()

    result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "not a regular file" in result.output
    assert not (project / ".quickscale" / "state.lock").exists()


def test_deploy_refuses_a_changed_frontend_lockfile(tmp_path: Path) -> None:
    """A build input not named by the preflight still refuses after a login edit."""
    project = tmp_path / "myapp"
    project.mkdir()
    frontend = project / "frontend"
    frontend.mkdir()
    lockfile = frontend / "pnpm-lock.yaml"
    lockfile.write_text("old-lock", encoding="utf-8")

    def _change_lockfile(*_args: object, **_kwargs: object) -> None:
        lockfile.write_text("new-lock", encoding="utf-8")

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_auth_step",
            side_effect=_change_lockfile,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._init_railway_project_step"
        ) as init_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert "frontend/pnpm-lock.yaml" in result.output
    init_step.assert_not_called()


def test_deploy_refuses_a_fifo_snapshot_input(tmp_path: Path) -> None:
    """A FIFO at an admitted input refuses without blocking the held lock."""
    project = tmp_path / "myapp"
    project.mkdir()
    os.mkfifo(project / "railway.json")

    result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "not a regular file" in result.output
    assert not (project / ".quickscale" / "state.lock").exists()


def test_deploy_refuses_a_fifo_planted_after_admission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A FIFO swapped in after admission refuses without blocking the lock."""
    project = tmp_path / "myapp"
    project.mkdir()
    railway_json = project / "railway.json"
    railway_json.write_text("{}", encoding="utf-8")
    monkeypatch.chdir(project)

    def _plant_fifo(*_args: object, **_kwargs: object) -> None:
        railway_json.unlink()
        os.mkfifo(railway_json)

    with (
        patch(
            "quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step",
            side_effect=_plant_fifo,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "not a regular file" in result.output
    cli_step.assert_not_called()
    assert not (project / ".quickscale" / "state.lock").exists()


def test_postgres_create_rechecks_before_adding(monkeypatch) -> None:
    """The PostgreSQL helper re-proves admission between its read and its create."""
    from quickscale_cli.commands import _deploy_steps

    monkeypatch.setattr(_deploy_steps, "_list_railway_services", lambda: [])
    add = Mock()
    monkeypatch.setattr(_deploy_steps._railway_cli, "run_railway_command", add)

    def _refuse() -> None:
        raise click.ClickException("project snapshot changed")

    with pytest.raises(click.ClickException, match="project snapshot changed"):
        _deploy_steps._setup_postgres_step(verify=_refuse)

    add.assert_not_called()


def test_deploy_refuses_a_state_replacement_after_adoption(tmp_path: Path) -> None:
    """A replacement after the recorder's published write refuses before Railway."""
    project = tmp_path / "myapp"
    project.mkdir()
    state_dir = project / ".quickscale"
    state_dir.mkdir()
    (state_dir / "state.yml").write_text(
        "version: '1'\n"
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules: {}\n",
        encoding="utf-8",
    )
    real_record = _contract_vintage.record_confirmed_adoption
    adoption = SimpleNamespace(already_recorded=False)

    def _record_then_replace(project_path, **kwargs):
        result = real_record(project_path, **kwargs)
        assert result.written_state_bytes is not None
        (project_path / ".quickscale" / "state.yml").write_text(
            "replaced: true\n", encoding="utf-8"
        )
        return result

    with (
        patch(
            "quickscale_cli.commands.contract_vintage.apply_contract_adoption",
            return_value=adoption,
        ),
        patch(
            "quickscale_cli.commands.contract_vintage.report_contract_adoption",
            return_value="Recorded contract steps",
        ),
        patch(
            "quickscale_cli.commands.contract_vintage.enforce_shipped_contract_vintage"
        ),
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch(
            "quickscale_cli.commands.contract_vintage.record_confirmed_adoption",
            _record_then_replace,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project, ["--confirm-contract-adoption"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert ".quickscale/state.yml" in result.output
    cli_step.assert_not_called()


def test_deploy_refuses_drift_before_domain_creation(tmp_path: Path) -> None:
    """A change during database linking is caught before the domain dispatch."""
    project = tmp_path / "myapp"
    project.mkdir()
    desired = project / "quickscale.yml"
    desired.write_text("version: '1'\n", encoding="utf-8")

    def _change_during_link(*_args: object, **_kwargs: object) -> bool:
        desired.write_text("version: '1'\nchanged: true\n", encoding="utf-8")
        return True

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_auth_step"),
        patch("quickscale_cli.commands._deploy_steps._init_railway_project_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._app_service_exists_step",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._existing_service_variables",
            return_value={},
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._setup_postgres_step",
            return_value="Postgres",
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._link_database_step",
            side_effect=_change_during_link,
        ),
        patch(
            "quickscale_cli.utils._railway_project.generate_railway_domain"
        ) as domain_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    domain_step.assert_not_called()


def test_deploy_refuses_a_declared_witness_change(tmp_path: Path) -> None:
    """A contract-check witness behind the preflight refuses before init."""
    project = tmp_path / "myapp"
    project.mkdir()
    witness = project / "renamed_pkg" / "settings" / "production.py"
    witness.parent.mkdir(parents=True)
    witness.write_text("admitted", encoding="utf-8")
    state = SimpleNamespace(project=SimpleNamespace(package="renamed_pkg"), modules=())

    def _change_witness(*_args: object, **_kwargs: object) -> None:
        witness.write_text("changed", encoding="utf-8")

    with (
        patch(
            "quickscale_core.project_state_manager.ProjectStateManager.load_state",
            return_value=state,
        ),
        patch(
            "quickscale_cli.commands.contract_vintage.enforce_shipped_contract_vintage"
        ),
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_auth_step",
            side_effect=_change_witness,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._init_railway_project_step"
        ) as init_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert "renamed_pkg/settings/production.py" in result.output
    init_step.assert_not_called()


def test_deploy_refuses_a_replacement_after_the_approved_repair(
    tmp_path: Path,
) -> None:
    """A replacement after the repair's read is not admitted as repair output."""
    project = tmp_path / "myapp"
    project.mkdir()
    poetry_lock = project / "poetry.lock"
    poetry_lock.write_text("old-lock", encoding="utf-8")

    def _repair_then_replace(*_args: object, **_kwargs: object) -> bytes:
        poetry_lock.write_text("replacement", encoding="utf-8")
        return b"repair-output"

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._check_poetry_lock_step",
            side_effect=_repair_then_replace,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert "poetry.lock" in result.output
    cli_step.assert_not_called()


def test_deploy_refuses_a_workspace_metadata_change(tmp_path: Path) -> None:
    """The generated workspace metadata is admitted and checked like the lockfile."""
    project = tmp_path / "myapp"
    project.mkdir()
    frontend = project / "frontend"
    frontend.mkdir()
    workspace = frontend / "pnpm-workspace.yaml"
    workspace.write_text("packages: []", encoding="utf-8")

    def _change_workspace(*_args: object, **_kwargs: object) -> None:
        workspace.unlink()

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_auth_step",
            side_effect=_change_workspace,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._init_railway_project_step"
        ) as init_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert "frontend/pnpm-workspace.yaml" in result.output
    init_step.assert_not_called()


def test_deploy_rechecks_before_project_init(tmp_path: Path) -> None:
    """A change during the project-status read refuses before railway init."""
    project = tmp_path / "myapp"
    project.mkdir()
    desired = project / "quickscale.yml"
    desired.write_text("version: '1'\n", encoding="utf-8")

    def _status_then_change() -> bool:
        desired.write_text("version: '1'\nchanged: true\n", encoding="utf-8")
        return False

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_auth_step"),
        patch(
            "quickscale_cli.utils._railway_cli.is_railway_project_initialized",
            side_effect=_status_then_change,
        ),
        patch("quickscale_cli.utils._railway_cli.run_railway_command") as init_command,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    init_command.assert_not_called()


def test_variable_batch_rechecks_before_each_write(monkeypatch) -> None:
    """No later variable write proceeds after a verification refusal."""
    from quickscale_cli.utils import _railway_cli

    writes: list[str] = []
    calls: list[int] = []

    def _set_variable(key: str, value: str, **kwargs: object) -> bool:
        writes.append(key)
        return True

    def _verify() -> None:
        calls.append(len(writes))
        if len(calls) == 2:
            raise click.ClickException("project snapshot changed")

    monkeypatch.setattr(_railway_cli, "set_railway_variable", _set_variable)

    with pytest.raises(click.ClickException, match="project snapshot changed"):
        _railway_cli.set_railway_variables_batch(
            {"A": "1", "B": "2"}, service="example", verify=_verify
        )

    assert writes == ["A"]


def test_state_loader_refuses_a_fifo_without_blocking(tmp_path: Path) -> None:
    """The authoritative state loader refuses a FIFO instead of blocking."""
    (tmp_path / ".quickscale").mkdir()
    os.mkfifo(tmp_path / ".quickscale" / "state.yml")

    with pytest.raises(StateError, match="not a regular file"):
        StateManager(tmp_path).load()


def test_deploy_app_step_verifies_before_submission(monkeypatch) -> None:
    """Source submission verifies after its progress output, before the call."""
    from quickscale_cli.commands import _deploy_service_config

    deploy = Mock()
    monkeypatch.setattr(
        _deploy_service_config._railway_cli, "deploy_railway_service", deploy
    )

    def _refuse() -> None:
        raise click.ClickException("project snapshot changed")

    with pytest.raises(click.ClickException, match="project snapshot changed"):
        _deploy_service_config._deploy_app_step(
            "myapp", _railway_link(), verify=_refuse
        )

    deploy.assert_not_called()


def test_app_service_create_rechecks_before_adding(monkeypatch) -> None:
    """App-service creation verifies between its name read and its add."""
    from quickscale_cli.commands import _deploy_steps

    monkeypatch.setattr(_deploy_steps, "_list_railway_service_names", lambda: [])
    add = Mock()
    monkeypatch.setattr(_deploy_steps._railway_cli, "run_railway_command", add)

    def _refuse() -> None:
        raise click.ClickException("project snapshot changed")

    with pytest.raises(click.ClickException, match="project snapshot changed"):
        _deploy_steps._create_app_service_step("myapp", verify=_refuse)

    add.assert_not_called()


def test_database_link_rechecks_before_each_retry(monkeypatch) -> None:
    """A refusal before a retry stops the next DATABASE_URL write."""
    from quickscale_cli.utils import _railway_project as project_utils

    calls: list[int] = []

    def _verify() -> None:
        calls.append(len(calls) + 1)
        if len(calls) == 2:
            raise click.ClickException("project snapshot changed")

    run = Mock(return_value=Mock(returncode=1, stdout="", stderr="transient failure"))
    monkeypatch.setattr(project_utils._railway_cli, "run_railway_command", run)
    monkeypatch.setattr(project_utils.time, "sleep", lambda _seconds: None)

    with pytest.raises(click.ClickException, match="project snapshot changed"):
        project_utils.link_database_to_service("myapp", "Postgres", verify=_verify)

    assert run.call_count == 1


def test_poetry_repair_verifies_after_confirmation(monkeypatch) -> None:
    """A loss after the repair confirmation stops the Poetry dispatch itself."""
    from quickscale_cli.commands import _deploy_steps
    from quickscale_cli.utils import _railway_poetry

    fix = Mock()
    monkeypatch.setattr(_railway_poetry, "fix_poetry_lock", fix)
    monkeypatch.setattr(
        _railway_poetry,
        "check_poetry_lock_consistency",
        lambda *_args, **_kwargs: (False, "outdated"),
    )
    monkeypatch.setattr(_deploy_steps._interaction, "confirm", lambda *a, **k: True)

    def _refuse() -> None:
        raise click.ClickException("project snapshot changed")

    with pytest.raises(click.ClickException, match="project snapshot changed"):
        _deploy_steps._check_poetry_lock_step(verify=_refuse)

    fix.assert_not_called()


def test_admitted_snapshot_checks_state_after_witnesses(
    tmp_path: Path, monkeypatch
) -> None:
    """A destination-state edit during the witness scan still refuses."""
    from quickscale_cli.commands import deployment_commands as deploy_commands

    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / "witness.txt").write_bytes(b"witness")
    (project / ".quickscale" / "state.yml").write_bytes(b"state")
    lock = AdvisoryLock(project, operation="deploy")
    lock.acquire()
    real_read = deploy_commands._read_snapshot_file

    def _read(project_path: Path, relative: str) -> bytes | None:
        if relative == "witness.txt":
            (project / ".quickscale" / "state.yml").write_bytes(b"changed")
        return real_read(project_path, relative)

    monkeypatch.setattr(deploy_commands, "_read_snapshot_file", _read)
    try:
        with pytest.raises(click.ClickException, match=".quickscale/state.yml"):
            deploy_commands._verify_admitted_snapshot(
                project,
                {".quickscale/state.yml": b"state", "witness.txt": b"witness"},
                lock,
            )
    finally:
        lock.release()


def test_auth_verifies_before_whoami(monkeypatch) -> None:
    """No remote authentication read runs after an admission refusal."""
    from quickscale_cli.commands import _deploy_steps

    whoami = Mock()
    monkeypatch.setattr(_deploy_steps._railway_cli, "is_railway_authenticated", whoami)

    def _refuse() -> None:
        raise click.ClickException("project snapshot changed")

    with pytest.raises(click.ClickException, match="project snapshot changed"):
        _deploy_steps._ensure_railway_auth_step(verify=_refuse)

    whoami.assert_not_called()


def test_auth_verifies_before_browserless_login(monkeypatch) -> None:
    """No browserless login runs after an admission refusal."""
    from quickscale_cli.commands import _deploy_steps

    login = Mock(return_value=True)
    monkeypatch.setattr(
        _deploy_steps._railway_cli, "is_railway_authenticated", lambda: False
    )
    monkeypatch.setattr(
        _deploy_steps._railway_cli, "login_railway_cli_browserless", login
    )
    calls: list[int] = []

    def _verify() -> None:
        calls.append(1)
        if len(calls) == 2:
            raise click.ClickException("project snapshot changed")

    with pytest.raises(click.ClickException, match="project snapshot changed"):
        _deploy_steps._ensure_railway_auth_step(verify=_verify)

    login.assert_not_called()


def test_postgres_verifies_after_progress_output(monkeypatch) -> None:
    """PostgreSQL creation verifies after its progress message, before its add."""
    from quickscale_cli.commands import _deploy_steps

    events: list[tuple[str, str]] = []
    real_echo = _deploy_steps.click.echo

    def _echo(message: object = "", **kwargs: object) -> None:
        events.append(("echo", str(message)))
        real_echo(message, **kwargs)

    monkeypatch.setattr(_deploy_steps.click, "echo", _echo)
    monkeypatch.setattr(_deploy_steps, "_list_railway_services", lambda: [])
    add = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
    monkeypatch.setattr(_deploy_steps._railway_cli, "run_railway_command", add)
    monkeypatch.setattr(
        _deploy_steps,
        "_postgres_service_matches",
        lambda _services: ["Postgres"] if add.called else [],
    )
    monkeypatch.setattr(_deploy_steps, "_list_railway_services", lambda: [])

    _deploy_steps._setup_postgres_step(verify=lambda: events.append(("verify", "pg")))

    assert events.index(("echo", "Adding PostgreSQL service...")) < events.index(
        ("verify", "pg")
    )


def test_poetry_verifies_after_progress_output(monkeypatch, tmp_path) -> None:
    """Poetry repair verifies after its progress message, before the repair."""
    from quickscale_cli.commands import _deploy_steps
    from quickscale_cli.utils import _railway_poetry

    project = tmp_path / "myapp"
    project.mkdir()
    events: list[tuple[str, str]] = []
    real_echo = _deploy_steps.click.echo

    def _echo(message: object = "", **kwargs: object) -> None:
        events.append(("echo", str(message)))
        real_echo(message, **kwargs)

    def _fix() -> tuple[bool, str]:
        (project / "poetry.lock").write_text("fixed", encoding="utf-8")
        return True, "Fixed"

    monkeypatch.setattr(_deploy_steps.click, "echo", _echo)
    monkeypatch.setattr(
        _railway_poetry,
        "check_poetry_lock_consistency",
        lambda *_args, **_kwargs: (False, "outdated"),
    )
    monkeypatch.setattr(_deploy_steps._interaction, "confirm", lambda *a, **k: True)
    monkeypatch.setattr(_railway_poetry, "fix_poetry_lock", _fix)

    with patch.object(Path, "cwd", return_value=project):
        _deploy_steps._check_poetry_lock_step(
            verify=lambda: events.append(("verify", "poetry"))
        )

    assert events.index(("echo", "🔄 Updating poetry.lock...")) < events.index(
        ("verify", "poetry")
    )


def test_deploy_refuses_a_legacy_import_input_change(tmp_path: Path) -> None:
    """An active legacy compatibility input is read through, admitted and checked."""
    project = tmp_path / "myapp"
    project.mkdir()
    state_dir = project / ".quickscale"
    state_dir.mkdir()
    (state_dir / "state.yml").write_text(
        "version: '1'\n"
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n",
        encoding="utf-8",
    )
    legacy = state_dir / "config.yml"
    legacy.write_text(
        "default_remote: https://github.com/Experto-AI/quickscale.git\n"
        "modules:\n"
        "  auth:\n"
        "    prefix: modules/auth\n"
        "    branch: splits/auth-module\n"
        '    installed_version: "0.89.0"\n'
        '    installed_at: "2026-01-01T00:00:00"\n',
        encoding="utf-8",
    )
    captured: dict[str, object] = {}

    def _capture(state, module_names, **_kwargs: object) -> None:
        captured["state"] = state

    def _change_legacy(*_args: object, **_kwargs: object) -> None:
        legacy.write_text(
            "default_remote: https://github.com/Experto-AI/quickscale.git\n"
            "modules:\n"
            "  blog:\n"
            "    prefix: modules/blog\n"
            "    branch: splits/blog-module\n"
            '    installed_version: "0.89.0"\n'
            '    installed_at: "2026-01-01T00:00:00"\n',
            encoding="utf-8",
        )

    with (
        patch(
            "quickscale_cli.commands.contract_vintage.enforce_shipped_contract_vintage",
            side_effect=_capture,
        ),
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_auth_step",
            side_effect=_change_legacy,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._init_railway_project_step"
        ) as init_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    imported = captured["state"]
    assert imported is not None
    assert imported.modules["auth"].branch == "splits/auth-module"
    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert ".quickscale/config.yml" in result.output
    init_step.assert_not_called()


def test_legacy_config_loader_refuses_a_fifo_without_blocking(
    tmp_path: Path,
) -> None:
    """The legacy config reader refuses a FIFO instead of blocking the load."""
    from quickscale_core.config.module_config import load_config

    (tmp_path / ".quickscale").mkdir()
    os.mkfifo(tmp_path / ".quickscale" / "config.yml")

    with pytest.raises(OSError, match="not a regular file"):
        load_config(tmp_path)


def test_legacy_hash_loader_skips_a_fifo_without_blocking(tmp_path: Path) -> None:
    """A FIFO legacy hash ledger is skipped without blocking the state load."""
    from quickscale_core.project_state_manager import ProjectStateManager

    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "state.yml").write_text(
        "version: '1'\n"
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n",
        encoding="utf-8",
    )
    os.mkfifo(state_dir / "file_hashes.yml")

    state = ProjectStateManager(tmp_path).load_state()

    assert state is not None


def test_poetry_lock_check_fails_closed_on_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A timed-out Poetry check refuses instead of reporting success."""
    from quickscale_cli.utils import _railway_poetry, _railway_project

    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    (tmp_path / "poetry.lock").write_text("", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    def _timeout(*_args: object, **_kwargs: object) -> None:
        raise subprocess.TimeoutExpired("poetry", 10)

    monkeypatch.setattr(_railway_project.subprocess, "run", _timeout)

    consistent, message = _railway_poetry.check_poetry_lock_consistency()

    assert consistent is False
    assert "timed out" in message


def test_poetry_lock_check_consumes_admitted_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Poetry consumer checks a private copy of the admitted bytes."""
    from quickscale_cli.utils import _railway_poetry, _railway_project

    monkeypatch.chdir(tmp_path)
    seen: dict[str, bytes] = {}

    def _run(_command, **kwargs: object) -> SimpleNamespace:
        directory = Path(str(kwargs["cwd"]))
        seen["pyproject"] = (directory / "pyproject.toml").read_bytes()
        seen["lock"] = (directory / "poetry.lock").read_bytes()
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(_railway_project.subprocess, "run", _run)

    consistent, _ = _railway_poetry.check_poetry_lock_consistency(
        b"admitted-pyproject", b"admitted-lock", admitted=True
    )

    assert consistent is True
    assert seen == {
        "pyproject": b"admitted-pyproject",
        "lock": b"admitted-lock",
    }


def test_poetry_lock_check_restores_the_declared_readme(
    tmp_path: Path,
) -> None:
    """The private Poetry copy carries the metadata file Poetry validates."""
    import shutil

    from quickscale_cli.utils import _railway_poetry
    from quickscale_core.utils.poetry_env import build_isolated_poetry_env

    if shutil.which("poetry") is None:
        pytest.skip("poetry is unavailable")
    project = tmp_path / "probe"
    project.mkdir()
    (project / "pyproject.toml").write_text(
        "[tool.poetry]\n"
        'name = "probe"\n'
        'version = "0.1.0"\n'
        'description = "Probe"\n'
        'authors = ["Probe <probe@example.com>"]\n'
        'readme = ["README.md", "DETAILS.md"]\n'
        "\n[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n',
        encoding="utf-8",
    )
    (project / "README.md").write_text("Probe\n", encoding="utf-8")
    (project / "DETAILS.md").write_text("Details\n", encoding="utf-8")
    lock = subprocess.run(
        ["poetry", "lock", "--no-interaction"],
        cwd=project,
        capture_output=True,
        text=True,
        timeout=120,
        env=build_isolated_poetry_env(),
    )
    if lock.returncode != 0:
        pytest.skip(f"poetry lock is unavailable: {lock.stderr.strip()[:200]}")
    pyproject_bytes = (project / "pyproject.toml").read_bytes()
    lock_bytes = (project / "poetry.lock").read_bytes()
    readme_bytes = (project / "README.md").read_bytes()
    details_bytes = (project / "DETAILS.md").read_bytes()
    (project / "README.md").unlink()
    (project / "DETAILS.md").unlink()

    consistent, message = _railway_poetry.check_poetry_lock_consistency(
        pyproject_bytes,
        lock_bytes,
        admitted=True,
        metadata_bytes={
            "README.md": readme_bytes,
            "DETAILS.md": details_bytes,
        },
    )

    assert consistent is True, message

    missing, _ = _railway_poetry.check_poetry_lock_consistency(
        pyproject_bytes,
        lock_bytes,
        admitted=True,
        metadata_bytes={"README.md": readme_bytes, "DETAILS.md": None},
    )

    assert missing is False


def test_poetry_metadata_paths_cover_both_tables() -> None:
    """Both the Poetry and PEP 621 metadata tables are admitted."""
    from quickscale_cli.utils import _railway_poetry

    pyproject = (
        b"[project]\n"
        b"name = 'probe'\n"
        b"readme = {file = 'README.md'}\n"
        b"\n"
        b"[tool.poetry]\n"
        b"license = {file = 'LICENSE'}\n"
    )

    assert set(_railway_poetry._poetry_metadata_paths(pyproject)) == {
        "README.md",
        "LICENSE",
    }


def test_poetry_lock_step_does_not_offer_a_repair_when_unverified(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An incomplete lock check does not ask to regenerate the lock."""
    from quickscale_cli.commands import _deploy_steps
    from quickscale_cli.utils import _railway_poetry

    monkeypatch.setattr(
        _railway_poetry,
        "check_poetry_lock_consistency",
        lambda *_args, **_kwargs: (False, "check timed out; re-run when idle"),
    )
    confirm = Mock()
    monkeypatch.setattr(_deploy_steps._interaction, "confirm", confirm)
    monkeypatch.setattr(
        _deploy_steps._interaction,
        "confirm_or_cancel",
        lambda *_args, **_kwargs: None,
    )

    with pytest.raises(click.ClickException, match="timed out"):
        _deploy_steps._check_poetry_lock_step(admitted=True)

    confirm.assert_not_called()


@pytest.mark.parametrize(
    "message",
    [
        "The poetry.lock consistency check timed out; re-run once the project is idle",
        "The poetry.lock consistency check did not complete (exit -15); re-run once "
        "the project is idle",
    ],
)
def test_deploy_refuses_an_unverified_lock_check(tmp_path: Path, message: str) -> None:
    """An unverified lock check stops deploy before Railway setup."""
    project = tmp_path / "myapp"
    project.mkdir()

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch(
            "quickscale_cli.utils._railway_project.check_poetry_lock_consistency",
            return_value=(False, message),
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "did not complete" in result.output or "timed out" in result.output
    cli_step.assert_not_called()
    assert not (project / ".quickscale" / "state.lock").exists()


def test_poetry_lock_check_reports_a_non_verdict_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A signal-terminated check is unverified, not lock drift."""
    from quickscale_cli.utils import _railway_poetry, _railway_project

    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    (tmp_path / "poetry.lock").write_text("", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        _railway_project.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=-15, stdout="", stderr=""),
    )

    consistent, message = _railway_poetry.check_poetry_lock_consistency()

    assert consistent is False
    assert "did not complete" in message


def test_poetry_lock_check_admitted_parse_failure_is_unverified(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An admitted check that fails to parse the lock is unverified."""
    from quickscale_cli.utils import _railway_poetry, _railway_project

    monkeypatch.setattr(
        _railway_project.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="Expected '=' after a key in a key/value pair",
        ),
    )

    consistent, message = _railway_poetry.check_poetry_lock_consistency(
        b"probe", b"probe", admitted=True
    )

    assert consistent is False
    assert "did not complete" in message


def test_deploy_refuses_a_poetry_parse_failure_without_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A parse failure reaches neither the repair prompt nor Railway setup."""
    project = tmp_path / "myapp"
    project.mkdir()
    (project / "pyproject.toml").write_text("", encoding="utf-8")
    (project / "poetry.lock").write_text("", encoding="utf-8")
    from quickscale_cli.commands import _deploy_steps
    from quickscale_cli.utils import _railway_project

    monkeypatch.setattr(
        _railway_project.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="Expected '=' after a key in a key/value pair",
        ),
    )
    repair = Mock(return_value=True)
    continue_anyway = Mock(return_value=None)
    monkeypatch.setattr(_deploy_steps._interaction, "confirm", repair)
    monkeypatch.setattr(
        _deploy_steps._interaction, "confirm_or_cancel", continue_anyway
    )

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"
        ) as cli_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "did not complete" in result.output
    repair.assert_not_called()
    continue_anyway.assert_not_called()
    cli_step.assert_not_called()
    assert not (project / ".quickscale" / "state.lock").exists()


def test_confirmed_adoption_treats_admitted_absence_as_absent(
    tmp_path: Path,
) -> None:
    """Confirmed adoption never loads a state the caller admitted as absent."""
    project = tmp_path / "myapp"
    project.mkdir()
    (project / ".quickscale").mkdir()

    result = _contract_vintage.record_confirmed_adoption(
        project,
        operation="deploy",
        verify_state_bytes=True,
        expected_state_bytes=None,
        admitted=True,
        admitted_state_bytes=None,
    )

    assert result.state is None
    assert result.written_state_bytes is None

    (project / ".quickscale" / "state.yml").write_text(
        "version: '1'\n", encoding="utf-8"
    )
    with pytest.raises(click.ClickException, match="changed before"):
        _contract_vintage.record_confirmed_adoption(
            project,
            operation="deploy",
            verify_state_bytes=True,
            expected_state_bytes=None,
            admitted=True,
            admitted_state_bytes=None,
        )


def test_state_load_admitted_absence_ignores_a_live_legacy_file(
    tmp_path: Path,
) -> None:
    """An admitted-absent legacy input is not read from the live path."""
    from quickscale_core.project_state_manager import ProjectStateManager

    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "state.yml").write_text(
        "version: '1'\n"
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n",
        encoding="utf-8",
    )
    (state_dir / "config.yml").write_text(
        "default_remote: https://github.com/Experto-AI/quickscale.git\n"
        "modules:\n"
        "  auth:\n"
        "    prefix: modules/auth\n"
        "    branch: splits/auth-module\n"
        '    installed_version: "0.89.0"\n'
        '    installed_at: "2026-01-01T00:00:00"\n',
        encoding="utf-8",
    )

    state = ProjectStateManager(tmp_path).load_state(
        admitted=True,
        state_bytes=(
            b"version: '1'\n"
            b"project:\n"
            b"  slug: myapp\n"
            b"  package: myapp\n"
            b"  theme: showcase_react\n"
        ),
        legacy_config_bytes=None,
        legacy_hashes_bytes=None,
    )

    assert state is not None
    assert state.modules == {}


def test_state_load_consumes_provided_bytes_without_reopening(
    tmp_path: Path,
) -> None:
    """Admitted state and legacy bytes are parsed without touching live paths."""
    from quickscale_core.project_state_manager import ProjectStateManager

    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    os.mkfifo(state_dir / "state.yml")
    os.mkfifo(state_dir / "config.yml")
    os.mkfifo(state_dir / "file_hashes.yml")

    state = ProjectStateManager(tmp_path).load_state(
        state_bytes=(
            b"version: '1'\n"
            b"project:\n"
            b"  slug: myapp\n"
            b"  package: myapp\n"
            b"  theme: showcase_react\n"
        ),
        legacy_config_bytes=(
            b"default_remote: https://github.com/Experto-AI/quickscale.git\n"
            b"modules:\n"
            b"  auth:\n"
            b"    prefix: modules/auth\n"
            b"    branch: splits/auth-module\n"
            b'    installed_version: "0.89.0"\n'
            b'    installed_at: "2026-01-01T00:00:00"\n'
        ),
        legacy_hashes_bytes=b"version: '1'\nfiles: []\n",
    )

    assert state is not None
    assert state.modules["auth"].branch == "splits/auth-module"


def test_deploy_ignores_legacy_inputs_behind_consolidated_state(
    tmp_path: Path,
) -> None:
    """An inert leftover legacy symlink cannot refuse a consolidated project."""
    project = tmp_path / "myapp"
    project.mkdir()
    state_dir = project / ".quickscale"
    state_dir.mkdir()
    (state_dir / "state.yml").write_text(
        "version: '1'\n"
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules: {}\n",
        encoding="utf-8",
    )
    (state_dir / "config.yml").symlink_to(tmp_path / "missing-config.yml")

    with (
        patch(
            "quickscale_cli.commands.contract_vintage.enforce_shipped_contract_vintage"
        ),
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_cli_step",
            side_effect=SystemExit(1),
        ) as cli_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert "cannot be read" not in result.output
    assert result.exit_code == 1
    cli_step.assert_called_once()


def test_deploy_refuses_a_changed_frontend_env(tmp_path: Path) -> None:
    """The Vite build's frontend env files are admitted and checked."""
    project = tmp_path / "myapp"
    project.mkdir()
    frontend = project / "frontend"
    frontend.mkdir()
    env_local = frontend / ".env.local"
    env_local.write_text("VITE_FLAG=old\n", encoding="utf-8")
    (frontend / ".env").write_text("VITE_SHARED=old\n", encoding="utf-8")
    (frontend / ".env.production").write_text("VITE_MODE=old\n", encoding="utf-8")
    (frontend / ".env.production.local").write_text(
        "VITE_LOCAL_MODE=old\n", encoding="utf-8"
    )

    def _change_env(*_args: object, **_kwargs: object) -> None:
        env_local.write_text("VITE_FLAG=new\n", encoding="utf-8")

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_auth_step",
            side_effect=_change_env,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._init_railway_project_step"
        ) as init_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert "frontend/.env.local" in result.output
    init_step.assert_not_called()


def test_deploy_refuses_a_typescript_config_change(tmp_path: Path) -> None:
    """The generated TypeScript compiler config is admitted and checked."""
    project = tmp_path / "myapp"
    project.mkdir()
    frontend = project / "frontend"
    frontend.mkdir()
    tsconfig = frontend / "tsconfig.json"
    tsconfig.write_text("{}", encoding="utf-8")

    def _change_tsconfig(*_args: object, **_kwargs: object) -> None:
        tsconfig.write_text("{ changed: true }", encoding="utf-8")

    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
        patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._ensure_railway_auth_step",
            side_effect=_change_tsconfig,
        ),
        patch(
            "quickscale_cli.commands._deploy_steps._init_railway_project_step"
        ) as init_step,
    ):
        result = _invoke_in(project, ["--project-name", "myapp"])

    assert result.exit_code == 1
    assert "project snapshot changed" in result.output
    assert "frontend/tsconfig.json" in result.output
    init_step.assert_not_called()
