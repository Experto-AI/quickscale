"""Private restore-copy staging for apply publication.

A rollback copy is built inside an owner-marked ``.qs-publish-*`` directory,
so an interruption leaves one recognisable apply-owned stage instead of an
unprovable bare ``.qs-copy-*`` file.  The marker and the copy stay together
until the caller publishes the copy and discards the stage; a leftover stage
is removed by the ordinary retry's stale-entry cleanup.
"""

from __future__ import annotations

import os
import secrets
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import click

from quickscale_cli.commands._generation_private import (
    _create_private_directory,
    _discard_private_directory,
    _discard_private_directory_status,
)
from quickscale_cli.commands._generation_stale import (
    _COPY_PAYLOAD,
    _copy_stage_marker,
    _owned_marker,
    _read_owner_marker,
)


@dataclass(frozen=True)
class _PrivateCopy:
    """One owner-marked private stage holding a restored file's bytes."""

    root: Path
    path: Path
    identity: tuple[int, int]
    marker_name: str
    token: str
    root_identity: tuple[int, int]


def _report_copy_cleanup_failure(
    path: Path,
    reason: str,
    *,
    retryable: bool = True,
) -> None:
    """Report a retained private copy stage without masking the caller's error."""
    action = (
        "Re-run 'quickscale apply' to remove it."
        if retryable
        else "Manual inspection is required."
    )
    click.echo(
        "⚠️ Could not remove apply's private restore copy stage "
        f"{path}: {reason}. {action}",
        err=True,
    )


def _stage_copy_matches(
    root: Path,
    marker_name: str,
    token: str,
    identity: tuple[int, int],
) -> bool:
    """Prove the stage still holds our marker and the recorded copy inode."""
    if _copy_stage_marker(root) != (marker_name, token):
        return False
    try:
        info = os.lstat(root / _COPY_PAYLOAD)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and (info.st_dev, info.st_ino) == identity


def _failed_copy_stage_matches(
    root: Path,
    marker_name: str,
    token: str,
    identity: tuple[int, int] | None,
) -> bool:
    """Accept a failed stage only while its marker and copy are still ours."""
    if _copy_stage_marker(root) != (marker_name, token):
        return _owned_marker(root) == (marker_name, token)
    if identity is None:
        return True
    try:
        info = os.lstat(root / _COPY_PAYLOAD)
    except OSError:
        return False
    return (info.st_dev, info.st_ino) == identity


def _release_failed_stage(root: Path, marker_name: str, token: str) -> None:
    """Revoke our marker so a replaced payload stops looking apply-owned.

    Unlink is the normal path.  If it fails, truncating the marker to a
    non-token value or making it unreadable keeps the retry classifier from
    accepting the stage while preserving the foreign payload next to it.
    """
    if _read_owner_marker(root, marker_name) != token:
        return
    marker = root / marker_name
    try:
        os.unlink(marker)
        return
    except OSError as error:
        unlink_reason = str(error)
    released = root / f".qs-released-{secrets.token_hex(8)}"
    try:
        os.rename(marker, released)
        return
    except OSError as error:
        rename_reason = str(error)
    try:
        descriptor = os.open(marker, os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW)
    except OSError as error:
        truncate_reason = str(error)
        try:
            os.chmod(marker, 0o000)
        except OSError as chmod_error:
            _report_copy_cleanup_failure(
                root,
                "could not release the ownership marker: "
                f"{unlink_reason}; {rename_reason}; {truncate_reason}; {chmod_error}",
            )
        return
    try:
        os.write(descriptor, b"released")
    except OSError as write_error:
        _report_copy_cleanup_failure(
            root,
            f"could not write the released marker: {write_error}",
        )
    finally:
        os.close(descriptor)


def _discard_private_copy(copy: _PrivateCopy) -> bool:
    """Discard a verified private copy stage, reporting a failed cleanup.

    An absent stage is already clean.  An inspection error is reported rather
    than treated as absence, and a stage that cannot be verified or removed
    is reported with its retained path for the ordinary retry.
    """
    try:
        info = os.lstat(copy.root)
    except FileNotFoundError:
        return True
    except OSError as error:
        _report_copy_cleanup_failure(copy.root, str(error))
        return False
    if (info.st_dev, info.st_ino) != copy.root_identity:
        return False
    try:
        removed, retained = _discard_private_directory_status(
            copy.root,
            copy.token,
            copy.marker_name,
            identity=copy.root_identity,
            verify_shape=lambda candidate: _stage_copy_matches(
                candidate,
                copy.marker_name,
                copy.token,
                copy.identity,
            ),
        )
    except click.ClickException as error:
        _report_copy_cleanup_failure(copy.root, str(error))
        return False
    if not removed and retained is not None:
        _release_failed_stage(retained, copy.marker_name, copy.token)
        _report_copy_cleanup_failure(
            retained,
            "the stage was retained and its marker was released",
            retryable=False,
        )
    return removed


def _create_private_copy(
    source: Path,
    parent: Path,
    created: list[_PrivateCopy] | None = None,
) -> _PrivateCopy:
    """Stage one independent file copy inside an owner-marked directory.

    The stage's identity is registered in *created* as soon as the copy is
    ours, so a cancellation at the descriptor close or at the caller's
    hand-off still has a path to discard.
    """
    root, marker_name, token = _create_private_directory(parent)
    try:
        root_info = os.lstat(root)
    except BaseException:
        try:
            _discard_private_directory(
                root,
                token,
                marker_name,
                verify_shape=lambda candidate: (
                    _owned_marker(candidate) == (marker_name, token)
                ),
            )
        except click.ClickException as error:
            _report_copy_cleanup_failure(root, str(error))
        raise
    root_identity = (root_info.st_dev, root_info.st_ino)
    destination = root / _COPY_PAYLOAD
    descriptor = -1
    identity: tuple[int, int] | None = None
    preserve = False
    try:
        try:
            descriptor = os.open(
                destination,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
        except FileExistsError as error:
            _release_failed_stage(root, marker_name, token)
            _report_copy_cleanup_failure(
                root,
                f"the copy name was occupied: {error}",
                retryable=False,
            )
            preserve = True
            raise
        info = os.fstat(descriptor)
        identity = (info.st_dev, info.st_ino)
        source_info = os.lstat(source)
        mode = stat.S_IMODE(source_info.st_mode)
        with os.fdopen(descriptor, "wb", closefd=False) as output:
            _copy_regular_source(source, output, mode)
        os.fchmod(descriptor, mode)
        os.close(descriptor)
        descriptor = -1
        if identity is None:
            raise OSError("private restore copy lost its identity")
        result = _PrivateCopy(
            root,
            destination,
            identity,
            marker_name,
            token,
            root_identity,
        )
        if created is not None:
            created.append(result)
        return result
    except BaseException:
        try:
            if descriptor >= 0:
                os.close(descriptor)
        except OSError:
            pass
        if preserve:
            raise
        try:
            current = os.lstat(destination)
        except OSError:
            current = None
        if (
            identity is not None
            and current is not None
            and (current.st_dev, current.st_ino) != identity
        ):
            _release_failed_stage(root, marker_name, token)
            _report_copy_cleanup_failure(
                root,
                "the copy was replaced by another file; the stage was retained",
                retryable=False,
            )
            raise
        try:
            removed, retained = _discard_private_directory_status(
                root,
                token,
                marker_name,
                identity=root_identity,
                verify_shape=lambda candidate: _failed_copy_stage_matches(
                    candidate,
                    marker_name,
                    token,
                    identity,
                ),
            )
        except click.ClickException as error:
            _report_copy_cleanup_failure(root, str(error))
        else:
            if not removed and retained is not None:
                _release_failed_stage(retained, marker_name, token)
                _report_copy_cleanup_failure(
                    retained,
                    "the stage was retained and its marker was released",
                    retryable=False,
                )
        raise


def _copy_regular_source(source: Path, output: Any, mode: int) -> None:
    """Copy a regular file even when this process lacks its read bit.

    The backup entry's mode is widened only for the copy and restored in the
    same operation, so the retained bytes and their permissions both survive.
    """
    widened = False
    try:
        try:
            input_file = open(source, "rb")
        except PermissionError:
            # Only an actual read refusal justifies a temporary widening; a
            # file readable through group or another path needs no chmod.
            widened = True
            try:
                os.chmod(source, mode | 0o400)
            except OSError as error:
                widened = False
                raise click.ClickException(
                    "Cannot restore a file that is not readable by this process: "
                    f"{source}. The original file remains in the backup."
                ) from error
            input_file = open(source, "rb")
        with input_file:
            shutil.copyfileobj(input_file, output)
    finally:
        if widened:
            try:
                os.chmod(source, mode)
            except OSError as error:
                raise click.ClickException(
                    "Restored the file bytes but could not return the backup "
                    f"entry's mode: {source}: {error}"
                ) from error
