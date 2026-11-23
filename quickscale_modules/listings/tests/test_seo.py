"""Tests for the listings SEO context objects."""

from __future__ import annotations

import pytest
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
