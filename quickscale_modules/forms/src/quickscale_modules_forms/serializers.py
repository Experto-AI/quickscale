"""Serializers for QuickScale Forms module"""

from __future__ import annotations

from rest_framework import serializers

from quickscale_modules_forms import services
from quickscale_modules_forms.models import (
    HONEYPOT_FIELD_NAME,
    Form,
    FormField,
    FormFieldValue,
    FormSubmission,
    is_form_signed_time_token_enabled,
    is_form_spam_protection_enabled,
    issue_signed_time_token,
)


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
        if is_form_signed_time_token_enabled(instance):
            data["time_token"] = issue_signed_time_token(instance)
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

    def to_internal_value(self, data: dict) -> dict:
        """Pass all submitted data through — dynamic validation happens in validate()

        A mapping with ``getlist`` (a ``QueryDict``) keeps every repeated
        parameter as a list, so the shared scalar check can reject an
        over-cardinality submission instead of seeing only the last value.
        """
        getlist = getattr(data, "getlist", None)
        if callable(getlist):
            resolved: dict = {}
            for key in data:
                values = getlist(key)
                if len(values) > 1:
                    resolved[key] = list(values)
                else:
                    resolved[key] = values[0] if values else ""
            return resolved
        return dict(data)

    def validate(self, data: dict) -> dict:
        """Validate submitted data against the form's dynamic field definitions"""
        form = self.context.get("form")
        if form is None:
            errors = {
                key: ["Unknown field."] for key in data if key != HONEYPOT_FIELD_NAME
            }
        else:
            errors = services.submission_errors(form=form, data=data)
        if errors:
            raise serializers.ValidationError(errors)
        return data
