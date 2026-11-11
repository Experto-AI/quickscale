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
