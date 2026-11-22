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
import zipfile
from email.parser import BytesParser
from email.policy import compat32
from pathlib import Path
from typing import Any

import workspace_packages
from _release_metadata import (
    REGISTRY_RELATIVE,
    WHEEL_SUFFIX,
    canonical_names,
    declared_coordinated_dependencies,
    declared_violations,
    parse_released_version,
    read_version,
    requirement_violations,
    wheel_identity,
)
from _release_metadata import (
    InspectionError as _InspectionError,
)
from packaging.utils import canonicalize_name

DIST_DIR_RELATIVE: Path = Path("dist")
METADATA_SUFFIX: str = ".dist-info/METADATA"


def _release_wheels(
    dist_dir: Path, release: tuple[workspace_packages.Package, ...]
) -> dict[str, Path]:
    """Return one wheel path for every released distribution, keyed canonically."""
    if not dist_dir.is_dir():
        raise _InspectionError(f"distribution directory not found: {dist_dir}")
    expected: dict[str, workspace_packages.Package] = {
        canonicalize_name(package.distribution): package for package in release
    }
    if not expected:
        raise _InspectionError("the workspace roster has no coordinated-release packages")
    found: dict[str, Path] = {}
    for wheel in sorted(dist_dir.glob(f"*{WHEEL_SUFFIX}")):
        name, _version = wheel_identity(wheel)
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


def _identity_violations(wheel: Path, expected_name: str, message: Any, version: str) -> list[str]:
    """Return violations in the wheel's identity fields."""
    violations: list[str] = []
    _distribution, filename_version = wheel_identity(wheel)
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


def _collect_violations(
    wheels: dict[str, Path],
    release: tuple[workspace_packages.Package, ...],
    version: str,
    repo_root: Path,
) -> list[str]:
    """Return deterministic metadata violations across the release wheels."""
    released = parse_released_version(version)
    release_names = canonical_names(release)
    release_by_name: dict[str, workspace_packages.Package] = {
        canonicalize_name(package.distribution): package for package in release
    }
    violations: list[str] = []
    for name in sorted(wheels):
        wheel = wheels[name]
        package = release_by_name[name]
        declared = declared_coordinated_dependencies(repo_root, package, release_names, version)
        message = BytesParser(policy=compat32).parsebytes(_wheel_metadata(wheel))
        violations.extend(_identity_violations(wheel, name, message, version))
        range_violations, present = requirement_violations(
            wheel,
            message.get_all("Requires-Dist", []),
            release_names,
            released,
            version,
        )
        violations.extend(range_violations)
        violations.extend(declared_violations(wheel, declared, present))
    return violations


def collect_release_violations(repo_root: Path, dist_dir: Path, version: str) -> list[str]:
    """
    Return coordinated-wheel violations for *dist_dir* in *repo_root*.

    Raises :class:`InspectionError` when the roster, distribution directory or
    a release wheel cannot be inspected.  The release-candidate checker calls
    this so wheels and sdists share one requirement policy.
    """
    release = workspace_packages.release_packages(
        workspace_packages.load_packages(repo_root / REGISTRY_RELATIVE)
    )
    wheels = _release_wheels(dist_dir, release)
    return _collect_violations(wheels, release, version, repo_root)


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
        version = read_version(repo_root, args.version)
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
