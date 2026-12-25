"""Failure-path tests for DR capture, metadata, and snapshot state helpers.

The capture orchestration reports remote, persistence and sidecar faults without
masking the retained local dump.  These tests exercise those refusals with
in-memory snapshot and artifact doubles, so no database is required.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import quickscale_core.dr_engine._capture as _capture
import quickscale_core.dr_engine._metadata as _metadata
import quickscale_core.dr_engine._state as _state
import quickscale_core.purge_authority as purge_authority
from quickscale_core.dr_engine import _primitives
from quickscale_core.dr_engine.primitives import BackupPolicySnapshot
from quickscale_core.purge_authority import PurgeHistoryRecord

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)


def _policy(**overrides: object) -> BackupPolicySnapshot:
    values: dict[str, object] = {
        "retention_days": 30,
        "naming_prefix": "quickscale",
        "target_mode": "local",
        "local_directory": "/var/backups",
        "remote_bucket_name": "",
        "remote_prefix": "snapshots",
        "remote_endpoint_url": "",
        "remote_region_name": "",
        "remote_access_key_id_env_var": "ACCESS_KEY",
        "remote_secret_access_key_env_var": "SECRET_KEY",
        "automation_enabled": False,
        "schedule": "",
    }
    return BackupPolicySnapshot(**(values | overrides))  # type: ignore[arg-type]


def _snapshot(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "snapshot_id": "snapshot-1",
        "remote_root_key": "snapshots/root",
        "child_descriptors_json": {
            "database": {"relative_path": "database/dump", "status": "pending"},
            "sidecars": {},
        },
        "status": "pending",
        "failure_note": "",
        "local_root_path": "/var/backups/snapshot-1",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _artifact(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "remote_key": "",
        "filename": "dump.dump",
        "status": "pending",
        "metadata_json": {},
        "validation_notes": "",
        "local_path": "",
        "backup_format": "pg_dump_custom",
        "checksum_sha256": "checksum",
        "size_bytes": 3,
        "storage_target": "local",
        "remote_bucket_name": "",
        "remote_endpoint_url": "",
        "remote_region_name": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


# -- _state -------------------------------------------------------------------


def test_mark_snapshot_failed_records_child_descriptors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failure note and refreshed descriptors are persisted together."""
    saved: dict[str, object] = {}
    snapshot = _snapshot()
    monkeypatch.setattr(
        _state._persistence,
        "save_snapshot",
        lambda snap, update_fields: saved.update(fields=update_fields),
    )

    _state._mark_snapshot_failed(
        snapshot,
        failure_note="snapshot preparation failed",
        child_descriptors_json={"database": {}},
    )

    assert snapshot.status == "failed"
    assert snapshot.failure_note == "snapshot preparation failed"
    assert saved["fields"] == [
        "status",
        "failure_note",
        "updated_at",
        "child_descriptors_json",
    ]


def test_mark_remote_upload_failure_keeps_the_local_dump(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed upload marks the artifact failed but retains its local path."""
    saved: dict[str, object] = {}
    artifact = _artifact(remote_key="remote/key", status="ready")
    monkeypatch.setattr(
        _state._persistence,
        "save_artifact",
        lambda art, update_fields: saved.update(fields=update_fields),
    )
    monkeypatch.setattr(_state._django_timezone, "now", lambda: NOW)

    _state._mark_remote_upload_failure(
        artifact,
        local_path=Path("/var/backups/dump.dump"),
        error=_primitives.BackupError("upload broke"),
    )

    assert artifact.remote_key == ""
    assert artifact.status == "failed"
    assert "remote upload failed" in artifact.validation_notes
    assert artifact.metadata_json["remote_upload_error"] == "upload broke"
    assert "local_path" in saved["fields"]


def test_rollback_remote_upload_reports_a_refused_delete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cleanup refusal is returned so the capture can name the remote key."""
    monkeypatch.setattr(
        _state._remote,
        "_delete_private_remote_key",
        lambda key, policy: (_ for _ in ()).throw(RuntimeError("delete denied")),
    )

    result = _state._rollback_remote_upload_after_persistence_failure(
        _artifact(), remote_key="remote/key", policy=_policy()
    )

    assert result == "delete denied"


def test_prune_failure_note_survives_a_persistence_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A prune warning is recorded in memory even when its save is refused."""
    artifact = _artifact(validation_notes="existing note")
    monkeypatch.setattr(
        _state._persistence,
        "save_artifact",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("save failed")),
    )
    monkeypatch.setattr(_state._django_timezone, "now", lambda: NOW)

    _state._record_prune_failure_without_masking_success(
        artifact, error=RuntimeError("prune failed")
    )

    assert artifact.validation_notes.startswith("existing note; prune failed")
    assert artifact.metadata_json["prune_error"] == "prune failed"


def test_snapshot_payload_path_falls_back_to_the_snapshot_root() -> None:
    """An artifact without a local path resolves under its snapshot root."""
    snapshot = _snapshot()
    artifact = _artifact(filename="dump.dump")

    resolved = _state._resolve_snapshot_database_local_path(snapshot, artifact)

    assert resolved == Path("/var/backups/snapshot-1") / "database" / "dump.dump"


def test_descriptor_copy_marks_media_deleted() -> None:
    """A media descriptor joins the database and sidecars in the deleted state."""
    updated = _state._mark_snapshot_descriptors_deleted(
        {
            "database": {"status": "ready"},
            "sidecars": {"media": {"status": "ready"}},
            "media": {"status": "ready"},
        }
    )

    assert updated["database"]["status"] == "deleted"
    assert updated["sidecars"]["media"]["status"] == "deleted"
    assert updated["media"]["status"] == "deleted"


def test_artifact_snapshot_lookup_delegates_to_persistence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The state helper keeps persistence as the single lookup owner."""
    sentinel = object()
    monkeypatch.setattr(
        _state._persistence,
        "get_authoritative_snapshot_for_artifact",
        lambda artifact: sentinel,
    )

    assert _state._get_authoritative_snapshot_for_artifact(_artifact()) is sentinel


def test_artifact_remote_policy_uses_the_artifact_location() -> None:
    """A private-remote artifact keeps its own bucket and endpoint."""
    artifact = _artifact(
        storage_target="private_remote",
        remote_bucket_name="artifact-bucket",
        remote_endpoint_url="https://artifact.example",
        remote_region_name="artifact-region",
    )
    fallback = _policy(
        target_mode="private_remote",
        remote_bucket_name="fallback-bucket",
        remote_endpoint_url="https://fallback.example",
        remote_region_name="fallback-region",
    )

    resolved = _state._resolve_artifact_remote_policy(artifact, fallback)

    assert resolved.target_mode == "private_remote"
    assert resolved.remote_bucket_name == "artifact-bucket"
    assert resolved.remote_endpoint_url == "https://artifact.example"
    assert resolved.remote_region_name == "artifact-region"


def test_get_snapshot_delegates_to_persistence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Snapshot lookup is owned by the persistence provider."""
    sentinel = object()
    monkeypatch.setattr(
        _state._persistence, "get_backup_snapshot", lambda snapshot_id: sentinel
    )

    assert _state.get_backup_snapshot("snapshot-1") is sentinel


# -- _metadata ----------------------------------------------------------------


def test_storage_helpers_load_behind_the_typed_boundary() -> None:
    """The storage service module is importable through the metadata helper."""
    module = _metadata._load_storage_helpers()

    assert module.__name__ == "quickscale_modules_storage.services"


def test_unsupported_engine_has_no_server_version_query() -> None:
    """An engine without a documented query reports no server version."""
    assert _metadata._get_database_server_version("django.db.backends.oracle") is None


def test_source_history_records_effects_completion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A completed file deletion is recorded with the purge history."""
    record = PurgeHistoryRecord(
        table_name="history",
        organization_id=uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=NOW,
        effects_completed_at=NOW,
    )
    monkeypatch.setattr(purge_authority, "read_purge_history", lambda: (record,))

    history = _metadata._collect_source_purge_history()

    assert history == [
        {
            "table_name": "history",
            "organization_id": str(record.organization_id),
            "purge_id": str(record.purge_id),
            "completed_at": "2026-11-17T12:00:00+00:00",
            "effects_completed_at": "2026-11-17T12:00:00+00:00",
        }
    ]


# -- _capture -----------------------------------------------------------------


def test_complete_capture_reports_a_non_backup_upload_fault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unexpected upload fault is wrapped as a snapshot capture failure."""
    calls: list[str] = []
    monkeypatch.setattr(
        _capture._remote,
        "_upload_snapshot_child_to_private_remote",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("network down")),
    )
    monkeypatch.setattr(
        _capture._state,
        "_mark_remote_upload_failure",
        lambda *args, **kwargs: calls.append("upload failure"),
    )
    monkeypatch.setattr(
        _capture._state,
        "_mark_snapshot_failed",
        lambda *args, **kwargs: calls.append("snapshot failed"),
    )

    with pytest.raises(_primitives.BackupError, match="Private remote upload failed"):
        _capture._complete_capture_after_dump(
            _artifact(),
            _snapshot(),
            resolved_policy=_policy(target_mode="private_remote"),
            local_path=tmp_path / "dump.dump",
            remote_uploader=None,
            remote_deleter=None,
            child_descriptors_json={"database": {"relative_path": "database/dump"}},
            previous_failure_note="",
            now=NOW,
        )

    assert calls == ["upload failure", "snapshot failed"]


def test_complete_capture_reports_cleanup_failure_after_upload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A persistence failure names whether the uploaded remote key was cleaned."""
    monkeypatch.setattr(
        _capture._remote,
        "_upload_snapshot_child_to_private_remote",
        lambda *args, **kwargs: "remote/key",
    )
    monkeypatch.setattr(
        _capture._persistence,
        "save_artifact",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("db down")),
    )
    monkeypatch.setattr(
        _capture._state,
        "_rollback_remote_upload_after_persistence_failure",
        lambda *args, **kwargs: "cleanup denied",
    )
    monkeypatch.setattr(
        _capture._state, "_mark_snapshot_failed", lambda *args, **kwargs: None
    )

    with pytest.raises(
        _primitives.BackupError, match="Uploaded remote cleanup failed: cleanup denied"
    ):
        _capture._complete_capture_after_dump(
            _artifact(),
            _snapshot(),
            resolved_policy=_policy(target_mode="private_remote"),
            local_path=tmp_path / "dump.dump",
            remote_uploader=None,
            remote_deleter=None,
            child_descriptors_json={"database": {"relative_path": "database/dump"}},
            previous_failure_note="",
            now=NOW,
        )


def test_complete_capture_persists_sidecar_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed sidecar keeps the snapshot failed and names the failing set."""
    snapshot = _snapshot()
    artifact = _artifact(status="ready")
    monkeypatch.setattr(
        _capture._sidecar,
        "_capture_snapshot_sidecars",
        lambda **kwargs: ({"database": {}}, ["media capture failed"]),
    )
    monkeypatch.setattr(
        _capture._persistence, "save_snapshot", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        _capture._state,
        "_persist_snapshot_metadata_on_artifact",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(_capture._prune, "prune_expired_backups", lambda **kwargs: None)

    result = _capture._complete_capture_after_dump(
        artifact,
        snapshot,
        resolved_policy=_policy(),
        local_path=tmp_path / "dump.dump",
        remote_uploader=None,
        remote_deleter=None,
        child_descriptors_json={"database": {}},
        previous_failure_note="",
        now=NOW,
    )

    assert result is artifact
    assert snapshot.status == "failed"
    assert "media capture failed" in snapshot.failure_note


def test_complete_capture_marks_a_clean_snapshot_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clean sidecar set readies the artifact and clears the prior note."""
    snapshot = _snapshot()
    artifact = _artifact(status="pending", validation_notes="older note")
    saved: list[list[str]] = []
    monkeypatch.setattr(
        _capture._sidecar,
        "_capture_snapshot_sidecars",
        lambda **kwargs: ({"database": {}, "sidecars": {}}, []),
    )
    monkeypatch.setattr(
        _capture._persistence,
        "save_snapshot",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        _capture._persistence,
        "save_artifact",
        lambda art, update_fields: saved.append(update_fields),
    )
    monkeypatch.setattr(
        _capture._state, "_clear_appended_artifact_note", lambda *args: True
    )
    monkeypatch.setattr(
        _capture._state,
        "_persist_snapshot_metadata_on_artifact",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(_capture._prune, "prune_expired_backups", lambda **kwargs: None)

    _capture._complete_capture_after_dump(
        artifact,
        snapshot,
        resolved_policy=_policy(),
        local_path=tmp_path / "dump.dump",
        remote_uploader=None,
        remote_deleter=None,
        child_descriptors_json={"database": {}},
        previous_failure_note="older note",
        now=NOW,
    )

    assert artifact.status == "ready"
    assert snapshot.status == "ready"
    assert snapshot.failure_note == ""
    assert saved == [["status", "updated_at"], ["validation_notes", "updated_at"]]


def test_complete_capture_records_a_prune_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A prune fault is recorded without masking the successful capture."""
    recorded: list[Exception] = []
    monkeypatch.setattr(
        _capture._sidecar,
        "_capture_snapshot_sidecars",
        lambda **kwargs: ({"database": {}}, []),
    )
    monkeypatch.setattr(
        _capture._persistence, "save_snapshot", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        _capture._persistence, "save_artifact", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        _capture._state, "_clear_appended_artifact_note", lambda *args: False
    )
    monkeypatch.setattr(
        _capture._state,
        "_persist_snapshot_metadata_on_artifact",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        _capture._prune,
        "prune_expired_backups",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("prune failed")),
    )
    monkeypatch.setattr(
        _capture._state,
        "_record_prune_failure_without_masking_success",
        lambda artifact, error: recorded.append(error),
    )

    result = _capture._complete_capture_after_dump(
        _artifact(),
        _snapshot(),
        resolved_policy=_policy(),
        local_path=tmp_path / "dump.dump",
        remote_uploader=None,
        remote_deleter=None,
        child_descriptors_json={"database": {}},
        previous_failure_note="",
        now=NOW,
    )

    assert result is not None
    assert [str(error) for error in recorded] == ["prune failed"]


def test_complete_capture_failed_spliced_descriptor_blocks_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rival's failed verification descriptor cannot let capture commit ready."""
    snapshot = _snapshot(
        local_root_path=str(tmp_path),
        child_descriptors_json={"sidecars": {}},
    )
    artifact = _artifact(status="pending")
    rival_failed = {
        "status": "failed",
        "checksum_sha256": "rival",
        "error": "upload failed",
    }
    monkeypatch.setattr(
        _capture._sidecar,
        "_capture_snapshot_sidecars",
        lambda **kwargs: (
            {
                "database": {},
                "sidecars": {
                    "promotion-verification.json": {
                        "status": "ready",
                        "checksum_sha256": "capture",
                    }
                },
            },
            [],
        ),
    )
    monkeypatch.setattr(
        _state,
        "get_backup_snapshot",
        lambda snapshot_id: SimpleNamespace(
            child_descriptors_json={
                "sidecars": {"promotion-verification.json": dict(rival_failed)}
            }
        ),
    )
    monkeypatch.setattr(
        _capture._persistence, "save_snapshot", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        _capture._state,
        "_persist_snapshot_metadata_on_artifact",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(_capture._prune, "prune_expired_backups", lambda **kwargs: None)

    _capture._complete_capture_after_dump(
        artifact,
        snapshot,
        resolved_policy=_policy(),
        local_path=tmp_path / "dump.dump",
        remote_uploader=None,
        remote_deleter=None,
        child_descriptors_json={"database": {}},
        previous_failure_note="",
        now=NOW,
    )

    assert snapshot.status == "failed"
    assert artifact.status == "pending"
    assert "promotion-verification.json" in snapshot.failure_note
    assert not getattr(snapshot, "_capture_ready_committed", False)


def test_capture_save_preserves_concurrent_verification_descriptor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A capture save adopts the append's newer descriptor, not its own stale one."""
    old_descriptor = {
        "status": "ready",
        "checksum_sha256": "old",
        "metadata": {"manifest_status": "reserved"},
    }
    live_bytes = b'{"reports": [{"route": "rival"}]}\n'
    (tmp_path / "promotion-verification.json").write_bytes(live_bytes)
    committed_descriptor = {
        "status": "ready",
        "checksum_sha256": hashlib.sha256(live_bytes).hexdigest(),
        "size_bytes": len(live_bytes),
        "metadata": {"manifest_status": "next"},
    }
    snapshot = _snapshot(
        local_root_path=str(tmp_path),
        child_descriptors_json={
            "sidecars": {"promotion-verification.json": dict(old_descriptor)}
        },
    )
    catalog_state: dict[str, object] = {
        "sidecars": {"promotion-verification.json": dict(committed_descriptor)}
    }
    monkeypatch.setattr(
        _state,
        "get_backup_snapshot",
        lambda snapshot_id: SimpleNamespace(child_descriptors_json=catalog_state),
    )
    outgoing = {
        "sidecars": {
            "promotion-verification.json": {
                "status": "ready",
                "checksum_sha256": "capture",
                "metadata": {"manifest_status": "reserved"},
            }
        }
    }
    saved: list[dict[str, object]] = []
    monkeypatch.setattr(
        _capture._persistence,
        "save_snapshot",
        lambda snap, update_fields: saved.append(snap.child_descriptors_json),
    )

    _capture._verification_publication._save_snapshot_preserving_verification_descriptor(
        snapshot,
        outgoing,
        dict(old_descriptor),
        ["child_descriptors_json", "updated_at"],
    )

    assert saved == [outgoing]
    assert outgoing["sidecars"]["promotion-verification.json"] == committed_descriptor


def test_capture_save_refuses_when_lock_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lock failure fails the save explicitly without replacing the catalog."""
    snapshot = _snapshot(
        local_root_path=str(tmp_path),
        child_descriptors_json={
            "sidecars": {
                "promotion-verification.json": {
                    "status": "ready",
                    "checksum_sha256": "old",
                }
            }
        },
    )

    outgoing = {
        "sidecars": {
            "promotion-verification.json": {
                "status": "ready",
                "checksum_sha256": "capture",
            }
        }
    }
    saved: list[dict[str, object]] = []
    monkeypatch.setattr(
        _capture._persistence,
        "save_snapshot",
        lambda snap, update_fields: saved.append(snap.child_descriptors_json),
    )
    real_open = os.open

    def failing_lock_open(path: object, *args: object, **kwargs: object) -> int:
        if ".lock" in str(path):
            raise OSError(24, "Too many open files")
        return real_open(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "open", failing_lock_open)
    with pytest.raises(_primitives.BackupError, match="Unable to lock"):
        _capture._verification_publication._save_snapshot_preserving_verification_descriptor(
            snapshot,
            outgoing,
            {"status": "ready", "checksum_sha256": "old"},
            ["child_descriptors_json", "updated_at"],
        )

    assert saved == []


def test_capture_save_keeps_capture_generation_over_prior_failed_append(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An append committed before capture's read is captured evidence, not clobbered."""
    failed_descriptor = {
        "status": "failed",
        "checksum_sha256": "new",
        "error": "upload failed",
    }
    live_bytes = b'{"reports": [{"route": "prior"}]}\n'
    (tmp_path / "promotion-verification.json").write_bytes(live_bytes)
    capture_descriptor = {
        "status": "ready",
        "checksum_sha256": hashlib.sha256(live_bytes).hexdigest(),
        "size_bytes": len(live_bytes),
        "remote_key": "snapshots/snap/captured.json",
    }
    snapshot = _snapshot(
        local_root_path=str(tmp_path),
        child_descriptors_json={
            "sidecars": {"promotion-verification.json": dict(failed_descriptor)}
        },
    )
    snapshot._capture_verification_baseline = dict(failed_descriptor)
    monkeypatch.setattr(
        _state,
        "get_backup_snapshot",
        lambda snapshot_id: SimpleNamespace(
            child_descriptors_json={
                "sidecars": {"promotion-verification.json": dict(failed_descriptor)}
            }
        ),
    )
    outgoing = {"sidecars": {"promotion-verification.json": dict(capture_descriptor)}}
    saved: list[dict[str, object]] = []
    monkeypatch.setattr(
        _capture._persistence,
        "save_snapshot",
        lambda snap, update_fields: saved.append(snap.child_descriptors_json),
    )

    # The entry baseline predates the failed append; the capture-time
    # generation recorded on the snapshot supersedes it.
    _capture._verification_publication._save_snapshot_preserving_verification_descriptor(
        snapshot,
        outgoing,
        {"status": "reserved", "checksum_sha256": "old"},
        ["child_descriptors_json", "updated_at"],
    )

    assert saved == [outgoing]
    assert outgoing["sidecars"]["promotion-verification.json"] == capture_descriptor


def test_capture_save_refuses_stale_descriptor_after_rival_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rival rename without a catalog commit cannot leave a stale ready descriptor."""
    baseline_descriptor = {
        "status": "ready",
        "checksum_sha256": "baseline",
        "metadata": {"manifest_status": "reserved"},
    }
    snapshot = _snapshot(
        local_root_path=str(tmp_path),
        child_descriptors_json={
            "sidecars": {"promotion-verification.json": dict(baseline_descriptor)}
        },
    )
    monkeypatch.setattr(
        _state,
        "get_backup_snapshot",
        lambda snapshot_id: SimpleNamespace(
            child_descriptors_json={
                "sidecars": {"promotion-verification.json": dict(baseline_descriptor)}
            }
        ),
    )
    (tmp_path / "promotion-verification.json").write_bytes(b'{"reports": []}\n')
    outgoing = {
        "sidecars": {
            "promotion-verification.json": {
                "status": "ready",
                "checksum_sha256": "stale-capture-checksum",
                "metadata": {"manifest_status": "reserved"},
            }
        }
    }
    saved: list[dict[str, object]] = []
    monkeypatch.setattr(
        _capture._persistence,
        "save_snapshot",
        lambda snap, update_fields: saved.append(snap.child_descriptors_json),
    )

    with pytest.raises(_primitives.BackupError, match="changed during capture"):
        _capture._verification_publication._save_snapshot_preserving_verification_descriptor(
            snapshot,
            outgoing,
            dict(baseline_descriptor),
            ["child_descriptors_json", "updated_at"],
        )

    assert saved == []


def test_capture_intermediate_save_skips_live_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Intermediate saves skip the live check so resume can reconcile later."""
    snapshot = _snapshot(
        local_root_path=str(tmp_path),
        child_descriptors_json={
            "sidecars": {
                "promotion-verification.json": {
                    "status": "ready",
                    "checksum_sha256": "baseline",
                }
            }
        },
    )
    monkeypatch.setattr(
        _state,
        "get_backup_snapshot",
        lambda snapshot_id: SimpleNamespace(
            child_descriptors_json={
                "sidecars": {
                    "promotion-verification.json": {
                        "status": "ready",
                        "checksum_sha256": "baseline",
                    }
                }
            }
        ),
    )
    (tmp_path / "promotion-verification.json").write_bytes(b'{"reports": []}\n')
    outgoing = {
        "sidecars": {
            "promotion-verification.json": {
                "status": "ready",
                "checksum_sha256": "stale-intermediate",
            }
        }
    }
    saved: list[dict[str, object]] = []
    monkeypatch.setattr(
        _capture._persistence,
        "save_snapshot",
        lambda snap, update_fields: saved.append(snap.child_descriptors_json),
    )

    _capture._verification_publication._save_snapshot_preserving_verification_descriptor(
        snapshot,
        outgoing,
        {"status": "ready", "checksum_sha256": "baseline"},
        ["child_descriptors_json", "updated_at"],
        verify_live=False,
    )

    assert saved == [outgoing]


def test_resume_link_saves_without_verification_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lock-directory failure cannot strand a created dump on resume."""
    root = tmp_path / "root"
    root.mkdir()
    lock_directory = tmp_path / "locks"
    lock_directory.mkdir()
    snapshot = _snapshot(
        local_root_path=str(root),
        child_descriptors_json={
            "database": {"relative_path": "database/dump", "status": "pending"},
            "sidecars": {},
        },
    )
    artifact = _artifact()
    snapshot.authoritative_dump = artifact
    monkeypatch.setattr(
        _capture._state, "get_backup_snapshot", lambda snapshot_id: snapshot
    )
    monkeypatch.setattr(
        _capture, "_validate_resume_preconditions", lambda snap, policy: policy
    )
    monkeypatch.setattr(
        _capture._paths,
        "_build_snapshot_lock_directory",
        lambda snap: lock_directory,
    )
    monkeypatch.setattr(
        _capture._lock,
        "_backup_creation_lock",
        lambda *args, **kwargs: nullcontext(),
    )
    monkeypatch.setattr(
        _capture, "_capture_snapshot_error_context", lambda snap: nullcontext()
    )
    monkeypatch.setattr(_capture._persistence, "refresh_snapshot", lambda snap: None)
    lock_failure_armed = {"armed": False}

    def fake_resume_existing(art: object, snap: object, policy: object) -> Path:
        lock_failure_armed["armed"] = True
        return tmp_path / "dump.dump"

    monkeypatch.setattr(_capture, "_resume_existing_artifact", fake_resume_existing)
    completed: list[dict[str, object]] = []

    def fake_complete(art: object, snap: object, **kwargs: object) -> object:
        completed.append(kwargs)
        return art

    monkeypatch.setattr(_capture, "_complete_capture_after_dump", fake_complete)
    real_ensure = _capture._primitives._ensure_private_directory

    def gating_ensure(directory: Path) -> Path:
        if lock_failure_armed["armed"] and Path(directory) == tmp_path:
            raise OSError(28, "No space left on device")
        return real_ensure(directory)

    monkeypatch.setattr(
        _capture._primitives, "_ensure_private_directory", gating_ensure
    )
    saved_fields: list[list[str]] = []
    monkeypatch.setattr(
        _capture._persistence,
        "save_snapshot",
        lambda snap, update_fields: saved_fields.append(list(update_fields)),
    )

    result = _capture._resume_backup_capture(
        "snapshot-1",
        trigger="manual",
        policy=_policy(),
        shell_runner=None,
        remote_uploader=None,
        remote_deleter=None,
        now=NOW,
    )

    assert result is artifact
    assert saved_fields == [["authoritative_dump", "updated_at"]]
    assert "database" in snapshot.child_descriptors_json
    assert completed


def test_resume_refuses_a_deleted_authoritative_artifact() -> None:
    """A deleted dump artifact cannot be reused by a resume."""
    with pytest.raises(_primitives.BackupError, match="has been deleted"):
        _capture._resume_existing_artifact(
            _artifact(status="deleted"), _snapshot(), _policy()
        )


def test_resume_refuses_a_missing_authoritative_dump(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A recorded artifact whose dump file vanished is not reusable."""
    monkeypatch.setattr(
        _capture._state,
        "_resolve_snapshot_database_local_path",
        lambda snapshot, artifact: tmp_path / "missing.dump",
    )

    with pytest.raises(_primitives.BackupError, match="dump file is missing"):
        _capture._resume_existing_artifact(_artifact(), _snapshot(), _policy())


def test_resume_refuses_an_invalid_authoritative_dump(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dump that fails its recorded checksum is refused."""
    dump = tmp_path / "dump.dump"
    dump.write_bytes(b"payload")
    monkeypatch.setattr(
        _capture._state,
        "_resolve_snapshot_database_local_path",
        lambda snapshot, artifact: dump,
    )
    monkeypatch.setattr(
        _capture,
        "_collect_local_backup_validation_issues",
        lambda *args, **kwargs: ["checksum mismatch"],
    )

    with pytest.raises(_primitives.BackupError, match="checksum mismatch"):
        _capture._resume_existing_artifact(_artifact(), _snapshot(), _policy())


def test_resume_refreshes_an_existing_artifact_location(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A moved dump and a pending artifact are refreshed before the upload."""
    dump = tmp_path / "dump.dump"
    dump.write_bytes(b"payload")
    artifact = _artifact(
        local_path="/old/location.dump",
        status="pending",
        metadata_json={
            _metadata.SOURCE_DATABASE_IDENTITY_KEY: {},
            _metadata.SOURCE_PURGE_HISTORY_KEY: [],
        },
    )
    saved: list[list[str]] = []
    monkeypatch.setattr(
        _capture._state,
        "_resolve_snapshot_database_local_path",
        lambda snapshot, artifact: dump,
    )
    monkeypatch.setattr(
        _capture,
        "_collect_local_backup_validation_issues",
        lambda *args, **kwargs: [],
    )
    monkeypatch.setattr(
        _capture._persistence,
        "save_artifact",
        lambda art, update_fields: saved.append(update_fields),
    )

    local_path = _capture._resume_existing_artifact(artifact, _snapshot(), _policy())

    assert local_path == dump
    assert artifact.local_path == str(dump)
    assert artifact.status == "ready"
    assert saved == [["local_path", "status", "updated_at"]]


def test_resume_new_artifact_refuses_multiple_dump_candidates(
    tmp_path: Path,
) -> None:
    """Two unrecorded dump candidates cannot be told apart on resume."""
    database_directory = tmp_path / "database"
    database_directory.mkdir()
    (database_directory / "one.dump").write_bytes(b"1")
    (database_directory / "two.dump").write_bytes(b"2")

    with pytest.raises(_primitives.BackupError, match="multiple database dump"):
        _capture._resume_new_artifact(
            _snapshot(),
            database_directory,
            engine="sqlite",
            database_name="app",
            resolved_policy=_policy(),
            shell_runner=None,
            initiated_by=None,
            trigger="manual",
            now=NOW,
            backup_connection=SimpleNamespace(settings={}),
        )


def test_resume_new_artifact_wraps_a_safe_dump_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A safe dump refusal keeps its class and names the resumed snapshot."""
    database_directory = tmp_path / "database"
    database_directory.mkdir()
    monkeypatch.setattr(
        _capture.django.db,
        "connections",
        {"default": SimpleNamespace(settings_dict={})},
    )
    monkeypatch.setattr(
        _capture._metadata, "_source_database_identity", lambda settings: {}
    )
    monkeypatch.setattr(_capture._metadata, "_collect_source_purge_history", lambda: [])
    monkeypatch.setattr(
        _capture._metadata,
        "_create_database_dump",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            _primitives.BackupConfigurationError("dump refused")
        ),
    )

    with pytest.raises(
        _primitives.BackupConfigurationError,
        match="Snapshot resume failed for snapshot 'snapshot-1': dump refused",
    ):
        _capture._resume_new_artifact(
            _snapshot(),
            database_directory,
            engine="sqlite",
            database_name="app",
            resolved_policy=_policy(),
            shell_runner=None,
            initiated_by=None,
            trigger="manual",
            now=NOW,
            backup_connection=SimpleNamespace(settings={}),
        )


def test_create_backup_refuses_an_invalid_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A policy that fails validation stops before any snapshot is created."""
    monkeypatch.setattr(
        _capture._policy,
        "_validate_policy_snapshot_internal",
        lambda policy: ["bad policy"],
    )

    with pytest.raises(_primitives.BackupConfigurationError, match="bad policy"):
        _capture.create_backup(policy=_policy(), now=NOW)


def test_resume_media_issue_tolerates_a_malformed_manifest_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A boolean manifest version is not a captured-set version."""
    monkeypatch.setattr(
        "quickscale_core.dr_engine._media._load_snapshot_media_manifest",
        lambda snapshot: {"manifest_version": True},
    )

    assert _capture._get_resume_media_issue(_snapshot()) is None


def test_validate_resume_preconditions_reports_policy_issues(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A resume policy that fails validation is refused before any lock."""
    monkeypatch.setattr(
        _capture._paths,
        "_build_snapshot_capture_resume_policy",
        lambda snapshot, policy: policy,
    )
    monkeypatch.setattr(
        _capture._policy,
        "_validate_policy_snapshot_internal",
        lambda policy: ["bad resume policy"],
    )

    with pytest.raises(_primitives.BackupConfigurationError, match="bad resume policy"):
        _capture._validate_resume_preconditions(_snapshot(), _policy())


def _allow_resume_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        _capture._paths,
        "_build_snapshot_capture_resume_policy",
        lambda snapshot, policy: policy,
    )
    monkeypatch.setattr(
        _capture._policy, "_validate_policy_snapshot_internal", lambda policy: []
    )
    monkeypatch.setattr(
        _capture._paths, "_snapshot_capture_is_complete", lambda snapshot: False
    )
    monkeypatch.setattr(_capture, "_get_resume_media_issue", lambda snapshot: None)


def test_validate_resume_preconditions_refuses_an_unprovable_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An environment mismatch whose names cannot be shown is still refused."""
    _allow_resume_policy(monkeypatch)
    snapshot = _snapshot(source_environment="stored")
    monkeypatch.setattr(_capture._metadata, "_get_source_environment", lambda: "active")
    monkeypatch.setattr(_capture, "safe_source_identity_text", lambda value: None)

    with pytest.raises(
        _primitives.BackupConfigurationError,
        match="does not match the active environment",
    ):
        _capture._validate_resume_preconditions(snapshot, _policy())


def test_validate_resume_preconditions_names_the_captured_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A provable environment mismatch names both environments."""
    _allow_resume_policy(monkeypatch)
    snapshot = _snapshot(source_environment="stored")
    monkeypatch.setattr(_capture._metadata, "_get_source_environment", lambda: "active")
    monkeypatch.setattr(_capture, "safe_source_identity_text", lambda value: str(value))

    with pytest.raises(
        _primitives.BackupConfigurationError,
        match="was captured from 'stored'",
    ):
        _capture._validate_resume_preconditions(snapshot, _policy())


def test_validate_resume_preconditions_requires_a_private_remote_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A private-remote snapshot without its root cannot be resumed."""
    _allow_resume_policy(monkeypatch)
    snapshot = _snapshot(source_environment="local", remote_root_key="")
    monkeypatch.setattr(_capture._metadata, "_get_source_environment", lambda: "local")
    monkeypatch.setattr(
        _capture._paths, "_snapshot_uses_private_remote", lambda value: True
    )

    with pytest.raises(
        _primitives.BackupConfigurationError, match="private remote root is missing"
    ):
        _capture._validate_resume_preconditions(snapshot, _policy())
