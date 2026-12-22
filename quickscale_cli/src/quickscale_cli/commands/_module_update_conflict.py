"""Module-pyproject pin-conflict resolution for a resumed module update.

Implementation detail of :mod:`quickscale_cli.commands._module_update`.  A
target that adds or changes a dependency beside the preserved lockstep pin
conflicts with the project's committed pin; the resolver proves the pending
merge is the transaction's own, rewrites only those lockstep lines and
concludes the merge, or leaves unproved operator work untouched.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any

import quickscale_cli.commands._module_update_helpers as _module_update_helpers
import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._module_update_journal_model as _journal_model
import quickscale_cli.commands._module_update_journal_staging as _journal_staging
import quickscale_cli.commands._module_update_ownership as _module_update_ownership
import quickscale_cli.utils._dependency_write as _dependency_write


def _read_git_text(project_path: Path, spec: str) -> str | None:
    """Return a Git object's text with its line endings preserved.

    The bytes decode without newline translation, so a committed
    CRLF document reaches the pin rewrite byte-for-byte; the
    rewrite itself decides whether a changed pin value earns the
    whole-file reconstruction, and an unchanged pin round-trips
    the original CRLF bytes the ownership checker compares.
    """
    data = _read_git_bytes(project_path, spec)
    if data is None:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _unmerged_paths(project_path: Path) -> list[str]:
    """Return the unmerged paths in the current index."""
    status = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "--no-optional-locks",
            "status",
            "--porcelain=v1",
            "--untracked-files=no",
        ],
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


def _read_git_bytes(project_path: Path, spec: str) -> bytes | None:
    """Return a Git object's bytes, or ``None`` when it cannot be read."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "show", spec],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        check=False,
    )
    return result.stdout if result.returncode == 0 else None


def _conflict_image(project_path: Path, conflict: str) -> bytes:
    """Return Git's merge-conflict image for *conflict* from its index stages.

    The image is rebuilt in a temporary directory from the unmerged stages, so
    an interrupted inspection never writes the live worktree or index.
    """
    base = _read_git_bytes(project_path, f":1:{conflict}")
    ours = _read_git_bytes(project_path, f":2:{conflict}")
    theirs = _read_git_bytes(project_path, f":3:{conflict}")
    if base is None or ours is None or theirs is None:
        return b""
    with TemporaryDirectory(prefix="quickscale-conflict-image-") as temp_dir:
        paths: list[Path] = []
        for name, data in (("ours", ours), ("base", base), ("theirs", theirs)):
            path = Path(temp_dir) / name
            path.write_bytes(data)
            paths.append(path)
        merged = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "git",
                "merge-file",
                "-p",
                "-L",
                "HEAD",
                "-L",
                "base",
                "-L",
                "theirs",
                *(str(path) for path in paths),
            ],
            cwd=project_path,
            capture_output=True,
            check=False,
        )
        if merged.returncode not in {0, 1}:
            return b""
        return merged.stdout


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


def _resolved_index_tree(
    project_path: Path,
    conflict: str,
    merged: bytes,
    mode: str,
) -> str | None:
    """Return the index tree the planned pin resolution would publish.

    The live index is copied to a temporary index, the conflict path is
    replaced by *merged*, and the resulting tree is written there; the live
    worktree and index are never touched.  Returns ``None`` when the index or
    object writes cannot be inspected.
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
    blob = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "hash-object", "-w", "--stdin"],  # noqa: S607
        cwd=project_path,
        input=merged,
        capture_output=True,
        check=False,
    )
    if blob.returncode != 0:
        return None
    with TemporaryDirectory(prefix="quickscale-conflict-index-") as temp_dir:
        temp_index = Path(temp_dir) / "index"
        shutil.copy2(live_index, temp_index)
        env = dict(os.environ)
        env["GIT_INDEX_FILE"] = str(temp_index)
        commands = (
            ["update-index", "--force-remove", "--", conflict],
            [
                "update-index",
                "--add",
                "--cacheinfo",
                f"{mode},{blob.stdout.decode().strip()},{conflict}",
            ],
        )
        for command in commands:
            result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                ["git", *command],  # noqa: S607
                cwd=project_path,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                return None
        tree = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "write-tree"],  # noqa: S607
            cwd=project_path,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if tree.returncode != 0:
            return None
        return tree.stdout.strip() or None


def _resolved_module_owned(
    project_path: Path,
    prefix: str,
    target_sha: str,
    baseline_head: str,
    index_tree: str,
    intents: Any,
) -> bool:
    """Prove the planned resolved index's module tree against the target."""
    target_tree = _module_update_ownership._resolve_target_tree(
        project_path, Path(prefix).name, target_sha
    )
    if target_tree is None:
        return False
    staged = _module_update_ownership._index_tree_at(project_path, index_tree, prefix)
    if staged is None:
        return False
    (
        allowed_pyproject,
        pyproject_relative,
        baseline_pyproject_digest,
        baseline_pyproject,
    ) = _module_update_ownership._module_pyproject_images(
        project_path, prefix, baseline_head, intents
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


def _pin_conflict_texts(
    project_path: Path,
    prefix: str,
    target_sha: str,
    baseline_head: str,
) -> tuple[str, str, str] | None:
    """Return the conflict path and its baseline/target texts, or ``None``."""
    unmerged = _unmerged_paths(project_path)
    if not unmerged:
        return None
    conflict = unmerged[0]
    if (
        len(unmerged) != 1
        or not conflict.startswith(f"{prefix}/")
        or not conflict.endswith("/pyproject.toml")
    ):
        return None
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
        return None
    return conflict, target_text, baseline_text


def _resolve_module_pin_conflict(
    project_path: Path,
    prefix: str,
    target_sha: str,
    baseline_head: str,
    *,
    abort_on_refusal: bool = True,
) -> bool:
    """Conclude a subtree-pull conflict that only rewrites the module pyproject.

    The index stages must be the transaction's baseline and target images, the
    resolved index must hold only the target tree plus the allowed pin images,
    and the live pyproject must be the unmerged conflict or the exact intended
    merged image; an operator resolution is left untouched.  The merged image
    is recorded and published atomically before the merge is concluded.
    """

    def _refuse() -> bool:
        if abort_on_refusal:
            _module_update_helpers._abort_pending_merge(project_path)
        return False

    texts = _pin_conflict_texts(project_path, prefix, target_sha, baseline_head)
    if texts is None:
        return False
    conflict, target_text, baseline_text = texts
    merged = _merged_pin_document(target_text, baseline_text)
    if merged is None:
        return _refuse()
    encoded = merged.encode("utf-8")
    relative = conflict[len(prefix) + 1 :]
    target_tree = _module_update_ownership._resolve_target_tree(
        project_path, Path(prefix).name, target_sha
    )
    target_entry = (
        _module_update_ownership._tree_entry_map(project_path, target_tree).get(
            relative
        )
        if target_tree is not None
        else None
    )
    target_mode = target_entry[0] if target_entry is not None else "100644"
    journal = _module_update_journal._load_update_journal(project_path)
    intents = getattr(journal, "intents", {}) if journal is not None else None
    resolved_tree = _resolved_index_tree(project_path, conflict, encoded, target_mode)
    if resolved_tree is None or not _resolved_module_owned(
        project_path,
        prefix,
        target_sha,
        baseline_head,
        resolved_tree,
        intents,
    ):
        return _refuse()
    live_path = project_path / conflict
    try:
        live_bytes = live_path.read_bytes()
    except OSError:
        live_bytes = b""
    live_mode = _module_update_ownership._git_file_mode(live_path)
    if live_mode is not None and live_mode != target_mode:
        return False  # an operator mode edit, leave the entry and merge untouched
    if live_bytes != encoded and _normalize_conflict(
        _conflict_image(project_path, conflict)
    ) != _normalize_conflict(live_bytes):
        return False  # an operator edit, leave the bytes and merge untouched
    staging_root = (
        _journal_staging._journal_staging_root(project_path, journal)
        if journal is not None
        else None
    )
    if journal is not None:
        _module_update_journal._record_update_journal_intents(
            project_path,
            {conflict: _journal_model._digest_bytes(encoded)},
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
        return _refuse()
    if journal is not None and not _staged_module_owned(
        project_path,
        SimpleNamespace(name=Path(prefix).name, commit_sha=target_sha),
        journal,
    ):
        return _refuse()
    committed = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "commit", "--no-edit"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if committed.returncode != 0:
        return _refuse()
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


def _merge_transport_target(
    target_trees: dict[str, tuple[Any, str | None]],
    merge_tree: str,
) -> Any | None:
    """Return the recorded target whose tree is the pending merge's transport."""
    for _prefix, (target, tree) in target_trees.items():
        if tree is not None and tree == merge_tree:
            return target
    return None


def _pending_merge_paths(project_path: Path) -> list[str]:
    """Return both endpoints of every staged or unmerged pending-merge path."""
    status = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "--no-optional-locks",
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=no",
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if status.returncode != 0:
        raise _journal_model._UpdateJournalError(
            "The interrupted update's pending merge could not be inspected. "
            "Reconcile the module set manually."
        )
    paths: list[str] = []
    records = status.stdout.split("\0")
    index = 0
    while index < len(records):
        record = records[index]
        index += 1
        if not record:
            continue
        path = record[3:]
        paths.append(path)
        if record[:1] in {"R", "C"} or record[1:2] in {"R", "C"}:
            if index < len(records) and records[index]:
                paths.append(records[index])
                index += 1
    return paths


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
    _journal_staging._assert_journal_staging_owned(project_path, journal)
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
    merge_target = _merge_transport_target(target_trees, merge_tree.stdout.strip())
    if merge_tree.returncode != 0 or merge_target is None:
        raise _journal_model._UpdateJournalError(
            "The interrupted update's pending merge is not its recorded "
            "transport target. Reconcile the module set manually."
        )
    merge_prefix = f"modules/{merge_target.name}"

    paths = _pending_merge_paths(project_path)
    outside = [
        path
        for path in paths
        if path != merge_prefix and not path.startswith(merge_prefix + "/")
    ]
    if outside:
        raise _journal_model._UpdateJournalError(
            "The interrupted update's pending merge holds staged paths outside "
            "its recorded target: " + ", ".join(outside) + ". Reconcile the "
            "module set manually."
        )

    unmerged = _unmerged_paths(project_path)
    if unmerged:
        conflict = unmerged[0]
        if (
            len(unmerged) == 1
            and conflict.startswith(merge_prefix + "/")
            and conflict.endswith("/pyproject.toml")
            and _resolve_module_pin_conflict(
                project_path,
                merge_prefix,
                merge_target.commit_sha,
                journal.pre_update_head,
                abort_on_refusal=False,
            )
        ):
            return
        raise _journal_model._UpdateJournalError(
            "The interrupted update's pending merge could not be proved and "
            "resolved. Reconcile the module set manually."
        )
    if not paths:
        _module_update_helpers._abort_pending_merge(project_path)
        return
    if not _staged_module_owned(project_path, merge_target, journal):
        raise _journal_model._UpdateJournalError(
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
    raise _journal_model._UpdateJournalError(
        "The interrupted update's pending merge could not be concluded. "
        "Reconcile the module set manually."
    )
