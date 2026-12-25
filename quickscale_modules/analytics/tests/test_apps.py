"""Tests for analytics AppConfig startup behavior."""

from __future__ import annotations

from importlib import import_module
from unittest.mock import patch

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import SystemCheckError
from django.core.management.commands import migrate, runserver
from django.test import override_settings

from quickscale_modules_analytics.apps import QuickscaleAnalyticsConfig
from quickscale_modules_analytics.checks import check_analytics_settings


@patch("quickscale_modules_analytics.apps.configure_analytics_client")
@override_settings(QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key")
def test_ready_configures_analytics_client(
    mock_configure_analytics_client,
) -> None:
    """App startup should delegate to the analytics client configurator."""
    # pytest-django runs tests with DEBUG=False, so the startup check needs a
    # non-empty key before ready() reaches the configurator.
    config = QuickscaleAnalyticsConfig(
        "quickscale_modules_analytics",
        import_module("quickscale_modules_analytics"),
    )

    config.ready()

    mock_configure_analytics_client.assert_called_once_with()


@patch(
    "quickscale_modules_analytics.apps.configure_analytics_client",
    side_effect=RuntimeError("boom"),
)
@override_settings(QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key")
def test_ready_never_raises_when_configuration_fails(
    mock_configure_analytics_client,
) -> None:
    """Unexpected startup exceptions must not block Django app loading."""
    config = QuickscaleAnalyticsConfig(
        "quickscale_modules_analytics",
        import_module("quickscale_modules_analytics"),
    )

    config.ready()

    mock_configure_analytics_client.assert_called_once_with()


@override_settings()  # clear QS_ANALYTICS_ENABLED from overrides
def test_ready_raises_improperly_configured_when_enabled_setting_missing(
    settings,
) -> None:
    """Missing QS_ANALYTICS_ENABLED must raise at startup."""
    # Ensure the setting is not present
    del settings.QS_ANALYTICS_ENABLED

    config = QuickscaleAnalyticsConfig(
        "quickscale_modules_analytics",
        import_module("quickscale_modules_analytics"),
    )

    with pytest.raises(
        ImproperlyConfigured,
        match="QS_ANALYTICS_ENABLED",
    ):
        config.ready()


@patch("quickscale_modules_analytics.apps.configure_analytics_client")
def test_ready_refuses_string_enabled_flag(
    mock_configure_analytics_client, settings
) -> None:
    """A quoted Analytics flag refuses startup before configuring the client."""
    settings.QS_ANALYTICS_ENABLED = "false"
    config = QuickscaleAnalyticsConfig(
        "quickscale_modules_analytics",
        import_module("quickscale_modules_analytics"),
    )

    with pytest.raises(ImproperlyConfigured, match="QS_ANALYTICS_ENABLED"):
        config.ready()

    mock_configure_analytics_client.assert_not_called()


@patch("quickscale_modules_analytics.apps.configure_analytics_client")
def test_ready_refuses_unsupported_provider(
    mock_configure_analytics_client, settings
) -> None:
    """Rule 3: a provider outside the manifest's choices refuses startup."""
    settings.QS_ANALYTICS_PROVIDER = "plausible"
    config = QuickscaleAnalyticsConfig(
        "quickscale_modules_analytics",
        import_module("quickscale_modules_analytics"),
    )

    with pytest.raises(
        ImproperlyConfigured,
        match="QS_ANALYTICS_PROVIDER",
    ):
        config.ready()

    mock_configure_analytics_client.assert_not_called()


def test_check_reports_empty_api_key_for_live_analytics(settings) -> None:
    """Analytics without the DEBUG exclusion needs a non-empty PostHog key."""
    settings.DEBUG = False
    settings.QS_ANALYTICS_EXCLUDE_DEBUG = False
    settings.QS_ANALYTICS_POSTHOG_API_KEY = ""

    messages = check_analytics_settings()

    assert messages
    assert "POSTHOG_API_KEY" in messages[0].msg


@pytest.mark.parametrize(
    "malformed_host",
    [
        "",
        "not-a-url",
        "https://:443",
        "ftp://example.com",
        "https://example.com:bad",
        "https://example.com:0",
        "https://example.com:65536",
        "https://user@example.com",
        "https://example.com/ingest",
        "https://example.com?region=eu",
        "https://us.posthog.com",
        "https://eu.i.posthog.com:8443",
    ],
)
def test_check_reports_malformed_posthog_host(settings, malformed_host) -> None:
    """A host that is not an absolute http(s) URL with a hostname is invalid."""
    settings.DEBUG = False
    settings.QS_ANALYTICS_EXCLUDE_DEBUG = False
    settings.QS_ANALYTICS_POSTHOG_HOST = malformed_host
    settings.QS_ANALYTICS_POSTHOG_API_KEY = "test-posthog-key"

    messages = check_analytics_settings()

    assert messages
    assert "QS_ANALYTICS_POSTHOG_HOST" in messages[0].msg


def test_check_skips_empty_api_key_when_debug_excluded(settings) -> None:
    """A DEBUG-excluded runtime never resolves the key, so it is not required."""
    settings.DEBUG = True
    settings.QS_ANALYTICS_EXCLUDE_DEBUG = True
    settings.QS_ANALYTICS_POSTHOG_API_KEY = ""

    assert check_analytics_settings() == []


@pytest.mark.django_db
@override_settings()
def test_missing_enabled_setting_fails_check_migrate_and_runserver(settings) -> None:
    """The registered check fails check, migrate, and runserver alike."""
    del settings.QS_ANALYTICS_ENABLED

    with pytest.raises(SystemCheckError, match="QS_ANALYTICS_ENABLED"):
        call_command("check")
    with pytest.raises(SystemCheckError, match="QS_ANALYTICS_ENABLED"):
        migrate.Command().check()
    with pytest.raises(SystemCheckError, match="QS_ANALYTICS_ENABLED"):
        runserver.Command().check()


def test_ready_refuses_every_declared_retired_setting(settings) -> None:
    """Rule 6: every retired name the analytics manifest declares fails startup."""
    from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback

    retired_settings = load_module_manifest_with_fallback("analytics").retired_settings
    config = QuickscaleAnalyticsConfig(
        "quickscale_modules_analytics",
        import_module("quickscale_modules_analytics"),
    )

    for retired_name in retired_settings:
        setattr(settings, retired_name, "legacy")
        try:
            with pytest.raises(ImproperlyConfigured, match=retired_name):
                config.ready()
        finally:
            delattr(settings, retired_name)
