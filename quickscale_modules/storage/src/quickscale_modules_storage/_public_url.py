"""Public media URL construction for the storage module.

The builder joins a stored key into the configured base's path, before any
query or fragment, so a base such as ``https://cdn.example.com/media?x=1``
keeps its query while the key lands in the path.  ``_helpers`` re-exports
:func:`build_public_media_url` and the public service surface uses it.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse


def _path_end(url: str) -> int:
    """Return where *url*'s path ends: its first ``?`` or ``#``, or its length."""
    endings = (url.find("?"), url.find("#"))
    return min((index for index in endings if index != -1), default=len(url))


def _normalize_media_prefix(media_url: str) -> str:
    """Return the media prefix rooted and slash-terminated before query/fragment."""
    from django.core.exceptions import ImproperlyConfigured

    cleaned = (media_url or "").strip()
    if not cleaned:
        raise ImproperlyConfigured("MEDIA_URL setting is required.")
    path_end = _path_end(cleaned)
    path = cleaned[:path_end]
    if not path.startswith(("/", "http://", "https://")):
        path = "/" + path
    if not path.endswith("/"):
        path += "/"
    return path + cleaned[path_end:]


def django_media_url(media_url: str) -> str:
    """Return the Django-valid ``MEDIA_URL`` form: the canonical path, slash-ended.

    The input is the manifest's canonical value, whose path already ends in
    ``/``.  Django requires the setting to end in ``/``; a query or fragment
    is projected separately as the neutral ``MEDIA_URL_SUFFIX`` setting.
    """
    canonical = (media_url or "").strip()
    path = canonical[: _path_end(canonical)]
    return path if path.endswith("/") else path + "/"


def media_url_suffix(media_url: str) -> str:
    """Return the query/fragment text of a canonical media URL, or ``""``."""
    canonical = (media_url or "").strip()
    return canonical[_path_end(canonical) :]


def _join_media_reference(base: str, reference: str) -> str:
    """Join *reference* into *base*'s path, before any query or fragment."""
    cleaned = base.strip()
    path_end = _path_end(cleaned)
    path = cleaned[:path_end]
    separator = "" if path.endswith("/") else "/"
    return f"{path}{separator}{reference.lstrip('/')}{cleaned[path_end:]}"


def build_public_media_url(
    stored_reference: str,
    *,
    request: Any | None = None,
    public_base_url: str | None = None,
    media_url: str,
    media_url_suffix: str = "",
) -> str:
    """Build a public media URL from a storage path or relative/absolute reference.

    Rule 3: the manifest owns the media prefix's only default.  A caller
    supplies the applied setting, and a blank value fails closed instead of
    falling back to a code literal.  A configured base keeps its query and
    fragment after the joined key on both the public-base and media-prefix
    paths; *media_url_suffix* carries the suffix when *media_url* is Django's
    path-only setting.
    """
    reference = (stored_reference or "").strip()
    if not reference:
        return ""

    parsed = urlparse(reference)
    if parsed.scheme and parsed.netloc:
        return reference

    if public_base_url and public_base_url.strip():
        return _join_media_reference(public_base_url, reference)

    normalized_media_url = _normalize_media_prefix(media_url)

    if reference.startswith("/"):
        relative_path = reference
    else:
        relative_path = _join_media_reference(normalized_media_url, reference)
        relative_path += media_url_suffix

    if request is not None:
        return request.build_absolute_uri(relative_path)

    return relative_path
