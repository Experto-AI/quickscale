"""
Django-facing service layer for the QuickScale backups module.

Model-touching lifecycle dispatch (restore claiming, background
backup-create and pruning invocations) and admin-facing wrappers
live here. Engine-pure orchestration logic belongs in
``quickscale_core.dr_engine``.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from tempfile import mkdtemp
from typing import Any, Protocol, cast

from quickscale_core.runtime import (  # noqa: F401
    _ENV_VAR_MANIFEST_FILENAME,
    _MEDIA_SYNC_MANIFEST_FILENAME,
    _PROMOTION_VERIFICATION_FILENAME,
    _RELEASE_METADATA_FILENAME,
    _REQUIRED_POSTGRESQL_MAJOR,
    _REQUIRED_SNAPSHOT_SIDECAR_FILENAMES,
    _SNAPSHOT_DB_DIRECTORY_NAME,
    _SNAPSHOTS_DIRECTORY_NAME,
    # recovery surface
    ArtifactLike,
    # primitives surface
    BackupConfigurationError,
    BackupError,
    # credential-scope surface
    MaintenanceCredentialError,
    # orchestration surface
    BackupLockError,
    BackupPolicySnapshot,
    BackupRestoreBlocked,
    RemoteMaterializer,
    ResolvedRestoreSource,
    RestoreResult,
    RestoreSourceResolutionMode,
    RestoreWarning,
    ShellCommandRunner,
    StagedAdminRestoreUpload,
    # verification surface
    _build_clear_rollback_pin_fields,
    _build_env_var_manifest,
    _build_media_sync_manifest,
    _build_pg_dump_command,
    _build_pg_restore_command,
    _build_policy_snapshot_from_model,
    _build_release_metadata,
    _build_snapshot_child_descriptor,
    _build_snapshot_full_backup_contract,
    _build_snapshot_local_root,
    _build_snapshot_remote_root,
    _build_verification_payload,
    # Admin uploaded-file staging/resolution/cleanup seam
    _cleanup_admin_restore_upload_directory,
    _cleanup_local_backup_file,
    _clear_appended_artifact_note,
    _collect_local_backup_validation_issues,
    _collect_module_versions,
    _compute_rollback_pin_fields,
    _compute_sha256,
    _database_engine_family,
    _database_server_version_query,
    _delete_private_remote_key,
    _detect_restore_file_format,
    _dump_postgresql_database,
    _ensure_operator_supplied_custom_archive_valid,
    _ensure_postgresql_18_restore_runtime,
    _execute_restore_for_resolved_source,
    _expected_backup_format_for_engine,
    _extract_any_major_version,
    _extract_leading_major_version,
    _get_git_revision,
    _get_postgresql_tool_version,
    _get_project_slug,
    _get_restore_compatibility_issues,
    _get_restore_source_compatibility_issues,
    _get_restore_source_validation_issues,
    _get_source_environment,
    _is_path_within_root,
    _load_snapshot_sidecar_payload,
    _materialize_private_remote_key,
    _mint_snapshot_id,
    _normalize_restore_file_path,
    _path_uses_symlink_within_root,
    _postgresql_18_client_tooling_guidance,
    _read_setting_value,
    _record_prune_failure_without_masking_success,
    _relative_snapshot_child_path,
    _release_backup_lock,
    _replace_policy_remote_prefix,
    _resolve_admin_uploaded_restore_artifact,
    _resolve_private_remote_credentials,
    _resolve_restore_source,
    _restore_execution_allowed,
    _rollback_remote_upload_after_persistence_failure,
    _run_shell_command,
    _snapshot_sidecar_path,
    _stage_admin_restore_upload,
    _upload_to_private_remote,
    _validate_policy_snapshot_internal,
    _validate_verification_inputs,
    _write_json_file,
    build_backup_filename,
    build_backup_snapshot_report,
    catalog_maintenance_lease,
    clear_backup_snapshot_rollback_pin,
    create_backup,
    delete_artifact_files,
    download_backup_path,
    get_backup_snapshot,
    get_local_backup_directory,
    prune_expired_backups,
    record_backup_snapshot_verification,
    report_backup_snapshot,
    require_maintenance_credentials,
    restore_admission,
    restore_admin_uploaded_backup,
    restore_backup_artifact,
    restore_backup_source,
    set_backup_snapshot_rollback_pin,
    sync_backup_snapshot_media,
    validate_backup_artifact,
)

from django.conf import settings
from django.utils import timezone as django_timezone

import quickscale_modules_backups._restore_dispatch as _restore_dispatch

from quickscale_modules_backups.models import BackupArtifact, BackupPolicy


def is_enabled() -> bool:
    """Return whether the module is enabled by ``QS_BACKUPS_ENABLED``.

    Rule 4: the question a caller asks before using an optional module;
    rule 3: the declared setting is read directly, with no default.
    """
    enabled: bool = settings.QS_BACKUPS_ENABLED
    return enabled


__all__ = [
    "ArtifactLike",
    "BackupConfigurationError",
    "BackupError",
    "BackupLockError",
    "BackupRestoreBlocked",
    "RemoteDeleter",
    "RemoteMaterializer",
    "RemoteUploader",
    "ResolvedRestoreSource",
    "RestoreResult",
    "RestoreSourceResolutionMode",
    "RestoreWarning",
    "STALE_RESTORE_THRESHOLD_MINUTES",
    "ShellCommandRunner",
    "StagedAdminRestoreUpload",
    "StorageBackendSelectionLike",
    "StorageHelpersModule",
    "build_backup_filename",
    "build_backup_snapshot_report",
    "clear_backup_snapshot_rollback_pin",
    "create_backup",
    "delete_artifact_files",
    "dispatch_background_create",
    "dispatch_background_prune",
    "dispatch_background_restore",
    "download_backup_path",
    "ensure_default_policy",
    "get_backup_snapshot",
    "get_local_backup_directory",
    "is_enabled",
    "is_restore_stale",
    "load_policy_snapshot",
    "prepare_admin_uploaded_restore_artifact",
    "prune_expired_backups",
    "record_backup_snapshot_verification",
    "report_backup_snapshot",
    "reset_stale_restore",
    "restore_admin_uploaded_backup",
    "restore_backup_artifact",
    "restore_backup_source",
    "set_backup_snapshot_rollback_pin",
    "sync_backup_snapshot_media",
    "validate_backup_artifact",
    "validate_policy_snapshot",
]

# ---------------------------------------------------------------------------
# Protocols (reference BackupPolicySnapshot — defined here to avoid circular
# imports with dr_engine which already imports from models)
# ---------------------------------------------------------------------------


class RemoteUploader(Protocol):
    """Protocol used for optional private remote artifact offload."""

    def __call__(self, local_path: Path, policy: BackupPolicySnapshot) -> str: ...


class RemoteDeleter(Protocol):
    """Protocol used for private remote artifact deletion."""

    def __call__(self, remote_key: str, policy: BackupPolicySnapshot) -> None: ...


class StorageBackendSelectionLike(Protocol):
    """Typed shape used from the storage helper module."""

    backend: str
    django_backend: str
    use_s3_compatible: bool
    options: dict[str, Any]


class StorageHelpersModule(Protocol):
    """Typed subset of the storage helper module used by backups."""

    def list_s3_compatible_media_inventory(
        self,
        settings_obj: Any,
    ) -> list[dict[str, Any]]: ...

    def select_storage_backend(
        self,
        settings_obj: Any,
    ) -> StorageBackendSelectionLike: ...


# ---------------------------------------------------------------------------
# Policy helpers (thin Django-facing wrappers)
# ---------------------------------------------------------------------------


def ensure_default_policy() -> BackupPolicy:
    """
    Ensure a default policy row exists for admin-driven workflows.

    Delegates the implementation to ``dr_engine.orchestration``.
    """
    from quickscale_core.runtime import _ensure_default_policy_internal

    return cast(BackupPolicy, _ensure_default_policy_internal())


def load_policy_snapshot() -> BackupPolicySnapshot:
    """
    Load the active runtime policy snapshot with managed settings precedence.

    Delegates to the engine-owned implementation for model access.
    """
    from quickscale_core.runtime import _load_active_policy_snapshot

    return _load_active_policy_snapshot()


def validate_policy_snapshot(policy: BackupPolicySnapshot) -> list[str]:
    """
    Return human-readable validation issues for a backup policy snapshot.

    Delegates to the engine-owned validation core.
    """
    return cast(list[str], _validate_policy_snapshot_internal(policy))


# ---------------------------------------------------------------------------
# Async restore dispatch lifecycle
# ---------------------------------------------------------------------------

_ARTIFACT_RESTORE_CLAIMABLE_STATUSES: frozenset[str] = frozenset(
    {
        BackupArtifact.Status.READY,
        BackupArtifact.Status.VALIDATED,
        BackupArtifact.Status.FAILED,
        BackupArtifact.Status.RESTORED,
    }
)
"""Pre-claim statuses eligible for an atomic restore claim.

Excludes Status.DELETED (terminal — never restorable) and
Status.RESTORING (already claimed by another request).
"""


def _atomic_claim_restore(artifact: BackupArtifact) -> bool:
    """Atomically claim *artifact* for restore via DB compare-and-swap.

    Uses a single filtered ``update()`` to transition the artifact from an
    eligible pre-claim status to ``Status.RESTORING``.  Only the caller that
    wins the race sees ``updated > 0``; losers re-read the artifact and
    return ``False``.

    After a successful claim the in-memory *artifact* is refreshed from the
    database so its attributes reflect ``Status.RESTORING`` /
    ``restore_started_at`` / ``restore_error``.  After a failed claim the
    in-memory *artifact* is also refreshed so the caller can inspect the
    current status to surface an appropriate reason.

    A successful claim records its exact before-image on the artifact as
    ``_backup_pre_claim_state``; compensation must use that claim-captured
    state rather than pre-call model fields that validation may have changed.
    """
    current = (
        BackupArtifact.objects.filter(pk=artifact.pk)
        .values("status", "restore_started_at", "restore_error", "updated_at")
        .first()
    )
    if current is None or current["status"] not in _ARTIFACT_RESTORE_CLAIMABLE_STATUSES:
        artifact.refresh_from_db()
        return False
    now = django_timezone.now()
    updated = BackupArtifact.objects.filter(
        pk=artifact.pk,
        status=current["status"],
        restore_started_at=current["restore_started_at"],
        restore_error=current["restore_error"],
        updated_at=current["updated_at"],
    ).update(
        status=BackupArtifact.Status.RESTORING,
        restore_started_at=now,
        restore_error="",
        updated_at=now,
    )
    if updated:
        setattr(
            artifact,
            "_backup_pre_claim_state",
            (
                current["status"],
                current["restore_started_at"],
                current["restore_error"],
                current["updated_at"],
            ),
        )
    artifact.refresh_from_db()
    return updated > 0


def _require_admin_maintenance_scope(operation: str) -> None:
    """Refuse an admin maintenance dispatch from the serving process.

    The admin request runs in the web worker, which keeps only the restricted
    runtime connection.  Refusing here, before a restore claims the artifact or
    a child process is spawned, keeps the admin surface from turning into a
    maintenance executor and reports the boundary through the existing
    :class:`BackupError` handling.  A maintenance job runs in a separate
    process; a job label never overrides the serving declaration.
    """
    try:
        require_maintenance_credentials(operation)
    except MaintenanceCredentialError as exc:
        raise BackupError(str(exc)) from exc


def _get_manage_py() -> str:
    """Return the path to manage.py for subprocess management-command dispatch.

    Raises
    ------
    BackupError
        When neither ``sys.argv[0]`` nor ``settings.BASE_DIR / manage.py``
        resolves to an existing file.
    """
    script = Path(sys.argv[0])
    if script.name == "manage.py" and script.exists():
        return str(script)
    try:
        from django.conf import settings

        base = Path(settings.BASE_DIR)
        candidate = base / "manage.py"
        if candidate.exists():
            return str(candidate)
    except Exception:  # noqa: S110 - fallback probe; the caller raises on failure
        pass
    raise BackupError("manage.py could not be resolved")


def _stage_admin_upload(
    uploaded_file: Any,
) -> tuple[Path, StagedAdminRestoreUpload]:
    """Stage one uploaded file into a private temporary directory."""
    try:
        staging_directory = Path(mkdtemp(prefix="quickscale-backups-admin-upload-"))
    except OSError as exc:
        raise BackupError(f"Failed to stage the restore artifact: {exc}") from exc
    try:
        staged_upload = _stage_admin_restore_upload(
            uploaded_file,
            staging_directory=staging_directory,
        )
    except OSError as exc:
        _cleanup_admin_restore_upload_directory(staging_directory)
        raise BackupError(f"Failed to stage the restore artifact: {exc}") from exc
    except Exception:
        _cleanup_admin_restore_upload_directory(staging_directory)
        raise
    return staging_directory, staged_upload


def _guard_trusted_admin_upload(
    trusted_artifact: Any,
    confirmation: str,
) -> None:
    """Reject an already-restoring artifact or a mismatched confirmation."""
    # Reject already-restoring artifacts with parity to
    # the recorded-artifact branch. Stale-aware — a stale
    # Status.RESTORING artifact surfaces the same recovery guidance as
    # _get_admin_restore_ineligible_reason rather than a permanent block.
    if trusted_artifact.status == BackupArtifact.Status.RESTORING:
        if is_restore_stale(trusted_artifact):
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

    if confirmation.strip() != trusted_artifact.filename:
        raise BackupRestoreBlocked(
            "Confirmation must exactly match the backup filename."
        )


def prepare_admin_uploaded_restore_artifact(
    uploaded_file: Any,
    *,
    confirmation: str,
) -> BackupArtifact:
    """Stage, resolve, materialize, and persist an admin-uploaded restore artifact.

    Safely copies an uploaded backup file to the authoritative backup
    directory, resolves it to a trusted ``BackupArtifact``, and persists
    the local path on that artifact.  The returned artifact is ready for
    ``dispatch_background_restore``.

    Parameters
    ----------
    uploaded_file :
        The uploaded file from the admin form (Django ``UploadedFile``).
    confirmation :
        Exact artifact filename that the operator re-typed.

    Returns
    -------
    BackupArtifact
        The trusted artifact with ``local_path`` persisted to the
        authoritative backup directory.

    Raises
    ------
    BackupRestoreBlocked
        When the resolved artifact is already ``Status.RESTORING``, or
        the confirmation does not match the artifact filename.
    BackupError
        When the uploaded file does not resolve to a trusted artifact
        (no match, ambiguous match, or incomplete snapshot contract), or when
        this is the serving web process and no explicitly scoped maintenance
        job selected it.
    """
    _require_admin_maintenance_scope("Backup admin restore upload")
    staging_directory, staged_upload = _stage_admin_upload(uploaded_file)
    trusted_artifact: BackupArtifact | None = None
    try:
        with restore_admission(
            artifact_resolver=lambda: _resolve_admin_uploaded_restore_artifact(
                checksum_sha256=staged_upload.checksum_sha256,
                size_bytes=staged_upload.size_bytes,
            ),
            artifact_revalidator=lambda: _resolve_admin_uploaded_restore_artifact(
                checksum_sha256=staged_upload.checksum_sha256,
                size_bytes=staged_upload.size_bytes,
            ),
            dry_run=False,
        ) as (_lease, resolved_artifact):
            trusted_artifact = cast(BackupArtifact, resolved_artifact)
            _guard_trusted_admin_upload(trusted_artifact, confirmation)
            _restore_dispatch.persist_trusted_admin_upload(
                staged_upload,
                trusted_artifact,
                load_policy_snapshot=load_policy_snapshot,
                get_local_backup_directory=get_local_backup_directory,
            )
    finally:
        _cleanup_admin_restore_upload_directory(staging_directory)

    return trusted_artifact


def _dispatch_admin_uploaded_restore(
    uploaded_file: Any,
    *,
    confirmation: str,
) -> None:
    """Admit, persist, claim and schedule one uploaded admin restore."""
    _require_admin_maintenance_scope("Backup admin restore dispatch")
    staging_directory, staged_upload = _stage_admin_upload(uploaded_file)
    try:
        _restore_dispatch.dispatch_uploaded_restore_admitted(
            resolve_artifact=lambda: _resolve_admin_uploaded_restore_artifact(
                checksum_sha256=staged_upload.checksum_sha256,
                size_bytes=staged_upload.size_bytes,
            ),
            revalidate_artifact=lambda: _resolve_admin_uploaded_restore_artifact(
                checksum_sha256=staged_upload.checksum_sha256,
                size_bytes=staged_upload.size_bytes,
            ),
            guard=lambda artifact: _guard_trusted_admin_upload(artifact, confirmation),
            persist=lambda artifact: _restore_dispatch.persist_trusted_admin_upload(
                staged_upload,
                artifact,
                load_policy_snapshot=load_policy_snapshot,
                get_local_backup_directory=get_local_backup_directory,
            ),
            get_manage_py=_get_manage_py,
            claim_fn=_atomic_claim_restore,
        )
    finally:
        _cleanup_admin_restore_upload_directory(staging_directory)


def dispatch_background_restore(
    artifact: BackupArtifact,
    *,
    confirmation: str,
) -> None:
    """Admit, claim and schedule a background restore after commit.

    Admission covers the claim, never the uploaded file or child launch; the
    child starts on commit only after the parent's lease is released.  The
    dispatched child receives the persisted claim as ``--claim-started-at``
    and records lifecycle writes only while its claim still matches.  A spawn
    failure rolls the claim back and re-raises ``BackupError``.
    """
    _require_admin_maintenance_scope("Backup admin restore dispatch")
    manage_py = _get_manage_py()
    _restore_dispatch.dispatch_background_restore(
        artifact,
        confirmation=confirmation,
        manage_py=manage_py,
        claim_fn=_atomic_claim_restore,
    )


# ---------------------------------------------------------------------------
# Async create/prune dispatch lifecycle
# ---------------------------------------------------------------------------


def dispatch_background_create(
    *,
    trigger: str = "admin",
) -> None:
    """Dispatch ``quickscale_backups_create`` via subprocess, returning immediately.

    Spawns the ``quickscale_backups_create`` management command in a background
    subprocess so the admin request returns without blocking on
    ``pg_dump`` or optional S3 upload.

    Parameters
    ----------
    trigger :
        Provenance to pass as ``--trigger <value>``; a bare invocation
        defaults to manual.

    Raises
    ------
    BackupError
        When ``subprocess.Popen`` itself fails (not a command error), or when
        this is the serving web process.
    """
    _require_admin_maintenance_scope("Backup admin create dispatch")
    manage_py = _get_manage_py()
    argv = [sys.executable, manage_py, "quickscale_backups_create"]
    if trigger != "manual":
        # Name each non-default trigger (e.g. "scheduled", "admin") so the
        # management command preserves provenance.
        argv.extend(["--trigger", trigger])

    try:
        subprocess.Popen(argv, close_fds=True)  # noqa: S603 - fixed argv list, shell disabled
    except Exception as exc:
        raise BackupError(
            f"Failed to dispatch background backup creation: {exc}"
        ) from exc


def dispatch_background_prune(
    *,
    trigger: str = "admin",
) -> None:
    """Dispatch ``quickscale_backups_prune`` via subprocess, returning immediately.

    Spawns the ``quickscale_backups_prune`` management command in a background
    subprocess so the admin request returns without blocking on
    file deletion or remote cleanup.

    Parameters
    ----------
    trigger :
        Provenance to pass as ``--trigger <value>``.  A bare command
        invocation defaults to manual, so the scheduled and admin paths are
        named explicitly.

    Raises
    ------
    BackupError
        When ``subprocess.Popen`` itself fails (not a command error).
    """
    manage_py = _get_manage_py()
    argv = [sys.executable, manage_py, "quickscale_backups_prune"]
    argv.extend(["--trigger", trigger])
    try:
        subprocess.Popen(argv, close_fds=True)  # noqa: S603 - fixed argv list, shell disabled
    except Exception as exc:
        raise BackupError(
            f"Failed to dispatch background backup pruning: {exc}"
        ) from exc


# ---------------------------------------------------------------------------
# Stale restore detection and guarded reset
# ---------------------------------------------------------------------------

STALE_RESTORE_THRESHOLD_MINUTES: int = 30
"""Threshold beyond which a Status.RESTORING artifact is considered stale.

A killed restore child (OOM, redeploy) can strand Status.RESTORING
indefinitely because the child only sets Status.FAILED on Python
exceptions, never on SIGKILL.  This constant defines the staleness
boundary so operators can reset stranded artifacts without manual
DB edits.
"""


def is_restore_stale(artifact: BackupArtifact) -> bool:
    """Return whether a ``Status.RESTORING`` artifact exceeds the stale threshold.

    Parameters
    ----------
    artifact :
        The backup artifact to check.  Only ``Status.RESTORING`` artifacts
        with a non-None ``restore_started_at`` older than 30 minutes are
        considered stale.

    Returns
    -------
    bool
        ``True`` when the artifact is stale and eligible for reset.
    """
    if artifact.status != BackupArtifact.Status.RESTORING:
        return False
    if artifact.restore_started_at is None:
        return False
    threshold = django_timezone.now() - timedelta(
        minutes=STALE_RESTORE_THRESHOLD_MINUTES
    )
    return cast(bool, artifact.restore_started_at < threshold)


def reset_stale_restore(artifact: BackupArtifact) -> None:
    """Reset a stranded ``Status.RESTORING`` artifact to ``Status.FAILED``.

    The reset runs under the catalog-maintenance boundary so prune
    retention and deletion admission observe one consistent status.
    Uses a database-level compare-and-swap (CAS) so a concurrently
    finishing child process never has its terminal status overwritten.
    Only resets artifacts whose ``restore_started_at`` exceeds the stale
    threshold (30 minutes).  Non-stale ``Status.RESTORING`` artifacts and
    artifacts not in ``Status.RESTORING`` are rejected with
    ``BackupRestoreBlocked``.

    After a successful reset the in-memory *artifact* is refreshed from
    the database.  After a failed CAS the in-memory *artifact* is also
    refreshed so the caller can inspect the current status.

    Parameters
    ----------
    artifact :
        The backup artifact to reset.

    Raises
    ------
    BackupRestoreBlocked
        When the artifact is not ``Status.RESTORING``, or when the restore
        is still within the stale threshold.
    """
    with catalog_maintenance_lease():
        # Early guard: reject non-RESTORING artifacts immediately so the
        # restore_error format string below never receives None
        # restore_started_at.
        if artifact.status != BackupArtifact.Status.RESTORING:
            artifact.refresh_from_db()
            raise BackupRestoreBlocked(
                "Only backup artifacts with status 'Restoring...' can be reset."
            )

        threshold = django_timezone.now() - timedelta(
            minutes=STALE_RESTORE_THRESHOLD_MINUTES
        )
        now = django_timezone.now()
        updated = BackupArtifact.objects.filter(
            pk=artifact.pk,
            status=BackupArtifact.Status.RESTORING,
            restore_started_at__lt=threshold,
        ).update(
            status=BackupArtifact.Status.FAILED,
            restore_error=(
                "Restore reset: the child process likely died or was killed. "
                f"Artifact was stranded in Status.RESTORING since "
                f"{artifact.restore_started_at:%Y-%m-%d %H:%M:%S} UTC."
            ),
            updated_at=now,
        )
        artifact.refresh_from_db()
        if updated == 0:
            if artifact.status != BackupArtifact.Status.RESTORING:
                raise BackupRestoreBlocked(
                    "Only backup artifacts with status 'Restoring...' can be reset."
                )
            raise BackupRestoreBlocked(
                "This backup artifact's restore is still in progress — "
                "restore_started_at is within the 30-minute stale threshold."
            )
