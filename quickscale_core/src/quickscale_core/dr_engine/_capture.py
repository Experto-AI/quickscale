"""Snapshot capture orchestration: create, resume, and post-dump completion."""

from __future__ import annotations


from copy import deepcopy
from datetime import datetime
from datetime import timezone
from pathlib import Path
from quickscale_core.dr_engine._types import _RemoteDeleter
from quickscale_core.dr_engine._types import _RemoteUploader
from quickscale_core.dr_engine._primitives import BackupPolicySnapshot
from quickscale_core.dr_engine._primitives import ShellCommandRunner
from typing import Any

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


import quickscale_core.dr_engine._connection as _connection
from quickscale_core.dr_engine._safe_failures import safe_source_identity_text
import quickscale_core.dr_engine._sidecar as _sidecar
import quickscale_core.dr_engine._state as _state
import quickscale_core.dr_engine._paths as _paths
import quickscale_core.dr_engine._policy as _policy
import quickscale_core.dr_engine._metadata as _metadata
import quickscale_core.dr_engine._remote as _remote
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine.persistence as _persistence
import quickscale_core.dr_engine._prune as _prune
import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine._verification_publication as _verification_publication
from quickscale_core.dr_engine._capture_outcome import (
    _RETAINED_METADATA_FAILURE_NOTE,
    _attach_capture_dump_details,
    _attach_capture_failure_stage,
    _capture_refusal_with_snapshot,
    _capture_snapshot_error_context,
    _create_pending_capture_snapshot,
    _get_resume_media_issue,
    _mark_capture_dump_unusable,
    _metadata_failure_with_retained_dump,
)
from quickscale_core.dr_engine.recovery import _collect_local_backup_validation_issues
import django
import shutil

_SAFE_CAPTURE_EXCEPTIONS = (
    _primitives.BackupStageError,
    _primitives.BackupConfigurationError,
    _primitives.BackupLookupError,
)


def _complete_capture_after_dump(
    artifact: Any,
    snapshot: Any,
    *,
    resolved_policy: BackupPolicySnapshot,
    local_path: Path,
    remote_uploader: _RemoteUploader | None,
    remote_deleter: _RemoteDeleter | None,
    child_descriptors_json: dict[str, Any],
    previous_failure_note: str,
    now: datetime,
) -> Any:
    """Execute post-dump capture steps shared by create and resume paths.

    Handles remote upload, sidecar capture, success/failure persistence,
    and cleanup prune in one flow.
    """
    verification_baseline = _verification_publication._snapshot_sidecar_descriptor(
        snapshot,
        _primitives._PROMOTION_VERIFICATION_FILENAME,
    )
    # Remote upload for private_remote targets
    if resolved_policy.target_mode == "private_remote" and not artifact.remote_key:
        uploader = remote_uploader or _remote._upload_to_private_remote
        try:
            remote_key = _remote._upload_snapshot_child_to_private_remote(
                local_path,
                policy=resolved_policy,
                snapshot_remote_root=snapshot.remote_root_key,
                relative_path=str(child_descriptors_json["database"]["relative_path"]),
                remote_uploader=uploader,
            )
        except _primitives.BackupError as exc:
            _state._mark_remote_upload_failure(
                artifact, local_path=local_path, error=exc
            )
            child_descriptors_json["database"]["status"] = "failed"
            child_descriptors_json["database"]["error"] = str(exc)
            _verification_publication._mark_snapshot_failed_preserving_verification(
                snapshot,
                child_descriptors_json,
                verification_baseline,
                f"database dump remote upload failed: {exc}",
            )
            raise _primitives.BackupError(
                f"Snapshot capture failed for snapshot '{snapshot.snapshot_id}': {exc}"
            ) from exc
        except Exception as exc:
            upload_error = _primitives.BackupError(
                "Snapshot capture failed for snapshot "
                f"'{snapshot.snapshot_id}': Private remote upload failed for "
                f"{artifact.filename}: {exc}"
            )
            _state._mark_remote_upload_failure(
                artifact,
                local_path=local_path,
                error=upload_error,
            )
            child_descriptors_json["database"]["status"] = "failed"
            child_descriptors_json["database"]["error"] = str(upload_error)
            _verification_publication._mark_snapshot_failed_preserving_verification(
                snapshot,
                child_descriptors_json,
                verification_baseline,
                f"database dump remote upload failed: {upload_error}",
            )
            raise upload_error from exc

        artifact.remote_key = remote_key
        try:
            _persistence.save_artifact(
                artifact, update_fields=["remote_key", "updated_at"]
            )
        except Exception as exc:
            cleanup_error = _state._rollback_remote_upload_after_persistence_failure(
                artifact,
                remote_key=remote_key,
                policy=resolved_policy,
                remote_deleter=remote_deleter,
            )
            artifact.remote_key = ""
            message = (
                "Snapshot capture failed for snapshot "
                f"'{snapshot.snapshot_id}': Private remote metadata "
                f"persistence failed for {artifact.filename} after uploading remote key "
                f"'{remote_key}'."
            )
            if cleanup_error is None:
                message += " Uploaded remote cleanup succeeded."
            else:
                message += (
                    " Uploaded remote cleanup failed: "
                    f"{cleanup_error}. Manual cleanup may be required for "
                    f"'{remote_key}'."
                )
            child_descriptors_json["database"]["status"] = "failed"
            child_descriptors_json["database"].pop("remote_key", None)
            child_descriptors_json["database"]["error"] = message
            _verification_publication._mark_snapshot_failed_preserving_verification(
                snapshot,
                child_descriptors_json,
                verification_baseline,
                message,
            )
            raise _attach_capture_failure_stage(
                _primitives.BackupError(message),
                "database dump catalog write failed",
            ) from exc

        child_descriptors_json["database"]["remote_key"] = remote_key
        child_descriptors_json["database"].pop("error", None)
        _verification_publication._save_snapshot_preserving_verification_descriptor(
            snapshot,
            child_descriptors_json,
            verification_baseline,
            ["child_descriptors_json", "updated_at"],
            verify_live=False,
        )

    # Capture sidecars
    child_descriptors_json, sidecar_failures = _sidecar._capture_snapshot_sidecars(
        snapshot=snapshot,
        policy=resolved_policy,
        captured_at=now,
        remote_uploader=remote_uploader,
    )
    _verification_publication._commit_capture_outcome(
        artifact,
        snapshot,
        child_descriptors_json,
        verification_baseline,
        sidecar_failures,
        previous_failure_note,
    )

    # Post-capture prune
    try:
        _prune.prune_expired_backups(policy=resolved_policy, now=now)
    except Exception as exc:
        _state._record_prune_failure_without_masking_success(artifact, error=exc)

    return artifact


def _validate_resume_preconditions(
    snapshot: Any, policy: BackupPolicySnapshot
) -> BackupPolicySnapshot:
    """Validate resume preconditions and return the resolved capture policy."""
    resolved_policy = _paths._build_snapshot_capture_resume_policy(snapshot, policy)
    issues = _policy._validate_policy_snapshot_internal(resolved_policy)
    if issues:
        raise _primitives.BackupConfigurationError("; ".join(issues))

    if snapshot.status == "deleted":
        raise _primitives.BackupConfigurationError(
            f"Cannot resume snapshot '{snapshot.snapshot_id}' because it has already been deleted."
        )

    source_environment = _metadata._get_source_environment()
    if snapshot.source_environment != source_environment:
        stored_environment = safe_source_identity_text(snapshot.source_environment)
        active_environment = safe_source_identity_text(source_environment)
        if stored_environment is None or active_environment is None:
            raise _primitives.BackupConfigurationError(
                f"Cannot resume snapshot '{snapshot.snapshot_id}': its recorded "
                "source environment does not match the active environment. "
                "Capture a new snapshot instead."
            )
        raise _primitives.BackupConfigurationError(
            f"Cannot resume snapshot '{snapshot.snapshot_id}' from environment "
            f"'{active_environment}' because it was captured from "
            f"'{stored_environment}'."
        )

    media_issue = _get_resume_media_issue(snapshot)
    if media_issue is not None:
        # The media issue's parenthetical lists inventory paths and filenames;
        # keep the authored reason and drop the untrusted detail.
        safe_reason = media_issue.split(" (", 1)[0]
        raise _primitives.BackupConfigurationError(
            f"Cannot resume snapshot '{snapshot.snapshot_id}' because "
            f"{safe_reason}; capture a new snapshot instead."
        )

    if (
        _paths._snapshot_uses_private_remote(snapshot)
        and not snapshot.remote_root_key.strip()
    ):
        raise _primitives.BackupConfigurationError(
            f"Cannot resume snapshot '{snapshot.snapshot_id}' because its private remote root is missing."
        )

    if _paths._snapshot_capture_is_complete(snapshot):
        raise _primitives.BackupConfigurationError(
            f"Backup snapshot '{snapshot.snapshot_id}' is already complete; resume is not needed."
        )
    return resolved_policy


def _resume_new_artifact(
    snapshot: Any,
    database_directory: Path,
    *,
    engine: str,
    database_name: str,
    resolved_policy: BackupPolicySnapshot,
    shell_runner: ShellCommandRunner | None,
    initiated_by: AbstractBaseUser | None,
    trigger: str,
    now: datetime,
    backup_connection: _connection.ResolvedBackupConnection,
) -> tuple[Any, Path]:
    """Build a new dump artifact during resume.

    A dump left on disk without a recorded artifact is refused because its
    capture-time migration identity cannot be proven.  The source purge
    history is read before the new dump is written, so a refusal leaves the
    database directory empty and a later resume can retry once the history is
    readable; reading here also keeps the recorded history aligned with the
    dump this attempt creates.
    """
    candidate_dump_files = sorted(
        path for path in database_directory.iterdir() if path.is_file()
    )
    if len(candidate_dump_files) > 1:
        raise _attach_capture_failure_stage(
            _primitives.BackupError(
                f"Cannot resume snapshot '{snapshot.snapshot_id}' because multiple database dump candidates were found; capture a new snapshot instead."
            ),
            "multiple database dump candidates were found; capture a new "
            "snapshot instead",
        )

    if candidate_dump_files:
        raise _attach_capture_failure_stage(
            _primitives.BackupError(
                f"Cannot resume snapshot '{snapshot.snapshot_id}' because its existing "
                "database dump was created before its migration identity was recorded; "
                "capture a new snapshot instead."
            ),
            "existing database dump was created before its migration "
            "identity was recorded; capture a new snapshot instead",
        )

    source_database_identity = _metadata._source_database_identity(
        django.db.connections["default"].settings_dict
    )
    source_purge_history = _metadata._collect_source_purge_history()

    try:
        (
            local_path,
            backup_format,
            filename,
            database_server_version,
            database_server_major,
            dump_client_version,
            dump_client_major,
        ) = _metadata._create_database_dump(
            engine,
            resolved_policy,
            shell_runner=shell_runner,
            now=now,
            database_directory=database_directory,
            operation="backup capture resume",
            backup_connection=backup_connection,
        )
    except Exception as exc:
        if isinstance(exc, _SAFE_CAPTURE_EXCEPTIONS):
            # Keep the safe class and add the validated resume snapshot id.
            raise _capture_refusal_with_snapshot(
                snapshot, exc, stage="Snapshot resume failed"
            ) from exc
        raise

    checksum = _primitives._compute_sha256(local_path)
    size_bytes = local_path.stat().st_size
    try:
        metadata = _metadata._build_backup_metadata(
            created_at=now,
            backup_format=backup_format,
            database_engine=engine,
            database_name=database_name,
            target_mode=resolved_policy.target_mode,
            database_server_version=database_server_version,
            database_server_major=database_server_major,
            dump_client_version=dump_client_version,
            dump_client_major=dump_client_major,
            source_database_identity=source_database_identity,
            source_purge_history=source_purge_history,
        )
    except Exception as exc:
        # The dump bytes are readable and already hashed; retain them as an
        # uncataloged dump. Persist an authored stage only: the stored note
        # is printed by later snapshot reports, so it carries no raw text.
        _state._mark_snapshot_failed(
            snapshot,
            failure_note=_RETAINED_METADATA_FAILURE_NOTE,
        )
        raise _metadata_failure_with_retained_dump(
            snapshot_id=snapshot.snapshot_id,
            filename=local_path.name,
            local_path=local_path,
            backup_format=backup_format,
            size_bytes=size_bytes,
            checksum_sha256=checksum,
        ) from exc
    metadata["snapshot_id"] = snapshot.snapshot_id
    if snapshot.remote_root_key:
        metadata["snapshot_remote_root_key"] = snapshot.remote_root_key

    try:
        artifact = _persistence.create_artifact(
            filename=local_path.name,
            storage_target=(
                "private_remote"
                if resolved_policy.target_mode == "private_remote"
                else "local"
            ),
            local_path=str(local_path),
            remote_bucket_name=resolved_policy.remote_bucket_name,
            remote_endpoint_url=resolved_policy.remote_endpoint_url,
            remote_region_name=resolved_policy.remote_region_name,
            checksum_sha256=checksum,
            size_bytes=size_bytes,
            backup_format=backup_format,
            database_engine=engine,
            database_name=database_name,
            database_server_major=database_server_major,
            dump_client_major=dump_client_major,
            metadata_json=metadata,
            initiated_by=initiated_by,
            trigger=trigger,
        )
    except Exception as exc:
        raise _attach_capture_dump_details(
            _attach_capture_failure_stage(exc, "database dump catalog write failed"),
            filename=local_path.name,
            local_path=str(local_path),
            backup_format=backup_format,
            size_bytes=size_bytes,
            checksum_sha256=checksum,
        )
    return artifact, local_path


def _resume_existing_artifact(
    artifact: Any, snapshot: Any, resolved_policy: BackupPolicySnapshot
) -> Path:
    """Validate and refresh an existing authoritative dump artifact on resume.

    A resumed artifact must already record the capture-carried source identity
    and purge history.  A pre-feature artifact records neither, and resume-time
    state cannot prove what the reused dump predates, so its reuse is refused
    rather than relabeled with values read now.
    """
    if artifact.status == "deleted":
        raise _primitives.BackupError(
            f"Cannot resume snapshot '{snapshot.snapshot_id}' because its authoritative dump artifact has been deleted."
        )

    local_path = _state._resolve_snapshot_database_local_path(snapshot, artifact)
    if not local_path.exists():
        raise _primitives.BackupError(
            f"Cannot resume snapshot '{snapshot.snapshot_id}' because the original authoritative dump file is missing."
        )

    try:
        validation_issues = _collect_local_backup_validation_issues(
            local_path,
            backup_format=artifact.backup_format,
            expected_checksum=artifact.checksum_sha256,
            expected_size=artifact.size_bytes,
        )
    except Exception as exc:
        raise _mark_capture_dump_unusable(
            _primitives.BackupError(
                f"Cannot resume snapshot '{snapshot.snapshot_id}' because the original authoritative dump file could not be read."
            )
        ) from exc
    if validation_issues:
        raise _mark_capture_dump_unusable(
            _primitives.BackupError(
                f"Cannot resume snapshot '{snapshot.snapshot_id}' because the original authoritative dump file is not valid: "
                + "; ".join(validation_issues)
            )
        )

    update_fields: list[str] = []
    if artifact.local_path != str(local_path):
        artifact.local_path = str(local_path)
        update_fields.append("local_path")
    if (
        not (
            resolved_policy.target_mode == "private_remote" and not artifact.remote_key
        )
        and artifact.status != "ready"
    ):
        artifact.status = "ready"
        update_fields.append("status")

    metadata = (
        artifact.metadata_json if isinstance(artifact.metadata_json, dict) else {}
    )
    if (
        _metadata.SOURCE_DATABASE_IDENTITY_KEY not in metadata
        or _metadata.SOURCE_PURGE_HISTORY_KEY not in metadata
    ):
        raise _primitives.BackupConfigurationError(
            "Cannot resume snapshot "
            f"'{snapshot.snapshot_id}' because its authoritative dump artifact "
            "records no capture-time source database identity and purge history; "
            "capture a new snapshot instead."
        )

    if update_fields:
        _persistence.save_artifact(
            artifact, update_fields=[*update_fields, "updated_at"]
        )
    return local_path


def _resume_child_descriptors(snapshot: Any, artifact: Any) -> dict[str, Any]:
    """Return the refreshed child-descriptor document for a resumed snapshot."""
    child_descriptors_json = deepcopy(
        snapshot.child_descriptors_json
        if isinstance(snapshot.child_descriptors_json, dict)
        else {}
    )
    child_descriptors_json["database"] = _paths._build_snapshot_database_descriptor(
        snapshot,
        artifact,
    )
    sidecars = child_descriptors_json.get("sidecars")
    if not isinstance(sidecars, dict):
        child_descriptors_json["sidecars"] = {}
    return child_descriptors_json


def _resume_backup_capture(
    snapshot_id: str,
    *,
    initiated_by: AbstractBaseUser | None = None,
    trigger: str,
    policy: BackupPolicySnapshot,
    shell_runner: ShellCommandRunner | None,
    remote_uploader: _RemoteUploader | None,
    remote_deleter: _RemoteDeleter | None,
    now: datetime,
) -> Any:
    """Resume an incomplete snapshot capture using the existing snapshot id."""
    snapshot = _state.get_backup_snapshot(snapshot_id)
    resolved_policy = _validate_resume_preconditions(snapshot, policy)

    snapshot_lock_directory = _paths._build_snapshot_lock_directory(snapshot)
    _primitives._ensure_private_directory(snapshot_lock_directory)

    with _lock._backup_creation_lock(snapshot_lock_directory, now=now):
        with _capture_snapshot_error_context(snapshot):
            _persistence.refresh_snapshot(snapshot)
            previous_failure_note = snapshot.failure_note.strip()
            snapshot_root = Path(snapshot.local_root_path)
            _primitives._ensure_private_directory(snapshot_root.parent)
            _primitives._ensure_private_directory(snapshot_root)
            database_directory = snapshot_root / _primitives._SNAPSHOT_DB_DIRECTORY_NAME
            _primitives._ensure_private_directory(database_directory)

            artifact = snapshot.authoritative_dump

            if artifact is None:
                backup_connection = _connection.resolve_guarded_backup_connection(
                    django.db.connections["default"].settings_dict,
                    operation="capture",
                )
                engine = str(backup_connection.settings.get("ENGINE", ""))
                database_name = str(backup_connection.settings.get("NAME", ""))
                artifact, local_path = _resume_new_artifact(
                    snapshot,
                    database_directory,
                    engine=engine,
                    database_name=database_name,
                    resolved_policy=resolved_policy,
                    shell_runner=shell_runner,
                    initiated_by=initiated_by,
                    trigger=trigger,
                    now=now,
                    backup_connection=backup_connection,
                )
                snapshot.authoritative_dump = artifact
            else:
                local_path = _resume_existing_artifact(
                    artifact, snapshot, resolved_policy
                )

            child_descriptors_json = _resume_child_descriptors(snapshot, artifact)
            _verification_publication._save_snapshot_preserving_verification_descriptor(
                snapshot,
                child_descriptors_json,
                _verification_publication._snapshot_sidecar_descriptor(
                    snapshot,
                    _primitives._PROMOTION_VERIFICATION_FILENAME,
                ),
                [
                    "authoritative_dump",
                    "child_descriptors_json",
                    "updated_at",
                ],
                verify_live=False,
            )

            return _complete_capture_after_dump(
                artifact,
                snapshot,
                resolved_policy=resolved_policy,
                local_path=local_path,
                remote_uploader=remote_uploader,
                remote_deleter=remote_deleter,
                child_descriptors_json=child_descriptors_json,
                previous_failure_note=previous_failure_note,
                now=now,
            )


def create_backup(
    *,
    initiated_by: AbstractBaseUser | None = None,
    trigger: str = "manual",
    policy: BackupPolicySnapshot | None = None,
    shell_runner: ShellCommandRunner | None = None,
    remote_uploader: _RemoteUploader | None = None,
    remote_deleter: _RemoteDeleter | None = None,
    now: datetime | None = None,
    resume_snapshot_id: str | None = None,
) -> Any:
    """Create a backup artifact, optionally offloading it to private remote storage."""
    resolved_policy = policy or _policy._load_active_policy_snapshot()
    backup_started_at = now or datetime.now(timezone.utc)

    if resume_snapshot_id is not None:
        return _resume_backup_capture(
            resume_snapshot_id,
            initiated_by=initiated_by,
            trigger=trigger,
            policy=resolved_policy,
            shell_runner=shell_runner,
            remote_uploader=remote_uploader,
            remote_deleter=remote_deleter,
            now=backup_started_at,
        )

    issues = _policy._validate_policy_snapshot_internal(resolved_policy)
    if issues:
        raise _primitives.BackupConfigurationError("; ".join(issues))

    local_directory = _paths.get_local_backup_directory(resolved_policy)
    _primitives._ensure_private_directory(local_directory)

    with _lock._backup_creation_lock(local_directory, now=backup_started_at):
        default_connection_settings = django.db.connections["default"].settings_dict
        backup_connection = _connection.resolve_guarded_backup_connection(
            default_connection_settings,
            operation="capture",
        )
        engine = str(backup_connection.settings.get("ENGINE", ""))
        database_name = str(backup_connection.settings.get("NAME", ""))
        previous_failure_note = ""
        snapshot_id = _primitives._mint_snapshot_id()
        snapshot_root = _paths._build_snapshot_local_root(resolved_policy, snapshot_id)
        _primitives._ensure_private_directory(snapshot_root.parent)
        _primitives._ensure_private_directory(snapshot_root)
        database_directory = snapshot_root / _primitives._SNAPSHOT_DB_DIRECTORY_NAME
        _primitives._ensure_private_directory(database_directory)
        snapshot = _create_pending_capture_snapshot(
            snapshot_id=snapshot_id,
            snapshot_root=snapshot_root,
            resolved_policy=resolved_policy,
        )
        with _capture_snapshot_error_context(snapshot):
            try:
                source_database_identity = _metadata._source_database_identity(
                    default_connection_settings
                )
                source_purge_history = _metadata._collect_source_purge_history()
                (
                    local_path,
                    backup_format,
                    filename,
                    database_server_version,
                    database_server_major,
                    dump_client_version,
                    dump_client_major,
                ) = _metadata._create_database_dump(
                    engine,
                    resolved_policy,
                    shell_runner=shell_runner,
                    now=backup_started_at,
                    database_directory=database_directory,
                    operation="backup creation",
                    backup_connection=backup_connection,
                )
            except Exception as exc:
                if snapshot_root.exists():
                    shutil.rmtree(snapshot_root)
                _state._mark_snapshot_failed(
                    snapshot,
                    failure_note=f"snapshot preparation failed: {exc}",
                )
                if isinstance(exc, _SAFE_CAPTURE_EXCEPTIONS):
                    # Keep the classified stage/exit and add the snapshot identity.
                    raise _capture_refusal_with_snapshot(
                        snapshot, exc, stage="Snapshot capture failed"
                    ) from exc
                raise _primitives.BackupError(
                    f"Snapshot capture failed for snapshot '{snapshot.snapshot_id}': {exc}"
                ) from exc

            try:
                checksum = _primitives._compute_sha256(local_path)
                size_bytes = local_path.stat().st_size
            except Exception as exc:
                cleanup_failure = _lock._cleanup_local_backup_file(local_path)
                failure_note = f"snapshot dump creation failed: {exc}"
                if cleanup_failure is not None:
                    failure_note += f"; cleanup failed: {cleanup_failure}"
                _state._mark_snapshot_failed(snapshot, failure_note=failure_note)
                if cleanup_failure is not None:
                    exc.add_note(
                        f"Failed to clean up partial backup file '{local_path}': {cleanup_failure}"
                    )
                raise _primitives.BackupError(
                    f"Snapshot capture failed for snapshot '{snapshot.snapshot_id}': {exc}"
                ) from exc

            try:
                metadata = _metadata._build_backup_metadata(
                    created_at=backup_started_at,
                    backup_format=backup_format,
                    database_engine=engine,
                    database_name=database_name,
                    target_mode=resolved_policy.target_mode,
                    database_server_version=database_server_version,
                    database_server_major=database_server_major,
                    dump_client_version=dump_client_version,
                    dump_client_major=dump_client_major,
                    source_database_identity=source_database_identity,
                    source_purge_history=source_purge_history,
                )
                metadata["snapshot_id"] = snapshot.snapshot_id
                if snapshot.remote_root_key:
                    metadata["snapshot_remote_root_key"] = snapshot.remote_root_key
            except Exception as exc:
                # The dump bytes are readable and already hashed; retain them
                # as an uncataloged dump instead of deleting the snapshot root.
                # Persist an authored stage only: later snapshot reports
                # print the stored note, so it carries no raw diagnostics.
                _state._mark_snapshot_failed(
                    snapshot,
                    failure_note=_RETAINED_METADATA_FAILURE_NOTE,
                )
                raise _metadata_failure_with_retained_dump(
                    snapshot_id=snapshot.snapshot_id,
                    filename=filename,
                    local_path=local_path,
                    backup_format=backup_format,
                    size_bytes=size_bytes,
                    checksum_sha256=checksum,
                ) from exc

            try:
                artifact = _persistence.create_artifact(
                    filename=filename,
                    storage_target=(
                        "private_remote"
                        if resolved_policy.target_mode == "private_remote"
                        else "local"
                    ),
                    local_path=str(local_path),
                    remote_bucket_name=resolved_policy.remote_bucket_name,
                    remote_endpoint_url=resolved_policy.remote_endpoint_url,
                    remote_region_name=resolved_policy.remote_region_name,
                    checksum_sha256=checksum,
                    size_bytes=size_bytes,
                    backup_format=backup_format,
                    database_engine=engine,
                    database_name=database_name,
                    database_server_major=database_server_major,
                    dump_client_major=dump_client_major,
                    metadata_json=metadata,
                    initiated_by=initiated_by,
                    trigger=trigger,
                )
            except Exception as exc:
                raise _attach_capture_dump_details(
                    _attach_capture_failure_stage(
                        exc, "database dump catalog write failed"
                    ),
                    filename=filename,
                    local_path=str(local_path),
                    backup_format=backup_format,
                    size_bytes=size_bytes,
                    checksum_sha256=checksum,
                )
            child_descriptors_json: dict[str, Any] = {
                "database": _paths._build_snapshot_database_descriptor(
                    snapshot, artifact
                ),
                "sidecars": {},
            }
            snapshot.authoritative_dump = artifact
            _verification_publication._save_snapshot_preserving_verification_descriptor(
                snapshot,
                child_descriptors_json,
                _verification_publication._snapshot_sidecar_descriptor(
                    snapshot,
                    _primitives._PROMOTION_VERIFICATION_FILENAME,
                ),
                [
                    "authoritative_dump",
                    "child_descriptors_json",
                    "updated_at",
                ],
                verify_live=False,
            )

            return _complete_capture_after_dump(
                artifact,
                snapshot,
                resolved_policy=resolved_policy,
                local_path=local_path,
                remote_uploader=remote_uploader,
                remote_deleter=remote_deleter,
                child_descriptors_json=child_descriptors_json,
                previous_failure_note=previous_failure_note,
                now=backup_started_at,
            )
