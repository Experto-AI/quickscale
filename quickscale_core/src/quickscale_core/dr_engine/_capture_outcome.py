"""Owned snapshot capture outcomes, safe failure summaries and report shaping."""

from __future__ import annotations

import shutil
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterator, cast

import quickscale_core.dr_engine._primitives as _primitives
from quickscale_core.dr_engine._primitives import (
    RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE,
    _CAPTURE_OUTCOME_DUMP_ONLY,
    _CAPTURE_OUTCOME_FAILED,
    _CAPTURE_OUTCOME_FULL,
    _REQUIRED_SNAPSHOT_SIDECAR_FILENAMES,
)

_WITHHELD_FIELD = "raw diagnostics are withheld."

_RETAINED_METADATA_FAILURE_NOTE = (
    "snapshot preparation failed: database dump metadata recording failed"
)


def _create_pending_capture_snapshot(
    *,
    snapshot_id: str,
    snapshot_root: Path,
    resolved_policy: Any,
) -> Any:
    """Create the initial pending snapshot, removing its root on failure."""
    from quickscale_core.dr_engine import _metadata as _metadata
    from quickscale_core.dr_engine import _paths as _paths
    from quickscale_core.dr_engine import persistence as _persistence

    try:
        return _persistence.create_snapshot(
            snapshot_id=snapshot_id,
            status="pending",
            source_environment=_metadata._get_source_environment(),
            local_root_path=str(snapshot_root),
            remote_root_key=(
                _paths._build_snapshot_remote_root(resolved_policy, snapshot_id)
                if resolved_policy.target_mode == "private_remote"
                else ""
            ),
            child_descriptors_json={"sidecars": {}},
        )
    except Exception as exc:
        cleanup_error: Exception | None = None
        if snapshot_root.exists():
            try:
                shutil.rmtree(snapshot_root)
            except OSError as cleanup_exc:
                cleanup_error = cleanup_exc
        message = (
            "Snapshot capture failed: initial snapshot catalog write failed "
            "before the database dump was created."
        )
        if cleanup_error is not None:
            message += " Snapshot directory cleanup failed."
        raise _primitives.BackupStageError(message) from exc


def _attach_capture_snapshot(error: BaseException, snapshot: Any) -> BaseException:
    """Return *error* carrying the snapshot whose capture attempt failed."""
    setattr(error, "_capture_snapshot", snapshot)
    return error


def _capture_snapshot_from_error(error: BaseException) -> Any | None:
    """Return the failed capture attempt's snapshot attached to *error*."""
    return getattr(error, "_capture_snapshot", None)


def _mark_capture_dump_unusable(error: BaseException) -> BaseException:
    """Mark *error* as carrying a dump-validity failure."""
    setattr(error, "_capture_dump_unusable", True)
    return error


def _capture_dump_unusable_from_error(error: BaseException) -> bool:
    """Return whether *error* recorded a dump-validity failure."""
    return bool(getattr(error, "_capture_dump_unusable", False))


def _capture_state_failure_from_error(error: BaseException) -> bool:
    """Return whether *error* recorded a failed capture-state write."""
    return bool(getattr(error, "_capture_state_failure", False))


def _attach_capture_failure_stage(error: BaseException, stage: str) -> BaseException:
    """Attach the authored safe failure stage for one capture error."""
    setattr(error, "_capture_failure_stage", stage)
    return error


def _capture_failure_stage_from_error(error: BaseException) -> str | None:
    """Return the authored safe failure stage attached to *error*."""
    stage = getattr(error, "_capture_failure_stage", None)
    return str(stage).strip() if isinstance(stage, str) and stage.strip() else None


def _attach_capture_dump_details(
    error: BaseException,
    *,
    filename: str,
    local_path: str,
    backup_format: str,
    size_bytes: int,
    checksum_sha256: str,
) -> BaseException:
    """Attach the readable dump details retained before a catalog failure."""
    setattr(
        error,
        "_capture_dump_details",
        {
            "filename": filename,
            "local_path": local_path,
            "backup_format": backup_format,
            "size_bytes": size_bytes,
            "checksum_sha256": checksum_sha256,
        },
    )
    return error


def _capture_dump_details_from_error(
    error: BaseException,
) -> dict[str, Any] | None:
    """Return the readable dump details carried by *error*, if any."""
    details = getattr(error, "_capture_dump_details", None)
    return details if isinstance(details, dict) else None


def _retained_dump_guidance(local_path: Path) -> str:
    """Return the manual-cleanup guidance for a retained uncataloged dump.

    The dump has no catalog row, so it is not restore-eligible and prune does
    not delete it as a backup artifact; the operator removes it by hand.
    """
    return (
        f"The readable database dump at '{local_path}' was retained without a "
        "catalog row; it is not restore-eligible and prune ignores it. Remove "
        "it manually, including the now-empty snapshot directory, when it is "
        "no longer needed; the failed snapshot row becomes prune-eligible "
        "once the directory is gone."
    )


def _metadata_failure_with_retained_dump(
    *,
    snapshot_id: str,
    filename: str,
    local_path: Path,
    backup_format: str,
    size_bytes: int,
    checksum_sha256: str,
) -> BaseException:
    """Return the authored metadata-failure error for a retained dump.

    The message and failure stage are authored text only: callers raise
    this from the underlying metadata error, so raw diagnostics stay in
    the cause chain and never reach operator output, while the dump
    details route the report to the existing uncataloged-dump guidance.
    """
    guidance = _retained_dump_guidance(local_path)
    failure = _primitives.BackupConfigurationError(
        f"Snapshot capture failed for snapshot '{snapshot_id}': database "
        f"dump metadata recording failed. {guidance}"
    )
    return _attach_capture_dump_details(
        _attach_capture_failure_stage(
            failure, f"database dump metadata failed; {guidance}"
        ),
        filename=filename,
        local_path=str(local_path),
        backup_format=backup_format,
        size_bytes=size_bytes,
        checksum_sha256=checksum_sha256,
    )


@contextmanager
def _capture_snapshot_error_context(snapshot: Any) -> Iterator[None]:
    """Attach *snapshot* to any capture failure raised inside the context."""
    try:
        yield
    except Exception as exc:
        if (
            not isinstance(exc, _primitives.BackupError)
            and _capture_failure_stage_from_error(exc) is None
        ):
            setattr(exc, "_capture_state_failure", True)
        if _capture_snapshot_from_error(exc) is None:
            _attach_capture_snapshot(exc, snapshot)
        raise


def _capture_refusal_with_snapshot(
    snapshot: Any,
    exc: BaseException,
    *,
    stage: str,
) -> BaseException:
    """Return the same safe refusal class with the snapshot identity added."""
    return type(exc)(f"{stage} for snapshot '{snapshot.snapshot_id}': {exc}")


def _get_resume_media_issue(snapshot: Any) -> str | None:
    """Return why a recorded media capture forbids a live recapture on resume.

    A snapshot that never recorded a completed capture can still be captured
    again.  A snapshot that already froze media must not replace that set with
    whatever happens to be live when an operator resumes it.
    """
    from quickscale_core.dr_engine import _media as _media

    try:
        manifest = _media._load_snapshot_media_manifest(snapshot)
    except _primitives.BackupError:
        descriptors = (
            snapshot.child_descriptors_json
            if isinstance(snapshot.child_descriptors_json, dict)
            else {}
        )
        media_descriptor = descriptors.get("media")
        metadata = (
            media_descriptor.get("metadata")
            if isinstance(media_descriptor, dict)
            else None
        )
        capture_status = (
            str(metadata.get("capture_status", "")).strip()
            if isinstance(metadata, dict)
            else ""
        )
        if capture_status == _media._MEDIA_CAPTURE_STATUS_CAPTURED:
            return "its captured media manifest is missing"
        if capture_status == _media._MEDIA_CAPTURE_STATUS_EMPTY:
            return "its recorded empty media manifest is missing"
        # No media manifest yet; a failed sidecar capture remains resumable.
        return None

    manifest_version = manifest.get("manifest_version")
    if isinstance(manifest_version, bool) or not isinstance(manifest_version, int):
        manifest_version = None
    capture = manifest.get("capture")
    if not isinstance(capture, dict):
        if (
            manifest_version is not None
            and manifest_version >= _primitives._BACKUP_MANIFEST_VERSION_WITH_MEDIA
        ):
            return "its version 2 media manifest records no captured set"
        return None

    capture_status = str(capture.get("status", "")).strip()
    if capture_status != _media._MEDIA_CAPTURE_STATUS_CAPTURED:
        return None

    issues = _media._collect_snapshot_media_capture_issues(
        snapshot,
        verify_checksums=True,
    )
    if issues:
        return "its captured media set is incomplete (" + "; ".join(issues) + ")"
    return None


def _capture_outcome(
    snapshot: Any,
    report: dict[str, Any],
    *,
    dump_unusable: bool = False,
    capture_failed: bool = False,
    ready_committed: bool = False,
) -> str:
    """Return the single owned outcome of one capture attempt.

    ``full`` means the requested full snapshot is ready and its full-backup
    contract is complete. ``dump-only`` means a verified readable local
    database dump survived a failed full snapshot. ``failed`` means no
    readable dump was retained.
    """
    if dump_unusable:
        return _CAPTURE_OUTCOME_FAILED
    full_backup = report.get("full_backup")
    if (
        (not capture_failed or ready_committed)
        and str(getattr(snapshot, "status", "")).strip() == "ready"
        and isinstance(full_backup, dict)
        and str(full_backup.get("status", "")).strip() == "complete"
    ):
        return _CAPTURE_OUTCOME_FULL
    authoritative_dump = report.get("authoritative_dump")
    if not isinstance(authoritative_dump, dict):
        return _CAPTURE_OUTCOME_FAILED
    if (
        str(authoritative_dump.get("status", "")).strip() == "deleted"
        or not str(authoritative_dump.get("filename", "")).strip()
    ):
        return _CAPTURE_OUTCOME_FAILED
    completeness = (
        full_backup.get("completeness") if isinstance(full_backup, dict) else None
    )
    database = completeness.get("database") if isinstance(completeness, dict) else None
    if (
        not isinstance(database, dict)
        or str(database.get("status", "")).strip() == "deleted"
        or not database.get("local_available")
    ):
        return _CAPTURE_OUTCOME_FAILED
    return _CAPTURE_OUTCOME_DUMP_ONLY


def _capture_failure_summary(
    report: dict[str, Any],
    outcome: str,
    *,
    dump_unusable: bool = False,
    state_failure: bool = False,
    failure_stage: str | None = None,
) -> str:
    """Return the operator-safe failure stage for one capture report."""
    if failure_stage:
        return (
            f"{failure_stage}; raw diagnostics are withheld. Run the documented "
            "read-only checks for the diagnosis."
        )
    if outcome == _CAPTURE_OUTCOME_FULL and not state_failure:
        return ""
    details: list[str] = []
    if state_failure:
        details.append("snapshot capture state persistence failed")
    if dump_unusable:
        details.append("captured database dump failed validation")
    else:
        full_backup = report.get("full_backup")
        completeness = (
            full_backup.get("completeness") if isinstance(full_backup, dict) else None
        )
        database = (
            completeness.get("database") if isinstance(completeness, dict) else None
        )
        if (
            isinstance(database, dict)
            and str(database.get("status", "")).strip() == "failed"
        ):
            details.append("database dump upload failed")
        sidecar_summary = report.get("sidecar_summary")
        if isinstance(sidecar_summary, dict):
            for filename in _REQUIRED_SNAPSHOT_SIDECAR_FILENAMES:
                summary = sidecar_summary.get(filename)
                if (
                    isinstance(summary, dict)
                    and str(summary.get("status", "")).strip() == "failed"
                ):
                    details.append(f"{filename} failed")
    if details:
        stage = "; ".join(details)
    elif outcome == _CAPTURE_OUTCOME_DUMP_ONLY:
        stage = "the requested full snapshot did not complete"
    else:
        stage = "snapshot capture failed before a readable database dump was retained"
    return (
        f"{stage}; raw diagnostics are withheld. Run the documented read-only "
        "checks for the diagnosis."
    )


def _classified_capture_failure(error: BaseException) -> str | None:
    """Return the authored safe diagnostic for a classified capture error."""
    message = _primitives.safe_backup_failure_message(error)
    if message == RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE or not message.strip():
        return None
    return message


def _sanitize_capture_report(report: dict[str, Any]) -> dict[str, Any]:
    """Return a capture report with raw diagnostic fields withheld."""
    sanitized = deepcopy(report)
    outcome = str(sanitized.get("capture_outcome") or "").strip()
    failure_summary = str(sanitized.get("capture_failure") or "").strip()
    if outcome != _CAPTURE_OUTCOME_FULL:
        sanitized["failure_note"] = failure_summary or _WITHHELD_FIELD

    def scrub(value: Any, *, root: bool = False) -> Any:
        if isinstance(value, dict):
            cleaned: dict[str, Any] = {}
            for key, item in value.items():
                if root and key == "failure_note":
                    cleaned[key] = item
                elif key == "sidecar_payload_errors" and isinstance(item, dict):
                    cleaned[key] = {name: _WITHHELD_FIELD for name in item}
                elif key == "issues" and isinstance(item, list) and item:
                    cleaned[key] = [
                        f"raw diagnostics are withheld ({len(item)} issue(s))"
                    ]
                elif (
                    str(key).lower() in {"error", "failure_note"}
                    and isinstance(item, str)
                    and item.strip()
                ):
                    cleaned[key] = _WITHHELD_FIELD
                else:
                    cleaned[key] = scrub(item)
            return cleaned
        if isinstance(value, list):
            return [scrub(item) for item in value]
        return value

    return cast(dict[str, Any], scrub(sanitized, root=True))


def _mark_report_uncommitted(report: dict[str, Any]) -> None:
    """Withhold a ready/complete report state after a failed catalog write."""
    if str(report.get("status", "")).strip() in {"ready", "pending"}:
        report["status"] = "failed"
    full_backup = report.get("full_backup")
    if not isinstance(full_backup, dict):
        return
    if str(full_backup.get("status", "")).strip() == "complete":
        full_backup["status"] = "incomplete"
    completeness = full_backup.get("completeness")
    if (
        isinstance(completeness, dict)
        and str(completeness.get("status", "")).strip() == "complete"
    ):
        completeness["status"] = "incomplete"
        issues = completeness.get("issues")
        if isinstance(issues, list) and not issues:
            completeness["issues"] = ["raw diagnostics are withheld (1 issue(s))"]


def _mark_report_dump_unusable(report: dict[str, Any]) -> None:
    """Reflect rejected local dump validation in the report copy only."""
    if str(report.get("status", "")).strip() in {"ready", "pending"}:
        report["status"] = "failed"
    full_backup = report.get("full_backup")
    if not isinstance(full_backup, dict):
        return
    if str(full_backup.get("status", "")).strip() == "complete":
        full_backup["status"] = "incomplete"
    completeness = full_backup.get("completeness")
    if not isinstance(completeness, dict):
        return
    if str(completeness.get("status", "")).strip() == "complete":
        completeness["status"] = "incomplete"
    database = completeness.get("database")
    if isinstance(database, dict):
        database["local_available"] = False
        if str(database.get("status", "")).strip() == "ready":
            database["status"] = "failed"
    issues = completeness.get("issues")
    if isinstance(issues, list) and not issues:
        completeness["issues"] = ["raw diagnostics are withheld (1 issue(s))"]


def _finish_capture_report(
    snapshot: Any,
    report: dict[str, Any],
    *,
    classified_failure: str | None = None,
    dump_unusable: bool = False,
    capture_failed: bool = False,
    ready_committed: bool = False,
    state_failure: bool = False,
    failure_stage: str | None = None,
    unrecorded_dump: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Attach the capture attempt's owned outcome and safe failure stage."""
    if dump_unusable:
        _mark_report_dump_unusable(report)
    if capture_failed and not ready_committed:
        _mark_report_uncommitted(report)
    if unrecorded_dump and not isinstance(report.get("authoritative_dump"), dict):
        report["authoritative_dump"] = {
            "filename": unrecorded_dump.get("filename", ""),
            "local_path": unrecorded_dump.get("local_path", ""),
            "backup_format": unrecorded_dump.get("backup_format", ""),
            "size_bytes": unrecorded_dump.get("size_bytes"),
            "checksum_sha256": unrecorded_dump.get("checksum_sha256", ""),
            "status": "unrecorded",
        }
    outcome = _capture_outcome(
        snapshot,
        report,
        dump_unusable=dump_unusable,
        capture_failed=capture_failed,
        ready_committed=ready_committed,
    )
    report["capture_outcome"] = outcome
    failure = ""
    if (
        outcome != _CAPTURE_OUTCOME_FULL
        or classified_failure
        or state_failure
        or dump_unusable
        or failure_stage
    ):
        failure = classified_failure or _capture_failure_summary(
            report,
            outcome,
            dump_unusable=dump_unusable,
            state_failure=state_failure,
            failure_stage=failure_stage,
        )
    report["capture_failure"] = failure
    return _sanitize_capture_report(report)


__all__ = [
    "RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE",
    "_attach_capture_dump_details",
    "_attach_capture_failure_stage",
    "_attach_capture_snapshot",
    "_capture_dump_details_from_error",
    "_capture_dump_unusable_from_error",
    "_capture_failure_stage_from_error",
    "_capture_failure_summary",
    "_capture_outcome",
    "_capture_refusal_with_snapshot",
    "_capture_snapshot_error_context",
    "_capture_snapshot_from_error",
    "_capture_state_failure_from_error",
    "_classified_capture_failure",
    "_create_pending_capture_snapshot",
    "_finish_capture_report",
    "_get_resume_media_issue",
    "_RETAINED_METADATA_FAILURE_NOTE",
    "_mark_capture_dump_unusable",
    "_metadata_failure_with_retained_dump",
    "_sanitize_capture_report",
]
