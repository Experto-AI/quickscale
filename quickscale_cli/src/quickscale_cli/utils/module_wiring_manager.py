"""Managed module wiring orchestration for CLI commands."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping

import click

from quickscale_core.contracts.module_discovery import (
    ImproperlyConfigured,
    ModulePresenceState,
    ModuleResolutionSource,
    discover_module_presence,
    get_modules_base_path,
    get_resolution_source,
    release_module_names,
    set_modules_base_path,
)
from quickscale_core.generator.analytics_assets import sync_analytics_assets
from quickscale_core.generator.ci_environment import (
    CI_ENVIRONMENT_RELATIVE_PATH,
    ci_environment_entries,
    render_ci_environment,
    seed_local_environment,
)
from quickscale_core.generator.dev_proxy_routes import (
    DEV_PROXY_ROUTES_RELATIVE_PATH,
    render_dev_proxy_routes,
)
from quickscale_core.generator.island_entries import (
    island_sources,
    load_declared_islands,
    sync_island_files,
)
from quickscale_core.generator.operations_page import (
    OPERATIONS_PAGE_RELATIVE_PATH,
    render_operations_page,
)
from quickscale_core.generator.kit_styles import (
    KIT_STYLES_RELATIVE_PATH,
    render_kit_styles,
)
from quickscale_core.generator.project_blocks import (
    ProjectBlockContent,
    render_project_block_content,
    sync_project_block_regions,
)
from quickscale_core.generator.tailwind_sources import (
    TAILWIND_SOURCES_RELATIVE_PATH,
    render_tailwind_sources,
)
from quickscale_core.manifest.entry_point import (
    MANAGED_ADAPTER_ORIGINS,
    MANIFEST_ADAPTER_REGISTRY,
    ManifestAdapterNotFound,
    build_manifest_wiring_spec,
    load_module_manifest,
    refresh_managed_adapters,
)
from quickscale_core.manifest.loader import (
    ManifestError,
    ModuleVersionMismatchError,
    assert_manifest_version_matches_core,
)
from quickscale_core.manifest.settings_schema import compile_settings_schema
from quickscale_core.module_wiring import ModuleWiringSpec
from quickscale_core.schema.config_schema import validate_config
from quickscale_core.schema.state_schema import StateManager
from quickscale_core.module_wiring import write_managed_wiring
from quickscale_core.utils.project_identity import (
    ProjectIdentityResolutionError,
    resolve_project_identity,
)
from quickscale_core.utils.theme_validation import (
    ThemeValidationError,
    validate_theme_preflight,
)


class ManagedWiringContextError(ValueError):
    """Raised when managed wiring cannot derive required project context."""


def _discover_embedded_modules(project_path: Path) -> list[str]:
    modules_dir = project_path / "modules"
    if not modules_dir.exists():
        return []

    module_names = [
        path.name
        for path in modules_dir.iterdir()
        if path.is_dir() and not path.name.startswith(".")
    ]
    return sorted(module_names)


def _load_options_from_config(project_path: Path) -> dict[str, dict[str, Any]]:
    config_path = project_path / "quickscale.yml"
    if not config_path.exists():
        return {}

    try:
        config = validate_config(config_path.read_text())
    except Exception as error:
        raise ManagedWiringContextError(
            f"Failed to load module options from quickscale.yml: {error}"
        ) from error

    return {
        module_name: (module_config.options or {})
        for module_name, module_config in config.modules.items()
    }


def _load_options_from_state(project_path: Path) -> dict[str, dict[str, Any]]:
    try:
        state = StateManager(project_path).load()
    except Exception as error:
        raise ManagedWiringContextError(
            f"Failed to load module options from .quickscale/state.yml: {error}"
        ) from error

    if state is None:
        return {}

    return {
        module_name: (module_state.options or {})
        for module_name, module_state in state.modules.items()
    }


def _load_module_options(project_path: Path) -> dict[str, dict[str, Any]]:
    options = _load_options_from_state(project_path)
    # Config is source-of-truth for desired options and should override state values.
    options.update(_load_options_from_config(project_path))
    return options


def _resolve_package_name(
    project_path: Path, project_package: str | None
) -> tuple[str | None, str | None]:
    if project_package is not None:
        return project_package, None

    try:
        identity = resolve_project_identity(project_path, strict=True)
    except ProjectIdentityResolutionError as error:
        return None, str(error)
    except Exception as error:
        return None, f"Unable to resolve project identity: {error}"
    return identity.package, None


def _select_module_names(
    project_path: Path, module_names: list[str] | None
) -> list[str]:
    if module_names is None:
        return _discover_embedded_modules(project_path)
    return sorted(dict.fromkeys(module_names))


def _load_and_merge_module_options(
    project_path: Path,
    option_overrides: Mapping[str, Mapping[str, Any]] | None,
) -> tuple[dict[str, dict[str, Any]] | None, str | None]:
    try:
        module_options = _load_module_options(project_path)
    except ManagedWiringContextError as error:
        return None, str(error)

    if option_overrides:
        module_options.update(
            {
                module_name: dict(options)
                for module_name, options in option_overrides.items()
            }
        )
    return module_options, None


def _get_prior_modules_base_path() -> tuple[Path | None, bool]:
    try:
        return (
            get_modules_base_path(),
            get_resolution_source() is ModuleResolutionSource.OVERRIDE,
        )
    except ImproperlyConfigured:
        return None, False


def _has_embedded_module_source(project_path: Path) -> bool:
    modules_dir = project_path / "modules"
    if not modules_dir.is_dir():
        return False

    presence = discover_module_presence(base_path=modules_dir)
    registered_names = set(release_module_names())
    return any(
        record.state is ModulePresenceState.ACTIVE
        or (
            record.state is ModulePresenceState.INCOMPLETE
            and record.name in registered_names
        )
        for record in presence
    )


def _refresh_adapters() -> str | None:
    try:
        refresh_managed_adapters()
    except ImproperlyConfigured as error:
        return f"Managed adapter wiring failed: {error}"
    return None


def _prepare_modules_base_path(
    project_path: Path,
    prior_base_path: Path | None,
) -> str | None:
    try:
        has_embedded_module_source = _has_embedded_module_source(project_path)
    except ImproperlyConfigured as error:
        return f"Managed adapter wiring failed: {error}"
    if has_embedded_module_source:
        set_modules_base_path(project_path / "modules")
        return _refresh_adapters()
    if prior_base_path is not None:
        return _refresh_adapters()
    return (
        "Modules base path not configured and no embedded module manifests found. "
        "Run inside the maintainer monorepo, call set_modules_base_path(), or "
        "embed at least one module with a module.yml file."
    )


def _build_one_wiring_spec(
    module_name: str,
    options: Mapping[str, Any],
    package_name: str,
) -> tuple[ModuleWiringSpec | None, str | None]:
    try:
        spec = build_manifest_wiring_spec(
            module_name,
            dict(options),
            project_package=package_name,
        )
        # Rule 3: the managed settings file carries each module's compiled
        # option schema so the runtime check validates the settings the
        # project actually holds.
        manifest = load_module_manifest(module_name)
        return (
            replace(
                spec,
                settings_schema=compile_settings_schema(manifest),
            ),
            None,
        )
    except (ManifestAdapterNotFound, ManifestError) as error:
        if isinstance(error, ManifestAdapterNotFound):
            return None, None
        return None, str(error)
    except ValueError as error:
        return None, f"Unable to build managed wiring specs: {error}"
    except ImproperlyConfigured as error:
        return None, f"Managed adapter wiring failed: {error}"


def _build_wiring_specs(
    selected_modules: list[str],
    module_options: Mapping[str, Mapping[str, Any]],
    package_name: str,
) -> tuple[dict[str, ModuleWiringSpec] | None, str | None]:
    # Pre-check manifest version compatibility for registered modules
    # in deterministic sorted order.  A dedicated mismatch surfaces before
    # any ManifestError from the spec builder.  Modules without a registered
    # adapter are skipped (the spec builder handles them with the existing
    # skip-unknown contract); missing or unreadable manifests are also
    # deferred to the spec builder.
    for module_name in selected_modules:
        if module_name not in MANIFEST_ADAPTER_REGISTRY:
            # No registered adapter — this is an unknown or unregistered
            # module; let the spec builder skip it silently.
            continue
        try:
            manifest = load_module_manifest(module_name)
            assert_manifest_version_matches_core(manifest.version, module_name)
        except ModuleVersionMismatchError as exc:
            return None, str(exc)

    specs: dict[str, ModuleWiringSpec] = {}
    for module_name in selected_modules:
        spec, error = _build_one_wiring_spec(
            module_name,
            module_options.get(module_name, {}),
            package_name,
        )
        if error is not None:
            return None, error
        if spec is not None:
            specs[module_name] = spec
    return specs, None


def _write_ci_environment(project_path: Path, entries: Mapping[str, str]) -> None:
    """Write the managed CI environment file.

    The file carries each installed module's declared non-live CI
    placeholders under the resolved variable names; the generated workflow
    loads it in one step, so a module release that changes a placeholder
    changes only this managed file.  Apply, embed, update, and remove all
    regenerate it alongside the managed wiring files.
    """
    target_path = project_path / CI_ENVIRONMENT_RELATIVE_PATH
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(render_ci_environment(entries))


def _seed_local_environment(project_path: Path, entries: Mapping[str, str]) -> None:
    """Fill the local ``.env`` with the CI placeholders it lacks.

    Without them an enabled module's startup check (for example the
    notifications webhook secret) stops ``quickscale up`` on a fresh project.
    A project without ``.env`` is left alone, and set values are kept.
    """
    env_path = project_path / ".env"
    if not env_path.is_file():
        return
    content = env_path.read_text()
    seeded = seed_local_environment(content, entries)
    if seeded != content:
        env_path.write_text(seeded)


def _write_operations_page(project_path: Path, content: str) -> None:
    """Write the managed operations page.

    The page carries each installed module's declared operations text under
    its own section; the user-owned ``OPERATIONS.md`` links it once, so a
    module release that changes a version, an event list, or an endpoint
    changes only this managed page.  Apply, embed, update, and remove all
    regenerate it alongside the managed wiring files.
    """
    target_path = project_path / OPERATIONS_PAGE_RELATIVE_PATH
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(content)


def _write_tailwind_sources(project_path: Path, module_names: list[str]) -> None:
    """Write the managed Tailwind 4 ``@source`` list.

    The list names the project's ``templates/``, every embedded
    ``modules/<name>/`` folder, and ``src/islands/`` so Tailwind emits a
    utility written only in a Django template.  Apply, embed, update, and
    remove all regenerate it from the embedded module set alongside the
    managed wiring files.
    """
    target_path = project_path / TAILWIND_SOURCES_RELATIVE_PATH
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(
        render_tailwind_sources(
            module_names, island_sources(load_declared_islands(module_names))
        )
    )


def _write_island_files(project_path: Path, module_names: list[str]) -> None:
    """Write the managed island registry and its Vite entry shims.

    The registry and one shim per declared island render from the embedded
    modules' manifests. Apply, embed, update, and remove regenerate them
    alongside the managed wiring files, and a shim the current set no longer
    names is deleted, so removing a module leaves no stale build entry.
    """
    sync_island_files(project_path, load_declared_islands(module_names))


def _write_dev_proxy_routes(project_path: Path, module_names: list[str]) -> None:
    """Write the managed Vite dev-proxy route list.

    The list names each installed module's manifest-declared URL mount, so the
    Vite dev server forwards a module page with no hand-written proxy entry.
    Apply, embed, update, and remove regenerate it from the embedded module
    set alongside the managed wiring files.
    """
    frontend_dir = project_path / "frontend"
    if not frontend_dir.is_dir():
        return
    target_path = project_path / DEV_PROXY_ROUTES_RELATIVE_PATH
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(render_dev_proxy_routes(module_names))


def _write_kit_styles(project_path: Path) -> None:
    """Write the managed QuickScale UI kit stylesheet.

    The file carries the kit's component classes, stamped with the QuickScale
    version that rendered it.  Apply, embed, update, and remove all regenerate
    it from the installed QuickScale version alongside the managed wiring
    files, so a local edit is reported as managed-file drift.
    """
    target_path = project_path / KIT_STYLES_RELATIVE_PATH
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(render_kit_styles())


def _write_analytics_assets(project_path: Path) -> None:
    """Write the managed analytics reader pair and shim.

    The shipped reader implementation and its declaration pair land at
    their managed paths and the thin shim re-exports them, unconditionally
    (removing the analytics module leaves the inert pair tracked and
    built). Unknown current bytes at any managed path refuse untouched
    with a warning naming the adoption; every other managed file still
    lands and records in the same run, and capture excludes refused
    paths by byte equality. The user-owned overrides file is created
    only when absent and never overwritten.
    """
    refused = sync_analytics_assets(project_path)
    if refused:
        paths = ", ".join(refused)
        click.secho(
            "⚠️  Managed analytics files were left untouched because their "
            f"current bytes are not a shipped form: {paths}. Compare and "
            "adopt the shipped bytes — move custom init options into "
            "`frontend/src/analyticsOverrides.ts`, hand-adopt the shipped "
            "`frontend/src/analytics.ts` shim, and replace a customised "
            "`frontend/src/posthog-js.d.ts` declaration with the shipped "
            "one — commit, then re-run 'quickscale apply' (or "
            "'quickscale update' when the project embeds modules) to "
            "refresh and record them; no adoption flag is needed.",
            fg="yellow",
        )


def _write_wiring_files(
    project_path: Path,
    package_name: str,
    specs: Mapping[str, ModuleWiringSpec],
    *,
    ci_entries: Mapping[str, str],
    operations_page: str,
    project_blocks: ProjectBlockContent,
) -> tuple[bool, str]:
    package_dir = project_path / package_name
    if not package_dir.exists():
        return False, f"Python package directory not found: {package_dir}"

    try:
        write_managed_wiring(package_dir, specs)
        _write_tailwind_sources(project_path, sorted(specs))
        _write_island_files(project_path, sorted(specs))
        _write_dev_proxy_routes(project_path, sorted(specs))
        _write_kit_styles(project_path)
        _write_analytics_assets(project_path)
        _write_ci_environment(project_path, ci_entries)
        _seed_local_environment(project_path, ci_entries)
        _write_operations_page(project_path, operations_page)
        region_result = sync_project_block_regions(project_path, project_blocks)
        if region_result.missing_markers:
            missing = ", ".join(
                f"{marker.relative_path} [{marker.title}]"
                for marker in region_result.missing_markers
            )
            click.secho(
                "⚠️  Managed region marker pairs are missing and were left "
                f"untouched: {missing}. Add each pair, then run "
                "'quickscale apply' (or 'quickscale update' when the project "
                "embeds modules) to refresh and record the region; no adoption "
                "flag is needed.",
                fg="yellow",
            )
    except Exception as error:
        return False, f"Failed to write managed wiring files: {error}"
    return True, "Managed wiring files regenerated"


def _missing_required_modules(selected_modules: list[str]) -> str | None:
    """Return the error when an installed module's requirement is absent.

    Rule 39 applies a required module together with its dependant, so the
    installed set always satisfies every manifest's ``required_modules``.
    Regenerating from a subset that does not — an update of a module that
    gained a requirement, or a removal of a required module while its
    dependant stays — refuses before writing wiring that would silently drop
    the dependant's shared surfaces.
    """
    selected = set(selected_modules)
    offenders: list[tuple[str, str]] = []
    for module_name in sorted(selected):
        try:
            manifest = load_module_manifest(module_name)
        except Exception:  # noqa: BLE001, S112 - unknown modules are the spec builder's contract
            continue
        for required_name in manifest.required_modules:
            if required_name not in selected:
                offenders.append((module_name, required_name))
    if not offenders:
        return None
    pairs = ", ".join(
        f"'{dependant}' requires '{required}'" for dependant, required in offenders
    )
    return (
        f"Installed modules are missing a required module: {pairs}. "
        "Run 'quickscale apply' to add the required module, or remove the "
        "dependant first; managed wiring is not written until the installed "
        "set satisfies every requirement."
    )


def _restore_modules_context(
    prior_base_path: Path | None,
    prior_base_path_was_override: bool,
    prior_registry: Mapping[str, Any],
    prior_origins: set[str],
) -> None:
    """Restore the exact modules base, registry, and origin ownership state."""
    set_modules_base_path(prior_base_path if prior_base_path_was_override else None)
    MANIFEST_ADAPTER_REGISTRY.clear()
    MANIFEST_ADAPTER_REGISTRY.update(prior_registry)
    MANAGED_ADAPTER_ORIGINS.clear()
    MANAGED_ADAPTER_ORIGINS.update(prior_origins)


def regenerate_managed_wiring(
    project_path: Path,
    *,
    module_names: list[str] | None = None,
    option_overrides: Mapping[str, Mapping[str, Any]] | None = None,
    project_package: str | None = None,
) -> tuple[bool, str]:
    """Regenerate managed wiring files from module selection + options.

    Returns:
        (success, message)
    """
    # Run read-only theme preflight before any mutation.
    try:
        validate_theme_preflight(project_path)
    except ThemeValidationError as exc:
        return False, str(exc)

    package_name, error = _resolve_package_name(project_path, project_package)
    if error is not None:
        return False, error
    assert package_name is not None  # noqa: S101 - internal invariant guaranteed by the caller

    selected_modules = _select_module_names(project_path, module_names)
    module_options, error = _load_and_merge_module_options(
        project_path, option_overrides
    )
    if error is not None:
        return False, error
    assert module_options is not None  # noqa: S101 - internal invariant guaranteed by the caller

    if not selected_modules:
        # Empty module selection requires no base path, manifests, or
        # adapter refresh. Write empty managed wiring and return success.
        return _write_wiring_files(
            project_path,
            package_name,
            {},
            ci_entries={},
            operations_page=render_operations_page([]),
            project_blocks=render_project_block_content([], package_name=package_name),
        )

    prior_base_path: Path | None = None
    prior_base_path_was_override = False
    prior_registry = dict(MANIFEST_ADAPTER_REGISTRY)
    prior_origins = set(MANAGED_ADAPTER_ORIGINS)
    try:
        prior_base_path, prior_base_path_was_override = _get_prior_modules_base_path()
        error = _prepare_modules_base_path(project_path, prior_base_path)
        if error is not None:
            return False, error

        specs, error = _build_wiring_specs(
            selected_modules, module_options, package_name
        )
        if error is not None:
            return False, error
        assert specs is not None  # noqa: S101 - internal invariant guaranteed by the caller
        requirement_error = _missing_required_modules(selected_modules)
        if requirement_error is not None:
            return False, requirement_error
        # The managed CI environment file and operations page render
        # from the same installed-module manifests the wiring specs resolved,
        # with the project's configured options, so a renamed *_env_var
        # reaches CI and the operations page without editing a user-owned
        # file.
        ci_entries = ci_environment_entries(specs.keys(), module_options)
        return _write_wiring_files(
            project_path,
            package_name,
            specs,
            ci_entries=ci_entries,
            operations_page=render_operations_page(specs.keys(), module_options),
            project_blocks=render_project_block_content(
                specs.keys(), module_options, package_name=package_name
            ),
        )
    finally:
        _restore_modules_context(
            prior_base_path,
            prior_base_path_was_override,
            prior_registry,
            prior_origins,
        )
