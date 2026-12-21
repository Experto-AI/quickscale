"""Read-only index and tree views for a resumed module update.

The ownership checks compare the live index, the worktree tree and a recorded
commit without writing the live index.  ``git write-tree`` refreshes the
index's cache-tree extension, so it runs against a temporary copy and a
worktree tree is staged into a temporary index; the live index stays
byte-identical for the checks that follow.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import quickscale_cli.commands._module_update_journal as _module_update_journal


def _worktree_tree_at(project_path: Path, relative: str) -> str | None:
    """Return *relative*'s worktree tree hash, or ``None`` when unavailable.

    The hash must cover untracked files and deletions, so the worktree state is
    staged into a temporary index instead of trusting the live index.
    """
    with TemporaryDirectory(prefix="quickscale-update-tree-") as temp_dir:
        env = dict(os.environ)
        env["GIT_INDEX_FILE"] = str(Path(temp_dir) / "index")
        for command in (["read-tree", "HEAD"], ["add", "-A", "--", relative]):
            staged = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                ["git", *command],  # noqa: S607
                cwd=project_path,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            if staged.returncode != 0:
                return None
        write = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "write-tree"],  # noqa: S607
            cwd=project_path,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if write.returncode != 0:
            return None
        inner = f"{write.stdout.strip()}:{relative}"
        kind = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "cat-file", "-t", inner],  # noqa: S607
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
        if kind.returncode != 0 or kind.stdout.strip() != "tree":
            return None
        tree = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "rev-parse", inner],  # noqa: S607
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
        if tree.returncode != 0:
            return None
        return tree.stdout.strip()


def _git_file_mode(path: Path) -> str | None:
    """Return the Git mode a regular file or symlink would stage, or ``None``."""
    try:
        mode = path.lstat().st_mode
    except OSError:
        return None
    if stat.S_ISLNK(mode):
        return "120000"
    if stat.S_ISREG(mode):
        return "100755" if mode & stat.S_IXUSR else "100644"
    return None


def _commit_path_mode(project_path: Path, commit: str, relative: str) -> str | None:
    """Return *relative*'s Git mode at *commit*, or ``None`` when absent."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "ls-tree", "-z", commit, "--", relative],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not result.stdout:
        return None
    metadata, _, _ = result.stdout.partition("\t")
    fields = metadata.split()
    return fields[0] if fields else None


def _index_path_mode(
    project_path: Path, index_tree: str | None, relative: str
) -> str | None:
    """Return *relative*'s staged Git mode, or ``None`` when absent."""
    if index_tree is None:
        return None
    return _commit_path_mode(project_path, index_tree, relative)


def _commit_tree_at(project_path: Path, commit: str, relative: str) -> str | None:
    """Return *relative*'s tree hash at *commit*, or ``None`` when not a tree."""
    spec = f"{commit}:{relative}"
    kind = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "cat-file", "-t", spec],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if kind.returncode != 0 or kind.stdout.strip() != "tree":
        return None
    tree = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "rev-parse", spec],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    return tree.stdout.strip() if tree.returncode == 0 else None


def _write_index_tree(project_path: Path) -> str | None:
    """Return the live index's tree object without writing the live index.

    ``git write-tree`` updates the index's cache-tree extension, so the call
    runs against a temporary copy of the index; the live worktree and index
    stay byte-identical for the ownership checks that follow.
    """
    index_path = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "rev-parse", "--git-path", "index"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if index_path.returncode != 0 or not index_path.stdout.strip():
        return None
    live_index = Path(index_path.stdout.strip())
    if not live_index.is_absolute():
        live_index = project_path / live_index
    if not live_index.is_file():
        return None
    with TemporaryDirectory(prefix="quickscale-index-tree-") as temp_dir:
        temp_index = Path(temp_dir) / "index"
        shutil.copy2(live_index, temp_index)
        env = dict(os.environ)
        env["GIT_INDEX_FILE"] = str(temp_index)
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "write-tree"],  # noqa: S607
            cwd=project_path,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return None
        return result.stdout.strip() or None


def _index_tree_at(
    project_path: Path, index_tree: str | None, relative: str
) -> str | None:
    """Return *relative*'s tree hash in *index_tree*, or ``None``."""
    if index_tree is None:
        return None
    return _commit_tree_at(project_path, index_tree, relative)


def _read_index_text(project_path: Path, relative: str) -> str | None:
    """Return the staged content of *relative*, or ``None`` when unstaged."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "show", f":{relative}"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout if result.returncode == 0 else None


def _tree_entry_map(project_path: Path, tree: str) -> dict[str, tuple[str, str]]:
    """Return ``{path: (mode, object)}`` for a Git tree.

    Tracked bytecode entries are included: callers that treat bytecode
    as ownership-neutral filter them through their digest-input rule.
    """
    listing = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "ls-tree", "-r", "-z", tree],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if listing.returncode != 0:
        raise _module_update_journal._UpdateJournalError(
            f"Cannot read the target tree {tree[:12]} while resuming the "
            "interrupted update."
        )
    entries: dict[str, tuple[str, str]] = {}
    for record in listing.stdout.split("\0"):
        if not record:
            continue
        metadata, _, path = record.partition("\t")
        fields = metadata.split()
        if len(fields) < 3 or fields[1] not in {"blob", "commit"}:
            continue
        entries[path] = (fields[0], fields[2])
    return entries


def _tree_modes_owned(
    project_path: Path,
    current_tree: str,
    baseline_tree: str | None,
    target_tree: str | None,
) -> bool:
    """Return whether every current path keeps a baseline or target Git mode."""
    current = _tree_entry_map(project_path, current_tree)
    baseline = _tree_entry_map(project_path, baseline_tree) if baseline_tree else {}
    target = _tree_entry_map(project_path, target_tree) if target_tree else {}
    for path, (mode, _object) in current.items():
        allowed = {
            entry[0]
            for entry in (baseline.get(path), target.get(path))
            if entry is not None
        }
        if not allowed:
            if path.endswith((".pyc", ".pyo")) or "__pycache__" in Path(path).parts:
                return False
            if mode != "100644":
                return False
            continue
        if mode not in allowed:
            return False
    return True
