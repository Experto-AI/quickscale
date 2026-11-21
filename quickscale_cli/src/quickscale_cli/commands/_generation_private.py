"""Private publication primitives for apply's staged filesystem moves.

These helpers own the low-level guarantees the apply publication boundary
depends on: an atomic no-replace directory rename, an owner-marked private
staging directory whose cleanup never touches another writer's replacement,
and inode-bound mode changes that cannot follow a replaced path or symlink.
"""

from __future__ import annotations

import ctypes
import errno
import os
import secrets
import shutil
import stat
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


def _remove_verified_tree(root: Path) -> None:
    """Remove a tree already verified as apply-owned (no-rename fallback)."""
    try:
        info = os.lstat(root)
    except OSError:
        return
    if not stat.S_ISDIR(info.st_mode):
        return
    _change_directory_mode(root, (info.st_dev, info.st_ino), 0o700)
    try:
        for directory, dirnames, _filenames in os.walk(root, followlinks=False):
            for name in dirnames:
                child = Path(directory) / name
                try:
                    child_info = os.lstat(child)
                except OSError:
                    continue
                if not stat.S_ISDIR(child_info.st_mode):
                    continue
                _change_directory_mode(
                    child,
                    (child_info.st_dev, child_info.st_ino),
                    0o700,
                )
    except OSError:
        pass
    shutil.rmtree(root, ignore_errors=True)


def _unlink_owned(
    path: Path,
    identity: tuple[int, int] | None,
    *,
    is_directory: bool = False,
) -> None:
    """Quarantine *path*, remove it only if the moved inode is still ours."""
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
        _rename_no_replace(path, quarantine)
    except OSError as error:
        if error.errno not in (errno.ENOTSUP, errno.EOPNOTSUPP):
            return
        try:
            path.rmdir() if is_directory else path.unlink()
        except OSError:
            pass
        return
    try:
        moved_info = os.lstat(quarantine)
    except OSError:
        return
    if (moved_info.st_dev, moved_info.st_ino) != identity:
        _put_back(quarantine, path)
        return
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
) -> None:
    """Remove a private build tree, opening read-only directories first.

    With *token* the owner marker must still match, and with *identity* the
    root inode must still match, so a directory another writer replaced is
    preserved.  Symbolic links are never followed when widening modes, so a
    backed-up link cannot change its referent.
    """
    if token is not None:
        if marker_name is None or _read_owner_marker(root, marker_name) != token:
            return
    try:
        root_info = os.lstat(root)
    except OSError:
        return
    expected_identity = identity
    if expected_identity is None:
        expected_identity = (root_info.st_dev, root_info.st_ino)
    elif (root_info.st_dev, root_info.st_ino) != expected_identity:
        return
    # Bind destructive disposal to the verified object: move it to a private
    # quarantine first, then check the moved object itself.  A replacement at
    # the original path is put back instead of being deleted.
    quarantine = root.parent / f".qs-discard-{secrets.token_hex(8)}"
    try:
        _rename_no_replace(root, quarantine)
    except OSError as error:
        if error.errno in (errno.ENOTSUP, errno.EOPNOTSUPP):
            _remove_verified_tree(root)
        return
    try:
        moved_info = os.lstat(quarantine)
    except OSError:
        return
    owned = stat.S_ISDIR(moved_info.st_mode)
    owned = owned and (moved_info.st_dev, moved_info.st_ino) == expected_identity
    if token is not None and marker_name is not None:
        owned = owned and _read_owner_marker(quarantine, marker_name) == token
    if not owned:
        _put_back(quarantine, root)
        return
    _remove_verified_tree(quarantine)


def _create_private_directory(
    parent: Path,
    attempts: int = 8,
) -> tuple[Path, str, str]:
    """Create an owned private staging directory and its ownership token.

    The name, marker name and token are random, so no payload name (including
    a restored ``.qs-owner``) can collide.  A name another writer already owns
    is never removed; the attempt retries.  A cancellation whose owner marker
    is already written removes only this attempt's directory.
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
        except OSError:
            _discard_private_directory(staged)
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
