"""Discovery tests for the restore preflight's app-obligation replay plan."""

from __future__ import annotations

import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from django.test import override_settings
from django.utils import timezone

from quickscale_core.dr_engine import _purge_barrier
from quickscale_core.purge_authority import (
    PurgeIntent,
    get_purge_authority,
    get_purge_authority_directory,
)
from quickscale_modules_orgs.models import OrganizationTombstone

pytestmark = pytest.mark.django_db

_NOW = timezone.now()


def _record_pending_intent(base_dir: Path) -> uuid.UUID:
    organization_id = uuid.uuid4()
    authority = get_purge_authority(base_dir)
    authority.directory.mkdir(parents=True, exist_ok=True)
    authority.record_intent(
        PurgeIntent(
            intent_id=uuid.uuid4(),
            organization_id=organization_id,
            recorded_at=_NOW - timedelta(minutes=5),
        )
    )
    return organization_id


def test_plan_discovers_the_installed_delete_file_obligations(
    tmp_path: Path,
) -> None:
    organization_id = _record_pending_intent(tmp_path)

    with override_settings(BASE_DIR=tmp_path):
        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=_NOW,
        )

    assert not decision.allowed
    organization_plan = decision.plan.organizations[0]
    assert organization_plan.organization_id == organization_id
    names = {item.name for item in organization_plan.obligations}
    assert {
        "quickscale_blog:organization-media",
        "quickscale_listings:organization-media",
    } <= names
    assert all(item.action == "delete-file" for item in organization_plan.obligations)
    assert all(item.executor_declared for item in organization_plan.obligations)


def _establish_empty_store(base_dir: Path) -> None:
    directory = get_purge_authority_directory(base_dir)
    directory.mkdir(parents=True, exist_ok=True)


def test_live_tombstone_is_discovered_without_authority_history(
    tmp_path: Path,
) -> None:
    _establish_empty_store(tmp_path)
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
    _establish_empty_store(tmp_path)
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
