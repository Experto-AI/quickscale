"""Tests for the social public pages' metadata classification contract."""

from __future__ import annotations

from types import ModuleType
from typing import Any

import pytest
from django.template import TemplateSyntaxError
from django.test import RequestFactory, override_settings
from django.urls import resolve

from quickscale_core.module_wiring import render_urls_modules_py
from quickscale_modules_orgs.current_org import org_scope

import quickscale_modules_social.urls as social_urls
import quickscale_modules_social.views as social_views
from quickscale_modules_social.adapter import _social_manifest_adapter
from quickscale_modules_social.models import SocialEmbed, SocialLink

pytestmark = pytest.mark.django_db

NOINDEX_META = '<meta name="robots" content="noindex">'


def _render_link_tree_page() -> tuple[int, dict[str, object], str]:
    """Render the link-tree page view and return status, context and body."""
    response = social_views.SocialLinkTreePageView.as_view()(
        RequestFactory().get("/social/")
    )
    return response.status_code, dict(response.context_data), response.content.decode()


def _render_embeds_page() -> tuple[int, dict[str, object], str]:
    """Render the embeds page view and return status, context and body."""
    response = social_views.SocialEmbedsPageView.as_view()(
        RequestFactory().get("/social/embeds/")
    )
    return response.status_code, dict(response.context_data), response.content.decode()


def _create_system_link(system_org: object) -> None:
    """Publish one curated link in the System org."""
    with org_scope(system_org):  # type: ignore[arg-type]
        SocialLink.objects.create(
            title="QuickScale on LinkedIn",
            provider_name="",
            url="https://www.linkedin.com/company/quickscale/",
            description="Company updates and launch notes.",
            display_order=10,
            is_published=True,
            organization=system_org,
        )


def _create_system_embed(system_org: object) -> None:
    """Publish one curated embed in the System org."""
    with org_scope(system_org):  # type: ignore[arg-type]
        SocialEmbed.objects.create(
            title="QuickScale launch video",
            provider_name="",
            url="https://youtu.be/abc123",
            description="Launch announcement clip.",
            display_order=5,
            is_published=True,
            organization=system_org,
        )


class TestModuleUrlconfEnumeration:
    """The module URLconf declares exactly the two public page routes."""

    def test_module_urlconf_enumerates_both_public_pages(self) -> None:
        routes = [
            (str(pattern.pattern), pattern.name) for pattern in social_urls.urlpatterns
        ]

        assert routes == [("", "link_tree"), ("embeds/", "embeds")]


class TestLinkTreePageMetadata:
    """The link-tree page is public while its surface is enabled."""

    def test_enabled_link_tree_page_supplies_public_metadata(
        self, system_org: object
    ) -> None:
        _create_system_link(system_org)

        status_code, context, content = _render_link_tree_page()

        assert status_code == 200
        assert context["page_classification"] == "public"
        seo = context["seo"]
        assert seo["title"] == "Social"  # type: ignore[index]
        assert seo["description"] == (  # type: ignore[index]
            "Follow the project across the places it publishes."
        )
        assert seo["canonical"] == "http://testserver/social/"  # type: ignore[index]
        assert seo["noindex"] is False  # type: ignore[index]
        assert "<title>Social</title>" in content
        assert 'name="description"' in content
        assert '<link rel="canonical" href="http://testserver/social/">' in content
        assert NOINDEX_META not in content

    @override_settings(QS_SITE_BASE_URL="https://canonical.example")
    def test_link_tree_canonical_uses_the_configured_origin(
        self, system_org: object
    ) -> None:
        _create_system_link(system_org)

        status_code, context, content = _render_link_tree_page()

        assert status_code == 200
        seo = context["seo"]
        assert seo["canonical"] == "https://canonical.example/social/"  # type: ignore[index]
        assert (
            '<link rel="canonical" href="https://canonical.example/social/">' in content
        )
        assert (
            '<meta property="og:url" '
            'content="https://canonical.example/social/">' in content
        )

    def test_empty_link_tree_page_stays_public(self) -> None:
        status_code, context, content = _render_link_tree_page()

        assert status_code == 200
        assert context["page_classification"] == "public"
        assert 'data-status="empty"' in content
        assert NOINDEX_META not in content

    @override_settings(QS_SOCIAL_LINK_TREE_ENABLED=False)
    def test_paused_link_tree_page_is_explicitly_noindex(self) -> None:
        status_code, context, content = _render_link_tree_page()

        assert status_code == 200
        assert context["page_classification"] == "noindex"
        assert not context.get("seo")
        assert content.count(NOINDEX_META) == 1
        assert 'rel="canonical"' not in content
        assert "<title>Social</title>" in content

    def test_public_link_tree_page_requires_its_seo_object(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A public page without its seo object fails instead of guessing."""
        monkeypatch.setattr(social_views, "build_seo", lambda *args, **kwargs: None)

        with pytest.raises(TemplateSyntaxError, match="public page must supply"):
            _render_link_tree_page()


class TestEmbedsPageMetadata:
    """The embeds page is public while its surface is enabled."""

    def test_enabled_embeds_page_supplies_public_metadata(
        self, system_org: object
    ) -> None:
        _create_system_embed(system_org)

        status_code, context, content = _render_embeds_page()

        assert status_code == 200
        assert context["page_classification"] == "public"
        seo = context["seo"]
        assert seo["title"] == "Social Embeds"  # type: ignore[index]
        assert seo["description"] == (  # type: ignore[index]
            "Preview the curated clips and open each one on its provider."
        )
        assert seo["canonical"] == "http://testserver/social/embeds/"  # type: ignore[index]
        assert seo["noindex"] is False  # type: ignore[index]
        assert "<title>Social Embeds</title>" in content
        assert (
            '<link rel="canonical" href="http://testserver/social/embeds/">' in content
        )
        assert NOINDEX_META not in content

    @override_settings(QS_SITE_BASE_URL="https://canonical.example")
    def test_embeds_canonical_uses_the_configured_origin(
        self, system_org: object
    ) -> None:
        _create_system_embed(system_org)

        status_code, context, content = _render_embeds_page()

        assert status_code == 200
        seo = context["seo"]
        assert seo["canonical"] == "https://canonical.example/social/embeds/"  # type: ignore[index]
        assert (
            '<link rel="canonical" '
            'href="https://canonical.example/social/embeds/">' in content
        )
        assert (
            '<meta property="og:url" '
            'content="https://canonical.example/social/embeds/">' in content
        )

    def test_empty_embeds_page_stays_public(self) -> None:
        status_code, context, content = _render_embeds_page()

        assert status_code == 200
        assert context["page_classification"] == "public"
        assert 'data-status="empty"' in content
        assert NOINDEX_META not in content

    @override_settings(QS_SOCIAL_EMBEDS_ENABLED=False)
    def test_paused_embeds_page_is_explicitly_noindex(self) -> None:
        status_code, context, content = _render_embeds_page()

        assert status_code == 200
        assert context["page_classification"] == "noindex"
        assert not context.get("seo")
        assert content.count(NOINDEX_META) == 1
        assert 'rel="canonical"' not in content
        assert "<title>Social Embeds</title>" in content

    def test_public_embeds_page_requires_its_seo_object(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A public page without its seo object fails instead of guessing."""
        monkeypatch.setattr(social_views, "build_seo", lambda *args, **kwargs: None)

        with pytest.raises(TemplateSyntaxError, match="public page must supply"):
            _render_embeds_page()


def _disabled_wiring_urlconf() -> ModuleType:
    """Return the managed URLconf rendered with Social installed but disabled.

    The surface flags stay at their defaults (enabled); only the module
    switch is off, exactly the installed-but-disabled configuration the
    fallback routes exist for.
    """
    spec = _social_manifest_adapter({"enabled": False}, project_package="testproject")
    assert spec.pre_home_url_includes == () and spec.url_includes == ()
    emitted = render_urls_modules_py({"social": spec})
    wiring: dict[str, Any] = {
        "__name__": "testproject.urls_modules",
        "__package__": "testproject",
    }
    exec(emitted, wiring)  # noqa: S102 - executing the generated artifact under test
    urlconf = ModuleType("disabled_social_urls_modules")
    urlconf.urlpatterns = wiring["urlpatterns"]  # type: ignore[attr-defined]
    return urlconf


class TestInactiveFallbackMetadata:
    """The theme fallback pages (module off) render explicit noindex."""

    @pytest.mark.parametrize(
        ("route_name", "path", "title"),
        [
            ("social-link-tree", "/social/", "Social"),
            ("social-embeds", "/social/embeds/", "Social Embeds"),
        ],
    )
    def test_fallback_page_renders_explicit_noindex(
        self, route_name: str, path: str, title: str
    ) -> None:
        urlconf = _disabled_wiring_urlconf()
        match = resolve(path, urlconf=urlconf)
        assert match.url_name == route_name

        response = match.func(RequestFactory().get(path)).render()
        content = response.content.decode()

        assert response.status_code == 200
        assert not response.context_data.get("seo")
        assert content.count(NOINDEX_META) == 1
        assert 'rel="canonical"' not in content
        assert f"<title>{title}</title>" in content
