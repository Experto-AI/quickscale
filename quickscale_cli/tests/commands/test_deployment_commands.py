"""Tests for deployment commands."""

import json
import re
import shlex
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import click
import pytest
from click.testing import CliRunner

from quickscale_cli.commands._deploy_service_config import _existing_service_variables
from quickscale_cli.commands.deployment_commands import (
    railway,
)
from quickscale_cli.utils._railway_api import RailwayLink
from quickscale_cli.utils._railway_project import get_railway_variables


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


def _isolated_project_path(name: str = "myapp") -> Path:
    """Return a unique project directory for one command run.

    Deploy holds ``<project>/.quickscale/state.lock`` for the whole command, so
    a shared fixture path would let concurrent xdist cases contend for the same
    lock and turn a green suite red.
    """
    project = Path(tempfile.mkdtemp(prefix="quickscale-deploy-")) / name
    project.mkdir()
    iac_dir = project / ".railway"
    iac_dir.mkdir()
    (iac_dir / "railway.py").write_text(
        f'service("{name}", start="./start.sh")\n', encoding="utf-8"
    )
    return project


@pytest.fixture(autouse=True)
def _no_live_variable_read():
    """Keep pre- and post-deploy variable reads off the real Railway CLI."""
    with (
        patch(
            "quickscale_cli.commands._deploy_service_config._existing_service_variables",
            return_value={},
        ),
        patch(
            "quickscale_cli.utils._railway_project.get_railway_variables",
            return_value={
                "DATABASE_URL": "postgresql://database",
                "SECRET_KEY": "secret",
                "DEBUG": "False",
                "DJANGO_SETTINGS_MODULE": "myapp.settings.production",
                "ALLOWED_HOSTS": "myapp.up.railway.app",
            },
        ),
    ):
        yield


@contextmanager
def mock_preflight_checks(has_changes=False, all_valid=True):
    """Context manager to mock all pre-flight and remote-step collaborators."""
    project_path = _isolated_project_path()
    with ExitStack() as stack:
        mock_git = stack.enter_context(
            patch("quickscale_cli.utils._railway_project.check_uncommitted_changes")
        )
        mock_railway = stack.enter_context(
            patch("quickscale_cli.utils._railway_project.verify_no_railway_config_file")
        )
        mock_dockerfile = stack.enter_context(
            patch("quickscale_cli.utils._railway_project.verify_dockerfile")
        )
        mock_deps = stack.enter_context(
            patch("quickscale_cli.utils._railway_project.verify_railway_dependencies")
        )
        mock_poetry_lock = stack.enter_context(
            patch("quickscale_cli.utils._railway_project.check_poetry_lock_consistency")
        )
        mock_settings = stack.enter_context(
            patch(
                "quickscale_cli.commands._deploy_service_config._apply_service_settings_step",
                return_value=_railway_link(),
            )
        )
        stack.enter_context(
            patch(
                "quickscale_cli.commands._deploy_service_config._prove_railway_target",
                return_value=_railway_link(),
            )
        )
        stack.enter_context(
            patch(
                "quickscale_cli.utils._railway_cli.get_railway_cli_version",
                return_value="5.78.0",
            )
        )
        stack.enter_context(
            patch(
                "quickscale_cli.utils._railway_cli.check_railway_cli_version",
                return_value=True,
            )
        )
        stack.enter_context(patch.object(Path, "cwd", return_value=project_path))

        mock_git.return_value = (has_changes, "")
        mock_railway.return_value = (
            all_valid,
            "" if all_valid else "Delete the legacy railway.json",
        )
        mock_dockerfile.return_value = (
            all_valid,
            "" if all_valid else "Error",
        )
        mock_deps.return_value = (
            all_valid,
            [] if all_valid else ["missing"],
        )
        mock_poetry_lock.return_value = (True, "consistent")

        yield {
            "git": mock_git,
            "railway_json": mock_railway,
            "dockerfile": mock_dockerfile,
            "deps": mock_deps,
            "poetry_lock": mock_poetry_lock,
            "settings": mock_settings,
            "project": project_path,
        }


def _plan_runner(plan_output: str):
    """Return a ``run_railway_command`` fake serving one config plan."""

    def run(args, timeout=60, **kwargs):
        if args[:2] == ["config", "plan"]:
            return Mock(returncode=0, stdout=plan_output, stderr="")
        raise AssertionError(f"unexpected Railway command: {args}")

    return run


@contextmanager
def _settings_refusal_command(plan_output, project: Path):
    """Patch the command around the real settings step and its fake plan."""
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
            return_value="myapp.up.railway.app",
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._configure_env_vars_step"
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._railway_api.resolve_railway_link",
            return_value=_railway_link(),
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._railway_cli.run_railway_command",
            side_effect=_plan_runner(plan_output),
        ),
        patch(
            "quickscale_cli.commands._deploy_service_config._deploy_app_step"
        ) as deploy_step,
        patch.object(Path, "cwd", return_value=project),
    ):
        yield deploy_step


class TestRailwayCommand:
    """Tests for railway deployment command."""

    def test_railway_cli_not_installed(self):
        """Test railway command when Railway CLI not installed."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_npm_installed"
                ) as mock_npm:
                    mock_installed.return_value = False
                    mock_npm.return_value = False

                    result = runner.invoke(railway)

                    assert result.exit_code == 1
                    assert "npm is not installed" in result.output

    def test_railway_not_authenticated(self):
        """Test railway command when not authenticated."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.login_railway_cli_browserless"
                    ) as mock_login:
                        mock_installed.return_value = True
                        mock_auth.return_value = False
                        mock_login.return_value = False

                        result = runner.invoke(railway)

                        assert result.exit_code == 1
                        assert "Authentication failed" in result.output

    def test_railway_successful_deployment_with_existing_project(self):
        """Test successful deployment when Railway project already initialized."""
        runner = CliRunner()

        with mock_preflight_checks() as checks:
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            mock_installed.return_value = True
                                            mock_auth.return_value = True
                                            mock_project_init.return_value = True
                                            mock_run.return_value = Mock(
                                                returncode=0,
                                                stdout='[{"name": "Postgres"}]',
                                                stderr="",
                                            )
                                            mock_deploy.return_value = Mock(
                                                returncode=0,
                                                stdout="Deployment started",
                                                stderr="",
                                            )
                                            mock_batch_set.return_value = (True, [])
                                            mock_secret.return_value = "test-secret-key"
                                            mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                            result = runner.invoke(railway)

                                            assert result.exit_code == 0
                                            assert (
                                                "Deployment process completed successfully!"
                                                in result.output
                                            )
                                            assert (
                                                "Railway project already initialized"
                                                in result.output
                                            )
                                            # The held admission lock is released
                                            # after the remote phase.
                                            assert not (
                                                checks["project"]
                                                / ".quickscale"
                                                / "state.lock"
                                            ).exists()
                                            # The completed command clears its
                                            # submission evidence at the end.
                                            assert not (
                                                checks["project"]
                                                / ".quickscale"
                                                / "deploy-railway-submission.lock"
                                            ).exists()

    def test_railway_initializes_new_project(self):
        """Test railway command initializes new project."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            mock_installed.return_value = True
                                            mock_auth.return_value = True
                                            mock_project_init.return_value = False
                                            mock_run.return_value = Mock(
                                                returncode=0,
                                                stdout='[{"name": "Postgres"}]',
                                                stderr="",
                                            )
                                            mock_deploy.return_value = Mock(
                                                returncode=0,
                                                stdout="Deployment started",
                                                stderr="",
                                            )
                                            mock_batch_set.return_value = (True, [])
                                            mock_secret.return_value = "test-secret-key"
                                            mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                            result = runner.invoke(railway, input="\n")

                                            assert result.exit_code == 0
                                            assert (
                                                "Deployment process completed successfully!"
                                                in result.output
                                            )

    def test_railway_domain_format_drift_fails_command(self):
        """Test ValueError from generate_railway_domain surfaces as CLI error."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            mock_installed.return_value = True
                                            mock_auth.return_value = True
                                            mock_project_init.return_value = True
                                            mock_batch_set.return_value = (True, [])
                                            mock_secret.return_value = "test-secret-key"
                                            mock_run.return_value = Mock(
                                                returncode=0,
                                                stdout='[{"name": "Postgres"}]',
                                                stderr="",
                                            )
                                            mock_deploy.return_value = Mock(
                                                returncode=0,
                                                stdout="Deployment started",
                                                stderr="",
                                            )
                                            # Simulate format drift
                                            mock_domain.side_effect = ValueError(
                                                "Found Railway domain pattern in status output"
                                            )

                                            result = runner.invoke(railway)

                                            assert result.exit_code == 1
                                            assert (
                                                "Found Railway domain pattern"
                                                in result.output
                                            )

    def test_railway_variables_format_drift_fails_command(self):
        """Test ValueError from get_railway_variables surfaces as CLI error."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            with patch(
                                                "quickscale_cli.utils._railway_project.get_railway_variables"
                                            ) as mock_vars:
                                                mock_installed.return_value = True
                                                mock_auth.return_value = True
                                                mock_project_init.return_value = True
                                                mock_domain.return_value = (
                                                    "https://myapp.up.railway.app"
                                                )
                                                mock_batch_set.return_value = (True, [])
                                                mock_secret.return_value = (
                                                    "test-secret-key"
                                                )
                                                mock_run.return_value = Mock(
                                                    returncode=0,
                                                    stdout='[{"name": "Postgres"}]',
                                                    stderr="",
                                                )
                                                mock_deploy.return_value = Mock(
                                                    returncode=0,
                                                    stdout="Deployment started",
                                                    stderr="",
                                                )
                                                # Simulate format drift in verify step
                                                mock_vars.side_effect = ValueError(
                                                    "Railway CLI returned success but "
                                                    "output format is unrecognized"
                                                )

                                                result = runner.invoke(railway)

                                                assert result.exit_code == 1
                                                assert (
                                                    "Railway CLI returned success"
                                                    in result.output
                                                )

    def test_railway_with_project_name_option(self):
        """Test railway command with --project-name option."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            mock_installed.return_value = True
                                            mock_auth.return_value = True
                                            mock_project_init.return_value = True
                                            mock_run.return_value = Mock(
                                                returncode=0,
                                                stdout='[{"name": "Postgres"}]',
                                                stderr="",
                                            )
                                            mock_deploy.return_value = Mock(
                                                returncode=0,
                                                stdout="Deployment started",
                                                stderr="",
                                            )
                                            mock_batch_set.return_value = (True, [])
                                            mock_secret.return_value = "test-secret-key"
                                            mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                            result = runner.invoke(
                                                railway,
                                                ["--project-name", "myapp"],
                                            )

                                            assert result.exit_code == 0
                                            # Verify DJANGO_SETTINGS_MODULE was included in batch
                                            batch_vars = mock_batch_set.call_args[0][0]
                                            assert (
                                                "DJANGO_SETTINGS_MODULE" in batch_vars
                                            )
                                            assert (
                                                "myapp.settings.production"
                                                in batch_vars["DJANGO_SETTINGS_MODULE"]
                                            )

    def test_railway_with_hyphenated_project_name_option(self):
        """Hyphenated project names should use underscore Django package path."""
        runner = CliRunner()

        with mock_preflight_checks() as mocks:
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            mock_installed.return_value = True
                                            mock_auth.return_value = True
                                            mock_project_init.return_value = True
                                            mock_run.return_value = Mock(
                                                returncode=0,
                                                stdout='[{"name": "Postgres"}]',
                                                stderr="",
                                            )
                                            mock_deploy.return_value = Mock(
                                                returncode=0,
                                                stdout="Deployment started",
                                                stderr="",
                                            )
                                            mock_batch_set.return_value = (True, [])
                                            mock_secret.return_value = "test-secret-key"
                                            mock_domain.return_value = "https://bap-web-production.up.railway.app"
                                            (
                                                mocks["project"]
                                                / ".railway"
                                                / "railway.py"
                                            ).write_text(
                                                'service("bap-web", start="./start.sh")\n',
                                                encoding="utf-8",
                                            )

                                            result = runner.invoke(
                                                railway,
                                                ["--project-name", "bap-web"],
                                            )

                                            assert result.exit_code == 0
                                            batch_vars = mock_batch_set.call_args[0][0]
                                            assert (
                                                batch_vars["DJANGO_SETTINGS_MODULE"]
                                                == "bap_web.settings.production"
                                            )

    def test_railway_uses_project_package_for_settings_module(self):
        """The settings module comes from project state, not the service name."""
        runner = CliRunner()
        state = SimpleNamespace(
            project=SimpleNamespace(package="renamed_pkg"), modules={}
        )

        with (
            mock_preflight_checks(),
            patch(
                "quickscale_core.project_state_manager.ProjectStateManager.load_state",
                return_value=state,
            ),
            patch(
                "quickscale_cli.commands.contract_vintage.enforce_shipped_contract_vintage"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config."
                "_refuse_unbootable_service_configuration"
            ),
            patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed",
                return_value=True,
            ),
            patch(
                "quickscale_cli.utils._railway_cli.is_railway_authenticated",
                return_value=True,
            ),
            patch(
                "quickscale_cli.utils._railway_cli.is_railway_project_initialized",
                return_value=True,
            ),
            patch(
                "quickscale_cli.utils._railway_cli.run_railway_command",
                return_value=Mock(
                    returncode=0, stdout='[{"name": "Postgres"}]', stderr=""
                ),
            ),
            patch(
                "quickscale_cli.utils._railway_cli.deploy_railway_service",
                return_value=Mock(returncode=0, stdout="Deployment started", stderr=""),
            ),
            patch(
                "quickscale_cli.utils._railway_cli.set_railway_variables_batch",
                return_value=(True, []),
            ) as mock_batch_set,
            patch(
                "quickscale_cli.utils._railway_project.generate_django_secret_key",
                return_value="test-secret-key",
            ),
            patch(
                "quickscale_cli.utils._railway_project.generate_railway_domain",
                return_value="https://myapp-production-abc123.up.railway.app",
            ),
        ):
            result = runner.invoke(railway, ["--project-name", "myapp"])

        assert result.exit_code == 0
        batch_vars = mock_batch_set.call_args[0][0]
        assert batch_vars["DJANGO_SETTINGS_MODULE"] == "renamed_pkg.settings.production"

    def test_railway_refuses_missing_module_credentials_before_the_upload(self):
        """An enabled module without its credential never reaches the upload."""
        runner = CliRunner()
        state = SimpleNamespace(
            project=SimpleNamespace(package="myapp"),
            modules={
                "analytics": SimpleNamespace(options={}),
                "storage": SimpleNamespace(options={"backend": "local"}),
            },
        )

        with (
            mock_preflight_checks(),
            patch(
                "quickscale_core.project_state_manager.ProjectStateManager.load_state",
                return_value=state,
            ),
            patch(
                "quickscale_cli.commands.contract_vintage.enforce_shipped_contract_vintage"
            ),
            patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed",
                return_value=True,
            ),
            patch(
                "quickscale_cli.utils._railway_cli.is_railway_authenticated",
                return_value=True,
            ),
            patch(
                "quickscale_cli.utils._railway_cli.is_railway_project_initialized",
                return_value=True,
            ),
            patch(
                "quickscale_cli.utils._railway_cli.run_railway_command",
                return_value=Mock(
                    returncode=0, stdout='[{"name": "Postgres"}]', stderr=""
                ),
            ),
            patch(
                "quickscale_cli.utils._railway_project.get_railway_variables",
                return_value={},
            ),
            patch(
                "quickscale_cli.utils._railway_cli.deploy_railway_service",
            ) as mock_deploy,
            patch(
                "quickscale_cli.utils._railway_cli.set_railway_variables_batch",
                return_value=(True, []),
            ),
            patch(
                "quickscale_cli.utils._railway_project.generate_django_secret_key",
                return_value="test-secret-key",
            ),
            patch(
                "quickscale_cli.utils._railway_project.generate_railway_domain",
                return_value="https://myapp-production-abc123.up.railway.app",
            ),
        ):
            result = runner.invoke(railway, ["--project-name", "myapp"])

        assert result.exit_code == 1
        assert "POSTHOG_API_KEY (analytics)" in result.output
        assert (
            "railway variable set POSTHOG_API_KEY --stdin --project project-id "
            "--environment environment-id --service service-id --skip-deploys"
            in result.output
        )
        assert "QS_ALLOW_LOCAL_MEDIA=1" in result.output
        mock_deploy.assert_not_called()

    def test_railway_refuses_legacy_runtime_role_before_remote_mutation(self):
        """An unmigrated service is refused before any remote variable write."""
        runner = CliRunner()
        legacy = {
            "RUNTIME_DATABASE_URL": "postgresql://old",
            "RUNTIME_DB_ROLE": "quickscale_runtime",
            "RUNTIME_DB_PASSWORD": "old-password",
        }
        with ExitStack() as stack:
            stack.enter_context(mock_preflight_checks())
            stack.enter_context(
                patch(
                    "quickscale_cli.commands._deploy_service_config._existing_service_variables",
                    return_value=legacy,
                )
            )
            stack.enter_context(
                patch(
                    "quickscale_cli.commands.deployment_commands._module_update_journal._update_journal_path",
                    return_value=Path("/tmp/quickscale-test/update.json"),
                )
            )
            state_manager = stack.enter_context(
                patch(
                    "quickscale_cli.commands.deployment_commands._project_state_manager.ProjectStateManager"
                )
            )
            state_manager.return_value.load_state.return_value = None
            stack.enter_context(
                patch(
                    "quickscale_cli.commands.deployment_commands._contract_vintage.enforce_shipped_contract_vintage"
                )
            )
            for step in (
                "_check_uncommitted_changes_step",
                "_verify_railway_files_step",
                "_verify_dependencies_step",
                "_check_poetry_lock_step",
                "_ensure_railway_cli_step",
                "_ensure_railway_auth_step",
                "_init_railway_project_step",
            ):
                stack.enter_context(
                    patch(
                        f"quickscale_cli.commands._deploy_steps.{step}",
                        return_value=None,
                    )
                )
            app_exists = stack.enter_context(
                patch(
                    "quickscale_cli.commands._deploy_steps._app_service_exists_step",
                    return_value=True,
                )
            )
            setup_postgres = stack.enter_context(
                patch(
                    "quickscale_cli.commands._deploy_steps._setup_postgres_step",
                    return_value="Postgres",
                )
            )
            link_database = stack.enter_context(
                patch(
                    "quickscale_cli.commands._deploy_steps._link_database_step",
                    return_value=True,
                )
            )
            batch_write = stack.enter_context(
                patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
            )

            result = runner.invoke(railway)

        assert result.exit_code != 0
        assert "retired runtime-role" in result.output
        assert app_exists.called
        setup_postgres.assert_not_called()
        link_database.assert_not_called()
        batch_write.assert_not_called()

    def test_railway_refuses_sealed_settings_before_remote_mutation(self):
        """A sealed required setting refuses before any remote write step."""
        runner = CliRunner()
        sealed = {"SECRET_KEY": None}
        with ExitStack() as stack:
            stack.enter_context(mock_preflight_checks())
            stack.enter_context(
                patch(
                    "quickscale_cli.commands._deploy_service_config._existing_service_variables",
                    return_value=sealed,
                )
            )
            stack.enter_context(
                patch(
                    "quickscale_cli.commands.deployment_commands._module_update_journal._update_journal_path",
                    return_value=Path("/tmp/quickscale-test/update.json"),
                )
            )
            state_manager = stack.enter_context(
                patch(
                    "quickscale_cli.commands.deployment_commands._project_state_manager.ProjectStateManager"
                )
            )
            state_manager.return_value.load_state.return_value = None
            stack.enter_context(
                patch(
                    "quickscale_cli.commands.deployment_commands._contract_vintage.enforce_shipped_contract_vintage"
                )
            )
            for step in (
                "_check_uncommitted_changes_step",
                "_verify_railway_files_step",
                "_verify_dependencies_step",
                "_check_poetry_lock_step",
                "_ensure_railway_cli_step",
                "_ensure_railway_auth_step",
                "_init_railway_project_step",
            ):
                stack.enter_context(
                    patch(
                        f"quickscale_cli.commands._deploy_steps.{step}",
                        return_value=None,
                    )
                )
            stack.enter_context(
                patch(
                    "quickscale_cli.commands._deploy_steps._app_service_exists_step",
                    return_value=True,
                )
            )
            setup_postgres = stack.enter_context(
                patch(
                    "quickscale_cli.commands._deploy_steps._setup_postgres_step",
                    return_value="Postgres",
                )
            )
            link_database = stack.enter_context(
                patch(
                    "quickscale_cli.commands._deploy_steps._link_database_step",
                    return_value=True,
                )
            )
            generate_domain = stack.enter_context(
                patch(
                    "quickscale_cli.commands._deploy_steps._generate_domain_step",
                    return_value="myapp.up.railway.app",
                )
            )
            batch_write = stack.enter_context(
                patch("quickscale_cli.utils._railway_cli.set_railway_variables_batch")
            )

            result = runner.invoke(railway)

        assert result.exit_code != 0
        assert "sealed" in result.output
        assert "SECRET_KEY" in result.output
        setup_postgres.assert_not_called()
        link_database.assert_not_called()
        generate_domain.assert_not_called()
        batch_write.assert_not_called()

    def test_railway_deployment_failure(self):
        """Test railway command when deployment fails."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            mock_installed.return_value = True
                                            mock_auth.return_value = True
                                            mock_project_init.return_value = True
                                            mock_batch_set.return_value = (True, [])
                                            mock_secret.return_value = "test-secret-key"
                                            mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                            mock_run.return_value = Mock(
                                                returncode=0,
                                                stdout='[{"name": "Postgres"}]',
                                                stderr="",
                                            )
                                            mock_deploy.return_value = Mock(
                                                returncode=1,
                                                stdout="",
                                                stderr="Build failed",
                                            )

                                            result = runner.invoke(railway)

                                            assert result.exit_code == 1
                                            assert "Deployment failed" in result.output

    def test_railway_project_init_failure(self):
        """Test railway command when project init fails."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            mock_installed.return_value = True
                            mock_auth.return_value = True
                            mock_project_init.return_value = False
                            mock_run.return_value = Mock(
                                returncode=1, stdout="", stderr="Init failed"
                            )

                            result = runner.invoke(railway, input="\n")

                            assert result.exit_code == 1
                            assert (
                                "Failed to initialize Railway project" in result.output
                            )

    def test_railway_sets_environment_variables_in_batch(self):
        """Test railway command sets all required environment variables in batch."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            mock_installed.return_value = True
                                            mock_auth.return_value = True
                                            mock_project_init.return_value = True
                                            mock_run.return_value = Mock(
                                                returncode=0,
                                                stdout='[{"name": "Postgres"}]',
                                                stderr="",
                                            )
                                            mock_deploy.return_value = Mock(
                                                returncode=0,
                                                stdout="Deployment started",
                                                stderr="",
                                            )
                                            mock_batch_set.return_value = (True, [])
                                            mock_secret.return_value = "test-secret-key"
                                            mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                            result = runner.invoke(railway)

                                            assert result.exit_code == 0
                                            # Verify batch set was called once
                                            assert mock_batch_set.call_count == 1

                                            # Verify all environment variables were included in batch
                                            batch_vars = mock_batch_set.call_args[0][0]
                                            assert "SECRET_KEY" in batch_vars
                                            assert "ALLOWED_HOSTS" in batch_vars
                                            assert "DEBUG" in batch_vars
                                            assert batch_vars["DEBUG"] == "False"

                                            # Verify ALLOWED_HOSTS was set with the domain (without https://)
                                            assert (
                                                "myapp-production-abc123.up.railway.app"
                                                in batch_vars["ALLOWED_HOSTS"]
                                            )

                                            # Verify the batch-set step explains that
                                            # deploy is deferred to the next step
                                            assert (
                                                "without triggering a deployment"
                                                in result.output
                                            )

    def test_railway_handles_timeout(self):
        """A lost submission acknowledgement exits 1 as an unknown outcome."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            mock_installed.return_value = True
                                            mock_auth.return_value = True
                                            mock_project_init.return_value = True
                                            mock_batch_set.return_value = (True, [])
                                            mock_secret.return_value = "test-secret-key"
                                            mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                            mock_run.return_value = Mock(
                                                returncode=0,
                                                stdout='[{"name": "Postgres"}]',
                                                stderr="",
                                            )
                                            mock_deploy.side_effect = TimeoutError(
                                                "Railway command timed out"
                                            )

                                            result = runner.invoke(railway)

                                            assert result.exit_code == 1
                                            assert "unknown" in result.output
                                            assert (
                                                "deployment history in the "
                                                "Railway dashboard" in result.output
                                            )
                                            assert (
                                                "Deployment process completed "
                                                "successfully!" not in result.output
                                            )
                                            assert (
                                                "Deployment started"
                                                not in result.output
                                            )
                                            mock_deploy.assert_called_once()

    def test_railway_refuses_an_unreconciled_earlier_submission(self):
        """A recorded unacknowledged submission refuses before any setup."""
        runner = CliRunner()

        with mock_preflight_checks() as checks:
            marker = (
                checks["project"] / ".quickscale" / "deploy-railway-submission.lock"
            )
            marker.parent.mkdir(parents=True, exist_ok=True)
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

            result = runner.invoke(railway)

            assert result.exit_code == 1
            assert "is unreconciled" in result.output
            assert "never acknowledged" not in result.output
            assert "deployment history in the Railway dashboard" in result.output
            assert "deploy-railway-submission.lock" in result.output
            assert (
                "re-run 'quickscale deploy railway --project-name myapp "
                "--acknowledge-contract-vintage'" in result.output
            )
            # The refusal precedes the first pre-flight step.
            checks["git"].assert_not_called()

    def test_railway_no_domain_transcript_is_list_first_on_the_proved_target(self):
        """The public no-domain transcript has one bound list-first path."""
        runner = CliRunner()
        selector = (
            "--project project-id --environment environment-id --service service-id"
        )
        with mock_preflight_checks():
            with (
                patch(
                    "quickscale_cli.utils._railway_cli.is_railway_cli_installed",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.utils._railway_cli.is_railway_project_initialized",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.utils._railway_cli.run_railway_command",
                    return_value=Mock(
                        returncode=0, stdout='[{"name": "Postgres"}]', stderr=""
                    ),
                ),
                patch(
                    "quickscale_cli.utils._railway_cli.deploy_railway_service",
                    return_value=Mock(
                        returncode=0, stdout="Deployment started", stderr=""
                    ),
                ) as mock_deploy,
                patch(
                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch",
                    return_value=(True, []),
                ),
                patch(
                    "quickscale_cli.utils._railway_project.generate_django_secret_key",
                    return_value="test-secret-key",
                ),
                patch(
                    "quickscale_cli.utils._railway_project.generate_railway_domain",
                    return_value=None,
                ),
            ):
                result = runner.invoke(railway)

            assert result.exit_code == 0, result.output
            mock_deploy.assert_called_once()
            assert result.output.count("railway domain list") == 1
            assert result.output.count(f"railway domain {selector}") == 1
            assert result.output.index("railway domain list") < result.output.index(
                f"generate manually: railway domain {selector}"
            )
            assert (
                f"Only if no domain is listed, generate manually: "
                f"railway domain {selector}" in result.output
            )
            assert f"railway logs --latest {selector}" in result.output
            # History verification precedes every --latest instruction.
            assert result.output.index(
                "Verify this submission is the latest"
            ) < result.output.index("railway logs --latest")
            assert f"railway domain list {selector}" in result.output
            assert "railway status" not in result.output
            assert "Public domain not confirmed" in result.output
            assert "<custom-hostname>" not in result.output
            # Every domain/log command line in the transcript is bound
            # to the proved target; logs select the latest deployment.
            command_lines = [
                line
                for line in result.output.splitlines()
                if "railway domain" in line or "railway logs" in line
            ]
            assert command_lines
            assert all(selector in line for line in command_lines)
            assert all(
                "--latest" in line for line in command_lines if "railway logs" in line
            )

    def test_railway_acknowledged_then_incomplete_rerun_refuses(self):
        """An acknowledgement followed by failure refuses the public rerun."""
        runner = CliRunner()
        with mock_preflight_checks() as checks:
            with (
                patch(
                    "quickscale_cli.utils._railway_cli.is_railway_cli_installed",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.utils._railway_cli.is_railway_project_initialized",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.utils._railway_cli.run_railway_command",
                    return_value=Mock(
                        returncode=0, stdout='[{"name": "Postgres"}]', stderr=""
                    ),
                ),
                patch(
                    "quickscale_cli.utils._railway_cli.deploy_railway_service",
                    return_value=Mock(
                        returncode=0, stdout="Deployment started", stderr=""
                    ),
                ) as mock_deploy,
                patch(
                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch",
                    return_value=(True, []),
                ),
                patch(
                    "quickscale_cli.utils._railway_project.generate_django_secret_key",
                    return_value="test-secret-key",
                ),
                patch(
                    "quickscale_cli.utils._railway_project.generate_railway_domain",
                    return_value="https://myapp-production-abc123.up.railway.app",
                ),
                patch(
                    "quickscale_cli.commands.contract_vintage.enforce_shipped_contract_vintage"
                ),
                patch(
                    "quickscale_cli.commands._deploy_service_config._verify_deployment_step",
                    side_effect=click.ClickException("readback unavailable"),
                ),
            ):
                invocation = [
                    "--project-name",
                    "myapp",
                    "--acknowledge-contract-vintage",
                ]
                first = runner.invoke(railway, invocation)
                marker = (
                    checks["project"] / ".quickscale" / "deploy-railway-submission.lock"
                )
                assert marker.exists()
                assert checks["git"].call_count == 1
                second = runner.invoke(railway, invocation)

            assert first.exit_code == 1
            assert "Deployment started" in first.output
            assert "readback unavailable" in first.output
            assert second.exit_code == 1
            assert "is unreconciled" in second.output
            assert "never acknowledged" not in second.output
            assert (
                "re-run 'quickscale deploy railway --project-name myapp "
                "--acknowledge-contract-vintage'" in second.output
            )
            # The rerun refused before setup: pre-flight ran only once.
            assert checks["git"].call_count == 1
            mock_deploy.assert_called_once()

    def test_railway_uncommitted_changes_user_cancels(self):
        """Test railway command when user cancels deployment due to uncommitted changes."""
        runner = CliRunner()

        with patch(
            "quickscale_cli.utils._railway_project.check_uncommitted_changes"
        ) as mock_git:
            mock_git.return_value = (True, "M some_file.py")

            with patch.object(Path, "cwd", return_value=_isolated_project_path()):
                result = runner.invoke(
                    railway, ["--project-name", "myapp"], input="n\n"
                )

            assert result.exit_code == 1
            assert "You have uncommitted changes" in result.output
            assert "Deployment cancelled" in result.output

    def test_railway_legacy_config_file_refused(self):
        """Test railway command refuses a legacy root Config File."""
        runner = CliRunner()

        with patch(
            "quickscale_cli.utils._railway_project.check_uncommitted_changes"
        ) as mock_git:
            with patch(
                "quickscale_cli.utils._railway_project.verify_no_railway_config_file"
            ) as mock_railway:
                mock_git.return_value = (False, "")
                mock_railway.return_value = (
                    False,
                    "railway.json is present in the project root",
                )

                with patch.object(Path, "cwd", return_value=_isolated_project_path()):
                    result = runner.invoke(railway, ["--project-name", "myapp"])

                assert result.exit_code == 1
                assert "railway.json is present in the project root" in result.output
                assert "quickscale deploy railway" in result.output

    def test_railway_missing_dockerfile(self):
        """Test railway command with missing Dockerfile."""
        runner = CliRunner()

        with patch(
            "quickscale_cli.utils._railway_project.check_uncommitted_changes"
        ) as mock_git:
            with patch(
                "quickscale_cli.utils._railway_project.verify_no_railway_config_file"
            ) as mock_railway:
                with patch(
                    "quickscale_cli.utils._railway_project.verify_dockerfile"
                ) as mock_dockerfile:
                    mock_git.return_value = (False, "")
                    mock_railway.return_value = (True, "")
                    mock_dockerfile.return_value = (
                        False,
                        "Dockerfile not found in project root",
                    )

                    with patch.object(
                        Path, "cwd", return_value=_isolated_project_path()
                    ):
                        result = runner.invoke(railway, ["--project-name", "myapp"])

                    assert result.exit_code == 1
                    assert "Dockerfile not found in project root" in result.output

    def test_railway_missing_dependencies_user_cancels(self):
        """Test railway command when user cancels due to missing dependencies."""
        runner = CliRunner()

        with patch(
            "quickscale_cli.utils._railway_project.check_uncommitted_changes"
        ) as mock_git:
            with patch(
                "quickscale_cli.utils._railway_project.verify_no_railway_config_file"
            ) as mock_railway:
                with patch(
                    "quickscale_cli.utils._railway_project.verify_dockerfile"
                ) as mock_dockerfile:
                    with patch(
                        "quickscale_cli.utils._railway_project.verify_railway_dependencies"
                    ) as mock_deps:
                        mock_git.return_value = (False, "")
                        mock_railway.return_value = (True, "")
                        mock_dockerfile.return_value = (True, "")
                        mock_deps.return_value = (
                            False,
                            ["gunicorn", "psycopg2-binary"],
                        )

                        with patch.object(
                            Path, "cwd", return_value=_isolated_project_path()
                        ):
                            result = runner.invoke(
                                railway, ["--project-name", "myapp"], input="n\n"
                            )

                        assert result.exit_code == 1
                        assert "Missing required Railway dependencies" in result.output
                        assert "gunicorn" in result.output
                        assert "Deployment cancelled" in result.output

    def test_railway_poetry_lock_inconsistent_user_fixes(self):
        """Test railway command when poetry.lock is inconsistent and user fixes it."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_project.check_poetry_lock_consistency"
            ) as mock_poetry_check:
                with patch(
                    "quickscale_cli.utils._railway_project.fix_poetry_lock"
                ) as mock_fix:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
                    ) as mock_installed:
                        with patch(
                            "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                        ) as mock_auth:
                            with patch(
                                "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                            ) as mock_project_init:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.run_railway_command"
                                ) as mock_run:
                                    with patch(
                                        "quickscale_cli.utils._railway_cli.deploy_railway_service"
                                    ) as mock_deploy:
                                        with patch(
                                            "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                        ) as mock_batch_set:
                                            with patch(
                                                "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                            ) as mock_secret:
                                                with patch(
                                                    "quickscale_cli.utils._railway_project.generate_railway_domain"
                                                ) as mock_domain:
                                                    mock_poetry_check.return_value = (
                                                        False,
                                                        "poetry.lock is inconsistent",
                                                    )

                                                    def _fix_poetry_lock() -> tuple[
                                                        bool, str
                                                    ]:
                                                        (
                                                            Path.cwd() / "poetry.lock"
                                                        ).write_text(
                                                            "repaired", encoding="utf-8"
                                                        )
                                                        return (
                                                            True,
                                                            "poetry.lock updated successfully",
                                                        )

                                                    mock_fix.side_effect = (
                                                        _fix_poetry_lock
                                                    )
                                                    mock_installed.return_value = True
                                                    mock_auth.return_value = True
                                                    mock_project_init.return_value = (
                                                        True
                                                    )
                                                    mock_run.return_value = Mock(
                                                        returncode=0,
                                                        stdout='[{"name": "Postgres"}]',
                                                        stderr="",
                                                    )
                                                    mock_deploy.return_value = Mock(
                                                        returncode=0,
                                                        stdout="Deployment started",
                                                        stderr="",
                                                    )
                                                    mock_batch_set.return_value = (
                                                        True,
                                                        [],
                                                    )
                                                    mock_secret.return_value = (
                                                        "test-secret-key"
                                                    )
                                                    mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                                    result = runner.invoke(
                                                        railway, input="y\n"
                                                    )

                                                    assert result.exit_code == 0
                                                    assert (
                                                        "poetry.lock updated successfully"
                                                        in result.output
                                                    )
                                                    mock_fix.assert_called_once()

    def test_railway_poetry_lock_inconsistent_user_cancels(self):
        """Test railway command when poetry.lock is inconsistent and user cancels without fixing."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_project.check_poetry_lock_consistency"
            ) as mock_poetry_check:
                mock_poetry_check.return_value = (False, "poetry.lock is inconsistent")

                result = runner.invoke(railway, input="n\nn\n")

                assert result.exit_code == 1
                assert "poetry.lock is inconsistent" in result.output
                assert "Deployment cancelled" in result.output

    def test_railway_cli_auto_install_success(self):
        """Test railway command auto-installs CLI successfully."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_npm_installed"
                ) as mock_npm:
                    with patch(
                        "quickscale_cli.utils._railway_cli.install_railway_cli"
                    ) as mock_install:
                        with patch(
                            "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                        ) as mock_auth:
                            with patch(
                                "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                            ) as mock_project_init:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.run_railway_command"
                                ) as mock_run:
                                    with patch(
                                        "quickscale_cli.utils._railway_cli.deploy_railway_service"
                                    ) as mock_deploy:
                                        with patch(
                                            "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                        ) as mock_batch_set:
                                            with patch(
                                                "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                            ) as mock_secret:
                                                with patch(
                                                    "quickscale_cli.utils._railway_project.generate_railway_domain"
                                                ) as mock_domain:
                                                    mock_installed.return_value = False
                                                    mock_npm.return_value = True
                                                    mock_install.return_value = True
                                                    mock_auth.return_value = True
                                                    mock_project_init.return_value = (
                                                        True
                                                    )
                                                    mock_run.return_value = Mock(
                                                        returncode=0,
                                                        stdout='[{"name": "Postgres"}]',
                                                        stderr="",
                                                    )
                                                    mock_deploy.return_value = Mock(
                                                        returncode=0,
                                                        stdout="Deployment started",
                                                        stderr="",
                                                    )
                                                    mock_batch_set.return_value = (
                                                        True,
                                                        [],
                                                    )
                                                    mock_secret.return_value = (
                                                        "test-secret-key"
                                                    )
                                                    mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                                    result = runner.invoke(railway)

                                                    assert result.exit_code == 0
                                                    assert (
                                                        "Railway CLI installed successfully"
                                                        in result.output
                                                    )
                                                    mock_install.assert_called_once()

    def test_railway_cli_upgrade_success(self):
        """Test railway command upgrades CLI successfully when version is outdated."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.get_railway_cli_version"
                ) as mock_version:
                    with patch(
                        "quickscale_cli.utils._railway_cli.check_railway_cli_version"
                    ) as mock_check_version:
                        with patch(
                            "quickscale_cli.utils._railway_cli.upgrade_railway_cli"
                        ) as mock_upgrade:
                            with patch(
                                "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                            ) as mock_auth:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                                ) as mock_project_init:
                                    with patch(
                                        "quickscale_cli.utils._railway_cli.run_railway_command"
                                    ) as mock_run:
                                        with patch(
                                            "quickscale_cli.utils._railway_cli.deploy_railway_service"
                                        ) as mock_deploy:
                                            with patch(
                                                "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                            ) as mock_batch_set:
                                                with patch(
                                                    "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                                ) as mock_secret:
                                                    with patch(
                                                        "quickscale_cli.utils._railway_project.generate_railway_domain"
                                                    ) as mock_domain:
                                                        mock_installed.return_value = (
                                                            True
                                                        )
                                                        mock_version.side_effect = [
                                                            "5.76.0",
                                                            "5.78.0",
                                                        ]  # Before and after upgrade
                                                        mock_check_version.side_effect = [
                                                            False,
                                                            True,
                                                        ]  # Below the API minimum, then supported
                                                        mock_upgrade.return_value = True
                                                        mock_auth.return_value = True
                                                        mock_project_init.return_value = True
                                                        mock_run.return_value = Mock(
                                                            returncode=0,
                                                            stdout='[{"name": "Postgres"}]',
                                                            stderr="",
                                                        )
                                                        mock_deploy.return_value = Mock(
                                                            returncode=0,
                                                            stdout="Deployment started",
                                                            stderr="",
                                                        )
                                                        mock_batch_set.return_value = (
                                                            True,
                                                            [],
                                                        )
                                                        mock_secret.return_value = (
                                                            "test-secret-key"
                                                        )
                                                        mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                                        result = runner.invoke(railway)

                                                        assert result.exit_code == 0
                                                        assert (
                                                            "Railway CLI upgraded to 5.78.0"
                                                            in result.output
                                                        )
                                                        mock_upgrade.assert_called_once()

    def test_railway_without_postgres_service_hard_stops(self):
        """Test railway command refuses to guess when PostgreSQL is absent."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            mock_installed.return_value = True
                                            mock_auth.return_value = True
                                            mock_project_init.return_value = True
                                            mock_batch_set.return_value = (True, [])
                                            mock_secret.return_value = "test-secret-key"
                                            mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                            mock_run.return_value = Mock(
                                                returncode=0, stdout="[]", stderr=""
                                            )
                                            mock_deploy.return_value = Mock(
                                                returncode=0,
                                                stdout="Deployment started",
                                                stderr="",
                                            )

                                            result = runner.invoke(railway)

                                            assert result.exit_code == 1
                                            assert (
                                                "Expected exactly one PostgreSQL service"
                                                in result.output
                                            )
                                            mock_deploy.assert_not_called()

    def test_railway_batch_variables_failure_hard_stops(self):
        """Test railway command hard-stops when batch variable set fails.

        Env var write failure must abort deployment instead of
        continuing with insecure argv-style fallback.
        """
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            mock_installed.return_value = True
                                            mock_auth.return_value = True
                                            mock_project_init.return_value = True
                                            mock_run.return_value = Mock(
                                                returncode=0,
                                                stdout='[{"name": "Postgres"}]',
                                                stderr="",
                                            )
                                            mock_deploy.return_value = Mock(
                                                returncode=0,
                                                stdout="Deployment started",
                                                stderr="",
                                            )
                                            # Batch setting fails with some variables
                                            mock_batch_set.return_value = (
                                                False,
                                                ["DEBUG"],
                                            )
                                            mock_secret.return_value = "test-secret-key"
                                            mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                            result = runner.invoke(railway)

                                            assert result.exit_code == 1
                                            assert (
                                                "environment variables could not be set"
                                                in result.output
                                            )
                                            assert "DEBUG" in result.output
                                            assert "deployment aborted" in result.output
                                            # Insecure argv-style suggestion must NOT appear
                                            assert (
                                                "--set KEY=VALUE" not in result.output
                                            )
                                            # Secure stdin alternative must be suggested
                                            assert (
                                                "variable set KEY --stdin"
                                                in result.output
                                            )
                                            # Deploy step must NOT have been called
                                            mock_deploy.assert_not_called()

    def test_railway_unreadable_live_variables_hard_stops(self):
        """An unreadable live environment cannot trigger credential replacement."""
        runner = CliRunner()

        with mock_preflight_checks():
            with (
                patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
                patch(
                    "quickscale_cli.commands._deploy_steps._ensure_railway_auth_step"
                ),
                patch(
                    "quickscale_cli.commands._deploy_steps._init_railway_project_step"
                ),
                patch(
                    "quickscale_cli.commands._deploy_steps._app_service_exists_step",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.commands._deploy_steps._setup_postgres_step",
                    return_value="Postgres",
                ) as mock_setup,
                patch(
                    "quickscale_cli.commands._deploy_steps._create_app_service_step"
                ) as mock_create,
                patch(
                    "quickscale_cli.commands._deploy_steps._link_database_step",
                    return_value=True,
                ) as mock_link_step,
                patch(
                    "quickscale_cli.commands._deploy_steps._generate_domain_step",
                    return_value="myapp.up.railway.app",
                ) as mock_domain_step,
                patch(
                    "quickscale_cli.commands._deploy_service_config._existing_service_variables",
                    side_effect=_existing_service_variables,
                ),
                patch(
                    "quickscale_cli.utils._railway_project.get_railway_variables",
                    side_effect=get_railway_variables,
                ),
                patch(
                    "quickscale_cli.utils._railway_cli.run_railway_command",
                    return_value=Mock(
                        returncode=0,
                        stdout=(
                            '[{"name": "SECRET_KEY", "value": "live-secret"}, '
                            '{"key": "DEBUG"}]'
                        ),
                        stderr="",
                    ),
                ),
                patch(
                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                ) as mock_batch_set,
                patch(
                    "quickscale_cli.utils._railway_project.generate_django_secret_key"
                ) as mock_secret,
                patch(
                    "quickscale_cli.utils._railway_cli.deploy_railway_service"
                ) as mock_deploy,
            ):
                result = runner.invoke(railway)

        assert result.exit_code == 1
        assert "unrecognized entries" in result.output
        assert "live-secret" not in result.output
        mock_setup.assert_not_called()
        mock_create.assert_not_called()
        mock_link_step.assert_not_called()
        mock_domain_step.assert_not_called()
        mock_batch_set.assert_not_called()
        mock_secret.assert_not_called()
        mock_deploy.assert_not_called()

    def test_railway_login_success(self):
        """Test railway command successfully authenticates when not logged in."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.login_railway_cli_browserless"
                    ) as mock_login:
                        with patch(
                            "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                        ) as mock_project_init:
                            with patch(
                                "quickscale_cli.utils._railway_cli.run_railway_command"
                            ) as mock_run:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.deploy_railway_service"
                                ) as mock_deploy:
                                    with patch(
                                        "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                    ) as mock_batch_set:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                        ) as mock_secret:
                                            with patch(
                                                "quickscale_cli.utils._railway_project.generate_railway_domain"
                                            ) as mock_domain:
                                                mock_installed.return_value = True
                                                mock_auth.return_value = False
                                                mock_login.return_value = True
                                                mock_project_init.return_value = True
                                                mock_run.return_value = Mock(
                                                    returncode=0,
                                                    stdout='[{"name": "Postgres"}]',
                                                    stderr="",
                                                )
                                                mock_deploy.return_value = Mock(
                                                    returncode=0,
                                                    stdout="Deployment started",
                                                    stderr="",
                                                )
                                                mock_batch_set.return_value = (True, [])
                                                mock_secret.return_value = (
                                                    "test-secret-key"
                                                )
                                                mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                                result = runner.invoke(railway)

                                                assert result.exit_code == 0
                                                assert (
                                                    "Successfully authenticated with Railway"
                                                    in result.output
                                                )
                                                mock_login.assert_called_once()

    def test_railway_links_database_url(self):
        """Test railway command links DATABASE_URL to app service."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_project.link_database_to_service"
                                ) as mock_link:
                                    with patch(
                                        "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                    ) as mock_batch_set:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                        ) as mock_secret:
                                            with patch(
                                                "quickscale_cli.utils._railway_project.generate_railway_domain"
                                            ) as mock_domain:
                                                mock_installed.return_value = True
                                                mock_auth.return_value = True
                                                mock_project_init.return_value = True
                                                mock_run.return_value = Mock(
                                                    returncode=0,
                                                    stdout=(
                                                        '[{"name": "primary-db", '
                                                        '"type": "postgresql"}]'
                                                    ),
                                                    stderr="",
                                                )
                                                mock_deploy.return_value = Mock(
                                                    returncode=0,
                                                    stdout="Deployment started",
                                                    stderr="",
                                                )
                                                mock_link.return_value = (
                                                    True,
                                                    "DATABASE_URL reference linked successfully",
                                                )
                                                mock_batch_set.return_value = (True, [])
                                                mock_secret.return_value = (
                                                    "test-secret-key"
                                                )
                                                mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                                result = runner.invoke(
                                                    railway, ["--project-name", "myapp"]
                                                )

                                                assert result.exit_code == 0
                                                assert (
                                                    "DATABASE_URL reference linked successfully"
                                                    in result.output
                                                )
                                                # Verify link_database_to_service was called with
                                                # correct service name
                                                assert mock_link.call_args.args == (
                                                    "myapp",
                                                    "primary-db",
                                                )

    def test_railway_custom_database_link_failure_shows_exact_guidance(self):
        """An unproved link refuses before settings apply or upload."""
        runner = CliRunner()

        with mock_preflight_checks() as mocks:
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_project.link_database_to_service"
                                ) as mock_link:
                                    with patch(
                                        "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                    ) as mock_batch_set:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                        ) as mock_secret:
                                            with patch(
                                                "quickscale_cli.utils._railway_project.generate_railway_domain"
                                            ) as mock_domain:
                                                mock_installed.return_value = True
                                                mock_auth.return_value = True
                                                mock_project_init.return_value = True
                                                mock_run.return_value = Mock(
                                                    returncode=0,
                                                    stdout=(
                                                        '[{"name": "primary-db", '
                                                        '"type": "postgresql"}]'
                                                    ),
                                                    stderr="",
                                                )
                                                mock_deploy.return_value = Mock(
                                                    returncode=0,
                                                    stdout="Deployment started",
                                                    stderr="",
                                                )
                                                mock_link.return_value = (
                                                    False,
                                                    "Failed to link DATABASE_URL",
                                                )
                                                mock_batch_set.return_value = (True, [])
                                                mock_secret.return_value = (
                                                    "test-secret-key"
                                                )
                                                mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                                with (
                                                    patch(
                                                        "quickscale_cli.utils._railway_project.get_railway_variables",
                                                        return_value={
                                                            "DATABASE_URL": "postgresql://old-host/old-db",
                                                            "SECRET_KEY": "secret",
                                                            "DEBUG": "False",
                                                            "DJANGO_SETTINGS_MODULE": "myapp.settings.production",
                                                            "ALLOWED_HOSTS": "myapp.up.railway.app",
                                                        },
                                                    ),
                                                    patch(
                                                        "quickscale_cli.utils._railway_project.get_railway_variable_definition",
                                                        return_value="postgresql://old-host/old-db",
                                                    ),
                                                ):
                                                    result = runner.invoke(railway)

                                                assert result.exit_code == 1
                                                assert mock_link.call_args.args == (
                                                    "myapp",
                                                    "primary-db",
                                                )
                                                assert (
                                                    "Failed to link DATABASE_URL"
                                                    in result.output
                                                )
                                                assert (
                                                    "link DATABASE_URL manually"
                                                    in result.output
                                                )
                                                assert (
                                                    "DATABASE_URL is not linked"
                                                    in result.output
                                                )
                                                assert "--skip-deploys" in result.output
                                                assert (
                                                    "--project project-id "
                                                    "--environment environment-id "
                                                    "--service service-id "
                                                    "--skip-deploys" in result.output
                                                )
                                                assert (
                                                    "--project-name myapp"
                                                    in result.output
                                                )
                                                assert (
                                                    "dashboard"
                                                    not in result.output.lower()
                                                )
                                                # The refusal surface carries its own
                                                # contiguous pinned command and retry,
                                                # distinct from the step warning above.
                                                assert (
                                                    "Link it with: railway variable set "
                                                    "'DATABASE_URL=${{primary-db.DATABASE_URL}}' "
                                                    "--project project-id "
                                                    "--environment environment-id "
                                                    "--service service-id --skip-deploys"
                                                    in result.output
                                                )
                                                assert (
                                                    "Then re-run 'quickscale deploy railway "
                                                    "--project-name myapp'"
                                                    in result.output
                                                )
                                                assert (
                                                    "${{primary-db.DATABASE_URL}}"
                                                    in result.output
                                                )
                                                assert (
                                                    "${{Postgres.DATABASE_URL}}"
                                                    not in result.output
                                                )
                                                mocks["settings"].assert_not_called()
                                                mock_deploy.assert_not_called()

    def test_failed_link_write_with_existing_reference_definition_proceeds(self):
        """A lost write acknowledgement still proves via the stored definition."""
        project = _isolated_project_path()
        with (
            patch(
                "quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"
            ),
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
                "quickscale_cli.commands._deploy_service_config._prove_railway_target",
                return_value=_railway_link(),
            ),
            patch(
                "quickscale_cli.commands._deploy_steps._link_database_step",
                return_value=False,
            ),
            patch(
                "quickscale_cli.utils._railway_project.get_railway_variable_definition",
                return_value="${{Postgres.DATABASE_URL}}",
            ) as definition,
            patch(
                "quickscale_cli.commands._deploy_steps._generate_domain_step",
                return_value="myapp.up.railway.app",
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._configure_env_vars_step"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._apply_service_settings_step",
                return_value=_railway_link(),
            ) as settings_step,
            patch("quickscale_cli.commands._deploy_service_config._deploy_app_step"),
            patch(
                "quickscale_cli.commands._deploy_service_config._verify_deployment_step",
                return_value=True,
            ),
            patch("quickscale_cli.commands._deploy_service_config._display_summary"),
            patch.object(Path, "cwd", return_value=project),
        ):
            result = CliRunner().invoke(railway, ["--project-name", "myapp"])

        assert result.exit_code == 0, result.output
        assert definition.call_args.args == (
            "project-id",
            "environment-id",
            "service-id",
            "DATABASE_URL",
        )
        settings_step.assert_called_once()

    def test_railway_database_link_format_drift_fails_command(self):
        """Test ValueError from link_database_to_service surfaces as CLI error."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_project.link_database_to_service"
                            ) as mock_link:
                                mock_installed.return_value = True
                                mock_auth.return_value = True
                                mock_project_init.return_value = True
                                mock_run.return_value = Mock(
                                    returncode=0,
                                    stdout='[{"name": "Postgres"}]',
                                    stderr="",
                                )
                                mock_link.side_effect = ValueError(
                                    "Railway CLI returned success with non-empty output "
                                    "but no KEY=VALUE pairs could be parsed."
                                )

                                result = runner.invoke(railway)

                                assert result.exit_code == 1
                                assert (
                                    "Railway CLI returned success with non-empty output"
                                    in result.output
                                )

    def test_railway_derives_project_name_from_cwd(self):
        """Without --project-name, railway derives service name from CWD."""
        runner = CliRunner()

        with mock_preflight_checks():
            with patch(
                "quickscale_cli.utils._railway_cli.is_railway_cli_installed"
            ) as mock_installed:
                with patch(
                    "quickscale_cli.utils._railway_cli.is_railway_authenticated"
                ) as mock_auth:
                    with patch(
                        "quickscale_cli.utils._railway_cli.is_railway_project_initialized"
                    ) as mock_project_init:
                        with patch(
                            "quickscale_cli.utils._railway_cli.run_railway_command"
                        ) as mock_run:
                            with patch(
                                "quickscale_cli.utils._railway_cli.deploy_railway_service"
                            ) as mock_deploy:
                                with patch(
                                    "quickscale_cli.utils._railway_cli.set_railway_variables_batch"
                                ) as mock_batch_set:
                                    with patch(
                                        "quickscale_cli.utils._railway_project.generate_django_secret_key"
                                    ) as mock_secret:
                                        with patch(
                                            "quickscale_cli.utils._railway_project.generate_railway_domain"
                                        ) as mock_domain:
                                            mock_installed.return_value = True
                                            mock_auth.return_value = True
                                            mock_project_init.return_value = True
                                            mock_run.return_value = Mock(
                                                returncode=0,
                                                stdout='[{"name": "Postgres"}]',
                                                stderr="",
                                            )
                                            mock_deploy.return_value = Mock(
                                                returncode=0,
                                                stdout="Deployment started",
                                                stderr="",
                                            )
                                            mock_batch_set.return_value = (True, [])
                                            mock_secret.return_value = "test-secret-key"
                                            mock_domain.return_value = "https://myapp-production-abc123.up.railway.app"

                                            # No --project-name — should fall back to CWD name
                                            with patch.object(
                                                Path,
                                                "cwd",
                                                return_value=_isolated_project_path(
                                                    "cwd-derived-app"
                                                ),
                                            ):
                                                result = runner.invoke(railway)

                                            assert result.exit_code == 0
                                            assert (
                                                "Deployment process completed successfully!"
                                                in result.output
                                            )

    def test_railway_settings_refusal_blocks_the_upload(self):
        """A settings-step refusal stops before source submission."""
        runner = CliRunner()
        project = _isolated_project_path()

        with (
            patch(
                "quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"
            ),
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
                return_value="myapp.up.railway.app",
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._configure_env_vars_step"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._prove_railway_target",
                return_value=_railway_link(),
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._apply_service_settings_step",
                side_effect=click.ClickException("settings refused"),
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._deploy_app_step"
            ) as deploy_step,
            patch.object(Path, "cwd", return_value=project),
        ):
            result = runner.invoke(railway, ["--project-name", "myapp"])

        assert result.exit_code == 1
        assert "settings refused" in result.output
        deploy_step.assert_not_called()

    @pytest.mark.parametrize(
        ("plan_output", "match"),
        [
            (
                json.dumps(
                    {
                        "ok": True,
                        "diagnostics": [],
                        "changeSet": {
                            "changes": [
                                {
                                    "kind": "variable.delete",
                                    "severity": "destructive",
                                    "summary": "Delete variable myapp.SECRET_KEY",
                                    "details": [],
                                }
                            ]
                        },
                    }
                ),
                "would delete a variable",
            ),
            (
                "unrecognised plan shape\n",
                "cannot prove safe",
            ),
        ],
    )
    def test_railway_plan_refusal_reaches_the_upload_boundary(self, plan_output, match):
        """The real settings step stops the command before any upload."""
        with _settings_refusal_command(
            plan_output, _isolated_project_path()
        ) as deploy_step:
            result = CliRunner().invoke(railway, ["--project-name", "myapp"])

        assert result.exit_code == 1
        assert match in result.output
        deploy_step.assert_not_called()

    def test_settings_apply_runs_after_env_configuration(self):
        """IaC apply follows the variable writes, so its possible deployment
        never precedes the prerequisites a deployment needs."""
        order: list[str] = []

        def record(name):
            def _record(*args, **kwargs):
                order.append(name)
                return _railway_link() if name == "settings" else None

            return _record

        runner = CliRunner()
        project = _isolated_project_path()
        with (
            patch(
                "quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"
            ),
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
                return_value="myapp.up.railway.app",
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._configure_env_vars_step",
                side_effect=record("env"),
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._prove_railway_target",
                return_value=_railway_link(),
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._apply_service_settings_step",
                side_effect=record("settings"),
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._deploy_app_step",
                side_effect=record("upload"),
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._verify_deployment_step",
                return_value=True,
            ),
            patch("quickscale_cli.commands._deploy_service_config._display_summary"),
            patch.object(Path, "cwd", return_value=project),
        ):
            result = runner.invoke(railway, ["--project-name", "myapp"])

        assert result.exit_code == 0, result.output
        assert order == ["env", "settings", "upload"]

    def test_project_name_override_mismatch_refuses_before_remote_setup(self):
        """A non-default --project-name conflicting with the IaC service
        refuses before project init or any other remote setup."""
        project = _isolated_project_path()
        with (
            patch(
                "quickscale_cli.commands._deploy_steps._init_railway_project_step"
            ) as init_step,
            patch(
                "quickscale_cli.commands._deploy_steps._setup_postgres_step"
            ) as postgres_step,
            patch.object(Path, "cwd", return_value=project),
        ):
            result = CliRunner().invoke(railway, ["--project-name", "preview"])

        assert result.exit_code == 1
        assert "declares the service 'myapp'" in result.output
        init_step.assert_not_called()
        postgres_step.assert_not_called()

    def test_malformed_iac_refuses_before_remote_setup(self):
        """A syntax-broken IaC file refuses before project/service setup."""
        project = _isolated_project_path()
        (project / ".railway" / "railway.py").write_text(
            'service("myapp", start="./start.sh"\n', encoding="utf-8"
        )
        with (
            patch(
                "quickscale_cli.commands._deploy_steps._init_railway_project_step"
            ) as init_step,
            patch(
                "quickscale_cli.commands._deploy_steps._setup_postgres_step"
            ) as postgres_step,
            patch.object(Path, "cwd", return_value=project),
        ):
            result = CliRunner().invoke(railway, ["--project-name", "myapp"])

        assert result.exit_code == 1
        assert "not valid Python" in result.output
        init_step.assert_not_called()
        postgres_step.assert_not_called()

    def test_undecodable_iac_refuses_before_remote_setup(self):
        """An undecodable IaC file refuses with a UTF-8 error, not a traceback.

        The emitted retry preserves the invocation's adoption flags:
        restoring only the IaC file and executing the parsed retry passes
        the real vintage gate to the stubbed first preflight step.
        """
        from test_contract_vintage_enforcement import (
            _DECLARED_STEP_IDS,
            _state,
            _write_iac_service,
            _write_lockstep_pins,
        )

        from quickscale_core.schema.state_schema import StateManager

        project = _isolated_project_path()
        StateManager(project).save(
            _state("0.90.0", modules=(), adopted_steps=_DECLARED_STEP_IDS)
        )
        _write_lockstep_pins(project)
        (project / ".railway" / "railway.py").write_bytes(b"\xff\xfe service(")
        with (
            patch(
                "quickscale_cli.commands._deploy_steps._init_railway_project_step"
            ) as init_step,
            patch(
                "quickscale_cli.commands._deploy_steps._setup_postgres_step"
            ) as postgres_step,
            patch.object(Path, "cwd", return_value=project),
        ):
            result = CliRunner().invoke(
                railway, ["--project-name", "myapp", "--confirm-contract-adoption"]
            )

        assert result.exit_code == 1
        assert "not valid UTF-8" in result.output
        assert (
            "quickscale deploy railway --project-name myapp "
            "--confirm-contract-adoption" in result.output
        )
        init_step.assert_not_called()
        postgres_step.assert_not_called()

        _write_iac_service(project, "myapp")
        emitted_match = re.search(
            r"then re-run '(quickscale deploy railway --project-name myapp[^']*)'",
            result.output,
        )
        assert emitted_match is not None, result.output
        retry_args = shlex.split(emitted_match.group(1))[3:]
        first_step = Mock()
        with (
            patch(
                "quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step",
                first_step,
            ),
            patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
            patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
            patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
            patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
            patch("quickscale_cli.commands._deploy_steps._ensure_railway_auth_step"),
            patch("quickscale_cli.commands._deploy_steps._init_railway_project_step"),
            patch(
                "quickscale_cli.commands._deploy_steps._app_service_exists_step",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._deploy_steps._setup_postgres_step",
                return_value="Postgres",
            ),
            patch("quickscale_cli.commands._deploy_steps._create_app_service_step"),
            patch(
                "quickscale_cli.commands._deploy_steps._link_database_step",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._deploy_steps._generate_domain_step",
                return_value="myapp.up.railway.app",
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._configure_env_vars_step"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._refuse_unbootable_service_configuration"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._apply_service_settings_step",
                return_value=Mock(),
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._prove_railway_target",
                return_value=Mock(),
            ),
            patch("quickscale_cli.commands._deploy_service_config._deploy_app_step"),
            patch(
                "quickscale_cli.commands._deploy_service_config._verify_deployment_step",
                return_value=True,
            ),
            patch("quickscale_cli.commands._deploy_service_config._display_summary"),
            patch.object(Path, "cwd", return_value=project),
        ):
            retried = CliRunner().invoke(railway, retry_args)

        assert retried.exit_code == 0, retried.output
        first_step.assert_called_once()

    def test_source_clear_retry_preserves_the_acknowledge_flag(self):
        """The emitted source-clear retry keeps its adoption flag and works.

        After the operator detaches the source, executing the parsed
        retry (still carrying ``--acknowledge-contract-vintage``) passes
        the real vintage gate and the real settings step to completion
        against the stubbed plan/apply/readback boundary.
        """
        from test_contract_vintage_enforcement import (
            _DECLARED_STEP_IDS,
            _state,
            _write_iac_service,
            _write_lockstep_pins,
        )

        from quickscale_core.schema.state_schema import StateManager

        project = _isolated_project_path()
        StateManager(project).save(
            _state("0.90.0", modules=(), adopted_steps=_DECLARED_STEP_IDS)
        )
        _write_lockstep_pins(project)
        _write_iac_service(project, "myapp")

        source_clear = {
            "kind": "resource.update",
            "severity": "safe",
            "summary": "Update myapp source.repo, source.type",
            "details": [
                'source.repo ("owner/repo" \u2192 null)',
                'source.type ("github" \u2192 null)',
            ],
        }
        safe_update = {
            "kind": "resource.update",
            "severity": "safe",
            "summary": "Update service myapp",
            "details": ['deploy.startCommand ("./old-start.sh" \u2192 "./start.sh")'],
        }
        plans = iter(
            [
                json.dumps(
                    {
                        "ok": True,
                        "diagnostics": [],
                        "changeSet": {"changes": [source_clear]},
                    }
                ),
                json.dumps(
                    {
                        "ok": True,
                        "diagnostics": [],
                        "changeSet": {"changes": [safe_update]},
                    }
                ),
            ]
        )

        def fake_run(args, timeout=60, **kwargs):
            if args[:2] == ["config", "plan"]:
                return Mock(returncode=0, stdout=next(plans), stderr="")
            if args[:2] == ["config", "apply"]:
                return Mock(returncode=0, stdout="Applied.", stderr="")
            if args[0] == "api":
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

        first_step = Mock()
        with (
            patch(
                "quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step",
                first_step,
            ),
            patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
            patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
            patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
            patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
            patch("quickscale_cli.commands._deploy_steps._ensure_railway_auth_step"),
            patch("quickscale_cli.commands._deploy_steps._init_railway_project_step"),
            patch(
                "quickscale_cli.commands._deploy_steps._app_service_exists_step",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._deploy_steps._setup_postgres_step",
                return_value="Postgres",
            ),
            patch("quickscale_cli.commands._deploy_steps._create_app_service_step"),
            patch(
                "quickscale_cli.commands._deploy_steps._link_database_step",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._deploy_steps._generate_domain_step",
                return_value="myapp.up.railway.app",
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._configure_env_vars_step"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._refuse_unbootable_service_configuration"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._prove_railway_target",
                return_value=_railway_link(),
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._railway_cli.run_railway_command",
                side_effect=fake_run,
            ),
            patch("quickscale_cli.commands._deploy_service_config._deploy_app_step"),
            patch(
                "quickscale_cli.commands._deploy_service_config._verify_deployment_step",
                return_value=True,
            ),
            patch("quickscale_cli.commands._deploy_service_config._display_summary"),
            patch.object(Path, "cwd", return_value=project),
        ):
            refused = CliRunner().invoke(
                railway, ["--project-name", "myapp", "--acknowledge-contract-vintage"]
            )
            assert refused.exit_code == 1, refused.output
            assert "Detach the GitHub source" in refused.output
            emitted_match = re.search(
                r"then re-run '(quickscale deploy railway --project-name myapp[^']*)'",
                refused.output,
            )
            assert emitted_match is not None, refused.output
            retry_args = shlex.split(emitted_match.group(1))[3:]
            assert "--acknowledge-contract-vintage" in retry_args
            retried = CliRunner().invoke(railway, retry_args)

        assert retried.exit_code == 0, retried.output
        assert first_step.call_count == 2

    def test_staged_retry_preserves_the_acknowledge_flag_and_uploads(self):
        """The staged-patch retry keeps its adoption flag and then uploads.

        The public command runs with ``--acknowledge-contract-vintage``
        against a staged readback, refuses before any upload, and prints
        a retry that still carries the flag; executing that retry after
        the patch lands passes the real vintage gate and the real
        settings step and only then reaches the upload.
        """
        from test_contract_vintage_enforcement import (
            _DECLARED_STEP_IDS,
            _state,
            _write_iac_service,
            _write_lockstep_pins,
        )

        from quickscale_core.schema.state_schema import StateManager

        project = _isolated_project_path()
        StateManager(project).save(
            _state("0.90.0", modules=(), adopted_steps=_DECLARED_STEP_IDS)
        )
        _write_lockstep_pins(project)
        _write_iac_service(project, "myapp")

        safe_update = {
            "kind": "resource.update",
            "severity": "safe",
            "summary": "Update service myapp",
            "details": ['deploy.startCommand ("./old-start.sh" → "./start.sh")'],
        }
        plan_output = json.dumps(
            {
                "ok": True,
                "diagnostics": [],
                "changeSet": {"changes": [safe_update]},
            }
        )
        readbacks = iter(["./old-start.sh", "./start.sh"])

        def fake_run(args, timeout=60, **kwargs):
            if args[:2] == ["config", "plan"]:
                return Mock(returncode=0, stdout=plan_output, stderr="")
            if args[:2] == ["config", "apply"]:
                return Mock(returncode=0, stdout="Applied.", stderr="")
            if args[0] == "api":
                instance = {
                    "id": "instance-id",
                    "serviceId": "service-id",
                    "environmentId": "environment-id",
                    "serviceName": "myapp",
                    "startCommand": next(readbacks),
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

        first_step = Mock()
        with (
            patch(
                "quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step",
                first_step,
            ),
            patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
            patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
            patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
            patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
            patch("quickscale_cli.commands._deploy_steps._ensure_railway_auth_step"),
            patch("quickscale_cli.commands._deploy_steps._init_railway_project_step"),
            patch(
                "quickscale_cli.commands._deploy_steps._app_service_exists_step",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._deploy_steps._setup_postgres_step",
                return_value="Postgres",
            ),
            patch("quickscale_cli.commands._deploy_steps._create_app_service_step"),
            patch(
                "quickscale_cli.commands._deploy_steps._link_database_step",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._deploy_steps._generate_domain_step",
                return_value="myapp.up.railway.app",
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._configure_env_vars_step"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._refuse_unbootable_service_configuration"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._prove_railway_target",
                return_value=_railway_link(),
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._railway_cli.run_railway_command",
                side_effect=fake_run,
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._deploy_app_step"
            ) as deploy_step,
            patch(
                "quickscale_cli.commands._deploy_service_config._verify_deployment_step",
                return_value=True,
            ),
            patch("quickscale_cli.commands._deploy_service_config._display_summary"),
            patch.object(Path, "cwd", return_value=project),
        ):
            refused = CliRunner().invoke(
                railway, ["--project-name", "myapp", "--acknowledge-contract-vintage"]
            )
            assert refused.exit_code == 1, refused.output
            assert "staged a patch" in refused.output
            deploy_step.assert_not_called()
            emitted_match = re.search(
                r"then re-run '(quickscale deploy railway --project-name myapp[^']*)'",
                refused.output,
            )
            assert emitted_match is not None, refused.output
            retry_args = shlex.split(emitted_match.group(1))[3:]
            assert "--acknowledge-contract-vintage" in retry_args
            retried = CliRunner().invoke(railway, retry_args)

        assert retried.exit_code == 0, retried.output
        deploy_step.assert_called_once()
        assert first_step.call_count == 2

    def test_legacy_config_file_retry_preserves_the_acknowledge_flag(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        """The legacy-file refusal's retry keeps its adoption flag and works.

        Removing the legacy root file and executing the parsed retry
        (still carrying ``--acknowledge-contract-vintage``) passes the
        real vintage gate to the stubbed first preflight step.
        """
        from test_contract_vintage_enforcement import (
            _DECLARED_STEP_IDS,
            _state,
            _write_iac_service,
            _write_lockstep_pins,
        )

        from quickscale_core.schema.state_schema import StateManager

        project = _isolated_project_path()
        StateManager(project).save(
            _state("0.90.0", modules=(), adopted_steps=_DECLARED_STEP_IDS)
        )
        _write_lockstep_pins(project)
        _write_iac_service(project, "myapp")
        (project / "railway.json").write_text(
            '{"$schema": "https://railway.com/railway.schema.json"}\n',
            encoding="utf-8",
        )
        monkeypatch.chdir(project)
        with patch(
            "quickscale_cli.utils._railway_project.check_uncommitted_changes",
            return_value=(False, ""),
        ):
            refused = CliRunner().invoke(
                railway, ["--project-name", "myapp", "--acknowledge-contract-vintage"]
            )

        assert refused.exit_code == 1, refused.output
        assert "railway.json is present" in refused.output
        emitted_match = re.search(
            r"re-run '(quickscale deploy railway --project-name myapp[^']*)'",
            refused.output,
        )
        assert emitted_match is not None, refused.output
        retry_args = shlex.split(emitted_match.group(1))[3:]
        assert "--acknowledge-contract-vintage" in retry_args

        (project / "railway.json").unlink()
        first_step = Mock()
        with (
            patch(
                "quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step",
                first_step,
            ),
            patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
            patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
            patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
            patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
            patch("quickscale_cli.commands._deploy_steps._ensure_railway_auth_step"),
            patch("quickscale_cli.commands._deploy_steps._init_railway_project_step"),
            patch(
                "quickscale_cli.commands._deploy_steps._app_service_exists_step",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._deploy_steps._setup_postgres_step",
                return_value="Postgres",
            ),
            patch("quickscale_cli.commands._deploy_steps._create_app_service_step"),
            patch(
                "quickscale_cli.commands._deploy_steps._link_database_step",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._deploy_steps._generate_domain_step",
                return_value="myapp.up.railway.app",
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._configure_env_vars_step"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._refuse_unbootable_service_configuration"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._apply_service_settings_step",
                return_value=Mock(),
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._prove_railway_target",
                return_value=Mock(),
            ),
            patch("quickscale_cli.commands._deploy_service_config._deploy_app_step"),
            patch(
                "quickscale_cli.commands._deploy_service_config._verify_deployment_step",
                return_value=True,
            ),
            patch("quickscale_cli.commands._deploy_service_config._display_summary"),
            patch.object(Path, "cwd", return_value=project),
        ):
            retried = CliRunner().invoke(railway, retry_args)

        assert retried.exit_code == 0, retried.output
        first_step.assert_called_once()

    def test_missing_iac_refuses_before_remote_setup(self):
        """A missing IaC file refuses before project/service setup.

        Supplying the missing contract witnesses and executing the emitted
        retry then passes the real vintage gate to the first preflight step.
        """
        from test_contract_vintage_enforcement import (
            _DECLARED_STEP_IDS,
            _state,
            _write_iac_service,
            _write_lockstep_pins,
        )

        from quickscale_core.schema.state_schema import StateManager

        project = _isolated_project_path()
        # Seed the recorded state and lockstep pin proof before the refusal,
        # so the refusal comes from the real gate passing and then the IaC
        # check refusing; the retry below then restores only the IaC file
        # and keeps state and pins fixed.
        StateManager(project).save(
            _state("0.90.0", modules=(), adopted_steps=_DECLARED_STEP_IDS)
        )
        _write_lockstep_pins(project)
        (project / ".railway" / "railway.py").unlink()
        with (
            patch(
                "quickscale_cli.commands._deploy_steps._init_railway_project_step"
            ) as init_step,
            patch(
                "quickscale_cli.commands._deploy_steps._setup_postgres_step"
            ) as postgres_step,
            patch.object(Path, "cwd", return_value=project),
        ):
            result = CliRunner().invoke(railway, ["--project-name", "myapp"])
            confirmed = CliRunner().invoke(
                railway, ["--project-name", "myapp", "--confirm-contract-adoption"]
            )

        assert result.exit_code == 1
        assert "IaC file .railway/railway.py is missing" in result.output
        assert "--project-name myapp" in result.output
        assert confirmed.exit_code == 1
        assert "--project-name myapp --confirm-contract-adoption" in confirmed.output
        init_step.assert_not_called()
        postgres_step.assert_not_called()

        # Restore only the missing witness — the IaC file carrying the
        # contract's declared import marker — then parse the retry the
        # refusal printed to the operator and execute exactly that command
        # through the real vintage gate. Every step after the first
        # preflight check is stubbed, so the retry stops at that boundary.
        _write_iac_service(project, "myapp")
        emitted_match = re.search(
            r"then re-run '(quickscale deploy railway [^']*)'", result.output
        )
        assert emitted_match is not None, result.output
        emitted_command = shlex.split(emitted_match.group(1))
        assert emitted_command[:3] == ["quickscale", "deploy", "railway"]
        retry_args = emitted_command[3:]
        first_step = Mock()
        with (
            patch(
                "quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step",
                first_step,
            ),
            patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
            patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
            patch("quickscale_cli.commands._deploy_steps._check_poetry_lock_step"),
            patch("quickscale_cli.commands._deploy_steps._ensure_railway_cli_step"),
            patch("quickscale_cli.commands._deploy_steps._ensure_railway_auth_step"),
            patch("quickscale_cli.commands._deploy_steps._init_railway_project_step"),
            patch(
                "quickscale_cli.commands._deploy_steps._app_service_exists_step",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._deploy_steps._setup_postgres_step",
                return_value="Postgres",
            ),
            patch("quickscale_cli.commands._deploy_steps._create_app_service_step"),
            patch(
                "quickscale_cli.commands._deploy_steps._link_database_step",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._deploy_steps._generate_domain_step",
                return_value="myapp.up.railway.app",
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._configure_env_vars_step"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._refuse_unbootable_service_configuration"
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._apply_service_settings_step",
                return_value=Mock(),
            ),
            patch(
                "quickscale_cli.commands._deploy_service_config._prove_railway_target",
                return_value=Mock(),
            ),
            patch("quickscale_cli.commands._deploy_service_config._deploy_app_step"),
            patch(
                "quickscale_cli.commands._deploy_service_config._verify_deployment_step",
                return_value=True,
            ),
            patch("quickscale_cli.commands._deploy_service_config._display_summary"),
            patch.object(Path, "cwd", return_value=project),
        ):
            retried = CliRunner().invoke(railway, retry_args)

        assert retried.exit_code == 0, retried.output
        first_step.assert_called_once()


def _lock_repair_refusal_tokens(
    tmp_path: Path,
    adopted_steps: tuple[str, ...],
    *,
    project_contract: str | None = "0.91.0",
    contract_version: str | None = None,
) -> str:
    """Return the post-lock-repair refusal for a state recording *adopted_steps*."""
    from test_contract_vintage_enforcement import _state

    from quickscale_cli.commands.deployment_commands import (
        _verify_package_proof_after_lock_repair,
    )

    state = _state(project_contract, modules=(), adopted_steps=adopted_steps)
    if contract_version is not None:
        state.project.contract_version = contract_version
    with pytest.raises(click.ClickException) as excinfo:
        _verify_package_proof_after_lock_repair(
            state, tmp_path, acknowledged=False, confirming=False
        )
    return str(excinfo.value)


def _lock_repair_bullet_ids(message: str) -> list[str]:
    return [
        line.strip()[2:].split(":", 1)[0]
        for line in message.splitlines()
        if line.strip().startswith("\u2022 ")
    ]


def _active_package_steps(project_contract: str | None = "0.91.0") -> list:
    from quickscale_cli.commands.contract_vintage import (
        active_contract_steps,
        load_direct_upgrade_floor,
    )
    from quickscale_core.manifest.loader import load_project_contract_vintage

    active = active_contract_steps(
        load_project_contract_vintage().steps,
        project_contract,
        load_direct_upgrade_floor(),
    )
    return [step for step in active if step.step_class == "package"]


def test_lock_repair_proof_lists_each_package_step_once_for_both_token_forms(
    tmp_path: Path,
) -> None:
    """Release-keyed and legacy tokens credit a package step identically.

    The recorded step with a broken pin proof is listed once, ahead of the
    unrecorded package steps in declaration order, whichever token form the
    ledger records; an unrecorded step is listed once in declaration order.
    """
    from quickscale_cli.commands._contract_vintage_tokens import (
        project_step_version_key,
    )

    package_steps = _active_package_steps()
    assert package_steps
    recorded = package_steps[0]

    keyed = _lock_repair_refusal_tokens(tmp_path, (project_step_version_key(recorded),))
    legacy = _lock_repair_refusal_tokens(tmp_path, (recorded.id,))
    unrecorded = _lock_repair_refusal_tokens(tmp_path, ())

    expected = [step.id for step in package_steps]
    assert _lock_repair_bullet_ids(keyed) == expected
    assert _lock_repair_bullet_ids(legacy) == expected
    assert keyed == legacy
    assert _lock_repair_bullet_ids(unrecorded) == expected


def test_lock_repair_proof_orders_failures_by_declaration_with_late_recorded_step(
    tmp_path: Path,
) -> None:
    """A recorded last package step does not jump ahead of unrecorded earlier steps."""
    from quickscale_cli.commands._contract_vintage_tokens import (
        project_step_version_key,
    )

    package_steps = _active_package_steps()
    recorded = package_steps[-1]

    keyed = _lock_repair_refusal_tokens(tmp_path, (project_step_version_key(recorded),))

    assert _lock_repair_bullet_ids(keyed) == [step.id for step in package_steps]


@pytest.mark.parametrize(
    ("contract_version", "retired_expected"),
    [("0.91.0", False), (None, True)],
)
def test_lock_repair_proof_window_for_absent_recorded_contract(
    tmp_path: Path,
    contract_version: str | None,
    retired_expected: bool,
) -> None:
    """Absent marker: a covering scalar retires pre-floor steps; without it they stay."""
    from quickscale_cli.commands._contract_vintage_tokens import (
        project_step_version_key,
    )

    windowed_pair = _active_package_steps("0.91.0")
    all_steps_pair = _active_package_steps(None)
    retired_ids = {s.id for s in all_steps_pair} - {s.id for s in windowed_pair}
    assert retired_ids
    recorded = windowed_pair[0]
    retired_recorded = next(s for s in all_steps_pair if s.id in retired_ids)

    message = _lock_repair_refusal_tokens(
        tmp_path,
        (
            project_step_version_key(recorded),
            project_step_version_key(retired_recorded),
        ),
        project_contract=None,
        contract_version=contract_version,
    )
    bullets = _lock_repair_bullet_ids(message)

    if retired_expected:
        assert bullets == [step.id for step in all_steps_pair]
        assert retired_ids <= set(bullets)
    else:
        assert bullets == [step.id for step in windowed_pair]
        assert not retired_ids & set(bullets)


def test_lock_repair_ordering_holds_through_the_deploy_command(tmp_path: Path) -> None:
    """The deploy command lists lock-repair failures in declaration order.

    The last package step is the recorded one; on the simulated approved
    repair branch the refusal the command prints names each package step
    once, in declaration order.
    """
    from test_contract_vintage_enforcement import _state

    from quickscale_cli.commands._contract_vintage_tokens import (
        project_step_version_key,
    )
    from quickscale_core.schema.state_schema import StateManager

    project = _isolated_project_path()
    package_steps = _active_package_steps()
    recorded = package_steps[-1]
    StateManager(project).save(
        _state(
            "0.91.0",
            modules=(),
            adopted_steps=(project_step_version_key(recorded),),
        )
    )
    with (
        patch("quickscale_cli.commands._deploy_steps._check_uncommitted_changes_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_railway_files_step"),
        patch("quickscale_cli.commands._deploy_steps._verify_dependencies_step"),
        patch(
            "quickscale_cli.commands._deploy_steps._check_poetry_lock_step",
            return_value=b"repaired-lock",
        ),
        patch.object(Path, "cwd", return_value=project),
    ):
        result = CliRunner().invoke(
            railway, ["--project-name", "myapp", "--confirm-contract-adoption"]
        )

    assert result.exit_code == 1
    assert "effective pin proof no longer holds" in result.output
    assert _lock_repair_bullet_ids(result.output) == [step.id for step in package_steps]
