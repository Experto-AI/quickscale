"""Shared maintenance boundaries for restore-source operations."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, nullcontext
from functools import wraps
from pathlib import Path
from typing import TYPE_CHECKING, Any

from quickscale_core.dr_engine._catalog_boundary import (
    _default_catalog_connection_settings,
)
import quickscale_core.dr_engine._connection as _connection
import quickscale_core.dr_engine._cross_database as _cross_database
import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine._metadata as _metadata
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine._restore_preflight as _restore_preflight
from quickscale_core.dr_engine._errors import (
    BackupConfigurationError as BackupConfigurationError,
)
from quickscale_core.dr_engine._recovery_compatibility import (
    RestoreResult,
    RestoreWarning,
)
from quickscale_core.dr_engine._safe_failures import (
    missing_source_declaration_message,
    source_lost_mismatch_message,
)
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked

if TYPE_CHECKING:
    from quickscale_core.dr_engine._recovery_compatibility import ResolvedRestoreSource


def _with_release_warning(
    result: RestoreResult,
    exc: _lock.BackupLockReleaseError,
) -> RestoreResult:
    """Keep the completed restore result and report the release-only failure."""
    from dataclasses import replace

    return replace(
        result,
        warnings=(
            *result.warnings,
            RestoreWarning(
                code="lifecycle_lock_release_failed",
                message=(
                    "The restore completed and the database was replaced, "
                    f"but its lifecycle lock could not be released: {exc} "
                    "Do not re-run the restore."
                ),
            ),
        ),
    )


def _source_boundary_settings(
    *,
    artifact: Any,
    target_settings: Mapping[str, Any],
    recorded_source_metadata: Mapping[str, Any] | None,
    source_lost_confirmation: str | None,
) -> Mapping[str, Any] | None:
    """Return the declared source catalog settings for a cross-target restore.

    The source database is the owning catalog of the backup whose archive the
    restore consumes when its recorded identity differs from the target
    catalog.  Its declared read-only connection lets the restore take that
    catalog's shared maintenance boundary.  Any unprovable source proof or
    invalid lost-source acknowledgement refuses here, before source bytes or
    claim metadata can be touched.
    """
    if (
        _primitives._database_engine_family(
            str(target_settings.get("ENGINE") or "").strip()
        )
        != "postgresql"
    ):
        return None
    _connection._require_maintenance_scope("Backup source boundary")
    recorded_identity = _cross_database._recorded_identity(
        artifact, recorded_source_metadata
    )
    captured_history = _cross_database._recorded_history(
        artifact, recorded_source_metadata
    )
    source_lost_name = _cross_database._acknowledged_source_lost(
        source_lost_confirmation
    )
    declared_url = _cross_database._declared_source_url()
    target_identity = _metadata._source_database_identity(target_settings)
    if recorded_identity is None and captured_history is None:
        if source_lost_name is not None:
            raise BackupRestoreBlocked(
                "Restore blocked because the source-lost acknowledgement cannot "
                "be verified: the backup artifact records no source database "
                "identity or captured purge history. Capture a fresh recovery "
                "point before restoring without the source."
            )
        if declared_url:
            raise BackupRestoreBlocked(
                "Restore blocked because a read-only source connection is "
                f"declared ({_cross_database.SOURCE_DB_URL_ENV_VAR}) but the "
                "backup artifact records no source database identity or "
                "captured purge history, so its recovery point cannot prove "
                "which recorded purges it predates; capture a fresh recovery "
                "point before copying a database."
            )
        return None
    if recorded_identity is None or captured_history is None:
        raise BackupRestoreBlocked(
            "Restore blocked because the backup artifact records only one of "
            "its source database identity and captured purge history; capture a "
            "fresh recovery point before restoring."
        )
    if _cross_database._same_database(recorded_identity, target_identity):
        if source_lost_name is not None:
            raise BackupRestoreBlocked(
                "Restore blocked because the source-lost acknowledgement does "
                "not apply: the artifact was captured from the database being "
                "restored, so the source is not a different database. Remove "
                "the acknowledgement."
            )
        if _cross_database._proven_same_database(
            recorded_identity, target_identity, target_settings
        ):
            return None
        # Socket-path or blank-target ambiguity falls through to the
        # declared-source boundary below: normalized equality cannot
        # prove the target is the source catalog.
    if source_lost_name is not None:
        if source_lost_name != recorded_identity["name"]:
            raise BackupRestoreBlocked(source_lost_mismatch_message(recorded_identity))
        return None
    if not declared_url:
        raise BackupRestoreBlocked(
            missing_source_declaration_message(
                environment_variable=_cross_database.SOURCE_DB_URL_ENV_VAR,
                recorded_identity=recorded_identity,
                target_identity=target_identity,
            )
        )
    return _cross_database._resolve_source_connection(
        declared_url,
        recorded_identity,
        allow_host_alias=_cross_database._allow_host_alias(),
    ).settings


@contextmanager
def source_boundary_lease(
    *,
    artifact: Any,
    target_settings: Mapping[str, Any],
    recorded_source_metadata: Mapping[str, Any] | None,
    source_lost_confirmation: str | None,
) -> Iterator[bool]:
    """Hold the source catalog's boundary when a restore consumes its backup."""
    source_settings = _source_boundary_settings(
        artifact=artifact,
        target_settings=target_settings,
        recorded_source_metadata=recorded_source_metadata,
        source_lost_confirmation=source_lost_confirmation,
    )
    if source_settings is None:
        yield False
        return
    with _lock.catalog_maintenance_lease(
        _restore_preflight._configured_base_dir(),
        source_settings,
    ):
        yield True


def artifact_storage_owner_is_foreign(artifact: Any) -> bool:
    """Return whether an artifact's storage is owned by another catalog.

    The owning catalog is the one named by the artifact's recorded source
    identity.  A copied row in a different catalog therefore has foreign-owned
    storage: the current catalog's pin and retention state cannot prove that
    the owning catalog permits deleting the shared archive, so retention in
    this catalog must leave it to the owner.  An artifact with no recorded
    identity is owned by the current catalog.
    """
    if artifact is None:
        return False
    recorded_identity = _cross_database._recorded_identity(artifact)
    if recorded_identity is None:
        return False
    current_settings = _default_catalog_connection_settings()
    current_identity = _metadata._source_database_identity(current_settings)
    return not _cross_database._proven_same_database(
        recorded_identity, current_identity, current_settings
    )


def refuse_unprovable_storage_owner(artifact: Any) -> None:
    """Refuse direct deletion whose storage owner this catalog cannot prove.

    Foreign-owned artifacts and artifacts recording captured purge
    history without a source identity refuse here, before any tombstone
    is written and without resolving foreign credentials: direct
    deletion is owner-only, and the owning catalog is the one named by
    the recorded identity.  Same-catalog artifacts pass.
    """
    if artifact is None:
        return
    if artifact_storage_owner_is_foreign(artifact):
        raise BackupRestoreBlocked(
            "Backup deletion refused because the artifact's storage is "
            "owned by another catalog; delete it from the owning catalog."
        )
    captured_history = _cross_database._recorded_history(artifact)
    if (
        _cross_database._recorded_identity(artifact) is None
        and captured_history is not None
    ):
        raise BackupRestoreBlocked(
            "Backup maintenance refused because the artifact records "
            "captured purge history without a source database identity; "
            "capture a fresh recovery point before deleting its storage."
        )


@contextmanager
def storage_owner_boundary_lease(artifact: Any) -> Iterator[None]:
    """Hold the catalog boundary that owns an artifact's backing storage.

    Same-catalog artifacts use the already-held local catalog boundary.  A
    copied row whose recorded source identity differs from the local catalog
    must prove and hold the source catalog boundary (through the declared
    read-only source connection) or refuse before deleting shared files.
    """
    if artifact is None:
        yield
        return
    recorded_identity = _cross_database._recorded_identity(artifact)
    captured_history = _cross_database._recorded_history(artifact)
    if recorded_identity is None:
        if captured_history is not None:
            raise BackupRestoreBlocked(
                "Backup maintenance refused because the artifact records "
                "captured purge history without a source database identity; "
                "capture a fresh recovery point before deleting its storage."
            )
        yield
        return
    current_settings = _default_catalog_connection_settings()
    current_identity = _metadata._source_database_identity(current_settings)
    if _cross_database._proven_same_database(
        recorded_identity, current_identity, current_settings
    ):
        yield
        return
    _connection._require_maintenance_scope("Backup storage owner boundary")
    declared_url = _cross_database._declared_source_url()
    if not declared_url:
        raise BackupRestoreBlocked(
            missing_source_declaration_message(
                environment_variable=_cross_database.SOURCE_DB_URL_ENV_VAR,
                recorded_identity=recorded_identity,
                target_identity=current_identity,
            )
        )
    source_connection = _cross_database._resolve_source_connection(
        declared_url,
        recorded_identity,
        allow_host_alias=_cross_database._allow_host_alias(),
    )
    with _lock.catalog_maintenance_lease(
        _restore_preflight._configured_base_dir(),
        source_connection.settings,
    ):
        yield


@contextmanager
def _restore_target_boundary(
    *,
    target_settings: Mapping[str, Any] | None,
    dry_run: bool,
    maintenance_lease: _lock._PostgreSQLLease | _lock._FileLifecycleLease | None,
) -> Iterator[
    tuple[_lock._PostgreSQLLease | _lock._FileLifecycleLease | None, Mapping[str, Any]]
]:
    """Hold the target catalog boundary and resolve its canonical settings."""
    if dry_run:
        yield None, target_settings or {}
        return
    target_context = (
        _lock.catalog_maintenance_lease()
        if maintenance_lease is None
        else nullcontext(maintenance_lease)
    )
    with target_context as lease:
        if target_settings is not None:
            resolved_target_settings = target_settings
        else:
            try:
                import django

                resolved_target_settings = django.db.connections[
                    "default"
                ].settings_dict
            except Exception:
                resolved_target_settings = {}
        _lock._require_restore_lease(
            str(resolved_target_settings.get("ENGINE") or "").strip(),
            lease,
        )
        yield lease, resolved_target_settings


@contextmanager
def restore_boundaries(
    *,
    artifact: Any,
    target_settings: Mapping[str, Any] | None = None,
    recorded_source_metadata: Mapping[str, Any] | None = None,
    source_lost_confirmation: str | None = None,
    dry_run: bool,
    maintenance_lease: _lock._PostgreSQLLease | _lock._FileLifecycleLease | None = None,
) -> Iterator[_lock._PostgreSQLLease | _lock._FileLifecycleLease | None]:
    """Acquire the target and source catalog boundaries for one restore."""
    if dry_run:
        yield None
        return
    with _restore_target_boundary(
        target_settings=target_settings,
        dry_run=False,
        maintenance_lease=maintenance_lease,
    ) as (lease, resolved_target_settings):
        with source_boundary_lease(
            artifact=artifact,
            target_settings=resolved_target_settings,
            recorded_source_metadata=recorded_source_metadata,
            source_lost_confirmation=source_lost_confirmation,
        ):
            yield lease


def _refuse_tombstoned_artifact(artifact: Any) -> None:
    """Refuse an artifact whose deletion tombstone is already recorded.

    A snapshot tombstone committed before storage cleanup finishes must
    refuse restore admission exactly as the snapshot-ID path refuses a
    deleted snapshot, and a tombstoned artifact must refuse even though
    its bytes may still be present pending cleanup.
    """
    if artifact is None:
        return
    if (
        getattr(artifact, "deleted_at", None) is not None
        or str(getattr(artifact, "status", "")) == "deleted"
    ):
        raise BackupRestoreBlocked(
            "Restore blocked because the backup artifact has been deleted or pruned."
        )
    linked_snapshot: Any = None
    try:
        from quickscale_core.dr_engine import persistence as _persistence

        linked_snapshot = _persistence.get_authoritative_snapshot_for_artifact(artifact)
    except Exception:
        try:
            linked_snapshot = getattr(artifact, "authoritative_snapshot", None)
        except Exception:
            linked_snapshot = None
    if (
        linked_snapshot is not None
        and str(getattr(linked_snapshot, "status", "")) == "deleted"
    ):
        raise BackupRestoreBlocked(
            "Restore blocked because the artifact's linked snapshot has "
            "been deleted or pruned."
        )


def _refuse_tombstoned_file_artifact(
    artifact: Any,
    file_path: str | Path | None,
) -> None:
    """Refuse a file-backed restore of an exact catalog-tombstoned path.

    A file-backed source carries no artifact row, so admission looks its
    exact path up in the catalog under the target lease.  A genuinely
    detached file (no catalog row claims the path) proceeds unchanged.
    """
    if artifact is not None or file_path is None:
        return
    from quickscale_core.dr_engine import persistence as _persistence

    catalog_artifact = _persistence.get_backup_artifact_by_local_path(str(file_path))
    if catalog_artifact is not None:
        _refuse_tombstoned_artifact(catalog_artifact)


def _owner_point_locators(
    artifact: Any,
    *,
    snapshot_id: str | None,
    filename: str | None,
    checksum_sha256: str | None,
) -> tuple[str | None, str | None, str | None, bool]:
    """Resolve one owner-point locator triple from the artifact when unset.

    The fourth return flags a rowless passthrough object: it has no
    catalog row to match in either catalog, so catalog-backed
    admission (which always resolves a real row under the target
    lease first) never sees it.
    """
    if artifact is not None:
        if (
            snapshot_id is None
            and filename is None
            and not hasattr(type(artifact), "_meta")
        ):
            return snapshot_id, filename, checksum_sha256, True
        snapshot: Any = None
        try:
            from quickscale_core.dr_engine import persistence as _persistence

            snapshot = _persistence.get_authoritative_snapshot_for_artifact(artifact)
        except Exception:
            try:
                snapshot = getattr(artifact, "authoritative_snapshot", None)
            except Exception:
                snapshot = None
        if snapshot_id is None and snapshot is not None:
            snapshot_id = getattr(snapshot, "snapshot_id", None)
        if filename is None:
            filename = getattr(artifact, "filename", None)
        if checksum_sha256 is None:
            checksum_sha256 = getattr(artifact, "checksum_sha256", None)
    return snapshot_id, filename, checksum_sha256, False


def _prove_owning_catalog_point_live(
    artifact: Any,
    *,
    target_settings: Mapping[str, Any],
    recorded_source_metadata: Mapping[str, Any] | None,
    source_lost_confirmation: str | None,
    owner_snapshot_id: str | None = None,
    owner_filename: str | None = None,
    owner_checksum_sha256: str | None = None,
) -> None:
    """Refuse a cross-catalog restore whose point the owner retired.

    The destination row is only a copy: an interrupted owner prune may
    already have tombstoned the owning snapshot (and begun deleting its
    storage) while the copied row still reads ready.  Under the held
    source lease, prove through the persistence seam that the matching
    snapshot and its dump (or artifact and its linked snapshot) are
    still live in the owning catalog before any source bytes are
    materialized.  A saved-report restore with no destination row
    carries its point locators explicitly.  Fails closed: an
    unprovable owner point refuses the restore.
    """
    source_settings = _source_boundary_settings(
        artifact=artifact,
        target_settings=target_settings,
        recorded_source_metadata=recorded_source_metadata,
        source_lost_confirmation=source_lost_confirmation,
    )
    if source_settings is None:
        return
    snapshot_id, filename, checksum_sha256, rowless = _owner_point_locators(
        artifact,
        snapshot_id=owner_snapshot_id,
        filename=owner_filename,
        checksum_sha256=owner_checksum_sha256,
    )
    if rowless:
        return
    if (
        artifact is not None
        and hasattr(type(artifact), "_meta")
        and snapshot_id is None
        and not (filename and checksum_sha256)
    ):
        raise BackupRestoreBlocked(
            "Restore blocked because the backup point locator is incomplete "
            "(a snapshot id, or filename and checksum, is required) to prove "
            "it live in its owning catalog; capture a fresh recovery point."
        )
    if snapshot_id is None and not (filename and checksum_sha256):
        return
    from quickscale_core.dr_engine import persistence as _persistence

    try:
        live = _persistence.owner_point_is_live(
            connection_settings=source_settings,
            snapshot_id=snapshot_id,
            filename=filename,
            checksum_sha256=checksum_sha256,
        )
    except Exception as exc:
        raise BackupRestoreBlocked(
            "Restore blocked because the owning catalog's copy of this "
            "backup point could not be proved live; check the source "
            "login can read the owning catalog's backup snapshot and "
            "artifact tables (see the runbook's source-connection grants)."
        ) from exc
    if not live:
        point_kind = "snapshot" if snapshot_id else "artifact"
        raise BackupRestoreBlocked(
            "Restore blocked because the backup "
            f"{point_kind} has been deleted or pruned in its owning catalog."
        )


@contextmanager
def restore_admission(
    *,
    artifact: Any = None,
    artifact_id: int | None = None,
    snapshot_id: str | None = None,
    file_path: str | Path | None = None,
    artifact_resolver: Callable[[], Any] | None = None,
    artifact_revalidator: Callable[[], Any] | None = None,
    target_settings: Mapping[str, Any] | None = None,
    recorded_source_metadata: Mapping[str, Any] | None = None,
    source_lost_confirmation: str | None = None,
    owner_snapshot_id: str | None = None,
    owner_filename: str | None = None,
    owner_checksum_sha256: str | None = None,
    dry_run: bool,
    maintenance_lease: _lock._PostgreSQLLease | _lock._FileLifecycleLease | None = None,
) -> Iterator[
    tuple[
        _lock._PostgreSQLLease | _lock._FileLifecycleLease | None,
        Any,
    ]
]:
    """Resolve target-catalog artifact metadata and acquire restore boundaries.

    A snapshot, artifact or resolver callback runs under the target catalog
    boundary, then the source catalog boundary is taken before the caller
    accesses any local or remote source bytes.  A file-backed source carries
    no artifact row, so its exact path is looked up under the target lease:
    a catalog-owned path whose artifact or linked snapshot is tombstoned
    refuses here, before any archive validation or copy, while a genuinely
    detached file (no catalog row claims the path) proceeds unchanged.
    Dry runs keep their no-lease path and leave snapshot resolution to the
    normal source resolver.
    """
    if dry_run:
        if artifact is None and artifact_id is not None:
            from quickscale_core.dr_engine import persistence as _persistence

            artifact = _persistence.get_backup_artifact(artifact_id)
        yield None, artifact
        return
    with _restore_target_boundary(
        target_settings=target_settings,
        dry_run=False,
        maintenance_lease=maintenance_lease,
    ) as (lease, resolved_target_settings):
        admitted_artifact = artifact
        if admitted_artifact is None and artifact_id is not None:
            from quickscale_core.dr_engine import persistence

            admitted_artifact = persistence.get_backup_artifact(artifact_id)
        elif admitted_artifact is None and snapshot_id is not None:
            from quickscale_core.dr_engine import _restore

            admitted_artifact = _restore._resolve_authoritative_snapshot_dump(
                snapshot_id
            )
        elif admitted_artifact is None and artifact_resolver is not None:
            admitted_artifact = artifact_resolver()
        if (
            artifact is not None
            and artifact_id is None
            and snapshot_id is None
            and artifact_resolver is None
            and getattr(artifact, "pk", None) is not None
        ):
            # A passthrough artifact may predate the boundary (the adapter
            # preloads by id); re-read it under the target lease so a
            # tombstone committed since the preload is observed.
            from quickscale_core.dr_engine import persistence as _persistence

            admitted_artifact = _persistence.get_backup_artifact(artifact.pk)
        _refuse_tombstoned_file_artifact(admitted_artifact, file_path)
        _refuse_tombstoned_artifact(admitted_artifact)
        with source_boundary_lease(
            artifact=admitted_artifact,
            target_settings=resolved_target_settings,
            recorded_source_metadata=recorded_source_metadata,
            source_lost_confirmation=source_lost_confirmation,
        ) as source_boundary_active:
            if source_boundary_active:
                _prove_owning_catalog_point_live(
                    admitted_artifact,
                    target_settings=resolved_target_settings,
                    recorded_source_metadata=recorded_source_metadata,
                    source_lost_confirmation=source_lost_confirmation,
                    owner_snapshot_id=owner_snapshot_id,
                    owner_filename=owner_filename,
                    owner_checksum_sha256=owner_checksum_sha256,
                )
            if artifact_revalidator is not None and source_boundary_active:
                revalidated_artifact = artifact_revalidator()
                if getattr(revalidated_artifact, "pk", None) != getattr(
                    admitted_artifact,
                    "pk",
                    None,
                ):
                    raise BackupRestoreBlocked(
                        "Restore blocked because the uploaded backup file's "
                        "trusted match changed during admission; retry the "
                        "restore."
                    )
                admitted_artifact = revalidated_artifact
            yield lease, admitted_artifact


def with_restore_boundary(
    function: Callable[..., RestoreResult],
) -> Callable[..., RestoreResult]:
    """Wrap one restore execution with its target and source boundaries."""

    @wraps(function)
    def wrapper(
        restore_source: "ResolvedRestoreSource",
        **kwargs: Any,
    ) -> RestoreResult:
        if bool(kwargs.get("dry_run", False)):
            return function(restore_source, **kwargs)
        result: RestoreResult | None = None
        try:
            with restore_boundaries(
                artifact=restore_source.artifact,
                recorded_source_metadata=kwargs.get("recorded_source_metadata"),
                source_lost_confirmation=kwargs.get("source_lost_confirmation"),
                dry_run=False,
                maintenance_lease=kwargs.get("maintenance_lease"),
            ) as lease:
                result = function(
                    restore_source,
                    **{**kwargs, "maintenance_lease": lease},
                )
        except _lock.BackupLockReleaseError as exc:
            assert result is not None  # noqa: S101 - raised only after the body
            return _with_release_warning(result, exc)
        return result

    return wrapper
