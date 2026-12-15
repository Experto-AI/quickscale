"""Server-side endpoint for the kit's JavaScript failure reports.

The kit's ``static/quickscale_ui/js/qs-errors.js`` posts uncaught errors,
unhandled rejections, CSP violations and htmx failures here.  Browsers also
send their own CSP reports in the legacy ``application/csp-report`` or the
Reporting API ``application/reports+json`` format.

The view applies one reporting policy:

* the body is UTF-8 JSON nested at most ``MAX_JSON_DEPTH`` container levels;
  a deeper or non-UTF-8 body, an unknown kit field and a structured value in a
  validated field are refused as bad input, while unknown fields in the
  browser-owned CSP and Reporting API schemas are dropped;
* the kit's JSON report accepts only its allowlisted fields, and the legacy
  CSP and Reporting API bodies are reduced to their allowlisted fields;
* every text field is bounded, and URL-bearing fields keep only a
  token-stripped path: the scheme, host, query string and every token-shaped
  path segment are removed, and email addresses become ``<email>``;
* one request validates every report, normalizes at most
  ``MAX_REPORTS_PER_REQUEST`` entries and logs those plus one summary line for
  the remainder;
* a cache-backed per-user (per-IP when anonymous) throttle answers ``429``
  after ``REPORT_RATE_LIMIT`` requests in ``REPORT_RATE_WINDOW_SECONDS``; the
  budget is counted atomically on the Redis cache and, without Redis, with one
  atomic UPSERT against the kit-owned budget table.

Reports arrive from a browser without a CSRF token, so the view is exempt from
CSRF protection.  The view stores no report payload; it keeps only the
per-client budget counter in Redis or the kit-owned budget table according to
the selected cache backend.  A project connects the ``quickscale_ui.reporting``
logger to its error tracker, and the generated project's JSON log formatter
applies the same token/query/email redaction.
"""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import timedelta
from typing import Any, Final, cast
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache, caches
from django.core.cache.backends.db import DatabaseCache
from django.core.exceptions import RequestDataTooBig
from django.db import connections, router, transaction
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

LOGGER_NAME: Final[str] = "quickscale_ui.reporting"
MAX_REPORT_BYTES: Final[int] = 64 * 1024
MAX_JSON_DEPTH: Final[int] = 16
MAX_REPORTS_PER_REQUEST: Final[int] = 10
MAX_KIND_LENGTH: Final[int] = 64
MAX_PATH_LENGTH: Final[int] = 500
MAX_MESSAGE_LENGTH: Final[int] = 1000
MAX_SOURCE_LENGTH: Final[int] = 500
MAX_STACK_LENGTH: Final[int] = 4000
MAX_TARGET_LENGTH: Final[int] = 500
MAX_USER_AGENT_LENGTH: Final[int] = 255
MAX_POLICY_LENGTH: Final[int] = 1000
REPORT_RATE_LIMIT: Final[int] = 60
REPORT_RATE_WINDOW_SECONDS: Final[int] = 60
REDACTED: Final[str] = "<redacted>"
REDACTED_EMAIL: Final[str] = "<email>"

KIT_CONTENT_TYPE: Final[str] = "application/json"
CSP_REPORT_CONTENT_TYPE: Final[str] = "application/csp-report"
REPORTING_API_CONTENT_TYPE: Final[str] = "application/reports+json"
_ACCEPTED_CONTENT_TYPES: Final[frozenset[str]] = frozenset(
    {KIT_CONTENT_TYPE, CSP_REPORT_CONTENT_TYPE, REPORTING_API_CONTENT_TYPE}
)

# The kit reporter sends exactly these fields.  An unknown field is refused so
# a caller cannot smuggle an unbounded or unclassified value into the logs.
_KIT_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "kind",
        "path",
        "message",
        "source",
        "line",
        "column",
        "stack",
        "status",
        "target",
        "userAgent",
    }
)
_KIT_INT_FIELDS: Final[tuple[str, ...]] = ("line", "column", "status")

# The legacy CSP report and the Reporting API are browser-owned schemas that
# gain fields over time, so unknown fields are dropped rather than refused.
_CSP_TEXT_FIELDS: Final[tuple[str, ...]] = (
    "document-uri",
    "referrer",
    "violated-directive",
    "effective-directive",
    "blocked-uri",
    "script-sample",
    "source-file",
    "disposition",
    "original-policy",
)
_CSP_URL_FIELDS: Final[frozenset[str]] = frozenset(
    {"document-uri", "referrer", "blocked-uri", "source-file"}
)
_CSP_INT_FIELDS: Final[tuple[str, ...]] = (
    "status-code",
    "line-number",
    "column-number",
)
_REPORTING_BODY_TEXT_FIELDS: Final[tuple[str, ...]] = (
    "blockedURL",
    "documentURL",
    "referrer",
    "sourceFile",
    "effectiveDirective",
    "violatedDirective",
    "disposition",
    "sample",
)
_REPORTING_BODY_URL_FIELDS: Final[frozenset[str]] = frozenset(
    {"blockedURL", "documentURL", "referrer", "sourceFile"}
)
_REPORTING_BODY_INT_FIELDS: Final[tuple[str, ...]] = (
    "lineNumber",
    "columnNumber",
    "statusCode",
)

_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_TOKEN_SEGMENT_PATTERN = re.compile(r"[A-Za-z0-9_~\-]{20,}")
_URL_PATTERN = re.compile(r"https?://[^\s<>\"']+")
_PATH_CHARS = r"[A-Za-z0-9_.~%\-@+]"
_PATH_PATTERN = re.compile(
    rf"(?<![\w])/{_PATH_CHARS}*(?:/{_PATH_CHARS}*)*(?:\?[^\s<>\"']*)?"
)

logger = logging.getLogger(LOGGER_NAME)


@csrf_exempt
@require_POST
def csp_report(request: HttpRequest) -> HttpResponse:
    """Record one browser failure report and answer with no content."""
    if _is_throttled(request):
        return _throttled()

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
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return HttpResponseBadRequest("The report body must be UTF-8 JSON.")
    if _exceeds_json_depth(text, MAX_JSON_DEPTH):
        return HttpResponseBadRequest(
            "The report body is nested more deeply than the supported limit."
        )
    try:
        payload = json.loads(text)
    except ValueError, RecursionError:
        # ValueError covers JSONDecodeError, invalid UTF-8 and the integer
        # digit limit; RecursionError covers a decoder that recurses before the
        # depth bound has rejected the body.
        return HttpResponseBadRequest("The report body is not valid JSON.")

    normalized = _normalize(content_type, payload)
    if normalized is None:
        return HttpResponseBadRequest(
            "The report body does not match its content type."
        )
    reports, dropped = normalized

    for report in reports:
        logger.warning(
            "QuickScale client failure: %r", report, extra={"qs_report": report}
        )
    if dropped > 0:
        logger.warning(
            "QuickScale client failure: %d additional reports dropped", dropped
        )
    response = HttpResponse(status=204)
    response["Cache-Control"] = "no-store"
    return response


def _exceeds_json_depth(text: str, limit: int) -> bool:
    """Return whether JSON text nests containers deeper than *limit*.

    Structural brackets are counted before decoding, outside JSON strings, so
    the bound rejects unsupported nesting before a decoder can recurse.
    """
    depth = 0
    in_string = False
    escaped = False
    for character in text:
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character in "[{":
            depth += 1
            if depth > limit:
                return True
        elif character in "]}":
            depth -= 1
    return False


def _is_scalar(value: Any) -> bool:
    """Return whether a JSON value is one a report field may carry."""
    return value is None or isinstance(value, (str, int, float, bool))


def _known_fields_are_scalar(
    report: dict[str, Any],
    text_fields: tuple[str, ...],
    int_fields: tuple[str, ...],
) -> bool:
    return all(
        _is_scalar(report[field_name])
        for field_name in (*text_fields, *int_fields)
        if field_name in report
    )


def _reporting_entry_is_supported(entry: dict[str, Any]) -> bool:
    for field_name in ("type", "url"):
        if field_name in entry and not _is_scalar(entry[field_name]):
            return False
    body = entry.get("body")
    if not isinstance(body, dict):
        return False
    return _known_fields_are_scalar(
        body, _REPORTING_BODY_TEXT_FIELDS, _REPORTING_BODY_INT_FIELDS
    )


def _normalize(
    content_type: str, payload: Any
) -> tuple[list[dict[str, Any]], int] | None:
    """Return the sanitized reports to log and the count dropped past the cap.

    Every Reporting API entry is shape-validated, but only the first
    ``MAX_REPORTS_PER_REQUEST`` entries are normalized; excess entries are
    counted without allocating sanitized output.
    """
    if content_type == CSP_REPORT_CONTENT_TYPE:
        if not isinstance(payload, dict):
            return None
        report = payload.get("csp-report")
        if not isinstance(report, dict) or not _known_fields_are_scalar(
            report, _CSP_TEXT_FIELDS, _CSP_INT_FIELDS
        ):
            return None
        return [_sanitize_csp_report(cast(dict[str, Any], report))], 0
    if content_type == REPORTING_API_CONTENT_TYPE:
        if not isinstance(payload, list) or not payload:
            return None
        for entry in payload:
            if not isinstance(entry, dict) or not _reporting_entry_is_supported(entry):
                return None
        reports = [
            _sanitize_reporting_entry(cast(dict[str, Any], entry))
            for entry in payload[:MAX_REPORTS_PER_REQUEST]
        ]
        return reports, max(len(payload) - MAX_REPORTS_PER_REQUEST, 0)
    if not isinstance(payload, dict) or not isinstance(payload.get("kind"), str):
        return None
    if set(payload) - _KIT_FIELDS:
        return None
    if any(not _is_scalar(value) for value in payload.values()):
        return None
    return [_sanitize_kit_report(cast(dict[str, Any], payload))], 0


def _sanitize_kit_report(report: dict[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {
        "kind": _redact_text(report.get("kind"), MAX_KIND_LENGTH),
        "path": _redact_path(report.get("path")),
        "message": _redact_text(report.get("message"), MAX_MESSAGE_LENGTH),
        "source": _redact_url(report.get("source"), MAX_SOURCE_LENGTH),
        "stack": _redact_text(report.get("stack"), MAX_STACK_LENGTH),
        "target": _redact_url(report.get("target"), MAX_TARGET_LENGTH),
        "userAgent": _redact_text(report.get("userAgent"), MAX_USER_AGENT_LENGTH),
    }
    for field_name in _KIT_INT_FIELDS:
        sanitized[field_name] = _bounded_int(report.get(field_name))
    return sanitized


def _sanitize_csp_report(report: dict[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for field_name in _CSP_TEXT_FIELDS:
        if field_name not in report:
            continue
        limit = (
            MAX_POLICY_LENGTH if field_name == "original-policy" else MAX_SOURCE_LENGTH
        )
        sanitizer = _redact_url if field_name in _CSP_URL_FIELDS else _redact_text
        sanitized[field_name] = sanitizer(report[field_name], limit)
    for field_name in _CSP_INT_FIELDS:
        if field_name in report:
            sanitized[field_name] = _bounded_int(report[field_name])
    return sanitized


def _sanitize_reporting_entry(entry: dict[str, Any]) -> dict[str, Any]:
    sanitized_body: dict[str, Any] = {}
    body = cast(dict[str, Any], entry["body"])
    for field_name in _REPORTING_BODY_TEXT_FIELDS:
        if field_name not in body:
            continue
        sanitizer = (
            _redact_url if field_name in _REPORTING_BODY_URL_FIELDS else _redact_text
        )
        sanitized_body[field_name] = sanitizer(body[field_name], MAX_SOURCE_LENGTH)
    for field_name in _REPORTING_BODY_INT_FIELDS:
        if field_name in body:
            sanitized_body[field_name] = _bounded_int(body[field_name])
    sanitized: dict[str, Any] = {
        "type": _redact_text(entry.get("type"), MAX_KIND_LENGTH),
        "body": sanitized_body,
    }
    if "url" in entry:
        sanitized["url"] = _redact_url(entry["url"], MAX_SOURCE_LENGTH)
    return sanitized


def _bounded(value: Any, limit: int) -> str:
    if value is None:
        return ""
    return str(value)[:limit]


def _bounded_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        number = int(value)
    except OverflowError, TypeError, ValueError:
        return 0
    return max(0, min(number, 2**31 - 1))


def _is_token_segment(segment: str) -> bool:
    """Return whether one path segment looks like a bearer/confirmation token."""
    return (
        _TOKEN_SEGMENT_PATTERN.fullmatch(segment) is not None
        and any(character.isdigit() for character in segment)
        and any(character.isalpha() for character in segment)
    )


def _redact_path_segment(segment: str) -> str:
    if _is_token_segment(segment):
        return REDACTED
    redacted = _EMAIL_PATTERN.sub(REDACTED_EMAIL, segment)
    return _TOKEN_SEGMENT_PATTERN.sub(
        lambda match: REDACTED if _is_token_segment(match.group(0)) else match.group(0),
        redacted,
    )


def _redact_path(value: Any) -> str:
    """Return a token-stripped path with no scheme, host, query or fragment."""
    text = _bounded(value, MAX_PATH_LENGTH)
    if "://" in text:
        try:
            text = urlsplit(text).path
        except ValueError:
            return REDACTED
    text = text.split("?", 1)[0].split("#", 1)[0]
    return "/".join(_redact_path_segment(segment) for segment in text.split("/"))


def _redact_bare_path(match: re.Match[str]) -> str:
    value = match.group(0)
    path, separator, query = value.partition("?")
    redacted_path = _redact_path(path)
    if separator and query:
        return f"{redacted_path}?{REDACTED}"
    return redacted_path if redacted_path != path else value


def _redact_url(value: Any, limit: int) -> str:
    """Reduce a URL-bearing field to its token-stripped path and query marker."""
    text = _bounded(value, limit)
    if "://" in text:
        try:
            url = urlsplit(text)
        except ValueError:
            return REDACTED
        query = f"?{REDACTED}" if url.query else ""
        return f"{_redact_path(url.path)}{query}"[:limit]
    if text.startswith("/"):
        path, _, query = text.partition("?")
        return (f"{_redact_path(path)}?{REDACTED}" if query else _redact_path(path))[
            :limit
        ]
    return _redact_text(text, limit)


def _redact_text(value: Any, limit: int) -> str:
    """Bound free-form text and redact URLs, paths, emails and token shapes."""
    text = _bounded(value, limit)
    text = _URL_PATTERN.sub(lambda match: _redact_url(match.group(0), limit), text)
    text = _PATH_PATTERN.sub(_redact_bare_path, text)
    text = _EMAIL_PATTERN.sub(REDACTED_EMAIL, text)
    text = _TOKEN_SEGMENT_PATTERN.sub(
        lambda match: REDACTED if _is_token_segment(match.group(0)) else match.group(0),
        text,
    )
    return text[:limit]


def _is_throttled(request: HttpRequest) -> bool:
    key = _throttle_key(request, time.time())
    return _consume_report_budget(key) > REPORT_RATE_LIMIT


def _consume_report_budget(key: str) -> int:
    """Return the count this request consumed in the key's window.

    The shipped production cache is Redis, whose increment is atomic, or
    Django's database cache, whose ``incr`` is a non-atomic read then write;
    the database cache therefore gets one atomic UPSERT against its own table.
    """
    backend = caches["default"]
    if isinstance(backend, DatabaseCache):
        return _consume_database_report_budget(key)
    return _consume_cache_report_budget(key)


def _consume_cache_report_budget(key: str) -> int:
    timeout = REPORT_RATE_WINDOW_SECONDS * 2
    if cache.add(key, 1, timeout=timeout):
        return 1
    try:
        return int(cache.incr(key))
    except ValueError:
        # The key expired between ``add`` and ``incr``; open a fresh window.
        if cache.add(key, 1, timeout=timeout):
            return 1
        return int(cache.incr(key))


def _consume_database_report_budget(key: str) -> int:
    """Increment one database-cache window counter in one atomic statement.

    Django's ``DatabaseCache.incr`` reads then writes, so concurrent workers
    can lose counts, and its shared table can be culled by unrelated cache
    writes.  The kit-owned migration table instead makes an ``INSERT ... ON
    CONFLICT DO UPDATE ... RETURNING`` a single atomic counter update on
    PostgreSQL and SQLite, after which expired windows are reclaimed.
    """
    from quickscale_ui.models import ClientReportBudget

    db = router.db_for_write(ClientReportBudget)
    connection = connections[db]
    quote = connection.ops.quote_name
    table = quote(ClientReportBudget._meta.db_table)
    key_column = quote("budget_key")
    count_column = quote("report_count")
    expires_column = quote("expires_at")
    now = connection.ops.adapt_datetimefield_value(timezone.now())
    expires = connection.ops.adapt_datetimefield_value(
        timezone.now() + timedelta(seconds=REPORT_RATE_WINDOW_SECONDS * 2)
    )
    upsert = (
        f"INSERT INTO {table} "  # noqa: S608 - identifiers come from the model table
        f"({key_column}, {count_column}, {expires_column}) "
        "VALUES (%s, %s, %s) "
        f"ON CONFLICT ({key_column}) DO UPDATE "
        f"SET {count_column} = CASE WHEN {table}.{expires_column} <= %s THEN 1 "
        f"ELSE {table}.{count_column} + 1 END, "
        f"{expires_column} = CASE WHEN {table}.{expires_column} <= %s THEN %s "
        f"ELSE {table}.{expires_column} END "
        f"RETURNING {count_column}"
    )
    reclaim = (
        f"DELETE FROM {table} "  # noqa: S608 - identifiers come from the model table
        f"WHERE {expires_column} <= %s"
    )
    with transaction.atomic(using=db), connection.cursor() as cursor:
        cursor.execute(upsert, [key, 1, expires, now, now, expires])
        row = cursor.fetchone()
        cursor.execute(reclaim, [now])
    if row is None:
        raise RuntimeError("The database cache did not return a report budget count.")
    return int(row[0])


def _throttle_key(request: HttpRequest, now: float) -> str:
    """Return a fixed-window key; the window index rotates without a TTL reset."""
    window = int(now // REPORT_RATE_WINDOW_SECONDS)
    return f"quickscale_ui.reporting:{_client_identity(request)}:{window}"


def _client_identity(request: HttpRequest) -> str:
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        return f"user:{user.pk}"
    return f"ip:{_client_ip(request)}"


def _client_ip(request: HttpRequest) -> str:
    """Resolve the client IP the same way the generated identity seam does."""
    try:
        use_forwarded = bool(getattr(settings, "USE_X_FORWARDED_FOR", False))
        proxy_count = int(getattr(settings, "TRUSTED_PROXY_COUNT", 0) or 0)
    except TypeError, ValueError:
        use_forwarded, proxy_count = False, 0
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if use_forwarded and proxy_count > 0 and forwarded:
        hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
        if len(hops) >= proxy_count:
            return str(hops[-proxy_count])
    return str(request.META.get("REMOTE_ADDR") or "unknown")


def _throttled() -> HttpResponse:
    response = HttpResponse("Too many client reports.", status=429)
    response["Retry-After"] = str(REPORT_RATE_WINDOW_SECONDS)
    response["Cache-Control"] = "no-store"
    return response


def _too_large() -> HttpResponse:
    return HttpResponse(
        f"The report body is larger than {MAX_REPORT_BYTES} bytes.",
        status=413,
    )
