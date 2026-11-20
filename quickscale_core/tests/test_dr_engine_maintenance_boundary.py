"""The DR engine refuses maintenance credentials from the serving process.

SA572: the refusal runs before any environment or dotenv read, so an inherited
``DATABASE_URL`` cannot turn the web worker into a backup client.  An
explicitly scoped operator job still resolves the privileged connection.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import quickscale_core.dr_engine._connection as connection_module
import quickscale_core.dr_engine._cross_database as cross_database_module
from quickscale_core.dr_engine._connection import (
    resolve_guarded_backup_connection,
    resolve_target_runtime_connection,
)
from quickscale_core.dr_engine._cross_database import resolve_cross_database_history
from quickscale_core.dr_engine.primitives import BackupConfigurationError
from quickscale_core.runtime.privilege import (
    MAINTENANCE_JOB_ENV_VAR,
    SERVING_PROCESS_ENV_VAR,
)

_POSTGRESQL_DEFAULT: dict[str, Any] = {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": "app",
    "USER": "runtime_role",
    "PASSWORD": "",
    "HOST": "db",
    "PORT": "5432",
}


@pytest.fixture(autouse=True)
def _clear_credential_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test's scope independent of the caller's environment."""
    # ``delenv`` records no undo for an absent key, so set an empty value for
    # the selectors: it records the caller's original value and restores it.
    for name in (SERVING_PROCESS_ENV_VAR, MAINTENANCE_JOB_ENV_VAR):
        monkeypatch.setenv(name, "")
    for name in ("DATABASE_URL", "QS_BACKUPS_DB_URL"):
        monkeypatch.delenv(name, raising=False)


def _refuse_any_credential_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make a credential read fail loudly if the boundary does not stop first."""

    def fail(*_args: object, **_kwargs: object) -> str:
        pytest.fail("the serving process read a credential source")

    monkeypatch.setattr(connection_module, "_read_configuration_value", fail)
    monkeypatch.setattr(connection_module, "_resolve_backup_connection", fail)


class TestResolverBoundary:
    def test_serving_process_refuses_before_reading_the_environment(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        monkeypatch.setenv("DATABASE_URL", "postgresql://super@db/app")
        _refuse_any_credential_read(monkeypatch)

        with pytest.raises(BackupConfigurationError) as failure:
            resolve_guarded_backup_connection(
                _POSTGRESQL_DEFAULT,
                operation="capture",
            )

        assert "serving web service" in str(failure.value)
        assert MAINTENANCE_JOB_ENV_VAR in str(failure.value)

    def test_serving_process_refuses_before_reading_the_dotenv_file(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        (tmp_path / ".env").write_text(
            "DATABASE_URL=postgresql://dotenv@db/app\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(
            connection_module,
            "_django_settings",
            SimpleNamespace(BASE_DIR=tmp_path),
        )
        _refuse_any_credential_read(monkeypatch)

        with pytest.raises(BackupConfigurationError, match="serving web service"):
            resolve_guarded_backup_connection(
                _POSTGRESQL_DEFAULT,
                operation="restore",
                verify_role=False,
            )

    @pytest.mark.parametrize("operation", ["capture", "restore", "lifecycle"])
    def test_every_guarded_operation_refuses_in_the_serving_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
        operation: str,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        _refuse_any_credential_read(monkeypatch)

        with pytest.raises(BackupConfigurationError, match="serving web service"):
            resolve_guarded_backup_connection(
                _POSTGRESQL_DEFAULT,
                operation=operation,
                verify_role=False,
            )

    def test_a_serving_process_is_refused_even_with_an_inherited_job_label(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, "backup-restore")
        monkeypatch.setenv("QS_BACKUPS_DB_URL", "postgresql://backup@db/app")
        _refuse_any_credential_read(monkeypatch)

        with pytest.raises(BackupConfigurationError, match="serving web service"):
            resolve_guarded_backup_connection(
                _POSTGRESQL_DEFAULT,
                operation="restore",
                verify_role=False,
            )

    def test_a_separate_operator_process_still_resolves(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, "backup-restore")
        monkeypatch.setenv("QS_BACKUPS_DB_URL", "postgresql://backup@db/app")

        resolved = resolve_guarded_backup_connection(
            _POSTGRESQL_DEFAULT,
            operation="restore",
            verify_role=False,
        )

        assert resolved.source == "QS_BACKUPS_DB_URL"
        assert resolved.settings["USER"] == "backup"

    def test_an_ordinary_operator_process_still_resolves(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_DB_URL", "postgresql://backup@db/app")

        resolved = resolve_guarded_backup_connection(
            _POSTGRESQL_DEFAULT,
            operation="capture",
            verify_role=False,
        )

        assert resolved.source == "QS_BACKUPS_DB_URL"


class TestTargetRuntimeBoundary:
    def test_serving_process_refuses_the_explicit_target_payload(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, "backup-sync")

        with pytest.raises(BackupConfigurationError, match="serving web service"):
            resolve_target_runtime_connection(
                {"DATABASE_URL": "postgresql://super@db/target"}
            )

    def test_a_separate_operator_process_resolves_the_target_payload(self) -> None:
        resolved = resolve_target_runtime_connection(
            {"DATABASE_URL": "postgresql://super@db/target"}
        )

        assert resolved is not None
        assert resolved.settings["NAME"] == "target"


class TestCrossDatabaseSourceBoundary:
    def test_serving_process_refuses_before_the_source_declaration_is_read(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, "backup-restore")

        def fail() -> str:
            pytest.fail("the serving process read the declared source URL")

        monkeypatch.setattr(cross_database_module, "_declared_source_url", fail)

        with pytest.raises(BackupConfigurationError, match="serving web service"):
            resolve_cross_database_history(
                artifact=SimpleNamespace(metadata_json=None),
                target_settings=_POSTGRESQL_DEFAULT,
            )

    def test_a_separate_operator_process_passes_the_source_guard(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, "backup-restore")

        history = resolve_cross_database_history(
            artifact=SimpleNamespace(metadata_json=None),
            target_settings=_POSTGRESQL_DEFAULT,
        )

        assert history.history == ()
        assert history.cross_database is False
