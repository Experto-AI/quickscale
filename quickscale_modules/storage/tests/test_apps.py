"""Tests for the storage AppConfig startup behavior."""

from __future__ import annotations

import pytest
from django.core.management import call_command
from django.core.management.base import SystemCheckError
from django.core.management.commands import migrate, runserver

from quickscale_modules_storage.checks import check_vendor_secrets


def test_local_backend_needs_no_credentials(settings) -> None:
    """Local storage needs no vendor credentials."""
    settings.QS_STORAGE_BACKEND = "local"

    assert check_vendor_secrets() == []


def test_s3_backend_reports_a_half_configured_pair(settings) -> None:
    """An s3-compatible backend with only one credential set is invalid."""
    settings.QS_STORAGE_BACKEND = "s3"
    settings.AWS_ACCESS_KEY_ID = "key-id"
    settings.AWS_SECRET_ACCESS_KEY = ""

    messages = check_vendor_secrets()

    assert messages
    assert "AWS_SECRET_ACCESS_KEY" in messages[0].msg


def test_switched_off_module_skips_the_vendor_check(settings) -> None:
    """Rule 1 (D3): a switched-off module has no switched-on feature, so a
    half-configured credential pair is not reported while it is off."""
    settings.QS_STORAGE_ENABLED = False
    settings.QS_STORAGE_BACKEND = "s3"
    settings.AWS_ACCESS_KEY_ID = "key-id"
    settings.AWS_SECRET_ACCESS_KEY = ""

    assert check_vendor_secrets() == []


def test_s3_backend_reports_a_missing_projected_credential(settings) -> None:
    """A projected credential missing entirely is reported, not skipped."""
    settings.QS_STORAGE_BACKEND = "s3"
    del settings.AWS_SECRET_ACCESS_KEY

    messages = check_vendor_secrets()

    assert messages
    assert "AWS_SECRET_ACCESS_KEY" in messages[0].msg


def test_s3_backend_without_credentials_uses_the_default_chain(settings) -> None:
    """Both credentials empty defer to boto3's default credential chain."""
    settings.QS_STORAGE_BACKEND = "s3"
    settings.AWS_ACCESS_KEY_ID = ""
    settings.AWS_SECRET_ACCESS_KEY = ""

    assert check_vendor_secrets() == []


def test_s3_backend_passes_with_credentials(settings) -> None:
    """Configured credentials satisfy the check for an s3-compatible backend."""
    settings.QS_STORAGE_BACKEND = "r2"
    settings.AWS_ACCESS_KEY_ID = "key-id"
    settings.AWS_SECRET_ACCESS_KEY = "secret-key"

    assert check_vendor_secrets() == []


def test_missing_backend_setting_fails_startup(settings) -> None:
    """Rule 3: the generic settings check refuses a missing declared setting."""
    from django.apps import apps
    from django.core.exceptions import ImproperlyConfigured

    del settings.QS_STORAGE_BACKEND

    with pytest.raises(ImproperlyConfigured, match="QS_STORAGE_BACKEND"):
        apps.get_app_config("quickscale_storage").ready()


def test_quoted_enabled_flag_fails_startup(settings) -> None:
    """A configured string is not a valid Storage enabled flag."""
    from django.apps import apps
    from django.core.exceptions import ImproperlyConfigured

    settings.QS_STORAGE_ENABLED = "False"

    with pytest.raises(ImproperlyConfigured, match="QS_STORAGE_ENABLED"):
        apps.get_app_config("quickscale_storage").ready()


@pytest.mark.parametrize("value", [True, False])
def test_retired_private_media_setting_is_refused(settings, value) -> None:
    """Rule 6: a retired projected setting is refused at startup by name."""
    from django.apps import apps
    from django.core.exceptions import ImproperlyConfigured

    settings.QUICKSCALE_STORAGE_PRIVATE_MEDIA_ENABLED = value

    with pytest.raises(
        ImproperlyConfigured, match="QUICKSCALE_STORAGE_PRIVATE_MEDIA_ENABLED"
    ):
        apps.get_app_config("quickscale_storage").ready()


def test_missing_credentials_fail_check_migrate_and_runserver(settings) -> None:
    """The registered check fails check, migrate, and runserver alike."""
    settings.QS_STORAGE_BACKEND = "s3"
    settings.AWS_ACCESS_KEY_ID = "key-id"
    settings.AWS_SECRET_ACCESS_KEY = ""

    with pytest.raises(SystemCheckError, match="AWS_SECRET_ACCESS_KEY"):
        call_command("check")
    with pytest.raises(SystemCheckError, match="AWS_SECRET_ACCESS_KEY"):
        migrate.Command().check()
    with pytest.raises(SystemCheckError, match="AWS_SECRET_ACCESS_KEY"):
        runserver.Command().check()


def test_ready_refuses_every_declared_retired_setting(settings) -> None:
    """Rule 6: every retired name the storage manifest declares fails startup."""
    from django.apps import apps
    from django.core.exceptions import ImproperlyConfigured

    from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback

    retired_settings = load_module_manifest_with_fallback("storage").retired_settings

    for retired_name in retired_settings:
        setattr(settings, retired_name, "legacy")
        try:
            with pytest.raises(ImproperlyConfigured, match=retired_name):
                apps.get_app_config("quickscale_storage").ready()
        finally:
            delattr(settings, retired_name)
