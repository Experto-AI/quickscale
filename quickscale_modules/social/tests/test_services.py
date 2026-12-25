"""Tests for social module runtime services."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from typing import TypeVar, cast

import pytest
from django.core.cache import cache
from django.core.cache.backends.base import DEFAULT_TIMEOUT
from django.core.exceptions import ValidationError
from django.db.utils import OperationalError, ProgrammingError
from django.test import override_settings

import quickscale_modules_social._cache as social_cache
import quickscale_modules_social.services as social_services
from quickscale_modules_social._contracts import (
    SOCIAL_EMBEDS_CACHE_KEY,
    DEFAULT_SOCIAL_EMBED_PROVIDER_ALLOWLIST,
    DEFAULT_SOCIAL_PROVIDER_ALLOWLIST,
    SOCIAL_EMBEDS_PATH,
    SocialEmbedResolution,
    SOCIAL_INTEGRATION_BASE_PATH,
    SOCIAL_INTEGRATION_EMBEDS_PATH,
    SOCIAL_LINKS_CACHE_KEY,
    SOCIAL_LINK_TREE_PATH,
    SOCIAL_STATUS_DISABLED,
    SOCIAL_STATUS_EMPTY,
    SOCIAL_STATUS_ENABLED,
    SOCIAL_STATUS_ERROR,
    normalize_social_provider_allowlist,
    normalize_social_url,
    resolve_social_embed_metadata,
    resolve_social_target,
    social_payload_status_code,
)
from quickscale_modules_social._settings import get_social_runtime_settings
from quickscale_modules_social.models import SocialEmbed, SocialLink
from quickscale_modules_social.services import (
    build_social_embeds_payload,
    build_social_link_tree_payload,
    list_published_social_embeds,
    list_published_social_links,
)


TestFunction = TypeVar("TestFunction", bound=Callable[..., object])
django_db = cast(Callable[[TestFunction], TestFunction], pytest.mark.django_db)


def _activate_org_context(org_id: object) -> None:
    """Set the current org context for TenantManager auto-scoping.

    Must be paired with ``_reset_org_context()`` in a ``try/finally`` or
    ``yield`` fixture.
    """
    from quickscale_modules_orgs.current_org import set_current_org_id

    set_current_org_id(org_id)


def _reset_org_context() -> None:
    """Reset the current org context to ``None`` (fail-closed)."""
    from quickscale_modules_orgs.current_org import set_current_org_id

    set_current_org_id(None)


def _cache_entry(
    records: list[dict[str, object]],
    *,
    generation: str = "generation-1",
    issued_at: float | None = None,
) -> dict[str, object]:
    return {
        "generation": generation,
        "issued_at": time.time() if issued_at is None else issued_at,
        "records": records,
    }


def _org_cache_key(base_key: str, org_id: object) -> str:
    return f"{base_key}:org:{org_id}"


def test_get_social_runtime_settings_reads_declared_values_directly() -> None:
    """Runtime settings read the canonical declared values (rule 3).

    Apply canonicalizes and writes the values, and the module's startup check
    validates them; the runtime snapshot neither defaults nor coerces.
    """
    with override_settings(
        QS_SOCIAL_PROVIDER_ALLOWLIST=["youtube", "x"],
        QS_SOCIAL_LAYOUT_VARIANT="cards",
    ):
        snapshot = get_social_runtime_settings()

    assert snapshot.provider_allowlist == ("youtube", "x")
    assert snapshot.layout_variant == "cards"


@django_db
def test_list_published_social_links_uses_canonical_urls_and_invalidates_cache(
    org,
    django_capture_on_commit_callbacks,
) -> None:
    """Published link payloads should normalize URLs and refresh after admin writes."""
    _activate_org_context(org.id)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            SocialLink.objects.create(
                title="QuickScale on LinkedIn",
                provider_name="",
                url="https://www.linkedin.com/company/quickscale/?utm_source=share",
                display_order=20,
                organization=org,
            )

        initial_records = list_published_social_links()

        assert [record.title for record in initial_records] == [
            "QuickScale on LinkedIn"
        ]
        assert initial_records[0].url == "https://www.linkedin.com/company/quickscale"

        with django_capture_on_commit_callbacks(execute=True):
            SocialLink.objects.create(
                title="QuickScale on YouTube",
                provider_name="youtube",
                url="https://youtu.be/abc123?si=share",
                display_order=10,
                organization=org,
            )

        refreshed_records = list_published_social_links()

        assert [record.title for record in refreshed_records] == [
            "QuickScale on YouTube",
            "QuickScale on LinkedIn",
        ]
        assert refreshed_records[0].url == "https://www.youtube.com/watch?v=abc123"

        with override_settings(
            QS_SOCIAL_PROVIDER_ALLOWLIST=["youtube"],
            QS_SOCIAL_LINKS_PER_PAGE=1,
        ):
            filtered_records = list_published_social_links()

        assert [record.title for record in filtered_records] == [
            "QuickScale on YouTube"
        ]
    finally:
        _reset_org_context()


@django_db
def test_list_published_social_links_recovers_from_corrupt_cache_payload(org) -> None:
    """Corrupt cached link payloads should be ignored and refreshed from the DB."""
    _activate_org_context(org.id)
    try:
        SocialLink.objects.create(
            title="QuickScale on LinkedIn",
            provider_name="",
            url="https://www.linkedin.com/company/quickscale/",
            display_order=10,
            organization=org,
        )
    finally:
        _reset_org_context()

    # Set a corrupt payload on this org's cache partition, then query.
    org_cache_key = f"{SOCIAL_LINKS_CACHE_KEY}:org:{org.id}"
    cache.set(org_cache_key, [{"broken": True}], timeout=300)

    _activate_org_context(org.id)
    try:
        records = list_published_social_links()
        cached_envelope = cast(dict[str, object], cache.get(org_cache_key))

        assert [record.provider_name for record in records] == ["linkedin"]
        assert set(cached_envelope) == {"generation", "issued_at", "records"}
        assert isinstance(cached_envelope["generation"], str)
        assert len(cached_envelope["generation"]) == 32
        assert isinstance(cached_envelope["issued_at"], (int, float))
        assert cached_envelope["records"] == [
            {
                "id": records[0].id,
                "title": "QuickScale on LinkedIn",
                "description": "",
                "provider_name": "linkedin",
                "provider_display_name": "LinkedIn",
                "url": "https://www.linkedin.com/company/quickscale",
                "source_url": "https://www.linkedin.com/company/quickscale/",
                "display_order": 10,
            }
        ]
    finally:
        _reset_org_context()


@django_db
def test_build_social_link_tree_payload_uses_empty_state_for_missing_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing link tables should degrade to the existing empty public payload."""

    def raise_missing_table(*args: object, **kwargs: object) -> object:
        raise OperationalError('relation "quickscale_social_sociallink" does not exist')

    cache.delete(SOCIAL_LINKS_CACHE_KEY)
    monkeypatch.setattr(SocialLink.objects, "filter", raise_missing_table)

    payload = build_social_link_tree_payload()

    assert payload["status"] == SOCIAL_STATUS_EMPTY
    assert payload["enabled"] is True
    assert payload["links"] == []
    assert payload["total_links"] == 0
    assert payload["error"] is None
    assert cache.get(SOCIAL_LINKS_CACHE_KEY) is None


@django_db
def test_list_published_social_links_reraises_unrelated_database_faults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only missing-table faults should be absorbed by the public fallback."""

    def raise_unrelated_error(*args: object, **kwargs: object) -> object:
        raise OperationalError("database is locked")

    monkeypatch.setattr(SocialLink.objects, "filter", raise_unrelated_error)

    with pytest.raises(OperationalError, match="database is locked"):
        list_published_social_links()


@django_db
def test_list_published_social_embeds_honors_runtime_toggle_and_filtering(
    org,
) -> None:
    """Published embed payloads should respect embed toggles and provider filtering."""
    _activate_org_context(org.id)
    try:
        SocialEmbed.objects.create(
            title="QuickScale on YouTube",
            provider_name="",
            url="https://www.youtube.com/shorts/alpha123",
            display_order=20,
            organization=org,
        )
        SocialEmbed.objects.create(
            title="QuickScale on TikTok",
            provider_name="",
            url="https://vm.tiktok.com/ZM1234567/",
            display_order=10,
            organization=org,
        )

        initial_records = list_published_social_embeds()

        assert [record.provider_name for record in initial_records] == [
            "tiktok",
            "youtube",
        ]
        assert initial_records[0].resolution_status == SocialEmbedResolution.ERROR
        assert initial_records[0].embed_url is None
        assert (
            initial_records[0].resolution_error
            == "Embed metadata could not be resolved."
        )
        assert initial_records[1].resolution_status == SocialEmbedResolution.RESOLVED
        assert (
            initial_records[1].embed_url
            == "https://www.youtube.com/embed/alpha123?rel=0"
        )

        with override_settings(
            QS_SOCIAL_PROVIDER_ALLOWLIST=["youtube"],
            QS_SOCIAL_EMBEDS_PER_PAGE=1,
        ):
            filtered_records = list_published_social_embeds()

        assert len(filtered_records) == 1
        assert filtered_records[0].provider_name == "youtube"
        assert (
            filtered_records[0].embed_url
            == "https://www.youtube.com/embed/alpha123?rel=0"
        )

        with override_settings(QS_SOCIAL_EMBEDS_ENABLED=False):
            disabled_records = list_published_social_embeds()

        assert disabled_records == ()
    finally:
        _reset_org_context()


@django_db
def test_list_published_social_embeds_recovers_from_non_list_cache_payload(
    org,
) -> None:
    """Non-list embed cache payloads should be ignored and refreshed from the DB."""
    _activate_org_context(org.id)
    try:
        SocialEmbed.objects.create(
            title="QuickScale on YouTube",
            provider_name="",
            url="https://www.youtube.com/shorts/alpha123",
            display_order=10,
            organization=org,
        )
    finally:
        _reset_org_context()

    org_cache_key = f"{SOCIAL_EMBEDS_CACHE_KEY}:org:{org.id}"
    cache.set(org_cache_key, {"broken": True}, timeout=300)

    _activate_org_context(org.id)
    try:
        records = list_published_social_embeds()
        cached_envelope = cast(dict[str, object], cache.get(org_cache_key))
        cached_payload = cast(list[dict[str, object]], cached_envelope["records"])

        assert [record.provider_name for record in records] == ["youtube"]
        assert set(cached_envelope) == {"generation", "issued_at", "records"}
        assert cached_payload[0]["id"] == records[0].id
        assert cached_payload[0]["provider_name"] == "youtube"
        assert (
            cached_payload[0]["embed_url"]
            == "https://www.youtube.com/embed/alpha123?rel=0"
        )
    finally:
        _reset_org_context()


@django_db
def test_list_published_social_embeds_sanitizes_cached_resolution_text(org) -> None:
    """A cache hit carrying stored exception text still answers the marker."""
    _activate_org_context(org.id)
    try:
        SocialEmbed.objects.create(
            title="QuickScale on YouTube",
            provider_name="",
            url="https://www.youtube.com/shorts/alpha123",
            display_order=10,
            organization=org,
        )
        records = list_published_social_embeds()
    finally:
        _reset_org_context()

    org_cache_key = f"{SOCIAL_EMBEDS_CACHE_KEY}:org:{org.id}"
    cached_records = [asdict(record) for record in records]
    cached_records[0]["resolution_error"] = "sentinel-stored-error"
    cache.set(
        org_cache_key,
        _cache_entry(cached_records, generation="generation-stale"),
        timeout=None,
    )

    _activate_org_context(org.id)
    try:
        cached_hit = list_published_social_embeds()
    finally:
        _reset_org_context()

    assert cached_hit[0].resolution_error == "Embed metadata could not be resolved."
    assert cached_hit[0].resolution_error != "sentinel-stored-error"


@django_db
def test_build_social_link_tree_payload_freezes_enabled_and_empty_semantics(
    org,
) -> None:
    """Managed link-tree payloads should expose deterministic empty and enabled states."""
    empty_payload = build_social_link_tree_payload()

    assert empty_payload == {
        "module": "social",
        "surface": "link_tree",
        "status": SOCIAL_STATUS_EMPTY,
        "enabled": True,
        "public_path": SOCIAL_LINK_TREE_PATH,
        "integration_base_path": SOCIAL_INTEGRATION_BASE_PATH,
        "integration_embeds_path": SOCIAL_INTEGRATION_EMBEDS_PATH,
        "provider_allowlist": list(DEFAULT_SOCIAL_PROVIDER_ALLOWLIST),
        "embed_provider_allowlist": list(DEFAULT_SOCIAL_EMBED_PROVIDER_ALLOWLIST),
        "layout_variant": "list",
        "links_per_page": 24,
        "total_links": 0,
        "links": [],
        "error": None,
    }
    assert social_payload_status_code(empty_payload["status"]) == 200

    _activate_org_context(org.id)
    try:
        SocialLink.objects.create(
            title="QuickScale on YouTube",
            provider_name="youtube",
            url="https://youtu.be/abc123?si=share",
            description="Launch clips and demos.",
            display_order=10,
            organization=org,
        )
        SocialLink.objects.create(
            title="QuickScale on LinkedIn",
            provider_name="",
            url="https://www.linkedin.com/company/quickscale/?utm_source=share",
            description="Company updates.",
            display_order=20,
            organization=org,
        )

        enabled_payload = build_social_link_tree_payload()
        links = cast(list[dict[str, object]], enabled_payload["links"])

        assert enabled_payload["status"] == SOCIAL_STATUS_ENABLED
        assert enabled_payload["enabled"] is True
        assert enabled_payload["total_links"] == 2
        assert enabled_payload["links"] == [
            {
                "id": links[0]["id"],
                "title": "QuickScale on YouTube",
                "description": "Launch clips and demos.",
                "provider_name": "youtube",
                "provider_display_name": "YouTube",
                "url": "https://www.youtube.com/watch?v=abc123",
                "source_url": "https://youtu.be/abc123?si=share",
                "display_order": 10,
            },
            {
                "id": links[1]["id"],
                "title": "QuickScale on LinkedIn",
                "description": "Company updates.",
                "provider_name": "linkedin",
                "provider_display_name": "LinkedIn",
                "url": "https://www.linkedin.com/company/quickscale",
                "source_url": "https://www.linkedin.com/company/quickscale/?utm_source=share",
                "display_order": 20,
            },
        ]
        assert social_payload_status_code(enabled_payload["status"]) == 200
    finally:
        _reset_org_context()


def test_contract_helpers_normalize_urls_and_raise_specific_errors() -> None:
    """Contract helpers should keep normalization and validation edge cases stable."""
    assert normalize_social_provider_allowlist(None) == []
    assert normalize_social_provider_allowlist(" youtube , twitter ") == [
        "youtube",
        "x",
    ]
    assert normalize_social_provider_allowlist(123) == ["123"]
    assert social_payload_status_code("unexpected") == 503
    assert normalize_social_url("//youtu.be/abc123?si=share") == (
        "https://www.youtube.com/watch?v=abc123"
    )
    assert (
        normalize_social_url(
            "youtube.com/watch?v=abc123&list=PL123&utm_source=share&ref=campaign"
        )
        == "https://www.youtube.com/watch?v=abc123&list=PL123"
    )
    assert normalize_social_url("x.com/quickscale///") == "https://x.com/quickscale"

    youtube_embed = resolve_social_embed_metadata(
        "https://www.youtube.com/watch?v=abc123&list=PL123&utm_source=share",
        provider="youtube",
    )
    assert youtube_embed.embed_url == (
        "https://www.youtube.com/embed/abc123?rel=0&list=PL123"
    )

    with pytest.raises(ValueError, match="Social URLs cannot be blank"):
        normalize_social_url("   ")
    with pytest.raises(ValueError, match="Social URLs must use http or https"):
        normalize_social_url("ftp://www.linkedin.com/company/quickscale")
    with pytest.raises(ValueError, match="Unsupported social provider"):
        resolve_social_target(
            "https://www.youtube.com/watch?v=abc123",
            provider="mastodon",
        )
    with pytest.raises(ValueError, match="does not match the declared provider"):
        resolve_social_target(
            "https://www.youtube.com/watch?v=abc123",
            provider="linkedin",
        )
    with pytest.raises(
        ValueError,
        match="Embeds support only TikTok and YouTube.",
    ):
        resolve_social_embed_metadata("https://www.linkedin.com/company/quickscale")
    with pytest.raises(
        ValueError,
        match="derive a canonical YouTube video id",
    ):
        resolve_social_embed_metadata("https://www.youtube.com/watch?list=PL123")


# Invalid option values are refused by the generic startup check (rule 3)
# before a request runs; that behavior is covered by core check tests and by
# test_apps.py's parametrized startup-refusal tests.


@django_db
def test_social_models_enforce_guardrails_and_invalidate_cache(
    org,
    django_capture_on_commit_callbacks,
) -> None:
    """Social models should validate runtime guardrails and clear their cache keys."""
    _activate_org_context(org.id)
    try:
        cache.set(
            SOCIAL_LINKS_CACHE_KEY,
            _cache_entry([{"id": "stale"}]),
            timeout=None,
        )
        with django_capture_on_commit_callbacks(execute=True):
            link = SocialLink.objects.create(
                title="QuickScale on YouTube",
                provider_name="youtube",
                url="https://youtu.be/abc123?si=share",
                display_order=10,
                organization=org,
            )

        assert cache.get(SOCIAL_LINKS_CACHE_KEY) is None

        cache.set(
            SOCIAL_LINKS_CACHE_KEY,
            _cache_entry([{"id": "stale"}]),
            timeout=None,
        )
        with django_capture_on_commit_callbacks(execute=True):
            link.delete()

        assert cache.get(SOCIAL_LINKS_CACHE_KEY) is None
    finally:
        _reset_org_context()

    with override_settings(QS_SOCIAL_PROVIDER_ALLOWLIST=["youtube"]):
        invalid_link = SocialLink(
            title="QuickScale on LinkedIn",
            provider_name="",
            url="https://www.linkedin.com/company/quickscale/",
            display_order=10,
            organization=org,
        )
        with pytest.raises(ValidationError) as exc_info:
            invalid_link.full_clean()

    assert exc_info.value.message_dict["provider_name"] == [
        "This provider is not allowlisted by QS_SOCIAL_PROVIDER_ALLOWLIST."
    ]

    with override_settings(QS_SOCIAL_PROVIDER_ALLOWLIST=["linkedin", "youtube"]):
        invalid_embed = SocialEmbed(
            title="QuickScale on LinkedIn",
            provider_name="",
            url="https://www.linkedin.com/company/quickscale/",
            display_order=10,
            organization=org,
        )
        with pytest.raises(ValidationError) as exc_info:
            invalid_embed.full_clean()

    assert exc_info.value.message_dict["provider_name"] == [
        "Embeds support only TikTok and YouTube."
    ]


def test_invalidate_social_cache_is_not_exported_as_public_bulk_api() -> None:
    """The bare-key cache helper should not be advertised as tenant-aware API."""
    assert hasattr(social_services, "invalidate_social_cache")
    assert "invalidate_social_cache" not in social_services.__all__


@pytest.mark.django_db(transaction=True)
def test_rolled_back_save_keeps_the_cache_entry(org) -> None:
    """Rule 21: a rolled-back write does not purge the cache; a commit does."""
    from django.db import transaction

    _activate_org_context(org.id)
    try:
        seeded = _cache_entry([{"id": "fresh"}])
        cache.set(SOCIAL_LINKS_CACHE_KEY, seeded, timeout=None)

        class _Rollback(Exception):
            pass

        with pytest.raises(_Rollback):
            with transaction.atomic():
                SocialLink.objects.create(
                    title="Rolled Back Link",
                    provider_name="youtube",
                    url="https://youtu.be/abc123?si=share",
                    display_order=10,
                    organization=org,
                )
                raise _Rollback

        assert cache.get(SOCIAL_LINKS_CACHE_KEY) == seeded, (
            "a rolled-back save must not purge the cache"
        )

        # Positive control: the same write without a rollback purges.
        SocialLink.objects.create(
            title="Committed Link",
            provider_name="youtube",
            url="https://youtu.be/abc123?si=share",
            display_order=20,
            organization=org,
        )
        assert cache.get(SOCIAL_LINKS_CACHE_KEY) is None
    finally:
        _reset_org_context()


def test_build_social_link_tree_payload_freezes_disabled_semantics() -> None:
    """Managed link-tree payloads should distinguish disabled surfaces from errors."""
    with override_settings(
        QS_SOCIAL_LINK_TREE_ENABLED=False,
        QS_SOCIAL_EMBEDS_ENABLED=True,
    ):
        disabled_payload = build_social_link_tree_payload()

    assert disabled_payload == {
        "module": "social",
        "surface": "link_tree",
        "status": SOCIAL_STATUS_DISABLED,
        "enabled": False,
        "public_path": SOCIAL_LINK_TREE_PATH,
        "integration_base_path": SOCIAL_INTEGRATION_BASE_PATH,
        "integration_embeds_path": SOCIAL_INTEGRATION_EMBEDS_PATH,
        "provider_allowlist": list(DEFAULT_SOCIAL_PROVIDER_ALLOWLIST),
        "embed_provider_allowlist": list(DEFAULT_SOCIAL_EMBED_PROVIDER_ALLOWLIST),
        "layout_variant": "list",
        "links_per_page": 24,
        "total_links": 0,
        "links": [],
        "error": None,
    }
    assert social_payload_status_code(disabled_payload["status"]) == 200

    # Invalid option combinations (both public surfaces off; embeds with no
    # embed-capable provider) are refused by the generic startup check
    # (rule 3), so the payload builder never sees them at runtime; the
    # startup refusal is covered by test_apps.py.


@django_db
def test_build_social_embeds_payload_freezes_enabled_and_disabled_semantics(
    org,
) -> None:
    """Managed embed payloads should expose deterministic state and filtered items."""
    empty_payload = build_social_embeds_payload()

    assert empty_payload == {
        "module": "social",
        "surface": "embeds",
        "status": SOCIAL_STATUS_EMPTY,
        "enabled": True,
        "public_path": SOCIAL_EMBEDS_PATH,
        "integration_base_path": SOCIAL_INTEGRATION_BASE_PATH,
        "integration_embeds_path": SOCIAL_INTEGRATION_EMBEDS_PATH,
        "provider_allowlist": list(DEFAULT_SOCIAL_PROVIDER_ALLOWLIST),
        "embed_provider_allowlist": list(DEFAULT_SOCIAL_EMBED_PROVIDER_ALLOWLIST),
        "cache_ttl_seconds": 300,
        "embeds_per_page": 12,
        "total_embeds": 0,
        "embeds": [],
        "error": None,
    }

    _activate_org_context(org.id)
    try:
        SocialEmbed.objects.create(
            title="QuickScale on YouTube",
            provider_name="",
            url="https://www.youtube.com/shorts/alpha123",
            description="Launch announcement clip.",
            display_order=20,
            organization=org,
        )
        SocialEmbed.objects.create(
            title="QuickScale on TikTok",
            provider_name="",
            url="https://vm.tiktok.com/ZM1234567/",
            description="Short product teaser.",
            display_order=10,
            organization=org,
        )

        with override_settings(
            QS_SOCIAL_PROVIDER_ALLOWLIST=["youtube"],
            QS_SOCIAL_EMBEDS_PER_PAGE=1,
            QS_SOCIAL_CACHE_TTL_SECONDS=600,
        ):
            enabled_payload = build_social_embeds_payload()
        embeds = cast(list[dict[str, object]], enabled_payload["embeds"])

        assert enabled_payload["module"] == "social"
        assert enabled_payload["surface"] == "embeds"
        assert enabled_payload["status"] == SOCIAL_STATUS_ENABLED
        assert enabled_payload["enabled"] is True
        assert enabled_payload["public_path"] == SOCIAL_EMBEDS_PATH
        assert enabled_payload["integration_base_path"] == SOCIAL_INTEGRATION_BASE_PATH
        assert (
            enabled_payload["integration_embeds_path"] == SOCIAL_INTEGRATION_EMBEDS_PATH
        )
        assert enabled_payload["provider_allowlist"] == ["youtube"]
        assert enabled_payload["embed_provider_allowlist"] == ["youtube"]
        assert enabled_payload["cache_ttl_seconds"] == 600
        assert enabled_payload["embeds_per_page"] == 1
        assert enabled_payload["total_embeds"] == 1
        assert enabled_payload["error"] is None
        assert enabled_payload["embeds"] == [
            {
                "id": embeds[0]["id"],
                "title": "QuickScale on YouTube",
                "description": "Launch announcement clip.",
                "provider_name": "youtube",
                "provider_display_name": "YouTube",
                "url": "https://www.youtube.com/shorts/alpha123",
                "source_url": "https://www.youtube.com/shorts/alpha123",
                "display_order": 20,
                "resolution_status": SocialEmbedResolution.RESOLVED,
                "resolution_error": None,
                "embed_url": "https://www.youtube.com/embed/alpha123?rel=0",
                "thumbnail_url": "https://i.ytimg.com/vi/alpha123/hqdefault.jpg",
                "embed_width": 560,
                "embed_height": 315,
                "thumbnail_width": 480,
                "thumbnail_height": 360,
                "last_resolution_attempt_at": embeds[0]["last_resolution_attempt_at"],
                "last_resolved_at": embeds[0]["last_resolved_at"],
            }
        ]
        assert embeds[0]["last_resolution_attempt_at"] is not None
        assert embeds[0]["last_resolved_at"] == embeds[0]["last_resolution_attempt_at"]
        assert social_payload_status_code(enabled_payload["status"]) == 200

        with override_settings(QS_SOCIAL_EMBEDS_ENABLED=False):
            disabled_payload = build_social_embeds_payload()

        assert disabled_payload["status"] == SOCIAL_STATUS_DISABLED
        assert disabled_payload["enabled"] is False
        assert disabled_payload["embeds"] == []
        assert disabled_payload["total_embeds"] == 0
        assert disabled_payload["error"] is None

        # An embeds-enabled surface with no embed-capable provider is refused
        # by the generic startup check (rule 3), so the payload builder never
        # sees it at runtime; test_apps.py covers the startup refusal.
    finally:
        _reset_org_context()


@django_db
def test_build_social_embeds_payload_uses_empty_state_for_missing_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing embed tables should degrade to the existing empty public payload."""

    def raise_missing_table(*args: object, **kwargs: object) -> object:
        raise ProgrammingError("no such table: quickscale_social_socialembed")

    cache.delete(SOCIAL_EMBEDS_CACHE_KEY)
    monkeypatch.setattr(SocialEmbed.objects, "filter", raise_missing_table)

    payload = build_social_embeds_payload()

    assert payload["status"] == SOCIAL_STATUS_EMPTY
    assert payload["enabled"] is True
    assert payload["embeds"] == []
    assert payload["total_embeds"] == 0
    assert payload["error"] is None
    assert cache.get(SOCIAL_EMBEDS_CACHE_KEY) is None


@contextmanager
def _missing_social_table(
    model: type[SocialLink] | type[SocialEmbed],
) -> Iterator[None]:
    """Hide a Social table so its reads raise a real missing-relation error.

    The rename commits before the caller enters ``org_scope`` and is restored
    in ``finally`` whatever the caller observes, mirroring a database where
    the module table was never migrated.
    """
    from django.db import connection

    table_name = model._meta.db_table
    hidden_name = f"{table_name}__hidden"
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(
            f"ALTER TABLE {quote(table_name)} RENAME TO {quote(hidden_name)}"
        )
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                f"ALTER TABLE {quote(hidden_name)} RENAME TO {quote(table_name)}"
            )


@pytest.mark.django_db(transaction=True)
def test_missing_social_link_table_inside_org_scope_returns_empty_and_stays_usable(
    org,
) -> None:
    """A genuinely missing link relation degrades inside org_scope, leaving it usable."""
    from quickscale_modules_orgs.current_org import org_scope
    from quickscale_modules_orgs.models import Organization

    cache.delete(SOCIAL_LINKS_CACHE_KEY)
    cache.delete(_org_cache_key(SOCIAL_LINKS_CACHE_KEY, org.id))
    with _missing_social_table(SocialLink), org_scope(org):
        payload = build_social_link_tree_payload()

        assert payload["status"] == SOCIAL_STATUS_EMPTY
        assert payload["enabled"] is True
        assert payload["links"] == []
        assert payload["error"] is None
        assert Organization.objects.filter(pk=org.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_missing_social_embed_table_inside_org_scope_returns_empty_and_stays_usable(
    org,
) -> None:
    """A genuinely missing embed relation degrades inside org_scope, leaving it usable."""
    from quickscale_modules_orgs.current_org import org_scope
    from quickscale_modules_orgs.models import Organization

    cache.delete(SOCIAL_EMBEDS_CACHE_KEY)
    cache.delete(_org_cache_key(SOCIAL_EMBEDS_CACHE_KEY, org.id))
    with _missing_social_table(SocialEmbed), org_scope(org):
        payload = build_social_embeds_payload()

        assert payload["status"] == SOCIAL_STATUS_EMPTY
        assert payload["enabled"] is True
        assert payload["embeds"] == []
        assert payload["error"] is None
        assert Organization.objects.filter(pk=org.pk).exists()


def test_build_social_payloads_report_missing_configuration_explicitly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rule 3: an error payload has no code-side copy of a manifest default."""

    def raise_configuration_error() -> object:
        raise social_services.SocialConfigurationError(
            "QS_SOCIAL_LAYOUT_VARIANT is not a valid configuration."
        )

    monkeypatch.setattr(
        social_services,
        "get_social_runtime_settings",
        raise_configuration_error,
    )

    with override_settings(QS_SOCIAL_PROVIDER_ALLOWLIST=["youtube"]):
        link_payload = build_social_link_tree_payload()

        assert link_payload["status"] == SOCIAL_STATUS_ERROR
        assert link_payload["enabled"] is False
        assert (
            link_payload["error"]
            == "QS_SOCIAL_LAYOUT_VARIANT is not a valid configuration."
        )
        assert link_payload["provider_allowlist"] is None
        assert link_payload["embed_provider_allowlist"] is None
        assert link_payload["layout_variant"] is None
        assert link_payload["links_per_page"] is None

        embed_payload = build_social_embeds_payload()

        assert embed_payload["status"] == SOCIAL_STATUS_ERROR
        assert embed_payload["enabled"] is False
        assert (
            embed_payload["error"]
            == "QS_SOCIAL_LAYOUT_VARIANT is not a valid configuration."
        )
        assert embed_payload["provider_allowlist"] is None
        assert embed_payload["embed_provider_allowlist"] is None
        assert embed_payload["cache_ttl_seconds"] is None
        assert embed_payload["embeds_per_page"] is None


# ---------------------------------------------------------------------------
# T1.9 — contextvar-based tenant-scoped service queries
# ---------------------------------------------------------------------------


@django_db
def test_list_published_social_links_scoped_to_org() -> None:
    """Org-scoped link queries should return only that org's published links."""
    from quickscale_modules_orgs.current_org import set_current_org_id
    from quickscale_modules_orgs.models import Organization

    org_a = Organization.objects.create(name="Org A", slug="org-a")
    org_b = Organization.objects.create(name="Org B", slug="org-b")

    try:
        set_current_org_id(org_a.id)
        SocialLink.objects.create(
            title="Org A Link",
            provider_name="",
            url="https://www.linkedin.com/company/org-a/",
            display_order=10,
            is_published=True,
            organization=org_a,
        )

        set_current_org_id(org_b.id)
        SocialLink.objects.create(
            title="Org B Link",
            provider_name="",
            url="https://www.linkedin.com/company/org-b/",
            display_order=20,
            is_published=True,
            organization=org_b,
        )

        set_current_org_id(org_a.id)
        org_a_links = list_published_social_links()
        assert [r.title for r in org_a_links] == ["Org A Link"]

        set_current_org_id(org_b.id)
        org_b_links = list_published_social_links()
        assert [r.title for r in org_b_links] == ["Org B Link"]

        set_current_org_id(None)
        no_context_links = list_published_social_links()
        assert no_context_links == ()
    finally:
        set_current_org_id(None)


@django_db
def test_social_link_cache_is_partitioned_by_org() -> None:
    """Cross-org cache partition test: org A and org B must not share cache entries.

    Regression for CR-T1-9-001: global cache keys previously let one org's
    payload poison reads for another org.  Org-aware keys partition the cache
    so that a query from org A does not affect the cached result for org B.
    """
    from quickscale_modules_orgs.current_org import set_current_org_id
    from quickscale_modules_orgs.models import Organization

    org_a = Organization.objects.create(name="Org A", slug="org-a")
    org_b = Organization.objects.create(name="Org B", slug="org-b")

    try:
        set_current_org_id(org_a.id)
        SocialLink.objects.create(
            title="Org A Link",
            provider_name="",
            url="https://www.linkedin.com/company/org-a/",
            display_order=10,
            is_published=True,
            organization=org_a,
        )

        set_current_org_id(org_b.id)
        SocialLink.objects.create(
            title="Org B Link",
            provider_name="",
            url="https://www.linkedin.com/company/org-b/",
            display_order=20,
            is_published=True,
            organization=org_b,
        )

        # Query from Org A — populates org A's cache partition.
        set_current_org_id(org_a.id)
        org_a_links = list_published_social_links()

        # Query from Org B  —  MUST NOT read org A's cache entry.
        # No cache.clear() between calls — this is the regression check.
        set_current_org_id(org_b.id)
        org_b_links = list_published_social_links()

        assert [r.title for r in org_a_links] == ["Org A Link"]
        assert [r.title for r in org_b_links] == ["Org B Link"]
    finally:
        set_current_org_id(None)


@django_db
def test_social_cache_invalidates_old_org_partition_on_reassignment(
    django_capture_on_commit_callbacks,
    superuser,
) -> None:
    """When a social item moves from org A to org B, org A's stale cache is cleared.

    Regression for CR-T1-9-001: _keys_to_clear() only cleared the current
    (new) org's partition.  The old org's cached entry for the moved item
    would continue to be served until TTL expiry.

    RLS semantics and ``operator_access``
    -------------------------------------
    Under ``NOBYPASSRLS`` the FOR ALL policy requires BOTH
    ``current_org_id = old organization_id`` (USING) AND
    ``current_org_id = new organization_id`` (WITH CHECK).  A single
    UPDATE that changes ``organization_id`` is therefore blocked —
    no single ``current_org_id`` value can equal both the old and new
    organisation simultaneously.

    ``operator_access(user=..., reason=...)`` extends only the
    ``FOR SELECT`` sub-policy — it grants cross-tenant **read**
    visibility, not write visibility.  It does NOT bypass the FOR ALL
    policy's USING or WITH CHECK clauses and cannot unblock a
    cross-org UPDATE.

    The test therefore performs the reassignment as two RLS-compatible
    operations:
      1. **Delete** from Org A context — USING matches, triggers
         ``BaseSocialItem.delete()`` cache invalidation for the old
         partition.
      2. **Create** in Org B context — WITH CHECK passes, ``save()``
         populates the new partition.

    It then uses ``operator_access()`` to demonstrate cross-org **read**
    capability via ``all_objects``: from Org A's context, where the
    default ``TenantManager`` would normally restrict the query,
    ``operator_access`` combined with the super-scope manager allows a
    cross-tenant read that confirms the link resides in Org B.
    """
    from quickscale_modules_orgs.current_org import (
        operator_access,
        set_current_org_id,
    )
    from quickscale_modules_orgs.models import Organization

    org_a = Organization.objects.create(name="Org A", slug="org-a")
    org_b = Organization.objects.create(name="Org B", slug="org-b")

    try:
        set_current_org_id(org_a.id)

        # Create a link owned by Org A.
        with django_capture_on_commit_callbacks(execute=True):
            link = SocialLink.objects.create(
                title="Shared Link",
                provider_name="",
                url="https://www.linkedin.com/company/quickscale/",
                display_order=10,
                is_published=True,
                organization=org_a,
            )

        # Query from Org A — populates org A's cache partition.
        org_a_links_before = list_published_social_links()
        assert [r.title for r in org_a_links_before] == ["Shared Link"]

        # ---- Move the link to Org B (RLS-compatible pattern) --------------
        #
        # RLS blocks cross-org UPDATE.  Instead, delete from old and create
        # in new — both operations pass their respective RLS checks, and
        # each triggers cache invalidation for its org partition.

        # Step 1: Delete from Org A's context.  FOR ALL USING matches
        # (current_org_id = org_a), cache is cleared for the old partition.
        set_current_org_id(org_a.id)
        with django_capture_on_commit_callbacks(execute=True):
            link.delete()

        # Step 2: Create the link under Org B's context.  INSERT passes
        # WITH CHECK (current_org_id = org_b), and save() populates the
        # new org's cache partition.
        set_current_org_id(org_b.id)
        with django_capture_on_commit_callbacks(execute=True):
            SocialLink.objects.create(
                title="Shared Link",
                provider_name="",
                url="https://www.linkedin.com/company/quickscale/",
                display_order=10,
                is_published=True,
                organization=org_b,
            )

        # ---- Cross-org read verification via operator_access ---------------
        # operator_access enables cross-tenant SELECT by extending the
        # FOR SELECT sub-policy.  From Org B's context, the default manager
        # already finds the link (current_org_id = org_b matches).
        org_b_links = list_published_social_links()
        assert [r.title for r in org_b_links] == ["Shared Link"]

        # From Org A's context the default TenantManager filters to org_a.
        # Without operator_access, all_objects would be blocked by RLS
        # FOR ALL USING (current_org_id = org_a ≠ org_b).
        # With operator_access, the _select sub-policy allows the read.
        set_current_org_id(org_a.id)
        with operator_access(
            user=superuser, reason="cross-org read — verify link in Org B"
        ):
            confirmed = list(
                SocialLink.all_objects.filter(
                    title="Shared Link", organization=org_b
                ).values_list("pk", flat=True)
            )
        assert len(confirmed) == 1, (
            "operator_access must enable cross-org read: Org A context "
            "should see the link in Org B via all_objects."
        )

        # Finally, the default-scoped query from Org A returns nothing
        # (cache was invalidated by delete(); no row in org_a).
        org_a_links_after = list_published_social_links()
        assert org_a_links_after == (), (
            "Org A must not see the link after it was reassigned to Org B."
        )
    finally:
        set_current_org_id(None)


@django_db
def test_list_published_social_embeds_scoped_to_org() -> None:
    """Org-scoped embed queries should return only that org's published embeds."""
    from quickscale_modules_orgs.current_org import set_current_org_id
    from quickscale_modules_orgs.models import Organization

    org_a = Organization.objects.create(name="Org A", slug="org-a")
    org_b = Organization.objects.create(name="Org B", slug="org-b")

    try:
        set_current_org_id(org_a.id)
        SocialEmbed.objects.create(
            title="Org A Embed",
            provider_name="",
            url="https://www.youtube.com/shorts/aaa111",
            display_order=10,
            is_published=True,
            organization=org_a,
        )

        set_current_org_id(org_b.id)
        SocialEmbed.objects.create(
            title="Org B Embed",
            provider_name="",
            url="https://www.youtube.com/shorts/bbb222",
            display_order=20,
            is_published=True,
            organization=org_b,
        )

        set_current_org_id(org_a.id)
        org_a_embeds = list_published_social_embeds()
        assert [r.title for r in org_a_embeds] == ["Org A Embed"]

        set_current_org_id(org_b.id)
        org_b_embeds = list_published_social_embeds()
        assert [r.title for r in org_b_embeds] == ["Org B Embed"]

        set_current_org_id(None)
        no_context_embeds = list_published_social_embeds()
        assert no_context_embeds == ()
    finally:
        set_current_org_id(None)


@django_db
def test_build_social_link_tree_payload_scoped_to_org() -> None:
    """Org-scoped build payload should return only that org's links."""
    from quickscale_modules_orgs.current_org import set_current_org_id
    from quickscale_modules_orgs.models import Organization

    org_a = Organization.objects.create(name="Org A", slug="org-a")
    org_b = Organization.objects.create(name="Org B", slug="org-b")

    try:
        set_current_org_id(org_a.id)
        SocialLink.objects.create(
            title="Org A Link",
            provider_name="",
            url="https://www.linkedin.com/company/org-a/",
            display_order=10,
            is_published=True,
            organization=org_a,
        )

        set_current_org_id(org_b.id)
        SocialLink.objects.create(
            title="Org B Link",
            provider_name="",
            url="https://www.linkedin.com/company/org-b/",
            display_order=20,
            is_published=True,
            organization=org_b,
        )

        # Scope to Org A — only Org A's links should appear in the payload.
        set_current_org_id(org_a.id)
        payload_a = build_social_link_tree_payload()
        assert payload_a["status"] == SOCIAL_STATUS_ENABLED
        assert payload_a["total_links"] == 1
        assert payload_a["links"][0]["title"] == "Org A Link"

        # Scope to Org B — only Org B's links should appear.
        set_current_org_id(org_b.id)
        payload_b = build_social_link_tree_payload()
        assert payload_b["status"] == SOCIAL_STATUS_ENABLED
        assert payload_b["total_links"] == 1
        assert payload_b["links"][0]["title"] == "Org B Link"
    finally:
        set_current_org_id(None)


@django_db
def test_build_social_embeds_payload_scoped_to_org() -> None:
    """Org-scoped build payload should return only that org's embeds."""
    from quickscale_modules_orgs.current_org import set_current_org_id
    from quickscale_modules_orgs.models import Organization

    org_a = Organization.objects.create(name="Org A", slug="org-a")
    org_b = Organization.objects.create(name="Org B", slug="org-b")

    try:
        set_current_org_id(org_a.id)
        SocialEmbed.objects.create(
            title="Org A Embed",
            provider_name="",
            url="https://www.youtube.com/shorts/aaa111",
            display_order=10,
            is_published=True,
            organization=org_a,
        )

        set_current_org_id(org_b.id)
        SocialEmbed.objects.create(
            title="Org B Embed",
            provider_name="",
            url="https://www.youtube.com/shorts/bbb222",
            display_order=20,
            is_published=True,
            organization=org_b,
        )

        # Scope to Org A — only Org A's embeds should appear in the payload.
        set_current_org_id(org_a.id)
        payload_a = build_social_embeds_payload()
        assert payload_a["status"] == SOCIAL_STATUS_ENABLED
        assert payload_a["total_embeds"] == 1
        assert payload_a["embeds"][0]["title"] == "Org A Embed"

        # Scope to Org B — only Org B's embeds should appear.
        set_current_org_id(org_b.id)
        payload_b = build_social_embeds_payload()
        assert payload_b["status"] == SOCIAL_STATUS_ENABLED
        assert payload_b["total_embeds"] == 1
        assert payload_b["embeds"][0]["title"] == "Org B Embed"
    finally:
        set_current_org_id(None)


def test_service_surface_re_exports_the_module_exceptions() -> None:
    """``services.py`` re-exports the module's own exception surface."""
    import quickscale_modules_social.services as services_module

    assert "SocialError" in services_module.__all__
    assert "SocialConfigurationError" in services_module.__all__
    assert issubclass(
        services_module.SocialConfigurationError, services_module.SocialError
    )


def test_is_enabled_reads_the_module_enabled_setting() -> None:
    """Rule 1: ``is_enabled()`` reports ``QS_SOCIAL_ENABLED`` both ways."""
    with override_settings(QS_SOCIAL_ENABLED=True):
        assert social_services.is_enabled() is True
    with override_settings(QS_SOCIAL_ENABLED=False):
        assert social_services.is_enabled() is False


# ---------------------------------------------------------------------------
# Cache envelope, TTL, invalidation and concurrency controls
# ---------------------------------------------------------------------------


def _wait_for_advisory_waiters(
    lock_key: int,
    expected: int,
    *,
    timeout: float = 30.0,
) -> bool:
    from django.db import connection

    unsigned = lock_key & ((1 << 64) - 1)
    classid = unsigned >> 32
    objid = unsigned & 0xFFFF_FFFF
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
                "AND NOT granted AND classid = %s AND objid = %s",
                [classid, objid],
            )
            (waiting,) = cursor.fetchone()
        if waiting >= expected:
            return True
        time.sleep(0.02)
    return False


def _start_social_thread(
    name: str,
    org_id: object,
    target: Callable[[], object],
    outcomes: dict[str, object],
) -> threading.Thread:
    from django.db import connections

    def run() -> None:
        _activate_org_context(org_id)
        try:
            outcomes[name] = target()
        except BaseException as exc:
            outcomes[name] = exc
        finally:
            _reset_org_context()
            connections.close_all()

    thread = threading.Thread(target=run, name=name, daemon=True)
    thread.start()
    return thread


def _record_query_threads(
    monkeypatch: pytest.MonkeyPatch,
    model: type[SocialLink] | type[SocialEmbed],
) -> list[str]:
    original_filter = model.objects.filter
    names: list[str] = []
    lock = threading.Lock()

    def spy_filter(*args: object, **kwargs: object) -> object:
        with lock:
            names.append(threading.current_thread().name)
        return original_filter(*args, **kwargs)

    monkeypatch.setattr(model.objects, "filter", spy_filter)
    return names


@contextmanager
def _temporary_database_cache(
    table_name: str,
    *,
    max_entries: int = 300,
    cull_frequency: int = 2,
):
    from django.db import connection
    from django.test import override_settings

    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DROP TABLE IF EXISTS {quote(table_name)}")
        cursor.execute(
            f"CREATE TABLE {quote(table_name)} ("
            '"cache_key" varchar(255) NOT NULL PRIMARY KEY, '
            '"value" text NOT NULL, '
            '"expires" timestamp with time zone NOT NULL)'
        )
    try:
        with override_settings(
            CACHES={
                "default": {
                    "BACKEND": "django.core.cache.backends.db.DatabaseCache",
                    "LOCATION": table_name,
                    "OPTIONS": {
                        "MAX_ENTRIES": max_entries,
                        "CULL_FREQUENCY": cull_frequency,
                    },
                }
            }
        ):
            yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute(f"DROP TABLE IF EXISTS {quote(table_name)}")


def _cache_table_count(table_name: str) -> int:
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute(f"SELECT COUNT(*) FROM {connection.ops.quote_name(table_name)}")
        (count,) = cursor.fetchone()
    return int(count)


@django_db
def test_list_published_social_links_refreshes_expired_entry_under_overridden_ttl(
    org,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Read expiry comes from issued_at against the configured runtime TTL."""
    _activate_org_context(org.id)
    try:
        SocialLink.objects.create(
            title="TTL Link",
            provider_name="",
            url="https://www.linkedin.com/company/ttl-link/",
            display_order=10,
            organization=org,
        )
        clock = [1000.0]
        monkeypatch.setattr(social_cache, "_now", lambda: clock[0])
        cache_key = _org_cache_key(SOCIAL_LINKS_CACHE_KEY, org.id)
        original_filter = SocialLink.objects.filter
        calls: list[object] = []

        def counting_filter(*args: object, **kwargs: object) -> object:
            calls.append(args)
            return original_filter(*args, **kwargs)

        monkeypatch.setattr(SocialLink.objects, "filter", counting_filter)
        with override_settings(QS_SOCIAL_CACHE_TTL_SECONDS=30):
            first_records = list_published_social_links()
            first_envelope = cast(dict[str, object], cache.get(cache_key))
            assert len(calls) == 1
            calls.clear()
            clock[0] = 1029.0
            assert [record.title for record in list_published_social_links()] == [
                "TTL Link"
            ]
            assert calls == []
            clock[0] = 1030.0
            assert [record.title for record in list_published_social_links()] == [
                "TTL Link"
            ]
            assert len(calls) == 1
            second_envelope = cast(dict[str, object], cache.get(cache_key))
        assert [record.title for record in first_records] == ["TTL Link"]
        assert second_envelope["generation"] != first_envelope["generation"]
        assert second_envelope["issued_at"] == 1030.0
    finally:
        _reset_org_context()


@django_db
def test_invalidate_social_cache_clears_only_bare_partitions() -> None:
    """The compatibility helper clears bare keys and leaves org partitions."""
    org_key = _org_cache_key(
        SOCIAL_LINKS_CACHE_KEY, "00000000-0000-0000-0000-000000000042"
    )
    for key in (SOCIAL_LINKS_CACHE_KEY, SOCIAL_EMBEDS_CACHE_KEY, org_key):
        cache.set(key, _cache_entry([]), timeout=None)

    social_services.invalidate_social_cache()

    assert cache.get(SOCIAL_LINKS_CACHE_KEY) is None
    assert cache.get(SOCIAL_EMBEDS_CACHE_KEY) is None
    assert cache.get(org_key) is not None


@django_db
def test_invalidate_organization_cache_clears_bare_and_target_org_partitions() -> None:
    """Social's purge hook clears its own four partitions for one organization."""
    org_a = "00000000-0000-0000-0000-000000000042"
    org_b = "00000000-0000-0000-0000-000000000043"
    target_keys = (
        SOCIAL_LINKS_CACHE_KEY,
        _org_cache_key(SOCIAL_LINKS_CACHE_KEY, org_a),
        SOCIAL_EMBEDS_CACHE_KEY,
        _org_cache_key(SOCIAL_EMBEDS_CACHE_KEY, org_a),
    )
    other_keys = (
        _org_cache_key(SOCIAL_LINKS_CACHE_KEY, org_b),
        _org_cache_key(SOCIAL_EMBEDS_CACHE_KEY, org_b),
    )
    for key in (*target_keys, *other_keys):
        cache.set(key, _cache_entry([]), timeout=None)

    social_services.invalidate_organization_cache(org_a)

    for key in target_keys:
        assert cache.get(key) is None
    for key in other_keys:
        assert cache.get(key) is not None


def _stale_fill_race(
    monkeypatch: pytest.MonkeyPatch,
    org: object,
    *,
    seed_legacy: bool,
) -> tuple[
    list[tuple[str, str]],
    list[tuple[str, object]],
    dict[str, object],
    str,
]:
    from django.core.cache import caches
    from django.db import connections, transaction

    partition_key = f"{SOCIAL_LINKS_CACHE_KEY}:org:{org.id}"  # type: ignore[attr-defined]
    link = SocialLink.objects.create(
        title="Race Link",
        provider_name="",
        url="https://www.linkedin.com/company/race-link/",
        display_order=10,
        organization=org,  # type: ignore[arg-type]
    )
    if seed_legacy:
        cache.set(partition_key, [{"legacy": True}], timeout=300)

    events: list[tuple[str, str]] = []
    set_calls: list[tuple[str, object]] = []
    event_lock = threading.Lock()
    old_store_paused = threading.Event()
    release_old_store = threading.Event()
    outcomes: dict[str, object] = {}
    backend = caches["default"]

    original_write = social_cache.write_entry

    def paused_write(
        partition_key_value: str,
        records: list[dict[str, object]],
        *,
        generation: str,
        issued_at: float,
    ) -> None:
        if threading.current_thread().name == "old-fill":
            old_store_paused.set()
            assert release_old_store.wait(timeout=60)
        original_write(
            partition_key_value,
            records,
            generation=generation,
            issued_at=issued_at,
        )
        with event_lock:
            events.append(("store", threading.current_thread().name))

    monkeypatch.setattr(social_cache, "write_entry", paused_write)

    backend_cls = type(backend)
    original_set = backend_cls.set

    def spy_set(
        self: object,
        write_key: str,
        value: object,
        timeout: object = DEFAULT_TIMEOUT,
        version: object = None,
    ) -> object:
        with event_lock:
            set_calls.append((threading.current_thread().name, timeout))
        return original_set(self, write_key, value, timeout, version)

    monkeypatch.setattr(backend_cls, "set", spy_set)

    original_delete_many = backend_cls.delete_many

    def spy_delete_many(
        self: object,
        keys: object,
        version: object = None,
    ) -> object:
        result = original_delete_many(self, keys, version)
        with event_lock:
            events.append(("delete", threading.current_thread().name))
        return result

    monkeypatch.setattr(backend_cls, "delete_many", spy_delete_many)

    original_delete = backend_cls.delete

    def spy_delete(
        self: object,
        key: str,
        version: object = None,
    ) -> object:
        result = original_delete(self, key, version)
        with event_lock:
            events.append(("delete_one", threading.current_thread().name))
        return result

    monkeypatch.setattr(backend_cls, "delete", spy_delete)

    old_thread = _start_social_thread(
        "old-fill",
        org.id,
        list_published_social_links,
        outcomes,  # type: ignore[attr-defined]
    )
    try:
        assert old_store_paused.wait(timeout=60), (
            "old fill never paused before its store"
        )

        def withdraw() -> None:
            _activate_org_context(org.id)  # type: ignore[attr-defined]
            try:
                with transaction.atomic():
                    row = SocialLink.objects.get(pk=link.pk)
                    row.is_published = False
                    row.save(update_fields=["is_published"])
            except BaseException as exc:
                outcomes["withdrawal"] = exc
            finally:
                _reset_org_context()
                connections.close_all()

        withdrawal_thread = threading.Thread(
            target=withdraw, name="withdrawal", daemon=True
        )
        withdrawal_thread.start()
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if not SocialLink.objects.filter(pk=link.pk, is_published=True).exists():
                break
            time.sleep(0.02)
        else:
            raise AssertionError("withdrawal never committed its row change")
        link_lock_key = social_cache._advisory_lock_key(partition_key)
        assert _wait_for_advisory_waiters(link_lock_key, 1), (
            "withdrawal invalidation never waited on the fill lock"
        )
        fresh_thread = _start_social_thread(
            "fresh-fill",
            org.id,
            list_published_social_links,
            outcomes,  # type: ignore[attr-defined]
        )
        embeds_lock_key = social_cache._advisory_lock_key(
            f"{SOCIAL_EMBEDS_CACHE_KEY}:org:{org.id}"  # type: ignore[attr-defined]
        )
        assert _wait_for_advisory_waiters(embeds_lock_key, 1), (
            "fresh fill never waited on the fill lock"
        )
        assert fresh_thread.is_alive()
    finally:
        release_old_store.set()
        old_thread.join(timeout=60)
        if "withdrawal_thread" in locals():
            withdrawal_thread.join(timeout=60)
        if "fresh_thread" in locals():
            fresh_thread.join(timeout=60)
    assert not old_thread.is_alive()
    if "withdrawal_thread" in locals():
        assert not withdrawal_thread.is_alive()
    if "fresh_thread" in locals():
        assert not fresh_thread.is_alive()
    return events, set_calls, outcomes, partition_key


@pytest.mark.django_db(transaction=True)
def test_stale_fill_serializes_with_withdrawal_invalidation_and_fresh_fill(
    org,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A paused fill's store precedes invalidation and a fresh current fill."""
    _activate_org_context(org.id)
    try:
        events, set_calls, outcomes, partition_key = _stale_fill_race(
            monkeypatch, org, seed_legacy=False
        )
        assert "withdrawal" not in outcomes
        old_records = cast(tuple[object, ...], outcomes["old-fill"])
        assert [getattr(record, "title") for record in old_records] == ["Race Link"]
        assert outcomes["fresh-fill"] == ()
        assert [event for event in events if event[0] == "store"] == [
            ("store", "old-fill"),
            ("store", "fresh-fill"),
        ]
        delete_events = [event for event in events if event[0].startswith("delete")]
        assert {name for _, name in delete_events} == {"withdrawal"}
        assert ("delete", "withdrawal") in delete_events
        first_delete = min(
            index for index, event in enumerate(events) if event[0].startswith("delete")
        )
        assert (
            events.index(("store", "old-fill"))
            < first_delete
            < events.index(("store", "fresh-fill"))
        )
        assert set_calls == [("old-fill", None), ("fresh-fill", None)]
        envelope = cast(dict[str, object], cache.get(partition_key))
        assert envelope["records"] == []

        def fail_query(*args: object, **kwargs: object) -> object:
            raise AssertionError("a cache hit must not query SocialLink")

        monkeypatch.setattr(SocialLink.objects, "filter", fail_query)
        assert list_published_social_links() == ()
    finally:
        _reset_org_context()


@pytest.mark.django_db(transaction=True)
def test_legacy_entry_replaced_by_single_store_without_fill_delete(
    org,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A legacy entry is replaced under the lock with no fill-side delete."""
    _activate_org_context(org.id)
    try:
        events, set_calls, outcomes, partition_key = _stale_fill_race(
            monkeypatch, org, seed_legacy=True
        )
        assert "withdrawal" not in outcomes
        old_records = cast(tuple[object, ...], outcomes["old-fill"])
        assert [getattr(record, "title") for record in old_records] == ["Race Link"]
        assert outcomes["fresh-fill"] == ()
        assert [event for event in events if event[0] == "store"] == [
            ("store", "old-fill"),
            ("store", "fresh-fill"),
        ]
        delete_events = [event for event in events if event[0].startswith("delete")]
        assert {name for _, name in delete_events} == {"withdrawal"}
        assert ("delete", "withdrawal") in delete_events
        first_delete = min(
            index for index, event in enumerate(events) if event[0].startswith("delete")
        )
        assert (
            events.index(("store", "old-fill"))
            < first_delete
            < events.index(("store", "fresh-fill"))
        )
        assert set_calls == [("old-fill", None), ("fresh-fill", None)]
        envelope = cast(dict[str, object], cache.get(partition_key))
        assert envelope["records"] == []

        def fail_query(*args: object, **kwargs: object) -> object:
            raise AssertionError("a cache hit must not query SocialLink")

        monkeypatch.setattr(SocialLink.objects, "filter", fail_query)
        assert list_published_social_links() == ()
    finally:
        _reset_org_context()


@pytest.mark.django_db(transaction=True)
def test_locmem_capacity_delayed_reader_returns_warm_hit_without_write_or_cull(
    org,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A delayed LocMem reader rechecks under the lock and writes nothing."""
    from django.core.cache import caches

    _activate_org_context(org.id)
    try:
        SocialLink.objects.create(
            title="Capacity Link",
            provider_name="",
            url="https://www.linkedin.com/company/capacity-link/",
            display_order=10,
            organization=org,
        )
        with override_settings(
            CACHES={
                "default": {
                    "BACKEND": ("django.core.cache.backends.locmem.LocMemCache"),
                    "LOCATION": "social-capacity-test",
                    "OPTIONS": {"MAX_ENTRIES": 2, "CULL_FREQUENCY": 2},
                }
            }
        ):
            backend = caches["default"]
            cache.set("capacity-dummy-1", "v1", timeout=None)
            cache.set("capacity-dummy-2", "v2", timeout=None)
            assert len(backend._cache) == 2
            assert (backend._max_entries, backend._cull_frequency) == (2, 2)

            delayed_paused = threading.Event()
            release_delayed = threading.Event()
            outcomes: dict[str, object] = {}
            writes: list[str] = []
            culls: list[str] = []
            configs: dict[str, tuple[object, object]] = {}
            original_write = social_cache.write_entry

            def spy_write(
                partition_key_value: str,
                records: list[dict[str, object]],
                *,
                generation: str,
                issued_at: float,
            ) -> None:
                writes.append(threading.current_thread().name)
                original_write(
                    partition_key_value,
                    records,
                    generation=generation,
                    issued_at=issued_at,
                )

            backend_cls = type(backend)
            original_cull = backend_cls._cull

            def spy_cull(self: object) -> None:
                culls.append(threading.current_thread().name)
                original_cull(self)

            original_partition_locks = social_cache.partition_locks

            @contextmanager
            def paused_locks(partition_keys: object):
                if threading.current_thread().name == "delayed-reader":
                    delayed_paused.set()
                    assert release_delayed.wait(timeout=60)
                with original_partition_locks(partition_keys):  # type: ignore[arg-type]
                    yield

            def delayed_target() -> object:
                thread_backend = caches["default"]
                configs["delayed-reader"] = (
                    thread_backend._max_entries,
                    thread_backend._cull_frequency,
                )
                return list_published_social_links()

            monkeypatch.setattr(social_cache, "write_entry", spy_write)
            monkeypatch.setattr(backend_cls, "_cull", spy_cull)
            monkeypatch.setattr(social_cache, "partition_locks", paused_locks)
            query_threads = _record_query_threads(monkeypatch, SocialLink)

            delayed_thread = _start_social_thread(
                "delayed-reader", org.id, delayed_target, outcomes
            )
            assert delayed_paused.wait(timeout=60)
            fresh_records = list_published_social_links()
            assert [record.title for record in fresh_records] == ["Capacity Link"]
            partition_key = _org_cache_key(SOCIAL_LINKS_CACHE_KEY, org.id)
            warmed = cast(dict[str, object], cache.get(partition_key))
            assert warmed["records"][0]["title"] == "Capacity Link"
            assert delayed_thread.is_alive()
            release_delayed.set()
            delayed_thread.join(timeout=60)
            assert not delayed_thread.is_alive()
            delayed_records = cast(tuple[object, ...], outcomes["delayed-reader"])
            assert [getattr(record, "title") for record in delayed_records] == [
                "Capacity Link"
            ]
            assert writes == [threading.current_thread().name]
            assert culls == [threading.current_thread().name]
            assert len(backend._cache) == 2
            assert configs["delayed-reader"] == (2, 2)
            assert "delayed-reader" not in query_threads
            assert cache.get(partition_key) == warmed
            backend.clear()
    finally:
        _reset_org_context()


@pytest.mark.django_db(transaction=True)
def test_database_cache_max_entries_fill_is_single_write_and_cache_hit(
    org,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fresh fill at MAX_ENTRIES writes once without culling and then hits."""
    _activate_org_context(org.id)
    try:
        SocialLink.objects.create(
            title="DB Cache Link",
            provider_name="",
            url="https://www.linkedin.com/company/db-cache-link/",
            display_order=10,
            organization=org,
        )
        table = "qs_social_test_db_cache_max"
        with _temporary_database_cache(table, max_entries=2):
            cache.set("seed-1", "v1", timeout=None)
            cache.set("seed-2", "v2", timeout=None)
            assert _cache_table_count(table) == 2
            writes: list[str] = []
            original_write = social_cache.write_entry

            def spy_write(
                partition_key_value: str,
                records: list[dict[str, object]],
                *,
                generation: str,
                issued_at: float,
            ) -> None:
                writes.append(threading.current_thread().name)
                original_write(
                    partition_key_value,
                    records,
                    generation=generation,
                    issued_at=issued_at,
                )

            monkeypatch.setattr(social_cache, "write_entry", spy_write)
            records = list_published_social_links()
            assert [record.title for record in records] == ["DB Cache Link"]
            assert writes == [threading.current_thread().name]
            assert _cache_table_count(table) == 3
            assert cache.get("seed-1") == "v1"
            assert cache.get("seed-2") == "v2"
            partition_key = _org_cache_key(SOCIAL_LINKS_CACHE_KEY, org.id)
            envelope = cast(dict[str, object], cache.get(partition_key))
            assert envelope["records"][0]["title"] == "DB Cache Link"

            def fail_query(*args: object, **kwargs: object) -> object:
                raise AssertionError("a cache hit must not query SocialLink")

            monkeypatch.setattr(SocialLink.objects, "filter", fail_query)
            assert [record.title for record in list_published_social_links()] == [
                "DB Cache Link"
            ]
    finally:
        _reset_org_context()


@pytest.mark.django_db(transaction=True)
def test_database_cache_max_entries_delayed_reader_hits_without_cull(
    org,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A delayed DatabaseCache reader rechecks under the lock without culling."""
    _activate_org_context(org.id)
    try:
        SocialLink.objects.create(
            title="Delayed DB Cache Link",
            provider_name="",
            url="https://www.linkedin.com/company/delayed-db-cache-link/",
            display_order=10,
            organization=org,
        )
        table = "qs_social_test_db_cache_delayed"
        with _temporary_database_cache(table, max_entries=2):
            cache.set("seed-1", "v1", timeout=None)
            cache.set("seed-2", "v2", timeout=None)
            assert _cache_table_count(table) == 2

            delayed_paused = threading.Event()
            release_delayed = threading.Event()
            outcomes: dict[str, object] = {}
            writes: list[str] = []
            original_write = social_cache.write_entry

            def spy_write(
                partition_key_value: str,
                records: list[dict[str, object]],
                *,
                generation: str,
                issued_at: float,
            ) -> None:
                writes.append(threading.current_thread().name)
                original_write(
                    partition_key_value,
                    records,
                    generation=generation,
                    issued_at=issued_at,
                )

            original_partition_locks = social_cache.partition_locks

            @contextmanager
            def paused_locks(partition_keys: object):
                if threading.current_thread().name == "delayed-reader":
                    delayed_paused.set()
                    assert release_delayed.wait(timeout=60)
                with original_partition_locks(partition_keys):  # type: ignore[arg-type]
                    yield

            monkeypatch.setattr(social_cache, "write_entry", spy_write)
            monkeypatch.setattr(social_cache, "partition_locks", paused_locks)
            query_threads = _record_query_threads(monkeypatch, SocialLink)

            delayed_thread = _start_social_thread(
                "delayed-reader", org.id, list_published_social_links, outcomes
            )
            assert delayed_paused.wait(timeout=60)
            fresh_thread = _start_social_thread(
                "fresh-fill", org.id, list_published_social_links, outcomes
            )
            fresh_thread.join(timeout=60)
            assert not fresh_thread.is_alive()
            fresh_records = cast(tuple[object, ...], outcomes["fresh-fill"])
            assert [getattr(record, "title") for record in fresh_records] == [
                "Delayed DB Cache Link"
            ]
            assert _cache_table_count(table) == 3
            assert cache.get("seed-1") == "v1"
            assert cache.get("seed-2") == "v2"
            partition_key = _org_cache_key(SOCIAL_LINKS_CACHE_KEY, org.id)
            warmed = cast(dict[str, object], cache.get(partition_key))
            assert delayed_thread.is_alive()
            release_delayed.set()
            delayed_thread.join(timeout=60)
            assert not delayed_thread.is_alive()
            delayed_records = cast(tuple[object, ...], outcomes["delayed-reader"])
            assert [getattr(record, "title") for record in delayed_records] == [
                "Delayed DB Cache Link"
            ]
            assert writes == ["fresh-fill"]
            assert _cache_table_count(table) == 3
            assert cache.get("seed-1") == "v1"
            assert cache.get("seed-2") == "v2"
            assert cache.get(partition_key) == warmed
            assert query_threads == ["fresh-fill"]
    finally:
        _reset_org_context()


@pytest.mark.django_db(transaction=True)
def test_database_cache_fill_inside_org_scope_holds_lock_until_outer_commit(
    org,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fill inside org_scope keeps its xact lock and cache row to outer commit."""
    from django.db import connections, transaction
    from quickscale_modules_orgs.current_org import org_scope

    _activate_org_context(org.id)
    try:
        link = SocialLink.objects.create(
            title="Outer Scope Link",
            provider_name="",
            url="https://www.linkedin.com/company/outer-scope-link/",
            display_order=10,
            organization=org,
        )
        table = "qs_social_test_db_cache_scope"
        with _temporary_database_cache(table, max_entries=50):
            partition_key = _org_cache_key(SOCIAL_LINKS_CACHE_KEY, org.id)
            lock_key = social_cache._global_backend_lock_key()
            outer_filled = threading.Event()
            release_outer = threading.Event()
            outcomes: dict[str, object] = {}

            def outer_fill() -> None:
                try:
                    with org_scope(org):
                        outcomes["outer"] = list_published_social_links()
                        outer_filled.set()
                        assert release_outer.wait(timeout=60)
                except BaseException as exc:
                    outcomes["outer"] = exc
                finally:
                    connections.close_all()

            outer_thread = threading.Thread(
                target=outer_fill, name="outer-fill", daemon=True
            )
            outer_thread.start()

            def withdraw() -> None:
                _activate_org_context(org.id)
                try:
                    with transaction.atomic():
                        row = SocialLink.objects.get(pk=link.pk)
                        row.is_published = False
                        row.save(update_fields=["is_published"])
                except BaseException as exc:
                    outcomes["withdrawal"] = exc
                finally:
                    _reset_org_context()
                    connections.close_all()

            withdrawal_thread = threading.Thread(
                target=withdraw, name="withdrawal", daemon=True
            )
            try:
                assert outer_filled.wait(timeout=60)
                assert _cache_table_count(table) == 0
                withdrawal_thread.start()
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if not SocialLink.objects.filter(
                        pk=link.pk, is_published=True
                    ).exists():
                        break
                    time.sleep(0.02)
                else:
                    raise AssertionError("withdrawal never committed its row change")
                assert _wait_for_advisory_waiters(lock_key, 1), (
                    "withdrawal invalidation never waited on the outer xact lock"
                )
                assert withdrawal_thread.is_alive()
            finally:
                release_outer.set()
                outer_thread.join(timeout=60)
                withdrawal_thread.join(timeout=60)

            assert not outer_thread.is_alive()
            assert not withdrawal_thread.is_alive()
            outer_records = outcomes.get("outer")
            assert not isinstance(outer_records, BaseException), outer_records
            typed_outer = cast(tuple[object, ...], outer_records)
            assert [getattr(record, "title") for record in typed_outer] == [
                "Outer Scope Link"
            ]
            assert "withdrawal" not in outcomes
            assert cache.get(partition_key) is None
            fresh = list_published_social_links()
            assert fresh == ()
            envelope = cast(dict[str, object], cache.get(partition_key))
            assert envelope["records"] == []

            def fail_query(*args: object, **kwargs: object) -> object:
                raise AssertionError("a cache hit must not query SocialLink")

            monkeypatch.setattr(SocialLink.objects, "filter", fail_query)
            assert list_published_social_links() == ()
    finally:
        _reset_org_context()


@pytest.mark.django_db(transaction=True)
def test_warmed_current_entry_survives_delayed_expired_reader(
    org,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A delayed expired reader rechecks under the lock and keeps the warm entry."""
    _activate_org_context(org.id)
    try:
        SocialLink.objects.create(
            title="Warmed Link",
            provider_name="",
            url="https://www.linkedin.com/company/warmed-link/",
            display_order=10,
            organization=org,
        )
        partition_key = _org_cache_key(SOCIAL_LINKS_CACHE_KEY, org.id)
        cache.set(
            partition_key,
            _cache_entry(
                [{"old": True}],
                generation="expired",
                issued_at=time.time() - 10_000,
            ),
            timeout=None,
        )
        delayed_paused = threading.Event()
        release_delayed = threading.Event()
        outcomes: dict[str, object] = {}
        writes: list[str] = []
        original_write = social_cache.write_entry

        def spy_write(
            partition_key_value: str,
            records: list[dict[str, object]],
            *,
            generation: str,
            issued_at: float,
        ) -> None:
            writes.append(threading.current_thread().name)
            original_write(
                partition_key_value,
                records,
                generation=generation,
                issued_at=issued_at,
            )

        original_partition_locks = social_cache.partition_locks

        @contextmanager
        def paused_locks(partition_keys: object):
            if threading.current_thread().name == "delayed-reader":
                delayed_paused.set()
                assert release_delayed.wait(timeout=60)
            with original_partition_locks(partition_keys):  # type: ignore[arg-type]
                yield

        monkeypatch.setattr(social_cache, "write_entry", spy_write)
        monkeypatch.setattr(social_cache, "partition_locks", paused_locks)
        query_threads = _record_query_threads(monkeypatch, SocialLink)

        delayed_thread = _start_social_thread(
            "delayed-reader", org.id, list_published_social_links, outcomes
        )
        assert delayed_paused.wait(timeout=60)
        fresh_records = list_published_social_links()
        assert [record.title for record in fresh_records] == ["Warmed Link"]
        warmed = cast(dict[str, object], cache.get(partition_key))
        assert warmed["generation"] != "expired"
        assert warmed["records"][0]["title"] == "Warmed Link"
        assert delayed_thread.is_alive()
        release_delayed.set()
        delayed_thread.join(timeout=60)
        assert not delayed_thread.is_alive()
        delayed_records = cast(tuple[object, ...], outcomes["delayed-reader"])
        assert [getattr(record, "title") for record in delayed_records] == [
            "Warmed Link"
        ]
        assert writes == [threading.current_thread().name]
        assert "delayed-reader" not in query_threads
        assert cache.get(partition_key) == warmed

        def fail_query(*args: object, **kwargs: object) -> object:
            raise AssertionError("a cache hit must not query SocialLink")

        monkeypatch.setattr(SocialLink.objects, "filter", fail_query)
        assert [record.title for record in list_published_social_links()] == [
            "Warmed Link"
        ]
    finally:
        _reset_org_context()


@pytest.mark.django_db(transaction=True)
def test_purge_organization_serializes_cold_fill_and_leaves_no_pre_purge_payload(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cold fill paused at publication cannot leave a pre-purge payload."""
    from io import StringIO

    from django.conf import settings
    from django.core.management import call_command

    from quickscale_modules_orgs.models import Organization

    monkeypatch.setattr(settings, "BASE_DIR", tmp_path, raising=False)
    organization = Organization.objects.create(
        name="Purge Cache Race",
        slug="purge-cache-race",
    )
    _activate_org_context(organization.id)
    try:
        SocialLink.objects.create(
            title="Pre Purge Link",
            provider_name="",
            url="https://www.linkedin.com/company/pre-purge-link/",
            display_order=10,
            organization=organization,
        )
        partition_key = _org_cache_key(SOCIAL_LINKS_CACHE_KEY, organization.id)
        cache.delete(partition_key)
        cache.delete(SOCIAL_LINKS_CACHE_KEY)
        paused = threading.Event()
        release = threading.Event()
        outcomes: dict[str, object] = {}
        original_write = social_cache.write_entry

        def pausing_write(
            partition_key_value: str,
            records: list[dict[str, object]],
            *,
            generation: str,
            issued_at: float,
        ) -> None:
            if threading.current_thread().name == "cold-fill":
                paused.set()
                assert release.wait(timeout=60)
            original_write(
                partition_key_value,
                records,
                generation=generation,
                issued_at=issued_at,
            )

        monkeypatch.setattr(social_cache, "write_entry", pausing_write)
        fill_thread = _start_social_thread(
            "cold-fill",
            organization.id,
            list_published_social_links,
            outcomes,
        )

        def purge() -> None:
            try:
                from django.db import connections

                try:
                    call_command(
                        "quickscale_orgs_purge_organization",
                        organization_id=str(organization.pk),
                        confirm=str(organization.pk),
                        stdout=StringIO(),
                        stderr=StringIO(),
                        verbosity=0,
                    )
                finally:
                    connections.close_all()
            except BaseException as exc:
                outcomes["purge"] = exc

        purge_thread = threading.Thread(target=purge, name="purge", daemon=True)
        try:
            assert paused.wait(timeout=60), "cold fill never paused before publication"
            purge_thread.start()
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if not Organization.objects.filter(pk=organization.pk).exists():
                    break
                time.sleep(0.02)
            else:
                raise AssertionError("purge never committed its database changes")
            assert _wait_for_advisory_waiters(
                social_cache._advisory_lock_key(
                    f"{SOCIAL_EMBEDS_CACHE_KEY}:org:{organization.id}"
                ),
                1,
            ), "purge invalidation never waited on the cold-fill lock"
            assert purge_thread.is_alive()
        finally:
            release.set()
            fill_thread.join(timeout=60)
            purge_thread.join(timeout=60)

        assert not fill_thread.is_alive()
        assert not purge_thread.is_alive()
        assert "purge" not in outcomes
        fill_records = cast(tuple[object, ...], outcomes["cold-fill"])
        assert [getattr(record, "title") for record in fill_records] == [
            "Pre Purge Link"
        ]
        assert cache.get(partition_key) is None
        assert cache.get(SOCIAL_LINKS_CACHE_KEY) is None
        assert cache.get(SOCIAL_EMBEDS_CACHE_KEY) is None

        query_threads = _record_query_threads(monkeypatch, SocialLink)
        assert list_published_social_links() == ()
        assert query_threads == [threading.current_thread().name]
        envelope = cast(dict[str, object], cache.get(partition_key))
        assert envelope["records"] == []
    finally:
        _reset_org_context()


@pytest.mark.django_db(transaction=True)
def test_invalidation_interrupted_before_and_after_delete_is_retry_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A kill before or after invalidation's single delete leaves a retryable state."""
    from django.core.cache import caches

    key = "quickscale_social:links:test-interrupted-delete"
    backend = caches["default"]
    original_delete_many = backend.delete_many

    def fail_before_delete(*args: object, **kwargs: object) -> object:
        raise RuntimeError("killed before delete")

    cache.set(key, _cache_entry([{"old": True}]), timeout=None)
    monkeypatch.setattr(backend, "delete_many", fail_before_delete)
    with pytest.raises(RuntimeError, match="killed before delete"):
        social_cache.invalidate_partitions((key,))
    assert cache.get(key) is not None

    monkeypatch.setattr(backend, "delete_many", original_delete_many)
    social_cache.invalidate_partitions((key,))
    assert cache.get(key) is None

    cache.set(key, _cache_entry([{"old": True}]), timeout=None)

    def fail_after_delete(keys: object, version: object = None) -> object:
        original_delete_many(keys, version)
        raise RuntimeError("killed after delete")

    monkeypatch.setattr(backend, "delete_many", fail_after_delete)
    with pytest.raises(RuntimeError, match="killed after delete"):
        social_cache.invalidate_partitions((key,))
    assert cache.get(key) is None

    monkeypatch.setattr(backend, "delete_many", original_delete_many)
    social_cache.invalidate_partitions((key,))
    assert cache.get(key) is None


@pytest.mark.django_db(transaction=True)
def test_reader_composing_both_partitions_in_org_scope_serializes_with_purge(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Links then embeds fills in one org_scope complete with purge, no deadlock."""
    from io import StringIO

    from django.conf import settings
    from django.core.management import call_command
    from django.db import connections
    from quickscale_modules_orgs.current_org import org_scope
    from quickscale_modules_orgs.models import Organization

    monkeypatch.setattr(settings, "BASE_DIR", tmp_path, raising=False)
    organization = Organization.objects.create(
        name="Purge Lock Cycle",
        slug="purge-lock-cycle",
    )
    _activate_org_context(organization.id)
    try:
        SocialLink.objects.create(
            title="Pre Purge Link",
            provider_name="",
            url="https://www.linkedin.com/company/pre-purge-cycle-link/",
            display_order=10,
            organization=organization,
        )
        SocialEmbed.objects.create(
            title="Pre Purge Embed",
            provider_name="",
            url="https://www.youtube.com/shorts/cycle123",
            display_order=10,
            organization=organization,
        )
        link_key = _org_cache_key(SOCIAL_LINKS_CACHE_KEY, organization.id)
        embed_key = _org_cache_key(SOCIAL_EMBEDS_CACHE_KEY, organization.id)
        for key in (
            SOCIAL_LINKS_CACHE_KEY,
            SOCIAL_EMBEDS_CACHE_KEY,
            link_key,
            embed_key,
        ):
            cache.delete(key)
        first_fill_done = threading.Event()
        release_reader = threading.Event()
        outcomes: dict[str, object] = {}

        def reader() -> None:
            try:
                with org_scope(organization):
                    links = list_published_social_links()
                    first_fill_done.set()
                    assert release_reader.wait(timeout=60)
                    embeds = list_published_social_embeds()
                outcomes["reader"] = (links, embeds)
            except BaseException as exc:
                outcomes["reader"] = exc
            finally:
                connections.close_all()

        def purge() -> None:
            try:
                try:
                    call_command(
                        "quickscale_orgs_purge_organization",
                        organization_id=str(organization.pk),
                        confirm=str(organization.pk),
                        stdout=StringIO(),
                        stderr=StringIO(),
                        verbosity=0,
                    )
                finally:
                    connections.close_all()
            except BaseException as exc:
                outcomes["purge"] = exc

        reader_thread = threading.Thread(target=reader, name="reader", daemon=True)
        reader_thread.start()
        purge_thread = threading.Thread(target=purge, name="purge", daemon=True)
        try:
            assert first_fill_done.wait(timeout=60), "reader never completed links fill"
            purge_thread.start()
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if not Organization.objects.filter(pk=organization.pk).exists():
                    break
                time.sleep(0.02)
            else:
                raise AssertionError("purge never committed its database changes")
            assert _wait_for_advisory_waiters(
                social_cache._advisory_lock_key(embed_key), 1
            ), "purge invalidation never waited on the reader's partition locks"
            assert purge_thread.is_alive()
            assert reader_thread.is_alive()
        finally:
            release_reader.set()
            reader_thread.join(timeout=60)
            purge_thread.join(timeout=60)

        assert not reader_thread.is_alive()
        assert not purge_thread.is_alive()
        assert "purge" not in outcomes
        reader_outcome = outcomes["reader"]
        assert not isinstance(reader_outcome, BaseException), reader_outcome
        links, embeds = cast(
            tuple[tuple[object, ...], tuple[object, ...]], reader_outcome
        )
        assert [getattr(record, "title") for record in links] == ["Pre Purge Link"]
        assert embeds == ()
        assert cache.get(link_key) is None
        assert cache.get(embed_key) is None
        assert cache.get(SOCIAL_LINKS_CACHE_KEY) is None
        assert cache.get(SOCIAL_EMBEDS_CACHE_KEY) is None

        query_threads = _record_query_threads(monkeypatch, SocialLink)
        assert list_published_social_links() == ()
        assert query_threads == [threading.current_thread().name]
        envelope = cast(dict[str, object], cache.get(link_key))
        assert envelope["records"] == []
        assert list_published_social_links() == ()
        assert query_threads == [threading.current_thread().name]
    finally:
        _reset_org_context()


@pytest.mark.django_db(transaction=True)
def test_database_cache_composed_reader_and_purge_complete_without_deadlock(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real DatabaseCache composed reader and purge complete without row deadlock."""
    from io import StringIO

    from django.conf import settings
    from django.core.management import call_command
    from django.db import connections
    from quickscale_modules_orgs.current_org import org_scope
    from quickscale_modules_orgs.models import Organization

    monkeypatch.setattr(settings, "BASE_DIR", tmp_path, raising=False)
    organization = Organization.objects.create(
        name="DB Cache Purge Cycle",
        slug="db-cache-purge-cycle",
    )
    _activate_org_context(organization.id)
    try:
        SocialLink.objects.create(
            title="DB Pre Purge Link",
            provider_name="",
            url="https://www.linkedin.com/company/db-pre-purge-link/",
            display_order=10,
            organization=organization,
        )
        SocialEmbed.objects.create(
            title="DB Pre Purge Embed",
            provider_name="",
            url="https://www.youtube.com/shorts/dbcycle1",
            display_order=10,
            organization=organization,
        )
        table = "qs_social_test_db_cache_purge_cycle"
        with _temporary_database_cache(table, max_entries=50):
            link_key = _org_cache_key(SOCIAL_LINKS_CACHE_KEY, organization.id)
            embed_key = _org_cache_key(SOCIAL_EMBEDS_CACHE_KEY, organization.id)
            expired_issued_at = time.time() - 10_000
            cache.set(
                link_key,
                _cache_entry(
                    [{"old": "link"}],
                    generation="old-link",
                    issued_at=expired_issued_at,
                ),
                timeout=None,
            )
            cache.set(
                embed_key,
                _cache_entry(
                    [{"old": "embed"}],
                    generation="old-embed",
                    issued_at=expired_issued_at,
                ),
                timeout=None,
            )
            first_fill_done = threading.Event()
            release_reader = threading.Event()
            outcomes: dict[str, object] = {}

            def reader() -> None:
                try:
                    with org_scope(organization):
                        links = list_published_social_links()
                        first_fill_done.set()
                        assert release_reader.wait(timeout=60)
                        embeds = list_published_social_embeds()
                    outcomes["reader"] = (links, embeds)
                except BaseException as exc:
                    outcomes["reader"] = exc
                finally:
                    connections.close_all()

            def purge() -> None:
                try:
                    try:
                        call_command(
                            "quickscale_orgs_purge_organization",
                            organization_id=str(organization.pk),
                            confirm=str(organization.pk),
                            stdout=StringIO(),
                            stderr=StringIO(),
                            verbosity=0,
                        )
                    finally:
                        connections.close_all()
                except BaseException as exc:
                    outcomes["purge"] = exc

            reader_thread = threading.Thread(target=reader, name="reader", daemon=True)
            purge_thread = threading.Thread(target=purge, name="purge", daemon=True)
            try:
                reader_thread.start()
                assert first_fill_done.wait(timeout=60), (
                    "reader never completed the links fill"
                )
                purge_thread.start()
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    if not Organization.objects.filter(pk=organization.pk).exists():
                        break
                    if "purge" in outcomes:
                        break
                    if not reader_thread.is_alive() or not purge_thread.is_alive():
                        break
                    time.sleep(0.02)
                else:
                    raise AssertionError("purge never committed its database changes")
                assert "purge" not in outcomes, outcomes.get("purge")
                assert "reader" not in outcomes, outcomes.get("reader")
                assert _wait_for_advisory_waiters(
                    social_cache._global_backend_lock_key(), 1
                ), "purge invalidation never waited on the database-cache backend lock"
                assert purge_thread.is_alive()
                assert reader_thread.is_alive()
            finally:
                release_reader.set()
                reader_thread.join(timeout=60)
                purge_thread.join(timeout=60)

            assert not reader_thread.is_alive()
            assert not purge_thread.is_alive()
            assert "purge" not in outcomes, outcomes.get("purge")
            reader_outcome = outcomes["reader"]
            assert not isinstance(reader_outcome, BaseException), reader_outcome
            links, embeds = cast(
                tuple[tuple[object, ...], tuple[object, ...]], reader_outcome
            )
            assert [getattr(record, "title") for record in links] == [
                "DB Pre Purge Link"
            ]
            assert embeds == ()
            assert cache.get(link_key) is None
            assert cache.get(embed_key) is None
            assert cache.get(SOCIAL_LINKS_CACHE_KEY) is None
            assert cache.get(SOCIAL_EMBEDS_CACHE_KEY) is None

            query_threads = _record_query_threads(monkeypatch, SocialLink)
            assert list_published_social_links() == ()
            assert query_threads == [threading.current_thread().name]
            envelope = cast(dict[str, object], cache.get(link_key))
            assert envelope["records"] == []
            assert list_published_social_links() == ()
            assert query_threads == [threading.current_thread().name]
    finally:
        _reset_org_context()


@pytest.mark.django_db(transaction=True)
def test_database_cache_cull_serializes_cross_org_composed_readers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two org readers crossing a DatabaseCache cull complete without deadlock."""
    from django.db import connections
    from quickscale_modules_orgs.current_org import org_scope
    from quickscale_modules_orgs.models import Organization

    org_a = Organization.objects.create(name="Cull Org A", slug="cull-org-a")
    org_b = Organization.objects.create(name="Cull Org B", slug="cull-org-b")
    _activate_org_context(org_a.id)
    try:
        SocialLink.objects.create(
            title="Cull A Link",
            provider_name="",
            url="https://www.linkedin.com/company/cull-a-link/",
            display_order=10,
            organization=org_a,
        )
        SocialEmbed.objects.create(
            title="Cull A Embed",
            provider_name="",
            url="https://www.youtube.com/shorts/cullA1",
            display_order=10,
            organization=org_a,
        )
    finally:
        _reset_org_context()
    _activate_org_context(org_b.id)
    try:
        SocialLink.objects.create(
            title="Cull B Link",
            provider_name="",
            url="https://www.linkedin.com/company/cull-b-link/",
            display_order=10,
            organization=org_b,
        )
        SocialEmbed.objects.create(
            title="Cull B Embed",
            provider_name="",
            url="https://www.youtube.com/shorts/cullB1",
            display_order=10,
            organization=org_b,
        )
    finally:
        _reset_org_context()
    table = "qs_social_test_db_cache_cull"
    with _temporary_database_cache(table, max_entries=2, cull_frequency=0):
        a_link_key = _org_cache_key(SOCIAL_LINKS_CACHE_KEY, org_a.id)
        a_embed_key = _org_cache_key(SOCIAL_EMBEDS_CACHE_KEY, org_a.id)
        expired_issued_at = time.time() - 10_000
        cache.set(
            a_link_key,
            _cache_entry(
                [{"old": "a-link"}],
                generation="old-a-link",
                issued_at=expired_issued_at,
            ),
            timeout=None,
        )
        cache.set(
            a_embed_key,
            _cache_entry(
                [{"old": "a-embed"}],
                generation="old-a-embed",
                issued_at=expired_issued_at,
            ),
            timeout=None,
        )
        assert _cache_table_count(table) == 2
        a_first_done = threading.Event()
        release_a = threading.Event()
        outcomes: dict[str, object] = {}

        def reader_a() -> None:
            try:
                with org_scope(org_a):
                    links = list_published_social_links()
                    a_first_done.set()
                    assert release_a.wait(timeout=60)
                    embeds = list_published_social_embeds()
                outcomes["a"] = (links, embeds)
            except BaseException as exc:
                outcomes["a"] = exc
            finally:
                connections.close_all()

        def reader_b() -> None:
            try:
                with org_scope(org_b):
                    links = list_published_social_links()
                    embeds = list_published_social_embeds()
                outcomes["b"] = (links, embeds)
            except BaseException as exc:
                outcomes["b"] = exc
            finally:
                connections.close_all()

        a_thread = threading.Thread(target=reader_a, name="reader-a", daemon=True)
        b_thread = threading.Thread(target=reader_b, name="reader-b", daemon=True)
        global_lock_key = social_cache._global_backend_lock_key()
        try:
            a_thread.start()
            assert a_first_done.wait(timeout=60), "reader A never finished links fill"
            b_thread.start()
            assert _wait_for_advisory_waiters(global_lock_key, 1), (
                "reader B never waited on the database-cache backend lock"
            )
            assert b_thread.is_alive()
        finally:
            release_a.set()
            a_thread.join(timeout=60)
            b_thread.join(timeout=60)

        assert not a_thread.is_alive()
        assert not b_thread.is_alive()
        for label in ("a", "b"):
            assert label in outcomes, label
            assert not isinstance(outcomes[label], BaseException), outcomes[label]
        a_links, a_embeds = cast(
            tuple[tuple[object, ...], tuple[object, ...]], outcomes["a"]
        )
        assert [getattr(record, "title") for record in a_links] == ["Cull A Link"]
        assert [getattr(record, "title") for record in a_embeds] == ["Cull A Embed"]
        b_links, b_embeds = cast(
            tuple[tuple[object, ...], tuple[object, ...]], outcomes["b"]
        )
        assert [getattr(record, "title") for record in b_links] == ["Cull B Link"]
        assert [getattr(record, "title") for record in b_embeds] == ["Cull B Embed"]

        cache.clear()
        _activate_org_context(org_a.id)
        query_threads = _record_query_threads(monkeypatch, SocialLink)
        assert [record.title for record in list_published_social_links()] == [
            "Cull A Link"
        ]
        assert query_threads == [threading.current_thread().name]
        assert [record.title for record in list_published_social_links()] == [
            "Cull A Link"
        ]
        assert query_threads == [threading.current_thread().name]
    _reset_org_context()
