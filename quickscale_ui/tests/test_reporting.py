"""Contract tests for the kit's browser failure-report endpoint."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from django.core.cache import cache
from django.test import Client, RequestFactory

from quickscale_ui import reporting

REPORT_URL = "/csp-report/"
SAMPLE = "abcd-abcd-abcd-abcd-0000"
EMAIL = "person@example.com"
EXPECTED_JSON_DEPTH = 16


@pytest.fixture(autouse=True)
def clear_reporting_cache() -> None:
    cache.clear()
    yield
    cache.clear()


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


def expected_kit(**overrides: Any) -> dict[str, Any]:
    report: dict[str, Any] = {
        "kind": "",
        "path": "",
        "message": "",
        "source": "",
        "line": 0,
        "column": 0,
        "stack": "",
        "status": 0,
        "target": "",
        "userAgent": "",
    }
    report.update(overrides)
    return report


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
    assert getattr(captured[-1], "qs_report") == expected_kit(
        kind="javascript-error", message="boom", line=7
    )


def test_kit_report_normalizes_every_allowlisted_field(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    payload = {
        "kind": "island-mount",
        "path": "/dashboard/",
        "message": "mount failed",
        "source": "/static/app.js",
        "line": 12,
        "column": 4,
        "stack": "Error: mount failed",
        "status": 0,
        "target": "qs-demo",
        "userAgent": "Mozilla/5.0",
    }
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(client, payload)
    assert response.status_code == 204
    assert getattr(records(caplog)[-1], "qs_report") == expected_kit(**payload)


def test_kit_report_rejects_an_unknown_field(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    payload = {"kind": "javascript-error", EMAIL: SAMPLE, "note": "unclassified"}
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(client, payload)
    assert response.status_code == 400
    assert records(caplog) == []


def test_kit_report_strips_urls_and_redacts_tokens_and_emails(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    payload = {
        "kind": "javascript-error",
        "path": f"https://app.example.com/accounts/password/reset/key/{SAMPLE}/?next=x",
        "message": (
            "failed at https://app.example.com/invitations/"
            f"{SAMPLE}/accept/?token=shortsecret for {EMAIL}"
        ),
        "source": f"https://app.example.com/static/app.js?token={SAMPLE}",
        "stack": f"Error: reset {SAMPLE} for {EMAIL}",
        "target": f"/invitations/{SAMPLE}/accept/",
        "userAgent": "Mozilla/5.0",
    }
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(client, payload)
    assert response.status_code == 204
    report = getattr(records(caplog)[-1], "qs_report")
    assert report["path"] == "/accounts/password/reset/key/<redacted>/"
    assert SAMPLE not in json.dumps(report)
    assert "shortsecret" not in json.dumps(report)
    assert EMAIL not in json.dumps(report)
    assert "app.example.com" not in json.dumps(report)
    assert report["source"] == "/static/app.js?<redacted>"
    assert report["target"] == "/invitations/<redacted>/accept/"
    assert "<email>" in report["message"]
    assert "<redacted>" in report["stack"]


def test_kit_report_bounds_long_text(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    payload = {"kind": "javascript-error", "message": "x" * 5000}
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(client, payload)
    assert response.status_code == 204
    assert len(getattr(records(caplog)[-1], "qs_report")["message"]) == (
        reporting.MAX_MESSAGE_LENGTH
    )


def test_legacy_csp_report_is_sanitized(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    report = {
        "violated-directive": "script-src 'self'",
        "blocked-uri": f"/invitations/{SAMPLE}/accept/",
        "document-uri": f"https://app.example.com/page/?token={SAMPLE}",
        "unknown-field": "dropped",
    }
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(
            client,
            {"csp-report": report},
            content_type="application/csp-report",
        )
    assert response.status_code == 204
    captured = getattr(records(caplog)[-1], "qs_report")
    assert captured == {
        "violated-directive": "script-src 'self'",
        "blocked-uri": "/invitations/<redacted>/accept/",
        "document-uri": "/page/?<redacted>",
    }
    assert SAMPLE not in json.dumps(captured)


def test_reporting_api_payload_is_sanitized(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    entry = {
        "type": "csp-violation",
        "url": f"https://app.example.com/page/?token={SAMPLE}",
        "body": {
            "blockedURL": f"https://cdn.example.com/{SAMPLE}.png",
            "lineNumber": 3,
            "unknown": "dropped",
        },
    }
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(
            client,
            [entry],
            content_type="application/reports+json",
        )
    assert response.status_code == 204
    captured = getattr(records(caplog)[-1], "qs_report")
    assert captured == {
        "type": "csp-violation",
        "url": "/page/?<redacted>",
        "body": {
            "blockedURL": "/<redacted>.png",
            "lineNumber": 3,
        },
    }
    assert SAMPLE not in json.dumps(captured)


def test_reporting_api_entry_cap_bounds_the_logged_entries(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    entries = [
        {"type": "csp-violation", "body": {"blockedURL": "inline"}} for _ in range(25)
    ]
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(
            client,
            entries,
            content_type="application/reports+json",
        )
    assert response.status_code == 204
    captured = records(caplog)
    assert len(captured) == reporting.MAX_REPORTS_PER_REQUEST + 1
    assert captured[-1].getMessage() == (
        "QuickScale client failure: 15 additional reports dropped"
    )


def test_reporting_api_entries_past_the_cap_never_reach_normalization(
    client: Client,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    normalized: list[dict[str, Any]] = []
    original = reporting._sanitize_reporting_entry

    def _spy(entry: dict[str, Any]) -> dict[str, Any]:
        normalized.append(entry)
        return original(entry)

    monkeypatch.setattr(reporting, "_sanitize_reporting_entry", _spy)
    entries = [
        {
            "type": "csp-violation",
            "body": {"blockedURL": f"https://example.com/{index}"},
        }
        for index in range(reporting.MAX_REPORTS_PER_REQUEST + 5)
    ]
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(
            client,
            entries,
            content_type="application/reports+json",
        )
    assert response.status_code == 204
    assert normalized == entries[: reporting.MAX_REPORTS_PER_REQUEST]
    captured = records(caplog)
    assert len(captured) == reporting.MAX_REPORTS_PER_REQUEST + 1
    assert captured[-1].getMessage() == (
        "QuickScale client failure: 5 additional reports dropped"
    )


def test_reporting_api_invalid_entry_past_the_cap_is_rejected(
    client: Client,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    normalized: list[dict[str, Any]] = []
    original = reporting._sanitize_reporting_entry

    def _spy(entry: dict[str, Any]) -> dict[str, Any]:
        normalized.append(entry)
        return original(entry)

    monkeypatch.setattr(reporting, "_sanitize_reporting_entry", _spy)
    entries: list[dict[str, Any]] = [
        {"type": "csp-violation", "body": {"blockedURL": "inline"}}
        for _ in range(reporting.MAX_REPORTS_PER_REQUEST + 1)
    ]
    entries[-1] = {
        "type": "csp-violation",
        "body": {"blockedURL": ["https://example.com/"]},
    }
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(
            client,
            entries,
            content_type="application/reports+json",
        )
    assert response.status_code == 400
    assert records(caplog) == []
    assert normalized == []


def test_a_new_throttle_window_starts_a_fresh_count(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = {"now": 1_000.0}
    monkeypatch.setattr(reporting.time, "time", lambda: clock["now"])
    payload = {"kind": "javascript-error"}
    for _ in range(reporting.REPORT_RATE_LIMIT):
        assert post(client, payload).status_code == 204
    assert post(client, payload).status_code == 429

    clock["now"] += reporting.REPORT_RATE_WINDOW_SECONDS
    assert post(client, payload).status_code == 204


def test_the_throttle_key_rotates_each_window() -> None:
    request = RequestFactory().post(REPORT_URL)
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    first = reporting._throttle_key(request, 0.0)
    second = reporting._throttle_key(
        request, float(reporting.REPORT_RATE_WINDOW_SECONDS)
    )
    assert first != second


def test_a_malformed_url_does_not_break_the_endpoint(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    payload = {"kind": "javascript-error", "source": "https://["}
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(client, payload)
    assert response.status_code == 204
    assert getattr(records(caplog)[-1], "qs_report")["source"] == "<redacted>"


def test_an_out_of_range_number_is_bounded(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    response = post(client, {"kind": "javascript-error", "line": 1e309})
    assert response.status_code == 204
    assert getattr(records(caplog)[-1], "qs_report")["line"] == 0


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity"])
def test_nonstandard_numeric_extensions_are_bounded(
    client: Client,
    caplog: pytest.LogCaptureFixture,
    literal: str,
) -> None:
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = client.post(
            REPORT_URL,
            data='{"kind": "javascript-error", "line": ' + literal + "}",
            content_type="application/json",
        )
    assert response.status_code == 204
    assert getattr(records(caplog)[-1], "qs_report")["line"] == 0


def test_the_report_rate_limit_answers_429(client: Client) -> None:
    payload = {"kind": "javascript-error"}
    for _ in range(reporting.REPORT_RATE_LIMIT):
        assert post(client, payload).status_code == 204
    throttled = post(client, payload)
    assert throttled.status_code == 429
    assert throttled["Retry-After"] == str(reporting.REPORT_RATE_WINDOW_SECONDS)
    assert throttled["Cache-Control"] == "no-store"


def test_the_throttle_keys_each_forwarded_client_separately(
    client: Client, settings: Any
) -> None:
    settings.USE_X_FORWARDED_FOR = True
    settings.TRUSTED_PROXY_COUNT = 1
    payload = {"kind": "javascript-error"}
    for _ in range(reporting.REPORT_RATE_LIMIT):
        assert post(client, payload).status_code == 204
    assert post(client, payload).status_code == 429
    other = client.post(
        REPORT_URL,
        data=json.dumps(payload),
        content_type="application/json",
        HTTP_X_FORWARDED_FOR="203.0.113.9",
    )
    assert other.status_code == 204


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


def test_non_utf8_report_is_rejected(client: Client) -> None:
    response = client.post(
        REPORT_URL,
        data=b'{"kind": "javascript-error", "message": "\xff"}',
        content_type="application/json",
    )
    assert response.status_code == 400


def test_parser_depth_constant_matches_the_documented_limit() -> None:
    assert reporting.MAX_JSON_DEPTH == EXPECTED_JSON_DEPTH


def test_deeply_nested_report_is_rejected(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    depth = EXPECTED_JSON_DEPTH + 1
    payload = (
        '{"kind": "javascript-error", "message": ' + "[" * depth + "]" * depth + "}"
    )
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = client.post(
            REPORT_URL, data=payload, content_type="application/json"
        )
    assert response.status_code == 400
    assert records(caplog) == []


@pytest.mark.parametrize(
    ("content_type", "payload"),
    [
        pytest.param(
            "application/json",
            {"kind": "javascript-error", "message": {"nested": "value"}},
            id="kit-text-field",
        ),
        pytest.param(
            "application/json",
            {"kind": "javascript-error", "line": [1, 2]},
            id="kit-int-field",
        ),
        pytest.param(
            "application/csp-report",
            {"csp-report": {"document-uri": {"nested": True}}},
            id="csp-field",
        ),
        pytest.param(
            "application/reports+json",
            [
                {
                    "type": "csp-violation",
                    "body": {"blockedURL": ["https://example.com/"]},
                }
            ],
            id="reporting-api-body-field",
        ),
        pytest.param(
            "application/reports+json",
            [{"type": "csp-violation", "url": {"nested": True}, "body": {}}],
            id="reporting-api-entry-field",
        ),
    ],
)
def test_structured_report_field_is_rejected(
    client: Client,
    caplog: pytest.LogCaptureFixture,
    content_type: str,
    payload: Any,
) -> None:
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(client, payload, content_type=content_type)
    assert response.status_code == 400
    assert records(caplog) == []


def _csp_depth_body(depth: int) -> str:
    arrays = depth - 2
    return '{"csp-report": {"unknown-extension": ' + "[" * arrays + "]" * arrays + "}}"


def test_unknown_nested_extension_at_the_depth_limit_is_accepted(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = client.post(
            REPORT_URL,
            data=_csp_depth_body(EXPECTED_JSON_DEPTH),
            content_type="application/csp-report",
        )
    assert response.status_code == 204
    assert getattr(records(caplog)[-1], "qs_report") == {}


def test_unknown_nested_extension_beyond_the_depth_limit_is_rejected_before_decoding(
    client: Client,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _unexpected(_text: str) -> Any:
        raise AssertionError("the decoder must not run for an over-limit body")

    monkeypatch.setattr(reporting.json, "loads", _unexpected)
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = client.post(
            REPORT_URL,
            data=_csp_depth_body(EXPECTED_JSON_DEPTH + 1),
            content_type="application/csp-report",
        )
    assert response.status_code == 400
    assert records(caplog) == []


def test_bracket_characters_inside_json_strings_do_not_count_toward_depth(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    message = "[" * 60 + '\\"[' * 20 + "]" * 60
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(client, {"kind": "javascript-error", "message": message})
    assert response.status_code == 204
    assert getattr(records(caplog)[-1], "qs_report")["message"] == message[:1000]


def test_unknown_browser_extension_fields_are_dropped(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        csp_response = post(
            client,
            {
                "csp-report": {
                    "violated-directive": "script-src 'self'",
                    "extension": {"nested": True},
                }
            },
            content_type="application/csp-report",
        )
        reporting_response = post(
            client,
            [
                {
                    "type": "csp-violation",
                    "extension": {"nested": True},
                    "body": {
                        "blockedURL": "inline",
                        "extension": [1],
                    },
                }
            ],
            content_type="application/reports+json",
        )
    assert csp_response.status_code == 204
    assert reporting_response.status_code == 204
    captured = [getattr(record, "qs_report") for record in records(caplog)]
    assert captured == [
        {"violated-directive": "script-src 'self'"},
        {"type": "csp-violation", "body": {"blockedURL": "inline"}},
    ]


def test_a_decoder_failure_is_a_bad_request(
    client: Client,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail(_text: str) -> Any:
        raise RecursionError("nested too deeply")

    monkeypatch.setattr(reporting.json, "loads", _fail)
    with caplog.at_level(logging.WARNING, logger=reporting.LOGGER_NAME):
        response = post(client, {"kind": "javascript-error"})
    assert response.status_code == 400
    assert records(caplog) == []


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
