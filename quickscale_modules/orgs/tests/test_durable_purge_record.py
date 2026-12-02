"""The organization purge records its durable history in the database.

The history row is written in the same transaction as the deletion, the orgs
app registers that table with the DR engine, and the retired file journal is
never written.  These tests exercise the row, the transaction boundary, the
tombstone heal for older records, the autocommit and outer-transaction
refusals, the lifecycle lease, and the dry-run path.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test import override_settings

from quickscale_core import purge_records
from quickscale_core.runtime import BackupError, lifecycle_lease
from quickscale_modules_orgs import _purge_support
from quickscale_modules_orgs.management.commands.quickscale_orgs_purge_organization import (
    Command,
)
from quickscale_modules_orgs.models import (
    Organization,
    OrganizationPurgeHistory,
    OrganizationTombstone,
)


def _purge(
    organization: Organization,
    *,
    base_dir: Path,
    **options: Any,
) -> Any:
    with override_settings(BASE_DIR=base_dir):
        return call_command(
            "quickscale_orgs_purge_organization",
            organization_id=str(organization.pk),
            confirm=str(organization.pk),
            stdout=StringIO(),
            stderr=StringIO(),
            verbosity=0,
            **options,
        )


def _purge_by_id(organization_id: uuid.UUID, *, base_dir: Path) -> Any:
    with override_settings(BASE_DIR=base_dir):
        return call_command(
            "quickscale_orgs_purge_organization",
            organization_id=str(organization_id),
            confirm=str(organization_id),
            stdout=StringIO(),
            stderr=StringIO(),
            verbosity=0,
        )


@pytest.mark.django_db(transaction=True)
def test_purge_records_one_history_row_with_the_tombstone(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Durable History",
        slug="durable-history",
    )

    _purge(organization, base_dir=tmp_path)

    tombstone = OrganizationTombstone.objects.get(organization_id=organization.pk)
    history = OrganizationPurgeHistory.objects.get(organization_id=organization.pk)
    assert history.completed_at == tombstone.purged_at
    assert history.effects_completed_at is not None
    assert history.effects_completed_at >= history.completed_at
    assert history.purge_id is not None
    assert not (tmp_path / ".quickscale" / "backups" / "purge-authority").exists()
    assert not (tmp_path / ".quickscale" / "backups" / "purge-records").exists()


@pytest.mark.django_db(transaction=True)
def test_history_survives_a_pre_purge_database_restore(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Restored History",
        slug="restored-history",
    )
    _purge(organization, base_dir=tmp_path)
    # A restore of the pre-purge dump removes the database tombstone and
    # re-materializes the organization row; the excluded history table stays.
    OrganizationTombstone.objects.filter(organization_id=organization.pk).delete()
    Organization.objects.create(
        id=organization.pk,
        name="Restored History",
        slug="restored-history",
    )

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    assert OrganizationPurgeHistory.objects.filter(
        organization_id=organization.pk
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_history_write_failure_aborts_the_purge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="Durable Write Failure",
        slug="durable-write-failure",
    )

    def fail_history(
        _self: object,
        _org_id: uuid.UUID,
        *,
        purge_id: uuid.UUID,
        completed_at: datetime,
    ) -> None:
        raise CommandError("history table unavailable")

    monkeypatch.setattr(
        _purge_support._PurgeSupportMixin,
        "_record_purge_history_values",
        fail_history,
    )

    with pytest.raises(CommandError, match="history table unavailable"):
        _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=organization.pk
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_history_row_commits_with_the_deletion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="Durable Atomicity",
        slug="durable-atomicity",
    )

    def stop_before_delete(_command: Any, _organization: Organization) -> None:
        raise CommandError("stop before delete")

    monkeypatch.setattr(Command, "_delete_owned_rows", stop_before_delete)

    with pytest.raises(CommandError, match="stop before delete"):
        _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=organization.pk
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_tombstone_retry_writes_a_missing_history_row(tmp_path: Path) -> None:
    organization_id = uuid.uuid4()
    tombstone = OrganizationTombstone.objects.create(organization_id=organization_id)

    with pytest.raises(CommandError, match="already purged"):
        _purge_by_id(organization_id, base_dir=tmp_path)

    history = OrganizationPurgeHistory.objects.get(organization_id=organization_id)
    assert history.completed_at == tombstone.purged_at
    assert history.effects_completed_at is not None
    assert history.effects_completed_at >= history.completed_at
    assert history.purge_id is not None

    with pytest.raises(CommandError, match="already purged"):
        _purge_by_id(organization_id, base_dir=tmp_path)

    assert (
        OrganizationPurgeHistory.objects.get(organization_id=organization_id).purge_id
        == history.purge_id
    )


@pytest.mark.django_db(transaction=True)
def test_tombstone_heal_keeps_the_original_completion(tmp_path: Path) -> None:
    organization_id = uuid.uuid4()
    OrganizationTombstone.objects.create(organization_id=organization_id)
    original_purged_at = datetime.now(timezone.utc) - timedelta(days=1)
    OrganizationTombstone.objects.filter(organization_id=organization_id).update(
        purged_at=original_purged_at
    )

    with pytest.raises(CommandError, match="already purged"):
        _purge_by_id(organization_id, base_dir=tmp_path)

    history = OrganizationPurgeHistory.objects.get(organization_id=organization_id)
    assert history.completed_at == original_purged_at
    assert history.effects_completed_at is not None
    assert history.effects_completed_at > history.completed_at


@pytest.mark.django_db(transaction=True)
def test_nested_purge_is_refused_before_deletion(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Durable Nested Purge",
        slug="durable-nested-purge",
    )

    with pytest.raises(CommandError, match="outer transaction"):
        with transaction.atomic():
            _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=organization.pk
    ).exists()

    _purge(organization, base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.filter(
        organization_id=organization.pk
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_purge_is_refused_when_autocommit_is_disabled(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Durable Autocommit Refusal",
        slug="durable-autocommit-refusal",
    )

    connection.set_autocommit(False)
    try:
        with pytest.raises(CommandError, match="autocommit"):
            _purge(organization, base_dir=tmp_path)
    finally:
        connection.rollback()
        connection.set_autocommit(True)

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=organization.pk
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_purge_keeps_legacy_purge_records_readable(tmp_path: Path) -> None:
    legacy = purge_records.PurgeRecord(
        organization_id=uuid.uuid4(),
        purged_at=datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc),
    )
    directory = purge_records.get_purge_record_directory(tmp_path)
    directory.mkdir(parents=True)
    legacy_path = directory / f"{legacy.organization_id}.json"
    legacy_path.write_text(
        json.dumps(
            {
                "organization_id": str(legacy.organization_id),
                "purged_at": legacy.purged_at.isoformat(),
                "schema_version": legacy.schema_version,
            }
        ),
        encoding="utf-8",
    )
    legacy_path.with_suffix(".state").write_bytes(b"1")

    organization = Organization.objects.create(
        name="Legacy History",
        slug="legacy-history",
    )
    _purge(organization, base_dir=tmp_path)

    records = purge_records.read_purge_records(
        directory=purge_records.get_purge_record_directory(tmp_path)
    )
    assert [record.organization_id for record in records] == [legacy.organization_id]
    assert legacy_path.exists()


@pytest.mark.django_db(transaction=True)
def test_dry_run_writes_no_history(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Durable Dry Run",
        slug="durable-dry-run",
    )

    _purge(organization, base_dir=tmp_path, dry_run=True)

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=organization.pk
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_purge_refuses_while_another_lifecycle_operation_holds_the_lock(
    tmp_path: Path,
) -> None:
    organization = Organization.objects.create(
        name="Leased Purge",
        slug="leased-purge",
    )

    with lifecycle_lease(tmp_path, connection.settings_dict):
        with pytest.raises(CommandError, match="purge was refused"):
            _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_purge_refuses_when_the_legacy_lease_path_cannot_be_inspected(
    tmp_path: Path,
) -> None:
    organization = Organization.objects.create(
        name="Blocked Lease",
        slug="blocked-lease",
    )
    (tmp_path / ".quickscale").write_text("not a directory", encoding="utf-8")

    with pytest.raises(CommandError, match="purge was refused"):
        _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_purge_reports_a_lease_acquisition_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="Failed Lease Acquisition",
        slug="failed-lease-acquisition",
    )

    def fail(*_args: object, **_kwargs: object) -> None:
        raise BackupError("lease storage unavailable")

    monkeypatch.setattr(
        "quickscale_core.dr_engine._lock._open_lifecycle_connection",
        fail,
    )

    with pytest.raises(CommandError, match="lease storage unavailable"):
        _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_purge_reports_a_lease_release_failure_after_completion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="Failed Lease Release",
        slug="failed-lease-release",
    )

    def fail(*_args: object, **_kwargs: object) -> None:
        raise BackupError("lease session stuck")

    monkeypatch.setattr(
        "quickscale_core.dr_engine._lock._release_advisory_lock",
        fail,
    )

    with pytest.raises(
        CommandError,
        match="completed, but its lifecycle lease could not be released",
    ) as failure:
        _purge(organization, base_dir=tmp_path)

    assert "PostgreSQL releases the advisory lock" in str(failure.value)
    assert not Organization.objects.filter(pk=organization.pk).exists()
