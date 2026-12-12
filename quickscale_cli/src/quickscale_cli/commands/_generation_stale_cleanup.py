"""Stale apply-owned entry cleanup for the publication boundary.

Implementation detail of :mod:`quickscale_cli.commands._generation_stale`.
These helpers classify, quarantine and remove the probe, staging, copy and
FIFO entries an interrupted apply leaves behind, keeping the true retained
location and ownership state in every diagnostic.
"""

from __future__ import annotations

import os
import secrets
import stat
from collections.abc import Callable
from pathlib import Path

import click

from quickscale_cli.commands._generation_stale import (
    _DISCARD_NAME,
    _DiscardOutcome,
    _Recognised,
    _bound_directory,
    _marker_token,
    _path_identity,
    _read_owner_marker_strict,
)


def _retained_path(output_path: Path, entry: Path, retained: Path | None) -> Path:
    """Resolve where a stage actually remains for the operator diagnostic."""
    if retained is None:
        return output_path / entry.name
    return retained if retained.is_absolute() else output_path / retained


def _revoke_marker_path(
    root: Path,
    marker_name: str,
    token: str,
) -> str | None:
    """Revoke our marker by path, returning a failure detail when it remains."""
    try:
        content = _read_owner_marker_strict(root, marker_name)
    except click.ClickException as error:
        return str(error)
    if content is None or _marker_token(content) != token:
        return None
    marker = root / marker_name
    try:
        os.unlink(marker)
        return None
    except OSError as error:
        unlink = str(error)
    try:
        os.rename(marker, root / f".qs-released-{secrets.token_hex(8)}")
        return None
    except OSError as error:
        return f"{unlink}; {error}"


def _revoke_marker_at(
    dir_fd: int,
    stage_name: str,
    marker_name: str,
    token: str,
) -> str | None:
    """Revoke our marker through the admitted target descriptor."""
    try:
        stage_fd = os.open(
            stage_name,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            dir_fd=dir_fd,
        )
    except OSError as error:
        return f"could not open the retained stage: {error}"
    try:
        try:
            marker_fd = os.open(
                marker_name,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=stage_fd,
            )
        except FileNotFoundError:
            return None
        except OSError as error:
            return f"could not inspect the ownership marker: {error}"
        try:
            try:
                content = os.read(marker_fd, 256).decode("utf-8", "replace")
            except OSError as error:
                return f"could not read the ownership marker: {error}"
        finally:
            os.close(marker_fd)
        if _marker_token(content) != token:
            return None
        try:
            os.unlink(marker_name, dir_fd=stage_fd)
            return None
        except OSError as error:
            return f"could not remove the ownership marker: {error}"
    finally:
        os.close(stage_fd)


def _raise_retained_stage(
    output_path: Path,
    entry: Path,
    outcome: _DiscardOutcome,
    *,
    revoke: Callable[[Path], str | None] | None = None,
) -> None:
    """Abort cleanup naming the retained location and who owns it now."""
    retained = _retained_path(output_path, entry, outcome.retained)
    detail = str(retained)
    if outcome.cause:
        detail = f"{detail}: {outcome.cause}"
    if outcome.uncertain:
        action = "Inspect the retained stage before running apply again."
    elif outcome.owned:
        action = "Re-run 'quickscale apply' to remove it."
    else:
        if revoke is not None:
            failure = revoke(retained)
            if failure:
                detail = (
                    f"{detail}; the ownership marker could not be revoked: {failure}"
                )
            else:
                detail = f"{detail}; its ownership marker was released"
        action = "Manual inspection is required."
    raise click.ClickException(
        "Could not remove apply-owned staging left by an interrupted run: "
        f"{detail}. {action}"
    )


def _entry_identity(entry: Path, display: Path) -> tuple[int, int] | None:
    """Record the entry's inode, treating absence as a completed cleanup."""
    try:
        info = os.lstat(entry)
    except FileNotFoundError:
        return None
    except OSError as error:
        cause = str(error).replace(str(entry), str(display))
        cause = cause.replace(str(entry.parent), str(display.parent))
        raise click.ClickException(
            f"Could not inspect apply-owned staging at {display}: {cause}"
        ) from error
    return info.st_dev, info.st_ino


def _classify_entry(
    entry: Path,
    display: Path,
    path_bound: bool,
    output_path: Path,
    classify: Callable[[Path], _Recognised | None],
) -> _Recognised | None:
    """Classify one entry, remapping a descriptor alias in its cause."""
    try:
        return classify(entry)
    except click.ClickException as error:
        message = str(error)
        if not path_bound:
            message = message.replace(str(entry), str(display))
            message = message.replace(str(entry.parent), str(output_path))
        raise click.ClickException(
            f"{message} The retained stage is {display}."
        ) from error


def _remove_fifo_entry(
    descriptor: int,
    output_path: Path,
    entry: Path,
    path_bound: bool,
    identity: tuple[int, int],
    discard_fifo: Callable[[Path, tuple[int, int]], _DiscardOutcome],
    discard_fifo_at: Callable[[int, str, tuple[int, int]], _DiscardOutcome] | None,
) -> None:
    """Remove one prepared FIFO through the selected binding.

    The path-bound fallback quarantines through the admitted descriptor; the
    alias binding quarantines through the traversable descriptor path.  Both
    re-prove the moved inode before removal and report the real retained stage.
    """
    if path_bound:
        if discard_fifo_at is None:
            raise click.ClickException(
                "Could not remove apply-owned staging: the FIFO cleanup has no "
                "descriptor binding."
            )
        outcome = discard_fifo_at(descriptor, entry.name, identity)
        if outcome.removed:
            return
        _raise_retained_stage(output_path, entry, outcome)
    outcome = discard_fifo(entry, identity)
    if outcome.removed:
        return
    _raise_retained_stage(
        output_path,
        entry,
        _real_entry_path(output_path, entry, outcome, path_bound),
    )


def _real_entry_path(
    output_path: Path,
    entry: Path,
    outcome: _DiscardOutcome,
    path_bound: bool,
) -> _DiscardOutcome:
    """Map a descriptor alias back to the operator path under the target."""
    if path_bound:
        return outcome
    real_entry = output_path / entry.name
    cause = outcome.cause
    if cause:
        cause = cause.replace(str(entry), str(real_entry))
        cause = cause.replace(str(entry.parent), str(output_path))
    retained = outcome.retained
    if retained is not None and retained.parent == entry.parent:
        retained = output_path / retained.name
    return _DiscardOutcome(
        False,
        retained,
        owned=outcome.owned,
        cause=cause,
        uncertain=outcome.uncertain,
    )


def _remove_directory_entry(
    descriptor: int,
    output_path: Path,
    entry: Path,
    path_bound: bool,
    identity: tuple[int, int],
    shape: str,
    marker_name: str | None,
    token: str | None,
    discard_directory: Callable[..., _DiscardOutcome],
    discard_directory_at: Callable[
        [int, str, str, str | None, str | None, tuple[int, int]],
        _DiscardOutcome,
    ],
    shape_matches: Callable[[Path, str, str | None, str | None], bool],
) -> None:
    """Remove one recognised staging directory through the selected binding."""
    marker_shapes = {"marker", "copy_stage", "fifo_stage"}
    marker = token if shape in marker_shapes else None
    marker_key = marker_name if shape in marker_shapes else None
    real_entry = output_path / entry.name

    def revoke(retained: Path) -> str | None:
        if marker_key is None or marker is None:
            return None
        if path_bound:
            return _revoke_marker_at(descriptor, retained.name, marker_key, marker)
        target = retained
        if retained.parent == output_path:
            target = entry.parent / retained.name
        failure = _revoke_marker_path(target, marker_key, marker)
        if failure:
            failure = failure.replace(str(entry), str(real_entry))
            failure = failure.replace(str(entry.parent), str(output_path))
        return failure

    if path_bound:
        outcome = discard_directory_at(
            descriptor,
            entry.name,
            shape,
            marker_key,
            marker,
            identity,
        )
        if outcome.removed:
            return
        _raise_retained_stage(output_path, entry, outcome, revoke=revoke)
    outcome = discard_directory(
        entry,
        marker,
        marker_key,
        identity=identity,
        verify_shape=lambda candidate, shape=shape, marker_name=marker_name, token=token: (
            shape_matches(candidate, shape, marker_name, token)
        ),
    )
    if outcome.removed and not os.path.lexists(entry):
        return
    if outcome.removed:
        outcome = _DiscardOutcome(
            False,
            Path(entry.name),
            owned=False,
            cause="a new entry appeared at the staging name",
        )
    _raise_retained_stage(
        output_path,
        entry,
        _real_entry_path(output_path, entry, outcome, path_bound),
        revoke=revoke,
    )


def _recover_stage_permissions(descriptor: int, entry: Path) -> None:
    """Restore traversal on an apply-named quarantine the cleanup admitted.

    A crash or an inherited default ACL can leave a ``.qs-discard-*``
    directory owner-write/execute only.  This runs only under the admitted
    cleanup, after the entry identity is recorded, and changes no content;
    classification still decides whether the stage is this operation's.
    """
    if not _DISCARD_NAME.fullmatch(entry.name):
        return
    try:
        info = os.lstat(entry.name, dir_fd=descriptor)
    except OSError:
        return
    if not stat.S_ISDIR(info.st_mode):
        return
    try:
        stage_fd = os.open(
            entry.name,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            dir_fd=descriptor,
        )
    except PermissionError:
        try:
            os.chmod(entry.name, 0o700, dir_fd=descriptor)
        except OSError:
            pass
        return
    except OSError:
        return
    try:
        os.close(stage_fd)
    except OSError:
        pass


def _remove_stale_entry(
    descriptor: int,
    output_path: Path,
    entry: Path,
    path_bound: bool,
    classify: Callable[[Path], _Recognised | None],
    discard_directory: Callable[..., _DiscardOutcome],
    discard_directory_at: Callable[
        [int, str, str, str | None, str | None, tuple[int, int]],
        _DiscardOutcome,
    ],
    discard_fifo: Callable[[Path, tuple[int, int]], _DiscardOutcome],
    discard_fifo_at: Callable[[int, str, tuple[int, int]], _DiscardOutcome] | None,
    shape_matches: Callable[[Path, str, str | None, str | None], bool],
) -> None:
    """Classify and remove one stale entry through the selected binding."""
    display = output_path / entry.name
    identity = _entry_identity(entry, display)
    if identity is None:
        return
    _recover_stage_permissions(descriptor, entry)
    recognised = _classify_entry(entry, display, path_bound, output_path, classify)
    if recognised is None:
        return
    shape, marker_name, token = recognised
    if shape == "fifo":
        _remove_fifo_entry(
            descriptor,
            output_path,
            entry,
            path_bound,
            identity,
            discard_fifo,
            discard_fifo_at,
        )
        return
    _remove_directory_entry(
        descriptor,
        output_path,
        entry,
        path_bound,
        identity,
        shape,
        marker_name,
        token,
        discard_directory,
        discard_directory_at,
        shape_matches,
    )


def remove_stale_apply_staging(
    output_path: Path,
    verify: Callable[[], None] | None = None,
    expected_identity: tuple[int, int] | None = None,
    *,
    classify: Callable[[Path], _Recognised | None],
    discard_directory: Callable[..., _DiscardOutcome],
    discard_directory_at: Callable[
        [int, str, str, str | None, str | None, tuple[int, int]],
        _DiscardOutcome,
    ],
    discard_fifo: Callable[[Path, tuple[int, int]], _DiscardOutcome],
    discard_fifo_at: Callable[[int, str, tuple[int, int]], _DiscardOutcome] | None,
    shape_matches: Callable[[Path, str, str | None, str | None], bool],
) -> None:
    """Remove apply-owned probe, staging and copy entries left by a cancelled run.

    The admitted project directory is opened once and every inspection and
    quarantine goes through that descriptor, so replacing the public pathname
    cannot redirect cleanup into a successor.  The entry identity is recorded
    before classification and the recognised shape is re-proved after the
    atomic quarantine rename.
    """
    try:
        descriptor = os.open(
            output_path,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
    except OSError as error:
        raise click.ClickException(
            "Could not inspect the apply target for cleanup: "
            f"{output_path}: {error}. Re-run 'quickscale apply' once the "
            "target is readable."
        ) from error
    try:
        directory_info = os.fstat(descriptor)
        if (
            expected_identity is not None
            and (
                directory_info.st_dev,
                directory_info.st_ino,
            )
            != expected_identity
        ):
            raise click.ClickException(
                "The apply target changed while apply prepared its publication: "
                f"{output_path}. Re-run 'quickscale apply'."
            )
        bound = _bound_directory(descriptor)
        if bound is not None:
            try:
                entries = list(bound.iterdir())
            except OSError as error:
                cause = str(error).replace(str(bound), str(output_path))
                raise click.ClickException(
                    f"Could not bind the apply target for cleanup: "
                    f"{output_path}: {cause}"
                ) from error
            path_bound = False
        else:
            try:
                names = os.listdir(descriptor)
            except OSError:
                names = os.listdir(output_path)
            entries = [output_path / name for name in names]
            path_bound = True
        for entry in entries:
            if verify is not None:
                verify()
            if path_bound and expected_identity is not None:
                try:
                    current_identity = _path_identity(output_path)
                except OSError as error:
                    raise click.ClickException(
                        "The apply target changed while apply prepared its "
                        f"publication: {output_path}. Re-run 'quickscale apply'."
                    ) from error
                if current_identity != expected_identity:
                    raise click.ClickException(
                        "The apply target changed while apply prepared its "
                        f"publication: {output_path}. Re-run 'quickscale apply'."
                    )
            _remove_stale_entry(
                descriptor,
                output_path,
                entry,
                path_bound,
                classify,
                discard_directory,
                discard_directory_at,
                discard_fifo,
                discard_fifo_at,
                shape_matches,
            )
    finally:
        os.close(descriptor)
