"""Owned admin-delete transaction boundary and tombstone recording."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from typing import Any

from django.core.exceptions import PermissionDenied
from django.db import connections, router, transaction
from django.utils import timezone as django_timezone

from quickscale_core.runtime import (
    catalog_maintenance_lease,
    get_authoritative_snapshot_for_artifact,
    save_artifact,
    save_snapshot,
    storage_owner_boundary_lease,
)
from quickscale_modules_backups.models import BackupArtifact, BackupSnapshot


_ADMIN_DELETE_TRANSACTION_ERROR = (
    "Backup artifact deletion must own its transaction so the catalog "
    "maintenance boundary covers the commit. Run it outside an enclosing "
    "transaction (for example with ATOMIC_REQUESTS disabled for this admin "
    "path)."
)


def _mark_snapshot_descriptors_deleted(
    child_descriptors_json: dict[str, Any],
) -> dict[str, Any]:
    """Return snapshot child metadata with deleted status applied."""
    updated = copy.deepcopy(child_descriptors_json)
    database_descriptor = updated.get("database")
    if isinstance(database_descriptor, dict):
        database_descriptor["status"] = "deleted"
    sidecars = updated.get("sidecars")
    if isinstance(sidecars, dict):
        for descriptor in sidecars.values():
            if isinstance(descriptor, dict):
                descriptor["status"] = "deleted"
    media_descriptor = updated.get("media")
    if isinstance(media_descriptor, dict):
        media_descriptor["status"] = "deleted"
    return updated


def _record_delete_tombstones(owner_artifacts: tuple[BackupArtifact, ...]) -> None:
    """Record deletion tombstones in the caller's transaction.

    Storage removal cannot roll back on a crash, so the exclusion from
    retention/restore must be recorded before it: a linked snapshot is
    tombstoned (the split-pair shape a prune retry completes), and an
    unlinked artifact is tombstoned with the durable
    ``storage_cleanup_pending`` marker.  The admin delete hooks call this
    only after Django admits the request; the surrounding transaction
    commit makes the tombstone durable before the ``on_commit`` cleanup
    removes storage.
    """
    for artifact in owner_artifacts:
        snapshot = get_authoritative_snapshot_for_artifact(artifact)
        if snapshot is not None:
            snapshot.status = BackupSnapshot.Status.DELETED
            snapshot.child_descriptors_json = _mark_snapshot_descriptors_deleted(
                snapshot.child_descriptors_json
                if isinstance(snapshot.child_descriptors_json, dict)
                else {}
            )
            save_snapshot(
                snapshot,
                update_fields=["status", "child_descriptors_json", "updated_at"],
            )
            continue
        base_metadata = (
            dict(artifact.metadata_json)
            if isinstance(artifact.metadata_json, dict)
            else {}
        )
        base_metadata.pop("storage_cleanup_pending", None)
        artifact.metadata_json = {
            **base_metadata,
            "storage_cleanup_pending": True,
        }
        artifact.status = BackupArtifact.Status.DELETED
        artifact.deleted_at = django_timezone.now()
        save_artifact(
            artifact,
            update_fields=["status", "deleted_at", "metadata_json", "updated_at"],
        )


@contextmanager
def _owned_delete_boundary(
    model: type[Any],
    *,
    owner_artifacts: tuple[BackupArtifact, ...] = (),
) -> Iterator[None]:
    """Hold the catalog boundary around a transaction this route commits.

    No tombstone is written here: ``delete_model``/``delete_queryset``
    record tombstones through the ORM only after Django admits the exact
    request, inside this transaction, so a refused or unconfirmed request
    leaves rows, storage and deletion audit unchanged.  Storage removal
    and row deletion run in ``transaction.on_commit`` while the leases
    entered here are still held.
    """
    using = router.db_for_write(model)
    connection = connections[using]
    if connection.in_atomic_block or not connection.get_autocommit():
        raise PermissionDenied(_ADMIN_DELETE_TRANSACTION_ERROR)
    with catalog_maintenance_lease():
        with ExitStack() as owner_boundaries:
            for artifact in owner_artifacts:
                owner_boundaries.enter_context(storage_owner_boundary_lease(artifact))
            with transaction.atomic(using=using):
                yield
