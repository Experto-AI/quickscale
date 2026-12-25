"""Extended tests for remove_command.py transactional behavior."""

from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from click.testing import CliRunner

from quickscale_cli.commands import _remove_recovery, _remove_recovery_publish
from quickscale_cli.commands.remove_command import (
    _check_module_exists,
    _regenerate_managed_wiring_after_removal,
    remove,
)
from quickscale_core.schema.state_schema import StateError, StateManager


def _write_valid_remove_project(project_path: Path) -> None:
    module_dir = project_path / "modules" / "auth"
    module_dir.mkdir(parents=True)
    (module_dir / "__init__.py").write_text("")
    (module_dir / "models.py").write_text("# auth\n")

    (project_path / ".dockerignore").write_text(".quickscale/remove-recovery/\n")
    package_dir = project_path / "myproject"
    (package_dir / "settings").mkdir(parents=True)
    (package_dir / "__init__.py").write_text("")
    (package_dir / "settings" / "__init__.py").write_text("")
    (package_dir / "settings" / "modules.py").write_text(
        "ORIGINAL_SETTINGS = ['auth']\n"
    )
    (package_dir / "urls_modules.py").write_text("ORIGINAL_URLS = ['auth']\n")
    managed_dir = package_dir / "quickscale_managed"
    managed_dir.mkdir()
    (managed_dir / "__init__.py").write_text("# original managed\n")
    (managed_dir / "social_views.py").write_text("ORIGINAL_MANAGED = True\n")

    quickscale_dir = project_path / ".quickscale"
    quickscale_dir.mkdir()
    (quickscale_dir / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myproject",
                    "package": "myproject",
                    "theme": "showcase_react",
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {
                    "auth": {
                        "version": "0.71.0",
                        "commit_sha": "abc123",
                        "embedded_at": "2025-01-01T00:00:00",
                        "options": {"registration_enabled": True},
                    }
                },
            },
            sort_keys=False,
        )
    )
    (quickscale_dir / "config.yml").write_text(
        yaml.safe_dump(
            {
                "default_remote": "https://github.com/Experto-AI/quickscale.git",
                "modules": {
                    "auth": {
                        "prefix": "modules/auth",
                        "branch": "splits/auth-module",
                        "installed_version": "0.71.0",
                        "installed_at": "2025-01-01",
                    }
                },
            },
            sort_keys=False,
        )
    )
    (project_path / "quickscale.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myproject",
                    "package": "myproject",
                    "theme": "showcase_react",
                },
                "modules": {
                    "auth": {"registration_enabled": True},
                },
                "docker": {
                    "start": False,
                    "build": False,
                    "create_superuser": False,
                },
            },
            sort_keys=False,
        )
    )


def _write_apply_recovery_state(project_path: Path, module_names: list[str]) -> None:
    quickscale_dir = project_path / ".quickscale"
    quickscale_dir.mkdir(exist_ok=True)
    (quickscale_dir / "apply-recovery.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myproject",
                    "package": "myproject",
                    "theme": "showcase_react",
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-02T00:00:00",
                },
                "modules": {
                    module_name: {
                        "version": "0.71.0",
                        "commit_sha": "abc123",
                        "embedded_at": "2025-01-01T00:00:00",
                        "options": {},
                    }
                    for module_name in module_names
                },
                "git_index_checkpoint": "deadbeefcafebabedeadbeefcafebabedeadbeef",
            },
            sort_keys=False,
        )
    )


def _snapshot_path(path: Path) -> dict[str, tuple[str, bytes | None]]:
    """Capture exact file bytes and entry types below a path."""
    if not path.exists():
        return {}

    entries = [path, *sorted(path.rglob("*"))] if path.is_dir() else [path]
    snapshot: dict[str, tuple[str, bytes | None]] = {}
    for entry in entries:
        relative = "." if entry == path else entry.relative_to(path).as_posix()
        if entry.is_dir():
            snapshot[relative] = ("directory", None)
        else:
            snapshot[relative] = ("file", entry.read_bytes())
    return snapshot


def _write_managed_regions(project_path: Path) -> None:
    """Seed one stale module region in each user-owned root file."""
    (project_path / "Makefile").write_text(
        ".DEFAULT_GOAL := help\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := stale-target\n"
        "# End QuickScale module make targets\n"
    )
    ci_path = project_path / ".github" / "workflows" / "ci.yml"
    ci_path.parent.mkdir(parents=True)
    ci_path.write_text(
        "jobs:\n  test:\n    steps:\n"
        "    # QuickScale module CI steps (managed)\n"
        "    - name: stale\n"
        "      run: true\n"
        "    # End QuickScale module CI steps\n"
    )
    (project_path / "docker-compose.yml").write_text(
        "services:\n  backend:\n    environment:\n"
        "      # QuickScale module environment (managed)\n"
        "      - STALE_KEY=${STALE_KEY:-}\n"
        "      # End QuickScale module environment\n"
    )


def test_remove_help_states_the_retained_data_contract() -> None:
    result = CliRunner().invoke(remove, ["--help"], catch_exceptions=False)

    assert result.exit_code == 0
    normalized = " ".join(result.output.split())
    assert "--keep-data" in normalized
    assert "Hide the retained-data guidance" in normalized
    assert "never runs reverse migrations or drops tables" in normalized
    assert "tables, their rows and the module's migration records remain" in normalized
    assert "if the module has Django migrations" in normalized
    assert "run reverse migrations BEFORE removal" in normalized
    assert "inspect the full plan with --plan" in normalized
    assert "confirm the target database and affected apps" in normalized
    assert "take a backup" in normalized
    assert "only hides this retained-data guidance" in normalized


class TestRemoveHelpers:
    def test_module_tree_move_is_recorded_and_reversible(self, tmp_path: Path) -> None:
        """The module tree moves into the store and compensates back."""
        _write_valid_remove_project(tmp_path)
        record = _remove_recovery.begin(
            tmp_path,
            module="auth",
            project_package="myproject",
            targets=[("module-dir", "modules/auth", "move")],
        )

        record = _remove_recovery.move_module_tree(tmp_path, record, "modules/auth")

        assert not (tmp_path / "modules" / "auth").exists()
        assert record.outputs["modules/auth"] == ("absent",)
        _remove_recovery.compensate(tmp_path, record, strict=False)
        assert (tmp_path / "modules" / "auth" / "models.py").read_text() == "# auth\n"

    def test_check_module_exists(self, tmp_path: Path) -> None:
        _write_valid_remove_project(tmp_path)

        state_manager = StateManager(tmp_path)
        in_state, in_fs, state = _check_module_exists(tmp_path, "auth", state_manager)

        assert in_state is True
        assert in_fs is True
        assert state is not None

    @patch("quickscale_cli.commands.remove_command.regenerate_managed_wiring")
    def test_regenerate_uses_remaining_modules_and_package(
        self,
        mock_regenerate,
        tmp_path: Path,
    ) -> None:
        mock_regenerate.return_value = (True, "ok")

        success, message = _regenerate_managed_wiring_after_removal(
            tmp_path,
            ["blog"],
            "myproject",
        )

        assert success is True
        assert "Regenerated" in message
        mock_regenerate.assert_called_once_with(
            tmp_path,
            module_names=["blog"],
            project_package="myproject",
        )

    @patch("quickscale_cli.commands.remove_command.regenerate_managed_wiring")
    def test_regenerate_handles_adapter_failure(
        self,
        mock_regenerate,
        tmp_path: Path,
    ) -> None:
        """_regenerate_managed_wiring_after_removal returns (False, message)
        when regenerate_managed_wiring returns a managed-adapter failure."""
        mock_regenerate.return_value = (
            False,
            "Managed adapter for 'billing' not importable: "
            "quickscale_modules_billing.adapter could not be loaded",
        )

        success, message = _regenerate_managed_wiring_after_removal(
            tmp_path,
            ["billing"],
            "myproject",
        )

        assert success is False
        assert "Failed to regenerate managed wiring files" in message
        assert "billing" in message
        assert "not importable" in message


class TestRemoveTransactionalFailures:
    def test_preflight_abort_on_malformed_quickscale(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _write_valid_remove_project(tmp_path)
        (tmp_path / "quickscale.yml").write_text('version: "1"\nproject: [\n')

        monkeypatch.chdir(tmp_path)
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        # Preflight now catches malformed YAML before load attempt,
        # so the error message may be from preflight or from loader.
        assert (
            "Failed to load quickscale.yml" in result.output
            or "Theme validation" in result.output
            or "contains invalid YAML" in result.output
        )
        # No mutation occurred (preflight runs before any load/mutation).
        assert (tmp_path / "modules" / "auth").exists()

    def test_preflight_abort_on_malformed_state(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _write_valid_remove_project(tmp_path)
        (tmp_path / ".quickscale" / "state.yml").write_text("project: [\n")

        monkeypatch.chdir(tmp_path)
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        # Preflight now catches malformed YAML before load attempt.
        assert (
            "Failed to load .quickscale/state.yml" in result.output
            or "Theme validation" in result.output
            or "contains invalid YAML" in result.output
        )
        # No mutation occurred (preflight runs before any load/mutation).
        assert (tmp_path / "modules" / "auth").exists()

    def test_regeneration_failure_rolls_back_all_mutations(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _write_valid_remove_project(tmp_path)
        (tmp_path / "pyproject.toml").write_text('[tool.poetry]\nname = "myproject"\n')

        package_dir = tmp_path / "myproject"
        original_settings = (package_dir / "settings" / "modules.py").read_text()
        original_publish = _remove_recovery_publish.publish_file
        faulted: list[str] = []

        def _fail_during_live_publication(
            project_path: Path,
            record: _remove_recovery.RemovalRecord,
            relative: str,
            source: Path,
        ) -> _remove_recovery.RemovalRecord:
            if relative == "myproject/settings/modules.py":
                faulted.append(relative)
                (project_path / relative).write_text("BROKEN_SETTINGS\n")
                raise RuntimeError("boom")
            return original_publish(project_path, record, relative, source)

        monkeypatch.chdir(tmp_path)
        with patch.object(
            _remove_recovery_publish,
            "publish_file",
            side_effect=_fail_during_live_publication,
        ):
            result = CliRunner().invoke(
                remove,
                ["auth", "--force"],
                catch_exceptions=False,
            )

        assert result.exit_code != 0
        assert "Remove failed" in result.output
        assert "removed successfully" not in result.output.lower()
        assert faulted == ["myproject/settings/modules.py"]
        assert (tmp_path / "modules" / "auth").exists()
        assert (
            package_dir / "settings" / "modules.py"
        ).read_text() == original_settings
        config = yaml.safe_load((tmp_path / "quickscale.yml").read_text())
        assert "auth" in config.get("modules", {})
        state = yaml.safe_load((tmp_path / ".quickscale" / "state.yml").read_text())
        assert "auth" in state.get("modules", {})

    def test_post_save_flush_failure_rolls_back_byte_for_byte(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A post-save consolidated-state failure restores every mutation."""
        _write_valid_remove_project(tmp_path)
        _write_managed_regions(tmp_path)

        package_dir = tmp_path / "myproject"
        snapshot_paths = {
            "module": tmp_path / "modules" / "auth",
            "makefile": tmp_path / "Makefile",
            "ci": tmp_path / ".github" / "workflows" / "ci.yml",
            "compose": tmp_path / "docker-compose.yml",
            "quickscale": tmp_path / "quickscale.yml",
            "state": tmp_path / ".quickscale" / "state.yml",
            "managed_settings": package_dir / "settings" / "modules.py",
            "managed_urls": package_dir / "urls_modules.py",
            "managed_package": package_dir / "quickscale_managed",
        }
        snapshots = {
            name: _snapshot_path(path) for name, path in snapshot_paths.items()
        }

        monkeypatch.chdir(tmp_path)
        with patch.object(
            StateManager,
            "flush_empty_consolidated_sections",
            side_effect=StateError("post-save flush failed"),
        ):
            result = CliRunner().invoke(
                remove,
                ["auth", "--force"],
                catch_exceptions=False,
            )

        assert result.exit_code != 0
        assert "Remove failed" in result.output
        assert "post-save flush failed" in result.output
        for name, path in snapshot_paths.items():
            assert _snapshot_path(path) == snapshots[name], name


class TestRemoveCommandIntegration:
    def test_remove_refuses_a_pending_apply_recovery_ledger(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A pending apply owns the project; remove keeps its ledger untouched."""
        _write_valid_remove_project(tmp_path)
        _write_apply_recovery_state(tmp_path, ["auth", "blog"])
        recovery_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        original = recovery_path.read_text()

        monkeypatch.chdir(tmp_path)
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        assert "interrupted apply is pending" in result.output.lower()
        assert recovery_path.read_text() == original
        assert (tmp_path / "modules" / "auth").exists()

    def test_remove_does_not_materialize_future_desired_modules_during_regeneration(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _write_valid_remove_project(tmp_path)

        config_path = tmp_path / "quickscale.yml"
        config = yaml.safe_load(config_path.read_text())
        config["modules"]["blog"] = {}
        config_path.write_text(yaml.safe_dump(config, sort_keys=False))

        recorded_call: dict[str, object] = {}

        def _record_regeneration(
            project_path: Path,
            *,
            module_names: list[str],
            project_package: str,
        ) -> tuple[bool, str]:
            recorded_call["project_path"] = project_path
            recorded_call["module_names"] = module_names
            recorded_call["project_package"] = project_package
            return True, "ok"

        monkeypatch.chdir(tmp_path)
        with patch(
            "quickscale_cli.commands.remove_command.regenerate_managed_wiring",
            side_effect=_record_regeneration,
        ):
            result = CliRunner().invoke(
                remove,
                ["auth", "--force"],
                catch_exceptions=False,
            )

        assert result.exit_code == 0
        assert recorded_call["module_names"] == []
        assert recorded_call["project_package"] == "myproject"
        # Regeneration runs on the isolated copy, never on the live tree.
        assert recorded_call["project_path"] != tmp_path

        updated_config = yaml.safe_load(config_path.read_text())
        assert list(updated_config.get("modules", {}).keys()) == ["blog"]

        updated_state = yaml.safe_load(
            (tmp_path / ".quickscale" / "state.yml").read_text()
        )
        assert updated_state.get("modules", {}) == {}

    def test_remove_with_keep_data_success(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _write_valid_remove_project(tmp_path)

        monkeypatch.chdir(tmp_path)
        result = CliRunner().invoke(
            remove,
            ["auth", "--force", "--keep-data"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        assert "removed successfully" in result.output.lower()
        assert "database warning" not in result.output.lower()
        assert "quickscale_auth" not in result.output
        assert "3. The auth tables" not in result.output

    def test_remove_reports_the_retained_tables_and_reverse_target(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _write_valid_remove_project(tmp_path)

        monkeypatch.chdir(tmp_path)
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        normalized = " ".join(result.output.split())
        assert "does NOT remove database tables" in normalized
        assert "tables, their rows and its migration records remain" in normalized
        assert "Removal never runs reverse migrations" in normalized
        assert "If this module has Django migrations" in normalized
        assert "BEFORE confirming this removal" in normalized
        assert "while those files are still installed" in normalized
        assert "appending --plan to the command" in normalized
        assert "confirm its target database and every affected app" in normalized
        assert "depend on it" in normalized
        assert "take a backup" in normalized
        assert "migrate quickscale_auth zero" in normalized
        assert "3. The auth tables" in normalized
        assert "re-embed compatible module code" in normalized

    def test_remove_cancelled(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _write_valid_remove_project(tmp_path)

        monkeypatch.chdir(tmp_path)
        result = CliRunner().invoke(
            remove,
            ["auth"],
            input="n\n",
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        assert "cancelled" in result.output.lower()

    def test_remove_refuses_a_pending_ledger_with_a_git_index_checkpoint(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The checkpoint bytes survive the refusal unchanged."""
        _CHECKPOINT = "aabbccddeeff00112233445566778899aabbccdd"
        _write_valid_remove_project(tmp_path)
        _write_apply_recovery_state(tmp_path, ["auth", "blog"])
        recovery_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        recovery_data = yaml.safe_load(recovery_path.read_text())
        recovery_data["git_index_checkpoint"] = _CHECKPOINT
        recovery_path.write_text(yaml.safe_dump(recovery_data, sort_keys=False))
        original = recovery_path.read_text()

        monkeypatch.chdir(tmp_path)
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        assert "interrupted apply is pending" in result.output.lower()
        assert recovery_path.read_text() == original
        assert yaml.safe_load(original)["git_index_checkpoint"] == _CHECKPOINT
        assert (tmp_path / "modules" / "auth").exists()

    def test_remove_refuses_a_pending_ledger_with_a_resume_checkpoint(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The resume pointer stays byte-identical on the refusal path."""
        _write_valid_remove_project(tmp_path)
        recovery_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        recovery_path.write_text(
            yaml.safe_dump(
                {
                    "version": "1",
                    "project": {
                        "slug": "myproject",
                        "package": "myproject",
                        "theme": "showcase_react",
                        "created_at": "2025-01-01T00:00:00",
                        "last_applied": "2025-01-02T00:00:00",
                    },
                    "modules": {
                        "auth": {
                            "version": "0.71.0",
                            "commit_sha": "abc123",
                            "embedded_at": "2025-01-01T00:00:00",
                            "options": {},
                        },
                        "blog": {
                            "version": "0.71.0",
                            "commit_sha": "def456",
                            "embedded_at": "2025-01-01T00:00:00",
                            "options": {},
                        },
                    },
                    "resume_checkpoint": {
                        "resume_step_id": "module embedding",
                        "suspend_after_step_id": "post-embed state snapshot",
                        "checkpoint_tree_id": "deadbeefcafebabedeadbeefcafebabedeadbeef",
                    },
                    "git_index_checkpoint": "deadbeefcafebabedeadbeefcafebabedeadbeef",
                },
                sort_keys=False,
            )
        )

        original = recovery_path.read_text()

        monkeypatch.chdir(tmp_path)
        result = CliRunner().invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        assert "interrupted apply is pending" in result.output.lower()
        assert recovery_path.read_text() == original
        rc = yaml.safe_load(original)["resume_checkpoint"]
        assert rc["resume_step_id"] == "module embedding"
        assert rc["suspend_after_step_id"] == "post-embed state snapshot"
        assert (tmp_path / "modules" / "auth").exists()
