"""Listing models for QuickScale listings module"""

import re
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.fields.files import ImageFieldFile
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from quickscale_core.runtime import Seo, build_seo
from quickscale_modules_orgs.models import TenantModel, prepare_publication_state

from . import _storage


def _content_image_format(content: Any) -> str | None:
    """Return the Pillow format of an incoming upload, or ``None`` if unreadable."""
    try:
        return _storage.media_helpers().detect_image_format(content)
    except _storage.media_helpers().StorageError:
        return None


class _ListingImageFieldFile(ImageFieldFile):
    """FieldFile that records a new upload's decoded format.

    ``upload_to`` receives only the instance and the client filename, while
    ``FieldFile.save`` has the bytes; the recorded format lets the owner-aware
    path builder map a server-side-validated format to a fixed extension.
    """

    _validated_image_format: str | None = None

    def save(self, name: str, content: Any, save: bool = True) -> None:
        self._validated_image_format = _content_image_format(content)
        super().save(name, content, save=save)


class ListingImageField(models.ImageField):
    """Public image field that records each new upload's decoded format."""

    attr_class = _ListingImageFieldFile


def _owner_identifier(owner: Any) -> str:
    """Return a path-safe identity for a saved owner instance or primary key."""
    try:
        return _storage.media_helpers().media_owner_identifier(owner, strict=True)
    except _storage.media_helpers().StorageError as error:
        raise ValueError(str(error)) from error


def _owner_reference(instance: Any, field_name: str) -> Any:
    """Return the cached related owner, else the instance's foreign-key id."""
    return _storage.media_helpers().media_owner_reference(
        instance, field_name=field_name
    )


def _owner_segment(owner_id: Any) -> str:
    """Return the leading ``org/<id>`` segment for a listing owner."""
    try:
        return _storage.media_helpers().media_owner_segment(
            owner_kind="org", owner=owner_id, strict=True
        )
    except _storage.media_helpers().StorageError as error:
        raise ValueError(str(error)) from error


def listing_featured_image_upload_to(instance: "AbstractListing", filename: str) -> str:
    """Build an organization-owned upload path for a listing's featured image."""
    image_format = getattr(
        getattr(instance, "featured_image", None), "_validated_image_format", None
    )
    services = _storage.storage_services()
    if services is not None:
        return services.build_upload_path(
            "listings",
            asset_kind="images",
            filename=filename,
            image_format=image_format,
            organization=_owner_reference(instance, "organization"),
        )

    extension = _storage.media_helpers().image_extension_for_format(image_format)
    stem = slugify(Path(filename).stem) or "image"
    owner_segment = _owner_segment(_owner_reference(instance, "organization"))
    return (
        f"{owner_segment}/listings/images/"
        f"{timezone.now():%Y/%m}/{stem}-{uuid4().hex[:12]}{extension}"
    )


_ROUTABLE_SLUG_PATTERN = r"^[-a-zA-Z0-9_]+$"
_ROUTABLE_SLUG_RE = re.compile(r"[-a-zA-Z0-9_]+")

_UNUSABLE_SLUG_MESSAGE = (
    "A published listing needs a usable slug. Enter a "
    "slug with letters, numbers, hyphens or "
    "underscores, or use a title that produces one."
)

_SLUG_TAKEN_MESSAGE = (
    "That slug is already used by another listing in this organization. "
    "Choose a different slug."
)


def _is_routable_slug(slug: str | None) -> bool:
    """Return whether ``slug`` matches the listings routes' slug converter."""
    return _ROUTABLE_SLUG_RE.fullmatch(slug or "") is not None


class AbstractListing(TenantModel):
    """Abstract base model for marketplace listings"""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        SOLD = "sold", "Sold"
        ARCHIVED = "archived", "Archived"

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, blank=True)
    description = models.TextField(
        blank=True,
        help_text="Listing description in Markdown format",
    )
    price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Price in default currency (leave blank for 'Contact for price')",
    )
    location = models.CharField(
        max_length=200,
        blank=True,
        help_text="Free-text location description",
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    featured_image = ListingImageField(
        upload_to=listing_featured_image_upload_to,
        blank=True,
        null=True,
        help_text="Featured image for the listing",
    )
    featured_image_alt = models.CharField(
        max_length=200,
        blank=True,
        help_text="Alt text for featured image (accessibility)",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Date when listing was published",
    )
    ever_published = models.BooleanField(default=False, editable=False)
    slug_history = models.JSONField(default=list, editable=False)

    class Meta(TenantModel.Meta):
        abstract = True
        ordering = ["-published_at", "-created_at"]
        # Rule 25's recorded abstract-base exception: a fixed or templated name
        # is inherited by every subclass, so two concrete models collide in the
        # shared schema (or break Django's 30-character E034 check).  Django
        # generates a unique, bounded name per concrete subclass instead.
        indexes = [
            models.Index(fields=["-published_at"]),
            models.Index(fields=["status"]),
            models.Index(fields=["slug"]),
        ]

    def __str__(self) -> str:
        return self.title

    def clean(self) -> None:
        """Refuse publication without a routable slug.

        An already-published legacy row whose slug and title are unchanged
        is exempt: saves leave its unroutable slug alone, so unrelated edits
        stay savable until an operator repairs the slug. Every other
        published listing needs a routable effective slug: the supplied one
        when it routes, otherwise the slug derived from the title.
        """
        super().clean()
        persisted = self._persisted_values()
        if self._is_unchanged_legacy_published(persisted, self.title):
            return
        effective_slug = (
            self.slug if _is_routable_slug(self.slug) else slugify(self.title)
        )
        if self.status == self.Status.PUBLISHED and not _is_routable_slug(
            effective_slug
        ):
            raise ValidationError({"slug": _UNUSABLE_SLUG_MESSAGE})
        if _is_routable_slug(effective_slug) and self._slug_exceeds_field_limit(
            effective_slug
        ):
            raise ValidationError({"slug": self._slug_too_long_message()})
        final_slug = (
            effective_slug
            if not _is_routable_slug(self.slug) and _is_routable_slug(effective_slug)
            else self.slug
        )
        if self._slug_is_taken(final_slug):
            raise ValidationError({"slug": _SLUG_TAKEN_MESSAGE})
        self.slug = final_slug

    def _slug_max_length(self) -> int:
        """Return the declared slug field bound a written slug must fit."""
        max_length = getattr(self._meta.get_field("slug"), "max_length", None)
        return max_length if isinstance(max_length, int) else 200

    def _slug_exceeds_field_limit(self, slug: str) -> bool:
        """Return whether ``slug`` exceeds the declared slug field bound."""
        return len(slug) > self._slug_max_length()

    def _slug_too_long_message(self) -> str:
        """Return the shared field error for a slug above its model bound."""
        return (
            "That slug is too long. Shorten the slug or the title so it fits "
            f"within {self._slug_max_length()} characters."
        )

    def _slug_is_taken(self, slug: str) -> bool:
        """Return whether another listing in this organization owns ``slug``."""
        organization_id = getattr(self, "organization_id", None)
        if organization_id is None:
            return False
        taken = type(self).all_objects.filter(
            organization_id=organization_id, slug=slug
        )
        if self.pk is not None:
            taken = taken.exclude(pk=self.pk)
        return taken.exists()

    def _is_unchanged_legacy_published(
        self, persisted: dict[str, Any] | None, effective_title: str
    ) -> bool:
        """Return whether this save leaves an already-published row's slug alone."""
        return bool(
            persisted is not None
            and persisted["status"] == self.Status.PUBLISHED
            and persisted["slug"] == self.slug
            and persisted["title"] == effective_title
        )

    def _persisted_values(self) -> dict[str, Any] | None:
        """Return the stored status, slug and title for an existing row."""
        if self.pk is None:
            return None
        return (
            type(self)
            .all_objects.filter(pk=self.pk)
            .values("status", "slug", "title")
            .first()
        )

    def _reject_overlong_slug(self, slug: str) -> None:
        """Reject a routable slug that exceeds the declared field bound."""
        if self._slug_exceeds_field_limit(slug):
            raise ValidationError({"slug": self._slug_too_long_message()})

    def _derived_routable_slug(self, title: str) -> str:
        """Return the title-derived slug, rejecting an unusable derivation."""
        derived_slug = slugify(title)
        if not _is_routable_slug(derived_slug):
            raise ValidationError({"slug": _UNUSABLE_SLUG_MESSAGE})
        self._reject_overlong_slug(derived_slug)
        return derived_slug

    def _check_published_slug_write(
        self,
        persisted: dict[str, Any],
        slug_written: bool,
        title_written: bool,
    ) -> None:
        """Keep a slug write on an already-published row routable."""
        if not slug_written or self.slug == persisted["slug"]:
            return
        if _is_routable_slug(self.slug):
            self._reject_overlong_slug(self.slug)
            return
        title = self.title if title_written else persisted["title"]
        self.slug = self._derived_routable_slug(title)

    def _apply_publication_slug(
        self,
        persisted: dict[str, Any] | None,
        slug_written: bool,
        title_written: bool,
        update_fields: set[str] | None,
    ) -> None:
        """Land a publishing save on a routable slug, deriving when needed."""
        if persisted is None:
            persisted = {"slug": self.slug, "title": self.title}
        explicit_slug = self.slug if slug_written else persisted["slug"]
        if _is_routable_slug(explicit_slug):
            self._reject_overlong_slug(explicit_slug)
            return
        title = self.title if title_written else persisted["title"]
        self.slug = self._derived_routable_slug(title)
        if update_fields is not None and not slug_written:
            update_fields.add("slug")

    def _require_routable_slug_for_publication(
        self, update_fields: set[str] | None
    ) -> None:
        """Reject a save that would leave this listing published sluglessly.

        The slug that will persist wins when routable; otherwise the slug
        derived from the title that will persist replaces it. Validation
        keys on the status that will persist, not a staged in-memory one:
        a save that does not write ``status`` never publishes through this
        save, and an already-published row stays editable apart from slug
        writes, so legacy unroutable rows keep their repair path instead of
        failing unrelated edits.
        """
        adding = self.pk is None
        persisted = self._persisted_values()
        status_written = adding or update_fields is None or "status" in update_fields
        slug_written = adding or update_fields is None or "slug" in update_fields
        title_written = adding or update_fields is None or "title" in update_fields
        status_will_persist = (
            self.status if persisted is None or status_written else persisted["status"]
        )
        if status_will_persist != self.Status.PUBLISHED:
            return
        if persisted is not None and persisted["status"] == self.Status.PUBLISHED:
            # An already-published row stays editable, but a write that
            # changes its slug must still land on a routable slug.
            self._check_published_slug_write(persisted, slug_written, title_written)
            return
        if not adding and not status_written:
            return
        self._apply_publication_slug(
            persisted, slug_written, title_written, update_fields
        )

    def save(self, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
        """Auto-generate the slug when the title is saved; set published_at."""
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            update_fields = set(update_fields)
            if not update_fields:
                # Django skips this save; leave the in-memory instance alone.
                kwargs["update_fields"] = update_fields
                super().save(*args, **kwargs)
                return

        if not self.slug and (
            update_fields is None or "title" in update_fields or "slug" in update_fields
        ):
            persisted = self._persisted_values()
            title_written = (
                self.pk is None or update_fields is None or "title" in update_fields
            )
            title_for_slug = (
                self.title if title_written or persisted is None else persisted["title"]
            )
            if not self._is_unchanged_legacy_published(persisted, title_for_slug):
                generated_slug = slugify(title_for_slug)
                if generated_slug != self.slug:
                    if _is_routable_slug(
                        generated_slug
                    ) and self._slug_exceeds_field_limit(generated_slug):
                        raise ValidationError({"slug": self._slug_too_long_message()})
                    self.slug = generated_slug
                    if update_fields is not None:
                        update_fields.add("slug")

        self._require_routable_slug_for_publication(update_fields)

        update_fields = prepare_publication_state(
            self,
            update_fields,
            published_value=self.Status.PUBLISHED,
        )
        if update_fields is not None:
            kwargs["update_fields"] = update_fields

        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        """Return the flat URL for this listing.

        All listings use the flat route ``/listings/<slug>/`` (D1).
        """
        return reverse("quickscale_listings:listing_detail", kwargs={"slug": self.slug})

    def get_featured_image_url(self) -> str:
        """Return the public featured image URL through storage's services.

        The stored name is a raw key, so its path is percent-encoded before the
        URL is built; a delimiter in a legacy name otherwise reads as a query
        or fragment instead of part of the key.
        """
        if not self.featured_image:
            return ""
        return _storage.build_public_media_url(
            quote(str(self.featured_image.name), safe="/")
        )

    def get_seo(self) -> Seo:
        """Return this listing page's SEO context, canonical relative."""
        return build_seo(
            self.title,
            description=self.description,
            canonical=self.get_absolute_url(),
        )

    @property
    def is_published(self) -> bool:
        """Check if listing is published"""
        return self.status == self.Status.PUBLISHED

    @property
    def is_sold(self) -> bool:
        """Check if listing is sold"""
        return self.status == self.Status.SOLD

    @property
    def has_price(self) -> bool:
        """Check if listing has a price set"""
        return self.price is not None


class Listing(AbstractListing):
    """Concrete listing model for general-purpose use.

    This model can be used directly or extended for vertical-specific listings.
    For custom listings, extend AbstractListing instead.

    The tenant contract (``organization`` plus the ``objects`` / ``all_objects``
    manager pair) is inherited from ``AbstractListing``.
    """

    class Meta(AbstractListing.Meta):
        abstract = False
        indexes = [
            models.Index(fields=["-published_at"], name="qs_listings_listing_pub_idx"),
            models.Index(fields=["status"], name="qs_listings_listing_status_idx"),
            models.Index(fields=["slug"], name="qs_listings_listing_slug_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["slug", "organization"],
                name="quickscale_listings_listing_slug_organization_unique",
            ),
        ]
