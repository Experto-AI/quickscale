"""Private stage discard helpers for the apply publication boundary.

These helpers own the owner-checked quarantine, payload proof and removal of
private staging directories.  They are implementation details of
:mod:`quickscale_cli.commands._generation_private` and are re-exported there
for the publication, rollback and stale-cleanup callers.
"""

from __future__ import annotations

import os
import secrets
import stat
from collections.abc import Callable
from pathlib import Path
import click

import quickscale_cli.commands._generation_rename as _rename
import quickscale_cli.commands._generation_tree as _tree
from quickscale_cli.commands._generation_stale import (
    _DiscardOutcome,
    _marker_token,
    _read_owner_marker_strict,
)


def _put_back(quarantine: Path, path: Path) -> None:
    """Restore a quarantined replacement without clobbering a new occupant."""
    try:
        _rename._rename_no_replace(quarantine, path)
    except OSError:
        click.echo(
            "⚠️ Preserved an entry another writer added at "
            f"{path}; it remains at {quarantine}.",
            err=True,
        )


def _put_back_location(quarantine: Path, path: Path) -> tuple[Path, str | None]:
    """Return where a stage actually remains and any put-back refusal detail."""
    try:
        _rename._rename_no_replace(quarantine, path)
        return path, None
    except OSError as error:
        return quarantine, (
            "Preserved an entry another writer added at "
            f"{path}; it remains at {quarantine}: {error}"
        )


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


def _quarantine_stage(root: Path) -> Path:
    """Move a verified stage to a private quarantine and return its path."""
    quarantine = root.parent / f".qs-discard-{secrets.token_hex(8)}"
    try:
        _rename._rename_no_replace(root, quarantine)
    except OSError as error:
        raise click.ClickException(
            f"Could not quarantine apply-owned staging at {root}: {error}"
        ) from error
    return quarantine


def _quarantine_payload_owned(
    quarantine: Path,
    verify_shape: Callable[[Path], bool] | None,
) -> tuple[str, str | None]:
    """Decide payload ownership after an inspection fault stopped cleanup.

    Returns ``owned`` for an unchanged stage, ``foreign`` for a completed
    proof that no longer matches, and ``unproven`` when the proof itself could
    not run.  An unproven stage keeps its marker so the next retry can decide,
    while a foreign stage has its marker revoked at the retained location.
    """
    if verify_shape is None:
        return "owned", None
    try:
        matches = verify_shape(quarantine)
    except click.ClickException as error:
        return "unproven", str(error)
    if matches:
        return "owned", None
    return "foreign", "the staged payload is no longer this operation's"


def _inspection_outcome(
    retained: Path,
    cause: str,
    verify_shape: Callable[[Path], bool] | None,
) -> _DiscardOutcome:
    """Return a cleanup outcome that keeps retry only for a proven payload."""
    state, proof = _quarantine_payload_owned(retained, verify_shape)
    if proof:
        cause = f"{cause}; {proof}"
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


def _quarantine_status(
    quarantine: Path,
    expected_identity: tuple[int, int],
    token: str | None,
    marker_name: str | None,
    verify_shape: Callable[[Path], bool] | None,
    root: Path,
) -> _DiscardOutcome:
    """Prove the moved stage is still ours, then remove only its payload.

    An unchanged owned stage keeps its marker when an inspection error stops
    cleanup, so ordinary retry can prove and remove it.  A confirmed mismatch,
    a replaced payload or a refused put-back leaves the stage where it actually
    is and reports it as no longer ours, never as something retry will delete.
    """

    def kept(cause: str, *, owned: bool) -> _DiscardOutcome:
        retained, put_back = _put_back_location(quarantine, root)
        if put_back:
            cause = f"{cause} {put_back}"
        return _DiscardOutcome(False, retained, owned=owned, cause=cause)

    def inspection(cause: str) -> _DiscardOutcome:
        retained, put_back = _put_back_location(quarantine, root)
        if put_back:
            cause = f"{cause} {put_back}"
        return _inspection_outcome(retained, cause, verify_shape)

    try:
        moved_info = os.lstat(quarantine)
    except FileNotFoundError:
        return _DiscardOutcome(True)
    except OSError as error:
        return _inspection_outcome(
            quarantine,
            f"Could not inspect apply-owned staging at {quarantine}: {error}",
            verify_shape,
        )
    if (
        not stat.S_ISDIR(moved_info.st_mode)
        or (moved_info.st_dev, moved_info.st_ino) != expected_identity
    ):
        return kept(
            "the quarantined entry no longer holds the checked stage",
            owned=False,
        )
    if token is not None and marker_name is not None:
        try:
            marker_token = _marker_token(
                _read_owner_marker_strict(quarantine, marker_name)
            )
        except click.ClickException as error:
            return inspection(str(error))
        if marker_token != token:
            return kept(
                "the ownership marker changed while the stage was quarantined",
                owned=False,
            )
    try:
        descriptor = os.open(
            quarantine,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
    except OSError as error:
        return inspection(
            f"Could not open apply-owned staging at {quarantine}: {error}"
        )
    try:
        try:
            verified_info = os.fstat(descriptor)
        except OSError as error:
            return inspection(
                f"Could not inspect apply-owned staging at {quarantine}: {error}"
            )
        if (verified_info.st_dev, verified_info.st_ino) != expected_identity:
            return kept(
                "the quarantined entry changed before removal",
                owned=False,
            )
        if verify_shape is not None:
            try:
                matches = verify_shape(quarantine)
            except click.ClickException as error:
                # Retry the proof at the retained location: a one-shot fault
                # keeps an unchanged stage retryable, a repeat or mismatch
                # excludes the payload.
                return inspection(str(error))
            if not matches:
                return kept("the staged payload changed", owned=False)
        try:
            os.fchmod(descriptor, 0o700)
        except OSError as error:
            return _DiscardOutcome(
                False,
                quarantine,
                owned=True,
                cause=f"Could not prepare apply-owned staging for removal: {error}",
            )
        try:
            _tree.remove_tree_at(descriptor, marker_name)
        except click.ClickException as error:
            return _DiscardOutcome(
                False,
                quarantine,
                owned=True,
                cause=f"Could not remove apply-owned staging: {error}",
            )
    finally:
        os.close(descriptor)
    try:
        os.rmdir(quarantine)
    except FileNotFoundError:
        return _DiscardOutcome(True)
    except OSError as error:
        return _DiscardOutcome(
            False,
            quarantine,
            owned=False,
            cause=f"Could not remove apply-owned staging: {error}",
        )
    return _DiscardOutcome(True)


def _discard_private_directory_status(
    root: Path,
    token: str | None = None,
    marker_name: str | None = None,
    identity: tuple[int, int] | None = None,
    verify_shape: Callable[[Path], bool] | None = None,
) -> _DiscardOutcome:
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
        if marker_name is None:
            return _DiscardOutcome(False)
        try:
            marker_token = _marker_token(_read_owner_marker_strict(root, marker_name))
        except click.ClickException as error:
            return _inspection_outcome(root, str(error), verify_shape)
        if marker_token != token:
            return _DiscardOutcome(
                False,
                root,
                owned=False,
                cause="the ownership marker is absent or no longer ours",
                uncertain=True,
            )
    try:
        root_info = os.lstat(root)
    except FileNotFoundError:
        return _DiscardOutcome(True)
    except OSError as error:
        return _inspection_outcome(
            root,
            f"Could not inspect apply-owned staging at {root}: {error}",
            verify_shape,
        )
    expected_identity = identity
    if expected_identity is None:
        expected_identity = (root_info.st_dev, root_info.st_ino)
    elif (root_info.st_dev, root_info.st_ino) != expected_identity:
        return _DiscardOutcome(
            False,
            root,
            owned=False,
            cause="the staging directory was replaced",
        )
    try:
        quarantine = _quarantine_stage(root)
    except click.ClickException as error:
        return _inspection_outcome(root, str(error), verify_shape)
    return _quarantine_status(
        quarantine,
        expected_identity,
        token,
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
    """Return whether a private build tree was removed.

    A caller that has no room to keep the retained location (an error path
    already re-raising its own failure) gets the cleanup cause here; a
    confirmed foreign replacement is reported only through the status form.
    """
    outcome = _discard_private_directory_status(
        root,
        token,
        marker_name,
        identity,
        verify_shape,
    )
    if outcome.removed:
        return True
    if outcome.cause is not None and outcome.owned and outcome.retained is not None:
        raise click.ClickException(
            f"Could not remove apply-owned staging at {outcome.retained}: "
            f"{outcome.cause}"
        )
    return False
