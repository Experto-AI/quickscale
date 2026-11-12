"""Tests for the social module's server-rendered public pages."""

from __future__ import annotations

import pytest
from django.test import RequestFactory, override_settings
from django.urls import resolve

from quickscale_modules_orgs.current_org import org_scope

from quickscale_modules_social.models import SocialEmbed, SocialLink
from quickscale_modules_social.views import (
    SocialEmbedsPageView,
    SocialLinkTreePageView,
)

pytestmark = pytest.mark.django_db


def test_link_tree_page_renders_the_system_org_payload(system_org) -> None:
    """The public link tree renders curated links in the server response."""
    with org_scope(system_org):
        SocialLink.objects.create(
            title="QuickScale on LinkedIn",
            provider_name="",
            url="https://www.linkedin.com/company/quickscale/",
            description="Company updates and launch notes.",
            display_order=10,
            is_published=True,
            organization=system_org,
        )

    response = SocialLinkTreePageView.as_view()(RequestFactory().get("/social/"))

    content = response.content.decode()
    assert response.status_code == 200
    assert "QuickScale on LinkedIn" in content
    assert "https://www.linkedin.com/company/quickscale" in content
    assert 'data-status="enabled"' in content


def test_embeds_page_renders_the_system_org_payload(system_org) -> None:
    """The public embed gallery renders curated embeds in the server response."""
    with org_scope(system_org):
        SocialEmbed.objects.create(
            title="QuickScale launch video",
            provider_name="",
            url="https://youtu.be/abc123",
            description="Launch announcement clip.",
            display_order=5,
            is_published=True,
            organization=system_org,
        )

    response = SocialEmbedsPageView.as_view()(RequestFactory().get("/social/embeds/"))

    content = response.content.decode()
    assert response.status_code == 200
    assert "QuickScale launch video" in content
    assert 'data-status="enabled"' in content


@override_settings(QS_SOCIAL_LINK_TREE_ENABLED=False)
def test_link_tree_page_renders_the_disabled_status() -> None:
    """A paused link tree still resolves publicly with its disabled payload."""
    response = SocialLinkTreePageView.as_view()(RequestFactory().get("/social/"))

    assert response.status_code == 200
    assert 'data-status="disabled"' in response.content.decode()


@override_settings(QS_SOCIAL_EMBEDS_ENABLED=False)
def test_embeds_page_renders_the_disabled_status() -> None:
    """A paused embed gallery still resolves publicly with its disabled payload."""
    response = SocialEmbedsPageView.as_view()(RequestFactory().get("/social/embeds/"))

    assert response.status_code == 200
    assert 'data-status="disabled"' in response.content.decode()


def test_link_tree_page_prefers_the_request_organization(system_org, org_a) -> None:
    """A middleware-resolved org scopes the page instead of the System org."""
    with org_scope(system_org):
        SocialLink.objects.create(
            title="System link",
            provider_name="",
            url="https://www.linkedin.com/company/system/",
            display_order=10,
            is_published=True,
            organization=system_org,
        )
    with org_scope(org_a):
        SocialLink.objects.create(
            title="Org A link",
            provider_name="",
            url="https://www.linkedin.com/company/org-a/",
            display_order=20,
            is_published=True,
            organization=org_a,
        )

    request = RequestFactory().get("/social/")
    request.org = org_a
    content = SocialLinkTreePageView.as_view()(request).content.decode()

    assert "Org A link" in content
    assert "System link" not in content


def test_public_pages_only_answer_safe_methods() -> None:
    """A write method is refused instead of reaching the read-only page."""
    response = SocialLinkTreePageView.as_view()(RequestFactory().post("/social/"))

    assert response.status_code == 405


def test_urlconf_names_the_public_page_routes() -> None:
    """The module's URLconf declares namespaced page route names (rule 7)."""
    link_tree = resolve("/", urlconf="quickscale_modules_social.urls")
    embeds = resolve("/embeds/", urlconf="quickscale_modules_social.urls")

    assert link_tree.url_name == "link_tree"
    assert embeds.url_name == "embeds"
