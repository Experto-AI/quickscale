"""Browser checks for the kit's P10 failure-detection script.

The script is loaded directly, so these checks need no scratch build. Run them
from the repository root:

    poetry run pytest quickscale_ui/tests/test_error_detection_browser.py -m browser -q
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from playwright.sync_api import Page, Route, sync_playwright

from quickscale_ui.templatetags.qs_ui import qs_island

pytestmark = pytest.mark.browser

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "quickscale_ui"
    / "static"
    / "quickscale_ui"
    / "js"
    / "qs-errors.js"
)
ORIGIN = "http://testserver"
REPORT_URL = f"{ORIGIN}/csp-report/"
TEST_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self'"
)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


def new_page(
    browser, body: str = "", csp: str | None = None, path: str = "/page/"
) -> tuple[Page, list[dict]]:
    """Serve the test page from a real origin and capture report posts."""
    page_url = f"{ORIGIN}{path}"
    page = browser.new_page()
    captured: list[dict] = []
    html = (
        '<!doctype html><html data-qs-report-url="'
        + REPORT_URL
        + '"><body>'
        + body
        + "</body></html>"
    )
    document_headers = {"Content-Security-Policy": csp} if csp else {}

    def handle(route: Route) -> None:
        request = route.request
        if request.method == "POST" and request.url == REPORT_URL:
            captured.append(json.loads(request.post_data or "{}"))
            route.fulfill(status=204)
            return
        if request.method == "GET" and request.url == page_url:
            route.fulfill(
                status=200,
                content_type="text/html",
                body=html,
                headers=document_headers,
            )
            return
        route.fulfill(status=404)

    page.route(f"{ORIGIN}/**", handle)
    page.goto(page_url)
    return page, captured


def load_script(page: Page) -> None:
    page.add_script_tag(path=str(SCRIPT), type="module")
    page.wait_for_function(
        "() => document.documentElement.hasAttribute('data-qs-ready')"
    )


def wait_for_reports(page: Page, captured: list[dict], count: int = 1) -> list[dict]:
    for _ in range(100):
        if len(captured) >= count:
            return captured
        page.wait_for_timeout(20)
    raise AssertionError(f"expected {count} report(s), got {len(captured)}")


def test_script_marks_ready_without_reporting(browser) -> None:
    page, captured = new_page(browser, '<div id="page-marker">page</div>')
    try:
        assert (
            page.evaluate(
                "() => document.documentElement.hasAttribute('data-qs-ready')"
            )
            is False
        )
        assert captured == []
        load_script(page)
        assert captured == []
    finally:
        page.close()


def test_uncaught_error_is_reported(browser) -> None:
    page, captured = new_page(browser)
    try:
        load_script(page)
        page.evaluate("() => { try { throw new Error('caught'); } catch {} }")
        page.wait_for_timeout(100)
        assert captured == []
        page.evaluate("() => { setTimeout(() => { throw new Error('boom'); }, 0); }")
        report = wait_for_reports(page, captured)[0]
        assert report["kind"] == "javascript-error"
        assert "boom" in report["message"]
        assert report["path"] == "/page/"
        assert "url" not in report
    finally:
        page.close()


def test_report_carries_a_token_stripped_path(browser) -> None:
    token = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"
    page, captured = new_page(browser, path=f"/reset/key/{token}/?next=x")
    try:
        load_script(page)
        page.evaluate("() => { setTimeout(() => { throw new Error('boom'); }, 0); }")
        report = wait_for_reports(page, captured)[0]
        assert report["path"] == "/reset/key/<redacted>/"
        assert "url" not in report
        assert token not in json.dumps(report)
    finally:
        page.close()


def test_unhandled_rejection_is_reported(browser) -> None:
    page, captured = new_page(browser)
    try:
        load_script(page)
        page.evaluate("() => { Promise.reject(new Error('handled')).catch(() => {}); }")
        page.wait_for_timeout(100)
        assert captured == []
        page.evaluate(
            "() => { setTimeout(() => { Promise.reject(new Error('rejected')); }, 0); }"
        )
        report = wait_for_reports(page, captured)[0]
        assert report["kind"] == "unhandledrejection"
        assert "rejected" in report["message"]
    finally:
        page.close()


def test_csp_violation_is_reported(browser) -> None:
    page, captured = new_page(browser, csp=TEST_CSP)
    try:
        load_script(page)
        loaded = page.evaluate(
            """() => new Promise((resolve) => {
                const image = new Image();
                image.onload = () => resolve(true);
                image.onerror = () => resolve(false);
                image.src = 'data:image/gif;base64,'
                    + 'R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==';
                document.body.appendChild(image);
            })"""
        )
        assert loaded is True
        page.wait_for_timeout(100)
        assert captured == []
        page.evaluate(
            """() => {
                const image = new Image();
                image.src = 'http://blocked.example/pixel.png';
                document.body.appendChild(image);
            }"""
        )
        report = wait_for_reports(page, captured)[0]
        assert report["kind"] == "csp-violation"
        assert "img-src" in report["message"]
        assert "blocked.example" in report["target"]
    finally:
        page.close()


def test_htmx_network_failure_shows_the_message_and_reports(browser) -> None:
    page, captured = new_page(browser, '<div id="page-marker">page</div>')
    try:
        load_script(page)
        assert page.locator("#qs-failure").count() == 0
        page.evaluate(
            """() => document.dispatchEvent(new CustomEvent('htmx:sendError', {
                detail: {
                    xhr: {},
                    elt: document.getElementById('page-marker'),
                    target: document.getElementById('page-marker'),
                },
            }))"""
        )
        page.locator("#qs-failure").wait_for()
        assert page.locator("#qs-failure").get_attribute("role") == "alert"
        assert "Something went wrong, reload the page" in (
            page.locator("#qs-failure").text_content() or ""
        )
        report = wait_for_reports(page, captured)[0]
        assert report["kind"] == "htmx-error"
        assert report["status"] == 0
    finally:
        page.close()


def test_htmx_4xx_shows_the_message_without_replacing_the_page(browser) -> None:
    page, captured = new_page(browser, '<div id="page-marker">page</div>')
    try:
        load_script(page)
        page.evaluate(
            """() => document.dispatchEvent(new CustomEvent('htmx:responseError', {
                detail: {
                    xhr: {
                        status: 404,
                        statusText: 'Not Found',
                        responseText: '<h1>Not found</h1>',
                    },
                    target: document.getElementById('page-marker'),
                },
            }))"""
        )
        page.locator("#qs-failure").wait_for()
        assert page.locator("#page-marker").count() == 1
        report = wait_for_reports(page, captured)[0]
        assert report["kind"] == "htmx-error"
        assert report["status"] == 404
    finally:
        page.close()


def test_htmx_5xx_replaces_the_page_with_the_error_page(browser) -> None:
    page, captured = new_page(browser, '<div id="page-marker">page</div>')
    try:
        load_script(page)
        page.evaluate(
            """() => document.dispatchEvent(new CustomEvent('htmx:responseError', {
                detail: {
                    xhr: {
                        status: 500,
                        statusText: 'Server Error',
                        responseText:
                            '<!doctype html><html><body>'
                            + '<h1 id="server-error">Server error</h1>'
                            + '</body></html>',
                    },
                    target: document.body,
                },
            }))"""
        )
        report = wait_for_reports(page, captured)[0]
        assert report["kind"] == "htmx-error"
        assert report["status"] == 500
        page.wait_for_selector("#server-error")
        assert page.locator("#page-marker").count() == 0
        assert (
            page.evaluate(
                "() => document.documentElement.hasAttribute('data-qs-ready')"
            )
            is True
        )
        page.evaluate(
            "() => { setTimeout(() => { throw new Error('after replacement'); }, 0); }"
        )
        reports = wait_for_reports(page, captured, count=2)
        assert reports[1]["kind"] == "javascript-error"
        assert "after replacement" in reports[1]["message"]
    finally:
        page.close()


def test_island_tag_wrapper_shows_the_failure_state(browser) -> None:
    page, captured = new_page(browser, str(qs_island("qs-demo", {"plan": "pro"})))
    try:
        load_script(page)
        island = page.locator("qs-demo")
        assert island.get_attribute("data-qs-props") == '{"plan":"pro"}'
        assert island.get_attribute("x-ignore") == ""
        page.evaluate(
            """() => window.QuickScale.islandFailed(
                document.querySelector('qs-demo'), new Error('mount exploded'))"""
        )
        assert island.get_attribute("data-state") == "error"
        assert island.get_attribute("aria-busy") == "false"
        assert "Something went wrong, reload the page" in (island.text_content() or "")
        report = wait_for_reports(page, captured)[0]
        assert report["kind"] == "island-mount"
        assert report["target"] == "qs-demo"
    finally:
        page.close()


def test_island_mount_failure_shows_the_error_state(browser) -> None:
    page, captured = new_page(
        browser,
        '<qs-demo id="ok">ok</qs-demo><qs-demo id="broken">broken</qs-demo>',
    )
    try:
        load_script(page)
        page.evaluate(
            """() => window.QuickScale.islandFailed(
                document.getElementById('broken'), new Error('mount exploded'))"""
        )
        broken = page.locator("#broken")
        assert broken.get_attribute("data-state") == "error"
        assert broken.get_attribute("aria-busy") == "false"
        assert "Something went wrong, reload the page" in (broken.text_content() or "")
        assert page.locator("#ok").get_attribute("data-state") is None
        assert page.locator("#ok [data-qs-island-error]").count() == 0
        report = wait_for_reports(page, captured)[0]
        assert report["kind"] == "island-mount"
        assert "mount exploded" in report["message"]
        assert report["target"] == "qs-demo"
    finally:
        page.close()
