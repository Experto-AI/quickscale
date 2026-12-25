"""Django app configuration for QuickScale Forms module.

Startup configuration is validated by rule 3's generic settings check,
registered through ``quickscale_core.runtime`` from ``ready()``.
"""

from typing import Any

from django.apps import AppConfig

from quickscale_core.runtime import (
    PersonalDataExclusion,
    PersonalDataField,
    PersonalDataTreatment,
    register_module_checks,
    register_module_settings_check,
)


class QuickscaleFormsConfig(AppConfig):
    """Configuration for QuickScale Forms module"""

    default_auto_field = "django.db.models.BigAutoField"
    name = "quickscale_modules_forms"
    label = "quickscale_forms"
    verbose_name = "QuickScale Forms"

    def personal_data_declarations(
        self,
    ) -> tuple[PersonalDataField | PersonalDataExclusion, ...]:
        """Declare the personal-data rows forms owns (rule 49).

        The form's creator link stays attributed to the disabled account;
        organization-owned form configuration and submission data about
        non-users is excluded with its reason.
        """
        return (
            PersonalDataField(
                app_label=self.label,
                model_name="Form",
                field_name="created_by",
                treatment=PersonalDataTreatment.KEEP_LINK,
                note="Form stays attributed to the deleted user.",
            ),
            PersonalDataExclusion(
                app_label=self.label,
                model_name="Form",
                field_name="description",
                reason="Form configuration owned by the organization; retained as-is.",
            ),
            PersonalDataExclusion(
                app_label=self.label,
                model_name="Form",
                field_name="success_message",
                reason="Form configuration owned by the organization; retained as-is.",
            ),
            PersonalDataExclusion(
                app_label=self.label,
                model_name="Form",
                field_name="notify_emails",
                reason="Organization recipient addresses, not the user's address.",
            ),
            PersonalDataExclusion(
                app_label=self.label,
                model_name="FormSubmission",
                field_name="ip_address",
                reason="Submission data about a non-user; belongs to the organization.",
            ),
        )

    def notification_templates(self) -> dict[str, Any]:
        """Declare forms' own submission template (rules 4, 8, 20).

        The key is ``quickscale_forms.submission`` and the bodies live under
        the module's own ``templates/quickscale_forms/email/``; notifications
        collects the declaration through the shared ``notification_templates``
        capability, so forms' key and bodies stay forms' own.
        """
        from quickscale_modules_notifications.services import (
            NotificationTemplateDefinition,
        )

        return {
            "quickscale_forms.submission": NotificationTemplateDefinition(
                subject_template="quickscale_forms/email/submission_subject.txt",
                text_template="quickscale_forms/email/submission_body.txt",
                html_template="quickscale_forms/email/submission_body.html",
                required_context=frozenset(
                    {"form_title", "submitted_at", "fields", "ip_address", "status"}
                ),
            ),
        }

    def ready(self) -> None:
        # Late import: keep the app config importable while Django is still
        # populating the app registry.
        from quickscale_modules_forms.checks import (
            check_signed_time_token_age_window,
        )

        # Rule 6's retired setting names are declared in module.yml and
        # refused by the generic settings check.  The module check after
        # it covers the signed-time-token age window the declared bounds
        # cannot express (rule 12).
        register_module_settings_check(self, "forms")
        register_module_checks(self, [check_signed_time_token_age_window])
