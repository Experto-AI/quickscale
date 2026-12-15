"""Tests for social app configuration."""

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured

from quickscale_modules_social.services import organization_cache_keys


def test_social_app_config_matches_packaged_module_contract() -> None:
    """The packaged app config should expose the expected name, label, and title."""
    config = apps.get_app_config("quickscale_social")

    assert config.name == "quickscale_modules_social"
    assert config.label == "quickscale_social"
    assert config.verbose_name == "QuickScale Social"
    assert config.default_auto_field == "django.db.models.BigAutoField"


def test_app_config_owns_invalidation_without_generic_key_capability() -> None:
    """Social's locked hook owns invalidation; the unlocked generic clear skips it."""
    config = apps.get_app_config("quickscale_social")

    assert not hasattr(config, "organization_cache_keys")


def test_app_config_declares_organization_cache_invalidation_hooks() -> None:
    """Rule 4: social declares its own purge invalidation hook."""
    from quickscale_modules_social import services

    config = apps.get_app_config("quickscale_social")

    declarations = config.organization_cache_invalidation_hooks()

    assert declarations == (services.invalidate_organization_cache,)


def test_generic_organization_cache_keys_capability_omits_social_keys() -> None:
    """The orgs generic unlocked clear must not collect Social's keys."""
    from quickscale_core.runtime import collect_capabilities

    declarations = collect_capabilities("organization_cache_keys")

    assert organization_cache_keys not in declarations


def test_organization_cache_keys_cover_bare_and_org_partitioned_keys() -> None:
    """The declaration returns the social keys a removal boundary must clear."""
    from quickscale_modules_social._contracts import (
        SOCIAL_EMBEDS_CACHE_KEY,
        SOCIAL_LINKS_CACHE_KEY,
    )

    keys = organization_cache_keys("00000000-0000-0000-0000-000000000042")

    assert set(keys) == {
        SOCIAL_LINKS_CACHE_KEY,
        f"{SOCIAL_LINKS_CACHE_KEY}:org:00000000-0000-0000-0000-000000000042",
        SOCIAL_EMBEDS_CACHE_KEY,
        f"{SOCIAL_EMBEDS_CACHE_KEY}:org:00000000-0000-0000-0000-000000000042",
    }


@pytest.mark.django_db
def test_organization_cache_invalidation_hook_clears_only_target_partitions() -> None:
    """The hook clears social's bare and target-org keys, leaving other orgs."""
    from django.core.cache import cache

    from quickscale_modules_social import services

    target_id = "00000000-0000-0000-0000-000000000042"
    other_id = "00000000-0000-0000-0000-000000000043"
    target_keys = services.organization_cache_keys(target_id)
    other_keys = tuple(
        key
        for key in services.organization_cache_keys(other_id)
        if f":org:{other_id}" in key
    )
    for key in (*target_keys, *other_keys):
        cache.set(key, "stale", timeout=None)
    services.invalidate_organization_cache(target_id)

    assert all(cache.get(key) is None for key in target_keys)
    assert all(cache.get(key) == "stale" for key in other_keys)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        (
            {"QS_SOCIAL_LINK_TREE_ENABLED": "sometimes"},
            r"QS_SOCIAL_LINK_TREE_ENABLED.*must be a boolean",
        ),
        (
            {"QS_SOCIAL_EMBEDS_PER_PAGE": 0},
            r"QS_SOCIAL_EMBEDS_PER_PAGE.*must be >= 1",
        ),
        (
            {"QS_SOCIAL_LAYOUT_VARIANT": "mosaic"},
            r"QS_SOCIAL_LAYOUT_VARIANT.*must be one of: list, cards, grid",
        ),
        (
            {"QS_SOCIAL_PROVIDER_ALLOWLIST": []},
            r"QS_SOCIAL_PROVIDER_ALLOWLIST.*cannot be empty",
        ),
        (
            {"QS_SOCIAL_PROVIDER_ALLOWLIST": ["youtube", "mastodon"]},
            r"contains unsupported values: mastodon",
        ),
        (
            {"QS_SOCIAL_PROVIDER_ALLOWLIST": ["linkedin"]},
            r"must include one of: tiktok, youtube",
        ),
        (
            {
                "QS_SOCIAL_LINK_TREE_ENABLED": False,
                "QS_SOCIAL_EMBEDS_ENABLED": False,
            },
            r"is required",
        ),
    ],
)
def test_startup_check_refuses_an_invalid_declared_setting(
    settings, overrides: dict[str, object], message: str
) -> None:
    """Rule 3: an invalid declared setting fails startup naming the setting."""
    for name, value in overrides.items():
        setattr(settings, name, value)

    with pytest.raises(ImproperlyConfigured, match=message):
        apps.get_app_config("quickscale_social").ready()
