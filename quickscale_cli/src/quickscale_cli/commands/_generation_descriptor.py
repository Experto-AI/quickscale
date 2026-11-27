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
from pathlib import Path
from typing import Any

import click

from quickscale_cli.commands._generation_stale import (
    _FIFO_PAYLOAD,
    _DiscardOutcome,
    _FdHandle,
    _shape_matches_at,
)
from quickscale_cli.commands._generation_stale_fifo import (
    _FifoStageRetained,
    _close_fifo_handles_during_unwind,
)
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


def _put_back_at(dir_fd: int, quarantine: str, name: str) -> str | None:
    """Return a quarantine through the descriptor, never replacing an occupant.

    ``None`` means the entry is back at its public name; otherwise the returned
    text names why it still sits at the quarantine.
    """
    try:
        _rename_no_replace_at(dir_fd, quarantine, dir_fd, name)
    except OSError as error:
        return (
            f"Could not put back apply-owned staging at {name}: {error}. "
            f"The retained stage is {quarantine}."
        )
    return None


def _put_back_location_at(
    dir_fd: int,
    quarantine: str,
    name: str,
) -> tuple[Path, str | None]:
    """Return where a stage actually remains after an attempted put-back."""
    failure = _put_back_at(dir_fd, quarantine, name)
    return (Path(quarantine) if failure is not None else Path(name)), failure


def _create_fifo_stage_at(
    dir_fd: int,
    identity: tuple[int, int],
    stage: _FdHandle,
    marker: _FdHandle,
) -> tuple[str, str, str]:
    """Create an owned quarantine directory that records a FIFO's identity.

    Both descriptors are adopted by their handles immediately after they open,
    so the caller's unwind closes them even if setup fails.
    """
    for _attempt in range(8):
        stage_name = f".qs-discard-{secrets.token_hex(8)}"
        marker_name = f".qs-owner-{secrets.token_hex(6)}"
        token = secrets.token_urlsafe(16)
        previous = os.umask(0)
        try:
            try:
                os.mkdir(stage_name, 0o700, dir_fd=dir_fd)
            except FileExistsError:
                continue
        finally:
            os.umask(previous)
        created = False
        try:
            # chmod is not subject to the process umask, so a restrictive
            # umask cannot leave a quarantine its owner cannot open.
            os.chmod(stage_name, 0o700, dir_fd=dir_fd)
            stage.adopt(
                os.open(
                    stage_name,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=dir_fd,
                )
            )
            os.fchmod(stage.descriptor, 0o700)
            previous = os.umask(0)
            try:
                marker.adopt(
                    os.open(
                        marker_name,
                        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                        0o600,
                        dir_fd=stage.descriptor,
                    )
                )
                created = True
            finally:
                os.umask(previous)
            os.fchmod(marker.descriptor, 0o600)
            payload = f"{token}\n{identity[0]}:{identity[1]}".encode("utf-8")
            if os.write(marker.descriptor, payload) != len(payload):
                raise OSError(
                    errno.EIO,
                    "short write on the private FIFO quarantine marker",
                    stage_name,
                )
        except BaseException as error:
            if created:
                try:
                    os.unlink(marker_name, dir_fd=stage.descriptor)
                except OSError:
                    pass
            removed = False
            if created:
                removed = _remove_empty_fifo_stage_at(
                    dir_fd,
                    stage_name,
                    marker_name,
                )
            else:
                try:
                    os.rmdir(stage_name, dir_fd=dir_fd)
                    removed = True
                except OSError:
                    removed = False
            if removed or not isinstance(error, Exception):
                # A cancellation always propagates; a stage that could not be
                # removed is an ordinary failure the retry reports.
                raise
            raise _FifoStageRetained(Path(stage_name), str(error)) from error
        close_error = marker.close()
        if close_error is not None:
            if _remove_empty_fifo_stage_at(dir_fd, stage_name, marker_name):
                raise OSError(
                    errno.EIO,
                    f"could not close the private FIFO quarantine at {stage_name}",
                    stage_name,
                ) from None
            raise _FifoStageRetained(
                Path(stage_name),
                f"closing its marker failed: {close_error}",
            ) from None
        return stage_name, marker_name, token
    raise click.ClickException(
        "Could not create a private FIFO quarantine: no private name"
    )


def _remove_empty_fifo_stage_at(
    dir_fd: int,
    stage_name: str,
    marker_name: str,
) -> bool:
    """Remove our marker-only quarantine after a source vanished or changed."""
    try:
        stage_fd = os.open(
            stage_name,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            dir_fd=dir_fd,
        )
    except OSError:
        return False
    unlink_failed = False
    close_failed = False
    try:
        try:
            os.unlink(marker_name, dir_fd=stage_fd)
        except FileNotFoundError:
            pass
        except OSError:
            unlink_failed = True
    finally:
        try:
            os.close(stage_fd)
        except OSError:
            close_failed = True
    if unlink_failed or close_failed:
        return False
    try:
        os.rmdir(stage_name, dir_fd=dir_fd)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def _quarantine_fifo_at(
    dir_fd: int,
    name: str,
    stage_name: str,
    marker_name: str,
    token: str,
    handle: _FdHandle,
) -> _DiscardOutcome | None:
    """Move the prepared FIFO into its stage and prove the moved inode.

    ``None`` means the stage is proven and the caller removes it; otherwise the
    returned outcome names where the entry remains and the handle is closed.
    """
    try:
        _rename_no_replace_at(dir_fd, name, handle.descriptor, _FIFO_PAYLOAD)
    except FileNotFoundError:
        handle.close()
        if _remove_empty_fifo_stage_at(dir_fd, stage_name, marker_name):
            return _DiscardOutcome(True)
        return _DiscardOutcome(
            False,
            Path(stage_name),
            owned=True,
            cause="the FIFO disappeared before its quarantine",
        )
    except OSError as error:
        handle.close()
        cause = f"Could not quarantine the prepared FIFO at {name}: {error}"
        if _remove_empty_fifo_stage_at(dir_fd, stage_name, marker_name):
            return _DiscardOutcome(False, Path(name), owned=True, cause=cause)
        return _DiscardOutcome(False, Path(stage_name), owned=True, cause=cause)
    try:
        matches = _shape_matches_at(
            handle.descriptor,
            "fifo_stage",
            marker_name,
            token,
        )
    except click.ClickException as error:
        handle.close()
        return _DiscardOutcome(
            False,
            Path(stage_name),
            owned=True,
            cause=str(error),
            uncertain=True,
        )
    if not matches:
        handle.close()
        return _DiscardOutcome(
            False,
            Path(stage_name),
            owned=False,
            cause=(
                f"the entry at {name} changed before its quarantine; "
                f"the replacement remains at {stage_name}"
            ),
        )
    return None


def _remove_proven_fifo_stage_at(
    dir_fd: int,
    stage_name: str,
    marker_name: str,
    handle: _FdHandle,
) -> _DiscardOutcome:
    """Remove a proven FIFO quarantine, closing its descriptor exactly once."""
    outcome: _DiscardOutcome | None = None
    try:
        os.fchmod(handle.descriptor, 0o700)
    except OSError as error:
        outcome = _DiscardOutcome(
            False,
            Path(stage_name),
            owned=True,
            cause=f"Could not prepare the quarantined FIFO for removal: {error}",
        )
    if outcome is None:
        try:
            _tree.remove_tree_at(handle.descriptor, marker_name)
        except click.ClickException as error:
            outcome = _DiscardOutcome(
                False,
                Path(stage_name),
                owned=True,
                cause=str(error),
            )
    close_error = handle.close()
    if outcome is None and close_error is not None:
        return _DiscardOutcome(
            False,
            Path(stage_name),
            owned=False,
            cause=f"Could not close the private FIFO quarantine: {close_error}",
        )
    if outcome is not None:
        return outcome
    try:
        os.rmdir(stage_name, dir_fd=dir_fd)
    except FileNotFoundError:
        return _DiscardOutcome(True)
    except OSError as error:
        return _DiscardOutcome(
            False,
            Path(stage_name),
            owned=False,
            cause=f"Could not remove the private FIFO quarantine: {error}",
        )
    return _DiscardOutcome(True)


def _discard_fifo_at(
    dir_fd: int,
    name: str,
    identity: tuple[int, int],
) -> _DiscardOutcome:
    """Remove a prepared FIFO through a descriptor-bound quarantine.

    The FIFO moves into a fresh, marker-recorded ``.qs-discard-*`` stage and
    the moved inode is re-proved through the admitted descriptor before
    removal.  A replacement that wins the window stays in the stage and is
    reported; it is never renamed back to the reserved ``.qs-fifo-*`` name.
    """
    try:
        info = os.lstat(name, dir_fd=dir_fd)
    except FileNotFoundError:
        return _DiscardOutcome(True)
    except OSError as error:
        return _DiscardOutcome(
            False,
            Path(name),
            owned=True,
            cause=f"Could not inspect the prepared FIFO at {name}: {error}",
        )
    if (info.st_dev, info.st_ino) != identity or not stat.S_ISFIFO(info.st_mode):
        return _DiscardOutcome(
            False,
            Path(name),
            owned=False,
            cause="the entry changed before cleanup",
        )
    stage = _FdHandle()
    marker = _FdHandle()
    try:
        try:
            stage_name, marker_name, token = _create_fifo_stage_at(
                dir_fd,
                identity,
                stage,
                marker,
            )
        except _FifoStageRetained as error:
            return _DiscardOutcome(
                False,
                error.stage,
                owned=True,
                cause=str(error),
                uncertain=True,
            )
        except click.ClickException as error:
            return _DiscardOutcome(False, Path(name), owned=True, cause=str(error))
        except OSError as error:
            return _DiscardOutcome(
                False,
                Path(name),
                owned=True,
                cause=(
                    f"Could not prepare a private FIFO quarantine for {name}: {error}"
                ),
            )
        outcome = _quarantine_fifo_at(
            dir_fd,
            name,
            stage_name,
            marker_name,
            token,
            stage,
        )
        if outcome is not None:
            return outcome
        return _remove_proven_fifo_stage_at(
            dir_fd,
            stage_name,
            marker_name,
            stage,
        )
    except BaseException:
        _close_fifo_handles_during_unwind(marker, stage)
        raise
    finally:
        marker.close()
        stage.close()


def _proof_at(
    dir_fd: int,
    name: str | Path,
    shape: str,
    marker_name: str | None,
    token: str | None,
) -> tuple[str, str | None]:
    """Re-prove one entry by opening it again through the admitted target."""
    try:
        child_fd = os.open(
            name,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            dir_fd=dir_fd,
        )
    except OSError as error:
        return "unproven", f"Could not open apply-owned staging at {name}: {error}"
    try:
        try:
            matches = _shape_matches_at(child_fd, shape, marker_name, token)
        except click.ClickException as error:
            return "unproven", str(error)
        return ("owned" if matches else "foreign"), None
    finally:
        os.close(child_fd)


def _state_outcome(
    retained: Path,
    state: str,
    cause: str,
) -> _DiscardOutcome:
    """Build the outcome for a proved, foreign or unproven payload."""
    if state == "owned":
        return _DiscardOutcome(False, retained, owned=True, cause=cause)
    if state == "foreign":
        return _DiscardOutcome(False, retained, owned=False, cause=cause)
    return _DiscardOutcome(
        False,
        retained,
        owned=True,
        cause=cause,
        uncertain=True,
    )


def _kept_at(
    dir_fd: int,
    quarantine: str,
    name: str,
    cause: str,
    shape: str,
    marker_name: str | None,
    token: str | None,
) -> _DiscardOutcome:
    """Put a stage back and decide ownership by re-proving its payload."""
    retained, failure = _put_back_location_at(dir_fd, quarantine, name)
    if failure is not None:
        cause = f"{cause} {failure}"
    state, proof = _proof_at(dir_fd, retained, shape, marker_name, token)
    if proof:
        cause = f"{cause} {proof}"
    return _state_outcome(retained, state, cause)


def _inspection_at(
    dir_fd: int,
    name: str,
    cause: str,
    shape: str,
    marker_name: str | None,
    token: str | None,
) -> _DiscardOutcome:
    """Return an outcome that keeps retry only for a proven payload."""
    state, proof = _proof_at(dir_fd, name, shape, marker_name, token)
    if proof:
        cause = f"{cause} {proof}"
    if state == "owned":
        return _DiscardOutcome(False, Path(name), owned=True, cause=cause)
    if state == "foreign":
        return _DiscardOutcome(False, Path(name), owned=False, cause=cause)
    return _DiscardOutcome(
        False,
        Path(name),
        owned=True,
        cause=cause,
        uncertain=True,
    )


def _quarantine_entry_at(
    dir_fd: int,
    name: str,
    identity: tuple[int, int],
    shape: str,
    marker_name: str | None,
    token: str | None,
) -> tuple[str | None, _DiscardOutcome | None]:
    """Move one checked entry to a descriptor-relative quarantine."""
    try:
        root_info = os.lstat(name, dir_fd=dir_fd)
    except FileNotFoundError:
        return None, _DiscardOutcome(True)
    except OSError as error:
        return None, _inspection_at(
            dir_fd,
            name,
            f"Could not inspect apply-owned staging at {name}: {error}",
            shape,
            marker_name,
            token,
        )
    if (
        not stat.S_ISDIR(root_info.st_mode)
        or (root_info.st_dev, root_info.st_ino) != identity
    ):
        return None, _DiscardOutcome(
            False,
            Path(name),
            owned=False,
            cause="the staged entry changed before cleanup",
        )
    try:
        quarantine = _quarantine_name_at(dir_fd, name)
    except click.ClickException as error:
        return None, _inspection_at(
            dir_fd,
            name,
            str(error),
            shape,
            marker_name,
            token,
        )
    if quarantine is None:
        return None, _DiscardOutcome(True)
    try:
        moved_info = os.lstat(quarantine, dir_fd=dir_fd)
    except FileNotFoundError:
        return None, _DiscardOutcome(True)
    except OSError as error:
        return None, _inspection_at(
            dir_fd,
            quarantine,
            f"Could not inspect apply-owned staging at {quarantine}: {error}",
            shape,
            marker_name,
            token,
        )
    if (moved_info.st_dev, moved_info.st_ino) != identity:
        retained, failure = _put_back_location_at(dir_fd, quarantine, name)
        return None, _DiscardOutcome(
            False,
            retained,
            owned=False,
            cause=(
                failure or "the quarantined entry no longer holds the checked stage"
            ),
        )
    return quarantine, None


def _remove_quarantine_at(
    dir_fd: int,
    quarantine: str,
    name: str,
    identity: tuple[int, int],
    shape: str,
    marker_name: str | None,
    token: str | None,
) -> _DiscardOutcome:
    """Remove one verified quarantine, keeping the marker on a fault."""
    try:
        child_fd = os.open(
            quarantine,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            dir_fd=dir_fd,
        )
    except OSError as error:
        return _kept_at(
            dir_fd,
            quarantine,
            name,
            f"Could not open apply-owned staging at {quarantine}: {error}",
            shape,
            marker_name,
            token,
        )
    try:
        try:
            info = os.fstat(child_fd)
        except OSError as error:
            return _kept_at(
                dir_fd,
                quarantine,
                name,
                f"Could not inspect apply-owned staging at {quarantine}: {error}",
                shape,
                marker_name,
                token,
            )
        if (info.st_dev, info.st_ino) != identity:
            retained, failure = _put_back_location_at(dir_fd, quarantine, name)
            return _DiscardOutcome(
                False,
                retained,
                owned=False,
                cause=failure or "the quarantined entry changed before removal",
            )
        try:
            matches = _shape_matches_at(child_fd, shape, marker_name, token)
        except click.ClickException as error:
            return _kept_at(
                dir_fd,
                quarantine,
                name,
                str(error),
                shape,
                marker_name,
                token,
            )
        if not matches:
            retained, failure = _put_back_location_at(dir_fd, quarantine, name)
            return _DiscardOutcome(
                False,
                retained,
                owned=False,
                cause=failure or "the staged payload changed",
            )
        try:
            os.fchmod(child_fd, 0o700)
        except OSError as error:
            return _DiscardOutcome(
                False,
                Path(quarantine),
                owned=True,
                cause=f"Could not prepare apply-owned staging for removal: {error}",
            )
        try:
            _tree.remove_tree_at(child_fd, marker_name)
        except click.ClickException as error:
            return _DiscardOutcome(
                False,
                Path(quarantine),
                owned=True,
                cause=f"Could not remove apply-owned staging: {error}",
            )
    finally:
        os.close(child_fd)
    try:
        os.rmdir(quarantine, dir_fd=dir_fd)
    except FileNotFoundError:
        return _DiscardOutcome(True)
    except OSError as error:
        return _DiscardOutcome(
            False,
            Path(quarantine),
            owned=False,
            cause=f"Could not remove apply-owned staging: {error}",
        )
    return _DiscardOutcome(True)


def _discard_private_directory_at(
    dir_fd: int,
    name: str,
    shape: str,
    marker_name: str | None,
    token: str | None,
    identity: tuple[int, int],
) -> _DiscardOutcome:
    """Discard one staging entry with every operation bound to the target fd.

    An inspection error keeps the stage's ownership marker, marked uncertain;
    a completed proof that no longer matches reports the entry as no longer
    ours.  The next retry decides an uncertain stage once its payload can be
    proved again.
    """
    quarantine, outcome = _quarantine_entry_at(
        dir_fd,
        name,
        identity,
        shape,
        marker_name,
        token,
    )
    if outcome is not None:
        return outcome
    if quarantine is None:
        return _DiscardOutcome(True)
    return _remove_quarantine_at(
        dir_fd,
        quarantine,
        name,
        identity,
        shape,
        marker_name,
        token,
    )
