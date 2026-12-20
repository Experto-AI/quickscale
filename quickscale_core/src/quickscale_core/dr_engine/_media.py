"""Snapshot media capture, validation and sync."""

from __future__ import annotations


from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any


import quickscale_core.dr_engine._connection as _connection
import quickscale_core.dr_engine._cross_database as _cross_database
import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine._purge_barrier as _purge_barrier
import quickscale_core.dr_engine.purge_barrier as _barrier
import quickscale_core.dr_engine._state as _state
import quickscale_core.dr_engine._sidecar as _sidecar
import quickscale_core.dr_engine._primitives as _primitives
import django.conf as _conf
import django.core.exceptions as _django_exceptions
import django.db as _db
from quickscale_core.dr_engine._media_transfer import (
    _build_s3_storage_from_selection as _build_s3_storage_from_selection,
    _copy_media_item as _copy_media_item,
    _resolve_media_runtime as _resolve_media_runtime,
    _storage_location_prefix as _storage_location_prefix,
    _storage_object_key as _storage_object_key,
)
import quickscale_core.dr_engine._types as _types
from quickscale_core.purge_authority import PurgeHistoryRecord


_MEDIA_CAPTURE_STATUS_CAPTURED = "captured"
_MEDIA_CAPTURE_STATUS_EMPTY = "empty"
_MEDIA_CAPTURE_READY_STATUSES = frozenset(
    {_MEDIA_CAPTURE_STATUS_CAPTURED, _MEDIA_CAPTURE_STATUS_EMPTY}
)
_MEDIA_CAPTURE_EMPTY_SOURCE_STATUSES = frozenset(
    {"missing_media_root", "missing_local_root"}
)


def _normalize_media_relative_path(relative_path: Any) -> str:
    """Return one safe snapshot-relative media path or refuse it.

    Media names arrive from a manifest or an object store, so a traversal
    segment must fail the operation instead of escaping the snapshot root.
    """
    normalized = str(relative_path or "").strip().replace("\\", "/").lstrip("/")
    if not normalized:
        raise _primitives.BackupError("Media capture entry has an empty relative path")

    path = Path(normalized)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise _primitives.BackupError(
            f"Media path '{relative_path}' is not a safe relative path"
        )
    return path.as_posix()


def _snapshot_media_root(snapshot: Any) -> Path:
    """Return the captured media directory under one snapshot root."""
    return (
        Path(str(snapshot.local_root_path)) / _primitives._SNAPSHOT_MEDIA_DIRECTORY_NAME
    )


def _capture_media_objects(
    *,
    inventory: list[dict[str, Any]],
    snapshot_root: Path,
    source_runtime: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Copy every inventoried media object into the snapshot and verify it.

    Returns the capture descriptor and the inventory enriched with the
    recorded snapshot path and content checksum.  Any unreadable or changed
    object fails the capture; a backup must never claim a media set it did not
    actually freeze.
    """
    snapshot_media_root = snapshot_root / _primitives._SNAPSHOT_MEDIA_DIRECTORY_NAME
    _primitives._ensure_private_directory(snapshot_media_root)
    target_runtime = {
        "backend": "local",
        "use_s3_compatible": False,
        "media_root": snapshot_media_root,
    }

    captured_inventory: list[dict[str, Any]] = []
    total_bytes = 0
    for entry in inventory:
        if not isinstance(entry, dict):
            raise _primitives.BackupError("Media inventory entry must be an object")
        relative_path = _normalize_media_relative_path(entry.get("relative_path"))
        target_path = snapshot_media_root / relative_path
        _primitives._ensure_private_directory(target_path.parent)

        copied = _copy_media_item(
            relative_path=relative_path,
            source_runtime=source_runtime,
            target_runtime=target_runtime,
        )
        if not copied:
            raise _primitives.BackupError(
                f"Media capture could not read '{relative_path}' from the "
                "source media backend"
            )

        _primitives._ensure_private_file(target_path)
        digest = _primitives._compute_sha256(target_path)
        recorded_digest = str(entry.get("checksum_sha256", "")).strip()
        if recorded_digest and digest != recorded_digest:
            raise _primitives.BackupError(
                f"Media capture detected changed content for '{relative_path}'"
            )

        size_bytes = target_path.stat().st_size
        recorded_size = entry.get("size_bytes")
        if (
            isinstance(recorded_size, int)
            and not isinstance(recorded_size, bool)
            and size_bytes != recorded_size
        ):
            raise _primitives.BackupError(
                f"Media capture detected a changed size for '{relative_path}'"
            )
        captured_inventory.append(
            {
                **entry,
                "relative_path": relative_path,
                "snapshot_relative_path": (
                    f"{_primitives._SNAPSHOT_MEDIA_DIRECTORY_NAME}/{relative_path}"
                ),
                "snapshot_size_bytes": size_bytes,
                "snapshot_checksum_sha256": digest,
            }
        )
        total_bytes += size_bytes

    return (
        {
            "status": (
                _MEDIA_CAPTURE_STATUS_CAPTURED
                if captured_inventory
                else _MEDIA_CAPTURE_STATUS_EMPTY
            ),
            "relative_root": _primitives._SNAPSHOT_MEDIA_DIRECTORY_NAME,
            "file_count": len(captured_inventory),
            "total_bytes": total_bytes,
        },
        captured_inventory,
    )


def _build_empty_media_capture(snapshot_root: Path, *, reason: str) -> dict[str, Any]:
    """Record an empty captured set for a project with no media root yet."""
    _primitives._ensure_private_directory(
        snapshot_root / _primitives._SNAPSHOT_MEDIA_DIRECTORY_NAME
    )
    return {
        "status": _MEDIA_CAPTURE_STATUS_EMPTY,
        "relative_root": _primitives._SNAPSHOT_MEDIA_DIRECTORY_NAME,
        "file_count": 0,
        "total_bytes": 0,
        "reason": reason,
    }


def _load_snapshot_media_manifest(snapshot: Any) -> dict[str, Any]:
    """Return one snapshot's media manifest payload."""
    return _sidecar._load_snapshot_sidecar_payload(
        snapshot, _primitives._MEDIA_SYNC_MANIFEST_FILENAME
    )


def _get_snapshot_media_capture(snapshot: Any) -> dict[str, Any] | None:
    """Return the recorded media capture descriptor, or ``None`` when absent."""
    try:
        manifest = _load_snapshot_media_manifest(snapshot)
    except _primitives.BackupError:
        return None
    capture = manifest.get("capture")
    return capture if isinstance(capture, dict) else None


def _collect_snapshot_media_capture_issues(
    snapshot: Any,
    *,
    verify_checksums: bool,
) -> list[str]:
    """Return why a snapshot's captured media set cannot be trusted.

    A snapshot without a capture descriptor is a legacy database-only
    recovery point and reports no issue.  A recorded capture must name every
    file it froze; checksums are verified only when the caller reads the bytes.
    """
    try:
        manifest = _load_snapshot_media_manifest(snapshot)
    except _primitives.BackupError as exc:
        return [str(exc)]

    capture = manifest.get("capture")
    if not isinstance(capture, dict):
        return []

    status = str(capture.get("status", "")).strip()
    if status == _MEDIA_CAPTURE_STATUS_EMPTY:
        return []
    if status != _MEDIA_CAPTURE_STATUS_CAPTURED:
        return [
            "media capture status is "
            f"'{status or 'unknown'}' instead of '{_MEDIA_CAPTURE_STATUS_CAPTURED}'"
        ]

    inventory = manifest.get("inventory")
    if not isinstance(inventory, list):
        return ["media capture inventory is not a list"]

    media_root = _snapshot_media_root(snapshot)
    issues: list[str] = []
    for entry in inventory:
        if not isinstance(entry, dict):
            issues.append("media capture inventory entry is not an object")
            continue
        try:
            relative_path = _normalize_media_relative_path(entry.get("relative_path"))
        except _primitives.BackupError as exc:
            issues.append(str(exc))
            continue

        captured_path = media_root / relative_path
        if not captured_path.is_file():
            issues.append(f"captured media file is missing: {relative_path}")
            continue

        recorded_size = entry.get("snapshot_size_bytes", entry.get("size_bytes"))
        if (
            isinstance(recorded_size, int)
            and not isinstance(recorded_size, bool)
            and captured_path.stat().st_size != recorded_size
        ):
            issues.append(f"captured media file changed size: {relative_path}")

        expected_checksum = str(entry.get("snapshot_checksum_sha256", "")).strip()
        if (
            verify_checksums
            and expected_checksum
            and _primitives._compute_sha256(captured_path) != expected_checksum
        ):
            issues.append(f"captured media file changed content: {relative_path}")
    return issues


def _snapshot_media_capture_is_remote_available(snapshot: Any) -> bool:
    """Return whether the media descriptor records every frozen remote object."""
    descriptors = (
        snapshot.child_descriptors_json
        if isinstance(snapshot.child_descriptors_json, dict)
        else {}
    )
    descriptor = descriptors.get("media")
    if not isinstance(descriptor, dict):
        return False
    if str(descriptor.get("status", "")).strip() != "ready":
        return False
    metadata = descriptor.get("metadata")
    if not isinstance(metadata, dict):
        return False

    capture_status = str(metadata.get("capture_status", "")).strip()
    if capture_status == _MEDIA_CAPTURE_STATUS_EMPTY:
        return True
    if capture_status != _MEDIA_CAPTURE_STATUS_CAPTURED:
        return False

    remote_keys = descriptor.get("remote_keys")
    file_count = metadata.get("file_count")
    if (
        not isinstance(remote_keys, list)
        or not isinstance(file_count, int)
        or isinstance(file_count, bool)
        or file_count < 1
    ):
        return False
    return len(remote_keys) >= file_count


def _snapshot_media_capture_integrity_issues(snapshot: Any) -> list[str]:
    """Return integrity issues for a captured set, or none when remote-only.

    A snapshot with no media descriptor and no local manifest predates the
    media capture and stays a database-only recovery point.  A version 2
    manifest must record its capture, and a captured set is either complete
    locally or proven complete by the descriptor's remote-key list.
    """
    descriptors = (
        snapshot.child_descriptors_json
        if isinstance(snapshot.child_descriptors_json, dict)
        else {}
    )
    has_media_descriptor = isinstance(descriptors.get("media"), dict)
    if _snapshot_media_capture_is_remote_available(snapshot):
        return []

    try:
        manifest = _load_snapshot_media_manifest(snapshot)
    except _primitives.BackupError as exc:
        if not has_media_descriptor:
            # A legacy remote-only snapshot records no media descriptor.
            return []
        return [str(exc)]

    manifest_version = manifest.get("manifest_version")
    if isinstance(manifest_version, bool) or not isinstance(manifest_version, int):
        manifest_version = None
    capture = manifest.get("capture")
    if not isinstance(capture, dict):
        if (
            manifest_version is not None
            and manifest_version >= _primitives._BACKUP_MANIFEST_VERSION_WITH_MEDIA
        ):
            return ["media manifest records no complete captured media set"]
        return []
    return _collect_snapshot_media_capture_issues(
        snapshot,
        verify_checksums=False,
    )


def _resolve_captured_media_source(snapshot: Any) -> dict[str, Any]:
    """Return the local runtime that reads a snapshot's captured media set."""
    return {
        "backend": "local",
        "use_s3_compatible": False,
        "media_root": _snapshot_media_root(snapshot),
    }


def _target_purge_state(
    target_runtime_settings: dict[str, str],
) -> tuple[tuple[PurgeHistoryRecord, ...], tuple[_barrier.RecordedPurge, ...]]:
    """Read the routed target database's purge history and tombstones.

    A routed media sync writes into the target environment's media store, so
    the target database is the authority for an organization purged there.  A
    sync without a routed target keeps the default database's history.  An
    unreachable or unreadable target state refuses the sync.
    """
    target_connection = _connection.resolve_target_runtime_connection(
        target_runtime_settings
    )
    if target_connection is None:
        return (), ()
    history = _cross_database.read_purge_history_over_connection(
        target_connection,
        label="the media-sync target database",
    )
    recorded = _cross_database.read_recorded_purges_over_connection(
        target_connection,
        label="the media-sync target database",
    )
    return history, tuple(recorded)


def _media_recovery_point(
    media_manifest: dict[str, Any],
    snapshot: Any,
) -> datetime | None:
    """Return the moment one captured media set was frozen.

    A captured manifest records its own capture time; a legacy manifest falls
    back to the snapshot's creation time.  Any other value stays unknown so the
    purge-authority preflight fails closed when the project records purge
    history.
    """
    captured_at = media_manifest.get("captured_at")
    if isinstance(captured_at, str) and captured_at.strip():
        try:
            parsed = datetime.fromisoformat(captured_at)
        except ValueError:
            parsed = None
        if parsed is not None and parsed.tzinfo is not None:
            return parsed
    created_at = getattr(snapshot, "created_at", None)
    if isinstance(created_at, datetime) and created_at.tzinfo is not None:
        return created_at
    return None


def _load_media_sync_manifest(
    snapshot: Any,
) -> tuple[dict[str, Any], list[Any]]:
    """Load a ready media manifest and validate its inventory."""
    media_manifest = _sidecar._load_snapshot_sidecar_payload(
        snapshot, _primitives._MEDIA_SYNC_MANIFEST_FILENAME
    )
    manifest_status = str(media_manifest.get("status", "")).strip()
    if manifest_status != "ready":
        raise _primitives.BackupError(
            "Media sync requires a ready media manifest, found status "
            f"'{manifest_status or 'unknown'}'."
        )
    inventory = media_manifest.get("inventory", [])
    if not isinstance(inventory, list):
        raise _primitives.BackupError("Media manifest inventory must be a list")
    return media_manifest, inventory


def _media_manifest_version(media_manifest: dict[str, Any]) -> int:
    """Return the supported manifest version or refuse the sync."""
    manifest_version = media_manifest.get("manifest_version")
    if isinstance(manifest_version, bool) or not isinstance(manifest_version, int):
        manifest_version = None
    if manifest_version not in _primitives._SUPPORTED_BACKUP_MANIFEST_VERSIONS:
        raise _primitives.BackupError(
            "Media sync requires a supported media manifest version, found "
            f"'{manifest_version if manifest_version is not None else 'unknown'}'."
        )
    return manifest_version


def _media_capture_status(media_manifest: dict[str, Any], manifest_version: int) -> str:
    """Return a ready capture status, or refuse an incomplete capture."""
    capture = media_manifest.get("capture")
    capture_status = (
        str(capture.get("status", "")).strip() if isinstance(capture, dict) else ""
    )
    if capture_status and capture_status not in _MEDIA_CAPTURE_READY_STATUSES:
        raise _primitives.BackupError(
            "Media sync requires a completed media capture, found status "
            f"'{capture_status}'."
        )
    if not capture_status and manifest_version >= 2:
        raise _primitives.BackupError(
            "Media sync refuses a version "
            f"{manifest_version} manifest without a completed captured media set."
        )
    return capture_status


def _media_sync_source(
    snapshot: Any, capture_status: str
) -> tuple[dict[str, Any], str]:
    """Return the source runtime and its reported kind."""
    if not capture_status:
        # Only a validated version 1 snapshot may read the media that is live
        # now; a version 2 manifest without a capture is a damaged backup.
        return _resolve_media_runtime(_conf.settings), "live"
    capture_issues = _collect_snapshot_media_capture_issues(
        snapshot,
        verify_checksums=True,
    )
    if capture_issues:
        raise _primitives.BackupError(
            "Media sync cannot restore the captured set: " + "; ".join(capture_issues)
        )
    return _resolve_captured_media_source(snapshot), "snapshot"


def _media_target_destination(target_runtime: dict[str, Any]) -> dict[str, Any]:
    """Report the effective destination the transfer writes media to.

    The endpoint comes from the constructed storage client itself, so
    defaults the storage library supplies are reported exactly as the
    transfer resolves them. The location is the same prefix the transfer
    applies to object keys, so a reported destination compares verbatim
    against a later run's reported destination.
    """
    if target_runtime.get("use_s3_compatible"):
        endpoint_url: Any = None
        location: Any = ""
        storage: Any = target_runtime.get("storage")
        try:
            endpoint_url = storage.connection.meta.client.meta.endpoint_url
            raw_location = storage.location
            location = (
                _storage_location_prefix(storage)
                if isinstance(raw_location, str)
                else ""
            )
        except Exception:  # noqa: BLE001 - destination proof stays unprovable
            endpoint_url = None
            location = ""
        # The sync result is serialized by public and bridge JSON
        # commands: a credential-bearing endpoint form (userinfo, query
        # or fragment) must never leave this process, and the transfer
        # cannot resolve that form anyway, so the proof stays unprovable.
        if isinstance(endpoint_url, str):
            try:
                from urllib.parse import urlparse

                parsed = urlparse(endpoint_url)
                if (
                    parsed.query
                    or parsed.fragment
                    or parsed.username is not None
                    or parsed.password is not None
                    or (parsed.scheme or "https").lower() not in {"http", "https"}
                ):
                    endpoint_url = None
            except ValueError:
                endpoint_url = None
        return {
            "backend": str(target_runtime.get("backend") or ""),
            "bucket_name": str(target_runtime.get("bucket_name") or ""),
            "endpoint_url": endpoint_url if isinstance(endpoint_url, str) else None,
            "location": location if isinstance(location, str) else "",
        }
    return {
        "backend": str(target_runtime.get("backend") or ""),
        "media_root": str(target_runtime.get("media_root") or ""),
    }


def _media_sync_counts(
    inventory: list[Any],
    *,
    source_runtime: dict[str, Any],
    target_runtime: dict[str, Any],
    dry_run: bool,
) -> tuple[int, int, list[str]]:
    """Count planned, copied, and missing media items for one sync."""
    planned_count = 0
    copied_count = 0
    missing_paths: list[str] = []
    for entry in inventory:
        if not isinstance(entry, dict):
            continue
        try:
            relative_path = _normalize_media_relative_path(entry.get("relative_path"))
        except _primitives.BackupError as exc:
            raise _primitives.BackupError(str(exc)) from exc
        if not relative_path:
            continue
        planned_count += 1
        if dry_run:
            if (
                not source_runtime["use_s3_compatible"]
                and not (Path(source_runtime["media_root"]) / relative_path).exists()
            ):
                missing_paths.append(relative_path)
            continue
        if _copy_media_item(
            relative_path=relative_path,
            source_runtime=source_runtime,
            target_runtime=target_runtime,
        ):
            copied_count += 1
        else:
            missing_paths.append(relative_path)
    return planned_count, copied_count, missing_paths


@contextmanager
def _media_lifecycle_lease(
    target_runtime_settings: dict[str, str],
) -> Iterator[None]:
    """Hold the shared purge/restore/media-sync lock for this operation.

    A unit harness without configured Django settings has no database target
    to identify, so it keeps the pre-lease behavior; every configured
    PostgreSQL project takes the same target-database advisory lock as the
    purge command and restore.  A routed media sync writes into the target
    environment's media store, so its exclusion follows the target runtime's
    database URL when the route supplies one; a missing URL keeps the source
    project's default database.
    """
    if not getattr(_conf.settings, "configured", False):
        yield
        return
    try:
        base_dir = getattr(_conf.settings, "BASE_DIR", None)
    except _django_exceptions.ImproperlyConfigured:
        base_dir = None
    target_connection = _connection.resolve_target_runtime_connection(
        target_runtime_settings
    )
    if target_connection is not None:
        with _lock.lifecycle_lease(
            base_dir,
            target_connection.settings,
            resolved_connection=target_connection,
        ):
            yield
        return
    with _lock.lifecycle_lease(
        base_dir,
        _db.connections["default"].settings_dict,
    ):
        yield


def sync_backup_snapshot_media(
    snapshot_id: str,
    *,
    dry_run: bool = False,
    target_runtime_settings: dict[str, str],
) -> dict[str, Any]:
    """Validate or restore one snapshot's media set against target env overrides.

    A captured media set is copied from the snapshot, so the restored files
    match the frozen recovery point.  A legacy snapshot without captured media
    falls back to the live source backend and names that source in the result.
    A mutating sync holds the shared purge/restore/media-sync lease and re-runs
    the purge preflight inside it, so a purge that completed between the first
    preflight and the lease cannot be overwritten by the restored media set.
    """
    snapshot = _state.get_backup_snapshot(snapshot_id)
    media_manifest, inventory = _load_media_sync_manifest(snapshot)
    recovery_point = _media_recovery_point(media_manifest, snapshot)
    destination_history, destination_recorded = _target_purge_state(
        target_runtime_settings
    )
    _purge_barrier._require_restore_purge_barrier(
        recovery_point=recovery_point,
        operation="Media sync",
        require_effects_proof=True,
        external_history=destination_history,
        external_recorded_purges=destination_recorded,
    )

    def _run() -> dict[str, Any]:
        target_runtime = _resolve_media_runtime(
            target_runtime_settings,
            require_s3_compatible=(
                str(target_runtime_settings.get(_types._ROUTE_KIND_KEY, "")).strip()
                == "railway"
            ),
        )
        manifest_version = _media_manifest_version(media_manifest)
        capture_status = _media_capture_status(media_manifest, manifest_version)
        source_runtime, source_kind = _media_sync_source(snapshot, capture_status)
        strategy = f"{source_runtime['backend']}_to_{target_runtime['backend']}"
        planned_count, copied_count, missing_paths = _media_sync_counts(
            inventory,
            source_runtime=source_runtime,
            target_runtime=target_runtime,
            dry_run=dry_run,
        )

        status = "ready" if dry_run else "completed"
        if missing_paths:
            status = "partial"

        return {
            "snapshot_id": snapshot.snapshot_id,
            "status": status,
            "dry_run": dry_run,
            "source": source_kind,
            "strategy": strategy,
            "source_backend": source_runtime["backend"],
            "target_backend": target_runtime["backend"],
            "planned_count": planned_count,
            "copied_count": copied_count,
            "missing_paths": missing_paths,
            "target_destination": _media_target_destination(target_runtime),
        }

    if dry_run:
        return _run()
    with _media_lifecycle_lease(target_runtime_settings):
        destination_history, destination_recorded = _target_purge_state(
            target_runtime_settings
        )
        _purge_barrier._require_restore_purge_barrier(
            recovery_point=recovery_point,
            operation="Media sync",
            require_effects_proof=True,
            external_history=destination_history,
            external_recorded_purges=destination_recorded,
        )
        return _run()
