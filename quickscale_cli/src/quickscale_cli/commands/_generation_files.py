"""Filesystem helpers for staged apply publication and rollback.

Apply stages a generated project beside its destination, then moves it in
under the shared project lock.  These helpers keep the held lock file at its
path through every backup, move, cleanup and restore, verify the caller's
ownership before each filesystem mutation, install fresh targets with atomic
no-overwrite operations, and refuse to restore into a destination the run no
longer owns.
"""

from __future__ import annotations

import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import click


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


def _changed_target(dest: Path) -> click.ClickException:
    """Return the refusal for an entry that appeared during publication."""
    return click.ClickException(
        "The apply target changed while apply prepared its publication: "
        f"{dest}. Re-run 'quickscale apply'."
    )


def _install_no_overwrite(
    source: Path,
    dest: Path,
    installed: list[tuple[Path, tuple[int, int], bool]],
    verify: Callable[[], None] | None = None,
) -> None:
    """Install one staged entry without ever replacing an existing path.

    ``os.link`` and ``os.mkdir`` are the existence tests: each fails atomically
    when the destination appears, so a file written between the admission
    check and this install is preserved instead of overwritten.  A regular
    file's identity is recorded from the source before the link, so a
    replacement created before the record cannot make cleanup delete it.
    """
    if verify is not None:
        verify()
    if source.is_symlink():
        try:
            os.symlink(os.readlink(source), dest)
        except FileExistsError as error:
            raise _changed_target(dest) from error
        info = os.lstat(dest)
        installed.append((dest, (info.st_dev, info.st_ino), False))
        source.unlink()
        return
    if source.is_dir():
        source_mode = stat.S_IMODE(os.lstat(source).st_mode)
        try:
            os.mkdir(dest)
        except FileExistsError as error:
            raise _changed_target(dest) from error
        descriptor = os.open(dest, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(descriptor)
        finally:
            os.close(descriptor)
        installed.append((dest, (info.st_dev, info.st_ino), True))
        try:
            os.chmod(dest, source_mode)
        finally:
            for child in source.iterdir():
                _install_no_overwrite(
                    child,
                    dest / child.name,
                    installed,
                    verify=verify,
                )
            source.rmdir()
        return
    source_info = os.lstat(source)
    installed.append((dest, (source_info.st_dev, source_info.st_ino), False))
    try:
        os.link(source, dest)
    except FileExistsError as error:
        installed.pop()
        raise _changed_target(dest) from error
    source.unlink()


def _record_tree_identities(
    root: Path,
    installed: list[tuple[Path, tuple[int, int], bool]],
) -> None:
    """Record every installed entry below *root*, deepest entries last."""
    root_info = os.lstat(root)
    installed.append(
        (
            root,
            (root_info.st_dev, root_info.st_ino),
            root_info.st_mode & 0o170000 == 0o040000,
        )
    )
    if not root.is_dir() or root.is_symlink():
        return
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(directory)
        for name in filenames:
            path = base / name
            info = os.lstat(path)
            installed.append((path, (info.st_dev, info.st_ino), False))
        for name in dirnames:
            path = base / name
            info = os.lstat(path)
            installed.append((path, (info.st_dev, info.st_ino), True))


def _remove_installed_entries(
    installed: list[tuple[Path, tuple[int, int], bool]],
) -> None:
    """Remove only entries still carrying this publication's identity."""
    for path, identity, is_directory in reversed(installed):
        try:
            info = os.lstat(path)
        except OSError:
            continue
        if (info.st_dev, info.st_ino) != identity:
            continue
        try:
            if not is_directory:
                path.unlink()
            elif path.is_dir() and not path.is_symlink():
                path.rmdir()
        except OSError:
            continue


def _backup_project_items(
    output_path: Path,
    backup_dir: Path,
    preserved_name: str | None,
    verify: Callable[[], None] | None = None,
) -> None:
    """Move project contents to backup, keeping an active apply lock in place."""
    for item in output_path.iterdir():
        if verify is not None:
            verify()
        if item.name == preserved_name:
            continue
        if item.name == ".quickscale" and item.is_dir():
            # The caller may hold the apply lock in this directory.  Keep the
            # lock file at its path and back up every other entry.
            backup_state = backup_dir / item.name
            backup_state.mkdir()
            for child in item.iterdir():
                if verify is not None:
                    verify()
                if child.name == "state.lock":
                    continue
                shutil.move(str(child), str(backup_state / child.name))
            continue
        shutil.move(str(item), str(backup_dir / item.name))


def _restore_backup_items(
    backup_dir: Path,
    output_path: Path,
    verify: Callable[[], None] | None = None,
    *,
    no_overwrite: bool = False,
) -> None:
    """Restore backup contents, merging a .quickscale directory around its lock.

    With *no_overwrite*, each original is installed with the same atomic
    exclusive operation as a fresh publication.  An entry another writer
    added after the backup is a collision: the restore stops, preserves that
    entry, and retains the remaining backup for the caller to report.
    """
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
                    _install_no_overwrite(child, dest, [], verify=verify)
                else:
                    shutil.move(str(child), str(dest))
            if not any(item.iterdir()):
                shutil.rmtree(item)
            continue
        dest = output_path / item.name
        if no_overwrite:
            _install_no_overwrite(item, dest, [], verify=verify)
        else:
            shutil.move(str(item), str(dest))


def _move_staged_project_items(
    temp_project: Path,
    output_path: Path,
    preserved_name: str | None,
    verify: Callable[[], None] | None = None,
    *,
    no_overwrite: bool = False,
) -> None:
    """Move staged contents in, keeping the lock and user-owned config in place.

    With *no_overwrite*, each entry is installed with an atomic exclusive
    operation so a destination entry that appeared after the target was
    admitted is refused instead of replaced.  Entries installed before a
    refusal are removed again, leaving the competing entry in place.  Without
    it, every moved entry is recorded by identity so a later rollback removes
    only apply-owned output.
    """
    installed: list[tuple[Path, tuple[int, int], bool]] = []
    try:
        for item in temp_project.iterdir():
            if verify is not None:
                verify()
            if item.name == preserved_name:
                continue
            if item.name == ".quickscale" and item.is_dir():
                target = output_path / ".quickscale"
                target.mkdir(exist_ok=True)
                for child in item.iterdir():
                    if verify is not None:
                        verify()
                    if child.name == "state.lock":
                        continue
                    dest = target / child.name
                    if no_overwrite:
                        _install_no_overwrite(child, dest, installed, verify=verify)
                    else:
                        shutil.move(str(child), str(dest))
                        _record_tree_identities(dest, installed)
                shutil.rmtree(item)
                continue
            dest = output_path / item.name
            if no_overwrite:
                _install_no_overwrite(item, dest, installed, verify=verify)
            else:
                shutil.move(str(item), str(dest))
                _record_tree_identities(dest, installed)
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
        _restore_backup_items(
            backup_dir,
            output_path,
            verify=verify,
            no_overwrite=no_overwrite,
        )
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
    shutil.rmtree(backup_dir, ignore_errors=True)


def _rollback_interrupted_swap(
    backup_dir: Path,
    output_path: Path,
    preserved_name: str | None,
    verify: Callable[[], None] | None = None,
) -> None:
    """Restore the backed-up originals after the mover removed its own output."""
    del preserved_name
    _restore_backup_after_failure(
        backup_dir,
        output_path,
        verify=verify,
        no_overwrite=True,
    )
