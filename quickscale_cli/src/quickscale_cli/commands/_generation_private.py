"""Private publication primitives for apply's staged filesystem moves.

These helpers own the low-level guarantees the apply publication boundary
depends on for cooperating QuickScale operations serialized by the project
lock: an atomic no-replace directory rename, an owner-marked private staging
directory whose cleanup refuses a path that no longer carries the owned inode
or marker, and inode-bound mode changes that cannot follow a replaced path or
symlink.  Known limits for a same-uid process that races a public path after
the ownership check, outside this cooperative contract: a quarantine rename
interrupted by an interpreter-delayed cancellation after it returns can leave
a replacement at the private quarantine name; cleanup's mode restore can
overwrite a mode changed between its final read and the restore; and a
non-regular lock path that appears inside a no-follow open is reported as a
stale-clear refusal.  Cooperative operations serialized by the project lock
are covered.
"""

from __future__ import annotations

import ctypes
import errno
import os
import re
import secrets
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import click


_AT_FDCWD = -100
_RENAME_NOREPLACE = 1
_RENAME_EXCL = 0x00000004
_OWNER_MARKER_PREFIX = ".qs-owner-"


def _load_rename_primitives() -> tuple[Any, Any, Any]:
    """Return the libc handle and the available atomic no-replace callables."""
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    if renameat2 is not None:
        renameat2.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        renameat2.restype = ctypes.c_int
    renamex_np = getattr(libc, "renamex_np", None)
    if renamex_np is not None:
        renamex_np.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        renamex_np.restype = ctypes.c_int
    return libc, renameat2, renamex_np


try:
    _LIBC, _RENAMEAT2, _RENAMEX_NP = _load_rename_primitives()
except OSError:
    _LIBC = None
    _RENAMEAT2 = None
    _RENAMEX_NP = None


def _rename_no_replace(source: Path, destination: Path) -> None:
    """Rename *source* to *destination*, refusing an occupied destination.

    ``os.rename`` replaces an existing empty directory, so a competing owner
    that creates one between an existence check and the rename would lose it.
    Linux ``renameat2(RENAME_NOREPLACE)`` and macOS ``renamex_np(RENAME_EXCL)``
    make the check and the rename one operation.  A host that offers neither
    refuses rather than performing a check-then-rename.
    """
    if _RENAMEAT2 is not None:
        result = _RENAMEAT2(
            _AT_FDCWD,
            os.fsencode(source),
            _AT_FDCWD,
            os.fsencode(destination),
            _RENAME_NOREPLACE,
        )
    elif _RENAMEX_NP is not None:
        result = _RENAMEX_NP(
            os.fsencode(source),
            os.fsencode(destination),
            _RENAME_EXCL,
        )
    else:
        raise OSError(
            errno.ENOTSUP,
            "atomic directory publication is unavailable on this host",
            str(destination),
        )
    if result == 0:
        return
    error_number = ctypes.get_errno()
    if error_number in (errno.EEXIST, errno.ENOTEMPTY):
        raise FileExistsError(error_number, os.strerror(error_number), str(destination))
    raise OSError(
        error_number,
        os.strerror(error_number),
        str(source),
        str(destination),
    )


def _rename_supported() -> bool:
    """Return whether this host offers an atomic no-replace rename."""
    return _RENAMEAT2 is not None or _RENAMEX_NP is not None


def _change_directory_mode(
    path: Path,
    identity: tuple[int, int],
    mode: int,
) -> bool:
    """Apply *mode* to the recorded directory inode, never a replacement path."""
    try:
        descriptor = os.open(
            path,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
    except OSError:
        return False
    try:
        info = os.fstat(descriptor)
        if (info.st_dev, info.st_ino) != identity:
            return False
        os.fchmod(descriptor, mode)
        return True
    except OSError:
        return False
    finally:
        os.close(descriptor)


def _read_owner_marker(root: Path, marker_name: str) -> str | None:
    """Read the private owner token, refusing a symlink or non-regular marker."""
    marker = root / marker_name
    try:
        info = os.lstat(marker)
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    try:
        descriptor = os.open(marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        return os.read(descriptor, 256).decode("utf-8", "replace")
    finally:
        os.close(descriptor)


def _put_back(quarantine: Path, path: Path) -> None:
    """Restore a quarantined replacement without clobbering a new occupant."""
    try:
        _rename_no_replace(quarantine, path)
    except OSError:
        click.echo(
            "⚠️ Preserved an entry another writer added at "
            f"{path}; it remains at {quarantine}.",
            err=True,
        )


def _remove_tree_at(dir_fd: int) -> None:
    """Remove every entry below an open directory descriptor, never a path."""
    for name in os.listdir(dir_fd):
        try:
            child_fd = os.open(
                name,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=dir_fd,
            )
        except OSError:
            try:
                os.unlink(name, dir_fd=dir_fd)
            except OSError:
                pass
            continue
        try:
            os.fchmod(child_fd, 0o700)
            _remove_tree_at(child_fd)
        finally:
            os.close(child_fd)
        try:
            os.rmdir(name, dir_fd=dir_fd)
        except OSError:
            pass


def _remove_owned_tree_at(
    root: Path,
    identity: tuple[int, int],
) -> None:
    """Remove a verified directory tree without a quarantine rename."""
    try:
        info = os.lstat(root)
    except OSError:
        return
    if (info.st_dev, info.st_ino) != identity or not stat.S_ISDIR(info.st_mode):
        return
    try:
        descriptor = os.open(
            root,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
    except OSError:
        return
    try:
        opened = os.fstat(descriptor)
        if (opened.st_dev, opened.st_ino) != identity:
            return
        try:
            os.fchmod(descriptor, 0o700)
        except OSError as error:
            raise click.ClickException(
                f"Could not prepare apply-owned staging for removal: {root}: {error}"
            ) from error
        _remove_tree_at(descriptor)
    finally:
        os.close(descriptor)
    try:
        os.rmdir(root)
    except OSError:
        pass


def _reconcile_quarantine(
    path: Path,
    quarantine: Path,
    identity: tuple[int, int],
) -> None:
    """Put a foreign inode back after an interrupted quarantine rename."""
    try:
        moved_info = os.lstat(quarantine)
    except OSError:
        return
    if (moved_info.st_dev, moved_info.st_ino) != identity:
        _put_back(quarantine, path)


_PROBE_NAME = re.compile(r"\.qs-probe-[0-9a-f]{16}\Z")
_PUBLISH_NAME = re.compile(r"\.qs-publish-[0-9a-f]{16}\Z")
_DISCARD_NAME = re.compile(r"\.qs-discard-[0-9a-f]{16}\Z")
_OWNER_NAME = re.compile(r"\.qs-owner-[0-9a-f]{12}\Z")


def _empty_apply_shape(entry: Path) -> bool:
    """Return whether the directory is empty or holds empty probe children."""
    try:
        children = list(entry.iterdir())
    except OSError:
        return False
    if not children:
        return True
    if not {child.name for child in children} <= {"source", "destination"}:
        return False
    return all(
        child.is_dir() and not child.is_symlink() and not any(child.iterdir())
        for child in children
    )


def _owned_marker(entry: Path) -> tuple[str, str] | None:
    """Return the marker name and token when the directory holds only it."""
    try:
        children = list(entry.iterdir())
    except OSError:
        return None
    if len(children) != 1:
        return None
    marker = children[0]
    if not _OWNER_NAME.fullmatch(marker.name):
        return None
    try:
        info = os.lstat(marker)
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    return marker.name, _read_owner_marker(entry, marker.name) or ""


def _stale_apply_entry(
    entry: Path,
) -> tuple[str | None, str | None] | None:
    """Return the owner proof for a recognised stale apply entry.

    ``None`` means the entry is not apply-owned.  ``(None, None)`` is a
    recognised apply-owned empty directory with no marker.
    """
    try:
        if not entry.is_dir() or entry.is_symlink():
            return None
        if _PROBE_NAME.fullmatch(entry.name):
            return (None, None) if _empty_apply_shape(entry) else None
        if _PUBLISH_NAME.fullmatch(entry.name) or _DISCARD_NAME.fullmatch(entry.name):
            marker = _owned_marker(entry)
            if marker is not None:
                return marker
            return (None, None) if _empty_apply_shape(entry) else None
    except OSError:
        return None
    return None


def _remove_stale_apply_staging(output_path: Path) -> None:
    """Remove apply-owned probe/staging entries left by a cancelled run."""
    try:
        entries = list(output_path.iterdir())
    except OSError:
        return
    for entry in entries:
        recognised = _stale_apply_entry(entry)
        if recognised is None:
            continue
        marker_name, token = recognised
        try:
            info = os.lstat(entry)
        except OSError:
            continue
        identity = (info.st_dev, info.st_ino)
        removed = _discard_private_directory(
            entry,
            token,
            marker_name,
            identity=identity,
        )
        if not removed or os.path.lexists(entry):
            raise click.ClickException(
                "Could not remove apply-owned staging left by an interrupted "
                f"run: {entry} (or its .qs-discard-* quarantine). Re-run "
                "'quickscale apply' or remove it manually."
            )


def _unlink_owned(
    path: Path,
    identity: tuple[int, int] | None,
    *,
    is_directory: bool = False,
) -> None:
    """Quarantine *path*, remove it only if the moved inode is still ours.

    The quarantine rename and the moved-inode check share one exception
    boundary.  A same-uid replacement that arrives after the last ownership
    inspection but before the rename is reconciled; an interpreter-delayed
    cancellation after the rename returns is outside the cooperative
    contract documented at module level.
    """
    if identity is None:
        return
    try:
        info = os.lstat(path)
    except OSError:
        return
    if (info.st_dev, info.st_ino) != identity:
        return
    quarantine = path.parent / f".qs-remove-{secrets.token_hex(8)}"
    try:
        try:
            _rename_no_replace(path, quarantine)
        except OSError:
            # Without an atomic quarantine the entry cannot be proven ours at
            # removal time; leave it untouched.
            return
        moved_info = os.lstat(quarantine)
        if (moved_info.st_dev, moved_info.st_ino) != identity:
            _put_back(quarantine, path)
            return
    except BaseException:
        _reconcile_quarantine(path, quarantine, identity)
        raise
    if is_directory:
        try:
            quarantine.rmdir()
        except OSError:
            _put_back(quarantine, path)
        return
    try:
        quarantine.unlink()
    except OSError:
        _put_back(quarantine, path)


def _discard_private_directory(
    root: Path,
    token: str | None = None,
    marker_name: str | None = None,
    identity: tuple[int, int] | None = None,
) -> bool:
    """Remove a private build tree, opening read-only directories first.

    With *token* the owner marker must still match, and with *identity* the
    root inode must still match, so a directory another writer replaced before
    the check is preserved.  The quarantine rename and the descriptor-bound
    removal keep destructive work on the checked object.  A same-uid writer
    that replaces the random quarantine name after that check is outside this
    contract (see the module docstring).  Symbolic links are never followed
    when widening modes, so a backed-up link cannot change its referent.
    """
    if token is not None:
        if marker_name is None or _read_owner_marker(root, marker_name) != token:
            return False
    try:
        root_info = os.lstat(root)
    except OSError:
        return False
    expected_identity = identity
    if expected_identity is None:
        expected_identity = (root_info.st_dev, root_info.st_ino)
    elif (root_info.st_dev, root_info.st_ino) != expected_identity:
        return False
    # Bind destructive disposal to the verified object: move it to a private
    # quarantine first, then check the moved object itself.  A replacement at
    # the original path is put back instead of being deleted.
    quarantine = root.parent / f".qs-discard-{secrets.token_hex(8)}"
    try:
        _rename_no_replace(root, quarantine)
    except OSError:
        # Without an atomic quarantine the tree cannot be proven ours at
        # removal time; leave it untouched.
        return False
    try:
        moved_info = os.lstat(quarantine)
    except OSError:
        return False
    owned = stat.S_ISDIR(moved_info.st_mode)
    owned = owned and (moved_info.st_dev, moved_info.st_ino) == expected_identity
    if token is not None and marker_name is not None:
        owned = owned and _read_owner_marker(quarantine, marker_name) == token
    if not owned:
        _put_back(quarantine, root)
        return False
    try:
        descriptor = os.open(
            quarantine,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
    except OSError:
        _put_back(quarantine, root)
        return False
    try:
        verified_info = os.fstat(descriptor)
        if (verified_info.st_dev, verified_info.st_ino) != expected_identity:
            _put_back(quarantine, root)
            return False
        try:
            os.fchmod(descriptor, 0o700)
        except OSError as error:
            raise click.ClickException(
                f"Could not prepare apply-owned staging for removal: {root}: {error}"
            ) from error
        _remove_tree_at(descriptor)
    finally:
        os.close(descriptor)
    try:
        os.rmdir(quarantine)
    except OSError:
        return False
    return True


def _create_private_directory(
    parent: Path,
    attempts: int = 8,
) -> tuple[Path, str, str]:
    """Create an owned private staging directory and its ownership token.

    The name, marker name and token are random, so no payload name (including
    a restored ``.qs-owner``) can collide.  A name another writer already owns
    is never removed; the attempt retries.  A cancellation whose owner marker
    is already written removes only this attempt's directory.  A same-uid
    writer that replaces the directory between ``mkdir`` and the marker write
    is outside this contract (see the module docstring).
    """
    for _attempt in range(attempts):
        staged = parent / f".qs-publish-{secrets.token_hex(8)}"
        marker_name = f"{_OWNER_MARKER_PREFIX}{secrets.token_hex(6)}"
        token = secrets.token_urlsafe(16)
        try:
            os.mkdir(staged, 0o700)
        except FileExistsError:
            continue
        except OSError:
            raise
        except BaseException:
            # The marker does not exist yet, so ownership cannot be proved:
            # preserve whatever now holds the name.
            raise
        try:
            descriptor = os.open(
                staged / marker_name,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
        except FileExistsError:
            # A directory carrying a foreign marker replaced ours; keep it.
            continue
        except OSError as error:
            click.echo(
                "⚠️ Could not create the ownership marker for the private "
                f"staging directory {staged}: {error}",
                err=True,
            )
            raise
        except BaseException:
            _discard_private_directory(staged, token, marker_name)
            raise
        try:
            os.write(descriptor, token.encode("utf-8"))
        except BaseException:
            os.close(descriptor)
            _discard_private_directory(staged, token, marker_name)
            raise
        os.close(descriptor)
        return staged, marker_name, token
    raise OSError(
        errno.EEXIST,
        "could not create a private publication directory",
        str(parent),
    )


def _target_entry_snapshot(
    output_path: Path,
) -> tuple[tuple[str, int, int], ...]:
    """Return every admitted target entry's relative path and inode identity."""

    def _raise_walk_error(error: OSError) -> None:
        raise error

    entries: list[tuple[str, int, int]] = []
    try:
        for directory, dirnames, filenames in os.walk(
            output_path,
            followlinks=False,
            onerror=_raise_walk_error,
        ):
            base = Path(directory)
            for name in filenames + dirnames:
                path = base / name
                info = os.lstat(path)
                entries.append(
                    (
                        str(path.relative_to(output_path)),
                        info.st_dev,
                        info.st_ino,
                    )
                )
    except OSError as error:
        raise click.ClickException(
            f"Failed to inspect the apply target {output_path}: {error}"
        ) from error
    return tuple(sorted(entries))


def _tree_identities(root: Path) -> dict[str, tuple[int, int]]:
    """Return every entry path below *root* and its inode identity."""

    def _raise_walk_error(error: OSError) -> None:
        raise error

    identities: dict[str, tuple[int, int]] = {}
    for directory, dirnames, filenames in os.walk(
        root,
        followlinks=False,
        onerror=_raise_walk_error,
    ):
        base = Path(directory)
        for name in filenames + dirnames:
            path = base / name
            info = os.lstat(path)
            identities[str(path.relative_to(root))] = (
                info.st_dev,
                info.st_ino,
            )
    return identities


def _tree_paths(root: Path) -> tuple[str, ...]:
    """Return every entry path below *root*, failing on an unreadable subtree."""

    def _raise_walk_error(error: OSError) -> None:
        raise error

    paths: list[str] = []
    for directory, dirnames, filenames in os.walk(
        root,
        followlinks=False,
        onerror=_raise_walk_error,
    ):
        base = Path(directory)
        for name in filenames + dirnames:
            paths.append(str((base / name).relative_to(root)))
    return tuple(sorted(paths))


def _verify_backup_paths(
    backup_dir: Path,
    output_path: Path,
    snapshot: tuple[tuple[str, int, int], ...],
    preserved_name: str | None,
) -> None:
    """Prove the backup holds exactly the admitted inodes, no later arrival."""
    expected = {path: (dev, ino) for path, dev, ino in snapshot}
    expected.pop(".quickscale", None)
    expected.pop(".quickscale/state.lock", None)
    if preserved_name is not None:
        expected.pop(preserved_name, None)
    try:
        actual = _tree_identities(backup_dir)
    except OSError as error:
        raise click.ClickException(
            f"Failed to inspect the backup of {output_path}: {error}"
        ) from error
    actual.pop(".quickscale", None)
    if actual != expected:
        raise _BackupChangedError(
            "The apply target changed while apply backed it up: "
            f"{output_path}. Re-run 'quickscale apply'."
        )
    allowed_top = {".quickscale"}
    if preserved_name is not None:
        allowed_top.add(preserved_name)
    try:
        residual = list(output_path.iterdir())
        state_residual = (
            list((output_path / ".quickscale").iterdir())
            if (output_path / ".quickscale").is_dir()
            else []
        )
    except OSError as error:
        raise click.ClickException(
            f"Failed to inspect the apply target {output_path}: {error}"
        ) from error
    if any(entry.name not in allowed_top for entry in residual) or any(
        entry.name != "state.lock" for entry in state_residual
    ):
        raise _BackupChangedError(
            "The apply target changed while apply backed it up: "
            f"{output_path}. Re-run 'quickscale apply'."
        )


def _verify_target_entry_snapshot(
    output_path: Path,
    snapshot: tuple[tuple[str, int, int], ...],
) -> None:
    """Refuse when an entry arrived while the project was rendered."""
    if _target_entry_snapshot(output_path) != snapshot:
        raise click.ClickException(
            "The apply target changed while apply prepared its publication: "
            f"{output_path}. Re-run 'quickscale apply'."
        )


class _ModeRestorationError(click.ClickException):
    """A moved directory could not be returned to its original mode."""


class _MoveRefusedError(click.ClickException):
    """A move was refused because the public entry changed; rollback may run."""


class _BackupChangedError(click.ClickException):
    """The backup no longer matches the admitted entries; move it back."""


def _accept_or_put_back(
    source: Path,
    destination: Path,
    identity: tuple[int, int],
) -> None:
    """Accept a moved entry only when the destination holds its inode."""
    try:
        moved = os.lstat(destination)
    except OSError:
        moved = None
    if moved is not None and (moved.st_dev, moved.st_ino) == identity:
        return
    _put_back(destination, source)
    raise _MoveRefusedError(f"The apply target changed while moving {source}.")


def _reconcile_move(
    source: Path,
    destination: Path,
    identity: tuple[int, int],
) -> None:
    """Reconcile a rename interrupted before its identity check."""
    try:
        moved = os.lstat(destination)
    except OSError:
        return
    if (moved.st_dev, moved.st_ino) != identity:
        _put_back(destination, source)


def _move_owned_item(source: Path, destination: Path) -> None:
    """Move an apply-owned entry with an atomic rename and identity check.

    A read-only directory is refused before any mode change, because Linux
    refuses to rename it and a temporary widening cannot be undone safely
    against a concurrent writer.  A rename interrupted before its identity
    check is reconciled: a competing inode is put back, never treated as an
    original.
    """
    try:
        info = os.lstat(source)
    except OSError as error:
        raise click.ClickException(
            f"Failed to inspect {source} for backup: {error}"
        ) from error
    identity = (info.st_dev, info.st_ino)
    is_directory = stat.S_ISDIR(info.st_mode) and not source.is_symlink()
    if is_directory and not stat.S_IMODE(info.st_mode) & 0o200:
        raise _MoveRefusedError(
            "A read-only directory cannot be moved safely; no mode was "
            f"changed: {source}."
        )
    try:
        try:
            _rename_no_replace(source, destination)
        except FileExistsError as error:
            raise _MoveRefusedError(
                f"The apply destination is occupied: {destination}."
            ) from error
        _accept_or_put_back(source, destination, identity)
    except BaseException:
        _reconcile_move(source, destination, identity)
        raise


def _restore_backup_by_move(
    backup_dir: Path,
    output_path: Path,
    verify: Callable[[], None] | None = None,
) -> None:
    """Move a rejected backup's originals back, re-proving ownership first.

    Any ownership loss leaves the remaining backup untouched; the caller
    reports its path.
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
                if child.name == "state.lock":
                    continue
                _move_owned_item(child, target / child.name)
            try:
                item.rmdir()
            except OSError:
                pass
            continue
        _move_owned_item(item, output_path / item.name)


def _restore_backup_by_move_or_refuse(
    backup_dir: Path,
    output_path: Path,
    verify: Callable[[], None] | None = None,
) -> None:
    """Move a rejected backup back, reporting a blocked restore."""
    try:
        _restore_backup_by_move(backup_dir, output_path, verify)
    except click.ClickException as error:
        raise click.ClickException(
            "The apply target changed while restoring; the entries not yet "
            f"restored remain in {backup_dir}."
        ) from error
    except Exception as error:
        raise click.ClickException(
            "The apply target changed while restoring; the entries not yet "
            f"restored remain in {backup_dir}."
        ) from error
