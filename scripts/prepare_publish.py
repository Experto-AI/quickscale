"""
Repo-local helper for safely preparing ``pyproject.toml`` files for publish.

This module replaces the unsafe ``sed``-based pyproject rewriting that
historically lived inline in ``scripts/publish.sh``. It performs the same
preparation that the legacy script attempted, but it:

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

The helper only relies on the Python standard library. The publish script
is expected to invoke it as ``python scripts/prepare_publish.py ...``.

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
import re
import shutil
import sys
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import workspace_packages

# ---------------------------------------------------------------------------
# Public constants
# ---------------------------------------------------------------------------

# Publish packages in dependency order, derived from the workspace roster.
# ``release_order`` owns membership and sequencing; ``quickscale_devtools`` is
# not here because its roster entry has none.  See the module docstring's
# "Maintainer-only publishing contract" section before giving it one.
DEFAULT_PACKAGES: Final[tuple[str, ...]] = workspace_packages.release_directories()


@dataclass(frozen=True)
class CoordinatedPackage:
    """One release-roster package and the sibling path dependants may name."""

    directory: str
    distribution: str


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
# and leave the latter untouched during restore.
README_COPY_MARKER: Final[str] = ".prepare_publish_readme_copy"


class PreparePublishError(RuntimeError):
    """Raised when a ``pyproject.toml`` file cannot be prepared or restored."""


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


# ---------------------------------------------------------------------------
# Helpers: targeted text edits with parse-time validation
# ---------------------------------------------------------------------------


# Header of the table that owns published runtime dependencies. The text
# edit below is scoped to this table, so a same-shaped key in a plugin or
# development table is never rewritten.
_POETRY_DEPENDENCIES_HEADER: Final[str] = "[tool.poetry.dependencies]"
_TABLE_HEADER_RE: Final[re.Pattern[str]] = re.compile(r"^\s*\[")
_DEPENDENCY_KEY_RE: Final[re.Pattern[str]] = re.compile(
    r"""^(?P<indent>\s*)
        (?P<key>"[^"]+"|'[^']+'|[A-Za-z0-9_.-]+)
        \s*=
    """,
    re.VERBOSE,
)
# A dependency declared on one line as an inline table. The parsed TOML
# already proves the value is a path dependency; this matcher only locates
# the exact line to replace and keeps its comment.
_INLINE_DEPENDENCY_LINE_RE: Final[re.Pattern[str]] = re.compile(
    r"""^(?P<indent>\s*)
        (?P<key>"[^"]+"|'[^']+'|[A-Za-z0-9_.-]+)
        \s*=\s*
        \{[^{}]*\}
        \s*(?P<comment>\#.*)?$
    """,
    re.VERBOSE,
)


# Match ``readme = "../README.md"`` so we can rewrite it to a local path
# once the helper has copied the root README into the package directory.
_README_LINE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"""^(?P<indent>\s*)readme\s*=\s*"[^"]*README\.md"\s*(?P<comment>\#.*)?$""",
    re.VERBOSE,
)


def _validate_toml_text(pyproject_path: Path, content: str) -> None:
    """
    Parse ``content`` as TOML; raise on invalid TOML.

    The path is only used to produce a clear error message.
    """
    try:
        tomllib.loads(content)
    except tomllib.TOMLDecodeError as exc:
        raise PreparePublishError(
            f"Rewritten pyproject.toml is not valid TOML: {pyproject_path}: {exc}"
        ) from exc


def _parse_toml_content(content: str, package: str) -> dict[str, Any]:
    """Parse *content* and return the document, refusing invalid TOML."""
    try:
        return tomllib.loads(content)
    except tomllib.TOMLDecodeError as exc:
        raise PreparePublishError(f"{package}: pyproject.toml is not valid TOML: {exc}") from exc


def _poetry_dependencies(document: dict[str, Any], package: str) -> dict[str, Any] | None:
    """Return the parsed ``[tool.poetry.dependencies]`` table, if declared."""
    tool = document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    if dependencies is None:
        return None
    if not isinstance(dependencies, dict):
        raise PreparePublishError(f"{package}: [tool.poetry.dependencies] is not a table")
    return dependencies


def _coordinated_rewrite_targets(
    dependencies: dict[str, Any],
    package: str,
    coordinated: Iterable[CoordinatedPackage],
) -> dict[str, CoordinatedPackage]:
    """Return the parsed path dependencies that must become release pins."""
    by_directory = {entry.directory: entry for entry in coordinated}
    by_distribution = {entry.distribution: entry for entry in coordinated}
    targets: dict[str, CoordinatedPackage] = {}
    for key, value in dependencies.items():
        if not isinstance(key, str) or not isinstance(value, dict):
            continue
        path_value = value.get("path")
        if not isinstance(path_value, str):
            continue
        target = (
            by_directory.get(path_value[len("../") :]) if path_value.startswith("../") else None
        )
        if target is not None:
            if key != target.distribution:
                raise PreparePublishError(
                    f"{package}: dependency {key!r} points at {path_value!r}, "
                    "but the release roster names that package "
                    f"{target.distribution!r}"
                )
            targets[key] = target
            continue
        expected = by_distribution.get(key)
        if expected is not None:
            raise PreparePublishError(
                f"{package}: coordinated dependency {key!r} points at {path_value!r}, "
                f"not at its release-roster sibling '../{expected.directory}'"
            )
    return targets


def _dependency_table_span(lines: list[str]) -> tuple[int, int] | None:
    """Return the line span of ``[tool.poetry.dependencies]`` and its successor."""
    header = None
    for index, line in enumerate(lines):
        if line.split("#", 1)[0].strip() == _POETRY_DEPENDENCIES_HEADER:
            header = index
            break
    if header is None:
        return None
    end = len(lines)
    for index in range(header + 1, len(lines)):
        if _TABLE_HEADER_RE.match(lines[index]):
            end = index
            break
    return header, end


def _rewrite_dependency_line(
    line: str,
    target: CoordinatedPackage,
    version: str,
    package: str,
) -> str:
    """Return one inline path-dependency line as a caret version pin."""
    match = _INLINE_DEPENDENCY_LINE_RE.match(line)
    if match is None:
        raise PreparePublishError(
            f"{package}: cannot rewrite the {target.distribution!r} path dependency; "
            'declare it on one line as {path = "../<package>"}'
        )
    comment = match.group("comment") or ""
    if comment:
        comment = " " + comment
    ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
    indent = match.group("indent") or ""
    return f'{indent}{target.distribution} = "^{version}"{comment}{ending}'


def _without_target_dependencies(document: dict[str, Any], targets: set[str]) -> dict[str, Any]:
    """Return a copy of *document* without the target dependency entries."""
    copied = dict(document)
    tool = copied.get("tool")
    if isinstance(tool, dict):
        tool = dict(tool)
        poetry = tool.get("poetry")
        if isinstance(poetry, dict):
            poetry = dict(poetry)
            dependencies = poetry.get("dependencies")
            if isinstance(dependencies, dict):
                poetry["dependencies"] = {
                    key: value for key, value in dependencies.items() if key not in targets
                }
            tool["poetry"] = poetry
        copied["tool"] = tool
    return copied


def _replace_path_dependency_lines(
    document: dict[str, Any],
    content: str,
    package: str,
    version: str,
    coordinated: Iterable[CoordinatedPackage],
) -> tuple[str, list[str]]:
    """
    Rewrite parsed path-based coordinated-sibling deps to caret pins.

    Returns the rewritten content and a list of human-readable change
    descriptions. The parsed ``[tool.poetry.dependencies]`` table selects the
    entries: a ``{path = "../<directory>"}`` value that names a roster package
    is rewritten to that package's distribution and ``^<version>``. A key that
    disagrees with the roster, or a coordinated name that points outside its
    roster sibling, is refused rather than shipped. A path dependency that
    names no roster entry is preserved as-is so the helper can never silently
    drop a dependency the maintainer may have added manually.
    """
    dependencies = _poetry_dependencies(document, package)
    targets = _coordinated_rewrite_targets(dependencies or {}, package, coordinated)
    if not targets:
        return content, []

    lines = content.splitlines(keepends=True)
    span = _dependency_table_span(lines)
    if span is None:
        raise PreparePublishError(
            f"{package}: cannot locate [tool.poetry.dependencies] for {', '.join(sorted(targets))}"
        )
    start, end = span
    remaining = dict(targets)
    changes: list[str] = []
    new_lines: list[str] = []
    for index, line in enumerate(lines):
        if start < index < end:
            key_match = _DEPENDENCY_KEY_RE.match(line)
            if key_match is not None:
                key = key_match.group("key")
                if key[:1] in {'"', "'"}:
                    key = key[1:-1]
                target = remaining.get(key)
                if target is not None:
                    new_lines.append(_rewrite_dependency_line(line, target, version, package))
                    changes.append(f'rewrote {target.distribution} path dep -> "^{version}"')
                    del remaining[key]
                    continue
        new_lines.append(line)

    if remaining:
        raise PreparePublishError(
            f"{package}: cannot locate the dependency line(s) for "
            f"{', '.join(sorted(remaining))}; refusing to publish a path reference"
        )
    rewritten_content = "".join(new_lines)
    rewritten_document = _parse_toml_content(rewritten_content, package)
    rewritten_dependencies = _poetry_dependencies(rewritten_document, package) or {}
    for key, target in targets.items():
        if rewritten_dependencies.get(key) != f"^{version}":
            raise PreparePublishError(
                f"{package}: refusing to publish {target.distribution}; the staged "
                "text still parses to a path dependency"
            )
    if _without_target_dependencies(document, set(targets)) != _without_target_dependencies(
        rewritten_document, set(targets)
    ):
        raise PreparePublishError(
            f"{package}: the dependency rewrite changed an unrelated TOML value"
        )
    return rewritten_content, changes


def _replace_readme_path(content: str) -> tuple[str, list[str]]:
    """Rewrite ``readme = "../README.md"`` to ``readme = "README.md"``."""
    changes: list[str] = []
    new_lines: list[str] = []
    for line in content.splitlines(keepends=True):
        match = _README_LINE_PATTERN.match(line)
        if match is None or "../README.md" not in line:
            new_lines.append(line)
            continue
        indent = match.group("indent") or ""
        comment = match.group("comment") or ""
        if comment:
            comment = " " + comment
        new_lines.append(f'{indent}readme = "README.md"{comment}\n')
        changes.append('rewrote readme = "../README.md" -> readme = "README.md"')

    return "".join(new_lines), changes


def _prepare_toml_content(
    content: str,
    package: str,
    version: str,
    coordinated: Iterable[CoordinatedPackage],
) -> tuple[str, list[str]]:
    """Return the published form of ``content`` and its change descriptions."""
    document = _parse_toml_content(content, package)
    rewritten, dep_changes = _replace_path_dependency_lines(
        document, content, package, version, coordinated
    )
    rewritten, readme_changes = _replace_readme_path(rewritten)
    return rewritten, dep_changes + readme_changes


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
        # a failed or interrupted publish remains reversible.
        shutil.copyfile(pyproject_path, backup)

    new_content, changes = _prepare_toml_content(content, package, version, policy)
    if new_content == content:
        return []

    _validate_toml_text(pyproject_path, new_content)
    pyproject_path.write_text(new_content, encoding="utf-8")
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

    The legacy bash helper created a per-package ``README.md`` next to the
    rewritten ``pyproject.toml`` so poetry could find it. The copy is
    skipped when the file already exists to avoid clobbering any
    package-owned content. Returns ``True`` when a copy was performed.

    A marker file (:data:`README_COPY_MARKER`) is written alongside the
    copy so :func:`remove_readme` can later tell helper-created copies
    apart from pre-existing package READMEs.
    """
    source = repo_root / "README.md"
    target = repo_root / package / "README.md"
    if not source.is_file():
        return False
    if target.is_file():
        return False
    shutil.copyfile(source, target)
    # Mark the copy as helper-created so restore can preserve pre-existing
    # package READMEs that were not written by this helper.
    (repo_root / package / README_COPY_MARKER).write_text("", encoding="utf-8")
    return True


def remove_readme(package_dir: Path, *, root_readme: Path | None = None) -> bool:
    """
    Remove a temporary package-level ``README.md`` copy if present.

    The function uses two complementary safety checks to decide whether a
    package ``README.md`` was created by :func:`copy_readme` and is safe to
    delete:

    1. **Marker check** — if the :data:`README_COPY_MARKER` sidecar file
       exists alongside the README, the copy is definitively helper-created
       and is removed.
    2. **Content check** — when *root_readme* is provided and exists on
       disk, the package README is deleted **only** when its content is
       byte-identical to the root README.  Real package READMEs (different
       content) are preserved.

    When neither check confirms the README is a temporary copy, the file
    is left untouched.  Callers that care about preserving real package
    READMEs should always pass *root_readme*.

    Returns ``True`` when a file was removed.
    """
    readme = package_dir / "README.md"
    if not readme.is_file():
        return False
    marker = package_dir / README_COPY_MARKER
    if marker.is_file():
        # Primary signal: the marker sidecar proves this README was
        # created by copy_readme.  Remove both.
        readme.unlink()
        marker.unlink()
        return True
    if root_readme is not None and root_readme.is_file():
        if readme.read_bytes() != root_readme.read_bytes():
            # Content differs from the root README — this is a real
            # package-owned README, not a temporary copy.  Preserve it.
            return False
        # Content matches the root README — safe to remove even without
        # the marker (e.g. marker was lost or the copy was made by an
        # older helper version).
        readme.unlink()
        return True
    # No marker and no root_readme to compare against — preserve the
    # README rather than risk deleting a real package file.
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
            "its prepared form; otherwise refuse and preserve the backup."
        ),
    )
    restore.add_argument(
        "--version",
        help="Version used to recognize the prepared form; required with --if-safe.",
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
        return 1 if failed else 0
    else:  # args.command == "restore"
        restore_results = restore_all(repo_root, packages)
        for package in packages:
            state = "restored" if restore_results[package] else "no backup"
            print(f"prepare_publish: {package}: {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
