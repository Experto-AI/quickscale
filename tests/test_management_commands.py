"""Tests for backups module management commands."""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from quickscale_modules_backups.models import BackupArtifact, BackupSnapshot
from quickscale_core.runtime import (
    BackupError,
    _CAPTURE_OUTCOME_DUMP_ONLY,
    _CAPTURE_OUTCOME_FULL,
)


def test_backups_create_command_reports_created_artifact() -> None:
    stdout = StringIO()
    report = {
        "snapshot_id": "snap-123",
        "status": "ready",
        "local_root_path": "/tmp/backups/snap-123",
        "failure_note": "",
        "capture_outcome": "full",
        "authoritative_dump": {
            "artifact_id": 42,
            "filename": "db-20260402.dump",
            "local_path": "/tmp/db-20260402.dump",
            "remote_key": "ops/backups/db-20260402.dump",
        },
    }
    mock_capture = MagicMock(return_value=report)

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"capture_snapshot": mock_capture},
    ):
        call_command("quickscale_backups_create", stdout=stdout, stderr=StringIO())

    mock_capture.assert_called_once_with(trigger="manual")
    assert stdout.getvalue() == (
        "Created backup db-20260402.dump\n"
        "Artifact id: 42\n"
        "Snapshot id: snap-123\n"
        "Snapshot status: ready\n"
        "Capture outcome: full\n"
        "Snapshot root: /tmp/backups/snap-123\n"
        "Local path: /tmp/db-20260402.dump\n"
        "Remote key: ops/backups/db-20260402.dump\n"
    )


def test_backups_create_command_routes_scheduled_trigger() -> None:
    stdout = StringIO()
    report = {
        "snapshot_id": "snap-777",
        "status": "ready",
        "local_root_path": "/tmp/backups/snap-777",
        "failure_note": "",
        "capture_outcome": "full",
        "authoritative_dump": {
            "artifact_id": 7,
            "filename": "db-20260402.dump",
            "local_path": "/tmp/db-20260402.dump",
            "remote_key": "",
        },
    }
    mock_capture = MagicMock(return_value=report)

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"capture_snapshot": mock_capture},
    ):
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_capture.assert_called_once_with(trigger="scheduled")
    assert stdout.getvalue() == (
        "Created backup db-20260402.dump\n"
        "Artifact id: 7\n"
        "Snapshot id: snap-777\n"
        "Snapshot status: ready\n"
        "Capture outcome: full\n"
        "Snapshot root: /tmp/backups/snap-777\n"
        "Local path: /tmp/db-20260402.dump\n"
    )


# ---------------------------------------------------------------------------
# regression — async admin dispatching must preserve
# trigger="admin" instead of falling back to "manual"
# ---------------------------------------------------------------------------


def test_backups_create_command_routes_admin_trigger() -> None:
    """``quickscale_backups_create --trigger admin`` preserves admin provenance.

    ``dispatch_background_create(trigger="admin")`` spawns
    ``quickscale_backups_create --trigger admin``.  The management command must pass
    ``trigger="admin"`` through to the adapter so the resulting artifact
    records admin provenance instead of silently falling back to
    ``"manual"``.
    """
    stdout = StringIO()
    report = {
        "snapshot_id": "snap-admin",
        "status": "ready",
        "local_root_path": "/tmp/backups/snap-admin",
        "failure_note": "",
        "capture_outcome": "full",
        "authoritative_dump": {
            "artifact_id": 99,
            "filename": "db-admin-trigger.dump",
            "local_path": "/tmp/db-admin-trigger.dump",
            "remote_key": "",
        },
    }
    mock_capture = MagicMock(return_value=report)

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"capture_snapshot": mock_capture},
    ):
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "admin",
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_capture.assert_called_once_with(trigger="admin")
    assert stdout.getvalue() == (
        "Created backup db-admin-trigger.dump\n"
        "Artifact id: 99\n"
        "Snapshot id: snap-admin\n"
        "Snapshot status: ready\n"
        "Capture outcome: full\n"
        "Snapshot root: /tmp/backups/snap-admin\n"
        "Local path: /tmp/db-admin-trigger.dump\n"
    )


def test_backups_create_command_routes_resume_snapshot_id() -> None:
    stdout = StringIO()
    report = {
        "snapshot_id": "snap-resume",
        "status": "ready",
        "local_root_path": "/tmp/backups/snap-resume",
        "failure_note": "",
        "capture_outcome": "full",
        "authoritative_dump": {
            "artifact_id": 17,
            "filename": "db-20260402.dump",
            "local_path": "/tmp/db-20260402.dump",
            "remote_key": "",
        },
    }
    mock_capture = MagicMock(return_value=report)

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"capture_snapshot": mock_capture},
    ):
        call_command(
            "quickscale_backups_create",
            "--resume",
            "snap-resume",
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_capture.assert_called_once_with(
        trigger="manual",
        resume_snapshot_id="snap-resume",
    )
    assert stdout.getvalue() == (
        "Resumed backup db-20260402.dump\n"
        "Artifact id: 17\n"
        "Snapshot id: snap-resume\n"
        "Snapshot status: ready\n"
        "Capture outcome: full\n"
        "Snapshot root: /tmp/backups/snap-resume\n"
        "Local path: /tmp/db-20260402.dump\n"
    )


def test_backups_create_command_outputs_json_report() -> None:
    stdout = StringIO()
    report = {
        "snapshot_id": "snap-json",
        "status": "ready",
        "local_root_path": "/tmp/backups/snap-json",
        "failure_note": "",
        "capture_outcome": "full",
        "authoritative_dump": {"artifact_id": 9, "filename": "db.dump"},
    }
    mock_capture = MagicMock(return_value=report)

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"capture_snapshot": mock_capture},
    ):
        call_command(
            "quickscale_backups_create", "--json", stdout=stdout, stderr=StringIO()
        )

    assert json.loads(stdout.getvalue()) == report


def test_backups_create_command_wraps_backup_errors() -> None:
    mock_capture = MagicMock(side_effect=BackupError("pg_dump exploded"))

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"capture_snapshot": mock_capture},
    ):
        with pytest.raises(CommandError, match="pg_dump exploded"):
            call_command(
                "quickscale_backups_create", stdout=StringIO(), stderr=StringIO()
            )


def test_backups_create_scheduled_dump_only_reports_details_and_fails() -> None:
    stdout = StringIO()
    report = {
        "snapshot_id": "snap-dump-only",
        "status": "failed",
        "capture_outcome": _CAPTURE_OUTCOME_DUMP_ONLY,
        "capture_failure": (
            "media-sync-manifest.json failed; raw diagnostics are withheld. Run "
            "the documented read-only checks for the diagnosis."
        ),
        "local_root_path": "/tmp/backups/snap-dump-only",
        "failure_note": (
            "snapshot sidecar capture failed: media-sync-manifest.json: "
            "private-provider-sentinel"
        ),
        "authoritative_dump": {
            "artifact_id": 41,
            "filename": "db-dump-only.dump",
            "local_path": "/tmp/db-dump-only.dump",
            "remote_key": "",
        },
    }
    mock_capture = MagicMock(return_value=report)

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"capture_snapshot": mock_capture},
    ):
        with pytest.raises(CommandError) as exc_info:
            call_command(
                "quickscale_backups_create",
                "--trigger",
                "scheduled",
                stdout=stdout,
                stderr=StringIO(),
            )

    mock_capture.assert_called_once_with(trigger="scheduled")
    assert stdout.getvalue() == (
        "Created dump-only backup db-dump-only.dump\n"
        "Artifact id: 41\n"
        "Snapshot id: snap-dump-only\n"
        "Snapshot status: failed\n"
        "Capture outcome: dump-only\n"
        "Snapshot root: /tmp/backups/snap-dump-only\n"
        "Local path: /tmp/db-dump-only.dump\n"
        "Snapshot warning: media-sync-manifest.json failed; raw diagnostics are "
        "withheld. Run the documented read-only checks for the diagnosis.\n"
    )
    message = str(exc_info.value)
    assert "Full snapshot capture failed for snapshot 'snap-dump-only'" in message
    assert "db-dump-only.dump" in message
    assert "artifact id 41" in message
    assert "private-provider-sentinel" not in message
    assert "raw diagnostics are withheld" in message


def test_backups_create_scheduled_dump_only_json_keeps_report_before_failing() -> None:
    stdout = StringIO()
    report = {
        "snapshot_id": "snap-dump-only",
        "status": "failed",
        "capture_outcome": _CAPTURE_OUTCOME_DUMP_ONLY,
        "capture_failure": (
            "media-sync-manifest.json failed; raw diagnostics are withheld. Run "
            "the documented read-only checks for the diagnosis."
        ),
        "full_backup": {
            "status": "incomplete",
            "completeness": {
                "status": "incomplete",
                "issues": ["raw completeness filename sentinel"],
            },
            "provenance": {
                "status": "inconsistent",
                "issues": ["raw provenance exception sentinel"],
            },
        },
        "local_root_path": "/tmp/backups/snap-dump-only",
        "failure_note": "snapshot sidecar capture failed: media-sync-manifest.json: failed",
        "authoritative_dump": {
            "artifact_id": 42,
            "filename": "db-dump-only.dump",
            "local_path": "/tmp/db-dump-only.dump",
            "remote_key": "",
        },
    }
    mock_capture = MagicMock(return_value=report)

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"capture_snapshot": mock_capture},
    ):
        with pytest.raises(CommandError, match="snap-dump-only"):
            call_command(
                "quickscale_backups_create",
                "--trigger",
                "scheduled",
                "--json",
                stdout=stdout,
                stderr=StringIO(),
            )

    payload = json.loads(stdout.getvalue())
    assert payload["capture_outcome"] == _CAPTURE_OUTCOME_DUMP_ONLY
    assert payload["authoritative_dump"] == report["authoritative_dump"]
    assert payload["failure_note"] == report["capture_failure"]
    assert payload["full_backup"]["completeness"]["issues"] == [
        "raw diagnostics are withheld (1 issue(s))"
    ]
    assert payload["full_backup"]["provenance"]["issues"] == [
        "raw diagnostics are withheld (1 issue(s))"
    ]
    assert payload["full_backup"]["completeness"]["status"] == "incomplete"
    assert "snapshot sidecar capture failed: media-sync-manifest.json: failed" not in (
        stdout.getvalue()
    )
    assert "raw completeness filename sentinel" not in stdout.getvalue()
    assert "raw provenance exception sentinel" not in stdout.getvalue()


def _force_sqlite_capture(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the JSON export path so capture needs no PostgreSQL child tooling."""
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


@pytest.mark.django_db
def test_backups_create_scheduled_complete_snapshot_reports_full_outcome(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
    settings,
    tmp_path: Path,
) -> None:
    _force_sqlite_capture(monkeypatch)
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = tmp_path / "media"
    media_root.mkdir()
    (media_root / "hero.txt").write_text("hero", encoding="utf-8")
    settings.MEDIA_ROOT = str(media_root)
    stdout = StringIO()

    call_command(
        "quickscale_backups_create",
        "--trigger",
        "scheduled",
        "--json",
        stdout=stdout,
        stderr=StringIO(),
    )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == _CAPTURE_OUTCOME_FULL
    assert report["status"] == "ready"
    dump_path = Path(report["authoritative_dump"]["local_path"])
    assert dump_path.is_file()
    assert isinstance(json.loads(dump_path.read_text(encoding="utf-8")), list)


@pytest.mark.django_db
def test_backups_create_media_capture_failure_preserves_readable_dump_and_exits_nonzero(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
    settings,
    tmp_path: Path,
) -> None:
    _force_sqlite_capture(monkeypatch)
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = tmp_path / "media"
    media_root.mkdir()
    (media_root / "hero.txt").write_text("hero", encoding="utf-8")
    settings.MEDIA_ROOT = str(media_root)

    def failing_media_capture(**kwargs: object) -> object:
        del kwargs
        raise BackupError("media object unreadable")

    monkeypatch.setattr(
        "quickscale_core.dr_engine._media._capture_media_objects",
        failing_media_capture,
    )
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == _CAPTURE_OUTCOME_DUMP_ONLY
    assert report["status"] == "failed"
    assert report["failure_note"] == report["capture_failure"]
    assert "media-sync-manifest.json failed" in report["capture_failure"]
    assert "media object unreadable" not in report["capture_failure"]
    assert "media object unreadable" not in stdout.getvalue()
    assert "raw diagnostics are withheld" in report["capture_failure"]
    dump_path = Path(report["authoritative_dump"]["local_path"])
    assert dump_path.is_file()
    assert isinstance(json.loads(dump_path.read_text(encoding="utf-8")), list)
    assert report["full_backup"]["completeness"]["database"]["local_available"] is True
    message = str(exc_info.value)
    assert report["snapshot_id"] in message
    assert report["authoritative_dump"]["filename"] in message
    assert "media object unreadable" not in message


@pytest.mark.django_db
def test_backups_create_resume_rejects_invalid_local_dump_as_failed_outcome(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
    settings,
    tmp_path: Path,
) -> None:
    _force_sqlite_capture(monkeypatch)
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = tmp_path / "media"
    media_root.mkdir()
    (media_root / "hero.txt").write_text("hero", encoding="utf-8")
    settings.MEDIA_ROOT = str(media_root)

    def failing_media_capture(**kwargs: object) -> object:
        del kwargs
        raise BackupError("media object unreadable")

    monkeypatch.setattr(
        "quickscale_core.dr_engine._media._capture_media_objects",
        failing_media_capture,
    )
    first_stdout = StringIO()
    with pytest.raises(CommandError):
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=first_stdout,
            stderr=StringIO(),
        )
    first_report = json.loads(first_stdout.getvalue())
    snapshot_id = first_report["snapshot_id"]
    dump_path = Path(first_report["authoritative_dump"]["local_path"])
    assert dump_path.is_file()
    dump_path.write_text("corrupted dump bytes", encoding="utf-8")

    stdout = StringIO()
    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--resume",
            snapshot_id,
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == "failed"
    assert report["status"] == "failed"
    assert "captured database dump failed validation" in report["capture_failure"]
    assert "dump-only backup preserved" not in str(exc_info.value)
    assert "checksum mismatch detected" not in str(exc_info.value)


@pytest.mark.django_db
def test_backups_create_resume_rejects_fallback_dump_checksum_mismatch(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
    settings,
    tmp_path: Path,
) -> None:
    _force_sqlite_capture(monkeypatch)
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = tmp_path / "media"
    media_root.mkdir()
    (media_root / "hero.txt").write_text("hero", encoding="utf-8")
    settings.MEDIA_ROOT = str(media_root)
    created_stdout = StringIO()

    call_command(
        "quickscale_backups_create",
        "--trigger",
        "scheduled",
        "--json",
        stdout=created_stdout,
        stderr=StringIO(),
    )

    created = json.loads(created_stdout.getvalue())
    snapshot_id = created["snapshot_id"]
    artifact = BackupArtifact.objects.get(
        pk=created["authoritative_dump"]["artifact_id"]
    )
    artifact.local_path = ""
    artifact.remote_key = ""
    artifact.save(update_fields=["local_path", "remote_key", "updated_at"])
    fallback_dump = (
        Path(created["local_root_path"])
        / "database"
        / created["authoritative_dump"]["filename"]
    )
    assert fallback_dump.is_file()
    fallback_dump.write_text("corrupted fallback dump", encoding="utf-8")
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--resume",
            snapshot_id,
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == "failed"
    assert "captured database dump failed validation" in report["capture_failure"]
    assert "dump-only backup preserved" not in str(exc_info.value)
    assert "checksum mismatch detected" not in str(exc_info.value)


@pytest.mark.django_db
def test_backups_create_scheduled_catalog_write_failure_keeps_dump_outcome(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
    settings,
    tmp_path: Path,
) -> None:
    from django.db import OperationalError

    from quickscale_core.dr_engine import _capture as capture_module

    _force_sqlite_capture(monkeypatch)
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = tmp_path / "media"
    media_root.mkdir()
    (media_root / "hero.txt").write_text("hero", encoding="utf-8")
    settings.MEDIA_ROOT = str(media_root)

    def failing_save(snapshot: object, update_fields: object = None) -> object:
        del snapshot, update_fields
        raise OperationalError("catalog-write-sentinel")

    monkeypatch.setattr(
        capture_module._persistence,
        "save_snapshot",
        failing_save,
    )
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == _CAPTURE_OUTCOME_DUMP_ONLY
    assert report["status"] != "ready"
    assert "snapshot capture state persistence failed" in report["capture_failure"]
    assert "catalog-write-sentinel" not in stdout.getvalue()
    assert "catalog-write-sentinel" not in str(exc_info.value)
    dump_path = Path(report["authoritative_dump"]["local_path"])
    assert dump_path.is_file()
    assert isinstance(json.loads(dump_path.read_text(encoding="utf-8")), list)
    assert report["snapshot_id"] in str(exc_info.value)
    assert report["authoritative_dump"]["filename"] in str(exc_info.value)
    persisted = BackupSnapshot.objects.get(snapshot_id=report["snapshot_id"])
    assert persisted.status != BackupSnapshot.Status.READY


@pytest.mark.django_db
def test_backups_create_scheduled_final_ready_write_failure_not_reported_committed(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
    settings,
    tmp_path: Path,
) -> None:
    from django.db import OperationalError

    from quickscale_core.dr_engine import _capture as capture_module

    _force_sqlite_capture(monkeypatch)
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = tmp_path / "media"
    media_root.mkdir()
    (media_root / "hero.txt").write_text("hero", encoding="utf-8")
    settings.MEDIA_ROOT = str(media_root)
    real_save = capture_module._persistence.save_snapshot

    def failing_final_ready(
        snapshot: object,
        update_fields: list[str],
    ) -> None:
        if getattr(snapshot, "status", "") == "ready" and "status" in update_fields:
            raise OperationalError("final-ready-write-sentinel")
        real_save(snapshot, update_fields)  # type: ignore[arg-type]

    monkeypatch.setattr(
        capture_module._persistence,
        "save_snapshot",
        failing_final_ready,
    )
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == _CAPTURE_OUTCOME_DUMP_ONLY
    assert report["status"] != "ready"
    assert report["full_backup"]["status"] != "complete"
    assert report["full_backup"]["completeness"]["status"] != "complete"
    assert "snapshot capture state persistence failed" in report["capture_failure"]
    assert "final-ready-write-sentinel" not in stdout.getvalue()
    assert "final-ready-write-sentinel" not in str(exc_info.value)
    dump_path = Path(report["authoritative_dump"]["local_path"])
    assert dump_path.is_file()
    assert isinstance(json.loads(dump_path.read_text(encoding="utf-8")), list)
    assert report["snapshot_id"] in str(exc_info.value)
    assert report["authoritative_dump"]["filename"] in str(exc_info.value)
    persisted = BackupSnapshot.objects.get(snapshot_id=report["snapshot_id"])
    assert persisted.status != BackupSnapshot.Status.READY


@pytest.mark.django_db
def test_backups_create_scheduled_dump_failure_reports_failed_outcome(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])

    def failing_dump(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise OSError("pg_dump failed")

    monkeypatch.setattr(
        "quickscale_core.dr_engine._metadata._create_database_dump",
        failing_dump,
    )
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == "failed"
    assert report["status"] == "failed"
    assert report["authoritative_dump"] is None
    assert "before a readable database dump was retained" in report["capture_failure"]
    assert "pg_dump failed" not in report["capture_failure"]
    assert report["snapshot_id"] in str(exc_info.value)
    assert "pg_dump failed" not in str(exc_info.value)


@pytest.mark.django_db
@override_settings(
    QS_BACKUPS_TARGET_MODE="private_remote",
    QS_BACKUPS_REMOTE_BUCKET_NAME="private-backups",
    QS_BACKUPS_REMOTE_REGION_NAME="us-east-1",
    QS_BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR="TEST_BACKUPS_ACCESS_KEY",
    QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR="TEST_BACKUPS_SECRET_KEY",
)
def test_backups_create_scheduled_remote_upload_failure_reports_dump_only(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _force_sqlite_capture(monkeypatch)
    monkeypatch.setenv("TEST_BACKUPS_ACCESS_KEY", "key-id")
    monkeypatch.setenv("TEST_BACKUPS_SECRET_KEY", "secret-key")
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])

    def failing_upload(*args: object, **kwargs: object) -> str:
        del args, kwargs
        raise BackupError("private upload failed")

    monkeypatch.setattr(
        "quickscale_core.dr_engine._remote._upload_snapshot_child_to_private_remote",
        failing_upload,
    )
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == _CAPTURE_OUTCOME_DUMP_ONLY
    assert report["status"] == "failed"
    assert "database dump upload failed" in report["capture_failure"]
    assert "private upload failed" not in report["capture_failure"]
    assert "private upload failed" not in stdout.getvalue()
    assert report["failure_note"] == report["capture_failure"]
    dump_path = Path(report["authoritative_dump"]["local_path"])
    assert dump_path.is_file()
    assert isinstance(json.loads(dump_path.read_text(encoding="utf-8")), list)
    assert report["snapshot_id"] in str(exc_info.value)
    assert report["authoritative_dump"]["filename"] in str(exc_info.value)
    assert "private upload failed" not in str(exc_info.value)


def test_backups_prune_command_reports_deleted_count() -> None:
    stdout = StringIO()
    mock_prune = MagicMock(return_value={"deleted_count": 3})

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"prune_backups": mock_prune},
    ):
        call_command("quickscale_backups_prune", stdout=stdout, stderr=StringIO())

    mock_prune.assert_called_once_with(dry_run=False)
    assert stdout.getvalue() == "Pruned 3 expired backup artifact(s)\n"


def test_backups_prune_command_dry_run_reports_without_deleting() -> None:
    stdout = StringIO()
    mock_prune = MagicMock(return_value={"deleted_count": 3})

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"prune_backups": mock_prune},
    ):
        call_command(
            "quickscale_backups_prune",
            "--dry-run",
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_prune.assert_called_once_with(dry_run=True)
    assert stdout.getvalue() == "Would prune 3 expired backup artifact(s)\n"


def test_backups_prune_command_wraps_backup_errors() -> None:
    mock_prune = MagicMock(side_effect=BackupError("prune backend unavailable"))

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"prune_backups": mock_prune},
    ):
        with pytest.raises(CommandError, match="prune backend unavailable"):
            call_command(
                "quickscale_backups_prune", stdout=StringIO(), stderr=StringIO()
            )


@pytest.mark.django_db
def test_backups_validate_command_requires_existing_artifact() -> None:
    mock_validate = MagicMock(
        side_effect=BackupError("Backup artifact not found: 999999")
    )
    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"validate_artifact": mock_validate},
    ):
        with pytest.raises(CommandError, match="Backup artifact not found"):
            call_command(
                "quickscale_backups_validate",
                "999999",
                stdout=StringIO(),
                stderr=StringIO(),
            )


@pytest.mark.django_db
def test_backups_validate_command_reports_validation_issues(
    backup_artifact: BackupArtifact,
) -> None:
    mock_validate = MagicMock(
        return_value={
            "artifact_id": backup_artifact.pk,
            "issues": ["checksum mismatch detected", "size mismatch detected"],
            "valid": False,
        }
    )
    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"validate_artifact": mock_validate},
    ):
        with pytest.raises(
            CommandError,
            match="checksum mismatch detected; size mismatch detected",
        ):
            call_command(
                "quickscale_backups_validate",
                str(backup_artifact.pk),
                stdout=StringIO(),
                stderr=StringIO(),
            )

    mock_validate.assert_called_once_with(artifact_id=backup_artifact.pk)


@pytest.mark.django_db
def test_backups_validate_command_reports_success(
    backup_artifact: BackupArtifact,
) -> None:
    stdout = StringIO()
    mock_validate = MagicMock(
        return_value={
            "artifact_id": backup_artifact.pk,
            "issues": [],
            "valid": True,
        }
    )
    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"validate_artifact": mock_validate},
    ):
        call_command(
            "quickscale_backups_validate",
            str(backup_artifact.pk),
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_validate.assert_called_once_with(artifact_id=backup_artifact.pk)
    assert stdout.getvalue() == f"Validated artifact {backup_artifact.pk}\n"


def test_backups_report_command_renders_snapshot_summary() -> None:
    stdout = StringIO()
    mock_report = MagicMock(
        return_value={
            "snapshot_id": "snap-report",
            "status": "ready",
            "source_environment": "local",
            "confirmation_value": "db-20260402.dump",
            "local_root_path": "/tmp/backups/snap-report",
            "remote_root_key": "ops/backups/snapshots/snap-report",
            "failure_note": "",
            "capture_outcome": "full",
            "authoritative_dump": {
                "artifact_id": 12,
                "filename": "db-20260402.dump",
            },
            "rollback_pin": {
                "active": True,
                "expires_at": "2026-04-06T18:00:00+00:00",
                "reason": "production rollback window",
            },
            "sidecar_summary": {
                "media-sync-manifest.json": {
                    "kind": "media_sync_manifest",
                    "status": "ready",
                    "manifest_status": "ready",
                }
            },
        }
    )

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"fetch_snapshot_report": mock_report},
    ):
        call_command(
            "quickscale_backups_report", "snap-report", stdout=stdout, stderr=StringIO()
        )

    mock_report.assert_called_once_with("snap-report", sidecar_payloads=[])
    assert stdout.getvalue() == (
        "Snapshot id: snap-report\n"
        "Status: ready\n"
        "Source environment: local\n"
        "Artifact id: 12\n"
        "Filename: db-20260402.dump\n"
        "Confirmation value: db-20260402.dump\n"
        "Local root: /tmp/backups/snap-report\n"
        "Remote root: ops/backups/snapshots/snap-report\n"
        "Rollback pin active: true\n"
        "Rollback pin expires at: 2026-04-06T18:00:00+00:00\n"
        "Rollback pin reason: production rollback window\n"
        "Sidecar media-sync-manifest.json: ready (ready)\n"
    )


def test_backups_pin_command_sets_rollback_pin() -> None:
    stdout = StringIO()
    mock_pin = MagicMock(
        return_value={
            "snapshot_id": "snap-pin",
            "rollback_pin": {
                "active": True,
                "expires_at": "2026-04-06T18:00:00+00:00",
                "reason": "production rollback window",
            },
        }
    )

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"set_rollback_pin": mock_pin},
    ):
        call_command(
            "quickscale_backups_pin",
            "snap-pin",
            "--hours",
            "6",
            "--reason",
            "production rollback window",
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_pin.assert_called_once_with(
        snapshot_id="snap-pin",
        hours=6,
        reason="production rollback window",
    )
    assert stdout.getvalue() == (
        "Pinned snapshot snap-pin\n"
        "Rollback pin active: true\n"
        "Rollback pin expires at: 2026-04-06T18:00:00+00:00\n"
        "Rollback pin reason: production rollback window\n"
    )


def test_backups_pin_command_clears_rollback_pin() -> None:
    stdout = StringIO()
    mock_clear = MagicMock(
        return_value={
            "snapshot_id": "snap-pin",
            "rollback_pin": {
                "active": False,
                "expires_at": None,
                "reason": "",
            },
        }
    )

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"clear_rollback_pin": mock_clear},
    ):
        call_command(
            "quickscale_backups_pin",
            "snap-pin",
            "--clear",
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_clear.assert_called_once_with(snapshot_id="snap-pin")
    assert stdout.getvalue() == (
        "Cleared rollback pin for snapshot snap-pin\n"
        "Rollback pin active: false\n"
        "Rollback pin expires at: none\n"
        "Rollback pin reason: none\n"
    )


def test_backups_pin_command_dry_run_reports_without_writing() -> None:
    stdout = StringIO()
    mock_pin = MagicMock()

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"set_rollback_pin": mock_pin},
    ):
        call_command(
            "quickscale_backups_pin",
            "snap-pin",
            "--hours",
            "6",
            "--reason",
            "production rollback window",
            "--dry-run",
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_pin.assert_not_called()
    assert stdout.getvalue() == (
        "Dry run: would pin snapshot snap-pin for 6 hours "
        "(reason: production rollback window); no change written.\n"
    )


def test_backups_pin_command_dry_run_json_serializes_the_preview() -> None:
    stdout = StringIO()
    mock_clear = MagicMock()

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"clear_rollback_pin": mock_clear},
    ):
        call_command(
            "quickscale_backups_pin",
            "snap-pin",
            "--clear",
            "--dry-run",
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    mock_clear.assert_not_called()
    assert json.loads(stdout.getvalue()) == {
        "dry_run": True,
        "operation": "clear_rollback_pin",
        "snapshot_id": "snap-pin",
    }


def test_backups_create_refuses_scheduled_runs_when_disabled(settings) -> None:
    """Rule 1 (D3): a module switched off runs none of its scheduled jobs."""
    settings.QS_BACKUPS_ENABLED = False

    with pytest.raises(CommandError, match="scheduled runs do not run"):
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            stdout=StringIO(),
            stderr=StringIO(),
        )


def test_backups_create_keeps_manual_runs_when_disabled(settings) -> None:
    """Operator invocations stay available while off, like the retained admin."""
    settings.QS_BACKUPS_ENABLED = False
    report = {
        "snapshot_id": "snap-manual",
        "status": "ready",
        "local_root_path": "/tmp/backups/snap-manual",
        "failure_note": "",
        "capture_outcome": "full",
        "authoritative_dump": {
            "artifact_id": 1,
            "filename": "db.dump",
            "local_path": "/tmp/db.dump",
            "remote_key": "",
        },
    }
    mock_capture = MagicMock(return_value=report)

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"capture_snapshot": mock_capture},
    ):
        call_command("quickscale_backups_create", stdout=StringIO(), stderr=StringIO())

    mock_capture.assert_called_once_with(trigger="manual")


def test_backups_prune_refuses_scheduled_runs_when_disabled(settings) -> None:
    """Rule 1 (D3): a scheduled prune refuses while the module is off."""
    settings.QS_BACKUPS_ENABLED = False

    with pytest.raises(CommandError, match="scheduled runs do not run"):
        call_command(
            "quickscale_backups_prune",
            "--trigger",
            "scheduled",
            stdout=StringIO(),
            stderr=StringIO(),
        )


def test_backups_prune_keeps_admin_runs_when_disabled(settings) -> None:
    """The retained admin action keeps working while the module is off."""
    settings.QS_BACKUPS_ENABLED = False
    mock_prune = MagicMock(return_value={"deleted_count": 0})

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"prune_backups": mock_prune},
    ):
        call_command(
            "quickscale_backups_prune",
            "--trigger",
            "admin",
            stdout=StringIO(),
            stderr=StringIO(),
        )

    mock_prune.assert_called_once_with(dry_run=False)


def test_backups_prune_keeps_manual_runs_when_disabled(settings) -> None:
    """An explicit operator run stays available while the module is off."""
    settings.QS_BACKUPS_ENABLED = False
    mock_prune = MagicMock(return_value={"deleted_count": 0})

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"prune_backups": mock_prune},
    ):
        call_command(
            "quickscale_backups_prune",
            "--trigger",
            "manual",
            stdout=StringIO(),
            stderr=StringIO(),
        )

    mock_prune.assert_called_once_with(dry_run=False)


@pytest.mark.django_db
def test_backups_create_scheduled_artifact_insert_failure_reports_dump_identity(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
    settings,
    tmp_path: Path,
) -> None:
    from django.db import OperationalError

    from quickscale_core.dr_engine import _capture as capture_module

    _force_sqlite_capture(monkeypatch)
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = tmp_path / "media"
    media_root.mkdir()
    (media_root / "hero.txt").write_text("hero", encoding="utf-8")
    settings.MEDIA_ROOT = str(media_root)

    def failing_create(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise OperationalError("artifact-insert-sentinel")

    monkeypatch.setattr(
        capture_module._persistence,
        "create_artifact",
        failing_create,
    )
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == "failed"
    assert "artifact_id" not in report["authoritative_dump"]
    assert "database dump catalog write failed" in report["capture_failure"]
    assert "artifact-insert-sentinel" not in stdout.getvalue()
    assert "artifact-insert-sentinel" not in str(exc_info.value)
    dump_path = Path(report["authoritative_dump"]["local_path"])
    assert dump_path.is_file()
    assert isinstance(json.loads(dump_path.read_text(encoding="utf-8")), list)
    assert report["authoritative_dump"]["filename"] in str(exc_info.value)
    assert str(dump_path) in str(exc_info.value)
    assert "dump-only backup preserved" not in str(exc_info.value)
    persisted = BackupSnapshot.objects.get(snapshot_id=report["snapshot_id"])
    assert persisted.authoritative_dump_id is None
    assert persisted.status != BackupSnapshot.Status.READY
    assert BackupArtifact.objects.count() == 0


@pytest.mark.django_db
def test_backups_create_scheduled_post_ready_metadata_failure_keeps_ready_state(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
    settings,
    tmp_path: Path,
) -> None:
    from django.db import OperationalError

    from quickscale_core.dr_engine import _capture as capture_module

    _force_sqlite_capture(monkeypatch)
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = tmp_path / "media"
    media_root.mkdir()
    (media_root / "hero.txt").write_text("hero", encoding="utf-8")
    settings.MEDIA_ROOT = str(media_root)
    real_save_artifact = capture_module._persistence.save_artifact

    def failing_metadata_artifact(
        artifact: object,
        update_fields: list[str],
    ) -> None:
        if "metadata_json" in update_fields:
            raise OperationalError("post-ready-metadata-sentinel")
        real_save_artifact(artifact, update_fields)  # type: ignore[arg-type]

    monkeypatch.setattr(
        capture_module._persistence,
        "save_artifact",
        failing_metadata_artifact,
    )
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == _CAPTURE_OUTCOME_FULL
    assert report["status"] == "ready"
    assert report["full_backup"]["status"] == "complete"
    assert "snapshot capture state persistence failed" in report["capture_failure"]
    assert "post-ready-metadata-sentinel" not in stdout.getvalue()
    assert "post-ready-metadata-sentinel" not in str(exc_info.value)
    dump_path = Path(report["authoritative_dump"]["local_path"])
    assert dump_path.is_file()
    assert isinstance(json.loads(dump_path.read_text(encoding="utf-8")), list)
    assert report["snapshot_id"] in str(exc_info.value)
    assert "post-capture persistence failed" in str(exc_info.value)
    persisted = BackupSnapshot.objects.get(snapshot_id=report["snapshot_id"])
    assert persisted.status == BackupSnapshot.Status.READY


@pytest.mark.django_db
def test_backups_create_resume_rejects_unreadable_existing_dump(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
    settings,
    tmp_path: Path,
) -> None:
    _force_sqlite_capture(monkeypatch)
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    media_root = tmp_path / "media"
    media_root.mkdir()
    (media_root / "hero.txt").write_text("hero", encoding="utf-8")
    settings.MEDIA_ROOT = str(media_root)

    def failing_media_capture(**kwargs: object) -> object:
        del kwargs
        raise BackupError("media object unreadable")

    monkeypatch.setattr(
        "quickscale_core.dr_engine._media._capture_media_objects",
        failing_media_capture,
    )
    first_stdout = StringIO()
    with pytest.raises(CommandError):
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=first_stdout,
            stderr=StringIO(),
        )
    first_report = json.loads(first_stdout.getvalue())
    snapshot_id = first_report["snapshot_id"]
    dump_path = Path(first_report["authoritative_dump"]["local_path"])
    dump_path.unlink()
    dump_path.mkdir()
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--resume",
            snapshot_id,
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == "failed"
    assert report["status"] != "ready"
    assert report["full_backup"]["completeness"]["database"]["local_available"] is False
    assert "captured database dump failed validation" in report["capture_failure"]
    assert "Is a directory" not in stdout.getvalue()
    assert "Is a directory" not in str(exc_info.value)
    assert "dump-only backup preserved" not in str(exc_info.value)


@pytest.mark.django_db
def test_backups_create_resume_new_dump_artifact_insert_failure_reports_dump_identity(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from django.db import OperationalError

    from quickscale_core.dr_engine import _capture as capture_module

    _force_sqlite_capture(monkeypatch)
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    snapshot_id = "snap-resume-insert"
    BackupSnapshot.objects.create(
        snapshot_id=snapshot_id,
        status=BackupSnapshot.Status.PENDING,
        source_environment="local",
        local_root_path=str(tmp_path / "resume-snapshot"),
        child_descriptors_json={"sidecars": {}},
    )

    def failing_create(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise OperationalError("resume-artifact-insert-sentinel")

    monkeypatch.setattr(
        capture_module._persistence,
        "create_artifact",
        failing_create,
    )
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--resume",
            snapshot_id,
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == "failed"
    assert "artifact_id" not in report["authoritative_dump"]
    assert "database dump catalog write failed" in report["capture_failure"]
    assert "resume-artifact-insert-sentinel" not in stdout.getvalue()
    assert "resume-artifact-insert-sentinel" not in str(exc_info.value)
    dump_path = Path(report["authoritative_dump"]["local_path"])
    assert dump_path.is_file()
    assert isinstance(json.loads(dump_path.read_text(encoding="utf-8")), list)
    assert report["authoritative_dump"]["filename"] in str(exc_info.value)
    assert str(dump_path) in str(exc_info.value)
    assert "dump-only backup preserved" not in str(exc_info.value)
    persisted = BackupSnapshot.objects.get(snapshot_id=snapshot_id)
    assert persisted.authoritative_dump_id is None
    assert BackupArtifact.objects.count() == 0


@pytest.mark.django_db
@override_settings(
    QS_BACKUPS_TARGET_MODE="private_remote",
    QS_BACKUPS_REMOTE_BUCKET_NAME="private-backups",
    QS_BACKUPS_REMOTE_REGION_NAME="us-east-1",
    QS_BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR="TEST_BACKUPS_ACCESS_KEY",
    QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR="TEST_BACKUPS_SECRET_KEY",
)
def test_backups_create_remote_key_write_failure_reports_catalog_stage(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from django.db import OperationalError

    from quickscale_core.dr_engine import _capture as capture_module

    _force_sqlite_capture(monkeypatch)
    monkeypatch.setenv("TEST_BACKUPS_ACCESS_KEY", "key-id")
    monkeypatch.setenv("TEST_BACKUPS_SECRET_KEY", "secret-key")
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])
    uploaded_keys: list[str] = []

    def fake_upload(*args: object, **kwargs: object) -> str:
        del args
        key = f"{kwargs['snapshot_remote_root']}/{kwargs['relative_path']}"
        uploaded_keys.append(key)
        return key

    def fake_delete(remote_key: str, policy: object) -> None:
        del policy
        deleted_keys.append(remote_key)

    deleted_keys: list[str] = []
    real_save_artifact = capture_module._persistence.save_artifact

    def failing_remote_key_save(artifact: object, update_fields: list[str]) -> None:
        if list(update_fields) == ["remote_key", "updated_at"]:
            raise OperationalError("remote-key-save-sentinel")
        real_save_artifact(artifact, update_fields)  # type: ignore[arg-type]

    monkeypatch.setattr(
        "quickscale_core.dr_engine._remote._upload_snapshot_child_to_private_remote",
        fake_upload,
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._remote._delete_private_remote_key",
        fake_delete,
    )
    monkeypatch.setattr(
        capture_module._persistence,
        "save_artifact",
        failing_remote_key_save,
    )
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    report = json.loads(stdout.getvalue())
    assert report["capture_outcome"] == _CAPTURE_OUTCOME_DUMP_ONLY
    assert report["status"] == "failed"
    assert "database dump catalog write failed" in report["capture_failure"]
    assert report["authoritative_dump"]["remote_key"] == ""
    database_contract = report["full_backup"]["completeness"]["database"]
    assert database_contract["local_available"] is True
    assert database_contract["remote_available"] is False
    dump_path = Path(report["authoritative_dump"]["local_path"])
    assert dump_path.is_file()
    assert isinstance(json.loads(dump_path.read_text(encoding="utf-8")), list)
    assert uploaded_keys == deleted_keys
    assert len(deleted_keys) == 1
    assert deleted_keys[0] not in stdout.getvalue()
    assert deleted_keys[0] not in str(exc_info.value)
    assert "remote-key-save-sentinel" not in stdout.getvalue()
    assert "remote-key-save-sentinel" not in str(exc_info.value)
    assert BackupArtifact.objects.get().remote_key == ""
    assert BackupSnapshot.objects.get().status == BackupSnapshot.Status.FAILED


@pytest.mark.django_db
def test_backups_create_initial_snapshot_insert_failure_is_safe(
    backup_policy,
    local_backup_settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from django.db import OperationalError

    from quickscale_core.dr_engine import _capture as capture_module

    _force_sqlite_capture(monkeypatch)
    backup_policy.local_directory = str(local_backup_settings)
    backup_policy.save(update_fields=["local_directory", "updated_at"])

    def failing_snapshot_insert(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise OperationalError("snapshot-insert-sentinel")

    monkeypatch.setattr(
        capture_module._persistence,
        "create_snapshot",
        failing_snapshot_insert,
    )
    stdout = StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "quickscale_backups_create",
            "--trigger",
            "scheduled",
            "--json",
            stdout=stdout,
            stderr=StringIO(),
        )

    assert stdout.getvalue() == ""
    message = str(exc_info.value)
    assert "initial snapshot catalog write failed" in message
    assert "snapshot-insert-sentinel" not in message
    assert BackupSnapshot.objects.count() == 0
    assert BackupArtifact.objects.count() == 0
    assert not list(local_backup_settings.rglob("*.dump"))
