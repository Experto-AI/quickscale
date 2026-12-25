"""Data models for QuickScale Forms module"""

import time
import uuid
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import models

from quickscale_modules_orgs.models import TenantModel

HONEYPOT_FIELD_NAME = "_hp_name"
TIME_TOKEN_FIELD_NAME = "_time_token"  # noqa: S105 - submitted field name, not a credential
NON_FIELD_SUBMISSION_KEYS = frozenset({HONEYPOT_FIELD_NAME, TIME_TOKEN_FIELD_NAME})


def get_default_form_data_retention_days() -> int:
    """Return the declared retention window for new forms.

    Rule 3: the startup check has validated ``QS_FORMS_RETENTION_DAYS``
    against the manifest schema, so the value is read directly.
    """
    return settings.QS_FORMS_RETENTION_DAYS


def is_form_spam_protection_enabled(form: "Form") -> bool:
    """Return whether honeypot handling is active for the given form.

    Rule 3: the startup check has validated ``QS_FORMS_SPAM_PROTECTION_ENABLED`` against
    the manifest schema, so the value is read directly.
    """
    return bool(
        settings.QS_FORMS_SPAM_PROTECTION_ENABLED and form.spam_protection_enabled
    )


def is_form_signed_time_token_enabled(form: "Form") -> bool:
    """Return whether signed time-token handling is active for the given form.

    Rule 3: the startup check has validated
    ``QS_FORMS_SIGNED_TIME_TOKEN_ENABLED`` against the manifest schema, so
    the value is read directly.
    """
    return bool(
        settings.QS_FORMS_SIGNED_TIME_TOKEN_ENABLED and form.signed_time_token_enabled
    )


def _now_seconds() -> float:
    """Return the current epoch time in seconds; the token clock's single read site."""
    return time.time()


def _signed_time_token_salt(form: "Form") -> str:
    """Return the signing salt binding a token to its form and organization."""
    return f"quickscale_forms.signed_time_token:{form.pk}:{form.organization_id}"


def issue_signed_time_token(form: "Form") -> str:
    """Return a signed token carrying its issue time for *form*.

    The payload binds the form and its organization; the salt binds the
    signature to the same pair, so a token issued for another form or
    organization never verifies here.
    """
    payload = {
        "form_id": form.pk,
        "organization_id": str(form.organization_id),
        "issued_at": _now_seconds(),
    }
    return signing.dumps(payload, salt=_signed_time_token_salt(form))


def signed_time_token_is_valid(form: "Form", token: object) -> bool:
    """Return whether *token* is a genuine in-window token for *form*.

    A missing, malformed, forged, other-form, or other-organization token
    is invalid, as is one younger than the configured minimum age or older
    than the configured maximum age.  The startup check has validated both
    age settings against the manifest schema, so they are read directly
    (rule 3); a minimum at or above the maximum admits at most the single
    exact-boundary age, and the startup check refuses that pair first.
    """
    if not isinstance(token, str) or not token:
        return False
    try:
        payload = signing.loads(token, salt=_signed_time_token_salt(form))
    except signing.BadSignature, ValueError:
        return False
    if not isinstance(payload, dict):
        return False
    if payload.get("form_id") != form.pk:
        return False
    if payload.get("organization_id") != str(form.organization_id):
        return False
    issued_at = payload.get("issued_at")
    if isinstance(issued_at, bool) or not isinstance(issued_at, (int, float)):
        return False
    age_seconds = _now_seconds() - issued_at
    return (
        settings.QS_FORMS_SIGNED_TIME_TOKEN_MIN_AGE_SECONDS
        <= age_seconds
        <= settings.QS_FORMS_SIGNED_TIME_TOKEN_MAX_AGE_SECONDS
    )


def submission_is_spam(form: "Form", data: Any) -> bool:
    """Return whether *data* is spam for *form* before field validation.

    A filled honeypot, or a missing/invalid signed time token when that
    check is enabled for *form*, marks the submission spam; everything
    else proceeds to validation against the form's field definitions.
    """
    if is_form_spam_protection_enabled(form) and data.get(HONEYPOT_FIELD_NAME, ""):
        return True
    return is_form_signed_time_token_enabled(form) and not signed_time_token_is_valid(
        form, data.get(TIME_TOKEN_FIELD_NAME, "")
    )


def exempt_submission_keys(form: "Form") -> frozenset[str]:
    """Return submitted keys handled outside field validation for *form*.

    The honeypot key is always exempt; the signed time-token key is exempt
    only while screening is enabled for *form*, so with screening off it
    validates as an ordinary field when a form defines it.
    """
    if is_form_signed_time_token_enabled(form):
        return NON_FIELD_SUBMISSION_KEYS
    return NON_FIELD_SUBMISSION_KEYS - {TIME_TOKEN_FIELD_NAME}


def _usable_option_values(options: Any) -> list[str]:
    """Return the declared option values a respondent can actually submit.

    An entry counts only when it carries a ``value`` whose text is
    non-blank: the stock page renders such entries as the selectable
    choices, and the submission service accepts exactly their string
    forms.  Entries without a value, a ``None`` value, or a blank value
    admit no answer.
    """
    if not isinstance(options, list):
        return []
    values: list[str] = []
    for option in options:
        if not isinstance(option, dict) or "value" not in option:
            continue
        value = option["value"]
        if value is None:
            continue
        text = str(value)
        if text.strip():
            values.append(text)
    return values


def _declares_option_values(options: Any) -> bool:
    """Return whether any declared option carries a value entry at all."""
    return isinstance(options, list) and any(
        isinstance(option, dict) and "value" in option for option in options
    )


class Form(TenantModel):
    """Top-level form definition — defines structure, metadata, and notification settings"""

    title = models.CharField(max_length=200)
    slug = models.SlugField()
    description = models.TextField(blank=True)
    success_message = models.TextField(default="Thank you, we'll be in touch.")
    redirect_url = models.URLField(blank=True)
    is_active = models.BooleanField(default=True)
    spam_protection_enabled = models.BooleanField(default=True)
    signed_time_token_enabled = models.BooleanField(default=False)
    # Comma-separated notification recipient email addresses
    notify_emails = models.TextField(
        blank=True,
        help_text="Comma-separated email addresses to notify on every submission.",
    )
    data_retention_days = models.PositiveIntegerField(
        default=get_default_form_data_retention_days,
        help_text="Submissions older than this many days are eligible for anonymization.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="quickscale_forms_created_forms",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    if TYPE_CHECKING:
        # Reverse FK accessor from FormField.form.
        fields: models.Manager["FormField"]
        # FK attname set by ``organization`` (TenantModel).
        organization_id: uuid.UUID

    class Meta(TenantModel.Meta):
        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(
                fields=["slug", "organization"],
                name="quickscale_forms_form_slug_organization_unique",
            ),
            models.UniqueConstraint(
                fields=["id", "organization"],
                name="quickscale_forms_form_id_organization_unique",
            ),
        ]

    def __str__(self) -> str:
        return self.title


class FormField(TenantModel):
    """An individual field belonging to a form"""

    class FieldType(models.TextChoices):
        TEXT = "text", "Text"
        EMAIL = "email", "Email"
        TEXTAREA = "textarea", "Textarea"
        SELECT = "select", "Select"
        CHECKBOX = "checkbox", "Checkbox"
        RADIO = "radio", "Radio"
        NUMBER = "number", "Number"
        URL = "url", "URL"
        TEL = "tel", "Telephone"
        DATE = "date", "Date"
        HIDDEN = "hidden", "Hidden"

    class LayoutHint(models.TextChoices):
        FULL = "full", "Full width"
        HALF_LEFT = "half_left", "Half width (left)"
        HALF_RIGHT = "half_right", "Half width (right)"

    form = models.ForeignKey(Form, related_name="fields", on_delete=models.CASCADE)
    field_type = models.CharField(max_length=20, choices=FieldType.choices)
    label = models.CharField(max_length=200)
    name = models.SlugField(max_length=100)
    placeholder = models.CharField(max_length=200, blank=True)
    help_text = models.CharField(max_length=500, blank=True)
    required = models.BooleanField(default=True)
    order = models.PositiveIntegerField()
    # List of {value, label} dicts for select/radio/checkbox types
    options = models.JSONField(default=list, blank=True)
    # Validation rules e.g. {"min_length": 10, "max_length": 500, "regex": "^[a-z]+$"}
    validation_rules = models.JSONField(default=dict, blank=True)
    layout_hint = models.CharField(
        max_length=20, choices=LayoutHint.choices, default=LayoutHint.FULL
    )
    is_active = models.BooleanField(default=True)

    class Meta(TenantModel.Meta):
        ordering = ["order"]
        constraints = [
            models.UniqueConstraint(
                fields=("form", "name"),
                name="quickscale_forms_formfield_form_name_unique",
            ),
            models.UniqueConstraint(
                fields=["id", "organization"],
                name="quickscale_forms_formfield_id_organization_unique",
            ),
        ]

    def clean(self) -> None:
        """Reserve the internal spam-protection names for their owners.

        A configured field with the honeypot's name can never receive its
        answer: submission handling reads the same key as the honeypot, so
        a legitimate value is silently treated as spam.  The signed time
        token's name is reserved for the same reason: submission handling
        reads it as the issued token.  New definitions are refused here,
        at the configuration owner.

        An active required choice field must also admit an answer: a
        select or radio with no usable option renders nothing a
        respondent can submit, and a checkbox that declares option
        values renders those entries instead of its boolean control.
        Drafts (inactive fields), optional fields, and the optionless
        boolean checkbox — whose unchecked state submits the valid
        answer ``false`` — stay accepted.  A required hidden field is
        not refused here: a host can supply its value through a
        template override or the submit API, so only the stock editor
        (which has no value source) refuses it.
        """
        super().clean()
        if self.name == HONEYPOT_FIELD_NAME:
            raise ValidationError(
                {
                    "name": (
                        f"The name `{HONEYPOT_FIELD_NAME}` is reserved "
                        "for the spam-protection honeypot."
                    )
                }
            )
        if self.name == TIME_TOKEN_FIELD_NAME:
            raise ValidationError(
                {
                    "name": (
                        f"The name `{TIME_TOKEN_FIELD_NAME}` is reserved "
                        "for the signed submission time token."
                    )
                }
            )
        if self.is_active and self.required:
            if self.field_type in {
                self.FieldType.SELECT,
                self.FieldType.RADIO,
            } and not _usable_option_values(self.options):
                raise ValidationError(
                    {
                        "options": (
                            "An active required choice field needs at least "
                            "one option with a non-blank value. Add an option "
                            "with a value and label, or make the field "
                            "optional or inactive."
                        )
                    }
                )
            if (
                self.field_type == self.FieldType.CHECKBOX
                and _declares_option_values(self.options)
                and not _usable_option_values(self.options)
            ):
                raise ValidationError(
                    {
                        "options": (
                            "An active required checkbox field that declares "
                            "options needs at least one option with a "
                            "non-blank value. Add an option with a value and "
                            "label, remove the blank-valued options to keep "
                            "the boolean checkbox, or make the field "
                            "optional or inactive."
                        )
                    }
                )

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Save the field after the reserved-name check.

        ``objects.create()`` and the preset seeder's ``get_or_create()``
        never call ``full_clean()``, so the configuration owner runs
        ``clean()`` itself on every save.  Rows defined before the
        reservation keep loading and their stored values stay readable;
        saving one again requires renaming it away from the reserved
        name.
        """
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.form.title} — {self.label}"


class FormSubmission(TenantModel):
    """A single form fill event"""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        READ = "read", "Read"
        REPLIED = "replied", "Replied"
        ARCHIVED = "archived", "Archived"

    form = models.ForeignKey(Form, related_name="submissions", on_delete=models.PROTECT)
    # Anonymized to null when data_retention_days expires
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    is_spam = models.BooleanField(default=False)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )

    if TYPE_CHECKING:
        # FK attname set by ``form``; unset until the form is assigned.
        form_id: int | None

    class Meta(TenantModel.Meta):
        ordering = ["-submitted_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["id", "organization"],
                name="quickscale_forms_formsubmission_id_organization_unique",
            ),
        ]

    def __str__(self) -> str:
        return f"Submission #{self.pk} for {self.form.title} ({self.status})"


class FormFieldValue(TenantModel):
    """The value for a single field in a submission — preserves historical snapshots"""

    submission = models.ForeignKey(
        FormSubmission, related_name="values", on_delete=models.CASCADE
    )
    # SET_NULL so historical values are preserved even when the field definition is deleted
    field = models.ForeignKey(
        FormField,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="values",
    )
    # Snapshot of FormField.name at submission time
    field_name = models.CharField(max_length=100)
    # Snapshot of FormField.label at submission time
    field_label = models.CharField(max_length=200)
    value = models.TextField()

    class Meta(TenantModel.Meta):
        ordering = ["submission_id", "pk"]

    def __str__(self) -> str:
        return f"{self.field_label}: {self.value[:50]}"
