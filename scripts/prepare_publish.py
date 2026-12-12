"""
Repo-local helper for safely staging pyproject metadata for a release build.

This module replaces the unsafe ``sed``-based pyproject rewriting that
historically lived inline in ``scripts/publish.sh`` and the developer wheel
stations. It performs the same preparation those scripts attempted, but it:

* Reads ``pyproject.toml`` using the stdlib :mod:`tomllib` parser and
  validates that the original file is well-formed before editing.
* Applies targeted in-place text edits that preserve the original TOML
  layout (formatting, comments, ordering).
* Re-parses the rewritten content to confirm it is still valid TOML before
  writing it to disk, so a broken edit can never overwrite a working
  ``pyproject.toml``.
* Keeps the original file as a ``.backup`` sibling so the workflow stays
  reversible via :func:`restore_pyproject` / :func:`restore_all`, and never
  overwrites an outstanding backup: a retried prepare either reuses it or
  refuses a file that no longer matches the backed-up original.
* Publishes the backup and the prepared file through same-directory temporary
  files and one atomic replacement, so an interrupted write leaves the
  original bytes intact and a retry can consume the retained backup.
* Refuses a symlinked ``pyproject.toml``: every caller stages metadata it can
  own, and writing through a link would mutate the link's target.

The helper only relies on the Python standard library. The publish script,
the E2E wheel build, the global-install station and the installed-wheel
provisioner are expected to invoke it as
``python scripts/prepare_publish.py ...``; a roster change therefore reaches
every wheel consumer through this one policy rather than a per-station
selector.

Maintainer-only publishing contract
-----------------------------------
This helper, with ``scripts/publish.sh``, stages only the coordinated public
release packages from the workspace roster (``scripts/gate_registry.json``):
entries with a ``release_order``, lowest first.  :data:`DEFAULT_PACKAGES` is
derived from that roster, so membership edits the roster only.

``quickscale_devtools`` is intentionally excluded: its roster entry has no
``release_order``, so no station selects or rewrites it.  Distribute it alone
from ``quickscale_devtools/`` with ``poetry build`` and ``poetry publish``,
resolving its ``quickscale-core`` path dependency manually as
``quickscale_devtools/README.md`` and its ``pyproject.toml`` comment describe.
A recurring need means giving its roster entry a ``release_order`` and updating
that documentation; the rewrite policy then follows the roster with no edit
here.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import tomllib
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Final

import workspace_packages
from _prepare_publish_toml import (
    CoordinatedPackage,
    PreparePublishError,
    _prepare_toml_content,
    _validate_toml_text,
)

# ---------------------------------------------------------------------------
# Public constants
# ---------------------------------------------------------------------------

# Publish packages in dependency order, derived from the workspace roster.
# ``release_order`` owns membership and sequencing; ``quickscale_devtools`` is
# not here because its roster entry has none.  See the module docstring's
# "Maintainer-only publishing contract" section before giving it one.
DEFAULT_PACKAGES: Final[tuple[str, ...]] = workspace_packages.release_directories()


def coordinated_packages(
    packages: Iterable[workspace_packages.Package] | None = None,
) -> tuple[CoordinatedPackage, ...]:
    """
    Return the coordinated-dependency policy derived from the release roster.

    Membership, directory and distribution names come from the workspace
    roster (``scripts/gate_registry.json``); no publish-time sibling list is
    kept here.  A ``{path = "../<directory>"}`` dependency that names one of
    these entries is a coordinated sibling, so :func:`prepare_pyproject`
    rewrites it to the released caret constraint.  A path dependency that
    names no roster entry is left untouched, exactly like every other
    maintainer-managed dependency.
    """
    selected = tuple(packages) if packages is not None else workspace_packages.release_packages()
    return tuple(
        CoordinatedPackage(directory=package.name, distribution=package.distribution)
        for package in selected
    )


# Filename used for the ``.backup`` shadow copy of an original
# ``pyproject.toml`` during prepare. Matches the legacy script so existing
# operators and any cleanup tooling continue to recognise the file.
BACKUP_SUFFIX: Final[str] = ".backup"

# Marker filename written next to a package ``README.md`` when the helper
# itself created the copy.  ``remove_readme`` consults this marker so it
# can distinguish helper-created copies from pre-existing package READMEs
# and leave the latter untouched during restore.  A bare ``PENDING_MARKER``
# records an unstarted copy; ``PENDING_MARKER:<inode>:<digest>`` records the
# temporary file the helper is about to publish and its digest; a 64-hex
# digest records the published bytes.  Restore requires both the recorded
# identity and the unchanged bytes for a pending copy.
README_COPY_MARKER: Final[str] = ".prepare_publish_readme_copy"
PENDING_MARKER: Final[str] = "pending"


def read_version(version_file: Path) -> str:
    """
    Return the trimmed version string from the repository ``VERSION`` file.

    The legacy shell helper trimmed CR/LF and surrounding whitespace. This
    implementation does the same so behaviour parity is preserved.
    """
    if not version_file.is_file():
        raise PreparePublishError(f"VERSION file not found: {version_file}")
    raw = version_file.read_text(encoding="utf-8")
    cleaned = raw.replace("\r", "").strip()
    if not cleaned:
        raise PreparePublishError(f"VERSION file is empty: {version_file}")
    return cleaned


def read_pyproject(pyproject_path: Path) -> dict[str, Any]:
    """
    Parse a ``pyproject.toml`` file with :mod:`tomllib` and return the data.

    Raises :class:`PreparePublishError` if the file is missing or contains
    invalid TOML. Callers can use this to confirm a file is well-formed
    before attempting any edits.
    """
    if not pyproject_path.is_file():
        raise PreparePublishError(f"pyproject.toml not found: {pyproject_path}")
    try:
        with pyproject_path.open("rb") as handle:
            return tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        raise PreparePublishError(
            f"pyproject.toml is not valid TOML: {pyproject_path}: {exc}"
        ) from exc


def backup_path_for(pyproject_path: Path) -> Path:
    """Return the canonical ``.backup`` path used for ``pyproject_path``."""
    return pyproject_path.with_name(pyproject_path.name + BACKUP_SUFFIX)


def _temporary_path(target: Path) -> Path:
    """Create an unpredictable same-directory temporary path for *target*."""
    handle, name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    os.close(handle)
    return Path(name)


def _write_atomic(target: Path, content: str) -> None:
    """
    Publish *content* at *target* through one same-directory replacement.

    An interrupted write leaves the previous bytes in place; the temporary file
    is removed on every failure path. The original mode is preserved when the
    target already exists.
    """
    temporary = _temporary_path(target)
    try:
        temporary.write_text(content, encoding="utf-8")
        if target.is_file():
            shutil.copymode(target, temporary)
        os.replace(temporary, target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _copy_atomic(source: Path, target: Path) -> None:
    """Copy *source* to *target* through one same-directory replacement."""
    temporary = _temporary_path(target)
    try:
        shutil.copyfile(source, temporary)
        shutil.copymode(source, temporary)
        os.replace(temporary, target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------------------
# Public prepare / restore API
# ---------------------------------------------------------------------------


def prepare_pyproject(
    package: str,
    pyproject_path: Path,
    version: str,
    *,
    coordinated: Iterable[CoordinatedPackage] | None = None,
) -> list[str]:
    """
    Prepare ``pyproject_path`` for publish and return change descriptions.

    Coordinated-sibling rewrites follow the release roster; pass *coordinated*
    only to override that policy (the focused tests use it to prove a new
    roster member reaches the rewrite without a code edit).

    The original file is preserved as a ``.backup`` sibling before any edit
    is applied. An existing backup is never overwritten: a file that still
    needs preparation is rewritten in place while the backup is kept, an
    already-prepared file is left untouched, and a file that matches neither
    the backed-up original nor its prepared form is refused with a
    :class:`PreparePublishError`. The rewritten content is parsed with
    :mod:`tomllib` to confirm it is still well-formed before being written;
    if validation fails, the file is left untouched and a
    :class:`PreparePublishError` is raised.
    """
    if not pyproject_path.is_file():
        raise PreparePublishError(f"pyproject.toml not found: {pyproject_path}")
    if pyproject_path.is_symlink():
        raise PreparePublishError(
            f"Refusing to prepare a symlinked pyproject.toml: {pyproject_path}; "
            "stage a regular copy so preparation cannot write through the link"
        )

    # Confirm the current file is valid before we start editing.
    read_pyproject(pyproject_path)
    policy = tuple(coordinated) if coordinated is not None else coordinated_packages()

    backup = backup_path_for(pyproject_path)
    content = pyproject_path.read_text(encoding="utf-8")

    if backup.is_file():
        original_content = backup.read_text(encoding="utf-8")
        if content != original_content:
            prepared_original, _ = _prepare_toml_content(original_content, package, version, policy)
            if content != prepared_original:
                raise PreparePublishError(
                    f"Refusing to overwrite outstanding backup {backup}: "
                    f"{pyproject_path} matches neither the backed-up original "
                    f"nor its prepared form for version {version}. Restore or "
                    "remove the backup before preparing again."
                )
            # The file is already prepared from the preserved original.
            return []
    else:
        # First prepare for this recovery window: keep the original bytes so
        # a failed or interrupted publish remains reversible. The backup is
        # published atomically, so a partial copy is never mistaken for one.
        _copy_atomic(pyproject_path, backup)

    new_content, changes = _prepare_toml_content(content, package, version, policy)
    if new_content == content:
        return []

    _validate_toml_text(pyproject_path, new_content)
    _write_atomic(pyproject_path, new_content)
    return changes


def restore_pyproject(pyproject_path: Path) -> bool:
    """
    Restore ``pyproject_path`` from its ``.backup`` sibling.

    Returns ``True`` when a backup existed and was restored, ``False``
    when no backup was present (the function is a no-op in that case so
    callers can invoke it defensively). When a backup is restored the
    temporary ``.backup`` file is removed.
    """
    backup = backup_path_for(pyproject_path)
    if not backup.is_file():
        return False
    shutil.move(str(backup), str(pyproject_path))
    return True


def restore_pyproject_if_safe(
    package: str,
    pyproject_path: Path,
    version: str,
    *,
    coordinated: Iterable[CoordinatedPackage] | None = None,
) -> bool:
    """
    Restore ``pyproject_path`` only when its current bytes are recognized.

    Returns ``True`` when a backup existed and was restored, ``False``
    when no backup was present. Raises :class:`PreparePublishError` when
    the current file matches neither the backed-up original nor the form
    :func:`prepare_pyproject` produces for ``version``, so failure cleanup
    cannot discard an unexpected local edit or an unrecognized partial
    write.  The recognized prepared form follows the same roster policy as
    :func:`prepare_pyproject`; pass *coordinated* only to override it.
    """
    backup = backup_path_for(pyproject_path)
    if not backup.is_file():
        return False
    if not pyproject_path.is_file():
        raise PreparePublishError(
            f"Cannot restore missing pyproject.toml from backup: {pyproject_path}"
        )

    policy = tuple(coordinated) if coordinated is not None else coordinated_packages()
    current = pyproject_path.read_bytes()
    original = backup.read_bytes()
    if current != original:
        prepared_original, _ = _prepare_toml_content(
            backup.read_text(encoding="utf-8"), package, version, policy
        )
        if current != prepared_original.encode("utf-8"):
            raise PreparePublishError(
                f"Refusing to restore {pyproject_path} from outstanding backup "
                f"{backup}: the current file matches neither the backed-up "
                f"original nor its prepared form for version {version}."
            )
    shutil.move(str(backup), str(pyproject_path))
    return True


def copy_readme(repo_root: Path, package: str) -> bool:
    """
    Copy the root ``README.md`` into ``<package>/README.md`` if missing.

    A marker file (:data:`README_COPY_MARKER`) is written first and the copy
    is published with one atomic replace, so an interrupted copy never leaves
    a partial helper README. A pre-existing readme is treated as package-owned
    and preserved. Returns ``True`` when a copy was performed.
    """
    source = repo_root / "README.md"
    target = repo_root / package / "README.md"
    marker = repo_root / package / README_COPY_MARKER
    temporary = target.with_name(f".{target.name}.tmp")
    if not source.is_file() or target.is_file():
        return False
    if temporary.is_symlink() or (temporary.exists() and not marker.is_file()):
        raise PreparePublishError(
            f"Refusing to overwrite unexplained temporary README: {temporary}"
        )
    if marker.is_symlink():
        raise PreparePublishError(f"Refusing to overwrite a linked README marker: {marker}")
    # The pending marker records an unfinished helper copy. The inode written
    # before the rename proves which file the helper is about to publish, so a
    # post-publication interruption can clean up only that file. Only the
    # digest written after publication proves the current bytes are the
    # helper's copy; an interruption cannot authorize deleting a later
    # package-owned file.
    _write_atomic(marker, PENDING_MARKER)
    try:
        shutil.copyfile(source, temporary)
        digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
        _write_atomic(marker, f"{PENDING_MARKER}:{temporary.stat().st_ino}:{digest}")
        temporary.replace(target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    _write_atomic(marker, digest)
    return True


def _valid_digest(value: str) -> bool:
    """Return True when *value* is a 64-character lowercase SHA-256 digest."""
    return len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def _pending_values(recorded: str) -> tuple[str, str]:
    """Return a validated pending inode and digest, or two empty strings."""
    if not recorded.startswith(f"{PENDING_MARKER}:"):
        return "", ""
    parts = recorded.split(":")
    if len(parts) != 3:
        return "", ""
    inode, digest = parts[1], parts[2]
    if not (inode.isascii() and inode.isdigit()) or not _valid_digest(digest):
        return "", ""
    return inode, digest


def resolve_readme_copy(package_dir: Path, *, source_dir: Path | None = None) -> str:
    """
    Resolve a copied README recovery state before it becomes a build input.

    Used by the installed-wheel stage, whose copied marker no longer matches
    the staged file's inode. Returns ``"none"`` when there is no marker,
    ``"removed"`` when a helper-owned copy was deleted so the caller can
    republish from the current root README, and ``"preserved"``/``"cleared"``
    when an edited or package-owned README stays in place. With *source_dir*,
    a pending marker's recorded inode and digest are checked against the source
    package before the staged copy is trusted, so a byte-identical replacement
    on a different inode or an in-place edit stays package-owned.
    """
    readme = package_dir / "README.md"
    marker = package_dir / README_COPY_MARKER
    temporary = package_dir / f".{readme.name}.tmp"
    if not marker.is_file():
        return "none"
    if marker.is_symlink():
        raise PreparePublishError(f"Refusing to read a linked README marker: {marker}")
    recorded = marker.read_text(encoding="utf-8").strip()
    pending_inode, pending_digest = _pending_values(recorded)
    if source_dir is not None and pending_inode:
        source_readme = source_dir / "README.md"
        if source_readme.is_symlink() or not source_readme.is_file():
            temporary.unlink(missing_ok=True)
            marker.unlink()
            return "preserved" if readme.is_file() else "cleared"
        source_bytes = source_readme.read_bytes()
        helper_owned = (
            source_readme.stat().st_ino == int(pending_inode)
            and _valid_digest(pending_digest)
            and hashlib.sha256(source_bytes).hexdigest() == pending_digest
        )
        if not helper_owned:
            temporary.unlink(missing_ok=True)
            marker.unlink()
            return "preserved" if readme.is_file() else "cleared"
    published_digest = recorded if _valid_digest(recorded) else pending_digest
    if (
        readme.is_file()
        and _valid_digest(published_digest)
        and hashlib.sha256(readme.read_bytes()).hexdigest() == published_digest
    ):
        readme.unlink()
        temporary.unlink(missing_ok=True)
        marker.unlink()
        return "removed"
    temporary.unlink(missing_ok=True)
    marker.unlink()
    return "preserved" if readme.is_file() else "cleared"


def remove_readme(package_dir: Path, *, root_readme: Path | None = None) -> bool:
    """
    Remove a helper-created package ``README.md`` copy if present.

    The marker records the SHA-256 of the published copy. A marked README is
    removed only while its bytes still match that record; a replaced file is
    preserved and the stale marker retired. A marker without a published README
    identifies an unfinished copy, so its evidence is cleared without deleting
    anything. Without a marker, *root_readme* selects the legacy byte-equality
    fallback; otherwise the file is preserved.
    """
    readme = package_dir / "README.md"
    marker = package_dir / README_COPY_MARKER
    temporary = package_dir / f".{readme.name}.tmp"
    if marker.is_file():
        recorded = marker.read_text(encoding="utf-8").strip()
        removed = readme.is_file()
        validated = _valid_digest(recorded)
        pending_inode, pending_digest = _pending_values(recorded)
        digest_match = (
            removed and validated and hashlib.sha256(readme.read_bytes()).hexdigest() == recorded
        )
        pending_bytes_match = (
            removed
            and _valid_digest(pending_digest)
            and hashlib.sha256(readme.read_bytes()).hexdigest() == pending_digest
        )
        inode_match = (
            removed and pending_inode.isdigit() and readme.stat().st_ino == int(pending_inode)
        )
        if removed and ((inode_match and pending_bytes_match) or digest_match):
            readme.unlink()
            temporary.unlink(missing_ok=True)
            marker.unlink()
            return True
        # Without valid evidence that this helper published the file, preserve
        # it and retire the stale marker.
        temporary.unlink(missing_ok=True)
        marker.unlink()
        return False
    if not readme.is_file():
        return False
    if root_readme is not None and root_readme.is_file():
        if readme.read_bytes() != root_readme.read_bytes():
            return False
        readme.unlink()
        return True
    return False


def prepare_all(
    repo_root: Path,
    version: str,
    packages: tuple[str, ...] = DEFAULT_PACKAGES,
    *,
    coordinated: Iterable[CoordinatedPackage] | None = None,
) -> dict[str, list[str]]:
    """
    Prepare every publish package in dependency order.

    Returns a mapping of package name to the list of change descriptions
    produced for that package. The order matches ``packages`` so the
    caller can rely on deterministic sequencing. Coordinated-sibling
    rewrites follow the release roster unless *coordinated* overrides it.
    """
    policy = tuple(coordinated) if coordinated is not None else coordinated_packages()
    results: dict[str, list[str]] = {}
    for package in packages:
        pyproject = repo_root / package / "pyproject.toml"
        copy_readme(repo_root, package)
        results[package] = prepare_pyproject(package, pyproject, version, coordinated=policy)
    return results


def restore_all(
    repo_root: Path,
    packages: tuple[str, ...] = DEFAULT_PACKAGES,
) -> dict[str, bool]:
    """
    Restore every publish package in dependency order.

    Returns a mapping of package name to whether a backup was restored.
    Any package-level temporary ``README.md`` that was created by
    :func:`copy_readme` (i.e. content matches the root README) is removed
    as part of the restore so the repository returns to its pre-publish
    layout.  Real package-owned READMEs are preserved.
    """
    root_readme = repo_root / "README.md"
    results: dict[str, bool] = {}
    for package in packages:
        pyproject = repo_root / package / "pyproject.toml"
        restored = restore_pyproject(pyproject)
        remove_readme(repo_root / package, root_readme=root_readme)
        results[package] = restored
    return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _build_arg_parser() -> argparse.ArgumentParser:
    """Return the argument parser used by :func:`main`."""
    parser = argparse.ArgumentParser(
        prog="prepare_publish.py",
        description=(
            "Prepare or restore pyproject.toml files for the QuickScale "
            "publish packages. Replaces the inline sed edits that used to "
            "live in scripts/publish.sh."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--repo-root",
        type=Path,
        required=True,
        help="Absolute path to the QuickScale repository root.",
    )
    common.add_argument(
        "--package",
        choices=DEFAULT_PACKAGES,
        help="Publish package to operate on. Omit when using --all.",
    )
    common.add_argument(
        "--all",
        action="store_true",
        help="Operate on every default publish package in dependency order.",
    )

    prepare = subparsers.add_parser(
        "prepare",
        parents=[common],
        help="Prepare a package's pyproject.toml for publishing.",
    )
    prepare.add_argument(
        "--version",
        required=True,
        help="Version string to embed in the rewritten dependency entries.",
    )

    restore = subparsers.add_parser(
        "restore",
        parents=[common],
        help="Restore a package's pyproject.toml from its .backup sibling.",
    )
    restore.add_argument(
        "--if-safe",
        action="store_true",
        help=(
            "Restore only when the current file is the backed-up original or "
            "its prepared form; otherwise refuse and preserve the backup. Only "
            "README copies positively marked by this helper are removed."
        ),
    )
    restore.add_argument(
        "--version",
        help="Version used to recognize the prepared form; required with --if-safe.",
    )

    resolve = subparsers.add_parser(
        "resolve",
        help="Resolve a staged README recovery state before a build.",
    )
    resolve.add_argument(
        "--package-dir",
        type=Path,
        required=True,
        help="Staged package directory whose README marker may be resolved.",
    )
    resolve.add_argument(
        "--source-dir",
        type=Path,
        help="Source package directory whose identity the marker records.",
    )

    return parser


def _resolve_packages(args: argparse.Namespace) -> tuple[str, ...]:
    if args.all and args.package:
        raise PreparePublishError("Pass either --package or --all, not both.")
    if not args.all and not args.package:
        raise PreparePublishError("Pass either --package NAME or --all.")
    if args.all:
        return DEFAULT_PACKAGES
    return (args.package,)


def main(argv: list[str] | None = None) -> int:
    """Entry point for the ``prepare_publish.py`` script."""
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    if args.command == "resolve":
        source_dir = args.source_dir.resolve() if args.source_dir else None
        print(resolve_readme_copy(args.package_dir.resolve(), source_dir=source_dir))
        return 0

    repo_root: Path = args.repo_root.resolve()
    if not repo_root.is_dir():
        print(
            f"prepare_publish: repo root is not a directory: {repo_root}",
            file=sys.stderr,
        )
        return 2

    packages = _resolve_packages(args)

    if args.command == "prepare":
        prepare_results = prepare_all(repo_root, args.version, packages)
        for package in packages:
            for change in prepare_results[package]:
                print(f"prepare_publish: {package}: {change}")
    elif args.if_safe:
        if not args.version:
            print(
                "prepare_publish: restore --if-safe requires --version",
                file=sys.stderr,
            )
            return 2
        failed = False
        for package in packages:
            pyproject = repo_root / package / "pyproject.toml"
            try:
                restored = restore_pyproject_if_safe(package, pyproject, args.version)
            except PreparePublishError as exc:
                print(f"prepare_publish: {package}: {exc}", file=sys.stderr)
                failed = True
            else:
                state = "restored" if restored else "no backup"
                print(f"prepare_publish: {package}: {state}")
            # The safe path removes only a copy this helper positively marked;
            # byte equality with the root README is not ownership evidence here.
            remove_readme(repo_root / package)
        return 1 if failed else 0
    else:  # args.command == "restore"
        restore_results = restore_all(repo_root, packages)
        for package in packages:
            state = "restored" if restore_results[package] else "no backup"
            print(f"prepare_publish: {package}: {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
