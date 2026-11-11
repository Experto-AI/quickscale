"""Listing models for QuickScale listings module"""

from pathlib import Path
from typing import Any
from uuid import uuid4

from django.db import models
from django.db.models.fields.files import ImageFieldFile
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from quickscale_core.runtime import Seo, build_seo
from quickscale_modules_orgs.models import TenantModel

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

    def save(self, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
        """Auto-generate slug and set published_at on status change"""
        if not self.slug:
            self.slug = slugify(self.title)

        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            update_fields = set(update_fields)

        previous_slug = None
        previous_published_at = None
        if self.pk is not None and (
            update_fields is None or "slug" in update_fields or not self.ever_published
        ):
            previous = (
                type(self)
                .all_objects.filter(pk=self.pk)
                .values("slug", "published_at")
                .first()
            )
            if previous is not None:
                previous_slug = previous["slug"]
                previous_published_at = previous["published_at"]

        # Keep every previous slug so an old public URL can redirect (301).
        if previous_slug and previous_slug != self.slug:
            history = list(self.slug_history or [])
            if previous_slug not in history:
                history.append(previous_slug)
                self.slug_history = history
                if update_fields is not None:
                    update_fields.add("slug_history")

        # Persist the publication markers even when only ``status`` is saved.
        if self.status == self.Status.PUBLISHED:
            if not self.published_at:
                self.published_at = timezone.now()
                if update_fields is not None:
                    update_fields.add("published_at")
            if not self.ever_published:
                self.ever_published = True
                if update_fields is not None:
                    update_fields.add("ever_published")

        # A pre-marker row carries its publication timestamp but not the marker.
        if not self.ever_published and (
            self.published_at is not None or previous_published_at is not None
        ):
            self.ever_published = True
            if update_fields is not None:
                update_fields.add("ever_published")

        if update_fields is not None:
            kwargs["update_fields"] = update_fields

        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        """Return the flat URL for this listing.

        All listings use the flat route ``/listings/<slug>/`` (D1).
        """
        return reverse("quickscale_listings:listing_detail", kwargs={"slug": self.slug})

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
