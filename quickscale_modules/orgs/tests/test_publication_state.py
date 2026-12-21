"""Publication-marker behavior of the shared orgs publication-state helper.

The helper lives in ``quickscale_modules_orgs._publication_state`` and is
re-exported from ``models.py`` for Blog and Listings saves. These controls
exercise it through ``ProjectListing``, the orgs suite's own
``AbstractListing`` subclass, so the Orgs lane covers the extracted module.
"""

from decimal import Decimal

import pytest
from django.utils import timezone

from quickscale_modules_orgs.current_org import org_scope
from tests.project_tenant_app.models import ProjectListing


def _create_listing(org, **kwargs):
    """Create a ProjectListing inside the organization scope."""
    defaults = {"title": "Publication State Listing", "organization": org}
    defaults.update(kwargs)
    with org_scope(org):
        return ProjectListing.all_objects.create(**defaults)


@pytest.mark.django_db
class TestPublicationState:
    """Partial saves follow the persisted status; real transitions stamp."""

    def test_creation_with_published_status_stamps_markers(self, org):
        """Creating a published listing stamps the timestamp and marker."""
        listing = _create_listing(org, status="published")

        assert listing.status == "published"
        assert listing.published_at is not None
        assert listing.ever_published is True

    def test_price_only_save_with_unsaved_published_status_records_nothing(self, org):
        """A staged published status never publishes through a price save."""
        listing = _create_listing(org, status="draft")
        listing.status = "published"
        listing.published_at = timezone.now()
        listing.price = Decimal("42.00")

        with org_scope(org):
            listing.save(update_fields=["price"])
            listing.refresh_from_db()

        assert listing.status == "draft"
        assert listing.published_at is None
        assert listing.ever_published is False
        assert listing.price == Decimal("42.00")

    def test_status_only_publish_stamps_first_publication(self, org):
        """A save writing status stamps the first publication once."""
        listing = _create_listing(org, status="draft")
        listing.status = "published"

        with org_scope(org):
            listing.save(update_fields=["status"])
            listing.refresh_from_db()

        assert listing.status == "published"
        assert listing.published_at is not None
        assert listing.ever_published is True

    def test_status_only_republication_keeps_the_stored_published_at(self, org):
        """A status-only republication never restamps the first publication."""
        listing = _create_listing(org, status="published")
        published_at = listing.published_at
        assert published_at is not None

        with org_scope(org):
            listing.status = "draft"
            listing.save()
            listing.published_at = None
            listing.status = "published"
            listing.save(update_fields=["status"])
            listing.refresh_from_db()

        assert listing.status == "published"
        assert listing.published_at == published_at
        assert listing.ever_published is True

    def test_price_only_save_with_unsaved_withdrawal_keeps_published_row(self, org):
        """A staged withdrawal never withdraws through a price save."""
        listing = _create_listing(org, status="published")
        published_at = listing.published_at
        listing.status = "draft"
        listing.price = Decimal("42.00")

        with org_scope(org):
            listing.save(update_fields=["price"])
            listing.refresh_from_db()

        assert listing.status == "published"
        assert listing.published_at == published_at
        assert listing.ever_published is True

    def test_explicit_status_and_timestamp_save_keeps_explicit_timestamp(self, org):
        """A save writing both fields follows the instance values."""
        listing = _create_listing(org, status="published")
        published_at = listing.published_at
        assert published_at is not None

        with org_scope(org):
            listing.save(update_fields=["status", "published_at"], force_update=True)
            listing.refresh_from_db()

        assert listing.published_at == published_at
        assert listing.ever_published is True

    def test_pre_marker_row_gains_marker_when_timestamp_is_cleared(self, org):
        """A persisted timestamp sets the marker even when this save clears it."""
        listing = _create_listing(org, status="published")
        with org_scope(org):
            ProjectListing.all_objects.filter(pk=listing.pk).update(
                ever_published=False, status="archived"
            )
            listing.refresh_from_db()
        assert listing.ever_published is False
        assert listing.published_at is not None
        listing.published_at = None

        with org_scope(org):
            listing.save(update_fields=["published_at"])
            listing.refresh_from_db()

        assert listing.published_at is None
        assert listing.ever_published is True

    def test_draft_created_with_timestamp_gains_marker(self, org):
        """An explicitly written timestamp at creation sets the marker."""
        stamp = timezone.now()
        listing = _create_listing(org, status="draft", published_at=stamp)

        assert listing.published_at == stamp
        assert listing.ever_published is True

    def test_published_row_without_timestamp_gains_marker_on_price_save(self, org):
        """A persisted published status sets the marker without a new stamp."""
        listing = _create_listing(org, status="published")
        with org_scope(org):
            ProjectListing.all_objects.filter(pk=listing.pk).update(
                ever_published=False, published_at=None
            )
            listing.refresh_from_db()
        listing.price = Decimal("42.00")

        with org_scope(org):
            listing.save(update_fields=["price"])
            listing.refresh_from_db()

        assert listing.status == "published"
        assert listing.published_at is None
        assert listing.ever_published is True

    def test_slug_rename_partial_save_records_previous_slug_once(self, org):
        """Renaming a slug by partial save records each previous slug once."""
        listing = _create_listing(org, status="published", slug="first-slug")

        with org_scope(org):
            listing.slug = "second-slug"
            listing.save(update_fields=["slug"])
            listing.slug = "first-slug"
            listing.save(update_fields=["slug"])
            listing.slug = "second-slug"
            listing.save(update_fields=["slug"])
            listing.refresh_from_db()

        assert listing.slug == "second-slug"
        assert listing.slug_history == ["first-slug", "second-slug"]
