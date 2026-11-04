"""Tests for quickscale status command"""

import hashlib
import json
import os
from pathlib import Path

import yaml
from click.testing import CliRunner

from quickscale_cli.commands.status_command import (
    status,
)


class TestStatusCommandBasic:
    """Basic tests for status command"""

    def test_status_not_in_project_directory(self):
        """Test status command when not in a QuickScale project"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            result = runner.invoke(status, [])

            assert result.exit_code != 0
            assert "Not in a QuickScale project" in result.output

    def test_status_help(self):
        """Test status command help output"""
        runner = CliRunner()
        result = runner.invoke(status, ["--help"])

        assert result.exit_code == 0
        assert "Show project status" in result.output
        assert "--json" in result.output


class TestStatusWithState:
    """Tests for status command with state file"""

    def test_status_with_state_only(self):
        """Test status when only state file exists"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Create state file
            os.makedirs(".quickscale", exist_ok=True)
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
                        "modules": {},
                    },
                    f,
                )

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            assert "testapp" in result.output
            assert "showcase_react" in result.output

    def test_status_shows_applied_modules(self):
        """Test that status shows applied modules"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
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
                                "version": None,
                                "commit_sha": None,
                                "embedded_at": "2025-12-01T11:00:00",
                                "options": {},
                            }
                        },
                    },
                    f,
                )

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            assert "auth" in result.output


class TestStatusWithConfig:
    """Tests for status command with config file"""

    def test_status_with_config_only(self):
        """Test status when only config file exists (new project)"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Create config file
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
docker:
  start: false
"""
                )

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            assert "No state file found" in result.output or "testapp" in result.output


class TestStatusPendingChanges:
    """Tests for pending changes detection"""

    def test_status_shows_pending_module_add(self):
        """Test that status shows modules to be added"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Create state without auth
            os.makedirs(".quickscale", exist_ok=True)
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
                        "modules": {},
                    },
                    f,
                )

            # Create config with auth
            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  auth:
docker:
  start: false
"""
                )

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            # Should show pending changes
            assert "Pending" in result.output or "add" in result.output.lower()

    def test_status_no_pending_changes(self):
        """Test status when config matches state"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            # Create matching state and config
            os.makedirs(".quickscale", exist_ok=True)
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
                                "version": None,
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
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  auth:
docker:
  start: false
"""
                )

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            assert (
                "matches applied state" in result.output
                or "No changes" in result.output
            )


class TestStatusJsonOutput:
    """Tests for JSON output format"""

    def test_status_json_output(self):
        """Test status with --json flag"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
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
                        "modules": {},
                    },
                    f,
                )

            result = runner.invoke(status, ["--json"])

            assert result.exit_code == 0
            # Should be valid JSON
            data = json.loads(result.output)
            assert "project_path" in data
            assert data["has_state"] is True

    def test_status_json_includes_state(self):
        """Test that JSON output includes state details"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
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
                                "version": "0.70.0",
                                "commit_sha": "abc123",
                                "embedded_at": "2025-12-01T11:00:00",
                                "options": {},
                            }
                        },
                    },
                    f,
                )

            result = runner.invoke(status, ["--json"])

            assert result.exit_code == 0
            data = json.loads(result.output)
            assert "state" in data
            assert data["state"]["project"]["slug"] == "testapp"
            assert "auth" in data["state"]["modules"]

    def test_status_json_includes_pending_changes(self):
        """Test that JSON output includes pending changes"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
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
                        "modules": {},
                    },
                    f,
                )

            with open("quickscale.yml", "w") as f:
                f.write(
                    """
version: "1"
project:
  slug: testapp
  package: testapp
  theme: showcase_react
modules:
  auth:
  blog:
docker:
  start: false
"""
                )

            result = runner.invoke(status, ["--json"])

            assert result.exit_code == 0
            data = json.loads(result.output)
            assert "pending_changes" in data
            assert data["pending_changes"]["has_changes"] is True
            assert "auth" in data["pending_changes"]["modules_to_add"]
            assert "blog" in data["pending_changes"]["modules_to_add"]


class TestStatusDriftDetection:
    """Tests for filesystem drift detection"""

    def test_status_detects_orphaned_modules(self):
        """Test that status detects modules in filesystem but not in state"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
            os.makedirs("modules/orphan", exist_ok=True)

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
                        "modules": {},
                    },
                    f,
                )

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            assert "orphan" in result.output.lower() or "Orphaned" in result.output

    def test_status_detects_missing_modules(self):
        """Test that status detects modules in state but not in filesystem"""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)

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
                            "missing_module": {
                                "version": None,
                                "commit_sha": None,
                                "embedded_at": "2025-12-01T11:00:00",
                                "options": {},
                            }
                        },
                    },
                    f,
                )

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            assert "missing" in result.output.lower() or "Missing" in result.output


class TestStatusFileHashDrift:
    """Tests for managed file drift warnings introduced in Phase 3."""

    def test_status_detects_modified_managed_file(self):
        """Status should warn when a managed file changed since last apply."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            import os
            import quickscale_core  # noqa: F401  (import for sys.path)
            from quickscale_core.project_state import ProjectStateManager

            # Set up project state with one applied module.
            os.makedirs(".quickscale", exist_ok=True)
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
                                "version": "0.70.0",
                                "commit_sha": None,
                                "embedded_at": "2025-12-01T11:00:00",
                                "options": {},
                            }
                        },
                    },
                    f,
                )

            # Create the managed wiring files.
            os.makedirs("testapp/settings", exist_ok=True)
            with open("testapp/settings/modules.py", "w") as f:
                f.write("A = 1\n")
            with open("testapp/urls_modules.py", "w") as f:
                f.write("URLS = []\n")

            # Capture the initial hashes, then mutate one file.
            manager = ProjectStateManager(Path(os.getcwd()))
            manager.capture_managed_file_hashes(
                [
                    "testapp/settings/modules.py",
                    "testapp/urls_modules.py",
                ]
            )

            with open("testapp/settings/modules.py", "w") as f:
                f.write("A = 2\n")

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            assert "Managed file drift" in result.output
            assert "testapp/settings/modules.py" in result.output

    def test_status_detects_modified_module_managed_output(self):
        """A local edit under quickscale_managed/ is managed-file drift (SA316)."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            import os
            import quickscale_core  # noqa: F401  (import for sys.path)
            from quickscale_core.project_state import ProjectStateManager

            os.makedirs(".quickscale", exist_ok=True)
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
                            "social": {
                                "version": "0.89.0",
                                "commit_sha": None,
                                "embedded_at": "2025-12-01T11:00:00",
                                "options": {},
                            }
                        },
                    },
                    f,
                )

            managed_dir = Path("testapp") / "quickscale_managed"
            managed_dir.mkdir(parents=True)
            managed_file = managed_dir / "social_urls.py"
            managed_file.write_text("urlpatterns = []\n")

            manager = ProjectStateManager(Path(os.getcwd()))
            manager.capture_managed_file_hashes(
                ["testapp/quickscale_managed/social_urls.py"]
            )

            managed_file.write_text("urlpatterns = ['edited']\n")

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            assert "Managed file drift" in result.output
            assert "testapp/quickscale_managed/social_urls.py" in result.output


class TestStatusVersionDrift:
    """Tests for module version drift warnings between state and config."""

    def test_status_warns_when_versions_drift(self):
        """Status should warn when state and config disagree on module versions."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            import os
            from quickscale_core.config import add_module

            os.makedirs(".quickscale", exist_ok=True)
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
                                "version": "0.62.0",
                                "commit_sha": None,
                                "embedded_at": "2025-12-01T11:00:00",
                                "options": {},
                            }
                        },
                    },
                    f,
                )

            # Create the legacy config with a DIFFERENT version for the
            # same module to trigger drift detection.
            add_module(
                module_name="auth",
                prefix="modules/auth",
                branch="splits/auth-module",
                version="0.63.0",  # drift
                project_path=Path(os.getcwd()),
            )

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            assert "Module version drift" in result.output
            assert "auth" in result.output

    def test_status_silent_when_versions_agree(self):
        """Status should stay quiet when state and config agree on versions."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            import os
            from quickscale_core.config import add_module

            os.makedirs(".quickscale", exist_ok=True)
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
                                "version": "0.62.0",
                                "commit_sha": None,
                                "embedded_at": "2025-12-01T11:00:00",
                                "options": {},
                            }
                        },
                    },
                    f,
                )

            add_module(
                module_name="auth",
                prefix="modules/auth",
                branch="splits/auth-module",
                version="0.62.0",  # matches state
                project_path=Path(os.getcwd()),
            )

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            assert "Module version drift" not in result.output


class TestStatusM2DriftDiagnostics:
    """Phase 4: tests for explicit M2 drift/compatibility diagnostics."""

    def test_text_output_includes_diagnostics_section(self):
        """Text status must include the M2 Drift & Compatibility section."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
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
                        "modules": {},
                    },
                    f,
                )

            result = runner.invoke(status, [])

            assert result.exit_code == 0
            assert "M2 Drift & Compatibility" in result.output
            assert "State consolidation" in result.output
            assert "Module tracking" in result.output
            assert "Filesystem drift" in result.output

    def test_json_output_includes_drift_key(self):
        """JSON status must include a machine-queryable drift payload."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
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
                        "modules": {},
                    },
                    f,
                )

            result = runner.invoke(status, ["--json"])

            assert result.exit_code == 0
            data = json.loads(result.output)
            assert "drift" in data
            drift = data["drift"]
            assert "state_consolidated" in drift
            assert "legacy_files_present" in drift
            assert "legacy_compat_active" in drift
            assert "module_tracking" in drift
            assert "managed_files_consolidated" in drift
            assert "filesystem_drift" in drift
            assert "managed_file_drift" in drift
            assert "region_drift" in drift
            assert "version_drift" in drift

    def test_consolidated_state_detected(self):
        """Diagnostics should report consolidated when state.yml has managed_files."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
            with open(".quickscale/state.yml", "w") as f:
                yaml.dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "testapp",
                            "package": "testapp",
                            "theme": "showcase_react",
                        },
                        "modules": {},
                        "managed_files": [],
                    },
                    f,
                )

            result = runner.invoke(status, ["--json"])
            data = json.loads(result.output)
            assert data["drift"]["state_consolidated"] is True
            assert data["drift"]["legacy_compat_active"] is False

    def test_legacy_mode_detected(self):
        """Diagnostics should report legacy mode when consolidated sections absent."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
            with open(".quickscale/state.yml", "w") as f:
                yaml.dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "testapp",
                            "package": "testapp",
                            "theme": "showcase_react",
                            "created_at": "2025-01-01T00:00:00",
                            "last_applied": "2025-01-01T00:00:00",
                        },
                    },
                    f,
                )
            # Create a legacy config.yml to trigger legacy_compat_active.
            from quickscale_core.config import add_module

            add_module(
                module_name="auth",
                prefix="modules/auth",
                branch="main",
                version="1.0.0",
                project_path=Path(os.getcwd()),
            )

            result = runner.invoke(status, ["--json"])
            data = json.loads(result.output)
            assert data["drift"]["state_consolidated"] is False
            assert data["drift"]["legacy_compat_active"] is True
            assert "config.yml" in data["drift"]["legacy_files_present"]

    def test_module_tracking_completeness(self):
        """Diagnostics should report which modules need consolidation."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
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
                                "version": "1.0.0",
                                "prefix": "modules/auth",
                                "branch": "main",
                                "installed_at": "2025-01-01T00:00:00",
                            },
                            "blog": {
                                "version": "1.0.0",
                                # Missing prefix/branch/installed_at.
                            },
                        },
                    },
                    f,
                )

            result = runner.invoke(status, ["--json"])
            data = json.loads(result.output)
            mt = data["drift"]["module_tracking"]
            assert mt["total"] == 2
            assert mt["consolidated"] == 1
            assert "blog" in mt["needs_consolidation"]

    def test_text_shows_consolidated_status(self):
        """Text output should show ✅ consolidated for fully consolidated state."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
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
                                "version": "1.0.0",
                                "prefix": "modules/auth",
                                "branch": "main",
                                "installed_at": "2025-01-01T00:00:00",
                            },
                        },
                        "managed_files": [
                            {
                                "path": "settings/modules.py",
                                "hash": "abc123",
                                "applied_at": "2025-01-01T00:00:00",
                            }
                        ],
                    },
                    f,
                )

            result = runner.invoke(status, [])
            assert result.exit_code == 0
            assert "consolidated" in result.output

    def test_text_shows_legacy_mode_warning(self):
        """Text output should show ⚠️ legacy mode for non-consolidated state."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
            with open(".quickscale/state.yml", "w") as f:
                yaml.dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "testapp",
                            "package": "testapp",
                            "theme": "showcase_react",
                            "created_at": "2025-01-01T00:00:00",
                            "last_applied": "2025-01-01T00:00:00",
                        },
                    },
                    f,
                )
            # Create legacy config.yml so legacy_compat_active is True.
            from quickscale_core.config import add_module

            add_module(
                module_name="auth",
                prefix="modules/auth",
                branch="main",
                version="1.0.0",
                project_path=Path(os.getcwd()),
            )

            result = runner.invoke(status, [])
            assert result.exit_code == 0
            assert "legacy mode" in result.output

    def test_json_drift_filesystem_drift_populated(self):
        """JSON drift should include orphaned/missing modules."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            os.makedirs(".quickscale", exist_ok=True)
            os.makedirs("modules/orphan_mod", exist_ok=True)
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
                            "missing_mod": {
                                "version": "1.0.0",
                            }
                        },
                    },
                    f,
                )

            result = runner.invoke(status, ["--json"])
            data = json.loads(result.output)
            fs = data["drift"]["filesystem_drift"]
            assert "orphan_mod" in fs["orphaned_modules"]
            assert "missing_mod" in fs["missing_modules"]


class TestStatusRegionDrift:
    """Status reports managed-region marker and body drift (SA336b)."""

    @staticmethod
    def _write_state(
        root: Path,
        managed_regions: list[dict] | None = None,
        *,
        project_contract: str | None = None,
        adopted_steps: tuple[str, ...] = (),
    ) -> None:
        os.makedirs(root / ".quickscale", exist_ok=True)
        state = {
            "version": "1",
            "project": {
                "slug": "testapp",
                "package": "testapp",
                "theme": "showcase_react",
                "created_at": "2025-12-01T10:00:00",
                "last_applied": "2025-12-01T12:00:00",
            },
            "modules": {},
        }
        if project_contract is not None:
            state["project"]["project_contract"] = project_contract
            state["project"]["adopted_contract_steps"] = list(adopted_steps)
        if managed_regions is not None:
            state["managed_regions"] = managed_regions
        (root / ".quickscale" / "state.yml").write_text(yaml.dump(state))

    @staticmethod
    def _write_makefile(root: Path, body: str = "RENDERED := content\n") -> None:
        (root / "Makefile").write_text(
            "USER_LINE := original\n"
            "# QuickScale module make targets (managed)\n"
            f"{body}"
            "# End QuickScale module make targets\n"
            "USER_TAIL := original\n"
        )

    def test_json_reports_a_missing_marker_pair(self):
        """A file without a marker pair is reported, not silently ignored."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            self._write_state(Path("."))
            Path("Makefile").write_text(".DEFAULT_GOAL := help\n")

            result = runner.invoke(status, ["--json"])

            assert result.exit_code == 0, result.output
            entries = json.loads(result.output)["drift"]["region_drift"]
            assert {
                (entry["path"], entry["region"], entry["state"]) for entry in entries
            } == {
                ("Makefile", "module make targets", "markers_missing"),
            }

    def test_text_reports_a_malformed_marker_pair(self):
        """A malformed pair gets a repair-first instruction, not a refresh claim."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            self._write_state(Path("."), project_contract="0.89.0")
            Path("Makefile").write_text(
                "USER_LINE := original\n"
                "# QuickScale module make targets (managed)\n"
                "RENDERED := content\n"
            )

            result = runner.invoke(status, [])

            assert result.exit_code == 0, result.output
            assert (
                "Makefile [module make targets]: malformed marker pair" in result.output
            )
            assert "Fix each malformed marker pair first" in result.output
            assert "exactly one start marker and one end marker" in result.output
            assert "the sync refuses a malformed pair" in result.output

    def test_text_reports_a_missing_marker_pair(self):
        """The text surface names the repair and the plain-command refresh."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            self._write_state(Path("."), project_contract="0.89.0")
            Path("Makefile").write_text(".DEFAULT_GOAL := help\n")

            result = runner.invoke(status, [])

            assert result.exit_code == 0, result.output
            assert "Region drift" in result.output
            assert (
                "Makefile [module make targets]: missing marker pair" in result.output
            )
            assert "Add each missing marker pair" in result.output
            assert "then run 'quickscale apply'" in result.output
            assert "no adoption flag is needed" in result.output
            assert "'quickscale status' lists any pending manual step" in result.output

    def test_json_reports_a_modified_region_body(self):
        """A body edit is drift; an edit outside the markers is user-owned."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            body = "RENDERED := content"
            self._write_state(
                Path("."),
                managed_regions=[
                    {
                        "path": "Makefile",
                        "region": "module make targets",
                        "hash": hashlib.sha256(body.encode()).hexdigest(),
                    }
                ],
            )
            self._write_makefile(Path("."))
            clean = runner.invoke(status, ["--json"])
            assert clean.exit_code == 0, clean.output
            assert json.loads(clean.output)["drift"]["region_drift"] == []

            makefile = Path("Makefile")
            makefile.write_text(
                makefile.read_text().replace(
                    "USER_LINE := original", "USER_LINE := edited"
                )
            )
            outside_edit = runner.invoke(status, ["--json"])
            assert outside_edit.exit_code == 0, outside_edit.output
            assert json.loads(outside_edit.output)["drift"]["region_drift"] == []

            makefile.write_text(
                makefile.read_text().replace(
                    "RENDERED := content", "RENDERED := edited"
                )
            )
            body_edit = runner.invoke(status, ["--json"])
            assert body_edit.exit_code == 0, body_edit.output
            assert json.loads(body_edit.output)["drift"]["region_drift"] == [
                {
                    "path": "Makefile",
                    "region": "module make targets",
                    "state": "modified",
                }
            ]
