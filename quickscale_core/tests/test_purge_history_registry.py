"""Tests for the purge-history table registry that scopes DR database dumps."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from quickscale_core import purge_authority
from quickscale_core.purge_authority import PurgeHistoryRecord

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)


def _record(
    table_name: str = "history",
    *,
    organization_id: uuid.UUID | None = None,
    completed_at: datetime = NOW,
    effects_completed_at: datetime | None = None,
) -> PurgeHistoryRecord:
    return PurgeHistoryRecord(
        table_name=table_name,
        organization_id=organization_id or uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=completed_at,
        effects_completed_at=effects_completed_at,
    )


@pytest.fixture(autouse=True)
def _isolated_registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep one test's registration out of every other test's dump command."""
    monkeypatch.setattr(purge_authority, "_PURGE_HISTORY_TABLES", set())
    monkeypatch.setattr(purge_authority, "_PURGE_HISTORY_SOURCES", {})
    yield


def test_register_purge_history_table_declares_the_table() -> None:
    purge_authority.register_purge_history_table("quickscale_orgs_purgehistory")

    assert purge_authority.registered_purge_history_tables() == (
        "quickscale_orgs_purgehistory",
    )


def test_registration_is_idempotent() -> None:
    purge_authority.register_purge_history_table("quickscale_orgs_purgehistory")
    purge_authority.register_purge_history_table("quickscale_orgs_purgehistory")

    assert purge_authority.registered_purge_history_tables() == (
        "quickscale_orgs_purgehistory",
    )


def test_registered_tables_are_sorted() -> None:
    purge_authority.register_purge_history_table("zzz_history")
    purge_authority.register_purge_history_table("aaa_history")

    assert purge_authority.registered_purge_history_tables() == (
        "aaa_history",
        "zzz_history",
    )


def test_table_name_is_stripped() -> None:
    purge_authority.register_purge_history_table("  quickscale_orgs_purgehistory  ")

    assert purge_authority.registered_purge_history_tables() == (
        "quickscale_orgs_purgehistory",
    )


def test_non_string_table_name_is_refused() -> None:
    with pytest.raises(TypeError, match="must be a string"):
        purge_authority.register_purge_history_table(42)  # type: ignore[arg-type]


def test_empty_table_name_is_refused() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        purge_authority.register_purge_history_table("   ")


def test_registration_requires_a_paired_reader_and_replayer() -> None:
    with pytest.raises(TypeError, match="both"):
        purge_authority.register_purge_history_table(
            "quickscale_orgs_purgehistory",
            read=lambda: (),
        )
    with pytest.raises(TypeError, match="both"):
        purge_authority.register_purge_history_table(
            "quickscale_orgs_purgehistory",
            reapply=lambda records: None,
        )


def test_read_purge_history_refuses_a_table_without_a_reader() -> None:
    purge_authority.register_purge_history_table("quickscale_orgs_purgehistory")

    with pytest.raises(
        purge_authority.PurgeAuthorityError,
        match="declares no reader",
    ):
        purge_authority.read_purge_history()


def test_read_purge_history_returns_source_rows_in_stable_order() -> None:
    first = _record("b_history")
    second = _record("a_history")
    purge_authority.register_purge_history_table(
        "b_history",
        read=lambda: (first,),
        reapply=lambda records: None,
    )
    purge_authority.register_purge_history_table(
        "a_history",
        read=lambda: (second,),
        reapply=lambda records: None,
    )

    assert purge_authority.read_purge_history() == (second, first)


def test_read_purge_history_keeps_the_latest_row_per_organization() -> None:
    organization = uuid.uuid4()
    older = _record(
        organization_id=organization,
        completed_at=NOW - timedelta(hours=1),
    )
    newer = _record(organization_id=organization, completed_at=NOW)
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (newer, older),
        reapply=lambda records: None,
    )

    assert purge_authority.read_purge_history() == (newer,)


def test_reader_failure_refuses_the_whole_history() -> None:
    def _fail() -> tuple[PurgeHistoryRecord, ...]:
        raise RuntimeError("table unavailable")

    purge_authority.register_purge_history_table(
        "history",
        read=_fail,
        reapply=lambda records: None,
    )

    with pytest.raises(
        purge_authority.PurgeAuthorityError,
        match="cannot be read",
    ):
        purge_authority.read_purge_history()


def test_malformed_records_are_refused() -> None:
    facts = SimpleNamespace(
        table_name="history",
        organization_id=uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=NOW,
    )
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (facts,),  # type: ignore[arg-type,return-value]
        reapply=lambda records: None,
    )

    with pytest.raises(
        purge_authority.PurgeAuthorityError,
        match="not a PurgeHistoryRecord",
    ):
        purge_authority.read_purge_history()


def test_naive_completion_time_is_refused() -> None:
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (
            _record(completed_at=datetime(2026, 11, 17, 12, 0)),  # noqa: DTZ001
        ),
        reapply=lambda records: None,
    )

    with pytest.raises(
        purge_authority.PurgeAuthorityError,
        match="not timezone-aware",
    ):
        purge_authority.read_purge_history()


def test_reapply_routes_records_to_their_own_source() -> None:
    first = _record("a_history")
    second = _record("b_history")
    seen: dict[str, tuple[PurgeHistoryRecord, ...]] = {}
    purge_authority.register_purge_history_table(
        "a_history",
        read=lambda: (first,),
        reapply=lambda records: seen.update(a=tuple(records)),
    )
    purge_authority.register_purge_history_table(
        "b_history",
        read=lambda: (second,),
        reapply=lambda records: seen.update(b=tuple(records)),
    )

    purge_authority.reapply_purge_history((second, first))

    assert seen == {"a": (first,), "b": (second,)}


def test_reapply_refuses_an_unregistered_table() -> None:
    with pytest.raises(
        purge_authority.PurgeAuthorityError,
        match="no longer registered",
    ):
        purge_authority.reapply_purge_history((_record("gone_history"),))


def test_reapply_failure_names_its_table() -> None:
    def _fail(records: object) -> None:
        raise RuntimeError("delete failed")

    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (),
        reapply=_fail,
    )

    with pytest.raises(
        purge_authority.PurgeAuthorityError,
        match="could not be re-applied",
    ):
        purge_authority.reapply_purge_history((_record("history"),))


def test_prepare_restore_runs_each_registered_hook() -> None:
    calls: list[str] = []
    purge_authority.register_purge_history_table(
        "a_history",
        read=lambda: (),
        reapply=lambda records: None,
        prepare_restore=lambda: calls.append("a"),
    )
    purge_authority.register_purge_history_table(
        "b_history",
        read=lambda: (),
        reapply=lambda records: None,
    )

    purge_authority.prepare_purge_history_restore()

    assert calls == ["a"]


def test_prepare_restore_failure_names_its_table() -> None:
    def _fail() -> None:
        raise RuntimeError("migration recorder unavailable")

    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (),
        reapply=lambda records: None,
        prepare_restore=_fail,
    )

    with pytest.raises(
        purge_authority.PurgeAuthorityError,
        match="could not be reconciled",
    ):
        purge_authority.prepare_purge_history_restore()


def test_merge_keeps_live_effects_when_captured_evidence_is_null() -> None:
    organization = uuid.uuid4()
    live = _record(
        organization_id=organization,
        completed_at=NOW,
        effects_completed_at=NOW + timedelta(hours=2),
    )
    captured = _record(
        organization_id=organization,
        completed_at=NOW,
        effects_completed_at=None,
    )

    assert purge_authority.merge_purge_history((live,), (captured,))[
        0
    ].effects_completed_at == NOW + timedelta(hours=2)
    assert purge_authority.merge_purge_history((captured,), (live,))[
        0
    ].effects_completed_at == NOW + timedelta(hours=2)


def test_merge_keeps_the_later_effects_completion() -> None:
    organization = uuid.uuid4()
    earlier = _record(
        organization_id=organization,
        completed_at=NOW,
        effects_completed_at=NOW + timedelta(hours=1),
    )
    later = _record(
        organization_id=organization,
        completed_at=NOW,
        effects_completed_at=NOW + timedelta(hours=2),
    )

    merged = purge_authority.merge_purge_history((later,), (earlier,))[0]
    assert merged.effects_completed_at == NOW + timedelta(hours=2)
    merged = purge_authority.merge_purge_history((earlier,), (later,))[0]
    assert merged.effects_completed_at == NOW + timedelta(hours=2)


def test_merge_keeps_an_unknown_effects_completion_unknown() -> None:
    organization = uuid.uuid4()
    first = _record(organization_id=organization, completed_at=NOW)
    second = _record(organization_id=organization, completed_at=NOW)

    assert (
        purge_authority.merge_purge_history((first,), (second,))[0].effects_completed_at
        is None
    )


def test_registration_requires_paired_replay_pending_hooks() -> None:
    with pytest.raises(TypeError, match="both"):
        purge_authority.register_purge_history_table(
            "history",
            read=lambda: (),
            reapply=lambda records: None,
            mark_replay_pending=lambda records: None,
        )
    with pytest.raises(TypeError, match="both"):
        purge_authority.register_purge_history_table(
            "history",
            read=lambda: (),
            reapply=lambda records: None,
            clear_replay_pending=lambda *_args: None,
        )


def test_registration_requires_read_and_reapply_for_marker_hooks() -> None:
    with pytest.raises(TypeError, match="read and reapply"):
        purge_authority.register_purge_history_table(
            "history",
            mark_replay_pending=lambda records: None,
            clear_replay_pending=lambda *_args: None,
        )


def test_replay_pending_marker_routes_records_to_their_own_source() -> None:
    first = _record("a_history")
    second = _record("b_history")
    seen: dict[str, tuple[PurgeHistoryRecord, ...]] = {}
    purge_authority.register_purge_history_table(
        "a_history",
        read=lambda: (first,),
        reapply=lambda records: None,
        mark_replay_pending=lambda records: seen.update(a=tuple(records)),
        clear_replay_pending=lambda *_args: None,
    )
    purge_authority.register_purge_history_table(
        "b_history",
        read=lambda: (second,),
        reapply=lambda records: None,
        mark_replay_pending=lambda records: seen.update(b=tuple(records)),
        clear_replay_pending=lambda *_args: None,
    )

    purge_authority.mark_purge_history_replay_pending((second, first))

    assert seen == {"a": (first,), "b": (second,)}


def test_replay_pending_marker_refuses_a_table_without_a_marker_hook() -> None:
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (),
        reapply=lambda records: None,
    )

    with pytest.raises(
        purge_authority.PurgeAuthorityError,
        match="cannot record a replay-pending marker",
    ):
        purge_authority.mark_purge_history_replay_pending((_record("history"),))


def test_replay_pending_marker_refuses_an_unregistered_table() -> None:
    with pytest.raises(
        purge_authority.PurgeAuthorityError,
        match="no longer registered",
    ):
        purge_authority.mark_purge_history_replay_pending((_record("gone"),))


def test_replay_pending_marker_failure_names_its_table() -> None:
    def _fail(records: object) -> None:
        raise RuntimeError("marker write failed")

    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (),
        reapply=lambda records: None,
        mark_replay_pending=_fail,
        clear_replay_pending=lambda *_args: None,
    )

    with pytest.raises(
        purge_authority.PurgeAuthorityError,
        match="could not be recorded",
    ):
        purge_authority.mark_purge_history_replay_pending((_record("history"),))


def test_registration_rejects_a_zero_argument_clear_hook() -> None:
    """An old no-argument clearer is refused before a destructive restore."""
    with pytest.raises(TypeError, match="generation token"):
        purge_authority.register_purge_history_table(
            "legacy_history",
            read=lambda: (),
            reapply=lambda records: None,
            mark_replay_pending=lambda records: None,
            clear_replay_pending=lambda: None,
        )


def test_registration_rejects_a_clear_hook_needing_a_third_argument() -> None:
    """A clearer that cannot bind exactly two values fails registration."""
    with pytest.raises(TypeError, match="generation token"):
        purge_authority.register_purge_history_table(
            "third_argument_history",
            read=lambda: (),
            reapply=lambda records: None,
            mark_replay_pending=lambda records: None,
            clear_replay_pending=lambda token, attempt, extra: None,
        )


def test_clear_replay_pending_calls_each_registered_source() -> None:
    calls: list[str] = []
    purge_authority.register_purge_history_table(
        "a_history",
        read=lambda: (),
        reapply=lambda records: None,
        mark_replay_pending=lambda records: None,
        clear_replay_pending=lambda *_args: calls.append("a"),
    )
    purge_authority.register_purge_history_table(
        "b_history",
        read=lambda: (),
        reapply=lambda records: None,
        mark_replay_pending=lambda records: None,
        clear_replay_pending=lambda *_args: calls.append("b"),
    )

    purge_authority.clear_purge_history_replay_pending(
        (_record("b_history"), _record("a_history")),
        {},
    )

    assert calls == ["a", "b"]


def test_clear_replay_pending_refuses_a_table_without_a_clearer() -> None:
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (),
        reapply=lambda records: None,
    )

    with pytest.raises(
        purge_authority.PurgeAuthorityError,
        match="cannot be cleared",
    ):
        purge_authority.clear_purge_history_replay_pending((_record("history"),), {})


def test_clear_replay_pending_without_records_does_nothing() -> None:
    purge_authority.clear_purge_history_replay_pending((), {})


def test_replay_pending_marker_runs_without_known_records() -> None:
    seen: list[tuple[PurgeHistoryRecord, ...]] = []
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (),
        reapply=lambda records: None,
        mark_replay_pending=lambda records: seen.append(tuple(records)),
        clear_replay_pending=lambda *_args: None,
    )

    purge_authority.mark_purge_history_replay_pending(())

    assert seen == [()]


def test_clear_replay_pending_runs_without_known_records() -> None:
    calls: list[str] = []
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (),
        reapply=lambda records: None,
        mark_replay_pending=lambda records: None,
        clear_replay_pending=lambda *_args: calls.append("clear"),
    )

    purge_authority.clear_purge_history_replay_pending((), {})

    assert calls == ["clear"]


def test_marker_skips_a_table_without_records_or_a_marker_hook() -> None:
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (),
        reapply=lambda records: None,
    )

    purge_authority.mark_purge_history_replay_pending(())

    assert purge_authority.registered_purge_history_tables() == ("history",)
