"""Tests for the DR engine's privileged backup connection resolution."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import quickscale_core.dr_engine._connection as connection_module
from quickscale_core.dr_engine._connection import (
    ResolvedBackupConnection,
    _ensure_backup_connection_is_privileged,
    _ensure_backup_connection_matches_default_database,
    _open_connection,
    _postgresql_settings_from_url,
    _resolve_backup_connection,
    resolve_guarded_backup_connection,
    resolve_target_runtime_connection,
)
from quickscale_core.dr_engine.primitives import BackupConfigurationError


_POSTGRESQL_DEFAULT: dict[str, Any] = {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": "app",
    "USER": "runtime_role",
    "PASSWORD": "",
    "HOST": "db",
    "PORT": "5432",
}
_SQLITE_DEFAULT: dict[str, Any] = {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": "db.sqlite3",
}


_RETIRED_BACKUP_DB_URL_NAMES = (
    "QUICKSCALE_BACKUP_DATABASE_URL",
    "QS_BACKUP_DATABASE_URL",
)


@pytest.fixture(autouse=True)
def _clear_retired_backup_db_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep a developer's shell from leaking into these tests."""
    for retired_name in _RETIRED_BACKUP_DB_URL_NAMES:
        monkeypatch.delenv(retired_name, raising=False)
    monkeypatch.delenv("QS_BACKUPS_ALLOW_DB_HOST_ALIAS", raising=False)


class _FakeCursor:
    """A cursor that returns one queued row per ``fetchone`` call."""

    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = list(rows)
        self.executed: list[str] = []

    def execute(self, statement: str) -> None:
        self.executed.append(statement)

    def fetchone(self) -> tuple[Any, ...]:
        return self._rows.pop(0)


@contextmanager
def _fake_open(connection: ResolvedBackupConnection) -> Iterator[_FakeCursor]:
    del connection
    assert _FAKE_CURSOR is not None
    yield _FAKE_CURSOR


_FAKE_CURSOR: _FakeCursor | None = None


def _patch_connection(
    monkeypatch: pytest.MonkeyPatch,
    rows: list[tuple[Any, ...]],
) -> _FakeCursor:
    global _FAKE_CURSOR
    cursor = _FakeCursor(rows)
    _FAKE_CURSOR = cursor
    monkeypatch.setattr(connection_module, "_open_connection", _fake_open)
    return cursor


class TestParsePostgresqlUrl:
    def test_parses_userinfo_ipv6_tls_and_port(self) -> None:
        settings = _postgresql_settings_from_url(
            "postgresql://backup:p%40ss@[::1]:6543/app"
            "?sslmode=require&connect_timeout=5",
            environment_variable="DATABASE_URL",
        )

        assert settings == {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": "app",
            "USER": "backup",
            "PASSWORD": "p@ss",
            "HOST": "::1",
            "PORT": "6543",
            "OPTIONS": {"sslmode": "require", "connect_timeout": "5"},
        }

    def test_accepts_postgres_scheme(self) -> None:
        settings = _postgresql_settings_from_url(
            "postgres://backup@db:5432/app",
            environment_variable="QS_BACKUPS_DB_URL",
        )

        assert settings["USER"] == "backup"
        assert settings["HOST"] == "db"
        assert settings["NAME"] == "app"

    def test_requires_database_name(self) -> None:
        with pytest.raises(BackupConfigurationError, match="must name a database"):
            _postgresql_settings_from_url(
                "postgresql://backup@db:5432",
                environment_variable="DATABASE_URL",
            )

    def test_refuses_unsupported_parameters(self) -> None:
        with pytest.raises(
            BackupConfigurationError,
            match="unsupported connection parameter.*application_name",
        ):
            _postgresql_settings_from_url(
                "postgresql://backup@db/app?application_name=backups",
                environment_variable="DATABASE_URL",
            )

    def test_refuses_multiple_hosts(self) -> None:
        with pytest.raises(BackupConfigurationError, match="exactly one host"):
            _postgresql_settings_from_url(
                "postgresql://backup@db1,db2/app",
                environment_variable="DATABASE_URL",
            )

    def test_refuses_invalid_url(self) -> None:
        with pytest.raises(
            BackupConfigurationError,
            match="not a valid PostgreSQL connection URL",
        ):
            _postgresql_settings_from_url(
                "not a connection string",
                environment_variable="DATABASE_URL",
            )

    @pytest.mark.parametrize(
        ("database_url", "reason"),
        [
            (
                "postgresql://backup:s3cr3t-parse@[::1/app",
                "unmatched IPv6 host bracket",
            ),
            (
                "postgresql://backup:s3cr3t-parse%zz@db:5432/app",
                "invalid percent-encoded token",
            ),
            (
                "postgresql://backup:s3cr3t-parse@db:5432/app?sslmode",
                "missing query-parameter separator",
            ),
            (
                "not a connection string with s3cr3t-parse",
                "missing parameter separator",
            ),
        ],
    )
    def test_parse_errors_never_echo_the_url_or_password(
        self,
        database_url: str,
        reason: str,
    ) -> None:
        """A malformed URL reports its variable and safe reason only."""
        with pytest.raises(BackupConfigurationError) as failure:
            _postgresql_settings_from_url(
                database_url,
                environment_variable="QS_BACKUPS_DB_URL",
            )

        message = str(failure.value)
        assert "s3cr3t-parse" not in message
        assert "postgresql://" not in message
        assert "QS_BACKUPS_DB_URL" in message
        assert "ProgrammingError" not in message
        assert "ValueError" not in message
        assert reason in message
        # The chained psycopg2 message still carries the URL, so it must not
        # ride along in a traceback either.
        assert failure.value.__cause__ is None
        assert failure.value.__suppress_context__ is True


class TestResolveBackupConnection:
    def test_non_postgresql_keeps_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DATABASE_URL", "postgresql://backup@db/app")

        resolved = _resolve_backup_connection(_SQLITE_DEFAULT)

        assert resolved.settings == _SQLITE_DEFAULT
        assert resolved.url is None
        assert resolved.source == "default"

    def test_dedicated_url_wins_over_database_url(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_DB_URL", "postgresql://ded@db/app")
        monkeypatch.setenv("DATABASE_URL", "postgresql://super@db/app")

        resolved = _resolve_backup_connection(_POSTGRESQL_DEFAULT)

        assert resolved.settings["USER"] == "ded"
        assert resolved.source == "QS_BACKUPS_DB_URL"

    def test_database_url_is_the_fallback(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("QS_BACKUPS_DB_URL", raising=False)
        monkeypatch.setenv("DATABASE_URL", "  postgresql://super@db/app  ")

        resolved = _resolve_backup_connection(_POSTGRESQL_DEFAULT)

        assert resolved.settings["USER"] == "super"
        assert resolved.url == "postgresql://super@db/app"
        assert resolved.source == "DATABASE_URL"

    @pytest.mark.parametrize("retired_name", _RETIRED_BACKUP_DB_URL_NAMES)
    @pytest.mark.parametrize("with_new_name", [False, True])
    def test_retired_backup_url_is_refused(
        self,
        monkeypatch: pytest.MonkeyPatch,
        with_new_name: bool,
        retired_name: str,
    ) -> None:
        """Either old spelling fails hard instead of falling back to DATABASE_URL."""
        monkeypatch.setenv(retired_name, "postgresql://old@db/app")
        if with_new_name:
            monkeypatch.setenv("QS_BACKUPS_DB_URL", "postgresql://ded@db/app")
        else:
            monkeypatch.delenv("QS_BACKUPS_DB_URL", raising=False)
        monkeypatch.setenv("DATABASE_URL", "postgresql://super@db/app")

        with pytest.raises(
            BackupConfigurationError,
            match=f"{retired_name} is retired",
        ):
            _resolve_backup_connection(_POSTGRESQL_DEFAULT)

    @pytest.mark.parametrize("retired_name", _RETIRED_BACKUP_DB_URL_NAMES)
    def test_retired_backup_url_in_dotenv_is_refused(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        retired_name: str,
    ) -> None:
        """The fail-hard check reads the generated project's .env too."""
        monkeypatch.delenv("QS_BACKUPS_DB_URL", raising=False)
        monkeypatch.delenv("DATABASE_URL", raising=False)
        (tmp_path / ".env").write_text(
            f"{retired_name}=postgresql://old@db/app\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(
            connection_module,
            "_django_settings",
            SimpleNamespace(BASE_DIR=tmp_path),
        )

        with pytest.raises(
            BackupConfigurationError,
            match=f"{retired_name} is retired",
        ):
            _resolve_backup_connection(_POSTGRESQL_DEFAULT)

    def test_no_url_keeps_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("QS_BACKUPS_DB_URL", raising=False)
        monkeypatch.delenv("DATABASE_URL", raising=False)

        resolved = _resolve_backup_connection(_POSTGRESQL_DEFAULT)

        assert resolved.settings == _POSTGRESQL_DEFAULT
        assert resolved.url is None
        assert resolved.source == "default"

    def test_reads_dotenv_when_environment_is_absent(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("QS_BACKUPS_DB_URL", raising=False)
        monkeypatch.delenv("DATABASE_URL", raising=False)
        (tmp_path / ".env").write_text(
            "DATABASE_URL=postgresql://dotenv@db/app\n", encoding="utf-8"
        )
        monkeypatch.setattr(
            connection_module,
            "_django_settings",
            SimpleNamespace(BASE_DIR=tmp_path),
        )

        resolved = _resolve_backup_connection(_POSTGRESQL_DEFAULT)

        assert resolved.settings["USER"] == "dotenv"
        assert resolved.source == "DATABASE_URL"

    def test_environment_wins_over_dotenv(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("QS_BACKUPS_DB_URL", raising=False)
        monkeypatch.setenv("DATABASE_URL", "postgresql://environment@db/app")
        (tmp_path / ".env").write_text(
            "DATABASE_URL=postgresql://dotenv@db/app\n", encoding="utf-8"
        )
        monkeypatch.setattr(
            connection_module,
            "_django_settings",
            SimpleNamespace(BASE_DIR=tmp_path),
        )

        resolved = _resolve_backup_connection(_POSTGRESQL_DEFAULT)

        assert resolved.settings["USER"] == "environment"


def _resolved_backup(
    *,
    name: str = "app",
    host: str = "db",
    port: str = "5432",
    user: str = "backup_role",
    engine: str = "django.db.backends.postgresql",
) -> ResolvedBackupConnection:
    """Build one resolved backup connection for identity-guard tests."""
    return ResolvedBackupConnection(
        {
            "ENGINE": engine,
            "NAME": name,
            "USER": user,
            "PASSWORD": "s3cr3t-identity",
            "HOST": host,
            "PORT": port,
        },
        "postgresql://backup_role:s3cr3t-identity@db/app",
        "QS_BACKUPS_DB_URL",
    )


class TestBackupConnectionIdentity:
    def test_same_database_with_a_privileged_role_passes(self) -> None:
        _ensure_backup_connection_matches_default_database(
            _resolved_backup(),
            _POSTGRESQL_DEFAULT,
            operation="capture",
        )

    def test_different_database_name_is_refused(self) -> None:
        with pytest.raises(
            BackupConfigurationError,
            match="names database 'other', but the default connection names 'app'",
        ):
            _ensure_backup_connection_matches_default_database(
                _resolved_backup(name="other"),
                _POSTGRESQL_DEFAULT,
                operation="capture",
            )

    def test_different_host_is_refused(self) -> None:
        with pytest.raises(
            BackupConfigurationError,
            match="documented proxy aliases",
        ):
            _ensure_backup_connection_matches_default_database(
                _resolved_backup(host="proxy"),
                _POSTGRESQL_DEFAULT,
                operation="capture",
            )

    def test_host_alias_opt_in_allows_a_different_host_and_port(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_ALLOW_DB_HOST_ALIAS", "1")

        _ensure_backup_connection_matches_default_database(
            _resolved_backup(host="proxy", port="6543"),
            _POSTGRESQL_DEFAULT,
            operation="capture",
        )

    def test_host_alias_opt_in_still_refuses_a_different_database(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_ALLOW_DB_HOST_ALIAS", "1")

        with pytest.raises(BackupConfigurationError, match="names database 'other'"):
            _ensure_backup_connection_matches_default_database(
                _resolved_backup(name="other", host="proxy"),
                _POSTGRESQL_DEFAULT,
                operation="capture",
            )

    def test_different_port_is_refused(self) -> None:
        with pytest.raises(
            BackupConfigurationError,
            match="documented proxy aliases",
        ):
            _ensure_backup_connection_matches_default_database(
                _resolved_backup(port="6543"),
                _POSTGRESQL_DEFAULT,
                operation="capture",
            )

    def test_absent_port_matches_the_postgresql_default(self) -> None:
        _ensure_backup_connection_matches_default_database(
            _resolved_backup(port=""),
            {**_POSTGRESQL_DEFAULT, "PORT": ""},
            operation="capture",
        )

    def test_default_connection_source_is_not_checked(self) -> None:
        _ensure_backup_connection_matches_default_database(
            ResolvedBackupConnection(dict(_POSTGRESQL_DEFAULT), None, "default"),
            {"NAME": "different", "HOST": "elsewhere", "PORT": "6543"},
            operation="capture",
        )

    def test_non_postgresql_backup_connection_is_not_checked(self) -> None:
        _ensure_backup_connection_matches_default_database(
            _resolved_backup(engine="django.db.backends.sqlite3", name="other"),
            _POSTGRESQL_DEFAULT,
            operation="capture",
        )


class TestGuardedBackupConnectionResolution:
    def test_capture_applies_the_identity_guard_before_the_role_query(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_DB_URL", "postgresql://backup@db/other")
        monkeypatch.setattr(
            connection_module,
            "_open_connection",
            lambda _connection: pytest.fail("no connection expected"),
        )

        with pytest.raises(BackupConfigurationError, match="names database 'other'"):
            resolve_guarded_backup_connection(_POSTGRESQL_DEFAULT, operation="capture")

    def test_dry_run_restore_checks_identity_without_a_role_query(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_DB_URL", "postgresql://backup@db/app")
        monkeypatch.setattr(
            connection_module,
            "_open_connection",
            lambda _connection: pytest.fail("no connection expected"),
        )

        resolved = resolve_guarded_backup_connection(
            _POSTGRESQL_DEFAULT,
            operation="restore",
            verify_role=False,
        )

        assert resolved.settings["NAME"] == "app"
        assert resolved.source == "QS_BACKUPS_DB_URL"

    def test_dry_run_restore_still_refuses_a_mismatched_target(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_DB_URL", "postgresql://backup@db/other")

        with pytest.raises(BackupConfigurationError, match="names database 'other'"):
            resolve_guarded_backup_connection(
                _POSTGRESQL_DEFAULT,
                operation="restore",
                verify_role=False,
            )

    def test_lifecycle_applies_the_identity_guard_without_a_role_query(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_DB_URL", "postgresql://backup@db/app")
        monkeypatch.setattr(
            connection_module,
            "_open_connection",
            lambda _connection: pytest.fail("no role query expected"),
        )

        resolved = resolve_guarded_backup_connection(
            _POSTGRESQL_DEFAULT,
            operation="lifecycle",
            verify_role=False,
        )

        assert resolved.settings["NAME"] == "app"
        assert resolved.source == "QS_BACKUPS_DB_URL"

    def test_lifecycle_still_refuses_a_mismatched_target(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_DB_URL", "postgresql://backup@db/other")

        with pytest.raises(BackupConfigurationError, match="names database 'other'"):
            resolve_guarded_backup_connection(
                _POSTGRESQL_DEFAULT,
                operation="lifecycle",
                verify_role=False,
            )

    @pytest.mark.parametrize("operation", ["capture", "restore"])
    def test_execute_applies_the_role_guard(
        self, monkeypatch: pytest.MonkeyPatch, operation: str
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_DB_URL", "postgresql://backup@db/app")
        _patch_connection(monkeypatch, [("runtime_role", False, False)])

        with pytest.raises(
            BackupConfigurationError,
            match="never run under the restricted runtime role",
        ):
            resolve_guarded_backup_connection(
                _POSTGRESQL_DEFAULT,
                operation=operation,
            )

    @pytest.mark.parametrize("verify_role", [True, False])
    def test_unknown_operation_is_refused(self, verify_role: bool) -> None:
        with pytest.raises(ValueError, match="Unsupported backup connection"):
            resolve_guarded_backup_connection(
                _POSTGRESQL_DEFAULT,
                operation="prune",
                verify_role=verify_role,
            )


class TestTargetRuntimeConnection:
    def test_dedicated_backup_url_wins(self) -> None:
        resolved = resolve_target_runtime_connection(
            {
                "QS_BACKUPS_DB_URL": "postgresql://backup@db/target",
                "DATABASE_PUBLIC_URL": "postgresql://public@db/public",
                "DATABASE_URL": "postgresql://super@db/super",
            }
        )

        assert resolved is not None
        assert resolved.settings["NAME"] == "target"
        assert resolved.source == "target runtime QS_BACKUPS_DB_URL"

    def test_public_url_is_preferred_over_a_private_database_url(self) -> None:
        resolved = resolve_target_runtime_connection(
            {
                "DATABASE_PUBLIC_URL": "postgresql://public@db/public",
                "DATABASE_URL": "postgresql://super@db/super",
            }
        )

        assert resolved is not None
        assert resolved.settings["NAME"] == "public"
        assert resolved.source == "target runtime DATABASE_PUBLIC_URL"

    def test_missing_target_url_keeps_the_source_database(self) -> None:
        assert resolve_target_runtime_connection({"MEDIA_ROOT": "/tmp/media"}) is None

    def test_malformed_target_url_fails_closed(self) -> None:
        with pytest.raises(BackupConfigurationError, match="DATABASE_URL"):
            resolve_target_runtime_connection(
                {"DATABASE_URL": "postgresql://backup@db:5432"}
            )


class TestPrivilegeGuard:
    def test_non_postgresql_is_not_checked(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            connection_module,
            "_open_connection",
            lambda _connection: pytest.fail("no connection expected"),
        )

        _ensure_backup_connection_is_privileged(
            ResolvedBackupConnection(dict(_SQLITE_DEFAULT), None, "default"),
            operation="capture",
        )

    @pytest.mark.parametrize("operation", ["capture", "restore"])
    def test_restricted_role_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, operation: str
    ) -> None:
        cursor = _patch_connection(monkeypatch, [("runtime_role", False, False)])

        with pytest.raises(
            BackupConfigurationError,
            match="never run under the restricted runtime role",
        ):
            _ensure_backup_connection_is_privileged(
                ResolvedBackupConnection(dict(_POSTGRESQL_DEFAULT), None, "default"),
                operation=operation,
            )

        assert len(cursor.executed) == 1

    def test_bypass_rls_capture_is_allowed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _patch_connection(monkeypatch, [("backup_role", False, True)])

        _ensure_backup_connection_is_privileged(
            ResolvedBackupConnection(dict(_POSTGRESQL_DEFAULT), None, "default"),
            operation="capture",
        )

        assert len(cursor.executed) == 1

    def test_bypass_rls_restore_that_owns_every_table_is_allowed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _patch_connection(
            monkeypatch,
            [("backup_role", False, True), (0,)],
        )

        _ensure_backup_connection_is_privileged(
            ResolvedBackupConnection(dict(_POSTGRESQL_DEFAULT), None, "default"),
            operation="restore",
        )

        assert len(cursor.executed) == 2

    def test_bypass_rls_restore_still_requires_ownership(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_connection(monkeypatch, [("backup_role", False, True), (1,)])

        with pytest.raises(BackupConfigurationError, match="does not own 1 table"):
            _ensure_backup_connection_is_privileged(
                ResolvedBackupConnection(dict(_POSTGRESQL_DEFAULT), None, "default"),
                operation="restore",
            )

    def test_superuser_skips_the_ownership_query(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _patch_connection(monkeypatch, [("postgres", True, True)])

        _ensure_backup_connection_is_privileged(
            ResolvedBackupConnection(dict(_POSTGRESQL_DEFAULT), None, "default"),
            operation="restore",
        )

        assert len(cursor.executed) == 1

    def test_unknown_operation_is_refused(self) -> None:
        with pytest.raises(ValueError, match="Unsupported backup connection"):
            _ensure_backup_connection_is_privileged(
                ResolvedBackupConnection(dict(_SQLITE_DEFAULT), None, "default"),
                operation="prune",
            )


class TestOpenConnection:
    def test_url_connection_is_closed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import psycopg2

        closed: list[bool] = []

        class _Handle:
            @contextmanager
            def cursor(self) -> Iterator[str]:
                yield "cursor"

            def close(self) -> None:
                closed.append(True)

        monkeypatch.setattr(psycopg2, "connect", lambda _url: _Handle())

        with _open_connection(
            ResolvedBackupConnection(
                dict(_POSTGRESQL_DEFAULT),
                "postgresql://super@db/app",
                "DATABASE_URL",
            )
        ) as cursor:
            assert cursor == "cursor"

        assert closed == [True]

    def test_connection_failure_is_a_configuration_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import psycopg2

        def fail(_url: str) -> Any:
            raise psycopg2.OperationalError("connection refused")

        monkeypatch.setattr(psycopg2, "connect", fail)

        with pytest.raises(
            BackupConfigurationError,
            match="Unable to open the privileged backup connection from DATABASE_URL",
        ):
            with _open_connection(
                ResolvedBackupConnection(
                    dict(_POSTGRESQL_DEFAULT),
                    "postgresql://super@db/app",
                    "DATABASE_URL",
                )
            ):
                pytest.fail("no cursor expected")

    def test_connection_failure_never_echoes_psycopg2_text(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import psycopg2

        def fail(_url: str) -> Any:
            raise psycopg2.OperationalError(
                "could not translate host name postgresql://super:s3cr3t-connect@db/app"
            )

        monkeypatch.setattr(psycopg2, "connect", fail)

        with pytest.raises(BackupConfigurationError) as failure:
            with _open_connection(
                ResolvedBackupConnection(
                    dict(_POSTGRESQL_DEFAULT),
                    "postgresql://super@db/app",
                    "DATABASE_URL",
                )
            ):
                pytest.fail("no cursor expected")

        message = str(failure.value)
        assert "s3cr3t-connect" not in message
        assert "could not translate host name" not in message
        assert "OperationalError" in message
        assert "DATABASE_URL" in message
        assert failure.value.__cause__ is None
