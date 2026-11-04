"""Tests for listings app configuration."""

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured

from quickscale_modules_listings.apps import LISTINGS_ORGANIZATION_MEDIA
from quickscale_modules_orgs.removal import RemovalAction


def test_listings_app_config_matches_packaged_module_contract() -> None:
    """The packaged app config should expose the expected name, label, and title."""
    config = apps.get_app_config("quickscale_listings")

    assert config.name == "quickscale_modules_listings"
    assert config.label == "quickscale_listings"
    assert config.verbose_name == "QuickScale Listings"
    assert config.default_auto_field == "django.db.models.BigAutoField"


def test_deletion_services_returns_storage_even_when_switched_off(
    settings,
) -> None:
    """Cleanup is not a public-URL question, so it skips the enabled gate."""
    from quickscale_modules_listings import _storage
    import quickscale_modules_storage.services as storage_services

    settings.QUICKSCALE_STORAGE_ENABLED = False

    assert _storage.storage_services() is None
    assert _storage.deletion_services() is storage_services


def test_app_config_declares_the_organization_media_obligation() -> None:
    """Listings' featured images have a purge file-delete executor."""
    config = apps.get_app_config("quickscale_listings")

    (obligation,) = config.removal_obligations()

    assert obligation.name == LISTINGS_ORGANIZATION_MEDIA
    assert obligation.purge_action is RemovalAction.DELETE_FILE
    assert obligation.anonymize_action is RemovalAction.SKIP
    assert obligation.anonymize_skip_reason
    assert obligation.purge_executor == config.delete_organization_media


def test_delete_organization_media_delegates_to_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The app hook deletes storage's listings-owned prefix through its service."""
    calls: list[tuple[object, str | None]] = []

    class Recorder:
        @staticmethod
        def delete_organization_media(
            organization_id: object,
            *,
            module_name: str | None = None,
        ) -> int:
            calls.append((organization_id, module_name))
            return 0

    monkeypatch.setattr(
        "quickscale_modules_listings._media_deletion._storage.deletion_services",
        lambda: Recorder,
    )
    config = apps.get_app_config("quickscale_listings")

    config.delete_organization_media("org-id")

    assert calls == [("org-id", "listings")]


def test_startup_check_refuses_a_wrong_typed_setting(settings) -> None:
    """Rule 3: a wrong-typed declared setting fails startup naming the setting."""
    settings.QUICKSCALE_LISTINGS_PER_PAGE = "12"

    with pytest.raises(ImproperlyConfigured, match="QUICKSCALE_LISTINGS_PER_PAGE"):
        apps.get_app_config("quickscale_listings").ready()


def test_startup_check_refuses_a_retired_setting(settings) -> None:
    """Rule 6: a retired setting name fails startup naming the replacement."""
    settings.LISTINGS_PER_PAGE = 12

    with pytest.raises(ImproperlyConfigured, match="QUICKSCALE_LISTINGS_PER_PAGE"):
        apps.get_app_config("quickscale_listings").ready()


def test_startup_check_refuses_every_declared_retired_setting(settings) -> None:
    """Rule 6: every retired name the listings manifest declares fails startup."""
    from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback

    retired_settings = load_module_manifest_with_fallback("listings").retired_settings
    config = apps.get_app_config("quickscale_listings")

    for retired_name in retired_settings:
        setattr(settings, retired_name, "legacy")
        try:
            with pytest.raises(ImproperlyConfigured, match=retired_name):
                config.ready()
        finally:
            delattr(settings, retired_name)
