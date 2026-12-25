"""Tests for analytics runtime services."""

from __future__ import annotations

import inspect
import logging
import warnings
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import posthog
import pytest
from django.contrib.auth import get_user_model
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory, override_settings

from quickscale_modules_analytics import services


class DummyClient:
    """Minimal fake PostHog client used by service tests."""

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.captures: list[tuple[str, str, dict[str, Any] | None]] = []
        self.capture_kwargs: list[dict[str, Any]] = []
        self.disabled = kwargs.get("disabled", False)
        self.shutdown_called = False

    def capture(
        self,
        distinct_id: str,
        event: str,
        properties: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        self.capture_kwargs.append(dict(kwargs))
        self.captures.append((distinct_id, event, properties))

    def shutdown(self) -> None:
        self.shutdown_called = True


class DummyPosthogModule:
    """Fake PostHog module exposing the constructor used by services."""

    def __init__(self) -> None:
        self.clients: list[DummyClient] = []

    def Posthog(self, **kwargs: Any) -> DummyClient:
        client = DummyClient(**kwargs)
        self.clients.append(client)
        return client


class LegacyPosthogModule:
    """Fallback PostHog module shape without a constructor helper."""

    def __init__(self) -> None:
        self.project_api_key = ""
        self.host = ""
        self.disabled = True

    def capture(self, *args: Any, **kwargs: Any) -> None:
        del args, kwargs

    def shutdown(self) -> None:
        return None


class BrokenShutdownClient(DummyClient):
    """Client whose shutdown path raises to exercise the defensive branch."""

    def shutdown(self) -> None:
        raise RuntimeError("boom")


class TypeErrorCaptureClient:
    """Client whose capture path raises TypeError, as a mismatched SDK would."""

    def __init__(self) -> None:
        self.disabled = False

    def capture(self, *args: Any, **kwargs: Any) -> None:
        del args, kwargs
        raise TypeError("unexpected keyword argument")


class BrokenCaptureClient:
    """Client whose capture path fails immediately."""

    def __init__(self) -> None:
        self.disabled = False

    def capture(self, *args: Any, **kwargs: Any) -> None:
        del args, kwargs
        raise RuntimeError("capture failed")


@pytest.fixture(autouse=True)
def reset_analytics_state() -> None:
    """Reset global analytics client state between tests."""
    services._close_existing_client()
    services._ANALYTICS_LAST_SETTINGS = None
    services._ANALYTICS_DISABLED_REASON = "unconfigured"
    yield
    services._close_existing_client()
    services._ANALYTICS_LAST_SETTINGS = None
    services._ANALYTICS_DISABLED_REASON = "unconfigured"


def _add_session(request) -> None:
    middleware = SessionMiddleware(lambda _: None)
    middleware.process_request(request)
    request.session.save()


def _snapshot(**overrides: Any) -> services.AnalyticsRuntimeSettingsSnapshot:
    """Build a runtime snapshot with sensible analytics defaults."""
    defaults: dict[str, Any] = {
        "enabled": True,
        "provider": services.ANALYTICS_PROVIDER_POSTHOG,
        "posthog_api_key_env_var": "POSTHOG_API_KEY",
        "posthog_host": "https://us.i.posthog.com",
        "exclude_debug": False,
        "exclude_staff": False,
        "anonymous_by_default": True,
    }
    defaults.update(overrides)
    return services.AnalyticsRuntimeSettingsSnapshot(**defaults)


def test_close_existing_client_swallow_shutdown_errors(caplog) -> None:
    """Analytics shutdown failures should never leak to callers."""
    services._ANALYTICS_CLIENT = BrokenShutdownClient()

    caplog.set_level(logging.DEBUG, logger=services.__name__)
    services._close_existing_client()

    assert services._ANALYTICS_CLIENT is None
    assert "client shutdown failed" in caplog.text


def test_analytics_enabled_for_request_rejects_disabled_and_unsupported_snapshots() -> (
    None
):
    """Disabled runtimes and unsupported providers must stay template-inactive."""
    assert (
        services.analytics_enabled_for_request(
            None, runtime_settings=_snapshot(enabled=False)
        )
        is False
    )
    assert (
        services.analytics_enabled_for_request(
            None, runtime_settings=_snapshot(provider="plausible")
        )
        is False
    )


@override_settings(DEBUG=True)
def test_analytics_enabled_for_request_rejects_debug_requests_when_excluded() -> None:
    """DEBUG exclusion should suppress analytics exposure even with valid config."""
    assert (
        services.analytics_enabled_for_request(
            None, runtime_settings=_snapshot(exclude_debug=True)
        )
        is False
    )


@override_settings(DEBUG=True, QS_ANALYTICS_EXCLUDE_DEBUG=True)
def test_configure_analytics_client_disables_in_debug_mode() -> None:
    """Analytics should stay disabled in DEBUG mode when exclude_debug is true."""
    assert services.configure_analytics_client() is False
    assert services.is_analytics_active() is False


@override_settings(DEBUG=False, QS_ANALYTICS_EXCLUDE_DEBUG=False)
def test_configure_analytics_client_disables_when_api_key_missing() -> None:
    """Missing PostHog API keys should disable runtime capture without warnings."""
    with warnings.catch_warnings(record=True) as caught_warnings:
        warnings.simplefilter("always")
        assert services.configure_analytics_client() is False

    assert caught_warnings == []
    assert services._ANALYTICS_DISABLED_REASON == "missing-api-key"
    assert services.is_analytics_active() is False


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
    QS_ANALYTICS_POSTHOG_HOST="",
)
def test_configure_analytics_client_disables_on_blank_host() -> None:
    """A blank configured host disables capture; it never falls back to a default cloud."""
    assert services.configure_analytics_client() is False

    assert services._ANALYTICS_DISABLED_REASON == "invalid-host"
    assert services.is_analytics_active() is False


@override_settings(DEBUG=False, QS_ANALYTICS_ENABLED=False)
def test_configure_analytics_client_disables_when_runtime_is_off() -> None:
    """Disabled analytics settings should keep the client in an explicit off state."""
    assert services.configure_analytics_client() is False
    assert services._ANALYTICS_DISABLED_REASON == "disabled"


def test_configure_analytics_client_missing_enabled_setting_raises_attribute_error() -> (
    None
):
    """Missing QS_ANALYTICS_ENABLED should raise AttributeError."""
    runtime_settings = SimpleNamespace(
        DEBUG=False,
        QS_ANALYTICS_EXCLUDE_DEBUG=False,
    )

    with (
        patch(
            "quickscale_modules_analytics._settings.settings",
            runtime_settings,
        ),
        pytest.raises(AttributeError, match="QS_ANALYTICS_ENABLED"),
    ):
        services.get_analytics_runtime_settings()


@override_settings(
    QS_ANALYTICS_ENABLED=True,
    QS_ANALYTICS_PROVIDER="posthog",
    QS_ANALYTICS_POSTHOG_API_KEY_ENV_VAR="POSTHOG_API_KEY",
    QS_ANALYTICS_POSTHOG_HOST="https://eu.i.posthog.com",
    QS_ANALYTICS_EXCLUDE_DEBUG=True,
    QS_ANALYTICS_EXCLUDE_STAFF=False,
    QS_ANALYTICS_ANONYMOUS_BY_DEFAULT=False,
)
def test_snapshot_from_settings_reads_declared_settings_directly() -> None:
    """Rule 42: annotated snapshot fields carry the validated values as-is."""
    snapshot = services.get_analytics_runtime_settings()

    assert snapshot.enabled is True
    assert snapshot.provider == "posthog"
    assert snapshot.posthog_api_key_env_var == "POSTHOG_API_KEY"
    assert snapshot.posthog_host == "https://eu.i.posthog.com"
    assert snapshot.exclude_debug is True
    assert snapshot.exclude_staff is False
    assert snapshot.anonymous_by_default is False


@override_settings(
    QS_ANALYTICS_ENABLED="false",
    QS_ANALYTICS_PROVIDER=123,
)
def test_snapshot_from_settings_does_not_coerce_wrong_typed_values() -> None:
    """Rule 42: startup validation refuses wrong types; the snapshot never coerces."""
    snapshot = services.get_analytics_runtime_settings()

    assert snapshot.enabled == "false"
    assert snapshot.provider == 123


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_PROVIDER="plausible",
)
def test_configure_analytics_client_rejects_unsupported_providers(caplog) -> None:
    """Only the approved PostHog provider should initialize."""
    caplog.set_level(logging.WARNING, logger=services.__name__)

    assert services.configure_analytics_client() is False

    assert services._ANALYTICS_DISABLED_REASON == "unsupported-provider"
    assert "only supports the PostHog provider" in caplog.text


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
    QS_ANALYTICS_POSTHOG_HOST="https://eu.i.posthog.com",
)
def test_configure_analytics_client_initializes_posthog_client() -> None:
    """Analytics should initialize a PostHog client from the applied settings."""
    fake_posthog = DummyPosthogModule()

    with patch(
        "quickscale_modules_analytics.services.posthog",
        fake_posthog,
    ):
        assert services.configure_analytics_client() is True

    assert services.is_analytics_active() is True
    assert len(fake_posthog.clients) == 1
    client = fake_posthog.clients[0]
    assert client.kwargs["project_api_key"] == "test-posthog-key"
    assert client.kwargs["host"] == "https://eu.i.posthog.com"
    assert client.kwargs["sync_mode"] is False
    assert client.kwargs["disabled"] is False
    assert client.kwargs["disable_geoip"] is True


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
)
def test_configure_analytics_client_reuses_cached_settings() -> None:
    """Repeated setup calls should short-circuit when the runtime snapshot is unchanged."""
    fake_posthog = DummyPosthogModule()

    with patch(
        "quickscale_modules_analytics.services.posthog",
        fake_posthog,
    ):
        assert services.configure_analytics_client() is True

    # Cached settings short-circuit before accessing services.posthog
    assert services.configure_analytics_client() is True


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
    QS_ANALYTICS_POSTHOG_HOST="https://eu.i.posthog.com",
)
def test_configure_analytics_client_supports_module_style_posthog_fallback() -> None:
    """Older module-style PostHog SDK shapes should still be configured safely."""
    legacy_module = LegacyPosthogModule()

    with patch(
        "quickscale_modules_analytics.services.posthog",
        legacy_module,
    ):
        assert services.configure_analytics_client() is True

    assert legacy_module.project_api_key == "test-posthog-key"
    assert legacy_module.host == "https://eu.i.posthog.com"
    assert legacy_module.disabled is False


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
)
def test_configure_analytics_client_handles_factory_initialization_errors(
    caplog,
) -> None:
    """SDK constructor failures should disable analytics without breaking startup."""

    class BrokenPosthogModule:
        def Posthog(self, **kwargs: Any) -> DummyClient:
            del kwargs
            raise RuntimeError("boom")

    caplog.set_level(logging.WARNING, logger=services.__name__)

    with patch(
        "quickscale_modules_analytics.services.posthog",
        BrokenPosthogModule(),
    ):
        assert services.configure_analytics_client() is False

    assert services._ANALYTICS_DISABLED_REASON == "init-error"
    assert "failed to initialize the PostHog client" in caplog.text


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
)
def test_capture_event_uses_active_client() -> None:
    """capture_event should forward events to the configured PostHog client."""
    fake_posthog = DummyPosthogModule()

    with patch(
        "quickscale_modules_analytics.services.posthog",
        fake_posthog,
    ):
        assert services.configure_analytics_client() is True

    services.capture_event(
        distinct_id="session:abc",
        event="custom_event",
        properties={"source": "test"},
    )

    assert fake_posthog.clients[0].captures == [
        ("session:abc", "custom_event", {"source": "test"})
    ]
    assert fake_posthog.clients[0].capture_kwargs == [{}]


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
)
def test_capture_event_marks_anonymous_captures_personless(
    rf: RequestFactory,
) -> None:
    """An anonymous distinct ID captures personless, creating no PostHog person."""
    fake_posthog = DummyPosthogModule()

    with patch(
        "quickscale_modules_analytics.services.posthog",
        fake_posthog,
    ):
        assert services.configure_analytics_client() is True

    request = rf.get("/")
    request.user = SimpleNamespace(is_authenticated=False, is_staff=False)
    distinct_id = services.get_distinct_id(request)
    assert distinct_id.startswith("anonymous:")

    services.capture_event(
        distinct_id=distinct_id,
        event="custom_event",
        properties={"source": "test"},
    )

    client = fake_posthog.clients[0]
    assert client.captures == [(distinct_id, "custom_event", {"source": "test"})]
    assert client.capture_kwargs == [{"options": {"process_person_profile": False}}]


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
)
def test_capture_event_leaves_identified_captures_unchanged() -> None:
    """An identified distinct ID captures with the SDK default person handling."""
    fake_posthog = DummyPosthogModule()

    with patch(
        "quickscale_modules_analytics.services.posthog",
        fake_posthog,
    ):
        assert services.configure_analytics_client() is True

    services.capture_event(
        distinct_id="42",
        event="custom_event",
        properties={"source": "test"},
    )

    client = fake_posthog.clients[0]
    assert client.captures == [("42", "custom_event", {"source": "test"})]
    assert client.capture_kwargs == [{}]


def test_is_analytics_active_reconfigures_when_settings_change() -> None:
    """Active-state checks should refresh the client when runtime settings drift."""
    services._ANALYTICS_CLIENT = None
    services._ANALYTICS_LAST_SETTINGS = None

    with (
        patch(
            "quickscale_modules_analytics.services.get_analytics_runtime_settings",
            return_value=_snapshot(),
        ),
        patch(
            "quickscale_modules_analytics.services.configure_analytics_client"
        ) as mock_configure,
    ):
        assert services.is_analytics_active() is False

    mock_configure.assert_called_once_with()


def test_services_publish_only_the_generic_capture_helper() -> None:
    """Per-event helpers are gone; modules call capture_event themselves."""
    assert "capture_form_submit" not in services.__all__
    assert "capture_social_link_click" not in services.__all__
    assert not hasattr(services, "capture_form_submit")
    assert not hasattr(services, "capture_social_link_click")


def test_services_public_signatures_are_keyword_only_after_one_subject() -> None:
    """Rule 23: keyword-only parameters follow at most one leading subject."""
    capture_parameters = list(
        inspect.signature(services.capture_event).parameters.values()
    )
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY
        for parameter in capture_parameters
    )

    enabled_parameters = list(
        inspect.signature(services.analytics_enabled_for_request).parameters.values()
    )
    assert enabled_parameters[0].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY
        for parameter in enabled_parameters[1:]
    )


@pytest.mark.django_db()
@override_settings(DEBUG=False, QS_ANALYTICS_ANONYMOUS_BY_DEFAULT=False)
def test_get_distinct_id_uses_user_pk_when_opted_in(rf: RequestFactory) -> None:
    """Authenticated users should be used as the distinct ID when allowed."""
    user_model = get_user_model()
    user = user_model.objects.create_user(
        username="analytics-user",
        email="analytics-user@example.com",
        password="password123",
    )
    request = rf.get("/")
    _add_session(request)
    request.user = user

    assert services.get_distinct_id(request) == str(user.pk)

    session_key = request.session.session_key
    assert session_key
    assert session_key not in services.get_distinct_id(request)


@pytest.mark.django_db()
def test_get_distinct_id_keeps_signed_in_users_anonymous_by_default(
    rf: RequestFactory,
) -> None:
    """Documented contract: identity linkage is opt-in, so the default stays anonymous."""
    user_model = get_user_model()
    user = user_model.objects.create_user(
        username="analytics-default-anon",
        email="analytics-default-anon@example.com",
        password="password123",
    )
    request = rf.get("/")
    _add_session(request)
    request.user = user

    distinct_id = services.get_distinct_id(request)

    assert distinct_id.startswith("anonymous:")
    assert distinct_id != str(user.pk)


@pytest.mark.django_db()
def test_get_distinct_id_defaults_to_a_random_session_scoped_id(
    rf: RequestFactory,
) -> None:
    """Anonymous-by-default mode uses a random stored ID, never the session key."""
    request = rf.get("/")
    _add_session(request)
    request.user = SimpleNamespace(is_authenticated=False, is_staff=False)
    session_key = request.session.session_key
    assert session_key

    distinct_id = services.get_distinct_id(request)

    assert distinct_id.startswith("anonymous:")
    assert distinct_id == services.get_distinct_id(request)
    assert session_key not in distinct_id
    assert request.session[services._ANONYMOUS_SESSION_KEY] in distinct_id


@override_settings(QS_ANALYTICS_EXCLUDE_STAFF=True)
def test_get_distinct_id_returns_blank_for_excluded_staff(
    rf: RequestFactory,
) -> None:
    """Excluded staff requests should not receive a captureable distinct ID."""
    request = rf.get("/")
    request.user = SimpleNamespace(is_authenticated=True, is_staff=True, pk=42)

    assert services.get_distinct_id(request) == ""


def test_get_distinct_id_without_a_session_still_returns_a_random_id(
    rf: RequestFactory,
) -> None:
    """A request with no usable session receives a fresh random anonymous ID."""

    request = rf.get("/")
    request.user = SimpleNamespace(is_authenticated=False, is_staff=False)

    distinct_id = services.get_distinct_id(request)

    assert distinct_id.startswith("anonymous:")
    assert distinct_id != services.get_distinct_id(request)


def test_get_distinct_id_degrades_when_the_session_is_unusable(
    rf: RequestFactory,
    caplog,
) -> None:
    """An unreadable session degrades to a random ID without raising."""

    class BrokenSession:
        def get(self, key: str) -> None:
            raise RuntimeError("boom")

        def __setitem__(self, key: str, value: str) -> None:
            raise RuntimeError("boom")

    request = rf.get("/")
    request.user = SimpleNamespace(is_authenticated=False, is_staff=False)
    request.session = BrokenSession()

    caplog.set_level(logging.DEBUG, logger=services.__name__)

    distinct_id = services.get_distinct_id(request)

    assert distinct_id.startswith("anonymous:")
    assert "could not persist an anonymous ID" in caplog.text


@pytest.mark.django_db()
def test_no_distinct_id_contains_the_session_key(rf: RequestFactory) -> None:
    """Verification: no request mode derives its outbound ID from the session key."""
    anonymous = rf.get("/")
    _add_session(anonymous)
    anonymous.user = SimpleNamespace(is_authenticated=False, is_staff=False)
    anonymous_session_key = anonymous.session.session_key
    assert anonymous_session_key

    assert anonymous_session_key not in services.get_distinct_id(anonymous)

    user_model = get_user_model()
    user = user_model.objects.create_user(
        username="analytics-plain",
        email="analytics-plain@example.com",
        password="password123",
    )
    authenticated = rf.get("/")
    _add_session(authenticated)
    authenticated.user = user
    assert authenticated.session.session_key not in services.get_distinct_id(
        authenticated
    )

    staff_user = user_model.objects.create_user(
        username="analytics-staff-check",
        email="analytics-staff-check@example.com",
        password="password123",
        is_staff=True,
    )
    staff = rf.get("/")
    _add_session(staff)
    staff.user = staff_user
    assert staff.session.session_key not in services.get_distinct_id(staff)


@pytest.mark.django_db()
@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_EXCLUDE_STAFF=True,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
)
def test_template_context_disables_tracking_for_staff(rf: RequestFactory) -> None:
    """Staff exclusion should suppress template-exposed analytics values."""
    user_model = get_user_model()
    staff_user = user_model.objects.create_user(
        username="analytics-staff",
        email="analytics-staff@example.com",
        password="password123",
        is_staff=True,
    )
    request = rf.get("/")
    _add_session(request)
    request.user = staff_user

    context = services.get_template_analytics_context(request)

    assert context["enabled"] is False
    assert context["posthog_api_key"] == ""


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
    QS_ANALYTICS_POSTHOG_HOST="https://eu.i.posthog.com",
)
def test_template_context_reads_applied_secret_settings() -> None:
    """Template context should read the applied secret settings without persisting them."""
    context = services.get_template_analytics_context()

    assert context["enabled"] is True
    assert context["posthog_api_key"] == "test-posthog-key"
    assert context["posthog_host"] == "https://eu.i.posthog.com"


def test_template_context_survives_disabled_wiring_without_projected_secrets(
    settings,
) -> None:
    """A disabled runtime omits the projected secrets; the context must not resolve them."""
    settings.QS_ANALYTICS_ENABLED = False
    del settings.QS_ANALYTICS_POSTHOG_API_KEY

    context = services.get_template_analytics_context()

    assert context["enabled"] is False
    assert context["posthog_api_key"] == ""
    assert context["posthog_host"] == ""


def test_capture_event_returns_early_when_runtime_is_inactive() -> None:
    """Inactive analytics runtimes should ignore capture calls without side effects."""
    client = DummyClient()
    services._ANALYTICS_CLIENT = client

    with patch(
        "quickscale_modules_analytics.services.is_analytics_active",
        return_value=False,
    ):
        services.capture_event(
            distinct_id="session:abc",
            event="custom_event",
            properties={"source": "test"},
        )

    assert client.captures == []


def test_capture_event_ignores_non_callable_client_capture() -> None:
    """Capture helpers should no-op when the resolved client has no callable capture."""
    services._ANALYTICS_CLIENT = SimpleNamespace(disabled=False, capture="not-callable")

    with patch(
        "quickscale_modules_analytics.services.is_analytics_active",
        return_value=True,
    ):
        services.capture_event(
            distinct_id="session:abc",
            event="custom_event",
            properties={"source": "test"},
        )


def test_capture_event_logs_client_type_errors(caplog) -> None:
    """A client rejecting the keyword capture call is logged, never retried positionally."""
    services._ANALYTICS_CLIENT = TypeErrorCaptureClient()

    caplog.set_level(logging.WARNING, logger=services.__name__)

    with patch(
        "quickscale_modules_analytics.services.is_analytics_active",
        return_value=True,
    ):
        services.capture_event(
            distinct_id="session:abc",
            event="broken_event",
            properties={"source": "test"},
        )

    assert "failed to capture event 'broken_event'" in caplog.text


@pytest.mark.parametrize("distinct_id", ["", "   ", "\t\n"])
def test_capture_event_never_captures_blank_distinct_id(distinct_id: str) -> None:
    """Blank distinct IDs stay uncaptured instead of becoming personless 8.x events."""
    client = DummyClient()
    services._ANALYTICS_CLIENT = client

    with patch(
        "quickscale_modules_analytics.services.is_analytics_active",
        return_value=True,
    ):
        services.capture_event(
            distinct_id=distinct_id,
            event="custom_event",
            properties={"source": "test"},
        )

    assert client.captures == []


def test_installed_posthog_sdk_matches_the_pinned_capture_surface() -> None:
    """The installed 8.x SDK takes sync_mode/disabled/disable_geoip as keywords after host."""
    init_parameters = inspect.signature(posthog.Posthog.__init__).parameters
    for name in ("sync_mode", "disabled", "disable_geoip"):
        assert init_parameters[name].kind is inspect.Parameter.KEYWORD_ONLY

    capture_parameters = inspect.signature(posthog.Posthog.capture).parameters
    parameter_names = [name for name in capture_parameters if name != "self"]
    assert parameter_names[0] == "event"
    assert "distinct_id" in capture_parameters or any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in capture_parameters.values()
    )

    from posthog.args import OptionalCaptureArgs

    assert "options" in OptionalCaptureArgs.__annotations__


def test_capture_event_logs_generic_client_errors(caplog) -> None:
    """Unexpected capture exceptions should stay non-blocking and logged."""
    services._ANALYTICS_CLIENT = BrokenCaptureClient()
    caplog.set_level(logging.WARNING, logger=services.__name__)

    with patch(
        "quickscale_modules_analytics.services.is_analytics_active",
        return_value=True,
    ):
        services.capture_event(
            distinct_id="session:abc",
            event="broken_event",
            properties={"source": "test"},
        )

    assert "failed to capture event 'broken_event'" in caplog.text


def test_is_enabled_reads_the_module_enabled_setting() -> None:
    """Rule 1: ``is_enabled()`` reports ``QS_ANALYTICS_ENABLED`` both ways."""
    with override_settings(QS_ANALYTICS_ENABLED=True):
        assert services.is_enabled() is True
    with override_settings(QS_ANALYTICS_ENABLED=False):
        assert services.is_enabled() is False
