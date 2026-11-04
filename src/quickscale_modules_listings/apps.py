"""Django app configuration for QuickScale listings module"""

from typing import Any

from django.apps import AppConfig

from quickscale_core.runtime import (
    PersonalDataExclusion,
    register_module_settings_check,
)
from quickscale_modules_orgs.removal import (
    OrganizationRemovalObligation,
    RemovalAction,
)

#: Listings' own removal-obligation name (Module Conventions rule 2/33).
LISTINGS_ORGANIZATION_MEDIA = "quickscale_listings:organization-media"


class QuickscaleListingsConfig(AppConfig):
    """Configuration for QuickScale listings module"""

    default_auto_field = "django.db.models.BigAutoField"
    name = "quickscale_modules_listings"
    label = "quickscale_listings"
    verbose_name = "QuickScale Listings"

    def removal_obligations(self) -> tuple[OrganizationRemovalObligation, ...]:
        """Declare listings' organization-owned media obligation.

        Listings carry no user link of their own, so the featured images are an
        organization-owned store: the purge deletes their objects under the
        listings media prefix, and account deletion retains them.
        """
        return (
            OrganizationRemovalObligation(
                name=LISTINGS_ORGANIZATION_MEDIA,
                purge_action=RemovalAction.DELETE_FILE,
                anonymize_action=RemovalAction.SKIP,
                purge_executor=self.delete_organization_media,
                anonymize_skip_reason=(
                    "Account deletion retains the organization's listing images."
                ),
            ),
        )

    def delete_organization_media(self, organization_id: Any) -> None:
        """Delete listings' objects under the organization's media prefix.

        This is the executor for the ``quickscale_listings:organization-media``
        obligation: the purge boundary calls it after the row transaction
        commits, and a failed deletion is retried through the purge tombstone.
        """
        from quickscale_modules_listings import _media_deletion

        _media_deletion.delete_organization_media(organization_id)

    def personal_data_declarations(
        self,
    ) -> tuple[PersonalDataExclusion, ...]:
        """Declare the personal-data rows listings owns (rule 49).

        Listings carry no user link of their own; the one candidate field is
        the organization-owned listing image, excluded with its reason.
        """
        return (
            PersonalDataExclusion(
                app_label=self.label,
                model_name="Listing",
                field_name="featured_image",
                reason="Organization-owned listing image; retained as-is.",
            ),
        )

    def ready(self) -> None:
        """Register rule 3's generic settings check for this module."""
        # Rule 6's retired setting names are declared in module.yml and
        # refused by the generic settings check.
        register_module_settings_check(self, "listings")
