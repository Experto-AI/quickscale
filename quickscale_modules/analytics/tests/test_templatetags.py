"""Tests for analytics template tags."""

from __future__ import annotations

import json

import pytest
from django.template import Context, Template
from django.test import RequestFactory, override_settings

from quickscale_modules_analytics import services
from quickscale_modules_analytics.templatetags import quickscale_analytics


def _request_with_session(rf: RequestFactory):
    request = rf.get("/")
    from django.contrib.sessions.middleware import SessionMiddleware

    middleware = SessionMiddleware(lambda _: None)
    middleware.process_request(request)
    request.session.save()
    return request


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
)
@pytest.mark.django_db()
def test_analytics_public_config_tag_returns_runtime_config(
    rf: RequestFactory,
) -> None:
    """Template tag should expose the resolved analytics config dictionary."""
    services._ANALYTICS_LAST_SETTINGS = None
    request = _request_with_session(rf)

    template = Template(
        "{% load quickscale_analytics %}{% analytics_public_config as config %}"
        "{{ config.provider }}|{{ config.enabled }}|{{ config.posthog_api_key }}"
    )

    rendered = template.render(Context({"request": request}))

    assert rendered == "posthog|True|test-posthog-key"


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
)
@pytest.mark.django_db()
def test_analytics_public_config_json_tag_serializes_runtime_config(
    rf: RequestFactory,
) -> None:
    """JSON template tag should serialize the same public runtime config payload."""
    services._ANALYTICS_LAST_SETTINGS = None
    request = _request_with_session(rf)

    template = Template(
        "{% load quickscale_analytics %}{% analytics_public_config_json %}"
    )
    rendered = template.render(Context({"request": request}))
    payload = json.loads(rendered)

    assert payload["enabled"] is True
    assert payload["provider"] == "posthog"
    assert payload["posthog_api_key"] == "test-posthog-key"


def test_analytics_public_config_json_tag_escapes_html_sensitive_chars(
    monkeypatch,
) -> None:
    """JSON tag should keep `</script>` inert without changing payload semantics."""
    payload = {
        "close": "</script>",
        "mixed": "<script>alert('x')</script>&value",
    }

    monkeypatch.setattr(
        services,
        "get_template_analytics_context",
        lambda _request=None: payload,
    )
    monkeypatch.setattr(
        quickscale_analytics,
        "get_template_analytics_context",
        lambda _request: payload,
    )

    template = Template(
        "{% load quickscale_analytics %}{% analytics_public_config_json %}"
    )
    rendered = template.render(Context({}))

    assert "</script>" not in rendered
    assert "<script>" not in rendered
    assert "\\u003C/script\\u003E" in rendered
    assert "\\u0026value" in rendered
    assert json.loads(rendered) == payload


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
)
def test_analytics_public_config_tag_accepts_missing_request_context() -> None:
    """Template tags should degrade cleanly when no request object is present."""
    services._ANALYTICS_LAST_SETTINGS = None

    template = Template(
        "{% load quickscale_analytics %}{% analytics_public_config as config %}"
        "{{ config.provider }}|{{ config.enabled }}"
    )
    rendered = template.render(Context({}))

    assert rendered == "posthog|True"


@override_settings(
    DEBUG=False,
    QS_ANALYTICS_EXCLUDE_DEBUG=False,
    QS_ANALYTICS_POSTHOG_API_KEY="test-posthog-key",
    QS_ANALYTICS_POSTHOG_HOST="https://eu.i.posthog.com",
)
@pytest.mark.django_db()
def test_public_config_block_provider_returns_the_shell_block(
    rf: RequestFactory,
) -> None:
    """The declared capability provider returns the block the shell renders."""
    from quickscale_modules_analytics.apps import QuickscaleAnalyticsConfig

    services._ANALYTICS_LAST_SETTINGS = None
    request = _request_with_session(rf)

    config = QuickscaleAnalyticsConfig("quickscale_modules_analytics", None)
    assert config.public_config_blocks() == (services.analytics_public_config_block,)

    block_id, payload = services.analytics_public_config_block(request)

    assert block_id == "quickscale-analytics"
    parsed = json.loads(payload)
    assert parsed["enabled"] is True
    assert parsed["posthog_host"] == "https://eu.i.posthog.com"
