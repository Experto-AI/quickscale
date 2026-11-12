"""Browser proof that the generated enforcing policy permits the social gallery.

The generated settings allow the shipped social gallery's YouTube and TikTok
iframes through a bounded ``frame-src`` while every other cross-origin frame is
blocked. This renders the emitted ``templates/social/embeds.html`` with a
populated payload under the generated policy, serves it in Chromium, and
captures the browser's ``securitypolicyviolation`` events and frame requests.
Run it from the repository root:

    poetry run pytest quickscale_ui/tests/test_generated_csp_browser.py -m browser -q
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.conf import settings as django_settings
from django.template.loader import render_to_string
from django.test import override_settings
from django.utils.csp import CSP, build_policy
from playwright.sync_api import Page, Route, sync_playwright
from quickscale_core.generator import ProjectGenerator

pytestmark = pytest.mark.browser

ROOT = Path(__file__).resolve().parents[2]
BASE_TEMPLATE = (
    ROOT
    / "quickscale_core"
    / "src"
    / "quickscale_core"
    / "generator"
    / "templates"
    / "project_name"
    / "settings"
    / "base.py.j2"
)
ORIGIN = "http://testserver"
PAGE_URL = f"{ORIGIN}/social/embeds/"
YOUTUBE_EMBED = "https://www.youtube.com/embed/abc123?rel=0"
TIKTOK_EMBED = "https://www.tiktok.com/embed/v2/456"
BLOCKED_EMBED = "https://blocked.example/embed"
SENTINEL = "provider-ok"


@pytest.fixture(scope="module")
def generated_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generate one showcase_react project for the real gallery template."""
    previous = os.environ.get("QS_SKIP_POETRY_LOCK")
    os.environ["QS_SKIP_POETRY_LOCK"] = "1"
    try:
        output = tmp_path_factory.mktemp("generated_csp_social") / "social_project"
        ProjectGenerator(theme="showcase_react").generate("social_project", output)
    finally:
        if previous is None:
            os.environ.pop("QS_SKIP_POETRY_LOCK", None)
        else:
            os.environ["QS_SKIP_POETRY_LOCK"] = previous
    return output


def _enforcing_policy() -> dict[str, list[str]]:
    """Evaluate the generated project's ``SECURE_CSP`` dict literal."""
    source = BASE_TEMPLATE.read_text()
    marker = "SECURE_CSP = {"
    assert marker in source
    body = source.split(marker, 1)[1].split("\n}\n", 1)[0]
    expression = ast.parse("{" + body + "\n}", mode="eval")
    return eval(  # noqa: S307 - evaluates the repository's own settings template
        compile(expression, "<generated-csp>", "eval"),
        {"CSP": CSP},
    )


def _embed(**overrides) -> SimpleNamespace:
    values = {
        "provider_display_name": "YouTube",
        "display_order": 1,
        "title": "QuickScale launch short",
        "description": "A curated public embed.",
        "embed_url": YOUTUBE_EMBED,
        "url": "https://www.youtube.com/watch?v=abc123",
        "resolution_status": "resolved",
        "resolution_error": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _render_gallery(generated_project: Path) -> str:
    """Render the emitted social/embeds.html with a populated payload."""
    social = SimpleNamespace(
        status="ready",
        embeds=[
            _embed(),
            _embed(
                provider_display_name="TikTok",
                display_order=2,
                title="QuickScale TikTok clip",
                embed_url=TIKTOK_EMBED,
                url="https://www.tiktok.com/@quickscale/video/456",
            ),
        ],
        total_embeds=2,
        error=None,
    )
    context = {
        "settings": SimpleNamespace(
            DEBUG=False,
            INSTALLED_APPS=["quickscale_modules_social"],
            QS_SOCIAL_ENABLED=True,
            QS_FRONTEND_ORIGIN="",
        ),
        "social": social,
    }
    template_config = dict(django_settings.TEMPLATES[0])
    template_config["DIRS"] = [
        str(generated_project / "templates"),
        *template_config["DIRS"],
    ]
    with override_settings(TEMPLATES=[template_config]):
        return render_to_string("social/embeds.html", context)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


def _serve_gallery(browser, policy: str, html: str) -> tuple[Page, list[str]]:
    """Serve the rendered gallery and answer provider frames with a sentinel."""
    page = browser.new_page(viewport={"width": 1280, "height": 2000})
    provider_requests: list[str] = []
    page.add_init_script(
        """window.__violations = [];
        document.addEventListener('securitypolicyviolation', (event) => {
            window.__violations.push({
                directive: event.violatedDirective,
                blocked: event.blockedURI,
            });
        });"""
    )

    def handle(route: Route) -> None:
        url = route.request.url
        if url == PAGE_URL:
            route.fulfill(
                status=200,
                content_type="text/html",
                body=html,
                headers={"Content-Security-Policy": policy},
            )
            return
        if url.startswith("https://www.youtube.com/") or url.startswith(
            "https://www.tiktok.com/"
        ):
            provider_requests.append(url)
            route.fulfill(
                status=200,
                content_type="text/html",
                body=f"<!doctype html><html><body>{SENTINEL}</body></html>",
            )
            return
        route.fulfill(status=404)

    page.route("**/*", handle)
    page.goto(PAGE_URL)
    page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(300)
    return page, provider_requests


def test_rendered_gallery_allows_social_frames_and_blocks_other_origins(
    browser, generated_project: Path
) -> None:
    """The emitted populated gallery loads its provider frames without violations."""
    policy = build_policy(_enforcing_policy())
    page, provider_requests = _serve_gallery(
        browser, policy, _render_gallery(generated_project)
    )
    try:
        page.evaluate(
            """() => {
                const frame = document.createElement('iframe');
                frame.src = 'https://blocked.example/embed';
                document.body.appendChild(frame);
            }"""
        )
        page.wait_for_timeout(300)
        violations = page.evaluate("() => window.__violations")
        frames = {
            frame.url: frame.evaluate("() => document.body.textContent")
            for frame in page.frames
            if frame.url.startswith("https://www.youtube.com/")
            or frame.url.startswith("https://www.tiktok.com/")
        }
    finally:
        page.close()

    assert any(YOUTUBE_EMBED in url for url in provider_requests), provider_requests
    assert any(TIKTOK_EMBED in url for url in provider_requests), provider_requests
    assert any(YOUTUBE_EMBED in url for url in frames), frames
    assert any(TIKTOK_EMBED in url for url in frames), frames
    assert all(SENTINEL in body for body in frames.values()), frames

    blocked = [violation["blocked"] for violation in violations]
    assert not any("youtube.com" in uri for uri in blocked), violations
    assert not any("tiktok.com" in uri for uri in blocked), violations
    assert any("blocked.example" in uri for uri in blocked), violations
    assert any(violation["directive"] == "frame-src" for violation in violations), (
        violations
    )
