"""Data models for the QuickScale social module."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any, ClassVar

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.utils import timezone

from quickscale_modules_social._contracts import (
    _EMBED_PROVIDER_UNSUPPORTED_MESSAGE,
    SOCIAL_EMBEDS_CACHE_KEY,
    SOCIAL_LINKS_CACHE_KEY,
    SOCIAL_PROVIDER_CHOICES,
    SocialConfigurationError,
    SocialEmbedResolution,
    resolve_social_embed_metadata,
    resolve_social_target,
    social_provider_supports_embeds,
)
from quickscale_modules_social._settings import get_social_runtime_settings
from quickscale_modules_orgs.models import TenantModel

if TYPE_CHECKING:
    from uuid import UUID


#: Embed fields recomputed from the normalized URL/provider during save.
_SOCIAL_EMBED_RESOLUTION_FIELDS: frozenset[str] = frozenset(
    {
        "resolution_status",
        "resolution_error",
        "last_resolution_attempt_at",
        "last_resolved_at",
        "resolved_embed_url",
        "resolved_thumbnail_url",
        "resolved_width",
        "resolved_height",
        "resolved_thumbnail_width",
        "resolved_thumbnail_height",
    }
)


class BaseSocialItem(TenantModel):
    """Shared curated social item fields and normalization behavior."""

    title = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    provider_name = models.CharField(
        max_length=32,
        blank=True,
        choices=SOCIAL_PROVIDER_CHOICES,
        db_index=True,
        help_text="Optional canonical provider name. Leave blank to detect it from the URL.",
    )
    url = models.URLField(max_length=500)
    normalized_url = models.URLField(
        max_length=500,
        blank=True,
        editable=False,
        # No longer globally unique — multiple orgs may link to the same URL.
    )
    display_order = models.PositiveIntegerField(
        default=0,
        db_index=True,
        validators=[MinValueValidator(0)],
    )
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    cache_keys: ClassVar[tuple[str, ...]] = ()
    require_embed_support: ClassVar[bool] = False

    #: Derived columns recomputed from a persisted input.  A partial save
    #: must write them together with their input or the row keeps stale values.
    derived_fields_by_input: ClassVar[dict[str, frozenset[str]]] = {
        "url": frozenset({"provider_name", "normalized_url"}),
    }

    if TYPE_CHECKING:
        # FK attname on TenantModel; unset until the organization is assigned.
        organization_id: UUID | None

    class Meta(TenantModel.Meta):
        abstract = True
        ordering = ["display_order", "title", "pk"]

    def __str__(self) -> str:
        return self.title

    def clean(self) -> None:
        super().clean()

        try:
            runtime_settings = get_social_runtime_settings()
        except SocialConfigurationError as exc:
            raise ValidationError({"__all__": str(exc)}) from exc

        try:
            resolved = resolve_social_target(
                self.url,
                provider=self.provider_name or None,
            )
        except ValueError as exc:
            raise ValidationError({"url": str(exc)}) from exc

        if resolved.provider not in runtime_settings.provider_allowlist:
            raise ValidationError(
                {
                    "provider_name": (
                        "This provider is not allowlisted by "
                        "QUICKSCALE_SOCIAL_PROVIDER_ALLOWLIST."
                    )
                }
            )

        if self.require_embed_support and not social_provider_supports_embeds(
            resolved.provider
        ):
            raise ValidationError(
                {"provider_name": _EMBED_PROVIDER_UNSUPPORTED_MESSAGE}
            )

        self.provider_name = resolved.provider
        self.normalized_url = resolved.url

    def _prepare_for_save(self, update_fields: set[str] | None = None) -> None:
        return None

    @staticmethod
    def _org_cache_keys(
        base_keys: tuple[str, ...],
        org_id: object,
    ) -> list[str]:
        """Build org-scoped cache key variants for a given org ID."""
        keys: list[str] = []
        for base_key in base_keys:
            keys.append(base_key)
            if org_id is not None:
                keys.append(f"{base_key}:org:{org_id}")
        return keys

    def _extend_update_fields(self, update_fields: set[str]) -> set[str]:
        """Return a write set that also carries derived fields of saved inputs."""
        derived_fields: set[str] = set()
        for field_name in update_fields:
            derived_fields.update(self.derived_fields_by_input.get(field_name, ()))
        return update_fields | derived_fields

    @classmethod
    def invalidate_cache_for_organizations(
        cls,
        organization_ids: Iterable[object],
    ) -> None:
        """Purge this model's cache partitions for *organization_ids* on commit.

        Callers capture the affected organizations before their rows disappear.
        Registration after the write keeps a failed write from clearing a live
        entry, and ``transaction.on_commit`` discards the purge if the
        surrounding transaction rolls back.
        """
        keys: list[str] = []
        seen: set[object] = set()
        for organization_id in organization_ids:
            if organization_id in seen:
                continue
            seen.add(organization_id)
            keys.extend(cls._org_cache_keys(cls.cache_keys, organization_id))
        if keys:
            transaction.on_commit(lambda: cache.delete_many(keys))

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Save the item, keeping derived values current on partial saves.

        Normalization and embed resolution recompute fields in memory.  A
        caller-supplied ``update_fields`` would otherwise persist only the
        named inputs and leave the derived columns stale, so each derived
        field whose input is being written joins the write set.  An empty
        ``update_fields`` remains Django's no-op.
        """
        update_fields: set[str] | None = kwargs.get("update_fields")
        if update_fields is not None:
            update_fields = set(update_fields)
            if not update_fields:
                # Django skips this save; skip recomputation too so the
                # in-memory instance is left untouched.
                kwargs["update_fields"] = update_fields
                super().save(*args, **kwargs)
                return
            kwargs["update_fields"] = self._extend_update_fields(update_fields)

        # Capture previous org ownership before the mutation so we can
        # invalidate both the old and new cache partitions (001).
        previous_org_id: object = None
        if self.pk is not None:
            previous = (
                type(self)
                .all_objects.filter(pk=self.pk)
                .values("organization_id")
                .first()
            )
            if previous is not None:
                previous_org_id = previous["organization_id"]

        self.full_clean()
        self._prepare_for_save(update_fields)
        super().save(*args, **kwargs)

        # Rule 21: compute the partitions eagerly, purge only if the write
        # commits — a rolled-back save must not clear a live cache entry.
        organization_ids: list[object] = [self.organization_id]
        if previous_org_id is not None and previous_org_id != self.organization_id:
            organization_ids.append(previous_org_id)
        self.invalidate_cache_for_organizations(organization_ids)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        result = super().delete(*args, **kwargs)
        self.invalidate_cache_for_organizations([self.organization_id])
        return result


class SocialLink(BaseSocialItem):
    """Curated outbound links for the public social link-tree surface."""

    cache_keys = (SOCIAL_LINKS_CACHE_KEY,)

    class Meta(BaseSocialItem.Meta):
        pass


class SocialEmbed(BaseSocialItem):
    """Curated embed-capable social entries for the public embed surface."""

    cache_keys = (SOCIAL_EMBEDS_CACHE_KEY,)
    require_embed_support = True
    resolution_status = models.CharField(
        max_length=16,
        choices=SocialEmbedResolution.choices,
        default=SocialEmbedResolution.PENDING,
        editable=False,
        db_index=True,
    )
    resolution_error = models.TextField(blank=True, default="", editable=False)
    last_resolution_attempt_at = models.DateTimeField(
        blank=True,
        null=True,
        editable=False,
    )
    last_resolved_at = models.DateTimeField(blank=True, null=True, editable=False)
    resolved_embed_url = models.URLField(
        max_length=500,
        blank=True,
        default="",
        editable=False,
    )
    resolved_thumbnail_url = models.URLField(
        max_length=500,
        blank=True,
        default="",
        editable=False,
    )
    resolved_width = models.PositiveIntegerField(blank=True, null=True, editable=False)
    resolved_height = models.PositiveIntegerField(blank=True, null=True, editable=False)
    resolved_thumbnail_width = models.PositiveIntegerField(
        blank=True,
        null=True,
        editable=False,
    )
    resolved_thumbnail_height = models.PositiveIntegerField(
        blank=True,
        null=True,
        editable=False,
    )

    derived_fields_by_input = {
        "url": BaseSocialItem.derived_fields_by_input["url"]
        | _SOCIAL_EMBED_RESOLUTION_FIELDS,
    }

    def _should_refresh_resolution(self) -> bool:
        if self.pk is None:
            return True

        previous = (
            SocialEmbed.all_objects.filter(pk=self.pk)
            .values(
                "normalized_url",
                "provider_name",
            )
            .first()
        )
        if previous is None:
            return True
        if previous["normalized_url"] != self.normalized_url:
            return True
        if previous["provider_name"] != self.provider_name:
            return True
        if self.last_resolution_attempt_at is None:
            return True
        return bool(
            self.resolution_status != SocialEmbedResolution.ERROR
            and not self.resolved_embed_url
        )

    def refresh_resolution_metadata(self, *, force: bool = False) -> None:
        if not force and not self._should_refresh_resolution():
            return

        attempted_at = timezone.now()
        self.last_resolution_attempt_at = attempted_at
        try:
            metadata = resolve_social_embed_metadata(
                self.normalized_url or self.url,
                provider=self.provider_name,
            )
        except ValueError as exc:
            self.resolution_status = SocialEmbedResolution.ERROR
            self.resolution_error = str(exc)
            self.last_resolved_at = None
            self.resolved_embed_url = ""
            self.resolved_thumbnail_url = ""
            self.resolved_width = None
            self.resolved_height = None
            self.resolved_thumbnail_width = None
            self.resolved_thumbnail_height = None
            return

        self.resolution_status = SocialEmbedResolution.RESOLVED
        self.resolution_error = ""
        self.last_resolved_at = attempted_at
        self.resolved_embed_url = metadata.embed_url
        self.resolved_thumbnail_url = metadata.thumbnail_url or ""
        self.resolved_width = metadata.embed_width
        self.resolved_height = metadata.embed_height
        self.resolved_thumbnail_width = metadata.thumbnail_width
        self.resolved_thumbnail_height = metadata.thumbnail_height

    def _prepare_for_save(self, update_fields: set[str] | None = None) -> None:
        if update_fields is not None and "url" not in update_fields:
            # A partial save that does not write the URL cannot persist
            # resolution metadata; leave the instance untouched.
            return
        # When the URL is written, recompute from that URL so the write set
        # never carries metadata derived from an earlier unsaved value.
        self.refresh_resolution_metadata(force=update_fields is not None)

    class Meta(BaseSocialItem.Meta):
        pass
