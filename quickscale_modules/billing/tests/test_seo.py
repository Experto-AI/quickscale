"""Tests for the billing pricing page's public metadata contract."""

from __future__ import annotations

import pytest
from django.template import TemplateSyntaxError
from django.test import Client, override_settings
from django.urls import reverse

import quickscale_modules_billing.views as billing_views


@pytest.mark.django_db
class TestPricingPageSeo:
    """The public pricing page carries canonical metadata through the kit."""

    def test_pricing_page_pageload_supplies_public_metadata(
        self, client: Client
    ) -> None:
        response = client.get(reverse("quickscale_billing:pricing_page"))

        assert response.status_code == 200
        assert response.context["page_classification"] == "public"
        seo = response.context["seo"]
        assert seo["title"] == "Choose a billing plan"
        assert seo["description"] == (
            "Compare one-time credit packs and recurring subscriptions."
        )
        assert seo["canonical"] == "http://testserver/billing/pricing/"
        assert seo["noindex"] is False

        content = response.content
        assert b"<title>Choose a billing plan</title>" in content
        assert b'name="description"' in content
        assert (
            b'<link rel="canonical" href="http://testserver/billing/pricing/">'
            in content
        )
        assert b'name="robots" content="noindex"' not in content

    @override_settings(QS_SITE_BASE_URL="https://canonical.example")
    def test_pricing_page_canonical_uses_the_configured_origin(
        self, client: Client
    ) -> None:
        response = client.get(reverse("quickscale_billing:pricing_page"))

        assert response.status_code == 200
        assert response.context["seo"]["canonical"] == (
            "https://canonical.example/billing/pricing/"
        )

        content = response.content
        assert (
            b'<link rel="canonical" '
            b'href="https://canonical.example/billing/pricing/">' in content
        )
        assert (
            b'<meta property="og:url" '
            b'content="https://canonical.example/billing/pricing/">' in content
        )

    def test_pricing_page_canonical_ignores_the_query_string(
        self, client: Client
    ) -> None:
        response = client.get(
            reverse("quickscale_billing:pricing_page") + "?next=/billing/dashboard/"
        )

        assert response.status_code == 200
        assert response.context["seo"]["canonical"] == (
            "http://testserver/billing/pricing/"
        )

    def test_pricing_page_requires_its_metadata(
        self, client: Client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A public page without its seo object fails instead of guessing."""
        monkeypatch.setattr(billing_views, "build_seo", lambda *args, **kwargs: None)

        with pytest.raises(TemplateSyntaxError, match="public page must supply"):
            client.get(reverse("quickscale_billing:pricing_page"))
