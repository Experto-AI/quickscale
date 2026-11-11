"""Contract tests for the managed URLconf runtime.

The user-owned ``<package>/urls.py`` holds one ``include()`` line; the
module-derived includes live in the managed ``<package>/urls_modules.py``
that ``apply`` regenerates; and the theme's shell route table plus the
composition order live in ``quickscale_core.runtime.urls``.  These tests pin
the runtime half: the composed order (rule 41), the orgs API exclusion, and
the Django-template module URL resolution that the generated context
processor delegates to.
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

_BILLING_ROOT = "qs_test_runtime_urls_billing_root"
_EMPTY_ROOT = "qs_test_runtime_urls_empty_root"
_SHELL_ROOT = "qs_test_runtime_urls_shell_root"

#: Every path the composed shell table owns, including the org-scoped
#: sub-routes and the public social pages.  Each one must reach the plain
#: request-only view without a positional argument.
_SHELL_PATHS = (
    "/",
    "/orgs/",
    "/orgs/new/",
    "/orgs/acme/",
    "/orgs/acme/blog/",
    "/orgs/acme/listings/",
    "/orgs/acme/members/",
    "/orgs/acme/settings/",
    "/profile",
    "/profile/",
    "/settings",
    "/settings/",
    "/forms/",
    "/forms/example/",
    "/social/",
    "/social/embeds/",
)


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
    for module_name in (_BILLING_ROOT, _EMPTY_ROOT, _SHELL_ROOT):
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
    return compose_managed_urlpatterns(
        pre_home=pre_home,
        post_home=post_home,
        spa=[re_path("^crm/?$", _view, name="quickscale_crm_shell")],
        react_shell_view=_view,
        orgs_shell_view=_view,
    )


def test_compose_managed_urlpatterns_orders_shell_pre_social_post_spa() -> None:
    """Rule 41: shell routes, pre-home, social, post-home, then SPA routes."""
    markers = [_marker(pattern) for pattern in _compose()]

    assert markers[0] == "home"
    assert "orgs/" in markers
    assert "social-link-tree" in markers
    assert "social-embeds" in markers
    assert "blog/" in markers
    assert "quickscale_crm_shell" in markers

    assert markers.index("home") < markers.index("orgs/")
    assert markers.index("orgs/") < markers.index("social-link-tree")
    assert markers.index("social-link-tree") < markers.index("social-embeds")
    assert markers.index("social-embeds") < markers.index("blog/")
    assert markers.index("blog/") < markers.index("quickscale_crm_shell")


def test_social_bare_paths_redirect_to_the_slash_variants() -> None:
    """The bare public paths redirect to the module's trailing-slash mount."""
    root = _mount_shell_root()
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


def test_shell_routes_exclude_the_orgs_api_prefix() -> None:
    """The orgs shell regexes must let /orgs/api/... reach the module."""
    patterns = compose_managed_urlpatterns(
        pre_home=[],
        post_home=[],
        spa=[],
        react_shell_view=_view,
        orgs_shell_view=_view,
    )
    shell_regexes = [
        pattern.pattern.regex
        for pattern in patterns
        if _marker(pattern).startswith("^orgs")
    ]
    assert len(shell_regexes) >= 4

    api_paths = [
        "orgs/api/",
        "orgs/api/acme/",
        "orgs/api/acme/settings/",
        "orgs/api/blog/",
        "orgs/api/listings/",
        "orgs/api/members/",
    ]
    for api_path in api_paths:
        assert not any(regex.match(api_path) for regex in shell_regexes), api_path

    shell_paths = ["orgs/acme/", "orgs/acme/members/", "orgs/acme/settings/"]
    for shell_path in shell_paths:
        assert any(regex.match(shell_path) for regex in shell_regexes), shell_path


def test_org_select_route_is_not_shadowed_by_the_shell() -> None:
    """The document selection route reaches the orgs module, not the shell."""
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
        spa=[],
        react_shell_view=_view,
        orgs_shell_view=_view,
    )
    shell_regexes = [
        pattern.pattern.regex
        for pattern in patterns
        if _marker(pattern).startswith("^orgs")
    ]
    assert not any(regex.match("orgs/acme/select/") for regex in shell_regexes)

    root = types.ModuleType(_SHELL_ROOT)
    root.urlpatterns = patterns  # type: ignore[attr-defined]
    sys.modules[_SHELL_ROOT] = root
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


def _shell_route_patterns() -> list[Any]:
    """Compose the shell table with manifest-shaped SPA routes."""
    return compose_managed_urlpatterns(
        pre_home=[],
        post_home=[],
        spa=[
            re_path(r"^blog/?$", _view, name="quickscale_blog_shell"),
            re_path(r"^listings/?$", _view, name="quickscale_listings_shell"),
            re_path(r"^crm/?$", _view, name="quickscale_crm_shell"),
        ],
        react_shell_view=_view,
        orgs_shell_view=_view,
    )


def _mount_shell_root() -> types.ModuleType:
    """Register a stub root URLconf carrying the composed shell table."""
    root = types.ModuleType(_SHELL_ROOT)
    root.urlpatterns = _shell_route_patterns()  # type: ignore[attr-defined]
    sys.modules[_SHELL_ROOT] = root
    return root


@pytest.mark.parametrize(
    "shell_path", ["/profile", "/profile/", "/settings", "/settings/"]
)
def test_profile_and_settings_resolve_to_a_request_only_shell_view(
    shell_path: str,
) -> None:
    """Acceptance: /profile and /settings call a one-argument shell view."""
    root = _mount_shell_root()
    set_urlconf(root)
    clear_url_caches()
    try:
        resolved = resolve(shell_path)
        request = RequestFactory().get(shell_path)

        assert resolved.args == ()
        response = resolved.func(request, *resolved.args, **resolved.kwargs)
        assert response.status_code == 200
    finally:
        set_urlconf(None)
        clear_url_caches()


def test_every_shell_route_reaches_a_request_only_view_without_positional_args() -> (
    None
):
    """No shell route, org-scoped and SPA routes included, passes an argument."""
    root = _mount_shell_root()
    set_urlconf(root)
    clear_url_caches()
    try:
        for shell_path in _SHELL_PATHS:
            resolved = resolve(shell_path)
            request = RequestFactory().get(shell_path)
            assert resolved.args == (), shell_path
            response = resolved.func(request, *resolved.args, **resolved.kwargs)
            assert response.status_code == 200, shell_path
    finally:
        set_urlconf(None)
        clear_url_caches()


def test_shell_route_patterns_are_non_capturing() -> None:
    """Every regex in the shell table, manifest SPA routes included, is plain.

    A capturing group would turn the matched segment into a positional
    argument, so a project-owned request-only shell view would raise
    ``TypeError`` instead of serving the page.
    """
    for pattern in _shell_route_patterns():
        regex = getattr(getattr(pattern, "pattern", None), "regex", None)
        if regex is not None:
            assert regex.groups == 0, regex.pattern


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
        "billing": {"url": "/billing/pricing/"}
    }
    assert installed_module_context(authenticated) == {
        "billing": {"url": "/billing/dashboard/"}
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

    assert installed_module_context(anonymous) == {"billing": {"url": None}}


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

    assert installed_module_context(anonymous) == {"billing": {"url": None}}
