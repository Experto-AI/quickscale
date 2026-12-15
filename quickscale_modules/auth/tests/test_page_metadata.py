"""Page metadata contract for the anonymous Auth utility pages."""

from __future__ import annotations

import types
from typing import Any

import pytest
from django.template import Context, Template
from django.test import Client
from django.urls import URLResolver, reverse

from quickscale_core.module_wiring import ModuleWiringSpec, render_urls_modules_py
from quickscale_modules_auth.adapter import _auth_manifest_adapter

#: The anonymous sign-in, sign-up and account-recovery routes the effective
#: Auth resolver mounts, each with the title its page template serves.
UTILITY_ROUTE_TITLES: dict[str, str] = {
    "account_login": "Sign In - QuickScale",
    "account_signup": "Sign Up - QuickScale",
    "account_reset_password": "Reset Password - QuickScale",
    "account_reset_password_done": "Reset Link Sent - QuickScale",
    "account_reset_password_from_key": "Set New Password - QuickScale",
    "account_reset_password_from_key_done": "Password Changed - QuickScale",
}

#: Recovery route names the effective resolver mounts when password reset by
#: key is selected (the shipped default); every one must render noindex.
KEY_RECOVERY_ROUTES: frozenset[str] = frozenset(
    {
        "account_reset_password",
        "account_reset_password_done",
        "account_reset_password_from_key",
        "account_reset_password_from_key_done",
    }
)

NOINDEX_META = '<meta name="robots" content="noindex">'


def _pattern_route(pattern: Any) -> str:
    """Return one URL pattern's route or regex text."""
    route = getattr(pattern.pattern, "_route", None)
    if isinstance(route, str):
        return route
    regex = getattr(pattern.pattern, "regex", None)
    if regex is not None:
        return str(regex.pattern)
    return str(pattern.pattern)


def _flatten_routes(
    patterns: list[Any],
    prefix: str = "",
    namespaces: tuple[str, ...] = (),
) -> list[tuple[str, str | None]]:
    """Return ``(effective route, full reverse name)`` entries for *patterns*."""
    entries: list[tuple[str, str | None]] = []
    for pattern in patterns:
        route = f"{prefix}{_pattern_route(pattern)}"
        if isinstance(pattern, URLResolver):
            namespace = pattern.namespace or pattern.app_name
            next_namespaces = (*namespaces, namespace) if namespace else namespaces
            entries.extend(
                _flatten_routes(pattern.url_patterns, route, next_namespaces)
            )
            continue
        name = pattern.name
        full_name = ":".join((*namespaces, name)) if name and namespaces else name
        entries.append((route, full_name))
    return entries


def _effective_auth_route_names() -> dict[str, str]:
    """Return route name -> effective path from the rendered Auth URLconf."""
    spec: ModuleWiringSpec = _auth_manifest_adapter({"enabled": True})
    source = render_urls_modules_py({"auth": spec})
    module = types.ModuleType("qs_test_auth_metadata_urls")
    exec(compile(source, "<urls_modules>", "exec"), module.__dict__)
    entries = _flatten_routes(getattr(module, "urlpatterns"))
    return {
        name: route for route, name in entries if name and route.startswith("accounts/")
    }


def _utility_url(route_name: str) -> str:
    """Return the request URL for one utility route name."""
    if route_name == "account_reset_password_from_key":
        return reverse(route_name, args=["1", "invalid-token"])
    return reverse(route_name)


def _assert_noindex_utility_page(
    response_content: bytes, *, title: str, context: Any = None
) -> None:
    """Assert one anonymous utility page serves its title and noindex."""
    content = response_content.decode()
    assert f"<title>{title}</title>" in content
    assert content.count("<title>") == 1
    assert content.count(NOINDEX_META) == 1
    assert 'rel="canonical"' not in content
    if context is not None:
        assert context["page_classification"] == "noindex"


def test_effective_auth_resolver_enumerates_sign_in_sign_up_and_recovery() -> None:
    """The effective Auth resolver mounts each advertised utility route."""
    routes = _effective_auth_route_names()
    recovery_routes = {
        name
        for name in routes
        if name in KEY_RECOVERY_ROUTES
        or name.startswith(
            (
                "account_confirm_password_reset",
                "account_complete_password_reset",
                "account_password_reset",
            )
        )
    }

    assert set(UTILITY_ROUTE_TITLES) <= set(routes)
    assert recovery_routes == KEY_RECOVERY_ROUTES
    assert KEY_RECOVERY_ROUTES <= set(UTILITY_ROUTE_TITLES)
    assert routes["account_login"] == "accounts/login/"
    assert routes["account_signup"] == "accounts/signup/"
    assert routes["account_reset_password"] == "accounts/password/reset/"


def test_adapter_sets_the_noindex_page_classification() -> None:
    """The template adapter's tag sets the kit's noindex classification."""
    context = Context({})
    Template(
        "{% load quickscale_auth_metadata %}{% auth_utility_page_metadata %}"
    ).render(context)

    assert context["page_classification"] == "noindex"


@pytest.mark.django_db
class TestAnonymousUtilityPages:
    """Anonymous sign-in, sign-up and recovery pages serve titles and noindex."""

    @pytest.mark.parametrize(
        ("route_name", "title"),
        sorted(UTILITY_ROUTE_TITLES.items()),
    )
    def test_utility_route_serves_title_and_explicit_noindex(
        self,
        anonymous_client: Client,
        route_name: str,
        title: str,
    ) -> None:
        response = anonymous_client.get(_utility_url(route_name))

        assert response.status_code == 200
        _assert_noindex_utility_page(
            response.content,
            title=title,
            context=response.context,
        )

    def test_signup_closed_serves_title_and_noindex(
        self,
        anonymous_client: Client,
        settings: Any,
    ) -> None:
        settings.ACCOUNT_ADAPTER = (
            "quickscale_modules_auth.allauth_adapter.QuickscaleAccountAdapter"
        )
        settings.ACCOUNT_ALLOW_REGISTRATION = False

        response = anonymous_client.get(reverse("account_signup"))

        assert response.status_code == 200
        _assert_noindex_utility_page(
            response.content,
            title="Sign Up Closed - QuickScale",
            context=response.context,
        )

    def test_email_verification_utility_pages_serve_title_and_noindex(
        self,
        anonymous_client: Client,
    ) -> None:
        sent = anonymous_client.get(reverse("account_email_verification_sent"))
        assert sent.status_code == 200
        _assert_noindex_utility_page(
            sent.content,
            title="Verify Your Email Address - QuickScale",
            context=sent.context,
        )

        confirmed = anonymous_client.get(
            reverse("account_confirm_email", args=["invalid-token"])
        )
        assert confirmed.status_code == 200
        _assert_noindex_utility_page(
            confirmed.content,
            title="Confirm Email Address - QuickScale",
            context=confirmed.context,
        )

        inactive = anonymous_client.get(reverse("account_inactive"))
        assert inactive.status_code == 200
        _assert_noindex_utility_page(
            inactive.content,
            title="Account Inactive - QuickScale",
            context=inactive.context,
        )

    def test_verified_email_required_template_serves_title_and_noindex(self) -> None:
        from django.template.loader import render_to_string

        content = render_to_string("account/verified_email_required.html")

        _assert_noindex_utility_page(
            content.encode(),
            title="Verify Your Email Address - QuickScale",
        )

    def test_utility_pages_keep_their_account_navigation(
        self,
        anonymous_client: Client,
    ) -> None:
        login = anonymous_client.get(reverse("account_login")).content.decode()
        assert reverse("account_signup") in login
        assert reverse("account_reset_password") in login

        signup = anonymous_client.get(reverse("account_signup")).content.decode()
        assert reverse("account_login") in signup

        reset = anonymous_client.get(reverse("account_reset_password")).content.decode()
        assert reverse("account_login") in reset

        reset_done = anonymous_client.get(
            reverse("account_reset_password_done")
        ).content.decode()
        assert reverse("account_login") in reset_done

        reset_key = anonymous_client.get(
            _utility_url("account_reset_password_from_key")
        ).content.decode()
        assert reverse("account_reset_password") in reset_key

        reset_key_done = anonymous_client.get(
            reverse("account_reset_password_from_key_done")
        ).content.decode()
        assert reverse("account_login") in reset_key_done

    def test_public_landing_keeps_its_indexable_metadata(
        self,
        anonymous_client: Client,
    ) -> None:
        response = anonymous_client.get(reverse("home"))

        assert response.status_code == 200
        content = response.content.decode()
        assert "<title>Test Project</title>" in content
        assert (
            '<meta name="description" content="The starter landing page.">' in content
        )
        assert '<link rel="canonical" href="http://testserver/">' in content
        assert NOINDEX_META not in content
        assert response.context["page_classification"] == "public"
