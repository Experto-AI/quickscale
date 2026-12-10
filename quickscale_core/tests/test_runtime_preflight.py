"""Tests for the deploy preflight that reports every serving refusal at once."""

from __future__ import annotations

import django
import django.conf
import pytest
from django.core.checks import Error
from django.core.exceptions import ImproperlyConfigured

from quickscale_core.runtime import conventions, preflight


class _FakeAppConfig:
    def __init__(self, label: str) -> None:
        self.label = label


def _failing_check(label: str, variable: str):
    def check(app_configs: object = None, **kwargs: object) -> list:
        return [Error(f"{variable} is empty.", id=f"{label}.E003")]

    return check


class _LoadedSettings:
    INSTALLED_APPS: list[str] = []


@pytest.fixture(autouse=True)
def loaded_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand in for an imported settings module; a test may replace it."""
    monkeypatch.setattr(django.conf, "settings", _LoadedSettings())


@pytest.fixture
def system_check_registry():
    from django.core.checks.registry import registry

    before = set(registry.registered_checks)
    yield registry
    registry.registered_checks.clear()
    registry.registered_checks.update(before)


def test_every_failing_module_is_reported_in_one_run(
    monkeypatch: pytest.MonkeyPatch, system_check_registry
) -> None:
    def setup() -> None:
        conventions.register_module_checks(
            _FakeAppConfig("quickscale_analytics"),
            [_failing_check("quickscale_analytics", "POSTHOG_API_KEY")],
        )
        conventions.register_module_checks(
            _FakeAppConfig("quickscale_notifications"),
            [_failing_check("quickscale_notifications", "RESEND_API_KEY")],
        )

    monkeypatch.setattr(django, "setup", setup)

    status, report = preflight.run_preflight()

    assert status == preflight.EXIT_REFUSED
    assert "quickscale_analytics.E003: POSTHOG_API_KEY is empty." in report
    assert "quickscale_notifications.E003: RESEND_API_KEY is empty." in report
    assert report.index("quickscale_analytics") < report.index(
        "quickscale_notifications"
    )


def test_a_settings_refusal_is_reported_without_setting_up_django(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _RefusingSettings:
        @property
        def INSTALLED_APPS(self) -> list[str]:  # noqa: N802 - Django name
            raise ImproperlyConfigured("Production serving refuses FileSystemStorage")

    def setup() -> None:  # pragma: no cover - must not run
        raise AssertionError("django.setup() ran after a settings refusal")

    monkeypatch.setattr(django.conf, "settings", _RefusingSettings())
    monkeypatch.setattr(django, "setup", setup)

    status, report = preflight.run_preflight()

    assert status == preflight.EXIT_REFUSED
    assert "settings:" in report
    assert "Production serving refuses FileSystemStorage" in report


def test_a_bootable_configuration_passes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(django, "setup", lambda: None)

    assert preflight.main([]) == 0
    assert "pass" in capsys.readouterr().out


def test_the_collector_does_not_outlive_the_preflight(
    monkeypatch: pytest.MonkeyPatch, system_check_registry
) -> None:
    monkeypatch.setattr(django, "setup", lambda: None)
    preflight.run_preflight()

    with pytest.raises(ImproperlyConfigured):
        conventions.register_module_checks(
            _FakeAppConfig("quickscale_analytics"),
            [_failing_check("quickscale_analytics", "POSTHOG_API_KEY")],
        )


def test_arguments_are_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert preflight.main(["--skip"]) == 2
    assert "usage" in capsys.readouterr().err
