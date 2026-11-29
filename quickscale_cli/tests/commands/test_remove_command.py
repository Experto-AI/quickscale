"""Tests for remove command."""

from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from quickscale_cli.commands.remove_command import remove


def _write_project_with_auth(project_path: Path) -> None:
    modules_dir = project_path / "modules" / "auth"
    modules_dir.mkdir(parents=True)
    (modules_dir / "__init__.py").write_text("")
    (modules_dir / "models.py").write_text("# Models\n")

    (project_path / ".dockerignore").write_text(".quickscale/remove-recovery/\n")
    package_dir = project_path / "myproject"
    (package_dir / "settings").mkdir(parents=True)
    (package_dir / "__init__.py").write_text("")
    (package_dir / "settings" / "__init__.py").write_text("")
    (package_dir / "settings" / "modules.py").write_text(
        "PREVIOUS_SETTINGS = ['auth']\n"
    )
    (package_dir / "urls_modules.py").write_text("MODULE_URLPATTERNS = ['auth']\n")
    managed_dir = package_dir / "quickscale_managed"
    managed_dir.mkdir()
    (managed_dir / "__init__.py").write_text("# managed\n")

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
                    "created_at": "2024-01-01T00:00:00",
                    "last_applied": "2024-01-01T00:00:00",
                },
                "modules": {
                    "auth": {
                        "version": "0.71.0",
                        "commit_sha": "abc123",
                        "embedded_at": "2024-01-01T00:00:00",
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
                        "installed_at": "2024-01-01",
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


def _write_project_with_modules(
    project_path: Path, module_names: tuple[str, ...]
) -> None:
    """Write a generated-project layout embedding *module_names* with real manifests."""
    modules_root = Path(__file__).resolve().parents[3] / "quickscale_modules"
    for name in module_names:
        module_dir = project_path / "modules" / name
        module_dir.mkdir(parents=True)
        (module_dir / "__init__.py").write_text("")
        (module_dir / "module.yml").write_text(
            (modules_root / name / "module.yml").read_text()
        )

    (project_path / ".dockerignore").write_text(".quickscale/remove-recovery/\n")
    package_dir = project_path / "myproject"
    (package_dir / "settings").mkdir(parents=True)
    (package_dir / "__init__.py").write_text("")
    (package_dir / "settings" / "__init__.py").write_text("")
    (package_dir / "settings" / "modules.py").write_text("# managed\n")
    (package_dir / "urls_modules.py").write_text("# managed\n")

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
                    "created_at": "2024-01-01T00:00:00",
                    "last_applied": "2024-01-01T00:00:00",
                },
                "modules": {
                    name: {
                        "version": "0.88.0",
                        "commit_sha": "abc123",
                        "embedded_at": "2024-01-01T00:00:00",
                        "options": {},
                    }
                    for name in module_names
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
                    name: {
                        "prefix": f"modules/{name}",
                        "branch": f"splits/{name}-module",
                        "installed_version": "0.88.0",
                        "installed_at": "2024-01-01",
                    }
                    for name in module_names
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
                "modules": {name: {} for name in module_names},
                "docker": {
                    "start": False,
                    "build": False,
                    "create_superuser": False,
                },
            },
            sort_keys=False,
        )
    )


@pytest.fixture
def cli_runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def project_with_module(tmp_path: Path) -> Path:
    project_path = tmp_path / "myproject"
    project_path.mkdir()
    _write_project_with_auth(project_path)
    return project_path


class TestRemoveCommand:
    def test_remove_help(self, cli_runner: CliRunner) -> None:
        result = cli_runner.invoke(remove, ["--help"])
        assert result.exit_code == 0
        assert "Remove an embedded module" in result.output

    def test_remove_module_no_force(
        self,
        cli_runner: CliRunner,
        project_with_module: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(project_with_module)

        result = cli_runner.invoke(
            remove,
            ["auth"],
            input="n\n",
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        assert "warning" in result.output.lower() or "remove" in result.output.lower()
        assert (project_with_module / "modules" / "auth").exists()

    def test_remove_module_with_force(
        self,
        cli_runner: CliRunner,
        project_with_module: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(project_with_module)

        result = cli_runner.invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        assert not (project_with_module / "modules" / "auth").exists()

        state = yaml.safe_load(
            (project_with_module / ".quickscale" / "state.yml").read_text()
        )
        assert "auth" not in state.get("modules", {})

        config = yaml.safe_load((project_with_module / "quickscale.yml").read_text())
        assert "auth" not in config.get("modules", {})

        # Phase 3: remove no longer writes to legacy config.yml.
        # The legacy config.yml is a read-through compatibility input only.
        legacy_config = yaml.safe_load(
            (project_with_module / ".quickscale" / "config.yml").read_text()
        )
        # Legacy config.yml is no longer mutated by remove; auth remains as-is.
        assert "auth" in legacy_config.get("modules", {})

    def test_remove_refuses_while_an_update_journal_is_pending(
        self,
        cli_runner: CliRunner,
        project_with_module: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A later update resume would restore the pre-removal baseline."""
        journal_path = project_with_module / ".quickscale" / "update-journal.yml"
        journal_path.write_text("version: '1'\nmodules: []\n")
        monkeypatch.chdir(project_with_module)

        result = cli_runner.invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        assert "interrupted module update is pending" in result.output
        assert (project_with_module / "modules" / "auth").exists()
        assert journal_path.exists()

    def test_remove_refuses_a_journal_created_after_its_early_check(
        self,
        cli_runner: CliRunner,
        project_with_module: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The lock-held re-check closes the update/remove race."""
        from quickscale_core.advisory_lock import AdvisoryLock

        journal_path = project_with_module / ".quickscale" / "update-journal.yml"
        real_acquire = AdvisoryLock.acquire

        def acquire_after_journal(lock: AdvisoryLock):
            metadata = real_acquire(lock)
            journal_path.write_text("version: '1'\nmodules: []\n")
            return metadata

        monkeypatch.setattr(AdvisoryLock, "acquire", acquire_after_journal)
        monkeypatch.chdir(project_with_module)

        result = cli_runner.invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        assert "interrupted module update is pending" in result.output
        assert (project_with_module / "modules" / "auth").exists()
        assert not (project_with_module / ".quickscale" / "state.lock").exists()

    def test_remove_refuses_a_module_a_remaining_module_requires(
        self,
        cli_runner: CliRunner,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Rule 39: removal refuses while an installed module requires the target.

        The remaining set (listings, orgs, auth, notifications) is valid only
        with storage, whose shared editor mount listings' admin needs; the
        removal rolls back and names the requirement.
        """
        project_path = tmp_path / "myproject"
        project_path.mkdir()
        _write_project_with_modules(
            project_path, ("auth", "listings", "notifications", "orgs", "storage")
        )
        monkeypatch.chdir(project_path)

        result = cli_runner.invoke(
            remove,
            ["storage", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        assert "'listings' requires 'storage'" in result.output
        state = yaml.safe_load((project_path / ".quickscale" / "state.yml").read_text())
        assert "storage" in state.get("modules", {})
        assert (project_path / "modules" / "storage").exists()

    def test_remove_module_not_found(
        self,
        cli_runner: CliRunner,
        project_with_module: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(project_with_module)

        result = cli_runner.invoke(
            remove,
            ["nonexistent", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        assert "not installed" in result.output.lower()

    @pytest.mark.parametrize(
        "bad_name",
        ["..", "../outside", "/etc", "a/b", ".hidden", "auth/.."],
    )
    def test_remove_rejects_traversal_and_non_slug_names(
        self,
        cli_runner: CliRunner,
        project_with_module: Path,
        monkeypatch: pytest.MonkeyPatch,
        bad_name: str,
    ) -> None:
        """A non-slug name never reaches a path join or rmtree."""
        monkeypatch.chdir(project_with_module)
        sentinel = project_with_module.parent / "outside-sentinel.txt"
        sentinel.write_text("keep")

        result = cli_runner.invoke(
            remove,
            [bad_name, "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code == 2
        assert "Invalid value for MODULE_NAME" in result.output
        assert sentinel.read_text() == "keep"
        assert (project_with_module / "modules" / "auth").exists()

    def test_remove_rejects_module_symlink_escaping_modules_dir(
        self,
        cli_runner: CliRunner,
        project_with_module: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A symlinked module directory may not resolve outside modules/."""
        outside_dir = project_with_module.parent / "outside-module"
        outside_dir.mkdir()
        (outside_dir / "keep.txt").write_text("keep")
        (project_with_module / "modules" / "evil").symlink_to(
            outside_dir,
            target_is_directory=True,
        )
        monkeypatch.chdir(project_with_module)

        result = cli_runner.invoke(
            remove,
            ["evil", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code == 2
        assert "outside the project's modules directory" in result.output
        assert (outside_dir / "keep.txt").read_text() == "keep"

    def test_remove_outside_project(
        self,
        cli_runner: CliRunner,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)

        result = cli_runner.invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        assert "Unable to resolve project identity" in result.output

    def test_remove_records_regenerated_managed_hashes(
        self,
        cli_runner: CliRunner,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A removal refreshes the managed-file hashes, seam declaration included.

        The removal's regeneration creates the theme seam declaration in a
        project that predates it; without a hash record that managed file
        would stay invisible to drift detection, and the regenerated wiring
        files would read as drift instead.
        """
        from quickscale_core.project_state import (
            ProjectStateManager,
            hash_managed_file,
        )
        from quickscale_core.schema.state_schema import StateManager

        project_path = tmp_path / "myproject"
        project_path.mkdir()
        _write_project_with_modules(project_path, ("auth",))
        monkeypatch.chdir(project_path)

        result = cli_runner.invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, result.output
        managed_relative = "frontend/src/quickscaleSources.css"
        state = StateManager(project_path).load()
        assert state is not None
        for relative in (
            "myproject/settings/modules.py",
            "myproject/urls_modules.py",
            managed_relative,
            "frontend/src/quickscaleUi.css",
        ):
            assert relative in state.managed_files
            assert state.managed_files[relative].hash == hash_managed_file(
                project_path / relative
            )
        assert ProjectStateManager(project_path).detect_managed_file_drift() == []

        # A later edit of a regenerated managed file is detected.
        (project_path / managed_relative).write_text("/* edited */\n")
        drift = ProjectStateManager(project_path).detect_managed_file_drift()
        assert any(record.path == managed_relative for record in drift)

    def test_remove_listed_module_keeps_survivor_legacy_tracking(
        self,
        cli_runner: CliRunner,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Removing a state-listed module keeps the survivor's legacy tracking.

        The survivor's branch, prefix, and installed_at live only in the
        legacy config.yml, and the removal's hash refresh materializes the
        consolidated state; the legacy read-through must run before that save,
        or the survivor's update and push tracking is lost.
        """
        from quickscale_core.project_state import ProjectStateManager

        project_path = tmp_path / "myproject"
        project_path.mkdir()
        _write_project_with_modules(project_path, ("auth", "storage"))
        monkeypatch.chdir(project_path)

        result = cli_runner.invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, result.output
        state = ProjectStateManager(project_path).load_state()
        assert state is not None
        assert "auth" not in state.modules
        assert state.modules["storage"].branch == "splits/storage-module"
        assert state.modules["storage"].prefix == "modules/storage"
        assert state.modules["storage"].installed_at == "2024-01-01"

    def test_remove_rejects_filesystem_only_orphan(
        self,
        cli_runner: CliRunner,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A directory absent from applied state is not a removable module."""
        project_path = tmp_path / "myproject"
        project_path.mkdir()
        _write_project_with_modules(project_path, ("storage",))
        orphan_dir = project_path / "modules" / "orphan"
        orphan_dir.mkdir(parents=True)
        (orphan_dir / "__init__.py").write_text("")
        monkeypatch.chdir(project_path)

        result = cli_runner.invoke(
            remove,
            ["orphan", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code != 0
        assert "not installed" in result.output.lower()
        assert orphan_dir.exists()

    def test_remove_preserves_other_legacy_tracking(
        self,
        cli_runner: CliRunner,
        project_with_module: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        legacy_config_path = project_with_module / ".quickscale" / "config.yml"
        legacy_config = yaml.safe_load(legacy_config_path.read_text())
        legacy_config["modules"]["storage"] = {
            "prefix": "modules/storage",
            "branch": "splits/storage-module",
            "installed_version": "0.71.0",
            "installed_at": "2024-01-02",
        }
        legacy_config_path.write_text(yaml.safe_dump(legacy_config, sort_keys=False))

        monkeypatch.chdir(project_with_module)
        result = cli_runner.invoke(
            remove,
            ["auth", "--force"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        # Phase 3: remove no longer writes to legacy config.yml.
        # The legacy config.yml is a read-through compatibility input only.
        updated_legacy_config = yaml.safe_load(legacy_config_path.read_text())
        # Legacy config.yml is no longer mutated by remove; auth remains as-is.
        assert "auth" in updated_legacy_config.get("modules", {})
        assert "storage" in updated_legacy_config.get("modules", {})
