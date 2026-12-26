"""Admin configuration for QuickScale listings module"""

from typing import Any

from django import forms
from django.contrib import admin
from django.db.models import Model
from django.http import HttpRequest
from markdownx.widgets import AdminMarkdownxWidget

from quickscale_modules_orgs.admin import TenantModelAdmin

from .models import Listing, _ROUTABLE_SLUG_PATTERN, _is_routable_slug


class UnroutableSlugFilter(admin.SimpleListFilter):
    """List listings whose slug cannot route, so operators can repair them."""

    title = "slug"
    parameter_name = "unroutable_slug"

    def lookups(self, request, _model_admin):  # type: ignore[no-untyped-def]
        """Offer the one repair-list view: listings without a routable slug."""
        return [("unroutable", "Listings without a routable slug")]

    def queryset(self, request, queryset):  # type: ignore[no-untyped-def]
        """Restrict the changelist to unroutable-slug listings when selected."""
        if self.value() == "unroutable":
            return queryset.exclude(slug__regex=_ROUTABLE_SLUG_PATTERN)
        return queryset


class AbstractListingAdmin(TenantModelAdmin):
    """Base admin class for listing models - extend for concrete models

    inherits from ``TenantModelAdmin`` which provides org-scoped
    querysets via ``_org_db_context`` view wrappers.  Concrete subclasses
    (e.g. ``PropertyListingAdmin``) inherit the same scoping without
    additional overrides.
    """

    list_display = [
        "title",
        "price",
        "location",
        "organization",
        "status",
        "published_at",
        "created_at",
    ]
    list_filter = [
        "organization",
        "status",
        UnroutableSlugFilter,
        "created_at",
        "published_at",
    ]
    search_fields = ["title", "description", "location"]
    prepopulated_fields = {"slug": ("title",)}
    date_hierarchy = "published_at"
    ordering = ["-created_at"]

    fieldsets = [
        (
            "Basic Information",
            {
                "fields": ["title", "slug", "organization", "description"],
            },
        ),
        (
            "Pricing & Location",
            {
                "fields": ["price", "location"],
            },
        ),
        (
            "Media",
            {
                "fields": ["featured_image", "featured_image_alt"],
            },
        ),
        (
            "Status",
            {
                "fields": ["status", "published_at"],
            },
        ),
    ]

    readonly_fields = ["created_at", "updated_at"]

    def get_form(
        self,
        request: HttpRequest,
        obj: Model | None = None,
        change: bool = False,
        **kwargs: Any,
    ) -> type[forms.ModelForm]:
        """Return an admin form with a Markdown editor for description"""
        form_class = super().get_form(request, obj=obj, change=change, **kwargs)
        slug_field = form_class.base_fields.get("slug")
        if slug_field is None:
            description_field = form_class.base_fields.get("description")
            if description_field is not None:
                description_field.widget = AdminMarkdownxWidget()
            return form_class
        if slug_field is not None:
            # The model's routability rule owns slug validation so a legacy
            # row with an unroutable slug stays editable for repair; the
            # generated SlugField would reject the stored value before the
            # model could exempt or repair it. The model field's slug
            # validator also rejects a stored legacy value during
            # full_clean, so the form excludes the slug from field-level
            # model validation and clean() alone owns the routability rule.
            class SlugTolerantForm(form_class):  # type: ignore[valid-type,misc]
                def _get_validation_exclusions(self):  # type: ignore[no-untyped-def]
                    return {*super()._get_validation_exclusions(), "slug"}

            slug_max_length = getattr(
                self.model._meta.get_field("slug"), "max_length", None
            )
            SlugTolerantForm.base_fields["slug"] = forms.CharField(
                label=slug_field.label,
                help_text=slug_field.help_text,
                max_length=slug_max_length,
                required=False,
                strip=False,
            )
            description_field = SlugTolerantForm.base_fields.get("description")
            if description_field is not None:
                description_field.widget = AdminMarkdownxWidget()
            return SlugTolerantForm
        return form_class

    def get_view_on_site_url(self, obj: Model | None = None) -> str | None:
        """Omit the preview shortcut for rows whose slug cannot route."""
        if not _is_routable_slug(getattr(obj, "slug", None)):
            return None
        return super().get_view_on_site_url(obj)


@admin.register(Listing)
class ListingAdmin(AbstractListingAdmin):
    """Admin for the default Listing model"""

    pass


# Note: This module provides AbstractListing and AbstractListingAdmin.
# To use custom listings in your project:
#
# 1. Create a concrete model extending AbstractListing:
#    class PropertyListing(AbstractListing):
#        bedrooms = models.IntegerField()
#        class Meta(AbstractListing.Meta):
#            abstract = False
#
# 2. Register with admin:
#    @admin.register(PropertyListing)
#    class PropertyListingAdmin(AbstractListingAdmin):
#        list_display = AbstractListingAdmin.list_display + ['bedrooms']
