"""Contract tests for the vendored icon set and ``{% qs_icon %}``."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from django.template import Context, Template, TemplateSyntaxError

from quickscale_ui.templatetags.qs_ui import vendored_icons

THEME_SOURCE = (
    Path(__file__).resolve().parents[2]
    / "quickscale_core"
    / "src"
    / "quickscale_core"
    / "generator"
    / "templates"
    / "themes"
    / "showcase_react"
    / "src"
)
LUCIDE_IMPORT = re.compile(
    r"import\s+\{([^}]*)\}\s+from\s+['\"]lucide-react['\"]", re.DOTALL
)


def render(source: str, **context: object) -> str:
    """Render one template fragment with the given context."""
    return Template(source).render(Context(context))


def pascal_to_kebab(name: str) -> str:
    """Map a ``lucide-react`` export name to its ``lucide-static`` file stem."""
    kebab = re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()
    return re.sub(r"(?<=[a-z])(\d)$", r"-\1", kebab)


def theme_icon_names() -> set[str]:
    """Return every icon the theme imports from ``lucide-react``."""
    names: set[str] = set()
    for path in THEME_SOURCE.rglob("*.tsx"):
        for match in LUCIDE_IMPORT.finditer(path.read_text(encoding="utf-8")):
            names.update(
                part.strip() for part in match.group(1).split(",") if part.strip()
            )
    return {pascal_to_kebab(name) for name in names}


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


def test_vendored_set_matches_the_theme_icon_imports() -> None:
    assert vendored_icons() == frozenset(theme_icon_names())
