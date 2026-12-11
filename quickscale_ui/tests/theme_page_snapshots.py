"""Pinned-Chromium PNG references for the pages generation emits.

The fixture renderer (``render_theme_snapshot_pages.py``) generates a scratch
``showcase_react`` project, compiles its stylesheet and renders these pages
with fixed context on the host.  ``visual/capture_pages.py`` then captures
each page light and dark inside the pinned Playwright image, so a host browser
can never write a reference.

The page list is deliberately the theme's own server-rendered surface.  The
social pages are captured in their inactive fallback and in their enabled
module-backed state, so both branches of the theme markup are guarded.  Module
pages belong to their modules, and a project's own pages are user-owned code;
the drift guard covers what QuickScale generates.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parents[1]
THEME_TEMPLATE_ROOT = (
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
PAGE_SNAPSHOT_DIR = TESTS_DIR / "snapshots" / "pages"

PAGE_MODES = ("light", "dark")

#: The scratch project's displayed slug and the fixed year substituted into
#: its footer.  A generated page's footer renders the current year, which
#: would invalidate every reference on 1 January; the renderer pins it.
SNAPSHOT_PROJECT_SLUG = "quickscale_snapshot"
SNAPSHOT_YEAR = "2026"
SNAPSHOT_MODULES = ("blog", "listings")


@dataclass(frozen=True)
class ThemePage:
    """One generated page captured in both colour modes."""

    name: str
    template: str
    social: str | None = None
    viewport: tuple[int, int] = (1280, 900)

    @property
    def source_template(self) -> Path:
        return THEME_TEMPLATE_ROOT / f"{self.template}.j2"


THEME_PAGES = (
    ThemePage("dashboard", "dashboard.html"),
    ThemePage("profile", "profile.html"),
    ThemePage("settings", "settings.html"),
    ThemePage("social-link-tree", "social/link_tree.html"),
    ThemePage("social-link-tree-enabled", "social/link_tree.html", social="links"),
    ThemePage("social-embeds", "social/embeds.html"),
    ThemePage("social-embeds-enabled", "social/embeds.html", social="embeds"),
)

PAGE_SNAPSHOT_NAMES = frozenset(page.name for page in THEME_PAGES)


def page_reference_path(
    name: str, mode: str, snapshot_dir: Path = PAGE_SNAPSHOT_DIR
) -> Path:
    """Return the committed reference for one page and colour mode."""
    return snapshot_dir / f"{name}-{mode}.png"


def expected_page_references() -> dict[str, tuple[str, str]]:
    """Map every expected file name to its (page name, colour mode)."""
    return {
        page_reference_path(page.name, mode).name: (page.name, mode)
        for page in THEME_PAGES
        for mode in PAGE_MODES
    }
