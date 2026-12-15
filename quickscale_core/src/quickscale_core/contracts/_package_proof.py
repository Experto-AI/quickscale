"""Lockstep-pin proof for generated-project contract package steps.

A ``package`` step changes no project file: the fix ships inside
``quickscale-core``, so its proof is the project's declared lockstep pin.  This
sibling reads that pin and compares its floor with the step's declared
``package_minimum``.  The public adoption-check facade re-exports these names
from this defining module (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable
from pathlib import Path

from quickscale_core.manifest.schema import ProjectContractStep
from quickscale_core.utils.regular_file import (
    ProjectInputError,
    read_regular_bytes,
)

_CORE_DEPENDENCY_NAME = "quickscale-core"
_DEPENDENCY_VERSION_RE = re.compile(r"(\d+(?:\.\d+)*)")
_SOURCE_VERSION_RE = re.compile(r"""__version__\s*=\s*["']([^"']+)["']""")
_LOWER_BOUND_PREFIXES = (">=", ">", "==", "^", "~")


def _version_tuple(version: str) -> tuple[int, int, int] | None:
    """Parse a dotted version into a padded three-part tuple, or ``None``."""
    match = _DEPENDENCY_VERSION_RE.match(version.strip())
    if match is None:
        return None
    parts = [int(part) for part in match.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return parts[0], parts[1], parts[2]


def _pin_floor(spec: str) -> str | None:
    """Return the lowest version a Poetry version string admits, or ``None``.

    Only a lower bound is a floor: ``>=0.90.0,<0.91.0``, ``^0.90.0``,
    ``~0.90``, and a bare ``0.90.0`` all floor at 0.90.0, while an upper bound
    alone or a wildcard proves nothing.  The highest lower bound wins, so a
    pin with several floors never understates the declared version.
    """
    floors: list[tuple[int, int, int]] = []
    for clause in spec.split(","):
        clause = clause.strip()
        if not clause or clause.startswith(("!=", "<")):
            continue
        if clause.startswith(_LOWER_BOUND_PREFIXES):
            match = _DEPENDENCY_VERSION_RE.search(clause)
        elif _DEPENDENCY_VERSION_RE.fullmatch(clause):
            match = _DEPENDENCY_VERSION_RE.fullmatch(clause)
        else:
            match = None
        if match is None:
            continue
        parsed = _version_tuple(match.group(1))
        if parsed is not None:
            floors.append(parsed)
    if not floors:
        return None
    floor = max(floors)
    return ".".join(str(part) for part in floor)


def _wheel_version(wheel_path: Path) -> str | None:
    """Return the version component of a wheel filename, or ``None``."""
    parts = wheel_path.name.split("-")
    if len(parts) < 2 or _version_tuple(parts[1]) is None:
        return None
    return parts[1]


def _source_version(source_path: Path) -> str | None:
    """Return a local ``quickscale_core`` source tree's version, or ``None``."""
    candidates = (
        source_path / "version.py",
        source_path / "_version.py",
        source_path / "quickscale_core" / "version.py",
        source_path / "quickscale_core" / "_version.py",
        source_path / "src" / "quickscale_core" / "version.py",
        source_path / "src" / "quickscale_core" / "_version.py",
    )
    for candidate in candidates:
        try:
            payload = read_regular_bytes(candidate)
        except ProjectInputError:
            continue
        if payload is None:
            continue
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            continue
        match = _SOURCE_VERSION_RE.search(text)
        if match is not None:
            return match.group(1)
    return None


def declared_core_version(project_path: Path) -> str | None:
    """Return the project's declared ``quickscale-core`` pin floor.

    The generated project declares one bounded lockstep pin in
    ``pyproject.toml``.  A package-only step is proven by that pin: it names
    the installed ``quickscale-core`` release family with no project-file
    evidence to verify.  A local wheel or source path is read for its version.
    A missing, malformed, or floorless pin returns ``None``, so an
    unverifiable dependency never satisfies a package step.
    """
    pyproject_path = project_path / "pyproject.toml"
    try:
        payload = read_regular_bytes(pyproject_path)
    except ProjectInputError:
        return None
    if payload is None:
        return None
    try:
        data = tomllib.loads(payload.decode("utf-8"))
    except UnicodeDecodeError, tomllib.TOMLDecodeError:
        return None

    tool = data.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    if not isinstance(dependencies, dict):
        return None

    declared = dependencies.get(_CORE_DEPENDENCY_NAME)
    if isinstance(declared, str):
        return _pin_floor(declared)
    if isinstance(declared, dict):
        path_value = declared.get("path")
        if not isinstance(path_value, str) or not path_value:
            return None
        dependency_path = Path(path_value)
        if not dependency_path.is_absolute():
            dependency_path = project_path / dependency_path
        if dependency_path.suffix.lower() == ".whl":
            return _wheel_version(dependency_path)
        return _source_version(dependency_path)
    return None


def package_step_satisfied(step: ProjectContractStep, project_path: Path) -> bool:
    """Return whether the installed pin carries a package-only step's change.

    A step of any other class is never satisfied by the pin, and a package
    step without a declared minimum proves nothing.
    """
    if step.step_class != "package" or step.package_minimum is None:
        return False
    declared = declared_core_version(project_path)
    declared_version = _version_tuple(declared) if declared is not None else None
    required_version = _version_tuple(step.package_minimum)
    if declared_version is None or required_version is None:
        return False
    return declared_version >= required_version


def satisfied_package_step_ids(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
) -> tuple[str, ...]:
    """Return the package-only steps the project's installed pin proves."""
    return tuple(
        step.id for step in steps if package_step_satisfied(step, project_path)
    )
