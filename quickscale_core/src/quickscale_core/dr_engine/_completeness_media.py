"""Captured-media completeness proof for snapshot classification.

Split from ``_completeness`` so each classifier source stays below the
quality gate's file-length ceiling.  Per-file proof binds recorded remote
keys to captured inventory entries and verifies the bytes at each key.
"""

from __future__ import annotations

import hashlib
import stat
from typing import Any

import quickscale_core.dr_engine._primitives as _primitives


def _media_descriptor(snapshot: Any) -> dict[str, Any]:
    """Return the recorded media-capture descriptor for one snapshot."""
    descriptors = (
        snapshot.child_descriptors_json
        if isinstance(snapshot.child_descriptors_json, dict)
        else {}
    )
    descriptor = descriptors.get("media")
    return descriptor if isinstance(descriptor, dict) else {}


def _remote_media_keys(snapshot: Any) -> list[str]:
    """Return the media object remote keys recorded on one snapshot."""
    descriptor = _media_descriptor(snapshot)
    if not descriptor:
        return []
    remote_keys = descriptor.get("remote_keys")
    if not isinstance(remote_keys, list):
        return []
    return [str(key).strip() for key in remote_keys if str(key).strip()]


def _media_file_local_state(
    snapshot: Any, entry: dict[str, Any], relative_path: str
) -> tuple[str, str | None]:
    """Return ``proven``/``bad``/``unreadable`` for one captured local file."""
    from quickscale_core.dr_engine import _media as _media_module

    path = _media_module._snapshot_media_root(snapshot) / relative_path
    try:
        file_stat = path.stat()
    except FileNotFoundError, NotADirectoryError:
        return "bad", f"captured media file is missing: {relative_path}"
    except OSError:
        return "unreadable", None
    if not stat.S_ISREG(file_stat.st_mode):
        return "bad", f"captured media file is missing: {relative_path}"
    recorded_size = entry.get("snapshot_size_bytes", entry.get("size_bytes"))
    if (
        isinstance(recorded_size, int)
        and not isinstance(recorded_size, bool)
        and file_stat.st_size != recorded_size
    ):
        return "bad", f"captured media file changed size: {relative_path}"
    expected_digest = str(entry.get("snapshot_checksum_sha256", "")).strip().lower()
    if not expected_digest:
        return "bad", f"captured media file records no checksum: {relative_path}"
    try:
        digest = _primitives._compute_sha256(path)
    except OSError:
        return "unreadable", None
    if digest.lower() != expected_digest:
        return "bad", f"captured media file changed content: {relative_path}"
    return "proven", None


def _bind_remote_media_keys(
    snapshot: Any,
    entries: list[dict[str, Any]],
    remote_keys: list[str],
) -> list[str | None] | None:
    """Bind recorded remote keys to captured files, or return ``None``.

    Capture uploads media objects in inventory order and records their keys
    in that order (see ``_record_media_capture_descriptor``), skipping only
    entries without a snapshot-relative path.  Binding is trusted only when
    the descriptor completed ready and recorded exactly one key per such
    entry; any other shape cannot attribute a remote copy to its file.
    """
    if not remote_keys:
        return [None] * len(entries)
    descriptors = (
        snapshot.child_descriptors_json
        if isinstance(snapshot.child_descriptors_json, dict)
        else {}
    )
    descriptor = descriptors.get("media")
    if not isinstance(descriptor, dict):
        return None
    if str(descriptor.get("status", "")).strip() != "ready":
        return None
    with_path = [
        index
        for index, entry in enumerate(entries)
        if str(entry.get("snapshot_relative_path", "")).strip()
    ]
    if len(with_path) != len(remote_keys):
        return None
    bound: list[str | None] = [None] * len(entries)
    for index, key in zip(with_path, remote_keys):
        bound[index] = key
    return bound


def _remote_media_bytes_match(entry: dict[str, Any], data: bytes) -> bool:
    """Return whether remote bytes satisfy one captured file's recorded proof."""
    expected_digest = str(entry.get("snapshot_checksum_sha256", "")).strip().lower()
    if not expected_digest:
        return False
    return hashlib.sha256(data).hexdigest() == expected_digest


def _captured_media_entries(
    payload: dict[str, Any],
    issues: list[str],
) -> list[tuple[dict[str, Any], str]] | None:
    """Validate the captured inventory shape, returning (entry, path) pairs."""
    inventory = payload.get("inventory")
    if not isinstance(inventory, list):
        issues.append("captured media set: media capture inventory is not a list")
        return None
    from quickscale_core.dr_engine import _media as _media_module

    entries: list[tuple[dict[str, Any], str]] = []
    seen_paths: set[str] = set()
    for entry in inventory:
        if not isinstance(entry, dict):
            issues.append(
                "captured media set: media capture inventory entry is not an object"
            )
            return None
        try:
            relative_path = _media_module._normalize_media_relative_path(
                entry.get("relative_path")
            )
        except _primitives.BackupError as exc:
            issues.append(f"captured media set: {exc}")
            return None
        if relative_path in seen_paths:
            issues.append(
                f"captured media set: media capture inventory duplicates "
                f"'{relative_path}'"
            )
            return None
        seen_paths.add(relative_path)
        entries.append((entry, relative_path))
    return entries


def _media_file_outcome(
    entry: dict[str, Any],
    local_state: str,
    remote_key: str | None,
    *,
    remote_reader: Any,
) -> str:
    """Return ``proven``/``bad``/``unknown`` for one captured file."""
    if local_state == "proven":
        return "proven"
    if not str(entry.get("snapshot_checksum_sha256", "")).strip():
        # The entry itself is proven damaged: no copy can prove a captured
        # file whose recorded checksum is absent, inspected or not.
        return "bad"
    if remote_key is None:
        return "unknown" if local_state == "unreadable" else "bad"
    from quickscale_core.dr_engine._completeness import _classify_remote_copy

    remote_state, blob, _detail = _classify_remote_copy(remote_reader, remote_key)
    if remote_state == "absent":
        return "unknown" if local_state == "unreadable" else "bad"
    if remote_state == "unknown":
        return "unknown"
    if not isinstance(blob, (bytes, bytearray)):
        return "unknown"
    if _remote_media_bytes_match(entry, bytes(blob)):
        return "proven"
    return "unknown" if local_state == "unreadable" else "bad"


def _captured_media_reconciles(
    snapshot: Any,
    payload: dict[str, Any],
    entries: list[tuple[dict[str, Any], str]],
    issues: list[str],
) -> bool:
    """Return whether the inventory accounts for the recorded capture.

    The manifest capture block and the media descriptor both record the
    frozen file count (and total bytes) at capture time; a shortened or
    otherwise unreconciled inventory proves none of the captured bytes,
    however intact the listed files look.
    """
    capture = payload.get("capture")
    if not isinstance(capture, dict):
        capture = {}
    recorded_counts = [capture.get("file_count")]
    metadata = _media_descriptor(snapshot).get("metadata")
    if isinstance(metadata, dict):
        recorded_counts.append(metadata.get("file_count"))
    for count in recorded_counts:
        if (
            isinstance(count, int)
            and not isinstance(count, bool)
            and count != len(entries)
        ):
            issues.append(
                f"captured media set: inventory does not account for the "
                f"recorded capture ({len(entries)} of {count} files)"
            )
            return False
    recorded_totals = [capture.get("total_bytes")]
    if isinstance(metadata, dict):
        recorded_totals.append(metadata.get("total_bytes"))
    sizes: list[int] = []
    for entry, _relative_path in entries:
        size = entry.get("snapshot_size_bytes", entry.get("size_bytes"))
        if not isinstance(size, int) or isinstance(size, bool):
            break
        sizes.append(size)
    else:
        for total_bytes in recorded_totals:
            if (
                isinstance(total_bytes, int)
                and not isinstance(total_bytes, bool)
                and sum(sizes) != total_bytes
            ):
                issues.append(
                    "captured media set: inventory sizes do not account for "
                    "the recorded capture"
                )
                return False
    return True


def _classify_captured_media_files(
    snapshot: Any,
    payload: dict[str, Any],
    *,
    remote_reader: Any,
    issues: list[str],
    unknowns: list[str],
) -> None:
    """Prove or refute a captured media set file by file.

    Each captured file is proven by its local copy satisfying the recorded
    size/checksum or by the remote copy at its own recorded key satisfying
    them; it is proven incomplete when every recorded copy fails, and
    unknown when a copy is unreadable or cannot be bound to its file.
    """
    entries = _captured_media_entries(payload, issues)
    if entries is None:
        return
    if not _captured_media_reconciles(snapshot, payload, entries, issues):
        return
    local_states = [
        _media_file_local_state(snapshot, entry, relative_path)
        for entry, relative_path in entries
    ]
    if all(state == "proven" for state, _text in local_states):
        return
    binding = _bind_remote_media_keys(
        snapshot,
        [entry for entry, _relative_path in entries],
        _remote_media_keys(snapshot),
    )
    if binding is None:
        unknowns.append(
            "captured media set remote copies cannot be bound to the captured files"
        )
        return
    outcomes = [
        _media_file_outcome(entry, state, key, remote_reader=remote_reader)
        for (entry, _relative_path), (state, _text), key in zip(
            entries, local_states, binding
        )
    ]
    if "bad" in outcomes:
        texts = [text for _state, text in local_states if text]
        issues.extend(f"captured media set: {text}" for text in texts)
        if not texts:
            issues.append(
                "captured media set: a captured file is not proven in "
                "local or remote storage"
            )
    elif "unknown" in outcomes:
        unknowns.append(
            "captured media set could not be proven complete from local "
            "or remote copies"
        )


def _descriptor_claims_capture(snapshot: Any) -> bool:
    """Return whether the catalog media descriptor records captured files."""
    descriptor = _media_descriptor(snapshot)
    if not descriptor:
        return False
    metadata = descriptor.get("metadata")
    if not isinstance(metadata, dict):
        return False
    if str(metadata.get("capture_status", "")).strip() == "captured":
        return True
    file_count = metadata.get("file_count")
    return (
        isinstance(file_count, int)
        and not isinstance(file_count, bool)
        and file_count > 0
    )


def _media_manifest_candidate_issues(
    snapshot: Any,
    payload: dict[str, Any],
) -> list[str]:
    """Return proven failures for one media manifest payload candidate.

    Applied to both local and remote candidates before either is accepted:
    the supported-version rule, the capture-state rule (a version-1 legacy
    manifest counts only when no catalog descriptor records captured files
    for this snapshot), and inventory reconciliation against the recorded
    capture counts and totals.
    """
    req_issues: list[str] = []
    manifest_version = payload.get("manifest_version")
    if (
        not isinstance(manifest_version, int)
        or isinstance(manifest_version, bool)
        or manifest_version not in _primitives._SUPPORTED_BACKUP_MANIFEST_VERSIONS
    ):
        shown_version = (
            manifest_version
            if isinstance(manifest_version, int)
            and not isinstance(manifest_version, bool)
            else "unknown"
        )
        return [
            f"captured media set: media manifest version is '{shown_version}' "
            "instead of a supported version"
        ]
    capture = payload.get("capture")
    if not isinstance(capture, dict):
        if manifest_version >= _primitives._BACKUP_MANIFEST_VERSION_WITH_MEDIA or (
            _descriptor_claims_capture(snapshot)
        ):
            req_issues.append(
                "captured media set: media manifest records no complete "
                "captured media set"
            )
        return req_issues
    capture_status = str(capture.get("status", "")).strip()
    if capture_status not in {"empty", "captured"}:
        req_issues.append(
            f"captured media set: media capture status is "
            f"'{capture_status or 'unknown'}' instead of 'captured'"
        )
        return req_issues
    if capture_status == "empty" and payload.get("inventory"):
        req_issues.append(
            "captured media set: empty capture does not account for its inventory"
        )
        return req_issues
    entries = _captured_media_entries(payload, req_issues)
    if entries is None:
        return req_issues
    _captured_media_reconciles(snapshot, payload, entries, req_issues)
    for entry, relative_path in entries:
        if not str(entry.get("snapshot_checksum_sha256", "")).strip():
            req_issues.append(
                f"captured media set: captured media file records no "
                f"checksum: {relative_path}"
            )
    return req_issues


def _classify_snapshot_media(
    snapshot: Any,
    media_payload: dict[str, Any] | None,
    *,
    remote_reader: Any,
    issues: list[str],
    unknowns: list[str],
) -> None:
    """Route captured-media problems to proven/unknown buckets.

    ``media_payload`` is the manifest the sidecar classification already
    loaded (locally or through the remote reader); when it is missing the
    sidecar routing has already bucketed the manifest itself, and a legacy
    snapshot without a media manifest stays database-only here.
    """
    if media_payload is None:
        return
    manifest_version = media_payload.get("manifest_version")
    if (
        not isinstance(manifest_version, int)
        or isinstance(manifest_version, bool)
        or manifest_version not in _primitives._SUPPORTED_BACKUP_MANIFEST_VERSIONS
    ):
        shown_version = (
            manifest_version
            if isinstance(manifest_version, int)
            and not isinstance(manifest_version, bool)
            else "unknown"
        )
        issues.append(
            f"captured media set: media manifest version is '{shown_version}' "
            "instead of a supported version"
        )
        return
    capture = media_payload.get("capture")
    if not isinstance(capture, dict):
        if manifest_version >= _primitives._BACKUP_MANIFEST_VERSION_WITH_MEDIA or (
            _descriptor_claims_capture(snapshot)
        ):
            issues.append(
                "captured media set: media manifest records no complete "
                "captured media set"
            )
        return
    capture_status = str(capture.get("status", "")).strip()
    if capture_status == "empty":
        if media_payload.get("inventory"):
            issues.append(
                "captured media set: empty capture does not account for its inventory"
            )
            return
        _captured_media_reconciles(snapshot, media_payload, [], issues)
        return
    if capture_status != "captured":
        issues.append(
            f"captured media set: media capture status is "
            f"'{capture_status or 'unknown'}' instead of 'captured'"
        )
        return
    _classify_captured_media_files(
        snapshot,
        media_payload,
        remote_reader=remote_reader,
        issues=issues,
        unknowns=unknowns,
    )
