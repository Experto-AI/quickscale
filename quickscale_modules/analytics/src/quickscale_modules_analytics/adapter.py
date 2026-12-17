"""Module-owned analytics manifest adapter."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from quickscale_core.runtime import (
    ModuleWiringSpec,
    ResolvedOptions,
    build_generic_manifest_spec,
)

from quickscale_modules_analytics._csp import posthog_csp_origins


def _analytics_post_hook(
    spec: ModuleWiringSpec, resolved: ResolvedOptions
) -> ModuleWiringSpec:
    """Project the derived PostHog CSP origins; apply the off-switch.

    The exact origins for the configured host (ingestion plus the assets
    origin a cloud host serves lazy scripts from) land in the neutral
    ``POSTHOG_CSP_ORIGINS`` projected setting, which the generated
    ``settings/base.py`` spreads into ``script-src`` and ``connect-src`` —
    the storage ``PUBLIC_MEDIA_URL`` precedent, so core templates read no
    module setting. Disabled analytics projects no origins and, per rule 1
    (D3), keeps apps, middleware and settings while dropping its public
    URLs.
    """
    settings = {
        **spec.settings,
        "POSTHOG_CSP_ORIGINS": posthog_csp_origins(
            enabled=bool(resolved.enabled),
            host=resolved.posthog_host,
        ),
    }
    if resolved.enabled:
        return replace(spec, settings=settings)
    return replace(
        spec,
        settings=settings,
        pre_home_url_includes=(),
        url_includes=(),
    )


def _analytics_manifest_adapter(
    options: dict[str, Any],
    *,
    project_package: str | None = None,
) -> ModuleWiringSpec:
    """Build a ModuleWiringSpec for analytics via its manifest."""
    del project_package
    return build_generic_manifest_spec(
        "analytics",
        options,
        post_hook=_analytics_post_hook,
    )


def get_manifest_adapter() -> Any:
    """Return the analytics module's manifest adapter callable."""
    return _analytics_manifest_adapter
