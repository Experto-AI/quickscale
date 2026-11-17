"""Read and re-apply the organization database purge history.

A completed purge writes one row per organization beside the append-only
journal.  The DR engine registers this module's reader and re-applier with the
core purge-history registry, so an in-place restore reads the target's recorded
purges before ``pg_restore`` and re-applies them afterwards inside the same
lifecycle lease.

The re-applier enforces a purge that already completed: it deletes the
restored organization with the same ownership plan the purge command uses, and
restores the history row (and the tombstone) if an archive overwrote them.  It
skips provider reconciliation and its guards because the original purge already
performed that work and the restored rows are pre-purge snapshots; repeating a
provider call or refusing on stale restored state would break the recovery.
"""

from __future__ import annotations

from collections.abc import Sequence
from io import StringIO

from django.db import connections
from django.db.migrations.recorder import MigrationRecorder

from quickscale_core.runtime import (
    PurgeAuthorityError,
    PurgeHistoryRecord,
)

from quickscale_modules_orgs.models import (
    Organization,
    OrganizationPurgeHistory,
    OrganizationTombstone,
)
from quickscale_modules_orgs._removal_types import RemovalBoundary
from quickscale_modules_orgs.removal import RemovalCoordinator


#: Every migration that creates or alters the purge-history table.  A
#: preserved table is reconciled against the archive's migration recorder by
#: these labels, so a migration added for the table must be added here.
_PURGE_HISTORY_MIGRATIONS: tuple[tuple[str, str], ...] = (
    ("quickscale_orgs", "0002_organizationpurgehistory"),
)


def prepare_organization_purge_history_restore() -> None:
    """Reconcile the preserved history table with the restored migration state.

    The table is excluded from every dump, so ``pg_restore`` preserves the live
    table while it restores the archive's older ``django_migrations`` rows.  An
    archive captured before the table's migration would make the forward
    migration try to create the existing table.  When the table is present, the
    migrations that own it are recorded as applied before that migration runs;
    the preserved rows stay untouched and the ordinary schema advancement only
    applies what the archive lacks.
    """
    table_name = OrganizationPurgeHistory._meta.db_table
    alias = OrganizationPurgeHistory.objects.db
    try:
        present_tables = connections[alias].introspection.table_names()
    except Exception as exc:
        raise PurgeAuthorityError(
            f"Could not inspect the restored database for {table_name}: {exc}"
        ) from exc
    if table_name not in present_tables:
        return
    try:
        for app_label, migration_name in _PURGE_HISTORY_MIGRATIONS:
            MigrationRecorder.Migration.objects.using(alias).get_or_create(
                app=app_label,
                name=migration_name,
            )
    except Exception as exc:
        raise PurgeAuthorityError(
            "Could not reconcile the preserved organization purge history "
            f"table {table_name} with the restored migration state: {exc}"
        ) from exc


def read_organization_purge_history() -> tuple[PurgeHistoryRecord, ...]:
    """Return every completed purge the database records, or refuse.

    A missing or unreadable table raises :class:`PurgeAuthorityError`, so a
    restore refuses before any destructive step instead of reading a partial
    history as a complete one.
    """
    table_name = OrganizationPurgeHistory._meta.db_table
    try:
        rows = tuple(
            OrganizationPurgeHistory.objects.values_list(
                "organization_id",
                "purge_id",
                "completed_at",
            )
        )
    except Exception as exc:
        raise PurgeAuthorityError(
            f"Could not read the organization database purge history: {exc}"
        ) from exc
    return tuple(
        PurgeHistoryRecord(
            table_name=table_name,
            organization_id=organization_id,
            purge_id=purge_id,
            completed_at=completed_at,
        )
        for organization_id, purge_id, completed_at in rows
    )


def reapply_organization_purges(records: Sequence[PurgeHistoryRecord]) -> None:
    """Put every recorded purge back in effect in the restored database.

    The caller holds the restore lifecycle lease, so no lease is taken here.
    A restored organization is deleted again with the purge command's
    ownership plan; an organization the archive already omits keeps its history
    row and tombstone.  Any failure propagates so the restore reports an
    incomplete re-application instead of a clean one.
    """
    from quickscale_modules_orgs.management.commands.quickscale_orgs_purge_organization import (
        Command,
    )

    command = Command(stdout=StringIO(), stderr=StringIO())
    command._force = True
    for record in records:
        if not Organization.objects.filter(pk=record.organization_id).exists():
            _restore_history_row(record)
            continue
        coordinator = RemovalCoordinator(RemovalBoundary.PURGE)
        command._execute_purge_transaction(
            record.organization_id,
            confirm=str(record.organization_id),
            replay_history=record,
        )
        command._delete_organization_media(
            record.organization_id,
            coordinator=coordinator,
        )
        command._invalidate_organization_caches(
            record.organization_id,
            coordinator=coordinator,
        )


def _restore_history_row(record: PurgeHistoryRecord) -> None:
    """Keep one recorded purge's history and tombstone after a restore.

    An archive that contains the history table would replace its rows with the
    capture-time ones, so the pre-restore row is written back.  The tombstone
    is created only when it is absent; an existing one keeps its original
    completion time.
    """
    OrganizationPurgeHistory.objects.update_or_create(
        organization_id=record.organization_id,
        defaults={
            "purge_id": record.purge_id,
            "completed_at": record.completed_at,
        },
    )
    OrganizationTombstone.objects.get_or_create(
        organization_id=record.organization_id,
    )
