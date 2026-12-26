"""Direct controls for catalog identity and same-catalog probe helpers."""

from __future__ import annotations

import sys
import time
import types
from collections import deque
from typing import Any

import pytest

from quickscale_core.dr_engine import _catalog_boundary, _metadata
from quickscale_core.dr_engine._catalog_boundary import (
    _await_async_ready,
    _canonical_catalog_identity,
    _lease_reaches_same_catalog,
    _lease_reaches_same_catalog_probe,
    _mark_lifecycle_session,
    _validate_catalog_target_shape,
    has_explicit_endpoint_identity,
)
from quickscale_core.dr_engine._errors import BackupConfigurationError

_SETTINGS: dict[str, Any] = {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": "appdb",
    "USER": "reader",
    "PASSWORD": "secret",
    "HOST": "db.example",
    "PORT": "5432",
}


@pytest.mark.parametrize("port", [True, 5432.5])
def test_catalog_shape_refuses_unusable_port_types(port: Any) -> None:
    with pytest.raises(BackupConfigurationError, match="canonical catalog"):
        _validate_catalog_target_shape("django.db.backends.postgresql", "h", port, {})


def test_catalog_shape_refuses_an_inherited_host_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PGHOST", "first.example,second.example")

    with pytest.raises(BackupConfigurationError, match="canonical catalog"):
        _validate_catalog_target_shape("django.db.backends.postgresql", "", None, {})


def test_canonical_identity_refuses_a_non_mapping() -> None:
    with pytest.raises(BackupConfigurationError, match="canonical catalog"):
        _canonical_catalog_identity("not-a-mapping")  # type: ignore[arg-type]


def test_canonical_identity_refuses_an_incomplete_resolved_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        _metadata,
        "_source_database_identity",
        lambda settings: {"engine": "", "name": "appdb", "host": "db.example"},
    )

    with pytest.raises(BackupConfigurationError, match="canonical catalog"):
        _canonical_catalog_identity(dict(_SETTINGS))


class _ExplodingCursorConnection:
    def cursor(self) -> Any:
        raise RuntimeError("no cursor")


def test_mark_lifecycle_session_refuses_an_unmarkable_session() -> None:
    with pytest.raises(BackupConfigurationError, match="Unable to mark"):
        _mark_lifecycle_session(_ExplodingCursorConnection())


class _FakeAsyncConnection:
    def __init__(
        self,
        states: list[Any],
        *,
        fileno_raises: bool = False,
    ) -> None:
        self._states: deque[Any] = deque(states)
        self._fileno_raises = fileno_raises

    def poll(self) -> Any:
        return self._states.popleft()

    def fileno(self) -> int:
        if self._fileno_raises:
            raise OSError("no fd")
        return 7


def _poll_constants() -> tuple[Any, Any, Any]:
    import psycopg2.extensions as extensions

    return extensions.POLL_OK, extensions.POLL_READ, extensions.POLL_WRITE


def test_await_async_ready_accepts_an_immediately_ready_connection() -> None:
    poll_ok, _poll_read, _poll_write = _poll_constants()

    assert _await_async_ready(_FakeAsyncConnection([poll_ok]), 10.0) is True


def test_await_async_ready_waits_for_writable_then_readable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    poll_ok, poll_read, poll_write = _poll_constants()
    monkeypatch.setattr(
        "select.select",
        lambda readable, writable, exceptional, timeout=None: (
            readable,
            writable,
            [],
        ),
    )

    connection = _FakeAsyncConnection([poll_write, poll_read, poll_ok])

    assert _await_async_ready(connection, time.monotonic() + 10) is True


def test_await_async_ready_refuses_when_no_fd_is_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _poll_ok, poll_read, poll_write = _poll_constants()
    monkeypatch.setattr(
        "select.select",
        lambda readable, writable, exceptional, timeout=None: ([], [], []),
    )

    assert (
        _await_async_ready(_FakeAsyncConnection([poll_write]), time.monotonic() + 10)
        is False
    )
    assert (
        _await_async_ready(_FakeAsyncConnection([poll_read]), time.monotonic() + 10)
        is False
    )


def test_await_async_ready_refuses_unknown_state_and_missing_fd() -> None:
    poll_ok, _poll_read, poll_write = _poll_constants()

    assert _await_async_ready(_FakeAsyncConnection([999]), 10.0) is False
    assert (
        _await_async_ready(_FakeAsyncConnection([poll_write], fileno_raises=True), 10.0)
        is False
    )
    assert poll_ok is not None


def test_await_async_ready_refuses_after_the_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _poll_ok, _poll_read, poll_write = _poll_constants()
    now = [100.0]

    def monotonic() -> float:
        return now[0]

    def writable_select(
        readable: Any, writable: Any, exceptional: Any, timeout: Any = None
    ) -> Any:
        now[0] += 30.0
        return ([], writable, [])

    monkeypatch.setattr(time, "monotonic", monotonic)
    monkeypatch.setattr("select.select", writable_select)
    connection = _FakeAsyncConnection([poll_write, poll_write])

    assert _await_async_ready(connection, 110.0) is False


def test_lease_probe_spawn_failure_is_never_proof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken_popen(*args: Any, **kwargs: Any) -> Any:
        raise OSError("cannot spawn")

    monkeypatch.setattr(_catalog_boundary, "_POPEN", broken_popen)

    assert _lease_reaches_same_catalog(object(), dict(_SETTINGS)) is False


class _ExplodingProcess:
    returncode = 1

    def communicate(self, *, timeout: float) -> tuple[str, str]:
        raise TimeoutError("child stalled")

    def kill(self) -> None:
        raise RuntimeError("kill failed")

    def wait(self) -> None:
        raise RuntimeError("wait failed")


def test_lease_probe_cleanup_failure_is_never_proof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        _catalog_boundary, "_POPEN", lambda *args, **kwargs: _ExplodingProcess()
    )

    assert _lease_reaches_same_catalog(object(), dict(_SETTINGS)) is False


class _ProbeCursor:
    def __init__(self, row: Any) -> None:
        self._row = row
        self.statements: list[tuple[Any, Any]] = []

    def execute(self, statement: Any, parameters: Any = None) -> None:
        self.statements.append((statement, parameters))

    def fetchone(self) -> Any:
        return self._row


class _ProbeConnection:
    def __init__(self, cursor: _ProbeCursor, *, close_raises: bool = False) -> None:
        self._cursor = cursor
        self._close_raises = close_raises
        self.closed = False

    def cursor(self) -> _ProbeCursor:
        return self._cursor

    def close(self) -> None:
        self.closed = True
        if self._close_raises:
            raise RuntimeError("close failed")


def _held() -> types.SimpleNamespace:
    return types.SimpleNamespace(
        backend_pid=42,
        key=(7 << 32) | 9,
        session_marker="marker-1",
    )


def _install_probe_connect(
    monkeypatch: pytest.MonkeyPatch,
    connection: _ProbeConnection,
    *,
    verdicts: list[bool],
) -> dict[str, Any]:
    captured: dict[str, Any] = {}

    def connect(**kwargs: Any) -> _ProbeConnection:
        captured.update(kwargs)
        return connection

    fake = types.ModuleType("psycopg2")
    fake.connect = connect  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "psycopg2", fake)
    answers: deque[bool] = deque(verdicts)
    monkeypatch.setattr(
        _catalog_boundary,
        "_await_async_ready",
        lambda conn, deadline: answers.popleft(),
    )
    return captured


def test_same_catalog_probe_requires_a_session_marker() -> None:
    held = types.SimpleNamespace(backend_pid=42, key=1, session_marker="")

    assert _lease_reaches_same_catalog_probe(held, dict(_SETTINGS)) is False


def test_same_catalog_probe_connect_failure_is_never_proof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken_connect(**kwargs: Any) -> Any:
        raise RuntimeError("unreachable")

    fake = types.ModuleType("psycopg2")
    fake.connect = broken_connect  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "psycopg2", fake)

    assert _lease_reaches_same_catalog_probe(_held(), dict(_SETTINGS)) is False


@pytest.mark.parametrize(
    "verdicts",
    [[False], [True, False], [True, True, False]],
)
def test_same_catalog_probe_refuses_whenever_a_wait_is_not_ready(
    monkeypatch: pytest.MonkeyPatch, verdicts: list[bool]
) -> None:
    cursor = _ProbeCursor((True,))
    connection = _ProbeConnection(cursor)
    _install_probe_connect(monkeypatch, connection, verdicts=verdicts)

    assert _lease_reaches_same_catalog_probe(_held(), dict(_SETTINGS)) is False
    assert connection.closed is True


@pytest.mark.parametrize("row", [(True,), (False,), None])
def test_same_catalog_probe_returns_the_existence_verdict(
    monkeypatch: pytest.MonkeyPatch, row: Any
) -> None:
    cursor = _ProbeCursor(row)
    connection = _ProbeConnection(cursor, close_raises=True)
    captured = _install_probe_connect(
        monkeypatch, connection, verdicts=[True, True, True]
    )

    result = _lease_reaches_same_catalog_probe(
        _held(),
        {**_SETTINGS, "OPTIONS": {"connect_timeout": "999"}},
    )

    assert result is (row == (True,))
    assert captured["connect_timeout"] == 10
    assert captured["dbname"] == "appdb"
    assert connection.closed is True
    assert cursor.statements[0][0] == "SET statement_timeout = '10s'"
    assert cursor.statements[1][1] == (42, 7, 9, "marker-1")


def test_same_catalog_probe_clamps_an_unusable_connect_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = _ProbeCursor((True,))
    connection = _ProbeConnection(cursor)
    captured = _install_probe_connect(
        monkeypatch, connection, verdicts=[True, True, True]
    )

    result = _lease_reaches_same_catalog_probe(
        _held(),
        {**_SETTINGS, "OPTIONS": {"connect_timeout": "bogus"}},
    )

    assert result is True
    assert captured["connect_timeout"] == 10


def test_explicit_endpoint_identity_refuses_options_overrides() -> None:
    assert (
        has_explicit_endpoint_identity({**_SETTINGS, "OPTIONS": {"host": "other"}})
        is False
    )
    assert has_explicit_endpoint_identity(dict(_SETTINGS)) is True
    assert has_explicit_endpoint_identity({**_SETTINGS, "HOST": ""}) is False
