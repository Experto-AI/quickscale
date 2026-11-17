"""Contract tests for the kit-owned page-shell fragments (SA415)."""

from __future__ import annotations

from django.template import Context, Template

from quickscale_ui.settings import KIT_APPS, KIT_MIDDLEWARE, kit_csp_script_sources
from quickscale_ui.theme import (
    THEME_BOOTSTRAP_SCRIPT,
    theme_bootstrap_csp_sources,
)


def render(source: str, **context: object) -> str:
    """Render one template fragment with the given context."""
    return Template(source).render(Context(context))


def test_shell_head_emits_the_bootstrap_without_an_seo_head() -> None:
    """A page without an SEO head receives the fixed pre-paint bootstrap."""
    html = render("{% load qs_ui %}{% qs_shell_head %}")

    assert html.count(THEME_BOOTSTRAP_SCRIPT) == 1
    assert "quickscale_ui/js/qs-errors.js" in html


def test_shell_head_defers_to_qs_head_on_seo_pages() -> None:
    """An SEO page gets the same bootstrap from qs_head, never twice."""
    html = render("{% load qs_ui %}{% qs_shell_head %}", seo={"title": "A post"})

    assert THEME_BOOTSTRAP_SCRIPT not in html
    assert "quickscale_ui/js/qs-errors.js" in html


def test_shell_head_treats_an_empty_seo_mapping_as_no_seo() -> None:
    """The theme's ``{% if seo %}`` branch and the tag agree on emptiness."""
    html = render("{% load qs_ui %}{% qs_shell_head %}", seo={})

    assert html.count(THEME_BOOTSTRAP_SCRIPT) == 1


def test_shell_scripts_emit_the_kit_modules_in_order() -> None:
    """The kit's four module tags keep the order the widgets require."""
    html = render("{% load qs_ui %}{% qs_shell_scripts %}")

    positions = [
        html.index(name)
        for name in ("qs-htmx.js", "qs-ui.js", "qs-boot.js", "qs-csrf.js")
    ]
    assert positions == sorted(positions)
    assert html.count("<script") == 4


def test_shell_scripts_use_the_static_url() -> None:
    """The shell resolves every kit script through Django's static storage."""
    html = render("{% load qs_ui %}{% qs_shell_scripts %}")

    assert 'src="/static/quickscale_ui/js/qs-htmx.js"' in html
    assert 'src="/static/quickscale_ui/js/qs-csrf.js"' in html


def test_kit_settings_export_the_shell_wiring() -> None:
    """The generated settings import these stable names, not copied internals."""
    assert KIT_APPS == ("quickscale_ui", "django_htmx", "django_vite")
    assert KIT_MIDDLEWARE == (
        "django_htmx.middleware.HtmxMiddleware",
        "quickscale_ui.middleware.QuickScaleHtmxMiddleware",
    )
    assert kit_csp_script_sources() == theme_bootstrap_csp_sources()
