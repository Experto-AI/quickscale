"""Artifact deletion, expiry pruning, and download path safety."""

from __future__ import annotations


from collections.abc import Callable, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path
from quickscale_core.dr_engine._types import _RemoteDeleter
from quickscale_core.dr_engine._primitives import BackupPolicySnapshot
from typing import Any
import os


import quickscale_core.dr_engine._state as _state
import quickscale_core.dr_engine.persistence as _persistence
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine._policy as _policy
import quickscale_core.dr_engine._remote as _remote
import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine._restore_boundary as _restore_boundary
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
import django.utils.timezone as _django_timezone
import quickscale_core.dr_engine._paths as _paths


def _in_enclosing_transaction() -> bool:
    """Return whether the default connection cannot commit independently."""
    try:
        from django.db import connections

        connection = connections["default"]
        return bool(connection.in_atomic_block) or not connection.get_autocommit()
    except Exception:
        return False


def delete_artifact_files(
    artifact: Any,
    *,
    policy: BackupPolicySnapshot | None = None,
    remote_deleter: _RemoteDeleter | None = None,
) -> None:
    """Delete local and remote artifact files under the catalog boundary.

    The storage-owner boundary is held before any tombstone is written, so
    a busy owner refusal leaves rows and storage unchanged.  An unlinked
    artifact is tombstoned with the durable ``storage_cleanup_pending``
    marker before any storage is removed (the marker clears only after
    deletion succeeds), so an interruption cannot leave a live-looking row
    whose bytes are gone.  A linked artifact's snapshot tombstone is
    recorded first inside the under-lease helper.  Storage deletion
    refuses inside a caller-owned transaction because storage removal
    cannot roll back with the caller's transaction; callers defer
    deletion to ``transaction.on_commit`` (the admin delete hooks) or
    run outside a transaction so the tombstone commits first.
    """
    with _lock.catalog_maintenance_lease():
        refresh = getattr(artifact, "refresh_from_db", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:  # noqa: S110 - stale in-memory copy keeps prior state
                pass
        snapshot = _state._get_authoritative_snapshot_for_artifact(artifact)
        if _in_enclosing_transaction():
            raise BackupRestoreBlocked(
                "Backup deletion refused because it would remove storage "
                "inside an enclosing transaction; run deletion outside a "
                "transaction so its tombstone commits before storage removal."
            )
        if _restore_boundary.artifact_storage_owner_is_foreign(artifact):
            raise BackupRestoreBlocked(
                "Backup deletion refused because the artifact's storage "
                "is owned by another catalog; delete it from the "
                "owning catalog."
            )
        with _restore_boundary.storage_owner_boundary_lease(artifact):
            if snapshot is None:
                base_metadata = (
                    dict(artifact.metadata_json)
                    if isinstance(getattr(artifact, "metadata_json", None), dict)
                    else {}
                )
                base_metadata.pop("storage_cleanup_pending", None)
                artifact.metadata_json = {
                    **base_metadata,
                    "storage_cleanup_pending": True,
                }
                artifact.status = "deleted"
                artifact.deleted_at = datetime.now(timezone.utc)
                _persistence.save_artifact(
                    artifact,
                    update_fields=[
                        "status",
                        "deleted_at",
                        "metadata_json",
                        "updated_at",
                    ],
                )
                _delete_artifact_files_under_lease(
                    artifact,
                    policy=policy,
                    remote_deleter=remote_deleter,
                )
                artifact.metadata_json = base_metadata
                _persistence.save_artifact(
                    artifact,
                    update_fields=["metadata_json", "updated_at"],
                )
                return
            _delete_artifact_files_under_lease(
                artifact,
                policy=policy,
                remote_deleter=remote_deleter,
            )
            if getattr(artifact, "deleted_at", None) is None:
                artifact.status = "deleted"
                artifact.deleted_at = datetime.now(timezone.utc)
                _persistence.save_artifact(
                    artifact, update_fields=["status", "deleted_at", "updated_at"]
                )


def _descriptors_have_storage(value: Any) -> bool:
    """Return whether one descriptor value still names any stored bytes.

    Empty containers and blank strings name nothing: a capture that
    failed before linking a dump records empty sidecar descriptors for
    storage it already removed, which must not count as backing storage.
    A tombstone-marked descriptor keeps its keys, so a deletion retry
    still counts it.
    """
    if isinstance(value, Mapping):
        return any(_descriptors_have_storage(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_descriptors_have_storage(item) for item in value)
    if isinstance(value, str):
        return bool(value.strip())
    return value is not None


def _local_path_still_exists(path_text: Any) -> bool:
    """Return whether one recorded local path is proven present on disk.

    Only a proven absence (``FileNotFoundError`` inside the strict
    check) counts as gone; an inaccessible path raises instead of
    masquerading as missing storage, so cleanup refuses before any
    tombstone while its bytes may still exist.
    """
    text = str(path_text or "").strip()
    return bool(text) and _remote._path_exists(Path(text))


def _snapshot_has_backing_storage(snapshot: Any) -> bool:
    """Return whether one snapshot descriptor still points at storage.

    A recorded local root counts only while the directory exists: a
    failed local capture removes its staging tree, leaving a
    metadata-only row that must not veto every later prune.  A recorded
    remote root or descriptor key still counts, because its absence
    cannot be proved locally — except a reserved private-remote prefix
    left by a preparation-stage failure with no descriptor, artifact or
    local bytes behind it, which is metadata-only like a removed local
    root (its absence is proved by the recorded preparation stage).
    """
    descriptors = getattr(snapshot, "child_descriptors_json", None)
    artifact = getattr(snapshot, "authoritative_dump", None)
    artifact_storage = artifact is not None and bool(
        _local_path_still_exists(getattr(artifact, "local_path", ""))
        or str(getattr(artifact, "remote_key", "") or "").strip()
    )
    # One usable-root rule for classification and deletion: the working
    # directory, its parents and the filesystem root (``"."``, ``".."``,
    # ``"/"``) are never snapshot storage, matching the deleter.
    local_storage = _remote._snapshot_root(snapshot) is not None and bool(
        _local_path_still_exists(getattr(snapshot, "local_root_path", ""))
    )
    descriptor_storage = _descriptors_have_storage(descriptors)
    # A reserved private-remote prefix alone proves nothing was uploaded:
    # preparation assigns it before the dump exists, and a preparation
    # failure (its recorded stage, staging tree removed) with no
    # descriptor, artifact or local bytes behind it is metadata-only
    # like a removed local root.  Any later failure stage keeps the
    # prefix counted as storage.
    # ``deleted`` counts too: the delete path tombstones the row before
    # classification, and a preparation-failed retry stays metadata-only.
    preparation_failed = str(getattr(snapshot, "status", "") or "") in {
        "failed",
        "deleted",
    } and str(getattr(snapshot, "failure_note", "") or "").startswith(
        "snapshot preparation failed"
    )
    remote_storage = bool(
        str(getattr(snapshot, "remote_root_key", "") or "").strip()
    ) and not (
        preparation_failed
        and not descriptor_storage
        and not artifact_storage
        and not local_storage
    )
    return bool(
        local_storage or remote_storage or descriptor_storage or artifact_storage
    )


@contextmanager
def _snapshot_storage_owner_boundary(
    snapshot: Any,
    owner_artifact: Any = None,
) -> Any:
    """Hold storage-owner proof, refusing an unlinked snapshot with storage."""
    resolved_owner = (
        owner_artifact
        if owner_artifact is not None
        else getattr(snapshot, "authoritative_dump", None)
    )
    if resolved_owner is None and _snapshot_has_backing_storage(snapshot):
        raise BackupRestoreBlocked(
            "Backup maintenance refused because snapshot "
            f"'{getattr(snapshot, 'snapshot_id', '')}' has backing storage but no "
            "linked authoritative artifact to prove catalog ownership; relink it "
            "or remove it after verifying ownership."
        )
    with _restore_boundary.storage_owner_boundary_lease(resolved_owner):
        yield


def _delete_snapshot_storage_under_lease(
    snapshot: Any,
    *,
    owner_artifact: Any = None,
    policy: BackupPolicySnapshot,
    remote_deleter: _RemoteDeleter | None = None,
) -> None:
    """Delete snapshot storage while the owning catalog boundary is held."""
    if not _snapshot_has_backing_storage(snapshot):
        return
    with _snapshot_storage_owner_boundary(snapshot, owner_artifact):
        _remote._delete_snapshot_storage(
            snapshot,
            policy=policy,
            remote_deleter=remote_deleter,
        )


def _delete_artifact_files_under_lease(
    artifact: Any,
    *,
    policy: BackupPolicySnapshot | None = None,
    remote_deleter: _RemoteDeleter | None = None,
) -> None:
    """Delete artifact files while the caller holds the catalog boundary."""
    resolved_policy = policy or _policy._load_active_policy_snapshot()
    snapshot = _state._get_authoritative_snapshot_for_artifact(artifact)
    if snapshot is not None:
        snapshot.status = "deleted"
        snapshot.child_descriptors_json = _state._mark_snapshot_descriptors_deleted(
            snapshot.child_descriptors_json
            if isinstance(snapshot.child_descriptors_json, dict)
            else {}
        )
        _persistence.save_snapshot(
            snapshot, update_fields=["status", "child_descriptors_json", "updated_at"]
        )
        _delete_snapshot_storage_under_lease(
            snapshot,
            owner_artifact=snapshot.authoritative_dump or artifact,
            policy=resolved_policy,
            remote_deleter=remote_deleter,
        )
        return

    with _restore_boundary.storage_owner_boundary_lease(artifact):
        local_path = Path(artifact.local_path) if artifact.local_path else None
        if local_path and _remote._path_exists(local_path):
            local_path.unlink()

        if artifact.remote_key:
            deleter = remote_deleter or _remote._delete_private_remote_key
            deleter(
                artifact.remote_key,
                _state._resolve_artifact_remote_policy(artifact, resolved_policy),
            )


def _retained_ids_from_newest_points(
    newest_snapshot: Any,
    newest_artifact: Any,
) -> tuple[set[int], set[int]]:
    """Assemble retained ids from the two newest surviving points."""
    retained_snapshot_ids: set[int] = set()
    retained_artifact_ids: set[int] = set()

    if (
        newest_snapshot is not None
        and str(getattr(newest_snapshot, "status", "")) != "deleted"
    ):
        retained_snapshot_ids.add(newest_snapshot.pk)
        if newest_snapshot.authoritative_dump_id is not None:
            retained_artifact_ids.add(newest_snapshot.authoritative_dump_id)

    if newest_artifact is not None:
        linked_snapshot = _state._get_authoritative_snapshot_for_artifact(
            newest_artifact
        )
        # A live artifact linked to a deleted snapshot is a split pair
        # excluded from retention (storage cleanup may still be pending):
        # neither row is a recovery point, so neither is retained and the
        # retry can complete cleanup and tombstone the artifact instead of
        # shielding it over a surviving older point.
        if (
            linked_snapshot is None
            or str(getattr(linked_snapshot, "status", "")) != "deleted"
        ):
            retained_artifact_ids.add(newest_artifact.pk)
            if linked_snapshot is not None:
                retained_snapshot_ids.add(linked_snapshot.pk)

    return retained_snapshot_ids, retained_artifact_ids


def _get_retained_recovery_point_ids() -> tuple[set[int], set[int]]:
    """Return the recovery points that prune must keep.

    Retention may shrink a catalog, but it must never erase its last complete
    recovery point or its newest live artifact: the newest ready snapshot and
    the newest live artifact survive every prune, along with their files and
    each other's rows.  A newer failed capture therefore cannot displace an
    older complete snapshot.
    """
    newest_snapshot = _persistence.get_newest_live_snapshot(
        lambda snapshot: _restore_boundary.artifact_storage_owner_is_foreign(
            getattr(snapshot, "authoritative_dump", None)
        )
    )
    newest_artifact = _persistence.get_newest_live_artifact(
        _restore_boundary.artifact_storage_owner_is_foreign
    )
    return _retained_ids_from_newest_points(newest_snapshot, newest_artifact)


@dataclass(frozen=True)
class _ClassifierRetainedRecoveryPoints:
    """Read-only retained-id replay using the completeness classifier."""

    snapshot_ids: frozenset[int]
    artifact_ids: frozenset[int]
    complete_snapshot_id: int | None


def _get_retained_recovery_point_ids_by_classifier(
    remote_reader: Callable[[str], Any] | None = None,
) -> _ClassifierRetainedRecoveryPoints:
    """Replay both retention slots with a classifier-selected complete snapshot.

    Slot one is the newest snapshot the completeness classifier proves
    complete, selected newest-first independently of the dump tiers the
    catalog selector applies; slot two is the artifact chosen by the
    unchanged tiered live-artifact selector, so a newer snapshot proven
    incomplete cannot displace the older complete point in slot one.
    This writes nothing and ``prune_expired_backups`` does not consume
    it yet.
    """
    from quickscale_core.dr_engine import _completeness as _completeness_module

    newest_snapshot = None
    for snapshot in reversed(list(_persistence.iter_retained_snapshots())):
        if _restore_boundary.artifact_storage_owner_is_foreign(
            getattr(snapshot, "authoritative_dump", None)
        ):
            continue
        if (
            _completeness_module.classify_snapshot_completeness(
                snapshot, remote_reader=remote_reader
            ).status
            == "complete"
        ):
            newest_snapshot = snapshot
            break
    try:
        newest_artifact = _persistence.get_newest_live_artifact(
            _restore_boundary.artifact_storage_owner_is_foreign
        )
    except OSError as exc:
        # The unchanged live-artifact selector propagates storage inspection
        # failures instead of treating unreadable storage as absent.  The
        # replay refuses explicitly rather than returning a partial result
        # that looks like an empty retention set.
        raise BackupRestoreBlocked(
            "Retention replay refused because live-artifact selection "
            f"could not inspect backing storage ({type(exc).__name__}); "
            "restore storage access and retry the replay."
        ) from exc
    snapshot_ids, artifact_ids = _retained_ids_from_newest_points(
        newest_snapshot, newest_artifact
    )
    complete_snapshot_id = (
        newest_snapshot.pk
        if newest_snapshot is not None
        and str(getattr(newest_snapshot, "status", "")) != "deleted"
        else None
    )
    return _ClassifierRetainedRecoveryPoints(
        snapshot_ids=frozenset(snapshot_ids),
        artifact_ids=frozenset(artifact_ids),
        complete_snapshot_id=complete_snapshot_id,
    )


def _is_retained_snapshot(snapshot: Any, retained_snapshot_ids: set[int]) -> bool:
    """Return whether one snapshot is the retained recovery point."""
    return snapshot.pk in retained_snapshot_ids


def _is_retained_artifact(artifact: Any, retained_artifact_ids: set[int]) -> bool:
    """Return whether one artifact is the retained recovery point."""
    return artifact.pk in retained_artifact_ids


def _is_actively_restoring_snapshot(snapshot: Any) -> bool:
    """Return whether a snapshot's authoritative dump is under restore claim."""
    artifact = getattr(snapshot, "authoritative_dump", None)
    return artifact is not None and str(getattr(artifact, "status", "")) == "restoring"


def _is_actively_restoring_artifact(artifact: Any) -> bool:
    """Return whether an unlinked artifact is under an active restore claim."""
    return str(getattr(artifact, "status", "")) == "restoring"


def _eligible_expired_snapshots(
    cutoff: datetime,
    prune_started_at: datetime,
) -> list[Any]:
    """Return every expired snapshot eligible for this prune pass.

    A snapshot already recorded deleted is admitted cleanup, not a new
    retention decision: its pin or restore-claim state must not suppress
    the retry that completes an already-committed deletion (the pin can
    no longer be cleared once the snapshot is deleted). Retention is
    computed and applied by the caller after this read, so a status
    transition between the two reads can only exclude a point from this
    pass, never newly admit one.
    """
    return [
        snapshot
        for snapshot in _persistence.iter_expired_snapshots(cutoff)
        if not _restore_boundary.artifact_storage_owner_is_foreign(
            getattr(snapshot, "authoritative_dump", None)
        )
        and (
            str(getattr(snapshot, "status", "")) == "deleted"
            or (
                not snapshot.has_active_rollback_pin(now=prune_started_at)
                and not _is_actively_restoring_snapshot(snapshot)
            )
        )
    ]


def _eligible_expired_artifacts(
    cutoff: datetime,
) -> list[Any]:
    """Return every expired unlinked artifact eligible for this prune pass.

    An artifact under an active restore claim stays protected until its
    child finishes or the claim is rolled back; an already-tombstoned
    artifact stays eligible so its admitted cleanup can complete.
    Retention is computed and applied by the caller after this read, so
    a claim-compensation transition between the two reads can only
    exclude a point from this pass, never newly admit one.
    """
    return [
        artifact
        for artifact in _persistence.iter_expired_unlinked_artifacts(cutoff)
        if not _restore_boundary.artifact_storage_owner_is_foreign(artifact)
        and (
            str(getattr(artifact, "status", "")) == "deleted"
            or not _is_actively_restoring_artifact(artifact)
        )
    ]


@contextmanager
def _held_storage_owner_boundaries(
    expired_snapshots: list[Any],
    expired_artifacts: list[Any],
) -> Any:
    """Preflight and hold every candidate storage owner before any delete."""
    with ExitStack() as owner_boundaries:
        for snapshot in expired_snapshots:
            owner_boundaries.enter_context(_snapshot_storage_owner_boundary(snapshot))
        for artifact in expired_artifacts:
            owner_boundaries.enter_context(
                _restore_boundary.storage_owner_boundary_lease(artifact)
            )
        yield


def _delete_expired_snapshot(
    snapshot: Any,
    *,
    policy: BackupPolicySnapshot,
    remote_deleter: _RemoteDeleter | None,
    deleted_at: datetime,
    retained_artifact_ids: set[int],
) -> None:
    """Delete one expired snapshot's storage and catalog state.

    The snapshot tombstone is recorded before any irreversible storage
    deletion, so an interruption at any later step leaves a split pair
    (deleted snapshot, live artifact) that retention already excludes and
    that a retry reconciles by completing storage deletion and then the
    artifact tombstone.  Descriptor remote keys survive the tombstone, so a
    retry after a partial remote deletion still deletes every key.
    """
    snapshot.status = "deleted"
    snapshot.child_descriptors_json = _state._mark_snapshot_descriptors_deleted(
        snapshot.child_descriptors_json
        if isinstance(snapshot.child_descriptors_json, dict)
        else {}
    )
    _persistence.save_snapshot(
        snapshot,
        update_fields=["status", "child_descriptors_json", "updated_at"],
    )
    _delete_snapshot_storage_under_lease(
        snapshot,
        policy=policy,
        remote_deleter=remote_deleter,
    )
    artifact = snapshot.authoritative_dump
    if (
        artifact is not None
        and artifact.deleted_at is None
        and not _is_retained_artifact(artifact, retained_artifact_ids)
    ):
        artifact.status = "deleted"
        artifact.deleted_at = deleted_at
        _persistence.save_artifact(
            artifact, update_fields=["status", "deleted_at", "updated_at"]
        )


def _delete_expired_artifact(
    artifact: Any,
    *,
    policy: BackupPolicySnapshot,
    remote_deleter: _RemoteDeleter | None,
    deleted_at: datetime,
) -> None:
    """Delete one expired unlinked artifact's storage and catalog state.

    The artifact tombstone is recorded before storage deletion, together
    with a durable ``storage_cleanup_pending`` marker, so an interrupted
    pass cannot leave a live-looking row whose bytes are gone winning
    retention over a surviving older point.  The marker is cleared only
    after storage deletion succeeds; until then a retry yields the
    tombstoned artifact again and completes the (idempotent) deletion,
    including a remote object whose first delete failed.
    """
    base_metadata = (
        dict(artifact.metadata_json) if isinstance(artifact.metadata_json, dict) else {}
    )
    base_metadata.pop("storage_cleanup_pending", None)
    pending_metadata = {**base_metadata, "storage_cleanup_pending": True}
    artifact.metadata_json = pending_metadata
    artifact.status = "deleted"
    artifact.deleted_at = deleted_at
    _persistence.save_artifact(
        artifact,
        update_fields=["status", "deleted_at", "metadata_json", "updated_at"],
    )
    _delete_artifact_files_under_lease(
        artifact,
        policy=policy,
        remote_deleter=remote_deleter,
    )
    artifact.metadata_json = base_metadata
    _persistence.save_artifact(
        artifact,
        update_fields=["metadata_json", "updated_at"],
    )


def prune_expired_backups(
    *,
    policy: BackupPolicySnapshot | None = None,
    now: datetime | None = None,
    remote_deleter: _RemoteDeleter | None = None,
    dry_run: bool = False,
) -> int:
    """Delete expired backup files and mark their metadata records as deleted.

    With ``dry_run=True``, report how many records would be deleted and write
    nothing.  The newest complete snapshot and the newest live artifact are
    never deleted, so retention cannot erase the last recovery point.  Both
    modes hold the catalog-maintenance boundary from before the eligibility
    reads through every deletion and catalog status write.
    """
    if not dry_run and _in_enclosing_transaction():
        raise BackupRestoreBlocked(
            "Prune refused because it must run outside an enclosing "
            "transaction so its tombstones commit before storage deletion."
        )
    with _lock.catalog_maintenance_lease():
        resolved_policy = policy or _policy._load_active_policy_snapshot(
            ensure_default=not dry_run
        )
        prune_started_at = now or datetime.now(timezone.utc)
        cutoff = prune_started_at - timedelta(days=resolved_policy.retention_days)
        # Read deletion candidates before retention: a point excluded here
        # (for example still restoring) stays excluded from this pass even
        # if claim compensation changes its status afterward, and a point
        # retained below is filtered out of the already-read candidates.
        expired_snapshots = _eligible_expired_snapshots(
            cutoff,
            prune_started_at,
        )
        expired_artifacts = _eligible_expired_artifacts(
            cutoff,
        )
        retained_snapshot_ids, retained_artifact_ids = (
            _get_retained_recovery_point_ids()
        )
        expired_snapshots = [
            snapshot
            for snapshot in expired_snapshots
            if not _is_retained_snapshot(snapshot, retained_snapshot_ids)
        ]
        expired_artifacts = [
            artifact
            for artifact in expired_artifacts
            if not _is_retained_artifact(artifact, retained_artifact_ids)
        ]
        if dry_run:
            # Dry-run parity: run the same deterministic ownership
            # preflight the real prune holds before deleting, without
            # writes, so a candidate that will refuse is never counted.
            with _held_storage_owner_boundaries(expired_snapshots, expired_artifacts):
                return len(expired_snapshots) + len(expired_artifacts)

        deleted_at = _django_timezone.now()
        with _held_storage_owner_boundaries(expired_snapshots, expired_artifacts):
            for snapshot in expired_snapshots:
                _delete_expired_snapshot(
                    snapshot,
                    policy=resolved_policy,
                    remote_deleter=remote_deleter,
                    deleted_at=deleted_at,
                    retained_artifact_ids=retained_artifact_ids,
                )
            for artifact in expired_artifacts:
                _delete_expired_artifact(
                    artifact,
                    policy=resolved_policy,
                    remote_deleter=remote_deleter,
                    deleted_at=deleted_at,
                )
        return len(expired_snapshots) + len(expired_artifacts)


def _is_path_within_root(candidate_path: Path, root_path: Path) -> bool:
    """Return whether one absolute path stays inside one absolute root."""
    try:
        candidate_path.relative_to(root_path)
    except ValueError:
        return False
    return True


def _path_uses_symlink_within_root(candidate_path: Path, root_path: Path) -> bool:
    """Return whether one candidate path traverses any symlink below a root."""
    if not _is_path_within_root(candidate_path, root_path):
        return False

    current = root_path
    for part in candidate_path.relative_to(root_path).parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _get_authoritative_local_backup_roots(
    artifact: Any,
    policy: BackupPolicySnapshot,
) -> tuple[Path, ...]:
    """Return the local roots that may legitimately contain an artifact download."""
    roots = [
        Path(os.path.abspath(os.fspath(_paths.get_local_backup_directory(policy))))
    ]
    snapshot = _state._get_authoritative_snapshot_for_artifact(artifact)
    if snapshot is not None:
        roots.append(Path(os.path.abspath(snapshot.local_root_path)))

    unique_roots: list[Path] = []
    for root in roots:
        if root not in unique_roots:
            unique_roots.append(root)
    return tuple(unique_roots)


def download_backup_path(
    artifact: Any,
    *,
    policy: BackupPolicySnapshot | None = None,
) -> Path:
    """Return the local operator download path for an artifact."""
    if not artifact.local_path:
        raise _primitives.BackupError(
            "This artifact does not have a local download path."
        )

    candidate_path = Path(artifact.local_path).expanduser()
    absolute_candidate = Path(os.path.abspath(os.fspath(candidate_path)))
    if not absolute_candidate.exists():
        raise _primitives.BackupError(f"Backup file not found: {absolute_candidate}")

    resolved_policy = policy or _policy._load_active_policy_snapshot()
    resolved_candidate = absolute_candidate.resolve(strict=True)
    if not resolved_candidate.is_file():
        raise _primitives.BackupError(
            f"Backup file is not a regular file: {resolved_candidate}"
        )

    for authoritative_root in _get_authoritative_local_backup_roots(
        artifact,
        resolved_policy,
    ):
        if not _is_path_within_root(absolute_candidate, authoritative_root):
            continue
        if _path_uses_symlink_within_root(absolute_candidate, authoritative_root):
            raise _primitives.BackupError("Backup download path cannot use symlinks.")

        resolved_root = authoritative_root.resolve(strict=False)
        if not _is_path_within_root(resolved_candidate, resolved_root):
            raise _primitives.BackupError(
                "Backup download path must stay within authoritative backup roots."
            )

        return resolved_candidate

    raise _primitives.BackupError(
        "Backup download path must stay within authoritative backup roots."
    )
