"""The server-side module inventory for generated Django pages.

The retired React shell read a client-side seam (``window.__QUICKSCALE__``)
to learn which modules were installed and where they lived.  With every page
rendered by Django, that information is ordinary request context: the theme's
dashboard and settings pages, and the browser checks, read a server-rendered
module list instead of a generated client bundle.

This module owns the shipped inventory, each module's manifest-declared
enabled setting, and the enabled-flag resolution.  It stays importable
without Django: resolution reads a settings-like object, so tests and the
CLI's generation path never need a Django process.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from quickscale_core.contracts.module_catalog import MODULE_CATALOG
from quickscale_core.contracts.module_discovery import (
    get_bundled_manifests_path,
    resolve_manifest_base_path,
)
from quickscale_core.manifest.loader import load_manifest_from_path
from quickscale_core.manifest.schema import ModuleManifest

__all__ = [
    "SeamModule",
    "module_enabled_setting",
    "seam_module_flags",
    "seam_modules",
]


@dataclass(frozen=True)
class SeamModule:
    """One shipped module as the server-rendered module list reports it."""

    name: str
    app_label: str
    enabled_setting: str


#: ``orgs`` carries no module flag: the organization module is part of the
#: deployment mode rather than a user-facing module card.
_NON_SEAM_MODULES = frozenset({"orgs"})


@lru_cache(maxsize=None)
def module_enabled_setting(module_name: str) -> str:
    """Return the manifest-declared enabled setting name for *module_name*.

    The module's manifest is the one home of its setting names, so a rename
    needs no second edit here and a not-yet-renamed module keeps its current
    spelling.  Loading is cached because the module list resolves the shipped
    set on every request.  A module without a declared enabled option is a
    manifest defect and fails hard with ``KeyError`` instead of inventing a
    name.
    """
    manifest = _load_contract_manifest(module_name)
    return manifest.get_django_settings_mapping()["enabled"]


def seam_modules() -> tuple[SeamModule, ...]:
    """Return every shipped module the pages report, in inventory order.

    The set comes from core's declared release inventory, which its
    consistency test keeps equal to ``quickscale_modules/*/module.yml``
    discovery.
    """
    return tuple(
        SeamModule(
            name=entry.name,
            app_label=f"quickscale_modules_{entry.name}",
            enabled_setting=module_enabled_setting(entry.name),
        )
        for entry in MODULE_CATALOG
        if entry.name not in _NON_SEAM_MODULES
    )


def seam_module_flags(settings_obj: Any) -> dict[str, bool]:
    """Resolve the enabled module flags against *settings_obj*.

    Each flag is ``true`` only while the module is installed and its enabled
    setting is truthy; a module that is not installed is ``false``, and a
    module whose enabled setting is absent is ``false`` too.
    """
    installed_apps = getattr(settings_obj, "INSTALLED_APPS", ())
    return {
        module.name: module.app_label in installed_apps
        and bool(getattr(settings_obj, module.enabled_setting, False))
        for module in seam_modules()
    }


def _load_contract_manifest(module_name: str) -> ModuleManifest:
    """Load one module's manifest for the server-rendered module list.

    The active manifest base is read first, so ``apply``/``update``/``remove``
    in a generated project use the installed module's own declaration, and
    generation in the maintainer workspace uses the source manifest.  A
    module the project does not install has no manifest under an embedded
    module base, so it falls back to the release's bundled snapshot.
    """
    base = resolve_manifest_base_path()
    candidate = base / module_name / "module.yml"
    if not candidate.is_file():
        if (base / module_name).exists():
            # A module directory without a manifest is a broken installation;
            # load_manifest_from_path fails hard instead of masking it.
            return load_manifest_from_path(candidate)
        candidate = get_bundled_manifests_path() / module_name / "module.yml"
    return load_manifest_from_path(candidate)
