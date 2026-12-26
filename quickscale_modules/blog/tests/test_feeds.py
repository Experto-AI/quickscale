"""Tests for blog RSS feed (T1.6: System-org scoped)."""

import sys
import types
from unittest.mock import patch
from xml.etree import ElementTree

import pytest
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import include, path, reverse
from quickscale_modules_blog import urls as blog_urls
from quickscale_modules_blog.feeds import LatestPostsFeed
from quickscale_modules_blog.models import Category, Post, Tag


class _ReplacementFeed(LatestPostsFeed):
    """A project subclass mounted in place of the stock feed route."""


@pytest.mark.django_db
class TestLatestPostsFeed:
    """Tests for RSS feed (System org, D2)"""

    def test_feed_returns_published_posts(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test feed returns only published posts from the System org."""
        with blog_org_scope(system_org):
            Post.objects.create(
                title="Published Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            Post.objects.create(
                title="Draft Post",
                author=author_user,
                content="Content",
                status="draft",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:feed"))
        assert response.status_code == 200
        assert "Published Post" in str(response.content)
        assert "Draft Post" not in str(response.content)

    def test_feed_returns_only_system_org_posts(
        self, client, author_user, system_org, org, blog_org_scope
    ):
        """Test feed returns only System-org posts, not other org's posts."""
        with blog_org_scope(system_org):
            Post.objects.create(
                title="System Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
        with blog_org_scope(org):
            Post.objects.create(
                title="Other Org Post",
                author=author_user,
                content="Content",
                status="published",
                organization=org,
            )

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:feed"))

        assert response.status_code == 200
        content = response.content.decode()
        assert "System Post" in content
        assert "Other Org Post" not in content

    def test_feed_handles_published_post_without_author(
        self, client, system_org, blog_org_scope
    ):
        """Test feed renders when a published post has no author"""
        with blog_org_scope(system_org):
            Post.objects.create(
                title="Authorless Post",
                author=None,
                content="Content",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:feed"))

        assert response.status_code == 200
        assert "Authorless Post" in response.content.decode()
        assert "Unknown author" not in response.content.decode()

    def test_feed_omits_legacy_unroutable_posts(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Legacy blank- and malformed-slug posts leave the feed without breaking it."""
        with blog_org_scope(system_org):
            Post.objects.create(
                title="Routable Feed Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            blank = Post.objects.create(
                title="Unroutable Feed Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            Post.objects.filter(pk=blank.pk).update(slug="")
            malformed = Post.objects.create(
                title="Malformed Feed Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            Post.objects.filter(pk=malformed.pk).update(slug="legacy.slug")

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:feed"))

        assert response.status_code == 200
        content = response.content.decode()
        assert "Routable Feed Post" in content
        assert "Unroutable Feed Post" not in content
        assert "Malformed Feed Post" not in content

    def test_feed_related_query_count_is_flat_between_one_and_twenty_posts(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Related loads stay constant as the populated feed grows 1 to 20."""
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Feed Tech", organization=system_org
            )
            tag = Tag.objects.create(name="Feed Python", organization=system_org)
            first = Post.objects.create(
                title="Feed Query Post 0",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=system_org,
            )
            first.tags.add(tag)

        def _feed_query_count() -> int:
            with blog_org_scope(None):
                with CaptureQueriesContext(connection) as captured:
                    response = client.get(reverse("quickscale_blog:feed"))
            assert response.status_code == 200
            return len(captured.captured_queries)

        _feed_query_count()
        one_post_queries = _feed_query_count()

        with blog_org_scope(system_org):
            for index in range(1, 20):
                post = Post.objects.create(
                    title=f"Feed Query Post {index}",
                    author=author_user,
                    content="Content",
                    status="published",
                    category=category,
                    organization=system_org,
                )
                post.tags.add(tag)

        _feed_query_count()
        twenty_post_queries = _feed_query_count()

        assert twenty_post_queries == one_post_queries

    def _feed_links(self, content: bytes) -> tuple[str, str, str, str]:
        """Return channel, self, item link and item GUID texts from a feed."""
        root = ElementTree.fromstring(content)
        channel = root.find("channel")
        assert channel is not None
        self_link = root.find(".//{http://www.w3.org/2005/Atom}link")
        assert self_link is not None
        item = channel.find("item")
        assert item is not None
        return (
            channel.findtext("link") or "",
            self_link.get("href") or "",
            item.findtext("link") or "",
            item.findtext("guid") or "",
        )

    def _published_post(self, author_user, system_org, blog_org_scope):
        """Create one published System-org post and return it."""
        with blog_org_scope(system_org):
            return Post.objects.create(
                title="Linked Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )

    def test_feed_links_use_the_request_host_without_a_configured_origin(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Unset, channel, self, item links and GUIDs keep today's host."""
        post = self._published_post(author_user, system_org, blog_org_scope)

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:feed"))

        assert response.status_code == 200
        channel_link, self_link, item_link, guid = self._feed_links(response.content)
        assert channel_link == "http://testserver/blog/"
        assert self_link == "http://testserver/blog/feed/"
        assert item_link == f"http://testserver{post.get_absolute_url()}"
        assert guid == item_link

    def test_feed_links_use_the_configured_origin_on_every_host(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Set, channel, self, item links and GUIDs share the configured origin."""
        post = self._published_post(author_user, system_org, blog_org_scope)

        with (
            blog_org_scope(None),
            override_settings(
                QS_SITE_BASE_URL="https://example.com",
                ALLOWED_HOSTS=["testserver", "other.example.org"],
            ),
        ):
            response = client.get(
                reverse("quickscale_blog:feed"), HTTP_HOST="other.example.org"
            )

        assert response.status_code == 200
        channel_link, self_link, item_link, guid = self._feed_links(response.content)
        assert channel_link == "https://example.com/blog/"
        assert self_link == "https://example.com/blog/feed/"
        assert item_link == f"https://example.com{post.get_absolute_url()}"
        assert guid == item_link

    def _replacement_urlconf(self, mount: str = "blog/feed/"):
        """Register a URLconf with the stock feed replaced by the subclass.

        The stock feed pattern is omitted, so no stock feed URL name exists
        for the subclass mount at *mount* to depend on.
        """
        module = types.ModuleType("blog_feed_replacement_urls")
        patterns = [
            pattern for pattern in blog_urls.urlpatterns if pattern.name != "feed"
        ]
        module.urlpatterns = [
            path("blog/", include((patterns, "quickscale_blog"))),
            path(mount, _ReplacementFeed()),
        ]
        sys.modules[module.__name__] = module
        return module

    def test_replacement_feed_links_use_the_sites_row_without_an_origin(
        self, author_user, system_org, blog_org_scope
    ):
        """Unset, a replacement route's links absolutize against the Sites row."""
        post = self._published_post(author_user, system_org, blog_org_scope)
        module = self._replacement_urlconf()
        sites_row = types.SimpleNamespace(domain="sites-row.example")
        try:
            with (
                blog_org_scope(None),
                override_settings(
                    ROOT_URLCONF="blog_feed_replacement_urls",
                    ALLOWED_HOSTS=["testserver", "other.example.org"],
                ),
                patch(
                    "django.contrib.syndication.views.get_current_site",
                    return_value=sites_row,
                ),
            ):
                response = Client().get("/blog/feed/", HTTP_HOST="other.example.org")
        finally:
            del sys.modules[module.__name__]

        assert response.status_code == 200
        channel_link, self_link, item_link, guid = self._feed_links(response.content)
        assert channel_link == "http://sites-row.example/blog/"
        assert self_link == "http://sites-row.example/blog/feed/"
        assert item_link == (f"http://sites-row.example{post.get_absolute_url()}")
        assert guid == item_link

    def test_replacement_feed_links_use_the_configured_origin_when_set(
        self, author_user, system_org, blog_org_scope
    ):
        """Set, a replacement route's links share the configured origin."""
        post = self._published_post(author_user, system_org, blog_org_scope)
        module = self._replacement_urlconf()
        try:
            with (
                blog_org_scope(None),
                override_settings(
                    QS_SITE_BASE_URL="https://example.com",
                    ROOT_URLCONF="blog_feed_replacement_urls",
                    ALLOWED_HOSTS=["testserver", "other.example.org"],
                ),
            ):
                response = Client().get("/blog/feed/", HTTP_HOST="other.example.org")
        finally:
            del sys.modules[module.__name__]

        assert response.status_code == 200
        channel_link, self_link, item_link, guid = self._feed_links(response.content)
        assert channel_link == "https://example.com/blog/"
        assert self_link == "https://example.com/blog/feed/"
        assert item_link == f"https://example.com{post.get_absolute_url()}"
        assert guid == item_link

    def test_replacement_feed_self_link_keeps_path_escaping_when_set(
        self, author_user, system_org, blog_org_scope
    ):
        """Set, an encoded custom mount path stays escaped in the self link."""
        post = self._published_post(author_user, system_org, blog_org_scope)
        module = self._replacement_urlconf(mount="news feed/")
        try:
            with (
                blog_org_scope(None),
                override_settings(
                    QS_SITE_BASE_URL="https://example.com",
                    ROOT_URLCONF="blog_feed_replacement_urls",
                    ALLOWED_HOSTS=["testserver", "other.example.org"],
                ),
            ):
                response = Client().get("/news%20feed/", HTTP_HOST="other.example.org")
        finally:
            del sys.modules[module.__name__]

        assert response.status_code == 200
        channel_link, self_link, item_link, guid = self._feed_links(response.content)
        assert channel_link == "https://example.com/blog/"
        assert self_link == "https://example.com/news%20feed/"
        assert item_link == f"https://example.com{post.get_absolute_url()}"
        assert guid == item_link
