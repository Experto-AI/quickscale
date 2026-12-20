"""Django admin configuration for QuickScale Forms module"""

from typing import Any

from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db.models import Count, QuerySet
from django.http import HttpRequest

from quickscale_modules_orgs.admin import TenantModelAdmin

from quickscale_modules_forms.models import (
    Form,
    FormField,
    FormFieldValue,
    FormSubmission,
)


class FormFieldInlineForm(forms.ModelForm):
    """Stock-editor form for one form field.

    The stock page renders a hidden field's value empty, and this editor
    offers no value source for it, so an active required hidden field
    could never be answered there.  The stock editor therefore refuses
    creating one, newly making one active and required, or renaming one
    while it stays active and required; hosts that
    supply the value through a template override or the submit API
    define such fields through those surfaces instead, where the model
    accepts them.  An already-active required hidden row left unchanged
    saves as-is, so repairing other fields on the same form never
    forces its host-supplied definition out.  Choice answerability
    (usable options) is model validation and runs here through the
    form's model cleaning.
    """

    class Meta:
        model = FormField
        fields = [
            "field_type",
            "label",
            "name",
            "options",
            "required",
            "order",
            "is_active",
        ]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["options"].help_text = (
            "For select, radio and option-backed checkbox fields: a JSON "
            'list like [{"value": "low", "label": "Low"}]. Every option '
            "needs a non-blank value."
        )

    def clean(self) -> dict[str, Any]:
        cleaned_data = super().clean() or {}
        # A blank Options textarea cleans to None, but the column is
        # non-nullable: blank means no options declared, i.e. the
        # model default empty list.
        if cleaned_data.get("options") is None:
            cleaned_data["options"] = []
        if (
            cleaned_data.get("field_type") == FormField.FieldType.HIDDEN
            and cleaned_data.get("required")
            and cleaned_data.get("is_active")
            and (
                self.instance.pk is None
                or {"field_type", "required", "is_active", "name"}
                & set(self.changed_data)
            )
        ):
            raise ValidationError(
                {
                    "required": (
                        "An active required hidden field has no value "
                        "source on the stock form page: the stock editor "
                        "cannot supply its value. Make the field optional "
                        "or inactive here, rename it only together with "
                        "its host client through the host-owned path, or "
                        "supply the value through a host template "
                        "override or the submit API."
                    )
                }
            )
        return cleaned_data


class FormFieldInline(admin.TabularInline):
    """Inline editor for form fields within the Form admin"""

    model = FormField
    form = FormFieldInlineForm
    extra = 1
    fields = [
        "field_type",
        "label",
        "name",
        "options",
        "required",
        "order",
        "is_active",
    ]


class OrganizationListFilter(admin.SimpleListFilter):
    """Organization selector that also renders when System is the only org.

    Django's related-field filter hides itself unless the related model has
    more than one row.  A fresh project has only the System org, which is
    exactly the public-content owner an operator needs to select, so list the
    organizations explicitly.  The parameter name is the one
    ``TenantModelAdmin`` already resolves into its org-scoped queryset.
    """

    title = "organization"
    parameter_name = "organization__id__exact"

    def lookups(self, request: HttpRequest, _model_admin: Any) -> list[tuple[str, str]]:
        from quickscale_modules_orgs.models import Organization

        return [
            (str(organization.pk), organization.name)
            for organization in Organization.objects.order_by("name")
        ]

    def queryset(self, request: HttpRequest, queryset: QuerySet) -> QuerySet:
        # TenantModelAdmin already resolves this request's parameter into its
        # org-scoped queryset; filtering again would duplicate that lookup.
        return queryset


@admin.register(Form)
class FormAdmin(TenantModelAdmin):
    """Admin interface for managing form definitions"""

    list_display = [
        "title",
        "slug",
        "organization",
        "is_active",
        "submission_count",
        "created_at",
    ]
    list_filter = [OrganizationListFilter, "is_active", "created_at"]
    search_fields = ["title", "slug"]
    prepopulated_fields = {"slug": ("title",)}
    readonly_fields = ["created_at", "updated_at", "created_by"]

    def get_readonly_fields(
        self, request: HttpRequest, obj: object | None = None
    ) -> list[str] | tuple[str, ...]:
        """Make organization read-only on change to prevent parent/child desync."""
        readonly = list(super().get_readonly_fields(request, obj))
        if obj is not None and "organization" not in readonly:
            readonly.append("organization")
        return readonly

    fieldsets = [
        ("General", {"fields": ["title", "slug", "organization", "description"]}),
        (
            "Behaviour",
            {
                "fields": [
                    "is_active",
                    "spam_protection_enabled",
                    "signed_time_token_enabled",
                ]
            },
        ),
        ("Notifications", {"fields": ["notify_emails"]}),
        (
            "Data Retention",
            {"fields": ["data_retention_days", "success_message", "redirect_url"]},
        ),
        (
            "Metadata",
            {
                "fields": ["created_by", "created_at", "updated_at"],
                "classes": ["collapse"],
            },
        ),
    ]
    inlines = [FormFieldInline]
    actions = ["mark_inactive", "mark_active"]

    def save_formset(
        self,
        request: HttpRequest,
        form: object,
        formset: Any,
        change: bool,
    ) -> None:
        """Stamp organization on new inline FormField instances from the parent Form."""
        instances = formset.save(commit=False)
        for obj in formset.new_objects:
            obj.organization = formset.instance.organization
        for obj in instances:
            obj.save()
        for obj in formset.deleted_objects:
            obj.delete()
        formset.save_m2m()

    def save_model(
        self, request: HttpRequest, obj: Form, form: object, change: bool
    ) -> None:
        # Track which admin user created this form
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        """Org-scoped queryset with submission count annotation."""
        qs = super().get_queryset(request)
        return qs.annotate(  # type: ignore[no-any-return]
            _submission_count=Count("submissions")
        )

    @admin.display(description="Submissions", ordering="_submission_count")
    def submission_count(self, obj: Form) -> int:
        return obj._submission_count  # type: ignore[attr-defined]

    @admin.action(description="Mark selected forms as inactive")
    def mark_inactive(self, request: HttpRequest, queryset: QuerySet) -> None:
        queryset.update(is_active=False)

    @admin.action(description="Mark selected forms as active")
    def mark_active(self, request: HttpRequest, queryset: QuerySet) -> None:
        queryset.update(is_active=True)


class FormFieldValueInline(admin.TabularInline):
    """Read-only inline for viewing submitted field values within a submission"""

    model = FormFieldValue
    readonly_fields = ["field_name", "field_label", "value", "field"]
    extra = 0
    can_delete = False


@admin.register(FormSubmission)
class FormSubmissionAdmin(TenantModelAdmin):
    """Admin interface for reviewing and managing form submissions"""

    list_display = [
        "form",
        "organization",
        "status",
        "is_spam",
        "submitted_at",
        "ip_address",
    ]
    list_filter = [OrganizationListFilter, "status", "is_spam", "form", "submitted_at"]
    list_select_related = ["form", "organization"]
    search_fields = ["values__value", "ip_address"]
    readonly_fields = ["form", "ip_address", "user_agent", "submitted_at"]

    def get_readonly_fields(
        self, request: HttpRequest, obj: object | None = None
    ) -> list[str] | tuple[str, ...]:
        """Make organization read-only on change to prevent parent/child desync."""
        readonly = list(super().get_readonly_fields(request, obj))
        if obj is not None and "organization" not in readonly:
            readonly.append("organization")
        return readonly

    inlines = [FormFieldValueInline]
    actions = ["mark_as_spam", "mark_as_read", "mark_as_replied", "mark_as_archived"]

    @admin.action(description="Mark selected submissions as spam")
    def mark_as_spam(self, request: HttpRequest, queryset: QuerySet) -> None:
        queryset.update(is_spam=True)

    @admin.action(description="Mark selected submissions as read")
    def mark_as_read(self, request: HttpRequest, queryset: QuerySet) -> None:
        queryset.update(status=FormSubmission.Status.READ)

    @admin.action(description="Mark selected submissions as replied")
    def mark_as_replied(self, request: HttpRequest, queryset: QuerySet) -> None:
        queryset.update(status=FormSubmission.Status.REPLIED)

    @admin.action(description="Mark selected submissions as archived")
    def mark_as_archived(self, request: HttpRequest, queryset: QuerySet) -> None:
        queryset.update(status=FormSubmission.Status.ARCHIVED)
