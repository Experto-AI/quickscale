"""A completed purge records its database history beside the file journal.

The history row is written in the same transaction as the purge, carries the
journal's purge ID, and lives in a table every DR dump excludes, so a restore
of an older recovery point cannot erase it.  These tests prove the normal
agreement, the failed-purge rollback, the registration, and a real dump's
archive contents.
"""

from __future__ import annotations

import os
import subprocess
import uuid
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import override_settings

from quickscale_core.dr_engine.primitives import _build_pg_dump_command
from quickscale_core.runtime import (
    FilesystemPurgeAuthority,
    PurgeAuthorityError,
    PurgeIntentState,
    registered_purge_history_tables,
)
from quickscale_modules_orgs.management.commands.quickscale_orgs_purge_organization import (
    Command,
)
from quickscale_modules_orgs.models import (
    Organization,
    OrganizationPurgeHistory,
    OrganizationTombstone,
)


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


def _terminal_state(
    base_dir: Path,
    organization_id: uuid.UUID,
) -> PurgeIntentState:
    authority = FilesystemPurgeAuthority(base_dir=base_dir)
    return next(
        state
        for state in authority.read_terminal()
        if state.intent.organization_id == organization_id
    )


def _registered_history_table() -> str:
    return str(OrganizationPurgeHistory._meta.db_table)


def test_orgs_registers_its_purge_history_table_for_dump_exclusion() -> None:
    assert _registered_history_table() in registered_purge_history_tables()


@pytest.mark.django_db(transaction=True)
def test_purge_writes_the_database_history_with_the_journal_identity(
    tmp_path: Path,
) -> None:
    organization = Organization.objects.create(
        name="History Agreement",
        slug="history-agreement",
    )

    _purge(organization, base_dir=tmp_path)

    history = OrganizationPurgeHistory.objects.get(
        organization_id=organization.pk,
    )
    tombstone = OrganizationTombstone.objects.get(organization_id=organization.pk)
    state = _terminal_state(tmp_path, organization.pk)

    assert history.purge_id == state.intent.intent_id
    assert history.completed_at == tombstone.purged_at
    assert state.terminal is not None
    assert state.terminal.completed_at >= history.completed_at


@pytest.mark.django_db(transaction=True)
def test_failed_purge_writes_no_history_or_terminal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="History Failure",
        slug="history-failure",
    )

    def stop_before_delete(_command: object, _organization: Organization) -> None:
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

    authority = FilesystemPurgeAuthority(base_dir=tmp_path)
    assert authority.read_terminal() == ()
    # The pre-delete journal intent stays as the existing recovery evidence.
    assert [state.intent.organization_id for state in authority.read_pending()] == [
        organization.pk
    ]


@pytest.mark.django_db(transaction=True)
def test_history_write_failure_rolls_back_the_purge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="History Store Failure",
        slug="history-store-failure",
    )

    def fail_history_write(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("history store unavailable")

    monkeypatch.setattr(
        Command,
        "_record_purge_history",
        fail_history_write,
    )

    with pytest.raises(RuntimeError, match="history store unavailable"):
        _purge(organization, base_dir=tmp_path)

    assert Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationTombstone.objects.filter(
        organization_id=organization.pk
    ).exists()
    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=organization.pk
    ).exists()

    authority = FilesystemPurgeAuthority(base_dir=tmp_path)
    assert authority.read_terminal() == ()
    assert [state.intent.organization_id for state in authority.read_pending()] == [
        organization.pk
    ]


@pytest.mark.django_db(transaction=True)
def test_healed_purge_realigns_the_history_with_the_terminal_intent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization = Organization.objects.create(
        name="History Heal",
        slug="history-heal",
    )

    def fail_mark_terminal(
        _self: FilesystemPurgeAuthority,
        _intent: object,
        *,
        completed_at: object,
    ) -> None:
        raise PurgeAuthorityError("state write failed")

    monkeypatch.setattr(
        FilesystemPurgeAuthority,
        "mark_terminal",
        fail_mark_terminal,
    )
    with pytest.raises(CommandError, match="could not be marked terminal"):
        _purge(organization, base_dir=tmp_path)

    tombstone = OrganizationTombstone.objects.get(organization_id=organization.pk)
    first_record = OrganizationPurgeHistory.objects.get(
        organization_id=organization.pk,
    )
    authority = FilesystemPurgeAuthority(base_dir=tmp_path)
    assert [state.intent.intent_id for state in authority.read_pending()] == [
        first_record.purge_id
    ]
    assert authority.read_terminal() == ()

    # The tombstone retry records a new intent and completes the outstanding
    # effects; the history follows the intent whose terminal now exists.
    monkeypatch.undo()
    with pytest.raises(CommandError, match="already purged"):
        _purge_by_id(organization.pk, base_dir=tmp_path)

    state = _terminal_state(tmp_path, organization.pk)
    healed_record = OrganizationPurgeHistory.objects.get(
        organization_id=organization.pk,
    )
    assert healed_record.purge_id == state.intent.intent_id
    assert state.terminal is not None
    assert healed_record.completed_at == state.terminal.completed_at
    assert healed_record.completed_at == tombstone.purged_at


@pytest.mark.django_db(transaction=True)
def test_real_dump_excludes_the_purge_history_table(tmp_path: Path) -> None:
    """The archive carries no entry for the table, so pg_restore keeps it."""
    table = _registered_history_table()
    settings_dict = dict(connection.settings_dict)
    # The suite's runtime role cannot read FORCE-RLS tables; the integration
    # harness provisions the passwordless postgres superuser beside it, as the
    # backups restore drills already assume.
    settings_dict.update({"USER": "postgres", "PASSWORD": "", "OPTIONS": {}})
    dump_path = tmp_path / "database.dump"

    command, env = _build_pg_dump_command(dump_path, settings_dict)
    assert f"--exclude-table={table}" in command
    subprocess.run(
        command,
        env={**os.environ, **(env or {})},
        check=True,
        capture_output=True,
    )

    listing = subprocess.run(
        ["pg_restore", "--list", str(dump_path)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert Organization._meta.db_table in listing
    assert table not in listing
