"""The canonical public origin, its URL joiner, and the www redirect.

The private sibling keeps the settings facade under the source-size limit
while the public symbols stay importable from their declared surfaces:
``site_base_url`` and ``CanonicalHostMiddleware`` from
``quickscale_core.runtime.settings``, and ``absolute_public_url`` from
``quickscale_core.runtime``.

``QS_SITE_BASE_URL`` is an optional operator setting. Empty changes nothing:
public URLs keep deriving from the request. A set value is one HTTP(S)
origin; the redirect target is always that configured origin, never a value
built from the request Host header.
"""

from __future__ import annotations

import re
from ipaddress import ip_address
from typing import Any
from urllib.parse import urljoin, urlsplit

from django.conf import settings as django_settings
from django.core.exceptions import (
    DisallowedHost,
    ImproperlyConfigured,
    SuspiciousOperation,
)
from django.http import HttpResponsePermanentRedirect

from quickscale_core.runtime.env import SITE_BASE_URL_ENV_VAR

#: Config-key alias with the settings-facade signature ``site_base_url`` takes.
ConfigReader = Any

_DEFAULT_PORTS = {"http": 80, "https": 443}
_PROBE_PATHS = frozenset({"/healthcheck/", "/ready/"})
_LABEL_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def _invalid_site_base_url() -> ImproperlyConfigured:
    # The refused value is never echoed: it may carry the credentials the
    # refusal exists to reject, and startup reports forward this text.
    return ImproperlyConfigured(
        "QS_SITE_BASE_URL must be an HTTP(S) origin without a path, query, "
        "fragment, or credentials"
    )


def _canonical_hostname(hostname: str) -> str | None:
    """Return the canonical authority form of *hostname*, or ``None``."""
    try:
        hostname.encode("ascii")
    except UnicodeEncodeError:
        return None
    if "%" in hostname:
        return None
    try:
        address = ip_address(hostname)
    except ValueError:
        labels = hostname.split(".")
        if hostname.endswith("."):
            labels = labels[:-1]
        if not labels or any(
            _LABEL_PATTERN.fullmatch(label) is None for label in labels
        ):
            return None
        last_label = labels[-1]
        if re.fullmatch(r"(?:0[xX][0-9a-fA-F]+|[0-9]+)", last_label):
            return None
        return ".".join(labels)
    if address.version == 6:
        return f"[{address.compressed}]"
    return address.compressed


def normalize_site_base_url(value: object) -> str:
    """Validate and normalize one configured origin value.

    An empty value stays empty. A set value must be an absolute HTTP(S)
    origin: no path beyond one trailing slash, no query, fragment, or
    credentials, and a usable host and port. Host case, one trailing slash,
    one trailing dot, and a default port normalize away.
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        raise _invalid_site_base_url()
    text = value.strip()
    if not text:
        return ""
    if "\\" in text or "?" in text or "#" in text:
        raise _invalid_site_base_url()
    try:
        parsed = urlsplit(text)
        port = parsed.port
        hostname = parsed.hostname
    except ValueError:
        # ``from None``: parser diagnostics can carry the raw netloc,
        # credentials included, into a startup traceback.
        raise _invalid_site_base_url() from None
    if (
        parsed.scheme not in _DEFAULT_PORTS
        or hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or port == 0
    ):
        raise _invalid_site_base_url()
    canonical_hostname = _canonical_hostname(hostname)
    if canonical_hostname is None:
        raise _invalid_site_base_url()
    normalized_port = (
        "" if port in {None, _DEFAULT_PORTS[parsed.scheme]} else f":{port}"
    )
    return f"{parsed.scheme}://{canonical_hostname}{normalized_port}"


def site_base_url(config: ConfigReader, default: str = "") -> str:
    """Read the optional canonical site origin through *config*.

    Generated settings call this at import, so a value that is not an
    HTTP(S) origin fails startup instead of silently serving wrong URLs.
    """
    return normalize_site_base_url(config(SITE_BASE_URL_ENV_VAR, default=default))


def configured_site_base_url() -> str:
    """Return the normalized Django ``QS_SITE_BASE_URL`` setting, if any."""
    if not django_settings.configured:
        return ""
    return normalize_site_base_url(
        getattr(django_settings, "QS_SITE_BASE_URL", "") or ""
    )


def absolute_public_url(location: str, request: Any = None) -> str:
    """Return *location* as an absolute public URL.

    With ``QS_SITE_BASE_URL`` set, a relative location joins to that origin
    and an absolute URL is unchanged. Without the setting, the request
    builds the absolute URL, or the location is unchanged when there is no
    request.
    """
    if not isinstance(location, str):
        raise TypeError("absolute_public_url location must be a string")
    origin = configured_site_base_url()
    if origin:
        if not location:
            return location
        parsed = urlsplit(location)
        if parsed.scheme or parsed.netloc:
            return location
        sanitized = location.replace("\\", "/")
        if sanitized.startswith("//"):
            # Only a backslash-led path reaches here (a forward-slash
            # scheme-relative value returned above as absolute); it is a
            # path on this site, never a new authority.
            sanitized = "/" + sanitized.lstrip("/")
        return urljoin(f"{origin}/", sanitized)
    if request is not None:
        return str(request.build_absolute_uri(location))
    return location


def _counterpart_hostname(canonical_hostname: str) -> str | None:
    """Return the exact www counterpart of a DNS hostname, else ``None``."""
    try:
        ip_address(canonical_hostname)
    except ValueError:
        pass
    else:
        return None
    if canonical_hostname.startswith("www."):
        return canonical_hostname.removeprefix("www.")
    return f"www.{canonical_hostname}"


def _request_hostname(request: Any) -> str:
    """Return the request hostname without port or case, unvalidated.

    Reading the raw Host header (never ``X-Forwarded-Host``) lets the
    middleware compare the counterpart without building the target from
    it. Host validation itself runs through ``get_host()`` in
    ``_host_is_allowed``, and a rejected host raises ``DisallowedHost``
    before WhiteNoise or CommonMiddleware can answer.
    """
    meta = getattr(request, "META", None) or {}
    host = ""
    if isinstance(meta, dict):
        host = str(meta.get("HTTP_HOST") or "")
    if not host:
        get_host = getattr(request, "get_host", None)
        if callable(get_host):
            try:
                host = str(get_host() or "")
            except SuspiciousOperation:
                host = ""
    if not host and isinstance(meta, dict):
        server_name = str(meta.get("SERVER_NAME") or "")
        server_port = str(meta.get("SERVER_PORT") or "")
        host = f"{server_name}:{server_port}" if server_port else server_name
    if host.startswith("["):
        closing = host.find("]")
        hostname = host[1:closing] if closing > 0 else host
    else:
        hostname = host.split(":", 1)[0]
    return hostname.strip().lower().removesuffix(".")


def _safe_full_path(request: Any) -> str:
    """Return the request full path with one leading slash, query kept.

    ``get_full_path()`` carries Django's percent-encoding, so an encoded
    ``?`` or ``#`` in a path segment stays data instead of becoming a real
    delimiter in the redirect target. Duplicate leading slashes stay: once
    the fixed configured authority prefixes the target, they are path data
    (an encoded ``%2F`` decodes to a second slash in ``path_info``), never
    a new authority. Literal backslashes in a fake request's path are
    separators for the same reason.
    """
    get_full_path = getattr(request, "get_full_path", None)
    if callable(get_full_path):
        full_path = str(get_full_path())
    else:
        full_path = str(getattr(request, "path", "") or "/")
        meta = getattr(request, "META", None) or {}
        query_string = (
            str(meta.get("QUERY_STRING", "")) if isinstance(meta, dict) else ""
        )
        if query_string:
            full_path = f"{full_path}?{query_string}"
    path, separator, query = full_path.partition("?")
    safe_path = path.replace("\\", "/")
    if not safe_path.startswith("/"):
        safe_path = "/" + safe_path
    return f"{safe_path}?{query}" if separator else safe_path


def _host_is_allowed(request: Any) -> bool:
    """Return whether Django's host validation accepts this request host.

    Validation only: the redirect target is always the configured origin,
    never a value derived from the validated host.
    """
    get_host = getattr(request, "get_host", None)
    if not callable(get_host):
        return True
    try:
        get_host()
    except SuspiciousOperation:
        return False
    return True


class CanonicalHostMiddleware:
    """Redirect only the exact www counterpart of the configured origin.

    Both directions apply: a configured ``www`` host redirects the bare
    host, and a configured bare host redirects ``www``. The target is the
    configured ``QS_SITE_BASE_URL`` origin with the request path and query
    kept, so a forged Host header can at most choose between the two
    configured names. A host that Django's ``ALLOWED_HOSTS`` validation
    rejects raises ``DisallowedHost`` here, so even a WhiteNoise-served
    path reaches Django's existing 400 instead of a redirect or a file.
    Every other host, method, and probe path passes through untouched.
    """

    def __init__(self, get_response: Any) -> None:
        self.get_response = get_response

    def __call__(self, request: Any) -> Any:
        if getattr(request, "method", "") not in {"GET", "HEAD"}:
            return self.get_response(request)
        if getattr(request, "path", "") in _PROBE_PATHS:
            return self.get_response(request)
        origin = configured_site_base_url()
        if not origin:
            return self.get_response(request)
        canonical_hostname = urlsplit(origin).hostname or ""
        counterpart = _counterpart_hostname(canonical_hostname)
        hostname = _request_hostname(request)
        if not _host_is_allowed(request):
            # Raise rather than pass downstream: WhiteNoise serves collected
            # assets before CommonMiddleware's host validation runs, so a
            # pass-through would answer 200 for a rejected counterpart.
            raise DisallowedHost(hostname)
        if counterpart is None or hostname != counterpart:
            return self.get_response(request)
        response = HttpResponsePermanentRedirect(f"{origin}{_safe_full_path(request)}")
        response["Cache-Control"] = "max-age=3600"
        return response
