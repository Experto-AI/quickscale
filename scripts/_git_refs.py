#!/usr/bin/env python3
"""
Shared Git range and changed-path helpers for repository gates.

``check_commit_testimony`` and the ``check_project_contract_vintage`` sibling
family selected a range base the same way, resolved the merge base and read
changed paths from identical Git plumbing.  That logic lives here once; each
gate passes its own environment-variable name and error class so its messages,
exit behavior and exception identity stay unchanged.

``working_tree_paths`` is the helper the gates did not have: it reports the
working tree, the index and the untracked files, and raises the caller's error
class on a Git failure so an empty change set is never confused with a failure.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

ZERO_SHA_RE = re.compile(r"^0+$")

#: A published release tag: a bare dotted version (at least ``X.Y``), or the
#: legacy ``v`` form.  The same pattern ``check_migration_freeze`` uses to
#: select its released baseline, so both gates agree on what a release tag is.
RELEASE_TAG_PATTERN = re.compile(r"^v?\d+(?:\.\d+)+$")


def git(*args: str, error_cls: type[Exception], timeout: int = 60) -> str:
    """Run one Git command and raise ``error_cls`` with its failure detail."""
    result = subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit {result.returncode}"
        raise error_cls(f"git {' '.join(args)!r} failed: {detail}")
    return result.stdout


def _paths(output: str) -> tuple[str, ...]:
    return tuple(line for line in output.splitlines() if line)


def git_bytes(*args: str, error_cls: type[Exception], timeout: int = 60) -> bytes:
    """Run one Git command and return raw bytes for filesystem-safe path decoding."""
    result = subprocess.run(
        ["git", *args],
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip() or f"exit {result.returncode}"
        raise error_cls(f"git {' '.join(args)!r} failed: {detail}")
    return result.stdout


def _paths_z(output: bytes) -> tuple[str, ...]:
    """Split Git's NUL-delimited path bytes with filesystem-safe decoding."""
    return tuple(os.fsdecode(path) for path in output.split(b"\0") if path)


def event_base_ref(error_cls: type[Exception]) -> str | None:
    """
    Return the GitHub event payload's base commit, when one is present.

    A tag push has no usable base.  ``before`` is all zeros for a new tag, and
    for a moved tag it names the replaced tag object, which a fresh checkout
    cannot fetch.  Both return ``None`` so a moved tag is checked like a new one.
    """
    event_path_text = os.environ.get("GITHUB_EVENT_PATH", "").strip()
    if not event_path_text:
        return None
    event_path = Path(event_path_text)
    try:
        event = json.loads(event_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise error_cls(f"cannot read GitHub event payload {event_path}: {exc}") from None
    if not isinstance(event, dict):
        raise error_cls(f"GitHub event payload {event_path} must be a JSON object")

    pull_request = event.get("pull_request")
    if isinstance(pull_request, dict):
        base = pull_request.get("base")
        if isinstance(base, dict):
            sha = base.get("sha")
            if isinstance(sha, str) and sha:
                return sha
    pushed_ref = event.get("ref")
    if isinstance(pushed_ref, str) and pushed_ref.startswith("refs/tags/"):
        return None
    before = event.get("before")
    if isinstance(before, str) and before and not ZERO_SHA_RE.fullmatch(before):
        return before
    return None


def select_base_ref(
    explicit: str | None,
    *,
    env_var: str,
    error_cls: type[Exception],
    fallback: str | None = "HEAD^",
) -> str | None:
    """
    Select the range base from the caller, its env var, the event, or the fallback.

    The precedence and the ``GITHUB_BASE_REF`` remote-then-local lookup live
    here once.  A caller that can fail open passes ``fallback=None`` and
    handles the returned ``None``; an unavailable ``GITHUB_BASE_REF`` still
    raises so the caller can choose between failing closed and failing open.
    """
    if explicit:
        return explicit
    override = os.environ.get(env_var, "").strip()
    if override:
        return override
    event_ref = event_base_ref(error_cls)
    if event_ref:
        return event_ref
    github_base = os.environ.get("GITHUB_BASE_REF", "").strip()
    if github_base:
        for candidate in (f"origin/{github_base}", github_base):
            try:
                resolve_commit(candidate, error_cls)
            except error_cls:
                continue
            return candidate
        raise error_cls(
            f"GITHUB_BASE_REF {github_base!r} is unavailable; use a full-history checkout"
        )
    return fallback


def _release_tag_order(tag: str) -> tuple[tuple[int, ...], str]:
    """Order release tags by parsed version, then name, for deterministic selection."""
    version = tag[1:] if tag.startswith("v") else tag
    return (tuple(int(part) for part in version.split(".")), tag)


def latest_release_tag(
    error_cls: type[Exception],
    *,
    head_ref: str = "HEAD",
) -> str | None:
    """
    Return the highest-version release tag, or ``None`` when none exists.

    Eligibility is keyed to the resolved requested head alone, never to the
    checkout: a tag at the requested head is not a baseline for itself, and
    only tags strictly ancestral to it are eligible -- a newer tag descending
    from the requested head would merge-base back to the head itself and
    silently empty the range.  When the requested head does not resolve,
    nothing is excluded and no ancestry restriction applies.
    """
    listing = git(
        "for-each-ref",
        "--format=%(refname:short)\t%(objectname)\t%(*objectname)",
        "refs/tags",
        error_cls=error_cls,
    )
    try:
        requested_head: str | None = resolve_commit(head_ref, error_cls)
    except error_cls:
        requested_head = None
    candidates: list[str] = []
    for line in listing.splitlines():
        fields = line.split("\t")
        if len(fields) != 3:
            raise error_cls(f"unexpected for-each-ref record: {line!r}")
        tag, object_sha, peeled_sha = fields
        if not RELEASE_TAG_PATTERN.fullmatch(tag):
            continue
        tag_commit = peeled_sha or object_sha
        if requested_head is not None and (
            tag_commit == requested_head or not is_ancestor(tag_commit, requested_head, error_cls)
        ):
            continue
        candidates.append(tag)
    if not candidates:
        return None
    return max(candidates, key=_release_tag_order)


def resolve_commit(ref: str, error_cls: type[Exception]) -> str:
    """Resolve one ref to a full commit SHA, rejecting unsafe input."""
    if not ref or ref.startswith("-"):
        raise error_cls(f"unsafe or empty Git ref: {ref!r}")
    resolved = git(
        "rev-parse",
        "--verify",
        "--end-of-options",
        f"{ref}^{{commit}}",
        error_cls=error_cls,
    ).strip()
    if not re.fullmatch(r"[0-9a-f]{40,64}", resolved):
        raise error_cls(f"Git ref {ref!r} did not resolve to a full commit SHA")
    return resolved


def is_ancestor(commit: str, descendant: str, error_cls: type[Exception]) -> bool:
    """Return whether ``commit`` is an ancestor of ``descendant``."""
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", commit, descendant],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode == 0:
        return True
    if result.returncode == 1:
        return False
    detail = result.stderr.strip() or result.stdout.strip() or f"exit {result.returncode}"
    raise error_cls(f"cannot compare selected commits: {detail}")


def range_base(base: str, head: str, error_cls: type[Exception]) -> str:
    """Return ``base`` when it is an ancestor of ``head``, else their merge base."""
    if is_ancestor(base, head, error_cls):
        return base
    merged = git("merge-base", base, head, error_cls=error_cls).strip()
    if not re.fullmatch(r"[0-9a-f]{40,64}", merged):
        raise error_cls("selected base and head have no valid merge base")
    return merged


def commit_paths(commit: str, error_cls: type[Exception]) -> tuple[str, ...]:
    """Return every path one commit changed against its parent."""
    return _paths_z(
        git_bytes(
            "diff-tree",
            "--root",
            "--no-commit-id",
            "--name-only",
            "-r",
            "-z",
            commit,
            error_cls=error_cls,
        )
    )


def staged_paths(error_cls: type[Exception], *, no_renames: bool = False) -> tuple[str, ...]:
    """Return the index's changed paths, optionally keeping both rename sides."""
    args = ["diff", "--cached", "--name-only", "-z"]
    if no_renames:
        args.append("--no-renames")
    return _paths_z(git_bytes(*args, error_cls=error_cls))


def range_paths(base: str, head: str, error_cls: type[Exception]) -> tuple[str, ...]:
    """Return every path the ``base..head`` range changed."""
    output = git_bytes(
        "diff",
        "--name-only",
        "--no-renames",
        "-z",
        f"{base}..{head}",
        error_cls=error_cls,
    )
    return _paths_z(output)


def working_tree_paths(error_cls: type[Exception]) -> tuple[str, ...]:
    """
    Return the changed paths Git has not committed: worktree, index and untracked.

    A Git failure raises ``error_cls``; an empty tuple means the change set is
    empty.  Rename detection is disabled so both sides of a rename are reported,
    and the NUL-delimited output keeps non-ASCII names unquoted.
    """
    paths: list[str] = []
    paths.extend(
        _paths_z(git_bytes("diff", "--name-only", "--no-renames", "-z", error_cls=error_cls))
    )
    paths.extend(
        _paths_z(
            git_bytes(
                "diff",
                "--cached",
                "--name-only",
                "--no-renames",
                "-z",
                error_cls=error_cls,
            )
        )
    )
    paths.extend(
        _paths_z(git_bytes("ls-files", "--others", "--exclude-standard", "-z", error_cls=error_cls))
    )
    return tuple(dict.fromkeys(paths))
