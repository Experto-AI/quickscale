"""Tests for the CRM page template contract.

These pin the shared-shell and kit contract: the CRM base template must extend
the project's ``base.html`` rather than emitting its own ``<html>`` document,
its pages inherit the project shell instead of duplicating it, and the module
ships no stylesheet of its own.
"""

from pathlib import Path

import quickscale_modules_crm

MODULE_PATH = Path(quickscale_modules_crm.__file__).parent
TEMPLATE_ROOT = MODULE_PATH / "templates" / "quickscale_crm"
BASE_TEMPLATE = TEMPLATE_ROOT / "base.html"
STYLESHEET = MODULE_PATH / "static" / "quickscale_crm" / "css" / "crm.css"


class TestBaseTemplateInheritance:
    """The CRM base template composes with the project shell and the kit."""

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
            assert tag not in content, f"{tag} must come from base.html, not crm"

    def test_base_renders_through_the_kit(self):
        """The module base uses the kit tags instead of module CSS."""
        content = BASE_TEMPLATE.read_text()
        assert "{% load qs_ui %}" in content
        assert "{% qs_button" in content

    def test_base_ships_no_module_stylesheet(self):
        """The migrated base loads no module stylesheet and no inline styles."""
        content = BASE_TEMPLATE.read_text()
        assert "quickscale_crm/css/crm.css" not in content
        assert "{% load static %}" not in content
        assert "{% block extra_css %}" not in content
        assert "<style" not in content.lower()

    def test_base_exposes_child_content_block(self):
        """Children fill crm_content, since content is used by the base itself."""
        content = BASE_TEMPLATE.read_text()
        assert "{% block crm_content %}" in content

    def test_base_wraps_child_block_in_layout_container(self):
        """Kit pages use a Tailwind layout container instead of a CSS scope."""
        content = BASE_TEMPLATE.read_text()
        assert '<div class="mx-auto w-full max-w-6xl space-y-6">' in content

    def test_base_includes_orgs_debug_banner(self):
        """The VIEW-AS banner survives the move to the shared shell."""
        content = BASE_TEMPLATE.read_text()
        assert "quickscale_orgs/_debug_banner.html" in content


class TestChildTemplates:
    """Child templates target the module content block and the kit."""

    def test_children_use_module_content_block(self):
        for name in ["dashboard.html"]:
            content = (TEMPLATE_ROOT / name).read_text()
            assert "{% block crm_content %}" in content, name
            assert "{% block content %}" not in content, name

    def test_dashboard_renders_through_the_kit(self):
        content = (TEMPLATE_ROOT / "dashboard.html").read_text()
        assert "{% load qs_ui %}" in content
        assert "{% qs_card" in content
        assert "{% qs_table" in content
        # Tailwind Preflight drops list markers; the migrated API list restores
        # them with the utility instead of a module stylesheet rule.
        assert "list-disc" in content
        assert "quickscale_crm/css/crm.css" not in content


def test_module_ships_no_stylesheet():
    """The CRM migration leaves no module-owned stylesheet behind."""
    assert not STYLESHEET.exists(), f"{STYLESHEET} must not ship"
