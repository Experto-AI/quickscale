"""Unit tests for the durable purge-authority restore preflight."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from quickscale_core import purge_records
from django.core.exceptions import ImproperlyConfigured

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
from quickscale_core.purge_authority import (
    FilesystemPurgeAuthority,
    PurgeHistoryRecord,
    PurgeIntent,
    get_purge_authority,
    get_purge_authority_directory,
)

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


def _authority(tmp_path: Path) -> FilesystemPurgeAuthority:
    authority = get_purge_authority(tmp_path)
    authority.directory.mkdir(parents=True, exist_ok=True)
    return authority


def _record(
    authority: FilesystemPurgeAuthority,
    *,
    organization_id: uuid.UUID | None = None,
    recorded_at: datetime = _BEFORE,
    completed_at: datetime | None = None,
    effects_completed_at: datetime | None = None,
) -> tuple[uuid.UUID, PurgeIntent]:
    organization = organization_id or uuid.uuid4()
    intent = PurgeIntent(
        intent_id=uuid.uuid4(),
        organization_id=organization,
        recorded_at=recorded_at,
    )
    authority.record_intent(intent)
    if completed_at is not None:
        authority.mark_terminal(intent, completed_at=completed_at)
    if effects_completed_at is not None:
        authority.mark_effects_complete(
            intent,
            completed_at=effects_completed_at,
        )
    return organization, intent


def _legacy_record(
    authority: FilesystemPurgeAuthority,
    *,
    organization_id: uuid.UUID,
    purged_at: datetime,
    committed: bool,
) -> None:
    record = purge_records.PurgeRecord(
        organization_id=organization_id,
        purged_at=purged_at,
    )
    write = purge_records.write_canonical_purge_record(
        record,
        directory=authority.legacy_directory,
    )
    if committed:
        purge_records.commit_purge_record(write)


def _database_record(
    organization_id: uuid.UUID,
    *,
    completed_at: datetime = NOW,
    table_name: str = "quickscale_orgs_purgehistory",
) -> PurgeHistoryRecord:
    return PurgeHistoryRecord(
        table_name=table_name,
        organization_id=organization_id,
        purge_id=uuid.uuid4(),
        completed_at=completed_at,
    )


def test_no_history_allows_the_recovery(tmp_path: Path) -> None:
    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_RECOVERY_POINT,
    )

    assert decision.allowed
    assert decision.blocking_issues == ()
    assert decision.plan.organizations == ()
    assert decision.plan.included_scope_prefixes == ()


def test_pending_intent_blocks_and_is_planned(tmp_path: Path) -> None:
    organization, intent = _record(_authority(tmp_path), recorded_at=NOW)

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_AFTER,
        obligations=(_DELETE_FILE_OBLIGATION,),
    )

    assert not decision.allowed
    assert decision.plan.pending_organization_ids == (organization,)
    assert decision.plan.included_scope_prefixes == (f"org/{organization.hex}/",)
    organization_plan = decision.plan.organizations[0]
    assert organization_plan.intent_ids == (intent.intent_id,)
    assert organization_plan.pending is True
    assert organization_plan.completed_at is None
    assert organization_plan.obligations == (_DELETE_FILE_OBLIGATION,)
    assert any("unreconciled" in issue for issue in decision.blocking_issues)
    assert "no discovered DELETE_FILE obligation" not in format_purge_replay_plan(
        decision.plan
    )


def test_pending_attempt_superseded_by_a_later_terminal_is_reconciled(
    tmp_path: Path,
) -> None:
    authority = _authority(tmp_path)
    organization = uuid.uuid4()
    _record(authority, organization_id=organization, recorded_at=_BEFORE)
    _record(
        authority,
        organization_id=organization,
        recorded_at=_BEFORE,
        completed_at=_BEFORE,
    )

    decision = evaluate_restore_purge_barrier(
        authority,
        recovery_point=_RECOVERY_POINT,
    )

    assert decision.allowed
    assert decision.plan.pending_organization_ids == ()
    assert decision.plan.excluded_organization_ids == (organization,)


def test_pending_attempt_after_the_latest_terminal_stays_unreconciled(
    tmp_path: Path,
) -> None:
    authority = _authority(tmp_path)
    organization = uuid.uuid4()
    _record(
        authority,
        organization_id=organization,
        recorded_at=_BEFORE,
        completed_at=_BEFORE,
    )
    _record(authority, organization_id=organization, recorded_at=NOW)

    decision = evaluate_restore_purge_barrier(
        authority,
        recovery_point=_AFTER,
    )

    assert not decision.allowed
    assert decision.plan.pending_organization_ids == (organization,)
    assert any("unreconciled" in issue for issue in decision.blocking_issues)


def test_terminal_after_the_recovery_point_blocks(tmp_path: Path) -> None:
    organization, _ = _record(
        _authority(tmp_path),
        recorded_at=_BEFORE,
        completed_at=NOW,
    )

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_BEFORE,
    )

    assert not decision.allowed
    assert decision.plan.organizations[0].organization_id == organization
    assert decision.plan.organizations[0].completed_at == NOW
    assert any(
        "at or before completed purge" in issue for issue in decision.blocking_issues
    )
    assert decision.plan.excluded_organization_ids == ()


def test_replay_allowed_accepts_a_durable_predated_purge(tmp_path: Path) -> None:
    """A database restore re-applies a purge the target's history records."""
    organization, _ = _record(
        _authority(tmp_path),
        recorded_at=_BEFORE,
        completed_at=NOW,
    )
    durable = _database_record(organization, completed_at=NOW)

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_BEFORE,
        replay_allowed=True,
        durable_history=(durable,),
    )

    assert decision.allowed
    assert decision.replay_allowed is True
    assert decision.replay_history == (durable,)
    assert [item.organization_id for item in decision.plan.organizations] == [
        organization
    ]
    assert decision.blocking_issues == ()


def test_replay_allowed_blocks_a_predated_purge_without_database_history(
    tmp_path: Path,
) -> None:
    """A legacy journal-only purge cannot be silently resurrected."""
    organization, _ = _record(
        _authority(tmp_path),
        recorded_at=_BEFORE,
        completed_at=NOW,
    )

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_BEFORE,
        replay_allowed=True,
    )

    assert not decision.allowed
    assert decision.replay_history == ()
    assert any(
        "database purge history does not record" in issue
        for issue in decision.blocking_issues
    )
    assert any(str(organization) in issue for issue in decision.blocking_issues)


def test_replay_allowed_still_blocks_a_pending_intent(tmp_path: Path) -> None:
    organization, _ = _record(_authority(tmp_path), recorded_at=NOW)

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_AFTER,
        replay_allowed=True,
        durable_history=(_database_record(organization, completed_at=NOW),),
    )

    assert not decision.allowed
    assert decision.plan.pending_organization_ids == (organization,)
    assert any("unreconciled" in issue for issue in decision.blocking_issues)


def test_replay_allowed_still_blocks_a_live_purge_without_history(
    tmp_path: Path,
) -> None:
    organization = uuid.uuid4()

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_BEFORE,
        recorded_purges=(RecordedPurge(organization_id=organization, purged_at=NOW),),
        replay_allowed=True,
    )

    assert not decision.allowed
    assert decision.plan.missing_organization_ids == (organization,)


def test_replay_allowed_accepts_an_unknown_recovery_point_with_durable_history(
    tmp_path: Path,
) -> None:
    """Re-applying every record needs no recovery point once history exists."""
    organization, _ = _record(
        _authority(tmp_path),
        recorded_at=_BEFORE,
        completed_at=_BEFORE,
    )

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=None,
        replay_allowed=True,
        durable_history=(_database_record(organization, completed_at=_BEFORE),),
    )

    assert decision.allowed
    assert [item.organization_id for item in decision.plan.organizations] == [
        organization
    ]


def test_replay_allowed_blocks_an_unknown_recovery_point_without_database_history(
    tmp_path: Path,
) -> None:
    organization, _ = _record(
        _authority(tmp_path),
        recorded_at=_BEFORE,
        completed_at=_BEFORE,
    )

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=None,
        replay_allowed=True,
    )

    assert not decision.allowed
    assert any(
        "does not record organization(s)" in issue for issue in decision.blocking_issues
    )
    assert any(str(organization) in issue for issue in decision.blocking_issues)


def test_replay_history_is_empty_without_replay_allowed(tmp_path: Path) -> None:
    organization, _ = _record(
        _authority(tmp_path),
        recorded_at=_BEFORE,
        completed_at=_BEFORE,
    )

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_RECOVERY_POINT,
        durable_history=(_database_record(organization),),
    )

    assert decision.allowed
    assert decision.replay_allowed is False
    assert decision.replay_history == ()


def test_media_proof_requires_the_effects_completion(tmp_path: Path) -> None:
    organization, _ = _record(
        _authority(tmp_path),
        recorded_at=_BEFORE,
        completed_at=_BEFORE,
    )

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_RECOVERY_POINT,
        require_effects_proof=True,
    )

    assert not decision.allowed
    assert decision.plan.unproven_effects_organization_ids == (organization,)
    assert any(
        "deferred file effects are unrecorded" in issue
        for issue in decision.blocking_issues
    )


def test_media_proof_allows_an_effects_completed_purge(tmp_path: Path) -> None:
    organization, _ = _record(
        _authority(tmp_path),
        recorded_at=_BEFORE,
        completed_at=_BEFORE,
        effects_completed_at=_BEFORE,
    )

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_RECOVERY_POINT,
        require_effects_proof=True,
    )

    assert decision.allowed
    assert decision.plan.excluded_organization_ids == (organization,)


def test_media_proof_blocks_when_effects_follow_the_recovery_point(
    tmp_path: Path,
) -> None:
    _record(
        _authority(tmp_path),
        recorded_at=_BEFORE,
        completed_at=_BEFORE,
        effects_completed_at=NOW,
    )

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_RECOVERY_POINT,
        require_effects_proof=True,
    )

    assert not decision.allowed
    assert any(
        "file effects for organization" in issue for issue in decision.blocking_issues
    )


def test_media_proof_treats_a_live_purge_without_history_as_missing(
    tmp_path: Path,
) -> None:
    organization = uuid.uuid4()
    authority = _authority(tmp_path)
    authority.directory.mkdir(parents=True, exist_ok=True)

    decision = evaluate_restore_purge_barrier(
        authority,
        recovery_point=_RECOVERY_POINT,
        recorded_purges=(
            RecordedPurge(organization_id=organization, purged_at=_BEFORE),
        ),
        require_effects_proof=True,
    )

    assert not decision.allowed
    assert decision.plan.missing_organization_ids == (organization,)


def test_media_proof_rejects_legacy_terminal_history(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization = uuid.uuid4()
    _legacy_record(
        authority,
        organization_id=organization,
        purged_at=_BEFORE,
        committed=True,
    )

    decision = evaluate_restore_purge_barrier(
        authority,
        recovery_point=_RECOVERY_POINT,
        require_effects_proof=True,
    )

    assert not decision.allowed
    assert decision.plan.unproven_effects_organization_ids == (organization,)


def test_terminal_before_the_recovery_point_is_excluded(tmp_path: Path) -> None:
    organization, _ = _record(
        _authority(tmp_path),
        recorded_at=_BEFORE,
        completed_at=_BEFORE,
    )

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_RECOVERY_POINT,
    )

    assert decision.allowed
    assert decision.plan.organizations == ()
    assert decision.plan.excluded_organization_ids == (organization,)


def test_healed_terminal_keeps_the_purge_completion_and_effects_proof(
    tmp_path: Path,
) -> None:
    """A backdated heal terminal accepts a database point but not its media."""
    authority = _authority(tmp_path)
    organization = uuid.uuid4()
    intent = PurgeIntent(
        intent_id=uuid.uuid4(),
        organization_id=organization,
        recorded_at=_BEFORE,
    )
    authority.record_intent(intent)
    authority.mark_effects_complete(intent, completed_at=_AFTER)
    authority.mark_terminal(intent, completed_at=_BEFORE)

    database_restore = evaluate_restore_purge_barrier(
        authority,
        recovery_point=_RECOVERY_POINT,
    )

    assert database_restore.allowed
    assert database_restore.plan.excluded_organization_ids == (organization,)

    media_sync = evaluate_restore_purge_barrier(
        authority,
        recovery_point=_RECOVERY_POINT,
        require_effects_proof=True,
    )

    assert not media_sync.allowed
    assert media_sync.plan.organizations[0].completed_at == _BEFORE
    assert media_sync.plan.organizations[0].effects_completed_at == _AFTER
    assert any(
        "file effects for organization" in issue for issue in media_sync.blocking_issues
    )


def test_unrelated_organizations_stay_out_of_the_plan(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    reflected, _ = _record(
        authority,
        recorded_at=_BEFORE,
        completed_at=_BEFORE,
    )
    affected, _ = _record(
        authority,
        recorded_at=_BEFORE,
        completed_at=NOW,
    )

    decision = evaluate_restore_purge_barrier(
        authority,
        recovery_point=_RECOVERY_POINT,
    )

    assert not decision.allowed
    assert decision.plan.excluded_organization_ids == (reflected,)
    assert [item.organization_id for item in decision.plan.organizations] == [affected]
    assert decision.plan.included_scope_prefixes == (f"org/{affected.hex}/",)
    rendered = format_purge_replay_plan(decision.plan)
    assert str(affected) in rendered
    assert str(reflected) in rendered
    assert (
        "Every organization outside the listed owner prefixes is excluded" in rendered
    )


def test_legacy_terminal_history_participates(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization = uuid.uuid4()
    _legacy_record(
        authority,
        organization_id=organization,
        purged_at=NOW,
        committed=True,
    )

    decision = evaluate_restore_purge_barrier(
        authority,
        recovery_point=_BEFORE,
    )

    assert not decision.allowed
    organization_plan = decision.plan.organizations[0]
    assert organization_plan.organization_id == organization
    assert organization_plan.legacy is True
    assert organization_plan.completed_at == NOW


def test_provisional_legacy_record_blocks_as_unreconciled(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    organization = uuid.uuid4()
    _legacy_record(
        authority,
        organization_id=organization,
        purged_at=_BEFORE,
        committed=False,
    )

    decision = evaluate_restore_purge_barrier(
        authority,
        recovery_point=_RECOVERY_POINT,
    )

    assert not decision.allowed
    assert decision.plan.pending_organization_ids == (organization,)
    assert decision.plan.organizations[0].legacy is True
    assert decision.plan.organizations[0].pending is True


def test_missing_authority_with_a_recorded_purge_blocks() -> None:
    organization = uuid.uuid4()

    decision = evaluate_restore_purge_barrier(
        None,
        recovery_point=_BEFORE,
        recorded_purges=(RecordedPurge(organization_id=organization, purged_at=NOW),),
    )

    assert not decision.allowed
    assert decision.plan.missing_organization_ids == (organization,)
    assert any("unavailable or unknown" in issue for issue in decision.blocking_issues)


def test_unconfigured_process_sentinel_allows() -> None:
    """A process with no configured settings is not a recovery process."""
    decision = evaluate_restore_purge_barrier(
        None,
        recovery_point=_RECOVERY_POINT,
    )

    assert decision.allowed
    assert decision.plan.organizations == ()


def test_recorded_purge_without_history_is_missing(tmp_path: Path) -> None:
    organization = uuid.uuid4()

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_BEFORE,
        recorded_purges=(RecordedPurge(organization_id=organization, purged_at=NOW),),
    )

    assert not decision.allowed
    assert decision.plan.missing_organization_ids == (organization,)
    assert any(
        "no durable purge-authority history" in issue
        for issue in decision.blocking_issues
    )


def test_recorded_purge_before_the_recovery_point_is_not_missing(
    tmp_path: Path,
) -> None:
    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_RECOVERY_POINT,
        recorded_purges=(
            RecordedPurge(organization_id=uuid.uuid4(), purged_at=_BEFORE),
        ),
    )

    assert decision.allowed
    assert decision.plan.missing_organization_ids == ()


def test_unknown_recovery_point_blocks_recorded_history(tmp_path: Path) -> None:
    organization, _ = _record(
        _authority(tmp_path),
        recorded_at=_BEFORE,
        completed_at=_BEFORE,
    )

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=None,
    )

    assert not decision.allowed
    assert decision.plan.organizations[0].organization_id == organization
    assert any(
        "records no recovery point" in issue for issue in decision.blocking_issues
    )


def test_unreadable_authority_blocks_as_unknown(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    authority.directory.mkdir(parents=True, exist_ok=True)
    (authority.directory / f"{uuid.uuid4()}.jsonl").write_text(
        "{not json\n",
        encoding="utf-8",
    )

    decision = evaluate_restore_purge_barrier(
        authority,
        recovery_point=_RECOVERY_POINT,
    )

    assert not decision.allowed
    assert decision.plan.organizations == ()
    assert any("unavailable or unknown" in issue for issue in decision.blocking_issues)


def test_discovered_obligations_keep_a_deterministic_order(tmp_path: Path) -> None:
    _record(_authority(tmp_path), recorded_at=NOW, completed_at=None)

    plan = build_restore_purge_plan(
        _authority(tmp_path),
        recovery_point=_AFTER,
        obligations=(_SECOND_OBLIGATION, _DELETE_FILE_OBLIGATION),
    )

    assert plan.organizations[0].obligations == (
        _DELETE_FILE_OBLIGATION,
        _SECOND_OBLIGATION,
    )


def test_scope_prefix_uses_the_organization_uuid_hex(tmp_path: Path) -> None:
    organization = uuid.uuid4()
    _record(_authority(tmp_path), organization_id=organization, recorded_at=NOW)

    plan = build_restore_purge_plan(
        _authority(tmp_path),
        recovery_point=_AFTER,
    )

    assert plan.organizations[0].scope_prefix == f"org/{organization.hex}/"
    assert "-" not in plan.organizations[0].scope_prefix


def test_naive_recovery_point_fails_closed(tmp_path: Path) -> None:
    _record(_authority(tmp_path), recorded_at=NOW)

    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=datetime(2026, 11, 6, 12, 0),
    )

    assert not decision.allowed
    assert any("timezone-aware" in issue for issue in decision.blocking_issues)


def test_require_raises_with_the_rendered_plan(tmp_path: Path) -> None:
    organization, _ = _record(_authority(tmp_path), recorded_at=NOW)
    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_AFTER,
        obligations=(_DELETE_FILE_OBLIGATION,),
    )

    with pytest.raises(BackupRestoreBlocked) as excinfo:
        require_restore_purge_barrier(decision, operation="Restore")

    message = str(excinfo.value)
    assert "Restore blocked by the durable purge-authority preflight" in message
    assert f"org/{organization.hex}/" in message
    assert _DELETE_FILE_OBLIGATION.name in message
    assert "Dry-run purge replay plan" in message


def test_allowed_decision_does_not_raise(tmp_path: Path) -> None:
    decision = evaluate_restore_purge_barrier(
        _authority(tmp_path),
        recovery_point=_RECOVERY_POINT,
    )

    assert require_restore_purge_barrier(decision, operation="Media sync") is decision


def test_resolve_purge_authority_refuses_missing_base_dir(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A project with no state area cannot locate the authority store."""
    monkeypatch.setattr(
        _purge_barrier._conf, "settings", SimpleNamespace(BASE_DIR=None)
    )
    with pytest.raises(PurgeAuthorityError, match="declares no BASE_DIR"):
        _purge_barrier._resolve_purge_authority()


def test_resolve_purge_authority_refuses_missing_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A configured project with no store has unavailable, not fresh, authority."""
    monkeypatch.setattr(
        _purge_barrier._conf, "settings", SimpleNamespace(BASE_DIR=tmp_path)
    )
    with pytest.raises(PurgeAuthorityError, match="store is missing"):
        _purge_barrier._resolve_purge_authority()


def test_ensure_purge_authority_store_refuses_retained_points(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing store is not created while retained recovery points exist."""
    monkeypatch.setattr(
        _purge_barrier._conf, "settings", SimpleNamespace(BASE_DIR=tmp_path)
    )
    with pytest.raises(PurgeAuthorityError, match="Retained recovery points exist"):
        _purge_barrier._ensure_purge_authority_store(
            retained_recovery_points_provider=lambda: True
        )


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


def test_resolve_purge_authority_returns_none_when_settings_are_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A process with no Django settings is not a recovery process."""

    class _Unconfigured:
        def __getattr__(self, name: str) -> object:
            raise ImproperlyConfigured(name)

    monkeypatch.setattr(_purge_barrier._conf, "settings", _Unconfigured())
    assert _purge_barrier._resolve_purge_authority() is None


def test_resolve_purge_authority_refuses_unreadable_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unreadable authority path fails closed."""
    monkeypatch.setattr(
        _purge_barrier._conf, "settings", SimpleNamespace(BASE_DIR=tmp_path)
    )

    def _fail_stat(*_args: object, **_kwargs: object) -> object:
        raise OSError("unreadable")

    monkeypatch.setattr(_purge_barrier.os, "stat", _fail_stat)
    with pytest.raises(PurgeAuthorityError, match="is unavailable"):
        _purge_barrier._resolve_purge_authority()


def test_resolve_purge_authority_refuses_non_directory_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A regular file at the authority path is not a store."""
    monkeypatch.setattr(
        _purge_barrier._conf, "settings", SimpleNamespace(BASE_DIR=tmp_path)
    )
    monkeypatch.setattr(
        _purge_barrier.os,
        "stat",
        lambda *_args, **_kwargs: SimpleNamespace(st_mode=0o100644),
    )
    with pytest.raises(PurgeAuthorityError, match="is not a directory"):
        _purge_barrier._resolve_purge_authority()


def test_collect_recorded_purges_returns_empty_without_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A project without the organizations tombstone model records no purges."""

    def _missing_model(*_args: object, **_kwargs: object) -> object:
        raise LookupError("no tombstone model")

    monkeypatch.setattr(_purge_barrier._django_apps.apps, "get_model", _missing_model)
    assert _purge_barrier._collect_recorded_purges() == ()


def test_ensure_purge_authority_store_creates_a_fresh_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A project with no retained history gets the explicit empty store."""
    monkeypatch.setattr(
        _purge_barrier._conf, "settings", SimpleNamespace(BASE_DIR=tmp_path)
    )
    _purge_barrier._ensure_purge_authority_store(
        retained_recovery_points_provider=lambda: False
    )
    assert get_purge_authority_directory(tmp_path).is_dir()


def test_ensure_purge_authority_store_skips_unconfigured_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A process with no settings has nothing to establish."""

    class _Unconfigured:
        def __getattr__(self, name: str) -> object:
            raise ImproperlyConfigured(name)

    monkeypatch.setattr(_purge_barrier._conf, "settings", _Unconfigured())
    _purge_barrier._ensure_purge_authority_store(
        retained_recovery_points_provider=lambda: True
    )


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


def test_build_restore_purge_barrier_decision_uses_unconfigured_authority(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unconfigured process evaluates as no authority and no recorded purges."""
    monkeypatch.setattr(_purge_barrier, "_resolve_purge_authority", lambda: None)
    monkeypatch.setattr(_purge_barrier, "_collect_recorded_purges", lambda: ())
    decision = _purge_barrier._build_restore_purge_barrier_decision(recovery_point=NOW)
    assert decision.plan.recovery_point == NOW


def test_build_restore_decision_reads_database_history_when_replay_allowed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Django-backed preflight carries the target's recorded purges."""
    get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)
    durable = _database_record(uuid.uuid4())
    monkeypatch.setattr(_purge_barrier, "read_purge_history", lambda: (durable,))
    monkeypatch.setattr(
        _purge_barrier._conf,
        "settings",
        SimpleNamespace(BASE_DIR=tmp_path, DEBUG=True),
    )

    decision = _purge_barrier._build_restore_purge_barrier_decision(
        recovery_point=NOW,
        replay_allowed=True,
    )

    assert decision.allowed
    assert decision.replay_allowed is True
    assert decision.replay_history == (durable,)


def test_build_restore_decision_refuses_unreadable_database_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unreadable history refuses before any destructive primitive."""
    get_purge_authority_directory(tmp_path).mkdir(parents=True, exist_ok=True)

    def _fail() -> tuple[PurgeHistoryRecord, ...]:
        raise PurgeAuthorityError("history table unavailable")

    monkeypatch.setattr(_purge_barrier, "read_purge_history", _fail)
    monkeypatch.setattr(
        _purge_barrier._conf,
        "settings",
        SimpleNamespace(BASE_DIR=tmp_path, DEBUG=True),
    )

    decision = _purge_barrier._build_restore_purge_barrier_decision(
        recovery_point=NOW,
        replay_allowed=True,
    )

    assert not decision.allowed
    assert any(
        "history table unavailable" in issue for issue in decision.blocking_issues
    )
