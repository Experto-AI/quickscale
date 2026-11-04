"""Listing models for QuickScale listings module"""

from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from django.db import models
from django.db.models.fields.files import ImageFieldFile
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from PIL import Image, UnidentifiedImageError

from quickscale_modules_orgs.models import TenantModel

from . import _storage

#: The fixed extension for each Pillow format listings accepts. A stored name
#: never takes its extension from the client-supplied filename.
_IMAGE_EXTENSION_BY_FORMAT: dict[str, str] = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
    "GIF": ".gif",
    "BMP": ".bmp",
    "TIFF": ".tif",
}


def _content_image_format(content: Any) -> str | None:
    """Return the Pillow format of an incoming upload, or ``None`` if unreadable."""
    if content is None:
        return None
    try:
        content.seek(0)
        with Image.open(content) as image:
            image_format = str(image.format or "").upper()
    except (
        Image.DecompressionBombError,
        UnidentifiedImageError,
        OSError,
        ValueError,
    ):
        return None
    finally:
        content.seek(0)
    return image_format or None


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
    owner_state = getattr(owner, "_state", None)
    if owner_state is not None and getattr(owner_state, "adding", False):
        raise ValueError("A media owner must be saved before media is stored")

    identifier = getattr(owner, "pk", owner)
    if identifier is None:
        raise ValueError("A media owner requires a saved primary key")

    if isinstance(identifier, UUID):
        return identifier.hex

    text = str(identifier).strip()
    try:
        return UUID(text).hex
    except AttributeError, ValueError:
        pass

    if not (text.isascii() and text.isalnum()):
        raise ValueError("A media owner identifier must be path-safe")
    return text


def _owner_reference(instance: Any, field_name: str) -> Any:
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


def _owner_segment(owner_id: Any) -> str:
    """Return the leading ``org/<id>`` segment for a listing owner."""
    return f"org/{_owner_identifier(owner_id)}"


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

    extension = _IMAGE_EXTENSION_BY_FORMAT.get(image_format or "", ".bin")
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

        # Set published_at when status changes to published
        if self.status == self.Status.PUBLISHED and not self.published_at:
            self.published_at = timezone.now()

        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        """Return the flat URL for this listing.

        All listings use the flat route ``/listings/<slug>/`` (D1).
        """
        return reverse("quickscale_listings:listing_detail", kwargs={"slug": self.slug})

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
