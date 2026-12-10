"""The manifest loader accepts the declaration-only extension-surface section."""

from __future__ import annotations

from pathlib import Path

from quickscale_core.manifest.loader import load_manifest, load_manifest_from_path


def test_extension_surfaces_loads() -> None:
    """A manifest declaring extension surfaces still loads."""
    yaml_content = (
        "name: demo\n"
        "version: '1.0.0'\n"
        "extension_surfaces:\n"
        "  - settings\n"
        "  - templates\n"
    )
    manifest = load_manifest(yaml_content, "demo")
    assert manifest.name == "demo"


def test_every_shipped_manifest_loads() -> None:
    """Every shipped manifest passes the closed-world top-level key check."""
    repo_root = Path(__file__).resolve().parents[2]
    manifests = sorted((repo_root / "quickscale_modules").glob("*/module.yml"))
    assert manifests
    for manifest_path in manifests:
        manifest = load_manifest_from_path(manifest_path)
        assert manifest.name == manifest_path.parent.name
