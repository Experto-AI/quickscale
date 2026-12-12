"""Extended tests for development_commands.py - covering error paths and missing lines."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import Mock, patch
import uuid

import pytest
from click.testing import CliRunner

from quickscale_cli.commands.development_commands import (
    _SUPERUSER_SENTINEL,
    _dependencies_changed_since_last_build,
    _handle_superuser_after_up,
    _handle_up_error,
    _port_owned_by_running_project,
    _run_docker_compose_up,
    _run_docker_exec_command,
    _run_up_services,
    _show_port_conflict_error,
    _superuser_exists_in_backend,
    _update_last_build_timestamp,
    _validate_project_and_docker,
    down,
    logs,
    manage,
    ps,
    shell,
    up,
)
from quickscale_cli.utils.docker_utils import (
    BackendImageIdentity,
    BackendImageIdentityError,
    ComposeIdentity,
    ComposeServiceIdentity,
    ComposeVolumeIdentity,
    DockerComposePluginRequiredError,
    compose_down,
    resolve_compose_identity,
    teardown_compose_environment,
)
from quickscale_cli.utils.project_manager import (
    ProjectConfigLoadError,
    ProjectContainerNotFoundError,
)


# ============================================================================
# _validate_project_and_docker
# ============================================================================


def _clean_compose_environment() -> dict[str, str]:
    """Return a minimal Compose environment without inherited selectors."""
    return {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", "/tmp"),
    }


def _docker_compose_available() -> bool:
    """Return whether the Docker Compose plugin can answer a version probe."""
    if shutil.which("docker") is None:
        return False
    try:
        return (
            subprocess.run(
                ["docker", "compose", "version"],
                capture_output=True,
                text=True,
                timeout=5,
                env=_clean_compose_environment(),
            ).returncode
            == 0
        )
    except OSError, subprocess.SubprocessError:
        return False


def _docker_daemon_available() -> bool:
    """Return whether the Docker daemon can serve a network probe."""
    if not _docker_compose_available():
        return False
    try:
        return (
            subprocess.run(
                ["docker", "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                text=True,
                timeout=5,
                env=_clean_compose_environment(),
            ).returncode
            == 0
        )
    except OSError, subprocess.SubprocessError:
        return False


class TestValidateProjectAndDocker:
    """Tests for _validate_project_and_docker"""

    @patch("quickscale_cli.commands.development_commands.is_docker_running")
    @patch("quickscale_cli.commands.development_commands.is_in_quickscale_project")
    def test_not_in_project(self, mock_project, mock_docker):
        """Exit when not in project directory"""
        mock_project.return_value = False
        with pytest.raises(SystemExit):
            _validate_project_and_docker()

    @patch("quickscale_cli.commands.development_commands.is_docker_running")
    @patch("quickscale_cli.commands.development_commands.is_in_quickscale_project")
    def test_docker_not_running(self, mock_project, mock_docker):
        """Exit when Docker is not running"""
        mock_project.return_value = True
        mock_docker.return_value = False
        with pytest.raises(SystemExit):
            _validate_project_and_docker()


# ============================================================================
# _show_port_conflict_error
# ============================================================================


class TestShowPortConflictError:
    """Tests for _show_port_conflict_error"""

    def test_shows_error(self):
        """Show port conflict error message"""
        _show_port_conflict_error(8000)

    def test_shows_error_string_port(self):
        """Show port conflict error with string port"""
        _show_port_conflict_error("8080")


# ============================================================================
# _handle_up_error
# ============================================================================


class TestHandleUpError:
    """Tests for _handle_up_error"""

    def test_port_conflict_error(self):
        """Handle port conflict in error output"""
        error = subprocess.CalledProcessError(1, ["docker", "compose"])
        error.stderr = "Bind for 0.0.0.0:8000 failed: port is already allocated"
        error.stdout = ""
        _handle_up_error(error)


class TestVerifierComposeProjectPropagation:
    """Only an exact verifier marker changes Compose project selection."""

    @patch("quickscale_cli.commands.development_commands.subprocess.run")
    def test_valid_marker_is_inserted_before_compose_up(self, mock_run, monkeypatch):
        monkeypatch.setenv(
            "QS_VERIFY_COMPOSE_PROJECT",
            "qs-sa117b-" + "a" * 32,
        )
        mock_run.return_value = Mock(returncode=0)

        _run_docker_compose_up(["docker", "compose"], build=False, no_cache=False)

        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            "qs-sa117b-" + "a" * 32,
            "up",
            "-d",
        ]

    @patch("quickscale_cli.commands.development_commands.subprocess.run")
    def test_valid_marker_is_inserted_before_verbose_compose_up(
        self, mock_run, monkeypatch
    ):
        """The marker is preserved on the build/verbose Compose route."""
        marker = "qs-sa117b-" + "b" * 32
        monkeypatch.setenv("QS_VERIFY_COMPOSE_PROJECT", marker)
        mock_run.return_value = Mock(returncode=0)

        _run_docker_compose_up(["docker", "compose"], build=True, no_cache=False)

        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            marker,
            "--progress",
            "plain",
            "up",
            "-d",
            "--build",
        ]

    @pytest.mark.parametrize("marker", [None, "qs-sa117b-bad", "qs-sa117b-" + "A" * 32])
    @patch("quickscale_cli.commands.development_commands.subprocess.run")
    def test_absent_or_malformed_marker_preserves_ordinary_command(
        self, mock_run, monkeypatch, marker
    ):
        if marker is None:
            monkeypatch.delenv("QS_VERIFY_COMPOSE_PROJECT", raising=False)
        else:
            monkeypatch.setenv("QS_VERIFY_COMPOSE_PROJECT", marker)
        mock_run.return_value = Mock(returncode=0)

        _run_docker_compose_up(["docker", "compose"], build=False, no_cache=False)

        assert mock_run.call_args.args[0] == ["docker", "compose", "up", "-d"]

    @patch("quickscale_cli.commands.development_commands.subprocess.run")
    def test_absent_marker_preserves_verbose_compose_argv(self, mock_run, monkeypatch):
        """No marker must leave the build/verbose Compose argv unchanged."""
        monkeypatch.delenv("QS_VERIFY_COMPOSE_PROJECT", raising=False)
        mock_run.return_value = Mock(returncode=0)

        _run_docker_compose_up(["docker", "compose"], build=True, no_cache=False)

        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--progress",
            "plain",
            "up",
            "-d",
            "--build",
        ]

    @patch("quickscale_cli.commands.development_commands.subprocess.run")
    def test_compose_receives_a_copied_identity_environment(self, mock_run):
        """Compose receives identity values without mutating its caller env."""
        mock_run.return_value = Mock(returncode=0)
        environment = {"PORT": "9000"}

        _run_docker_compose_up(
            ["docker", "compose"],
            build=False,
            no_cache=False,
            environment=environment,
        )

        child_environment = mock_run.call_args.kwargs["env"]
        assert child_environment == environment
        assert child_environment is not environment
        assert environment == {"PORT": "9000"}

    def test_generic_error(self):
        """Handle generic error output"""
        error = subprocess.CalledProcessError(1, ["docker", "compose"])
        error.stderr = "Some other error"
        error.stdout = ""
        _handle_up_error(error)

    def test_error_no_output(self):
        """Handle error with no output"""
        error = subprocess.CalledProcessError(1, ["docker", "compose"])
        error.stderr = ""
        error.stdout = ""
        _handle_up_error(error)

    def test_port_conflict_in_stdout(self):
        """Handle port conflict in stdout"""
        error = subprocess.CalledProcessError(1, ["docker", "compose"])
        error.stderr = ""
        error.stdout = "Bind for 0.0.0.0:3000 failed: port is already allocated"
        _handle_up_error(error)


# ============================================================================
# _run_docker_exec_command
# ============================================================================


class TestRunDockerExecCommand:
    """Tests for _run_docker_exec_command"""

    @patch(
        "quickscale_cli.commands._development_up.is_interactive",
        return_value=False,
    )
    @patch("subprocess.run")
    def test_non_interactive_capture(self, mock_run, mock_interactive):
        """Run command in non-interactive mode with capture"""
        mock_run.return_value = Mock(returncode=0, stdout="output", stderr="err")
        _run_docker_exec_command("container", ["echo", "hi"], capture=True)

    @patch(
        "quickscale_cli.commands._development_up.is_interactive",
        return_value=False,
    )
    @patch("subprocess.run")
    def test_non_interactive_no_capture(self, mock_run, mock_interactive):
        """Run command in non-interactive mode without capture"""
        mock_run.return_value = Mock(returncode=0)
        _run_docker_exec_command("container", ["echo", "hi"], capture=False)

    @patch("quickscale_cli.commands._development_up.is_interactive", return_value=True)
    @patch("subprocess.run")
    def test_interactive_mode(self, mock_run, mock_interactive):
        """Run command in interactive mode"""
        mock_run.return_value = Mock(returncode=0)
        _run_docker_exec_command("container", ["bash"])

    @patch(
        "quickscale_cli.commands._development_up.is_interactive",
        return_value=False,
    )
    @patch("subprocess.run")
    def test_unprivileged_command_keeps_runtime_role(self, mock_run, mock_interactive):
        """createsuperuser must not be switched to the superuser DATABASE_URL"""
        mock_run.return_value = Mock(returncode=0, stdout="", stderr="")
        _run_docker_exec_command(
            "container", ["python", "manage.py", "createsuperuser"], capture=True
        )
        docker_cmd = mock_run.call_args.args[0]
        assert "QS_RUNTIME_DB_URL=" not in docker_cmd
        assert not any("QS_PRIVILEGED_COMMAND" in arg for arg in docker_cmd)

    @patch(
        "quickscale_cli.commands._development_up.is_interactive",
        return_value=False,
    )
    @patch("subprocess.run")
    def test_privileged_command_clears_runtime_url_with_exemption(
        self, mock_run, mock_interactive
    ):
        """migrate runs as superuser with the matching sanctioned exemption"""
        mock_run.return_value = Mock(returncode=0, stdout="", stderr="")
        _run_docker_exec_command(
            "container",
            ["python", "manage.py", "migrate"],
            capture=True,
            privileged_command="migrate",
        )
        docker_cmd = mock_run.call_args.args[0]
        assert docker_cmd[:6] == [
            "docker",
            "exec",
            "-e",
            "QS_RUNTIME_DB_URL=",
            "-e",
            "QS_PRIVILEGED_COMMAND=migrate",
        ]

    def test_unsanctioned_privileged_command_is_rejected(self):
        with pytest.raises(ValueError):
            _run_docker_exec_command(
                "container",
                ["python", "manage.py", "shell"],
                privileged_command="shell",
            )


# ============================================================================
# _superuser_exists_in_backend
# ============================================================================


class TestSuperuserExistsInBackend:
    """Tests for _superuser_exists_in_backend"""

    _DJANGO_BANNER = "12 objects imported automatically (use -v 2 for details).\n"

    @patch("subprocess.run")
    def test_banner_plus_sentinel_0_returns_false(self, mock_run):
        """Return False when Django banner precedes QS_SUPERUSER=0."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout=self._DJANGO_BANNER + "QS_SUPERUSER=0\n",
            stderr="",
        )

        assert _superuser_exists_in_backend("myproject-backend-1") is False

    @patch("subprocess.run")
    def test_banner_plus_sentinel_1_returns_true(self, mock_run):
        """Return True when Django banner precedes QS_SUPERUSER=1."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout=self._DJANGO_BANNER + "QS_SUPERUSER=1\n",
            stderr="",
        )

        assert _superuser_exists_in_backend("myproject-backend-1") is True

    @patch("subprocess.run")
    def test_banner_without_sentinel_returns_none(self, mock_run):
        """Return None when banner is present but sentinel line is absent."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout=self._DJANGO_BANNER,
            stderr="",
        )

        assert _superuser_exists_in_backend("myproject-backend-1") is None

    @patch("subprocess.run")
    def test_nonzero_exit_operational_error_returns_none(self, mock_run):
        """Return None when manage.py shell exits non-zero (e.g. OperationalError)."""
        mock_run.return_value = Mock(
            returncode=1,
            stdout="",
            stderr="django.db.utils.OperationalError",
        )

        assert _superuser_exists_in_backend("myproject-backend-1") is None

    @patch("subprocess.run")
    def test_empty_stdout_returns_none(self, mock_run):
        """Return None when stdout is completely empty (no banner, no sentinel)."""
        mock_run.return_value = Mock(returncode=0, stdout="", stderr="")

        assert _superuser_exists_in_backend("myproject-backend-1") is None

    @patch("subprocess.run")
    def test_malformed_sentinel_value_returns_none(self, mock_run):
        """Return None when sentinel line has an unexpected value."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout="QS_SUPERUSER=maybe\n",
            stderr="",
        )

        assert _superuser_exists_in_backend("myproject-backend-1") is None

    # --- producer argv / script / subprocess inspection ---

    # Independent expected probe script — matches the literal inline script in
    # _superuser_exists_in_backend but is NOT derived from observed argv.
    _EXPECTED_PROBE_SCRIPT = (
        "from django.contrib.auth import get_user_model; "
        "import sys; "
        "exists = get_user_model().objects.filter(is_superuser=True).exists(); "
        "print(f'QS_SUPERUSER={int(exists)}'); "
        "sys.exit(0)"
    )

    @patch("subprocess.run")
    def test_probe_complete_argv(self, mock_run):
        """The probe passes the exact docker exec argv to subprocess.run.

        The expected script is a literal independent of the observed argv so
        that any future change to the inline probe script is caught as a
        diff, not silently accepted.
        """
        mock_run.return_value = Mock(
            returncode=0,
            stdout="QS_SUPERUSER=0\n",
            stderr="",
        )
        _superuser_exists_in_backend("myapp-backend-1")

        assert mock_run.call_args.args[0] == [
            "docker",
            "exec",
            "myapp-backend-1",
            "python",
            "manage.py",
            "shell",
            "-c",
            self._EXPECTED_PROBE_SCRIPT,
        ]

    @patch("subprocess.run")
    def test_probe_script_contains_orm_query(self, mock_run):
        """The inline script queries get_user_model().objects.filter(is_superuser=True).exists()."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout="QS_SUPERUSER=0\n",
            stderr="",
        )
        _superuser_exists_in_backend("myapp-backend-1")

        script = mock_run.call_args.args[0][-1]
        assert "get_user_model().objects.filter(is_superuser=True).exists()" in script

    @patch("subprocess.run")
    def test_probe_script_emits_sentinel_line(self, mock_run):
        """The inline script prints QS_SUPERUSER={int(exists)}."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout="QS_SUPERUSER=0\n",
            stderr="",
        )
        _superuser_exists_in_backend("myapp-backend-1")

        script = mock_run.call_args.args[0][-1]
        assert "print(f'" in script
        assert _SUPERUSER_SENTINEL in script
        assert "{int(exists)}" in script

    @patch("subprocess.run")
    def test_probe_script_always_exits_zero(self, mock_run):
        """The inline script calls sys.exit(0) unconditionally."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout="QS_SUPERUSER=0\n",
            stderr="",
        )
        _superuser_exists_in_backend("myapp-backend-1")

        script = mock_run.call_args.args[0][-1]
        assert "sys.exit(0)" in script

    @patch("subprocess.run")
    def test_probe_argv_has_no_no_imports_flag(self, mock_run):
        """The probe command does not pass --no-imports to manage.py shell."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout="QS_SUPERUSER=0\n",
            stderr="",
        )
        _superuser_exists_in_backend("myapp-backend-1")

        argv = mock_run.call_args.args[0]
        assert "--no-imports" not in argv

    @patch("subprocess.run")
    def test_probe_subprocess_kwargs_capture_and_text(self, mock_run):
        """subprocess.run is called with capture_output=True and text=True."""
        mock_run.return_value = Mock(
            returncode=0,
            stdout="QS_SUPERUSER=0\n",
            stderr="",
        )
        _superuser_exists_in_backend("myapp-backend-1")

        assert mock_run.call_args.kwargs.get("capture_output") is True
        assert mock_run.call_args.kwargs.get("text") is True

    # --- reverse-scan proof ---

    @patch("subprocess.run")
    def test_reverse_scan_finds_last_sentinel_not_first(self, mock_run):
        """Reverse scan returns the last sentinel line, not the first.

        Django 5.2+ emits an auto-import banner to stdout before the script's
        own output.  If the scan were forward, it would hit the banner first
        and find no sentinel; a forward scan would also be vulnerable to a
        malicious or accidental earlier sentinel line.  Reverse scan ensures
        the *last* sentinel wins.
        """
        mock_run.return_value = Mock(
            returncode=0,
            stdout=(
                "QS_SUPERUSER=0\n"
                "12 objects imported automatically (use -v 2 for details).\n"
                "QS_SUPERUSER=1\n"
            ),
            stderr="",
        )

        assert _superuser_exists_in_backend("myproject-backend-1") is True


# ============================================================================
# _handle_superuser_after_up
# ============================================================================


class TestHandleSuperuserAfterUp:
    """Tests for _handle_superuser_after_up tri-state branching and messages.

    Requires proof that the handler exercises every branch of
    the ``_superuser_exists_in_backend`` tri-state (True / False / None) and
    that each user-facing message is byte-unchanged.

    These tests call ``_handle_superuser_after_up`` directly with a mock config
    and patch ``_superuser_exists_in_backend`` to control the probe result,
    rather than invoking the full ``up`` CLI command.
    """

    def _make_config(self, create_superuser: bool = True):
        """Return a minimal mock config with docker.create_superuser set."""
        config = Mock()
        config.docker = Mock()
        config.docker.create_superuser = create_superuser
        return config

    # --- True path: superuser exists, skip creation ---

    @patch("quickscale_cli.commands._development_up._run_docker_exec_command")
    @patch("quickscale_cli.commands._development_up.is_interactive")
    @patch("quickscale_cli.commands._development_up._superuser_exists_in_backend")
    @patch("quickscale_cli.commands._development_up.get_backend_container_name")
    def test_true_skips_creation_with_message(
        self, mock_container, mock_probe, mock_interactive, mock_exec, capsys
    ):
        """When probe returns True, print skip message and do not create."""
        mock_container.return_value = "myapp-backend-1"
        mock_probe.return_value = True
        mock_interactive.return_value = False

        _handle_superuser_after_up(self._make_config())
        captured = capsys.readouterr()

        # Byte-exact stdout: skip message only, no createsuperuser.
        assert (
            captured.out
            == "ℹ️  Superuser already exists. Skipping createsuperuser step.\n"
        )
        assert captured.err == ""
        mock_exec.assert_not_called()

    # --- False path: no superuser, non-interactive ---

    @patch("quickscale_cli.commands._development_up._run_docker_exec_command")
    @patch("quickscale_cli.commands._development_up.is_interactive")
    @patch("quickscale_cli.commands._development_up._superuser_exists_in_backend")
    @patch("quickscale_cli.commands._development_up.get_backend_container_name")
    def test_false_noninteractive_prints_warning_and_manual_hint(
        self, mock_container, mock_probe, mock_interactive, mock_exec, capsys
    ):
        """When probe returns False in non-interactive mode, warn and hint."""
        mock_container.return_value = "myapp-backend-1"
        mock_probe.return_value = False
        mock_interactive.return_value = False

        _handle_superuser_after_up(self._make_config())
        captured = capsys.readouterr()

        # Byte-exact stdout: secho warning + echo hint, then return.
        assert captured.out == (
            "⚠️  Superuser creation is enabled but requires interactive input.\n"
            "   Run: quickscale manage createsuperuser\n"
        )
        assert captured.err == ""
        mock_exec.assert_not_called()

    # --- False path: no superuser, interactive ---

    @patch("quickscale_cli.commands._development_up._run_docker_exec_command")
    @patch("quickscale_cli.commands._development_up.is_interactive")
    @patch("quickscale_cli.commands._development_up._superuser_exists_in_backend")
    @patch("quickscale_cli.commands._development_up.get_backend_container_name")
    def test_false_interactive_runs_createsuperuser(
        self, mock_container, mock_probe, mock_interactive, mock_exec, capsys
    ):
        """When probe returns False in interactive mode, run createsuperuser."""
        mock_container.return_value = "myapp-backend-1"
        mock_probe.return_value = False
        mock_interactive.return_value = True

        _handle_superuser_after_up(self._make_config())
        captured = capsys.readouterr()

        # Byte-exact stdout: banner only, no warning lines.
        assert captured.out == "👤 Creating Django superuser...\n"
        assert captured.err == ""
        mock_exec.assert_called_once_with(
            "myapp-backend-1",
            ["python", "manage.py", "createsuperuser"],
            capture=False,
        )

    # --- None path: probe returns None, non-interactive ---

    @patch("quickscale_cli.commands._development_up._run_docker_exec_command")
    @patch("quickscale_cli.commands._development_up.is_interactive")
    @patch("quickscale_cli.commands._development_up._superuser_exists_in_backend")
    @patch("quickscale_cli.commands._development_up.get_backend_container_name")
    def test_none_noninteractive_prints_could_not_verify(
        self, mock_container, mock_probe, mock_interactive, mock_exec, capsys
    ):
        """When probe returns None in non-interactive mode, warn with exact message."""
        mock_container.return_value = "myapp-backend-1"
        mock_probe.return_value = None
        mock_interactive.return_value = False

        _handle_superuser_after_up(self._make_config())
        captured = capsys.readouterr()

        # Byte-exact stdout: warning + manual hint, no createsuperuser banner.
        assert captured.out == (
            "⚠️  Could not verify superuser status.\n"
            "   Run: quickscale manage createsuperuser\n"
        )
        assert captured.err == ""
        mock_exec.assert_not_called()

    # --- None path: probe returns None, interactive ---

    @patch("quickscale_cli.commands._development_up._run_docker_exec_command")
    @patch("quickscale_cli.commands._development_up.is_interactive")
    @patch("quickscale_cli.commands._development_up._superuser_exists_in_backend")
    @patch("quickscale_cli.commands._development_up.get_backend_container_name")
    def test_none_interactive_continues_to_createsuperuser(
        self, mock_container, mock_probe, mock_interactive, mock_exec, capsys
    ):
        """When probe returns None in interactive mode, warn then proceed."""
        mock_container.return_value = "myapp-backend-1"
        mock_probe.return_value = None
        mock_interactive.return_value = True

        _handle_superuser_after_up(self._make_config())
        captured = capsys.readouterr()

        # Byte-exact stdout: warning + proceed banner + createsuperuser banner.
        assert captured.out == (
            "⚠️  Could not verify superuser status.\n"
            "   Proceeding with interactive superuser creation.\n"
            "👤 Creating Django superuser...\n"
        )
        assert captured.err == ""
        mock_exec.assert_called_once_with(
            "myapp-backend-1",
            ["python", "manage.py", "createsuperuser"],
            capture=False,
        )

    # --- Guard: config=None does nothing ---

    @patch("quickscale_cli.commands.development_commands.subprocess.run")
    def test_config_none_does_nothing(self, mock_run):
        """When config is None the handler returns without probing."""
        mock_run.return_value = Mock(returncode=0, stdout="", stderr="")

        _handle_superuser_after_up(None)

        mock_run.assert_not_called()

    # --- Guard: create_superuser=False does nothing ---

    @patch("quickscale_cli.commands.development_commands.subprocess.run")
    def test_create_superuser_false_does_nothing(self, mock_run):
        """When create_superuser is False the handler returns without probing."""
        config = self._make_config(create_superuser=False)
        mock_run.return_value = Mock(returncode=0, stdout="", stderr="")

        _handle_superuser_after_up(config)

        mock_run.assert_not_called()


# ============================================================================
# _dependencies_changed_since_last_build
# ============================================================================


class TestDependenciesChanged:
    """Tests for _dependencies_changed_since_last_build"""

    def test_no_build_state_file(self, tmp_path, monkeypatch):
        """Return False when no build state file"""
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".quickscale").mkdir()
        assert _dependencies_changed_since_last_build() is False

    def test_no_pyproject_file(self, tmp_path, monkeypatch):
        """Return False when no pyproject.toml"""
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".quickscale").mkdir()
        import json

        build_state = tmp_path / ".quickscale" / "build_state.json"
        build_state.write_text(
            json.dumps({"pyproject_mtime": 0, "poetry_lock_mtime": 0})
        )
        assert _dependencies_changed_since_last_build() is False

    def test_dependencies_changed(self, tmp_path, monkeypatch):
        """Return True when dependencies changed"""
        monkeypatch.chdir(tmp_path)
        import json

        (tmp_path / ".quickscale").mkdir()
        (tmp_path / "pyproject.toml").write_text("old")
        (tmp_path / "poetry.lock").write_text("old")

        build_state = tmp_path / ".quickscale" / "build_state.json"
        build_state.write_text(
            json.dumps({"pyproject_mtime": 0, "poetry_lock_mtime": 0})
        )

        assert _dependencies_changed_since_last_build() is True

    def test_dependencies_not_changed(self, tmp_path, monkeypatch):
        """Return False when dependencies unchanged"""
        monkeypatch.chdir(tmp_path)
        import json

        (tmp_path / ".quickscale").mkdir()
        (tmp_path / "pyproject.toml").write_text("content")
        (tmp_path / "poetry.lock").write_text("content")

        current_mtime = (tmp_path / "pyproject.toml").stat().st_mtime
        lock_mtime = (tmp_path / "poetry.lock").stat().st_mtime

        build_state = tmp_path / ".quickscale" / "build_state.json"
        build_state.write_text(
            json.dumps(
                {
                    "pyproject_mtime": current_mtime + 1,
                    "poetry_lock_mtime": lock_mtime + 1,
                }
            )
        )

        assert _dependencies_changed_since_last_build() is False

    def test_corrupt_build_state(self, tmp_path, monkeypatch):
        """Return False when build state is corrupt"""
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".quickscale").mkdir()
        (tmp_path / "pyproject.toml").write_text("content")
        (tmp_path / "poetry.lock").write_text("content")

        build_state = tmp_path / ".quickscale" / "build_state.json"
        build_state.write_text("not json")

        assert _dependencies_changed_since_last_build() is False


# ============================================================================
# _update_last_build_timestamp
# ============================================================================


class TestUpdateLastBuildTimestamp:
    """Tests for _update_last_build_timestamp"""

    def test_creates_build_state(self, tmp_path, monkeypatch):
        """Create build state file"""
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("content")
        (tmp_path / "poetry.lock").write_text("content")
        (tmp_path / ".quickscale").mkdir()

        _update_last_build_timestamp()

        import json

        build_state = tmp_path / ".quickscale" / "build_state.json"
        assert build_state.exists()
        data = json.loads(build_state.read_text())
        assert "pyproject_mtime" in data
        assert "poetry_lock_mtime" in data

    def test_creates_directory(self, tmp_path, monkeypatch):
        """Create .quickscale directory if missing"""
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("content")
        (tmp_path / "poetry.lock").write_text("content")

        _update_last_build_timestamp()
        assert (tmp_path / ".quickscale" / "build_state.json").exists()

    def test_no_dependency_files(self, tmp_path, monkeypatch):
        """Handle missing dependency files"""
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".quickscale").mkdir()

        _update_last_build_timestamp()

        import json

        data = json.loads((tmp_path / ".quickscale" / "build_state.json").read_text())
        assert data["pyproject_mtime"] == 0
        assert data["poetry_lock_mtime"] == 0


# ============================================================================
# Up command - port conflict and dependency warning
# ============================================================================


class TestUpCommandExtended:
    """Extended tests for up command"""

    @staticmethod
    def _invoke_up_with_patched_steps(**overrides):
        """Invoke up with its external steps isolated for error-path tests.

        The namespace admission reads the user's Compose owner cache and probes
        Docker for a checkout witness or an established target, so the
        invocation gets a throwaway home and an explicitly vacant namespace with
        no established target; otherwise another checkout's record or the host
        daemon changes the outcome.
        """
        from contextlib import ExitStack
        import tempfile

        targets = {
            "_validate_theme_preflight_for_up": Mock(),
            "_validate_project_and_docker": Mock(),
            "get_project_config": Mock(return_value=None),
            "_backend_compose_environment": Mock(return_value={}),
            "_dependencies_changed_since_last_build": Mock(return_value=False),
            "resolve_compose_identity": Mock(return_value=None),
            "compose_project_present": Mock(return_value=False),
            "effective_backend_port": Mock(return_value=8000),
            "is_port_available": Mock(return_value=True),
            "_port_owned_by_running_project": Mock(return_value=False),
            "_run_up_services": Mock(),
        }
        targets.update(overrides)
        with ExitStack() as stack, tempfile.TemporaryDirectory() as home:
            stack.enter_context(patch.dict(os.environ, {"HOME": home}))
            stack.enter_context(
                patch(
                    "quickscale_cli.utils._docker_ownership.namespace_witness",
                    return_value=(None, None),
                )
            )
            stack.enter_context(
                patch(
                    "quickscale_cli.utils._docker_ownership.established_target_conflict",
                    return_value=None,
                )
            )
            for name, replacement in targets.items():
                stack.enter_context(
                    patch(
                        f"quickscale_cli.commands.development_commands.{name}",
                        replacement,
                    )
                )
            result = CliRunner().invoke(up)
        return result, targets

    def test_up_identity_failure_happens_before_compose(self):
        """Malformed identity input prevents the Compose subprocess."""
        runner = CliRunner()

        with runner.isolated_filesystem():
            with open("Dockerfile", "w") as dockerfile:
                dockerfile.write("FROM python:3.14-slim\n")
            with (
                patch(
                    "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.commands.development_commands.is_docker_running",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.commands.development_commands.get_project_config",
                    return_value=None,
                ),
                patch(
                    "quickscale_cli.commands._development_identity.build_backend_compose_environment",
                    side_effect=BackendImageIdentityError("bad generated input"),
                ),
                patch(
                    "quickscale_cli.commands.development_commands.subprocess.run"
                ) as mock_run,
            ):
                result = runner.invoke(up)

        assert result.exit_code == 1
        assert "Backend image identity is invalid" in result.output
        mock_run.assert_not_called()

    def test_identity_helper_failure_type_is_not_silently_replaced(self):
        """The focused test imports the typed identity result used by callers."""
        identity = BackendImageIdentity("image", "digest", b"manifest")
        assert identity.image_reference == identity.reference

    def test_up_aborts_when_quickscale_yml_is_invalid(self):
        """Development up should fail hard when strict config loading fails."""
        runner = CliRunner()

        with patch(
            "quickscale_cli.commands.development_commands.is_in_quickscale_project",
            return_value=True,
        ):
            with patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands.development_commands.get_project_config",
                    side_effect=ProjectConfigLoadError(
                        "Invalid quickscale.yml: Line 8: Legacy auth desired-config key 'modules.auth.allow_registration' is no longer supported\n"
                        "  Suggestion: Use modules.auth.registration_enabled: true|false."
                    ),
                ):
                    result = runner.invoke(up)

        assert result.exit_code == 1
        assert "quickscale.yml is invalid" in result.output
        assert "allow_registration" in result.output
        assert "registration_enabled" in result.output

    def test_up_port_conflict(self):
        """An unrelated port owner still refuses clearly."""
        result, targets = self._invoke_up_with_patched_steps(
            is_port_available=Mock(return_value=False),
            _port_owned_by_running_project=Mock(return_value=False),
        )

        assert result.exit_code == 1
        assert "already in use" in result.output
        targets["_run_up_services"].assert_not_called()

    def test_up_reconciles_own_running_backend(self):
        """A port held by this project's running stack reaches Compose."""
        result, targets = self._invoke_up_with_patched_steps(
            is_port_available=Mock(return_value=False),
            _port_owned_by_running_project=Mock(return_value=True),
        )

        assert result.exit_code == 0, result.output
        assert "held by this project's running backend" in result.output
        targets["_port_owned_by_running_project"].assert_called_once_with(8000, None)
        targets["_run_up_services"].assert_called_once_with(
            None, False, False, {}, None
        )

    def test_up_skips_ownership_probe_when_port_is_available(self):
        """An available port needs no container inspection."""
        result, targets = self._invoke_up_with_patched_steps()

        assert result.exit_code == 0, result.output
        targets["_port_owned_by_running_project"].assert_not_called()

    def test_ownership_probe_uses_the_resolved_compose_project(self):
        """The probe uses the project Compose itself resolves."""
        identity = ComposeIdentity("resolved-project", Path("."), {})
        with (
            patch(
                "quickscale_cli.commands._development_identity.get_compose_project_name",
            ) as compose_name,
            patch(
                "quickscale_cli.commands._development_identity.port_published_by_compose_project",
                return_value=True,
            ) as probe,
        ):
            assert _port_owned_by_running_project(8123, identity) is True

        compose_name.assert_not_called()
        probe.assert_called_once_with(8123, "resolved-project")

    def test_ownership_probe_falls_back_to_the_compose_project_name(self):
        """An unavailable Compose identity keeps the environment fallback."""
        with (
            patch(
                "quickscale_cli.commands._development_identity.get_compose_project_name",
                return_value="compose-project",
            ) as compose_name,
            patch(
                "quickscale_cli.commands._development_identity.port_published_by_compose_project",
                return_value=True,
            ) as probe,
        ):
            assert _port_owned_by_running_project(8123, None) is True

        compose_name.assert_called_once_with()
        probe.assert_called_once_with(8123, "compose-project")

    def test_ownership_probe_prefers_verifier_compose_project(self, monkeypatch):
        """A verifier-owned Compose name overrides the environment otherwise."""
        marker = "qs-sa117b-" + "c" * 32
        monkeypatch.setenv("QS_VERIFY_COMPOSE_PROJECT", marker)
        with (
            patch(
                "quickscale_cli.commands._development_identity.get_compose_project_name",
            ) as compose_name,
            patch(
                "quickscale_cli.commands._development_identity.port_published_by_compose_project",
                return_value=True,
            ) as probe,
        ):
            assert _port_owned_by_running_project(8123, None) is True

        compose_name.assert_not_called()
        probe.assert_called_once_with(8123, marker)

    def test_up_resolves_the_effective_compose_identity_once(self):
        """The preflight consumes one resolved identity, not a second guess.

        The namespace reads are pinned to the unclaimed case so the assertion
        does not depend on a checkout's ambient owner record.
        """
        identity = ComposeIdentity(
            "resolved-project",
            Path("."),
            {
                "backend": ComposeServiceIdentity(
                    "backend", "resolved-project_backend", (8123,)
                )
            },
        )
        with (
            patch(
                "quickscale_cli.commands._development_identity._compose_start_lock.namespace_owner_conflict",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._development_identity._compose_start_lock.namespace_owner_database",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._development_identity._compose_start_lock.namespace_owner_recorded",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._development_identity._verify_up_witness",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._development_identity.startup_migrations_skipped",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands._docker_evidence.startup_migrations_skipped",
                return_value=True,
            ),
        ):
            with CliRunner().isolated_filesystem():
                result, targets = self._invoke_up_with_patched_steps(
                    compose_project_present=Mock(return_value=True),
                    resolve_compose_identity=Mock(return_value=identity),
                    effective_backend_port=Mock(return_value=8123),
                    is_port_available=Mock(return_value=False),
                    _port_owned_by_running_project=Mock(return_value=True),
                )

                assert result.exit_code == 0, result.output
                targets["resolve_compose_identity"].assert_called_once_with(
                    Path.cwd(), environment={}
                )
                targets["is_port_available"].assert_called_once_with(8123)
                targets["_port_owned_by_running_project"].assert_called_once_with(
                    8123, identity
                )
                targets["_run_up_services"].assert_called_once_with(
                    None,
                    False,
                    False,
                    {},
                    identity,
                    pending_claim=(True, None),
                )

    def test_up_skips_the_port_probe_without_a_fixed_backend_publication(self):
        """A resolved stack with an ephemeral backend port has no port to probe."""
        identity = ComposeIdentity(
            "resolved-project",
            Path("."),
            {"backend": ComposeServiceIdentity("backend", "resolved_backend")},
        )
        result, targets = self._invoke_up_with_patched_steps(
            compose_project_present=Mock(return_value=True),
            resolve_compose_identity=Mock(return_value=identity),
            is_port_available=Mock(return_value=False),
        )

        assert result.exit_code == 0, result.output
        targets["is_port_available"].assert_not_called()
        targets["effective_backend_port"].assert_not_called()
        targets["_port_owned_by_running_project"].assert_not_called()
        targets["_run_up_services"].assert_called_once()

    def test_up_refuses_a_different_apply_compose_digest(self):
        """A child up keeps the model the apply volume census inspected."""
        identity = ComposeIdentity(
            "resolved-project",
            Path("."),
            {"backend": ComposeServiceIdentity("backend", "resolved_backend", (8123,))},
            {},
            "current-digest",
        )
        result, targets = self._invoke_up_with_patched_steps(
            _backend_compose_environment=Mock(
                return_value={"_QS_COMPOSE_CONFIG_DIGEST": "census-digest"}
            ),
            compose_project_present=Mock(return_value=True),
            resolve_compose_identity=Mock(return_value=identity),
        )

        assert result.exit_code == 1
        assert "Compose inputs changed after the volume check" in result.output
        targets["is_port_available"].assert_not_called()
        targets["_run_up_services"].assert_not_called()

    def test_up_accepts_the_matching_apply_compose_digest(self):
        identity = ComposeIdentity(
            "resolved-project",
            Path("."),
            {"backend": ComposeServiceIdentity("backend", "resolved_backend", (8123,))},
            {},
            "same-digest",
        )
        result, targets = self._invoke_up_with_patched_steps(
            _backend_compose_environment=Mock(
                return_value={"_QS_COMPOSE_CONFIG_DIGEST": "same-digest"}
            ),
            compose_project_present=Mock(return_value=True),
            resolve_compose_identity=Mock(return_value=identity),
            is_port_available=Mock(return_value=True),
        )

        assert result.exit_code == 0, result.output
        targets["_run_up_services"].assert_called_once()

    def test_up_refuses_the_census_digest_when_compose_disappears(self):
        """An inherited census digest requires a resolved matching model."""
        result, targets = self._invoke_up_with_patched_steps(
            _backend_compose_environment=Mock(
                return_value={"_QS_COMPOSE_CONFIG_DIGEST": "census-digest"}
            ),
            compose_project_present=Mock(return_value=False),
            resolve_compose_identity=Mock(return_value=None),
        )

        assert result.exit_code == 1
        assert "Compose inputs changed after the volume check" in result.output
        targets["_run_up_services"].assert_not_called()

    @patch("quickscale_cli.commands.development_commands.subprocess.run")
    def test_frozen_config_is_piped_to_compose(self, mock_run, monkeypatch):
        """The startup consumes the model the last resolution checked."""
        monkeypatch.delenv("QS_VERIFY_COMPOSE_PROJECT", raising=False)
        mock_run.return_value = Mock(returncode=0)

        _run_docker_compose_up(
            ["docker", "compose"],
            False,
            False,
            environment={},
            config_json='{"name": "app"}',
        )

        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "-f",
            "-",
            "up",
            "-d",
        ]
        assert mock_run.call_args.kwargs["input"] == '{"name": "app"}'
        assert mock_run.call_args.kwargs["env"]["COMPOSE_DISABLE_ENV_FILE"] == "1"

    @patch("quickscale_cli.commands.development_commands.subprocess.run")
    def test_frozen_launch_strips_dotenv_selectors(self, mock_run):
        """A frozen model cannot tell a disabled service from a removed one."""
        mock_run.return_value = Mock(returncode=0)

        _run_docker_compose_up(
            ["docker", "compose"],
            False,
            False,
            environment={
                "COMPOSE_REMOVE_ORPHANS": "1",
                "COMPOSE_ENV_FILES": ".env",
            },
            config_json='{"name": "app"}',
        )

        environment = mock_run.call_args.kwargs["env"]
        assert "COMPOSE_REMOVE_ORPHANS" not in environment
        assert "COMPOSE_ENV_FILES" not in environment
        assert environment["COMPOSE_DISABLE_ENV_FILE"] == "1"

    def test_up_launches_from_the_checked_compose_model(self):
        identity = ComposeIdentity(
            "app",
            Path("."),
            {"backend": ComposeServiceIdentity("backend", "app_backend")},
            {},
            "census-digest",
            '{"name": "app"}',
        )
        calls: dict[str, object] = {}

        def _compose(*args, **kwargs):
            calls.update(kwargs)

        with (
            patch(
                "quickscale_cli.commands.development_commands._require_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch(
                "quickscale_cli.commands.development_commands._run_docker_compose_up",
                _compose,
            ),
            patch(
                "quickscale_cli.commands.development_commands._run_migrations_after_up"
            ),
            patch(
                "quickscale_cli.commands.development_commands._handle_superuser_after_up"
            ),
        ):
            _run_up_services(None, False, False, {}, identity)

        assert calls["config_json"] == '{"name": "app"}'
        assert calls["project_name"] == "app"

    @patch("quickscale_cli.commands.development_commands.subprocess.run")
    def test_checked_project_name_is_flagged_for_the_frozen_launch(self, mock_run):
        """The CLI flag binds the launch without changing interpolation."""
        mock_run.return_value = Mock(returncode=0)

        _run_docker_compose_up(
            ["docker", "compose"],
            False,
            False,
            environment={},
            config_json='{"name": "checked"}',
            project_name="checked",
        )

        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            "checked",
            "-f",
            "-",
            "up",
            "-d",
        ]
        assert mock_run.call_args.kwargs["input"] == '{"name": "checked"}'

    def test_up_with_dependency_warning(self):
        """Test up with stale dependencies warning"""
        runner = CliRunner()

        with patch(
            "quickscale_cli.commands.development_commands.is_in_quickscale_project",
            return_value=True,
        ):
            with patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands.development_commands.is_port_available",
                    return_value=True,
                ):
                    with patch(
                        "quickscale_cli.commands.development_commands._dependencies_changed_since_last_build",
                        return_value=True,
                    ):
                        with patch(
                            "quickscale_cli.commands._development_identity.get_docker_compose_command",
                            return_value=["docker", "compose"],
                        ):
                            with patch(
                                "quickscale_cli.commands._development_up.get_backend_container_name",
                                return_value="myproject-backend-1",
                            ):
                                with patch(
                                    "subprocess.run", return_value=Mock(returncode=0)
                                ):
                                    result = runner.invoke(up)
                                    assert result.exit_code == 0
                                    assert (
                                        "Dependencies may have changed" in result.output
                                    )

    def test_up_refuses_when_compose_identity_is_unavailable(self):
        """A broken effective Compose model refuses before any port guess."""
        runner = CliRunner()

        with (
            patch(
                "quickscale_cli.commands.development_commands._validate_theme_preflight_for_up"
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.get_project_config",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.compose_project_present",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch("subprocess.run") as mock_run,
        ):
            result = runner.invoke(up)

        assert result.exit_code == 1
        assert "Could not resolve" in result.output
        mock_run.assert_not_called()

    def test_up_reports_missing_plugin_before_generic_config_refusal(self):
        """A real project keeps the dedicated Compose v2 remediation."""
        runner = CliRunner()

        with runner.isolated_filesystem():
            Path("docker-compose.yml").write_text("services: {}\n")
            with (
                patch(
                    "quickscale_cli.commands.development_commands._validate_theme_preflight_for_up"
                ),
                patch(
                    "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.commands.development_commands.is_docker_running",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.commands.development_commands.get_project_config",
                    return_value=None,
                ),
                patch(
                    "quickscale_cli.commands.development_commands._backend_compose_environment",
                    return_value={},
                ),
                patch(
                    "quickscale_cli.commands.development_commands.compose_project_present",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.commands.development_commands.resolve_compose_identity",
                    return_value=None,
                ),
                patch(
                    "quickscale_cli.commands._development_identity.get_docker_compose_command",
                    side_effect=DockerComposePluginRequiredError("no plugin"),
                ),
            ):
                result = runner.invoke(up)

        assert result.exit_code == 1
        assert "Compose v2 plugin is required" in result.output
        assert "Could not resolve" not in result.output

    def test_up_requires_compose_v2_plugin(self):
        """Test up shows remediation when the Compose v2 plugin is unavailable."""
        runner = CliRunner()

        with patch(
            "quickscale_cli.commands.development_commands.is_in_quickscale_project",
            return_value=True,
        ):
            with patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands.development_commands.is_port_available",
                    return_value=True,
                ):
                    with patch(
                        "quickscale_cli.commands._development_identity.get_docker_compose_command",
                        side_effect=DockerComposePluginRequiredError(
                            "Docker Compose v2 is required."
                        ),
                    ):
                        result = runner.invoke(up)

        assert result.exit_code == 1
        assert "Docker Compose v2 plugin is required" in result.output
        assert "docker compose" in result.output


# ============================================================================
# Down command - port release warning
# ============================================================================


class TestLogsAndPsIdentity:
    """Logs and ps follow the effective project and service model."""

    def test_logs_uses_the_effective_project_and_accepts_its_services(self):
        runner = CliRunner()
        identity = ComposeIdentity(
            "resolved-project",
            Path("."),
            {
                "backend": ComposeServiceIdentity("backend", "resolved_backend"),
                "worker": ComposeServiceIdentity("worker", "resolved_worker"),
            },
        )

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = runner.invoke(logs, ["worker"])

        assert result.exit_code == 0, result.output
        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            "resolved-project",
            "logs",
            "worker",
        ]

    def test_logs_rejects_a_service_outside_the_effective_model(self):
        runner = CliRunner()
        identity = ComposeIdentity(
            "resolved-project",
            Path("."),
            {"backend": ComposeServiceIdentity("backend", "resolved_backend")},
        )

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
        ):
            result = runner.invoke(logs, ["worker"])

        assert result.exit_code == 2
        assert "not declared" in result.output

    def test_logs_rejects_a_raw_file_service_outside_the_effective_model(
        self, tmp_path, monkeypatch
    ):
        """A raw compose file cannot override a resolved effective service set."""
        (tmp_path / "docker-compose.yml").write_text(
            "services:\n  backend:\n    image: app\n  worker:\n    image: worker\n"
        )
        monkeypatch.chdir(tmp_path)
        identity = ComposeIdentity(
            "app",
            tmp_path,
            {"backend": ComposeServiceIdentity("backend", "app_backend")},
        )

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch("subprocess.run") as mock_run,
        ):
            result = CliRunner().invoke(logs, ["worker"])

        assert result.exit_code == 2
        assert "not declared by the effective Compose configuration" in result.output
        mock_run.assert_not_called()

    def test_ps_uses_the_effective_project(self):
        runner = CliRunner()
        identity = ComposeIdentity("resolved-project", Path("."), {})

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = runner.invoke(ps)

        assert result.exit_code == 0, result.output
        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            "resolved-project",
            "ps",
        ]


class TestInspectionWithoutImageInputs:
    """Down, logs and ps address the Compose project without building an image."""

    @staticmethod
    def _unreadable_image_inputs(monkeypatch):
        def _raise(*args, **kwargs):
            raise BackendImageIdentityError("unreadable Dockerfile")

        monkeypatch.setattr(
            "quickscale_cli.utils.docker_utils.build_backend_image_identity",
            _raise,
        )

    def test_down_works_without_readable_image_inputs(self, tmp_path, monkeypatch):
        """Teardown needs the Compose project, not the image build inputs."""
        monkeypatch.delenv("QS_RESOURCE_PREFIX", raising=False)
        monkeypatch.delenv("QS_BACKEND_IMAGE", raising=False)
        monkeypatch.delenv("QS_BACKEND_IMAGE_DIGEST", raising=False)
        monkeypatch.setenv("COMPOSE_REMOVE_ORPHANS", "1")
        (tmp_path / "docker-compose.yml").write_text("name: app\nservices: {}\n")
        monkeypatch.chdir(tmp_path)
        self._unreadable_image_inputs(monkeypatch)
        identity = ComposeIdentity(
            "app", tmp_path, {}, {}, "", '{"name": "app", "services": {}}'
        )

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = CliRunner().invoke(down)

        assert result.exit_code == 0, result.output
        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            "app",
            "-f",
            "-",
            "down",
        ]
        assert mock_run.call_args.kwargs["input"] == identity.config_json
        environment = mock_run.call_args.kwargs["env"]
        assert environment["QS_RESOURCE_PREFIX"] == tmp_path.name
        assert "QS_BACKEND_IMAGE" not in environment
        assert "COMPOSE_REMOVE_ORPHANS" not in environment
        assert environment["COMPOSE_DISABLE_ENV_FILE"] == "1"

    def test_down_preserves_an_inherited_image_override(self, tmp_path, monkeypatch):
        """An operator-supplied image value survives the inspection fallback."""
        monkeypatch.delenv("QS_RESOURCE_PREFIX", raising=False)
        monkeypatch.setenv("QS_BACKEND_IMAGE", "operator-image")
        (tmp_path / "docker-compose.yml").write_text("name: app\nservices: {}\n")
        monkeypatch.chdir(tmp_path)
        self._unreadable_image_inputs(monkeypatch)
        identity = ComposeIdentity(
            "app", tmp_path, {}, {}, "", '{"name": "app", "services": {}}'
        )

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = CliRunner().invoke(down)

        assert result.exit_code == 0, result.output
        environment = mock_run.call_args.kwargs["env"]
        assert environment["QS_BACKEND_IMAGE"] == "operator-image"

    def test_logs_works_without_readable_image_inputs(self, tmp_path, monkeypatch):
        (tmp_path / "docker-compose.yml").write_text("name: app\nservices: {}\n")
        monkeypatch.chdir(tmp_path)
        self._unreadable_image_inputs(monkeypatch)
        identity = ComposeIdentity(
            "app", tmp_path, {}, {}, "", '{"name": "app", "services": {}}'
        )

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = CliRunner().invoke(logs)

        assert result.exit_code == 0, result.output
        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            "app",
            "logs",
        ]

    def test_ps_works_without_readable_image_inputs(self, tmp_path, monkeypatch):
        (tmp_path / "docker-compose.yml").write_text("name: app\nservices: {}\n")
        monkeypatch.chdir(tmp_path)
        self._unreadable_image_inputs(monkeypatch)
        identity = ComposeIdentity(
            "app", tmp_path, {}, {}, "", '{"name": "app", "services": {}}'
        )

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = CliRunner().invoke(ps)

        assert result.exit_code == 0, result.output
        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            "app",
            "ps",
        ]

    def test_inspection_keeps_image_values_when_inputs_are_readable(
        self, tmp_path, monkeypatch
    ):
        """Readable build inputs keep the image values custom models expect."""
        (tmp_path / "docker-compose.yml").write_text("services: {}\n")
        (tmp_path / "Dockerfile").write_text("FROM python:3.14-slim\n")
        (tmp_path / "pyproject.toml").write_text(
            '[project]\nname = "demo"\nversion = "1.0.0"\n'
            'requires-python = ">=3.14,<3.15"\n'
        )
        (tmp_path / "poetry.lock").write_text("lock")
        modules = tmp_path / "modules" / "auth"
        modules.mkdir(parents=True)
        (modules / "pyproject.toml").write_text(
            '[tool.poetry]\nname = "quickscale-module-auth"\nversion = "0.1.0"\n'
        )
        monkeypatch.chdir(tmp_path)
        identity = ComposeIdentity("demo", tmp_path, {})

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = CliRunner().invoke(ps)

        assert result.exit_code == 0, result.output
        environment = mock_run.call_args.kwargs["env"]
        assert environment["QS_BACKEND_IMAGE"]
        assert environment["QS_BACKEND_IMAGE_DIGEST"]

    def test_down_refuses_a_namespace_the_unreadable_inputs_cannot_prove(
        self, tmp_path, monkeypatch
    ):
        """A fallback that changes the namespace must not own a teardown."""
        (tmp_path / "docker-compose.yml").write_text(
            'name: "${QS_BACKEND_IMAGE_DIGEST:-fallback-namespace}"\nservices: {}\n'
        )
        monkeypatch.chdir(tmp_path)
        self._unreadable_image_inputs(monkeypatch)
        identity = ComposeIdentity("fallback-namespace", tmp_path, {})

        def _resolve(project, *, environment=None):
            env = environment or {}
            digest = env.get("QS_BACKEND_IMAGE_DIGEST")
            if digest:
                return ComposeIdentity(f"digest-{digest[0]}", tmp_path, {})
            return identity

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                side_effect=_resolve,
            ),
            patch("subprocess.run") as mock_run,
        ):
            result = CliRunner().invoke(down)

        assert result.exit_code == 1
        assert "Could not prove this project's Compose namespace" in result.output
        mock_run.assert_not_called()

    def test_down_refuses_a_service_set_the_unreadable_inputs_cannot_prove(
        self, tmp_path, monkeypatch
    ):
        """A profile switched by the image digest is outside the proven teardown."""
        (tmp_path / "docker-compose.yml").write_text(
            "name: app\n"
            "services:\n"
            "  backend:\n"
            "    image: app\n"
            "  debug:\n"
            "    image: app\n"
            '    profiles: ["${QS_BACKEND_IMAGE_DIGEST:-debug}"]\n'
        )
        monkeypatch.chdir(tmp_path)
        self._unreadable_image_inputs(monkeypatch)
        monkeypatch.setattr(os, "environ", _clean_compose_environment())

        def _resolve(project, *, environment=None):
            env = environment or {}
            digest = env.get("QS_BACKEND_IMAGE_DIGEST")
            services = {"backend": ComposeServiceIdentity("backend", "app_backend")}
            if not digest:
                services["debug"] = ComposeServiceIdentity("debug", "app_debug")
            model = json.dumps(
                {
                    "name": "app",
                    "services": {name: {} for name in services},
                    "networks": {"default": {"name": "app_default"}},
                }
            )
            return ComposeIdentity("app", tmp_path, services, {}, "", model)

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                side_effect=_resolve,
            ),
            patch("subprocess.run") as mock_run,
        ):
            result = CliRunner().invoke(down)

        assert result.exit_code == 1
        assert "service or network targets" in result.output
        mock_run.assert_not_called()

    @pytest.mark.skipif(
        not _docker_compose_available(),
        reason="docker compose is unavailable",
    )
    def test_down_refuses_a_network_status_the_unreadable_inputs_cannot_prove(
        self, tmp_path, monkeypatch
    ):
        """An external network that may have become removable is not proven."""
        managed = tmp_path / "managed"
        external = tmp_path / "external"
        for project, external_line in (
            (managed, ""),
            (external, "    external: true\n"),
        ):
            project.mkdir()
            (project / "docker-compose.yml").write_text(
                "name: app\n"
                "services:\n"
                "  backend:\n"
                "    image: app\n"
                "    networks:\n"
                "      - shared\n"
                "networks:\n"
                "  shared:\n"
                "    name: shared-net\n" + external_line
            )
        environment = _clean_compose_environment()
        managed_identity = resolve_compose_identity(managed, environment=environment)
        external_identity = resolve_compose_identity(external, environment=environment)
        assert managed_identity is not None
        assert external_identity is not None
        monkeypatch.chdir(managed)
        self._unreadable_image_inputs(monkeypatch)
        monkeypatch.setattr(os, "environ", _clean_compose_environment())

        def _resolve(project, *, environment=None):
            env = environment or {}
            if env.get("QS_BACKEND_IMAGE_DIGEST"):
                return external_identity
            return managed_identity

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                side_effect=_resolve,
            ),
            patch("subprocess.run") as mock_run,
        ):
            result = CliRunner().invoke(down)

        assert result.exit_code == 1
        assert "service or network targets" in result.output
        mock_run.assert_not_called()

    @pytest.mark.skipif(
        not _docker_compose_available(),
        reason="docker compose is unavailable",
    )
    def test_down_refuses_a_dotenv_project_name_override(self, tmp_path, monkeypatch):
        """A dotenv project name that interpolates the image digest is unproven."""
        monkeypatch.setattr(os, "environ", _clean_compose_environment())
        (tmp_path / "docker-compose.yml").write_text("name: app\nservices: {}\n")
        (tmp_path / ".env").write_text(
            "COMPOSE_PROJECT_NAME=${QS_BACKEND_IMAGE_DIGEST:-app}\n"
        )
        monkeypatch.chdir(tmp_path)
        real_run = subprocess.run
        calls: list[list[str]] = []

        def _run(cmd, *args, **kwargs):
            calls.append(cmd)
            if "down" in cmd:
                raise AssertionError("down must not run for an unproven namespace")
            return real_run(cmd, *args, **kwargs)

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.subprocess.run",
                side_effect=_run,
            ),
        ):
            result = CliRunner().invoke(down)

        assert result.exit_code == 1
        assert "Could not prove this project's Compose namespace" in result.output
        assert not any("down" in cmd for cmd in calls)

    @pytest.mark.skipif(
        not _docker_compose_available(),
        reason="docker compose is unavailable",
    )
    def test_down_accepts_a_literal_dotenv_project_name(self, tmp_path, monkeypatch):
        """A literal dotenv name is independent of the unreadable image inputs."""
        monkeypatch.setattr(os, "environ", _clean_compose_environment())
        (tmp_path / "docker-compose.yml").write_text("name: app\nservices: {}\n")
        (tmp_path / ".env").write_text("COMPOSE_PROJECT_NAME=app\n")
        monkeypatch.chdir(tmp_path)
        real_run = subprocess.run
        down_commands: list[list[str]] = []

        def _run(cmd, *args, **kwargs):
            if "down" in cmd:
                down_commands.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return real_run(cmd, *args, **kwargs)

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.subprocess.run",
                side_effect=_run,
            ),
        ):
            result = CliRunner().invoke(down)

        assert result.exit_code == 0, result.output
        assert down_commands
        assert "down" in down_commands[0]

    def test_down_volumes_refuses_an_unproven_volume_model(self, tmp_path, monkeypatch):
        """A digest-derived physical volume name is not safe to remove."""
        (tmp_path / "docker-compose.yml").write_text(
            "name: app\n"
            "services: {}\n"
            "volumes:\n"
            "  db:\n"
            '    name: "${QS_BACKEND_IMAGE_DIGEST:-old}_db"\n'
        )
        monkeypatch.chdir(tmp_path)
        self._unreadable_image_inputs(monkeypatch)
        identity = ComposeIdentity(
            "app",
            tmp_path,
            {},
            {"db": ComposeVolumeIdentity("old_db")},
        )

        def _resolve(project, *, environment=None):
            env = environment or {}
            digest = env.get("QS_BACKEND_IMAGE_DIGEST")
            if digest:
                return ComposeIdentity(
                    "app",
                    tmp_path,
                    {},
                    {"db": ComposeVolumeIdentity(f"{digest[0]}_db")},
                )
            return identity

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                side_effect=_resolve,
            ),
            patch(
                "quickscale_cli.commands.development_commands.find_stale_project_volumes"
            ) as census,
            patch(
                "quickscale_cli.commands.development_commands.remove_volumes"
            ) as removal,
            patch("subprocess.run") as mock_run,
        ):
            result = CliRunner().invoke(down, ["--volumes"])

        assert result.exit_code == 1
        assert "volume model" in result.output
        census.assert_not_called()
        removal.assert_not_called()
        mock_run.assert_not_called()

    def test_down_proves_a_directory_derived_namespace_without_image_inputs(
        self, tmp_path, monkeypatch
    ):
        """The generated-project shape keeps its directory-derived namespace."""
        (tmp_path / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(tmp_path)
        self._unreadable_image_inputs(monkeypatch)
        identity = ComposeIdentity(
            tmp_path.name,
            tmp_path,
            {},
            {},
            "",
            f'{{"name": "{tmp_path.name}", "services": {{}}}}',
        )

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = CliRunner().invoke(down)

        assert result.exit_code == 0, result.output
        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            tmp_path.name,
            "-f",
            "-",
            "down",
        ]
        assert mock_run.call_args.kwargs["input"] == identity.config_json

    def test_up_still_requires_readable_image_inputs(self, tmp_path, monkeypatch):
        """Starting or rebuilding a stack still needs its image inputs."""
        (tmp_path / "docker-compose.yml").write_text("services: {}\n")
        monkeypatch.chdir(tmp_path)
        self._unreadable_image_inputs(monkeypatch)

        with (
            patch(
                "quickscale_cli.commands.development_commands._validate_theme_preflight_for_up"
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.get_project_config",
                return_value=None,
            ),
            patch("subprocess.run") as mock_run,
        ):
            result = CliRunner().invoke(up)

        assert result.exit_code == 1
        assert "Backend image identity is invalid" in result.output
        mock_run.assert_not_called()


class TestManageOwnershipRefusal:
    """Manage refuses to execute in an unowned container."""

    def test_manage_refuses_an_unowned_container(self):
        runner = CliRunner()

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.get_backend_container_name",
                side_effect=ProjectContainerNotFoundError("foreign container"),
            ),
            patch(
                "quickscale_cli.commands.development_commands._run_docker_exec_command"
            ) as mock_exec,
        ):
            result = runner.invoke(manage, ["migrate"])

        assert result.exit_code == 1
        assert "foreign container" in result.output
        mock_exec.assert_not_called()

    def test_manage_refuses_a_different_apply_compose_digest(self, monkeypatch):
        """A migration child keeps the model the volume census inspected."""
        runner = CliRunner()
        identity = ComposeIdentity("resolved", Path("."), {}, {}, "current-digest")
        monkeypatch.setenv("_QS_COMPOSE_CONFIG_DIGEST", "census-digest")

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch(
                "quickscale_cli.commands.development_commands.get_backend_container_name"
            ) as lookup,
            patch(
                "quickscale_cli.commands.development_commands._run_docker_exec_command"
            ) as mock_exec,
        ):
            result = runner.invoke(manage, ["migrate"])

        assert result.exit_code == 1
        assert "Compose inputs changed after the volume check" in result.output
        lookup.assert_not_called()
        mock_exec.assert_not_called()

    def test_manage_refuses_an_undeclared_checked_backend(self, monkeypatch):
        """A matching census does not authorize a backend outside its model."""
        runner = CliRunner()
        identity = ComposeIdentity(
            "resolved",
            Path("."),
            {"db": ComposeServiceIdentity("db", "resolved_db")},
            {},
            "same-digest",
            '{"name": "resolved", "services": {"db": {}}}',
        )
        monkeypatch.setenv("_QS_COMPOSE_CONFIG_DIGEST", "same-digest")

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch(
                "quickscale_cli.utils.project_manager.get_resource_prefix",
                return_value="resolved",
            ),
            patch(
                "quickscale_cli.utils.project_manager.get_running_containers",
                return_value={"resolved_backend": {}},
            ),
            patch(
                "quickscale_cli.commands.development_commands._run_docker_exec_command"
            ) as mock_exec,
        ):
            result = runner.invoke(manage, ["migrate"])

        assert result.exit_code == 1
        assert "does not declare" in result.output
        mock_exec.assert_not_called()

    def test_manage_accepts_the_matching_apply_compose_digest(self, monkeypatch):
        runner = CliRunner()
        identity = ComposeIdentity("resolved", Path("."), {}, {}, "same-digest")
        monkeypatch.setenv("_QS_COMPOSE_CONFIG_DIGEST", "same-digest")

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch(
                "quickscale_cli.commands.development_commands.get_backend_container_name",
                return_value="resolved_backend",
            ) as lookup,
            patch(
                "quickscale_cli.commands.development_commands._run_docker_exec_command"
            ) as mock_exec,
        ):
            result = runner.invoke(manage, ["migrate"])

        assert result.exit_code == 0, result.output
        lookup.assert_called_once_with(identity=identity)
        mock_exec.assert_called_once()


class TestDownCommandExtended:
    """Extended tests for down command"""

    def test_down_port_not_released(self):
        """Test down when port doesn't release in time"""
        runner = CliRunner()
        identity = ComposeIdentity(
            "resolved-project",
            Path("."),
            {"backend": ComposeServiceIdentity("backend", "resolved_backend", (8123,))},
            {},
            "",
            '{"name": "resolved-project", "services": {"backend": {}}}',
        )

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)),
            patch(
                "quickscale_cli.commands.development_commands.wait_for_port_release",
                return_value=False,
            ),
        ):
            result = runner.invoke(down)

        assert result.exit_code == 0
        assert "still in use" in result.output

    def test_down_volumes_refuses_an_unresolved_project(self):
        """Destructive teardown requires a resolved Compose target."""
        runner = CliRunner()

        with runner.isolated_filesystem():
            Path("docker-compose.yml").write_text("services: {}\n")
            with (
                patch(
                    "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.commands.development_commands.is_docker_running",
                    return_value=True,
                ),
                patch(
                    "quickscale_cli.commands._development_identity.get_docker_compose_command",
                    return_value=["docker", "compose"],
                ),
                patch(
                    "quickscale_cli.commands.development_commands._backend_compose_environment",
                    return_value={},
                ),
                patch(
                    "quickscale_cli.commands.development_commands.resolve_compose_identity",
                    return_value=None,
                ),
                patch("subprocess.run") as mock_run,
            ):
                result = runner.invoke(down, ["--volumes"])

        assert result.exit_code == 1
        assert "refusing to remove volumes" in result.output
        mock_run.assert_not_called()

    def test_down_volumes_refuses_a_failed_census(self):
        """A failed volume query stops before the stack is touched."""
        runner = CliRunner()
        identity = ComposeIdentity("resolved-project", Path("."), {})

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch(
                "quickscale_cli.commands.development_commands.find_stale_project_volumes",
                return_value=None,
            ),
            patch("subprocess.run") as mock_run,
        ):
            result = runner.invoke(down, ["--volumes"])

        assert result.exit_code == 1
        assert "Could not inspect" in result.output
        mock_run.assert_not_called()

    def test_down_volumes_reports_a_failed_removal(self):
        """A volume that fails its final ownership proof keeps the failure visible."""
        runner = CliRunner()
        identity = ComposeIdentity(
            "resolved-project",
            Path("."),
            {},
            {},
            "",
            '{"name": "resolved-project", "services": {}}',
        )
        pairs = [("postgres_data", "resolved-project_postgres_data")]

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch(
                "quickscale_cli.commands.development_commands.find_stale_project_volumes",
                return_value=pairs,
            ),
            patch(
                "quickscale_cli.commands.development_commands.remove_volumes",
                return_value=([], ["resolved-project_postgres_data"]),
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)),
        ):
            result = runner.invoke(down, ["--volumes"])

        assert result.exit_code == 1
        assert "Could not remove" in result.output
        assert "resolved-project_postgres_data" in result.output

    def test_down_volumes_uses_the_real_ownership_boundary(self, monkeypatch):
        """The guarded teardown reaches only the proven physical volume."""
        identity = ComposeIdentity(
            "resolved-project",
            Path("."),
            {},
            {"postgres_data": ComposeVolumeIdentity("resolved-project_postgres_data")},
            "",
            '{"name": "resolved-project", "services": {}, "networks": '
            '{"default": {"name": "resolved-project_default"}}}',
        )
        calls: list[list[str]] = []

        def _pairs(project_name):
            return [
                ("postgres_data", "resolved-project_postgres_data"),
                ("foreign", "foreign_volume"),
            ]

        def _run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[:3] == ["docker", "volume", "inspect"]:
                name = cmd[-1]
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    stdout=json.dumps(
                        {
                            "Name": name,
                            "Labels": {
                                "com.docker.compose.project": "resolved-project",
                                "com.docker.compose.volume": "postgres_data",
                            },
                        }
                    ),
                    stderr="",
                )
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr(
            "quickscale_cli.utils._compose_volumes._project_volume_pairs", _pairs
        )
        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch(
                "quickscale_cli.commands.development_commands.wait_for_port_release",
                return_value=True,
            ),
            patch("subprocess.run", side_effect=_run),
        ):
            result = CliRunner().invoke(down, ["--volumes"])

        assert result.exit_code == 0, result.output
        assert [
            "docker",
            "compose",
            "--project-name",
            "resolved-project",
            "-f",
            "-",
            "down",
        ] in calls
        assert [
            "docker",
            "volume",
            "rm",
            "resolved-project_postgres_data",
        ] in calls
        assert not any("foreign_volume" in call for call in calls)

    def test_down_refuses_name_only_teardown_for_the_verifier_project(
        self, monkeypatch
    ):
        """A model-load failure never falls back to a name-only teardown."""
        marker = "qs-sa117b-" + "e" * 32
        monkeypatch.setenv("QS_VERIFY_COMPOSE_PROJECT", marker)
        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands.development_commands.wait_for_port_release",
                return_value=True,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = CliRunner().invoke(down)

        assert result.exit_code == 1
        assert (
            "Could not resolve this project's effective Compose model" in result.output
        )
        mock_run.assert_not_called()

    def test_logs_uses_the_verifier_project_without_an_identity(self, monkeypatch):
        marker = "qs-sa117b-" + "f" * 32
        monkeypatch.setenv("QS_VERIFY_COMPOSE_PROJECT", marker)
        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=None,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = CliRunner().invoke(logs)

        assert result.exit_code == 0, result.output
        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            marker,
            "logs",
        ]

    def test_ps_uses_the_verifier_project_without_an_identity(self, monkeypatch):
        marker = "qs-sa117b-" + "a" * 31 + "b"
        monkeypatch.setenv("QS_VERIFY_COMPOSE_PROJECT", marker)
        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=None,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = CliRunner().invoke(ps)

        assert result.exit_code == 0, result.output
        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            marker,
            "ps",
        ]

    def test_down_pins_the_resolved_compose_project(self):
        """Teardown addresses the same project startup resolves."""
        runner = CliRunner()
        identity = ComposeIdentity(
            "renamed-checkout",
            Path("."),
            {
                "backend": ComposeServiceIdentity(
                    "backend", "renamed-checkout_backend", (8123,)
                )
            },
            {},
            "",
            '{"name": "renamed-checkout", "services": {"backend": {}}, '
            '"networks": {"default": {"name": "renamed-checkout_default"}}}',
        )

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ) as resolve,
            patch(
                "quickscale_cli.commands.development_commands.wait_for_port_release",
                return_value=True,
            ) as wait,
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = runner.invoke(down)

        assert result.exit_code == 0, result.output
        resolve.assert_called_once_with(Path.cwd(), environment={})
        mock_run.assert_called_once()
        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            "renamed-checkout",
            "-f",
            "-",
            "down",
        ]
        assert mock_run.call_args.kwargs["input"] == identity.config_json
        wait.assert_called_once_with(8123, timeout=5.0)

    def test_down_skips_the_wait_without_a_fixed_backend_publication(self):
        """A stack that publishes no fixed port has nothing to wait for."""
        runner = CliRunner()
        identity = ComposeIdentity(
            "renamed-checkout",
            Path("."),
            {},
            {},
            "",
            '{"name": "renamed-checkout", "services": {}}',
        )

        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch(
                "quickscale_cli.commands.development_commands.wait_for_port_release",
            ) as wait,
            patch(
                "quickscale_cli.commands.development_commands.effective_backend_port",
            ) as fallback,
            patch("subprocess.run", return_value=Mock(returncode=0)),
        ):
            result = runner.invoke(down)

        assert result.exit_code == 0, result.output
        wait.assert_not_called()
        fallback.assert_not_called()
        assert "No fixed backend host port is published" in result.output


class TestDownTeardownModel:
    """Teardown consumes the inspected model and never invents one."""

    @staticmethod
    def _invoke_down(identity: ComposeIdentity | None, *args, environment=None):
        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value=environment if environment is not None else {},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch("subprocess.run", return_value=Mock(returncode=0)) as mock_run,
        ):
            result = CliRunner().invoke(down, list(args))
        return result, mock_run

    def test_declared_model_reaches_down_without_orphan_removal(self):
        """The model's declared services are the only stop target."""
        model = (
            '{"name": "app", "services": {"backend": {}}, '
            '"networks": {"default": {"name": "app_default"}}}'
        )
        identity = ComposeIdentity("app", Path("."), {}, {}, "", model)

        result, mock_run = self._invoke_down(identity)

        assert result.exit_code == 0, result.output
        assert mock_run.call_args.args[0] == [
            "docker",
            "compose",
            "--project-name",
            "app",
            "-f",
            "-",
            "down",
        ]
        assert mock_run.call_args.kwargs["input"] == model
        assert json.loads(mock_run.call_args.kwargs["input"])["networks"] == {
            "default": {"name": "app_default"}
        }
        assert "--remove-orphans" not in mock_run.call_args.args[0]
        environment = mock_run.call_args.kwargs["env"]
        assert environment["COMPOSE_DISABLE_ENV_FILE"] == "1"

    def test_empty_model_stops_nothing(self):
        """An empty model cannot fall back to the ambient service files."""
        model = '{"name": "app", "services": {}}'
        identity = ComposeIdentity("app", Path("."), {}, {}, "", model)

        result, mock_run = self._invoke_down(identity)

        assert result.exit_code == 0, result.output
        assert mock_run.call_args.kwargs["input"] == model
        assert json.loads(model)["services"] == {}
        assert "--remove-orphans" not in mock_run.call_args.args[0]

    def test_model_load_failure_refuses_before_compose(self):
        """A missing model fails closed instead of a name-only teardown."""
        result, mock_run = self._invoke_down(None)

        assert result.exit_code == 1
        assert (
            "Could not resolve this project's effective Compose model" in result.output
        )
        mock_run.assert_not_called()

    def test_model_less_identity_refuses_before_compose(self):
        """A resolved name without a model is still not a teardown target."""
        identity = ComposeIdentity("app", Path("."), {})

        result, mock_run = self._invoke_down(identity)

        assert result.exit_code == 1
        assert (
            "Could not resolve this project's effective Compose model" in result.output
        )
        mock_run.assert_not_called()

    def test_teardown_strips_ambient_compose_selectors(self):
        """A failed replay cannot fall back to an inherited project name."""
        model = '{"name": "app", "services": {}}'
        identity = ComposeIdentity("app", Path("."), {}, {}, "", model)
        environment = {
            "COMPOSE_PROJECT_NAME": "other",
            "COMPOSE_FILE": "other.yml",
            "COMPOSE_PROFILES": "debug",
            "COMPOSE_REMOVE_ORPHANS": "1",
            "COMPOSE_ENV_FILES": ".env",
        }

        result, mock_run = self._invoke_down(identity, environment=environment)

        assert result.exit_code == 0, result.output
        child = mock_run.call_args.kwargs["env"]
        for name in (
            "COMPOSE_PROJECT_NAME",
            "COMPOSE_FILE",
            "COMPOSE_PROFILES",
            "COMPOSE_REMOVE_ORPHANS",
            "COMPOSE_ENV_FILES",
        ):
            assert name not in child
        assert child["COMPOSE_DISABLE_ENV_FILE"] == "1"

    @pytest.mark.skipif(
        not _docker_daemon_available(),
        reason="docker daemon or compose is unavailable",
    )
    def test_readable_teardown_removes_the_model_network(self, tmp_path):
        """A resolved model keeps Compose's network cleanup."""
        project = f"qs-down-probe-{uuid.uuid4().hex[:12]}"
        network = f"{project}_default"
        (tmp_path / "docker-compose.yml").write_text(
            f"name: {project}\n"
            "services:\n"
            "  backend:\n"
            "    image: alpine:3.20\n"
            "    networks:\n"
            "      - default\n"
            "networks:\n"
            "  default:\n"
            f"    name: {network}\n"
        )
        environment = _clean_compose_environment()
        identity = resolve_compose_identity(tmp_path, environment=environment)
        assert identity is not None
        subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [
                "docker",
                "network",
                "create",
                "--label",
                f"com.docker.compose.project={project}",
                "--label",
                "com.docker.compose.network=default",
                network,
            ],
            check=True,
            capture_output=True,
            text=True,
            env=environment,
        )
        try:
            assert (
                compose_down(
                    tmp_path,
                    identity=identity,
                    environment=environment,
                )
                is True
            )
            inspect = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                ["docker", "network", "inspect", network],
                capture_output=True,
                text=True,
                env=environment,
                check=False,
            )
            assert inspect.returncode != 0, inspect.stdout
        finally:
            subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                ["docker", "network", "rm", network],
                capture_output=True,
                text=True,
                env=environment,
                check=False,
            )

    @pytest.mark.skipif(
        not _docker_daemon_available(),
        reason="docker daemon or compose is unavailable",
    )
    def test_failed_replay_never_uses_the_inherited_project_name(self, tmp_path):
        """The inherited selectors cannot turn a load failure into a fallback."""
        fallback_file = tmp_path / "fallback-compose.yml"
        fallback_file.write_text(
            "name: fallback\nservices:\n  backend:\n    image: alpine:3.20\n"
        )
        environment = teardown_compose_environment(
            {
                **_clean_compose_environment(),
                "COMPOSE_PROJECT_NAME": "fallback",
                "COMPOSE_FILE": str(fallback_file),
                "COMPOSE_PROFILES": "debug",
            }
        )
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [
                "docker",
                "compose",
                "--project-name",
                "checked",
                "--dry-run",
                "-f",
                "-",
                "down",
            ],
            input="not a compose model",
            capture_output=True,
            text=True,
            env=environment,
            check=False,
            cwd=tmp_path,
        )
        assert result.returncode != 0, result.stderr
        assert "No resource found" not in result.stderr

    def test_failed_replay_never_retries_without_the_model(self):
        """A failed model replay does not fall back to the ambient files."""
        identity = ComposeIdentity(
            "app",
            Path("."),
            {},
            {},
            "",
            '{"name": "app", "services": {}}',
        )
        with (
            patch(
                "quickscale_cli.commands.development_commands.is_in_quickscale_project",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._development_identity.get_docker_compose_command",
                return_value=["docker", "compose"],
            ),
            patch(
                "quickscale_cli.commands.development_commands._backend_compose_environment",
                return_value={},
            ),
            patch(
                "quickscale_cli.commands.development_commands.resolve_compose_identity",
                return_value=identity,
            ),
            patch(
                "subprocess.run",
                side_effect=subprocess.CalledProcessError(1, ["docker", "compose"]),
            ) as mock_run,
        ):
            result = CliRunner().invoke(down)

        assert result.exit_code == 1
        assert mock_run.call_count == 1
        assert mock_run.call_args.args[0][-3:] == ["-f", "-", "down"]
        assert mock_run.call_args.kwargs["input"] == identity.config_json


# ============================================================================
# Shell command - non-exit-code-1 error
# ============================================================================


class TestShellCommandExtended:
    """Extended tests for shell command"""

    def test_shell_non_1_error_is_a_command_failure(self):
        """A child that exits 2 is a command failure, not a usage error"""
        runner = CliRunner()

        with patch(
            "quickscale_cli.commands.development_commands.is_in_quickscale_project",
            return_value=True,
        ):
            with patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands.development_commands.get_backend_container_name",
                    return_value="backend",
                ):
                    with patch(
                        "subprocess.run",
                        side_effect=subprocess.CalledProcessError(
                            2, "docker", stderr="child failed"
                        ),
                    ):
                        result = runner.invoke(shell)
                        assert result.exit_code == 1
                        assert "Command failed (exit code: 2)" in result.output
                        assert "child failed" in result.output


# ============================================================================
# Manage command - no args handled already, test other errors
# ============================================================================


class TestManageCommandExtended:
    """Extended tests for manage command"""

    def test_manage_keyboard_interrupt(self):
        """Test manage command interrupted by user"""
        runner = CliRunner()

        with patch(
            "quickscale_cli.commands.development_commands.is_in_quickscale_project",
            return_value=True,
        ):
            with patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands.development_commands.get_backend_container_name",
                    return_value="backend",
                ):
                    with patch(
                        "quickscale_cli.commands.development_commands._run_docker_exec_command",
                        side_effect=KeyboardInterrupt,
                    ):
                        result = runner.invoke(manage, ["migrate"])
                        assert result.exit_code == 130


# ============================================================================
# Logs/Ps commands - keyboard interrupt
# ============================================================================


class TestLogsAndPsExtended:
    """Extended tests for logs and ps commands"""

    def test_logs_keyboard_interrupt(self):
        """Test logs command interrupted"""
        runner = CliRunner()

        with patch(
            "quickscale_cli.commands.development_commands.is_in_quickscale_project",
            return_value=True,
        ):
            with patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands._development_identity.get_docker_compose_command",
                    return_value=["docker", "compose"],
                ):
                    with patch("subprocess.run", side_effect=KeyboardInterrupt):
                        result = runner.invoke(logs)
                        assert result.exit_code == 0

    def test_ps_failure(self):
        """Test ps command failure"""
        from quickscale_cli.commands.development_commands import ps as ps_cmd

        runner = CliRunner()

        with patch(
            "quickscale_cli.commands.development_commands.is_in_quickscale_project",
            return_value=True,
        ):
            with patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands._development_identity.get_docker_compose_command",
                    return_value=["docker", "compose"],
                ):
                    with patch(
                        "subprocess.run",
                        side_effect=subprocess.CalledProcessError(1, "cmd"),
                    ):
                        result = runner.invoke(ps_cmd)
                        assert result.exit_code == 1


# ============================================================================
# Development child-failure contract
# ============================================================================


class TestDevelopmentChildFailureContract:
    """The shell/manage exit contract for child failures and usage errors."""

    @patch(
        "quickscale_cli.commands.development_commands.get_backend_container_name",
        return_value="backend",
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_docker_running",
        return_value=True,
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_in_quickscale_project",
        return_value=True,
    )
    def test_shell_usage_error_exits_two(
        self, mock_in_project, mock_docker, mock_container
    ):
        """A QuickScale usage error keeps the reserved usage status."""
        result = CliRunner().invoke(shell, ["--no-such-option"])

        assert result.exit_code == 2
        assert "No such option" in result.output

    @patch(
        "quickscale_cli.commands.development_commands.get_backend_container_name",
        return_value="backend",
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_docker_running",
        return_value=True,
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_in_quickscale_project",
        return_value=True,
    )
    @patch("subprocess.run")
    def test_shell_captured_failure_is_redacted_and_shown_once(
        self, mock_run, mock_in_project, mock_docker, mock_container
    ):
        """Captured child output is shown once with the shared redaction."""
        mock_run.side_effect = subprocess.CalledProcessError(
            1,
            ["docker", "exec"],
            output="child-out\n",
            stderr=(
                "failed for alice@example.com at "
                "https://example.com/reset/abc123def456ghi789jkl"
            ),
        )

        result = CliRunner().invoke(shell, ["-c", "false"])

        assert result.exit_code == 1
        assert result.output.count("child-out") == 1
        assert "alice@example.com" not in result.output
        assert "<email>" in result.output
        assert "/reset/<redacted>" in result.output

    @patch(
        "quickscale_cli.commands.development_commands.get_backend_container_name",
        return_value="backend",
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_docker_running",
        return_value=True,
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_in_quickscale_project",
        return_value=True,
    )
    @patch("subprocess.run")
    def test_shell_streamed_failure_prints_no_captured_output(
        self, mock_run, mock_in_project, mock_docker, mock_container
    ):
        """A streamed child leaves nothing for the wrapper to repeat."""
        mock_run.side_effect = subprocess.CalledProcessError(1, ["docker", "exec"])

        result = CliRunner().invoke(shell)

        assert result.exit_code == 1
        assert "Command failed (exit code: 1)" in result.output
        assert result.stdout == ""

    @patch(
        "quickscale_cli.commands.development_commands.get_backend_container_name",
        return_value="backend",
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_docker_running",
        return_value=True,
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_in_quickscale_project",
        return_value=True,
    )
    @patch(
        "quickscale_cli.commands.development_commands._run_docker_exec_command",
        side_effect=KeyboardInterrupt,
    )
    def test_shell_interactive_interrupt_keeps_the_existing_status(
        self, mock_exec, mock_in_project, mock_docker, mock_container
    ):
        """Leaving an interactive shell is its existing normal exit."""
        result = CliRunner().invoke(shell)

        assert result.exit_code == 0
        assert "Exited shell" in result.output

    @patch(
        "quickscale_cli.commands.development_commands.get_backend_container_name",
        return_value="backend",
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_docker_running",
        return_value=True,
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_in_quickscale_project",
        return_value=True,
    )
    @patch("quickscale_cli.commands.development_commands._run_docker_exec_command")
    def test_manage_child_exit_two_is_a_command_failure(
        self, mock_exec, mock_in_project, mock_docker, mock_container
    ):
        """A failed Django command reports its status and exits one."""
        mock_exec.side_effect = subprocess.CalledProcessError(
            2, ["docker", "exec"], stderr="django command failed"
        )

        result = CliRunner().invoke(manage, ["migrate"])

        assert result.exit_code == 1
        assert "Command failed (exit code: 2)" in result.output
        assert "django command failed" in result.output

    @patch(
        "quickscale_cli.commands.development_commands.get_backend_container_name",
        return_value="backend",
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_docker_running",
        return_value=True,
    )
    @patch(
        "quickscale_cli.commands.development_commands.is_in_quickscale_project",
        return_value=True,
    )
    @patch("quickscale_cli.commands.development_commands._run_docker_exec_command")
    def test_manage_captured_failure_is_redacted_and_shown_once(
        self, mock_exec, mock_in_project, mock_docker, mock_container
    ):
        """manage shows captured output once with the shared redaction."""
        mock_exec.side_effect = subprocess.CalledProcessError(
            1,
            ["docker", "exec"],
            output="child-out\n",
            stderr="failed for alice@example.com",
        )

        result = CliRunner().invoke(manage, ["migrate"])

        assert result.exit_code == 1
        assert result.output.count("child-out") == 1
        assert "alice@example.com" not in result.output
        assert "<email>" in result.output

    def test_manage_help_interrupt_exits_one_thirty(
        self,
    ):
        """The help listing keeps manage's interruption convention."""
        result = self._invoke_manage_help_with(side_effect=KeyboardInterrupt)

        assert result.exit_code == 130
        assert "Interrupted by user" in result.output

    @staticmethod
    def _invoke_manage_help_with(*, side_effect):
        from quickscale_cli.commands.development_commands import manage as manage_cmd

        with patch(
            "quickscale_cli.commands.development_commands.is_in_quickscale_project",
            return_value=True,
        ):
            with patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands.development_commands.get_backend_container_name",
                    return_value="backend",
                ):
                    with patch(
                        "quickscale_cli.commands.development_commands._run_docker_exec_command",
                        side_effect=side_effect,
                    ):
                        return CliRunner().invoke(manage_cmd, ["--help"])

    def test_shell_keeps_the_child_status_when_output_is_not_utf8(self):
        """Undecodable child output must not hide the child's status."""
        real_run = subprocess.run
        child = "import sys; sys.stderr.buffer.write(b'failure: \\xff'); sys.exit(2)"

        def fake_run(command, **kwargs):
            return real_run([sys.executable, "-c", child], **kwargs)

        with patch(
            "quickscale_cli.commands.development_commands.is_in_quickscale_project",
            return_value=True,
        ):
            with patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands.development_commands.get_backend_container_name",
                    return_value="backend",
                ):
                    with patch("subprocess.run", side_effect=fake_run):
                        result = CliRunner().invoke(shell, ["-c", "false"])

        assert result.exit_code == 1
        assert "Command failed (exit code: 2)" in result.output
        assert "\ufffd" in result.output

    def test_manage_keeps_the_child_status_when_output_is_not_utf8(self):
        """The shared child runner decodes invalid bytes without losing status."""
        real_run = subprocess.run
        child = "import sys; sys.stderr.buffer.write(b'failure: \\xff'); sys.exit(2)"

        def fake_run(command, **kwargs):
            return real_run([sys.executable, "-c", child], **kwargs)

        with patch(
            "quickscale_cli.commands.development_commands.is_in_quickscale_project",
            return_value=True,
        ):
            with patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands.development_commands.get_backend_container_name",
                    return_value="backend",
                ):
                    with patch(
                        "quickscale_cli.commands._development_up.is_interactive",
                        return_value=False,
                    ):
                        with patch("subprocess.run", side_effect=fake_run):
                            result = CliRunner().invoke(manage, ["check"])

        assert result.exit_code == 1
        assert "Command failed (exit code: 2)" in result.output
        assert "\ufffd" in result.output

    def test_cli_commands_work_without_django(self, tmp_path):
        """The CLI toolchain must run with no Django import available."""
        probe = r"""
import sys

class NoDjango:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "django" or fullname.startswith("django."):
            raise ModuleNotFoundError(fullname)
        return None

sys.meta_path.insert(0, NoDjango())

import subprocess
from unittest.mock import patch

from click.testing import CliRunner

from quickscale_cli.commands import development_commands as dc

runner = CliRunner()

usage = runner.invoke(dc.shell, ["--no-such-option"])
assert usage.exit_code == 2, usage.output

help_result = runner.invoke(dc.manage, ["--help"])
assert help_result.exit_code == 0, help_result.output

with patch.object(dc, "_validate_project_and_docker", lambda: True), \
     patch.object(dc, "is_docker_running", lambda: True), \
     patch.object(dc, "is_in_quickscale_project", lambda: True), \
     patch.object(dc, "get_backend_container_name", lambda: "backend"), \
     patch.object(dc, "is_interactive", lambda: False), \
     patch("subprocess.run", side_effect=subprocess.CalledProcessError(
         2, ["docker", "exec"], stderr="child failed")):
    failure = runner.invoke(dc.shell, ["-c", "false"])

assert failure.exit_code == 1, failure.output
assert "Command failed (exit code: 2)" in failure.output, failure.output
print("django-free ok")
"""
        result = subprocess.run(
            [sys.executable, "-c", probe],
            capture_output=True,
            text=True,
            cwd=tmp_path,
        )

        assert result.returncode == 0, result.stderr
        assert "django-free ok" in result.stdout

    def test_shell_long_captured_output_still_reports_the_failure(self):
        """A long single-line child dump must not stall the failure report."""
        long_line = "ab12" * (128 * 1024 // 4)
        with patch(
            "quickscale_cli.commands.development_commands.is_in_quickscale_project",
            return_value=True,
        ):
            with patch(
                "quickscale_cli.commands.development_commands.is_docker_running",
                return_value=True,
            ):
                with patch(
                    "quickscale_cli.commands.development_commands.get_backend_container_name",
                    return_value="backend",
                ):
                    with patch(
                        "subprocess.run",
                        side_effect=subprocess.CalledProcessError(
                            2,
                            "docker",
                            output=long_line,
                            stderr="diagnostic text",
                        ),
                    ):
                        started = time.perf_counter()
                        result = CliRunner().invoke(shell, ["-c", "dump"])
                        elapsed = time.perf_counter() - started

        assert result.exit_code == 1
        assert "diagnostic text" in result.output
        assert elapsed < 5.0

    def test_captured_replay_does_not_crash_on_a_latin1_stream(self):
        """Each route replays its readable output under a non-UTF-8 terminal."""
        probe = r"""
import subprocess
import sys
from unittest.mock import patch

from quickscale_cli.commands import development_commands as dc

child = (
    "import sys; "
    "sys.stdout.buffer.write(b'readable \\xff'); "
    "sys.stderr.write('diagnostic text'); "
    "sys.exit(2)"
)
real_run = subprocess.run

def fake_run(command, **kwargs):
    return real_run([sys.executable, "-c", child], **kwargs)

def code_of(callback):
    try:
        callback()
    except SystemExit as exc:
        return exc.code
    return None

def section(name, callback):
    print("--- begin " + name + " ---", flush=True)
    print("--- begin " + name + " ---", file=sys.stderr, flush=True)
    code = code_of(callback)
    print("--- end " + name + " ---", flush=True)
    print("--- end " + name + " ---", file=sys.stderr, flush=True)
    return code

with (
    patch.object(dc, "_validate_project_and_docker", lambda: True),
    patch.object(dc, "get_backend_container_name", lambda: "backend"),
    patch.object(dc, "is_in_quickscale_project", lambda: True),
    patch.object(dc, "is_interactive", lambda: False),
    patch("quickscale_cli.commands._development_up.is_interactive", lambda: False),
    patch("subprocess.run", side_effect=fake_run),
):
    codes = [
        section("shell-failure", lambda: dc.shell.callback(cmd="false")),
        section("manage-failure", lambda: dc.manage.callback(("check",))),
        section("help-failure", lambda: dc.manage.callback(())),
    ]

with (
    patch.object(dc, "_validate_project_and_docker", lambda: True),
    patch.object(dc, "get_backend_container_name", lambda: "backend"),
    patch.object(dc, "is_in_quickscale_project", lambda: True),
    patch.object(dc, "_run_docker_exec_command", side_effect=KeyboardInterrupt),
):
    codes.append(section("shell-interrupt", lambda: dc.shell.callback(cmd=None)))
    codes.append(section("help-interrupt", lambda: dc.manage.callback(("--help",))))

assert codes == [1, 1, 1, 0, 130], codes
print("encoding routes ok")
"""
        result = subprocess.run(
            [sys.executable, "-c", probe],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONIOENCODING": "latin-1"},
        )

        assert result.returncode == 0, result.stderr
        assert "encoding routes ok" in result.stdout

        def sections(text):
            found = {}
            name = None
            for line in text.splitlines():
                if line.startswith("--- begin ") and line.endswith(" ---"):
                    name = line[len("--- begin ") : -4]
                    found[name] = []
                elif line.startswith("--- end ") and name is not None:
                    name = None
                elif name is not None:
                    found[name].append(line)
            return {key: "\n".join(value) for key, value in found.items()}

        stdout = sections(result.stdout)
        stderr = sections(result.stderr)
        for name in ("shell-failure", "manage-failure", "help-failure"):
            assert "readable" not in stdout[name], (name, stdout[name])
            assert stderr[name].count("readable") == 1, (name, stderr[name])
            assert stderr[name].count("diagnostic text") == 1, (name, stderr[name])
            assert stderr[name].count("exit code: 2") == 1, (name, stderr[name])
        assert "Exited shell" in stdout["shell-interrupt"]
        assert "Interrupted by user" in stdout["help-interrupt"]
        assert "readable ?" in result.stderr
        assert "Traceback" not in result.stderr
