"""Controls for the derived PostHog CSP origins helper (``_csp.py``)."""

from __future__ import annotations

import pytest

from quickscale_modules_analytics._csp import (
    derive_posthog_csp_origins,
    posthog_csp_origins,
    posthog_host_is_derivable,
)


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        (
            "https://us.i.posthog.com",
            ("https://us.i.posthog.com", "https://us-assets.i.posthog.com"),
        ),
        (
            "https://eu.i.posthog.com",
            ("https://eu.i.posthog.com", "https://eu-assets.i.posthog.com"),
        ),
        ("https://posthog.example.com", ("https://posthog.example.com",)),
        (
            "https://eu.i.posthog.com:443",
            ("https://eu.i.posthog.com:443", "https://eu-assets.i.posthog.com:443"),
        ),
        ("http://localhost:8000", ("http://localhost:8000",)),
        ("https://proxy.example.com/", ("https://proxy.example.com",)),
    ],
)
def test_derive_posthog_csp_origins_exact_shapes(host, expected) -> None:
    """Cloud hosts gain their assets origin; every other host serves both itself."""
    assert derive_posthog_csp_origins(host) == expected
    assert posthog_host_is_derivable(host) is True
    assert posthog_csp_origins(enabled=True, host=host) == expected


@pytest.mark.parametrize(
    "host",
    [
        "",
        "   ",
        "not-a-url",
        "ftp://example.com",
        "https://example.com:0",
        "https://example.com:65536",
        "https://example.com:",
        "https://user:secret@example.com",
        "https://example.com/ingest",
        "https://example.com?region=eu",
        "https://example.com#fragment",
        "https://*.example.com",
        "https://tést.example.com",
        "https://foo_bar.example.com",
        "https://-bad.example.com",
        "https://app.posthog.com",
        "https://eu.posthog.com",
        "https://us.posthog.com",
        "https://us-assets.posthog.com",
        "https://eu-assets.posthog.com",
        "https://eu.i.posthog.com:8443",
        "eu.i.posthog.com:8443",
        "https://eu.i.posthog.com:80",
        "https://eu-assets.i.posthog.com",
        "https://us-assets.i.posthog.com:443",
        "https://app.i.posthog.com",
        "https://[::1]:8000",
        "https://[123]",
        "https://" + "a" * 64 + ".example.com",
        "https://" + "a" * 57 + ".i.posthog.com",
        "https://a.b.i.posthog.com",
        "https://ſ.example.com",
    ],
)
def test_unmappable_hosts_derive_no_origins(host) -> None:
    """Shapes the derivation cannot map yield nothing and never raise."""
    assert derive_posthog_csp_origins(host) is None
    assert posthog_host_is_derivable(host) is False
    assert posthog_csp_origins(enabled=True, host=host) == ()


def test_disabled_analytics_adds_no_origins() -> None:
    """Disabled analytics keeps its settings but permits no PostHog origins."""
    assert posthog_csp_origins(enabled=False, host="https://eu.i.posthog.com") == ()
    assert posthog_csp_origins(host="https://eu.i.posthog.com") == ()


def test_non_cloud_region_is_a_custom_host_single_origin() -> None:
    """Only us/eu split origins; other regions serve assets from themselves.

    The pinned browser SDK routes only its known us/eu regions to
    separate assets endpoints, so a long custom region derives the single
    ingestion origin, and a 57-char region derives none.
    """
    region56 = "a" * 56
    host = f"https://{region56}.i.posthog.com"
    assert derive_posthog_csp_origins(host) == (host,)
    assert derive_posthog_csp_origins("https://" + "a" * 57 + ".i.posthog.com") is None
