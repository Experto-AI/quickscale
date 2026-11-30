"""Canonical client-IP resolution shared by module and runtime code.

Generated settings supply ``USE_X_FORWARDED_FOR``/``TRUSTED_PROXY_COUNT`` for
this resolver and DRF ``NUM_PROXIES``.  Fresh projects normalize XFF in project
middleware before both paths; this resolver consumes the uppercase proxy
settings dynamically and still fails closed when called without that boundary.

Semantics:
* When ``USE_X_FORWARDED_FOR`` is truthy and ``TRUSTED_PROXY_COUNT > 0``,
  resolve the real client IP from the ``X-Forwarded-For`` chain (counting
  ``-TRUSTED_PROXY_COUNT`` from the right, matching DRF NUM_PROXIES).
* Otherwise fall back to ``request.META.get("REMOTE_ADDR", "")``.
* A chain shorter than the declared proxy count also falls back to
  ``REMOTE_ADDR`` (fail-closed — never trust a potentially spoofed leftmost
  address).
"""

from __future__ import annotations


def _trusted_proxy_settings() -> tuple[bool, int]:
    """Read and validate the trusted-proxy settings, failing loud when absent."""
    from django.conf import settings
    from django.core.exceptions import ImproperlyConfigured

    try:
        use_xff = settings.USE_X_FORWARDED_FOR
    except AttributeError as exc:
        raise ImproperlyConfigured("USE_X_FORWARDED_FOR setting is required.") from exc

    if not isinstance(use_xff, bool):
        raise ImproperlyConfigured(
            f"USE_X_FORWARDED_FOR must be a bool, got {use_xff!r}"
        )

    try:
        proxy_count = settings.TRUSTED_PROXY_COUNT
    except AttributeError as exc:
        raise ImproperlyConfigured("TRUSTED_PROXY_COUNT setting is required.") from exc

    if isinstance(proxy_count, bool) or not isinstance(proxy_count, int):
        raise ImproperlyConfigured(
            f"TRUSTED_PROXY_COUNT must be a non-negative integer, got {proxy_count!r}"
        )
    if proxy_count < 0:
        raise ImproperlyConfigured(
            f"TRUSTED_PROXY_COUNT must be a non-negative integer, got {proxy_count}"
        )
    return use_xff, proxy_count


def _forwarded_client_ip(request: object, proxy_count: int) -> str:
    """Resolve the client IP from the X-Forwarded-For chain, counting from the right."""
    x_forwarded_for: str = (
        request.META.get("HTTP_X_FORWARDED_FOR", "")  # type: ignore[attr-defined]
    ).strip()
    if not x_forwarded_for:
        return request.META.get("REMOTE_ADDR", "")  # type: ignore[attr-defined]

    ips = [ip.strip() for ip in x_forwarded_for.split(",") if ip.strip()]
    if len(ips) >= proxy_count:
        return ips[-proxy_count]

    return request.META.get("REMOTE_ADDR", "")  # type: ignore[attr-defined]


def get_client_ip(request: object) -> str:
    """Return the canonical client IP address for *request*.

    When ``USE_X_FORWARDED_FOR`` is enabled and a positive
    ``TRUSTED_PROXY_COUNT`` is configured, resolves the real
    client IP from the ``X-Forwarded-For`` header chain.

    In all other cases — including the default configuration of
    ``USE_X_FORWARDED_FOR=False`` and/or ``TRUSTED_PROXY_COUNT=0`` —
    returns ``request.META.get("REMOTE_ADDR", "")``, preserving
    single-host behaviour with no configuration change.

    Raises ``ImproperlyConfigured`` when either trusted-proxy setting is
    missing or invalid instead of silently defaulting.
    """
    use_xff, proxy_count = _trusted_proxy_settings()
    if not use_xff or proxy_count <= 0:
        return request.META.get("REMOTE_ADDR", "")  # type: ignore[attr-defined]
    return _forwarded_client_ip(request, proxy_count)


class ClientIPThrottleMixin:
    """Provide the canonical client identity hook for request throttles.

    The mixin intentionally has no framework dependency.  A framework-specific
    throttle can combine it with its own throttle base class while keeping
    client-IP selection and fail-loud proxy-setting validation in this module.
    """

    def get_ident(self, request: object) -> str:
        """Return the client identity selected by :func:`get_client_ip`."""
        return get_client_ip(request)
