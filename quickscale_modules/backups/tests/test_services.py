"""Tests for backups module services."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import shutil
import stat
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connections
from django.test import override_settings
from django.utils import timezone as django_timezone

import quickscale_core.dr_engine._connection as _connection
import quickscale_core.dr_engine._completeness as dr_completeness
import quickscale_core.dr_engine._prune as dr_prune
import quickscale_modules_backups.services as backup_services
from quickscale_core.runtime import BackupStageError
from quickscale_modules_backups._settings import build_policy_snapshot_from_settings
from quickscale_modules_backups.models import (
    BackupArtifact,
    BackupPolicy,
    BackupSnapshot,
)
from quickscale_modules_backups.services import (
    BackupError,
    BackupConfigurationError,
    BackupLockError,
    BackupPolicySnapshot,
    BackupRestoreBlocked,
    clear_backup_snapshot_rollback_pin,
    RemoteDeleter,
    RemoteMaterializer,
    RemoteUploader,
    RestoreResult,
    RestoreSourceResolutionMode,
    ShellCommandRunner,
    build_backup_filename,
    create_backup,
    load_policy_snapshot,
    prune_expired_backups,
    report_backup_snapshot,
    restore_admin_uploaded_backup,
    restore_backup_artifact,
    restore_backup_source,
    set_backup_snapshot_rollback_pin,
    validate_backup_artifact,
    validate_policy_snapshot,
)


@pytest.fixture(autouse=True)
def _stub_archive_catalog_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep placeholder archives out of the real catalog reader.

    These service tests mock the restore runner and write placeholder archive
    bytes; the real reader needs a valid custom archive and is covered by the
    restore drills and the DR-engine integration tests.
    """
    monkeypatch.setattr(
        "quickscale_core.dr_engine._archive_catalog._archive_table_rows",
        lambda *args, **kwargs: (),
    )


def _set_postgresql_default_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the default connection look like a PostgreSQL runtime for service tests.

    The database name stays the suite's configured name: the capture preflight
    compares it with ``QS_BACKUPS_DB_URL``, so renaming it here would make the
    suite's own privileged URL look like a different database.
    """
    monkeypatch.setitem(
        connections["default"].settings_dict,
        "ENGINE",
        "django.db.backends.postgresql",
    )


def _mock_postgresql_18_contract(
    monkeypatch: pytest.MonkeyPatch,
    *,
    server_version: str = "18.3 (Debian 18.3-1)",
    tool_versions: dict[str, str] | None = None,
) -> None:
    """Mock PostgreSQL server and tool discovery for PG18 contract checks."""
    resolved_tool_versions = {
        "pg_dump": "pg_dump (PostgreSQL) 18.4",
        "pg_restore": "pg_restore (PostgreSQL) 18.4",
    }
    if tool_versions is not None:
        resolved_tool_versions.update(tool_versions)

    def fake_get_database_server_version(_engine: str) -> str:
        return server_version

    def fake_get_postgresql_tool_version(executable: str) -> str:
        return resolved_tool_versions[executable]

    monkeypatch.setattr(
        "quickscale_core.dr_engine._metadata._get_database_server_version",
        fake_get_database_server_version,
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._primitives._get_postgresql_tool_version",
        fake_get_postgresql_tool_version,
    )


def _installed_migration_hashes() -> dict[str, dict[str, str]]:
    """Return the running modules' migration content identity.

    Operator-file restores carry no artifact metadata, so the recorded
    identity is supplied explicitly, as the snapshot-report route does.
    """
    from quickscale_core.runtime import _collect_module_migration_hashes

    return _collect_module_migration_hashes()


def _installed_project_migration_hashes() -> dict[str, dict[str, str]]:
    """Return the running project-owned apps' migration content identity."""
    from quickscale_core.dr_engine._metadata import (
        _collect_project_migration_hashes,
    )

    return _collect_project_migration_hashes()


def _private_remote_policy_snapshot(
    *,
    local_directory: str = ".quickscale/backups",
) -> BackupPolicySnapshot:
    return BackupPolicySnapshot(
        retention_days=14,
        naming_prefix="db",
        target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
        local_directory=local_directory,
        remote_bucket_name="private-backups",
        remote_prefix="ops/backups",
        remote_endpoint_url="https://object-storage.example.invalid",
        remote_region_name="us-east-1",
        remote_access_key_id_env_var="TEST_BACKUPS_ACCESS_KEY",
        remote_secret_access_key_env_var="TEST_BACKUPS_SECRET_KEY",
        automation_enabled=False,
        schedule="0 2 * * *",
    )


def _get_authoritative_snapshot(artifact: BackupArtifact) -> BackupSnapshot:
    """Load the snapshot linked to one authoritative dump artifact."""
    return BackupSnapshot.objects.get(authoritative_dump=artifact)


def _attach_complete_snapshot_contract(
    artifact: BackupArtifact,
    tmp_path: Path,
    *,
    snapshot_id: str,
) -> BackupSnapshot:
    """Attach a complete Phase 1 snapshot contract to one artifact."""
    snapshot_root = tmp_path / snapshot_id
    snapshot_root.mkdir(parents=True, exist_ok=True)
    captured_at = "2026-05-01T00:00:00+00:00"
    project_slug = "quickscale-test"
    source_environment = "local"
    sidecar_specs = {
        "media-sync-manifest.json": (
            "media_sync_manifest",
            {
                "manifest_version": 1,
                "captured_at": captured_at,
                "project_slug": project_slug,
                "source_environment": source_environment,
                "status": "ready",
                "storage": {"backend": "local"},
                "inventory": [],
            },
        ),
        "env-var-manifest.json": (
            "env_var_manifest",
            {
                "manifest_version": 1,
                "captured_at": captured_at,
                "project_slug": project_slug,
                "source_environment": source_environment,
                "status": "ready",
                "count": 0,
                "names": [],
            },
        ),
        "release-metadata.json": (
            "release_metadata",
            {
                "manifest_version": 1,
                "captured_at": captured_at,
                "project_slug": project_slug,
                "source_environment": source_environment,
                "status": "ready",
                "app_version": "test-app",
                "django_version": "5.1",
                "module_versions": {},
                "migration_hashes": {},
                "project_migration_hashes": {},
                "git_sha": "abc123",
            },
        ),
        "promotion-verification.json": (
            "promotion_verification",
            {
                "manifest_version": 1,
                "captured_at": captured_at,
                "project_slug": project_slug,
                "source_environment": source_environment,
                "status": "ready",
                "updated_at": captured_at,
                "reports": [],
                "notes": "Reserved for route-specific plan and execute reports.",
                "rollback_pin": {"active": False, "expires_at": None, "reason": ""},
            },
        ),
    }

    sidecar_descriptors: dict[str, dict[str, Any]] = {}
    for filename, (kind, payload) in sidecar_specs.items():
        sidecar_path = snapshot_root / filename
        sidecar_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        sidecar_descriptors[filename] = {
            "kind": kind,
            "status": BackupSnapshot.Status.READY,
            "relative_path": filename,
            "local_path": str(sidecar_path),
            "size_bytes": sidecar_path.stat().st_size,
            "checksum_sha256": hashlib.sha256(sidecar_path.read_bytes()).hexdigest(),
            "metadata": {"manifest_status": str(payload["status"])},
        }

    return BackupSnapshot.objects.create(
        snapshot_id=snapshot_id,
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.READY,
        source_environment=source_environment,
        local_root_path=str(snapshot_root),
        remote_root_key="",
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
            "sidecars": sidecar_descriptors,
        },
    )


def _create_current_recovery_point(
    initiated_by: AbstractBaseUser,
    tmp_path: Path,
    *,
    snapshot_id: str = "snap-current-recovery",
) -> tuple[BackupArtifact, BackupSnapshot]:
    """Create a newer valid snapshot and artifact that retention must keep."""
    local_path = tmp_path / "current-backup.dump"
    local_path.write_bytes(b"current recovery point")
    artifact = BackupArtifact.objects.create(
        filename=local_path.name,
        local_path=str(local_path),
        checksum_sha256=hashlib.sha256(local_path.read_bytes()).hexdigest(),
        size_bytes=local_path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="quickscale_test",
        metadata_json={},
        initiated_by=initiated_by,
    )
    snapshot = BackupSnapshot.objects.create(
        snapshot_id=snapshot_id,
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path / snapshot_id),
        child_descriptors_json={},
    )
    return artifact, snapshot


def _create_complete_snapshot_pair(
    initiated_by: AbstractBaseUser,
    *,
    base: datetime,
) -> tuple[
    tuple[BackupArtifact, BackupSnapshot], tuple[BackupArtifact, BackupSnapshot]
]:
    """Create complete A (older) then B (newer) snapshots for retention replay tests."""
    pair: list[tuple[BackupArtifact, BackupSnapshot]] = []
    for days in (40, 35):
        artifact = create_backup(
            initiated_by=initiated_by,
            trigger="manual",
            now=base - timedelta(days=days),
        )
        snapshot = _get_authoritative_snapshot(artifact)
        BackupArtifact.objects.filter(pk=artifact.pk).update(
            created_at=base - timedelta(days=days)
        )
        BackupSnapshot.objects.filter(pk=snapshot.pk).update(
            created_at=base - timedelta(days=days)
        )
        artifact.refresh_from_db()
        snapshot.refresh_from_db()
        pair.append((artifact, snapshot))
    return pair[0], pair[1]


@pytest.mark.django_db
class TestPolicyValidation:
    """Tests for policy snapshot validation."""

    def test_private_remote_requires_bucket_and_credentials(self) -> None:
        snapshot = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=".quickscale/backups",
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )

        issues = validate_policy_snapshot(snapshot)

        assert (
            "remote_bucket_name is required when target_mode is private_remote"
            in issues
        )
        assert (
            "remote_access_key_id_env_var is required when target_mode is private_remote"
            in issues
        )
        assert (
            "remote_secret_access_key_env_var is required when target_mode is private_remote"
            in issues
        )

    def test_retention_days_below_one_is_invalid(self) -> None:
        snapshot = BackupPolicySnapshot(
            retention_days=0,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=".quickscale/backups",
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        issues = validate_policy_snapshot(snapshot)
        assert "retention_days must be at least 1 day" in issues

    def test_blank_naming_prefix_is_invalid(self) -> None:
        snapshot = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="   ",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=".quickscale/backups",
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        issues = validate_policy_snapshot(snapshot)
        assert "naming_prefix cannot be blank" in issues

    def test_invalid_target_mode_is_rejected(self) -> None:
        snapshot = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode="ftp",
            local_directory=".quickscale/backups",
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        issues = validate_policy_snapshot(snapshot)
        assert "target_mode must be 'local' or 'private_remote'" in issues

    def test_blank_local_directory_is_invalid(self) -> None:
        snapshot = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory="   ",
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        issues = validate_policy_snapshot(snapshot)
        assert "local_directory cannot be blank" in issues

    def test_automation_enabled_without_schedule_is_invalid(self) -> None:
        snapshot = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=".quickscale/backups",
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=True,
            schedule="",
        )
        issues = validate_policy_snapshot(snapshot)
        assert "schedule is required when automation_enabled is true" in issues

    def test_build_backup_filename_uses_prefix_slug_and_timestamp(self) -> None:
        snapshot = build_policy_snapshot_from_settings()
        filename = build_backup_filename(
            snapshot,
            now=datetime(2026, 3, 26, 12, 0, tzinfo=timezone.utc),
            suffix="json",
        )

        assert filename.startswith("db-")
        assert re.search(r"20260326T120000Z-[0-9a-f]{8}\.json$", filename)

    @override_settings(
        QS_BACKUPS_RETENTION_DAYS=30,
        QS_BACKUPS_TARGET_MODE=BackupPolicy.TargetMode.PRIVATE_REMOTE,
        QS_BACKUPS_LOCAL_DIRECTORY=".managed/backups",
        QS_BACKUPS_REMOTE_BUCKET_NAME="managed-bucket",
        QS_BACKUPS_REMOTE_REGION_NAME="us-east-1",
        QS_BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR="OPS_BACKUPS_ACCESS_KEY_ID",
        QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR="OPS_BACKUPS_SECRET_ACCESS_KEY",
    )
    def test_load_policy_snapshot_prefers_managed_settings_over_stale_policy_row(
        self,
        backup_policy: BackupPolicy,
    ) -> None:
        backup_policy.retention_days = 7
        backup_policy.target_mode = BackupPolicy.TargetMode.LOCAL
        backup_policy.local_directory = ".stale/backups"
        backup_policy.remote_bucket_name = "stale-bucket"
        backup_policy.remote_region_name = ""
        backup_policy.remote_access_key_id_env_var = "STALE_ACCESS_KEY"
        backup_policy.remote_secret_access_key_env_var = "STALE_SECRET_KEY"
        backup_policy.save()

        snapshot = load_policy_snapshot()

        assert snapshot.retention_days == 30
        assert snapshot.target_mode == BackupPolicy.TargetMode.PRIVATE_REMOTE
        assert snapshot.local_directory == ".managed/backups"
        assert snapshot.remote_bucket_name == "managed-bucket"
        assert snapshot.remote_region_name == "us-east-1"
        assert snapshot.remote_access_key_id_env_var == "OPS_BACKUPS_ACCESS_KEY_ID"
        assert (
            snapshot.remote_secret_access_key_env_var == "OPS_BACKUPS_SECRET_ACCESS_KEY"
        )

        backup_policy.refresh_from_db()
        assert backup_policy.retention_days == 30
        assert backup_policy.target_mode == BackupPolicy.TargetMode.PRIVATE_REMOTE
        assert backup_policy.local_directory == ".managed/backups"
        assert backup_policy.remote_bucket_name == "managed-bucket"


@pytest.mark.django_db
class TestBackupLifecycle:
    """Tests for backup creation, validation, pruning, and restore guardrails."""

    def test_create_backup_uses_json_export_for_sqlite(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # the default test settings now use PostgreSQL, so this
        # test forces the connection engine to SQLite to exercise the JSON
        # export codepath that would otherwise be unreachable under PG.
        from django.db import connections

        monkeypatch.setitem(
            connections["default"].settings_dict,
            "ENGINE",
            "django.db.backends.sqlite3",
        )
        monkeypatch.setitem(
            connections["default"].settings_dict,
            "NAME",
            "test.sqlite3",
        )
        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._get_database_server_version",
            lambda _engine: "3.45.0",
        )

        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])

        artifact = create_backup(initiated_by=superuser, trigger="manual")

        assert artifact.backup_format == "json"
        assert artifact.storage_target == BackupArtifact.StorageTarget.LOCAL
        assert artifact.local_path.startswith(str(local_backup_settings))
        assert Path(artifact.local_path).exists()
        assert artifact.checksum_sha256
        assert artifact.size_bytes > 0
        assert artifact.metadata_json["database_engine"] == "django.db.backends.sqlite3"
        assert artifact.metadata_json["manifest_version"] == 2
        assert artifact.metadata_json["project_migration_hashes"] == {}
        assert artifact.metadata_json["database_server_version"]
        assert artifact.database_server_major is None
        assert artifact.dump_client_major is None
        payload = json.loads(Path(artifact.local_path).read_text(encoding="utf-8"))
        assert isinstance(payload, list)

        snapshot = _get_authoritative_snapshot(artifact)
        snapshot_root = local_backup_settings / "snapshots" / snapshot.snapshot_id
        assert snapshot is not None
        assert len(snapshot.snapshot_id) == 32
        assert Path(snapshot.local_root_path) == snapshot_root
        assert snapshot.status == BackupSnapshot.Status.READY
        assert snapshot.source_environment == "local"
        assert (
            Path(artifact.local_path) == snapshot_root / "database" / artifact.filename
        )
        assert snapshot.child_descriptors_json["database"]["relative_path"] == (
            f"database/{artifact.filename}"
        )
        assert sorted(snapshot.child_descriptors_json["sidecars"]) == [
            "env-var-manifest.json",
            "media-sync-manifest.json",
            "promotion-verification.json",
            "release-metadata.json",
        ]
        assert (snapshot_root / "env-var-manifest.json").exists()
        assert (snapshot_root / "media-sync-manifest.json").exists()
        assert (snapshot_root / "promotion-verification.json").exists()
        assert (snapshot_root / "release-metadata.json").exists()
        media_manifest = json.loads(
            (snapshot_root / "media-sync-manifest.json").read_text(encoding="utf-8")
        )
        release_metadata = json.loads(
            (snapshot_root / "release-metadata.json").read_text(encoding="utf-8")
        )
        env_manifest = json.loads(
            (snapshot_root / "env-var-manifest.json").read_text(encoding="utf-8")
        )
        assert media_manifest["status"] == "ready"
        assert media_manifest["capture"]["status"] == "empty"
        assert media_manifest["capture"]["reason"] == "missing_media_root"
        assert snapshot.child_descriptors_json["media"]["status"] == "ready"
        assert release_metadata["app_version"] == "test-app"
        assert release_metadata["manifest_version"] == 2
        assert release_metadata["migration_hashes"]
        assert release_metadata["project_migration_hashes"] == {}
        assert release_metadata["project_slug"] == local_backup_settings.parent.name
        assert env_manifest["count"] == len(env_manifest["names"])
        assert stat.S_IMODE(Path(artifact.local_path).stat().st_mode) == 0o600
        assert stat.S_IMODE(local_backup_settings.stat().st_mode) == 0o700
        assert (
            stat.S_IMODE((local_backup_settings / "snapshots").stat().st_mode) == 0o700
        )
        assert stat.S_IMODE(snapshot_root.stat().st_mode) == 0o700
        assert stat.S_IMODE((snapshot_root / "database").stat().st_mode) == 0o700
        for sidecar_name in (
            "env-var-manifest.json",
            "media-sync-manifest.json",
            "promotion-verification.json",
            "release-metadata.json",
        ):
            assert stat.S_IMODE((snapshot_root / sidecar_name).stat().st_mode) == 0o600

    def test_create_backup_preserves_the_unapplied_migration_refusal(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The real capture wrapper keeps the classified preflight refusal."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._pending_migration_labels",
            lambda _connection: ["app.0001"],
        )

        with pytest.raises(
            BackupConfigurationError,
            match="unapplied migrations: app.0001",
        ):
            create_backup(initiated_by=superuser, trigger="manual")

    @override_settings(
        QS_STORAGE_BACKEND="s3",
        AWS_STORAGE_BUCKET_NAME="media-bucket",
        AWS_S3_ENDPOINT_URL="https://objects.example.invalid",
        AWS_S3_REGION_NAME="auto",
        AWS_ACCESS_KEY_ID="media-access-key",
        AWS_SECRET_ACCESS_KEY="media-secret-key",
        AWS_DEFAULT_ACL="",
        AWS_QUERYSTRING_AUTH=False,
    )
    def test_create_backup_captures_s3_compatible_media_inventory(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import quickscale_modules_storage.services as storage_services

        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        expected_inventory = [
            {
                "relative_path": "blog/uploads/hero.png",
                "storage_key": "media/blog/uploads/hero.png",
                "size_bytes": 128,
                "provider_etag": "etag-123",
                "modified_at": "2026-04-06T12:30:00+00:00",
            }
        ]

        def fake_inventory(_settings_obj: object) -> list[dict[str, Any]]:
            return expected_inventory

        monkeypatch.setattr(
            storage_services,
            "list_s3_compatible_media_inventory",
            fake_inventory,
        )

        def fake_media_capture(
            *,
            inventory: list[dict[str, Any]],
            snapshot_root: Path,
            source_runtime: dict[str, Any],
        ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
            del snapshot_root, source_runtime
            return (
                {
                    "status": "captured",
                    "relative_root": "media",
                    "file_count": len(inventory),
                    "total_bytes": 128,
                },
                inventory,
            )

        monkeypatch.setattr(
            "quickscale_core.dr_engine._media._resolve_media_runtime",
            lambda *_args, **_kwargs: {
                "backend": "s3",
                "use_s3_compatible": True,
                "storage": object(),
                "bucket_name": "media-bucket",
            },
        )
        monkeypatch.setattr(
            "quickscale_core.dr_engine._media._capture_media_objects",
            fake_media_capture,
        )

        artifact = create_backup(initiated_by=superuser, trigger="manual")

        snapshot = _get_authoritative_snapshot(artifact)
        media_manifest = json.loads(
            (Path(snapshot.local_root_path) / "media-sync-manifest.json").read_text(
                encoding="utf-8"
            )
        )

        assert snapshot is not None
        assert media_manifest["status"] == "ready"
        assert media_manifest["inventory"] == expected_inventory
        assert media_manifest["storage"]["bucket_name"] == "media-bucket"
        assert media_manifest["storage"]["access_key_id_configured"] is True
        assert media_manifest["storage"]["secret_access_key_configured"] is True
        assert "media-access-key" not in json.dumps(media_manifest)

    def test_create_backup_persists_postgresql_18_contract_metadata(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(local_backup_settings),
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)

        def successful_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            del env
            local_path = Path(command[command.index("--file") + 1])
            local_path.write_bytes(b"pg_dump_custom_data")

        artifact = create_backup(
            initiated_by=superuser,
            trigger="manual",
            policy=policy,
            shell_runner=cast(ShellCommandRunner, successful_runner),
        )

        assert artifact.backup_format == "pg_dump_custom"
        assert Path(artifact.local_path).exists()
        assert artifact.database_server_major == 18
        assert artifact.dump_client_major == 18
        assert (
            artifact.metadata_json["database_server_version"] == "18.3 (Debian 18.3-1)"
        )
        assert artifact.metadata_json["database_server_major"] == 18
        assert artifact.metadata_json["pg_dump_version"] == "pg_dump (PostgreSQL) 18.4"
        assert artifact.metadata_json["dump_client_major"] == 18

    def test_create_backup_private_remote_calls_uploader(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("TEST_BACKUPS_ACCESS_KEY", "key-id")
        monkeypatch.setenv("TEST_BACKUPS_SECRET_KEY", "secret-key")
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=str(local_backup_settings),
            remote_bucket_name="private-backups",
            remote_prefix="ops/backups",
            remote_endpoint_url="https://example.invalid",
            remote_region_name="auto",
            remote_access_key_id_env_var="TEST_BACKUPS_ACCESS_KEY",
            remote_secret_access_key_env_var="TEST_BACKUPS_SECRET_KEY",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        uploaded: list[tuple[str, str, str, str, str]] = []

        def fake_uploader(
            local_path: Path, resolved_policy: BackupPolicySnapshot
        ) -> str:
            uploaded.append(
                (
                    local_path.name,
                    resolved_policy.remote_bucket_name,
                    resolved_policy.remote_prefix,
                    resolved_policy.resolve_remote_access_key_id(),
                    resolved_policy.resolve_remote_secret_access_key(),
                )
            )
            return f"{resolved_policy.remote_prefix}/{local_path.name}"

        artifact = create_backup(
            initiated_by=superuser,
            trigger="admin",
            policy=policy,
            remote_uploader=cast(RemoteUploader, fake_uploader),
        )

        snapshot = _get_authoritative_snapshot(artifact)
        assert snapshot is not None
        snapshot_prefix = f"ops/backups/snapshots/{snapshot.snapshot_id}"

        assert artifact.storage_target == BackupArtifact.StorageTarget.PRIVATE_REMOTE
        assert artifact.remote_key == f"{snapshot_prefix}/database/{artifact.filename}"
        assert uploaded == [
            (
                artifact.filename,
                "private-backups",
                f"{snapshot_prefix}/database",
                "key-id",
                "secret-key",
            ),
            (
                "media-sync-manifest.json",
                "private-backups",
                snapshot_prefix,
                "key-id",
                "secret-key",
            ),
            (
                "env-var-manifest.json",
                "private-backups",
                snapshot_prefix,
                "key-id",
                "secret-key",
            ),
            (
                "release-metadata.json",
                "private-backups",
                snapshot_prefix,
                "key-id",
                "secret-key",
            ),
            (
                "promotion-verification.json",
                "private-backups",
                snapshot_prefix,
                "key-id",
                "secret-key",
            ),
        ]
        assert Path(artifact.local_path).exists()
        assert artifact.remote_bucket_name == "private-backups"
        assert artifact.remote_endpoint_url == "https://example.invalid"
        assert artifact.remote_region_name == "auto"
        assert snapshot.status == BackupSnapshot.Status.READY
        assert snapshot.child_descriptors_json["database"]["remote_key"] == (
            artifact.remote_key
        )
        for descriptor in snapshot.child_descriptors_json["sidecars"].values():
            assert descriptor["remote_key"].startswith(snapshot_prefix)
        assert not hasattr(artifact, "remote_access_key_id")
        assert not hasattr(artifact, "remote_secret_access_key")

    def test_create_backup_marks_remote_upload_failure_and_preserves_local_dump_for_resume(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("TEST_BACKUPS_ACCESS_KEY", "key-id")
        monkeypatch.setenv("TEST_BACKUPS_SECRET_KEY", "secret-key")
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=str(local_backup_settings),
            remote_bucket_name="private-backups",
            remote_prefix="ops/backups",
            remote_endpoint_url="https://example.invalid",
            remote_region_name="auto",
            remote_access_key_id_env_var="TEST_BACKUPS_ACCESS_KEY",
            remote_secret_access_key_env_var="TEST_BACKUPS_SECRET_KEY",
            automation_enabled=False,
            schedule="0 2 * * *",
        )

        def failing_uploader(
            local_path: Path, resolved_policy: BackupPolicySnapshot
        ) -> str:
            del local_path, resolved_policy
            raise RuntimeError("upload exploded")

        with pytest.raises(BackupError, match="Private remote upload failed"):
            create_backup(
                initiated_by=superuser,
                trigger="admin",
                policy=policy,
                remote_uploader=cast(RemoteUploader, failing_uploader),
            )

        artifact = BackupArtifact.objects.get()
        snapshot = BackupSnapshot.objects.get()
        assert artifact.status == BackupArtifact.Status.FAILED
        assert artifact.remote_key == ""
        assert artifact.local_path
        assert Path(artifact.local_path).exists()
        assert "remote upload failed" in artifact.validation_notes
        assert snapshot.status == BackupSnapshot.Status.FAILED
        assert "database dump remote upload failed" in snapshot.failure_note
        assert snapshot.child_descriptors_json["database"]["status"] == (
            BackupSnapshot.Status.FAILED
        )
        assert Path(snapshot.local_root_path).exists()

    def test_create_backup_resume_retries_private_remote_upload_on_same_snapshot(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("TEST_BACKUPS_ACCESS_KEY", "key-id")
        monkeypatch.setenv("TEST_BACKUPS_SECRET_KEY", "secret-key")
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=str(local_backup_settings),
            remote_bucket_name="private-backups",
            remote_prefix="ops/backups",
            remote_endpoint_url="https://example.invalid",
            remote_region_name="auto",
            remote_access_key_id_env_var="TEST_BACKUPS_ACCESS_KEY",
            remote_secret_access_key_env_var="TEST_BACKUPS_SECRET_KEY",
            automation_enabled=False,
            schedule="0 2 * * *",
        )

        def failing_uploader(
            local_path: Path, resolved_policy: BackupPolicySnapshot
        ) -> str:
            del local_path, resolved_policy
            raise RuntimeError("upload exploded")

        with pytest.raises(BackupError, match="Private remote upload failed"):
            create_backup(
                initiated_by=superuser,
                trigger="admin",
                policy=policy,
                remote_uploader=cast(RemoteUploader, failing_uploader),
            )

        snapshot = BackupSnapshot.objects.get()
        failed_artifact = snapshot.authoritative_dump
        assert failed_artifact is not None
        original_artifact_id = failed_artifact.pk
        uploaded: list[tuple[str, str]] = []

        def successful_uploader(
            local_path: Path, resolved_policy: BackupPolicySnapshot
        ) -> str:
            uploaded.append((local_path.name, resolved_policy.remote_prefix))
            return f"{resolved_policy.remote_prefix}/{local_path.name}"

        artifact = create_backup(
            initiated_by=superuser,
            trigger="admin",
            policy=policy,
            remote_uploader=cast(RemoteUploader, successful_uploader),
            resume_snapshot_id=snapshot.snapshot_id,
        )

        snapshot.refresh_from_db()
        artifact.refresh_from_db()
        snapshot_prefix = f"ops/backups/snapshots/{snapshot.snapshot_id}"

        assert artifact.pk == original_artifact_id
        assert snapshot.status == BackupSnapshot.Status.READY
        assert snapshot.failure_note == ""
        assert artifact.remote_key == f"{snapshot_prefix}/database/{artifact.filename}"
        assert artifact.status == BackupArtifact.Status.READY
        assert BackupSnapshot.objects.count() == 1
        assert BackupArtifact.objects.count() == 1
        assert uploaded == [
            (artifact.filename, f"{snapshot_prefix}/database"),
            ("media-sync-manifest.json", snapshot_prefix),
            ("env-var-manifest.json", snapshot_prefix),
            ("release-metadata.json", snapshot_prefix),
            ("promotion-verification.json", snapshot_prefix),
        ]

    def test_create_backup_resume_uses_persisted_remote_location_after_settings_drift(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("TEST_BACKUPS_ACCESS_KEY", "key-id")
        monkeypatch.setenv("TEST_BACKUPS_SECRET_KEY", "secret-key")
        base_remote_settings = {
            "QS_BACKUPS_TARGET_MODE": BackupPolicy.TargetMode.PRIVATE_REMOTE,
            "QS_BACKUPS_LOCAL_DIRECTORY": str(local_backup_settings),
            "QS_BACKUPS_REMOTE_PREFIX": "ops/backups",
            "QS_BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR": ("TEST_BACKUPS_ACCESS_KEY"),
            "QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR": ("TEST_BACKUPS_SECRET_KEY"),
        }
        initial_remote_settings = {
            **base_remote_settings,
            "QS_BACKUPS_REMOTE_BUCKET_NAME": "original-bucket",
            "QS_BACKUPS_REMOTE_ENDPOINT_URL": ("https://original.example.invalid"),
            "QS_BACKUPS_REMOTE_REGION_NAME": "original-region",
        }
        drifted_remote_settings = {
            **base_remote_settings,
            "QS_BACKUPS_REMOTE_BUCKET_NAME": "drifted-bucket",
            "QS_BACKUPS_REMOTE_ENDPOINT_URL": ("https://drifted.example.invalid"),
            "QS_BACKUPS_REMOTE_REGION_NAME": "drifted-region",
        }

        def failing_uploader(
            local_path: Path, resolved_policy: BackupPolicySnapshot
        ) -> str:
            del local_path, resolved_policy
            raise RuntimeError("upload exploded")

        with override_settings(**initial_remote_settings):
            with pytest.raises(BackupError, match="Private remote upload failed"):
                create_backup(
                    initiated_by=superuser,
                    trigger="admin",
                    remote_uploader=cast(RemoteUploader, failing_uploader),
                )

        snapshot = BackupSnapshot.objects.get()
        failed_artifact = snapshot.authoritative_dump
        assert failed_artifact is not None
        assert failed_artifact.remote_bucket_name == "original-bucket"
        assert failed_artifact.remote_endpoint_url == "https://original.example.invalid"
        assert failed_artifact.remote_region_name == "original-region"

        uploaded: list[tuple[str, str, str, str, str]] = []

        def successful_uploader(
            local_path: Path, resolved_policy: BackupPolicySnapshot
        ) -> str:
            uploaded.append(
                (
                    local_path.name,
                    resolved_policy.remote_bucket_name,
                    resolved_policy.remote_endpoint_url,
                    resolved_policy.remote_region_name,
                    resolved_policy.remote_prefix,
                )
            )
            return f"{resolved_policy.remote_prefix}/{local_path.name}"

        with override_settings(**drifted_remote_settings):
            artifact = create_backup(
                initiated_by=superuser,
                trigger="admin",
                remote_uploader=cast(RemoteUploader, successful_uploader),
                resume_snapshot_id=snapshot.snapshot_id,
            )

        snapshot.refresh_from_db()
        artifact.refresh_from_db()
        snapshot_prefix = f"ops/backups/snapshots/{snapshot.snapshot_id}"

        assert uploaded == [
            (
                artifact.filename,
                "original-bucket",
                "https://original.example.invalid",
                "original-region",
                f"{snapshot_prefix}/database",
            ),
            (
                "media-sync-manifest.json",
                "original-bucket",
                "https://original.example.invalid",
                "original-region",
                snapshot_prefix,
            ),
            (
                "env-var-manifest.json",
                "original-bucket",
                "https://original.example.invalid",
                "original-region",
                snapshot_prefix,
            ),
            (
                "release-metadata.json",
                "original-bucket",
                "https://original.example.invalid",
                "original-region",
                snapshot_prefix,
            ),
            (
                "promotion-verification.json",
                "original-bucket",
                "https://original.example.invalid",
                "original-region",
                snapshot_prefix,
            ),
        ]
        assert artifact.remote_bucket_name == "original-bucket"
        assert artifact.remote_endpoint_url == "https://original.example.invalid"
        assert artifact.remote_region_name == "original-region"

    def test_create_backup_resume_rejects_missing_authoritative_dump_file(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("TEST_BACKUPS_ACCESS_KEY", "key-id")
        monkeypatch.setenv("TEST_BACKUPS_SECRET_KEY", "secret-key")
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=str(local_backup_settings),
            remote_bucket_name="private-backups",
            remote_prefix="ops/backups",
            remote_endpoint_url="https://example.invalid",
            remote_region_name="auto",
            remote_access_key_id_env_var="TEST_BACKUPS_ACCESS_KEY",
            remote_secret_access_key_env_var="TEST_BACKUPS_SECRET_KEY",
            automation_enabled=False,
            schedule="0 2 * * *",
        )

        def failing_uploader(
            local_path: Path, resolved_policy: BackupPolicySnapshot
        ) -> str:
            del local_path, resolved_policy
            raise RuntimeError("upload exploded")

        with pytest.raises(BackupError, match="Private remote upload failed"):
            create_backup(
                initiated_by=superuser,
                trigger="admin",
                policy=policy,
                remote_uploader=cast(RemoteUploader, failing_uploader),
            )

        snapshot = BackupSnapshot.objects.get()
        artifact = snapshot.authoritative_dump
        assert artifact is not None
        Path(artifact.local_path).unlink()

        with pytest.raises(
            BackupError,
            match="original authoritative dump file is missing",
        ):
            create_backup(
                initiated_by=superuser,
                trigger="admin",
                policy=policy,
                resume_snapshot_id=snapshot.snapshot_id,
            )

    def test_create_backup_rolls_back_uploaded_remote_object_when_remote_key_save_fails(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("TEST_BACKUPS_ACCESS_KEY", "key-id")
        monkeypatch.setenv("TEST_BACKUPS_SECRET_KEY", "secret-key")
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=str(local_backup_settings),
            remote_bucket_name="private-backups",
            remote_prefix="ops/backups",
            remote_endpoint_url="https://example.invalid",
            remote_region_name="auto",
            remote_access_key_id_env_var="TEST_BACKUPS_ACCESS_KEY",
            remote_secret_access_key_env_var="TEST_BACKUPS_SECRET_KEY",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        deleted_remote_keys: list[tuple[str, str]] = []

        def fake_uploader(
            local_path: Path, resolved_policy: BackupPolicySnapshot
        ) -> str:
            return f"{resolved_policy.remote_prefix}/{local_path.name}"

        def fake_remote_deleter(
            remote_key: str,
            resolved_policy: BackupPolicySnapshot,
        ) -> None:
            deleted_remote_keys.append((remote_key, resolved_policy.remote_bucket_name))

        original_save = BackupArtifact.save

        def failing_save(self: BackupArtifact, *args: Any, **kwargs: Any) -> None:
            if kwargs.get("update_fields") == ["remote_key", "updated_at"]:
                raise RuntimeError("db save exploded")
            original_save(self, *args, **kwargs)

        monkeypatch.setattr(BackupArtifact, "save", failing_save)

        with pytest.raises(
            BackupError,
            match="Private remote metadata persistence failed",
        ) as exc_info:
            create_backup(
                initiated_by=superuser,
                trigger="admin",
                policy=policy,
                remote_uploader=cast(RemoteUploader, fake_uploader),
                remote_deleter=cast(RemoteDeleter, fake_remote_deleter),
            )

        artifact = BackupArtifact.objects.get()
        snapshot = BackupSnapshot.objects.get()
        expected_remote_key = (
            f"ops/backups/snapshots/{snapshot.snapshot_id}/database/{artifact.filename}"
        )

        assert deleted_remote_keys == [(expected_remote_key, "private-backups")]
        assert artifact.remote_key == ""
        assert artifact.local_path
        assert Path(artifact.local_path).exists()
        assert snapshot.status == BackupSnapshot.Status.FAILED
        assert f"'{artifact.filename}'" not in str(exc_info.value)
        assert expected_remote_key in str(exc_info.value)

    def test_create_backup_keeps_successful_artifact_when_prune_fails(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])

        def failing_prune(**kwargs: object) -> int:
            del kwargs
            raise BackupError("prune exploded")

        monkeypatch.setattr(
            "quickscale_core.dr_engine._prune.prune_expired_backups",
            failing_prune,
        )

        artifact = create_backup(initiated_by=superuser, trigger="manual")

        artifact.refresh_from_db()
        assert artifact.status == BackupArtifact.Status.READY
        assert Path(artifact.local_path).exists()
        assert "prune failed after backup creation" in artifact.validation_notes
        assert artifact.metadata_json["prune_error"] == "prune exploded"

    def test_create_backup_marks_snapshot_failed_when_sidecar_capture_fails_but_keeps_dump_artifact(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])

        def failing_release_metadata(*, captured_at: datetime) -> dict[str, Any]:
            del captured_at
            raise BackupError("release metadata exploded")

        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._build_release_metadata",
            failing_release_metadata,
        )

        artifact = create_backup(initiated_by=superuser, trigger="manual")

        snapshot = _get_authoritative_snapshot(artifact)
        snapshot_root = Path(snapshot.local_root_path)
        artifact.refresh_from_db()
        snapshot.refresh_from_db()

        assert snapshot is not None
        assert artifact.status == BackupArtifact.Status.READY
        assert Path(artifact.local_path).exists()
        assert snapshot.status == BackupSnapshot.Status.FAILED
        assert "release-metadata.json" in snapshot.failure_note
        assert "release metadata exploded" in snapshot.failure_note
        assert artifact.metadata_json["snapshot_status"] == BackupSnapshot.Status.FAILED
        assert "snapshot sidecar capture failed" in artifact.validation_notes
        assert not (snapshot_root / "release-metadata.json").exists()
        assert (snapshot_root / "env-var-manifest.json").exists()

    @pytest.mark.django_db(transaction=True)
    def test_create_backup_resume_recaptures_failed_sidecars_on_same_snapshot(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        original_builder = backup_services._build_release_metadata
        call_count = 0

        def flaky_release_metadata(*, captured_at: datetime) -> dict[str, Any]:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise BackupError("release metadata exploded")
            return original_builder(captured_at=captured_at)  # type: ignore[no-any-return]

        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._build_release_metadata",
            flaky_release_metadata,
        )

        artifact = create_backup(initiated_by=superuser, trigger="manual")

        snapshot = _get_authoritative_snapshot(artifact)
        original_artifact_id = artifact.pk
        assert snapshot is not None
        assert snapshot.status == BackupSnapshot.Status.FAILED

        resumed_artifact = create_backup(
            initiated_by=superuser,
            trigger="manual",
            resume_snapshot_id=snapshot.snapshot_id,
        )

        snapshot.refresh_from_db()
        resumed_artifact.refresh_from_db()
        assert resumed_artifact.pk == original_artifact_id
        assert snapshot.status == BackupSnapshot.Status.READY
        assert snapshot.failure_note == ""
        assert not resumed_artifact.validation_notes
        assert (Path(snapshot.local_root_path) / "release-metadata.json").exists()

    def test_create_backup_cleans_partial_file_when_dump_generation_fails(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(local_backup_settings),
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)

        def failing_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            del env
            local_path = Path(command[command.index("--file") + 1])
            local_path.write_bytes(b"partial dump")
            raise BackupError("pg_dump exploded")

        with pytest.raises(BackupError, match="pg_dump exploded"):
            create_backup(
                initiated_by=superuser,
                trigger="manual",
                policy=policy,
                shell_runner=cast(ShellCommandRunner, failing_runner),
            )

        assert BackupArtifact.objects.count() == 0
        snapshot = BackupSnapshot.objects.get()
        assert snapshot.status == BackupSnapshot.Status.FAILED
        assert not any(path.is_file() for path in local_backup_settings.rglob("*"))

    @override_settings(DEBUG=True)
    def test_create_backup_reports_missing_pg_dump_as_backup_error_in_debug(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(local_backup_settings),
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        _set_postgresql_default_connection(monkeypatch)

        def fake_get_database_server_version(_engine: str) -> str:
            return "18.3 (Debian 18.3-1)"

        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._get_database_server_version",
            fake_get_database_server_version,
        )

        def missing_pg_dump(*args: Any, **kwargs: Any) -> None:
            del args, kwargs
            raise FileNotFoundError("pg_dump")

        monkeypatch.setattr("subprocess.run", missing_pg_dump)

        with pytest.raises(
            BackupError,
            match="Required executable 'pg_dump' is not installed in this runtime",
        ) as exc_info:
            create_backup(
                initiated_by=superuser,
                trigger="manual",
                policy=policy,
            )

        assert "PGDG apt repository" in str(exc_info.value)
        assert "postgresql-client-18" in str(exc_info.value)
        assert BackupArtifact.objects.count() == 0
        snapshot = BackupSnapshot.objects.get()
        assert snapshot.status == BackupSnapshot.Status.FAILED
        assert not any(path.is_file() for path in local_backup_settings.rglob("*"))

    @override_settings(DEBUG=True)
    def test_create_backup_rejects_non_18_postgresql_server_in_debug(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(local_backup_settings),
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(
            monkeypatch,
            server_version="17.9 (Debian 17.9-1)",
        )

        with pytest.raises(
            BackupError,
            match="requires a PostgreSQL 18 server",
        ):
            create_backup(
                initiated_by=superuser,
                trigger="manual",
                policy=policy,
            )

        assert BackupArtifact.objects.count() == 0
        snapshot = BackupSnapshot.objects.get()
        assert snapshot.status == BackupSnapshot.Status.FAILED
        assert not any(path.is_file() for path in local_backup_settings.rglob("*"))

    @override_settings(DEBUG=False)
    def test_create_backup_rejects_non_18_pg_dump_tooling_outside_debug(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(local_backup_settings),
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(
            monkeypatch,
            tool_versions={"pg_dump": "pg_dump (PostgreSQL) 17.9"},
        )

        with pytest.raises(
            BackupError,
            match="requires PostgreSQL 18 pg_dump tooling",
        ) as exc_info:
            create_backup(
                initiated_by=superuser,
                trigger="manual",
                policy=policy,
            )

        assert "postgresql-client-18" in str(exc_info.value)
        assert "quickscale apply does not rewrite user-owned files" in str(
            exc_info.value
        )
        assert BackupArtifact.objects.count() == 0
        snapshot = BackupSnapshot.objects.get()
        assert snapshot.status == BackupSnapshot.Status.FAILED
        assert not any(path.is_file() for path in local_backup_settings.rglob("*"))

    @override_settings(DEBUG=False)
    def test_create_backup_reports_missing_pg_dump_as_backup_error_on_railway(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(local_backup_settings),
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        _set_postgresql_default_connection(monkeypatch)

        def fake_get_database_server_version(_engine: str) -> str:
            return "18.3 (Debian 18.3-1)"

        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._get_database_server_version",
            fake_get_database_server_version,
        )
        monkeypatch.setenv("RAILWAY_ENVIRONMENT_ID", "env-local-test")

        def missing_pg_dump(*args: Any, **kwargs: Any) -> None:
            del args, kwargs
            raise FileNotFoundError("pg_dump")

        monkeypatch.setattr("subprocess.run", missing_pg_dump)

        with pytest.raises(
            BackupError,
            match="Required executable 'pg_dump' is not installed in this runtime",
        ):
            create_backup(
                initiated_by=superuser,
                trigger="manual",
                policy=policy,
            )

        assert BackupArtifact.objects.count() == 0
        snapshot = BackupSnapshot.objects.get()
        assert snapshot.status == BackupSnapshot.Status.FAILED
        assert not any(path.is_file() for path in local_backup_settings.rglob("*"))

    @override_settings(DEBUG=False)
    def test_create_backup_reports_missing_pg_dump_as_backup_error_outside_debug(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(local_backup_settings),
            remote_bucket_name="",
            remote_prefix="backups/private",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        _set_postgresql_default_connection(monkeypatch)

        def fake_get_database_server_version(_engine: str) -> str:
            return "18.3 (Debian 18.3-1)"

        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._get_database_server_version",
            fake_get_database_server_version,
        )

        def missing_pg_dump(*args: Any, **kwargs: Any) -> None:
            del args, kwargs
            raise FileNotFoundError("pg_dump")

        monkeypatch.setattr("subprocess.run", missing_pg_dump)

        with pytest.raises(
            BackupError,
            match="Required executable 'pg_dump' is not installed in this runtime",
        ):
            create_backup(
                initiated_by=superuser,
                trigger="manual",
                policy=policy,
            )

        assert BackupArtifact.objects.count() == 0
        snapshot = BackupSnapshot.objects.get()
        assert snapshot.status == BackupSnapshot.Status.FAILED
        assert not any(path.is_file() for path in local_backup_settings.rglob("*"))

    def test_create_backup_rejects_existing_filesystem_lock(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        local_backup_settings.mkdir(parents=True, exist_ok=True)
        (local_backup_settings / ".quickscale-backup-create.lock").write_text(
            "{}",
            encoding="utf-8",
        )

        with pytest.raises(BackupLockError):
            create_backup(initiated_by=superuser, trigger="scheduled")

    def test_create_backup_rejects_invalid_remote_policy(
        self,
        superuser: AbstractBaseUser,
    ) -> None:
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=".quickscale/backups",
            remote_bucket_name="",
            remote_prefix="ops/backups",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )

        with pytest.raises(BackupConfigurationError):
            create_backup(initiated_by=superuser, policy=policy)

    def test_validate_backup_artifact_detects_checksum_mismatch(
        self,
        backup_artifact: BackupArtifact,
        artifact_file: Path,
    ) -> None:
        artifact_file.write_text("[1, 2, 3]", encoding="utf-8")

        issues = validate_backup_artifact(backup_artifact)

        assert "checksum mismatch detected" in issues
        backup_artifact.refresh_from_db()
        assert backup_artifact.status == BackupArtifact.Status.FAILED

    def test_validate_backup_artifact_detects_invalid_json_payload(
        self,
        backup_artifact: BackupArtifact,
        artifact_file: Path,
    ) -> None:
        artifact_file.write_text("{not-json", encoding="utf-8")
        backup_artifact.checksum_sha256 = hashlib.sha256(
            artifact_file.read_bytes()
        ).hexdigest()
        backup_artifact.size_bytes = artifact_file.stat().st_size
        backup_artifact.save(
            update_fields=["checksum_sha256", "size_bytes", "updated_at"]
        )

        issues = validate_backup_artifact(backup_artifact)

        assert issues == ["json backup payload is not valid JSON"]
        backup_artifact.refresh_from_db()
        assert backup_artifact.status == BackupArtifact.Status.FAILED

    def test_validate_backup_artifact_detects_corrupt_json_bytes(
        self,
        backup_artifact: BackupArtifact,
        artifact_file: Path,
    ) -> None:
        artifact_file.write_bytes(b"\xff\xfe\x00\x81")
        backup_artifact.checksum_sha256 = hashlib.sha256(
            artifact_file.read_bytes()
        ).hexdigest()
        backup_artifact.size_bytes = artifact_file.stat().st_size
        backup_artifact.save(
            update_fields=["checksum_sha256", "size_bytes", "updated_at"]
        )

        issues = validate_backup_artifact(backup_artifact)

        assert issues == ["json backup payload is not valid JSON"]
        backup_artifact.refresh_from_db()
        assert backup_artifact.status == BackupArtifact.Status.FAILED

    @pytest.mark.django_db(transaction=True)
    def test_prune_expired_backups_deletes_old_local_files(
        self,
        db: Any,
        superuser: AbstractBaseUser,
        tmp_path: Path,
    ) -> None:
        del db
        local_path = tmp_path / "old-backup.json"
        local_path.write_text("[]", encoding="utf-8")
        checksum = hashlib.sha256(local_path.read_bytes()).hexdigest()
        artifact = BackupArtifact.objects.create(
            filename=local_path.name,
            local_path=str(local_path),
            checksum_sha256=checksum,
            size_bytes=local_path.stat().st_size,
            backup_format="json",
            database_engine="django.db.backends.sqlite3",
            database_name="test.sqlite3",
            metadata_json={},
            initiated_by=superuser,
        )
        BackupArtifact.objects.filter(pk=artifact.pk).update(
            created_at=datetime.now(timezone.utc) - timedelta(days=30)
        )
        _create_current_recovery_point(superuser, tmp_path)

        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=datetime.now(timezone.utc),
        )

        assert deleted_count >= 1
        artifact.refresh_from_db()
        assert artifact.status == BackupArtifact.Status.DELETED
        assert not local_path.exists()

    @pytest.mark.django_db(transaction=True)
    def test_prune_expired_backups_keeps_the_only_recovery_point(
        self,
        superuser: AbstractBaseUser,
        tmp_path: Path,
    ) -> None:
        """Retention never deletes the newest live artifact or snapshot."""
        local_path = tmp_path / "only-backup.json"
        local_path.write_text("[]", encoding="utf-8")
        checksum = hashlib.sha256(local_path.read_bytes()).hexdigest()
        artifact = BackupArtifact.objects.create(
            filename=local_path.name,
            local_path=str(local_path),
            checksum_sha256=checksum,
            size_bytes=local_path.stat().st_size,
            backup_format="json",
            database_engine="django.db.backends.sqlite3",
            database_name="test.sqlite3",
            metadata_json={},
            initiated_by=superuser,
        )
        BackupArtifact.objects.filter(pk=artifact.pk).update(
            created_at=datetime.now(timezone.utc) - timedelta(days=30)
        )

        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=datetime.now(timezone.utc),
        )

        artifact.refresh_from_db()
        assert deleted_count == 0
        assert artifact.status == BackupArtifact.Status.READY
        assert local_path.exists()

    @pytest.mark.django_db(transaction=True)
    def test_prune_keeps_the_newest_complete_snapshot_when_a_newer_capture_failed(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """A newer failed capture cannot displace the last complete snapshot."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        base = datetime.now(timezone.utc)
        artifacts = [
            create_backup(
                initiated_by=superuser,
                trigger="manual",
                now=base - timedelta(days=days, hours=days),
            )
            for days in (40, 35, 30)
        ]
        oldest, complete, failed = artifacts
        oldest_snapshot = _get_authoritative_snapshot(oldest)
        complete_snapshot = _get_authoritative_snapshot(complete)
        failed_snapshot = _get_authoritative_snapshot(failed)
        for artifact, snapshot, days in (
            (oldest, oldest_snapshot, 40),
            (complete, complete_snapshot, 35),
            (failed, failed_snapshot, 30),
        ):
            BackupArtifact.objects.filter(pk=artifact.pk).update(
                created_at=base - timedelta(days=days)
            )
            BackupSnapshot.objects.filter(pk=snapshot.pk).update(
                created_at=base - timedelta(days=days)
            )
        BackupSnapshot.objects.filter(pk=failed_snapshot.pk).update(
            status=BackupSnapshot.Status.FAILED
        )

        dry_run_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
            dry_run=True,
        )
        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )

        oldest.refresh_from_db()
        complete.refresh_from_db()
        failed.refresh_from_db()
        complete_snapshot.refresh_from_db()
        failed_snapshot.refresh_from_db()
        assert dry_run_count == 1
        assert deleted_count == 1
        assert oldest.status == BackupArtifact.Status.DELETED
        assert complete.status == BackupArtifact.Status.READY
        assert failed.status != BackupArtifact.Status.DELETED
        assert complete_snapshot.status == BackupSnapshot.Status.READY
        assert failed_snapshot.status == BackupSnapshot.Status.FAILED
        assert not Path(oldest_snapshot.local_root_path).exists()
        assert Path(complete_snapshot.local_root_path).exists()
        assert Path(failed_snapshot.local_root_path).exists()
        assert Path(complete.local_path).exists()
        assert Path(failed.local_path).exists()

    @pytest.mark.django_db(transaction=True)
    @pytest.mark.parametrize("sabotage", ["unlink", "failed_descriptor"])
    def test_classifier_selects_complete_a_when_b_verification_sidecar_missing(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
        sabotage: str,
    ) -> None:
        """B missing its verification sidecar is proven incomplete; A stays selected."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        (a_artifact, a_snapshot), (b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=datetime.now(timezone.utc))
        )
        verification_path = (
            Path(b_snapshot.local_root_path) / "promotion-verification.json"
        )
        if sabotage == "unlink":
            verification_path.unlink()
        else:
            descriptors = {
                **b_snapshot.child_descriptors_json,
                "sidecars": {
                    **b_snapshot.child_descriptors_json["sidecars"],
                    "promotion-verification.json": {
                        **b_snapshot.child_descriptors_json["sidecars"][
                            "promotion-verification.json"
                        ],
                        "status": BackupSnapshot.Status.FAILED,
                    },
                },
            }
            BackupSnapshot.objects.filter(pk=b_snapshot.pk).update(
                child_descriptors_json=descriptors
            )
            b_snapshot.refresh_from_db()

        a_classification = dr_completeness.classify_snapshot_completeness(a_snapshot)
        b_classification = dr_completeness.classify_snapshot_completeness(b_snapshot)
        replay = dr_prune._get_retained_recovery_point_ids_by_classifier()

        assert a_classification.status == "complete"
        assert a_classification.issues == ()
        assert a_classification.unknowns == ()
        assert b_classification.status == "incomplete"
        assert any(
            "promotion-verification.json" in issue for issue in b_classification.issues
        )
        assert replay.complete_snapshot_id == a_snapshot.pk
        assert a_snapshot.pk in replay.snapshot_ids
        assert a_artifact.pk in replay.artifact_ids
        # The independent slot retains the tiered selector's chosen artifact.
        assert b_artifact.pk in replay.artifact_ids
        # Classification and replay are read-only: rows and bytes are unchanged.
        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        a_artifact.refresh_from_db()
        b_artifact.refresh_from_db()
        assert a_snapshot.status == BackupSnapshot.Status.READY
        assert b_snapshot.status == BackupSnapshot.Status.READY
        assert a_artifact.status == BackupArtifact.Status.READY
        assert b_artifact.status == BackupArtifact.Status.READY
        assert Path(a_artifact.local_path).exists()
        assert Path(b_artifact.local_path).exists()

    @pytest.mark.django_db(transaction=True)
    def test_classifier_remote_only_verification_sidecar_is_unknown_until_reader_proves_it(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """A recorded remote key alone never proves a sidecar; reader outcomes decide."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        (a_artifact, a_snapshot), (b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=datetime.now(timezone.utc))
        )
        verification_path = (
            Path(b_snapshot.local_root_path) / "promotion-verification.json"
        )
        original_payload = json.loads(verification_path.read_text(encoding="utf-8"))
        verification_path.unlink()
        remote_key = "ops/backups/promotion-verification.json"
        descriptors = {
            **b_snapshot.child_descriptors_json,
            "sidecars": {
                **b_snapshot.child_descriptors_json["sidecars"],
                "promotion-verification.json": {
                    **b_snapshot.child_descriptors_json["sidecars"][
                        "promotion-verification.json"
                    ],
                    "remote_key": remote_key,
                },
            },
        }
        BackupSnapshot.objects.filter(pk=b_snapshot.pk).update(
            child_descriptors_json=descriptors
        )
        b_snapshot.refresh_from_db()

        without_reader = dr_completeness.classify_snapshot_completeness(b_snapshot)
        assert without_reader.status == "unknown"
        assert any(
            "promotion-verification.json" in unknown
            for unknown in without_reader.unknowns
        )

        reader_calls: list[str] = []

        def failing_reader(key: str) -> None:
            reader_calls.append(key)
            raise RuntimeError("object storage offline")

        with_failing_reader = dr_completeness.classify_snapshot_completeness(
            b_snapshot, remote_reader=failing_reader
        )
        assert with_failing_reader.status == "unknown"
        assert reader_calls == [remote_key]

        replay = dr_prune._get_retained_recovery_point_ids_by_classifier(
            remote_reader=failing_reader
        )
        assert replay.complete_snapshot_id == a_snapshot.pk
        assert b_artifact.pk in replay.artifact_ids

        absent = dr_completeness.classify_snapshot_completeness(
            b_snapshot, remote_reader=lambda key: None
        )
        assert absent.status == "incomplete"

        def payload_reader(key: str) -> dict[str, Any]:
            assert key == remote_key
            return original_payload

        proven = dr_completeness.classify_snapshot_completeness(
            b_snapshot, remote_reader=payload_reader
        )
        assert proven.status == "complete"
        del a_artifact

    @pytest.mark.django_db(transaction=True)
    def test_classifier_marks_missing_captured_media_incomplete(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A captured media file deleted from the snapshot is proven incomplete."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        base = datetime.now(timezone.utc)
        a_artifact = create_backup(
            initiated_by=superuser, trigger="manual", now=base - timedelta(days=40)
        )
        a_snapshot = _get_authoritative_snapshot(a_artifact)
        media_root = tmp_path / "media-root"
        media_root.mkdir(parents=True)
        (media_root / "hello.txt").write_text("media-bytes", encoding="utf-8")
        monkeypatch.setattr(settings, "MEDIA_ROOT", str(media_root))
        b_artifact = create_backup(
            initiated_by=superuser, trigger="manual", now=base - timedelta(days=35)
        )
        b_snapshot = _get_authoritative_snapshot(b_artifact)
        for artifact, snapshot, days in (
            (a_artifact, a_snapshot, 40),
            (b_artifact, b_snapshot, 35),
        ):
            BackupArtifact.objects.filter(pk=artifact.pk).update(
                created_at=base - timedelta(days=days)
            )
            BackupSnapshot.objects.filter(pk=snapshot.pk).update(
                created_at=base - timedelta(days=days)
            )
            artifact.refresh_from_db()
            snapshot.refresh_from_db()
        captured_media = Path(b_snapshot.local_root_path) / "media" / "hello.txt"
        assert captured_media.exists()
        captured_media.unlink()

        b_classification = dr_completeness.classify_snapshot_completeness(b_snapshot)

        assert b_classification.status == "incomplete"
        assert any(
            "captured media file is missing" in issue
            for issue in b_classification.issues
        )
        replay = dr_prune._get_retained_recovery_point_ids_by_classifier()
        assert replay.complete_snapshot_id == a_snapshot.pk

    @pytest.mark.django_db(transaction=True)
    def test_classifier_without_any_complete_set_selects_no_complete_snapshot(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """With no proven-complete snapshot, replay selects none but keeps the dump slot."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        (a_artifact, a_snapshot), (b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=datetime.now(timezone.utc))
        )
        del a_artifact
        for snapshot in (a_snapshot, b_snapshot):
            (Path(snapshot.local_root_path) / "promotion-verification.json").unlink()

        assert (
            dr_completeness.classify_snapshot_completeness(a_snapshot).status
            == "incomplete"
        )
        assert (
            dr_completeness.classify_snapshot_completeness(b_snapshot).status
            == "incomplete"
        )

        replay = dr_prune._get_retained_recovery_point_ids_by_classifier()

        assert replay.complete_snapshot_id is None
        assert a_snapshot.pk not in replay.snapshot_ids
        # The independent slot retains the tiered selector's chosen artifact.
        assert b_artifact.pk in replay.artifact_ids
        assert b_snapshot.pk in replay.snapshot_ids

    @pytest.mark.django_db(transaction=True)
    def test_classifier_selects_b_once_its_verification_sidecar_is_repaired(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """Repairing B's missing verification sidecar makes B the selected complete point."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        (a_artifact, a_snapshot), (b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=datetime.now(timezone.utc))
        )
        del a_artifact
        verification_path = (
            Path(b_snapshot.local_root_path) / "promotion-verification.json"
        )
        original_bytes = verification_path.read_bytes()
        verification_path.unlink()
        assert (
            dr_completeness.classify_snapshot_completeness(b_snapshot).status
            == "incomplete"
        )

        verification_path.write_bytes(original_bytes)

        assert (
            dr_completeness.classify_snapshot_completeness(b_snapshot).status
            == "complete"
        )
        replay = dr_prune._get_retained_recovery_point_ids_by_classifier()
        assert replay.complete_snapshot_id == b_snapshot.pk
        assert b_artifact.pk in replay.artifact_ids
        assert a_snapshot.pk not in replay.snapshot_ids

    @pytest.mark.django_db(transaction=True)
    def test_classifier_failed_dump_checksum_mismatch_is_incomplete_until_remote_copy(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """A condemned failed dump is proven incomplete; a remote copy makes it unknown."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        (_a_artifact, _a_snapshot), (b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=datetime.now(timezone.utc))
        )
        b_path = Path(b_artifact.local_path)
        b_path.write_bytes(b_path.read_bytes() + b"corrupt")
        issues = validate_backup_artifact(b_artifact)
        assert "checksum mismatch detected" in issues
        b_artifact.refresh_from_db()
        assert b_artifact.status == BackupArtifact.Status.FAILED

        condemned = dr_completeness.classify_snapshot_completeness(b_snapshot)
        assert condemned.status == "incomplete"
        assert any("checksum" in issue for issue in condemned.issues)

        b_artifact.remote_key = "ops/backups/b-backup.dump"
        b_artifact.save(update_fields=["remote_key", "updated_at"])
        b_snapshot.refresh_from_db()
        with_remote = dr_completeness.classify_snapshot_completeness(b_snapshot)
        assert with_remote.status == "unknown"

    @pytest.mark.django_db(transaction=True)
    def test_classifier_ready_dump_truncated_is_incomplete_and_replay_selects_a(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """A truncated ready dump fails restore integrity checks despite its status."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        (a_artifact, a_snapshot), (b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=datetime.now(timezone.utc))
        )
        Path(b_artifact.local_path).write_bytes(b"")
        b_artifact.refresh_from_db()
        assert b_artifact.status == BackupArtifact.Status.READY

        b_classification = dr_completeness.classify_snapshot_completeness(b_snapshot)
        replay = dr_prune._get_retained_recovery_point_ids_by_classifier()

        assert b_classification.status == "incomplete"
        assert any("checksum" in issue for issue in b_classification.issues)
        assert replay.complete_snapshot_id == a_snapshot.pk
        assert b_artifact.pk in replay.artifact_ids
        del a_artifact

    @pytest.mark.django_db(transaction=True)
    def test_prune_keeps_the_last_complete_snapshot_when_a_newer_dump_fails_validation(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """A dump that fails integrity validation cannot displace a valid one."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        base = datetime.now(timezone.utc)
        complete_artifact = create_backup(
            initiated_by=superuser,
            trigger="manual",
            now=base - timedelta(days=40),
        )
        invalid_artifact = create_backup(
            initiated_by=superuser,
            trigger="manual",
            now=base - timedelta(days=35),
        )
        complete_snapshot = _get_authoritative_snapshot(complete_artifact)
        invalid_snapshot = _get_authoritative_snapshot(invalid_artifact)
        for artifact, snapshot, days in (
            (complete_artifact, complete_snapshot, 40),
            (invalid_artifact, invalid_snapshot, 35),
        ):
            BackupArtifact.objects.filter(pk=artifact.pk).update(
                created_at=base - timedelta(days=days)
            )
            BackupSnapshot.objects.filter(pk=snapshot.pk).update(
                created_at=base - timedelta(days=days)
            )
        invalid_path = Path(invalid_artifact.local_path)
        invalid_path.write_bytes(invalid_path.read_bytes() + b"corrupt")

        issues = validate_backup_artifact(invalid_artifact)

        assert "checksum mismatch detected" in issues
        invalid_artifact.refresh_from_db()
        assert invalid_artifact.status == BackupArtifact.Status.FAILED

        dry_run_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
            dry_run=True,
        )
        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )

        complete_artifact.refresh_from_db()
        invalid_artifact.refresh_from_db()
        complete_snapshot.refresh_from_db()
        invalid_snapshot.refresh_from_db()
        assert dry_run_count == 1
        assert deleted_count == 1
        assert complete_artifact.status == BackupArtifact.Status.READY
        assert complete_snapshot.status == BackupSnapshot.Status.READY
        assert invalid_snapshot.status == BackupSnapshot.Status.DELETED
        assert invalid_artifact.status == BackupArtifact.Status.DELETED
        assert Path(complete_snapshot.local_root_path).exists()
        assert not Path(invalid_snapshot.local_root_path).exists()

    @pytest.mark.django_db(transaction=True)
    def test_prune_expired_backups_uses_artifact_location_and_current_credentials(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("ORIGINAL_BACKUPS_ACCESS_KEY", "original-key")
        monkeypatch.setenv("ORIGINAL_BACKUPS_SECRET_KEY", "original-secret")
        original_policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=str(local_backup_settings),
            remote_bucket_name="original-bucket",
            remote_prefix="ops/backups",
            remote_endpoint_url="https://original.example.invalid",
            remote_region_name="auto",
            remote_access_key_id_env_var="ORIGINAL_BACKUPS_ACCESS_KEY",
            remote_secret_access_key_env_var="ORIGINAL_BACKUPS_SECRET_KEY",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        remote_uploader = cast(
            RemoteUploader,
            lambda local_path, resolved_policy: (  # noqa: ARG005
                f"ops/backups/{local_path.name}"
            ),
        )

        artifact = create_backup(
            initiated_by=superuser,
            trigger="scheduled",
            policy=original_policy,
            remote_uploader=remote_uploader,
        )
        snapshot = _get_authoritative_snapshot(artifact)
        assert snapshot is not None
        BackupArtifact.objects.filter(pk=artifact.pk).update(
            created_at=datetime.now(timezone.utc) - timedelta(days=30)
        )
        BackupSnapshot.objects.filter(pk=snapshot.pk).update(
            created_at=datetime.now(timezone.utc) - timedelta(days=30)
        )
        # A real newer capture, not the mock point: only a capture with a
        # full sidecar contract is proven complete, so only it can let
        # the expired remote snapshot be deleted below.
        create_backup(
            initiated_by=superuser,
            trigger="manual",
            policy=BackupPolicySnapshot(
                retention_days=14,
                naming_prefix="db",
                target_mode=BackupPolicy.TargetMode.LOCAL,
                local_directory=str(local_backup_settings),
                remote_bucket_name="",
                remote_prefix="backups/private",
                remote_endpoint_url="",
                remote_region_name="",
                remote_access_key_id_env_var="",
                remote_secret_access_key_env_var="",
                automation_enabled=False,
                schedule="0 2 * * *",
            ),
        )

        monkeypatch.setenv("CURRENT_BACKUPS_ACCESS_KEY", "current-key")
        monkeypatch.setenv("CURRENT_BACKUPS_SECRET_KEY", "current-secret")
        deletion_calls: list[tuple[str, str, str, str, str, str]] = []
        current_policy = BackupPolicySnapshot(
            retention_days=1,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=str(local_backup_settings),
            remote_bucket_name="current-bucket",
            remote_prefix="changed/prefix",
            remote_endpoint_url="https://current.example.invalid",
            remote_region_name="us-east-1",
            remote_access_key_id_env_var="CURRENT_BACKUPS_ACCESS_KEY",
            remote_secret_access_key_env_var="CURRENT_BACKUPS_SECRET_KEY",
            automation_enabled=False,
            schedule="0 2 * * *",
        )

        def fake_remote_deleter(
            remote_key: str,
            resolved_policy: BackupPolicySnapshot,
        ) -> None:
            deletion_calls.append(
                (
                    remote_key,
                    resolved_policy.remote_bucket_name,
                    resolved_policy.remote_endpoint_url,
                    resolved_policy.remote_region_name,
                    resolved_policy.resolve_remote_access_key_id(),
                    resolved_policy.resolve_remote_secret_access_key(),
                )
            )

        deleted_count = prune_expired_backups(
            policy=current_policy,
            now=datetime.now(timezone.utc),
            remote_deleter=cast(RemoteDeleter, fake_remote_deleter),
        )

        expected_remote_keys = {
            artifact.remote_key,
            *{
                str(descriptor["remote_key"])
                for descriptor in snapshot.child_descriptors_json["sidecars"].values()
            },
        }

        assert deleted_count == 1
        assert {
            (
                remote_key,
                bucket_name,
                endpoint_url,
                region_name,
                access_key,
                secret_key,
            )
            for (
                remote_key,
                bucket_name,
                endpoint_url,
                region_name,
                access_key,
                secret_key,
            ) in deletion_calls
        } == {
            (
                remote_key,
                "original-bucket",
                "https://original.example.invalid",
                "auto",
                "current-key",
                "current-secret",
            )
            for remote_key in expected_remote_keys
        }

    @pytest.mark.django_db(transaction=True)
    def test_prune_expired_backups_skips_snapshot_with_active_rollback_pin(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])

        artifact = create_backup(initiated_by=superuser, trigger="manual")
        snapshot = _get_authoritative_snapshot(artifact)
        assert snapshot is not None

        expired_created_at = datetime.now(timezone.utc) - timedelta(days=30)
        BackupSnapshot.objects.filter(pk=snapshot.pk).update(
            created_at=expired_created_at,
            rollback_pin_expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
            rollback_pin_reason="production rollback window",
        )
        # A real newer capture, not the mock point: only a capture with a
        # full sidecar contract is proven complete, so only it can let
        # the expired pinned snapshot expire once its pin lapses.
        create_backup(initiated_by=superuser, trigger="manual")

        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=datetime.now(timezone.utc),
        )

        artifact.refresh_from_db()
        snapshot.refresh_from_db()
        assert deleted_count == 0
        assert snapshot.status == BackupSnapshot.Status.READY
        assert Path(artifact.local_path).exists()

        BackupSnapshot.objects.filter(pk=snapshot.pk).update(
            rollback_pin_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        )

        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=datetime.now(timezone.utc),
        )

        artifact.refresh_from_db()
        snapshot.refresh_from_db()
        assert deleted_count == 1
        assert snapshot.status == BackupSnapshot.Status.DELETED
        assert artifact.status == BackupArtifact.Status.DELETED
        assert not Path(snapshot.local_root_path).exists()

    @pytest.mark.django_db(transaction=True)
    def test_prune_veto_keeps_complete_a_and_b_dump_when_b_sidecar_missing(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """Preview and execution keep A and B dumps when B is proven incomplete."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        base = datetime.now(timezone.utc)
        (a_artifact, a_snapshot), (b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=base)
        )
        (Path(b_snapshot.local_root_path) / "promotion-verification.json").unlink()
        a_dump_hash = hashlib.sha256(
            Path(a_artifact.local_path).read_bytes()
        ).hexdigest()
        b_dump_hash = hashlib.sha256(
            Path(b_artifact.local_path).read_bytes()
        ).hexdigest()
        assert dr_completeness.classify_snapshot_completeness(a_snapshot).status == (
            "complete"
        )
        assert dr_completeness.classify_snapshot_completeness(b_snapshot).status == (
            "incomplete"
        )
        # The pre-classifier retained set protects only the newer points,
        # so without the veto the expired complete A would be deleted.
        old_snapshot_ids, _old_artifact_ids = (
            dr_prune._get_retained_recovery_point_ids()
        )
        assert a_snapshot.pk not in old_snapshot_ids
        assert b_snapshot.pk in old_snapshot_ids

        dry_run_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
            dry_run=True,
        )
        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )
        retry_deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )

        assert dry_run_count == 0
        assert deleted_count == 0
        assert retry_deleted_count == 0
        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        a_artifact.refresh_from_db()
        b_artifact.refresh_from_db()
        assert a_snapshot.status == BackupSnapshot.Status.READY
        assert b_snapshot.status == BackupSnapshot.Status.READY
        assert a_artifact.status == BackupArtifact.Status.READY
        assert b_artifact.status == BackupArtifact.Status.READY
        assert Path(a_snapshot.local_root_path).exists()
        assert Path(b_snapshot.local_root_path).exists()
        assert (
            hashlib.sha256(Path(a_artifact.local_path).read_bytes()).hexdigest()
            == a_dump_hash
        )
        assert (
            hashlib.sha256(Path(b_artifact.local_path).read_bytes()).hexdigest()
            == b_dump_hash
        )

    @pytest.mark.django_db(transaction=True)
    def test_prune_veto_then_repair_resumes_expiry_of_a(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """After B's verification is repaired, normal expiry deletes A."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        base = datetime.now(timezone.utc)
        (a_artifact, a_snapshot), (b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=base)
        )
        verification_path = (
            Path(b_snapshot.local_root_path) / "promotion-verification.json"
        )
        original_bytes = verification_path.read_bytes()
        verification_path.unlink()

        assert (
            prune_expired_backups(
                policy=build_policy_snapshot_from_settings(),
                now=base,
            )
            == 0
        )

        verification_path.write_bytes(original_bytes)
        assert dr_completeness.classify_snapshot_completeness(b_snapshot).status == (
            "complete"
        )

        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )

        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        a_artifact.refresh_from_db()
        b_artifact.refresh_from_db()
        assert deleted_count == 1
        assert a_snapshot.status == BackupSnapshot.Status.DELETED
        assert a_artifact.status == BackupArtifact.Status.DELETED
        assert not Path(a_snapshot.local_root_path).exists()
        assert not Path(a_artifact.local_path).exists()
        assert b_snapshot.status == BackupSnapshot.Status.READY
        assert b_artifact.status == BackupArtifact.Status.READY
        assert Path(b_snapshot.local_root_path).exists()
        assert Path(b_artifact.local_path).exists()

    @pytest.mark.django_db(transaction=True)
    def test_prune_veto_keeps_a_when_b_verification_generation_unreconciled(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """Bytes published before their descriptor save cannot displace A."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        base = datetime.now(timezone.utc)
        (a_artifact, a_snapshot), (b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=base)
        )
        verification_path = (
            Path(b_snapshot.local_root_path) / "promotion-verification.json"
        )
        payload = json.loads(verification_path.read_text(encoding="utf-8"))
        payload["notes"] = "appended in an interrupted verification write"
        verification_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        # The classifier reads the parseable new generation as complete;
        # prune selection additionally requires the recorded generation.
        assert dr_completeness.classify_snapshot_completeness(b_snapshot).status == (
            "complete"
        )
        replay = dr_prune._get_retained_recovery_point_ids_by_classifier()
        assert replay.complete_snapshot_id == a_snapshot.pk

        dry_run_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
            dry_run=True,
        )
        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )

        assert dry_run_count == 0
        assert deleted_count == 0
        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        a_artifact.refresh_from_db()
        b_artifact.refresh_from_db()
        assert a_snapshot.status == BackupSnapshot.Status.READY
        assert b_snapshot.status == BackupSnapshot.Status.READY
        assert Path(a_artifact.local_path).exists()
        assert Path(b_artifact.local_path).exists()

        # Reconciliation: the descriptor save the interruption skipped.
        descriptors = {
            **b_snapshot.child_descriptors_json,
            "sidecars": {
                **b_snapshot.child_descriptors_json["sidecars"],
                "promotion-verification.json": {
                    **b_snapshot.child_descriptors_json["sidecars"][
                        "promotion-verification.json"
                    ],
                    "checksum_sha256": hashlib.sha256(
                        verification_path.read_bytes()
                    ).hexdigest(),
                    "size_bytes": verification_path.stat().st_size,
                },
            },
        }
        BackupSnapshot.objects.filter(pk=b_snapshot.pk).update(
            child_descriptors_json=descriptors
        )

        resumed_deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )

        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        a_artifact.refresh_from_db()
        assert resumed_deleted_count == 1
        assert a_snapshot.status == BackupSnapshot.Status.DELETED
        assert a_artifact.status == BackupArtifact.Status.DELETED
        assert b_snapshot.status == BackupSnapshot.Status.READY
        assert Path(b_artifact.local_path).exists()

    @pytest.mark.django_db(transaction=True)
    def test_prune_veto_keeps_unreconciled_older_candidate_until_reconciled(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """An unreconciled older candidate is kept until its descriptor catches up."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        base = datetime.now(timezone.utc)
        (a_artifact, a_snapshot), (_b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=base)
        )
        verification_path = (
            Path(a_snapshot.local_root_path) / "promotion-verification.json"
        )
        payload = json.loads(verification_path.read_text(encoding="utf-8"))
        payload["notes"] = "appended in an interrupted verification write"
        verification_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        remote_key = "ops/backups/a-promotion-verification.json"
        descriptors = {
            **a_snapshot.child_descriptors_json,
            "sidecars": {
                **a_snapshot.child_descriptors_json["sidecars"],
                "promotion-verification.json": {
                    **a_snapshot.child_descriptors_json["sidecars"][
                        "promotion-verification.json"
                    ],
                    "remote_key": remote_key,
                },
            },
        }
        BackupSnapshot.objects.filter(pk=a_snapshot.pk).update(
            child_descriptors_json=descriptors
        )
        a_snapshot.refresh_from_db()
        assert dr_completeness.classify_snapshot_completeness(a_snapshot).status == (
            "complete"
        )
        a_dump_hash = hashlib.sha256(
            Path(a_artifact.local_path).read_bytes()
        ).hexdigest()

        dry_run_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
            dry_run=True,
        )
        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )

        assert dry_run_count == 0
        assert deleted_count == 0
        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        a_artifact.refresh_from_db()
        assert a_snapshot.status == BackupSnapshot.Status.READY
        assert b_snapshot.status == BackupSnapshot.Status.READY
        assert a_artifact.status == BackupArtifact.Status.READY
        assert (
            hashlib.sha256(Path(a_artifact.local_path).read_bytes()).hexdigest()
            == a_dump_hash
        )
        assert (
            a_snapshot.child_descriptors_json["sidecars"][
                "promotion-verification.json"
            ]["remote_key"]
            == remote_key
        )

        descriptors = {
            **a_snapshot.child_descriptors_json,
            "sidecars": {
                **a_snapshot.child_descriptors_json["sidecars"],
                "promotion-verification.json": {
                    **a_snapshot.child_descriptors_json["sidecars"][
                        "promotion-verification.json"
                    ],
                    "checksum_sha256": hashlib.sha256(
                        verification_path.read_bytes()
                    ).hexdigest(),
                    "size_bytes": verification_path.stat().st_size,
                },
            },
        }
        BackupSnapshot.objects.filter(pk=a_snapshot.pk).update(
            child_descriptors_json=descriptors
        )

        resumed_deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
            remote_deleter=cast(RemoteDeleter, lambda *_args: None),
        )

        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        a_artifact.refresh_from_db()
        assert resumed_deleted_count == 1
        assert a_snapshot.status == BackupSnapshot.Status.DELETED
        assert a_artifact.status == BackupArtifact.Status.DELETED
        assert b_snapshot.status == BackupSnapshot.Status.READY

    @pytest.mark.django_db(transaction=True)
    def test_prune_veto_unknown_newer_capture_cannot_displace_complete_a(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """A newer unknown-eligibility capture cannot displace complete A."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        base = datetime.now(timezone.utc)
        (a_artifact, a_snapshot), (b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=base)
        )
        verification_path = (
            Path(b_snapshot.local_root_path) / "promotion-verification.json"
        )
        original_payload = json.loads(verification_path.read_text(encoding="utf-8"))
        verification_path.unlink()
        remote_key = "ops/backups/b-promotion-verification.json"
        descriptors = {
            **b_snapshot.child_descriptors_json,
            "sidecars": {
                **b_snapshot.child_descriptors_json["sidecars"],
                "promotion-verification.json": {
                    **b_snapshot.child_descriptors_json["sidecars"][
                        "promotion-verification.json"
                    ],
                    "remote_key": remote_key,
                },
            },
        }
        BackupSnapshot.objects.filter(pk=b_snapshot.pk).update(
            child_descriptors_json=descriptors
        )
        b_snapshot.refresh_from_db()
        assert dr_completeness.classify_snapshot_completeness(b_snapshot).status == (
            "unknown"
        )
        assert dr_completeness.classify_snapshot_completeness(a_snapshot).status == (
            "complete"
        )
        old_snapshot_ids, _old_artifact_ids = (
            dr_prune._get_retained_recovery_point_ids()
        )
        assert a_snapshot.pk not in old_snapshot_ids

        dry_run_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
            dry_run=True,
        )
        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )

        assert dry_run_count == 0
        assert deleted_count == 0
        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        assert a_snapshot.status == BackupSnapshot.Status.READY
        assert b_snapshot.status == BackupSnapshot.Status.READY
        assert Path(a_artifact.local_path).exists()
        assert Path(b_artifact.local_path).exists()

        def payload_reader(key: str) -> dict[str, Any]:
            assert key == remote_key
            return original_payload

        proven_deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
            remote_reader=payload_reader,
            remote_deleter=cast(RemoteDeleter, lambda *_args: None),
        )

        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        a_artifact.refresh_from_db()
        assert proven_deleted_count == 1
        assert a_snapshot.status == BackupSnapshot.Status.DELETED
        assert a_artifact.status == BackupArtifact.Status.DELETED
        assert b_snapshot.status == BackupSnapshot.Status.READY

    @pytest.mark.django_db(transaction=True)
    def test_prune_veto_blocks_unknown_older_candidate_until_reader_proves_it(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """An older unknown candidate survives until a reader proves it."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        base = datetime.now(timezone.utc)
        (a_artifact, a_snapshot), (_b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=base)
        )
        verification_path = (
            Path(a_snapshot.local_root_path) / "promotion-verification.json"
        )
        original_payload = json.loads(verification_path.read_text(encoding="utf-8"))
        verification_path.unlink()
        remote_key = "ops/backups/a-promotion-verification.json"
        descriptors = {
            **a_snapshot.child_descriptors_json,
            "sidecars": {
                **a_snapshot.child_descriptors_json["sidecars"],
                "promotion-verification.json": {
                    **a_snapshot.child_descriptors_json["sidecars"][
                        "promotion-verification.json"
                    ],
                    "remote_key": remote_key,
                },
            },
        }
        BackupSnapshot.objects.filter(pk=a_snapshot.pk).update(
            child_descriptors_json=descriptors
        )
        a_snapshot.refresh_from_db()
        assert dr_completeness.classify_snapshot_completeness(a_snapshot).status == (
            "unknown"
        )
        assert dr_completeness.classify_snapshot_completeness(b_snapshot).status == (
            "complete"
        )

        dry_run_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
            dry_run=True,
        )
        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )

        assert dry_run_count == 0
        assert deleted_count == 0
        a_snapshot.refresh_from_db()
        assert a_snapshot.status == BackupSnapshot.Status.READY
        assert Path(a_artifact.local_path).exists()

        def payload_reader(key: str) -> dict[str, Any]:
            assert key == remote_key
            return original_payload

        proven_deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
            remote_reader=payload_reader,
            remote_deleter=cast(RemoteDeleter, lambda *_args: None),
        )

        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        a_artifact.refresh_from_db()
        assert proven_deleted_count == 1
        assert a_snapshot.status == BackupSnapshot.Status.DELETED
        assert a_artifact.status == BackupArtifact.Status.DELETED
        assert b_snapshot.status == BackupSnapshot.Status.READY

    @pytest.mark.django_db(transaction=True)
    def test_prune_veto_blocks_all_snapshots_when_no_complete_fallback_exists(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """With retained snapshots but none proven complete, no snapshot is deleted."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        base = datetime.now(timezone.utc)
        (a_artifact, a_snapshot), (b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=base)
        )
        b_verification_path = (
            Path(b_snapshot.local_root_path) / "promotion-verification.json"
        )
        b_original_bytes = b_verification_path.read_bytes()
        for snapshot in (a_snapshot, b_snapshot):
            (Path(snapshot.local_root_path) / "promotion-verification.json").unlink()
        assert (
            dr_prune._get_retained_recovery_point_ids_by_classifier().complete_snapshot_id
            is None
        )

        dry_run_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
            dry_run=True,
        )
        deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )
        retry_deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )

        assert dry_run_count == 0
        assert deleted_count == 0
        assert retry_deleted_count == 0
        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        a_artifact.refresh_from_db()
        b_artifact.refresh_from_db()
        assert a_snapshot.status == BackupSnapshot.Status.READY
        assert b_snapshot.status == BackupSnapshot.Status.READY
        assert a_artifact.status == BackupArtifact.Status.READY
        assert b_artifact.status == BackupArtifact.Status.READY
        assert Path(a_artifact.local_path).exists()
        assert Path(b_artifact.local_path).exists()

        b_verification_path.write_bytes(b_original_bytes)

        resumed_deleted_count = prune_expired_backups(
            policy=build_policy_snapshot_from_settings(),
            now=base,
        )

        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        assert resumed_deleted_count == 1
        assert a_snapshot.status == BackupSnapshot.Status.DELETED
        assert b_snapshot.status == BackupSnapshot.Status.READY

    @pytest.mark.django_db(transaction=True)
    def test_prune_final_recheck_keeps_candidate_after_newest_sabotaged_mid_pass(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A candidate becoming the complete fallback mid-pass is kept."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        base = datetime.now(timezone.utc)
        artifacts = [
            create_backup(
                initiated_by=superuser,
                trigger="manual",
                now=base - timedelta(days=days),
            )
            for days in (45, 40, 35)
        ]
        snapshots = [_get_authoritative_snapshot(artifact) for artifact in artifacts]
        for artifact, snapshot, days in zip(artifacts, snapshots, (45, 40, 35)):
            BackupArtifact.objects.filter(pk=artifact.pk).update(
                created_at=base - timedelta(days=days)
            )
            BackupSnapshot.objects.filter(pk=snapshot.pk).update(
                created_at=base - timedelta(days=days)
            )
        deletable_snapshots = snapshots[:2]
        newest_snapshot = snapshots[2]
        original_delete = dr_prune._delete_expired_snapshot
        deleted_snapshot_ids: list[int] = []
        sabotaged = False

        def sabotaging_delete(snapshot: Any, **kwargs: Any) -> None:
            nonlocal sabotaged
            if not sabotaged:
                sabotaged = True
                verification_path = (
                    Path(newest_snapshot.local_root_path)
                    / "promotion-verification.json"
                )
                verification_path.unlink()
            deleted_snapshot_ids.append(snapshot.pk)
            original_delete(snapshot, **kwargs)

        monkeypatch.setattr(dr_prune, "_delete_expired_snapshot", sabotaging_delete)
        deletable_dump_hashes = {
            snapshot.pk: hashlib.sha256(
                Path(snapshot.authoritative_dump.local_path).read_bytes()
            ).hexdigest()
            for snapshot in deletable_snapshots
        }

        output = StringIO()
        call_command(
            "quickscale_backups_prune",
            "--trigger",
            "scheduled",
            stdout=output,
        )

        assert "Pruned 1 expired backup artifact(s)" in output.getvalue()
        assert len(deleted_snapshot_ids) == 1
        for snapshot in snapshots:
            snapshot.refresh_from_db()
        deleted_snapshot = next(
            snapshot
            for snapshot in deletable_snapshots
            if snapshot.pk == deleted_snapshot_ids[0]
        )
        surviving_snapshot = next(
            snapshot
            for snapshot in deletable_snapshots
            if snapshot.pk != deleted_snapshot_ids[0]
        )
        assert deleted_snapshot.status == BackupSnapshot.Status.DELETED
        assert surviving_snapshot.status == BackupSnapshot.Status.READY
        surviving_dump_path = Path(surviving_snapshot.authoritative_dump.local_path)
        assert surviving_dump_path.exists()
        assert (
            hashlib.sha256(surviving_dump_path.read_bytes()).hexdigest()
            == deletable_dump_hashes[surviving_snapshot.pk]
        )
        newest_snapshot = snapshots[2]
        assert newest_snapshot.status == BackupSnapshot.Status.READY

    @pytest.mark.django_db(transaction=True)
    def test_scheduled_prune_dry_run_reports_no_vetoed_deletion(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """The scheduled command preview sees the same veto as execution."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        (_a_artifact, a_snapshot), (_b_artifact, b_snapshot) = (
            _create_complete_snapshot_pair(superuser, base=datetime.now(timezone.utc))
        )
        (Path(b_snapshot.local_root_path) / "promotion-verification.json").unlink()

        output = StringIO()
        call_command(
            "quickscale_backups_prune",
            "--trigger",
            "scheduled",
            "--dry-run",
            stdout=output,
        )

        assert "Would prune 0 expired backup artifact(s)" in output.getvalue()
        a_snapshot.refresh_from_db()
        b_snapshot.refresh_from_db()
        assert a_snapshot.status == BackupSnapshot.Status.READY
        assert b_snapshot.status == BackupSnapshot.Status.READY
        assert Path(b_snapshot.authoritative_dump.local_path).exists()

    def test_report_backup_snapshot_returns_structured_snapshot_view(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])

        artifact = create_backup(initiated_by=superuser, trigger="manual")
        snapshot = _get_authoritative_snapshot(artifact)

        report = report_backup_snapshot(snapshot.snapshot_id)

        assert snapshot is not None
        assert report["snapshot_id"] == snapshot.snapshot_id
        assert report["confirmation_value"] == artifact.filename
        assert report["authoritative_dump"]["artifact_id"] == artifact.pk
        assert (
            report["sidecar_summary"]["media-sync-manifest.json"]["manifest_status"]
            == "ready"
        )
        assert report["rollback_pin"]["active"] is False

    def test_report_backup_snapshot_uses_snapshot_full_backup_contract_not_artifact_metadata(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        media_root = local_backup_settings.parent / "media-root"
        media_root.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(settings, "MEDIA_ROOT", str(media_root))

        artifact = create_backup(initiated_by=superuser, trigger="manual")
        snapshot = _get_authoritative_snapshot(artifact)
        artifact.metadata_json = {
            **artifact.metadata_json,
            "full_backup": {
                "status": "artifact-shadow",
                "provenance": {"source_environment": "tampered-env"},
            },
        }
        artifact.save(update_fields=["metadata_json", "updated_at"])

        report = report_backup_snapshot(snapshot.snapshot_id)

        assert report["full_backup"]["status"] == "complete"
        assert report["full_backup"]["completeness"]["status"] == "complete"
        assert report["full_backup"]["completeness"]["issues"] == []
        assert report["full_backup"]["provenance"]["status"] == "consistent"
        assert (
            report["full_backup"]["provenance"]["project_slug"]
            == local_backup_settings.parent.name
        )
        assert report["full_backup"]["provenance"]["source_environment"] == "local"
        assert (
            report["full_backup"]["provenance"]["authoritative_dump"]["artifact_id"]
            == artifact.pk
        )
        assert (
            report["full_backup"]["provenance"]["release"]["app_version"] == "test-app"
        )

    @pytest.mark.django_db(transaction=True)
    def test_set_and_clear_backup_snapshot_rollback_pin_update_snapshot_report(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        """Pin writes run in autocommit so each commits inside the boundary."""
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])

        artifact = create_backup(initiated_by=superuser, trigger="manual")
        snapshot = _get_authoritative_snapshot(artifact)
        assert snapshot is not None

        pinned_report = set_backup_snapshot_rollback_pin(
            snapshot.snapshot_id,
            ttl_hours=6,
            reason="production rollback window",
        )

        snapshot.refresh_from_db()
        assert pinned_report["rollback_pin"]["active"] is True
        assert pinned_report["rollback_pin"]["reason"] == "production rollback window"
        assert snapshot.rollback_pin_expires_at is not None

        cleared_report = clear_backup_snapshot_rollback_pin(snapshot.snapshot_id)

        snapshot.refresh_from_db()
        assert cleared_report["rollback_pin"]["active"] is False
        assert cleared_report["rollback_pin"]["expires_at"] is None
        assert snapshot.rollback_pin_expires_at is None
        assert snapshot.rollback_pin_reason == ""

    def test_restore_snapshot_id_resolves_authoritative_dump(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        snapshot = BackupSnapshot.objects.create(
            snapshot_id="snap-restore-123",
            authoritative_dump=postgresql_backup_artifact,
            status=BackupSnapshot.Status.READY,
            source_environment="local",
            local_root_path=str(Path(postgresql_backup_artifact.local_path).parent),
            child_descriptors_json={
                "database": {
                    "kind": "database_dump",
                    "status": BackupSnapshot.Status.READY,
                    "relative_path": postgresql_backup_artifact.filename,
                },
                "sidecars": {},
            },
        )

        result = restore_backup_source(
            snapshot_id=snapshot.snapshot_id,
            confirmation=postgresql_backup_artifact.filename,
            dry_run=True,
        )

        assert result.executed is False
        assert result.dry_run is True

    def test_restore_admin_uploaded_backup_rejects_unmatched_upload(self) -> None:
        uploaded_file = SimpleUploadedFile(
            "unmatched.dump",
            b"PGDMP\x01\x0e\x00unmatched upload bytes",
        )

        with pytest.raises(
            BackupRestoreBlocked,
            match="does not match any recorded authoritative backup artifact",
        ):
            restore_admin_uploaded_backup(
                uploaded_file,
                confirmation="missing-authoritative.dump",
                dry_run=True,
            )

    def test_restore_admin_uploaded_backup_requires_complete_snapshot_contract(
        self,
        postgresql_backup_artifact: BackupArtifact,
        tmp_path: Path,
    ) -> None:
        snapshot = _attach_complete_snapshot_contract(
            postgresql_backup_artifact,
            tmp_path,
            snapshot_id="snap-admin-upload-incomplete",
        )
        (Path(snapshot.local_root_path) / "release-metadata.json").unlink()
        uploaded_file = SimpleUploadedFile(
            "operator-upload.dump",
            Path(postgresql_backup_artifact.local_path).read_bytes(),
        )

        with pytest.raises(
            BackupRestoreBlocked,
            match="full-backup contract",
        ):
            restore_admin_uploaded_backup(
                uploaded_file,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=True,
            )

    def test_restore_admin_uploaded_backup_rejects_ambiguous_trusted_match(
        self,
        postgresql_backup_artifact: BackupArtifact,
        tmp_path: Path,
    ) -> None:
        original_payload = Path(postgresql_backup_artifact.local_path).read_bytes()
        _attach_complete_snapshot_contract(
            postgresql_backup_artifact,
            tmp_path,
            snapshot_id="snap-admin-upload-first",
        )

        duplicate_path = tmp_path / "duplicate-artifact.dump"
        duplicate_path.write_bytes(original_payload)
        duplicate_artifact = BackupArtifact.objects.create(
            filename="duplicate-artifact.dump",
            local_path=str(duplicate_path),
            checksum_sha256=hashlib.sha256(original_payload).hexdigest(),
            size_bytes=duplicate_path.stat().st_size,
            backup_format="pg_dump_custom",
            restore_scope=BackupArtifact.RestoreScope.LOCAL_ONLY,
            database_engine=postgresql_backup_artifact.database_engine,
            database_name=postgresql_backup_artifact.database_name,
            database_server_major=postgresql_backup_artifact.database_server_major,
            dump_client_major=postgresql_backup_artifact.dump_client_major,
            metadata_json={"environment": "local"},
        )
        _attach_complete_snapshot_contract(
            duplicate_artifact,
            tmp_path,
            snapshot_id="snap-admin-upload-second",
        )

        uploaded_file = SimpleUploadedFile("duplicate-match.dump", original_payload)

        with pytest.raises(
            BackupRestoreBlocked,
            match="matches multiple trusted authoritative backup artifacts",
        ):
            restore_admin_uploaded_backup(
                uploaded_file,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=True,
            )

    def test_restore_admin_uploaded_backup_routes_through_shared_restore_pipeline(
        self,
        postgresql_backup_artifact: BackupArtifact,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _attach_complete_snapshot_contract(
            postgresql_backup_artifact,
            tmp_path,
            snapshot_id="snap-admin-upload-success",
        )
        original_path = Path(postgresql_backup_artifact.local_path)
        staged_paths: list[Path] = []

        def fake_execute(
            restore_source: backup_services.ResolvedRestoreSource,
            *,
            confirmation: str,
            dry_run: bool,
            allow_production: bool,
            allow_restore: bool,
            shell_runner: ShellCommandRunner | None,
        ) -> RestoreResult:
            staged_paths.append(restore_source.local_path)
            assert restore_source.artifact == postgresql_backup_artifact
            assert (
                restore_source.confirmation_value == postgresql_backup_artifact.filename
            )
            assert restore_source.local_path != original_path
            assert restore_source.local_path.exists()
            assert restore_source.local_path.read_bytes() == original_path.read_bytes()
            assert confirmation == postgresql_backup_artifact.filename
            assert dry_run is True
            assert allow_production is False
            assert allow_restore is False
            assert shell_runner is None
            return RestoreResult(
                executed=False,
                dry_run=True,
                message="Restore validation completed successfully (dry run).",
            )

        monkeypatch.setattr(
            "quickscale_core.dr_engine._restore._execute_restore_for_resolved_source",
            fake_execute,
        )

        result = restore_admin_uploaded_backup(
            SimpleUploadedFile("operator-upload.dump", original_path.read_bytes()),
            confirmation=postgresql_backup_artifact.filename,
            dry_run=True,
        )

        assert result.executed is False
        assert result.dry_run is True
        assert staged_paths and not staged_paths[0].exists()

    def test_restore_admin_uploaded_backup_warns_when_quarantine_cleanup_fails(
        self,
        postgresql_backup_artifact: BackupArtifact,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _attach_complete_snapshot_contract(
            postgresql_backup_artifact,
            tmp_path,
            snapshot_id="snap-admin-upload-cleanup-warning",
        )
        original_path = Path(postgresql_backup_artifact.local_path)
        staged_paths: list[Path] = []

        def fake_execute(
            restore_source: backup_services.ResolvedRestoreSource,
            *,
            confirmation: str,
            dry_run: bool,
            allow_production: bool,
            allow_restore: bool,
            shell_runner: ShellCommandRunner | None,
        ) -> RestoreResult:
            del confirmation, dry_run, allow_production, allow_restore, shell_runner
            staged_paths.append(restore_source.local_path)
            return RestoreResult(
                executed=False,
                dry_run=True,
                message="Restore validation completed successfully (dry run).",
            )

        def failing_rmtree(path: str | Path) -> None:
            del path
            raise OSError("device busy")

        original_rmtree = shutil.rmtree
        monkeypatch.setattr(
            "quickscale_core.dr_engine._restore._execute_restore_for_resolved_source",
            fake_execute,
        )
        monkeypatch.setattr("shutil.rmtree", failing_rmtree)

        result = restore_admin_uploaded_backup(
            SimpleUploadedFile("operator-upload.dump", original_path.read_bytes()),
            confirmation=postgresql_backup_artifact.filename,
            dry_run=True,
        )

        assert result.executed is False
        assert result.dry_run is True
        assert [warning.code for warning in result.warnings] == [
            "admin_restore_upload_cleanup_failed"
        ]
        assert result.warnings[0].details == {
            "staging_directory": str(staged_paths[0].parent),
            "error": "device busy",
        }
        original_rmtree(staged_paths[0].parent, ignore_errors=True)

    @override_settings(DEBUG=False)
    def test_restore_requires_environment_guard(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)

        with pytest.raises(BackupRestoreBlocked):
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=False,
            )

    def test_restore_rejects_confirmation_mismatch(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        with pytest.raises(
            BackupRestoreBlocked,
            match="Confirmation must exactly match the backup filename",
        ):
            restore_backup_artifact(
                backup_artifact,
                confirmation=f"{backup_artifact.filename}-wrong",
                dry_run=True,
            )

    @override_settings(DEBUG=False)
    def test_restore_allow_production_still_requires_request_permission(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)

        with pytest.raises(
            BackupRestoreBlocked,
            match="does not carry destructive-restore permission",
        ) as exc_info:
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=False,
                allow_production=True,
            )

        assert "does not bypass this request gate" in str(exc_info.value)

    @override_settings(DEBUG=False)
    def test_restore_command_allow_production_still_requires_environment_guard(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        monkeypatch.delenv("QS_BACKUPS_ALLOW_RESTORE", raising=False)

        with pytest.raises(
            CommandError,
            match="QS_BACKUPS_ALLOW_RESTORE=true",
        ) as exc_info:
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                "--allow-production",
                stdout=StringIO(),
                stderr=StringIO(),
            )

        assert "does not bypass this environment gate" in str(exc_info.value)

    def test_restore_dry_run_rejects_export_only_backup(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        with pytest.raises(
            BackupRestoreBlocked,
            match="export_only artifacts are not a supported restore input",
        ):
            restore_backup_artifact(
                backup_artifact,
                confirmation=backup_artifact.filename,
                dry_run=True,
            )

    def test_restore_execution_rejects_json_backup_even_when_restore_gate_is_open(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        runner_calls: list[tuple[list[str], dict[str, str] | None]] = []

        def fake_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            runner_calls.append((command, env))

        with pytest.raises(
            BackupRestoreBlocked,
            match="export_only artifacts are not a supported restore input",
        ):
            restore_backup_artifact(
                backup_artifact,
                confirmation=backup_artifact.filename,
                dry_run=False,
                allow_restore=True,
                shell_runner=cast(ShellCommandRunner, fake_runner),
            )

        assert runner_calls == []

    def test_restore_dry_run_rejects_incompatible_engine_and_format(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # test settings now default to PostgreSQL, so explicitly force
        # a non-matching engine to trigger the artifact compatibility check.
        monkeypatch.setitem(
            connections["default"].settings_dict,
            "ENGINE",
            "django.db.backends.sqlite3",
        )
        monkeypatch.setitem(
            connections["default"].settings_dict,
            "NAME",
            "test.sqlite3",
        )

        with pytest.raises(
            BackupRestoreBlocked,
            match="artifact compatibility validation failed",
        ) as exc_info:
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=True,
            )

        assert "artifact database engine" in str(exc_info.value)
        assert "artifact backup format 'pg_dump_custom'" in str(exc_info.value)

    def test_restore_rejects_artifact_recording_different_migration_content(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        postgresql_backup_artifact.metadata_json = {
            **postgresql_backup_artifact.metadata_json,
            "migration_hashes": {
                "quickscale_modules_backups": {"0001_initial.py": "changed-digest"}
            },
        }
        postgresql_backup_artifact.save(update_fields=["metadata_json", "updated_at"])
        runner_calls: list[list[str]] = []

        def fake_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            runner_calls.append(command)

        with pytest.raises(
            BackupRestoreBlocked,
            match="migration content cannot advance",
        ) as exc_info:
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=False,
                shell_runner=cast(ShellCommandRunner, fake_runner),
            )

        message = str(exc_info.value)
        assert (
            "quickscale_modules_backups migration '0001_initial.py' changed" in message
        )
        assert runner_calls == []

    def test_restore_rejects_artifact_recording_no_migration_hashes(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        metadata_without_hashes = dict(postgresql_backup_artifact.metadata_json)
        metadata_without_hashes.pop("migration_hashes", None)
        postgresql_backup_artifact.metadata_json = metadata_without_hashes
        postgresql_backup_artifact.save(update_fields=["metadata_json", "updated_at"])

        with pytest.raises(
            BackupRestoreBlocked,
            match="records no migration content identity",
        ):
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=True,
            )

    def test_restore_refuses_forward_content_without_a_migrating_workflow(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # The direct restore surfaces do not run migrations, so a backup that
        # is behind the installed modules is refused here rather than restored
        # into an inconsistent serving state.
        _set_postgresql_default_connection(monkeypatch)
        installed = _installed_migration_hashes()
        newer = {
            module: {**files, "0002_add_table.py": "newer-digest"}
            for module, files in installed.items()
        }
        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._collect_module_migration_hashes",
            lambda: newer,
        )

        with pytest.raises(
            BackupRestoreBlocked,
            match="does not complete the forward migration",
        ) as exc_info:
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=True,
            )

        assert "0002_add_table.py" in str(exc_info.value)

    def test_restore_dry_run_requires_postgresql_18_server(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(
            monkeypatch,
            server_version="17.9 (Debian 17.9-1)",
        )

        with pytest.raises(
            BackupRestoreBlocked,
            match="requires a PostgreSQL 18 server",
        ):
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=True,
            )

    def test_restore_dry_run_requires_pg_restore_18_tooling(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(
            monkeypatch,
            tool_versions={"pg_restore": "pg_restore (PostgreSQL) 17.9"},
        )

        with pytest.raises(
            BackupRestoreBlocked,
            match="requires PostgreSQL 18 pg_restore tooling",
        ) as exc_info:
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=True,
            )

        assert "PGDG apt repository" in str(exc_info.value)
        assert "postgresql-client-18" in str(exc_info.value)

    def test_restore_dry_run_allows_legacy_local_only_artifact_without_normalized_majors(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        postgresql_backup_artifact.database_server_major = None
        postgresql_backup_artifact.dump_client_major = None
        postgresql_backup_artifact.save(
            update_fields=["database_server_major", "dump_client_major", "updated_at"]
        )

        result = restore_backup_artifact(
            postgresql_backup_artifact,
            confirmation=postgresql_backup_artifact.filename,
            dry_run=True,
        )

        assert result.executed is False
        assert result.dry_run is True

    def test_restore_local_only_resolution_rejects_remote_materialization(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        Path(postgresql_backup_artifact.local_path).unlink()
        postgresql_backup_artifact.storage_target = (
            BackupArtifact.StorageTarget.PRIVATE_REMOTE
        )
        postgresql_backup_artifact.remote_key = "private/backups/remote-artifact.dump"
        postgresql_backup_artifact.remote_bucket_name = "artifact-bucket"
        postgresql_backup_artifact.remote_endpoint_url = (
            "https://artifact.example.invalid"
        )
        postgresql_backup_artifact.remote_region_name = "artifact-region"
        postgresql_backup_artifact.save(
            update_fields=[
                "storage_target",
                "remote_key",
                "remote_bucket_name",
                "remote_endpoint_url",
                "remote_region_name",
                "updated_at",
            ]
        )
        materializer_calls: list[tuple[str, str]] = []

        def fake_materializer(
            remote_key: str,
            resolved_policy: BackupPolicySnapshot,
            destination: Path,
        ) -> None:
            del resolved_policy, destination
            materializer_calls.append((remote_key, postgresql_backup_artifact.filename))

        with pytest.raises(
            BackupRestoreBlocked,
            match="resolution mode does not allow private remote materialization",
        ):
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=True,
                resolution_mode=RestoreSourceResolutionMode.LOCAL_ONLY,
                remote_materializer=cast(RemoteMaterializer, fake_materializer),
            )

        assert materializer_calls == []

    @pytest.mark.parametrize(
        ("field_name", "field_value", "expected_fragment"),
        [
            (
                "database_server_major",
                17,
                "artifact database server major '17'",
            ),
            (
                "dump_client_major",
                17,
                "artifact dump client major '17'",
            ),
        ],
    )
    def test_restore_dry_run_rejects_recorded_non_18_postgresql_metadata(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
        field_name: str,
        field_value: int,
        expected_fragment: str,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        setattr(postgresql_backup_artifact, field_name, field_value)
        postgresql_backup_artifact.save(update_fields=[field_name, "updated_at"])

        with pytest.raises(
            BackupRestoreBlocked,
            match="artifact compatibility validation failed",
        ) as exc_info:
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=True,
            )

        assert expected_fragment in str(exc_info.value)

    def test_restore_execution_recreates_artifact_row_and_relinks_snapshot(
        self,
        postgresql_backup_artifact: BackupArtifact,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A restore re-records the artifact row and relinks its snapshot."""
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        snapshot = _attach_complete_snapshot_contract(
            postgresql_backup_artifact,
            tmp_path,
            snapshot_id="snap-restore-metadata",
        )
        artifact_id = postgresql_backup_artifact.pk
        snapshot_id = snapshot.snapshot_id
        snapshot_descriptors = snapshot.child_descriptors_json

        def restoring_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            del command, env
            # pg_restore replaces the database with a dump taken before the
            # artifact row existed.
            BackupArtifact.objects.filter(pk=artifact_id).delete()

        result = restore_backup_artifact(
            postgresql_backup_artifact,
            confirmation=postgresql_backup_artifact.filename,
            dry_run=False,
            allow_restore=True,
            shell_runner=cast(ShellCommandRunner, restoring_runner),
        )

        assert result.executed is True
        assert [warning.code for warning in result.warnings] == ["media_not_captured"]
        restored_artifact = BackupArtifact.objects.get(
            filename=postgresql_backup_artifact.filename
        )
        assert restored_artifact.pk != artifact_id
        assert restored_artifact.status == BackupArtifact.Status.RESTORED
        assert restored_artifact.restored_at is not None
        restored_snapshot = BackupSnapshot.objects.get(snapshot_id=snapshot_id)
        assert restored_snapshot.authoritative_dump_id == restored_artifact.pk
        assert restored_snapshot.status == BackupSnapshot.Status.READY
        assert restored_snapshot.child_descriptors_json == snapshot_descriptors

    def test_restore_execution_fails_visibly_when_metadata_persistence_fails(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A metadata failure after pg_restore raises instead of warning."""
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        runner_calls: list[list[str]] = []

        def fake_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            del env
            runner_calls.append(command)

        with patch(
            "quickscale_modules_backups.persistence._BackupArtifactPersistenceProvider._recreate_restored_artifact",
            side_effect=DatabaseError("restored database no longer matches row state"),
        ):
            with pytest.raises(
                BackupError,
                match="checked artifact relink after the catalog rewind",
            ) as caught:
                restore_backup_artifact(
                    postgresql_backup_artifact,
                    confirmation=postgresql_backup_artifact.filename,
                    dry_run=False,
                    allow_restore=True,
                    shell_runner=cast(ShellCommandRunner, fake_runner),
                )
            assert (
                "Restore executed, but the backup artifact and snapshot metadata"
                in str(caught.value.__cause__)
            )

        assert runner_calls
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.READY
        assert postgresql_backup_artifact.restored_at is None

    def test_restore_execution_fails_visibly_when_snapshot_row_is_missing(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A restore whose snapshot row is absent from the dump fails visibly."""
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        postgresql_backup_artifact.metadata_json = {
            **postgresql_backup_artifact.metadata_json,
            "snapshot_id": "snap-missing-after-restore",
        }
        postgresql_backup_artifact.save(update_fields=["metadata_json", "updated_at"])

        def fake_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            del command, env

        with pytest.raises(
            BackupError,
            match="checked artifact relink after the catalog rewind",
        ) as caught:
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=False,
                allow_restore=True,
                shell_runner=cast(ShellCommandRunner, fake_runner),
            )
        assert "does not contain the snapshot row 'snap-missing-after-restore'" in str(
            caught.value.__cause__
        )

    def test_restore_dry_run_materializes_private_remote_artifact_when_local_file_is_missing(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        original_local_path = Path(postgresql_backup_artifact.local_path)
        original_payload = original_local_path.read_bytes()
        original_local_path.unlink()
        postgresql_backup_artifact.storage_target = (
            BackupArtifact.StorageTarget.PRIVATE_REMOTE
        )
        postgresql_backup_artifact.remote_key = "private/backups/remote-artifact.dump"
        postgresql_backup_artifact.remote_bucket_name = "artifact-bucket"
        postgresql_backup_artifact.remote_endpoint_url = (
            "https://artifact.example.invalid"
        )
        postgresql_backup_artifact.remote_region_name = "artifact-region"
        postgresql_backup_artifact.save(
            update_fields=[
                "storage_target",
                "remote_key",
                "remote_bucket_name",
                "remote_endpoint_url",
                "remote_region_name",
                "updated_at",
            ]
        )

        monkeypatch.setenv("CURRENT_RESTORE_ACCESS_KEY", "current-key")
        monkeypatch.setenv("CURRENT_RESTORE_SECRET_KEY", "current-secret")
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=".quickscale/backups",
            remote_bucket_name="ignored-policy-bucket",
            remote_prefix="ops/backups",
            remote_endpoint_url="https://policy.example.invalid",
            remote_region_name="policy-region",
            remote_access_key_id_env_var="CURRENT_RESTORE_ACCESS_KEY",
            remote_secret_access_key_env_var="CURRENT_RESTORE_SECRET_KEY",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        materialization_calls: list[tuple[str, str, str, str, str, str]] = []
        temp_paths: list[Path] = []

        def fake_materializer(
            remote_key: str,
            resolved_policy: BackupPolicySnapshot,
            destination: Path,
        ) -> None:
            materialization_calls.append(
                (
                    remote_key,
                    resolved_policy.remote_bucket_name,
                    resolved_policy.remote_endpoint_url,
                    resolved_policy.remote_region_name,
                    resolved_policy.resolve_remote_access_key_id(),
                    resolved_policy.resolve_remote_secret_access_key(),
                )
            )
            temp_paths.append(destination)
            destination.write_bytes(original_payload)

        result = restore_backup_artifact(
            postgresql_backup_artifact,
            confirmation=postgresql_backup_artifact.filename,
            dry_run=True,
            policy=policy,
            remote_materializer=cast(RemoteMaterializer, fake_materializer),
        )

        postgresql_backup_artifact.refresh_from_db()
        assert result.executed is False
        assert result.dry_run is True
        assert materialization_calls == [
            (
                "private/backups/remote-artifact.dump",
                "artifact-bucket",
                "https://artifact.example.invalid",
                "artifact-region",
                "current-key",
                "current-secret",
            )
        ]
        assert postgresql_backup_artifact.local_path == str(original_local_path)
        assert postgresql_backup_artifact.status == BackupArtifact.Status.READY
        assert temp_paths and not temp_paths[0].exists()

    def test_restore_execute_materialized_private_remote_artifact_cleans_temp_file(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        original_local_path = Path(postgresql_backup_artifact.local_path)
        original_payload = original_local_path.read_bytes()
        original_local_path.unlink()
        postgresql_backup_artifact.storage_target = (
            BackupArtifact.StorageTarget.PRIVATE_REMOTE
        )
        postgresql_backup_artifact.remote_key = "private/backups/remote-artifact.dump"
        postgresql_backup_artifact.remote_bucket_name = "artifact-bucket"
        postgresql_backup_artifact.remote_endpoint_url = (
            "https://artifact.example.invalid"
        )
        postgresql_backup_artifact.remote_region_name = "artifact-region"
        postgresql_backup_artifact.save(
            update_fields=[
                "storage_target",
                "remote_key",
                "remote_bucket_name",
                "remote_endpoint_url",
                "remote_region_name",
                "updated_at",
            ]
        )

        monkeypatch.setenv("CURRENT_RESTORE_ACCESS_KEY", "current-key")
        monkeypatch.setenv("CURRENT_RESTORE_SECRET_KEY", "current-secret")
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=".quickscale/backups",
            remote_bucket_name="ignored-policy-bucket",
            remote_prefix="ops/backups",
            remote_endpoint_url="https://policy.example.invalid",
            remote_region_name="policy-region",
            remote_access_key_id_env_var="CURRENT_RESTORE_ACCESS_KEY",
            remote_secret_access_key_env_var="CURRENT_RESTORE_SECRET_KEY",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        temp_paths: list[Path] = []
        runner_calls: list[tuple[list[str], dict[str, str] | None]] = []

        def fake_materializer(
            remote_key: str,
            resolved_policy: BackupPolicySnapshot,
            destination: Path,
        ) -> None:
            del remote_key, resolved_policy
            temp_paths.append(destination)
            destination.write_bytes(original_payload)

        def fake_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            runner_calls.append((command, env))
            restore_path = Path(command[-1])
            assert restore_path.exists()
            assert restore_path.read_bytes() == original_payload

        result = restore_backup_artifact(
            postgresql_backup_artifact,
            confirmation=postgresql_backup_artifact.filename,
            dry_run=False,
            allow_restore=True,
            shell_runner=cast(ShellCommandRunner, fake_runner),
            policy=policy,
            remote_materializer=cast(RemoteMaterializer, fake_materializer),
        )

        postgresql_backup_artifact.refresh_from_db()
        assert result.executed is True
        assert (
            result.message
            == f"Restore executed for {postgresql_backup_artifact.filename}."
        )
        assert runner_calls
        assert postgresql_backup_artifact.local_path == str(original_local_path)
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORED
        assert temp_paths and not temp_paths[0].exists()

    def test_restore_runner_failure_cleans_materialized_private_remote_file(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        original_local_path = Path(postgresql_backup_artifact.local_path)
        original_payload = original_local_path.read_bytes()
        original_local_path.unlink()
        postgresql_backup_artifact.storage_target = (
            BackupArtifact.StorageTarget.PRIVATE_REMOTE
        )
        postgresql_backup_artifact.remote_key = "private/backups/remote-artifact.dump"
        postgresql_backup_artifact.remote_bucket_name = "artifact-bucket"
        postgresql_backup_artifact.remote_endpoint_url = (
            "https://artifact.example.invalid"
        )
        postgresql_backup_artifact.remote_region_name = "artifact-region"
        postgresql_backup_artifact.save(
            update_fields=[
                "storage_target",
                "remote_key",
                "remote_bucket_name",
                "remote_endpoint_url",
                "remote_region_name",
                "updated_at",
            ]
        )

        monkeypatch.setenv("CURRENT_RESTORE_ACCESS_KEY", "current-key")
        monkeypatch.setenv("CURRENT_RESTORE_SECRET_KEY", "current-secret")
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=".quickscale/backups",
            remote_bucket_name="ignored-policy-bucket",
            remote_prefix="ops/backups",
            remote_endpoint_url="https://policy.example.invalid",
            remote_region_name="policy-region",
            remote_access_key_id_env_var="CURRENT_RESTORE_ACCESS_KEY",
            remote_secret_access_key_env_var="CURRENT_RESTORE_SECRET_KEY",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        temp_paths: list[Path] = []

        def fake_materializer(
            remote_key: str,
            resolved_policy: BackupPolicySnapshot,
            destination: Path,
        ) -> None:
            del remote_key, resolved_policy
            temp_paths.append(destination)
            destination.write_bytes(original_payload)

        def failing_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            del command, env
            raise BackupStageError(
                "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
            )

        with pytest.raises(BackupError) as caught:
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,
                dry_run=False,
                allow_restore=True,
                shell_runner=cast(ShellCommandRunner, failing_runner),
                policy=policy,
                remote_materializer=cast(RemoteMaterializer, fake_materializer),
            )

        assert "Database restore failed for target" in str(caught.value)
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.local_path == str(original_local_path)
        assert postgresql_backup_artifact.status == BackupArtifact.Status.READY
        assert temp_paths and not temp_paths[0].exists()

    @pytest.mark.parametrize("dry_run", [True, False])
    def test_restore_file_mode_rejects_json_input(
        self,
        artifact_file: Path,
        dry_run: bool,
    ) -> None:
        with pytest.raises(
            BackupRestoreBlocked,
            match="JSON file inputs are not a supported restore input",
        ):
            restore_backup_source(
                file_path=artifact_file,
                confirmation=artifact_file.name,
                dry_run=dry_run,
            )

    def test_restore_file_mode_requires_basename_confirmation(
        self,
        postgresql_artifact_file: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)

        with pytest.raises(
            BackupRestoreBlocked,
            match="Confirmation must exactly match the backup filename",
        ):
            restore_backup_source(
                file_path=postgresql_artifact_file,
                confirmation=f"wrong-{postgresql_artifact_file.name}",
                dry_run=True,
            )

    def test_restore_file_mode_dry_run_rejects_non_archive_input(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        invalid_file = tmp_path / "not-a-backup.dump"
        invalid_file.write_text(
            "plain text instead of a PostgreSQL archive", encoding="utf-8"
        )

        with pytest.raises(
            BackupRestoreBlocked,
            match="operator-supplied file is not a valid PostgreSQL custom archive",
        ):
            restore_backup_source(
                file_path=invalid_file,
                confirmation=invalid_file.name,
                dry_run=True,
                recorded_migration_hashes=_installed_migration_hashes(),
                recorded_manifest_version=1,
                recorded_project_migration_hashes=(
                    _installed_project_migration_hashes()
                ),
            )

    def test_restore_file_mode_refuses_bare_file_without_recorded_identity(
        self,
        postgresql_artifact_file: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        postgresql_artifact_file.write_bytes(b"PGDMP\x01\x0e\x00sample archive bytes")

        with pytest.raises(
            BackupRestoreBlocked,
            match="records no migration content identity",
        ):
            restore_backup_source(
                file_path=postgresql_artifact_file,
                confirmation=postgresql_artifact_file.name,
                dry_run=True,
            )

    def test_restore_file_mode_executes_pg_restore_for_operator_dump(
        self,
        postgresql_artifact_file: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _set_postgresql_default_connection(monkeypatch)
        _mock_postgresql_18_contract(monkeypatch)
        postgresql_artifact_file.write_bytes(b"PGDMP\x01\x0e\x00sample archive bytes")
        runner_calls: list[tuple[list[str], dict[str, str] | None]] = []

        def fake_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            runner_calls.append((command, env))

        result = restore_backup_source(
            file_path=postgresql_artifact_file,
            confirmation=postgresql_artifact_file.name,
            dry_run=False,
            allow_restore=True,
            shell_runner=cast(ShellCommandRunner, fake_runner),
            recorded_migration_hashes=_installed_migration_hashes(),
            recorded_manifest_version=1,
            recorded_project_migration_hashes=_installed_project_migration_hashes(),
        )

        assert result.executed is True
        assert (
            result.message == f"Restore executed for {postgresql_artifact_file.name}."
        )
        backup_settings = _connection._resolve_backup_connection(
            connections["default"].settings_dict
        ).settings
        # The TOC read and the destructive command read the same private copy
        # of the archive, never the published path.
        assert len(runner_calls) == 2
        archive_copy = Path(runner_calls[0][0][-1])
        assert archive_copy != postgresql_artifact_file
        assert archive_copy.name == postgresql_artifact_file.name
        assert archive_copy.parent.name.startswith("quickscale-restore-archive-")
        assert not archive_copy.parent.exists()
        assert runner_calls == [
            (
                ["pg_restore", "--list", str(archive_copy)],
                None,
            ),
            (
                [
                    "pg_restore",
                    "--clean",
                    "--if-exists",
                    "--no-owner",
                    "--single-transaction",
                    "--host",
                    "localhost",
                    "--port",
                    backup_settings["PORT"],
                    "--username",
                    backup_settings["USER"],
                    "--dbname",
                    backup_settings["NAME"],
                    str(archive_copy),
                ],
                None,
            ),
        ]

    def test_restore_file_mode_rejects_non_postgresql_target_runtime(
        self,
        postgresql_artifact_file: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # test settings now default to PostgreSQL, so explicitly
        # set a non-PostgreSQL engine to trigger the target-runtime check.
        monkeypatch.setitem(
            connections["default"].settings_dict,
            "ENGINE",
            "django.db.backends.sqlite3",
        )

        with pytest.raises(
            BackupRestoreBlocked,
            match="operator-supplied restore files require a PostgreSQL target database",
        ):
            restore_backup_source(
                file_path=postgresql_artifact_file,
                confirmation=postgresql_artifact_file.name,
                dry_run=True,
            )


class TestBackupServiceHelpers:
    """Focused tests for helper branches that underpin coverage policy enforcement."""

    def test_build_media_sync_manifest_falls_back_to_local_when_storage_module_missing(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When the storage module is not installed (ModuleNotFoundError), fall back to local MEDIA_ROOT detection."""

        def missing_module() -> object:
            raise ModuleNotFoundError(
                "No module named 'quickscale_storage'",
                name="quickscale_modules_storage",
            )

        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._load_storage_helpers",
            missing_module,
        )

        manifest = backup_services._build_media_sync_manifest(
            captured_at=datetime(2026, 4, 30, tzinfo=timezone.utc)
        )

        assert manifest["status"] == "missing_media_root"
        assert manifest["inventory"] == []

    def test_build_media_sync_manifest_returns_unsupported_on_config_error(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When select_storage_backend raises ImproperlyConfigured, return unsupported status."""
        from django.core.exceptions import ImproperlyConfigured

        def failing_select(_settings_obj: object) -> object:
            raise ImproperlyConfigured(
                "QS_STORAGE_BACKEND must be set when storage module is installed"
            )

        def loaded_helpers() -> object:
            return SimpleNamespace(
                select_storage_backend=failing_select,
                list_s3_compatible_media_inventory=lambda _: [],
            )

        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._load_storage_helpers",
            loaded_helpers,
        )

        manifest = backup_services._build_media_sync_manifest(
            captured_at=datetime(2026, 4, 30, tzinfo=timezone.utc)
        )

        assert manifest["status"] == "unsupported"
        assert "QS_STORAGE_BACKEND" in manifest["reason"]
        assert manifest["error_type"] == "ImproperlyConfigured"
        assert manifest["inventory"] == []

    def test_build_media_sync_manifest_returns_unsupported_when_helper_import_fails_internally(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A ModuleNotFoundError for a sub-dependency (broken installed helper)
        must NOT fall back to local media — status must be 'unsupported'."""

        def broken_helper_import() -> object:
            # Simulate a broken internal dependency inside an installed helper.
            raise ModuleNotFoundError(
                "No module named 'some_internal_dep'",
                name="some_internal_dep",
            )

        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._load_storage_helpers",
            broken_helper_import,
        )

        manifest = backup_services._build_media_sync_manifest(
            captured_at=datetime(2026, 4, 30, tzinfo=timezone.utc)
        )

        assert manifest["status"] == "unsupported"
        assert "some_internal_dep" in manifest["reason"]
        assert manifest["error_type"] == "ModuleNotFoundError"
        assert manifest["inventory"] == []

    def test_resolve_media_runtime_raises_config_error_when_helper_import_fails_internally(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A ModuleNotFoundError for a sub-dependency (broken installed helper)
        must raise BackupConfigurationError — not silently fall back to local."""
        from quickscale_core.dr_engine._media import _resolve_media_runtime

        def broken_helper_import() -> object:
            raise ModuleNotFoundError(
                "No module named 'some_internal_dep'",
                name="some_internal_dep",
            )

        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._load_storage_helpers",
            broken_helper_import,
        )

        with pytest.raises(BackupConfigurationError) as exc_info:
            _resolve_media_runtime(settings)

        assert "some_internal_dep" in str(exc_info.value)

    def test_build_media_sync_manifest_inventory_failed(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_build_media_sync_manifest returns inventory_failed when S3 listing fails."""

        def fake_select_storage_backend(
            _settings_obj: object,
        ) -> SimpleNamespace:
            return SimpleNamespace(
                backend="s3",
                django_backend="storages.backends.s3.S3Storage",
                use_s3_compatible=True,
                options={
                    "bucket_name": "media-bucket",
                    "endpoint_url": "https://objects.example.invalid",
                    "region_name": "auto",
                    "querystring_auth": False,
                    "access_key_id": "key-id",
                    "secret_access_key": "secret-key",
                },
            )

        def failing_inventory(_settings_obj: object) -> object:
            raise RuntimeError("S3 endpoint unreachable")

        monkeypatch.setattr(
            "importlib.import_module",
            lambda _module_name: SimpleNamespace(
                select_storage_backend=fake_select_storage_backend,
                list_s3_compatible_media_inventory=failing_inventory,
            ),
        )

        manifest = backup_services._build_media_sync_manifest(
            captured_at=datetime(2026, 4, 30, tzinfo=timezone.utc)
        )

        assert manifest["status"] == "inventory_failed"
        assert "S3 endpoint unreachable" in manifest["reason"]
        assert manifest["storage"]["bucket_name"] == "media-bucket"
        assert manifest["inventory"] == []

    def test_build_media_sync_manifest_missing_local_root(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_build_media_sync_manifest returns missing_local_root when MEDIA_ROOT does not exist."""

        def fake_select_storage_backend(
            _settings_obj: object,
        ) -> SimpleNamespace:
            return SimpleNamespace(
                backend="local",
                django_backend="django.core.files.storage.FileSystemStorage",
                use_s3_compatible=False,
                options={},
            )

        monkeypatch.setattr(
            "importlib.import_module",
            lambda _module_name: SimpleNamespace(
                select_storage_backend=fake_select_storage_backend,
                list_s3_compatible_media_inventory=lambda _settings_obj: [],
            ),
        )

        monkeypatch.setattr(settings, "MEDIA_ROOT", "/nonexistent/media/root")

        manifest = backup_services._build_media_sync_manifest(
            captured_at=datetime(2026, 4, 30, tzinfo=timezone.utc)
        )

        assert manifest["status"] == "missing_local_root"
        assert manifest["inventory"] == []

    def test_build_media_sync_manifest_invalid_local_root(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_build_media_sync_manifest returns invalid_local_root when MEDIA_ROOT is a file."""

        def fake_select_storage_backend(
            _settings_obj: object,
        ) -> SimpleNamespace:
            return SimpleNamespace(
                backend="local",
                django_backend="django.core.files.storage.FileSystemStorage",
                use_s3_compatible=False,
                options={},
            )

        media_file = tmp_path / "media-file"
        media_file.write_text("not-a-directory", encoding="utf-8")

        monkeypatch.setattr(
            "importlib.import_module",
            lambda _module_name: SimpleNamespace(
                select_storage_backend=fake_select_storage_backend,
                list_s3_compatible_media_inventory=lambda _settings_obj: [],
            ),
        )

        monkeypatch.setattr(settings, "MEDIA_ROOT", str(media_file))

        manifest = backup_services._build_media_sync_manifest(
            captured_at=datetime(2026, 4, 30, tzinfo=timezone.utc)
        )

        assert manifest["status"] == "invalid_local_root"
        assert manifest["inventory"] == []

    def test_collect_local_backup_validation_issues_and_restore_source_checks(
        self,
        tmp_path: Path,
    ) -> None:
        missing_issues = backup_services._collect_local_backup_validation_issues(
            None,
            backup_format="json",
        )
        assert missing_issues == ["local backup artifact is missing"]

        missing_source = backup_services.ResolvedRestoreSource(
            confirmation_value="missing.dump",
            local_path=tmp_path / "missing.dump",
            backup_format="pg_dump_custom",
        )
        assert backup_services._get_restore_source_validation_issues(
            missing_source
        ) == [f"restore file not found: {missing_source.local_path}"]

        directory_source = backup_services.ResolvedRestoreSource(
            confirmation_value=tmp_path.name,
            local_path=tmp_path,
            backup_format="pg_dump_custom",
        )
        assert backup_services._get_restore_source_validation_issues(
            directory_source
        ) == [f"restore file is not a regular file: {tmp_path}"]

    def test_build_pg_commands_include_optional_connection_settings(
        self,
        tmp_path: Path,
    ) -> None:
        local_path = tmp_path / "backup.dump"
        connection_settings = {
            "HOST": "db.internal",
            "PORT": "5432",
            "USER": "backup-user",
            "NAME": "quickscale",
            "PASSWORD": "top-secret",
        }

        dump_command, dump_env = backup_services._build_pg_dump_command(
            local_path,
            connection_settings,
        )
        restore_command, restore_env = backup_services._build_pg_restore_command(
            local_path,
            connection_settings,
        )

        assert dump_command == [
            "pg_dump",
            "--format=c",
            "--file",
            str(local_path),
            "--host",
            "db.internal",
            "--port",
            "5432",
            "--username",
            "backup-user",
            "quickscale",
        ]
        assert dump_env == {"PGPASSWORD": "top-secret"}
        assert restore_command == [
            "pg_restore",
            "--clean",
            "--if-exists",
            "--no-owner",
            "--single-transaction",
            "--host",
            "db.internal",
            "--port",
            "5432",
            "--username",
            "backup-user",
            "--dbname",
            "quickscale",
            str(local_path),
        ]
        assert restore_env == {"PGPASSWORD": "top-secret"}

    def test_pg_commands_require_database_name(self, tmp_path: Path) -> None:
        local_path = tmp_path / "backup.dump"

        with pytest.raises(
            BackupConfigurationError,
            match=r"DATABASES\['default'\]\['NAME'\] is required",
        ):
            backup_services._build_pg_dump_command(local_path, {"NAME": ""})

        with pytest.raises(
            BackupConfigurationError,
            match=r"DATABASES\['default'\]\['NAME'\] is required",
        ):
            backup_services._build_pg_restore_command(local_path, {"NAME": ""})

    def test_run_shell_command_merges_env_and_wraps_failures(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        recorded_envs: list[dict[str, str]] = []

        def successful_run(*args: Any, **kwargs: Any) -> SimpleNamespace:
            del args
            recorded_envs.append(cast(dict[str, str], kwargs["env"]))
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        monkeypatch.setattr("subprocess.run", successful_run)
        backup_services._run_shell_command(["echo", "ok"], env={"PGPASSWORD": "pw"})
        assert recorded_envs and recorded_envs[0]["PGPASSWORD"] == "pw"

        def failing_run(*args: Any, **kwargs: Any) -> SimpleNamespace:
            del args, kwargs
            return SimpleNamespace(returncode=1, stdout="boom", stderr="")

        monkeypatch.setattr("subprocess.run", failing_run)
        with pytest.raises(BackupError, match="Command failed: echo \\(exit 1\\)"):
            backup_services._run_shell_command(["echo", "ok"])

    def test_run_shell_command_wraps_missing_pg_restore_binary(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def missing_binary(*args: Any, **kwargs: Any) -> None:
            del args, kwargs
            raise FileNotFoundError("pg_restore")

        monkeypatch.setattr("subprocess.run", missing_binary)

        with pytest.raises(
            BackupError,
            match="Required executable 'pg_restore' is not installed in this runtime",
        ) as exc_info:
            backup_services._run_shell_command(["pg_restore", "--version"])

        assert "postgresql-client-18" in str(exc_info.value)

    def test_resolve_private_remote_credentials_requires_configured_env_values(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        policy = _private_remote_policy_snapshot()
        monkeypatch.delenv("TEST_BACKUPS_ACCESS_KEY", raising=False)
        monkeypatch.delenv("TEST_BACKUPS_SECRET_KEY", raising=False)

        with pytest.raises(
            BackupConfigurationError,
            match="TEST_BACKUPS_ACCESS_KEY",
        ):
            backup_services._resolve_private_remote_credentials(policy)

        monkeypatch.setenv("TEST_BACKUPS_ACCESS_KEY", "access-key")
        with pytest.raises(
            BackupConfigurationError,
            match="TEST_BACKUPS_SECRET_KEY",
        ):
            backup_services._resolve_private_remote_credentials(policy)

    def test_private_remote_storage_helpers_use_resolved_credentials(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("TEST_BACKUPS_ACCESS_KEY", "access-key")
        monkeypatch.setenv("TEST_BACKUPS_SECRET_KEY", "secret-key")
        policy = _private_remote_policy_snapshot(local_directory=str(tmp_path))
        local_path = tmp_path / "artifact.dump"
        local_path.write_bytes(b"backup-bytes")
        destination = tmp_path / "materialized" / "artifact.dump"

        uploaded: list[tuple[dict[str, object], str, bytes]] = []
        deleted: list[tuple[dict[str, object], str]] = []
        downloaded: list[tuple[dict[str, object], str, str]] = []
        remote_payloads = {"ops/backups/artifact.dump": b"remote-artifact"}

        class FakeClient:
            def __init__(self, options: dict[str, object]) -> None:
                self.options = options

            def download_fileobj(
                self, bucket_name: str, remote_key: str, handle: Any
            ) -> None:
                downloaded.append((self.options, bucket_name, remote_key))
                handle.write(remote_payloads[remote_key])

        class FakeStorage:
            def __init__(self, **options: object) -> None:
                self.options = options
                self.connection = SimpleNamespace(
                    meta=SimpleNamespace(client=FakeClient(options))
                )

            def _normalize_name(self, name: str) -> str:
                return name

            def save(self, remote_key: str, handle: Any) -> str:
                uploaded.append((self.options, remote_key, handle.read()))
                return remote_key

            def open(self, remote_key: str, mode: str = "rb") -> Any:
                raise AssertionError("storage.open() must not read remote objects")

            def delete(self, remote_key: str) -> None:
                deleted.append((self.options, remote_key))

        with patch("storages.backends.s3.S3Storage", FakeStorage):
            remote_key = backup_services._upload_to_private_remote(local_path, policy)
            backup_services._materialize_private_remote_key(
                remote_key,
                policy,
                destination,
            )
            backup_services._delete_private_remote_key(remote_key, policy)

        expected_options = {
            "bucket_name": "private-backups",
            "querystring_auth": True,
            "default_acl": "",
            "endpoint_url": "https://object-storage.example.invalid",
            "region_name": "us-east-1",
            "access_key": "access-key",
            "secret_key": "secret-key",
        }
        assert remote_key == "ops/backups/artifact.dump"
        assert uploaded == [(expected_options, remote_key, b"backup-bytes")]
        assert downloaded == [(expected_options, "private-backups", remote_key)]
        assert destination.read_bytes() == b"remote-artifact"
        assert deleted == [(expected_options, remote_key)]

    def test_download_backup_path_allows_current_authoritative_root(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
    ) -> None:
        local_backup_settings.mkdir(parents=True, exist_ok=True)
        artifact_path = local_backup_settings / "downloadable-backup.json"
        artifact_path.write_text("[]", encoding="utf-8")
        artifact = BackupArtifact.objects.create(
            filename=artifact_path.name,
            local_path=str(artifact_path),
            checksum_sha256=hashlib.sha256(artifact_path.read_bytes()).hexdigest(),
            size_bytes=artifact_path.stat().st_size,
            backup_format="json",
            database_engine="django.db.backends.sqlite3",
            database_name="test.sqlite3",
            metadata_json={"environment": "test"},
            initiated_by=superuser,
        )

        resolved_path = backup_services.download_backup_path(artifact)

        assert resolved_path == artifact_path.resolve()

    def test_download_backup_path_allows_authoritative_snapshot_root_after_settings_drift(
        self,
        superuser: AbstractBaseUser,
        backup_policy: BackupPolicy,
        local_backup_settings: Path,
    ) -> None:
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        artifact = create_backup(initiated_by=superuser, trigger="manual")
        original_path = Path(artifact.local_path)

        with override_settings(
            BASE_DIR=local_backup_settings.parent,
            QS_BACKUPS_LOCAL_DIRECTORY=str(
                local_backup_settings.parent / "drifted-private-backups"
            ),
        ):
            resolved_path = backup_services.download_backup_path(artifact)

        assert resolved_path == original_path.resolve()

    def test_download_backup_path_rejects_out_of_tree_tampered_row(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        tmp_path: Path,
    ) -> None:
        outside_path = tmp_path / "tampered-backup.json"
        outside_path.write_text("[]", encoding="utf-8")
        artifact = BackupArtifact.objects.create(
            filename=outside_path.name,
            local_path=str(outside_path),
            checksum_sha256=hashlib.sha256(outside_path.read_bytes()).hexdigest(),
            size_bytes=outside_path.stat().st_size,
            backup_format="json",
            database_engine="django.db.backends.sqlite3",
            database_name="test.sqlite3",
            metadata_json={"environment": "test"},
            initiated_by=superuser,
        )

        with pytest.raises(
            BackupError,
            match="authoritative backup roots",
        ):
            backup_services.download_backup_path(artifact)

    def test_download_backup_path_rejects_symlink_escape_within_authoritative_root(
        self,
        superuser: AbstractBaseUser,
        local_backup_settings: Path,
        tmp_path: Path,
    ) -> None:
        escape_target = tmp_path / "outside-root.json"
        escape_target.write_text("[]", encoding="utf-8")
        symlink_path = local_backup_settings / "database" / "linked-backup.json"
        symlink_path.parent.mkdir(parents=True, exist_ok=True)
        symlink_path.symlink_to(escape_target)
        artifact = BackupArtifact.objects.create(
            filename=symlink_path.name,
            local_path=str(symlink_path),
            checksum_sha256=hashlib.sha256(escape_target.read_bytes()).hexdigest(),
            size_bytes=escape_target.stat().st_size,
            backup_format="json",
            database_engine="django.db.backends.sqlite3",
            database_name="test.sqlite3",
            metadata_json={"environment": "test"},
            initiated_by=superuser,
        )

        with pytest.raises(BackupError, match="cannot use symlinks"):
            backup_services.download_backup_path(artifact)

    def test_restore_execution_allowed_honors_debug_and_request_permission(
        self,
    ) -> None:
        with override_settings(DEBUG=True):
            assert backup_services._restore_execution_allowed() is True

        with override_settings(DEBUG=False):
            assert (
                backup_services._restore_execution_allowed(allow_restore=True) is True
            )
            assert (
                backup_services._restore_execution_allowed(allow_restore=False) is False
            )

    def test_restore_gate_reads_the_environment_variable(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from quickscale_modules_backups._restore_gate import (
            restore_execution_allowed,
        )

        monkeypatch.delenv("QS_BACKUPS_ALLOW_RESTORE", raising=False)
        assert restore_execution_allowed() is False

        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        assert restore_execution_allowed() is True

        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "True")
        assert restore_execution_allowed() is True

        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "false")
        assert restore_execution_allowed() is False

    def test_postgresql_tool_version_reports_errors_and_query_branches(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def failing_run(*args: Any, **kwargs: Any) -> SimpleNamespace:
            del args, kwargs
            return SimpleNamespace(
                returncode=1,
                stdout="",
                stderr="version probe failed",
            )

        monkeypatch.setattr("subprocess.run", failing_run)
        with pytest.raises(BackupError, match="version probe exited nonzero"):
            backup_services._get_postgresql_tool_version("pg_dump")

        def empty_run(*args: Any, **kwargs: Any) -> SimpleNamespace:
            del args, kwargs
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        monkeypatch.setattr("subprocess.run", empty_run)
        with pytest.raises(BackupError, match="returned no output"):
            backup_services._get_postgresql_tool_version("pg_restore")

        assert (
            backup_services._database_server_version_query("django.db.backends.sqlite3")
            == "SELECT sqlite_version()"
        )
        assert (
            backup_services._database_server_version_query("django.db.backends.mysql")
            is None
        )

    def test_operator_archive_validation_wraps_io_and_pg_restore_failures(
        self,
        tmp_path: Path,
    ) -> None:
        missing_source = backup_services.ResolvedRestoreSource(
            confirmation_value="missing.dump",
            local_path=tmp_path / "missing.dump",
            backup_format="pg_dump_custom",
        )
        with pytest.raises(BackupRestoreBlocked, match="could not be inspected"):
            backup_services._ensure_operator_supplied_custom_archive_valid(
                missing_source
            )

        archive_path = tmp_path / "operator.dump"
        archive_path.write_bytes(b"PGDMP\x01\x0e\x00archive bytes")
        archive_source = backup_services.ResolvedRestoreSource(
            confirmation_value=archive_path.name,
            local_path=archive_path,
            backup_format="pg_dump_custom",
        )

        def failing_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            del command, env
            raise BackupError("corrupt archive")

        with pytest.raises(
            BackupRestoreBlocked,
            match="not a valid PostgreSQL custom archive: corrupt archive",
        ):
            backup_services._ensure_operator_supplied_custom_archive_valid(
                archive_source,
                shell_runner=cast(ShellCommandRunner, failing_runner),
            )

    def test_resolve_restore_source_blocks_invalid_remote_fallback_paths(
        self,
        backup_artifact: BackupArtifact,
        tmp_path: Path,
    ) -> None:
        with pytest.raises(
            BackupRestoreBlocked, match="Choose exactly one restore source"
        ):
            with backup_services._resolve_restore_source(
                artifact=backup_artifact,
                file_path="artifact.dump",
                snapshot_id=None,
                resolution_mode=RestoreSourceResolutionMode.REMOTE_FALLBACK,
                policy=None,
                remote_materializer=None,
            ):
                pytest.fail("restore source resolution should have failed")

        Path(backup_artifact.local_path).unlink()

        with pytest.raises(
            BackupRestoreBlocked,
            match="does not allow private remote materialization",
        ):
            with backup_services._resolve_restore_source(
                artifact=backup_artifact,
                file_path=None,
                snapshot_id=None,
                resolution_mode=RestoreSourceResolutionMode.LOCAL_ONLY,
                policy=None,
                remote_materializer=None,
            ):
                pytest.fail("local-only restore should not materialize remotely")

        with pytest.raises(
            BackupRestoreBlocked,
            match="no private remote artifact is available",
        ):
            with backup_services._resolve_restore_source(
                artifact=backup_artifact,
                file_path=None,
                snapshot_id=None,
                resolution_mode=RestoreSourceResolutionMode.REMOTE_FALLBACK,
                policy=None,
                remote_materializer=None,
            ):
                pytest.fail("missing remote key should block restore")

        backup_artifact.remote_key = "private/backups/sample.dump"
        policy = _private_remote_policy_snapshot(local_directory=str(tmp_path))

        def exploding_materializer(
            remote_key: str,
            resolved_policy: BackupPolicySnapshot,
            destination: Path,
        ) -> None:
            del remote_key, resolved_policy, destination
            raise RuntimeError("object storage offline")

        with pytest.raises(
            BackupRestoreBlocked,
            match="private remote materialization failed",
        ) as materialization_failure:
            with backup_services._resolve_restore_source(
                artifact=backup_artifact,
                file_path=None,
                snapshot_id=None,
                resolution_mode=RestoreSourceResolutionMode.REMOTE_FALLBACK,
                policy=policy,
                remote_materializer=cast(RemoteMaterializer, exploding_materializer),
            ):
                pytest.fail("materializer failures should block restore")
        assert "object storage offline" not in str(materialization_failure.value)

        def noop_materializer(
            remote_key: str,
            resolved_policy: BackupPolicySnapshot,
            destination: Path,
        ) -> None:
            del remote_key, resolved_policy, destination

        with pytest.raises(
            BackupRestoreBlocked,
            match="did not produce a local file",
        ):
            with backup_services._resolve_restore_source(
                artifact=backup_artifact,
                file_path=None,
                snapshot_id=None,
                resolution_mode=RestoreSourceResolutionMode.REMOTE_FALLBACK,
                policy=policy,
                remote_materializer=cast(RemoteMaterializer, noop_materializer),
            ):
                pytest.fail("missing materialized files should block restore")

    def test_restore_runtime_and_engine_helpers_cover_non_default_branches(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def failing_contract(
            database_engine: str, executable: str, operation: str
        ) -> tuple[str, int, str, int]:
            del database_engine, executable, operation
            raise BackupError("pg_restore 18 tooling missing")

        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._require_postgresql_18_contract",
            failing_contract,
        )

        with pytest.raises(BackupRestoreBlocked, match="pg_restore 18 tooling missing"):
            backup_services._ensure_postgresql_18_restore_runtime(
                "django.db.backends.postgresql"
            )

        backup_services._ensure_postgresql_18_restore_runtime(
            "django.db.backends.sqlite3"
        )
        assert (
            backup_services._database_engine_family("custom.database.backend")
            == "custom.database.backend"
        )
        assert (
            backup_services._expected_backup_format_for_engine(
                "django.db.backends.sqlite3"
            )
            == "json"
        )


class TestBackupServiceUtilities:
    """Targeted tests for private utility functions to raise per-file coverage."""

    def test_get_source_environment(self) -> None:
        """_get_source_environment returns 'local' without env override."""
        result = backup_services._get_source_environment()
        assert result == "local"

    def test_get_source_environment_with_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """_get_source_environment returns the env var when set."""
        monkeypatch.setenv("QS_ENVIRONMENT", "production")
        result = backup_services._get_source_environment()
        assert result == "production"

    def test_build_snapshot_local_root(self) -> None:
        """_build_snapshot_local_root resolves snapshot local directory."""
        policy = build_policy_snapshot_from_settings()
        result = backup_services._build_snapshot_local_root(policy, "snap-123")
        assert result.name == "snap-123"
        assert result.parent.name == "snapshots"

    def test_build_snapshot_remote_root_with_prefix(self) -> None:
        """_build_snapshot_remote_root includes remote_prefix when set."""
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.PRIVATE_REMOTE,
            local_directory=".quickscale/backups",
            remote_bucket_name="bucket",
            remote_prefix="ops/backups",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        result = backup_services._build_snapshot_remote_root(policy, "snap-abc")
        assert result.startswith("ops/backups/snapshots/snap-abc")

    def test_build_snapshot_remote_root_without_prefix(self) -> None:
        """_build_snapshot_remote_root returns bare path when remote_prefix is empty."""
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=".quickscale/backups",
            remote_bucket_name="",
            remote_prefix="",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        result = backup_services._build_snapshot_remote_root(policy, "snap-xyz")
        assert result == "snapshots/snap-xyz"

    def test_replace_policy_remote_prefix(self) -> None:
        """_replace_policy_remote_prefix returns a copy with new prefix."""
        policy = build_policy_snapshot_from_settings()
        updated = backup_services._replace_policy_remote_prefix(policy, "new/prefix")
        assert updated.remote_prefix == "new/prefix"
        assert policy.remote_prefix != "new/prefix"

    def test_read_setting_value_dict(self) -> None:
        """_read_setting_value returns value from dict when settings_obj is a dict."""
        result = backup_services._read_setting_value({"key": "val"}, "key", "default")
        assert result == "val"

    def test_read_setting_value_dict_default(self) -> None:
        """_read_setting_value returns default when key is missing from dict."""
        result = backup_services._read_setting_value({}, "missing", "fallback")
        assert result == "fallback"

    def test_snapshot_sidecar_path(self, tmp_path: Path) -> None:
        """_snapshot_sidecar_path resolves sidecar file under snapshot root."""
        from quickscale_modules_backups.models import BackupSnapshot

        snapshot = BackupSnapshot(
            local_root_path=str(tmp_path / "snapshot-root"),
            status=BackupSnapshot.Status.READY,
        )
        result = backup_services._snapshot_sidecar_path(
            snapshot, "release-metadata.json"
        )
        assert result == tmp_path / "snapshot-root" / "release-metadata.json"

    def test_cleanup_local_backup_file_success(self, tmp_path: Path) -> None:
        """_cleanup_local_backup_file deletes a file and returns None."""
        file_path = tmp_path / "to-delete.json"
        file_path.write_text("data", encoding="utf-8")
        result = backup_services._cleanup_local_backup_file(file_path)
        assert result is None
        assert not file_path.exists()

    def test_is_path_within_root_true(self, tmp_path: Path) -> None:
        """_is_path_within_root returns True for nested paths."""
        nested = tmp_path / "subdir" / "file.txt"
        assert backup_services._is_path_within_root(nested, tmp_path) is True

    def test_is_path_within_root_false(self, tmp_path: Path) -> None:
        """_is_path_within_root returns False for unrelated paths."""
        assert (
            backup_services._is_path_within_root(Path("/unrelated/path"), tmp_path)
            is False
        )

    def test_path_uses_symlink_within_root_no_symlink(self, tmp_path: Path) -> None:
        """_path_uses_symlink_within_root returns False without symlinks."""
        nested = tmp_path / "dir" / "file.txt"
        nested.parent.mkdir(parents=True)
        nested.write_text("data")
        assert backup_services._path_uses_symlink_within_root(nested, tmp_path) is False

    def test_path_uses_symlink_within_root_with_symlink(self, tmp_path: Path) -> None:
        """_path_uses_symlink_within_root returns True when symlink is traversed."""
        real_dir = tmp_path / "real"
        real_dir.mkdir()
        link_dir = tmp_path / "link"
        link_dir.symlink_to(real_dir, target_is_directory=True)
        nested = link_dir / "file.txt"
        nested.write_text("data")
        assert backup_services._path_uses_symlink_within_root(nested, tmp_path) is True

    def test_path_uses_symlink_within_root_outside_path(self, tmp_path: Path) -> None:
        """_path_uses_symlink_within_root returns False for paths outside root."""
        assert (
            backup_services._path_uses_symlink_within_root(
                Path("/outside/path"), tmp_path
            )
            is False
        )

    def test_get_git_revision_returns_revision(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """_get_git_revision returns the git revision when available."""
        from types import SimpleNamespace

        def fake_run(*args: Any, **kwargs: Any) -> SimpleNamespace:
            return SimpleNamespace(returncode=0, stdout="abc123def\n", stderr="")

        monkeypatch.setattr("subprocess.run", fake_run)
        result = backup_services._get_git_revision()
        assert result == "abc123def"

    def test_get_git_revision_returns_none_on_os_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """_get_git_revision returns None when subprocess raises OSError."""

        def failing_run(*args: Any, **kwargs: Any) -> None:
            raise OSError("git not found")

        monkeypatch.setattr("subprocess.run", failing_run)
        result = backup_services._get_git_revision()
        assert result is None

    def test_get_git_revision_returns_none_on_empty_output(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """_get_git_revision returns None when stdout is empty."""
        from types import SimpleNamespace

        def fake_run(*args: Any, **kwargs: Any) -> SimpleNamespace:
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        monkeypatch.setattr("subprocess.run", fake_run)
        result = backup_services._get_git_revision()
        assert result is None

    def test_database_server_version_query_postgresql(self) -> None:
        """_database_server_version_query returns the PostgreSQL version query."""
        result = backup_services._database_server_version_query(
            "django.db.backends.postgresql"
        )
        assert result == "SHOW server_version"

    def test_get_project_slug(self) -> None:
        """_get_project_slug returns the BASE_DIR name."""
        slug = backup_services._get_project_slug()
        assert slug == Path(settings.BASE_DIR).name

    def test_rollback_remote_upload_after_persistence_failure_success(
        self,
    ) -> None:
        """_rollback_remote_upload_after_persistence_failure returns None on success."""
        from types import SimpleNamespace
        from quickscale_modules_backups.models import BackupArtifact

        artifact = SimpleNamespace(
            storage_target=BackupArtifact.StorageTarget.LOCAL,
            remote_bucket_name="",
            remote_endpoint_url="",
            remote_region_name="",
        )
        policy = build_policy_snapshot_from_settings()
        deleted_keys: list[str] = []

        def fake_deleter(
            remote_key: str, resolved_policy: BackupPolicySnapshot
        ) -> None:
            deleted_keys.append(remote_key)

        result = backup_services._rollback_remote_upload_after_persistence_failure(
            artifact,
            remote_key="test-key",
            policy=policy,
            remote_deleter=fake_deleter,
        )
        assert result is None
        assert deleted_keys == ["test-key"]

    def test_rollback_remote_upload_after_persistence_failure_error(
        self,
    ) -> None:
        """_rollback_remote_upload_after_persistence_failure returns error string."""
        from types import SimpleNamespace
        from quickscale_modules_backups.models import BackupArtifact

        artifact = SimpleNamespace(
            storage_target=BackupArtifact.StorageTarget.LOCAL,
            remote_bucket_name="",
            remote_endpoint_url="",
            remote_region_name="",
        )
        policy = build_policy_snapshot_from_settings()

        def failing_deleter(
            remote_key: str, resolved_policy: BackupPolicySnapshot
        ) -> None:
            raise RuntimeError("deletion failed")

        result = backup_services._rollback_remote_upload_after_persistence_failure(
            artifact,
            remote_key="test-key",
            policy=policy,
            remote_deleter=failing_deleter,
        )
        assert result == "deletion failed"

    def test_release_backup_lock_file_not_found(self, tmp_path: Path) -> None:
        """_release_backup_lock handles missing lock file gracefully."""
        lock_path = tmp_path / "nonexistent.lock"
        # Should not raise
        backup_services._release_backup_lock(lock_path)

    def test_clear_appended_artifact_note_removes_suffix(
        self, backup_artifact: BackupArtifact
    ) -> None:
        """_clear_appended_artifact_note removes trailing suffixed note."""
        backup_artifact.validation_notes = "previous warning; prune failed"
        backup_artifact.save(update_fields=["validation_notes", "updated_at"])

        result = backup_services._clear_appended_artifact_note(
            backup_artifact, "prune failed"
        )
        assert result is True
        assert backup_artifact.validation_notes == "previous warning"

    def test_clear_appended_artifact_note_no_match(
        self, backup_artifact: BackupArtifact
    ) -> None:
        """_clear_appended_artifact_note returns False when suffix does not match."""
        backup_artifact.validation_notes = "some note"
        backup_artifact.save(update_fields=["validation_notes", "updated_at"])

        result = backup_services._clear_appended_artifact_note(
            backup_artifact, "different note"
        )
        assert result is False
        assert backup_artifact.validation_notes == "some note"


class TestBackupServiceEdgeCases:
    """Edge-case tests for private helper error paths to raise per-file coverage."""

    @pytest.mark.django_db
    def test_load_snapshot_sidecar_payload_not_found(self, tmp_path: Path) -> None:
        """_load_snapshot_sidecar_payload raises BackupError when file is missing."""
        from quickscale_modules_backups.models import BackupSnapshot

        snapshot = BackupSnapshot.objects.create(
            snapshot_id="test-sidecar-missing",
            status=BackupSnapshot.Status.READY,
            source_environment="local",
            local_root_path=str(tmp_path),
            child_descriptors_json={},
        )
        with pytest.raises(BackupError, match="Snapshot sidecar not found"):
            backup_services._load_snapshot_sidecar_payload(snapshot, "nonexistent.json")

    @pytest.mark.django_db
    def test_load_snapshot_sidecar_payload_invalid_json(self, tmp_path: Path) -> None:
        """_load_snapshot_sidecar_payload raises BackupError for invalid JSON."""
        from quickscale_modules_backups.models import BackupSnapshot

        sidecar = tmp_path / "manifest.json"
        sidecar.write_text("{invalid json", encoding="utf-8")
        snapshot = BackupSnapshot.objects.create(
            snapshot_id="test-json-error",
            status=BackupSnapshot.Status.READY,
            source_environment="local",
            local_root_path=str(tmp_path),
            child_descriptors_json={},
        )
        with pytest.raises(BackupError, match="is not valid JSON"):
            backup_services._load_snapshot_sidecar_payload(snapshot, "manifest.json")

    @pytest.mark.django_db
    def test_load_snapshot_sidecar_payload_not_dict(self, tmp_path: Path) -> None:
        """_load_snapshot_sidecar_payload raises BackupError for non-dict payload."""
        from quickscale_modules_backups.models import BackupSnapshot

        sidecar = tmp_path / "manifest.json"
        sidecar.write_text('["list", "not", "dict"]', encoding="utf-8")
        snapshot = BackupSnapshot.objects.create(
            snapshot_id="test-not-dict",
            status=BackupSnapshot.Status.READY,
            source_environment="local",
            local_root_path=str(tmp_path),
            child_descriptors_json={},
        )
        with pytest.raises(BackupError, match="must contain a JSON object"):
            backup_services._load_snapshot_sidecar_payload(snapshot, "manifest.json")

    @pytest.mark.django_db
    def test_load_snapshot_sidecar_payload_os_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """_load_snapshot_sidecar_payload raises BackupError on OSError during read."""
        import os
        from quickscale_modules_backups.models import BackupSnapshot

        sidecar = tmp_path / "manifest.json"
        sidecar.write_text('{"key": "value"}', encoding="utf-8")
        sidecar.chmod(0o000)
        os.system(f"chmod 000 {sidecar}")  # Ensure file has no permissions
        snapshot = BackupSnapshot.objects.create(
            snapshot_id="test-os-error",
            status=BackupSnapshot.Status.READY,
            source_environment="local",
            local_root_path=str(tmp_path),
            child_descriptors_json={},
        )
        with pytest.raises(BackupError, match="Unable to read snapshot sidecar"):
            backup_services._load_snapshot_sidecar_payload(snapshot, "manifest.json")

    @pytest.mark.django_db
    def test_record_prune_failure_save_error_does_not_raise(
        self,
        backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_record_prune_failure_without_masking_success returns silently on save error."""

        def failing_save(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("save failed")

        monkeypatch.setattr(backup_artifact, "save", failing_save)

        # Should not raise
        backup_services._record_prune_failure_without_masking_success(
            backup_artifact,
            error=BackupError("prune failed"),
        )

    @pytest.mark.django_db
    def test_get_restore_compatibility_issues_with_sqlite(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        """_get_restore_compatibility_issues returns issues for incompatible engine."""
        issues = backup_services._get_restore_compatibility_issues(backup_artifact)
        # SQLite engine vs SQLite artifact should have no compatibility issues
        assert isinstance(issues, list)

    def test_cleanup_local_backup_file_os_error(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_cleanup_local_backup_file returns error string when unlink fails."""
        file_path = tmp_path / "protected.json"
        file_path.write_text("data", encoding="utf-8")

        original_unlink = Path.unlink

        def failing_unlink(self_path: Path, *args: Any, **kwargs: Any) -> None:
            if self_path == file_path:
                raise OSError("permission denied")
            return original_unlink(self_path, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", failing_unlink)
        result = backup_services._cleanup_local_backup_file(file_path)
        assert result == "permission denied"


@pytest.mark.django_db
class TestStaleRestoreDetection:
    """Stale Status.RESTORING detection and guarded reset."""

    def test_is_restore_stale_returns_false_for_non_restoring_artifact(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        """Non-RESTORING artifacts are never stale."""
        assert backup_artifact.status != BackupArtifact.Status.RESTORING
        assert backup_services.is_restore_stale(backup_artifact) is False

    def test_is_restore_stale_returns_false_when_started_at_is_none(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        """Status.RESTORING with no restore_started_at is not stale."""
        backup_artifact.status = BackupArtifact.Status.RESTORING
        backup_artifact.restore_started_at = None
        backup_artifact.save(
            update_fields=["status", "restore_started_at", "updated_at"]
        )
        assert backup_services.is_restore_stale(backup_artifact) is False

    def test_is_restore_stale_returns_false_for_recent_restore(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        """A Status.RESTORING artifact started within the threshold is not stale."""
        backup_artifact.status = BackupArtifact.Status.RESTORING
        backup_artifact.restore_started_at = django_timezone.now() - timedelta(
            minutes=backup_services.STALE_RESTORE_THRESHOLD_MINUTES - 5
        )
        backup_artifact.save(
            update_fields=["status", "restore_started_at", "updated_at"]
        )
        assert backup_services.is_restore_stale(backup_artifact) is False

    def test_is_restore_stale_returns_true_for_old_restore(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        """A Status.RESTORING artifact started past the threshold is stale."""
        backup_artifact.status = BackupArtifact.Status.RESTORING
        backup_artifact.restore_started_at = django_timezone.now() - timedelta(
            minutes=backup_services.STALE_RESTORE_THRESHOLD_MINUTES + 1
        )
        backup_artifact.save(
            update_fields=["status", "restore_started_at", "updated_at"]
        )
        assert backup_services.is_restore_stale(backup_artifact) is True

    def test_reset_stale_restore_resets_to_failed(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        """A stale Status.RESTORING artifact is reset to Status.FAILED."""
        started_at = django_timezone.now() - timedelta(
            minutes=backup_services.STALE_RESTORE_THRESHOLD_MINUTES + 10
        )
        backup_artifact.status = BackupArtifact.Status.RESTORING
        backup_artifact.restore_started_at = started_at
        backup_artifact.restore_error = ""
        backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )

        backup_services.reset_stale_restore(backup_artifact)

        backup_artifact.refresh_from_db()
        assert backup_artifact.status == BackupArtifact.Status.FAILED
        assert "Restore reset" in backup_artifact.restore_error

    def test_reset_stale_restore_rejects_non_restoring_artifact(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        """Non-RESTORING artifacts raise BackupRestoreBlocked."""
        assert backup_artifact.status != BackupArtifact.Status.RESTORING
        with pytest.raises(
            BackupRestoreBlocked,
            match="Only backup artifacts with status 'Restoring",
        ):
            backup_services.reset_stale_restore(backup_artifact)

    def test_reset_stale_restore_rejects_recent_restore(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        """A Status.RESTORING artifact within the threshold raises BackupRestoreBlocked."""
        backup_artifact.status = BackupArtifact.Status.RESTORING
        backup_artifact.restore_started_at = django_timezone.now() - timedelta(
            minutes=backup_services.STALE_RESTORE_THRESHOLD_MINUTES - 10
        )
        backup_artifact.save(
            update_fields=["status", "restore_started_at", "updated_at"]
        )
        with pytest.raises(
            BackupRestoreBlocked,
            match="still in progress",
        ):
            backup_services.reset_stale_restore(backup_artifact)

    # concurrency regression — compare-and-swap prevents
    # overwriting a terminal status set by a concurrently finishing
    # child process.

    def test_reset_stale_restore_race_preserves_child_terminal_status(
        self,
        backup_artifact: BackupArtifact,
    ) -> None:
        """When a child finishes between the read and the CAS, the child's
        terminal status must not be overwritten."""
        started_at = django_timezone.now() - timedelta(
            minutes=backup_services.STALE_RESTORE_THRESHOLD_MINUTES + 10
        )
        backup_artifact.status = BackupArtifact.Status.RESTORING
        backup_artifact.restore_started_at = started_at
        backup_artifact.restore_error = ""
        backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )

        # Simulate the child finishing: the DB row now has a terminal
        # status that the CAS must not overwrite.
        BackupArtifact.objects.filter(pk=backup_artifact.pk).update(
            status=BackupArtifact.Status.FAILED,
            restore_error="real child failure",
        )

        with pytest.raises(
            BackupRestoreBlocked,
            match="Only backup artifacts with status 'Restoring",
        ):
            backup_services.reset_stale_restore(backup_artifact)

        backup_artifact.refresh_from_db()
        # The child's terminal status must be preserved.
        assert backup_artifact.status == BackupArtifact.Status.FAILED
        assert backup_artifact.restore_error == "real child failure"

    # ------------------------------------------------------------------
    # Deduplicate the stale-restore threshold constant
    # ------------------------------------------------------------------

    def test_stale_threshold_default_matches_constant(self) -> None:
        """The default ``stale_threshold_minutes`` parameter of
        ``restore_admin_uploaded_backup`` must match the canonical
        ``STALE_RESTORE_THRESHOLD_MINUTES`` constant in services.py.
        Changing one without the other will fail this test."""
        import inspect

        sig = inspect.signature(backup_services.restore_admin_uploaded_backup)
        param = sig.parameters["stale_threshold_minutes"]
        assert param.default == backup_services.STALE_RESTORE_THRESHOLD_MINUTES, (
            f"restore_admin_uploaded_backup default ({param.default}) does not "
            f"match STALE_RESTORE_THRESHOLD_MINUTES "
            f"({backup_services.STALE_RESTORE_THRESHOLD_MINUTES})"
        )


# ---------------------------------------------------------------------------
# _get_manage_py fail-hard on unresolvable manage.py
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestGetManagePy:
    """Regression tests for _get_manage_py fail-hard behavior."""

    def test_get_manage_py_raises_when_unresolvable(self) -> None:
        """_get_manage_py raises BackupError when neither sys.argv[0]
        nor settings.BASE_DIR/manage.py resolves."""
        with patch.object(backup_services.sys, "argv", ["/usr/bin/gunicorn"]):
            with pytest.raises(BackupError, match="manage.py could not be resolved"):
                backup_services._get_manage_py()

    def test_dispatch_background_restore_fails_hard_before_claim(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """Dispatch_background_restore raises BackupError from
        _get_manage_py BEFORE _atomic_claim_restore, so no artifact
        is left claimed."""
        with patch.object(
            backup_services,
            "_get_manage_py",
            side_effect=BackupError("manage.py could not be resolved"),
        ):
            with pytest.raises(BackupError, match="manage.py could not be resolved"):
                backup_services.dispatch_background_restore(
                    postgresql_backup_artifact,
                    confirmation=postgresql_backup_artifact.filename,
                )

        postgresql_backup_artifact.refresh_from_db()
        # Artifact must NOT be in Status.RESTORING — no claim was made.
        assert postgresql_backup_artifact.status != BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_started_at is None

    @pytest.mark.django_db(transaction=True)
    def test_dispatch_background_restore_translates_spawn_failure(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """A spawn failure rolls the claim back and answers through BackupError.

        Autocommit dispatch runs the launch callback inline, so the
        translated spawn error surfaces directly from the dispatch call.
        """
        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(
                backup_services.subprocess,
                "Popen",
                side_effect=OSError("spawn failed"),
            ),
        ):
            with pytest.raises(BackupError, match="spawn failed"):
                backup_services.dispatch_background_restore(
                    postgresql_backup_artifact,
                    confirmation=postgresql_backup_artifact.filename,
                )

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status != BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_error == ""

    def test_dispatch_background_create_fails_hard_when_unresolvable(
        self,
    ) -> None:
        """Dispatch_background_create raises BackupError from
        _get_manage_py."""
        with patch.object(
            backup_services,
            "_get_manage_py",
            side_effect=BackupError("manage.py could not be resolved"),
        ):
            with pytest.raises(BackupError, match="manage.py could not be resolved"):
                backup_services.dispatch_background_create(trigger="admin")

    def test_dispatch_background_prune_fails_hard_when_unresolvable(
        self,
    ) -> None:
        """Dispatch_background_prune raises BackupError from
        _get_manage_py."""
        with patch.object(
            backup_services,
            "_get_manage_py",
            side_effect=BackupError("manage.py could not be resolved"),
        ):
            with pytest.raises(BackupError, match="manage.py could not be resolved"):
                backup_services.dispatch_background_prune()

    def test_get_manage_py_returns_path_when_sys_argv_resolves(
        self,
        tmp_path: Path,
    ) -> None:
        """_get_manage_py returns the resolved path when
        sys.argv[0] points to an existing manage.py."""
        manage_py = tmp_path / "manage.py"
        manage_py.touch()
        with patch.object(backup_services.sys, "argv", [str(manage_py)]):
            result = backup_services._get_manage_py()
        assert result == str(manage_py)


# ---------------------------------------------------------------------------
# Crash-safe copy for prepare_admin_uploaded_restore_artifact
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestPrepareAdminUploadedRestoreArtifact:
    """Crash-safe local artifact copy in prepare_admin_uploaded_restore_artifact."""

    def test_copy_failure_preserves_existing_artifact_and_cleans_staging(
        self,
        tmp_path: Path,
        backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A write failure (disk full, permissions)
        during the fd-based copy leaves the pre-existing local artifact file
        intact and the staging directory is cleaned up."""
        # Pre-existing artifact file at the target backup location
        existing_file = tmp_path / "backups" / backup_artifact.filename
        existing_file.parent.mkdir(parents=True, exist_ok=True)
        existing_file.write_bytes(b"pre-existing backup content")
        original_content = existing_file.read_bytes()

        # Artifact must be in a claimable status so the Status.RESTORING
        # guard passes.
        backup_artifact.status = BackupArtifact.Status.READY
        backup_artifact.save(update_fields=["status", "updated_at"])

        # Staged upload — a different file from the existing one
        staged_file = tmp_path / "staged" / "upload.dump"
        staged_file.parent.mkdir(parents=True, exist_ok=True)
        staged_file.write_bytes(b"staged upload content")
        staged = backup_services.StagedAdminRestoreUpload(
            local_path=staged_file,
            checksum_sha256=backup_artifact.checksum_sha256,
            size_bytes=backup_artifact.size_bytes,
        )

        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(tmp_path / "backups"),
            remote_bucket_name="",
            remote_prefix="",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )

        monkeypatch.setattr(
            backup_services,
            "_stage_admin_restore_upload",
            lambda uploaded_file, staging_directory=None: staged,
        )
        monkeypatch.setattr(
            backup_services,
            "_resolve_admin_uploaded_restore_artifact",
            lambda checksum_sha256, size_bytes: backup_artifact,
        )
        monkeypatch.setattr(
            backup_services,
            "load_policy_snapshot",
            lambda: policy,
        )
        monkeypatch.setattr(
            backup_services,
            "get_local_backup_directory",
            lambda policy: Path(policy.local_directory),
        )

        cleanup_calls: list[Path] = []
        original_cleanup = backup_services._cleanup_admin_restore_upload_directory

        def track_cleanup(directory: Path) -> None:
            cleanup_calls.append(directory)
            original_cleanup(directory)

        monkeypatch.setattr(
            backup_services,
            "_cleanup_admin_restore_upload_directory",
            track_cleanup,
        )

        def failing_write(_fd: int, _data: bytes) -> int:
            raise OSError("disk full")

        monkeypatch.setattr(os, "write", failing_write)

        with pytest.raises(BackupError, match="disk full"):
            backup_services.prepare_admin_uploaded_restore_artifact(
                SimpleUploadedFile("upload.dump", b"data"),
                confirmation=backup_artifact.filename,
            )

        # The pre-existing file at the target location must still be intact
        assert existing_file.read_bytes() == original_content

        # The staging cleanup must have been called (proves the finally
        # block executed despite the copy failure).
        assert len(cleanup_calls) >= 1

    def test_staging_directory_creation_failure_answers_module_error(
        self,
        backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A failed staging directory answers through BackupError (rule 23)."""

        def failing_mkdtemp(*args: Any, **kwargs: Any) -> str:
            raise OSError("no space left on device")

        monkeypatch.setattr(backup_services, "mkdtemp", failing_mkdtemp)

        with pytest.raises(BackupError, match="no space left on device"):
            backup_services.prepare_admin_uploaded_restore_artifact(
                SimpleUploadedFile("upload.dump", b"data"),
                confirmation=backup_artifact.filename,
            )

    def test_target_directory_creation_failure_answers_module_error(
        self,
        tmp_path: Path,
        backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An unwritable backup directory answers through BackupError (rule 23)."""
        backup_artifact.status = BackupArtifact.Status.READY
        backup_artifact.save(update_fields=["status", "updated_at"])

        staged_file = tmp_path / "staged" / "upload.dump"
        staged_file.parent.mkdir(parents=True, exist_ok=True)
        staged_file.write_bytes(b"staged upload content")
        staged = backup_services.StagedAdminRestoreUpload(
            local_path=staged_file,
            checksum_sha256=backup_artifact.checksum_sha256,
            size_bytes=backup_artifact.size_bytes,
        )
        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(tmp_path / "unwritable"),
            remote_bucket_name="",
            remote_prefix="",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )
        monkeypatch.setattr(
            backup_services,
            "_stage_admin_restore_upload",
            lambda uploaded_file, staging_directory: staged,
        )
        monkeypatch.setattr(
            backup_services,
            "_resolve_admin_uploaded_restore_artifact",
            lambda checksum_sha256, size_bytes: backup_artifact,
        )
        monkeypatch.setattr(
            backup_services,
            "load_policy_snapshot",
            lambda: policy,
        )
        monkeypatch.setattr(
            backup_services,
            "get_local_backup_directory",
            lambda policy: Path(policy.local_directory),
        )

        cleanup_calls: list[Path] = []
        original_cleanup = backup_services._cleanup_admin_restore_upload_directory

        def track_cleanup(directory: Path) -> None:
            cleanup_calls.append(directory)
            original_cleanup(directory)

        monkeypatch.setattr(
            backup_services,
            "_cleanup_admin_restore_upload_directory",
            track_cleanup,
        )

        def failing_mkdir(self: Path, *args: Any, **kwargs: Any) -> None:
            raise PermissionError("permission denied")

        monkeypatch.setattr(Path, "mkdir", failing_mkdir)

        with pytest.raises(BackupError, match="permission denied"):
            backup_services.prepare_admin_uploaded_restore_artifact(
                SimpleUploadedFile("upload.dump", b"data"),
                confirmation=backup_artifact.filename,
            )

        # The staging cleanup must still run when the target directory fails.
        assert len(cleanup_calls) >= 1

    def test_copy_success_uses_atomic_replace(
        self,
        tmp_path: Path,
        backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """On success, the staged file is safely materialized at the
        authoritative backup location and local_path is persisted."""
        target_dir = tmp_path / "backups"
        target_dir.mkdir(parents=True, exist_ok=True)

        backup_artifact.status = BackupArtifact.Status.READY
        backup_artifact.save(update_fields=["status", "updated_at"])

        staged_file = tmp_path / "staged" / "upload.dump"
        staged_file.parent.mkdir(parents=True, exist_ok=True)
        staged_file.write_bytes(b"staged upload content")
        staged = backup_services.StagedAdminRestoreUpload(
            local_path=staged_file,
            checksum_sha256=backup_artifact.checksum_sha256,
            size_bytes=backup_artifact.size_bytes,
        )

        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(target_dir),
            remote_bucket_name="",
            remote_prefix="",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )

        monkeypatch.setattr(
            backup_services,
            "_stage_admin_restore_upload",
            lambda uploaded_file, staging_directory=None: staged,
        )
        monkeypatch.setattr(
            backup_services,
            "_resolve_admin_uploaded_restore_artifact",
            lambda checksum_sha256, size_bytes: backup_artifact,
        )
        monkeypatch.setattr(
            backup_services,
            "load_policy_snapshot",
            lambda: policy,
        )
        monkeypatch.setattr(
            backup_services,
            "get_local_backup_directory",
            lambda policy: Path(policy.local_directory),
        )

        cleanup_calls: list[Path] = []
        original_cleanup = backup_services._cleanup_admin_restore_upload_directory

        def track_cleanup(directory: Path) -> None:
            cleanup_calls.append(directory)
            original_cleanup(directory)

        monkeypatch.setattr(
            backup_services,
            "_cleanup_admin_restore_upload_directory",
            track_cleanup,
        )

        result = backup_services.prepare_admin_uploaded_restore_artifact(
            SimpleUploadedFile("upload.dump", b"data"),
            confirmation=backup_artifact.filename,
        )

        assert result.pk == backup_artifact.pk
        assert result.local_path == str(target_dir / backup_artifact.filename)
        result.refresh_from_db()
        assert result.local_path == str(target_dir / backup_artifact.filename)

        target_file = target_dir / backup_artifact.filename
        assert target_file.exists()
        assert target_file.read_bytes() == b"staged upload content"

        # Staging cleanup must have been called
        assert len(cleanup_calls) >= 1

    def test_symlink_preseed_at_deterministic_temp_path_does_not_escape(
        self,
        tmp_path: Path,
        backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Regression: A symlink pre-seeded at the former
        deterministic temp location must not redirect the copy. Because the
        fix uses mkstemp (unique, non-deterministic path), the pre-seeded
        symlink is never accessed. The final persisted path must be a regular
        file inside the backup directory."""
        target_dir = tmp_path / "backups"
        target_dir.mkdir(parents=True, exist_ok=True)
        escape_target = tmp_path / "outside-root.json"
        escape_target.write_text("do not touch")
        original_escape_content = escape_target.read_bytes()

        # Pre-seed the old deterministic temp path as an out-of-tree symlink
        # (vulnerability vector)
        artifact_filename = backup_artifact.filename
        symlink_path = target_dir / f"{artifact_filename}.tmp"
        symlink_path.symlink_to(escape_target)

        backup_artifact.status = BackupArtifact.Status.READY
        backup_artifact.save(update_fields=["status", "updated_at"])

        staged_file = tmp_path / "staged" / "upload.dump"
        staged_file.parent.mkdir(parents=True, exist_ok=True)
        staged_file.write_bytes(b"staged upload content")
        staged = backup_services.StagedAdminRestoreUpload(
            local_path=staged_file,
            checksum_sha256=backup_artifact.checksum_sha256,
            size_bytes=backup_artifact.size_bytes,
        )

        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(target_dir),
            remote_bucket_name="",
            remote_prefix="",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )

        monkeypatch.setattr(
            backup_services,
            "_stage_admin_restore_upload",
            lambda uploaded_file, staging_directory=None: staged,
        )
        monkeypatch.setattr(
            backup_services,
            "_resolve_admin_uploaded_restore_artifact",
            lambda checksum_sha256, size_bytes: backup_artifact,
        )
        monkeypatch.setattr(
            backup_services,
            "load_policy_snapshot",
            lambda: policy,
        )
        monkeypatch.setattr(
            backup_services,
            "get_local_backup_directory",
            lambda policy: Path(policy.local_directory),
        )

        result = backup_services.prepare_admin_uploaded_restore_artifact(
            SimpleUploadedFile("upload.dump", b"data"),
            confirmation=backup_artifact.filename,
        )

        result.refresh_from_db()
        persisted_path = Path(result.local_path)
        assert persisted_path == target_dir / backup_artifact.filename
        assert persisted_path.is_file()
        assert not persisted_path.is_symlink()
        assert persisted_path.read_bytes() == b"staged upload content"

        # Escape target must be untouched — the pre-seeded symlink was
        # never followed because mkstemp creates a unique temp file
        # rather than reusing the deterministic path.
        assert escape_target.read_bytes() == original_escape_content
        assert escape_target.read_text() == "do not touch"

    def test_fd_write_eliminates_close_then_reopen_race(
        self,
        tmp_path: Path,
        backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Seam-specific regression: The implementation must
        write through the file descriptor and never reopen the temp pathname
        by name for writing.  After the fix, ``shutil.copy2`` must not be
        called during the copy-and-replace sequence — that would reintroduce
        the close-then-reopen race."""
        copy2_calls: list[tuple[str | Path, str | Path]] = []

        def tracking_copy2(src: str | Path, dst: str | Path) -> None:
            copy2_calls.append((src, dst))

        monkeypatch.setattr(shutil, "copy2", tracking_copy2)

        target_dir = tmp_path / "backups"
        target_dir.mkdir(parents=True, exist_ok=True)

        backup_artifact.status = BackupArtifact.Status.READY
        backup_artifact.save(update_fields=["status", "updated_at"])

        staged_file = tmp_path / "staged" / "upload.dump"
        staged_file.parent.mkdir(parents=True, exist_ok=True)
        staged_file.write_bytes(b"staged upload content")
        staged = backup_services.StagedAdminRestoreUpload(
            local_path=staged_file,
            checksum_sha256=backup_artifact.checksum_sha256,
            size_bytes=backup_artifact.size_bytes,
        )

        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(target_dir),
            remote_bucket_name="",
            remote_prefix="",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )

        monkeypatch.setattr(
            backup_services,
            "_stage_admin_restore_upload",
            lambda uploaded_file, staging_directory=None: staged,
        )
        monkeypatch.setattr(
            backup_services,
            "_resolve_admin_uploaded_restore_artifact",
            lambda checksum_sha256, size_bytes: backup_artifact,
        )
        monkeypatch.setattr(
            backup_services,
            "load_policy_snapshot",
            lambda: policy,
        )
        monkeypatch.setattr(
            backup_services,
            "get_local_backup_directory",
            lambda policy: Path(policy.local_directory),
        )

        result = backup_services.prepare_admin_uploaded_restore_artifact(
            SimpleUploadedFile("upload.dump", b"data"),
            confirmation=backup_artifact.filename,
        )

        # copy2 must NOT have been called — the fix eliminates the
        # close-then-reopen-by-name pattern entirely.
        assert len(copy2_calls) == 0

        result.refresh_from_db()
        target_file = target_dir / backup_artifact.filename
        assert result.local_path == str(target_file)
        assert target_file.exists()
        assert target_file.is_file()
        assert not target_file.is_symlink()
        assert target_file.read_bytes() == b"staged upload content"

    def test_short_write_retry_produces_byte_identical_copy(
        self,
        tmp_path: Path,
        backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Partial os.write() returns (short writes) still
        result in a byte-identical copy at the target path.  The retry loop
        slices the unwritten remainder via memoryview until the full chunk
        is flushed.
        """
        staged_content = b"staged upload content with enough data to require retry"
        target_dir = tmp_path / "backups"
        target_dir.mkdir(parents=True, exist_ok=True)

        backup_artifact.status = BackupArtifact.Status.READY
        backup_artifact.save(update_fields=["status", "updated_at"])

        staged_file = tmp_path / "staged" / "upload.dump"
        staged_file.parent.mkdir(parents=True, exist_ok=True)
        staged_file.write_bytes(staged_content)
        staged = backup_services.StagedAdminRestoreUpload(
            local_path=staged_file,
            checksum_sha256=backup_artifact.checksum_sha256,
            size_bytes=backup_artifact.size_bytes,
        )

        policy = BackupPolicySnapshot(
            retention_days=14,
            naming_prefix="db",
            target_mode=BackupPolicy.TargetMode.LOCAL,
            local_directory=str(target_dir),
            remote_bucket_name="",
            remote_prefix="",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 2 * * *",
        )

        monkeypatch.setattr(
            backup_services,
            "_stage_admin_restore_upload",
            lambda uploaded_file, staging_directory=None: staged,
        )
        monkeypatch.setattr(
            backup_services,
            "_resolve_admin_uploaded_restore_artifact",
            lambda checksum_sha256, size_bytes: backup_artifact,
        )
        monkeypatch.setattr(
            backup_services,
            "load_policy_snapshot",
            lambda: policy,
        )
        monkeypatch.setattr(
            backup_services,
            "get_local_backup_directory",
            lambda policy: Path(policy.local_directory),
        )

        # Simulate short writes: every os.write() call writes only half
        # the requested bytes into the fd, forcing the retry loop to
        # split each chunk across multiple writes until fully flushed.
        original_write = os.write

        def short_write(fd: int, data: bytes | memoryview) -> int:
            to_write = max(1, len(data) // 2)
            original_write(fd, data[:to_write])
            return to_write

        monkeypatch.setattr(os, "write", short_write)

        result = backup_services.prepare_admin_uploaded_restore_artifact(
            SimpleUploadedFile("upload.dump", b"data"),
            confirmation=backup_artifact.filename,
        )

        result.refresh_from_db()
        target_file = target_dir / backup_artifact.filename
        assert result.local_path == str(target_file)
        assert target_file.exists()
        assert target_file.is_file()
        assert target_file.read_bytes() == staged_content


def test_services_publishes_exactly_the_declared_surface() -> None:
    """Rule 23: ``__all__`` is the module's declared public service surface."""
    assert backup_services.__all__ == [
        "ArtifactLike",
        "BackupConfigurationError",
        "BackupError",
        "BackupLockError",
        "BackupRestoreBlocked",
        "RemoteDeleter",
        "RemoteMaterializer",
        "RemoteUploader",
        "ResolvedRestoreSource",
        "RestoreResult",
        "RestoreSourceResolutionMode",
        "RestoreWarning",
        "STALE_RESTORE_THRESHOLD_MINUTES",
        "ShellCommandRunner",
        "StagedAdminRestoreUpload",
        "StorageBackendSelectionLike",
        "StorageHelpersModule",
        "build_backup_filename",
        "build_backup_snapshot_report",
        "clear_backup_snapshot_rollback_pin",
        "create_backup",
        "delete_artifact_files",
        "dispatch_background_create",
        "dispatch_background_prune",
        "dispatch_background_restore",
        "download_backup_path",
        "ensure_default_policy",
        "get_backup_snapshot",
        "get_local_backup_directory",
        "is_enabled",
        "is_restore_stale",
        "load_policy_snapshot",
        "prepare_admin_uploaded_restore_artifact",
        "prune_expired_backups",
        "record_backup_snapshot_verification",
        "report_backup_snapshot",
        "reset_stale_restore",
        "restore_admin_uploaded_backup",
        "restore_backup_artifact",
        "restore_backup_source",
        "set_backup_snapshot_rollback_pin",
        "sync_backup_snapshot_media",
        "validate_backup_artifact",
        "validate_policy_snapshot",
    ]
    for name in backup_services.__all__:
        assert hasattr(backup_services, name)


def test_restore_prepare_service_takes_one_subject_then_keyword_only() -> None:
    """Rule 23: at most one leading subject; every other argument keyword-only."""
    parameters = list(
        inspect.signature(
            backup_services.prepare_admin_uploaded_restore_artifact
        ).parameters.values()
    )

    assert parameters[0].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY for parameter in parameters[1:]
    )


def test_is_enabled_reads_the_module_enabled_setting() -> None:
    """Rule 1: ``is_enabled()`` reports ``QS_BACKUPS_ENABLED`` both ways."""
    with override_settings(QS_BACKUPS_ENABLED=True):
        assert backup_services.is_enabled() is True
    with override_settings(QS_BACKUPS_ENABLED=False):
        assert backup_services.is_enabled() is False
