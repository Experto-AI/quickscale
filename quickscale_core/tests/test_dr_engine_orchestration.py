"""Pure-mock orchestration coverage for the DR engine's A-I slice.

The module deliberately patches the persistence, Django, storage, and sidecar
seams.  It therefore exercises orchestration state transitions without Django
settings, a database, or a real storage backend.
"""

from __future__ import annotations
import quickscale_core.dr_engine._policy as _policy_2
import quickscale_core.dr_engine._report as _report
import quickscale_core.dr_engine._metadata as _metadata
import quickscale_core.dr_engine._capture as _capture
import quickscale_core.dr_engine._prune as _prune
import quickscale_core.dr_engine.adapter as _adapter

import hashlib
import json
import os
import uuid
from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest

from quickscale_core.dr_engine._capture_outcome import (
    _capture_dump_details_from_error,
    _capture_failure_stage_from_error,
)
from quickscale_core.dr_engine._connection import ResolvedBackupConnection
from quickscale_core.dr_engine.primitives import (
    BackupConfigurationError,
    BackupError,
    BackupPolicySnapshot,
)
from quickscale_core.purge_authority import PurgeAuthorityError, PurgeHistoryRecord


_ORCH = "quickscale_core.dr_engine.orchestration"
_NOW = datetime(2026, 6, 15, 14, 30, tzinfo=timezone.utc)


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


def _artifact(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "pk": 17,
        "filename": "dump-001.json",
        "local_path": None,
        "remote_key": "",
        "remote_bucket_name": "",
        "remote_endpoint_url": "",
        "remote_region_name": "",
        "storage_target": "local",
        "status": "pending",
        "validation_notes": "",
        "metadata_json": {},
        "backup_format": "json",
        "database_engine": "sqlite",
        "database_name": "db.sqlite3",
        "checksum_sha256": "checksum",
        "size_bytes": 8,
        "created_at": _NOW,
        "deleted_at": None,
        "effective_restore_scope": lambda: "full",
        "restore_scope_label": lambda: "Full database",
    }
    return SimpleNamespace(**(values | overrides))


def _snapshot(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "pk": 1,
        "snapshot_id": "snap-001",
        "status": "pending",
        "source_environment": "local",
        "local_root_path": "/var/backups/snapshots/snap-001",
        "remote_root_key": "",
        "child_descriptors_json": {"sidecars": {}},
        "authoritative_dump": None,
        "failure_note": "",
        "created_at": _NOW,
        "updated_at": _NOW,
        "rollback_pin_expires_at": None,
        "rollback_pin_reason": "",
        "has_active_rollback_pin": lambda now=None: False,
    }
    return SimpleNamespace(**(values | overrides))


def _db(engine: str = "django.db.backends.sqlite3") -> SimpleNamespace:
    return SimpleNamespace(
        connections={
            "default": SimpleNamespace(settings_dict={"ENGINE": engine, "NAME": "db"})
        }
    )


class TestMetadataOrchestration:
    def test_release_metadata_is_deterministic_and_provenanced(self) -> None:
        fake_settings = SimpleNamespace(QS_APP_VERSION="2.4.0")
        with (
            patch("django.conf.settings", fake_settings),
            patch("django.get_version", return_value="5.2"),
            patch(
                "quickscale_core.dr_engine._metadata._get_project_slug",
                return_value="demo",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="staging",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_versions",
                return_value={"quickscale_modules_auth": "1.2"},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_migration_hashes",
                return_value={"quickscale_modules_auth": {"0001_initial.py": "hash"}},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_project_migration_hashes",
                return_value={"properties": {"0001_initial.py": "project-hash"}},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_git_revision",
                return_value="abc123",
            ),
        ):
            result = _metadata._build_release_metadata(captured_at=_NOW)

        assert result == {
            "manifest_version": 2,
            "captured_at": "2026-06-15T14:30:00+00:00",
            "project_slug": "demo",
            "source_environment": "staging",
            "status": "ready",
            "app_version": "2.4.0",
            "django_version": "5.2",
            "module_versions": {"quickscale_modules_auth": "1.2"},
            "migration_hashes": {
                "quickscale_modules_auth": {"0001_initial.py": "hash"}
            },
            "project_migration_hashes": {
                "properties": {"0001_initial.py": "project-hash"}
            },
            "git_sha": "abc123",
        }

    def test_backup_metadata_keeps_server_and_client_versions_separate(self) -> None:
        with (
            patch("django.get_version", return_value="5.2"),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_versions",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_migration_hashes",
                return_value={
                    "quickscale_modules_auth": {"0001_initial.py": "hash-1"},
                },
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_project_migration_hashes",
                return_value={"properties": {"0001_initial.py": "project-hash"}},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_database_server_version",
                return_value="3.45",
            ),
            patch("django.conf.settings", SimpleNamespace(QS_APP_VERSION="dev")),
        ):
            result = _metadata._build_backup_metadata(
                created_at=_NOW,
                backup_format="json",
                database_engine="sqlite",
                database_name="db.sqlite3",
                target_mode="local",
                database_server_major=3,
                dump_client_version="unused",
                dump_client_major=18,
            )

        assert result["created_at"] == "2026-06-15T14:30:00+00:00"
        assert result["database_server_version"] == "3.45"
        assert result["database_server_major"] == 3
        assert result["pg_dump_version"] == "unused"
        assert result["dump_client_major"] == 18
        assert result["manifest_version"] == 2
        assert result["migration_hashes"] == {
            "quickscale_modules_auth": {"0001_initial.py": "hash-1"},
        }
        assert result["project_migration_hashes"] == {
            "properties": {"0001_initial.py": "project-hash"},
        }

    def test_source_database_identity_names_the_database_without_credentials(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for name in ("PGPORT", "PGSERVICE", "PGHOSTADDR"):
            monkeypatch.delenv(name, raising=False)
        identity = _metadata._source_database_identity(
            {
                "ENGINE": "django.db.backends.postgresql",
                "HOST": "DB.Example.COM",
                "PORT": "",
                "NAME": "app",
                "USER": "backup_role",
                "PASSWORD": "s3cr3t",
            }
        )

        assert identity == {
            "engine": "django.db.backends.postgresql",
            "host": "db.example.com",
            "port": "5432",
            "name": "app",
        }

    def test_source_purge_history_serializes_every_record(self) -> None:
        organization_id = uuid.UUID("11111111-1111-4111-8111-111111111111")
        purge_id = uuid.UUID("22222222-2222-4222-8222-222222222222")
        record = PurgeHistoryRecord(
            table_name="quickscale_orgs_purgehistory",
            organization_id=organization_id,
            purge_id=purge_id,
            completed_at=_NOW,
        )
        with patch(
            "quickscale_core.purge_authority.read_purge_history",
            return_value=(record,),
        ):
            history = _metadata._collect_source_purge_history()

        assert history == [
            {
                "table_name": "quickscale_orgs_purgehistory",
                "organization_id": str(organization_id),
                "purge_id": str(purge_id),
                "completed_at": "2026-06-15T14:30:00+00:00",
            }
        ]

    def test_source_purge_history_refusal_withholds_the_database_text(self) -> None:
        with patch(
            "quickscale_core.purge_authority.read_purge_history",
            side_effect=PurgeAuthorityError("raw row value rowan@example.com"),
        ):
            with pytest.raises(
                BackupConfigurationError,
                match="purge history could not be read",
            ) as caught:
                _metadata._collect_source_purge_history()

        message = str(caught.value)
        assert "Run the documented read-only purge-history checks" in message
        assert "raw row value" not in message
        assert "rowan" not in message

    def test_backup_metadata_records_capture_carried_purge_state(self) -> None:
        identity = {
            "engine": "django.db.backends.sqlite3",
            "host": "",
            "port": "5432",
            "name": "db",
        }
        history = [
            {
                "table_name": "history",
                "organization_id": "organization",
                "purge_id": "purge",
                "completed_at": "2026-06-15T14:30:00+00:00",
            }
        ]
        with (
            patch("django.get_version", return_value="5.2"),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_versions",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_migration_hashes",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_project_migration_hashes",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_database_server_version",
                return_value=None,
            ),
            patch("django.conf.settings", SimpleNamespace(QS_APP_VERSION="dev")),
        ):
            recorded = _metadata._build_backup_metadata(
                created_at=_NOW,
                backup_format="json",
                database_engine="django.db.backends.sqlite3",
                database_name="db",
                target_mode="local",
                source_database_identity=identity,
                source_purge_history=history,
            )
            omitted = _metadata._build_backup_metadata(
                created_at=_NOW,
                backup_format="json",
                database_engine="django.db.backends.sqlite3",
                database_name="db",
                target_mode="local",
            )

        assert recorded["source_database_identity"] == identity
        assert recorded["source_purge_history"] == history
        assert "source_database_identity" not in omitted
        assert "source_purge_history" not in omitted

    def test_module_migration_hash_collection_hashes_numbered_migrations(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        migrations = tmp_path / "auth" / "migrations"
        migrations.mkdir(parents=True)
        (migrations / "0001_initial.py").write_text("x = 1\n", encoding="utf-8")
        (migrations / "__init__.py").write_text("", encoding="utf-8")
        app_configs = [
            SimpleNamespace(
                name="quickscale_modules_auth", path=str(tmp_path / "auth")
            ),
            SimpleNamespace(
                name="quickscale_modules_analytics",
                path=str(tmp_path / "analytics"),
            ),
        ]
        monkeypatch.setattr(_metadata.apps, "get_app_configs", lambda: app_configs)

        hashes = _metadata._collect_module_migration_hashes()

        assert set(hashes) == {
            "quickscale_modules_auth",
            "quickscale_modules_analytics",
        }
        assert set(hashes["quickscale_modules_auth"]) == {"0001_initial.py"}
        assert hashes["quickscale_modules_analytics"] == {}

    def test_module_migration_hash_collection_fails_closed_on_empty_package(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        migrations = tmp_path / "auth" / "migrations"
        migrations.mkdir(parents=True)
        (migrations / "__init__.py").write_text("", encoding="utf-8")
        monkeypatch.setattr(
            _metadata.apps,
            "get_app_configs",
            lambda: [
                SimpleNamespace(
                    name="quickscale_modules_auth", path=str(tmp_path / "auth")
                )
            ],
        )

        with pytest.raises(BackupConfigurationError, match="content identity"):
            _metadata._collect_module_migration_hashes()

    def test_project_migration_hash_collection_hashes_project_owned_apps(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        base_dir = tmp_path / "project"
        properties_migrations = base_dir / "properties" / "migrations"
        properties_migrations.mkdir(parents=True)
        (properties_migrations / "0001_initial.py").write_text("x = 1\n")
        (properties_migrations / "__init__.py").write_text("")
        blog_app = base_dir / "blog"
        blog_app.mkdir()
        module_migrations = base_dir / "modules" / "auth" / "migrations"
        module_migrations.mkdir(parents=True)
        (module_migrations / "0001_initial.py").write_text("module = 1\n")
        outside_migrations = tmp_path / "third-party" / "migrations"
        outside_migrations.mkdir(parents=True)
        (outside_migrations / "0001_initial.py").write_text("outside = 1\n")
        site_packages = (
            base_dir / ".venv" / "lib" / "python3.14" / "site-packages" / "vendor"
        )
        (site_packages / "migrations").mkdir(parents=True)
        (site_packages / "migrations" / "0001_initial.py").write_text("vendor = 1\n")

        app_configs = [
            SimpleNamespace(
                name="quickscale_modules_auth",
                label="auth",
                path=str(module_migrations.parent),
            ),
            SimpleNamespace(
                name="properties",
                label="properties",
                path=str(properties_migrations.parent),
            ),
            SimpleNamespace(name="blog", label="blog", path=str(blog_app)),
            SimpleNamespace(
                name="django.contrib.auth",
                label="contrib_auth",
                path=str(base_dir / "django-auth"),
            ),
            SimpleNamespace(
                name="third_party",
                label="third_party",
                path=str(outside_migrations.parent),
            ),
            SimpleNamespace(
                name="vendor",
                label="vendor",
                path=str(site_packages),
            ),
        ]
        monkeypatch.setattr(_metadata.apps, "get_app_configs", lambda: app_configs)
        monkeypatch.setattr(
            _metadata._conf,
            "settings",
            SimpleNamespace(BASE_DIR=base_dir),
        )

        hashes = _metadata._collect_project_migration_hashes()

        assert set(hashes) == {"properties", "blog"}
        assert set(hashes["properties"]) == {"0001_initial.py"}
        assert hashes["blog"] == {}

    def test_project_migration_hash_collection_treats_empty_package_as_unmigrated(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        base_dir = tmp_path / "project"
        migrations = base_dir / "properties" / "migrations"
        migrations.mkdir(parents=True)
        (migrations / "__init__.py").write_text("")
        monkeypatch.setattr(
            _metadata.apps,
            "get_app_configs",
            lambda: [
                SimpleNamespace(
                    name="properties",
                    label="properties",
                    path=str(migrations.parent),
                )
            ],
        )
        monkeypatch.setattr(
            _metadata._conf,
            "settings",
            SimpleNamespace(BASE_DIR=base_dir),
        )

        assert _metadata._collect_project_migration_hashes() == {"properties": {}}

    def test_module_migration_hash_collection_raises_on_inspect_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        migrations = tmp_path / "auth" / "migrations"
        migrations.mkdir(parents=True)
        monkeypatch.setattr(
            _metadata.apps,
            "get_app_configs",
            lambda: [
                SimpleNamespace(
                    name="quickscale_modules_auth", path=str(tmp_path / "auth")
                )
            ],
        )
        real_stat = os.stat

        def failing_stat(path: object, *args: object, **kwargs: object) -> object:
            if str(path).endswith("migrations"):
                raise PermissionError("denied")
            return real_stat(path, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(os, "stat", failing_stat)

        with pytest.raises(BackupConfigurationError, match="inspect"):
            _metadata._collect_module_migration_hashes()

    def test_json_dump_creation_returns_expected_artifact_metadata(
        self, tmp_path: Path
    ) -> None:
        policy = _policy()
        with (
            patch(
                "quickscale_core.dr_engine._paths.build_backup_filename",
                return_value="backup.json",
            ),
            patch("quickscale_core.dr_engine._metadata._dump_database_as_json") as dump,
            patch(
                "quickscale_core.dr_engine._metadata._ensure_capture_migrations_applied"
            ) as preflight,
        ):
            result = _metadata._create_database_dump(
                "django.db.backends.sqlite3",
                policy,
                shell_runner=None,
                now=_NOW,
                database_directory=tmp_path,
            )

        assert result == (
            tmp_path / "backup.json",
            "json",
            "backup.json",
            None,
            None,
            None,
            None,
        )
        dump.assert_called_once_with(tmp_path / "backup.json")
        preflight.assert_called_once_with(
            operation="backup creation",
            backup_connection=None,
        )

    @pytest.mark.parametrize(
        ("overrides", "message"),
        [
            ({"retention_days": 0}, "retention_days"),
            ({"target_mode": "remote"}, "target_mode"),
            ({"local_directory": ""}, "local_directory"),
        ],
    )
    def test_invalid_policy_is_rejected_before_capture(
        self, overrides: dict[str, object], message: str
    ) -> None:
        issues = _policy_2._validate_policy_snapshot_internal(_policy(**overrides))
        assert any(message in issue for issue in issues)


class TestCaptureMigrationPreflight:
    def test_pending_module_and_project_migrations_refuse_capture(self) -> None:
        with (
            patch(
                "quickscale_core.dr_engine._metadata.django.db",
                SimpleNamespace(connections={"default": MagicMock()}),
            ),
            patch(
                "quickscale_core.dr_engine._metadata._pending_migration_labels",
                return_value=[
                    "quickscale_modules_backups.0002_add_column",
                    "projectapp.0002_add_column",
                ],
            ),
        ):
            with pytest.raises(
                BackupConfigurationError,
                match=(
                    "quickscale_modules_backups\\.0002_add_column.*"
                    "projectapp\\.0002_add_column"
                ),
            ):
                _metadata._ensure_capture_migrations_applied(
                    operation="backup creation",
                )

    def test_fully_applied_database_allows_capture(self) -> None:
        with (
            patch(
                "quickscale_core.dr_engine._metadata.django.db",
                SimpleNamespace(connections={"default": MagicMock()}),
            ),
            patch(
                "quickscale_core.dr_engine._metadata._pending_migration_labels",
                return_value=[],
            ),
        ):
            _metadata._ensure_capture_migrations_applied(
                operation="backup creation",
            )

    def test_unreadable_migration_state_refuses_capture(self) -> None:
        with (
            patch(
                "quickscale_core.dr_engine._metadata.django.db",
                SimpleNamespace(connections={"default": MagicMock()}),
            ),
            patch(
                "quickscale_core.dr_engine._metadata._pending_migration_labels",
                side_effect=RuntimeError("database offline"),
            ),
        ):
            with pytest.raises(BackupConfigurationError) as caught:
                _metadata._ensure_capture_migrations_applied(
                    operation="backup creation",
                )

        message = str(caught.value)
        assert "state could not be verified" in message
        assert "database offline" not in message

    def test_preflight_reads_the_default_connection(self) -> None:
        connection = MagicMock()
        fake_database = SimpleNamespace(connections={"default": connection})
        executor = MagicMock()
        executor.migration_plan.return_value = []
        with (
            patch("quickscale_core.dr_engine._metadata.django.db", fake_database),
            patch(
                "quickscale_core.dr_engine._metadata.MigrationExecutor",
                return_value=executor,
            ) as executor_class,
        ):
            _metadata._ensure_capture_migrations_applied(
                operation="backup creation",
            )

        executor_class.assert_called_once_with(connection)
        executor.migration_plan.assert_called_once_with(
            executor.loader.graph.leaf_nodes.return_value
        )

    def test_backup_url_naming_another_database_refuses_capture(self) -> None:
        default_settings = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": "app",
            "HOST": "db",
            "PORT": "5432",
        }
        backup_connection = ResolvedBackupConnection(
            {
                **default_settings,
                "NAME": "second_scratch",
                "USER": "backup_role",
            },
            "postgresql://backup_role:s3cr3t@db/second_scratch",
            "QS_BACKUPS_DB_URL",
        )
        with (
            patch(
                "quickscale_core.dr_engine._metadata.django.db",
                SimpleNamespace(
                    connections={
                        "default": SimpleNamespace(settings_dict=default_settings)
                    }
                ),
            ),
            patch(
                "quickscale_core.dr_engine._metadata._pending_migration_labels"
            ) as pending,
        ):
            with pytest.raises(
                BackupConfigurationError,
                match="names database 'second_scratch'.*names 'app'",
            ):
                _metadata._ensure_capture_migrations_applied(
                    operation="backup creation",
                    backup_connection=backup_connection,
                )

        pending.assert_not_called()

    def test_same_database_with_a_privileged_role_is_allowed(self) -> None:
        default_settings = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": "app",
            "HOST": "db",
            "PORT": "5432",
        }
        backup_connection = ResolvedBackupConnection(
            {
                **default_settings,
                "USER": "backup_role",
                "PASSWORD": "s3cr3t",
            },
            "postgresql://backup_role:s3cr3t@db/app",
            "QS_BACKUPS_DB_URL",
        )
        with (
            patch(
                "quickscale_core.dr_engine._metadata.django.db",
                SimpleNamespace(
                    connections={
                        "default": SimpleNamespace(settings_dict=default_settings)
                    }
                ),
            ),
            patch(
                "quickscale_core.dr_engine._metadata._pending_migration_labels",
                return_value=[],
            ),
        ):
            _metadata._ensure_capture_migrations_applied(
                operation="backup creation",
                backup_connection=backup_connection,
            )

    def test_dump_passes_the_resolved_connection_to_the_preflight(
        self, tmp_path: Path
    ) -> None:
        backup_connection = ResolvedBackupConnection(
            {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": "app",
                "HOST": "db",
                "PORT": "5432",
            },
            "postgresql://backup_role:s3cr3t@db/app",
            "QS_BACKUPS_DB_URL",
        )
        with (
            patch(
                "quickscale_core.dr_engine._metadata._ensure_capture_migrations_applied"
            ) as preflight,
            patch(
                "quickscale_core.dr_engine._metadata._require_postgresql_18_contract",
                return_value=("18.0", 18, "18.0", 18),
            ),
            patch(
                "quickscale_core.dr_engine._metadata._paths.build_backup_filename",
                return_value="dump.dump",
            ),
            patch("quickscale_core.dr_engine._primitives._dump_postgresql_database"),
            patch("quickscale_core.dr_engine._primitives._ensure_private_file"),
        ):
            _metadata._create_database_dump(
                "django.db.backends.postgresql",
                _policy(),
                shell_runner=None,
                now=_NOW,
                database_directory=tmp_path,
                backup_connection=backup_connection,
            )

        preflight.assert_called_once_with(
            operation="backup creation",
            backup_connection=backup_connection,
        )

    def test_pending_migrations_refuse_before_the_dump(self, tmp_path: Path) -> None:
        with (
            patch(
                "quickscale_core.dr_engine._metadata._ensure_capture_migrations_applied",
                side_effect=BackupConfigurationError(
                    "unapplied migrations: projectapp.0002_add_column"
                ),
            ) as preflight,
            patch("quickscale_core.dr_engine._metadata._dump_database_as_json") as dump,
        ):
            with pytest.raises(BackupConfigurationError, match="projectapp.0002"):
                _metadata._create_database_dump(
                    "django.db.backends.sqlite3",
                    _policy(),
                    shell_runner=None,
                    now=_NOW,
                    database_directory=tmp_path,
                )

        preflight.assert_called_once_with(
            operation="backup creation",
            backup_connection=None,
        )
        dump.assert_not_called()

    def test_resume_reusing_an_unidentified_dump_is_refused(
        self, tmp_path: Path
    ) -> None:
        snapshot = _snapshot(
            snapshot_id="snap-001",
            local_root_path=str(tmp_path / "snap"),
        )
        database_directory = tmp_path / "snap" / "database"
        database_directory.mkdir(parents=True)
        (database_directory / "dump.dump").write_bytes(b"dump")
        with patch(
            "quickscale_core.dr_engine.persistence.create_artifact"
        ) as create_artifact:
            with pytest.raises(
                BackupError,
                match="migration identity was recorded",
            ):
                _capture._resume_new_artifact(
                    snapshot,
                    database_directory,
                    engine="django.db.backends.postgresql",
                    database_name="db",
                    resolved_policy=_policy(),
                    shell_runner=None,
                    initiated_by=None,
                    trigger="manual",
                    now=_NOW,
                    backup_connection=MagicMock(),
                )

        create_artifact.assert_not_called()


class TestCaptureResumeOrchestration:
    def test_create_backup_success_persists_snapshot_before_completion(
        self, tmp_path: Path
    ) -> None:
        snapshot = _snapshot(status="pending", local_root_path=str(tmp_path / "snap"))
        artifact = _artifact(
            local_path=str(tmp_path / "snap" / "database" / "dump.json")
        )
        dump_path = Path(artifact.local_path)
        dump_path.parent.mkdir(parents=True)
        dump_path.write_text("{}")
        dump_result = (dump_path, "json", artifact.filename, None, None, None, None)
        ordered = MagicMock()
        with (
            patch(
                "quickscale_core.dr_engine._policy._validate_policy_snapshot_internal",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._paths.get_local_backup_directory",
                return_value=tmp_path,
            ),
            patch(
                "quickscale_core.dr_engine._lock._backup_creation_lock",
                return_value=nullcontext(),
            ),
            patch("django.db", _db()),
            patch(
                "quickscale_core.dr_engine._primitives._mint_snapshot_id",
                return_value="snap-001",
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_local_root",
                return_value=tmp_path / "snap",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._create_database_dump",
                return_value=dump_result,
            ),
            patch(
                "quickscale_core.dr_engine._primitives._compute_sha256",
                return_value="checksum",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._build_backup_metadata",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine.persistence.create_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.create_artifact",
                return_value=artifact,
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_database_descriptor",
                return_value={"status": "ready"},
            ),
            patch(
                "quickscale_core.dr_engine.persistence.save_snapshot"
            ) as save_snapshot,
            patch(
                "quickscale_core.dr_engine._capture._complete_capture_after_dump",
                return_value=artifact,
            ) as complete,
        ):
            ordered.attach_mock(save_snapshot, "save_snapshot")
            ordered.attach_mock(complete, "complete")
            result = _capture.create_backup(policy=_policy(), now=_NOW)

        assert result is artifact
        assert snapshot.authoritative_dump is artifact
        assert snapshot.child_descriptors_json == {
            "database": {"status": "ready"},
            "sidecars": {},
        }
        save_snapshot.assert_called_once_with(
            snapshot,
            update_fields=[
                "authoritative_dump",
                "child_descriptors_json",
                "updated_at",
            ],
        )
        complete.assert_called_once()
        assert complete.call_args.kwargs["now"] == _NOW
        assert [item[0] for item in ordered.mock_calls] == ["save_snapshot", "complete"]

    def test_create_backup_dump_failure_cleans_snapshot_root_and_marks_state(
        self, tmp_path: Path
    ) -> None:
        snapshot = _snapshot(local_root_path=str(tmp_path / "snap"))
        root = tmp_path / "snap"
        root.mkdir()
        with (
            patch(
                "quickscale_core.dr_engine._policy._validate_policy_snapshot_internal",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._paths.get_local_backup_directory",
                return_value=tmp_path,
            ),
            patch(
                "quickscale_core.dr_engine._lock._backup_creation_lock",
                return_value=nullcontext(),
            ),
            patch("django.db", _db()),
            patch(
                "quickscale_core.dr_engine._primitives._mint_snapshot_id",
                return_value="snap-001",
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_local_root",
                return_value=root,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.create_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._metadata._create_database_dump",
                side_effect=OSError("dump failed"),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.save_snapshot"
            ) as save_snapshot,
        ):
            with pytest.raises(BackupError, match="dump failed"):
                _capture.create_backup(policy=_policy(), now=_NOW)

        assert not root.exists()
        assert snapshot.status == "failed"
        assert "snapshot preparation failed" in snapshot.failure_note
        save_snapshot.assert_called_once()

    def test_create_backup_metadata_failure_retains_readable_dump_and_marks_state(
        self, tmp_path: Path
    ) -> None:
        snapshot = _snapshot(status="pending", local_root_path=str(tmp_path / "snap"))
        root = tmp_path / "snap"
        dump_path = root / "database" / "dump.json"
        dump_path.parent.mkdir(parents=True)
        dump_path.write_text("{}")
        dump_result = (dump_path, "json", dump_path.name, None, None, None, None)
        with (
            patch(
                "quickscale_core.dr_engine._policy._validate_policy_snapshot_internal",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._paths.get_local_backup_directory",
                return_value=tmp_path,
            ),
            patch(
                "quickscale_core.dr_engine._lock._backup_creation_lock",
                return_value=nullcontext(),
            ),
            patch("django.db", _db()),
            patch(
                "quickscale_core.dr_engine._primitives._mint_snapshot_id",
                return_value="snap-001",
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_local_root",
                return_value=root,
            ),
            patch(
                "quickscale_core.dr_engine._metadata._create_database_dump",
                return_value=dump_result,
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_versions",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_migration_hashes",
                side_effect=BackupConfigurationError("hash unavailable"),
            ),
            patch("django.conf.settings", SimpleNamespace(QS_APP_VERSION="dev")),
            patch(
                "quickscale_core.dr_engine.persistence.create_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.create_artifact"
            ) as create_artifact,
            patch(
                "quickscale_core.dr_engine.persistence.save_snapshot"
            ) as save_snapshot,
        ):
            with pytest.raises(BackupError, match="Snapshot capture failed") as caught:
                _capture.create_backup(policy=_policy(), now=_NOW)

        expected_checksum = hashlib.sha256(b"{}").hexdigest()
        assert dump_path.read_bytes() == b"{}"
        assert _capture_dump_details_from_error(caught.value) == {
            "filename": "dump.json",
            "local_path": str(dump_path),
            "backup_format": "json",
            "size_bytes": 2,
            "checksum_sha256": expected_checksum,
        }
        message = str(caught.value)
        assert "hash unavailable" not in message
        assert "not restore-eligible" in message
        assert "Remove it manually" in message
        stage = _capture_failure_stage_from_error(caught.value)
        assert stage is not None
        assert "database dump metadata failed" in stage
        assert "Remove it manually" in stage
        assert snapshot.status == "failed"
        assert snapshot.failure_note == (
            "snapshot preparation failed: database dump metadata recording failed"
        )
        assert "hash unavailable" not in snapshot.failure_note
        create_artifact.assert_not_called()
        save_snapshot.assert_called_once()

        # A retry refuses the retained dump without touching its bytes.
        with pytest.raises(BackupError, match="migration identity was recorded"):
            _capture._resume_new_artifact(
                snapshot,
                dump_path.parent,
                engine="django.db.backends.sqlite3",
                database_name="db",
                resolved_policy=_policy(),
                shell_runner=None,
                initiated_by=None,
                trigger="manual",
                now=_NOW,
                backup_connection=MagicMock(),
            )

        assert dump_path.read_bytes() == b"{}"
        assert hashlib.sha256(dump_path.read_bytes()).hexdigest() == expected_checksum

    def test_create_backup_records_source_purge_history_and_identity(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for name in ("PGPORT", "PGSERVICE", "PGHOSTADDR"):
            monkeypatch.delenv(name, raising=False)
        snapshot = _snapshot(status="pending", local_root_path=str(tmp_path / "snap"))
        artifact = _artifact(
            local_path=str(tmp_path / "snap" / "database" / "dump.json")
        )
        dump_path = Path(artifact.local_path)
        dump_path.parent.mkdir(parents=True)
        dump_path.write_text("{}")
        dump_result = (dump_path, "json", artifact.filename, None, None, None, None)
        organization_id = uuid.UUID("11111111-1111-4111-8111-111111111111")
        purge_id = uuid.UUID("22222222-2222-4222-8222-222222222222")
        with (
            patch(
                "quickscale_core.dr_engine._policy._validate_policy_snapshot_internal",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._paths.get_local_backup_directory",
                return_value=tmp_path,
            ),
            patch(
                "quickscale_core.dr_engine._lock._backup_creation_lock",
                return_value=nullcontext(),
            ),
            patch("django.db", _db()),
            patch(
                "quickscale_core.dr_engine._primitives._mint_snapshot_id",
                return_value="snap-001",
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_local_root",
                return_value=tmp_path / "snap",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._create_database_dump",
                return_value=dump_result,
            ),
            patch(
                "quickscale_core.dr_engine._primitives._compute_sha256",
                return_value="checksum",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_versions",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_migration_hashes",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_project_migration_hashes",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_database_server_version",
                return_value=None,
            ),
            patch("django.get_version", return_value="5.2"),
            patch("django.conf.settings", SimpleNamespace(QS_APP_VERSION="dev")),
            patch(
                "quickscale_core.purge_authority.read_purge_history",
                return_value=(
                    PurgeHistoryRecord(
                        table_name="quickscale_orgs_purgehistory",
                        organization_id=organization_id,
                        purge_id=purge_id,
                        completed_at=_NOW,
                    ),
                ),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.create_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.create_artifact",
                return_value=artifact,
            ) as create_artifact,
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_database_descriptor",
                return_value={"status": "ready"},
            ),
            patch("quickscale_core.dr_engine.persistence.save_snapshot"),
            patch(
                "quickscale_core.dr_engine._capture._complete_capture_after_dump",
                return_value=artifact,
            ),
        ):
            result = _capture.create_backup(policy=_policy(), now=_NOW)

        assert result is artifact
        metadata = create_artifact.call_args.kwargs["metadata_json"]
        assert metadata["source_database_identity"] == {
            "engine": "django.db.backends.sqlite3",
            "host": "",
            "port": "5432",
            "name": "db",
        }
        assert metadata["source_purge_history"] == [
            {
                "table_name": "quickscale_orgs_purgehistory",
                "organization_id": str(organization_id),
                "purge_id": str(purge_id),
                "completed_at": "2026-06-15T14:30:00+00:00",
            }
        ]

    def test_create_backup_refuses_unreadable_source_purge_history(
        self, tmp_path: Path
    ) -> None:
        snapshot = _snapshot(status="pending", local_root_path=str(tmp_path / "snap"))
        artifact = _artifact(
            local_path=str(tmp_path / "snap" / "database" / "dump.json")
        )
        dump_path = Path(artifact.local_path)
        dump_path.parent.mkdir(parents=True)
        dump_path.write_text("{}")
        dump_result = (dump_path, "json", artifact.filename, None, None, None, None)
        with (
            patch(
                "quickscale_core.dr_engine._policy._validate_policy_snapshot_internal",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._paths.get_local_backup_directory",
                return_value=tmp_path,
            ),
            patch(
                "quickscale_core.dr_engine._lock._backup_creation_lock",
                return_value=nullcontext(),
            ),
            patch("django.db", _db()),
            patch(
                "quickscale_core.dr_engine._primitives._mint_snapshot_id",
                return_value="snap-001",
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_local_root",
                return_value=tmp_path / "snap",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._create_database_dump",
                return_value=dump_result,
            ),
            patch(
                "quickscale_core.dr_engine._primitives._compute_sha256",
                return_value="checksum",
            ),
            patch(
                "quickscale_core.purge_authority.read_purge_history",
                side_effect=PurgeAuthorityError("history unavailable"),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.create_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.create_artifact"
            ) as create_artifact,
            patch("quickscale_core.dr_engine.persistence.save_snapshot"),
        ):
            with pytest.raises(BackupError, match="purge history"):
                _capture.create_backup(policy=_policy(), now=_NOW)

        assert not (tmp_path / "snap").exists()
        assert snapshot.status == "failed"
        create_artifact.assert_not_called()

    def test_resume_existing_artifact_refuses_an_artifact_without_capture_state(
        self, tmp_path: Path
    ) -> None:
        dump = tmp_path / "dump.json"
        dump.write_text("{}")
        artifact = _artifact(
            local_path=str(dump),
            status="failed",
            checksum_sha256="checksum",
            size_bytes=2,
        )
        with (
            patch(
                "quickscale_core.dr_engine._capture._collect_local_backup_validation_issues",
                return_value=[],
            ),
            patch("django.db", _db()),
            patch("quickscale_core.purge_authority.read_purge_history") as read_history,
            patch(
                "quickscale_core.dr_engine.persistence.save_artifact"
            ) as save_artifact,
        ):
            with pytest.raises(
                BackupConfigurationError,
                match="no capture-time source database identity",
            ):
                _capture._resume_existing_artifact(
                    artifact,
                    _snapshot(local_root_path=str(tmp_path)),
                    _policy(),
                )

        read_history.assert_not_called()
        save_artifact.assert_not_called()

    def test_resume_existing_artifact_keeps_recorded_capture_state(
        self, tmp_path: Path
    ) -> None:
        dump = tmp_path / "dump.json"
        dump.write_text("{}")
        existing = {
            "source_database_identity": {"name": "source"},
            "source_purge_history": [{"table_name": "kept"}],
        }
        artifact = _artifact(
            local_path=str(dump),
            status="ready",
            checksum_sha256="checksum",
            size_bytes=2,
            metadata_json=existing,
        )
        with (
            patch(
                "quickscale_core.dr_engine._capture._collect_local_backup_validation_issues",
                return_value=[],
            ),
            patch("django.db", _db()),
            patch("quickscale_core.purge_authority.read_purge_history") as read_history,
            patch(
                "quickscale_core.dr_engine.persistence.save_artifact"
            ) as save_artifact,
        ):
            _capture._resume_existing_artifact(
                artifact,
                _snapshot(local_root_path=str(tmp_path)),
                _policy(),
            )

        read_history.assert_not_called()
        save_artifact.assert_not_called()
        assert artifact.metadata_json == existing

    def test_resume_new_artifact_refuses_before_writing_the_dump(
        self, tmp_path: Path
    ) -> None:
        snapshot = _snapshot(local_root_path=str(tmp_path / "snap"))
        database_directory = tmp_path / "snap" / "database"
        database_directory.mkdir(parents=True)
        with (
            patch("django.db", _db()),
            patch(
                "quickscale_core.dr_engine._metadata._collect_source_purge_history",
                side_effect=PurgeAuthorityError("history unavailable"),
            ) as read_history,
            patch(
                "quickscale_core.dr_engine._metadata._create_database_dump"
            ) as create_dump,
        ):
            with pytest.raises(PurgeAuthorityError, match="history unavailable"):
                _capture._resume_new_artifact(
                    snapshot,
                    database_directory,
                    engine="django.db.backends.sqlite3",
                    database_name="db",
                    resolved_policy=_policy(),
                    shell_runner=None,
                    initiated_by=None,
                    trigger="manual",
                    now=_NOW,
                    backup_connection=MagicMock(),
                )

        read_history.assert_called_once_with()
        create_dump.assert_not_called()
        assert list(database_directory.iterdir()) == []

    def test_resume_new_artifact_retries_after_a_history_refusal(
        self, tmp_path: Path
    ) -> None:
        snapshot = _snapshot(local_root_path=str(tmp_path / "snap"))
        database_directory = tmp_path / "snap" / "database"
        database_directory.mkdir(parents=True)
        dump_path = database_directory / "dump.json"
        artifact = _artifact(local_path=str(dump_path))

        def _write_dump(*args: object, **kwargs: object) -> tuple[object, ...]:
            del args, kwargs
            dump_path.write_text("{}")
            return (dump_path, "json", dump_path.name, None, None, None, None)

        with (
            patch("django.db", _db()),
            patch(
                "quickscale_core.dr_engine._metadata._collect_source_purge_history",
                side_effect=[PurgeAuthorityError("history unavailable"), []],
            ) as read_history,
            patch(
                "quickscale_core.dr_engine._metadata._create_database_dump",
                side_effect=_write_dump,
            ) as create_dump,
            patch(
                "quickscale_core.dr_engine._primitives._compute_sha256",
                return_value="checksum",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_versions",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_migration_hashes",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_project_migration_hashes",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_database_server_version",
                return_value=None,
            ),
            patch("django.get_version", return_value="5.2"),
            patch("django.conf.settings", SimpleNamespace(QS_APP_VERSION="dev")),
            patch(
                "quickscale_core.dr_engine.persistence.create_artifact",
                return_value=artifact,
            ) as create_artifact,
        ):
            with pytest.raises(PurgeAuthorityError, match="history unavailable"):
                _capture._resume_new_artifact(
                    snapshot,
                    database_directory,
                    engine="django.db.backends.sqlite3",
                    database_name="db",
                    resolved_policy=_policy(),
                    shell_runner=None,
                    initiated_by=None,
                    trigger="manual",
                    now=_NOW,
                    backup_connection=MagicMock(),
                )
            assert list(database_directory.iterdir()) == []

            result, local_path = _capture._resume_new_artifact(
                snapshot,
                database_directory,
                engine="django.db.backends.sqlite3",
                database_name="db",
                resolved_policy=_policy(),
                shell_runner=None,
                initiated_by=None,
                trigger="manual",
                now=_NOW,
                backup_connection=MagicMock(),
            )

        assert result is artifact
        assert local_path == dump_path
        assert read_history.call_count == 2
        create_dump.assert_called_once()
        metadata = create_artifact.call_args.kwargs["metadata_json"]
        assert metadata["source_purge_history"] == []
        assert metadata["source_database_identity"]["name"] == "db"

    def test_resume_new_artifact_metadata_failure_retains_readable_dump(
        self, tmp_path: Path
    ) -> None:
        snapshot = _snapshot(local_root_path=str(tmp_path / "snap"))
        database_directory = tmp_path / "snap" / "database"
        database_directory.mkdir(parents=True)
        dump_path = database_directory / "dump.json"

        def _write_dump(*args: object, **kwargs: object) -> tuple[object, ...]:
            del args, kwargs
            dump_path.write_text("{}")
            return (dump_path, "json", dump_path.name, None, None, None, None)

        with (
            patch("django.db", _db()),
            patch(
                "quickscale_core.dr_engine._metadata._collect_source_purge_history",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._metadata._create_database_dump",
                side_effect=_write_dump,
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_versions",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_migration_hashes",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_project_migration_hashes",
                side_effect=BackupConfigurationError("project hash unavailable"),
            ),
            patch("django.get_version", return_value="5.2"),
            patch("django.conf.settings", SimpleNamespace(QS_APP_VERSION="dev")),
            patch(
                "quickscale_core.dr_engine.persistence.create_artifact"
            ) as create_artifact,
            patch("quickscale_core.dr_engine.persistence.save_snapshot"),
        ):
            with pytest.raises(
                BackupConfigurationError, match="metadata recording failed"
            ) as caught:
                _capture._resume_new_artifact(
                    snapshot,
                    database_directory,
                    engine="django.db.backends.sqlite3",
                    database_name="db",
                    resolved_policy=_policy(),
                    shell_runner=None,
                    initiated_by=None,
                    trigger="manual",
                    now=_NOW,
                    backup_connection=MagicMock(),
                )

            # A retry refuses the retained dump without touching its bytes.
            with pytest.raises(BackupError, match="migration identity was recorded"):
                _capture._resume_new_artifact(
                    snapshot,
                    database_directory,
                    engine="django.db.backends.sqlite3",
                    database_name="db",
                    resolved_policy=_policy(),
                    shell_runner=None,
                    initiated_by=None,
                    trigger="manual",
                    now=_NOW,
                    backup_connection=MagicMock(),
                )

        expected_checksum = hashlib.sha256(b"{}").hexdigest()
        assert dump_path.read_bytes() == b"{}"
        assert _capture_dump_details_from_error(caught.value) == {
            "filename": "dump.json",
            "local_path": str(dump_path),
            "backup_format": "json",
            "size_bytes": 2,
            "checksum_sha256": expected_checksum,
        }
        message = str(caught.value)
        assert "project hash unavailable" not in message
        assert isinstance(caught.value.__cause__, BackupConfigurationError)
        assert "not restore-eligible" in message
        assert "Remove it manually" in message
        assert "now-empty snapshot directory" in message
        assert snapshot.status == "failed"
        assert snapshot.failure_note == (
            "snapshot preparation failed: database dump metadata recording failed"
        )
        assert "project hash unavailable" not in snapshot.failure_note
        create_artifact.assert_not_called()

    def test_resume_retry_reports_retained_dump_refusal(self, tmp_path: Path) -> None:
        root = tmp_path / "snap"
        dump_path = root / "database" / "dump.json"
        dump_path.parent.mkdir(parents=True)
        dump_path.write_bytes(b"{}")
        snapshot = _snapshot(
            status="failed",
            local_root_path=str(root),
            failure_note="snapshot preparation failed: hash unavailable",
        )
        with (
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_capture_resume_policy",
                return_value=_policy(),
            ),
            patch(
                "quickscale_core.dr_engine._policy._validate_policy_snapshot_internal",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._capture._get_resume_media_issue",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="local",
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_lock_directory",
                return_value=tmp_path,
            ),
            patch(
                "quickscale_core.dr_engine._lock._backup_creation_lock",
                return_value=nullcontext(),
            ),
            patch("quickscale_core.dr_engine.persistence.refresh_snapshot"),
            patch(
                "quickscale_core.dr_engine._policy._load_active_policy_snapshot",
                return_value=_policy(),
            ),
            patch("django.utils.timezone.now", return_value=_NOW),
            patch("django.db", _db()),
        ):
            report = _adapter.capture_snapshot(
                trigger="manual", resume_snapshot_id="snap-001"
            )

        assert report["capture_outcome"] == "failed"
        assert "capture a new snapshot instead" in report["capture_failure"]
        assert (
            "before a readable database dump was retained"
            not in report["capture_failure"]
        )
        assert dump_path.read_bytes() == b"{}"

    def test_resume_new_artifact_metadata_failure_withholds_unclassified_error(
        self, tmp_path: Path
    ) -> None:
        snapshot = _snapshot(local_root_path=str(tmp_path / "snap"))
        database_directory = tmp_path / "snap" / "database"
        database_directory.mkdir(parents=True)
        dump_path = database_directory / "dump.json"

        def _write_dump(*args: object, **kwargs: object) -> tuple[object, ...]:
            del args, kwargs
            dump_path.write_text("{}")
            return (dump_path, "json", dump_path.name, None, None, None, None)

        with (
            patch("django.db", _db()),
            patch(
                "quickscale_core.dr_engine._metadata._collect_source_purge_history",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._metadata._create_database_dump",
                side_effect=_write_dump,
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_versions",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_migration_hashes",
                side_effect=OSError("raw fs detail"),
            ),
            patch("django.get_version", return_value="5.2"),
            patch("django.conf.settings", SimpleNamespace(QS_APP_VERSION="dev")),
            patch("quickscale_core.dr_engine.persistence.save_snapshot"),
            patch(
                "quickscale_core.dr_engine.persistence.create_artifact"
            ) as create_artifact,
        ):
            with pytest.raises(
                BackupConfigurationError, match="metadata recording failed"
            ) as caught:
                _capture._resume_new_artifact(
                    snapshot,
                    database_directory,
                    engine="django.db.backends.sqlite3",
                    database_name="db",
                    resolved_policy=_policy(),
                    shell_runner=None,
                    initiated_by=None,
                    trigger="manual",
                    now=_NOW,
                    backup_connection=MagicMock(),
                )

        assert "raw fs detail" not in str(caught.value)
        assert isinstance(caught.value.__cause__, OSError)
        stage = _capture_failure_stage_from_error(caught.value)
        assert stage is not None
        assert "database dump metadata failed" in stage
        assert "Remove it manually" in stage
        assert "raw fs detail" not in stage
        assert _capture_dump_details_from_error(caught.value) == {
            "filename": "dump.json",
            "local_path": str(dump_path),
            "backup_format": "json",
            "size_bytes": 2,
            "checksum_sha256": hashlib.sha256(b"{}").hexdigest(),
        }
        assert dump_path.read_bytes() == b"{}"
        assert snapshot.failure_note == (
            "snapshot preparation failed: database dump metadata recording failed"
        )
        report = _report.build_backup_snapshot_report(snapshot, now=_NOW)
        assert "raw fs detail" not in report["failure_note"]
        create_artifact.assert_not_called()

    def test_resume_metadata_failure_report_withholds_raw_diagnostics(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path / "snap"
        database_directory = root / "database"
        database_directory.mkdir(parents=True)
        dump_path = database_directory / "dump.json"
        snapshot = _snapshot(status="pending", local_root_path=str(root))

        def _write_dump(*args: object, **kwargs: object) -> tuple[object, ...]:
            del args, kwargs
            dump_path.write_text("{}")
            return (dump_path, "json", dump_path.name, None, None, None, None)

        with (
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_capture_resume_policy",
                return_value=_policy(),
            ),
            patch(
                "quickscale_core.dr_engine._policy._validate_policy_snapshot_internal",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._capture._get_resume_media_issue",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="local",
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_lock_directory",
                return_value=tmp_path,
            ),
            patch(
                "quickscale_core.dr_engine._lock._backup_creation_lock",
                return_value=nullcontext(),
            ),
            patch("quickscale_core.dr_engine.persistence.refresh_snapshot"),
            patch(
                "quickscale_core.dr_engine._policy._load_active_policy_snapshot",
                return_value=_policy(),
            ),
            patch("django.utils.timezone.now", return_value=_NOW),
            patch("django.db", _db()),
            patch(
                "quickscale_core.dr_engine._metadata._source_database_identity",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_source_purge_history",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._metadata._create_database_dump",
                side_effect=_write_dump,
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_versions",
                return_value={},
            ),
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_migration_hashes",
                side_effect=BackupConfigurationError(
                    "[Errno 13] Permission denied: '/srv/app/migrations'"
                ),
            ),
            patch("django.get_version", return_value="5.2"),
            patch("django.conf.settings", SimpleNamespace(QS_APP_VERSION="dev")),
            patch(
                "quickscale_core.dr_engine.persistence.create_artifact"
            ) as create_artifact,
            patch("quickscale_core.dr_engine.persistence.save_snapshot"),
        ):
            report = _adapter.capture_snapshot(
                trigger="manual", resume_snapshot_id="snap-001"
            )

        assert report["capture_outcome"] == "failed"
        assert "Permission denied" not in report["capture_failure"]
        assert "/srv/app/migrations" not in report["capture_failure"]
        assert "Remove it manually" in report["capture_failure"]
        assert report["authoritative_dump"]["status"] == "unrecorded"
        assert report["authoritative_dump"]["local_path"] == str(dump_path)
        assert dump_path.read_bytes() == b"{}"
        create_artifact.assert_not_called()

    def test_resume_success_reuses_valid_dump_and_clears_failure_state(
        self, tmp_path: Path
    ) -> None:
        dump = tmp_path / "snap" / "database" / "dump.json"
        dump.parent.mkdir(parents=True)
        dump.write_text("{}")
        artifact = _artifact(
            local_path=str(dump),
            status="failed",
            checksum_sha256="checksum",
            size_bytes=2,
            metadata_json={
                "source_database_identity": {"name": "recorded"},
                "source_purge_history": [],
            },
        )
        snapshot = _snapshot(
            status="failed",
            local_root_path=str(tmp_path / "snap"),
            authoritative_dump=artifact,
            failure_note="old failure",
            child_descriptors_json={"database": {"status": "failed"}, "sidecars": {}},
        )
        with (
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_capture_resume_policy",
                return_value=_policy(),
            ),
            patch(
                "quickscale_core.dr_engine._policy._validate_policy_snapshot_internal",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_lock_directory",
                return_value=tmp_path,
            ),
            patch(
                "quickscale_core.dr_engine._lock._backup_creation_lock",
                return_value=nullcontext(),
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="local",
            ),
            patch("quickscale_core.dr_engine.persistence.refresh_snapshot"),
            patch("django.db", _db()),
            patch(
                "quickscale_core.dr_engine._primitives._compute_sha256",
                return_value="checksum",
            ),
            patch(
                "quickscale_core.dr_engine._capture._collect_local_backup_validation_issues",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_database_descriptor",
                return_value={"status": "ready"},
            ),
            patch(
                "quickscale_core.dr_engine.persistence.save_artifact"
            ) as save_artifact,
            patch(
                "quickscale_core.dr_engine.persistence.save_snapshot"
            ) as save_snapshot,
            patch(
                "quickscale_core.dr_engine._capture._complete_capture_after_dump",
                return_value=artifact,
            ) as complete,
        ):
            result = _capture.create_backup(
                policy=_policy(), now=_NOW, resume_snapshot_id="snap-001"
            )

        assert result is artifact
        assert artifact.status == "ready"
        save_artifact.assert_called_once_with(
            artifact, update_fields=["status", "updated_at"]
        )
        assert save_snapshot.call_args_list[0] == call(
            snapshot,
            update_fields=[
                "authoritative_dump",
                "child_descriptors_json",
                "updated_at",
            ],
        )
        complete.assert_called_once()

    @pytest.mark.parametrize(
        ("snapshot_status", "message"),
        [("deleted", "already been deleted"), ("ready", "already complete")],
    )
    def test_resume_rejects_terminal_snapshots_without_lock_or_dump(
        self, snapshot_status: str, message: str
    ) -> None:
        snapshot = _snapshot(
            status=snapshot_status, authoritative_dump=_artifact(status="ready")
        )
        with (
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine._paths._build_snapshot_capture_resume_policy",
                return_value=_policy(),
            ),
            patch(
                "quickscale_core.dr_engine._policy._validate_policy_snapshot_internal",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._paths._snapshot_capture_is_complete",
                side_effect=lambda item: item.status == "ready",
            ),
            patch(
                "quickscale_core.dr_engine._metadata._get_source_environment",
                return_value="local",
            ),
            patch("quickscale_core.dr_engine._lock._backup_creation_lock") as lock,
        ):
            with pytest.raises(BackupError, match=message):
                _capture.create_backup(
                    policy=_policy(), resume_snapshot_id="snap-001", now=_NOW
                )

        lock.assert_not_called()

    def test_private_remote_upload_failure_marks_both_records_and_skips_sidecars(
        self, tmp_path: Path
    ) -> None:
        artifact = _artifact(local_path=str(tmp_path / "dump.json"))
        snapshot = _snapshot(
            remote_root_key="snapshots/snap-001", authoritative_dump=artifact
        )
        descriptors = {
            "database": {"relative_path": "database/dump.json"},
            "sidecars": {},
        }
        sidecars = MagicMock()
        with (
            patch(
                "quickscale_core.dr_engine._remote._upload_snapshot_child_to_private_remote",
                side_effect=BackupError("offline"),
            ),
            patch(
                "quickscale_core.dr_engine._state._mark_remote_upload_failure"
            ) as mark_artifact,
            patch(
                "quickscale_core.dr_engine._state._mark_snapshot_failed"
            ) as mark_snapshot,
            patch(
                "quickscale_core.dr_engine._sidecar._capture_snapshot_sidecars",
                sidecars,
            ),
            patch("quickscale_core.dr_engine._prune.prune_expired_backups") as prune,
        ):
            with pytest.raises(BackupError, match="offline"):
                _capture._complete_capture_after_dump(
                    artifact,
                    snapshot,
                    resolved_policy=_policy(target_mode="private_remote"),
                    local_path=tmp_path / "dump.json",
                    remote_uploader=MagicMock(),
                    remote_deleter=None,
                    child_descriptors_json=descriptors,
                    previous_failure_note="",
                    now=_NOW,
                )

        assert descriptors["database"]["status"] == "failed"
        assert descriptors["database"]["error"] == "offline"
        mark_artifact.assert_called_once()
        mark_snapshot.assert_called_once()
        sidecars.assert_not_called()
        prune.assert_not_called()


class TestReportsAndProvenance:
    def _complete_snapshot(self, root: Path) -> SimpleNamespace:
        artifact_path = root / "database" / "dump.json"
        artifact_path.parent.mkdir(parents=True)
        artifact_path.write_text("payload")
        artifact = _artifact(
            local_path=str(artifact_path),
            status="ready",
            checksum_sha256="checksum",
            size_bytes=7,
        )
        sidecars: dict[str, dict[str, object]] = {}
        payloads: dict[str, dict[str, object]] = {
            "media-sync-manifest.json": {
                "status": "ready",
                "project_slug": "demo",
                "source_environment": "local",
                "captured_at": "t",
            },
            "env-var-manifest.json": {
                "status": "ready",
                "project_slug": "demo",
                "source_environment": "local",
                "captured_at": "t",
            },
            "release-metadata.json": {
                "status": "ready",
                "project_slug": "demo",
                "source_environment": "local",
                "captured_at": "t",
                "app_version": "1",
                "django_version": "5",
                "module_versions": {},
                "git_sha": "sha",
            },
            "promotion-verification.json": {
                "status": "reserved",
                "project_slug": "demo",
                "source_environment": "local",
                "captured_at": "t",
            },
        }
        for filename, payload in payloads.items():
            (root / filename).write_text(json.dumps(payload))
            sidecars[filename] = {
                "kind": "sidecar",
                "status": "ready",
                "local_path": str(root / filename),
                "metadata": {"manifest_status": payload["status"]},
            }
        return _snapshot(
            status="ready",
            local_root_path=str(root),
            authoritative_dump=artifact,
            child_descriptors_json={
                "database": {"status": "ready", "relative_path": "database/dump.json"},
                "sidecars": sidecars,
            },
        )

    def test_full_contract_reports_complete_and_consistent_provenance(
        self, tmp_path: Path
    ) -> None:
        snapshot = self._complete_snapshot(tmp_path)
        contract = _report._build_snapshot_full_backup_contract(snapshot, now=_NOW)

        assert contract["status"] == "complete"
        assert contract["completeness"]["status"] == "complete"
        assert contract["provenance"]["status"] == "consistent"
        assert contract["provenance"]["project_slug"] == "demo"
        assert contract["provenance"]["source_environment"] == "local"
        assert contract["provenance"]["release"]["git_sha"] == "sha"

        (tmp_path / "env-var-manifest.json").write_text(
            json.dumps(
                {
                    "status": "ready",
                    "project_slug": "other",
                    "source_environment": "local",
                }
            )
        )
        changed = _report._build_snapshot_full_backup_contract(snapshot, now=_NOW)
        assert changed["provenance"]["status"] == "inconsistent"
        assert any(
            "project_slug is inconsistent" in issue
            for issue in changed["provenance"]["issues"]
        )

    def test_full_contract_reports_dump_vintage_over_recaptured_sidecar(
        self, tmp_path: Path
    ) -> None:
        # A snapshot resume reuses the original dump but recaptures the release
        # sidecar, so the sidecar can record the newer modules while the dump
        # records the vintage its schema was captured under.
        snapshot = self._complete_snapshot(tmp_path)
        snapshot.authoritative_dump.metadata_json = {
            "module_versions": {"quickscale_modules_backups": "1.0"},
            "migration_hashes": {
                "quickscale_modules_backups": {"0001_initial.py": "hash-dump"},
            },
        }
        (tmp_path / "release-metadata.json").write_text(
            json.dumps(
                {
                    "status": "ready",
                    "project_slug": "demo",
                    "source_environment": "local",
                    "captured_at": "t",
                    "app_version": "2",
                    "django_version": "5",
                    "module_versions": {"quickscale_modules_backups": "2.0"},
                    "git_sha": "sha",
                }
            )
        )

        contract = _report._build_snapshot_full_backup_contract(snapshot, now=_NOW)

        assert contract["provenance"]["authoritative_dump"]["module_versions"] == {
            "quickscale_modules_backups": "1.0"
        }
        assert contract["provenance"]["authoritative_dump"]["migration_hashes"] == {
            "quickscale_modules_backups": {"0001_initial.py": "hash-dump"}
        }
        assert contract["provenance"]["release"]["module_versions"] == {
            "quickscale_modules_backups": "2.0"
        }

    def test_report_contains_children_requested_payloads_and_load_errors(
        self, tmp_path: Path
    ) -> None:
        artifact = _artifact(local_path=str(tmp_path / "dump.json"), status="ready")
        snapshot = _snapshot(
            status="ready",
            local_root_path=str(tmp_path),
            authoritative_dump=artifact,
            child_descriptors_json={
                "database": {"status": "ready"},
                "sidecars": {
                    "env.json": {
                        "kind": "env",
                        "status": "ready",
                        "metadata": {"manifest_status": "ready"},
                    }
                },
            },
        )
        with (
            patch(
                "quickscale_core.dr_engine._report._build_snapshot_full_backup_contract",
                return_value={"status": "complete"},
            ),
            patch(
                "quickscale_core.dr_engine._sidecar._load_snapshot_sidecar_payload",
                side_effect=[{"name": "ok"}, BackupError("bad json")],
            ) as load,
        ):
            report = _report.build_backup_snapshot_report(
                snapshot,
                now=_NOW,
                sidecar_payloads=("env.json", "env.json", "bad.json"),
            )

        assert report["status"] == "ready"
        assert report["full_backup"] == {"status": "complete"}
        assert report["sidecar_payloads"] == {"env.json": {"name": "ok"}}
        assert report["sidecar_payload_errors"] == {"bad.json": "bad json"}
        assert load.call_count == 2

    def test_report_verification_absence_classification(self, tmp_path: Path) -> None:
        """Genuine verification absence is empty; recorded absence errors."""
        from quickscale_core.dr_engine._errors import BackupSidecarNotFoundError

        artifact = _artifact(local_path=str(tmp_path / "dump.json"), status="ready")
        filename = "promotion-verification.json"

        def _build(snapshot: object) -> dict[str, object]:
            with (
                patch(
                    "quickscale_core.dr_engine._report"
                    "._build_snapshot_full_backup_contract",
                    return_value={"status": "complete"},
                ),
                patch(
                    "quickscale_core.dr_engine._sidecar._load_snapshot_sidecar_payload",
                    side_effect=BackupSidecarNotFoundError(
                        f"Snapshot sidecar not found: {filename}"
                    ),
                ),
            ):
                return _report.build_backup_snapshot_report(
                    snapshot,
                    now=_NOW,
                    sidecar_payloads=(filename,),
                )

        absent_snapshot = _snapshot(
            status="ready",
            local_root_path=str(tmp_path),
            authoritative_dump=artifact,
            child_descriptors_json={"sidecars": {}},
        )
        absent = _build(absent_snapshot)
        assert filename not in absent["sidecar_payloads"]
        assert filename not in absent["sidecar_payload_errors"]

        recorded_snapshot = _snapshot(
            status="ready",
            local_root_path=str(tmp_path),
            authoritative_dump=artifact,
            child_descriptors_json={
                "sidecars": {filename: {"checksum_sha256": "recorded-checksum"}}
            },
        )
        recorded = _build(recorded_snapshot)
        assert filename not in recorded["sidecar_payloads"]
        assert (
            "recorded local generation" in recorded["sidecar_payload_errors"][filename]
        )

    def test_report_wrapper_resolves_snapshot_and_preserves_call_contract(self) -> None:
        snapshot = _snapshot()
        with (
            patch(
                "quickscale_core.dr_engine._state.get_backup_snapshot",
                return_value=snapshot,
            ) as get_snapshot,
            patch(
                "quickscale_core.dr_engine._report.build_backup_snapshot_report",
                return_value={"snapshot_id": "snap-001"},
            ) as builder,
        ):
            result = _report.report_backup_snapshot(
                "snap-001", now=_NOW, sidecar_payloads=("env.json",)
            )

        assert result == {"snapshot_id": "snap-001"}
        get_snapshot.assert_called_once_with("snap-001")
        builder.assert_called_once_with(
            snapshot, now=_NOW, sidecar_payloads=("env.json",)
        )


class TestPruneAndDelete:
    @pytest.fixture(autouse=True)
    def _inject_catalog_boundary(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Inject the shared catalog boundary into pure-mock prune tests."""
        from quickscale_core.dr_engine import _lock

        @contextmanager
        def lease(*_args: object, **_kwargs: object) -> object:
            yield object()

        monkeypatch.setattr(_lock, "catalog_maintenance_lease", lease)

    def test_prune_refuses_before_reads_when_the_boundary_is_busy(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from quickscale_core.dr_engine import _lock
        from quickscale_core.dr_engine._lock import BackupLockError

        def busy(*_args: object, **_kwargs: object) -> object:
            raise BackupLockError("backup maintenance is busy")

        monkeypatch.setattr(_lock, "catalog_maintenance_lease", busy)
        with (
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_snapshots"
            ) as snapshots,
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_unlinked_artifacts"
            ) as artifacts,
        ):
            for dry_run in (True, False):
                with pytest.raises(BackupLockError, match="backup maintenance is busy"):
                    _prune.prune_expired_backups(
                        policy=_policy(),
                        now=_NOW,
                        dry_run=dry_run,
                    )

        snapshots.assert_not_called()
        artifacts.assert_not_called()

    def test_prune_orphan_delete_reuses_the_held_boundary(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from quickscale_core.dr_engine import _lock

        entered: list[str] = []

        @contextmanager
        def counting(*_args: object, **_kwargs: object) -> object:
            entered.append("enter")
            try:
                yield object()
            finally:
                entered.append("exit")

        monkeypatch.setattr(_lock, "catalog_maintenance_lease", counting)
        orphan = _artifact(deleted_at=None)
        with (
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_snapshots",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_unlinked_artifacts",
                return_value=[orphan],
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_snapshot",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_artifact",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_retained_snapshots",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._state._get_authoritative_snapshot_for_artifact",
                return_value=None,
            ),
            patch("quickscale_core.dr_engine.persistence.save_artifact"),
            patch("django.utils.timezone.now", return_value=_NOW),
        ):
            assert _prune.prune_expired_backups(policy=_policy(), now=_NOW) == 1

        assert entered == ["enter", "exit"]
        assert orphan.status == "deleted"

    def test_prune_protects_actively_restoring_unlinked_artifact(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        claimed = _artifact(pk=41, status="restoring")
        plain = _artifact(pk=42, status="pending")
        tombstoned = _artifact(pk=43, status="deleted")
        with (
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_unlinked_artifacts",
                return_value=[claimed, plain, tombstoned],
            ),
            patch(
                "quickscale_core.dr_engine._restore_boundary."
                "artifact_storage_owner_is_foreign",
                return_value=False,
            ),
        ):
            eligible = _prune._eligible_expired_artifacts(_NOW)

        assert eligible == [plain, tombstoned]

    def test_delete_unlinked_refuses_busy_owner_before_tombstone(
        self, tmp_path: Path
    ) -> None:
        from quickscale_core.dr_engine._lock import BackupLockError

        local_path = tmp_path / "owner-busy.dump"
        local_path.write_text("dump")
        artifact = _artifact(local_path=str(local_path), remote_key="busy-key")
        with (
            patch(
                "quickscale_core.dr_engine._state._get_authoritative_snapshot_for_artifact",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine._restore_boundary.storage_owner_boundary_lease",
                side_effect=BackupLockError("owner busy"),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.save_artifact"
            ) as save_artifact,
        ):
            with pytest.raises(BackupLockError, match="owner busy"):
                _prune.delete_artifact_files(artifact, policy=_policy())

        save_artifact.assert_not_called()
        assert artifact.status == "pending"
        assert local_path.exists()

    def test_delete_linked_snapshot_removes_files_remote_keys_and_marks_children(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path / "snap"
        root.mkdir()
        dump = root / "database.dump"
        dump.write_text("dump")
        artifact = _artifact(local_path=str(dump), remote_key="z-key")
        snapshot = _snapshot(
            local_root_path=str(root),
            authoritative_dump=artifact,
            child_descriptors_json={
                "database": {"remote_key": "b-key", "status": "ready"},
                "sidecars": {"env": {"remote_key": "a-key", "status": "ready"}},
            },
        )
        deleter = MagicMock()
        with (
            patch(
                "quickscale_core.dr_engine._state._get_authoritative_snapshot_for_artifact",
                return_value=snapshot,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.save_snapshot"
            ) as save_snapshot,
            patch(
                "quickscale_core.dr_engine.persistence.save_artifact"
            ) as save_artifact,
        ):
            _prune.delete_artifact_files(
                artifact, policy=_policy(), remote_deleter=deleter
            )

        assert not root.exists()
        assert not dump.exists()
        assert [item.args[0] for item in deleter.call_args_list] == [
            "a-key",
            "b-key",
            "z-key",
        ]
        assert snapshot.status == "deleted"
        assert snapshot.child_descriptors_json["database"]["status"] == "deleted"
        assert snapshot.child_descriptors_json["sidecars"]["env"]["status"] == "deleted"
        save_snapshot.assert_called_once()
        save_artifact.assert_called_once_with(
            artifact, update_fields=["status", "deleted_at", "updated_at"]
        )
        assert artifact.status == "deleted"
        assert artifact.deleted_at is not None

    def test_delete_unlinked_artifact_removes_local_and_remote_files(
        self, tmp_path: Path
    ) -> None:
        local_path = tmp_path / "orphan.dump"
        local_path.write_text("dump")
        artifact = _artifact(local_path=str(local_path), remote_key="orphan-key")
        deleter = MagicMock()
        with (
            patch(
                "quickscale_core.dr_engine._state._get_authoritative_snapshot_for_artifact",
                return_value=None,
            ),
            patch("quickscale_core.dr_engine.persistence.save_artifact"),
        ):
            _prune.delete_artifact_files(
                artifact, policy=_policy(), remote_deleter=deleter
            )

        assert not local_path.exists()
        deleter.assert_called_once_with("orphan-key", _policy())

    def test_prune_skips_pinned_snapshot_then_deletes_snapshot_and_orphan_in_order(
        self,
    ) -> None:
        pinned = _snapshot(
            snapshot_id="pinned", has_active_rollback_pin=lambda now=None: True
        )
        expired = _snapshot(
            snapshot_id="expired",
            has_active_rollback_pin=lambda now=None: False,
            child_descriptors_json={
                "database": {"remote_key": "snapshots/expired/database.dump"}
            },
        )
        expired.authoritative_dump = _artifact(deleted_at=None)
        orphan = _artifact(deleted_at=None)
        events: list[str] = []
        with (
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_snapshots",
                return_value=iter([pinned, expired]),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_unlinked_artifacts",
                return_value=iter([orphan]),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_snapshot",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_artifact",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_retained_snapshots",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._remote._delete_snapshot_storage",
                side_effect=lambda *_args, **_kwargs: events.append("snapshot"),
            ),
            patch(
                "quickscale_core.dr_engine._prune._delete_artifact_files_under_lease",
                side_effect=lambda *_args, **_kwargs: events.append("orphan"),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.save_snapshot",
                side_effect=lambda *_args, **_kwargs: events.append("save-snapshot"),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.save_artifact",
                side_effect=lambda *_args, **_kwargs: events.append("save-artifact"),
            ),
            patch("django.utils.timezone.now", return_value=_NOW),
        ):
            count = _prune.prune_expired_backups(policy=_policy(), now=_NOW)

        assert count == 2
        assert events == [
            "save-snapshot",
            "snapshot",
            "save-artifact",
            "save-artifact",
            "orphan",
            "save-artifact",
        ]
        assert pinned.status == "pending"
        assert expired.status == "deleted"
        assert orphan.status == "deleted"
        assert expired.authoritative_dump.status == "deleted"

    def test_prune_dry_run_counts_without_writing(self) -> None:
        expired = _snapshot(
            snapshot_id="expired", has_active_rollback_pin=lambda now=None: False
        )
        pinned = _snapshot(
            snapshot_id="pinned", has_active_rollback_pin=lambda now=None: True
        )
        orphan = _artifact(deleted_at=None)
        with (
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_snapshots",
                return_value=iter([expired, pinned]),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_unlinked_artifacts",
                return_value=iter([orphan]),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_snapshot",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_artifact",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_retained_snapshots",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._remote._delete_snapshot_storage"
            ) as delete_storage,
            patch(
                "quickscale_core.dr_engine._prune._delete_artifact_files_under_lease"
            ) as delete_files,
            patch(
                "quickscale_core.dr_engine.persistence.save_snapshot"
            ) as save_snapshot,
            patch(
                "quickscale_core.dr_engine.persistence.save_artifact"
            ) as save_artifact,
        ):
            count = _prune.prune_expired_backups(
                policy=_policy(), now=_NOW, dry_run=True
            )

        assert count == 2
        delete_storage.assert_not_called()
        delete_files.assert_not_called()
        save_snapshot.assert_not_called()
        save_artifact.assert_not_called()
        assert expired.status == "pending"
        assert orphan.status == "pending"

    def test_prune_dry_run_does_not_reconcile_default_policy(self) -> None:
        with (
            patch(
                "quickscale_core.dr_engine.persistence.settings_policy_snapshot",
                return_value=_policy(),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.has_any_policy",
                return_value=True,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.ensure_default_policy"
            ) as ensure_default,
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_snapshots",
                return_value=iter([]),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_unlinked_artifacts",
                return_value=iter([]),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_snapshot",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_artifact",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_retained_snapshots",
                return_value=[],
            ),
            patch("django.utils.timezone.now", return_value=_NOW),
        ):
            assert _prune.prune_expired_backups(now=_NOW, dry_run=True) == 0
            ensure_default.assert_not_called()

            assert _prune.prune_expired_backups(now=_NOW) == 0
            ensure_default.assert_called_once_with()

    def test_prune_ignores_a_dump_with_no_catalog_row(self, tmp_path: Path) -> None:
        root = tmp_path / "snap-001"
        dump_path = root / "database" / "dump.json"
        dump_path.parent.mkdir(parents=True)
        dump_path.write_bytes(b"{}")
        expected_checksum = hashlib.sha256(b"{}").hexdigest()
        # The actual state a metadata failure leaves behind once expired:
        # a failed snapshot row with no linked dump whose root retains the
        # uncataloged dump. Prune must skip it, not refuse the whole pass.
        failed_snapshot = _snapshot(
            snapshot_id="snap-001",
            status="failed",
            local_root_path=str(root),
            failure_note="snapshot preparation failed: hash unavailable",
            has_active_rollback_pin=lambda now=None: False,
        )
        orphan = _artifact(deleted_at=None)
        with (
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_snapshots",
                return_value=[failed_snapshot],
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_unlinked_artifacts",
                return_value=[orphan],
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_snapshot",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_artifact",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_retained_snapshots",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._remote._delete_snapshot_storage"
            ) as delete_storage,
            patch(
                "quickscale_core.dr_engine._state._get_authoritative_snapshot_for_artifact",
                return_value=None,
            ),
            patch("quickscale_core.dr_engine.persistence.save_snapshot"),
            patch("quickscale_core.dr_engine.persistence.save_artifact"),
            patch("django.utils.timezone.now", return_value=_NOW),
        ):
            assert (
                _prune.prune_expired_backups(policy=_policy(), now=_NOW, dry_run=True)
                == 1
            )
            assert _prune.prune_expired_backups(policy=_policy(), now=_NOW) == 1

        delete_storage.assert_not_called()
        assert orphan.status == "deleted"
        assert failed_snapshot.status == "failed"
        assert dump_path.read_bytes() == b"{}"
        assert hashlib.sha256(dump_path.read_bytes()).hexdigest() == expected_checksum

    def test_prune_uses_retention_cutoff_and_does_not_delete_pinned_remote(
        self,
    ) -> None:
        pinned = _snapshot(has_active_rollback_pin=lambda now=None: True)
        with (
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_snapshots",
                return_value=iter([pinned]),
            ) as snapshots,
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_unlinked_artifacts",
                return_value=iter([]),
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_snapshot",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_artifact",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_retained_snapshots",
                return_value=[],
            ),
            patch("django.utils.timezone.now", return_value=_NOW),
        ):
            assert (
                _prune.prune_expired_backups(policy=_policy(retention_days=9), now=_NOW)
                == 0
            )

        snapshots.assert_called_once_with(_NOW - timedelta(days=9))

    def test_prune_keeps_the_newest_live_snapshot_and_its_dump(self) -> None:
        newest = _snapshot(
            pk=9,
            snapshot_id="newest",
            has_active_rollback_pin=lambda now=None: False,
        )
        newest_dump = _artifact(pk=90, deleted_at=None)
        newest.authoritative_dump = newest_dump
        newest.authoritative_dump_id = 90
        expired = _snapshot(
            pk=3,
            snapshot_id="expired",
            has_active_rollback_pin=lambda now=None: False,
            child_descriptors_json={
                "database": {"remote_key": "snapshots/expired/database.dump"}
            },
        )
        expired.authoritative_dump = _artifact(pk=30, deleted_at=None)
        with (
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_snapshots",
                return_value=[expired, newest],
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_unlinked_artifacts",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_snapshot",
                return_value=newest,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_artifact",
                return_value=newest_dump,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_retained_snapshots",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._state._get_authoritative_snapshot_for_artifact",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine._remote._delete_snapshot_storage"
            ) as delete_storage,
            patch(
                "quickscale_core.dr_engine.persistence.save_snapshot"
            ) as save_snapshot,
            patch(
                "quickscale_core.dr_engine.persistence.save_artifact"
            ) as save_artifact,
            patch("django.utils.timezone.now", return_value=_NOW),
        ):
            dry_run_count = _prune.prune_expired_backups(
                policy=_policy(), now=_NOW, dry_run=True
            )
            count = _prune.prune_expired_backups(policy=_policy(), now=_NOW)

        assert dry_run_count == 1
        assert count == 1
        assert expired.status == "deleted"
        assert newest.status == "pending"
        assert newest_dump.status == "pending"
        assert expired.authoritative_dump.status == "deleted"
        delete_storage.assert_called_once()
        save_snapshot.assert_called_once()
        save_artifact.assert_called_once()

    def test_prune_keeps_an_older_complete_snapshot_when_a_newer_capture_failed(
        self,
    ) -> None:
        complete = _snapshot(
            pk=3,
            snapshot_id="older-complete",
            status="ready",
            has_active_rollback_pin=lambda now=None: False,
        )
        complete_dump = _artifact(pk=30, deleted_at=None)
        complete.authoritative_dump = complete_dump
        complete.authoritative_dump_id = 30
        failed = _snapshot(
            pk=9,
            snapshot_id="newer-failed",
            status="failed",
            has_active_rollback_pin=lambda now=None: False,
        )
        failed_dump = _artifact(pk=90, deleted_at=None)
        failed.authoritative_dump = failed_dump
        failed.authoritative_dump_id = 90
        oldest = _snapshot(
            pk=1,
            snapshot_id="oldest-expired",
            has_active_rollback_pin=lambda now=None: False,
            child_descriptors_json={
                "database": {"remote_key": "snapshots/oldest/database.dump"}
            },
        )
        oldest.authoritative_dump = _artifact(pk=10, deleted_at=None)
        with (
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_snapshots",
                return_value=[oldest, complete, failed],
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_expired_unlinked_artifacts",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_snapshot",
                return_value=complete,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.get_newest_live_artifact",
                return_value=failed_dump,
            ),
            patch(
                "quickscale_core.dr_engine.persistence.iter_retained_snapshots",
                return_value=[],
            ),
            patch(
                "quickscale_core.dr_engine._state._get_authoritative_snapshot_for_artifact",
                return_value=failed,
            ),
            patch(
                "quickscale_core.dr_engine._remote._delete_snapshot_storage"
            ) as delete_storage,
            patch(
                "quickscale_core.dr_engine.persistence.save_snapshot"
            ) as save_snapshot,
            patch(
                "quickscale_core.dr_engine.persistence.save_artifact"
            ) as save_artifact,
            patch("django.utils.timezone.now", return_value=_NOW),
        ):
            dry_run_count = _prune.prune_expired_backups(
                policy=_policy(), now=_NOW, dry_run=True
            )
            count = _prune.prune_expired_backups(policy=_policy(), now=_NOW)

        assert dry_run_count == 1
        assert count == 1
        assert oldest.status == "deleted"
        assert complete.status == "ready"
        assert failed.status == "failed"
        assert complete_dump.status == "pending"
        assert failed_dump.status == "pending"
        delete_storage.assert_called_once()
        save_snapshot.assert_called_once()
        save_artifact.assert_called_once()


class TestMediaCaptureContract:
    def _media_payload_path(self, root: Path) -> Path:
        return root / "media-sync-manifest.json"

    def test_version_two_manifest_requires_a_captured_media_set(
        self, tmp_path: Path
    ) -> None:
        snapshot = TestReportsAndProvenance()._complete_snapshot(tmp_path)
        self._media_payload_path(tmp_path).write_text(
            json.dumps(
                {
                    "manifest_version": 2,
                    "status": "ready",
                    "project_slug": "demo",
                    "source_environment": "local",
                    "captured_at": "t",
                    "inventory": [],
                }
            )
        )

        contract = _report._build_snapshot_full_backup_contract(snapshot, now=_NOW)

        assert contract["completeness"]["status"] == "incomplete"
        assert any(
            "media manifest records no complete captured media set" in issue
            for issue in contract["completeness"]["issues"]
        )

    def test_captured_media_with_a_missing_file_is_incomplete(
        self, tmp_path: Path
    ) -> None:
        snapshot = TestReportsAndProvenance()._complete_snapshot(tmp_path)
        self._media_payload_path(tmp_path).write_text(
            json.dumps(
                {
                    "manifest_version": 2,
                    "status": "ready",
                    "project_slug": "demo",
                    "source_environment": "local",
                    "captured_at": "t",
                    "inventory": [{"relative_path": "missing.png"}],
                    "capture": {
                        "status": "captured",
                        "relative_root": "media",
                        "file_count": 1,
                        "total_bytes": 1,
                    },
                }
            )
        )

        contract = _report._build_snapshot_full_backup_contract(snapshot, now=_NOW)

        assert contract["completeness"]["status"] == "incomplete"
        assert any(
            "captured media set: captured media file is missing: missing.png" in issue
            for issue in contract["completeness"]["issues"]
        )

    def test_version_two_manifest_accepts_an_empty_capture(
        self, tmp_path: Path
    ) -> None:
        snapshot = TestReportsAndProvenance()._complete_snapshot(tmp_path)
        self._media_payload_path(tmp_path).write_text(
            json.dumps(
                {
                    "manifest_version": 2,
                    "status": "ready",
                    "project_slug": "demo",
                    "source_environment": "local",
                    "captured_at": "t",
                    "inventory": [],
                    "capture": {
                        "status": "empty",
                        "relative_root": "media",
                        "file_count": 0,
                        "total_bytes": 0,
                    },
                }
            )
        )

        contract = _report._build_snapshot_full_backup_contract(snapshot, now=_NOW)

        assert contract["completeness"]["status"] == "complete"
