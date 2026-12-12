"""Django-free shared policy for log lines and replayed child diagnostics.

One policy covers every generated log line and the CLI diagnostics that replay
captured child output: email addresses, URL query strings and token-shaped path
segments are replaced before the text reaches a handler or an operator.  The
client-report endpoint accepts an allowlisted payload and applies the same
path/token rules to it, so the report and the JSON formatter share one
redaction policy rather than two conventions.

The module imports no Django symbol, because the standalone CLI toolchain runs
without a Django runtime.  ``quickscale_core.runtime.settings`` re-exports
:func:`redact_sensitive_text` and :class:`RedactionFilter` for generated
settings and the logging facade.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import urlsplit

REDACTED = "<redacted>"
REDACTED_EMAIL = "<email>"

_EMAIL_ADDRESS_PATTERN = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
#: The matcher's own character classes, used to delimit one candidate window per
#: ``@`` without asking the regex engine to retry every offset of a long line.
_EMAIL_LOCAL_CHARS = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._%+-"
)
_EMAIL_DOMAIN_CHARS = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.-"
)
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
    redacted = _redact_email_addresses(segment)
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


def _redact_email_addresses(text: str) -> str:
    """Replace every complete address in *text* with ``REDACTED_EMAIL``.

    ``_EMAIL_ADDRESS_PATTERN`` stays the one matcher, so the masked set does
    not change.  It is applied to one candidate window per ``@`` instead of to
    every offset of *text*: a long single-line child stream that contains an
    ``@`` therefore costs one linear scan rather than a backtracking attempt at
    each position.  A candidate starts at the longest local-part run that does
    not overlap the previous match, so a follow-on token such as
    ``a@b.com9@c.com`` is still masked as two addresses, exactly as the
    whole-text substitution did.
    """
    if "@" not in text:
        return text
    parts: list[str] = []
    last_end = 0
    search_from = 0
    length = len(text)
    while True:
        at = text.find("@", search_from)
        if at < 0:
            break
        start = at
        while start > last_end and text[start - 1] in _EMAIL_LOCAL_CHARS:
            start -= 1
        if start == at:
            search_from = at + 1
            continue
        end = at + 1
        while end < length and text[end] in _EMAIL_DOMAIN_CHARS:
            end += 1
        match = _EMAIL_ADDRESS_PATTERN.match(text, start, end)
        if match is None:
            search_from = at + 1
            continue
        parts.append(text[last_end:start])
        parts.append(REDACTED_EMAIL)
        last_end = match.end()
        search_from = last_end
    if not parts:
        return text
    parts.append(text[last_end:])
    return "".join(parts)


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
    redacted = _redact_email_addresses(redacted)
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
