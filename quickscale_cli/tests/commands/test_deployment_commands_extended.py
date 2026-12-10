"""Extended tests for deployment_commands.py - covering missing helper functions."""

from pathlib import Path
from unittest.mock import Mock, patch
import quickscale_cli.utils._railway_project as _railway_project
import quickscale_cli.utils._railway_cli as _railway_cli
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

    @patch("quickscale_cli.utils._railway_cli.deploy_railway_service")
    def test_success(self, mock_deploy):
        """Test successful deployment passes the verified IDs."""
        mock_deploy.return_value = Mock(returncode=0, stderr="")
        _deploy_app_step("myapp", self._link())

        kwargs = mock_deploy.call_args.kwargs
        assert kwargs["service_name"] == "myapp"
        assert kwargs["project_id"] == "project-id"
        assert kwargs["environment_id"] == "environment-id"
        assert kwargs["service_id"] == "service-id"

    @patch("quickscale_cli.utils._railway_cli.deploy_railway_service")
    def test_failure(self, mock_deploy):
        """Test deployment failure"""
        mock_deploy.return_value = Mock(returncode=1, stderr="build failed")
        with pytest.raises(SystemExit):
            _deploy_app_step("myapp", self._link())

    @patch("quickscale_cli.utils._railway_cli.deploy_railway_service")
    def test_timeout(self, mock_deploy):
        """Test deployment timeout"""
        mock_deploy.side_effect = TimeoutError("timeout")
        _deploy_app_step("myapp", self._link())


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

    @patch("quickscale_cli.utils._railway_project.link_database_to_service")
    def test_link_database_success(self, mock_link):
        """Test successful database link"""
        mock_link.return_value = (True, "Linked")
        _link_database_step("myapp", "Postgres")
        assert mock_link.call_args.args == ("myapp", "Postgres")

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
    def test_generate_domain_failure(self, mock_gen):
        """Test domain generation failure"""
        mock_gen.return_value = None
        result = _generate_domain_step("myapp")
        assert result is None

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
    """Tests for _apply_service_settings_step"""

    @patch(
        "quickscale_cli.commands._deploy_service_config._railway_api.ensure_service_instance_settings"
    )
    @patch(
        "quickscale_cli.commands._deploy_service_config._railway_api.resolve_railway_link"
    )
    @patch(
        "quickscale_cli.commands._deploy_service_config.load_project_contract_vintage"
    )
    def test_prints_the_build_readback(
        self, mock_load, mock_resolve, mock_ensure, capsys
    ):
        """The operator sees the observed builder and Dockerfile path."""
        from quickscale_cli.utils._railway_api import ServiceInstanceSettings
        from quickscale_core.manifest import RailwayServiceSettings

        settings = RailwayServiceSettings(
            start_command="./start.sh",
            pre_deploy_command=("./predeploy.sh",),
            healthcheck_path="/ready/",
            healthcheck_timeout=100,
            restart_policy_type="ON_FAILURE",
            restart_policy_max_retries=10,
        )
        instance = ServiceInstanceSettings(
            service_instance_id="instance-id",
            service_id="service-id",
            environment_id="environment-id",
            service_name="myapp",
            start_command="./start.sh",
            pre_deploy_command=("./predeploy.sh",),
            healthcheck_path="/ready/",
            healthcheck_timeout=100,
            healthcheck_type="HTTP",
            restart_policy_type="ON_FAILURE",
            restart_policy_max_retries=10,
            railway_config_file=None,
            builder="RAILPACK",
            dockerfile_path=None,
        )
        from dataclasses import replace

        pre_clear = replace(instance, railway_config_file="old.toml")

        def _ensure(_link, _settings, *, announce_clear=None):
            if announce_clear is not None:
                announce_clear(pre_clear)
            return ("updated", instance)

        mock_load.return_value = Mock(railway=settings)
        mock_resolve.return_value = RailwayLink(
            project_id="project-id",
            environment_id="environment-id",
            environment_name="production",
            environment_is_fork=False,
            service_id="service-id",
            service_name="myapp",
        )
        mock_ensure.side_effect = _ensure

        with patch(
            "quickscale_cli.commands._deploy_service_config._interaction.confirm",
            return_value=True,
        ):
            _deploy_service_config._apply_service_settings_step("myapp")

        output = capsys.readouterr().out
        assert "builder=RAILPACK" in output
        assert "dockerfilePath=root Dockerfile detection" in output
        assert "Pre-clear evidence" in output
        assert "ConfigFile='old.toml'" in output
        assert "Instance=instance-id" in output
        assert "Final readback: Instance=instance-id" in output
        assert "ConfigFile=None" in output
        assert "startCommand='./start.sh'" in output
        assert "preDeployCommand=['./predeploy.sh']" in output
        assert "healthcheckPath='/ready/'" in output
        assert "restartPolicyType='ON_FAILURE'" in output
        assert "restartPolicyMaxRetries=10" in output

    @patch(
        "quickscale_cli.commands._deploy_service_config._interaction.confirm",
        return_value=False,
    )
    @patch(
        "quickscale_cli.commands._deploy_service_config._railway_api.resolve_railway_link",
        return_value=RailwayLink(
            project_id="project-id",
            environment_id="environment-id",
            environment_name="production",
            environment_is_fork=False,
            service_id="service-id",
            service_name="myapp",
        ),
    )
    def test_declining_the_clear_authorization_keeps_the_path(
        self, mock_resolve, mock_confirm
    ):
        """Withholding authorization leaves the Config File path unchanged."""
        instance = {
            "id": "instance-id",
            "serviceId": "service-id",
            "environmentId": "environment-id",
            "serviceName": "myapp",
            "startCommand": "./start.sh",
            "preDeployCommand": ["./predeploy.sh"],
            "healthcheckPath": "/ready/",
            "healthcheckTimeout": 100,
            "healthcheckType": "HTTP",
            "restartPolicyType": "ON_FAILURE",
            "restartPolicyMaxRetries": 10,
            "railwayConfigFile": "old.toml",
            "builder": "RAILPACK",
            "dockerfilePath": None,
        }
        mutations: list[dict[str, object]] = []

        def fake_api(query, variables, operation):
            if "query ServiceInstanceSettings" in query:
                return {"serviceInstance": dict(instance)}
            mutations.append(variables["input"])
            return {"serviceInstanceUpdate": True}

        with patch(
            "quickscale_cli.commands._deploy_service_config._railway_api._api_data",
            side_effect=fake_api,
        ):
            with pytest.raises(click.ClickException, match="not authorized"):
                _deploy_service_config._apply_service_settings_step("myapp")

        assert all("railwayConfigFile" not in mutation for mutation in mutations)
        assert instance["railwayConfigFile"] == "old.toml"
