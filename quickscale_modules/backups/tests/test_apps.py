"""Tests for backups module AppConfig.ready() persistence registration.

Covers:
* ``QuickscaleBackupsConfig.ready()`` registers module-level singleton
  provider instances with the core persistence seam.
* Re-registration of the same singletons is identity-idempotent.
* After ``ready()``, the public API functions delegate through the
  registered providers.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from quickscale_core.dr_engine.persistence import (
    _reset_backup_persistence_for_tests,
    load_default_policy,
    register_backup_persistence,
    resolve_admin_uploaded_restore_artifact,
    save_default_policy,
)
from quickscale_core.dr_engine.primitives import BackupConfigurationError


# ===================================================================
# Fixtures — clean persistence state per test
# ===================================================================


@pytest.fixture
def _reset_persistence_state() -> None:
    """Reset registered providers and restore after the test.

    Request this fixture in tests that need to control registration state
    independent of the bootstrap-ready registration.
    """
    # Reset providers so the test starts with clean state
    _reset_backup_persistence_for_tests()
    yield
    # Restore: re-register by calling ready() again.
    # This is safe because the providers are identity-idempotent.
    from django.apps import apps

    try:
        config = apps.get_app_config("quickscale_backups")
    except LookupError:
        pass
    else:
        config.ready()


# ===================================================================
# ready() registration tests
# ===================================================================


class TestAppConfigReady:
    """Verify that ready() registers providers correctly."""

    def test_ready_registers_providers(
        self, db: None, _reset_persistence_state: None
    ) -> None:
        """ready() registers the persistence providers.

        Uses the app config from Django's registry (which already called
        ready() during setup).  The autouse ``_reset_persistence_state``
        clears state before each test, so we call ready() again to
        verify registration.
        """
        from django.apps import apps

        config = apps.get_app_config("quickscale_backups")
        config.ready()

        # After ready(), the persistence getters should not raise.
        # Since there's no default policy row, load_default_policy will
        # return a settings-built snapshot, but it should not raise
        # BackupConfigurationError.
        snapshot = load_default_policy()
        assert snapshot is not None
        assert snapshot.retention_days > 0

    def test_ready_is_identity_idempotent(
        self, db: None, _reset_persistence_state: None
    ) -> None:
        """Calling ready() twice with the same config is a no-op."""
        from django.apps import apps

        config = apps.get_app_config("quickscale_backups")
        config.ready()

        # Second call should not raise.
        config.ready()

        # Verify state is still valid.
        snapshot = load_default_policy()
        assert snapshot is not None

    def test_resolve_still_fails_when_no_artifact_persistence_configured(
        self, _reset_persistence_state: None
    ) -> None:
        """reset + no ready() → resolve raises BackupConfigurationError."""
        # Since _reset_persistence_state runs before this test, we
        # verify that without ready(), resolve raises.
        with pytest.raises(BackupConfigurationError, match="not configured"):
            resolve_admin_uploaded_restore_artifact(
                checksum_sha256="abc",
                size_bytes=100,
            )


def test_ready_declares_the_purge_authority_check(monkeypatch) -> None:
    """An enabled backups app declares its purge-journal consumer."""
    from django.apps import apps

    declared: list[bool] = []
    monkeypatch.setattr(
        "quickscale_modules_backups.apps.register_purge_authority_check",
        lambda: declared.append(True),
    )

    apps.get_app_config("quickscale_backups").ready()

    assert declared == [True]


def test_ready_skips_the_purge_authority_declaration_when_switched_off(
    settings,
    monkeypatch,
) -> None:
    """A switched-off backups app leaves the location check inert."""
    from django.apps import apps

    settings.QS_BACKUPS_ENABLED = False
    declared: list[bool] = []
    monkeypatch.setattr(
        "quickscale_modules_backups.apps.register_purge_authority_check",
        lambda: declared.append(True),
    )

    apps.get_app_config("quickscale_backups").ready()

    assert declared == []


# ===================================================================
# Registration identity checks (integration-level)
# ===================================================================


class TestRegistrationIdentity:
    """Identity-idempotent and conflict guards through runtime."""

    def test_register_twice_same_instances_is_idempotent(
        self, _reset_persistence_state: None
    ) -> None:
        """Re-registering same provider instances is a no-op."""
        from quickscale_modules_backups.persistence import (
            artifact_persistence,
            policy_persistence,
        )

        # First registration
        register_backup_persistence(artifact_persistence, policy_persistence)

        # Second registration with same instances
        register_backup_persistence(artifact_persistence, policy_persistence)

        # No exception — idempotent.

    def test_register_different_instances_raises(
        self, _reset_persistence_state: None
    ) -> None:
        """Re-registering with different instances fails hard."""
        from quickscale_modules_backups.persistence import (
            artifact_persistence,
            policy_persistence,
        )

        register_backup_persistence(artifact_persistence, policy_persistence)

        with pytest.raises(
            BackupConfigurationError,
            match="already configured with a different provider",
        ):
            register_backup_persistence(MagicMock(), MagicMock())

    def test_save_default_policy_works_after_registration(
        self, db: None, _reset_persistence_state: None
    ) -> None:
        """After registration, save_default_policy succeeds."""
        from quickscale_modules_backups.persistence import (
            artifact_persistence,
            policy_persistence,
        )
        from quickscale_core.dr_engine.primitives import BackupPolicySnapshot

        register_backup_persistence(artifact_persistence, policy_persistence)

        policy = BackupPolicySnapshot(
            retention_days=30,
            naming_prefix="test",
            target_mode="local",
            local_directory="/tmp/test",
            remote_bucket_name="",
            remote_prefix="",
            remote_endpoint_url="",
            remote_region_name="",
            remote_access_key_id_env_var="",
            remote_secret_access_key_env_var="",
            automation_enabled=False,
            schedule="0 3 * * *",
        )
        save_default_policy(policy)
        # No exception means success.


# ===================================================================
# Startup checks — private_remote credentials (rule 35)
# ===================================================================


class TestPrivateRemoteCredentialCheck:
    """The private_remote target mode requires non-empty remote credentials."""

    def test_check_passes_for_local_target(self) -> None:
        """The local target mode needs no remote credentials."""
        from quickscale_modules_backups.checks import check_private_remote_credentials

        assert check_private_remote_credentials() == []

    def test_check_reports_both_empty_credentials(self, settings) -> None:
        """Each empty remote credential is reported by its variable name."""
        import os
        from unittest.mock import patch

        from quickscale_modules_backups.checks import check_private_remote_credentials

        settings.QS_BACKUPS_TARGET_MODE = "private_remote"
        with patch.dict(os.environ, {}, clear=True):
            messages = check_private_remote_credentials()

        assert len(messages) == 2
        text = " ".join(message.msg for message in messages)
        assert "QS_BACKUPS_REMOTE_ACCESS_KEY_ID" in text
        assert "QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY" in text

    def test_check_passes_with_configured_credentials(self, settings) -> None:
        """Configured credentials satisfy the check in private_remote mode."""
        import os
        from unittest.mock import patch

        from quickscale_modules_backups.checks import check_private_remote_credentials

        settings.QS_BACKUPS_TARGET_MODE = "private_remote"
        with patch.dict(
            os.environ,
            {
                "QS_BACKUPS_REMOTE_ACCESS_KEY_ID": "key-id",
                "QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY": "secret-key",
            },
            clear=True,
        ):
            assert check_private_remote_credentials() == []

    def test_check_is_silent_when_the_module_is_switched_off(self, settings) -> None:
        """Rule 1 (D3): a switched-off module has no switched-on feature, so
        its credential requirement does not apply."""
        import os
        from unittest.mock import patch

        from quickscale_modules_backups.checks import check_private_remote_credentials

        settings.QS_BACKUPS_ENABLED = False
        settings.QS_BACKUPS_TARGET_MODE = "private_remote"
        with patch.dict(os.environ, {}, clear=True):
            assert check_private_remote_credentials() == []

    def test_missing_credentials_fail_check_migrate_and_runserver(
        self, settings
    ) -> None:
        """The registered check fails check, migrate, and runserver alike."""
        import os
        from unittest.mock import patch

        from django.core.management import call_command
        from django.core.management.base import SystemCheckError
        from django.core.management.commands import migrate, runserver

        settings.QS_BACKUPS_TARGET_MODE = "private_remote"
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(SystemCheckError, match="private_remote"):
                call_command("check")
            with pytest.raises(SystemCheckError, match="private_remote"):
                migrate.Command().check()
            with pytest.raises(SystemCheckError, match="private_remote"):
                runserver.Command().check()


def test_startup_check_refuses_a_wrong_typed_setting(settings) -> None:
    """Rule 3: a wrong-typed declared setting fails startup naming the setting."""
    from django.apps import apps
    from django.core.exceptions import ImproperlyConfigured

    settings.QS_BACKUPS_RETENTION_DAYS = "fourteen"

    with pytest.raises(
        ImproperlyConfigured,
        match="QS_BACKUPS_RETENTION_DAYS",
    ):
        apps.get_app_config("quickscale_backups").ready()


def test_ready_refuses_every_formerly_generated_setting(settings) -> None:
    """Rule 6: every setting the previous release generated is refused as retired."""
    from django.apps import apps
    from django.core.exceptions import ImproperlyConfigured

    from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback

    formerly_generated = {
        "QUICKSCALE_BACKUPS_ENABLED",
        "QUICKSCALE_BACKUPS_RETENTION_DAYS",
        "QUICKSCALE_BACKUPS_NAMING_PREFIX",
        "QUICKSCALE_BACKUPS_TARGET_MODE",
        "QUICKSCALE_BACKUPS_LOCAL_DIRECTORY",
        "QUICKSCALE_BACKUPS_REMOTE_BUCKET_NAME",
        "QUICKSCALE_BACKUPS_REMOTE_PREFIX",
        "QUICKSCALE_BACKUPS_REMOTE_ENDPOINT_URL",
        "QUICKSCALE_BACKUPS_REMOTE_REGION_NAME",
        "QUICKSCALE_BACKUPS_REMOTE_ACCESS_KEY_ID_ENV_VAR",
        "QUICKSCALE_BACKUPS_REMOTE_SECRET_ACCESS_KEY_ENV_VAR",
        "QUICKSCALE_BACKUPS_REMOTE_ACCESS_KEY_ID",
        "QUICKSCALE_BACKUPS_REMOTE_SECRET_ACCESS_KEY",
        "QUICKSCALE_BACKUPS_AUTOMATION_ENABLED",
        "QUICKSCALE_BACKUPS_SCHEDULE",
    }
    retired_settings = load_module_manifest_with_fallback("backups").retired_settings
    assert formerly_generated <= set(retired_settings)
    config = apps.get_app_config("quickscale_backups")

    for retired_name in sorted(formerly_generated):
        setattr(settings, retired_name, "legacy")
        try:
            with pytest.raises(ImproperlyConfigured, match=retired_name):
                config.ready()
        finally:
            delattr(settings, retired_name)
