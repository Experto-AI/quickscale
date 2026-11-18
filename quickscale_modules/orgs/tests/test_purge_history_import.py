"""The file purge journal imports into the database purge history.

A project retires the append-only file journal only after its terminal purges
are recorded in ``OrganizationPurgeHistory``.  These tests prove the terminal
import, the idempotent rerun, the read-only treatment of the journal, the
refusals (missing, unreadable, unreconciled pending), the healed-retry
supersession rule, the latest-terminal choice, and the dry-run report.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection
from django.test import override_settings

from quickscale_core.runtime import (
    FilesystemPurgeAuthority,
    PurgeIntent,
    lifecycle_lease,
)
from quickscale_modules_orgs.models import (
    Organization,
    OrganizationPurgeHistory,
)

_RECORDED_AT = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
_COMPLETED_AT = _RECORDED_AT + timedelta(seconds=5)


def _journal_directory(base_dir: Path) -> Path:
    return base_dir / ".quickscale" / "backups" / "purge-authority"


def _prepare_journal_directory(base_dir: Path) -> Path:
    directory = _journal_directory(base_dir)
    directory.mkdir(parents=True, mode=0o700)
    return directory


def _authority(base_dir: Path) -> FilesystemPurgeAuthority:
    return FilesystemPurgeAuthority(base_dir=base_dir)


def _record_terminal(
    authority: FilesystemPurgeAuthority,
    organization_id: uuid.UUID,
    *,
    recorded_at: datetime = _RECORDED_AT,
    completed_at: datetime = _COMPLETED_AT,
    intent_id: uuid.UUID | None = None,
) -> PurgeIntent:
    intent = PurgeIntent(
        intent_id=intent_id or uuid.uuid4(),
        organization_id=organization_id,
        recorded_at=recorded_at,
    )
    authority.record_intent(intent)
    authority.mark_effects_complete(intent, completed_at=completed_at)
    authority.mark_terminal(intent, completed_at=completed_at)
    return intent


def _record_heal(
    authority: FilesystemPurgeAuthority,
    organization_id: uuid.UUID,
    *,
    intent_id: uuid.UUID,
    completed_at: datetime,
    effects_completed_at: datetime,
) -> PurgeIntent:
    intent = PurgeIntent(
        intent_id=intent_id,
        organization_id=organization_id,
        recorded_at=completed_at,
    )
    authority.record_intent(intent)
    authority.mark_effects_complete(intent, completed_at=effects_completed_at)
    authority.mark_terminal(intent, completed_at=completed_at)
    return intent


def _record_pending(
    authority: FilesystemPurgeAuthority,
    organization_id: uuid.UUID,
    *,
    recorded_at: datetime = _RECORDED_AT,
) -> PurgeIntent:
    intent = PurgeIntent(
        intent_id=uuid.uuid4(),
        organization_id=organization_id,
        recorded_at=recorded_at,
    )
    authority.record_intent(intent)
    return intent


def _purge(organization: Organization, *, base_dir: Path) -> None:
    with override_settings(BASE_DIR=base_dir):
        call_command(
            "quickscale_orgs_purge_organization",
            organization_id=str(organization.pk),
            confirm=str(organization.pk),
            stdout=StringIO(),
            stderr=StringIO(),
            verbosity=0,
        )


def _purge_by_id(organization_id: uuid.UUID, *, base_dir: Path) -> None:
    with override_settings(BASE_DIR=base_dir):
        call_command(
            "quickscale_orgs_purge_organization",
            organization_id=str(organization_id),
            confirm=str(organization_id),
            stdout=StringIO(),
            stderr=StringIO(),
            verbosity=0,
        )


def _run_import(*, base_dir: Path, **options: Any) -> str:
    stdout = StringIO()
    with override_settings(BASE_DIR=base_dir):
        call_command(
            "quickscale_orgs_import_journal_history",
            stdout=stdout,
            stderr=StringIO(),
            verbosity=0,
            **options,
        )
    return stdout.getvalue()


def _journal_snapshot(base_dir: Path) -> dict[str, tuple[bytes, int]]:
    directory = _journal_directory(base_dir)
    return {
        path.name: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(directory.glob("*.jsonl"))
    }


@pytest.mark.django_db
def test_import_records_one_history_row_per_terminal_purge(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    first_organization = uuid.uuid4()
    second_organization = uuid.uuid4()
    first_intent = _record_terminal(authority, first_organization)
    second_intent = _record_terminal(
        authority,
        second_organization,
        completed_at=_COMPLETED_AT + timedelta(seconds=1),
    )

    output = _run_import(base_dir=tmp_path)

    rows = {row.organization_id: row for row in OrganizationPurgeHistory.objects.all()}
    assert set(rows) == {first_organization, second_organization}
    assert rows[first_organization].purge_id == first_intent.intent_id
    assert rows[first_organization].completed_at == _COMPLETED_AT
    assert rows[second_organization].purge_id == second_intent.intent_id
    assert rows[second_organization].completed_at == _COMPLETED_AT + timedelta(
        seconds=1
    )
    assert "2 terminal record(s) for 2 organization(s)" in output
    assert "Created 2 row(s), updated 0 row(s), left 0 unchanged." in output


@pytest.mark.django_db
def test_rerun_adds_nothing(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    _record_terminal(authority, organization_id)

    _run_import(base_dir=tmp_path)
    first_row = OrganizationPurgeHistory.objects.get(
        organization_id=organization_id,
    )
    output = _run_import(base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.count() == 1
    rerun_row = OrganizationPurgeHistory.objects.get(
        organization_id=organization_id,
    )
    assert rerun_row.purge_id == first_row.purge_id
    assert rerun_row.completed_at == first_row.completed_at
    assert "Created 0 row(s), updated 0 row(s), left 1 unchanged." in output


@pytest.mark.django_db
def test_unreconciled_pending_intent_refuses_with_no_rows(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    pending_organization = uuid.uuid4()
    terminal_organization = uuid.uuid4()
    _record_pending(authority, pending_organization)
    _record_terminal(authority, terminal_organization)
    before = _journal_snapshot(tmp_path)

    with pytest.raises(CommandError, match="pending intent"):
        _run_import(base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.count() == 0
    assert _journal_snapshot(tmp_path) == before


@pytest.mark.django_db
def test_pending_after_the_latest_terminal_refuses(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    _record_terminal(authority, organization_id)
    _record_pending(
        authority,
        organization_id,
        recorded_at=_COMPLETED_AT + timedelta(seconds=1),
    )

    with pytest.raises(CommandError, match="pending intent"):
        _run_import(base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.count() == 0


@pytest.mark.django_db
def test_failed_heal_after_a_completed_purge_refuses_with_no_new_rows(
    tmp_path: Path,
) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    completed_organization = uuid.uuid4()
    other_organization = uuid.uuid4()
    completed = _record_terminal(
        authority,
        completed_organization,
        recorded_at=_RECORDED_AT,
        completed_at=_COMPLETED_AT + timedelta(seconds=10),
    )
    OrganizationPurgeHistory.objects.create(
        organization_id=completed_organization,
        purge_id=completed.intent_id,
        completed_at=_COMPLETED_AT,
    )
    # A tombstone heal backdates its intent to the original purge time and then
    # fails before recording effects or a terminal.
    _record_pending(
        authority,
        completed_organization,
        recorded_at=_COMPLETED_AT,
    )
    _record_terminal(authority, other_organization)

    with pytest.raises(CommandError, match="pending intent"):
        _run_import(base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.count() == 1
    stored = OrganizationPurgeHistory.objects.get(
        organization_id=completed_organization,
    )
    assert stored.purge_id == completed.intent_id
    assert stored.completed_at == _COMPLETED_AT
    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=other_organization
    ).exists()


@pytest.mark.django_db
def test_healed_retry_pending_before_terminal_is_imported(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    _record_pending(authority, organization_id)
    retry = PurgeIntent(
        intent_id=uuid.uuid4(),
        organization_id=organization_id,
        recorded_at=_COMPLETED_AT,
    )
    authority.record_intent(retry)
    authority.mark_terminal(retry, completed_at=_COMPLETED_AT)

    _run_import(base_dir=tmp_path)

    row = OrganizationPurgeHistory.objects.get(organization_id=organization_id)
    assert row.purge_id == retry.intent_id
    assert row.completed_at == _COMPLETED_AT


@pytest.mark.django_db
def test_the_latest_terminal_wins_when_a_purge_was_retried(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    _record_terminal(authority, organization_id)
    latest = _record_terminal(
        authority,
        organization_id,
        recorded_at=_COMPLETED_AT + timedelta(seconds=1),
        completed_at=_COMPLETED_AT + timedelta(seconds=2),
    )

    _run_import(base_dir=tmp_path)

    row = OrganizationPurgeHistory.objects.get(organization_id=organization_id)
    assert row.purge_id == latest.intent_id
    assert row.completed_at == _COMPLETED_AT + timedelta(seconds=2)


@pytest.mark.django_db
def test_existing_row_keeps_its_completion_when_the_identity_changes(
    tmp_path: Path,
) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    OrganizationPurgeHistory.objects.create(
        organization_id=organization_id,
        purge_id=uuid.uuid4(),
        completed_at=_RECORDED_AT,
    )
    terminal = _record_terminal(authority, organization_id)

    output = _run_import(base_dir=tmp_path)

    row = OrganizationPurgeHistory.objects.get(organization_id=organization_id)
    assert row.purge_id == terminal.intent_id
    assert row.completed_at == _RECORDED_AT
    assert OrganizationPurgeHistory.objects.count() == 1
    assert "Created 0 row(s), updated 1 row(s), left 0 unchanged." in output


@pytest.mark.django_db
def test_normal_terminal_does_not_advance_the_recorded_completion(
    tmp_path: Path,
) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    normal = _record_terminal(authority, organization_id)
    OrganizationPurgeHistory.objects.create(
        organization_id=organization_id,
        purge_id=normal.intent_id,
        completed_at=_RECORDED_AT,
    )

    output = _run_import(base_dir=tmp_path)

    row = OrganizationPurgeHistory.objects.get(organization_id=organization_id)
    assert row.purge_id == normal.intent_id
    assert row.completed_at == _RECORDED_AT
    assert "Created 0 row(s), updated 0 row(s), left 1 unchanged." in output


@pytest.mark.django_db
def test_healed_terminal_keeps_the_heal_identity_and_original_completion(
    tmp_path: Path,
) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    normal = _record_terminal(
        authority,
        organization_id,
        recorded_at=_RECORDED_AT,
        completed_at=_COMPLETED_AT + timedelta(seconds=10),
    )
    heal = _record_terminal(
        authority,
        organization_id,
        recorded_at=_COMPLETED_AT,
        completed_at=_COMPLETED_AT,
    )
    OrganizationPurgeHistory.objects.create(
        organization_id=organization_id,
        purge_id=heal.intent_id,
        completed_at=_COMPLETED_AT,
    )

    output = _run_import(base_dir=tmp_path)

    row = OrganizationPurgeHistory.objects.get(organization_id=organization_id)
    assert row.purge_id == heal.intent_id
    assert row.purge_id != normal.intent_id
    assert row.completed_at == _COMPLETED_AT
    assert "Created 0 row(s), updated 0 row(s), left 1 unchanged." in output


@pytest.mark.django_db
def test_import_does_not_delete_an_existing_organization(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    organization = Organization.objects.create(name="Restored Org", slug="restored-org")
    _record_terminal(authority, organization.pk)

    _run_import(base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert OrganizationPurgeHistory.objects.filter(
        organization_id=organization.pk
    ).exists()


@pytest.mark.django_db
def test_missing_journal_store_refuses(tmp_path: Path) -> None:
    with pytest.raises(CommandError, match="missing"):
        _run_import(base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.count() == 0


@pytest.mark.django_db
def test_unreadable_journal_refuses(tmp_path: Path) -> None:
    directory = _prepare_journal_directory(tmp_path)
    (directory / f"{uuid.uuid4()}.jsonl").write_text("not json", encoding="utf-8")

    with pytest.raises(CommandError, match="truncated"):
        _run_import(base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.count() == 0


@pytest.mark.django_db
def test_import_leaves_the_journal_untouched(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    _record_terminal(authority, uuid.uuid4())
    before = _journal_snapshot(tmp_path)

    _run_import(base_dir=tmp_path)

    assert _journal_snapshot(tmp_path) == before


@pytest.mark.django_db
def test_dry_run_reports_without_writing(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    _record_terminal(authority, uuid.uuid4())

    output = _run_import(base_dir=tmp_path, dry_run=True)

    assert OrganizationPurgeHistory.objects.count() == 0
    assert "Dry run: no purge-history rows were written." in output
    assert "Would create 1 row(s), update 0 row(s), leave 0 unchanged." in output

    _run_import(base_dir=tmp_path)
    output = _run_import(base_dir=tmp_path, dry_run=True)

    assert OrganizationPurgeHistory.objects.count() == 1
    assert "Would create 0 row(s), update 0 row(s), leave 1 unchanged." in output


@pytest.mark.django_db
def test_purge_id_recorded_for_another_organization_refuses(
    tmp_path: Path,
) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    shared_purge_id = uuid.uuid4()
    stored_organization = uuid.uuid4()
    journal_organization = uuid.uuid4()
    OrganizationPurgeHistory.objects.create(
        organization_id=stored_organization,
        purge_id=shared_purge_id,
        completed_at=_RECORDED_AT,
    )
    _record_terminal(
        authority,
        journal_organization,
        intent_id=shared_purge_id,
    )

    with pytest.raises(CommandError, match="another organization"):
        _run_import(base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.count() == 1
    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=journal_organization
    ).exists()


@pytest.mark.django_db
def test_duplicate_purge_id_across_journals_refuses(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    shared_purge_id = uuid.uuid4()
    _record_terminal(authority, uuid.uuid4(), intent_id=shared_purge_id)
    _record_terminal(authority, uuid.uuid4(), intent_id=shared_purge_id)

    with pytest.raises(CommandError, match="more than one organization"):
        _run_import(base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.count() == 0


@pytest.mark.django_db
def test_concurrent_history_write_refuses_without_partial_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    _record_terminal(authority, uuid.uuid4())
    _record_terminal(
        authority,
        uuid.uuid4(),
        completed_at=_COMPLETED_AT + timedelta(seconds=1),
    )
    manager = OrganizationPurgeHistory.objects
    real_update_or_create = manager.update_or_create
    calls = 0

    def fail_second_write(
        self: Any,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise IntegrityError("duplicate key value violates unique constraint")
        return real_update_or_create(*args, **kwargs)

    monkeypatch.setattr(
        type(manager),
        "update_or_create",
        fail_second_write,
    )

    with pytest.raises(CommandError, match="concurrent history write"):
        _run_import(base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.count() == 0


@pytest.mark.django_db
def test_repeated_heals_keep_the_latest_completion_identity(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    organization_id = uuid.uuid4()
    _record_terminal(
        authority,
        organization_id,
        recorded_at=_RECORDED_AT,
        completed_at=_COMPLETED_AT,
    )
    earlier_heal = _record_heal(
        authority,
        organization_id,
        intent_id=uuid.UUID("00000000-0000-0000-0000-000000000002"),
        completed_at=_COMPLETED_AT,
        effects_completed_at=_COMPLETED_AT + timedelta(seconds=1),
    )
    latest_heal = _record_heal(
        authority,
        organization_id,
        intent_id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
        completed_at=_COMPLETED_AT,
        effects_completed_at=_COMPLETED_AT + timedelta(seconds=2),
    )
    OrganizationPurgeHistory.objects.create(
        organization_id=organization_id,
        purge_id=latest_heal.intent_id,
        completed_at=_COMPLETED_AT,
    )

    _run_import(base_dir=tmp_path)

    row = OrganizationPurgeHistory.objects.get(organization_id=organization_id)
    assert row.purge_id == latest_heal.intent_id
    assert row.purge_id != earlier_heal.intent_id
    assert row.completed_at == _COMPLETED_AT


@pytest.mark.django_db(transaction=True)
def test_writer_produced_repeated_heals_survive_the_import(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Imported Repeated Heals",
        slug="imported-repeated-heals",
    )
    _purge(organization, base_dir=tmp_path)
    for _ in range(2):
        with pytest.raises(CommandError, match="already purged"):
            _purge_by_id(organization.pk, base_dir=tmp_path)

    healed = OrganizationPurgeHistory.objects.get(organization_id=organization.pk)
    terminal_states = [
        state
        for state in _authority(tmp_path).read_terminal()
        if state.intent.organization_id == organization.pk
    ]
    assert len(terminal_states) == 3

    _run_import(base_dir=tmp_path)

    row = OrganizationPurgeHistory.objects.get(organization_id=organization.pk)
    assert row.purge_id == healed.purge_id
    assert row.completed_at == healed.completed_at


@pytest.mark.django_db(transaction=True)
def test_writer_produced_heal_identity_survives_the_import(tmp_path: Path) -> None:
    organization = Organization.objects.create(
        name="Imported Heal",
        slug="imported-heal",
    )
    _purge(organization, base_dir=tmp_path)
    with pytest.raises(CommandError, match="already purged"):
        _purge_by_id(organization.pk, base_dir=tmp_path)

    healed = OrganizationPurgeHistory.objects.get(organization_id=organization.pk)
    terminal_states = [
        state
        for state in _authority(tmp_path).read_terminal()
        if state.intent.organization_id == organization.pk
    ]
    assert len(terminal_states) == 2
    heal_state = max(terminal_states, key=lambda state: state.intent.recorded_at)
    assert healed.purge_id == heal_state.intent.intent_id
    assert heal_state.terminal is not None
    assert healed.completed_at == heal_state.terminal.completed_at

    _run_import(base_dir=tmp_path)

    row = OrganizationPurgeHistory.objects.get(organization_id=organization.pk)
    assert row.purge_id == healed.purge_id
    assert row.completed_at == healed.completed_at


@pytest.mark.django_db
def test_import_refuses_while_another_lifecycle_operation_holds_the_lock(
    tmp_path: Path,
) -> None:
    _prepare_journal_directory(tmp_path)
    authority = _authority(tmp_path)
    _record_terminal(authority, uuid.uuid4())

    with lifecycle_lease(tmp_path, connection.settings_dict):
        with pytest.raises(CommandError, match="lifecycle"):
            _run_import(base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.count() == 0


@pytest.mark.django_db
def test_empty_journal_directory_imports_nothing(tmp_path: Path) -> None:
    _prepare_journal_directory(tmp_path)

    output = _run_import(base_dir=tmp_path)

    assert OrganizationPurgeHistory.objects.count() == 0
    assert "0 terminal record(s) for 0 organization(s)" in output
    assert "Created 0 row(s), updated 0 row(s), left 0 unchanged." in output
