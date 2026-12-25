"""Rollback-pin writes for stored snapshots, under the catalog boundary."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import django.utils.timezone as _django_timezone

import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine._restore_boundary as _restore_boundary
import quickscale_core.dr_engine._state as _state
import quickscale_core.dr_engine.verification as _verification
import quickscale_core.dr_engine.persistence as _persistence
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked


def _refuse_enclosing_transaction(action: str) -> None:
    """Refuse pin writes that would commit after the boundary releases."""
    from quickscale_core.dr_engine._prune import _in_enclosing_transaction

    if _in_enclosing_transaction():
        raise BackupRestoreBlocked(
            f"Backup {action} refused because it would commit outside the "
            "catalog maintenance boundary inside an enclosing transaction; "
            "run pin/unpin in autocommit so the write commits before the "
            "boundary releases."
        )


def _build_snapshot_report(snapshot: Any, *, now: datetime) -> dict[str, Any]:
    """Build the pinned snapshot report through the report module, lazily.

    The lazy lookup keeps the report module the single patch/build site
    for ``build_backup_snapshot_report`` while avoiding an import cycle
    between the two modules.
    """
    from quickscale_core.dr_engine._report import build_backup_snapshot_report

    return build_backup_snapshot_report(snapshot, now=now)


def set_backup_snapshot_rollback_pin(
    snapshot_id: str,
    *,
    ttl_hours: int,
    reason: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Set or refresh a time-bounded rollback pin on one stored snapshot; callers must run in autocommit so the pin save commits inside the catalog boundary."""
    _refuse_enclosing_transaction("pin")
    with _lock.catalog_maintenance_lease():
        snapshot = _state.get_backup_snapshot(snapshot_id)
        if snapshot.status == "deleted":
            raise _primitives.BackupError(
                f"Backup snapshot '{snapshot.snapshot_id}' has already been deleted"
            )
        if snapshot.authoritative_dump is None:
            raise BackupRestoreBlocked(
                f"Backup snapshot '{snapshot.snapshot_id}' does not have an "
                "authoritative dump. The snapshot row is present in this "
                "catalog, so the saved-report route does not apply: if a "
                "restore already replaced the database, keep deployment "
                "blocked and follow the interrupted-restore runbook "
                "(with the orgs module: reconcile with `quickscale_orgs_reconcile_restore`; without it: keep deployment blocked and escalate to the rollback owner) to "
                "decide the manual next step before retrying; otherwise "
                "capture a fresh recovery point. A reconciliation retry "
                "instruction does not prove this catalog can admit the "
                "source; if the retry refuses the same way, stop and "
                "escalate instead of retrying again."
            )
        if _restore_boundary.artifact_storage_owner_is_foreign(
            snapshot.authoritative_dump
        ):
            raise BackupRestoreBlocked(
                f"Backup snapshot '{snapshot.snapshot_id}' is owned by another "
                "catalog; pin it from the owning catalog."
            )

        pinned_at = now or _django_timezone.now()
        fields = _verification._compute_rollback_pin_fields(
            ttl_hours=ttl_hours,
            reason=reason,
            now=pinned_at,
        )
        snapshot.rollback_pin_expires_at = fields["rollback_pin_expires_at"]
        snapshot.rollback_pin_reason = fields["rollback_pin_reason"]
        _persistence.save_snapshot(
            snapshot,
            update_fields=[
                "rollback_pin_expires_at",
                "rollback_pin_reason",
                "updated_at",
            ],
        )
        return _build_snapshot_report(snapshot, now=pinned_at)


def clear_backup_snapshot_rollback_pin(
    snapshot_id: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Clear any active rollback pin on one stored snapshot; callers must run in autocommit so the clear commits inside the catalog boundary."""
    _refuse_enclosing_transaction("unpin")
    with _lock.catalog_maintenance_lease():
        snapshot = _state.get_backup_snapshot(snapshot_id)
        if snapshot.status == "deleted":
            raise _primitives.BackupError(
                f"Backup snapshot '{snapshot.snapshot_id}' has already been deleted"
            )
        if _restore_boundary.artifact_storage_owner_is_foreign(
            getattr(snapshot, "authoritative_dump", None)
        ):
            raise BackupRestoreBlocked(
                f"Backup snapshot '{snapshot.snapshot_id}' is owned by another "
                "catalog; unpin it from the owning catalog."
            )

        cleared_at = now or _django_timezone.now()
        fields = _verification._build_clear_rollback_pin_fields()
        snapshot.rollback_pin_expires_at = fields["rollback_pin_expires_at"]
        snapshot.rollback_pin_reason = fields["rollback_pin_reason"]
        _persistence.save_snapshot(
            snapshot,
            update_fields=[
                "rollback_pin_expires_at",
                "rollback_pin_reason",
                "updated_at",
            ],
        )
        return _build_snapshot_report(snapshot, now=cleared_at)
