"""Shared redaction helpers for account-anonymization handlers.

The account-anonymization handlers rewrite a person's identity inside stored
text and provider payloads.  They all need the same complete-address matcher,
the same word-bounded name matcher, and the same replacement sentinels, so
those live here and are re-exported through the ``quickscale_core.runtime``
facade (Module Conventions rules 47 and 48).  The same address matcher and a
safe-message filter serve operator-facing restore output: raw ``pg_dump`` and
``pg_restore`` child diagnostics are not retained, and only QuickScale-authored
stage, preflight and system-check lines survive.

The helpers are pure string functions with no Django dependency: a module that
only scrubs text does not need the ORM to import them.
"""

from __future__ import annotations

import re

__all__ = [
    "DELETED_ADDRESS",
    "REDACTED",
    "redact_addresses",
    "redact_database_diagnostics",
    "redact_names",
    "replace_address",
]

#: Replaces one name or username inside stored text or a provider payload.
REDACTED = "[redacted]"

#: Matches one complete email address.  A replacement is decided per complete
#: match, never per raw substring, so ``test@example.com`` found inside
#: ``protest@example.com`` cannot rewrite another person's address.  Letters
#: and digits are Unicode-aware, so an internationalized address
#: (``élodie@exämple.com``) is matched as one complete address too.
_ADDRESS_PATTERN = re.compile(
    r"[\w.!#$%&'*+/=?^`{|}~-]+@(?:[^\W_]|-)+(?:\.(?:[^\W_]|-)+)+"
)

#: Quote delimiters an address is commonly wrapped in inside free text.
_QUOTE_CHARS = "'\""

#: A raw child-output line: its block and continuations are never retained.
_RAW_PREFIX = re.compile(
    r"(?i)^(?:"
    r"pg_restore:|pg_dump:|psql:|ERROR:|WARNING:|NOTICE:|INFO:|"
    r"DETAIL:|HINT:|CONTEXT:|COPY |Failing row contains|LINE \d+:|QUERY:|"
    r"STATEMENT:|Command was:|Traceback \(|  File \"|    |"
    r"[A-Za-z_][\w.]*\.(?:Error|Exception):"
    r")"
)
#: A QuickScale-authored line: a stage, preflight refusal, transport
#: classification, system-check result or check identifier.
_QUICK_PREFIX = re.compile(
    r"(?i)^(?:"
    r"Post-restore|Unable|Command failed:|DR adapter|"
    r"The |A |An |This |Snapshot|Backend|No such container|Error response|"
    r"System check identified|SystemCheckError:|ERRORS:|WARNINGS:|CommandError:|"
    r"Restore|Warning \[|Saved|Open|"
    r"[A-Za-z_]\w*\.[A-Za-z]\w*:"
    r")"
)

#: An inline value-bearing block after a safe prefix.  The prefix is retained
#: and the raw remainder is not.
_INLINE_RAW_MARKER = re.compile(
    r"(?i)\s(?:DETAIL:|HINT:|CONTEXT:|COPY |Failing row contains|"
    r"Command was:|STATEMENT:|QUERY:)"
)


def DELETED_ADDRESS(pk: object) -> str:
    """Return the deterministic address a scrubbed account leaves behind.

    Every handler writes the same sentinel for an email address, so a support
    reader or an export can tell which account a scrubbed row belonged to and
    that it was scrubbed.
    """
    return f"deleted-{pk}@invalid"


def replace_address(value: str, *, address: str, replacement: str) -> str:
    """Replace every complete occurrence of *address*, leaving other addresses.

    A token is compared as it stands first, so an address whose own local part
    starts with a quote (``'test@example.com``) still matches; then ordinary
    quote delimiters may be dropped one at a time, so a quoted occurrence
    (``''test@example.com'`` around such an address) matches with the dropped
    quotes preserved around the replacement.  An address merely containing the
    target (``protest@example.com``) never matches.
    """
    if not value:
        return value
    target = address.casefold()

    def replace(match: re.Match[str]) -> str:
        prefix = _identity_form(match.group(0), target)
        if prefix is None:
            return match.group(0)
        return f"{prefix}{replacement}"

    return _ADDRESS_PATTERN.sub(replace, value)


def redact_addresses(value: str) -> str:
    """Replace every complete email address in *value* with ``REDACTED``."""
    return _ADDRESS_PATTERN.sub(REDACTED, value)


def _line_ending(line: str) -> str:
    """Return the line's trailing newline, if any."""
    return line[len(line.rstrip("\r\n")) :]


def redact_database_diagnostics(value: str) -> str:
    """Keep only QuickScale-authored restore messages and redact addresses.

    Raw ``pg_dump``/``pg_restore`` child output is never retained: a raw
    ``ERROR``, ``DETAIL``, ``COPY``, failing-row, traceback or SQL statement
    line is dropped whole, so a multiline or quoted restored value cannot
    reach an operator or a stored record.  A recognized stage, preflight,
    transport or system-check line is retained; a `` :: `` child suffix and an
    inline value-bearing block are cut off, and every email address is
    replaced.  A failed child therefore reports its stage, exit status and
    recovery-point identity, while the documented read-only checks carry the
    detailed diagnosis.
    """
    retained: list[str] = []
    raw_block = False
    for line in value.splitlines(keepends=True):
        stripped = line.lstrip()
        if not stripped:
            continue
        if _RAW_PREFIX.match(stripped):
            raw_block = True
            continue
        if raw_block:
            if not _QUICK_PREFIX.match(stripped):
                continue
            raw_block = False
        if not _QUICK_PREFIX.match(stripped):
            continue
        ending = _line_ending(line)
        body = line[: len(line) - len(ending)]
        if " :: " in body:
            body = body.split(" :: ", 1)[0]
        marker = _INLINE_RAW_MARKER.search(body)
        if marker is not None:
            body = body[: marker.start()]
        retained.append(f"{redact_addresses(body)}{ending}")
    text = "".join(retained)
    if not text and value.strip():
        return REDACTED
    return text


def redact_names(value: str, *, name: str = "", username: str = "") -> str:
    """Replace name and username spellings at word boundaries in *value*.

    A spelling is replaced only as a whole word, so a short name such as
    ``Bill`` never rewrites ``billing_details`` or ``Billing plan`` (nor ``Ana``
    inside ``Anaïs``: word characters are Unicode-aware), and never
    inside a complete address, so a name cannot corrupt another person's
    address.  Empty spellings are ignored.
    """
    if not name and not username:
        return value
    parts: list[str] = []
    last = 0
    for match in _ADDRESS_PATTERN.finditer(value):
        parts.append(
            _redact_name_spellings(
                value[last : match.start()], name=name, username=username
            )
        )
        parts.append(match.group(0))
        last = match.end()
    parts.append(_redact_name_spellings(value[last:], name=name, username=username))
    return "".join(parts)


def _redact_name_spellings(value: str, *, name: str, username: str) -> str:
    """Replace each non-empty identity spelling at word boundaries in *value*."""
    for spelling in (name, username):
        if spelling:
            value = re.sub(
                rf"(?<!\w){re.escape(spelling)}(?!\w)",
                REDACTED,
                value,
                flags=re.IGNORECASE,
            )
    return value


def _identity_form(token: str, target: str) -> str | None:
    """Return the quote prefix under which *token* is *target*, or ``None``.

    A quoted occurrence adds a delimiter quote in front of the address, and an
    address may itself start with a quote, so the token is compared after
    dropping zero, one, or more leading quote delimiters; the dropped prefix
    is returned so a replacement can keep the quoting.  Trailing quotes are
    outside the domain-ending token and stay in the surrounding text.
    """
    for count in range(len(token) + 1):
        prefix = token[:count]
        if any(char not in _QUOTE_CHARS for char in prefix):
            return None
        if token[count:].casefold() == target:
            return prefix
    return None
