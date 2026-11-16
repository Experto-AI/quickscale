"""Tests for the one workspace-package roster (SA425)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import workspace_packages as roster

from scripts._gate_registry_schema import SchemaValidationError, _validate_registry


def _registry_document() -> dict:
    return json.loads(roster.DEFAULT_REGISTRY.read_text(encoding="utf-8"))


def test_roster_and_generated_include_are_current() -> None:
    """Every workspace package is registered and the Make include is current."""
    assert roster.check_roster() == []


def test_every_gate_covers_the_kit() -> None:
    """The kit root is not silently omitted from a gate."""
    for gate in roster.GATES:
        if gate == "version":
            assert "quickscale_ui" in {package.name for package in roster.version_packages()}
            continue
        assert "quickscale_ui/src" in roster.gate_roots(gate), gate


def test_named_exclusions_remove_only_the_named_gate() -> None:
    """A package excluded from unit stays covered by lint and Bandit."""
    assert "quickscale/src" not in roster.gate_roots("unit")
    assert "quickscale/src" in roster.gate_roots("lint")
    assert "quickscale/src" in roster.gate_roots("bandit")


def test_missing_roster_entry_for_a_workspace_package_fails() -> None:
    """Removing a root without a named exclusion fails the roster check."""
    packages = tuple(p for p in roster.load_packages() if p.name != "quickscale_ui")
    errors = roster.check_roster(
        packages,
        root=roster.ROOT,
        make_include=roster.DEFAULT_MAKE_INCLUDE,
    )
    assert any(
        "quickscale_ui has a pyproject.toml but no packages.roots entry" in error
        for error in errors
    )


def test_unknown_exclusion_gate_fails() -> None:
    """An exclusion may only name a gate a consumer actually reads."""
    document = _registry_document()
    document["packages"]["roots"][0]["excluded_from"]["made-up-gate"] = "reason"
    with pytest.raises(roster.RosterError, match="unknown gate"):
        roster._load_entry(document["packages"]["roots"][0], 0)


def test_versions_are_lockstep_with_the_release() -> None:
    """The repository's package __version__ surfaces match VERSION."""
    version = (roster.ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert roster.check_versions(version) == []


def test_version_check_reports_every_runtime_surface() -> None:
    """Core, CLI and the UI kit all participate in the lockstep assertion."""
    errors = roster.check_versions("0.0.0")
    assert any(error.startswith("quickscale_core:") for error in errors)
    assert any(error.startswith("quickscale_cli:") for error in errors)
    assert any(error.startswith("quickscale_ui:") for error in errors)


def test_version_update_writes_embedded_and_dunder_surfaces(tmp_path: Path) -> None:
    """The update mode owns both version-file shapes."""
    packages = roster.load_packages()
    core = next(package for package in packages if package.name == "quickscale_core")
    ui = next(package for package in packages if package.name == "quickscale_ui")
    core_file = tmp_path / core.version_file
    core_file.parent.mkdir(parents=True)
    core_file.write_text('__version__ = "1.0.0"\n', encoding="utf-8")
    ui_file = tmp_path / ui.version_file
    ui_file.parent.mkdir(parents=True)
    ui_file.write_text('"""UI kit."""\n__version__ = "1.0.0"\n', encoding="utf-8")

    roster.update_versions("2.0.0", (core, ui), root=tmp_path)

    assert '__version__ = "2.0.0"' in core_file.read_text(encoding="utf-8")
    assert "scripts/version_tool.sh" in core_file.read_text(encoding="utf-8")
    assert '__version__ = "2.0.0"' in ui_file.read_text(encoding="utf-8")
    assert '"""UI kit."""' in ui_file.read_text(encoding="utf-8")


def test_schema_accepts_the_registry_roster() -> None:
    """The shipped registry passes the optional packages schema."""
    document = _registry_document()
    assert _validate_registry(document)


def test_schema_rejects_duplicate_section() -> None:
    """Two packages cannot own one Make section."""
    document = _registry_document()
    document["packages"]["roots"][1]["section"] = document["packages"]["roots"][0]["section"]
    with pytest.raises(SchemaValidationError, match="duplicate section"):
        _validate_registry(document)


def test_schema_rejects_a_version_file_without_a_style() -> None:
    """A version surface must name how it is written."""
    document = _registry_document()
    document["packages"]["roots"][1]["version_style"] = None
    with pytest.raises(SchemaValidationError, match="must be one of"):
        _validate_registry(document)
