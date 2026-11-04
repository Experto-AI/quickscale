"""Django app configuration for QuickScale blog module"""

from typing import Any

from django.apps import AppConfig

from quickscale_core.runtime import (
    PersonalDataExclusion,
    PersonalDataField,
    PersonalDataTreatment,
    register_module_checks,
    register_module_settings_check,
)
from quickscale_modules_orgs.removal import (
    OrganizationRemovalObligation,
    RemovalAction,
)

#: Blog's own removal-obligation names (Module Conventions rule 2/33).
BLOG_PERSONAL_DATA = "quickscale_blog:personal-data"
BLOG_ORGANIZATION_MEDIA = "quickscale_blog:organization-media"


class QuickscaleBlogConfig(AppConfig):
    """Configuration for QuickScale blog module"""

    default_auto_field = "django.db.models.BigAutoField"
    name = "quickscale_modules_blog"
    label = "quickscale_blog"
    verbose_name = "QuickScale Blog"

    #: Display prefix for the module's models in organization-removal summaries.
    removal_label_prefix = "Blog"

    def removal_obligations(self) -> tuple[OrganizationRemovalObligation, ...]:
        """Declare blog's own organization-removal obligations.

        The author profile's personal data is the anonymize obligation: the
        person's posts and uploaded media belong to the organization and stay
        attributed to the disabled account, so only the profile fields are
        scrubbed.  An organization purge deletes the organization-owned post
        and media-asset objects under blog's owned prefix; the avatar is
        user-owned and stays on the account-deletion path.
        """
        return (
            OrganizationRemovalObligation(
                name=BLOG_PERSONAL_DATA,
                purge_action=RemovalAction.SKIP,
                anonymize_action=RemovalAction.ANONYMIZE,
            ),
            OrganizationRemovalObligation(
                name=BLOG_ORGANIZATION_MEDIA,
                purge_action=RemovalAction.DELETE_FILE,
                anonymize_action=RemovalAction.SKIP,
                purge_executor=self.delete_organization_media,
                anonymize_skip_reason=(
                    "Account deletion retains the organization's media objects."
                ),
            ),
        )

    def delete_organization_media(self, organization_id: Any) -> None:
        """Delete blog's objects under the organization's media prefix.

        This is the executor for the ``quickscale_blog:organization-media``
        obligation: the purge boundary calls it after the row transaction
        commits, and a failed deletion is retried through the purge tombstone.
        """
        from quickscale_modules_blog import _media_deletion

        _media_deletion.delete_organization_media(organization_id)

    def anonymize_account(
        self,
        user: Any,
        original_email: str,
        original_name: str,
        original_username: str,
        *,
        email_verified: bool,
    ) -> None:
        """Clear the author profile as blog's declared ``ANONYMIZE`` executor."""
        from quickscale_modules_blog import _anonymization

        _anonymization.anonymize_account(
            user,
            original_email,
            original_name,
            original_username,
            email_verified=email_verified,
        )

    def anonymize_handlers(self) -> tuple[Any, ...]:
        """Declare blog's account-anonymization handler (rule 4).

        The anonymize boundary collects every installed app's declared handler
        through the shared core helper and runs them in one transaction; blog
        declares its own app config as its handler.
        """
        return (self,)

    def personal_data_declarations(
        self,
    ) -> tuple[PersonalDataField | PersonalDataExclusion, ...]:
        """Declare the personal-data rows blog owns (rule 49).

        The profile's user link is retained while its bio and stored avatar are
        cleared; posts and uploaded media belong to the organization and stay
        attributed to the disabled account.  Organization editorial content and
        organization-owned media files are excluded with their reasons.
        """
        return (
            PersonalDataField(
                app_label=self.label,
                model_name="AuthorProfile",
                field_name="user",
                treatment=PersonalDataTreatment.KEEP_LINK,
                note="Profile row stays; its bio and avatar are cleared.",
            ),
            PersonalDataField(
                app_label=self.label,
                model_name="AuthorProfile",
                field_name="bio",
                treatment=PersonalDataTreatment.SCRUB,
                note="Blanked.",
            ),
            PersonalDataField(
                app_label=self.label,
                model_name="AuthorProfile",
                field_name="avatar",
                treatment=PersonalDataTreatment.DELETE_FILE,
                note="Stored file deleted on commit and the field cleared.",
            ),
            PersonalDataField(
                app_label=self.label,
                model_name="Post",
                field_name="author",
                treatment=PersonalDataTreatment.KEEP_LINK,
                note="Post stays attributed to the deleted user.",
            ),
            PersonalDataField(
                app_label=self.label,
                model_name="BlogMediaAsset",
                field_name="uploaded_by",
                treatment=PersonalDataTreatment.KEEP_LINK,
                note="Media stays attributed to the deleted user.",
            ),
            PersonalDataExclusion(
                app_label=self.label,
                model_name="Post",
                field_name="content",
                reason="Organization editorial content authored by the user; retained as-is.",
            ),
            PersonalDataExclusion(
                app_label=self.label,
                model_name="Post",
                field_name="excerpt",
                reason="Organization editorial content authored by the user; retained as-is.",
            ),
            PersonalDataExclusion(
                app_label=self.label,
                model_name="Post",
                field_name="featured_image",
                reason="Organization-owned post image; retained as-is.",
            ),
            PersonalDataExclusion(
                app_label=self.label,
                model_name="BlogMediaAsset",
                field_name="file",
                reason="Organization-owned media file; retained as-is.",
            ),
        )

    def ready(self) -> None:
        """Run the blog startup checks through the shared helpers."""
        # Late import: keep the app config importable while Django is still
        # populating the app registry.
        from quickscale_modules_blog.checks import check_media_url

        # Rule 3 first: a missing or invalid declared setting — and any
        # retired setting name the manifest declares — is reported by the
        # generic check before the runtime check reads a setting.
        register_module_settings_check(self, "blog")
        register_module_checks(self, [check_media_url])
