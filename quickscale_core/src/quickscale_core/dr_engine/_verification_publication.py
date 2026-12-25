"""Serialized publication boundary for snapshot verification reports.

Owns the per-sidecar append lock, the absent/remote-only/unreadable
evidence classification shared by append and capture, and descriptor
saves that must not clobber a concurrent verification append.
"""

from __future__ import annotations

import fcntl
import os
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Any

import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine.persistence as _persistence
from quickscale_core.dr_engine._errors import BackupError, BackupSidecarNotFoundError
from quickscale_core.dr_engine._paths import _snapshot_sidecar_path


@contextmanager
def _snapshot_sidecar_append_lock(
    snapshot: Any,
    filename: str,
) -> Iterator[None]:
    """Hold the exclusive append lock for one snapshot sidecar.

    A blocking flock on a stable lock file outside the snapshot root
    serializes the whole read-modify-write append cycle across processes.
    The lock file lives beside the root, never inside it, so deleting and
    recreating the root (failed capture cleanup, then resume) cannot split
    appenders across two lock inodes; the file is never unlinked while
    contended.  Preparation and acquisition failures raise ``BackupError``
    so callers classify them through the ordinary backup failure path
    instead of a raw ``OSError``.
    """
    local_path = _snapshot_sidecar_path(snapshot, filename)
    snapshot_root = local_path.parent
    lock_directory = snapshot_root.parent
    identity = str(getattr(snapshot, "snapshot_id", "") or snapshot_root.name)
    lock_path = lock_directory / f".{identity}-{filename}.lock"
    try:
        _primitives._ensure_private_directory(lock_directory)
        descriptor = os.open(
            lock_path,
            os.O_CREAT | os.O_RDWR,
            _primitives._PRIVATE_FILE_MODE,
        )
    except OSError as exc:
        raise BackupError(
            f"Unable to lock snapshot sidecar '{filename}': {exc}"
        ) from exc
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
        except OSError as exc:
            raise BackupError(
                f"Unable to lock snapshot sidecar '{filename}': {exc}"
            ) from exc
        yield
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(descriptor)


def _snapshot_sidecar_descriptor(snapshot: Any, filename: str) -> dict[str, Any] | None:
    """Return a copy of one recorded sidecar descriptor, if any."""
    descriptors = getattr(snapshot, "child_descriptors_json", None)
    if not isinstance(descriptors, dict):
        return None
    sidecars = descriptors.get("sidecars")
    if not isinstance(sidecars, dict):
        return None
    descriptor = sidecars.get(filename)
    return deepcopy(descriptor) if isinstance(descriptor, dict) else None


def _recorded_sidecar_remote_key(snapshot: Any, filename: str) -> str:
    """Return the remote key recorded for one sidecar, if any."""
    descriptor = _snapshot_sidecar_descriptor(snapshot, filename)
    if descriptor is None:
        return ""
    return str(descriptor.get("remote_key", "")).strip()


def _existing_verification_evidence(
    snapshot: Any,
    filename: str,
    recorded_remote_key: str | None = None,
    recorded_descriptor: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, BackupError | None]:
    """Classify existing verification evidence before an append or recapture.

    Returns the readable payload, or ``(None, None)`` only when the sidecar
    is genuinely absent with no recorded generation.  A recorded
    private-remote copy or local generation without a local file, an
    unreadable local file, and a missing or malformed ``reports`` field all
    return an error instead so callers refuse rather than publish over the
    only surviving history.
    """
    import quickscale_core.dr_engine._sidecar as _sidecar

    try:
        payload = _sidecar._load_snapshot_sidecar_payload(snapshot, filename)
    except BackupSidecarNotFoundError:
        recorded_key = (
            recorded_remote_key
            if recorded_remote_key is not None
            else _recorded_sidecar_remote_key(snapshot, filename)
        )
        if recorded_key:
            return None, BackupError(
                f"Snapshot sidecar '{filename}' is missing locally but a "
                "private-remote copy is recorded; restore the local copy "
                "before appending verification reports"
            )
        descriptor = (
            recorded_descriptor
            if recorded_descriptor is not None
            else _snapshot_sidecar_descriptor(snapshot, filename)
        )
        if (
            descriptor is not None
            and str(descriptor.get("checksum_sha256", "")).strip()
        ):
            return None, BackupError(
                f"Snapshot sidecar '{filename}' is missing locally but a "
                "recorded local generation exists; restore the local copy "
                "before appending verification reports"
            )
        return None, None
    except BackupError as exc:
        return None, exc
    if not isinstance(payload.get("reports"), list):
        return None, BackupError(
            f"Snapshot sidecar '{filename}' has malformed 'reports' evidence; "
            "refusing to append over unreadable evidence"
        )
    return payload, None


def _splice_current_verification_descriptor(
    snapshot: Any,
    child_descriptors_json: dict[str, Any],
    baseline: dict[str, Any] | None,
    verify_live: bool = True,
) -> None:
    """Adopt the catalog's latest verification descriptor into outgoing descriptors.

    The caller holds the append lock.  When the recorded descriptor changed
    since the baseline was read under that lock, a concurrent verification
    append committed it and the outgoing document must carry that
    generation, not capture's earlier computation.
    """
    # Capture records the generation it read under the lock on the snapshot;
    # that generation, when present, supersedes the entry baseline.
    if hasattr(snapshot, "_capture_verification_baseline"):
        baseline = snapshot._capture_verification_baseline
    filename = _primitives._PROMOTION_VERIFICATION_FILENAME
    current = _current_snapshot_descriptor(snapshot, filename)
    if current != baseline:
        sidecars = child_descriptors_json.get("sidecars")
        if not isinstance(sidecars, dict):
            sidecars = {}
            child_descriptors_json["sidecars"] = sidecars
        if current is None:
            sidecars.pop(filename, None)
        else:
            sidecars[filename] = current
    if verify_live:
        _verify_committed_descriptor_matches_live_report(
            snapshot, child_descriptors_json
        )


def _current_snapshot_descriptor(
    snapshot: Any,
    filename: str,
) -> dict[str, Any] | None:
    """Read the catalog's current descriptor through the persistence port."""
    snapshot_id = getattr(snapshot, "snapshot_id", None)
    if snapshot_id:
        import quickscale_core.dr_engine._state as _state

        try:
            current_snapshot = _state.get_backup_snapshot(snapshot_id)
        except _primitives.BackupLookupError:
            current_snapshot = snapshot
        return _snapshot_sidecar_descriptor(current_snapshot, filename)
    return _snapshot_sidecar_descriptor(snapshot, filename)


def _read_verification_baseline_under_lock(
    snapshot: Any,
    filename: str,
    append_stack: ExitStack,
) -> tuple[dict[str, Any] | None, str]:
    """Enter the append lock and read the catalog generation under it.

    The caller keeps the returned baseline before classifying existing
    evidence, so a classification failure still builds its failure
    descriptor from this generation.
    """
    append_stack.enter_context(_snapshot_sidecar_append_lock(snapshot, filename))
    verification_baseline = _current_snapshot_descriptor(snapshot, filename)
    baseline_remote_key = (
        str(verification_baseline.get("remote_key", "")).strip()
        if verification_baseline
        else ""
    )
    return verification_baseline, baseline_remote_key


def _verify_committed_descriptor_matches_live_report(
    snapshot: Any,
    child_descriptors_json: dict[str, Any],
) -> None:
    """Refuse to commit a ready descriptor that the live report no longer matches."""
    sidecars = child_descriptors_json.get("sidecars")
    if not isinstance(sidecars, dict):
        return
    filename = _primitives._PROMOTION_VERIFICATION_FILENAME
    descriptor = sidecars.get(filename)
    if not isinstance(descriptor, dict):
        return
    if descriptor.get("status") != "ready" or not descriptor.get("checksum_sha256"):
        return
    live_path = _snapshot_sidecar_path(snapshot, filename)
    live_matches = live_path.is_file() and _primitives._compute_sha256(
        live_path
    ) == str(descriptor["checksum_sha256"])
    if live_matches and descriptor.get("size_bytes") is not None:
        live_matches = live_path.stat().st_size == descriptor["size_bytes"]
    if not live_matches:
        raise BackupError(
            f"Snapshot sidecar '{filename}' changed during capture; "
            "refusing to commit a stale descriptor"
        )


def _verification_lock_applies(snapshot: Any) -> bool:
    """Return whether the snapshot root exists for append-lock coordination."""
    return Path(str(getattr(snapshot, "local_root_path", "") or "")).is_dir()


def _enter_verification_lock(snapshot: Any, filename: str) -> ExitStack | None:
    """Enter the append lock when applicable, or return None to proceed unlocked.

    When the lock applies but cannot be acquired, the classified
    ``BackupError`` propagates and the caller fails without saving: an
    unlocked full-document save could replace a rival append's committed
    descriptor, so preservation requires either the lock or no write.
    """
    if not _verification_lock_applies(snapshot):
        return None
    stack = ExitStack()
    stack.enter_context(_snapshot_sidecar_append_lock(snapshot, filename))
    return stack


def _save_snapshot_preserving_verification_descriptor(
    snapshot: Any,
    child_descriptors_json: dict[str, Any],
    baseline: dict[str, Any] | None,
    update_fields: list[str],
    verify_live: bool = True,
) -> None:
    """Save capture descriptors without clobbering a concurrent verification append."""
    try:
        stack = _enter_verification_lock(
            snapshot,
            _primitives._PROMOTION_VERIFICATION_FILENAME,
        )
    except BackupError:
        # A lock failure must not strand a just-created dump: when this
        # save links the authoritative dump, commit only the link fields
        # and leave the catalog descriptor document untouched in the
        # database.  Every other save fails explicitly without writing.
        if "authoritative_dump" in update_fields:
            snapshot.child_descriptors_json = child_descriptors_json
            _persistence.save_snapshot(
                snapshot,
                update_fields=[
                    field
                    for field in update_fields
                    if field != "child_descriptors_json"
                ],
            )
            return
        raise
    try:
        if stack is not None:
            _splice_current_verification_descriptor(
                snapshot,
                child_descriptors_json,
                baseline,
                verify_live=verify_live,
            )
        snapshot.child_descriptors_json = child_descriptors_json
        _persistence.save_snapshot(snapshot, update_fields=update_fields)
    finally:
        if stack is not None:
            stack.close()


def _mark_snapshot_failed_preserving_verification(
    snapshot: Any,
    child_descriptors_json: dict[str, Any],
    baseline: dict[str, Any] | None,
    failure_note: str,
) -> None:
    """Mark capture failed under the append lock with the latest verification descriptor."""
    import quickscale_core.dr_engine._state as _state

    stack = _enter_verification_lock(
        snapshot,
        _primitives._PROMOTION_VERIFICATION_FILENAME,
    )
    try:
        if stack is not None:
            # Marking failed must always proceed on the retryable path;
            # the final capture save performs the live-descriptor check.
            _splice_current_verification_descriptor(
                snapshot,
                child_descriptors_json,
                baseline,
                verify_live=False,
            )
        _state._mark_snapshot_failed(
            snapshot,
            failure_note=failure_note,
            child_descriptors_json=child_descriptors_json,
        )
    finally:
        if stack is not None:
            stack.close()


def _commit_capture_outcome(
    artifact: Any,
    snapshot: Any,
    child_descriptors_json: dict[str, Any],
    verification_baseline: dict[str, Any] | None,
    sidecar_failures: list[str],
    previous_failure_note: str,
) -> None:
    """Decide and persist capture readiness under the append lock.

    The decision reads the final spliced descriptors: a rival append that
    committed a failed verification descriptor in the gap after sidecar
    capture must not let this capture mark the snapshot ready, because
    retention keeps only the newest complete point.
    """
    import quickscale_core.dr_engine._state as _state

    capture_lock_stack = _enter_verification_lock(
        snapshot,
        _primitives._PROMOTION_VERIFICATION_FILENAME,
    )
    try:
        if capture_lock_stack is not None:
            _splice_current_verification_descriptor(
                snapshot,
                child_descriptors_json,
                verification_baseline,
            )
        outgoing_sidecars = child_descriptors_json.get("sidecars")
        verification_descriptor = (
            outgoing_sidecars.get(_primitives._PROMOTION_VERIFICATION_FILENAME)
            if isinstance(outgoing_sidecars, dict)
            else None
        )
        outcome_failures = list(sidecar_failures)
        if (
            isinstance(verification_descriptor, dict)
            and verification_descriptor.get("status") != "ready"
            and not outcome_failures
        ):
            descriptor_error = str(verification_descriptor.get("error", "")).strip()
            outcome_failures = [
                f"{_primitives._PROMOTION_VERIFICATION_FILENAME}: verification "
                f"descriptor status is '{verification_descriptor.get('status', '')}'"
                + (f": {descriptor_error}" if descriptor_error else "")
            ]
        snapshot.child_descriptors_json = child_descriptors_json
        if outcome_failures:
            failure_note = "snapshot sidecar capture failed: " + "; ".join(
                outcome_failures
            )
            snapshot.status = "failed"
            snapshot.failure_note = failure_note
            _persistence.save_snapshot(
                snapshot,
                update_fields=[
                    "child_descriptors_json",
                    "status",
                    "failure_note",
                    "updated_at",
                ],
            )
            _state._persist_snapshot_metadata_on_artifact(
                artifact,
                snapshot,
                note=failure_note,
            )
        else:
            snapshot.status = "ready"
            if artifact.status != "ready":
                artifact.status = "ready"
                _persistence.save_artifact(
                    artifact, update_fields=["status", "updated_at"]
                )
            snapshot.failure_note = ""
            _persistence.save_snapshot(
                snapshot,
                update_fields=[
                    "child_descriptors_json",
                    "status",
                    "failure_note",
                    "updated_at",
                ],
            )
            snapshot._capture_ready_committed = True
            cleared_previous_note = _state._clear_appended_artifact_note(
                artifact,
                previous_failure_note,
            )
            _state._persist_snapshot_metadata_on_artifact(artifact, snapshot)
            if cleared_previous_note:
                _persistence.save_artifact(
                    artifact, update_fields=["validation_notes", "updated_at"]
                )
    finally:
        if capture_lock_stack is not None:
            capture_lock_stack.close()
