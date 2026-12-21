"""Read-only prediction of apply dependency-sync writes.

Implementation detail of
:mod:`quickscale_cli.commands._context_contract`; the locked gate judges
a missing lockstep pin against the values this invocation's dependency
sync will actually write, computed with the sync's own resolution,
merge, and wheel-decision helpers so the judged value is the written
value.  Any resolution failure yields no candidates and the gate fails
closed; an undecodable embedded declaration refuses naming the file.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import click

import quickscale_cli.utils._dependency_io as _dependency_io
from quickscale_cli.utils._dependency_sync_ops import (
    _merge_preferred_dependency,
    _refuse_same_name_wheel_byte_conflict,
    _resolve_declared_dependency_value,
    _wheel_pin_files,
    _wheel_pin_values,
)
import quickscale_cli.utils._dependency_wheel_decision as _dependency_wheel_decision
import quickscale_cli.utils._dependency_write as _dependency_write
import quickscale_core.manifest.loader as _loader
import quickscale_core.manifest.loader_errors as _loader_errors
from quickscale_core.manifest.schema import ModuleManifest


def _require_readable_wheel(candidate: Path) -> None:
    """Refuse naming a wheelhouse wheel the sync could not copy.

    Selection by filename alone is not enough: an unreadable candidate
    would pass prediction and fail raw inside the real sync, after an
    earlier phase may already have rewritten a pin.
    """
    try:
        with candidate.open("rb"):
            pass
    except OSError as error:
        raise click.ClickException(
            f"Cannot read the wheelhouse wheel at {candidate}: {error}. "
            "Repair or replace that wheel, then re-run 'quickscale apply'."
        ) from error


def _require_writable_wheel_destination(project_path: Path, candidate: Path) -> None:
    """Refuse naming a cached-wheel destination the sync cannot write.

    Mirrors the sync's cache publication: an identical cached wheel is
    reused without reopening it for write (repeated copies of a
    read-only-mode staged wheel stay safe), a differing read-only
    destination refuses, and a missing destination refuses when its
    nearest existing ancestor directory is not writable — each case
    fails in the real sync only after earlier pins may have changed.
    """
    destination = project_path / ".quickscale" / "wheels" / candidate.name
    if destination.is_dir():
        raise click.ClickException(
            f"Cannot publish the cached wheel at {destination}: it is a "
            "directory. Remove that directory, then re-run "
            "'quickscale apply'."
        )
    if destination.is_file():
        try:
            cached = destination.read_bytes()
        except OSError as error:
            raise click.ClickException(
                f"Cannot read the cached wheel at {destination}: {error}. "
                "Repair or remove that file, then re-run 'quickscale apply'."
            ) from error
        try:
            staged = candidate.read_bytes()
        except OSError:
            return
        if cached == staged:
            return
        if not os.access(destination, os.W_OK):
            raise click.ClickException(
                f"Cannot write the cached wheel at {destination}. Make it "
                "writable or remove it, then re-run 'quickscale apply'."
            )
        return
    ancestor = destination.parent
    while not ancestor.exists() and ancestor != ancestor.parent:
        ancestor = ancestor.parent
    if not (os.access(ancestor, os.W_OK) and os.access(ancestor, os.X_OK)):
        raise click.ClickException(
            f"Cannot create the cached wheel at {destination}: "
            f"{ancestor} is not writable and searchable. Make it "
            "writable and searchable, then re-run 'quickscale apply'."
        )


def _predicted_sync_value(
    dependency_name: str,
    declared_value: Any,
    *,
    project_path: Path,
    wheelhouse: Path | None,
    accepted_candidates: Mapping[str, Path | None],
    wheel_pin_files: Mapping[str, list[Path]],
) -> Any:
    """Return the value sync's wheel resolution writes for one dependency.

    Mirrors the sync's absent/present wheel branch: an accepted sole
    wheelhouse candidate replaces the declared spec with its wheel dict
    (refusing byte conflicts first), a rejected sole candidate leaves
    the declared spec, and ambiguous or explicit-missing candidates
    raise for the caller to fail closed.  Non-lockstep dependencies
    never substitute.
    """
    if wheelhouse is None or dependency_name not in (
        "quickscale-core",
        "quickscale-ui",
    ):
        return declared_value
    candidates = _dependency_write._wheelhouse_candidates(dependency_name, wheelhouse)
    if len(candidates) > 1:
        raise _dependency_io.DependencySyncError(
            f"ambiguous {dependency_name} wheelhouse candidates"
        )
    if not candidates:
        if _dependency_io._LOCAL_WHEELHOUSE_ENV in os.environ:
            raise _dependency_io.DependencySyncError(
                f"explicit wheelhouse has no {dependency_name} candidate"
            )
        return declared_value
    accepted = accepted_candidates.get(dependency_name)
    if accepted is None:
        return declared_value
    _require_readable_wheel(candidates[0])
    _require_writable_wheel_destination(project_path, candidates[0])
    try:
        _refuse_same_name_wheel_byte_conflict(
            dependency_name, candidates[0], wheel_pin_files.get(dependency_name)
        )
    except OSError as error:
        raise click.ClickException(
            f"Cannot read a wheel pinned for {dependency_name} while "
            f"checking {candidates[0]}: {error}. Repair or replace that "
            "wheel, then re-run 'quickscale apply'."
        ) from error
    return {"path": accepted.name}


def _predicted_core_value(
    output_path: Path,
    core_value: Any,
    *,
    wheelhouse: Path | None,
    accepted_candidates: Mapping[str, Path | None],
    wheel_pin_files: Mapping[str, list[Path]],
) -> Any:
    """Return the core entry after both apply-sync wheel phases.

    Phase one (``sync_project_core_dependency``) replaces a string pin
    with the sole wheelhouse candidate when its version satisfies the
    bounded pin and refuses out-of-pin candidates.  Phase two (module
    sync's present branch) then replaces a non-wheel entry — a
    table-form version pin included — with an accepted wheel dict, and
    leaves an existing wheel path untouched in add-only mode.
    """
    if wheelhouse is None or core_value is None:
        return core_value
    if isinstance(core_value, str):
        candidates = _dependency_write._wheelhouse_candidates(
            "quickscale-core", wheelhouse
        )
        if len(candidates) > 1:
            raise _dependency_io.DependencySyncError(
                "ambiguous quickscale-core wheelhouse candidates"
            )
        if not candidates:
            if _dependency_io._LOCAL_WHEELHOUSE_ENV in os.environ:
                raise _dependency_io.DependencySyncError(
                    "explicit wheelhouse has no quickscale-core candidate"
                )
            return core_value
        version = _dependency_wheel_decision._wheel_distribution_version(
            candidates[0].name, "quickscale-core"
        )
        if version is None or not (
            _dependency_wheel_decision._version_satisfies_bounded_pin(
                version, core_value
            )
        ):
            raise _dependency_io.DependencySyncError(
                "quickscale-core wheel candidate does not satisfy the pin"
            )
        _require_readable_wheel(candidates[0])
        _require_writable_wheel_destination(output_path, candidates[0])
        return {"path": candidates[0].name}
    if _dependency_write._is_existing_wheel_path_dependency(output_path, core_value):
        # Add-only phase two still resolves the wheelhouse for an
        # existing wheel pin: an ambiguous or explicit-missing candidate
        # set refuses in the real sync before anything is added.
        candidates = _dependency_write._wheelhouse_candidates(
            "quickscale-core", wheelhouse
        )
        if len(candidates) > 1 or (
            not candidates and _dependency_io._LOCAL_WHEELHOUSE_ENV in os.environ
        ):
            raise _dependency_io.DependencySyncError(
                "quickscale-core wheelhouse candidates do not settle"
            )
        return core_value
    return _predicted_sync_value(
        "quickscale-core",
        core_value,
        project_path=output_path,
        wheelhouse=wheelhouse,
        accepted_candidates=accepted_candidates,
        wheel_pin_files=wheel_pin_files,
    )


def _load_embedded_modules(
    output_path: Path, module_names: Iterable[str]
) -> list[tuple[str, Mapping[str, Any], ModuleManifest]]:
    """Load and validate each embedded module's declaration inputs.

    Package identity, Poetry table, and manifest load exactly as the
    sync loads them, in module order; a missing install path skips the
    module (the sync skips it too).  An undecodable file refuses naming
    it and the repair instead of leaking a decoding traceback.
    """
    loaded: list[tuple[str, Mapping[str, Any], ModuleManifest]] = []
    for module_name in sorted(module_names):
        install_path = _dependency_io.resolve_embedded_module_install_path(
            output_path, module_name
        )
        if install_path is None:
            continue
        module_pyproject_path = install_path / "pyproject.toml"
        manifest_path = output_path / "modules" / module_name / "module.yml"
        source_path = module_pyproject_path
        try:
            document = _dependency_io._load_toml_file(module_pyproject_path)
            _dependency_io._load_project_name(
                module_pyproject_path, document, module_name
            )
            module_dependencies = _dependency_io._load_poetry_dependencies(
                module_pyproject_path, document
            )
            source_path = manifest_path
            manifest = _loader.get_manifest_for_module(
                output_path, module_name, strict=True
            )
        except UnicodeDecodeError as error:
            raise click.ClickException(
                f"Cannot read the embedded {module_name} declaration "
                f"at {source_path}: {error}. Repair or replace that "
                "file, then re-run 'quickscale apply'."
            ) from error
        if manifest is None:
            raise _loader_errors.ManifestError(
                f"Embedded module manifest is missing: {manifest_path}",
                module_name,
            )
        loaded.append((module_name, module_dependencies, manifest))
    return loaded


def predicted_sync_values(
    output_path: Path,
    *,
    module_names: Iterable[str],
    module_options: Mapping[str, Mapping[str, Any]],
    root_dependencies: Mapping[str, Any],
) -> tuple[dict[str, Any], Any]:
    """Return the values dependency sync would write, plus the core entry.

    Each manifest dependency the root table does not declare is resolved
    from its embedded module's Poetry table and cross-module merged
    exactly as the sync resolves and merges it, then wheel substitution
    (both core phases included) predicts the dict the sync writes in
    place of a declared spec.  Embedded declarations are all decoded
    and validated before any wheelhouse collector reads them, and any
    other resolution failure returns no candidates at all — the caller
    fails closed and refuses instead of deferring.
    """
    core_value = root_dependencies.get("quickscale-core")
    pending: dict[str, Any] = {}
    try:
        loaded = _load_embedded_modules(output_path, module_names)
        wheelhouse = _dependency_io._resolve_wheelhouse_dir()
        options_by_name = {
            name: module_options.get(name) or {} for name in module_names
        }
        accepted_candidates: Mapping[str, Path | None] = {}
        wheel_pin_files: Mapping[str, list[Path]] = {}
        if wheelhouse is not None:
            try:
                accepted_candidates = (
                    _dependency_wheel_decision._accepted_lockstep_candidates(
                        _wheel_pin_values(
                            output_path, options_by_name, root_dependencies
                        ),
                        _dependency_wheel_decision._lockstep_spec_values(
                            output_path, options_by_name, root_dependencies
                        ),
                        wheelhouse,
                    )
                )
                wheel_pin_files = _wheel_pin_files(
                    output_path, options_by_name, root_dependencies
                )
            except UnicodeDecodeError as error:
                raise click.ClickException(
                    "Cannot read an embedded dependency declaration under "
                    f"{output_path / 'modules'}: {error}. Repair or "
                    "replace that file, then re-run 'quickscale apply'."
                ) from error
        effective_core = _predicted_core_value(
            output_path,
            core_value,
            wheelhouse=wheelhouse,
            accepted_candidates=accepted_candidates,
            wheel_pin_files=wheel_pin_files,
        )
        for module_name, module_dependencies, manifest in loaded:
            options = module_options.get(module_name) or {}
            for requirement in manifest.dependencies:
                dependency_name = _dependency_io._extract_dependency_name(
                    requirement, module_name
                )
                if dependency_name in root_dependencies:
                    continue
                if _dependency_io._should_skip_manifest_dependency(
                    module_name, dependency_name, options
                ):
                    continue
                declared_value = _resolve_declared_dependency_value(
                    module_name=module_name,
                    dependency_name=dependency_name,
                    module_poetry_dependencies=module_dependencies,
                )
                dependency_value = _predicted_sync_value(
                    dependency_name,
                    declared_value,
                    project_path=output_path,
                    wheelhouse=wheelhouse,
                    accepted_candidates=accepted_candidates,
                    wheel_pin_files=wheel_pin_files,
                )
                _merge_preferred_dependency(pending, dependency_name, dependency_value)
    except (
        _dependency_io.DependencySyncError,
        _loader_errors.ManifestError,
    ):
        return {}, core_value
    return pending, effective_core
