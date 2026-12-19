"""Filesystem helpers for staged apply publication and rollback.
Apply stages a generated project beside its destination, then publishes it under the shared project lock.  Helpers keep the held lock file at its path through backup, publication, cleanup and restore, verify ownership before each mutation, install fresh targets atomically without overwrite, and refuse to restore into a destination the run no longer owns.  A restore copies each backup entry exclusively, so the retained backup keeps every original's bytes and a refusal reports it.
"""

from __future__ import annotations

import os
import secrets
import shutil
import stat
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

import click

import quickscale_cli.commands._remove_recovery as _remove_recovery
from quickscale_cli.commands._generation_copy import (
    _PrivateCopy as _PrivateCopy,
    _copy_regular_source as _copy_regular_source,
    _create_private_copy as _create_private_copy,
    _discard_private_copy as _discard_private_copy,
)
from quickscale_cli.commands._generation_private import (
    _remove_stale_apply_staging as _remove_stale_apply_staging,
    _stale_apply_entry as _stale_apply_entry,
    _BackupChangedError as _BackupChangedError,
    _ModeRestorationError as _ModeRestorationError,
    _MoveRefusedError as _MoveRefusedError,
    _accept_or_put_back as _accept_or_put_back,
    _change_directory_mode as _change_directory_mode,
    _changed_target as _changed_target,
    _create_private_directory as _create_private_directory,
    _discard_private_directory as _discard_private_directory,
    _install_fifo_copy as _install_fifo_copy,
    _private_temp_parent as _private_temp_parent,
    _put_back as _put_back,
    _move_owned_item as _move_owned_item,
    _marker_token as _marker_token,
    _read_owner_marker as _read_owner_marker,
    _reconcile_move as _reconcile_move,
    _remove_owned_tree_at as _remove_owned_tree_at,
    _target_entry_snapshot as _target_entry_snapshot,
    _admit_replaced_config_entry as _admit_replaced_config_entry,
    _preserved_config_paths as _preserved_config_paths,
    _tree_paths as _tree_paths,
    _verify_backup_paths as _verify_backup_paths,
    _verify_preserved_entry_identity as _verify_preserved_entry_identity,
    _verify_target_entry_snapshot as _verify_target_entry_snapshot,
    _rename_no_replace as _rename_no_replace,
    _rename_supported as _rename_supported,
    _unlink_owned as _unlink_owned,
)


(
    _SWAP_COMPLETE_SUFFIX,
    _SWAP_ROLLED_BACK_SUFFIX,
    _SWAP_INSTALLING_SUFFIX,
    _SWAP_RETIRED_SUFFIX,
) = (
    ".complete",
    ".rolled-back",
    ".installing",
    ".retired",
)


def _swap_marker_path(backup_dir: Path, suffix: str) -> Path:
    return backup_dir.with_name(backup_dir.name + suffix)


def _swap_is_settled(backup_dir: Path) -> bool:
    suffixes = (_SWAP_COMPLETE_SUFFIX, _SWAP_ROLLED_BACK_SUFFIX, _SWAP_RETIRED_SUFFIX)
    return any(os.path.lexists(_swap_marker_path(backup_dir, s)) for s in suffixes)


def _mark_swap_marker(backup_dir: Path, suffix: str) -> bool:
    marker = _swap_marker_path(backup_dir, suffix)
    try:
        marker.unlink(missing_ok=True)
        marker.write_text("settled\n", encoding="utf-8")
    except OSError:
        with suppress(OSError):
            marker.unlink(missing_ok=True)
        return False
    return True


def _verify_publication_lock(lock: Any, output_path: Path) -> None:
    """Refuse publication when the held lock no longer owns the target path."""
    if not lock.verify_ownership():
        raise click.ClickException(
            "The apply target changed while apply prepared its publication: "
            f"{output_path}. Re-run 'quickscale apply'."
        )


def _directory_identity(path: Path) -> tuple[int, int]:
    """Return the device and inode identity of a directory path."""
    info = path.stat()
    return info.st_dev, info.st_ino


def _staging_shares_filesystem(project_path: Path) -> bool:
    """Return whether staging beside the project is on the project's device."""
    parent = project_path.parent
    target = project_path if project_path.exists() else parent
    try:
        return os.stat(target).st_dev == os.stat(parent).st_dev
    except OSError:
        return False


def _require_atomic_publication(project_path: Path) -> None:
    """Prove atomic directory publication on this filesystem before any move."""
    if not _rename_supported():
        raise click.ClickException(
            "Atomic directory publication is unavailable on this host. "
            "No project files were changed."
        )
    if not _staging_shares_filesystem(project_path):
        raise click.ClickException(
            "The apply target and its staging directory are on different "
            "filesystems. No project files were changed."
        )
    probe_parent = (
        project_path
        if project_path.exists() and project_path.is_dir()
        else project_path.parent
    )
    probe_root = probe_parent / f".qs-probe-{secrets.token_hex(8)}"
    try:
        os.mkdir(probe_root, 0o700)
    except FileExistsError as error:
        raise click.ClickException(
            "Could not create a private publication probe; re-run 'quickscale apply'."
        ) from error
    except BaseException:
        try:
            probe_root.rmdir()
        except OSError:
            pass
        raise
    probe_identity: tuple[int, int] | None = None
    try:
        probe_identity = _directory_identity(probe_root)
        source = probe_root / "source"
        source.mkdir()
        try:
            _rename_no_replace(source, probe_root / "destination")
        except OSError as error:
            raise click.ClickException(
                "Atomic directory publication is unavailable on this "
                f"filesystem: {error}. No project files were changed."
            ) from error
    finally:
        if probe_identity is None:
            try:
                probe_root.rmdir()
            except OSError:
                pass
        else:
            _remove_owned_tree_at(probe_root, probe_identity)


def _remove_empty_apply_owned_target(
    output_path: Path,
    expected_identity: tuple[int, int] | None,
) -> None:
    """Remove a destination apply created but never published into.

    Only the directory this invocation created (matching *expected_identity*)
    is removed, and only while it holds an empty ``.quickscale`` directory.
    Any other entry or identity belongs to a competing writer and is
    preserved.  The caller must have released the apply lock first.
    """
    if expected_identity is None:
        return
    try:
        if _directory_identity(output_path) != expected_identity:
            return
        entries = list(output_path.iterdir())
    except OSError:
        return
    if (
        len(entries) != 1
        or entries[0].name != ".quickscale"
        or not entries[0].is_dir()
        or entries[0].is_symlink()
    ):
        return
    try:
        if any(entries[0].iterdir()):
            return
        entries[0].rmdir()
        output_path.rmdir()
    except OSError:
        return


def _install_no_overwrite(
    source: Path,
    dest: Path,
    installed: list[tuple[Path, tuple[int, int], bool]],
    verify: Callable[[], None] | None = None,
    *,
    consume_source: bool = True,
    copy_sources: bool = False,
) -> None:
    """Install one staged entry without ever replacing an existing path.

    Staging publication hard-links files and symlinks and publishes a
    directory by atomic rename; a restore copies instead, so the retained
    backup is independent of every file already restored.  Identities are
    recorded before an entry is exposed, so a replacement can never make
    cleanup delete it.

    With *consume_source* the staged entry is removed after it is published.
    A restore passes False so a failed restore leaves the backup recoverable.
    """
    if verify is not None:
        verify()
    if source.is_symlink():
        _install_non_directory(
            source,
            dest,
            installed,
            consume_source=consume_source,
            copy_sources=copy_sources,
            symlink=True,
        )
    elif source.is_dir():
        _install_directory(
            source,
            dest,
            installed,
            verify,
            consume_source=consume_source,
            copy_sources=copy_sources,
        )
    else:
        _install_non_directory(
            source,
            dest,
            installed,
            consume_source=consume_source,
            copy_sources=copy_sources,
            symlink=False,
        )


def _install_non_directory(
    source: Path,
    dest: Path,
    installed: list[tuple[Path, tuple[int, int], bool]],
    *,
    consume_source: bool,
    copy_sources: bool,
    symlink: bool,
) -> None:
    """Publish one file, symlink or FIFO, by link or by independent copy."""
    source_info = os.lstat(source)
    if not symlink and not stat.S_ISREG(source_info.st_mode) and not copy_sources:
        raise click.ClickException(
            "Cannot publish an unsupported filesystem entry: "
            f"{source}. The original files remain in the backup."
        )
    if copy_sources:
        if symlink:
            _install_symlink_copy(source, dest, installed)
        elif stat.S_ISFIFO(source_info.st_mode):
            _install_fifo_copy(source, dest, installed, source_info)
        elif stat.S_ISREG(source_info.st_mode):
            _install_independent_copy(source, dest, installed)
        else:
            raise click.ClickException(
                "Cannot restore an unsupported filesystem entry: "
                f"{source}. The original files remain in the backup."
            )
        return
    installed.append((dest, (source_info.st_dev, source_info.st_ino), False))
    try:
        if symlink:
            os.link(source, dest, follow_symlinks=False)
        else:
            os.link(source, dest)
    except FileExistsError as error:
        installed.pop()
        raise _changed_target(dest) from error
    if consume_source:
        source.unlink()


def _install_symlink_copy(
    source: Path,
    dest: Path,
    installed: list[tuple[Path, tuple[int, int], bool]],
) -> None:
    """Publish a restored symlink from the backup's link text, directly."""
    link_target = os.readlink(source)
    try:
        os.symlink(link_target, dest)
    except FileExistsError as error:
        raise _changed_target(dest) from error
    try:
        info = os.lstat(dest)
        if os.readlink(dest) != link_target:
            raise _changed_target(dest)
    except OSError as error:
        raise _changed_target(dest) from error
    installed.append((dest, (info.st_dev, info.st_ino), False))


def _install_independent_copy(
    source: Path,
    dest: Path,
    installed: list[tuple[Path, tuple[int, int], bool]],
) -> None:
    """Copy one file through an owner-marked stage, then publish it.

    The private stage is registered by the creator before it returns, so the
    caller still discards it when a cancellation lands between that return and
    the caller's assignment.
    """
    created: list[_PrivateCopy] = []
    try:
        staged = _create_private_copy(
            source,
            _private_temp_parent(dest.parent),
            created,
        )
        installed.append((dest, staged.identity, False))
        try:
            os.link(staged.path, dest)
        except FileExistsError as error:
            installed.pop()
            raise _changed_target(dest) from error
    finally:
        for item in created:
            _discard_private_copy(item)


def _install_directory(
    source: Path,
    dest: Path,
    installed: list[tuple[Path, tuple[int, int], bool]],
    verify: Callable[[], None] | None,
    *,
    consume_source: bool,
    copy_sources: bool,
) -> None:
    """Build a directory privately, then publish it by atomic rename."""
    source_mode = stat.S_IMODE(os.lstat(source).st_mode)
    staged, marker_name, token = _create_private_directory(
        _private_temp_parent(dest.parent)
    )
    try:
        staged_info = os.lstat(staged)
        staged_identity = (staged_info.st_dev, staged_info.st_ino)
        if _marker_token(_read_owner_marker(staged, marker_name)) != token:
            raise _changed_target(dest)
    except BaseException:
        _discard_private_directory(staged, token, marker_name)
        raise
    source_opened = False
    try:
        if consume_source and not source_mode & 0o200:
            source_opened = True
            os.chmod(source, source_mode | 0o700)
        child_start = len(installed)
        for child in source.iterdir():
            _install_no_overwrite(
                child,
                staged / child.name,
                installed,
                verify=verify,
                consume_source=False,
                copy_sources=copy_sources,
            )
        _retarget_installed_entries(installed, child_start, staged, dest)
        os.unlink(staged / marker_name)
        if verify is not None:
            verify()
        if os.path.lexists(dest):
            raise _changed_target(dest)
        installed.append((dest, staged_identity, True))
        try:
            _rename_no_replace(staged, dest)
        except OSError as error:
            installed.pop()
            raise _changed_target(dest) from error
        _verify_published_directory(dest, staged_identity, source_mode)
        if consume_source:
            _discard_private_directory(source)
    except BaseException:
        _discard_private_directory(staged, identity=staged_identity)
        raise
    finally:
        if source_opened:
            try:
                os.chmod(source, source_mode)
            except OSError:
                pass


def _retarget_installed_entries(
    installed: list[tuple[Path, tuple[int, int], bool]],
    child_start: int,
    staged: Path,
    dest: Path,
) -> None:
    """Point the private tree's recorded entries at the published paths."""
    final_entries = [
        (dest / path.relative_to(staged), identity, is_directory)
        for path, identity, is_directory in installed[child_start:]
    ]
    del installed[child_start:]
    installed.extend(final_entries)


def _verify_published_directory(
    dest: Path,
    staged_identity: tuple[int, int],
    source_mode: int,
) -> None:
    """Prove the published directory is still ours, then apply its mode."""
    try:
        descriptor = os.open(
            dest,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
    except OSError as error:
        raise _changed_target(dest) from error
    try:
        published_info = os.fstat(descriptor)
        if (published_info.st_dev, published_info.st_ino) != staged_identity:
            raise _changed_target(dest)
        os.fchmod(descriptor, source_mode)
        try:
            path_info = os.lstat(dest)
        except OSError as error:
            raise _changed_target(dest) from error
        if (path_info.st_dev, path_info.st_ino) != staged_identity:
            raise _changed_target(dest)
    finally:
        os.close(descriptor)


def _remove_installed_entries(
    installed: list[tuple[Path, tuple[int, int], bool]],
) -> None:
    """Remove only entries still carrying this publication's identity."""
    # A surviving directory may be read-only; hold a descriptor for each
    # recorded directory so its original mode can be restored even if another
    # writer moves it, and widen it for child removal.
    handles: list[tuple[int, int]] = []
    try:
        for path, identity, is_directory in installed:
            if not is_directory:
                continue
            try:
                descriptor = os.open(
                    path,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                )
            except OSError:
                continue
            try:
                info = os.fstat(descriptor)
            except OSError:
                os.close(descriptor)
                continue
            if (info.st_dev, info.st_ino) != identity:
                os.close(descriptor)
                continue
            handles.append((descriptor, stat.S_IMODE(info.st_mode)))
            try:
                os.fchmod(descriptor, 0o700)
            except OSError:
                # The handle stays registered: the finally restores its mode
                # and closes it exactly once.
                continue
        for path, identity, is_directory in sorted(
            reversed(installed),
            key=lambda entry: len(entry[0].parts),
            reverse=True,
        ):
            _unlink_owned(path, identity, is_directory=is_directory)
    finally:
        for descriptor, mode in handles:
            try:
                current = stat.S_IMODE(os.fstat(descriptor).st_mode)
                if current == 0o700:
                    os.fchmod(descriptor, mode)
            except OSError:
                pass
            os.close(descriptor)


def _refuse_scaffold_collision(
    temp_project: Path,
    temp_dir: Path,
    preserved_names: frozenset[str],
    config_name: str | None,
) -> None:
    """Refuse preserving an in-target entry the scaffold also emits.

    A refusal removes the rendered staging tree, so a retry never inherits a
    complete generated project beside the original.
    """
    extras = (
        preserved_names - {config_name} if config_name is not None else preserved_names
    )
    collisions = sorted(name for name in extras if os.path.lexists(temp_project / name))
    if collisions:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise click.ClickException(
            "The desired configuration's symlink chain overlaps generated "
            f"project entries: {', '.join(collisions)}. Store the desired "
            "configuration outside those entries. No project files were changed."
        )


def _backup_project_items(
    output_path: Path,
    backup_dir: Path,
    preserved_names: frozenset[str],
    verify: Callable[[], None] | None = None,
) -> None:
    """Move project contents to backup, keeping the preserved entries in place."""
    for item in output_path.iterdir():
        if verify is not None:
            verify()
        if item.name in preserved_names:
            continue
        if item.name == ".quickscale" and item.is_dir():
            # The caller may hold the apply lock in this directory.  Keep the
            # lock file at its path and back up every other entry.
            backup_state = backup_dir / item.name
            backup_state.mkdir()
            for child in item.iterdir():
                if verify is not None:
                    verify()
                if child.name == "state.lock" or _remove_recovery.is_recovery_store(
                    child
                ):
                    continue
                _move_owned_item(child, backup_state / child.name)
            continue
        _move_owned_item(item, backup_dir / item.name)


def _restore_backup_items(
    backup_dir: Path,
    output_path: Path,
    verify: Callable[[], None] | None = None,
    *,
    no_overwrite: bool = False,
) -> list[tuple[Path, tuple[int, int], bool]]:
    """Restore backup contents, merging a .quickscale directory around its lock.

    With *no_overwrite*, each original is copied privately and published
    exclusively, so the backup keeps its bytes until verified; a collision
    stops the restore and the backup is retained for the caller to report.
    """
    installed: list[tuple[Path, tuple[int, int], bool]] = []
    for item in backup_dir.iterdir():
        if verify is not None:
            verify()
        if item.name == ".quickscale" and item.is_dir():
            target = output_path / ".quickscale"
            target.mkdir(exist_ok=True)
            for child in item.iterdir():
                if verify is not None:
                    verify()
                dest = target / child.name
                if no_overwrite:
                    _install_no_overwrite(
                        child,
                        dest,
                        installed,
                        verify=verify,
                        consume_source=False,
                        copy_sources=True,
                    )
            continue
        dest = output_path / item.name
        if no_overwrite:
            _install_no_overwrite(
                item,
                dest,
                installed,
                verify=verify,
                consume_source=False,
                copy_sources=True,
            )
        else:
            _move_owned_item(item, dest)
    if no_overwrite:
        _verify_restored_entries(installed)
    return installed


def _verify_restored_entries(
    installed: list[tuple[Path, tuple[int, int], bool]],
) -> None:
    """Refuse a restore whose published entries were replaced before its end."""
    for path, identity, _is_directory in installed:
        try:
            info = os.lstat(path)
        except OSError as error:
            raise click.ClickException(
                "The apply target changed while restoring; the original files "
                "remain in the backup."
            ) from error
        if (info.st_dev, info.st_ino) != identity:
            raise click.ClickException(
                "The apply target changed while restoring; the original files "
                "remain in the backup."
            )


def _move_staged_project_items(
    temp_project: Path,
    output_path: Path,
    preserved_names: frozenset[str],
    verify: Callable[[], None] | None = None,
) -> list[tuple[Path, tuple[int, int], bool]]:
    """Publish staged contents, keeping the lock and user-owned config in place.

    Every entry is installed with an atomic exclusive operation: a directory
    is built at a private path and published by rename, and files and symlinks
    are hard-linked.  A destination entry that appeared after the target was
    admitted is therefore refused instead of replaced or nested into.  Entries
    installed before a refusal are removed again, leaving the competing entry
    in place and preserving the mode of any surviving directory.

    Returns:
        The installed entries, so a caller's post-move proof can remove them
        if it refuses publication.
    """
    installed: list[tuple[Path, tuple[int, int], bool]] = []
    try:
        for item in temp_project.iterdir():
            if verify is not None:
                verify()
            if item.name in preserved_names:
                continue
            if item.name == ".quickscale" and item.is_dir():
                target = output_path / ".quickscale"
                target.mkdir(exist_ok=True)
                for child in item.iterdir():
                    if verify is not None:
                        verify()
                    if child.name == "state.lock":
                        continue
                    _install_no_overwrite(
                        child,
                        target / child.name,
                        installed,
                        verify=verify,
                    )
                shutil.rmtree(item)
                continue
            _install_no_overwrite(
                item,
                output_path / item.name,
                installed,
                verify=verify,
            )
        return installed
    except BaseException:
        if verify is None:
            _remove_installed_entries(installed)
        else:
            try:
                verify()
            except click.ClickException:
                pass
            else:
                _remove_installed_entries(installed)
        raise


def _move_staged_project_items_with_post_check(
    temp_project: Path,
    output_path: Path,
    preserved_names: frozenset[str],
    verify: Callable[[], None] | None,
    post_check: Callable[[], None] | None,
) -> list[tuple[Path, tuple[int, int], bool]]:
    """Publish staged contents, then prove the caller's post-move condition.

    The post-check runs after the move and inside the caller's rollback scope;
    a refusal removes the entries this call installed so the caller can
    restore the backup without leaving staged output.
    """
    installed = _move_staged_project_items(
        temp_project,
        output_path,
        preserved_names,
        verify=verify,
    )
    if post_check is not None:
        try:
            post_check()
        except BaseException:
            if verify is None:
                _remove_installed_entries(installed)
            else:
                try:
                    verify()
                except click.ClickException:
                    # The lock no longer owns the target: leave the new
                    # owner's entries untouched for the outer rollback.
                    pass
                else:
                    _remove_installed_entries(installed)
            raise
    return installed


def _verify_before_rollback(
    verify: Callable[[], None] | None,
    backup_dir: Path,
) -> None:
    """Refuse to restore into a destination this run no longer owns."""
    if verify is None:
        return
    try:
        verify()
    except click.ClickException as error:
        raise click.ClickException(
            "The apply target changed after the backup; the original files "
            f"remain in {backup_dir}."
        ) from error


def _restore_backup_after_failure(
    backup_dir: Path,
    output_path: Path,
    verify: Callable[[], None] | None = None,
    *,
    no_overwrite: bool = True,
) -> None:
    """Restore backed-up originals, retaining the backup on a failed restore."""
    _verify_before_rollback(verify, backup_dir)
    try:
        installed = _restore_backup_items(
            backup_dir,
            output_path,
            verify=verify,
            no_overwrite=no_overwrite,
        )
        if no_overwrite:
            # Re-verify after the first scan so a replaced entry still refuses.
            _verify_restored_entries(installed)
    except click.ClickException as error:
        raise click.ClickException(
            "The apply target changed while restoring; the original files "
            f"remain in {backup_dir}."
        ) from error
    except BaseException as error:
        raise click.ClickException(
            "Failed to restore the project after an interrupted apply. "
            f"The original files remain in {backup_dir}."
        ) from error
    try:
        rolled_back = _mark_swap_marker(backup_dir, _SWAP_ROLLED_BACK_SUFFIX)
    except OSError:
        rolled_back = False
    if not rolled_back:
        click.echo(
            "⚠️ Swap rollback marker could not be recorded; the retained "
            f"recovery copy at {backup_dir} may refuse as stranded on retry.",
            err=True,
        )
    click.echo(
        f"ℹ️ Original files were restored; a recovery copy remains at {backup_dir}.",
        err=True,
    )


def _rollback_interrupted_swap(
    backup_dir: Path,
    output_path: Path,
    preserved_names: frozenset[str],
    verify: Callable[[], None] | None = None,
) -> None:
    """Restore the backed-up originals after the mover removed its output."""
    del preserved_names
    _restore_backup_after_failure(
        backup_dir,
        output_path,
        verify=verify,
        no_overwrite=True,
    )
