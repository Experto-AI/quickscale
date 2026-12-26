"""Direct controls for the read-only source-history helpers."""

from __future__ import annotations

import sys
import types
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

import pytest

from quickscale_core._recorded_purge_registry import RecordedPurgeSource
from quickscale_core.dr_engine import _source_history
from quickscale_core.dr_engine._source_history import (
    _parse_completed_at,
    _parse_optional_completed_at,
    _read_only_source_cursor,
    _read_source_table,
    _record_from_row,
    read_recorded_purges_over_connection,
)
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked

_ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
_PURGE = uuid.UUID("55555555-5555-4555-8555-555555555555")
_COMPLETED = datetime(2026, 1, 2, tzinfo=timezone.utc)


def test_parse_completed_at_refuses_an_invalid_value() -> None:
    with pytest.raises(BackupRestoreBlocked, match="no valid completion time"):
        _parse_completed_at("not-a-timestamp")


def test_parse_optional_completed_at_parses_a_present_value() -> None:
    assert _parse_optional_completed_at("2026-01-02T00:00:00+00:00") == _COMPLETED
    assert _parse_optional_completed_at(None) is None
    assert _parse_optional_completed_at("  ") is None


def test_source_cursor_requires_a_resolved_url() -> None:
    connection = types.SimpleNamespace(url="")

    with (
        pytest.raises(BackupRestoreBlocked, match="did not resolve"),
        _read_only_source_cursor(connection),  # type: ignore[arg-type]
    ):
        pass


class _FakeSessionConnection:
    def __init__(self, *, fail_session: bool) -> None:
        self._fail_session = fail_session
        self.closed = False

    def set_session(self, **kwargs: Any) -> None:
        if self._fail_session:
            raise _FakePsycopg2Error("session refused")

    def cursor(self) -> Any:
        raise AssertionError("cursor must not open after a refused session")

    def close(self) -> None:
        self.closed = True


class _FakePsycopg2Error(Exception):
    pass


def test_source_cursor_refuses_a_session_that_cannot_go_read_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _FakeSessionConnection(fail_session=True)
    fake_psycopg2 = types.ModuleType("psycopg2")
    fake_psycopg2.Error = _FakePsycopg2Error  # type: ignore[attr-defined]
    fake_psycopg2.connect = lambda url: connection  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "psycopg2", fake_psycopg2)
    source_connection = types.SimpleNamespace(url="postgres://source/db")

    with (
        pytest.raises(BackupRestoreBlocked, match="could not open a read-only session"),
        _read_only_source_cursor(source_connection),  # type: ignore[arg-type]
    ):
        pass

    assert connection.closed is True


def test_three_column_row_leaves_effects_completion_unknown() -> None:
    record = _record_from_row("history_table", (_ORG, _PURGE, _COMPLETED))

    assert record.organization_id == _ORG
    assert record.purge_id == _PURGE
    assert record.effects_completed_at is None


def test_malformed_validated_row_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    from quickscale_core._purge_authority_types import PurgeAuthorityError

    def broken(record: Any, *, table_name: str) -> Any:
        raise PurgeAuthorityError("malformed")

    monkeypatch.setattr(_source_history, "_validate_purge_history_record", broken)

    with pytest.raises(BackupRestoreBlocked, match="malformed row"):
        _record_from_row("history_table", (_ORG, _PURGE, _COMPLETED, _COMPLETED))


class _SourceCursor:
    """Cursor playing planned execute outcomes then serving planned rows."""

    def __init__(
        self,
        outcomes: list[Any],
        *,
        rows: list[tuple[Any, ...]] | None = None,
    ) -> None:
        self._outcomes = list(outcomes)
        self._rows = rows or []
        self.statements: list[Any] = []

    def execute(self, statement: Any) -> None:
        self.statements.append(statement)
        if self._outcomes:
            outcome = self._outcomes.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome

    def fetchone(self) -> tuple[Any, ...]:
        return ("on",)

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows


@contextmanager
def _cursor_context(cursor: _SourceCursor) -> Any:
    yield cursor


def _patch_cursor(monkeypatch: pytest.MonkeyPatch, cursor: _SourceCursor) -> None:
    monkeypatch.setattr(
        _source_history,
        "_read_only_source_cursor",
        lambda connection: _cursor_context(cursor),
    )


def _source() -> RecordedPurgeSource:
    return RecordedPurgeSource(
        table_name="tombstones",
        organization_column="organization_id",
        purged_at_column="purged_at",
    )


def test_recorded_purges_without_sources_read_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "quickscale_core._recorded_purge_registry.registered_recorded_purge_sources",
        lambda: (),
    )

    assert (
        read_recorded_purges_over_connection(
            types.SimpleNamespace(url="postgres://source/db"),  # type: ignore[arg-type]
            label="destination",
        )
        == ()
    )


def test_recorded_purges_read_and_sort_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    cursor = _SourceCursor(
        [None],
        rows=[
            (str(uuid.UUID(int=9)), "2026-02-01T00:00:00+00:00"),
            (str(_ORG), "2026-01-01T00:00:00+00:00"),
        ],
    )
    _patch_cursor(monkeypatch, cursor)
    monkeypatch.setattr(
        "quickscale_core._recorded_purge_registry.registered_recorded_purge_sources",
        lambda: (_source(),),
    )

    records = read_recorded_purges_over_connection(
        types.SimpleNamespace(url="postgres://source/db"),  # type: ignore[arg-type]
        label="destination",
    )

    assert [record.organization_id for record in records] == [
        _ORG,
        uuid.UUID(int=9),
    ]


def test_recorded_purges_skip_a_missing_tombstone_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from psycopg2 import errors as pg_errors

    cursor = _SourceCursor([None, pg_errors.UndefinedTable("missing")])
    _patch_cursor(monkeypatch, cursor)
    monkeypatch.setattr(
        "quickscale_core._recorded_purge_registry.registered_recorded_purge_sources",
        lambda: (_source(),),
    )

    assert (
        read_recorded_purges_over_connection(
            types.SimpleNamespace(url="postgres://source/db"),  # type: ignore[arg-type]
            label="destination",
        )
        == ()
    )


def test_recorded_purges_refuse_an_unreadable_tombstone_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = _SourceCursor([None, RuntimeError("boom")])
    _patch_cursor(monkeypatch, cursor)
    monkeypatch.setattr(
        "quickscale_core._recorded_purge_registry.registered_recorded_purge_sources",
        lambda: (_source(),),
    )

    with pytest.raises(BackupRestoreBlocked, match="could not be read"):
        read_recorded_purges_over_connection(
            types.SimpleNamespace(url="postgres://source/db"),  # type: ignore[arg-type]
            label="destination",
        )


def test_source_table_without_effects_column_reads_as_unknown_effects() -> None:
    from psycopg2 import errors as pg_errors

    cursor = _SourceCursor(
        [pg_errors.UndefinedColumn("no effects column"), None],
        rows=[(_ORG, _PURGE, _COMPLETED)],
    )

    records = _read_source_table(cursor, "history_table")

    assert len(records) == 1
    assert records[0].effects_completed_at is None
    assert len(cursor.statements) == 2


def test_source_table_generic_read_failure_is_refused() -> None:
    cursor = _SourceCursor([RuntimeError("boom")])

    with pytest.raises(BackupRestoreBlocked, match="could not be read over"):
        _read_source_table(cursor, "history_table")
