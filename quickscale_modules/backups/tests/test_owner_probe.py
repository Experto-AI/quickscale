"""In-process controls for the child-side owner-liveness probe helpers."""

from __future__ import annotations

import sys
import types
from collections import deque
from typing import Any

import pytest

from quickscale_modules_backups import _owner_probe
from quickscale_modules_backups._owner_probe import (
    _artifact_point_is_live,
    _execute_probe_query,
    _probe_parameters,
    _snapshot_point_is_live,
    owner_point_is_live_probe,
)


class _FakeCursor:
    """Queue-backed cursor: each execute consumes one planned result."""

    def __init__(self, results: list[tuple[list[tuple[Any, ...]], Any]]) -> None:
        self._results: deque[tuple[list[tuple[Any, ...]], Any]] = deque(results)
        self.calls: list[tuple[str, Any]] = []
        self._rows: list[tuple[Any, ...]] = []
        self._one: Any = None

    def execute(self, statement: str, parameters: Any = None) -> None:
        self.calls.append((statement, parameters))
        self._rows, self._one = self._results.popleft()

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def fetchone(self) -> Any:
        return self._one


class _AwaitControl:
    """Await-ready stub returning planned verdicts in order."""

    def __init__(self, verdicts: list[bool]) -> None:
        self._verdicts: deque[bool] = deque(verdicts)

    def __call__(self, probe: Any, deadline: float) -> bool:
        del probe, deadline
        return self._verdicts.popleft()


def _ready(monkeypatch: pytest.MonkeyPatch, verdicts: list[bool]) -> _AwaitControl:
    control = _AwaitControl(verdicts)
    monkeypatch.setattr(_owner_probe, "_await_async_ready", control)
    return control


class TestProbeParameters:
    def test_maps_settings_and_clamps_options_timeout(self) -> None:
        parameters = _probe_parameters(
            {
                "NAME": "owning",
                "USER": "reader",
                "PASSWORD": "secret",
                "HOST": "db.example",
                "PORT": "5432",
                "OPTIONS": {"connect_timeout": "999", "keepalives": 1},
            }
        )

        assert parameters == {
            "connect_timeout": 10,
            "dbname": "owning",
            "user": "reader",
            "password": "secret",
            "host": "db.example",
            "port": "5432",
            "keepalives": 1,
        }

    def test_missing_values_leave_only_the_default_timeout(self) -> None:
        assert _probe_parameters({}) == {"connect_timeout": 10}
        assert _probe_parameters({"NAME": "", "OPTIONS": "not-a-dict"}) == {
            "connect_timeout": 10
        }

    @pytest.mark.parametrize("raw_timeout", ["bogus", "0", "-5"])
    def test_unusable_timeout_falls_back_to_ten(self, raw_timeout: str) -> None:
        parameters = _probe_parameters({"OPTIONS": {"connect_timeout": raw_timeout}})

        assert parameters["connect_timeout"] == 10

    def test_small_options_timeout_is_kept_and_blank_options_dropped(self) -> None:
        parameters = _probe_parameters(
            {"OPTIONS": {"connect_timeout": "3", "application_name": ""}}
        )

        assert parameters == {"connect_timeout": 3}


class TestExecuteProbeQuery:
    def test_without_parameters_executes_the_bare_statement(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor([([], None)])
        _ready(monkeypatch, [True])

        assert _execute_probe_query(cursor, object(), 1.0, "SELECT 1") is True
        assert cursor.calls == [("SELECT 1", None)]

    def test_with_parameters_and_unready_probe_returns_false(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor([([], None)])
        _ready(monkeypatch, [False])

        result = _execute_probe_query(cursor, object(), 1.0, "SELECT %s", ["x"])

        assert result is False
        assert cursor.calls == [("SELECT %s", ["x"])]


class TestSnapshotPointIsLive:
    def test_unready_first_query_is_not_live(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor([([], None)])
        _ready(monkeypatch, [False])

        assert _snapshot_point_is_live(cursor, object(), 1.0, "snap-1") is False

    def test_deleted_and_unlinked_rows_are_skipped(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor([([("deleted", 7), ("complete", None)], None)])
        _ready(monkeypatch, [True])

        assert _snapshot_point_is_live(cursor, object(), 1.0, "snap-1") is False

    def test_unready_artifact_query_is_not_live(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor([([("complete", 7)], None), ([], None)])
        _ready(monkeypatch, [True, False])

        assert _snapshot_point_is_live(cursor, object(), 1.0, "snap-1") is False

    def test_deleted_artifact_row_continues_to_the_next_dump(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor(
            [
                ([("complete", 7), ("complete", 8)], None),
                ([], ("deleted", None)),
                ([], ("stored", None)),
            ]
        )
        _ready(monkeypatch, [True, True, True])

        assert _snapshot_point_is_live(cursor, object(), 1.0, "snap-1") is True

    def test_missing_artifact_row_is_not_live(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor([([("complete", 7)], None), ([], None)])
        _ready(monkeypatch, [True, True])

        assert _snapshot_point_is_live(cursor, object(), 1.0, "snap-1") is False


class TestArtifactPointIsLive:
    def test_unready_first_query_is_not_live(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor([([], None)])
        _ready(monkeypatch, [False])

        assert _artifact_point_is_live(cursor, object(), 1.0, "f.dump", "abc") is False

    def test_deleted_artifact_rows_are_skipped(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor(
            [([(3, "deleted", None), (4, "stored", "2026-01-01")], None)]
        )
        _ready(monkeypatch, [True])

        assert _artifact_point_is_live(cursor, object(), 1.0, "f.dump", "abc") is False

    def test_unready_linked_snapshot_query_is_not_live(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor([([(3, "stored", None)], None), ([], None)])
        _ready(monkeypatch, [True, False])

        assert _artifact_point_is_live(cursor, object(), 1.0, "f.dump", "abc") is False

    def test_deleted_linked_snapshot_continues_to_a_live_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor(
            [
                ([(3, "stored", None), (4, "stored", None)], None),
                ([("deleted",)], None),
                ([("complete",)], None),
            ]
        )
        _ready(monkeypatch, [True, True, True])

        assert _artifact_point_is_live(cursor, object(), 1.0, "f.dump", "abc") is True

    def test_no_live_linked_snapshot_is_not_live(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor(
            [
                ([(3, "stored", None)], None),
                ([("deleted",)], None),
            ]
        )
        _ready(monkeypatch, [True, True])

        assert _artifact_point_is_live(cursor, object(), 1.0, "f.dump", "abc") is False


class _FakeConnection:
    def __init__(self, cursor: _FakeCursor, *, close_raises: bool = False) -> None:
        self._cursor = cursor
        self._close_raises = close_raises
        self.closed = False

    def cursor(self) -> _FakeCursor:
        return self._cursor

    def close(self) -> None:
        self.closed = True
        if self._close_raises:
            raise RuntimeError("close failed")


def _install_connect(
    monkeypatch: pytest.MonkeyPatch, connection: _FakeConnection
) -> dict[str, Any]:
    captured: dict[str, Any] = {}

    def connect(**kwargs: Any) -> _FakeConnection:
        captured.update(kwargs)
        return connection

    fake = types.ModuleType("psycopg2")
    fake.connect = connect  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "psycopg2", fake)
    return captured


class TestOwnerPointIsLiveProbe:
    def test_unready_probe_is_not_live_and_closes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor([([], None)])
        connection = _FakeConnection(cursor)
        _install_connect(monkeypatch, connection)
        _ready(monkeypatch, [False])

        result = owner_point_is_live_probe(
            connection_settings={"NAME": "owning"},
            snapshot_id="snap-1",
            filename=None,
            checksum_sha256=None,
        )

        assert result is False
        assert connection.closed is True

    def test_failed_session_setup_is_not_live(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor([([], None)])
        connection = _FakeConnection(cursor)
        _install_connect(monkeypatch, connection)
        _ready(monkeypatch, [True, False])

        result = owner_point_is_live_probe(
            connection_settings={"NAME": "owning"},
            snapshot_id=None,
            filename="f.dump",
            checksum_sha256="abc",
        )

        assert result is False
        assert cursor.calls[0][0].startswith("SET statement_timeout")

    def test_snapshot_locator_proves_live_point_and_swallows_close_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor(
            [
                ([], None),
                ([("complete", 7)], None),
                ([], ("stored", None)),
            ]
        )
        connection = _FakeConnection(cursor, close_raises=True)
        captured = _install_connect(monkeypatch, connection)
        _ready(monkeypatch, [True, True, True, True])

        result = owner_point_is_live_probe(
            connection_settings={"NAME": "owning", "OPTIONS": {"connect_timeout": "4"}},
            snapshot_id="snap-1",
            filename=None,
            checksum_sha256=None,
        )

        assert result is True
        assert captured["async_"] is True
        assert captured["connect_timeout"] == 4
        assert captured["dbname"] == "owning"
        assert connection.closed is True

    def test_artifact_locator_without_live_snapshot_is_not_live(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cursor = _FakeCursor(
            [
                ([], None),
                ([(3, "stored", None)], None),
                ([("deleted",)], None),
            ]
        )
        connection = _FakeConnection(cursor)
        _install_connect(monkeypatch, connection)
        _ready(monkeypatch, [True, True, True, True])

        result = owner_point_is_live_probe(
            connection_settings={"NAME": "owning"},
            snapshot_id="",
            filename="f.dump",
            checksum_sha256="abc",
        )

        assert result is False
