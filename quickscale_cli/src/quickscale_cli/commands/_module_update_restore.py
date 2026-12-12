"""Atomic baseline restoration for a resumed module update.

Implementation detail of :mod:`quickscale_cli.commands._module_update_io`.
The complete baseline image of every restored path is extracted into the
transaction stage before the live path is replaced, so an interruption leaves
the baseline, the staged image or an absent path rather than a partially
removed or partially recreated managed directory.
"""

from __future__ import annotations

import io
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

import quickscale_core.utils.git_errors as _git_errors
from quickscale_cli.commands._module_update_publication import (
    _discard_wiring_path,
    _publish_wiring_path,
)
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._module_update_ownership as _module_update_ownership


def _path_tracked(project_path: Path, relative: str) -> bool:
    """Return whether Git tracks any file at *relative*."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "ls-files", "--", relative],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    return bool(result.stdout.strip())


def _stage_commit_path(
    project_path: Path,
    commit: str,
    relative: str,
    stage_root: Path,
) -> Path | None:
    """Extract one commit path into the transaction stage.

    Returns the staged file or directory, or ``None`` when the path is absent
    at *commit*.  The complete image exists off-tree before the caller replaces
    the live path, so an interruption never exposes a partially removed or
    partially recreated managed directory.
    """
    kind = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "cat-file", "-t", f"{commit}:{relative}"],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if kind.returncode != 0:
        return None
    entry_type = kind.stdout.strip()
    stage_root.mkdir(parents=True, exist_ok=True)
    destination = Path(mkdtemp(dir=stage_root, prefix="restore-"))
    if entry_type == "tree":
        archive = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "archive", "--format=tar", f"{commit}:{relative}"],  # noqa: S607
            cwd=project_path,
            capture_output=True,
            check=False,
        )
        if archive.returncode != 0:
            raise _git_errors.GitError(
                f"Cannot read the baseline of {relative!r} for restoration"
            )
        with tarfile.open(fileobj=io.BytesIO(archive.stdout), mode="r:") as handle:
            handle.extractall(destination, filter="data")
        return destination
    if entry_type == "blob":
        blob = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "cat-file", "blob", f"{commit}:{relative}"],  # noqa: S607
            cwd=project_path,
            capture_output=True,
            check=False,
        )
        if blob.returncode != 0:
            raise _git_errors.GitError(
                f"Cannot read the baseline of {relative!r} for restoration"
            )
        listing = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "ls-tree", commit, "--", relative],  # noqa: S607
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
        mode = listing.stdout.split(maxsplit=1)[0] if listing.stdout else "100644"
        staged = destination / Path(relative).name
        if mode == "120000":
            staged.symlink_to(blob.stdout.decode())
        else:
            staged.write_bytes(blob.stdout)
            staged.chmod(0o755 if mode == "100755" else 0o644)
        return staged
    raise _git_errors.GitError(
        f"Cannot stage {relative!r}: unsupported baseline entry {entry_type!r}"
    )


def _restore_non_region_paths(
    project_path: Path,
    pre_update_head: str,
    restore_paths: list[str],
) -> None:
    """Restore module and tracking paths from the pre-update commit.

    Each complete baseline image is extracted into the transaction stage and
    published atomically (or the live path is moved aside when the baseline is
    absent), so an interruption leaves the baseline, the transaction's staged
    image or an absent path rather than a partially removed or recreated tree.
    """
    journal = _module_update_journal._load_update_journal(project_path)
    staging_root = (
        _module_update_journal._journal_staging_root(project_path, journal)
        if journal is not None
        else None
    )
    stage_root = staging_root / "restore" if staging_root is not None else None
    cleanup: TemporaryDirectory | None = None
    if stage_root is None:
        cleanup = TemporaryDirectory(prefix="quickscale-update-restore-")
        stage_root = Path(cleanup.name)
    try:
        for relative in dict.fromkeys(restore_paths):
            staged = _stage_commit_path(
                project_path, pre_update_head, relative, stage_root
            )
            if staged is not None and journal is not None:
                _module_update_journal._record_update_journal_intents(
                    project_path,
                    {relative: _module_update_ownership._path_digest(staged)},
                )
            if staged is None:
                _discard_wiring_path(project_path / relative, staging_root)
            else:
                _publish_wiring_path(project_path, staging_root, relative, staged)
        stageable = [
            relative
            for relative in dict.fromkeys(restore_paths)
            if (project_path / relative).exists()
            or _path_tracked(project_path, relative)
        ]
        if stageable:
            subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                ["git", "add", "-A", "--", *stageable],  # noqa: S607 - PATH-resolved executable by design
                cwd=project_path,
                check=True,
                capture_output=True,
                text=True,
            )
    finally:
        if cleanup is not None:
            cleanup.cleanup()
