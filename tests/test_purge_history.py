"""A completed purge records its history in the database.

The history row is written in the same transaction as the purge and lives in a
table every DR dump excludes, so a restore of an older recovery point cannot
erase it.  These tests prove the normal row, the failed-purge rollback, the
registration, the tombstone heal for an older record, and a real dump's
archive contents.
"""

from __future__ import annotations

import os
import subprocess

import time
import uuid
from datetime import timedelta
from io import StringIO
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, connections
from django.db.models.query import QuerySet
from django.test import override_settings
from django.utils import timezone

from quickscale_core.runtime import PurgeAuthorityError, RestoreAttempt

from quickscale_core.dr_engine._primitives import _build_pg_dump_command
from quickscale_core.purge_authority import PurgeHistoryRecord
from quickscale_core.runtime import registered_purge_history_tables
from quickscale_modules_orgs._purge_history import (
    REPLAY_PENDING_ORGANIZATION_ID,
    clear_organization_purge_replay_pending,
    mark_organization_purge_replay_pending,
    read_organization_purge_history,
)
from quickscale_modules_orgs._reconciliation_clear import (
    clear_reconciled_replay_marker,
)
from quickscale_modules_orgs._restore_reconciliation import (
    complete_restore_attempt,
    finish_restore_attempt,
)
from quickscale_modules_orgs.management.commands.quickscale_orgs_purge_organization import (
    Command,
)
from quickscale_modules_orgs.models import (
    Organization,
    OrganizationPurgeHistory,
    OrganizationRestoreAttempt,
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


def _registered_history_table() -> str:
    return str(OrganizationPurgeHistory._meta.db_table)


def test_orgs_registers_its_purge_history_table_for_dump_exclusion() -> None:
    assert _registered_history_table() in registered_purge_history_tables()


@pytest.mark.django_db(transaction=True)
def test_purge_writes_the_database_history_with_the_purge(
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

    assert history.purge_id is not None
    assert history.completed_at == tombstone.purged_at
    assert history.effects_completed_at is not None
    assert history.effects_completed_at >= history.completed_at
    assert not (tmp_path / ".quickscale" / "backups" / "purge-authority").exists()


@pytest.mark.django_db(transaction=True)
def test_failed_purge_writes_no_history(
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
        "_record_purge_history_values",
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


@pytest.mark.django_db(transaction=True)
def test_tombstone_heal_restores_a_missing_history_row(
    tmp_path: Path,
) -> None:
    organization = Organization.objects.create(
        name="History Heal",
        slug="history-heal",
    )
    _purge(organization, base_dir=tmp_path)
    tombstone = OrganizationTombstone.objects.get(organization_id=organization.pk)
    OrganizationPurgeHistory.objects.filter(organization_id=organization.pk).delete()

    with pytest.raises(CommandError, match="already purged"):
        _purge_by_id(organization.pk, base_dir=tmp_path)

    healed = OrganizationPurgeHistory.objects.get(
        organization_id=organization.pk,
    )
    assert healed.completed_at == tombstone.purged_at
    assert healed.effects_completed_at is not None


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
    assert OrganizationRestoreAttempt._meta.db_table not in listing


@pytest.mark.django_db(transaction=True)
def test_clear_removes_the_restore_attempt_chain() -> None:
    """A successful or operator clear removes the additive attempt evidence."""
    OrganizationRestoreAttempt.objects.create(
        attempt_id=uuid.uuid4(),
        started_at=timezone.now(),
        outcome="rolled_back",
    )
    mark_organization_purge_replay_pending(())

    clear_organization_purge_replay_pending()

    assert OrganizationRestoreAttempt.objects.count() == 0
    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=REPLAY_PENDING_ORGANIZATION_ID,
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_success_clear_refuses_a_newer_marker_generation() -> None:
    """A completed restore cannot clear a marker a newer attempt wrote."""
    attempt_id = uuid.uuid4()
    OrganizationRestoreAttempt.objects.create(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        outcome="started",
    )
    marker_completed_at = mark_organization_purge_replay_pending(())
    OrganizationPurgeHistory.objects.filter(
        organization_id=REPLAY_PENDING_ORGANIZATION_ID,
    ).update(completed_at=marker_completed_at + timedelta(seconds=1))

    with pytest.raises(PurgeAuthorityError, match="changed after this restore"):
        clear_organization_purge_replay_pending(
            marker_completed_at=marker_completed_at,
            attempt_id=attempt_id,
        )

    marker = OrganizationPurgeHistory.objects.get(
        organization_id=REPLAY_PENDING_ORGANIZATION_ID,
    )
    assert marker.replay_pending is True
    assert OrganizationRestoreAttempt.objects.filter(
        attempt_id=attempt_id,
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_success_clear_refuses_a_newer_attempt() -> None:
    """A completed restore cannot delete a newer attempt's evidence."""
    attempt_id = uuid.uuid4()
    OrganizationRestoreAttempt.objects.create(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        outcome="started",
    )
    marker_completed_at = mark_organization_purge_replay_pending(())
    OrganizationRestoreAttempt.objects.create(
        attempt_id=uuid.uuid4(),
        started_at=timezone.now(),
        outcome="started",
    )

    with pytest.raises(PurgeAuthorityError, match="newer restore attempt"):
        clear_organization_purge_replay_pending(
            marker_completed_at=marker_completed_at,
            attempt_id=attempt_id,
        )

    assert (
        OrganizationPurgeHistory.objects.get(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID,
        ).replay_pending
        is True
    )
    assert OrganizationRestoreAttempt.objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_finish_preserves_a_completed_attempt() -> None:
    """A later clear failure must not rewrite an established completion."""
    attempt_id = uuid.uuid4()
    finished_at = timezone.now() - timedelta(seconds=1)
    OrganizationRestoreAttempt.objects.create(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        finished_at=finished_at,
        outcome="completed",
    )
    attempt = RestoreAttempt(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        source="source",
        target_database="target",
    )

    finish_restore_attempt(attempt, "a later clear error")

    row = OrganizationRestoreAttempt.objects.get(attempt_id=attempt_id)
    assert row.outcome == "completed"
    assert row.finished_at == finished_at


@pytest.mark.django_db(transaction=True)
def test_finish_marks_a_preparing_attempt_not_started() -> None:
    """A begin that failed before pg_restore is resolved, not ambiguous."""
    attempt_id = uuid.uuid4()
    OrganizationRestoreAttempt.objects.create(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        outcome="preparing",
        probe_supported=True,
        probe_name="qs-restore-preparing",
    )
    attempt = RestoreAttempt(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        source="source",
        target_database="target",
    )

    finish_restore_attempt(attempt, "probe write failed")

    row = OrganizationRestoreAttempt.objects.get(attempt_id=attempt_id)
    assert row.outcome == "not_started"
    assert row.finished_at is not None


@pytest.mark.django_db(transaction=True)
def test_success_clear_allows_a_not_started_prior_attempt() -> None:
    """A pre-launch failure is retired by the next successful restore."""
    prior_id = uuid.uuid4()
    OrganizationRestoreAttempt.objects.create(
        attempt_id=prior_id,
        started_at=timezone.now() - timedelta(seconds=2),
        finished_at=timezone.now() - timedelta(seconds=1),
        outcome="not_started",
    )
    completing_id = uuid.uuid4()
    OrganizationRestoreAttempt.objects.create(
        attempt_id=completing_id,
        started_at=timezone.now(),
        finished_at=timezone.now(),
        outcome="completed",
    )
    marker_completed_at = mark_organization_purge_replay_pending(())

    clear_organization_purge_replay_pending(
        marker_completed_at=marker_completed_at,
        attempt_id=completing_id,
    )

    assert OrganizationRestoreAttempt.objects.count() == 0
    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=REPLAY_PENDING_ORGANIZATION_ID,
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_success_clear_refuses_an_unresolved_earlier_attempt() -> None:
    """A prior committed or unknown attempt keeps the newer marker."""
    prior_id = uuid.uuid4()
    OrganizationRestoreAttempt.objects.create(
        attempt_id=prior_id,
        started_at=timezone.now() - timedelta(seconds=2),
        finished_at=timezone.now() - timedelta(seconds=1),
        outcome="committed",
    )
    completing_id = uuid.uuid4()
    OrganizationRestoreAttempt.objects.create(
        attempt_id=completing_id,
        started_at=timezone.now(),
        finished_at=timezone.now(),
        outcome="completed",
    )
    marker_completed_at = mark_organization_purge_replay_pending(())

    with pytest.raises(PurgeAuthorityError, match="unresolved"):
        clear_organization_purge_replay_pending(
            marker_completed_at=marker_completed_at,
            attempt_id=completing_id,
        )

    assert (
        OrganizationPurgeHistory.objects.get(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID,
        ).replay_pending
        is True
    )
    assert OrganizationRestoreAttempt.objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_finish_does_not_overwrite_a_superseded_attempt() -> None:
    """A delayed failure writer keeps a retry's terminal supersede."""
    attempt_id = uuid.uuid4()
    finished_at = timezone.now() - timedelta(seconds=1)
    OrganizationRestoreAttempt.objects.create(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        finished_at=finished_at,
        outcome="superseded",
        detail="superseded by the completing attempt",
    )
    attempt = RestoreAttempt(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        source="source",
        target_database="target",
    )

    finish_restore_attempt(attempt, "a delayed failure")

    row = OrganizationRestoreAttempt.objects.get(attempt_id=attempt_id)
    assert row.outcome == "superseded"
    assert row.finished_at == finished_at
    assert row.detail == "superseded by the completing attempt"


class _FakeFinalizerCursor:
    """Record finalizer statements without a database connection."""

    def __init__(self, rows: list[tuple]) -> None:
        self.rows = rows
        self.executed: list[tuple[str, object]] = []

    def execute(self, statement: object, params: object = None) -> None:
        self.executed.append((str(statement), params))

    def fetchall(self) -> list[tuple]:
        return self.rows


def test_finalizer_refuses_an_equal_start_resolved_row() -> None:
    """The finalizer applies the shared start-order rule to resolved rows too."""
    from psycopg2 import sql

    from quickscale_modules_orgs._restore_lease import _retire_attempts

    attempt_id = uuid.uuid4()
    started = timezone.now()
    cursor = _FakeFinalizerCursor(
        [
            (str(attempt_id), started, started, "started", "", False),
            (str(uuid.uuid4()), started, started, "rolled_back", "", False),
        ]
    )

    with pytest.raises(PurgeAuthorityError, match="did not start before"):
        _retire_attempts(
            cursor,
            sql.Identifier("attempts"),
            started,
            attempt_id,
        )

    assert not any("DELETE" in statement for statement, _ in cursor.executed)


@pytest.mark.django_db(transaction=True)
def test_finish_keeps_a_supersede_committed_after_its_read() -> None:
    """The conditional write loses to a retry that supersedes after the read."""
    attempt_id = uuid.uuid4()
    superseding_id = uuid.uuid4()
    OrganizationRestoreAttempt.objects.create(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        outcome="started",
        probe_supported=True,
        probe_name="qs-restore-race",
    )
    attempt = RestoreAttempt(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        source="source",
        target_database="target",
    )

    superseded_at = timezone.now()

    def supersede_after_read(_probe_name: str) -> bool:
        OrganizationRestoreAttempt.objects.filter(attempt_id=attempt_id).update(
            outcome="superseded",
            finished_at=superseded_at,
            detail=f"superseded by {superseding_id}",
        )
        return True

    with patch(
        "quickscale_modules_orgs._restore_reconciliation._probe_exists",
        side_effect=supersede_after_read,
    ):
        finish_restore_attempt(attempt, "a delayed failure")

    row = OrganizationRestoreAttempt.objects.get(attempt_id=attempt_id)
    assert row.outcome == "superseded"
    assert row.detail == f"superseded by {superseding_id}"
    assert row.finished_at == superseded_at


@pytest.mark.django_db(transaction=True)
def test_complete_does_not_overwrite_a_superseded_attempt() -> None:
    """A delayed success writer keeps a retry's terminal supersede."""
    attempt_id = uuid.uuid4()
    finished_at = timezone.now() - timedelta(seconds=1)
    OrganizationRestoreAttempt.objects.create(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        finished_at=finished_at,
        outcome="superseded",
        detail="superseded by the completing attempt",
    )
    attempt = RestoreAttempt(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        source="source",
        target_database="target",
    )

    complete_restore_attempt(attempt)

    row = OrganizationRestoreAttempt.objects.get(attempt_id=attempt_id)
    assert row.outcome == "superseded"
    assert row.finished_at == finished_at
    assert row.detail == "superseded by the completing attempt"


@pytest.mark.django_db(transaction=True)
def test_success_clear_allows_the_pre_0005_table_created_by_forward_migration() -> None:
    """A restore that began on 0004 has no evidence row but still clears."""
    marker_completed_at = mark_organization_purge_replay_pending(())

    clear_organization_purge_replay_pending(
        marker_completed_at=marker_completed_at,
        attempt_id=uuid.uuid4(),
    )

    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=REPLAY_PENDING_ORGANIZATION_ID,
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_success_clear_preserves_a_row_inserted_after_the_inspection() -> None:
    """A concurrent terminal row arriving after the read keeps its evidence."""
    attempt_id = uuid.uuid4()
    OrganizationRestoreAttempt.objects.create(
        attempt_id=attempt_id,
        started_at=timezone.now() - timedelta(seconds=2),
        finished_at=timezone.now() - timedelta(seconds=1),
        outcome="completed",
    )
    marker_completed_at = mark_organization_purge_replay_pending(())
    inserted_id = uuid.uuid4()
    original_values_list = QuerySet.values_list

    def values_with_insert(self, *args, **kwargs):
        rows = tuple(original_values_list(self, *args, **kwargs))
        if args[:4] == (
            "attempt_id",
            "started_at",
            "finished_at",
            "outcome",
        ):
            OrganizationRestoreAttempt.objects.create(
                attempt_id=inserted_id,
                started_at=marker_completed_at - timedelta(seconds=3),
                finished_at=marker_completed_at + timedelta(seconds=1),
                outcome="unknown",
            )
        return rows

    with patch("django.db.models.query.QuerySet.values_list", new=values_with_insert):
        clear_organization_purge_replay_pending(
            marker_completed_at=marker_completed_at,
            attempt_id=attempt_id,
        )

    assert not OrganizationRestoreAttempt.objects.filter(
        attempt_id=attempt_id,
    ).exists()
    assert OrganizationRestoreAttempt.objects.filter(
        attempt_id=inserted_id,
    ).exists()
    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=REPLAY_PENDING_ORGANIZATION_ID,
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_operator_clear_refuses_a_marker_updated_while_waiting() -> None:
    """The generation predicate is applied at DELETE time, not at selection."""
    marker_completed_at = mark_organization_purge_replay_pending(())
    errors: list[BaseException] = []

    def run_clear() -> None:
        try:
            clear_reconciled_replay_marker(
                marker_recorded_at=marker_completed_at,
                attempt_ids=(),
                probe_names=(),
            )
        except BaseException as exc:  # noqa: BLE001 - captured for the assertion
            errors.append(exc)
        finally:
            connections["default"].close()

    table_name = OrganizationPurgeHistory._meta.db_table
    with connections["default"].cursor() as cursor:
        cursor.execute("BEGIN")
        cursor.execute(
            f'SELECT organization_id FROM "{table_name}" '  # noqa: S608
            "WHERE organization_id = %s FOR UPDATE",
            [REPLAY_PENDING_ORGANIZATION_ID],
        )
        thread = Thread(target=run_clear)
        thread.start()
        time.sleep(0.5)
        cursor.execute(
            f'UPDATE "{table_name}" SET completed_at = %s '  # noqa: S608
            "WHERE organization_id = %s",
            [
                marker_completed_at + timedelta(seconds=1),
                REPLAY_PENDING_ORGANIZATION_ID,
            ],
        )
        cursor.execute("COMMIT")
    thread.join(10)

    assert not thread.is_alive()
    assert errors
    assert "changed after it was inspected" in str(errors[0])
    assert (
        OrganizationPurgeHistory.objects.get(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID,
        ).replay_pending
        is True
    )


@pytest.mark.django_db(transaction=True)
def test_replay_marker_writes_the_known_history_and_clears_it() -> None:
    """The marker is durable on the preserved row until the re-apply clears it."""
    from django.utils import timezone

    organization = Organization.objects.create(
        name="Replay Marker",
        slug="replay-marker",
    )
    completed_at = timezone.now()
    record = PurgeHistoryRecord(
        table_name=OrganizationPurgeHistory._meta.db_table,
        organization_id=organization.pk,
        purge_id=uuid.uuid4(),
        completed_at=completed_at,
    )

    mark_organization_purge_replay_pending((record,))

    history = OrganizationPurgeHistory.objects.get(
        organization_id=organization.pk,
    )
    assert history.purge_id == record.purge_id
    assert history.completed_at == completed_at
    assert history.replay_pending is True

    clear_organization_purge_replay_pending()

    history.refresh_from_db()
    assert history.replay_pending is False


@pytest.mark.django_db(transaction=True)
def test_replay_marker_covers_history_the_target_never_recorded() -> None:
    """A cross-database restore can carry history the target has not seen."""
    from django.utils import timezone

    record = PurgeHistoryRecord(
        table_name=OrganizationPurgeHistory._meta.db_table,
        organization_id=uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=timezone.now(),
    )

    mark_organization_purge_replay_pending((record,))

    history = OrganizationPurgeHistory.objects.get(
        organization_id=record.organization_id,
    )
    assert history.purge_id == record.purge_id
    assert history.replay_pending is True


@pytest.mark.django_db(transaction=True)
def test_restore_level_marker_is_written_without_known_history() -> None:
    """A source's first purge can arrive after pg_restore; the marker must exist."""
    mark_organization_purge_replay_pending(())

    sentinel = OrganizationPurgeHistory.objects.get(
        organization_id=REPLAY_PENDING_ORGANIZATION_ID,
    )
    assert sentinel.replay_pending is True
    assert read_organization_purge_history() == ()

    clear_organization_purge_replay_pending()

    assert not OrganizationPurgeHistory.objects.filter(
        organization_id=REPLAY_PENDING_ORGANIZATION_ID,
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_reader_ignores_the_restore_level_marker() -> None:
    from django.utils import timezone

    record = PurgeHistoryRecord(
        table_name=OrganizationPurgeHistory._meta.db_table,
        organization_id=uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=timezone.now(),
    )

    mark_organization_purge_replay_pending((record,))

    assert [row.organization_id for row in read_organization_purge_history()] == [
        record.organization_id
    ]
    assert OrganizationPurgeHistory.objects.filter(
        organization_id=REPLAY_PENDING_ORGANIZATION_ID,
        replay_pending=True,
    ).exists()

    clear_organization_purge_replay_pending()
