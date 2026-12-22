"""Extended tests for deployment_commands.py - covering missing helper functions."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import quickscale_cli.utils._railway_project as _railway_project
import quickscale_cli.utils._railway_cli as _railway_cli
import quickscale_cli.commands._deploy_railway_plan as _deploy_railway_plan
import quickscale_cli.commands._deploy_service_config as _deploy_service_config
import quickscale_cli.commands._deploy_steps as _deploy_steps

import click
import pytest

from quickscale_core.generator.runtime_database import QS_RUNTIME_DB_ROLE

from quickscale_cli.utils._railway_api import RailwayLink
from quickscale_cli.commands._deploy_steps import (
    _check_and_upgrade_railway_cli,
    _check_poetry_lock_step,
    _check_uncommitted_changes_step,
    _create_app_service_step,
    _ensure_railway_auth_step,
    _ensure_railway_cli_step,
    _generate_domain_step,
    _init_railway_project_step,
    _link_database_step,
    _setup_postgres_step,
    _verify_dependencies_step,
    _verify_railway_files_step,
)
from quickscale_cli.commands._deploy_service_config import (
    _configure_env_vars_step,
    _deploy_app_step,
    _display_summary,
    _existing_service_variables,
    _verify_deployment_step,
)


# ============================================================================
# _check_uncommitted_changes_step
# ============================================================================


class TestCheckUncommittedChangesStep:
    """Tests for _check_uncommitted_changes_step"""

    @patch("quickscale_cli.utils._railway_project.check_uncommitted_changes")
    def test_no_changes(self, mock_check):
        """Test with no uncommitted changes"""
        mock_check.return_value = (False, "")
        _check_uncommitted_changes_step()

    @patch("click.confirm")
    @patch("quickscale_cli.utils._railway_project.check_uncommitted_changes")
    def test_has_changes_continue(self, mock_check, mock_confirm):
        """Test with uncommitted changes, user continues"""
        mock_check.return_value = (True, "M file.py")
        mock_confirm.return_value = True
        _check_uncommitted_changes_step()

    @patch("click.confirm")
    @patch("quickscale_cli.utils._railway_project.check_uncommitted_changes")
    def test_has_changes_cancel(self, mock_check, mock_confirm, capsys):
        """Test with uncommitted changes, user cancels"""
        mock_check.return_value = (True, "M file.py")
        mock_confirm.return_value = False
        with pytest.raises(click.Abort):
            _check_uncommitted_changes_step()
        assert "Deployment cancelled" in capsys.readouterr().out


# ============================================================================
# _verify_railway_files_step
# ============================================================================


class TestVerifyRailwayFilesStep:
    """Tests for _verify_railway_files_step"""

    @patch("quickscale_cli.utils._railway_project.verify_dockerfile")
    @patch("quickscale_cli.utils._railway_project.verify_no_railway_config_file")
    def test_all_valid(self, mock_config, mock_docker):
        """Test no legacy Config File and a Dockerfile."""
        mock_config.return_value = (True, "")
        mock_docker.return_value = (True, "")
        _verify_railway_files_step()

    @patch("quickscale_cli.utils._railway_project.verify_no_railway_config_file")
    def test_legacy_config_file_refused(self, mock_config):
        """Test a legacy root Config File is refused."""
        mock_config.return_value = (False, "railway.json is present")
        with pytest.raises(SystemExit):
            _verify_railway_files_step()

    @patch("quickscale_cli.utils._railway_project.verify_dockerfile")
    @patch("quickscale_cli.utils._railway_project.verify_no_railway_config_file")
    def test_dockerfile_missing(self, mock_config, mock_docker):
        """Test missing Dockerfile"""
        mock_config.return_value = (True, "")
        mock_docker.return_value = (False, "Missing Dockerfile")
        with pytest.raises(SystemExit):
            _verify_railway_files_step()


# ============================================================================
# _verify_dependencies_step
# ============================================================================


class TestVerifyDependenciesStep:
    """Tests for _verify_dependencies_step"""

    @patch("quickscale_cli.utils._railway_project.verify_railway_dependencies")
    def test_all_present(self, mock_verify):
        """Test all dependencies present"""
        mock_verify.return_value = (True, [])
        _verify_dependencies_step()

    @patch("click.confirm")
    @patch("quickscale_cli.utils._railway_project.verify_railway_dependencies")
    def test_missing_deps_continue(self, mock_verify, mock_confirm):
        """Test missing deps, user continues"""
        mock_verify.return_value = (False, ["gunicorn"])
        mock_confirm.return_value = True
        _verify_dependencies_step()

    @patch("click.confirm")
    @patch("quickscale_cli.utils._railway_project.verify_railway_dependencies")
    def test_missing_deps_cancel(self, mock_verify, mock_confirm, capsys):
        """Test missing deps, user cancels"""
        mock_verify.return_value = (False, ["gunicorn", "psycopg2-binary"])
        mock_confirm.return_value = False
        with pytest.raises(click.Abort):
            _verify_dependencies_step()
        assert "Deployment cancelled" in capsys.readouterr().out


# ============================================================================
# _check_poetry_lock_step
# ============================================================================


class TestCheckPoetryLockStep:
    """Tests for _check_poetry_lock_step"""

    @patch("quickscale_cli.utils._railway_project.check_poetry_lock_consistency")
    def test_consistent(self, mock_check):
        """Test consistent lock file"""
        mock_check.return_value = (True, "consistent")
        _check_poetry_lock_step()

    @patch("quickscale_cli.utils._railway_project.fix_poetry_lock")
    @patch("click.confirm")
    @patch("quickscale_cli.utils._railway_project.check_poetry_lock_consistency")
    def test_inconsistent_fix_success(
        self, mock_check, mock_confirm, mock_fix, tmp_path
    ):
        """Test inconsistent lock, fix succeeds in an isolated project."""
        project = tmp_path / "myapp"
        project.mkdir()

        def _fix() -> tuple[bool, str]:
            (project / "poetry.lock").write_text("fixed", encoding="utf-8")
            return True, "Fixed"

        mock_check.return_value = (False, "outdated")
        mock_confirm.return_value = True
        mock_fix.side_effect = _fix
        with patch.object(Path, "cwd", return_value=project):
            repaired = _check_poetry_lock_step()
        assert repaired == b"fixed"

    @patch("quickscale_cli.utils._railway_project.fix_poetry_lock")
    @patch("click.confirm")
    @patch("quickscale_cli.utils._railway_project.check_poetry_lock_consistency")
    def test_inconsistent_fix_fails(self, mock_check, mock_confirm, mock_fix):
        """Test inconsistent lock, fix fails, user continues"""
        mock_check.return_value = (False, "outdated")
        mock_confirm.side_effect = [True, True]  # fix? yes, continue? yes
        mock_fix.return_value = (False, "Failed to fix")
        _check_poetry_lock_step()

    @patch("click.confirm")
    @patch("quickscale_cli.utils._railway_project.check_poetry_lock_consistency")
    def test_inconsistent_user_declines_fix(self, mock_check, mock_confirm):
        """Test inconsistent lock, user declines fix, continues"""
        mock_check.return_value = (False, "outdated")
        mock_confirm.side_effect = [False, True]  # don't fix, but continue
        _check_poetry_lock_step()

    @patch("click.confirm")
    @patch("quickscale_cli.utils._railway_project.check_poetry_lock_consistency")
    def test_lock_not_found(self, mock_check, mock_confirm):
        """Test when lock file not found"""
        mock_check.return_value = (False, "lock not found")
        mock_confirm.return_value = True  # continue anyway
        _check_poetry_lock_step()

    @patch("quickscale_cli.utils._railway_project.fix_poetry_lock")
    @patch("click.confirm")
    @patch("quickscale_cli.utils._railway_project.check_poetry_lock_consistency")
    def test_fix_failure_user_aborts(self, mock_check, mock_confirm, mock_fix, capsys):
        """A failed lock refresh followed by a decline is terminal."""
        mock_check.return_value = (False, "outdated")
        mock_confirm.side_effect = [True, False]  # fix? yes, continue? no
        mock_fix.return_value = (False, "Failed to fix")
        with pytest.raises(click.Abort):
            _check_poetry_lock_step()
        assert "Deployment cancelled" in capsys.readouterr().out

    @patch("click.confirm")
    @patch("quickscale_cli.utils._railway_project.check_poetry_lock_consistency")
    def test_declined_fix_then_abort(self, mock_check, mock_confirm, capsys):
        """Declining the fix and then continuing without it is terminal."""
        mock_check.return_value = (False, "outdated")
        mock_confirm.side_effect = [False, False]  # don't fix, don't continue
        with pytest.raises(click.Abort):
            _check_poetry_lock_step()
        assert "Deployment cancelled" in capsys.readouterr().out

    @patch("click.confirm")
    @patch("quickscale_cli.utils._railway_project.check_poetry_lock_consistency")
    def test_missing_lock_user_aborts(self, mock_check, mock_confirm, capsys):
        """Declining after a missing lock file is terminal."""
        mock_check.return_value = (False, "lock not found")
        mock_confirm.return_value = False
        with pytest.raises(click.Abort):
            _check_poetry_lock_step()
        assert "Deployment cancelled" in capsys.readouterr().out


# ============================================================================
# _ensure_railway_cli_step
# ============================================================================


class TestEnsureRailwayCliStep:
    """Tests for _ensure_railway_cli_step"""

    @patch("quickscale_cli.utils._railway_cli.is_railway_cli_installed")
    def test_cli_installed(self, mock_installed):
        """Test when CLI is installed"""
        mock_installed.return_value = True
        with patch(
            "quickscale_cli.commands._deploy_steps._check_and_upgrade_railway_cli"
        ):
            _ensure_railway_cli_step()

    @patch("quickscale_cli.utils._railway_cli.install_railway_cli")
    @patch("quickscale_cli.utils._railway_cli.is_npm_installed")
    @patch("quickscale_cli.utils._railway_cli.is_railway_cli_installed")
    def test_install_success(self, mock_installed, mock_npm, mock_install):
        """Test successful CLI installation then version verification"""
        mock_installed.return_value = False
        mock_npm.return_value = True
        mock_install.return_value = True
        with patch(
            "quickscale_cli.commands._deploy_steps._check_and_upgrade_railway_cli"
        ) as mock_check:
            _ensure_railway_cli_step()
        mock_check.assert_called_once()

    @patch("quickscale_cli.utils._railway_cli.install_railway_cli")
    @patch("quickscale_cli.utils._railway_cli.is_npm_installed")
    @patch("quickscale_cli.utils._railway_cli.is_railway_cli_installed")
    def test_install_fails(self, mock_installed, mock_npm, mock_install):
        """Test failed CLI installation"""
        mock_installed.return_value = False
        mock_npm.return_value = True
        mock_install.return_value = False
        with pytest.raises(SystemExit):
            _ensure_railway_cli_step()


# ============================================================================
# _check_and_upgrade_railway_cli
# ============================================================================


class TestCheckAndUpgradeRailwayCli:
    """Tests for _check_and_upgrade_railway_cli"""

    @patch("quickscale_cli.utils._railway_cli.check_railway_cli_version")
    @patch("quickscale_cli.utils._railway_cli.get_railway_cli_version")
    def test_version_up_to_date(self, mock_get, mock_check):
        """Test when version is up to date"""
        mock_get.return_value = "5.77.1"
        mock_check.return_value = True
        _check_and_upgrade_railway_cli()

    @patch("quickscale_cli.utils._railway_cli.upgrade_railway_cli")
    @patch("quickscale_cli.utils._railway_cli.check_railway_cli_version")
    @patch("quickscale_cli.utils._railway_cli.get_railway_cli_version")
    def test_upgrade_then_recheck(self, mock_get, mock_check, mock_upgrade):
        """Test an upgrade is followed by a successful recheck."""
        mock_get.side_effect = ["5.76.0", "5.77.1"]
        mock_check.side_effect = [False, True]
        mock_upgrade.return_value = True
        _check_and_upgrade_railway_cli()

    @patch("quickscale_cli.utils._railway_cli.upgrade_railway_cli")
    @patch("quickscale_cli.utils._railway_cli.check_railway_cli_version")
    @patch("quickscale_cli.utils._railway_cli.get_railway_cli_version")
    def test_upgrade_failure_refuses(self, mock_get, mock_check, mock_upgrade):
        """Test a failed upgrade refuses instead of prompting to continue."""
        mock_get.return_value = "5.76.0"
        mock_check.return_value = False
        mock_upgrade.return_value = False
        with pytest.raises(click.ClickException, match="Failed to upgrade"):
            _check_and_upgrade_railway_cli()

    @patch("quickscale_cli.utils._railway_cli.upgrade_railway_cli")
    @patch("quickscale_cli.utils._railway_cli.check_railway_cli_version")
    @patch("quickscale_cli.utils._railway_cli.get_railway_cli_version")
    def test_recheck_after_upgrade_refuses_an_old_cli(
        self, mock_get, mock_check, mock_upgrade
    ):
        """Test a CLI still below the minimum after upgrade is refused."""
        mock_get.side_effect = ["5.76.0", "5.76.0"]
        mock_check.side_effect = [False, False]
        mock_upgrade.return_value = True
        with pytest.raises(click.ClickException, match="still below"):
            _check_and_upgrade_railway_cli()

    @patch("quickscale_cli.utils._railway_cli.upgrade_railway_cli")
    @patch("quickscale_cli.utils._railway_cli.check_railway_cli_version")
    @patch("quickscale_cli.utils._railway_cli.get_railway_cli_version")
    def test_no_version_refuses(self, mock_get, mock_check, mock_upgrade):
        """Test an unverifiable CLI version is refused."""
        mock_get.return_value = None
        mock_check.return_value = False
        mock_upgrade.return_value = False
        with pytest.raises(click.ClickException, match="Failed to upgrade"):
            _check_and_upgrade_railway_cli()


# ============================================================================
# _ensure_railway_auth_step
# ============================================================================


class TestEnsureRailwayAuthStep:
    """Tests for _ensure_railway_auth_step"""

    @patch("quickscale_cli.utils._railway_cli.is_railway_authenticated")
    def test_already_authenticated(self, mock_auth):
        """Test when already authenticated"""
        mock_auth.return_value = True
        _ensure_railway_auth_step()

    @patch("quickscale_cli.utils._railway_cli.login_railway_cli_browserless")
    @patch("quickscale_cli.utils._railway_cli.is_railway_authenticated")
    def test_login_success(self, mock_auth, mock_login):
        """Test successful login"""
        mock_auth.return_value = False
        mock_login.return_value = True
        _ensure_railway_auth_step()


# ============================================================================
# _init_railway_project_step
# ============================================================================


class TestInitRailwayProjectStep:
    """Tests for _init_railway_project_step"""

    @patch("quickscale_cli.utils._railway_cli.is_railway_project_initialized")
    def test_already_initialized(self, mock_init):
        """Test when project already initialized"""
        mock_init.return_value = True
        _init_railway_project_step()

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    @patch("quickscale_cli.utils._railway_cli.is_railway_project_initialized")
    def test_init_fails(self, mock_init, mock_run):
        """Test initialization failure"""
        mock_init.return_value = False
        mock_run.return_value = Mock(returncode=1)
        with pytest.raises(SystemExit):
            _init_railway_project_step()

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    @patch("quickscale_cli.utils._railway_cli.is_railway_project_initialized")
    def test_init_exception(self, mock_init, mock_run):
        """Test initialization exception"""
        mock_init.return_value = False
        mock_run.side_effect = TimeoutError("timeout")
        with pytest.raises(SystemExit):
            _init_railway_project_step()

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    @patch("quickscale_cli.utils._railway_cli.is_railway_project_initialized")
    def test_unreadable_link_state_aborts_without_initializing(
        self, mock_init, mock_run
    ):
        """Test that format drift aborts instead of creating a second project"""
        mock_init.side_effect = ValueError("status JSON could not be parsed")
        with pytest.raises(SystemExit):
            _init_railway_project_step()
        mock_run.assert_not_called()

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_status_timeout_aborts_without_initializing(self, mock_run):
        """Test that a status timeout never reaches railway init"""
        mock_run.side_effect = TimeoutError("Railway command timed out after 10s")

        with pytest.raises(SystemExit):
            _init_railway_project_step()

        mock_run.assert_called_once_with(["status", "--json"], timeout=10)


# ============================================================================
# _setup_postgres_step
# ============================================================================


class TestSetupPostgresStep:
    """Tests for _setup_postgres_step"""

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_postgres_exists(self, mock_run):
        """Test when PostgreSQL already exists"""
        mock_run.return_value = Mock(returncode=0, stdout='[{"name": "PostgreSQL"}]')
        assert _setup_postgres_step() == "PostgreSQL"

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_postgres_type_wins_over_name_substring(self, mock_run):
        """A declared PostgreSQL type wins over an app name containing postgres."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout=(
                '[{"name": "postgres-dashboard", "type": "service"}, '
                '{"name": "primary-db", "type": "postgresql"}]'
            ),
        )
        assert _setup_postgres_step() == "primary-db"

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_typed_non_database_name_is_not_a_fallback_match(self, mock_run):
        """An explicitly typed app is never selected because of its name."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout='[{"name": "postgres-dashboard", "type": "service"}]',
        )
        with pytest.raises(click.ClickException, match="found 0"):
            _setup_postgres_step()
        assert mock_run.call_args_list[1].args[0] == [
            "add",
            "--database",
            "postgres",
        ]

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_no_postgres_match_fails(self, mock_run):
        """A listing without a database service is not replaced by a guess."""
        mock_run.return_value = Mock(returncode=0, stdout='[{"name": "web"}]')
        with pytest.raises(click.ClickException, match="found 0"):
            _setup_postgres_step()

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_multiple_postgres_matches_fail(self, mock_run):
        """Multiple database services require an operator decision."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout='[{"name": "Postgres"}, {"name": "Postgres-backup"}]',
        )
        with pytest.raises(click.ClickException, match="found 2"):
            _setup_postgres_step()

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_service_listing_failure_fails(self, mock_run):
        """A failed service listing aborts instead of assuming Postgres."""
        mock_run.return_value = Mock(
            returncode=1, stdout="", stderr="network unavailable"
        )
        with pytest.raises(click.ClickException, match="network unavailable"):
            _setup_postgres_step()

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_check_exception(self, mock_run):
        """Test exception during check"""
        mock_run.side_effect = Exception("network error")
        with pytest.raises(click.ClickException, match="network error"):
            _setup_postgres_step()


# ============================================================================
# _create_app_service_step
# ============================================================================


class TestCreateAppServiceStep:
    """Tests for _create_app_service_step"""

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_service_exists(self, mock_run):
        """Test when service already exists"""
        mock_run.return_value = Mock(returncode=0, stdout='[{"name": "myapp"}]')
        _create_app_service_step("myapp")

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_create_success(self, mock_run):
        """Test successful service creation"""
        mock_run.side_effect = [
            Mock(returncode=0, stdout='[{"name": "myapp-worker"}]'),
            Mock(returncode=0, stdout="created"),
        ]
        _create_app_service_step("myapp")
        # A name that merely contains the app name is not the app service.
        assert mock_run.call_args_list[0].args[0] == ["service", "list", "--json"]
        assert mock_run.call_args_list[1].args[0] == ["add", "--service", "myapp"]
        # Railway 5.x prompts on a TTY even with --service; it must never get one.
        assert mock_run.call_args_list[1].kwargs.get("interactive", False) is False
        assert mock_run.call_args_list[1].kwargs["input_data"] == ""

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_create_fails(self, mock_run):
        """Test service creation failure"""
        mock_run.side_effect = [
            Mock(returncode=0, stdout="[]"),
            Mock(returncode=1, stdout=""),
        ]
        _create_app_service_step("myapp")

    @patch("quickscale_cli.utils._railway_cli.run_railway_command")
    def test_exception(self, mock_run):
        """Test exception during service creation"""
        mock_run.side_effect = Exception("error")
        _create_app_service_step("myapp")


# ============================================================================
# _deploy_app_step
# ============================================================================


class TestDeployAppStep:
    """Tests for _deploy_app_step"""

    @staticmethod
    def _link() -> RailwayLink:
        return RailwayLink(
            project_id="project-id",
            environment_id="environment-id",
            environment_name="production",
            environment_is_fork=False,
            service_id="service-id",
            service_name="myapp",
        )

    @staticmethod
    def _marker(tmp_path: Path) -> Path:
        return tmp_path / ".quickscale" / "deploy-railway-submission.lock"

    @patch("quickscale_cli.utils._railway_cli.deploy_railway_service")
    def test_success(self, mock_deploy, tmp_path, monkeypatch):
        """Test successful deployment passes the verified IDs."""
        monkeypatch.chdir(tmp_path)
        mock_deploy.return_value = Mock(returncode=0, stderr="")
        _deploy_app_step("myapp", self._link())

        kwargs = mock_deploy.call_args.kwargs
        assert kwargs["service_name"] == "myapp"
        assert kwargs["project_id"] == "project-id"
        assert kwargs["environment_id"] == "environment-id"
        assert kwargs["service_id"] == "service-id"
        # The step alone does not clear its evidence: the deploy command
        # clears it only after readback and the final summary complete,
        # so an interruption in between still refuses a blind rerun.
        assert self._marker(tmp_path).exists()

    @patch("quickscale_cli.utils._railway_cli.deploy_railway_service")
    def test_failure(self, mock_deploy, tmp_path, monkeypatch):
        """Test deployment failure keeps its submission evidence."""
        monkeypatch.chdir(tmp_path)
        mock_deploy.return_value = Mock(returncode=1, stderr="build failed")
        with pytest.raises(SystemExit):
            _deploy_app_step("myapp", self._link())
        assert self._marker(tmp_path).exists()

    @patch("quickscale_cli.utils._railway_cli.deploy_railway_service")
    def test_timeout(self, mock_deploy, tmp_path, monkeypatch):
        """A lost submission acknowledgement is unknown outcome, exit 1."""
        monkeypatch.chdir(tmp_path)
        mock_deploy.side_effect = TimeoutError("timeout")
        with pytest.raises(click.ClickException) as exc_info:
            _deploy_app_step("myapp", self._link())
        message = exc_info.value.format_message()
        assert "unknown" in message
        assert "deployment history in the Railway dashboard" in message
        assert "proves no deployment was created by this submission" in message
        assert "Nothing was retried automatically" in message
        mock_deploy.assert_called_once()
        assert self._marker(tmp_path).exists()

    @patch("quickscale_cli.utils._railway_cli.deploy_railway_service")
    def test_signalled_child_is_unknown_outcome(
        self, mock_deploy, tmp_path, monkeypatch
    ):
        """A signal-killed submission CLI leaves the outcome unknown."""
        monkeypatch.chdir(tmp_path)
        mock_deploy.return_value = Mock(returncode=-15, stderr="terminated")
        with pytest.raises(click.ClickException, match="unknown"):
            _deploy_app_step("myapp", self._link())
        mock_deploy.assert_called_once()
        assert self._marker(tmp_path).exists()

    @patch("quickscale_cli.utils._railway_cli.deploy_railway_service")
    def test_interruption_is_unknown_outcome(self, mock_deploy, tmp_path, monkeypatch):
        """An interrupted submission leaves evidence refusing a blind rerun."""
        monkeypatch.chdir(tmp_path)
        mock_deploy.side_effect = KeyboardInterrupt
        with pytest.raises(click.ClickException, match="unknown"):
            _deploy_app_step("myapp", self._link())
        mock_deploy.assert_called_once()
        assert self._marker(tmp_path).exists()

    @patch("quickscale_cli.utils._railway_cli.deploy_railway_service")
    def test_child_reported_timeout_is_unknown_outcome(
        self, mock_deploy, tmp_path, monkeypatch
    ):
        """A child-reported timeout keeps evidence and names the dashboard."""
        monkeypatch.chdir(tmp_path)
        mock_deploy.return_value = Mock(
            returncode=1, stderr="upload timed out", stdout=""
        )
        with pytest.raises(click.ClickException, match="unknown"):
            _deploy_app_step("myapp", self._link())
        mock_deploy.assert_called_once()
        assert self._marker(tmp_path).exists()

    @patch("quickscale_cli.utils._railway_cli.deploy_railway_service")
    def test_interrupt_after_acknowledgement_keeps_evidence(
        self, mock_deploy, tmp_path, monkeypatch
    ):
        """Interrupting the acknowledgement report leaves the record."""
        monkeypatch.chdir(tmp_path)
        mock_deploy.return_value = Mock(returncode=0, stderr="")

        def _interrupt_on_started(message, **_kwargs):
            if "Deployment started" in message:
                raise KeyboardInterrupt

        with (
            patch(
                "quickscale_cli.commands._deploy_service_config.click.secho",
                side_effect=_interrupt_on_started,
            ),
            pytest.raises(KeyboardInterrupt),
        ):
            _deploy_app_step("myapp", self._link())
        assert self._marker(tmp_path).exists()

    def test_unreconciled_refusal_reuses_the_original_invocation(self, tmp_path):
        """The emitted retry pins the original service override and flags."""
        marker = self._marker(tmp_path)
        marker.parent.mkdir(parents=True)
        marker.write_text(
            json.dumps(
                {
                    "submitted_at": "2026-12-19T00:00:00+00:00",
                    "service": "myapp",
                    "project_id": "project-id",
                    "environment_id": "environment-id",
                    "service_id": "service-id",
                    "retry_args": [
                        "--project-name",
                        "myapp",
                        "--acknowledge-contract-vintage",
                    ],
                }
            ),
            encoding="utf-8",
        )
        with pytest.raises(click.ClickException) as exc_info:
            _deploy_service_config._refuse_unreconciled_deploy_submission(tmp_path)
        message = exc_info.value.format_message()
        assert (
            "re-run 'quickscale deploy railway --project-name myapp "
            "--acknowledge-contract-vintage'" in message
        )
        # Marker presence after a reported acknowledgement still refuses,
        # but never claims the acknowledgement was lost.
        assert "is unreconciled" in message
        assert "never acknowledged" not in message
        assert "cannot prove whether the earlier command completed" in message
        assert "future deploys can proceed" in message

    def test_malformed_record_shape_never_guesses_a_retry(self, tmp_path):
        """An incomplete record refuses closed without inventing options."""
        marker = self._marker(tmp_path)
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps({"service": "myapp"}), encoding="utf-8")
        with pytest.raises(click.ClickException) as exc_info:
            _deploy_service_config._refuse_unreconciled_deploy_submission(tmp_path)
        message = exc_info.value.format_message()
        assert "unreadable" in message
        assert "future deploys can proceed" in message
        assert "--project-name" not in message

    def test_truncated_retry_args_never_render_a_command(self, tmp_path):
        """A retry list missing its service operand is malformed evidence."""
        marker = self._marker(tmp_path)
        marker.parent.mkdir(parents=True)
        marker.write_text(
            json.dumps(
                {
                    "submitted_at": "2026-12-19T00:00:00+00:00",
                    "service": "myapp",
                    "project_id": "project-id",
                    "environment_id": "environment-id",
                    "service_id": "service-id",
                    "retry_args": ["--project-name"],
                }
            ),
            encoding="utf-8",
        )
        with pytest.raises(click.ClickException) as exc_info:
            _deploy_service_config._refuse_unreconciled_deploy_submission(tmp_path)
        message = exc_info.value.format_message()
        assert "unreadable" in message
        assert "--project-name" not in message

    def test_unsupported_retry_suffix_is_malformed(self, tmp_path):
        """A suffix the writer cannot emit never renders an exact retry."""
        marker = self._marker(tmp_path)
        marker.parent.mkdir(parents=True)
        marker.write_text(
            json.dumps(
                {
                    "submitted_at": "2026-12-19T00:00:00+00:00",
                    "service": "myapp",
                    "project_id": "project-id",
                    "environment_id": "environment-id",
                    "service_id": "service-id",
                    "retry_args": ["--project-name", "myapp", "--help"],
                }
            ),
            encoding="utf-8",
        )
        with pytest.raises(click.ClickException) as exc_info:
            _deploy_service_config._refuse_unreconciled_deploy_submission(tmp_path)
        message = exc_info.value.format_message()
        assert "unreadable" in message
        assert "--help" not in message

    def test_cleanup_failure_refusal_infers_no_completion(self, tmp_path, capsys):
        """A failed clear leaves a refusal that claims no completion state."""
        marker = self._marker(tmp_path)
        marker.parent.mkdir(parents=True)
        marker.write_text(
            json.dumps(
                {
                    "submitted_at": "2026-12-19T00:00:00+00:00",
                    "service": "myapp",
                    "project_id": "project-id",
                    "environment_id": "environment-id",
                    "service_id": "service-id",
                    "retry_args": ["--project-name", "myapp"],
                }
            ),
            encoding="utf-8",
        )
        with patch.object(Path, "unlink", side_effect=PermissionError("denied")):
            _deploy_service_config._clear_deploy_submission(tmp_path)
        assert marker.exists()
        assert "Could not remove" in capsys.readouterr().err
        with pytest.raises(click.ClickException) as exc_info:
            _deploy_service_config._refuse_unreconciled_deploy_submission(tmp_path)
        message = exc_info.value.format_message()
        assert "cannot prove whether the earlier command completed" in message
        assert "did not complete" not in message


# ============================================================================
# _verify_deployment_step
# ============================================================================


class TestVerifyDeploymentStep:
    """Tests for _verify_deployment_step"""

    @patch("quickscale_cli.utils._railway_project.get_railway_variables")
    def test_all_vars_set(self, mock_vars):
        """Test all variables set"""
        mock_vars.return_value = {
            "DATABASE_URL": "postgres://...",
            "SECRET_KEY": "secret",
            "DEBUG": "False",
            "DJANGO_SETTINGS_MODULE": "myapp.settings.production",
            "ALLOWED_HOSTS": "myapp.up.railway.app",
        }
        _verify_deployment_step("myapp")

    @patch("quickscale_cli.utils._railway_project.get_railway_variables")
    def test_missing_vars(self, mock_vars):
        """Test with missing variables"""
        mock_vars.return_value = {"DEBUG": "False"}
        _verify_deployment_step("myapp")

    @patch("quickscale_cli.utils._railway_project.get_railway_variables")
    def test_no_vars(self, mock_vars):
        """Test when vars can't be retrieved"""
        mock_vars.return_value = None
        with pytest.raises(click.ClickException, match="Unable to verify"):
            _verify_deployment_step("myapp")

    @patch("quickscale_cli.utils._railway_project.get_railway_variables")
    def test_long_value_truncated(self, mock_vars):
        """Test long variable values are truncated"""
        mock_vars.return_value = {
            "ALLOWED_HOSTS": "a" * 100,
        }
        _verify_deployment_step("myapp")

    @patch("quickscale_cli.utils._railway_project.get_railway_variables")
    def test_unparsable_text_output_exits_nonzero(self, mock_vars):
        """Test that text-fallback ValueError causes non-zero exit.

        Non-empty unparsable text output surfaces as a hard
        failure at the deploy caller seam, not a warning.
        """
        mock_vars.side_effect = ValueError(
            "Railway CLI returned success with non-empty output but no "
            "KEY=VALUE pairs could be parsed."
        )
        with pytest.raises(click.ClickException, match="no KEY=VALUE pairs"):
            _verify_deployment_step("myapp")


class TestExistingServiceVariables:
    """Tests for fail-hard reads of live Railway configuration."""

    @patch("quickscale_cli.utils._railway_project.get_railway_variables")
    def test_none_result_fails(self, mock_vars):
        mock_vars.return_value = None
        with pytest.raises(click.ClickException, match="Unable to read"):
            _existing_service_variables("myapp")

    @patch("quickscale_cli.utils._railway_project.get_railway_variables")
    def test_exception_fails(self, mock_vars):
        mock_vars.side_effect = RuntimeError("temporary failure")
        with pytest.raises(click.ClickException, match="temporary failure"):
            _existing_service_variables("myapp")

    @patch("quickscale_cli.utils._railway_project.get_railway_variables")
    def test_empty_mapping_is_valid_first_deploy_state(self, mock_vars):
        mock_vars.return_value = {}
        assert _existing_service_variables("myapp") == {}


# ============================================================================
# _display_summary / _link_database_step / _generate_domain_step / _configure_env_vars_step
# ============================================================================


class TestRemainingHelpers:
    """Tests for remaining deployment helper functions"""

    def test_display_summary_with_domain(self):
        """Display summary with domain"""
        _display_summary("myapp", "https://myapp.up.railway.app", True, "Postgres")

    def test_display_summary_uses_selected_database_name(self, capsys):
        """Manual recovery guidance uses the selected custom database name."""
        _display_summary("myapp", None, False, "primary-db")
        output = capsys.readouterr().out
        assert "${{primary-db.DATABASE_URL}}" in output
        assert "${{Postgres.DATABASE_URL}}" not in output

    @pytest.mark.parametrize(
        ("domain_url", "database_linked"),
        [
            ("https://myapp.up.railway.app", True),
            ("https://myapp.up.railway.app", False),
            (None, True),
            (None, False),
        ],
    )
    def test_display_summary_bullets_follow_their_own_results(
        self, domain_url, database_linked, capsys
    ):
        """Each optional bullet renders only from its own returned result."""
        _display_summary("myapp", domain_url, database_linked, "Postgres")
        output = capsys.readouterr().out
        if domain_url:
            assert "• Public domain generated" in output
            assert "Public domain not confirmed" not in output
            assert f"🌐 URL: {domain_url}" in output
            assert "<custom-hostname>" in output
        else:
            assert "• Public domain generated" not in output
            assert "• Public domain not confirmed (manual action required)" in output
            assert "domain-list command above" in output
            assert "railway domain" not in output
            assert "🌐 URL: Not confirmed" in output
            assert "railway logs --latest --service myapp" in output
            assert "railway status" not in output
            assert "<custom-hostname>" not in output
        if database_linked:
            assert "• DATABASE_URL linked" in output
            assert "DATABASE_URL not linked" not in output
        else:
            assert "• DATABASE_URL linked" not in output
            assert "• DATABASE_URL not linked (manual action required)" in output

    def test_display_summary_log_commands_use_the_proved_target(self, capsys):
        """Every summary log lookup binds to the proved project and service."""
        link = RailwayLink(
            project_id="project-id",
            environment_id="environment-id",
            environment_name="production",
            environment_is_fork=False,
            service_id="service-id",
            service_name="myapp",
        )
        _display_summary("myapp", None, True, "Postgres", link=link)
        output = capsys.readouterr().out
        assert (
            "railway logs --latest --project project-id --environment "
            "environment-id --service service-id" in output
        )
        # The summary repeats no domain-creation command.
        assert "railway domain --project" not in output

    @patch("quickscale_cli.utils._railway_project.generate_railway_domain")
    def test_no_domain_transcript_has_one_list_first_path(self, mock_gen, capsys):
        """The full no-domain transcript lists first, on the proved target."""
        mock_gen.return_value = None
        link = RailwayLink(
            project_id="project-id",
            environment_id="environment-id",
            environment_name="production",
            environment_is_fork=False,
            service_id="service-id",
            service_name="myapp",
        )
        selector = (
            "--project project-id --environment environment-id --service service-id"
        )
        _generate_domain_step("myapp", target_selector=selector)
        _display_summary("myapp", None, False, "Postgres", link=link)
        output = capsys.readouterr().out

        assert f"railway domain list {selector}" in output
        assert output.count("railway domain list") == 1
        # Exactly one creation instruction in the whole transcript,
        # after the single list-first lookup.
        assert output.count(f"railway domain {selector}") == 1
        assert output.index("railway domain list") < output.index(
            f"generate manually: railway domain {selector}"
        )
        assert f"railway logs --latest {selector}" in output
        assert output.index("Verify this submission is the latest") < output.index(
            "railway logs --latest"
        )
        assert "railway status" not in output
        assert "<custom-hostname>" not in output

    @patch("quickscale_cli.utils._railway_project.link_database_to_service")
    def test_link_database_success(self, mock_link):
        """Test successful database link"""
        mock_link.return_value = (True, "Linked")
        _link_database_step("myapp", "Postgres")
        assert mock_link.call_args.args == ("myapp", "Postgres")

    @patch("quickscale_cli.utils._railway_project.link_database_to_service")
    def test_link_database_failure_command_skips_deploys(self, mock_link, capsys):
        """The manual recovery command must not start a deployment."""
        mock_link.return_value = (False, "failed")

        assert (
            _link_database_step(
                "myapp",
                "Postgres",
                project_id="project-id",
                environment_id="environment-id",
                service_id="service-id",
            )
            is False
        )

        output = capsys.readouterr().out
        assert (
            "railway variable set 'DATABASE_URL=${{Postgres.DATABASE_URL}}' "
            "--project project-id --environment environment-id "
            "--service service-id --skip-deploys" in output
        )
        assert "--project-name myapp" in output
        assert "dashboard" not in output.lower()

    @patch("quickscale_cli.utils._railway_project.link_database_to_service")
    def test_link_database_failure(self, mock_link):
        """Test failed database link"""
        mock_link.return_value = (False, "Failed")
        _link_database_step("myapp", "primary-db")
        assert mock_link.call_args.args == ("myapp", "primary-db")

    @patch("quickscale_cli.utils._railway_project.generate_railway_domain")
    def test_generate_domain_success(self, mock_gen):
        """Test successful domain generation"""
        mock_gen.return_value = "https://myapp.up.railway.app"
        result = _generate_domain_step("myapp")
        assert result is not None

    @patch("quickscale_cli.utils._railway_project.generate_railway_domain")
    def test_generate_domain_failure(self, mock_gen, capsys):
        """Domain failure guidance binds to the service, never bare."""
        mock_gen.return_value = None
        result = _generate_domain_step("myapp")
        assert result is None
        output = capsys.readouterr().out
        assert "railway domain list --service myapp" in output
        assert (
            "Only if no domain is listed, generate manually: "
            "railway domain --service myapp" in output
        )
        assert "ALLOWED_HOSTS --stdin --service myapp --skip-deploys" in output

    @patch("quickscale_cli.utils._railway_project.generate_railway_domain")
    def test_generate_domain_failure_uses_the_proved_target(self, mock_gen, capsys):
        """Domain follow-up writes bind to the proved target IDs."""
        mock_gen.return_value = None
        result = _generate_domain_step(
            "myapp",
            target_selector=(
                "--project project-id --environment environment-id --service service-id"
            ),
        )
        assert result is None
        output = capsys.readouterr().out
        assert (
            "railway domain list --project project-id --environment "
            "environment-id --service service-id" in output
        )
        assert (
            "Only if no domain is listed, generate manually: railway domain "
            "--project project-id" in output
        )

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_success(self, mock_secret, mock_batch):
        """Test successful env var configuration"""
        mock_secret.return_value = "secret-key"
        mock_batch.return_value = (True, [])
        _configure_env_vars_step("myapp", "myapp.up.railway.app", existing_vars={})
        mock_secret.assert_called_once_with()

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_failure(self, mock_secret, mock_batch):
        """Test env var configuration with failures hard-stops."""
        mock_secret.return_value = "secret-key"
        mock_batch.return_value = (False, ["SECRET_KEY"])
        with pytest.raises(SystemExit):
            _configure_env_vars_step("myapp", None, existing_vars={})

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_no_domain(self, mock_secret, mock_batch):
        """Test env var config without domain"""
        mock_secret.return_value = "secret-key"
        mock_batch.return_value = (True, [])
        _configure_env_vars_step("myapp", None, existing_vars={})

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_hyphenated_service_name(self, mock_secret, mock_batch):
        """Without project state, a hyphenated service name is the last resort."""
        mock_secret.return_value = "secret-key"
        mock_batch.return_value = (True, [])

        _configure_env_vars_step("bap-web", None, existing_vars={})

        batch_vars = mock_batch.call_args[0][0]
        assert batch_vars["DJANGO_SETTINGS_MODULE"] == "bap_web.settings.production"
        assert mock_batch.call_args[1]["service"] == "bap-web"

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_prefers_state_package_over_service_name(
        self, mock_secret, mock_batch
    ):
        """The settings module comes from project state, not the service name."""
        mock_secret.return_value = "secret-key"
        mock_batch.return_value = (True, [])

        _configure_env_vars_step(
            "bap-web",
            None,
            existing_vars={},
            settings_package="bap_web_next",
        )

        batch_vars = mock_batch.call_args[0][0]
        assert (
            batch_vars["DJANGO_SETTINGS_MODULE"] == "bap_web_next.settings.production"
        )

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_preserves_existing_settings_module(
        self, mock_secret, mock_batch
    ):
        """A manually corrected settings module is never overwritten."""
        mock_secret.return_value = "secret-key"
        mock_batch.return_value = (True, [])

        _configure_env_vars_step(
            "myapp",
            None,
            existing_vars={"DJANGO_SETTINGS_MODULE": "custom.settings.production"},
            settings_package="myapp",
        )

        batch_vars = mock_batch.call_args[0][0]
        assert batch_vars["DJANGO_SETTINGS_MODULE"] == "custom.settings.production"

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_percent_encodes_runtime_password(
        self, mock_secret, mock_batch
    ):
        """An operator password with URL metacharacters keeps the URL valid."""
        mock_secret.return_value = "secret-key"
        mock_batch.return_value = (True, [])

        _configure_env_vars_step(
            "myapp",
            None,
            "Postgres",
            {"QS_RUNTIME_DB_PASSWORD": "p@ss:/w%rd#"},
        )

        batch_vars = mock_batch.call_args[0][0]
        assert batch_vars["QS_RUNTIME_DB_PASSWORD"] == "p@ss:/w%rd#"
        url = batch_vars["QS_RUNTIME_DB_URL"]
        assert f"postgresql://{QS_RUNTIME_DB_ROLE}:p%40ss%3A%2Fw%25rd%23@" in url
        assert "p@ss" not in url

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_sets_runtime_role(
        self, mock_secret, mock_batch, capsys
    ):
        """The deploy provisions the runtime role inputs predeploy.sh consumes."""
        mock_secret.return_value = "secret-key"
        mock_batch.return_value = (True, [])

        _configure_env_vars_step("myapp", None, "PostgreSQL", {})

        batch_vars = mock_batch.call_args[0][0]
        password = batch_vars["QS_RUNTIME_DB_PASSWORD"]
        assert batch_vars["QS_RUNTIME_DB_ROLE"] == QS_RUNTIME_DB_ROLE
        assert len(password) == 48 and all(c in "0123456789abcdef" for c in password)
        assert batch_vars["QS_RUNTIME_DB_URL"] == (
            f"postgresql://{QS_RUNTIME_DB_ROLE}:{password}"
            "@${{PostgreSQL.PGHOST}}:${{PostgreSQL.PGPORT}}/${{PostgreSQL.PGDATABASE}}"
        )
        assert password not in capsys.readouterr().out

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_reuses_secret_key(self, mock_secret, mock_batch):
        """A re-deploy keeps sessions and signed values valid."""
        mock_batch.return_value = (True, [])

        _configure_env_vars_step(
            "myapp", None, "Postgres", {"SECRET_KEY": "existing-secret"}
        )

        assert mock_batch.call_args[0][0]["SECRET_KEY"] == "existing-secret"
        mock_secret.assert_not_called()

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_reuses_runtime_password(self, mock_secret, mock_batch):
        """A re-deploy keeps the password the running container authenticates with."""
        mock_secret.return_value = "secret-key"
        mock_batch.return_value = (True, [])

        _configure_env_vars_step(
            "myapp", None, "Postgres", {"QS_RUNTIME_DB_PASSWORD": "f" * 48}
        )

        batch_vars = mock_batch.call_args[0][0]
        assert batch_vars["QS_RUNTIME_DB_PASSWORD"] == "f" * 48
        assert f"{QS_RUNTIME_DB_ROLE}:{'f' * 48}@" in batch_vars["QS_RUNTIME_DB_URL"]

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_leaves_operator_managed_url(
        self, mock_secret, mock_batch
    ):
        """A hand-set QS_RUNTIME_DB_URL without the CLI password is not overwritten."""
        mock_secret.return_value = "secret-key"
        mock_batch.return_value = (True, [])

        _configure_env_vars_step(
            "myapp", None, "Postgres", {"QS_RUNTIME_DB_URL": "postgresql://mine"}
        )

        batch_vars = mock_batch.call_args[0][0]
        assert not {
            "QS_RUNTIME_DB_ROLE",
            "QS_RUNTIME_DB_PASSWORD",
            "QS_RUNTIME_DB_URL",
        } & set(batch_vars)

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_refuses_unmigrated_legacy_runtime_variables(
        self, mock_secret, mock_batch
    ):
        """An old-only runtime-role environment is refused, never rotated."""
        mock_secret.return_value = "secret-key"

        with pytest.raises(click.ClickException, match="retired runtime-role"):
            _configure_env_vars_step(
                "myapp",
                None,
                "Postgres",
                {
                    "RUNTIME_DATABASE_URL": "postgresql://old",
                    "RUNTIME_DB_ROLE": "quickscale_runtime",
                    "RUNTIME_DB_PASSWORD": "old-password",
                },
            )

        mock_batch.assert_not_called()

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_refuses_retired_beside_replacement_with_gate(
        self, mock_secret, mock_batch
    ):
        """A retired name beside its replacement refuses with the removal gate."""
        with pytest.raises(
            click.ClickException,
            match="STOP before deleting retired Railway variables",
        ):
            _configure_env_vars_step(
                "myapp",
                None,
                "Postgres",
                {
                    "QS_RUNTIME_DB_URL": "postgresql://new",
                    "RUNTIME_DATABASE_URL": "postgresql://old",
                },
            )

        mock_batch.assert_not_called()

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_refuses_sealed_settings_module(
        self, mock_secret, mock_batch
    ):
        """A sealed settings module cannot be preserved, so nothing writes."""
        mock_secret.return_value = "secret-key"
        with pytest.raises(click.ClickException, match="sealed"):
            _configure_env_vars_step(
                "myapp", None, "Postgres", {"DJANGO_SETTINGS_MODULE": None}
            )
        mock_batch.assert_not_called()

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_refuses_sealed_secret_key(
        self, mock_secret, mock_batch
    ):
        """A sealed secret is never silently replaced by a generated one."""
        mock_secret.return_value = "secret-key"
        with pytest.raises(click.ClickException, match="SECRET_KEY is set.*sealed"):
            _configure_env_vars_step("myapp", None, "Postgres", {"SECRET_KEY": None})
        mock_batch.assert_not_called()
        mock_secret.assert_not_called()

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_refuses_sealed_runtime_password(
        self, mock_secret, mock_batch
    ):
        """A sealed runtime password is never rotated underneath the live role."""
        mock_secret.return_value = "secret-key"
        with pytest.raises(
            click.ClickException, match="QS_RUNTIME_DB_PASSWORD.*sealed"
        ):
            _configure_env_vars_step(
                "myapp", None, "Postgres", {"QS_RUNTIME_DB_PASSWORD": None}
            )
        mock_batch.assert_not_called()

    @patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
    @patch("quickscale_cli.utils._railway_project.generate_django_secret_key")
    def test_configure_env_vars_refuses_sealed_runtime_url(
        self, mock_secret, mock_batch
    ):
        """A sealed runtime URL is never overwritten by the derived one."""
        mock_secret.return_value = "secret-key"
        with pytest.raises(click.ClickException, match="QS_RUNTIME_DB_URL.*sealed"):
            _configure_env_vars_step(
                "myapp",
                None,
                "Postgres",
                {
                    "QS_RUNTIME_DB_URL": None,
                    "QS_RUNTIME_DB_PASSWORD": "f" * 48,
                },
            )
        mock_batch.assert_not_called()

    @patch("quickscale_cli.utils._railway_project.get_railway_variables")
    def test_verify_deployment_counts_sealed_values_as_present(self, mock_vars, capsys):
        """Sealed required values prove presence on the service."""
        mock_vars.return_value = {
            "DATABASE_URL": None,
            "SECRET_KEY": None,
            "DEBUG": None,
            "DJANGO_SETTINGS_MODULE": None,
            "ALLOWED_HOSTS": None,
        }
        assert _verify_deployment_step("myapp") is True
        output = capsys.readouterr().out
        assert "Environment variables verified" in output
        assert "DEBUG=<sealed>" in output

    def test_bootability_refusal_retry_preserves_the_acknowledge_flag(self):
        """The bootability refusal's retry carries the invocation's adoption flag."""
        link = SimpleNamespace(
            project_id="project-id",
            environment_id="environment-id",
            service_id="service-id",
        )
        with pytest.raises(click.ClickException) as exc_info:
            _deploy_service_config._refuse_unbootable_service_configuration(
                "myapp",
                {"analytics": {}},
                {},
                link=link,
                retry_flags=" --acknowledge-contract-vintage",
            )

        assert (
            "quickscale deploy railway --project-name myapp "
            "--acknowledge-contract-vintage" in exc_info.value.format_message()
        )


class TestFacadePatchTargets:
    """The facade keeps patch targets effective across the split modules."""

    def test_patched_variables_reader_flows_through_existing_service_variables(
        self,
    ) -> None:
        """Patching the facade variables reader reaches the service reader."""
        with patch.object(
            _railway_project,
            "get_railway_variables",
            return_value={"A": "1"},
        ) as getter:
            variables = _deploy_service_config._existing_service_variables("svc")

        getter.assert_called_once_with("svc")
        assert variables == {"A": "1"}

    def test_patched_runner_flows_through_service_listing(self) -> None:
        """Patching the facade runner reaches the Railway service listing."""
        completed = Mock(returncode=0, stdout="[]")
        with patch.object(
            _railway_cli, "run_railway_command", return_value=completed
        ) as runner:
            assert _deploy_steps._list_railway_services() == []

        runner.assert_called_once_with(["service", "list", "--json"], timeout=30)

    def test_patched_batch_setter_flows_through_env_config(self) -> None:
        """Patching the facade batch setter reaches environment configuration."""
        with patch.object(
            _railway_cli,
            "set_railway_variables_batch",
            return_value=(True, []),
        ) as setter:
            _deploy_service_config._configure_env_vars_step(
                "svc", None, existing_vars={}
            )

        setter.assert_called_once()
        env_vars = setter.call_args.args[0]
        assert env_vars["DEBUG"] == "False"


class TestApplyServiceSettingsStep:
    """Tests for _apply_service_settings_step (Railway IaC plan/apply)."""

    _LINK = RailwayLink(
        project_id="project-id",
        environment_id="environment-id",
        environment_name="production",
        environment_is_fork=False,
        service_id="service-id",
        service_name="myapp",
    )

    @staticmethod
    def _structured_plan(changes, diagnostics=()) -> str:
        return json.dumps(
            {
                "ok": True,
                "diagnostics": list(diagnostics),
                "changeSet": {"changes": changes},
            }
        )

    @staticmethod
    def _safe_update() -> dict:
        return {
            "kind": "resource.update",
            "severity": "safe",
            "summary": "Update service myapp",
            "details": ['deploy.startCommand ("./old-start.sh" \u2192 "./start.sh")'],
        }

    def _run_step(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        plan_output: str,
        *,
        with_iac_file: bool = True,
        declared_name: str = "myapp",
        readback_start: str = "./start.sh",
        retry_flags: str = "",
        readback_unreadable: bool = False,
    ) -> tuple[object, Mock, Mock]:
        """Run the step with the link proof and config runner faked."""
        if with_iac_file:
            iac_dir = tmp_path / ".railway"
            iac_dir.mkdir(parents=True)
            (iac_dir / "railway.py").write_text(
                f'service("{declared_name}", start="./start.sh")\n',
                encoding="utf-8",
            )
            # A TypeScript authoring file beside the Python one must never
            # be selected implicitly: the step passes --file explicitly.
            (iac_dir / "railway.ts").write_text(
                "export default {};\n", encoding="utf-8"
            )
        monkeypatch.chdir(tmp_path)

        calls: list[list[str]] = []
        selector = [
            "--file",
            str(tmp_path / ".railway" / "railway.py"),
            "--environment",
            "environment-id",
        ]

        def fake_run(args, timeout=60, **kwargs):
            calls.append(list(args))
            if args == ["config", "plan", "--json", *selector]:
                return Mock(returncode=0, stdout=plan_output, stderr="")
            if args == ["config", "apply", "--yes", *selector]:
                return Mock(returncode=0, stdout="Applied.", stderr="")
            if args[0] == "api":
                if readback_unreadable:
                    return Mock(returncode=1, stdout="", stderr="readback unavailable")
                instance = {
                    "id": "instance-id",
                    "serviceId": "service-id",
                    "environmentId": "environment-id",
                    "serviceName": "myapp",
                    "startCommand": readback_start,
                    "preDeployCommand": ["./predeploy.sh"],
                    "healthcheckPath": "/ready/",
                    "healthcheckTimeout": 100,
                    "healthcheckType": "HTTP",
                    "restartPolicyType": "ON_FAILURE",
                    "restartPolicyMaxRetries": 10,
                    "railwayConfigFile": None,
                    "builder": "RAILPACK",
                    "dockerfilePath": None,
                }
                return Mock(
                    returncode=0,
                    stdout=json.dumps({"data": {"serviceInstance": instance}}),
                    stderr="",
                )
            raise AssertionError(f"unexpected Railway command: {args}")

        from quickscale_core.manifest import RailwayServiceSettings

        contract_settings = RailwayServiceSettings(
            start_command="./start.sh",
            pre_deploy_command=("./predeploy.sh",),
            healthcheck_path="/ready/",
            healthcheck_timeout=100,
            restart_policy_type="ON_FAILURE",
            restart_policy_max_retries=10,
        )
        verify = Mock()
        with (
            patch.object(
                _deploy_railway_plan,
                "load_project_contract_vintage",
                return_value=Mock(railway=contract_settings),
            ),
            patch.object(
                _deploy_service_config._railway_api,
                "resolve_railway_link",
                return_value=self._LINK,
            ),
            patch.object(
                _deploy_service_config._railway_cli,
                "run_railway_command",
                side_effect=fake_run,
            ),
        ):
            result = _deploy_service_config._apply_service_settings_step(
                "myapp", verify=verify, retry_flags=retry_flags
            )
        return result, calls, verify

    def test_applies_the_safe_plan_and_returns_the_link(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
    ) -> None:
        plan = self._structured_plan([self._safe_update()])
        link, calls, verify = self._run_step(tmp_path, monkeypatch, plan)

        selector = [
            "--file",
            str(tmp_path / ".railway" / "railway.py"),
            "--environment",
            "environment-id",
        ]
        assert link is self._LINK
        assert calls[:2] == [
            ["config", "plan", "--json", *selector],
            ["config", "apply", "--yes", *selector],
        ]
        assert calls[2][:2] == ["api", "--variables"]
        assert verify.call_count >= 2
        output = capsys.readouterr().out
        assert "Plan: 0 to add, 1 to change, 0 to destroy" in output
        assert "applied and verified from .railway/railway.py" in output
        # The readback evidence is printed separately from plan/apply output so
        # an operator can record the observed live settings for the proved IDs.
        assert "Project: project-id" in output
        assert (
            "Verified live settings on the proved project/environment/service:"
            in output
        )
        assert "startCommand='./start.sh'" in output
        assert "preDeployCommand=['./predeploy.sh']" in output
        assert "healthcheckPath='/ready/'" in output
        assert "healthcheckTimeout=100" in output
        assert "restartPolicyType='ON_FAILURE'" in output
        assert "restartPolicyMaxRetries=10" in output
        assert "healthcheckType='HTTP'" in output
        assert "railwayConfigFile=None" in output

    def test_up_to_date_plan_still_applies(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        link, calls, _verify = self._run_step(
            tmp_path,
            monkeypatch,
            self._structured_plan([]),
        )

        selector = [
            "--file",
            str(tmp_path / ".railway" / "railway.py"),
            "--environment",
            "environment-id",
        ]
        assert link is self._LINK
        assert calls[:2] == [
            ["config", "plan", "--json", *selector],
            ["config", "apply", "--yes", *selector],
        ]
        assert calls[2][:2] == ["api", "--variables"]

    def test_refuses_a_declared_service_mismatch_before_any_config_run(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        with pytest.raises(click.ClickException, match="declares the service"):
            self._run_step(
                tmp_path,
                monkeypatch,
                self._structured_plan([]),
                declared_name="other-app",
            )

    def test_refuses_a_case_only_service_mismatch(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        with pytest.raises(click.ClickException, match="declares the service"):
            self._run_step(
                tmp_path,
                monkeypatch,
                self._structured_plan([]),
                declared_name="MyApp",
            )

    def test_refuses_a_plan_deleting_an_undeclared_variable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plan = self._structured_plan(
            [
                {
                    "kind": "variable.delete",
                    "severity": "destructive",
                    "summary": "Delete variable myapp.SECRET_KEY",
                    "details": [],
                }
            ]
        )
        with pytest.raises(click.ClickException, match="would delete") as exc_info:
            self._run_step(tmp_path, monkeypatch, plan)

        assert (
            "quickscale deploy railway --project-name myapp"
            in exc_info.value.format_message()
        )

    def test_refuses_a_plan_with_a_destroy_count(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plan = self._structured_plan(
            [
                {
                    "kind": "resource.delete",
                    "severity": "destructive",
                    "summary": "Delete service other-a",
                    "details": [],
                },
                {
                    "kind": "resource.delete",
                    "severity": "destructive",
                    "summary": "Delete service other-b",
                    "details": [],
                },
            ]
        )
        with pytest.raises(click.ClickException, match="would destroy 2"):
            self._run_step(tmp_path, monkeypatch, plan)

    def test_refuses_an_unrecognised_plan_output(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        with pytest.raises(click.ClickException, match="cannot prove safe"):
            self._run_step(tmp_path, monkeypatch, "some other output\n")

    def test_refuses_when_readback_shows_settings_not_live(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A staged apply exits 0; the live readback still shows old values."""
        with pytest.raises(click.ClickException, match="staged a patch") as exc_info:
            self._run_step(
                tmp_path,
                monkeypatch,
                self._structured_plan([self._safe_update()]),
                readback_start="./old-start.sh",
                retry_flags=" --acknowledge-contract-vintage",
            )

        assert (
            "quickscale deploy railway --project-name myapp "
            "--acknowledge-contract-vintage" in exc_info.value.format_message()
        )

    def test_unreadable_readback_retry_preserves_the_acknowledge_flag(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An unreadable readback prints the flag-preserving retry too."""
        with pytest.raises(click.ClickException, match="Unable to verify") as exc_info:
            self._run_step(
                tmp_path,
                monkeypatch,
                self._structured_plan([self._safe_update()]),
                retry_flags=" --acknowledge-contract-vintage",
                readback_unreadable=True,
            )

        assert (
            "quickscale deploy railway --project-name myapp "
            "--acknowledge-contract-vintage" in exc_info.value.format_message()
        )

    def test_volume_preservation_warning_is_not_a_deletion(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plan = self._structured_plan(
            [self._safe_update()],
            diagnostics=[
                {
                    "severity": "warning",
                    "path": "resources.service.myapp.volumeAttachments",
                    "message": "Volume data exists on Railway but is not declared in the config. Volumes are never deleted by config apply; delete it from the dashboard if that is intended.",
                }
            ],
        )
        link, _calls, _verify = self._run_step(tmp_path, monkeypatch, plan)

        assert link is self._LINK

    def test_refuses_a_plan_clearing_the_service_source(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A GitHub-backed service keeps its source: clearing it refuses.

        The generated file declares no ``source``, so Railway diffs a live
        GitHub source against null as a safe update.  That change is
        outside the contract's settings and must refuse before apply.
        """
        plan = self._structured_plan(
            [
                {
                    "kind": "resource.update",
                    "severity": "safe",
                    "summary": "Update myapp source.repo, source.type",
                    "details": [
                        'source.repo ("owner/repo" \u2192 null)',
                        'source.type ("github" \u2192 null)',
                    ],
                }
            ]
        )
        with pytest.raises(
            click.ClickException, match="outside the project contract"
        ) as exc_info:
            self._run_step(
                tmp_path,
                monkeypatch,
                plan,
                retry_flags=" --acknowledge-contract-vintage",
            )

        assert "source.repo" in exc_info.value.format_message()
        assert "Detach the GitHub source" in exc_info.value.format_message()
        assert (
            "quickscale deploy railway --project-name myapp "
            "--acknowledge-contract-vintage" in exc_info.value.format_message()
        )

    def test_safe_update_for_a_remove_named_service_passes(self) -> None:
        """Resource names containing deletion words are not deletions."""
        plan = self._structured_plan(
            [
                {
                    "kind": "resource.update",
                    "severity": "safe",
                    "summary": "Update remove-service deploy",
                    "details": [
                        'deploy.startCommand ("./old-start.sh" \u2192 "./start.sh")'
                    ],
                }
            ]
        )

        lines = _deploy_service_config._render_and_refuse_railway_plan(
            plan, "remove-service"
        )

        assert "Plan: 0 to add, 1 to change, 0 to destroy" in lines
        assert any("Update remove-service deploy" in line for line in lines)

    def test_missing_iac_file_refuses_before_any_config_run(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        with pytest.raises(click.ClickException, match="missing"):
            self._run_step(tmp_path, monkeypatch, "unused\n", with_iac_file=False)
