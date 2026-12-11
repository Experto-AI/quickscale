"""Django application configuration for the purge-replay acceptance fixture.

The organizations suite installs this app so the restore preflight's plan and
the isolated replay executor discovery see a newly installed app's
``DELETE_FILE`` obligation without a hand-list.  It owns no models and is not
shipped; it only deletes objects under its own segment of an organization's
media prefix.
"""

from __future__ import annotations

from typing import Any

from django.apps import AppConfig

from quickscale_modules_orgs.removal import (
    OrganizationRemovalObligation,
    RemovalAction,
)

#: The obligation a newly installed app contributes to the discovered plan.
MEDIA_OBLIGATION_NAME = "media_obligation_app:organization-media"

#: The module segment the executor owns under ``org/<organization-hex>/``.
MEDIA_OBLIGATION_SEGMENT = "obligation"


class MediaObligationAppConfig(AppConfig):
    """Declare one project-owned file-delete obligation for acceptance tests."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "tests.media_obligation_app"
    label = "media_obligation_app"

    def removal_obligations(self) -> tuple[OrganizationRemovalObligation, ...]:
        """Return the app's one organization-media obligation."""
        return (
            OrganizationRemovalObligation(
                name=MEDIA_OBLIGATION_NAME,
                purge_action=RemovalAction.DELETE_FILE,
                anonymize_action=RemovalAction.SKIP,
                anonymize_skip_reason=(
                    "Account deletion retains the organization's media objects."
                ),
                purge_executor=self.delete_organization_media,
            ),
        )

    def delete_organization_media(self, organization_id: Any) -> None:
        """Delete only this app's objects under the organization prefix.

        The executor is idempotent: storage returns zero when the module's
        prefix is already absent, so a replay retry repeats it safely.
        """
        from quickscale_modules_storage import services as storage_services

        storage_services.delete_organization_media(
            organization_id,
            module_name=MEDIA_OBLIGATION_SEGMENT,
        )
