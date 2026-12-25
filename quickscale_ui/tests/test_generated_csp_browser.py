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
import base64
from dataclasses import replace
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest
from django.conf import settings as django_settings
from django.template.loader import render_to_string
from django.test import override_settings
from django.utils.csp import CSP, build_policy
from playwright.sync_api import Page, Route, sync_playwright
from quickscale_core.generator import ProjectGenerator
from quickscale_core.manifest import load_module_manifest
from quickscale_core.manifest.settings_schema import compile_settings_schema
from quickscale_core.module_wiring import render_settings_modules_py
from quickscale_ui.settings import kit_csp_script_sources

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


@pytest.fixture(scope="module")
def cloud_media_boot(
    generated_project: Path, tmp_path_factory: pytest.TempPathFactory
) -> tuple[dict[str, list[str]], str]:
    """Boot generated settings with storage and return its policy and asset URL."""
    project = tmp_path_factory.mktemp("cloud_media") / "project"
    shutil.copytree(generated_project, project)
    adapter = importlib.import_module(
        "quickscale_modules_storage.adapter"
    ).get_manifest_adapter()
    spec = adapter(
        {
            "enabled": True,
            "backend": "s3",
            "media_url": "/media/",
            "public_base_url": "https://cdn.example.com/media",
            "bucket_name": "csp-bucket",
            "region_name": "eu-west-1",
        },
        project_package="social_project",
    )
    spec = replace(
        spec,
        settings_schema=compile_settings_schema(load_module_manifest("storage")),
    )
    (project / "social_project" / "settings" / "modules.py").write_text(
        render_settings_modules_py({"storage": spec})
    )
    env = dict(os.environ)
    env["DJANGO_SETTINGS_MODULE"] = "social_project.settings.base"
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import json\n"
                "from django.conf import settings\n"
                "from quickscale_modules_storage.services import "
                "build_public_media_url\n"
                "print(json.dumps({\n"
                "    'policy': settings.SECURE_CSP,\n"
                "    'asset_url': build_public_media_url('blog/uploads/hero.png'),\n"
                "}))\n"
            ),
        ],
        cwd=project,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    payload = json.loads(completed.stdout)
    return payload["policy"], payload["asset_url"]


def _enforcing_policy(
    media_origins: tuple[str, ...] = (),
) -> dict[str, list[str]]:
    """Evaluate the generated project's ``SECURE_CSP`` dict literal."""
    source = BASE_TEMPLATE.read_text()
    marker = "SECURE_CSP = {"
    assert marker in source
    body = source.split(marker, 1)[1].split("\n}\n", 1)[0]
    expression = ast.parse("{" + body + "\n}", mode="eval")
    namespace = {
        "CSP": CSP,
        "MEDIA_CSP_ORIGINS": list(media_origins),
        "POSTHOG_CSP_ORIGINS": (),
        "_SCRIPT_SRC": [CSP.SELF, *kit_csp_script_sources()],
        "_CONNECT_SRC": [CSP.SELF],
        "kit_csp_script_sources": kit_csp_script_sources,
    }
    policy = eval(  # noqa: S307 - evaluates the repository's own settings template
        compile(expression, "<generated-csp>", "eval"),
        namespace,
    )
    policy["script-src"] = namespace["_SCRIPT_SRC"]
    policy["connect-src"] = namespace["_CONNECT_SRC"]
    return policy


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


BLOCKED_IMAGE = "https://blocked.example/hero.png"
_ONE_PIXEL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def test_cloud_media_policy_allows_the_configured_origin_and_blocks_another(
    browser,
    cloud_media_boot: tuple[dict[str, list[str]], str],
) -> None:
    """The enforcing image policy loads the configured origin and blocks another."""
    raw_policy, cloud_image = cloud_media_boot
    policy = build_policy(raw_policy)
    html = (
        "<!doctype html><html><body>"
        f'<img id="allowed" src="{cloud_image}" alt="allowed">'
        f'<img id="blocked" src="{BLOCKED_IMAGE}" alt="blocked">'
        "</body></html>"
    )
    page = browser.new_page(viewport={"width": 800, "height": 600})
    image_requests: list[str] = []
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
        if url == cloud_image:
            image_requests.append(url)
            route.fulfill(status=200, content_type="image/png", body=_ONE_PIXEL_PNG)
            return
        if url == BLOCKED_IMAGE:
            image_requests.append(url)
            route.fulfill(status=200, content_type="image/png", body=_ONE_PIXEL_PNG)
            return
        route.fulfill(status=404)

    page.route("**/*", handle)
    page.goto(PAGE_URL)
    page.wait_for_timeout(300)
    try:
        allowed_width = page.evaluate(
            "() => document.getElementById('allowed').naturalWidth"
        )
        blocked_width = page.evaluate(
            "() => document.getElementById('blocked').naturalWidth"
        )
        violations = page.evaluate("() => window.__violations")
    finally:
        page.close()

    assert cloud_image in image_requests
    assert allowed_width == 1
    assert blocked_width == 0
    assert any(
        violation["blocked"] == BLOCKED_IMAGE and violation["directive"] == "img-src"
        for violation in violations
    ), violations
