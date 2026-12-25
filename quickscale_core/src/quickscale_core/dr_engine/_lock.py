"""Lock management for DR backup operations.

Cross-process filesystem locking prevents overlapping backup runs.  The
purge/restore/media-sync lifecycle takes one PostgreSQL session advisory lock
on the target database over a direct connection, so those operations exclude
each other across hosts; a non-PostgreSQL process keeps the historical file
lease for its unit harness.  The catalog-maintenance boundary wraps that same
lock for prune, pin/unpin, restore-source and direct artifact deletion, opening
its session from the default catalog connection settings.  The old file lease
is still checked during the transition so a lease left by an earlier release
blocks a new operation.  Also carries the :class:`StagedAdminRestoreUpload`
dataclass used by the admin restore flow.
"""

from __future__ import annotations

import errno
import fcntl
import hashlib
import json
import os
import secrets
import tempfile
import threading
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from quickscale_core.dr_engine._catalog_boundary import (
    _can_reuse_catalog_lease,
    _canonical_catalog_identity,
    _configured_catalog_base_dir,
    _default_catalog_connection_settings,
    _lifecycle_lock_identity,
    _mark_lifecycle_session,
    _take_lifecycle_session_marker,
    has_explicit_endpoint_identity,
)
from quickscale_core.dr_engine._errors import (
    BackupConfigurationError,
    BackupError,
)
import quickscale_core.dr_engine._primitives as _primitives


_LOCK_FILENAME = ".quickscale-backup-create.lock"
_LIFECYCLE_LOCK_FILENAME = ".quickscale-lifecycle.lock"
_LIFECYCLE_ADVISORY_LOCK_NAMESPACE = "quickscale.lifecycle"
_LOCK_TIMEOUT_SECONDS = 300
_CREATE_LOCK_BUSY_MESSAGE = (
    "A backup operation is already in progress. Wait for it to finish first."
)
_LIFECYCLE_LOCK_BUSY_MESSAGE = (
    "A purge, restore, media sync or backup maintenance operation is already "
    "in progress. Wait for it to finish first."
)
_BackupLockOwnerKey = tuple[int, int, Path]
_ActiveCatalogLease = tuple[tuple[str, str, str, str, str], Any, Mapping[str, Any]]
_active_catalog_leases: ContextVar[tuple[_ActiveCatalogLease, ...]] = ContextVar(
    "active_catalog_leases",
    default=(),
)
_BackupLockOwnership = tuple[tuple[int, int], str, int]
_backup_lock_ownership: dict[_BackupLockOwnerKey, _BackupLockOwnership] = {}
_backup_lock_ownership_guard = threading.Lock()


class BackupLockError(BackupError):
    """Raised when a backup operation is already running."""


class BackupLockReleaseError(BackupError):
    """Raised when completed work could not release its lifecycle lock.

    The work's effects are already committed when this is raised, so a caller
    reports the completion with a warning instead of marking the work failed;
    a retry would repeat an operation the database already reflects.  Closing
    the lock session releases a PostgreSQL advisory lock, and a file lease
    clears after its stale timeout.
    """


@dataclass(frozen=True)
class StagedAdminRestoreUpload:
    """Quarantined admin-uploaded restore input plus trusted-match metadata."""

    local_path: Path
    checksum_sha256: str
    size_bytes: int


@dataclass(frozen=True)
class _FileLifecycleLease:
    """The legacy file lease retained for the non-PostgreSQL unit harness.

    A non-PostgreSQL process has no target database session to lock, so the
    historical file lease remains the exclusion mechanism.  The restore
    pipeline takes the same lease-handling path for every engine; the harness
    replaces the destructive executor and the purge-history writers with test
    doubles, so its transaction cursor never reaches a real owner hook.
    """

    lock_path: Path

    @contextmanager
    def verified_transaction(self) -> Iterator[_FileLifecycleLease]:
        """Yield the harness lease as the cursor for its doubled writers."""
        yield self


@contextmanager
def _backup_creation_lock(
    local_directory: Path,
    *,
    now: datetime | None = None,
) -> Iterator[None]:
    """Acquire and release a cross-process filesystem lock for backup creation."""
    lock_path = _acquire_backup_lock(local_directory, now=now)
    try:
        yield
    finally:
        _release_backup_lock(lock_path)


def _lifecycle_advisory_lock_key(connection_settings: Mapping[str, Any]) -> int:
    """Return the PostgreSQL advisory-lock key for the target database.

    The key is the target database name inside one fixed QuickScale namespace,
    never the host or role: a purge on one host and a restore on another take
    the same lock when they name one database, and two spellings of one host
    resolve one key.  PostgreSQL advisory locks are scoped to the database they
    are acquired in; the name in the key keeps two databases on one cluster
    distinct.
    """
    database_name = str(connection_settings.get("NAME") or "").strip()
    if not database_name:
        raise BackupConfigurationError(
            "DATABASES['default']['NAME'] is required to take the lifecycle "
            "advisory lock."
        )
    digest = hashlib.blake2b(
        f"{_LIFECYCLE_ADVISORY_LOCK_NAMESPACE}:{database_name}".encode("utf-8"),
        digest_size=8,
    ).digest()
    return int.from_bytes(digest, "big", signed=True)


@contextmanager
def catalog_maintenance_lease(
    base_dir: str | Path | None = None,
    connection_settings: Mapping[str, Any] | None = None,
    *,
    now: datetime | None = None,
) -> Iterator[_PostgreSQLLease | _FileLifecycleLease]:
    """Serialize maintenance on one backup catalog database.

    Every prune, pin/unpin, restore-source and direct artifact deletion takes
    this boundary.  Its key is the canonical non-secret identity of the
    default catalog database, and the lock is the same ``quickscale.lifecycle``
    session advisory lock used by purge, restore and media sync, so all of
    them contend for one backup catalog or store.  A PostgreSQL session opens
    directly from the default catalog connection settings rather than a
    privileged maintenance credential, keeping prune allowed in the serving
    admin dispatch; a non-PostgreSQL process keeps the file-lease fallback.
    """
    resolved_settings = (
        connection_settings
        if connection_settings is not None
        else _default_catalog_connection_settings()
    )
    canonical_identity = _canonical_catalog_identity(resolved_settings)
    resolved_base_dir = (
        base_dir if base_dir is not None else _configured_catalog_base_dir()
    )
    signature = (
        canonical_identity["engine"].strip().lower(),
        canonical_identity["host"],
        canonical_identity["port"],
        canonical_identity["name"],
        str(resolved_base_dir or ""),
    )
    for held_signature, held_lease, held_settings in _active_catalog_leases.get():
        if held_signature == signature and isinstance(held_lease, _FileLifecycleLease):
            yield held_lease
            return
        if (
            held_signature == signature
            and has_explicit_endpoint_identity(held_settings)
            and has_explicit_endpoint_identity(resolved_settings)
            and "/" not in str(held_settings.get("HOST") or "")
            and "/" not in str(resolved_settings.get("HOST") or "")
            and str(held_settings.get("HOST") or "").strip()
            == str(resolved_settings.get("HOST") or "").strip()
        ):
            yield held_lease
            return
        if _can_reuse_catalog_lease(
            held_signature, held_lease, signature, resolved_settings
        ):
            token = _active_catalog_leases.set(
                (*_active_catalog_leases.get(), (signature, held_lease, held_settings))
            )
            try:
                yield held_lease
            finally:
                _active_catalog_leases.reset(token)
            return
    resolved_connection: Any | None = None
    if (
        _primitives._database_engine_family(canonical_identity["engine"])
        == "postgresql"
    ):
        from quickscale_core.dr_engine import _connection

        resolved_connection = _connection.ResolvedBackupConnection(
            settings=dict(resolved_settings),
            url=None,
            source="default catalog",
        )
    with lifecycle_lease(
        resolved_base_dir,
        resolved_settings,
        now=now,
        resolved_connection=resolved_connection,
    ) as lease:
        token = _active_catalog_leases.set(
            (*_active_catalog_leases.get(), (signature, lease, resolved_settings))
        )
        try:
            yield lease
        finally:
            _active_catalog_leases.reset(token)


def lifecycle_lease_directory(
    base_dir: str | Path | None,
    connection_settings: Mapping[str, Any],
) -> Path:
    """Resolve the legacy file-lease directory retained for the transition.

    Before the database advisory lock, the purge/restore/media-sync lease was a
    file under the project's private state area.  New PostgreSQL operations
    never create this path; they check it after taking the advisory lock so an
    older release's live lease still blocks.  The path remains the file lease
    for a non-PostgreSQL process (a local SQLite project or a unit harness), and
    an unconfigured process keeps the historical host temporary directory.
    """
    base_text = str(base_dir or "").strip()
    root = (
        Path(base_text) / ".quickscale" / "backups" / "lifecycle"
        if base_text
        else Path(tempfile.gettempdir()) / "quickscale-backup-restore"
    )
    return root / _lifecycle_lock_identity(connection_settings)


@contextmanager
def lifecycle_lease(
    base_dir: str | Path | None,
    connection_settings: Mapping[str, Any],
    *,
    now: datetime | None = None,
    resolved_connection: Any | None = None,
) -> Iterator[_PostgreSQLLease | _FileLifecycleLease]:
    """Serialize a purge, restore or media sync across processes and hosts.

    A PostgreSQL target takes one session-level advisory lock in the target
    database over a direct connection resolved through the guarded backup
    connection (``QS_BACKUPS_DB_URL``, then ``DATABASE_URL``).  The key is the
    target database name, so a purge on one host blocks a restore on another
    and two spellings of one host contend for the same lock.  The operation is
    refused immediately with the shared busy message; a transaction-mode
    pooler does not support a session advisory lock and must not front the
    connection.

    During the transition a file lease left by an earlier release still
    blocks: the new operation checks the legacy path after acquiring the
    advisory lock and refuses while that holder is alive.  New operations never
    create the legacy path.  A non-PostgreSQL process (a unit harness or a
    local SQLite project) keeps the historical file lease and yields a
    file-backed lease, so the restore pipeline has one lease path; generated
    PostgreSQL projects do not.

    *resolved_connection* lets a caller that already resolved the guarded
    connection (the restore path) reuse it.  *now* bounds the legacy file
    lease's stale check and the non-PostgreSQL fallback.  When the body
    completes and only the release fails, the lease raises
    :class:`BackupLockReleaseError`; the body's effects are already committed.
    """
    lock_time = now or datetime.now(timezone.utc)
    engine = str(connection_settings.get("ENGINE") or "").strip()
    if _primitives._database_engine_family(engine) != "postgresql":
        lock_directory = lifecycle_lease_directory(base_dir, connection_settings)
        lock_path = _acquire_backup_lock(
            lock_directory,
            now=lock_time,
            lock_filename=_LIFECYCLE_LOCK_FILENAME,
            busy_message=_LIFECYCLE_LOCK_BUSY_MESSAGE,
        )
        try:
            yield _FileLifecycleLease(lock_path)
        except BaseException as body_error:
            try:
                _release_backup_lock(lock_path)
            except BackupError as release_error:
                body_error.add_note(
                    f"The lifecycle lease could not be released: {release_error}"
                )
            raise
        try:
            _release_backup_lock(lock_path)
        except BackupError as release_error:
            raise BackupLockReleaseError(
                "The lifecycle lock could not be released after the operation "
                f"completed: {release_error}"
            ) from release_error
        return

    connection = resolved_connection
    if connection is None:
        from quickscale_core.dr_engine import _connection

        connection = _connection.resolve_guarded_backup_connection(
            connection_settings,
            operation="lifecycle",
            verify_role=False,
        )
    key = _lifecycle_advisory_lock_key(connection_settings)
    with _postgresql_lifecycle_lock(connection, key=key) as lease:
        _refuse_live_legacy_lease(
            base_dir,
            connection_settings,
            now=lock_time,
        )
        yield lease


@dataclass(frozen=True)
class _PostgreSQLLease:
    """An original lock session; never reconnect during finalization."""

    connection: Any
    key: int
    backend_pid: int
    session_marker: str = ""

    @contextmanager
    def verified_transaction(self) -> Iterator[Any]:
        """Yield a cursor and commit only on the verified lock-owning session."""
        import psycopg2

        db = self.connection
        try:
            # psycopg2's connection context starts a transaction even with
            # autocommit enabled and rolls it back on an exception.
            with db, db.cursor() as cursor:
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_catalog.pg_locks "
                    "WHERE locktype = 'advisory' AND pid = pg_catalog.pg_backend_pid() "
                    "AND pid = %s "
                    "AND mode = 'ExclusiveLock' AND granted AND objsubid = 1 "
                    "AND database = (SELECT oid FROM pg_catalog.pg_database "
                    "WHERE datname = pg_catalog.current_database()) "
                    "AND classid = %s::oid AND objid = %s::oid)",
                    (
                        self.backend_pid,
                        (self.key >> 32) & 0xFFFFFFFF,
                        self.key & 0xFFFFFFFF,
                    ),
                )
                if cursor.fetchone() != (True,):
                    raise BackupLockError(
                        "The restore no longer owns its lifecycle lease."
                    )
                yield cursor
        except psycopg2.Error as exc:
            raise BackupLockError(
                "The restore lifecycle lease transaction failed; verify the "
                "replay marker and attempt evidence before deploying."
            ) from exc


def _require_restore_lease(
    engine: str,
    lease: _PostgreSQLLease | _FileLifecycleLease | None,
) -> None:
    """Prevent a PostgreSQL restore from running without a lease session."""
    if lease is None and _primitives._database_engine_family(engine) == "postgresql":
        raise BackupLockError(
            "PostgreSQL restore requires a live lifecycle lease session."
        )


@contextmanager
def _postgresql_lifecycle_lock(
    connection: Any,
    *,
    key: int,
) -> Iterator[_PostgreSQLLease]:
    """Hold one PostgreSQL session advisory lock on a dedicated connection."""
    database_connection = _open_lifecycle_connection(connection)
    session_marker = _take_lifecycle_session_marker(database_connection)
    try:
        if not _try_advisory_lock(database_connection, key=key):
            raise BackupLockError(_LIFECYCLE_LOCK_BUSY_MESSAGE)
        try:
            yield _PostgreSQLLease(
                database_connection,
                key,
                database_connection.get_backend_pid(),
                session_marker,
            )
        except BaseException as body_error:
            try:
                _release_advisory_lock(database_connection, key=key)
            except BackupError as release_error:
                body_error.add_note(
                    "The lifecycle advisory lock could not be released: "
                    f"{release_error}"
                )
            raise
        else:
            try:
                _release_advisory_lock(database_connection, key=key)
            except BackupError as release_error:
                raise BackupLockReleaseError(
                    "The lifecycle advisory lock could not be released after "
                    f"the operation completed: {release_error}"
                ) from release_error
    finally:
        database_connection.close()


def _open_lifecycle_connection(connection: Any) -> Any:
    """Open the direct PostgreSQL session that carries the advisory lock.

    The lock must live on one session, so this opens a dedicated connection
    from the resolved URL or Django settings instead of borrowing the serving
    connection.  The error text never echoes the URL or its credentials.
    """
    try:
        import psycopg2
    except ImportError as exc:  # pragma: no cover - generated projects pin psycopg2
        raise BackupConfigurationError(
            "The lifecycle advisory lock requires psycopg2."
        ) from exc

    source = str(getattr(connection, "source", "") or "the resolved connection")
    try:
        url = getattr(connection, "url", None)
        if url:
            database_connection = psycopg2.connect(url)
        else:
            database_connection = psycopg2.connect(
                **_postgresql_connection_parameters(connection.settings)
            )
    except psycopg2.Error as exc:
        sqlstate = f", SQLSTATE {exc.pgcode}" if exc.pgcode else ""
        raise BackupConfigurationError(
            "Unable to open the direct lifecycle connection from "
            f"{source} (psycopg2 {type(exc).__name__}{sqlstate}); check the "
            "host, port, database name and role. A transaction-mode pooler "
            "does not hold a session advisory lock; point the backup "
            "connection at a direct session."
        ) from None

    database_connection.autocommit = True
    _mark_lifecycle_session(database_connection)
    return database_connection


def _postgresql_connection_parameters(
    connection_settings: Mapping[str, Any],
) -> dict[str, Any]:
    """Return psycopg2 keyword arguments for one Django connection dict."""
    database_name = str(connection_settings.get("NAME") or "").strip()
    if not database_name:
        raise BackupConfigurationError("DATABASES['default']['NAME'] is required")
    parameters: dict[str, Any] = {
        "dbname": database_name,
        "user": str(connection_settings.get("USER") or "").strip(),
        "password": str(connection_settings.get("PASSWORD") or ""),
        "host": str(connection_settings.get("HOST") or "").strip(),
        "port": str(connection_settings.get("PORT") or "").strip(),
    }
    options = connection_settings.get("OPTIONS")
    if isinstance(options, dict):
        parameters.update(options)
    return {
        name: value for name, value in parameters.items() if value not in (None, "")
    }


def _try_advisory_lock(database_connection: Any, *, key: int) -> bool:
    """Try to take one session advisory lock without waiting."""
    try:
        import psycopg2
    except ImportError as exc:  # pragma: no cover - generated projects pin psycopg2
        raise BackupConfigurationError(
            "The lifecycle advisory lock requires psycopg2."
        ) from exc
    try:
        with database_connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", (key,))
            row = cursor.fetchone()
    except psycopg2.Error as exc:
        raise BackupError(
            "Unable to acquire the lifecycle advisory lock "
            f"(psycopg2 {type(exc).__name__}); check that the backup "
            "connection is a direct PostgreSQL session."
        ) from None
    return bool(row and row[0])


def _release_advisory_lock(database_connection: Any, *, key: int) -> None:
    """Release one session advisory lock and report a lost session."""
    try:
        import psycopg2
    except ImportError as exc:  # pragma: no cover - generated projects pin psycopg2
        raise BackupConfigurationError(
            "The lifecycle advisory lock requires psycopg2."
        ) from exc
    try:
        with database_connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", (key,))
            row = cursor.fetchone()
    except psycopg2.Error as exc:
        raise BackupError(
            "The lifecycle advisory lock could not be released "
            f"(psycopg2 {type(exc).__name__}); closing the direct session "
            "releases it."
        ) from None
    if not row or not row[0]:
        raise BackupError(
            "The lifecycle advisory lock was not held at release; the direct "
            "session no longer owns it."
        )


def _refuse_live_legacy_lease(
    base_dir: str | Path | None,
    connection_settings: Mapping[str, Any],
    *,
    now: datetime,
) -> None:
    """Refuse while an older release's file lease is still live.

    The pre-advisory file lease is not visible to a database lock, so a
    rolling upgrade checks it after taking the advisory lock.  A stale file is
    cleared; a live holder refuses the operation.  New operations never create
    this path.
    """
    legacy_path = (
        lifecycle_lease_directory(base_dir, connection_settings)
        / _LIFECYCLE_LOCK_FILENAME
    )
    if not _clear_stale_backup_lock(legacy_path, now=now):
        raise BackupLockError(_LIFECYCLE_LOCK_BUSY_MESSAGE)


def _acquire_backup_lock(
    local_directory: Path,
    *,
    now: datetime | None = None,
    lock_filename: str = _LOCK_FILENAME,
    busy_message: str = _CREATE_LOCK_BUSY_MESSAGE,
) -> Path:
    """Create an exclusive lock file to prevent overlapping backup runs."""
    _primitives._ensure_private_directory(local_directory)
    lock_path = local_directory / lock_filename
    lock_time = now or datetime.now(timezone.utc)

    for _ in range(2):
        try:
            descriptor = os.open(
                lock_path,
                os.O_CREAT | os.O_EXCL | os.O_RDWR,
                0o600,
            )
        except FileExistsError:
            if not _clear_stale_backup_lock(lock_path, now=lock_time):
                raise BackupLockError(busy_message)
            continue
        except OSError as exc:
            raise BackupError(
                f"Unable to create backup lock file at {lock_path}: {exc}"
            ) from exc

        acquired_identity: tuple[int, int] | None = None
        owner_token = secrets.token_hex(16)
        try:
            acquired_identity = _file_identity_from_descriptor(descriptor)
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            payload = json.dumps(
                {
                    "pid": os.getpid(),
                    "created_at": lock_time.astimezone(timezone.utc).isoformat(),
                    "owner_token": owner_token,
                }
            )
            _write_descriptor(descriptor, payload.encode("utf-8"))
            os.fsync(descriptor)
        except OSError as exc:
            os.close(descriptor)
            cleanup_error = (
                "ownership identity unavailable; lock retained"
                if acquired_identity is None
                else _cleanup_owned_backup_lock(lock_path, acquired_identity)
            )
            details = f"Unable to write backup lock file at {lock_path}: {exc}"
            if cleanup_error is not None:
                details += f"; cleanup failed: {cleanup_error}"
            raise BackupError(details) from exc

        owner_key = _backup_lock_owner_key(lock_path)
        with _backup_lock_ownership_guard:
            _backup_lock_ownership[owner_key] = (
                acquired_identity,
                owner_token,
                descriptor,
            )
        return lock_path

    raise BackupLockError(busy_message)


def _clear_stale_backup_lock(lock_path: Path, *, now: datetime) -> bool:
    """Remove an expired lock file so a new backup run can proceed."""
    try:
        descriptor = os.open(lock_path, os.O_RDONLY)
    except FileNotFoundError:
        return True
    except OSError as exc:
        raise BackupError(
            f"Unable to inspect stale backup lock file at {lock_path}: {exc}"
        ) from exc

    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in {errno.EACCES, errno.EAGAIN}:
                # A live owner holds the lock; mtime is a crash fallback only.
                return False
            raise BackupError(
                f"Unable to inspect stale backup lock file at {lock_path}: {exc}"
            ) from exc

        candidate_identity = _file_identity_from_descriptor(descriptor)
        lock_mtime = os.fstat(descriptor).st_mtime
        if (now.timestamp() - lock_mtime) <= _LOCK_TIMEOUT_SECONDS:
            return False

        try:
            current_identity = _file_identity_from_path(lock_path)
        except FileNotFoundError:
            return True
        if current_identity != candidate_identity:
            return False

        try:
            lock_path.unlink()
        except FileNotFoundError:
            return True
        except OSError as exc:
            raise BackupError(
                f"Unable to clear stale backup lock file at {lock_path}: {exc}"
            ) from exc
        return True
    except OSError as exc:
        raise BackupError(
            f"Unable to inspect stale backup lock file at {lock_path}: {exc}"
        ) from exc
    finally:
        os.close(descriptor)


def _release_backup_lock(lock_path: Path) -> None:
    """Remove the backup lock file after the operation finishes."""
    owner_key = _backup_lock_owner_key(lock_path)
    with _backup_lock_ownership_guard:
        ownership = _backup_lock_ownership.pop(owner_key, None)

    if ownership is None:
        return
    acquired_identity, owner_token, descriptor = ownership

    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        opened_identity = _file_identity_from_descriptor(descriptor)
        if opened_identity != acquired_identity:
            return
        if _backup_lock_token_from_descriptor(descriptor) != owner_token:
            return
        try:
            current_identity = _file_identity_from_path(lock_path)
        except FileNotFoundError:
            return
        if current_identity == acquired_identity:
            try:
                lock_path.unlink()
            except FileNotFoundError:
                return
    except OSError as exc:
        raise BackupError(
            f"Unable to remove backup lock file at {lock_path}: {exc}"
        ) from exc
    finally:
        os.close(descriptor)


def _backup_lock_owner_key(lock_path: Path) -> _BackupLockOwnerKey:
    """Bind process-local ownership to the acquiring execution thread."""
    return os.getpid(), threading.get_ident(), lock_path


def _file_identity_from_descriptor(descriptor: int) -> tuple[int, int]:
    """Return the device and inode identity held by an open descriptor."""
    stat_result = os.fstat(descriptor)
    return stat_result.st_dev, stat_result.st_ino


def _file_identity_from_path(lock_path: Path) -> tuple[int, int]:
    """Return the current device and inode identity at a lock pathname."""
    stat_result = lock_path.stat()
    return stat_result.st_dev, stat_result.st_ino


def _backup_lock_token_from_descriptor(descriptor: int) -> str | None:
    """Read a private acquisition token from one locked descriptor."""
    os.lseek(descriptor, 0, os.SEEK_SET)
    chunks: list[bytes] = []
    while chunk := os.read(descriptor, 8192):
        chunks.append(chunk)
    try:
        data = json.loads(b"".join(chunks).decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError:
        return None
    token = data.get("owner_token") if isinstance(data, dict) else None
    return token if isinstance(token, str) else None


def _write_descriptor(descriptor: int, payload: bytes) -> None:
    """Write a complete payload even when the OS accepts only a prefix."""
    remaining = memoryview(payload)
    while remaining:
        written = os.write(descriptor, remaining)
        if written <= 0:
            raise OSError("backup lock write made no progress")
        remaining = remaining[written:]


def _cleanup_owned_backup_lock(
    lock_path: Path, acquired_identity: tuple[int, int]
) -> str | None:
    """Remove a failed acquisition only while its inode remains at the path."""
    try:
        current_identity = _file_identity_from_path(lock_path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return str(exc)
    if current_identity != acquired_identity:
        return None
    return _cleanup_local_backup_file(lock_path)


def _cleanup_local_backup_file(local_path: Path) -> str | None:
    """Delete a local backup file and return an error message if cleanup fails."""
    try:
        local_path.unlink(missing_ok=True)
    except OSError as exc:
        return str(exc)
    return None


__all__ = [
    "BackupLockError",
    "BackupLockReleaseError",
    "StagedAdminRestoreUpload",
    "_acquire_backup_lock",
    "_backup_creation_lock",
    "_canonical_catalog_identity",
    "_cleanup_local_backup_file",
    "_clear_stale_backup_lock",
    "_lifecycle_advisory_lock_key",
    "_lifecycle_lock_identity",
    "_release_backup_lock",
    "catalog_maintenance_lease",
    "lifecycle_lease",
    "lifecycle_lease_directory",
]
