"""Admin-uploaded restore staging and its trusted-artifact restore entry."""

from __future__ import annotations

import hashlib
import shutil
import tempfile as _tempfile
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterator

import django.utils.timezone as _django_timezone

import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine.persistence as _persistence
import quickscale_core.dr_engine._primitives as _primitives
from quickscale_core.dr_engine._lock import StagedAdminRestoreUpload
from quickscale_core.dr_engine._primitives import ShellCommandRunner
from quickscale_core.dr_engine._recovery_compatibility import (
    ResolvedRestoreSource,
    RestoreResult,
    RestoreWarning,
)
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked

if TYPE_CHECKING:
    from quickscale_core.dr_engine.persistence import PersistedBackupArtifact


def _stage_admin_restore_upload(
    uploaded_file: Any,
    *,
    staging_directory: Path,
) -> StagedAdminRestoreUpload:
    """Write one uploaded admin restore file into a quarantined staging directory."""
    original_name = str(getattr(uploaded_file, "name", "")).strip()
    staged_name = Path(original_name).name or "uploaded-backup.dump"
    staged_path = staging_directory / staged_name
    digest = hashlib.sha256()
    size_bytes = 0

    try:
        with staged_path.open("wb") as handle:
            for chunk in _iter_admin_restore_upload_chunks(uploaded_file):
                if not chunk:
                    continue
                digest.update(chunk)
                handle.write(chunk)
                size_bytes += len(chunk)
    except OSError as exc:
        raise _primitives.BackupError(
            f"Unable to stage uploaded backup file: {exc}"
        ) from exc

    if size_bytes < 1:
        raise BackupRestoreBlocked(
            "Restore blocked because the uploaded backup file is empty."
        )

    return _lock.StagedAdminRestoreUpload(
        local_path=staged_path,
        checksum_sha256=digest.hexdigest(),
        size_bytes=size_bytes,
    )


def _iter_admin_restore_upload_chunks(uploaded_file: Any) -> Iterator[bytes]:
    """Yield admin-uploaded restore bytes across Django upload implementations."""
    chunks_method = getattr(uploaded_file, "chunks", None)
    if callable(chunks_method):
        yielded_chunk = False
        for chunk in chunks_method():
            yielded_chunk = True
            if isinstance(chunk, bytes):
                yield chunk
            else:
                yield bytes(chunk)
        if yielded_chunk:
            return

    read_method = getattr(uploaded_file, "read", None)
    if not callable(read_method):
        raise _primitives.BackupError(
            "Uploaded backup file does not provide a readable stream."
        )

    payload = read_method()
    if isinstance(payload, str):
        yield payload.encode("utf-8")
        return
    if isinstance(payload, bytes):
        yield payload
        return
    raise _primitives.BackupError(
        "Uploaded backup file did not return bytes when read."
    )


def _cleanup_admin_restore_upload_directory(staging_directory: Path) -> str | None:
    """Delete one quarantined admin restore staging directory."""
    try:
        shutil.rmtree(staging_directory)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return str(exc)
    return None


def _resolve_admin_uploaded_restore_artifact(
    *,
    checksum_sha256: str,
    size_bytes: int,
) -> PersistedBackupArtifact:
    """Resolve an uploaded file to exactly one trusted authoritative artifact.

    Delegates the ORM query and trust resolution to the registered persistence
    provider through the typed core ``resolve_admin_uploaded_restore_artifact``
    seam in ``quickscale_core.dr_engine.persistence``.
    """
    return _persistence.resolve_admin_uploaded_restore_artifact(
        checksum_sha256=checksum_sha256, size_bytes=size_bytes
    )


def restore_admin_uploaded_backup(
    uploaded_file: Any,
    *,
    confirmation: str,
    dry_run: bool = False,
    allow_production: bool = False,
    allow_restore: bool = False,
    shell_runner: ShellCommandRunner | None = None,
    stale_threshold_minutes: int = 30,
) -> RestoreResult:
    """Restore one admin-uploaded backup after trusted snapshot-backed matching."""
    # Imported here so the restore pipeline can re-export this entry without a
    # module-level cycle, and so its test patch target stays on the pipeline.
    from quickscale_core.dr_engine._restore import (
        _execute_restore_for_resolved_source,
    )

    staging_directory = Path(
        _tempfile.mkdtemp(prefix="quickscale-backups-admin-upload-")
    )
    result: RestoreResult | None = None

    try:
        staged_upload = _stage_admin_restore_upload(
            uploaded_file,
            staging_directory=staging_directory,
        )
        trusted_artifact = _resolve_admin_uploaded_restore_artifact(
            checksum_sha256=staged_upload.checksum_sha256,
            size_bytes=staged_upload.size_bytes,
        )

        # Stale-aware RESTORING guard — parity with
        # prepare_admin_uploaded_restore_artifact (services.py) so the
        # uploaded-file dry-run path applies the same eligibility guard
        # and recovery guidance as the recorded-artifact branch.
        if trusted_artifact.status == "restoring":
            stale_threshold = _django_timezone.now() - timedelta(
                minutes=stale_threshold_minutes
            )
            if (
                trusted_artifact.restore_started_at is not None
                and trusted_artifact.restore_started_at < stale_threshold
            ):
                raise BackupRestoreBlocked(
                    "This backup artifact's restore appears stale "
                    f"(started at {trusted_artifact.restore_started_at:%Y-%m-%d %H:%M:%S} UTC) — "
                    "the child process likely died. Reset the artifact status "
                    "from the BackupArtifact admin list to retry."
                )
            raise BackupRestoreBlocked(
                "This backup artifact is currently being "
                "restored. Wait for the restore to "
                "complete before retrying."
            )

        result = _execute_restore_for_resolved_source(
            ResolvedRestoreSource(
                confirmation_value=trusted_artifact.filename,
                local_path=staged_upload.local_path,
                backup_format=trusted_artifact.backup_format,
                artifact=trusted_artifact,
            ),
            confirmation=confirmation,
            dry_run=dry_run,
            allow_production=allow_production,
            allow_restore=allow_restore,
            shell_runner=shell_runner,
        )
    except Exception as exc:
        cleanup_error = _cleanup_admin_restore_upload_directory(staging_directory)
        if cleanup_error is not None:
            exc.add_note(
                "Failed to clean up staged admin restore upload directory "
                f"'{staging_directory}': {cleanup_error}"
            )
        raise

    assert result is not None  # noqa: S101 - internal invariant guaranteed by the caller
    cleanup_error = _cleanup_admin_restore_upload_directory(staging_directory)
    if cleanup_error is None:
        return result

    return replace(
        result,
        warnings=(
            *result.warnings,
            RestoreWarning(
                code="admin_restore_upload_cleanup_failed",
                message=(
                    "Restore completed, but the staged admin upload directory "
                    "could not be cleaned up automatically."
                ),
                details={
                    "staging_directory": str(staging_directory),
                    "error": cleanup_error,
                },
            ),
        ),
    )
