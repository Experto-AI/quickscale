"""Serializers for QuickScale Forms module"""

from __future__ import annotations

import re
from typing import Any

from rest_framework import serializers

from quickscale_modules_forms.models import (
    Form,
    FormField,
    FormFieldValue,
    FormSubmission,
    HONEYPOT_FIELD_NAME,
    is_form_spam_protection_enabled,
)
from quickscale_modules_forms.validators import make_field_validator

_OPTION_FIELD_TYPES = frozenset(
    {
        FormField.FieldType.SELECT,
        FormField.FieldType.RADIO,
        FormField.FieldType.CHECKBOX,
    }
)

#: the literal values the shipped React checkbox control submits
_BOOLEAN_CHECKBOX_VALUES = frozenset({"true", "false"})


def _declared_option_values(field: FormField) -> set[str]:
    """Return the field's declared option values as submitted-value strings."""
    options = field.options if isinstance(field.options, list) else []
    return {
        str(option["value"])
        for option in options
        if isinstance(option, dict) and "value" in option
    }


def _accepts_choice_value(field: FormField, value: str) -> bool:
    """Return whether *value* is a supported submission for a choice field.

    An option-backed select, radio, or checkbox accepts exactly its
    declared option values.  A checkbox with no declared options is the
    shipped React control's boolean toggle, whose renderer submits the
    literal strings ``"true"`` and ``"false"``; an optionless select or
    radio has no supported value.
    """
    declared_values = _declared_option_values(field)
    if declared_values:
        return value in declared_values
    return (
        field.field_type == FormField.FieldType.CHECKBOX
        and value in _BOOLEAN_CHECKBOX_VALUES
    )


def _choice_error(field: FormField, value: str) -> str | None:
    """Return the choice-validation error for *value*, if it is unsupported."""
    if field.field_type not in _OPTION_FIELD_TYPES:
        return None
    if _accepts_choice_value(field, value):
        return None
    return f"Select a valid choice. {value} is not one of the available options."


def _email_error(field: FormField, value: str) -> str | None:
    """Return the email-format error for *value*, if it is malformed."""
    if field.field_type != FormField.FieldType.EMAIL:
        return None
    email_pattern = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    if re.match(email_pattern, value):
        return None
    return "Enter a valid email address."


def _validator_errors(field: FormField, value: str) -> list[str]:
    """Return the field-validator errors for *value*, or an empty list."""
    try:
        make_field_validator(field)(value)
    except serializers.ValidationError as exc:
        detail = exc.detail
        if isinstance(detail, list):
            return list(detail)
        if isinstance(detail, tuple):
            return [str(error) for error in detail]
        return [str(detail)]
    return []


def _submitted_field_errors(field: FormField, submitted_value: Any) -> list[str]:
    """Return every validation error for one submitted value."""
    if submitted_value is None:
        return ["This field is required."] if field.required else []
    if not isinstance(submitted_value, str):
        return ["This field must be text."]
    if field.required and not submitted_value:
        return ["This field is required."]
    if not submitted_value:
        return []
    choice_error = _choice_error(field, submitted_value)
    if choice_error is not None:
        return [choice_error]
    email_error = _email_error(field, submitted_value)
    if email_error is not None:
        return [email_error]
    return _validator_errors(field, submitted_value)


class FormFieldSerializer(serializers.ModelSerializer):
    """Read-only serializer for public form schema — omits server-side-only fields"""

    class Meta:
        model = FormField
        fields = [
            "name",
            "field_type",
            "label",
            "required",
            "order",
            "placeholder",
            "help_text",
            "layout_hint",
            "options",
            "validation_rules",
            "is_active",
        ]
        read_only_fields = fields


class FormSchemaSerializer(serializers.ModelSerializer):
    """Public-facing form schema serializer — includes filtered active fields"""

    class Meta:
        model = Form
        fields = [
            "slug",
            "title",
            "description",
            "success_message",
            "redirect_url",
        ]
        read_only_fields = fields

    def to_representation(self, instance: Form) -> dict:
        """Add filtered active fields to the representation"""
        data = super().to_representation(instance)
        active_fields = instance.fields.filter(is_active=True).order_by("order")
        serialized_fields = FormFieldSerializer(active_fields, many=True).data

        spam_protection_enabled = is_form_spam_protection_enabled(instance)
        has_honeypot_marker = any(
            field_data.get("name") == HONEYPOT_FIELD_NAME
            for field_data in serialized_fields
        )
        if spam_protection_enabled and not has_honeypot_marker:
            max_existing_order = max(
                (int(field_data.get("order", 0)) for field_data in serialized_fields),
                default=0,
            )
            serialized_fields.append(
                {
                    "name": HONEYPOT_FIELD_NAME,
                    "field_type": FormField.FieldType.HIDDEN,
                    "label": "",
                    "required": False,
                    "order": max_existing_order + 1,
                    "placeholder": "",
                    "help_text": "",
                    "layout_hint": FormField.LayoutHint.FULL,
                    "options": [],
                    "validation_rules": {},
                    "is_active": True,
                }
            )

        data["fields"] = serialized_fields
        return data


class AdminFormListSerializer(serializers.ModelSerializer):
    """Serializer for staff form list including submission_count"""

    submission_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Form
        fields = [
            "slug",
            "title",
            "description",
            "success_message",
            "redirect_url",
            "submission_count",
        ]
        read_only_fields = fields


class FormFieldValueSerializer(serializers.ModelSerializer):
    """Serializer for field value snapshots in admin submission detail"""

    class Meta:
        model = FormFieldValue
        fields = ["field_name", "field_label", "value"]
        read_only_fields = fields


class FormSubmissionAdminSerializer(serializers.ModelSerializer):
    """Full submission serializer for admin endpoints including nested field values"""

    values = FormFieldValueSerializer(many=True, read_only=True)
    form_title = serializers.CharField(source="form.title", read_only=True)

    class Meta:
        model = FormSubmission
        fields = [
            "id",
            "form",
            "form_title",
            "status",
            "is_spam",
            "ip_address",
            "user_agent",
            "submitted_at",
            "values",
        ]
        read_only_fields = [
            "id",
            "form",
            "form_title",
            "ip_address",
            "user_agent",
            "submitted_at",
            "values",
        ]


class FormSubmissionCreateSerializer(serializers.Serializer):
    """Dynamic write-only serializer — validates submitted data against form field definitions"""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # form instance is passed via context
        form: Form | None = self.context.get("form")
        if form is not None:
            self._active_fields = list(
                form.fields.filter(is_active=True).order_by("order")
            )
        else:
            self._active_fields = []

    def to_internal_value(self, data: dict) -> dict:
        """Pass all submitted data through — dynamic validation happens in validate()"""
        return dict(data)

    def validate(self, data: dict) -> dict:
        """Validate submitted data against dynamic form field definitions"""
        active_fields: list[FormField] = self._active_fields
        known_names = {f.name for f in active_fields}
        errors: dict[str, list[str]] = {}

        # Reject unknown field names (honeypot already handled in view)
        submitted_keys = {k for k in data if k != HONEYPOT_FIELD_NAME}
        for key in submitted_keys - known_names:
            errors[key] = ["Unknown field."]

        for field in active_fields:
            field_errors = _submitted_field_errors(field, data.get(field.name, ""))
            if field_errors:
                errors[field.name] = field_errors

        if errors:
            raise serializers.ValidationError(errors)

        return data
