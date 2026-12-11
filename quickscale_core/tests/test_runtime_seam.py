"""Contract tests for the server-side module inventory.

The retired React shell read a client-side seam.  With every page rendered by
Django, the generated context processor resolves the installed-and-enabled
module list from the shipped inventory and the live settings instead.  These
tests hold that inventory and resolution in place, including the controls
proving a switched-off or absent module resolves ``false``.
"""

from __future__ import annotations

import types
from typing import Any

from quickscale_core.contracts.module_catalog import MODULE_CATALOG
from quickscale_core.runtime.seam import (
    module_enabled_setting,
    seam_module_flags,
    seam_modules,
)


def _settings(**attributes: Any) -> types.SimpleNamespace:
    """Return a settings-like object with the given attributes."""
    return types.SimpleNamespace(**attributes)


class TestSeamInventory:
    """The module list reports the shipped inventory, minus its exclusion."""

    def test_seam_modules_cover_the_catalog_minus_orgs(self) -> None:
        catalogue = {entry.name for entry in MODULE_CATALOG}
        seam_names = {module.name for module in seam_modules()}

        assert seam_names == catalogue - {"orgs"}

    def test_seam_module_shapes(self) -> None:
        modules = {module.name: module for module in seam_modules()}

        assert modules["auth"].app_label == "quickscale_modules_auth"
        assert modules["auth"].enabled_setting == "QS_AUTH_ENABLED"
        assert modules["notifications"].app_label == "quickscale_modules_notifications"
        assert modules["notifications"].enabled_setting == ("QS_NOTIFICATIONS_ENABLED")

    def test_enabled_setting_follows_the_module_manifest(self) -> None:
        """The list reads each module's declared name, so a rename needs no map."""
        assert module_enabled_setting("billing") == "QS_BILLING_ENABLED"
        assert module_enabled_setting("social") == "QS_SOCIAL_ENABLED"
        assert module_enabled_setting("notifications") == "QS_NOTIFICATIONS_ENABLED"
        assert module_enabled_setting("crm") == "QS_CRM_ENABLED"
        assert module_enabled_setting("analytics") == "QS_ANALYTICS_ENABLED"
        assert module_enabled_setting("forms") == "QS_FORMS_ENABLED"
        assert module_enabled_setting("storage") == "QS_STORAGE_ENABLED"
        assert module_enabled_setting("backups") == "QS_BACKUPS_ENABLED"


class TestSeamResolution:
    """Flags follow installed-and-enabled, with absent modules false."""

    def test_flags_require_installed_and_enabled(self) -> None:
        settings_obj = _settings(
            INSTALLED_APPS=["quickscale_modules_auth", "quickscale_modules_crm"],
            QS_AUTH_ENABLED=True,
            # Installed but switched off: the flag must be false.
            QS_CRM_ENABLED=False,
        )

        flags = seam_module_flags(settings_obj)

        assert flags["auth"] is True
        assert flags["crm"] is False
        # Absent from INSTALLED_APPS: the flag is false.
        assert flags["blog"] is False
        # orgs never carries a modules flag.
        assert "orgs" not in flags

    def test_flag_false_when_enabled_setting_is_absent(self) -> None:
        settings_obj = _settings(INSTALLED_APPS=["quickscale_modules_storage"])

        flags = seam_module_flags(settings_obj)

        assert flags["storage"] is False
