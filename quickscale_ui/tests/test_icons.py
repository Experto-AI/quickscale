"""Contract tests for the vendored icon set and ``{% qs_icon %}``."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from django.template import Context, Template, TemplateSyntaxError

from quickscale_ui.templatetags.qs_ui import vendored_icons

THEME_TEMPLATE_SOURCE = (
    Path(__file__).resolve().parents[2]
    / "quickscale_core"
    / "src"
    / "quickscale_core"
    / "generator"
    / "templates"
    / "themes"
    / "showcase_react"
    / "templates"
)
ICON_CALL = re.compile(r"""\{%\s*qs_icon\s+["']([a-z0-9-]+)["']""")


def render(source: str, **context: object) -> str:
    """Render one template fragment with the given context."""
    return Template(source).render(Context(context))


def theme_template_icon_names() -> set[str]:
    """Return every icon the starter theme's Django templates request."""
    names: set[str] = set()
    for path in THEME_TEMPLATE_SOURCE.rglob("*.html*"):
        names.update(ICON_CALL.findall(path.read_text(encoding="utf-8")))
    return names


def test_icon_inlines_the_vendored_svg() -> None:
    html = render('{% load qs_ui %}{% qs_icon "check" %}')
    assert html.startswith('<svg class="qs-icon"')
    assert 'viewBox="0 0 24 24"' in html
    assert 'stroke="currentColor"' in html
    assert 'width="24"' in html
    assert 'height="24"' in html
    assert '<path d="M20 6 9 17l-5-5" />' in html
    assert 'aria-hidden="true"' in html
    assert 'focusable="false"' in html


def test_icon_size_and_label_override_the_defaults() -> None:
    html = render('{% load qs_ui %}{% qs_icon "user" size=16 label="Account" %}')
    assert 'width="16"' in html
    assert 'height="16"' in html
    assert 'role="img"' in html
    assert 'aria-label="Account"' in html
    assert "aria-hidden" not in html


def test_unknown_icon_raises() -> None:
    with pytest.raises(TemplateSyntaxError, match="unknown icon"):
        render('{% load qs_ui %}{% qs_icon "not-a-lucide-icon" %}')


def test_icon_name_cannot_escape_the_icon_directory() -> None:
    with pytest.raises(TemplateSyntaxError, match="unknown icon"):
        render('{% load qs_ui %}{% qs_icon "../settings" %}')


def test_icon_refuses_a_non_positive_size_or_stroke_width() -> None:
    with pytest.raises(TemplateSyntaxError, match="must be positive"):
        render('{% load qs_ui %}{% qs_icon "check" size=0 %}')
    with pytest.raises(TemplateSyntaxError, match="must not be negative"):
        render('{% load qs_ui %}{% qs_icon "check" stroke_width=-1 %}')


def test_vendored_set_covers_every_theme_template_icon() -> None:
    """Every icon the starter theme renders is vendored in the kit."""
    missing = theme_template_icon_names() - vendored_icons()
    assert not missing, f"theme templates request unvendored icons: {sorted(missing)}"
