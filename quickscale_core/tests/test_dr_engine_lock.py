"""Tests for quickscale_core.dr_engine._lock — backup lock lifecycle."""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from quickscale_core.dr_engine import _lock as lock_module
from quickscale_core.dr_engine._lock import (
    BackupLockError,
    BackupLockReleaseError,
    StagedAdminRestoreUpload,
    _LIFECYCLE_LOCK_FILENAME,
    _acquire_backup_lock,
    _backup_creation_lock,
    _cleanup_local_backup_file,
    _clear_stale_backup_lock,
    _release_backup_lock,
    lifecycle_lease,
    lifecycle_lease_directory,
)
from quickscale_core.dr_engine.primitives import BackupConfigurationError, BackupError


# ---------------------------------------------------------------------------
# Dataclass
# ---------------------------------------------------------------------------


class TestStagedAdminRestoreUpload:
    def test_fields(self) -> None:
        """Verify the frozen dataclass stores all expected fields."""
        entry = StagedAdminRestoreUpload(
            local_path=Path("/tmp/restore.dump"),
            checksum_sha256="abc123",
            size_bytes=4096,
        )
        assert entry.local_path == Path("/tmp/restore.dump")
        assert entry.checksum_sha256 == "abc123"
        assert entry.size_bytes == 4096

    def test_frozen(self) -> None:
        """Verify the dataclass is frozen (immutable)."""
        entry = StagedAdminRestoreUpload(
            local_path=Path("/tmp/x"), checksum_sha256="a", size_bytes=1
        )
        with pytest.raises(AttributeError):
            entry.size_bytes = 2  # type: ignore[misc]


# ---------------------------------------------------------------------------
# _backup_creation_lock (context manager)
# ---------------------------------------------------------------------------


class TestBackupCreationLock:
    def test_acquire_and_release(self, tmp_path: Path) -> None:
        """Context manager acquires lock, yields, then releases."""
        lock_filename = ".quickscale-backup-create.lock"
        lock_path = tmp_path / lock_filename

        assert not lock_path.exists()
        with _backup_creation_lock(tmp_path):
            assert lock_path.exists()
            data = json.loads(lock_path.read_text())
            assert "pid" in data
            assert "created_at" in data
        # Lock file should be removed after context exits
        assert not lock_path.exists()

    def test_raises_when_already_locked(self, tmp_path: Path) -> None:
        """Acquiring a second lock on the same directory raises BackupLockError."""
        lock_path = tmp_path / ".quickscale-backup-create.lock"
        lock_path.write_text("{}")

        old_mtime = time.time() - 1
        os.utime(lock_path, (old_mtime, old_mtime))
        # The lock file we just created is not stale (it's not old enough)
        # Actually with timestamp-based check, we risk flakiness.
        # Instead, use a known recent mtime that won't trigger stale logic.
        # We need the mtime to be MORE recent than _LOCK_TIMEOUT_SECONDS (300)
        # to NOT be stale. Creating it now means it's fresh, so _clear_stale
        # returns False and BackupLockError is raised.
        with pytest.raises(BackupLockError, match="already in progress"):
            with _backup_creation_lock(tmp_path):
                pass  # pragma: no cover


# ---------------------------------------------------------------------------
# _acquire_backup_lock
# ---------------------------------------------------------------------------


class TestAcquireBackupLock:
    def test_happy_path(self, tmp_path: Path) -> None:
        """Creates lock file, writes JSON PID metadata, returns lock path."""
        lock_path = _acquire_backup_lock(tmp_path)
        assert lock_path == tmp_path / ".quickscale-backup-create.lock"
        assert lock_path.exists()
        data = json.loads(lock_path.read_text())
        assert data["pid"] == os.getpid()
        assert "created_at" in data
        assert len(data["owner_token"]) == 32
        _release_backup_lock(lock_path)

    def test_with_explicit_now(self, tmp_path: Path) -> None:
        """Passing an explicit 'now' uses that timestamp in the payload."""
        fixed_now = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
        lock_path = _acquire_backup_lock(tmp_path, now=fixed_now)
        data = json.loads(lock_path.read_text())
        assert data["created_at"] == "2026-06-15T12:00:00+00:00"
        _release_backup_lock(lock_path)

    def test_clears_stale_lock_and_retries(self, tmp_path: Path) -> None:
        """When a stale lock exists, it is cleared and a new one is created."""
        lock_path = tmp_path / ".quickscale-backup-create.lock"
        # Create a lock file that looks very old (well past 300s timeout)
        lock_path.write_text("stale data")
        old_stamp = time.time() - 600  # 10 minutes old
        os.utime(lock_path, (old_stamp, old_stamp))
        assert lock_path.exists()

        result = _acquire_backup_lock(tmp_path)
        assert result == lock_path
        # The stale lock should have been replaced with fresh JSON metadata
        data = json.loads(lock_path.read_text())
        assert data["pid"] == os.getpid()
        _release_backup_lock(result)

    def test_raises_when_stale_lock_cannot_be_cleared(self, tmp_path: Path) -> None:
        """A non-stale lock raises BackupLockError."""
        lock_path = tmp_path / ".quickscale-backup-create.lock"
        lock_path.write_text("fresh lock")
        # Use a current mtime — lock is not stale
        with pytest.raises(BackupLockError, match="already in progress"):
            _acquire_backup_lock(tmp_path)

    def test_mkdir_creates_parents(self, tmp_path: Path) -> None:
        """mkdir parents=True creates the directory tree if missing."""
        nested = tmp_path / "a" / "b" / "c"
        lock_path = _acquire_backup_lock(nested)
        assert nested.is_dir()
        assert lock_path.exists()
        _release_backup_lock(lock_path)

    def test_oserror_on_open_raises_backup_error(self, tmp_path: Path) -> None:
        """An unexpected OSError from os.open raises BackupError."""
        with patch("os.open", side_effect=OSError("open failed")):
            with pytest.raises(BackupError, match="Unable to create backup lock"):
                _acquire_backup_lock(tmp_path)

    def test_oserror_on_write(self, tmp_path: Path) -> None:
        """An OSError from os.write raises BackupError and cleans up."""
        with patch.object(lock_module.os, "write", side_effect=OSError("write failed")):
            with pytest.raises(BackupError, match="Unable to write backup lock") as exc:
                _acquire_backup_lock(tmp_path)
            error_text = str(exc.value)
            assert "write failed" in error_text

    def test_partial_write_completes_lock_metadata(self, tmp_path: Path) -> None:
        """A short regular-file write is completed before acquisition returns."""
        real_write = lock_module.os.write
        write_calls = 0

        def short_first_write(descriptor: int, payload: bytes) -> int:
            nonlocal write_calls
            write_calls += 1
            chunk = payload[:1] if write_calls == 1 else payload
            return real_write(descriptor, chunk)

        with patch.object(lock_module.os, "write", side_effect=short_first_write):
            lock_path = _acquire_backup_lock(tmp_path)

        assert write_calls >= 2
        assert json.loads(lock_path.read_text())["pid"] == os.getpid()
        _release_backup_lock(lock_path)

    def test_failed_write_preserves_replacement_inode(self, tmp_path: Path) -> None:
        """Failed acquisition cleanup cannot remove a replacement pathname."""
        lock_path = tmp_path / ".quickscale-backup-create.lock"
        replacement_source = tmp_path / "replacement-source"
        replacement_source.write_text("replacement")

        def replace_then_fail(*_args, **_kwargs) -> None:
            lock_path.unlink()
            replacement_source.rename(lock_path)
            raise OSError("write failed")

        with patch.object(lock_module.os, "write", side_effect=replace_then_fail):
            with pytest.raises(BackupError, match="Unable to write backup lock"):
                _acquire_backup_lock(tmp_path)

        assert lock_path.read_text() == "replacement"


# ---------------------------------------------------------------------------
# _clear_stale_backup_lock
# ---------------------------------------------------------------------------


class TestClearStaleBackupLock:
    def test_no_lock_file_returns_true(self, tmp_path: Path) -> None:
        """When the lock file does not exist, return True (no contention)."""
        lock_path = tmp_path / ".nonexistent.lock"
        now = datetime.now(timezone.utc)
        assert _clear_stale_backup_lock(lock_path, now=now) is True

    def test_lock_not_stale_returns_false(self, tmp_path: Path) -> None:
        """When the lock is recent (within timeout), return False."""
        lock_path = tmp_path / ".fresh.lock"
        lock_path.write_text("fresh")
        now = datetime.now(timezone.utc)
        assert _clear_stale_backup_lock(lock_path, now=now) is False

    def test_lock_stale_removes_and_returns_true(self, tmp_path: Path) -> None:
        """A lock older than the timeout is removed and returns True."""
        lock_path = tmp_path / ".stale.lock"
        lock_path.write_text("stale")
        old_stamp = time.time() - 600  # 10 min > 300s timeout
        os.utime(lock_path, (old_stamp, old_stamp))
        now = datetime.now(timezone.utc)
        result = _clear_stale_backup_lock(lock_path, now=now)
        assert result is True
        assert not lock_path.exists()

    def test_oserror_on_unlink_raises_backup_error(self, tmp_path: Path) -> None:
        """OSError while unlinking a stale lock raises BackupError."""
        lock_path = tmp_path / ".stale_lock_unlink_error.lock"
        lock_path.write_text("stale")
        old_stamp = time.time() - 600
        os.utime(lock_path, (old_stamp, old_stamp))
        with patch.object(Path, "unlink", side_effect=OSError("unlink failed")):
            with pytest.raises(BackupError, match="Unable to clear stale backup lock"):
                _clear_stale_backup_lock(lock_path, now=datetime.now(timezone.utc))


# ---------------------------------------------------------------------------
# _release_backup_lock
# ---------------------------------------------------------------------------


class TestReleaseBackupLock:
    def test_release_without_acquisition_preserves_lock_file(
        self, tmp_path: Path
    ) -> None:
        """An unowned release cannot remove another execution's lock."""
        lock_path = tmp_path / ".lock"
        lock_path.write_text("data")
        _release_backup_lock(lock_path)
        assert lock_path.read_text() == "data"

    def test_release_file_not_found_is_silent(self, tmp_path: Path) -> None:
        """Releasing a lock that does not exist is a no-op."""
        lock_path = tmp_path / ".nonexistent.lock"
        _release_backup_lock(lock_path)  # should not raise

    def test_release_oserror_raises_backup_error(self, tmp_path: Path) -> None:
        """OSError during release raises BackupError."""
        lock_path = _acquire_backup_lock(tmp_path)
        with patch.object(Path, "unlink", side_effect=OSError("unlink failed")):
            with pytest.raises(BackupError, match="Unable to remove backup lock"):
                _release_backup_lock(lock_path)
        lock_path.unlink()

    def test_release_preserves_replacement_inode(self, tmp_path: Path) -> None:
        """A replacement created after acquire is not removed by release."""
        lock_path = _acquire_backup_lock(tmp_path)
        acquired_identity = (lock_path.stat().st_dev, lock_path.stat().st_ino)
        replacement_source = tmp_path / "replacement-source"
        replacement_source.write_text("replacement")
        lock_path.unlink()
        replacement_source.rename(lock_path)
        replacement_identity = (lock_path.stat().st_dev, lock_path.stat().st_ino)

        _release_backup_lock(lock_path)

        assert replacement_identity != acquired_identity
        assert lock_path.read_text() == "replacement"
        assert all(
            identity != acquired_identity
            for identity, _token, _descriptor in lock_module._backup_lock_ownership.values()
        )
        lock_path.unlink()

    def test_release_preserves_same_inode_with_changed_owner_token(
        self, tmp_path: Path
    ) -> None:
        """An inode match alone cannot authorize release of a later owner."""
        lock_path = _acquire_backup_lock(tmp_path)
        replacement = json.loads(lock_path.read_text())
        replacement["owner_token"] = "later-owner"
        lock_path.write_text(json.dumps(replacement))

        _release_backup_lock(lock_path)

        assert json.loads(lock_path.read_text())["owner_token"] == "later-owner"

    def test_release_keeps_later_thread_acquisition(self, tmp_path: Path) -> None:
        """An earlier holder cannot release a later holder's replacement."""
        first_acquired = threading.Event()
        second_acquired = threading.Event()
        release_first = threading.Event()
        first_released = threading.Event()
        release_second = threading.Event()
        second_identity: list[tuple[int, int]] = []
        errors: list[Exception] = []

        def first_holder() -> None:
            try:
                lock_path = _acquire_backup_lock(tmp_path)
                first_acquired.set()
                if not release_first.wait(timeout=5):
                    raise AssertionError("first release was not signaled")
                _release_backup_lock(lock_path)
                first_released.set()
            except (AssertionError, BackupError, OSError) as exc:
                errors.append(exc)

        def second_holder() -> None:
            try:
                if not first_acquired.wait(timeout=5):
                    raise AssertionError("first acquisition did not complete")
                lock_path = tmp_path / ".quickscale-backup-create.lock"
                lock_path.unlink()
                lock_path = _acquire_backup_lock(tmp_path)
                second_identity.append(
                    (lock_path.stat().st_dev, lock_path.stat().st_ino)
                )
                second_acquired.set()
                if not release_second.wait(timeout=5):
                    raise AssertionError("second release was not signaled")
                _release_backup_lock(lock_path)
            except (AssertionError, BackupError, OSError) as exc:
                errors.append(exc)

        first_thread = threading.Thread(target=first_holder)
        second_thread = threading.Thread(target=second_holder)
        first_thread.start()
        second_thread.start()
        assert second_acquired.wait(timeout=5)
        release_first.set()
        assert first_released.wait(timeout=5)

        lock_path = tmp_path / ".quickscale-backup-create.lock"
        assert (lock_path.stat().st_dev, lock_path.stat().st_ino) == second_identity[0]

        release_second.set()
        first_thread.join(timeout=5)
        second_thread.join(timeout=5)
        assert not first_thread.is_alive()
        assert not second_thread.is_alive()
        assert errors == []
        assert not lock_path.exists()


class TestLiveLockProtection:
    def test_live_holder_is_not_reclaimed_as_stale(self, tmp_path: Path) -> None:
        """A held lock is never removed, even when its mtime is past the lease."""
        lock_path = tmp_path / ".quickscale-backup-create.lock"
        lock_path.write_text("seeded live", encoding="utf-8")
        old_stamp = time.time() - 600
        os.utime(lock_path, (old_stamp, old_stamp))
        descriptor = os.open(lock_path, os.O_RDWR)
        lock_module.fcntl.flock(descriptor, lock_module.fcntl.LOCK_EX)

        try:
            with pytest.raises(BackupLockError, match="already in progress"):
                _acquire_backup_lock(
                    tmp_path,
                    now=datetime.now(timezone.utc) + timedelta(seconds=900),
                )
            assert lock_path.exists()
            assert lock_path.read_text(encoding="utf-8") == "seeded live"
        finally:
            os.close(descriptor)

    def test_stale_lock_is_reclaimed_after_its_holder_exits(
        self, tmp_path: Path
    ) -> None:
        """A crashed holder's old lock is reclaimed once flock is free."""
        lock_path = tmp_path / ".quickscale-backup-create.lock"
        lock_path.write_text("crashed holder", encoding="utf-8")
        old_stamp = time.time() - 600
        os.utime(lock_path, (old_stamp, old_stamp))

        acquired = _acquire_backup_lock(
            tmp_path, now=datetime.now(timezone.utc) + timedelta(seconds=900)
        )

        assert acquired == lock_path
        assert json.loads(lock_path.read_text())["pid"] == os.getpid()
        _release_backup_lock(acquired)

    def test_live_backup_longer_than_the_lease_keeps_its_lock(
        self, tmp_path: Path
    ) -> None:
        """A backup running past the 300 s lease still owns the lock."""
        started = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)

        with _backup_creation_lock(tmp_path, now=started):
            lock_path = tmp_path / ".quickscale-backup-create.lock"
            # The filesystem stamps "now"; make the live lock look older than
            # the contender's lease cutoff so only the held flock can prove
            # that its owner is alive.
            os.utime(lock_path, (started.timestamp(), started.timestamp()))
            later = started + timedelta(seconds=900)
            with pytest.raises(BackupLockError, match="already in progress"):
                _acquire_backup_lock(tmp_path, now=later)
            assert lock_path.exists()

        with _backup_creation_lock(tmp_path, now=later):
            pass


# ---------------------------------------------------------------------------
# _cleanup_local_backup_file
# ---------------------------------------------------------------------------


class TestCleanupLocalBackupFile:
    def test_cleanup_success_returns_none(self, tmp_path: Path) -> None:
        """Successful deletion returns None."""
        target = tmp_path / "file.txt"
        target.write_text("data")
        result = _cleanup_local_backup_file(target)
        assert result is None
        assert not target.exists()

    def test_cleanup_missing_file_is_silent(self, tmp_path: Path) -> None:
        """Missing file (missing_ok=True) returns None without error."""
        target = tmp_path / "nonexistent.txt"
        result = _cleanup_local_backup_file(target)
        assert result is None

    def test_cleanup_oserror_returns_error_string(self, tmp_path: Path) -> None:
        """OSError during cleanup returns the error message as a string."""
        target = tmp_path / "protected.txt"
        target.write_text("data")
        with patch.object(Path, "unlink", side_effect=OSError("permission denied")):
            result = _cleanup_local_backup_file(target)
            assert result is not None
            assert "permission denied" in result


# ---------------------------------------------------------------------------
# _backup_creation_lock — three-turn retry exhausted
# ---------------------------------------------------------------------------


class TestBackupCreationLockExhausted:
    def test_two_stale_cycles_exhausted_raises(self, tmp_path: Path) -> None:
        """_acquire_backup_lock exhausts 2 retries when os.open always gets
        FileExistsError and clear_stale always returns True."""
        # Patch os.open to always raise FileExistsError, and make
        # _clear_stale_backup_lock always return True so we exhaust
        # the loop and hit the fallback raise on line 114.
        with (
            patch(
                "os.open",
                side_effect=FileExistsError(),
            ),
            patch(
                "quickscale_core.dr_engine._lock._clear_stale_backup_lock",
                return_value=True,
            ),
        ):
            with pytest.raises(BackupLockError, match="already in progress"):
                _acquire_backup_lock(tmp_path)


# ---------------------------------------------------------------------------
# lifecycle_lease
# ---------------------------------------------------------------------------


_SQLITE_SETTINGS: dict[str, str] = {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": "test.sqlite3",
}
_POSTGRESQL_SETTINGS: dict[str, str] = {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": "app",
    "HOST": "db.internal",
    "PORT": "5432",
    "USER": "runtime_role",
    "PASSWORD": "",
}


class _FakeCursor:
    """A cursor that records its statements and returns queued rows."""

    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self._rows = list(rows)
        self.executed: list[tuple[str, tuple[object, ...]]] = []

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, statement: str, parameters: tuple[object, ...]) -> None:
        self.executed.append((statement, parameters))

    def fetchone(self) -> tuple[object, ...]:
        return self._rows.pop(0)


class _FakeDatabaseConnection:
    """A direct-session double with one queued result per SQL call."""

    def __init__(self, lock_results: list[bool]) -> None:
        self.cursor_instance = _FakeCursor([(result,) for result in lock_results])
        self.closed = False

    def cursor(self) -> _FakeCursor:
        return self.cursor_instance

    def get_backend_pid(self) -> int:
        return 1234

    def close(self) -> None:
        self.closed = True


def _resolved_postgres(host: str = "db.internal") -> SimpleNamespace:
    return SimpleNamespace(
        url=f"postgresql://backup:secret@{host}:5432/app",
        settings={**_POSTGRESQL_SETTINGS, "HOST": host},
        source="QS_BACKUPS_DB_URL",
    )


class TestLifecycleLeaseFileFallback:
    def test_non_postgresql_uses_the_file_lease(self, tmp_path: Path) -> None:
        lock_path = (
            lifecycle_lease_directory(tmp_path, _SQLITE_SETTINGS)
            / _LIFECYCLE_LOCK_FILENAME
        )

        with lifecycle_lease(tmp_path, _SQLITE_SETTINGS):
            assert lock_path.exists()
            assert json.loads(lock_path.read_text())["pid"] == os.getpid()

        assert not lock_path.exists()

    def test_create_and_lifecycle_locks_do_not_block_each_other(
        self, tmp_path: Path
    ) -> None:
        with _backup_creation_lock(tmp_path):
            with lifecycle_lease(tmp_path, _SQLITE_SETTINGS):
                assert (tmp_path / ".quickscale-backup-create.lock").exists()
                assert (
                    lifecycle_lease_directory(tmp_path, _SQLITE_SETTINGS)
                    / _LIFECYCLE_LOCK_FILENAME
                ).exists()

    def test_live_lifecycle_lock_reports_operation_busy(self, tmp_path: Path) -> None:
        lock_path = _acquire_backup_lock(
            lifecycle_lease_directory(tmp_path, _SQLITE_SETTINGS),
            lock_filename=_LIFECYCLE_LOCK_FILENAME,
        )
        try:
            with pytest.raises(
                BackupLockError,
                match="backup maintenance operation is already",
            ):
                with lifecycle_lease(tmp_path, _SQLITE_SETTINGS):
                    pass  # pragma: no cover
        finally:
            _release_backup_lock(lock_path)

    def test_killed_holder_releases_the_file_lease(self, tmp_path: Path) -> None:
        directory = lifecycle_lease_directory(tmp_path, _SQLITE_SETTINGS)
        directory.mkdir(parents=True)
        lock_path = directory / _LIFECYCLE_LOCK_FILENAME
        lock_path.write_text("{}")
        old_mtime = time.time() - 1
        os.utime(lock_path, (old_mtime, old_mtime))

        # A released flock is the liveness oracle; the mtime grace keeps a
        # just-created lock from being stolen before its owner flocks it.
        stale_now = datetime.now(timezone.utc) + timedelta(seconds=400)
        with lifecycle_lease(tmp_path, _SQLITE_SETTINGS, now=stale_now):
            assert lock_path.exists()
        assert not lock_path.exists()

    def test_release_failure_after_the_body_completes_is_release_only(
        self, tmp_path: Path
    ) -> None:
        lock_path = (
            lifecycle_lease_directory(tmp_path, _SQLITE_SETTINGS)
            / _LIFECYCLE_LOCK_FILENAME
        )

        with patch.object(
            lock_module,
            "_release_backup_lock",
            side_effect=BackupError("lease file could not be removed"),
        ):
            with pytest.raises(
                BackupLockReleaseError,
                match="could not be released after the operation completed",
            ):
                with lifecycle_lease(tmp_path, _SQLITE_SETTINGS):
                    pass

        try:
            _release_backup_lock(lock_path)
        finally:
            lock_path.unlink(missing_ok=True)


class TestLifecycleAdvisoryLock:
    def test_postgresql_uses_the_database_key_and_a_direct_session(
        self, tmp_path: Path
    ) -> None:
        resolved = _resolved_postgres()
        fake = _FakeDatabaseConnection([True, True])
        key = lock_module._lifecycle_advisory_lock_key(_POSTGRESQL_SETTINGS)

        with patch.object(
            lock_module,
            "_open_lifecycle_connection",
            return_value=fake,
        ) as opener:
            with lifecycle_lease(
                tmp_path,
                _POSTGRESQL_SETTINGS,
                resolved_connection=resolved,
            ):
                assert fake.cursor_instance.executed == [
                    ("SELECT pg_try_advisory_lock(%s)", (key,))
                ]

        opener.assert_called_once_with(resolved)
        assert fake.cursor_instance.executed == [
            ("SELECT pg_try_advisory_lock(%s)", (key,)),
            ("SELECT pg_advisory_unlock(%s)", (key,)),
        ]
        assert fake.closed is True

    def test_release_failure_after_the_body_completes_is_release_only(
        self, tmp_path: Path
    ) -> None:
        fake = _FakeDatabaseConnection([True, False])
        key = lock_module._lifecycle_advisory_lock_key(_POSTGRESQL_SETTINGS)

        with patch.object(
            lock_module,
            "_open_lifecycle_connection",
            return_value=fake,
        ):
            with pytest.raises(
                BackupLockReleaseError,
                match="could not be released after the operation completed",
            ) as exc:
                with lifecycle_lease(
                    tmp_path,
                    _POSTGRESQL_SETTINGS,
                    resolved_connection=_resolved_postgres(),
                ):
                    pass

        assert fake.cursor_instance.executed == [
            ("SELECT pg_try_advisory_lock(%s)", (key,)),
            ("SELECT pg_advisory_unlock(%s)", (key,)),
        ]
        assert fake.closed is True
        assert "not held at release" in str(exc.value)

    def test_body_failure_keeps_the_body_error_when_release_also_fails(
        self, tmp_path: Path
    ) -> None:
        fake = _FakeDatabaseConnection([True, False])

        with patch.object(
            lock_module,
            "_open_lifecycle_connection",
            return_value=fake,
        ):
            with pytest.raises(ValueError, match="restore body failed") as exc:
                with lifecycle_lease(
                    tmp_path,
                    _POSTGRESQL_SETTINGS,
                    resolved_connection=_resolved_postgres(),
                ):
                    raise ValueError("restore body failed")

        assert not isinstance(exc.value, BackupLockReleaseError)
        assert any("could not be released" in note for note in exc.value.__notes__)
        assert fake.closed is True

    def test_busy_lock_refuses_and_closes_the_session(self, tmp_path: Path) -> None:
        fake = _FakeDatabaseConnection([False])
        key = lock_module._lifecycle_advisory_lock_key(_POSTGRESQL_SETTINGS)

        with patch.object(
            lock_module,
            "_open_lifecycle_connection",
            return_value=fake,
        ):
            with pytest.raises(
                BackupLockError,
                match="backup maintenance operation is already",
            ):
                with lifecycle_lease(
                    tmp_path,
                    _POSTGRESQL_SETTINGS,
                    resolved_connection=_resolved_postgres(),
                ):
                    pass  # pragma: no cover

        assert fake.cursor_instance.executed == [
            ("SELECT pg_try_advisory_lock(%s)", (key,))
        ]
        assert fake.closed is True

    def test_live_legacy_file_lease_still_blocks_the_advisory_lock(
        self, tmp_path: Path
    ) -> None:
        legacy_path = _acquire_backup_lock(
            lifecycle_lease_directory(tmp_path, _POSTGRESQL_SETTINGS),
            lock_filename=_LIFECYCLE_LOCK_FILENAME,
        )
        fake = _FakeDatabaseConnection([True, True])
        key = lock_module._lifecycle_advisory_lock_key(_POSTGRESQL_SETTINGS)

        try:
            with patch.object(
                lock_module,
                "_open_lifecycle_connection",
                return_value=fake,
            ):
                with pytest.raises(BackupLockError, match="already in progress"):
                    with lifecycle_lease(
                        tmp_path,
                        _POSTGRESQL_SETTINGS,
                        resolved_connection=_resolved_postgres(),
                    ):
                        pass  # pragma: no cover
        finally:
            _release_backup_lock(legacy_path)

        assert fake.cursor_instance.executed == [
            ("SELECT pg_try_advisory_lock(%s)", (key,)),
            ("SELECT pg_advisory_unlock(%s)", (key,)),
        ]
        assert fake.closed is True

    def test_stale_legacy_file_lease_is_cleared(self, tmp_path: Path) -> None:
        directory = lifecycle_lease_directory(tmp_path, _POSTGRESQL_SETTINGS)
        directory.mkdir(parents=True)
        legacy_path = directory / _LIFECYCLE_LOCK_FILENAME
        legacy_path.write_text("stale")
        old_stamp = time.time() - 600
        os.utime(legacy_path, (old_stamp, old_stamp))
        fake = _FakeDatabaseConnection([True, True])

        with patch.object(
            lock_module,
            "_open_lifecycle_connection",
            return_value=fake,
        ):
            with lifecycle_lease(
                tmp_path,
                _POSTGRESQL_SETTINGS,
                resolved_connection=_resolved_postgres(),
            ):
                assert not legacy_path.exists()

        assert fake.closed is True

    def test_unresolved_postgresql_lease_uses_the_guarded_connection(
        self, tmp_path: Path
    ) -> None:
        resolved = _resolved_postgres()
        fake = _FakeDatabaseConnection([True, True])

        with (
            patch(
                "quickscale_core.dr_engine._connection"
                ".resolve_guarded_backup_connection",
                return_value=resolved,
            ) as resolver,
            patch.object(
                lock_module,
                "_open_lifecycle_connection",
                return_value=fake,
            ),
        ):
            with lifecycle_lease(tmp_path, _POSTGRESQL_SETTINGS):
                pass

        resolver.assert_called_once_with(
            _POSTGRESQL_SETTINGS,
            operation="lifecycle",
            verify_role=False,
        )

    def test_non_postgresql_never_resolves_a_backup_connection(
        self, tmp_path: Path
    ) -> None:
        with patch(
            "quickscale_core.dr_engine._connection.resolve_guarded_backup_connection"
        ) as resolver:
            with lifecycle_lease(tmp_path, _SQLITE_SETTINGS):
                pass

        resolver.assert_not_called()


class TestLifecycleAdvisoryKey:
    def test_key_follows_the_database_name_not_the_host_or_role(self) -> None:
        key = lock_module._lifecycle_advisory_lock_key

        assert key({"NAME": "app", "HOST": "one", "USER": "a"}) == key(
            {"NAME": "app", "HOST": "two", "USER": "b"}
        )
        assert key({"NAME": "app"}) != key({"NAME": "other"})

    def test_missing_database_name_is_refused(self) -> None:
        with pytest.raises(BackupConfigurationError, match="NAME"):
            lock_module._lifecycle_advisory_lock_key({})


class TestLifecycleLeaseDirectory:
    def test_configured_project_uses_its_private_state_area(
        self, tmp_path: Path
    ) -> None:
        from quickscale_core.dr_engine._lock import lifecycle_lease_directory

        directory = lifecycle_lease_directory(
            tmp_path,
            {
                "ENGINE": "django.db.backends.postgresql",
                "HOST": "db.internal",
                "PORT": "5432",
                "NAME": "app",
            },
        )

        assert directory.parent == tmp_path / ".quickscale" / "backups" / "lifecycle"
        assert directory.parent.parent == tmp_path / ".quickscale" / "backups"
        assert len(directory.name) == 16

    def test_role_differences_share_the_lifecycle_identity(self) -> None:
        from quickscale_core.dr_engine._lock import lifecycle_lease_directory

        serving_role = {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": "db.internal",
            "PORT": "5432",
            "NAME": "app",
            "USER": "serving_role",
        }
        backup_role = {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": "db.internal",
            "PORT": "5432",
            "NAME": "app",
            "USER": "backup_role",
        }

        assert lifecycle_lease_directory(
            "/srv/project", serving_role
        ) == lifecycle_lease_directory("/srv/project", backup_role)

    def test_a_different_target_database_uses_a_different_lease(self) -> None:
        from quickscale_core.dr_engine._lock import lifecycle_lease_directory

        base = {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": "db.internal",
            "PORT": "5432",
        }

        assert lifecycle_lease_directory(
            "/srv/project", {**base, "NAME": "app_one"}
        ) != lifecycle_lease_directory("/srv/project", {**base, "NAME": "app_two"})

    def test_unconfigured_process_keeps_the_host_temporary_directory(self) -> None:
        from quickscale_core.dr_engine._lock import lifecycle_lease_directory

        directory = lifecycle_lease_directory(
            None,
            {
                "ENGINE": "django.db.backends.postgresql",
                "HOST": "db.internal",
                "PORT": "5432",
                "NAME": "app",
            },
        )

        assert "quickscale-backup-restore" in str(directory)


class TestCatalogMaintenanceLease:
    def test_canonical_identity_normalizes_like_artifact_identity(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("PGPORT", raising=False)
        settings = {
            "ENGINE": " django.db.backends.postgresql ",
            "HOST": " DB.Example.COM ",
            "PORT": "",
            "NAME": " app ",
            "USER": "runtime_role",
            "PASSWORD": "s3cr3t",
        }
        identity = lock_module._canonical_catalog_identity(settings)

        assert identity == {
            "engine": "django.db.backends.postgresql",
            "host": "db.example.com",
            "port": "5432",
            "name": "app",
        }

        monkeypatch.setenv("PGPORT", "5544")
        overridden = lock_module._canonical_catalog_identity(settings)
        assert overridden["port"] == "5544"

        monkeypatch.setenv("PGHOST", "catalog-a.example,catalog-b.example")
        with pytest.raises(BackupConfigurationError, match="missing or ambiguous"):
            lock_module._canonical_catalog_identity({**settings, "HOST": ""})
        sqlite_identity = lock_module._canonical_catalog_identity(
            {
                "ENGINE": "django.db.backends.sqlite3",
                "HOST": "",
                "NAME": "db.sqlite3",
            }
        )
        assert sqlite_identity["host"] == ""

    @pytest.mark.parametrize(
        "settings",
        [
            {},
            {"ENGINE": "django.db.backends.postgresql"},
            {"NAME": "app"},
            {"ENGINE": "django.db.backends.postgresql", "NAME": ""},
            {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": "app",
                "HOST": "one.internal,two.internal",
            },
            {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": "app",
                "HOST": ["one.internal"],
            },
            {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": "app",
                "OPTIONS": {"dbname": "other"},
            },
            {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": "app",
                "OPTIONS": {"service": "catalog"},
            },
        ],
    )
    def test_missing_or_ambiguous_identity_is_refused(
        self, settings: dict[str, object]
    ) -> None:
        with pytest.raises(BackupConfigurationError, match="missing or ambiguous"):
            lock_module._canonical_catalog_identity(settings)

    def test_postgresql_takes_default_catalog_session_and_shared_key(
        self, tmp_path: Path
    ) -> None:
        fake = _FakeDatabaseConnection([True, True])
        key = lock_module._lifecycle_advisory_lock_key(_POSTGRESQL_SETTINGS)

        with (
            patch.object(
                lock_module,
                "_open_lifecycle_connection",
                return_value=fake,
            ) as opener,
            patch(
                "quickscale_core.dr_engine._connection"
                ".resolve_guarded_backup_connection"
            ) as resolver,
        ):
            with lock_module.catalog_maintenance_lease(tmp_path, _POSTGRESQL_SETTINGS):
                assert fake.cursor_instance.executed == [
                    ("SELECT pg_try_advisory_lock(%s)", (key,))
                ]

        resolver.assert_not_called()
        connection = opener.call_args.args[0]
        assert connection.source == "default catalog"
        assert connection.url is None
        assert connection.settings["NAME"] == "app"
        assert fake.cursor_instance.executed == [
            ("SELECT pg_try_advisory_lock(%s)", (key,)),
            ("SELECT pg_advisory_unlock(%s)", (key,)),
        ]
        assert fake.closed is True

    def test_catalog_lease_contends_with_lifecycle_lease_across_host_spellings(
        self, tmp_path: Path
    ) -> None:
        first = _FakeDatabaseConnection([True, True])
        second = _FakeDatabaseConnection([False])
        alternate_host = {**_POSTGRESQL_SETTINGS, "HOST": "DB.INTERNAL"}
        key = lock_module._lifecycle_advisory_lock_key(_POSTGRESQL_SETTINGS)

        with patch.object(
            lock_module,
            "_open_lifecycle_connection",
            side_effect=[first, second],
        ):
            with lock_module.catalog_maintenance_lease(tmp_path, _POSTGRESQL_SETTINGS):
                with pytest.raises(
                    BackupLockError,
                    match="backup maintenance operation is already",
                ):
                    with lifecycle_lease(
                        tmp_path,
                        alternate_host,
                        resolved_connection=_resolved_postgres("DB.INTERNAL"),
                    ):
                        pass  # pragma: no cover

        assert first.cursor_instance.executed[0] == (
            "SELECT pg_try_advisory_lock(%s)",
            (key,),
        )
        assert second.cursor_instance.executed == [
            ("SELECT pg_try_advisory_lock(%s)", (key,))
        ]
        assert second.closed is True

    def test_non_postgresql_uses_the_catalog_file_lease(self, tmp_path: Path) -> None:
        lock_path = (
            lifecycle_lease_directory(tmp_path, _SQLITE_SETTINGS)
            / _LIFECYCLE_LOCK_FILENAME
        )

        with lock_module.catalog_maintenance_lease(tmp_path, _SQLITE_SETTINGS):
            assert lock_path.exists()

        assert not lock_path.exists()

    def test_nested_non_postgresql_catalog_lease_reuses_the_held_file_lease(
        self, tmp_path: Path
    ) -> None:
        lock_path = (
            lifecycle_lease_directory(tmp_path, _SQLITE_SETTINGS)
            / _LIFECYCLE_LOCK_FILENAME
        )

        with lock_module.catalog_maintenance_lease(tmp_path, _SQLITE_SETTINGS) as outer:
            with lock_module.catalog_maintenance_lease(
                tmp_path, _SQLITE_SETTINGS
            ) as inner:
                assert inner is outer
                assert lock_path.exists()

        assert not lock_path.exists()

    def test_catalog_lease_refuses_missing_identity_before_session(
        self, tmp_path: Path
    ) -> None:
        with patch.object(lock_module, "_open_lifecycle_connection") as opener:
            with pytest.raises(BackupConfigurationError, match="missing or ambiguous"):
                with lock_module.catalog_maintenance_lease(
                    tmp_path,
                    {"ENGINE": "django.db.backends.postgresql"},
                ):
                    pass  # pragma: no cover

        opener.assert_not_called()

    def test_catalog_lease_resolves_default_settings_and_base_dir(
        self, tmp_path: Path
    ) -> None:
        lock_path = (
            lifecycle_lease_directory(tmp_path, _SQLITE_SETTINGS)
            / _LIFECYCLE_LOCK_FILENAME
        )
        with (
            patch(
                "django.db",
                SimpleNamespace(
                    connections={
                        "default": SimpleNamespace(settings_dict=dict(_SQLITE_SETTINGS))
                    }
                ),
            ),
            patch.object(
                lock_module,
                "_configured_catalog_base_dir",
                return_value=tmp_path,
            ),
        ):
            with lock_module.catalog_maintenance_lease():
                assert lock_path.exists()

        assert not lock_path.exists()

    def test_catalog_lease_refuses_unconfigured_default_settings(
        self, tmp_path: Path
    ) -> None:
        with patch("django.db", SimpleNamespace(connections={})):
            with pytest.raises(BackupConfigurationError, match="missing or ambiguous"):
                with lock_module.catalog_maintenance_lease(tmp_path):
                    pass  # pragma: no cover

    def test_nested_catalog_lease_reuses_the_held_session(self, tmp_path: Path) -> None:
        fake = _FakeDatabaseConnection([True, True])
        with patch.object(
            lock_module,
            "_open_lifecycle_connection",
            return_value=fake,
        ) as opener:
            with lock_module.catalog_maintenance_lease(
                tmp_path, _POSTGRESQL_SETTINGS
            ) as outer:
                with lock_module.catalog_maintenance_lease(
                    tmp_path, _POSTGRESQL_SETTINGS
                ) as inner:
                    assert inner is outer

        assert opener.call_count == 1

    def test_nested_catalog_lease_probes_case_variant_socket_host(
        self, tmp_path: Path
    ) -> None:
        """A case-only socket host difference must not reuse the held lease."""
        first = _FakeDatabaseConnection([True, True])
        second = _FakeDatabaseConnection([True, True])
        outer_settings = {**_POSTGRESQL_SETTINGS, "HOST": "/run/pg/Primary"}
        inner_settings = {**_POSTGRESQL_SETTINGS, "HOST": "/run/pg/primary"}
        with (
            patch.object(
                lock_module,
                "_open_lifecycle_connection",
                side_effect=[first, second],
            ) as opener,
            patch.object(
                lock_module, "_can_reuse_catalog_lease", return_value=False
            ) as can_reuse,
        ):
            with lock_module.catalog_maintenance_lease(
                tmp_path, outer_settings
            ) as outer:
                with lock_module.catalog_maintenance_lease(
                    tmp_path, inner_settings
                ) as inner:
                    assert inner is not outer

        assert opener.call_count == 2
        can_reuse.assert_called_once()

    def test_nested_catalog_lease_probes_implicit_outer_port(
        self, tmp_path: Path
    ) -> None:
        """A held lease from a blank-port endpoint cannot skip the probe."""
        first = _FakeDatabaseConnection([True, True])
        second = _FakeDatabaseConnection([True, True])
        outer_settings = {**_POSTGRESQL_SETTINGS, "PORT": ""}
        inner_settings = {**_POSTGRESQL_SETTINGS, "PORT": "5432"}
        with (
            patch.object(
                lock_module,
                "_open_lifecycle_connection",
                side_effect=[first, second],
            ) as opener,
            patch.object(
                lock_module, "_can_reuse_catalog_lease", return_value=False
            ) as can_reuse,
        ):
            with lock_module.catalog_maintenance_lease(
                tmp_path, outer_settings
            ) as outer:
                with lock_module.catalog_maintenance_lease(
                    tmp_path, inner_settings
                ) as inner:
                    assert inner is not outer

        assert opener.call_count == 2
        can_reuse.assert_called_once()


def test_restore_lease_engine_check_resolves_through_the_defining_module() -> None:
    """A defining-module engine-family patch controls the restore lease guard."""
    from quickscale_core.dr_engine import _primitives

    with patch.object(
        _primitives, "_database_engine_family", return_value="postgresql"
    ) as family:
        with pytest.raises(
            BackupLockError,
            match="requires a live lifecycle lease session",
        ):
            lock_module._require_restore_lease("simulated-engine", None)

    family.assert_called_once_with("simulated-engine")
