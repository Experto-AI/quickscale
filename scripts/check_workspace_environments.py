#!/usr/bin/env python3
"""
Check the root-only Poetry environment policy across the workspace.

Every workspace member in ``scripts/gate_registry.json`` shares the repository
root Poetry environment.  A nested ``.venv`` at a member root or one directory
below it, or a member without the ``poetry.toml`` that disables local
environment creation, makes Poetry resolve a different dependency set.  The
roster names the members and its ``environment`` exclusions name the
intentional exceptions (today the independently built devtools distribution),
so a newly registered member is checked without editing this script.  The
embedded module workspace is scanned as one additional root because its
packages are not part of the top-level roster.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tomllib
from collections.abc import Iterable, Sequence
from pathlib import Path, PurePosixPath

import workspace_packages as roster

ROOT = Path(__file__).resolve().parent.parent
MODULE_WORKSPACE = roster.MODULE_WORKSPACE
CONTROL_FILE = "poetry.toml"
CONTROL_SECTION = "virtualenvs"
CONTROL_KEY = "create"


def _selected(packages: Iterable[roster.Package] | None) -> tuple[roster.Package, ...]:
    return tuple(packages) if packages is not None else roster.load_packages()


def environment_packages(
    packages: Iterable[roster.Package] | None = None,
) -> tuple[roster.Package, ...]:
    """Return the roster packages subject to the root-only environment policy."""
    return tuple(
        package for package in _selected(packages) if "environment" not in package.excluded_from
    )


def environment_directories(
    packages: Iterable[roster.Package] | None = None,
) -> tuple[str, ...]:
    """Return the scanned member roots plus the embedded module workspace."""
    members = list(roster.environment_roots(packages))
    if MODULE_WORKSPACE not in members:
        members.append(MODULE_WORKSPACE)
    return tuple(members)


def _safe_member_root(root: Path, member: str) -> Path | None:
    """Return a member root strictly inside *root*, or None for an unsafe path."""
    path = PurePosixPath(member)
    if path.is_absolute() or not path.parts or path.parts[0] in {".", ".."}:
        return None
    member_root = root / path
    try:
        resolved_root = root.resolve()
        resolved_member = member_root.resolve()
        resolved_member.relative_to(resolved_root)
    except OSError, ValueError:
        return None
    if resolved_member == resolved_root:
        return None
    return member_root


def unsafe_environment_sources(
    root: Path = ROOT,
    packages: Iterable[roster.Package] | None = None,
) -> tuple[str, ...]:
    """Return eligible package sources that do not name a safe member root."""
    unsafe: list[str] = []
    for package in environment_packages(packages):
        member = package.source.split("/", 1)[0]
        if _safe_member_root(root, member) is None:
            unsafe.append(package.source)
    return tuple(unsafe)


def nested_environment_paths(
    root: Path = ROOT,
    packages: Iterable[roster.Package] | None = None,
) -> tuple[Path, ...]:
    """
    Return nested ``.venv`` directories under every scanned root.

    The scan covers each member root and its immediate children.  It never
    descends through a symlinked member or child directory, and it skips a
    source path that does not name a member strictly inside the checkout.  A
    ``.venv`` that is itself a symlink is reported; cleanup unlinks the link,
    never its target.
    """
    paths: list[Path] = []
    for member in environment_directories(packages):
        member_root = _safe_member_root(root, member)
        if member_root is None or member_root.is_symlink() or not member_root.is_dir():
            continue
        direct = member_root / ".venv"
        if direct.is_dir():
            paths.append(direct)
        for child in member_root.iterdir():
            if child.is_symlink() or not child.is_dir():
                continue
            candidate = child / ".venv"
            if candidate.is_dir():
                paths.append(candidate)
    return tuple(sorted(paths))


def embedded_module_directories(root: Path = ROOT) -> tuple[Path, ...]:
    """Return the embedded module package directories that carry a manifest."""
    module_root = root / MODULE_WORKSPACE
    if not module_root.is_dir():
        return ()
    return tuple(sorted(path.parent for path in module_root.glob("*/pyproject.toml")))


def _control_is_current(control: Path) -> bool:
    """Return whether *control* disables local Poetry environment creation."""
    try:
        data = tomllib.loads(control.read_text(encoding="utf-8"))
    except OSError, tomllib.TOMLDecodeError:
        return False
    virtualenvs = data.get(CONTROL_SECTION)
    return isinstance(virtualenvs, dict) and virtualenvs.get(CONTROL_KEY) is False


def missing_environment_controls(
    root: Path = ROOT,
    packages: Iterable[roster.Package] | None = None,
) -> tuple[Path, ...]:
    """Return eligible members without ``[virtualenvs] create = false``."""
    missing: list[Path] = []
    for package in environment_packages(packages):
        member_root = _safe_member_root(root, package.source.split("/", 1)[0])
        if member_root is None:
            continue
        control = member_root / CONTROL_FILE
        if not _control_is_current(control):
            missing.append(control)
    missing.extend(
        module / CONTROL_FILE
        for module in embedded_module_directories(root)
        if not _control_is_current(module / CONTROL_FILE)
    )
    return tuple(missing)


def check_workspace_environments(
    root: Path = ROOT,
    packages: Iterable[roster.Package] | None = None,
) -> list[str]:
    """Return every root-only environment policy finding."""
    errors: list[str] = [
        f"unsafe workspace source: {source!r} must stay inside the checkout"
        for source in unsafe_environment_sources(root, packages)
    ]
    for path in nested_environment_paths(root, packages):
        errors.append(
            "stale nested Poetry environment: "
            f"{path.relative_to(root)} (use the repository root .venv)"
        )
    for path in missing_environment_controls(root, packages):
        errors.append(
            f"missing root-only Poetry control: {path.relative_to(root)} must set "
            f"[{CONTROL_SECTION}] {CONTROL_KEY} = false"
        )
    return errors


def clean_nested_environments(
    root: Path = ROOT,
    packages: Iterable[roster.Package] | None = None,
) -> tuple[Path, ...]:
    """Remove every reported nested environment and return the removed paths."""
    removed: list[Path] = []
    for path in nested_environment_paths(root, packages):
        if path.is_symlink():
            path.unlink()
        else:
            shutil.rmtree(path)
        removed.append(path)
        print(f"  REMOVED: {path.relative_to(root)}")
    return tuple(removed)


def _report(errors: Sequence[str]) -> int:
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for the roster-derived environment check."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--registry", type=Path, default=roster.DEFAULT_REGISTRY)
    parser.add_argument(
        "--clean",
        action="store_true",
        help="remove every reported nested environment before reporting",
    )
    args = parser.parse_args(argv)
    try:
        packages = roster.load_packages(args.registry)
    except roster.RosterError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    if args.clean:
        clean_nested_environments(args.root, packages)
    return _report(check_workspace_environments(args.root, packages))


if __name__ == "__main__":
    raise SystemExit(main())
