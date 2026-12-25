"""Media runtime resolution and item transfer between local and object stores."""

from __future__ import annotations

import errno
import os
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Any

import quickscale_core.dr_engine._metadata as _metadata
import quickscale_core.dr_engine._primitives as _primitives


# At most this many bytes of one relayed object stay in memory during an
# s3-to-s3 copy; larger objects roll to an on-disk temporary file.
_MEDIA_RELAY_SPOOL_MAX_BYTES = 64 * 1024 * 1024

_POSIX_ACL_XATTR = "system.posix_acl_access"
# Failures that mean a destination carries no POSIX ACL to preserve, rather
# than an error the staged publish must surface.
_NO_ACL_ERRNOS = frozenset(
    value
    for value in (
        getattr(errno, "ENODATA", None),
        getattr(errno, "EINVAL", None),
        getattr(errno, "EOPNOTSUPP", None),
    )
    if value is not None
)


def _destination_acl(target_path: Path) -> bytes | None:
    """Return the destination's POSIX ACL, or None when it carries none."""
    try:
        return os.getxattr(target_path, _POSIX_ACL_XATTR)
    except OSError as exc:
        if exc.errno in _NO_ACL_ERRNOS:
            return None
        raise


def _preserve_destination_metadata(target_path: Path, staging_path: Path) -> None:
    """Carry the destination's access metadata onto the staged replacement.

    Publishing replaces the destination inode, which would otherwise drop a
    named serving grant the previous file carried; mode bits alone do not
    preserve it. An ACL-free destination stays ACL-free: any grant the
    staging file inherited from the directory default is removed before
    publication. Destination ``user.*`` attributes are carried over the
    source copy's attributes. Hosts without the Linux xattr API (for
    example native macOS) keep the mode-only behaviour and publish
    ordinarily.
    """
    if not hasattr(os, "getxattr") or not hasattr(os, "setxattr"):
        return
    acl = _destination_acl(target_path)
    if acl is not None:
        os.setxattr(staging_path, _POSIX_ACL_XATTR, acl)
    elif hasattr(os, "removexattr"):
        try:
            os.removexattr(staging_path, _POSIX_ACL_XATTR)
        except OSError as exc:
            if exc.errno not in _NO_ACL_ERRNOS:
                raise
    if hasattr(os, "listxattr"):
        for name in os.listxattr(target_path):
            if name.startswith("user."):
                os.setxattr(staging_path, name, os.getxattr(target_path, name))


def _preserve_destination_ownership(target_path: Path, staging_path: Path) -> None:
    """Carry the destination's uid and gid onto the staged replacement.

    Publishing replaces the inode, which would otherwise take the operator's
    primary group in place of the serving group the previous file carried.
    When that ownership cannot be preserved, refuse the publish instead of
    silently changing who can read the file; the caller's staging cleanup
    leaves the existing file untouched.
    """
    destination_stat = target_path.stat()
    try:
        os.chown(staging_path, destination_stat.st_uid, destination_stat.st_gid)
    except OSError as exc:
        raise OSError(
            "cannot publish replacement preserving destination ownership "
            f"for {target_path.name!r}"
        ) from exc


def _build_s3_storage_from_selection(selection: Any) -> Any:
    """Construct an s3-compatible storage object from one backend selection."""
    from storages.backends.s3 import S3Storage

    options: dict[str, Any] = {
        "bucket_name": str(selection.options.get("bucket_name", "")).strip(),
        "querystring_auth": bool(selection.options.get("querystring_auth", False)),
        "default_acl": str(selection.options.get("default_acl", "")).strip(),
    }
    if endpoint_url := str(selection.options.get("endpoint_url", "")).strip():
        options["endpoint_url"] = endpoint_url
    if region_name := str(selection.options.get("region_name", "")).strip():
        options["region_name"] = region_name
    if access_key := str(selection.options.get("access_key_id", "")).strip():
        options["access_key"] = access_key
    if secret_key := str(selection.options.get("secret_access_key", "")).strip():
        options["secret_key"] = secret_key
    return S3Storage(**options)


def _resolve_media_runtime(
    settings_obj: Any,
    *,
    require_s3_compatible: bool = False,
) -> dict[str, Any]:
    """Resolve local or s3-compatible media runtime settings."""
    try:
        selection = _metadata._load_storage_helpers().select_storage_backend(
            settings_obj
        )
    except ModuleNotFoundError as exc:
        if exc.name in (
            "quickscale_modules_storage",
            "quickscale_modules_storage.services",
        ):
            selection = None
        else:
            # Storage helper is installed but a sub-dependency is missing.
            # Fail hard — do not silently fall back to local media.
            raise _primitives.BackupConfigurationError(str(exc)) from exc
    except Exception as exc:
        raise _primitives.BackupConfigurationError(str(exc)) from exc

    if selection is not None:
        if require_s3_compatible and not selection.use_s3_compatible:
            raise _primitives.BackupConfigurationError(
                "Railway-target media sync requires an s3-compatible target media backend; "
                "local MEDIA_ROOT is not a supported Railway target."
            )
        if selection.use_s3_compatible:
            bucket_name = str(selection.options.get("bucket_name", "")).strip()
            if not bucket_name:
                raise _primitives.BackupConfigurationError(
                    "S3-compatible media sync requires AWS_STORAGE_BUCKET_NAME"
                )
            return {
                "backend": selection.backend,
                "use_s3_compatible": True,
                "storage": _build_s3_storage_from_selection(selection),
                "bucket_name": bucket_name,
            }
    else:
        # Storage helpers unavailable — fall back to local detection.
        if require_s3_compatible:
            raise _primitives.BackupConfigurationError(
                "Railway-target media sync requires an s3-compatible target media backend; "
                "storage helper is unavailable in this runtime."
            )

    media_root_text = str(
        _metadata._read_setting_value(settings_obj, "MEDIA_ROOT", "")
    ).strip()
    if not media_root_text:
        raise _primitives.BackupConfigurationError(
            "Local media sync requires MEDIA_ROOT to be configured"
        )
    return {
        "backend": "local",
        "use_s3_compatible": False,
        "media_root": Path(media_root_text),
    }


def _storage_location_prefix(storage: Any) -> str:
    """Return the object-key location prefix exactly as transfer keys apply it."""
    return str(getattr(storage, "location", "") or "").strip().strip("/")


def _storage_object_key(storage: Any, relative_path: str) -> str:
    """Build the provider object key for one media item."""
    location_prefix = _storage_location_prefix(storage)
    relative_segment = relative_path.lstrip("/")
    if location_prefix:
        return f"{location_prefix}/{relative_segment}"
    return relative_segment


def _copy_media_item(
    *,
    relative_path: str,
    source_runtime: dict[str, Any],
    target_runtime: dict[str, Any],
) -> bool:
    """Copy one media item between local and s3-compatible runtimes."""
    if not source_runtime["use_s3_compatible"]:
        source_path = Path(source_runtime["media_root"]) / relative_path
        if not source_path.exists():
            return False
        if not target_runtime["use_s3_compatible"]:
            target_path = Path(target_runtime["media_root"]) / relative_path
            if target_path.is_symlink():
                # Publish to the alias's referent so the link (and every
                # other name for the file) keeps pointing at the replaced
                # bytes. A referent outside the media root is unsupported
                # and refuses before anything is staged or written.
                try:
                    # A following stat reports a symlink loop as ELOOP;
                    # non-strict Path.resolve() suppresses that on some
                    # Python versions and would silently replace the link.
                    os.stat(target_path)
                except OSError as exc:
                    if exc.errno == getattr(errno, "ELOOP", None):
                        raise OSError(
                            f"destination symlink loop for {relative_path!r}"
                        ) from exc
                media_root = Path(target_runtime["media_root"]).resolve()
                try:
                    referent_path = target_path.resolve()
                except RuntimeError as exc:
                    raise OSError(
                        f"destination symlink loop for {relative_path!r}"
                    ) from exc
                if not referent_path.is_relative_to(media_root):
                    raise OSError(
                        f"destination symlink for {relative_path!r} escapes "
                        "the media root"
                    )
                target_path = referent_path
            target_path.parent.mkdir(parents=True, exist_ok=True)
            existing_mode = (
                stat.S_IMODE(target_path.stat().st_mode)
                if target_path.exists()
                else None
            )
            # Stage beside the destination and publish only a completed copy:
            # copying straight onto the live path would truncate the previous
            # file before the replacement bytes are complete. The staging name
            # stays short and independent of the destination basename so a
            # valid near-limit filename still fits the filesystem limit.
            staging_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    dir=target_path.parent,
                    prefix=".qs-media-",
                    suffix=".part",
                    delete=False,
                ) as staging_handle:
                    staging_path = Path(staging_handle.name)
            except BaseException:
                # Handle exit included: staging is protected from the moment
                # its path is known.
                if staging_path is not None:
                    staging_path.unlink(missing_ok=True)
                raise
            try:
                shutil.copy2(source_path, staging_path)
                if staging_path.stat().st_size != source_path.stat().st_size:
                    raise OSError(f"incomplete local media copy for {relative_path!r}")
                if existing_mode is not None:
                    _preserve_destination_ownership(target_path, staging_path)
                    # Keep the destination's serving permissions; copy2 would
                    # otherwise replace them with the private snapshot mode.
                    os.chmod(staging_path, existing_mode)
                else:
                    # Snapshot files stay private (0600); a first published copy
                    # gets the process umask so the serving user can read it.
                    current_umask = os.umask(0)
                    os.umask(current_umask)
                    os.chmod(staging_path, 0o666 & ~current_umask)
                if existing_mode is not None:
                    _preserve_destination_metadata(target_path, staging_path)
                staging_path.replace(target_path)
            except BaseException:
                # Any failure after staging begins — the copy, the completeness
                # check, the mode apply, or the publish rename — removes staging.
                staging_path.unlink(missing_ok=True)
                raise
            return True

        target_storage = target_runtime["storage"]
        target_storage.connection.meta.client.upload_file(
            str(source_path),
            target_runtime["bucket_name"],
            _storage_object_key(target_storage, relative_path),
        )
        return True

    source_storage = source_runtime["storage"]
    if not target_runtime["use_s3_compatible"]:
        target_path = Path(target_runtime["media_root"]) / relative_path
        target_path.parent.mkdir(parents=True, exist_ok=True)
        # The storage API's ``open()`` spools each whole object in memory
        # (``AWS_S3_MAX_MEMORY_SIZE`` defaults to unbounded), so stream
        # through the provider client's chunked download instead, into an
        # exclusively created sibling file that replaces the destination
        # only on success.
        download_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=target_path.parent,
                prefix=".qs-media-",
                suffix=".part",
                delete=False,
            ) as download_handle:
                download_path = Path(download_handle.name)
                source_storage.connection.meta.client.download_fileobj(
                    source_runtime["bucket_name"],
                    _storage_object_key(source_storage, relative_path),
                    download_handle,
                )
            # The staging file was created private; publish it with the mode the
            # destination had, or the umask default a plain create would get.
            if target_path.exists():
                shutil.copymode(target_path, download_path)
            else:
                current_umask = os.umask(0)
                os.umask(current_umask)
                os.chmod(download_path, 0o666 & ~current_umask)
            download_path.replace(target_path)
        except Exception:
            # Any failure after staging begins — the download, the mode apply,
            # or the publish rename — removes the staging file.
            if download_path is not None:
                download_path.unlink(missing_ok=True)
            raise
        return True

    target_storage = target_runtime["storage"]
    # S3Storage.open() spools whole objects in memory, so relay through the
    # provider clients via a memory-bounded spool instead of the storage API.
    with tempfile.SpooledTemporaryFile(
        max_size=_MEDIA_RELAY_SPOOL_MAX_BYTES
    ) as staging:
        source_storage.connection.meta.client.download_fileobj(
            source_runtime["bucket_name"],
            _storage_object_key(source_storage, relative_path),
            staging,
        )
        staging.seek(0)
        target_storage.connection.meta.client.upload_fileobj(
            staging,
            target_runtime["bucket_name"],
            _storage_object_key(target_storage, relative_path),
        )
    return True
