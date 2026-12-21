"""Sealed-tag verification for the module update flow.

Implementation detail of :mod:`quickscale_cli.commands._module_update`; the
update path proves every installed module's mutable split branch still carries
the same tree as its immutable ``splits/<module>-module/<version>`` seal
before the first subtree pull.  A moved branch then cannot change content
under a fixed version label, and a missing seal fails closed before any
mutation.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import quickscale_core.utils.git_errors as _git_errors
import quickscale_core.utils.git_naming as _git_naming
import quickscale_core.utils.git_repo as _git_repo
import quickscale_core.utils.git_tags as _git_tags


class _UpdateSealError(RuntimeError):
    """The sealed release tag could not be verified for an update."""


class _UpdateSealUnreadableError(_UpdateSealError):
    """The sealed tag or its tree could not be read from the remote.

    A lookup or fetch failure while resolving the seal: the pulled tree
    is not thereby proven divergent, and the same transaction may prove
    delivery once the remote is readable again.
    """


@dataclass(frozen=True)
class _UpdateSealPlan:
    """One module's verified sealed-tag update source."""

    module: str
    version: str
    tag: str
    tag_sha: str
    branch: str
    branch_sha: str


def _fetch_remote_commit(remote: str, commit: str, path: Path | None = None) -> None:
    """Fetch one exact remote commit so its tree can be read locally."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "fetch", "--no-tags", "--quiet", "--", remote, commit],  # noqa: S607 - PATH-resolved executable by design
        cwd=path or Path.cwd(),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or "git fetch failed"
        raise _git_errors.GitError(
            f"Failed to fetch commit {commit} from {remote}: {detail}"
        )


def _remote_tree_sha(remote: str, commit: str, path: Path | None = None) -> str:
    """Return a remote commit's tree SHA, fetching the commit when absent."""
    try:
        return _git_tags.get_tree_sha(commit, path)
    except _git_errors.GitError:
        _fetch_remote_commit(remote, commit, path)
        return _git_tags.get_tree_sha(commit, path)


def _remote_trees(
    remote: str, first_commit: str, second_commit: str
) -> tuple[str, str]:
    """Return both commits' tree SHAs, fetching them when absent."""
    return (
        _remote_tree_sha(remote, first_commit),
        _remote_tree_sha(remote, second_commit),
    )


def _preflight_update_seals(
    state: Any,
    remote: str,
    version: str,
) -> tuple[dict[str, _UpdateSealPlan], tuple[str, Exception] | None]:
    """Verify every installed module's seal before the first subtree pull.

    Returns the verified plans and, when a module fails, that module's name
    with the error.  The caller aborts on a failure without mutating any
    module, so a set-wide update never starts from a half-verified module set.
    """
    plans: dict[str, _UpdateSealPlan] = {}
    for name in state.modules:
        try:
            plans[name] = _resolve_update_seal(remote, name, version)
        except _UpdateSealError as error:
            return plans, (name, error)
    return plans, None


def _resolve_update_seal(
    remote: str,
    module_name: str,
    version: str,
) -> _UpdateSealPlan:
    """Resolve and verify one module's sealed tag before its subtree pull.

    The seal tag for the running core version must exist on *remote*, and the
    canonical split branch tip must carry the same tree.  The branch tip stays
    the transport ref, so the recorded ``commit_sha`` remains a real commit in
    the project's history while its content is proven equal to the seal.

    Raises:
        _UpdateSealError: When the tag is absent, the branch cannot be
            resolved, or the branch tip's tree differs from the seal's.
    """
    try:
        tag = _git_naming.resolve_split_tag(module_name, version)
        branch = _git_naming.resolve_split_branch(module_name)
    except _git_errors.GitError as error:
        raise _UpdateSealError(
            f"invalid split reference for {module_name}: {error}"
        ) from error

    try:
        tag_sha = _git_tags.resolve_remote_tag(remote, tag)
    except _git_errors.GitError as error:
        raise _UpdateSealError(
            f"sealed release tag '{tag}' for QuickScale {version} could not be "
            f"resolved: {error}"
        ) from error

    try:
        branch_sha = _git_repo.resolve_remote_ref(remote, branch)
    except _git_errors.GitError as error:
        raise _UpdateSealError(
            f"Failed to resolve source ref for {module_name}: {error}"
        ) from error

    if tag_sha == branch_sha:
        return _UpdateSealPlan(
            module=module_name,
            version=version,
            tag=tag,
            tag_sha=tag_sha,
            branch=branch,
            branch_sha=branch_sha,
        )

    try:
        tag_tree_sha, branch_tree_sha = _remote_trees(remote, tag_sha, branch_sha)
    except _git_errors.GitError as error:
        raise _UpdateSealError(
            f"could not verify sealed tag '{tag}' against split branch "
            f"'{branch}': {error}"
        ) from error

    if tag_tree_sha != branch_tree_sha:
        raise _UpdateSealError(
            f"split branch '{branch}' moved away from sealed tag '{tag}': "
            f"branch tree {branch_tree_sha[:12]} != tag tree "
            f"{tag_tree_sha[:12]}; publish the sealed release content or "
            "reseal before updating"
        )

    return _UpdateSealPlan(
        module=module_name,
        version=version,
        tag=tag,
        tag_sha=tag_sha,
        branch=branch,
        branch_sha=branch_sha,
    )


def _sealed_tag_tree(
    project_path: Path,
    remote: str,
    module_name: str,
    version: str,
    recorded_commit_sha: str,
) -> str:
    """Return the approved seal tree for one recorded update target.

    The immutable ``splits/<module>-module/<version>`` tag is resolved on
    *remote* and its tree must equal the recorded target commit's tree, so
    a final-content comparison against the returned tree proves delivery
    of the sealed candidate rather than of whatever the mutable branch
    carried when the comparison runs.

    Raises:
        _UpdateSealError: When the tag cannot be resolved on *remote*, a
            needed tree cannot be read, or the tag and recorded target
            trees differ.
    """
    try:
        tag = _git_naming.resolve_split_tag(module_name, version)
    except _git_errors.GitError as error:
        raise _UpdateSealError(
            f"invalid split reference for {module_name}: {error}"
        ) from error
    try:
        tag_sha = _git_tags.resolve_remote_tag(remote, tag, project_path)
        tag_tree = _remote_tree_sha(remote, tag_sha, project_path)
        recorded_tree = _remote_tree_sha(remote, recorded_commit_sha, project_path)
    except _git_errors.GitError as error:
        raise _UpdateSealUnreadableError(
            f"sealed release tag '{tag}' for {module_name} could not be "
            f"verified against the recorded target: {error}"
        ) from error
    if tag_tree != recorded_tree:
        raise _UpdateSealError(
            f"sealed tag '{tag}' tree {tag_tree[:12]} != recorded target "
            f"tree {recorded_tree[:12]} for {module_name}; publish the "
            "sealed release content or reseal before trusting the "
            "recorded target"
        )
    return tag_tree
