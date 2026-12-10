"""PostgreSQL integration tests for the lifecycle advisory lock.

These tests use the backups suite's disposable PostgreSQL database.  They prove
the property the file lease could not: one direct session's lifecycle lock
blocks another session to the same database even when the two connections spell
the host differently, and the lock is released with its session.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from django.db import connection

from quickscale_core.dr_engine._connection import ResolvedBackupConnection
from quickscale_core.dr_engine._lock import (
    BackupLockError,
    _LIFECYCLE_LOCK_FILENAME,
    _acquire_backup_lock,
    _lifecycle_advisory_lock_key,
    _release_backup_lock,
    lifecycle_lease,
    lifecycle_lease_directory,
)

pytestmark = pytest.mark.django_db(transaction=True)


def _alternate_host(host: str) -> str:
    """Return a different spelling of *host* that reaches the same server."""
    normalized = host or "localhost"
    if normalized == "localhost":
        return "127.0.0.1"
    if normalized == "127.0.0.1":
        return "localhost"
    if normalized.upper() != normalized:
        return normalized.upper()
    if normalized.lower() != normalized:
        return normalized.lower()
    return normalized


def _resolved(host: str) -> ResolvedBackupConnection:
    settings = dict(connection.settings_dict)
    settings["HOST"] = host
    return ResolvedBackupConnection(settings=settings, url=None, source="test")


def test_two_host_spellings_of_one_database_take_one_lock(tmp_path: Path) -> None:
    settings = dict(connection.settings_dict)
    original_host = str(settings.get("HOST") or "localhost")
    alternate_host = _alternate_host(original_host)
    first = _resolved(original_host)
    second = _resolved(alternate_host)

    assert _lifecycle_advisory_lock_key(settings) == _lifecycle_advisory_lock_key(
        {**settings, "HOST": alternate_host}
    )

    with lifecycle_lease(tmp_path, settings, resolved_connection=first):
        with pytest.raises(BackupLockError, match="already in progress"):
            with lifecycle_lease(tmp_path, settings, resolved_connection=second):
                pass  # pragma: no cover - the second session must be refused

    # The first session released the lock, so the other spelling can take it.
    with lifecycle_lease(tmp_path, settings, resolved_connection=second):
        pass


def test_live_legacy_file_lease_blocks_the_database_lock(tmp_path: Path) -> None:
    settings = dict(connection.settings_dict)
    legacy_path = _acquire_backup_lock(
        lifecycle_lease_directory(tmp_path, settings),
        lock_filename=_LIFECYCLE_LOCK_FILENAME,
    )
    try:
        with pytest.raises(BackupLockError, match="already in progress"):
            with lifecycle_lease(tmp_path, settings):
                pass  # pragma: no cover - the old holder must still block
    finally:
        _release_backup_lock(legacy_path)
