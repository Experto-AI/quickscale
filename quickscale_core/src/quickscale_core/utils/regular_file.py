"""Read regular files without following links or blocking on special files.

A project input or state file that is replaced by a symlink, FIFO, device or
directory must refuse instead of being followed or blocking the process (and
any lock it holds) on a special file.  The descriptor is opened nonblocking
and without following a link, its type is checked, and only that descriptor
is read.
"""

from __future__ import annotations

import errno
import os
import stat
from pathlib import Path


class ProjectInputError(OSError):
    """A project input cannot be read as a regular file."""


def read_regular_bytes(path: Path) -> bytes | None:
    """Return the regular file's bytes, or ``None`` when the path is absent."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise ProjectInputError(f"{path} is not a regular file") from error
        raise ProjectInputError(f"Unable to open {path}: {error}") from error
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ProjectInputError(f"{path} is not a regular file")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(descriptor, 1024 * 1024)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
    except OSError as error:
        raise ProjectInputError(f"Unable to read {path}: {error}") from error
    finally:
        os.close(descriptor)
