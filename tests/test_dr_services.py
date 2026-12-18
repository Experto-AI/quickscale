"""Focused tests for DR-oriented backup snapshot services."""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
import time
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


def _append_verification_in_process(
    snapshot_id: str,
    route: str,
    barrier: Any,
    boundary_reached: Any,
    first_read_done: Any,
) -> None:
    """Append one verification report inside a forked child process.

    Sync is two-directional: the first child signals once its payload build
    starts (its read is complete, under the lock) and pauses before
    publishing until the second child signals from the append-lock entry
    boundary, so both provably contest the read-modify-write interval.
    The second child does not start until the first has read.  The first
    child then pauses again inside response assembly, which the second
    child's commit must cross only after the first releases the lock.
    """
    from django.db import connections

    import quickscale_core.dr_engine._report as report_module
    import quickscale_core.dr_engine.verification as verification_module

    # Detach without closing the inherited connection: psycopg2 close sends
    # a Terminate on the socket the parent still uses, which would kill the
    # parent's session.  Closing only this child's raw fd leaves the
    # parent's descriptor holding the same socket open.
    for connection in connections.all():
        raw_connection = getattr(connection, "connection", None)
        if raw_connection is not None:
            try:
                os.close(raw_connection.fileno())
            except OSError:
                pass
            connection.connection = None
    is_first = route.endswith("-a")
    if is_first:
        original_build = verification_module._build_verification_payload

        def delayed_build(**kwargs: Any) -> dict[str, Any]:
            # Publish only after the rival reaches the lock boundary: if
            # the read moved before lock acquisition, the rival reads the
            # same stale report here and one entry is lost below.
            first_read_done.set()
            assert boundary_reached.wait(timeout=60)
            return original_build(**kwargs)

        verification_module._build_verification_payload = delayed_build  # type: ignore[assignment]

        # Pause inside response assembly so the rival commit crosses it
        # unless the lock is held across assembly; the returned report
        # must describe only this call's generation.
        original_report = report_module.build_backup_snapshot_report

        def delayed_report(*args: Any, **kwargs: Any) -> dict[str, Any]:
            time.sleep(1.0)
            return original_report(*args, **kwargs)

        report_module.build_backup_snapshot_report = delayed_report  # type: ignore[assignment]
    else:
        import quickscale_core.dr_engine._verification_publication as publication

        original_lock = publication._snapshot_sidecar_append_lock

        @contextmanager
        def signalling_lock(snapshot_arg: Any, filename_arg: str) -> Any:
            boundary_reached.set()
            with original_lock(snapshot_arg, filename_arg):
                yield

        publication._snapshot_sidecar_append_lock = signalling_lock  # type: ignore[assignment]
    barrier.wait(timeout=60)
    if not is_first:
        assert first_read_done.wait(timeout=60)
    report = record_backup_snapshot_verification(
        snapshot_id,
        route=route,
        phase="plan",
        status=route,
        payload={"route": route},
    )
    payload = report["sidecar_payloads"]["promotion-verification.json"]
    descriptor = report["children"]["sidecars"]["promotion-verification.json"]
    canonical = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode()
    assert payload["status"] == route
    assert descriptor["metadata"]["manifest_status"] == route
    assert descriptor["checksum_sha256"] == hashlib.sha256(canonical).hexdigest()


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


def test_record_verification_refuses_unreadable_existing_report_and_keeps_bytes(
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
        username="backup-verify-corrupt",
        email="verify-corrupt@example.com",
        password="password123",
    )
    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)

    report_path = Path(snapshot.local_root_path) / "promotion-verification.json"
    corrupt_bytes = b"unl\xe9adable\n"
    report_path.write_bytes(corrupt_bytes)

    with pytest.raises(BackupError, match="Unable to read snapshot sidecar"):
        record_backup_snapshot_verification(
            snapshot.snapshot_id,
            route="local-to-railway-develop",
            phase="plan",
            status="manual_required",
            payload={"database": {"status": "ready"}},
        )

    assert report_path.read_bytes() == corrupt_bytes


@pytest.mark.django_db(transaction=True)
def test_record_verification_concurrent_processes_both_entries_survive(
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
        username="backup-verify-race",
        email="verify-race@example.com",
        password="password123",
    )
    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)
    snapshot_id = snapshot.snapshot_id

    context = multiprocessing.get_context("fork")
    barrier = context.Barrier(2)
    boundary_reached = context.Event()
    first_read_done = context.Event()
    routes = ("race-route-a", "race-route-b")
    processes = [
        context.Process(
            target=_append_verification_in_process,
            args=(snapshot_id, route, barrier, boundary_reached, first_read_done),
        )
        for route in routes
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=180)
    assert [process.exitcode for process in processes] == [0, 0]

    report_path = Path(snapshot.local_root_path) / "promotion-verification.json"
    report_bytes = report_path.read_bytes()
    verification_payload = json.loads(report_bytes.decode("utf-8"))
    assert {entry["route"] for entry in verification_payload["reports"]} == set(routes)
    assert len(verification_payload["reports"]) == 2
    assert [
        entry.name
        for entry in report_path.parent.iterdir()
        if entry.name.endswith(".part")
    ] == []

    snapshot.refresh_from_db()
    descriptor = snapshot.child_descriptors_json["sidecars"][
        "promotion-verification.json"
    ]
    assert descriptor["checksum_sha256"] == hashlib.sha256(report_bytes).hexdigest()
    assert descriptor["size_bytes"] == len(report_bytes)


def test_create_failure_cleanup_refuses_append_and_resume_completes(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A dumpless pending capture refuses appends its cleanup could discard."""
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = local_backup_settings.parent / "media-root"
    media_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(media_root))
    superuser = django_user_model.objects.create_superuser(
        username="backup-verify-lifecycle",
        email="verify-lifecycle@example.com",
        password="password123",
    )
    holder: dict[str, Any] = {}

    def failing_runner(command: Any, env: Any = None) -> None:
        snapshot = (
            BackupSnapshot.objects.filter(status="pending").order_by("-pk").first()
        )
        assert snapshot is not None
        holder["snapshot_id"] = snapshot.snapshot_id
        holder["root"] = Path(snapshot.local_root_path)
        with pytest.raises(BackupError, match="has not produced a database dump"):
            record_backup_snapshot_verification(
                snapshot.snapshot_id,
                route="during-create",
                phase="plan",
                status="ready",
                payload={},
            )
        raise RuntimeError("dump preparation failed")

    with pytest.raises(BackupError, match="dump preparation failed"):
        create_backup(
            initiated_by=superuser, trigger="manual", shell_runner=failing_runner
        )

    assert not holder["root"].exists()

    create_backup(
        initiated_by=superuser,
        trigger="manual",
        resume_snapshot_id=holder["snapshot_id"],
    )
    report = report_backup_snapshot(
        holder["snapshot_id"],
        sidecar_payloads=["promotion-verification.json"],
    )
    assert report["sidecar_payloads"]["promotion-verification.json"]["reports"] == []


def test_resume_reconciles_interrupted_append_rename(
    django_user_model: type[Any],
    backup_policy: BackupPolicy,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Resume repairs a descriptor left stale by an interrupted append rename."""
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = local_backup_settings.parent / "media-root"
    media_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(media_root))
    superuser = django_user_model.objects.create_superuser(
        username="backup-verify-interrupted",
        email="verify-interrupted@example.com",
        password="password123",
    )
    artifact = create_backup(initiated_by=superuser, trigger="manual")
    snapshot = _get_authoritative_snapshot(artifact)
    record_backup_snapshot_verification(
        snapshot.snapshot_id,
        route="committed-route",
        phase="plan",
        status="ready",
        payload={},
    )

    report_path = Path(snapshot.local_root_path) / "promotion-verification.json"
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    payload["reports"] = [
        *payload["reports"],
        {
            "route": "interrupted-route",
            "phase": "plan",
            "status": "ready",
            "recorded_at": payload["updated_at"],
            "full_backup": payload["full_backup"],
            "payload": {},
        },
    ]
    report_path.write_bytes(
        (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    snapshot.status = "failed"
    snapshot.save(update_fields=["status", "updated_at"])

    create_backup(
        initiated_by=superuser,
        trigger="manual",
        resume_snapshot_id=snapshot.snapshot_id,
    )

    snapshot.refresh_from_db()
    assert snapshot.status == "ready"
    final_bytes = report_path.read_bytes()
    descriptor = snapshot.child_descriptors_json["sidecars"][
        "promotion-verification.json"
    ]
    assert descriptor["checksum_sha256"] == hashlib.sha256(final_bytes).hexdigest()
    routes = {entry["route"] for entry in json.loads(final_bytes.decode())["reports"]}
    assert routes == {"committed-route", "interrupted-route"}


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
