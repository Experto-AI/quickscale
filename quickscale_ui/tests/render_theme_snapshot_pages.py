"""Render the generated theme's pages for the pinned PNG lane.

``scripts/ui_snapshots.sh`` runs this on the host with the repository's Poetry
environment and the scratch spike's Tailwind toolchain.  The generated project
supplies the emitted templates and the managed stylesheet inputs; this module
renders the pages with fixed context and hands the static HTML plus the
compiled stylesheet to the pinned Playwright image, which owns screenshots and
pixel comparison.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import types
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
UI_ROOT = TESTS_DIR.parent
REPO_ROOT = UI_ROOT.parent
SPIKE_ROOT = UI_ROOT / "spike"

sys.path.insert(0, str(UI_ROOT))
sys.path.insert(0, str(UI_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from tests.theme_page_snapshots import (  # noqa: E402
    SNAPSHOT_MODULES,
    SNAPSHOT_PROJECT_SLUG,
    SNAPSHOT_YEAR,
    THEME_PAGES,
)

FOOTER_YEAR_PATTERN = re.compile(r"(&copy; |© )\d{4}")


def _generate_project(project_path: Path) -> None:
    """Generate the scratch project the page fixture renders."""
    os.environ["QS_SKIP_POETRY_LOCK"] = "1"
    from quickscale_core.generator import ProjectGenerator

    ProjectGenerator(theme="showcase_react").generate(
        SNAPSHOT_PROJECT_SLUG, project_path
    )


def _build_stylesheet(project_path: Path, output_path: Path) -> None:
    """Compile the generated project's Tailwind entry with the spike toolchain."""
    tailwind = SPIKE_ROOT / "node_modules" / ".bin" / "tailwindcss"
    node_modules = SPIKE_ROOT / "node_modules"
    if not tailwind.is_file() or not node_modules.is_dir():
        raise SystemExit(
            "The theme snapshot fixture needs the scratch spike dependencies: "
            "run `cd quickscale_ui/spike && npm ci` first."
        )
    frontend = project_path / "frontend"
    # Tailwind resolves `@plugin "tailwindcss-animate"` from the stylesheet's
    # directory.  The generated project has no installed dependency tree in
    # this lane, so reuse the spike's; the versions match the theme's lock.
    dependency_link = frontend / "node_modules"
    if not dependency_link.exists():
        dependency_link.symlink_to(node_modules, target_is_directory=True)
    subprocess.run(
        [
            str(tailwind),
            "-i",
            str(frontend / "src" / "index.css"),
            "-o",
            str(output_path),
        ],
        check=True,
    )


def _template_engine(project_path: Path, monkeypatch_module) -> object:
    """Return an engine that resolves the generated and kit templates."""
    import quickscale_ui
    from django.template import Context, Engine

    kit_templates = Path(quickscale_ui.__file__).resolve().parent / "templates"
    engine = Engine(
        dirs=[str(project_path / "templates"), str(kit_templates)],
        libraries={
            "qs_ui": "quickscale_ui.templatetags.qs_ui",
            "static": "django.templatetags.static",
            "i18n": "django.templatetags.i18n",
        },
    )

    def render_to_string(template_name, context=None, request=None, using=None):
        return engine.get_template(template_name).render(Context(context or {}))

    monkeypatch_module.render_to_string = render_to_string
    return engine


def _social_fixture(kind: str) -> types.SimpleNamespace:
    """Return deterministic enabled-social data for one captured page."""
    if kind == "links":
        return types.SimpleNamespace(
            status="ok",
            layout_variant="cards",
            total_links=2,
            links=(
                types.SimpleNamespace(
                    provider_display_name="GitHub",
                    title="Read the source",
                    description="Project source and releases.",
                    url="https://example.com/source",
                    source_url="https://example.com/source",
                ),
                types.SimpleNamespace(
                    provider_display_name="Mastodon",
                    title="Follow updates",
                    description="",
                    url="https://example.com/updates",
                    source_url="",
                ),
            ),
        )
    if kind == "embeds":
        return types.SimpleNamespace(
            status="ok",
            total_embeds=1,
            embeds=(
                types.SimpleNamespace(
                    provider_display_name="YouTube",
                    display_order=1,
                    title="Project walkthrough",
                    description="A short tour of the generated pages.",
                    url="https://example.com/watch",
                    embed_url="https://www.youtube-nocookie.com/embed/example",
                ),
            ),
        )
    raise SystemExit(f"Unknown social fixture kind: {kind}")


def _fixture_context(social: str | None = None) -> dict[str, object]:
    """Return the fixed context one captured page renders with."""
    context: dict[str, object] = {
        "project_name": SNAPSHOT_PROJECT_SLUG,
        "enabled_modules": list(SNAPSHOT_MODULES),
        "modules": {
            "auth": {
                "login": "/accounts/login/",
                "signup": "/accounts/signup/",
                "profile": "/accounts/profile/",
                "password_change": "/accounts/password/change/",
                "password_reset": "/accounts/password/reset/",
                "account_delete": "/accounts/account/delete/",
            }
        },
        "messages": [],
        "settings": types.SimpleNamespace(
            DEBUG=False,
            QS_FRONTEND_ORIGIN="",
            INSTALLED_APPS=(
                ["quickscale_modules_social"] if social is not None else []
            ),
            QS_SOCIAL_ENABLED=social is not None,
        ),
    }
    if social is not None:
        context["social"] = _social_fixture(social)
    return context


def _stabilize_footer_year(html: str) -> str:
    """Replace the rendered year with the fixture's fixed year."""
    return FOOTER_YEAR_PATTERN.sub(rf"\g<1>{SNAPSHOT_YEAR}", html)


def _django_context(context: dict[str, object]):
    """Wrap the fixture context in the RequestContext-free Django Context."""
    from django.template import Context

    return Context(context)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args(argv)

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
    import django

    django.setup()

    from quickscale_ui.templatetags import _core

    project_path = args.output_dir / "project"
    pages_dir = args.output_dir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    _generate_project(project_path)
    _build_stylesheet(project_path, args.output_dir / "theme.css")
    engine = _template_engine(project_path, _core)

    for page in THEME_PAGES:
        render_context = _django_context(_fixture_context(page.social))
        html = engine.get_template(page.template).render(render_context)
        (pages_dir / f"{page.name}.html").write_text(
            _stabilize_footer_year(html), encoding="utf-8"
        )

    print(
        f"✓ Rendered {len(THEME_PAGES)} generated theme pages to {pages_dir} "
        f"with {args.output_dir / 'theme.css'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
