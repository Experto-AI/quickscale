"""Contract checks for the kit's P10 failure-detection script.

The behavior is exercised in ``test_error_detection_browser.py``; these
assertions keep the default suite honest about the handlers and markers the
script must install.
"""

from __future__ import annotations

from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "quickscale_ui"
    / "static"
    / "quickscale_ui"
    / "js"
    / "qs-errors.js"
)


def source() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_script_registers_every_failure_source() -> None:
    text = source()
    for registration in (
        "window.addEventListener('error', handleJsError)",
        "window.addEventListener('unhandledrejection', handleRejection)",
        "doc.addEventListener('securitypolicyviolation', handleCspViolation)",
        "doc.addEventListener('htmx:responseError', handleHtmxFailure)",
        "doc.addEventListener('htmx:sendError', handleHtmxFailure)",
    ):
        assert registration in text


def test_script_shows_the_visible_failure_message() -> None:
    text = source()
    assert "Something went wrong, reload the page and try again." in text
    assert "region.setAttribute('role', 'alert')" in text


def test_script_marks_the_page_ready_after_installing() -> None:
    assert "doc.documentElement.setAttribute('data-qs-ready', '')" in source()


def test_script_reports_island_mount_failures_visibly() -> None:
    text = source()
    assert "element.setAttribute('data-state', 'error')" in text
    assert "data-qs-island-error" in text


def test_script_uses_the_report_endpoint() -> None:
    text = source()
    assert "data-qs-report-url" in text
    assert "DEFAULT_REPORT_URL = '/csp-report/'" in text
    assert "keepalive: true" in text


def test_script_sends_a_token_stripped_path() -> None:
    text = source()
    assert "path: redactedPath()" in text
    assert "window.location.pathname" in text
    assert "window.location.href" not in text
    assert "MAX_PATH_LENGTH = 500" in text
