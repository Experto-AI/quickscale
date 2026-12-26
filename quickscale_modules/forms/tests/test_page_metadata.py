"""Tests for the public form page's public metadata contract."""

from __future__ import annotations

import pytest
from django.template import TemplateSyntaxError
from django.test import Client, override_settings
from django.urls import reverse

import quickscale_modules_forms.views as forms_views


@pytest.mark.django_db
class TestFormPageMetadata:
    """The public form page carries canonical metadata through the kit."""

    def test_form_page_pageload_supplies_public_metadata(
        self, client: Client, form
    ) -> None:
        response = client.get(
            reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})
        )

        assert response.status_code == 200
        assert response.context["page_classification"] == "public"
        seo = response.context["seo"]
        assert seo["title"] == "Test Contact"
        assert seo["description"] == "Get in touch."
        assert seo["canonical"] == "http://testserver/forms/test-contact/"
        assert seo["noindex"] is False

        content = response.content
        assert b"<title>Test Contact</title>" in content
        assert b'name="description"' in content
        assert (
            b'<link rel="canonical" href="http://testserver/forms/test-contact/">'
            in content
        )
        assert b'name="robots" content="noindex"' not in content

    @override_settings(QS_SITE_BASE_URL="https://canonical.example")
    def test_form_page_canonical_uses_the_configured_origin(
        self, client: Client, form
    ) -> None:
        response = client.get(
            reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})
        )

        assert response.status_code == 200
        assert response.context["seo"]["canonical"] == (
            "https://canonical.example/forms/test-contact/"
        )

        content = response.content
        assert (
            b'<link rel="canonical" '
            b'href="https://canonical.example/forms/test-contact/">' in content
        )
        assert (
            b'<meta property="og:url" '
            b'content="https://canonical.example/forms/test-contact/">' in content
        )

    def test_form_page_canonical_ignores_the_query_string(
        self, client: Client, form
    ) -> None:
        response = client.get(
            reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})
            + "?receipt=0123456789abcdef0123456789abcdef&next=/forms/test-contact/"
        )

        assert response.status_code == 200
        assert response.context["seo"]["canonical"] == (
            "http://testserver/forms/test-contact/"
        )

    def test_form_page_requires_its_metadata(
        self, client: Client, form, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A public page without its seo object fails instead of guessing."""
        monkeypatch.setattr(forms_views, "build_seo", lambda *args, **kwargs: None)

        with pytest.raises(TemplateSyntaxError, match="public page must supply"):
            client.get(
                reverse("quickscale_forms:form_page", kwargs={"slug": form.slug})
            )

    def test_form_page_unavailable_states_emit_no_canonical(
        self, client: Client, inactive_form
    ) -> None:
        """Missing, inactive and slugless form pages stay 404 with no canonical."""
        for url in (
            reverse("quickscale_forms:form_page", kwargs={"slug": "does-not-exist"}),
            reverse("quickscale_forms:form_page", kwargs={"slug": inactive_form.slug}),
            reverse("quickscale_forms:form_list"),
        ):
            response = client.get(url)

            assert response.status_code == 404
            assert b'rel="canonical"' not in response.content
