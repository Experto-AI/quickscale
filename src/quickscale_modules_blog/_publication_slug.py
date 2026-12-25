"""Prepare Blog post slugs using the fields that the save will write."""

import re
from typing import TYPE_CHECKING

from django.core.exceptions import ValidationError
from django.utils.text import slugify

if TYPE_CHECKING:
    from .models import Post


_ROUTABLE_SLUG_PATTERN = r"^[-a-zA-Z0-9_]+$"
_ROUTABLE_SLUG_RE = re.compile(_ROUTABLE_SLUG_PATTERN)
_SLUG_TAKEN_MESSAGE = (
    "That slug is already used by another post in this organization. "
    "Choose a different slug."
)
_UNUSABLE_SLUG_MESSAGE = (
    "A published post needs a usable slug. Enter a "
    "slug with letters, numbers, hyphens or "
    "underscores, or use a title that produces one."
)


def _is_routable_slug(slug: str | None) -> bool:
    """Return whether the entire slug matches the Blog route converter."""
    return _ROUTABLE_SLUG_RE.fullmatch(slug or "") is not None


def _require_available_slug(post: "Post", slug: str) -> None:
    """Reject a routable candidate that is too long or already owned."""
    if post._slug_exceeds_field_limit(slug):
        raise ValidationError(
            {
                "slug": (
                    "That slug is too long. Shorten the slug or the "
                    f"title so it fits within {post._slug_max_length()} "
                    "characters."
                )
            }
        )
    if post._slug_is_taken(slug):
        raise ValidationError({"slug": _SLUG_TAKEN_MESSAGE})


def clean_post_slug(post: "Post") -> None:
    """Validate form input without changing the slug on a failed check."""
    persisted = post._persisted_values()
    if post._is_unchanged_legacy_published(persisted, post.title):
        return
    explicit_slug_is_routable = _is_routable_slug(post.slug)
    effective_slug = post.slug if explicit_slug_is_routable else slugify(post.title)
    if not _is_routable_slug(effective_slug):
        if post.status == post.Status.PUBLISHED:
            raise ValidationError({"slug": _UNUSABLE_SLUG_MESSAGE})
        return
    _require_available_slug(post, effective_slug)
    if not explicit_slug_is_routable:
        post.slug = effective_slug


def _write_slug(post: "Post", slug: str, update_fields: set[str] | None) -> None:
    """Write the accepted slug and include it in a partial save."""
    post.slug = slug
    if update_fields is not None:
        update_fields.add("slug")


def fill_blank_post_slug(post: "Post", update_fields: set[str] | None) -> None:
    """Fill a blank slug when the save writes its source or the slug itself."""
    if post.slug or (
        update_fields is not None and not {"title", "slug"} & update_fields
    ):
        return
    persisted = post._persisted_values()
    title_written = post.pk is None or update_fields is None or "title" in update_fields
    title = post.title if title_written or persisted is None else persisted["title"]
    if post._is_unchanged_legacy_published(persisted, title):
        return
    generated_slug = slugify(title)
    if generated_slug != post.slug:
        if _is_routable_slug(generated_slug):
            _require_available_slug(post, generated_slug)
        _write_slug(post, generated_slug, update_fields)


def _check_published_rename(post: "Post", stored_slug: str) -> None:
    """Reject a taken replacement without blocking legacy slug repairs."""
    if (
        post.slug != stored_slug
        and _is_routable_slug(post.slug)
        and post._slug_is_taken(post.slug)
    ):
        raise ValidationError({"slug": _SLUG_TAKEN_MESSAGE})


def require_routable_slug_for_publication(
    post: "Post", update_fields: set[str] | None
) -> None:
    """Require a routable slug on publication, using values that will persist."""
    if post.status != post.Status.PUBLISHED:
        return
    adding = post.pk is None
    if not adding and update_fields is not None and "status" not in update_fields:
        return

    persisted = post._persisted_values()
    slug_written = adding or update_fields is None or "slug" in update_fields
    title_written = adding or update_fields is None or "title" in update_fields
    if persisted is not None and persisted["status"] == post.Status.PUBLISHED:
        if slug_written:
            _check_published_rename(post, persisted["slug"])
        return
    explicit_slug = (
        post.slug if slug_written or persisted is None else persisted["slug"]
    )
    title = post.title if title_written or persisted is None else persisted["title"]
    if _is_routable_slug(explicit_slug):
        _require_available_slug(post, explicit_slug)
        return
    derived_slug = slugify(title)
    if not _is_routable_slug(derived_slug):
        raise ValidationError({"slug": _UNUSABLE_SLUG_MESSAGE})
    _require_available_slug(post, derived_slug)
    _write_slug(post, derived_slug, None if slug_written else update_fields)
