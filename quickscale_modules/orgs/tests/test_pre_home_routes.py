"""Tests for the orgs pre-home test URLconf."""

from __future__ import annotations

from django.test import override_settings
from django.urls import resolve


@override_settings(ROOT_URLCONF="tests.urls_pre_home")
def test_pre_home_urlconf_keeps_the_direct_allauth_account_route() -> None:
    """The pre-home harness still resolves direct allauth account routes."""
    match = resolve("/accounts/login/")

    assert match.url_name == "account_login"
