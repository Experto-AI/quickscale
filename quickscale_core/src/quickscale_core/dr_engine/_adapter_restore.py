"""Routed-restore admission sources for the DR adapter entrypoints.

Implementation detail of :mod:`quickscale_core.dr_engine.adapter`; that
module imports the names defined here so existing import paths and test
patch targets keep working.  This module owns the admission-to-invocation
handoff: a snapshot present in this catalog restores from the artifact
admission resolves, proved against the report before invocation, while a
snapshot genuinely absent takes the explicit saved-report route.  The
modes never fall back into each other.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from quickscale_core.dr_engine._errors import BackupConfigurationError
from quickscale_core.dr_engine._safe_failures import BackupLookupError


def _recorded_source_metadata_from_report(
    snapshot_report: dict[str, Any],
) -> dict[str, Any] | None:
    """Return the dump's capture-time source identity, history and start.

    The snapshot report carries the artifact capture-metadata contract for a
    restore that has no artifact row.  The dump's capture start is read
    separately from its row creation time, so a resumed dump's own report is
    compared with retained reports on the same capture-time basis.  A report
    that records neither capture key returns ``None`` so a pre-feature artifact
    keeps the in-place behavior.
    """
    authoritative_dump = snapshot_report.get("authoritative_dump")
    if not isinstance(authoritative_dump, dict):
        return None
    from quickscale_core.dr_engine.recovery import BackupRestoreBlocked

    metadata: dict[str, Any] = {}
    identity = authoritative_dump.get("source_database_identity")
    if identity is not None:
        if not isinstance(identity, dict):
            raise BackupRestoreBlocked(
                "Restore blocked because the snapshot report records a "
                "malformed source database identity."
            )
        metadata["source_database_identity"] = identity
    history = authoritative_dump.get("source_purge_history")
    if history is not None:
        if not isinstance(history, list):
            raise BackupRestoreBlocked(
                "Restore blocked because the snapshot report records a "
                "malformed captured purge history."
            )
        metadata["source_purge_history"] = history
    capture_started_at = authoritative_dump.get("capture_started_at")
    if capture_started_at is not None:
        parsed_capture_start: datetime | None = None
        if isinstance(capture_started_at, str) and capture_started_at.strip():
            try:
                parsed_capture_start = datetime.fromisoformat(
                    capture_started_at.strip()
                )
            except ValueError:
                parsed_capture_start = None
        if (
            parsed_capture_start is None
            or parsed_capture_start.tzinfo is None
            or parsed_capture_start.utcoffset() is None
        ):
            raise BackupRestoreBlocked(
                "Restore blocked because the snapshot report records a "
                "malformed capture start time."
            )
        metadata["created_at"] = capture_started_at
    return metadata or None


def _with_lock_release_warning(result: Any, exc: Any) -> Any:
    """Keep the completed restore result and report the release-only failure."""
    from dataclasses import replace

    from quickscale_core.dr_engine._recovery_compatibility import RestoreWarning

    return replace(
        result,
        warnings=(
            *result.warnings,
            RestoreWarning(
                code="lifecycle_lock_release_failed",
                message=(
                    "The restore completed and the database was "
                    f"replaced, but its lifecycle lock could not be "
                    f"released: {exc} Do not re-run the restore."
                ),
            ),
        ),
    )


def _target_snapshot_is_tombstoned(snapshot_id: str) -> bool:
    """Return whether the catalog snapshot row is now tombstoned.

    A snapshot absent from this catalog, or a catalog with no persistence
    provider configured, is the genuine no-catalog saved-report mode and
    returns ``False``; the fallback admission's owning-catalog liveness
    proof remains the gate in that mode.
    """
    from quickscale_core.dr_engine import _state

    try:
        snapshot = _state.get_backup_snapshot(snapshot_id)
    except BackupLookupError, BackupConfigurationError:
        return False
    return str(getattr(snapshot, "status", "")) == "deleted"


@dataclass(frozen=True)
class _CatalogRestoreSource:
    """A restore source admitted from this catalog's snapshot row.

    Carries the artifact admission resolved under the target lease.  The
    engine invocation consumes this artifact itself, never the exported
    report's file locators, so the catalog identity proved at admission
    is the identity the replacement runs against.
    """

    artifact: Any


@dataclass(frozen=True)
class _SavedReportRestoreSource:
    """An exported report restored without a catalog row in this catalog.

    Selected only when the report's snapshot is genuinely absent from
    this catalog (or no catalog is configured).  The engine invocation
    consumes the report's file locators under the owning catalog's
    admission proof.
    """

    snapshot_id: str | None


_RestoreSource = _CatalogRestoreSource | _SavedReportRestoreSource

_CATALOG_ARTIFACT_ELIGIBLE_STATUSES = frozenset({"ready", "validated", "restored"})


def _admitted_snapshot_status(snapshot_id: str) -> str:
    """Return the current status of the catalog snapshot row.

    Read from the catalog under the admission lease, never from the
    report: a preserved report can claim ``ready`` for a snapshot a
    later restore has since rewound to ``pending`` in this catalog.
    """
    from quickscale_core.dr_engine import _state

    snapshot = _state.get_backup_snapshot(snapshot_id)
    return str(getattr(snapshot, "status", "") or "").strip()


def _prove_catalog_artifact_identity(
    snapshot_report: dict[str, Any],
    admitted_artifact: Any,
    admitted_snapshot_status: str,
) -> None:
    """Prove the admitted catalog artifact is the report's dump artifact.

    A snapshot that is not currently ready, a missing artifact, an
    artifact that is not ready to restore, or a report locator
    (artifact id, filename, checksum, local path) that the admitted
    artifact does not carry refuses here, before the engine is invoked.
    Locators the report does not record are not compared; a report
    recording none proves nothing and refuses.
    """
    from quickscale_core.dr_engine.recovery import BackupRestoreBlocked

    if admitted_snapshot_status != "ready":
        raise BackupRestoreBlocked(
            "Restore blocked because the catalog snapshot is not ready to "
            f"restore (status '{admitted_snapshot_status or 'unknown'}'); "
            "wait for the capture to complete or capture a fresh recovery "
            "point, then retry."
        )
    if admitted_artifact is None:
        raise BackupRestoreBlocked(
            "Restore blocked because the admitted catalog snapshot has no "
            "catalog artifact to restore; refetch the snapshot report or "
            "capture a fresh recovery point, then retry."
        )
    status = str(getattr(admitted_artifact, "status", "") or "").strip()
    if status not in _CATALOG_ARTIFACT_ELIGIBLE_STATUSES:
        raise BackupRestoreBlocked(
            "Restore blocked because the catalog artifact is not ready to "
            f"restore (status '{status or 'unknown'}'); wait for the "
            "capture to complete or capture a fresh recovery point, "
            "then retry."
        )
    dump = snapshot_report.get("authoritative_dump") or {}
    if not isinstance(dump, dict):
        raise BackupRestoreBlocked(
            "Restore blocked because the snapshot report records a "
            "malformed authoritative dump."
        )
    locators: tuple[tuple[str, Any, Any], ...] = (
        (
            "artifact_id",
            dump.get("artifact_id"),
            getattr(admitted_artifact, "pk", None),
        ),
        (
            "filename",
            dump.get("filename"),
            getattr(admitted_artifact, "filename", None),
        ),
        (
            "checksum_sha256",
            dump.get("checksum_sha256"),
            getattr(admitted_artifact, "checksum_sha256", None),
        ),
        (
            "local_path",
            dump.get("local_path"),
            getattr(admitted_artifact, "local_path", None),
        ),
    )
    proved = False
    for name, reported, admitted_value in locators:
        if reported is None or (isinstance(reported, str) and not reported.strip()):
            continue
        proved = True
        if admitted_value is None or str(admitted_value) != str(reported):
            raise BackupRestoreBlocked(
                "Restore blocked because the snapshot report's dump "
                f"{name} does not match the admitted catalog artifact; "
                "refetch the snapshot report, then retry."
            )
    if not proved:
        raise BackupRestoreBlocked(
            "Restore blocked because the snapshot report records no dump "
            "artifact identity to prove against the admitted catalog "
            "artifact; refetch the snapshot report, then retry."
        )


def _run_catalog_admission_restore(
    *,
    snapshot_report: dict[str, Any],
    source_lost_confirmation: str | None,
    run_restore: Callable[[_RestoreSource], Any],
) -> Any:
    """Run one routed restore under the mode its catalog presence selects.

    A snapshot present in this catalog runs in catalog mode: admission
    resolves its artifact under the lease, the snapshot and artifact
    identity are proved against the report, and that artifact is the
    restore source.  A present snapshot whose dump is not linked refuses
    here; catalog mode never falls back to the report's file locators.
    A snapshot genuinely absent from this catalog (or no catalog
    configured) is the explicit saved-report mode: carry the report's
    point locators into admission so the owning catalog's liveness
    proof still runs under its lease before archive access.
    """
    from quickscale_core.dr_engine._lock import BackupLockReleaseError
    from quickscale_core.dr_engine._restore_boundary import restore_admission
    from quickscale_core.dr_engine.recovery import BackupRestoreBlocked

    catalog_snapshot_id = str(snapshot_report.get("snapshot_id") or "").strip() or None
    if not catalog_snapshot_id:
        return run_restore(_SavedReportRestoreSource(snapshot_id=None))
    restore_result: Any = None
    admitted_catalog = False
    try:
        with restore_admission(
            snapshot_id=catalog_snapshot_id,
            dry_run=False,
            source_lost_confirmation=source_lost_confirmation,
        ) as (_lease, admitted_artifact):
            admitted_catalog = True
            _prove_catalog_artifact_identity(
                snapshot_report,
                admitted_artifact,
                _admitted_snapshot_status(catalog_snapshot_id),
            )
            restore_result = run_restore(
                _CatalogRestoreSource(artifact=admitted_artifact)
            )
    except BackupLockReleaseError as exc:
        if restore_result is None:
            raise
        restore_result = _with_lock_release_warning(restore_result, exc)
    except BackupLookupError, BackupConfigurationError:
        if admitted_catalog:
            raise
        dump_locators = snapshot_report.get("authoritative_dump") or {}
        try:
            with restore_admission(
                owner_snapshot_id=catalog_snapshot_id,
                owner_filename=str(dump_locators.get("filename") or "") or None,
                owner_checksum_sha256=str(dump_locators.get("checksum_sha256") or "")
                or None,
                recorded_source_metadata=_recorded_source_metadata_from_report(
                    snapshot_report
                ),
                source_lost_confirmation=source_lost_confirmation,
                dry_run=False,
            ):
                if _target_snapshot_is_tombstoned(catalog_snapshot_id):
                    raise BackupRestoreBlocked(
                        f"Restore blocked because snapshot '{catalog_snapshot_id}' "
                        "has been deleted or pruned."
                    )
                restore_result = run_restore(
                    _SavedReportRestoreSource(snapshot_id=catalog_snapshot_id)
                )
        except BackupLockReleaseError as exc:
            if restore_result is None:
                raise
            restore_result = _with_lock_release_warning(restore_result, exc)
    return restore_result
