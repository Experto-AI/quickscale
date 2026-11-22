"""Descriptor-relative disposal for hosts without a traversable /dev/fd alias.

The ordinary cleanup binds inspection and disposal to the opened target with
``/dev/fd/<fd>`` where the host offers a directory alias.  This module owns
the portable fallback: every quarantine, moved-inode proof, shape proof and
removal uses the admitted target's descriptor, so a replaced pathname cannot
redirect disposal into a successor.
"""

from __future__ import annotations

import ctypes
import errno
import os
import secrets
import stat
from typing import Any

import click

from quickscale_cli.commands._generation_stale import _shape_matches_at
import quickscale_cli.commands._generation_tree as _tree

_RENAME_NOREPLACE = 1
_RENAME_EXCL = 0x00000004


def _load_rename_primitives() -> tuple[Any, Any]:
    """Return the descriptor-relative no-replace callables this host offers."""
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
    renameatx_np = getattr(libc, "renameatx_np", None)
    if renameatx_np is not None:
        renameatx_np.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        renameatx_np.restype = ctypes.c_int
    return renameat2, renameatx_np


try:
    _RENAMEAT2, _RENAMEATX_NP = _load_rename_primitives()
except OSError:
    _RENAMEAT2 = None
    _RENAMEATX_NP = None


def _raise_rename_error(
    error_number: int,
    source: object,
    destination: object,
) -> None:
    """Raise the matching error for a failed atomic rename."""
    if error_number in (errno.EEXIST, errno.ENOTEMPTY):
        raise FileExistsError(error_number, os.strerror(error_number), str(destination))
    raise OSError(
        error_number,
        os.strerror(error_number),
        str(source),
        str(destination),
    )


def _rename_no_replace_at(
    src_dir_fd: int,
    source: str,
    dst_dir_fd: int,
    destination: str,
) -> None:
    """Descriptor-relative no-replace rename using the host's atomic call."""
    if _RENAMEAT2 is not None:
        result = _RENAMEAT2(
            src_dir_fd,
            os.fsencode(source),
            dst_dir_fd,
            os.fsencode(destination),
            _RENAME_NOREPLACE,
        )
    elif _RENAMEATX_NP is not None:
        result = _RENAMEATX_NP(
            src_dir_fd,
            os.fsencode(source),
            dst_dir_fd,
            os.fsencode(destination),
            _RENAME_EXCL,
        )
    else:
        raise OSError(
            errno.ENOTSUP,
            "atomic descriptor-relative rename is unavailable on this host",
            source,
        )
    if result == 0:
        return
    _raise_rename_error(ctypes.get_errno(), source, destination)


def _quarantine_name_at(dir_fd: int, name: str) -> str | None:
    """Move a staging entry to a fresh descriptor-relative quarantine."""
    for _attempt in range(8):
        quarantine = f".qs-discard-{secrets.token_hex(8)}"
        try:
            _rename_no_replace_at(dir_fd, name, dir_fd, quarantine)
            return quarantine
        except FileExistsError:
            continue
        except OSError as error:
            if error.errno == errno.ENOENT:
                return None
            raise click.ClickException(
                f"Could not quarantine apply-owned staging at {name}: {error}"
            ) from error
    raise click.ClickException(
        f"Could not quarantine apply-owned staging at {name}: no private name"
    )


def _put_back_at(dir_fd: int, quarantine: str, name: str) -> None:
    """Return a quarantine through the descriptor, never replacing an occupant."""
    try:
        _rename_no_replace_at(dir_fd, quarantine, dir_fd, name)
    except OSError as error:
        raise click.ClickException(
            f"Could not put back apply-owned staging at {name}: {error}. "
            f"The retained stage is {quarantine}."
        ) from error


def _open_quarantine_at(
    dir_fd: int,
    quarantine: str,
    name: str,
    identity: tuple[int, int],
) -> int | None:
    """Open and verify a quarantine, putting it back on a mismatch or error."""
    try:
        child_fd = os.open(
            quarantine,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            dir_fd=dir_fd,
        )
    except OSError as error:
        try:
            _put_back_at(dir_fd, quarantine, name)
        except click.ClickException as put_back_error:
            raise click.ClickException(
                f"Could not open apply-owned staging at {quarantine}: {error}. "
                f"{put_back_error}"
            ) from error
        raise click.ClickException(
            f"Could not open apply-owned staging at {quarantine}: {error}. "
            f"The retained stage is {name}."
        ) from error
    try:
        info = os.fstat(child_fd)
    except OSError as error:
        os.close(child_fd)
        try:
            _put_back_at(dir_fd, quarantine, name)
        except click.ClickException as put_back_error:
            raise click.ClickException(
                f"Could not inspect apply-owned staging at {quarantine}: {error}. "
                f"{put_back_error}"
            ) from error
        raise click.ClickException(
            f"Could not inspect apply-owned staging at {quarantine}: {error}. "
            f"The retained stage is {name}."
        ) from error
    if (info.st_dev, info.st_ino) != identity:
        os.close(child_fd)
        _put_back_at(dir_fd, quarantine, name)
        return None
    return child_fd


def _discard_private_directory_at(
    dir_fd: int,
    name: str,
    shape: str,
    marker_name: str | None,
    token: str | None,
    identity: tuple[int, int],
) -> bool:
    """Discard one staging entry with every operation bound to the target fd."""
    try:
        root_info = os.lstat(name, dir_fd=dir_fd)
    except OSError:
        return False
    if not stat.S_ISDIR(root_info.st_mode):
        return False
    if (root_info.st_dev, root_info.st_ino) != identity:
        return False
    quarantine = _quarantine_name_at(dir_fd, name)
    if quarantine is None:
        return False
    try:
        moved_info = os.lstat(quarantine, dir_fd=dir_fd)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise click.ClickException(
            f"Could not inspect apply-owned staging at {quarantine}: {error}"
        ) from error
    if (moved_info.st_dev, moved_info.st_ino) != identity:
        _put_back_at(dir_fd, quarantine, name)
        return False
    child_fd = _open_quarantine_at(dir_fd, quarantine, name, identity)
    if child_fd is None:
        return False
    try:
        try:
            matches = _shape_matches_at(child_fd, shape, marker_name, token)
        except click.ClickException as error:
            try:
                _put_back_at(dir_fd, quarantine, name)
            except click.ClickException as put_back_error:
                raise click.ClickException(f"{error} {put_back_error}") from error
            raise click.ClickException(
                f"{error} The retained stage is {name}."
            ) from error
        if not matches:
            _put_back_at(dir_fd, quarantine, name)
            return False
        try:
            os.fchmod(child_fd, 0o700)
        except OSError as error:
            raise click.ClickException(
                f"Could not prepare apply-owned staging for removal at "
                f"{quarantine}: {error}"
            ) from error
        try:
            _tree.remove_tree_at(child_fd, marker_name)
        except click.ClickException as error:
            raise click.ClickException(
                f"Could not remove apply-owned staging at {quarantine}: {error}"
            ) from error
    finally:
        os.close(child_fd)
    try:
        os.rmdir(quarantine, dir_fd=dir_fd)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise click.ClickException(
            f"Could not remove apply-owned staging at {quarantine}: {error}"
        ) from error
    return True
