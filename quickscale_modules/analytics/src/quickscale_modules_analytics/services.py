"""Runtime capture helpers for the QuickScale analytics module."""

from __future__ import annotations

import json
import logging
from threading import Lock
from typing import Any, Protocol, cast
from uuid import uuid4

import posthog
from django.conf import settings
from django.http import HttpRequest

from quickscale_modules_analytics._csp import posthog_host_is_derivable
from quickscale_modules_analytics._settings import (
    AnalyticsRuntimeSettingsSnapshot as AnalyticsRuntimeSettingsSnapshot,
    get_analytics_runtime_settings as get_analytics_runtime_settings,
)


logger = logging.getLogger(__name__)

ANALYTICS_PROVIDER_POSTHOG = "posthog"

# Rule 22: the session holds only this module-generated random identifier.
# The live session credential is never read to build an outbound value.
_ANONYMOUS_SESSION_KEY = "quickscale_analytics:anonymous_id"

_ANONYMOUS_DISTINCT_ID_PREFIX = "anonymous:"


class AnalyticsClient(Protocol):
    """Minimal PostHog client protocol used by the runtime helpers."""

    disabled: bool

    def capture(
        self,
        event: str,
        *,
        distinct_id: str,
        properties: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Any: ...

    def shutdown(self) -> None: ...


_CLIENT_LOCK = Lock()
_ANALYTICS_CLIENT: AnalyticsClient | None = None
_ANALYTICS_LAST_SETTINGS: AnalyticsRuntimeSettingsSnapshot | None = None
_ANALYTICS_DISABLED_REASON: str = "unconfigured"


def _close_existing_client() -> None:
    global _ANALYTICS_CLIENT

    shutdown = getattr(_ANALYTICS_CLIENT, "shutdown", None)
    if callable(shutdown):
        try:
            shutdown()
        except Exception:
            logger.debug("QuickScale analytics client shutdown failed.", exc_info=True)
    _ANALYTICS_CLIENT = None


def _set_disabled_state(
    snapshot: AnalyticsRuntimeSettingsSnapshot,
    reason: str,
) -> bool:
    global _ANALYTICS_LAST_SETTINGS, _ANALYTICS_DISABLED_REASON

    _close_existing_client()
    _ANALYTICS_LAST_SETTINGS = snapshot
    _ANALYTICS_DISABLED_REASON = reason
    return False


def _request_is_staff(request: HttpRequest | None) -> bool:
    user = getattr(request, "user", None)
    return bool(
        user is not None
        and getattr(user, "is_authenticated", False)
        and getattr(user, "is_staff", False)
    )


def analytics_enabled_for_request(
    request: HttpRequest | None,
    *,
    runtime_settings: AnalyticsRuntimeSettingsSnapshot | None = None,
) -> bool:
    """Return whether analytics should be exposed for the current request."""
    snapshot = runtime_settings or get_analytics_runtime_settings()
    if not snapshot.enabled:
        return False
    if snapshot.provider != ANALYTICS_PROVIDER_POSTHOG:
        return False
    if snapshot.exclude_debug and bool(settings.DEBUG):
        return False
    if snapshot.exclude_staff and _request_is_staff(request):
        return False
    return bool(snapshot.resolve_posthog_api_key())


def configure_analytics_client() -> bool:
    """Initialize or disable the PostHog client based on current settings."""
    global _ANALYTICS_CLIENT, _ANALYTICS_LAST_SETTINGS, _ANALYTICS_DISABLED_REASON

    snapshot = get_analytics_runtime_settings()
    with _CLIENT_LOCK:
        if snapshot == _ANALYTICS_LAST_SETTINGS:
            return _ANALYTICS_CLIENT is not None and not bool(
                getattr(_ANALYTICS_CLIENT, "disabled", False)
            )

        if not snapshot.enabled:
            return _set_disabled_state(snapshot, "disabled")

        if snapshot.provider != ANALYTICS_PROVIDER_POSTHOG:
            logger.warning("QuickScale analytics only supports the PostHog provider.")
            return _set_disabled_state(snapshot, "unsupported-provider")

        if snapshot.exclude_debug and bool(settings.DEBUG):
            return _set_disabled_state(snapshot, "debug-excluded")

        api_key = snapshot.resolve_posthog_api_key()
        if not api_key:
            return _set_disabled_state(snapshot, "missing-api-key")

        host = snapshot.resolve_posthog_host()
        if not posthog_host_is_derivable(host):
            # The startup check refuses this host for a live runtime; never
            # hand a blank or unmappable host to the SDK, whose own default
            # would silently retarget events to another cloud.
            logger.warning(
                "QuickScale analytics capture remains disabled because the "
                "configured PostHog host is blank or unmappable. Set "
                "posthog_host in quickscale.yml."
            )
            return _set_disabled_state(snapshot, "invalid-host")

        posthog_module = posthog

        try:
            factory = getattr(posthog_module, "Posthog", None)
            if callable(factory):
                client = cast(
                    AnalyticsClient,
                    factory(
                        project_api_key=api_key,
                        host=host,
                        sync_mode=False,
                        disabled=False,
                        disable_geoip=True,
                    ),
                )
            else:
                client = cast(AnalyticsClient, posthog_module)
                if hasattr(client, "project_api_key"):
                    client.project_api_key = api_key
                if hasattr(client, "host"):
                    client.host = host
                if hasattr(client, "disabled"):
                    client.disabled = False

            _close_existing_client()
            _ANALYTICS_CLIENT = client
            _ANALYTICS_LAST_SETTINGS = snapshot
            _ANALYTICS_DISABLED_REASON = "active"
            return True
        except Exception:
            logger.warning(
                "QuickScale analytics failed to initialize the PostHog client. Analytics capture remains disabled.",
                exc_info=bool(settings.DEBUG),
            )
            return _set_disabled_state(snapshot, "init-error")


def is_analytics_active() -> bool:
    """Return whether analytics capture is active for the current settings."""
    snapshot = get_analytics_runtime_settings()
    if snapshot != _ANALYTICS_LAST_SETTINGS:
        configure_analytics_client()
    return _ANALYTICS_CLIENT is not None and not bool(
        getattr(_ANALYTICS_CLIENT, "disabled", False)
    )


#: The browser bundle reads its config from the JSON block with this id.
ANALYTICS_CONFIG_BLOCK_ID = "quickscale-analytics"

#: JSON text embedded in a script block must not be able to close it.
_JSON_HTML_ESCAPES = {
    ord("<"): "\\u003C",
    ord(">"): "\\u003E",
    ord("&"): "\\u0026",
}


def get_template_analytics_json(request: HttpRequest | None = None) -> str:
    """Return the template analytics config as script-safe JSON text."""
    payload = get_template_analytics_context(request)
    return json.dumps(payload, sort_keys=True).translate(_JSON_HTML_ESCAPES)


def analytics_public_config_block(
    request: HttpRequest | None,
) -> tuple[str, str]:
    """Return this module's shell config block as ``(id, JSON text)``."""
    return ANALYTICS_CONFIG_BLOCK_ID, get_template_analytics_json(request)


def get_template_analytics_context(
    request: HttpRequest | None = None,
) -> dict[str, object]:
    """Return template-safe analytics config for manual template adoption."""
    snapshot = get_analytics_runtime_settings()
    enabled = analytics_enabled_for_request(request, runtime_settings=snapshot)
    return {
        "enabled": enabled,
        "provider": snapshot.provider,
        "posthog_api_key": snapshot.resolve_posthog_api_key() if enabled else "",
        "posthog_api_key_env_var": snapshot.posthog_api_key_env_var,
        "posthog_host": snapshot.resolve_posthog_host() if enabled else "",
        "exclude_debug": snapshot.exclude_debug,
        "exclude_staff": snapshot.exclude_staff,
        "anonymous_by_default": snapshot.anonymous_by_default,
    }


def _anonymous_distinct_id(request: HttpRequest) -> str:
    """Return a random, session-persisted anonymous distinct ID.

    Rule 22: the identifier is generated here and never read from the
    session's credential.  Persisting it in the session keeps one browser's
    events correlated; a session that cannot be read or written still
    receives a fresh random ID for the one capture.
    """
    session = getattr(request, "session", None)
    if session is not None:
        try:
            anonymous_id = session.get(_ANONYMOUS_SESSION_KEY)
            if not anonymous_id:
                anonymous_id = uuid4().hex
                session[_ANONYMOUS_SESSION_KEY] = anonymous_id
            return f"{_ANONYMOUS_DISTINCT_ID_PREFIX}{anonymous_id}"
        except Exception:
            logger.debug(
                "QuickScale analytics could not persist an anonymous ID.",
                exc_info=True,
            )
    return f"{_ANONYMOUS_DISTINCT_ID_PREFIX}{uuid4().hex}"


def get_distinct_id(request: HttpRequest) -> str:
    """Return the distinct ID the runtime anonymity policy selects.

    Rule 22: the identifier is never derived from ``request``'s session
    credential.  A signed-in user is named by the stable non-secret primary
    key when authenticated identity linkage is enabled, and every other
    caller by a random identifier this module generates and stores.
    """
    snapshot = get_analytics_runtime_settings()
    if snapshot.exclude_staff and _request_is_staff(request):
        return ""

    user = getattr(request, "user", None)
    if (
        not snapshot.anonymous_by_default
        and user is not None
        and getattr(user, "is_authenticated", False)
        and getattr(user, "pk", None) is not None
    ):
        return str(user.pk)

    return _anonymous_distinct_id(request)


def capture_event(
    *,
    distinct_id: str,
    event: str,
    properties: dict[str, Any] | None = None,
) -> None:
    """Capture an analytics event safely, never raising to callers.

    Rule 22: this is the module's only capture entry point, so the sending
    module names its own event; rule 23's listed exception keeps it
    best-effort, because a vendor outage must not fail a request.
    """
    # A blank distinct ID never captures: the 8.x SDK would otherwise treat
    # it as missing, synthesize a personless ID, and send the event under it.
    if (
        not distinct_id
        or not distinct_id.strip()
        or not event
        or not is_analytics_active()
    ):
        return

    capture = getattr(_ANALYTICS_CLIENT, "capture", None)
    if not callable(capture):
        return

    payload = dict(properties or {})
    capture_options: dict[str, Any] = {}
    if distinct_id.startswith(_ANONYMOUS_DISTINCT_ID_PREFIX):
        # An anonymous distinct ID supplied without this option creates a
        # PostHog person profile; the option marks the event personless.
        # Identified captures keep the SDK default person handling.
        capture_options["options"] = {"process_person_profile": False}
    try:
        capture(
            distinct_id=distinct_id,
            event=event,
            properties=payload,
            **capture_options,
        )
    except Exception:
        logger.warning(
            "QuickScale analytics failed to capture event '%s'.",
            event,
            exc_info=bool(settings.DEBUG),
        )


def is_enabled() -> bool:
    """Return whether the module is enabled by ``QS_ANALYTICS_ENABLED``.

    Rule 4: the question a caller asks before using an optional module;
    rule 3: the declared setting is read directly, with no default.
    """
    return bool(settings.QS_ANALYTICS_ENABLED)


__all__ = [
    "ANALYTICS_CONFIG_BLOCK_ID",
    "ANALYTICS_PROVIDER_POSTHOG",
    "analytics_enabled_for_request",
    "analytics_public_config_block",
    "capture_event",
    "configure_analytics_client",
    "get_distinct_id",
    "get_template_analytics_context",
    "get_template_analytics_json",
    "is_analytics_active",
    "is_enabled",
]
