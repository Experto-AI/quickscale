"""Server-side JS-off proof for the blog's public pages (SA381 (c)).

Every public blog page is a complete server-rendered document.  A plain GET,
with no htmx headers, returns the full page with its post content, category
and tag links and pagination links as ordinary ``href`` anchors, so a reader
without JavaScript (or a crawler) reaches the same content an htmx request
gets from the same URL.  The htmx fragment is an enhancement, never the only
place a reader can reach the content.

The proof covers the four public HTML page routes: list, detail, category and
tag.  The RSS feed and sitemap are non-page endpoints with their own suites.
"""

from __future__ import annotations

from collections.abc import Iterable

import pytest
from django.http import HttpResponse
from django.urls import reverse

from quickscale_modules_blog.models import Category, Post, Tag
from quickscale_ui.testing import htmx_request

pytestmark = pytest.mark.django_db


def _assert_js_off_page(
    response: HttpResponse,
    *,
    markers: Iterable[str] = (),
    links: Iterable[str] = (),
) -> None:
    """Assert a response is the complete page a JS-off reader receives.

    The check demands the page document itself, not only the content region:
    the same check run against an htmx-only fragment must fail, which is the
    rejecting control in ``TestTheProofRejectsAFragment``.
    """
    assert response.status_code == 200, response.status_code
    html = response.content.decode()
    assert "<!DOCTYPE html>" in html, "the response is not the full page document"
    assert "<html" in html, "the response has no page shell"
    assert "</html>" in html, "the response has no closing page shell"
    assert "<body" in html, "the response has no page body"
    for marker in markers:
        assert marker in html, f"missing server-rendered content: {marker}"
    for link in links:
        assert f'href="{link}"' in html, f"missing plain link: {link}"


def _assert_fragment_content_in_page(fragment_html: str, full_html: str) -> None:
    """Assert every byte of the fragment's content also renders in the page.

    The fragment is the page's own results region rendered from the same
    template and context, so its complete markup — text, links, attributes and
    all — must appear in the full page.  A field that only the fragment renders
    breaks the containment.
    """
    content_region = fragment_html.strip()
    assert content_region, "the fragment rendered no content"
    assert content_region in full_html, (
        "the full page is missing content the htmx fragment returned"
    )


def _create_published_post(
    *,
    author,
    org,
    scope,
    title: str,
    content: str = "Body copy",
    category: Category | None = None,
    tag: Tag | None = None,
) -> Post:
    """Create one published post in its organization scope."""
    with scope(org):
        post = Post.objects.create(
            title=title,
            author=author,
            content=content,
            status=Post.Status.PUBLISHED,
            category=category,
            organization=org,
        )
        if tag is not None:
            post.tags.add(tag)
    return post


class TestPublicPagesWithoutJavascript:
    """A plain GET returns the full page for every public blog page route."""

    def test_post_list_plain_get_is_a_complete_page(
        self, client, author_user, system_org, blog_org_scope
    ):
        """The list page carries its posts, filters and pagination as plain HTML."""
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Engineering", organization=system_org
            )
            tag = Tag.objects.create(name="Python", organization=system_org)
        post = _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Server-rendered post",
            category=category,
            tag=tag,
        )

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:post_list"))

        _assert_js_off_page(
            response,
            markers=('id="blog-results"', post.title, post.excerpt),
            links=(
                post.get_absolute_url(),
                category.get_absolute_url(),
                tag.get_absolute_url(),
            ),
        )

    def test_post_list_empty_plain_get_is_a_complete_page(self, client):
        """The empty state is server-rendered, not fetched by htmx."""
        response = client.get(reverse("quickscale_blog:post_list"))

        _assert_js_off_page(
            response,
            markers=('id="blog-results"', "No blog posts available."),
        )

    def test_post_list_page_two_plain_get_is_a_complete_page(
        self, client, author_user, system_org, settings, blog_org_scope
    ):
        """A pagination URL a JS-off reader follows returns the full page."""
        settings.QS_BLOG_POSTS_PER_PAGE = 2
        for index in range(3):
            _create_published_post(
                author=author_user,
                org=system_org,
                scope=blog_org_scope,
                title=f"Paged post {index}",
            )

        url = reverse("quickscale_blog:post_list")
        with blog_org_scope(None):
            first_page = client.get(url)
            second_page = client.get(url, {"page": 2})

        first_titles = [post.title for post in first_page.context["page_obj"]]
        second_titles = [post.title for post in second_page.context["page_obj"]]
        assert len(first_titles) == 2, first_titles
        assert len(second_titles) == 1, second_titles

        _assert_js_off_page(
            first_page,
            markers=('id="blog-results"', *first_titles),
            links=("?page=2",),
        )
        _assert_js_off_page(
            second_page,
            markers=('id="blog-results"', *second_titles, "Page 2 of 2"),
            links=("?page=1",),
        )

    def test_post_detail_plain_get_is_a_complete_page(
        self, client, author_user, system_org, blog_org_scope
    ):
        """The detail page carries the rendered body and its filter links."""
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Engineering", organization=system_org
            )
            tag = Tag.objects.create(name="Python", organization=system_org)
        post = _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Detail page post",
            content="Rendered **markdown** body.",
            category=category,
            tag=tag,
        )

        with blog_org_scope(None):
            response = client.get(post.get_absolute_url())

        _assert_js_off_page(
            response,
            markers=(post.title, "Rendered <strong>markdown</strong> body."),
            links=(
                category.get_absolute_url(),
                tag.get_absolute_url(),
                reverse("quickscale_blog:post_list"),
            ),
        )

    def test_category_list_plain_get_is_a_complete_page(
        self, client, author_user, system_org, settings, blog_org_scope
    ):
        """The category page carries its posts, pagination and back link."""
        settings.QS_BLOG_POSTS_PER_PAGE = 1
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Engineering", organization=system_org
            )
        _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="In the category",
            category=category,
        )
        _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Also in the category",
            category=category,
        )
        _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Outside the category",
        )

        with blog_org_scope(None):
            response = client.get(category.get_absolute_url())

        page_titles = [post.title for post in response.context["page_obj"]]
        assert page_titles, "the category page rendered no posts"
        _assert_js_off_page(
            response,
            markers=('id="blog-results"', category.name, *page_titles, "Page 1 of 2"),
            links=(reverse("quickscale_blog:post_list"), "?page=2"),
        )
        assert "Outside the category" not in response.content.decode()

    def test_tag_list_plain_get_is_a_complete_page(
        self, client, author_user, system_org, settings, blog_org_scope
    ):
        """The tag page carries its posts, pagination and back link."""
        settings.QS_BLOG_POSTS_PER_PAGE = 1
        with blog_org_scope(system_org):
            tag = Tag.objects.create(name="Python", organization=system_org)
        _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Tagged post",
            tag=tag,
        )
        _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Also tagged post",
            tag=tag,
        )
        _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Untagged post",
        )

        with blog_org_scope(None):
            response = client.get(tag.get_absolute_url())

        page_titles = [post.title for post in response.context["page_obj"]]
        assert page_titles, "the tag page rendered no posts"
        _assert_js_off_page(
            response,
            markers=('id="blog-results"', tag.name, *page_titles, "Page 1 of 2"),
            links=(reverse("quickscale_blog:post_list"), "?page=2"),
        )
        assert "Untagged post" not in response.content.decode()


class TestNoContentIsOnlyInTheFragment:
    """All content an htmx fragment returns also renders in the full page."""

    def _assert_fragment_is_contained_in_the_page(self, client, url, scope) -> None:
        with scope(None):
            full_page = client.get(url)
            fragment = htmx_request(client, "get", url, current_url=url)

        full_html = full_page.content.decode()
        fragment_html = fragment.content.decode()
        assert fragment.status_code == 200, fragment.status_code
        assert "<html" not in fragment_html, "an htmx request must get a fragment"
        assert 'id="blog-results"' in fragment_html

        page_titles = [post.title for post in full_page.context["page_obj"]]
        fragment_titles = [post.title for post in fragment.context["page_obj"]]
        assert fragment_titles == page_titles
        assert "Page 1 of 2" in fragment_html

        _assert_fragment_content_in_page(fragment_html, full_html)

    def test_content_parity_rejects_content_only_in_the_fragment(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Rejecting control: a page missing fragment content fails parity."""
        post = _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Parity control post",
        )
        url = reverse("quickscale_blog:post_list")

        with blog_org_scope(None):
            full_page = client.get(url)
            fragment = htmx_request(client, "get", url, current_url=url)

        full_html = full_page.content.decode()
        fragment_html = fragment.content.decode()
        _assert_fragment_content_in_page(fragment_html, full_html)

        tampered_full_html = full_html.replace(post.title, "", 1)
        assert tampered_full_html != full_html
        with pytest.raises(AssertionError, match="missing content"):
            _assert_fragment_content_in_page(fragment_html, tampered_full_html)

    def test_post_list_fragment_content_is_in_the_full_page(
        self, client, author_user, system_org, settings, blog_org_scope
    ):
        settings.QS_BLOG_POSTS_PER_PAGE = 2
        for index in range(3):
            _create_published_post(
                author=author_user,
                org=system_org,
                scope=blog_org_scope,
                title=f"Contained post {index}",
            )

        self._assert_fragment_is_contained_in_the_page(
            client, reverse("quickscale_blog:post_list"), blog_org_scope
        )

    def test_category_fragment_content_is_in_the_full_page(
        self, client, author_user, system_org, settings, blog_org_scope
    ):
        settings.QS_BLOG_POSTS_PER_PAGE = 1
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Engineering", organization=system_org
            )
        for index in range(2):
            _create_published_post(
                author=author_user,
                org=system_org,
                scope=blog_org_scope,
                title=f"Category post {index}",
                category=category,
            )

        self._assert_fragment_is_contained_in_the_page(
            client, category.get_absolute_url(), blog_org_scope
        )

    def test_tag_fragment_content_is_in_the_full_page(
        self, client, author_user, system_org, settings, blog_org_scope
    ):
        settings.QS_BLOG_POSTS_PER_PAGE = 1
        with blog_org_scope(system_org):
            tag = Tag.objects.create(name="Python", organization=system_org)
        for index in range(2):
            _create_published_post(
                author=author_user,
                org=system_org,
                scope=blog_org_scope,
                title=f"Tag post {index}",
                tag=tag,
            )

        self._assert_fragment_is_contained_in_the_page(
            client, tag.get_absolute_url(), blog_org_scope
        )


class TestTheProofRejectsAFragment:
    """Rejecting control: an htmx-only fragment fails the JS-off check."""

    def test_the_js_off_check_rejects_an_htmx_only_fragment(
        self, client, author_user, system_org, blog_org_scope
    ):
        post = _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Fragment-only post",
        )
        url = reverse("quickscale_blog:post_list")

        with blog_org_scope(None):
            fragment = htmx_request(client, "get", url, current_url=url)

        fragment_html = fragment.content.decode()
        assert post.title in fragment_html
        assert "<html" not in fragment_html

        with pytest.raises(AssertionError, match="full page document"):
            _assert_js_off_page(fragment, markers=(post.title,))
