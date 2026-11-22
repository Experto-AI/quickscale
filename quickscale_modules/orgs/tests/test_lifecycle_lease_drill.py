"""Disposable-PostgreSQL purge/restore lifecycle-lease drill.

The drill races the two deliberate operator operations the shared lease
serializes: a restore that has passed its first purge preflight, and an
organization purge that completes while the restore is paused before it takes
the lease.  The restore re-checks the purge barrier after acquiring the lease:
the completed purge is recorded in the database history, so the restore
re-applies it and the purged organization stays absent instead of being
resurrected by the recovery point.

These tests use the suite's disposable PostgreSQL database.  The destructive
restore is replaced with a result stub, and the purge is the real management
command with its real database history and row deletion.
"""

from __future__ import annotations

import hashlib
import threading
from contextlib import contextmanager
from datetime import timedelta
from io import StringIO
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import override_settings
from django.utils import timezone

from quickscale_core.dr_engine import _lock
from quickscale_core.dr_engine._connection import ResolvedBackupConnection
from quickscale_core.dr_engine._restore import restore_backup_artifact
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked, RestoreResult
from quickscale_modules_backups.models import BackupArtifact
from quickscale_modules_orgs.management.commands import (
    quickscale_orgs_purge_organization as _purge_command,  # noqa: F401
)
from quickscale_modules_orgs.models import (
    Organization,
    OrganizationPurgeHistory,
    OrganizationRestoreAttempt,
)

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _stub_archive_catalog_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """The placeholder artifact bytes are not a real custom archive."""
    monkeypatch.setattr(
        "quickscale_core.dr_engine._archive_catalog._archive_table_rows",
        lambda *args, **kwargs: (),
    )


def _artifact(tmp_path: Path, *, captured_at: Any) -> BackupArtifact:
    """Create a local PostgreSQL artifact row captured before the purge."""
    dump = tmp_path / "drill-restore.dump"
    dump.write_bytes(b"PGDMP drill")
    initiated_by = get_user_model().objects.create_user(
        username="lease-drill-operator",
        email="lease-drill@example.com",
        password="drillpass123",
    )
    return BackupArtifact.objects.create(
        filename=dump.name,
        local_path=str(dump),
        checksum_sha256=hashlib.sha256(dump.read_bytes()).hexdigest(),
        size_bytes=dump.stat().st_size,
        backup_format="pg_dump_custom",
        restore_scope=BackupArtifact.RestoreScope.LOCAL_ONLY,
        database_engine="django.db.backends.postgresql",
        database_name=str(connection.settings_dict.get("NAME") or "quickscale_test"),
        database_server_major=18,
        dump_client_major=18,
        metadata_json={
            "manifest_version": 1,
            "created_at": captured_at.isoformat(),
        },
        initiated_by=initiated_by,
    )


def test_purge_between_restore_preflight_and_load_is_reapplied(
    tmp_path: Path,
) -> None:
    """A purge that wins the race leaves the org absent and refuses the restore."""
    captured_at = timezone.now() - timedelta(hours=2)
    artifact = _artifact(tmp_path, captured_at=captured_at)
    organization = Organization.objects.create(name="Lease Drill", slug="lease-drill")

    checkpoint = threading.Event()
    resume = threading.Event()
    observed: dict[str, Any] = {}

    def simulate_restore(*_args: Any, **kwargs: Any) -> RestoreResult:
        kwargs["before_restore"]()
        return RestoreResult(executed=True, dry_run=False, message="restored")

    execute = MagicMock(side_effect=simulate_restore)
    real_lease = _lock.lifecycle_lease

    @contextmanager
    def paused_lease(base_dir: Any, settings: dict[str, Any], **kwargs: Any) -> Any:
        observed["base_dir"] = base_dir
        observed["settings"] = settings
        checkpoint.set()
        assert resume.wait(30), "the drill did not resume the paused restore"
        with real_lease(base_dir, settings, **kwargs) as lease:
            yield lease

    def run_restore() -> None:
        try:
            with (
                patch.object(_lock, "lifecycle_lease", paused_lease),
                patch(
                    "quickscale_core.dr_engine._connection"
                    "._ensure_backup_connection_is_privileged"
                ),
                patch(
                    "quickscale_core.dr_engine._restore"
                    "._core_execute_restore_for_resolved_source",
                    execute,
                ),
            ):
                restore_backup_artifact(
                    artifact,
                    confirmation=artifact.filename,
                    dry_run=False,
                    shell_runner=MagicMock(),
                )
                observed["executed"] = True
        except BackupRestoreBlocked as exc:
            observed["error"] = str(exc)
        finally:
            connection.close()

    with override_settings(BASE_DIR=tmp_path):
        worker = threading.Thread(target=run_restore, name="lease-drill-restore")
        worker.start()
        assert checkpoint.wait(30), "the restore never reached its lease checkpoint"

        # The real purge wins the race while the restore waits to take the
        # lease, so the database history records a completed purge after the
        # capture.
        call_command(
            "quickscale_orgs_purge_organization",
            organization_id=str(organization.pk),
            confirm=str(organization.pk),
            stdout=StringIO(),
            stderr=StringIO(),
            verbosity=0,
        )
        assert not Organization.objects.filter(pk=organization.pk).exists()

        resume.set()
        worker.join(30)
        assert not worker.is_alive(), "the restore thread did not finish"

    assert observed.get("executed") is True
    assert "error" not in observed
    execute.assert_called_once()
    assert not OrganizationPurgeHistory.objects.filter(replay_pending=True).exists()
    assert not OrganizationRestoreAttempt.objects.exists()
    assert not (
        _lock.lifecycle_lease_directory(observed["base_dir"], observed["settings"])
        / ".quickscale-lifecycle.lock"
    ).exists()
    # The restore released the target-database lock for the next operation.
    with real_lease(observed["base_dir"], observed["settings"]):
        pass


def test_restore_is_refused_while_another_session_holds_the_lock(
    tmp_path: Path,
) -> None:
    """A restore on another connection cannot run under an active purge lock."""
    artifact = _artifact(tmp_path, captured_at=timezone.now() - timedelta(hours=2))
    execute = MagicMock(
        return_value=RestoreResult(executed=True, dry_run=False, message="restored")
    )
    settings = dict(connection.settings_dict)
    alternate_host = str(settings.get("HOST") or "localhost").upper()
    resolved = ResolvedBackupConnection(
        settings={**settings, "HOST": alternate_host},
        url=None,
        source="test",
    )

    with override_settings(BASE_DIR=tmp_path):
        with _lock.lifecycle_lease(
            tmp_path,
            settings,
            resolved_connection=resolved,
        ):
            with (
                patch(
                    "quickscale_core.dr_engine._connection"
                    "._ensure_backup_connection_is_privileged"
                ),
                patch(
                    "quickscale_core.dr_engine._restore"
                    "._core_execute_restore_for_resolved_source",
                    execute,
                ),
            ):
                with pytest.raises(
                    _lock.BackupLockError,
                    match="purge, restore or media sync is already",
                ):
                    restore_backup_artifact(
                        artifact,
                        confirmation=artifact.filename,
                        dry_run=False,
                        shell_runner=MagicMock(),
                    )

    execute.assert_not_called()
