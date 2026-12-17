"""Dispatched restore contention leaves the catalog and target unchanged."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from io import StringIO
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError

from quickscale_core.dr_engine import _lock
from quickscale_core.runtime import (
    BackupLockError,
    BackupRestoreBlocked,
    restore_admission,
    restore_backup_source,
)
from quickscale_modules_backups.models import BackupArtifact, BackupSnapshot
from quickscale_modules_backups.persistence import _BackupArtifactPersistenceProvider

_CLAIMED_AT = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
_OLD_UPDATED_AT = datetime(2026, 12, 14, 11, 0, tzinfo=timezone.utc)


def _claiming_artifact(
    artifact: BackupArtifact,
) -> tuple[Any, Any, Any, Any]:
    artifact.status = BackupArtifact.Status.RESTORING
    artifact.restore_started_at = _CLAIMED_AT
    artifact.restore_error = "existing claim error"
    artifact.save(
        update_fields=[
            "status",
            "restore_started_at",
            "restore_error",
            "updated_at",
        ]
    )
    BackupArtifact.objects.filter(pk=artifact.pk).update(updated_at=_OLD_UPDATED_AT)
    artifact.refresh_from_db()
    return (
        artifact.status,
        artifact.restore_started_at,
        artifact.restore_error,
        artifact.updated_at,
    )


@pytest.mark.django_db
def test_dispatched_child_refused_busy_leaves_the_catalog_unchanged(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    artifact = postgresql_backup_artifact
    before = _claiming_artifact(artifact)

    def busy(*_args: Any, **_kwargs: Any) -> Any:
        raise BackupLockError("backup maintenance operation is already in progress")

    adapter = MagicMock()
    with (
        patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": adapter},
        ),
        patch(
            "quickscale_core.dr_engine._lock.catalog_maintenance_lease",
            side_effect=busy,
        ),
    ):
        with pytest.raises(
            CommandError,
            match="backup maintenance operation is already in progress",
        ):
            call_command(
                "quickscale_backups_restore",
                str(artifact.pk),
                "--confirm",
                artifact.filename,
                "--claim-started-at",
                _CLAIMED_AT.isoformat(),
                stdout=StringIO(),
                stderr=StringIO(),
            )

    artifact.refresh_from_db()
    assert (
        artifact.status,
        artifact.restore_started_at,
        artifact.restore_error,
        artifact.updated_at,
    ) == before
    adapter.assert_not_called()


@pytest.mark.django_db
def test_dispatched_child_invalid_lost_source_leaves_the_claim_unchanged(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    artifact = postgresql_backup_artifact
    artifact.metadata_json = {
        **artifact.metadata_json,
        "source_database_identity": {
            "engine": "django.db.backends.postgresql",
            "host": "source.example",
            "port": "5432",
            "name": "other_source_db",
        },
        "source_purge_history": [],
    }
    artifact.save(update_fields=["metadata_json", "updated_at"])
    before = _claiming_artifact(artifact)
    adapter = MagicMock()
    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"restore_backup": adapter},
    ):
        with pytest.raises(CommandError, match="does not match"):
            call_command(
                "quickscale_backups_restore",
                str(artifact.pk),
                "--confirm",
                artifact.filename,
                "--claim-started-at",
                _CLAIMED_AT.isoformat(),
                "--source-lost",
                "wrong_source_db",
                stdout=StringIO(),
                stderr=StringIO(),
            )

    artifact.refresh_from_db()
    assert (
        artifact.status,
        artifact.restore_started_at,
        artifact.restore_error,
        artifact.updated_at,
    ) == before
    adapter.assert_not_called()
    assert _lock._active_catalog_leases.get() == ()


@pytest.mark.django_db
def test_busy_child_rollback_does_not_touch_another_dispatch_claim(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    dispatch_pre_claim = json.dumps(
        {
            "status": "ready",
            "restore_started_at": None,
            "restore_error": "",
            "updated_at": _OLD_UPDATED_AT.isoformat(),
        }
    )
    artifact = postgresql_backup_artifact
    before = _claiming_artifact(artifact)
    other_dispatch_claim = datetime(2026, 12, 14, 13, 0, tzinfo=timezone.utc)
    adapter = MagicMock()

    def busy(*_args: Any, **_kwargs: Any) -> Any:
        raise BackupLockError("backup maintenance operation is already in progress")

    with (
        patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": adapter},
        ),
        patch(
            "quickscale_core.dr_engine._lock.catalog_maintenance_lease",
            side_effect=busy,
        ),
    ):
        with pytest.raises(
            CommandError,
            match="backup maintenance operation is already in progress",
        ):
            call_command(
                "quickscale_backups_restore",
                str(artifact.pk),
                "--confirm",
                artifact.filename,
                "--claim-started-at",
                other_dispatch_claim.isoformat(),
                "--dispatch-pre-claim",
                dispatch_pre_claim,
                stdout=StringIO(),
                stderr=StringIO(),
            )

    artifact.refresh_from_db()
    assert (
        artifact.status,
        artifact.restore_started_at,
        artifact.restore_error,
        artifact.updated_at,
    ) == before
    adapter.assert_not_called()


@pytest.mark.django_db
def test_dispatched_child_source_busy_leaves_the_claim_unchanged(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    artifact = postgresql_backup_artifact
    before = _claiming_artifact(artifact)

    def source_busy(*_args: Any, **_kwargs: Any) -> Any:
        raise BackupLockError(
            "backup maintenance operation is already in progress on the source catalog"
        )

    adapter = MagicMock()
    with (
        patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": adapter},
        ),
        patch(
            "quickscale_core.dr_engine._restore_boundary.source_boundary_lease",
            source_busy,
        ),
    ):
        with pytest.raises(
            CommandError,
            match="already in progress on the source catalog",
        ):
            call_command(
                "quickscale_backups_restore",
                str(artifact.pk),
                "--confirm",
                artifact.filename,
                "--claim-started-at",
                _CLAIMED_AT.isoformat(),
                stdout=StringIO(),
                stderr=StringIO(),
            )

    artifact.refresh_from_db()
    assert (
        artifact.status,
        artifact.restore_started_at,
        artifact.restore_error,
        artifact.updated_at,
    ) == before
    adapter.assert_not_called()
    assert _lock._active_catalog_leases.get() == ()


@pytest.mark.django_db
def test_tombstoned_artifact_restore_refuses_before_adapter(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    artifact = postgresql_backup_artifact
    artifact.status = BackupArtifact.Status.DELETED
    artifact.deleted_at = _CLAIMED_AT
    artifact.save(update_fields=["status", "deleted_at", "updated_at"])
    before = (artifact.status, artifact.deleted_at, artifact.restore_started_at)
    adapter = MagicMock()
    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"restore_backup": adapter},
    ):
        with pytest.raises(CommandError, match="has been deleted or pruned"):
            call_command(
                "quickscale_backups_restore",
                str(artifact.pk),
                "--confirm",
                artifact.filename,
                stdout=StringIO(),
                stderr=StringIO(),
            )

    adapter.assert_not_called()
    artifact.refresh_from_db()
    assert (artifact.status, artifact.deleted_at, artifact.restore_started_at) == before


@pytest.mark.django_db
def test_admission_dry_run_resolves_artifact_id_without_a_lease(
    postgresql_backup_artifact: BackupArtifact,
) -> None:
    with restore_admission(artifact_id=postgresql_backup_artifact.pk, dry_run=True) as (
        lease,
        admitted,
    ):
        assert lease is None
        assert admitted is not None
        assert admitted.pk == postgresql_backup_artifact.pk
    assert _lock._active_catalog_leases.get() == ()


@pytest.mark.django_db
def test_artifact_linked_to_deleted_snapshot_restore_refuses_before_adapter(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    artifact = postgresql_backup_artifact
    BackupSnapshot.objects.create(
        snapshot_id="snap-tombstoned-link",
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.DELETED,
        source_environment="local",
        local_root_path="",
        child_descriptors_json={},
    )
    before = (artifact.status, artifact.deleted_at, artifact.restore_started_at)
    adapter = MagicMock()
    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"restore_backup": adapter},
    ):
        with pytest.raises(CommandError, match="linked snapshot has been deleted"):
            call_command(
                "quickscale_backups_restore",
                str(artifact.pk),
                "--confirm",
                artifact.filename,
                stdout=StringIO(),
                stderr=StringIO(),
            )

    adapter.assert_not_called()
    artifact.refresh_from_db()
    assert (artifact.status, artifact.deleted_at, artifact.restore_started_at) == before


@pytest.mark.django_db
def test_file_restore_of_retired_catalog_path_refuses_before_adapter(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    artifact = postgresql_backup_artifact
    BackupSnapshot.objects.create(
        snapshot_id="snap-pending-prune-file",
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.DELETED,
        source_environment="local",
        local_root_path="",
        child_descriptors_json={},
    )
    before = (artifact.status, artifact.deleted_at, artifact.restore_started_at)
    adapter = MagicMock()
    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"restore_backup": adapter},
    ):
        with pytest.raises(CommandError, match="linked snapshot has been deleted"):
            call_command(
                "quickscale_backups_restore",
                "--file",
                artifact.local_path,
                "--confirm",
                artifact.filename,
                stdout=StringIO(),
                stderr=StringIO(),
            )

    adapter.assert_not_called()
    artifact.refresh_from_db()
    assert (artifact.status, artifact.deleted_at, artifact.restore_started_at) == before
    assert _lock._active_catalog_leases.get() == ()


@pytest.mark.django_db
def test_file_restore_of_noncanonical_catalog_path_refuses_before_adapter(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    artifact = postgresql_backup_artifact
    BackupSnapshot.objects.create(
        snapshot_id="snap-pending-prune-file-spelling",
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.DELETED,
        source_environment="local",
        local_root_path="",
        child_descriptors_json={},
    )
    canonical_path = artifact.local_path
    artifact.local_path = (
        f"{artifact.local_path.rsplit('/', 1)[0]}/staging/../{artifact.filename}"
    )
    artifact.save(update_fields=["local_path", "updated_at"])
    adapter = MagicMock()
    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"restore_backup": adapter},
    ):
        with pytest.raises(CommandError, match="linked snapshot has been deleted"):
            call_command(
                "quickscale_backups_restore",
                "--file",
                canonical_path,
                "--confirm",
                artifact.filename,
                stdout=StringIO(),
                stderr=StringIO(),
            )

    adapter.assert_not_called()
    assert _lock._active_catalog_leases.get() == ()


@pytest.mark.django_db
def test_file_restore_of_symlinked_catalog_path_refuses_before_adapter(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    artifact = postgresql_backup_artifact
    BackupSnapshot.objects.create(
        snapshot_id="snap-pending-prune-file-symlink",
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.DELETED,
        source_environment="local",
        local_root_path="",
        child_descriptors_json={},
    )
    canonical_path = artifact.local_path
    link_path = tmp_path / "operator-link.dump"
    link_path.symlink_to(canonical_path)
    artifact.local_path = str(link_path)
    artifact.save(update_fields=["local_path", "updated_at"])
    adapter = MagicMock()
    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"restore_backup": adapter},
    ):
        with pytest.raises(CommandError, match="linked snapshot has been deleted"):
            call_command(
                "quickscale_backups_restore",
                "--file",
                canonical_path,
                "--confirm",
                artifact.filename,
                stdout=StringIO(),
                stderr=StringIO(),
            )

    adapter.assert_not_called()
    assert _lock._active_catalog_leases.get() == ()


@pytest.mark.django_db
def test_file_restore_of_detached_path_reaches_adapter(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    detached = tmp_path / "detached.dump"
    detached.write_bytes(b"detached")
    adapter = MagicMock(return_value={"message": "restored", "warnings": []})
    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"restore_backup": adapter},
    ):
        call_command(
            "quickscale_backups_restore",
            "--file",
            str(detached),
            "--confirm",
            detached.name,
            stdout=StringIO(),
            stderr=StringIO(),
        )

    assert adapter.call_args.kwargs["file_path"] == str(detached)
    assert _lock._active_catalog_leases.get() == ()


@pytest.mark.django_db
def test_admission_lookup_database_error_stays_a_sanitized_command_error(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    artifact = postgresql_backup_artifact
    before = _claiming_artifact(artifact)

    def lose_connection(_artifact_id: int) -> Any:
        raise DatabaseError("catalog connection lost; password=hunter2")

    adapter = MagicMock()
    with (
        patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": adapter},
        ),
        patch(
            "quickscale_core.dr_engine.persistence.get_backup_artifact",
            side_effect=lose_connection,
        ),
    ):
        with pytest.raises(CommandError) as exc_info:
            call_command(
                "quickscale_backups_restore",
                str(artifact.pk),
                "--confirm",
                artifact.filename,
                "--claim-started-at",
                _CLAIMED_AT.isoformat(),
                stdout=StringIO(),
                stderr=StringIO(),
            )

    message = str(exc_info.value)
    assert "raw diagnostics are withheld" in message
    assert "hunter2" not in message
    adapter.assert_not_called()
    artifact.refresh_from_db()
    assert (
        artifact.status,
        artifact.restore_started_at,
        artifact.restore_error,
        artifact.updated_at,
    ) == before
    assert _lock._active_catalog_leases.get() == ()


def _older_artifact(artifact: BackupArtifact) -> BackupArtifact:
    return BackupArtifact.objects.create(
        filename="older.dump",
        local_path=f"{artifact.local_path}.older",
        checksum_sha256=artifact.checksum_sha256,
        size_bytes=artifact.size_bytes,
        backup_format=artifact.backup_format,
        database_engine=artifact.database_engine,
        database_name=artifact.database_name,
        database_server_major=artifact.database_server_major,
        dump_client_major=artifact.dump_client_major,
        restore_scope=artifact.restore_scope,
        metadata_json=dict(artifact.metadata_json or {}),
        initiated_by_id=artifact.initiated_by_id,
    )


def _linked_snapshot(
    artifact: BackupArtifact,
    *,
    snapshot_id: str,
    status: str,
    at: datetime,
) -> BackupSnapshot:
    snapshot = BackupSnapshot.objects.create(
        snapshot_id=snapshot_id,
        authoritative_dump=artifact,
        status=status,
        source_environment="local",
        local_root_path="",
        child_descriptors_json={},
    )
    BackupSnapshot.objects.filter(pk=snapshot.pk).update(
        created_at=at,
        updated_at=at,
    )
    snapshot.refresh_from_db()
    return snapshot


@pytest.mark.django_db
def test_restore_refuses_post_recovery_tombstone_before_replacement(
    postgresql_backup_artifact: BackupArtifact,
) -> None:
    now = datetime.now(timezone.utc)
    recovery_point = now - timedelta(hours=2)
    artifact = postgresql_backup_artifact
    selected = _linked_snapshot(
        artifact,
        snapshot_id="snap-selected-rewind",
        status=BackupSnapshot.Status.READY,
        at=recovery_point,
    )
    older_snapshot = _linked_snapshot(
        _older_artifact(artifact),
        snapshot_id="snap-older-retired",
        status=BackupSnapshot.Status.DELETED,
        at=now,
    )

    with pytest.raises(BackupRestoreBlocked, match="would rewind"):
        restore_backup_source(
            artifact=artifact,
            confirmation=artifact.filename,
            allow_restore=True,
        )

    selected.refresh_from_db()
    older_snapshot.refresh_from_db()
    assert selected.status == BackupSnapshot.Status.READY
    assert older_snapshot.status == BackupSnapshot.Status.DELETED
    assert _lock._active_catalog_leases.get() == ()


@pytest.mark.django_db
def test_pending_tombstone_seam_and_pin_preservation(
    postgresql_backup_artifact: BackupArtifact,
) -> None:
    now = datetime.now(timezone.utc)
    recovery_point = now - timedelta(hours=2)
    artifact = postgresql_backup_artifact
    selected = _linked_snapshot(
        artifact,
        snapshot_id="snap-selected-guard",
        status=BackupSnapshot.Status.READY,
        at=recovery_point,
    )
    older_artifact = _older_artifact(artifact)
    older_snapshot = _linked_snapshot(
        older_artifact,
        snapshot_id="snap-older-guard",
        status=BackupSnapshot.Status.DELETED,
        at=now,
    )
    provider = _BackupArtifactPersistenceProvider()

    assert provider.has_pending_tombstone(since=recovery_point) is True

    # Completing cleanup (the dump's deleted_at is set) unblocks: a
    # prune retry that finishes the interrupted pass makes the restore
    # runnable again instead of refusing forever on the tombstone.
    BackupArtifact.objects.filter(pk=older_artifact.pk).update(
        status=BackupArtifact.Status.DELETED,
        deleted_at=now,
    )
    assert provider.has_pending_tombstone(since=recovery_point) is False

    # Successful linked admin cleanup hard-deletes the artifact row
    # (the snapshot link becomes null); that completed state is not
    # pending and must not strand a later restore.
    older_artifact.delete()
    assert provider.has_pending_tombstone(since=recovery_point) is False

    # A tombstone committed before the recovery point is already in the
    # archive, so it never blocks either.
    BackupSnapshot.objects.filter(pk=older_snapshot.pk).update(
        updated_at=recovery_point - timedelta(hours=1)
    )
    assert provider.has_pending_tombstone(since=recovery_point) is False

    # Pins captured before a restore are reapplied onto the rewound
    # catalog afterwards, including the selected snapshot's own pin.
    pin_expires = now + timedelta(hours=1)
    BackupSnapshot.objects.filter(pk=older_snapshot.pk).update(
        status=BackupSnapshot.Status.READY,
        rollback_pin_expires_at=pin_expires,
        rollback_pin_reason="guard rehearsal",
        updated_at=now,
    )
    BackupSnapshot.objects.filter(pk=selected.pk).update(
        rollback_pin_expires_at=pin_expires,
        rollback_pin_reason="selected pin",
        updated_at=now,
    )
    captured = provider.capture_rollback_pins()
    assert captured == {
        older_snapshot.snapshot_id: (pin_expires, "guard rehearsal"),
        selected.snapshot_id: (pin_expires, "selected pin"),
    }

    BackupSnapshot.objects.update(
        rollback_pin_expires_at=None,
        rollback_pin_reason="",
    )
    provider.reapply_rollback_pins(captured)

    selected.refresh_from_db()
    older_snapshot.refresh_from_db()
    assert selected.rollback_pin_expires_at == pin_expires
    assert selected.rollback_pin_reason == "selected pin"
    assert older_snapshot.rollback_pin_expires_at == pin_expires
    assert older_snapshot.rollback_pin_reason == "guard rehearsal"

    # A committed unpin captured as cleared state also survives a
    # rewound archive row that resurrects the old pin.
    BackupSnapshot.objects.filter(pk=older_snapshot.pk).update(
        rollback_pin_expires_at=None,
        rollback_pin_reason="",
        updated_at=now,
    )
    captured_after_unpin = provider.capture_rollback_pins()
    assert captured_after_unpin[older_snapshot.snapshot_id] is None
    BackupSnapshot.objects.filter(pk=older_snapshot.pk).update(
        rollback_pin_expires_at=pin_expires,
        rollback_pin_reason="guard rehearsal",
    )
    provider.reapply_rollback_pins(captured_after_unpin)
    older_snapshot.refresh_from_db()
    assert older_snapshot.rollback_pin_expires_at is None
    assert older_snapshot.rollback_pin_reason == ""


@pytest.mark.django_db
def test_pending_tombstone_predating_recovery_point_is_not_pending(
    postgresql_backup_artifact: BackupArtifact,
) -> None:
    now = datetime.now(timezone.utc)
    recovery_point = now - timedelta(hours=2)
    older_artifact = _older_artifact(postgresql_backup_artifact)
    _linked_snapshot(
        older_artifact,
        snapshot_id="snap-before-recovery",
        status=BackupSnapshot.Status.DELETED,
        at=now - timedelta(hours=3),
    )
    provider = _BackupArtifactPersistenceProvider()

    assert provider.has_pending_tombstone(since=recovery_point) is False
    assert provider.has_pending_tombstone(since=now - timedelta(hours=4)) is True

    BackupArtifact.objects.filter(pk=postgresql_backup_artifact.pk).update(
        metadata_json={
            **(postgresql_backup_artifact.metadata_json or {}),
            "storage_cleanup_pending": True,
        },
        updated_at=now,
    )
    assert provider.has_pending_tombstone(since=recovery_point) is True
