"""Browser checks for the spike comparison page.

The tests render the comparison template, load the built Tailwind 4 stylesheet
and Alpine bundle, and then prove the exit bar with Playwright: the WAI-ARIA
menu-button keyboard pattern, axe at WCAG 2.2 AA, and computed-style parity
with the shadcn reference column.

Run from the repository root after building the scratch assets:

    cd quickscale_ui/spike && npm install && npm run build
    poetry run pytest quickscale_ui/tests -m browser -q
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from django.template.loader import render_to_string
from playwright.sync_api import Page, expect, sync_playwright

pytestmark = pytest.mark.browser

SPIKE_ROOT = Path(__file__).resolve().parents[1] / "spike"
DIST_ROOT = SPIKE_ROOT / "dist"
AXE_JS = SPIKE_ROOT / "node_modules" / "axe-core" / "axe.min.js"
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]


@dataclass(frozen=True)
class Assets:
    css: Path
    js: Path


@pytest.fixture(scope="module")
def assets() -> Assets:
    missing = [
        path
        for path in (DIST_ROOT / "spike.css", DIST_ROOT / "kit.js", AXE_JS)
        if not path.is_file()
    ]
    if missing:
        pytest.fail(
            "UI kit spike assets are missing: "
            + ", ".join(str(path) for path in missing)
            + ". Run `cd quickscale_ui/spike && npm install && npm run build`."
        )
    return Assets(css=DIST_ROOT / "spike.css", js=DIST_ROOT / "kit.js")


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


def load_comparison(page: Page, assets: Assets) -> None:
    """Render the comparison template and attach the built assets."""
    page.set_content(render_to_string("spike/comparison.html", {"spike_assets": False}))
    page.add_style_tag(path=str(assets.css))
    page.add_style_tag(
        content="*, *::before, *::after { transition: none !important; }"
    )
    page.add_script_tag(path=str(assets.js))
    page.wait_for_function(
        "() => document.querySelector('[data-qs-dropdown]')"
        " && document.querySelector('[data-qs-dropdown]')._x_dataStack"
    )


def active_element_text(page: Page) -> str:
    return page.evaluate("() => document.activeElement.textContent.trim()")


def computed(page: Page, selector: str, properties: list[str]) -> dict[str, str]:
    return page.locator(selector).evaluate(
        """(element, properties) => {
            const style = getComputedStyle(element);
            return Object.fromEntries(
                properties.map((property) => [property, style.getPropertyValue(property)])
            );
        }""",
        properties,
    )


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


def test_built_stylesheet_emits_kit_classes_and_scanned_utilities(
    assets: Assets,
) -> None:
    css = assets.css.read_text(encoding="utf-8")
    assert ".qs-btn" in css
    assert ".qs-btn-primary" in css
    assert ".qs-card" in css
    assert ".qs-badge-primary" in css
    # These utilities live only in the comparison template, so their presence
    # proves the scratch @source scan reaches the page.
    assert ".bg-primary" in css
    assert ".text-muted-foreground" in css
    assert ".min-w-40" in css


def test_dropdown_keyboard_pattern(browser, assets: Assets) -> None:
    page = browser.new_page()
    try:
        load_comparison(page, assets)
        trigger = page.locator("#spike-dropdown-trigger")
        menu = page.locator("#spike-dropdown-menu")

        trigger.focus()
        page.keyboard.press("Enter")
        expect(menu).to_be_visible()
        expect(trigger).to_have_attribute("aria-expanded", "true")
        expect(trigger).to_have_attribute("data-state", "open")
        page.wait_for_function(
            "() => document.activeElement.textContent.trim() === 'Profile'"
        )
        expect(menu.locator('[role="menuitem"]').nth(0)).to_have_attribute(
            "data-highlighted", "true"
        )

        page.keyboard.press("ArrowDown")
        assert active_element_text(page) == "Billing"
        expect(menu.locator('[role="menuitem"]').nth(1)).to_have_attribute(
            "data-highlighted", "true"
        )
        expect(menu.locator('[role="menuitem"]').nth(0)).not_to_have_attribute(
            "data-highlighted", "true"
        )
        menu.locator('[role="menuitem"]').nth(2).hover()
        expect(menu.locator('[role="menuitem"]').nth(2)).to_have_attribute(
            "data-highlighted", "true"
        )
        expect(menu.locator('[role="menuitem"]').nth(1)).not_to_have_attribute(
            "data-highlighted", "true"
        )
        page.keyboard.press("ArrowDown")
        assert active_element_text(page) == "Documentation"
        # The disabled item is skipped and the list wraps.
        page.keyboard.press("ArrowDown")
        assert active_element_text(page) == "Profile"
        page.keyboard.press("ArrowUp")
        assert active_element_text(page) == "Documentation"

        page.keyboard.press("Home")
        assert active_element_text(page) == "Profile"
        page.keyboard.press("End")
        assert active_element_text(page) == "Documentation"

        page.keyboard.press("Escape")
        expect(menu).to_be_hidden()
        expect(trigger).to_have_attribute("aria-expanded", "false")
        expect(trigger).to_have_attribute("data-state", "closed")
        assert menu.locator("[data-highlighted]").count() == 0
        assert page.evaluate(
            "() => document.activeElement.id"
        ) == trigger.get_attribute("id")

        trigger.press("ArrowDown")
        expect(menu).to_be_visible()
        page.wait_for_function(
            "() => document.activeElement.textContent.trim() === 'Profile'"
        )
        page.keyboard.press("Tab")
        expect(menu).to_be_hidden()
        assert (
            page.evaluate(
                "() => document.activeElement.closest('[data-spike-kit=\"dropdown\"]')"
            )
            is None
        )
    finally:
        page.close()


def test_dropdown_click_toggle_and_outside_close(browser, assets: Assets) -> None:
    page = browser.new_page()
    try:
        load_comparison(page, assets)
        trigger = page.locator("#spike-dropdown-trigger")
        menu = page.locator("#spike-dropdown-menu")

        trigger.click()
        expect(menu).to_be_visible()
        expect(trigger).to_have_attribute("aria-expanded", "true")

        page.locator("h1").click()
        expect(menu).to_be_hidden()
        expect(trigger).to_have_attribute("aria-expanded", "false")
    finally:
        page.close()


def test_computed_style_parity_with_shadcn(browser, assets: Assets) -> None:
    page = browser.new_page()
    try:
        load_comparison(page, assets)
        box_properties = [
            "background-color",
            "color",
            "border-top-left-radius",
            "font-size",
            "font-weight",
            "height",
            "padding-left",
            "padding-right",
        ]

        kit_button = computed(
            page, '[data-spike-kit="button-primary"] .qs-btn-primary', box_properties
        )
        shadcn_button = computed(
            page, '[data-spike-reference="button-primary"]', box_properties
        )
        assert kit_button == shadcn_button

        page.hover('[data-spike-kit="button-primary"] .qs-btn-primary')
        kit_hover = computed(
            page,
            '[data-spike-kit="button-primary"] .qs-btn-primary',
            ["background-color"],
        )
        page.hover('[data-spike-reference="button-primary"]')
        shadcn_hover = computed(
            page,
            '[data-spike-reference="button-primary"]',
            ["background-color"],
        )
        assert kit_hover == shadcn_hover

        kit_disabled = computed(
            page,
            '[data-spike-kit="buttons"] button.qs-btn-primary[disabled]',
            ["opacity"],
        )
        shadcn_disabled = computed(
            page,
            '[data-spike-reference="buttons"] button[disabled]',
            ["opacity"],
        )
        assert kit_disabled == shadcn_disabled

        kit_card = computed(
            page,
            '[data-spike-kit="card"] .qs-card',
            ["background-color", "color", "border-top-left-radius", "box-shadow"],
        )
        shadcn_card = computed(
            page,
            '[data-spike-reference="card"] > div',
            ["background-color", "color", "border-top-left-radius", "box-shadow"],
        )
        assert kit_card == shadcn_card

        kit_badge = computed(
            page,
            '[data-spike-kit="badges"] .qs-badge-primary',
            ["background-color", "color", "border-top-left-radius", "font-size"],
        )
        shadcn_badge = computed(
            page,
            '[data-spike-reference="badges"] span:first-child',
            ["background-color", "color", "border-top-left-radius", "font-size"],
        )
        assert kit_badge == shadcn_badge

        trigger = page.locator("#spike-dropdown-trigger")
        trigger.click()
        page.mouse.move(0, 0)
        kit_menu = computed(
            page,
            "#spike-dropdown-menu",
            [
                "background-color",
                "color",
                "border-top-left-radius",
                "box-shadow",
                "opacity",
            ],
        )
        shadcn_menu = computed(
            page,
            "#shadcn-dropdown-menu",
            [
                "background-color",
                "color",
                "border-top-left-radius",
                "box-shadow",
                "opacity",
            ],
        )
        assert kit_menu == shadcn_menu

        kit_item = page.locator("#spike-dropdown-menu [role='menuitem']").nth(1)
        shadcn_item = page.locator("#shadcn-dropdown-menu [role='menuitem']").nth(1)
        kit_item.focus()
        kit_item_style = computed(
            page,
            "#spike-dropdown-menu [role='menuitem']:nth-child(2)",
            ["background-color", "color"],
        )
        shadcn_item.focus()
        shadcn_item_style = computed(
            page,
            "#shadcn-dropdown-menu [role='menuitem']:nth-child(2)",
            ["background-color", "color"],
        )
        assert kit_item_style == shadcn_item_style
    finally:
        page.close()


def test_axe_at_wcag_22_aa(browser, assets: Assets) -> None:
    page = browser.new_page()
    try:
        load_comparison(page, assets)
        page.locator("#spike-dropdown-trigger").click()
        light_violations = axe_violations(page)
        assert light_violations == [], json.dumps(light_violations, indent=2)

        page.evaluate("document.documentElement.classList.add('dark')")
        dark_violations = axe_violations(page)
        assert dark_violations == [], json.dumps(dark_violations, indent=2)
    finally:
        page.close()


def test_axe_keeps_aa_on_destructive_hover(browser, assets: Assets) -> None:
    page = browser.new_page()
    try:
        load_comparison(page, assets)
        destructive_button = page.locator(
            '[data-spike-kit="buttons"] .qs-btn-destructive'
        )
        destructive_badge = page.locator(
            '[data-spike-kit="badges"] .qs-badge-destructive'
        )

        destructive_button.hover()
        violations = axe_violations(page)
        assert violations == [], json.dumps(violations, indent=2)

        destructive_badge.hover()
        violations = axe_violations(page)
        assert violations == [], json.dumps(violations, indent=2)

        page.evaluate("document.documentElement.classList.add('dark')")
        destructive_button.hover()
        violations = axe_violations(page)
        assert violations == [], json.dumps(violations, indent=2)

        destructive_badge.hover()
        violations = axe_violations(page)
        assert violations == [], json.dumps(violations, indent=2)
    finally:
        page.close()


COMPONENTS_TEMPLATE = "kit_components.html"


def load_components(page: Page, assets: Assets) -> None:
    """Render the component page and attach the built kit stylesheet and JS."""
    page.set_content(render_to_string(COMPONENTS_TEMPLATE))
    page.add_style_tag(path=str(assets.css))
    page.add_style_tag(
        content="*, *::before, *::after { transition: none !important; }"
    )
    page.add_script_tag(path=str(assets.js))
    page.wait_for_function(
        "() => document.querySelector('[data-qs-tabs]')"
        " && document.querySelector('[data-qs-tabs]')._x_dataStack"
    )


def dialog_keeps_focus(page: Page) -> bool:
    """Return whether focus stays in the open dialog or its cyclic body stop."""
    return page.evaluate(
        "() => { const dialog = document.getElementById('invite-dialog');"
        " const active = document.activeElement;"
        " return dialog.contains(active) || active === document.body; }"
    )


def test_native_choice_widgets_follow_their_keyboard_pattern(
    browser, assets: Assets
) -> None:
    page = browser.new_page()
    try:
        load_components(page, assets)
        checkbox = page.locator("#id_terms")
        checkbox.focus()
        page.keyboard.press("Space")
        expect(checkbox).to_be_checked()
        page.keyboard.press("Space")
        expect(checkbox).not_to_be_checked()

        daily = page.locator("#id_daily")
        weekly = page.locator("#id_weekly")
        daily.focus()
        page.keyboard.press("ArrowRight")
        expect(weekly).to_be_checked()
        page.keyboard.press("ArrowLeft")
        expect(daily).to_be_checked()
        page.keyboard.press("Space")
        expect(daily).to_be_checked()
    finally:
        page.close()


def test_dialog_keyboard_pattern(browser, assets: Assets) -> None:
    page = browser.new_page()
    try:
        load_components(page, assets)
        trigger = page.locator(".qs-dialog-trigger")
        dialog = page.locator("#invite-dialog")
        expect(dialog).to_be_hidden()

        trigger.focus()
        page.keyboard.press("Enter")
        expect(dialog).to_be_visible()
        expect(trigger).to_have_attribute("aria-expanded", "true")
        expect(dialog).to_have_attribute("data-state", "open")
        assert dialog_keeps_focus(page)

        for _ in range(8):
            page.keyboard.press("Tab")
            assert dialog_keeps_focus(page)

        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        expect(trigger).to_have_attribute("aria-expanded", "false")
        expect(dialog).to_have_attribute("data-state", "closed")
        assert page.evaluate(
            "() => document.activeElement === "
            "document.querySelector('.qs-dialog-trigger')"
        )

        trigger.click()
        expect(dialog).to_be_visible()
        violations = axe_violations(page)
        assert violations == [], json.dumps(violations, indent=2)
    finally:
        page.close()


def test_tabs_keyboard_pattern(browser, assets: Assets) -> None:
    page = browser.new_page()
    try:
        load_components(page, assets)
        profile = page.locator("#account-tabs-profile-tab")
        billing = page.locator("#account-tabs-billing-tab")
        security = page.locator("#account-tabs-security-tab")
        profile_panel = page.locator("#account-tabs-profile-panel")
        billing_panel = page.locator("#account-tabs-billing-panel")

        expect(profile).to_have_attribute("aria-selected", "true")
        profile.focus()
        page.keyboard.press("ArrowRight")
        expect(billing).to_have_attribute("aria-selected", "true")
        expect(billing).to_have_attribute("tabindex", "0")
        expect(profile).to_have_attribute("aria-selected", "false")
        expect(profile).to_have_attribute("tabindex", "-1")
        expect(billing_panel).to_be_visible()
        expect(profile_panel).to_be_hidden()
        assert (
            page.evaluate("() => document.activeElement.id")
            == "account-tabs-billing-tab"
        )

        page.keyboard.press("End")
        expect(security).to_have_attribute("aria-selected", "true")
        page.keyboard.press("Home")
        expect(profile).to_have_attribute("aria-selected", "true")
        page.keyboard.press("ArrowLeft")
        expect(security).to_have_attribute("aria-selected", "true")

        billing.click()
        expect(billing).to_have_attribute("aria-selected", "true")
        expect(billing_panel).to_be_visible()
        expect(profile_panel).to_be_hidden()
    finally:
        page.close()


def test_toast_dismisses_and_times_out(browser, assets: Assets) -> None:
    page = browser.new_page()
    try:
        load_components(page, assets)
        saved = page.locator("#toast-saved")
        expect(saved).to_be_visible()
        background = saved.evaluate("el => getComputedStyle(el).backgroundColor")
        assert background not in ("rgba(0, 0, 0, 0)", "transparent")
        saved.locator(".qs-toast-close").click()
        expect(saved).to_have_attribute("data-state", "closed")
        expect(saved).to_be_hidden()

        expect(page.locator("#toast-auto")).to_be_hidden(timeout=6000)
    finally:
        page.close()


def test_avatar_falls_back_when_the_image_fails(browser, assets: Assets) -> None:
    page = browser.new_page()
    try:
        load_components(page, assets)
        loaded = page.locator(".qs-avatar").nth(0)
        expect(loaded).to_have_attribute("data-state", "loaded")
        expect(loaded).to_have_attribute("aria-label", "Ada Lovelace")
        expect(loaded.locator(".qs-avatar-fallback")).to_be_hidden()

        broken = page.locator(".qs-avatar").nth(1)
        expect(broken).to_have_attribute("data-state", "fallback")
        expect(broken).to_have_attribute("aria-label", "Grace Hopper")
        expect(broken.locator(".qs-avatar-image")).to_be_hidden()
        expect(broken.locator(".qs-avatar-fallback")).to_be_visible()
    finally:
        page.close()


def test_toast_pause_survives_pointer_leave_while_focused(
    browser, assets: Assets
) -> None:
    page = browser.new_page()
    try:
        load_components(page, assets)
        toast = page.locator("#toast-auto")
        expect(toast).to_be_visible()

        toast.hover()
        toast.locator(".qs-toast-close").focus()
        page.mouse.move(0, 0)
        page.wait_for_timeout(3300)
        expect(toast).to_be_visible()

        page.locator("#id_name").click()
        expect(toast).to_be_hidden(timeout=5000)
    finally:
        page.close()


def test_toast_pause_survives_focus_leave_while_hovered(
    browser, assets: Assets
) -> None:
    page = browser.new_page()
    try:
        load_components(page, assets)
        toast = page.locator("#toast-auto")
        expect(toast).to_be_visible()

        toast.hover()
        toast.locator(".qs-toast-close").focus()
        page.evaluate("() => document.getElementById('id_name').focus()")
        page.wait_for_timeout(3300)
        expect(toast).to_be_visible()

        page.mouse.move(0, 0)
        expect(toast).to_be_hidden(timeout=5000)
    finally:
        page.close()


def test_components_page_passes_axe(browser, assets: Assets) -> None:
    page = browser.new_page()
    try:
        load_components(page, assets)
        light_violations = axe_violations(page)
        assert light_violations == [], json.dumps(light_violations, indent=2)

        page.evaluate("document.documentElement.classList.add('dark')")
        dark_violations = axe_violations(page)
        assert dark_violations == [], json.dumps(dark_violations, indent=2)
    finally:
        page.close()
