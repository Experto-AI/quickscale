"""The organization purge writes a durable record outside the database.

The record is written provisionally inside the purge transaction and marked
committed at the commit boundary; a write failure rolls the purge back.  These
tests exercise the normal write, the simulated pre-purge restore, write and
mark failures, the autocommit and outer-transaction refusals, and the tombstone
retry that writes a missing record.
"""

from __future__ import annotations

import json
import uuid
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test import override_settings

from quickscale_core.runtime import (
    PurgeRecordError,
    read_provisional_purge_records,
    read_purge_records,
)
from quickscale_modules_orgs import _purge_support
from quickscale_modules_orgs.models import Organization, OrganizationTombstone


def _record_directory(base_dir: Path) -> Path:
    return base_dir / ".quickscale" / "backups" / "purge-records"


def _record_path(base_dir: Path, organization_id: uuid.UUID) -> Path:
    return _record_directory(base_dir) / f"{organization_id}.json"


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


@pytest.mark.django_db(transaction=True)
def test_purge_writes_the_durable_record(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Durable Record",
        slug="durable-record",
    )

    _purge(organization, base_dir=tmp_path)

    path = _record_path(tmp_path, organization.pk)
    assert path.exists()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["organization_id"] == str(organization.pk)
    assert payload["schema_version"] == 1
    records = read_purge_records(directory=_record_directory(tmp_path))
    assert [record.organization_id for record in records] == [organization.pk]
    assert read_provisional_purge_records(directory=_record_directory(tmp_path)) == ()
    tombstone = OrganizationTombstone.objects.get(organization_id=organization.pk)
    assert records[0].purged_at == tombstone.purged_at


@pytest.mark.django_db(transaction=True)
def test_record_survives_a_pre_purge_database_restore(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Restored Record",
        slug="restored-record",
    )
    _purge(organization, base_dir=tmp_path)
    # A restore of the pre-purge dump removes the database tombstone and
    # re-materializes the organization row; the record is outside both.
    OrganizationTombstone.objects.filter(organization_id=organization.pk).delete()
    Organization.objects.create(
        id=organization.pk,
        name="Restored Record",
        slug="restored-record",
    )

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    records = read_purge_records(directory=_record_directory(tmp_path))
    assert [record.organization_id for record in records] == [organization.pk]
    assert read_provisional_purge_records(directory=_record_directory(tmp_path)) == ()


@pytest.mark.django_db(transaction=True)
def test_failed_canonical_write_aborts_the_purge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="Durable Write Failure",
        slug="durable-write-failure",
    )

    def fail_link(_source: Path, _target: Path) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(
        "quickscale_core.purge_records._link_record",
        fail_link,
    )

    with pytest.raises(CommandError, match="could not be written"):
        _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    assert list(_record_directory(tmp_path).glob("*.json")) == []
    assert list(_record_directory(tmp_path).glob("*.state")) == []
    assert list(_record_directory(tmp_path).glob("*.canonical")) == []
    assert read_purge_records(directory=_record_directory(tmp_path)) == ()
    assert read_provisional_purge_records(directory=_record_directory(tmp_path)) == ()


@pytest.mark.django_db(transaction=True)
def test_tombstone_retry_writes_a_missing_record(tmp_path: Path) -> None:
    organization_id = uuid.uuid4()
    tombstone = OrganizationTombstone.objects.create(organization_id=organization_id)

    with pytest.raises(CommandError, match="already purged"):
        _purge_by_id(organization_id, base_dir=tmp_path)

    records = read_purge_records(directory=_record_directory(tmp_path))
    assert [record.organization_id for record in records] == [organization_id]
    assert read_provisional_purge_records(directory=_record_directory(tmp_path)) == ()
    assert records[0].purged_at == tombstone.purged_at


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
    assert read_purge_records(directory=_record_directory(tmp_path)) == ()
    assert read_provisional_purge_records(directory=_record_directory(tmp_path)) == ()

    _purge(organization, base_dir=tmp_path)

    assert _record_path(tmp_path, organization.pk).exists()
    assert [
        record.organization_id
        for record in read_purge_records(directory=_record_directory(tmp_path))
    ] == [organization.pk]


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
    assert read_purge_records(directory=_record_directory(tmp_path)) == ()
    assert read_provisional_purge_records(directory=_record_directory(tmp_path)) == ()


@pytest.mark.django_db(transaction=True)
def test_failed_mark_leaves_provisional_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="Durable Mark Failure",
        slug="durable-mark-failure",
    )

    def fail_commit(_write: object) -> None:
        raise PurgeRecordError("state write failed")

    monkeypatch.setattr(_purge_support, "commit_purge_record", fail_commit)

    with pytest.raises(CommandError, match="could not be marked committed"):
        _purge(organization, base_dir=tmp_path)

    assert not Organization.objects.filter(pk=organization.pk).exists()
    assert OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    assert read_purge_records(directory=_record_directory(tmp_path)) == ()
    records = read_provisional_purge_records(directory=_record_directory(tmp_path))
    assert [record.organization_id for record in records] == [organization.pk]

    # A restore of the pre-purge dump removes the tombstone and returns the
    # organization row; the provisional record is still recoverable.
    OrganizationTombstone.objects.filter(organization_id=organization.pk).delete()
    Organization.objects.create(
        id=organization.pk,
        name="Durable Mark Failure",
        slug="durable-mark-failure",
    )
    records = read_provisional_purge_records(directory=_record_directory(tmp_path))
    assert [record.organization_id for record in records] == [organization.pk]


@pytest.mark.django_db(transaction=True)
def test_interruption_after_the_record_write_keeps_provisional_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An interruption after the write must not delete the only external evidence."""
    organization = Organization.objects.create(
        name="Durable Write Interruption",
        slug="durable-write-interruption",
    )
    real_write = _purge_support._PurgeSupportMixin._write_canonical_durable_purge_record

    def write_then_interrupt(self: Any, tombstone: OrganizationTombstone) -> Any:
        real_write(self, tombstone)
        raise KeyboardInterrupt("interrupted after the record write")

    monkeypatch.setattr(
        _purge_support._PurgeSupportMixin,
        "_write_canonical_durable_purge_record",
        write_then_interrupt,
    )

    with pytest.raises(KeyboardInterrupt):
        _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert read_purge_records(directory=_record_directory(tmp_path)) == ()
    records = read_provisional_purge_records(directory=_record_directory(tmp_path))
    assert [record.organization_id for record in records] == [organization.pk]


@pytest.mark.django_db(transaction=True)
def test_dry_run_writes_no_record(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Durable Dry Run",
        slug="durable-dry-run",
    )

    _purge(organization, base_dir=tmp_path, dry_run=True)

    assert not _record_directory(tmp_path).exists()
    assert read_purge_records(directory=_record_directory(tmp_path)) == ()
    assert read_provisional_purge_records(directory=_record_directory(tmp_path)) == ()
