"""The organization purge records durable intent outside the database.

The intent is appended to the append-only purge-authority journal before any
row is deleted and marked terminal after the deferred file effects complete; a
write failure refuses the purge before deletion.  These tests exercise the normal record, the
simulated pre-purge restore, write and terminal-mark failures, the autocommit
and outer-transaction refusals, the tombstone retry, the intent-before-delete
ordering, and the dry-run path.
"""

from __future__ import annotations

import shutil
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

from quickscale_core import _purge_authority_journal, purge_records
from quickscale_core.dr_engine import _purge_barrier
from quickscale_core.runtime import (
    BackupError,
    FilesystemPurgeAuthority,
    PurgeAuthorityError,
    get_purge_authority_directory,
    lifecycle_lease,
)
from quickscale_modules_orgs import _purge_support
from quickscale_modules_orgs.management.commands.quickscale_orgs_purge_organization import (
    Command,
)
from quickscale_modules_orgs.models import Organization, OrganizationTombstone


def _authority(base_dir: Path) -> FilesystemPurgeAuthority:
    return FilesystemPurgeAuthority(base_dir=base_dir)


def _journal(base_dir: Path, organization_id: uuid.UUID) -> Path:
    return get_purge_authority_directory(base_dir) / f"{organization_id}.jsonl"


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
def test_purge_records_a_terminal_intent(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Durable Intent",
        slug="durable-intent",
    )

    _purge(organization, base_dir=tmp_path)

    authority = _authority(tmp_path)
    terminal = authority.read_terminal()
    assert [state.intent.organization_id for state in terminal] == [organization.pk]
    assert authority.read_pending() == ()
    state = terminal[0]
    assert state.terminal is not None
    assert state.terminal.completed_at >= state.intent.recorded_at
    assert _journal(tmp_path, organization.pk).exists()
    tombstone = OrganizationTombstone.objects.get(organization_id=organization.pk)
    assert state.intent.recorded_at <= tombstone.purged_at
    assert state.terminal.completed_at >= tombstone.purged_at
    assert state.effects is not None
    assert state.effects.completed_at <= state.terminal.completed_at
    assert not (tmp_path / ".quickscale" / "backups" / "purge-records").exists()


@pytest.mark.django_db(transaction=True)
def test_intent_survives_a_pre_purge_database_restore(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Restored Intent",
        slug="restored-intent",
    )
    _purge(organization, base_dir=tmp_path)
    # A restore of the pre-purge dump removes the database tombstone and
    # re-materializes the organization row; the intent is outside both.
    OrganizationTombstone.objects.filter(organization_id=organization.pk).delete()
    Organization.objects.create(
        id=organization.pk,
        name="Restored Intent",
        slug="restored-intent",
    )

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    authority = _authority(tmp_path)
    assert [state.intent.organization_id for state in authority.read_terminal()] == [
        organization.pk
    ]
    assert authority.read_pending() == ()


@pytest.mark.django_db(transaction=True)
def test_failed_intent_write_aborts_the_purge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="Durable Write Failure",
        slug="durable-write-failure",
    )

    def fail_record_intent(
        _self: FilesystemPurgeAuthority,
        _intent: object,
    ) -> Any:
        raise PurgeAuthorityError("disk full")

    monkeypatch.setattr(
        FilesystemPurgeAuthority,
        "record_intent",
        fail_record_intent,
    )

    with pytest.raises(CommandError, match="could not be recorded"):
        _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    authority = _authority(tmp_path)
    assert authority.read_pending() == ()
    assert authority.read_terminal() == ()
    assert list(get_purge_authority_directory(tmp_path).glob("*.jsonl")) == []


@pytest.mark.django_db(transaction=True)
def test_intent_is_recorded_before_the_first_delete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="Durable Ordering",
        slug="durable-ordering",
    )
    observed: list[tuple[uuid.UUID, ...]] = []

    def stop_before_delete(_command: Any, _organization: Organization) -> None:
        observed.append(
            tuple(
                state.intent.organization_id
                for state in _authority(tmp_path).read_pending()
            )
        )
        raise CommandError("stop before delete")

    monkeypatch.setattr(Command, "_delete_owned_rows", stop_before_delete)

    with pytest.raises(CommandError, match="stop before delete"):
        _purge(organization, base_dir=tmp_path)

    assert observed == [(organization.pk,)]
    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    authority = _authority(tmp_path)
    assert [state.intent.organization_id for state in authority.read_pending()] == [
        organization.pk
    ]
    assert authority.read_terminal() == ()


@pytest.mark.django_db(transaction=True)
def test_tombstone_retry_records_a_terminal_intent(tmp_path: Path) -> None:
    organization_id = uuid.uuid4()
    tombstone = OrganizationTombstone.objects.create(organization_id=organization_id)

    with pytest.raises(CommandError, match="already purged"):
        _purge_by_id(organization_id, base_dir=tmp_path)

    authority = _authority(tmp_path)
    terminal = authority.read_terminal()
    assert [state.intent.organization_id for state in terminal] == [organization_id]
    assert authority.read_pending() == ()
    state = terminal[0]
    assert state.intent.recorded_at == tombstone.purged_at
    assert state.terminal is not None
    assert state.terminal.completed_at == tombstone.purged_at
    assert state.effects is not None
    assert state.effects.completed_at >= state.terminal.completed_at


@pytest.mark.django_db(transaction=True)
def test_tombstone_heal_keeps_a_between_capture_restorable(tmp_path: Path) -> None:
    """A capture after the purge but before the heal stays post-purge."""
    organization_id = uuid.uuid4()
    OrganizationTombstone.objects.create(organization_id=organization_id)
    original_purged_at = datetime.now(timezone.utc) - timedelta(days=1)
    OrganizationTombstone.objects.filter(organization_id=organization_id).update(
        purged_at=original_purged_at
    )

    with pytest.raises(CommandError, match="already purged"):
        _purge_by_id(organization_id, base_dir=tmp_path)

    authority = _authority(tmp_path)
    state = next(
        state
        for state in authority.read_terminal()
        if state.intent.organization_id == organization_id
    )
    assert state.intent.recorded_at == original_purged_at
    assert state.terminal is not None
    assert state.terminal.completed_at == original_purged_at
    assert state.effects is not None
    assert state.effects.completed_at > state.terminal.completed_at

    between_capture = original_purged_at + timedelta(hours=1)
    with override_settings(BASE_DIR=tmp_path):
        database_restore = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=between_capture,
        )
        media_sync = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=between_capture,
            require_effects_proof=True,
        )

    assert database_restore.allowed
    assert database_restore.plan.organizations == ()
    assert not media_sync.allowed
    assert any(
        "file effects for organization" in issue for issue in media_sync.blocking_issues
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
    authority = _authority(tmp_path)
    assert authority.read_pending() == ()
    assert authority.read_terminal() == ()

    _purge(organization, base_dir=tmp_path)

    assert _journal(tmp_path, organization.pk).exists()
    assert [state.intent.organization_id for state in authority.read_terminal()] == [
        organization.pk
    ]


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
    authority = _authority(tmp_path)
    assert authority.read_pending() == ()
    assert authority.read_terminal() == ()


@pytest.mark.django_db(transaction=True)
def test_failed_terminal_mark_leaves_pending_intent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="Durable Mark Failure",
        slug="durable-mark-failure",
    )

    def fail_mark_terminal(
        _self: FilesystemPurgeAuthority,
        _intent: object,
        *,
        completed_at: object,
    ) -> Any:
        raise PurgeAuthorityError("state write failed")

    monkeypatch.setattr(
        FilesystemPurgeAuthority,
        "mark_terminal",
        fail_mark_terminal,
    )

    with pytest.raises(CommandError, match="could not be marked terminal"):
        _purge(organization, base_dir=tmp_path)

    assert not Organization.objects.filter(pk=organization.pk).exists()
    assert OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    authority = _authority(tmp_path)
    assert [state.intent.organization_id for state in authority.read_pending()] == [
        organization.pk
    ]
    assert authority.read_terminal() == ()

    # The tombstone retry records a new intent and completes it; the failed
    # attempt stays pending as evidence.
    monkeypatch.undo()
    with pytest.raises(CommandError, match="already purged"):
        _purge_by_id(organization.pk, base_dir=tmp_path)
    authority = _authority(tmp_path)
    assert [state.intent.organization_id for state in authority.read_terminal()] == [
        organization.pk
    ]
    assert [state.intent.organization_id for state in authority.read_pending()] == [
        organization.pk
    ]


@pytest.mark.django_db(transaction=True)
def test_partial_terminal_append_is_retried_by_the_tombstone(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="Durable Partial Terminal",
        slug="durable-partial-terminal",
    )
    media_deletions: list[uuid.UUID] = []
    real_delete_media = Command._delete_organization_media

    def record_media_deletion(
        self: Any,
        org_id: uuid.UUID,
        *,
        coordinator: Any,
    ) -> None:
        media_deletions.append(org_id)
        real_delete_media(self, org_id, coordinator=coordinator)

    monkeypatch.setattr(Command, "_delete_organization_media", record_media_deletion)

    real_write = _purge_authority_journal.os.write
    event_writes = 0

    def fail_first_terminal_append(descriptor: int, payload: bytes) -> int:
        nonlocal event_writes
        data = bytes(payload)
        if b'"event": "terminal"' in data:
            event_writes += 1
            if event_writes == 1:
                return real_write(descriptor, data[:10])
            if event_writes == 2:
                raise OSError("disk full")
        return real_write(descriptor, data)

    with monkeypatch.context() as patch:
        patch.setattr(
            _purge_authority_journal.os,
            "write",
            fail_first_terminal_append,
        )
        with pytest.raises(CommandError, match="could not be marked terminal"):
            _purge(organization, base_dir=tmp_path)

    # The file effects ran before the terminal append, so the failed mark
    # leaves only the intent pending; the media work is already done.
    assert media_deletions == [organization.pk]
    assert not Organization.objects.filter(pk=organization.pk).exists()
    assert OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    authority = _authority(tmp_path)
    assert [state.intent.organization_id for state in authority.read_pending()] == [
        organization.pk
    ]
    assert authority.read_terminal() == ()

    with pytest.raises(CommandError, match="already purged"):
        _purge_by_id(organization.pk, base_dir=tmp_path)

    # The retry re-runs the same idempotent effects and appends its own
    # terminal; the failed attempt stays pending as evidence.
    assert media_deletions == [organization.pk, organization.pk]
    authority = _authority(tmp_path)
    assert [state.intent.organization_id for state in authority.read_terminal()] == [
        organization.pk
    ]
    assert [state.intent.organization_id for state in authority.read_pending()] == [
        organization.pk
    ]


@pytest.mark.django_db(transaction=True)
def test_interruption_after_the_intent_write_keeps_pending_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An interruption after the write must not delete the only external evidence."""
    organization = Organization.objects.create(
        name="Durable Write Interruption",
        slug="durable-write-interruption",
    )
    real_record = _purge_support._PurgeSupportMixin._record_purge_intent

    def record_then_interrupt(
        self: Any,
        organization_id: uuid.UUID,
        *,
        recorded_at: datetime,
    ) -> Any:
        real_record(self, organization_id, recorded_at=recorded_at)
        raise KeyboardInterrupt("interrupted after the intent write")

    monkeypatch.setattr(
        _purge_support._PurgeSupportMixin,
        "_record_purge_intent",
        record_then_interrupt,
    )

    with pytest.raises(KeyboardInterrupt):
        _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()
    authority = _authority(tmp_path)
    assert [state.intent.organization_id for state in authority.read_pending()] == [
        organization.pk
    ]
    assert authority.read_terminal() == ()


@pytest.mark.django_db(transaction=True)
def test_purge_keeps_legacy_purge_records_readable(tmp_path: Path) -> None:
    legacy = purge_records.PurgeRecord(
        organization_id=uuid.uuid4(),
        purged_at=datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc),
    )
    write = purge_records.write_canonical_purge_record(
        legacy,
        directory=purge_records.get_purge_record_directory(tmp_path),
    )
    purge_records.commit_purge_record(write)

    organization = Organization.objects.create(
        name="Legacy History",
        slug="legacy-history",
    )
    _purge(organization, base_dir=tmp_path)

    authority = _authority(tmp_path)
    states = authority.read_legacy_terminal()
    assert len(states) == 1
    assert states[0].legacy is True
    assert states[0].intent.organization_id == legacy.organization_id
    assert write.path.exists()


@pytest.mark.django_db(transaction=True)
def test_dry_run_writes_no_intent(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Durable Dry Run",
        slug="durable-dry-run",
    )

    _purge(organization, base_dir=tmp_path, dry_run=True)

    assert not get_purge_authority_directory(tmp_path).exists()
    authority = _authority(tmp_path)
    assert authority.read_pending() == ()
    assert authority.read_terminal() == ()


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
    assert not get_purge_authority_directory(tmp_path).exists()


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


@pytest.mark.django_db(transaction=True)
def test_purge_refuses_in_production_without_a_declared_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="Undeclared Journal",
        slug="undeclared-journal",
    )
    monkeypatch.delenv("QS_PURGE_AUTHORITY_DIRECTORY", raising=False)
    monkeypatch.delenv("QS_ALLOW_LOCAL_PURGE_AUTHORITY", raising=False)

    with override_settings(DEBUG=False, QS_PURGE_AUTHORITY_DIRECTORY=""):
        with pytest.raises(CommandError, match="QS_PURGE_AUTHORITY_DIRECTORY"):
            _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not get_purge_authority_directory(tmp_path).exists()


@pytest.mark.django_db(transaction=True)
def test_purge_writes_the_declared_journal_directory(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Declared Journal",
        slug="declared-journal",
    )
    volume = tmp_path.parent / f"{tmp_path.name}-volume" / "purge-authority"

    with override_settings(
        DEBUG=False,
        QS_PURGE_AUTHORITY_DIRECTORY=str(volume),
    ):
        _purge(organization, base_dir=tmp_path)

    assert (volume / f"{organization.pk}.jsonl").exists()
    assert not get_purge_authority_directory(tmp_path).exists()


@pytest.mark.django_db(transaction=True)
def test_purge_refuses_to_recreate_a_dropped_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = Organization.objects.create(
        name="First Purge",
        slug="first-purge",
    )
    _purge(first, base_dir=tmp_path)
    journal_directory = get_purge_authority_directory(tmp_path)
    shutil.rmtree(journal_directory)
    monkeypatch.setattr(
        "quickscale_core.dr_engine.persistence.get_newest_live_snapshot",
        lambda: object(),
    )

    second = Organization.objects.create(
        name="Second Purge",
        slug="second-purge",
    )
    with pytest.raises(CommandError, match="Retained recovery points"):
        _purge(second, base_dir=tmp_path)

    assert not journal_directory.exists()
    assert Organization.objects.filter(pk=second.pk).exists()
