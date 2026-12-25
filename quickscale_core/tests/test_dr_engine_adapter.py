"""Tests for quickscale_core.dr_engine.adapter.

Covers:
* ``ADAPTER_FUNCTIONS`` registry and ``_register`` decorator.
* ``build_database_plan`` — metadata validation, success path.
* ``execute_database_restore`` — metadata validation.
* ``capture_snapshot`` — missing snapshot error, BackupError passthrough.
* ``restore_backup`` — artifact-not-found error.
* ``validate_artifact`` — artifact-not-found error.
* ``prune_backups`` — delegation to orchestration.
* ``sync_media`` — delegation to orchestration.
* ``clear_rollback_pin`` — delegation to orchestration.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from quickscale_core.dr_engine import _restore_boundary
from quickscale_core.dr_engine._connection import ResolvedBackupConnection
from quickscale_core.dr_engine.adapter import (
    ADAPTER_FUNCTIONS,
    _recorded_source_metadata_from_report,
    _register,
    build_database_plan,
    capture_snapshot,
    clear_rollback_pin,
    execute_database_restore,
    prune_backups,
    restore_backup,
    sync_media,
    validate_artifact,
)
from quickscale_core.dr_engine.primitives import BackupConfigurationError, BackupError
from quickscale_core.dr_engine.recovery import (
    BackupRestoreBlocked,
    RestoreResult,
    RestoreSourceResolutionMode,
    RestoreWarning,
)


def _catalog_artifact(**overrides: object) -> SimpleNamespace:
    """An admitted catalog artifact matching ``_SNAPSHOT_REPORT`` locators."""
    values: dict[str, object] = {
        "pk": 17,
        "filename": "snap-001.dump",
        "local_path": "/tmp/dumps/snap-001.dump",
        "checksum_sha256": "checksum-001",
        "status": "ready",
    }
    return SimpleNamespace(**(values | overrides))


class _AdmittedCM:
    """Reusable context manager yielding one admission pair."""

    def __init__(self, pair: tuple[object, object]) -> None:
        self._pair = pair

    def __enter__(self) -> tuple[object, object]:
        return self._pair

    def __exit__(self, *_args: object) -> None:
        return None


# ---------------------------------------------------------------------------
# Autouse fixture — mock orchestration to avoid Django/model import chains
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _mock_orch_and_backups() -> MagicMock:
    """Pre-populate sys.modules so lazy imports resolve cleanly.

    Adapter functions lazily import from
    ``quickscale_core.dr_engine.orchestration`` (which at module level
    used to import ``quickscale_modules_backups.models``, requiring Django).
    Orchestration no longer imports models at module level;
    adapter functions import ``get_backup_artifact`` from the Django-free
    ``quickscale_core.dr_engine.persistence``, so we mock persistence too.
    The routed restore adapter calls the defining admission module directly.
    """
    mock_orch = MagicMock()
    mock_orch.restore_admission.return_value = _AdmittedCM((None, _catalog_artifact()))
    mock_persistence = MagicMock()
    mock_backups = MagicMock()
    with (
        patch.object(
            _restore_boundary, "restore_admission", mock_orch.restore_admission
        ),
        patch.dict(
            "sys.modules",
            {
                "quickscale_core.dr_engine.orchestration": mock_orch,
                "quickscale_core.dr_engine.persistence": mock_persistence,
                "quickscale_modules_backups": MagicMock(),
                "quickscale_modules_backups.models": mock_backups,
            },
        ),
        patch(
            "quickscale_core.dr_engine._adapter_restore._target_snapshot_is_tombstoned",
            return_value=False,
        ),
        patch(
            "quickscale_core.dr_engine._adapter_restore._admitted_snapshot_status",
            return_value="ready",
        ),
    ):
        # Provide a real exception type for DoesNotExist so except
        # clauses that catch BackupArtifact.DoesNotExist work (legacy).
        mock_backups.BackupArtifact.DoesNotExist = type(
            "DoesNotExist", (Exception,), {}
        )
        yield (mock_orch, mock_persistence, mock_backups)


# ===================================================================
# Registry
# ===================================================================


def test_report_capture_start_is_forwarded_apart_from_the_row_time() -> None:
    """The saved report's dump capture start reaches the restore metadata."""
    metadata = _recorded_source_metadata_from_report(
        {
            "authoritative_dump": {
                "source_database_identity": {
                    "engine": "django.db.backends.postgresql",
                    "host": "production.example",
                    "port": "5432",
                    "name": "production_db",
                },
                "source_purge_history": [],
                "capture_started_at": "2026-11-18T10:00:00+00:00",
                "created_at": "2026-11-18T10:00:05+00:00",
            }
        }
    )

    assert metadata == {
        "source_database_identity": {
            "engine": "django.db.backends.postgresql",
            "host": "production.example",
            "port": "5432",
            "name": "production_db",
        },
        "source_purge_history": [],
        "created_at": "2026-11-18T10:00:00+00:00",
    }


def test_report_malformed_source_fields_refuse() -> None:
    """Present-but-malformed proof fields never degrade to legacy absent."""
    with pytest.raises(
        BackupRestoreBlocked, match="malformed source database identity"
    ):
        _recorded_source_metadata_from_report(
            {"authoritative_dump": {"source_database_identity": "production_db"}}
        )
    with pytest.raises(BackupRestoreBlocked, match="malformed captured purge history"):
        _recorded_source_metadata_from_report(
            {"authoritative_dump": {"source_purge_history": {"table": "x"}}}
        )
    with pytest.raises(BackupRestoreBlocked, match="malformed capture start"):
        _recorded_source_metadata_from_report(
            {"authoritative_dump": {"capture_started_at": 123}}
        )


def test_report_legacy_null_source_fields_stay_absent() -> None:
    """Explicit null proof fields are the legacy report shape, not malformed."""
    assert (
        _recorded_source_metadata_from_report(
            {
                "authoritative_dump": {
                    "source_database_identity": None,
                    "source_purge_history": None,
                    "capture_started_at": None,
                }
            }
        )
        is None
    )


class TestAdapterRegistry:
    """ADAPTER_FUNCTIONS dict and _register decorator."""

    _EXPECTED_KEYS = {
        "capture_snapshot",
        "fetch_snapshot_report",
        "record_verification",
        "set_rollback_pin",
        "build_database_plan",
        "execute_database_restore",
        "sync_media",
        "prune_backups",
        "validate_artifact",
        "clear_rollback_pin",
        "restore_backup",
    }

    def test_adapter_functions_is_dict(self) -> None:
        assert isinstance(ADAPTER_FUNCTIONS, dict)

    def test_registry_contains_all_expected_keys(self) -> None:
        assert self._EXPECTED_KEYS.issubset(ADAPTER_FUNCTIONS.keys()), (
            f"Missing: {self._EXPECTED_KEYS - set(ADAPTER_FUNCTIONS.keys())}"
        )

    def test_registry_values_are_callable(self) -> None:
        for name, fn in ADAPTER_FUNCTIONS.items():
            assert callable(fn), f"ADAPTER_FUNCTIONS[{name!r}] is not callable"

    def test_register_decorator_adds_to_dict(self) -> None:
        @_register
        def _test_fn() -> str:
            return "ok"

        assert _test_fn.__name__ in ADAPTER_FUNCTIONS
        assert ADAPTER_FUNCTIONS[_test_fn.__name__] is _test_fn

    def test_no_unexpected_registry_keys(self) -> None:
        """Fail fast if a new function is registered without updating this test.

        ``_test_fn`` is registered by ``test_register_decorator_adds_to_dict``
        and is cleaned up here to prevent test-order interference.
        """
        ADAPTER_FUNCTIONS.pop("_test_fn", None)
        unexpected = set(ADAPTER_FUNCTIONS.keys()) - self._EXPECTED_KEYS
        assert not unexpected, f"Unexpected registry entries: {unexpected}"


# ===================================================================
# build_database_plan
# ===================================================================


class TestBuildDatabasePlan:
    """build_database_plan — metadata validation and delegation."""

    @staticmethod
    def _valid_report() -> dict[str, object]:
        return {
            "snapshot_id": "snap-001",
            "authoritative_dump": {
                "local_path": "/tmp/dumps/snap-001.dump",
                "restore_scope": "full",
                "restore_scope_label": "Full database",
            },
            "confirmation_value": "snap-001",
            "full_backup": {
                "provenance": {
                    "authoritative_dump": {
                        "module_versions": {"quickscale_modules_backups": "0.89.0"},
                        "migration_hashes": {
                            "quickscale_modules_backups": {
                                "0001_initial.py": "hash-1",
                            },
                        },
                        "manifest_version": 1,
                        "project_migration_hashes": {
                            "properties": {"0001_initial.py": "project-hash"},
                        },
                    },
                    "release": {
                        "module_versions": {"quickscale_modules_backups": "0.89.0"}
                    },
                }
            },
        }

    @pytest.mark.parametrize(
        ("report", "desc"),
        [
            (
                {"snapshot_id": "s1", "confirmation_value": "s1"},
                "missing authoritative_dump",
            ),
            (
                {
                    "snapshot_id": "s1",
                    "authoritative_dump": {"local_path": ""},
                    "confirmation_value": "s1",
                },
                "empty local_path",
            ),
            (
                {"snapshot_id": "s1", "authoritative_dump": {"local_path": "/d/dump"}},
                "missing confirmation_value",
            ),
            (
                {
                    "snapshot_id": "s1",
                    "authoritative_dump": {"local_path": "/d/dump"},
                    "confirmation_value": "",
                },
                "empty confirmation_value",
            ),
        ],
    )
    def test_missing_or_empty_metadata_raises(
        self, report: dict[str, object], desc: str
    ) -> None:
        with pytest.raises(BackupError, match="missing its authoritative restore file"):
            build_database_plan(report)

    def test_success_carries_restore_warnings(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=False,
            dry_run=True,
            message="Plan ready",
            warnings=(
                RestoreWarning(
                    code="media_not_captured",
                    message="database only",
                ),
            ),
        )

        result = build_database_plan(self._valid_report())

        assert result["warnings"] == [
            {
                "code": "media_not_captured",
                "message": "database only",
                "details": None,
            }
        ]

    def test_success_delegates_to_restore_backup_source(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=False, dry_run=True, message="Plan ready"
        )

        result = build_database_plan(self._valid_report())

        assert result["status"] == "ready"
        assert result["message"] == "Plan ready"
        assert result["restore_file"] == "/tmp/dumps/snap-001.dump"
        assert result["confirmation_value"] == "snap-001"
        assert result["restore_scope"] == "full"
        assert result["restore_scope_label"] == "Full database"
        mock_orch.restore_backup_source.assert_called_once_with(
            file_path="/tmp/dumps/snap-001.dump",
            confirmation="snap-001",
            dry_run=True,
            recorded_migration_hashes={
                "quickscale_modules_backups": {"0001_initial.py": "hash-1"},
            },
            recorded_manifest_version=1,
            recorded_project_migration_hashes={
                "properties": {"0001_initial.py": "project-hash"},
            },
            recorded_source_metadata=None,
            recovery_point=None,
            allow_forward=True,
        )

    def test_report_forwards_the_source_capture_metadata(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        """A copy's report carries the dump's capture identity and history."""
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=False, dry_run=True, message="Plan ready"
        )
        report = self._valid_report()
        report["authoritative_dump"] = {
            **report["authoritative_dump"],
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": "production.example",
                "port": "5432",
                "name": "production_db",
            },
            "source_purge_history": [],
        }

        build_database_plan(report)

        assert mock_orch.restore_backup_source.call_args.kwargs[
            "recorded_source_metadata"
        ] == {
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": "production.example",
                "port": "5432",
                "name": "production_db",
            },
            "source_purge_history": [],
        }

    def test_report_without_recorded_hashes_passes_empty_mapping(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=False, dry_run=True, message="Plan ready"
        )

        report = self._valid_report()
        report.pop("full_backup")

        build_database_plan(report)

        assert (
            mock_orch.restore_backup_source.call_args.kwargs[
                "recorded_migration_hashes"
            ]
            == {}
        )
        assert (
            mock_orch.restore_backup_source.call_args.kwargs[
                "recorded_manifest_version"
            ]
            is None
        )
        assert (
            mock_orch.restore_backup_source.call_args.kwargs[
                "recorded_project_migration_hashes"
            ]
            is None
        )

    def test_report_without_project_identity_passes_none(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=False, dry_run=True, message="Plan ready"
        )

        report = self._valid_report()
        provenance = report["full_backup"]["provenance"]
        provenance["authoritative_dump"].pop("project_migration_hashes")

        build_database_plan(report)

        assert (
            mock_orch.restore_backup_source.call_args.kwargs[
                "recorded_project_migration_hashes"
            ]
            is None
        )

    def test_report_prefers_dump_hashes_over_recaptured_sidecar(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=False, dry_run=True, message="Plan ready"
        )

        report = self._valid_report()
        provenance = report["full_backup"]["provenance"]
        provenance["authoritative_dump"]["migration_hashes"] = {
            "quickscale_modules_backups": {"0001_initial.py": "hash-dump"}
        }
        provenance["release"]["module_versions"] = {"quickscale_modules_backups": "2.0"}

        build_database_plan(report)

        assert mock_orch.restore_backup_source.call_args.kwargs[
            "recorded_migration_hashes"
        ] == {"quickscale_modules_backups": {"0001_initial.py": "hash-dump"}}


# ===================================================================
# execute_database_restore
# ===================================================================


@pytest.mark.parametrize(
    ("tool_version", "fragment"),
    [
        (None, "could not be determined"),
        ("17.0", "found major version 17"),
    ],
)
def test_runtime_version_guard_uses_a_safe_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
    tool_version: str | None,
    fragment: str,
) -> None:
    """The normal restore version guard keeps its authored tooling guidance."""
    from quickscale_core.dr_engine import _metadata, _primitives

    monkeypatch.setattr(_metadata, "_get_database_server_version", lambda _: "18.3")
    monkeypatch.setattr(
        _primitives,
        "_get_postgresql_tool_version",
        lambda *_: tool_version,
    )

    with pytest.raises(BackupConfigurationError) as caught:
        _metadata._require_postgresql_18_contract(
            "django.db.backends.postgresql",
            "pg_restore",
            "restore",
        )

    message = str(caught.value)
    assert "PostgreSQL restore requires PostgreSQL 18 pg_restore tooling" in message
    assert fragment in message
    assert "postgresql-client-18" in message


def test_version_probe_withholds_child_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed version probe keeps the installation guidance, not child text."""
    from quickscale_core.dr_engine import _primitives as _primitives

    completed = subprocess.CompletedProcess(
        args=["pg_restore", "--version"],
        returncode=1,
        stdout="",
        stderr="sensitive provider diagnostic",
    )
    monkeypatch.setattr(
        _primitives.subprocess, "run", lambda *args, **kwargs: completed
    )

    with pytest.raises(BackupConfigurationError) as caught:
        _primitives._get_postgresql_tool_version("pg_restore")

    message = str(caught.value)
    assert "sensitive provider diagnostic" not in message
    assert "version probe exited nonzero" in message
    assert "postgresql-client-18" in message


class TestExecuteDatabaseRestore:
    """execute_database_restore — role-separated forward migration and checks."""

    _SNAPSHOT_REPORT = {
        "snapshot_id": "snap-001",
        "status": "ready",
        "authoritative_dump": {
            "artifact_id": 17,
            "filename": "snap-001.dump",
            "local_path": "/tmp/dumps/snap-001.dump",
            "checksum_sha256": "checksum-001",
        },
        "confirmation_value": "snap-001",
    }
    _PRIVILEGED_URL = "postgresql://backup:secret@db.example:5432/appdb"
    _TARGET = ResolvedBackupConnection(
        settings={
            "ENGINE": "django.db.backends.postgresql",
            "NAME": "appdb",
            "USER": "backup",
            "PASSWORD": "secret",
            "HOST": "db.example",
            "PORT": "5432",
        },
        url=_PRIVILEGED_URL,
        source="DATABASE_URL",
    )

    @staticmethod
    def _completed(
        returncode: int,
        stdout: str = "",
        stderr: str = "",
    ) -> object:
        return subprocess.CompletedProcess(
            args=["django"],
            returncode=returncode,
            stdout=stdout,
            stderr=stderr,
        )

    def _patch_target(self) -> Any:
        return patch(
            "quickscale_core.dr_engine.adapter._resolve_post_restore_target",
            return_value=self._TARGET,
        )

    def _execute(self) -> dict[str, object]:
        mock_orch = MagicMock()
        mock_orch.restore_admission.return_value = _AdmittedCM(
            (None, _catalog_artifact())
        )

        def fake_restore(*_args: Any, **kwargs: Any) -> RestoreResult:
            kwargs["guarded_connection_observer"](self._TARGET)
            kwargs["post_restore"]()
            return RestoreResult(executed=True, dry_run=False, message="done")

        mock_orch.restore_backup_source.side_effect = fake_restore
        with patch.dict(
            "sys.modules",
            {
                "quickscale_core.dr_engine.orchestration": mock_orch,
                "quickscale_core.dr_engine.persistence": MagicMock(),
                "quickscale_modules_backups": MagicMock(),
                "quickscale_modules_backups.models": MagicMock(),
            },
        ):
            return execute_database_restore(dict(self._SNAPSHOT_REPORT))

    def test_forward_migration_runs_inside_the_restore_call(self) -> None:
        """Migration precedes the restore's return; the check follows it."""
        order: list[str] = []
        mock_orch = MagicMock()
        mock_orch.restore_admission.return_value = _AdmittedCM(
            (None, _catalog_artifact())
        )

        def fake_restore(*_args: Any, **kwargs: Any) -> RestoreResult:
            order.append("restore")
            kwargs["guarded_connection_observer"](self._TARGET)
            kwargs["post_restore"]()
            order.append("restore-return")
            return RestoreResult(executed=True, dry_run=False, message="done")

        def fake_run(*_args: Any, **_kwargs: Any) -> object:
            order.append("migrate")
            return self._completed(0, stdout="migrated")

        def fake_check(*_args: Any, **_kwargs: Any) -> None:
            order.append("check")

        mock_orch.restore_backup_source.side_effect = fake_restore
        with (
            patch.dict(
                "sys.modules",
                {
                    "quickscale_core.dr_engine.orchestration": mock_orch,
                    "quickscale_core.dr_engine.persistence": MagicMock(),
                    "quickscale_modules_backups": MagicMock(),
                    "quickscale_modules_backups.models": MagicMock(),
                },
            ),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                side_effect=fake_run,
            ),
            patch("django.core.management.call_command", side_effect=fake_check),
        ):
            execute_database_restore(dict(self._SNAPSHOT_REPORT))

        assert order == ["restore", "migrate", "restore-return", "check"]

    @pytest.mark.parametrize(
        ("report", "desc"),
        [
            (
                {"snapshot_id": "s1", "confirmation_value": "s1"},
                "missing authoritative_dump",
            ),
            (
                {
                    "snapshot_id": "s1",
                    "authoritative_dump": {"local_path": ""},
                    "confirmation_value": "s1",
                },
                "empty local_path",
            ),
            (
                {"snapshot_id": "s1", "authoritative_dump": {"local_path": "/d/dump"}},
                "missing confirmation_value",
            ),
        ],
    )
    def test_missing_or_empty_metadata_raises(
        self, report: dict[str, object], desc: str
    ) -> None:
        with pytest.raises(BackupError, match="missing its authoritative restore file"):
            execute_database_restore(report)

    def test_execute_carries_restore_warnings(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=True,
            dry_run=False,
            message="done",
            warnings=(
                RestoreWarning(
                    code="media_not_captured",
                    message="database only",
                ),
            ),
        )

        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated"),
            ),
            patch("django.core.management.call_command"),
        ):
            result = execute_database_restore(dict(self._SNAPSHOT_REPORT))

        assert result["warnings"] == [
            {
                "code": "media_not_captured",
                "message": "database only",
                "details": None,
            }
        ]

    def test_execute_forwards_the_source_capture_metadata(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        """The destructive report restore carries the same capture metadata."""
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=True, dry_run=False, message="done"
        )
        report = dict(self._SNAPSHOT_REPORT)
        report["authoritative_dump"] = {
            **report["authoritative_dump"],
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": "production.example",
                "port": "5432",
                "name": "production_db",
            },
            "source_purge_history": [],
        }

        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated"),
            ),
            patch("django.core.management.call_command"),
        ):
            execute_database_restore(report)

        assert mock_orch.restore_backup_source.call_args.kwargs[
            "recorded_source_metadata"
        ] == {
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": "production.example",
                "port": "5432",
                "name": "production_db",
            },
            "source_purge_history": [],
        }

    def test_execute_forwards_the_source_lost_acknowledgement(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=True, dry_run=False, message="done"
        )

        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated"),
            ),
            patch("django.core.management.call_command"),
        ):
            execute_database_restore(
                dict(self._SNAPSHOT_REPORT),
                source_lost_confirmation="source_db",
            )

        assert (
            mock_orch.restore_backup_source.call_args.kwargs["source_lost_confirmation"]
            == "source_db"
        )
        assert (
            mock_orch.restore_admission.call_args.kwargs["source_lost_confirmation"]
            == "source_db"
        )

    def test_catalog_snapshot_tombstone_refuses_before_restore_source(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_admission.side_effect = BackupRestoreBlocked(
            "Restore blocked because snapshot 'snap-001' has been deleted or pruned."
        )

        with pytest.raises(BackupRestoreBlocked, match="has been deleted or pruned"):
            execute_database_restore(dict(self._SNAPSHOT_REPORT))

        mock_orch.restore_backup_source.assert_not_called()

    def test_catalog_snapshot_absent_uses_saved_report_restore(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        from quickscale_core.dr_engine.primitives import BackupLookupError

        mock_orch, _, _ = _mock_orch_and_backups
        from contextlib import nullcontext

        mock_orch.restore_admission.side_effect = [
            BackupLookupError("Backup snapshot not found: snap-001"),
            nullcontext((None, None)),
        ]
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=True, dry_run=False, message="done"
        )

        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated"),
            ),
            patch("django.core.management.call_command"),
        ):
            result = execute_database_restore(dict(self._SNAPSHOT_REPORT))

        assert result["status"] == "completed"
        mock_orch.restore_backup_source.assert_called_once()
        saved_kwargs = mock_orch.restore_backup_source.call_args.kwargs
        assert saved_kwargs["file_path"] == "/tmp/dumps/snap-001.dump"
        assert "artifact" not in saved_kwargs
        fallback_admission_kwargs = mock_orch.restore_admission.call_args_list[1].kwargs
        assert fallback_admission_kwargs["owner_snapshot_id"] == "snap-001"

    def test_pending_snapshot_without_dump_refuses_before_restore_source(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        from quickscale_core.dr_engine._restore import _SnapshotDumpNotLinkedError

        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_admission.side_effect = _SnapshotDumpNotLinkedError(
            "Restore blocked because the requested snapshot does not "
            "have an authoritative database dump artifact."
        )

        with pytest.raises(
            BackupRestoreBlocked, match="authoritative database dump artifact"
        ):
            execute_database_restore(dict(self._SNAPSHOT_REPORT))

        mock_orch.restore_backup_source.assert_not_called()
        assert mock_orch.restore_admission.call_count == 1

    def test_catalog_mode_invokes_engine_with_admitted_artifact(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        artifact = _catalog_artifact()
        mock_orch.restore_admission.return_value = _AdmittedCM((None, artifact))
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=True, dry_run=False, message="done"
        )

        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated"),
            ),
            patch("django.core.management.call_command"),
        ):
            result = execute_database_restore(dict(self._SNAPSHOT_REPORT))

        assert result["status"] == "completed"
        kwargs = mock_orch.restore_backup_source.call_args.kwargs
        assert kwargs["artifact"] is artifact
        assert "file_path" not in kwargs

    @pytest.mark.parametrize(
        ("overrides", "field"),
        [
            ({"pk": 99}, "artifact_id"),
            ({"filename": "other.dump"}, "filename"),
            ({"checksum_sha256": "other-checksum"}, "checksum_sha256"),
            ({"local_path": "/tmp/dumps/other.dump"}, "local_path"),
        ],
    )
    def test_mismatched_catalog_artifact_refuses_before_restore_source(
        self,
        _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock],
        overrides: dict[str, object],
        field: str,
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_admission.return_value = _AdmittedCM(
            (None, _catalog_artifact(**overrides))
        )

        with pytest.raises(BackupRestoreBlocked, match=f"dump {field} does not match"):
            execute_database_restore(dict(self._SNAPSHOT_REPORT))

        mock_orch.restore_backup_source.assert_not_called()

    def test_missing_catalog_artifact_refuses_before_restore_source(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_admission.return_value = _AdmittedCM((None, None))

        with pytest.raises(BackupRestoreBlocked, match="has no catalog artifact"):
            execute_database_restore(dict(self._SNAPSHOT_REPORT))

        mock_orch.restore_backup_source.assert_not_called()

    def test_pending_snapshot_with_linked_ready_artifact_refuses_before_restore(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        """A ready report cannot override a snapshot the catalog rewound."""
        mock_orch, _, _ = _mock_orch_and_backups

        with (
            patch(
                "quickscale_core.dr_engine._adapter_restore._admitted_snapshot_status",
                return_value="pending",
            ),
            pytest.raises(BackupRestoreBlocked, match="catalog snapshot is not ready"),
        ):
            execute_database_restore(dict(self._SNAPSHOT_REPORT))

        mock_orch.restore_backup_source.assert_not_called()

    def test_fresh_unlinked_snapshot_report_surfaces_reconciliation_refusal(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        """The fresh no-dump report shape names the unlinked catalog state."""
        from quickscale_core.dr_engine._restore import _SnapshotDumpNotLinkedError

        mock_orch, _, _ = _mock_orch_and_backups
        report = {
            "snapshot_id": "snap-001",
            "status": "pending",
            "authoritative_dump": None,
            "confirmation_value": "",
        }

        with (
            patch(
                "quickscale_core.dr_engine._restore._resolve_authoritative_snapshot_dump",
                side_effect=_SnapshotDumpNotLinkedError(
                    "Restore blocked because the requested snapshot does not "
                    "have an authoritative database dump artifact. The "
                    "snapshot row is present in this catalog, so the "
                    "saved-report route does not apply: reconcile with "
                    "`quickscale_orgs_reconcile_restore` before retrying."
                ),
            ),
            pytest.raises(
                BackupRestoreBlocked,
                match="saved-report route does not apply.*reconcile",
            ),
        ):
            execute_database_restore(report)

        mock_orch.restore_backup_source.assert_not_called()
        mock_orch.restore_admission.assert_not_called()

    @pytest.mark.parametrize("status", ["pending", "failed", "restoring"])
    def test_not_ready_catalog_artifact_refuses_before_restore_source(
        self,
        _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock],
        status: str,
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_admission.return_value = _AdmittedCM(
            (None, _catalog_artifact(status=status))
        )

        with pytest.raises(BackupRestoreBlocked, match="not ready to restore"):
            execute_database_restore(dict(self._SNAPSHOT_REPORT))

        mock_orch.restore_backup_source.assert_not_called()

    def test_outer_admission_release_failure_keeps_completed_warning(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        from quickscale_core.dr_engine._lock import BackupLockReleaseError

        mock_orch, _, _ = _mock_orch_and_backups

        class _ReleaseFailCM:
            def __enter__(self) -> tuple[None, SimpleNamespace]:
                return None, _catalog_artifact()

            def __exit__(self, *_args: object) -> None:
                raise BackupLockReleaseError("release failed")

        mock_orch.restore_admission.return_value = _ReleaseFailCM()

        def fake_restore(*_args: Any, **kwargs: Any) -> RestoreResult:
            kwargs["guarded_connection_observer"](self._TARGET)
            kwargs["post_restore"]()
            return RestoreResult(executed=True, dry_run=False, message="done")

        mock_orch.restore_backup_source.side_effect = fake_restore
        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated"),
            ),
            patch("django.core.management.call_command"),
        ):
            result = execute_database_restore(dict(self._SNAPSHOT_REPORT))

        assert result["status"] == "completed"
        assert [w["code"] for w in result["warnings"]] == [
            "lifecycle_lock_release_failed"
        ]
        assert "Do not re-run the restore." in result["warnings"][0]["message"]

    def test_saved_report_admission_release_failure_keeps_completed_warning(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        from quickscale_core.dr_engine._lock import BackupLockReleaseError
        from quickscale_core.dr_engine.primitives import BackupLookupError

        mock_orch, _, _ = _mock_orch_and_backups

        class _ReleaseFailCM:
            def __enter__(self) -> tuple[None, None]:
                return None, None

            def __exit__(self, *_args: object) -> None:
                raise BackupLockReleaseError("release failed")

        mock_orch.restore_admission.side_effect = [
            BackupLookupError("Backup snapshot not found: snap-001"),
            _ReleaseFailCM(),
        ]

        def fake_restore(*_args: Any, **kwargs: Any) -> RestoreResult:
            kwargs["guarded_connection_observer"](self._TARGET)
            kwargs["post_restore"]()
            return RestoreResult(executed=True, dry_run=False, message="done")

        mock_orch.restore_backup_source.side_effect = fake_restore
        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated"),
            ),
            patch("django.core.management.call_command") as call_command,
        ):
            result = execute_database_restore(dict(self._SNAPSHOT_REPORT))

        assert result["status"] == "completed"
        assert [w["code"] for w in result["warnings"]] == [
            "lifecycle_lock_release_failed"
        ]
        assert "Do not re-run the restore." in result["warnings"][0]["message"]
        assert call_command.call_args.args[0] == "check"

    def test_saved_report_release_and_check_failures_keep_completed_result(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        from quickscale_core.dr_engine._lock import BackupLockReleaseError
        from quickscale_core.dr_engine.primitives import BackupLookupError

        mock_orch, _, _ = _mock_orch_and_backups

        class _ReleaseFailCM:
            def __enter__(self) -> tuple[None, None]:
                return None, None

            def __exit__(self, *_args: object) -> None:
                raise BackupLockReleaseError("release failed")

        mock_orch.restore_admission.side_effect = [
            BackupLookupError("Backup snapshot not found: snap-001"),
            _ReleaseFailCM(),
        ]

        def fake_restore(*_args: Any, **kwargs: Any) -> RestoreResult:
            kwargs["guarded_connection_observer"](self._TARGET)
            kwargs["post_restore"]()
            return RestoreResult(executed=True, dry_run=False, message="done")

        mock_orch.restore_backup_source.side_effect = fake_restore
        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated"),
            ),
            patch(
                "django.core.management.call_command",
                side_effect=RuntimeError("system check exploded"),
            ),
        ):
            result = execute_database_restore(dict(self._SNAPSHOT_REPORT))

        assert result["status"] == "completed"
        assert [w["code"] for w in result["warnings"]] == [
            "lifecycle_lock_release_failed",
            "post_restore_check_failed",
        ]
        assert "Do not re-run the restore." in result["warnings"][0]["message"]
        assert "Do not re-run the restore." in result["warnings"][1]["message"]
        assert "system check failed" in result["warnings"][1]["message"]
        assert result["check_message"] == (
            "Post-restore system check failed; see warnings."
        )

    def test_execute_migrates_in_a_privileged_child_bound_to_the_restore_target(
        self,
    ) -> None:
        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(
                    0,
                    stdout="Migrations applied",
                ),
            ) as run,
            patch("django.core.management.call_command") as call_command,
        ):
            result = self._execute()

        command = run.call_args.args[0]
        assert command[0] == sys.executable
        assert command[-3:] == ["migrate", "--noinput", "--skip-checks"]
        environment = run.call_args.kwargs["env"]
        assert environment["QS_PRIVILEGED_COMMAND"] == "migrate"
        assert environment["QS_RUNTIME_DB_URL"] == ""
        assert environment["DATABASE_URL"] == self._PRIVILEGED_URL
        call_command.assert_called_once()
        assert call_command.call_args.args[0] == "check"
        assert result["migrate_message"] == "Post-restore forward migration completed."

    def test_successful_migration_does_not_return_child_streams(self) -> None:
        """A successful migration reports an authored summary, not its streams."""
        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(
                    0,
                    stdout="restored username rowan",
                    stderr="restored username rowan",
                ),
            ),
            patch("django.core.management.call_command"),
        ):
            result = self._execute()

        assert result["migrate_message"] == "Post-restore forward migration completed."
        assert "rowan" not in json.dumps(result, default=str)

    def test_child_migration_failure_preserves_target_identity_and_output(self) -> None:
        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(
                    1,
                    stdout="migration stdout detail",
                    stderr="permission denied for schema public",
                ),
            ),
            patch("django.core.management.call_command") as call_command,
            pytest.raises(BackupError) as exc_info,
        ):
            self._execute()

        message = str(exc_info.value)
        assert "Post-restore forward migration failed" in message
        assert "db.example:5432/appdb" in message
        assert "raw diagnostics are withheld" in message
        assert "permission denied for schema public" not in message
        assert "migration stdout detail" not in message
        assert "secret" not in message
        call_command.assert_not_called()

    def test_check_failure_withholds_an_unexpected_exception_and_output(self) -> None:
        def _failing_check(*args: object, **kwargs: object) -> None:
            stdout = kwargs.get("stdout")
            if stdout is not None:
                stdout.write("system check output detail")  # type: ignore[attr-defined]
            raise RuntimeError("system check exploded")

        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated"),
            ),
            patch("django.core.management.call_command", side_effect=_failing_check),
        ):
            result = self._execute()

        assert result["status"] == "completed"
        assert [w["code"] for w in result["warnings"]] == ["post_restore_check_failed"]
        message = result["warnings"][0]["message"]
        assert "Post-restore system check failed" in message
        assert "db.example:5432/appdb" in message
        assert "run the documented read-only checks" in message
        assert "Do not re-run the restore." in message
        assert "Keep deployment blocked" in message
        assert "fix the failing" in message
        assert "post-finalization" in message
        serialized = json.dumps(result, default=str)
        assert "system check output detail" not in serialized
        assert "system check exploded" not in serialized
        assert "secret" not in serialized

    def test_relink_failure_keeps_completed_result_with_warning(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        """A failed checked relink after replacement is do-not-rerun evidence.

        The typed relink error carries the executed result; the adapter
        reports it completed with a ``restore_relink_failed`` warning so
        routed resume skips the replacement instead of repeating it, and
        the system check still runs.
        """
        from quickscale_core.dr_engine._restore import _RestoreRelinkFailedError

        mock_orch, _, _ = _mock_orch_and_backups

        def fake_restore(*_args: Any, **kwargs: Any) -> RestoreResult:
            kwargs["guarded_connection_observer"](self._TARGET)
            kwargs["post_restore"]()
            raise _RestoreRelinkFailedError(
                "The database restore completed and the database was "
                "replaced, but the checked artifact relink after the "
                "catalog rewind could not be proved. Keep deployment "
                "blocked and reconcile by hand. Do not re-run the restore.",
                result=RestoreResult(executed=True, dry_run=False, message="done"),
            )

        mock_orch.restore_backup_source.side_effect = fake_restore
        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated"),
            ),
            patch("django.core.management.call_command") as call_command,
        ):
            result = execute_database_restore(dict(self._SNAPSHOT_REPORT))

        assert result["status"] == "completed"
        assert result["restore_message"] == "done"
        assert [w["code"] for w in result["warnings"]] == ["restore_relink_failed"]
        message = result["warnings"][0]["message"]
        assert "checked artifact relink" in message
        assert "reconcile" in message
        assert "Do not re-run the restore." in message
        call_command.assert_called_once()
        assert call_command.call_args.args[0] == "check"

    def test_post_replacement_failure_keeps_completed_result_with_warning(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        """A typed post-replacement failure is do-not-rerun evidence.

        The classification comes from the typed core error, not the
        diagnostic text; the warning carries only the safe detail.
        The restore did not finalize (the replay marker stays set), so
        the finalized-only system check does not run and cannot emit
        post-finalization guidance for an unfinished restore.
        """
        from quickscale_core.dr_engine._restore import _RestorePostReplacementError

        mock_orch, _, _ = _mock_orch_and_backups

        def fake_restore(*_args: Any, **kwargs: Any) -> RestoreResult:
            kwargs["guarded_connection_observer"](self._TARGET)
            kwargs["post_restore"]()
            try:
                raise RuntimeError("sentinel row detail secret@example.com")
            except RuntimeError as cause:
                raise _RestorePostReplacementError(
                    "Post-restore forward migration failed for target "
                    "db.example:5432/appdb (exit 1); "
                    "raw diagnostics are withheld.",
                    result=RestoreResult(executed=True, dry_run=False, message="done"),
                ) from cause

        mock_orch.restore_backup_source.side_effect = fake_restore
        with (
            self._patch_target(),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated"),
            ),
            patch("django.core.management.call_command") as call_command,
        ):
            result = execute_database_restore(dict(self._SNAPSHOT_REPORT))

        assert result["status"] == "completed"
        assert [w["code"] for w in result["warnings"]] == [
            "restore_post_replacement_failed"
        ]
        message = result["warnings"][0]["message"]
        assert "Post-restore forward migration failed" in message
        assert "db.example:5432/appdb" in message
        assert "Do not re-run the restore." in message
        assert "sentinel" not in json.dumps(result, default=str)
        assert "secret@example.com" not in json.dumps(result, default=str)
        call_command.assert_not_called()
        assert "did not finalize" in result["check_message"]

    def test_post_restore_target_reuses_the_restore_guarded_connection(self) -> None:
        mock_orch = MagicMock()
        mock_orch.restore_admission.return_value = _AdmittedCM(
            (None, _catalog_artifact())
        )

        def fake_restore(*_args: Any, **kwargs: Any) -> RestoreResult:
            kwargs["guarded_connection_observer"](self._TARGET)
            kwargs["post_restore"]()
            return RestoreResult(executed=True, dry_run=False, message="done")

        mock_orch.restore_backup_source.side_effect = fake_restore
        with patch.dict(
            "sys.modules",
            {
                "quickscale_core.dr_engine.orchestration": mock_orch,
                "quickscale_core.dr_engine.persistence": MagicMock(),
                "quickscale_modules_backups": MagicMock(),
                "quickscale_modules_backups.models": MagicMock(),
            },
        ):
            with (
                patch(
                    "quickscale_core.dr_engine.adapter.subprocess.run",
                    return_value=self._completed(0, stdout="migrated"),
                ) as run,
                patch("django.core.management.call_command"),
            ):
                execute_database_restore(dict(self._SNAPSHOT_REPORT))

        environment = run.call_args.kwargs["env"]
        assert environment["DATABASE_URL"] == self._PRIVILEGED_URL

    def test_post_restore_target_refuses_without_the_restore_connection(self) -> None:
        mock_orch = MagicMock()
        mock_orch.restore_admission.return_value = _AdmittedCM(
            (None, _catalog_artifact())
        )
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=True,
            dry_run=False,
            message="done",
        )
        with (
            patch.dict(
                "sys.modules",
                {
                    "quickscale_core.dr_engine.orchestration": mock_orch,
                    "quickscale_core.dr_engine.persistence": MagicMock(),
                    "quickscale_modules_backups": MagicMock(),
                    "quickscale_modules_backups.models": MagicMock(),
                },
            ),
            pytest.raises(BackupError, match="guarded connection"),
        ):
            execute_database_restore(dict(self._SNAPSHOT_REPORT))

    def test_no_privileged_url_launches_a_fresh_child_with_inherited_settings(
        self,
    ) -> None:
        default_target = ResolvedBackupConnection(
            settings={
                "ENGINE": "django.db.backends.postgresql",
                "NAME": "appdb",
                "USER": "postgres",
                "PASSWORD": "",
                "HOST": "db.example",
                "PORT": "5432",
            },
            url=None,
            source="default",
        )
        with (
            patch(
                "quickscale_core.dr_engine.adapter._resolve_post_restore_target",
                return_value=default_target,
            ),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=self._completed(0, stdout="migrated in child"),
            ) as run,
            patch("django.core.management.call_command") as call_command,
            patch.dict("os.environ", {"PATH": os.environ.get("PATH", "")}, clear=True),
        ):
            result = self._execute()

        run.assert_called_once()
        command = run.call_args.args[0]
        assert command[0] == sys.executable
        assert command[-3:] == ["migrate", "--noinput", "--skip-checks"]
        environment = run.call_args.kwargs["env"]
        assert "DATABASE_URL" not in environment
        assert "QS_PRIVILEGED_COMMAND" not in environment
        call_command.assert_called_once()
        assert call_command.call_args.args[0] == "check"
        assert result["migrate_message"] == "Post-restore forward migration completed."


# ===================================================================
# capture_snapshot
# ===================================================================


class TestCaptureSnapshot:
    """capture_snapshot — outcomes and error paths."""

    @staticmethod
    def _database_completeness(
        *, local_available: bool = True, remote_available: bool = False
    ) -> dict[str, object]:
        return {
            "status": "ready",
            "local_available": local_available,
            "remote_available": remote_available,
        }

    def test_reports_full_capture_outcome_for_a_complete_snapshot(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        snapshot = SimpleNamespace(status="ready")
        mock_orch.create_backup.return_value = SimpleNamespace(
            authoritative_snapshot=snapshot
        )
        mock_orch.build_backup_snapshot_report.return_value = {
            "status": "ready",
            "full_backup": {
                "status": "complete",
                "completeness": {"database": self._database_completeness()},
            },
            "authoritative_dump": {
                "status": "ready",
                "filename": "db.dump",
                "local_path": "/tmp/db.dump",
            },
        }

        result = capture_snapshot(trigger="scheduled")

        assert result["capture_outcome"] == "full"
        assert result["capture_failure"] == ""
        mock_orch.build_backup_snapshot_report.assert_called_once_with(snapshot)
        mock_orch.create_backup.assert_called_once_with(
            trigger="scheduled", resume_snapshot_id=None
        )

    def test_reports_dump_only_capture_outcome_when_full_snapshot_fails(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        snapshot = SimpleNamespace(status="failed")
        mock_orch.create_backup.return_value = SimpleNamespace(
            authoritative_snapshot=snapshot
        )
        mock_orch.build_backup_snapshot_report.return_value = {
            "status": "failed",
            "failure_note": "raw storage provider sentinel detail",
            "full_backup": {
                "status": "incomplete",
                "completeness": {"database": self._database_completeness()},
            },
            "sidecar_summary": {
                "media-sync-manifest.json": {"status": "failed"},
                "release-metadata.json": {"status": "ready"},
            },
            "authoritative_dump": {
                "status": "ready",
                "filename": "db.dump",
                "local_path": "/tmp/db.dump",
            },
        }

        result = capture_snapshot(trigger="scheduled")

        assert result["capture_outcome"] == "dump-only"
        assert result["status"] == "failed"
        assert "media-sync-manifest.json failed" in result["capture_failure"]
        assert "raw storage provider sentinel detail" not in result["capture_failure"]
        assert "raw diagnostics are withheld" in result["capture_failure"]

    def test_reports_failed_capture_outcome_when_dump_bytes_are_gone(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        snapshot = SimpleNamespace(status="failed")
        mock_orch.create_backup.return_value = SimpleNamespace(
            authoritative_snapshot=snapshot
        )
        mock_orch.build_backup_snapshot_report.return_value = {
            "status": "failed",
            "full_backup": {
                "status": "incomplete",
                "completeness": {
                    "database": self._database_completeness(
                        local_available=False, remote_available=False
                    )
                },
            },
            "authoritative_dump": {
                "status": "ready",
                "filename": "db.dump",
                "local_path": "/tmp/db.dump",
            },
        }

        result = capture_snapshot(trigger="scheduled")

        assert result["capture_outcome"] == "failed"

    def test_reports_failed_outcome_when_dump_validation_rejects_local_copy(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        from quickscale_core.dr_engine._capture_outcome import (
            _attach_capture_snapshot,
            _mark_capture_dump_unusable,
        )

        mock_orch, _, _ = _mock_orch_and_backups
        snapshot = SimpleNamespace(status="ready")
        error = _mark_capture_dump_unusable(
            _attach_capture_snapshot(BackupError("checksum mismatch"), snapshot)
        )
        mock_orch.create_backup.side_effect = error
        mock_orch.build_backup_snapshot_report.return_value = {
            "status": "ready",
            "full_backup": {
                "status": "complete",
                "completeness": {"database": self._database_completeness()},
            },
            "authoritative_dump": {
                "status": "ready",
                "filename": "db.dump",
                "local_path": "/tmp/db.dump",
            },
        }

        result = capture_snapshot(trigger="scheduled")

        assert result["capture_outcome"] == "failed"
        assert "captured database dump failed validation" in result["capture_failure"]

    def test_exception_carried_ready_report_is_not_presented_as_committed(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        from quickscale_core.dr_engine._capture_outcome import _attach_capture_snapshot

        mock_orch, _, _ = _mock_orch_and_backups
        snapshot = SimpleNamespace(status="ready")
        mock_orch.create_backup.side_effect = _attach_capture_snapshot(
            BackupError("catalog write failed"), snapshot
        )
        mock_orch.build_backup_snapshot_report.return_value = {
            "status": "ready",
            "full_backup": {
                "status": "complete",
                "completeness": {
                    "status": "complete",
                    "database": self._database_completeness(),
                    "issues": [],
                },
            },
            "authoritative_dump": {
                "status": "ready",
                "filename": "db.dump",
                "local_path": "/tmp/db.dump",
            },
        }

        result = capture_snapshot(trigger="scheduled")

        assert result["capture_outcome"] == "dump-only"
        assert result["status"] == "failed"
        assert result["full_backup"]["status"] == "incomplete"
        assert result["full_backup"]["completeness"]["status"] == "incomplete"
        assert result["authoritative_dump"]["filename"] == "db.dump"
        assert "raw diagnostics are withheld" in result["capture_failure"]

    def test_committed_ready_capture_keeps_ready_state_with_safe_failure_stage(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        from quickscale_core.dr_engine._capture_outcome import _attach_capture_snapshot

        mock_orch, _, _ = _mock_orch_and_backups
        snapshot = SimpleNamespace(status="ready", _capture_ready_committed=True)
        error = BackupError("post-ready metadata write failed")
        error._capture_state_failure = True  # type: ignore[attr-defined]
        mock_orch.create_backup.side_effect = _attach_capture_snapshot(
            error,
            snapshot,
        )
        mock_orch.build_backup_snapshot_report.return_value = {
            "status": "ready",
            "full_backup": {
                "status": "complete",
                "completeness": {
                    "status": "complete",
                    "database": self._database_completeness(),
                    "issues": [],
                },
            },
            "authoritative_dump": {
                "status": "ready",
                "filename": "db.dump",
                "local_path": "/tmp/db.dump",
            },
        }

        result = capture_snapshot(trigger="scheduled")

        assert result["capture_outcome"] == "full"
        assert result["status"] == "ready"
        assert result["full_backup"]["status"] == "complete"
        assert "snapshot capture state persistence failed" in result["capture_failure"]
        assert "raw diagnostics are withheld" in result["capture_failure"]
        assert "post-ready metadata write failed" not in result["capture_failure"]

    def test_keeps_classified_stage_diagnostic_in_capture_report(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        from quickscale_core.dr_engine._capture_outcome import _attach_capture_snapshot
        from quickscale_core.dr_engine.primitives import BackupStageError

        mock_orch, _, _ = _mock_orch_and_backups
        snapshot = SimpleNamespace(status="failed")
        stage_message = (
            "Command failed: pg_dump (exit 1); raw diagnostics are withheld."
        )
        mock_orch.create_backup.side_effect = _attach_capture_snapshot(
            BackupStageError(stage_message), snapshot
        )
        mock_orch.build_backup_snapshot_report.return_value = {
            "status": "failed",
            "full_backup": {
                "status": "incomplete",
                "completeness": {
                    "database": self._database_completeness(
                        local_available=False, remote_available=False
                    )
                },
            },
            "authoritative_dump": None,
        }

        result = capture_snapshot(trigger="scheduled")

        assert result["capture_outcome"] == "failed"
        assert result["capture_failure"] == stage_message

    def test_sanitizes_raw_diagnostics_from_capture_payload(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        snapshot = SimpleNamespace(status="failed")
        mock_orch.create_backup.return_value = SimpleNamespace(
            authoritative_snapshot=snapshot
        )
        mock_orch.build_backup_snapshot_report.return_value = {
            "status": "failed",
            "failure_note": "raw failure note sentinel",
            "full_backup": {
                "status": "incomplete",
                "completeness": {
                    "status": "incomplete",
                    "database": self._database_completeness(),
                    "issues": ["raw completeness filename.png sentinel"],
                },
                "provenance": {
                    "status": "inconsistent",
                    "issues": ["raw provenance exception sentinel"],
                },
            },
            "children": {
                "database": {"status": "ready", "error": "raw nested sentinel"},
                "sidecars": {
                    "media-sync-manifest.json": {
                        "status": "failed",
                        "error": "raw sidecar sentinel",
                    }
                },
            },
            "sidecar_summary": {"media-sync-manifest.json": {"status": "failed"}},
            "authoritative_dump": {
                "status": "ready",
                "filename": "db.dump",
                "local_path": "/tmp/db.dump",
            },
        }

        result = capture_snapshot(trigger="scheduled")

        assert result["failure_note"] == result["capture_failure"]
        assert (
            result["children"]["database"]["error"] == "raw diagnostics are withheld."
        )
        assert (
            result["children"]["sidecars"]["media-sync-manifest.json"]["error"]
            == "raw diagnostics are withheld."
        )
        assert result["full_backup"]["completeness"]["issues"] == [
            "raw diagnostics are withheld (1 issue(s))"
        ]
        assert result["full_backup"]["provenance"]["issues"] == [
            "raw diagnostics are withheld (1 issue(s))"
        ]
        assert result["full_backup"]["completeness"]["status"] == "incomplete"
        assert result["full_backup"]["provenance"]["status"] == "inconsistent"
        serialized = json.dumps(result)
        assert "raw failure note sentinel" not in serialized
        assert "raw nested sentinel" not in serialized
        assert "raw sidecar sentinel" not in serialized
        assert "raw completeness filename.png sentinel" not in serialized
        assert "raw provenance exception sentinel" not in serialized

    def test_reports_failed_capture_outcome_without_a_readable_dump(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        snapshot = SimpleNamespace(status="failed")
        mock_orch.create_backup.return_value = SimpleNamespace(
            authoritative_snapshot=snapshot
        )
        mock_orch.build_backup_snapshot_report.return_value = {
            "status": "failed",
            "full_backup": {
                "status": "incomplete",
                "completeness": {
                    "database": self._database_completeness(
                        local_available=False, remote_available=False
                    )
                },
            },
            "authoritative_dump": None,
        }

        result = capture_snapshot(trigger="scheduled")

        assert result["capture_outcome"] == "failed"
        assert (
            "before a readable database dump was retained" in result["capture_failure"]
        )
        assert "raw diagnostics are withheld" in result["capture_failure"]

    def test_returns_report_when_create_backup_raises_with_attached_snapshot(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        from quickscale_core.dr_engine._capture_outcome import _attach_capture_snapshot

        mock_orch, _, _ = _mock_orch_and_backups
        snapshot = SimpleNamespace(status="failed")
        mock_orch.create_backup.side_effect = _attach_capture_snapshot(
            BackupError("pg_dump exploded"), snapshot
        )
        mock_orch.build_backup_snapshot_report.return_value = {
            "status": "failed",
            "full_backup": {
                "status": "incomplete",
                "completeness": {
                    "database": self._database_completeness(
                        local_available=False, remote_available=False
                    )
                },
            },
            "authoritative_dump": None,
        }

        result = capture_snapshot(trigger="scheduled")

        assert result["capture_outcome"] == "failed"
        mock_orch.build_backup_snapshot_report.assert_called_once_with(snapshot)

    def test_returns_dump_only_report_when_remote_upload_failure_keeps_dump(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        from quickscale_core.dr_engine._capture_outcome import _attach_capture_snapshot

        mock_orch, _, _ = _mock_orch_and_backups
        snapshot = SimpleNamespace(status="failed")
        mock_orch.create_backup.side_effect = _attach_capture_snapshot(
            BackupError("Private remote upload failed"), snapshot
        )
        mock_orch.build_backup_snapshot_report.return_value = {
            "status": "failed",
            "failure_note": "raw upload provider detail",
            "full_backup": {
                "status": "incomplete",
                "completeness": {
                    "database": {
                        "status": "failed",
                        "local_available": True,
                        "remote_available": False,
                    }
                },
            },
            "authoritative_dump": {
                "status": "failed",
                "filename": "db.dump",
                "local_path": "/tmp/db.dump",
            },
        }

        result = capture_snapshot(trigger="scheduled")

        assert result["capture_outcome"] == "dump-only"
        assert "database dump upload failed" in result["capture_failure"]
        assert "raw upload provider detail" not in result["capture_failure"]

    def test_missing_authoritative_snapshot_raises(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.create_backup.return_value = MagicMock(authoritative_snapshot=None)

        with pytest.raises(BackupError, match="missing its stored snapshot record"):
            capture_snapshot(trigger="manual")

        mock_orch.create_backup.assert_called_once_with(
            trigger="manual", resume_snapshot_id=None
        )

    def test_passes_resume_snapshot_id(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.create_backup.return_value = MagicMock(authoritative_snapshot=None)

        with pytest.raises(BackupError):
            capture_snapshot(trigger="scheduled", resume_snapshot_id="res-001")

        mock_orch.create_backup.assert_called_once_with(
            trigger="scheduled", resume_snapshot_id="res-001"
        )

    def test_create_backup_failure_re_raised(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.create_backup.side_effect = BackupError("storage full")

        with pytest.raises(BackupError, match="storage full"):
            capture_snapshot(trigger="manual")


# ===================================================================
# restore_backup
# ===================================================================


class TestRestoreBackup:
    """restore_backup — artifact-not-found error path."""

    def test_artifact_id_not_found_raises(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        from quickscale_core.dr_engine.primitives import BackupError

        mock_orch.restore_backup_source.side_effect = BackupError(
            "Backup artifact not found: 999"
        )

        with pytest.raises(BackupError, match="Backup artifact not found"):
            restore_backup(artifact_id=999, confirmation="snap-001")

        assert mock_orch.restore_backup_source.call_args.kwargs["artifact_id"] == 999

    def test_forwards_the_source_lost_acknowledgement(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.restore_backup_source.return_value = RestoreResult(
            executed=False, dry_run=True, message="validated"
        )

        result = restore_backup(
            artifact_id=7,
            confirmation="dump.dump",
            source_lost_confirmation="source_db",
        )

        assert result == {"message": "validated", "warnings": []}
        mock_orch.restore_backup_source.assert_called_once_with(
            artifact_id=7,
            file_path=None,
            snapshot_id=None,
            confirmation="dump.dump",
            dry_run=False,
            allow_production=False,
            allow_restore=False,
            resolution_mode=RestoreSourceResolutionMode.REMOTE_FALLBACK,
            source_lost_confirmation="source_db",
        )


# ===================================================================
# validate_artifact
# ===================================================================


class TestValidateArtifact:
    """validate_artifact — artifact-not-found error path."""

    def test_artifact_not_found_raises(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        _, mock_persistence, _ = _mock_orch_and_backups
        from quickscale_core.dr_engine.primitives import BackupError

        mock_persistence.get_backup_artifact.side_effect = BackupError(
            "Backup artifact not found: 999"
        )

        with pytest.raises(BackupError, match="Backup artifact not found"):
            validate_artifact(artifact_id=999)


# ===================================================================
# prune_backups
# ===================================================================


class TestPruneBackups:
    """prune_backups — delegation to orchestration."""

    def test_delegates_to_prune_expired_backups(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.prune_expired_backups.return_value = 3

        result = prune_backups()
        assert result == {"deleted_count": 3}
        mock_orch.prune_expired_backups.assert_called_once_with(dry_run=False)

    def test_zero_deleted(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.prune_expired_backups.return_value = 0

        result = prune_backups()
        assert result == {"deleted_count": 0}

    def test_dry_run_delegates_without_writes(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.prune_expired_backups.return_value = 2

        result = prune_backups(dry_run=True)
        assert result == {"deleted_count": 2}
        mock_orch.prune_expired_backups.assert_called_once_with(dry_run=True)


# ===================================================================
# sync_media
# ===================================================================


class TestSyncMedia:
    """sync_media — delegation to orchestration."""

    def test_delegates_to_sync_backup_snapshot_media(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.sync_backup_snapshot_media.return_value = {
            "synced": True,
            "files": 5,
        }

        result = sync_media(
            snapshot_id="snap-001",
            dry_run=True,
            target_runtime_settings={"bucket": "my-bucket"},
        )
        assert result == {"synced": True, "files": 5}
        mock_orch.sync_backup_snapshot_media.assert_called_once_with(
            "snap-001",
            dry_run=True,
            target_runtime_settings={"bucket": "my-bucket"},
        )


# ===================================================================
# clear_rollback_pin
# ===================================================================


# ===================================================================
# fetch_snapshot_report
# ===================================================================


class TestFetchSnapshotReport:
    """fetch_snapshot_report — delegation to orchestration."""

    def test_delegates_to_report_backup_snapshot(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.report_backup_snapshot.return_value = {
            "snapshot_id": "snap-001",
            "status": "complete",
        }

        from quickscale_core.dr_engine.adapter import fetch_snapshot_report

        result = fetch_snapshot_report(
            snapshot_id="snap-001",
            sidecar_payloads=("env-vars",),
        )
        assert result == {"snapshot_id": "snap-001", "status": "complete"}
        mock_orch.report_backup_snapshot.assert_called_once_with(
            "snap-001",
            sidecar_payloads=("env-vars",),
        )


# ===================================================================
# record_verification
# ===================================================================


class TestRecordVerification:
    """record_verification — delegation to orchestration."""

    def test_delegates_to_record_backup_snapshot_verification(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.record_backup_snapshot_verification.return_value = {
            "recorded": True,
        }

        from quickscale_core.dr_engine.adapter import record_verification

        result = record_verification(
            snapshot_id="snap-001",
            route="restore",
            phase="plan",
            status="pass",
            payload={"check": "ok"},
        )
        assert result == {"recorded": True}
        mock_orch.record_backup_snapshot_verification.assert_called_once_with(
            "snap-001",
            route="restore",
            phase="plan",
            status="pass",
            payload={"check": "ok"},
        )


# ===================================================================
# set_rollback_pin
# ===================================================================


class TestSetRollbackPin:
    """set_rollback_pin — delegation to orchestration."""

    def test_delegates_to_set_backup_snapshot_rollback_pin(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.set_backup_snapshot_rollback_pin.return_value = {
            "pinned": True,
        }

        from quickscale_core.dr_engine.adapter import set_rollback_pin

        result = set_rollback_pin(
            snapshot_id="snap-001",
            hours=48,
            reason="pre-deployment",
        )
        assert result == {"pinned": True}
        mock_orch.set_backup_snapshot_rollback_pin.assert_called_once_with(
            "snap-001",
            ttl_hours=48,
            reason="pre-deployment",
        )


class TestClearRollbackPin:
    """clear_rollback_pin — delegation to orchestration."""

    def test_delegates_to_clear_backup_snapshot_rollback_pin(
        self, _mock_orch_and_backups: tuple[MagicMock, MagicMock, MagicMock]
    ) -> None:
        mock_orch, _, _ = _mock_orch_and_backups
        mock_orch.clear_backup_snapshot_rollback_pin.return_value = {"cleared": True}

        result = clear_rollback_pin(snapshot_id="snap-001")
        assert result == {"cleared": True}
        mock_orch.clear_backup_snapshot_rollback_pin.assert_called_once_with("snap-001")


def test_unbound_field_check_keeps_the_check_id_without_a_label() -> None:
    """An unbound check field omits the object label but keeps the check id."""
    from django.db import models

    from quickscale_core.dr_engine.adapter import _format_post_restore_check_message

    check = SimpleNamespace(obj=models.CharField(max_length=0), id="fields.E121")
    assert _format_post_restore_check_message(check) == (
        "(fields.E121) see the documented read-only check output for the reason."
    )
