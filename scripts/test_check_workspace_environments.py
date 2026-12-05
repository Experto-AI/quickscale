"""Tests for the roster-derived root-only Poetry environment check."""

from __future__ import annotations

import json
from pathlib import Path

import check_workspace_environments as environment_check
import pytest
import workspace_packages as roster


def _fixture_entry(
    name: str = "quickscale_fixture",
    *,
    excluded_from: dict[str, str] | None = None,
) -> dict:
    return {
        "name": name,
        "distribution": name.replace("_", "-"),
        "release_order": None,
        "section": name.removeprefix("quickscale_"),
        "source": f"{name}/src",
        "tests": None,
        "version_file": None,
        "version_style": None,
        "excluded_from": excluded_from or {},
    }


def _fixture_packages(tmp_path: Path, *, excluded_from: dict[str, str] | None = None):
    registry = tmp_path / "fixture-registry.json"
    registry.write_text(
        json.dumps({"packages": {"roots": [_fixture_entry(excluded_from=excluded_from)]}}),
        encoding="utf-8",
    )
    return roster.load_packages(registry)


def _write_control(directory: Path, *, create: bool = False) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "poetry.toml").write_text(
        f"[virtualenvs]\ncreate = {str(create).lower()}\n", encoding="utf-8"
    )


def test_root_venv_is_allowed_and_nested_member_venv_is_reported(tmp_path: Path) -> None:
    """The repository root environment is expected; a member environment is stale."""
    (tmp_path / ".venv").mkdir()
    (tmp_path / "quickscale_core" / "src").mkdir(parents=True)
    _write_control(tmp_path / "quickscale_core")
    (tmp_path / "quickscale_core" / ".venv").mkdir()

    assert environment_check.nested_environment_paths(tmp_path) == (
        tmp_path / "quickscale_core" / ".venv",
    )


def test_named_environment_exception_is_honored(tmp_path: Path) -> None:
    """The independently built devtools package keeps its isolation exception."""
    (tmp_path / "quickscale_devtools" / ".venv").mkdir(parents=True)
    (tmp_path / "quickscale_devtools" / "src").mkdir()
    packages = roster.load_packages()

    assert "quickscale_devtools" not in roster.environment_roots(packages)
    assert environment_check.nested_environment_paths(tmp_path, packages) == ()
    missing = environment_check.missing_environment_controls(tmp_path, packages)
    assert all(path.parent.name != "quickscale_devtools" for path in missing)


def test_newly_registered_member_is_scanned_and_needs_the_control(tmp_path: Path) -> None:
    """A package added to the roster reaches both halves of the environment check."""
    packages = _fixture_packages(tmp_path)
    (tmp_path / "quickscale_fixture" / "src").mkdir(parents=True)
    (tmp_path / "quickscale_fixture" / ".venv").mkdir()

    assert environment_check.nested_environment_paths(tmp_path, packages) == (
        tmp_path / "quickscale_fixture" / ".venv",
    )
    assert environment_check.missing_environment_controls(tmp_path, packages) == (
        tmp_path / "quickscale_fixture" / "poetry.toml",
    )

    _write_control(tmp_path / "quickscale_fixture")
    assert environment_check.missing_environment_controls(tmp_path, packages) == ()


def test_named_exception_skips_both_scan_and_control(tmp_path: Path) -> None:
    """An eligible package can carry a named, owned environment exception."""
    packages = _fixture_packages(
        tmp_path,
        excluded_from={"environment": "fixture isolation (owner: test)"},
    )
    (tmp_path / "quickscale_fixture" / ".venv").mkdir(parents=True)

    assert environment_check.nested_environment_paths(tmp_path, packages) == ()
    assert environment_check.missing_environment_controls(tmp_path, packages) == ()


def test_embedded_module_workspace_is_scanned(tmp_path: Path) -> None:
    """Module packages are not roster entries but still share the root environment."""
    (tmp_path / "quickscale_modules" / "auth" / ".venv").mkdir(parents=True)

    assert environment_check.nested_environment_paths(tmp_path, ()) == (
        tmp_path / "quickscale_modules" / "auth" / ".venv",
    )


def test_module_member_needs_the_root_only_control(tmp_path: Path) -> None:
    """A module manifest without the root-only Poetry control is reported."""
    module = tmp_path / "quickscale_modules" / "auth"
    (module / "src").mkdir(parents=True)
    (module / "pyproject.toml").write_text("[project]\nname = 'auth'\n", encoding="utf-8")

    assert environment_check.missing_environment_controls(tmp_path, ()) == (module / "poetry.toml",)

    _write_control(module)
    assert environment_check.missing_environment_controls(tmp_path, ()) == ()

    _write_control(module, create=True)
    assert environment_check.missing_environment_controls(tmp_path, ()) == (module / "poetry.toml",)


def test_clean_removes_only_reported_nested_environments(tmp_path: Path) -> None:
    """Cleanup deletes nested member environments and leaves the root and exceptions."""
    registry = tmp_path / "fixture-registry.json"
    registry.write_text(json.dumps({"packages": {"roots": [_fixture_entry()]}}), encoding="utf-8")
    root = tmp_path / "workspace"
    (root / ".venv").mkdir(parents=True)
    (root / "quickscale_fixture" / "src").mkdir(parents=True)
    _write_control(root / "quickscale_fixture")
    (root / "quickscale_fixture" / ".venv").mkdir()

    exit_code = environment_check.main(
        ["--root", str(root), "--registry", str(registry), "--clean"]
    )

    assert exit_code == 0
    assert (root / ".venv").is_dir()
    assert not (root / "quickscale_fixture" / ".venv").exists()


def test_clean_never_follows_a_symlinked_parent_to_the_root_venv(tmp_path: Path) -> None:
    """A symlink back to the checkout cannot turn the root environment into a candidate."""
    registry = tmp_path / "fixture-registry.json"
    registry.write_text(json.dumps({"packages": {"roots": [_fixture_entry()]}}), encoding="utf-8")
    root = tmp_path / "workspace"
    (root / ".venv").mkdir(parents=True)
    fixture = root / "quickscale_fixture"
    (fixture / "src").mkdir(parents=True)
    _write_control(fixture)
    external = tmp_path / "external"
    (external / ".venv").mkdir(parents=True)
    (fixture / "alias").symlink_to(root, target_is_directory=True)
    (fixture / "real" / ".venv").mkdir(parents=True)
    packages = roster.load_packages(registry)

    assert environment_check.nested_environment_paths(root, packages) == (
        fixture / "real" / ".venv",
    )
    exit_code = environment_check.main(
        ["--root", str(root), "--registry", str(registry), "--clean"]
    )

    assert exit_code == 0
    assert (root / ".venv").is_dir()
    assert (external / ".venv").is_dir()
    assert (fixture / "alias").is_symlink()
    assert not (fixture / "real" / ".venv").exists()


def test_unsafe_member_source_cannot_delete_the_root_venv(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A malformed source cannot turn the checkout root into a cleanup candidate."""
    fixture = _fixture_entry()
    malformed = dict(
        fixture,
        name="quickscale_bad",
        distribution="quickscale-bad",
        section="bad",
        source="./quickscale_bad/src",
    )
    valid = dict(
        fixture,
        name="quickscale_good",
        distribution="quickscale-good",
        section="good",
        source="quickscale_good/src",
    )
    registry = tmp_path / "fixture-registry.json"
    registry.write_text(json.dumps({"packages": {"roots": [malformed, valid]}}))
    root = tmp_path / "workspace"
    (root / ".venv").mkdir(parents=True)
    (root / "quickscale_bad" / "src").mkdir(parents=True)
    (root / "quickscale_bad" / ".venv").mkdir()
    (root / "quickscale_good" / "src").mkdir(parents=True)
    _write_control(root / "quickscale_good")
    (root / "quickscale_good" / ".venv").mkdir()

    exit_code = environment_check.main(
        ["--root", str(root), "--registry", str(registry), "--clean"]
    )

    assert exit_code == 1
    assert (root / ".venv").is_dir()
    assert (root / "quickscale_bad" / ".venv").is_dir()
    assert not (root / "quickscale_good" / ".venv").exists()
    assert "unsafe workspace source" in capsys.readouterr().err


def test_real_roster_members_keep_the_root_only_control() -> None:
    """Every eligible member in the shipped roster disables local venv creation."""
    assert environment_check.missing_environment_controls(roster.ROOT) == ()
