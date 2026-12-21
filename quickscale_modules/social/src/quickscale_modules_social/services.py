"""Read-only runtime services for the QuickScale social module."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from django.conf import settings
from django.db import transaction
from django.db.utils import OperationalError, ProgrammingError

from quickscale_modules_social import _cache
from quickscale_modules_social._cache import organization_cache_keys
from quickscale_modules_social._contracts import (
    SOCIAL_EMBEDS_CACHE_KEY,
    SocialEmbedResolution,
    SOCIAL_LINKS_CACHE_KEY,
    SOCIAL_STATUS_DISABLED,
    SOCIAL_STATUS_EMPTY,
    SOCIAL_STATUS_ENABLED,
    SOCIAL_STATUS_ERROR,
    SocialConfigurationError,
    get_social_provider_metadata,
    social_provider_supports_embeds,
)
from quickscale_modules_social._settings import (
    SocialRuntimeSettingsSnapshot,
    get_social_runtime_settings,
)
from quickscale_modules_social.exceptions import SocialError
from quickscale_modules_social.models import SocialEmbed, SocialLink

#: The stable message a published embed record carries when its stored
#: resolution failed.  The raw exception text stays on the model (and the
#: admin); the public payload never echoes it (rule 9).
_PUBLIC_RESOLUTION_ERROR = "Embed metadata could not be resolved."


def _database_error_messages(exc: BaseException) -> tuple[str, ...]:
    messages: list[str] = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        message = str(current).strip()
        if message:
            messages.append(message.lower())

        next_exc = current.__cause__
        if not isinstance(next_exc, BaseException):
            next_exc = (
                current.__context__
                if isinstance(current.__context__, BaseException)
                else None
            )
        current = next_exc

    return tuple(messages)


def _is_missing_social_table_error(exc: BaseException, *, table_name: str) -> bool:
    if not isinstance(exc, (OperationalError, ProgrammingError)):
        return False

    normalized_table_name = table_name.lower()
    for message in _database_error_messages(exc):
        if (
            f'relation "{normalized_table_name}" does not exist' in message
            or f"relation '{normalized_table_name}' does not exist" in message
            or f"no such table: {normalized_table_name}" in message
            or f"no such table: main.{normalized_table_name}" in message
        ):
            return True

    return False


@dataclass(frozen=True)
class SocialLinkRecord:
    """Read-only runtime representation of a published social link."""

    id: int
    title: str
    description: str
    provider_name: str
    provider_display_name: str
    url: str
    source_url: str
    display_order: int

    @classmethod
    def from_model(cls, link: SocialLink) -> SocialLinkRecord:
        """Build a runtime record from a stored social link row."""
        metadata = get_social_provider_metadata(link.provider_name)
        return cls(
            id=link.pk,
            title=link.title,
            description=link.description,
            provider_name=link.provider_name,
            provider_display_name=(
                metadata.display_name if metadata is not None else link.provider_name
            ),
            url=link.normalized_url,
            source_url=link.url,
            display_order=link.display_order,
        )


@dataclass(frozen=True)
class SocialEmbedRecord:
    """Read-only runtime representation of a published social embed."""

    id: int
    title: str
    description: str
    provider_name: str
    provider_display_name: str
    url: str
    source_url: str
    display_order: int
    resolution_status: str
    resolution_error: str | None
    embed_url: str | None
    thumbnail_url: str | None
    embed_width: int | None
    embed_height: int | None
    thumbnail_width: int | None
    thumbnail_height: int | None
    last_resolution_attempt_at: str | None
    last_resolved_at: str | None

    @classmethod
    def from_model(cls, embed: SocialEmbed) -> SocialEmbedRecord:
        """Build a runtime record from a stored social embed row.

        ``resolution_error`` carries the stable public marker, never the
        stored exception text (rule 9: a public payload returns no exception
        text).  The raw message stays operator-visible on the model and in
        the admin.
        """
        metadata = get_social_provider_metadata(embed.provider_name)
        return cls(
            id=embed.pk,
            title=embed.title,
            description=embed.description,
            provider_name=embed.provider_name,
            provider_display_name=(
                metadata.display_name if metadata is not None else embed.provider_name
            ),
            url=embed.normalized_url,
            source_url=embed.url,
            display_order=embed.display_order,
            resolution_status=embed.resolution_status or SocialEmbedResolution.PENDING,
            resolution_error=(
                _PUBLIC_RESOLUTION_ERROR if embed.resolution_error else None
            ),
            embed_url=embed.resolved_embed_url or None,
            thumbnail_url=embed.resolved_thumbnail_url or None,
            embed_width=embed.resolved_width,
            embed_height=embed.resolved_height,
            thumbnail_width=embed.resolved_thumbnail_width,
            thumbnail_height=embed.resolved_thumbnail_height,
            last_resolution_attempt_at=(
                embed.last_resolution_attempt_at.isoformat()
                if embed.last_resolution_attempt_at is not None
                else None
            ),
            last_resolved_at=(
                embed.last_resolved_at.isoformat()
                if embed.last_resolved_at is not None
                else None
            ),
        )


def invalidate_social_cache() -> None:
    """Clear only the bare social cache keys.

    Compatibility helper retained for direct imports, but not safe as a
    tenant-scoped bulk invalidation API because tenant reads use org-partitioned
    cache keys.
    """
    _cache.invalidate_partitions((SOCIAL_LINKS_CACHE_KEY, SOCIAL_EMBEDS_CACHE_KEY))


def invalidate_organization_cache(organization_id: object) -> None:
    """Clear bare and organization-scoped social keys under partition locks.

    This is social's declared organization-cache invalidation hook: the orgs
    purge boundary collects it through ``organization_cache_invalidation_hooks``
    so a fill serializes with purge and no pre-purge payload stays reachable.
    """
    _cache.invalidate_partitions(organization_cache_keys(organization_id))


def _serialize_records(
    records: tuple[SocialLinkRecord, ...] | tuple[SocialEmbedRecord, ...],
) -> list[dict[str, object]]:
    return [asdict(record) for record in records]


def _load_link_records(payload: object) -> tuple[SocialLinkRecord, ...] | None:
    if not isinstance(payload, list):
        return None

    records: list[SocialLinkRecord] = []
    try:
        for item in payload:
            if not isinstance(item, dict):
                return None
            records.append(SocialLinkRecord(**item))
    except TypeError:
        return None

    return tuple(records)


def _load_embed_records(payload: object) -> tuple[SocialEmbedRecord, ...] | None:
    if not isinstance(payload, list):
        return None

    records: list[SocialEmbedRecord] = []
    try:
        for item in payload:
            if not isinstance(item, dict):
                return None
            # A cache entry written by an older release could still carry raw
            # resolution text; sanitize on read so a cache hit can never
            # publish it (rule 9).
            sanitized = dict(item)
            if sanitized.get("resolution_error"):
                sanitized["resolution_error"] = _PUBLIC_RESOLUTION_ERROR
            records.append(SocialEmbedRecord(**sanitized))
    except TypeError:
        return None

    return tuple(records)


def _embed_provider_allowlist(provider_allowlist: tuple[str, ...]) -> list[str]:
    return [
        provider
        for provider in provider_allowlist
        if social_provider_supports_embeds(provider)
    ]


def _payload_allowlists(
    runtime_settings: SocialRuntimeSettingsSnapshot | None,
) -> tuple[list[str] | None, list[str] | None]:
    # Rule 3: the configured allowlist comes only from the validated runtime
    # snapshot.  Without one (the error payload), it is unavailable rather
    # than a catalog default the project never configured.
    if runtime_settings is None:
        return (None, None)

    provider_allowlist = list(runtime_settings.provider_allowlist)
    return (
        provider_allowlist,
        _embed_provider_allowlist(runtime_settings.provider_allowlist),
    )


def _base_payload(
    *,
    surface: str,
    status: str,
    enabled: bool,
    public_path: str,
    runtime_settings: SocialRuntimeSettingsSnapshot | None,
    error: str | None,
) -> dict[str, object]:
    provider_allowlist, embed_provider_allowlist = _payload_allowlists(runtime_settings)
    return {
        "module": "social",
        "surface": surface,
        "status": status,
        "enabled": enabled,
        "public_path": public_path,
        "integration_base_path": settings.QS_SOCIAL_INTEGRATION_BASE_PATH,
        "integration_embeds_path": settings.QS_SOCIAL_INTEGRATION_EMBEDS_PATH,
        "provider_allowlist": provider_allowlist,
        "embed_provider_allowlist": embed_provider_allowlist,
        "error": error,
    }


def _link_tree_payload(
    *,
    status: str,
    enabled: bool,
    runtime_settings: SocialRuntimeSettingsSnapshot | None,
    links: tuple[SocialLinkRecord, ...] = (),
    error: str | None = None,
) -> dict[str, object]:
    payload = _base_payload(
        surface="link_tree",
        status=status,
        enabled=enabled,
        public_path=settings.QS_SOCIAL_LINK_TREE_PATH,
        runtime_settings=runtime_settings,
        error=error,
    )
    payload.update(
        {
            # Rule 3: an option-derived value comes only from the validated
            # runtime snapshot.  When no valid settings exist (the error
            # payload), it is explicitly unavailable rather than a code-side
            # copy of the manifest default.
            "layout_variant": (
                runtime_settings.layout_variant
                if runtime_settings is not None
                else None
            ),
            "links_per_page": (
                runtime_settings.links_per_page
                if runtime_settings is not None
                else None
            ),
            "total_links": len(links),
            "links": _serialize_records(links),
        }
    )
    return payload


def _embeds_payload(
    *,
    status: str,
    enabled: bool,
    runtime_settings: SocialRuntimeSettingsSnapshot | None,
    embeds: tuple[SocialEmbedRecord, ...] = (),
    error: str | None = None,
) -> dict[str, object]:
    payload = _base_payload(
        surface="embeds",
        status=status,
        enabled=enabled,
        public_path=settings.QS_SOCIAL_EMBEDS_PATH,
        runtime_settings=runtime_settings,
        error=error,
    )
    payload.update(
        {
            # Rule 3: see ``_link_tree_payload``; the error payload reports
            # unavailable option-derived values instead of manifest defaults.
            "cache_ttl_seconds": (
                runtime_settings.cache_ttl_seconds
                if runtime_settings is not None
                else None
            ),
            "embeds_per_page": (
                runtime_settings.embeds_per_page
                if runtime_settings is not None
                else None
            ),
            "total_embeds": len(embeds),
            "embeds": _serialize_records(embeds),
        }
    )
    return payload


def _cached_link_records(
    cache_key: str,
    ttl_seconds: int,
) -> tuple[SocialLinkRecord, ...] | None:
    payload = _cache.read_entry(cache_key, ttl_seconds)
    if payload is None:
        return None
    return _load_link_records(payload)


def _cached_embed_records(
    cache_key: str,
    ttl_seconds: int,
) -> tuple[SocialEmbedRecord, ...] | None:
    payload = _cache.read_entry(cache_key, ttl_seconds)
    if payload is None:
        return None
    return _load_embed_records(payload)


def list_published_social_links(
    runtime_settings: SocialRuntimeSettingsSnapshot | None = None,
) -> tuple[SocialLinkRecord, ...]:
    """Return published curated links for the current tenant context.

    The query is auto-scoped by TenantManager to the current organization
    via the ContextVar (set by TenantMiddleware).  For public/anonymous
    access, the caller (manifest layer) must resolve the System org before
    calling this function per D2.
    """
    runtime_settings = runtime_settings or get_social_runtime_settings()
    if not runtime_settings.link_tree_enabled:
        return ()
    cache_key = _cache.partition_key(SOCIAL_LINKS_CACHE_KEY)
    records = _cached_link_records(cache_key, runtime_settings.cache_ttl_seconds)
    if records is None:
        with _cache.partition_locks(_cache.context_partition_keys()):
            records = _cached_link_records(
                cache_key, runtime_settings.cache_ttl_seconds
            )
            if records is None:
                generation, issued_at = _cache.begin_fill()
                try:
                    # The read runs in its own savepoint so a missing relation
                    # rolls back to it and the classification below runs on a
                    # usable transaction even inside the caller's org_scope.
                    with transaction.atomic():
                        records = tuple(
                            SocialLinkRecord.from_model(link)
                            for link in SocialLink.objects.filter(
                                is_published=True
                            ).order_by(
                                "display_order",
                                "title",
                                "pk",
                            )
                        )
                except (OperationalError, ProgrammingError) as exc:
                    if _is_missing_social_table_error(
                        exc, table_name=SocialLink._meta.db_table
                    ):
                        return ()
                    raise
                _cache.write_entry(
                    cache_key,
                    _serialize_records(records),
                    generation=generation,
                    issued_at=issued_at,
                )
    filtered = [
        record
        for record in records
        if record.provider_name in runtime_settings.provider_allowlist
    ]
    return tuple(filtered[: runtime_settings.links_per_page])


def list_published_social_embeds(
    runtime_settings: SocialRuntimeSettingsSnapshot | None = None,
) -> tuple[SocialEmbedRecord, ...]:
    """Return published curated embeds for the current tenant context.

    The query is auto-scoped by TenantManager to the current organization
    via the ContextVar (set by TenantMiddleware).  For public/anonymous
    access, the caller (manifest layer) must resolve the System org before
    calling this function per D2.
    """
    runtime_settings = runtime_settings or get_social_runtime_settings()
    if not runtime_settings.embeds_enabled:
        return ()
    cache_key = _cache.partition_key(SOCIAL_EMBEDS_CACHE_KEY)
    records = _cached_embed_records(cache_key, runtime_settings.cache_ttl_seconds)
    if records is None:
        with _cache.partition_locks(_cache.context_partition_keys()):
            records = _cached_embed_records(
                cache_key, runtime_settings.cache_ttl_seconds
            )
            if records is None:
                generation, issued_at = _cache.begin_fill()
                try:
                    # The read runs in its own savepoint so a missing relation
                    # rolls back to it and the classification below runs on a
                    # usable transaction even inside the caller's org_scope.
                    with transaction.atomic():
                        records = tuple(
                            SocialEmbedRecord.from_model(embed)
                            for embed in SocialEmbed.objects.filter(
                                is_published=True
                            ).order_by(
                                "display_order",
                                "title",
                                "pk",
                            )
                        )
                except (OperationalError, ProgrammingError) as exc:
                    if _is_missing_social_table_error(
                        exc,
                        table_name=SocialEmbed._meta.db_table,
                    ):
                        return ()
                    raise
                _cache.write_entry(
                    cache_key,
                    _serialize_records(records),
                    generation=generation,
                    issued_at=issued_at,
                )
    filtered = [
        record
        for record in records
        if record.provider_name in runtime_settings.provider_allowlist
        and social_provider_supports_embeds(record.provider_name)
    ]
    return tuple(filtered[: runtime_settings.embeds_per_page])


def build_social_link_tree_payload() -> dict[str, object]:
    """Return the managed link-tree JSON contract for React/backend consumers.

    Tenant scoping is ambient via the TenantManager (ContextVar).  The
    caller (manifest layer) is responsible for setting the org context:
    System org for public/anonymous access per D2, the active org for
    authenticated access.
    """
    try:
        runtime_settings = get_social_runtime_settings()
    except SocialConfigurationError as exc:
        return _link_tree_payload(
            status=SOCIAL_STATUS_ERROR,
            enabled=False,
            runtime_settings=None,
            error=str(exc),
        )

    if not runtime_settings.link_tree_enabled:
        return _link_tree_payload(
            status=SOCIAL_STATUS_DISABLED,
            enabled=False,
            runtime_settings=runtime_settings,
        )

    links = list_published_social_links(
        runtime_settings=runtime_settings,
    )
    return _link_tree_payload(
        status=SOCIAL_STATUS_ENABLED if links else SOCIAL_STATUS_EMPTY,
        enabled=True,
        runtime_settings=runtime_settings,
        links=links,
    )


def build_social_embeds_payload() -> dict[str, object]:
    """Return the managed embeds JSON contract for React/backend consumers.

    Tenant scoping is ambient via the TenantManager (ContextVar).  The
    caller (manifest layer) is responsible for setting the org context:
    System org for public/anonymous access per D2, the active org for
    authenticated access.
    """
    try:
        runtime_settings = get_social_runtime_settings()
    except SocialConfigurationError as exc:
        return _embeds_payload(
            status=SOCIAL_STATUS_ERROR,
            enabled=False,
            runtime_settings=None,
            error=str(exc),
        )

    if not runtime_settings.embeds_enabled:
        return _embeds_payload(
            status=SOCIAL_STATUS_DISABLED,
            enabled=False,
            runtime_settings=runtime_settings,
        )

    embeds = list_published_social_embeds(
        runtime_settings=runtime_settings,
    )
    return _embeds_payload(
        status=SOCIAL_STATUS_ENABLED if embeds else SOCIAL_STATUS_EMPTY,
        enabled=True,
        runtime_settings=runtime_settings,
        embeds=embeds,
    )


def is_enabled() -> bool:
    """Return whether the module is enabled by ``QS_SOCIAL_ENABLED``.

    Rule 4: the question a caller asks before using an optional module;
    rule 3: the declared setting is read directly, with no default.
    """
    return bool(settings.QS_SOCIAL_ENABLED)


# ``invalidate_social_cache()`` and ``invalidate_organization_cache()`` stay out
# of ``__all__``: the former clears only bare keys and the latter is the
# AppConfig-declared purge hook.
__all__ = [
    "SocialConfigurationError",
    "SocialEmbedRecord",
    "SocialError",
    "SocialLinkRecord",
    "build_social_embeds_payload",
    "build_social_link_tree_payload",
    "is_enabled",
    "list_published_social_embeds",
    "list_published_social_links",
    "organization_cache_keys",
]
