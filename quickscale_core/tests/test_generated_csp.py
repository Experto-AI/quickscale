"""Contract tests for the generated project's enforcing Content Security Policy.

The generated settings install Django's CSP middleware and send the design
system's policy as the enforcing ``Content-Security-Policy`` header; local
development keeps the same policy report-only for the Vite dev server's inline
preamble.  The only inline executable script on generated pages is the kit's
fixed pre-paint theme bootstrap: the shell emits it on pages without an SEO
head and ``qs_head`` emits it on SEO pages.  Its SHA-256 digest is the one hash
``script-src`` allows.  The retired SPA's runtime seam is gone; every page is a
Django template.
"""

from __future__ import annotations

import ast
import base64
from dataclasses import replace
import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from django.utils.csp import CSP, build_policy

from quickscale_core.generator import ProjectGenerator
from quickscale_core.manifest import load_module_manifest
from quickscale_core.manifest.settings_schema import compile_settings_schema
from quickscale_core.module_wiring import render_settings_modules_py
from quickscale_core.runtime.settings import media_csp_img_sources
import quickscale_ui
from quickscale_ui.settings import kit_csp_script_sources
from quickscale_ui.theme import (
    THEME_BOOTSTRAP_SCRIPT,
    theme_bootstrap_csp_sources,
    theme_bootstrap_hash,
)

SCRIPT_ELEMENT = re.compile(
    r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", re.DOTALL
)


@pytest.fixture(scope="module")
def generated_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generate one showcase_react project for the CSP contract probes."""
    output = tmp_path_factory.mktemp("generated_csp") / "csp_project"
    ProjectGenerator(theme="showcase_react").generate("csp_project", output)
    return output


def _settings_source(project: Path) -> str:
    return (project / "csp_project" / "settings" / "base.py").read_text()


def _enforcing_policy(
    settings_source: str,
    *,
    analytics_origins: tuple[str, ...] = (),
) -> dict[str, list[str]]:
    """Evaluate the generated ``SECURE_CSP`` dict literal."""
    marker = "SECURE_CSP = {"
    assert marker in settings_source
    body = settings_source.split(marker, 1)[1].split("\n}\n", 1)[0]
    expression = ast.parse("{" + body + "\n}", mode="eval")
    media_url_match = re.search(
        r'^MEDIA_URL = "([^"]*)"$', settings_source, re.MULTILINE
    )
    assert media_url_match is not None
    namespace = {
        "CSP": CSP,
        "MEDIA_CSP_ORIGINS": media_csp_img_sources(media_url=media_url_match.group(1)),
        "POSTHOG_CSP_ORIGINS": analytics_origins,
        "_SCRIPT_SRC": [CSP.SELF, *kit_csp_script_sources(), *analytics_origins],
        "_CONNECT_SRC": [CSP.SELF, *analytics_origins],
        "kit_csp_script_sources": kit_csp_script_sources,
    }
    policy = eval(  # noqa: S307 - evaluates the generated settings' own dict literal
        compile(expression, "<generated-csp>", "eval"),
        namespace,
    )
    policy["script-src"] = namespace["_SCRIPT_SRC"]
    policy["connect-src"] = namespace["_CONNECT_SRC"]
    return policy


def _local_settings_source(project: Path) -> str:
    return (project / "csp_project" / "settings" / "local.py").read_text()


def test_generated_settings_enforce_the_policy(generated_project: Path) -> None:
    """The middleware is registered and the base policy is enforcing."""
    settings_source = _settings_source(generated_project)

    assert '"django.middleware.csp.ContentSecurityPolicyMiddleware",' in settings_source
    assert "SECURE_CSP_REPORT_ONLY" not in settings_source
    assert "CSP_POLICY = SECURE_CSP" in settings_source

    policy = _enforcing_policy(settings_source)
    assert policy["default-src"] == [CSP.SELF]
    assert policy["style-src"] == [CSP.SELF, CSP.UNSAFE_INLINE]
    assert policy["frame-src"] == [
        CSP.SELF,
        "https://www.youtube.com",
        "https://www.tiktok.com",
    ]
    assert policy["object-src"] == [CSP.NONE]
    assert policy["base-uri"] == [CSP.SELF]
    assert policy["frame-ancestors"] == [CSP.NONE]

    rendered = build_policy(policy)
    assert "script-src 'self' 'sha256-" in rendered
    assert "style-src 'self' 'unsafe-inline'" in rendered


def _storage_modules_py(*, backend: str, media_url: str, public_base_url: str) -> str:
    """Render a real storage wiring block for the generated project."""
    adapter = importlib.import_module(
        "quickscale_modules_storage.adapter"
    ).get_manifest_adapter()
    spec = adapter(
        {
            "enabled": True,
            "backend": backend,
            "media_url": media_url,
            "public_base_url": public_base_url,
            "bucket_name": "csp-bucket",
            "region_name": "eu-west-1",
        },
        project_package="csp_project",
    )
    spec = replace(
        spec,
        settings_schema=compile_settings_schema(load_module_manifest("storage")),
    )
    return render_settings_modules_py({"storage": spec})


def _storage_wired_project(
    generated_project: Path,
    destination: Path,
    *,
    backend: str = "s3",
    media_url: str,
    public_base_url: str,
) -> Path:
    """Copy the generated project and apply the real storage wiring."""
    project = destination / "wired_project"
    shutil.copytree(generated_project, project)
    modules_path = project / "csp_project" / "settings" / "modules.py"
    modules_path.write_text(
        _storage_modules_py(
            backend=backend,
            media_url=media_url,
            public_base_url=public_base_url,
        )
    )
    return project


def _analytics_modules_py(*, enabled: bool, host: str) -> str:
    """Render a real analytics wiring block for the generated project."""
    adapter = importlib.import_module(
        "quickscale_modules_analytics.adapter"
    ).get_manifest_adapter()
    spec = adapter(
        {"enabled": enabled, "posthog_host": host},
        project_package="csp_project",
    )
    spec = replace(
        spec,
        settings_schema=compile_settings_schema(load_module_manifest("analytics")),
    )
    return render_settings_modules_py({"analytics": spec})


def _analytics_wired_project(
    generated_project: Path,
    destination: Path,
    *,
    enabled: bool = True,
    host: str = "https://eu.i.posthog.com",
) -> Path:
    """Copy the generated project and apply the real analytics wiring."""
    project = destination / "analytics_wired_project"
    shutil.copytree(generated_project, project)
    modules_path = project / "csp_project" / "settings" / "modules.py"
    modules_path.write_text(_analytics_modules_py(enabled=enabled, host=host))
    return project


def _blank_analytics_host_wiring(project: Path) -> None:
    """Blank the configured host and derived origins in the wired modules.py.

    The adapter refuses to build blank-host wiring under the required-host
    rule, so a hostless project is represented the way a pre-existing
    checkout carries it: stale managed wiring with the values blanked.
    """
    modules_path = project / "csp_project" / "settings" / "modules.py"
    rendered = modules_path.read_text()
    rendered, host_replacements = re.subn(
        r"('QS_ANALYTICS_POSTHOG_HOST': )[^,\n]+", r"\1''", rendered
    )
    rendered, origin_replacements = re.subn(
        r"'POSTHOG_CSP_ORIGINS': \([^)]*\)", "'POSTHOG_CSP_ORIGINS': ()", rendered
    )
    assert host_replacements == 1
    assert origin_replacements == 1
    modules_path.write_text(rendered)


def _booted_settings(project: Path, *, asset: bool = False) -> dict[str, object]:
    """Boot the generated settings, run URL checks and optionally build an asset."""
    (project / "logs").mkdir(exist_ok=True)
    env = dict(os.environ)
    env["DJANGO_SETTINGS_MODULE"] = "csp_project.settings.base"
    asset_code = (
        "from quickscale_modules_storage.services import build_public_media_url\n"
        "asset_url = build_public_media_url('blog/uploads/hero.png')\n"
        if asset
        else "asset_url = None\n"
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import json\n"
                "import django\n"
                "django.setup()\n"
                "from django.conf import settings\n"
                "from django.core.checks import run_checks\n"
                + asset_code
                + "print(json.dumps({\n"
                "    'policy': settings.SECURE_CSP,\n"
                "    'public_media_url': getattr(settings, 'PUBLIC_MEDIA_URL', None),\n"
                "    'media_url': settings.MEDIA_URL,\n"
                "    'media_url_suffix': getattr(settings, 'MEDIA_URL_SUFFIX', None),\n"
                "    'check_ids': [error.id for error in run_checks(tags=['urls'])],\n"
                "    'asset_url': asset_url,\n"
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
    return json.loads(completed.stdout)


def _booted_response_header(project: Path) -> str:
    """Boot the generated settings and return the served CSP header."""
    (project / "logs").mkdir(exist_ok=True)
    env = dict(os.environ)
    env["DJANGO_SETTINGS_MODULE"] = "csp_project.settings.base"
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import django\n"
                "django.setup()\n"
                "from django.conf import settings\n"
                "settings.ALLOWED_HOSTS = [*settings.ALLOWED_HOSTS, 'testserver']\n"
                "from django.test import Client\n"
                "response = Client().get('/healthcheck/')\n"
                "print(response.status_code)\n"
                "print(response.headers['Content-Security-Policy'])\n"
            ),
        ],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    lines = completed.stdout.splitlines()
    assert lines[0] == "200"
    return lines[1]


def _rendered_page(project: Path) -> str:
    """Render the generated dashboard page in the wired project.

    Rendering the real page (not a synthetic fragment) proves the shell
    compiles and serves in the project's current wiring state.  A probe
    settings module swaps the manifest static storage for plain static
    storage so rendering needs no frontend build.
    """
    (project / "logs").mkdir(exist_ok=True)
    probe_settings = project / "csp_project" / "settings" / "render_probe.py"
    probe_settings.write_text(
        "from .base import *  # noqa: F401,F403\n"
        "STORAGES = {\n"
        "    **STORAGES,\n"
        '    "staticfiles": {\n'
        '        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"\n'
        "    },\n"
        "}\n"
    )
    env = dict(os.environ)
    env["DJANGO_SETTINGS_MODULE"] = "csp_project.settings.render_probe"
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import django\n"
                "django.setup()\n"
                "from django.template.loader import get_template\n"
                "from django.test import RequestFactory\n"
                "request = RequestFactory().get('/')\n"
                "print(get_template('dashboard.html').render("
                "{}, request=request))\n"
            ),
        ],
        cwd=project,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return completed.stdout


def test_same_bundle_host_switch_updates_header_and_page_block(
    generated_project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One unchanged bundle follows a YAML-only US→EU host switch.

    The same generated tree serves the US wiring first, then the EU
    wiring rewritten in place; the frontend bundle bytes never change,
    while both the enforcing CSP header and the rendered page config
    block follow the configured host.
    """
    monkeypatch.setenv("POSTHOG_API_KEY", "test-posthog-key")
    project = _analytics_wired_project(
        generated_project, tmp_path, host="https://us.i.posthog.com"
    )
    bundle_before = (project / "frontend" / "src" / "analytics.ts").read_bytes()

    header_us = _booted_response_header(project)
    page_us = _rendered_page(project)

    assert "https://us.i.posthog.com" in header_us
    assert "https://us-assets.i.posthog.com" in header_us
    assert 'id="quickscale-analytics"' in page_us
    assert '"posthog_host": "https://us.i.posthog.com"' in page_us

    # Switch the configured host through the same adapter wiring seam
    # apply regenerates settings/modules.py with; the bundle is untouched.
    modules_path = project / "csp_project" / "settings" / "modules.py"
    modules_path.write_text(
        _analytics_modules_py(enabled=True, host="https://eu.i.posthog.com")
    )

    assert (project / "frontend" / "src" / "analytics.ts").read_bytes() == (
        bundle_before
    )
    header_eu = _booted_response_header(project)
    page_eu = _rendered_page(project)

    assert "https://eu.i.posthog.com" in header_eu
    assert "https://eu-assets.i.posthog.com" in header_eu
    assert "us.i.posthog.com" not in header_eu
    assert '"posthog_host": "https://eu.i.posthog.com"' in page_eu


@pytest.mark.integration
def test_built_bundle_follows_host_switch_without_rebuild(
    generated_project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A once-built bundle consumes the EU config after a host switch.

    Provisioned lane: building the frontend needs the pnpm registry, so
    this control runs with the other generated-frontend integration
    tests instead of the offline unit lane.
    """
    if shutil.which("pnpm") is None:
        pytest.skip("pnpm is required to build the frontend bundle once")
    monkeypatch.setenv("POSTHOG_API_KEY", "test-posthog-key")
    project = _analytics_wired_project(
        generated_project, tmp_path, host="https://us.i.posthog.com"
    )
    frontend = project / "frontend"
    subprocess.run(
        ["pnpm", "install", "--frozen-lockfile"],
        cwd=frontend,
        check=True,
        capture_output=True,
        text=True,
        timeout=600,
    )
    subprocess.run(
        ["pnpm", "build"],
        cwd=frontend,
        check=True,
        capture_output=True,
        text=True,
        timeout=600,
    )
    built_asset = project / "static" / "frontend" / "assets" / "analytics.js"
    bundle_before = built_asset.read_bytes()
    assert b"quickscale-analytics" in bundle_before

    def execute_built_against(page_html: str, expected_prefix: str) -> None:
        """Execute the built asset against one rendered page block."""
        block_match = re.search(
            r'<script type="application/json" id="quickscale-analytics">.*?</script>',
            page_html,
            re.DOTALL,
        )
        assert block_match is not None
        test_dir = frontend / "src" / "test"
        (test_dir / "built-block.html").write_text(block_match.group(0))
        env = dict(os.environ, QS_EXPECTED_ASSETS_PREFIX=expected_prefix)
        subprocess.run(
            [
                "pnpm",
                "exec",
                "vitest",
                "run",
                "src/test/built-bundle-execution.test.ts",
            ],
            cwd=frontend,
            env=env,
            check=True,
            capture_output=True,
            text=True,
            timeout=600,
        )

    # The same built artifact first executes against the rendered US page.
    page_us = _rendered_page(project)
    assert '"posthog_host": "https://us.i.posthog.com"' in page_us

    # Execute the built asset itself against rendered blocks: a temporary
    # vitest case in this throwaway copy loads the bundle with fetch/XHR
    # stubbed to record destinations and never leaves the host.
    test_dir = frontend / "src" / "test"
    (test_dir / "built-bundle-execution.test.ts").write_text(
        "import { readFileSync } from 'node:fs'\n"
        "import { dirname, join } from 'node:path'\n"
        "import { fileURLToPath } from 'node:url'\n"
        "import { describe, expect, it, vi } from 'vitest'\n"
        "describe('built analytics bundle execution', () => {\n"
        "  it('initializes against the rendered block', async () => {\n"
        "    const urls: string[] = []\n"
        "    vi.stubGlobal('fetch', async (input: unknown) => {\n"
        "      urls.push(String(input))\n"
        "      return { ok: true, status: 200, text: async () => '{}', "
        "json: async () => ({}) }\n"
        "    })\n"
        "    class FakeXHR {\n"
        "      readyState = 0\n"
        "      status = 0\n"
        "      responseText = ''\n"
        "      onload: (() => void) | null = null\n"
        "      onerror: (() => void) | null = null\n"
        "      open(_method: string, url: string) { urls.push(url) }\n"
        "      setRequestHeader() {}\n"
        "      send() {\n"
        "        this.readyState = 4\n"
        "        this.status = 200\n"
        "        this.responseText = '{}'\n"
        "        this.onload?.()\n"
        "      }\n"
        "      abort() {}\n"
        "      getResponseHeader() { return null }\n"
        "      addEventListener() {}\n"
        "    }\n"
        "    vi.stubGlobal('XMLHttpRequest', FakeXHR)\n"
        "    const here = dirname(fileURLToPath(import.meta.url))\n"
        "    document.body.innerHTML = readFileSync("
        "join(here, 'built-block.html'), 'utf8')\n"
        "    await import('../../../static/frontend/assets/analytics.js')\n"
        "    for (let i = 0; i < 50 && urls.length === 0; i++) {\n"
        "      await new Promise((resolve) => setTimeout(resolve, 40))\n"
        "    }\n"
        "    const expected = process.env.QS_EXPECTED_ASSETS_PREFIX ?? ''\n"
        "    expect(urls.some((u) => u.startsWith(expected))).toBe(true)\n"
        "  })\n"
        "})\n"
    )
    execute_built_against(page_us, "https://us-assets.i.posthog.com")

    modules_path = project / "csp_project" / "settings" / "modules.py"
    modules_path.write_text(
        _analytics_modules_py(enabled=True, host="https://eu.i.posthog.com")
    )

    assert built_asset.read_bytes() == bundle_before
    assert "https://eu.i.posthog.com" in _booted_response_header(project)
    page_eu = _rendered_page(project)
    assert '"posthog_host": "https://eu.i.posthog.com"' in page_eu
    execute_built_against(page_eu, "https://eu-assets.i.posthog.com")


def test_removed_analytics_renders_no_block_and_shell_compiles(
    generated_project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Removing analytics wiring leaves a compiling shell with no block."""
    monkeypatch.setenv("POSTHOG_API_KEY", "test-posthog-key")
    project = _analytics_wired_project(generated_project, tmp_path)

    assert 'id="quickscale-analytics"' in _rendered_page(project)

    modules_path = project / "csp_project" / "settings" / "modules.py"
    modules_path.write_text(render_settings_modules_py({}))

    page_after_removal = _rendered_page(project)
    assert 'id="quickscale-analytics"' not in page_after_removal


def test_generated_local_media_keeps_img_src_same_origin(
    generated_project: Path,
) -> None:
    """The relative local default contributes no external image origin."""
    settings_source = _settings_source(generated_project)
    policy = _enforcing_policy(settings_source)
    booted = _booted_settings(generated_project)

    assert policy["img-src"] == [CSP.SELF, "data:"]
    assert booted["policy"]["img-src"] == [CSP.SELF, "data:"]
    assert booted["public_media_url"] is None
    assert booted["media_url"] == "/media/"
    assert "MEDIA_CSP_ORIGINS = media_csp_img_sources(" in settings_source
    assert settings_source.index("globals().update(MODULE_SETTINGS)") < (
        settings_source.index("SECURE_CSP = {")
    )


def test_generated_relative_media_keeps_the_image_policy_same_origin(
    generated_project: Path, tmp_path: Path
) -> None:
    """A relative managed MEDIA_URL adds no cross-origin image source."""
    project = _storage_wired_project(
        generated_project,
        tmp_path,
        backend="local",
        media_url="/media/",
        public_base_url="",
    )
    booted = _booted_settings(project)

    assert booted["public_media_url"] == ""
    assert booted["policy"]["img-src"] == [CSP.SELF, "data:"]


def test_generated_cloud_media_origin_reaches_the_image_policy(
    generated_project: Path, tmp_path: Path
) -> None:
    """Storage's projected public base reaches the enforcing image policy."""
    public_base_url = "https://cdn.example.com/media"
    project = _storage_wired_project(
        generated_project,
        tmp_path,
        media_url="/media/",
        public_base_url=public_base_url,
    )
    booted = _booted_settings(project, asset=True)

    assert booted["public_media_url"] == public_base_url
    assert booted["policy"]["img-src"] == [
        CSP.SELF,
        "data:",
        "https://cdn.example.com",
    ]
    parsed = urlsplit(str(booted["asset_url"]))
    asset_origin = f"{parsed.scheme}://{parsed.netloc}"
    assert asset_origin == "https://cdn.example.com"
    assert asset_origin in booted["policy"]["img-src"]


def test_generated_cloud_media_base_keeps_query_and_fragment(
    generated_project: Path, tmp_path: Path
) -> None:
    """A public media base's query and fragment survive into the asset URL."""
    public_base_url = "https://cdn.example.com/media?build=1#release"
    project = _storage_wired_project(
        generated_project,
        tmp_path,
        media_url="/media/",
        public_base_url=public_base_url,
    )
    booted = _booted_settings(project, asset=True)

    assert booted["public_media_url"] == public_base_url
    assert booted["policy"]["img-src"] == [
        CSP.SELF,
        "data:",
        "https://cdn.example.com",
    ]
    assert booted["asset_url"] == (
        "https://cdn.example.com/media/blog/uploads/hero.png?build=1#release"
    )


def test_generated_invalid_media_fallback_is_ignored(
    generated_project: Path, tmp_path: Path
) -> None:
    """An invalid absolute MEDIA_URL fallback does not block generated startup."""
    project = _storage_wired_project(
        generated_project,
        tmp_path,
        backend="local",
        media_url="https://cdn.example.com:65536/media/",
        public_base_url="",
    )
    booted = _booted_settings(project)

    assert booted["public_media_url"] == ""
    assert booted["policy"]["img-src"] == [CSP.SELF, "data:"]


def test_generated_absolute_media_url_origin_reaches_the_image_policy(
    generated_project: Path, tmp_path: Path
) -> None:
    """An absolute MEDIA_URL fallback contributes its exact origin."""
    media_url = "https://media.example.com/uploads/"
    project = _storage_wired_project(
        generated_project,
        tmp_path,
        backend="local",
        media_url=media_url,
        public_base_url="",
    )
    booted = _booted_settings(project, asset=True)

    assert booted["public_media_url"] == ""
    assert booted["policy"]["img-src"] == [
        CSP.SELF,
        "data:",
        "https://media.example.com",
    ]
    parsed = urlsplit(str(booted["asset_url"]))
    asset_origin = f"{parsed.scheme}://{parsed.netloc}"
    assert asset_origin == "https://media.example.com"
    assert asset_origin in booted["policy"]["img-src"]
    assert booted["check_ids"] == []


def test_generated_absolute_media_fallback_keeps_query_and_fragment(
    generated_project: Path, tmp_path: Path
) -> None:
    """The authored fallback survives while Django's MEDIA_URL stays valid."""
    media_url = "https://media.example.com/uploads?x=1#f"
    project = _storage_wired_project(
        generated_project,
        tmp_path,
        backend="local",
        media_url=media_url,
        public_base_url="",
    )
    booted = _booted_settings(project, asset=True)

    assert booted["media_url"] == "https://media.example.com/uploads/"
    assert booted["media_url_suffix"] == "?x=1#f"
    assert booted["asset_url"] == (
        "https://media.example.com/uploads/blog/uploads/hero.png?x=1#f"
    )
    assert booted["check_ids"] == []
    assert booted["policy"]["img-src"] == [
        CSP.SELF,
        "data:",
        "https://media.example.com",
    ]


def test_generated_analytics_origins_reach_script_and_connect(
    generated_project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The configured EU host derives both exact origins into both directives."""
    monkeypatch.setenv("POSTHOG_API_KEY", "test-posthog-key")
    project = _analytics_wired_project(generated_project, tmp_path)
    settings_source = _settings_source(project)
    booted = _booted_settings(project)

    assert 'globals().get("POSTHOG_CSP_ORIGINS", ())' in settings_source
    assert "from quickscale_modules_analytics" not in settings_source
    origins = [
        "https://eu.i.posthog.com",
        "https://eu-assets.i.posthog.com",
    ]
    assert booted["policy"]["connect-src"] == [CSP.SELF, *origins]
    assert booted["policy"]["script-src"][-2:] == origins
    assert booted["policy"]["script-src"][0] == CSP.SELF
    assert set(theme_bootstrap_csp_sources()) <= set(booted["policy"]["script-src"])
    rendered_header = build_policy(booted["policy"])
    for directive in ("script-src", "connect-src"):
        rendered_directive = rendered_header.split(f"{directive} ", 1)[1].split(";", 1)[
            0
        ]
        for origin in origins:
            assert origin in rendered_directive


@pytest.mark.parametrize(
    ("host", "enabled", "expected"),
    [
        (
            "https://us.i.posthog.com",
            True,
            ["https://us.i.posthog.com", "https://us-assets.i.posthog.com"],
        ),
        (
            "https://eu.i.posthog.com",
            True,
            ["https://eu.i.posthog.com", "https://eu-assets.i.posthog.com"],
        ),
        ("https://posthog.example.com", True, ["https://posthog.example.com"]),
        ("https://portal.example.com", True, ["https://portal.example.com"]),
        ("https://eu.i.posthog.com", False, []),
    ],
)
def test_served_csp_header_carries_the_derived_origins(
    generated_project: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    host: str,
    enabled: bool,
    expected: list[str],
) -> None:
    """The enforcing response header itself carries each shape's origins."""
    monkeypatch.setenv("POSTHOG_API_KEY", "test-posthog-key")
    project = _analytics_wired_project(
        generated_project, tmp_path, enabled=enabled, host=host
    )

    header = _booted_response_header(project)
    directives = {
        part.strip().split(" ", 1)[0]: part.strip()
        for part in header.split(";")
        if part.strip()
    }
    for directive in ("script-src", "connect-src"):
        for origin in expected:
            assert origin in directives[directive]
        if not expected:
            assert "posthog" not in directives[directive]


def test_served_csp_header_without_analytics_has_no_posthog_origins(
    generated_project: Path,
) -> None:
    """Absent analytics serves the unchanged policy with no PostHog origins."""
    header = _booted_response_header(generated_project)

    assert "posthog" not in header


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        (
            "https://us.i.posthog.com",
            ["https://us.i.posthog.com", "https://us-assets.i.posthog.com"],
        ),
        ("https://posthog.example.com", ["https://posthog.example.com"]),
        ("https://portal.example.com", ["https://portal.example.com"]),
    ],
)
def test_generated_analytics_origins_follow_each_host_shape(
    generated_project: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    host: str,
    expected: list[str],
) -> None:
    """US, self-hosted and proxy hosts derive their exact served origins."""
    monkeypatch.setenv("POSTHOG_API_KEY", "test-posthog-key")
    project = _analytics_wired_project(generated_project, tmp_path, host=host)
    booted = _booted_settings(project)

    assert booted["policy"]["connect-src"] == [CSP.SELF, *expected]
    assert booted["policy"]["script-src"][-len(expected) :] == expected


def test_generated_disabled_analytics_adds_no_origins(
    generated_project: Path, tmp_path: Path
) -> None:
    """Installed-but-disabled analytics permits no PostHog origins."""
    project = _analytics_wired_project(generated_project, tmp_path, enabled=False)
    booted = _booted_settings(project)

    assert booted["policy"]["connect-src"] == [CSP.SELF]
    assert not any("posthog" in source for source in booted["policy"]["script-src"])


def test_generated_blank_analytics_host_boots_without_origins(
    generated_project: Path, tmp_path: Path
) -> None:
    """A blank host imports cleanly at settings time and adds no origins.

    Live startup refuses the blank host (the E004 check is unit-tested with
    the analytics suite); the credential-free image build must still import
    these settings, so the derivation yields nothing instead of raising.
    This control imports the generated settings module directly, which is
    all ``collectstatic`` needs from it before its check-skipping mode runs.
    """
    project = _analytics_wired_project(generated_project, tmp_path)
    _blank_analytics_host_wiring(project)

    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json\n"
            "from csp_project.settings import base\n"
            "print(json.dumps(base.SECURE_CSP))\n",
        ],
        cwd=project,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    policy = json.loads(completed.stdout)

    assert policy["connect-src"] == [CSP.SELF]
    assert not any("posthog" in source for source in policy["script-src"])


def test_blank_analytics_host_collectstatic_passes_but_serving_refuses(
    generated_project: Path, tmp_path: Path
) -> None:
    """Paired image/serving controls on the same hostless wiring.

    The credential-free build imports settings and collects static under
    ``QS_SKIP_MODULE_CHECKS=all``; real serving startup then refuses the
    blank host even when the retired ``POSTHOG_HOST`` env var is set,
    because the host now comes only from quickscale.yml.
    """
    project = _analytics_wired_project(generated_project, tmp_path)
    _blank_analytics_host_wiring(project)
    (project / "logs").mkdir(exist_ok=True)

    build_env = {
        **os.environ,
        "QS_SKIP_MODULE_CHECKS": "all",
    }
    build_env.pop("POSTHOG_API_KEY", None)
    build_env.pop("POSTHOG_HOST", None)
    # Ambient pytest-django settings from sibling suites must not leak in.
    build_env.pop("DJANGO_SETTINGS_MODULE", None)
    collected = subprocess.run(
        [sys.executable, "manage.py", "collectstatic", "--noinput"],
        cwd=project,
        env=build_env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert collected.returncode == 0, collected.stderr[-2000:]

    serving_env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "csp_project.settings.base",
        "POSTHOG_HOST": "https://eu.i.posthog.com",
    }
    serving_env.pop("QS_SKIP_MODULE_CHECKS", None)
    serving_env.pop("POSTHOG_API_KEY", None)
    serving = subprocess.run(
        [sys.executable, "-c", "import django\ndjango.setup()\n"],
        cwd=project,
        env=serving_env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert serving.returncode != 0
    assert "QS_ANALYTICS_POSTHOG_HOST" in serving.stderr


def test_generated_absent_analytics_keeps_the_policy_unchanged(
    generated_project: Path,
) -> None:
    """Without analytics wiring the composition is inert and import-free."""
    settings_source = _settings_source(generated_project)
    policy = _enforcing_policy(settings_source)

    assert "*POSTHOG_CSP_ORIGINS" in settings_source
    assert policy["connect-src"] == [CSP.SELF]
    assert policy["script-src"] == [CSP.SELF, *theme_bootstrap_csp_sources()]


def _posthog_csp_step():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "posthog-csp-from-configured-host"
    )


def _adoption_outcomes(
    tmp_path: Path,
    base_text: str,
    *,
    include_helper: bool = True,
    include_browser_block: bool = True,
) -> list[str]:
    from quickscale_core.contracts.adoption_checks import check_contract_content

    project = tmp_path / "adopt_project"
    settings_dir = project / "csp_project" / "settings"
    settings_dir.mkdir(parents=True)
    (settings_dir / "base.py").write_text(base_text)
    templates_dir = project / "templates"
    templates_dir.mkdir(parents=True)
    (templates_dir / "base.html").write_text(
        '{% qs_public_config %}\n<script type="module" src="analytics.js"></script>\n'
        if include_browser_block
        else '<script type="module" src="analytics.js"></script>\n'
    )
    if include_helper:
        helper_dir = (
            project / "modules" / "analytics" / "src" / "quickscale_modules_analytics"
        )
        helper_dir.mkdir(parents=True)
        source = (
            Path(__file__).resolve().parents[2]
            / "quickscale_modules"
            / "analytics"
            / "src"
            / "quickscale_modules_analytics"
            / "_csp.py"
        )
        (helper_dir / "_csp.py").write_text(source.read_text())
    results = check_contract_content(
        _posthog_csp_step(),
        project,
        package="csp_project",
        installed_modules={"analytics"},
    )
    return [result.outcome for result in results]


def test_posthog_adoption_check_passes_on_the_generated_composition(
    generated_project: Path, tmp_path: Path
) -> None:
    """The declared step verifies binding, both spreads and the helper."""
    from quickscale_core.contracts.adoption_checks import CHECK_PASSED

    outcomes = _adoption_outcomes(tmp_path, _settings_source(generated_project))

    assert outcomes and set(outcomes) == {CHECK_PASSED}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda text: text.replace("    *POSTHOG_CSP_ORIGINS,\n", ""),
        lambda text: text.replace(
            "_CONNECT_SRC = [CSP.SELF, *POSTHOG_CSP_ORIGINS]",
            "_CONNECT_SRC = [CSP.SELF]",
        ),
        lambda text: text.replace(
            "_SCRIPT_SRC = [",
            "# _SCRIPT_SRC = [",
        ).replace(
            "_CONNECT_SRC = [CSP.SELF, *POSTHOG_CSP_ORIGINS]",
            "# _CONNECT_SRC = [CSP.SELF, *POSTHOG_CSP_ORIGINS]",
        ),
        lambda text: text.replace("    *POSTHOG_CSP_ORIGINS,\n", "").replace(
            '"img-src": [CSP.SELF, "data:", *MEDIA_CSP_ORIGINS],',
            '"img-src": [CSP.SELF, "data:", *MEDIA_CSP_ORIGINS, *POSTHOG_CSP_ORIGINS],',
        ),
        lambda text: text.replace(
            'SECURE_CSP["connect-src"] = _CONNECT_SRC',
            'SECURE_CSP["connect-src"] = [CSP.SELF]',
        ).replace(
            '"img-src": [CSP.SELF, "data:", *MEDIA_CSP_ORIGINS],',
            '"img-src": [CSP.SELF, "data:", *MEDIA_CSP_ORIGINS, *_CONNECT_SRC],',
        ),
    ],
)
def test_posthog_adoption_check_fails_when_a_directive_spread_is_missing(
    generated_project: Path, tmp_path: Path, mutate
) -> None:
    """Binding alone does not adopt: each directive spread is required."""
    from quickscale_core.contracts.adoption_checks import CHECK_FAILED

    outcomes = _adoption_outcomes(tmp_path, mutate(_settings_source(generated_project)))

    assert CHECK_FAILED in outcomes


def test_posthog_adoption_check_tolerates_unrelated_csp_customizations(
    generated_project: Path, tmp_path: Path
) -> None:
    """Narrowed frame-src and reordered font/connect still adopt."""
    from quickscale_core.contracts.adoption_checks import CHECK_PASSED

    text = _settings_source(generated_project)
    narrowed = text.replace(
        '"frame-src": [CSP.SELF, "https://www.youtube.com", "https://www.tiktok.com"],',
        '"frame-src": [CSP.SELF, "https://www.youtube.com"],',
    )
    assert narrowed != text
    reordered = narrowed.replace(
        '    "img-src": [CSP.SELF, "data:", *MEDIA_CSP_ORIGINS],\n    "font-src": [CSP.SELF],',
        '    "font-src": [CSP.SELF],\n    "img-src": [CSP.SELF, "data:", *MEDIA_CSP_ORIGINS],',
    )
    assert reordered != narrowed

    outcomes = _adoption_outcomes(tmp_path, reordered)

    assert outcomes and set(outcomes) == {CHECK_PASSED}


def test_posthog_adoption_check_fails_without_the_browser_block(
    generated_project: Path, tmp_path: Path
) -> None:
    """A settings-complete project without the JSON block stays outstanding."""
    from quickscale_core.contracts.adoption_checks import CHECK_FAILED

    outcomes = _adoption_outcomes(
        tmp_path,
        _settings_source(generated_project),
        include_browser_block=False,
    )

    assert CHECK_FAILED in outcomes


def test_posthog_adoption_check_fails_without_the_embedded_helper(
    generated_project: Path, tmp_path: Path
) -> None:
    """A stale embedded analytics copy without the helper stays outstanding."""
    from quickscale_core.contracts.adoption_checks import CHECK_FAILED

    outcomes = _adoption_outcomes(
        tmp_path, _settings_source(generated_project), include_helper=False
    )

    assert CHECK_FAILED in outcomes


def test_local_development_keeps_the_policy_report_only(
    generated_project: Path,
) -> None:
    """DEBUG downgrades the same policy to Report-Only for the Vite preamble."""
    local_source = _local_settings_source(generated_project)

    assert "DEBUG = True" in local_source
    assert "SECURE_CSP_REPORT_ONLY = CSP_POLICY" in local_source
    assert "SECURE_CSP = {}" in local_source


def test_social_gallery_frames_are_allowed(generated_project: Path) -> None:
    """The shipped social gallery's provider frames survive enforcement."""
    policy = _enforcing_policy(_settings_source(generated_project))
    frame_src = policy["frame-src"]

    assert "https://www.youtube.com" in frame_src
    assert "https://www.tiktok.com" in frame_src

    embeds = (generated_project / "templates" / "social" / "embeds.html").read_text()
    assert 'src="{{ embed.embed_url }}"' in embeds


def test_an_injected_inline_script_has_no_allowed_hash(
    generated_project: Path,
) -> None:
    """The enforcing policy blocks every inline script but the bootstrap."""

    policy = _enforcing_policy(_settings_source(generated_project))
    script_src = policy["script-src"]

    assert script_src[0] == CSP.SELF
    assert len(script_src) == 2, (
        "script-src must name only 'self' and the one fixed bootstrap hash"
    )
    assert set(script_src[1:]) == set(theme_bootstrap_csp_sources())
    assert not any("'unsafe-inline'" in source for source in script_src)
    assert not any("'unsafe-eval'" in source for source in script_src)
    assert not any(source.startswith("'nonce-") for source in script_src)

    injected_body = "window.__injected = true"
    injected_digest = base64.b64encode(
        hashlib.sha256(injected_body.encode("utf-8")).digest()
    ).decode()
    assert f"'sha256-{injected_digest}'" not in script_src

    rendered = build_policy(policy)
    script_directive = rendered.split("script-src ", 1)[1].split(";", 1)[0]
    assert "'unsafe-inline'" not in script_directive
    assert "'unsafe-eval'" not in script_directive


def test_seo_head_bootstrap_hash_is_allowed(generated_project: Path) -> None:
    """SEO pages emit the kit bootstrap; its hash must be allowed too."""
    policy = _enforcing_policy(_settings_source(generated_project))

    assert set(theme_bootstrap_csp_sources()) <= set(policy["script-src"])


def test_base_shell_allows_its_only_inline_script_by_hash(
    generated_project: Path,
) -> None:
    """The shell's bootstrap is the kit's script and is allowed by its hash."""
    base_html = (generated_project / "templates" / "base.html").read_text()
    policy = _enforcing_policy(_settings_source(generated_project))

    assert "{% qs_shell_head %}" in base_html
    assert THEME_BOOTSTRAP_SCRIPT not in base_html
    assert policy["script-src"] == [CSP.SELF, *theme_bootstrap_csp_sources()]
    assert theme_bootstrap_hash() == theme_bootstrap_csp_sources()[0].strip("'")
    assert (
        "'sha256-0HyFNArB96mwiI1WNhI+pC0W0FUeLqEPSJZCHJVO4Z4='"
        not in policy["script-src"]
    )

    shell_head = (
        Path(quickscale_ui.__file__).resolve().parent
        / "templates"
        / "qs_ui"
        / "shell_head.html"
    ).read_text()
    assert "{{ theme_bootstrap_script }}" in shell_head
    assert "{% static 'quickscale_ui/js/qs-errors.js' %}" in shell_head
    assert "quickscale_ui/js/qs-csrf.js" not in base_html
    assert "<style" not in base_html
    assert not re.search(r'\sstyle="', base_html)


def test_changed_shell_bootstrap_is_not_allowed() -> None:
    """Changing the fixed bootstrap text moves its digest out of the policy."""
    mutated = THEME_BOOTSTRAP_SCRIPT.replace('"qs-theme"', '"theme-storage"')
    assert mutated != THEME_BOOTSTRAP_SCRIPT

    digest = base64.b64encode(hashlib.sha256(mutated.encode("utf-8")).digest()).decode()
    assert f"'sha256-{digest}'" not in theme_bootstrap_csp_sources()


def test_generated_shell_loads_the_failure_detector(generated_project: Path) -> None:
    """Every generated page loads the kit script and mounts its report view."""
    source = (generated_project / "templates" / "base.html").read_text()
    assert "{% qs_shell_head %}" in source

    shell_head = (
        Path(quickscale_ui.__file__).resolve().parent
        / "templates"
        / "qs_ui"
        / "shell_head.html"
    ).read_text()
    assert "quickscale_ui/js/qs-errors.js" in shell_head

    urls_source = (generated_project / "csp_project" / "urls.py").read_text()
    assert 'include("quickscale_ui.urls")' in urls_source


def test_server_shell_has_no_spa_seam(generated_project: Path) -> None:
    """The generated theme no longer ships the SPA document or its seam."""
    templates = generated_project / "templates"
    assert not (templates / "index.html").exists()

    html = "\n".join(path.read_text() for path in sorted(templates.rglob("*.html")))
    assert "quickscale_seam" not in html
    assert "seam_config_json" not in html
    assert "window.__QUICKSCALE__" not in html


def test_only_the_hashed_bootstrap_uses_an_inline_script(
    generated_project: Path,
) -> None:
    """No generated template adds an executable inline script without a hash."""
    allowed_non_executable_types = (
        'type="application/json"',
        'type="application/ld+json"',
    )
    unexpected: list[str] = []

    for template_path in sorted((generated_project / "templates").rglob("*.html")):
        source = template_path.read_text()
        for match in SCRIPT_ELEMENT.finditer(source):
            attributes = match.group("attrs")
            if "src=" in attributes:
                continue
            if any(marker in attributes for marker in allowed_non_executable_types):
                continue
            unexpected.append(str(template_path.relative_to(generated_project)))

    assert not unexpected, (
        "executable inline scripts without an allowlisted hash: "
        + ", ".join(unexpected)
    )


def _csp_report_only_step():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa377b-strict-csp-report-only-v3"
    )


def _csp_enforcing_step():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa377c-strict-csp-enforcing"
    )


def _csp_enforcing_step_v2():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa377c1-strict-csp-enforcing-alias"
    )


def _dark_mode_step():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa392b-dark-mode-shell-v2"
    )


def _media_csp_step():
    from quickscale_core.manifest import load_project_contract_vintage

    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa496-media-csp-origin"
    )


def test_media_origin_step_witnesses_the_img_src_use(
    generated_project: Path, tmp_path: Path
) -> None:
    """The adoption proof covers both the helper call and its img-src use."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    step = _media_csp_step()
    project = tmp_path / "media_csp_project"
    shutil.copytree(generated_project, project)

    assert failed_content_checks((step,), project, package="csp_project") == ()

    base_path = project / "csp_project" / "settings" / "base.py"
    base_path.write_text(
        base_path.read_text().replace(
            '"img-src": [CSP.SELF, "data:", *MEDIA_CSP_ORIGINS]',
            '"img-src": [CSP.SELF, "data:"]',
        )
    )
    failures = failed_content_checks((step,), project, package="csp_project")

    assert [failure.path for failure in failures] == ["csp_project/settings/base.py"]


def test_media_origin_step_requires_the_neutral_binding(
    generated_project: Path, tmp_path: Path
) -> None:
    """The adoption proof rejects a helper call without the neutral input."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    step = _media_csp_step()
    project = tmp_path / "media_binding_project"
    shutil.copytree(generated_project, project)
    assert failed_content_checks((step,), project, package="csp_project") == ()

    base_path = project / "csp_project" / "settings" / "base.py"
    base_path.write_text(
        base_path.read_text().replace(
            '    public_media_url=globals().get("PUBLIC_MEDIA_URL", ""),\n', ""
        )
    )
    failures = failed_content_checks((step,), project, package="csp_project")

    assert [failure.path for failure in failures] == ["csp_project/settings/base.py"]


def test_contract_step_witnesses_the_csp_shell(
    generated_project: Path, tmp_path: Path
) -> None:
    """The adoption proof covers the enforcing policy and the shell script."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    step = _csp_report_only_step()
    project = tmp_path / "contract_project"
    shutil.copytree(generated_project, project)

    assert failed_content_checks((step,), project, package="csp_project") == ()

    base_path = project / "csp_project" / "settings" / "base.py"
    base_path.write_text(base_path.read_text().replace("SECURE_CSP", "CSP_DISABLED"))
    failures = failed_content_checks((step,), project, package="csp_project")

    assert [failure.path for failure in failures] == ["csp_project/settings/base.py"]


def test_contract_step_rejects_the_pre_change_shell(tmp_path: Path) -> None:
    """A project that omits the kit CSRF script cannot record the step."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    project = tmp_path / "partial_project"
    package_settings = project / "csp_project" / "settings"
    (project / "templates").mkdir(parents=True)
    package_settings.mkdir(parents=True)

    (package_settings / "base.py").write_text("SECURE_CSP = {}\n", encoding="utf-8")
    (project / "templates" / "base.html").write_text(
        "<html><body>pre-change shell</body></html>\n", encoding="utf-8"
    )

    failures = failed_content_checks(
        (_csp_report_only_step(),), project, package="csp_project"
    )

    assert [failure.path for failure in failures] == ["templates/base.html"]


def test_enforcing_step_requires_the_enforcing_policy_and_dev_downgrade(
    generated_project: Path, tmp_path: Path
) -> None:
    """A project that keeps report-only base settings cannot record enforcement."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    step = _csp_enforcing_step()
    project = tmp_path / "enforcing_project"
    shutil.copytree(generated_project, project)
    base_path = project / "csp_project" / "settings" / "base.py"
    local_path = project / "csp_project" / "settings" / "local.py"

    assert failed_content_checks((step,), project, package="csp_project") == ()

    base_path.write_text(
        base_path.read_text().replace("SECURE_CSP = {", "SECURE_CSP_REPORT_ONLY = {", 1)
    )
    local_path.write_text(
        local_path.read_text().replace(
            "SECURE_CSP_REPORT_ONLY = CSP_POLICY  # noqa: F405\n", ""
        )
    )

    failures = failed_content_checks((step,), project, package="csp_project")

    assert [(failure.path, failure.reason) for failure in failures] == [
        ("csp_project/settings/base.py", "target does not contain the declared text"),
        (
            "csp_project/settings/local.py",
            "target does not contain the declared text",
        ),
    ]


def test_alias_step_requires_the_captured_policy(
    generated_project: Path, tmp_path: Path
) -> None:
    """A project that reassigns SECURE_CSP without the alias cannot record."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    step = _csp_enforcing_step_v2()
    project = tmp_path / "alias_project"
    shutil.copytree(generated_project, project)
    base_path = project / "csp_project" / "settings" / "base.py"
    local_path = project / "csp_project" / "settings" / "local.py"

    assert failed_content_checks((step,), project, package="csp_project") == ()

    base_path.write_text(base_path.read_text().replace("CSP_POLICY = SECURE_CSP\n", ""))
    local_path.write_text(
        local_path.read_text().replace(
            "SECURE_CSP_REPORT_ONLY = CSP_POLICY", "SECURE_CSP_REPORT_ONLY = SECURE_CSP"
        )
    )

    failures = failed_content_checks((step,), project, package="csp_project")

    assert [failure.path for failure in failures] == [
        "csp_project/settings/base.py",
        "csp_project/settings/local.py",
    ]


def test_dark_mode_step_witnesses_the_shell(
    generated_project: Path, tmp_path: Path
) -> None:
    """The adoption step covers the toggle and the single kit bootstrap."""
    from quickscale_core.contracts.adoption_checks import failed_content_checks

    step = _dark_mode_step()
    project = tmp_path / "dark_mode_project"
    shutil.copytree(generated_project, project)

    assert failed_content_checks((step,), project, package="csp_project") == ()

    base_path = project / "templates" / "base.html"
    original_base = base_path.read_text()
    base_path.write_text(original_base.replace("{% qs_theme_toggle %}", ""))
    failures = failed_content_checks((step,), project, package="csp_project")
    assert [failure.path for failure in failures] == ["templates/base.html"]

    base_path.write_text(original_base.replace("{% qs_shell_head %}", ""))
    failures = failed_content_checks((step,), project, package="csp_project")
    assert [failure.path for failure in failures] == ["templates/base.html"]

    base_path.write_text(original_base)
    settings_path = project / "csp_project" / "settings" / "base.py"
    settings_path.write_text(
        settings_path.read_text().replace(
            "*kit_csp_script_sources()",
            "'sha256-b5c8La061YJUMY5VggDD33axZNPhK6jQaZR0Ljj1B2o='",
        )
    )
    failures = failed_content_checks((step,), project, package="csp_project")
    assert [failure.path for failure in failures] == ["csp_project/settings/base.py"]
