"""Derived PostHog CSP origins projected into the generated CSP.

The analytics adapter projects the exact origins returned here as the
neutral ``POSTHOG_CSP_ORIGINS`` setting at wiring time, and the generated
``settings/base.py`` spreads them into ``script-src`` and ``connect-src``
(the storage ``PUBLIC_MEDIA_URL`` precedent, so core templates read no
module setting). This derivation is deliberately total: it reads no Django
settings, imports only the standard library, and never raises, so a
blank or unmappable host yields no origins; live startup refuses that host
instead (the ``quickscale_analytics.E004`` check in ``checks.py`` shares
this derivation).
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

_CLOUD_INGESTION_PATTERN = re.compile(
    r"^([a-z0-9](?:[a-z0-9-]{0,54}[a-z0-9])?)\.i\.posthog\.com$"
)

# A literal DNS hostname (the same exact form the media CSP sources accept):
# never a wildcard, underscore, empty label or raw internationalized name,
# none of which is a valid exact CSP host source as written.
_DNS_HOSTNAME_PATTERN = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
)

# PostHog dashboard hosts are not ingestion endpoints; both SDKs silently
# canonicalize every cloud app alias to its ingestion host, so accepting an
# alias here would retarget events away from the configured host.
_CLOUD_APP_HOSTS = frozenset(
    {
        "app.posthog.com",
        "eu.posthog.com",
        "us.posthog.com",
        "eu-assets.posthog.com",
        "us-assets.posthog.com",
        "app.i.posthog.com",
    }
)


def _parse_host(host: object) -> tuple[str, str, int | None] | None:
    """Return ``(scheme, hostname, port)`` for a mappable host, else ``None``."""
    text = str(host or "").strip()
    if not text:
        return None
    try:
        parsed = urlsplit(text)
        port = parsed.port
        hostname = parsed.hostname
    except ValueError:
        return None
    if not hostname:
        return None
    # IPv6 literals are rejected by the DNS form below: browsers ignore
    # bracketed sources in CSP host-source lists (the media helper refuses
    # them the same way), so an IPv6 ingestion host is unmappable here and
    # startup refuses it instead of projecting a dead source.
    if not _DNS_HOSTNAME_PATTERN.fullmatch(hostname):
        return None
    if (
        parsed.scheme not in {"http", "https"}
        or hostname in _CLOUD_APP_HOSTS
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or parsed.netloc.endswith(":")
        or (port is not None and not 1 <= port <= 65535)
    ):
        return None
    return parsed.scheme, hostname, port


def _origin(scheme: str, hostname: str, port: int | None) -> str:
    host = f"[{hostname}]" if ":" in hostname else hostname
    origin = f"{scheme}://{host}"
    if port is not None:
        origin = f"{origin}:{port}"
    return origin


def derive_posthog_csp_origins(host: object) -> tuple[str, ...] | None:
    """Return the exact CSP origins for ``host``, or ``None`` if unmappable.

    A PostHog cloud ingestion host (``<region>.i.posthog.com``) also serves
    its lazily loaded scripts from ``<region>-assets.i.posthog.com``; every
    other valid host (self-hosted, reverse proxy) serves assets from itself,
    so both origins coincide and are returned once.
    """
    parsed = _parse_host(host)
    if parsed is None:
        return None
    scheme, hostname, port = parsed
    ingestion = _origin(scheme, hostname, port)
    cloud_match = _CLOUD_INGESTION_PATTERN.match(hostname)
    if cloud_match is None:
        # A cloud-shaped host whose region label the derivation cannot map
        # (for example an overlong region whose assets label would exceed
        # the DNS limit) is unmappable, not a self-host.
        if hostname.endswith(".i.posthog.com"):
            return None
        return (ingestion,)
    region = cloud_match.group(1)
    if region.endswith("-assets"):
        # The assets endpoint itself is not an ingestion endpoint: the
        # browser SDK rewrites capture from it to the ingestion host, which
        # the projected origins below would not allow.
        return None
    if region not in {"us", "eu"}:
        # The pinned browser SDK routes only its known us/eu cloud regions
        # to separate ingestion/assets endpoints; every other
        # ``.i.posthog.com`` shape is a custom host served from itself, so
        # a single origin is the exact derivation for it.
        return (ingestion,)
    if scheme != "https" or port not in (None, 443):
        # The browser SDK forces https and the default port for known
        # cloud regions, so an http or non-default-port cloud origin
        # would permit a dead source while real requests stay blocked;
        # refuse the shape instead.  An explicit ``:443`` names the same
        # browser origin and is kept.
        return None
    assets = _origin(scheme, f"{region}-assets.i.posthog.com", port)
    return (ingestion, assets) if assets != ingestion else (ingestion,)


def posthog_host_is_derivable(host: object) -> bool:
    """Return whether ``host`` maps to exact PostHog CSP origins."""
    return derive_posthog_csp_origins(host) is not None


def posthog_csp_origins(
    *,
    enabled: object = False,
    host: object = "",
) -> tuple[str, ...]:
    """Return the PostHog origins the adapter projects, never raising.

    Disabled analytics and blank or unmappable hosts contribute no origins;
    the live startup check refuses an enabled runtime whose host cannot be
    derived. The adapter passes the resolved ``enabled`` and
    ``posthog_host`` values here.
    """
    if not enabled:
        return ()
    return derive_posthog_csp_origins(host) or ()


__all__ = [
    "derive_posthog_csp_origins",
    "posthog_csp_origins",
    "posthog_host_is_derivable",
]
