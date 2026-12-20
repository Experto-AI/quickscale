"""Public service surface for the QuickScale blog module.

Module Conventions rule 4: another module uses blog only through this file,
and rule 23: exactly ``__all__`` below is the module's public service
surface, public functions take keyword-only parameters after at most one
leading subject, and a service that cannot do what it was asked raises
:class:`BlogError` (rule 10).

The request-shaped upload entry point stays public here because the module's
automation API is the operation's contract; it parses only the request's
``file``/``alt``/``kind`` fields and delegates validation to blog's own
settings and storage's public services.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple, cast

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import UploadedFile
from django.db import DataError, DatabaseError, IntegrityError, connection, transaction
from django.db.models import Model
from django.http import HttpRequest
from django.utils._os import safe_makedirs
from django.utils.text import slugify
from PIL import Image, UnidentifiedImageError
from rest_framework.request import Request

from . import _storage
from .exceptions import (
    BlogError,
    BlogMediaUploadError,
    BlogMediaUploadValidationError,
    BlogPublishConflictError,
    BlogPublishError,
    BlogPublishValidationError,
)
from .models import (
    _SLUG_TAKEN_MESSAGE,
    BlogMediaAsset,
    Category,
    Post,
    Tag,
    _content_image_format,
)


def is_enabled() -> bool:
    """Return whether the module is enabled by ``QS_BLOG_ENABLED``.

    Rule 4: the question a caller asks before using an optional module;
    rule 3: the declared setting is read directly, with no default.
    """
    return bool(settings.QS_BLOG_ENABLED)


__all__ = [
    "BlogError",
    "create_blog_media_asset_from_request",
    "create_published_post_from_payload",
    "is_enabled",
]

IMAGE_BOMB_VALIDATION_ERROR = "Image exceeds safe pixel limit"

logger = logging.getLogger(__name__)

_GUARDED_FILESYSTEM = "filesystem"
_GUARDED_EXACT_BACKEND = "guarded-exact"


class _FileIncarnation(NamedTuple):
    device: int
    inode: int
    size: int
    mtime_ns: int
    ctime_ns: int


def _file_incarnation_from_stat(stat_result: os.stat_result) -> _FileIncarnation:
    """Build a file incarnation token from one stat result."""
    return _FileIncarnation(
        stat_result.st_dev,
        stat_result.st_ino,
        stat_result.st_size,
        stat_result.st_mtime_ns,
        stat_result.st_ctime_ns,
    )


def _current_file_incarnation(path: str) -> _FileIncarnation:
    """Return the current object identity at *path*, without following links."""
    return _file_incarnation_from_stat(os.stat(path, follow_symlinks=False))


def _write_filesystem_exact(
    storage: FileSystemStorage, *, final_name: str, content: ContentFile
) -> tuple[str, _FileIncarnation]:
    """Create *final_name* exclusively with the stock permissions and no retry."""
    full_path = storage.path(final_name)
    directory = os.path.dirname(full_path)
    directory_mode = storage.directory_permissions_mode
    try:
        if directory_mode is not None:
            safe_makedirs(directory, directory_mode, exist_ok=True)
        else:
            os.makedirs(directory, exist_ok=True)
    except FileExistsError as exc:
        raise FileExistsError(f"{directory} exists and is not a directory.") from exc
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(full_path, flags, 0o666), "wb") as target:
        target.write(content.read())
        target.flush()
        file_permissions_mode = storage.file_permissions_mode
        if file_permissions_mode is not None:
            os.chmod(full_path, file_permissions_mode)
        ensure_group_id = getattr(storage, "_ensure_location_group_id", None)
        if callable(ensure_group_id):
            ensure_group_id(full_path)
        incarnation = _file_incarnation_from_stat(os.fstat(target.fileno()))
    return final_name, incarnation


def _delete_filesystem_incarnation(
    storage: FileSystemStorage, *, stored_name: str, incarnation: Any
) -> bool:
    """Delete *stored_name* only while it still matches *incarnation*."""
    if not isinstance(incarnation, _FileIncarnation):
        return False
    full_path = storage.path(stored_name)
    try:
        if _current_file_incarnation(full_path) != incarnation:
            return False
        os.unlink(full_path)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def _declared_max_length(model: type[Model], field_name: str) -> int | None:
    """Return a model field's declared maximum length, if it declares one."""
    max_length = getattr(model._meta.get_field(field_name), "max_length", None)
    return max_length if isinstance(max_length, int) else None


def _max_length_error(max_length: int) -> str:
    """Return the shared field error for a value above its model bound."""
    return f"Must be {max_length} characters or fewer"


def _generated_slug_error(
    slug: str,
    *,
    model: type[Model],
    field_name: str,
    source_field: str,
) -> dict[str, str] | None:
    """Return a field error when a generated slug exceeds its model bound."""
    max_length = _declared_max_length(model, field_name)
    if max_length is not None and len(slug) > max_length:
        return {
            source_field: (f"Must generate a slug of {max_length} characters or fewer")
        }
    return None


def _image_upload_limits() -> tuple[int, int, int, set[str]]:
    """Read the module's upload limits and allowed formats."""
    max_upload_bytes = int(settings.QS_BLOG_API_UPLOAD_MAX_BYTES)
    max_upload_width = int(settings.QS_BLOG_API_UPLOAD_MAX_WIDTH)
    max_upload_height = int(settings.QS_BLOG_API_UPLOAD_MAX_HEIGHT)
    allowed_formats = {
        str(image_format).upper()
        for image_format in settings.QS_BLOG_API_ALLOWED_IMAGE_FORMATS
    }
    return max_upload_bytes, max_upload_width, max_upload_height, allowed_formats


def _validate_upload_through_storage(
    uploaded_file: UploadedFile,
    *,
    max_upload_bytes: int,
    max_upload_width: int,
    max_upload_height: int,
    allowed_formats: set[str],
) -> tuple[int, int] | None:
    """Validate through storage's public services when storage is installed."""
    services = _storage.storage_services()
    if services is None:
        return None

    try:
        validated = services.validate_file_upload(
            uploaded_file,
            max_size_bytes=max_upload_bytes,
            allowed_image_formats=allowed_formats,
            max_width=max_upload_width,
            max_height=max_upload_height,
        )
    except services.StorageError as exc:
        raise BlogMediaUploadValidationError({"file": str(exc)}) from None
    return validated.width, validated.height


def _reject_oversized_pixel_budget(*, width: int, height: int) -> None:
    """Reject a header-only image whose pixel count exceeds Pillow's guard."""
    max_pixels = Image.MAX_IMAGE_PIXELS
    if max_pixels is not None and width * height > int(max_pixels):
        raise BlogMediaUploadValidationError({"file": IMAGE_BOMB_VALIDATION_ERROR})


def _validate_blog_image_upload(uploaded_file: UploadedFile) -> tuple[int, int]:
    """Validate the uploaded image and return its dimensions.

    The fallback used when storage is absent reads the format and
    dimensions from the header and applies every cap before ``load()``
    decodes the payload, matching storage's validator.
    """
    max_upload_bytes, max_upload_width, max_upload_height, allowed_formats = (
        _image_upload_limits()
    )

    uploaded_file_size = uploaded_file.size or 0
    if uploaded_file_size > max_upload_bytes:
        raise BlogMediaUploadValidationError(
            {"file": f"File exceeds maximum upload size of {max_upload_bytes} bytes"}
        )

    validated = _validate_upload_through_storage(
        uploaded_file,
        max_upload_bytes=max_upload_bytes,
        max_upload_width=max_upload_width,
        max_upload_height=max_upload_height,
        allowed_formats=allowed_formats,
    )
    if validated is not None:
        return validated

    try:
        uploaded_file.seek(0)
        image = Image.open(uploaded_file)

        image_format = (image.format or "").upper()
        if image_format not in allowed_formats:
            allowed_list = ", ".join(sorted(allowed_formats))
            raise BlogMediaUploadValidationError(
                {"file": f"Unsupported image format. Allowed formats: {allowed_list}"}
            )

        width = int(image.width)
        height = int(image.height)

        if width > max_upload_width:
            raise BlogMediaUploadValidationError(
                {"file": f"Image width exceeds maximum of {max_upload_width} pixels"}
            )

        if height > max_upload_height:
            raise BlogMediaUploadValidationError(
                {"file": f"Image height exceeds maximum of {max_upload_height} pixels"}
            )

        _reject_oversized_pixel_budget(width=width, height=height)

        image.load()
    except Image.DecompressionBombError as exc:
        raise BlogMediaUploadValidationError(
            {"file": IMAGE_BOMB_VALIDATION_ERROR}
        ) from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise BlogMediaUploadValidationError(
            {"file": "Unsupported or invalid image file"}
        ) from exc
    finally:
        uploaded_file.seek(0)

    return width, height


def _acquire_storage_key_lock(name: str) -> None:
    """Take the transaction-scoped advisory lock for one storage key.

    Must be called inside ``transaction.atomic()``: the lock serializes every
    upload claiming the same candidate name (freshness check, write, insert)
    against another attempt's compensation for that name, and is released
    when the surrounding transaction commits or rolls back. Supported
    deployments are PostgreSQL-only; on any other vendor there is no lock to
    take and the call is a no-op.
    """
    if connection.vendor != "postgresql" or not name:
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [name])


def _guarded_write_kind(storage: Any) -> str | None:
    """Return the proven exact-write capability kind of *storage*, if any."""
    if isinstance(storage, FileSystemStorage):
        save = getattr(storage, "_save", None)
        stock_save = getattr(FileSystemStorage, "_save", None)
        if (
            getattr(storage, "_allow_overwrite", None) is False
            and stock_save is not None
            and getattr(save, "__func__", None) is stock_save
        ):
            return _GUARDED_FILESYSTEM
    if callable(getattr(storage, "write_guarded_exact", None)) and callable(
        getattr(storage, "delete_guarded_incarnation", None)
    ):
        return _GUARDED_EXACT_BACKEND
    return None


def _media_name_is_referenced(*, organization: Any, name: str) -> bool:
    """Return whether a durable media-asset or post row references *name*."""
    return (
        BlogMediaAsset.all_objects.filter(organization=organization, file=name).exists()
        or Post.all_objects.filter(
            organization=organization, featured_image=name
        ).exists()
    )


def _compensate_failed_media_insert(
    asset: BlogMediaAsset,
    *,
    organization: Any,
    lock_names: Iterable[str],
    stored_name: str | None,
    incarnation: Any,
    guard_kind: str,
) -> None:
    """Delete a definitely unreferenced object from a failed guarded insert.

    Holds the sorted key locks and retains the object when a row references
    the name, any lock/reference/incarnation check is unprovable, or cleanup
    fails; cleanup failures are logged and swallowed.
    """
    try:
        storage = asset.file.storage
        if not stored_name:
            return
        if guard_kind != _guarded_write_kind(storage):
            return
        names = sorted({name for name in (*lock_names, stored_name) if name})
        with transaction.atomic():
            for lock_name in names:
                _acquire_storage_key_lock(lock_name)
            if _media_name_is_referenced(organization=organization, name=stored_name):
                return
            if guard_kind == _GUARDED_FILESYSTEM:
                confirmed = _delete_filesystem_incarnation(
                    cast(FileSystemStorage, storage),
                    stored_name=stored_name,
                    incarnation=incarnation,
                )
            elif incarnation is None:
                confirmed = False
            else:
                confirmed = bool(
                    cast(Any, storage).delete_guarded_incarnation(
                        stored_name, version_id=incarnation
                    )
                )
            if not confirmed:
                logger.warning(
                    "Retained the blog media object %r because its recorded "
                    "incarnation was not confirmed; do not delete it without "
                    "fresh reference and incarnation proof.",
                    stored_name,
                )
    except Exception:  # noqa: BLE001 - cleanup must not mask the upload failure
        logger.exception(
            "Could not confirm cleanup of the blog media object %r; whether "
            "it remains in storage is unknown. Remove it only after fresh "
            "reference and incarnation proof.",
            stored_name,
        )


def _allocate_guarded_media_key(
    asset: BlogMediaAsset,
    *,
    validated_upload: UploadedFile,
) -> tuple[str, str]:
    """Derive, lock and freshness-check the exact write key for a guarded upload."""
    setattr(
        asset.file,
        "_validated_image_format",
        _content_image_format(validated_upload),
    )
    max_length = asset.file.field.max_length
    upload_name = cast(str, validated_upload.name)
    candidate_name = asset.file.field.generate_filename(asset, upload_name)
    if max_length is not None:
        client_name = upload_name
        while len(candidate_name) > max_length:
            stem = Path(client_name).stem
            if len(stem) <= 1:
                break
            overflow = len(candidate_name) - max_length
            client_name = stem[: len(stem) - overflow] + Path(client_name).suffix
            candidate_name = asset.file.field.generate_filename(asset, client_name)
    try:
        final_name = asset.file.storage.get_available_name(
            candidate_name, max_length=max_length
        )
        for lock_name in sorted({candidate_name, final_name}):
            _acquire_storage_key_lock(lock_name)
        occupied = asset.file.storage.exists(final_name)
    except Exception as exc:
        logger.exception("Unexpected error allocating a blog media key")
        raise BlogMediaUploadError("Unable to store media asset") from exc
    if occupied:
        raise BlogMediaUploadError("Unable to store media asset")
    return candidate_name, final_name


def _write_guarded_media_asset(
    asset: BlogMediaAsset,
    *,
    validated_upload: UploadedFile,
    final_name: str,
    guard_kind: str,
) -> tuple[str, Any]:
    """Write the exact key with the admitted backend and return its incarnation."""
    validated_upload.seek(0)
    content = ContentFile(validated_upload.read())
    storage = asset.file.storage
    try:
        if guard_kind == _GUARDED_FILESYSTEM:
            stored_name, incarnation = _write_filesystem_exact(
                cast(FileSystemStorage, storage),
                final_name=final_name,
                content=content,
            )
        else:
            stored_name, incarnation = cast(Any, storage).write_guarded_exact(
                final_name, content
            )
    except FileExistsError:
        raise BlogMediaUploadError("Unable to store media asset") from None
    except OSError, DatabaseError:
        raise
    except Exception as exc:
        logger.exception("Unexpected error while writing a blog media asset")
        raise BlogMediaUploadError("Unable to store media asset") from exc
    if stored_name != final_name:
        raise BlogMediaUploadError("Unable to store media asset")
    asset.file = stored_name
    setattr(asset.file, "_stored_name", stored_name)
    return stored_name, incarnation


def _store_blog_media_asset(
    asset: BlogMediaAsset,
    *,
    validated_upload: UploadedFile,
    organization: Any,
) -> BlogMediaAsset:
    """Store one validated media upload and insert its row with compensation."""
    row_saved = False
    lock_names: tuple[str, str] = ("", "")
    stored_name: str | None = None
    incarnation: Any = None
    guard_kind = _guarded_write_kind(asset.file.storage)
    try:
        with transaction.atomic():
            if guard_kind:
                candidate_name, final_name = _allocate_guarded_media_key(
                    asset,
                    validated_upload=validated_upload,
                )
                lock_names = (candidate_name, final_name)
                stored_name, incarnation = _write_guarded_media_asset(
                    asset,
                    validated_upload=validated_upload,
                    final_name=final_name,
                    guard_kind=guard_kind,
                )
            asset.save()
            # The flag is set only after save() returns, inside the block: a
            # failure in save() is a definite insert (or storage) failure. A
            # failure at block exit needs classification: a server-side
            # rejection (integrity/data error, including a deferred
            # constraint checked at commit) rolled the transaction back, so
            # the insert definitely failed; a connectivity failure leaves
            # the commit outcome unknown — the row may be durable, so its
            # object is retained.
            row_saved = True
    except (OSError, DatabaseError) as exc:
        definite_failure = not row_saved or isinstance(exc, (DataError, IntegrityError))
        if definite_failure and guard_kind and stored_name:
            _compensate_failed_media_insert(
                asset,
                organization=organization,
                lock_names=lock_names,
                stored_name=stored_name,
                incarnation=incarnation,
                guard_kind=guard_kind,
            )
        logger.exception("Unexpected error while storing a blog media asset")
        raise BlogMediaUploadError("Unable to store media asset") from exc
    return asset


def create_blog_media_asset_from_request(
    request: Request | HttpRequest,
    *,
    author: Any,
    organization: Any,
) -> BlogMediaAsset:
    """Create and return a stored media asset from a multipart upload request."""
    errors: dict[str, str] = {}

    uploaded_file = request.FILES.get("file")
    if not isinstance(uploaded_file, UploadedFile):
        errors["file"] = "This field is required"

    alt = request.POST.get("alt", "")
    alt_max_length = _declared_max_length(BlogMediaAsset, "alt")
    if alt_max_length is not None and len(alt.strip()) > alt_max_length:
        errors["alt"] = _max_length_error(alt_max_length)

    kind = request.POST.get("kind", BlogMediaAsset.Kind.INLINE)
    if not kind.strip():
        errors["kind"] = "Must be a non-empty string"
    elif kind.strip() not in BlogMediaAsset.Kind.values:
        errors["kind"] = "Must be one of: " + ", ".join(BlogMediaAsset.Kind.values)

    if errors:
        raise BlogMediaUploadValidationError(errors)

    validated_upload = cast(UploadedFile, uploaded_file)
    width, height = _validate_blog_image_upload(validated_upload)

    asset = BlogMediaAsset(
        file=validated_upload,
        alt=alt.strip(),
        kind=kind.strip(),
        original_filename=validated_upload.name,
        width=width,
        height=height,
        uploaded_by=author,
        organization=organization,
    )
    return _store_blog_media_asset(
        asset,
        validated_upload=validated_upload,
        organization=organization,
    )


def _collect_scalar_publish_errors(payload: Mapping[str, Any]) -> dict[str, str]:
    """Validate the payload's scalar fields and return field errors."""
    errors: dict[str, str] = {}

    title = payload.get("title")
    if not isinstance(title, str) or not title.strip():
        errors["title"] = "This field is required"
    elif not slugify(title.strip()):
        errors["title"] = "Must include at least one letter or number"
    else:
        title_max_length = _declared_max_length(Post, "title")
        if title_max_length is not None and len(title.strip()) > title_max_length:
            errors["title"] = _max_length_error(title_max_length)

    content = payload.get("content")
    if not isinstance(content, str) or not content.strip():
        errors["content"] = "This field is required"

    excerpt = payload.get("excerpt")
    if excerpt is not None and not isinstance(excerpt, str):
        errors["excerpt"] = "Must be a string"

    featured_image_alt = payload.get("featured_image_alt")
    if featured_image_alt is not None and not isinstance(featured_image_alt, str):
        errors["featured_image_alt"] = "Must be a string"
    elif isinstance(featured_image_alt, str):
        featured_alt_max_length = _declared_max_length(Post, "featured_image_alt")
        if (
            featured_alt_max_length is not None
            and len(featured_image_alt.strip()) > featured_alt_max_length
        ):
            errors["featured_image_alt"] = _max_length_error(featured_alt_max_length)

    return errors


def _resolve_featured_media_asset(
    payload: Mapping[str, Any],
    *,
    organization: Any,
    errors: dict[str, str],
) -> BlogMediaAsset | None:
    """Resolve the organization-scoped featured media asset, if any."""
    featured_image_id = payload.get("featured_image_id")
    if featured_image_id is None:
        featured_image_alt = payload.get("featured_image_alt")
        if featured_image_alt is not None and str(featured_image_alt).strip():
            errors["featured_image_alt"] = (
                "featured_image_alt requires featured_image_id"
            )
        return None

    if isinstance(featured_image_id, str) and featured_image_id.strip().isdigit():
        featured_image_id = int(featured_image_id.strip())

    if not isinstance(featured_image_id, int):
        errors["featured_image_id"] = "Must be an integer"
        return None

    featured_media_asset = BlogMediaAsset.all_objects.filter(
        pk=featured_image_id, organization=organization
    ).first()
    if featured_media_asset is None:
        errors["featured_image_id"] = "Media asset not found"
    return featured_media_asset


def _resolve_category(
    payload: Mapping[str, Any],
    *,
    organization: Any,
    errors: dict[str, str],
) -> Category | None:
    """Resolve the organization-scoped category, if one was requested."""
    category_slug = payload.get("category_slug")
    if category_slug is None:
        return None

    if not isinstance(category_slug, str) or not category_slug.strip():
        errors["category_slug"] = "Must be a non-empty string"
        return None

    category = Category.all_objects.filter(
        slug=category_slug.strip(), organization=organization
    ).first()
    if category is None:
        errors["category_slug"] = "Category not found"
    return category


def _collect_tag_names(payload: Mapping[str, Any], errors: dict[str, str]) -> list[str]:
    """Collect the payload's validated tag names, in payload order."""
    tag_names: list[str] = []
    tags = payload.get("tags")
    if tags is None:
        return tag_names

    if not isinstance(tags, list):
        errors["tags"] = "Must be a list of strings"
        return tag_names

    tag_name_max_length = _declared_max_length(Tag, "name")
    tag_slug_max_length = _declared_max_length(Tag, "slug")
    for tag in tags:
        if not isinstance(tag, str) or not tag.strip():
            errors["tags"] = "Must be a list of non-empty strings"
            return tag_names
        tag_name = tag.strip()
        tag_slug = slugify(tag_name)
        if not tag_slug:
            errors["tags"] = "Each tag must include at least one letter or number"
            return tag_names
        if tag_name_max_length is not None and len(tag_name) > tag_name_max_length:
            errors["tags"] = (
                f"Each tag must be {tag_name_max_length} characters or fewer"
            )
            return tag_names
        if tag_slug_max_length is not None and len(tag_slug) > tag_slug_max_length:
            errors["tags"] = (
                "Each tag must generate a slug of "
                f"{tag_slug_max_length} characters or fewer"
            )
            return tag_names
        tag_names.append(tag_name)
    return tag_names


def _create_published_post(
    *,
    title: str,
    content: str,
    slug: str,
    excerpt: Any,
    featured_media_asset: BlogMediaAsset | None,
    featured_image_alt: Any,
    tag_names: list[str],
    author: Any,
    category: Category | None,
    organization: Any,
) -> Post:
    """Create the post and link its tags in one atomic write."""
    with transaction.atomic():
        post = Post.objects.create(
            title=title,
            slug=slug,
            content=content,
            excerpt=excerpt.strip() if isinstance(excerpt, str) else "",
            featured_image=(
                featured_media_asset.file.name if featured_media_asset else None
            ),
            featured_image_alt=(
                featured_image_alt.strip()
                if isinstance(featured_image_alt, str)
                else (featured_media_asset.alt if featured_media_asset else "")
            ),
            status="published",
            author=author,
            category=category,
            organization=organization,
        )

        if tag_names:
            tag_objects: list[Tag] = []
            for tag_name in tag_names:
                tag_slug = slugify(tag_name)
                tag_obj, _ = Tag.all_objects.filter(
                    organization=organization
                ).get_or_create(
                    slug=tag_slug,
                    defaults={"name": tag_name, "organization": organization},
                )
                tag_objects.append(tag_obj)
            post.tags.add(*tag_objects)

    return post


def create_published_post_from_payload(
    payload: Mapping[str, Any],
    *,
    author: Any,
    organization: Any,
) -> Post:
    """Create and return a published blog post from validated API payload.

    The post and all referenced resources (category, tags, media asset)
    are scoped to *organization*.
    """
    errors = _collect_scalar_publish_errors(payload)
    featured_media_asset = _resolve_featured_media_asset(
        payload, organization=organization, errors=errors
    )
    category = _resolve_category(payload, organization=organization, errors=errors)
    tag_names = _collect_tag_names(payload, errors)

    if errors:
        raise BlogPublishValidationError(errors)

    title_text = str(payload.get("title")).strip()
    content_text = str(payload.get("content")).strip()
    generated_slug = slugify(title_text)
    slug_error = _generated_slug_error(
        generated_slug,
        model=Post,
        field_name="slug",
        source_field="title",
    )
    if slug_error is not None:
        raise BlogPublishValidationError(slug_error)

    excerpt = payload.get("excerpt")
    featured_image_alt = payload.get("featured_image_alt")

    if Post.all_objects.filter(slug=generated_slug, organization=organization).exists():
        raise BlogPublishConflictError("Post already exists for generated slug")

    try:
        return _create_published_post(
            title=title_text,
            content=content_text,
            slug=generated_slug,
            excerpt=excerpt,
            featured_media_asset=featured_media_asset,
            featured_image_alt=featured_image_alt,
            tag_names=tag_names,
            author=author,
            category=category,
            organization=organization,
        )
    except ValidationError as exc:
        messages = getattr(exc, "message_dict", {}).get("slug", [])
        if _SLUG_TAKEN_MESSAGE in messages:
            raise BlogPublishConflictError(
                "Post already exists for generated slug"
            ) from exc
        raise BlogPublishValidationError(
            {"title": messages[0] if messages else "Invalid slug"}
        ) from exc
    except DatabaseError as exc:
        # The write ran in its own savepoint, so the conflict lookup below runs
        # on a usable transaction even when the caller is inside atomic().
        if Post.all_objects.filter(
            slug=generated_slug, organization=organization
        ).exists():
            raise BlogPublishConflictError(
                "Post already exists for generated slug"
            ) from exc
        logger.exception("Unexpected database error while publishing post")
        raise BlogPublishError("Unable to publish post") from exc
