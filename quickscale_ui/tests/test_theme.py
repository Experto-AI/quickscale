"""Contract tests for the kit's dark-mode preference and toggle (SA392)."""

from __future__ import annotations

import base64
import hashlib
import re

import pytest
from django.template import Context, Template, TemplateSyntaxError

from quickscale_ui.theme import (
    THEME_BOOTSTRAP_SCRIPT,
    THEME_STORAGE_KEY,
    theme_bootstrap_csp_sources,
    theme_bootstrap_hash,
)

#: Pinned so a changed bootstrap script fails until its hash and the project's
#: CSP policy move with it.
EXPECTED_BOOTSTRAP_HASH = "sha256-b5c8La061YJUMY5VggDD33axZNPhK6jQaZR0Ljj1B2o="


def render(source: str, **context: object) -> str:
    """Render one template fragment with the given context."""
    return Template(source).render(Context(context))


def test_bootstrap_hash_is_pinned_and_matches_the_script() -> None:
    digest = hashlib.sha256(THEME_BOOTSTRAP_SCRIPT.encode("utf-8")).digest()
    encoded = base64.b64encode(digest).decode("ascii")

    assert theme_bootstrap_hash() == EXPECTED_BOOTSTRAP_HASH
    assert theme_bootstrap_hash() == f"sha256-{encoded}"


def test_csp_source_expression_quotes_the_hash() -> None:
    assert theme_bootstrap_csp_sources() == (f"'{EXPECTED_BOOTSTRAP_HASH}'",)


def test_head_emits_the_hashed_bootstrap_script() -> None:
    html = render(
        "{% load qs_ui %}{% qs_head %}",
        seo={"title": "Theme", "noindex": True},
    )
    match = re.search(r"<script>(?P<script>.*?)</script>", html, re.DOTALL)
    assert match is not None
    emitted = match.group("script")
    digest = hashlib.sha256(emitted.encode("utf-8")).digest()

    assert emitted == THEME_BOOTSTRAP_SCRIPT
    assert (
        "sha256-" + base64.b64encode(digest).decode("ascii") == EXPECTED_BOOTSTRAP_HASH
    )


def test_bootstrap_script_guards_storage_and_follows_the_os() -> None:
    assert f'"{THEME_STORAGE_KEY}"' in THEME_BOOTSTRAP_SCRIPT
    assert "localStorage.getItem" in THEME_BOOTSTRAP_SCRIPT
    assert "prefers-color-scheme: dark" in THEME_BOOTSTRAP_SCRIPT
    assert 'classList.toggle("dark"' in THEME_BOOTSTRAP_SCRIPT


def test_theme_toggle_renders_the_alpine_button() -> None:
    html = render("{% load qs_ui %}{% qs_theme_toggle %}")

    assert 'type="button"' in html
    assert 'class="qs-btn qs-btn-ghost qs-btn-icon"' in html
    assert "data-qs-theme-toggle" in html
    assert 'x-data="qsThemeToggle"' in html
    assert '@click="toggle"' in html
    assert 'aria-pressed="false"' in html
    assert 'aria-label="Toggle dark mode"' in html
    assert html.count("<svg") == 2
    assert 'x-ref="sun"' in html
    assert 'x-ref="moon"' in html


def test_theme_toggle_accepts_a_label_and_extra_attributes() -> None:
    html = render(
        '{% load qs_ui %}{% qs_theme_toggle label="Tema" attrs="x-id=toggle" %}'
    )

    assert 'aria-label="Tema"' in html
    assert 'x-id="toggle"' in html


def test_theme_toggle_requires_a_label() -> None:
    with pytest.raises(TemplateSyntaxError, match="label is required"):
        render('{% load qs_ui %}{% qs_theme_toggle label="" %}')


def test_theme_toggle_refuses_attributes_outside_the_pass_through_contract() -> None:
    with pytest.raises(TemplateSyntaxError, match="unsupported attribute"):
        render('{% load qs_ui %}{% qs_theme_toggle attrs="onclick=alert(1)" %}')
