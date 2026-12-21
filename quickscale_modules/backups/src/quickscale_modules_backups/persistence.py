"""
Django-backed persistence providers for the DR persistence seam.

Implements ``BackupArtifactPersistence`` and ``BackupPolicyPersistence`` using
the backups module models.  Module-level singleton instances are registered
during ``AppConfig.ready()``.

Both providers cover all executable ORM lifecycle
edges: artifact CRUD, snapshot CRUD, and policy introspection.
"""

from __future__ import annotations

import subprocess as _subprocess_module
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from django.db import DatabaseError, transaction
from django.db.models import Q

if TYPE_CHECKING:
    pass

from quickscale_core.runtime import (
    BackupConfigurationError,
    BackupError,
    BackupRestoreBlocked,
    RestoreWarning,
)
from quickscale_modules_backups._persistence_trust import (
    _get_admin_uploaded_restore_artifact_trust_issue,
)
from quickscale_modules_backups._owner_probe import (
    _OWNER_PROBE_SNIPPET,
    owner_point_is_live_probe,
)
from quickscale_modules_backups._persistence_policy import (
    _BackupPolicyPersistenceProvider,
)
from quickscale_modules_backups._persistence_snapshots import (
    _artifact_is_recoverable,
    _artifact_retention_tier,
    _SnapshotPersistenceMixin,
)

# Lazy-imported to break the circular potential with orchestration;
# orchestration imports models at module level, so these are imported
# inside the methods that need them.
#   from quickscale_modules_backups.models import BackupArtifact, BackupPolicy

_POPEN = _subprocess_module.Popen

__all__ = [
    "artifact_persistence",
    "policy_persistence",
]


# ---------------------------------------------------------------------------
# Trust helpers (moved out of orchestration — only used by the provider)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Artifact persistence provider
# ---------------------------------------------------------------------------


class _BackupArtifactPersistenceProvider(_SnapshotPersistenceMixin):
    """Django-backed artifact persistence — queries ``BackupArtifact``.

    The artifact provider covers upload resolution to full
    artifact and snapshot CRUD, encapsulating all executable ORM lifecycle
    edges behind the provider seam.
    """

    # ------------------------------------------------------------------
    # Artifact operations
    # ------------------------------------------------------------------

    def get_backup_artifact(self, artifact_id: int) -> Any:
        """Return one backup artifact by primary key.

        Raises ``BackupError`` (via orchestration's get_backup_snapshot
        pattern) when not found.
        """
        from quickscale_modules_backups.models import BackupArtifact

        try:
            return BackupArtifact.objects.get(pk=artifact_id)
        except BackupArtifact.DoesNotExist as exc:
            from quickscale_core.runtime import BackupLookupError

            raise BackupLookupError(
                f"Backup artifact not found: {artifact_id}"
            ) from exc

    def get_backup_artifact_by_local_path(self, local_path: str) -> Any | None:
        """Return the newest artifact recorded at the same local file.

        The comparison is by resolved path on both sides: capture records
        the configured backup directory's spelling, which may contain
        ``..`` segments or symlinks the operator's spelling does not, and
        an exact-string match would miss the catalog row for the very
        file an interrupted prune left behind.
        """
        from quickscale_modules_backups.models import BackupArtifact

        requested = Path(local_path).expanduser().resolve()
        exact = (
            BackupArtifact.objects.filter(local_path__in={local_path, str(requested)})
            .order_by("-created_at", "-pk")
            .first()
        )
        if exact is not None:
            return exact
        # No basename prefilter: a catalog row may record the dump
        # through a renamed leaf symlink, so only the resolved-path
        # comparison below can prove (or exclude) each candidate.
        candidates = BackupArtifact.objects.all().order_by("-created_at", "-pk")
        for artifact in candidates:
            stored = str(artifact.local_path or "").strip()
            if not stored:
                continue
            try:
                resolved_stored = Path(stored).expanduser().resolve()
            except OSError, RuntimeError:
                continue
            if resolved_stored == requested:
                return artifact
        return None

    def has_pending_tombstone(self, *, since: datetime | None) -> bool:
        """Return whether a post-*since* deletion tombstone is still pending."""
        from quickscale_modules_backups.models import BackupArtifact, BackupSnapshot

        snapshots = BackupSnapshot.objects.all()
        if since is not None:
            snapshots = snapshots.exclude(updated_at__lte=since)
        # A deleted snapshot whose dump row is gone was completed by the
        # admin delete route (which hard-deletes the artifact and leaves
        # the link null); only a still-present, not-yet-deleted dump
        # marks cleanup as pending.
        pending_snapshots = snapshots.filter(
            status=BackupSnapshot.Status.DELETED,
            authoritative_dump__isnull=False,
            authoritative_dump__deleted_at__isnull=True,
        )
        if pending_snapshots.exists():
            return True
        artifacts = BackupArtifact.objects.all()
        if since is not None:
            artifacts = artifacts.exclude(updated_at__lte=since)
        return artifacts.filter(metadata_json__storage_cleanup_pending=True).exists()

    def capture_rollback_pins(self) -> dict[str, tuple[datetime, str] | None]:
        """Return every snapshot's pin state by snapshot id.

        Cleared pins are recorded as ``None`` so reapplying the captured
        state also undoes an archive-resurrected pin after a committed
        unpin, not only drops pins the archive never had.
        """
        from quickscale_modules_backups.models import BackupSnapshot

        pins: dict[str, tuple[datetime, str] | None] = {}
        rows = BackupSnapshot.objects.values_list(
            "snapshot_id", "rollback_pin_expires_at", "rollback_pin_reason"
        )
        for snapshot_id, expires_at, reason in rows:
            pins[str(snapshot_id)] = (
                (expires_at, str(reason or "")) if expires_at is not None else None
            )
        return pins

    def reapply_rollback_pins(
        self, pins: dict[str, tuple[datetime, str] | None]
    ) -> None:
        """Restore captured pin state onto snapshots present after a restore."""
        from quickscale_modules_backups.models import BackupSnapshot

        for snapshot_id, pin in pins.items():
            expires_at, reason = pin if pin is not None else (None, "")
            BackupSnapshot.objects.filter(snapshot_id=snapshot_id).update(
                rollback_pin_expires_at=expires_at,
                rollback_pin_reason=reason,
            )

    def resolve_admin_uploaded_restore_artifact(
        self,
        checksum_sha256: str,
        size_bytes: int,
    ) -> Any:
        """Resolve one upload fingerprint to a trusted persisted backup artifact.

        Implements the same trust chain as the original orchestration-level
        ``_resolve_admin_uploaded_restore_artifact``: normalizes the checksum,
        filters candidates by checksum + size, applies full-backup-contract
        trust checks, and returns a single trusted ``BackupArtifact`` or raises
        ``BackupRestoreBlocked``.

        Returns
        -------
        BackupArtifact
            The single trusted artifact matching the upload fingerprint.

        Raises
        ------
        BackupRestoreBlocked
            When no match, ambiguous match, or trust validation fails.
        """
        from quickscale_modules_backups.models import BackupArtifact

        normalized_checksum = checksum_sha256.strip().lower()
        if not normalized_checksum:
            raise BackupRestoreBlocked(
                "Restore blocked because the uploaded backup file checksum "
                "could not be determined."
            )
        if size_bytes < 1:
            raise BackupRestoreBlocked(
                "Restore blocked because the uploaded backup file is empty."
            )

        candidates = list(
            BackupArtifact.objects.filter(
                checksum_sha256=normalized_checksum,
                size_bytes=size_bytes,
            )
            .select_related("authoritative_snapshot")
            .order_by("pk")
        )
        if not candidates:
            raise BackupRestoreBlocked(
                "Restore blocked because the uploaded backup file does not "
                "match any recorded authoritative backup artifact."
            )

        trusted_candidates: list[Any] = []
        trust_issues: list[str] = []
        for candidate in candidates:
            trust_issue = _get_admin_uploaded_restore_artifact_trust_issue(candidate)
            if trust_issue is None:
                trusted_candidates.append(candidate)
                continue
            trust_issues.append(trust_issue)

        if not trusted_candidates:
            issue_message = (
                trust_issues[0]
                if trust_issues
                else "no trusted metadata match was available"
            )
            raise BackupRestoreBlocked(
                "Restore blocked because the uploaded backup file could not "
                "be resolved to a trusted authoritative backup artifact: "
                f"{issue_message}."
            )

        if len(trusted_candidates) > 1:
            raise BackupRestoreBlocked(
                "Restore blocked because the uploaded backup file matches "
                "multiple trusted authoritative backup artifacts."
            )

        return trusted_candidates[0]

    def create_artifact(self, **kwargs: Any) -> Any:
        """Create and return a new BackupArtifact row."""
        from quickscale_modules_backups.models import BackupArtifact

        return BackupArtifact.objects.create(**kwargs)

    def record_artifact_validation(
        self,
        artifact: Any,
        *,
        status: str,
        validated_at: datetime,
        validation_notes: str,
        expected_status: str,
        expected_restore_started_at: datetime | None,
    ) -> None:
        """Record one checked validation outcome on a backup artifact row.

        Allowed validation metadata is ``validated_at`` and ``validation_notes``.
        The conditional update transitions ``status`` to ``validated`` or
        ``failed`` only while the row still matches the pre-check
        ``expected_status`` and the observed restore claim identity
        ``expected_restore_started_at``.  An active ``restoring`` claim's
        ``status``, ``restore_started_at`` and ``restore_error`` are never
        changed, and an intervening claim's terminal outcome is preserved.  A
        status outcome that loses the race refreshes the artifact, records only
        the permitted validation metadata with the claim fields preserved, and
        raises ``BackupError``.
        """
        from quickscale_modules_backups.models import BackupArtifact

        if status not in (
            BackupArtifact.Status.VALIDATED,
            BackupArtifact.Status.FAILED,
        ):
            raise BackupConfigurationError(
                f"Unsupported backup artifact validation status: {status!r}."
            )
        eligible_expected_statuses = (
            BackupArtifact.Status.READY,
            BackupArtifact.Status.VALIDATED,
            BackupArtifact.Status.FAILED,
            BackupArtifact.Status.RESTORED,
        )
        if expected_status not in eligible_expected_statuses:
            raise BackupConfigurationError(
                "Backup artifact validation requires an eligible pre-validation "
                f"status, not {expected_status!r}."
            )

        updated = BackupArtifact.objects.filter(
            pk=artifact.pk,
            status=expected_status,
            restore_started_at=expected_restore_started_at,
        ).update(
            status=status,
            validated_at=validated_at,
            validation_notes=validation_notes,
            updated_at=validated_at,
        )
        if updated:
            artifact.status = status
            artifact.validated_at = validated_at
            artifact.validation_notes = validation_notes
            artifact.updated_at = validated_at
            return

        try:
            artifact.refresh_from_db()
        except BackupArtifact.DoesNotExist as exc:
            raise BackupError(
                "Backup artifact validation could not be recorded because the "
                "artifact no longer exists."
            ) from exc
        BackupArtifact.objects.filter(pk=artifact.pk).update(
            validated_at=validated_at,
            validation_notes=validation_notes,
        )
        artifact.validated_at = validated_at
        artifact.validation_notes = validation_notes
        raise BackupError(
            "Backup artifact validation could not record its status because "
            "the artifact's status or restore claim changed while validation "
            "was running; only the validation metadata was recorded."
        )

    def save_artifact(self, artifact: Any, update_fields: list[str]) -> None:
        """Persist changes to one backup artifact row."""
        artifact.save(update_fields=update_fields)

    def update_artifact_after_restore(
        self,
        artifact: Any,
        restored_at: datetime,
        *,
        snapshot: Any = None,
        metadata_updates: dict[str, Any] | None = None,
    ) -> tuple[RestoreWarning, ...]:
        """Re-record one restored artifact and relink its snapshot.

        ``pg_restore`` replaces the database with a dump taken before the
        artifact row existed, so the row is recreated through the restored
        database's identity sequence and the snapshot row is relinked.
        *metadata_updates* are merged into the capture metadata so a
        request-specific restore decision survives the replacement.
        Metadata failures raise a visible ``BackupError``; they are never
        downgraded to a warning on a successful restore.
        """
        from quickscale_modules_backups.models import BackupArtifact

        try:
            with transaction.atomic():
                restored_artifact = self._recreate_restored_artifact(
                    artifact,
                    restored_at,
                    metadata_updates=metadata_updates,
                )
                self._relink_restored_snapshot(restored_artifact, snapshot)
        except DatabaseError as exc:
            raise BackupError(
                "Restore executed, but the backup artifact and snapshot metadata "
                "could not be persisted in the restored database: "
                f"{exc}"
            ) from exc

        artifact.status = BackupArtifact.Status.RESTORED
        artifact.restored_at = restored_at
        return ()

    def _recreate_restored_artifact(
        self,
        artifact: Any,
        restored_at: datetime,
        *,
        metadata_updates: dict[str, Any] | None = None,
    ) -> Any:
        """Re-record the restored artifact and return its row.

        A missing row is inserted through the restored database's own identity
        sequence, so the next ordinary backup insert cannot reuse the
        artifact's former key after a dump.  An existing row at the artifact's
        key is updated only when its ``(filename, checksum_sha256)`` identity
        matches: a divergent or rekeyed catalog can otherwise carry a different
        capture at that key, and this writer must never overwrite it.
        """
        from django.contrib.auth import get_user_model
        from quickscale_modules_backups.models import BackupArtifact

        initiated_by_id = getattr(artifact, "initiated_by_id", None)
        if (
            initiated_by_id is not None
            and not get_user_model()
            ._default_manager.filter(pk=initiated_by_id)
            .exists()
        ):
            initiated_by_id = None

        metadata_json = dict(artifact.metadata_json or {})
        if metadata_updates:
            metadata_json.update(metadata_updates)

        values = {
            "filename": artifact.filename,
            "storage_target": artifact.storage_target,
            "local_path": artifact.local_path or "",
            "remote_key": artifact.remote_key or "",
            "remote_bucket_name": artifact.remote_bucket_name or "",
            "remote_endpoint_url": artifact.remote_endpoint_url or "",
            "remote_region_name": artifact.remote_region_name or "",
            "checksum_sha256": artifact.checksum_sha256,
            "size_bytes": artifact.size_bytes or 0,
            "backup_format": artifact.backup_format,
            "restore_scope": artifact.restore_scope,
            "database_engine": artifact.database_engine,
            "database_name": artifact.database_name or "",
            "database_server_major": artifact.database_server_major,
            "dump_client_major": artifact.dump_client_major,
            "metadata_json": metadata_json,
            "status": BackupArtifact.Status.RESTORED,
            "trigger": artifact.trigger or "manual",
            "initiated_by_id": initiated_by_id,
            "validation_notes": artifact.validation_notes or "",
            "validated_at": artifact.validated_at,
            "restore_started_at": artifact.restore_started_at,
            "restore_error": "",
            "restored_at": restored_at,
            "deleted_at": artifact.deleted_at,
            "updated_at": restored_at,
        }
        existing = BackupArtifact.objects.filter(pk=artifact.pk).first()
        if existing is not None:
            if (
                existing.filename != artifact.filename
                or existing.checksum_sha256 != artifact.checksum_sha256
            ):
                raise BackupError(
                    "Restore executed, but the restored database's backup catalog "
                    f"row {artifact.pk} is a different capture "
                    f"({existing.filename!r}, checksum {existing.checksum_sha256!r}) "
                    f"than the restored artifact ({artifact.filename!r}, checksum "
                    f"{artifact.checksum_sha256!r}); refusing to overwrite it."
                )
            for field_name, value in values.items():
                setattr(existing, field_name, value)
            existing.save(update_fields=list(values))
            return existing

        row = BackupArtifact.objects.create(**values)
        created_at = getattr(artifact, "created_at", None)
        if created_at is not None:
            BackupArtifact.objects.filter(pk=row.pk).update(created_at=created_at)
        return row

    def _relink_restored_snapshot(
        self,
        restored_artifact: Any,
        snapshot: Any,
    ) -> None:
        """Relink the snapshot row restored from the dump to its artifact."""
        from quickscale_modules_backups.models import BackupSnapshot

        snapshot_id = ""
        if snapshot is not None:
            snapshot_id = str(getattr(snapshot, "snapshot_id", "") or "").strip()
        if not snapshot_id:
            metadata = (
                restored_artifact.metadata_json
                if isinstance(restored_artifact.metadata_json, dict)
                else {}
            )
            snapshot_id = str(metadata.get("snapshot_id") or "").strip()
        if not snapshot_id:
            if snapshot is not None:
                # A caller that expects a snapshot linkage ran the checked
                # relink without an identity to check against.  Returning
                # silently would leave the restored snapshot present but
                # unlinked while the restore reads as successful, so the
                # later verification append refuses with no receipt.  An
                # artifact-only restore (no snapshot expected) keeps the
                # no-op relink.
                raise BackupError(
                    "Restore executed, but the restored snapshot for "
                    f"artifact {restored_artifact.pk} could not be "
                    "identified: the expected snapshot records no "
                    "snapshot_id and the artifact metadata records none; "
                    "keep deployment blocked and reconcile the restored "
                    "catalog by hand before recording any completion."
                )
            return

        row = BackupSnapshot.objects.filter(snapshot_id=snapshot_id).first()
        if row is None:
            raise BackupError(
                "Restore executed, but the restored database does not contain "
                f"the snapshot row '{snapshot_id}' for artifact {restored_artifact.pk}."
            )

        row.authoritative_dump = restored_artifact
        update_fields = ["authoritative_dump", "updated_at"]
        if snapshot is not None:
            row.status = snapshot.status
            row.child_descriptors_json = snapshot.child_descriptors_json
            row.failure_note = snapshot.failure_note
            row.remote_root_key = snapshot.remote_root_key
            row.source_environment = snapshot.source_environment
            row.local_root_path = snapshot.local_root_path
            update_fields.extend(
                [
                    "status",
                    "child_descriptors_json",
                    "failure_note",
                    "remote_root_key",
                    "source_environment",
                    "local_root_path",
                ]
            )
        row.save(update_fields=update_fields)

    def iter_expired_unlinked_artifacts(
        self,
        cutoff: datetime,
    ) -> Iterator[Any]:
        """Yield expired artifacts that have no authoritative snapshot link.

        A tombstoned artifact carrying the durable
        ``storage_cleanup_pending`` marker (or still-present local storage)
        is yielded again so a retry completes the deletion its
        tombstone-first prune pass was interrupted partway through,
        including a remote object whose first delete failed; completed
        deletions have neither the marker nor a local file left to yield.
        A tombstoned artifact is yielded regardless of age: its deletion
        was already admitted, so only storage cleanup remains.
        """
        from quickscale_modules_backups.models import BackupArtifact

        yield from BackupArtifact.objects.filter(
            deleted_at__isnull=True,
            created_at__lt=cutoff,
            authoritative_snapshot__isnull=True,
        )
        yield from (
            artifact
            for artifact in BackupArtifact.objects.filter(
                deleted_at__isnull=False,
                status=BackupArtifact.Status.DELETED,
                authoritative_snapshot__isnull=True,
            )
            if (
                isinstance(artifact.metadata_json, dict)
                and artifact.metadata_json.get("storage_cleanup_pending") is True
            )
            or Path(str(artifact.local_path or "")).is_file()
        )

    def get_newest_live_artifact(
        self,
        artifact_predicate: Any = None,
    ) -> Any | None:
        """Return the newest artifact that still counts as a recovery point.

        An artifact linked to a deleted snapshot is a split pair excluded
        from retention with storage cleanup possibly still pending; it is
        not a recovery point and must not win retention over a surviving
        older artifact on a prune retry.  An artifact whose storage is
        already
        gone (an interruption before the first tombstone) likewise cannot
        count: retention falls through to the newest recoverable artifact
        so a retry never deletes the last intact point behind a damaged
        newer row. A pending or actively restoring dump likewise never
        occupies the slot. Verified tier-1 dumps (ready, validated,
        restored, or failed with a checksum-matching local copy) are
        searched before unverified tier-2 failed dumps, so a corrupt or
        unverified newer dump cannot displace the last verified older
        dump, while a dump whose failure was a restore attempt still
        counts when nothing verified exists.
        """
        from quickscale_modules_backups.models import BackupArtifact, BackupSnapshot

        candidates = (
            BackupArtifact.objects.filter(deleted_at__isnull=True)
            .filter(
                status__in=[
                    BackupArtifact.Status.READY,
                    BackupArtifact.Status.VALIDATED,
                    BackupArtifact.Status.RESTORED,
                    BackupArtifact.Status.FAILED,
                ]
            )
            .filter(
                Q(authoritative_snapshot__isnull=True)
                | ~Q(authoritative_snapshot__status=BackupSnapshot.Status.DELETED)
            )
            .order_by("-created_at", "-pk")
        )
        for tier in (1, 2):
            for candidate in candidates:
                if artifact_predicate is not None and artifact_predicate(candidate):
                    continue
                if _artifact_retention_tier(candidate) != tier:
                    continue
                if _artifact_is_recoverable(candidate):
                    return candidate
        return None

    # ------------------------------------------------------------------
    # Snapshot operations
    # ------------------------------------------------------------------

    def owner_point_is_live(
        self,
        *,
        connection_settings: Any,
        snapshot_id: str | None,
        filename: str | None,
        checksum_sha256: str | None,
    ) -> bool:
        """Return whether the matching point is live in the owning catalog.

        Runs the probe in a deadline-bounded child process (10 seconds
        including DNS and startup); a timeout or spawn failure is
        never proof.
        """
        import json
        import sys
        import time

        payload = {
            "connection_settings": {
                key: str(connection_settings[key])
                for key in ("NAME", "USER", "PASSWORD", "HOST", "PORT")
                if connection_settings.get(key) is not None
            }
            | (
                {
                    "OPTIONS": {
                        str(name): str(value)
                        for name, value in dict(
                            connection_settings.get("OPTIONS") or {}
                        ).items()
                        if value not in (None, "")
                    }
                }
                if isinstance(connection_settings.get("OPTIONS"), dict)
                else {}
            ),
            "snapshot_id": snapshot_id,
            "filename": filename,
            "checksum_sha256": checksum_sha256,
        }
        settings_module = "-"
        try:
            from django.conf import settings as django_settings

            if django_settings.configured and django_settings.SETTINGS_MODULE:
                settings_module = django_settings.SETTINGS_MODULE
        except Exception:  # noqa: S110 - best-effort settings propagation
            pass
        deadline = time.monotonic() + 10
        try:
            process = _POPEN(  # noqa: S603 - fixed argv list, shell disabled
                [sys.executable, "-c", _OWNER_PROBE_SNIPPET, settings_module],
                stdin=_subprocess_module.PIPE,
                stdout=_subprocess_module.PIPE,
                stderr=_subprocess_module.PIPE,
                text=True,
            )
        except Exception:
            return False
        try:
            stdout, _stderr = process.communicate(
                input=json.dumps(payload),
                timeout=max(0.0, deadline - time.monotonic()),
            )
        except Exception:
            try:
                process.kill()
                process.wait()
            except Exception:  # noqa: S110 - best-effort child cleanup
                pass
            return False
        if time.monotonic() >= deadline:
            return False
        if process.returncode != 0:
            return False
        lines = stdout.strip().splitlines()
        return bool(lines and lines[-1] == "true")

    def _owner_point_is_live_probe(
        self,
        *,
        connection_settings: Any,
        snapshot_id: str | None,
        filename: str | None,
        checksum_sha256: str | None,
    ) -> bool:
        """Return whether the matching point is live in the owning catalog.

        Delegates to the owner-probe module, which owns the child-side
        proof session and its single deadline.
        """
        return owner_point_is_live_probe(
            connection_settings=connection_settings,
            snapshot_id=snapshot_id,
            filename=filename,
            checksum_sha256=checksum_sha256,
        )


# ---------------------------------------------------------------------------
# Policy persistence provider
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Module-level singletons — registered in AppConfig.ready()
# ---------------------------------------------------------------------------

artifact_persistence = _BackupArtifactPersistenceProvider()
policy_persistence = _BackupPolicyPersistenceProvider()
