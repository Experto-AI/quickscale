"""Contract tests for module manifests and configurator defaults."""

from __future__ import annotations

import ast
import importlib
import re
import tomllib
from pathlib import Path

import pytest
import yaml

from quickscale_cli.commands.module_config import (
    MODULE_CONFIGURATOR_REGISTRY,
)
from quickscale_core.contracts.module_catalog import get_discovered_module_entries
from quickscale_core.manifest.entry_point import (
    MANIFEST_ADAPTER_REGISTRY,
    refresh_managed_adapters,
)
from quickscale_core.manifest.loader import load_manifest_from_path
from quickscale_core.runtime.seam import (
    render_seam_declaration,
    seam_modules,
    seam_path_names,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MODULES_ROOT = REPO_ROOT / "quickscale_modules"

# Generator template directory used by the React showcase contract tests.
REACT_TEMPLATES_DIR = (
    REPO_ROOT
    / "quickscale_core"
    / "src"
    / "quickscale_core"
    / "generator"
    / "templates"
    / "themes"
    / "showcase_react"
)

BASE_RUNTIME_DEPENDENCY_NAMES = {"django", "python"}
FIRST_PARTY_MODULE_PACKAGE_PREFIX = "quickscale-module-"
# A manifest dependency lists the bare package name; the Poetry spec lives in
# the module pyproject.toml (SA260).
MANIFEST_DEPENDENCY_NAME_PATTERN = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$"
)
SETTING_NAME_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]*$")
VERSION_EXPORT_PATTERN = re.compile(r'^__version__ = "([^"]+)"$', re.MULTILINE)

# Jinja2 control tags in a .j2 template can contain literal `}` characters (e.g.
# `{% endraw %}`, `{% endif %}`).  The Phase 3 React theme templates wrap
# TypeScript interface bodies in `{% raw %}` / `{% endraw %}` blocks so they
# can host conditional inclusion logic, which means a naive
# `text.split("interface QuickScaleModules {")[1].split("}")[0]` truncates
# the body at the first inner tag's `}` instead of the interface's actual
# closing brace.  Stripping all Jinja2 control tags before the split restores
# the intended behavior: every `}` left in the text is a real language brace.
_JINJA2_CONTROL_TAG_PATTERN = re.compile(r"\{%.*?%\}", re.DOTALL)


def _strip_jinja2_control_tags(template_text: str) -> str:
    """Remove Jinja2 control tags (`{% ... %}`) from a template string."""
    return _JINJA2_CONTROL_TAG_PATTERN.sub("", template_text)


def _manifest_path(module_name: str) -> Path:
    return MODULES_ROOT / module_name / "module.yml"


def _pyproject_path(module_name: str) -> Path:
    return MODULES_ROOT / module_name / "pyproject.toml"


def _package_init_path(module_name: str) -> Path:
    return (
        MODULES_ROOT
        / module_name
        / "src"
        / f"quickscale_modules_{module_name}"
        / "__init__.py"
    )


def _pyproject_data(module_name: str) -> dict[str, object]:
    return tomllib.loads(_pyproject_path(module_name).read_text())


def _manifest_dependency_names(module_name: str) -> set[str]:
    manifest = load_manifest_from_path(_manifest_path(module_name))
    dependency_names: set[str] = set()

    for dependency in manifest.dependencies:
        if isinstance(dependency, dict):
            dependency_spec = dependency.get("dependency_name") or dependency.get(
                "name"
            )
        else:
            dependency_spec = getattr(dependency, "dependency_name", dependency)

        assert isinstance(dependency_spec, str), (
            f"{module_name} manifest dependency must be string-like: {dependency!r}"
        )

        dependency_match = MANIFEST_DEPENDENCY_NAME_PATTERN.match(
            dependency_spec.strip()
        )
        assert dependency_match is not None, (
            f"{module_name} manifest dependency is not a bare package name "
            f"(the spec belongs in pyproject.toml): {dependency_spec}"
        )

        dependency_names.add(dependency_match.group(0).lower())

    return dependency_names


def _runtime_dependency_names(module_name: str) -> set[str]:
    pyproject = _pyproject_data(module_name)
    poetry_dependencies = pyproject["tool"]["poetry"]["dependencies"]
    assert isinstance(poetry_dependencies, dict)

    return {
        dependency_name.lower()
        for dependency_name in poetry_dependencies
        if dependency_name.lower() not in BASE_RUNTIME_DEPENDENCY_NAMES
        and not dependency_name.lower().startswith(FIRST_PARTY_MODULE_PACKAGE_PREFIX)
    }


def _runtime_module_dependency_names(module_name: str) -> set[str]:
    pyproject = _pyproject_data(module_name)
    poetry_dependencies = pyproject["tool"]["poetry"]["dependencies"]
    assert isinstance(poetry_dependencies, dict)

    return {
        dependency_name.lower()
        for dependency_name in poetry_dependencies
        if dependency_name.lower().startswith(FIRST_PARTY_MODULE_PACKAGE_PREFIX)
    }


def _required_module_package_names(module_name: str) -> set[str]:
    manifest = load_manifest_from_path(_manifest_path(module_name))
    package_names: set[str] = set()
    for name in manifest.required_modules:
        package_names.add(f"{FIRST_PARTY_MODULE_PACKAGE_PREFIX}{name}".lower())
    return package_names


def test_ready_modules_have_valid_manifest() -> None:
    """Every catalog-ready module must have a valid module.yml manifest."""
    for entry in get_discovered_module_entries():
        manifest_path = _manifest_path(entry.name)
        assert manifest_path.exists(), f"Missing manifest: {manifest_path}"

        manifest = load_manifest_from_path(manifest_path)
        assert manifest.name == entry.name


def test_configurator_defaults_match_manifest_option_keys() -> None:
    """Configurator default keys must align with manifest option keys."""
    discovered_names = {entry.name for entry in get_discovered_module_entries()}
    configurator_names = set(MODULE_CONFIGURATOR_REGISTRY)

    assert discovered_names - configurator_names == set(), (
        "Every discovered module must have a desired-option "
        f"configurator: missing={sorted(discovered_names - configurator_names)}"
    )
    assert configurator_names - discovered_names == set(), (
        "Configurator registry must not expose modules absent from source "
        f"discovery: extra={sorted(configurator_names - discovered_names)}"
    )

    for module_name in sorted(configurator_names):
        factory = MODULE_CONFIGURATOR_REGISTRY[module_name].get_defaults
        assert factory is not None, f"{module_name} must expose a default factory"
        manifest = load_manifest_from_path(_manifest_path(module_name))
        manifest_keys = set(manifest.get_all_options().keys())
        default_keys = set(factory().keys())

        assert default_keys == manifest_keys, (
            f"Default config keys mismatch for '{module_name}': "
            f"defaults={sorted(default_keys)} manifest={sorted(manifest_keys)}"
        )


def test_module_config_is_desired_configuration_only() -> None:
    """The CLI config module must not regain operational wiring ownership."""
    module_config_path = (
        REPO_ROOT
        / "quickscale_cli"
        / "src"
        / "quickscale_cli"
        / "commands"
        / "module_config.py"
    )
    tree = ast.parse(module_config_path.read_text(), filename=str(module_config_path))

    imported_modules: set[str] = set()
    imported_symbols: set[str] = set()
    definitions: set[str] = set()
    configurator_fields: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported_modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported_modules.add(node.module or "")
            imported_symbols.update(alias.name for alias in node.names)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            definitions.add(node.name)
        elif isinstance(node, (ast.AnnAssign, ast.Assign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            configurator_fields.update(
                target.id for target in targets if isinstance(target, ast.Name)
            )

    assert not any("module_wiring_manager" in module for module in imported_modules)
    assert "ModuleWiringSpec" not in imported_symbols
    assert not {name for name in definitions if name.startswith("apply_")}, (
        "module_config.py must not define apply-time configuration functions"
    )
    assert "apply" not in configurator_fields
    assert (
        not {
            "_is_app_in_installed_apps",
            "_filter_new_apps",
            "_generate_auth_settings_addition",
        }
        & definitions
    )


def test_mutable_options_map_to_valid_django_settings() -> None:
    """Mutable options must declare valid Django setting names."""
    for entry in get_discovered_module_entries():
        manifest = load_manifest_from_path(_manifest_path(entry.name))

        for option_name, option in manifest.mutable_options.items():
            assert option.django_setting, (
                f"Mutable option '{entry.name}.{option_name}' must define django_setting"
            )
            assert SETTING_NAME_PATTERN.match(option.django_setting), (
                f"Invalid django_setting for '{entry.name}.{option_name}': "
                f"{option.django_setting}"
            )


def test_ready_packaged_module_versions_match_manifest_version() -> None:
    """Ready packaged modules must keep manifest, pyproject, and __version__ aligned."""
    for entry in get_discovered_module_entries():
        module_name = entry.name
        manifest = load_manifest_from_path(_manifest_path(module_name))
        pyproject_version = _pyproject_data(module_name)["project"]["version"]
        package_init_path = _package_init_path(module_name)

        version_match = None
        if package_init_path.exists():
            version_match = VERSION_EXPORT_PATTERN.search(package_init_path.read_text())

        assert pyproject_version == manifest.version, (
            f"{module_name} pyproject version should match module.yml: "
            f"pyproject={pyproject_version} manifest={manifest.version}"
        )

        if package_init_path.exists():
            assert version_match is not None, (
                f"{module_name} package should export __version__ in __init__.py"
            )
            assert version_match.group(1) == manifest.version, (
                f"{module_name} __version__ should match module.yml: "
                f"package={version_match.group(1)} manifest={manifest.version}"
            )


def test_ready_packaged_module_dependency_names_match_pyproject_runtime_dependencies() -> (
    None
):
    """Ready packaged modules must keep third-party dependency names aligned."""
    for entry in get_discovered_module_entries():
        module_name = entry.name
        manifest_dependency_names = _manifest_dependency_names(module_name)
        runtime_dependency_names = _runtime_dependency_names(module_name)

        assert manifest_dependency_names == runtime_dependency_names, (
            f"{module_name} manifest dependencies should match pyproject runtime packages: "
            f"manifest={sorted(manifest_dependency_names)} "
            f"pyproject={sorted(runtime_dependency_names)}"
        )


def test_ready_packaged_module_manifests_are_closed_world() -> None:
    """SA260: both list keys are present, bare, and declare quickscale-core."""
    for entry in get_discovered_module_entries():
        module_name = entry.name
        raw = yaml.safe_load(_manifest_path(module_name).read_text())
        assert isinstance(raw, dict)
        assert "required_modules" in raw, (
            f"{module_name} manifest is missing required_modules"
        )
        assert "dependencies" in raw, f"{module_name} manifest is missing dependencies"
        names = _manifest_dependency_names(module_name)
        assert "quickscale-core" in names, (
            f"{module_name} manifest dependencies do not declare quickscale-core"
        )


def test_ready_packaged_module_has_no_sibling_pyproject_dependencies() -> None:
    """No module pyproject.toml should declare sibling `quickscale-module-*` dependencies.

    SA81 removed the seven standalone version-range constraints that could never resolve.
    Sibling module relationships are expressed only via module.yml `required_modules`
    (apply-time wiring) and the root pyproject.toml path deps (runtime installation).
    Module-level pyproject.toml must not carry `quickscale-module-*` in
    `[tool.poetry.dependencies]`.
    """
    violations: list[str] = []
    for entry in get_discovered_module_entries():
        runtime_module_dependencies = _runtime_module_dependency_names(entry.name)
        if runtime_module_dependencies:
            violations.append(f"{entry.name}: {sorted(runtime_module_dependencies)}")
    assert not violations, (
        "Modules must not declare quickscale-module-* in [tool.poetry.dependencies] "
        "(SA81 policy). Remove these declarations from the listed modules' "
        "pyproject.toml:\n" + "\n".join(violations)
    )


def test_storage_cloud_dependencies_are_optional_and_exposed_via_cloud_extra() -> None:
    """Storage should keep cloud packages opt-in for local generated projects."""
    pyproject = _pyproject_data("storage")
    dependencies = pyproject["tool"]["poetry"]["dependencies"]
    extras = pyproject["tool"]["poetry"]["extras"]
    assert isinstance(dependencies, dict)
    assert isinstance(extras, dict)
    django_storages_dependency = dependencies["django-storages"]
    boto3_dependency = dependencies["boto3"]
    assert isinstance(django_storages_dependency, dict)
    assert isinstance(boto3_dependency, dict)

    assert django_storages_dependency["optional"] is True
    assert boto3_dependency["optional"] is True
    assert extras["cloud"] == ["django-storages", "boto3"]


def test_forms_manifest_no_longer_ships_dead_storage_backend_option() -> None:
    """Forms should not expose immutable options that have no runtime effect."""
    manifest = load_manifest_from_path(_manifest_path("forms"))

    assert "storage_backend" not in manifest.get_all_options()


def test_blog_api_rate_limit_default_matches_manifest_contract() -> None:
    """Blog API rate-limit defaults should stay aligned across CLI and manifest."""
    manifest = load_manifest_from_path(_manifest_path("blog"))
    option = manifest.get_all_options()["api_rate_limit"]
    defaults = MODULE_CONFIGURATOR_REGISTRY["blog"].get_defaults()

    assert option.django_setting == "QS_BLOG_API_RATE_LIMIT"
    assert option.default == defaults["api_rate_limit"] == "5/hour"


def test_all_catalog_modules_have_manifest_adapter() -> None:
    """Every selectable catalog module must have a registered manifest adapter.

    Prevents silent omissions like the v0.86.0 billing regression where
    'billing' was missing from the wiring dispatch and every generated
    project quietly had no billing INSTALLED_APPS entry, no billing settings,
    and no billing URL wiring.

    When adding a new module: register a manifest adapter in
    ``MANIFEST_ADAPTER_REGISTRY`` via ``quickscale_core.manifest.entry_point``.
    """
    refresh_managed_adapters()
    unwired = [
        entry.name
        for entry in get_discovered_module_entries()
        if entry.name not in MANIFEST_ADAPTER_REGISTRY
    ]

    assert not unwired, (
        f"Modules missing from MANIFEST_ADAPTER_REGISTRY: {unwired}. "
        "Register a manifest adapter in quickscale_core.manifest.entry_point."
    )


# ---------------------------------------------------------------------------
# React showcase coverage contracts
#
# _REACT_UI_EXCLUDED_MODULES – modules that must NOT appear in
#     window.__QUICKSCALE__.modules (index.html.j2) or the generated
#     QuickScaleModules declaration (frontend/src/quickscaleSeam.d.ts).
# ---------------------------------------------------------------------------

_REACT_UI_EXCLUDED_MODULES: frozenset[str] = frozenset(
    {
        "orgs",  # transparent infrastructure (TenantMiddleware + multi-tenancy), no content page
        "analytics",  # background PostHog tracking, no content page
    }
)


def test_all_catalog_modules_in_react_index_html_modules_block() -> None:
    """Every shipped module must resolve into the rendered window.__QUICKSCALE__.modules.

    ``index.html.j2`` renders the seam through the ``quickscale_seam`` runtime
    tag (Module Conventions rule 31), which resolves one key per shipped module
    from the inventory at request time.  The tag emits the whole seam as one
    non-executable JSON data block.  Without a key the module's presence flag is
    never set in the React runtime config, so every React component that gates
    on modules.{name} silently never activates.

    When adding a new module: it joins the catalog and the seam renders its
    key; the generated declaration and key manifest derive its key for the
    theme, so no user-owned file names it.
    """
    index_html = (REACT_TEMPLATES_DIR / "templates" / "index.html.j2").read_text()
    assert "{% seam_config_json" in index_html, (
        "index.html.j2 must render the runtime seam as one JSON data block."
    )
    assert "{% seam_module_flags %}" not in index_html

    seam_names = {module.name for module in seam_modules()}
    missing = [
        entry.name
        for entry in get_discovered_module_entries()
        # orgs carries no modules flag: the theme reports its deployment mode
        # through owner.mode instead (rule 31).
        if entry.name != "orgs" and entry.name not in seam_names
    ]
    assert not missing, (
        f"Modules missing from window.__QUICKSCALE__.modules: {missing!r}. "
        "The seam renders one key per shipped module."
    )


def test_all_catalog_modules_in_the_seam_declaration() -> None:
    """Every UI-visible catalog module must appear in the generated seam
    declaration (frontend/src/quickscaleSeam.d.ts).

    The declaration renders from the shipped module set (SA276), and the
    theme's hooks import its types, so the theme no longer types the set
    itself. A missing field means TypeScript does not know the module flag
    exists, so reading modules.{name} in any React component is a
    compile-time type error.

    When adding a new module: it joins the catalog and the declaration
    renders its key; no user-owned file names it.
    """
    declaration = render_seam_declaration()
    # Extract only the QuickScaleModules interface body
    interface_block = declaration.split("export interface QuickScaleModules {")[
        1
    ].split("}")[0]

    missing = [
        entry.name
        for entry in get_discovered_module_entries()
        if entry.name not in _REACT_UI_EXCLUDED_MODULES
        and f"{entry.name}: boolean" not in interface_block
    ]
    assert not missing, (
        f"Modules missing from QuickScaleModules in the seam declaration: {missing!r}. "
        "The declaration renders one flag per shipped module."
    )


def test_theme_hooks_import_the_seam_declaration() -> None:
    """The theme's hooks consume the generated declaration's types (SA276)."""
    use_modules = (REACT_TEMPLATES_DIR / "src" / "hooks" / "useModules.ts").read_text()

    assert "from '@/quickscaleSeam'" in use_modules
    for name in (
        "QuickScaleModules",
        "QuickScaleModulePaths",
        "QuickScaleModuleApiPaths",
    ):
        assert name in use_modules, (
            f"useModules.ts must import {name} from the managed seam declaration."
        )


def test_react_index_html_and_seam_declaration_module_sets_are_symmetric() -> None:
    """The seam's module keys and the generated declaration must be identical.

    Asymmetry means the rendered React runtime config and the TypeScript type
    declarations disagree: either a runtime key has no matching type or a typed
    field is never set at runtime.
    """
    declaration = render_seam_declaration()

    seam_module_names = {module.name for module in seam_modules()}

    interface_block = declaration.split("export interface QuickScaleModules {")[
        1
    ].split("}")[0]
    ts_modules = set(re.findall(r"^\s+(\w+):\s+boolean", interface_block, re.MULTILINE))

    assert seam_module_names == ts_modules, (
        "The rendered seam module set and the seam declaration diverge.\n"
        f"  In the seam only: {sorted(seam_module_names - ts_modules)}\n"
        f"  In the declaration only: {sorted(ts_modules - seam_module_names)}"
    )


def test_react_seam_module_paths_match_seam_declaration() -> None:
    """The seam's modulePaths keys and the declaration's must be identical.

    The producer names the theme's path-bearing module surfaces (rule 31);
    asymmetry means the rendered seam and the TypeScript contract disagree.
    """
    seam_path_keys = set(seam_path_names())
    declaration = render_seam_declaration()
    interface_block = declaration.split("export interface QuickScaleModulePaths {")[
        1
    ].split("}")[0]
    ts_paths = set(re.findall(r"^\s+(\w+):\s+string", interface_block, re.MULTILINE))

    assert seam_path_keys == ts_paths, (
        "The rendered seam modulePaths and the seam declaration diverge.\n"
        f"  In the seam only: {sorted(seam_path_keys - ts_paths)}\n"
        f"  In the declaration only: {sorted(ts_paths - seam_path_keys)}"
    )


# ---------------------------------------------------------------------------
# Module Conventions rule 39 — bare required-module names
# ---------------------------------------------------------------------------


ORG_DEPENDANTS = ["auth", "billing", "blog", "crm", "listings", "social"]


def test_org_dependants_require_bare_orgs() -> None:
    """Each orgs dependant declares orgs as a bare name, with no floor."""
    for module_name in ORG_DEPENDANTS:
        manifest = load_manifest_from_path(_manifest_path(module_name))
        assert "orgs" in manifest.required_modules, (
            f"{module_name} must require bare 'orgs', got {manifest.required_modules!r}"
        )


def test_orgs_requires_auth_and_notifications() -> None:
    """Orgs requires auth and notifications as bare names (rule 20)."""
    manifest = load_manifest_from_path(_manifest_path("orgs"))
    assert manifest.required_modules == ["auth", "notifications"]


def test_no_manifest_declares_a_version_specifier_or_implies() -> None:
    """Closed-world check over the raw manifests: no floors, no ``implies``."""
    import yaml

    offenders: list[str] = []
    for module_dir in sorted(MODULES_ROOT.iterdir()):
        manifest_path = module_dir / "module.yml"
        if not manifest_path.is_file():
            continue
        data = yaml.safe_load(manifest_path.read_text()) or {}
        for entry in data.get("required_modules") or []:
            if not isinstance(entry, str) or "=" in entry or ">" in entry:
                offenders.append(f"{manifest_path}: required_modules entry {entry!r}")
        if "implies" in data:
            offenders.append(f"{manifest_path}: retired 'implies' key")

    assert not offenders, (
        "Manifests must declare bare required-module names only "
        "(rule 39):\n" + "\n".join(offenders)
    )


def test_root_lock_has_no_sibling_module_dependency_edges() -> None:
    """Root poetry.lock path entries must not retain quickscale-module-* deps.

    SA81 removed the seven sibling-version constraints from the module
    pyproject.toml files.  The lock file must not carry stale inter-module
    dependency edges inside path-package entries.
    """
    lock_path = REPO_ROOT / "poetry.lock"
    lock_data = tomllib.loads(lock_path.read_text())
    violations: list[str] = []

    for pkg in lock_data.get("package", []):
        pkg_name: str = pkg["name"]
        if not pkg_name.startswith("quickscale-module-"):
            continue
        deps = pkg.get("dependencies", {})
        sibling_deps = [
            dep_name
            for dep_name in deps
            if dep_name.lower().startswith("quickscale-module-")
        ]
        if sibling_deps:
            violations.append(f"{pkg_name}: {sorted(sibling_deps)}")

    assert not violations, (
        "Root poetry.lock must not contain quickscale-module-* dependency "
        "edges.  These were removed by SA81 from pyproject.toml but still "
        "appear in the lock file:\n" + "\n".join(violations)
    )


def test_required_module_paths_are_available() -> None:
    """Every manifest required_modules entry must map to an existing directory.

    Sibling relationships are expressed only via module.yml
    ``required_modules``.  This test verifies the target module directory
    exists for every declared dependency across all seven affected modules.
    """
    affected_modules = {"auth", "billing", "blog", "crm", "listings", "orgs", "social"}
    missing: list[str] = []

    for module_name in sorted(affected_modules):
        manifest = load_manifest_from_path(_manifest_path(module_name))
        for dep_name in manifest.required_modules:
            dep_path = MODULES_ROOT / dep_name
            if not dep_path.is_dir():
                missing.append(
                    f"{module_name} -> {dep_name}: {dep_path} does not exist"
                )

    assert not missing, (
        "The following required module paths are missing:\n" + "\n".join(missing)
    )


def test_configurator_registry_import_does_not_read_the_filesystem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Importing the configurator registry never runs filesystem discovery.

    Module discovery is lazy by decision (no import-time filesystem
    discovery), so the registry reads the static declared catalog instead.
    """
    import quickscale_cli.commands.module_config as module_config

    def _forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("filesystem discovery ran during import")

    monkeypatch.setattr(Path, "iterdir", _forbidden)
    module = importlib.reload(module_config)
    assert set(module.MODULE_CONFIGURATOR_REGISTRY) == set(MODULE_CONFIGURATOR_REGISTRY)
