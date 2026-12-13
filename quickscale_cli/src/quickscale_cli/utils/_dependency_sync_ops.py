"""Dependency-sync entry points and repin-mode bookkeeping.

Implementation detail of
:mod:`quickscale_cli.utils.module_dependency_sync`; that module re-exports
every name defined here (Module Conventions rule 28), so existing import
paths and test patch targets keep working.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, Mapping

from quickscale_cli.utils._dependency_io import ProjectDependencySyncResult
import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_cli.utils._dependency_write as _dependency_write
from quickscale_cli.utils._dependency_wheel_decision import (
    _accepted_lockstep_candidates,
    _lockstep_spec_values,
    _rejected_lockstep_candidates,
    _version_satisfies_bounded_pin,
    _wheel_distribution_version,
    _wheel_pin_files,
)
import quickscale_core.manifest.loader as _loader
import quickscale_core.manifest.loader_errors as _loader_errors


def _resolve_declared_dependency_value(
    *,
    module_name: str,
    dependency_name: str,
    module_poetry_dependencies: Mapping[str, Any],
) -> Any:
    """Return the Poetry dependency value declared for a manifest dependency.

    The manifest lists names only (rule 39).  A string pyproject value is the
    package spec; a table-form entry contributes its own ``version`` field;
    and a path-only entry (``quickscale-core``) falls back to the dependency's
    published spec, so generated projects receive a proper bounded version
    range instead of a developer-only path entry.
    """
    if dependency_name not in module_poetry_dependencies:
        raise _dependency_io.DependencySyncError(
            "Embedded module pyproject.toml is missing the Poetry dependency "
            f"version for {module_name}.{dependency_name}"
        )
    dependency_value = module_poetry_dependencies[dependency_name]
    if isinstance(dependency_value, str):
        resolved_spec = dependency_value.strip()
    elif isinstance(dependency_value, dict) and "version" in dependency_value:
        # A declared version wins for consumers, exactly as the compatibility
        # gate reads it; a blank or non-string one is refused, path or not.
        version_value = dependency_value["version"]
        if not isinstance(version_value, str):
            raise _dependency_io.DependencySyncError(
                "Embedded module pyproject.toml declares a non-string version "
                f"spec for {module_name}.{dependency_name}"
            )
        resolved_spec = version_value.strip()
    elif (
        isinstance(dependency_value, dict)
        and isinstance(dependency_value.get("path"), str)
        and dependency_value["path"].strip()
    ):
        spec = _dependency_write._published_path_dependency_spec(dependency_name)
        if spec is None:
            raise _dependency_io.DependencySyncError(
                "Embedded module pyproject.toml declares a path dependency "
                f"with no published spec for {module_name}.{dependency_name}"
            )
        resolved_spec = spec
    else:
        raise _dependency_io.DependencySyncError(
            "Embedded module pyproject.toml declares a dependency without a "
            f"usable spec for {module_name}.{dependency_name}"
        )
    if not resolved_spec:
        raise _dependency_io.DependencySyncError(
            "Embedded module pyproject.toml declares a blank version spec for "
            f"{module_name}.{dependency_name}"
        )
    return resolved_spec


def _merge_preferred_dependency(
    pending: dict[str, Any],
    dependency_name: str,
    dependency_value: Any,
) -> None:
    """Record a dependency value, keeping the preferred one on conflict.

    Cross-module conflict resolution using ``_prefer_dependency_value``
    ensures the highest compatible version floor wins regardless of module
    iteration order.
    """
    if dependency_name in pending:
        pending[dependency_name] = _dependency_write._prefer_dependency_value(
            pending[dependency_name],
            dependency_value,
        )
    else:
        pending[dependency_name] = dependency_value


def _record_repin_update(
    pending_package_updates: dict[str, Any],
    *,
    module_name: str,
    dependency_name: str,
    module_poetry_dependencies: Mapping[str, Any],
) -> None:
    """Queue a repin-mode replacement for an existing project dependency.

    The comparison against current project values happens once after the
    full module loop.
    """
    desired_value = _resolve_declared_dependency_value(
        module_name=module_name,
        dependency_name=dependency_name,
        module_poetry_dependencies=module_poetry_dependencies,
    )
    _merge_preferred_dependency(pending_package_updates, dependency_name, desired_value)


def _apply_pending_dependency_updates(
    pyproject_path: Path,
    project_dependencies: Mapping[str, Any],
    pending_package_updates: Mapping[str, Any],
    *,
    on_prepare: Callable[[Path, bytes], None] | None = None,
    on_publish: Callable[[Path, bytes], None] | None = None,
    stage_dir: Path | None = None,
) -> dict[str, Any]:
    """Write repin-mode updates, skipping entries already at the target value.

    Entries whose cross-module maximum already matches the current project
    value are filtered out to avoid unnecessary rewrites.
    """
    if not pending_package_updates:
        return dict(pending_package_updates)
    filtered_updates = {
        dep_name: dep_value
        for dep_name, dep_value in pending_package_updates.items()
        if dep_name not in project_dependencies
        or project_dependencies[dep_name] != dep_value
    }
    if filtered_updates:
        _dependency_write._update_dependency_entries(
            pyproject_path,
            filtered_updates,
            on_prepare=on_prepare,
            on_publish=on_publish,
            stage_dir=stage_dir,
        )
    return filtered_updates


def lockstep_wheels_available(
    wheelhouse: Path,
    pins: Mapping[str, str],
) -> bool:
    """Return whether *wheelhouse* offers one version-compatible wheel per pin.

    Generation uses this before deferring its own lock, so admission matches
    the exact-one and bounded-pin rules the dependency sync applies later.
    """
    for dependency_name, pin in pins.items():
        candidates = _dependency_io._find_local_wheel_candidates(
            wheelhouse,
            re.sub(r"[-_.]+", "_", dependency_name).lower(),
        )
        if len(candidates) != 1:
            return False
        version = _wheel_distribution_version(candidates[0].name, dependency_name)
        if version is None or not _version_satisfies_bounded_pin(version, pin):
            return False
    return True


def _sync_project_lockstep_dependency(
    project_path: Path,
    dependency_name: str,
    wheelhouse: Path | None = None,
) -> bool:
    """Point one lockstep distribution pin at a local wheel.

    Generated projects declare bounded ``quickscale-core`` and
    ``quickscale-ui`` lockstep pins from the generator's version.  When the
    running CLI resolves QuickScale distributions from a local wheelhouse — an
    unpublished development build — a pin must be replaced with the local wheel
    path, or ``poetry lock`` chases a version that is not on PyPI.  Projects
    that do not declare the dependency are left untouched; this function never
    adds it.

    Returns True when ``pyproject.toml`` changed.
    """
    pyproject_path = project_path / "pyproject.toml"
    if not pyproject_path.exists():
        return False

    project_pyproject = _dependency_io._load_toml_file(pyproject_path)
    project_dependencies = _dependency_io._load_poetry_dependencies(
        pyproject_path, project_pyproject
    )
    if dependency_name not in project_dependencies:
        return False
    if isinstance(project_dependencies[dependency_name], dict):
        # Already resolved to a local artifact (the module dependency sync ran
        # first); leave the existing resolution in place.
        return False

    resolved_wheelhouse = (
        wheelhouse
        if wheelhouse is not None
        else _dependency_io._resolve_wheelhouse_dir()
    )
    local_wheel = _dependency_io._resolve_local_wheel_dependency(
        project_path,
        project_path,
        dependency_name,
        resolved_wheelhouse,
    )
    if local_wheel is None or project_dependencies[dependency_name] == local_wheel:
        return False

    declared_pin = project_dependencies[dependency_name]
    wheel_filename = Path(str(local_wheel.get("path", ""))).name
    wheel_version = _wheel_distribution_version(wheel_filename, dependency_name)
    if wheel_version is None or not _version_satisfies_bounded_pin(
        wheel_version, str(declared_pin)
    ):
        raise _dependency_io.DependencySyncError(
            f"Local {dependency_name} wheel {wheel_filename!r} does not satisfy "
            f"the project's lockstep pin {declared_pin!r}. Build the wheel from "
            "the matching VERSION, or unset QS_LOCAL_WHEELHOUSE to resolve the "
            "pin from an index."
        )

    _dependency_write._update_dependency_entries(
        pyproject_path, {dependency_name: local_wheel}
    )
    return True


def sync_project_core_dependency(
    project_path: Path,
    wheelhouse: Path | None = None,
) -> bool:
    """Point the project's lockstep ``quickscale-core`` pin at a local wheel."""
    return _sync_project_lockstep_dependency(
        project_path, "quickscale-core", wheelhouse
    )


def sync_project_ui_dependency(
    project_path: Path,
    wheelhouse: Path | None = None,
) -> bool:
    """Point the project's lockstep ``quickscale-ui`` pin at a local wheel."""
    return _sync_project_lockstep_dependency(project_path, "quickscale-ui", wheelhouse)


def _refuse_same_name_wheel_byte_conflict(
    dependency_name: str,
    candidate: Path,
    pinned_wheel_files: list[Path] | None,
) -> None:
    """Refuse copying a candidate whose bytes conflict with a same-name pin.

    Copying into the wheel cache lands under the candidate's filename, so
    different bytes under that name would overwrite an artifact another
    pin already references.  Refusing before any copy keeps every pinned
    artifact byte-identical.
    """
    if not pinned_wheel_files:
        return
    candidate_digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
    for pinned_file in pinned_wheel_files:
        if pinned_file.name == candidate.name and (
            hashlib.sha256(pinned_file.read_bytes()).hexdigest() != candidate_digest
        ):
            raise _dependency_io.DependencySyncError(
                f"Conflicting {dependency_name} wheel bytes for "
                f"{candidate.name}: the staged candidate differs from "
                "a pinned artifact already in the wheel cache; align "
                "the staged wheel with the pinned artifact and re-run."
            )


def _refuse_copied_wheel_byte_conflicts(
    project_path: Path,
    project_dependencies: Mapping[str, Any],
    accepted_candidates: Mapping[str, Path | None],
    wheel_pin_files: Mapping[str, list[Path]],
    *,
    repin_existing: bool,
) -> None:
    """Refuse every byte-conflicting candidate copy before the sync loop.

    A copy lands under the candidate filename at the root wheel-pin,
    spec/absent-root, or module-writer sites, in manifest order.
    Checking only as each dependency resolves would publish an earlier
    distribution's wheel before a later distribution's conflict
    refuses, leaving a wheel the pins never adopted.  A candidate no
    site copies — already pinned everywhere under its filename, or a
    wheel pin in add-only mode — keeps the reuse/no-op settlement.
    """
    for dependency_name in ("quickscale-core", "quickscale-ui"):
        candidate = accepted_candidates.get(dependency_name)
        if candidate is None:
            continue
        root_value = project_dependencies.get(dependency_name)
        if _dependency_write._is_existing_wheel_path_dependency(
            project_path, root_value
        ):
            if not repin_existing:
                continue
            root_path = (
                root_value.get("path", "") if isinstance(root_value, dict) else ""
            )
            if candidate.name == Path(str(root_path)).name:
                continue
        _refuse_same_name_wheel_byte_conflict(
            dependency_name, candidate, wheel_pin_files.get(dependency_name)
        )


def _existing_wheel_repin_value(
    project_path: Path,
    dependency_name: str,
    current_value: Any,
    wheelhouse: Path | None,
    *,
    repin_existing: bool,
    stage_dir: Path | None,
    on_prepare: Callable[[Path, bytes], None] | None,
    on_publish: Callable[[Path, bytes], None] | None,
    accepted_candidate: Path | None = None,
    use_accepted: bool = False,
    pinned_wheel_files: list[Path] | None = None,
) -> dict[str, str] | None:
    """Return the candidate wheel dict a sync should pend for one wheel pin.

    The decision comes before any copy: only an accepted candidate in
    repin mode is resolved (copied), and only when it will be used.
    Missing or ambiguous wheelhouses keep the resolver's fail-hard
    behavior without staging bytes; every other outcome preserves the
    committed pin.  A candidate whose bytes conflict with an artifact
    another pin already references under the same filename refuses
    before any copy.
    """
    candidate = (
        accepted_candidate
        if use_accepted
        else _dependency_write._superseding_candidate_wheel(
            dependency_name, current_value, wheelhouse
        )
    )
    supersedes = (
        repin_existing
        and candidate is not None
        and candidate.name != Path(str(current_value.get("path", ""))).name
    )
    if supersedes and candidate is not None:
        _refuse_same_name_wheel_byte_conflict(
            dependency_name, candidate, pinned_wheel_files
        )
    if not supersedes:
        if (
            len(_dependency_write._wheelhouse_candidates(dependency_name, wheelhouse))
            != 1
        ):
            _dependency_io._resolve_local_wheel_dependency(
                project_path,
                project_path,
                dependency_name,
                wheelhouse,
                stage_dir=stage_dir,
                on_prepare=on_prepare,
                on_publish=on_publish,
            )
        return None
    local_wheel = _dependency_io._resolve_local_wheel_dependency(
        project_path,
        project_path,
        dependency_name,
        wheelhouse,
        stage_dir=stage_dir,
        on_prepare=on_prepare,
        on_publish=on_publish,
    )
    if local_wheel is None or local_wheel == current_value:
        return None
    return local_wheel


def _pend_undeclared_lockstep_repins(
    project_path: Path,
    project_dependencies: Mapping[str, Any],
    declared_dependency_names: set[str],
    wheelhouse: Path | None,
    pending_package_updates: dict[str, Any],
    *,
    stage_dir: Path | None,
    on_prepare: Callable[[Path, bytes], None] | None,
    on_publish: Callable[[Path, bytes], None] | None,
    accepted_candidates: Mapping[str, Path | None] | None = None,
    wheel_pin_files: Mapping[str, list[Path]] | None = None,
) -> None:
    """Pend repins for root lockstep wheel pins no installed module declares.

    Generated projects declare ``quickscale-ui`` at the root whether or
    not an installed module declares it, so repin mode considers both
    lockstep pins; absent pins are never added and add-only mode never
    reaches this helper.
    """
    for dependency_name in ("quickscale-core", "quickscale-ui"):
        if (
            dependency_name in declared_dependency_names
            or dependency_name not in project_dependencies
        ):
            continue
        current_value = project_dependencies[dependency_name]
        if not _dependency_write._is_existing_wheel_path_dependency(
            project_path, current_value
        ):
            continue
        value = _existing_wheel_repin_value(
            project_path,
            dependency_name,
            current_value,
            wheelhouse,
            repin_existing=True,
            stage_dir=stage_dir,
            on_prepare=on_prepare,
            on_publish=on_publish,
            accepted_candidate=(accepted_candidates or {}).get(dependency_name),
            use_accepted=accepted_candidates is not None,
            pinned_wheel_files=(wheel_pin_files or {}).get(dependency_name),
        )
        if value is not None:
            pending_package_updates[dependency_name] = value


def _wheel_pin_values(
    project_path: Path,
    module_options_by_name: Mapping[str, Mapping[str, Any] | None],
    project_dependencies: Mapping[str, Any],
) -> dict[str, list[Any]]:
    """Collect existing wheel pin values per lockstep distribution (root + modules)."""
    pins: dict[str, list[Any]] = {}
    for dependency_name in ("quickscale-core", "quickscale-ui"):
        root_value = project_dependencies.get(dependency_name)
        if (
            root_value is not None
            and _dependency_write._is_existing_wheel_path_dependency(
                project_path, root_value
            )
        ):
            pins.setdefault(dependency_name, []).append(root_value)
    for module_name in sorted(module_options_by_name):
        install_path = _dependency_io.resolve_embedded_module_install_path(
            project_path, module_name
        )
        if install_path is None:
            continue
        module_pyproject_path = install_path / "pyproject.toml"
        module_dependencies = _dependency_io._load_poetry_dependencies(
            module_pyproject_path,
            _dependency_io._load_toml_file(module_pyproject_path),
        )
        for dependency_name in ("quickscale-core", "quickscale-ui"):
            value = module_dependencies.get(dependency_name)
            if (
                value is not None
                and _dependency_write._is_existing_wheel_path_dependency(
                    install_path, value
                )
            ):
                pins.setdefault(dependency_name, []).append(value)
    return pins


def _refuse_divergent_wheel_pins(
    wheel_pins: Mapping[str, list[Any]],
    accepted_candidates: Mapping[str, Path | None],
    *,
    repin_existing: bool,
) -> None:
    """Refuse a repin whose lockstep pins diverge and no candidate settles them.

    Root and module pins on different wheel artifacts cannot both move
    to a staged candidate that orders below the newest pin.  Refusing
    before any copy or pin rewrite keeps every pin on its current
    artifact; the diagnostic names the remedy.
    """
    if not repin_existing:
        return
    for dependency_name, values in wheel_pins.items():
        filenames = sorted({Path(str(value.get("path", ""))).name for value in values})
        if len(filenames) <= 1:
            continue
        if accepted_candidates.get(dependency_name) is None:
            raise _dependency_io.DependencySyncError(
                f"Conflicting {dependency_name} wheel pins "
                f"({', '.join(filenames)}) cannot be settled by the staged "
                "candidate; align every pin to one wheel artifact and "
                "re-run the update."
            )


def sync_project_module_dependencies(
    project_path: Path,
    module_options_by_name: Mapping[str, Mapping[str, Any] | None],
    repin_existing: bool = False,
    *,
    on_prepare: Callable[[Path, bytes], None] | None = None,
    on_publish: Callable[[Path, bytes], None] | None = None,
    stage_dir: Path | None = None,
) -> ProjectDependencySyncResult:
    """Add or update module path and third-party dependencies in a project pyproject.

    In the default add-only mode (``repin_existing=False``), existing project
    dependency values always win and only truly missing entries are appended.

    In repin mode (``repin_existing=True``), existing project dependency
    entries are compared against the declared package spec, and any
    that differ are replaced inline.  This is used by the update path to
    repin older path-style or out-of-range entries to the correct
    compatible version range.  An existing path to a wheel already on disk is
    left unchanged in add-only mode, and in repin mode unless a staged
    candidate wheel supersedes it: it is a committed local artifact, not a
    stale monorepo path, but a version upgrade staged through a wheelhouse
    must be able to replace it.  A candidate is copied into the project
    only when it will be used.
    """
    if not module_options_by_name:
        return _dependency_io.ProjectDependencySyncResult()

    # Validate an explicit wheelhouse at the dependency-sync boundary, before
    # inspecting module dependencies.  This keeps malformed explicit input
    # fail-hard even when the selected modules have only public dependencies,
    # while preserving the intentional no-module no-op above.
    wheelhouse = _dependency_io._resolve_wheelhouse_dir()

    pyproject_path = project_path / "pyproject.toml"
    project_pyproject = _dependency_io._load_toml_file(pyproject_path)
    project_dependencies = _dependency_io._load_poetry_dependencies(
        pyproject_path, project_pyproject
    )
    existing_dependency_names = set(project_dependencies.keys())
    wheel_pins = _wheel_pin_values(
        project_path, module_options_by_name, project_dependencies
    )
    accepted_candidates = _accepted_lockstep_candidates(
        wheel_pins,
        _lockstep_spec_values(
            project_path, module_options_by_name, project_dependencies
        ),
        wheelhouse,
    )
    wheel_pin_files = _wheel_pin_files(
        project_path, module_options_by_name, project_dependencies
    )
    rejected_candidates = _rejected_lockstep_candidates(accepted_candidates, wheelhouse)
    _refuse_divergent_wheel_pins(
        wheel_pins, accepted_candidates, repin_existing=repin_existing
    )
    _refuse_copied_wheel_byte_conflicts(
        project_path,
        project_dependencies,
        accepted_candidates,
        wheel_pin_files,
        repin_existing=repin_existing,
    )

    def _resolve_for(dependency_name: str) -> dict[str, str] | None:
        # A present-but-rejected candidate is never copied for spec or
        # absent entries either; missing/ambiguous wheelhouses still
        # reach the resolver and fail hard there.
        if (
            dependency_name in accepted_candidates
            and accepted_candidates[dependency_name] is None
            and len(
                _dependency_write._wheelhouse_candidates(dependency_name, wheelhouse)
            )
            == 1
        ):
            return None
        candidates = _dependency_write._wheelhouse_candidates(
            dependency_name, wheelhouse
        )
        if len(candidates) == 1:
            _refuse_same_name_wheel_byte_conflict(
                dependency_name,
                candidates[0],
                wheel_pin_files.get(dependency_name),
            )
        return _dependency_io._resolve_local_wheel_dependency(
            project_path,
            project_path,
            dependency_name,
            wheelhouse,
            stage_dir=stage_dir,
            on_prepare=on_prepare,
            on_publish=on_publish,
        )

    pending_path_dependencies: dict[str, Any] = {}
    pending_package_dependencies: dict[str, Any] = {}
    pending_package_updates: dict[str, Any] = {}
    declared_dependency_names: set[str] = set()

    for module_name in sorted(module_options_by_name):
        module_options = module_options_by_name.get(module_name) or {}
        install_path = _dependency_io.resolve_embedded_module_install_path(
            project_path, module_name
        )
        if install_path is None:
            continue

        module_pyproject_path = install_path / "pyproject.toml"
        module_pyproject = _dependency_io._load_toml_file(module_pyproject_path)
        module_package_name = _dependency_io._load_project_name(
            module_pyproject_path,
            module_pyproject,
            module_name,
        )
        module_poetry_dependencies = _dependency_io._load_poetry_dependencies(
            module_pyproject_path,
            module_pyproject,
        )

        if (
            module_package_name not in existing_dependency_names
            and module_package_name not in pending_path_dependencies
        ):
            relative_install_path = install_path.relative_to(project_path).as_posix()
            pending_path_dependencies[module_package_name] = (
                _dependency_io._build_module_path_dependency_value(
                    module_name,
                    relative_install_path,
                    module_options,
                )
            )

        manifest = _loader.get_manifest_for_module(
            project_path, module_name, strict=True
        )
        if manifest is None:
            raise _loader_errors.ManifestError(
                f"Manifest file not found: {project_path / 'modules' / module_name / 'module.yml'}",
                module_name,
            )

        for requirement in manifest.dependencies:
            dependency_name = _dependency_io._extract_dependency_name(
                requirement, module_name
            )

            if _dependency_io._should_skip_manifest_dependency(
                module_name, dependency_name, module_options
            ):
                continue
            declared_dependency_names.add(dependency_name)

            if dependency_name in existing_dependency_names:
                current_value = project_dependencies[dependency_name]
                # A committed wheel path is a deliberate local resolution —
                # typically an unpublished quickscale-core build — and must
                # not be repinned to an index version that does not exist.
                # Only repin mode lets a staged candidate wheel at least as
                # new as the pinned wheel supersede it (an unpublished
                # version upgrade).  The decision comes before any copy, so
                # a rejected candidate never stages bytes the pin will not
                # reference; missing/ambiguous explicit wheelhouses still
                # fail hard through the resolver.
                if _dependency_write._is_existing_wheel_path_dependency(
                    project_path, current_value
                ):
                    wheel_value = _existing_wheel_repin_value(
                        project_path,
                        dependency_name,
                        current_value,
                        wheelhouse,
                        repin_existing=repin_existing,
                        stage_dir=stage_dir,
                        on_prepare=on_prepare,
                        on_publish=on_publish,
                        accepted_candidate=accepted_candidates.get(dependency_name),
                        use_accepted=True,
                        pinned_wheel_files=wheel_pin_files.get(dependency_name),
                    )
                    if wheel_value is not None:
                        pending_package_updates[dependency_name] = wheel_value
                    continue
                local_wheel = _resolve_for(dependency_name)
                if local_wheel is not None and current_value != local_wheel:
                    pending_package_updates[dependency_name] = local_wheel
                    continue
                # Repin mode: replace existing entries that differ from the
                # declared package spec.
                if repin_existing:
                    _record_repin_update(
                        pending_package_updates,
                        module_name=module_name,
                        dependency_name=dependency_name,
                        module_poetry_dependencies=module_poetry_dependencies,
                    )
                continue

            dependency_value = _resolve_declared_dependency_value(
                module_name=module_name,
                dependency_name=dependency_name,
                module_poetry_dependencies=module_poetry_dependencies,
            )
            local_wheel = _resolve_for(dependency_name)
            if local_wheel is not None:
                dependency_value = local_wheel

            _merge_preferred_dependency(
                pending_package_dependencies, dependency_name, dependency_value
            )

    if repin_existing:
        _pend_undeclared_lockstep_repins(
            project_path,
            project_dependencies,
            declared_dependency_names,
            wheelhouse,
            pending_package_updates,
            stage_dir=stage_dir,
            on_prepare=on_prepare,
            on_publish=on_publish,
            accepted_candidates=accepted_candidates,
            wheel_pin_files=wheel_pin_files,
        )

    # Apply updates to existing entries (repin mode) before appending new ones.
    # Entries whose cross-module maximum already matches the current project
    # value are filtered out to avoid unnecessary rewrites.
    pending_package_updates = _apply_pending_dependency_updates(
        pyproject_path,
        project_dependencies,
        pending_package_updates,
        on_prepare=on_prepare,
        on_publish=on_publish,
        stage_dir=stage_dir,
    )

    entries_to_add = [
        (dependency_name, pending_package_dependencies[dependency_name])
        for dependency_name in sorted(pending_package_dependencies)
    ]
    entries_to_add.extend(
        (dependency_name, pending_path_dependencies[dependency_name])
        for dependency_name in sorted(pending_path_dependencies)
    )
    _dependency_write._append_dependency_entries(
        pyproject_path,
        entries_to_add,
        on_prepare=on_prepare,
        on_publish=on_publish,
        stage_dir=stage_dir,
    )

    # Patch module pyproject.toml files: replace path-style dependencies
    # that point to non-existent locations with the dependency's published
    # spec (the canonical quickscale-core lockstep pin).  This prevents
    # poetry lock from failing when a module's pyproject.toml references a
    # monorepo-local path (e.g. quickscale-core = {path = "../../quickscale_core"})
    # that doesn't exist in the generated project's isolated tree.
    _dependency_write._patch_module_path_dependencies(
        project_path,
        module_options_by_name,
        wheelhouse,
        on_prepare=on_prepare,
        on_publish=on_publish,
        stage_dir=stage_dir,
        supersede_wheel_pins=repin_existing,
        rejected_candidates=rejected_candidates,
    )

    return _dependency_io.ProjectDependencySyncResult(
        added_path_dependencies=sorted(pending_path_dependencies),
        added_package_dependencies=sorted(pending_package_dependencies),
        updated_package_dependencies=sorted(pending_package_updates),
    )
