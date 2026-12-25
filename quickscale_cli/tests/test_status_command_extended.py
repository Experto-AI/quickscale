"""Extended tests for status_command.py - covering helper functions and edge cases."""

import json
import quickscale_cli.commands._status_context as _status_context
import quickscale_core.schema.delta as _delta
import quickscale_cli.commands._status_display as _status_display
import os
from unittest.mock import Mock, patch

import yaml
from click.testing import CliRunner

import pytest

from quickscale_core.contracts.module_discovery import ModulePresenceState
from quickscale_core.schema.config_schema import ConfigValidationError
from quickscale_cli.commands._status_display import (
    _build_json_output,
    _display_docker_status,
    _display_drift_diagnostics,
    _display_drift_warnings,
    _display_modules,
    _display_pending_changes,
    _display_project_info,
    _display_text_status,
)
from quickscale_cli.commands.contract_vintage import (
    check_contract_vintage as _check_contract_vintage,
)
from quickscale_cli.commands._status_diagnostics import (
    _compute_drift_diagnostics,
    _state_file_has_consolidated_sections,
)
from quickscale_cli.commands._status_context import (
    _detect_project_context,
    _format_datetime,
    _get_docker_status,
    _load_config,
)
from quickscale_cli.commands.status_command import (
    status,
)
from quickscale_core.project_state import ProjectStateManager


# ============================================================================
# _get_docker_status
# ============================================================================


class TestGetDockerStatus:
    """Tests for _get_docker_status"""

    @patch("subprocess.run")
    def test_docker_running(self, mock_run):
        """Test Docker status when containers are running"""
        mock_run.return_value = Mock(
            returncode=0,
            stdout="myapp-backend-1: Up 5 minutes\nmyapp-db-1: Up 5 minutes",
        )
        result = _get_docker_status()
        assert result is not None
        assert "myapp-backend-1" in result
        assert "Up 5 minutes" in result["myapp-backend-1"]

    @patch("subprocess.run")
    def test_docker_no_containers(self, mock_run):
        """Test Docker status with no running containers"""
        mock_run.return_value = Mock(returncode=0, stdout="")
        result = _get_docker_status()
        assert result is None

    @patch("subprocess.run")
    def test_docker_not_available(self, mock_run):
        """Test when Docker is not available"""
        mock_run.side_effect = FileNotFoundError()
        result = _get_docker_status()
        assert result is None

    @patch("subprocess.run")
    def test_docker_command_fails(self, mock_run):
        """Test when docker compose fails"""
        mock_run.return_value = Mock(returncode=1, stdout="")
        result = _get_docker_status()
        assert result is None

    @patch("subprocess.run")
    def test_docker_lines_without_separator(self, mock_run):
        """Test docker output without proper separator"""
        mock_run.return_value = Mock(returncode=0, stdout="no separator here")
        result = _get_docker_status()
        assert result is None


# ============================================================================
# _format_datetime
# ============================================================================


class TestFormatDatetime:
    """Tests for _format_datetime"""

    def test_valid_iso_datetime(self):
        """Format valid ISO datetime"""
        result = _format_datetime("2025-12-01T10:30:00")
        assert "2025-12-01" in result
        assert "10:30" in result

    def test_with_timezone(self):
        """Format datetime with timezone"""
        result = _format_datetime("2025-12-01T10:30:00Z")
        assert "2025-12-01" in result

    def test_invalid_datetime(self):
        """Return raw string for invalid datetime"""
        result = _format_datetime("not-a-date")
        assert result == "not-a-date"

    def test_none_value(self):
        """AttributeError raised for None since only ValueError/TypeError caught"""
        with pytest.raises(AttributeError):
            _format_datetime(None)


# ============================================================================
# _detect_project_context
# ============================================================================


class TestDetectProjectContext:
    """Tests for _detect_project_context"""

    def test_config_and_state_present(self, tmp_path, monkeypatch):
        """Detect project with both config and state"""
        monkeypatch.chdir(tmp_path)
        (tmp_path / "quickscale.yml").touch()
        (tmp_path / ".quickscale").mkdir()
        (tmp_path / ".quickscale" / "state.yml").touch()

        project_path, config_path, state_path = _detect_project_context()
        assert project_path == tmp_path
        assert config_path is not None
        assert state_path is not None

    def test_only_config(self, tmp_path, monkeypatch):
        """Detect project with only config"""
        monkeypatch.chdir(tmp_path)
        (tmp_path / "quickscale.yml").touch()

        project_path, config_path, state_path = _detect_project_context()
        assert project_path == tmp_path
        assert config_path is not None
        assert state_path is None

    def test_only_state(self, tmp_path, monkeypatch):
        """Detect project with only state"""
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".quickscale").mkdir()
        (tmp_path / ".quickscale" / "state.yml").touch()

        project_path, config_path, state_path = _detect_project_context()
        assert project_path == tmp_path
        assert config_path is None
        assert state_path is not None

    def test_not_in_project(self, tmp_path, monkeypatch):
        """Not in a QuickScale project"""
        monkeypatch.chdir(tmp_path)

        project_path, config_path, state_path = _detect_project_context()
        assert project_path is None


# ============================================================================
# _load_config
# ============================================================================


class TestLoadConfig:
    """Tests for _load_config"""

    def test_valid_config(self, tmp_path):
        """Load valid config"""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\nproject:\n  slug: myapp\n  package: myapp\n  theme: showcase_react\n'
            "docker:\n  start: false\n"
        )
        result = _load_config(config)
        assert result is not None
        assert result.project.slug == "myapp"

    def test_invalid_config(self, tmp_path):
        """Invalid configs should surface validation errors."""
        config = tmp_path / "quickscale.yml"
        config.write_text("invalid yaml: [")
        with pytest.raises(ConfigValidationError):
            _load_config(config)


# ============================================================================
# _display_ functions
# ============================================================================


class TestDisplayFunctions:
    """Tests for display helper functions"""

    def test_display_project_info(self):
        """Display project information"""
        state = Mock()
        state.project.slug = "myapp"
        state.project.theme = "showcase_react"
        state.project.created_at = "2025-01-01T00:00:00"
        state.project.last_applied = "2025-01-01T12:00:00"
        _display_project_info(state)

    def test_display_modules_empty(self):
        """Display modules when none installed"""
        state = Mock()
        state.modules = {}
        _display_modules(state)

    def test_display_modules_with_data(self):
        """Display modules with version and date"""
        state = Mock()
        module = Mock()
        module.version = "1.0.0"
        module.embedded_at = "2025-01-01T00:00:00"
        state.modules = {"auth": module}
        _display_modules(state)

    def test_display_modules_no_version(self):
        """Display modules without version"""
        state = Mock()
        module = Mock()
        module.version = None
        module.embedded_at = None
        state.modules = {"auth": module}
        _display_modules(state)

    def test_display_pending_changes_no_config(self):
        """Display pending changes when no config"""
        _display_pending_changes(None, None)

    def test_display_pending_changes_with_changes(self):
        """Display pending changes when changes exist"""
        config = Mock()
        config.version = "1"
        config.project.slug = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"auth": Mock(options={})}
        config.docker.start = False
        config.docker.build = False

        state = Mock()
        state.version = "1"
        state.project.slug = "myapp"
        state.project.theme = "showcase_react"
        state.modules = {}

        with patch("quickscale_core.schema.delta.compute_delta") as mock_delta:
            delta = Mock()
            delta.has_changes = True
            mock_delta.return_value = delta
            with patch(
                "quickscale_core.schema.delta.format_delta",
                return_value="+ auth",
            ):
                _display_pending_changes(config, state)

    def test_display_pending_changes_no_changes(self):
        """Display message when no changes"""
        config = Mock()
        state = Mock()

        with patch("quickscale_core.schema.delta.compute_delta") as mock_delta:
            delta = Mock()
            delta.has_changes = False
            mock_delta.return_value = delta
            _display_pending_changes(config, state)

    @patch("quickscale_cli.commands._status_context._get_docker_status")
    def test_display_docker_status_running(self, mock_status):
        """Display Docker status for running containers"""
        mock_status.return_value = {
            "backend": "Up 5 minutes",
            "db": "Exited (0)",
            "redis": "starting",
        }
        _display_docker_status()

    @patch("quickscale_cli.commands._status_context._get_docker_status")
    def test_display_docker_status_none(self, mock_status):
        """Display Docker status when not available"""
        mock_status.return_value = None
        _display_docker_status()


# ============================================================================
# _display_drift_warnings
# ============================================================================


class TestDisplayDriftWarnings:
    """Tests for _display_drift_warnings"""

    def test_orphaned_modules(self):
        """Show orphaned module warnings"""
        sm = Mock()
        sm.verify_filesystem.return_value = {
            "orphaned_modules": ["stale_module"],
            "missing_modules": [],
        }
        _display_drift_warnings(sm)

    def test_missing_modules(self):
        """Show missing module warnings"""
        sm = Mock()
        sm.verify_filesystem.return_value = {
            "orphaned_modules": [],
            "missing_modules": ["gone_module"],
        }
        _display_drift_warnings(sm)

    def test_no_drift(self):
        """No warnings when no drift"""
        sm = Mock()
        sm.verify_filesystem.return_value = {
            "orphaned_modules": [],
            "missing_modules": [],
        }
        _display_drift_warnings(sm)


# ============================================================================
# _build_json_output
# ============================================================================


class TestBuildJsonOutput:
    """Tests for _build_json_output"""

    def test_with_state_and_config(self, tmp_path):
        """Build JSON with both state and config"""
        state = Mock()
        state.version = "1"
        state.project.slug = "myapp"
        state.project.theme = "showcase_react"
        state.project.created_at = "2025-01-01"
        state.project.last_applied = "2025-01-01"
        module = Mock()
        module.version = "1.0"
        module.commit_sha = "abc"
        module.embedded_at = "2025-01-01"
        state.modules = {"auth": module}

        config = Mock()
        config.version = "1"
        config.project.slug = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"auth": Mock()}
        config.docker.start = False
        config.docker.build = False

        delta = Mock()
        delta.has_changes = False
        delta.modules_to_add = []
        delta.modules_to_remove = []
        delta.modules_unchanged = ["auth"]
        delta.theme_changed = False

        with patch(
            "quickscale_cli.commands._status_context._get_docker_status",
            return_value=None,
        ):
            with patch(
                "quickscale_cli.commands._status_context._load_module_manifests",
                return_value={},
            ):
                with patch(
                    "quickscale_core.schema.delta.compute_delta",
                    return_value=delta,
                ):
                    result = _build_json_output(
                        tmp_path, tmp_path / "quickscale.yml", state, config
                    )

        assert result["has_state"] is True
        assert "state" in result
        assert "config" in result
        assert "pending_changes" in result

    def test_without_state(self, tmp_path):
        """Build JSON without state"""
        with patch(
            "quickscale_cli.commands._status_context._get_docker_status",
            return_value=None,
        ):
            result = _build_json_output(tmp_path, None, None, None)

        assert result["has_state"] is False
        assert result["has_config"] is False

    def test_with_docker_status(self, tmp_path):
        """Build JSON with Docker status"""
        with patch(
            "quickscale_cli.commands._status_context._get_docker_status",
            return_value={"backend": "Up"},
        ):
            result = _build_json_output(tmp_path, None, None, None)
        assert "docker" in result


# ============================================================================
# _display_text_status
# ============================================================================


class TestDisplayTextStatus:
    """Tests for _display_text_status"""

    def test_no_state_no_config(self, tmp_path):
        """Abort when no state or config"""
        import click as click_mod

        sm = Mock()
        psm = Mock(spec=ProjectStateManager)
        with pytest.raises(click_mod.Abort):
            _display_text_status(tmp_path, None, None, None, None, sm, psm)

    def test_with_state_only(self, tmp_path):
        """Display with state but no config"""
        state = Mock()
        state.project.slug = "myapp"
        state.project.theme = "showcase_react"
        state.project.created_at = "2025-01-01"
        state.project.last_applied = "2025-01-01"
        state.modules = {}

        sm = Mock()
        sm.verify_filesystem.return_value = {
            "orphaned_modules": [],
            "missing_modules": [],
        }
        psm = Mock(spec=ProjectStateManager)
        psm.detect_managed_file_drift.return_value = []
        psm.load_state.return_value = None
        psm.load_config.return_value = None

        with patch(
            "quickscale_cli.commands._status_context._get_docker_status",
            return_value=None,
        ):
            _display_text_status(tmp_path, state, None, None, None, sm, psm)

    def test_with_config_no_state(self, tmp_path):
        """Display with config but no state"""
        config = Mock()
        config.version = "1"
        config.project.slug = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {}
        config.docker.start = False
        config.docker.build = False

        sm = Mock()
        psm = Mock(spec=ProjectStateManager)
        with patch(
            "quickscale_cli.commands._status_context._get_docker_status",
            return_value=None,
        ):
            with patch("quickscale_core.schema.delta.compute_delta") as mock_delta:
                delta = Mock()
                delta.has_changes = False
                mock_delta.return_value = delta
                _display_text_status(tmp_path, None, config, None, None, sm, psm)


# ============================================================================
# status command integration
# ============================================================================


class TestStatusCommandExtended:
    """Extended integration tests for status command"""

    def test_status_json_not_in_project(self):
        """Test JSON status outside project"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(status, ["--json"])
            assert result.exit_code != 0

    def test_status_text_with_state_and_config(self):
        """Full text status with state and config"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale")
            with open(".quickscale/state.yml", "w") as f:
                yaml.dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "testapp",
                            "package": "testapp",
                            "theme": "showcase_react",
                            "created_at": "2025-12-01T10:00:00",
                            "last_applied": "2025-12-01T12:00:00",
                        },
                        "modules": {
                            "auth": {
                                "version": "1.0",
                                "commit_sha": None,
                                "embedded_at": "2025-12-01T11:00:00",
                                "options": {},
                            }
                        },
                    },
                    f,
                )
            with open("quickscale.yml", "w") as f:
                f.write(
                    'version: "1"\nproject:\n  slug: testapp\n  package: testapp\n  theme: showcase_react\nmodules:\n  auth:\ndocker:\n  start: false\n'
                )
            os.makedirs("modules/auth", exist_ok=True)
            with open("modules/auth/module.yml", "w") as f:
                f.write('name: auth\nversion: "1.0.0"\n')

            result = runner.invoke(status)
            assert result.exit_code == 0
            assert "testapp" in result.output

    def test_status_json_succeeds_for_billing_ready_config(self):
        """Billing-only configs should pass status now that billing is public-ready."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    'version: "1"\n'
                    "project:\n"
                    "  slug: testapp\n"
                    "  package: testapp\n"
                    "  theme: showcase_react\n"
                    "modules:\n"
                    "  billing:\n"
                    "docker:\n"
                    "  start: false\n"
                )

            result = runner.invoke(status, ["--json"])

            assert result.exit_code == 0
            payload = json.loads(result.output)
            assert payload["config"]["modules"] == ["billing"]
            assert payload["pending_changes"]["has_changes"] is True
            assert "billing" in payload["pending_changes"]["modules_to_add"]

    def test_status_fails_for_placeholder_config(self):
        """Status should still reject placeholder-only modules in quickscale.yml."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("quickscale.yml", "w") as f:
                f.write(
                    'version: "1"\n'
                    "project:\n"
                    "  slug: testapp\n"
                    "  package: testapp\n"
                    "  theme: showcase_react\n"
                    "modules:\n"
                    "  teams:\n"
                )

            result = runner.invoke(status)

            assert result.exit_code != 0
            # teams is caught at schema validation as an unknown module.
            assert "Unknown module" in result.output
            assert "teams" in result.output

    def test_status_fails_for_malformed_installed_manifest(self):
        """Status should fail fast when an installed module manifest is malformed."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale")
            with open(".quickscale/state.yml", "w") as f:
                yaml.dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "testapp",
                            "package": "testapp",
                            "theme": "showcase_react",
                        },
                        "modules": {
                            "auth": {
                                "version": "0.70.0",
                                "embedded_at": "2025-12-01T11:00:00",
                                "options": {},
                            }
                        },
                    },
                    f,
                )
            os.makedirs("modules/auth", exist_ok=True)
            with open("modules/auth/module.yml", "w") as f:
                f.write("- invalid\n- list\n")

            result = runner.invoke(status)

            assert result.exit_code != 0
            assert "manifest" in result.output.lower()
            assert "auth" in result.output

    @pytest.mark.parametrize("json_output", [False, True])
    def test_status_reports_incomplete_installed_manifest(self, json_output):
        """Status reports a manifestless registered module as drift."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale")
            with open(".quickscale/state.yml", "w") as f:
                yaml.dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "testapp",
                            "package": "testapp",
                            "theme": "showcase_react",
                        },
                        "modules": {"auth": {"version": "0.87.0"}},
                    },
                    f,
                )
            os.makedirs("modules/auth")

            args = ["--json"] if json_output else []
            result = runner.invoke(status, args)

            assert result.exit_code == 0
            if json_output:
                payload = json.loads(result.output)
                filesystem_drift = payload["drift"]["filesystem_drift"]
                assert filesystem_drift["missing_modules"] == []
                assert filesystem_drift["incomplete_modules"] == ["auth"]
            else:
                assert "Incomplete Modules" in result.output
                assert "auth" in result.output

    @pytest.mark.parametrize("json_output", [False, True])
    def test_status_reports_absent_installed_module(self, json_output):
        """Status reports a missing registered module as existing drift."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale")
            with open(".quickscale/state.yml", "w") as f:
                yaml.dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "testapp",
                            "package": "testapp",
                            "theme": "showcase_react",
                        },
                        "modules": {"auth": {"version": "0.87.0"}},
                    },
                    f,
                )

            args = ["--json"] if json_output else []
            result = runner.invoke(status, args)

            assert result.exit_code == 0
            if json_output:
                payload = json.loads(result.output)
                filesystem_drift = payload["drift"]["filesystem_drift"]
                assert filesystem_drift["missing_modules"] == ["auth"]
                assert filesystem_drift["incomplete_modules"] == []
            else:
                assert "Missing Modules" in result.output
                assert "auth" in result.output


# ============================================================================
# Phase 4: _state_file_has_consolidated_sections
# ============================================================================


class TestStateFileHasConsolidatedSections:
    """Tests for _state_file_has_consolidated_sections helper."""

    def test_no_state_file(self, tmp_path):
        """Return False when state.yml does not exist."""
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        assert _state_file_has_consolidated_sections(state_dir) is False

    def test_consolidated_via_managed_files(self, tmp_path):
        """Return True when managed_files section is present."""
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n  slug: x\n  package: x\n  theme: showcase_react\n"
            "modules: {}\n"
            "managed_files: []\n"
        )
        assert _state_file_has_consolidated_sections(state_dir) is True

    def test_consolidated_via_module_tracking(self, tmp_path):
        """Return True when a module has prefix/branch/installed_at."""
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n  slug: x\n  package: x\n  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            "    version: '1.0'\n"
            "    prefix: modules/auth\n"
            "    branch: main\n"
            "    installed_at: '2025-01-01'\n"
        )
        assert _state_file_has_consolidated_sections(state_dir) is True

    def test_consolidated_via_empty_modules_marker(self, tmp_path):
        """An explicit empty modules key is authoritative."""
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n  slug: x\n  package: x\n  theme: showcase_react\n"
            "modules: {}\n"
        )
        assert _state_file_has_consolidated_sections(state_dir) is True

    def test_not_consolidated(self, tmp_path):
        """Return False when no consolidated sections present."""
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            "version: '1'\nproject:\n  slug: x\n  package: x\n  theme: showcase_react\n"
        )
        assert _state_file_has_consolidated_sections(state_dir) is False

    def test_malformed_yaml(self, tmp_path):
        """Return False for malformed YAML."""
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text("invalid: [yaml: broken")
        assert _state_file_has_consolidated_sections(state_dir) is False


# ============================================================================
# Phase 4: _compute_drift_diagnostics
# ============================================================================


class TestComputeDriftDiagnostics:
    """Tests for _compute_drift_diagnostics helper."""

    def test_basic_diagnostics_structure(self, tmp_path):
        """Diagnostics should return a well-structured dict."""
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n  slug: x\n  package: x\n  theme: showcase_react\n"
            "modules: {}\n"
        )

        from quickscale_core.schema.state_schema import StateManager
        from quickscale_core.project_state import ProjectStateManager

        sm = StateManager(tmp_path)
        psm = ProjectStateManager(tmp_path)
        state = sm.load()

        result = _compute_drift_diagnostics(tmp_path, state, psm, sm)

        assert "state_consolidated" in result
        assert "legacy_files_present" in result
        assert "legacy_compat_active" in result
        assert "module_tracking" in result
        assert "managed_files_consolidated" in result
        assert "filesystem_drift" in result
        assert "managed_file_drift" in result
        assert "region_drift" in result
        assert "module_content_drift" in result
        assert "version_drift" in result

    def test_legacy_compat_active_when_no_consolidated(self, tmp_path):
        """legacy_compat_active should be True when consolidated sections absent."""
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n  slug: x\n  package: x\n  theme: showcase_react\n"
            "  created_at: '2025-01-01T00:00:00'\n"
            "  last_applied: '2025-01-01T00:00:00'\n"
        )
        # Create a legacy config.yml.
        from quickscale_core.config import add_module

        add_module(
            module_name="auth",
            prefix="modules/auth",
            branch="main",
            version="1.0.0",
            project_path=tmp_path,
        )

        from quickscale_core.schema.state_schema import StateManager
        from quickscale_core.project_state import ProjectStateManager

        sm = StateManager(tmp_path)
        psm = ProjectStateManager(tmp_path)
        state = sm.load()

        result = _compute_drift_diagnostics(tmp_path, state, psm, sm)

        assert result["state_consolidated"] is False
        assert result["legacy_compat_active"] is True
        assert "config.yml" in result["legacy_files_present"]

    def test_none_state(self, tmp_path):
        """Diagnostics should handle None state gracefully."""
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()

        from quickscale_core.schema.state_schema import StateManager
        from quickscale_core.project_state import ProjectStateManager

        sm = StateManager(tmp_path)
        psm = ProjectStateManager(tmp_path)

        result = _compute_drift_diagnostics(tmp_path, None, psm, sm)

        assert result["state_consolidated"] is False
        assert result["module_tracking"]["total"] == 0


# ============================================================================
# Phase 4: _display_drift_diagnostics
# ============================================================================


class TestDisplayDriftDiagnostics:
    """Tests for _display_drift_diagnostics text output."""

    def test_display_runs_without_error(self):
        """Display function should run without raising."""
        diagnostics = {
            "state_consolidated": True,
            "legacy_files_present": [],
            "legacy_compat_active": False,
            "module_tracking": {
                "total": 0,
                "consolidated": 0,
                "needs_consolidation": [],
            },
            "managed_files_consolidated": False,
            "filesystem_drift": {
                "orphaned_modules": [],
                "missing_modules": [],
            },
            "managed_file_drift": [],
            "version_drift": [],
        }
        # Should not raise.
        _display_drift_diagnostics(diagnostics)

    def test_display_with_issues(self):
        """Display function should handle drift issues."""
        diagnostics = {
            "state_consolidated": False,
            "legacy_files_present": ["config.yml", "file_hashes.yml"],
            "legacy_compat_active": True,
            "module_tracking": {
                "total": 2,
                "consolidated": 1,
                "needs_consolidation": ["blog"],
            },
            "managed_files_consolidated": False,
            "filesystem_drift": {
                "orphaned_modules": ["orphan"],
                "missing_modules": ["gone"],
            },
            "managed_file_drift": [
                {"path": "settings/modules.py", "expected_hash": "abc123"},
            ],
            "version_drift": [
                {
                    "module": "auth",
                    "state_version": "1.0",
                    "config_version": "2.0",
                },
            ],
        }
        # Should not raise.
        _display_drift_diagnostics(diagnostics)


# ============================================================================
# Contract-vintage detection
# ============================================================================


class TestCheckContractVintage:
    """Tests for _check_contract_vintage detection."""

    def test_no_manifests(self) -> None:
        """When no manifests exist, result shows zero modules."""
        result = _check_contract_vintage("0.87.0", None)
        assert result["module_count"] == 0
        assert result["modules_behind_count"] == 0
        assert result["project_contract"] == "0.87.0"

    def test_empty_manifests(self) -> None:
        """When manifests are empty, result shows zero modules."""
        result = _check_contract_vintage("0.87.0", {})
        assert result["module_count"] == 0
        assert result["project_contract"] == "0.87.0"

    def test_no_vintage_declared(self) -> None:
        """Modules without contract_vintage are skipped."""
        from unittest.mock import Mock

        manifests = {
            "auth": Mock(spec=["contract_vintage"], contract_vintage=None),
        }
        result = _check_contract_vintage("0.87.0", manifests)
        assert result["module_count"] == 0
        assert result["modules_behind_count"] == 0

    def test_module_behind_unknown_contract(self) -> None:
        """A step id no recorded state carries is behind."""
        from unittest.mock import Mock
        from quickscale_core.manifest.schema import ContractVintage

        vintage = ContractVintage(
            id="sample-backups-step",
            minimum="0.87.0",
            manual_adoption_steps=["Step one: update Docker"],
        )
        manifest = Mock(spec=["contract_vintage"], contract_vintage=vintage)
        manifests = {"backups": manifest}
        result = _check_contract_vintage(None, manifests)
        assert result["module_count"] == 1
        assert result["modules_behind_count"] == 1
        assert result["modules_behind"][0]["module"] == "backups"

    def test_module_meets_requirement(self) -> None:
        """A recorded step id satisfies the module requirement."""
        from unittest.mock import Mock
        from quickscale_core.manifest.schema import ContractVintage

        vintage = ContractVintage(id="sample-social-step", minimum="0.87.0")
        manifest = Mock(spec=["contract_vintage"], contract_vintage=vintage)
        manifests = {"social": manifest}
        result = _check_contract_vintage(
            "0.87.0", manifests, adopted_steps=["sample-social-step"]
        )
        assert result["module_count"] == 1
        assert result["modules_behind_count"] == 0

    def test_version_alone_does_not_satisfy_a_vintage(self) -> None:
        """A current project_contract cannot stand in for the recorded id."""
        from unittest.mock import Mock
        from quickscale_core.manifest.schema import ContractVintage

        vintage = ContractVintage(id="sample-social-step", minimum="0.87.0")
        manifest = Mock(spec=["contract_vintage"], contract_vintage=vintage)
        manifests = {"social": manifest}
        result = _check_contract_vintage("0.89.0", manifests)
        assert result["module_count"] == 1
        assert result["modules_behind_count"] == 1
        assert result["modules_behind"][0]["module"] == "social"

    def test_id_less_vintage_is_never_satisfied(self) -> None:
        """An id-less vintage stays behind at any project version.

        The loader refuses an id-less authored vintage, but a caller-built
        one must not slip through on a version comparison: it is never
        recorded, so it remains behind even when the project contract is
        newer than its declared minimum.
        """
        from unittest.mock import Mock
        from quickscale_core.manifest.schema import ContractVintage

        vintage = ContractVintage(minimum="0.87.0")
        manifest = Mock(spec=["contract_vintage"], contract_vintage=vintage)
        manifests = {"social": manifest}
        result = _check_contract_vintage("0.99.0", manifests)
        assert result["module_count"] == 1
        assert result["modules_behind_count"] == 1
        assert result["modules_behind"][0]["module"] == "social"

    def test_module_behind_reports_the_declared_minimum_and_steps(self) -> None:
        """A behind module reports its minimum and its manual adoption steps."""
        from unittest.mock import Mock
        from quickscale_core.manifest.schema import ContractVintage

        steps = ["Manual step A", "Manual step B"]
        vintage = ContractVintage(
            id="sample-billing-step", minimum="0.88.0", manual_adoption_steps=steps
        )
        manifest = Mock(spec=["contract_vintage"], contract_vintage=vintage)
        manifests = {"billing": manifest}
        result = _check_contract_vintage("0.87.0", manifests)
        assert result["module_count"] == 1
        assert result["modules_behind_count"] == 1
        entry = result["modules_behind"][0]
        assert entry["module"] == "billing"
        assert entry["minimum"] == "0.88.0"
        assert entry["manual_adoption_steps"] == steps

    def test_multiple_modules_mixed(self) -> None:
        """Mixed state: recorded ids are satisfied, unrecorded ones behind."""
        from unittest.mock import Mock
        from quickscale_core.manifest.schema import ContractVintage

        social_vintage = ContractVintage(id="sample-social-step", minimum="0.86.0")
        billing_vintage = ContractVintage(id="sample-billing-step", minimum="0.88.0")
        social = Mock(spec=["contract_vintage"], contract_vintage=social_vintage)
        billing = Mock(spec=["contract_vintage"], contract_vintage=billing_vintage)
        no_vintage = Mock(spec=["contract_vintage"], contract_vintage=None)
        manifests = {
            "social": social,
            "billing": billing,
            "auth": no_vintage,
        }
        result = _check_contract_vintage(
            "0.87.0", manifests, adopted_steps=["sample-social-step"]
        )
        assert result["module_count"] == 2  # social + billing
        assert result["modules_behind_count"] == 1
        assert result["modules_behind"][0]["module"] == "billing"

    # ------------------------------------------------------------------ #
    # has_state flag for UX distinction
    # ------------------------------------------------------------------ #

    def test_contract_vintage_legacy_state_has_state_true(self) -> None:
        """When state exists but project_contract is None, has_state=True
        and the display message says 'legacy project'."""
        from unittest.mock import Mock
        from quickscale_core.manifest.schema import ContractVintage

        vintage = ContractVintage(id="sample-social-step", minimum="0.87.0")
        manifest = Mock(spec=["contract_vintage"], contract_vintage=vintage)
        manifests = {"social": manifest}

        # Simulate state existing but project_contract = None (legacy)
        project_contract = None
        result = _check_contract_vintage(project_contract, manifests)
        result["has_state"] = True  # set by _compute_drift_diagnostics

        assert result["has_state"] is True
        assert result["project_contract"] is None
        # Module should still be flagged as behind
        assert result["module_count"] == 1
        assert result["modules_behind_count"] == 1

    def test_contract_vintage_no_state_has_state_false(self) -> None:
        """When state does not exist, has_state=False and the display
        message says 'no state yet'."""
        result = _check_contract_vintage(None, None)
        result["has_state"] = False  # set by _compute_drift_diagnostics

        assert result["has_state"] is False
        assert result["project_contract"] is None
        assert result["module_count"] == 0

    def test_contract_vintage_with_contract_has_state_true(self) -> None:
        """When project_contract is set, has_state is True."""
        from unittest.mock import Mock
        from quickscale_core.manifest.schema import ContractVintage

        vintage = ContractVintage(id="sample-social-step", minimum="0.87.0")
        manifest = Mock(spec=["contract_vintage"], contract_vintage=vintage)
        manifests = {"social": manifest}

        result = _check_contract_vintage(
            "0.87.0", manifests, adopted_steps=["sample-social-step"]
        )
        result["has_state"] = True

        assert result["has_state"] is True
        assert result["project_contract"] == "0.87.0"
        assert result["modules_behind_count"] == 0


class TestContractVintageInDiagnostics:
    """Contract-vintage must appear in drift diagnostics."""

    def test_diagnostics_includes_contract_vintage(self, tmp_path):
        """_compute_drift_diagnostics output includes contract_vintage."""
        from quickscale_core.manifest.schema import ContractVintage
        from unittest.mock import Mock

        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n  slug: x\n  package: x\n  theme: showcase_react\n"
            "  project_contract: '0.86.0'\n"
            "modules: {}\n"
        )

        from quickscale_core.schema.state_schema import StateManager
        from quickscale_core.project_state import ProjectStateManager

        sm = StateManager(tmp_path)
        psm = ProjectStateManager(tmp_path)
        state = sm.load()

        vintage = ContractVintage(
            id="sample-social-step", minimum="0.87.0", manual_adoption_steps=["Do X"]
        )
        mock_manifest = Mock(spec=["contract_vintage"], contract_vintage=vintage)
        manifests = {"social": mock_manifest}

        result = _compute_drift_diagnostics(
            tmp_path, state, psm, sm, manifests=manifests
        )

        assert "contract_vintage" in result
        cv = result["contract_vintage"]
        assert cv["project_contract"] == "0.86.0"
        assert cv["module_count"] == 1
        assert cv["modules_behind_count"] == 1
        assert cv["modules_behind"][0]["module"] == "social"

    def test_diagnostics_report_a_recorded_step_whose_check_fails(
        self, tmp_path, monkeypatch
    ):
        """Membership is not proof; a recorded failing check is reported."""
        import quickscale_cli.commands.contract_vintage as _contract_vintage
        from quickscale_core.manifest.schema import (
            ContentCheckTarget,
            ContractContentCheck,
            ProjectContractStep,
        )

        step = ProjectContractStep(
            id="fixture-recorded",
            minimum="0.89.0",
            title="Temporary adoption step",
            step_class="manual",
            manual_adoption_steps=["Adopt the change."],
            content_check=ContractContentCheck(
                targets=(ContentCheckTarget(path="settings.py", contains="new shape"),)
            ),
        )
        monkeypatch.setattr(
            _contract_vintage, "load_declared_project_steps", lambda: (step,)
        )
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n  slug: x\n  package: x\n  theme: showcase_react\n"
            "  project_contract: '0.89.0'\n"
            "  adopted_contract_steps: ['fixture-recorded']\n"
            "modules: {}\n"
        )
        (tmp_path / "settings.py").write_text("old shape\n", encoding="utf-8")

        from quickscale_core.schema.state_schema import StateManager

        sm = StateManager(tmp_path)
        psm = ProjectStateManager(tmp_path)
        state = sm.load()

        result = _compute_drift_diagnostics(tmp_path, state, psm, sm)

        cv = result["contract_vintage"]
        assert cv["content_check_failure_count"] == 1
        assert cv["content_check_failures"] == [
            {
                "id": "fixture-recorded",
                "targets": [
                    {
                        "path": "settings.py",
                        "reason": "target does not contain the declared text",
                    }
                ],
            }
        ]

    def test_display_names_a_recorded_failing_check(self, capsys):
        """Text status names each recorded step and target that fails."""

        _status_display._display_contract_vintage(
            {
                "contract_vintage": {
                    "project_step_count": 1,
                    "project_steps_behind": [],
                    "module_count": 0,
                    "content_check_failures": [
                        {
                            "id": "fixture-recorded",
                            "targets": [
                                {
                                    "path": "settings.py",
                                    "reason": "target does not contain the declared text",
                                }
                            ],
                        }
                    ],
                }
            }
        )

        output = capsys.readouterr().out
        assert "Recorded steps failing their content check: 1" in output
        assert "fixture-recorded" in output
        assert "settings.py: target does not contain the declared text" in output

    def test_diagnostics_report_no_content_failures_when_every_target_verifies(
        self, tmp_path, monkeypatch
    ):
        """A recorded step whose target still verifies is not reported."""
        import quickscale_cli.commands.contract_vintage as _contract_vintage
        from quickscale_core.manifest.schema import (
            ContentCheckTarget,
            ContractContentCheck,
            ProjectContractStep,
        )

        step = ProjectContractStep(
            id="fixture-recorded",
            minimum="0.89.0",
            title="Temporary adoption step",
            step_class="manual",
            manual_adoption_steps=["Adopt the change."],
            content_check=ContractContentCheck(
                targets=(ContentCheckTarget(path="settings.py", contains="new shape"),)
            ),
        )
        monkeypatch.setattr(
            _contract_vintage, "load_declared_project_steps", lambda: (step,)
        )
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n  slug: x\n  package: x\n  theme: showcase_react\n"
            "  project_contract: '0.89.0'\n"
            "  adopted_contract_steps: ['fixture-recorded']\n"
            "modules: {}\n"
        )
        (tmp_path / "settings.py").write_text("new shape\n", encoding="utf-8")

        from quickscale_core.schema.state_schema import StateManager

        sm = StateManager(tmp_path)
        psm = ProjectStateManager(tmp_path)
        state = sm.load()

        result = _compute_drift_diagnostics(tmp_path, state, psm, sm)

        cv = result["contract_vintage"]
        assert cv["content_check_failure_count"] == 0
        assert cv["content_check_failures"] == []

    def test_diagnostics_report_a_recorded_package_step_whose_proof_was_downgraded(
        self, tmp_path, monkeypatch
    ):
        """Status re-adjudicates a recorded package step against its lock."""
        import quickscale_cli.commands.contract_vintage as _contract_vintage
        from quickscale_core.manifest.schema import ProjectContractStep

        step = ProjectContractStep(
            id="fixture-package",
            minimum="0.89.0",
            title="Temporary package step",
            step_class="package",
            manual_adoption_steps=["Adopt the change."],
            package_minimum="0.90.0",
        )
        monkeypatch.setattr(
            _contract_vintage, "load_declared_project_steps", lambda: (step,)
        )
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n  slug: x\n  package: x\n  theme: showcase_react\n"
            "  project_contract: '0.89.0'\n"
            "  adopted_contract_steps: ['fixture-package']\n"
            "modules: {}\n"
        )
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.89.0,<0.92.0"\n'
            'quickscale-ui = ">=0.89.0,<0.92.0"\n',
            encoding="utf-8",
        )
        (tmp_path / "poetry.lock").write_text(
            '[[package]]\nname = "quickscale-core"\nversion = "0.89.0"\n'
            '[[package]]\nname = "quickscale-ui"\nversion = "0.91.0"\n',
            encoding="utf-8",
        )
        bin_dir = tmp_path / ".venv" / "bin"
        bin_dir.mkdir(parents=True)
        script = bin_dir / "python"
        script.write_text(
            "#!/bin/sh\n"
            'printf "%s\\n" '
            '\'{"quickscale-core": "0.89.0", "quickscale-ui": "0.91.0"}\'\n',
            encoding="utf-8",
        )
        script.chmod(0o755)

        from quickscale_core.schema.state_schema import StateManager

        sm = StateManager(tmp_path)
        psm = ProjectStateManager(tmp_path)
        state = sm.load()
        state_bytes = (tmp_path / ".quickscale" / "state.yml").read_bytes()

        result = _compute_drift_diagnostics(tmp_path, state, psm, sm)

        assert (tmp_path / ".quickscale" / "state.yml").read_bytes() == state_bytes
        cv = result["contract_vintage"]
        assert cv["content_check_failure_count"] == 0
        assert cv["package_proof_failure_count"] == 1
        failures = cv["package_proof_failures"]
        assert [entry["id"] for entry in failures] == ["fixture-package"]
        reason = failures[0]["targets"][0]["reason"]
        assert "quickscale-core locked version 0.89.0 is below" in reason
        # The recorded id is reported, never rewritten by a status read.
        reloaded = sm.load()
        assert reloaded.project.adopted_contract_steps == ["fixture-package"]

    def test_diagnostics_report_no_package_proof_failure_when_effective_state_holds(
        self, tmp_path, monkeypatch
    ):
        """A recorded package step at the effective pin is not drift."""
        import quickscale_cli.commands.contract_vintage as _contract_vintage
        from quickscale_core.manifest.schema import ProjectContractStep

        step = ProjectContractStep(
            id="fixture-package",
            minimum="0.89.0",
            title="Temporary package step",
            step_class="package",
            manual_adoption_steps=["Adopt the change."],
            package_minimum="0.90.0",
        )
        monkeypatch.setattr(
            _contract_vintage, "load_declared_project_steps", lambda: (step,)
        )
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            "version: '1'\n"
            "project:\n  slug: x\n  package: x\n  theme: showcase_react\n"
            "  project_contract: '0.89.0'\n"
            "  adopted_contract_steps: ['fixture-package']\n"
            "modules: {}\n"
        )
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.90.0,<0.91.0"\n'
            'quickscale-ui = ">=0.90.0,<0.91.0"\n',
            encoding="utf-8",
        )
        (tmp_path / "poetry.lock").write_text(
            '[[package]]\nname = "quickscale-core"\nversion = "0.90.0"\n'
            '[[package]]\nname = "quickscale-ui"\nversion = "0.90.0"\n',
            encoding="utf-8",
        )
        bin_dir = tmp_path / ".venv" / "bin"
        bin_dir.mkdir(parents=True)
        script = bin_dir / "python"
        script.write_text(
            "#!/bin/sh\n"
            'printf "%s\\n" '
            '\'{"quickscale-core": "0.90.0", "quickscale-ui": "0.90.0"}\'\n',
            encoding="utf-8",
        )
        script.chmod(0o755)

        from quickscale_core.schema.state_schema import StateManager

        sm = StateManager(tmp_path)
        psm = ProjectStateManager(tmp_path)
        state = sm.load()

        result = _compute_drift_diagnostics(tmp_path, state, psm, sm)

        cv = result["contract_vintage"]
        assert cv["package_proof_failure_count"] == 0
        assert cv["package_proof_failures"] == []

    def test_display_names_a_recorded_package_proof_failure(self, capsys):
        """Text status names the recorded package step and its proof failure."""

        _status_display._display_contract_vintage(
            {
                "contract_vintage": {
                    "project_step_count": 1,
                    "project_steps_behind": [],
                    "module_count": 0,
                    "content_check_failures": [],
                    "package_proof_failures": [
                        {
                            "id": "fixture-package",
                            "targets": [
                                {
                                    "path": "poetry.lock",
                                    "reason": (
                                        "quickscale-core locked version 0.89.0 "
                                        "is below package_minimum 0.90.0"
                                    ),
                                }
                            ],
                        }
                    ],
                }
            }
        )

        output = capsys.readouterr().out
        assert "Recorded package steps failing their effective pin proof: 1" in output
        assert "fixture-package" in output
        assert "below package_minimum" in output
        assert "recorded step id is kept" in output
        # Recorded ids are not current satisfaction while the proof fails.
        assert "1/1 recorded — 1 recorded package step(s) failing" in output
        assert "1/1 satisfied" not in output

    def test_display_mixed_state_does_not_count_failed_package_proof(self, capsys):
        """A behind step plus a failed recorded package step satisfies neither."""

        _status_display._display_contract_vintage(
            {
                "contract_vintage": {
                    "project_contract": "0.91.0",
                    "project_step_count": 2,
                    "project_steps_behind": [
                        {
                            "id": "fixture-behind",
                            "class": "manual",
                            "minimum": "0.91.0",
                            "title": "Temporary step",
                            "manual_adoption_steps": [],
                        }
                    ],
                    "module_count": 0,
                    "content_check_failures": [],
                    "package_proof_failures": [
                        {
                            "id": "fixture-package",
                            "targets": [{"path": "poetry.lock", "reason": "stale"}],
                        }
                    ],
                }
            }
        )

        output = capsys.readouterr().out
        assert "0/2 satisfied" in output
        assert "1 recorded package step(s) failing effective pin proof" in output
        assert "1/2 satisfied" not in output


class TestFacadePatchTargets:
    """The facade keeps patch targets effective across the split modules."""

    def test_patched_docker_probe_flows_through_display(self, capsys) -> None:
        """Patching the facade docker probe reaches the display helper."""
        with patch.object(
            _status_context, "_get_docker_status", return_value={"app": "Up"}
        ):
            _status_display._display_docker_status()

        assert "app: Up" in capsys.readouterr().out

    def test_patched_subprocess_flows_through_docker_probe(self) -> None:
        """Patching the facade subprocess binding reaches the docker probe."""
        completed = Mock(returncode=0, stdout="app: Up\n")
        with patch("subprocess.run", return_value=completed) as runner:
            assert _status_context._get_docker_status() == {"app": "Up"}

        runner.assert_called_once()

    def test_patched_delta_helpers_flow_through_pending_changes(self) -> None:
        """Patching the facade delta helpers reaches pending-change display."""
        delta = Mock(has_changes=True)
        with (
            patch.object(_delta, "compute_delta", return_value=delta) as compute,
            patch.object(
                _delta, "format_delta", return_value="module auth added"
            ) as formatter,
        ):
            _status_display._display_pending_changes(Mock(), None)

        compute.assert_called_once()
        formatter.assert_called_once_with(delta)

    def test_patched_manifest_loader_flows_through_status_manifests(
        self, tmp_path
    ) -> None:
        """Patching the facade manifest loader reaches status manifest loading."""
        state = Mock()
        state.modules = {"auth": Mock()}
        record = Mock()
        record.name = "auth"
        record.state = ModulePresenceState.ACTIVE
        with (
            patch.object(
                _status_context,
                "_discover_project_module_presence",
                return_value=[record],
            ),
            patch.object(
                _status_context,
                "_load_module_manifests",
                return_value={"auth": Mock()},
            ) as loader,
        ):
            manifests, records = _status_context._load_status_manifests(tmp_path, state)

        loader.assert_called_once_with(tmp_path, ["auth"], strict=True)
        assert records == [record]
        assert "auth" in manifests
