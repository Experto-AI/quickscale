"""Tests for the blog template contract.

The blog pages extend the project shell through the module base and render
through the ``qs_ui`` kit partials.  The module ships no page or component
stylesheet: the kit classes and Tailwind layout utilities carry the page, and
a content-only prose stylesheet carries rendered Markdown.
"""

from pathlib import Path

import quickscale_modules_blog

MODULE_PATH = Path(quickscale_modules_blog.__file__).parent
MODULE_ROOT = MODULE_PATH.parents[1]
BASE_TEMPLATE = MODULE_PATH / "templates" / "quickscale_blog" / "base.html"
CHILD_DIR = MODULE_PATH / "templates" / "quickscale_blog"
STATIC_DIR = MODULE_PATH / "static" / "quickscale_blog"


class TestBaseTemplateInheritance:
    """The blog base template composes with the project shell."""

    def test_base_template_exists(self):
        assert BASE_TEMPLATE.exists(), f"Template not found at {BASE_TEMPLATE}"

    def test_base_extends_project_base(self):
        """Base template extends base.html instead of being a standalone document."""
        content = BASE_TEMPLATE.read_text()
        assert '{% extends "base.html" %}' in content

    def test_base_is_not_a_standalone_document(self):
        """No duplicated page shell: the project base owns <html>, <body>, footer."""
        content = BASE_TEMPLATE.read_text().lower()
        for tag in ("<!doctype", "<html", "<head>", "<body", "<footer"):
            assert tag not in content, f"{tag} must come from base.html, not blog"

    def test_base_ships_only_the_prose_stylesheet(self):
        """Rendered Markdown keeps a content-only stylesheet; page styling is the kit's."""
        content = BASE_TEMPLATE.read_text()
        assert "{% load static %}" in content
        assert "{% block extra_css %}" in content
        assert "{{ block.super }}" in content
        assert "quickscale_blog/css/prose.css" in content
        assert "blog.css" not in content

    def test_base_has_no_inline_style_block(self):
        """Styling lives in the kit, not inlined in the template."""
        content = BASE_TEMPLATE.read_text().lower()
        assert "<style" not in content

    def test_base_exposes_child_content_block(self):
        """Children fill blog_content, since content is used by the base itself."""
        content = BASE_TEMPLATE.read_text()
        assert "{% block blog_content %}" in content

    def test_base_wraps_child_block_in_a_tailwind_layout(self):
        """The kit base replaces the module content wrapper with layout utilities."""
        content = BASE_TEMPLATE.read_text()
        assert 'class="mx-auto w-full max-w-5xl space-y-6"' in content


class TestChildTemplates:
    """Child templates target the module content block and the kit."""

    def test_children_use_module_content_block(self):
        for name in [
            "post_list.html",
            "post_detail.html",
            "category_list.html",
            "tag_list.html",
        ]:
            content = (CHILD_DIR / name).read_text()
            assert "{% block blog_content %}" in content, name
            assert "{% block content %}" not in content, name

    def test_children_load_the_kit_library(self):
        for name in [
            "post_list.html",
            "post_detail.html",
            "category_list.html",
            "tag_list.html",
        ]:
            content = (CHILD_DIR / name).read_text()
            load_lines = [line for line in content.splitlines() if "{% load " in line]
            assert any("qs_ui" in line for line in load_lines), name

    def test_list_pages_include_the_shared_post_card_and_pagination(self):
        for name in ["post_list.html", "category_list.html", "tag_list.html"]:
            content = (CHILD_DIR / name).read_text()
            assert '{% include "quickscale_blog/_post_card.html" %}' in content, name
            assert '{% include "quickscale_blog/_pagination.html" %}' in content, name

    def test_list_pages_render_the_empty_state(self):
        for name in ["post_list.html", "category_list.html", "tag_list.html"]:
            content = (CHILD_DIR / name).read_text()
            assert "{% qs_empty %}" in content, name
            assert "{% qs_empty_title %}" in content, name

    def test_list_pages_render_a_content_region_without_an_htmx_partial(self):
        """Each list page is a complete page; no same-page fragment is defined."""
        for name in ["post_list.html", "category_list.html", "tag_list.html"]:
            content = (CHILD_DIR / name).read_text()
            assert 'id="blog-root"' in content, name
            assert 'id="blog-results"' in content, name
            assert "hx-target" not in content, name
            assert "hx-swap" not in content, name
            assert "partialdef" not in content, name

    def test_detail_renders_the_post_through_kit_cards(self):
        content = (CHILD_DIR / "post_detail.html").read_text()
        assert "{% qs_card %}" in content
        assert "{% qs_card_content %}" in content
        assert "{% qs_badge" in content

    def test_detail_wraps_rendered_markdown_in_the_prose_scope(self):
        """The content-only prose stylesheet scopes its rules to this wrapper."""
        content = (CHILD_DIR / "post_detail.html").read_text()
        assert 'class="blog-prose"' in content

    def test_module_ships_only_the_content_only_prose_stylesheet(self):
        css = sorted(STATIC_DIR.rglob("*.css")) if STATIC_DIR.is_dir() else []
        assert [path.name for path in css] == ["prose.css"], css

        content = (STATIC_DIR / "css" / "prose.css").read_text()
        assert ".blog-prose" in content
        assert ":is(h1, h2, h3, h4, h5, h6)" in content
        assert ".blog-prose h5" in content
        assert ".blog-prose h6" in content
        assert ".blog-prose ul" in content
        assert "list-style: disc" in content
        assert "list-style: decimal" in content
        for component_class in (".qs-", "blog-content", "blog-nav"):
            assert component_class not in content


class TestSharedPartials:
    """The module's leaf partials render through the kit."""

    def test_post_card_renders_kit_cards_and_badges(self):
        content = (CHILD_DIR / "_post_card.html").read_text()
        assert "{% load qs_ui %}" in content
        assert "{% qs_card %}" in content
        assert "{% qs_badge" in content

    def test_pagination_renders_the_kit_pagination(self):
        content = (CHILD_DIR / "_pagination.html").read_text()
        assert "{% load qs_ui %}" in content
        assert "{% qs_pagination %}" in content
        assert "{% querystring page=1" in content

    def test_pagination_links_are_plain_anchors(self):
        """Pagination links carry only their hrefs; navigation stays native."""
        content = (CHILD_DIR / "_pagination.html").read_text()
        for query in (
            "first_page_query",
            "previous_page_query",
            "next_page_query",
            "last_page_query",
        ):
            assert f"{{% qs_pagination_link href={query}" in content, query
        assert "hx-get" not in content
        assert "hx-push-url" not in content
        assert "{% qs_pagination_link disabled=True %}Next" in content

    def test_tag_links_are_plain_anchors_with_an_unlinked_fallback(self):
        """Card tag links stay native and render a label when unroutable."""
        content = (CHILD_DIR / "_post_card.html").read_text()
        assert "{% url 'quickscale_blog:tag_list' tag.slug as tag_url %}" in content
        assert 'href="{{ tag_url }}"' in content
        assert "{% else %}{{ tag.name }}{% endif %}" in content
        assert "hx-get" not in content
        assert "hx-push-url" not in content

    def test_category_link_has_an_unlinked_fallback(self):
        """The card category link renders a label when its slug cannot reverse."""
        content = (CHILD_DIR / "_post_card.html").read_text()
        assert (
            "{% url 'quickscale_blog:category_list' post.category.slug as category_url %}"
            in content
        )
        assert 'href="{{ category_url }}"' in content
        assert "{% else %}{{ post.category.name }}{% endif %}" in content


class TestIslandConvention:
    """The post detail ships one declared island that no other page loads."""

    def test_manifest_declares_the_reading_progress_island(self):
        manifest_path = MODULE_ROOT / "module.yml"
        manifest = manifest_path.read_text()
        assert "islands:" in manifest
        assert "tag: qs-blog-reading-progress" in manifest
        assert "entry: islands/reading_progress.tsx" in manifest
        assert (MODULE_ROOT / "islands" / "reading_progress.tsx").is_file()

    def test_post_detail_renders_and_loads_its_island(self):
        content = (CHILD_DIR / "post_detail.html").read_text()
        assert "{% load django_vite qs_ui %}" in content
        assert '{% qs_island tag="qs-blog-reading-progress" %}' in content
        # The Vite dev server transforms the TSX entry; the React plugin's
        # refresh preamble must run first or the island module throws.
        assert "{% vite_react_refresh %}" in content
        assert (
            '{% vite_asset "src/islands/quickscale/qs-blog-reading-progress.ts" %}'
            in content
        )

    def test_other_pages_request_no_island_bundle(self):
        for name in ["post_list.html", "category_list.html", "tag_list.html"]:
            content = (CHILD_DIR / name).read_text()
            assert "vite_asset" not in content, name
            assert "qs_island" not in content, name

    def test_island_mounts_through_the_kit_react_components(self):
        content = (MODULE_ROOT / "islands" / "reading_progress.tsx").read_text()
        assert "defineIsland('qs-blog-reading-progress'" in content
        assert "from '@/islands/_defineIsland'" in content
        assert "from '@/components/kit'" in content
        assert "qs-" not in content.replace("qs-blog-reading-progress", "")
