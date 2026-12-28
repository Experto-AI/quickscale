"""Tests for the blog's SEO context objects and rendered document head."""

from __future__ import annotations

import pytest
from django.test import override_settings
from django.urls import reverse
from quickscale_modules_blog.models import Category, Post, Tag


@pytest.mark.django_db
class TestBlogSeo:
    """Each public blog route passes a complete seo context."""

    def test_post_list_seo(
        self, client, author_user, system_org, blog_org_scope
    ) -> None:
        with blog_org_scope(system_org):
            Post.objects.create(
                title="Published Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:post_list"))

        seo = response.context["seo"]
        assert seo["title"] == "Blog"
        assert seo["canonical"] == "http://testserver/blog/"
        assert seo["noindex"] is False

    def test_post_list_page_two_is_noindex(
        self,
        client,
        author_user,
        system_org,
        settings,
        blog_org_scope,
    ) -> None:
        settings.QS_BLOG_POSTS_PER_PAGE = 2
        with blog_org_scope(system_org):
            for index in range(3):
                Post.objects.create(
                    title=f"Post {index}",
                    author=author_user,
                    content="Content",
                    status="published",
                    organization=system_org,
                )

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:post_list") + "?page=2")

        seo = response.context["seo"]
        assert seo["noindex"] is True
        assert seo["canonical"] == "http://testserver/blog/"

    def test_post_detail_seo(
        self, client, author_user, system_org, blog_org_scope
    ) -> None:
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="SEO Post",
                author=author_user,
                content="Content",
                excerpt="A short summary",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        seo = response.context["seo"]
        assert seo["title"] == "SEO Post"
        assert seo["description"] == "A short summary"
        assert seo["canonical"] == f"http://testserver{post.get_absolute_url()}"
        assert seo["og_type"] == "article"
        assert seo["noindex"] is False

        json_ld = seo["json_ld"]
        assert json_ld["@type"] == "BlogPosting"
        assert json_ld["headline"] == "SEO Post"
        assert json_ld["url"] == f"http://testserver{post.get_absolute_url()}"
        assert json_ld["author"]["name"] == "Test Author"
        assert json_ld["datePublished"] == post.published_at.isoformat()

    def test_category_seo(self, client, system_org, blog_org_scope) -> None:
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Tech",
                description="Technology posts",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:category_list", args=[category.slug])
            )

        seo = response.context["seo"]
        assert seo["title"] == "Tech"
        assert seo["description"] == "Technology posts"
        assert seo["canonical"] == (f"http://testserver{category.get_absolute_url()}")
        assert seo["noindex"] is False

    def test_category_page_two_is_noindex(
        self,
        client,
        author_user,
        system_org,
        settings,
        blog_org_scope,
    ) -> None:
        settings.QS_BLOG_POSTS_PER_PAGE = 2
        with blog_org_scope(system_org):
            category = Category.objects.create(name="Tech", organization=system_org)
            for index in range(3):
                Post.objects.create(
                    title=f"Tech Post {index}",
                    author=author_user,
                    content="Content",
                    status="published",
                    category=category,
                    organization=system_org,
                )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:category_list", args=[category.slug])
                + "?page=2"
            )

        seo = response.context["seo"]
        assert seo["noindex"] is True
        assert seo["canonical"] == (f"http://testserver{category.get_absolute_url()}")

    def test_tag_seo(self, client, system_org, blog_org_scope) -> None:
        with blog_org_scope(system_org):
            tag = Tag.objects.create(name="Python", organization=system_org)

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:tag_list", args=[tag.slug]))

        seo = response.context["seo"]
        assert seo["title"] == "Python"
        assert seo["canonical"] == f"http://testserver{tag.get_absolute_url()}"
        assert seo["noindex"] is False


@pytest.mark.django_db
class TestBlogRenderedHead:
    """Direct loads render the complete head for the URL's own page.

    Blog navigation is native full-page navigation, so the head rendered
    here is the head every load path (JS-on, JS-off, history, direct)
    presents for the same URL.
    """

    def test_tag_page_renders_its_own_head(
        self, client, system_org, blog_org_scope
    ) -> None:
        with blog_org_scope(system_org):
            tag = Tag.objects.create(name="Python", organization=system_org)

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:tag_list", args=[tag.slug]))

        content = response.content
        assert b"<title>Python</title>" in content
        assert b"<title>Blog</title>" not in content
        assert (
            f'<link rel="canonical" href="http://testserver{tag.get_absolute_url()}">'.encode()
            in content
        )
        assert b'<meta property="og:title" content="Python">' in content
        assert b'name="robots" content="noindex"' not in content

    def test_category_page_renders_its_description_head(
        self, client, system_org, blog_org_scope
    ) -> None:
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Tech",
                description="Technology posts",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:category_list", args=[category.slug])
            )

        content = response.content
        assert b"<title>Tech</title>" in content
        assert b'<meta name="description" content="Technology posts">' in content
        assert (
            f'<link rel="canonical" href="http://testserver{category.get_absolute_url()}">'.encode()
            in content
        )

    def test_post_list_second_page_renders_the_noindex_head(
        self,
        client,
        author_user,
        system_org,
        settings,
        blog_org_scope,
    ) -> None:
        settings.QS_BLOG_POSTS_PER_PAGE = 2
        with blog_org_scope(system_org):
            for index in range(3):
                Post.objects.create(
                    title=f"Post {index}",
                    author=author_user,
                    content="Content",
                    status="published",
                    organization=system_org,
                )

        with blog_org_scope(None):
            first_page = client.get(reverse("quickscale_blog:post_list"))
            second_page = client.get(reverse("quickscale_blog:post_list") + "?page=2")

        assert b"<title>Blog</title>" in first_page.content
        assert b'name="robots" content="noindex"' not in first_page.content
        assert b"<title>Blog</title>" in second_page.content
        assert b'name="robots" content="noindex"' in second_page.content
        assert (
            b'<link rel="canonical" href="http://testserver/blog/">'
            in second_page.content
        )


@pytest.mark.django_db
class TestBlogCanonicalOrigin:
    """With a configured origin, public URLs share it on every host."""

    def test_list_canonical_uses_the_configured_origin(
        self, client, system_org, blog_org_scope
    ) -> None:
        with (
            blog_org_scope(None),
            override_settings(
                QS_SITE_BASE_URL="https://example.com",
                ALLOWED_HOSTS=["testserver", "other.example.org"],
            ),
        ):
            response = client.get(
                reverse("quickscale_blog:post_list"), HTTP_HOST="other.example.org"
            )

        assert response.context["seo"]["canonical"] == "https://example.com/blog/"
        assert (
            b'<link rel="canonical" href="https://example.com/blog/">'
            in response.content
        )

    def test_detail_canonical_and_json_ld_use_the_configured_origin(
        self, client, author_user, system_org, blog_org_scope
    ) -> None:
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Origin Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )

        with (
            blog_org_scope(None),
            override_settings(
                QS_SITE_BASE_URL="https://example.com",
                ALLOWED_HOSTS=["testserver", "other.example.org"],
            ),
        ):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug]),
                HTTP_HOST="other.example.org",
            )

        canonical = f"https://example.com{post.get_absolute_url()}"
        seo = response.context["seo"]
        assert seo["canonical"] == canonical
        assert seo["json_ld"]["url"] == canonical
        assert seo["json_ld"]["mainEntityOfPage"]["@id"] == canonical

    def test_category_canonical_uses_the_configured_origin(
        self, client, system_org, blog_org_scope
    ) -> None:
        with blog_org_scope(system_org):
            category = Category.objects.create(name="Tech", organization=system_org)

        with (
            blog_org_scope(None),
            override_settings(
                QS_SITE_BASE_URL="https://example.com",
                ALLOWED_HOSTS=["testserver", "other.example.org"],
            ),
        ):
            response = client.get(
                reverse("quickscale_blog:category_list", args=[category.slug]),
                HTTP_HOST="other.example.org",
            )

        assert response.context["seo"]["canonical"] == (
            f"https://example.com{category.get_absolute_url()}"
        )

    def test_tag_canonical_uses_the_configured_origin(
        self, client, system_org, blog_org_scope
    ) -> None:
        with blog_org_scope(system_org):
            tag = Tag.objects.create(name="Python", organization=system_org)

        with (
            blog_org_scope(None),
            override_settings(
                QS_SITE_BASE_URL="https://example.com",
                ALLOWED_HOSTS=["testserver", "other.example.org"],
            ),
        ):
            response = client.get(
                reverse("quickscale_blog:tag_list", args=[tag.slug]),
                HTTP_HOST="other.example.org",
            )

        assert response.context["seo"]["canonical"] == (
            f"https://example.com{tag.get_absolute_url()}"
        )

    def test_detail_relative_image_joins_the_configured_origin(
        self, client, author_user, system_org, blog_org_scope
    ) -> None:
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Imaged Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            Post.objects.filter(pk=post.pk).update(
                featured_image="blog/images/hero.jpg"
            )

        with (
            blog_org_scope(None),
            override_settings(
                QS_SITE_BASE_URL="https://example.com",
                ALLOWED_HOSTS=["testserver", "other.example.org"],
            ),
        ):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug]),
                HTTP_HOST="other.example.org",
            )

        seo = response.context["seo"]
        assert seo["image"].startswith("https://example.com/")
        assert seo["image"].endswith("hero.jpg")
        assert seo["json_ld"]["image"] == seo["image"]

    def test_detail_cdn_image_is_unchanged_by_the_configured_origin(
        self, client, author_user, system_org, settings, blog_org_scope
    ) -> None:
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="CDN Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            Post.objects.filter(pk=post.pk).update(
                featured_image="blog/images/hero.jpg"
            )

        with (
            blog_org_scope(None),
            override_settings(
                QS_SITE_BASE_URL="https://example.com",
                ALLOWED_HOSTS=["testserver", "other.example.org"],
            ),
        ):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug]),
                HTTP_HOST="other.example.org",
            )

        assert response.context["seo"]["image"] == (
            "https://cdn.example.com/media/blog/images/hero.jpg"
        )
