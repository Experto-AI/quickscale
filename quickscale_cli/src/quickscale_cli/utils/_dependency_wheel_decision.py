"""One accepted-candidate decision per lockstep distribution for dependency sync.

Implementation detail of
:mod:`quickscale_cli.utils.module_dependency_sync`; that module re-exports
every name defined here (Module Conventions rule 28), so existing import
paths and test patch targets keep working.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping

import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_cli.utils._dependency_write as _dependency_write


def _wheel_distribution_version(filename: str, distribution_name: str) -> str | None:
    """Return the version component of a wheel for *distribution_name*."""
    if not filename.endswith(".whl"):
        return None
    parts = filename[: -len(".whl")].split("-")
    if len(parts) < 5:
        return None
    if (
        re.sub(r"[-_.]+", "_", parts[0]).lower()
        != re.sub(r"[-_.]+", "_", distribution_name).lower()
    ):
        return None
    return parts[1]


def _version_satisfies_bounded_pin(version: str, pin: str) -> bool:
    """Return whether *version* falls inside a ``>=floor,<ceiling`` pin."""
    match = re.fullmatch(
        r">=\s*([0-9]+(?:\.[0-9]+)*)\s*,\s*<\s*([0-9]+(?:\.[0-9]+)*)",
        pin.strip(),
    )
    if match is None:
        return False
    try:
        candidate = tuple(int(part) for part in version.split("."))
        floor = tuple(int(part) for part in match.group(1).split("."))
        ceiling = tuple(int(part) for part in match.group(2).split("."))
    except ValueError:
        return False
    if len(candidate) < len(floor):
        candidate = candidate + (0,) * (len(floor) - len(candidate))
    return floor <= candidate < ceiling


_BOUNDED_SPEC_PATTERN = re.compile(
    r"^>=\s*[0-9]+(?:\.[0-9]+)*\s*,\s*<[0-9]+(?:\.[0-9]+)*$"
)


def _spec_allows_candidate(raw_version: str, spec: str) -> bool:
    """Return whether a bounded version spec admits the candidate version."""
    if _BOUNDED_SPEC_PATTERN.match(spec.strip()) is None:
        return True
    return _version_satisfies_bounded_pin(raw_version, spec)


def _lockstep_collector_values(
    project_path: Path,
    module_options_by_name: Mapping[str, Mapping[str, Any] | None],
    project_dependencies: Mapping[str, Any],
) -> dict[str, Path]:
    """Resolve each module's install path once for lockstep pin collection."""
    installs: dict[str, Path] = {}
    for module_name in sorted(module_options_by_name):
        install_path = _dependency_io.resolve_embedded_module_install_path(
            project_path, module_name
        )
        if install_path is not None:
            installs[module_name] = install_path
    return installs


def _lockstep_spec_values(
    project_path: Path,
    module_options_by_name: Mapping[str, Mapping[str, Any] | None],
    project_dependencies: Mapping[str, Any],
) -> dict[str, list[str]]:
    """Collect string version specs per lockstep distribution (root + modules)."""
    specs: dict[str, list[str]] = {}
    for dependency_name in ("quickscale-core", "quickscale-ui"):
        root_value = project_dependencies.get(dependency_name)
        if isinstance(root_value, str):
            specs.setdefault(dependency_name, []).append(root_value)
    for install_path in _lockstep_collector_values(
        project_path, module_options_by_name, project_dependencies
    ).values():
        module_pyproject_path = install_path / "pyproject.toml"
        module_dependencies = _dependency_io._load_poetry_dependencies(
            module_pyproject_path,
            _dependency_io._load_toml_file(module_pyproject_path),
        )
        for dependency_name in ("quickscale-core", "quickscale-ui"):
            value = module_dependencies.get(dependency_name)
            if isinstance(value, str):
                specs.setdefault(dependency_name, []).append(value)
    return specs


def _wheel_pin_files(
    project_path: Path,
    module_options_by_name: Mapping[str, Mapping[str, Any] | None],
    project_dependencies: Mapping[str, Any],
) -> dict[str, list[Path]]:
    """Return on-disk pinned wheel files per lockstep distribution."""
    files: dict[str, list[Path]] = {}
    for dependency_name in ("quickscale-core", "quickscale-ui"):
        pinned = _dependency_write._pinned_wheel_file(
            project_path, project_dependencies.get(dependency_name), dependency_name
        )
        if pinned is not None:
            files.setdefault(dependency_name, []).append(pinned)
    for install_path in _lockstep_collector_values(
        project_path, module_options_by_name, project_dependencies
    ).values():
        module_pyproject_path = install_path / "pyproject.toml"
        module_dependencies = _dependency_io._load_poetry_dependencies(
            module_pyproject_path,
            _dependency_io._load_toml_file(module_pyproject_path),
        )
        for dependency_name in ("quickscale-core", "quickscale-ui"):
            pinned = _dependency_write._pinned_wheel_file(
                install_path, module_dependencies.get(dependency_name), dependency_name
            )
            if pinned is not None:
                files.setdefault(dependency_name, []).append(pinned)
    return files


def _accepted_lockstep_candidates(
    wheel_pins: Mapping[str, list[Any]],
    spec_values: Mapping[str, list[str]],
    wheelhouse: Path | None,
) -> dict[str, Path | None]:
    """Compute the one accepted staged candidate per lockstep distribution, if any.

    A candidate is accepted only when it orders at or after every
    existing wheel pin and satisfies every bounded version spec already
    declared for the distribution — root spec entries and newly added
    wheel references consume this same decision.
    """
    accepted: dict[str, Path | None] = {}
    for dependency_name in ("quickscale-core", "quickscale-ui"):
        candidate = _dependency_write._accepted_candidate_wheel(
            dependency_name, wheel_pins.get(dependency_name, []), wheelhouse
        )
        if candidate is not None:
            raw_version = _dependency_write._wheel_filename_version(candidate.name)
            if raw_version is None or not all(
                _spec_allows_candidate(raw_version, spec)
                for spec in spec_values.get(dependency_name, [])
            ):
                candidate = None
        accepted[dependency_name] = candidate
    return accepted


def _rejected_lockstep_candidates(
    accepted_candidates: Mapping[str, Path | None],
    wheelhouse: Path | None,
) -> frozenset[str]:
    """Return distributions whose present staged candidate was rejected.

    A missing or ambiguous wheelhouse is not a rejection: those cases
    keep the resolver's fail-hard behaviour.  Only exactly one staged
    candidate that the per-distribution decision declined counts here.
    """
    return frozenset(
        dependency_name
        for dependency_name, candidate in accepted_candidates.items()
        if candidate is None
        and len(_dependency_write._wheelhouse_candidates(dependency_name, wheelhouse))
        == 1
    )
