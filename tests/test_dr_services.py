"""Focused tests for DR-oriented backup snapshot services."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import psycopg2
import pytest

from django.conf import settings

from quickscale_modules_backups.models import (
    BackupArtifact,
    BackupPolicy,
    BackupSnapshot,
)
from quickscale_modules_backups.services import (
    BackupConfigurationError,
    BackupError,
    create_backup,
    record_backup_snapshot_verification,
    report_backup_snapshot,
    restore_backup_artifact,
    sync_backup_snapshot_media,
)


def _get_authoritative_snapshot(artifact: BackupArtifact) -> BackupSnapshot:
    """Load the snapshot linked to one authoritative dump artifact."""
    return BackupSnapshot.objects.get(authoritative_dump=artifact)


@contextmanager
def _second_database() -> Iterator[tuple[str, str]]:
    """Create a second database on the test server and yield its name and URL."""
    second_database = f"qs_backup_second_{uuid4().hex}"
    original_backup_url = os.environ.get("QS_BACKUPS_DB_URL", "").strip()
    if original_backup_url:
        parsed = urlsplit(original_backup_url)
        admin_connection = psycopg2.connect(
            urlunsplit((parsed.scheme, parsed.netloc, "/postgres", parsed.query, ""))
        )
        second_database_url = urlunsplit(
            (parsed.scheme, parsed.netloc, f"/{second_database}", parsed.query, "")
        )
    else:
        database_settings = settings.DATABASES["default"]
        admin_connection = psycopg2.connect(
            dbname="postgres",
            user=database_settings["USER"],
            password=database_settings["PASSWORD"],
            host=database_settings["HOST"],
            port=database_settings["PORT"],
        )
        second_database_url = (
            "postgresql://{user}:{password}@{host}:{port}/{database}".format(
                user=database_settings["USER"],
                password=database_settings["PASSWORD"],
                host=database_settings["HOST"],
                port=database_settings["PORT"],
                database=second_database,
            )
        )
    admin_connection.autocommit = True
    try:
        with admin_connection.cursor() as cursor:
            cursor.execute(f'CREATE DATABASE "{second_database}"')
        yield second_database, second_database_url
    finally:
        with admin_connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (second_database,),
            )
            cursor.execute(f'DROP DATABASE IF EXISTS "{second_database}"')
        admin_connection.close()


def test_report_backup_snapshot_includes_requested_sidecar_payloads(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
) -> None:
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    superuser = django_user_model.objects.create_superuser(
        username="backup-admin",
        email="admin@example.com",
        password="password123",
    )

    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)

    report = report_backup_snapshot(
        snapshot.snapshot_id,
        sidecar_payloads=["promotion-verification.json"],
    )

    assert report["sidecar_payloads"]["promotion-verification.json"]["reports"] == []
    assert report["sidecar_payload_errors"] == {}


def test_record_backup_snapshot_verification_appends_route_report(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = local_backup_settings.parent / "media-root"
    media_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(media_root))
    superuser = django_user_model.objects.create_superuser(
        username="backup-verify",
        email="verify@example.com",
        password="password123",
    )

    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)

    report = record_backup_snapshot_verification(
        snapshot.snapshot_id,
        route="local-to-railway-develop",
        phase="plan",
        status="manual_required",
        payload={"database": {"status": "ready"}},
    )

    verification_payload = json.loads(
        (Path(snapshot.local_root_path) / "promotion-verification.json").read_text(
            encoding="utf-8"
        )
    )

    assert verification_payload["status"] == "manual_required"
    assert verification_payload["full_backup"]["status"] == "complete"
    assert (
        verification_payload["full_backup"]["provenance"]["source_environment"]
        == "local"
    )
    assert verification_payload["reports"][-1]["route"] == "local-to-railway-develop"
    assert verification_payload["reports"][-1]["phase"] == "plan"
    assert verification_payload["reports"][-1]["full_backup"]["status"] == "complete"
    assert (
        verification_payload["reports"][-1]["payload"]["database"]["status"] == "ready"
    )
    assert (
        report["sidecar_payloads"]["promotion-verification.json"]["reports"][-1][
            "status"
        ]
        == "manual_required"
    )
    assert report["full_backup"]["status"] == "complete"


def test_record_backup_snapshot_verification_reports_incomplete_full_backup_contract(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
) -> None:
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    superuser = django_user_model.objects.create_superuser(
        username="backup-verify-incomplete",
        email="verify-incomplete@example.com",
        password="password123",
    )

    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)
    release_metadata_path = Path(snapshot.local_root_path) / "release-metadata.json"
    release_metadata_path.unlink()

    report = record_backup_snapshot_verification(
        snapshot.snapshot_id,
        route="local-to-railway-develop",
        phase="execute",
        status="manual_required",
        payload={"database": {"status": "ready"}},
    )

    verification_payload = json.loads(
        (Path(snapshot.local_root_path) / "promotion-verification.json").read_text(
            encoding="utf-8"
        )
    )

    assert verification_payload["full_backup"]["status"] == "incomplete"
    assert verification_payload["full_backup"]["completeness"]["status"] == (
        "incomplete"
    )
    assert any(
        "release-metadata.json" in issue
        for issue in verification_payload["full_backup"]["completeness"]["issues"]
    )
    assert verification_payload["full_backup"]["provenance"]["status"] == (
        "inconsistent"
    )
    assert any(
        "release-metadata.json" in issue
        for issue in verification_payload["full_backup"]["provenance"]["issues"]
    )
    assert verification_payload["reports"][-1]["full_backup"]["status"] == (
        "incomplete"
    )
    assert report["full_backup"]["status"] == "incomplete"


def test_sync_backup_snapshot_media_rejects_railway_target_via_explicit_settings(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Regression test for CR-001: adapter path must preserve Railway-target guard.

    When ``target_runtime_settings`` is passed explicitly (adapter path)
    with ``ROUTE_KIND=railway`` but a local target backend, the service
    must still fail closed.
    """
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])

    source_media_root = tmp_path / "source-media"
    source_media_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(source_media_root))
    monkeypatch.setenv("QS_STORAGE_BACKEND", "local")

    superuser = django_user_model.objects.create_superuser(
        username="backup-media-adapter",
        email="media-adapter@example.com",
        password="password123",
    )
    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)

    target_media_root = tmp_path / "target-media-adapter"
    target_media_root.mkdir(parents=True, exist_ok=True)

    with pytest.raises(
        BackupConfigurationError,
        match=(
            "Railway-target media sync requires an s3-compatible target media backend"
        ),
    ):
        sync_backup_snapshot_media(
            snapshot.snapshot_id,
            dry_run=True,
            target_runtime_settings={
                "ROUTE_KIND": "railway",
                "QS_STORAGE_BACKEND": "local",
                "MEDIA_ROOT": str(target_media_root),
            },
        )


def test_sync_backup_snapshot_media_supports_local_to_local_dry_run_and_execute(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])

    source_media_root = tmp_path / "source-media"
    source_media_root.mkdir(parents=True, exist_ok=True)
    relative_path = "blog/uploads/hero.png"
    source_file = source_media_root / relative_path
    source_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.write_bytes(b"image-bytes")

    monkeypatch.setattr(settings, "MEDIA_ROOT", str(source_media_root))
    monkeypatch.setenv("QS_STORAGE_BACKEND", "local")

    superuser = django_user_model.objects.create_superuser(
        username="backup-media",
        email="media@example.com",
        password="password123",
    )
    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)

    target_media_root = tmp_path / "target-media"
    target_settings = {
        "QS_STORAGE_BACKEND": "local",
        "MEDIA_ROOT": str(target_media_root),
    }

    dry_run_result = sync_backup_snapshot_media(
        snapshot.snapshot_id, dry_run=True, target_runtime_settings=target_settings
    )
    execute_result = sync_backup_snapshot_media(
        snapshot.snapshot_id, dry_run=False, target_runtime_settings=target_settings
    )

    assert dry_run_result["status"] == "ready"
    assert dry_run_result["planned_count"] == 1
    assert dry_run_result["strategy"] == "local_to_local"
    assert execute_result["status"] == "completed"
    assert execute_result["copied_count"] == 1
    assert (target_media_root / relative_path).read_bytes() == b"image-bytes"


@pytest.mark.parametrize("dry_run", [True, False])
def test_sync_backup_snapshot_media_rejects_railway_target_local_backend(
    dry_run: bool,
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])

    source_media_root = tmp_path / "source-media"
    source_media_root.mkdir(parents=True, exist_ok=True)
    relative_path = "blog/uploads/hero.png"
    source_file = source_media_root / relative_path
    source_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.write_bytes(b"image-bytes")

    monkeypatch.setattr(settings, "MEDIA_ROOT", str(source_media_root))
    monkeypatch.setenv("QS_STORAGE_BACKEND", "local")

    superuser = django_user_model.objects.create_superuser(
        username=f"backup-media-railway-{int(dry_run)}",
        email=f"media-railway-{int(dry_run)}@example.com",
        password="password123",
    )
    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)

    target_media_root = tmp_path / f"target-media-{int(dry_run)}"
    target_media_root.mkdir(parents=True, exist_ok=True)
    target_settings = {
        "ROUTE_KIND": "railway",
        "QS_STORAGE_BACKEND": "local",
        "MEDIA_ROOT": str(target_media_root),
    }

    with pytest.raises(
        BackupConfigurationError,
        match=(
            "Railway-target media sync requires an s3-compatible target media backend"
        ),
    ):
        sync_backup_snapshot_media(
            snapshot.snapshot_id,
            dry_run=dry_run,
            target_runtime_settings=target_settings,
        )


def test_sync_backup_snapshot_media_source_prefers_the_captured_set(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    source_media_root = tmp_path / "source-media"
    source_media_root.mkdir()
    relative_path = "blog/hero.png"
    source_file = source_media_root / relative_path
    source_file.parent.mkdir(parents=True)
    source_file.write_bytes(b"image-bytes")
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(source_media_root))
    monkeypatch.setenv("QS_STORAGE_BACKEND", "local")
    superuser = django_user_model.objects.create_superuser(
        username="backup-media-source",
        email="media-source@example.com",
        password="password123",
    )
    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)

    # The captured set is the recovery point: change the live source before
    # syncing and prove the old captured bytes are what gets restored.
    source_file.write_bytes(b"changed-after-capture")
    target_media_root = tmp_path / "target-media"

    result = sync_backup_snapshot_media(
        snapshot.snapshot_id,
        dry_run=False,
        target_runtime_settings={
            "QS_STORAGE_BACKEND": "local",
            "MEDIA_ROOT": str(target_media_root),
        },
    )

    assert result["source"] == "snapshot"
    assert result["status"] == "completed"
    assert (target_media_root / relative_path).read_bytes() == b"image-bytes"


def test_sync_backup_snapshot_media_refuses_a_damaged_captured_set(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    source_media_root = tmp_path / "source-media"
    source_media_root.mkdir()
    source_file = source_media_root / "blog" / "hero.png"
    source_file.parent.mkdir(parents=True)
    source_file.write_bytes(b"image-bytes")
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(source_media_root))
    monkeypatch.setenv("QS_STORAGE_BACKEND", "local")
    superuser = django_user_model.objects.create_superuser(
        username="backup-media-damaged",
        email="media-damaged@example.com",
        password="password123",
    )
    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)
    captured_file = Path(snapshot.local_root_path) / "media" / "blog" / "hero.png"
    captured_file.unlink()

    with pytest.raises(BackupError, match="captured media file is missing"):
        sync_backup_snapshot_media(
            snapshot.snapshot_id,
            dry_run=True,
            target_runtime_settings={
                "QS_STORAGE_BACKEND": "local",
                "MEDIA_ROOT": str(tmp_path / "target-media"),
            },
        )


def test_sync_backup_snapshot_media_falls_back_to_live_media_for_a_legacy_snapshot(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    source_media_root = tmp_path / "source-media"
    source_media_root.mkdir()
    source_file = source_media_root / "blog" / "hero.png"
    source_file.parent.mkdir(parents=True)
    source_file.write_bytes(b"image-bytes")
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(source_media_root))
    monkeypatch.setenv("QS_STORAGE_BACKEND", "local")
    superuser = django_user_model.objects.create_superuser(
        username="backup-media-legacy",
        email="media-legacy@example.com",
        password="password123",
    )
    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)

    media_manifest_path = Path(snapshot.local_root_path) / "media-sync-manifest.json"
    legacy_manifest = json.loads(media_manifest_path.read_text(encoding="utf-8"))
    legacy_manifest.pop("capture", None)
    legacy_manifest["manifest_version"] = 1
    media_manifest_path.write_text(
        json.dumps(legacy_manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    target_media_root = tmp_path / "target-media"
    result = sync_backup_snapshot_media(
        snapshot.snapshot_id,
        dry_run=False,
        target_runtime_settings={
            "QS_STORAGE_BACKEND": "local",
            "MEDIA_ROOT": str(target_media_root),
        },
    )

    assert result["source"] == "live"
    assert (target_media_root / "blog" / "hero.png").read_bytes() == b"image-bytes"


def test_capture_refuses_a_backup_url_naming_a_second_database(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The capture preflight and the dump must read the same database."""
    with _second_database() as (second_database, second_database_url):
        monkeypatch.setenv("QS_BACKUPS_DB_URL", second_database_url)
        backup_policy.local_directory = str(local_backup_settings)
        backup_policy.save(update_fields=["local_directory", "updated_at"])
        superuser = django_user_model.objects.create_superuser(
            username="backup-second-database",
            email="second-database@example.com",
            password="password123",
        )

        with pytest.raises(
            BackupError,
            match=f"names database '{second_database}'",
        ):
            create_backup(initiated_by=superuser, trigger="manual")

        assert not list(local_backup_settings.rglob("*.dump"))


def test_restore_refuses_a_backup_url_naming_a_second_database(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The restore target and its post-restore migration use the serving database."""
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    superuser = django_user_model.objects.create_superuser(
        username="backup-restore-second-database",
        email="restore-second-database@example.com",
        password="password123",
    )
    artifact = create_backup(initiated_by=superuser, trigger="manual")

    commands: list[list[str]] = []

    def recording_runner(
        command: Any,
        *,
        env: dict[str, str] | None = None,
    ) -> None:
        del env
        commands.append(list(command))
        raise AssertionError("a refused restore must not run pg_restore")

    with _second_database() as (second_database, second_database_url):
        monkeypatch.setenv("QS_BACKUPS_DB_URL", second_database_url)

        with pytest.raises(
            BackupError,
            match=f"names database '{second_database}'",
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,
                dry_run=False,
                shell_runner=recording_runner,
            )

    assert commands == []
