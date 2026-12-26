"""Tests for the blog sitemap view."""

from __future__ import annotations

from xml.etree import ElementTree

import pytest
from django.test import override_settings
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

    def test_sitemap_omits_unroutable_labels_and_posts(
        self, client, author_user, system_org, blog_org_scope
    ) -> None:
        """Blank- and malformed-slug labels and posts leave the sitemap intact."""
        with blog_org_scope(system_org):
            category = Category.objects.create(name="Tech", organization=system_org)
            blank_category = Category.objects.create(
                name="日本語カテゴリ", organization=system_org
            )
            tag = Tag.objects.create(name="Python", organization=system_org)
            blank_tag = Tag.objects.create(name="日本語タグ", organization=system_org)
            assert blank_category.slug == ""
            assert blank_tag.slug == ""
            published = Post.objects.create(
                title="Routable Post",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=system_org,
            )
            published.tags.add(tag)
            blank = Post.objects.create(
                title="Unroutable Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            Post.objects.filter(pk=blank.pk).update(slug="")
            malformed_post = Post.objects.create(
                title="Malformed Slug Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            Post.objects.filter(pk=malformed_post.pk).update(slug="legacy.slug")
            malformed_category = Category.objects.create(
                name="Malformed Category", organization=system_org
            )
            Category.objects.filter(pk=malformed_category.pk).update(slug="legacy.slug")

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:sitemap"))

        assert response.status_code == 200
        locations = _locations(response)
        assert len(locations) == 4
        assert "http://testserver/blog/" in locations
        assert f"http://testserver{category.get_absolute_url()}" in locations
        assert f"http://testserver{tag.get_absolute_url()}" in locations
        assert f"http://testserver{published.get_absolute_url()}" in locations

    def test_sitemap_uses_the_configured_origin_on_every_host(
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

        with (
            blog_org_scope(None),
            override_settings(
                QS_SITE_BASE_URL="https://example.com",
                ALLOWED_HOSTS=["testserver", "other.example.org"],
            ),
        ):
            response = client.get(
                reverse("quickscale_blog:sitemap"), HTTP_HOST="other.example.org"
            )

        assert response.status_code == 200
        locations = _locations(response)
        assert "https://example.com/blog/" in locations
        assert f"https://example.com{category.get_absolute_url()}" in locations
        assert f"https://example.com{tag.get_absolute_url()}" in locations
        assert f"https://example.com{published.get_absolute_url()}" in locations
        assert not any("testserver" in location for location in locations)
