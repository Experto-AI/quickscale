"""Tests for the listings SEO context objects."""

from __future__ import annotations

import pytest
from django.test import override_settings
from django.urls import reverse


@pytest.mark.django_db
class TestListingSeo:
    """Each public listings route passes a complete seo context."""

    def test_list_seo(self, client, published_listing) -> None:
        response = client.get(reverse("concrete_listing_list"))

        seo = response.context["seo"]
        assert seo["title"] == "Listings"
        assert seo["canonical"] == "http://testserver/concrete/"
        assert seo["noindex"] is False

    def test_filtered_list_is_noindex(self, client, published_listing) -> None:
        response = client.get(reverse("concrete_listing_list") + "?price_min=100")

        seo = response.context["seo"]
        assert seo["noindex"] is True
        assert seo["canonical"] == "http://testserver/concrete/"

    def test_page_two_is_noindex(self, client, listing_factory, settings) -> None:
        settings.QS_LISTINGS_PER_PAGE = 2
        for index in range(3):
            listing_factory(title=f"Listing {index}", status="published")

        response = client.get(reverse("concrete_listing_list") + "?page=2")

        seo = response.context["seo"]
        assert seo["noindex"] is True
        assert seo["canonical"] == "http://testserver/concrete/"

    def test_detail_seo(self, client, published_listing) -> None:
        response = client.get(
            reverse("concrete_listing_detail", args=[published_listing.slug])
        )

        seo = response.context["seo"]
        assert seo["title"] == published_listing.title
        assert seo["description"] == published_listing.description
        assert seo["canonical"] == (
            f"http://testserver{published_listing.get_absolute_url()}"
        )
        assert seo["noindex"] is False

        json_ld = seo["json_ld"]
        assert json_ld["@type"] == "Product"
        assert json_ld["name"] == published_listing.title
        assert json_ld["url"] == (
            f"http://testserver{published_listing.get_absolute_url()}"
        )
        assert json_ld["offers"]["price"] == "250.00"
        assert json_ld["offers"]["priceCurrency"] == "USD"

    def test_detail_seo_image_uses_the_public_media_base(
        self, client, listing_factory, settings
    ) -> None:
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"
        listing = listing_factory(
            status="published",
            featured_image="listings/images/legacy.jpg",
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert response.context["seo"]["image"] == (
            "https://cdn.example.com/media/listings/images/legacy.jpg"
        )

    def test_detail_json_ld_omits_offers_without_a_price(
        self, client, listing_factory
    ) -> None:
        listing = listing_factory(
            title="Contact Listing",
            status="published",
            price=None,
        )

        response = client.get(reverse("concrete_listing_detail", args=[listing.slug]))

        assert "offers" not in response.context["seo"]["json_ld"]


@pytest.mark.django_db
class TestListingCanonicalOrigin:
    """With a configured origin, public URLs share it on every host."""

    def test_list_canonical_uses_the_configured_origin(
        self, client, published_listing
    ) -> None:
        with override_settings(
            QS_SITE_BASE_URL="https://example.com",
            ALLOWED_HOSTS=["testserver", "other.example.org"],
        ):
            response = client.get(
                reverse("concrete_listing_list"), HTTP_HOST="other.example.org"
            )

        assert response.context["seo"]["canonical"] == "https://example.com/concrete/"

    def test_detail_canonical_and_json_ld_use_the_configured_origin(
        self, client, published_listing
    ) -> None:
        with override_settings(
            QS_SITE_BASE_URL="https://example.com",
            ALLOWED_HOSTS=["testserver", "other.example.org"],
        ):
            response = client.get(
                reverse("concrete_listing_detail", args=[published_listing.slug]),
                HTTP_HOST="other.example.org",
            )

        canonical = f"https://example.com{published_listing.get_absolute_url()}"
        seo = response.context["seo"]
        assert seo["canonical"] == canonical
        assert seo["json_ld"]["url"] == canonical
        assert seo["json_ld"]["offers"]["url"] == canonical

    def test_detail_relative_image_joins_the_configured_origin(
        self, client, listing_factory
    ) -> None:
        listing = listing_factory(
            status="published",
            featured_image="listings/images/legacy.jpg",
        )

        with override_settings(
            QS_SITE_BASE_URL="https://example.com",
            ALLOWED_HOSTS=["testserver", "other.example.org"],
        ):
            response = client.get(
                reverse("concrete_listing_detail", args=[listing.slug]),
                HTTP_HOST="other.example.org",
            )

        image = response.context["seo"]["image"]
        assert image.startswith("https://example.com/")
        assert image.endswith("legacy.jpg")
        assert response.context["seo"]["json_ld"]["image"] == image

    def test_detail_cdn_image_is_unchanged_by_the_configured_origin(
        self, client, listing_factory, settings
    ) -> None:
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"
        listing = listing_factory(
            status="published",
            featured_image="listings/images/legacy.jpg",
        )

        with override_settings(
            QS_SITE_BASE_URL="https://example.com",
            ALLOWED_HOSTS=["testserver", "other.example.org"],
        ):
            response = client.get(
                reverse("concrete_listing_detail", args=[listing.slug]),
                HTTP_HOST="other.example.org",
            )

        assert response.context["seo"]["image"] == (
            "https://cdn.example.com/media/listings/images/legacy.jpg"
        )
