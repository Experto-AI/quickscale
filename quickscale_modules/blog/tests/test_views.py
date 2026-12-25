"""Tests for blog views (single flat URL tree, T1.6)"""

import contextlib
from html import unescape
from html.parser import HTMLParser

import pytest
from django.conf import settings as django_settings
from django.core.cache import cache as django_cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import reverse
from PIL import Image
from quickscale_modules_blog.models import Category, Post, Tag
from quickscale_modules_orgs._constants import ACTIVE_ORG_SESSION_KEY
from quickscale_ui.cache import PRIVATE_CACHE_CONTROL, PUBLIC_CACHE_CONTROL
from quickscale_ui.testing import htmx_request


def _create_published_posts(
    author_user,
    org,
    *,
    count: int,
    category: Category | None = None,
    tag: Tag | None = None,
    title_prefix: str = "Post",
    blog_org_scope=None,
) -> list[Post]:
    posts: list[Post] = []
    scoper = blog_org_scope(org) if blog_org_scope else _null_context()
    with scoper:
        for index in range(count):
            post = Post.objects.create(
                title=f"{title_prefix} {index}",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=org,
            )
            if tag is not None:
                post.tags.add(tag)
            posts.append(post)
    return posts


@contextlib.contextmanager
def _null_context():
    """No-op context manager for callers that do not pass blog_org_scope."""
    yield


@pytest.mark.django_db
class TestPostListView:
    """Tests for PostListView"""

    def test_post_list_view(self, client, author_user, system_org, blog_org_scope):
        """Test post list displays published posts"""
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
            response = client.get(reverse("quickscale_blog:post_list"))
        assert response.status_code == 200
        assert "Published Post" in str(response.content)
        assert "Draft Post" not in str(response.content)
        assert 'class="qs-card"' in response.content.decode()

    def test_post_list_empty_renders_the_kit_empty_state(self, client):
        """An empty blog index renders the kit's empty-state region."""
        response = client.get(reverse("quickscale_blog:post_list"))

        assert response.status_code == 200
        assert 'class="qs-empty"' in response.content.decode()
        assert "No blog posts available." in response.content.decode()

    def test_post_list_uses_runtime_posts_per_page_setting(
        self,
        client,
        author_user,
        system_org,
        settings,
        blog_org_scope,
    ):
        """Test post list pagination reads QS_BLOG_POSTS_PER_PAGE at runtime."""
        settings.QS_BLOG_POSTS_PER_PAGE = 2
        _create_published_posts(
            author_user, system_org, count=3, blog_org_scope=blog_org_scope
        )

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:post_list"))

        assert response.status_code == 200
        assert response.context["paginator"].per_page == 2
        assert len(response.context["page_obj"].object_list) == 2
        assert response.context["is_paginated"] is True
        html = response.content.decode()
        assert 'class="qs-pagination"' in html
        assert "?page=2" in html

    # An invalid QS_BLOG_POSTS_PER_PAGE is refused by the generic startup check
    # (rule 3) before a request runs; the view reads the value directly and
    # never falls back to a code default.

    def test_post_list_omits_legacy_unroutable_posts(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Legacy published posts without a routable slug leave the index usable."""
        with blog_org_scope(system_org):
            Post.objects.create(
                title="Routable Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            blank = Post.objects.create(
                title="Unroutable Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            Post.objects.filter(pk=blank.pk).update(slug="")
            malformed = Post.objects.create(
                title="Malformed Slug Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            Post.objects.filter(pk=malformed.pk).update(slug="legacy.slug")

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:post_list"))

        assert response.status_code == 200
        html = response.content.decode()
        assert "Routable Post" in html
        assert "Unroutable Post" not in html
        assert "Malformed Slug Post" not in html


@pytest.mark.django_db
class TestPostDetailView:
    """Tests for PostDetailView"""

    def test_post_detail_view(self, client, author_user, system_org, blog_org_scope):
        """Test post detail view"""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Test Post",
                author=author_user,
                content="Test content",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )
        assert response.status_code == 200
        assert "Test Post" in str(response.content)

    def test_post_detail_renders_unlinked_labels_for_unroutable_taxonomy(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Blank-slug category and tag render as text on the detail page."""
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="日本語カテゴリ", organization=system_org
            )
            tag = Tag.objects.create(name="日本語タグ", organization=system_org)
            assert category.slug == ""
            assert tag.slug == ""
            post = Post.objects.create(
                title="Unroutable Taxonomy Detail Post",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=system_org,
            )
            post.tags.add(tag)

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert "日本語カテゴリ" in html
        assert "日本語タグ" in html
        assert 'href="/blog/category/"' not in html
        assert 'href="/blog/tag/"' not in html

    def test_post_detail_links_routable_taxonomy(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Category and tag links stay linked when their slugs reverse."""
        with blog_org_scope(system_org):
            category = Category.objects.create(name="Tech", organization=system_org)
            tag = Tag.objects.create(name="Python", organization=system_org)
            post = Post.objects.create(
                title="Routable Taxonomy Detail Post",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=system_org,
            )
            post.tags.add(tag)

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="/blog/category/tech/"' in html
        assert 'href="/blog/tag/python/"' in html

    def test_post_detail_draft_not_found(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test that draft posts return 404"""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Draft Post",
                author=author_user,
                content="Draft content",
                status="draft",
                organization=system_org,
            )
        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )
        assert response.status_code == 404

    def test_post_detail_previously_published_draft_returns_410(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A post published once and withdrawn returns 410 Gone."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Withdrawn Post",
                author=author_user,
                content="Withdrawn content",
                status="published",
                organization=system_org,
            )
            post.status = "draft"
            post.save()

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 410

    def test_post_detail_excerpt_save_with_unsaved_published_status_stays_404(
        self, client, author_user, system_org, blog_org_scope
    ):
        """An excerpt-only save with an unsaved status never marks a draft published."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Staged Publish Post",
                author=author_user,
                content="Draft content",
                status="draft",
                organization=system_org,
            )
            post.status = "published"
            post.excerpt = "Edited excerpt"
            post.save(update_fields=["excerpt"])
            post.refresh_from_db()
            assert post.status == "draft"
            assert post.published_at is None
            assert post.ever_published is False

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 404

    def test_post_detail_renamed_slug_redirects_permanently(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Every previous slug of a published post permanently redirects."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Renamed Post",
                author=author_user,
                content="Renamed content",
                slug="first-slug",
                status="published",
                organization=system_org,
            )
            post.slug = "second-slug"
            post.save()
            post.slug = "third-slug"
            post.save()

        with blog_org_scope(None):
            for old_slug in ("first-slug", "second-slug"):
                response = client.get(
                    reverse("quickscale_blog:post_detail", args=[old_slug])
                )
                assert response.status_code == 301
                assert response["Location"] == post.get_absolute_url()

    def test_post_detail_unroutable_alias_410s_until_repaired(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A historical slug of an unroutable post answers 410, then 301 once repaired."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="東京",
                slug="old-slug",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            post.slug = ""
            post.save()
            post.refresh_from_db()
            assert post.slug == ""
            assert post.slug_history == ["old-slug"]

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=["old-slug"])
            )

        assert response.status_code == 410

        with blog_org_scope(system_org):
            post.slug = "repaired-slug"
            post.save()

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=["old-slug"])
            )

        assert response.status_code == 301
        assert response["Location"] == "/blog/post/repaired-slug/"

        with blog_org_scope(system_org):
            Post.objects.filter(pk=post.pk).update(slug="legacy.slug")

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=["old-slug"])
            )

        assert response.status_code == 410

    def test_post_detail_renamed_slug_of_hidden_post_returns_410(
        self, client, author_user, system_org, blog_org_scope
    ):
        """An old slug of a withdrawn post returns 410, never a redirect."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Hidden Renamed Post",
                author=author_user,
                content="Hidden content",
                slug="hidden-old-slug",
                status="published",
                organization=system_org,
            )
            post.slug = "hidden-new-slug"
            post.save()
            post.status = "draft"
            post.save()

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=["hidden-old-slug"])
            )

        assert response.status_code == 410

    def test_post_detail_current_slug_wins_over_an_older_alias(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A new post at an old slug serves its own page instead of a redirect."""
        with blog_org_scope(system_org):
            first = Post.objects.create(
                title="First Renamed Post",
                author=author_user,
                content="First content",
                slug="shared-slug",
                status="published",
                organization=system_org,
            )
            first.slug = "first-renamed-slug"
            first.save()
            Post.objects.create(
                title="Second Post",
                author=author_user,
                content="Second content",
                slug="shared-slug",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=["shared-slug"])
            )

        assert response.status_code == 200
        assert "Second Post" in response.content.decode()

    def test_post_detail_partial_publish_keeps_the_410_after_timestamp_clear(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A partial publish and a cleared timestamp still identify a withdrawn post."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Partially Published Post",
                author=author_user,
                content="Content",
                status="draft",
                organization=system_org,
            )
            post.status = "published"
            post.save(update_fields=["status"])
            post.refresh_from_db()
            assert post.published_at is not None
            assert post.ever_published is True

            post.status = "draft"
            post.save(update_fields=["status"])
            post.published_at = None
            post.save(update_fields=["published_at"])
            post.refresh_from_db()
            assert post.published_at is None
            assert post.ever_published is True

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 410

    def test_post_detail_pre_marker_published_row_returns_410(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A row written before ever_published existed stays 410-eligible."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Pre-Marker Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            # Simulate an upgraded row: the column exists, the row predates it,
            # and only the retained publication timestamp identifies it.
            Post.objects.filter(pk=post.pk).update(
                ever_published=False,
                status="draft",
            )
            post.refresh_from_db()
            assert post.ever_published is False
            assert post.published_at is not None

            # The first post-upgrade save clears the timestamp; the persisted
            # value must still set the marker.
            post.published_at = None
            post.save(update_fields=["published_at"])
            post.refresh_from_db()
            assert post.published_at is None
            assert post.ever_published is True

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 410

    def test_post_detail_published_alias_wins_over_a_draft_reuse(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A never-published draft history must not mask a published alias."""
        with blog_org_scope(system_org):
            published = Post.objects.create(
                title="Published Alias Post",
                author=author_user,
                content="Content",
                slug="reused-alias",
                status="published",
                organization=system_org,
            )
            published.slug = "published-current-slug"
            published.save()
            draft = Post.objects.create(
                title="Draft Alias Post",
                author=author_user,
                content="Content",
                slug="reused-alias",
                status="draft",
                organization=system_org,
            )
            draft.slug = "draft-current-slug"
            draft.save()

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=["reused-alias"])
            )

        assert response.status_code == 301
        assert response["Location"] == published.get_absolute_url()

    def test_post_detail_renamed_slug_is_org_scoped(
        self, client, org_a, org_a_admin, blog_org_scope
    ):
        """An anonymous reader cannot follow another organization's alias."""
        with blog_org_scope(org_a):
            post = Post.objects.create(
                title="Org A Renamed Post",
                author=org_a_admin,
                content="Org A content",
                slug="org-a-old-slug",
                status="published",
                organization=org_a,
            )
            post.slug = "org-a-new-slug"
            post.save()

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=["org-a-old-slug"])
            )

        assert response.status_code == 404

    def test_post_detail_renders_through_the_kit(
        self, client, author_user, system_org, blog_org_scope
    ):
        """The detail page renders kit cards and only the prose stylesheet."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Styled Post",
                author=author_user,
                content="# Heading\n\nStyled content",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert 'class="qs-card"' in html
        assert 'class="qs-card-content"' in html
        assert 'class="blog-prose"' in html
        assert "quickscale_blog/css/prose.css" in html
        assert "Styled content" in html
        assert "quickscale_blog/css/blog.css" not in html

    @pytest.mark.parametrize(
        ("source", "start", "end"),
        [
            (
                "```\n<node> & \"quote\" 'apostrophe' &lt;\n```",
                "<pre><code>",
                "\n</code></pre>",
            ),
            ("`<node> & \"quote\" 'apostrophe' &lt;`", "<code>", "</code>"),
        ],
    )
    def test_post_detail_renders_code_metacharacters_once(
        self, client, author_user, system_org, blog_org_scope, source, start, end
    ):
        """Fenced and inline code display the source literally."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Code Post",
                author=author_user,
                content=source,
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(post.get_absolute_url())

        assert response.status_code == 200
        page = response.content.decode()
        assert start in page
        escaped = page.split(start, 1)[1].split(end, 1)[0]
        assert "<node>" not in escaped
        assert unescape(escaped) == """<node> & "quote" 'apostrophe' &lt;"""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            ("> A quotation", "<blockquote>\n<p>A quotation</p>\n</blockquote>"),
            ("- One item", "<ul>\n<li>One item</li>\n</ul>"),
            ("| Name |\n| --- |\n| Sample |", "<td>Sample</td>"),
            (
                "![Diagram](/media/diagram.png)",
                '<img alt="Diagram" src="/media/diagram.png"',
            ),
        ],
    )
    def test_post_detail_preserves_markdown_structure(
        self, client, author_user, system_org, blog_org_scope, source, expected
    ):
        """Markdown syntax reaches the public page as structure."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Formatted Post",
                author=author_user,
                content=source,
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(post.get_absolute_url())

        assert response.status_code == 200
        assert expected in response.content.decode()

    @pytest.mark.parametrize(
        ("source", "literal"),
        [
            ('<iframe src="/example"></iframe>', "&lt;iframe"),
            ('Text <img src="/example" onerror="noop">', "&lt;img"),
            ("![Diagram](/media/diagram.png){onerror=noop}", "{onerror=noop}"),
        ],
    )
    def test_post_detail_keeps_author_html_and_attributes_inert(
        self, client, author_user, system_org, blog_org_scope, source, literal
    ):
        """Only the public renderer can create tags and attributes."""

        class NoAuthorMarkup(HTMLParser):
            def handle_starttag(self, tag, attrs):
                """Reject authored iframe, image source and event attributes."""
                assert tag != "iframe"
                assert ("src", "/example") not in attrs
                assert not any(name.startswith("on") for name, _ in attrs)

        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Literal Post",
                author=author_user,
                content=source,
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(post.get_absolute_url())

        assert response.status_code == 200
        html = response.content.decode()
        assert literal in html
        NoAuthorMarkup().feed(html)

    @pytest.mark.parametrize(
        "destination",
        ["javascript:example", "data:image/png;base64,AAAA", "javascript&#58;example"],
    )
    def test_post_detail_drops_unsafe_markdown_image_sources(
        self, client, author_user, system_org, blog_org_scope, destination
    ):
        """Disallowed image URLs do not become requests; alt text remains."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Image Destination Post",
                author=author_user,
                content=f"![Diagram]({destination})",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(post.get_absolute_url())

        assert response.status_code == 200
        assert '<img alt="Diagram" />' in response.content.decode()

    def test_post_detail_checks_link_scheme_after_entity_decoding(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A character reference cannot change how the browser reads the scheme."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Encoded Destination Post",
                author=author_user,
                content="[Example](javascript&#58;example)",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(post.get_absolute_url())

        assert response.status_code == 200
        assert '<a href="">Example</a>' in response.content.decode()

    def test_post_detail_escapes_inline_html_in_markdown(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test markdown rendering escapes raw HTML from post content"""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Unsafe Post",
                author=author_user,
                content="# Heading\n\n<script>alert('xss')</script>",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert "<script>alert('xss')</script>" not in html
        assert "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;" in html

    def test_post_detail_renders_markdown_image_links(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test markdown image syntax renders inline images from uploaded URLs."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Image Markdown Post",
                author=author_user,
                content="![Diagram](https://cdn.example.com/blog/diagram.png)",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert (
            '<img alt="Diagram" src="https://cdn.example.com/blog/diagram.png"' in html
        )

    def test_post_detail_renders_featured_image(
        self,
        client,
        author_user,
        system_org,
        tmp_path,
        settings,
        blog_org_scope,
    ):
        """Test post detail renders the featured image uploaded via the model field."""
        settings.MEDIA_ROOT = str(tmp_path)

        image = Image.new("RGB", (800, 450), color="purple")
        image_path = tmp_path / "featured.png"
        image.save(str(image_path), format="PNG")

        with open(image_path, "rb") as image_handle:
            uploaded_file = SimpleUploadedFile(
                "featured.png",
                image_handle.read(),
                content_type="image/png",
            )

        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Featured Image Post",
                author=author_user,
                content="Body",
                status="published",
                featured_image=uploaded_file,
                featured_image_alt="Featured diagram",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert "Featured diagram" in html
        assert post.get_featured_image_url() in html

    def test_post_detail_uses_helper_backed_featured_image_url(
        self,
        client,
        author_user,
        system_org,
        tmp_path,
        settings,
        blog_org_scope,
    ):
        """Post detail should render helper-backed public URLs instead of direct `.url`."""
        settings.MEDIA_ROOT = str(tmp_path)
        settings.QS_STORAGE_PUBLIC_BASE_URL = "https://cdn.example.com/media"

        image = Image.new("RGB", (800, 450), color="purple")
        image_path = tmp_path / "featured-cdn.png"
        image.save(str(image_path), format="PNG")

        with open(image_path, "rb") as image_handle:
            uploaded_file = SimpleUploadedFile(
                "featured-cdn.png",
                image_handle.read(),
                content_type="image/png",
            )

        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Featured CDN Post",
                author=author_user,
                content="Body",
                status="published",
                featured_image=uploaded_file,
                featured_image_alt="Featured CDN diagram",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert f'src="{post.get_featured_image_url()}"' in html
        assert f'src="{post.featured_image.url}"' not in html

    # ------------------------------------------------------------------
    # Markdown URI scheme sanitization
    # ------------------------------------------------------------------

    def test_post_detail_sanitizes_javascript_markdown_links(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test markdown []() javascript: links are neutralized in rendered output."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="JS Link Post",
                author=author_user,
                content="[Click](javascript:alert(1))",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        # The href must not contain javascript: — it should be neutralized to ""
        assert 'href="javascript:alert(1)"' not in html
        assert 'href=""' in html
        # Link text should still be present
        assert "Click" in html

    def test_post_detail_sanitizes_tab_obfuscated_javascript(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test markdown []() links with tab-obfuscated javascript: scheme are neutralized.

        Note: the markdown parser converts control characters in URLs to
        spaces before the sanitizer sees them, so ``java\\tscript:``
        renders as ``java    script:alert(1)`` in the href.  Browsers do
        NOT strip interior spaces from URLs, so this is not an executable
        ``javascript:`` scheme — the tab-obfuscation attack is blocked by
        the markdown parser itself.  The shared sanitizer's control-char
         normalisation handles the general case when a tab reaches the
        sanitizer via a non-markdown path.
        """
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Tab JS Link Post",
                author=author_user,
                content="[Click](java\tscript:alert(1))",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="javascript:' not in html
        assert "javascript:alert(1)" not in html
        assert "Click" in html

    def test_post_detail_sanitizes_newline_obfuscated_javascript(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test markdown []() links with newline-obfuscated javascript: scheme are neutralized."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="NL JS Link Post",
                author=author_user,
                content="[Click](java\nscript:alert(1))",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="java' not in html
        assert "javascript:alert(1)" not in html
        assert "Click" in html

    def test_post_detail_sanitizes_case_variant_javascript(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test markdown []() links with case-variant javascript: scheme are neutralized."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Case JS Link Post",
                author=author_user,
                content="[Click](JaVaScRiPt:alert(1))",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="JaVaScRiPt:alert(1)"' not in html
        assert "javascript:alert(1)" not in html
        assert "Click" in html

    def test_post_detail_sanitizes_data_scheme(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test markdown []() data: links are neutralized in rendered output."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Data Link Post",
                author=author_user,
                content="[Payload](data:text/html,test)",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="data:' not in html
        assert "Payload" in html

    def test_post_detail_sanitizes_vbscript_scheme(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test markdown []() vbscript: links are neutralized in rendered output."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="VB Link Post",
                author=author_user,
                content="[VB](vbscript:msgbox(1))",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="vbscript:' not in html
        assert "VB" in html

    def test_post_detail_preserves_https_markdown_links(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test legitimate https: markdown links remain clickable."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Safe Link Post",
                author=author_user,
                content="[Example](https://example.com/page)",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="https://example.com/page"' in html

    def test_post_detail_preserves_mailto_markdown_links(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Test legitimate mailto: markdown links remain clickable."""
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Mailto Link Post",
                author=author_user,
                content="[Email](mailto:user@example.com)",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert 'href="mailto:user@example.com"' in html


@pytest.mark.django_db
class TestCategoryListView:
    """Tests for CategoryListView"""

    def test_category_list_view(self, client, author_user, system_org, blog_org_scope):
        """Test category list displays published posts in category"""
        with blog_org_scope(system_org):
            category = Category.objects.create(name="Tech", organization=system_org)
            Post.objects.create(
                title="Tech Post",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=system_org,
            )
            Post.objects.create(
                title="Draft Tech Post",
                author=author_user,
                content="Content",
                status="draft",
                category=category,
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:category_list", args=[category.slug])
            )
        assert response.status_code == 200
        assert "Tech Post" in str(response.content)
        assert "Draft Tech Post" not in str(response.content)
        assert 'class="qs-card"' in response.content.decode()
        assert response.context["category"] == category

    def test_category_list_uses_runtime_posts_per_page_setting(
        self,
        client,
        author_user,
        system_org,
        settings,
        blog_org_scope,
    ):
        """Test category list pagination reads QS_BLOG_POSTS_PER_PAGE at runtime."""
        settings.QS_BLOG_POSTS_PER_PAGE = 2
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Paginated Tech", organization=system_org
            )
        _create_published_posts(
            author_user,
            system_org,
            count=3,
            category=category,
            title_prefix="Category Post",
            blog_org_scope=blog_org_scope,
        )

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:category_list", args=[category.slug])
            )

        assert response.status_code == 200
        assert response.context["paginator"].per_page == 2
        assert len(response.context["page_obj"].object_list) == 2

    def test_category_list_omits_legacy_blank_slug_posts(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A category page leaves legacy blank-slug posts out of its cards."""
        with blog_org_scope(system_org):
            category = Category.objects.create(name="Tech", organization=system_org)
            Post.objects.create(
                title="Routable Category Post",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=system_org,
            )
            blank = Post.objects.create(
                title="Unroutable Category Post",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=system_org,
            )
            Post.objects.filter(pk=blank.pk).update(slug="")

        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:category_list", args=[category.slug])
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert "Routable Category Post" in html
        assert "Unroutable Category Post" not in html

    def test_category_list_view_nonexistent(self, client):
        """Test category list with nonexistent slug returns 404"""
        response = client.get(
            reverse("quickscale_blog:category_list", args=["nonexistent"])
        )

        assert response.status_code == 404


@pytest.mark.django_db
class TestTagListView:
    """Tests for TagListView"""

    def test_tag_list_view(self, client, author_user, system_org, blog_org_scope):
        """Test tag list displays published posts with tag"""
        with blog_org_scope(system_org):
            tag = Tag.objects.create(name="Python", organization=system_org)
            post = Post.objects.create(
                title="Python Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            post.tags.add(tag)

            draft = Post.objects.create(
                title="Draft Python",
                author=author_user,
                content="Content",
                status="draft",
                organization=system_org,
            )
            draft.tags.add(tag)

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:tag_list", args=[tag.slug]))
        assert response.status_code == 200
        assert "Python Post" in str(response.content)
        assert "Draft Python" not in str(response.content)
        assert 'class="qs-card"' in response.content.decode()
        assert response.context["tag"] == tag

    def test_tag_list_uses_runtime_posts_per_page_setting(
        self,
        client,
        author_user,
        system_org,
        settings,
        blog_org_scope,
    ):
        """Test tag list pagination reads QS_BLOG_POSTS_PER_PAGE at runtime."""
        settings.QS_BLOG_POSTS_PER_PAGE = 2
        with blog_org_scope(system_org):
            tag = Tag.objects.create(name="Paginated Python", organization=system_org)
        _create_published_posts(
            author_user,
            system_org,
            count=3,
            tag=tag,
            title_prefix="Tag Post",
            blog_org_scope=blog_org_scope,
        )

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:tag_list", args=[tag.slug]))

        assert response.status_code == 200
        assert response.context["paginator"].per_page == 2
        assert len(response.context["page_obj"].object_list) == 2

    def test_tag_list_omits_legacy_blank_slug_posts(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A tag page leaves legacy blank-slug posts out of its cards."""
        with blog_org_scope(system_org):
            tag = Tag.objects.create(name="Python", organization=system_org)
            valid = Post.objects.create(
                title="Routable Tag Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            valid.tags.add(tag)
            blank = Post.objects.create(
                title="Unroutable Tag Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            blank.tags.add(tag)
            Post.objects.filter(pk=blank.pk).update(slug="")

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:tag_list", args=[tag.slug]))

        assert response.status_code == 200
        html = response.content.decode()
        assert "Routable Tag Post" in html
        assert "Unroutable Tag Post" not in html

    def test_tag_list_view_nonexistent(self, client):
        """Test tag list with nonexistent slug returns 404"""
        response = client.get(reverse("quickscale_blog:tag_list", args=["nonexistent"]))

        assert response.status_code == 404


@pytest.mark.django_db
class TestBlogFullNavigation:
    """List, category and tag navigation is ordinary full-page navigation.

    Tag and pagination links change the page (its URL and, across the page-1
    boundary, its ``noindex`` head), and a partial swap cannot update the
    complete head, so every link is a plain anchor: with JavaScript on, the
    browser still performs a native load, identical to JS-off, history and
    direct loads of the same URL.
    """

    def test_post_list_htmx_request_returns_the_full_page(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Even a request carrying htmx headers gets the complete page."""
        with blog_org_scope(system_org):
            Post.objects.create(
                title="Htmx Requested Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )

        url = reverse("quickscale_blog:post_list")
        with blog_org_scope(None):
            response = htmx_request(
                client,
                "get",
                url,
                current_url=url,
                target="blog-root",
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert "Htmx Requested Post" in html
        assert 'id="blog-root"' in html
        assert 'id="blog-results"' in html
        assert "<html" in html

    def test_post_list_plain_get_returns_the_full_page(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A request without htmx headers gets the same complete page."""
        with blog_org_scope(system_org):
            Post.objects.create(
                title="Full Page Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:post_list"))

        assert response.status_code == 200
        html = response.content.decode()
        assert "<html" in html
        assert "Full Page Post" in html
        assert 'id="blog-root"' in html
        assert 'id="blog-results"' in html

    def test_history_restore_returns_the_full_page(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A history restore gets the same complete page as a direct load."""
        with blog_org_scope(system_org):
            Post.objects.create(
                title="Restored Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )

        with blog_org_scope(None):
            response = htmx_request(
                client,
                "get",
                reverse("quickscale_blog:post_list"),
                history_restore=True,
            )

        assert response.status_code == 200
        html = response.content.decode()
        assert "<html" in html
        assert "Restored Post" in html
        assert 'id="blog-root"' in html

    def test_htmx_request_without_posts_returns_the_full_empty_page(self, client, db):
        """The empty state renders in the complete page, not a fragment."""
        response = htmx_request(
            client,
            "get",
            reverse("quickscale_blog:post_list"),
        )

        assert response.status_code == 200
        html = response.content.decode()
        assert 'class="qs-empty"' in html
        assert "No blog posts available." in html
        assert "<html" in html

    def test_pagination_links_are_plain_anchors_to_the_next_page(
        self,
        client,
        author_user,
        system_org,
        settings,
        blog_org_scope,
    ):
        """Pagination links navigate natively, so page 2 loads its own head."""
        settings.QS_BLOG_POSTS_PER_PAGE = 2
        _create_published_posts(
            author_user,
            system_org,
            count=3,
            title_prefix="Paged Post",
            blog_org_scope=blog_org_scope,
        )

        url = reverse("quickscale_blog:post_list")
        with blog_org_scope(None):
            full_page = client.get(url)
            second_page = client.get(f"{url}?page=2")

        html = full_page.content.decode()
        assert 'href="?page=2"' in html
        assert "hx-get" not in html
        assert "hx-push-url" not in html

        assert second_page.status_code == 200
        second_html = second_page.content.decode()
        assert "Paged Post 0" in second_html
        assert "Paged Post 2" not in second_html
        assert "<html" in second_html

    def test_tag_links_are_plain_anchors_to_the_tag_page(
        self, client, author_user, system_org, blog_org_scope
    ):
        """Tag links navigate natively, so the tag page loads its own head."""
        with blog_org_scope(system_org):
            tag = Tag.objects.create(name="Navigation Tag", organization=system_org)
            post = Post.objects.create(
                title="Tagged Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            post.tags.add(tag)

        tag_url = reverse("quickscale_blog:tag_list", args=[tag.slug])
        with blog_org_scope(None):
            full_page = client.get(reverse("quickscale_blog:post_list"))

        html = full_page.content.decode()
        assert f'href="{tag_url}"' in html
        assert f'hx-get="{tag_url}"' not in html
        assert "hx-push-url" not in html

    def test_tag_list_htmx_request_returns_the_full_page(
        self, client, author_user, system_org, blog_org_scope
    ):
        """The tag page answers every request with its complete page."""
        with blog_org_scope(system_org):
            tag = Tag.objects.create(name="Navigation Tag", organization=system_org)
            post = Post.objects.create(
                title="Tagged Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )
            post.tags.add(tag)

        url = reverse("quickscale_blog:tag_list", args=[tag.slug])
        with blog_org_scope(None):
            response = htmx_request(client, "get", url, current_url=url)

        assert response.status_code == 200
        html = response.content.decode()
        assert "Tagged Post" in html
        assert 'Posts tagged with "Navigation Tag"' in html
        assert (
            f'<a class="qs-btn qs-btn-link" href="{reverse("quickscale_blog:post_list")}">'
            in html
        )
        assert "<html" in html
        assert 'id="blog-root"' in html

    def test_category_list_htmx_request_returns_the_full_page(
        self, client, author_user, system_org, blog_org_scope
    ):
        """The category page answers every request with its complete page."""
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Navigation Category", organization=system_org
            )
            Post.objects.create(
                title="Categorized Post",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=system_org,
            )

        url = reverse("quickscale_blog:category_list", args=[category.slug])
        with blog_org_scope(None):
            response = htmx_request(client, "get", url, current_url=url)

        assert response.status_code == 200
        html = response.content.decode()
        assert "Categorized Post" in html
        assert "Navigation Category" in html
        assert (
            f'<a class="qs-btn qs-btn-link" href="{reverse("quickscale_blog:post_list")}">'
            in html
        )
        assert "<html" in html
        assert 'id="blog-root"' in html

    def test_list_responses_vary_on_hx_request_at_the_cache_boundary(
        self, client, author_user, system_org, settings, blog_org_scope
    ):
        """Public caching keeps HX responses private behind the same Vary.

        The public cache answers a plain anonymous request publicly and an
        HX request privately on the same URL, so both responses must vary on
        ``HX-Request`` or a shared cache can serve one for the other.
        """
        settings.QS_PUBLIC_CACHING = True
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Cache Category", organization=system_org
            )
            tag = Tag.objects.create(name="Cache Tag", organization=system_org)
            post = Post.objects.create(
                title="Cache Post",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=system_org,
            )
            post.tags.add(tag)

        urls = [
            reverse("quickscale_blog:post_list"),
            reverse("quickscale_blog:category_list", args=[category.slug]),
            reverse("quickscale_blog:tag_list", args=[tag.slug]),
        ]

        with blog_org_scope(None):
            for url in urls:
                plain = Client().get(url)
                htmx = htmx_request(Client(), "get", url, current_url=url)

                assert plain["Cache-Control"] == PUBLIC_CACHE_CONTROL, url
                assert "HX-Request" in plain["Vary"], url
                assert htmx["Cache-Control"] == PRIVATE_CACHE_CONTROL, url
                assert "HX-Request" in htmx["Vary"], url

    def test_warmed_plain_response_is_reused_but_hx_reaches_the_origin(
        self, client, author_user, system_org, settings, blog_org_scope
    ):
        """A cache on the request path reuses the plain response, misses HX."""
        settings.QS_PUBLIC_CACHING = True
        with blog_org_scope(system_org):
            post = Post.objects.create(
                title="Warm Cache Post",
                author=author_user,
                content="Content",
                status="published",
                organization=system_org,
            )

        url = reverse("quickscale_blog:post_list")
        middleware = [
            "django.middleware.cache.CacheMiddleware",
            *django_settings.MIDDLEWARE,
        ]
        django_cache.clear()
        try:
            with override_settings(MIDDLEWARE=middleware, CACHE_MIDDLEWARE_SECONDS=60):
                with blog_org_scope(None):
                    first = Client().get(url)
                    assert "Warm Cache Post" in first.content.decode()
                    assert first["Cache-Control"] == PUBLIC_CACHE_CONTROL

                    with blog_org_scope(system_org):
                        post.delete()

                    reused = Client().get(url)
                    assert "Warm Cache Post" in reused.content.decode()

                    htmx = htmx_request(Client(), "get", url, current_url=url)
                    assert "Warm Cache Post" not in htmx.content.decode()
                    assert htmx["Cache-Control"] == PRIVATE_CACHE_CONTROL
        finally:
            django_cache.clear()

    def test_list_renders_unlinked_labels_for_unroutable_taxonomy(
        self, client, author_user, system_org, blog_org_scope
    ):
        """A post with empty-slug category/tag still renders its list card."""
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="日本語カテゴリ", organization=system_org
            )
            tag = Tag.objects.create(name="日本語タグ", organization=system_org)
            assert category.slug == ""
            assert tag.slug == ""
            post = Post.objects.create(
                title="Unroutable Taxonomy Post",
                author=author_user,
                content="Content",
                status="published",
                category=category,
                organization=system_org,
            )
            post.tags.add(tag)

        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:post_list"))

        assert response.status_code == 200
        html = response.content.decode()
        assert "Unroutable Taxonomy Post" in html
        assert "日本語カテゴリ" in html
        assert "日本語タグ" in html
        assert 'href="/blog/category/"' not in html
        assert 'href="/blog/tag/"' not in html


@pytest.mark.django_db
class TestAuthorlessPostRendering:
    """Tests for rendering pages with authorless posts"""

    def test_authorless_post_omits_author_label_on_all_pages(
        self, client, system_org, blog_org_scope
    ):
        """Test authorless post omits fallback label across list/detail/category/tag pages"""
        with blog_org_scope(system_org):
            category = Category.objects.create(
                name="Authorless Category", organization=system_org
            )
            tag = Tag.objects.create(name="Authorless Tag", organization=system_org)
            post = Post.objects.create(
                title="Authorless Post",
                author=None,
                content="Authorless content",
                status="published",
                category=category,
                organization=system_org,
            )
            post.tags.add(tag)

        page_urls = [
            reverse("quickscale_blog:post_list"),
            reverse("quickscale_blog:post_detail", args=[post.slug]),
            reverse("quickscale_blog:category_list", args=[category.slug]),
            reverse("quickscale_blog:tag_list", args=[tag.slug]),
        ]

        with blog_org_scope(None):
            for url in page_urls:
                response = client.get(url)
                assert response.status_code == 200
                assert "Unknown author" not in response.content.decode()


# ---------------------------------------------------------------------------
# Authenticated flat-route view coverage (CR-T16-003)
# ---------------------------------------------------------------------------


def _activate_org_in_session(client, organization):
    """Set the active org in the client session for TenantMiddleware."""
    session = client.session
    session[ACTIVE_ORG_SESSION_KEY] = str(organization.id)
    session.save()


@pytest.mark.django_db
class TestAuthenticatedOrgScopedViews:
    """Authenticated users see only their active org's content on flat routes."""

    def test_authenticated_user_sees_own_org_posts_on_list(
        self, client, org_a, org_a_admin, blog_org_scope
    ):
        """Logged-in user scoped to Org A sees Org A posts on /blog/."""
        with blog_org_scope(org_a):
            Post.objects.create(
                title="Org A Post",
                author=org_a_admin,
                content="Org A content",
                status="published",
                organization=org_a,
            )
        client.force_login(org_a_admin)
        _activate_org_in_session(client, org_a)
        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:post_list"))
        assert response.status_code == 200
        assert "Org A Post" in response.content.decode()

    def test_authenticated_user_omits_other_org_posts_on_list(
        self, client, org_a, org_a_admin, org_b, blog_org_scope
    ):
        """User scoped to Org A does not see Org B posts on /blog/."""
        with blog_org_scope(org_a):
            Post.objects.create(
                title="Org A Post",
                author=org_a_admin,
                content="Org A content",
                status="published",
                organization=org_a,
            )
        with blog_org_scope(org_b):
            Post.objects.create(
                title="Org B Post",
                author=org_a_admin,
                content="Org B content",
                status="published",
                organization=org_b,
            )
        client.force_login(org_a_admin)
        _activate_org_in_session(client, org_a)
        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:post_list"))
        assert response.status_code == 200
        assert "Org A Post" in response.content.decode()
        assert "Org B Post" not in response.content.decode()

    def test_authenticated_user_sees_own_org_post_detail(
        self, client, org_a, org_a_admin, blog_org_scope
    ):
        """Logged-in user scoped to Org A sees that org's post on detail view."""
        with blog_org_scope(org_a):
            post = Post.objects.create(
                title="Org A Detail",
                author=org_a_admin,
                content="Detail content",
                status="published",
                organization=org_a,
            )
        client.force_login(org_a_admin)
        _activate_org_in_session(client, org_a)
        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[post.slug])
            )
        assert response.status_code == 200
        assert "Org A Detail" in response.content.decode()

    def test_authenticated_user_cannot_see_other_org_post_detail(
        self, client, org_a, org_a_admin, org_b, blog_org_scope
    ):
        """User scoped to Org A gets 404 for Org B posts on detail view."""
        with blog_org_scope(org_a):
            Post.objects.create(
                title="Org A Detail",
                author=org_a_admin,
                content="Detail content",
                status="published",
                organization=org_a,
            )
        with blog_org_scope(org_b):
            b_post = Post.objects.create(
                title="Org B Detail",
                author=org_a_admin,
                content="Detail content",
                status="published",
                organization=org_b,
            )
        client.force_login(org_a_admin)
        _activate_org_in_session(client, org_a)
        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:post_detail", args=[b_post.slug])
            )
        assert response.status_code == 404

    def test_authenticated_user_sees_org_scoped_category(
        self, client, org_a, org_a_admin, blog_org_scope
    ):
        """User scoped to Org A sees that org's category posts."""
        with blog_org_scope(org_a):
            category = Category.objects.create(name="Org A Cat", organization=org_a)
            Post.objects.create(
                title="Org A Cat Post",
                author=org_a_admin,
                content="Content",
                status="published",
                category=category,
                organization=org_a,
            )
        client.force_login(org_a_admin)
        _activate_org_in_session(client, org_a)
        with blog_org_scope(None):
            response = client.get(
                reverse("quickscale_blog:category_list", args=[category.slug])
            )
        assert response.status_code == 200
        assert "Org A Cat Post" in response.content.decode()

    def test_authenticated_user_sees_org_scoped_tag(
        self, client, org_a, org_a_admin, blog_org_scope
    ):
        """User scoped to Org A sees that org's tag posts."""
        with blog_org_scope(org_a):
            tag = Tag.objects.create(name="Org A Tag", organization=org_a)
            post = Post.objects.create(
                title="Org A Tag Post",
                author=org_a_admin,
                content="Content",
                status="published",
                organization=org_a,
            )
            post.tags.add(tag)
        client.force_login(org_a_admin)
        _activate_org_in_session(client, org_a)
        with blog_org_scope(None):
            response = client.get(reverse("quickscale_blog:tag_list", args=[tag.slug]))
        assert response.status_code == 200
        assert "Org A Tag Post" in response.content.decode()
