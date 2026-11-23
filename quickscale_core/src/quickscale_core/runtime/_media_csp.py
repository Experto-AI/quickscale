"""Public media origins for the generated enforcing CSP.

The generated base settings pass the neutral public media base and the Django
``MEDIA_URL`` fallback here. This private module keeps the settings facade
under the source-size limit while the public symbol stays importable from
``quickscale_core.runtime.settings``.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

#: A literal DNS or IPv4 host, never a wildcard, IPv6 literal or malformed authority.
_HOSTNAME_PATTERN = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
)


def media_csp_img_sources(
    *,
    media_url: object = "",
    public_media_url: object = "",
) -> tuple[str, ...]:
    """Return the exact HTTP(S) origins public media images can use.

    ``public_media_url`` is the configured public media base and
    ``media_url`` is its fallback; an absolute value of either contributes one
    CSP source. A relative URL resolves to this site's own origin and
    contributes nothing. Only the scheme, host and any explicit port survive;
    path, query, fragment, credentials and duplicate origins are dropped, so
    the policy never carries a wildcard or a broader origin than the
    configured media base. The explicit public base is strict: an IPv6 literal,
    a wildcard, a malformed host or an invalid port is refused because it is
    not a usable CSP host source. The local ``MEDIA_URL`` fallback is lenient:
    an invalid value contributes nothing rather than blocking startup.
    """
    sources: list[str] = []
    for index, candidate in enumerate((public_media_url, media_url)):
        strict = index == 0
        text = str(candidate or "").strip()
        if not text:
            continue
        try:
            parsed = urlsplit(text)
            port = parsed.port
            hostname = parsed.hostname
        except ValueError as error:
            if strict and "port" in str(error).lower():
                raise ImproperlyConfigured(
                    "A public media base has an invalid port; use a port between "
                    "1 and 65535."
                ) from error
            continue
        if parsed.scheme not in {"http", "https"} or hostname is None:
            if strict:
                raise ImproperlyConfigured(
                    "A public media base must be an absolute HTTP(S) URL with a "
                    "DNS hostname."
                )
            continue
        if not _HOSTNAME_PATTERN.fullmatch(hostname):
            if strict:
                raise ImproperlyConfigured(
                    "A public media base must use an exact DNS hostname; a "
                    "wildcard, IPv6 literal or malformed host is not a CSP host "
                    "source."
                )
            continue
        if port is not None and not 1 <= port <= 65535:
            if strict:
                raise ImproperlyConfigured(
                    "A public media base has an invalid port; use a port between "
                    "1 and 65535."
                )
            continue
        origin = f"{parsed.scheme}://{hostname}"
        if port is not None:
            origin = f"{origin}:{port}"
        if origin not in sources:
            sources.append(origin)
    return tuple(sources)
