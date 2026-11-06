"""Unit tests for the durable purge-authority restore preflight."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from quickscale_core import purge_records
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
    PurgeIntent,
    get_purge_authority,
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
    return get_purge_authority(tmp_path)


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
    authority.directory.mkdir(parents=True)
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
