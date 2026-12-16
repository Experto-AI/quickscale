"""Tests for notifications AppConfig startup behavior.

Fail-hard notifications module settings: require explicit
``QS_NOTIFICATIONS_ENABLED`` and
``QS_NOTIFICATIONS_PROVIDER`` at startup instead of silently
defaulting them.
"""

from importlib import import_module
from typing import Any

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured

from quickscale_modules_notifications.apps import QuickscaleNotificationsConfig
from quickscale_modules_notifications.checks import check_vendor_secrets
from quickscale_modules_notifications.services import NotificationSettingsSnapshot


def _build_config() -> QuickscaleNotificationsConfig:
    return QuickscaleNotificationsConfig(
        "quickscale_modules_notifications",
        import_module("quickscale_modules_notifications"),
    )


def test_app_config_is_registered() -> None:
    config = apps.get_app_config("quickscale_notifications")

    assert config.name == "quickscale_modules_notifications"
    assert config.verbose_name == "QuickScale Notifications"


def test_app_config_ready_is_safe_to_call() -> None:
    _build_config().ready()


@pytest.mark.parametrize(
    "setting_name",
    [
        "QS_NOTIFICATIONS_ENABLED",
        "QS_NOTIFICATIONS_SENDER_NAME",
    ],
)
def test_ready_raises_when_required_notification_setting_missing(
    settings: Any,
    setting_name: str,
) -> None:
    delattr(settings, setting_name)

    with pytest.raises(ImproperlyConfigured, match=setting_name):
        _build_config().ready()


@pytest.mark.parametrize(
    "setting_name",
    [
        "QS_NOTIFICATIONS_ENABLED",
        "QS_NOTIFICATIONS_SENDER_NAME",
    ],
)
def test_snapshot_from_settings_reads_declared_settings_directly(
    settings: Any,
    setting_name: str,
) -> None:
    """Rule 3: a missing declared setting raises instead of defaulting."""
    delattr(settings, setting_name)

    with pytest.raises(AttributeError):
        NotificationSettingsSnapshot.from_settings()


def test_snapshot_from_settings_uses_explicit_runtime_values(settings: Any) -> None:
    settings.QS_NOTIFICATIONS_ENABLED = False
    settings.QS_NOTIFICATIONS_PROVIDER = "resend"
    settings.QS_NOTIFICATIONS_SENDER_NAME = "Ops Alerts"
    settings.QS_NOTIFICATIONS_SENDER_EMAIL = "ops@example.com"
    settings.QS_NOTIFICATIONS_RESEND_DOMAIN = "mg.example.com"
    settings.QS_NOTIFICATIONS_RESEND_API_KEY_ENV_VAR = "OPS_RESEND_API_KEY"
    settings.QS_NOTIFICATIONS_WEBHOOK_SECRET_ENV_VAR = "OPS_RESEND_WEBHOOK"
    settings.QS_NOTIFICATIONS_DEFAULT_TAGS = ["ops", "alerts"]
    settings.QS_NOTIFICATIONS_ALLOWED_TAGS = ["ops", "alerts", "billing"]
    settings.QS_NOTIFICATIONS_WEBHOOK_TTL_SECONDS = 600
    settings.EMAIL_BACKEND = "anymail.backends.resend.EmailBackend"

    snapshot = NotificationSettingsSnapshot.from_settings()

    # This tests settings reads only; the overridden backend is not exercised.
    assert snapshot.enabled is False
    assert snapshot.provider_name == "resend"
    assert snapshot.sender_name == "Ops Alerts"
    assert snapshot.sender_email == "ops@example.com"
    assert snapshot.resend_domain == "mg.example.com"
    assert snapshot.resend_api_key_env_var == "OPS_RESEND_API_KEY"
    assert snapshot.webhook_secret_env_var == "OPS_RESEND_WEBHOOK"
    assert snapshot.email_backend == "anymail.backends.resend.EmailBackend"
    # Rule 42: scalar fields are direct reads; list settings become the
    # immutable tuple copies the annotated fields declare.
    assert snapshot.default_tags == ("ops", "alerts")
    assert type(snapshot.default_tags) is tuple
    assert snapshot.allowed_tags == ("ops", "alerts", "billing")
    assert snapshot.webhook_ttl_seconds == 600
    assert type(snapshot.webhook_ttl_seconds) is int


def test_snapshot_from_settings_does_not_coerce_wrong_typed_values(
    settings: Any,
) -> None:
    """Rule 42: startup validation refuses wrong types; the snapshot never coerces."""
    settings.QS_NOTIFICATIONS_ENABLED = "false"
    settings.QS_NOTIFICATIONS_PROVIDER = 123
    settings.QS_NOTIFICATIONS_WEBHOOK_TTL_SECONDS = "300"

    snapshot = NotificationSettingsSnapshot.from_settings()

    assert snapshot.enabled == "false"
    assert snapshot.provider_name == 123
    assert snapshot.webhook_ttl_seconds == "300"


def test_ready_tolerates_non_string_email_backend(settings: Any) -> None:
    """EMAIL_BACKEND is Django-owned and unvalidated: str() normalizes it at the boundary."""
    settings.QS_NOTIFICATIONS_ENABLED = True
    settings.QS_NOTIFICATIONS_WEBHOOK_SECRET = "whsec_YWFhYWFhYWFhYWFhYWFhYQ=="
    settings.EMAIL_BACKEND = None

    _build_config().ready()

    snapshot = NotificationSettingsSnapshot.from_settings()
    assert snapshot.email_backend == "None"
    assert snapshot.live_delivery_enabled() is False


def test_ready_raises_when_provider_missing(settings: Any) -> None:
    """The declared provider setting is enforced by the generic settings check."""
    delattr(settings, "QS_NOTIFICATIONS_PROVIDER")

    with pytest.raises(
        ImproperlyConfigured,
        match="QS_NOTIFICATIONS_PROVIDER",
    ):
        _build_config().ready()


def test_vendor_secret_check_reports_empty_webhook_secret(settings: Any) -> None:
    """An enabled notifications runtime needs its webhook signing secret."""
    settings.QS_NOTIFICATIONS_ENABLED = True
    settings.QS_NOTIFICATIONS_WEBHOOK_SECRET = ""

    messages = check_vendor_secrets()

    text = " ".join(message.msg for message in messages)
    assert "QS_NOTIFICATIONS_WEBHOOK_SECRET" in text


@pytest.mark.parametrize(
    "secret",
    [
        "test-webhook-secret",  # no `whsec_` prefix; also invalid base64
        "YWFhYWFhYWFhYWFhYWFhYQ==",  # no `whsec_` prefix; valid base64
        "whsec_not base64!!",  # prefix present, remainder is not base64
        "whsec_",  # prefix present, decodes to an empty HMAC key
    ],
)
def test_vendor_secret_check_reports_malformed_webhook_secret(
    settings: Any, secret: str
) -> None:
    """E003 refuses a secret the webhook endpoint's contract does not accept."""
    settings.QS_NOTIFICATIONS_ENABLED = True
    settings.QS_NOTIFICATIONS_WEBHOOK_SECRET = secret

    messages = check_vendor_secrets()

    assert [message.id for message in messages] == ["quickscale_notifications.E003"]
    assert "whsec_" in str(messages[0].msg)


def test_ready_refuses_unprefixed_webhook_secret(settings: Any) -> None:
    """The eager AppConfig.ready() pass refuses a valid-base64 unprefixed secret."""
    settings.QS_NOTIFICATIONS_ENABLED = True
    settings.QS_NOTIFICATIONS_WEBHOOK_SECRET = "YWFhYWFhYWFhYWFhYWFhYQ=="

    with pytest.raises(ImproperlyConfigured, match="quickscale_notifications.E003"):
        _build_config().ready()


def test_vendor_secret_check_accepts_svix_shaped_webhook_secret(settings: Any) -> None:
    """A `whsec_` secret whose remainder is non-empty base64 passes the check."""
    settings.QS_NOTIFICATIONS_ENABLED = True
    settings.QS_NOTIFICATIONS_WEBHOOK_SECRET = "whsec_YWFhYWFhYWFhYWFhYWFhYQ=="

    assert check_vendor_secrets() == []


def test_vendor_secret_check_reports_empty_resend_key_for_live_backend(
    settings: Any,
) -> None:
    """Live Resend delivery needs the Resend API key."""
    settings.QS_NOTIFICATIONS_ENABLED = True
    settings.EMAIL_BACKEND = "anymail.backends.resend.EmailBackend"
    settings.QS_NOTIFICATIONS_WEBHOOK_SECRET = "whsec_test"
    settings.QS_NOTIFICATIONS_RESEND_API_KEY = ""

    messages = check_vendor_secrets()

    assert messages
    assert "RESEND_API_KEY" in messages[0].msg


def test_vendor_secret_check_passes_when_disabled(settings: Any) -> None:
    """A disabled notifications runtime needs no vendor secrets.

    The exemption holds even when the configured backend string names the
    live Resend backend: with the switch off, neither the webhook secret
    nor the Resend API key is required at startup.
    """
    settings.QS_NOTIFICATIONS_ENABLED = False
    settings.QS_NOTIFICATIONS_WEBHOOK_SECRET = ""
    settings.QS_NOTIFICATIONS_RESEND_API_KEY = ""
    settings.EMAIL_BACKEND = "anymail.backends.resend.EmailBackend"

    assert check_vendor_secrets() == []


@pytest.mark.django_db
def test_missing_setting_fails_check_migrate_and_runserver(settings: Any) -> None:
    """The registered check fails check, migrate, and runserver alike."""
    from django.core.management import call_command
    from django.core.management.base import SystemCheckError
    from django.core.management.commands import migrate, runserver

    delattr(settings, "QS_NOTIFICATIONS_ENABLED")

    with pytest.raises(SystemCheckError, match="QS_NOTIFICATIONS_ENABLED"):
        call_command("check")
    with pytest.raises(SystemCheckError, match="QS_NOTIFICATIONS_ENABLED"):
        migrate.Command().check()
    with pytest.raises(SystemCheckError, match="QS_NOTIFICATIONS_ENABLED"):
        runserver.Command().check()
