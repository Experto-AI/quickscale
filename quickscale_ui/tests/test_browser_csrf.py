"""Browser acceptance for the kit's CSRF header script.

Runs the real kit script under the kit test settings against a live server.
The kit ships no htmx bundle, so the test dispatches the ``htmx:configRequest``
event htmx raises and forwards the headers the script produced on a real POST.
The rejecting control sends the same POST with no header and gets Django's 403.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator
from wsgiref.simple_server import make_server

import pytest
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.handlers.wsgi import WSGIHandler
from django.test import override_settings
from playwright.sync_api import Browser, Page, sync_playwright
from quickscale_core.generator import ProjectGenerator

pytestmark = pytest.mark.browser


@dataclass(frozen=True)
class KitServer:
    """A WSGI server that serves the kit test project and its static files."""

    url: str


@pytest.fixture(scope="module")
def kit_server() -> Iterator[KitServer]:
    server = make_server(
        "127.0.0.1",
        0,
        StaticFilesHandler(WSGIHandler()),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield KitServer(url=f"http://127.0.0.1:{server.server_port}")
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.fixture(scope="module")
def browser() -> Browser:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


def open_page(server: KitServer, browser: Browser, path: str = "") -> Page:
    page = browser.new_page()
    page.goto(f"{server.url}/csrf-page/{path}")
    return page


def test_kit_script_enables_an_htmx_post(
    kit_server: KitServer, browser: Browser
) -> None:
    """The cookie-derived header satisfies Django CSRF on a real POST."""
    page = open_page(kit_server, browser)
    try:
        result = page.evaluate(
            """async () => {
                const hasMeta = Boolean(document.querySelector('meta[name="csrf-token"]'));
                const hasCsrfCookie = document.cookie
                    .split(';')
                    .map((entry) => entry.trim())
                    .some((entry) => entry.startsWith('csrftoken='));
                const detail = {headers: {}, verb: 'post'};
                document.body.dispatchEvent(new CustomEvent('htmx:configRequest', {
                    bubbles: true,
                    detail,
                }));
                const headers = {...detail.headers};
                const response = await fetch('/csrf-post/', {
                    method: 'POST',
                    headers,
                });
                return {
                    status: response.status,
                    header: headers['X-CSRFToken'] || null,
                    hasMeta,
                    hasCsrfCookie,
                };
            }"""
        )
        assert result["hasMeta"] is False
        assert result["hasCsrfCookie"] is True
        assert result["header"], "the kit script did not set X-CSRFToken"
        assert result["status"] == 200
    finally:
        page.close()


def test_post_without_the_script_header_is_rejected(
    kit_server: KitServer, browser: Browser
) -> None:
    """Rejecting control: the cookie alone does not satisfy a header-only POST."""
    page = open_page(kit_server, browser)
    try:
        status = page.evaluate(
            "async () => (await fetch('/csrf-post/', {method: 'POST'})).status"
        )
        assert status == 403
    finally:
        page.close()


def test_kit_script_skips_safe_requests(
    kit_server: KitServer, browser: Browser
) -> None:
    """A GET request carries no CSRF header."""
    page = open_page(kit_server, browser)
    try:
        headers = page.evaluate(
            """() => {
                const detail = {headers: {}, verb: 'get'};
                document.body.dispatchEvent(new CustomEvent('htmx:configRequest', {
                    bubbles: true,
                    detail,
                }));
                return detail.headers;
            }"""
        )
        assert headers == {}
    finally:
        page.close()


def test_kit_script_keeps_a_caller_supplied_header(
    kit_server: KitServer, browser: Browser
) -> None:
    """A caller's X-CSRFToken is not overwritten."""
    page = open_page(kit_server, browser)
    try:
        headers = page.evaluate(
            """() => {
                const detail = {headers: {'X-CSRFToken': 'caller-token'}, verb: 'post'};
                document.body.dispatchEvent(new CustomEvent('htmx:configRequest', {
                    bubbles: true,
                    detail,
                }));
                return detail.headers;
            }"""
        )
        assert headers["X-CSRFToken"] == "caller-token"
    finally:
        page.close()


@override_settings(CSRF_COOKIE_HTTPONLY=True)
def test_kit_script_prefers_the_injected_meta_token(
    kit_server: KitServer, browser: Browser
) -> None:
    """The page's meta token wins when the CSRF cookie is HttpOnly."""
    page = open_page(kit_server, browser, "?meta=1")
    try:
        result = page.evaluate(
            """async () => {
                const hasCookie = document.cookie
                    .split(';')
                    .map((entry) => entry.trim())
                    .some((entry) => entry.startsWith('csrftoken='));
                const detail = {headers: {}, verb: 'post'};
                document.body.dispatchEvent(new CustomEvent('htmx:configRequest', {
                    bubbles: true,
                    detail,
                }));
                const headers = {...detail.headers};
                const response = await fetch('/csrf-post/', {
                    method: 'POST',
                    headers,
                });
                const meta = document.querySelector('meta[name="csrf-token"]');
                return {
                    status: response.status,
                    header: headers['X-CSRFToken'] || null,
                    meta: meta ? meta.content : null,
                    hasCookie,
                };
            }"""
        )
        assert result["hasCookie"] is False
        assert result["meta"]
        assert result["header"] == result["meta"]
        assert result["status"] == 200
    finally:
        page.close()


@pytest.fixture(scope="module")
def generated_base(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Generate one starter project and serve its base from the test URLconf."""
    from tests import views

    previous = os.environ.get("QS_SKIP_POETRY_LOCK")
    os.environ["QS_SKIP_POETRY_LOCK"] = "1"
    try:
        project = tmp_path_factory.mktemp("generated_base") / "shell_project"
        ProjectGenerator(theme="showcase_react").generate("shell_project", project)
    finally:
        if previous is None:
            os.environ.pop("QS_SKIP_POETRY_LOCK", None)
        else:
            os.environ["QS_SKIP_POETRY_LOCK"] = previous
    views.GENERATED_SHELL_BASE = project / "templates" / "base.html"
    try:
        yield views.GENERATED_SHELL_BASE
    finally:
        views.GENERATED_SHELL_BASE = None


@override_settings(CSRF_COOKIE_HTTPONLY=True)
def test_generated_base_shell_token_enables_an_htmx_post(
    kit_server: KitServer, browser: Browser, generated_base: Path
) -> None:
    """The shell's meta token satisfies Django with the cookie HttpOnly."""
    page = browser.new_page()
    try:
        page.goto(f"{kit_server.url}/generated-shell/")
        result = page.evaluate(
            """async () => {
                const meta = document.querySelector('head meta[name="csrf-token"]');
                const hasCsrfCookie = document.cookie
                    .split(';')
                    .map((entry) => entry.trim())
                    .some((entry) => entry.startsWith('csrftoken='));
                const detail = {headers: {}, verb: 'post'};
                document.body.dispatchEvent(new CustomEvent('htmx:configRequest', {
                    bubbles: true,
                    detail,
                }));
                const headers = {...detail.headers};
                const response = await fetch('/csrf-post/', {
                    method: 'POST',
                    headers,
                });
                return {
                    status: response.status,
                    header: headers['X-CSRFToken'] || null,
                    meta: meta ? meta.content : null,
                    hasCsrfCookie,
                };
            }"""
        )
        assert result["hasCsrfCookie"] is False
        assert result["meta"], "the generated shell rendered no CSRF meta token"
        assert result["header"] == result["meta"]
        assert result["status"] == 200
    finally:
        page.close()
