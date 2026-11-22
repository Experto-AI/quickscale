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
stale-clear refusal.  The exact ``.qs-fifo-<16 hex>`` FIFO name is reserved to
apply: the retry treats that form as an interrupted private entry and removes
it, while another filesystem type under that name is preserved.  Cooperative
operations serialized by the project lock are covered.
"""

from __future__ import annotations

import ctypes
import errno
import os
import secrets
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import click

import quickscale_cli.commands._generation_stale as _stale
import quickscale_cli.commands._generation_tree as _tree
from quickscale_cli.commands._generation_snapshot import (
    _BackupChangedError as _BackupChangedError,
    _target_entry_snapshot as _target_entry_snapshot,
    _tree_identities as _tree_identities,
    _tree_paths as _tree_paths,
    _verify_backup_paths as _verify_backup_paths,
    _verify_target_entry_snapshot as _verify_target_entry_snapshot,
)
from quickscale_cli.commands._generation_descriptor import (
    _discard_private_directory_at as _discard_private_directory_at,
    _rename_no_replace_at as _rename_no_replace_at,
)
from quickscale_cli.commands._generation_stale import (
    _DISCARD_NAME as _DISCARD_NAME,
    _OWNER_MARKER_PREFIX as _OWNER_MARKER_PREFIX,
    _PUBLISH_NAME as _PUBLISH_NAME,
    _read_owner_marker as _read_owner_marker,
    _read_owner_marker_strict as _read_owner_marker_strict,
    _shape_matches_at as _shape_matches_at,
    _stale_apply_entry as _stale_apply_entry,
    _stale_shape_still_matches as _stale_shape_still_matches,
    _unlink_stale_fifo as _unlink_stale_fifo,
)


_AT_FDCWD = -100
_RENAME_NOREPLACE = 1
_RENAME_EXCL = 0x00000004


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
    _raise_rename_error(ctypes.get_errno(), source, destination)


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


def _changed_target(dest: Path) -> click.ClickException:
    """Return the refusal for an entry that appeared during publication."""
    return click.ClickException(
        "The apply target changed while apply prepared its publication: "
        f"{dest}. Re-run 'quickscale apply'."
    )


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


def _put_back_location(quarantine: Path, path: Path) -> Path:
    """Return the path where a stage actually remains after an attempted put-back."""
    try:
        _rename_no_replace(quarantine, path)
        return path
    except OSError as error:
        click.echo(
            "⚠️ Preserved an entry another writer added at "
            f"{path}; it remains at {quarantine}: {error}",
            err=True,
        )
        return quarantine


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
        _tree.remove_tree_at(descriptor)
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


def _remove_stale_apply_staging(
    output_path: Path,
    verify: Callable[[], None] | None = None,
    expected_identity: tuple[int, int] | None = None,
) -> None:
    """Remove apply-owned probe, staging and private-copy entries."""
    _stale.remove_stale_apply_staging(
        output_path,
        verify,
        expected_identity,
        classify=_stale_apply_entry,
        discard_directory=_discard_private_directory,
        discard_directory_at=_discard_private_directory_at,
        discard_fifo=_unlink_stale_fifo,
        shape_matches=_stale_shape_still_matches,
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


def _quarantine_stage(root: Path) -> Path:
    """Move a verified stage to a private quarantine and return its path."""
    quarantine = root.parent / f".qs-discard-{secrets.token_hex(8)}"
    try:
        _rename_no_replace(root, quarantine)
    except OSError as error:
        raise click.ClickException(
            f"Could not quarantine apply-owned staging at {root}: {error}"
        ) from error
    return quarantine


def _quarantine_is_owned(
    quarantine: Path,
    expected_identity: tuple[int, int],
    token: str | None,
    marker_name: str | None,
    root: Path,
) -> tuple[bool, Path | None]:
    """Prove the moved stage is still the checked object and marker owner."""
    try:
        moved_info = os.lstat(quarantine)
    except FileNotFoundError:
        return False, None
    except OSError as error:
        raise click.ClickException(
            f"Could not inspect apply-owned staging at {quarantine}: {error}"
        ) from error
    owned = stat.S_ISDIR(moved_info.st_mode)
    owned = owned and (moved_info.st_dev, moved_info.st_ino) == expected_identity
    if token is not None and marker_name is not None:
        try:
            marker_token = _read_owner_marker_strict(quarantine, marker_name)
        except click.ClickException as error:
            retained = _put_back_location(quarantine, root)
            raise click.ClickException(
                f"{error} The retained stage is {retained}."
            ) from error
        owned = owned and marker_token == token
    if not owned:
        retained = _put_back_location(quarantine, root)
        return False, retained
    return True, None


def _remove_quarantined_stage(
    quarantine: Path,
    expected_identity: tuple[int, int],
    marker_name: str | None,
    verify_shape: Callable[[Path], bool] | None,
    root: Path,
) -> tuple[bool, Path | None]:
    """Remove the verified quarantine, putting it back on a mismatch."""
    try:
        descriptor = os.open(
            quarantine,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
    except OSError as error:
        retained = _put_back_location(quarantine, root)
        raise click.ClickException(
            f"Could not open apply-owned staging at {quarantine}: {error} "
            f"The retained stage is {retained}."
        ) from error
    try:
        try:
            verified_info = os.fstat(descriptor)
        except OSError as error:
            retained = _put_back_location(quarantine, root)
            raise click.ClickException(
                f"Could not inspect apply-owned staging at {quarantine}: {error} "
                f"The retained stage is {retained}."
            ) from error
        if (verified_info.st_dev, verified_info.st_ino) != expected_identity:
            retained = _put_back_location(quarantine, root)
            return False, retained
        if verify_shape is not None and not verify_shape(quarantine):
            retained = _put_back_location(quarantine, root)
            return False, retained
        try:
            os.fchmod(descriptor, 0o700)
        except OSError as error:
            raise click.ClickException(
                f"Could not prepare apply-owned staging for removal: "
                f"{quarantine}: {error}"
            ) from error
        try:
            _tree.remove_tree_at(descriptor, marker_name)
        except click.ClickException as error:
            raise click.ClickException(
                f"Could not remove apply-owned staging at {quarantine}: {error}"
            ) from error
    finally:
        os.close(descriptor)
    try:
        os.rmdir(quarantine)
    except FileNotFoundError:
        return False, None
    except OSError as error:
        raise click.ClickException(
            f"Could not remove apply-owned staging at {quarantine}: {error}"
        ) from error
    return True, None


def _discard_private_directory_status(
    root: Path,
    token: str | None = None,
    marker_name: str | None = None,
    identity: tuple[int, int] | None = None,
    verify_shape: Callable[[Path], bool] | None = None,
) -> tuple[bool, Path | None]:
    """Remove a private build tree, opening read-only directories first.

    With *token* the owner marker must still match, and with *identity* the
    root inode must still match, so a directory another writer replaced before
    the check is preserved.  With *verify_shape* the moved object's recognised
    shape is proved once more after the quarantine rename, so a payload added
    after classification is put back rather than deleted.  The quarantine
    rename and the descriptor-bound removal keep destructive work on the
    checked object.  A same-uid writer that replaces the random quarantine name
    after that check is outside this contract (see the module docstring).
    Symbolic links are never followed when widening modes, so a backed-up link
    cannot change its referent.
    """
    if token is not None:
        if marker_name is None or _read_owner_marker(root, marker_name) != token:
            return False, None
    try:
        root_info = os.lstat(root)
    except OSError:
        return False, None
    expected_identity = identity
    if expected_identity is None:
        expected_identity = (root_info.st_dev, root_info.st_ino)
    elif (root_info.st_dev, root_info.st_ino) != expected_identity:
        return False, None
    quarantine = _quarantine_stage(root)
    owned, retained = _quarantine_is_owned(
        quarantine,
        expected_identity,
        token,
        marker_name,
        root,
    )
    if not owned:
        return False, retained
    return _remove_quarantined_stage(
        quarantine,
        expected_identity,
        marker_name,
        verify_shape,
        root,
    )


def _discard_private_directory(
    root: Path,
    token: str | None = None,
    marker_name: str | None = None,
    identity: tuple[int, int] | None = None,
    verify_shape: Callable[[Path], bool] | None = None,
) -> bool:
    """Return whether a private build tree was removed."""
    removed, _retained = _discard_private_directory_status(
        root,
        token,
        marker_name,
        identity,
        verify_shape,
    )
    return removed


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
            # A restrictive umask can strip owner read/execute from the
            # stage; chmod is not subject to the umask.
            os.chmod(staged, 0o700)
        except BaseException:
            try:
                os.rmdir(staged)
            except OSError:
                pass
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
            os.fchmod(descriptor, 0o600)
        except BaseException:
            os.close(descriptor)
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


class _ModeRestorationError(click.ClickException):
    """A moved directory could not be returned to its original mode."""


class _MoveRefusedError(click.ClickException):
    """A move was refused because the public entry changed; rollback may run."""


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


def _private_temp_parent(parent: Path) -> Path:
    """Keep private restore names where stale cleanup can see them.

    A ``.quickscale`` child or a private publication/quarantine directory is
    removed as a whole by cleanup, so a temporary file created inside one
    would be invisible to top-level stale-entry classification until that
    directory is discarded.  Those parents therefore stage at their own
    parent, which is the visible apply target.
    """
    if (
        parent.name == ".quickscale"
        or _PUBLISH_NAME.fullmatch(parent.name)
        or _DISCARD_NAME.fullmatch(parent.name)
    ):
        return parent.parent
    return parent


def _install_fifo_copy(
    source: Path,
    dest: Path,
    installed: list[tuple[Path, tuple[int, int], bool]],
    source_info: os.stat_result,
) -> None:
    """Recreate a FIFO privately, then publish it with its recorded mode."""
    mode = stat.S_IMODE(source_info.st_mode)
    for _attempt in range(8):
        temporary = (
            _private_temp_parent(dest.parent) / f".qs-fifo-{secrets.token_hex(8)}"
        )
        identity: tuple[int, int] | None = None
        try:
            try:
                os.mkfifo(temporary, 0o600)
            except FileExistsError:
                continue
            # chmod is not affected by the process umask, so an owner-read-
            # masking umask cannot leave an unprepared FIFO at the live name.
            os.chmod(temporary, 0o600)
            descriptor = os.open(
                temporary,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            )
            try:
                info = os.fstat(descriptor)
                if not stat.S_ISFIFO(info.st_mode):
                    raise _changed_target(dest)
                identity = (info.st_dev, info.st_ino)
                try:
                    os.fchmod(descriptor, mode)
                except OSError as error:
                    raise click.ClickException(
                        "Restored the FIFO but could not apply its mode: "
                        f"{dest}: {error}. The original file remains in the backup."
                    ) from error
            finally:
                os.close(descriptor)
            try:
                _rename_no_replace(temporary, dest)
            except FileExistsError as error:
                raise _changed_target(dest) from error
            except OSError as error:
                raise _changed_target(dest) from error
            installed.append((dest, identity, False))
            return
        except BaseException:
            # Before the FIFO is opened and identified, the name is not proved
            # ours: a pre-existing occupant must survive, and a FIFO this run
            # created stays as a recognised retry entry instead of being
            # unlinked by pathname.
            if identity is not None:
                _unlink_stale_fifo(temporary, identity)
            raise
    raise OSError(
        errno.EEXIST,
        "could not create a private FIFO restore copy",
        str(dest.parent),
    )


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
        _rename_no_replace(source, destination)
    except FileExistsError as error:
        # The rename was refused before it moved anything, so the destination
        # still belongs to the other writer and there is nothing to reconcile.
        raise _MoveRefusedError(
            f"The apply destination is occupied: {destination}."
        ) from error
    except BaseException:
        _reconcile_move(source, destination, identity)
        raise
    try:
        _accept_or_put_back(source, destination, identity)
    except BaseException:
        _reconcile_move(source, destination, identity)
        raise
