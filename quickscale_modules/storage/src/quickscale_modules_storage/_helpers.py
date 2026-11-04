"""Storage helper utilities for QuickScale modules."""

from __future__ import annotations

import hashlib
import posixpath
import re
from dataclasses import dataclass
from datetime import datetime, timezone as dt_timezone
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse
from uuid import UUID, uuid4

from django.core.exceptions import ImproperlyConfigured
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone
from django.utils.text import slugify
from PIL import Image, UnidentifiedImageError

from quickscale_modules_storage.exceptions import StorageError


IMAGE_BOMB_VALIDATION_ERROR = "Image exceeds safe pixel limit"

#: the fixed extension for each Pillow format the modules accept. A
#: stored name never takes its extension from the client-supplied filename;
#: an unrecognized or absent format resolves to ``.bin``.
_IMAGE_EXTENSION_BY_FORMAT: dict[str, str] = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
    "GIF": ".gif",
    "BMP": ".bmp",
    "TIFF": ".tif",
}


def _image_extension_for_format(image_format: str | None) -> str:
    """Return the fixed extension for a validated Pillow image format."""
    return _IMAGE_EXTENSION_BY_FORMAT.get(str(image_format or "").upper(), ".bin")


#: the content type for each Pillow format the modules accept. A stored
#: upload takes its content type from the decoded image, never from the
#: client-supplied value.
_IMAGE_CONTENT_TYPE_BY_FORMAT: dict[str, str] = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "GIF": "image/gif",
}


def _image_content_type_for_format(image_format: str | None) -> str:
    """Return the content type for a validated Pillow image format."""
    return _IMAGE_CONTENT_TYPE_BY_FORMAT.get(
        str(image_format or "").upper(), "application/octet-stream"
    )


@dataclass(frozen=True)
class StorageBackendSelection:
    """Resolved storage backend selection and optional provider options."""

    backend: str
    django_backend: str
    use_s3_compatible: bool
    options: dict[str, Any]


@dataclass(frozen=True)
class ValidatedUpload:
    """Validated upload metadata returned by `validate_file_upload`."""

    size_bytes: int
    content_type: str
    width: int
    height: int
    format: str


def _setting(settings_obj: Any | Mapping[str, Any], key: str) -> Any:
    """Return one declared storage setting, without a default (rule 3).

    ``settings_obj`` is Django settings or a mapping (backup-engine and test
    callers pass either).  An absent setting fails loudly instead of silently
    resolving to a fallback; in a running project the startup check has
    already refused that state.
    """
    if isinstance(settings_obj, Mapping):
        try:
            return settings_obj[key]
        except KeyError:
            raise ImproperlyConfigured(f"{key} setting is required.") from None
    try:
        return getattr(settings_obj, key)
    except AttributeError:
        raise ImproperlyConfigured(f"{key} setting is required.") from None


def _normalize_backend(raw_backend: str | None) -> str:
    """Normalize a storage backend name or raise ImproperlyConfigured.

    Rejects missing, empty, and unrecognized values instead of silently
    falling back to ``local``.
    """
    if not raw_backend or not raw_backend.strip():
        raise ImproperlyConfigured("QUICKSCALE_STORAGE_BACKEND setting is required.")
    backend = raw_backend.strip().lower()
    if backend in {"filesystem", "file", "local"}:
        return "local"
    if backend in {"s3", "r2"}:
        return backend
    raise ImproperlyConfigured(
        "QUICKSCALE_STORAGE_BACKEND must be one of 'local', 's3', or 'r2', "
        f"got {raw_backend!r}"
    )


def _normalize_media_prefix(media_url: str) -> str:
    cleaned = (media_url or "").strip()
    if not cleaned:
        raise ImproperlyConfigured("MEDIA_URL setting is required.")
    if (
        not cleaned.startswith("/")
        and not cleaned.startswith("http://")
        and not cleaned.startswith("https://")
    ):
        cleaned = "/" + cleaned
    if not cleaned.endswith("/"):
        cleaned += "/"
    return cleaned


def select_storage_backend(
    settings_obj: Any | Mapping[str, Any],
) -> StorageBackendSelection:
    """Resolve local vs S3-compatible backend settings from Django settings.

    Rule 3: every declared setting is read directly with no default; an absent
    setting raises rather than resolving to a fallback, and an invalid backend
    value raises ``ImproperlyConfigured``.  In a running project the module's
    startup check has already refused both states.
    """
    raw_backend = _setting(settings_obj, "QUICKSCALE_STORAGE_BACKEND")
    backend = _normalize_backend(str(raw_backend))

    if backend == "local":
        return StorageBackendSelection(
            backend="local",
            django_backend="django.core.files.storage.FileSystemStorage",
            use_s3_compatible=False,
            options={},
        )

    options: dict[str, Any] = {
        "bucket_name": str(_setting(settings_obj, "AWS_STORAGE_BUCKET_NAME")).strip(),
        "endpoint_url": str(_setting(settings_obj, "AWS_S3_ENDPOINT_URL")).strip(),
        "region_name": str(_setting(settings_obj, "AWS_S3_REGION_NAME")).strip(),
        "access_key_id": str(_setting(settings_obj, "AWS_ACCESS_KEY_ID")).strip(),
        "secret_access_key": str(
            _setting(settings_obj, "AWS_SECRET_ACCESS_KEY")
        ).strip(),
        "default_acl": str(_setting(settings_obj, "AWS_DEFAULT_ACL")).strip(),
        "querystring_auth": bool(_setting(settings_obj, "AWS_QUERYSTRING_AUTH")),
    }

    return StorageBackendSelection(
        backend=backend,
        django_backend="quickscale_modules_storage._backends.UniqueKeyS3Storage",
        use_s3_compatible=True,
        options=options,
    )


def _build_s3_storage_kwargs(selection: StorageBackendSelection) -> dict[str, Any]:
    """Build safe kwargs for initializing an s3-compatible storage backend."""
    kwargs: dict[str, Any] = {
        "bucket_name": str(selection.options.get("bucket_name", "")).strip(),
        "querystring_auth": bool(selection.options.get("querystring_auth", False)),
        "default_acl": str(selection.options.get("default_acl", "")).strip(),
    }
    if endpoint_url := str(selection.options.get("endpoint_url", "")).strip():
        kwargs["endpoint_url"] = endpoint_url
    if region_name := str(selection.options.get("region_name", "")).strip():
        kwargs["region_name"] = region_name
    if access_key := str(selection.options.get("access_key_id", "")).strip():
        kwargs["access_key"] = access_key
    if secret_key := str(selection.options.get("secret_access_key", "")).strip():
        kwargs["secret_key"] = secret_key
    return kwargs


def list_s3_compatible_media_inventory(
    settings_obj: Any | Mapping[str, Any],
    *,
    storage_factory: type[Any] | None = None,
) -> list[dict[str, Any]]:
    """List private s3-compatible media objects without exposing credential values."""
    selection = select_storage_backend(settings_obj)
    if not selection.use_s3_compatible:
        raise ValueError(
            "S3-compatible media inventory requires an s3-compatible backend"
        )

    bucket_name = str(selection.options.get("bucket_name", "")).strip()
    if not bucket_name:
        raise ValueError(
            "S3-compatible media inventory requires AWS_STORAGE_BUCKET_NAME"
        )

    resolved_storage_factory = storage_factory
    if resolved_storage_factory is None:
        from quickscale_modules_storage._backends import UniqueKeyS3Storage

        resolved_storage_factory = UniqueKeyS3Storage

    storage = resolved_storage_factory(**_build_s3_storage_kwargs(selection))
    location_prefix = str(getattr(storage, "location", "") or "").strip().strip("/")
    key_prefix = f"{location_prefix}/" if location_prefix else ""
    paginator = storage.connection.meta.client.get_paginator("list_objects_v2")
    paginate_kwargs: dict[str, Any] = {"Bucket": bucket_name}
    if key_prefix:
        paginate_kwargs["Prefix"] = key_prefix

    inventory: list[dict[str, Any]] = []
    for page in paginator.paginate(**paginate_kwargs):
        for entry in page.get("Contents", []):
            key = str(entry.get("Key") or "").strip()
            if not key or key.endswith("/"):
                continue

            relative_path = (
                key[len(key_prefix) :]
                if key_prefix and key.startswith(key_prefix)
                else key
            )
            inventory_item: dict[str, Any] = {
                "relative_path": relative_path,
                "storage_key": key,
                "size_bytes": int(entry.get("Size") or 0),
            }
            provider_etag = str(entry.get("ETag") or "").strip('"')
            if provider_etag:
                inventory_item["provider_etag"] = provider_etag

            last_modified = entry.get("LastModified")
            if isinstance(last_modified, datetime):
                inventory_item["modified_at"] = last_modified.astimezone(
                    dt_timezone.utc
                ).isoformat()

            inventory.append(inventory_item)

    return inventory


def list_local_media_inventory(media_root: str | Path) -> list[dict[str, Any]]:
    """List the regular files under one local media root.

    The entry shape matches :func:`list_s3_compatible_media_inventory` on the
    fields both backends share: ``relative_path``, ``size_bytes`` and
    ``modified_at``.  A root that does not exist yet is an empty inventory; a
    blank setting or a non-directory root is a configuration error and raises
    ``ValueError`` instead of reporting a misleading empty set.
    """
    root_text = str(media_root or "").strip()
    if not root_text:
        raise ValueError("Local media inventory requires MEDIA_ROOT")
    root = Path(root_text)
    if not root.exists():
        return []
    if not root.is_dir():
        raise ValueError(f"MEDIA_ROOT is not a directory: {root}")

    inventory: list[dict[str, Any]] = []
    for file_path in sorted(path for path in root.rglob("*") if path.is_file()):
        file_stats = file_path.stat()
        inventory.append(
            {
                "relative_path": file_path.relative_to(root).as_posix(),
                "size_bytes": file_stats.st_size,
                "modified_at": datetime.fromtimestamp(
                    file_stats.st_mtime,
                    tz=dt_timezone.utc,
                ).isoformat(),
            }
        )
    return inventory


#: The leading segment every new upload carries: ``org/<id>/`` or
#: ``user/<id>/``.  Keys outside this shape were written before owner-scoped
#: upload paths and have no owner to scope a deletion to.
_OWNER_SCOPED_KEY = re.compile(r"^(?:org|user)/[^/]+/")


def is_owner_scoped_media_key(relative_path: str) -> bool:
    """Return whether a media key begins with an owner-scoped segment."""
    normalized = str(relative_path).strip().lstrip("/")
    return _OWNER_SCOPED_KEY.match(normalized) is not None


def make_cache_friendly_name(
    filename: str,
    *,
    content: bytes | None = None,
    version: str | None = None,
) -> str:
    """Build an immutable-style filename segment with deterministic hash support."""
    stem = slugify(Path(filename).stem) or "asset"

    if content is not None:
        digest = hashlib.sha256(content).hexdigest()[:16]
    else:
        seed = f"{filename}:{version or ''}:{uuid4().hex}"
        digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]

    if version:
        normalized_version = slugify(version) or "v1"
        return f"{stem}-{normalized_version}-{digest}"

    return f"{stem}-{digest}"


def _owner_identifier(owner: Any) -> str:
    """Return a path-safe identity for an owner instance or its primary key.

    An organization contributes its UUID's compact hex form, so an object key
    stays short at Django's default media length.  Any other saved owner (the
    default integer user key) contributes its decimal form.  An unsaved model
    instance is refused even when its primary key was preallocated (an
    ``Organization`` receives its UUID in ``__init__``); a caller may still
    pass a bare primary key, which the caller is responsible for having saved.
    """
    owner_state = getattr(owner, "_state", None)
    if owner_state is not None and getattr(owner_state, "adding", False):
        raise StorageError("A media owner must be saved before media is stored")

    identifier = getattr(owner, "pk", owner)
    if identifier is None:
        raise StorageError("A media owner requires a saved primary key")

    if isinstance(identifier, UUID):
        return identifier.hex

    text = str(identifier).strip()
    try:
        return UUID(text).hex
    except AttributeError, ValueError:
        pass

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", text):
        raise StorageError("A media owner identifier must be path-safe")
    return text


def _owner_segment(owner_kind: str, owner: Any) -> str:
    """Return the leading ``org/<id>`` or ``user/<id>`` key segment."""
    return f"{owner_kind}/{_owner_identifier(owner)}"


def _build_upload_path(
    module_name: str,
    *,
    asset_kind: str,
    filename: str,
    owner_segment: str,
    image_format: str | None,
    now: datetime | None,
    content: bytes | None,
    version: str | None,
) -> str:
    """Build one owner-scoped, cache-friendly upload path."""
    timestamp = now or timezone.now()
    module_segment = slugify(module_name) or "module"
    kind_segment = slugify(asset_kind) or "asset"
    extension = _image_extension_for_format(image_format)
    name = make_cache_friendly_name(filename, content=content, version=version)
    return (
        f"{owner_segment}/{module_segment}/{kind_segment}/"
        f"{timestamp:%Y/%m}/{name}{extension}"
    )


def build_upload_path(
    module_name: str,
    *,
    asset_kind: str,
    filename: str,
    organization: Any,
    image_format: str | None = None,
    now: datetime | None = None,
    content: bytes | None = None,
    version: str | None = None,
) -> str:
    """Build an organization-owned, cache-friendly upload path.

    Rule 23: keyword-only after the one leading subject and ``organization``
    required, so the service writes exactly the organization it is given.  The
    key carries its owner first — ``org/<uuid-hex>/`` — so an organization
    purge can scope its objects by prefix and an inventory can tell a
    pre-owner key from an owned one.  An unsaved owner is refused with
    :class:`StorageError` rather than stored unowned.  The stored extension is
    the fixed mapping of the validated ``image_format``
    (``validate_file_upload``'s return), never the client-supplied filename.
    """
    return _build_upload_path(
        module_name,
        asset_kind=asset_kind,
        filename=filename,
        owner_segment=_owner_segment("org", organization),
        image_format=image_format,
        now=now,
        content=content,
        version=version,
    )


def build_user_upload_path(
    module_name: str,
    *,
    asset_kind: str,
    filename: str,
    user: Any,
    image_format: str | None = None,
    now: datetime | None = None,
    content: bytes | None = None,
    version: str | None = None,
) -> str:
    """Build a user-owned, cache-friendly upload path.

    The user counterpart of :func:`build_upload_path`: the key carries the
    saved user's ``user/<id>/`` segment, for media with no organization owner
    (an author avatar or an editor upload).  An unsaved user is refused with
    :class:`StorageError`.
    """
    return _build_upload_path(
        module_name,
        asset_kind=asset_kind,
        filename=filename,
        owner_segment=_owner_segment("user", user),
        image_format=image_format,
        now=now,
        content=content,
        version=version,
    )


def build_public_media_url(
    stored_reference: str,
    *,
    request: Any | None = None,
    public_base_url: str | None = None,
    media_url: str,
) -> str:
    """Build a public media URL from a storage path or relative/absolute reference.

    Rule 3: the manifest owns the media prefix's only default.  A caller
    supplies the applied setting, and a blank value fails closed instead of
    falling back to a code literal.
    """
    reference = (stored_reference or "").strip()
    if not reference:
        return ""

    parsed = urlparse(reference)
    if parsed.scheme and parsed.netloc:
        return reference

    if public_base_url and public_base_url.strip():
        base = public_base_url.rstrip("/")
        return f"{base}/{reference.lstrip('/')}"

    normalized_media_url = _normalize_media_prefix(media_url)

    if reference.startswith("/"):
        relative_path = reference
    else:
        relative_path = f"{normalized_media_url}{reference.lstrip('/')}"

    if request is not None:
        return request.build_absolute_uri(relative_path)

    return relative_path


def _reject_oversized_pixel_budget(*, width: int, height: int) -> None:
    """Reject a header-only image whose pixel count exceeds Pillow's guard.

    The check reads the header-derived dimensions, before ``load()``
    decodes the pixels, so a highly compressed image cannot allocate its
    full bitmap only to be rejected by the format or dimension caps.
    """
    max_pixels = Image.MAX_IMAGE_PIXELS
    if max_pixels is not None and width * height > int(max_pixels):
        raise ValueError(IMAGE_BOMB_VALIDATION_ERROR)


def validate_file_upload(
    uploaded_file: UploadedFile,
    *,
    max_size_bytes: int,
    allowed_image_formats: set[str],
    max_width: int | None = None,
    max_height: int | None = None,
) -> ValidatedUpload:
    """Validate an uploaded image without decoding past a failing cap.

    The byte cap runs first; the header then supplies the format and
    dimensions, which the format, dimension, and pixel-budget checks judge
    before ``load()`` proves the payload decodes.
    """
    size_bytes = int(uploaded_file.size or 0)
    if size_bytes > max_size_bytes:
        raise ValueError(f"File exceeds maximum upload size of {max_size_bytes} bytes")

    try:
        uploaded_file.seek(0)
        image = Image.open(uploaded_file)

        image_format = str(image.format or "").upper()
        if image_format not in allowed_image_formats:
            allowed_list = ", ".join(sorted(allowed_image_formats))
            raise ValueError(
                f"Unsupported image format. Allowed formats: {allowed_list}"
            )

        width = int(image.width)
        height = int(image.height)

        if max_width is not None and width > max_width:
            raise ValueError(f"Image width exceeds maximum of {max_width} pixels")

        if max_height is not None and height > max_height:
            raise ValueError(f"Image height exceeds maximum of {max_height} pixels")

        _reject_oversized_pixel_budget(width=width, height=height)

        image.load()
    except Image.DecompressionBombError as exc:
        raise ValueError(IMAGE_BOMB_VALIDATION_ERROR) from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Unsupported or invalid image file") from exc
    finally:
        uploaded_file.seek(0)

    content_type = str(uploaded_file.content_type or "application/octet-stream")

    return ValidatedUpload(
        size_bytes=size_bytes,
        content_type=content_type,
        width=width,
        height=height,
        format=image_format,
    )


def sanitize_relative_media_path(path: str) -> str:
    """Return a normalized relative media path without leading slash traversal."""
    normalized = re.sub(r"^/+", "", path.strip())
    return posixpath.normpath(normalized).lstrip("./")


__all__ = [
    "StorageBackendSelection",
    "ValidatedUpload",
    "build_public_media_url",
    "build_upload_path",
    "build_user_upload_path",
    "is_owner_scoped_media_key",
    "list_local_media_inventory",
    "list_s3_compatible_media_inventory",
    "make_cache_friendly_name",
    "sanitize_relative_media_path",
    "select_storage_backend",
    "validate_file_upload",
]
