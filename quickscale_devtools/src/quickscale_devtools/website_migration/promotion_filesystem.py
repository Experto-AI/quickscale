"""Filesystem ownership, rename and deletion helpers for promotions.

These helpers anchor deletion to an opened directory descriptor, keep the
ownership marker until the last child is gone, prove directory identity with
rename-stable values, and expose rename and admission primitives that fail
closed instead of copying or clobbering a tree.

Contract: the reserved sibling paths (staging, retained, journal, lock) are
owned exclusively by one promotion for the duration of a run. The admission
lock excludes another tool run, and every destructive operation re-verifies
the opened tree before acting. An external process that swaps a reserved path
between the last verification and the final syscall is outside this contract;
the tool preserves the journal and the remaining trees on such a mismatch
rather than guessing.
"""

from __future__ import annotations

import ctypes
import errno
import os
import shutil
import stat
import tempfile
from pathlib import Path


_RETAINED_MARKER = ".qs-retained-owner"
_PUBLISHED_MARKER = ".qs-published-owner"
_STAGE_MARKER = ".qs-stage-owner"
_AT_FDCWD = -100
_RENAME_NOREPLACE = 1
_RENAME_EXCL = 0x00000004


def _directory_identity(path: Path) -> tuple[int, int, int] | None:
    """Return the directory identity, or ``None`` when the path is absent.

    The identity includes the inode change time because a deleted and
    recreated directory can reuse the inode number. Any change to the
    recipient between the capture and the promotion is unexpected, so the
    comparison refuses it. A path that exists but is no longer a real
    directory raises before any promotion, so a symlink or file that appeared
    after preflight is refused.
    """
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(f"RECIPIENT must point to a directory: {path}")
    return (info.st_dev, info.st_ino, info.st_ctime_ns)


def _stable_identity(path: Path) -> tuple[int, int] | None:
    """Return the rename-stable directory identity (device and inode)."""
    identity = _directory_identity(path)
    return None if identity is None else identity[:2]


def _write_owner_marker(
    directory: Path, name: str, token: str, *, temporary_in_parent: bool = False
) -> None:
    """Publish an ownership marker atomically with its complete token.

    The complete file is written in a temporary file and moved into place with
    one replacement, so the marker's final name never exposes a partial token.
    A staged marker keeps its temporary inside the staged tree; a retained
    marker keeps it beside the recipient so an interrupted publication does not
    make the recipient itself unrecognizable. A pre-existing marker is never
    opened or truncated.
    """
    marker = directory / name
    temporary_directory = directory.parent if temporary_in_parent else directory
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{name}.", suffix=".tmp", dir=temporary_directory
        )
    except OSError as exc:
        raise ValueError(
            f"Could not create the ownership marker beside {marker}: {exc}"
        ) from exc
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(token)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        _rename_path(temporary, marker)
    except OSError as exc:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise ValueError(
            f"Could not record the ownership marker at {marker}: {exc}"
        ) from exc


def _remove_owner_marker(directory: Path, name: str) -> None:
    """Remove an ownership marker when it is present."""
    marker = directory / name
    if marker.exists() or marker.is_symlink():
        marker.unlink()


def _owner_marker_matches(directory: Path, name: str, token: str) -> bool | None:
    """Return True/False for a matching or differing marker, None if absent."""
    marker = directory / name
    if not marker.exists() and not marker.is_symlink():
        return None
    try:
        if marker.is_symlink() or not marker.is_file():
            return False
        return marker.read_text(encoding="utf-8").strip() == token
    except OSError:
        return False


def _remove_retained_marker(retained: Path) -> None:
    """Remove the ownership marker after a restored directory is verified."""
    _remove_owner_marker(retained, _RETAINED_MARKER)


def _retained_marker_matches(retained: Path, token: str) -> bool | None:
    """Return True/False for a matching or differing retained marker."""
    return _owner_marker_matches(retained, _RETAINED_MARKER, token)


def _published_marker_matches(recipient: Path, token: str) -> bool | None:
    """Return True/False for a matching or differing published marker."""
    return _owner_marker_matches(recipient, _PUBLISHED_MARKER, token)


def _retained_is_owned(retained: Path, token: str) -> bool:
    """Return whether the retained directory is empty or carries our marker."""
    if not any(retained.iterdir()):
        return True
    return _retained_marker_matches(retained, token) is True


def _remove_owned_tree(
    directory: Path,
    *,
    marker_name: str,
    token: str,
    expected_identity: tuple[int, int],
    label: str,
) -> None:
    """Remove one owned tree through a verified directory descriptor.

    The descriptor anchors the verified tree: a replacement at the same
    pathname after the open is never traversed. The ownership marker is
    required for a non-empty tree, carries the promotion token, and is removed
    last so an interruption leaves the evidence needed to finish the cleanup on
    the next attempt.
    """
    try:
        descriptor = os.open(
            directory,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
    except OSError as exc:
        raise ValueError(f"Refusing to remove the {label} {directory}: {exc}") from exc
    try:
        info = os.fstat(descriptor)
        if (info.st_dev, info.st_ino) != expected_identity:
            raise ValueError(
                f"Refusing to remove the {label} {directory}: its identity changed."
            )
        with os.scandir(descriptor) as entries:
            names = [entry.name for entry in entries]
        if names and marker_name not in names:
            raise ValueError(
                f"Refusing to remove the {label} {directory}: it does not carry "
                "the ownership marker."
            )
        if marker_name in names:
            try:
                marker_descriptor = os.open(
                    marker_name,
                    os.O_RDONLY | os.O_NOFOLLOW,
                    dir_fd=descriptor,
                )
            except OSError as exc:
                raise ValueError(
                    f"Refusing to remove the {label} {directory}: its ownership "
                    f"marker could not be opened: {exc}"
                ) from exc
            try:
                marker_text = os.read(marker_descriptor, 4096).decode("utf-8")
            finally:
                os.close(marker_descriptor)
            if marker_text.strip() != token:
                raise ValueError(
                    f"Refusing to remove the {label} {directory}: its ownership "
                    "marker does not match."
                )
        for name in names:
            if name == marker_name:
                continue
            entry_info = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
            if stat.S_ISDIR(entry_info.st_mode):
                shutil.rmtree(name, dir_fd=descriptor)
            else:
                os.unlink(name, dir_fd=descriptor)
        if marker_name in names:
            os.unlink(marker_name, dir_fd=descriptor)
    finally:
        os.close(descriptor)
    if _stable_identity(directory) != expected_identity:
        raise ValueError(
            f"Refusing to remove the {label} {directory}: its identity changed "
            "before the final removal."
        )
    directory.rmdir()


def _remove_retained_copy(
    retained: Path, token: str, expected_identity: tuple[int, int]
) -> None:
    """Remove one owned retained copy through a verified directory descriptor."""
    _remove_owned_tree(
        retained,
        marker_name=_RETAINED_MARKER,
        token=token,
        expected_identity=expected_identity,
        label="retained directory",
    )


def _verify_recipient_publication(
    recipient: Path,
    expected_identity: tuple[int, int],
    token: str,
) -> None:
    """Verify the published recipient and its marker through one descriptor."""
    try:
        descriptor = os.open(
            recipient,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
    except OSError as exc:
        raise ValueError(
            f"Refusing to touch the published recipient {recipient}: {exc}"
        ) from exc
    try:
        info = os.fstat(descriptor)
        if (info.st_dev, info.st_ino) != expected_identity:
            raise ValueError(
                f"Refusing to touch the published recipient {recipient}: its "
                "identity changed."
            )
        try:
            marker_descriptor = os.open(
                _PUBLISHED_MARKER,
                os.O_RDONLY | os.O_NOFOLLOW,
                dir_fd=descriptor,
            )
        except OSError as exc:
            raise ValueError(
                f"Refusing to touch the published recipient {recipient}: its "
                f"ownership marker could not be opened: {exc}"
            ) from exc
        try:
            marker_text = os.read(marker_descriptor, 4096).decode("utf-8")
        finally:
            os.close(marker_descriptor)
        if marker_text.strip() != token:
            raise ValueError(
                f"Refusing to touch the published recipient {recipient}: its "
                "ownership marker does not match."
            )
    finally:
        os.close(descriptor)


def _remove_recipient_entry(
    recipient: Path,
    expected_identity: tuple[int, int],
    name: str,
    *,
    directory: bool,
) -> None:
    """Remove one entry inside the verified recipient, bound to its descriptor."""
    try:
        descriptor = os.open(
            recipient,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
    except OSError as exc:
        raise ValueError(
            f"Refusing to modify the published recipient {recipient}: {exc}"
        ) from exc
    try:
        info = os.fstat(descriptor)
        if (info.st_dev, info.st_ino) != expected_identity:
            raise ValueError(
                f"Refusing to modify the published recipient {recipient}: its "
                "identity changed."
            )
        try:
            entry_info = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
        except FileNotFoundError:
            return
        if directory and stat.S_ISDIR(entry_info.st_mode):
            shutil.rmtree(name, dir_fd=descriptor)
        else:
            os.unlink(name, dir_fd=descriptor)
    finally:
        os.close(descriptor)


def _rename_noreplace(source: Path, destination: Path) -> None:
    """Rename with the host's atomic no-replace primitive.

    Linux uses ``renameat2(RENAME_NOREPLACE)``; macOS uses
    ``renamex_np(RENAME_EXCL)``. A host that exposes neither refuses before any
    mutation, matching the repository's existing publication seam.
    """
    try:
        libc = ctypes.CDLL(None, use_errno=True)
    except OSError:
        raise NotImplementedError from None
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
        result = renameat2(
            _AT_FDCWD,
            os.fsencode(source),
            _AT_FDCWD,
            os.fsencode(destination),
            _RENAME_NOREPLACE,
        )
    else:
        renamex_np = getattr(libc, "renamex_np", None)
        if renamex_np is None:
            raise NotImplementedError from None
        renamex_np.argtypes = [
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        renamex_np.restype = ctypes.c_int
        result = renamex_np(
            os.fsencode(source),
            os.fsencode(destination),
            _RENAME_EXCL,
        )
    if result == 0:
        return
    error = ctypes.get_errno()
    if error in (errno.ENOSYS, errno.EINVAL, errno.ENOTSUP):
        raise NotImplementedError from None
    raise OSError(error, os.strerror(error), str(destination))


def _rename_path(source: Path, destination: Path) -> None:
    """Rename with an atomic no-replace primitive, or fail without mutation."""
    try:
        _rename_noreplace(source, destination)
    except NotImplementedError as exc:
        raise ValueError(
            "This host does not support an atomic no-replace rename; the "
            "promotion refuses to continue without one."
        ) from exc
