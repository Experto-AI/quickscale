"""Project context and manifest loading for the check command.

Implementation detail of :mod:`quickscale_cli.commands.check_command`;
that module owns the public command surface and resolves collaborators
through the sibling module that defines them.
"""

from __future__ import annotations

from pathlib import Path

from quickscale_core.contracts.module_discovery import (
    ModulePresenceState,
    discover_module_presence,
)
from quickscale_core.manifest import ModuleManifest
from quickscale_core.manifest.loader import ManifestError, get_manifest_for_module


def _detect_project_root() -> Path | None:
    """Return the current directory when it carries a project marker.

    A generated project has ``quickscale.yml``, ``.quickscale/state.yml``, or
    both; other commands use the same current-directory-only detection.
    """
    cwd = Path.cwd()
    config_path = cwd / "quickscale.yml"
    state_path = cwd / ".quickscale" / "state.yml"
    if config_path.exists() or state_path.exists():
        return cwd
    return None


def _load_installed_manifests(project_path: Path) -> dict[str, ModuleManifest]:
    """Load every embedded module manifest under ``modules/``.

    A directory without ``module.yml`` is an incomplete installed module, so
    it fails the check instead of being silently skipped.  The embedded copies
    are historical, so they are read with the vintage-id requirement relaxed,
    exactly as ``status`` reads them.
    """
    modules_dir = project_path / "modules"
    if not modules_dir.is_dir():
        return {}

    presence = discover_module_presence(base_path=modules_dir)
    visible = [record for record in presence if not record.name.startswith(".")]
    incomplete = [
        record.name
        for record in visible
        if record.state is ModulePresenceState.INCOMPLETE
    ]
    if incomplete:
        names = ", ".join(f"'{name}'" for name in incomplete)
        raise ManifestError(f"module directory without module.yml: {names}")

    manifests: dict[str, ModuleManifest] = {}
    for record in visible:
        if record.state is not ModulePresenceState.ACTIVE:
            continue
        manifest = get_manifest_for_module(project_path, record.name, strict=True)
        if manifest is not None:
            manifests[record.name] = manifest
    return manifests
