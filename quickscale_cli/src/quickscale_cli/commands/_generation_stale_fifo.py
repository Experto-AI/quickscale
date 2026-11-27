"""Private quarantine lifecycle for stale prepared FIFOs.

Implementation detail of :mod:`quickscale_cli.commands._generation_stale`.
Creation clears the process umask around the stage directory and its marker,
so an interruption before the ownership record is written leaves an empty
stage or empty marker that plain retry removes.  A verified FIFO moves into the
marker-recorded stage and its inode is re-proved before removal; an incomplete,
unreadable or mismatched record is preserved and reported.
"""

from __future__ import annotations

import errno
import os
import secrets
import stat
from pathlib import Path

import click

import quickscale_cli.commands._generation_rename as _rename
from quickscale_cli.commands._generation_stale import (
    _FIFO_PAYLOAD,
    _OWNER_MARKER_PREFIX,
    _DiscardOutcome,
    _FdHandle,
)


class _FifoStageRetained(click.ClickException):
    """A failed FIFO quarantine setup left a stage that could not be removed."""

    def __init__(self, stage: Path, cause: str) -> None:
        super().__init__(
            f"The private FIFO quarantine at {stage} could not be removed: {cause}"
        )
        self.stage = stage


def _create_fifo_stage(
    parent: Path,
    identity: tuple[int, int],
    marker: _FdHandle,
) -> tuple[Path, str, str]:
    """Create an owned quarantine directory that records a FIFO's identity.

    The process umask is cleared only around the directory and marker
    creation, so neither a restrictive umask nor an interruption at this
    boundary can leave a stage the owner cannot read on retry.  The marker
    descriptor is adopted by *marker* immediately after it opens, so the
    caller's unwind closes it even if creation fails.
    """
    for _attempt in range(8):
        stage = parent / f".qs-discard-{secrets.token_hex(8)}"
        marker_name = f"{_OWNER_MARKER_PREFIX}{secrets.token_hex(6)}"
        token = secrets.token_urlsafe(16)
        previous = os.umask(0)
        try:
            try:
                os.mkdir(stage, 0o700)
            except FileExistsError:
                continue
        finally:
            os.umask(previous)
        try:
            os.chmod(stage, 0o700)
            previous = os.umask(0)
            try:
                marker.adopt(
                    os.open(
                        stage / marker_name,
                        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                        0o600,
                    )
                )
            finally:
                os.umask(previous)
            os.fchmod(marker.descriptor, 0o600)
            payload = f"{token}\n{identity[0]}:{identity[1]}".encode("utf-8")
            if os.write(marker.descriptor, payload) != len(payload):
                raise OSError(
                    errno.EIO,
                    "short write on the private FIFO quarantine marker",
                    str(stage),
                )
        except BaseException as error:
            removed = _remove_empty_stage(stage, marker_name)
            if removed or not isinstance(error, Exception):
                # A cancellation always propagates; a stage that could not be
                # removed is an ordinary failure the retry reports.
                raise
            raise _FifoStageRetained(stage, str(error)) from error
        close_error = marker.close()
        if close_error is not None:
            if _remove_empty_stage(stage, marker_name):
                raise OSError(
                    errno.EIO,
                    f"could not close the private FIFO quarantine at {stage}",
                    str(stage),
                ) from None
            raise _FifoStageRetained(
                stage, f"closing its marker failed: {close_error}"
            ) from None
        return stage, marker_name, token
    raise OSError(
        errno.EEXIST,
        "could not create a private FIFO quarantine",
        str(parent),
    )


def _remove_empty_stage(stage: Path, marker_name: str) -> bool:
    """Remove our marker-only quarantine after a source vanished or changed."""
    try:
        os.unlink(stage / marker_name)
    except FileNotFoundError:
        pass
    except OSError:
        return False
    try:
        os.rmdir(stage)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def _close_fifo_handles_during_unwind(*handles: _FdHandle) -> None:
    """Close every handle, reporting a failure without masking the unwind."""
    failures: list[str] = []
    for handle in handles:
        failure = handle.close()
        if failure is not None:
            failures.append(failure)
    if not failures:
        return
    detail = "; ".join(failures)
    try:
        click.echo(
            "⚠️ Could not close the private FIFO quarantine while cancelling "
            f"cleanup: {detail}. The original failure is preserved.",
            err=True,
        )
    except OSError, ValueError:
        # A failed report is secondary; the interruption still propagates.
        pass


def _unlink_stale_fifo(root: Path, identity: tuple[int, int]) -> _DiscardOutcome:
    """Remove a verified apply-owned FIFO through a marker-recorded quarantine."""
    marker = _FdHandle()
    try:
        return _unlink_stale_fifo_owned(root, identity, marker)
    finally:
        marker.close()


def _unlink_stale_fifo_owned(
    root: Path,
    identity: tuple[int, int],
    marker: _FdHandle,
) -> _DiscardOutcome:
    """Remove the FIFO, recording its identity with *marker* before the move.

    The FIFO moves into a fresh private stage whose marker records its
    ``(st_dev, st_ino)`` before the move.  The moved inode is re-proved before
    removal, so a same-uid replacement that wins the window is preserved in the
    stage and reported instead of being unlinked.  A mismatched move is never
    put back to the reserved ``.qs-fifo-*`` name.
    """
    try:
        info = os.lstat(root)
    except FileNotFoundError:
        return _DiscardOutcome(True)
    except OSError as error:
        return _DiscardOutcome(
            False,
            root,
            owned=True,
            cause=f"Could not inspect the prepared FIFO at {root}: {error}",
        )
    if (info.st_dev, info.st_ino) != identity or not stat.S_ISFIFO(info.st_mode):
        return _DiscardOutcome(
            False,
            root,
            owned=False,
            cause="the entry changed before cleanup",
        )
    try:
        stage, marker_name, _token = _create_fifo_stage(
            root.parent,
            identity,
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
    except OSError as error:
        return _DiscardOutcome(
            False,
            root,
            owned=True,
            cause=f"Could not prepare a private FIFO quarantine for {root}: {error}",
        )
    payload = stage / _FIFO_PAYLOAD
    try:
        _rename._rename_no_replace(root, payload)
    except FileNotFoundError:
        if _remove_empty_stage(stage, marker_name):
            return _DiscardOutcome(True)
        return _DiscardOutcome(
            False,
            stage,
            owned=True,
            cause="the FIFO disappeared before its quarantine",
        )
    except OSError as error:
        cause = f"Could not quarantine the prepared FIFO at {root}: {error}"
        if _remove_empty_stage(stage, marker_name):
            return _DiscardOutcome(False, root, owned=True, cause=cause)
        return _DiscardOutcome(False, stage, owned=True, cause=cause)
    try:
        moved = os.lstat(payload)
    except FileNotFoundError:
        return _DiscardOutcome(
            False,
            stage,
            owned=True,
            cause="the quarantined FIFO disappeared before its proof",
        )
    except OSError as error:
        return _DiscardOutcome(
            False,
            stage,
            owned=True,
            cause=f"Could not inspect the quarantined FIFO at {stage}: {error}",
            uncertain=True,
        )
    if (moved.st_dev, moved.st_ino) != identity or not stat.S_ISFIFO(moved.st_mode):
        return _DiscardOutcome(
            False,
            stage,
            owned=False,
            cause=(
                f"the entry at {root} changed before its quarantine; "
                f"the replacement remains at {stage}"
            ),
        )
    try:
        os.unlink(payload)
    except OSError as error:
        return _DiscardOutcome(
            False,
            stage,
            owned=True,
            cause=f"Could not remove the quarantined FIFO at {stage}: {error}",
        )
    if not _remove_empty_stage(stage, marker_name):
        return _DiscardOutcome(
            False,
            stage,
            owned=True,
            cause=f"Could not remove the private FIFO quarantine at {stage}",
        )
    return _DiscardOutcome(True)
