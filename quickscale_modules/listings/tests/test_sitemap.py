"""Tests for the listings sitemap views."""

from __future__ import annotations

from xml.etree import ElementTree

import pytest
from django.test import override_settings
from django.urls import reverse
from quickscale_modules_listings.models import Listing
from quickscale_modules_orgs.current_org import org_scope

SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


def _locations(response) -> list[str]:
    """Return every ``<loc>`` in a sitemap response."""
    root = ElementTree.fromstring(response.content)
    return [
        element.text or ""
        for element in root.findall(f".//{{{SITEMAP_NS}}}url/{{{SITEMAP_NS}}}loc")
    ]


@pytest.mark.django_db
class TestListingSitemap:
    """The listings sitemap lists the index and published listings only."""

    def test_sitemap_route(self) -> None:
        assert reverse("quickscale_listings:sitemap") == "/listings/sitemap.xml"
        assert reverse("concrete_listing_sitemap") == "/concrete/sitemap.xml"

    def test_module_sitemap_uses_the_base_model(self, client, system_org) -> None:
        with org_scope(system_org):
            published = Listing.objects.create(
                title="Base Published",
                status="published",
                organization=system_org,
            )
            Listing.objects.create(
                title="Base Draft",
                status="draft",
                organization=system_org,
            )

        response = client.get(reverse("quickscale_listings:sitemap"))

        assert response.status_code == 200
        assert response["Content-Type"].startswith("application/xml")
        locations = _locations(response)
        assert "http://testserver/listings/" in locations
        assert f"http://testserver{published.get_absolute_url()}" in locations
        assert not any("base-draft" in location for location in locations)

    def test_concrete_sitemap_uses_the_concrete_model(
        self, client, published_listing, draft_listing
    ) -> None:
        response = client.get(reverse("concrete_listing_sitemap"))

        assert response.status_code == 200
        locations = _locations(response)
        assert "http://testserver/concrete/" in locations
        assert f"http://testserver{published_listing.get_absolute_url()}" in locations
        assert not any(
            draft_listing.get_absolute_url() in location for location in locations
        )

    def test_sitemap_omits_legacy_unroutable_published_listings(
        self, client, published_listing, listing_factory
    ) -> None:
        legacy = listing_factory(title="Legacy Sitemap Listing", status="published")
        type(legacy).all_objects.filter(pk=legacy.pk).update(slug="")

        response = client.get(reverse("concrete_listing_sitemap"))

        assert response.status_code == 200
        locations = _locations(response)
        assert f"http://testserver{published_listing.get_absolute_url()}" in locations
        assert not any("legacy-sitemap-listing" in location for location in locations)

    def test_sitemap_uses_the_configured_origin_on_every_host(
        self, client, published_listing
    ) -> None:
        with override_settings(
            QS_SITE_BASE_URL="https://example.com",
            ALLOWED_HOSTS=["testserver", "other.example.org"],
        ):
            response = client.get(
                reverse("concrete_listing_sitemap"), HTTP_HOST="other.example.org"
            )

        assert response.status_code == 200
        locations = _locations(response)
        assert "https://example.com/concrete/" in locations
        assert f"https://example.com{published_listing.get_absolute_url()}" in locations
        assert not any("testserver" in location for location in locations)

    def test_sitemap_carries_listing_lastmod(self, client, published_listing) -> None:
        response = client.get(reverse("concrete_listing_sitemap"))

        root = ElementTree.fromstring(response.content)
        lastmods = root.findall(f".//{{{SITEMAP_NS}}}lastmod")
        assert len(lastmods) == 1
        assert lastmods[0].text
