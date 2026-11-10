"""Contract tests for the kit stylesheet and its state selectors."""

from __future__ import annotations

import re
from pathlib import Path

import quickscale_ui
from quickscale_ui.templatetags.qs_ui import (
    BADGE_VARIANTS,
    BUTTON_SIZES,
    BUTTON_VARIANTS,
)

PACKAGE_ROOT = Path(quickscale_ui.__file__).parent
KIT_CSS = PACKAGE_ROOT / "static" / "quickscale_ui" / "css" / "quickscale_ui.css"
THEME_ROOT = (
    Path(__file__).resolve().parents[2]
    / "quickscale_core"
    / "src"
    / "quickscale_core"
    / "generator"
    / "templates"
    / "themes"
    / "showcase_react"
    / "src"
    / "components"
    / "ui"
)


def read_css() -> str:
    return KIT_CSS.read_text(encoding="utf-8")


def test_kit_stylesheet_covers_the_v1_component_set() -> None:
    css = read_css()
    for component in (
        "alert",
        "avatar",
        "badge",
        "breadcrumb",
        "btn",
        "card",
        "checkbox",
        "dialog",
        "dropdown",
        "empty",
        "footer",
        "header",
        "input",
        "label",
        "loading",
        "main",
        "messages",
        "pagination",
        "radio",
        "select",
        "table",
        "tabs",
        "textarea",
        "toast",
    ):
        assert f".qs-{component}" in css, f"kit stylesheet missing .qs-{component}"


def test_kit_widget_states_use_radix_attributes() -> None:
    css = read_css()
    for selector in (
        "[data-state='checked']",
        "[data-state='active']",
        "[data-state='inactive']",
        "data-[state=selected]",
        "[aria-checked='true']",
        "[aria-current='page']",
        "[aria-invalid='true']",
    ):
        assert selector in css, f"kit stylesheet missing {selector}"


def test_kit_stylesheet_is_a_component_layer() -> None:
    css = read_css()
    assert "@layer components" in css
    assert ".qs-btn" in css
    assert ".qs-card" in css
    assert ".qs-dropdown" in css


def test_kit_stylesheet_declares_no_raw_design_values() -> None:
    css = read_css()
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css)
    assert "hsl(" not in css
    assert "oklch(" not in css


def test_kit_stylesheet_uses_radix_state_attributes() -> None:
    css = read_css()
    for selector in (
        "[data-state='open']",
        "[data-state='closed']",
        "[data-highlighted]",
        "[data-disabled='true']",
    ):
        assert selector in css


def test_kit_stylesheet_has_no_kit_specific_state_classes() -> None:
    css = re.sub(r"/\*.*?\*/", "", read_css(), flags=re.DOTALL)
    assert not re.search(r"\.qs-(?:open|closed|active|selected)\b", css)
    assert not re.search(r"\.is-[a-z-]+", css)


def test_variant_classes_match_the_tag_contract() -> None:
    css = read_css()
    for variant in BUTTON_VARIANTS:
        assert f".qs-btn-{variant}" in css
    for size in BUTTON_SIZES:
        if size != "default":
            assert f".qs-btn-{size}" in css
    assert ".qs-btn-default" not in css
    for variant in BADGE_VARIANTS:
        assert f".qs-badge-{variant}" in css


def test_state_utilities_follow_the_shadcn_counterparts() -> None:
    css = read_css()
    button_source = (THEME_ROOT / "button.tsx").read_text(encoding="utf-8")
    badge_source = (THEME_ROOT / "badge.tsx").read_text(encoding="utf-8")
    card_source = (THEME_ROOT / "card.tsx").read_text(encoding="utf-8")

    for token in (
        "hover:bg-primary/90",
        "focus-visible:ring-ring",
        "disabled:opacity-50",
        "hover:bg-secondary/80",
        "hover:bg-destructive/90",
        "hover:bg-accent",
        "hover:text-accent-foreground",
    ):
        assert token in button_source, f"shadcn button source changed: {token}"
        assert token in css, f"kit stylesheet missing {token}"

    for token in (
        "hover:bg-primary/80",
        "hover:bg-secondary/80",
        "hover:bg-destructive/80",
        "focus:ring-ring",
    ):
        assert token in badge_source, f"shadcn badge source changed: {token}"
        assert token in css, f"kit stylesheet missing {token}"

    for token_group in (
        "rounded-xl border bg-card text-card-foreground shadow",
        "flex flex-col space-y-1.5 p-6",
        "font-semibold leading-none tracking-tight",
        "text-sm text-muted-foreground",
        "p-6 pt-0",
    ):
        for token in token_group.split():
            assert token in card_source, f"shadcn card source changed: {token}"
            assert token in css, f"kit stylesheet missing {token}"
