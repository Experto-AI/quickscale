"""Tests for the blog sitemap view."""

from __future__ import annotations

from xml.etree import ElementTree

import pytest
from django.urls import reverse
from quickscale_modules_blog.models import Category, Post, Tag

SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


def _locations(response) -> list[str]:
    """Return every ``<loc>`` in a sitemap response."""
    root = ElementTree.fromstring(response.content)
    return [
        element.text or ""
        for element in root.findall(f".//{{{SITEMAP_NS}}}url/{{{SITEMAP_NS}}}loc")
    ]


@pytest.mark.django_db
class TestBlogSitemap:
    """The blog sitemap lists public routes and hides drafts."""

    def test_sitemap_route(self) -> None:
        assert reverse("quickscale_blog:sitemap") == "/blog/sitemap.xml"

    def test_sitemap_lists_public_urls(
        self, client, author_user, system_org, blog_org_scope
    ) -> None:
        with blog_org_scope(system_org):
            category = Category.objects.create(name="Tech", organization=system_org)
            tag = Tag.objects.create(name="Python", organization=system_org)
            published = Post.objects.create(
                title="Published Post",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=system_org,
            )
            published.tags.add(tag)
            Post.objects.create(
                title="Draft Post",
                author=author_user,
                content="Content",
                status="draft",
                category=category,
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:sitemap"))

        assert response.status_code == 200
        assert response["Content-Type"].startswith("application/xml")
        locations = _locations(response)
        assert "http://testserver/blog/" in locations
        assert f"http://testserver{category.get_absolute_url()}" in locations
        assert f"http://testserver{tag.get_absolute_url()}" in locations
        assert f"http://testserver{published.get_absolute_url()}" in locations
        assert not any("draft-post" in location for location in locations)

    def test_sitemap_carries_post_lastmod(
        self, client, author_user, system_org, blog_org_scope
    ) -> None:
        with blog_org_scope(system_org):
            Post.objects.create(
                title="Timestamped Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:sitemap"))

        root = ElementTree.fromstring(response.content)
        lastmods = root.findall(f".//{{{SITEMAP_NS}}}lastmod")
        assert len(lastmods) == 1
        assert lastmods[0].text
