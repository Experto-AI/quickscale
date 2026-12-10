"""Unit tests for the database purge-history restore preflight."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from quickscale_core._purge_authority_types import PurgeAuthorityError
from quickscale_core.dr_engine import _purge_barrier
from quickscale_core.dr_engine.purge_barrier import (
    PurgeReplayObligation,
    RecordedPurge,
    build_restore_purge_plan,
    evaluate_restore_purge_barrier,
    format_purge_replay_plan,
    require_restore_purge_barrier,
)
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
from quickscale_core.purge_authority import PurgeHistoryRecord

NOW = datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc)
_BEFORE = NOW - timedelta(hours=2)
_AFTER = NOW + timedelta(hours=1)
_RECOVERY_POINT = NOW

_DELETE_FILE_OBLIGATION = PurgeReplayObligation(
    name="quickscale_blog:organization-media",
    action="delete-file",
    executor_declared=True,
)
_SECOND_OBLIGATION = PurgeReplayObligation(
    name="quickscale_listings:organization-media",
    action="delete-file",
    executor_declared=False,
)


def _record(
    organization_id: uuid.UUID | None = None,
    *,
    completed_at: datetime = NOW,
    effects_completed_at: datetime | None = None,
    table_name: str = "quickscale_orgs_purgehistory",
) -> PurgeHistoryRecord:
    return PurgeHistoryRecord(
        table_name=table_name,
        organization_id=organization_id or uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=completed_at,
        effects_completed_at=effects_completed_at,
    )


def test_no_history_allows_the_recovery() -> None:
    decision = evaluate_restore_purge_barrier(
        (),
        recovery_point=_RECOVERY_POINT,
    )

    assert decision.allowed
    assert decision.blocking_issues == ()
    assert decision.plan.organizations == ()
    assert decision.plan.included_scope_prefixes == ()


def test_history_after_the_recovery_point_blocks_a_media_sync() -> None:
    organization = uuid.uuid4()
    history = (_record(organization, completed_at=NOW),)

    decision = evaluate_restore_purge_barrier(
        history,
        recovery_point=_BEFORE,
        obligations=(_DELETE_FILE_OBLIGATION,),
    )

    assert not decision.allowed
    assert decision.plan.organizations[0].organization_id == organization
    assert decision.plan.organizations[0].completed_at == NOW
    assert decision.plan.included_scope_prefixes == (f"org/{organization.hex}/",)
    assert decision.plan.organizations[0].obligations == (_DELETE_FILE_OBLIGATION,)
    assert any(
        "at or before completed purge" in issue for issue in decision.blocking_issues
    )
    assert decision.plan.excluded_organization_ids == ()


def test_history_before_the_recovery_point_is_excluded() -> None:
    organization = uuid.uuid4()
    history = (_record(organization, completed_at=_BEFORE),)

    decision = evaluate_restore_purge_barrier(
        history,
        recovery_point=_RECOVERY_POINT,
    )

    assert decision.allowed
    assert decision.plan.organizations == ()
    assert decision.plan.excluded_organization_ids == (organization,)


def test_replay_allowed_accepts_a_predated_purge_and_returns_it() -> None:
    organization = uuid.uuid4()
    history = (_record(organization, completed_at=NOW),)

    decision = evaluate_restore_purge_barrier(
        history,
        recovery_point=_BEFORE,
        replay_allowed=True,
    )

    assert decision.allowed
    assert decision.replay_allowed is True
    assert decision.replay_history == history
    assert [item.organization_id for item in decision.plan.organizations] == [
        organization
    ]


def test_replay_allowed_accepts_an_unknown_recovery_point() -> None:
    organization = uuid.uuid4()
    history = (_record(organization, completed_at=_BEFORE),)

    decision = evaluate_restore_purge_barrier(
        history,
        recovery_point=None,
        replay_allowed=True,
    )

    assert decision.allowed
    assert [item.organization_id for item in decision.plan.organizations] == [
        organization
    ]
    assert decision.replay_history == history


def test_media_sync_refuses_an_unknown_recovery_point_with_history() -> None:
    history = (_record(completed_at=_BEFORE),)

    decision = evaluate_restore_purge_barrier(
        history,
        recovery_point=None,
    )

    assert not decision.allowed
    assert any(
        "records no recovery point" in issue for issue in decision.blocking_issues
    )


def test_media_sync_refuses_an_unproven_effects_completion() -> None:
    organization = uuid.uuid4()

    decision = evaluate_restore_purge_barrier(
        (_record(organization, completed_at=_BEFORE),),
        recovery_point=_RECOVERY_POINT,
        require_effects_proof=True,
    )

    assert not decision.allowed
    assert decision.plan.unproven_effects_organization_ids == (organization,)
    assert any(
        "deferred file effects are unrecorded" in issue
        for issue in decision.blocking_issues
    )


def test_media_sync_refuses_effects_after_the_recovery_point() -> None:
    organization = uuid.uuid4()

    decision = evaluate_restore_purge_barrier(
        (
            _record(
                organization,
                completed_at=_BEFORE,
                effects_completed_at=NOW,
            ),
        ),
        recovery_point=_RECOVERY_POINT,
        require_effects_proof=True,
    )

    assert not decision.allowed
    assert [item.organization_id for item in decision.plan.organizations] == [
        organization
    ]
    assert any(
        "at or before completed purge(s) or their file effects" in issue
        for issue in decision.blocking_issues
    )


def test_media_sync_allows_effects_before_the_recovery_point() -> None:
    organization = uuid.uuid4()

    decision = evaluate_restore_purge_barrier(
        (
            _record(
                organization,
                completed_at=_BEFORE,
                effects_completed_at=_BEFORE,
            ),
        ),
        recovery_point=_RECOVERY_POINT,
        require_effects_proof=True,
    )

    assert decision.allowed
    assert decision.plan.excluded_organization_ids == (organization,)


def test_restore_accepts_an_unproven_effects_completion() -> None:
    organization = uuid.uuid4()
    history = (_record(organization, completed_at=NOW),)

    decision = evaluate_restore_purge_barrier(
        history,
        recovery_point=_BEFORE,
        replay_allowed=True,
    )

    assert decision.allowed
    assert decision.replay_history == history


def test_live_tombstone_without_history_blocks() -> None:
    organization = uuid.uuid4()

    decision = evaluate_restore_purge_barrier(
        (),
        recovery_point=_BEFORE,
        recorded_purges=(RecordedPurge(organization_id=organization, purged_at=NOW),),
    )

    assert not decision.allowed
    assert decision.plan.missing_organization_ids == (organization,)
    assert any(
        "no durable purge-history row" in issue for issue in decision.blocking_issues
    )


def test_live_tombstone_before_the_recovery_point_is_not_missing() -> None:
    decision = evaluate_restore_purge_barrier(
        (),
        recovery_point=_RECOVERY_POINT,
        recorded_purges=(
            RecordedPurge(organization_id=uuid.uuid4(), purged_at=_BEFORE),
        ),
    )

    assert decision.allowed
    assert decision.plan.missing_organization_ids == ()


def test_media_sync_blocks_an_old_tombstone_without_history() -> None:
    organization = uuid.uuid4()

    decision = evaluate_restore_purge_barrier(
        (),
        recovery_point=_RECOVERY_POINT,
        recorded_purges=(
            RecordedPurge(organization_id=organization, purged_at=_BEFORE),
        ),
        require_effects_proof=True,
    )

    assert not decision.allowed
    assert decision.plan.missing_organization_ids == (organization,)


def test_replay_allowed_still_blocks_a_live_tombstone_without_history() -> None:
    organization = uuid.uuid4()

    decision = evaluate_restore_purge_barrier(
        (),
        recovery_point=_BEFORE,
        recorded_purges=(RecordedPurge(organization_id=organization, purged_at=NOW),),
        replay_allowed=True,
    )

    assert not decision.allowed
    assert decision.plan.missing_organization_ids == (organization,)
    assert decision.replay_history == ()


def test_unrelated_organizations_stay_out_of_the_plan() -> None:
    reflected = uuid.uuid4()
    affected = uuid.uuid4()
    history = (
        _record(reflected, completed_at=_BEFORE),
        _record(affected, completed_at=NOW),
    )

    decision = evaluate_restore_purge_barrier(
        history,
        recovery_point=_RECOVERY_POINT,
    )

    assert not decision.allowed
    assert decision.plan.excluded_organization_ids == (reflected,)
    assert [item.organization_id for item in decision.plan.organizations] == [affected]
    rendered = format_purge_replay_plan(decision.plan)
    assert str(affected) in rendered
    assert str(reflected) in rendered
    assert (
        "Every organization outside the listed owner prefixes is excluded" in rendered
    )


def test_discovered_obligations_keep_a_deterministic_order() -> None:
    plan = build_restore_purge_plan(
        (_record(completed_at=NOW),),
        recovery_point=_RECOVERY_POINT,
        obligations=(_SECOND_OBLIGATION, _DELETE_FILE_OBLIGATION),
    )

    assert plan.organizations[0].obligations == (
        _DELETE_FILE_OBLIGATION,
        _SECOND_OBLIGATION,
    )


def test_scope_prefix_uses_the_organization_uuid_hex() -> None:
    organization = uuid.uuid4()

    plan = build_restore_purge_plan(
        (_record(organization, completed_at=NOW),),
        recovery_point=_RECOVERY_POINT,
    )

    assert plan.organizations[0].scope_prefix == f"org/{organization.hex}/"
    assert "-" not in plan.organizations[0].scope_prefix


def test_naive_recovery_point_fails_closed() -> None:
    decision = evaluate_restore_purge_barrier(
        (_record(completed_at=NOW),),
        recovery_point=datetime(2026, 11, 6, 12, 0),
    )

    assert not decision.allowed
    assert any("timezone-aware" in issue for issue in decision.blocking_issues)


def test_require_raises_with_the_rendered_plan() -> None:
    organization = uuid.uuid4()
    decision = evaluate_restore_purge_barrier(
        (_record(organization, completed_at=NOW),),
        recovery_point=_BEFORE,
        obligations=(_DELETE_FILE_OBLIGATION,),
    )

    with pytest.raises(BackupRestoreBlocked) as excinfo:
        require_restore_purge_barrier(decision, operation="Restore")

    message = str(excinfo.value)
    assert "Restore blocked by the durable purge-history preflight" in message
    assert f"org/{organization.hex}/" in message
    assert _DELETE_FILE_OBLIGATION.name in message
    assert "Dry-run purge replay plan" in message


def test_allowed_decision_does_not_raise() -> None:
    decision = evaluate_restore_purge_barrier(
        (),
        recovery_point=_RECOVERY_POINT,
    )

    assert require_restore_purge_barrier(decision, operation="Media sync") is decision


def test_collect_replay_obligations_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A malformed capability declaration refuses instead of returning a partial plan."""
    import quickscale_core.runtime.conventions as conventions

    def _fail(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("malformed declaration")

    monkeypatch.setattr(conventions, "collect_capabilities", _fail)
    with pytest.raises(PurgeAuthorityError, match="Could not discover"):
        _purge_barrier._collect_replay_obligations()


def test_collect_recorded_purges_returns_empty_without_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A project without the organizations tombstone model records no purges."""

    def _missing_model(*_args: object, **_kwargs: object) -> object:
        raise LookupError("no tombstone model")

    monkeypatch.setattr(_purge_barrier._django_apps.apps, "get_model", _missing_model)
    assert _purge_barrier._collect_recorded_purges() == ()


def test_collect_recorded_purges_reads_tombstones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The live tombstone rows become recorded purges."""

    class _Objects:
        def values_list(self, *_args: object) -> list[tuple[str, datetime]]:
            return [("org-id", NOW)]

    class _Model:
        objects = _Objects()

    monkeypatch.setattr(
        _purge_barrier._django_apps.apps, "get_model", lambda *_args: _Model()
    )
    recorded = _purge_barrier._collect_recorded_purges()
    assert recorded[0].organization_id == "org-id"
    assert recorded[0].purged_at == NOW


def test_collect_replay_obligations_keeps_delete_file_entries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only DELETE_FILE obligations with a name join the replay plan."""
    import quickscale_core.runtime.conventions as conventions

    class _Action:
        value = "delete-file"

    class _OtherAction:
        value = "other"

    class _Entry:
        name = "quickscale_blog:organization-media"
        purge_action = _Action()
        purge_executor = staticmethod(lambda: None)

    class _OtherEntry:
        name = "quickscale_other:noop"
        purge_action = _OtherAction()
        purge_executor = None

    monkeypatch.setattr(
        conventions,
        "collect_capabilities",
        lambda *_args, **_kwargs: [_Entry(), _OtherEntry()],
    )
    obligations = _purge_barrier._collect_replay_obligations()
    assert [item.name for item in obligations] == [_Entry.name]
    assert obligations[0].executor_declared is True


def test_build_restore_decision_uses_database_history_for_media_sync(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Django-backed preflight reads history for a non-replaying operation."""
    organization = uuid.uuid4()
    durable = _record(organization, completed_at=NOW)
    monkeypatch.setattr(
        _purge_barrier,
        "_collect_history",
        lambda: (durable,),
    )
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())
    monkeypatch.setattr(_purge_barrier, "_collect_replay_obligations", lambda: ())

    decision = _purge_barrier._build_restore_purge_barrier_decision(
        recovery_point=_BEFORE,
    )

    assert not decision.allowed
    assert decision.replay_allowed is False
    assert [item.organization_id for item in decision.plan.organizations] == [
        organization
    ]


def test_build_restore_decision_merges_external_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cross-database history joins the target's history before the decision."""
    organization = uuid.uuid4()
    durable = _record(organization, completed_at=_BEFORE)
    external = _record(organization, completed_at=NOW)
    monkeypatch.setattr(_purge_barrier, "_collect_history", lambda: (durable,))
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())
    monkeypatch.setattr(_purge_barrier, "_collect_replay_obligations", lambda: ())

    decision = _purge_barrier._build_restore_purge_barrier_decision(
        recovery_point=_BEFORE,
        replay_allowed=True,
        external_history=(external,),
    )

    assert decision.allowed
    assert decision.replay_history == (external,)


def test_build_restore_decision_refuses_unreadable_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unreadable history refuses before any destructive primitive."""

    def _fail() -> tuple[PurgeHistoryRecord, ...]:
        raise PurgeAuthorityError("history table unavailable")

    monkeypatch.setattr(_purge_barrier, "_collect_history", _fail)
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())

    decision = _purge_barrier._build_restore_purge_barrier_decision(
        recovery_point=NOW,
        replay_allowed=True,
    )

    assert not decision.allowed
    assert any(
        "history table unavailable" in issue for issue in decision.blocking_issues
    )


def test_build_restore_decision_allows_an_unconfigured_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A process with no configured settings is not a recovery process."""
    monkeypatch.setattr(
        _purge_barrier._conf, "settings", SimpleNamespace(configured=False)
    )
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())

    decision = _purge_barrier._build_restore_purge_barrier_decision(
        recovery_point=NOW,
    )

    assert decision.allowed
    assert decision.plan.organizations == ()


def test_history_read_resolves_through_the_defining_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A defining-module reader failure becomes a blocking decision."""
    from types import SimpleNamespace

    from quickscale_core import purge_authority

    def _fail() -> tuple[PurgeHistoryRecord, ...]:
        raise PurgeAuthorityError("sentinel history failure")

    monkeypatch.setattr(purge_authority, "read_purge_history", _fail)
    monkeypatch.setattr(
        _purge_barrier,
        "_conf",
        SimpleNamespace(settings=SimpleNamespace(configured=True)),
    )

    decision = _purge_barrier._build_restore_purge_barrier_decision(
        recovery_point=NOW,
    )

    assert not decision.allowed
    assert any(
        "sentinel history failure" in issue for issue in decision.blocking_issues
    )
