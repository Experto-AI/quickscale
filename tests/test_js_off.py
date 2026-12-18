"""Server-side JS-off proof for the blog's public pages.

Every public blog page is a complete server-rendered document on every load
path: a plain GET, JS-off navigation, a request carrying htmx headers and a
history restore all return the full page, with post content and category,
tag and pagination links as ordinary ``href`` anchors.  No blog navigation
is a partial swap, so the document head a reader receives is always the one
its URL's page renders.  The proof covers the four public HTML page routes:
list, detail, category and tag.  The RSS feed and sitemap are non-page
endpoints with their own suites.
"""

from __future__ import annotations

import re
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
    the same check run against a response without the page shell must fail,
    which is the rejecting control in ``TestTheProofRejectsAnIncompletePage``.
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


def _document_head(html: str) -> tuple[str, ...] | None:
    """Return every rendered SEO head tag, or ``None`` without a head.

    The tuple is the complete metadata the shell renders from the view's
    ``seo`` object — title, description, canonical, robots and Open Graph
    tags in document order — so any dropped or altered field on one load
    path compares unequal to the direct load's head.
    """
    head = re.search(r"<head>(.*?)</head>", html, re.DOTALL | re.IGNORECASE)
    if head is None:
        return None
    tags = re.findall(
        r"<title>.*?</title>|<meta\b[^>]*>|<link rel=\"canonical\"[^>]*>",
        head.group(1),
        re.DOTALL,
    )
    if not any(tag.startswith("<title>") for tag in tags):
        return None
    if not any(tag.startswith('<link rel="canonical"') for tag in tags):
        return None
    return tuple(tags)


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


class TestEveryLoadPathReturnsTheFullPage:
    """Plain, htmx-header and history-restore requests return the full page.

    Blog list navigation carries no htmx attributes, so no load path is a
    partial swap: a request sent with htmx headers, or with a
    history-restore header, receives the same server-rendered document a
    JS-off reader and a direct load receive.
    """

    def _assert_every_load_path_is_the_full_page(
        self, client, url, scope, markers
    ) -> None:
        with scope(None):
            responses = (
                client.get(url),
                htmx_request(client, "get", url, current_url=url),
                htmx_request(client, "get", url, history_restore=True),
            )
        for response in responses:
            _assert_js_off_page(response, markers=markers)
            assert 'id="blog-root"' in response.content.decode()
        heads = [_document_head(response.content.decode()) for response in responses]
        assert heads[0] is not None, "the direct load rendered no title/canonical head"
        assert all(head == heads[0] for head in heads[1:]), (
            "an htmx or history-restore load rendered a different head than direct"
        )

    def test_post_list_every_load_path_returns_the_full_page(
        self, client, author_user, system_org, blog_org_scope
    ):
        _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Load path post",
        )

        self._assert_every_load_path_is_the_full_page(
            client,
            reverse("quickscale_blog:post_list"),
            blog_org_scope,
            markers=('id="blog-results"', "Load path post"),
        )

    def test_post_list_page_two_every_load_path_returns_the_noindex_page(
        self, client, author_user, system_org, settings, blog_org_scope
    ):
        """Page 2 keeps its noindex head on htmx and history-restore loads."""
        settings.QS_BLOG_POSTS_PER_PAGE = 2
        for index in range(3):
            _create_published_post(
                author=author_user,
                org=system_org,
                scope=blog_org_scope,
                title=f"Paged load path post {index}",
            )

        url = reverse("quickscale_blog:post_list") + "?page=2"
        self._assert_every_load_path_is_the_full_page(
            client,
            url,
            blog_org_scope,
            markers=('id="blog-results"', "Page 2 of 2"),
        )

    def test_category_every_load_path_returns_the_full_page(
        self, client, author_user, system_org, blog_org_scope
    ):
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Engineering",
                description="Engineering posts and notes",
                organization=system_org,
            )
        _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Category load path post",
            category=category,
        )

        self._assert_every_load_path_is_the_full_page(
            client,
            category.get_absolute_url(),
            blog_org_scope,
            markers=('id="blog-results"', "Category load path post"),
        )

    def test_tag_every_load_path_returns_the_full_page(
        self, client, author_user, system_org, blog_org_scope
    ):
        with blog_org_scope(system_org):
            tag = Tag.objects.create(name="Python", organization=system_org)
        _create_published_post(
            author=author_user,
            org=system_org,
            scope=blog_org_scope,
            title="Tag load path post",
            tag=tag,
        )

        self._assert_every_load_path_is_the_full_page(
            client,
            tag.get_absolute_url(),
            blog_org_scope,
            markers=('id="blog-results"', "Tag load path post"),
        )


class TestTheProofRejectsAnIncompletePage:
    """Rejecting control: content without the page shell fails the check."""

    def test_the_js_off_check_rejects_a_response_without_the_page_shell(self):
        incomplete = HttpResponse("<div>content only</div>")

        with pytest.raises(AssertionError, match="full page document"):
            _assert_js_off_page(incomplete, markers=("content only",))
