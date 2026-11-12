"""Playwright regression snapshots for every QuickScale UI kit partial.

The snapshots compare the rendered DOM structure, the kit's state attributes
(``data-state``, ``aria-*``, component classes) and the computed style of every
``qs-*`` element in light and dark mode with checked-in references under
``snapshots/``.  A changed class, attribute, widget state or component-style
rule fails the suite, so the component classes stay the source of truth.

The keyboard-flow checks for dialog, dropdown and tabs live in
``test_browser_accessibility.py``; the axe checks below cover this fixture's
full page and its open widgets.

Build the scratch assets before running:

    cd quickscale_ui/spike && npm ci && npm run build

Run the suite from the repository root:

    poetry run pytest quickscale_ui/tests -m browser -q

Rewrite the references after a reviewed change:

    poetry run pytest quickscale_ui/tests -m browser -q --update-kit-snapshots
"""

from __future__ import annotations

import difflib
import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from django import forms
from django.template.loader import render_to_string
from playwright.sync_api import Browser, Page, expect, sync_playwright

from quickscale_ui.templatetags.qs_ui import (
    ALERT_VARIANTS,
    BADGE_VARIANTS,
    BUTTON_SIZES,
    BUTTON_VARIANTS,
)

pytestmark = pytest.mark.browser

UI_ROOT = Path(__file__).resolve().parents[1]
SPIKE_ROOT = UI_ROOT / "spike"
ASSETS_CSS = SPIKE_ROOT / "dist" / "spike.css"
ASSETS_JS = SPIKE_ROOT / "dist" / "kit.js"
AXE_JS = SPIKE_ROOT / "node_modules" / "axe-core" / "axe.min.js"
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
SNAPSHOT_DIR = Path(__file__).resolve().parent / "snapshots"

STATIC_SNAPSHOTS = (
    "header",
    "card",
    "buttons",
    "badges",
    "alerts",
    "form-fields",
    "pagination",
    "messages",
    "table",
    "empty",
    "loading",
    "breadcrumb",
    "footer",
    "main",
    "avatars",
    "theme-toggle",
)

SNAPSHOT_NAMES = frozenset(
    {
        "head",
        *STATIC_SNAPSHOTS,
        "dialog-closed",
        "dialog-open",
        "dropdown-closed",
        "dropdown-open",
        "dropdown-highlighted",
        "tabs-profile",
        "tabs-billing",
        "tabs-security",
        "toast-open",
        "toast-dismissed",
    }
)

COMPUTED_STYLE_PROPERTIES = (
    "display",
    "visibility",
    "position",
    "top",
    "right",
    "bottom",
    "left",
    "z-index",
    "overflow-x",
    "overflow-y",
    "flex-direction",
    "flex-wrap",
    "align-items",
    "justify-content",
    "gap",
    "row-gap",
    "column-gap",
    "color",
    "background-color",
    "border-top-color",
    "border-right-color",
    "border-bottom-color",
    "border-left-color",
    "border-top-style",
    "border-top-width",
    "border-top-left-radius",
    "border-top-right-radius",
    "border-bottom-right-radius",
    "border-bottom-left-radius",
    "font-size",
    "font-weight",
    "opacity",
    "box-shadow",
    "padding-top",
    "padding-right",
    "padding-bottom",
    "padding-left",
    "margin-top",
    "margin-right",
    "margin-bottom",
    "margin-left",
    "text-decoration-line",
    "outline-color",
    "outline-style",
    "outline-width",
)

COMPUTED_STYLE_JS = r"""
(element, properties) => {
  const rows = [];
  const nodes = [element, ...element.querySelectorAll("*")];
  nodes.forEach((node, index) => {
    if (node.nodeType !== 1) {
      return;
    }
    const classes = (node.getAttribute("class") || "")
      .split(/\s+/)
      .filter(Boolean)
      .sort();
    if (!classes.some((name) => name.startsWith("qs-"))) {
      return;
    }
    const style = getComputedStyle(node);
    const values = properties.map(
      (property) => `${property}=${style.getPropertyValue(property)}`
    );
    rows.push(
      `${index} ${node.tagName.toLowerCase()}.${classes.join(".")}: ${values.join("; ")}`
    );
  });
  return rows.join("\n");
}
"""

SERIALIZE_JS = r"""
(element) => {
  const VOID_TAGS = new Set([
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
  ]);
  const escapeText = (value) =>
    value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  const escapeAttribute = (value) =>
    escapeText(value).replaceAll('"', "&quot;");
  const attributeText = (element) =>
    Array.from(element.attributes)
      .filter((attribute) => attribute.name !== "data-snapshot")
      .map((attribute) => {
        let value = attribute.value;
        if (attribute.name === "class") {
          value = value.split(/\s+/).filter(Boolean).sort().join(" ");
        }
        return [attribute.name, value];
      })
      .sort((left, right) => (left[0] < right[0] ? -1 : left[0] > right[0] ? 1 : 0))
      .map(([name, value]) => ` ${name}="${escapeAttribute(value)}"`)
      .join("");
  const serialize = (node, depth) => {
    const padding = "  ".repeat(depth);
    if (node.nodeType === 3) {
      const text = node.textContent.replace(/\s+/g, " ").trim();
      return text ? `${padding}${escapeText(text)}` : "";
    }
    if (node.nodeType !== 1) {
      return "";
    }
    const tag = node.tagName.toLowerCase();
    const opening = `${padding}<${tag}${attributeText(node)}>`;
    if (VOID_TAGS.has(tag)) {
      return opening;
    }
    const children = Array.from(node.childNodes)
      .map((child) => serialize(child, depth + 1))
      .filter(Boolean);
    return children.length
      ? `${opening}\n${children.join("\n")}\n${padding}</${tag}>`
      : `${opening}</${tag}>`;
  };
  return Array.from(element.childNodes)
    .map((child) => serialize(child, 0))
    .filter(Boolean)
    .join("\n");
}
"""


@dataclass(frozen=True)
class Assets:
    css: Path
    js: Path


@dataclass(frozen=True)
class SnapshotMessage:
    tags: str
    text: str

    def __str__(self) -> str:
        return self.text


class SnapshotForm(forms.Form):
    """One field per control kind the form renderer styles."""

    name = forms.CharField(help_text="Your full name.")
    email = forms.EmailField()
    bio = forms.CharField(widget=forms.Textarea, required=False)
    plan = forms.ChoiceField(choices=[("free", "Free"), ("pro", "Pro")])
    terms = forms.BooleanField(label="I agree")
    frequency = forms.ChoiceField(
        choices=[("daily", "Daily"), ("weekly", "Weekly")],
        widget=forms.RadioSelect,
    )


def snapshot_context() -> dict[str, object]:
    """Return the fixture context; a fresh bound form keeps error state stable."""
    return {
        "button_variants": BUTTON_VARIANTS,
        "button_sizes": BUTTON_SIZES,
        "badge_variants": BADGE_VARIANTS,
        "alert_variants": ALERT_VARIANTS,
        "form": SnapshotForm(data={}),
        "seo": {
            "title": "QuickScale UI kit snapshot fixture",
            "description": "Kit regression fixture.",
            "canonical": "https://example.com/snapshots",
            "image": "https://example.com/snapshots.png",
            "json_ld": {
                "@context": "https://schema.org",
                "@type": "WebPage",
                "name": "QuickScale UI kit snapshots",
            },
            "og_type": "website",
        },
        "messages": (
            SnapshotMessage("success", "Saved."),
            SnapshotMessage("error", "Something failed."),
            SnapshotMessage("warning", "Check this."),
            SnapshotMessage("info", "For your information."),
            SnapshotMessage("debug", "Debug detail."),
            SnapshotMessage("custom", "Default detail."),
        ),
    }


@pytest.fixture(scope="module")
def assets() -> Assets:
    missing = [path for path in (ASSETS_CSS, ASSETS_JS, AXE_JS) if not path.is_file()]
    if missing:
        pytest.fail(
            "UI kit browser assets are missing: "
            + ", ".join(str(path) for path in missing)
            + ". Run `cd quickscale_ui/spike && npm ci && npm run build`."
        )
    return Assets(css=ASSETS_CSS, js=ASSETS_JS)


@pytest.fixture(scope="module")
def browser() -> Browser:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture(scope="session")
def update_snapshots(pytestconfig) -> bool:
    return bool(pytestconfig.getoption("update_kit_snapshots"))


def load_head_page(browser: Browser) -> Page:
    """Render the fixture head without the test harness's injected assets."""
    page = browser.new_page()
    page.set_content(render_to_string("kit_snapshots.html", snapshot_context()))
    return page


def load_page(browser: Browser, assets: Assets) -> Page:
    """Render the snapshot fixture with the built kit assets."""
    page = browser.new_page()
    page.set_content(render_to_string("kit_snapshots.html", snapshot_context()))
    page.add_style_tag(path=str(assets.css))
    page.add_style_tag(
        content="*, *::before, *::after { transition: none !important; }"
    )
    page.add_script_tag(path=str(assets.js))
    page.wait_for_function(
        "() => ['[data-qs-dialog]', '[data-qs-dropdown]', '[data-qs-tabs]']"
        ".every((selector) => document.querySelector(selector)?._x_dataStack)"
    )
    page.wait_for_function(
        '() => document.querySelector(\'[data-snapshot="avatars"] '
        '.qs-avatar[data-state="fallback"]\')'
    )
    return page


def axe_violations(page: Page) -> list[dict[str, object]]:
    if not page.evaluate("() => Boolean(window.axe)"):
        page.add_script_tag(path=str(AXE_JS))
    return page.evaluate(
        """async (tags) => {
            const result = await axe.run(document, {
                runOnly: { type: 'tag', values: tags },
            });
            return result.violations.map((violation) => ({
                id: violation.id,
                impact: violation.impact,
                help: violation.help,
                nodes: violation.nodes.map((node) => node.target),
            }));
        }""",
        AXE_TAGS,
    )


def rendered_snapshot(page: Page, selector: str) -> str:
    """Return the DOM plus the kit elements' computed styles in both modes."""
    locator = page.locator(selector)
    dom = locator.evaluate(SERIALIZE_JS)
    light = locator.evaluate(COMPUTED_STYLE_JS, COMPUTED_STYLE_PROPERTIES)
    page.evaluate("document.documentElement.classList.add('dark')")
    try:
        dark = locator.evaluate(COMPUTED_STYLE_JS, COMPUTED_STYLE_PROPERTIES)
    finally:
        page.evaluate("document.documentElement.classList.remove('dark')")
    return (
        f"{dom}\n\n"
        "<!-- computed styles: light -->\n"
        f"{light}\n\n"
        "<!-- computed styles: dark -->\n"
        f"{dark}"
    )


def assert_snapshot(page: Page, name: str, selector: str, *, update: bool) -> None:
    actual = rendered_snapshot(page, selector).rstrip("\n")
    path = SNAPSHOT_DIR / f"{name}.html"
    if update:
        SNAPSHOT_DIR.mkdir(exist_ok=True)
        path.write_text(actual + "\n", encoding="utf-8")
        return
    if not path.is_file():
        pytest.fail(
            f"missing kit snapshot {path.name}; "
            "run the suite with --update-kit-snapshots"
        )
    expected = path.read_text(encoding="utf-8").rstrip("\n")
    if actual == expected:
        return
    diff = "\n".join(
        difflib.unified_diff(
            expected.splitlines(),
            actual.splitlines(),
            fromfile=f"snapshots/{name}.html (reference)",
            tofile=f"snapshots/{name}.html (rendered)",
            lineterm="",
        )
    )
    pytest.fail(f"kit snapshot drift in {name}:\n{diff}")


def test_static_kit_snapshots(browser, assets, update_snapshots) -> None:
    page = load_page(browser, assets)
    try:
        for name in STATIC_SNAPSHOTS:
            assert_snapshot(
                page,
                name,
                f'[data-snapshot="{name}"]',
                update=update_snapshots,
            )
    finally:
        page.close()


def test_head_snapshot(browser, update_snapshots) -> None:
    page = load_head_page(browser)
    try:
        assert_snapshot(page, "head", "head", update=update_snapshots)
    finally:
        page.close()


def test_dialog_snapshot_states(browser, assets, update_snapshots) -> None:
    page = load_page(browser, assets)
    try:
        assert_snapshot(
            page,
            "dialog-closed",
            '[data-snapshot="dialog"]',
            update=update_snapshots,
        )
        page.locator('[data-snapshot="dialog"] .qs-dialog-trigger').click()
        expect(page.locator("#snapshot-dialog")).to_be_visible()
        assert_snapshot(
            page,
            "dialog-open",
            '[data-snapshot="dialog"]',
            update=update_snapshots,
        )
        violations = axe_violations(page)
        assert violations == [], json.dumps(violations, indent=2)
    finally:
        page.close()


def test_dropdown_snapshot_states(browser, assets, update_snapshots) -> None:
    page = load_page(browser, assets)
    try:
        assert_snapshot(
            page,
            "dropdown-closed",
            '[data-snapshot="dropdown"]',
            update=update_snapshots,
        )
        page.locator("#snapshot-dropdown-trigger").click()
        menu = page.locator("#snapshot-dropdown-menu")
        expect(menu).to_be_visible()
        expect(menu.locator('[role="menuitem"]').nth(0)).to_have_attribute(
            "data-highlighted", "true"
        )
        assert_snapshot(
            page,
            "dropdown-open",
            '[data-snapshot="dropdown"]',
            update=update_snapshots,
        )
        page.keyboard.press("ArrowDown")
        expect(menu.locator('[role="menuitem"]').nth(1)).to_have_attribute(
            "data-highlighted", "true"
        )
        assert_snapshot(
            page,
            "dropdown-highlighted",
            '[data-snapshot="dropdown"]',
            update=update_snapshots,
        )
        violations = axe_violations(page)
        assert violations == [], json.dumps(violations, indent=2)
    finally:
        page.close()


def test_tabs_snapshot_states(browser, assets, update_snapshots) -> None:
    page = load_page(browser, assets)
    try:
        assert_snapshot(
            page,
            "tabs-profile",
            '[data-snapshot="tabs"]',
            update=update_snapshots,
        )
        page.locator("#snapshot-tabs-billing-tab").click()
        expect(page.locator("#snapshot-tabs-billing-tab")).to_have_attribute(
            "aria-selected", "true"
        )
        assert_snapshot(
            page,
            "tabs-billing",
            '[data-snapshot="tabs"]',
            update=update_snapshots,
        )
        violations = axe_violations(page)
        assert violations == [], json.dumps(violations, indent=2)
        page.keyboard.press("End")
        expect(page.locator("#snapshot-tabs-security-tab")).to_have_attribute(
            "aria-selected", "true"
        )
        assert_snapshot(
            page,
            "tabs-security",
            '[data-snapshot="tabs"]',
            update=update_snapshots,
        )
    finally:
        page.close()


def test_toast_snapshot_states(browser, assets, update_snapshots) -> None:
    page = load_page(browser, assets)
    try:
        assert_snapshot(
            page,
            "toast-open",
            '[data-snapshot="toast"]',
            update=update_snapshots,
        )
        page.locator("#snapshot-toast .qs-toast-close").click()
        expect(page.locator("#snapshot-toast")).to_be_hidden()
        assert_snapshot(
            page,
            "toast-dismissed",
            '[data-snapshot="toast"]',
            update=update_snapshots,
        )
    finally:
        page.close()


def test_snapshot_page_passes_axe(browser, assets) -> None:
    page = load_page(browser, assets)
    try:
        light_violations = axe_violations(page)
        assert light_violations == [], json.dumps(light_violations, indent=2)

        page.evaluate("document.documentElement.classList.add('dark')")
        dark_violations = axe_violations(page)
        assert dark_violations == [], json.dumps(dark_violations, indent=2)
    finally:
        page.close()


def test_snapshot_references_match_the_suite(update_snapshots) -> None:
    if update_snapshots:
        return
    on_disk = {path.stem for path in SNAPSHOT_DIR.glob("*.html")}
    assert on_disk == SNAPSHOT_NAMES, (
        f"snapshot references differ from the suite: "
        f"missing={sorted(SNAPSHOT_NAMES - on_disk)}, "
        f"unused={sorted(on_disk - SNAPSHOT_NAMES)}"
    )
