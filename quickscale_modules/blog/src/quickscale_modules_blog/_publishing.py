"""Payload validation and post creation for the Blog publish service.

``services.py`` re-exports ``create_published_post_from_payload`` as part of
the module's public surface (Module Conventions rules 4 and 23); payload
validation, organization-scoped resolution and the atomic post write live
here so the public facade stays the media-upload owner.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.db.models import Model
from django.utils.text import slugify

from ._publication_slug import _SLUG_TAKEN_MESSAGE
from .exceptions import (
    BlogPublishConflictError,
    BlogPublishError,
    BlogPublishValidationError,
)
from .models import (
    BlogMediaAsset,
    Category,
    Post,
    Tag,
)

logger = logging.getLogger("quickscale_modules_blog.services")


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
