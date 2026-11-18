"""Django-backed preflight tests for restore and media sync."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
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
from quickscale_core.dr_engine.primitives import BackupConfigurationError, BackupError
from quickscale_core.dr_engine.purge_barrier import RecordedPurge
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
from quickscale_core.purge_authority import (
    PurgeAuthorityError,
    PurgeIntent,
    get_purge_authority,
    get_purge_authority_directory,
)
from quickscale_core.runtime import (
    BackupLockError,
    lifecycle_lease,
    lifecycle_lease_directory,
)

pytestmark = pytest.mark.django_db


def _record_pending_intent(
    base_dir: Path,
    *,
    recorded_at: datetime | None = None,
) -> uuid.UUID:
    organization_id = uuid.uuid4()
    authority = get_purge_authority(base_dir)
    authority.directory.mkdir(parents=True, exist_ok=True)
    authority.record_intent(
        PurgeIntent(
            intent_id=uuid.uuid4(),
            organization_id=organization_id,
            recorded_at=recorded_at or timezone.now() - timedelta(minutes=5),
        )
    )
    return organization_id


def _record_terminal_intent(
    base_dir: Path,
    *,
    completed_at: datetime,
    effects_completed_at: datetime | None = None,
) -> uuid.UUID:
    organization_id = uuid.uuid4()
    authority = get_purge_authority(base_dir)
    authority.directory.mkdir(parents=True, exist_ok=True)
    intent = PurgeIntent(
        intent_id=uuid.uuid4(),
        organization_id=organization_id,
        recorded_at=completed_at - timedelta(minutes=5),
    )
    authority.record_intent(intent)
    authority.mark_terminal(intent, completed_at=completed_at)
    if effects_completed_at is not None:
        authority.mark_effects_complete(
            intent,
            completed_at=effects_completed_at,
        )
    return organization_id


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
    """Record a sa443a-style source identity and captured history on an artifact."""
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


def test_restore_refuses_a_pending_intent_before_a_destructive_primitive(
    tmp_path: Path,
    postgresql_backup_artifact: object,
) -> None:
    runner = MagicMock()
    with override_settings(BASE_DIR=tmp_path):
        _record_pending_intent(tmp_path)

        with pytest.raises(BackupRestoreBlocked, match="unreconciled"):
            restore_backup_artifact(
                postgresql_backup_artifact,
                confirmation=postgresql_backup_artifact.filename,  # type: ignore[attr-defined]
                dry_run=False,
                shell_runner=runner,
            )

    runner.assert_not_called()


def test_restore_refuses_a_completed_purge_without_database_history(
    tmp_path: Path,
    postgresql_backup_artifact: object,
) -> None:
    artifact = postgresql_backup_artifact
    _set_artifact_capture_time(artifact, artifact.created_at - timedelta(hours=2))  # type: ignore[attr-defined]
    with override_settings(BASE_DIR=tmp_path):
        _record_terminal_intent(
            tmp_path,
            completed_at=artifact.created_at - timedelta(hours=1),  # type: ignore[attr-defined]
        )

        with pytest.raises(
            BackupRestoreBlocked,
            match="database purge history does not record",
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
) -> None:
    artifact = postgresql_backup_artifact
    _set_artifact_capture_time(artifact, artifact.created_at - timedelta(hours=2))  # type: ignore[attr-defined]
    with override_settings(BASE_DIR=tmp_path):
        _record_terminal_intent(
            tmp_path,
            completed_at=artifact.created_at - timedelta(hours=3),  # type: ignore[attr-defined]
        )

        result = restore_backup_artifact(
            artifact,
            confirmation=artifact.filename,  # type: ignore[attr-defined]
            dry_run=True,
        )

    assert result.executed is False
    assert result.dry_run is True


def test_restore_refuses_a_recorded_purge_without_independent_history(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifact = postgresql_backup_artifact
    _set_artifact_capture_time(artifact, artifact.created_at - timedelta(hours=2))  # type: ignore[attr-defined]
    get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)
    organization_id = uuid.uuid4()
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
            match="no durable purge-authority history",
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,  # type: ignore[attr-defined]
                dry_run=False,
                shell_runner=MagicMock(),
            )


def test_absent_organizations_module_records_no_live_purges() -> None:
    assert _purge_barrier._collect_recorded_purges() == ()


def test_media_sync_refuses_before_target_resolution_or_copy(
    tmp_path: Path,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    with override_settings(BASE_DIR=tmp_path):
        _record_pending_intent(tmp_path)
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
            with pytest.raises(BackupRestoreBlocked, match="unreconciled"):
                _media.sync_backup_snapshot_media(
                    "snap-purge-barrier",
                    dry_run=False,
                    target_runtime_settings={},
                )

    resolve.assert_not_called()
    copier.assert_not_called()


def test_media_sync_rechecks_the_barrier_after_taking_the_lease(
    tmp_path: Path,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)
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


def test_media_sync_holds_the_lease_during_copy(tmp_path: Path) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)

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
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)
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
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)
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


def test_media_sync_proceeds_without_purge_history(tmp_path: Path) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)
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


def test_configured_project_with_a_missing_store_refuses(tmp_path: Path) -> None:
    with override_settings(BASE_DIR=tmp_path):
        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=None,
        )

    assert not decision.allowed
    assert any("store is missing" in issue for issue in decision.blocking_issues)


def test_capture_cannot_create_a_store_over_retained_recovery_points(
    tmp_path: Path,
) -> None:
    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(PurgeAuthorityError, match="(?i)retained recovery points"):
            _purge_barrier._ensure_purge_authority_store(
                retained_recovery_points_provider=lambda: True,
            )

        assert not get_purge_authority_directory(tmp_path).exists()
        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=timezone.now(),
        )
        assert not decision.allowed
        assert any("store is missing" in issue for issue in decision.blocking_issues)

        _purge_barrier._ensure_purge_authority_store(
            retained_recovery_points_provider=lambda: False,
        )
        assert get_purge_authority_directory(tmp_path).is_dir()


def test_capture_refuses_in_production_without_a_declared_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QS_PURGE_AUTHORITY_DIRECTORY", raising=False)
    monkeypatch.delenv("QS_ALLOW_LOCAL_PURGE_AUTHORITY", raising=False)

    with override_settings(
        BASE_DIR=tmp_path,
        DEBUG=False,
        QS_PURGE_AUTHORITY_DIRECTORY="",
    ):
        with pytest.raises(PurgeAuthorityError, match="QS_PURGE_AUTHORITY_DIRECTORY"):
            _purge_barrier._ensure_purge_authority_store(
                retained_recovery_points_provider=lambda: False,
            )

    assert not get_purge_authority_directory(tmp_path).exists()


def test_resume_refuses_in_production_without_a_declared_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QS_PURGE_AUTHORITY_DIRECTORY", raising=False)
    monkeypatch.delenv("QS_ALLOW_LOCAL_PURGE_AUTHORITY", raising=False)
    resumed: list[str] = []
    monkeypatch.setattr(
        _capture,
        "_resume_backup_capture",
        lambda snapshot_id, **_kwargs: resumed.append(snapshot_id),
    )

    with override_settings(
        BASE_DIR=tmp_path,
        DEBUG=False,
        QS_PURGE_AUTHORITY_DIRECTORY="",
    ):
        with pytest.raises(
            BackupConfigurationError, match="QS_PURGE_AUTHORITY_DIRECTORY"
        ):
            create_backup(policy=MagicMock(), resume_snapshot_id="snap-1")

    assert resumed == []


def test_resume_refuses_after_the_journal_store_is_dropped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resumed: list[str] = []
    monkeypatch.setattr(
        _capture,
        "_resume_backup_capture",
        lambda snapshot_id, **_kwargs: resumed.append(snapshot_id),
    )

    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(BackupConfigurationError, match="store is missing"):
            create_backup(policy=MagicMock(), resume_snapshot_id="snap-1")

    assert resumed == []


def test_resume_proceeds_with_an_existing_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_purge_authority_directory(tmp_path).mkdir(parents=True)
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


def test_restore_preflight_reports_an_undeclared_production_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("QS_PURGE_AUTHORITY_DIRECTORY", raising=False)
    monkeypatch.delenv("QS_ALLOW_LOCAL_PURGE_AUTHORITY", raising=False)

    with override_settings(
        BASE_DIR=tmp_path,
        DEBUG=False,
        QS_PURGE_AUTHORITY_DIRECTORY="",
    ):
        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=None,
        )

    assert not decision.allowed
    assert any(
        "QS_PURGE_AUTHORITY_DIRECTORY" in issue for issue in decision.blocking_issues
    )


def test_capture_with_retained_history_cannot_create_a_missing_store(
    tmp_path: Path,
    backup_policy: object,
    superuser: object,
    postgresql_backup_artifact: object,
) -> None:
    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(BackupError, match="(?i)retained recovery points"):
            create_backup(initiated_by=superuser, trigger="manual")

        assert not get_purge_authority_directory(tmp_path).exists()
        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=timezone.now(),
        )
        assert not decision.allowed
        assert any("store is missing" in issue for issue in decision.blocking_issues)


def test_configured_project_without_base_dir_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_purge_barrier._conf, "settings", SimpleNamespace())

    with pytest.raises(PurgeAuthorityError, match="no BASE_DIR"):
        _purge_barrier._resolve_purge_authority()


def test_restore_refuses_a_missing_store(
    tmp_path: Path,
    postgresql_backup_artifact: object,
) -> None:
    artifact = postgresql_backup_artifact
    with override_settings(BASE_DIR=tmp_path):
        with pytest.raises(BackupRestoreBlocked, match="store is missing"):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,  # type: ignore[attr-defined]
                dry_run=False,
                shell_runner=MagicMock(),
            )


def test_media_sync_refuses_a_missing_store(tmp_path: Path) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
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
            patch("quickscale_core.dr_engine._media._copy_media_item") as copier,
        ):
            with pytest.raises(BackupRestoreBlocked, match="store is missing"):
                _media.sync_backup_snapshot_media(
                    "snap-purge-barrier",
                    dry_run=False,
                    target_runtime_settings={},
                )

    copier.assert_not_called()


def test_report_recovery_point_ignores_the_post_dump_artifact_time() -> None:
    report = {
        "authoritative_dump": {
            "created_at": timezone.now().isoformat(),
        },
    }

    assert _recovery_point_from_report(report) is None


def test_media_sync_refuses_terminal_history_without_effects_proof(
    tmp_path: Path,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    with override_settings(BASE_DIR=tmp_path):
        _record_terminal_intent(
            tmp_path,
            completed_at=timezone.now() - timedelta(hours=1),
        )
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


def test_media_sync_allows_a_terminal_with_effects_proof(
    tmp_path: Path,
) -> None:
    snapshot = _media_snapshot(tmp_path)
    manifest = _media_manifest(tmp_path)
    with override_settings(BASE_DIR=tmp_path):
        _record_terminal_intent(
            tmp_path,
            completed_at=timezone.now() - timedelta(hours=2),
            effects_completed_at=timezone.now() - timedelta(hours=1),
        )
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
def test_adapter_restore_paths_refuse_a_pending_intent(
    tmp_path: Path,
    adapter_function: object,
) -> None:
    with override_settings(BASE_DIR=tmp_path):
        _record_pending_intent(tmp_path)

        with pytest.raises(BackupRestoreBlocked, match="preflight"):
            adapter_function(_plan_report(tmp_path))  # type: ignore[operator]


def test_adapter_restore_backup_refuses_a_pending_intent(
    tmp_path: Path,
    postgresql_backup_artifact: object,
) -> None:
    artifact = postgresql_backup_artifact
    with override_settings(BASE_DIR=tmp_path):
        _record_pending_intent(tmp_path)

        with pytest.raises(BackupRestoreBlocked, match="preflight"):
            restore_backup(
                artifact_id=artifact.pk,  # type: ignore[attr-defined]
                confirmation=artifact.filename,  # type: ignore[attr-defined]
            )


def test_management_command_refuses_a_pending_intent(
    tmp_path: Path,
    postgresql_backup_artifact: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifact = postgresql_backup_artifact
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    with override_settings(BASE_DIR=tmp_path):
        _record_pending_intent(tmp_path)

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
        get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)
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
        get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)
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
        get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)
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
        get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)
        with pytest.raises(CommandError, match="QS_BACKUPS_SOURCE_DB_URL"):
            call_command(
                "quickscale_backups_restore",
                artifact_id=artifact.pk,  # type: ignore[attr-defined]
                confirm=artifact.filename,  # type: ignore[attr-defined]
                dry_run=True,
                verbosity=0,
            )
