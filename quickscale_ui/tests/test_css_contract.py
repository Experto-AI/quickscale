"""Contract tests for the kit stylesheet and its state selectors."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
import quickscale_ui
from django.conf import settings
from django.test import override_settings
from quickscale_ui.templatetags.qs_ui import (
    BADGE_VARIANTS,
    BUTTON_SIZES,
    BUTTON_VARIANTS,
    COMPONENT_CONTRACTS,
    configured_extra_variants,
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
    / "kit"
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
        "field",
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
        "[data-state='loaded']",
        "[data-state='fallback']",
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


def _component_suffixes(css: str, stem: str) -> set[str]:
    """Return the class suffixes the stylesheet declares for one component."""
    return set(re.findall(rf"\.qs-{re.escape(stem)}-([a-z0-9][a-z0-9-]*)", css))


def variant_sync_errors(
    kit_css: str,
    *,
    project_css: str = "",
    extra_variants: Mapping[str, Sequence[str]] | None = None,
) -> list[str]:
    """Compare component class selectors with the declared tag contract (P7, P8).

    Each component's ``.qs-<stem>-<suffix>`` selectors across the kit and
    project stylesheets must equal its declared variants, size modifiers,
    nesting parts and project-declared extras.
    """
    declared = dict(extra_variants or {})
    contracts = {contract.component: contract for contract in COMPONENT_CONTRACTS}
    errors: list[str] = []
    for component, values in declared.items():
        contract = contracts.get(component)
        if contract is None or not contract.variants:
            errors.append(
                f"QS_UI_EXTRA_VARIANTS[{component!r}]: no variant-bearing component"
            )
            continue
        for value in values:
            if not re.fullmatch(r"[a-z][a-z0-9-]*", str(value)):
                errors.append(
                    f"QS_UI_EXTRA_VARIANTS[{component!r}]: invalid name {value!r}"
                )
    for contract in COMPONENT_CONTRACTS:
        expected = (
            set(contract.variants)
            | set(contract.modifiers)
            | set(contract.parts)
            | set(declared.get(contract.component, ()))
        )
        actual = _component_suffixes(kit_css, contract.stem) | _component_suffixes(
            project_css, contract.stem
        )
        for suffix in sorted(expected - actual):
            errors.append(f"{contract.component}: missing .qs-{contract.stem}-{suffix}")
        for suffix in sorted(actual - expected):
            errors.append(
                f"{contract.component}: undeclared .qs-{contract.stem}-{suffix}"
            )
    return errors


def _project_css() -> str:
    """Read the configured project stylesheet for the sync check, if any."""
    configured = getattr(settings, "QS_UI_PROJECT_CSS", "")
    if not configured:
        return ""
    path = Path(configured)
    if not path.is_file():
        raise AssertionError(f"QS_UI_PROJECT_CSS is not a file: {path}")
    return path.read_text(encoding="utf-8")


def assert_variant_contract() -> None:
    """Run the P7/P8 check over the kit and the configured project layer."""
    errors = variant_sync_errors(
        read_css(),
        project_css=_project_css(),
        extra_variants=configured_extra_variants(),
    )
    assert errors == [], errors


def test_variant_selectors_equal_the_declared_contract() -> None:
    assert_variant_contract()


def test_variant_sync_accepts_a_declared_project_variant(
    tmp_path: Path,
) -> None:
    project_css = tmp_path / "project.css"
    project_css.write_text(".qs-btn-brand { @apply bg-primary; }\n", encoding="utf-8")
    with override_settings(
        QS_UI_EXTRA_VARIANTS={"button": ["brand"]},
        QS_UI_PROJECT_CSS=str(project_css),
    ):
        assert_variant_contract()


def test_variant_sync_reports_a_declared_variant_missing_from_project_css(
    tmp_path: Path,
) -> None:
    project_css = tmp_path / "project.css"
    project_css.write_text("/* empty */\n", encoding="utf-8")
    with override_settings(
        QS_UI_EXTRA_VARIANTS={"button": ["brand"]},
        QS_UI_PROJECT_CSS=str(project_css),
    ):
        with pytest.raises(AssertionError, match="qs-btn-brand"):
            assert_variant_contract()


def test_variant_sync_reports_an_undeclared_project_selector(
    tmp_path: Path,
) -> None:
    project_css = tmp_path / "project.css"
    project_css.write_text(".qs-btn-rogue { @apply bg-primary; }\n", encoding="utf-8")
    with override_settings(QS_UI_PROJECT_CSS=str(project_css)):
        with pytest.raises(AssertionError, match="qs-btn-rogue"):
            assert_variant_contract()


def test_variant_sync_reports_a_missing_project_css_file(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "missing.css"
    with override_settings(QS_UI_PROJECT_CSS=str(missing)):
        with pytest.raises(AssertionError, match="is not a file"):
            assert_variant_contract()


def test_variant_sync_reports_a_missing_variant() -> None:
    broken = read_css().replace(".qs-btn-primary", ".qs-btn-primaryx", 1)
    errors = variant_sync_errors(broken)
    assert any("btn-primary" in error and "missing" in error for error in errors)


def test_variant_sync_reports_an_undeclared_variant() -> None:
    errors = variant_sync_errors(
        read_css() + "\n.qs-btn-brand { @apply bg-primary; }\n"
    )
    assert any("btn-brand" in error and "undeclared" in error for error in errors)


def test_variant_sync_helper_accepts_a_declared_project_variant() -> None:
    project_css = ".qs-btn-brand { @apply bg-primary; }\n"
    assert (
        variant_sync_errors(
            read_css(),
            project_css=project_css,
            extra_variants={"button": ["brand"]},
        )
        == []
    )


def test_variant_sync_requires_the_declared_project_variant() -> None:
    errors = variant_sync_errors(read_css(), extra_variants={"button": ["brand"]})
    assert any("btn-brand" in error and "missing" in error for error in errors)


def test_variant_sync_refuses_extras_for_a_component_without_variants() -> None:
    errors = variant_sync_errors(read_css(), extra_variants={"input": ["brand"]})
    assert any("input" in error for error in errors)


def test_variant_sync_refuses_an_unknown_component() -> None:
    errors = variant_sync_errors(read_css(), extra_variants={"missing": ["brand"]})
    assert any("missing" in error for error in errors)


def test_variant_sync_refuses_an_invalid_extra_name() -> None:
    errors = variant_sync_errors(read_css(), extra_variants={"button": ["Brand"]})
    assert any("invalid name" in error for error in errors)


def test_native_choice_controls_style_the_checked_state() -> None:
    css = read_css()
    for selector in (
        ".qs-checkbox-field",
        ".qs-checkbox-control",
        ".qs-checkbox:checked",
        ".qs-checkbox-indicator",
        ".qs-radio-field",
        ".qs-radio-control",
        ".qs-radio:checked",
        ".qs-radio-indicator",
        ".qs-pagination-link[aria-disabled='true']",
    ):
        assert selector in css, f"kit stylesheet missing {selector}"


def test_widget_surfaces_style_the_toast_htmx_and_avatar_states() -> None:
    css = read_css()
    for selector in (
        ".qs-toast-region",
        ".qs-toast[hidden]",
        ".htmx-indicator",
        ".htmx-request .htmx-indicator",
        ".qs-avatar[data-state='loaded'] .qs-avatar-fallback",
        ".qs-avatar[data-state='fallback'] .qs-avatar-image",
    ):
        assert selector in css, f"kit stylesheet missing {selector}"

    toast_rule = re.search(r"\.qs-toast \{(.*?)\}", css, re.DOTALL)
    assert toast_rule is not None
    assert "bg-background" in toast_rule.group(1)
    assert "text-foreground" in toast_rule.group(1)


def test_state_utilities_follow_the_shadcn_counterparts() -> None:
    """The kit stylesheet keeps the shadcn state utilities the theme renders."""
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
        assert token in css, f"kit stylesheet missing {token}"

    for token in (
        "hover:bg-primary/80",
        "hover:bg-secondary/80",
        "hover:bg-destructive/80",
        "focus:ring-ring",
    ):
        assert token in css, f"kit stylesheet missing {token}"

    for token_group in (
        "rounded-xl border bg-card text-card-foreground shadow",
        "flex flex-col space-y-1.5 p-6",
        "font-semibold leading-none tracking-tight",
        "text-sm text-muted-foreground",
        "p-6 pt-0",
    ):
        for token in token_group.split():
            assert token in css, f"kit stylesheet missing {token}"

    # The React half renders the kit classes rather than restating shadcn
    # utilities, so the stylesheet stays the single source of truth.
    assert "qs-btn-primary" in button_source
    assert "qs-badge-primary" in badge_source
    assert "qs-card" in card_source
