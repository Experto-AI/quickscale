"""The backups admin and operator surfaces respect the credential boundary."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from django.contrib import admin
from django.template.loader import render_to_string
from django.test import Client, RequestFactory
from django.urls import reverse

from quickscale_core.runtime import (
    MAINTENANCE_JOB_ENV_VAR,
    SERVING_PROCESS_ENV_VAR,
)
from quickscale_modules_backups.management.commands import (
    quickscale_backups_create as create_command,
    quickscale_backups_dr_adapter_call as bridge_command,
)
from quickscale_modules_backups._settings import build_policy_snapshot_from_settings
from quickscale_modules_backups.models import (
    BackupArtifact,
    BackupPolicy,
    BackupSnapshot,
)
from quickscale_modules_backups.services import (
    BackupError,
    dispatch_background_create,
    dispatch_background_prune,
    delete_artifact_files,
    dispatch_background_restore,
    prepare_admin_uploaded_restore_artifact,
    prune_expired_backups,
)


@pytest.fixture(autouse=True)
def _clear_credential_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test's process scope independent of the caller's shell."""
    # ``delenv`` records no undo for an absent key, so set an empty value: it
    # records the caller's original value and restores it after direct writes.
    for name in (SERVING_PROCESS_ENV_VAR, MAINTENANCE_JOB_ENV_VAR):
        monkeypatch.setenv(name, "")


def _serving_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")


def _scoped_job(monkeypatch: pytest.MonkeyPatch, job: str = "operator") -> None:
    monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
    monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, job)


@pytest.mark.django_db
class TestAdminDispatchBoundary:
    def test_create_dispatch_refuses_in_the_serving_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _serving_process(monkeypatch)
        with patch(
            "quickscale_modules_backups.services.subprocess.Popen"
        ) as mocked_popen:
            with pytest.raises(BackupError, match="serving web service"):
                dispatch_background_create(trigger="admin")

        mocked_popen.assert_not_called()

    def test_uploaded_restore_preparation_refuses_before_staging(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from django.core.files.uploadedfile import SimpleUploadedFile

        _serving_process(monkeypatch)
        uploaded = SimpleUploadedFile("restore.dump", b"dump-bytes")
        with patch(
            "quickscale_modules_backups.services._stage_admin_upload"
        ) as mocked_stage:
            with pytest.raises(BackupError, match="serving web service"):
                prepare_admin_uploaded_restore_artifact(
                    uploaded,
                    confirmation="restore.dump",
                )

        mocked_stage.assert_not_called()

    def test_restore_dispatch_refuses_before_claiming(
        self,
        monkeypatch: pytest.MonkeyPatch,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        _serving_process(monkeypatch)
        with (
            patch(
                "quickscale_modules_backups.services._get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch(
                "quickscale_modules_backups.services.subprocess.Popen"
            ) as mocked_popen,
        ):
            with pytest.raises(BackupError, match="serving web service"):
                dispatch_background_restore(
                    postgresql_backup_artifact,
                    confirmation=postgresql_backup_artifact.filename,
                )

        mocked_popen.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status != BackupArtifact.Status.RESTORING

    def test_a_serving_process_is_refused_even_with_an_inherited_job_label(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _scoped_job(monkeypatch, "backups-create")
        with patch(
            "quickscale_modules_backups.services.subprocess.Popen"
        ) as mocked_popen:
            with pytest.raises(BackupError, match="serving web service"):
                dispatch_background_create(trigger="admin")

        mocked_popen.assert_not_called()

    def test_a_separate_operator_process_still_dispatches(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, "backups-create")
        with (
            patch(
                "quickscale_modules_backups.services._get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch(
                "quickscale_modules_backups.services.subprocess.Popen",
                return_value=MagicMock(),
            ) as mocked_popen,
        ):
            dispatch_background_create(trigger="admin")

        mocked_popen.assert_called_once()

    def test_pruning_needs_no_maintenance_credential(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _serving_process(monkeypatch)
        with (
            patch(
                "quickscale_modules_backups.services._get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch(
                "quickscale_modules_backups.services.subprocess.Popen",
                return_value=MagicMock(),
            ) as mocked_popen,
        ):
            dispatch_background_prune(trigger="admin")

        mocked_popen.assert_called_once()


@pytest.mark.django_db
class TestAdminControlBoundary:
    def test_changelist_hides_create_and_restore_in_the_serving_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
        backup_policy: BackupPolicy,
    ) -> None:
        del backup_policy
        _serving_process(monkeypatch)

        response = admin_client.get(
            reverse("admin:quickscale_backups_backuppolicy_changelist")
        )

        assert response.status_code == 200
        assert response.context["show_create_control"] is False
        assert response.context["show_restore_control"] is False
        assert response.context["show_prune_control"] is True

    def test_a_serving_process_hides_create_and_restore_with_a_job_label(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
        backup_policy: BackupPolicy,
    ) -> None:
        del backup_policy
        _scoped_job(monkeypatch, "operator")

        response = admin_client.get(
            reverse("admin:quickscale_backups_backuppolicy_changelist")
        )

        assert response.context["show_create_control"] is False
        assert response.context["show_restore_control"] is False
        assert response.context["show_prune_control"] is True

    def test_a_separate_operator_process_sees_every_control(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
        backup_policy: BackupPolicy,
    ) -> None:
        del backup_policy
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, "operator")

        response = admin_client.get(
            reverse("admin:quickscale_backups_backuppolicy_changelist")
        )

        assert response.context["show_create_control"] is True
        assert response.context["show_restore_control"] is True
        assert response.context["show_prune_control"] is True

    def test_artifact_changelist_hides_create_in_the_serving_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
    ) -> None:
        _serving_process(monkeypatch)

        response = admin_client.get(
            reverse("admin:quickscale_backups_backupartifact_changelist")
        )

        assert response.status_code == 200
        assert response.context["show_create_backup_control"] is False

    def test_artifact_changelist_shows_create_outside_the_serving_process(
        self,
        admin_client: Client,
    ) -> None:
        response = admin_client.get(
            reverse("admin:quickscale_backups_backupartifact_changelist")
        )

        assert response.context["show_create_backup_control"] is True

    def test_policy_actions_hide_create_in_the_serving_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
        superuser: Any,
    ) -> None:
        policy_admin = admin.site._registry[BackupPolicy]
        request = RequestFactory().get("/admin/")
        request.user = superuser
        _serving_process(monkeypatch)

        actions = policy_admin.get_actions(request)

        assert "create_backup_now" not in actions
        assert "prune_expired_backups_now" in actions

    def test_policy_actions_show_create_outside_the_serving_process(
        self,
        superuser: Any,
    ) -> None:
        policy_admin = admin.site._registry[BackupPolicy]
        request = RequestFactory().get("/admin/")
        request.user = superuser

        actions = policy_admin.get_actions(request)

        assert "create_backup_now" in actions
        assert "prune_expired_backups_now" in actions

    def test_app_index_shortcut_hides_create_in_the_serving_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _serving_process(monkeypatch)
        request = RequestFactory().get("/admin/")

        rendered = render_to_string(
            "admin/quickscale_backups/quickscale_shortcut.html",
            {"quickscale_admin_page": "app_index"},
            request=request,
        )

        assert "Create backup now" not in rendered
        assert "Open backup ops" in rendered

    def test_app_index_shortcut_shows_create_outside_the_serving_process(
        self,
    ) -> None:
        request = RequestFactory().get("/admin/")

        rendered = render_to_string(
            "admin/quickscale_backups/quickscale_shortcut.html",
            {"quickscale_admin_page": "app_index"},
            request=request,
        )

        assert "Create backup now" in rendered
        assert "Open backup ops" in rendered

    def test_create_endpoint_reports_the_boundary(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
        backup_policy: BackupPolicy,
    ) -> None:
        del backup_policy
        _serving_process(monkeypatch)

        with patch(
            "quickscale_modules_backups.services.subprocess.Popen"
        ) as mocked_popen:
            response = admin_client.post(
                reverse("admin:quickscale_backups_backuppolicy_create"),
                follow=True,
            )

        mocked_popen.assert_not_called()
        messages = [message.message for message in response.context["messages"]]
        assert any("serving web service" in message for message in messages), messages

    def test_restore_dry_run_reports_the_boundary(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
        backup_policy: BackupPolicy,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        del backup_policy
        _serving_process(monkeypatch)

        response = admin_client.post(
            reverse("admin:quickscale_backups_backuppolicy_restore"),
            {
                "artifact_id": str(postgresql_backup_artifact.pk),
                "confirmation": postgresql_backup_artifact.filename,
                "operation": "dry_run",
            },
        )

        content = response.content.decode("utf-8")
        assert response.status_code == 200
        assert "serving web service" in content


class TestOperatorCommandScoping:
    def test_create_command_labels_itself(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        called: list[dict[str, Any]] = []

        def capture(**kwargs: Any) -> dict[str, Any]:
            called.append(kwargs)
            return {
                "snapshot_id": "snapshot-1",
                "status": "ready",
                "local_root_path": "/tmp/backup",
                "authoritative_dump": {
                    "filename": "backup.dump",
                    "artifact_id": 1,
                    "local_path": "/tmp/backup/backup.dump",
                },
                "failure_note": "",
                "capture_outcome": "full",
            }

        monkeypatch.setattr(
            create_command,
            "ADAPTER_FUNCTIONS",
            {"capture_snapshot": capture},
        )
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")

        from django.core.management import call_command

        call_command("quickscale_backups_create", stdout=StringIO())

        assert called == [{"trigger": "manual"}]
        assert os.environ[MAINTENANCE_JOB_ENV_VAR] == "backups-create"

    def test_cli_bridge_labels_itself(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        called: list[dict[str, Any]] = []

        def capture(**kwargs: Any) -> dict[str, Any]:
            called.append(kwargs)
            return {"ok": True}

        monkeypatch.setattr(
            bridge_command,
            "ADAPTER_FUNCTIONS",
            {"capture_snapshot": capture},
        )
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        stdout = StringIO()

        from django.core.management import call_command

        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json=json.dumps({"trigger": "manual"}),
            stdout=stdout,
        )

        assert called == [{"trigger": "manual"}]
        assert os.environ[MAINTENANCE_JOB_ENV_VAR] == "dr-adapter-bridge"


@pytest.mark.django_db(transaction=True)
def test_prune_retry_reconciles_snapshot_tombstone_split_from_its_artifact(
    postgresql_backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
) -> None:
    """An interruption between the two tombstones converges on retry."""
    from quickscale_core.dr_engine import persistence as engine_persistence

    artifact = postgresql_backup_artifact
    aged_at = datetime.now(timezone.utc) - timedelta(days=30)
    snapshot_root = tmp_path / "split-snapshot"
    snapshot_root.mkdir()
    snapshot = BackupSnapshot.objects.create(
        snapshot_id="snap-split-prune",
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(snapshot_root),
        child_descriptors_json={
            "database": {
                "kind": "database_dump",
                "status": BackupSnapshot.Status.READY,
                "relative_path": f"database/{artifact.filename}",
                "local_path": artifact.local_path,
                "size_bytes": artifact.size_bytes,
                "checksum_sha256": artifact.checksum_sha256,
                "metadata": {"backup_format": artifact.backup_format},
            },
            "sidecars": {},
        },
    )
    BackupArtifact.objects.filter(pk=artifact.pk).update(created_at=aged_at)
    BackupSnapshot.objects.filter(pk=snapshot.pk).update(created_at=aged_at)

    newer_path = tmp_path / "newer-recovery.dump"
    newer_path.write_bytes(b"newer recovery point")
    newer_artifact = BackupArtifact.objects.create(
        filename=newer_path.name,
        local_path=str(newer_path),
        checksum_sha256=hashlib.sha256(newer_path.read_bytes()).hexdigest(),
        size_bytes=newer_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
    )
    BackupSnapshot.objects.create(
        snapshot_id="snap-split-newer",
        authoritative_dump=newer_artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path / "snap-split-newer"),
        child_descriptors_json={},
    )
    newer_bytes = newer_path.read_bytes()
    policy = build_policy_snapshot_from_settings()
    now = datetime.now(timezone.utc)
    original_save_artifact = engine_persistence.save_artifact

    def interrupt_after_snapshot_tombstone(
        saved_artifact: Any, update_fields: list[str]
    ) -> None:
        if saved_artifact.pk == artifact.pk:
            raise RuntimeError("interrupted between catalog tombstones")
        original_save_artifact(saved_artifact, update_fields=update_fields)

    with patch.object(
        engine_persistence,
        "save_artifact",
        side_effect=interrupt_after_snapshot_tombstone,
    ):
        with pytest.raises(RuntimeError, match="interrupted between"):
            prune_expired_backups(policy=policy, now=now)

    snapshot.refresh_from_db()
    artifact.refresh_from_db()
    assert snapshot.status == BackupSnapshot.Status.DELETED
    assert artifact.status == BackupArtifact.Status.READY
    assert artifact.deleted_at is None
    assert not Path(artifact.local_path).exists()

    deleted_count = prune_expired_backups(policy=policy, now=now)

    assert deleted_count == 1
    snapshot.refresh_from_db()
    artifact.refresh_from_db()
    assert snapshot.status == BackupSnapshot.Status.DELETED
    assert artifact.status == BackupArtifact.Status.DELETED
    assert artifact.deleted_at is not None
    newer_artifact.refresh_from_db()
    assert newer_artifact.status == BackupArtifact.Status.READY
    assert newer_path.read_bytes() == newer_bytes


@pytest.mark.django_db(transaction=True)
def test_prune_attempt_failed_sole_usable_dump_survives_retention(
    superuser: Any,
    tmp_path: Path,
) -> None:
    """A gate-closed restore attempt never makes an intact dump prunable."""
    base_now = datetime.now(timezone.utc)
    usable_path = tmp_path / "attempt-failed-usable.dump"
    usable_path.write_bytes(b"attempt failed usable dump")
    usable = BackupArtifact.objects.create(
        filename=usable_path.name,
        local_path=str(usable_path),
        checksum_sha256=hashlib.sha256(usable_path.read_bytes()).hexdigest(),
        size_bytes=usable_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
        status=BackupArtifact.Status.VALIDATED,
    )
    BackupArtifact.objects.filter(pk=usable.pk).update(
        created_at=base_now - timedelta(days=40),
        validated_at=base_now - timedelta(days=39),
        updated_at=base_now - timedelta(days=35),
        status=BackupArtifact.Status.FAILED,
        restore_error="Restore gate is closed for production.",
    )
    usable_bytes = usable_path.read_bytes()
    policy = build_policy_snapshot_from_settings()

    deleted_count = prune_expired_backups(policy=policy, now=base_now)

    assert deleted_count == 0
    usable.refresh_from_db()
    assert usable.status == BackupArtifact.Status.FAILED
    assert usable.deleted_at is None
    assert usable_path.read_bytes() == usable_bytes
    assert (
        hashlib.sha256(usable_path.read_bytes()).hexdigest() == usable.checksum_sha256
    )


@pytest.mark.django_db(transaction=True)
def test_prune_failed_dump_with_matching_checksum_survives_retention(
    superuser: Any,
    tmp_path: Path,
) -> None:
    """Validation metadata recorded without winning the status write is not proof."""
    base_now = datetime.now(timezone.utc)
    usable_path = tmp_path / "lost-cas-usable.dump"
    usable_path.write_bytes(b"lost cas usable dump")
    usable = BackupArtifact.objects.create(
        filename=usable_path.name,
        local_path=str(usable_path),
        checksum_sha256=hashlib.sha256(usable_path.read_bytes()).hexdigest(),
        size_bytes=usable_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
        status=BackupArtifact.Status.VALIDATED,
    )
    BackupArtifact.objects.filter(pk=usable.pk).update(
        created_at=base_now - timedelta(days=40),
        validated_at=base_now - timedelta(days=35),
        updated_at=base_now - timedelta(days=35),
        status=BackupArtifact.Status.FAILED,
        restore_error="Restore gate is closed for production.",
        validation_notes="validated",
    )
    usable_bytes = usable_path.read_bytes()
    policy = build_policy_snapshot_from_settings()

    deleted_count = prune_expired_backups(policy=policy, now=base_now)

    assert deleted_count == 0
    usable.refresh_from_db()
    assert usable.status == BackupArtifact.Status.FAILED
    assert usable.deleted_at is None
    assert usable_path.read_bytes() == usable_bytes
    assert (
        hashlib.sha256(usable_path.read_bytes()).hexdigest() == usable.checksum_sha256
    )


@pytest.mark.django_db(transaction=True)
def test_prune_failed_remote_only_dump_survives_retention_without_remote_delete(
    superuser: Any,
) -> None:
    """A local-only validation outcome never condemns the last remote copy."""
    base_now = datetime.now(timezone.utc)
    remote_only = BackupArtifact.objects.create(
        filename="sole-remote.dump",
        local_path="",
        remote_key="sole-remote-key",
        checksum_sha256=hashlib.sha256(b"remote bytes").hexdigest(),
        size_bytes=12,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
        status=BackupArtifact.Status.FAILED,
    )
    BackupArtifact.objects.filter(pk=remote_only.pk).update(
        created_at=base_now - timedelta(days=40),
        validated_at=base_now - timedelta(days=35),
        updated_at=base_now - timedelta(days=35),
        validation_notes="local dump is missing",
    )
    deleted_keys: list[str] = []

    def recording_deleter(remote_key: str, _policy: Any) -> None:
        deleted_keys.append(remote_key)

    policy = build_policy_snapshot_from_settings()

    deleted_count = prune_expired_backups(
        policy=policy, now=base_now, remote_deleter=recording_deleter
    )

    assert deleted_count == 0
    assert deleted_keys == []
    remote_only.refresh_from_db()
    assert remote_only.status == BackupArtifact.Status.FAILED
    assert remote_only.deleted_at is None
    assert remote_only.remote_key == "sole-remote-key"


@pytest.mark.django_db(transaction=True)
def test_prune_corrupt_local_copy_does_not_condemn_remote_copy(
    superuser: Any,
    tmp_path: Path,
) -> None:
    """A corrupt local copy never condemns the intact remote copy of the sole dump."""
    base_now = datetime.now(timezone.utc)
    local_path = tmp_path / "dual-copy.dump"
    local_path.write_bytes(b"corrupt local bytes")
    artifact = BackupArtifact.objects.create(
        filename=local_path.name,
        local_path=str(local_path),
        remote_key="dual-copy-key",
        checksum_sha256=hashlib.sha256(b"intact remote bytes").hexdigest(),
        size_bytes=local_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
        status=BackupArtifact.Status.FAILED,
    )
    BackupArtifact.objects.filter(pk=artifact.pk).update(
        created_at=base_now - timedelta(days=40)
    )
    deleted_keys: list[str] = []

    def recording_deleter(remote_key: str, _policy: Any) -> None:
        deleted_keys.append(remote_key)

    policy = build_policy_snapshot_from_settings()
    deleted_count = prune_expired_backups(
        policy=policy, now=base_now, remote_deleter=recording_deleter
    )

    assert deleted_count == 0
    assert deleted_keys == []
    artifact.refresh_from_db()
    assert artifact.deleted_at is None
    assert artifact.remote_key == "dual-copy-key"


@pytest.mark.django_db(transaction=True)
def test_prune_unverified_newer_dump_cannot_displace_verified_older_dump(
    superuser: Any,
    tmp_path: Path,
) -> None:
    """An unverified newer failed dump never displaces a verified older dump."""
    base_now = datetime.now(timezone.utc)
    usable_path = tmp_path / "verified-older.dump"
    usable_path.write_bytes(b"verified older dump")
    usable = BackupArtifact.objects.create(
        filename=usable_path.name,
        local_path=str(usable_path),
        checksum_sha256=hashlib.sha256(usable_path.read_bytes()).hexdigest(),
        size_bytes=usable_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
        status=BackupArtifact.Status.VALIDATED,
    )
    BackupArtifact.objects.filter(pk=usable.pk).update(
        created_at=base_now - timedelta(days=40)
    )
    newer_path = tmp_path / "unverified-newer.dump"
    newer_path.write_bytes(b"unverified newer dump")
    newer = BackupArtifact.objects.create(
        filename=newer_path.name,
        local_path=str(newer_path),
        checksum_sha256=hashlib.sha256(b"different bytes").hexdigest(),
        size_bytes=newer_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
        status=BackupArtifact.Status.FAILED,
    )
    BackupArtifact.objects.filter(pk=newer.pk).update(
        created_at=base_now - timedelta(days=35)
    )
    usable_bytes = usable_path.read_bytes()
    newer_path.chmod(0o000)
    policy = build_policy_snapshot_from_settings()
    try:
        deleted_count = prune_expired_backups(policy=policy, now=base_now)
    finally:
        if newer_path.exists():
            newer_path.chmod(0o644)

    assert deleted_count == 1
    usable.refresh_from_db()
    assert usable.status == BackupArtifact.Status.VALIDATED
    assert usable.deleted_at is None
    assert usable_path.read_bytes() == usable_bytes
    newer.refresh_from_db()
    assert newer.status == BackupArtifact.Status.DELETED
    assert newer.deleted_at is not None


@pytest.mark.django_db(transaction=True)
def test_stale_reset_refuses_while_catalog_boundary_is_held(
    superuser: Any,
    tmp_path: Path,
) -> None:
    """The stale-reset writer contends on the same boundary as prune."""
    import threading

    from quickscale_core.dr_engine._lock import BackupLockError
    from quickscale_core.runtime import catalog_maintenance_lease
    from quickscale_modules_backups.services import reset_stale_restore

    base_now = datetime.now(timezone.utc)
    claimed_path = tmp_path / "claimed-sole.dump"
    claimed_path.write_bytes(b"claimed sole dump")
    artifact = BackupArtifact.objects.create(
        filename=claimed_path.name,
        local_path=str(claimed_path),
        checksum_sha256=hashlib.sha256(claimed_path.read_bytes()).hexdigest(),
        size_bytes=claimed_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
        status=BackupArtifact.Status.RESTORING,
        restore_started_at=base_now - timedelta(minutes=31),
    )
    failures: list[str] = []

    def attempt_reset() -> None:
        try:
            reset_stale_restore(artifact)
        except Exception as exc:  # noqa: BLE001 - recorded for assertion below
            failures.append(type(exc).__name__)

    with catalog_maintenance_lease():
        worker = threading.Thread(target=attempt_reset)
        worker.start()
        worker.join(timeout=60)

    assert failures == [BackupLockError.__name__]
    artifact.refresh_from_db()
    assert artifact.status == BackupArtifact.Status.RESTORING
    assert claimed_path.read_bytes() == b"claimed sole dump"


@pytest.mark.django_db(transaction=True)
def test_prune_compensation_during_reads_cannot_delete_claimed_dump(
    superuser: Any,
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    """Claim compensation between prune's reads can only exclude, never admit."""
    from quickscale_core.dr_engine import _prune as engine_prune

    base_now = datetime.now(timezone.utc)
    claimed_path = tmp_path / "compensation-claimed.dump"
    claimed_path.write_bytes(b"compensation claimed dump")
    started_at = base_now - timedelta(minutes=5)
    artifact = BackupArtifact.objects.create(
        filename=claimed_path.name,
        local_path=str(claimed_path),
        checksum_sha256=hashlib.sha256(claimed_path.read_bytes()).hexdigest(),
        size_bytes=claimed_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
        status=BackupArtifact.Status.RESTORING,
        restore_started_at=started_at,
    )
    BackupArtifact.objects.filter(pk=artifact.pk).update(
        created_at=base_now - timedelta(days=40)
    )
    original_eligible = engine_prune._eligible_expired_artifacts

    def eligible_after_compensation(*args: Any, **kwargs: Any) -> Any:
        # A busy child's exact-claim rollback lands after retention was
        # computed in the old read order; in prune's candidate-first
        # order it lands before the candidate read, so the later
        # retention computation still protects the now-validated dump.
        BackupArtifact.objects.filter(
            pk=artifact.pk,
            status=BackupArtifact.Status.RESTORING,
            restore_started_at=started_at,
        ).update(status=BackupArtifact.Status.VALIDATED, restore_started_at=None)
        return original_eligible(*args, **kwargs)

    monkeypatch.setattr(
        engine_prune, "_eligible_expired_artifacts", eligible_after_compensation
    )
    policy = build_policy_snapshot_from_settings()

    deleted_count = prune_expired_backups(policy=policy, now=base_now)

    assert deleted_count == 0
    artifact.refresh_from_db()
    assert artifact.status == BackupArtifact.Status.VALIDATED
    assert artifact.deleted_at is None
    assert claimed_path.read_bytes() == b"compensation claimed dump"


@pytest.mark.django_db(transaction=True)
def test_prune_failed_newer_unlinked_dump_cannot_displace_last_usable_dump(
    superuser: Any,
    tmp_path: Path,
) -> None:
    """A newer dump with a proved checksum mismatch never occupies retention."""
    base_now = datetime.now(timezone.utc)
    usable_path = tmp_path / "older-usable.dump"
    usable_path.write_bytes(b"older usable dump")
    usable = BackupArtifact.objects.create(
        filename=usable_path.name,
        local_path=str(usable_path),
        checksum_sha256=hashlib.sha256(usable_path.read_bytes()).hexdigest(),
        size_bytes=usable_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
        status=BackupArtifact.Status.VALIDATED,
    )
    BackupArtifact.objects.filter(pk=usable.pk).update(
        created_at=base_now - timedelta(days=40)
    )
    failed_path = tmp_path / "newer-failed.dump"
    failed_path.write_bytes(b"newer failed dump")
    failed = BackupArtifact.objects.create(
        filename=failed_path.name,
        local_path=str(failed_path),
        checksum_sha256="0" * 64,
        size_bytes=failed_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={"remote_upload_error": "historical upload failure"},
        initiated_by=superuser,
        status=BackupArtifact.Status.FAILED,
    )
    BackupArtifact.objects.filter(pk=failed.pk).update(
        created_at=base_now - timedelta(days=35),
        validated_at=base_now - timedelta(days=35),
        updated_at=base_now - timedelta(days=35),
        validation_notes="checksum mismatch",
        restore_error="Restore gate is closed for production.",
    )
    usable_bytes = usable_path.read_bytes()
    policy = build_policy_snapshot_from_settings()

    deleted_count = prune_expired_backups(policy=policy, now=base_now)

    assert deleted_count == 1
    usable.refresh_from_db()
    assert usable.status == BackupArtifact.Status.VALIDATED
    assert usable.deleted_at is None
    assert usable_path.read_bytes() == usable_bytes
    assert (
        hashlib.sha256(usable_path.read_bytes()).hexdigest() == usable.checksum_sha256
    )
    failed.refresh_from_db()
    assert failed.status == BackupArtifact.Status.DELETED
    assert failed.deleted_at is not None
    assert not failed_path.exists()


@pytest.mark.django_db(transaction=True)
def test_prune_retry_after_newer_removal_tombstones_split_and_keeps_surviving_dump(
    postgresql_backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
) -> None:
    """A split pair left newest by admin deletion cannot shield itself."""
    from quickscale_core.dr_engine import persistence as engine_persistence

    base_now = datetime.now(timezone.utc)
    older_path = tmp_path / "older-surviving.dump"
    older_path.write_bytes(b"older surviving dump")
    older_artifact = BackupArtifact.objects.create(
        filename=older_path.name,
        local_path=str(older_path),
        checksum_sha256=hashlib.sha256(older_path.read_bytes()).hexdigest(),
        size_bytes=older_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
    )
    BackupArtifact.objects.filter(pk=older_artifact.pk).update(
        created_at=base_now - timedelta(days=40)
    )

    middle_artifact = postgresql_backup_artifact
    middle_root = tmp_path / "middle-snapshot"
    middle_root.mkdir()
    middle_snapshot = BackupSnapshot.objects.create(
        snapshot_id="snap-split-middle",
        authoritative_dump=middle_artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(middle_root),
        child_descriptors_json={
            "database": {
                "kind": "database_dump",
                "status": BackupSnapshot.Status.READY,
                "relative_path": f"database/{middle_artifact.filename}",
                "local_path": middle_artifact.local_path,
                "size_bytes": middle_artifact.size_bytes,
                "checksum_sha256": middle_artifact.checksum_sha256,
                "metadata": {"backup_format": middle_artifact.backup_format},
            },
            "sidecars": {},
        },
    )
    BackupArtifact.objects.filter(pk=middle_artifact.pk).update(
        created_at=base_now - timedelta(days=35)
    )
    BackupSnapshot.objects.filter(pk=middle_snapshot.pk).update(
        created_at=base_now - timedelta(days=35)
    )

    newer_path = tmp_path / "newer-removed.dump"
    newer_path.write_bytes(b"newer removed point")
    newer_artifact = BackupArtifact.objects.create(
        filename=newer_path.name,
        local_path=str(newer_path),
        checksum_sha256=hashlib.sha256(newer_path.read_bytes()).hexdigest(),
        size_bytes=newer_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
    )
    newer_snapshot = BackupSnapshot.objects.create(
        snapshot_id="snap-split-newer-removed",
        authoritative_dump=newer_artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path / "snap-split-newer-removed"),
        child_descriptors_json={},
    )
    BackupArtifact.objects.filter(pk=newer_artifact.pk).update(
        created_at=base_now - timedelta(days=30)
    )
    BackupSnapshot.objects.filter(pk=newer_snapshot.pk).update(
        created_at=base_now - timedelta(days=30)
    )
    older_bytes = older_path.read_bytes()
    policy = build_policy_snapshot_from_settings()
    original_save_artifact = engine_persistence.save_artifact

    def interrupt_after_snapshot_tombstone(
        saved_artifact: Any, update_fields: list[str]
    ) -> None:
        if saved_artifact.pk == middle_artifact.pk:
            raise RuntimeError("interrupted between catalog tombstones")
        original_save_artifact(saved_artifact, update_fields=update_fields)

    with patch.object(
        engine_persistence,
        "save_artifact",
        side_effect=interrupt_after_snapshot_tombstone,
    ):
        with pytest.raises(RuntimeError, match="interrupted between"):
            prune_expired_backups(policy=policy, now=base_now)

    middle_snapshot.refresh_from_db()
    middle_artifact.refresh_from_db()
    assert middle_snapshot.status == BackupSnapshot.Status.DELETED
    assert middle_artifact.status == BackupArtifact.Status.READY
    assert middle_artifact.deleted_at is None
    assert older_path.read_bytes() == older_bytes

    delete_artifact_files(newer_artifact)
    newer_snapshot.delete()
    newer_artifact.delete()
    assert not newer_path.exists()

    deleted_count = prune_expired_backups(policy=policy, now=base_now)

    assert deleted_count == 1
    middle_snapshot.refresh_from_db()
    middle_artifact.refresh_from_db()
    assert middle_snapshot.status == BackupSnapshot.Status.DELETED
    assert middle_artifact.status == BackupArtifact.Status.DELETED
    assert middle_artifact.deleted_at is not None
    older_artifact.refresh_from_db()
    assert older_artifact.status == BackupArtifact.Status.READY
    assert older_artifact.deleted_at is None
    assert older_path.read_bytes() == older_bytes


@pytest.mark.django_db(transaction=True)
def test_unlinked_artifact_remote_cleanup_retries_after_remote_failure(
    superuser: Any,
    tmp_path: Path,
) -> None:
    """A failed remote delete stays retryable until cleanup succeeds."""
    newer_path = tmp_path / "newer-retained.dump"
    newer_path.write_bytes(b"newer retained point")
    newer_artifact = BackupArtifact.objects.create(
        filename=newer_path.name,
        local_path=str(newer_path),
        checksum_sha256=hashlib.sha256(newer_path.read_bytes()).hexdigest(),
        size_bytes=newer_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
    )
    BackupSnapshot.objects.create(
        snapshot_id="snap-remote-retry-newer",
        authoritative_dump=newer_artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path / "snap-remote-retry-newer"),
        child_descriptors_json={},
    )
    newer_bytes = newer_path.read_bytes()

    expired_path = tmp_path / "expired-unlinked.dump"
    expired_path.write_bytes(b"expired unlinked dump")
    expired_artifact = BackupArtifact.objects.create(
        filename=expired_path.name,
        local_path=str(expired_path),
        remote_key="expired-remote-key",
        checksum_sha256=hashlib.sha256(expired_path.read_bytes()).hexdigest(),
        size_bytes=expired_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
    )
    BackupArtifact.objects.filter(pk=expired_artifact.pk).update(
        created_at=datetime.now(timezone.utc) - timedelta(days=30)
    )
    remote_objects = {"expired-remote-key"}

    def failing_deleter(remote_key: str, _policy: Any) -> None:
        raise BackupError(f"simulated remote deletion failure for {remote_key}")

    def succeeding_deleter(remote_key: str, _policy: Any) -> None:
        remote_objects.discard(remote_key)

    policy = build_policy_snapshot_from_settings()
    now = datetime.now(timezone.utc)
    with pytest.raises(BackupError, match="simulated remote deletion failure"):
        prune_expired_backups(policy=policy, now=now, remote_deleter=failing_deleter)

    expired_artifact.refresh_from_db()
    assert expired_artifact.status == BackupArtifact.Status.DELETED
    assert expired_artifact.deleted_at is not None
    assert expired_artifact.metadata_json["storage_cleanup_pending"] is True
    assert not expired_path.exists()
    assert remote_objects == {"expired-remote-key"}
    assert newer_path.read_bytes() == newer_bytes

    deleted_count = prune_expired_backups(
        policy=policy, now=now, remote_deleter=succeeding_deleter
    )

    assert deleted_count == 1
    assert remote_objects == set()
    expired_artifact.refresh_from_db()
    assert expired_artifact.status == BackupArtifact.Status.DELETED
    assert expired_artifact.metadata_json.get("storage_cleanup_pending") is not True
    newer_artifact.refresh_from_db()
    assert newer_artifact.status == BackupArtifact.Status.READY
    assert newer_path.read_bytes() == newer_bytes


@pytest.mark.django_db
def test_prune_refuses_inside_enclosing_transaction(
    postgresql_backup_artifact: BackupArtifact,
) -> None:
    """Prune inside a caller transaction cannot commit tombstones first."""
    from quickscale_core.runtime import BackupRestoreBlocked

    artifact = postgresql_backup_artifact
    dump_path = Path(artifact.local_path)
    with pytest.raises(BackupRestoreBlocked, match="enclosing transaction"):
        prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=datetime.now(timezone.utc),
        )

    artifact.refresh_from_db()
    assert artifact.status == BackupArtifact.Status.READY
    assert dump_path.exists()


@pytest.mark.django_db
def test_public_delete_refuses_same_transaction_tombstone(
    postgresql_backup_artifact: BackupArtifact,
) -> None:
    """A tombstone visible only on this connection is not committed proof."""
    from quickscale_core.runtime import BackupRestoreBlocked

    artifact = postgresql_backup_artifact
    artifact.status = BackupArtifact.Status.DELETED
    artifact.deleted_at = datetime.now(timezone.utc)
    artifact.save(update_fields=["status", "deleted_at", "updated_at"])
    dump_path = Path(artifact.local_path)

    with pytest.raises(BackupRestoreBlocked, match="enclosing transaction"):
        delete_artifact_files(artifact)

    assert dump_path.exists()


@pytest.mark.django_db(transaction=True)
def test_explicit_delete_refuses_foreign_owned_artifact(
    superuser: Any,
    tmp_path: Path,
) -> None:
    """Deleting a copied row must not remove the owner's shared archive."""
    from quickscale_core.runtime import BackupRestoreBlocked

    path = tmp_path / "foreign-owned.dump"
    path.write_bytes(b"foreign owned bytes")
    artifact = BackupArtifact.objects.create(
        filename=path.name,
        local_path=str(path),
        remote_key="foreign-owned-key",
        checksum_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        size_bytes=path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": "source.example",
                "port": "5432",
                "name": "other_source_db",
            },
            "source_purge_history": [],
        },
        initiated_by=superuser,
    )

    with pytest.raises(BackupRestoreBlocked, match="owned by another catalog"):
        delete_artifact_files(artifact)

    artifact.refresh_from_db()
    assert artifact.status == BackupArtifact.Status.READY
    assert artifact.deleted_at is None
    assert path.read_bytes() == b"foreign owned bytes"


@pytest.mark.django_db(transaction=True)
def test_prune_retention_skips_foreign_copied_point(
    superuser: Any,
    tmp_path: Path,
) -> None:
    """A foreign copied row cannot displace the last local recovery point."""
    base_now = datetime.now(timezone.utc)

    def _linked_point(
        name: str,
        snapshot_id: str,
        *,
        aged_days: int,
        metadata_json: dict[str, Any],
        remote_key: str = "",
    ) -> tuple[BackupArtifact, BackupSnapshot, Path]:
        path = tmp_path / name
        path.write_bytes(f"{name} bytes".encode())
        artifact = BackupArtifact.objects.create(
            filename=path.name,
            local_path=str(path),
            remote_key=remote_key,
            checksum_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            size_bytes=path.stat().st_size,
            backup_format="pg_dump_custom",
            database_engine="django.db.backends.postgresql",
            database_name="quickscale_test",
            metadata_json=metadata_json,
            initiated_by=superuser,
        )
        snapshot = BackupSnapshot.objects.create(
            snapshot_id=snapshot_id,
            authoritative_dump=artifact,
            status=BackupSnapshot.Status.READY,
            source_environment="local",
            local_root_path=str(tmp_path / snapshot_id),
            child_descriptors_json={},
        )
        aged_at = base_now - timedelta(days=aged_days)
        BackupArtifact.objects.filter(pk=artifact.pk).update(created_at=aged_at)
        BackupSnapshot.objects.filter(pk=snapshot.pk).update(created_at=aged_at)
        return artifact, snapshot, path

    older_artifact, older_snapshot, older_path = _linked_point(
        "older-local.dump",
        "snap-foreign-older",
        aged_days=40,
        metadata_json={},
    )
    foreign_artifact, foreign_snapshot, foreign_path = _linked_point(
        "foreign-copied.dump",
        "snap-foreign-copied",
        aged_days=30,
        metadata_json={
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": "source.example",
                "port": "5432",
                "name": "other_source_db",
            },
            "source_purge_history": [],
        },
        remote_key="foreign-owned-key",
    )
    older_bytes = older_path.read_bytes()
    foreign_bytes = foreign_path.read_bytes()

    deleted_count = prune_expired_backups(
        policy=build_policy_snapshot_from_settings(), now=base_now
    )

    assert deleted_count == 0
    older_artifact.refresh_from_db()
    older_snapshot.refresh_from_db()
    foreign_artifact.refresh_from_db()
    foreign_snapshot.refresh_from_db()
    assert older_artifact.status == BackupArtifact.Status.READY
    assert older_snapshot.status == BackupSnapshot.Status.READY
    assert older_path.read_bytes() == older_bytes
    assert foreign_artifact.status == BackupArtifact.Status.READY
    assert foreign_snapshot.status == BackupSnapshot.Status.READY
    assert foreign_path.read_bytes() == foreign_bytes


@pytest.mark.django_db(transaction=True)
def test_owned_delete_boundary_writes_no_tombstone_on_rollback(
    postgresql_backup_artifact: BackupArtifact,
    tmp_path: Path,
) -> None:
    """The owned boundary alone writes nothing before Django admission.

    Tombstones are recorded by the delete hooks inside the admin
    transaction only after Django admits the request, so a crash or
    refusal inside the boundary leaves rows and storage unchanged; the
    durable-tombstone retry shape is covered by the admin route controls.
    """
    from quickscale_modules_backups._admin_artifact import _owned_delete_boundary

    artifact = postgresql_backup_artifact
    snapshot_root = tmp_path / "admin-tombstone-snapshot"
    snapshot_root.mkdir()
    snapshot = BackupSnapshot.objects.create(
        snapshot_id="snap-admin-tombstone",
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(snapshot_root),
        child_descriptors_json={
            "database": {
                "kind": "database_dump",
                "status": BackupSnapshot.Status.READY,
                "relative_path": f"database/{artifact.filename}",
                "local_path": artifact.local_path,
                "size_bytes": artifact.size_bytes,
                "checksum_sha256": artifact.checksum_sha256,
                "metadata": {"backup_format": artifact.backup_format},
            },
            "sidecars": {},
        },
    )
    dump_path = Path(artifact.local_path)

    with pytest.raises(RuntimeError, match="crash inside atomic"):
        with _owned_delete_boundary(BackupArtifact, owner_artifacts=(artifact,)):
            raise RuntimeError("crash inside atomic delete")

    snapshot.refresh_from_db()
    artifact.refresh_from_db()
    assert snapshot.status == BackupSnapshot.Status.READY
    assert artifact.status == BackupArtifact.Status.READY
    assert artifact.deleted_at is None
    assert "storage_cleanup_pending" not in (artifact.metadata_json or {})
    assert dump_path.exists()
    assert snapshot_root.exists()


@pytest.mark.django_db
def test_public_delete_refuses_inside_enclosing_transaction(
    postgresql_backup_artifact: BackupArtifact,
) -> None:
    """Storage deletion inside a caller transaction refuses before mutation."""
    from quickscale_core.runtime import BackupRestoreBlocked

    artifact = postgresql_backup_artifact
    dump_path = Path(artifact.local_path)
    with pytest.raises(BackupRestoreBlocked, match="enclosing transaction"):
        delete_artifact_files(artifact)

    artifact.refresh_from_db()
    assert artifact.status == BackupArtifact.Status.READY
    assert artifact.deleted_at is None
    assert "storage_cleanup_pending" not in (artifact.metadata_json or {})
    assert dump_path.exists()


@pytest.mark.django_db(transaction=True)
def test_direct_linked_delete_records_completion_only_after_storage_succeeds(
    postgresql_backup_artifact: BackupArtifact,
    tmp_path: Path,
) -> None:
    """Direct linked deletion completes the split pair only on success.

    A storage failure leaves the pending tombstone blocking (and the
    retry able to finish); a successful delete records the artifact
    completion so no later restore is stranded.
    """
    from quickscale_core.dr_engine import _prune as engine_prune
    from quickscale_modules_backups.persistence import (
        _BackupArtifactPersistenceProvider,
    )

    artifact = postgresql_backup_artifact
    dump_path = Path(artifact.local_path)
    snapshot = BackupSnapshot.objects.create(
        snapshot_id="snap-direct-linked-delete",
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path / "snap-direct-linked-delete"),
        child_descriptors_json={},
    )
    since = datetime.now(timezone.utc)
    provider = _BackupArtifactPersistenceProvider()

    with patch.object(
        engine_prune._remote,
        "_delete_snapshot_storage",
        side_effect=OSError("simulated storage failure"),
    ):
        with pytest.raises(OSError, match="simulated storage failure"):
            delete_artifact_files(artifact)

    snapshot.refresh_from_db()
    artifact.refresh_from_db()
    assert snapshot.status == BackupSnapshot.Status.DELETED
    assert artifact.status == BackupArtifact.Status.READY
    assert artifact.deleted_at is None
    assert provider.has_pending_tombstone(since=since) is True

    delete_artifact_files(artifact)

    snapshot.refresh_from_db()
    artifact.refresh_from_db()
    assert snapshot.status == BackupSnapshot.Status.DELETED
    assert artifact.status == BackupArtifact.Status.DELETED
    assert artifact.deleted_at is not None
    assert not dump_path.exists()
    assert provider.has_pending_tombstone(since=since) is False


@pytest.mark.django_db(transaction=True)
def test_direct_linked_delete_stays_pending_when_storage_inaccessible(
    postgresql_backup_artifact: BackupArtifact,
    tmp_path: Path,
) -> None:
    """Inaccessible linked storage is not proven absence: cleanup stays pending.

    A permission failure while resolving/stat-ing the snapshot root or
    dump must propagate so no completion is recorded; a retry after
    access returns removes the storage and only then completes.
    """
    from quickscale_modules_backups.persistence import (
        _BackupArtifactPersistenceProvider,
    )

    if os.geteuid() == 0:
        pytest.skip("permission bits do not restrict root")
    artifact = postgresql_backup_artifact
    locked_dir = tmp_path / "locked"
    locked_dir.mkdir()
    dump_path = locked_dir / "inaccessible.dump"
    dump_path.write_bytes(b"inaccessible dump")
    snapshot_root = locked_dir / "snap-root"
    snapshot_root.mkdir()
    (snapshot_root / "sidecar.txt").write_bytes(b"sidecar")
    artifact.local_path = str(dump_path)
    artifact.save(update_fields=["local_path", "updated_at"])
    snapshot = BackupSnapshot.objects.create(
        snapshot_id="snap-inaccessible-storage",
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(snapshot_root),
        child_descriptors_json={},
    )
    since = datetime.now(timezone.utc)
    provider = _BackupArtifactPersistenceProvider()

    locked_dir.chmod(0o000)
    try:
        with pytest.raises(PermissionError):
            delete_artifact_files(artifact)
    finally:
        locked_dir.chmod(0o700)

    snapshot.refresh_from_db()
    artifact.refresh_from_db()
    assert snapshot.status == BackupSnapshot.Status.DELETED
    assert artifact.status == BackupArtifact.Status.READY
    assert artifact.deleted_at is None
    assert provider.has_pending_tombstone(since=since) is True
    assert dump_path.exists()

    delete_artifact_files(artifact)

    snapshot.refresh_from_db()
    artifact.refresh_from_db()
    assert artifact.status == BackupArtifact.Status.DELETED
    assert artifact.deleted_at is not None
    assert not dump_path.exists()
    assert provider.has_pending_tombstone(since=since) is False


@pytest.mark.django_db(transaction=True)
def test_pin_and_unpin_refuse_inside_enclosing_transaction(
    postgresql_backup_artifact: BackupArtifact,
    tmp_path: Path,
) -> None:
    """Pin writes refuse in a transaction instead of losing the boundary.

    Inside an enclosing transaction the write would commit only after
    the catalog lease released, so a prune on another process could
    delete the newly pinned point; refusal keeps the pin state intact.
    """
    from django.db import transaction

    from quickscale_core.runtime import (
        BackupRestoreBlocked,
        clear_backup_snapshot_rollback_pin,
        set_backup_snapshot_rollback_pin,
    )

    snapshot = BackupSnapshot.objects.create(
        snapshot_id="snap-transactional-pin",
        authoritative_dump=postgresql_backup_artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path / "snap-transactional-pin"),
        child_descriptors_json={},
    )

    with (
        transaction.atomic(),
        pytest.raises(BackupRestoreBlocked, match="enclosing transaction"),
    ):
        set_backup_snapshot_rollback_pin(
            snapshot.snapshot_id, ttl_hours=24, reason="window"
        )

    snapshot.refresh_from_db()
    assert snapshot.rollback_pin_expires_at is None
    assert snapshot.rollback_pin_reason == ""

    set_backup_snapshot_rollback_pin(
        snapshot.snapshot_id, ttl_hours=24, reason="window"
    )
    snapshot.refresh_from_db()
    assert snapshot.rollback_pin_expires_at is not None

    with (
        transaction.atomic(),
        pytest.raises(BackupRestoreBlocked, match="enclosing transaction"),
    ):
        clear_backup_snapshot_rollback_pin(snapshot.snapshot_id)

    snapshot.refresh_from_db()
    assert snapshot.rollback_pin_expires_at is not None
    assert snapshot.rollback_pin_reason == "window"


@pytest.mark.django_db(transaction=True)
def test_prune_retry_after_tombstone_before_storage_keeps_surviving_dump(
    postgresql_backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
) -> None:
    """A tombstoned point awaiting storage deletion cannot win retention."""
    from quickscale_core.dr_engine import _prune as engine_prune

    base_now = datetime.now(timezone.utc)
    older_path = tmp_path / "older-before-tombstone.dump"
    older_path.write_bytes(b"older surviving dump")
    older_artifact = BackupArtifact.objects.create(
        filename=older_path.name,
        local_path=str(older_path),
        checksum_sha256=hashlib.sha256(older_path.read_bytes()).hexdigest(),
        size_bytes=older_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
    )
    BackupArtifact.objects.filter(pk=older_artifact.pk).update(
        created_at=base_now - timedelta(days=40)
    )

    middle_artifact = postgresql_backup_artifact
    middle_root = tmp_path / "middle-before-tombstone"
    middle_root.mkdir()
    middle_snapshot = BackupSnapshot.objects.create(
        snapshot_id="snap-before-tombstone-middle",
        authoritative_dump=middle_artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(middle_root),
        child_descriptors_json={
            "database": {
                "kind": "database_dump",
                "status": BackupSnapshot.Status.READY,
                "relative_path": f"database/{middle_artifact.filename}",
                "local_path": middle_artifact.local_path,
                "size_bytes": middle_artifact.size_bytes,
                "checksum_sha256": middle_artifact.checksum_sha256,
                "metadata": {"backup_format": middle_artifact.backup_format},
            },
            "sidecars": {},
        },
    )
    BackupArtifact.objects.filter(pk=middle_artifact.pk).update(
        created_at=base_now - timedelta(days=35)
    )
    BackupSnapshot.objects.filter(pk=middle_snapshot.pk).update(
        created_at=base_now - timedelta(days=35)
    )

    newer_path = tmp_path / "newer-before-tombstone.dump"
    newer_path.write_bytes(b"newer removed point")
    newer_artifact = BackupArtifact.objects.create(
        filename=newer_path.name,
        local_path=str(newer_path),
        checksum_sha256=hashlib.sha256(newer_path.read_bytes()).hexdigest(),
        size_bytes=newer_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=superuser,
    )
    newer_snapshot = BackupSnapshot.objects.create(
        snapshot_id="snap-before-tombstone-newer",
        authoritative_dump=newer_artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path / "snap-before-tombstone-newer"),
        child_descriptors_json={},
    )
    BackupArtifact.objects.filter(pk=newer_artifact.pk).update(
        created_at=base_now - timedelta(days=30)
    )
    BackupSnapshot.objects.filter(pk=newer_snapshot.pk).update(
        created_at=base_now - timedelta(days=30)
    )
    older_bytes = older_path.read_bytes()
    middle_path = Path(middle_artifact.local_path)
    policy = build_policy_snapshot_from_settings()

    def interrupt_before_storage(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("interrupted after the snapshot tombstone")

    with patch.object(
        engine_prune,
        "_delete_snapshot_storage_under_lease",
        side_effect=interrupt_before_storage,
    ):
        with pytest.raises(RuntimeError, match="after the snapshot tombstone"):
            prune_expired_backups(policy=policy, now=base_now)

    middle_snapshot.refresh_from_db()
    middle_artifact.refresh_from_db()
    assert middle_snapshot.status == BackupSnapshot.Status.DELETED
    assert middle_artifact.status == BackupArtifact.Status.READY
    assert middle_path.exists()
    assert older_path.read_bytes() == older_bytes

    delete_artifact_files(newer_artifact)
    newer_snapshot.delete()
    newer_artifact.delete()
    assert not newer_path.exists()

    deleted_count = prune_expired_backups(policy=policy, now=base_now)

    assert deleted_count == 1
    middle_snapshot.refresh_from_db()
    middle_artifact.refresh_from_db()
    assert middle_snapshot.status == BackupSnapshot.Status.DELETED
    assert middle_artifact.status == BackupArtifact.Status.DELETED
    assert middle_artifact.deleted_at is not None
    older_artifact.refresh_from_db()
    assert older_artifact.status == BackupArtifact.Status.READY
    assert older_artifact.deleted_at is None
    assert older_path.read_bytes() == older_bytes


@pytest.mark.django_db(transaction=True)
def test_prune_completes_admitted_cleanup_of_pinned_split_pair(
    postgresql_backup_artifact: BackupArtifact,
    tmp_path: Path,
) -> None:
    """A committed admin tombstone retries despite the snapshot's pin.

    The snapshot tombstone is the admitted deletion; the still-active
    rollback pin must not suppress the cleanup retry, and the pin can no
    longer be cleared once the snapshot is deleted.
    """
    artifact = postgresql_backup_artifact
    base_now = datetime.now(timezone.utc)
    snapshot_root = tmp_path / "pinned-split-snapshot"
    snapshot_root.mkdir()
    snapshot = BackupSnapshot.objects.create(
        snapshot_id="snap-pinned-split",
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.DELETED,
        source_environment="local",
        local_root_path=str(snapshot_root),
        rollback_pin_expires_at=base_now + timedelta(days=1),
        rollback_pin_reason="keep for window",
        child_descriptors_json={
            "database": {
                "kind": "database_dump",
                "status": BackupSnapshot.Status.DELETED,
                "relative_path": f"database/{artifact.filename}",
                "local_path": artifact.local_path,
                "size_bytes": artifact.size_bytes,
                "checksum_sha256": artifact.checksum_sha256,
                "metadata": {"backup_format": artifact.backup_format},
            },
            "sidecars": {},
        },
    )
    aged_at = base_now - timedelta(days=30)
    BackupArtifact.objects.filter(pk=artifact.pk).update(created_at=aged_at)
    BackupSnapshot.objects.filter(pk=snapshot.pk).update(created_at=aged_at)
    dump_path = Path(artifact.local_path)
    assert dump_path.exists()

    deleted_count = prune_expired_backups(
        policy=build_policy_snapshot_from_settings(),
        now=base_now,
    )

    assert deleted_count == 1
    snapshot.refresh_from_db()
    artifact.refresh_from_db()
    assert snapshot.status == BackupSnapshot.Status.DELETED
    assert artifact.status == BackupArtifact.Status.DELETED
    assert artifact.deleted_at is not None
    assert not dump_path.exists()
    assert not snapshot_root.exists()
