"""Pre-destructive restore guards: catalog state and lease-target proof.

These checks run before any archive access or destructive step in the
guarded restore pipeline.  They are split out of ``_restore`` so the
pipeline itself stays within the quality gate's size and complexity
ceilings without weakening any proof.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

import quickscale_core.dr_engine._catalog_boundary as _catalog_boundary
import quickscale_core.dr_engine._connection as _connection
import quickscale_core.dr_engine._cross_database as _cross_database
import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine._metadata as _metadata
import quickscale_core.dr_engine._purge_barrier as _purge_barrier
import quickscale_core.dr_engine._purge_replay as _purge_replay
import quickscale_core.dr_engine.persistence as _persistence
from quickscale_core.dr_engine._recovery_compatibility import ResolvedRestoreSource
from quickscale_core.dr_engine._restore_preflight import (
    _artifact_capture_recovery_point,
)
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked


def _resolve_restore_snapshot_and_recovery_point(
    restore_source: ResolvedRestoreSource,
    recovery_point: datetime | None,
) -> tuple[Any, datetime | None]:
    """Return the linked snapshot and the restore's recovery point."""
    from quickscale_core.dr_engine.persistence import PersistedBackupArtifact

    restore_snapshot: Any = None
    if restore_source.artifact is not None:
        restore_snapshot = _persistence.get_authoritative_snapshot_for_artifact(
            cast("PersistedBackupArtifact", restore_source.artifact)
        )

    resolved_recovery_point = recovery_point
    if resolved_recovery_point is None:
        resolved_recovery_point = _purge_barrier._recovery_point_or_none(
            getattr(restore_snapshot, "created_at", None)
        )
    if resolved_recovery_point is None and restore_source.artifact is not None:
        resolved_recovery_point = _artifact_capture_recovery_point(
            restore_source.artifact
        )
    return restore_snapshot, resolved_recovery_point


def _capture_catalog_state_before_replace(
    *,
    dry_run: bool,
    lease: _lock._PostgreSQLLease | _lock._FileLifecycleLease | None,
    resolved_recovery_point: datetime | None,
) -> dict[str, tuple[datetime, str] | None]:
    """Refuse a rewound pending tombstone and capture rollback pins.

    The archive replaces the whole catalog with capture-time rows.
    A tombstone committed after this recovery point whose storage
    cleanup is still pending exists only in the current catalog, so
    replacing it would silently un-retire a partially deleted
    point.  Refuse before any archive access until a prune retry
    finishes that cleanup (a completed tombstone no longer blocks).
    Pins set after the recovery point are instead captured here
    and reapplied after the restore, so no pin is rewound either.
    """
    captured_pins: dict[str, tuple[datetime, str] | None] = {}
    if not dry_run and lease is not None:
        pending_lookup = getattr(_persistence, "has_pending_tombstone", None)
        if pending_lookup is not None and pending_lookup(since=resolved_recovery_point):
            raise BackupRestoreBlocked(
                "Restore blocked because the current backup catalog records "
                "a point whose deletion tombstone committed after this "
                "recovery point but whose storage cleanup is still pending, "
                "and restoring this archive would rewind that retirement. "
                "Finish the interrupted prune cleanup with a prune retry "
                "(or restore into a replacement target with no such pending "
                "state), then rerun the restore; see the backup catalog "
                "maintenance boundary in the railway-operations runbook."
            )
        capture_lookup = getattr(_persistence, "capture_rollback_pins", None)
        if capture_lookup is not None:
            captured_pins = capture_lookup()
    return captured_pins


def _require_lease_target_proof(
    *,
    lease: _lock._PostgreSQLLease | _lock._FileLifecycleLease | None,
    dry_run: bool,
    backup_connection: _connection.ResolvedBackupConnection,
    default_connection_settings: Any,
) -> None:
    """Prove the restore target reaches the database holding the lease.

    The replay marker and finalization run on the held catalog
    lease's session, while pg_restore runs on the privileged
    connection.  Prove that endpoint reaches the physical database
    holding the lease before any destructive step: only a fully
    explicit same catalog identity passes directly (blank fields
    can resolve through inherited libpq defaults to another
    endpoint, and host socket paths are case-sensitive), and
    anything else must prove the held lock on its own server
    through the alias probe.
    """
    if not dry_run and isinstance(lease, _lock._PostgreSQLLease):
        target_identity = _metadata._source_database_identity(
            backup_connection.settings
        )
        catalog_identity = _metadata._source_database_identity(
            default_connection_settings
        )
        same_explicit_catalog = (
            _cross_database._same_database(catalog_identity, target_identity)
            and _catalog_boundary.has_explicit_endpoint_identity(
                default_connection_settings
            )
            and _catalog_boundary.has_explicit_endpoint_identity(
                backup_connection.settings
            )
            and str(default_connection_settings.get("HOST") or "").strip()
            == str(backup_connection.settings.get("HOST") or "").strip()
        )
        if not same_explicit_catalog and (
            not _catalog_boundary._lease_reaches_same_catalog(
                lease, backup_connection.settings
            )
        ):
            raise BackupRestoreBlocked(
                "Restore blocked because the resolved restore target does not "
                "reach the physical database holding the catalog maintenance "
                "lease; point the privileged restore connection at the catalog "
                "database (a documented proxy alias to the same server is "
                "allowed)."
            )


def _merge_second_purge_decision(
    *,
    purge_history: tuple[Any, ...],
    allow_forward: bool,
    post_restore: Any,
    cross_database_history: Any,
    resolved_recovery_point: datetime | None,
) -> tuple[Any, ...]:
    """Re-read the purge barrier inside the lease and merge its history.

    A purge that completed after the first preflight must not be
    overwritten by this restore's recovery point.  The second read
    also carries any history the first read did not see into the
    re-application below.
    """
    second_decision = _purge_barrier._require_restore_purge_barrier(
        recovery_point=resolved_recovery_point,
        operation="Restore",
        replay_allowed=True,
        external_history=cross_database_history.refresh(),
    )
    merged_history = _purge_replay.merge_purge_history(
        purge_history,
        second_decision.replay_history,
    )
    if allow_forward and merged_history and post_restore is None:
        # A purge that completed after the first read must not reach
        # replay against the recovery point's older schema either.
        raise BackupRestoreBlocked(
            "A forward database restore must advance the restored "
            "schema before it re-applies the target's recorded "
            "purges; pass the forward migration step as "
            "*post_restore*."
        )
    return merged_history
