"""Fixture data and page loading shared by the kit snapshot lanes.

The DOM/computed-style references in ``test_browser_kit_snapshots.py`` and the
pinned-Chromium capture in ``visual/capture.py`` render the same
``kit_snapshots.html`` page, so the fixture context and the asset injection live
here once.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from django import forms
from django.template.loader import render_to_string
from playwright.sync_api import Browser, Page

from quickscale_ui.templatetags.qs_ui import (
    ALERT_VARIANTS,
    BADGE_VARIANTS,
    BUTTON_SIZES,
    BUTTON_VARIANTS,
)

UI_ROOT = Path(__file__).resolve().parents[1]
SPIKE_ROOT = UI_ROOT / "spike"
ASSETS_CSS = SPIKE_ROOT / "dist" / "spike.css"
ASSETS_JS = SPIKE_ROOT / "dist" / "kit.js"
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
