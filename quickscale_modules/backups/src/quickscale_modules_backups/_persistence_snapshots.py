"""Snapshot operations for the backups persistence provider.

Split out of ``persistence`` so the provider module stays within the
quality gate's file-length ceiling; ``_BackupArtifactPersistenceProvider``
inherits this mixin, so every method keeps its provider home.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from django.db.models import Q

_SNAPSHOT_LOCATOR_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _artifact_is_recoverable(artifact: Any) -> bool:
    """Return whether one artifact's dump bytes are still reachable.

    A remote key counts without materializing the object; a local-only
    artifact counts only while its local dump file exists.  An interrupted
    prune that removed storage before its first tombstone leaves neither,
    so the row cannot prove a surviving recovery point.  A permission
    failure while stating the local dump propagates instead of reading as
    absence, so an inaccessible copy is never mistaken for a gone one.
    """
    if str(getattr(artifact, "remote_key", "") or "").strip():
        return True
    local_path = str(getattr(artifact, "local_path", "") or "").strip()
    if not local_path:
        return False
    try:
        return stat.S_ISREG(os.stat(local_path).st_mode)
    except FileNotFoundError, NotADirectoryError:
        return False


def _artifact_local_checksum_state(artifact: Any) -> str:
    """Classify reachable local bytes against the recorded checksum.

    Returns ``"match"`` or ``"mismatch"`` only when the recorded checksum
    and a readable local dump both exist; every other shape (remote-only,
    unrecorded checksum, missing or unreadable local dump) is
    ``"unproven"`` because it carries no evidence about the archive bytes.
    """
    recorded = str(getattr(artifact, "checksum_sha256", "") or "").strip().lower()
    if not recorded:
        return "unproven"
    local_path = str(getattr(artifact, "local_path", "") or "").strip()
    if not local_path:
        return "unproven"
    path = Path(local_path)
    if not path.is_file():
        return "unproven"
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return "unproven"
    return "match" if digest.hexdigest() == recorded else "mismatch"


def _artifact_retention_tier(artifact: Any) -> int | None:
    """Return the retention tier for one artifact, or ``None`` if condemned.

    Tier 1 is a verified recovery point: a ready, validated or restored
    dump, or a failed dump whose reachable local bytes recompute to the
    recorded checksum. Tier 2 is an unverified failed dump that no
    reachable copy proves corrupt (remote-only, unrecorded checksum,
    unreadable, or a local mismatch with a remote copy still present).
    Selectors search tier 1 newest-first and fall back to tier 2 only
    when no tier 1 candidate exists, so an unverified newer dump can
    never displace a verified older one. A failed dump is condemned
    (``None``) only when its local bytes mismatch and no remote copy
    remains.
    """
    status = str(getattr(artifact, "status", ""))
    if status in ("ready", "validated", "restored"):
        return 1
    if status != "failed":
        return None
    checksum_state = _artifact_local_checksum_state(artifact)
    if checksum_state == "match":
        return 1
    if (
        checksum_state == "mismatch"
        and not str(getattr(artifact, "remote_key", "") or "").strip()
    ):
        return None
    return 2


class _SnapshotPersistenceMixin:
    """Snapshot CRUD and selection over ``BackupSnapshot`` rows."""

    def get_authoritative_snapshot_for_artifact(
        self,
        artifact: Any,
    ) -> Any | None:
        """Return the linked snapshot for a dump artifact if one exists."""
        from quickscale_modules_backups.models import BackupSnapshot

        try:
            return artifact.authoritative_snapshot  # reverse relation
        except BackupSnapshot.DoesNotExist:
            return None

    def get_backup_snapshot(self, snapshot_id: str) -> Any:
        """Return one stored snapshot by snapshot_id with authoritative_dump."""
        from quickscale_modules_backups.models import BackupSnapshot
        from quickscale_core.runtime import (
            BackupConfigurationError,
            BackupLookupError,
        )

        normalized_snapshot_id = snapshot_id.strip()
        if not normalized_snapshot_id:
            raise BackupConfigurationError("snapshot_id cannot be blank")
        if not _SNAPSHOT_LOCATOR_PATTERN.fullmatch(normalized_snapshot_id):
            raise BackupConfigurationError(
                "snapshot_id is not a valid snapshot locator; use the stored "
                "snapshot id."
            )

        try:
            return BackupSnapshot.objects.select_related("authoritative_dump").get(
                snapshot_id=normalized_snapshot_id
            )
        except BackupSnapshot.DoesNotExist as exc:
            raise BackupLookupError(
                f"Backup snapshot not found: {normalized_snapshot_id}"
            ) from exc

    def create_snapshot(self, **kwargs: Any) -> Any:
        """Create and return a new BackupSnapshot row."""
        from quickscale_modules_backups.models import BackupSnapshot

        return BackupSnapshot.objects.create(**kwargs)

    def save_snapshot(self, snapshot: Any, update_fields: list[str]) -> None:
        """Persist changes to one backup snapshot row."""
        snapshot.save(update_fields=update_fields)

    def refresh_snapshot(self, snapshot: Any) -> None:
        """Refresh a snapshot instance from the database."""
        snapshot.refresh_from_db()

    def iter_expired_snapshots(self, cutoff: datetime) -> Iterator[Any]:
        """Yield expired snapshots that have not yet been deleted.

        A snapshot already recorded deleted whose linked artifact is still
        live is a split pair from an interrupted prune, with storage
        cleanup possibly still pending; it is yielded again so the retry
        can complete storage deletion and reconcile the artifact tombstone.
        """
        from quickscale_modules_backups.models import BackupArtifact, BackupSnapshot

        yield from BackupSnapshot.objects.filter(
            Q(created_at__lt=cutoff) & ~Q(status=BackupSnapshot.Status.DELETED)
            | Q(
                status=BackupSnapshot.Status.DELETED,
                authoritative_dump__isnull=False,
                authoritative_dump__deleted_at__isnull=True,
            )
            & ~Q(authoritative_dump__status=BackupArtifact.Status.DELETED)
        )

    def iter_retained_snapshots(self) -> Iterator[Any]:
        """Yield every snapshot whose report is retained in the catalog.

        Deleted snapshots and deleted authoritative dumps are excluded.  A
        pending or failed capture without a dump is not a report and is
        skipped; a ready snapshot without its dump is yielded so the report
        reader can refuse it instead of silently omitting a recorded purge.
        """
        from quickscale_modules_backups.models import BackupArtifact, BackupSnapshot

        snapshots = (
            BackupSnapshot.objects.select_related("authoritative_dump")
            .filter(
                Q(authoritative_dump__isnull=True)
                | (
                    Q(authoritative_dump__deleted_at__isnull=True)
                    & ~Q(authoritative_dump__status=BackupArtifact.Status.DELETED)
                )
            )
            .exclude(status=BackupSnapshot.Status.DELETED)
            .order_by("created_at", "pk")
        )
        for snapshot in snapshots:
            if (
                snapshot.authoritative_dump is None
                and snapshot.status != BackupSnapshot.Status.READY
            ):
                continue
            yield snapshot

    def get_newest_live_snapshot(
        self,
        snapshot_predicate: Any = None,
    ) -> Any | None:
        """Return the newest complete snapshot that counts as a recovery point.

        A ready snapshot whose dump storage is already gone (an interruption
        before its tombstone) is not a recovery point; selection falls
        through to the newest snapshot with recoverable storage. Verified
        tier-1 dumps are searched before unverified tier-2 dumps, so a
        newer unverified failed dump never displaces an older verified
        snapshot.
        """
        from quickscale_modules_backups.models import BackupArtifact, BackupSnapshot

        candidates = BackupSnapshot.objects.filter(
            authoritative_dump__isnull=False,
            authoritative_dump__deleted_at__isnull=True,
            authoritative_dump__status__in=[
                BackupArtifact.Status.READY,
                BackupArtifact.Status.VALIDATED,
                BackupArtifact.Status.RESTORED,
                BackupArtifact.Status.FAILED,
            ],
            status=BackupSnapshot.Status.READY,
        ).order_by("-created_at", "-pk")
        for tier in (1, 2):
            for candidate in candidates:
                if snapshot_predicate is not None and snapshot_predicate(candidate):
                    continue
                if _artifact_retention_tier(candidate.authoritative_dump) != tier:
                    continue
                if _artifact_is_recoverable(candidate.authoritative_dump):
                    return candidate
        return None
