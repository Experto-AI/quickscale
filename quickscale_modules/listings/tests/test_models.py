"""Tests for listing models"""

from contextlib import nullcontext
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from quickscale_modules_listings.models import listing_featured_image_upload_to
from quickscale_modules_orgs.models import Organization
from quickscale_modules_storage.exceptions import StorageError
from tests.listing_app.models import ConcreteListing

# ---------------------------------------------------------------------------
# PostgreSQL detection for physical catalog checks
# ---------------------------------------------------------------------------
try:
    from django.db import connection as _listing_db_conn

    _LISTING_IS_POSTGRES = _listing_db_conn.vendor == "postgresql"
except Exception:
    _LISTING_IS_POSTGRES = False


@pytest.mark.django_db
class TestAbstractListingViaConcreteModel:
    """Tests for AbstractListing via ConcreteListing test model"""

    def test_concrete_model_is_not_abstract(self):
        """Test that ConcreteListing is a concrete model"""
        assert ConcreteListing._meta.abstract is False

    def test_listing_creation(self, listing_factory):
        """Test creating a listing"""
        listing = listing_factory(
            title="Test Property",
            description="A nice property",
            price=Decimal("150000.00"),
            location="San Francisco",
        )
        assert listing.title == "Test Property"
        assert listing.description == "A nice property"
        assert listing.price == Decimal("150000.00")
        assert listing.location == "San Francisco"
        assert listing.status == "draft"
        assert str(listing) == "Test Property"

    def test_auto_slug_generation(self, listing_factory):
        """Test automatic slug generation from title"""
        listing = listing_factory(title="My Amazing Property")
        assert listing.slug == "my-amazing-property"

    def test_manual_slug_preserved(self, db):
        """Test that manually set slug is preserved"""
        system_org = Organization.objects.get_system_org()
        listing = ConcreteListing.objects.create(
            title="Test Property",
            slug="custom-slug",
            organization=system_org,
        )
        assert listing.slug == "custom-slug"

    def test_published_at_auto_set(self, listing_factory):
        """Test published_at is set when status changes to published"""
        listing = listing_factory(status="draft")
        assert listing.published_at is None

        listing.status = "published"
        listing.save()
        assert listing.published_at is not None
        assert listing.published_at <= timezone.now()

    def test_published_at_not_overwritten(self, listing_factory):
        """Test published_at is not overwritten on subsequent saves"""
        listing = listing_factory(status="published")
        original_date = listing.published_at

        listing.title = "Updated Title"
        listing.save()
        assert listing.published_at == original_date

    def test_get_absolute_url(self, listing_factory):
        """Test get_absolute_url returns flat route pattern (D1)"""
        listing = listing_factory(title="Test Property")
        url = listing.get_absolute_url()
        assert url == "/listings/test-property/"

    def test_is_published_property(self, listing_factory):
        """Test is_published property"""
        draft = listing_factory(status="draft")
        published = listing_factory(title="Published", status="published")

        assert draft.is_published is False
        assert published.is_published is True

    def test_is_sold_property(self, listing_factory):
        """Test is_sold property"""
        draft = listing_factory(status="draft")
        sold = listing_factory(title="Sold", status="sold")

        assert draft.is_sold is False
        assert sold.is_sold is True

    def test_has_price_property(self, listing_factory):
        """Test has_price property"""
        with_price = listing_factory(price=Decimal("100.00"))
        without_price = listing_factory(title="No Price", price=None)

        assert with_price.has_price is True
        assert without_price.has_price is False

    def test_ordering_by_published_at(self, listing_factory):
        """Test default ordering by -published_at"""
        listing1 = listing_factory(title="First", status="published")
        listing2 = listing_factory(title="Second", status="published")

        listings = list(ConcreteListing.all_objects.filter(status="published"))
        # Most recently published should be first
        assert listings[0].pk == listing2.pk
        assert listings[1].pk == listing1.pk

    def test_status_choices(self, listing_factory):
        """Test all status choices work"""
        statuses = ["draft", "published", "sold", "archived"]
        for status in statuses:
            listing = listing_factory(
                title=f"Status {status}",
                status=status,
            )
            assert listing.status == status

    def test_nullable_price(self, db):
        """Test price can be null for 'Contact for price'"""
        system_org = Organization.objects.get_system_org()
        listing = ConcreteListing.objects.create(
            title="Contact for Price",
            price=None,
            organization=system_org,
        )
        assert listing.price is None
        assert listing.has_price is False

    def test_blank_location(self, db):
        """Test location can be blank"""
        system_org = Organization.objects.get_system_org()
        listing = ConcreteListing.objects.create(
            title="No Location",
            location="",
            organization=system_org,
        )
        assert listing.location == ""

    def test_created_at_auto_set(self, listing_factory):
        """Test created_at is automatically set"""
        listing = listing_factory()
        assert listing.created_at is not None
        assert listing.created_at <= timezone.now()

    def test_updated_at_auto_updated(self, listing_factory):
        """Test updated_at is automatically updated on save"""
        listing = listing_factory()
        original_updated = listing.updated_at

        listing.title = "Updated Title"
        listing.save()
        assert listing.updated_at > original_updated

    def test_partial_save_persists_a_generated_slug(self, listing_factory):
        """A partial save writes the slug it derives from the new title."""
        listing = listing_factory(title="Original Title")
        listing.slug = ""
        listing.title = "Renamed Title"

        listing.save(update_fields=["title"])
        listing.refresh_from_db()

        assert listing.slug == "renamed-title"
        assert listing.slug_history == ["original-title"]

    def test_price_only_partial_save_keeps_the_stored_slug(self, listing_factory):
        """A partial save does not publish a slug derived from an unsaved title."""
        listing = listing_factory(title="Original Title")
        listing.title = "Unsaved Title"
        listing.slug = ""
        listing.price = Decimal("42.00")

        listing.save(update_fields=["price"])
        listing.refresh_from_db()

        assert listing.title == "Original Title"
        assert listing.slug == "original-title"
        assert listing.slug_history == []
        assert listing.price == Decimal("42.00")

    def test_price_only_save_with_unsaved_published_status_keeps_draft_markers(
        self, listing_factory
    ):
        """A price-only save never publishes through a staged status."""
        listing = listing_factory(title="Staged Publish", status="draft")
        listing.status = "published"
        listing.published_at = timezone.now()
        listing.price = Decimal("42.00")

        listing.save(update_fields=["price"])
        listing.refresh_from_db()

        assert listing.status == "draft"
        assert listing.published_at is None
        assert listing.ever_published is False
        assert listing.price == Decimal("42.00")

        listing.status = "published"
        listing.save()
        listing.refresh_from_db()

        assert listing.status == "published"
        assert listing.published_at is not None
        assert listing.ever_published is True

    def test_status_only_republication_keeps_the_stored_published_at(
        self, listing_factory
    ):
        """A status-only republication never restamps the first publication."""
        listing = listing_factory(title="Republication", status="published")
        published_at = listing.published_at
        assert published_at is not None
        listing.status = "draft"
        listing.save()
        listing.published_at = None
        listing.status = "published"
        listing.save(update_fields=["status"])
        listing.refresh_from_db()

        assert listing.status == "published"
        assert listing.published_at == published_at
        assert listing.ever_published is True

    def test_price_only_save_with_unsaved_withdrawal_keeps_published_markers(
        self, listing_factory
    ):
        """A price-only save never withdraws through a staged status."""
        listing = listing_factory(title="Staged Withdrawal", status="published")
        published_at = listing.published_at
        assert published_at is not None
        listing.status = "draft"
        listing.price = Decimal("42.00")

        listing.save(update_fields=["price"])
        listing.refresh_from_db()

        assert listing.status == "published"
        assert listing.published_at == published_at
        assert listing.ever_published is True
        assert listing.price == Decimal("42.00")

    def test_empty_update_fields_remains_a_noop(self, listing_factory):
        """An empty update_fields keeps Django's no-op and leaves the row alone."""
        listing = listing_factory(title="No Op")
        listing.slug = ""
        listing.title = "Ignored Title"

        listing.save(update_fields=[])
        listing.refresh_from_db()

        assert listing.title == "No Op"
        assert listing.slug == "no-op"
        assert listing.slug_history == []

    def test_published_listing_with_unslugifiable_title_is_rejected(
        self, listing_factory
    ):
        """A published listing whose title yields no slug is refused."""
        with pytest.raises(ValidationError, match="usable slug"):
            listing_factory(title="☕☕", status="published")

    def test_draft_listing_with_unslugifiable_title_keeps_blank_slug(
        self, listing_factory
    ):
        """A draft may keep a blank slug when its title yields none."""
        listing = listing_factory(title="☕☕", status="draft")

        assert listing.slug == ""

    def test_publishing_transition_rejects_unslugifiable_title(self, listing_factory):
        """Publishing a slugless draft with an unslugifiable title is refused."""
        listing = listing_factory(title="☕☕", status="draft")
        listing.status = "published"

        with pytest.raises(ValidationError, match="usable slug"):
            listing.save()

    def test_status_only_publish_rejects_legacy_blank_slug(self, listing_factory):
        """A status-only publish cannot bypass the routable-slug rule."""
        listing = listing_factory(title="☕☕", status="draft")
        listing.status = "published"

        with pytest.raises(ValidationError, match="usable slug"):
            listing.save(update_fields=["status"])

    def test_status_only_publish_derives_slug_from_persisted_title(
        self, listing_factory
    ):
        """A status-only publish derives the slug from the stored title."""
        listing = listing_factory(title="Legacy Title", status="draft")
        type(listing).all_objects.filter(pk=listing.pk).update(slug="")
        listing.refresh_from_db()
        listing.status = "published"

        listing.save(update_fields=["status"])
        listing.refresh_from_db()

        assert listing.slug == "legacy-title"

    def test_partial_publish_cannot_derive_slug_from_unsaved_title(
        self, listing_factory
    ):
        """A partial publish derives nothing from a title it does not write."""
        listing = listing_factory(title="☕☕", status="draft")
        listing.title = "Slugifiable Title"
        listing.status = "published"

        with pytest.raises(ValidationError, match="usable slug"):
            listing.save(update_fields=["status"])

    def test_explicit_unusable_slug_is_replaced_by_derived_on_publish(
        self, listing_factory
    ):
        """An unroutable supplied slug is replaced by the title's slug."""
        listing = listing_factory(
            title="Good Title",
            slug="bad slug",
            status="published",
        )

        assert listing.slug == "good-title"

    def test_published_clean_rejects_unslugifiable_title(self, listing_factory):
        """Model validation refuses an unslugifiable published listing."""
        listing = listing_factory(title="☕☕", status="draft")
        listing.status = "published"

        with pytest.raises(ValidationError, match="usable slug"):
            listing.clean()

    def test_already_published_blank_slug_partial_edit_saves(self, listing_factory):
        """An unrelated partial edit of a legacy blank-slug row still saves."""
        listing = listing_factory(title="Legacy Title", status="published")
        type(listing).all_objects.filter(pk=listing.pk).update(slug="")
        listing.refresh_from_db()
        listing.price = Decimal("42.00")

        listing.save(update_fields=["price"])
        listing.refresh_from_db()

        assert listing.slug == ""
        assert listing.price == Decimal("42.00")

    def test_published_clean_allows_unrelated_edit_of_legacy_blank_slug(
        self, listing_factory
    ):
        """Validation leaves an unchanged legacy published row editable."""
        listing = listing_factory(title="Legacy Title", status="published")
        type(listing).all_objects.filter(pk=listing.pk).update(slug="")
        listing.refresh_from_db()
        listing.description = "Edited copy"

        listing.clean()
        listing.save()
        listing.refresh_from_db()

        assert listing.slug == ""
        assert listing.description == "Edited copy"

    def test_published_slug_rename_to_unroutable_derives_from_title(
        self, listing_factory
    ):
        """Renaming a published listing to an unroutable slug derives one instead."""
        listing = listing_factory(title="Good Title", status="published")
        listing.slug = "bad slug"

        listing.save()
        listing.refresh_from_db()

        assert listing.slug == "good-title"

    def test_published_slug_only_rename_to_unroutable_derives_from_stored_title(
        self, listing_factory
    ):
        """A slug-only rename derives from the stored title, not a staged one."""
        listing = listing_factory(title="Stored Title", status="published")
        listing.title = "Staged Title"
        listing.slug = "bad slug"

        listing.save(update_fields=["slug"])
        listing.refresh_from_db()

        assert listing.slug == "stored-title"
        assert listing.title == "Stored Title"

    def test_published_slug_rename_to_unroutable_with_unslugifiable_title_is_rejected(
        self, listing_factory
    ):
        """A slug rename with no routable derivation is refused."""
        listing = listing_factory(title="Good Title", status="published")
        type(listing).all_objects.filter(pk=listing.pk).update(title="☕☕")
        listing.refresh_from_db()
        listing.slug = "bad slug"

        with pytest.raises(ValidationError, match="usable slug"):
            listing.save(update_fields=["slug"])

    def test_slug_only_save_with_staged_withdrawal_still_validates_slug(
        self, listing_factory
    ):
        """A slug-only save validates against the persisted published status."""
        listing = listing_factory(title="Good Title", status="published")
        listing.status = "draft"
        listing.slug = "bad slug"

        listing.save(update_fields=["slug"])
        listing.refresh_from_db()

        assert listing.status == "published"
        assert listing.slug == "good-title"

    def test_published_slug_derived_over_field_limit_is_rejected(self, listing_factory):
        """A derived slug above the field bound is refused, not written."""
        with pytest.raises(ValidationError, match="too long"):
            listing_factory(
                title="ﬃ" * 67,
                slug="bad slug",
                status="published",
            )

    def test_featured_image_alt_optional(self, db):
        """Test featured_image_alt can be blank"""
        system_org = Organization.objects.get_system_org()
        listing = ConcreteListing.objects.create(
            title="No Alt Text",
            featured_image_alt="",
            organization=system_org,
        )
        assert listing.featured_image_alt == ""

    def test_slug_no_longer_globally_unique(self, listing_factory, org):
        """Test slugs are unique per-org but allowed across different orgs.

        T1.8 retains the per-org ``(slug, organization)`` constraint.
        Duplicate slugs are permitted across different organizations but
        not within the same org.
        """
        listing1 = listing_factory(
            title="Same Title",
            organization=org,
        )
        other_org = Organization.objects.create(name="Other Org", slug="other-org")
        listing2 = ConcreteListing.objects.create(
            title="Same Title",
            organization=other_org,
        )
        assert listing1.slug == listing2.slug == "same-title"
        assert listing1.organization == org
        assert listing2.organization == other_org


@pytest.mark.django_db
class TestOwnerAwareMediaKeys:
    """Every new listing image key carries its organization segment."""

    def test_featured_image_key_carries_the_organization_segment(
        self, listing_factory, org, tmp_path, settings
    ):
        settings.MEDIA_ROOT = str(tmp_path)
        image_bytes = BytesIO()
        Image.new("RGB", (16, 16), color="teal").save(image_bytes, format="PNG")
        upload = SimpleUploadedFile(
            "photo.html",
            image_bytes.getvalue(),
            content_type="image/png",
        )

        listing = listing_factory(
            title="Owner Key Listing",
            organization=org,
            featured_image=upload,
        )

        assert listing.featured_image.name.startswith(
            f"org/{org.id.hex}/listings/images/"
        )
        assert listing.featured_image.name.endswith(".png")
        assert not listing.featured_image.name.endswith(".html")

    @pytest.mark.parametrize("storage_missing", [False, True])
    def test_upload_refuses_an_unsaved_organization(
        self, storage_missing, tmp_path, settings
    ):
        """A preallocated organization UUID does not make the owner saved."""
        settings.MEDIA_ROOT = str(tmp_path)
        image_bytes = BytesIO()
        Image.new("RGB", (16, 16), color="teal").save(image_bytes, format="PNG")
        organization = Organization(name="Unsaved", slug="unsaved")
        listing = ConcreteListing(title="Unsaved Owner", organization=organization)

        storage_seam = (
            patch(
                "quickscale_modules_listings._storage.storage_services",
                return_value=None,
            )
            if storage_missing
            else nullcontext()
        )
        with (
            storage_seam,
            pytest.raises((StorageError, ValueError), match="must be saved"),
        ):
            listing.featured_image.save(
                "photo.png",
                SimpleUploadedFile(
                    "photo.png",
                    image_bytes.getvalue(),
                    content_type="image/png",
                ),
                save=False,
            )

    @pytest.mark.parametrize("storage_missing", [False, True])
    def test_upload_accepts_a_string_form_organization_uuid(
        self, storage_missing, org, tmp_path, settings
    ):
        """A bare UUID string id is a saved owner in either builder path."""
        settings.MEDIA_ROOT = str(tmp_path)
        image_bytes = BytesIO()
        Image.new("RGB", (16, 16), color="teal").save(image_bytes, format="PNG")
        listing = ConcreteListing(
            title="String UUID Owner",
            organization_id=str(org.pk),
        )
        storage_seam = (
            patch(
                "quickscale_modules_listings._storage.storage_services",
                return_value=None,
            )
            if storage_missing
            else nullcontext()
        )

        with storage_seam:
            listing.featured_image.save(
                "photo.png",
                SimpleUploadedFile(
                    "photo.png",
                    image_bytes.getvalue(),
                    content_type="image/png",
                ),
                save=False,
            )

        assert listing.featured_image.name.startswith(
            f"org/{org.id.hex}/listings/images/"
        )

    def test_upload_path_falls_back_to_the_same_owner_segment(self, org):
        """With storage off, the local builder keeps the owner prefix."""
        instance = SimpleNamespace(organization_id=org.id)

        with patch(
            "quickscale_modules_listings._storage.storage_services",
            return_value=None,
        ):
            path = listing_featured_image_upload_to(instance, "photo.png")

        assert path.startswith(f"org/{org.id.hex}/listings/images/")
        assert path.endswith(".bin")

    def test_legacy_stored_key_remains_readable(self, listing_factory):
        """A pre-owner key stored before this change still resolves."""
        listing = listing_factory(featured_image="listings/images/legacy.jpg")

        assert listing.featured_image.name == "listings/images/legacy.jpg"
        assert listing.featured_image.url.endswith("/listings/images/legacy.jpg")

    def test_featured_image_url_uses_the_public_media_base(
        self, listing_factory, settings
    ) -> None:
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"
        settings.MEDIA_URL = "/media/"
        listing = listing_factory(featured_image="listings/images/legacy.jpg")

        assert listing.get_featured_image_url() == (
            "https://cdn.example.com/media/listings/images/legacy.jpg"
        )

    def test_featured_image_url_encodes_a_legacy_stored_key(
        self, listing_factory, settings
    ) -> None:
        """A raw legacy key's delimiters stay part of the path, not a suffix."""
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"
        settings.MEDIA_URL = "/media/"
        listing = listing_factory(featured_image="listings/images/legacy #1.jpg")

        assert listing.get_featured_image_url() == (
            "https://cdn.example.com/media/listings/images/legacy%20%231.jpg"
        )

    def test_public_media_url_falls_back_to_media_url(self, settings) -> None:
        from quickscale_modules_listings import _storage

        settings.MEDIA_URL = "uploads"
        with patch.object(_storage, "storage_services", return_value=None):
            assert _storage.build_public_media_url("") == ""
            assert (
                _storage.build_public_media_url("https://other.example/hero.png")
                == "https://other.example/hero.png"
            )
            assert _storage.build_public_media_url("/media/hero.png") == (
                "/media/hero.png"
            )
            assert _storage.build_public_media_url("listings/hero.png") == (
                "/uploads/listings/hero.png"
            )

        settings.MEDIA_URL = "https://cdn.example.com/media"
        with patch.object(_storage, "storage_services", return_value=None):
            assert _storage.build_public_media_url("listings/hero.png") == (
                "https://cdn.example.com/media/listings/hero.png"
            )

        settings.MEDIA_URL = "/media/"
        settings.MEDIA_URL_SUFFIX = "?x=1#f"
        with patch.object(_storage, "storage_services", return_value=None):
            assert _storage.build_public_media_url("listings/hero.png") == (
                "/media/listings/hero.png?x=1#f"
            )


@pytest.mark.django_db
class TestListingModel:
    """Additional model tests for edge cases"""

    def test_decimal_price_precision(self, db):
        """Test price field handles decimal precision correctly"""
        system_org = Organization.objects.get_system_org()
        listing = ConcreteListing.objects.create(
            title="Precise Price",
            price=Decimal("999999999.99"),
            organization=system_org,
        )
        listing.refresh_from_db()
        assert listing.price == Decimal("999999999.99")

    def test_description_blank(self, db):
        """Test description can be blank"""
        system_org = Organization.objects.get_system_org()
        listing = ConcreteListing.objects.create(
            title="No Description",
            description="",
            organization=system_org,
        )
        assert listing.description == ""

    def test_long_description(self, db):
        """Test description can handle long text"""
        system_org = Organization.objects.get_system_org()
        long_text = "A" * 10000
        listing = ConcreteListing.objects.create(
            title="Long Description",
            description=long_text,
            organization=system_org,
        )
        listing.refresh_from_db()
        assert listing.description == long_text

    @pytest.mark.django_db
    def test_multiple_abstract_subclasses_can_coexist(self, db):
        """CR-001: Multiple AbstractListing subclasses must not collide.

        Each subclass uses a per-subclass ``related_name``
        (``%(class)s_listings``) so the reverse relation from Organization
        is unique per model.
        """
        from tests.listing_app.models import AlternateListing

        system_org = Organization.objects.get_system_org()
        ConcreteListing.objects.create(
            title="Concrete One", slug="concrete-one", organization=system_org
        )
        AlternateListing.objects.create(
            title="Alternate One", slug="alt-one", organization=system_org
        )

        assert ConcreteListing.all_objects.count() == 1, (
            "ConcreteListing should have 1 row"
        )
        assert AlternateListing.all_objects.count() == 1, (
            "AlternateListing should have 1 row"
        )
        assert (
            ConcreteListing.all_objects.first() is not None
            and AlternateListing.all_objects.first() is not None
        ), "Both subclass instances should exist"

    def test_abstract_listing_index_names_do_not_collide(self):
        """Two concrete AbstractListing subclasses must have
        distinct resolved index names that are unique and fit within
        Django's portable 30-character limit.

        Unnamed indexes on abstract models cause Django to auto-generate
        collision-safe names (``%(app_label)s_%(class)s_...``) that are
        unique per concrete subclass and fit within the portable 30-char
        maximum recommended for cross-database compatibility.
        """
        from tests.listing_app.models import AlternateListing

        concrete_names = {idx.name for idx in ConcreteListing._meta.indexes}
        alternate_names = {idx.name for idx in AlternateListing._meta.indexes}
        collision = concrete_names & alternate_names
        assert not collision, (
            f"ConcreteListing and AlternateListing share resolved index "
            f"names: {collision}"
        )
        for name in concrete_names | alternate_names:
            assert len(name) <= 30, (
                f"Index name {name!r} is {len(name)} chars, expected <=30"
            )

    def test_abstract_listing_indexes_pass_system_checks(self):
        """Django system checks pass for two subclasses
        with collision-safe auto-generated index names.

        Asserts zero index-related errors (models.E034, models.E035, etc.)
        across the full system check suite.
        """
        from django.core.checks import run_checks
        from tests.listing_app.models import AlternateListing

        # Force model-cls resolution for both subclasses by accessing _meta.
        _ = ConcreteListing._meta.indexes  # noqa
        _ = AlternateListing._meta.indexes  # noqa

        errors = run_checks(include_deployment_checks=True)
        # Fail on ANY index-related Django system check error
        # (models.E034 index-name collision, models.E035 index too long,
        # models.W006/W007/W008, etc.) https://docs.djangoproject.com/en/6.0/ref/checks/
        index_errors = [
            e
            for e in (errors or [])
            if e.id is not None
            and e.id.startswith("models.E")
            and ("index" in e.id.lower() or "index" in e.msg.lower())
        ]
        assert not index_errors, (
            f"Django system check flagged index-related errors: "
            f"{[(e.id, e.msg) for e in index_errors]}"
        )

    @pytest.mark.skipif(
        not _LISTING_IS_POSTGRES,
        reason="Physical index name check requires PostgreSQL.",
    )
    def test_listing_physical_index_names(self, db):
        """Built-in Listing has exact baseline physical
        index names on the fresh PostgreSQL schema.

        Verifies that ``qs_listings_listing_pub_idx``,
        ``qs_listings_listing_status_idx``, and ``qs_listings_listing_slug_idx``
        exist on the ``quickscale_listings_listing`` table so that
        ProjectState and the migration catalog remain unchanged.
        """
        from django.db import connection

        table = "quickscale_listings_listing"
        expected = {
            "qs_listings_listing_pub_idx",
            "qs_listings_listing_status_idx",
            "qs_listings_listing_slug_idx",
        }
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT indexname
                FROM pg_indexes
                WHERE tablename = %s
                  AND indexname = ANY(%s)
                """,
                [table, list(expected)],
            )
            found = {row[0] for row in cursor.fetchall()}
        missing = expected - found
        assert not missing, (
            f"Built-in Listing table {table} is missing physical indexes: "
            f"{missing}.  Listing.Meta must override index names with the "
            f"exact baseline to keep ProjectState unchanged."
        )
