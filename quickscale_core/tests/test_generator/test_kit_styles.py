"""Contract tests for the managed UI kit stylesheet (SA367)."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from quickscale_core.generator.kit_styles import (
    KIT_STYLES_RELATIVE_PATH,
    KIT_STYLES_SOURCE_PATH,
    parse_kit_styles_stamp,
    render_kit_styles,
)
from quickscale_core.project_state_hashes import DEFAULT_MANAGED_PROJECT_PATHS
from quickscale_core.version import __version__

REPO_ROOT = Path(__file__).resolve().parents[3]
KIT_STYLESHEET = (
    REPO_ROOT
    / "quickscale_ui"
    / "src"
    / "quickscale_ui"
    / "static"
    / "quickscale_ui"
    / "css"
    / "quickscale_ui.css"
)


def test_bundled_stylesheet_matches_the_kit_source() -> None:
    """The core copy is a materialized copy of the canonical kit stylesheet."""
    assert KIT_STYLES_SOURCE_PATH.read_text(encoding="utf-8") == (
        KIT_STYLESHEET.read_text(encoding="utf-8")
    ), "run `python scripts/sync_kit_styles.py` after editing the kit stylesheet"


def test_rendered_stylesheet_starts_with_the_version_stamp() -> None:
    """The managed file is stamped with the QuickScale version that rendered it."""
    rendered = render_kit_styles()
    assert rendered.startswith(
        f"/* QuickScale UI kit v{__version__} - rendered from quickscale-ui; "
        "do not edit. */\n"
    )


def test_stamp_parser_reads_the_rendered_stamp() -> None:
    """The checker parses the one stamp line the renderer emits (SA389)."""
    assert parse_kit_styles_stamp(render_kit_styles()) == __version__
    assert parse_kit_styles_stamp(render_kit_styles("9.8.7")) == "9.8.7"


def test_stamp_parser_rejects_an_unstamped_stylesheet() -> None:
    """A hand edit or an older file without the stamp is not treated as current."""
    assert parse_kit_styles_stamp("/* hand edited */\n.qs-btn {}\n") is None
    assert parse_kit_styles_stamp("") is None
    assert parse_kit_styles_stamp(render_kit_styles().splitlines()[0]) is None


def test_rendered_stylesheet_is_a_component_layer_with_the_v1_set() -> None:
    """The emitted file carries the kit v1 component classes."""
    rendered = render_kit_styles()
    assert "@layer components" in rendered
    for selector in (
        ".qs-alert",
        ".qs-avatar",
        ".qs-badge",
        ".qs-breadcrumb",
        ".qs-btn",
        ".qs-card",
        ".qs-checkbox",
        ".qs-dialog",
        ".qs-dropdown",
        ".qs-empty",
        ".qs-footer",
        ".qs-header",
        ".qs-input",
        ".qs-label",
        ".qs-loading",
        ".qs-main",
        ".qs-messages",
        ".qs-pagination",
        ".qs-radio",
        ".qs-select",
        ".qs-table",
        ".qs-tabs",
        ".qs-textarea",
        ".qs-toast",
    ):
        assert selector in rendered, f"emitted kit stylesheet missing {selector}"


def test_kit_stylesheet_is_a_managed_project_path() -> None:
    """The emitted file is guarded like every managed theme file."""
    assert KIT_STYLES_RELATIVE_PATH == "frontend/src/quickscaleUi.css"
    assert KIT_STYLES_RELATIVE_PATH in DEFAULT_MANAGED_PROJECT_PATHS


def test_kit_package_version_is_in_lockstep_with_core() -> None:
    """The stamp names the lockstep release version the kit package ships."""
    kit_project = tomllib.loads(
        (REPO_ROOT / "quickscale_ui" / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert kit_project["project"]["version"] == __version__


def test_generated_theme_templates_do_not_use_kit_classes_yet() -> None:
    """The shell keeps its own classes until the step-4 template migration."""
    kit_classes = {
        match.group(0)[1:]
        for match in re.finditer(
            r"\.qs-[a-z0-9-]+", KIT_STYLESHEET.read_text(encoding="utf-8")
        )
    }
    template_root = (
        REPO_ROOT
        / "quickscale_core"
        / "src"
        / "quickscale_core"
        / "generator"
        / "templates"
        / "themes"
        / "showcase_react"
        / "templates"
    )
    consumed: set[str] = set()
    for path in template_root.rglob("*"):
        if path.suffix not in {".html", ".j2"}:
            continue
        for match in re.finditer(r'class="([^"]*)"', path.read_text(encoding="utf-8")):
            consumed.update(
                token for token in match.group(1).split() if token.startswith("qs-")
            )
    assert not (consumed & kit_classes), (
        "generated theme templates must not use kit classes before the step-4 "
        f"migration: {sorted(consumed & kit_classes)}"
    )


class _RenderedMessage:
    """Minimal message object for rendering the shell's message markup."""

    def __init__(self, tags: str) -> None:
        self.tags = tags

    def __str__(self) -> str:
        return "Message"


def test_shell_message_markup_stays_on_shell_classes() -> None:
    """Every Django message level renders shell classes, never kit classes."""
    from django.template import Context, Engine

    base_template = (
        REPO_ROOT
        / "quickscale_core"
        / "src"
        / "quickscale_core"
        / "generator"
        / "templates"
        / "themes"
        / "showcase_react"
        / "templates"
        / "base.html.j2"
    )
    source = base_template.read_text(encoding="utf-8")
    message_line = next(
        line.strip()
        for line in source.splitlines()
        if "qs-shell-alert-{{ message.tags }}" in line
    )
    engine = Engine()
    kit_classes = {
        match.group(0)[1:]
        for match in re.finditer(
            r"\.qs-[a-z0-9-]+", KIT_STYLESHEET.read_text(encoding="utf-8")
        )
    }
    for level in ("debug", "info", "success", "warning", "error"):
        rendered = engine.from_string(message_line).render(
            Context({"message": _RenderedMessage(level)})
        )
        match = re.search(r'class="([^"]*)"', rendered)
        assert match is not None
        classes = set(match.group(1).split())
        assert f"qs-shell-alert-{level}" in classes
        assert not (classes & kit_classes), (
            f"message level {level!r} renders kit classes: {sorted(classes & kit_classes)}"
        )
