"""Tests for the DR engine snapshot and archive primitives."""

from __future__ import annotations

import ast
import hashlib
import json
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from quickscale_core import purge_authority
from quickscale_core.dr_engine import _archive_catalog as archive_module
from quickscale_core.dr_engine._archive_catalog import _archive_table_rows
from quickscale_core.dr_engine import _primitives as primitives_module
from quickscale_core.dr_engine._primitives import (
    BackupConfigurationError,
    BackupError,
    _BACKUP_MANIFEST_VERSION,
    _POSTGRESQL_CUSTOM_ARCHIVE_MAGIC,
    _REQUIRED_POSTGRESQL_MAJOR,
    _REQUIRED_SNAPSHOT_SIDECAR_FILENAMES,
    _SNAPSHOTS_DIRECTORY_NAME,
    _SNAPSHOT_DB_DIRECTORY_NAME,
    _SNAPSHOT_MEDIA_DIRECTORY_NAME,
    _SUPPORTED_BACKUP_MANIFEST_VERSIONS,
    _archive_table_names,
    _build_pg_dump_command,
    _build_pg_restore_command,
    _build_snapshot_child_descriptor,
    _compute_sha256,
    _database_engine_family,
    _dump_postgresql_database,
    _expected_backup_format_for_engine,
    _extract_any_major_version,
    _ensure_private_directory,
    _ensure_private_file,
    _extract_leading_major_version,
    _get_postgresql_tool_version,
    _mint_snapshot_id,
    _missing_executable_backup_error,
    _postgresql_18_client_tooling_guidance,
    _relative_snapshot_child_path,
    _run_shell_command,
    _write_json_file,
)


class TestConstants:
    def test_required_postgresql_major(self) -> None:
        assert _REQUIRED_POSTGRESQL_MAJOR == 18

    def test_postgresql_custom_archive_magic(self) -> None:
        assert _POSTGRESQL_CUSTOM_ARCHIVE_MAGIC == b"PGDMP"

    def test_backup_manifest_version(self) -> None:
        assert _BACKUP_MANIFEST_VERSION == 2
        assert _SUPPORTED_BACKUP_MANIFEST_VERSIONS == frozenset({1, 2})

    def test_snapshots_directory_name(self) -> None:
        assert _SNAPSHOTS_DIRECTORY_NAME == "snapshots"

    def test_snapshot_media_directory_name(self) -> None:
        assert _SNAPSHOT_MEDIA_DIRECTORY_NAME == "media"

    def test_snapshot_database_directory_name(self) -> None:
        assert _SNAPSHOT_DB_DIRECTORY_NAME == "database"

    def test_required_snapshot_sidecar_filenames(self) -> None:
        assert "media-sync-manifest.json" in _REQUIRED_SNAPSHOT_SIDECAR_FILENAMES
        assert "env-var-manifest.json" in _REQUIRED_SNAPSHOT_SIDECAR_FILENAMES
        assert "release-metadata.json" in _REQUIRED_SNAPSHOT_SIDECAR_FILENAMES
        assert "promotion-verification.json" in _REQUIRED_SNAPSHOT_SIDECAR_FILENAMES


class TestErrorClasses:
    def test_backup_error_is_exception(self) -> None:
        exc = BackupError("test")
        assert isinstance(exc, Exception)
        assert str(exc) == "test"

    def test_backup_configuration_error_is_backup_error(self) -> None:
        exc = BackupConfigurationError("config")
        assert isinstance(exc, BackupError)


class TestVersionExtraction:
    def test_extract_leading_major_version_basic(self) -> None:
        assert _extract_leading_major_version("18.1") == 18

    def test_extract_leading_major_version_with_prefix_text(self) -> None:
        assert _extract_leading_major_version("PostgreSQL 18.1") is None

    def test_extract_leading_major_version_none_input(self) -> None:
        assert _extract_leading_major_version(None) is None

    def test_extract_leading_major_version_empty(self) -> None:
        assert _extract_leading_major_version("") is None

    def test_extract_leading_major_version_zero_returns_none(self) -> None:
        assert _extract_leading_major_version("0.1") is None

    def test_extract_any_major_version_finds_first_number(self) -> None:
        assert _extract_any_major_version("pg_dump (PostgreSQL) 18.1") == 18

    def test_extract_any_major_version_none_input(self) -> None:
        assert _extract_any_major_version(None) is None

    def test_extract_any_major_version_empty(self) -> None:
        assert _extract_any_major_version("") is None

    def test_extract_any_major_version_zero_returns_none(self) -> None:
        assert _extract_any_major_version("version 0.1") is None

    def test_extract_any_major_version_no_digits_returns_none(self) -> None:
        assert _extract_any_major_version("no digits here") is None


class TestDatabaseEngineHelpers:
    def test_postgresql_engine_family(self) -> None:
        assert _database_engine_family("django.db.backends.postgresql") == "postgresql"

    def test_sqlite_engine_family(self) -> None:
        assert _database_engine_family("django.db.backends.sqlite3") == "sqlite"

    def test_unknown_engine_returns_normalized(self) -> None:
        assert _database_engine_family("custom.backend") == "custom.backend"

    def test_postgresql_expected_format(self) -> None:
        assert (
            _expected_backup_format_for_engine("django.db.backends.postgresql")
            == "pg_dump_custom"
        )

    def test_sqlite_expected_format(self) -> None:
        assert (
            _expected_backup_format_for_engine("django.db.backends.sqlite3") == "json"
        )


class TestPgDumpCommandBuilding:
    def test_build_pg_dump_command_basic(self, tmp_path: Path) -> None:
        local_path = tmp_path / "dump.dump"
        connection_settings = {
            "HOST": "localhost",
            "PORT": "5432",
            "USER": "user",
            "NAME": "mydb",
            "PASSWORD": "secret",
        }
        command, env = _build_pg_dump_command(local_path, connection_settings)
        assert "pg_dump" in command
        assert "--format=c" in command
        assert "mydb" in command
        assert not any(item.startswith("--exclude-table=") for item in command)
        assert env == {"PGPASSWORD": "secret"}

    def test_build_pg_dump_command_no_password(self, tmp_path: Path) -> None:
        local_path = tmp_path / "dump.dump"
        connection_settings = {"NAME": "mydb"}
        command, env = _build_pg_dump_command(local_path, connection_settings)
        assert env is None

    def test_build_pg_dump_command_missing_name_raises(self, tmp_path: Path) -> None:
        local_path = tmp_path / "dump.dump"
        with pytest.raises(BackupConfigurationError, match="NAME"):
            _build_pg_dump_command(local_path, {"NAME": ""})

    def test_build_pg_restore_command_basic(self, tmp_path: Path) -> None:
        local_path = tmp_path / "dump.dump"
        connection_settings = {
            "HOST": "localhost",
            "PORT": "5432",
            "USER": "user",
            "NAME": "mydb",
            "PASSWORD": "secret",
        }
        command, env = _build_pg_restore_command(local_path, connection_settings)
        assert "pg_restore" in command
        assert "--clean" in command
        assert "--single-transaction" in command
        assert "mydb" in command
        assert env == {"PGPASSWORD": "secret"}

    def test_build_pg_restore_command_missing_name_raises(self, tmp_path: Path) -> None:
        local_path = tmp_path / "dump.dump"
        with pytest.raises(BackupConfigurationError, match="NAME"):
            _build_pg_restore_command(local_path, {"NAME": ""})


class TestPgDumpExclusions:
    """A dump excludes the purge-history tables the owning modules declare."""

    def test_registered_purge_history_table_is_excluded(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            purge_authority,
            "registered_purge_history_tables",
            lambda: ("quickscale_orgs_purgehistory",),
        )
        command, _ = _build_pg_dump_command(
            tmp_path / "dump.dump",
            {"NAME": "mydb", "HOST": "localhost"},
        )

        exclusion = "--exclude-table=quickscale_orgs_purgehistory"
        assert exclusion in command
        assert command.index(exclusion) < command.index("--host")

    def test_explicit_exclusions_extend_the_registry(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            purge_authority,
            "registered_purge_history_tables",
            lambda: ("registered_table",),
        )
        command, _ = _build_pg_dump_command(
            tmp_path / "dump.dump",
            {"NAME": "mydb"},
            excluded_tables=("zzz_history", "aaa_history"),
        )

        assert [item for item in command if item.startswith("--exclude-table=")] == [
            "--exclude-table=aaa_history",
            "--exclude-table=registered_table",
            "--exclude-table=zzz_history",
        ]

    def test_empty_explicit_exclusions_keep_the_registered_table(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            purge_authority,
            "registered_purge_history_tables",
            lambda: ("registered_table",),
        )
        command, _ = _build_pg_dump_command(
            tmp_path / "dump.dump",
            {"NAME": "mydb"},
            excluded_tables=(),
        )

        assert "--exclude-table=registered_table" in command

    def test_dump_postgresql_passes_exclusions_to_the_runner(
        self,
        tmp_path: Path,
    ) -> None:
        calls: list[list[str]] = []

        def fake_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            del env
            calls.append(command)

        _dump_postgresql_database(
            tmp_path / "dump.dump",
            {"NAME": "mydb"},
            shell_runner=fake_runner,
            excluded_tables=("quickscale_orgs_purgehistory",),
        )

        assert calls
        assert "--exclude-table=quickscale_orgs_purgehistory" in calls[0]


class TestPgCommandPasswordPreservation:
    """pg_dump and pg_restore receive the password value exactly."""

    @pytest.mark.parametrize(
        "builder",
        [_build_pg_dump_command, _build_pg_restore_command],
        ids=["pg_dump", "pg_restore"],
    )
    @pytest.mark.parametrize(
        "password",
        ["  leading", "trailing  ", "  both  ", "   "],
        ids=["leading", "trailing", "both", "whitespace-only"],
    )
    def test_password_whitespace_survives_exactly(
        self,
        builder: Callable[..., Any],
        password: str,
        tmp_path: Path,
    ) -> None:
        command, env = builder(
            tmp_path / "dump.dump", {"NAME": "mydb", "PASSWORD": password}
        )
        assert env == {"PGPASSWORD": password}
        assert password not in " ".join(command)

    @pytest.mark.parametrize(
        "builder",
        [_build_pg_dump_command, _build_pg_restore_command],
        ids=["pg_dump", "pg_restore"],
    )
    def test_ordinary_password_is_unchanged(
        self, builder: Callable[..., Any], tmp_path: Path
    ) -> None:
        _, env = builder(tmp_path / "dump.dump", {"NAME": "mydb", "PASSWORD": "s3cret"})
        assert env == {"PGPASSWORD": "s3cret"}

    @pytest.mark.parametrize(
        "builder",
        [_build_pg_dump_command, _build_pg_restore_command],
        ids=["pg_dump", "pg_restore"],
    )
    def test_missing_password_sets_no_environment(
        self, builder: Callable[..., Any], tmp_path: Path
    ) -> None:
        _, env = builder(tmp_path / "dump.dump", {"NAME": "mydb"})
        assert env is None

    def test_command_failure_diagnostics_exclude_the_password(self) -> None:
        password = "  s3cret  "
        with pytest.raises(BackupError) as excinfo:
            _run_shell_command(["false"], env={"PGPASSWORD": password})
        assert password not in str(excinfo.value)


_CONNECTION_SETTING_KEYS = {"HOST", "PORT", "USER", "NAME", "PASSWORD", "OPTIONS"}
_CONNECTION_PARAMETER_OWNER = "_resolve_postgres_connection_parameters"
_TLS_CONNECTION_SETTINGS = {
    "HOST": "db.example.com",
    "PORT": "5432",
    "USER": "app",
    "NAME": "app",
    "PASSWORD": "secret",
    "OPTIONS": {"sslmode": "verify-full", "sslrootcert": "/etc/ssl/ca.pem"},
}


class TestPgCommandTlsTranslation:
    """pg_dump/pg_restore run under the database's own TLS posture."""

    def test_build_pg_dump_command_demands_connection_tls(self, tmp_path: Path) -> None:
        command, env = _build_pg_dump_command(
            tmp_path / "dump.dump", dict(_TLS_CONNECTION_SETTINGS)
        )
        assert env == {
            "PGPASSWORD": "secret",
            "PGSSLMODE": "verify-full",
            "PGSSLROOTCERT": "/etc/ssl/ca.pem",
        }
        assert "verify-full" not in command
        assert "/etc/ssl/ca.pem" not in command

    def test_build_pg_restore_command_demands_connection_tls(
        self, tmp_path: Path
    ) -> None:
        command, env = _build_pg_restore_command(
            tmp_path / "dump.dump", dict(_TLS_CONNECTION_SETTINGS)
        )
        assert env == {
            "PGPASSWORD": "secret",
            "PGSSLMODE": "verify-full",
            "PGSSLROOTCERT": "/etc/ssl/ca.pem",
        }
        assert "verify-full" not in command
        assert "/etc/ssl/ca.pem" not in command

    def test_translates_client_certificate_and_timeout_options(
        self, tmp_path: Path
    ) -> None:
        connection_settings = {
            "NAME": "mydb",
            "OPTIONS": {
                "sslcert": "/etc/ssl/client.crt",
                "sslkey": "/etc/ssl/client.key",
                "connect_timeout": 5,
            },
        }
        command, env = _build_pg_dump_command(
            tmp_path / "dump.dump", connection_settings
        )
        assert env == {
            "PGSSLCERT": "/etc/ssl/client.crt",
            "PGSSLKEY": "/etc/ssl/client.key",
            "PGCONNECT_TIMEOUT": "5",
        }
        assert "/etc/ssl/client.key" not in command

    def test_empty_options_behaves_exactly_as_before(self, tmp_path: Path) -> None:
        with_password = {
            "HOST": "localhost",
            "PORT": "5432",
            "USER": "user",
            "NAME": "mydb",
            "PASSWORD": "secret",
            "OPTIONS": {},
        }
        _, dump_env = _build_pg_dump_command(tmp_path / "dump.dump", with_password)
        _, restore_env = _build_pg_restore_command(
            tmp_path / "dump.dump", with_password
        )
        assert dump_env == {"PGPASSWORD": "secret"}
        assert restore_env == {"PGPASSWORD": "secret"}

        without_password = {"NAME": "mydb", "OPTIONS": {}}
        _, dump_env = _build_pg_dump_command(tmp_path / "dump.dump", without_password)
        _, restore_env = _build_pg_restore_command(
            tmp_path / "dump.dump", without_password
        )
        assert dump_env is None
        assert restore_env is None

    def test_dump_postgresql_database_hands_tls_environment_to_the_child(
        self, tmp_path: Path
    ) -> None:
        calls: list[tuple[list[str], dict[str, str] | None]] = []

        def fake_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            calls.append((command, env))

        _dump_postgresql_database(
            tmp_path / "dump.dump",
            dict(_TLS_CONNECTION_SETTINGS),
            shell_runner=fake_runner,
        )
        assert len(calls) == 1
        assert calls[0][1] == {
            "PGPASSWORD": "secret",
            "PGSSLMODE": "verify-full",
            "PGSSLROOTCERT": "/etc/ssl/ca.pem",
        }


class TestConnectionParameterOwnership:
    """Command builders must route through the single connection owner."""

    def test_only_the_owner_reads_connection_setting_keys(self) -> None:
        source = Path(primitives_module.__file__).read_text(encoding="utf-8")
        offenders: list[str] = []
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.FunctionDef):
                continue
            if node.name == _CONNECTION_PARAMETER_OWNER:
                continue
            for inner in ast.walk(node):
                if (
                    isinstance(inner, ast.Call)
                    and isinstance(inner.func, ast.Attribute)
                    and inner.func.attr == "get"
                    and inner.args
                    and isinstance(inner.args[0], ast.Constant)
                    and inner.args[0].value in _CONNECTION_SETTING_KEYS
                ):
                    offenders.append(f"{node.name}:{inner.lineno}")
        assert offenders == [], (
            "connection settings may be read only by "
            f"{_CONNECTION_PARAMETER_OWNER}; direct readers: {offenders}"
        )

    @pytest.mark.parametrize(
        "builder_name",
        ["_build_pg_dump_command", "_build_pg_restore_command"],
    )
    def test_command_builders_delegate_to_the_connection_parameter_owner(
        self, builder_name: str
    ) -> None:
        source = Path(primitives_module.__file__).read_text(encoding="utf-8")
        builders = {
            node.name: node
            for node in ast.parse(source).body
            if isinstance(node, ast.FunctionDef)
        }
        builder = builders[builder_name]
        connection_parameter_name = builder.args.args[1].arg

        owner_calls = 0
        direct_reads: list[int] = []
        for inner in ast.walk(builder):
            if (
                isinstance(inner, ast.Call)
                and isinstance(inner.func, ast.Name)
                and inner.func.id == _CONNECTION_PARAMETER_OWNER
            ):
                owner_calls += 1
            if (
                isinstance(inner, ast.Attribute)
                and inner.attr == "get"
                and isinstance(inner.value, ast.Name)
                and inner.value.id == connection_parameter_name
            ):
                direct_reads.append(inner.lineno)
            if (
                isinstance(inner, ast.Subscript)
                and isinstance(inner.value, ast.Name)
                and inner.value.id == connection_parameter_name
            ):
                direct_reads.append(inner.lineno)

        assert owner_calls == 1, (
            f"{builder_name} must call {_CONNECTION_PARAMETER_OWNER} exactly once"
        )
        assert direct_reads == [], (
            f"{builder_name} reads connection settings directly at lines "
            f"{direct_reads}; use {_CONNECTION_PARAMETER_OWNER} instead"
        )


class TestShellRunner:
    def test_run_shell_command_success(self) -> None:
        _run_shell_command(["echo", "ok"])

    def test_run_shell_command_with_env(self) -> None:
        _run_shell_command(["echo", "ok"], env={"EXTRA": "value"})

    def test_run_shell_command_failure_raises_backup_error(self) -> None:
        with pytest.raises(BackupError, match="Command failed"):
            _run_shell_command(["false"])

    def test_run_shell_command_missing_executable_raises(self) -> None:
        with pytest.raises(BackupError, match="not installed"):
            _run_shell_command(["__nonexistent_binary__"])

    def test_missing_executable_error_pg_dump_includes_guidance(self) -> None:
        err = _missing_executable_backup_error("pg_dump")
        assert "pg_dump" in str(err)
        assert "PostgreSQL 18" in str(err)

    def test_missing_executable_error_other_has_no_guidance(self) -> None:
        err = _missing_executable_backup_error("somebin")
        assert "somebin" in str(err)
        assert "PostgreSQL 18" not in str(err)


class TestGetPostgresqlToolVersion:
    def test_returns_version_string_for_existing_tool(self) -> None:
        version = _get_postgresql_tool_version("python")
        assert version

    def test_raises_for_nonexistent_executable(self) -> None:
        with pytest.raises(BackupError, match="not installed"):
            _get_postgresql_tool_version("__nonexistent_binary__42__")

    def test_raises_backup_error_when_the_client_cannot_be_executed(self) -> None:
        with patch("subprocess.run", side_effect=PermissionError("permission denied")):
            with pytest.raises(
                BackupError, match="Unable to execute pg_restore"
            ) as info:
                _get_postgresql_tool_version("pg_restore")

        assert "PostgreSQL 18" in str(info.value)

    def test_raises_for_non_zero_return(self) -> None:
        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 1
            mock_run.return_value.stderr = "some error"
            mock_run.return_value.stdout = ""
            with pytest.raises(BackupError, match="Unable to determine"):
                _get_postgresql_tool_version("pg_dump")

    def test_raises_when_output_is_empty(self) -> None:
        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = ""
            mock_run.return_value.stderr = ""
            with pytest.raises(BackupError, match="returned no output"):
                _get_postgresql_tool_version("pg_restore")

    def test_pg_dump_guidance_in_empty_output_error(self) -> None:
        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = ""
            mock_run.return_value.stderr = ""
            with pytest.raises(BackupError, match="pg_dump"):
                _get_postgresql_tool_version("pg_dump")


class TestDumpPostgresql:
    def test_dump_postgresql_database_calls_shell_runner(self, tmp_path: Path) -> None:
        calls: list[tuple[list[str], dict[str, str] | None]] = []

        def fake_runner(
            command: list[str], *, env: dict[str, str] | None = None
        ) -> None:
            calls.append((command, env))

        _dump_postgresql_database(
            tmp_path / "dump.dump",
            {"NAME": "mydb", "HOST": "localhost", "PORT": "5432"},
            shell_runner=fake_runner,
        )
        assert len(calls) == 1
        assert "pg_dump" in calls[0][0]


class TestSnapshotStructure:
    def test_mint_snapshot_id_is_hex(self) -> None:
        snapshot_id = _mint_snapshot_id()
        assert len(snapshot_id) == 32
        int(snapshot_id, 16)

    def test_mint_snapshot_id_unique(self) -> None:
        assert _mint_snapshot_id() != _mint_snapshot_id()

    def test_relative_snapshot_child_path(self, tmp_path: Path) -> None:
        root = tmp_path / "snapshot"
        child = root / "database" / "dump.dump"
        rel = _relative_snapshot_child_path(root, child)
        assert rel == "database/dump.dump"

    def test_build_snapshot_child_descriptor_minimal(self) -> None:
        desc = _build_snapshot_child_descriptor(
            kind="database_dump",
            status="ready",
            relative_path="database/dump.dump",
        )
        assert desc["kind"] == "database_dump"
        assert desc["status"] == "ready"
        assert desc["relative_path"] == "database/dump.dump"
        assert desc["local_path"] == ""

    def test_build_snapshot_child_descriptor_with_optional_fields(
        self, tmp_path: Path
    ) -> None:
        local = tmp_path / "dump.dump"
        desc = _build_snapshot_child_descriptor(
            kind="database_dump",
            status="ready",
            relative_path="database/dump.dump",
            local_path=local,
            remote_key="remote/key",
            error="some error",
            size_bytes=1024,
            checksum_sha256="abc123",
            metadata={"format": "pg_dump_custom"},
        )
        assert desc["local_path"] == str(local)
        assert desc["remote_key"] == "remote/key"
        assert desc["error"] == "some error"
        assert desc["size_bytes"] == 1024
        assert desc["checksum_sha256"] == "abc123"
        assert desc["metadata"] == {"format": "pg_dump_custom"}

    def test_write_json_file(self, tmp_path: Path) -> None:
        target = tmp_path / "sub" / "file.json"
        payload = {"key": "value", "num": 42}
        _write_json_file(target, payload)
        assert target.exists()
        loaded = json.loads(target.read_text())
        assert loaded == payload

    def test_write_json_file_creates_parents(self, tmp_path: Path) -> None:
        target = tmp_path / "a" / "b" / "c" / "file.json"
        _write_json_file(target, {"x": 1})
        assert target.exists()

    def test_write_json_file_uses_private_modes(self, tmp_path: Path) -> None:
        target = tmp_path / "private" / "file.json"
        _write_json_file(target, {"x": 1})
        assert stat.S_IMODE(target.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(target.stat().st_mode) == 0o600

    def test_write_json_file_failure_after_staging_keeps_original(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "file.json"
        original = b'{"old": true}\n'
        target.write_bytes(original)

        def failing_replace(self: Path, destination: Path) -> None:
            raise OSError("rename failed")

        monkeypatch.setattr(Path, "replace", failing_replace)
        with pytest.raises(OSError, match="rename failed"):
            _write_json_file(target, {"new": True})
        assert target.read_bytes() == original
        assert [entry.name for entry in tmp_path.iterdir()] == ["file.json"]

    def test_write_json_file_unserializable_payload_keeps_original(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "file.json"
        original = b'{"old": true}\n'
        target.write_bytes(original)
        with pytest.raises(TypeError):
            _write_json_file(target, {"bad": object()})
        assert target.read_bytes() == original

    def test_ensure_private_directory_and_file_restrict_modes(
        self, tmp_path: Path
    ) -> None:
        directory = tmp_path / "nested" / "private"
        _ensure_private_directory(directory)
        target = directory / "file.json"
        target.write_text("{}")
        target.chmod(0o644)

        _ensure_private_file(target)

        assert stat.S_IMODE(directory.stat().st_mode) == 0o700
        assert stat.S_IMODE(target.stat().st_mode) == 0o600


class TestComputeSha256:
    def test_compute_sha256_matches_hashlib(self, tmp_path: Path) -> None:
        content = b"hello world"
        f = tmp_path / "test.bin"
        f.write_bytes(content)
        expected = hashlib.sha256(content).hexdigest()
        assert _compute_sha256(f) == expected


class TestGuidanceText:
    def test_guidance_mentions_postgresql_18(self) -> None:
        guidance = _postgresql_18_client_tooling_guidance()
        assert "18" in guidance
        assert "pg_dump" in guidance


class TestArchiveTableNames:
    def test_reads_schema_qualified_definitions_from_the_toc(self) -> None:
        completed = primitives_module.subprocess.CompletedProcess(
            args=["pg_restore", "--list", "dump"],
            returncode=0,
            stdout=(
                "215; 1259 16385 TABLE public django_migrations postgres\n"
                "216; 0 16385 TABLE DATA public django_migrations postgres\n"
                "217; 1259 16400 TABLE public quickscale_orgs_organization postgres\n"
                "218; 1259 16401 TABLE audit django_migrations postgres\n"
            ),
            stderr="",
        )
        with patch.object(
            primitives_module.subprocess,
            "run",
            return_value=completed,
        ):
            names = _archive_table_names(Path("dump"))

        assert names == frozenset(
            {
                "public.django_migrations",
                "public.quickscale_orgs_organization",
                "audit.django_migrations",
            }
        )

    def test_a_data_only_entry_is_not_a_table_definition(self) -> None:
        completed = primitives_module.subprocess.CompletedProcess(
            args=["pg_restore", "--list", "dump"],
            returncode=0,
            stdout=("216; 0 16385 TABLE DATA public django_migrations postgres\n"),
            stderr="",
        )
        with patch.object(
            primitives_module.subprocess,
            "run",
            return_value=completed,
        ):
            assert _archive_table_names(Path("dump")) is None

    def test_returns_none_when_the_client_is_missing(self) -> None:
        with patch.object(
            primitives_module.subprocess,
            "run",
            side_effect=FileNotFoundError,
        ):
            assert _archive_table_names(Path("dump")) is None

    def test_returns_none_when_the_archive_is_unreadable(self) -> None:
        completed = primitives_module.subprocess.CompletedProcess(
            args=["pg_restore", "--list", "dump"],
            returncode=1,
            stdout="",
            stderr="pg_restore: error: input file is not a valid archive",
        )
        with patch.object(
            primitives_module.subprocess,
            "run",
            return_value=completed,
        ):
            assert _archive_table_names(Path("dump")) is None

    def test_returns_none_without_a_table_entry(self) -> None:
        completed = primitives_module.subprocess.CompletedProcess(
            args=["pg_restore", "--list", "dump"],
            returncode=0,
            stdout="215; 1259 16385 SEQUENCE public seq postgres\n",
            stderr="",
        )
        with patch.object(
            primitives_module.subprocess,
            "run",
            return_value=completed,
        ):
            assert _archive_table_names(Path("dump")) is None

    def test_unicode_line_separator_stays_in_the_table_name(self) -> None:
        completed = primitives_module.subprocess.CompletedProcess(
            args=["pg_restore", "--list", "dump"],
            returncode=0,
            stdout=("215; 1259 16385 TABLE public \u2028django_migrations postgres\n"),
            stderr="",
        )
        with patch.object(
            primitives_module.subprocess,
            "run",
            return_value=completed,
        ):
            names = _archive_table_names(Path("dump"))

        assert names == frozenset({"public.\u2028django_migrations"})

    def test_an_ambiguous_row_leaves_the_probe_unsupported(self) -> None:
        completed = primitives_module.subprocess.CompletedProcess(
            args=["pg_restore", "--list", "dump"],
            returncode=0,
            stdout=(
                "215; 1259 16385 TABLE public django_migrations postgres\n"
                "216; 1259 16385 TABLE  audit entry postgres\n"
            ),
            stderr="",
        )
        with patch.object(
            primitives_module.subprocess,
            "run",
            return_value=completed,
        ):
            assert _archive_table_names(Path("dump")) is None

    def test_a_dotted_identifier_leaves_the_probe_unsupported(self) -> None:
        completed = primitives_module.subprocess.CompletedProcess(
            args=["pg_restore", "--list", "dump"],
            returncode=0,
            stdout="215; 1259 16385 TABLE public a.django_migrations postgres\n",
            stderr="",
        )
        with patch.object(
            primitives_module.subprocess,
            "run",
            return_value=completed,
        ):
            assert _archive_table_names(Path("dump")) is None


_ARTIFACT_CATALOG_LISTING = (
    "219; 1259 17348 TABLE public quickscale_backups_backupartifact postgres\n"
    "3437; 0 17348 TABLE DATA public quickscale_backups_backupartifact postgres\n"
)
_ARTIFACT_CATALOG_COPY_HEADER = (
    "COPY public.quickscale_backups_backupartifact "
    "(id, filename, checksum_sha256) FROM stdin;\n"
)


def _pg_restore_result(stdout: str | bytes, *, returncode: int = 0) -> Any:
    payload = stdout.encode("utf-8") if isinstance(stdout, str) else stdout
    return archive_module.subprocess.CompletedProcess(
        args=["pg_restore"],
        returncode=returncode,
        stdout=payload,
        stderr=b"" if returncode == 0 else b"pg_restore: error: unreadable",
    )


def _patch_pg_restore(*results: Any) -> Any:
    return patch.object(
        archive_module.subprocess,
        "run",
        side_effect=list(results),
    )


class TestArchiveTableRows:
    """The catalog reader proves the exact rows an archive would restore."""

    def test_reads_rows_and_unescapes_copy_text(self) -> None:
        data = (
            "preamble\n"
            + _ARTIFACT_CATALOG_COPY_HEADER
            + "1\ttab\\there.dump\tabc123\n"
            + "2\tback\\\\slash.dump\t\\101\\x42\\b\\f\\v\n"
            + "3\tnewline\\nname.dump\t\\N\n"
            + "\\.\n"
            + "trailer\n"
        )
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result(data),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows == (
            {"id": "1", "filename": "tab\there.dump", "checksum_sha256": "abc123"},
            {"id": "2", "filename": "back\\slash.dump", "checksum_sha256": "AB\b\f\v"},
            {"id": "3", "filename": "newline\nname.dump", "checksum_sha256": None},
        )

    @pytest.mark.parametrize(
        "escaped",
        [r"caf\303\251.dump", r"caf\xc3\xa9.dump"],
        ids=["octal-bytes", "hex-bytes"],
    )
    def test_decodes_multibyte_copy_byte_escapes(self, escaped: str) -> None:
        data = _ARTIFACT_CATALOG_COPY_HEADER + f"1\t{escaped}\tabc123\n" + "\\.\n"
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result(data),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows == (
            {"id": "1", "filename": "café.dump", "checksum_sha256": "abc123"},
        )

    def test_returns_none_for_an_invalid_utf8_byte_escape(self) -> None:
        data = _ARTIFACT_CATALOG_COPY_HEADER + "1\tbad\\377.dump\tabc123\n" + "\\.\n"
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result(data),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_maps_required_columns_by_header_position(self) -> None:
        data = (
            "COPY public.quickscale_backups_backupartifact "
            "(filename, extra, id, checksum_sha256) FROM stdin;\n"
            "name.dump\tignored\t7\tabc123\n"
            "\\.\n"
        )
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result(data),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows == (
            {"id": "7", "filename": "name.dump", "checksum_sha256": "abc123"},
        )

    def test_returns_empty_without_a_table_data_entry(self) -> None:
        listing = (
            "219; 1259 17348 TABLE public quickscale_backups_backupartifact postgres\n"
        )
        with _patch_pg_restore(_pg_restore_result(listing)) as run:
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows == ()
        assert run.call_count == 1

    def test_ignores_another_tables_data_entry(self) -> None:
        listing = "3437; 0 17348 TABLE DATA public other_table postgres\n"
        with _patch_pg_restore(_pg_restore_result(listing)) as run:
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows == ()
        assert run.call_count == 1

    def test_returns_none_when_the_client_is_missing(self) -> None:
        with patch.object(
            archive_module.subprocess,
            "run",
            side_effect=FileNotFoundError,
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_returns_none_when_the_toc_is_unreadable(self) -> None:
        with _patch_pg_restore(_pg_restore_result("", returncode=1)):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_returns_none_when_the_data_read_fails(self) -> None:
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result("", returncode=1),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_returns_none_without_a_copy_block(self) -> None:
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result("no copy block here\n"),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_returns_none_with_several_copy_blocks(self) -> None:
        data = (
            _ARTIFACT_CATALOG_COPY_HEADER
            + "1\tname.dump\tabc123\n"
            + "\\.\n"
            + _ARTIFACT_CATALOG_COPY_HEADER
            + "2\tother.dump\tdef456\n"
            + "\\.\n"
        )
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result(data),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_returns_none_when_a_required_column_is_missing(self) -> None:
        data = (
            "COPY public.quickscale_backups_backupartifact "
            "(id, filename) FROM stdin;\n"
            "1\tname.dump\n"
            "\\.\n"
        )
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result(data),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_returns_none_for_a_wrong_field_count(self) -> None:
        data = _ARTIFACT_CATALOG_COPY_HEADER + "1\tname.dump\n" + "\\.\n"
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result(data),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_returns_none_without_the_copy_terminator(self) -> None:
        data = _ARTIFACT_CATALOG_COPY_HEADER + "1\tname.dump\tabc123\n"
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result(data),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    @pytest.mark.parametrize(
        "value",
        [r"bad\q", "trailing\\", r"short\x", r"wide\777"],
        ids=["unknown-escape", "trailing-backslash", "missing-hex", "wide-octal"],
    )
    def test_returns_none_for_an_unrepresentable_escape(self, value: str) -> None:
        data = _ARTIFACT_CATALOG_COPY_HEADER + f"1\t{value}\tabc123\n" + "\\.\n"
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result(data),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_returns_none_for_ambiguous_table_data_entries(self) -> None:
        listing = _ARTIFACT_CATALOG_LISTING + (
            "3438; 0 17348 TABLE DATA public quickscale_backups_backupartifact postgres\n"
        )
        with _patch_pg_restore(_pg_restore_result(listing)):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    @pytest.mark.parametrize(
        "line",
        [
            "3437; 0 17348 TABLE DATA\tpublic quickscale_backups_backupartifact postgres\n",
            "3437; 0 17348 TABLE\tDATA public quickscale_backups_backupartifact postgres\n",
            "3437; 0 17348 TABLE DATA  public quickscale_backups_backupartifact postgres\n",
        ],
        ids=["tab-after-kind", "tab-in-kind", "double-space-after-kind"],
    )
    def test_returns_none_for_a_malformed_kind_boundary(self, line: str) -> None:
        listing = (
            "219; 1259 17348 TABLE public quickscale_backups_backupartifact postgres\n"
            + line
        )
        with _patch_pg_restore(_pg_restore_result(listing)):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_returns_none_for_an_unselected_bad_escape(self) -> None:
        data = (
            "COPY public.quickscale_backups_backupartifact "
            "(id, filename, checksum_sha256, extra) FROM stdin;\n"
            "1\tname.dump\tabc123\tbad\\q\n"
            "\\.\n"
        )
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result(data),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_reads_valid_non_ascii_archive_output(self) -> None:
        listing = (
            "219; 1259 17348 TABLE public quickscale_backups_backupartifact postgres\n"
            "3437; 0 17348 TABLE DATA public quickscale_backups_backupartifact café\n"
        )
        data = _ARTIFACT_CATALOG_COPY_HEADER + "1\tcafé.dump\tcafé-checksum\n" + "\\.\n"
        with _patch_pg_restore(
            _pg_restore_result(listing),
            _pg_restore_result(data),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows == (
            {
                "id": "1",
                "filename": "café.dump",
                "checksum_sha256": "café-checksum",
            },
        )

    def test_returns_none_when_the_toc_output_cannot_be_decoded(self) -> None:
        with _patch_pg_restore(
            _pg_restore_result(b"3437; 0 17348 TABLE DATA public \xff\n"),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    def test_returns_none_when_the_data_output_cannot_be_decoded(self) -> None:
        with _patch_pg_restore(
            _pg_restore_result(_ARTIFACT_CATALOG_LISTING),
            _pg_restore_result(
                b"COPY public.quickscale_backups_backupartifact "
                b"(id, filename, checksum_sha256) FROM stdin;\n"
                b"1\tname.dump\t\xff\n"
                b"\\.\n"
            ),
        ):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None

    @pytest.mark.parametrize(
        "line",
        [
            "3437; 0 17348 TABLE DATA public quickscale_backups_backupartifact\n",
            "3437; 0 17348 TABLE DATA public  quickscale_backups_backupartifact postgres\n",
            "3437; 0 17348 TABLE DATA public\tquickscale_backups_backupartifact postgres\n",
            "3437; 0 17348 TABLE DATA public quickscale_backups_backupartifact postgres extra\n",
            '3437; 0 17348 TABLE DATA "public" "quickscale_backups_backupartifact" postgres\n',
        ],
        ids=["missing-owner", "repeated-space", "tab", "extra-field", "quoted"],
    )
    def test_returns_none_for_an_unreadable_table_data_entry(self, line: str) -> None:
        listing = (
            "219; 1259 17348 TABLE public quickscale_backups_backupartifact postgres\n"
            + line
        )
        with _patch_pg_restore(_pg_restore_result(listing)):
            rows = _archive_table_rows(
                Path("dump"),
                "public",
                "quickscale_backups_backupartifact",
                ("id", "filename", "checksum_sha256"),
            )

        assert rows is None
