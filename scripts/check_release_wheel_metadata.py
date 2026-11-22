#!/usr/bin/env python3
"""
Verify coordinated-release wheel metadata before publication.

The release-only rewrite that makes sibling packages installable is applied by
``scripts/prepare_publish.py`` when it stages the manual publish packages from
the workspace roster (``scripts/gate_registry.json``).  A wheel can still reach
an index with a path or direct reference, or with a range that excludes the
version being published, so this check inspects the artifact clients actually
receive.

For every coordinated-release distribution it requires exactly one built wheel,
the released ``Version`` in its METADATA, and for every coordinated sibling it
declares (a distribution with a ``release_order``) a version range that matches
the source-declared supported range and admits the released version.  It also
requires every coordinated dependency the checked tree's package
``pyproject.toml`` declares to appear in that package's wheel, so a builder
cannot silently drop a supported pin.  Unrelated dependencies are left to their
own policy.

Usage:
    python scripts/check_release_wheel_metadata.py [--dist-dir PATH]
        [--version VERSION] [REPO_ROOT]

``--dist-dir`` defaults to ``<REPO_ROOT>/dist``; ``--version`` defaults to the
trimmed ``<REPO_ROOT>/VERSION``.

Exit codes:
    0 - every coordinated release wheel carries valid coordinated metadata
    1 - a coordinated requirement is a direct reference, has no range, or its
        range excludes the released version, or a wheel's version disagrees
    2 - the distribution directory, roster, VERSION or a wheel could not be
        inspected (fail closed)
"""

from __future__ import annotations

import argparse
import os
import sys
import tomllib
import zipfile
from email.parser import BytesParser
from email.policy import compat32
from pathlib import Path
from typing import Any

import workspace_packages
from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

DIST_DIR_RELATIVE: Path = Path("dist")
REGISTRY_RELATIVE: Path = Path("scripts/gate_registry.json")
VERSION_RELATIVE: Path = Path("VERSION")
METADATA_SUFFIX: str = ".dist-info/METADATA"
WHEEL_SUFFIX: str = ".whl"


class _InspectionError(Exception):
    """The roster, version, distribution directory or a wheel is unreadable."""


def _read_version(repo_root: Path, explicit: str | None) -> str:
    """Return the released version, from *explicit* or ``<repo_root>/VERSION``."""
    if explicit is not None:
        cleaned = explicit.strip()
        if not cleaned:
            raise _InspectionError("--version is empty")
        return cleaned
    path = repo_root / VERSION_RELATIVE
    if not path.is_file():
        raise _InspectionError(f"VERSION file not found: {path}")
    cleaned = path.read_text(encoding="utf-8").replace("\r", "").strip()
    if not cleaned:
        raise _InspectionError(f"VERSION file is empty: {path}")
    return cleaned


def _wheel_identity(wheel: Path) -> tuple[str, str]:
    """Return the canonical distribution name and version from a wheel filename."""
    parts = wheel.name.removesuffix(WHEEL_SUFFIX).split("-")
    if len(parts) < 5:
        raise _InspectionError(f"cannot read wheel filename: {wheel.name}")
    return canonicalize_name(parts[0]), parts[1]


def _release_wheels(
    dist_dir: Path, release: tuple[workspace_packages.Package, ...]
) -> dict[str, Path]:
    """Return one wheel path for every released distribution, keyed canonically."""
    if not dist_dir.is_dir():
        raise _InspectionError(f"distribution directory not found: {dist_dir}")
    expected = {canonicalize_name(package.distribution): package for package in release}
    if not expected:
        raise _InspectionError("the workspace roster has no coordinated-release packages")
    found: dict[str, Path] = {}
    for wheel in sorted(dist_dir.glob(f"*{WHEEL_SUFFIX}")):
        name, _version = _wheel_identity(wheel)
        if name not in expected:
            continue
        if name in found:
            raise _InspectionError(
                f"expected exactly one {expected[name].distribution} wheel in {dist_dir}; "
                f"found {found[name].name} and {wheel.name}"
            )
        found[name] = wheel
    missing = [expected[name].distribution for name in sorted(set(expected) - set(found))]
    if missing:
        raise _InspectionError(f"no release wheel for: {', '.join(missing)} in {dist_dir}")
    return found


def _wheel_metadata(wheel: Path) -> bytes:
    """Return the single ``*.dist-info/METADATA`` member of *wheel*."""
    try:
        with zipfile.ZipFile(wheel) as archive:
            members = [name for name in archive.namelist() if name.endswith(METADATA_SUFFIX)]
            if len(members) != 1:
                raise _InspectionError(
                    f"expected one {METADATA_SUFFIX} member in {wheel.name}, found {len(members)}"
                )
            return archive.read(members[0])
    except (OSError, zipfile.BadZipFile) as exc:
        raise _InspectionError(f"cannot read wheel {wheel}: {exc}") from exc


def _caret_specifier(release: str) -> SpecifierSet:
    """Return the metadata range Poetry writes for a caret *release* pin."""
    parts = release.split(".")
    if len(parts) not in {2, 3} or not all(part.isdigit() for part in parts):
        raise _InspectionError(f"cannot derive a caret range from {release!r}")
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


def _source_specifier(value: str, dependency: str) -> SpecifierSet:
    """Return the supported range a source string declares for *dependency*."""
    if value.startswith("^"):
        return _caret_specifier(value[1:])
    try:
        return SpecifierSet(value)
    except InvalidSpecifier as exc:
        raise _InspectionError(
            f"cannot verify the declared range {value!r} for {dependency}: {exc}"
        ) from exc


def _declared_coordinated_dependencies(
    repo_root: Path,
    package: workspace_packages.Package,
    release_names: set[str],
    version: str,
) -> dict[str, SpecifierSet | None]:
    """Map each coordinated dependency *package* declares to its source range."""
    pyproject = repo_root / package.name / "pyproject.toml"
    if not pyproject.is_file():
        raise _InspectionError(f"release package has no pyproject.toml: {pyproject}")
    try:
        document = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise _InspectionError(f"cannot read {pyproject}: {exc}") from exc
    tool = document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    if not isinstance(dependencies, dict):
        raise _InspectionError(f"{pyproject} has no [tool.poetry.dependencies] table")
    declared: dict[str, SpecifierSet | None] = {}
    for name, value in dependencies.items():
        canonical = canonicalize_name(name)
        if canonical not in release_names:
            continue
        if isinstance(value, dict):
            path = value.get("path")
            if isinstance(path, str):
                declared[canonical] = _caret_specifier(version)
                continue
            # A url or git source cannot be range-checked here; the artifact
            # side rejects a direct reference for it.
            declared[canonical] = None
            continue
        if isinstance(value, str):
            declared[canonical] = _source_specifier(value, canonical)
            continue
        raise _InspectionError(f"{pyproject}: cannot read the {canonical} dependency")
    return declared


def _identity_violations(wheel: Path, expected_name: str, message: Any, version: str) -> list[str]:
    """Return violations in the wheel's identity fields."""
    violations: list[str] = []
    _distribution, filename_version = _wheel_identity(wheel)
    if filename_version != version:
        violations.append(
            f"{wheel.name}: filename version {filename_version} != released {version}"
        )
    metadata_name = canonicalize_name((message.get("Name") or "").strip())
    if metadata_name != expected_name:
        violations.append(
            f"{wheel.name}: metadata name {metadata_name or '(missing)'} "
            f"!= wheel distribution {expected_name}"
        )
    metadata_version = (message.get("Version") or "").strip()
    if metadata_version != version:
        violations.append(
            f"{wheel.name}: metadata version {metadata_version or '(missing)'} "
            f"!= released {version}"
        )
    return violations


def _requirement_violations(
    wheel: Path,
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
            violations.append(f"{wheel.name}: unreadable Requires-Dist {raw!r}: {exc}")
            continue
        required = canonicalize_name(requirement.name)
        if required not in release_names:
            continue
        if required in present:
            violations.append(f"{wheel.name}: duplicate coordinated dependency {required}")
            continue
        present[required] = requirement.specifier
        if requirement.url is not None:
            violations.append(
                f"{wheel.name}: {required} is a direct reference, not a version range"
            )
        if requirement.marker is not None:
            violations.append(f"{wheel.name}: {required} carries an environment marker")
        if not str(requirement.specifier):
            violations.append(f"{wheel.name}: {required} carries no version range")
        elif released not in requirement.specifier:
            violations.append(
                f"{wheel.name}: {required} range {requirement.specifier} "
                f"excludes released {version}"
            )
    return violations, present


def _declared_violations(
    wheel: Path,
    declared: dict[str, SpecifierSet | None],
    present: dict[str, SpecifierSet],
) -> list[str]:
    """Return violations where a source-declared dependency or range changed."""
    violations: list[str] = []
    for dependency, expected in declared.items():
        actual = present.get(dependency)
        if actual is None:
            violations.append(
                f"{wheel.name}: declared coordinated dependency {dependency} is missing"
            )
            continue
        if expected is not None and str(actual) != str(expected):
            violations.append(
                f"{wheel.name}: {dependency} range {actual} does not match the "
                f"declared policy {expected}"
            )
    return violations


def _collect_violations(
    wheels: dict[str, Path],
    release: tuple[workspace_packages.Package, ...],
    version: str,
    repo_root: Path,
) -> list[str]:
    """Return deterministic metadata violations across the release wheels."""
    try:
        released = Version(version)
    except InvalidVersion as exc:
        raise _InspectionError(f"not a valid released version: {version!r}") from exc
    release_names = {canonicalize_name(package.distribution) for package in release}
    release_by_name = {canonicalize_name(package.distribution): package for package in release}
    violations: list[str] = []
    for name in sorted(wheels):
        wheel = wheels[name]
        package = release_by_name[name]
        declared = _declared_coordinated_dependencies(repo_root, package, release_names, version)
        message = BytesParser(policy=compat32).parsebytes(_wheel_metadata(wheel))
        violations.extend(_identity_violations(wheel, name, message, version))
        requirement_violations, present = _requirement_violations(
            wheel,
            message.get_all("Requires-Dist", []),
            release_names,
            released,
            version,
        )
        violations.extend(requirement_violations)
        violations.extend(_declared_violations(wheel, declared, present))
    return violations


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check coordinated-release wheel dependency metadata.",
    )
    parser.add_argument(
        "--dist-dir",
        type=str,
        default=None,
        help="Directory holding the built wheels (default: <REPO_ROOT>/dist)",
    )
    parser.add_argument(
        "--version",
        type=str,
        default=None,
        help="Released version to verify (default: <REPO_ROOT>/VERSION)",
    )
    parser.add_argument(
        "repo_root",
        nargs="?",
        type=str,
        default=None,
        help="Repository root path (default: cwd or REPO_ROOT env)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the release wheel metadata check and return an exit code."""
    args = _parse_args(argv)
    repo_root = (
        Path(args.repo_root).resolve()
        if args.repo_root
        else Path(os.environ.get("REPO_ROOT", os.getcwd())).resolve()
    )
    dist_dir = Path(args.dist_dir).resolve() if args.dist_dir else repo_root / DIST_DIR_RELATIVE

    try:
        version = _read_version(repo_root, args.version)
        release = workspace_packages.release_packages(
            workspace_packages.load_packages(repo_root / REGISTRY_RELATIVE)
        )
        wheels = _release_wheels(dist_dir, release)
        violations = _collect_violations(wheels, release, version, repo_root)
    except (_InspectionError, workspace_packages.RosterError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"ERROR: I/O error: {exc}", file=sys.stderr)
        return 2

    if violations:
        print(f"Coordinated dependency violations in {dist_dir}:")
        for violation in violations:
            print(f"  {violation}")
        print(
            f"\n{len(violations)} violation(s) found.\n"
            "Release wheels must name every coordinated sibling by a supported "
            "version range; publish only after scripts/prepare_publish.py has "
            "staged the metadata and this check passes."
        )
        return 1

    print(
        f"{len(wheels)} release wheel(s) carry supported coordinated dependency "
        f"ranges for {version}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
