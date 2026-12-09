"""Structured logging, correlation IDs and the shared log-redaction policy.

This private runtime module owns the correlation-id context variable, the
middleware and filter that carry it, the one log-redaction policy, the JSON
formatter and the error-mail handler.  The public facade
:mod:`quickscale_core.runtime.settings` re-exports every one of those names, so
generated settings and ``gunicorn.conf.py`` keep the versioned import path and
the behavior the settings facade declares.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
import uuid
from typing import Any
from urllib.parse import urlsplit

from django.utils.log import AdminEmailHandler

# Context variable that bridges the middleware correlation_id to the
# logging filter without coupling the filter to Django internals or
# requiring thread-local cleanup.
correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "correlation_id", default=""
)

# Bounded shape for a client-supplied ``X-Request-ID``.  Trace ids built from
# these characters pass through unchanged; anything longer or outside the
# character class is replaced by a generated UUID, so one oversized header
# cannot multiply the request's log footprint by its record count.
_CORRELATION_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class CorrelationIdFilter(logging.Filter):
    """Add a ``correlation_id`` attribute to every log record.

    The middleware (:class:`CorrelationIdMiddleware`) stamps each request
    with a ``correlation_id`` (from the ``X-Request-ID`` header or a new
    UUID) and stores it in the ``correlation_id_var`` context variable.
    This filter reads that per-request value into the record so that
    formatters (including :class:`JsonFormatter`) can emit it.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = correlation_id_var.get()
        return True


# ── Log redaction policy ─────────────────────────────────────────────
#
# One policy for every generated log line: email addresses, URL query strings
# and token-shaped path segments are replaced before the record reaches a
# handler.  The client-report endpoint accepts an allowlisted payload and
# applies the same path/token rules to it, so the report and the JSON formatter
# share one redaction policy rather than two conventions.

REDACTED = "<redacted>"
REDACTED_EMAIL = "<email>"

_EMAIL_ADDRESS_PATTERN = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_URL_PATTERN = re.compile(r"https?://[^\s<>\"']+")
_PATH_CHARS = r"[A-Za-z0-9_.~%\-@+]"
_PATH_PATTERN = re.compile(
    rf"(?<![\w])/{_PATH_CHARS}*(?:/{_PATH_CHARS}*)*(?:\?[^\s<>\"']*)?"
)
_TOKEN_SEGMENT_PATTERN = re.compile(r"[A-Za-z0-9_~\-]{20,}")
#: The lowercase hyphenated UUID is the shipped route form; compact and
#: uppercase UUIDs are broader coverage, and a UUID is a token even when
#: every hex character is one class.
_UUID_PATTERN = re.compile(
    r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32}"
)


def _is_token_segment(segment: str) -> bool:
    """Return whether one path segment looks like a bearer/confirmation token."""
    return _UUID_PATTERN.fullmatch(segment) is not None or (
        _TOKEN_SEGMENT_PATTERN.fullmatch(segment) is not None
        and any(character.isdigit() for character in segment)
        and any(character.isalpha() for character in segment)
    )


def _redact_segment(segment: str) -> str:
    if _is_token_segment(segment):
        return REDACTED
    redacted = _EMAIL_ADDRESS_PATTERN.sub(REDACTED_EMAIL, segment)
    return _TOKEN_SEGMENT_PATTERN.sub(
        lambda match: REDACTED if _is_token_segment(match.group(0)) else match.group(0),
        redacted,
    )


def _redact_path(path: str) -> str:
    return "/".join(_redact_segment(segment) for segment in path.split("/"))


def _redact_url(match: re.Match[str]) -> str:
    try:
        url = urlsplit(match.group(0))
    except ValueError:
        return REDACTED
    query = f"?{REDACTED}" if url.query else ""
    return f"{_redact_path(url.path)}{query}"


def _redact_bare_path(match: re.Match[str]) -> str:
    value = match.group(0)
    path, separator, query = value.partition("?")
    redacted_path = _redact_path(path)
    if separator and query:
        return f"{redacted_path}?{REDACTED}"
    return redacted_path if redacted_path != path else value


def redact_sensitive_text(text: str) -> str:
    """Redact email and token shapes from free-form log text.

    Email addresses become ``<email>``.  A URL or bare path becomes its
    token-stripped path — scheme, host, fragment and every token-shaped path
    segment are removed — and a query string becomes ``?<redacted>``.  A
    confirmation or invitation link therefore never reaches a log destination.
    The function is idempotent: redacted markers match no rule.
    """
    redacted = _URL_PATTERN.sub(_redact_url, text)
    redacted = _PATH_PATTERN.sub(_redact_bare_path, redacted)
    redacted = _EMAIL_ADDRESS_PATTERN.sub(REDACTED_EMAIL, redacted)
    return _TOKEN_SEGMENT_PATTERN.sub(
        lambda match: REDACTED if _is_token_segment(match.group(0)) else match.group(0),
        redacted,
    )


class RedactionFilter(logging.Filter):
    """Redact token and email shapes from every record before formatting."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = redact_sensitive_text(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


_META_REDACTED_KEYS = frozenset(
    {"HTTP_AUTHORIZATION", "HTTP_COOKIE", "QUERY_STRING", "RAW_URI", "REQUEST_URI"}
)


class _RedactedRequest:
    """A redacted view of the request Django's exception reporter renders.

    The reporter renders ``GET``, ``POST`` and ``META`` values after formatting
    the record, so a filter cannot reach them.  This proxy redacts every query,
    body value, raw query metadata and the request path; the path accessors
    keep Django's ``force_append_slash`` parameter but return the redacted path.
    """

    def __init__(self, request: Any) -> None:
        self._request = request
        self.GET = {key: REDACTED for key in getattr(request, "GET", {})}
        self.POST = {key: REDACTED for key in getattr(request, "POST", {})}
        self.META = {
            key: (
                REDACTED
                if key in _META_REDACTED_KEYS
                else redact_sensitive_text(str(value))
            )
            for key, value in getattr(request, "META", {}).items()
        }
        self.COOKIES = getattr(request, "COOKIES", {})
        self.FILES = getattr(request, "FILES", {})
        self.path = redact_sensitive_text(str(getattr(request, "path", "")))
        self.path_info = redact_sensitive_text(str(getattr(request, "path_info", "")))

    def get_full_path(self, force_append_slash: bool = False) -> str:
        del force_append_slash
        return self.path

    def get_full_path_info(self, force_append_slash: bool = False) -> str:
        del force_append_slash
        return self.path_info

    def __getattr__(self, name: str) -> Any:
        return getattr(self._request, name)


_CONSOLE_EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"


class RedactingAdminEmailHandler(AdminEmailHandler):
    """Error-mail handler applying the redaction policy to the final report.

    :class:`django.utils.log.AdminEmailHandler` appends the exception
    reporter's own traceback text and HTML after formatting the record, so a
    filter on the record cannot reach that content.  This handler hands the
    reporter a :class:`_RedactedRequest` and redacts the final subject, text
    body and HTML body before Django passes them to the mail backend.

    When the mail backend is Django's console backend (a project without live
    email delivery configured), the handler sends nothing: the console
    handler already logged the error and its traceback as one line, and the
    console "mail" would print the full multi-hundred-line error report to
    stdout, where a burst of errors exceeds a platform log-rate limit (Railway
    drops lines above 500 per second) and buries the useful line.
    """

    def _sends_to_console(self) -> bool:
        """Return whether this handler's mail would go to the console backend."""
        from django.conf import settings

        backend = getattr(self, "email_backend", None)
        if not backend and settings.configured:
            backend = getattr(settings, "EMAIL_BACKEND", None)
        return backend == _CONSOLE_EMAIL_BACKEND

    def emit(self, record: logging.LogRecord) -> None:
        if self._sends_to_console():
            return
        request = getattr(record, "request", None)
        if request is None:
            super().emit(record)
            return
        setattr(record, "request", _RedactedRequest(request))
        try:
            super().emit(record)
        finally:
            setattr(record, "request", request)

    def send_mail(self, subject: Any, message: Any, *args: Any, **kwargs: Any) -> None:
        html_message = kwargs.get("html_message")
        if isinstance(html_message, str):
            kwargs["html_message"] = redact_sensitive_text(html_message)
        super().send_mail(
            redact_sensitive_text(str(subject)),
            redact_sensitive_text(str(message)),
            *args,
            **kwargs,
        )


class JsonFormatter(logging.Formatter):
    """JSON log formatter with the shared redaction policy.

    Renders every log line as a single JSON object with ``timestamp``,
    ``level``, ``logger``, ``module``, ``message``, and
    ``correlation_id`` keys.  Exception tracebacks are included under an
    ``exception`` key when present.  Both the message and the traceback pass
    through :func:`redact_sensitive_text`, so a handler without
    :class:`RedactionFilter` still cannot emit a token, query string or email
    address.
    """

    def format(self, record: logging.LogRecord) -> str:
        log_data: dict[str, object] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "module": record.module,
            "message": redact_sensitive_text(record.getMessage()),
            "correlation_id": getattr(record, "correlation_id", ""),
        }
        if record.exc_info and record.exc_info[0]:
            log_data["exception"] = redact_sensitive_text(
                self.formatException(record.exc_info)
            )
        return json.dumps(log_data, default=str)


class CorrelationIdMiddleware:
    """Ensure every request carries a traceable ``correlation_id``.

    Reads the ``X-Request-ID`` header when it matches
    ``_CORRELATION_ID_PATTERN`` (at most 64 characters drawn from
    ``[A-Za-z0-9._-]``), allowing front-end proxies or clients to propagate
    an existing ID.  Any other value — absent, oversized, or carrying
    characters outside that class — is discarded and a fresh UUID is
    generated instead, so client input cannot inflate the size of every log
    line the request emits.  The ID is exposed on ``request.correlation_id``
    and set as the ``X-Request-ID`` response header so downstream consumers
    can correlate requests end-to-end.
    """

    def __init__(self, get_response: object) -> None:
        self.get_response = get_response

    def __call__(self, request: object) -> object:
        client_request_id = getattr(request, "META", {}).get("HTTP_X_REQUEST_ID")
        if isinstance(client_request_id, str) and _CORRELATION_ID_PATTERN.fullmatch(
            client_request_id
        ):
            correlation_id = client_request_id
        else:
            correlation_id = str(uuid.uuid4())
        request.correlation_id = correlation_id  # type: ignore[attr-defined]
        correlation_id_var.set(correlation_id)
        response = self.get_response(request)  # type: ignore[operator]
        response["X-Request-ID"] = correlation_id
        return response
