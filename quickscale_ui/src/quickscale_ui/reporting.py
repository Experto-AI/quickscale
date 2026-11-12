"""Server-side endpoint for the kit's JavaScript failure reports.

The kit's ``static/quickscale_ui/js/qs-errors.js`` posts uncaught errors,
unhandled rejections, CSP violations and htmx failures here.  Browsers also
send their own CSP reports in the legacy ``application/csp-report`` or the
Reporting API ``application/reports+json`` format.

The view validates and size-limits the payload, records each report on the
``quickscale_ui.reporting`` logger and returns ``204``.  It stores nothing;
a project connects that logger to its error tracker.  Reports arrive from a
browser without a CSRF token, so the view is exempt from CSRF protection.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Final, cast

from django.core.exceptions import RequestDataTooBig
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

LOGGER_NAME: Final[str] = "quickscale_ui.reporting"
MAX_REPORT_BYTES: Final[int] = 64 * 1024

KIT_CONTENT_TYPE: Final[str] = "application/json"
CSP_REPORT_CONTENT_TYPE: Final[str] = "application/csp-report"
REPORTING_API_CONTENT_TYPE: Final[str] = "application/reports+json"
_ACCEPTED_CONTENT_TYPES: Final[frozenset[str]] = frozenset(
    {KIT_CONTENT_TYPE, CSP_REPORT_CONTENT_TYPE, REPORTING_API_CONTENT_TYPE}
)

logger = logging.getLogger(LOGGER_NAME)


@csrf_exempt
@require_POST
def csp_report(request: HttpRequest) -> HttpResponse:
    """Record one browser failure report and answer with no content."""
    length = request.META.get("CONTENT_LENGTH")
    if length:
        try:
            too_large = int(length) > MAX_REPORT_BYTES
        except ValueError:
            return HttpResponseBadRequest("The Content-Length header is invalid.")
        if too_large:
            return _too_large()
    try:
        body = request.body
    except RequestDataTooBig:
        return _too_large()
    if len(body) > MAX_REPORT_BYTES:
        return _too_large()

    content_type = (request.content_type or "").lower()
    if content_type not in _ACCEPTED_CONTENT_TYPES:
        return HttpResponse(
            "Unsupported report content type; expected application/json, "
            "application/csp-report or application/reports+json.",
            status=415,
        )

    try:
        payload = json.loads(body)
    except UnicodeDecodeError, ValueError:
        # ValueError covers JSONDecodeError and the integer digit limit.
        return HttpResponseBadRequest("The report body is not valid JSON.")

    reports = _normalize(content_type, payload)
    if reports is None:
        return HttpResponseBadRequest(
            "The report body does not match its content type."
        )

    for report in reports:
        logger.warning(
            "QuickScale client failure: %r", report, extra={"qs_report": report}
        )
    response = HttpResponse(status=204)
    response["Cache-Control"] = "no-store"
    return response


def _normalize(content_type: str, payload: Any) -> list[dict[str, Any]] | None:
    """Return the reports in a supported payload, or ``None`` when malformed."""
    if content_type == CSP_REPORT_CONTENT_TYPE:
        if not isinstance(payload, dict) or not isinstance(
            payload.get("csp-report"), dict
        ):
            return None
        return [cast(dict[str, Any], payload["csp-report"])]
    if content_type == REPORTING_API_CONTENT_TYPE:
        if not isinstance(payload, list) or not payload:
            return None
        reports: list[dict[str, Any]] = []
        for entry in payload:
            if not isinstance(entry, dict) or not isinstance(entry.get("body"), dict):
                return None
            reports.append(entry)
        return reports
    if not isinstance(payload, dict) or not isinstance(payload.get("kind"), str):
        return None
    return [payload]


def _too_large() -> HttpResponse:
    return HttpResponse(
        f"The report body is larger than {MAX_REPORT_BYTES} bytes.",
        status=413,
    )
