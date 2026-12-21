"""Hermetic tests for cross-database restore history selection and reads."""

from __future__ import annotations

import hashlib
import json
import uuid
from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator
from unittest.mock import MagicMock, patch

import psycopg2
import pytest

from quickscale_core.dr_engine import (
    _cross_database,
    _primitives,
    _restore,
    _restore_guard,
    _restore_preflight,
    _source_history,
)
from quickscale_core.dr_engine._purge_replay import merge_purge_history
from quickscale_core.dr_engine.purge_barrier import (
    PurgeReplayPlan,
    PurgeRestoreBarrierDecision,
)
from quickscale_core.dr_engine.recovery import (
    BackupRestoreBlocked,
    ResolvedRestoreSource,
    RestoreResult,
)
from quickscale_core.purge_authority import PurgeHistoryRecord

NOW = datetime(2026, 11, 18, 10, 0, tzinfo=timezone.utc)
TARGET_SETTINGS = {
    "ENGINE": "django.db.backends.postgresql",
    "HOST": "db.example",
    "PORT": "5432",
    "NAME": "target_db",
}
SOURCE_IDENTITY = {
    "engine": "django.db.backends.postgresql",
    "host": "prod.example",
    "port": "5432",
    "name": "source_db",
}
TARGET_IDENTITY = {
    "engine": "django.db.backends.postgresql",
    "host": "db.example",
    "port": "5432",
    "name": "target_db",
}
_UNSAFE_SOURCE_IDENTITIES = (
    "postgresql://backup:plain-s3cr3t@prod.example/app",
    "postgresql://backup:pa'ss-s3cr3t@prod.example/app",
)
_UNSAFE_IDENTITY_FRAGMENTS = (
    "postgresql://",
    "backup:",
    "plain-s3cr3t",
    "pa'ss-s3cr3t",
    "prod.example/app",
)


def _record(
    table_name: str = "history_table",
    *,
    organization_id: uuid.UUID | None = None,
    completed_at: datetime = NOW,
    effects_completed_at: datetime | None = None,
) -> PurgeHistoryRecord:
    return PurgeHistoryRecord(
        table_name=table_name,
        organization_id=organization_id or uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=completed_at,
        effects_completed_at=effects_completed_at,
    )


def _artifact(
    *,
    identity: dict[str, str] | None,
    history: list[dict[str, str]] | None,
) -> SimpleNamespace:
    metadata: dict[str, Any] = {"created_at": NOW.isoformat()}
    if identity is not None:
        metadata["source_database_identity"] = dict(identity)
    if history is not None:
        metadata["source_purge_history"] = [dict(record) for record in history]
    return SimpleNamespace(metadata_json=metadata)


def _serialized(record: PurgeHistoryRecord) -> dict[str, str]:
    return {
        "table_name": record.table_name,
        "organization_id": str(record.organization_id),
        "purge_id": str(record.purge_id),
        "completed_at": record.completed_at.isoformat(),
    }


def test_non_postgresql_target_keeps_no_cross_database_history() -> None:
    history = _cross_database.resolve_cross_database_history(
        artifact=_artifact(identity=SOURCE_IDENTITY, history=[]),
        target_settings={"ENGINE": "django.db.backends.sqlite3", "NAME": "db"},
    )

    assert history.history == ()
    assert history.cross_database is False


def test_artifact_without_capture_keys_keeps_in_place_behavior(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    history = _cross_database.resolve_cross_database_history(
        artifact=_artifact(identity=None, history=None),
        target_settings=TARGET_SETTINGS,
    )

    assert history.history == ()
    assert history.cross_database is False


def test_declared_source_without_capture_keys_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        _cross_database.SOURCE_DB_URL_ENV_VAR,
        "postgresql://postgres@prod.example:5432/source_db",
    )

    with pytest.raises(BackupRestoreBlocked, match="records no source database"):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=None, history=None),
            target_settings=TARGET_SETTINGS,
        )


def test_partial_capture_metadata_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    with pytest.raises(BackupRestoreBlocked, match="only one of"):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=SOURCE_IDENTITY, history=None),
            target_settings=TARGET_SETTINGS,
        )


def test_malformed_captured_history_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    artifact = _artifact(identity=TARGET_IDENTITY, history=[])
    artifact.metadata_json["source_purge_history"] = [
        {
            "table_name": "history_table",
            "organization_id": "not-a-uuid",
            "purge_id": str(uuid.uuid4()),
            "completed_at": NOW.isoformat(),
        }
    ]

    with pytest.raises(BackupRestoreBlocked, match="no valid UUID"):
        _cross_database.resolve_cross_database_history(
            artifact=artifact,
            target_settings=TARGET_SETTINGS,
        )


def test_naive_captured_completion_time_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    artifact = _artifact(identity=TARGET_IDENTITY, history=[])
    artifact.metadata_json["source_purge_history"] = [
        {
            "table_name": "history_table",
            "organization_id": str(uuid.uuid4()),
            "purge_id": str(uuid.uuid4()),
            "completed_at": "2026-11-18T10:00:00",
        }
    ]

    with pytest.raises(BackupRestoreBlocked, match="naive completion time"):
        _cross_database.resolve_cross_database_history(
            artifact=artifact,
            target_settings=TARGET_SETTINGS,
        )


def test_same_database_contributes_the_captured_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    record = _record()

    history = _cross_database.resolve_cross_database_history(
        artifact=_artifact(
            identity=TARGET_IDENTITY,
            history=[_serialized(record)],
        ),
        target_settings=TARGET_SETTINGS,
    )

    assert history.history == (record,)
    assert history.cross_database is False
    assert history.refresh() == (record,)


def test_different_database_without_a_source_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    with pytest.raises(
        BackupRestoreBlocked,
        match=_cross_database.SOURCE_DB_URL_ENV_VAR,
    ):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=SOURCE_IDENTITY, history=[]),
            target_settings=TARGET_SETTINGS,
        )


def test_declared_source_must_name_the_recorded_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        _cross_database.SOURCE_DB_URL_ENV_VAR,
        "postgresql://postgres@prod.example:5432/other_db",
    )

    with pytest.raises(BackupRestoreBlocked, match="names database 'other_db'"):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=SOURCE_IDENTITY, history=[]),
            target_settings=TARGET_SETTINGS,
        )


def test_cross_database_unions_the_captured_and_source_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        _cross_database.SOURCE_DB_URL_ENV_VAR,
        "postgresql://postgres@prod.example:5432/source_db",
    )
    captured = _record()
    source_record = _record()

    with patch.object(
        _cross_database,
        "_read_source_purge_history",
        return_value=(source_record,),
    ) as reader:
        history = _cross_database.resolve_cross_database_history(
            artifact=_artifact(
                identity=SOURCE_IDENTITY,
                history=[_serialized(captured)],
            ),
            target_settings=TARGET_SETTINGS,
        )

        assert history.cross_database is True
        assert history.history == merge_purge_history((captured,), (source_record,))
        assert history.refresh() == merge_purge_history(
            (captured,),
            (source_record,),
        )

    assert reader.call_count == 2


def test_source_lost_override_uses_the_captured_history_without_a_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    captured = _record()

    with patch.object(
        _cross_database,
        "_read_source_purge_history",
    ) as reader:
        history = _cross_database.resolve_cross_database_history(
            artifact=_artifact(
                identity=SOURCE_IDENTITY,
                history=[_serialized(captured)],
            ),
            target_settings=TARGET_SETTINGS,
            source_lost_confirmation="source_db",
        )

        assert history.cross_database is True
        assert history.history == (captured,)
        assert history.refresh() == (captured,)
        assert history.source_lost_database == "source_db"
        assert history.newest_retained_capture is None

    reader.assert_not_called()


def test_source_lost_override_must_name_the_recorded_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    with pytest.raises(BackupRestoreBlocked, match="does not match"):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=SOURCE_IDENTITY, history=[]),
            target_settings=TARGET_SETTINGS,
            source_lost_confirmation="other_db",
        )


def test_source_lost_override_skips_a_declared_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        _cross_database.SOURCE_DB_URL_ENV_VAR,
        "postgresql://postgres@prod.example:5432/source_db",
    )
    captured = _record()

    with patch.object(
        _cross_database,
        "_read_source_purge_history",
    ) as reader:
        history = _cross_database.resolve_cross_database_history(
            artifact=_artifact(
                identity=SOURCE_IDENTITY,
                history=[_serialized(captured)],
            ),
            target_settings=TARGET_SETTINGS,
            source_lost_confirmation="source_db",
        )

        assert history.history == (captured,)
        assert history.source_lost_database == "source_db"

    reader.assert_not_called()


def test_source_lost_override_refuses_for_an_in_place_restore(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    with pytest.raises(BackupRestoreBlocked, match="does not apply"):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=TARGET_IDENTITY, history=[]),
            target_settings=TARGET_SETTINGS,
            source_lost_confirmation="target_db",
        )


def test_source_lost_override_requires_capture_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    with pytest.raises(BackupRestoreBlocked, match="cannot be verified"):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=None, history=None),
            target_settings=TARGET_SETTINGS,
            source_lost_confirmation="source_db",
        )


def test_empty_source_lost_acknowledgement_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    with pytest.raises(BackupRestoreBlocked, match="acknowledgement is empty"):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=SOURCE_IDENTITY, history=[]),
            target_settings=TARGET_SETTINGS,
            source_lost_confirmation="   ",
        )


def test_padded_source_lost_acknowledgement_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The acknowledgement is compared exactly, not whitespace-normalized."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    with pytest.raises(BackupRestoreBlocked, match="does not match"):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=SOURCE_IDENTITY, history=[]),
            target_settings=TARGET_SETTINGS,
            source_lost_confirmation=" source_db ",
        )


class _FakeCursor:
    """A cursor double for the read-only source reader."""

    def __init__(
        self,
        *,
        transaction_read_only: str = "on",
        rows: list[tuple[object, object, object]] | None = None,
        undefined_table: bool = False,
    ) -> None:
        self.transaction_read_only = transaction_read_only
        self.rows = rows or []
        self.undefined_table = undefined_table
        self.mode = ""
        self.statements: list[str] = []

    def execute(self, statement: object) -> None:
        rendered = str(statement)
        self.statements.append(rendered)
        if rendered == "SHOW transaction_read_only":
            self.mode = "show"
            return
        if self.undefined_table:
            from psycopg2 import errors

            raise errors.UndefinedTable("missing table")
        self.mode = "table"

    def fetchone(self) -> tuple[object, ...] | None:
        if self.mode == "show":
            return (self.transaction_read_only,)
        return None

    def fetchall(self) -> list[tuple[object, object, object]]:
        if self.mode == "table":
            return self.rows
        return []


@contextmanager
def _fake_source_cursor(cursor: _FakeCursor) -> Iterator[_FakeCursor]:
    yield cursor


def _source_connection() -> _cross_database._connection.ResolvedBackupConnection:
    return _cross_database._connection.ResolvedBackupConnection(
        settings={},
        url="postgresql://postgres@prod.example:5432/source_db",
        source=_cross_database.SOURCE_DB_URL_ENV_VAR,
    )


def test_source_reader_reads_the_registered_table_over_a_read_only_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = _record()
    cursor = _FakeCursor(
        rows=[
            (
                record.organization_id,
                record.purge_id,
                record.completed_at,
                record.effects_completed_at,
            )
        ]
    )
    monkeypatch.setattr(
        _source_history,
        "registered_purge_history_tables",
        lambda: ("history_table",),
    )

    with patch.object(
        _source_history,
        "_read_only_source_cursor",
        lambda _connection: _fake_source_cursor(cursor),
    ):
        history = _cross_database._read_source_purge_history(
            _source_connection(),
            (),
        )

    assert history == (record,)
    assert any("history_table" in statement for statement in cursor.statements)


def test_source_reader_refuses_a_writable_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = _FakeCursor(transaction_read_only="off")
    monkeypatch.setattr(
        _source_history,
        "registered_purge_history_tables",
        lambda: (),
    )

    with patch.object(
        _source_history,
        "_read_only_source_cursor",
        lambda _connection: _fake_source_cursor(cursor),
    ):
        with pytest.raises(BackupRestoreBlocked, match="did not open a read-only"):
            _cross_database._read_source_purge_history(_source_connection(), ())


def test_source_reader_refuses_a_table_absent_on_the_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = _FakeCursor(undefined_table=True)
    monkeypatch.setattr(
        _source_history,
        "registered_purge_history_tables",
        lambda: ("history_table",),
    )

    with patch.object(
        _source_history,
        "_read_only_source_cursor",
        lambda _connection: _fake_source_cursor(cursor),
    ):
        with pytest.raises(BackupRestoreBlocked, match="no reachable"):
            _cross_database._read_source_purge_history(_source_connection(), ())


def test_source_connection_failure_refuses_without_the_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_url: str) -> None:
        raise psycopg2.OperationalError("password=super-secret")

    monkeypatch.setattr(psycopg2, "connect", refuse)

    with pytest.raises(BackupRestoreBlocked, match="unreachable") as raised:
        with _source_history._read_only_source_cursor(_source_connection()):
            pass  # pragma: no cover - the connection must fail first

    assert "super-secret" not in str(raised.value)


def _decision(
    history: tuple[PurgeHistoryRecord, ...],
) -> PurgeRestoreBarrierDecision:
    return PurgeRestoreBarrierDecision(
        plan=PurgeReplayPlan(recovery_point=NOW),
        replay_allowed=True,
        replay_history=history,
    )


def _execute_restore_with_marker(*_args: Any, **kwargs: Any) -> RestoreResult:
    """Run the marker callback the way the real executor does."""
    before_restore = kwargs.get("before_restore")
    if callable(before_restore):
        before_restore()
    return RestoreResult(executed=True, dry_run=False, message="done")


def test_restore_passes_the_external_history_to_both_preflights(
    tmp_path: Path,
) -> None:
    captured = _record()
    refreshed = _record(
        organization_id=captured.organization_id,
        completed_at=NOW + timedelta(hours=1),
    )
    external = _cross_database.CrossDatabaseHistory(
        history=(captured,),
        cross_database=True,
        refresh=MagicMock(return_value=(refreshed,)),
    )
    barrier = MagicMock(side_effect=[_decision((captured,)), _decision((refreshed,))])
    reapply = MagicMock()
    (tmp_path / "dump").write_bytes(b"PGDMP" + b"\x00" * 16)
    source = ResolvedRestoreSource(
        confirmation_value="dump",
        local_path=tmp_path / "dump",
        backup_format="pg_dump_custom",
        artifact=None,
    )

    with (
        patch(
            "django.db",
            SimpleNamespace(
                connections={
                    "default": SimpleNamespace(
                        settings_dict={"ENGINE": "pg", "NAME": "test"}
                    )
                }
            ),
        ),
        patch(
            "django.conf.settings",
            SimpleNamespace(DEBUG=True, BASE_DIR=tmp_path),
        ),
        patch.object(
            _restore._cross_database,
            "resolve_cross_database_history",
            return_value=external,
        ) as resolver,
        patch.object(
            _restore._purge_barrier,
            "_require_restore_purge_barrier",
            barrier,
        ),
        patch.object(
            _restore._connection,
            "resolve_guarded_backup_connection",
            return_value=SimpleNamespace(settings={}),
        ),
        patch.object(
            _restore,
            "_core_execute_restore_for_resolved_source",
            side_effect=_execute_restore_with_marker,
        ),
        patch.object(
            _restore,
            "_persist_restore_artifact_metadata",
            return_value=(),
        ),
        patch.object(
            _restore._metadata,
            "_collect_module_migration_hashes",
            return_value={},
        ),
        patch.object(
            _restore._metadata,
            "_collect_project_migration_hashes",
            return_value={},
        ),
        patch.object(
            _restore._purge_replay,
            "reapply_recorded_purges",
            reapply,
        ),
        patch.object(
            _restore._purge_replay,
            "mark_replay_pending",
            MagicMock(),
        ),
        patch.object(
            _restore._purge_replay,
            "clear_replay_pending",
            MagicMock(),
        ),
    ):
        result = _restore._execute_restore_for_resolved_source(
            source,
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recorded_source_metadata={
                "source_database_identity": SOURCE_IDENTITY,
                "source_purge_history": [],
            },
            recovery_point=NOW,
        )

    assert resolver.call_args.kwargs["recorded_metadata"] == {
        "source_database_identity": SOURCE_IDENTITY,
        "source_purge_history": [],
    }
    assert (
        resolver.call_args.kwargs["retained_reports_loader"]
        is _restore._report.collect_retained_report_metadata
    )
    assert barrier.call_args_list[0].kwargs["external_history"] == (captured,)
    assert barrier.call_args_list[1].kwargs["external_history"] == (refreshed,)
    reapply.assert_called_once_with((refreshed,))
    purge_warning = next(
        warning
        for warning in result.warnings
        if warning.code == "purge_history_reapplied"
    )
    assert "source database's purge history" in purge_warning.message


def test_restore_warns_when_the_source_is_acknowledged_lost(
    tmp_path: Path,
) -> None:
    captured = _record()
    external = _cross_database.CrossDatabaseHistory(
        history=(captured,),
        cross_database=True,
        refresh=MagicMock(return_value=(captured,)),
        source_lost_database="source_db",
    )
    barrier = MagicMock(side_effect=[_decision((captured,)), _decision((captured,))])
    reapply = MagicMock()
    persist = MagicMock(return_value=())
    archive_content = b"PGDMP" + b"\x00" * 16
    (tmp_path / "dump").write_bytes(archive_content)
    source = ResolvedRestoreSource(
        confirmation_value="dump",
        local_path=tmp_path / "dump",
        backup_format="pg_dump_custom",
        artifact=SimpleNamespace(
            local_path=str(tmp_path / "dump"),
            is_export_only=lambda: False,
            backup_format="pg_dump_custom",
            checksum_sha256=hashlib.sha256(archive_content).hexdigest(),
            size_bytes=len(archive_content),
        ),
    )

    with (
        patch(
            "django.db",
            SimpleNamespace(
                connections={
                    "default": SimpleNamespace(
                        settings_dict={"ENGINE": "pg", "NAME": "test"}
                    )
                }
            ),
        ),
        patch(
            "django.conf.settings",
            SimpleNamespace(DEBUG=True, BASE_DIR=tmp_path),
        ),
        patch("django.utils.timezone.now", return_value=NOW),
        patch.object(
            _restore._cross_database,
            "resolve_cross_database_history",
            return_value=external,
        ) as resolver,
        patch.object(
            _restore._purge_barrier,
            "_require_restore_purge_barrier",
            barrier,
        ),
        patch.object(
            _restore._connection,
            "resolve_guarded_backup_connection",
            return_value=SimpleNamespace(settings={}),
        ),
        patch.object(
            _restore,
            "_core_execute_restore_for_resolved_source",
            side_effect=_execute_restore_with_marker,
        ),
        patch.object(
            _restore,
            "_persist_restore_artifact_metadata",
            persist,
        ),
        patch.object(
            _restore,
            "_persistence",
            SimpleNamespace(get_authoritative_snapshot_for_artifact=lambda _: None),
        ),
        patch.object(
            _restore_guard,
            "_persistence",
            SimpleNamespace(get_authoritative_snapshot_for_artifact=lambda _: None),
        ),
        patch.object(
            _restore._metadata,
            "_collect_module_migration_hashes",
            return_value={},
        ),
        patch.object(
            _restore._metadata,
            "_collect_project_migration_hashes",
            return_value={},
        ),
        patch.object(
            _restore._purge_replay,
            "reapply_recorded_purges",
            reapply,
        ),
        patch.object(
            _restore._purge_replay,
            "mark_replay_pending",
            MagicMock(),
        ),
        patch.object(
            _restore._purge_replay,
            "clear_replay_pending",
            MagicMock(),
        ),
    ):
        result = _restore._execute_restore_for_resolved_source(
            source,
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recorded_source_metadata={
                "source_database_identity": SOURCE_IDENTITY,
                "source_purge_history": [],
            },
            recovery_point=NOW,
            source_lost_confirmation="source_db",
        )

    assert resolver.call_args.kwargs["source_lost_confirmation"] == "source_db"
    reapply.assert_called_once_with((captured,))
    record = persist.call_args.kwargs["metadata_updates"]["source_lost_acknowledgement"]
    assert record["source_database"] == "source_db"
    assert record["warning_code"] == "source_lost_purges_not_reapplied"
    assert record["window_basis"] == "restored_capture"
    assert record["window_start"] == NOW.astimezone(timezone.utc).isoformat()
    assert record["newest_retained_capture"] is None
    source_lost_warning = next(
        warning
        for warning in result.warnings
        if warning.code == "source_lost_purges_not_reapplied"
    )
    assert "source_db" in source_lost_warning.message
    assert "restored capture" in source_lost_warning.message
    assert NOW.astimezone(timezone.utc).isoformat() in source_lost_warning.message
    assert source_lost_warning.details == {
        "source_database": "source_db",
        "window_basis": "restored_capture",
        "window_start": NOW.astimezone(timezone.utc).isoformat(),
    }
    replay_warning = next(
        warning
        for warning in result.warnings
        if warning.code == "purge_history_reapplied"
    )
    assert "acknowledged lost" in replay_warning.message


def test_relink_failure_binds_the_executed_result(tmp_path: Path) -> None:
    """A metadata-persist failure after replacement raises the typed relink error.

    The marker cleared before the relink runs, so the failure must carry
    the executed result and manual-reconciliation guidance instead of
    reading as a retryable failed restore.
    """
    captured = _record()
    external = _cross_database.CrossDatabaseHistory(
        history=(captured,),
        cross_database=True,
        refresh=MagicMock(return_value=(captured,)),
        source_lost_database="source_db",
    )
    barrier = MagicMock(side_effect=[_decision((captured,)), _decision((captured,))])
    clearer = MagicMock()
    persist = MagicMock(
        side_effect=_primitives.BackupError(
            "Restore executed, but the backup artifact and snapshot "
            "metadata could not be persisted in the restored database: "
            "conflicting row owner synthetic.user@example.com."
        )
    )
    archive_content = b"PGDMP" + b"\x00" * 16
    (tmp_path / "dump").write_bytes(archive_content)
    source = ResolvedRestoreSource(
        confirmation_value="dump",
        local_path=tmp_path / "dump",
        backup_format="pg_dump_custom",
        artifact=SimpleNamespace(
            local_path=str(tmp_path / "dump"),
            is_export_only=lambda: False,
            backup_format="pg_dump_custom",
            checksum_sha256=hashlib.sha256(archive_content).hexdigest(),
            size_bytes=len(archive_content),
        ),
    )

    with (
        patch(
            "django.db",
            SimpleNamespace(
                connections={
                    "default": SimpleNamespace(
                        settings_dict={"ENGINE": "pg", "NAME": "test"}
                    )
                }
            ),
        ),
        patch(
            "django.conf.settings",
            SimpleNamespace(DEBUG=True, BASE_DIR=tmp_path),
        ),
        patch("django.utils.timezone.now", return_value=NOW),
        patch.object(
            _restore._cross_database,
            "resolve_cross_database_history",
            return_value=external,
        ),
        patch.object(
            _restore._purge_barrier,
            "_require_restore_purge_barrier",
            barrier,
        ),
        patch.object(
            _restore._connection,
            "resolve_guarded_backup_connection",
            return_value=SimpleNamespace(settings={}),
        ),
        patch.object(
            _restore,
            "_core_execute_restore_for_resolved_source",
            side_effect=_execute_restore_with_marker,
        ),
        patch.object(_restore, "_persist_restore_artifact_metadata", persist),
        patch.object(
            _restore,
            "_persistence",
            SimpleNamespace(get_authoritative_snapshot_for_artifact=lambda _: None),
        ),
        patch.object(
            _restore_guard,
            "_persistence",
            SimpleNamespace(get_authoritative_snapshot_for_artifact=lambda _: None),
        ),
        patch.object(
            _restore._metadata,
            "_collect_module_migration_hashes",
            return_value={},
        ),
        patch.object(
            _restore._metadata,
            "_collect_project_migration_hashes",
            return_value={},
        ),
        patch.object(
            _restore._purge_replay,
            "reapply_recorded_purges",
            MagicMock(),
        ),
        patch.object(_restore._purge_replay, "mark_replay_pending", MagicMock()),
        patch.object(_restore._purge_replay, "clear_replay_pending", clearer),
        pytest.raises(_restore._RestoreRelinkFailedError) as raised,
    ):
        _restore._execute_restore_for_resolved_source(
            source,
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recorded_source_metadata={
                "source_database_identity": SOURCE_IDENTITY,
                "source_purge_history": [],
            },
            recovery_point=NOW,
            source_lost_confirmation="source_db",
        )

    message = str(raised.value)
    assert "checked artifact relink after the catalog rewind" in message
    assert "could not be proved" in message
    assert "Do not re-run the restore." in message
    assert "synthetic.user@example.com" not in message
    assert raised.value.result.executed is True
    warning_codes = [warning.code for warning in raised.value.result.warnings]
    assert "source_lost_purges_not_reapplied" in warning_codes
    assert "purge_history_reapplied" in warning_codes
    clearer.assert_called_once()


def test_restore_names_the_retained_capture_that_narrows_the_lost_source_window() -> (
    None
):
    """A newer same-source retained capture starts the reported window."""
    retained_at = NOW + timedelta(hours=1)
    history = _cross_database.CrossDatabaseHistory(
        history=(),
        cross_database=True,
        refresh=MagicMock(return_value=()),
        source_lost_database="source_db",
        newest_retained_capture=_cross_database.RetainedCapture(
            retained_at,
            "snap-newer",
        ),
    )

    window = _restore._source_lost_window(
        history,
        _restore._RestoredCapture(NOW, True),
    )
    warnings = _restore._collect_source_lost_restore_warnings(history, window)
    record = _restore._source_lost_restore_record(history, window, restored_at=NOW)

    assert window.basis == "newest_retained_capture"
    assert "newest retained capture" in warnings[0].message
    assert retained_at.isoformat() in warnings[0].message
    assert "snap-newer" in warnings[0].message
    assert warnings[0].details == {
        "source_database": "source_db",
        "window_basis": "newest_retained_capture",
        "window_start": retained_at.isoformat(),
        "retained_report": "snap-newer",
    }
    acknowledgement = record["source_lost_acknowledgement"]
    assert acknowledgement["window_basis"] == "newest_retained_capture"
    assert acknowledgement["window_start"] == retained_at.isoformat()
    assert acknowledgement["newest_retained_capture"] == {
        "snapshot_id": "snap-newer",
        "captured_at": retained_at.isoformat(),
    }


@pytest.mark.parametrize(
    "retained_at",
    [NOW, NOW - timedelta(hours=1)],
)
def test_restore_keeps_the_restored_capture_when_the_catalog_is_not_newer(
    retained_at: datetime,
) -> None:
    """An equal or older retained capture proves no narrower window."""
    history = _cross_database.CrossDatabaseHistory(
        history=(),
        cross_database=True,
        refresh=MagicMock(return_value=()),
        source_lost_database="source_db",
        newest_retained_capture=_cross_database.RetainedCapture(
            retained_at,
            "snap-retained",
        ),
    )

    window = _restore._source_lost_window(
        history,
        _restore._RestoredCapture(NOW, True),
    )

    assert window.basis == "restored_capture"
    assert window.started_at == NOW
    assert window.retained_report_label is None


def test_restore_keeps_the_restored_window_without_a_known_restore_capture() -> None:
    """An unknown restored capture never borrows the retained capture's time."""
    retained_at = NOW + timedelta(hours=1)
    history = _cross_database.CrossDatabaseHistory(
        history=(),
        cross_database=True,
        refresh=MagicMock(return_value=()),
        source_lost_database="source_db",
        newest_retained_capture=_cross_database.RetainedCapture(
            retained_at,
            "snap-newer",
        ),
    )

    window = _restore._source_lost_window(
        history,
        _restore._RestoredCapture(None, True),
    )
    warning = _restore._collect_source_lost_restore_warnings(history, window)[0]

    assert window.basis == "restored_capture"
    assert window.started_at is None
    assert "restored recovery point" in warning.message
    assert retained_at.isoformat() not in warning.message


def test_restore_does_not_treat_the_restored_dump_as_a_newer_capture(
    tmp_path: Path,
) -> None:
    """A resumed dump's own report cannot narrow its window as a newer capture."""
    resumed_capture = NOW + timedelta(hours=1)
    history = _cross_database.CrossDatabaseHistory(
        history=(),
        cross_database=True,
        refresh=MagicMock(return_value=()),
        source_lost_database="source_db",
        newest_retained_capture=_cross_database.RetainedCapture(
            resumed_capture,
            "snap-resumed",
        ),
    )
    artifact = _artifact(identity=SOURCE_IDENTITY, history=[])
    artifact.metadata_json["created_at"] = resumed_capture.isoformat()
    (tmp_path / "dump").write_bytes(b"PGDMP" + b"\x00" * 16)
    source = ResolvedRestoreSource(
        confirmation_value="dump",
        local_path=tmp_path / "dump",
        backup_format="pg_dump_custom",
        artifact=artifact,
    )

    window = _restore._source_lost_window(
        history,
        _restore._lost_source_restore_capture(source, NOW, None),
    )

    assert window.basis == "restored_capture"
    assert window.started_at == resumed_capture
    assert window.retained_report_label is None


def test_lost_source_capture_falls_back_to_the_reported_recovery_point(
    tmp_path: Path,
) -> None:
    """A source without an artifact row uses the report's capture start."""
    (tmp_path / "dump").write_bytes(b"PGDMP" + b"\x00" * 16)
    source = ResolvedRestoreSource(
        confirmation_value="dump",
        local_path=tmp_path / "dump",
        backup_format="pg_dump_custom",
        artifact=None,
    )
    recorded_capture = NOW + timedelta(hours=1)

    fallback = _restore._lost_source_restore_capture(source, NOW, None)
    assert fallback.started_at == NOW
    assert fallback.verified is False

    reported = _restore._lost_source_restore_capture(
        source,
        NOW,
        {"created_at": recorded_capture.isoformat()},
    )
    assert reported.started_at == recorded_capture
    assert reported.verified is True

    unusable = _restore._lost_source_restore_capture(
        source,
        None,
        {"created_at": "9999-12-31T23:59:59-01:00"},
    )
    assert unusable.started_at is None
    assert unusable.verified is False


def test_restore_report_uses_the_dump_capture_start_for_a_resumed_snapshot(
    tmp_path: Path,
) -> None:
    """A resumed dump restored from a report matches its own retained capture."""
    resumed_capture = NOW + timedelta(hours=1)
    history = _cross_database.CrossDatabaseHistory(
        history=(),
        cross_database=True,
        refresh=MagicMock(return_value=()),
        source_lost_database="source_db",
        newest_retained_capture=_cross_database.RetainedCapture(
            resumed_capture,
            "snap-resumed",
        ),
    )
    (tmp_path / "dump").write_bytes(b"PGDMP" + b"\x00" * 16)
    source = ResolvedRestoreSource(
        confirmation_value="dump",
        local_path=tmp_path / "dump",
        backup_format="pg_dump_custom",
        artifact=None,
    )

    window = _restore._source_lost_window(
        history,
        _restore._lost_source_restore_capture(
            source,
            NOW,
            {"created_at": resumed_capture.isoformat()},
        ),
    )

    assert window.basis == "restored_capture"
    assert window.started_at == resumed_capture
    assert window.retained_report_label is None


@pytest.mark.parametrize("include_capture_started_at", [True, False])
def test_public_report_restore_does_not_treat_its_dump_as_a_newer_capture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    include_capture_started_at: bool,
) -> None:
    """The public saved-report restore reads the real builder and catalog.

    A report saved before the capture-start field existed carries only the
    snapshot row time; that unverified fallback must not let the same dump's
    catalog entry look like a newer retained capture.
    """
    from quickscale_core.dr_engine import _report
    from quickscale_core.dr_engine import adapter

    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    snapshot_time = NOW - timedelta(hours=2)
    dump_capture = NOW + timedelta(hours=1)
    artifact = SimpleNamespace(
        pk=11,
        filename="dump",
        status="ready",
        storage_target="local",
        backup_format="pg_dump_custom",
        local_path=str(tmp_path / "dump"),
        remote_key="",
        checksum_sha256="checksum",
        size_bytes=10,
        metadata_json={
            "created_at": dump_capture.isoformat(),
            "source_database_identity": dict(SOURCE_IDENTITY),
            "source_purge_history": [],
        },
        created_at=NOW,
        effective_restore_scope=lambda: "full",
        restore_scope_label=lambda: "Full database",
    )
    snapshot = SimpleNamespace(
        snapshot_id="snap-resumed",
        status="ready",
        source_environment="local",
        created_at=snapshot_time,
        updated_at=snapshot_time,
        failure_note="",
        local_root_path=str(tmp_path / "snap"),
        remote_root_key="",
        has_active_rollback_pin=lambda **_kwargs: False,
        rollback_pin_expires_at=None,
        rollback_pin_reason="",
        authoritative_dump=artifact,
    )
    (tmp_path / "dump").write_bytes(b"dump")
    with (
        patch.object(
            _report._paths,
            "_get_snapshot_report_children",
            return_value=(None, {}, {}),
        ),
        patch.object(
            _report,
            "_build_snapshot_full_backup_contract",
            return_value={},
        ),
    ):
        report = _report.build_backup_snapshot_report(snapshot, now=NOW)
    assert report["created_at"] == snapshot_time.isoformat()
    assert (
        report["authoritative_dump"]["capture_started_at"] == dump_capture.isoformat()
    )
    if not include_capture_started_at:
        # A JSON export saved before the capture-start field existed.
        report["authoritative_dump"].pop("capture_started_at")
    expected_start = dump_capture if include_capture_started_at else snapshot_time

    def execute_with_marker(*_args: Any, **kwargs: Any) -> RestoreResult:
        kwargs["before_restore"]()
        return RestoreResult(executed=True, dry_run=False, message="done")

    with (
        patch.object(
            _report._persistence,
            "iter_retained_snapshots",
            return_value=iter([snapshot]),
        ),
        patch(
            "django.db",
            SimpleNamespace(
                connections={
                    "default": SimpleNamespace(settings_dict=dict(TARGET_SETTINGS))
                }
            ),
        ),
        patch(
            "django.conf.settings",
            SimpleNamespace(DEBUG=True, BASE_DIR=tmp_path),
        ),
        patch.object(
            _restore._lock,
            "lifecycle_lease",
            return_value=nullcontext(
                SimpleNamespace(verified_transaction=lambda: nullcontext(object()))
            ),
        ),
        patch.object(
            _restore._purge_barrier,
            "_require_restore_purge_barrier",
            return_value=_decision(()),
        ),
        patch.object(
            _restore._connection,
            "resolve_guarded_backup_connection",
            return_value=SimpleNamespace(settings=dict(TARGET_SETTINGS)),
        ),
        # The forward preflight sees an empty target; this test owns the
        # lost-source window, not target compatibility.
        patch.object(
            _restore_preflight,
            "_target_schema_object_names",
            return_value=(frozenset(), {}),
        ),
        patch.object(
            _primitives,
            "_archive_schema_object_names",
            return_value=None,
        ),
        patch.object(
            _restore,
            "_core_execute_restore_for_resolved_source",
            side_effect=execute_with_marker,
        ),
        patch.object(
            _restore._metadata,
            "_collect_module_migration_hashes",
            return_value={},
        ),
        patch.object(
            _restore._metadata,
            "_collect_project_migration_hashes",
            return_value={},
        ),
        patch.object(adapter, "_run_post_restore_migration", return_value="migrated"),
        patch.object(adapter, "_run_post_restore_check", return_value="checked"),
    ):
        payload = adapter.execute_database_restore(
            report,
            allow_restore=True,
            source_lost_confirmation="source_db",
        )

    warning = next(
        item
        for item in payload["warnings"]
        if item["code"] == "source_lost_purges_not_reapplied"
    )
    assert warning["details"]["window_basis"] == "restored_capture"
    assert warning["details"]["window_start"] == expected_start.isoformat()
    assert "snap-resumed" not in warning["message"]


def test_same_name_at_a_different_host_is_not_an_in_place_restore(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The target's host-alias option never masks a different source database."""
    monkeypatch.setenv("QS_BACKUPS_ALLOW_DB_HOST_ALIAS", "1")
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    with pytest.raises(
        BackupRestoreBlocked, match=_cross_database.SOURCE_DB_URL_ENV_VAR
    ):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(
                identity={**SOURCE_IDENTITY, "name": TARGET_IDENTITY["name"]},
                history=[],
            ),
            target_settings=TARGET_SETTINGS,
        )


def test_report_metadata_drives_a_cross_database_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A snapshot-report restore supplies the capture keys without an artifact row."""
    monkeypatch.setenv(
        _cross_database.SOURCE_DB_URL_ENV_VAR,
        "postgresql://postgres@prod.example:5432/source_db",
    )
    source_record = _record()

    with patch.object(
        _cross_database,
        "_read_source_purge_history",
        return_value=(source_record,),
    ) as reader:
        history = _cross_database.resolve_cross_database_history(
            artifact=None,
            target_settings=TARGET_SETTINGS,
            recorded_metadata={
                "source_database_identity": SOURCE_IDENTITY,
                "source_purge_history": [],
            },
        )

    assert history.cross_database is True
    assert history.history == (source_record,)
    reader.assert_called_once()


def test_report_collects_the_source_capture_metadata() -> None:
    """The snapshot report carries both capture keys for a report restore."""
    from quickscale_core.dr_engine import _report

    record = _record()
    artifact = _artifact(identity=SOURCE_IDENTITY, history=[_serialized(record)])

    assert (
        _report._collect_artifact_source_database_identity(artifact) == SOURCE_IDENTITY
    )
    assert _report._collect_artifact_source_purge_history(artifact) == [
        _serialized(record)
    ]


def test_snapshot_report_payload_carries_the_source_capture_metadata() -> None:
    """The built report exposes the keys the report restore reads back."""
    from quickscale_core.dr_engine import _report

    record = _record()
    artifact = _artifact(identity=SOURCE_IDENTITY, history=[_serialized(record)])
    artifact.pk = 7
    artifact.filename = "dump.dump"
    artifact.status = "ready"
    artifact.storage_target = "local"
    artifact.backup_format = "pg_dump_custom"
    artifact.local_path = "/tmp/dump.dump"
    artifact.remote_key = ""
    artifact.checksum_sha256 = "checksum"
    artifact.size_bytes = 10
    artifact.created_at = NOW
    artifact.effective_restore_scope = lambda: "full"
    artifact.restore_scope_label = lambda: "Full database"
    snapshot = SimpleNamespace(
        snapshot_id="snap-001",
        status="ready",
        source_environment="local",
        created_at=NOW,
        updated_at=NOW,
        failure_note="",
        local_root_path="/tmp/snap-001",
        remote_root_key="",
        has_active_rollback_pin=lambda **_kwargs: False,
        rollback_pin_expires_at=None,
        rollback_pin_reason="",
        authoritative_dump=artifact,
    )

    with (
        patch.object(
            _report._paths,
            "_get_snapshot_report_children",
            return_value=(None, {}, {}),
        ),
        patch.object(
            _report,
            "_build_snapshot_full_backup_contract",
            return_value={},
        ),
    ):
        report = _report.build_backup_snapshot_report(snapshot, now=NOW)

    assert report["authoritative_dump"]["source_database_identity"] == SOURCE_IDENTITY
    assert report["authoritative_dump"]["source_purge_history"] == [_serialized(record)]
    assert report["authoritative_dump"]["capture_started_at"] == NOW.isoformat()


def test_snapshot_report_tolerates_non_object_capture_metadata() -> None:
    """A malformed metadata value yields no capture start instead of crashing."""
    from quickscale_core.dr_engine import _report

    artifact = SimpleNamespace(
        pk=8,
        filename="dump.dump",
        status="ready",
        storage_target="local",
        backup_format="pg_dump_custom",
        local_path="/tmp/dump.dump",
        remote_key="",
        checksum_sha256="checksum",
        size_bytes=10,
        metadata_json=[],
        created_at=NOW,
        effective_restore_scope=lambda: "full",
        restore_scope_label=lambda: "Full database",
    )
    snapshot = SimpleNamespace(
        snapshot_id="snap-002",
        status="ready",
        source_environment="local",
        created_at=NOW,
        updated_at=NOW,
        failure_note="",
        local_root_path="/tmp/snap-002",
        remote_root_key="",
        has_active_rollback_pin=lambda **_kwargs: False,
        rollback_pin_expires_at=None,
        rollback_pin_reason="",
        authoritative_dump=artifact,
    )

    with (
        patch.object(
            _report._paths,
            "_get_snapshot_report_children",
            return_value=(None, {}, {}),
        ),
        patch.object(
            _report,
            "_build_snapshot_full_backup_contract",
            return_value={},
        ),
    ):
        report = _report.build_backup_snapshot_report(snapshot, now=NOW)

    assert report["authoritative_dump"]["capture_started_at"] is None


def test_captured_history_dedupes_the_latest_completion() -> None:
    organization = uuid.uuid4()
    older = _record(organization_id=organization)
    newer = _record(
        organization_id=organization,
        completed_at=NOW + timedelta(hours=1),
    )
    artifact = _artifact(
        identity=TARGET_IDENTITY,
        history=[_serialized(older), _serialized(newer)],
    )

    history = _cross_database._recorded_history(artifact)

    assert history == (newer,)


def test_source_read_ignores_the_restore_level_marker_row() -> None:
    """The nil-UUID marker row is restore state, never a purge history row."""
    marker_organization_id = uuid.UUID(int=0)
    real_organization_id = uuid.uuid4()

    class Cursor:
        @staticmethod
        def execute(statement: object) -> None:
            return None

        @staticmethod
        def fetchall() -> list[tuple[object, ...]]:
            return [
                (marker_organization_id, uuid.uuid4(), NOW, None),
                (real_organization_id, uuid.uuid4(), NOW, None),
            ]

    records = _source_history._read_source_table(Cursor(), "history_table")

    assert [record.organization_id for record in records] == [real_organization_id]


def _metadata(
    identity: dict[str, str] | None,
    history: list[dict[str, str]] | None,
    *,
    captured_at: datetime | str | None = NOW,
) -> dict[str, Any]:
    """Return one retained report's capture metadata."""
    metadata: dict[str, Any] = {}
    if isinstance(captured_at, datetime):
        metadata["created_at"] = captured_at.isoformat()
    elif captured_at is not None:
        metadata["created_at"] = captured_at
    if identity is not None:
        metadata["source_database_identity"] = dict(identity)
    if history is not None:
        metadata["source_purge_history"] = [dict(record) for record in history]
    return metadata


def test_same_database_unions_every_retained_report_of_the_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only retained reports recorded from the restored source contribute."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    captured = _record()
    retained = _record()
    other_source = _record()
    loader = MagicMock(
        return_value=(
            ("snap-newer", _metadata(TARGET_IDENTITY, [_serialized(retained)])),
            ("snap-other", _metadata(SOURCE_IDENTITY, [_serialized(other_source)])),
            ("snap-pre-feature", _metadata(None, None)),
        )
    )

    history = _cross_database.resolve_cross_database_history(
        artifact=_artifact(
            identity=TARGET_IDENTITY,
            history=[_serialized(captured)],
        ),
        target_settings=TARGET_SETTINGS,
        retained_reports_loader=loader,
    )

    loader.assert_called_once_with()
    assert history.cross_database is False
    assert history.history == merge_purge_history((captured,), (retained,))
    assert history.refresh() == merge_purge_history((captured,), (retained,))


def test_different_source_report_with_unreadable_history_is_excluded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A conclusively different source cannot block the restored source."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    captured = _record()
    different_source = {
        "source_database_identity": dict(SOURCE_IDENTITY),
        "source_purge_history": "unreadable",
    }

    history = _cross_database.resolve_cross_database_history(
        artifact=_artifact(
            identity=TARGET_IDENTITY,
            history=[_serialized(captured)],
        ),
        target_settings=TARGET_SETTINGS,
        retained_reports_loader=lambda: (("snap-other-source", different_source),),
    )

    assert history.history == (captured,)


def test_retained_report_loader_is_not_called_for_a_pre_feature_artifact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An artifact with no capture keys has no provenance for the union."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    loader = MagicMock()

    history = _cross_database.resolve_cross_database_history(
        artifact=_artifact(identity=None, history=None),
        target_settings=TARGET_SETTINGS,
        retained_reports_loader=loader,
    )

    loader.assert_not_called()
    assert history.history == ()


def test_unreadable_retained_report_refuses_and_names_the_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A retained report with malformed history refuses the restore."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    malformed = _metadata(
        TARGET_IDENTITY,
        [
            {
                "table_name": "history_table",
                "organization_id": "not-a-uuid",
                "purge_id": str(uuid.uuid4()),
                "completed_at": NOW.isoformat(),
            }
        ],
    )

    with pytest.raises(
        BackupRestoreBlocked,
        match=(
            "retained snapshot report 'snap-broken' records unreadable capture metadata"
        ),
    ):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=TARGET_IDENTITY, history=[]),
            target_settings=TARGET_SETTINGS,
            retained_reports_loader=lambda: (("snap-broken", malformed),),
        )


def test_partial_retained_report_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A retained report with only one capture key refuses the restore."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    with pytest.raises(
        BackupRestoreBlocked,
        match="retained snapshot report 'snap-partial'.*only one of",
    ):
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=TARGET_IDENTITY, history=[]),
            target_settings=TARGET_SETTINGS,
            retained_reports_loader=lambda: (
                ("snap-partial", _metadata(TARGET_IDENTITY, None)),
            ),
        )


def test_source_lost_unions_retained_reports_without_a_source_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The lost-source path keeps every retained capture and skips the source."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    captured = _record()
    retained = _record()

    with patch.object(
        _cross_database,
        "_read_source_purge_history",
    ) as reader:
        history = _cross_database.resolve_cross_database_history(
            artifact=_artifact(
                identity=SOURCE_IDENTITY,
                history=[_serialized(captured)],
            ),
            target_settings=TARGET_SETTINGS,
            source_lost_confirmation="source_db",
            retained_reports_loader=lambda: (
                ("snap-newer", _metadata(SOURCE_IDENTITY, [_serialized(retained)])),
            ),
        )

    reader.assert_not_called()
    assert history.cross_database is True
    assert history.source_lost_database == "source_db"
    assert history.history == merge_purge_history((captured,), (retained,))
    assert history.refresh() == merge_purge_history((captured,), (retained,))
    assert history.newest_retained_capture is not None
    assert history.newest_retained_capture.report_label == "snap-newer"


def test_source_lost_names_the_newest_matching_retained_capture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The narrowest window uses the newest readable same-source capture."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    older = NOW - timedelta(hours=2)
    newer = NOW + timedelta(hours=1)

    history = _cross_database.resolve_cross_database_history(
        artifact=_artifact(identity=SOURCE_IDENTITY, history=[]),
        target_settings=TARGET_SETTINGS,
        source_lost_confirmation="source_db",
        retained_reports_loader=lambda: (
            ("snap-older", _metadata(SOURCE_IDENTITY, [], captured_at=older)),
            ("snap-newer", _metadata(SOURCE_IDENTITY, [], captured_at=newer)),
            ("snap-other", _metadata(TARGET_IDENTITY, [], captured_at=newer)),
        ),
    )

    assert history.newest_retained_capture == _cross_database.RetainedCapture(
        newer,
        "snap-newer",
    )


@pytest.mark.parametrize(
    "captured_at",
    [
        "not-a-time",
        "2026-11-18T10:00:00",
        "9999-12-31T23:59:59-01:00",
    ],
)
def test_source_lost_keeps_the_window_wider_without_a_readable_capture_time(
    monkeypatch: pytest.MonkeyPatch,
    captured_at: str,
) -> None:
    """An unreadable retained capture time contributes no narrowing evidence."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    retained = _record()

    history = _cross_database.resolve_cross_database_history(
        artifact=_artifact(identity=SOURCE_IDENTITY, history=[]),
        target_settings=TARGET_SETTINGS,
        source_lost_confirmation="source_db",
        retained_reports_loader=lambda: (
            (
                "snap-unreadable-time",
                _metadata(
                    SOURCE_IDENTITY,
                    [_serialized(retained)],
                    captured_at=captured_at,
                ),
            ),
        ),
    )

    assert history.history == (retained,)
    assert history.newest_retained_capture is None


def test_declared_source_unions_captured_retained_and_source_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The copy path adds retained captures to its captured/source union."""
    monkeypatch.setenv(
        _cross_database.SOURCE_DB_URL_ENV_VAR,
        "postgresql://postgres@prod.example:5432/source_db",
    )
    captured = _record()
    retained = _record()
    source_record = _record()
    expected = merge_purge_history((captured,), (retained,), (source_record,))

    with patch.object(
        _cross_database,
        "_read_source_purge_history",
        return_value=(source_record,),
    ) as reader:
        history = _cross_database.resolve_cross_database_history(
            artifact=_artifact(
                identity=SOURCE_IDENTITY,
                history=[_serialized(captured)],
            ),
            target_settings=TARGET_SETTINGS,
            retained_reports_loader=lambda: (
                ("snap-newer", _metadata(SOURCE_IDENTITY, [_serialized(retained)])),
            ),
        )

        assert history.cross_database is True
        assert history.history == expected
        assert history.refresh() == expected

    assert reader.call_count == 2


def test_retained_report_reader_returns_every_report_label_and_metadata() -> None:
    """The report reader returns each retained snapshot's label and metadata."""
    from quickscale_core.dr_engine import _report

    first = SimpleNamespace(
        pk=1,
        snapshot_id="snap-001",
        authoritative_dump=SimpleNamespace(metadata_json={"a": 1}),
    )
    second = SimpleNamespace(
        pk=2,
        snapshot_id="snap-002",
        authoritative_dump=SimpleNamespace(metadata_json={"b": 2}),
    )

    with patch.object(
        _report._persistence,
        "iter_retained_snapshots",
        return_value=iter([first, second]),
    ):
        reports = _report.collect_retained_report_metadata()

    assert reports == (("snap-001", {"a": 1}), ("snap-002", {"b": 2}))


def test_retained_report_reader_refuses_a_ready_snapshot_without_a_dump() -> None:
    """A ready retained snapshot with no dump is unreadable; escalate, never delete."""
    from quickscale_core.dr_engine import _report

    snapshot = SimpleNamespace(
        pk=9,
        snapshot_id="snap-orphan",
        authoritative_dump=None,
    )

    with (
        patch.object(
            _report._persistence,
            "iter_retained_snapshots",
            return_value=iter([snapshot]),
        ),
        pytest.raises(
            BackupRestoreBlocked,
            match="retained snapshot report 'snap-orphan'.*no authoritative",
        ) as caught,
    ):
        _report.collect_retained_report_metadata()

    message = str(caught.value)
    assert "recover or corroborate" in message
    assert "escalate" in message
    assert "remove the retained record" not in message


def test_retained_report_reader_refuses_unreadable_metadata_with_escalation() -> None:
    """Unreadable capture metadata keeps the restore blocked and escalates."""
    from quickscale_core.dr_engine import _report

    snapshot = SimpleNamespace(
        pk=10,
        snapshot_id="snap-unreadable",
        authoritative_dump=SimpleNamespace(metadata_json=None),
    )

    with (
        patch.object(
            _report._persistence,
            "iter_retained_snapshots",
            return_value=iter([snapshot]),
        ),
        pytest.raises(
            BackupRestoreBlocked,
            match="retained snapshot report 'snap-unreadable'.*unreadable capture metadata",
        ) as caught,
    ):
        _report.collect_retained_report_metadata()

    message = str(caught.value)
    assert "recover or corroborate" in message
    assert "escalate" in message
    assert "remove the retained record" not in message


@pytest.mark.parametrize("credential_url", _UNSAFE_SOURCE_IDENTITIES)
def test_retained_report_reader_withholds_an_unsafe_label(
    credential_url: str,
) -> None:
    """A retained report label that is a credential URL is withheld whole."""
    from quickscale_core.dr_engine import _report

    snapshot = SimpleNamespace(
        pk=11,
        snapshot_id=credential_url,
        authoritative_dump=SimpleNamespace(metadata_json=None),
    )

    with (
        patch.object(
            _report._persistence,
            "iter_retained_snapshots",
            return_value=iter([snapshot]),
        ),
        pytest.raises(BackupRestoreBlocked) as caught,
    ):
        _report.collect_retained_report_metadata()

    message = str(caught.value)
    assert "identity withheld" in message
    for fragment in _UNSAFE_IDENTITY_FRAGMENTS:
        assert fragment not in message


def _unsafe_source_identity(credential_url: str) -> dict[str, str]:
    """Return a saved report identity whose name is a credential URL."""
    return {
        "engine": "django.db.backends.postgresql",
        "host": "prod.example",
        "port": "5432",
        "name": credential_url,
    }


@pytest.mark.parametrize("credential_url", _UNSAFE_SOURCE_IDENTITIES)
def test_unsafe_recorded_source_identity_is_withheld_from_the_refusal(
    monkeypatch: pytest.MonkeyPatch,
    credential_url: str,
) -> None:
    """A saved report's credential-shaped identity is withheld whole."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    with pytest.raises(BackupRestoreBlocked) as caught:
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(
                identity=_unsafe_source_identity(credential_url),
                history=[],
            ),
            target_settings=TARGET_SETTINGS,
        )

    message = str(caught.value)
    assert "identity withheld" in message
    assert _cross_database.SOURCE_DB_URL_ENV_VAR in message
    for fragment in _UNSAFE_IDENTITY_FRAGMENTS:
        assert fragment not in message


@pytest.mark.parametrize("credential_url", _UNSAFE_SOURCE_IDENTITIES)
def test_unsafe_recorded_source_identity_is_withheld_from_the_declared_mismatch(
    monkeypatch: pytest.MonkeyPatch,
    credential_url: str,
) -> None:
    """The declared-source mismatch withholds an unsafe recorded identity."""
    monkeypatch.setenv(
        _cross_database.SOURCE_DB_URL_ENV_VAR,
        "postgresql://postgres@prod.example:5432/other_db",
    )

    with pytest.raises(BackupRestoreBlocked) as caught:
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(
                identity=_unsafe_source_identity(credential_url),
                history=[],
            ),
            target_settings=TARGET_SETTINGS,
        )

    message = str(caught.value)
    assert "identity withheld" in message
    assert _cross_database.SOURCE_DB_URL_ENV_VAR in message
    for fragment in _UNSAFE_IDENTITY_FRAGMENTS:
        assert fragment not in message


@pytest.mark.parametrize("credential_url", _UNSAFE_SOURCE_IDENTITIES)
def test_unsafe_source_lost_target_is_withheld_from_the_refusal(
    monkeypatch: pytest.MonkeyPatch,
    credential_url: str,
) -> None:
    """A mis-typed lost-source acknowledgement withholds an unsafe identity."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)

    with pytest.raises(BackupRestoreBlocked) as caught:
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(
                identity=_unsafe_source_identity(credential_url),
                history=[],
            ),
            target_settings=TARGET_SETTINGS,
            source_lost_confirmation="not_the_recorded_name",
        )

    message = str(caught.value)
    assert "identity withheld" in message
    for fragment in _UNSAFE_IDENTITY_FRAGMENTS:
        assert fragment not in message


@pytest.mark.parametrize("credential_url", _UNSAFE_SOURCE_IDENTITIES)
def test_unsafe_retained_report_label_is_withheld(
    monkeypatch: pytest.MonkeyPatch,
    credential_url: str,
) -> None:
    """A retained report label that is a credential URL is withheld whole."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    malformed = _metadata(
        TARGET_IDENTITY,
        [
            {
                "table_name": "history_table",
                "organization_id": "not-a-uuid",
                "purge_id": str(uuid.uuid4()),
                "completed_at": NOW.isoformat(),
            }
        ],
    )

    with pytest.raises(BackupRestoreBlocked) as caught:
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=TARGET_IDENTITY, history=[]),
            target_settings=TARGET_SETTINGS,
            retained_reports_loader=lambda: ((credential_url, malformed),),
        )

    message = str(caught.value)
    assert "retained snapshot report" in message
    assert "identity withheld" in message
    for fragment in _UNSAFE_IDENTITY_FRAGMENTS:
        assert fragment not in message


@pytest.mark.parametrize("credential_url", _UNSAFE_SOURCE_IDENTITIES)
def test_unsafe_lost_source_identity_is_withheld_from_warning_and_record(
    credential_url: str,
) -> None:
    """The lost-source warning and durable record withhold an unsafe identity."""
    history = _cross_database.CrossDatabaseHistory(
        history=(),
        cross_database=True,
        refresh=MagicMock(return_value=()),
        source_lost_database=credential_url,
    )

    window = _restore._source_lost_window(
        history,
        _restore._RestoredCapture(NOW, True),
    )
    warnings = _restore._collect_source_lost_restore_warnings(history, window)
    record = _restore._source_lost_restore_record(history, window, restored_at=NOW)

    assert "identity withheld" in warnings[0].message
    assert warnings[0].details["source_database"] == "identity withheld"
    acknowledgement = record["source_lost_acknowledgement"]
    assert acknowledgement["source_database"] == "identity withheld"
    rendered = json.dumps(
        [warnings[0].message, warnings[0].details, record],
        default=str,
    )
    for fragment in _UNSAFE_IDENTITY_FRAGMENTS:
        assert fragment not in rendered


@pytest.mark.parametrize("credential_url", _UNSAFE_SOURCE_IDENTITIES)
def test_unsafe_retained_capture_label_is_withheld_from_the_window(
    credential_url: str,
) -> None:
    """The lost-source window withholds an unsafe retained report label."""
    retained_at = NOW + timedelta(hours=1)
    history = _cross_database.CrossDatabaseHistory(
        history=(),
        cross_database=True,
        refresh=MagicMock(return_value=()),
        source_lost_database="source_db",
        newest_retained_capture=_cross_database.RetainedCapture(
            retained_at,
            credential_url,
        ),
    )

    window = _restore._source_lost_window(
        history,
        _restore._RestoredCapture(NOW, True),
    )
    warnings = _restore._collect_source_lost_restore_warnings(history, window)
    record = _restore._source_lost_restore_record(history, window, restored_at=NOW)

    assert window.started_at == retained_at
    assert "identity withheld" in warnings[0].message
    assert warnings[0].details["retained_report"] == "identity withheld"
    retained = record["source_lost_acknowledgement"]["newest_retained_capture"]
    assert retained["snapshot_id"] == "identity withheld"
    assert retained["captured_at"] == retained_at.isoformat()
    rendered = json.dumps(
        [warnings[0].message, warnings[0].details, record],
        default=str,
    )
    for fragment in _UNSAFE_IDENTITY_FRAGMENTS:
        assert fragment not in rendered


def test_unsafe_host_withholds_the_whole_recorded_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One unsafe component withholds the whole displayed identity."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    unsafe = {
        "engine": "django.db.backends.postgresql",
        "host": _UNSAFE_SOURCE_IDENTITIES[1],
        "port": "5432",
        "name": "source_db",
    }

    with pytest.raises(BackupRestoreBlocked) as caught:
        _cross_database.resolve_cross_database_history(
            artifact=_artifact(identity=unsafe, history=[]),
            target_settings=TARGET_SETTINGS,
        )

    message = str(caught.value)
    assert "identity withheld" in message
    assert "source_db" not in message
    for fragment in _UNSAFE_IDENTITY_FRAGMENTS:
        assert fragment not in message


def test_unsafe_host_withholds_the_name_after_a_lost_source_acknowledgement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A successful acknowledgement follows the same whole-identity rule."""
    monkeypatch.delenv(_cross_database.SOURCE_DB_URL_ENV_VAR, raising=False)
    unsafe = {
        "engine": "django.db.backends.postgresql",
        "host": _UNSAFE_SOURCE_IDENTITIES[1],
        "port": "5432",
        "name": "source_db",
    }

    history = _cross_database.resolve_cross_database_history(
        artifact=_artifact(identity=unsafe, history=[]),
        target_settings=TARGET_SETTINGS,
        source_lost_confirmation="source_db",
    )

    assert history.source_lost_database == "identity withheld"
    window = _restore._source_lost_window(
        history,
        _restore._RestoredCapture(NOW, True),
    )
    warnings = _restore._collect_source_lost_restore_warnings(history, window)
    record = _restore._source_lost_restore_record(history, window, restored_at=NOW)
    assert "source_db" not in warnings[0].message
    assert warnings[0].details["source_database"] == "identity withheld"
    assert (
        record["source_lost_acknowledgement"]["source_database"] == "identity withheld"
    )


def test_credential_assignment_is_not_a_plain_identity_token() -> None:
    """A standalone credential assignment is withheld, while ``pk=`` stays safe."""
    from quickscale_core.dr_engine import _safe_failures

    assert _safe_failures.safe_source_identity_text("password=s3cr3t") is None
    assert _safe_failures.safe_source_identity_text("source_db") == "source_db"
    assert _safe_failures.safe_report_label_value("pk=9") == "pk=9"
    assert (
        _safe_failures.safe_report_label("postgresql://u:p@h/d")
        == "(label identity withheld)"
    )


def test_unregistered_history_table_name_is_withheld_from_the_read_refusal() -> None:
    """A captured table name is not echoed into a classified read refusal."""
    cursor = MagicMock()
    cursor.execute.side_effect = psycopg2.errors.UndefinedTable("relation missing")

    with pytest.raises(BackupRestoreBlocked) as caught:
        _source_history._read_source_table(cursor, "rowan_account")

    message = str(caught.value)
    assert "an unverified purge-history table" in message
    assert "rowan_account" not in message


def test_unregistered_history_table_name_is_withheld_from_the_row_refusal() -> None:
    """An unregistered table name is not echoed into a malformed-row refusal."""
    with pytest.raises(BackupRestoreBlocked) as caught:
        _source_history._record_from_row("rowan_account", (1, 2))

    message = str(caught.value)
    assert "an unverified purge-history table" in message
    assert "rowan_account" not in message
