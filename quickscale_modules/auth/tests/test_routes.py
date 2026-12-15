"""Tests for the Auth module's effective URL ownership and reverse names."""

from __future__ import annotations

import types
from typing import Any

import pytest
from django.urls import (
    URLResolver,
    NoReverseMatch,
    clear_url_caches,
    resolve,
    reverse,
    set_urlconf,
)
from django.urls.exceptions import Resolver404

from quickscale_core.module_wiring import ModuleWiringSpec, render_urls_modules_py
from quickscale_modules_auth.adapter import _auth_manifest_adapter
from quickscale_modules_auth import urls as auth_urls


def _pattern_route(pattern: Any) -> str:
    """Return a URL pattern's route or regex text for effective-path checks."""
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


def _auth_spec(enabled: bool) -> ModuleWiringSpec:
    """Return the Auth manifest wiring spec for the enabled state."""
    return _auth_manifest_adapter({"enabled": enabled})


def _executed_managed_urlconf(
    enabled: bool,
) -> tuple[ModuleWiringSpec, types.ModuleType]:
    """Execute the rendered managed URLconf for *enabled* and return it."""
    spec = _auth_spec(enabled)
    source = render_urls_modules_py({"auth": spec})
    module = types.ModuleType(f"qs_test_auth_urls_modules_{enabled}")
    exec(compile(source, "<urls_modules>", "exec"), module.__dict__)
    return spec, module


def test_auth_urlconf_owns_only_its_profile_routes() -> None:
    """The module URLconf holds no nested allauth include."""
    entries = _flatten_routes(auth_urls.urlpatterns)

    assert {route for route, _ in entries} == {
        "profile/",
        "profile/edit/",
        "account/delete/",
    }
    assert {name for _, name in entries} == {
        "profile",
        "profile_edit",
        "account_delete",
    }


def test_enabled_auth_effective_paths_have_one_owner() -> None:
    """Direct allauth and the module URLconf partition accounts/ by path."""
    spec, module = _executed_managed_urlconf(enabled=True)

    assert spec.url_includes == (
        ("accounts/", "allauth.urls"),
        ("accounts/", "quickscale_modules_auth.urls"),
    )
    entries = _flatten_routes(getattr(module, "urlpatterns"))
    account_routes = [route for route, _ in entries if route.startswith("accounts/")]

    assert account_routes
    assert len(account_routes) == len(set(account_routes))
    for route in (
        "accounts/login/",
        "accounts/signup/",
        "accounts/profile/",
        "accounts/profile/edit/",
        "accounts/account/delete/",
    ):
        assert route in account_routes
    names = {name for route, name in entries if route.startswith("accounts/")}
    assert {
        "account_login",
        "account_signup",
        "quickscale_auth:profile",
        "quickscale_auth:profile_edit",
        "quickscale_auth:account_delete",
    } <= names


def test_disabled_auth_mounts_no_account_paths() -> None:
    """Auth off drops both accounts/ includes from the managed URLconf."""
    spec, module = _executed_managed_urlconf(enabled=False)

    assert spec.url_includes == ()
    entries = _flatten_routes(getattr(module, "urlpatterns"))

    assert not [route for route, _ in entries if route.startswith("accounts/")]
    assert not [name for _, name in entries if "auth" in (name or "")]


def test_managed_url_generation_keeps_mount_priority_and_disabled_behavior() -> None:
    """Rendered managed wiring mounts direct allauth first, none while off."""
    enabled_source = render_urls_modules_py({"auth": _auth_spec(True)})
    disabled_source = render_urls_modules_py({"auth": _auth_spec(False)})

    assert enabled_source.index('include("allauth.urls")') < enabled_source.index(
        'include("quickscale_modules_auth.urls")'
    )
    assert "accounts/" not in disabled_source


def _set_managed_urlconf(enabled: bool) -> None:
    """Install the executed managed URLconf for the enabled state."""
    _spec, module = _executed_managed_urlconf(enabled)
    set_urlconf(module)
    clear_url_caches()


def test_account_reverse_names_keep_the_global_and_module_namespaces() -> None:
    """The managed URLconf resolves both namespaces and none while off."""
    _set_managed_urlconf(enabled=True)
    try:
        assert reverse("account_login") == "/accounts/login/"
        assert reverse("account_signup") == "/accounts/signup/"
        assert reverse("account_change_password") == "/accounts/password/change/"
        assert reverse("account_reset_password") == "/accounts/password/reset/"
        assert reverse("quickscale_auth:profile") == "/accounts/profile/"
        assert reverse("quickscale_auth:profile_edit") == "/accounts/profile/edit/"
        assert reverse("quickscale_auth:account_delete") == "/accounts/account/delete/"
        assert resolve("/accounts/login/").url_name == "account_login"
        assert resolve("/accounts/profile/").url_name == "profile"
        with pytest.raises(NoReverseMatch):
            reverse("quickscale_auth:account_login")
        with pytest.raises(NoReverseMatch):
            reverse("account:login")
    finally:
        set_urlconf(None)
        clear_url_caches()

    _set_managed_urlconf(enabled=False)
    try:
        for route_name in (
            "account_login",
            "account_signup",
            "quickscale_auth:profile",
            "quickscale_auth:account_delete",
        ):
            with pytest.raises(NoReverseMatch):
                reverse(route_name)
        with pytest.raises(Resolver404):
            resolve("/accounts/login/")
    finally:
        set_urlconf(None)
        clear_url_caches()
