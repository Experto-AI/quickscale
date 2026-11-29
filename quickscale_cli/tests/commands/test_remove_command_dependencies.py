"""Realistic applied-project regressions for removal dependency cleanup.

The remove transaction must prune only the embedded module's managed path
dependency, refresh ``poetry.lock`` inside the same rollback boundary, and
restore every mutated file when that refresh fails.
"""

from __future__ import annotations

import shutil
import tomllib
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml
from click.testing import CliRunner

import quickscale_cli.commands._module_update_io as _module_update_io
from quickscale_cli.commands.remove_command import remove

_MODULES_ROOT = Path(__file__).resolve().parents[3] / "quickscale_modules"

_BLOG_DEPENDENCY = 'quickscale-module-blog = {path = "./modules/blog", develop = true}'
_STORAGE_DEPENDENCY = (
    'quickscale-module-storage = {path = "./modules/storage", develop = true}'
)
_LOCK_TEXT = (
    '[[package]]\nname = "quickscale-module-blog"\nversion = "0.90.0"\n\n'
    '[[package]]\nname = "quickscale-module-storage"\nversion = "0.90.0"\n'
)


def _write_module(project_path: Path, module_name: str) -> None:
    module_dir = project_path / "modules" / module_name
    module_dir.mkdir(parents=True)
    (module_dir / "__init__.py").write_text("")
    (module_dir / "module.yml").write_text(
        (_MODULES_ROOT / module_name / "module.yml").read_text()
    )
    (module_dir / "pyproject.toml").write_text(
        (_MODULES_ROOT / module_name / "pyproject.toml").read_text()
    )


def _write_project_pyproject(
    project_path: Path,
    dependency_lines: list[str] | None = None,
) -> None:
    lines = [
        "[tool.poetry]",
        'name = "myproject"',
        'version = "0.1.0"',
        "",
        "[tool.poetry.dependencies]",
        'python = "^3.14"',
        'Django = ">=6.0.8,<6.1.0"',
        'quickscale-core = ">=0.90.0,<0.91.0"',
        *(
            dependency_lines
            if dependency_lines is not None
            else [_BLOG_DEPENDENCY, _STORAGE_DEPENDENCY]
        ),
    ]
    (project_path / "pyproject.toml").write_text("\n".join(lines) + "\n")


def _write_applied_project(
    project_path: Path,
    dependency_lines: list[str] | None = None,
    *,
    module_names: tuple[str, ...] = ("blog", "storage"),
    write_pyproject: bool = True,
) -> None:
    """Write a generated-project layout with the requested embedded modules."""
    project_path.mkdir()
    for module_name in module_names:
        _write_module(project_path, module_name)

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
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {
                    name: {
                        "version": "0.90.0",
                        "commit_sha": "abc123",
                        "embedded_at": "2025-01-01T00:00:00",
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
                        "installed_version": "0.90.0",
                        "installed_at": "2025-01-01",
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
            },
            sort_keys=False,
        )
    )
    (project_path / "poetry.lock").write_text(_LOCK_TEXT)
    if write_pyproject:
        _write_project_pyproject(project_path, dependency_lines)


def _poetry_dependencies(project_path: Path) -> dict[str, object]:
    document = tomllib.loads((project_path / "pyproject.toml").read_text())
    return document["tool"]["poetry"]["dependencies"]


def _path_dependencies(project_path: Path) -> dict[str, str]:
    dependencies = _poetry_dependencies(project_path)
    return {
        name: value["path"]
        for name, value in dependencies.items()
        if isinstance(value, dict) and isinstance(value.get("path"), str)
    }


def _tree_snapshot(root: Path) -> dict[str, bytes]:
    return {
        entry.relative_to(root).as_posix(): entry.read_bytes()
        for entry in sorted(root.rglob("*"))
        if entry.is_file()
    }


def test_remove_prunes_only_the_managed_module_dependency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_applied_project(project_path)
    lock_refresh = Mock(return_value=True)
    monkeypatch.setattr(_module_update_io, "_refresh_update_lockfile", lock_refresh)
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["blog", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0, result.output
    dependencies = _poetry_dependencies(project_path)
    assert "quickscale-module-blog" not in dependencies
    assert dependencies["quickscale-module-storage"] == {
        "path": "./modules/storage",
        "develop": True,
    }

    # Every remaining path dependency resolves, so the project can install.
    for relative_path in _path_dependencies(project_path).values():
        assert (project_path / relative_path).exists()

    assert not (project_path / "modules" / "blog").exists()
    assert lock_refresh.call_count == 1
    isolated = lock_refresh.call_args.args[0]
    assert isolated != project_path
    assert isolated.name == "project"


def test_remove_prunes_an_absolute_path_dependency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An absolute declaration of the managed module is still owned."""
    project_path = tmp_path / "myproject"
    _write_applied_project(
        project_path,
        dependency_lines=[
            f'quickscale-module-blog = {{path = "{project_path}/modules/blog", '
            "develop = true}",
            _STORAGE_DEPENDENCY,
        ],
    )
    lock_refresh = Mock(return_value=True)
    monkeypatch.setattr(_module_update_io, "_refresh_update_lockfile", lock_refresh)
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["blog", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0, result.output
    assert "quickscale-module-blog" not in _poetry_dependencies(project_path)
    assert _poetry_dependencies(project_path)["quickscale-module-storage"] == {
        "path": "./modules/storage",
        "develop": True,
    }
    assert lock_refresh.call_count == 1


def test_remove_preserves_a_user_replacement_from_another_location(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    vendor_module = tmp_path / "vendor" / "blog"
    vendor_module.mkdir(parents=True)
    (vendor_module / "pyproject.toml").write_text(
        '[project]\nname = "user-blog-fork"\n'
    )
    _write_applied_project(
        project_path,
        dependency_lines=[
            'quickscale-module-blog = {path = "../vendor/blog", develop = true}',
            _STORAGE_DEPENDENCY,
        ],
    )
    lock_refresh = Mock(return_value=True)
    monkeypatch.setattr(_module_update_io, "_refresh_update_lockfile", lock_refresh)
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["blog", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0, result.output
    assert _poetry_dependencies(project_path)["quickscale-module-blog"] == {
        "path": "../vendor/blog",
        "develop": True,
    }
    lock_refresh.assert_not_called()


def test_remove_preserves_a_user_version_pin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_applied_project(
        project_path,
        dependency_lines=[
            'quickscale-module-blog = "^1.0"',
            _STORAGE_DEPENDENCY,
        ],
    )
    lock_refresh = Mock(return_value=True)
    monkeypatch.setattr(_module_update_io, "_refresh_update_lockfile", lock_refresh)
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["blog", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0, result.output
    assert _poetry_dependencies(project_path)["quickscale-module-blog"] == "^1.0"
    lock_refresh.assert_not_called()


def test_remove_prunes_a_subtable_dependency_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_applied_project(project_path, write_pyproject=False)
    (project_path / "pyproject.toml").write_text(
        "[tool.poetry]\n"
        'name = "myproject"\n'
        'version = "0.1.0"\n'
        "\n"
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        "\n"
        "[tool.poetry.dependencies.quickscale-module-blog]\n"
        'path = "./modules/blog"\n'
        "develop = true\n"
        "\n"
        "[tool.poetry.dependencies.quickscale-module-storage]\n"
        'path = "./modules/storage"\n'
        "develop = true\n"
    )
    lock_refresh = Mock(return_value=True)
    monkeypatch.setattr(_module_update_io, "_refresh_update_lockfile", lock_refresh)
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["blog", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0, result.output
    assert "quickscale-module-blog" not in _poetry_dependencies(project_path)
    assert _path_dependencies(project_path) == {
        "quickscale-module-storage": "./modules/storage"
    }
    assert lock_refresh.call_count == 1
    isolated = lock_refresh.call_args.args[0]
    assert isolated != project_path
    assert isolated.name == "project"


def test_lock_refresh_failure_restores_dependency_bytes_and_module_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_applied_project(project_path)
    snapshots = {
        "pyproject": (project_path / "pyproject.toml").read_bytes(),
        "lock": (project_path / "poetry.lock").read_bytes(),
        "quickscale": (project_path / "quickscale.yml").read_bytes(),
        "state": (project_path / ".quickscale" / "state.yml").read_bytes(),
        "module_tree": _tree_snapshot(project_path / "modules" / "blog"),
    }

    def _fail_after_prune(project_path: Path) -> bool:
        # The dependency is already pruned when the lock is refreshed.
        assert "quickscale-module-blog" not in _poetry_dependencies(project_path)
        return False

    monkeypatch.setattr(
        _module_update_io, "_refresh_update_lockfile", _fail_after_prune
    )
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["blog", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code != 0
    assert "Remove failed" in result.output
    assert "Failed to refresh poetry.lock" in result.output
    assert (project_path / "pyproject.toml").read_bytes() == snapshots["pyproject"]
    assert (project_path / "poetry.lock").read_bytes() == snapshots["lock"]
    assert (project_path / "quickscale.yml").read_bytes() == snapshots["quickscale"]
    assert (project_path / ".quickscale" / "state.yml").read_bytes() == snapshots[
        "state"
    ]
    assert _tree_snapshot(project_path / "modules" / "blog") == snapshots["module_tree"]


def test_lock_refresh_failure_restores_a_seeded_dotenv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_applied_project(
        project_path,
        dependency_lines=[
            _BLOG_DEPENDENCY,
            (
                "quickscale-module-notifications = "
                '{path = "./modules/notifications", develop = true}'
            ),
        ],
        module_names=("blog", "notifications"),
    )
    dotenv_path = project_path / ".env"
    dotenv_path.write_text("DJANGO_SETTINGS_MODULE=myproject.settings.local\n")
    original_dotenv = dotenv_path.read_bytes()
    monkeypatch.setattr(
        _module_update_io, "_refresh_update_lockfile", lambda project_path: False
    )
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["blog", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code != 0
    assert dotenv_path.read_bytes() == original_dotenv


def test_remove_prunes_a_dependency_when_the_module_pyproject_is_unreadable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_applied_project(project_path)
    (project_path / "modules" / "blog" / "pyproject.toml").write_text(
        "[project\nname = 'broken'\n"
    )
    lock_refresh = Mock(return_value=True)
    monkeypatch.setattr(_module_update_io, "_refresh_update_lockfile", lock_refresh)
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["blog", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0, result.output
    assert "quickscale-module-blog" not in _poetry_dependencies(project_path)
    assert lock_refresh.call_count == 1
    isolated = lock_refresh.call_args.args[0]
    assert isolated != project_path
    assert isolated.name == "project"


def test_remove_prunes_a_dependency_for_an_already_deleted_module_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_applied_project(project_path)
    shutil.rmtree(project_path / "modules" / "blog")
    lock_refresh = Mock(return_value=True)
    monkeypatch.setattr(_module_update_io, "_refresh_update_lockfile", lock_refresh)
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["blog", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0, result.output
    assert "quickscale-module-blog" not in _poetry_dependencies(project_path)
    assert lock_refresh.call_count == 1
    isolated = lock_refresh.call_args.args[0]
    assert isolated != project_path
    assert isolated.name == "project"


def test_remove_without_project_pyproject_skips_the_lock_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_path = tmp_path / "myproject"
    _write_applied_project(project_path, write_pyproject=False)
    lock_refresh = Mock(return_value=True)
    monkeypatch.setattr(_module_update_io, "_refresh_update_lockfile", lock_refresh)
    monkeypatch.chdir(project_path)

    result = CliRunner().invoke(
        remove,
        ["blog", "--force"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0, result.output
    assert not (project_path / "modules" / "blog").exists()
    lock_refresh.assert_not_called()
