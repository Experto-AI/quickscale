"""Recovery-checked backup, verification and install phases for a force swap.

Each phase restores the originals from the retained backup before it escapes,
so a failed or cancelled publication never leaves the target half-swapped.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from pathlib import Path

import click

import quickscale_cli.commands._generation_files as _files


def _backup_swap_target(
    output_path: Path,
    backup_dir: Path,
    temp_dir: Path,
    preserved_names: frozenset[str],
    *,
    verify: Callable[[], None],
) -> None:
    """Move the originals to the backup, restoring them on any failure."""
    try:
        _files._backup_project_items(
            output_path,
            backup_dir,
            preserved_names,
            verify=verify,
        )
    except _files._ModeRestorationError as error:
        # The originals are in the backup, but their mode could not be
        # restored.  Keep the backup instead of accepting a widened mode.
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise click.ClickException(
            f"{error} The original files remain in {backup_dir}."
        ) from error
    except Exception as error:
        # Backup phase failed — restore whatever was moved back from the
        # retained copy, re-proving ownership first.
        try:
            _files._restore_backup_after_failure(
                backup_dir, output_path, verify=verify, no_overwrite=True
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
        raise click.Abort() from error
    except BaseException:
        # A cancellation must still restore the originals from the retained
        # copy before it escapes.
        try:
            _files._restore_backup_after_failure(
                backup_dir, output_path, verify=verify, no_overwrite=True
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def _verify_swap_backup(
    output_path: Path,
    backup_dir: Path,
    temp_dir: Path,
    admitted_entries: tuple[tuple[str, int, int], ...],
    preserved_names: frozenset[str],
    *,
    verify: Callable[[], None],
    pre_publish_check: Callable[[], None] | None,
) -> None:
    """Verify the backup before the staged move, restoring on any failure."""
    try:
        verify()
        if pre_publish_check is not None:
            # Re-check after the backup: an edit saved while the originals
            # were moving must refuse and restore them.
            pre_publish_check()
        _files._verify_backup_paths(
            backup_dir, output_path, admitted_entries, preserved_names
        )
        verify()
    except _files._BackupChangedError as error:
        try:
            _files._restore_backup_after_failure(
                backup_dir, output_path, verify=verify, no_overwrite=True
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
        raise click.Abort() from error
    except Exception as error:
        # No staged file was installed yet: restore the originals from the
        # retained copy without deleting files another writer added after the
        # backup.
        try:
            _files._restore_backup_after_failure(
                backup_dir, output_path, verify=verify, no_overwrite=True
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
        if isinstance(error, click.ClickException):
            raise
        raise click.Abort() from error
    except BaseException:
        try:
            _files._restore_backup_after_failure(
                backup_dir, output_path, verify=verify, no_overwrite=True
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def _record_swap_installing(
    backup_dir: Path, temp_project: Path, output_path: Path
) -> bool:
    """Record staging-tree and root entry names beside the backup.

    The installing marker names this attempt's staging tree, its staged
    entries, and the root/state entries present at move start; a reader
    later proves this attempt published from staging consumption or new
    live root entries.  A failed record removes partials, returns False.
    """
    marker = _files._swap_marker_path(backup_dir, _files._SWAP_INSTALLING_SUFFIX)
    try:
        names = sorted(entry.name for entry in temp_project.iterdir())
        root_names = sorted(entry.name for entry in output_path.iterdir())
        try:
            state_names = sorted(
                entry.name for entry in (output_path / ".quickscale").iterdir()
            )
        except OSError:
            state_names = []
        try:
            staged_state_names = sorted(
                entry.name for entry in (temp_project / ".quickscale").iterdir()
            )
        except OSError:
            staged_state_names = []
        marker.unlink(missing_ok=True)
        marker.write_text(
            f"{temp_project.parent.name}\n{temp_project.name}\n"
            + "".join(f"{name}\n" for name in names)
            + "--root--\n"
            + "".join(f"{name}\n" for name in root_names)
            + "--state--\n"
            + "".join(f"{name}\n" for name in state_names)
            + "--staged-state--\n"
            + "".join(f"{name}\n" for name in staged_state_names),
            encoding="utf-8",
        )
    except OSError:
        try:
            marker.unlink(missing_ok=True)
        except OSError:
            pass
        return False
    return True


def _installing_marker_lines(backup_dir: Path) -> list[str] | None:
    """Return installing-marker lines, or None when it cannot be read."""
    try:
        marker = _files._swap_marker_path(backup_dir, _files._SWAP_INSTALLING_SUFFIX)
        return marker.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None


def _staged_consumption(
    staged: Path, staged_names: list[str], staged_state_names: list[str]
) -> bool:
    """Return whether staged entries were consumed from the staging tree."""
    try:
        present = {entry.name for entry in staged.iterdir()}
    except OSError:
        return bool(staged_names)
    if any(name not in present for name in staged_names):
        return True
    try:
        state_present = {entry.name for entry in (staged / ".quickscale").iterdir()}
    except OSError:
        state_present = set()
    return any(name not in state_present for name in staged_state_names)


def _same_inode(left: Path, right: Path) -> bool:
    """Return whether two paths share a device/inode identity."""
    try:
        left_stat = os.lstat(left)
        right_stat = os.lstat(right)
    except OSError:
        return False
    return (left_stat.st_dev, left_stat.st_ino) == (
        right_stat.st_dev,
        right_stat.st_ino,
    )


def _live_inode_match(
    root: Path,
    staged: Path,
    staged_names: list[str],
    staged_state_names: list[str],
) -> bool:
    """Return whether a live entry shares its staged source's inode."""
    if any(_same_inode(root / name, staged / name) for name in staged_names):
        return True
    return any(
        _same_inode(root / ".quickscale" / name, staged / ".quickscale" / name)
        for name in staged_state_names
    )


def _root_diff_published(
    root: Path, snapshot_root: set[str], snapshot_state: set[str]
) -> bool:
    """Return whether live entries absent at move start now exist."""
    try:
        current_root = list(root.iterdir())
    except OSError:
        return True
    for entry in current_root:
        if entry.name in snapshot_root:
            continue
        try:
            recognised = _files._stale_apply_entry(entry)
        except click.ClickException:
            return True
        if recognised is None:
            return True
    try:
        current_state = {entry.name for entry in (root / ".quickscale").iterdir()}
    except OSError:
        current_state = set()
    return any(name not in snapshot_state for name in current_state)


def _installing_marker_published(backup_dir: Path, root: Path) -> bool:
    """Return whether this attempt published from its staging snapshot.

    Consumption, a live entry sharing its staged source's inode (incl.
    link-before-unlink), or a live entry absent at move start proves
    it; fewer than two marker lines precedes any move and proves none.
    Later output is excluded by retire-before-publish at admission.
    """
    lines = _installing_marker_lines(backup_dir)
    if lines is None:
        return True
    if len(lines) < 2 or any(
        Path(part).name != part or part in {".", ".."} for part in lines[:2]
    ):
        return False
    staged = root.parent / lines[0] / lines[1]
    sections = lines[2:]
    root_at = sections.index("--root--") if "--root--" in sections else len(sections)
    staged_names = sections[:root_at]
    rest = sections[root_at + 1 :] if root_at < len(sections) else []
    state_at = rest.index("--state--") if "--state--" in rest else len(rest)
    snapshot_root = set(rest[:state_at])
    after_state = rest[state_at + 1 :] if state_at < len(rest) else []
    staged_state_at = (
        after_state.index("--staged-state--")
        if "--staged-state--" in after_state
        else len(after_state)
    )
    snapshot_state = set(after_state[:staged_state_at])
    staged_state_names = (
        after_state[staged_state_at + 1 :] if staged_state_at < len(after_state) else []
    )
    if _staged_consumption(staged, staged_names, staged_state_names):
        return True
    if _live_inode_match(root, staged, staged_names, staged_state_names):
        return True
    return "--root--" in sections and _root_diff_published(
        root, snapshot_root, snapshot_state
    )


def _install_swap_items(
    output_path: Path,
    temp_project: Path,
    temp_dir: Path,
    backup_dir: Path,
    admitted_entries: tuple[tuple[str, int, int], ...],
    preserved_names: frozenset[str],
    *,
    verify: Callable[[], None],
    pre_publish_check: Callable[[], None] | None,
) -> None:
    """Publish the staged tree, rolling back the originals on any failure."""
    try:
        _files._verify_preserved_entry_identity(
            output_path, admitted_entries, preserved_names
        )
        if pre_publish_check is not None:
            # Re-check the desired text immediately before the move: an
            # in-place edit keeps the inode the identity check above sees.
            pre_publish_check()
        # Record installation begun before publishing anything, so a
        # process stopped mid-install strands even a payload-empty backup.
        # Without that evidence recorded, refuse before publishing: the
        # rollback above restores the originals from the retained backup.
        if not _record_swap_installing(backup_dir, temp_project, output_path):
            raise click.ClickException(
                "Could not record swap installation evidence beside "
                f"{backup_dir}; refusing to publish. The original files "
                "remain in the backup. Fix the error and re-run 'quickscale apply'."
            )
        _files._move_staged_project_items_with_post_check(
            temp_project,
            output_path,
            preserved_names,
            verify,
            pre_publish_check,
        )
    except Exception as error:
        # Staging swap failed — remove partially-moved files and restore
        # originals; keep the backup if restore fails.  An actionable refusal
        # keeps its own message.
        try:
            _files._rollback_interrupted_swap(
                backup_dir,
                output_path,
                preserved_names,
                verify=verify,
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
        if isinstance(error, click.ClickException):
            raise
        raise click.Abort() from error
    except BaseException:
        # A cancellation rolls back under the held lock before it escapes.
        try:
            _files._rollback_interrupted_swap(
                backup_dir,
                output_path,
                preserved_names,
                verify=verify,
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    # Completion recording sits outside the rollback boundary above: the
    # install has succeeded, so a failure or cancellation here must never
    # roll back over the installed replacement.  An unrecorded completion
    # leaves the retained backup stranded-recoverable on retry instead.
    try:
        marked = _files._mark_swap_marker(backup_dir, _files._SWAP_COMPLETE_SUFFIX)
    except OSError:
        marked = False
    if not marked:
        click.echo(
            "⚠️ Swap completion marker could not be recorded; the "
            f"recovery copy at {backup_dir} is retained and a retry "
            "may refuse it as stranded until it is reconciled.",
            err=True,
        )
