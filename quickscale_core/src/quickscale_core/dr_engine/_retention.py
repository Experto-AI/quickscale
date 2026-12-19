"""Retained recovery points for prune: live slots and classifier replay."""

from __future__ import annotations


from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import quickscale_core.dr_engine._paths as _paths
import quickscale_core.dr_engine.persistence as _persistence
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine._restore_boundary as _restore_boundary
import quickscale_core.dr_engine._state as _state
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked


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


def _sidecar_generation_matches(snapshot: Any, filename: str, descriptor: Any) -> bool:
    """Return whether one local sidecar still matches its recorded generation.

    Publishing a sidecar atomically replaces its local bytes before the
    refreshed descriptor is saved, so an interruption in between leaves
    parseable newer bytes under a descriptor recorded for the previous
    generation.  Such bytes are not proof of the recorded snapshot: when
    the descriptor records a checksum, the local file must match it.
    Absent or unrecorded evidence is left to the classifier's routing.
    """
    if not isinstance(descriptor, dict):
        return True
    expected_checksum = str(descriptor.get("checksum_sha256", "") or "").strip().lower()
    if not expected_checksum:
        return True
    local_path_text = str(descriptor.get("local_path", "") or "").strip()
    local_path = (
        Path(local_path_text)
        if local_path_text
        else _paths._snapshot_sidecar_path(snapshot, filename)
    )
    try:
        if not local_path.is_file():
            return True
        expected_size = descriptor.get("size_bytes")
        if (
            isinstance(expected_size, int)
            and local_path.stat().st_size != expected_size
        ):
            return False
        return _primitives._compute_sha256(local_path) == expected_checksum
    except OSError:
        return False


def _sidecar_generations_reconciled(snapshot: Any) -> bool:
    """Return whether every recorded local sidecar matches its descriptor."""
    descriptors = getattr(snapshot, "child_descriptors_json", None)
    sidecars = descriptors.get("sidecars") if isinstance(descriptors, dict) else None
    if not isinstance(sidecars, dict):
        return True
    return all(
        _sidecar_generation_matches(snapshot, filename, sidecars.get(filename))
        for filename in _primitives._REQUIRED_SNAPSHOT_SIDECAR_FILENAMES
    )


@dataclass(frozen=True)
class _ClassifierRetainedRecoveryPoints:
    """Read-only retained-id replay using the completeness classifier."""

    snapshot_ids: frozenset[int]
    artifact_ids: frozenset[int]
    complete_snapshot_id: int | None
    examined_snapshot_count: int


def _get_retained_recovery_point_ids_by_classifier(
    remote_reader: Callable[[str], Any] | None = None,
) -> _ClassifierRetainedRecoveryPoints:
    """Replay both retention slots with a classifier-selected complete snapshot.

    Slot one is the newest snapshot the completeness classifier proves
    complete whose local sidecars still match their recorded descriptor
    generations, selected newest-first independently of the dump tiers
    the catalog selector applies; slot two is the artifact chosen by the
    unchanged tiered live-artifact selector, so a newer snapshot proven
    incomplete cannot displace the older complete point in slot one.
    This writes nothing; ``prune_expired_backups`` consumes it as
    additional exclusions alongside the existing retained points.
    """
    from quickscale_core.dr_engine import _completeness as _completeness_module

    newest_snapshot = None
    examined_snapshot_count = 0
    for snapshot in reversed(list(_persistence.iter_retained_snapshots())):
        if _restore_boundary.artifact_storage_owner_is_foreign(
            getattr(snapshot, "authoritative_dump", None)
        ):
            continue
        examined_snapshot_count += 1
        if _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=remote_reader
        ).status == "complete" and _sidecar_generations_reconciled(snapshot):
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
        examined_snapshot_count=examined_snapshot_count,
    )


def _snapshot_eligibility_is_unknown(
    snapshot: Any,
    *,
    remote_reader: Callable[[str], Any] | None = None,
) -> bool:
    """Return whether the classifier cannot prove the snapshot either way."""
    from quickscale_core.dr_engine import _completeness as _completeness_module

    return (
        _completeness_module.classify_snapshot_completeness(
            snapshot, remote_reader=remote_reader
        ).status
        == "unknown"
    )


def _snapshot_is_retained_at_final_recheck(
    snapshot: Any,
    *,
    remote_reader: Callable[[str], Any] | None = None,
) -> bool:
    """Return whether retention would keep one snapshot right now.

    Selection filtering alone is not the last word: evidence may have
    changed after selection (for example a newer capture's sidecar
    becoming proven incomplete during the pass, which makes this
    candidate the newest proven-complete point), and a candidate
    retention would now keep must not be tombstoned on the stale
    verdict.  Both retained sets are recomputed — the existing live
    points and the classifier replay — and either one keeps the
    snapshot, as do an unknown classification for the candidate
    itself and a candidate whose local sidecars no longer match their
    recorded descriptor generations.  Incomplete or unprovable newer
    snapshots are simply not
    classifier-selected, and when retained snapshots exist but none is
    proven complete, no safe fallback survives and the candidate is
    vetoed.  The
    snapshot is refreshed from the catalog first when it can be,
    following the direct-deletion path's stale-copy handling.
    Already-deleted snapshots stay exempt so a committed deletion's
    cleanup retry can finish.
    """
    refresh = getattr(snapshot, "refresh_from_db", None)
    if callable(refresh):
        try:
            refresh()
        except Exception:  # noqa: S110 - stale in-memory copy keeps prior state
            pass
    if str(getattr(snapshot, "status", "")) == "deleted":
        return False
    if _snapshot_eligibility_is_unknown(snapshot, remote_reader=remote_reader):
        return True
    if not _sidecar_generations_reconciled(snapshot):
        return True
    retained_snapshot_ids, _retained_artifact_ids = _get_retained_recovery_point_ids()
    if snapshot.pk in retained_snapshot_ids:
        return True
    replay = _get_retained_recovery_point_ids_by_classifier(remote_reader=remote_reader)
    if replay.complete_snapshot_id is None and replay.examined_snapshot_count > 0:
        return True
    return snapshot.pk in replay.snapshot_ids
