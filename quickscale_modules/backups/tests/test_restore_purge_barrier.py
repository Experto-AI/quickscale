"""Django-backed preflight tests for restore and media sync.

The database purge history is the sole authority: a restore re-applies the
recorded rows, a media sync refuses a recovery point at or before a completed
purge, and a live tombstone with no history blocks both.  The retired file
journal is not read or required.
"""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, connections
from django.test import override_settings
from django.utils import timezone

from quickscale_core.dr_engine import _capture, _media, _purge_barrier
from quickscale_core.dr_engine._restore import restore_backup_artifact
from quickscale_core.dr_engine.orchestration import create_backup
from quickscale_core.dr_engine.adapter import (
    _recovery_point_from_report,
    build_database_plan,
    execute_database_restore,
    restore_backup,
)
from quickscale_core.dr_engine.purge_barrier import RecordedPurge
from quickscale_core.dr_engine.primitives import BackupError
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
from quickscale_core.purge_authority import PurgeHistoryRecord
from quickscale_core.runtime import (
    BackupLockError,
    lifecycle_lease,
    lifecycle_lease_directory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _stub_archive_catalog_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """Placeholder artifact bytes are not a real custom archive."""
    monkeypatch.setattr(
        "quickscale_core.dr_engine._archive_catalog._archive_table_rows",
        lambda *args, **kwargs: (),
    )


def _history_record(
    *,
    completed_at: datetime,
    effects_completed_at: datetime | None = None,
    organization_id: uuid.UUID | None = None,
) -> PurgeHistoryRecord:
    return PurgeHistoryRecord(
        table_name="quickscale_orgs_organizationpurgehistory",
        organization_id=organization_id or uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=completed_at,
        effects_completed_at=effects_completed_at,
    )


def _set_artifact_capture_time(artifact: object, captured_at: datetime) -> None:
    artifact.metadata_json = {  # type: ignore[attr-defined]
        **artifact.metadata_json,  # type: ignore[attr-defined]
        "created_at": captured_at.isoformat(),
    }
    artifact.save(update_fields=["metadata_json"])  # type: ignore[attr-defined]


def _set_source_capture_metadata(
    artifact: object,
    *,
    identity: dict[str, str],
    history: list[dict[str, str]],
) -> None:
    """Record a source identity and captured history on an artifact."""
    artifact.metadata_json = {  # type: ignore[attr-defined]
        **artifact.metadata_json,  # type: ignore[attr-defined]
        "source_database_identity": identity,
        "source_purge_history": history,
    }
    artifact.save(update_fields=["metadata_json"])  # type: ignore[attr-defined]


def _different_source_identity() -> dict[str, str]:
    return {
        "engine": "django.db.backends.postgresql",
        "host": "production.example",
        "port": "5432",
        "name": "production_db",
    }


def _serialized_history(record: PurgeHistoryRecord) -> dict[str, str]:
    """Render one history record into the artifact capture-metadata shape."""
    return {
        "table_name": record.table_name,
        "organization_id": str(record.organization_id),
        "purge_id": str(record.purge_id),
        "completed_at": record.completed_at.isoformat(),
    }


def _media_snapshot(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        snapshot_id="snap-purge-barrier",
        created_at=timezone.now(),
        local_root_path=str(tmp_path / "snapshot"),
        child_descriptors_json={},
    )


def _media_manifest(tmp_path: Path) -> dict[str, object]:
    (tmp_path / "present.jpg").write_bytes(b"x")
    return {
        "manifest_version": 1,
        "status": "ready",
        "captured_at": timezone.now().isoformat(),
        "inventory": [{"relative_path": "present.jpg"}],
    }


def _local_runtime(tmp_path: Path) -> dict[str, object]:
    return {
        "backend": "local",
        "use_s3_compatible": False,
        "media_root": tmp_path,
    }


def _test_database_url() -> str:
    """Build the suite database URL used by a routed media-sync target."""
    settings = connection.settings_dict
    user = str(settings.get("USER") or "")
    password = str(settings.get("PASSWORD") or "")
    host = str(settings.get("HOST") or "localhost")
    port = str(settings.get("PORT") or "5432")
    name = str(settings.get("NAME") or "")
    return f"postgresql://{user}:{password}@{host}:{port}/{name}"


def _no_history(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_purge_barrier, "_collect_history", lambda: ())


def test_restore_refuses_a_live_tombstone_without_history(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifact = postgresql_backup_artifact
    _set_artifact_capture_time(artifact, artifact.created_at - timedelta(hours=2))  # type: ignore[attr-defined]
    organization_id = uuid.uuid4()
    _no_history(monkeypatch)
    monkeypatch.setattr(
        _purge_barrier,
        "_collect_recorded_purges",
        lambda: (
            RecordedPurge(
                organization_id=organization_id,
                purged_at=artifact.created_at - timedelta(hours=1),  # type: ignore[attr-defined]
            ),
        ),
    )

    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(
            BackupRestoreBlocked,
            match="no durable purge-history row",
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,  # type: ignore[attr-defined]
                dry_run=False,
                shell_runner=MagicMock(),
            )


def test_restore_proceeds_when_the_purge_precedes_the_capture(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifact = postgresql_backup_artifact
    _set_artifact_capture_time(artifact, artifact.created_at - timedelta(hours=2))  # type: ignore[attr-defined]
    record = _history_record(completed_at=artifact.created_at - timedelta(hours=3))  # type: ignore[attr-defined]
    monkeypatch.setattr(_purge_barrier, "_collect_history", lambda: (record,))
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())

    with override_settings(BASE_DIR=tmp_path):
        result = restore_backup_artifact(
            artifact,
            confirmation=artifact.filename,  # type: ignore[attr-defined]
            dry_run=True,
        )

    assert result.executed is False
    assert result.dry_run is True


def test_restore_accepts_a_history_row_after_the_capture(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifact = postgresql_backup_artifact
    _set_artifact_capture_time(artifact, artifact.created_at - timedelta(hours=2))  # type: ignore[attr-defined]
    record = _history_record(completed_at=artifact.created_at - timedelta(hours=1))  # type: ignore[attr-defined]
    monkeypatch.setattr(_purge_barrier, "_collect_history", lambda: (record,))
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())

    with override_settings(BASE_DIR=tmp_path):
        result = restore_backup_artifact(
            artifact,
            confirmation=artifact.filename,  # type: ignore[attr-defined]
            dry_run=True,
        )

    assert result.executed is False
    assert any(
        warning.code == "purge_history_replay_planned" for warning in result.warnings
    )


def test_media_sync_refuses_before_target_resolution_or_copy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    record = _history_record(completed_at=timezone.now() + timedelta(hours=1))
    monkeypatch.setattr(_purge_barrier, "_collect_history", lambda: (record,))
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())
    with override_settings(BASE_DIR=tmp_path):
        with (
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._sidecar._load_snapshot_sidecar_payload",
                return_value=manifest,
            ),
            patch("quickscale_core.dr_engine._media._resolve_media_runtime") as resolve,
            patch("quickscale_core.dr_engine._media._copy_media_item") as copier,
        ):
            with pytest.raises(
                BackupRestoreBlocked,
                match="at or before completed purge",
            ):
                _media.sync_backup_snapshot_media(
                    "snap-purge-barrier",
                    dry_run=False,
                    target_runtime_settings={},
                )

    resolve.assert_not_called()
    copier.assert_not_called()


def test_routed_media_sync_blocks_a_destination_tombstone_without_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    organization_id = uuid.uuid4()
    _no_history(monkeypatch)
    monkeypatch.setattr(
        _media,
        "_target_purge_state",
        lambda _settings: (
            (),
            (
                RecordedPurge(
                    organization_id=organization_id,
                    purged_at=timezone.now() - timedelta(hours=1),
                ),
            ),
        ),
    )
    with override_settings(BASE_DIR=tmp_path):
        with (
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._sidecar._load_snapshot_sidecar_payload",
                return_value=manifest,
            ),
            patch("quickscale_core.dr_engine._media._resolve_media_runtime") as resolve,
            patch("quickscale_core.dr_engine._media._copy_media_item") as copier,
        ):
            with pytest.raises(
                BackupRestoreBlocked,
                match="no durable purge-history row",
            ):
                _media.sync_backup_snapshot_media(
                    "snap-purge-barrier",
                    dry_run=False,
                    target_runtime_settings={"DATABASE_URL": "postgresql://target/db"},
                )

    resolve.assert_not_called()
    copier.assert_not_called()


def test_routed_media_sync_reads_the_destination_purge_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    record = _history_record(completed_at=timezone.now() + timedelta(hours=1))
    _no_history(monkeypatch)
    target_connection = SimpleNamespace(
        settings={},
        url="postgresql://target:secret@target.example:5432/target_db",
        source="target runtime DATABASE_URL",
    )
    seen: dict[str, str] = {}

    def read_history(connection: object, *, label: str) -> tuple[object, ...]:
        seen["label"] = label
        assert connection is target_connection
        return (record,)

    monkeypatch.setattr(
        _media._connection,
        "resolve_target_runtime_connection",
        lambda _settings: target_connection,
    )
    monkeypatch.setattr(
        _media._cross_database,
        "read_purge_history_over_connection",
        read_history,
    )
    with override_settings(BASE_DIR=tmp_path):
        with (
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._sidecar._load_snapshot_sidecar_payload",
                return_value=manifest,
            ),
            patch("quickscale_core.dr_engine._media._resolve_media_runtime") as resolve,
            patch("quickscale_core.dr_engine._media._copy_media_item") as copier,
        ):
            with pytest.raises(
                BackupRestoreBlocked,
                match="at or before completed purge",
            ):
                _media.sync_backup_snapshot_media(
                    "snap-purge-barrier",
                    dry_run=False,
                    target_runtime_settings={
                        "DATABASE_URL": "postgresql://target:secret@target.example:5432/target_db"
                    },
                )

    assert seen["label"] == "the media-sync target database"
    resolve.assert_not_called()
    copier.assert_not_called()


def test_media_sync_refuses_an_unproven_effects_completion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    record = _history_record(
        completed_at=timezone.now() - timedelta(hours=2),
    )
    monkeypatch.setattr(_purge_barrier, "_collect_history", lambda: (record,))
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())
    with override_settings(BASE_DIR=tmp_path):
        with (
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._sidecar._load_snapshot_sidecar_payload",
                return_value=manifest,
            ),
            patch("quickscale_core.dr_engine._media._resolve_media_runtime") as resolve,
            patch("quickscale_core.dr_engine._media._copy_media_item") as copier,
        ):
            with pytest.raises(
                BackupRestoreBlocked,
                match="deferred file effects are unrecorded",
            ):
                _media.sync_backup_snapshot_media(
                    "snap-purge-barrier",
                    dry_run=True,
                    target_runtime_settings={},
                )

    resolve.assert_not_called()
    copier.assert_not_called()


def test_media_sync_allows_a_completed_effects_proof(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    record = _history_record(
        completed_at=timezone.now() - timedelta(hours=2),
        effects_completed_at=timezone.now() - timedelta(hours=1),
    )
    monkeypatch.setattr(_purge_barrier, "_collect_history", lambda: (record,))
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())
    with override_settings(BASE_DIR=tmp_path):
        with (
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._sidecar._load_snapshot_sidecar_payload",
                return_value=manifest,
            ),
            patch(
                "quickscale_core.dr_engine._media._resolve_media_runtime",
                side_effect=[_local_runtime(tmp_path), _local_runtime(tmp_path)],
            ),
            patch("quickscale_core.dr_engine._media._copy_media_item") as copier,
        ):
            result = _media.sync_backup_snapshot_media(
                "snap-purge-barrier",
                dry_run=True,
                target_runtime_settings={},
            )

    assert result["status"] == "ready"
    copier.assert_not_called()


def test_media_sync_rechecks_the_barrier_after_taking_the_lease(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    _no_history(monkeypatch)
    calls: list[str] = []

    def barrier(
        *,
        recovery_point: object,
        operation: str,
        **_kwargs: object,
    ) -> None:
        calls.append(operation)
        if len(calls) == 2:
            raise BackupRestoreBlocked("Media sync refused after a purge completed.")

    with override_settings(BASE_DIR=tmp_path):
        with (
            patch(
                "quickscale_core.dr_engine._media._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._media._sidecar._load_snapshot_sidecar_payload",
                return_value=manifest,
            ),
            patch(
                "quickscale_core.dr_engine._media._purge_barrier"
                "._require_restore_purge_barrier",
                side_effect=barrier,
            ),
            patch("quickscale_core.dr_engine._media._resolve_media_runtime") as resolve,
            patch("quickscale_core.dr_engine._media._copy_media_item") as copier,
        ):
            with pytest.raises(
                BackupRestoreBlocked,
                match="after a purge completed",
            ):
                _media.sync_backup_snapshot_media(
                    "snap-purge-barrier",
                    dry_run=False,
                    target_runtime_settings={},
                )

    assert calls == ["Media sync", "Media sync"]
    resolve.assert_not_called()
    copier.assert_not_called()


def test_media_sync_holds_the_lease_during_copy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    _no_history(monkeypatch)

    def copy_while_leased(**_kwargs: object) -> bool:
        with pytest.raises(BackupLockError, match="already in progress"):
            with lifecycle_lease(tmp_path, connection.settings_dict):
                pass  # pragma: no cover - a held lock must refuse this
        return True

    with override_settings(BASE_DIR=tmp_path):
        with (
            patch(
                "quickscale_core.dr_engine._media._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._media._sidecar._load_snapshot_sidecar_payload",
                return_value=manifest,
            ),
            patch(
                "quickscale_core.dr_engine._media._resolve_media_runtime",
                side_effect=[_local_runtime(tmp_path), _local_runtime(tmp_path)],
            ),
            patch(
                "quickscale_core.dr_engine._media._copy_media_item",
                side_effect=copy_while_leased,
            ) as copier,
        ):
            result = _media.sync_backup_snapshot_media(
                "snap-purge-barrier",
                dry_run=False,
                target_runtime_settings={},
            )

    assert result["status"] == "completed"
    copier.assert_called_once()
    assert not (
        lifecycle_lease_directory(tmp_path, connection.settings_dict)
        / ".quickscale-lifecycle.lock"
    ).exists()
    with lifecycle_lease(tmp_path, connection.settings_dict):
        pass


def test_media_sync_locks_the_explicit_target_runtime_database(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    _no_history(monkeypatch)
    target_url = "postgresql://target:secret@target.example:5432/target_db"
    observed: list[tuple[Any, dict[str, Any], Any]] = []

    @contextmanager
    def fake_lease(
        base_dir: Any,
        settings: dict[str, Any],
        **kwargs: Any,
    ) -> Any:
        observed.append((base_dir, dict(settings), kwargs.get("resolved_connection")))
        yield

    with override_settings(BASE_DIR=tmp_path):
        with (
            patch(
                "quickscale_core.dr_engine._media._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._media._sidecar._load_snapshot_sidecar_payload",
                return_value=manifest,
            ),
            patch(
                "quickscale_core.dr_engine._media._resolve_media_runtime",
                side_effect=[_local_runtime(tmp_path), _local_runtime(tmp_path)],
            ),
            patch(
                "quickscale_core.dr_engine._media._copy_media_item",
                return_value=True,
            ),
            patch(
                "quickscale_core.dr_engine._media._lock.lifecycle_lease",
                fake_lease,
            ),
            patch(
                "quickscale_core.dr_engine._media._target_purge_state",
                return_value=((), ()),
            ),
        ):
            _media.sync_backup_snapshot_media(
                "snap-purge-barrier",
                dry_run=False,
                target_runtime_settings={"DATABASE_URL": target_url},
            )

    _, settings, resolved_connection = observed[0]
    assert settings["NAME"] == "target_db"
    assert resolved_connection.url == target_url
    assert resolved_connection.source == "target runtime DATABASE_URL"


def test_routed_media_sync_refuses_while_the_destination_database_is_locked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    _no_history(monkeypatch)
    target_url = _test_database_url()

    with override_settings(BASE_DIR=tmp_path):
        with lifecycle_lease(tmp_path, connection.settings_dict):
            with (
                patch(
                    "quickscale_core.dr_engine._media._state.get_backup_snapshot",
                    return_value=snapshot,
                ),
                patch(
                    "quickscale_core.dr_engine._media._sidecar"
                    "._load_snapshot_sidecar_payload",
                    return_value=manifest,
                ),
                patch(
                    "quickscale_core.dr_engine._media._resolve_media_runtime"
                ) as resolve,
                patch("quickscale_core.dr_engine._media._copy_media_item") as copier,
            ):
                with pytest.raises(BackupLockError, match="already in progress"):
                    _media.sync_backup_snapshot_media(
                        "snap-purge-barrier",
                        dry_run=False,
                        target_runtime_settings={"DATABASE_URL": target_url},
                    )

    resolve.assert_not_called()
    copier.assert_not_called()


def test_media_sync_proceeds_without_purge_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    _no_history(monkeypatch)
    with override_settings(BASE_DIR=tmp_path):
        with (
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._sidecar._load_snapshot_sidecar_payload",
                return_value=manifest,
            ),
            patch(
                "quickscale_core.dr_engine._media._resolve_media_runtime",
                side_effect=[_local_runtime(tmp_path), _local_runtime(tmp_path)],
            ),
            patch(
                "quickscale_core.dr_engine._media._copy_media_item",
                return_value=True,
            ) as copier,
        ):
            result = _media.sync_backup_snapshot_media(
                "snap-purge-barrier",
                dry_run=False,
                target_runtime_settings={},
            )

    assert result["status"] == "completed"
    assert result["copied_count"] == 1
    copier.assert_called_once()


def test_preflight_allows_a_project_without_a_journal_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fresh project has no journal store and no history to reconcile."""
    _no_history(monkeypatch)
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())

    with override_settings(BASE_DIR=tmp_path):
        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=timezone.now(),
        )

    assert decision.allowed
    assert decision.plan.organizations == ()


def test_resume_proceeds_without_a_journal_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resumed: list[str] = []
    monkeypatch.setattr(
        _capture,
        "_resume_backup_capture",
        lambda snapshot_id, **_kwargs: resumed.append(snapshot_id) or "resumed",
    )

    with override_settings(BASE_DIR=tmp_path):
        result = create_backup(policy=MagicMock(), resume_snapshot_id="snap-1")

    assert result == "resumed"
    assert resumed == ["snap-1"]


def _plan_report(tmp_path: Path) -> dict[str, object]:
    dump = tmp_path / "snap-001.dump"
    dump.write_bytes(b"PGDMP")
    return {
        "snapshot_id": "snap-001",
        "confirmation_value": "snap-001",
        "created_at": timezone.now().isoformat(),
        "authoritative_dump": {
            "local_path": str(dump),
            "created_at": timezone.now().isoformat(),
            "restore_scope": "full",
            "restore_scope_label": "Full database",
        },
    }


@pytest.mark.parametrize(
    "adapter_function", [build_database_plan, execute_database_restore]
)
def test_adapter_restore_paths_refuse_a_live_tombstone(
    tmp_path: Path,
    adapter_function: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_history(monkeypatch)
    monkeypatch.setattr(
        _purge_barrier,
        "_collect_recorded_purges",
        lambda: (
            RecordedPurge(
                organization_id=uuid.uuid4(),
                purged_at=timezone.now() + timedelta(hours=1),
            ),
        ),
    )
    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(BackupRestoreBlocked, match="preflight"):
            adapter_function(_plan_report(tmp_path))  # type: ignore[operator]


def test_adapter_restore_backup_refuses_a_live_tombstone(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifact = postgresql_backup_artifact
    _no_history(monkeypatch)
    monkeypatch.setattr(
        _purge_barrier,
        "_collect_recorded_purges",
        lambda: (
            RecordedPurge(
                organization_id=uuid.uuid4(),
                purged_at=timezone.now() + timedelta(hours=1),
            ),
        ),
    )
    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(BackupRestoreBlocked, match="preflight"):
            restore_backup(
                artifact_id=artifact.pk,  # type: ignore[attr-defined]
                confirmation=artifact.filename,  # type: ignore[attr-defined]
            )


def test_management_command_refuses_a_live_tombstone(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifact = postgresql_backup_artifact
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    _no_history(monkeypatch)
    monkeypatch.setattr(
        _purge_barrier,
        "_collect_recorded_purges",
        lambda: (
            RecordedPurge(
                organization_id=uuid.uuid4(),
                purged_at=timezone.now() + timedelta(hours=1),
            ),
        ),
    )
    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(CommandError, match="preflight"):
            call_command(
                "quickscale_backups_restore",
                artifact_id=artifact.pk,  # type: ignore[attr-defined]
                confirm=artifact.filename,  # type: ignore[attr-defined]
                verbosity=0,
            )


def test_restore_refuses_a_cross_database_artifact_without_a_declared_source(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A copy restore must declare the source connection before any preflight."""
    monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
    artifact = postgresql_backup_artifact
    _set_source_capture_metadata(
        artifact,
        identity=_different_source_identity(),
        history=[],
    )
    runner = MagicMock()

    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(
            BackupRestoreBlocked,
            match="QS_BACKUPS_SOURCE_DB_URL",
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,  # type: ignore[attr-defined]
                dry_run=True,
                shell_runner=runner,
            )

    runner.assert_not_called()


def test_restore_accepts_an_acknowledged_lost_source(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A typed lost-source acknowledgement skips the source read and warns."""
    monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
    artifact = postgresql_backup_artifact
    _set_artifact_capture_time(artifact, timezone.now() - timedelta(hours=2))
    captured = _history_record(completed_at=timezone.now() - timedelta(hours=1))
    _set_source_capture_metadata(
        artifact,
        identity=_different_source_identity(),
        history=[_serialized_history(captured)],
    )
    monkeypatch.setattr(_purge_barrier, "_collect_history", lambda: ())
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())
    runner = MagicMock()

    with override_settings(BASE_DIR=tmp_path):
        result = restore_backup_artifact(
            artifact,
            confirmation=artifact.filename,  # type: ignore[attr-defined]
            dry_run=True,
            shell_runner=runner,
            source_lost_confirmation="production_db",
        )

    runner.assert_not_called()
    warnings = {warning.code: warning for warning in result.warnings}
    assert "source_lost_purges_not_reapplied" in warnings
    assert "production_db" in warnings["source_lost_purges_not_reapplied"].message
    assert "purge_history_replay_planned" in warnings


def test_restore_accepts_an_acknowledged_lost_source_beside_an_unreachable_declaration(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The override skips a declared source that cannot be reached."""
    monkeypatch.setenv(
        "QS_BACKUPS_SOURCE_DB_URL",
        "postgresql://postgres@127.0.0.1:1/source_db",
    )
    artifact = postgresql_backup_artifact
    _set_artifact_capture_time(artifact, timezone.now() - timedelta(hours=2))
    captured = _history_record(completed_at=timezone.now() - timedelta(hours=1))
    _set_source_capture_metadata(
        artifact,
        identity={
            "engine": "django.db.backends.postgresql",
            "host": "127.0.0.1",
            "port": "1",
            "name": "source_db",
        },
        history=[_serialized_history(captured)],
    )
    monkeypatch.setattr(_purge_barrier, "_collect_history", lambda: ())
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())

    with override_settings(BASE_DIR=tmp_path):
        result = restore_backup_artifact(
            artifact,
            confirmation=artifact.filename,  # type: ignore[attr-defined]
            dry_run=True,
            source_lost_confirmation="source_db",
        )

    warnings = {warning.code: warning for warning in result.warnings}
    assert "source_lost_purges_not_reapplied" in warnings
    assert "purge_history_replay_planned" in warnings


def test_restore_refuses_a_mismatched_lost_source_name(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The acknowledgement must name the source database the artifact records."""
    monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
    artifact = postgresql_backup_artifact
    _set_source_capture_metadata(
        artifact,
        identity=_different_source_identity(),
        history=[],
    )
    runner = MagicMock()

    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(BackupRestoreBlocked, match="does not match"):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,  # type: ignore[attr-defined]
                dry_run=True,
                shell_runner=runner,
                source_lost_confirmation="other_db",
            )

    runner.assert_not_called()


def test_restore_refuses_an_unreachable_declared_source(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The copy refuses before pg_restore when the source cannot be reached."""
    monkeypatch.setenv(
        "QS_BACKUPS_SOURCE_DB_URL",
        "postgresql://postgres@127.0.0.1:1/source_db",
    )
    artifact = postgresql_backup_artifact
    _set_source_capture_metadata(
        artifact,
        identity={
            "engine": "django.db.backends.postgresql",
            "host": "127.0.0.1",
            "port": "1",
            "name": "source_db",
        },
        history=[],
    )
    runner = MagicMock()

    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(BackupRestoreBlocked, match="unreachable"):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,  # type: ignore[attr-defined]
                dry_run=True,
                shell_runner=runner,
            )

    runner.assert_not_called()


def test_restore_refuses_a_legacy_artifact_when_a_source_is_declared(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pre-feature artifact cannot prove the purges its capture predates."""
    monkeypatch.setenv(
        "QS_BACKUPS_SOURCE_DB_URL",
        "postgresql://postgres@127.0.0.1:5432/source_db",
    )
    artifact = postgresql_backup_artifact

    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(
            BackupRestoreBlocked,
            match="records no source database identity",
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,  # type: ignore[attr-defined]
                dry_run=True,
            )


def test_management_command_refuses_a_cross_database_artifact_without_a_source(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The CLI path applies the same copy declaration refusal."""
    monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
    artifact = postgresql_backup_artifact
    _set_source_capture_metadata(
        artifact,
        identity=_different_source_identity(),
        history=[],
    )

    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_restore",
                artifact_id=artifact.pk,  # type: ignore[attr-defined]
                confirm=artifact.filename,  # type: ignore[attr-defined]
                dry_run=True,
                verbosity=0,
            )

    message = str(caught.value)
    assert "Restore blocked because the backup artifact was captured from" in message
    assert f"'{_different_source_identity()['name']}'" in message
    assert "Declare the source database's read-only connection in" in message
    assert "QS_BACKUPS_SOURCE_DB_URL" in message
    assert "DETAIL:" not in message


def test_management_command_refuses_a_mismatched_lost_source_name(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The command keeps the recorded source name and its instruction."""
    monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
    artifact = postgresql_backup_artifact
    _set_source_capture_metadata(
        artifact,
        identity=_different_source_identity(),
        history=[],
    )
    acknowledgement = "postgresql://backup:s3cr3t-ack@db/app"

    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_restore",
                artifact_id=artifact.pk,  # type: ignore[attr-defined]
                confirm=artifact.filename,  # type: ignore[attr-defined]
                source_lost=acknowledgement,
                dry_run=True,
                verbosity=0,
            )

    message = str(caught.value)
    assert "Restore blocked because the source-lost acknowledgement does not match" in (
        message
    )
    assert f"('{_different_source_identity()['name']}')" in message
    assert "Type the recorded source database name" in message
    assert acknowledgement not in message
    assert "s3cr3t-ack" not in message
    assert "postgresql://" not in message
    assert "DETAIL:" not in message


_CREDENTIAL_ACKNOWLEDGEMENT = "postgresql://backup:s3cr3t-ack@db/app"


@pytest.mark.parametrize(
    "function_name", ["build_database_plan", "execute_database_restore"]
)
def test_saved_report_credential_source_name_is_withheld(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    function_name: str,
) -> None:
    """A credential-shaped report identity is redacted from the refusal."""
    _no_history(monkeypatch)
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())
    monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    report = _plan_report(tmp_path)
    report["authoritative_dump"]["source_database_identity"] = {
        **_different_source_identity(),
        "name": "postgresql://backup:s3cr3t-src@db/app",
    }
    report["authoritative_dump"]["source_purge_history"] = []

    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_dr_adapter_call",
                function_name,
                args_json=json.dumps({"snapshot_report": report}),
                verbosity=0,
            )

    message = str(caught.value)
    assert "Restore blocked" in message
    assert "s3cr3t-src" not in message
    assert "postgresql://" not in message


@pytest.mark.parametrize(
    ("source_lost", "expected"),
    [
        (None, "Declare the source database's read-only connection"),
        (
            _CREDENTIAL_ACKNOWLEDGEMENT,
            "does not match the source database the artifact records ('production_db')",
        ),
    ],
)
def test_saved_report_source_refusal_survives_the_bridge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source_lost: str | None,
    expected: str,
) -> None:
    """The real saved-report preflight keeps its identifiers and instruction."""
    _no_history(monkeypatch)
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())
    monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    report = _plan_report(tmp_path)
    report["authoritative_dump"]["source_database_identity"] = (
        _different_source_identity()
    )
    report["authoritative_dump"]["source_purge_history"] = []

    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(BackupRestoreBlocked) as engine_refusal:
            execute_database_restore(
                report,
                source_lost_confirmation=source_lost,
            )
        with pytest.raises(CommandError) as bridge_refusal:
            call_command(
                "quickscale_backups_dr_adapter_call",
                "execute_database_restore",
                args_json=json.dumps(
                    {
                        "snapshot_report": report,
                        "source_lost_confirmation": source_lost,
                    }
                ),
                verbosity=0,
            )

    for message in (str(engine_refusal.value), str(bridge_refusal.value)):
        assert expected in message
        assert "DETAIL:" not in message
        assert _CREDENTIAL_ACKNOWLEDGEMENT not in message
        assert "s3cr3t-ack" not in message
        assert "postgresql://" not in message
    if source_lost is None:
        assert "QS_BACKUPS_SOURCE_DB_URL" in str(bridge_refusal.value)


def test_saved_report_target_identity_refusal_survives_the_bridge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A saved-report restore keeps the refusal and its instruction on the bridge."""
    _no_history(monkeypatch)
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())
    settings_dict = connections["default"].settings_dict
    host = str(settings_dict.get("HOST") or "localhost")
    port = str(settings_dict.get("PORT") or "5432")
    monkeypatch.setenv(
        "QS_BACKUPS_DB_URL",
        f"postgresql://postgres@{host}:{port}/qs_other_database",
    )
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    report = _plan_report(tmp_path)

    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(BackupError) as engine_refusal:
            execute_database_restore(report)
        with pytest.raises(CommandError) as bridge_refusal:
            call_command(
                "quickscale_backups_dr_adapter_call",
                "execute_database_restore",
                args_json=json.dumps({"snapshot_report": report}),
                verbosity=0,
            )

    for message in (str(engine_refusal.value), str(bridge_refusal.value)):
        assert "Backup restore refused" in message
        assert "QS_BACKUPS_DB_URL" in message
        assert "qs_other_database" in message
        assert (
            "The migration preflight and the dump must read the same database."
            in message
        )
        assert "postgresql://" not in message


def test_management_command_accepts_an_acknowledged_lost_source(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The command surface forwards the acknowledgement and prints its warning."""
    monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
    artifact = postgresql_backup_artifact
    _set_artifact_capture_time(artifact, timezone.now() - timedelta(hours=2))
    captured = _history_record(completed_at=timezone.now() - timedelta(hours=1))
    _set_source_capture_metadata(
        artifact,
        identity=_different_source_identity(),
        history=[_serialized_history(captured)],
    )
    monkeypatch.setattr(_purge_barrier, "_collect_history", lambda: ())
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())
    stdout = StringIO()

    with override_settings(BASE_DIR=tmp_path):
        call_command(
            "quickscale_backups_restore",
            artifact_id=artifact.pk,  # type: ignore[attr-defined]
            confirm=artifact.filename,  # type: ignore[attr-defined]
            source_lost="production_db",
            dry_run=True,
            stdout=stdout,
            verbosity=0,
        )

    output = stdout.getvalue()
    assert "Warning [source_lost_purges_not_reapplied]" in output
    assert "production_db" in output


def test_report_recovery_point_ignores_the_post_dump_artifact_time() -> None:
    report = {
        "authoritative_dump": {
            "created_at": timezone.now().isoformat(),
        },
    }

    assert _recovery_point_from_report(report) is None
