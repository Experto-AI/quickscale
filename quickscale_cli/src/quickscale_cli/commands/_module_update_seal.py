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

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import quickscale_core.utils.git_errors as _git_errors
import quickscale_core.utils.git_naming as _git_naming
import quickscale_core.utils.git_repo as _git_repo
import quickscale_core.utils.git_tags as _git_tags
from quickscale_core.generator.runtime_pins import LOCKSTEP_DISTRIBUTIONS

import quickscale_cli.commands._module_update_index as _module_update_index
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


def _tree_entry_at(
    project_path: Path, commit: str, prefix: str, pyproject_rel: str
) -> tuple[str, str] | None:
    """Return the (mode, blob) entry at *prefix/pyproject_rel* in *commit*.

    A readably absent or non-tree module subtree yields ``None`` (no
    preserved evidence); a subtree object Git cannot read raises
    ``OSError`` so the proof classifies the history local-unreadable
    instead of treating the preserved pin as a proved edit.
    """
    status, tree = _module_update_index._tree_entry_status(project_path, commit, prefix)
    if status == "unreadable":
        raise OSError(
            f"cannot read recorded module tree at {commit} for the seal receipt"
        )
    if status != "present" or tree is None:
        return None
    return _module_update_index._tree_entry_map(project_path, tree).get(pyproject_rel)


def _differing_blob_unreadable(
    project_path: Path,
    installed_tree: str,
    seal_entries: dict[str, tuple[str, str]],
) -> bool:
    """Return whether a differing entry's blob cannot be read.

    The tree listing stays readable when a blob object is lost, so
    entry hashes alone would name the path divergent; the content
    comparison cannot be completed instead (for the pin image
    included), which is local evidence trouble.  Entries equal to
    the seal need no comparison and never count.
    """
    installed = _module_update_index._tree_entry_map(project_path, installed_tree)
    for path, entry in installed.items():
        if seal_entries.get(path) == entry:
            continue
        if _module_update_ownership._blob_bytes(project_path, entry[1]) is None:
            return True
        seal_entry = seal_entries.get(path)
        if seal_entry is not None and (
            _module_update_ownership._blob_bytes(project_path, seal_entry[1]) is None
        ):
            return True
    return False


def _state_entry_at(project_path: Path, sha: str, module: str) -> dict[str, Any] | None:
    """Return *sha*'s recorded ``ModuleState`` entry for *module*, if any.

    A commit with no recorded state (or no entry for *module*) yields
    ``None``.  A recorded state that cannot be listed or read raises
    ``OSError`` so the proof classifies the history local-unreadable
    instead of crossing the gap.
    """
    listing = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "ls-tree",
            "-z",
            sha,
            "--",
            ".quickscale/state.yml",
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if listing.returncode != 0:
        raise OSError(
            f"cannot read recorded state at {sha} for the seal receipt: "
            f"{listing.stderr.strip()}"
        )
    if not listing.stdout.strip("\0"):
        return None
    state_bytes = _module_update_ownership._commit_path_bytes(
        project_path, sha, ".quickscale/state.yml"
    )
    if state_bytes is None:
        raise OSError(f"cannot read recorded state at {sha} for the seal receipt")
    try:
        document = yaml.safe_load(state_bytes.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as error:
        raise OSError(
            f"cannot parse recorded state at {sha} for the seal receipt: {error}"
        ) from error
    modules = document.get("modules") if isinstance(document, dict) else None
    entry = modules.get(module) if isinstance(modules, dict) else None
    return entry if isinstance(entry, dict) else None


def _receipt_entry_matches(
    entry: dict[str, Any] | None,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
) -> bool:
    """Return whether one recorded state entry carries the full receipt."""
    if entry is None:
        return False
    if entry.get("version") != receipt_version:
        return False
    if entry.get("commit_sha") != receipt_commit_sha:
        return False
    return receipt_branch is None or entry.get("branch") == receipt_branch


def _receipt_matches_at(
    project_path: Path,
    sha: str,
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
) -> bool:
    """Return whether *sha* records the full receipt in its state entry."""
    return _receipt_entry_matches(
        _state_entry_at(project_path, sha, module),
        receipt_version,
        receipt_commit_sha,
        receipt_branch,
    )


def _installation_identity(entry: dict[str, Any] | None) -> dict[str, Any]:
    """Return the installation-identity fields of one recorded state entry.

    Identity is every recorded field except the mutable ``options``:
    the receipt fields plus the installation timestamps and prefix.
    The pin under proof is never part of selection, so a merge whose
    record hybridizes one branch's identity with another branch's
    options and pin still binds to the identity's installation.
    """
    if entry is None:
        return {}
    return {key: value for key, value in entry.items() if key != "options"}


def _receipt_introduction_commit(
    project_path: Path,
    start: str,
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
) -> tuple[str | None, list[tuple[str, str | None]]]:
    """Return the receipt introduction commit and its lineage segments.

    The walk follows the first-parent state history from *start* to the
    oldest commit recording the full receipt, stopping at the first
    older commit recording a removal, a readably absent state, or a
    different receipt; a state entry Git cannot read raises
    ``OSError`` instead.  A temporary readable absence is transparent
    when the entry restored after it has the same installation
    identity as the entry before it (the walk continues to the
    original introduction), and a boundary when the identity
    changes, so a state-only restoration of the same receipt never
    earns fresh preservation for the module image it happens to
    carry.  A merge commit is never itself the
    introduction when a parent already carries the receipt: the walk
    descends the carrying parent whose installation identity (see
    ``_installation_identity``) equals the merge record's identity,
    to the introducing commit there, so a merge importing the
    receipt cannot authorize a pin edited after the actual
    installation, and a merge keeping one branch's installation
    identity still proves by that branch's introduction even when its
    options or pin came from the other branch.  A merge whose no
    parent carries the receipt, or whose identity no carrying parent
    matches, conjured its record in resolution and yields no
    introduction.  Identity-tied carrying parents share one
    installation identity and bind to the first such parent.

    Segments are ``(segment start, excluded stop)`` first-parent
    chains: each restart at a selected parent closes the segment
    above its merge, and the final segment ends at the introduction
    commit inclusive.  Root-wheel evidence is scanned only on these
    segments, so a later merge cannot supply it retroactively.
    """
    current = start
    segments: list[tuple[str, str | None]] = []
    while True:
        segment_start = current
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "git",
                "log",
                "--first-parent",
                "--format=%H %P",
                current,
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

        def _selected_parent(
            sha: str,
            parents: tuple[str, ...],
            entry: dict[str, Any] | None,
        ) -> str | None:
            """Return the carrying parent lineage *sha*'s record selects."""
            carrying = [
                parent
                for parent in parents
                if _receipt_matches_at(
                    project_path,
                    parent,
                    module,
                    receipt_version,
                    receipt_commit_sha,
                    receipt_branch,
                )
            ]
            if not carrying:
                return None
            pool = [
                parent
                for parent in carrying
                if _installation_identity(_state_entry_at(project_path, parent, module))
                == _installation_identity(entry)
            ]
            if not pool:
                return None
            return pool[0]

        candidate: str | None = None
        candidate_parents: tuple[str, ...] = ()
        candidate_selected: str | None = None
        candidate_entry: dict[str, Any] | None = None
        restart_from: str | None = None
        restart_merge: str | None = None
        absence_pending = False
        for line in result.stdout.splitlines():
            fields = line.split()
            if not fields:
                continue
            sha = fields[0]
            entry = _state_entry_at(project_path, sha, module)
            if entry is None:
                # Readable absence (state or module entry deleted) is
                # a boundary only when the installation identity
                # changes across it.  Restoring the identical entry
                # after a temporary absence is transparent: the walk
                # continues to the original introduction instead of
                # blessing the restoration commit's module image.
                if candidate is None:
                    break
                absence_pending = True
                continue
            if absence_pending and _installation_identity(
                entry
            ) != _installation_identity(candidate_entry):
                break
            absence_pending = False
            if not _receipt_entry_matches(
                entry, receipt_version, receipt_commit_sha, receipt_branch
            ):
                break
            parents = tuple(fields[1:])
            selected: str | None = None
            if len(parents) > 1:
                selected = _selected_parent(sha, parents, entry)
                if selected is None:
                    return None, segments
                if selected != parents[0]:
                    restart_from = selected
                    restart_merge = sha
                    break
            candidate = sha
            candidate_parents = parents
            candidate_selected = selected
            candidate_entry = entry
        if restart_from is not None:
            segments.append((segment_start, restart_merge))
            current = restart_from
            continue
        if candidate is None:
            return None, segments
        if len(candidate_parents) <= 1:
            segments.append((segment_start, None))
            return candidate, segments
        # The oldest matching commit is a merge whose first parent
        # carries the receipt: descend the selected lineage for the
        # true introduction instead of blessing the merge commit.
        segments.append((segment_start, candidate))
        current = candidate_selected or candidate_parents[0]


def _segment_pyproject_commits(
    project_path: Path,
    start: str,
    stop: str | None,
    introduction: str,
    pyproject_path: str,
) -> list[tuple[str, ...]]:
    """Return one lineage segment's pyproject-touching commits, newest first.

    The range is explicit per segment (``stop..start`` for a segment
    above a restart merge, ``introduction^..start`` for the final
    segment) so a boundary commit that never touched the pyproject
    still bounds the scan, and commits from the unselected
    first-parent side below a restart merge never enter it.
    """
    if stop is not None:
        range_spec = f"{stop}..{start}"
    else:
        parents = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "git",
                "rev-list",
                "--parents",
                "-1",
                introduction,
            ],
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
        if parents.returncode != 0:
            raise OSError(
                "cannot read root pin history for the seal receipt: "
                f"{parents.stderr.strip()}"
            )
        range_spec = (
            f"{introduction}^..{start}" if len(parents.stdout.split()) > 1 else start
        )
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "log",
            "--first-parent",
            "--format=%H %P",
            range_spec,
            "--",
            pyproject_path,
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise OSError(
            "cannot read root pin history for the seal receipt: "
            f"{result.stderr.strip()}"
        )
    return [tuple(line.split()) for line in result.stdout.splitlines() if line.strip()]


def _root_wheels_at(project_path: Path, sha: str) -> dict[str, Path]:
    """Return the root wheels selected by *sha*'s root pyproject.

    A readably absent root pyproject yields no wheels; a recorded
    root pyproject whose blob cannot be read raises ``OSError`` so
    the proof classifies the history local-unreadable instead of
    treating the historical selection as absent.
    """
    listing = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "ls-tree",
            "-z",
            sha,
            "--",
            "pyproject.toml",
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if listing.returncode != 0:
        raise OSError(
            f"cannot read recorded root pyproject at {sha} for the seal receipt: "
            f"{listing.stderr.strip()}"
        )
    if not listing.stdout.strip("\0"):
        return {}
    document_bytes = _module_update_ownership._commit_path_bytes(
        project_path, sha, "pyproject.toml"
    )
    if document_bytes is None:
        raise OSError(
            f"cannot read recorded root pyproject at {sha} for the seal receipt"
        )
    return _root_wheel_paths(document_bytes, project_path)


def _lineage_root_wheels(
    project_path: Path,
    segments: list[tuple[str, str | None]],
    introduction: str,
    prefix: str,
    pyproject_rel: str,
    installed_entries: Iterable[tuple[str, str]],
) -> dict[str, tuple[Path, ...]]:
    """Return root wheels selected when each installed pin image was introduced.

    For each distinct installed pyproject entry, the pin-introduction
    commit is the oldest commit on the selected installation lineage
    (the walk's first-parent segments, bounded by explicit ranges)
    carrying that exact entry; only the root pin in that commit's
    tree supplies reuse evidence for it.  A root selection arriving
    later — by merge, by an unrelated edit, or retired before the
    introduction — therefore never authorizes the pin, while a
    genuine writer-reuse commit (which emits the module pin under
    the root pin already selecting the wheel) does.
    """
    lineage: list[tuple[str, ...]] = []
    for start, stop in segments:
        lineage.extend(
            _segment_pyproject_commits(
                project_path, start, stop, introduction, f"{prefix}/{pyproject_rel}"
            )
        )
    remaining = set(installed_entries)
    introduction_by_entry: dict[tuple[str, str], str] = {}
    for fields in lineage:
        if not remaining:
            break
        if len(fields) > 2:
            # A merge commit never introduces a pin image for this
            # binding: its tree can combine one branch's module pin
            # with another branch's root selection, evidence no
            # single writer ever produced.
            continue
        sha = fields[0]
        entry = _tree_entry_at(project_path, sha, prefix, pyproject_rel)
        for installed in list(remaining):
            if entry == installed:
                introduction_by_entry[installed] = sha
    found: dict[str, set[Path]] = {}
    for sha in introduction_by_entry.values():
        wheels = _root_wheels_at(project_path, sha)
        for distribution, wheel in wheels.items():
            found.setdefault(distribution, set()).add(wheel)
    return {
        distribution: tuple(sorted(paths, key=str))
        for distribution, paths in found.items()
    }


def _install_lineage_evidence(
    project_path: Path,
    prefix: str,
    pyproject_rel: str,
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
    installed_entries: Iterable[tuple[str, str]] = (),
) -> tuple[tuple[str, str] | None, dict[str, tuple[Path, ...]]]:
    """Return (preserved entry, lineage root wheels) for the receipt.

    The installation commit is the introduction commit of the current
    uninterrupted installation (see ``_receipt_introduction_commit``):
    a same-version reseal records a new commit, and matching the
    version alone would bind preservation to the superseded seal's
    image.  The walk stops at the first older commit recording a
    removal, a readably absent state, or a different receipt, so a
    previous installation of the same release cannot authorize the
    current one's pins.  Later same-receipt state commits cannot
    retroactively authorize a pin edit, because the introduction
    commit still carries the image the current installation itself
    committed; a merge importing the receipt from another branch
    descends to that branch's introduction instead of blessing the
    merge commit's possibly edited image.  Root-wheel evidence is
    likewise bound to the selected lineage (see
    ``_lineage_root_wheels``).  Unreadable or truncated history
    raises ``OSError`` so the proof classifies it local-unreadable
    instead of inferring preservation across the gap; a shallow
    repository yields no preserved evidence.  No matching commit
    yields ``(None, {})``.
    """
    shallow = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "rev-parse", "--is-shallow-repository"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if shallow.returncode == 0 and shallow.stdout.strip() == "true":
        return None, {}
    introduction, segments = _receipt_introduction_commit(
        project_path,
        "HEAD",
        module,
        receipt_version,
        receipt_commit_sha,
        receipt_branch,
    )
    if introduction is None:
        return None, {}
    preserved = _tree_entry_at(project_path, introduction, prefix, pyproject_rel)
    root_wheels = _lineage_root_wheels(
        project_path, segments, introduction, prefix, pyproject_rel, installed_entries
    )
    return preserved, root_wheels
