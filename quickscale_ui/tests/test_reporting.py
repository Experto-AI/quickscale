"""Contract tests for the kit's browser failure-report endpoint."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from django.test import Client

from quickscale_ui import reporting

REPORT_URL = "/csp-report/"


@pytest.fixture
def client() -> Client:
    return Client()


def post(
    client: Client,
    payload: Any,
    content_type: str = "application/json",
) -> Any:
    return client.post(
        REPORT_URL,
        data=json.dumps(payload),
        content_type=content_type,
    )


def records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name == reporting.LOGGER_NAME]


def test_kit_report_is_recorded(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    payload = {"kind": "javascript-error", "message": "boom", "line": 7}
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(client, payload)
    assert response.status_code == 204
    assert response.content == b""
    assert response["Cache-Control"] == "no-store"
    captured = records(caplog)
    assert captured
    assert getattr(captured[-1], "qs_report") == payload


def test_legacy_csp_report_is_unwrapped(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    report = {"violated-directive": "script-src 'self'", "blocked-uri": "inline"}
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(
            client,
            {"csp-report": report},
            content_type="application/csp-report",
        )
    assert response.status_code == 204
    assert getattr(records(caplog)[-1], "qs_report") == report


def test_reporting_api_payload_is_recorded(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    entry = {"type": "csp-violation", "body": {"blockedURL": "inline"}}
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(
            client,
            [entry],
            content_type="application/reports+json",
        )
    assert response.status_code == 204
    assert getattr(records(caplog)[-1], "qs_report") == entry


def test_get_is_rejected(client: Client) -> None:
    response = client.get(REPORT_URL)
    assert response.status_code == 405


def test_unsupported_content_type_is_rejected(client: Client) -> None:
    response = client.post(REPORT_URL, data="report", content_type="text/plain")
    assert response.status_code == 415


def test_malformed_json_is_rejected(client: Client) -> None:
    response = client.post(REPORT_URL, data="{", content_type="application/json")
    assert response.status_code == 400


def test_integer_digit_limit_is_rejected(client: Client) -> None:
    payload = '{"kind": "javascript-error", "line": ' + "9" * 5000 + "}"
    response = client.post(
        REPORT_URL,
        data=payload,
        content_type="application/json",
    )
    assert response.status_code == 400


def test_kit_report_without_kind_is_rejected(client: Client) -> None:
    response = post(client, {"message": "boom"})
    assert response.status_code == 400


def test_legacy_report_without_the_csp_report_key_is_rejected(client: Client) -> None:
    response = post(
        client,
        {"violated-directive": "script-src 'self'"},
        content_type="application/csp-report",
    )
    assert response.status_code == 400


def test_reporting_api_entry_without_a_body_is_rejected(client: Client) -> None:
    response = post(
        client,
        [{"type": "csp-violation"}],
        content_type="application/reports+json",
    )
    assert response.status_code == 400


def test_empty_reporting_api_payload_is_rejected(client: Client) -> None:
    response = post(client, [], content_type="application/reports+json")
    assert response.status_code == 400


def test_oversized_report_is_rejected(client: Client) -> None:
    response = client.post(
        REPORT_URL,
        data=b"x" * (reporting.MAX_REPORT_BYTES + 1),
        content_type="application/json",
    )
    assert response.status_code == 413


def test_browser_report_needs_no_csrf_token() -> None:
    client = Client(enforce_csrf_checks=True)
    response = post(client, {"kind": "csp-violation", "message": "blocked"})
    assert response.status_code == 204


def test_csrf_enforcement_rejects_a_non_exempt_post() -> None:
    client = Client(enforce_csrf_checks=True)
    response = client.post("/htmx-invalid-form/")
    assert response.status_code == 403
