"""Tests for blog RSS feed (T1.6: System-org scoped)."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from quickscale_modules_blog.models import Category, Post, Tag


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
