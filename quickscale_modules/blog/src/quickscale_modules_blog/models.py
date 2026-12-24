"""Blog models for QuickScale blog module"""

import posixpath
import re
import warnings
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import models
from django.db.models.fields.files import ImageFieldFile
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from markdownx.models import MarkdownxField
from PIL import Image

from quickscale_core.runtime import Seo, build_seo
from quickscale_modules_orgs.models import TenantModel, prepare_publication_state

from . import _storage


def _build_public_media_url(stored_reference: str) -> str:
    """Return a public URL for a stored media reference.

    Storage's service resolves storage's own settings (rules 3, 4, and 34);
    while storage is switched off, the fallback uses only the project's
    ``MEDIA_URL`` and reads no storage setting.
    """
    services = _storage.storage_services()
    if services is not None:
        return services.build_public_media_url(stored_reference)

    reference = (stored_reference or "").strip()
    if not reference:
        return ""

    parsed = urlparse(reference)
    if parsed.scheme and parsed.netloc:
        return reference

    if reference.startswith("/"):
        return reference

    normalized_media_url = str(settings.MEDIA_URL).strip()
    if not normalized_media_url.startswith("/") and not normalized_media_url.startswith(
        "http"
    ):
        normalized_media_url = "/" + normalized_media_url
    if not normalized_media_url.endswith("/"):
        normalized_media_url += "/"
    return f"{normalized_media_url}{reference.lstrip('/')}"


def _save_format_from_name(file_name: str, detected_format: str | None) -> str:
    """Infer a Pillow save format from the original file name or detected format."""
    if detected_format:
        normalized = detected_format.upper()
        if normalized == "JPG":
            return "JPEG"
        return normalized

    extension = Path(file_name).suffix.lower()
    if extension in {".jpg", ".jpeg"}:
        return "JPEG"
    if extension == ".png":
        return "PNG"
    if extension == ".webp":
        return "WEBP"
    if extension == ".gif":
        return "GIF"
    return "JPEG"


def _thumbnail_save_kwargs(image_format: str) -> dict[str, Any]:
    """Return image-save keyword arguments appropriate for the target format."""
    if image_format in {"JPEG", "WEBP"}:
        return {"quality": 85, "optimize": True}
    if image_format == "PNG":
        return {"optimize": True}
    return {}


def _prepare_thumbnail_image(image: Image.Image, image_format: str) -> Image.Image:
    """Normalize image mode for the requested thumbnail format."""
    if image_format == "JPEG" and image.mode not in {"RGB", "L"}:
        return image.convert("RGB")
    return image


def _content_image_format(content: Any) -> str | None:
    """Return the Pillow format of an incoming upload, or ``None`` if unreadable."""
    try:
        return _storage.media_helpers().detect_image_format(content)
    except _storage.media_helpers().StorageError:
        return None


class _BlogImageFieldFile(ImageFieldFile):
    """FieldFile that records a new upload's decoded format.

    ``FieldFile.save`` receives the bytes in every flow — model assignment and
    a direct ``instance.file.save(name, content)`` — while ``upload_to``
    receives only the instance and the client filename.  This hook has the
    bytes, so it records the format for the filename builders to map; an upload
    Pillow cannot read records ``None`` and is stored as ``.bin``.

    It also records the name storage returned for the write, once that write
    returns; a storage write that never returned leaves it ``None``.  The
    guarded media upload service records its own stored name and incarnation
    separately for compensation, so this ordinary field-save bookkeeping is
    not the identity a failed guarded attempt deletes by.
    """

    _validated_image_format: str | None = None
    _stored_name: str | None = None

    def save(self, name: str, content: Any, save: bool = True) -> None:
        self._validated_image_format = _content_image_format(content)
        super().save(name, content, save=save)
        self._stored_name = self.name
        # ``FieldFile.save`` leaves the stored name string on the instance, so
        # the next attribute access wraps it in a fresh ``FieldFile``; record
        # the allocated name there too for callers inspecting the field.
        stored_file = getattr(self.instance, self.field.attname, None)
        if stored_file is not None and stored_file is not self:
            stored_file._stored_name = self.name


class BlogImageField(models.ImageField):
    """Public image field that records each new upload's decoded format.

    The owner-aware path builders need a server-side validated format to pick
    the stored extension; ``FieldFile`` is where the bytes are available, so
    the field records them for ``upload_to``.  ``BlogMediaAssetImageField``
    subclasses this field because ``0001_initial`` names that public class for
    ``BlogMediaAsset.file`` and keeps it as a stability promise.
    """

    attr_class = _BlogImageFieldFile


class BlogMediaAssetImageField(BlogImageField):
    """Public ``ImageField`` for ``BlogMediaAsset.file`` named by ``0001_initial``."""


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


def _owner_segment(owner_kind: str, owner_id: Any) -> str:
    """Return the leading ``org/<id>`` or ``user/<id>`` segment."""
    try:
        return _storage.media_helpers().media_owner_segment(
            owner_kind=owner_kind, owner=owner_id, strict=True
        )
    except _storage.media_helpers().StorageError as error:
        raise ValueError(str(error)) from error


def _validated_image_format(instance: Any, field_name: str) -> str | None:
    """Return the decoded format the field's ``FieldFile`` recorded, if any."""
    return getattr(getattr(instance, field_name, None), "_validated_image_format", None)


def _local_upload_path(
    module_name: str,
    asset_kind: str,
    filename: str,
    *,
    owner_kind: str,
    owner_id: Any,
    image_format: str | None,
) -> str:
    """Build the owner-scoped path while storage is switched off.

    Mirrors storage's builder layout so enabling storage does not move an
    upload to a different owner prefix.
    """
    extension = _storage.media_helpers().image_extension_for_format(image_format)
    stem = slugify(Path(filename).stem) or "image"
    segment = _owner_segment(owner_kind, owner_id)
    return (
        f"{segment}/{module_name}/{asset_kind}/"
        f"{timezone.now():%Y/%m}/{stem}-{uuid4().hex[:12]}{extension}"
    )


def _owner_aware_upload_path(
    instance: Any,
    filename: str,
    *,
    field_name: str,
    module_name: str,
    asset_kind: str,
    owner_kind: str,
    owner_id: Any,
) -> str:
    """Build one upload path through storage, or its local mirror when off."""
    image_format = _validated_image_format(instance, field_name)
    services = _storage.storage_services()
    if services is not None:
        if owner_kind == "org":
            return services.build_upload_path(
                module_name,
                asset_kind=asset_kind,
                filename=filename,
                image_format=image_format,
                organization=owner_id,
            )
        return services.build_user_upload_path(
            module_name,
            asset_kind=asset_kind,
            filename=filename,
            image_format=image_format,
            user=owner_id,
        )

    return _local_upload_path(
        module_name,
        asset_kind,
        filename,
        owner_kind=owner_kind,
        owner_id=owner_id,
        image_format=image_format,
    )


def blog_media_upload_to(instance: "BlogMediaAsset", filename: str) -> str:
    """Build an organization-owned upload path for blog media assets.

    The stored extension is the fixed mapping of the format Pillow read from
    the upload, never the client-supplied filename's suffix.
    """
    return _owner_aware_upload_path(
        instance,
        filename,
        field_name="file",
        module_name="blog",
        asset_kind="uploads",
        owner_kind="org",
        owner_id=_owner_reference(instance, "organization"),
    )


def blog_featured_image_upload_to(instance: "Post", filename: str) -> str:
    """Build an organization-owned upload path for a post's featured image."""
    return _owner_aware_upload_path(
        instance,
        filename,
        field_name="featured_image",
        module_name="blog",
        asset_kind="images",
        owner_kind="org",
        owner_id=_owner_reference(instance, "organization"),
    )


def blog_avatar_upload_to(instance: "AuthorProfile", filename: str) -> str:
    """Build a user-owned upload path for an author avatar."""
    return _owner_aware_upload_path(
        instance,
        filename,
        field_name="avatar",
        module_name="blog",
        asset_kind="avatars",
        owner_kind="user",
        owner_id=_owner_reference(instance, "user"),
    )


class Category(TenantModel):
    """Blog post category"""

    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100, blank=True)
    description = models.TextField(blank=True)

    class Meta(TenantModel.Meta):
        verbose_name_plural = "Categories"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["name", "organization"],
                name="quickscale_blog_category_name_organization_unique",
            ),
            models.UniqueConstraint(
                fields=["slug", "organization"],
                name="quickscale_blog_category_slug_organization_unique",
            ),
            # Make the category row a valid composite-FK target for posts.
            models.UniqueConstraint(
                fields=["id", "organization"],
                name="quickscale_blog_category_id_organization_unique",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
        """Auto-generate slug from name if not provided"""
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        """Return the flat route URL for this category."""
        return reverse("quickscale_blog:category_list", kwargs={"slug": self.slug})

    def get_seo(self) -> Seo:
        """Return this category page's SEO context, canonical relative."""
        return build_seo(
            self.name,
            description=self.description,
            canonical=self.get_absolute_url(),
        )


class Tag(TenantModel):
    """Blog post tag"""

    name = models.CharField(max_length=50)
    slug = models.SlugField(max_length=50, blank=True)

    class Meta(TenantModel.Meta):
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["name", "organization"],
                name="quickscale_blog_tag_name_organization_unique",
            ),
            models.UniqueConstraint(
                fields=["slug", "organization"],
                name="quickscale_blog_tag_slug_organization_unique",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
        """Auto-generate slug from name if not provided"""
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        """Return the flat route URL for this tag."""
        return reverse("quickscale_blog:tag_list", kwargs={"slug": self.slug})

    def get_seo(self) -> Seo:
        """Return this tag page's SEO context, canonical relative."""
        return build_seo(self.name, canonical=self.get_absolute_url())


class AuthorProfile(models.Model):
    """Extended profile for blog post authors

    User-profile extension linked to auth.User — not tenant-scoped.
    """

    tenant_excluded = "User-profile extension linked to auth.User, not tenant-scoped."

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quickscale_blog_author_profile",
    )
    bio = models.TextField(blank=True, help_text="Author biography")
    avatar = BlogImageField(
        upload_to=blog_avatar_upload_to,
        blank=True,
        null=True,
        help_text="Author profile picture",
    )

    class Meta:
        ordering = ["user__username"]

    def __str__(self) -> str:
        return f"{self.user.username} - Author Profile"

    def get_avatar_url(self) -> str:
        """Return the public avatar URL through storage's services when available."""
        if not self.avatar:
            return ""
        return _build_public_media_url(str(self.avatar.name))


class BlogMediaAsset(TenantModel):
    """Uploaded media asset that can be referenced by blog automation workflows."""

    class Kind(models.TextChoices):
        INLINE = "inline", "Inline"
        FEATURED = "featured", "Featured"
        GENERAL = "general", "General"

    file = BlogMediaAssetImageField(upload_to=blog_media_upload_to)
    alt = models.CharField(
        max_length=200,
        blank=True,
        help_text="Alt text for the uploaded image (accessibility)",
    )
    kind = models.CharField(
        max_length=20,
        choices=Kind.choices,
        default=Kind.INLINE,
        help_text="How the asset is intended to be used by the blog workflow",
    )
    original_filename = models.CharField(max_length=255)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="quickscale_blog_media_assets",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.original_filename


_ROUTABLE_SLUG_PATTERN = r"^[-a-zA-Z0-9_]+$"
_ROUTABLE_SLUG_RE = re.compile(r"[-a-zA-Z0-9_]+")


def _is_routable_slug(slug: str | None) -> bool:
    """Return whether ``slug`` matches the blog routes' slug converter."""
    return _ROUTABLE_SLUG_RE.fullmatch(slug or "") is not None


_SLUG_TAKEN_MESSAGE = (
    "That slug is already used by another post in this organization. "
    "Choose a different slug."
)


class Post(TenantModel):
    """Blog post model with Markdown support"""

    # This is local provenance for retrying imports, not a handle to provider
    # state that QuickScale changes or must reconcile on organization removal.
    provider_id_classification = {"source_id": "not-provider-backed"}

    if TYPE_CHECKING:
        category_id: int | None

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="quickscale_blog_posts",
        null=True,
        blank=True,
    )
    content = MarkdownxField(help_text="Post content in Markdown format")
    excerpt = models.TextField(
        max_length=500,
        blank=True,
        help_text="Short excerpt (auto-generated from content if not provided)",
    )
    featured_image = BlogImageField(
        upload_to=blog_featured_image_upload_to,
        blank=True,
        null=True,
        help_text="Featured image for the post",
    )
    featured_image_alt = models.CharField(
        max_length=200,
        blank=True,
        help_text="Alt text for featured image (accessibility)",
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.DRAFT
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="posts",
    )
    tags = models.ManyToManyField(Tag, blank=True, related_name="posts")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)
    source = models.CharField(max_length=64, blank=True, editable=False)
    source_id = models.CharField(max_length=255, null=True, blank=True, editable=False)
    ever_published = models.BooleanField(default=False, editable=False)
    slug_history = models.JSONField(default=list, editable=False)

    class Meta(TenantModel.Meta):
        ordering = ["-published_at", "-created_at"]
        indexes = [
            models.Index(fields=["-published_at"], name="qs_blog_post_publish_idx"),
            models.Index(fields=["status"], name="qs_blog_post_status_idx"),
            models.Index(fields=["slug"], name="qs_blog_post_slug_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["slug", "organization"],
                name="quickscale_blog_post_slug_organization_unique",
            ),
            models.UniqueConstraint(
                fields=["organization", "source", "source_id"],
                condition=models.Q(source_id__isnull=False),
                name="quickscale_blog_post_source_id_organization_unique",
            ),
        ]

    def __str__(self) -> str:
        return self.title

    def clean(self) -> None:
        """Refuse a slug this save cannot write as a routable, untaken slug.

        An already-published legacy row whose slug and title are unchanged
        is exempt: saves leave its blank slug alone, so unrelated edits
        stay savable. Every other published post needs a routable effective
        slug, and any status whose save would write a taken slug is refused
        here so forms show a correctable error instead of failing at the
        database constraint.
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
            raise ValidationError(
                {
                    "slug": (
                        "A published post needs a usable slug. Enter a "
                        "slug with letters, numbers, hyphens or "
                        "underscores, or use a title that produces one."
                    )
                }
            )
        if _is_routable_slug(effective_slug) and self._slug_exceeds_field_limit(
            effective_slug
        ):
            raise ValidationError(
                {
                    "slug": (
                        "That slug is too long. Shorten the slug or the "
                        f"title so it fits within {self._slug_max_length()} "
                        "characters."
                    )
                }
            )
        if _is_routable_slug(effective_slug) and self._slug_is_taken(effective_slug):
            raise ValidationError({"slug": _SLUG_TAKEN_MESSAGE})
        if not _is_routable_slug(self.slug) and _is_routable_slug(effective_slug):
            self.slug = effective_slug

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

    def _slug_max_length(self) -> int:
        """Return the declared slug field bound a written slug must fit."""
        max_length = getattr(self._meta.get_field("slug"), "max_length", None)
        return max_length if isinstance(max_length, int) else 200

    def _slug_exceeds_field_limit(self, slug: str) -> bool:
        """Return whether ``slug`` exceeds the declared slug field bound."""
        return len(slug) > self._slug_max_length()

    def _slug_is_taken(self, slug: str) -> bool:
        """Return whether another post in this organization owns ``slug``."""
        organization_id = getattr(self, "organization_id", None)
        if organization_id is None:
            return False
        taken = type(self).all_objects.filter(
            organization_id=organization_id, slug=slug
        )
        if self.pk is not None:
            taken = taken.exclude(pk=self.pk)
        return taken.exists()

    def _require_routable_slug_for_publication(
        self, update_fields: set[str] | None
    ) -> None:
        """Reject a save that transitions this post to published sluglessly.

        The slug that will persist wins when routable; otherwise the slug
        derived from the title that will persist replaces it. A save that
        does not write ``status`` never publishes through this save, and an
        already-published row stays editable, so legacy blank-slug rows keep
        their repair path instead of failing unrelated edits.
        """
        if self.status != self.Status.PUBLISHED:
            return
        adding = self.pk is None
        writes_status = update_fields is None or "status" in update_fields
        if not adding and not writes_status:
            return
        persisted = self._persisted_values()
        slug_written = adding or update_fields is None or "slug" in update_fields
        title_written = adding or update_fields is None or "title" in update_fields
        if persisted is not None and persisted["status"] == self.Status.PUBLISHED:
            if (
                slug_written
                and self.slug != persisted["slug"]
                and _is_routable_slug(self.slug)
                and self._slug_is_taken(self.slug)
            ):
                raise ValidationError({"slug": _SLUG_TAKEN_MESSAGE})
            return
        if persisted is None:
            persisted = {"slug": self.slug, "title": self.title}
        explicit_slug = self.slug if slug_written else persisted["slug"]
        title = self.title if title_written else persisted["title"]
        derived_slug: str | None = None
        if _is_routable_slug(explicit_slug):
            effective_slug = explicit_slug
        else:
            candidate_slug = slugify(title)
            if not _is_routable_slug(candidate_slug):
                raise ValidationError(
                    {
                        "slug": (
                            "A published post needs a usable slug. Enter a "
                            "slug with letters, numbers, hyphens or "
                            "underscores, or use a title that produces one."
                        )
                    }
                )
            effective_slug = candidate_slug
            derived_slug = candidate_slug
        if self._slug_exceeds_field_limit(effective_slug):
            raise ValidationError(
                {
                    "slug": (
                        "That slug is too long. Shorten the slug or the "
                        f"title so it fits within {self._slug_max_length()} "
                        "characters."
                    )
                }
            )
        if self._slug_is_taken(effective_slug):
            raise ValidationError({"slug": _SLUG_TAKEN_MESSAGE})
        if derived_slug is not None:
            self.slug = derived_slug
            if update_fields is not None and not slug_written:
                update_fields.add("slug")

    @staticmethod
    def _excerpt_from_content(content: str) -> str:
        """Return the default excerpt for this Markdown content."""
        plain_text = content.replace("#", "").replace("*", "").replace("`", "")
        return plain_text[:300] + "..." if len(plain_text) > 300 else plain_text

    def _fill_excerpt(self, update_fields: set[str] | None) -> None:
        """Fill a blank excerpt when its source is part of the save."""
        if self.excerpt or not self.content:
            return
        if update_fields is not None and not {"content", "excerpt"} & update_fields:
            return
        generated_excerpt = self._excerpt_from_content(self.content)
        if generated_excerpt != self.excerpt:
            self.excerpt = generated_excerpt
            if update_fields is not None:
                update_fields.add("excerpt")

    def save(self, *args, _import_write=False, **kwargs) -> None:  # type: ignore[no-untyped-def]
        """Auto-generate slug and excerpt when their source is in this save."""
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
                        raise ValidationError(
                            {
                                "slug": (
                                    "That slug is too long. Shorten the slug "
                                    "or the title so it fits within "
                                    f"{self._slug_max_length()} characters."
                                )
                            }
                        )
                    if _is_routable_slug(generated_slug) and self._slug_is_taken(
                        generated_slug
                    ):
                        raise ValidationError({"slug": _SLUG_TAKEN_MESSAGE})
                    self.slug = generated_slug
                    if update_fields is not None:
                        update_fields.add("slug")

        self._require_routable_slug_for_publication(update_fields)

        update_fields = prepare_publication_state(
            self,
            update_fields,
            published_value=self.Status.PUBLISHED,
            infer_publication_from_date=self.source_id is None,
        )

        # The import plan already resolved explicit excerpt defaults.
        if not _import_write:
            self._fill_excerpt(update_fields)
        if update_fields is not None:
            kwargs["update_fields"] = update_fields

        super().save(*args, **kwargs)

        # Generate thumbnails for featured image
        if not _import_write and self.featured_image:
            self._generate_thumbnails()

    def get_absolute_url(self) -> str:
        """Return the flat route URL for this post."""
        return reverse("quickscale_blog:post_detail", kwargs={"slug": self.slug})

    def get_featured_image_url(self) -> str:
        """Return the public featured image URL through storage's services when available."""
        if not self.featured_image:
            return ""
        return _build_public_media_url(str(self.featured_image.name))

    def get_seo(self) -> Seo:
        """Return this post's page SEO context, canonical relative."""
        return build_seo(
            self.title,
            description=self.excerpt,
            canonical=self.get_absolute_url(),
            image=self.get_featured_image_url(),
            og_type="article",
        )

    def _get_thumbnail_name(self, size: str) -> str:
        """Return the storage-relative thumbnail name for a given size.

        A pre-owner original keeps its stored name and stays readable, but a
        derivative written now is a new object, so it lands under the post's
        organization prefix instead of recreating an unowned key.
        """
        file_name = str(self.featured_image.name)
        directory, filename = posixpath.split(file_name)
        if file_name.split("/", 1)[0] not in {"org", "user"}:
            directory = posixpath.join(
                _owner_segment("org", _owner_reference(self, "organization")),
                "blog/images",
            )
        stem, extension = posixpath.splitext(filename)
        return posixpath.join(
            directory,
            "thumbnails",
            f"{stem}_{size}{extension}",
        )

    def _generate_thumbnails(self) -> None:
        """Generate thumbnail versions of featured image"""
        if not self.featured_image:
            return

        sizes = {
            "small": (300, 200),
            "medium": (800, 450),
        }

        storage = self.featured_image.storage
        source_name = str(self.featured_image.name)

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with storage.open(source_name, "rb") as source_file:
                    with Image.open(source_file) as image:
                        source_format = _save_format_from_name(
                            source_name, image.format
                        )
                        for size_name, dimensions in sizes.items():
                            img_copy = image.copy()
                            img_copy.thumbnail(dimensions, Image.Resampling.LANCZOS)
                            prepared = _prepare_thumbnail_image(img_copy, source_format)
                            thumbnail_name = self._get_thumbnail_name(size_name)
                            output = BytesIO()
                            prepared.save(
                                output,
                                format=source_format,
                                **_thumbnail_save_kwargs(source_format),
                            )
                            output.seek(0)
                            if storage.exists(thumbnail_name):
                                storage.delete(thumbnail_name)
                            storage.save(
                                thumbnail_name,
                                ContentFile(output.getvalue()),
                            )
        except (
            AttributeError,
            FileNotFoundError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
            NotImplementedError,
            OSError,
            ValueError,
        ):
            return

    def get_thumbnail_url(self, size: str = "medium") -> str:
        """Get URL for thumbnail of specified size"""
        if not self.featured_image:
            return ""

        thumbnail_name = self._get_thumbnail_name(size)

        try:
            if self.featured_image.storage.exists(thumbnail_name):
                return _build_public_media_url(thumbnail_name)
        except (
            AttributeError,
            FileNotFoundError,
            NotImplementedError,
            OSError,
            ValueError,
        ):
            return self.get_featured_image_url()

        return self.get_featured_image_url()
