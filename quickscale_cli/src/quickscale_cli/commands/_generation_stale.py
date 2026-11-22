"""Stale apply-owned entry cleanup for the publication boundary.

Implementation detail of :mod:`quickscale_cli.commands._generation_private`.
These are the exact shapes publication creates: an empty probe (or one holding
only its empty ``source``/``destination`` children), an empty staging directory
before its marker exists, a staging directory holding one valid owner marker,
a staging directory holding that marker plus its rollback copy, a quarantine
holding one of those, and a prepared FIFO.  Another filesystem type under an
apply name, or a directory with any other payload, is preserved.
"""

from __future__ import annotations

import errno
import os
import re
import stat
from collections.abc import Callable
from pathlib import Path

import click

_OWNER_MARKER_PREFIX = ".qs-owner-"
_COPY_PAYLOAD = "copy"
_PROBE_NAME = re.compile(r"\.qs-probe-[0-9a-f]{16}\Z")
_PUBLISH_NAME = re.compile(r"\.qs-publish-[0-9a-f]{16}\Z")
_DISCARD_NAME = re.compile(r"\.qs-discard-[0-9a-f]{16}\Z")
_OWNER_NAME = re.compile(r"\.qs-owner-[0-9a-f]{12}\Z")
_OWNER_TOKEN = re.compile(r"[A-Za-z0-9_-]{22}\Z")
_FIFO_NAME = re.compile(r"\.qs-fifo-[0-9a-f]{16}\Z")

_Recognised = tuple[str, str | None, str | None]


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


def _valid_owner_token(token: str) -> bool:
    """Return whether *token* is the empty crash marker or a written token."""
    return token == "" or _OWNER_TOKEN.fullmatch(token) is not None


def _owned_marker(entry: Path) -> tuple[str, str] | None:
    """Return a valid marker name and token when the directory holds only it."""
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
    token = _read_owner_marker(entry, marker.name)
    if token is None or not _valid_owner_token(token):
        return None
    return marker.name, token


def _copy_stage_marker(entry: Path) -> tuple[str, str] | None:
    """Return the marker proof for one owner-marked rollback-copy stage.

    The stage is proven by its written token and the two exact children: the
    marker and the regular ``copy`` payload.  Any other payload, a symlink or
    an unreadable marker leaves the directory to its owner.
    """
    try:
        children = list(entry.iterdir())
    except OSError:
        return None
    markers = [child for child in children if _OWNER_NAME.fullmatch(child.name)]
    copies = [child for child in children if child.name == _COPY_PAYLOAD]
    if len(children) != 2 or len(markers) != 1 or len(copies) != 1:
        return None
    marker = markers[0]
    try:
        marker_info = os.lstat(marker)
        copy_info = os.lstat(copies[0])
    except OSError:
        return None
    if not stat.S_ISREG(marker_info.st_mode) or not stat.S_ISREG(copy_info.st_mode):
        return None
    token = _read_owner_marker(entry, marker.name)
    if token is None or _OWNER_TOKEN.fullmatch(token) is None:
        return None
    return marker.name, token


def _stale_apply_entry(entry: Path) -> _Recognised | None:
    """Return the shape and owner proof for a recognised stale apply entry.

    ``None`` means the entry is not apply-owned.  A rollback-copy stage is the
    exact ``.qs-publish-*`` directory whose valid marker is accompanied only
    by the regular ``copy`` payload.
    """
    try:
        if _FIFO_NAME.fullmatch(entry.name):
            info = os.lstat(entry)
            return ("fifo", None, None) if stat.S_ISFIFO(info.st_mode) else None
        if not entry.is_dir() or entry.is_symlink():
            return None
        if _PROBE_NAME.fullmatch(entry.name):
            return ("probe", None, None) if _empty_apply_shape(entry) else None
        if _PUBLISH_NAME.fullmatch(entry.name):
            marker = _owned_marker(entry)
            if marker is not None:
                return ("marker", *marker)
            copy_stage = _copy_stage_marker(entry)
            if copy_stage is not None:
                return ("copy_stage", *copy_stage)
            try:
                children = list(entry.iterdir())
            except OSError:
                return None
            return ("empty", None, None) if not children else None
        if _DISCARD_NAME.fullmatch(entry.name):
            marker = _owned_marker(entry)
            if marker is not None:
                return ("marker", *marker)
            copy_stage = _copy_stage_marker(entry)
            if copy_stage is not None:
                return ("copy_stage", *copy_stage)
            if _empty_apply_shape(entry):
                try:
                    has_children = any(entry.iterdir())
                except OSError:
                    return None
                return ("probe", None, None) if has_children else ("empty", None, None)
    except OSError:
        return None
    return None


def _stale_shape_still_matches(
    entry: Path,
    shape: str,
    marker_name: str | None,
    token: str | None,
) -> bool:
    """Re-prove the recognised shape on the object moved into quarantine."""
    try:
        if shape == "marker":
            if marker_name is None or token is None:
                return False
            return _owned_marker(entry) == (marker_name, token)
        if shape == "copy_stage":
            if marker_name is None or token is None:
                return False
            return _copy_stage_marker(entry) == (marker_name, token)
        if shape == "probe":
            return _empty_apply_shape(entry)
        if shape == "empty":
            return not any(entry.iterdir())
    except OSError:
        return False
    return False


def _read_owner_marker_strict(root: Path, marker_name: str) -> str | None:
    """Read a marker for cleanup, raising on an actual inspection failure."""
    marker = root / marker_name
    try:
        info = os.lstat(marker)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise click.ClickException(
            f"Could not inspect the ownership marker at {marker}: {error}"
        ) from error
    if not stat.S_ISREG(info.st_mode):
        return None
    try:
        descriptor = os.open(marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise click.ClickException(
            f"Could not open the ownership marker at {marker}: {error}"
        ) from error
    try:
        try:
            return os.read(descriptor, 256).decode("utf-8", "replace")
        except OSError as error:
            raise click.ClickException(
                f"Could not read the ownership marker at {marker}: {error}"
            ) from error
    finally:
        os.close(descriptor)


def _inspection_failure(error: OSError, what: str) -> bool:
    """Return False for a shape mismatch, raise for a real inspection error."""
    if error.errno in (errno.ENOENT, errno.ENOTDIR):
        return False
    raise click.ClickException(f"Could not inspect {what}: {error}") from error


def _shape_matches_at(
    dir_fd: int,
    shape: str,
    marker_name: str | None,
    token: str | None,
) -> bool:
    """Re-prove a recognised shape using descriptor-relative operations."""
    try:
        names = os.listdir(dir_fd)
    except OSError as error:
        return _inspection_failure(error, "the staged directory")
    if shape == "empty":
        return not names
    if shape == "probe":
        if not set(names) <= {"source", "destination"}:
            return False
        for name in names:
            try:
                child_fd = os.open(
                    name,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=dir_fd,
                )
            except OSError as error:
                return _inspection_failure(error, f"the staged entry {name}")
            try:
                try:
                    if os.listdir(child_fd):
                        return False
                except OSError as error:
                    return _inspection_failure(
                        error,
                        f"the staged entry {name}",
                    )
            finally:
                os.close(child_fd)
        return True
    if shape not in {"marker", "copy_stage"}:
        return False
    if marker_name is None or token is None:
        return False
    expected = {marker_name} if shape == "marker" else {marker_name, _COPY_PAYLOAD}
    if set(names) != expected:
        return False
    try:
        marker_info = os.stat(marker_name, dir_fd=dir_fd, follow_symlinks=False)
        marker_fd = os.open(
            marker_name,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=dir_fd,
        )
    except OSError as error:
        return _inspection_failure(error, "the staged marker")
    try:
        if not stat.S_ISREG(marker_info.st_mode):
            return False
        try:
            if os.read(marker_fd, 256).decode("utf-8", "replace") != token:
                return False
        except OSError as error:
            raise click.ClickException(
                f"Could not read the staged marker: {error}"
            ) from error
    finally:
        os.close(marker_fd)
    if shape == "copy_stage":
        try:
            copy_info = os.stat(
                _COPY_PAYLOAD,
                dir_fd=dir_fd,
                follow_symlinks=False,
            )
        except OSError as error:
            return _inspection_failure(error, "the staged copy")
        if not stat.S_ISREG(copy_info.st_mode):
            return False
    return True


def _unlink_at(dir_fd: int, name: str) -> bool:
    """Unlink one entry through the admitted target descriptor."""
    try:
        os.unlink(name, dir_fd=dir_fd)
    except OSError:
        return False
    return True


def _bound_directory(descriptor: int) -> Path | None:
    """Return the traversable descriptor alias, or None on hosts without one.

    Linux exposes ``/dev/fd/<fd>`` as a directory alias; macOS exposes a
    descriptor-duplication device at the same path, which cannot be traversed.
    """
    try:
        bound = Path(f"/dev/fd/{descriptor}")
        return bound if bound.is_dir() else None
    except OSError:
        return None


def _path_identity(path: Path) -> tuple[int, int]:
    """Return the identity of a path without following a replaced symlink."""
    info = os.stat(path, follow_symlinks=False)
    return info.st_dev, info.st_ino


def _unlink_stale_fifo(root: Path, identity: tuple[int, int]) -> bool:
    """Unlink a verified apply-owned FIFO without leaving a quarantine."""
    try:
        info = os.lstat(root)
    except OSError:
        return False
    if (info.st_dev, info.st_ino) != identity or not stat.S_ISFIFO(info.st_mode):
        return False
    try:
        os.unlink(root)
    except OSError:
        return False
    return True


def _remove_stale_entry(
    descriptor: int,
    output_path: Path,
    entry: Path,
    path_bound: bool,
    classify: Callable[[Path], _Recognised | None],
    discard_directory: Callable[..., bool],
    discard_directory_at: Callable[
        [int, str, str, str | None, str | None, tuple[int, int]],
        bool,
    ],
    discard_fifo: Callable[[Path, tuple[int, int]], bool],
    shape_matches: Callable[[Path, str, str | None, str | None], bool],
) -> None:
    """Classify and remove one stale entry through the selected binding."""
    display = output_path / entry.name
    try:
        info = os.lstat(entry)
    except OSError:
        return
    identity = (info.st_dev, info.st_ino)
    recognised = classify(entry)
    if recognised is None:
        return
    shape, marker_name, token = recognised
    marker = token if shape in {"marker", "copy_stage"} else None
    marker_key = marker_name if shape in {"marker", "copy_stage"} else None
    if path_bound:
        if shape == "fifo":
            try:
                fifo_info = os.lstat(entry.name, dir_fd=descriptor)
            except OSError:
                fifo_info = None
            removed = (
                fifo_info is not None
                and (fifo_info.st_dev, fifo_info.st_ino) == identity
                and stat.S_ISFIFO(fifo_info.st_mode)
                and _unlink_at(descriptor, entry.name)
            )
        else:
            removed = discard_directory_at(
                descriptor,
                entry.name,
                shape,
                marker_key,
                marker,
                identity,
            )
        if not removed:
            raise click.ClickException(
                "Could not remove apply-owned staging left by an "
                f"interrupted run: {display}. Re-run 'quickscale apply' "
                "or remove it manually."
            )
        return
    if shape == "fifo":
        removed = discard_fifo(entry, identity)
        if not removed or os.path.lexists(entry):
            raise click.ClickException(
                "Could not remove apply-owned staging left by an "
                f"interrupted run: {display}. Re-run 'quickscale apply' "
                "or remove it manually."
            )
        return
    removed = discard_directory(
        entry,
        marker,
        marker_key,
        identity=identity,
        verify_shape=lambda candidate, shape=shape, marker_name=marker_name, token=token: (
            shape_matches(candidate, shape, marker_name, token)
        ),
    )
    if not removed or os.path.lexists(entry):
        raise click.ClickException(
            "Could not remove apply-owned staging left by an interrupted "
            f"run: {display} (or its .qs-discard-* quarantine). Re-run "
            "'quickscale apply' or remove it manually."
        )


def remove_stale_apply_staging(
    output_path: Path,
    verify: Callable[[], None] | None = None,
    expected_identity: tuple[int, int] | None = None,
    *,
    classify: Callable[[Path], _Recognised | None],
    discard_directory: Callable[..., bool],
    discard_directory_at: Callable[
        [int, str, str, str | None, str | None, tuple[int, int]],
        bool,
    ],
    discard_fifo: Callable[[Path, tuple[int, int]], bool],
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
    except OSError:
        return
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
                raise click.ClickException(
                    f"Could not bind the apply target for cleanup: {output_path}: {error}"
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
                shape_matches,
            )
    finally:
        os.close(descriptor)
