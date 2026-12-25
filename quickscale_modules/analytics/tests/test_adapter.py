"""Focused tests for the analytics manifest adapter.

The generic manifest boundary owns analytics' option defaults, normalization,
checks, and secret projections; these tests pin the adapter's remaining
contract — the off-switch transformation, the manifest-owned settings
surface, and the fail-closed boundary behaviour.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from quickscale_core.manifest import ManifestError, ResolvedOptions
from quickscale_core.module_wiring import ModuleWiringSpec

from quickscale_modules_analytics.adapter import (
    _analytics_manifest_adapter,
    _analytics_post_hook,
    get_manifest_adapter,
)


def test_get_manifest_adapter_returns_callable() -> None:
    assert callable(get_manifest_adapter())


@pytest.mark.parametrize(
    "options",
    [
        {"provider": ""},
        {"provider": "unknown"},
        {"posthog_host": ""},
        {"posthog_api_key_env_var": "lower_case"},
        {"anonymous_by_default": "yes"},
    ],
)
def test_invalid_supplied_options_are_refused(options: dict[str, object]) -> None:
    """Invalid values fail closed at the manifest boundary, before any hook."""
    with pytest.raises(ManifestError, match="modules.analytics."):
        _analytics_manifest_adapter(dict(options))


def test_disabled_analytics_keeps_apps_and_drops_public_urls() -> None:
    """Rule 1 (D3): off keeps apps/middleware/settings, drops URLs."""
    result = _analytics_manifest_adapter({"enabled": False})

    assert result.apps == ("quickscale_modules_analytics",)
    assert result.url_includes == ()
    assert result.pre_home_url_includes == ()
    assert result.settings["QS_ANALYTICS_ENABLED"] is False
    # The settings surface is retained, including the secret projections.
    assert (
        result.settings["QS_ANALYTICS_POSTHOG_API_KEY"] == "__QS_ENV__:POSTHOG_API_KEY"
    )
    # The host is the quickscale.yml value: blank by default, retained while disabled.
    assert result.settings["QS_ANALYTICS_POSTHOG_HOST"] == ""
    assert result.settings["POSTHOG_CSP_ORIGINS"] == ()


def test_manifest_wires_no_middleware() -> None:
    """The module ships no PostHog middleware in either enabled state."""
    host = {"posthog_host": "https://eu.i.posthog.com"}
    assert _analytics_manifest_adapter(host).middleware == ()
    assert _analytics_manifest_adapter({"enabled": False}).middleware == ()


def test_manifest_projects_secret_settings_from_env_var_names() -> None:
    result = _analytics_manifest_adapter({"posthog_host": "https://eu.i.posthog.com"})

    assert (
        result.settings["QS_ANALYTICS_POSTHOG_API_KEY"] == "__QS_ENV__:POSTHOG_API_KEY"
    )
    # The host is a plain quickscale.yml value, never an environment reference.
    assert result.settings["QS_ANALYTICS_POSTHOG_HOST"] == "https://eu.i.posthog.com"
    assert result.settings["POSTHOG_CSP_ORIGINS"] == (
        "https://eu.i.posthog.com",
        "https://eu-assets.i.posthog.com",
    )
    assert "QS_ANALYTICS_POSTHOG_HOST_OVERRIDE" not in result.settings
    assert "QS_ANALYTICS_POSTHOG_HOST_ENV_VAR" not in result.settings


def test_manifest_projects_configured_env_var_names() -> None:
    result = _analytics_manifest_adapter(
        {
            "posthog_api_key_env_var": "OPS_POSTHOG_KEY",
            "posthog_host": "https://eu.i.posthog.com",
        }
    )

    assert (
        result.settings["QS_ANALYTICS_POSTHOG_API_KEY"] == "__QS_ENV__:OPS_POSTHOG_KEY"
    )
    assert result.settings["QS_ANALYTICS_POSTHOG_HOST"] == "https://eu.i.posthog.com"


def test_manifest_owns_canonical_types() -> None:
    """Canonical boolean values survive the adapter without re-coercion."""
    result = _analytics_manifest_adapter(
        {"exclude_debug": False, "posthog_host": "https://eu.i.posthog.com"}
    )

    assert result.settings["QS_ANALYTICS_EXCLUDE_DEBUG"] is False


def test_post_hook_projects_csp_origins_when_enabled() -> None:
    """The hook projects derived origins and leaves the rest of the spec."""
    spec = ModuleWiringSpec(
        apps=("analytics",),
        url_includes=(("analytics/", "quickscale_modules_analytics.urls"),),
        settings={"QS_ANALYTICS_ENABLED": True},
    )

    result = _analytics_post_hook(
        spec,
        ResolvedOptions({"enabled": True, "posthog_host": "https://eu.i.posthog.com"}),
    )

    assert result is not spec
    assert result.apps == spec.apps
    assert result.url_includes == spec.url_includes
    assert result.settings["POSTHOG_CSP_ORIGINS"] == (
        "https://eu.i.posthog.com",
        "https://eu-assets.i.posthog.com",
    )


@patch("quickscale_modules_analytics.adapter.build_generic_manifest_spec")
def test_adapter_delegates_to_generic_manifest(mock_build: MagicMock) -> None:
    mock_build.return_value = ModuleWiringSpec()
    result = _analytics_manifest_adapter({"enabled": True})
    mock_build.assert_called_once_with(
        "analytics", {"enabled": True}, post_hook=_analytics_post_hook
    )
    assert isinstance(result, ModuleWiringSpec)
