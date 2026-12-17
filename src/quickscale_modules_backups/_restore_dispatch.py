"""Shared admission, claim and launch helpers for admin restore dispatch."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from django.db import connections, router, transaction
from django.utils import timezone as django_timezone
from quickscale_core.runtime import (
    BackupError,
    BackupLockReleaseError,
    BackupRestoreBlocked,
    StagedAdminRestoreUpload,
    restore_admission,
)

import quickscale_modules_backups._admin_upload as _admin_upload
from quickscale_modules_backups.models import BackupArtifact

logger = logging.getLogger("quickscale_modules_backups.services")


def _refuse_enclosing_transaction() -> None:
    """Refuse dispatch whose claim would stay invisible until commit.

    Launching only on commit is what lets a rollback discard the child,
    but holding the caller's transaction open also keeps the claim
    invisible after the catalog boundary releases, so a prune on another
    process could retire the point in between.  Run dispatch in
    autocommit (the shipped admin surfaces do), mirroring the delete and
    prune refusals.
    """
    connection = connections[router.db_for_write(BackupArtifact)]
    if connection.in_atomic_block or not connection.get_autocommit():
        raise BackupRestoreBlocked(
            "Backup restore dispatch refused because its claim would stay "
            "invisible inside an enclosing transaction while the catalog "
            "boundary is released; run dispatch in autocommit so the claim "
            "commits before the boundary releases."
        )


def persist_trusted_admin_upload(
    staged_upload: StagedAdminRestoreUpload,
    trusted_artifact: BackupArtifact,
    *,
    load_policy_snapshot: Callable[[], Any],
    get_local_backup_directory: Callable[[Any], Path],
) -> None:
    """Copy one staged upload to the authoritative directory and persist it."""
    policy_snapshot = load_policy_snapshot()
    local_dir = get_local_backup_directory(policy_snapshot)
    try:
        local_dir.mkdir(parents=True, exist_ok=True)
        local_dir.chmod(0o700)
    except OSError as exc:
        raise BackupError(f"Failed to materialize the restore artifact: {exc}") from exc
    local_path = local_dir / trusted_artifact.filename
    if staged_upload.local_path.resolve() != local_path.resolve():
        _admin_upload._copy_admin_upload_crash_safe(
            staged_upload.local_path,
            local_path,
            local_dir,
        )
    trusted_artifact.local_path = str(local_path)
    trusted_artifact.save(update_fields=["local_path", "updated_at"])


def _claim_restore_or_refuse(
    artifact: BackupArtifact,
    *,
    claim_fn: Callable[[BackupArtifact], bool],
) -> Any:
    """Claim the artifact or raise the existing eligibility refusal."""
    if not claim_fn(artifact):
        if artifact.status == BackupArtifact.Status.DELETED:
            raise BackupRestoreBlocked(
                "Deleted backup artifacts cannot be restored from admin."
            )
        if artifact.status == BackupArtifact.Status.RESTORING:
            raise BackupRestoreBlocked(
                "This backup artifact is currently being "
                "restored. Wait for the restore to "
                "complete before retrying."
            )
        raise BackupRestoreBlocked(
            "Restore blocked because the backup artifact's state "
            "or restore claim changed during dispatch; retry the restore."
        )
    return cast(Any, artifact.restore_started_at)


def _claimed_pre_claim_state(
    artifact: BackupArtifact,
    fallback: tuple[Any, Any, Any, Any],
) -> tuple[Any, Any, Any, Any]:
    """Return the exact before-image recorded by the atomic claim."""
    stored = getattr(artifact, "_backup_pre_claim_state", None)
    if isinstance(stored, tuple) and len(stored) == 4:
        return stored
    return fallback


def _serialize_pre_claim_state(pre_claim: tuple[Any, Any, Any, Any]) -> str:
    """Serialize the parent's pre-claim fields for a busy-child rollback."""
    status, restore_started_at, restore_error, updated_at = pre_claim
    status_value = getattr(status, "value", status)
    return json.dumps(
        {
            "status": str(status_value),
            "restore_started_at": (
                restore_started_at.isoformat()
                if restore_started_at is not None
                else None
            ),
            "restore_error": str(restore_error or ""),
            "updated_at": updated_at.isoformat() if updated_at is not None else None,
        }
    )


def _rollback_claim(
    artifact: BackupArtifact,
    *,
    pre_claim: tuple[Any, Any, Any, Any],
    claimed_restore_started_at: Any,
    reason: str,
) -> int:
    """Restore pre-claim fields only while the exact claim still matches."""
    (
        pre_spawn_status,
        pre_spawn_restore_started_at,
        pre_spawn_restore_error,
        pre_spawn_updated_at,
    ) = pre_claim
    updated = BackupArtifact.objects.filter(
        pk=artifact.pk,
        status=BackupArtifact.Status.RESTORING,
        restore_started_at=claimed_restore_started_at,
    ).update(
        status=pre_spawn_status,
        restore_started_at=pre_spawn_restore_started_at,
        restore_error=pre_spawn_restore_error,
        updated_at=(
            pre_spawn_updated_at
            if pre_spawn_updated_at is not None
            else django_timezone.now()
        ),
    )
    try:
        artifact.refresh_from_db()
    except BackupArtifact.DoesNotExist:
        pass
    if updated == 0:
        logger.warning(
            "Restore claim for artifact %s changed before the %s could be recorded",
            artifact.pk,
            reason,
        )
    return updated


def _schedule_restore_launch(
    artifact: BackupArtifact,
    *,
    confirmation: str,
    manage_py: str,
    pre_claim: tuple[Any, Any, Any, Any],
    claimed_restore_started_at: Any,
) -> None:
    """Launch the child only after commit and outside the parent's lease."""

    def _launch_restore_child() -> None:
        try:
            subprocess.Popen(  # noqa: S603 - fixed argv list, shell disabled
                [
                    sys.executable,
                    manage_py,
                    "quickscale_backups_restore",
                    str(artifact.pk),
                    "--confirm",
                    confirmation,
                    "--local-only",
                    "--claim-started-at",
                    cast(Any, claimed_restore_started_at).isoformat(),
                    "--dispatch-pre-claim",
                    _serialize_pre_claim_state(pre_claim),
                ],
                close_fds=True,
            )
        except Exception as exc:
            logger.exception(
                "Failed to dispatch background restore for artifact %s",
                artifact.pk,
            )
            _rollback_claim(
                artifact,
                pre_claim=pre_claim,
                claimed_restore_started_at=claimed_restore_started_at,
                reason="spawn failure",
            )
            raise BackupError(f"Failed to dispatch background restore: {exc}") from exc

    transaction.on_commit(_launch_restore_child)


def dispatch_background_restore(
    artifact: BackupArtifact,
    *,
    confirmation: str,
    manage_py: str,
    claim_fn: Callable[[BackupArtifact], bool],
) -> None:
    """Admit, claim and schedule one background restore without self-contention."""
    _refuse_enclosing_transaction()
    pre_claim = (
        artifact.status,
        artifact.restore_started_at,
        artifact.restore_error,
        artifact.updated_at,
    )
    admitted_artifact = artifact
    claimed_restore_started_at: Any = None
    claim_recorded = False
    try:
        with restore_admission(artifact=artifact, dry_run=False) as (
            _lease,
            resolved_artifact,
        ):
            if resolved_artifact is not None:
                admitted_artifact = cast(BackupArtifact, resolved_artifact)
                pre_claim = (
                    admitted_artifact.status,
                    admitted_artifact.restore_started_at,
                    admitted_artifact.restore_error,
                    admitted_artifact.updated_at,
                )
            claimed_restore_started_at = _claim_restore_or_refuse(
                admitted_artifact,
                claim_fn=claim_fn,
            )
            pre_claim = _claimed_pre_claim_state(admitted_artifact, pre_claim)
            claim_recorded = True
    except BackupLockReleaseError:
        if claim_recorded:
            _rollback_claim(
                admitted_artifact,
                pre_claim=pre_claim,
                claimed_restore_started_at=claimed_restore_started_at,
                reason="release failure",
            )
        raise
    _schedule_restore_launch(
        admitted_artifact,
        confirmation=confirmation,
        manage_py=manage_py,
        pre_claim=pre_claim,
        claimed_restore_started_at=claimed_restore_started_at,
    )


def dispatch_uploaded_restore_admitted(
    *,
    resolve_artifact: Callable[[], BackupArtifact],
    revalidate_artifact: Callable[[], BackupArtifact] | None = None,
    guard: Callable[[BackupArtifact], None],
    persist: Callable[[BackupArtifact], None],
    get_manage_py: Callable[[], str],
    claim_fn: Callable[[BackupArtifact], bool],
) -> None:
    """Hold one admission across upload resolution, persistence and claiming."""
    _refuse_enclosing_transaction()
    trusted_artifact: BackupArtifact | None = None
    pre_claim: tuple[Any, Any, Any, Any] | None = None
    manage_py = ""
    claimed_restore_started_at: Any = None
    claim_recorded = False
    try:
        with restore_admission(
            artifact_resolver=resolve_artifact,
            artifact_revalidator=revalidate_artifact,
            dry_run=False,
        ) as (_lease, resolved_artifact):
            trusted_artifact = cast(BackupArtifact, resolved_artifact)
            pre_claim = (
                trusted_artifact.status,
                trusted_artifact.restore_started_at,
                trusted_artifact.restore_error,
                trusted_artifact.updated_at,
            )
            guard(trusted_artifact)
            manage_py = get_manage_py()
            persist(trusted_artifact)
            claimed_restore_started_at = _claim_restore_or_refuse(
                trusted_artifact,
                claim_fn=claim_fn,
            )
            pre_claim = _claimed_pre_claim_state(trusted_artifact, pre_claim)
            claim_recorded = True
    except BackupLockReleaseError:
        if claim_recorded and trusted_artifact is not None and pre_claim is not None:
            _rollback_claim(
                trusted_artifact,
                pre_claim=pre_claim,
                claimed_restore_started_at=claimed_restore_started_at,
                reason="release failure",
            )
        raise
    assert trusted_artifact is not None and pre_claim is not None  # noqa: S101
    _schedule_restore_launch(
        trusted_artifact,
        confirmation=trusted_artifact.filename,
        manage_py=manage_py,
        pre_claim=pre_claim,
        claimed_restore_started_at=claimed_restore_started_at,
    )
