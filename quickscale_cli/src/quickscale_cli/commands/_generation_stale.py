"""Stale apply-owned entry cleanup for the publication boundary.

Implementation detail of :mod:`quickscale_cli.commands._generation_private`.
These are the exact shapes publication creates: an empty probe (or one holding
only its empty ``source``/``destination`` children), an empty staging directory
before its marker exists, a staging directory holding one valid owner marker,
a staging directory holding that marker plus its rollback copy, a quarantine
holding one of those, a quarantine holding an owner-marked prepared FIFO with
its recorded inode, and a prepared FIFO.  Another filesystem type under an
apply name, or a directory with any other payload, is preserved.
"""

from __future__ import annotations

import errno
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

import click

_OWNER_MARKER_PREFIX = ".qs-owner-"
_COPY_PAYLOAD = "copy"
_FIFO_PAYLOAD = "fifo"
_PROBE_NAME = re.compile(r"\.qs-probe-[0-9a-f]{16}\Z")
_PUBLISH_NAME = re.compile(r"\.qs-publish-[0-9a-f]{16}\Z")
_DISCARD_NAME = re.compile(r"\.qs-discard-[0-9a-f]{16}\Z")
_OWNER_NAME = re.compile(r"\.qs-owner-[0-9a-f]{12}\Z")
_OWNER_TOKEN = re.compile(r"[A-Za-z0-9_-]{22}\Z")
_FIFO_NAME = re.compile(r"\.qs-fifo-[0-9a-f]{16}\Z")

_Recognised = tuple[str, str | None, str | None]


class _OwnerMarkerChanged(click.ClickException):
    """The ownership marker path was replaced between inspection and read."""


class _FdHandle:
    """Own one descriptor until it is closed exactly once."""

    def __init__(self) -> None:
        self.descriptor = -1

    def adopt(self, descriptor: int) -> None:
        self.descriptor = descriptor

    def close(self) -> str | None:
        if self.descriptor < 0:
            return None
        descriptor = self.descriptor
        self.descriptor = -1
        try:
            os.close(descriptor)
        except OSError as error:
            return str(error)
        return None


@dataclass(frozen=True)
class _DiscardOutcome:
    """Where one private staging entry actually remains after cleanup.

    ``removed`` means the entry is gone.  Otherwise ``retained`` is the path or
    entry name where it really is (relative when the descriptor fallback
    produced it), ``owned`` says whether its ownership marker still belongs to
    this operation -- so ordinary retry may remove it -- and ``cause`` carries
    the inspection or removal error that stopped cleanup.
    """

    removed: bool
    retained: Path | None = None
    owned: bool = False
    cause: str | None = None
    uncertain: bool = False


def _read_owner_marker(root: Path, marker_name: str) -> str | None:
    """Read the private owner token, refusing a symlink or non-regular marker.

    The opened descriptor must still hold the inode the path inspection saw,
    so a marker replaced after that inspection reads as absent.
    """
    marker = root / marker_name
    try:
        info = os.lstat(marker)
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    try:
        descriptor = os.open(
            marker,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
        )
    except OSError:
        return None
    try:
        try:
            opened = os.fstat(descriptor)
        except OSError:
            return None
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            return None
        return os.read(descriptor, 256).decode("utf-8", "replace")
    finally:
        os.close(descriptor)


def _empty_apply_shape(entry: Path) -> bool:
    """Return whether the directory is empty or holds empty probe children.

    A real inspection error raises, so cleanup preserves an unchanged owned
    entry with a diagnostic instead of mistaking it for a foreign one.
    """
    try:
        children = list(entry.iterdir())
    except FileNotFoundError:
        return False
    except OSError as error:
        raise click.ClickException(
            f"Could not inspect the staged entry at {entry}: {error}"
        ) from error
    if not children:
        return True
    if not {child.name for child in children} <= {"source", "destination"}:
        return False
    for child in children:
        if not child.is_dir() or child.is_symlink():
            return False
        try:
            if any(child.iterdir()):
                return False
        except FileNotFoundError:
            return False
        except OSError as error:
            raise click.ClickException(
                f"Could not inspect the staged entry at {child}: {error}"
            ) from error
    return True


def _valid_owner_token(token: str) -> bool:
    """Return whether *token* is the empty crash marker or a written token."""
    return token == "" or _OWNER_TOKEN.fullmatch(token) is not None


def _marker_token(content: str | None) -> str | None:
    """Return the token part of a marker that may also record a copy identity."""
    if content is None:
        return None
    return content.partition("\n")[0]


def _marker_copy_identity(content: str | None) -> tuple[int, int] | None:
    """Return the copy inode a marker records, when it records one."""
    if content is None:
        return None
    _, _, detail = content.partition("\n")
    if not detail:
        return None
    device, _, inode = detail.partition(":")
    try:
        return int(device), int(inode)
    except ValueError:
        return None


def _stage_children(entry: Path) -> list[Path]:
    """List one staging entry, keeping absence apart from an inspection error."""
    try:
        return list(entry.iterdir())
    except FileNotFoundError:
        return []
    except OSError as error:
        raise click.ClickException(
            f"Could not inspect the staged entry at {entry}: {error}"
        ) from error


def _owned_marker(entry: Path) -> tuple[str, str] | None:
    """Return a valid marker name and token when the directory holds only it."""
    children = _stage_children(entry)
    if len(children) != 1:
        return None
    marker = children[0]
    if not _OWNER_NAME.fullmatch(marker.name):
        return None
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
    token = _marker_token(_read_owner_marker_strict(entry, marker.name))
    if token is None or not _valid_owner_token(token):
        return None
    return marker.name, token


def _copy_stage_marker(entry: Path) -> tuple[str, str] | None:
    """Return the marker proof for one owner-marked rollback-copy stage.

    The stage is proven by its written token and the two exact children: the
    marker and the regular ``copy`` payload.  Any other payload, a symlink or
    a missing marker leaves the directory to its owner; an inspection error
    raises so the caller can preserve the stage instead of excluding it.
    """
    children = _stage_children(entry)
    markers = [child for child in children if _OWNER_NAME.fullmatch(child.name)]
    copies = [child for child in children if child.name == _COPY_PAYLOAD]
    if len(children) != 2 or len(markers) != 1 or len(copies) != 1:
        return None
    marker = markers[0]
    try:
        marker_info = os.lstat(marker)
        copy_info = os.lstat(copies[0])
    except FileNotFoundError:
        return None
    except OSError as error:
        raise click.ClickException(
            f"Could not inspect the staged entry at {entry}: {error}"
        ) from error
    if not stat.S_ISREG(marker_info.st_mode) or not stat.S_ISREG(copy_info.st_mode):
        return None
    content = _read_owner_marker_strict(entry, marker.name)
    token = _marker_token(content)
    if token is None or _OWNER_TOKEN.fullmatch(token) is None:
        return None
    if _marker_copy_identity(content) is None:
        # A stage without a recorded copy inode cannot be proved ours on
        # retry; leave it to its owner instead of deleting a replacement.
        return None
    return marker.name, token


def _fifo_stage_marker(entry: Path) -> tuple[str, str] | None:
    """Return the marker proof for one owner-marked quarantined FIFO.

    The stage is proven by its written token, a complete recorded identity and
    the two exact children: the marker and one FIFO payload.  A same-type
    replacement is still classified so the removal proof can reject its inode;
    a missing record, a malformed marker or another payload shape leaves the
    directory to its owner.
    """
    children = _stage_children(entry)
    markers = [child for child in children if _OWNER_NAME.fullmatch(child.name)]
    payloads = [child for child in children if child.name == _FIFO_PAYLOAD]
    if len(children) != 2 or len(markers) != 1 or len(payloads) != 1:
        return None
    marker = markers[0]
    try:
        marker_info = os.lstat(marker)
        payload_info = os.lstat(payloads[0])
    except FileNotFoundError:
        return None
    except OSError as error:
        raise click.ClickException(
            f"Could not inspect the staged entry at {entry}: {error}"
        ) from error
    if not stat.S_ISREG(marker_info.st_mode) or not stat.S_ISFIFO(payload_info.st_mode):
        return None
    content = _read_owner_marker_strict(entry, marker.name)
    token = _marker_token(content)
    if token is None or _OWNER_TOKEN.fullmatch(token) is None:
        return None
    recorded = _marker_copy_identity(content)
    if recorded is None:
        # Without a recorded inode a retry cannot prove the payload, so the
        # stage stays with its owner instead of deleting a replacement.
        return None
    if content != f"{token}\n{recorded[0]}:{recorded[1]}":
        # Only the exact writer-emitted record proves this stage; padding or
        # extra content keeps the directory out of retry.
        return None
    return marker.name, token


def _copy_stage_token_matches(
    entry: Path,
    marker_name: str,
    token: str,
) -> bool:
    """Prove marker+regular-copy shape and token without a recorded inode."""
    children = _stage_children(entry)
    markers = [child for child in children if _OWNER_NAME.fullmatch(child.name)]
    copies = [child for child in children if child.name == _COPY_PAYLOAD]
    if len(children) != 2 or len(markers) != 1 or len(copies) != 1:
        return False
    if markers[0].name != marker_name:
        return False
    try:
        marker_info = os.lstat(markers[0])
        copy_info = os.lstat(copies[0])
    except FileNotFoundError:
        return False
    except OSError as error:
        raise click.ClickException(
            f"Could not inspect the staged entry at {entry}: {error}"
        ) from error
    if not stat.S_ISREG(marker_info.st_mode) or not stat.S_ISREG(copy_info.st_mode):
        return False
    content = _read_owner_marker_strict(entry, marker_name)
    return _marker_token(content) == token


def _stale_apply_entry(entry: Path) -> _Recognised | None:
    """Return the shape and owner proof for a recognised stale apply entry.

    ``None`` means the entry is not apply-owned.  A rollback-copy stage is the
    exact ``.qs-publish-*`` directory whose valid marker is accompanied only
    by the regular ``copy`` payload.  A real inspection error raises so the
    caller preserves the entry with a diagnostic instead of excluding it.
    """
    if _FIFO_NAME.fullmatch(entry.name):
        try:
            info = os.lstat(entry)
        except FileNotFoundError:
            return None
        except OSError as error:
            raise click.ClickException(
                f"Could not inspect the staged FIFO at {entry}: {error}"
            ) from error
        return ("fifo", None, None) if stat.S_ISFIFO(info.st_mode) else None
    if entry.is_symlink() or not entry.is_dir():
        return None
    if _PROBE_NAME.fullmatch(entry.name):
        return ("probe", None, None) if _empty_apply_shape(entry) else None
    if not (_PUBLISH_NAME.fullmatch(entry.name) or _DISCARD_NAME.fullmatch(entry.name)):
        return None
    children = _stage_children(entry)
    marker = _owned_marker(entry)
    if marker is not None:
        return ("marker", *marker)
    copy_stage = _copy_stage_marker(entry)
    if copy_stage is not None:
        return ("copy_stage", *copy_stage)
    if _DISCARD_NAME.fullmatch(entry.name):
        fifo_stage = _fifo_stage_marker(entry)
        if fifo_stage is not None:
            return ("fifo_stage", *fifo_stage)
    if _PUBLISH_NAME.fullmatch(entry.name):
        return ("empty", None, None) if not children else None
    if _empty_apply_shape(entry):
        return ("probe", None, None) if children else ("empty", None, None)
    return None


def _stale_shape_still_matches(
    entry: Path,
    shape: str,
    marker_name: str | None,
    token: str | None,
) -> bool:
    """Re-prove the recognised shape on the object moved into quarantine."""
    if shape == "marker":
        if marker_name is None or token is None:
            return False
        return _owned_marker(entry) == (marker_name, token)
    if shape in {"copy_stage", "fifo_stage"}:
        if marker_name is None or token is None:
            return False
        check = _copy_stage_marker if shape == "copy_stage" else _fifo_stage_marker
        if check(entry) != (marker_name, token):
            return False
        recorded = _marker_copy_identity(_read_owner_marker_strict(entry, marker_name))
        if recorded is None:
            return False
        payload = _COPY_PAYLOAD if shape == "copy_stage" else _FIFO_PAYLOAD
        try:
            info = os.lstat(entry / payload)
        except FileNotFoundError:
            return False
        except OSError as error:
            raise click.ClickException(
                f"Could not inspect the staged payload at {entry}: {error}"
            ) from error
        if shape == "copy_stage":
            matches_type = stat.S_ISREG(info.st_mode)
        else:
            matches_type = stat.S_ISFIFO(info.st_mode)
        return matches_type and (info.st_dev, info.st_ino) == recorded
    if shape == "probe":
        return _empty_apply_shape(entry)
    if shape == "empty":
        try:
            return not any(entry.iterdir())
        except FileNotFoundError:
            return True
        except OSError as error:
            raise click.ClickException(
                f"Could not inspect the staged entry at {entry}: {error}"
            ) from error
    return False


def _read_owner_marker_strict(root: Path, marker_name: str) -> str | None:
    """Read a marker for cleanup, raising on an inspection failure.

    A marker replaced between the path inspection and the read raises
    :class:`_OwnerMarkerChanged`, so classification preserves the stage and a
    revocation reports the marker as not released instead of succeeding.
    """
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
        descriptor = os.open(
            marker,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
        )
    except FileNotFoundError:
        return None
    except OSError as error:
        raise click.ClickException(
            f"Could not open the ownership marker at {marker}: {error}"
        ) from error
    try:
        try:
            opened = os.fstat(descriptor)
        except OSError as error:
            raise click.ClickException(
                f"Could not inspect the ownership marker at {marker}: {error}"
            ) from error
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            raise _OwnerMarkerChanged(
                "The ownership marker at "
                f"{marker} changed while it was read; it was not released."
            )
        content = os.read(descriptor, 256).decode("utf-8", "replace")
    except OSError as error:
        try:
            os.close(descriptor)
        except OSError:
            pass
        raise click.ClickException(
            f"Could not read the ownership marker at {marker}: {error}"
        ) from error
    except BaseException:
        try:
            os.close(descriptor)
        except OSError:
            pass
        raise
    try:
        os.close(descriptor)
    except OSError as error:
        raise click.ClickException(
            f"Could not close the ownership marker at {marker}: {error}"
        ) from error
    return content


def _inspection_failure(error: OSError, what: str) -> bool:
    """Return False for a shape mismatch, raise for a real inspection error."""
    if error.errno in (errno.ENOENT, errno.ENOTDIR):
        return False
    raise click.ClickException(f"Could not inspect {what}: {error}") from error


def _empty_or_probe_matches_at(dir_fd: int, shape: str) -> bool:
    """Re-prove an empty or probe-shaped directory through the descriptor."""
    try:
        names = os.listdir(dir_fd)
    except OSError as error:
        return _inspection_failure(error, "the staged directory")
    if shape == "empty":
        return not names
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
                return _inspection_failure(error, f"the staged entry {name}")
        finally:
            try:
                os.close(child_fd)
            except OSError as error:
                raise click.ClickException(
                    f"Could not close the staged entry {name}: {error}"
                ) from error
    return True


def _staged_marker_content_at(dir_fd: int, marker_name: str) -> str | None:
    """Read one staged marker through the admitted descriptor."""
    try:
        marker_info = os.stat(marker_name, dir_fd=dir_fd, follow_symlinks=False)
        marker_fd = os.open(
            marker_name,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=dir_fd,
        )
    except OSError as error:
        _inspection_failure(error, "the staged marker")
        return None
    try:
        if not stat.S_ISREG(marker_info.st_mode):
            return None
        try:
            return os.read(marker_fd, 256).decode("utf-8", "replace")
        except OSError as error:
            raise click.ClickException(
                f"Could not read the staged marker: {error}"
            ) from error
    finally:
        try:
            os.close(marker_fd)
        except OSError as error:
            raise click.ClickException(
                f"Could not close the staged marker: {error}"
            ) from error


def _staged_payload_matches_at(
    dir_fd: int,
    shape: str,
    token: str,
    content: str,
) -> bool:
    """Prove the staged payload type and its marker-recorded inode."""
    payload = _COPY_PAYLOAD if shape == "copy_stage" else _FIFO_PAYLOAD
    try:
        payload_info = os.stat(payload, dir_fd=dir_fd, follow_symlinks=False)
    except OSError as error:
        return _inspection_failure(error, "the staged payload")
    if shape == "copy_stage":
        matches_type = stat.S_ISREG(payload_info.st_mode)
    else:
        matches_type = stat.S_ISFIFO(payload_info.st_mode)
    if not matches_type:
        return False
    recorded = _marker_copy_identity(content)
    if recorded is None or (payload_info.st_dev, payload_info.st_ino) != recorded:
        return False
    if shape == "fifo_stage" and content != f"{token}\n{recorded[0]}:{recorded[1]}":
        return False
    return True


def _marker_matches_at(
    dir_fd: int,
    shape: str,
    marker_name: str | None,
    token: str | None,
) -> bool:
    """Re-prove a marker-owned shape, including a recorded payload inode."""
    if marker_name is None or token is None:
        return False
    try:
        names = os.listdir(dir_fd)
    except OSError as error:
        return _inspection_failure(error, "the staged directory")
    if shape == "marker":
        expected = {marker_name}
    elif shape == "copy_stage":
        expected = {marker_name, _COPY_PAYLOAD}
    else:
        expected = {marker_name, _FIFO_PAYLOAD}
    if set(names) != expected:
        return False
    content = _staged_marker_content_at(dir_fd, marker_name)
    if content is None or _marker_token(content) != token:
        return False
    if shape == "marker":
        return True
    return _staged_payload_matches_at(dir_fd, shape, token, content)


def _shape_matches_at(
    dir_fd: int,
    shape: str,
    marker_name: str | None,
    token: str | None,
) -> bool:
    """Re-prove a recognised shape using descriptor-relative operations."""
    if shape in {"empty", "probe"}:
        return _empty_or_probe_matches_at(dir_fd, shape)
    if shape in {"marker", "copy_stage", "fifo_stage"}:
        return _marker_matches_at(dir_fd, shape, marker_name, token)
    return False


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
