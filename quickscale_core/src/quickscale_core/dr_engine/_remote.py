"""Private remote (S3-compatible) upload, materialize, and delete operations."""

from __future__ import annotations


from pathlib import Path
from quickscale_core.dr_engine._types import _RemoteDeleter
from quickscale_core.dr_engine._types import _RemoteUploader
from quickscale_core.dr_engine._primitives import BackupPolicySnapshot
from typing import Any


import quickscale_core._dr_remote_storage as _dr_remote_storage
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_core.dr_engine._paths as _paths
import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine._state as _state
import shutil


def _resolve_private_remote_credentials(
    policy: BackupPolicySnapshot,
) -> tuple[str, str]:
    """Resolve runtime private-remote credentials from the configured env vars."""
    access_key_id = policy.resolve_remote_access_key_id()
    secret_access_key = policy.resolve_remote_secret_access_key()

    if not access_key_id:
        raise _primitives.BackupConfigurationError(
            "Environment variable "
            f"'{policy.remote_access_key_id_env_var.strip()}' is required for "
            "private_remote backups"
        )
    if not secret_access_key:
        raise _primitives.BackupConfigurationError(
            "Environment variable "
            f"'{policy.remote_secret_access_key_env_var.strip()}' is required for "
            "private_remote backups"
        )

    return access_key_id, secret_access_key


def _upload_to_private_remote(local_path: Path, policy: BackupPolicySnapshot) -> str:
    access_key_id, secret_access_key = _resolve_private_remote_credentials(policy)

    options: dict[str, Any] = {
        "bucket_name": policy.remote_bucket_name,
        "querystring_auth": True,
        "default_acl": "",
    }
    if policy.remote_endpoint_url.strip():
        options["endpoint_url"] = policy.remote_endpoint_url.strip()
    if policy.remote_region_name.strip():
        options["region_name"] = policy.remote_region_name.strip()
    options["access_key"] = access_key_id
    options["secret_key"] = secret_access_key

    remote_prefix = policy.remote_prefix.strip().strip("/")
    remote_key = (
        f"{remote_prefix}/{local_path.name}" if remote_prefix else local_path.name
    )
    _dr_remote_storage.upload_file_to_s3(local_path, remote_key, options)
    return remote_key


def _materialize_private_remote_key(
    remote_key: str,
    policy: BackupPolicySnapshot,
    destination: Path,
) -> None:
    from storages.backends.s3 import S3Storage
    from storages.utils import clean_name

    access_key_id, secret_access_key = _resolve_private_remote_credentials(policy)

    options: dict[str, Any] = {
        "bucket_name": policy.remote_bucket_name,
        "querystring_auth": True,
        "default_acl": "",
    }
    if policy.remote_endpoint_url.strip():
        options["endpoint_url"] = policy.remote_endpoint_url.strip()
    if policy.remote_region_name.strip():
        options["region_name"] = policy.remote_region_name.strip()
    options["access_key"] = access_key_id
    options["secret_key"] = secret_access_key

    storage = S3Storage(**options)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        # The storage API's ``open()`` spools each whole object in memory
        # (``AWS_S3_MAX_MEMORY_SIZE`` defaults to unbounded), so stream
        # through the provider client's chunked download instead, the same
        # idiom the media paths use. The object key goes through the storage's
        # own normalization, exactly as its read and write paths do, so an
        # ``AWS_LOCATION`` prefix applies to the download as well.
        provider_key = storage._normalize_name(clean_name(remote_key))
        with destination.open("wb") as destination_handle:
            storage.connection.meta.client.download_fileobj(
                policy.remote_bucket_name,
                provider_key,
                destination_handle,
            )
    except Exception as exc:
        _lock._cleanup_local_backup_file(destination)
        raise _primitives.BackupStageError(
            f"Private remote materialization failed for {remote_key}; check the "
            "configured private-remote credentials, bucket and object."
        ) from exc


def _delete_private_remote_key(remote_key: str, policy: BackupPolicySnapshot) -> None:
    access_key_id, secret_access_key = _resolve_private_remote_credentials(policy)

    options: dict[str, Any] = {
        "bucket_name": policy.remote_bucket_name,
        "querystring_auth": True,
        "default_acl": "",
    }
    if policy.remote_endpoint_url.strip():
        options["endpoint_url"] = policy.remote_endpoint_url.strip()
    if policy.remote_region_name.strip():
        options["region_name"] = policy.remote_region_name.strip()
    options["access_key"] = access_key_id
    options["secret_key"] = secret_access_key

    _dr_remote_storage.delete_s3_key(remote_key, options)


def _upload_snapshot_child_to_private_remote(
    local_path: Path,
    *,
    policy: BackupPolicySnapshot,
    snapshot_remote_root: str,
    relative_path: str,
    remote_uploader: _RemoteUploader,
) -> str:
    """Upload one snapshot child while preserving the snapshot-relative remote layout."""
    relative_parent = Path(relative_path).parent.as_posix()
    remote_prefix = snapshot_remote_root
    if relative_parent not in {"", "."}:
        remote_prefix = f"{snapshot_remote_root}/{relative_parent}"
    return remote_uploader(
        local_path,
        _paths._replace_policy_remote_prefix(policy, remote_prefix),
    )


def _snapshot_remote_keys(snapshot: Any) -> set[str]:
    """Return every remote key recorded for one stored snapshot."""
    child_descriptors_json = (
        snapshot.child_descriptors_json
        if isinstance(snapshot.child_descriptors_json, dict)
        else {}
    )
    remote_keys: set[str] = set()

    database_descriptor = child_descriptors_json.get("database")
    if isinstance(database_descriptor, dict):
        remote_key = str(database_descriptor.get("remote_key", "")).strip()
        if remote_key:
            remote_keys.add(remote_key)

    sidecars = child_descriptors_json.get("sidecars")
    if isinstance(sidecars, dict):
        for descriptor in sidecars.values():
            if not isinstance(descriptor, dict):
                continue
            remote_key = str(descriptor.get("remote_key", "")).strip()
            if remote_key:
                remote_keys.add(remote_key)

    media_descriptor = child_descriptors_json.get("media")
    if isinstance(media_descriptor, dict):
        media_remote_keys = media_descriptor.get("remote_keys")
        if isinstance(media_remote_keys, list):
            remote_keys.update(
                str(remote_key).strip()
                for remote_key in media_remote_keys
                if str(remote_key).strip()
            )

    artifact = snapshot.authoritative_dump
    if artifact is not None and artifact.remote_key:
        remote_keys.add(artifact.remote_key)
    return remote_keys


def _delete_remote_snapshot_keys(
    remote_keys: set[str],
    artifact: Any,
    policy: BackupPolicySnapshot,
    remote_deleter: _RemoteDeleter | None,
) -> None:
    """Delete every recorded remote key with the snapshot's resolved policy."""
    if not remote_keys:
        return
    deleter = remote_deleter or _delete_private_remote_key
    remote_policy = (
        _state._resolve_artifact_remote_policy(artifact, policy)
        if artifact is not None
        else policy
    )
    for remote_key in sorted(remote_keys):
        deleter(remote_key, remote_policy)


def _path_exists(path: Path) -> bool:
    """Return whether *path* is proven present; access failures propagate.

    ``Path.exists()`` suppresses permission errors into ``False``, which
    would let a cleanup whose storage is merely inaccessible record
    completion while the bytes remain.  Only a proven absence
    (``FileNotFoundError``) counts as gone.
    """
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _remove_local_snapshot_files(snapshot_root: Path | None, artifact: Any) -> None:
    """Remove the snapshot root when present and the artifact's local dump."""
    if snapshot_root is not None and _path_exists(snapshot_root):
        shutil.rmtree(snapshot_root)

    if artifact is not None and artifact.local_path:
        artifact_local_path = Path(artifact.local_path)
        if _path_exists(artifact_local_path):
            artifact_local_path.unlink()


def _snapshot_root(snapshot: Any) -> Path | None:
    """Return a usable snapshot root, never cwd, an ancestor or filesystem root."""
    root_text = str(getattr(snapshot, "local_root_path", "") or "").strip()
    if not root_text:
        return None
    candidate = Path(root_text)
    try:
        resolved = candidate.resolve()
    except FileNotFoundError:
        return None
    cwd = Path.cwd().resolve()
    if resolved == cwd or resolved in cwd.parents or resolved.parent == resolved:
        return None
    return candidate


def _delete_snapshot_storage(
    snapshot: Any,
    *,
    policy: BackupPolicySnapshot,
    remote_deleter: _RemoteDeleter | None = None,
) -> None:
    """Delete all private files associated with one stored snapshot."""
    snapshot_root = _snapshot_root(snapshot)
    artifact = snapshot.authoritative_dump
    remote_keys = _snapshot_remote_keys(snapshot)
    _delete_remote_snapshot_keys(remote_keys, artifact, policy, remote_deleter)
    _remove_local_snapshot_files(snapshot_root, artifact)
