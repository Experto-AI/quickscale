"""Contract tests for the design-system htmx rulebook (library slice).

One test per rule, each with a rejecting control: a 403's out-of-band message
shows, an expired session redirects the full page, and a fragment URL opened
directly returns the parent page.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.test import Client
from django.test.client import RequestFactory

from quickscale_ui import htmx
from quickscale_ui.testing import htmx_request

PACKAGE_ROOT = Path(htmx.__file__).resolve().parent
HTMX_SCRIPT = PACKAGE_ROOT / "static" / "quickscale_ui" / "js" / "qs-htmx.js"
HISTORY_VARY = "HX-Request, HX-History-Restore-Request"


@pytest.fixture
def client() -> Client:
    return Client()


def body(response: HttpResponse) -> str:
    return response.content.decode()


def test_completed_submit_answers_with_hx_redirect(client: Client) -> None:
    """Rule 1: a completing submit redirects with HX-Redirect, never Location."""
    response = htmx_request(client, "post", "/htmx-redirect/")
    assert response.status_code == 204
    assert response["HX-Redirect"] == "/htmx-page/"
    assert "Location" not in response
    assert "HX-Location" not in response


def test_no_content_response_holds_messages_for_the_next_page(
    client: Client,
) -> None:
    """Rule 2: a bodyless 204 cannot carry a message, so it waits."""
    response = htmx_request(client, "get", "/htmx-no-content/")
    assert response.status_code == 204
    assert response.content == b""
    page = client.get("/htmx-messages-page/")
    assert "Saved." in body(page)


def test_pending_messages_swap_out_of_band(client: Client) -> None:
    """Rule 2: pending messages attach as one OOB #qs-messages region."""
    response = htmx_request(client, "get", "/htmx-messages/")
    html = body(response)
    assert '<div id="row">row</div>' in html
    assert 'id="qs-messages"' in html
    assert 'hx-swap-oob="innerHTML"' in html
    assert "Saved." in html
    assert response["Vary"] == HISTORY_VARY


def test_history_restore_omits_the_oob_markup_and_varies(client: Client) -> None:
    """Rule 2: a restore response carries no OOB markup, and varies on restore."""
    response = htmx_request(client, "get", "/htmx-messages/", history_restore=True)
    html = body(response)
    assert '<div id="row">row</div>' in html
    assert "qs-messages" not in html
    assert response["Vary"] == HISTORY_VARY


def test_the_out_of_band_swap_consumes_the_messages(client: Client) -> None:
    """Rule 2: the attached messages are used, not repeated on the next page."""
    htmx_request(client, "get", "/htmx-messages/")
    page = client.get("/htmx-messages-page/")
    assert "Saved." not in body(page)


def test_hx_redirect_holds_messages_for_the_next_page(client: Client) -> None:
    """Rule 2 rejecting control: an HX-Redirect response carries no messages."""
    response = htmx_request(client, "get", "/htmx-redirect/")
    assert "qs-messages" not in body(response)
    page = client.get("/htmx-messages-page/")
    assert "Saved." in body(page)


def test_expired_session_redirects_the_full_page_to_login(client: Client) -> None:
    """Rule 3: an htmx login redirect becomes HX-Redirect with ?next=."""
    response = htmx_request(
        client,
        "get",
        "/htmx-protected/",
        current_url="http://testserver/app/page/",
    )
    assert response.status_code == 204
    assert response["HX-Redirect"] == (
        "/login/?next=http%3A%2F%2Ftestserver%2Fapp%2Fpage%2F"
    )
    assert "HX-Current-URL" in response["Vary"]


def test_expired_session_without_htmx_keeps_the_normal_redirect(
    client: Client,
) -> None:
    """Rule 3 rejecting control: a normal request gets the plain 302."""
    response = client.get("/htmx-protected/")
    assert response.status_code == 302
    assert response["Location"] == "/login/?next=/htmx-protected/"
    assert "HX-Redirect" not in response


def test_missing_current_url_is_rejected_for_a_login_redirect(
    client: Client,
) -> None:
    """Rule 3: without HX-Current-URL the middleware refuses to guess next."""
    response = htmx_request(client, "get", "/htmx-protected/")
    assert response.status_code == 400
    assert "HX-Current-URL" in body(response)
    assert "HX-Current-URL" in response["Vary"]


def test_htmx_403_sends_no_swap_and_a_permission_message(client: Client) -> None:
    """Rule 3: a 403 keeps the target and announces permission out-of-band."""
    response = htmx_request(client, "get", "/htmx-denied/")
    assert response.status_code == 403
    assert response["HX-Reswap"] == "none"
    assert response["HX-Push-Url"] == "false"
    html = body(response)
    assert 'hx-swap-oob="innerHTML"' in html
    assert "permission" in html


def test_history_restore_403_sends_the_permission_controls(
    client: Client,
) -> None:
    """Rule 3: the 403 contract applies to a history-restore request too."""
    response = htmx_request(client, "get", "/htmx-denied/", history_restore=True)
    assert response.status_code == 403
    assert response["HX-Reswap"] == "none"
    assert 'hx-swap-oob="innerHTML"' in body(response)
    assert "permission" in body(response)


def test_non_htmx_403_is_unchanged(client: Client) -> None:
    """Rule 3 rejecting control: a plain 403 carries no htmx controls."""
    response = client.get("/htmx-denied/")
    assert response.status_code == 403
    assert "HX-Reswap" not in response
    assert "HX-Push-Url" not in response
    assert "qs-messages" not in body(response)


def test_invalid_form_re_renders_the_fragment_with_422(client: Client) -> None:
    """Rule 4: an invalid htmx form submission answers 422 with the fragment."""
    response = htmx_request(client, "post", "/htmx-invalid-form/")
    assert response.status_code == 422
    assert body(response).strip() == "<p>invalid</p>"
    assert response["Vary"] == HISTORY_VARY


def test_invalid_form_without_htmx_re_renders_the_full_page(
    client: Client,
) -> None:
    """Rule 4 rejecting control: JS-off gets the whole page with 422."""
    response = client.post("/htmx-invalid-form/")
    assert response.status_code == 422
    assert "<html" in body(response)
    assert "<p>invalid</p>" in body(response)


def test_kit_script_declares_the_response_handling_table() -> None:
    """Rules 4 and 5: the kit script carries the exact response table."""
    source = HTMX_SCRIPT.read_text(encoding="utf-8")
    for entry in (
        "{ code: '204', swap: false }",
        "{ code: '[23]..', swap: true }",
        "{ code: '422', swap: true }",
        "{ code: '403', swap: true, ignoreTitle: true }",
        "{ code: '[45]..', swap: false, error: true }",
    ):
        assert entry in source


def test_kit_script_syncs_fragment_head_state() -> None:
    """Rule 6: the kit script applies a fragment's head state after a swap."""
    source = HTMX_SCRIPT.read_text(encoding="utf-8")
    for entry in (
        "data-qs-head",
        "htmx:afterSwap",
        "htmx:historyRestore",
        'link[rel="canonical"]',
        'meta[name="robots"]',
        "syncPageHead",
        "syncFormFromMarker",
        "selectedIndex === -1",
    ):
        assert entry in source


def test_server_error_passes_through_to_the_global_error_handler(
    client: Client,
) -> None:
    """Rule 5: the server leaves 5xx bodies to the global htmx error handler."""
    error_client = Client(raise_request_exception=False)
    response = htmx_request(error_client, "get", "/htmx-server-error/")
    assert response.status_code == 500
    assert "HX-Reswap" not in response


def test_htmx_request_gets_the_fragment(client: Client) -> None:
    """Rule 6: an htmx request to the page URL gets the partial."""
    response = htmx_request(client, "get", "/htmx-page/")
    assert body(response).strip() == "<p>page</p>"
    assert response["Vary"] == HISTORY_VARY


def test_normal_request_gets_the_full_page(client: Client) -> None:
    """Rule 6 rejecting control: a plain request gets the full page."""
    response = client.get("/htmx-page/")
    assert "<html" in body(response)
    assert "<p>page</p>" in body(response)
    assert response["Vary"] == HISTORY_VARY


def test_history_restore_gets_the_full_page(client: Client) -> None:
    """Rule 6: HX-History-Restore-Request always gets the full page."""
    response = htmx_request(client, "get", "/htmx-page/", history_restore=True)
    assert "<html" in body(response)
    assert "<p>page</p>" in body(response)
    assert response["Vary"] == HISTORY_VARY


def test_fragment_url_opened_directly_returns_the_parent_page(
    client: Client,
) -> None:
    """Rule 7: a non-htmx request to a fragment URL redirects to its page."""
    response = client.get("/htmx-fragment/")
    assert response.status_code == 302
    assert response["Location"] == "/htmx-page/"
    assert response["Vary"] == HISTORY_VARY


def test_fragment_url_htmx_request_returns_the_fragment(client: Client) -> None:
    """Rule 7: the fragment URL serves its fragment to htmx."""
    response = htmx_request(client, "get", "/htmx-fragment/")
    assert body(response).strip() == "<p>fragment</p>"
    assert response["Vary"] == HISTORY_VARY


def test_helper_fails_loudly_without_the_htmx_middleware() -> None:
    """A missing HtmxMiddleware is a configuration error, not a full page."""
    request = RequestFactory().get("/")
    with pytest.raises(ImproperlyConfigured, match="HtmxMiddleware"):
        htmx.fragment_response(request, "htmx/page.html", partial="page_content")
