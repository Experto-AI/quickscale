"""Plan and apply organization-scoped Blog imports through one validation path."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, UniqueConstraint
from django.utils.text import slugify
from rest_framework.exceptions import ValidationError

from quickscale_modules_orgs.models import Organization

from ._publication_slug import _SLUG_TAKEN_MESSAGE, _is_routable_slug
from .exceptions import BlogPublishConflictError
from .models import BlogMediaAsset, Category, Post, Tag


_TEXT_FIELDS = (
    "source",
    "source_id",
    "title",
    "content",
    "slug",
    "excerpt",
    "featured_image_alt",
)
_OPTION_FIELDS = (
    "status",
    "published_at",
    "featured_image_id",
    "category",
    "tags",
    "dry_run",
)
_SLUG_FIELDS = ("slug", "organization")
_SOURCE_FIELDS = ("organization", "source", "source_id")
_ISO_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}"
    r"(?::[0-9]{2}(?:[.,][0-9]+)?)?"
    r"(?:Z|[+-](?:[01][0-9]|2[0-3])(?::?[0-5][0-9])?)"
)


def _text(
    field: str, value: Any, *, limit: int | None, required: bool, trim: bool = True
) -> str:
    """Validate a string and optionally trim the value before using it."""
    if not isinstance(value, str) or "\0" in value:
        raise ValidationError({field: "Must be a string without null characters"})
    if required and not value.strip():
        raise ValidationError({field: "Must be a non-empty string"})
    result = value.strip() if trim else value
    if limit is not None and len(result) > limit:
        raise ValidationError({field: f"Must be at most {limit} characters"})
    return result


def _published_date(value: Any) -> datetime:
    """Accept an ISO timestamp with an explicit UTC offset."""
    if isinstance(value, str) and _ISO_TIMESTAMP.fullmatch(value):
        try:
            return datetime.fromisoformat(value).astimezone(UTC)
        except (ValueError, OverflowError) as exc:
            raise ValidationError(
                {"published_at": "Timestamp is outside the valid date or time range"}
            ) from exc
    raise ValidationError(
        {"published_at": "Must be an ISO 8601 timestamp with timezone"}
    )


def _field_limit(
    model: type[Post] | type[Category] | type[Tag], name: str
) -> int | None:
    """Read the size limit from a declared concrete field."""
    limit = getattr(model._meta.get_field(name), "max_length", None)
    return limit if isinstance(limit, int) else None


def _taxonomy_name(model: type[Category] | type[Tag], field: str, value: Any) -> str:
    """Validate the name and the slug that a new taxonomy row would use."""
    name = _text(field, value, limit=_field_limit(model, "name"), required=True)
    slug = slugify(name)
    limit = _field_limit(model, "slug")
    if not _is_routable_slug(slug) or (limit is not None and len(slug) > limit):
        raise ValidationError({field: "Name must produce a valid taxonomy slug"})
    return name


def _validate_text_fields(values: dict[str, Any]) -> None:
    """Normalize the scalar text fields and require the source pair."""
    for field in _TEXT_FIELDS:
        required = field in {"source", "source_id", "title", "content", "slug"}
        if field in values or field in {"source", "source_id"}:
            values[field] = _text(
                field,
                values.get(field),
                limit=_field_limit(Post, field),
                required=required,
                trim=field not in {"content", "slug"},
            )
    if "slug" in values and not _is_routable_slug(values["slug"]):
        raise ValidationError(
            {"slug": "Use only letters, digits, hyphens and underscores"}
        )


def _validated(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize supplied fields without adding update defaults."""
    unknown = set(payload).difference(_TEXT_FIELDS, _OPTION_FIELDS)
    if unknown:
        raise ValidationError(dict.fromkeys(sorted(unknown), "Unknown field"))
    values = dict(payload)
    _validate_text_fields(values)
    if "status" in values and values["status"] not in (
        Post.Status.DRAFT,
        Post.Status.PUBLISHED,
    ):
        raise ValidationError({"status": "Must be draft or published"})
    if "published_at" in values:
        values["published_at"] = _published_date(values["published_at"])
    if "dry_run" in values and not isinstance(values["dry_run"], bool):
        raise ValidationError({"dry_run": "Must be a boolean"})
    image = values.get("featured_image_id")
    if image is not None and (type(image) is not int or not 0 < image < 2**63):
        raise ValidationError(
            {"featured_image_id": "Must be a positive integer or null"}
        )
    if values.get("category") is not None:
        values["category"] = _taxonomy_name(Category, "category", values["category"])
    if "tags" in values:
        if not isinstance(values["tags"], list):
            raise ValidationError({"tags": "Must be an array of names"})
        values["tags"] = sorted(
            {_taxonomy_name(Tag, "tags", name) for name in values["tags"]},
            key=lambda name: (slugify(name), name),
        )
    return values


@dataclass(frozen=True)
class _Taxonomy:
    """A taxonomy row found by either identity, or a proposed insertion."""

    model: type[Category] | type[Tag]
    name: str
    slug: str
    pk: int | None = None

    @classmethod
    def lookup(
        cls,
        model: type[Category] | type[Tag],
        name: str,
        organization: Organization,
        *,
        field: str,
    ) -> "_Taxonomy":
        """Resolve exact name and derived slug together against stored rows."""
        slug = slugify(name)
        matches = [
            cls(model, row_name, row_slug, pk)
            for pk, row_name, row_slug in model.all_objects.filter(
                Q(name=name) | Q(slug=slug), organization=organization
            ).values_list("pk", "name", "slug")
        ]
        if len(matches) > 1:
            raise ValidationError(
                {field: f"Name and slug match different rows: {name}"}
            )
        return matches[0] if matches else cls(model, name, slug)

    def persist(self, organization: Organization, *, field: str) -> int:
        """Insert a missing row or re-resolve both keys after a competing insert."""
        if self.pk is not None:
            return self.pk
        try:
            with transaction.atomic():
                return int(
                    self.model.all_objects.create(
                        organization=organization, name=self.name, slug=self.slug
                    ).pk
                )
        except IntegrityError:
            match = self.lookup(self.model, self.name, organization, field=field)
            if match.pk is None:
                raise
            return match.pk


def _resolve_tags(names: list[str], organization: Organization) -> list[_Taxonomy]:
    """Resolve stored and proposed tags as one stable, retryable set."""
    found = [
        (name, _Taxonomy.lookup(Tag, name, organization, field="tags"))
        for name in names
    ]
    proposed: dict[str, _Taxonomy] = {}
    for _, tag in found:
        if tag.pk is None:
            proposed.setdefault(tag.slug, tag)

    resolved: dict[str, _Taxonomy] = {}
    for name, tag in found:
        candidate = proposed.get(slugify(name))
        if candidate is not None:
            if tag.pk is not None:
                raise ValidationError(
                    {"tags": f"Name and slug match different rows: {name}"}
                )
            tag = candidate
        resolved[tag.slug] = tag
    return list(resolved.values())


def _image_updates(
    values: Mapping[str, Any], post: Post, organization: Organization
) -> dict[str, Any]:
    """Resolve the selected original in this org without touching storage."""
    updates: dict[str, Any] = {}
    image_name = post.featured_image.name or None
    if "featured_image_id" in values:
        image_id = values["featured_image_id"]
        asset = None
        if image_id is not None:
            asset = BlogMediaAsset.all_objects.filter(
                pk=image_id, organization=organization
            ).first()
            if asset is None:
                raise ValidationError({"featured_image_id": "Media asset not found"})
        selected_name = asset.file.name if asset else None
        updates["featured_image"] = selected_name
        if selected_name != image_name or asset is None:
            updates["featured_image_alt"] = asset.alt if asset else ""
        image_name = selected_name
    if "featured_image_alt" in values:
        alt = values["featured_image_alt"]
        if not image_name and alt:
            raise ValidationError({"featured_image_alt": "Requires a featured image"})
        updates["featured_image_alt"] = alt
    return updates


def _scalar_updates(
    values: Mapping[str, Any], post: Post, organization: Organization
) -> dict[str, Any]:
    """Determine the post values requested by the client and their defaults."""
    updates = {
        key: values[key]
        for key in ("title", "slug", "content", "excerpt", "status", "published_at")
        if key in values
    }
    if post.pk is None:
        missing = dict.fromkeys(
            {"title", "content"} - values.keys(), "This field is required"
        )
        if missing:
            raise ValidationError(missing)
        updates.setdefault("slug", slugify(values["title"]))
        if not _is_routable_slug(updates["slug"]):
            raise ValidationError({"slug": "Supply a routable slug for this title"})
        if post._slug_exceeds_field_limit(updates["slug"]):
            raise ValidationError({"slug": "Supply a shorter slug or title"})
        updates.setdefault("status", Post.Status.DRAFT)
    updates.update(_image_updates(values, post, organization))
    if (post.pk is None or "excerpt" in updates) and not updates.get("excerpt"):
        updates["excerpt"] = Post._excerpt_from_content(
            updates.get("content", post.content)
        )
    return updates


@dataclass
class _ImportPlan:
    """One validated import, with DB-only writes deferred until requested."""

    post: Post
    updates: dict[str, Any]
    category: _Taxonomy | None
    tags: list[_Taxonomy] | None
    changed_fields: set[str]

    def preview(self) -> dict[str, Any]:
        """Describe the resulting state without writing rows or media."""
        return {
            "action": "create"
            if self.post.pk is None
            else ("update" if self.changed_fields else "noop"),
            "id": self.post.pk,
            "slug": self.updates.get("slug", self.post.slug),
            "status": self.updates.get("status", self.post.status),
            "changed_fields": sorted(self.changed_fields),
            "would_create": {
                "category": self.category.name
                if self.category and self.category.pk is None
                else None,
                "tags": [tag.name for tag in self.tags or [] if tag.pk is None],
            },
        }

    def apply(self, organization: Organization) -> None:
        """Save the post before taxonomy so competing imports arbitrate the source key first."""
        post_fields = self.changed_fields.intersection(self.updates)
        for field in post_fields:
            setattr(self.post, field, self.updates[field])
        if self.post.pk is None:
            self.post.save(force_insert=True, _import_write=True)
        elif post_fields:
            self.post.save(
                update_fields=post_fields | {"updated_at"}, _import_write=True
            )
        if "category" in self.changed_fields:
            self.post.category_id = (
                self.category.persist(organization, field="category")
                if self.category
                else None
            )
            self.post.save(update_fields={"category", "updated_at"}, _import_write=True)
        if self.tags is not None and "tags" in self.changed_fields:
            self.post.tags.set(
                [tag.persist(organization, field="tags") for tag in self.tags]
            )


def _changed_scalars(post: Post, updates: Mapping[str, Any]) -> set[str]:
    """Compare normalized API values with the stored fields and publication defaults."""
    changed = {
        field
        for field, value in updates.items()
        if value
        != (
            (post.featured_image.name or None)
            if field == "featured_image"
            else getattr(post, field)
        )
    }
    if post.pk is None:
        changed.update(updates)
        changed.update(("source", "source_id"))
    if updates.get("status") == Post.Status.PUBLISHED and not updates.get(
        "published_at", post.published_at
    ):
        changed.add("published_at")
        # Use the model's first-publish stamp, including on an otherwise unchanged save.
        changed.add("status")
    return changed


def _plan(
    values: Mapping[str, Any], post: Post, organization: Organization
) -> _ImportPlan:
    """Compute one write/preview plan without mutating the supplied post."""
    updates = _scalar_updates(values, post, organization)
    slug = updates.get("slug", post.slug)
    if (
        Post.all_objects.filter(organization=organization, slug=slug)
        .exclude(pk=post.pk)
        .exists()
    ):
        raise BlogPublishConflictError("Post already exists for this slug")
    changed = _changed_scalars(post, updates)
    category = (
        _Taxonomy.lookup(Category, values["category"], organization, field="category")
        if values.get("category") is not None
        else None
    )
    if "category" in values and (
        (category is not None and category.pk is None)
        or (category.pk if category else None) != post.category_id
    ):
        changed.add("category")
    tags = _resolve_tags(values["tags"], organization) if "tags" in values else None
    if tags is not None:
        existing = set(post.tags.values_list("pk", flat=True)) if post.pk else set()
        if {tag.pk for tag in tags} != existing:
            changed.add("tags")
    return _ImportPlan(post, updates, category, tags, changed)


def _save_plan(plan: _ImportPlan, organization: Organization) -> None:
    """Translate model-level slug races to the API's conflict envelope."""
    try:
        plan.apply(organization)
    except ModelValidationError as exc:
        if _SLUG_TAKEN_MESSAGE not in getattr(exc, "message_dict", {}).get("slug", []):
            raise
        raise BlogPublishConflictError("Post already exists for this slug") from exc


def _unique_fields(error: Exception) -> tuple[str, ...]:
    """Identify a Post uniqueness conflict from PostgreSQL's named constraint."""
    name = getattr(getattr(error.__cause__, "diag", None), "constraint_name", None)
    return next(
        (
            tuple(constraint.fields)
            for constraint in Post._meta.constraints
            if isinstance(constraint, UniqueConstraint) and constraint.name == name
        ),
        (),
    )


def import_post(
    payload: Mapping[str, Any], *, author: Any, organization: Organization
) -> tuple[dict[str, Any], int]:
    """Preview or atomically apply an import, retrying a concurrent same-key insert."""
    values = _validated(payload)
    identity = {key: values[key] for key in ("source", "source_id")}
    matches = Post.all_objects.filter(organization=organization, **identity)
    if values.get("dry_run"):
        post = matches.first() or Post(
            organization=organization, author=author, **identity
        )
        return _plan(values, post, organization).preview(), 200

    with transaction.atomic():
        locked = matches.select_for_update()
        post = locked.first()
        created = post is None
        try:
            with transaction.atomic():
                if post is None:
                    post = Post(organization=organization, author=author, **identity)
                _save_plan(_plan(values, post, organization), organization)
        except (IntegrityError, BlogPublishConflictError) as exc:
            fields = _unique_fields(exc)
            if isinstance(exc, IntegrityError) and fields not in {
                _SOURCE_FIELDS,
                _SLUG_FIELDS,
            }:
                raise
            winner = locked.first() if created else None
            if winner is None:
                if fields == _SLUG_FIELDS:
                    raise BlogPublishConflictError(
                        "Post already exists for this slug"
                    ) from exc
                raise
            post = winner
            created = False
            try:
                _save_plan(_plan(values, post, organization), organization)
            except IntegrityError as retry_error:
                if _unique_fields(retry_error) != _SLUG_FIELDS:
                    raise
                raise BlogPublishConflictError(
                    "Post already exists for this slug"
                ) from retry_error

        return {
            "id": post.pk,
            "slug": post.slug,
            "url": post.get_absolute_url(),
            "status": post.status,
        }, 201 if created else 200
