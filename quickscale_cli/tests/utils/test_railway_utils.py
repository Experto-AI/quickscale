"""Tests for railway_utils module."""

import os
import quickscale_cli.utils._railway_cli as _railway_cli
import quickscale_cli.utils._railway_project as _railway_project
import subprocess
from unittest.mock import Mock, patch

import pytest

from quickscale_cli.utils._railway_cli import (
    RailwayLinkState,
    _compare_versions,
    check_railway_cli_version,
    deploy_railway_service,
    get_railway_cli_version,
    get_railway_link_state,
    get_railway_project_info,
    install_railway_cli,
    is_npm_installed,
    is_railway_authenticated,
    is_railway_cli_installed,
    is_railway_project_initialized,
    login_railway_cli_browserless,
    run_railway_command,
    set_railway_variable,
    set_railway_variables_batch,
    upgrade_railway_cli,
)
from quickscale_cli.utils._railway_poetry import (
    check_poetry_lock_consistency,
    fix_poetry_lock,
)
from quickscale_cli.utils._railway_project import (
    check_uncommitted_changes,
    generate_django_secret_key,
    get_app_service_name,
    get_deployment_url,
    get_railway_variables,
    get_railway_variable_definition,
    has_railway_link_marker,
    link_database_to_service,
    verify_dockerfile,
    verify_no_railway_config_file,
    verify_railway_dependencies,
)


class TestIsRailwayCliInstalled:
    """Tests for is_railway_cli_installed function."""

    def test_railway_cli_installed_returns_true(self):
        """Test that Railway CLI installed returns True."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            assert is_railway_cli_installed() is True
            mock_run.assert_called_once()

    def test_railway_cli_not_found_returns_false(self):
        """Test that Railway CLI not found returns False."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError()
            assert is_railway_cli_installed() is False

    def test_railway_cli_timeout_returns_false(self):
        """Test that Railway CLI timeout returns False."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("railway", 5)
            assert is_railway_cli_installed() is False


class TestCompareVersions:
    """Tests for _compare_versions helper function."""

    def test_version1_greater_than_version2(self):
        """Test that comparison returns 1 when version1 > version2."""
        assert _compare_versions("3.5.0", "3.0.0") == 1
        assert _compare_versions("4.0.0", "3.9.9") == 1
        assert _compare_versions("3.0.1", "3.0.0") == 1

    def test_version1_less_than_version2(self):
        """Test that comparison returns -1 when version1 < version2."""
        assert _compare_versions("3.0.0", "3.5.0") == -1
        assert _compare_versions("2.9.9", "3.0.0") == -1
        assert _compare_versions("3.0.0", "3.0.1") == -1

    def test_versions_equal(self):
        """Test that comparison returns 0 when versions are equal."""
        assert _compare_versions("3.0.0", "3.0.0") == 0
        assert _compare_versions("4.1.5", "4.1.5") == 0

    def test_major_version_difference(self):
        """Test comparison with major version differences."""
        assert _compare_versions("5.0.0", "4.9.9") == 1
        assert _compare_versions("3.0.0", "4.0.0") == -1

    def test_minor_version_difference(self):
        """Test comparison with minor version differences."""
        assert _compare_versions("3.5.0", "3.4.9") == 1
        assert _compare_versions("3.3.0", "3.4.0") == -1

    def test_patch_version_difference(self):
        """Test comparison with patch version differences."""
        assert _compare_versions("3.0.2", "3.0.1") == 1
        assert _compare_versions("3.0.1", "3.0.2") == -1


class TestCheckRailwayCliVersion:
    """Tests for check_railway_cli_version function."""

    def test_version_meets_minimum(self):
        """Test that version check passes when CLI version meets minimum."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="railway 3.5.0")
            assert check_railway_cli_version("3.0.0") is True

    def test_version_below_minimum(self):
        """Test that version check fails when CLI version below minimum."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="railway 2.5.0")
            assert check_railway_cli_version("3.0.0") is False

    def test_version_exact_match(self):
        """Test that version check passes for exact version match."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="railway 3.0.0")
            assert check_railway_cli_version("3.0.0") is True

    def test_default_minimum_requires_the_config_command(self):
        """The deploy needs railway config IaC, verified from 5.78.0."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="railway 5.78.0")
            assert check_railway_cli_version() is True
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="railway 5.77.1")
            assert check_railway_cli_version() is False

    def test_version_check_fails_on_error(self):
        """Test that version check fails when Railway CLI not available."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError()
            assert check_railway_cli_version("3.0.0") is False

    def test_version_output_malformed(self):
        """Test that version check fails with malformed output."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="invalid output")
            assert check_railway_cli_version("3.0.0") is False


class TestIsRailwayAuthenticated:
    """Tests for is_railway_authenticated function."""

    def test_authenticated_returns_true(self):
        """Test that authenticated user returns True."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            assert is_railway_authenticated() is True

    def test_not_authenticated_returns_false(self):
        """Test that non-authenticated user returns False."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.CalledProcessError(1, "railway")
            assert is_railway_authenticated() is False

    def test_railway_not_found_returns_false(self):
        """Test that Railway CLI not found returns False."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError()
            assert is_railway_authenticated() is False


class TestIsRailwayProjectInitialized:
    """Tests for is_railway_project_initialized function."""

    def test_linked_directory_without_railway_marker_returns_true(
        self, tmp_path, monkeypatch
    ):
        """Railway CLI 5.x links live in user config, not a .railway marker."""
        monkeypatch.chdir(tmp_path)
        assert not (tmp_path / ".railway").exists()
        completed = Mock(returncode=0, stdout='{"id": "project-1"}')

        with patch.object(
            _railway_cli, "run_railway_command", return_value=completed
        ) as runner:
            assert is_railway_project_initialized() is True

        runner.assert_called_once_with(["status", "--json"], timeout=10)

    def test_project_not_initialized_returns_false(self, tmp_path, monkeypatch):
        """A non-zero status reports an unlinked directory."""
        monkeypatch.chdir(tmp_path)
        completed = Mock(
            returncode=1,
            stdout="",
            stderr="No linked project found. Run railway link to connect.",
        )

        with patch.object(_railway_cli, "run_railway_command", return_value=completed):
            assert is_railway_project_initialized() is False

    def test_legacy_marker_does_not_replace_live_state(self, tmp_path, monkeypatch):
        """A stale .railway directory is not evidence of a live link."""
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".railway").mkdir()
        completed = Mock(returncode=1, stdout="No linked project found.")

        with patch.object(_railway_cli, "run_railway_command", return_value=completed):
            assert is_railway_project_initialized() is False

    def test_cli_not_found_refuses_to_treat_directory_as_unlinked(self):
        """A missing CLI cannot read the live link state."""
        with patch.object(
            _railway_cli,
            "run_railway_command",
            side_effect=FileNotFoundError("Railway CLI not found"),
        ):
            with pytest.raises(ValueError, match="not available to read the live link"):
                is_railway_project_initialized()

    def test_timeout_refuses_to_treat_directory_as_unlinked(self):
        """A status timeout must not authorize initialization."""
        with patch.object(
            _railway_cli, "run_railway_command", side_effect=TimeoutError("timed out")
        ):
            with pytest.raises(ValueError, match="timed out without reporting"):
                is_railway_project_initialized()

    def test_empty_object_refuses_to_treat_directory_as_unlinked(self):
        """A successful status without link evidence must not authorize init."""
        completed = Mock(returncode=0, stdout="{}")

        with patch.object(_railway_cli, "run_railway_command", return_value=completed):
            with pytest.raises(ValueError, match="reported an empty object"):
                is_railway_project_initialized()

    def test_unreadable_status_refuses_to_treat_directory_as_unlinked(self):
        """A failed status that is not an unlinked report must not trigger init."""
        completed = Mock(
            returncode=1,
            stdout="",
            stderr="Unauthorized. Please run railway login",
        )

        with patch.object(_railway_cli, "run_railway_command", return_value=completed):
            with pytest.raises(ValueError, match="without reporting an unlinked"):
                is_railway_project_initialized()

    def test_malformed_json_refuses_to_treat_directory_as_unlinked(self):
        """A successful status with unreadable JSON must not trigger init."""
        completed = Mock(returncode=0, stdout="not json")

        with patch.object(_railway_cli, "run_railway_command", return_value=completed):
            with pytest.raises(ValueError, match="JSON output could not be parsed"):
                is_railway_project_initialized()

    @pytest.mark.parametrize("payload", ["[]", "null", '"project"'])
    def test_non_object_json_refuses_to_treat_directory_as_unlinked(self, payload):
        """A linked status payload is an object; other shapes are format drift."""
        completed = Mock(returncode=0, stdout=payload)

        with patch.object(_railway_cli, "run_railway_command", return_value=completed):
            with pytest.raises(ValueError, match="was not an object"):
                is_railway_project_initialized()


class TestGetRailwayLinkState:
    """The shared apply link read separates confirmed absence from unknown."""

    def test_linked_at_explicit_path_reads_status_there(self, tmp_path):
        completed = Mock(returncode=0, stdout='{"id": "project-1"}')
        with patch.object(
            _railway_cli, "run_railway_command", return_value=completed
        ) as runner:
            assert get_railway_link_state(tmp_path) is RailwayLinkState.LINKED

        runner.assert_called_once_with(["status", "--json"], timeout=10, cwd=tmp_path)

    def test_initialized_at_explicit_path_reads_status_there(self, tmp_path):
        completed = Mock(returncode=0, stdout='{"id": "project-1"}')
        with patch.object(
            _railway_cli, "run_railway_command", return_value=completed
        ) as runner:
            assert is_railway_project_initialized(tmp_path) is True

        runner.assert_called_once_with(["status", "--json"], timeout=10, cwd=tmp_path)

    def test_explicit_unlinked_report_is_confirmed_absence(self, tmp_path):
        completed = Mock(returncode=1, stdout="", stderr="No linked project found.")
        with patch.object(_railway_cli, "run_railway_command", return_value=completed):
            assert get_railway_link_state(tmp_path) is RailwayLinkState.UNLINKED

    def test_timeout_is_unknown(self, tmp_path):
        with patch.object(
            _railway_cli, "run_railway_command", side_effect=TimeoutError("t")
        ):
            assert get_railway_link_state(tmp_path) is RailwayLinkState.UNKNOWN

    def test_unreadable_failure_is_unknown(self, tmp_path):
        completed = Mock(returncode=1, stdout="", stderr="Network unreachable")
        with patch.object(_railway_cli, "run_railway_command", return_value=completed):
            assert get_railway_link_state(tmp_path) is RailwayLinkState.UNKNOWN

    @pytest.mark.parametrize("stdout", ["not json", "{}", "[]"])
    def test_unreadable_success_payload_is_unknown(self, tmp_path, stdout):
        completed = Mock(returncode=0, stdout=stdout)
        with patch.object(_railway_cli, "run_railway_command", return_value=completed):
            assert get_railway_link_state(tmp_path) is RailwayLinkState.UNKNOWN

    def test_missing_cli_without_marker_is_unknown(self, tmp_path):
        # The link record lives in the CLI's user configuration and survives
        # the executable leaving PATH, so absence cannot be confirmed.
        with patch.object(
            _railway_cli,
            "run_railway_command",
            side_effect=FileNotFoundError("Railway CLI not found"),
        ):
            assert get_railway_link_state(tmp_path) is RailwayLinkState.UNKNOWN

    def test_unauthenticated_cli_without_marker_is_unknown(self, tmp_path):
        # The CLI 5.x link record survives a logout, so an unauthenticated
        # read cannot confirm absence even beside no marker.
        completed = Mock(returncode=1, stdout="", stderr="Unauthorized. Please login")
        with patch.object(_railway_cli, "run_railway_command", return_value=completed):
            assert get_railway_link_state(tmp_path) is RailwayLinkState.UNKNOWN

    def test_unauthenticated_cli_beside_marker_is_unknown(self, tmp_path):
        completed = Mock(returncode=1, stdout="", stderr="Unauthorized. Please login")
        with patch.object(_railway_cli, "run_railway_command", return_value=completed):
            state = get_railway_link_state(tmp_path)

        assert state is RailwayLinkState.UNKNOWN


class TestGetRailwayProjectInfo:
    """Tests for get_railway_project_info function."""

    def test_returns_none_when_not_initialized(self, tmp_path, monkeypatch):
        """Test that function returns None when project not initialized."""
        monkeypatch.chdir(tmp_path)

        with patch.object(
            _railway_cli, "is_railway_project_initialized", return_value=False
        ):
            result = get_railway_project_info()

        assert result is None

    def test_returns_project_info_when_initialized(self, tmp_path, monkeypatch):
        """Test that function returns project info when initialized."""
        monkeypatch.chdir(tmp_path)

        with (
            patch.object(
                _railway_cli, "is_railway_project_initialized", return_value=True
            ),
            patch("subprocess.run") as mock_run,
        ):
            mock_run.return_value = Mock(returncode=0, stdout="Project: test-project")
            result = get_railway_project_info()

            assert result is not None
            assert "status" in result
            assert "Project: test-project" in result["status"]

    def test_returns_none_on_command_failure(self, tmp_path, monkeypatch):
        """Test that function returns None when Railway command fails."""
        monkeypatch.chdir(tmp_path)

        with (
            patch.object(
                _railway_cli, "is_railway_project_initialized", return_value=True
            ),
            patch("subprocess.run") as mock_run,
        ):
            mock_run.side_effect = subprocess.CalledProcessError(1, "railway")
            result = get_railway_project_info()

            assert result is None


class TestRunRailwayCommand:
    """Tests for run_railway_command function."""

    def test_successful_command_execution(self):
        """Test successful Railway command execution."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="success")
            result = run_railway_command(["status"])

            assert result.returncode == 0
            assert result.stdout == "success"

    def test_interactive_command_execution(self):
        """Test interactive Railway command execution without output capture."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            result = run_railway_command(["init"], interactive=True)

            assert result.returncode == 0
            # Verify subprocess.run was called without capture_output
            call_kwargs = mock_run.call_args[1]
            assert (
                "capture_output" not in call_kwargs
                or call_kwargs["capture_output"] is False
            )

    def test_command_timeout_raises_error(self):
        """Test that timeout raises TimeoutError."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("railway", 60)

            with pytest.raises(TimeoutError, match="Railway command timed out"):
                run_railway_command(["status"])

    def test_railway_not_found_raises_error(self):
        """Test that FileNotFoundError is raised when Railway CLI missing."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError()

            with pytest.raises(FileNotFoundError, match="Railway CLI not found"):
                run_railway_command(["status"])

    def test_command_with_custom_timeout(self):
        """Test Railway command with custom timeout."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="success")
            result = run_railway_command(["status"], timeout=120)

            assert result.returncode == 0
            # Verify timeout was passed correctly
            assert mock_run.call_args[1]["timeout"] == 120

    def test_failed_command_returns_error_code(self):
        """Test that failed command returns non-zero exit code."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=1, stdout="", stderr="Error message"
            )
            result = run_railway_command(["invalid-command"])

            assert result.returncode == 1
            assert result.stderr == "Error message"

    def test_child_environment_strips_inherited_railway_selectors(self, monkeypatch):
        """A deploy is bound to its proved link, not an inherited selector."""
        monkeypatch.setenv("RAILWAY_PROJECT_ID", "inherited-project")
        monkeypatch.setenv("RAILWAY_ENVIRONMENT_ID", "inherited-environment")
        monkeypatch.setenv("RAILWAY_SERVICE_ID", "inherited-service")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="")
            run_railway_command(["status"])

            child_env = mock_run.call_args[1]["env"]
            assert "RAILWAY_PROJECT_ID" not in child_env
            assert "RAILWAY_ENVIRONMENT_ID" not in child_env
            assert "RAILWAY_SERVICE_ID" not in child_env


class TestDeployRailwayService:
    """Tests for deploy_railway_service function.

    deploy_railway_service is a non-interactive shared seam that runs
    ``railway up --detach`` against an explicit project path.
    It must NOT call sys.exit, click, or rely on CWD.
    """

    def test_successful_deploy(self, tmp_path):
        """Test successful deployment via deploy_railway_service."""
        with patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="Deployment started")
            result = deploy_railway_service(
                project_path=str(tmp_path),
                service_name="myapp",
            )

            assert result.returncode == 0
            mock_run.assert_called_once_with(
                ["up", "--service", "myapp", "--detach"],
                timeout=60,
                cwd=str(tmp_path),
            )

    def test_verified_ids_bind_the_upload(self, tmp_path):
        """The deploy passes the proved project, environment and service IDs."""
        with patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            deploy_railway_service(
                project_path=str(tmp_path),
                service_name="myapp",
                project_id="project-id",
                environment_id="environment-id",
                service_id="service-id",
            )

            mock_run.assert_called_once_with(
                [
                    "up",
                    "--service",
                    "service-id",
                    "--detach",
                    "--project",
                    "project-id",
                    "--environment",
                    "environment-id",
                ],
                timeout=60,
                cwd=str(tmp_path),
            )

    def test_custom_timeout(self, tmp_path):
        """Test deploy_railway_service with custom timeout."""
        with patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            deploy_railway_service(
                project_path=str(tmp_path),
                service_name="myapp",
                timeout=120,
            )

            mock_run.assert_called_once_with(
                ["up", "--service", "myapp", "--detach"],
                timeout=120,
                cwd=str(tmp_path),
            )

    def test_deploy_failure(self, tmp_path):
        """Test deploy failure returns non-zero returncode."""
        with patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run:
            mock_run.return_value = Mock(returncode=1, stdout="", stderr="Build failed")
            result = deploy_railway_service(
                project_path=str(tmp_path),
                service_name="myapp",
            )

            assert result.returncode == 1
            assert "Build failed" in result.stderr

    def test_uses_explicit_project_path(self, tmp_path):
        """Verify that cwd is passed as the explicit project path, not CWD."""
        with patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            explicit_path = tmp_path / "some" / "nested" / "project"
            deploy_railway_service(
                project_path=str(explicit_path),
                service_name="myapp",
            )

            mock_run.assert_called_once_with(
                ["up", "--service", "myapp", "--detach"],
                timeout=60,
                cwd=str(explicit_path),
            )

    def test_timeout_propagates(self, tmp_path):
        """Test that TimeoutError from run_railway_command propagates."""
        with patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run:
            mock_run.side_effect = TimeoutError("Railway command timed out")
            with pytest.raises(TimeoutError, match="Railway command timed out"):
                deploy_railway_service(
                    project_path=str(tmp_path),
                    service_name="myapp",
                )

    def test_cli_not_found_propagates(self, tmp_path):
        """Test that FileNotFoundError from run_railway_command propagates."""
        with patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run:
            mock_run.side_effect = FileNotFoundError(
                "Railway CLI not found. Install with: npm install -g @railway/cli"
            )
            with pytest.raises(FileNotFoundError, match="Railway CLI not found"):
                deploy_railway_service(
                    project_path=str(tmp_path),
                    service_name="myapp",
                )


class TestSetRailwayVariable:
    """Tests for set_railway_variable function (stdin transport)."""

    def test_successful_variable_set(self):
        """Test successful environment variable setting via stdin."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(returncode=0)
            result = set_railway_variable("KEY", "value")

            assert result is True
            mock_run.assert_called_once_with(
                ["variable", "set", "KEY", "--stdin"],
                timeout=30,
                input_data="value",
            )

    def test_successful_variable_set_with_service_and_environment(self):
        """Test successful variable setting with service and environment params."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(returncode=0)
            result = set_railway_variable(
                "KEY",
                "value",
                service="my-service",
                environment="production",
            )

            assert result is True
            mock_run.assert_called_once_with(
                [
                    "variable",
                    "set",
                    "KEY",
                    "--stdin",
                    "--service",
                    "my-service",
                    "--environment",
                    "production",
                ],
                timeout=30,
                input_data="value",
            )

    def test_successful_variable_set_with_skip_deploy(self):
        """Test successful variable setting with skip_deploy flag."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(returncode=0)
            result = set_railway_variable(
                "KEY",
                "value",
                service="my-service",
                skip_deploy=True,
            )

            assert result is True
            mock_run.assert_called_once_with(
                [
                    "variable",
                    "set",
                    "KEY",
                    "--stdin",
                    "--service",
                    "my-service",
                    "--skip-deploys",
                ],
                timeout=30,
                input_data="value",
            )

    def test_failed_variable_set(self):
        """Test failed environment variable setting."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(returncode=1)
            result = set_railway_variable("KEY", "value")

            assert result is False

    def test_exception_during_variable_set(self):
        """Test that exceptions are handled gracefully."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.side_effect = Exception("Unknown error")
            result = set_railway_variable("KEY", "value")

            assert result is False


class TestSetRailwayVariablesBatch:
    """Tests for set_railway_variables_batch function (per-variable stdin).

    Railway CLI has no batch-stdin or env-file input, so this function
    decomposes into per-variable stdin calls with ``--skip-deploys``
    forced on **all** writes so an auto-deploy is never
    triggered after a partial failure.  Callers deploy after success.
    """

    def test_successful_batch_set(self):
        """Test successful per-variable batch setting via stdin."""
        with patch(
            "quickscale_cli.utils._railway_cli.set_railway_variable",
        ) as mock_set:
            mock_set.return_value = True
            variables = {"KEY1": "value1", "KEY2": "value2", "KEY3": "value3"}
            success, failed = set_railway_variables_batch(variables)

            assert success is True
            assert failed == []
            # Verify each variable was set individually with skip_deploy=True
            assert mock_set.call_count == 3
            for i in range(3):
                key = f"KEY{i + 1}"
                val = f"value{i + 1}"
                assert mock_set.call_args_list[i] == (
                    (key, val),
                    {"service": None, "environment": None, "skip_deploy": True},
                )

    def test_successful_batch_set_with_service_and_environment(self):
        """Test per-variable batch setting with service and environment."""
        with patch(
            "quickscale_cli.utils._railway_cli.set_railway_variable",
        ) as mock_set:
            mock_set.return_value = True
            variables = {"KEY1": "value1", "KEY2": "value2"}
            success, failed = set_railway_variables_batch(
                variables,
                service="my-service",
                environment="production",
            )

            assert success is True
            assert failed == []
            assert mock_set.call_count == 2
            for i in range(2):
                key = f"KEY{i + 1}"
                val = f"value{i + 1}"
                assert mock_set.call_args_list[i] == (
                    (key, val),
                    {
                        "service": "my-service",
                        "environment": "production",
                        "skip_deploy": True,
                    },
                )

    def test_empty_variables_dict(self):
        """Test batch set with empty variables dictionary."""
        success, failed = set_railway_variables_batch({})

        assert success is True
        assert failed == []

    def test_partial_failure_returns_failed_keys(self):
        """Test partial failure when some individual variable sets fail."""
        with patch(
            "quickscale_cli.utils._railway_cli.set_railway_variable",
        ) as mock_set:
            mock_set.side_effect = [True, False, True]
            variables = {"KEY1": "value1", "KEY2": "value2", "KEY3": "value3"}
            success, failed = set_railway_variables_batch(variables)

            assert success is False
            assert failed == ["KEY2"]

    def test_all_failures_returns_all_keys(self):
        """Test all failures returns all keys as failed."""
        with patch(
            "quickscale_cli.utils._railway_cli.set_railway_variable",
        ) as mock_set:
            mock_set.return_value = False
            variables = {"KEY1": "value1", "KEY2": "value2", "KEY3": "value3"}
            success, failed = set_railway_variables_batch(variables)

            assert success is False
            assert sorted(failed) == ["KEY1", "KEY2", "KEY3"]

    def test_batch_set_single_variable(self):
        """Test batch set with single variable."""
        with patch(
            "quickscale_cli.utils._railway_cli.set_railway_variable",
        ) as mock_set:
            mock_set.return_value = True
            variables = {"SECRET_KEY": "my-secret"}
            success, failed = set_railway_variables_batch(variables)

            assert success is True
            assert failed == []
            # Single variable should also have skip_deploy=True
            assert mock_set.call_args_list[0] == (
                ("SECRET_KEY", "my-secret"),
                {"service": None, "environment": None, "skip_deploy": True},
            )


class TestGenerateDjangoSecretKey:
    """Tests for generate_django_secret_key function."""

    def test_generates_valid_secret_key(self):
        """Test that function generates valid Django secret key."""
        secret_key = generate_django_secret_key()

        assert isinstance(secret_key, str)
        assert len(secret_key) >= 50

    def test_generates_key_with_django(self):
        """Test key generation when Django is available."""
        # This test verifies the function works when Django is available
        # Since Django may or may not be installed in the test environment,
        # we just verify the function returns a valid key
        secret_key = generate_django_secret_key()

        assert isinstance(secret_key, str)
        assert len(secret_key) >= 50
        # Verify it only contains valid characters for a Django secret key
        import string

        valid_chars = string.ascii_letters + string.digits + string.punctuation
        assert all(c in valid_chars for c in secret_key)

    def test_fallback_without_django(self):
        """Test fallback implementation when Django not available."""
        # Mock the Django import to fail, triggering fallback
        import sys

        # Temporarily remove django from sys.modules if present
        django_module = sys.modules.pop("django.core.management.utils", None)

        try:
            # Reload the module to trigger ImportError path
            import importlib

            from quickscale_cli.utils import railway_utils

            importlib.reload(railway_utils)

            secret_key = _railway_project.generate_django_secret_key()

            assert isinstance(secret_key, str)
            assert len(secret_key) == 50
        finally:
            # Restore django module if it was present
            if django_module is not None:
                sys.modules["django.core.management.utils"] = django_module


class TestGetDeploymentUrl:
    """Tests for get_deployment_url function."""

    def test_extracts_url_from_status(self):
        """Test URL extraction from Railway status output."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0,
                stdout="Deployment: https://myapp.railway.app",
            )
            url = get_deployment_url()

            assert url == "https://myapp.railway.app"

    def test_extracts_url_with_service_parameter(self):
        """Test URL extraction with service parameter (kept for compatibility)."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0,
                stdout="Deployment: https://myapp.railway.app",
            )
            # Service parameter is kept for backwards compatibility but not used
            url = get_deployment_url(service="app")

            assert url == "https://myapp.railway.app"
            # Note: Railway CLI v4's status command does not accept --service flag
            call_args = mock_run.call_args[0][0]
            assert "status" in call_args
            assert "--service" not in call_args

    def test_returns_none_when_no_url(self):
        """Test that function returns None when no URL in output."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="No deployment found")
            url = get_deployment_url()

            assert url is None

    def test_returns_none_on_command_failure(self):
        """Test that function returns None when command fails."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=1, stdout="")
            url = get_deployment_url()

            assert url is None

    def test_unexpected_exception_propagates(self):
        """Test that unexpected exceptions propagate instead of being swallowed."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = Exception("Unexpected Railway CLI crash")
            with pytest.raises(Exception, match="Unexpected Railway CLI crash"):
                get_deployment_url()

    def test_raises_when_https_found_but_no_url(self):
        """Test raises ValueError when https:// found but URL cannot be extracted."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0,
                stdout="URL: https:// but incomplete",
            )
            with pytest.raises(ValueError, match="Found https:// in Railway status"):
                get_deployment_url()

    def test_returns_none_when_no_https_in_output(self):
        """Test returns None when output has no https:// at all (not deployed yet)."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0,
                stdout="No deployment found",
            )
            url = get_deployment_url()
            assert url is None

    def test_returns_none_when_output_empty(self):
        """Test returns None when output is empty string."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="")
            url = get_deployment_url()
            assert url is None


class TestGenerateRailwayDomain:
    """Tests for generate_railway_domain function."""

    def test_extracts_domain_with_regex_match(self):
        """Test domain extraction using regex pattern match."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0,
                stdout="Generated domain: https://myapp-production-abc123.up.railway.app",
            )

            from quickscale_cli.utils._railway_project import generate_railway_domain

            domain = generate_railway_domain("my-service")

            assert domain == "https://myapp-production-abc123.up.railway.app"

    def test_extracts_domain_when_output_is_url(self):
        """Test domain extraction when output is just the URL."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0,
                stdout="https://myapp.up.railway.app",
            )

            from quickscale_cli.utils._railway_project import generate_railway_domain

            domain = generate_railway_domain("my-service")

            assert domain == "https://myapp.up.railway.app"

    def test_returns_none_when_no_domain_found(self):
        """Test returns None when no domain in output."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0,
                stdout="No domain generated",
            )

            from quickscale_cli.utils._railway_project import generate_railway_domain

            domain = generate_railway_domain("my-service")

            assert domain is None

    def test_returns_none_on_command_failure(self):
        """Test returns None when Railway command fails."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=1,
                stdout="",
            )

            from quickscale_cli.utils._railway_project import generate_railway_domain

            domain = generate_railway_domain("my-service")

            assert domain is None

    def test_unexpected_exception_propagates(self):
        """Test that unexpected exceptions propagate instead of being swallowed."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = Exception("Unexpected Railway CLI crash")

            from quickscale_cli.utils._railway_project import generate_railway_domain

            with pytest.raises(Exception, match="Unexpected Railway CLI crash"):
                generate_railway_domain("my-service")

    def test_raises_when_railway_domain_found_but_not_parsed(self):
        """Test raises ValueError when .up.railway.app found but URL cannot be parsed."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0,
                stdout="Some text https://myapp_production.up.railway.app extra",
            )

            from quickscale_cli.utils._railway_project import generate_railway_domain

            with pytest.raises(
                ValueError, match="Found Railway domain pattern in status output"
            ):
                generate_railway_domain("my-service")

    def test_returns_none_when_no_railway_domain_pattern(self):
        """Test returns None when output has no Railway domain pattern (not generated)."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0,
                stdout="No domain generated",
            )

            from quickscale_cli.utils._railway_project import generate_railway_domain

            domain = generate_railway_domain("my-service")
            assert domain is None

    def test_returns_none_when_output_empty(self):
        """Test returns None when output is empty."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="")

            from quickscale_cli.utils._railway_project import generate_railway_domain

            domain = generate_railway_domain("my-service")
            assert domain is None


class TestGetRailwayVariables:
    """Tests for get_railway_variables function."""

    def test_returns_variables_from_json_path(self):
        """Test that JSON path returns parsed variables."""
        with (
            patch(
                "quickscale_cli.utils._railway_project._get_railway_variables_json",
            ) as mock_json,
        ):
            mock_json.return_value = {"KEY1": "value1", "KEY2": "value2"}
            result = get_railway_variables()

            assert result == {"KEY1": "value1", "KEY2": "value2"}
            mock_json.assert_called_once()

    def test_returns_variables_from_text_fallback(self):
        """Test that text fallback returns parsed variables when JSON returns None."""
        with (
            patch(
                "quickscale_cli.utils._railway_project._get_railway_variables_json",
            ) as mock_json,
            patch(
                "quickscale_cli.utils._railway_cli.run_railway_command",
            ) as mock_run,
        ):
            mock_json.return_value = None
            mock_run.return_value = Mock(
                returncode=0,
                stdout="KEY1=value1\nKEY2=value2\n",
            )
            result = get_railway_variables()

            assert result == {"KEY1": "value1", "KEY2": "value2"}

    def test_returns_none_when_both_paths_fail(self):
        """Test that function returns None when both JSON and text paths fail."""
        with (
            patch(
                "quickscale_cli.utils._railway_project._get_railway_variables_json",
            ) as mock_json,
            patch(
                "quickscale_cli.utils._railway_cli.run_railway_command",
            ) as mock_run,
        ):
            mock_json.return_value = None
            mock_run.return_value = Mock(returncode=1, stdout="")
            result = get_railway_variables()

            assert result is None

    def test_returns_none_on_timeout(self):
        """Test that function returns None on TimeoutError (expected failure)."""
        with (
            patch(
                "quickscale_cli.utils._railway_project._get_railway_variables_json",
            ) as mock_json,
            patch(
                "quickscale_cli.utils._railway_cli.run_railway_command",
            ) as mock_run,
        ):
            mock_json.return_value = None
            mock_run.side_effect = TimeoutError("timed out")
            result = get_railway_variables()

            assert result is None

    def test_returns_none_on_cli_not_found(self):
        """Test that function returns None on FileNotFoundError (CLI not installed)."""
        with (
            patch(
                "quickscale_cli.utils._railway_project._get_railway_variables_json",
            ) as mock_json,
            patch(
                "quickscale_cli.utils._railway_cli.run_railway_command",
            ) as mock_run,
        ):
            mock_json.return_value = None
            mock_run.side_effect = FileNotFoundError("CLI not found")
            result = get_railway_variables()

            assert result is None

    def test_unexpected_exception_propagates(self):
        """Test that unexpected exceptions propagate instead of being swallowed."""
        with (
            patch(
                "quickscale_cli.utils._railway_project._get_railway_variables_json",
            ) as mock_json,
            patch(
                "quickscale_cli.utils._railway_cli.run_railway_command",
            ) as mock_run,
        ):
            mock_json.return_value = None
            mock_run.side_effect = Exception("Unexpected Railway CLI crash")
            with pytest.raises(Exception, match="Unexpected Railway CLI crash"):
                get_railway_variables()

    def test_json_path_format_drift_propagates(self):
        """Test that JSON decode error in _get_railway_variables_json propagates as ValueError."""
        with (
            patch(
                "quickscale_cli.utils._railway_project._get_railway_variables_json",
            ) as mock_json,
        ):
            mock_json.side_effect = ValueError(
                "Railway CLI returned success but output format is unrecognized"
            )
            with pytest.raises(
                ValueError,
                match="Railway CLI returned success but output format is unrecognized",
            ):
                get_railway_variables()

    def test_raises_on_non_empty_unparsable_text_output(self):
        """Test that non-empty text output with no KEY=VALUE pairs raises ValueError.

        The text-fallback path must fail hard instead of returning {}
        when Railway returns success with non-empty output that cannot be parsed.
        """
        with (
            patch(
                "quickscale_cli.utils._railway_project._get_railway_variables_json",
            ) as mock_json,
            patch(
                "quickscale_cli.utils._railway_cli.run_railway_command",
            ) as mock_run,
        ):
            mock_json.return_value = None
            mock_run.return_value = Mock(
                returncode=0,
                stdout="some unparseable output\nwithout any equals signs\n",
            )
            with pytest.raises(
                ValueError,
                match="no KEY=VALUE pairs could be parsed",
            ):
                get_railway_variables()

    def test_returns_empty_dict_on_empty_text_output(self):
        """Test that truly empty text stdout still returns {} (no variables set)."""
        with (
            patch(
                "quickscale_cli.utils._railway_project._get_railway_variables_json",
            ) as mock_json,
            patch(
                "quickscale_cli.utils._railway_cli.run_railway_command",
            ) as mock_run,
        ):
            mock_json.return_value = None
            mock_run.return_value = Mock(returncode=0, stdout="")
            result = get_railway_variables()
            assert result == {}

    def test_returns_empty_dict_on_whitespace_only_text_output(self):
        """Test that whitespace-only text stdout returns {} (no variables set)."""
        with (
            patch(
                "quickscale_cli.utils._railway_project._get_railway_variables_json",
            ) as mock_json,
            patch(
                "quickscale_cli.utils._railway_cli.run_railway_command",
            ) as mock_run,
        ):
            mock_json.return_value = None
            mock_run.return_value = Mock(returncode=0, stdout="  \n  \n")
            result = get_railway_variables()
            assert result == {}


class TestGetRailwayVariablesJson:
    """Direct tests for _get_railway_variables_json format-drift detection."""

    def test_json_decode_error_propagates(self):
        """Test that json.JSONDecodeError propagates instead of being swallowed."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="not valid json{")
            from quickscale_cli.utils._railway_project import (
                _get_railway_variables_json,
            )

            with pytest.raises(ValueError, match="JSON output could not be parsed"):
                _get_railway_variables_json(["variables", "--service", "myapp"])

    def test_unexpected_json_type_raises_value_error(self):
        """Test that unexpected JSON type (e.g. string) raises ValueError."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout='"just_a_string"')
            from quickscale_cli.utils._railway_project import (
                _get_railway_variables_json,
            )

            with pytest.raises(ValueError, match="expected dict or list, got str"):
                _get_railway_variables_json(["variables", "--service", "myapp"])

    def test_empty_json_list_returns_empty_dict(self):
        """Test that empty JSON list returns {} (no variables set, benign)."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="[]")
            from quickscale_cli.utils._railway_project import (
                _get_railway_variables_json,
            )

            result = _get_railway_variables_json(["variables", "--service", "myapp"])
            assert result == {}

    @pytest.mark.parametrize(
        "payload",
        [
            '[{"key": "SECRET_KEY", "value": "live-secret"}]',
            '[{"name": "SECRET_KEY", "value": "live-secret"}, {"key": "DEBUG"}]',
        ],
    )
    def test_non_empty_json_list_with_unrecognized_entries_fails(self, payload):
        """Malformed or partially recognized live state cannot become empty state."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout=payload)
            from quickscale_cli.utils._railway_project import (
                _get_railway_variables_json,
            )

            with pytest.raises(ValueError, match="unrecognized entries") as exc_info:
                _get_railway_variables_json(["variables", "--service", "myapp"])
            assert "live-secret" not in str(exc_info.value)

    def test_valid_json_returns_dict(self):
        """Test that valid JSON dict returns parsed variables."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(
                returncode=0, stdout='{"KEY1": "value1", "KEY2": "value2"}'
            )
            from quickscale_cli.utils._railway_project import (
                _get_railway_variables_json,
            )

            result = _get_railway_variables_json(["variables", "--service", "myapp"])
            assert result == {"KEY1": "value1", "KEY2": "value2"}

    def test_sealed_json_null_value_stays_unreadable(self):
        """A sealed variable (JSON null) is None, never the string "None"."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(
                returncode=0, stdout='{"DEBUG": null, "BLOG_THEME": "midnight"}'
            )
            from quickscale_cli.utils._railway_project import (
                _get_railway_variables_json,
            )

            result = _get_railway_variables_json(["variables", "--service", "myapp"])
            assert result == {"DEBUG": None, "BLOG_THEME": "midnight"}

    def test_sealed_list_json_null_value_stays_unreadable(self):
        """List-form sealed entries also stay None rather than "None"."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(
                returncode=0,
                stdout='[{"name": "DEBUG", "value": null}]',
            )
            from quickscale_cli.utils._railway_project import (
                _get_railway_variables_json,
            )

            result = _get_railway_variables_json(["variables", "--service", "myapp"])
            assert result == {"DEBUG": None}

    def test_non_zero_return_returns_none(self):
        """Test that non-zero returncode returns None (CLI doesn't support --json)."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.return_value = Mock(returncode=1, stdout="")
            from quickscale_cli.utils._railway_project import (
                _get_railway_variables_json,
            )

            result = _get_railway_variables_json(["variables", "--service", "myapp"])
            assert result is None

    def test_timeout_returns_none(self):
        """Test that TimeoutError returns None (expected failure)."""
        with patch(
            "quickscale_cli.utils._railway_cli.run_railway_command",
        ) as mock_run:
            mock_run.side_effect = TimeoutError("timed out")
            from quickscale_cli.utils._railway_project import (
                _get_railway_variables_json,
            )

            result = _get_railway_variables_json(["variables", "--service", "myapp"])
            assert result is None


class TestGetAppServiceName:
    """Tests for get_app_service_name function."""

    def test_returns_project_name_when_provided(self):
        """Test that function returns project name when provided."""
        result = get_app_service_name("myproject")

        assert result == "myproject"

    def test_raises_value_error_when_no_project_name(self):
        """Test that function raises ValueError when no project name provided."""
        with pytest.raises(ValueError, match="project_name is required"):
            get_app_service_name()


class TestIsNpmInstalled:
    """Tests for is_npm_installed function."""

    def test_npm_installed_returns_true(self):
        """Test that npm installed returns True."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            assert is_npm_installed() is True
            mock_run.assert_called_once()

    def test_npm_not_found_returns_false(self):
        """Test that npm not found returns False."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError()
            assert is_npm_installed() is False

    def test_npm_timeout_returns_false(self):
        """Test that npm timeout returns False."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("npm", 5)
            assert is_npm_installed() is False


class TestGetRailwayCliVersion:
    """Tests for get_railway_cli_version function."""

    def test_returns_version_string(self):
        """Test that function returns version string."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="railway version 4.1.5")
            result = get_railway_cli_version()
            assert result == "4.1.5"

    def test_returns_none_when_not_installed(self):
        """Test that function returns None when Railway CLI not installed."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError()
            result = get_railway_cli_version()
            assert result is None

    def test_returns_none_with_malformed_output(self):
        """Test that function returns None with malformed output."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="invalid")
            result = get_railway_cli_version()
            assert result is None


class TestInstallRailwayCli:
    """Tests for install_railway_cli function."""

    def test_successful_installation(self):
        """Test successful Railway CLI installation."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            result = install_railway_cli()
            assert result is True
            mock_run.assert_called_once()

    def test_failed_installation(self):
        """Test failed Railway CLI installation."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=1)
            result = install_railway_cli()
            assert result is False

    def test_installation_timeout(self):
        """Test Railway CLI installation timeout."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("npm", 180)
            result = install_railway_cli()
            assert result is False


class TestUpgradeRailwayCli:
    """Tests for upgrade_railway_cli function."""

    def test_successful_upgrade(self):
        """Test successful Railway CLI upgrade."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            result = upgrade_railway_cli()
            assert result is True
            mock_run.assert_called_once()

    def test_failed_upgrade(self):
        """Test failed Railway CLI upgrade."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=1)
            result = upgrade_railway_cli()
            assert result is False

    def test_upgrade_timeout(self):
        """Test Railway CLI upgrade timeout."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("npm", 180)
            result = upgrade_railway_cli()
            assert result is False


class TestLoginRailwayCliBrowserless:
    """Tests for login_railway_cli_browserless function."""

    def test_successful_login(self):
        """Test successful Railway CLI login."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            result = login_railway_cli_browserless()
            assert result is True

    def test_failed_login(self):
        """Test failed Railway CLI login."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=1)
            result = login_railway_cli_browserless()
            assert result is False

    def test_login_timeout(self):
        """Test Railway CLI login timeout."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("railway", 300)
            result = login_railway_cli_browserless()
            assert result is False


class TestCheckUncommittedChanges:
    """Tests for check_uncommitted_changes function."""

    def test_has_uncommitted_changes(self):
        """Test detection of uncommitted changes."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=0, stdout=" M file1.py\n?? file2.py"
            )
            has_changes, output = check_uncommitted_changes()
            assert has_changes is True
            assert "file1.py" in output

    def test_no_uncommitted_changes(self):
        """Test no uncommitted changes."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="")
            has_changes, output = check_uncommitted_changes()
            assert has_changes is False
            assert output == ""

    def test_git_not_available(self):
        """Test when git is not available."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError()
            has_changes, output = check_uncommitted_changes()
            assert has_changes is False
            assert output == ""


class TestVerifyNoRailwayConfigFile:
    """Tests for verify_no_railway_config_file function."""

    def test_no_legacy_config_file(self, tmp_path, monkeypatch):
        """Test a project without a legacy Config File."""
        monkeypatch.chdir(tmp_path)

        is_valid, error_msg = verify_no_railway_config_file()
        assert is_valid is True
        assert error_msg == ""

    def test_railway_json_is_refused(self, tmp_path, monkeypatch):
        """Test a root railway.json is refused with the delete-and-deploy fix."""
        monkeypatch.chdir(tmp_path)
        (tmp_path / "railway.json").write_text("{}")

        is_valid, error_msg = verify_no_railway_config_file()
        assert is_valid is False
        assert "railway.json" in error_msg
        assert "railway.toml" in error_msg
        assert "quickscale deploy railway" in error_msg

    def test_railway_toml_is_refused(self, tmp_path, monkeypatch):
        """Test a root railway.toml is refused too."""
        monkeypatch.chdir(tmp_path)
        (tmp_path / "railway.toml").write_text("")

        is_valid, error_msg = verify_no_railway_config_file()
        assert is_valid is False
        assert "railway.toml" in error_msg

    def test_config_file_read_error(self, tmp_path, monkeypatch):
        """Test an unreadable legacy file fails closed."""
        from quickscale_core.utils.regular_file import ProjectInputError

        monkeypatch.chdir(tmp_path)
        with patch(
            "quickscale_cli.utils._railway_project.read_regular_bytes",
            side_effect=ProjectInputError("Permission denied"),
        ):
            is_valid, error_msg = verify_no_railway_config_file()
            assert is_valid is False
            assert "Error reading railway.json" in error_msg
            assert "Permission denied" in error_msg


class TestHasRailwayLinkMarker:
    """An IaC-only .railway directory is not a legacy link marker."""

    def test_no_directory_is_unlinked(self, tmp_path):
        assert has_railway_link_marker(tmp_path) is False

    def test_generated_iac_file_alone_is_unlinked(self, tmp_path):
        railway_dir = tmp_path / ".railway"
        railway_dir.mkdir()
        (railway_dir / "railway.py").write_text("# iaC\n", encoding="utf-8")

        assert has_railway_link_marker(tmp_path) is False

    def test_iac_support_files_alone_are_unlinked(self, tmp_path):
        railway_dir = tmp_path / ".railway"
        railway_dir.mkdir()
        (railway_dir / "railway.py").write_text("# iaC\n", encoding="utf-8")
        (railway_dir / "README.md").write_text("# Railway\n", encoding="utf-8")
        (railway_dir / ".cac-migration.json").write_text("{}\n", encoding="utf-8")

        assert has_railway_link_marker(tmp_path) is False

    def test_id_named_cutover_archive_alone_is_unlinked(self, tmp_path):
        railway_dir = tmp_path / ".railway"
        railway_dir.mkdir()
        (railway_dir / "railway.py").write_text("# iaC\n", encoding="utf-8")
        (railway_dir / "production-app.cac-migration.json").write_text(
            "{}\n", encoding="utf-8"
        )

        assert has_railway_link_marker(tmp_path) is False

    def test_evaluator_bytecode_cache_alone_is_unlinked(self, tmp_path):
        railway_dir = tmp_path / ".railway"
        cache_dir = railway_dir / "__pycache__"
        cache_dir.mkdir(parents=True)
        (railway_dir / "railway.py").write_text("# iaC\n", encoding="utf-8")
        (cache_dir / "railway.cpython-314.pyc").write_bytes(b"bytecode")

        assert has_railway_link_marker(tmp_path) is False

    def test_a_legacy_entry_still_counts_as_linked(self, tmp_path):
        railway_dir = tmp_path / ".railway"
        railway_dir.mkdir()
        (railway_dir / "railway.py").write_text("# iaC\n", encoding="utf-8")
        (railway_dir / "legacy-link").write_text("{}\n", encoding="utf-8")

        assert has_railway_link_marker(tmp_path) is True

    def test_an_empty_directory_keeps_the_historical_meaning(self, tmp_path):
        (tmp_path / ".railway").mkdir()

        assert has_railway_link_marker(tmp_path) is True


class TestGetRailwayVariableDefinition:
    """The unrendered read proves stored definitions, not resolved values."""

    def _payload(self, value):
        import json as _json

        return Mock(
            returncode=0,
            stdout=_json.dumps(
                {
                    "data": {
                        "variables": {
                            "OTHER": "x",
                            "DATABASE_URL": value,
                        }
                    }
                }
            ),
            stderr="",
        )

    def test_returns_the_stored_reference(self):
        with patch.object(
            _railway_project._railway_cli,
            "run_railway_command",
            return_value=self._payload("${{Postgres.DATABASE_URL}}"),
        ) as run:
            definition = get_railway_variable_definition(
                "project-id", "environment-id", "service-id", "DATABASE_URL"
            )

        assert definition == "${{Postgres.DATABASE_URL}}"
        args = run.call_args.args[0]
        assert args[:2] == ["api", "--variables"]
        assert '"projectId":"project-id"' in args[2]
        assert "unrendered: true" in args[-1]
        assert "edges" not in args[-1]

    def test_returns_a_distinct_resolved_value_as_stored(self):
        with patch.object(
            _railway_project._railway_cli,
            "run_railway_command",
            return_value=self._payload("postgresql://host/db"),
        ):
            definition = get_railway_variable_definition(
                "project-id", "environment-id", "service-id", "DATABASE_URL"
            )

        assert definition == "postgresql://host/db"

    def test_absent_or_sealed_variable_is_none(self):
        with patch.object(
            _railway_project._railway_cli,
            "run_railway_command",
            return_value=self._payload(None),
        ):
            assert (
                get_railway_variable_definition(
                    "project-id", "environment-id", "service-id", "DATABASE_URL"
                )
                is None
            )
        with patch.object(
            _railway_project._railway_cli,
            "run_railway_command",
            return_value=self._payload("x"),
        ):
            assert (
                get_railway_variable_definition(
                    "project-id", "environment-id", "service-id", "MISSING"
                )
                is None
            )

    def test_malformed_output_refuses(self):
        with patch.object(
            _railway_project._railway_cli,
            "run_railway_command",
            return_value=Mock(returncode=0, stdout="not json", stderr=""),
        ):
            with pytest.raises(ValueError, match="non-JSON"):
                get_railway_variable_definition(
                    "project-id", "environment-id", "service-id", "DATABASE_URL"
                )


class TestVerifyDockerfile:
    """Tests for verify_dockerfile function."""

    def test_dockerfile_exists(self, tmp_path, monkeypatch):
        """Test Dockerfile exists."""
        monkeypatch.chdir(tmp_path)
        dockerfile = tmp_path / "Dockerfile"
        dockerfile.write_text("FROM python:3.14")

        exists, error_msg = verify_dockerfile()
        assert exists is True
        assert error_msg == ""

    def test_dockerfile_missing(self, tmp_path, monkeypatch):
        """Test Dockerfile missing."""
        monkeypatch.chdir(tmp_path)

        exists, error_msg = verify_dockerfile()
        assert exists is False
        assert "not found" in error_msg


class TestVerifyRailwayDependencies:
    """Tests for verify_railway_dependencies function."""

    def test_all_dependencies_present(self, tmp_path, monkeypatch):
        """Test all required dependencies are present."""
        monkeypatch.chdir(tmp_path)
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text(
            """
[tool.poetry.dependencies]
python = "^3.14"
gunicorn = "^21.0"
psycopg2-binary = "^2.9"
dj-database-url = "^2.1"
whitenoise = "^6.6"
        """
        )

        all_present, missing = verify_railway_dependencies()
        assert all_present is True
        assert missing == []

    def test_missing_dependencies(self, tmp_path, monkeypatch):
        """Test missing required dependencies."""
        monkeypatch.chdir(tmp_path)
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text(
            """
[tool.poetry.dependencies]
python = "^3.14"
gunicorn = "^21.0"
        """
        )

        all_present, missing = verify_railway_dependencies()
        assert all_present is False
        assert "psycopg2-binary" in missing
        assert "dj-database-url" in missing
        assert "whitenoise" in missing

    def test_pyproject_missing(self, tmp_path, monkeypatch):
        """Test pyproject.toml missing."""
        monkeypatch.chdir(tmp_path)

        all_present, missing = verify_railway_dependencies()
        assert all_present is False
        assert len(missing) == 1
        assert "not found" in missing[0]

    def test_pyproject_read_error(self, tmp_path, monkeypatch):
        """Test error reading pyproject.toml file."""
        from quickscale_core.utils.regular_file import ProjectInputError

        monkeypatch.chdir(tmp_path)
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text('[tool.poetry.dependencies]\npython = "^3.14"')

        # Mock the regular-file reader to raise (e.g., permission denied)
        with patch(
            "quickscale_cli.utils._railway_project.read_regular_bytes",
            side_effect=ProjectInputError("Permission denied"),
        ):
            all_present, missing = verify_railway_dependencies()
            assert all_present is False
            assert len(missing) == 1
            assert "Error reading pyproject.toml" in missing[0]
            assert "Permission denied" in missing[0]


class TestCheckPoetryLockConsistency:
    """Tests for check_poetry_lock_consistency function."""

    def test_consistent_lock_file(self, tmp_path, monkeypatch):
        """Test poetry.lock is consistent with pyproject.toml."""
        monkeypatch.chdir(tmp_path)
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text('[tool.poetry.dependencies]\npython = "^3.14"')
        poetry_lock = tmp_path / "poetry.lock"
        poetry_lock.write_text("")

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            is_consistent, message = check_poetry_lock_consistency()

            assert is_consistent is True
            assert "consistent" in message.lower()

    def test_inconsistent_lock_file(self, tmp_path, monkeypatch):
        """Test poetry.lock is inconsistent with pyproject.toml."""
        monkeypatch.chdir(tmp_path)
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text('[tool.poetry.dependencies]\npython = "^3.14"')
        poetry_lock = tmp_path / "poetry.lock"
        poetry_lock.write_text("")

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=1,
                stdout="",
                stderr=(
                    "pyproject.toml changed significantly since poetry.lock "
                    "was last generated. Run `poetry lock` to fix the lock file."
                ),
            )
            is_consistent, message = check_poetry_lock_consistency()

            assert is_consistent is False
            assert "inconsistent" in message.lower()

    def test_poetry_parse_error_is_unverified(self, tmp_path, monkeypatch):
        """A failed lock parse is unverified, not a completed drift verdict."""
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = "^3.14"'
        )
        (tmp_path / "poetry.lock").write_text("")

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=1,
                stdout="",
                stderr="Expected '=' after a key in a key/value pair",
            )
            is_consistent, message = check_poetry_lock_consistency()

            assert is_consistent is False
            assert "did not complete" in message.lower()

    def test_a_readme_name_with_the_stale_phrase_is_not_drift(
        self, tmp_path, monkeypatch
    ):
        """Only the complete stale-lock diagnostic counts as drift."""
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = "^3.14"'
        )
        (tmp_path / "poetry.lock").write_text("")

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(
                returncode=1,
                stdout="",
                stderr="Declared README file does not exist: not up to date.md",
            )
            is_consistent, message = check_poetry_lock_consistency()

            assert is_consistent is False
            assert "did not complete" in message.lower()

    def test_consistency_check_uses_isolated_poetry_environment(
        self, tmp_path, monkeypatch
    ):
        """Generated-project Poetry checks must not inherit the ambient virtualenv."""
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = "^3.14"'
        )
        (tmp_path / "poetry.lock").write_text("")
        ambient_venv = tmp_path / "ambient-venv"
        ambient_venv_bin = str(ambient_venv / "bin")
        monkeypatch.setenv("VIRTUAL_ENV", str(ambient_venv))
        monkeypatch.setenv("POETRY_ACTIVE", "1")
        monkeypatch.setenv("PATH", os.pathsep.join((ambient_venv_bin, "/usr/bin")))

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            check_poetry_lock_consistency()

        isolated_env = mock_run.call_args.kwargs["env"]
        assert "VIRTUAL_ENV" not in isolated_env
        assert "POETRY_ACTIVE" not in isolated_env
        assert ambient_venv_bin not in isolated_env["PATH"]
        assert isolated_env["POETRY_VIRTUALENVS_IN_PROJECT"] == "true"

    def test_missing_pyproject(self, tmp_path, monkeypatch):
        """Test pyproject.toml not found."""
        monkeypatch.chdir(tmp_path)

        is_consistent, message = check_poetry_lock_consistency()
        assert is_consistent is False
        assert "not found" in message.lower()

    def test_missing_poetry_lock(self, tmp_path, monkeypatch):
        """Test poetry.lock not found."""
        monkeypatch.chdir(tmp_path)
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text('[tool.poetry.dependencies]\npython = "^3.14"')

        is_consistent, message = check_poetry_lock_consistency()
        assert is_consistent is False
        assert "not found" in message.lower()
        assert "poetry lock" in message.lower()

    def test_unreadable_pyproject_refuses_before_poetry(self, tmp_path, monkeypatch):
        """A read error at the probe boundary refuses instead of invoking Poetry."""
        from quickscale_core.utils.regular_file import ProjectInputError

        monkeypatch.chdir(tmp_path)
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text('[tool.poetry.dependencies]\npython = "^3.14"')
        poetry_lock = tmp_path / "poetry.lock"
        poetry_lock.write_text("")

        with (
            patch(
                "quickscale_cli.utils._railway_project.read_regular_bytes",
                side_effect=ProjectInputError("Permission denied"),
            ),
            patch("subprocess.run") as mock_run,
        ):
            is_consistent, message = check_poetry_lock_consistency()

        assert is_consistent is False
        assert "Error reading pyproject.toml" in message
        mock_run.assert_not_called()

    def test_admitted_context_uses_project_metadata_seam(self, tmp_path):
        """The baseline metadata patch seam also governs the admitted copy."""
        from quickscale_cli.utils._railway_poetry import _write_poetry_context

        pyproject = b'[project]\nname = "x"\nreadme = "README.md"\n'
        with patch(
            "quickscale_cli.utils._railway_project._poetry_metadata_paths",
            return_value=(),
        ) as mock_paths:
            _write_poetry_context(tmp_path, pyproject, {"README.md": b"hello"})

        mock_paths.assert_called_once_with(pyproject)
        assert not (tmp_path / "README.md").exists()

    def test_poetry_not_available(self, tmp_path, monkeypatch):
        """Test when poetry command is not available."""
        monkeypatch.chdir(tmp_path)
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text('[tool.poetry.dependencies]\npython = "^3.14"')
        poetry_lock = tmp_path / "poetry.lock"
        poetry_lock.write_text("")

        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError()
            is_consistent, message = check_poetry_lock_consistency()

            # An unavailable tool leaves the check unverified, not consistent
            assert is_consistent is False
            assert "unable to verify" in message.lower()

    def test_poetry_timeout(self, tmp_path, monkeypatch):
        """Test when poetry check times out."""
        monkeypatch.chdir(tmp_path)
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text('[tool.poetry.dependencies]\npython = "^3.14"')
        poetry_lock = tmp_path / "poetry.lock"
        poetry_lock.write_text("")

        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("poetry", 10)
            is_consistent, message = check_poetry_lock_consistency()

            # A timeout fails closed as unverified, not consistent
            assert is_consistent is False
            assert "timed out" in message.lower()


class TestFixPoetryLock:
    """Tests for fix_poetry_lock function."""

    def test_successful_fix(self):
        """Test successful poetry lock fix."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            success, message = fix_poetry_lock()

            assert success is True
            assert "updated successfully" in message.lower()
            mock_run.assert_called_once()

    def test_failed_fix(self):
        """Test failed poetry lock fix."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=1, stderr="Error message")
            success, message = fix_poetry_lock()

            assert success is False
            assert "failed" in message.lower()

    def test_fix_uses_isolated_poetry_environment(self, monkeypatch):
        """Generated-project Poetry lock fixes must use the isolation contract."""
        ambient_venv = "/tmp/ambient-venv"
        ambient_venv_bin = f"{ambient_venv}/bin"
        monkeypatch.setenv("VIRTUAL_ENV", ambient_venv)
        monkeypatch.setenv("POETRY_ACTIVE", "1")
        monkeypatch.setenv("PATH", os.pathsep.join((ambient_venv_bin, "/usr/bin")))

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = Mock(returncode=0)
            fix_poetry_lock()

        isolated_env = mock_run.call_args.kwargs["env"]
        assert "VIRTUAL_ENV" not in isolated_env
        assert "POETRY_ACTIVE" not in isolated_env
        assert ambient_venv_bin not in isolated_env["PATH"]
        assert isolated_env["POETRY_VIRTUALENVS_IN_PROJECT"] == "true"

    def test_poetry_not_found(self):
        """Test when poetry is not installed."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError()
            success, message = fix_poetry_lock()

            assert success is False
            assert "failed to run" in message.lower()

    def test_poetry_lock_timeout(self):
        """Test when poetry lock times out."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("poetry", 60)
            success, message = fix_poetry_lock()

            assert success is False
            assert "timed out" in message.lower()

    def test_subprocess_error(self):
        """Test when subprocess error occurs."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.SubprocessError("Error")
            success, message = fix_poetry_lock()

            assert success is False
            assert "failed to run" in message.lower()


class TestLinkDatabaseToService:
    """Tests for link_database_to_service function."""

    def test_successful_link_with_postgres_name(self):
        """Test successful DATABASE_URL link using Postgres service name."""
        with patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="", stderr="")
            success, message = link_database_to_service("myapp", "Postgres")

            assert success is True
            assert "linked successfully" in message.lower()
            # Verify the correct reference format was used
            mock_run.assert_called_once_with(
                [
                    "variable",
                    "set",
                    "DATABASE_URL=${{Postgres.DATABASE_URL}}",
                    "--service",
                    "myapp",
                    "--skip-deploys",
                ],
                timeout=45,
            )

    def test_uses_exact_selected_database_service_name(self):
        """Test the selected custom PostgreSQL service reaches the reference."""
        with patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="", stderr="")
            success, message = link_database_to_service("myapp", "primary-db")

            assert success is True
            assert "linked successfully" in message.lower()
            assert (
                mock_run.call_args.args[0][2]
                == "DATABASE_URL=${{primary-db.DATABASE_URL}}"
            )

    def test_retries_until_postgres_reference_is_ready(self):
        """Test retries when PostgreSQL service is still provisioning."""
        with (
            patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run,
            patch(
                "quickscale_cli.utils._railway_project.get_railway_variables"
            ) as mock_vars,
            patch("time.sleep") as mock_sleep,
        ):
            mock_run.side_effect = [
                TimeoutError("timed out"),
                TimeoutError("timed out"),
                Mock(returncode=0, stdout="", stderr=""),
            ]
            mock_vars.return_value = None
            success, message = link_database_to_service("myapp", "Postgres")

            assert success is True
            assert "linked successfully" in message.lower()
            assert mock_run.call_count == 3
            assert mock_sleep.call_args_list == [
                ((10,), {}),
                ((10,), {}),
            ]

    def test_link_fails_after_all_retries(self):
        """Test function returns helpful failure after exhausting retries."""
        with (
            patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run,
            patch(
                "quickscale_cli.utils._railway_project.get_railway_variables"
            ) as mock_vars,
            patch("time.sleep"),
        ):
            mock_run.return_value = Mock(
                returncode=1,
                stdout="",
                stderr="Service not found",
            )
            mock_vars.return_value = None
            success, message = link_database_to_service("myapp", "Postgres")

            assert success is False
            assert "failed to link" in message.lower()
            assert "after 12 attempts" in message.lower()
            assert mock_run.call_count == 12

    def test_old_database_url_does_not_confirm_selected_service_link(self):
        """A stale URL cannot prove that the selected database was linked."""
        with (
            patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run,
            patch(
                "quickscale_cli.utils._railway_project.get_railway_variables"
            ) as mock_vars,
            patch("time.sleep"),
        ):
            mock_run.return_value = Mock(
                returncode=1,
                stdout="",
                stderr="Database service is still provisioning",
            )
            mock_vars.return_value = {"DATABASE_URL": "postgresql://old-host/old-db"}

            success, message = link_database_to_service("myapp", "primary-db")

            assert success is False
            assert "failed to link" in message.lower()
            assert mock_run.call_count == 12
            mock_vars.assert_not_called()

    def test_link_fails_fast_for_non_retryable_errors(self):
        """Test function does not retry authentication/permission errors."""
        with patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run:
            mock_run.return_value = Mock(
                returncode=1,
                stdout="",
                stderr="Not authenticated. Please run railway login",
            )
            success, message = link_database_to_service("myapp", "Postgres")

            assert success is False
            assert "failed to link" in message.lower()
            assert "not authenticated" in message.lower()
            assert mock_run.call_count == 1

    def test_link_with_different_service_name(self):
        """Test linking with a different service name."""
        with patch("quickscale_cli.utils._railway_cli.run_railway_command") as mock_run:
            mock_run.return_value = Mock(returncode=0, stdout="", stderr="")
            success, _ = link_database_to_service("custom-app-123", "Postgres")

            assert success is True
            call_args = mock_run.call_args[0][0]
            assert "--service" in call_args
            assert "custom-app-123" in call_args


class TestFacadePatchTargets:
    """The facade keeps patch targets effective across the split modules."""

    def test_patched_subprocess_flows_through_npm_probe(self) -> None:
        """Patching the facade subprocess binding reaches the npm probe."""
        with patch("subprocess.run", return_value=Mock(returncode=0)) as runner:
            assert _railway_cli.is_npm_installed() is True

        runner.assert_called_once()

    def test_patched_runner_flows_through_domain_generation(self) -> None:
        """Patching the facade runner reaches Railway domain generation."""
        completed = Mock(
            returncode=0, stdout="Generated domain: https://myapp.up.railway.app"
        )
        with patch.object(
            _railway_cli, "run_railway_command", return_value=completed
        ) as runner:
            domain = _railway_project.generate_railway_domain("svc")

        runner.assert_called_once_with(["domain", "--service", "svc"], timeout=30)
        assert domain == "https://myapp.up.railway.app"

    def test_patched_variable_setter_flows_through_batch(self) -> None:
        """Patching the facade variable setter reaches the batch wrapper."""
        with patch.object(
            _railway_cli, "set_railway_variable", return_value=True
        ) as setter:
            assert _railway_cli.set_railway_variables_batch({"A": "1"}) == (True, [])

        setter.assert_called_once_with(
            "A", "1", service=None, environment=None, skip_deploy=True
        )

    def test_patched_json_reader_flows_through_variables(self) -> None:
        """Patching the facade JSON reader reaches variable retrieval."""
        with patch.object(
            _railway_project,
            "_get_railway_variables_json",
            return_value={"K": "V"},
        ) as reader:
            assert _railway_project.get_railway_variables("svc") == {"K": "V"}

        reader.assert_called_once_with(["variables", "--service", "svc"])
