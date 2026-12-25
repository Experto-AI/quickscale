"""
Declaration sources for the project-contract vintage gate split.

The shipped declaration is an index (``project_contract.yml``: the floor,
the ``*_since`` boundaries including the structured-evidence introduction
and its fixed grandfathered-id set, and ``railway``) plus append-only
``contract_steps/<release>.yml`` files; legacy revisions carry inline
``steps:`` in the index instead.  This sibling owns the declaration paths,
the path predicates every walker shares, and the per-revision source
enumeration (inline index or aggregated release files), so ``_vintage_manifest``
parses whichever sources a revision declares.  The facade and the other
siblings import these names from this defining sibling, never through the
facade (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import yaml
from _vintage_git import (
    VintageError,
    _file_at_commit,
    _file_in_index,
    _git_bytes,
    _path_exists_in_index,
)

DECLARATION_PATH = "quickscale_core/src/quickscale_core/data/project_contract.yml"
#: Directory of append-only per-release step files beside the declaration index.
DECLARATION_RELEASES_PATH = "quickscale_core/src/quickscale_core/data/contract_steps"

_DECLARATION_PATHS_AT: dict[str, tuple[str, ...]] = {}
_DECLARATION_CONTENTS_AT: dict[str, list[tuple[str, str]]] = {}
_VALIDATED_CONTENTS_AT: set[str] = set()

# libyaml parses the declaration an order of magnitude faster than the pure
# Python loader and builds the same safe data; fall back when it is absent.
_SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _safe_load(content: str) -> object:
    return yaml.load(content, Loader=_SAFE_LOADER)  # noqa: S506 - safe loader


def _is_declaration_path(path: str) -> bool:
    """Return whether ``path`` is the declaration index or one of its release files."""
    if path == DECLARATION_PATH:
        return True
    prefix = DECLARATION_RELEASES_PATH + "/"
    return path.startswith(prefix) and path.endswith(".yml") and "/" not in path[len(prefix) :]


def _any_declaration_path(paths: tuple[str, ...]) -> bool:
    """Return whether any changed path is a declaration index or release file."""
    return any(_is_declaration_path(path) for path in paths)


def _declaration_paths_at(commit: str) -> tuple[str, ...]:
    """Return the release-file paths present at ``commit``, sorted."""
    cached = _DECLARATION_PATHS_AT.get(commit)
    if cached is None:
        output = os.fsdecode(
            _git_bytes(
                "ls-tree", "-r", "-z", "--name-only", commit, "--", DECLARATION_RELEASES_PATH
            )
        )
        cached = tuple(sorted(line for line in output.split("\0") if _is_declaration_path(line)))
        _DECLARATION_PATHS_AT[commit] = cached
    return cached


def _declaration_paths_in_index() -> tuple[str, ...]:
    """Return the release-file paths present in the index, sorted."""
    output = os.fsdecode(_git_bytes("ls-files", "--cached", "-z", "--", DECLARATION_RELEASES_PATH))
    return tuple(sorted(line for line in output.split("\0") if _is_declaration_path(line)))


def _declaration_exists_in_index() -> bool:
    """
    Return whether the declaration index is in the index.

    The index is required before any release-file step can be credited: the
    runtime loader reads it first and refuses the whole declaration without
    it, so release files alone never make a declaration exist.
    """
    return _path_exists_in_index(DECLARATION_PATH)


def _content_has_inline_steps(content: str, label: str) -> bool:
    """
    Return whether one declaration index content carries inline ``steps:``.

    The split layout keeps the boundary keys and ``railway`` in the index and
    moves ``steps`` to the release files; a legacy revision (or fixture)
    keeps its steps inline, and the runtime loader's inline path wins there,
    so the gate mirrors it.
    """
    if not content:
        return False
    try:
        data = _safe_load(content)
    except yaml.YAMLError as error:
        raise VintageError(f"cannot parse {DECLARATION_PATH} {label}: {error}") from None
    if not isinstance(data, dict):
        raise VintageError(f"{DECLARATION_PATH} {label} must be a mapping")
    return "steps" in data


def _declaration_contents_at(commit: str, *, validate: bool = True) -> list[tuple[str, str]]:
    """Return the (path, content) declaration sources at ``commit``."""
    cached = _DECLARATION_CONTENTS_AT.get(commit)
    if cached is not None:
        if validate and commit not in _VALIDATED_CONTENTS_AT:
            _validate_split_contents(
                _file_at_commit(commit, DECLARATION_PATH), cached, f"at {commit[:12]}"
            )
            _VALIDATED_CONTENTS_AT.add(commit)
        return cached
    index_content = _file_at_commit(commit, DECLARATION_PATH)
    if _content_has_inline_steps(index_content, f"at {commit[:12]}"):
        contents = [(DECLARATION_PATH, index_content)]
        _DECLARATION_CONTENTS_AT[commit] = contents
        _VALIDATED_CONTENTS_AT.add(commit)
        return contents
    paths = _declaration_paths_at(commit)
    if not index_content and paths:
        raise VintageError(
            f"{DECLARATION_PATH} at {commit[:12]} is missing while release files "
            f"under {DECLARATION_RELEASES_PATH}/ are present"
        )
    if not paths and index_content:
        raise VintageError(
            f"{DECLARATION_PATH} at {commit[:12]} declares no steps: "
            f"no inline steps and no files under {DECLARATION_RELEASES_PATH}/"
        )
    contents = [(path, _file_at_commit(commit, path)) for path in paths]
    if validate:
        _validate_split_contents(index_content, contents, f"at {commit[:12]}")
        _VALIDATED_CONTENTS_AT.add(commit)
    _DECLARATION_CONTENTS_AT[commit] = contents
    return contents


def _declaration_contents_in_index() -> list[tuple[str, str]]:
    """Return the (path, content) declaration sources in the index."""
    index_content = _file_in_index(DECLARATION_PATH)
    if _content_has_inline_steps(index_content, "in the index"):
        return [(DECLARATION_PATH, index_content)]
    paths = _declaration_paths_in_index()
    if not index_content and paths:
        raise VintageError(
            f"{DECLARATION_PATH} in the index is missing while release files "
            f"under {DECLARATION_RELEASES_PATH}/ are present"
        )
    if not paths and index_content:
        raise VintageError(
            f"{DECLARATION_PATH} in the index declares no steps: "
            f"no inline steps and no files under {DECLARATION_RELEASES_PATH}/"
        )
    contents = [(path, _file_in_index(path)) for path in paths]
    _validate_split_contents(index_content, contents, "in the index")
    return contents


def _declaration_layout_at(commit: str) -> str:
    """Return the declaration layout at ``commit``: inline, split, or unknown."""
    try:
        contents = _declaration_contents_at(commit)
    except VintageError:
        return "unknown"
    if not contents:
        return "unknown"
    return "inline" if contents[0][0] == DECLARATION_PATH else "split"


def _declaration_layout_in_index() -> str:
    """Return the declaration layout in the index: inline, split, or unknown."""
    try:
        contents = _declaration_contents_in_index()
    except VintageError:
        return "unknown"
    if not contents:
        return "unknown"
    return "inline" if contents[0][0] == DECLARATION_PATH else "split"


def _validate_split_contents(
    index_content: str,
    contents: list[tuple[str, str]],
    label: str,
) -> None:
    """
    Refuse split contents the packaged loader would not load.

    The gate credits steps from the same enumerated sources, so a split
    declaration the loader refuses (non-canonical release stem, a minimum
    naming another release, duplicate or missing ``order``, duplicate
    ids, ``order`` on a module entry, malformed rows) must fail closed
    here through the loader's own validation instead of being credited
    through the gate's separate parsing. Legacy inline contents are
    never validated this way.
    """
    if not contents:
        return
    from quickscale_core.manifest.loader_contract_steps import (  # noqa: PLC0415
        _parse_split_project_contract_vintage,
    )
    from quickscale_core.manifest.loader_errors import ManifestError

    def load_mapping(content: str, source_label: str) -> dict[str, Any]:
        try:
            data = _safe_load(content)
        except yaml.YAMLError as error:
            raise VintageError(f"cannot parse {source_label} {label}: {error}") from None
        if not isinstance(data, dict):
            raise VintageError(f"{source_label} {label} must be a mapping")
        return data

    index_data = load_mapping(index_content, DECLARATION_PATH)
    payloads: list[tuple[str, Any]] = [
        (Path(path).stem, load_mapping(content, path)) for path, content in contents
    ]
    try:
        _parse_split_project_contract_vintage(index_data, payloads)
    except ManifestError as error:
        raise VintageError(
            f"split declaration {label} is refused by the packaged loader: {error}"
        ) from None


def _report(violations: tuple[Any, ...]) -> None:
    """Print the gate failure report, directing authors by declaration layout."""
    print(
        "ERROR: [PROJECT_CONTRACT_VINTAGE] generated-project contract changes "
        "without a new adoption step id:",
        file=sys.stderr,
    )
    for violation in violations:
        reason = f" ({violation.reason})" if violation.reason else ""
        print(
            f"  {violation.commit[:12]} {violation.subject}{reason}",
            file=sys.stderr,
        )
        for path in violation.paths:
            print(f"    {path}", file=sys.stderr)
    layouts = {
        _declaration_layout_in_index() if v.commit == "index" else _declaration_layout_at(v.commit)
        for v in violations
    }
    if layouts == {"inline"}:
        declare = f"Declare the change in {DECLARATION_PATH} under a new adoption step id "
    elif layouts == {"split"}:
        declare = (
            "Declare the change in the matching release file "
            f"{DECLARATION_RELEASES_PATH}/<release>.yml (the <release> matching "
            "the new step's minimum) under a new adoption step id "
        )
    else:
        declare = (
            "Declare the change in the matching contract_steps/<release>.yml "
            "release file for a split declaration, or in "
            f"{DECLARATION_PATH} for a legacy inline declaration, "
            "under a new adoption step id "
        )
    print(
        f"\n{declare}"
        "in the same change, give the changed module step a new id, or "
        "bind a shipped-module runtime change to its embedded module evidence "
        "(see an existing manual step with a content-check target under "
        "modules/<module>/ for an example).",
        file=sys.stderr,
    )
