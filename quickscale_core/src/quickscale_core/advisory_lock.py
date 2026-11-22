"""Advisory lock helper for QuickScale state operations.

Provides an exclusive-create (``O_CREAT | O_EXCL``) file-based advisory
lock with metadata.  Used to serialize concurrent QuickScale operations
that mutate ``.quickscale/state.yml``.

Design constraints (Phase 2 / M2):

* **Standard library only** — no third-party lock-file dependencies.
* **Fail-fast contention** — if the lock file already exists, raise
  immediately.  No retry loops, no blocking waits.
* **No auto-eviction** — the helper never deletes a lock it did not
  create.  Stale locks must be cleared manually.
* **Metadata in lock file** — the lock file contains YAML with PID,
  hostname, timestamp, and the operation name so that operators can
  diagnose contention.
* **Manual-clear stale guidance** — :meth:`AdvisoryLock.is_stale`
  inspects the lock metadata and reports whether the owning process
  is still alive.  :meth:`AdvisoryLock.clear_stale` removes a stale
  lock after confirming the owning PID is gone.

The lock file lives at ``.quickscale/<name>.lock`` next to ``state.yml``.
"""

from __future__ import annotations

import errno
import fcntl
import os
import secrets
import socket
import stat
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import yaml


_LOCK_OWNER_KEY = "_acquisition_token"


class AdvisoryLockError(Exception):
    """Raised when an advisory lock operation fails."""


class AdvisoryLockContentionError(AdvisoryLockError):
    """Raised when the lock file already exists (fail-fast contention)."""


@dataclass
class AdvisoryLockMetadata:
    """Metadata stored inside the lock file.

    Attributes:
        pid: Process ID of the lock owner.
        hostname: Hostname of the machine that acquired the lock.
        operation: Name of the operation holding the lock.
        acquired_at: ISO-8601 UTC timestamp when the lock was acquired.

    """

    pid: int
    hostname: str
    operation: str
    acquired_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        """Return a YAML-friendly dictionary representation."""
        return {
            "pid": self.pid,
            "hostname": self.hostname,
            "operation": self.operation,
            "acquired_at": self.acquired_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AdvisoryLockMetadata":
        """Build metadata from a YAML mapping."""
        return cls(
            pid=int(data["pid"]),
            hostname=str(data.get("hostname", "unknown")),
            operation=str(data.get("operation", "unknown")),
            acquired_at=str(
                data.get(
                    "acquired_at",
                    datetime.now(timezone.utc).isoformat(),
                )
            ),
        )


class AdvisoryLock:
    """File-based advisory lock with metadata and fail-fast contention.

    Usage::

        lock = AdvisoryLock(project_path, operation="apply")
        try:
            lock.acquire()
            # ... critical section ...
        finally:
            lock.release()

    The lock is scoped to a project directory.  The lock file is created
    at ``.quickscale/<name>.lock`` where ``name`` defaults to ``state``
    (i.e. ``.quickscale/state.lock``).

    Args:
        project_path: Root of the generated project.
        operation: Human-readable name of the operation acquiring the lock.
        name: Base name for the lock file (without ``.lock`` suffix).

    """

    def __init__(
        self,
        project_path: Path,
        operation: str = "quickscale",
        name: str = "state",
    ) -> None:
        self.project_path = Path(project_path)
        self.state_dir = self.project_path / ".quickscale"
        self.lock_path = self.state_dir / f"{name}.lock"
        self.operation = operation
        self._acquired = False
        self._metadata: AdvisoryLockMetadata | None = None
        self._acquired_identity: tuple[int, int] | None = None
        self._acquired_pid: int | None = None
        self._acquisition_token: str | None = None

    @property
    def is_held_locally(self) -> bool:
        """Return True if this instance currently holds the lock."""
        return self._acquired

    def verify_ownership(self) -> bool:
        """Return whether the lock pathname still names this acquisition.

        A caller that publishes by pathname verifies this immediately before
        a staged move: a renamed project directory, a removed lock, a different
        inode, or a same-inode replacement with another owner's token means the
        caller no longer owns the destination it admitted.  An unreadable path
        is reported as False.
        """
        ownership = self._releasable_ownership()
        if ownership is None:
            return False
        acquired_identity, acquired_pid, acquisition_token = ownership
        try:
            descriptor = os.open(
                self.lock_path,
                os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW,
            )
        except OSError:
            return False
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                return False
            if _file_identity_from_descriptor(descriptor) != acquired_identity:
                return False
            if not _descriptor_matches_owner(
                descriptor,
                acquired_pid=acquired_pid,
                acquisition_token=acquisition_token,
            ):
                return False
            # The descriptor outlives the pathname it was opened at: a
            # replacement detaches it while the old inode and its metadata
            # still match.  Re-resolve the path after the descriptor read.
            return _path_matches_identity(self.lock_path, acquired_identity)
        except OSError, UnicodeError, yaml.YAMLError:
            return False
        finally:
            os.close(descriptor)

    def acquire(self) -> AdvisoryLockMetadata:
        """Acquire the advisory lock.

        Returns:
            The :class:`AdvisoryLockMetadata` written to the lock file.

        Raises:
            AdvisoryLockContentionError: If the lock file already exists.
            AdvisoryLockError: For other I/O or serialization errors.

        """
        self.state_dir.mkdir(parents=True, exist_ok=True)

        acquisition_pid = os.getpid()
        acquisition_token = secrets.token_urlsafe(32)
        metadata = AdvisoryLockMetadata(
            pid=acquisition_pid,
            hostname=socket.gethostname(),
            operation=self.operation,
        )

        try:
            # Exclusive create: O_CREAT | O_EXCL fails if file exists.
            fd = os.open(
                str(self.lock_path),
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o644,
            )
        except OSError as error:
            if error.errno == errno.EEXIST:
                raise AdvisoryLockContentionError(
                    f"Advisory lock {self.lock_path} is already held. "
                    f"Check the lock file for the owning PID and operation. "
                    f"If the owning process is gone, remove the lock file "
                    f"manually: rm {self.lock_path}"
                ) from error
            raise AdvisoryLockError(
                f"Failed to acquire advisory lock {self.lock_path}: {error}"
            ) from error

        acquired_identity: tuple[int, int] | None = None
        try:
            acquired_identity = _file_identity_from_descriptor(fd)
            fcntl.flock(fd, fcntl.LOCK_EX)
            payload_data = metadata.to_dict()
            payload_data[_LOCK_OWNER_KEY] = acquisition_token
            payload = yaml.dump(
                payload_data,
                default_flow_style=False,
                sort_keys=False,
            )
            _write_all(fd, payload.encode("utf-8"))
        except OSError as error:
            self._remove_created_lock(acquired_identity)
            raise AdvisoryLockError(
                f"Failed to acquire advisory lock {self.lock_path}: {error}"
            ) from error
        except BaseException:
            # A cancellation after the exclusive create must not strand the
            # lock file.  The interrupted call may have been the identity read
            # itself, so recover it from the still-open descriptor before
            # removing only the inode this acquisition created.
            identity = acquired_identity
            if identity is None:
                try:
                    info = os.fstat(fd)
                    identity = (info.st_dev, info.st_ino)
                except OSError:
                    identity = None
            self._remove_created_lock(identity)
            raise
        finally:
            try:
                os.close(fd)
            except BaseException:
                # A cancellation at the close boundary must still release
                # the created pathname before registration.
                self._remove_created_lock(acquired_identity)
                raise

        self._acquired = True
        self._metadata = metadata
        self._acquired_identity = acquired_identity
        self._acquired_pid = acquisition_pid
        self._acquisition_token = acquisition_token
        return metadata

    def release(self) -> None:
        """Release the advisory lock.

        Only the process that acquired the lock may release it.  If this
        instance did not acquire the lock, this method is a no-op.

        Raises:
            AdvisoryLockError: If the lock file cannot be removed.

        """
        if not self._acquired:
            return

        try:
            ownership = self._releasable_ownership()
            if ownership is None:
                return
            self._remove_owned_lock(*ownership)
        finally:
            self._reset_local_ownership()

    def _releasable_ownership(self) -> tuple[tuple[int, int], int, str] | None:
        """Return complete ownership state when this process may release it."""
        acquired_identity = self._acquired_identity
        acquired_pid = self._acquired_pid
        acquisition_token = self._acquisition_token
        if (
            acquired_identity is None
            or acquired_pid is None
            or acquisition_token is None
            or os.getpid() != acquired_pid
        ):
            return None
        return acquired_identity, acquired_pid, acquisition_token

    def _remove_created_lock(self, identity: tuple[int, int] | None) -> None:
        """Remove the lock pathname only while it is this created inode."""
        if identity is None:
            return
        try:
            current_identity = _file_identity_from_path(self.lock_path)
        except OSError:
            current_identity = None
        if current_identity != identity:
            return
        try:
            self.lock_path.unlink(missing_ok=True)
        except OSError:
            return

    def _remove_owned_lock(
        self,
        acquired_identity: tuple[int, int],
        acquired_pid: int,
        acquisition_token: str,
    ) -> None:
        """Remove the lock only while its inode and private ownership still match."""
        try:
            with _opened_locked_candidate(self.lock_path) as (
                descriptor,
                opened_identity,
            ):
                if opened_identity != acquired_identity:
                    return
                if not _descriptor_matches_owner(
                    descriptor,
                    acquired_pid=acquired_pid,
                    acquisition_token=acquisition_token,
                ):
                    return
                if _path_matches_identity(self.lock_path, acquired_identity):
                    self.lock_path.unlink()
        except FileNotFoundError:
            return
        except OSError as error:
            raise AdvisoryLockError(
                f"Failed to release advisory lock {self.lock_path}: {error}"
            ) from error

    def _reset_local_ownership(self) -> None:
        """Clear ownership state retained by this lock instance."""
        self._acquired = False
        self._metadata = None
        self._acquired_identity = None
        self._acquired_pid = None
        self._acquisition_token = None

    def read_metadata(self) -> AdvisoryLockMetadata | None:
        """Read the metadata from an existing lock file.

        Returns:
            :class:`AdvisoryLockMetadata` if the lock file exists and is
            parseable, ``None`` otherwise.

        """
        try:
            with _opened_locked_candidate(self.lock_path) as (descriptor, _identity):
                data = yaml.safe_load(_read_descriptor(descriptor)) or {}
        except FileNotFoundError, yaml.YAMLError, OSError:
            return None
        if not isinstance(data, dict) or "pid" not in data:
            return None
        try:
            return AdvisoryLockMetadata.from_dict(data)
        except KeyError, TypeError, ValueError:
            return None

    def is_stale(self, max_age_seconds: float = 3600.0) -> bool:
        """Check whether the current lock is stale.

        A lock is considered stale if:

        * the lock file does not exist (no lock to check), or
        * the owning PID is no longer running on this host, or
        * the lock age exceeds ``max_age_seconds``.

        This method does **not** remove the lock.  Use :meth:`clear_stale`
        to remove a confirmed-stale lock.

        Args:
            max_age_seconds: Maximum age in seconds before a lock is
                considered stale regardless of PID liveness.  Defaults
                to 3600 (one hour).

        Returns:
            True if the lock is stale or absent, False if it appears live.

        """
        metadata = self.read_metadata()
        if metadata is None:
            return True  # No lock file — vacuously stale.

        # Check PID liveness.
        if not _pid_is_alive(metadata.pid):
            return True

        # Check age.
        try:
            acquired = datetime.fromisoformat(metadata.acquired_at)
            age = (datetime.now(timezone.utc) - acquired).total_seconds()
            if age > max_age_seconds:
                return True
        except ValueError, TypeError:
            # Unparseable timestamp — treat as stale.
            return True

        return False

    def clear_stale(self, max_age_seconds: float = 3600.0) -> bool:
        """Remove the lock file if it is confirmed stale.

        This method checks PID liveness and age before removing.  If the
        owning process is still alive and the lock is within the age
        threshold, the lock is **not** removed and this method returns
        False.  A symlinked or non-regular lock path is never removed and
        also returns False, because following it could remove another file.

        Args:
            max_age_seconds: Maximum age before a lock is considered stale.

        Returns:
            True if the lock was removed, False if it was not stale.

        Raises:
            AdvisoryLockError: If the lock file cannot be removed.

        """
        try:
            path_info = os.lstat(self.lock_path)
        except FileNotFoundError:
            return True
        except OSError as error:
            raise AdvisoryLockError(
                f"Failed to inspect advisory lock {self.lock_path}: {error}"
            ) from error
        if not stat.S_ISREG(path_info.st_mode):
            return False
        try:
            with _opened_locked_candidate(self.lock_path) as (descriptor, identity):
                if not _descriptor_metadata_is_stale(
                    descriptor,
                    max_age_seconds=max_age_seconds,
                ):
                    return False
                if not _path_matches_identity(self.lock_path, identity):
                    try:
                        replacement = os.lstat(self.lock_path)
                    except FileNotFoundError:
                        return True
                    return stat.S_ISREG(replacement.st_mode)
                self.lock_path.unlink()
        except FileNotFoundError:
            try:
                replacement = os.lstat(self.lock_path)
            except FileNotFoundError:
                return True
            except OSError as error:
                raise AdvisoryLockError(
                    f"Failed to inspect advisory lock {self.lock_path}: {error}"
                ) from error
            return stat.S_ISREG(replacement.st_mode)
        except OSError as error:
            try:
                replacement = os.lstat(self.lock_path)
            except FileNotFoundError:
                return True
            except OSError as inspect_error:
                raise AdvisoryLockError(
                    f"Failed to inspect advisory lock {self.lock_path}: {inspect_error}"
                ) from inspect_error
            if not stat.S_ISREG(replacement.st_mode):
                return False
            raise AdvisoryLockError(
                f"Failed to clear stale advisory lock {self.lock_path}: {error}"
            ) from error

        self._reset_local_ownership()
        return True

    def __enter__(self) -> "AdvisoryLock":
        self.acquire()
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.release()


def _pid_is_alive(pid: int) -> bool:
    """Check whether a process with the given PID is currently running.

    Uses ``os.kill(pid, 0)`` which does not send a signal but checks
    whether the process exists and we have permission to signal it.

    Returns:
        True if the process is alive, False otherwise.

    """
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # Process exists but we cannot signal it — still alive.
        return True
    except OSError:
        return False
    return True


@contextmanager
def _opened_locked_candidate(
    lock_path: Path,
) -> Iterator[tuple[int, tuple[int, int]]]:
    """Open and exclusively flock one candidate lock inode."""
    descriptor = os.open(
        lock_path,
        os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
    )
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError(
                errno.ELOOP,
                "advisory lock is not a regular file",
                str(lock_path),
            )
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield descriptor, _file_identity_from_descriptor(descriptor)
    finally:
        os.close(descriptor)


def _read_descriptor(descriptor: int) -> str:
    """Read all UTF-8 text from a locked descriptor without changing ownership."""
    os.lseek(descriptor, 0, os.SEEK_SET)
    chunks: list[bytes] = []
    while chunk := os.read(descriptor, 8192):
        chunks.append(chunk)
    return b"".join(chunks).decode("utf-8")


def _write_all(descriptor: int, payload: bytes) -> None:
    """Write a complete lock payload or fail when the write makes no progress."""
    offset = 0
    while offset < len(payload):
        written = os.write(descriptor, payload[offset:])
        if written <= 0:
            raise OSError(errno.EIO, "advisory lock metadata write made no progress")
        offset += written


def _file_identity_from_descriptor(descriptor: int) -> tuple[int, int]:
    """Return the device and inode identity held by an open descriptor."""
    stat_result = os.fstat(descriptor)
    return stat_result.st_dev, stat_result.st_ino


def _file_identity_from_path(lock_path: Path) -> tuple[int, int]:
    """Return the current device and inode identity at a lock pathname."""
    stat_result = lock_path.lstat()
    return stat_result.st_dev, stat_result.st_ino


def _path_matches_identity(lock_path: Path, identity: tuple[int, int]) -> bool:
    """Return whether a pathname still names the expected regular-file inode."""
    try:
        stat_result = lock_path.lstat()
    except FileNotFoundError:
        return False
    return (
        stat.S_ISREG(stat_result.st_mode)
        and (stat_result.st_dev, stat_result.st_ino) == identity
    )


def _descriptor_matches_owner(
    descriptor: int,
    *,
    acquired_pid: int,
    acquisition_token: str,
) -> bool:
    """Return whether locked descriptor metadata matches private ownership."""
    try:
        data = yaml.safe_load(_read_descriptor(descriptor)) or {}
    except UnicodeError, yaml.YAMLError:
        return False
    return (
        isinstance(data, dict)
        and data.get("pid") == acquired_pid
        and data.get(_LOCK_OWNER_KEY) == acquisition_token
    )


def _descriptor_metadata_is_stale(
    descriptor: int,
    *,
    max_age_seconds: float,
) -> bool:
    """Return the stale policy verdict for metadata on a locked descriptor."""
    data = yaml.safe_load(_read_descriptor(descriptor)) or {}
    if not isinstance(data, dict) or "pid" not in data:
        return True
    try:
        metadata = AdvisoryLockMetadata.from_dict(data)
    except KeyError, TypeError, ValueError:
        return True
    return _metadata_is_stale(metadata, max_age_seconds=max_age_seconds)


def _metadata_is_stale(
    metadata: AdvisoryLockMetadata,
    *,
    max_age_seconds: float,
) -> bool:
    """Apply the public stale-lock PID and age policy to parsed metadata."""
    if not _pid_is_alive(metadata.pid):
        return True
    try:
        acquired = datetime.fromisoformat(metadata.acquired_at)
        age = (datetime.now(timezone.utc) - acquired).total_seconds()
        return age > max_age_seconds
    except ValueError, TypeError:
        return True
