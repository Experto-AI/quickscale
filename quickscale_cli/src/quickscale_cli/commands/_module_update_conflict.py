"""Module-pyproject pin-conflict resolution for a resumed module update.

Implementation detail of :mod:`quickscale_cli.commands._module_update`.  A
target that adds or changes a dependency beside the preserved lockstep pin
conflicts with the project's committed pin; the resolver proves the pending
merge is the transaction's own, rewrites only those lockstep lines and
concludes the merge, or leaves unproved operator work untouched.
"""

from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path
from typing import Any

import quickscale_cli.commands._module_update_helpers as _module_update_helpers
import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._module_update_ownership as _module_update_ownership
import quickscale_cli.utils._dependency_write as _dependency_write


def _read_git_text(project_path: Path, spec: str) -> str | None:
    """Return a Git object's text, or ``None`` when it cannot be read."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "show", spec],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout if result.returncode == 0 else None


def _unmerged_paths(project_path: Path) -> list[str]:
    """Return the unmerged paths in the current index."""
    status = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "status", "--porcelain=v1", "--untracked-files=no"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if status.returncode != 0:
        return []
    return [
        line[3:].strip().strip('"')
        for line in status.stdout.splitlines()
        if line[:2] in {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}
    ]


def _normalize_conflict(data: bytes) -> bytes:
    """Normalize conflict marker labels so Git's two writers compare equally."""
    lines = data.splitlines(keepends=True)
    normalized = []
    for line in lines:
        if line.startswith(b"<<<<<<<"):
            normalized.append(b"<<<<<<<\n")
        elif line.startswith(b"|||||||"):
            normalized.append(b"|||||||\n")
        elif line.startswith(b"======="):
            normalized.append(b"=======\n")
        elif line.startswith(b">>>>>>>"):
            normalized.append(b">>>>>>>\n")
        else:
            normalized.append(line)
    return b"".join(normalized)


def _conflict_image(project_path: Path, conflict: str) -> bytes:
    """Return Git's own merge-conflict image for *conflict* from its stages."""
    live = project_path / conflict
    try:
        saved = live.read_bytes()
    except OSError:
        return b""
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "checkout", "--conflict=merge", "--", conflict],  # noqa: S607
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return b""
        return live.read_bytes()
    finally:
        live.write_bytes(saved)


def _merged_pin_document(target_text: str, baseline_text: str) -> str | None:
    """Return the target document with the baseline's lockstep pins."""
    try:
        baseline_document = tomllib.loads(baseline_text)
    except tomllib.TOMLDecodeError:
        return None
    tool = baseline_document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    overrides = {
        name: dependencies[name]
        for name in _module_update_ownership._LOCKSTEP_PATH_DEPENDENCIES
        if isinstance(dependencies, dict) and name in dependencies
    }
    merged = (
        _dependency_write._rewrite_dependency_lines(target_text, overrides)
        if overrides
        else target_text
    )
    try:
        tomllib.loads(merged)
    except tomllib.TOMLDecodeError:
        return None
    return merged


def _resolve_module_pin_conflict(
    project_path: Path,
    prefix: str,
    target_sha: str,
    baseline_head: str,
) -> bool:
    """Conclude a subtree-pull conflict that only rewrites the module pyproject.

    The index stages must be the transaction's baseline and target images, and
    the live pyproject must be the unmerged conflict or the exact intended
    merged image; an operator resolution is left untouched.  The merged image
    is recorded and published atomically before the merge is concluded.
    """
    unmerged = _unmerged_paths(project_path)
    if not unmerged:
        return False
    conflict = unmerged[0]
    if (
        len(unmerged) != 1
        or not conflict.startswith(f"{prefix}/")
        or not conflict.endswith("/pyproject.toml")
    ):
        return False
    relative = conflict[len(prefix) + 1 :]
    target_text = _read_git_text(project_path, f"{target_sha}:{relative}")
    baseline_text = _read_git_text(project_path, f"{baseline_head}:{conflict}")
    ours = _read_git_text(project_path, f":2:{conflict}")
    theirs = _read_git_text(project_path, f":3:{conflict}")
    if (
        target_text is None
        or baseline_text is None
        or ours is None
        or theirs is None
        or ours != baseline_text
        or theirs != target_text
    ):
        return False
    merged = _merged_pin_document(target_text, baseline_text)
    if merged is None:
        _module_update_helpers._abort_pending_merge(project_path)
        return False
    encoded = merged.encode("utf-8")
    live_path = project_path / conflict
    try:
        live_bytes = live_path.read_bytes()
    except OSError:
        live_bytes = b""
    if live_bytes != encoded and _normalize_conflict(
        _conflict_image(project_path, conflict)
    ) != _normalize_conflict(live_bytes):
        return False  # an operator edit, leave the bytes and merge untouched
    journal = _module_update_journal._load_update_journal(project_path)
    staging_root = (
        _module_update_journal._journal_staging_root(project_path, journal)
        if journal is not None
        else None
    )
    if journal is not None:
        _module_update_journal._record_update_journal_intents(
            project_path,
            {conflict: _module_update_journal._digest_bytes(encoded)},
        )
    _module_update_io._publish_update_bytes(
        project_path, staging_root, conflict, encoded
    )
    added = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "add", "--", conflict],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if added.returncode != 0:
        _module_update_helpers._abort_pending_merge(project_path)
        return False
    committed = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "commit", "--no-edit"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if committed.returncode != 0:
        _module_update_helpers._abort_pending_merge(project_path)
        return False
    return True


def _staged_module_owned(
    project_path: Path,
    target: Any,
    journal: Any,
) -> bool:
    """Return whether the staged module tree is the target-with-baseline-pin."""
    prefix = f"modules/{target.name}"
    target_tree = _module_update_ownership._resolve_target_tree(
        project_path, target.name, target.commit_sha
    )
    if target_tree is None:
        return False
    index_tree = _module_update_ownership._write_index_tree(project_path)
    staged = _module_update_ownership._index_tree_at(project_path, index_tree, prefix)
    if staged is None:
        return False
    (
        allowed_pyproject,
        pyproject_relative,
        baseline_pyproject_digest,
        baseline_pyproject,
    ) = _module_update_ownership._module_pyproject_images(
        project_path, prefix, journal.pre_update_head, journal.intents
    )
    return _module_update_ownership._tree_files_owned(
        project_path,
        staged,
        target_tree,
        allowed_pyproject,
        pyproject_relative,
        baseline_pyproject_digest,
        baseline_pyproject,
    )


def _settle_transaction_merge(project_path: Path, journal: Any) -> None:
    """Settle or refuse a pending merge left by this transaction's pull.

    A process stop between the resolved pyproject write and its ``git add``
    leaves ``MERGE_HEAD`` and an unmerged index.  The merge is settled only
    when its transport tree and the affected images are the transaction's own;
    operator work is left untouched and the journal stays pending.
    """
    merge_head = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "rev-parse", "--verify", "MERGE_HEAD"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if merge_head.returncode != 0:
        return
    _module_update_journal._assert_journal_staging_owned(project_path, journal)
    merge_tree = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "rev-parse", "MERGE_HEAD^{tree}"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    target_trees = {
        f"modules/{target.name}": (
            target,
            _module_update_ownership._resolve_target_tree(
                project_path, target.name, target.commit_sha
            ),
        )
        for target in journal.targets
    }
    if merge_tree.returncode != 0 or merge_tree.stdout.strip() not in {
        tree for _target, tree in target_trees.values() if tree
    }:
        raise _module_update_journal._UpdateJournalError(
            "The interrupted update's pending merge is not its recorded "
            "transport target. Reconcile the module set manually."
        )

    def _target_for(path: str) -> Any | None:
        for prefix, (target, _tree) in target_trees.items():
            if path == prefix or path.startswith(prefix + "/"):
                return target
        return None

    unmerged = _unmerged_paths(project_path)
    if unmerged:
        conflict = unmerged[0]
        target = _target_for(conflict)
        if (
            len(unmerged) == 1
            and target is not None
            and conflict.endswith("/pyproject.toml")
            and _resolve_module_pin_conflict(
                project_path,
                f"modules/{target.name}",
                target.commit_sha,
                journal.pre_update_head,
            )
        ):
            return
        raise _module_update_journal._UpdateJournalError(
            "The interrupted update's pending merge could not be proved and "
            "resolved. Reconcile the module set manually."
        )
    status = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "status", "--porcelain=v1", "--untracked-files=no"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if status.returncode != 0:
        raise _module_update_journal._UpdateJournalError(
            "The interrupted update's pending merge could not be inspected. "
            "Reconcile the module set manually."
        )
    paths = [
        line[3:].strip().strip('"')
        for line in status.stdout.splitlines()
        if line.strip()
    ]
    if not paths:
        _module_update_helpers._abort_pending_merge(project_path)
        return
    targets = {_target_for(path) for path in paths}
    if None in targets or len(targets) != 1:
        raise _module_update_journal._UpdateJournalError(
            "The interrupted update's pending merge holds paths outside its "
            "recorded targets. Reconcile the module set manually."
        )
    target = targets.pop()
    if not _staged_module_owned(project_path, target, journal):
        raise _module_update_journal._UpdateJournalError(
            "The interrupted update's staged module image is not its recorded "
            "target. Reconcile the module set manually."
        )
    committed = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "commit", "--no-edit"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if committed.returncode == 0:
        return
    _module_update_helpers._abort_pending_merge(project_path)
    raise _module_update_journal._UpdateJournalError(
        "The interrupted update's pending merge could not be concluded. "
        "Reconcile the module set manually."
    )
