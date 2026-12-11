"""Shared media-owner and uploaded-image contracts.

Implemented once for storage's public surface and the blog/listings fallbacks
that run while storage is switched off.  The fallbacks keep their historical
``ValueError`` and ASCII-alphanumeric owner contract, so moving the code here
changes no behavior.
"""

from __future__ import annotations

from typing import Any

from PIL import Image, UnidentifiedImageError

from quickscale_modules_storage.exceptions import StorageError

from quickscale_modules_storage._helpers import (
    _image_extension_for_format,
    _owner_identifier,
)


def image_extension_for_format(image_format: str | None) -> str:
    """Return the fixed extension for a validated Pillow image format."""
    return _image_extension_for_format(image_format)


def detect_image_format(content: Any) -> str:
    """Return the Pillow format of an incoming upload.

    The public service raises :class:`StorageError` when the upload cannot be
    read as an image; a caller with tolerant historical behavior translates
    the error locally.
    """
    if content is None:
        raise StorageError("The uploaded file is not a readable image")
    try:
        content.seek(0)
        with Image.open(content) as image:
            image_format = str(image.format or "").upper()
    except (
        Image.DecompressionBombError,
        UnidentifiedImageError,
        OSError,
        ValueError,
    ) as error:
        raise StorageError("The uploaded file is not a readable image") from error
    finally:
        content.seek(0)
    if not image_format:
        raise StorageError("The uploaded file is not a readable image")
    return image_format


def media_owner_identifier(owner: Any, *, strict: bool = False) -> str:
    """Return storage's public media-owner identity contract.

    *strict* applies the blog/listings fallback's ASCII-alphanumeric check;
    the raised error stays :class:`StorageError` at this public boundary.
    """
    return _owner_identifier(owner, allow_path_characters=not strict)


def media_owner_reference(instance: Any, *, field_name: str) -> Any:
    """Return the cached related owner, else the instance's foreign-key id.

    A related instance assigned in memory is cached on the model state, so an
    unsaved owner (an ``Organization`` receives its UUID in ``__init__``) is
    still visible to storage's saved-owner check without a database query.
    A row loaded with only its foreign-key id falls back to that id.
    """
    fields_cache = getattr(getattr(instance, "_state", None), "fields_cache", None)
    if fields_cache is not None:
        cached = fields_cache.get(field_name)
        if cached is not None:
            return cached
    return getattr(instance, f"{field_name}_id")


def media_owner_segment(*, owner_kind: str, owner: Any, strict: bool = False) -> str:
    """Return the leading ``org/<id>`` or ``user/<id>`` segment for a media key."""
    return f"{owner_kind}/{media_owner_identifier(owner, strict=strict)}"


__all__ = [
    "detect_image_format",
    "image_extension_for_format",
    "media_owner_identifier",
    "media_owner_reference",
    "media_owner_segment",
]
