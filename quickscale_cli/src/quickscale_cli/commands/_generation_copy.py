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
    _discard_private_directory_status,
)
from quickscale_cli.commands._generation_stale import (
    _COPY_PAYLOAD,
    _DiscardOutcome,
    _copy_stage_token_matches,
    _marker_copy_identity,
    _marker_token,
    _owned_marker,
    _read_owner_marker_strict,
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
        "⚠️ Could not remove apply's private restore copy stage. "
        f"The retained stage is {path}: {reason}. {action}",
        err=True,
    )


def _stage_copy_matches(
    root: Path,
    marker_name: str,
    token: str,
    identity: tuple[int, int],
) -> bool:
    """Prove the stage still holds our marker and the recorded copy inode."""
    if _copy_stage_token_matches(root, marker_name, token):
        try:
            info = os.lstat(root / _COPY_PAYLOAD)
        except FileNotFoundError:
            return False
        except OSError as error:
            raise click.ClickException(
                f"Could not inspect the private copy at {root}: {error}"
            ) from error
        return stat.S_ISREG(info.st_mode) and (info.st_dev, info.st_ino) == identity
    return _owned_marker(root) == (marker_name, token)


def _failed_copy_stage_matches(
    root: Path,
    marker_name: str,
    token: str,
    identity: tuple[int, int] | None,
) -> bool:
    """Accept a failed stage only while its marker and copy are still ours."""
    if not _copy_stage_token_matches(root, marker_name, token):
        return _owned_marker(root) == (marker_name, token)
    if identity is None:
        # The copy's inode was never established, so the name alone cannot
        # prove the payload ours; preserve it and let the marker be revoked.
        return False
    try:
        info = os.lstat(root / _COPY_PAYLOAD)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise click.ClickException(
            f"Could not inspect the private copy at {root}: {error}"
        ) from error
    return stat.S_ISREG(info.st_mode) and (info.st_dev, info.st_ino) == identity


def _release_failed_stage(root: Path, marker_name: str, token: str) -> str | None:
    """Revoke our marker so a replaced payload stops looking apply-owned.

    Unlink is the normal path.  If it fails, truncating the marker to a
    non-token value or making it unreadable keeps the retry classifier from
    accepting the stage while preserving the foreign payload next to it.
    A marker inspection failure never mutates the marker; it returns that
    failure so the caller can report unverified exclusion.  ``None`` means the
    marker is absent, foreign or actually released; otherwise the returned
    text names why retry exclusion was not established.
    """
    try:
        marker_token: str | None = _marker_token(
            _read_owner_marker_strict(root, marker_name)
        )
    except click.ClickException as error:
        # Without a positive token proof, never mutate a marker that may
        # belong to another writer; report that exclusion is unverified.
        return str(error)
    if marker_token != token:
        return None
    marker = root / marker_name
    failures: list[str] = []
    try:
        os.unlink(marker)
        return None
    except OSError as error:
        failures.append(str(error))
    released = root / f".qs-released-{secrets.token_hex(8)}"
    try:
        os.rename(marker, released)
        return None
    except OSError as error:
        failures.append(str(error))
    try:
        descriptor = os.open(marker, os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW)
    except OSError as error:
        failures.append(str(error))
        try:
            os.chmod(marker, 0o000)
        except OSError as chmod_error:
            failures.append(str(chmod_error))
        return _add_retained_marker(root, failures)
    try:
        os.write(descriptor, b"released")
    except OSError:
        # O_TRUNC already emptied the marker, which removes the token proof.
        pass
    finally:
        os.close(descriptor)
    return None


def _add_retained_marker(root: Path, failures: list[str]) -> str:
    """Keep a stage with an unrevokable marker out of every recognised shape.

    The extra payload makes the stale classifier leave the stage alone even
    though our marker survives, so a later retry cannot delete foreign bytes.
    """
    retained = root / f".qs-retained-{secrets.token_hex(8)}"
    try:
        descriptor = os.open(
            retained,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
    except OSError as error:
        failures.append(f"could not add a retained marker: {error}")
        return "; ".join(failures)
    os.close(descriptor)
    return "; ".join(failures) + "; a retained marker keeps the stage out of retry"


def _report_stage_outcome(
    outcome: _DiscardOutcome,
    *,
    marker_name: str,
    token: str,
) -> bool:
    """Report where a copy stage actually remains and release a foreign one.

    A stage that is still ours keeps its marker and is removed by ordinary
    retry.  A confirmed foreign stage has its marker revoked wherever it was
    retained, so the retry never claims its bytes.  An unproven inspection
    keeps the marker and asks for manual inspection, letting the next retry
    decide once the fault clears.
    """
    if outcome.removed:
        return True
    retained = outcome.retained
    if retained is None:
        return False
    cause = outcome.cause
    if outcome.uncertain:
        _report_copy_cleanup_failure(
            retained,
            cause or "the retained stage could not be inspected",
            retryable=False,
        )
    elif outcome.owned:
        _report_copy_cleanup_failure(
            retained,
            cause or "the stage is still apply-owned",
            retryable=_copy_proof_persisted(retained, marker_name),
        )
    else:
        release = _release_failed_stage(retained, marker_name, token)
        detail = "the stage was retained"
        if cause:
            detail = f"{detail} ({cause})"
        if release:
            detail = f"{detail}; the ownership marker could not be revoked: {release}"
        else:
            detail = f"{detail} and its ownership marker was released"
        _report_copy_cleanup_failure(retained, detail, retryable=False)
    return False


def _discard_private_copy(copy: _PrivateCopy) -> bool:
    """Discard a verified private copy stage, reporting a failed cleanup.

    The discard helper owns absence, root-replacement and inspection-error
    handling, so a transient root inspection cannot skip payload proof.
    """
    return _report_stage_outcome(
        _discard_private_directory_status(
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
        ),
        marker_name=copy.marker_name,
        token=copy.token,
    )


def _record_copy_identity(
    root: Path,
    marker_name: str,
    token: str,
    identity: tuple[int, int],
) -> bool:
    """Persist the copy inode so stale cleanup can prove the payload later."""
    marker = root / marker_name
    try:
        descriptor = os.open(marker, os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW)
    except OSError:
        return False
    written = -1
    try:
        payload = f"{token}\n{identity[0]}:{identity[1]}".encode("utf-8")
        try:
            written = os.write(descriptor, payload)
        except OSError:
            return False
    finally:
        os.close(descriptor)
    if written != len(payload):
        return False
    try:
        content = _read_owner_marker_strict(root, marker_name)
    except click.ClickException:
        return False
    return (
        _marker_token(content) == token and _marker_copy_identity(content) == identity
    )


def _copy_proof_persisted(root: Path, marker_name: str) -> bool:
    """Return whether the marker records this stage's actual copy inode."""
    try:
        content = _read_owner_marker_strict(root, marker_name)
    except click.ClickException:
        return False
    recorded = _marker_copy_identity(content)
    if recorded is None:
        return False
    try:
        info = os.lstat(root / _COPY_PAYLOAD)
    except FileNotFoundError:
        return False
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and (info.st_dev, info.st_ino) == recorded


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
        _report_stage_outcome(
            _discard_private_directory_status(
                root,
                token,
                marker_name,
                verify_shape=lambda candidate: (
                    _owned_marker(candidate) == (marker_name, token)
                ),
            ),
            marker_name=marker_name,
            token=token,
        )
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
            release = _release_failed_stage(root, marker_name, token)
            detail = f"the copy name was occupied: {error}"
            if release:
                detail = (
                    f"{detail}; the ownership marker could not be revoked: {release}"
                )
            _report_copy_cleanup_failure(root, detail, retryable=False)
            preserve = True
            raise
        info = os.fstat(descriptor)
        identity = (info.st_dev, info.st_ino)
        _record_copy_identity(root, marker_name, token, identity)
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
        if descriptor >= 0:
            if identity is None:
                # Recover the created inode from the still-open descriptor so
                # a cancellation at its first read can still prove the copy.
                try:
                    recovered = os.fstat(descriptor)
                except OSError:
                    recovered = None
                except BaseException:
                    recovered = None
                if recovered is not None and stat.S_ISREG(recovered.st_mode):
                    identity = (recovered.st_dev, recovered.st_ino)
            try:
                os.close(descriptor)
            except OSError:
                pass
        if preserve:
            raise
        try:
            current = os.lstat(destination)
        except OSError:
            # A missing or uninspectable copy is re-proved by the discard's
            # shape check, which reports its real retained location.
            current = None
        if (
            identity is not None
            and current is not None
            and (current.st_dev, current.st_ino) != identity
        ):
            release = _release_failed_stage(root, marker_name, token)
            detail = "the copy was replaced by another file; the stage was retained"
            if release:
                detail = (
                    f"{detail}; the ownership marker could not be revoked: {release}"
                )
            _report_copy_cleanup_failure(root, detail, retryable=False)
            raise
        _report_stage_outcome(
            _discard_private_directory_status(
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
            ),
            marker_name=marker_name,
            token=token,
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
