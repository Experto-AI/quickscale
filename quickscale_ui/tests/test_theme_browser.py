"""Browser proof for the kit's dark-mode preference (SA392).

The suite serves the rendered kit fixtures at a real origin so ``localStorage``
and ``prefers-color-scheme`` behave as they do in a project.  It proves the
pre-paint bootstrap applies the stored (or OS) preference, that the CSP allows
exactly the hashed bootstrap script, and that the Alpine toggle flips and
persists the ``dark`` class across a page load.

Run from the repository root after building the scratch assets:

    cd quickscale_ui/spike && npm ci && npm run build
    poetry run pytest quickscale_ui/tests/test_theme_browser.py -m browser -q
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from pathlib import Path

import pytest
from django.template.loader import render_to_string
from playwright.sync_api import Browser, Page, Route, sync_playwright

from quickscale_ui.theme import THEME_STORAGE_KEY, theme_bootstrap_csp_sources

pytestmark = pytest.mark.browser

UI_ROOT = Path(__file__).resolve().parents[1]
ASSETS_CSS = UI_ROOT / "spike" / "dist" / "spike.css"
ASSETS_JS = UI_ROOT / "spike" / "dist" / "kit.js"
PAGE_URL = "http://testserver/theme/"
SEO = {"title": "Theme fixture", "noindex": True}
STORAGE_KEY = THEME_STORAGE_KEY


@dataclass(frozen=True)
class Assets:
    css: Path
    js: Path


@pytest.fixture(scope="module")
def browser() -> Browser:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture(scope="module")
def assets() -> Assets:
    missing = [path for path in (ASSETS_CSS, ASSETS_JS) if not path.is_file()]
    if missing:
        pytest.fail(
            "UI kit browser assets are missing: "
            + ", ".join(str(path) for path in missing)
            + ". Run `cd quickscale_ui/spike && npm ci && npm run build`."
        )
    return Assets(css=ASSETS_CSS, js=ASSETS_JS)


def render_page(template: str) -> str:
    """Render one kit fixture with a complete SEO context object."""
    return render_to_string(template, {"seo": SEO})


def serve(page: Page, html: str, *, policy: str | None = None) -> None:
    """Serve the fixture at a real origin, optionally with a CSP header."""

    def handle(route: Route) -> None:
        headers = {"Content-Security-Policy": policy} if policy else {}
        route.fulfill(
            status=200,
            content_type="text/html",
            body=html,
            headers=headers,
        )

    page.route(PAGE_URL, handle)
    page.goto(PAGE_URL)


def is_dark(page: Page) -> bool:
    """Return whether the document root carries the ``dark`` class."""
    return bool(page.evaluate("document.documentElement.classList.contains('dark')"))


def stored_theme(page: Page) -> str | None:
    """Return the stored theme preference, or ``None`` when absent."""
    return page.evaluate(f"() => window.localStorage.getItem('{STORAGE_KEY}')")


@pytest.mark.parametrize(
    ("stored_value", "color_scheme", "expected_dark"),
    [
        ("dark", "light", True),
        ("light", "dark", False),
        (None, "dark", True),
        (None, "light", False),
        ("unexpected", "dark", True),
    ],
)
def test_bootstrap_applies_the_stored_or_os_preference(
    browser: Browser,
    stored_value: str | None,
    color_scheme: str,
    expected_dark: bool,
) -> None:
    page = browser.new_page(color_scheme=color_scheme)
    try:
        if stored_value is not None:
            page.add_init_script(
                f"window.localStorage.setItem('{STORAGE_KEY}', '{stored_value}')"
            )
        serve(page, render_page("theme_page.html"))

        assert is_dark(page) is expected_dark
        assert page.evaluate("document.documentElement.style.colorScheme") == (
            "dark" if expected_dark else "light"
        )
    finally:
        page.close()


def test_bootstrap_runs_before_body_scripts(browser: Browser) -> None:
    page = browser.new_page(color_scheme="light")
    try:
        page.add_init_script(f"window.localStorage.setItem('{STORAGE_KEY}', 'dark')")
        serve(page, render_page("theme_order.html"))

        assert page.evaluate("window.__themeAtBodyStart") is True
        assert is_dark(page) is True
    finally:
        page.close()


def _wrong_hash() -> str:
    """Return a well-formed CSP hash for a different script."""
    digest = hashlib.sha256(b"a different script").digest()
    return "sha256-" + base64.b64encode(digest).decode("ascii")


@pytest.mark.parametrize("hashed", [True, False])
def test_csp_allows_only_the_exact_bootstrap_script(
    browser: Browser, hashed: bool
) -> None:
    page = browser.new_page(color_scheme="light")
    try:
        page.add_init_script(
            "window.__violations = [];"
            "document.addEventListener('securitypolicyviolation', (event) => {"
            "  window.__violations.push({"
            "    directive: event.violatedDirective,"
            "    blocked: event.blockedURI,"
            "  });"
            "});"
        )
        page.add_init_script(f"window.localStorage.setItem('{STORAGE_KEY}', 'dark')")
        source = theme_bootstrap_csp_sources()[0] if hashed else f"'{_wrong_hash()}'"
        serve(
            page,
            render_page("theme_page.html"),
            policy=f"script-src 'self' {source}",
        )

        violations = page.evaluate("() => window.__violations")
        blocked = [
            violation
            for violation in violations
            if violation["directive"].startswith("script-src")
        ]
        assert is_dark(page) is hashed
        if hashed:
            assert violations == [], violations
        else:
            assert blocked, violations
    finally:
        page.close()


def test_toggle_flips_and_persists_the_preference(
    browser: Browser, assets: Assets
) -> None:
    context = browser.new_context(color_scheme="light")
    page = context.new_page()
    try:
        serve(page, render_page("theme_page.html"))
        page.add_style_tag(path=str(assets.css))
        page.add_script_tag(path=str(assets.js))
        page.wait_for_function(
            "() => Boolean(document.querySelector("
            "'[data-qs-theme-toggle]')?._x_dataStack)"
        )
        toggle = page.locator("[data-qs-theme-toggle]")
        sun = page.locator('[data-qs-theme-toggle] [x-ref="sun"]')
        moon = page.locator('[data-qs-theme-toggle] [x-ref="moon"]')

        assert is_dark(page) is False
        assert toggle.get_attribute("aria-pressed") == "false"
        assert sun.is_visible() is False
        assert moon.is_visible() is True

        toggle.click()
        assert is_dark(page) is True
        assert stored_theme(page) == "dark"
        assert toggle.get_attribute("aria-pressed") == "true"
        assert sun.is_visible() is True
        assert moon.is_visible() is False

        toggle.click()
        assert is_dark(page) is False
        assert stored_theme(page) == "light"
        assert toggle.get_attribute("aria-pressed") == "false"
        assert sun.is_visible() is False
        assert moon.is_visible() is True

        toggle.click()
        assert stored_theme(page) == "dark"
        page.reload()
        assert is_dark(page) is True
        assert stored_theme(page) == "dark"
    finally:
        context.close()
