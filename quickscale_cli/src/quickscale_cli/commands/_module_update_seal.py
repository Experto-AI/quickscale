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
import tomllib

import yaml

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import quickscale_core.utils.git_errors as _git_errors
import quickscale_core.utils.git_naming as _git_naming
import quickscale_core.utils.git_repo as _git_repo
import quickscale_core.utils.git_tags as _git_tags
from quickscale_core.generator.runtime_pins import LOCKSTEP_DISTRIBUTIONS

import quickscale_cli.commands._module_update_index as _module_update_index
import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_cli.commands._module_update_ownership as _module_update_ownership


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
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "fetch",
            "--no-tags",
            "--no-write-fetch-head",
            "--quiet",
            "--",
            remote,
            commit,
        ],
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


def _lockstep_dependencies(document: object) -> dict[str, object]:
    """Return one pyproject document's poetry dependencies, or ``{}``."""
    if not isinstance(document, dict):
        return {}
    tool = document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    return dependencies if isinstance(dependencies, dict) else {}


def _root_wheel_paths(
    document_bytes: bytes | None, project_path: Path
) -> dict[str, Path]:
    """Return resolved root-pinned wheel paths from one root pyproject."""
    if document_bytes is None:
        return {}
    try:
        dependencies = _lockstep_dependencies(
            tomllib.loads(document_bytes.decode("utf-8"))
        )
    except UnicodeDecodeError, tomllib.TOMLDecodeError:
        return {}
    wheels: dict[str, Path] = {}
    for distribution in LOCKSTEP_DISTRIBUTIONS:
        value = dependencies.get(distribution)
        if isinstance(value, dict) and isinstance(value.get("path"), str):
            wheels[distribution] = (project_path / value["path"]).resolve()
    return wheels


def _head_root_wheels(project_path: Path) -> dict[str, Path]:
    """Return wheel paths the committed ``HEAD`` root pin selects.

    Root evidence comes from the committed tree only, so an
    uncommitted root edit cannot retroactively authorize a module
    wheel pin.  Unreadable or absent evidence yields an empty map.
    """
    return _root_wheel_paths(
        _module_update_ownership._commit_path_bytes(
            project_path, "HEAD", "pyproject.toml"
        ),
        project_path,
    )


def _tree_entry_at(
    project_path: Path, commit: str, prefix: str, pyproject_rel: str
) -> tuple[str, str] | None:
    """Return the (mode, blob) entry at *prefix/pyproject_rel* in *commit*."""
    tree = _module_update_index._commit_tree_at(project_path, commit, prefix)
    if tree is None:
        return None
    return _module_update_index._tree_entry_map(project_path, tree).get(pyproject_rel)


def _install_commit_preserved_entry(
    project_path: Path,
    prefix: str,
    pyproject_rel: str,
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
) -> tuple[str, str] | None:
    """Return the pyproject entry from the receipt's installation commit.

    The installation commit is the oldest commit of the current
    uninterrupted installation whose recorded ``ModuleState`` entry
    for *module* matches the full receipt (version, commit and
    branch): a same-version reseal records a new commit, and matching
    the version alone would bind preservation to the superseded
    seal's image.  The walk stops at the first older commit recording
    a removal or a different receipt, so a previous installation of
    the same release cannot authorize the current one's pins.  Later
    same-receipt state commits cannot retroactively authorize a pin
    edit, because the oldest full-receipt commit still carries the
    image the current installation itself committed.  Unreadable or
    truncated history raises ``OSError`` so the proof classifies it
    local-unreadable instead of inferring preservation across the
    gap; a shallow repository yields no preserved evidence.  No
    matching commit yields ``None``.
    """
    shallow = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "rev-parse", "--is-shallow-repository"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if shallow.returncode == 0 and shallow.stdout.strip() == "true":
        return None
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "log",
            "--first-parent",
            "--format=%H",
            "HEAD",
            "--",
            ".quickscale/state.yml",
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise OSError(
            f"cannot read state history for the seal receipt: {result.stderr.strip()}"
        )
    oldest: str | None = None
    for sha in result.stdout.splitlines():
        state_bytes = _module_update_ownership._commit_path_bytes(
            project_path, sha.strip(), ".quickscale/state.yml"
        )
        if state_bytes is None:
            raise OSError(
                f"cannot read recorded state at {sha.strip()} for the seal receipt"
            )
        try:
            document = yaml.safe_load(state_bytes.decode("utf-8"))
        except (UnicodeDecodeError, yaml.YAMLError) as error:
            raise OSError(
                f"cannot parse recorded state at {sha.strip()} for the seal receipt: {error}"
            ) from error
        modules = document.get("modules") if isinstance(document, dict) else None
        entry = modules.get(module) if isinstance(modules, dict) else None
        if not isinstance(entry, dict):
            break
        if entry.get("version") != receipt_version:
            break
        if entry.get("commit_sha") != receipt_commit_sha:
            break
        if receipt_branch is not None and entry.get("branch") != receipt_branch:
            break
        oldest = sha.strip()
    if oldest is None:
        return None
    return _tree_entry_at(project_path, oldest, prefix, pyproject_rel)


def _receipt_problem(
    module_state: Any,
) -> tuple[str, str, str, str | None] | str:
    """Return the receipt fields, or a refusal reason when incomplete.

    A recorded branch must be the canonical split branch; an absent
    branch derives the canonical one.  Version and commit are required:
    without them no seal can be resolved at all.
    """
    name = str(module_state.name)
    version = module_state.version
    commit_sha = module_state.commit_sha
    if not version or not commit_sha:
        return (
            "the seal receipt recorded in state is incomplete "
            "(version and commit_sha are required)"
        )
    try:
        canonical_branch = _git_naming.resolve_split_branch(name)
    except _git_errors.GitError as error:
        return f"invalid split reference for {name}: {error}"
    recorded_branch = getattr(module_state, "branch", None)
    if recorded_branch is not None and recorded_branch != canonical_branch:
        return (
            f"seal receipt branch {recorded_branch!r} is not the "
            f"canonical split branch {canonical_branch!r}"
        )
    return name, str(version), str(commit_sha), recorded_branch


def _install_evidence(
    project_path: Path,
    prefix: str,
    name: str,
    version: str,
    commit_sha: str,
    recorded_branch: str | None,
) -> tuple[str, str, tuple[str, str] | None, dict[str, Path]]:
    """Return (pyproject_rel, install_prefix, preserved_entry, root_wheels).

    The pyproject path follows the writer's effective install path;
    preserved evidence is the receipt installation commit's exact
    entry, shared by both trees so a downgrade committed into HEAD
    cannot authorize the staged tree it also occupies.
    """
    install_prefix = prefix
    pyproject_rel = "pyproject.toml"
    install_path = _dependency_io.resolve_embedded_module_install_path(
        project_path, name
    )
    if install_path is not None:
        relative_install = install_path.relative_to(project_path / prefix)
        if relative_install.parts:
            install_prefix = f"{prefix}/{relative_install.as_posix()}"
            pyproject_rel = f"{relative_install.as_posix()}/pyproject.toml"
    preserved = _install_commit_preserved_entry(
        project_path, prefix, pyproject_rel, name, version, commit_sha, recorded_branch
    )
    return pyproject_rel, install_prefix, preserved, _head_root_wheels(project_path)
