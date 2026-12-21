"""Tests for listing views"""

from decimal import Decimal

import pytest
from django.urls import reverse

from quickscale_ui.testing import htmx_request


@pytest.mark.django_db
class TestListingListView:
    """Tests for ListingListView"""

    def test_listing_list_view_displays_published_only(
        self, client, published_listing, draft_listing
    ):
        """Test list view only displays published listings"""
        response = client.get(reverse("concrete_listing_list"))
        assert response.status_code == 200
        assert "Published Listing" in str(response.content)
        assert "Draft Listing" not in str(response.content)

    def test_listing_list_view_empty(self, client, db):
        """Test list view with no listings"""
        response = client.get(reverse("concrete_listing_list"))
        assert response.status_code == 200
        assert "No listings available" in str(response.content)
        assert 'class="qs-empty"' in str(response.content)

    def test_listing_list_uses_runtime_listings_per_page_setting(
        self,
        client,
        listing_factory,
        settings,
    ):
        """Test list pagination reads QS_LISTINGS_PER_PAGE at runtime."""
        settings.QS_LISTINGS_PER_PAGE = 2
        for index in range(3):
            listing_factory(title=f"Listing {index}", status="published")

        response = client.get(reverse("concrete_listing_list"))

        assert response.status_code == 200
        assert response.context["paginator"].per_page == 2
        assert len(response.context["page_obj"].object_list) == 2
        assert response.context["is_paginated"] is True
        assert 'class="qs-pagination"' in response.content.decode()

    def test_pagination_links_preserve_the_plain_get_filters(
        self, client, listing_factory, settings
    ):
        """Pagination links keep the active filter values in the query string."""
        settings.QS_LISTINGS_PER_PAGE = 2
        for index in range(3):
            listing_factory(
                title=f"Listing {index}",
                status="published",
                price=Decimal("150.00"),
            )

        response = client.get(reverse("concrete_listing_list") + "?price_min=100")

        assert response.status_code == 200
        html = response.content.decode()
        assert "page=2" in html
        assert "price_min=100" in html
        assert 'href="?price_min=100&amp;page=2"' in html

    # An invalid QS_LISTINGS_PER_PAGE is refused by the generic startup check
    # (rule 3) before a request runs; that behavior is covered by the core
    # check tests and by test_apps.py's registration test.

    def test_filter_by_price_min(self, client, listing_factory):
        """Test filtering by minimum price"""
        listing_factory(title="Cheap", status="published", price=Decimal("50.00"))
        listing_factory(title="Expensive", status="published", price=Decimal("200.00"))

        response = client.get(reverse("concrete_listing_list") + "?price_min=100")
        assert response.status_code == 200
        assert "Expensive" in str(response.content)
        assert "Cheap" not in str(response.content)

    def test_filter_by_price_max(self, client, listing_factory):
        """Test filtering by maximum price"""
        listing_factory(title="Cheap", status="published", price=Decimal("50.00"))
        listing_factory(title="Expensive", status="published", price=Decimal("200.00"))

        response = client.get(reverse("concrete_listing_list") + "?price_max=100")
        assert response.status_code == 200
        assert "Cheap" in str(response.content)
        assert "Expensive" not in str(response.content)

    def test_filter_by_price_range(self, client, listing_factory):
        """Test filtering by price range"""
        listing_factory(title="Cheap", status="published", price=Decimal("50.00"))
        listing_factory(title="Medium", status="published", price=Decimal("150.00"))
        listing_factory(title="Expensive", status="published", price=Decimal("300.00"))

        response = client.get(
            reverse("concrete_listing_list") + "?price_min=100&price_max=200"
        )
        assert response.status_code == 200
        assert "Medium" in str(response.content)
        assert "Cheap" not in str(response.content)
        assert "Expensive" not in str(response.content)

    def test_filter_by_location(self, client, listing_factory):
        """Test filtering by location (case-insensitive)"""
        listing_factory(
            title="NYC Property", status="published", location="New York City"
        )
        listing_factory(title="LA Property", status="published", location="Los Angeles")

        response = client.get(reverse("concrete_listing_list") + "?location=new+york")
        assert response.status_code == 200
        assert "NYC Property" in str(response.content)
        assert "LA Property" not in str(response.content)

    def test_filter_by_status(self, client, listing_factory):
        """Test filtering by status - list view shows only published by default"""
        listing_factory(title="Published Item", status="published")
        listing_factory(title="Sold Item", status="sold")

        response = client.get(reverse("concrete_listing_list") + "?status=published")
        assert response.status_code == 200
        assert "Published Item" in str(response.content)
        # Sold items shouldn't show in listing content
        assert "Sold Item" not in str(response.content)

    def test_listing_list_omits_legacy_unroutable_published_listings(
        self, client, listing_factory
    ):
        """A legacy published row without a routable slug never reaches the list."""
        listing_factory(title="Routable Listing", status="published")
        legacy = listing_factory(title="Legacy Listing", status="published")
        type(legacy).all_objects.filter(pk=legacy.pk).update(slug="")

        response = client.get(reverse("concrete_listing_list"))

        assert response.status_code == 200
        html = response.content.decode()
        assert "Routable Listing" in html
        assert "Legacy Listing" not in html

    def test_sold_is_not_offered_and_old_sold_query_exposes_nothing(
        self, client, listing_factory
    ):
        """The public page offers no Sold choice and sold queries stay empty."""
        listing_factory(title="Published Item", status="published")
        listing_factory(title="Sold Item", status="sold")

        response = client.get(reverse("concrete_listing_list"))
        html = response.content.decode()
        assert response.status_code == 200
        assert '<option value="published"' in html
        assert '<option value="sold"' not in html

        sold_response = client.get(reverse("concrete_listing_list") + "?status=sold")
        sold_html = sold_response.content.decode()
        assert sold_response.status_code == 200
        assert "Sold Item" not in sold_html
        assert "Published Item" not in sold_html

    def test_htmx_fragment_carries_the_head_state(self, client, listing_factory):
        """The results fragment carries the seo state a direct load renders."""
        listing_factory(title="Head Listing", status="published")

        filtered = htmx_request(
            client,
            "get",
            reverse("concrete_listing_list") + "?location=Somewhere",
            current_url=reverse("concrete_listing_list"),
            target="listing-results",
        )
        filtered_html = filtered.content.decode()
        assert "data-qs-head" in filtered_html
        assert 'data-title="Listings"' in filtered_html
        assert 'data-canonical="http://testserver/concrete/"' in filtered_html
        assert 'data-noindex="true"' in filtered_html
        assert 'data-qs-form="#listing-filter-form"' in filtered_html
        assert 'data-location="Somewhere"' in filtered_html
        assert 'data-price-min=""' in filtered_html

        unfiltered = htmx_request(
            client,
            "get",
            reverse("concrete_listing_list"),
            current_url=reverse("concrete_listing_list"),
            target="listing-results",
        )
        assert 'data-noindex="false"' in unfiltered.content.decode()

    def test_clear_filters_link_swaps_results_instead_of_reloading(
        self, client, published_listing
    ):
        """Both Clear controls are enhanced htmx swaps with a plain-GET fallback."""
        response = client.get(reverse("concrete_listing_list"))
        html = response.content.decode()

        assert response.status_code == 200
        # The filter form's own push plus the enhanced Clear link's explicit
        # push (explicit so the form's inherited push cannot leak a denied
        # Clear into history; the kit middleware answers denials with
        # HX-Push-Url: false).
        assert html.count('hx-push-url="true"') == 2
        assert 'href="/concrete/" hx-get="/concrete/"' in html
        assert 'id="listing-filter-form"' in html
        assert 'data-qs-form="#listing-filter-form"' in html

    def test_clear_filters_render_on_an_apostrophe_mount(
        self, client, published_listing
    ):
        """A mount path containing an apostrophe still renders both controls."""
        response = client.get(reverse("apostrophe_listing_list"))
        assert response.status_code == 200
        html = response.content.decode()
        assert 'hx-get="/owner&#x27;s-properties/"' in html
        assert html.count('hx-push-url="true"') == 2

        fragment = htmx_request(
            client,
            "get",
            reverse("apostrophe_listing_list") + "?location=NoSuchPlace",
            current_url=reverse("apostrophe_listing_list"),
        )
        assert fragment.status_code == 200
        assert 'hx-get="/owner&#x27;s-properties/"' in fragment.content.decode()

    def test_combined_filters(self, client, listing_factory):
        """Test multiple filters combined"""
        listing_factory(
            title="Match",
            status="published",
            price=Decimal("150.00"),
            location="New York",
        )
        listing_factory(
            title="Wrong Price",
            status="published",
            price=Decimal("500.00"),
            location="New York",
        )
        listing_factory(
            title="Wrong Location",
            status="published",
            price=Decimal("150.00"),
            location="Los Angeles",
        )

        response = client.get(
            reverse("concrete_listing_list")
            + "?price_min=100&price_max=200&location=New+York"
        )
        assert response.status_code == 200
        assert "Match" in str(response.content)
        assert "Wrong Price" not in str(response.content)
        assert "Wrong Location" not in str(response.content)

    def test_filter_params_in_context(self, client, listing_factory):
        """Test filter params are passed to context"""
        listing_factory(title="Test", status="published")
        response = client.get(
            reverse("concrete_listing_list") + "?price_min=100&location=NYC"
        )
        assert response.status_code == 200
        assert response.context["filter_params"]["price_min"] == "100"
        assert response.context["filter_params"]["location"] == "NYC"

    def test_anonymous_list_shows_system_org_listings_only(
        self, client, db, listing_factory, org
    ):
        """Anonymous list must show System-org published listings,
        but hide non-System org published listings (D2)."""
        from quickscale_modules_orgs.current_org import reset_current_org_id

        reset_current_org_id()

        # Create listings — the factory persists them; we only need them to
        # exist in the DB to verify the view's scoping behavior.
        listing_factory(title="System Listing", status="published")
        listing_factory(
            title="Other Org Listing",
            status="published",
            organization=org,
        )

        response = client.get(reverse("concrete_listing_list"))
        assert response.status_code == 200
        assert "System Listing" in str(response.content)
        assert "Other Org Listing" not in str(response.content)

    def test_listing_list_uses_shared_filterset_factory(
        self, client, listing_factory, monkeypatch
    ):
        """The base list view should route filtering through the shared filterset."""
        listing_factory(title="Published Listing", status="published")
        calls: dict[str, bool] = {"used": False}

        class RecordingFilterSet:
            def __init__(self, data=None, queryset=None):
                del data
                calls["used"] = True
                self.qs = queryset.none()

        monkeypatch.setattr(
            "quickscale_modules_listings.views.get_listing_filter",
            lambda model: RecordingFilterSet,
        )

        response = client.get(reverse("concrete_listing_list"))

        assert response.status_code == 200
        assert calls["used"] is True
        assert "Published Listing" not in str(response.content)

    def test_htmx_filter_request_returns_the_results_fragment(
        self, client, listing_factory
    ):
        """An htmx GET answers with the results partial from the page URL."""
        listing_factory(
            title="Matching Listing", status="published", price=Decimal("150.00")
        )
        listing_factory(
            title="Other Listing", status="published", price=Decimal("50.00")
        )

        response = htmx_request(
            client,
            "get",
            reverse("concrete_listing_list") + "?price_min=100",
            current_url=reverse("concrete_listing_list"),
            target="listing-results",
        )

        assert response.status_code == 200
        assert "HX-Request" in response["Vary"]
        html = response.content.decode()
        assert "Matching Listing" in html
        assert "Other Listing" not in html
        # The page chrome and the filter card stay out of the fragment.
        assert "Filter listings" not in html
        assert "QuickScale listings" not in html
        assert "<html" not in html

    def test_plain_get_returns_the_full_page(self, client, published_listing):
        """A request without htmx headers gets the page that owns the fragment."""
        response = client.get(reverse("concrete_listing_list"))

        assert response.status_code == 200
        assert "HX-Request" in response["Vary"]
        html = response.content.decode()
        assert "<html" in html
        assert "Filter listings" in html
        assert "Published Listing" in html
        assert 'id="listing-results"' in html

    def test_history_restore_returns_the_full_page(self, client, published_listing):
        """A history restore misses the fragment and must get the full page."""
        response = htmx_request(
            client,
            "get",
            reverse("concrete_listing_list"),
            history_restore=True,
        )

        assert response.status_code == 200
        html = response.content.decode()
        assert "<html" in html
        assert "Filter listings" in html
        assert "Published Listing" in html

    def test_htmx_request_without_matches_returns_the_empty_state_fragment(
        self, client, db
    ):
        """The empty state belongs to the results fragment too."""
        response = htmx_request(client, "get", reverse("concrete_listing_list"))

        assert response.status_code == 200
        html = response.content.decode()
        assert 'class="qs-empty"' in html
        assert "No listings available" in html
        assert "Filter listings" not in html

    def test_htmx_filtered_empty_fragment_keeps_the_clear_filters_link(
        self, client, db
    ):
        """The fragment resolves its own URL instead of rendering an inert button."""
        response = htmx_request(
            client,
            "get",
            reverse("concrete_listing_list") + "?location=NoSuchPlace",
            current_url=reverse("concrete_listing_list"),
        )

        assert response.status_code == 200
        html = response.content.decode()
        assert "No listing matches these filters" in html
        assert '<a class="qs-btn qs-btn-primary" href="/concrete/"' in html
        assert 'hx-get="/concrete/"' in html
        assert 'hx-push-url="true">Clear filters</a>' in html


@pytest.mark.django_db
class TestListingDetailView:
    """Tests for ListingDetailView"""

    def test_listing_detail_view(self, client, published_listing):
        """Test detail view for published listing"""
        response = client.get(
            reverse("concrete_listing_detail", args=[published_listing.slug])
        )
        assert response.status_code == 200
        assert "Published Listing" in str(response.content)

    def test_listing_detail_draft_returns_404(self, client, draft_listing):
        """Test detail view for draft listing returns 404"""
        response = client.get(
            reverse("concrete_listing_detail", args=[draft_listing.slug])
        )
        assert response.status_code == 404

    @pytest.mark.parametrize("hidden_status", ["draft", "sold", "archived"])
    def test_listing_detail_previously_published_hidden_returns_410(
        self, client, listing_factory, hidden_status
    ):
        """A listing published once and made non-public returns 410 Gone."""
        from quickscale_modules_orgs.current_org import org_scope

        listing = listing_factory(title="Withdrawn Listing", status="published")
        with org_scope(listing.organization):
            listing.status = hidden_status
            listing.save()

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 410

    def test_listing_detail_renamed_slug_redirects_permanently(
        self, client, listing_factory
    ):
        """Every previous slug of a published listing permanently redirects."""
        from quickscale_modules_orgs.current_org import org_scope

        listing = listing_factory(
            title="Renamed Listing",
            slug="first-listing-slug",
            status="published",
        )
        with org_scope(listing.organization):
            listing.slug = "second-listing-slug"
            listing.save()
            listing.slug = "third-listing-slug"
            listing.save()

        for old_slug in ("first-listing-slug", "second-listing-slug"):
            response = client.get(reverse("concrete_listing_detail", args=[old_slug]))

            assert response.status_code == 301
            assert response["Location"] == listing.get_absolute_url()

    def test_listing_detail_renamed_slug_of_hidden_listing_returns_410(
        self, client, listing_factory
    ):
        """An old slug of a withdrawn listing returns 410, never a redirect."""
        from quickscale_modules_orgs.current_org import org_scope

        listing = listing_factory(
            title="Hidden Renamed Listing",
            slug="hidden-old-listing-slug",
            status="published",
        )
        with org_scope(listing.organization):
            listing.slug = "hidden-new-listing-slug"
            listing.save()
            listing.status = "archived"
            listing.save()

        response = client.get(
            reverse("concrete_listing_detail", args=["hidden-old-listing-slug"])
        )

        assert response.status_code == 410

    def test_listing_detail_unroutable_alias_410s_until_repaired(
        self, client, listing_factory
    ):
        """An old slug answers 410 while the current slug cannot route, 301 after repair."""
        from quickscale_modules_orgs.current_org import org_scope

        listing = listing_factory(
            title="Unroutable Alias Listing",
            slug="unroutable-old-listing-slug",
            status="published",
        )
        with org_scope(listing.organization):
            listing.slug = "unroutable-new-listing-slug"
            listing.save()
        type(listing).all_objects.filter(pk=listing.pk).update(slug="")

        response = client.get(
            reverse("concrete_listing_detail", args=["unroutable-old-listing-slug"])
        )
        assert response.status_code == 410

        type(listing).all_objects.filter(pk=listing.pk).update(
            slug="unroutable-new-listing-slug"
        )
        response = client.get(
            reverse("concrete_listing_detail", args=["unroutable-old-listing-slug"])
        )
        assert response.status_code == 301
        assert response["Location"] == listing.get_absolute_url()

    def test_listing_detail_current_slug_wins_over_an_older_alias(
        self, client, listing_factory
    ):
        """A new listing at an old slug serves its own page instead of a redirect."""
        from quickscale_modules_orgs.current_org import org_scope

        first = listing_factory(
            title="First Renamed Listing",
            slug="shared-listing-slug",
            status="published",
        )
        with org_scope(first.organization):
            first.slug = "first-renamed-listing-slug"
            first.save()
        listing_factory(
            title="Second Listing",
            slug="shared-listing-slug",
            status="published",
        )

        response = client.get(
            reverse("concrete_listing_detail", args=["shared-listing-slug"])
        )

        assert response.status_code == 200
        assert "Second Listing" in response.content.decode()

    def test_listing_detail_price_save_with_unsaved_published_status_stays_404(
        self, client, listing_factory
    ):
        """A price-only save with an unsaved status never marks a draft published."""
        from quickscale_modules_orgs.current_org import org_scope

        listing = listing_factory(title="Staged Publish Listing", status="draft")
        with org_scope(listing.organization):
            listing.status = "published"
            listing.price = Decimal("42.00")
            listing.save(update_fields=["price"])
            listing.refresh_from_db()
            assert listing.status == "draft"
            assert listing.published_at is None
            assert listing.ever_published is False

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 404

    def test_listing_detail_partial_publish_keeps_the_410_after_timestamp_clear(
        self, client, listing_factory
    ):
        """A partial publish and a cleared timestamp still identify a withdrawn listing."""
        from quickscale_modules_orgs.current_org import org_scope

        listing = listing_factory(title="Partially Published Listing", status="draft")
        with org_scope(listing.organization):
            listing.status = "published"
            listing.save(update_fields=["status"])
            listing.refresh_from_db()
            assert listing.published_at is not None
            assert listing.ever_published is True

            listing.status = "draft"
            listing.save(update_fields=["status"])
            listing.published_at = None
            listing.save(update_fields=["published_at"])
            listing.refresh_from_db()
            assert listing.published_at is None
            assert listing.ever_published is True

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 410

    def test_listing_detail_pre_marker_published_row_returns_410(
        self, client, listing_factory
    ):
        """A row written before ever_published existed stays 410-eligible."""
        from quickscale_modules_orgs.current_org import org_scope

        listing = listing_factory(title="Pre-Marker Listing", status="published")
        with org_scope(listing.organization):
            # Simulate an upgraded row: the column exists, the row predates it,
            # and only the retained publication timestamp identifies it.
            type(listing).objects.filter(pk=listing.pk).update(
                ever_published=False,
                status="archived",
            )
            listing.refresh_from_db()
            assert listing.ever_published is False
            assert listing.published_at is not None

            # The first post-upgrade save clears the timestamp; the persisted
            # value must still set the marker.
            listing.published_at = None
            listing.save(update_fields=["published_at"])
            listing.refresh_from_db()
            assert listing.published_at is None
            assert listing.ever_published is True

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 410

    def test_listing_detail_published_alias_wins_over_a_draft_reuse(
        self, client, listing_factory
    ):
        """A never-published draft history must not mask a published alias."""
        from quickscale_modules_orgs.current_org import org_scope

        published = listing_factory(
            title="Published Alias Listing",
            slug="reused-listing-alias",
            status="published",
        )
        with org_scope(published.organization):
            published.slug = "published-current-listing-slug"
            published.save()
        draft = listing_factory(
            title="Draft Alias Listing",
            slug="reused-listing-alias",
            status="draft",
        )
        with org_scope(draft.organization):
            draft.slug = "draft-current-listing-slug"
            draft.save()

        response = client.get(
            reverse("concrete_listing_detail", args=["reused-listing-alias"])
        )

        assert response.status_code == 301
        assert response["Location"] == published.get_absolute_url()

    def test_listing_detail_renamed_slug_is_org_scoped(
        self, client, listing_factory, org
    ):
        """An anonymous reader cannot follow another organization's alias."""
        from quickscale_modules_orgs.current_org import org_scope

        listing = listing_factory(
            title="Other Org Renamed Listing",
            slug="other-org-old-listing-slug",
            status="published",
            organization=org,
        )
        with org_scope(org):
            listing.slug = "other-org-new-listing-slug"
            listing.save()

        response = client.get(
            reverse("concrete_listing_detail", args=["other-org-old-listing-slug"])
        )

        assert response.status_code == 404

    def test_listing_detail_displays_price(self, client, published_listing):
        """Test detail view displays price"""
        response = client.get(
            reverse("concrete_listing_detail", args=[published_listing.slug])
        )
        assert response.status_code == 200
        assert "250.00" in str(response.content)

    def test_listing_detail_displays_location(self, client, published_listing):
        """Test detail view displays location"""
        response = client.get(
            reverse("concrete_listing_detail", args=[published_listing.slug])
        )
        assert response.status_code == 200
        assert "New York" in str(response.content)

    def test_listing_detail_nonexistent_returns_404(self, client, db):
        """Test detail view for nonexistent listing returns 404"""
        response = client.get(
            reverse("concrete_listing_detail", args=["nonexistent-slug"])
        )
        assert response.status_code == 404

    def test_listing_detail_contact_for_price(self, client, listing_factory):
        """Test detail view shows 'Contact for price' when price is null"""
        listing = listing_factory(
            title="No Price Listing",
            status="published",
            price=None,
        )
        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))
        assert response.status_code == 200
        assert "Contact for price" in str(response.content)

    def test_listing_detail_renders_through_the_kit(self, client, listing_factory):
        """The detail page renders kit cards and ships no module stylesheet."""
        listing = listing_factory(
            title="Styled Listing",
            status="published",
            description="# Heading\n\nStyled content",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        assert 'class="qs-card"' in html
        assert 'class="qs-card-content"' in html
        assert "Styled content" in html
        assert "quickscale_listings/css/listings.css" not in html

    def test_listing_detail_renders_the_featured_image_through_the_kit_dialog(
        self, client, listing_factory
    ):
        """The featured image opens in the kit's native-<dialog> lightbox."""
        listing = listing_factory(
            title="Gallery Listing",
            status="published",
            featured_image="listings/images/gallery.png",
            featured_image_alt="Front of the gallery",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        assert 'x-data="qsDialog"' in html
        assert '<dialog class="qs-dialog"' in html
        assert 'aria-haspopup="dialog"' in html
        assert 'data-state="closed"' in html
        assert ">View featured image</button>" in html
        dialog_heading = html.split('class="qs-dialog-title"', 1)[1].split("</h2>", 1)[
            0
        ]
        assert "Gallery Listing" in dialog_heading
        assert "{{ listing.title }}" not in html
        dialog_body = html.split('class="qs-dialog-body"', 1)[1].split("</dialog>", 1)[
            0
        ]
        assert 'src="/media/listings/images/gallery.png"' in dialog_body
        assert 'alt="Front of the gallery"' in dialog_body

    def test_listing_detail_without_a_featured_image_renders_no_dialog(
        self, client, published_listing
    ):
        """A listing without a featured image renders no lightbox."""
        response = client.get(
            reverse("concrete_listing_detail", args=[published_listing.slug])
        )

        assert response.status_code == 200
        html = response.content.decode()
        assert 'x-data="qsDialog"' not in html
        assert "<dialog" not in html

    def test_anonymous_detail_shows_system_org_listing(self, client, published_listing):
        """Anonymous detail must show System-org published listings."""
        from quickscale_modules_orgs.current_org import reset_current_org_id

        reset_current_org_id()

        response = client.get(
            reverse("concrete_listing_detail", args=[published_listing.slug])
        )
        assert response.status_code == 200

    def test_anonymous_detail_returns_404_for_non_system_org_listing(
        self, client, db, listing_factory, org
    ):
        """Anonymous detail must return 404 for non-System org listings."""
        from quickscale_modules_orgs.current_org import reset_current_org_id

        reset_current_org_id()

        other_listing = listing_factory(
            title="Other Org Listing",
            status="published",
            organization=org,
        )

        response = client.get(
            reverse("concrete_listing_detail", args=[other_listing.slug])
        )
        assert response.status_code == 404

    def test_listing_detail_escapes_inline_html_in_markdown(
        self, client, listing_factory
    ):
        """Test markdown rendering escapes raw HTML from listing description"""
        listing = listing_factory(
            title="Unsafe Listing",
            status="published",
            description="# Heading\n\n<script>alert('xss')</script>",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        assert "<script>alert('xss')</script>" not in html
        assert "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;" in html

    # ------------------------------------------------------------------
    # Markdown URI scheme sanitization
    # ------------------------------------------------------------------

    def test_listing_detail_sanitizes_javascript_markdown_links(
        self, client, listing_factory
    ):
        """Test markdown []() javascript: links are neutralized in rendered output."""
        listing = listing_factory(
            title="JS Link Listing",
            status="published",
            description="[Click](javascript:alert(1))",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        # The href must not contain javascript: — it should be neutralized to ""
        assert 'href="javascript:alert(1)"' not in html
        assert 'href=""' in html
        # Link text should still be present
        assert "Click" in html

    def test_listing_detail_sanitizes_tab_obfuscated_javascript(
        self, client, listing_factory
    ):
        """Test markdown []() links with tab-obfuscated javascript: scheme are neutralized.

        Note: the markdown parser converts control characters in URLs to
        spaces before the sanitizer sees them, so ``java\\tscript:``
        renders as ``java    script:alert(1)`` in the href.  Browsers do
        NOT strip interior spaces from URLs, so this is not an executable
        ``javascript:`` scheme — the tab-obfuscation attack is blocked by
        the markdown parser itself.  The shared sanitizer's control-char
         normalisation handles the general case when a tab reaches the
        sanitizer via a non-markdown path.
        """
        listing = listing_factory(
            title="Tab JS Link Listing",
            status="published",
            description="[Click](java\tscript:alert(1))",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="javascript:' not in html
        assert "javascript:alert(1)" not in html
        assert "Click" in html

    def test_listing_detail_sanitizes_newline_obfuscated_javascript(
        self, client, listing_factory
    ):
        """Test markdown []() links with newline-obfuscated javascript: scheme are neutralized."""
        listing = listing_factory(
            title="NL JS Link Listing",
            status="published",
            description="[Click](java\nscript:alert(1))",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="java' not in html
        assert "javascript:alert(1)" not in html
        assert "Click" in html

    def test_listing_detail_sanitizes_case_variant_javascript(
        self, client, listing_factory
    ):
        """Test markdown []() links with case-variant javascript: scheme are neutralized."""
        listing = listing_factory(
            title="Case JS Link Listing",
            status="published",
            description="[Click](JaVaScRiPt:alert(1))",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="JaVaScRiPt:alert(1)"' not in html
        assert "javascript:alert(1)" not in html
        assert "Click" in html

    def test_listing_detail_sanitizes_data_scheme(self, client, listing_factory):
        """Test markdown []() data: links are neutralized in rendered output."""
        listing = listing_factory(
            title="Data Link Listing",
            status="published",
            description="[Payload](data:text/html,test)",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="data:' not in html
        assert "Payload" in html

    def test_listing_detail_sanitizes_vbscript_scheme(self, client, listing_factory):
        """Test markdown []() vbscript: links are neutralized in rendered output."""
        listing = listing_factory(
            title="VB Link Listing",
            status="published",
            description="[VB](vbscript:msgbox(1))",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="vbscript:' not in html
        assert "VB" in html

    def test_listing_detail_preserves_https_markdown_links(
        self, client, listing_factory
    ):
        """Test legitimate https: markdown links remain clickable."""
        listing = listing_factory(
            title="Safe Link Listing",
            status="published",
            description="[Example](https://example.com/page)",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="https://example.com/page"' in html

    def test_listing_detail_preserves_mailto_markdown_links(
        self, client, listing_factory
    ):
        """Test legitimate mailto: markdown links remain clickable."""
        listing = listing_factory(
            title="Mailto Link Listing",
            status="published",
            description="[Email](mailto:user@example.com)",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="mailto:user@example.com"' in html
