"""Contract tests for the kit's public-caching helper."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.template.response import TemplateResponse
from django.test import RequestFactory, override_settings
from django.views import View

from quickscale_ui.cache import (
    PRIVATE_CACHE_CONTROL,
    PUBLIC_CACHE_CONTROL,
    PublicCacheMixin,
    may_serve_public_cache,
    public_cache,
)

CACHING_ON = {"QS_PUBLIC_CACHING": True}
CACHING_OFF = {"QS_PUBLIC_CACHING": False}


@pytest.fixture
def request_factory() -> RequestFactory:
    return RequestFactory()


def anonymous_request(factory: RequestFactory, path: str = "/blog/") -> HttpRequest:
    """Return a request shaped like Django's middleware chain leaves it."""
    request = factory.get(path)
    request.user = SimpleNamespace(is_authenticated=False)
    request._messages = []
    return request


def rendered() -> HttpResponse:
    return HttpResponse("page")


def cache_control(response: HttpResponse) -> str:
    return response.get("Cache-Control", "")


def test_setting_off_leaves_the_response_header_untouched(
    request_factory: RequestFactory,
) -> None:
    view = public_cache(lambda request: rendered())

    with override_settings(**CACHING_OFF):
        response = view(anonymous_request(request_factory))

    assert cache_control(response) == ""


@override_settings(**CACHING_ON)
def test_marked_function_view_is_public_for_anonymous(
    request_factory: RequestFactory,
) -> None:
    view = public_cache(lambda request: rendered())

    response = view(anonymous_request(request_factory))

    assert cache_control(response) == PUBLIC_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_marked_class_view_is_public_for_anonymous(
    request_factory: RequestFactory,
) -> None:
    class PageView(PublicCacheMixin, View):
        def get(self, request: HttpRequest) -> HttpResponse:
            return rendered()

    response = PageView.as_view()(anonymous_request(request_factory))

    assert cache_control(response) == PUBLIC_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_deferred_template_response_decides_after_rendering(
    request_factory: RequestFactory,
) -> None:
    request = anonymous_request(request_factory)
    response = TemplateResponse(request, "htmx/page.html")

    marked = public_cache(lambda request: response)(request)

    assert cache_control(marked) == ""
    marked.render()
    assert cache_control(marked) == PUBLIC_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_deferred_template_csrf_token_is_private(
    request_factory: RequestFactory,
) -> None:
    request = anonymous_request(request_factory)

    def view(request: HttpRequest) -> TemplateResponse:
        return TemplateResponse(request, "cache/csrf.html")

    response = public_cache(view)(request)

    assert cache_control(response) == ""
    response.render()
    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_marked_mixin_decides_a_deferred_csrf_response_private(
    request_factory: RequestFactory,
) -> None:
    class PageView(PublicCacheMixin, View):
        def get(self, request: HttpRequest) -> TemplateResponse:
            return TemplateResponse(request, "cache/csrf.html")

    response = PageView.as_view()(anonymous_request(request_factory))

    assert cache_control(response) == ""
    response.render()
    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_authenticated_request_is_private(request_factory: RequestFactory) -> None:
    request = anonymous_request(request_factory)
    request.user = SimpleNamespace(is_authenticated=True)

    response = public_cache(lambda request: rendered())(request)

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_session_cookie_request_is_private(request_factory: RequestFactory) -> None:
    request = anonymous_request(request_factory)
    request.COOKIES[settings.SESSION_COOKIE_NAME] = "seeded-session"

    response = public_cache(lambda request: rendered())(request)

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_other_request_cookie_stays_public(request_factory: RequestFactory) -> None:
    request = anonymous_request(request_factory)
    request.COOKIES["csrftoken"] = "seeded-csrf-cookie"

    response = public_cache(lambda request: rendered())(request)

    assert cache_control(response) == PUBLIC_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_csrf_token_use_is_private(request_factory: RequestFactory) -> None:
    request = anonymous_request(request_factory)
    request.META["CSRF_COOKIE_NEEDS_UPDATE"] = True

    response = public_cache(lambda request: rendered())(request)

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_response_cookie_is_private(request_factory: RequestFactory) -> None:
    def view(request: HttpRequest) -> HttpResponse:
        response = rendered()
        response.set_cookie("first-party", "value")
        return response

    response = public_cache(view)(anonymous_request(request_factory))

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_set_cookie_header_is_private(request_factory: RequestFactory) -> None:
    def view(request: HttpRequest) -> HttpResponse:
        response = rendered()
        response["Set-Cookie"] = "first-party=value"
        return response

    response = public_cache(view)(anonymous_request(request_factory))

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_htmx_request_is_private(request_factory: RequestFactory) -> None:
    request = anonymous_request(request_factory)
    request.headers = {"HX-Request": "true"}  # type: ignore[assignment]

    response = public_cache(lambda request: rendered())(request)

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_pending_message_is_private(request_factory: RequestFactory) -> None:
    request = anonymous_request(request_factory)
    request._messages = ["pending"]

    response = public_cache(lambda request: rendered())(request)

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_post_request_is_private(request_factory: RequestFactory) -> None:
    request = request_factory.post("/blog/")
    request.user = SimpleNamespace(is_authenticated=False)
    request._messages = []

    response = public_cache(lambda request: rendered())(request)

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_non_200_response_is_private(request_factory: RequestFactory) -> None:
    response = public_cache(lambda request: HttpResponse(status=404))(
        anonymous_request(request_factory)
    )

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_view_private_header_is_preserved(request_factory: RequestFactory) -> None:
    def view(request: HttpRequest) -> HttpResponse:
        response = rendered()
        response["Cache-Control"] = "private, max-age=60"
        return response

    response = public_cache(view)(anonymous_request(request_factory))

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@pytest.mark.parametrize(
    "explicit",
    [
        "no-cache",
        "no-cache, max-age=0, must-revalidate",
        "public, no-cache",
    ],
)
@override_settings(**CACHING_ON)
def test_view_no_cache_header_is_never_made_public(
    request_factory: RequestFactory, explicit: str
) -> None:
    def view(request: HttpRequest) -> HttpResponse:
        response = rendered()
        response["Cache-Control"] = explicit
        return response

    response = public_cache(view)(anonymous_request(request_factory))

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_ON)
def test_deferred_view_no_cache_header_stays_private(
    request_factory: RequestFactory,
) -> None:
    request = anonymous_request(request_factory)

    def view(request: HttpRequest) -> TemplateResponse:
        response = TemplateResponse(request, "htmx/page.html")
        response["Cache-Control"] = "no-cache"
        return response

    response = public_cache(view)(request)

    assert cache_control(response) == "no-cache"
    response.render()
    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@pytest.mark.parametrize(
    "path",
    [
        "/accounts/login/",
        "/admin/",
        "/dashboard/",
        "/orgs/acme/",
        "/profile/",
        "/settings/",
    ],
)
@override_settings(**CACHING_ON)
def test_never_public_path_is_private(
    request_factory: RequestFactory, path: str
) -> None:
    response = public_cache(lambda request: rendered())(
        anonymous_request(request_factory, path)
    )

    assert cache_control(response) == PRIVATE_CACHE_CONTROL


@override_settings(**CACHING_OFF)
def test_marker_needs_the_setting_to_be_a_candidate(
    request_factory: RequestFactory,
) -> None:
    request = anonymous_request(request_factory)
    public_cache(lambda request: rendered())(request)

    assert may_serve_public_cache(request) is False


@override_settings(**CACHING_ON)
def test_marked_function_view_is_a_public_candidate(
    request_factory: RequestFactory,
) -> None:
    request = anonymous_request(request_factory)
    public_cache(lambda request: rendered())(request)

    assert may_serve_public_cache(request) is True


@override_settings(**CACHING_ON)
def test_unmarked_view_is_not_a_public_candidate(
    request_factory: RequestFactory,
) -> None:
    assert may_serve_public_cache(anonymous_request(request_factory)) is False


@override_settings(**CACHING_ON)
def test_marked_class_view_is_a_public_candidate(
    request_factory: RequestFactory,
) -> None:
    class PageView(PublicCacheMixin, View):
        def get(self, request: HttpRequest) -> HttpResponse:
            return rendered()

    request = anonymous_request(request_factory)
    PageView.as_view()(request)

    assert may_serve_public_cache(request) is True


@override_settings(**CACHING_ON)
def test_authenticated_marked_request_is_not_a_public_candidate(
    request_factory: RequestFactory,
) -> None:
    request = anonymous_request(request_factory)
    request.user = SimpleNamespace(is_authenticated=True)
    public_cache(lambda request: rendered())(request)

    assert may_serve_public_cache(request) is False


@override_settings(**CACHING_ON)
def test_csrf_rendering_is_not_a_public_candidate(
    request_factory: RequestFactory,
) -> None:
    request = anonymous_request(request_factory)
    request.META["CSRF_COOKIE_NEEDS_UPDATE"] = True
    public_cache(lambda request: rendered())(request)

    assert may_serve_public_cache(request) is False
