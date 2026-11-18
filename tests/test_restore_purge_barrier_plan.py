"""Discovery tests for the restore preflight's app-obligation replay plan."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from django.test import override_settings
from django.utils import timezone

from quickscale_core.dr_engine import _purge_barrier
from quickscale_core.purge_authority import PurgeHistoryRecord
from quickscale_modules_orgs.models import OrganizationTombstone

pytestmark = pytest.mark.django_db

_NOW = timezone.now()


def _record(
    *,
    completed_at: datetime,
    organization_id: uuid.UUID | None = None,
) -> PurgeHistoryRecord:
    return PurgeHistoryRecord(
        table_name="quickscale_orgs_organizationpurgehistory",
        organization_id=organization_id or uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=completed_at,
    )


def test_plan_discovers_the_installed_delete_file_obligations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = _record(completed_at=_NOW)
    monkeypatch.setattr(_purge_barrier, "_collect_history", lambda: (record,))

    with override_settings(BASE_DIR=tmp_path):
        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=_NOW - timedelta(hours=1),
        )

    assert not decision.allowed
    organization_plan = decision.plan.organizations[0]
    assert organization_plan.organization_id == record.organization_id
    names = {item.name for item in organization_plan.obligations}
    assert {
        "quickscale_blog:organization-media",
        "quickscale_listings:organization-media",
    } <= names
    assert all(item.action == "delete-file" for item in organization_plan.obligations)
    assert all(item.executor_declared for item in organization_plan.obligations)


def test_live_tombstone_is_discovered_without_history(tmp_path: Path) -> None:
    organization_id = uuid.uuid4()
    OrganizationTombstone.objects.create(organization_id=organization_id)
    OrganizationTombstone.objects.filter(organization_id=organization_id).update(
        purged_at=_NOW
    )

    recorded = _purge_barrier._collect_recorded_purges()
    assert any(item.organization_id == organization_id for item in recorded)

    with override_settings(BASE_DIR=tmp_path):
        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=_NOW - timedelta(hours=1),
        )

    assert not decision.allowed
    assert organization_id in decision.plan.missing_organization_ids


def test_live_tombstone_before_the_recovery_point_does_not_block(
    tmp_path: Path,
) -> None:
    organization_id = uuid.uuid4()
    OrganizationTombstone.objects.create(organization_id=organization_id)
    OrganizationTombstone.objects.filter(organization_id=organization_id).update(
        purged_at=_NOW
    )

    with override_settings(BASE_DIR=tmp_path):
        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=_NOW + timedelta(hours=1),
        )

    assert decision.allowed
    assert organization_id not in decision.plan.missing_organization_ids
