#!/usr/bin/env python3
"""
Pyproject metadata preparation for the shared wheel stations (SA548).

The publish, E2E, global-install and installed-wheel stations all stage the
same coordinated-sibling dependency and package README metadata.  This private
sibling owns the parsed-TOML selection and the targeted text rewrite; the
public ``prepare_publish`` facade keeps the backup, restore and README
ownership policy and re-exports these names.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final


@dataclass(frozen=True)
class CoordinatedPackage:
    """One release-roster package and the sibling path dependants may name."""

    directory: str
    distribution: str


class PreparePublishError(RuntimeError):
    """Raised when a ``pyproject.toml`` file cannot be prepared or restored."""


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
