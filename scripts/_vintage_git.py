"""
Git plumbing and ref selection for the gate-script split ``check_project_contract_vintage`` split.

Every revision question the vintage gate asks — tree existence, file contents
at a commit or in the index, endpoint diffs, ancestry, and the
selected range base — resolves here.  The facade and the other siblings import
these names from this defining sibling, never through the facade
(decisions.md, Split-Facade Seams).  Behavior is unchanged from the pre-split
module.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import _git_refs
from _git_refs import ZERO_SHA_RE as ZERO_SHA_RE

REPO_ROOT = Path(__file__).resolve().parent.parent

_FILES_AT_COMMIT: dict[tuple[str, str], str] = {}


class VintageError(RuntimeError):
    """A deterministic input, environment, or Git failure."""


def _git(*args: str) -> str:
    return _git_refs.git(*args, error_cls=VintageError)


def _git_bytes(*args: str) -> bytes:
    result = subprocess.run(
        ["git", *args],
        capture_output=True,
        timeout=120,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip() or f"exit {result.returncode}"
        raise VintageError(f"git {' '.join(args)!r} failed: {detail}")
    return result.stdout


def _event_base_ref() -> str | None:
    return _git_refs.event_base_ref(VintageError)


def _select_base_ref(explicit: str | None, head_ref: str = "HEAD") -> str:
    selected = _git_refs.select_base_ref(
        explicit, env_var="PROJECT_VINTAGE_BASE_REF", error_cls=VintageError, fallback=None
    )
    if selected is not None:
        return selected
    # The vintage gate's last-resort base is the last release tag, so a local
    # or publication run checks every contract change since that release --
    # the rule the retired registry ``publish.command_prefix`` stated for the
    # publication path, whose nearest-tag selection likewise takes the
    # candidate stamp on a descendant checkout.  Only tags strictly ancestral
    # to the requested head are eligible baselines.  With no eligible tag the
    # requested head's whole history is the range, so its root commit is the
    # base; the shared selector's ``HEAD^`` default stays with its other
    # callers.
    tag = _git_refs.latest_release_tag(VintageError, head_ref=head_ref)
    if tag is not None:
        return tag
    roots = [line.strip() for line in _git("rev-list", "--max-parents=0", head_ref).splitlines()]
    roots = [root for root in roots if root]
    if not roots:
        raise VintageError("cannot select a vintage base ref: no release tag and no root commit")
    return roots[-1]


def _resolve_commit(ref: str) -> str:
    return _git_refs.resolve_commit(ref, VintageError)


def _range_base(base: str, head: str) -> str:
    return _git_refs.range_base(base, head, VintageError)


def _tree_entry_exists(commit: str, path: str) -> bool:
    result = subprocess.run(
        ["git", "cat-file", "-e", f"{commit}:{path.rstrip('/')}"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return result.returncode == 0


def _path_exists_at(commit: str, path: str) -> bool:
    output = _git_bytes("ls-tree", "-z", "--name-only", commit, "--", path)
    return path in os.fsdecode(output).split("\0")


def _path_exists_in_index(path: str) -> bool:
    result = subprocess.run(
        ["git", "cat-file", "-e", f":{path}"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return result.returncode == 0


def _git_text(*args: str) -> str:
    """Run one Git command and decode its output as UTF-8 text."""
    try:
        return _git_bytes(*args).decode("utf-8")
    except UnicodeDecodeError as error:
        raise VintageError(f"git {' '.join(args)!r} returned non-UTF-8 output: {error}") from None


def _file_at_commit(commit: str, path: str) -> str:
    # Memoized: each miss runs two git subprocesses, and the manifest
    # walkers ask for the same revisions from several roots.
    key = (commit, path)
    cached = _FILES_AT_COMMIT.get(key)
    if cached is None:
        if not _path_exists_at(commit, path):
            cached = ""
        else:
            cached = _git_text("show", f"{commit}:{path}")
        _FILES_AT_COMMIT[key] = cached
    return cached


def _file_in_index(path: str) -> str:
    if not _path_exists_in_index(path):
        return ""
    return _git_text("show", f":{path}")


def _staged_paths() -> tuple[str, ...]:
    # A rename must keep both sides: moving a watched runtime file out of the
    # tree is a contract change, and rename detection would hide its source.
    return _git_refs.staged_paths(VintageError, no_renames=True)


def _diff_paths(base: str, head: str) -> tuple[str, ...]:
    """Paths whose content differs between two trees (the endpoint diff)."""
    output = _git_bytes("diff", "--name-only", "-z", "--no-renames", base, head)
    return tuple(line for line in os.fsdecode(output).split("\0") if line)


def _commits_touching(start: str | None, end: str, paths: tuple[str, ...]) -> tuple[str, ...]:
    """List commits in ``start..end`` touching paths (all history when start is None)."""
    rev = end if start is None else f"{start}..{end}"
    output = _git("log", "--full-history", "--format=%H", rev, "--", *paths)
    return tuple(line for line in output.splitlines() if line)


def _tag_commit(tag: str) -> str | None:
    """Return the commit a tag names, or None when the tag does not resolve."""
    result = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


_ANCESTOR_CACHE: dict[tuple[str, str], bool] = {}


def _is_ancestor(commit: str, descendant: str) -> bool:
    key = (commit, descendant)
    if key not in _ANCESTOR_CACHE:
        _ANCESTOR_CACHE[key] = _git_refs.is_ancestor(commit, descendant, VintageError)
    return _ANCESTOR_CACHE[key]
