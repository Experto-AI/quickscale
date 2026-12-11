"""
Shared coordinated-release metadata policy for artifact checks.

The release roster in ``scripts/gate_registry.json`` owns membership,
distribution names and publish order.  This module owns the dependency policy
those artifacts must satisfy: a coordinated sibling is named by a supported
version range that admits the release, never by a path or direct reference, and
a range that differs from the source declaration is refused.

Both the pre-publication wheel checker (``check_release_wheel_metadata.py``)
and the release-candidate manifest checker (``release_candidate.py``) consume
these helpers, so the invariant has one implementation for wheels and sdists.
"""

from __future__ import annotations

import tomllib
import zipfile
from pathlib import Path

import workspace_packages
from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

REGISTRY_RELATIVE: Path = Path("scripts/gate_registry.json")
VERSION_RELATIVE: Path = Path("VERSION")
WHEEL_SUFFIX: str = ".whl"
SDIST_SUFFIX: str = ".tar.gz"
METADATA_SUFFIX: str = ".dist-info/METADATA"


class InspectionError(Exception):
    """The roster, version, artifact directory or an artifact is unreadable."""


def read_version(repo_root: Path, explicit: str | None = None) -> str:
    """Return the released version, from *explicit* or ``<repo_root>/VERSION``."""
    if explicit is not None:
        cleaned = explicit.strip()
        if not cleaned:
            raise InspectionError("--version is empty")
        return cleaned
    path = repo_root / VERSION_RELATIVE
    if not path.is_file():
        raise InspectionError(f"VERSION file not found: {path}")
    cleaned = path.read_text(encoding="utf-8").replace("\r", "").strip()
    if not cleaned:
        raise InspectionError(f"VERSION file is empty: {path}")
    return cleaned


def release_roster(repo_root: Path) -> tuple[workspace_packages.Package, ...]:
    """Return the coordinated-release roster in publish order."""
    release = workspace_packages.release_packages(
        workspace_packages.load_packages(repo_root / REGISTRY_RELATIVE)
    )
    if not release:
        raise InspectionError("the workspace roster has no coordinated-release packages")
    return release


def wheel_identity(wheel: Path) -> tuple[str, str]:
    """Return the canonical distribution name and version from a wheel filename."""
    parts = wheel.name.removesuffix(WHEEL_SUFFIX).split("-")
    if len(parts) < 5:
        raise InspectionError(f"cannot read wheel filename: {wheel.name}")
    return canonicalize_name(parts[0]), parts[1]


def wheel_metadata(wheel: Path) -> bytes:
    """Return the single ``*.dist-info/METADATA`` member of *wheel*."""
    try:
        with zipfile.ZipFile(wheel) as archive:
            members = [name for name in archive.namelist() if name.endswith(METADATA_SUFFIX)]
            if len(members) != 1:
                raise InspectionError(
                    f"expected one {METADATA_SUFFIX} member in {wheel.name}, found {len(members)}"
                )
            return archive.read(members[0])
    except (OSError, zipfile.BadZipFile) as exc:
        raise InspectionError(f"cannot read wheel {wheel}: {exc}") from exc


def sdist_identity(sdist: Path) -> tuple[str, str]:
    """Return the canonical distribution name and version from an sdist filename."""
    stem = sdist.name.removesuffix(SDIST_SUFFIX)
    distribution, separator, version = stem.rpartition("-")
    if not separator or not distribution or not version:
        raise InspectionError(f"cannot read sdist filename: {sdist.name}")
    return canonicalize_name(distribution), version


def caret_specifier(release: str) -> SpecifierSet:
    """Return the metadata range Poetry writes for a caret *release* pin."""
    parts = release.split(".")
    if len(parts) not in {2, 3} or not all(part.isdigit() for part in parts):
        raise InspectionError(f"cannot derive a caret range from {release!r}")
    major = int(parts[0])
    if major > 0:
        ceiling = f"{major + 1}.0.0"
    elif len(parts) == 3 and int(parts[1]) > 0:
        ceiling = f"0.{int(parts[1]) + 1}.0"
    elif len(parts) == 3:
        ceiling = f"0.0.{int(parts[2]) + 1}"
    else:
        ceiling = f"0.{int(parts[1]) + 1}"
    return SpecifierSet(f">={release},<{ceiling}")


def source_specifier(value: str, dependency: str) -> SpecifierSet:
    """Return the supported range a source string declares for *dependency*."""
    if value.startswith("^"):
        return caret_specifier(value[1:])
    try:
        return SpecifierSet(value)
    except InvalidSpecifier as exc:
        raise InspectionError(
            f"cannot verify the declared range {value!r} for {dependency}: {exc}"
        ) from exc


def declared_coordinated_dependencies(
    repo_root: Path,
    package: workspace_packages.Package,
    release_names: set[str],
    version: str,
) -> dict[str, SpecifierSet | None]:
    """Map each coordinated dependency *package* declares to its source range."""
    pyproject = repo_root / package.name / "pyproject.toml"
    if not pyproject.is_file():
        raise InspectionError(f"release package has no pyproject.toml: {pyproject}")
    try:
        document = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise InspectionError(f"cannot read {pyproject}: {exc}") from exc
    tool = document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    if not isinstance(dependencies, dict):
        raise InspectionError(f"{pyproject} has no [tool.poetry.dependencies] table")
    declared: dict[str, SpecifierSet | None] = {}
    for name, value in dependencies.items():
        canonical = canonicalize_name(name)
        if canonical not in release_names:
            continue
        if isinstance(value, dict):
            path = value.get("path")
            if isinstance(path, str):
                declared[canonical] = caret_specifier(version)
                continue
            # A url or git source cannot be range-checked here; the artifact
            # side rejects a direct reference for it.
            declared[canonical] = None
            continue
        if isinstance(value, str):
            declared[canonical] = source_specifier(value, canonical)
            continue
        raise InspectionError(f"{pyproject}: cannot read the {canonical} dependency")
    return declared


def requirement_violations(
    artifact: Path,
    raw_requirements: list[str],
    release_names: set[str],
    released: Version,
    version: str,
) -> tuple[list[str], dict[str, SpecifierSet]]:
    """Return coordinated requirement violations and the present ranges."""
    violations: list[str] = []
    present: dict[str, SpecifierSet] = {}
    for raw in raw_requirements:
        try:
            requirement = Requirement(raw)
        except InvalidRequirement as exc:
            violations.append(f"{artifact.name}: unreadable Requires-Dist {raw!r}: {exc}")
            continue
        required = canonicalize_name(requirement.name)
        if required not in release_names:
            continue
        if required in present:
            violations.append(f"{artifact.name}: duplicate coordinated dependency {required}")
            continue
        present[required] = requirement.specifier
        if requirement.url is not None:
            violations.append(
                f"{artifact.name}: {required} is a direct reference, not a version range"
            )
        if requirement.marker is not None:
            violations.append(f"{artifact.name}: {required} carries an environment marker")
        if not str(requirement.specifier):
            violations.append(f"{artifact.name}: {required} carries no version range")
        elif released not in requirement.specifier:
            violations.append(
                f"{artifact.name}: {required} range {requirement.specifier} "
                f"excludes released {version}"
            )
    return violations, present


def declared_violations(
    artifact: Path,
    declared: dict[str, SpecifierSet | None],
    present: dict[str, SpecifierSet],
) -> list[str]:
    """Return violations where a source-declared dependency or range changed."""
    violations: list[str] = []
    for dependency, expected in declared.items():
        actual = present.get(dependency)
        if actual is None:
            violations.append(
                f"{artifact.name}: declared coordinated dependency {dependency} is missing"
            )
            continue
        if expected is not None and str(actual) != str(expected):
            violations.append(
                f"{artifact.name}: {dependency} range {actual} does not match the "
                f"declared policy {expected}"
            )
    return violations


def parse_released_version(version: str) -> Version:
    """Return *version* as a comparable release, refusing an invalid value."""
    try:
        return Version(version)
    except InvalidVersion as exc:
        raise InspectionError(f"not a valid released version: {version!r}") from exc


def canonical_names(release: tuple[workspace_packages.Package, ...]) -> set[str]:
    """Return the canonical distribution names of *release*."""
    return {canonicalize_name(package.distribution) for package in release}
