"""Contract tests for the kit's htmx CSRF header script.

The kit ships no htmx bundle, so the browser suite raises the
``htmx:configRequest`` event htmx raises and posts with the headers it gets.
These tests pin the Django side of that contract under the kit test settings:
the ``X-CSRFToken`` header the script fills is accepted, and the same POST
without it is rejected.
"""

from __future__ import annotations

from pathlib import Path

from django.test import Client

from quickscale_ui import htmx

PACKAGE_ROOT = Path(htmx.__file__).resolve().parent
CSRF_SCRIPT = PACKAGE_ROOT / "static" / "quickscale_ui" / "js" / "qs-csrf.js"


def csrf_client() -> Client:
    """Return a client that enforces CSRF, unlike Django's default test client."""
    return Client(enforce_csrf_checks=True)


def test_htmx_post_with_the_kit_csrf_header_passes() -> None:
    """The header the kit script fills satisfies the CSRF middleware."""
    client = csrf_client()
    page = client.get("/csrf-page/")
    token = page.cookies["csrftoken"].value

    response = client.post(
        "/csrf-post/",
        headers={"X-CSRFToken": token, "HX-Request": "true"},
    )

    assert response.status_code == 200
    assert response.content == b"csrf-ok"


def test_htmx_post_without_the_csrf_header_is_rejected() -> None:
    """Rejecting control: the cookie alone is not a header, so the POST is 403."""
    client = csrf_client()
    client.get("/csrf-page/")

    response = client.post("/csrf-post/", headers={"HX-Request": "true"})

    assert response.status_code == 403


def test_kit_script_declares_the_cookie_and_header_contract() -> None:
    """The script names the event, the header and the safe methods it skips."""
    source = CSRF_SCRIPT.read_text(encoding="utf-8")

    for fragment in (
        "htmx:configRequest",
        "X-CSRFToken",
        "csrftoken",
        'meta[name="csrf-token"]',
        "'GET'",
        "'HEAD'",
        "'OPTIONS'",
        "'TRACE'",
    ):
        assert fragment in source
