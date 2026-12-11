"""Native schema work uses the shared one-shot privileged command mode.

The native existing-project and ``--no-docker`` apply paths run Django in the
project's own environment.  Their migration and cache-table children must
select the sanctioned privileged command mode and clear the restricted runtime
URL, while the surrounding environment (and ordinary serving) keeps its runtime
credential.  Django's ``createcachetable`` creates a table only for a
database-backed cache and is a no-op for every other backend.
"""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from quickscale_cli.commands._runtime import _run_local_migrations, _run_migrations
from quickscale_core.runtime.privilege import (
    PRIVILEGE_MODE_PRIVILEGED,
    PRIVILEGE_MODE_SERVING,
    privilege_mode,
)

_RUN_COMMAND = "quickscale_cli.commands._git_ops._run_command"

_MIGRATE_ARGV = ["poetry", "run", "python", "manage.py", "migrate"]
_CACHE_ARGV = ["poetry", "run", "python", "manage.py", "createcachetable"]

_PRIVILEGE_SELECTORS = (
    "QS_PRIVILEGED_COMMAND",
    "QS_ALLOW_BYPASSRLS",
    "QS_NON_DB_COMMAND",
)


def test_native_schema_bootstrap_runs_privileged_migrate_and_cache() -> None:
    """Migrations and the cache-table bootstrap select their one-shot modes."""
    with patch(_RUN_COMMAND, return_value=(True, "")) as run:
        assert _run_migrations(Path("/tmp/proj")) is True

    calls = run.call_args_list
    assert [call.args[0] for call in calls] == [_MIGRATE_ARGV, _CACHE_ARGV]
    assert [call.kwargs["env"]["QS_PRIVILEGED_COMMAND"] for call in calls] == [
        "migrate",
        "createcachetable",
    ]
    for call in calls:
        assert call.kwargs["env"]["QS_RUNTIME_DB_URL"] == ""

    with patch.dict(os.environ, calls[0].kwargs["env"], clear=True):
        assert privilege_mode() == PRIVILEGE_MODE_PRIVILEGED


def test_native_schema_bootstrap_stops_before_cache_when_migration_fails() -> None:
    """A failed migration prevents the cache-table child from running."""
    with patch(_RUN_COMMAND, return_value=(False, "migration failed")) as run:
        assert _run_migrations(Path("/tmp/proj")) is False

    assert [call.args[0] for call in run.call_args_list] == [_MIGRATE_ARGV]


def test_native_schema_bootstrap_reports_cache_table_failure() -> None:
    """A failed cache-table bootstrap fails the local schema step."""
    with patch(
        _RUN_COMMAND,
        side_effect=[(True, ""), (False, "cache table failed")],
    ) as run:
        assert _run_migrations(Path("/tmp/proj")) is False

    assert [call.args[0] for call in run.call_args_list] == [_MIGRATE_ARGV, _CACHE_ARGV]


def test_native_schema_bootstrap_removes_a_conflicting_non_db_selector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The mutually exclusive non-database selector never reaches a child."""
    monkeypatch.setenv("QS_NON_DB_COMMAND", "collectstatic")

    with patch(_RUN_COMMAND, return_value=(True, "")) as run:
        assert _run_migrations(Path("/tmp/proj")) is True

    for call in run.call_args_list:
        assert "QS_NON_DB_COMMAND" not in call.kwargs["env"]


def test_native_schema_bootstrap_leaves_the_serving_environment_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only the children are privileged; the caller keeps its serving role."""
    runtime_url = "postgresql://runtime:secret@db:5432/project"
    monkeypatch.setenv("QS_RUNTIME_DB_URL", runtime_url)
    for selector in _PRIVILEGE_SELECTORS:
        monkeypatch.delenv(selector, raising=False)

    with patch(_RUN_COMMAND, return_value=(True, "")):
        assert _run_migrations(Path("/tmp/proj")) is True

    assert os.environ["QS_RUNTIME_DB_URL"] == runtime_url
    assert "QS_PRIVILEGED_COMMAND" not in os.environ
    assert privilege_mode() == PRIVILEGE_MODE_SERVING


def test_local_migration_failure_propagates_from_the_step() -> None:
    """The local apply migration step fails when its schema child fails."""
    with patch(
        "quickscale_cli.commands._runtime._run_migrations",
        return_value=False,
    ) as migrate:
        assert _run_local_migrations(Path("/tmp/proj")) is False
    migrate.assert_called_once_with(Path("/tmp/proj"))
