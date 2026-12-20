"""Project-contract Railway service-settings parsing.

Split out of :mod:`quickscale_core.manifest.loader_sections`; the loader facade
reads the typed block through the same project-contract entry point.
"""

from __future__ import annotations

from typing import Any

from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.manifest.schema import (
    RAILWAY_RESTART_POLICY_TYPES,
    RailwayServiceSettings,
)


#: The keys the top-level ``railway`` service-settings block declares.
_RAILWAY_SETTINGS_KEYS = frozenset(
    {
        "startCommand",
        "preDeployCommand",
        "healthcheckPath",
        "healthcheckTimeout",
        "restartPolicyType",
        "restartPolicyMaxRetries",
    }
)


def _railway_required_keys(raw: dict[str, Any]) -> None:
    """Refuse an unknown or missing key in the closed-world railway block."""
    unknown = [key for key in raw if key not in _RAILWAY_SETTINGS_KEYS]
    if unknown:
        raise ManifestError(
            f"'railway' declares unknown key {unknown[0]!r} "
            f"(allowed: {', '.join(sorted(_RAILWAY_SETTINGS_KEYS))})"
        )
    missing = [key for key in _RAILWAY_SETTINGS_KEYS if key not in raw]
    if missing:
        raise ManifestError(
            f"'railway' is missing required key {missing[0]!r} "
            f"(required: {', '.join(sorted(_RAILWAY_SETTINGS_KEYS))})"
        )


def _railway_non_empty_string(raw: dict[str, Any], key: str, label: str) -> str:
    """Return a required non-blank string railway value."""
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise ManifestError(f"{label} must be a non-empty string")
    return value


def _railway_pre_deploy_command(raw: dict[str, Any]) -> tuple[str, ...]:
    """Return the required non-empty pre-deploy command list."""
    value = raw["preDeployCommand"]
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(entry, str) and entry.strip() for entry in value)
    ):
        raise ManifestError(
            "'railway.preDeployCommand' must be a non-empty list of non-empty strings"
        )
    return tuple(value)


def _railway_healthcheck_path(raw: dict[str, Any]) -> str:
    """Return the required absolute readiness path."""
    value = raw["healthcheckPath"]
    if not isinstance(value, str) or not value.startswith("/"):
        raise ManifestError(
            "'railway.healthcheckPath' must be a string starting with '/'"
        )
    return value


def _railway_positive_int(raw: dict[str, Any], key: str, label: str) -> int:
    """Return a required positive integer railway value."""
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ManifestError(f"{label} must be a positive integer")
    return value


def _railway_restart_policy(raw: dict[str, Any]) -> str:
    """Return the required restart policy accepted by Railway."""
    value = raw["restartPolicyType"]
    if not isinstance(value, str) or value not in RAILWAY_RESTART_POLICY_TYPES:
        raise ManifestError(
            "'railway.restartPolicyType' must be one of "
            f"{', '.join(sorted(RAILWAY_RESTART_POLICY_TYPES))} (got {value!r})"
        )
    return value


def _railway_non_negative_int(raw: dict[str, Any], key: str, label: str) -> int:
    """Return a required non-negative integer railway value."""
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ManifestError(f"{label} must be a non-negative integer")
    return value


def _parse_railway_service_settings(
    data: dict[str, Any],
) -> RailwayServiceSettings | None:
    """Parse the optional top-level ``railway`` service-settings block.

    The block is closed-world: every key is required, an unknown key is
    refused, and each value is checked against the type the generated
    ``.railway/railway.py`` declares.  An absent block returns ``None``
    so an older declaration stays readable; the generator and the deploy
    refuse a declaration without it.
    """
    raw = data.get("railway")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ManifestError("'railway' must be a mapping of service settings")
    _railway_required_keys(raw)
    return RailwayServiceSettings(
        start_command=_railway_non_empty_string(
            raw, "startCommand", "'railway.startCommand'"
        ),
        pre_deploy_command=_railway_pre_deploy_command(raw),
        healthcheck_path=_railway_healthcheck_path(raw),
        healthcheck_timeout=_railway_positive_int(
            raw, "healthcheckTimeout", "'railway.healthcheckTimeout'"
        ),
        restart_policy_type=_railway_restart_policy(raw),
        restart_policy_max_retries=_railway_non_negative_int(
            raw,
            "restartPolicyMaxRetries",
            "'railway.restartPolicyMaxRetries'",
        ),
    )
