"""Filesystem helpers for the durable purge-authority journal.

These helpers are private to the authority package: they own the owner-only
directory creation, the durability barriers, and the fail-closed path checks.
"""

from __future__ import annotations

import os
import stat
import uuid
from pathlib import Path

from quickscale_core._purge_authority_types import PurgeAuthorityError

_PRIVATE_DIRECTORY_MODE = 0o700
_JOURNAL_SUFFIX = ".jsonl"


def _journal_organization_id(path: Path) -> uuid.UUID:
    if not path.name.endswith(_JOURNAL_SUFFIX):
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} has no {_JOURNAL_SUFFIX} suffix"
        )
    raw = path.name[: -len(_JOURNAL_SUFFIX)]
    try:
        return uuid.UUID(raw)
    except (AttributeError, TypeError, ValueError) as exc:
        raise PurgeAuthorityError(
            f"Durable purge-authority journal {path} is not named for an "
            f"organization UUID: {raw!r}"
        ) from exc


def _write_all(descriptor: int, payload: bytes) -> None:
    view = memoryview(payload)
    while view:
        written = os.write(descriptor, view)
        if written <= 0:
            raise OSError("write returned no bytes")
        view = view[written:]


def _path_exists(path: Path) -> bool:
    try:
        os.stat(path, follow_symlinks=False)
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise PurgeAuthorityError(
            f"Could not inspect durable purge-authority journal {path}: {exc}"
        ) from exc
    return True


def _unlink_if_present(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        return


def _ensure_private_directory(directory: Path) -> None:
    if directory.is_symlink():
        raise PurgeAuthorityError(f"{directory} must not be a symlink")
    missing: list[Path] = []
    current = directory
    while not current.exists():
        if current.is_symlink():
            raise PurgeAuthorityError(f"{current} must not be a symlink")
        missing.append(current)
        current = current.parent
    try:
        for path in reversed(missing):
            path.mkdir(exist_ok=True)
            os.chmod(path, _PRIVATE_DIRECTORY_MODE)
        os.chmod(directory, _PRIVATE_DIRECTORY_MODE)
        current = directory
        while True:
            _fsync_directory(current.parent)
            if current.parent == current:
                break
            current = current.parent
    except OSError as exc:
        raise PurgeAuthorityError(
            f"Could not create durable purge-authority directory {directory}: {exc}"
        ) from exc


def _harden_private_directory(directory: Path) -> None:
    """Enforce owner-only permissions on an existing store directory."""
    try:
        mode = stat.S_IMODE(os.stat(directory, follow_symlinks=False).st_mode)
        if mode == _PRIVATE_DIRECTORY_MODE:
            return
        os.chmod(directory, _PRIVATE_DIRECTORY_MODE)
    except OSError as exc:
        raise PurgeAuthorityError(
            f"Could not secure durable purge-authority directory {directory}: {exc}"
        ) from exc


def _fsync_directory(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
