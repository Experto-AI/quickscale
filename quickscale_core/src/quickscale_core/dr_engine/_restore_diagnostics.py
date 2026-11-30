"""Restore warnings for media capture and an acknowledged lost source."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

import quickscale_core.dr_engine._cross_database as _cross_database
import quickscale_core.dr_engine._media as _media
import quickscale_core.dr_engine._metadata as _metadata
import quickscale_core.dr_engine._primitives as _primitives
from quickscale_core.dr_engine._recovery_compatibility import (
    ResolvedRestoreSource,
    RestoreWarning,
    _collect_artifact_manifest_version,
)
from quickscale_core.dr_engine._restore_preflight import (
    _artifact_capture_recovery_point,
)
from quickscale_core.dr_engine._safe_failures import (
    SOURCE_IDENTITY_WITHHELD,
    safe_report_label,
    safe_report_label_value,
    safe_source_identity_text,
)


def _collect_media_restore_warnings(
    artifact: Any,
    snapshot: Any,
    *,
    recorded_manifest_version: int | None = None,
) -> tuple[RestoreWarning, ...]:
    """Warn when a restore covers the database without a usable media set."""
    manifest_version = (
        _collect_artifact_manifest_version(artifact)
        if artifact is not None
        else recorded_manifest_version
    )
    if snapshot is None:
        if (
            manifest_version is not None
            and manifest_version >= _primitives._BACKUP_MANIFEST_VERSION_WITH_MEDIA
        ):
            message = (
                "The backup manifest records version "
                f"{manifest_version} but this restore source has no linked "
                "snapshot, so its captured media cannot be restored; this "
                "restore covers the database only."
            )
        elif manifest_version == 1:
            message = (
                "This backup predates captured media; this restore covers the "
                "database only and its media must come from another backup."
            )
        else:
            message = (
                "This restore source records no captured media identity; this "
                "restore covers the database only."
            )
        return (RestoreWarning(code="media_not_captured", message=message),)
    if not str(getattr(snapshot, "local_root_path", "") or "").strip():
        return ()

    capture = _media._get_snapshot_media_capture(snapshot)
    if capture is None:
        if (
            manifest_version is not None
            and manifest_version >= _primitives._BACKUP_MANIFEST_VERSION_WITH_MEDIA
        ):
            message = (
                "The backup manifest records version "
                f"{manifest_version} but no captured media set; this restore "
                "covers the database only."
            )
        else:
            message = (
                "This backup predates captured media; this restore covers the "
                "database only and its media must come from another backup."
            )
        return (RestoreWarning(code="media_not_captured", message=message),)

    issues = _media._collect_snapshot_media_capture_issues(
        snapshot,
        verify_checksums=False,
    )
    if not issues:
        return ()
    return (
        RestoreWarning(
            code="media_capture_incomplete",
            message=(
                "The captured media set is incomplete, so this restore covers "
                "the database only: " + "; ".join(issues)
            ),
            details={"issues": "; ".join(issues)},
        ),
    )


@dataclass(frozen=True)
class _RestoredCapture:
    """The restored dump's capture start and whether it is verified.

    *verified* is true only when the value comes from the restored artifact's
    capture metadata or a saved report's captured start.  A recovery point
    inferred from a snapshot row is a conservative fallback: it cannot prove
    that a retained report is newer than the dump itself.
    """

    started_at: datetime | None
    verified: bool


@dataclass(frozen=True)
class _SourceLostWindow:
    """The boundary after which a lost source's purges are unrecoverable.

    *basis* is ``newest_retained_capture`` only when a same-source retained
    report records a readable capture start that is strictly later than a
    verified restored capture; otherwise it is ``restored_capture`` and no
    narrower window is proved.  *retained_report_label* identifies the report
    whose readable, matching evidence supplied the narrower boundary.
    """

    started_at: datetime | None
    basis: str
    retained_report_label: str | None = None

    def describe(self) -> str:
        """Return the operator-facing boundary phrase."""
        if self.basis == "newest_retained_capture" and self.started_at is not None:
            return (
                "the newest retained capture of that source "
                f"({self.started_at.astimezone(timezone.utc).isoformat()}, "
                f"snapshot {safe_report_label(self.retained_report_label)})"
            )
        if self.started_at is not None:
            return (
                "the restored capture "
                f"({self.started_at.astimezone(timezone.utc).isoformat()})"
            )
        return "the restored recovery point"


def _source_lost_window(
    history: _cross_database.CrossDatabaseHistory,
    restored_capture: _RestoredCapture,
) -> _SourceLostWindow:
    """Return the lost-source window proved by the restored and retained captures.

    The newest capture the restore actually possessed starts the window.  A
    retained report narrows it only when the restored dump's capture start is
    verified, its identity matched, and its readable capture time is strictly
    later; otherwise the wider restored-capture window stands.  An unverified
    recovery point never borrows a retained time it cannot be compared with.
    """
    retained_capture = history.newest_retained_capture
    if (
        restored_capture.verified
        and retained_capture is not None
        and restored_capture.started_at is not None
        and retained_capture.captured_at > restored_capture.started_at
    ):
        return _SourceLostWindow(
            retained_capture.captured_at,
            "newest_retained_capture",
            retained_capture.report_label,
        )
    return _SourceLostWindow(restored_capture.started_at, "restored_capture")


def _lost_source_restore_capture(
    restore_source: ResolvedRestoreSource,
    resolved_recovery_point: datetime | None,
    recorded_source_metadata: Mapping[str, Any] | None,
) -> _RestoredCapture:
    """Return the restored dump's capture start for the lost-source window.

    A retained report records its own dump's capture start in its artifact
    metadata, so the restored dump must be compared on the same basis.  A
    resumed snapshot keeps its original snapshot row time but writes a new dump
    later; the artifact metadata, or the saved report's captured start, names
    that dump's capture.  The caller's recovery point is the fallback for a
    source that carries neither and is marked unverified, so it never supports
    a narrower claim.  Every value is screened for UTC representability so an
    unusable timestamp never breaks the warning.
    """
    artifact_capture = _metadata._utc_capture_time(
        _artifact_capture_recovery_point(restore_source.artifact)
    )
    if artifact_capture is not None:
        return _RestoredCapture(artifact_capture, True)
    recorded_capture = _metadata._recorded_capture_time(recorded_source_metadata)
    if recorded_capture is not None:
        return _RestoredCapture(recorded_capture, True)
    return _RestoredCapture(
        _metadata._utc_capture_time(resolved_recovery_point),
        False,
    )


def _collect_source_lost_restore_warnings(
    history: _cross_database.CrossDatabaseHistory,
    window: _SourceLostWindow,
) -> tuple[RestoreWarning, ...]:
    """Warn that a lost source's post-window purges cannot be re-applied."""
    if history.source_lost_database is None:
        return ()
    source_database = safe_source_identity_text(history.source_lost_database)
    source_label = (
        f"'{source_database}'"
        if source_database is not None
        else f"({SOURCE_IDENTITY_WITHHELD})"
    )
    details = {
        "source_database": (
            source_database if source_database is not None else SOURCE_IDENTITY_WITHHELD
        ),
        "window_basis": window.basis,
    }
    if window.started_at is not None:
        details["window_start"] = window.started_at.astimezone(timezone.utc).isoformat()
    if window.retained_report_label is not None:
        details["retained_report"] = (
            safe_report_label_value(window.retained_report_label)
            or SOURCE_IDENTITY_WITHHELD
        )
    return (
        RestoreWarning(
            code="source_lost_purges_not_reapplied",
            message=(
                f"The source database {source_label} was acknowledged lost; "
                f"purges completed on it after {window.describe()} cannot be "
                "re-applied, so verify them before serving the restored database."
            ),
            details=details,
        ),
    )


def _source_lost_restore_record(
    history: _cross_database.CrossDatabaseHistory,
    window: _SourceLostWindow,
    *,
    restored_at: datetime,
) -> dict[str, Any] | None:
    """Return the durable record for an acknowledged lost source, if any."""
    if history.source_lost_database is None:
        return None
    retained_capture = None
    if window.retained_report_label is not None and window.started_at is not None:
        retained_capture = {
            "snapshot_id": (
                safe_report_label_value(window.retained_report_label)
                or SOURCE_IDENTITY_WITHHELD
            ),
            "captured_at": window.started_at.astimezone(timezone.utc).isoformat(),
        }
    return {
        "source_lost_acknowledgement": {
            "source_database": (
                safe_source_identity_text(history.source_lost_database)
                or SOURCE_IDENTITY_WITHHELD
            ),
            "acknowledged_at": restored_at.isoformat(),
            "warning_code": "source_lost_purges_not_reapplied",
            "window_start": (
                window.started_at.astimezone(timezone.utc).isoformat()
                if window.started_at is not None
                else None
            ),
            "window_basis": window.basis,
            "newest_retained_capture": retained_capture,
            "unrecoverable_window": (
                "purges completed on the source database after "
                f"{window.describe()} cannot be re-applied"
            ),
        }
    }
