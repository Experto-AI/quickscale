"""Unit tests for the isolated purge-replay acceptance harness."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from quickscale_core.dr_engine.purge_barrier import (
    PurgeReplayObligation,
    PurgeReplayOrganization,
    PurgeReplayPlan,
    build_restore_purge_plan,
)
from quickscale_core.purge_authority import get_purge_authority
from quickscale_core.testing import purge_replay
from quickscale_core.testing.purge_replay import (
    PurgeReplayError,
    PurgeReplayExecutor,
    discover_delete_file_executors,
    run_purge_replay,
)

NOW = datetime(2026, 11, 7, 12, 0, tzinfo=timezone.utc)
_BEFORE = NOW - timedelta(hours=2)
_AFTER = NOW + timedelta(hours=1)
_ORGANIZATION_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")


def _obligation(name: str) -> PurgeReplayObligation:
    return PurgeReplayObligation(
        name=name,
        action="delete-file",
        executor_declared=True,
    )


def _authority(tmp_path: Path, *, create_store: bool = True):
    authority = get_purge_authority(tmp_path)
    if create_store:
        authority.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    return authority


def _plan(*names: str) -> PurgeReplayPlan:
    return PurgeReplayPlan(
        recovery_point=NOW,
        organizations=(
            PurgeReplayOrganization(
                organization_id=_ORGANIZATION_ID,
                intent_ids=(),
                recorded_at=_BEFORE,
                completed_at=_AFTER,
                effects_completed_at=_AFTER,
                pending=False,
                legacy=False,
                scope_prefix="org/11111111111111111111111111111111/",
                obligations=tuple(_obligation(name) for name in names),
            ),
        ),
    )


def _recording(name: str, calls: list[str]) -> PurgeReplayExecutor:
    def execute(organization_id: object) -> None:
        assert organization_id == _ORGANIZATION_ID
        calls.append(name)

    return PurgeReplayExecutor(name=name, execute=execute)


def _entry(
    name: str,
    *,
    action: str = "delete-file",
    executor: Any = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        name=name,
        purge_action=SimpleNamespace(value=action),
        purge_executor=executor if executor is not None else (lambda org: None),
    )


def test_replay_records_intent_effects_and_terminal_around_executors(
    tmp_path: Path,
) -> None:
    authority = _authority(tmp_path)
    calls: list[str] = []
    plan = _plan("a:media", "b:media")

    attempts = run_purge_replay(
        plan,
        authority=authority,
        executors=(_recording("b:media", calls), _recording("a:media", calls)),
        now=NOW,
    )

    assert calls == ["a:media", "b:media"]
    assert len(attempts) == 1
    assert attempts[0].organization_id == _ORGANIZATION_ID
    assert attempts[0].obligations == ("a:media", "b:media")
    states = authority.read_terminal()
    assert len(states) == 1
    assert states[0].intent.intent_id == attempts[0].intent_id
    assert states[0].terminal is not None
    assert states[0].terminal.completed_at == NOW
    assert states[0].effects is not None
    assert states[0].effects.completed_at == NOW


def test_replay_crash_leaves_the_attempt_pending_and_a_retry_reconciles(
    tmp_path: Path,
) -> None:
    authority = _authority(tmp_path)
    plan = _plan("a:media", "b:media")
    calls: list[str] = []

    def crash(organization_id: object) -> None:
        assert organization_id == _ORGANIZATION_ID
        calls.append("b:media")
        raise RuntimeError("simulated crash")

    with pytest.raises(RuntimeError, match="simulated crash"):
        run_purge_replay(
            plan,
            authority=authority,
            executors=(
                _recording("a:media", calls),
                PurgeReplayExecutor(name="b:media", execute=crash),
            ),
            now=NOW,
        )

    assert calls == ["a:media", "b:media"]
    pending = authority.read_pending()
    assert len(pending) == 1
    assert pending[0].terminal is None
    assert pending[0].effects is None
    assert authority.read_terminal() == ()

    retry_time = NOW + timedelta(seconds=1)
    calls.clear()
    attempts = run_purge_replay(
        plan,
        authority=authority,
        executors=(
            _recording("a:media", calls),
            _recording("b:media", calls),
        ),
        now=retry_time,
    )

    assert calls == ["a:media", "b:media"]
    assert len(attempts) == 1
    assert len(authority.read_pending()) == 1
    terminals = authority.read_terminal()
    assert {state.intent.intent_id for state in terminals} == {attempts[0].intent_id}

    reconciled = build_restore_purge_plan(
        authority,
        recovery_point=retry_time + timedelta(seconds=1),
    )
    assert reconciled.organizations == ()
    assert reconciled.pending_organization_ids == ()


def test_replay_binds_every_planned_obligation_before_recording(
    tmp_path: Path,
) -> None:
    authority = _authority(tmp_path, create_store=False)
    calls: list[str] = []

    with pytest.raises(PurgeReplayError, match="no discovered executor"):
        run_purge_replay(
            _plan("a:media", "b:media"),
            authority=authority,
            executors=(_recording("a:media", calls),),
            now=NOW,
        )

    assert calls == []
    assert authority.read_pending() == ()
    assert not authority.directory.exists()


def test_replay_runs_only_the_planned_obligations(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    calls: list[str] = []

    run_purge_replay(
        _plan("a:media"),
        authority=authority,
        executors=(
            _recording("a:media", calls),
            _recording("unrelated:media", calls),
        ),
        now=NOW,
    )

    assert calls == ["a:media"]


def test_replay_rejects_duplicate_executor_names(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    calls: list[str] = []

    with pytest.raises(PurgeReplayError, match="duplicate"):
        run_purge_replay(
            _plan("a:media"),
            authority=authority,
            executors=(
                _recording("a:media", calls),
                _recording("a:media", calls),
            ),
            now=NOW,
        )

    assert calls == []


def test_replay_refuses_an_organization_with_no_file_obligation(
    tmp_path: Path,
) -> None:
    authority = _authority(tmp_path, create_store=False)

    with pytest.raises(PurgeReplayError, match="replays file effects only"):
        run_purge_replay(
            _plan(),
            authority=authority,
            executors=(),
            now=NOW,
        )

    assert authority.read_terminal() == ()
    assert not authority.directory.exists()


def test_replay_without_organizations_records_nothing(tmp_path: Path) -> None:
    authority = _authority(tmp_path, create_store=False)

    attempts = run_purge_replay(
        PurgeReplayPlan(recovery_point=NOW),
        authority=authority,
        executors=(),
        now=NOW,
    )

    assert attempts == ()
    assert authority.read_pending() == ()
    assert not authority.directory.exists()


def test_replay_rejects_a_naive_or_unrelated_time(tmp_path: Path) -> None:
    authority = _authority(tmp_path)

    with pytest.raises(PurgeReplayError, match="timezone-aware"):
        run_purge_replay(
            _plan("a:media"),
            authority=authority,
            executors=(),
            now=datetime(2026, 11, 7, 12, 0),
        )

    with pytest.raises(PurgeReplayError, match="must be a datetime"):
        run_purge_replay(
            _plan("a:media"),
            authority=authority,
            executors=(),
            now="now",  # type: ignore[arg-type]
        )


def test_discovery_selects_delete_file_executors_sorted_by_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capability_names: list[str] = []
    entries = (
        _entry("z:media"),
        _entry("a:media"),
        _entry("b:rows", action="delete"),
    )

    def collect(capability: str) -> tuple[object, ...]:
        capability_names.append(capability)
        return entries

    monkeypatch.setattr(purge_replay, "collect_capabilities", collect)

    executors = discover_delete_file_executors()

    assert capability_names == ["removal_obligations"]
    assert [executor.name for executor in executors] == ["a:media", "z:media"]


def test_discovery_rejects_an_unnamed_delete_file_obligation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        purge_replay,
        "collect_capabilities",
        lambda capability: (_entry(""),),
    )

    with pytest.raises(PurgeReplayError, match="without a name"):
        discover_delete_file_executors()


def test_discovery_rejects_a_delete_file_obligation_without_an_executor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        purge_replay,
        "collect_capabilities",
        lambda capability: (
            SimpleNamespace(
                name="a:media",
                purge_action=SimpleNamespace(value="delete-file"),
                purge_executor=None,
            ),
        ),
    )

    with pytest.raises(PurgeReplayError, match="callable purge_executor"):
        discover_delete_file_executors()


def test_discovery_wraps_a_collector_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(capability: str) -> tuple[object, ...]:
        raise ValueError("bad declaration")

    monkeypatch.setattr(purge_replay, "collect_capabilities", fail)

    with pytest.raises(PurgeReplayError, match="bad declaration"):
        discover_delete_file_executors()
