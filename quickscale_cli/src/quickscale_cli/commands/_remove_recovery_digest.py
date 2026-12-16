"""Content digests for ``quickscale remove`` recovery preimages.

Implementation detail of :mod:`quickscale_cli.commands._remove_recovery`.
"""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from quickscale_cli.commands._remove_recovery_record import (
    _ABSENT,
    _DIGEST_PREFIX,
    RemovalRecoveryError,
)


def digest_bytes(payload: bytes) -> str:
    """Return the content token for *payload*."""
    return f"{_DIGEST_PREFIX}{hashlib.sha256(payload).hexdigest()}"


def _digest_file(path: Path) -> str:
    """Return the content token for one regular file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"{_DIGEST_PREFIX}{digest.hexdigest()}"


def _tree_digest(path: Path) -> str:
    """Return a stable content token for a directory tree.

    Entry path, entry type and bytes participate, so a rename, an added empty
    directory or a symlink change is visible.  Special filesystem entries are
    refused rather than read.
    """
    digest = hashlib.sha256()
    entries: list[tuple[str, Path]] = []
    for directory, dirnames, filenames in os.walk(
        path, followlinks=False, onerror=_raise_walk_error
    ):
        base = Path(directory)
        for name in dirnames + filenames:
            entries.append((str((base / name).relative_to(path)), base / name))
    for relative, entry in sorted(entries, key=lambda item: item[0]):
        info = os.lstat(entry)
        if stat.S_ISLNK(info.st_mode):
            digest.update(b"l\0" + relative.encode() + b"\0")
            digest.update(os.readlink(entry).encode())
            continue
        if stat.S_ISDIR(info.st_mode):
            digest.update(b"d\0" + relative.encode() + b"\0")
            continue
        if stat.S_ISREG(info.st_mode):
            digest.update(b"f\0" + relative.encode() + b"\0")
            digest.update(_digest_file(entry).encode())
            continue
        raise RemovalRecoveryError(
            f"Cannot record the removal preimage {entry}: the entry is not a "
            "regular file, directory or symbolic link."
        )
    return f"{_DIGEST_PREFIX}{digest.hexdigest()}"


def _raise_walk_error(error: OSError) -> None:
    raise error


def digest_path(path: Path) -> str:
    """Return the content token for *path*, or ``"absent"`` when it is gone."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return _ABSENT
    except OSError as error:
        raise RemovalRecoveryError(f"Failed to inspect {path}: {error}") from error
    if stat.S_ISLNK(info.st_mode):
        return digest_bytes(b"l\0" + os.readlink(path).encode())
    if stat.S_ISDIR(info.st_mode):
        try:
            return _tree_digest(path)
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to read the removal preimage {path}: {error}"
            ) from error
    if stat.S_ISREG(info.st_mode):
        try:
            return _digest_file(path)
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to read the removal preimage {path}: {error}"
            ) from error
    raise RemovalRecoveryError(
        f"Cannot record {path}: the entry is not a regular file, directory or "
        "symbolic link."
    )
