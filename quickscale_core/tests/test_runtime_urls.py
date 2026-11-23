"""Contract tests for the managed URLconf runtime.

The user-owned ``<package>/urls.py`` holds one ``include()`` line; the
module-derived includes live in the managed ``<package>/urls_modules.py``
that ``apply`` regenerates; and the module composition order lives in
``quickscale_core.runtime.urls``.  These tests pin the runtime half: the
pre-home, public-social, post-home order (rule 41), the retired SPA
parameters' compatibility, and the Django-template module URL resolution that
the generated context processor delegates to.
"""

from __future__ import annotations

import sys
import types
from collections.abc import Iterator
from typing import Any

import pytest
from django.conf import settings as django_settings
from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory
from django.urls import (
    clear_url_caches,
    include,
    path,
    re_path,
    resolve,
    set_urlconf,
)

from quickscale_core.runtime.urls import (
    compose_managed_urlpatterns,
    installed_module_context,
)

_AUTH_ROOT = "qs_test_runtime_urls_auth_root"
_BILLING_ROOT = "qs_test_runtime_urls_billing_root"
_EMPTY_ROOT = "qs_test_runtime_urls_empty_root"
_ORGS_ROOT = "qs_test_runtime_urls_orgs_root"

#: The starter Profile's destinations, in the resolver's public shape.
_AUTH_LINKS = {
    "login": "/accounts/login/",
    "signup": "/accounts/signup/",
    "profile": "/accounts/profile/",
    "password_change": "/accounts/password/change/",
    "password_reset": "/accounts/password/reset/",
    "account_delete": "/accounts/account/delete/",
}
_NO_AUTH_LINKS = {name: None for name in _AUTH_LINKS}


def _view(request: HttpRequest) -> HttpResponse:
    return HttpResponse("view")


def _select_view(request: HttpRequest, org_slug: str) -> HttpResponse:
    return HttpResponse(f"select:{org_slug}")


@pytest.fixture(autouse=True)
def _configured_django() -> Iterator[None]:
    """Configure minimal Django settings and clear URLconf caches per test."""
    if not django_settings.configured:
        django_settings.configure(
            DEBUG=False,
            SECRET_KEY="quickscale-test-key",
            USE_I18N=False,
            USE_TZ=False,
            ROOT_URLCONF=__name__,
        )
    yield
    set_urlconf(None)
    clear_url_caches()
    for module_name in (_AUTH_ROOT, _BILLING_ROOT, _EMPTY_ROOT, _ORGS_ROOT):
        sys.modules.pop(module_name, None)


def _marker(pattern: Any) -> str:
    """Return a stable identifier for a composed URL pattern."""
    name = getattr(pattern, "name", None)
    if isinstance(name, str):
        return name
    route = getattr(getattr(pattern, "pattern", None), "_route", None)
    if isinstance(route, str):
        return route
    regex = getattr(getattr(pattern, "pattern", None), "regex", None)
    return getattr(regex, "pattern", repr(pattern))


def _compose() -> list[Any]:
    """Compose with stub includes so no module URLconf is imported."""
    pre_home = [
        path(
            "orgs/",
            include(([path("", _view, name="orgs_index")], "quickscale_modules_orgs")),
        )
    ]
    post_home = [
        path(
            "blog/",
            include(([path("", _view, name="blog_index")], "quickscale_modules_blog")),
        )
    ]
    return compose_managed_urlpatterns(pre_home=pre_home, post_home=post_home)


def test_compose_managed_urlpatterns_orders_pre_social_post() -> None:
    """Rule 41: pre-home includes, the public social pages, then post-home."""
    markers = [_marker(pattern) for pattern in _compose()]

    assert "orgs/" in markers
    assert "social-link-tree" in markers
    assert "social-embeds" in markers
    assert "blog/" in markers

    assert markers.index("orgs/") < markers.index("social-link-tree")
    assert markers.index("social-link-tree") < markers.index("social-embeds")
    assert markers.index("social-embeds") < markers.index("blog/")


def test_retired_spa_parameters_remain_accepted_for_old_projects() -> None:
    """An older generated urls_modules.py still imports and composes."""

    def _legacy_shell(request: HttpRequest) -> HttpResponse:
        return HttpResponse("legacy")

    patterns = compose_managed_urlpatterns(
        pre_home=[],
        post_home=[],
        spa=[re_path(r"^crm/?$", _view, name="quickscale_crm_shell")],
        react_shell_view=_legacy_shell,
        orgs_shell_view=_legacy_shell,
    )
    markers = [_marker(pattern) for pattern in patterns]

    assert "quickscale_crm_shell" in markers
    assert "social-link-tree" in markers
    assert markers.index("social-embeds") < markers.index("quickscale_crm_shell")


def test_social_bare_paths_redirect_to_the_slash_variants() -> None:
    """The bare public paths redirect to the module's trailing-slash mount."""
    root = _mount_root(_compose())
    set_urlconf(root)
    clear_url_caches()
    try:
        for bare, canonical in (
            ("/social", "/social/"),
            ("/social/embeds", "/social/embeds/"),
        ):
            resolved = resolve(bare)
            response = resolved.func(
                RequestFactory().get(bare), *resolved.args, **resolved.kwargs
            )
            assert response.status_code == 301
            assert response.url == canonical
    finally:
        set_urlconf(None)
        clear_url_caches()


def test_org_select_route_resolves_through_the_module_include() -> None:
    """The orgs document selection route is a normal module route."""
    patterns = compose_managed_urlpatterns(
        pre_home=[],
        post_home=[
            path(
                "orgs/",
                include(
                    (
                        [
                            path(
                                "<slug:org_slug>/select/",
                                _select_view,
                                name="select",
                            )
                        ],
                        "quickscale_modules_orgs",
                    )
                ),
            )
        ],
    )

    root = _mount_root(patterns)
    set_urlconf(root)
    clear_url_caches()
    try:
        resolved = resolve("/orgs/acme/select/")
        assert resolved.kwargs == {"org_slug": "acme"}
        response = resolved.func(
            RequestFactory().get("/orgs/acme/select/"), **resolved.kwargs
        )
        assert response.content.decode() == "select:acme"
    finally:
        set_urlconf(None)
        clear_url_caches()


def _mount_root(patterns: list[Any]) -> types.ModuleType:
    """Register a stub root URLconf carrying *patterns*."""
    root = types.ModuleType(_ORGS_ROOT)
    root.urlpatterns = patterns  # type: ignore[attr-defined]
    sys.modules[_ORGS_ROOT] = root
    return root


def _mount_billing_root() -> types.ModuleType:
    """Register a stub root URLconf mounting the billing namespace."""
    billing_patterns = [
        path("pricing/", _view, name="pricing_page"),
        path("dashboard/", _view, name="dashboard"),
    ]
    root = types.ModuleType(_BILLING_ROOT)
    root.urlpatterns = [  # type: ignore[attr-defined]
        path(
            "billing/",
            include(
                (billing_patterns, "quickscale_billing"),
                namespace="quickscale_billing",
            ),
        )
    ]
    sys.modules[_BILLING_ROOT] = root
    return root


def test_installed_module_context_resolves_billing_by_authentication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Anonymous visitors get the pricing page; signed-in users the dashboard."""
    root = _mount_billing_root()
    monkeypatch.setattr(django_settings, "QS_BILLING_ENABLED", True, raising=False)
    anonymous: Any = types.SimpleNamespace(
        user=types.SimpleNamespace(is_authenticated=False)
    )
    authenticated: Any = types.SimpleNamespace(
        user=types.SimpleNamespace(is_authenticated=True)
    )

    set_urlconf(root)
    clear_url_caches()

    assert installed_module_context(anonymous) == {
        "auth": _NO_AUTH_LINKS,
        "billing": {"url": "/billing/pricing/"},
    }
    assert installed_module_context(authenticated) == {
        "auth": _NO_AUTH_LINKS,
        "billing": {"url": "/billing/dashboard/"},
    }


def test_installed_module_context_is_none_when_the_module_is_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A switched-off module yields a present key with a null URL."""
    root = _mount_billing_root()
    monkeypatch.setattr(django_settings, "QS_BILLING_ENABLED", False, raising=False)
    anonymous: Any = types.SimpleNamespace(
        user=types.SimpleNamespace(is_authenticated=False)
    )

    set_urlconf(root)
    clear_url_caches()

    assert installed_module_context(anonymous) == {
        "auth": _NO_AUTH_LINKS,
        "billing": {"url": None},
    }


def test_installed_module_context_is_none_without_the_namespace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An absent module namespace yields a present key with a null URL."""
    root = types.ModuleType(_EMPTY_ROOT)
    root.urlpatterns = []  # type: ignore[attr-defined]
    sys.modules[_EMPTY_ROOT] = root
    monkeypatch.setattr(django_settings, "QS_BILLING_ENABLED", True, raising=False)
    anonymous: Any = types.SimpleNamespace(
        user=types.SimpleNamespace(is_authenticated=False)
    )

    set_urlconf(root)
    clear_url_caches()

    assert installed_module_context(anonymous) == {
        "auth": _NO_AUTH_LINKS,
        "billing": {"url": None},
    }


def _mount_auth_root(*, include_password_reset: bool = True) -> types.ModuleType:
    """Register a stub root URLconf with allauth's and auth's named routes."""
    account_patterns = [
        path("login/", _view, name="account_login"),
        path("signup/", _view, name="account_signup"),
        path("password/change/", _view, name="account_change_password"),
    ]
    if include_password_reset:
        account_patterns.append(
            path("password/reset/", _view, name="account_reset_password")
        )
    auth_patterns = [
        path("profile/", _view, name="profile"),
        path("account/delete/", _view, name="account_delete"),
    ]
    root = types.ModuleType(_AUTH_ROOT)
    root.urlpatterns = [  # type: ignore[attr-defined]
        path("accounts/", include(account_patterns)),
        path(
            "accounts/",
            include((auth_patterns, "quickscale_auth"), namespace="quickscale_auth"),
        ),
    ]
    sys.modules[_AUTH_ROOT] = root
    return root


def test_installed_module_context_resolves_account_links_by_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The enabled Auth module resolves all six Profile destinations."""
    root = _mount_auth_root()
    monkeypatch.setattr(django_settings, "QS_AUTH_ENABLED", True, raising=False)
    anonymous: Any = types.SimpleNamespace(
        user=types.SimpleNamespace(is_authenticated=False)
    )

    set_urlconf(root)
    clear_url_caches()

    assert installed_module_context(anonymous) == {
        "auth": _AUTH_LINKS,
        "billing": {"url": None},
    }


def test_installed_module_context_hides_account_links_when_auth_is_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A switched-off Auth module emits no destination, even with its routes."""
    root = _mount_auth_root()
    monkeypatch.setattr(django_settings, "QS_AUTH_ENABLED", False, raising=False)
    anonymous: Any = types.SimpleNamespace(
        user=types.SimpleNamespace(is_authenticated=False)
    )

    set_urlconf(root)
    clear_url_caches()

    assert installed_module_context(anonymous)["auth"] == _NO_AUTH_LINKS


def test_installed_module_context_hides_account_links_without_auth_routes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An enabled setting without a mounted Auth URLconf emits no destination."""
    root = types.ModuleType(_EMPTY_ROOT)
    root.urlpatterns = []  # type: ignore[attr-defined]
    sys.modules[_EMPTY_ROOT] = root
    monkeypatch.setattr(django_settings, "QS_AUTH_ENABLED", True, raising=False)
    anonymous: Any = types.SimpleNamespace(
        user=types.SimpleNamespace(is_authenticated=False)
    )

    set_urlconf(root)
    clear_url_caches()

    assert installed_module_context(anonymous)["auth"] == _NO_AUTH_LINKS


def test_installed_module_context_hides_only_an_unresolved_account_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing named route removes only its own destination."""
    root = _mount_auth_root(include_password_reset=False)
    monkeypatch.setattr(django_settings, "QS_AUTH_ENABLED", True, raising=False)
    anonymous: Any = types.SimpleNamespace(
        user=types.SimpleNamespace(is_authenticated=False)
    )

    set_urlconf(root)
    clear_url_caches()

    expected = dict(_AUTH_LINKS)
    expected["password_reset"] = None
    assert installed_module_context(anonymous)["auth"] == expected
