"""Recovery-checked backup, verification and install phases for a force swap.

Each phase restores the originals from the retained backup before it escapes,
so a failed or cancelled publication never leaves the target half-swapped.
"""

from __future__ import annotations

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


def _record_swap_installing(backup_dir: Path) -> bool:
    """Record installation begun beside the backup before publishing.

    The installing marker carries no snapshot: a leftover marker without
    a completion or verified-rollback marker strands the backup, and
    recovery is manual.  A failed record removes partials, returns False.
    """
    marker = _files._swap_marker_path(backup_dir, _files._SWAP_INSTALLING_SUFFIX)
    try:
        marker.unlink(missing_ok=True)
        marker.write_text("installing\n", encoding="utf-8")
    except OSError:
        try:
            marker.unlink(missing_ok=True)
        except OSError:
            pass
        return False
    return True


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
        # Without that marker recorded, refuse before publishing: the
        # rollback above restores the originals from the retained backup.
        if not _record_swap_installing(backup_dir):
            raise click.ClickException(
                "Could not record the swap installation marker beside "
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
