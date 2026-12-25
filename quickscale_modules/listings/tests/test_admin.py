"""Tests for admin configuration"""

import pytest
from django.contrib import admin
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.db import models
from django.test import RequestFactory
from markdownx.widgets import AdminMarkdownxWidget

from quickscale_modules_listings.admin import (
    AbstractListingAdmin,
    ListingAdmin,
    UnroutableSlugFilter,
)
from quickscale_modules_listings.models import Listing
from tests.listing_app.models import ConcreteListing

User = get_user_model()


@pytest.mark.django_db
class TestAbstractListingAdmin:
    """Tests for AbstractListingAdmin class"""

    def test_admin_class_exists(self):
        """Test AbstractListingAdmin class is defined"""
        assert AbstractListingAdmin is not None

    def test_description_field_remains_text_field(self):
        """Test description model field remains a standard text field"""
        description_field = ConcreteListing._meta.get_field("description")
        assert isinstance(description_field, models.TextField)

    def test_list_display_fields(self):
        """Test admin list_display contains expected fields"""
        expected = [
            "title",
            "price",
            "location",
            "organization",
            "status",
            "published_at",
            "created_at",
        ]
        assert AbstractListingAdmin.list_display == expected

    def test_list_filter_fields(self):
        """Test admin list_filter contains expected fields"""
        expected = [
            "organization",
            "status",
            UnroutableSlugFilter,
            "created_at",
            "published_at",
        ]
        assert AbstractListingAdmin.list_filter == expected

    def test_search_fields(self):
        """Test admin search_fields contains expected fields"""
        expected = ["title", "description", "location"]
        assert AbstractListingAdmin.search_fields == expected

    def test_prepopulated_fields(self):
        """Test admin prepopulated_fields is set correctly"""
        assert AbstractListingAdmin.prepopulated_fields == {"slug": ("title",)}

    def test_date_hierarchy(self):
        """Test admin date_hierarchy is set correctly"""
        assert AbstractListingAdmin.date_hierarchy == "published_at"

    def test_ordering(self):
        """Test admin ordering is set correctly"""
        assert AbstractListingAdmin.ordering == ["-created_at"]

    def test_fieldsets_structure(self):
        """Test admin fieldsets has expected structure"""
        fieldsets = AbstractListingAdmin.fieldsets
        assert len(fieldsets) == 4

        # Check section names
        section_names = [fs[0] for fs in fieldsets]
        assert "Basic Information" in section_names
        assert "Pricing & Location" in section_names
        assert "Media" in section_names
        assert "Status" in section_names

    def test_readonly_fields(self):
        """Test admin readonly_fields is set correctly"""
        expected = ["created_at", "updated_at"]
        assert AbstractListingAdmin.readonly_fields == expected

    def test_get_form_uses_markdownx_widget_for_description(self):
        """Test description uses the markdown admin widget"""
        test_site = AdminSite()
        admin_instance = AbstractListingAdmin(ConcreteListing, test_site)
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            username="listings-admin",
            email="listings-admin@example.com",
            password="pass123",
        )

        form_class = admin_instance.get_form(request)
        form = form_class()

        assert isinstance(form.fields["description"].widget, AdminMarkdownxWidget)

    def test_get_form_keeps_non_description_widgets_unchanged(self):
        """Test markdown widget is only applied to description"""
        test_site = AdminSite()
        admin_instance = AbstractListingAdmin(ConcreteListing, test_site)
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            username="listings-admin-widgets",
            email="listings-admin-widgets@example.com",
            password="pass123",
        )

        form_class = admin_instance.get_form(request)
        form = form_class()

        assert not isinstance(form.fields["title"].widget, AdminMarkdownxWidget)

    def test_admin_add_form_rejects_published_listing_without_usable_slug(
        self, system_org
    ):
        """The admin add form refuses a published listing with no usable slug."""
        test_site = AdminSite()
        admin_instance = AbstractListingAdmin(ConcreteListing, test_site)
        request = RequestFactory().post("/admin/listings/add/")
        request.user = User.objects.create_superuser(
            username="slug-admin",
            email="slug-admin@example.com",
            password="pass123",
        )
        request._validated_org_id = system_org.pk
        form_class = admin_instance.get_form(request)
        form = form_class(
            data={
                "title": "☕☕",
                "slug": "",
                "organization": str(system_org.pk),
                "description": "A listing without a routable slug",
                "status": "published",
            }
        )

        assert not form.is_valid()
        assert "slug" in form.errors
        assert "usable slug" in str(form.errors["slug"])

    def test_unroutable_slug_filter_lists_only_unroutable_listings(
        self, listing_factory
    ):
        """The repair filter lists only listings whose slug cannot route."""
        valid = listing_factory(title="Valid Listing", status="published")
        legacy = listing_factory(title="Legacy Listing", status="published")
        type(legacy).all_objects.filter(pk=legacy.pk).update(slug="")

        test_site = AdminSite()
        admin_instance = AbstractListingAdmin(ConcreteListing, test_site)
        params = {"unroutable_slug": ["unroutable"]}
        request = RequestFactory().get("/admin/", params)
        listing_filter = UnroutableSlugFilter(
            request, params, ConcreteListing, admin_instance
        )

        pks = set(
            listing_filter.queryset(
                request, ConcreteListing.all_objects.all()
            ).values_list("pk", flat=True)
        )

        assert legacy.pk in pks
        assert valid.pk not in pks

    def _change_form(self, listing, data, system_org):
        """Build a bound admin change form for ``listing`` with ``data``."""
        test_site = AdminSite()
        admin_instance = AbstractListingAdmin(ConcreteListing, test_site)
        request = RequestFactory().post("/admin/listings/1/change/")
        request.user = User.objects.create_superuser(
            username="slug-repair-admin",
            email="slug-repair-admin@example.com",
            password="pass123",
        )
        request._validated_org_id = system_org.pk
        form_class = admin_instance.get_form(request, obj=listing)
        return form_class(data=data, instance=listing)

    def _change_data(self, listing, **overrides):
        """Return valid change-form data for ``listing`` with overrides applied."""
        data = {
            "title": listing.title,
            "slug": listing.slug,
            "organization": str(listing.organization_id),
            "description": listing.description,
            "price": str(listing.price),
            "location": listing.location,
            "featured_image_alt": listing.featured_image_alt,
            "status": listing.status,
            "published_at_0": "",
            "published_at_1": "",
        }
        data.update(overrides)
        return data

    def test_admin_change_form_allows_unrelated_edit_of_legacy_bad_slug(
        self, listing_factory, system_org
    ):
        """An unrelated edit of a legacy row with a nonblank bad slug saves."""
        listing = listing_factory(title="Legacy Title", status="published")
        type(listing).all_objects.filter(pk=listing.pk).update(slug="bad slug")
        listing.refresh_from_db()

        form = self._change_form(
            listing,
            self._change_data(listing, description="Edited copy"),
            system_org,
        )

        assert form.is_valid(), form.errors
        saved = form.save()
        saved.refresh_from_db()
        assert saved.slug == "bad slug"
        assert saved.description == "Edited copy"

    def test_admin_change_form_repairs_legacy_bad_slug_from_title(
        self, listing_factory, system_org
    ):
        """Changing only the title repairs a legacy row with a nonblank bad slug."""
        listing = listing_factory(title="Legacy Title", status="published")
        type(listing).all_objects.filter(pk=listing.pk).update(slug="bad slug")
        listing.refresh_from_db()

        form = self._change_form(
            listing,
            self._change_data(listing, title="Repaired Title"),
            system_org,
        )

        assert form.is_valid(), form.errors
        saved = form.save()
        saved.refresh_from_db()
        assert saved.slug == "repaired-title"

    def test_view_on_site_url_omits_unroutable_listings(self, listing_factory):
        """The preview shortcut renders only for listings whose slug routes."""
        valid = listing_factory(title="Valid Listing", status="published")
        blank = listing_factory(title="Blank Listing", status="published")
        type(blank).all_objects.filter(pk=blank.pk).update(slug="")
        blank.refresh_from_db()
        bad = listing_factory(title="Bad Slug Listing", status="published")
        type(bad).all_objects.filter(pk=bad.pk).update(slug="bad slug")
        bad.refresh_from_db()

        admin_instance = AbstractListingAdmin(ConcreteListing, AdminSite())

        assert admin_instance.get_view_on_site_url(blank) is None
        assert admin_instance.get_view_on_site_url(bad) is None
        # A routable row delegates to Django's shortcut URL, whose route the
        # test URLconf does not mount.
        from django.urls import NoReverseMatch

        with pytest.raises(NoReverseMatch):
            admin_instance.get_view_on_site_url(valid)

    def test_admin_change_form_preserves_legacy_slug_with_surrounding_whitespace(
        self, listing_factory, system_org
    ):
        """An unrelated edit keeps a stored legacy slug exactly as stored."""
        listing = listing_factory(title="Legacy Title", status="published")
        type(listing).all_objects.filter(pk=listing.pk).update(
            title="☕☕", slug="bad slug "
        )
        listing.refresh_from_db()

        form = self._change_form(
            listing,
            self._change_data(listing, description="Edited copy"),
            system_org,
        )

        assert form.is_valid(), form.errors
        saved = form.save()
        saved.refresh_from_db()
        assert saved.slug == "bad slug "
        assert saved.description == "Edited copy"

    def test_admin_change_form_rejects_duplicate_explicit_slug_repair(
        self, listing_factory, system_org
    ):
        """Repairing to a slug another listing owns is a form error, not a crash."""
        listing_factory(title="Taken Slug", status="published")
        listing = listing_factory(title="Legacy Title", status="published")
        type(listing).all_objects.filter(pk=listing.pk).update(slug="bad slug")
        listing.refresh_from_db()

        form = self._change_form(
            listing,
            self._change_data(listing, slug="taken-slug"),
            system_org,
        )

        assert not form.is_valid()
        assert "already used" in str(form.errors["slug"])

    def test_admin_change_form_rejects_title_repair_deriving_taken_slug(
        self, listing_factory, system_org
    ):
        """A title repair that derives a taken slug is a form error, not a crash."""
        listing_factory(title="Taken Slug", status="published")
        listing = listing_factory(title="Legacy Title", status="published")
        type(listing).all_objects.filter(pk=listing.pk).update(slug="bad slug")
        listing.refresh_from_db()

        form = self._change_form(
            listing,
            self._change_data(listing, title="Taken Slug"),
            system_org,
        )

        assert not form.is_valid()
        assert "already used" in str(form.errors["slug"])

    def test_admin_add_form_rejects_second_blank_slug_draft(self, listing_factory):
        """A second blank-slug draft in one organization is a form error."""
        listing_factory(title="☕☕", status="draft")
        from quickscale_modules_orgs.models import Organization

        system_org = Organization.objects.get_system_org()
        test_site = AdminSite()
        admin_instance = AbstractListingAdmin(ConcreteListing, test_site)
        request = RequestFactory().post("/admin/listings/add/")
        request.user = User.objects.create_superuser(
            username="blank-slug-admin",
            email="blank-slug-admin@example.com",
            password="pass123",
        )
        request._validated_org_id = system_org.pk
        form_class = admin_instance.get_form(request)
        form = form_class(
            data={
                "title": "東京",
                "slug": "",
                "organization": str(system_org.pk),
                "description": "Another slugless draft",
                "status": "draft",
            }
        )

        assert not form.is_valid()
        assert "already used" in str(form.errors["slug"])

    def test_admin_add_form_rejects_derived_slug_over_field_limit(self, system_org):
        """The admin add form reports an overlong derived slug as a field error."""
        test_site = AdminSite()
        admin_instance = AbstractListingAdmin(ConcreteListing, test_site)
        request = RequestFactory().post("/admin/listings/add/")
        request.user = User.objects.create_superuser(
            username="long-slug-admin",
            email="long-slug-admin@example.com",
            password="pass123",
        )
        request._validated_org_id = system_org.pk
        form_class = admin_instance.get_form(request)
        form = form_class(
            data={
                "title": "ﬃ" * 67,
                "slug": "bad slug",
                "organization": str(system_org.pk),
                "description": "A listing whose derived slug is too long",
                "status": "published",
            }
        )

        assert not form.is_valid()
        assert "too long" in str(form.errors["slug"])


@pytest.mark.django_db
class TestConcreteListingAdmin:
    """Tests for registering a concrete listing model with admin"""

    def test_concrete_model_can_be_registered(self):
        """Test that ConcreteListing can be registered with AbstractListingAdmin"""
        # Create a custom admin site for testing
        test_site = AdminSite()

        # Create a concrete admin class
        @admin.register(ConcreteListing, site=test_site)
        class ConcreteListingAdmin(AbstractListingAdmin):
            pass

        # Check it was registered
        assert ConcreteListing in test_site._registry

    def test_concrete_admin_inherits_list_display(self):
        """Test concrete admin inherits list_display"""
        test_site = AdminSite()

        class ConcreteListingAdmin(AbstractListingAdmin):
            pass

        test_site.register(ConcreteListing, ConcreteListingAdmin)
        admin_instance = test_site._registry[ConcreteListing]

        assert admin_instance.list_display == AbstractListingAdmin.list_display

    def test_concrete_admin_can_override_settings(self):
        """Test concrete admin can override settings"""
        test_site = AdminSite()

        class ConcreteListingAdmin(AbstractListingAdmin):
            list_display = ["title", "status"]  # Override

        test_site.register(ConcreteListing, ConcreteListingAdmin)
        admin_instance = test_site._registry[ConcreteListing]

        assert admin_instance.list_display == ["title", "status"]


@pytest.mark.django_db
class TestListingAdminTenantScopedQueryset:
    """Verify listing admin querysets scope to org context via TenantModelAdmin."""

    def test_abstract_listing_admin_fail_closed_without_org(self):
        """AbstractListingAdmin.get_queryset returns empty when no org context."""
        test_site = AdminSite()
        admin_instance = AbstractListingAdmin(ConcreteListing, test_site)
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            username="listing-op", email="listing-op@example.com", password="pass123"
        )
        qs = admin_instance.get_queryset(request)
        assert qs.count() == 0

    def test_listing_admin_fail_closed_without_org(self):
        """ListingAdmin (concrete) returns empty when no org context."""
        test_site = AdminSite()
        admin_instance = ListingAdmin(Listing, test_site)
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            username="listing-admin-op",
            email="listing-admin-op@example.com",
            password="pass123",
        )
        qs = admin_instance.get_queryset(request)
        assert qs.count() == 0

    def test_listing_admin_scoped_queryset(self):
        """ListingAdmin.get_queryset scopes to org when _validated_org_id is set."""
        from quickscale_modules_orgs.models import Organization

        system_org = Organization.objects.get_system_org()
        test_site = AdminSite()
        admin_instance = ListingAdmin(Listing, test_site)
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            username="listing-scope",
            email="listing-scope@example.com",
            password="pass123",
        )
        request._validated_org_id = system_org.pk
        qs = admin_instance.get_queryset(request)
        assert qs.model == Listing

    def test_abstract_listing_admin_scoped_queryset(self):
        """AbstractListingAdmin.get_queryset scopes to org when _validated_org_id is set."""
        from quickscale_modules_orgs.models import Organization

        system_org = Organization.objects.get_system_org()
        test_site = AdminSite()
        admin_instance = AbstractListingAdmin(ConcreteListing, test_site)
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            username="abstract-scope",
            email="abstract-scope@example.com",
            password="pass123",
        )
        request._validated_org_id = system_org.pk
        qs = admin_instance.get_queryset(request)
        assert qs.model == ConcreteListing

    def test_admin_queryset_returns_only_same_org_listings(
        self, org_a, org_b, listing_factory
    ):
        """Scoped admin queryset returns only listings from the scoped org."""
        listing_factory(title="Listing A", organization=org_a)
        listing_factory(title="Listing B", organization=org_b)

        test_site = AdminSite()
        admin_instance = AbstractListingAdmin(ConcreteListing, test_site)
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            username="scope-listing",
            email="scope-listing@example.com",
            password="pass123",
        )
        request._validated_org_id = org_a.pk
        qs = admin_instance.get_queryset(request)
        titles = list(qs.values_list("title", flat=True))
        assert "Listing A" in titles
        assert "Listing B" not in titles
