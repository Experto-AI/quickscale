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
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import quickscale_cli.commands._module_update_journal as _module_update_journal


def _tree_entry_status(
    project_path: Path, tree: str, relative: str
) -> tuple[str, str | None]:
    """Classify *relative* in *tree* as present, absent or unreadable.

    Absence is proven only against a successfully listed tree: no entry
    at *relative* in a listed tree is ``absent``.  An entry successfully
    listed as a non-tree object (a blob, symlink or gitlink at the
    prefix) is ``not_tree``: a readable type mismatch, not absence and
    not a read failure.  An entry whose subtree object cannot be read
    and any listing failure are ``unreadable``, never absence.  A
    present entry returns its tree hash.
    """
    listing = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "ls-tree", "-z", tree, "--", relative],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if listing.returncode != 0:
        return "unreadable", None
    entry_sha: str | None = None
    for record in listing.stdout.split("\0"):
        if not record:
            continue
        metadata, _, path = record.partition("\t")
        if path != relative:
            continue
        fields = metadata.split()
        if len(fields) < 3:
            return "unreadable", None
        if fields[1] != "tree":
            return "not_tree", None
        entry_sha = fields[2]
        break
    if entry_sha is None:
        return "absent", None
    kind = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "cat-file", "-t", entry_sha],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if kind.returncode != 0 or kind.stdout.strip() != "tree":
        return "unreadable", None
    return "present", entry_sha


def _readably_absent_prefix(project_path: Path, relative: str) -> bool:
    """Return whether *relative* is readable-absent on disk and in ``HEAD``.

    The worktree side holds no non-ignored file at or under the prefix
    (a missing path, an empty directory, or only ignored files) and
    the committed ``HEAD`` tree lists no entry there.  An unreadable
    ``HEAD`` listing is not readable absence.
    """
    untracked = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "ls-files",
            "--others",
            "--exclude-standard",
            "-z",
            "--",
            relative,
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if untracked.returncode != 0 or untracked.stdout.strip("\0"):
        return False
    status, _tree = _tree_entry_status(project_path, "HEAD", relative)
    return status == "absent"


def _worktree_tree_status(project_path: Path, relative: str) -> tuple[str, str | None]:
    """Classify *relative*'s worktree tree as present, absent or unreadable.

    The classification covers untracked files and deletions, so the
    worktree state is staged into a temporary index instead of trusting
    the live index.  A staging or listing failure is ``unreadable``; a
    successfully written tree with no entry at *relative* (including an
    empty or deleted directory) is ``absent``.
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
                # ``git add`` refuses a pathspec that matches nothing,
                # which is exactly a prefix absent from both HEAD and
                # the worktree (a committed deletion): the temporary
                # index already holds HEAD there, so staging is done.
                # A readable file or symlink now sits at the prefix
                # (including one Git ignores and therefore refuses to
                # stage): that is a readable type mismatch, not a
                # staging failure.
                if command[0] == "add":
                    prefix_path = project_path / relative
                    if prefix_path.is_file() or prefix_path.is_symlink():
                        return "not_tree", None
                    if _readably_absent_prefix(project_path, relative):
                        break
                return "unreadable", None
            if command[0] == "add":
                # ``git add`` can warn ``could not open directory``
                # (permission denied) yet exit 0 while retaining the
                # HEAD entries staged by ``read-tree``, so a zero exit
                # alone never proves the worktree was inspected.
                stderr = staged.stderr.lower()
                if "permission denied" in stderr or (
                    "could not open directory" in stderr
                ):
                    return "unreadable", None
        write = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "write-tree"],  # noqa: S607
            cwd=project_path,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if write.returncode != 0:
            return "unreadable", None
        return _tree_entry_status(project_path, write.stdout.strip(), relative)


def _worktree_tree_at(project_path: Path, relative: str) -> str | None:
    """Return *relative*'s worktree tree hash, or ``None`` when unavailable."""
    status, tree = _worktree_tree_status(project_path, relative)
    return tree if status == "present" else None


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
    status, tree = _tree_entry_status(project_path, commit, relative)
    return tree if status == "present" else None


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


def _index_tree_status(
    project_path: Path, index_tree: str | None, relative: str
) -> tuple[str, str | None]:
    """Classify *relative* in the staged tree as present, absent or unreadable.

    A missing index tree is ``unreadable``, never absence; absence is
    proven only by a successfully listed index tree with no entry at
    *relative*, while an entry whose subtree object cannot be read
    stays ``unreadable``.
    """
    if index_tree is None:
        return "unreadable", None
    return _tree_entry_status(project_path, index_tree, relative)


def _read_index_text(project_path: Path, relative: str) -> str | None:
    """Return the staged content of *relative*, or ``None`` when unstaged.

    Bytes are decoded without newline translation so CRLF staged content
    compares byte-for-byte with the worktree's CRLF lines.
    """
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "show", f":{relative}"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        check=False,
    )
    return result.stdout.decode("utf-8") if result.returncode == 0 else None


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


def _git_dir_pair(project_path: Path) -> tuple[Path, Path] | None:
    """Return ``(git_dir, common_dir)`` for *project_path*, or ``None``."""
    resolved = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "rev-parse",
            "--path-format=absolute",
            "--absolute-git-dir",
            "--git-common-dir",
        ],
        cwd=project_path,
        capture_output=True,
        check=False,
    )
    if resolved.returncode != 0:
        return None
    lines = resolved.stdout.decode("utf-8").splitlines()
    if len(lines) != 2:
        return None
    return Path(lines[0].strip()), Path(lines[1].strip())


def _stage_effective_index(project_path: Path, temp_git: Path) -> None:
    """Copy the caller-selected Git index into the scratch git dir, if any.

    The staged side of the proof inspects Git's effective index, so a
    caller ``GIT_INDEX_FILE`` pointing at an alternate index must be
    inspected as a scratch copy (its absence as no index at all),
    never silently replaced by the copied default index and never
    written through.  A relative selection resolves against the
    project path, the working directory of the proof's Git calls.
    """
    selected = os.environ.get("GIT_INDEX_FILE")
    if selected is None:
        return
    path = Path(selected)
    if not path.is_absolute():
        path = project_path / path
    target = temp_git / "index"
    if path.is_file():
        shutil.copy2(path, target)
    else:
        target.unlink(missing_ok=True)


@contextmanager
def _proof_git_environment(
    temp_git: Path, project_path: Path, temp_common: Path | None = None
) -> Iterator[None]:
    """Point child Git processes at *temp_git* with write-prone features off.

    ``GIT_COMMON_DIR`` is rebound to the scratch common dir and
    ``GIT_INDEX_FILE`` to the scratch index copy (see
    ``_stage_effective_index``): either caller value retained would
    let Git write objects or index metadata into the live
    repository despite ``GIT_DIR`` pointing at the copy.
    """
    config_index = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    keys = (
        "GIT_DIR",
        "GIT_COMMON_DIR",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_WORK_TREE",
        "GIT_CONFIG_COUNT",
        f"GIT_CONFIG_KEY_{config_index}",
        f"GIT_CONFIG_VALUE_{config_index}",
        f"GIT_CONFIG_KEY_{config_index + 1}",
        f"GIT_CONFIG_VALUE_{config_index + 1}",
        f"GIT_CONFIG_KEY_{config_index + 2}",
        f"GIT_CONFIG_VALUE_{config_index + 2}",
    )
    saved = {key: os.environ.get(key) for key in keys}
    os.environ.pop("GIT_OBJECT_DIRECTORY", None)
    os.environ.pop("GIT_ALTERNATE_OBJECT_DIRECTORIES", None)
    os.environ["GIT_INDEX_FILE"] = str(temp_git / "index")
    os.environ["GIT_DIR"] = str(temp_git)
    os.environ["GIT_COMMON_DIR"] = str(temp_common or temp_git)
    os.environ["GIT_WORK_TREE"] = str(project_path)
    os.environ["GIT_CONFIG_COUNT"] = str(config_index + 3)
    os.environ[f"GIT_CONFIG_KEY_{config_index}"] = "core.splitIndex"
    os.environ[f"GIT_CONFIG_VALUE_{config_index}"] = "false"
    os.environ[f"GIT_CONFIG_KEY_{config_index + 1}"] = "gc.auto"
    os.environ[f"GIT_CONFIG_VALUE_{config_index + 1}"] = "0"
    os.environ[f"GIT_CONFIG_KEY_{config_index + 2}"] = "maintenance.auto"
    os.environ[f"GIT_CONFIG_VALUE_{config_index + 2}"] = "false"
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@contextmanager
def _linked_worktree_isolation(
    project_path: Path, git_dir: Path, common_dir: Path
) -> Iterator[None]:
    """Isolate a linked worktree by copying its git dir and the common dir.

    Both copies are real (never hardlinks) in system temp, and the
    copied per-worktree git dir's ``commondir`` file is rewritten to
    the copied common dir, so fetches, split-index writes and every
    other Git metadata write land in temp while the live per-worktree
    and common directories stay byte-identical.
    """
    with TemporaryDirectory(prefix="quickscale-seal-linked-") as temp_root:
        temp_common = Path(temp_root) / "common"
        temp_git = Path(temp_root) / "gitdir"
        shutil.copytree(common_dir, temp_common, copy_function=shutil.copy2)
        shutil.copytree(git_dir, temp_git, copy_function=shutil.copy2)
        commondir_file = temp_git / "commondir"
        if commondir_file.is_file():
            commondir_file.write_text(str(temp_common) + "\n")
        _stage_effective_index(project_path, temp_git)
        with _proof_git_environment(temp_git, project_path, temp_common):
            yield


@contextmanager
def _isolated_git_object_store(project_path: Path) -> Iterator[None]:
    """Run the proof against a throwaway copy of ``.git`` in system temp.

    Fetches, temporary-index staging and auto-maintenance all write
    Git metadata, and child Git processes do not reliably honor a
    redirected object directory, so the only write-free boundary is a
    real copy outside the project: ``GIT_DIR`` points at the copy for
    the proof's duration and no live inode is linked or written.
    Linked worktrees copy both their per-worktree git dir and the
    common dir (see ``_linked_worktree_isolation``); only a git dir
    that is not a directory falls back to a temporary object
    directory over the live store as alternate, with split-index,
    gc and maintenance writes disabled.  When no git directory
    resolves the proof runs unisolated.
    """
    pair = _git_dir_pair(project_path)
    if pair is None:
        yield
        return
    git_dir, common_dir = pair
    if not git_dir.is_dir():
        with _object_directory_isolation(git_dir, common_dir):
            yield
        return
    if git_dir != common_dir:
        with _linked_worktree_isolation(project_path, git_dir, common_dir):
            yield
        return
    with TemporaryDirectory(prefix="quickscale-seal-git-") as temp_root:
        temp_git = Path(temp_root) / "git"
        # Real copies only: any hardlink into live ``.git`` bumps the
        # live inode's link count/ctime, and Git rewrites some files in
        # place.  The copy lives outside the project, so scratch never
        # appears under the live git directory either.
        shutil.copytree(git_dir, temp_git, copy_function=shutil.copy2)
        _stage_effective_index(project_path, temp_git)
        with _proof_git_environment(temp_git, project_path):
            yield


@contextmanager
def _object_directory_isolation(git_dir: Path, common_dir: Path) -> Iterator[None]:
    """Last-resort isolation via a temp object store over the live store.

    Object writes redirect to temp, and split-index, gc and
    maintenance writes are disabled through the environment so no
    other metadata write reaches the live git directory.  A caller
    ``GIT_INDEX_FILE`` selection cannot be copied inspectably on
    this path, so it refuses before any proof instead of silently
    inspecting the default index.
    """
    if os.environ.get("GIT_INDEX_FILE") is not None:
        raise OSError(
            "seal proof cannot isolate a caller-selected Git index "
            "on this path; unset GIT_INDEX_FILE and re-run"
        )
    live_objects = common_dir / "objects"
    if not live_objects.is_dir():
        yield
        return
    config_index = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    keys = (
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR",
        "GIT_CONFIG_COUNT",
        f"GIT_CONFIG_KEY_{config_index}",
        f"GIT_CONFIG_VALUE_{config_index}",
        f"GIT_CONFIG_KEY_{config_index + 1}",
        f"GIT_CONFIG_VALUE_{config_index + 1}",
        f"GIT_CONFIG_KEY_{config_index + 2}",
        f"GIT_CONFIG_VALUE_{config_index + 2}",
    )
    saved = {key: os.environ.get(key) for key in keys}
    with TemporaryDirectory(prefix="quickscale-seal-objects-") as temp_dir:
        existing = saved["GIT_ALTERNATE_OBJECT_DIRECTORIES"]
        os.environ["GIT_OBJECT_DIRECTORY"] = temp_dir
        os.environ["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = (
            f"{live_objects}{os.pathsep}{existing}" if existing else str(live_objects)
        )
        os.environ["GIT_COMMON_DIR"] = str(common_dir)
        os.environ["GIT_CONFIG_COUNT"] = str(config_index + 3)
        os.environ[f"GIT_CONFIG_KEY_{config_index}"] = "core.splitIndex"
        os.environ[f"GIT_CONFIG_VALUE_{config_index}"] = "false"
        os.environ[f"GIT_CONFIG_KEY_{config_index + 1}"] = "gc.auto"
        os.environ[f"GIT_CONFIG_VALUE_{config_index + 1}"] = "0"
        os.environ[f"GIT_CONFIG_KEY_{config_index + 2}"] = "maintenance.auto"
        os.environ[f"GIT_CONFIG_VALUE_{config_index + 2}"] = "false"
        try:
            yield
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
