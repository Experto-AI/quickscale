"""Django-backed restore source resolution and source gate wrappers.

These wrappers resolve the restore source and prove it before the
guarded pipeline in ``_restore`` copies or executes anything.  They are
split out of ``_restore`` so the pipeline itself stays within the
quality gate's size and complexity ceilings without weakening any
proof.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import django
import django.conf as _conf

from quickscale_core.dr_engine._primitives import BackupPolicySnapshot
from quickscale_core.dr_engine._recovery_compatibility import (
    ArtifactLike,
    RemoteMaterializer,
    ResolvedRestoreSource,
    RestoreSourceResolutionMode,
)
from quickscale_core.dr_engine.recovery import (
    BackupRestoreBlocked,
    _get_restore_compatibility_issues as _core_get_restore_compatibility_issues,
    _get_restore_source_validation_issues as _core_get_restore_source_validation_issues,
    _require_restore_source_confirmation as _core_require_restore_source_confirmation,
    _resolve_restore_source as _core_resolve_restore_source,
    _restore_execution_allowed as _core_restore_execution_allowed,
)

import quickscale_core.dr_engine._metadata as _metadata
import quickscale_core.dr_engine._policy as _policy
import quickscale_core.dr_engine._remote as _remote
import quickscale_core.dr_engine._state as _state


def _get_restore_compatibility_issues(artifact: Any) -> list[str]:
    """Return restore guardrail issues — delegates to the core implementation."""
    current_engine = str(
        django.db.connections["default"].settings_dict.get("ENGINE") or ""
    ).strip()
    return _core_get_restore_compatibility_issues(
        artifact,
        current_engine,
        installed_migration_hashes=_metadata._collect_module_migration_hashes(),
    )


@contextmanager
def _resolve_restore_source(
    *,
    artifact: Any = None,
    file_path: str | Path | None = None,
    snapshot_id: str | None = None,
    resolution_mode: RestoreSourceResolutionMode = RestoreSourceResolutionMode.REMOTE_FALLBACK,
    policy: BackupPolicySnapshot | None = None,
    remote_materializer: RemoteMaterializer | None = None,
) -> Iterator[ResolvedRestoreSource]:
    """Resolve one restore source — Django-backed wrapper around core."""
    resolved_policy: BackupPolicySnapshot | None = policy

    def _policy_resolver(art: ArtifactLike) -> Any:
        nonlocal resolved_policy
        resolved_policy = _state._resolve_artifact_remote_policy(
            cast("Any", art),
            resolved_policy or _policy._load_active_policy_snapshot(),
        )
        return resolved_policy

    with _core_resolve_restore_source(
        artifact=artifact,
        file_path=file_path,
        snapshot_id=snapshot_id,
        resolution_mode=resolution_mode,
        remote_materializer=remote_materializer
        or _remote._materialize_private_remote_key,
        snapshot_resolver=_resolve_authoritative_snapshot_dump,
        policy_resolver=_policy_resolver,
    ) as restore_source:
        yield restore_source


class _SnapshotDumpNotLinkedError(BackupRestoreBlocked):
    """A present, non-deleted snapshot has no authoritative dump linked yet.

    A capture interrupted after its pending snapshot row was written, or a
    restore interrupted after the database was replaced but before artifact
    metadata was re-recorded, leaves exactly this state.  It is distinct
    from a deletion tombstone: catalog admission refuses it before any
    engine invocation, while a tombstoned snapshot keeps refusing in
    every mode.  Only a snapshot genuinely absent from the target
    catalog takes the explicit saved-report route.
    """


def _resolve_authoritative_snapshot_dump(snapshot_id: str) -> Any:
    """Resolve a snapshot id to its authoritative database dump artifact."""
    snapshot = _state.get_backup_snapshot(snapshot_id)
    if snapshot.status == "deleted":
        raise BackupRestoreBlocked(
            f"Restore blocked because snapshot '{snapshot.snapshot_id}' has been deleted or pruned."
        )

    artifact = snapshot.authoritative_dump
    if artifact is None:
        raise _SnapshotDumpNotLinkedError(
            "Restore blocked because the requested snapshot does not have an "
            "authoritative database dump artifact. The snapshot row is "
            "present in this catalog, so the saved-report route does not "
            "apply: if a restore already replaced the database, keep "
            "deployment blocked and follow the interrupted-restore runbook "
            "(with the orgs module: reconcile with `quickscale_orgs_reconcile_restore`; without it: keep deployment blocked and escalate to the rollback owner) to decide "
            "the manual next step before retrying; otherwise capture a "
            "fresh recovery point. A reconciliation retry instruction "
            "does not prove this catalog can admit the source; if the "
            "retry refuses the same way, stop and escalate instead of "
            "retrying again."
        )

    return artifact


def _ensure_postgresql_18_restore_runtime(current_engine: str) -> None:
    """Require the current restore runtime — delegates to core + Django-backed checker."""
    from quickscale_core.dr_engine.recovery import (
        _ensure_postgresql_18_restore_runtime as _core_ensure_runtime,
    )

    _core_ensure_runtime(
        current_engine,
        require_contract=_metadata._require_postgresql_18_contract,
    )


def _restore_execution_allowed(*, allow_restore: bool = False) -> bool:
    """Return whether destructive restore execution is permitted (Django-backed).

    *allow_restore* is the owning module's destructive-restore decision for
    this request; the engine itself never reads that module's environment.
    """
    return _core_restore_execution_allowed(
        is_debug=_conf.settings.DEBUG, allow_restore=allow_restore
    )


def _validated_restore_source(
    restore_source: ResolvedRestoreSource,
    confirmation: str,
) -> None:
    """Reject an unconfirmed or invalid source before the archive copy."""
    _core_require_restore_source_confirmation(restore_source, confirmation)
    source_issues = _core_get_restore_source_validation_issues(restore_source)
    if source_issues:
        raise BackupRestoreBlocked(
            "Restore blocked because backup validation failed: "
            + "; ".join(source_issues)
        )
