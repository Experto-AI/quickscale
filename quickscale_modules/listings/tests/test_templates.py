"""Tests for the listings template contract.

The listings pages extend the project shell through the module base and render
through the ``qs_ui`` kit partials.  The module ships no stylesheet: the kit
classes and Tailwind layout utilities carry the page.
"""

from pathlib import Path

import quickscale_modules_listings

MODULE_PATH = Path(quickscale_modules_listings.__file__).parent
BASE_TEMPLATE = MODULE_PATH / "templates" / "quickscale_listings" / "base.html"
CHILD_DIR = MODULE_PATH / "templates" / "quickscale_listings"


class TestBaseTemplateInheritance:
    """The listings base template composes with the project shell."""

    def test_base_template_exists(self):
        assert BASE_TEMPLATE.exists(), f"Template not found at {BASE_TEMPLATE}"

    def test_base_extends_project_base(self):
        """Base template extends base.html instead of being a standalone document."""
        content = BASE_TEMPLATE.read_text()
        assert '{% extends "base.html" %}' in content

    def test_base_is_not_a_standalone_document(self):
        """No duplicated page shell: the project base owns <html>, <body>, footer."""
        content = BASE_TEMPLATE.read_text().lower()
        for tag in ("<!doctype", "<html", "<head>", "<body>", "<footer"):
            assert tag not in content, f"{tag} must come from base.html, not listings"

    def test_base_ships_no_module_stylesheet(self):
        """The kit classes and Tailwind utilities replace listings.css."""
        content = BASE_TEMPLATE.read_text()
        assert "{% load static %}" not in content
        assert "{% block extra_css %}" not in content
        assert "listings.css" not in content

    def test_base_has_no_inline_style_block(self):
        """Styling lives in the kit, not inlined in the template."""
        content = BASE_TEMPLATE.read_text().lower()
        assert "<style" not in content

    def test_base_exposes_child_content_block(self):
        """Children fill listings_content, since content is used by the base itself."""
        content = BASE_TEMPLATE.read_text()
        assert "{% block listings_content %}" in content

    def test_base_wraps_child_block_in_a_tailwind_layout(self):
        """The kit base replaces the module content wrapper with layout utilities."""
        content = BASE_TEMPLATE.read_text()
        assert 'class="mx-auto w-full max-w-5xl space-y-6"' in content


class TestChildTemplates:
    """Child templates target the module content block and the kit."""

    def test_children_use_module_content_block(self):
        for name in ["listing_list.html", "listing_detail.html"]:
            content = (CHILD_DIR / name).read_text()
            assert "{% block listings_content %}" in content, name
            assert "{% block content %}" not in content, name

    def test_children_load_the_kit_library(self):
        for name in ["listing_list.html", "listing_detail.html"]:
            content = (CHILD_DIR / name).read_text()
            assert "{% load qs_ui %}" in content, name

    def test_list_renders_kit_cards_filters_and_pagination(self):
        content = (CHILD_DIR / "listing_list.html").read_text()
        for tag in (
            "{% qs_card %}",
            "{% qs_input",
            "{% qs_select",
            "{% qs_empty %}",
            "{% qs_pagination %}",
        ):
            assert tag in content, tag

    def test_list_filter_form_is_a_get_form_enhanced_with_htmx(self):
        """The form keeps its plain GET fallback and adds htmx swapping."""
        content = (CHILD_DIR / "listing_list.html").read_text()
        assert '<form method="get"' in content
        assert 'hx-get="{{ request.path }}"' in content
        assert 'hx-target="#listing-results"' in content
        assert 'hx-swap="innerHTML"' in content
        assert 'hx-push-url="true"' in content
        assert "hx-post" not in content

    def test_list_results_are_a_same_page_partial(self):
        """The swapped results live in a partial served from the page URL."""
        content = (CHILD_DIR / "listing_list.html").read_text()
        assert 'id="listing-results"' in content
        assert "{% partialdef results inline %}" in content
        assert "{% endpartialdef %}" in content

    def test_detail_renders_kit_cards(self):
        content = (CHILD_DIR / "listing_detail.html").read_text()
        assert "{% qs_card %}" in content
        assert "{% qs_card_content %}" in content

    def test_featured_images_use_the_public_media_url_service(self):
        """Shipped image URLs resolve through storage's public media service."""
        for name in ["listing_list.html", "listing_detail.html"]:
            content = (CHILD_DIR / name).read_text()
            assert "listing.get_featured_image_url" in content, name
            assert "listing.featured_image.url" not in content, name

    def test_detail_renders_the_featured_image_through_the_kit_dialog(self):
        """The featured image opens in the kit's native-<dialog> lightbox."""
        content = (CHILD_DIR / "listing_detail.html").read_text()
        assert "{% load i18n %}" in content
        start = content.index("{% if listing.featured_image %}")
        featured_image_block = content[start : content.index("{% endif %}", start)]
        for tag in (
            '{% translate "View featured image" as',
            "{% qs_dialog trigger=",
            "{% qs_dialog_body %}",
            "{% endqs_dialog_body %}",
            "{% endqs_dialog %}",
        ):
            assert tag in featured_image_block, tag
        # The title is a template variable, not a quoted literal, and the
        # module composes the kit tag instead of writing <dialog> itself.
        assert "title=listing.title" in featured_image_block
        assert 'title="{{' not in featured_image_block
        assert "<dialog" not in content
