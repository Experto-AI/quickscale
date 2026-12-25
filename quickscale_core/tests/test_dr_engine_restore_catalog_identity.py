"""Restore catalog-identity preflight tests for the DR engine."""

from __future__ import annotations

from contextlib import ExitStack, contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator
from unittest.mock import MagicMock, patch

import pytest

from quickscale_core.dr_engine import _archive_catalog
from quickscale_core.dr_engine import _restore
from quickscale_core.dr_engine import _primitives as _primitives
from quickscale_core.dr_engine._recovery_compatibility import (
    ResolvedRestoreSource,
    RestoreResult,
)
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked

NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
POSTGRES = "django.db.backends.postgresql"
CATALOG_SCHEMA = "public"
CATALOG_TABLE = "quickscale_backups_backupartifact"
CATALOG_COLUMNS = ("id", "filename", "checksum_sha256")


def _artifact(
    *,
    pk: int = 1,
    filename: str = "capture.dump",
    checksum: str = "a" * 64,
) -> SimpleNamespace:
    return SimpleNamespace(
        pk=pk,
        filename=filename,
        checksum_sha256=checksum,
        size_bytes=len(b"archive bytes"),
        backup_format="pg_dump_custom",
        metadata_json={},
    )


def _require_identity(
    archive: Path,
    *,
    artifact: Any,
    backup_format: str = "pg_dump_custom",
    current_engine: str = POSTGRES,
) -> None:
    _restore._require_archive_catalog_identity(
        archive_path=archive,
        backup_format=backup_format,
        current_engine=current_engine,
        artifact=artifact,
    )


class TestArchiveCatalogIdentityPreflight:
    """The preflight refuses only a provable catalog-identity collision."""

    def test_a_file_backed_source_skips_the_check(self, tmp_path: Path) -> None:
        with patch.object(_archive_catalog, "_archive_table_rows") as reader:
            _require_identity(tmp_path / "dump", artifact=None)

        reader.assert_not_called()

    def test_a_non_postgresql_format_skips_the_check(self, tmp_path: Path) -> None:
        with patch.object(_archive_catalog, "_archive_table_rows") as reader:
            _require_identity(
                tmp_path / "dump",
                artifact=_artifact(),
                backup_format="json",
            )

        reader.assert_not_called()

    def test_a_non_postgresql_engine_skips_the_check(self, tmp_path: Path) -> None:
        with patch.object(_archive_catalog, "_archive_table_rows") as reader:
            _require_identity(
                tmp_path / "dump",
                artifact=_artifact(),
                current_engine="django.db.backends.sqlite3",
            )

        reader.assert_not_called()

    def test_reads_the_catalog_identity_columns(self, tmp_path: Path) -> None:
        with patch.object(
            _archive_catalog,
            "_archive_table_rows",
            return_value=(),
        ) as reader:
            _require_identity(tmp_path / "dump", artifact=_artifact())

        reader.assert_called_once_with(
            tmp_path / "dump",
            CATALOG_SCHEMA,
            CATALOG_TABLE,
            CATALOG_COLUMNS,
        )

    def test_an_unreadable_catalog_refuses(self, tmp_path: Path) -> None:
        with (
            patch.object(_archive_catalog, "_archive_table_rows", return_value=None),
            patch.object(
                _primitives,
                "_get_postgresql_tool_version",
                return_value="pg_restore (PostgreSQL) 18.4",
            ),
        ):
            with pytest.raises(BackupRestoreBlocked, match="could not be read"):
                _require_identity(tmp_path / "dump", artifact=_artifact())

    def test_a_missing_client_keeps_the_installation_diagnostic(
        self, tmp_path: Path
    ) -> None:
        with (
            patch.object(_archive_catalog, "_archive_table_rows", return_value=None),
            patch.object(
                _primitives,
                "_get_postgresql_tool_version",
                side_effect=_primitives._missing_executable_backup_error("pg_restore"),
            ),
        ):
            with pytest.raises(_primitives.BackupError) as excinfo:
                _require_identity(tmp_path / "dump", artifact=_artifact())

        message = str(excinfo.value)
        assert "not installed" in message
        assert "PostgreSQL 18" in message

    def test_a_non_executable_client_keeps_the_restore_error_contract(
        self, tmp_path: Path
    ) -> None:
        with (
            patch.object(_archive_catalog, "_archive_table_rows", return_value=None),
            patch.object(
                _primitives.subprocess,
                "run",
                side_effect=PermissionError("permission denied"),
            ),
        ):
            with pytest.raises(_primitives.BackupError) as excinfo:
                _require_identity(tmp_path / "dump", artifact=_artifact())

        message = str(excinfo.value)
        assert "Unable to execute pg_restore" in message
        assert "PostgreSQL 18" in message

    def test_an_incompatible_client_keeps_the_tooling_diagnostic(
        self, tmp_path: Path
    ) -> None:
        with (
            patch.object(_archive_catalog, "_archive_table_rows", return_value=None),
            patch.object(
                _primitives,
                "_get_postgresql_tool_version",
                return_value="pg_restore (PostgreSQL) 15.9",
            ),
        ):
            with pytest.raises(_primitives.BackupError) as excinfo:
                _require_identity(tmp_path / "dump", artifact=_artifact())

        message = str(excinfo.value)
        assert "PostgreSQL 18" in message
        assert "found major version 15" in message

    def test_a_different_identity_at_the_artifact_key_refuses(
        self, tmp_path: Path
    ) -> None:
        rows = ({"id": "7", "filename": "other.dump", "checksum_sha256": "b" * 64},)
        with patch.object(_archive_catalog, "_archive_table_rows", return_value=rows):
            with pytest.raises(BackupRestoreBlocked) as excinfo:
                _require_identity(
                    tmp_path / "dump",
                    artifact=_artifact(pk=7, filename="trusted.dump"),
                )

        message = str(excinfo.value)
        assert "7" in message
        assert "trusted.dump" in message
        assert "other.dump" in message

    def test_a_multibyte_filename_under_another_key_refuses(
        self, tmp_path: Path
    ) -> None:
        rows = ({"id": "3", "filename": "café.dump", "checksum_sha256": "b" * 64},)
        with patch.object(_archive_catalog, "_archive_table_rows", return_value=rows):
            with pytest.raises(BackupRestoreBlocked, match="different primary key"):
                _require_identity(
                    tmp_path / "dump",
                    artifact=_artifact(pk=7, filename="café.dump"),
                )

    def test_an_artifact_filename_under_another_key_refuses(
        self, tmp_path: Path
    ) -> None:
        rows = ({"id": "3", "filename": "trusted.dump", "checksum_sha256": "b" * 64},)
        with patch.object(_archive_catalog, "_archive_table_rows", return_value=rows):
            with pytest.raises(BackupRestoreBlocked, match="different primary key"):
                _require_identity(
                    tmp_path / "dump",
                    artifact=_artifact(pk=7, filename="trusted.dump"),
                )

    def test_a_same_identity_row_proceeds(self, tmp_path: Path) -> None:
        rows = ({"id": "7", "filename": "trusted.dump", "checksum_sha256": "a" * 64},)
        with patch.object(_archive_catalog, "_archive_table_rows", return_value=rows):
            _require_identity(
                tmp_path / "dump",
                artifact=_artifact(pk=7, filename="trusted.dump"),
            )

    def test_no_matching_row_proceeds(self, tmp_path: Path) -> None:
        rows = ({"id": "3", "filename": "other.dump", "checksum_sha256": "b" * 64},)
        with patch.object(_archive_catalog, "_archive_table_rows", return_value=rows):
            _require_identity(
                tmp_path / "dump",
                artifact=_artifact(pk=7, filename="trusted.dump"),
            )

    def test_an_empty_catalog_proceeds(self, tmp_path: Path) -> None:
        with patch.object(_archive_catalog, "_archive_table_rows", return_value=()):
            _require_identity(
                tmp_path / "dump",
                artifact=_artifact(pk=7, filename="trusted.dump"),
            )

    def test_an_unreadable_primary_key_refuses(self, tmp_path: Path) -> None:
        rows = (
            {
                "id": "not-an-integer",
                "filename": "other.dump",
                "checksum_sha256": "b" * 64,
            },
        )
        with patch.object(_archive_catalog, "_archive_table_rows", return_value=rows):
            with pytest.raises(BackupRestoreBlocked, match="primary key"):
                _require_identity(tmp_path / "dump", artifact=_artifact())


@contextmanager
def _patched_identity_pipeline(
    *,
    rows: tuple[dict[str, str | None], ...] | None,
    dry_run: bool,
) -> Iterator[dict[str, MagicMock]]:
    """Patch the wrapper down to the catalog-identity preflight."""
    execute = MagicMock(
        return_value=RestoreResult(executed=False, dry_run=True, message="validated")
    )
    attempt_builder = MagicMock()
    connection = SimpleNamespace(
        settings={"ENGINE": POSTGRES, "NAME": "target"},
        url=None,
        source="test",
    )
    history = SimpleNamespace(
        history=(),
        cross_database=None,
        source_lost_database=None,
        newest_retained_capture=None,
        refresh=lambda: (),
    )
    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "django.db",
                SimpleNamespace(
                    connections={
                        "default": SimpleNamespace(
                            settings_dict=dict(connection.settings)
                        )
                    }
                ),
            )
        )
        stack.enter_context(
            patch(
                "django.conf.settings",
                SimpleNamespace(DEBUG=True, BASE_DIR=Path("/tmp")),
            )
        )
        stack.enter_context(
            patch.object(
                _restore._persistence,
                "get_authoritative_snapshot_for_artifact",
                return_value=None,
            )
        )
        stack.enter_context(
            patch.object(
                _restore._cross_database,
                "resolve_cross_database_history",
                return_value=history,
            )
        )
        stack.enter_context(
            patch.object(
                _restore._purge_barrier,
                "_require_restore_purge_barrier",
                return_value=SimpleNamespace(replay_history=()),
            )
        )
        stack.enter_context(
            patch.object(
                _restore._connection,
                "resolve_guarded_backup_connection",
                return_value=connection,
            )
        )
        stack.enter_context(patch.object(_restore, "_validated_restore_source"))
        stack.enter_context(
            patch.object(
                _archive_catalog,
                "_archive_table_rows",
                return_value=rows,
            )
        )
        stack.enter_context(
            patch.object(
                _restore,
                "_core_execute_restore_for_resolved_source",
                execute,
            )
        )
        stack.enter_context(
            patch.object(
                _restore._purge_replay,
                "build_restore_attempt",
                attempt_builder,
            )
        )
        stack.enter_context(
            patch.object(
                _restore._metadata,
                "_collect_module_migration_hashes",
                return_value={},
            )
        )
        stack.enter_context(
            patch.object(
                _restore._metadata,
                "_collect_project_migration_hashes",
                return_value={},
            )
        )
        if not dry_run:
            stack.enter_context(
                patch.object(
                    _restore._lock,
                    "catalog_maintenance_lease",
                    side_effect=lambda *_args, **_kwargs: nullcontext(
                        SimpleNamespace(
                            verified_transaction=lambda: nullcontext(object())
                        )
                    ),
                )
            )
            stack.enter_context(patch.object(_restore._lock, "_require_restore_lease"))
        yield {"execute": execute, "attempt_builder": attempt_builder}


@pytest.mark.parametrize("dry_run", [True, False], ids=["dry-run", "executed"])
def test_a_non_executable_client_refuses_before_execution(
    tmp_path: Path, dry_run: bool
) -> None:
    """A version-probe launch failure reaches neither executor nor marker."""
    archive = tmp_path / "capture.dump"
    archive.write_bytes(b"archive bytes")
    artifact = _artifact(pk=7, filename="trusted.dump", checksum="a" * 64)
    source = ResolvedRestoreSource(
        confirmation_value=artifact.filename,
        local_path=archive,
        backup_format="pg_dump_custom",
        artifact=artifact,
    )

    with _patched_identity_pipeline(rows=None, dry_run=dry_run) as mocks:
        with patch.object(
            _primitives.subprocess,
            "run",
            side_effect=PermissionError("permission denied"),
        ):
            with pytest.raises(
                _primitives.BackupError,
                match="Unable to execute pg_restore",
            ):
                _restore._execute_restore_for_resolved_source(
                    source,
                    confirmation=artifact.filename,
                    dry_run=dry_run,
                    allow_production=False,
                    shell_runner=None,
                    allow_restore=True,
                    recovery_point=NOW,
                )

    mocks["execute"].assert_not_called()
    mocks["attempt_builder"].assert_not_called()


@pytest.mark.parametrize("dry_run", [True, False], ids=["dry-run", "executed"])
def test_a_catalog_collision_refuses_before_execution(
    tmp_path: Path, dry_run: bool
) -> None:
    """Both modes refuse before the executor and the replay-marker writer."""
    archive = tmp_path / "capture.dump"
    archive.write_bytes(b"archive bytes")
    artifact = _artifact(pk=7, filename="trusted.dump", checksum="a" * 64)
    source = ResolvedRestoreSource(
        confirmation_value=artifact.filename,
        local_path=archive,
        backup_format="pg_dump_custom",
        artifact=artifact,
    )
    rows = ({"id": "7", "filename": "other.dump", "checksum_sha256": "b" * 64},)

    with _patched_identity_pipeline(rows=rows, dry_run=dry_run) as mocks:
        with pytest.raises(BackupRestoreBlocked, match="different capture"):
            _restore._execute_restore_for_resolved_source(
                source,
                confirmation=artifact.filename,
                dry_run=dry_run,
                allow_production=False,
                shell_runner=None,
                allow_restore=True,
                recovery_point=NOW,
            )

    mocks["execute"].assert_not_called()
    mocks["attempt_builder"].assert_not_called()


def _create_catalog_archive(tmp_path: Path, postgres_url: str) -> Path:
    import subprocess

    import psycopg2

    connection = psycopg2.connect(postgres_url)
    connection.autocommit = True
    archive = tmp_path / "catalog.dump"
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE public.quickscale_backups_backupartifact ("
                "id integer PRIMARY KEY, filename text NOT NULL, "
                "checksum_sha256 text NOT NULL, extra text)"
            )
            cursor.execute(
                "INSERT INTO public.quickscale_backups_backupartifact "
                "VALUES (1, %s, %s, NULL)",
                ("tab\there.dump", "a" * 64),
            )
            cursor.execute(
                "INSERT INTO public.quickscale_backups_backupartifact "
                "VALUES (2, %s, %s, %s)",
                ("back\\slash.dump", "b" * 64, "x"),
            )
            cursor.execute(
                "INSERT INTO public.quickscale_backups_backupartifact "
                "VALUES (3, %s, %s, NULL)",
                ("café.dump", "c" * 64),
            )
        subprocess.run(  # noqa: S603 - fixed argv list in a test
            ["pg_dump", "--format=c", "--file", str(archive), postgres_url],
            check=True,
            capture_output=True,
            text=True,
        )
    finally:
        connection.close()
    return archive


@pytest.mark.integration
def test_real_archive_catalog_rows_are_read_and_checked(
    tmp_path: Path,
    per_test_db: dict[str, object],
    postgres_url: str,
) -> None:
    """A real custom archive feeds both the reader and the identity preflight."""
    del per_test_db
    archive = _create_catalog_archive(tmp_path, postgres_url)

    rows = _archive_catalog._archive_table_rows(
        archive,
        CATALOG_SCHEMA,
        CATALOG_TABLE,
        CATALOG_COLUMNS,
    )
    assert rows == (
        {"id": "1", "filename": "tab\there.dump", "checksum_sha256": "a" * 64},
        {"id": "2", "filename": "back\\slash.dump", "checksum_sha256": "b" * 64},
        {"id": "3", "filename": "café.dump", "checksum_sha256": "c" * 64},
    )

    _require_identity(
        archive,
        artifact=_artifact(pk=1, filename="tab\there.dump", checksum="a" * 64),
    )
    with pytest.raises(BackupRestoreBlocked, match="different capture"):
        _require_identity(
            archive,
            artifact=_artifact(pk=1, filename="other.dump", checksum="c" * 64),
        )
    with pytest.raises(BackupRestoreBlocked, match="different primary key"):
        _require_identity(
            archive,
            artifact=_artifact(
                pk=9,
                filename="back\\slash.dump",
                checksum="b" * 64,
            ),
        )


@pytest.mark.integration
def test_a_truncated_archive_cannot_prove_catalog_identity(
    tmp_path: Path,
    per_test_db: dict[str, object],
    postgres_url: str,
) -> None:
    """An unreadable archive refuses instead of proving a partial row set."""
    del per_test_db
    archive = _create_catalog_archive(tmp_path, postgres_url)
    truncated = tmp_path / "truncated.dump"
    payload = archive.read_bytes()
    truncated.write_bytes(payload[: len(payload) // 2])

    assert (
        _archive_catalog._archive_table_rows(
            truncated,
            CATALOG_SCHEMA,
            CATALOG_TABLE,
            CATALOG_COLUMNS,
        )
        is None
    )
    with pytest.raises(BackupRestoreBlocked, match="could not be read"):
        _require_identity(
            truncated,
            artifact=_artifact(pk=1, filename="tab\there.dump", checksum="a" * 64),
        )
