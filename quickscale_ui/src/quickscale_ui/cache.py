"""Public caching for anonymous, cache-safe pages.

The design system decides two switches for public caching
(``docs/planning/shared-design-system.md`` § 4, round 13; the binding rules are
in ``docs/technical/design_system.md``): the project setting
``QS_PUBLIC_CACHING`` is off by default, and a view is public-cacheable only
when it also carries the kit's marker, :func:`public_cache` on a function view
or :class:`PublicCacheMixin` on a class-based view.  An unmarked view never
receives a header from this module.

A marked view sends ``Cache-Control: public, max-age=300,
stale-while-revalidate=86400`` only to a 200 ``GET`` or ``HEAD`` response for
an anonymous request with no session cookie, no pending messages, no htmx
request and no cookie set by the response.  Every other response receives
``private, no-store``: an authenticated request, a request that uses the CSRF
token, a request carrying the session cookie, a pending message, an htmx
request, a non-200 status, a response cookie, a path under the org,
account, admin, dashboard, profile or settings prefixes, or a response that
already carries an explicit ``no-cache`` policy — that policy is normalized
to ``private, no-store``, never replaced by the public freshness header.

A page with a CSRF-token form is never marked public; when one is marked by
mistake, the CSRF-token check and the response-cookie check keep it private.

The marker also records the request, so the kit shell can omit its CSRF meta
token from a response the helper may serve publicly: a cached page never
carries a per-visitor token.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any, Final

from django.conf import settings
from django.http import HttpRequest, HttpResponseBase
from django.template.response import TemplateResponse

__all__ = [
    "PRIVATE_CACHE_CONTROL",
    "PUBLIC_CACHE_CONTROL",
    "PublicCacheMixin",
    "may_serve_public_cache",
    "public_cache",
]

#: The public lifetime the design system fixes for a cache-safe page.
PUBLIC_CACHE_CONTROL: Final[str] = "public, max-age=300, stale-while-revalidate=86400"
#: The header every non-cacheable response receives from a marked view.
PRIVATE_CACHE_CONTROL: Final[str] = "private, no-store"
#: The project setting that turns the helper on.
PUBLIC_CACHING_SETTING: Final[str] = "QS_PUBLIC_CACHING"
#: The request attribute a marked view sets before its body runs.
MARKED_REQUEST_ATTRIBUTE: Final[str] = "_quickscale_public_cache_marked"

#: Paths whose response is never public, even when a view is marked.
_NEVER_PUBLIC_PREFIXES: Final[tuple[str, ...]] = (
    "/accounts/",
    "/admin/",
    "/dashboard/",
    "/orgs/",
    "/profile/",
    "/settings/",
)


def public_cache(
    view: Callable[..., HttpResponseBase],
) -> Callable[..., HttpResponseBase]:
    """Mark a function view as cacheable for anonymous visitors.

    The view's response passes through :func:`apply_public_cache`; the setting
    and the request/response checks decide the final header.
    """

    @wraps(view)
    def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        setattr(request, MARKED_REQUEST_ATTRIBUTE, True)
        return _mark_response(request, view(request, *args, **kwargs))

    return wrapper


class PublicCacheMixin:
    """Mark a class-based view as cacheable for anonymous visitors.

    Put the mixin first in the view's bases so its ``dispatch`` wraps the
    response after the view and the org-scope mixin have rendered it.
    """

    def dispatch(
        self, request: HttpRequest, *args: Any, **kwargs: Any
    ) -> HttpResponseBase:
        """Apply the public or private cache header to the dispatch result."""
        setattr(request, MARKED_REQUEST_ATTRIBUTE, True)
        response = super().dispatch(request, *args, **kwargs)  # type: ignore[misc]
        return _mark_response(request, response)


def may_serve_public_cache(request: HttpRequest) -> bool:
    """Return whether a marked view may serve this request's response publicly.

    The kit shell calls this while the response is still rendering, to decide
    whether it may embed the per-visitor CSRF token.  Only the request-side
    checks can run yet; the final header still belongs to
    :func:`apply_public_cache`, which also inspects the response.  A response
    this function calls public-cacheable must not carry the token even when a
    later response check would keep it private.
    """
    if not getattr(settings, PUBLIC_CACHING_SETTING, False):
        return False
    if not getattr(request, MARKED_REQUEST_ATTRIBUTE, False):
        return False
    return not _request_stays_private(request)


def _mark_response(
    request: HttpRequest, response: HttpResponseBase
) -> HttpResponseBase:
    """Decide the header now, or after a deferred template finishes rendering.

    A generic ``TemplateResponse`` has not executed its template when the view
    returns, so a rendered ``{% csrf_token %}`` and any render-time cookie are
    not visible yet.  The post-render callback runs after the template renders
    and before the CSRF middleware adds its response cookie; the
    ``CSRF_COOKIE_NEEDS_UPDATE`` check then keeps the response private.
    """
    if not getattr(settings, PUBLIC_CACHING_SETTING, False):
        return response
    if isinstance(response, TemplateResponse) and not response.is_rendered:

        def _apply_after_render(rendered: HttpResponseBase) -> None:
            apply_public_cache(request, rendered)

        response.add_post_render_callback(_apply_after_render)
        return response
    return apply_public_cache(request, response)


def apply_public_cache(
    request: HttpRequest, response: HttpResponseBase
) -> HttpResponseBase:
    """Apply the cache header a marked view earns for this request."""
    if not getattr(settings, PUBLIC_CACHING_SETTING, False):
        return response

    if _must_stay_private(request, response):
        response["Cache-Control"] = PRIVATE_CACHE_CONTROL
        return response

    if response.status_code == 200:
        response["Cache-Control"] = PUBLIC_CACHE_CONTROL
    else:
        response["Cache-Control"] = PRIVATE_CACHE_CONTROL
    return response


def _must_stay_private(request: HttpRequest, response: HttpResponseBase) -> bool:
    """Return whether this marked response must keep the private header."""
    if _request_stays_private(request):
        return True
    if response.has_header("Set-Cookie") or getattr(response, "cookies", None):
        return True

    cache_control = response.get("Cache-Control", "").lower()
    # An explicit ``no-cache`` policy is a revalidation requirement: keep the
    # response out of the public header instead of replacing it with the
    # default freshness and stale-while-revalidate directives.
    return (
        "private" in cache_control
        or "no-store" in cache_control
        or "no-cache" in cache_control
    )


def _request_stays_private(request: HttpRequest) -> bool:
    """Return whether the request alone forbids a public response."""
    if request.method not in {"GET", "HEAD"}:
        return True

    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return True

    # The anonymous page cache bypasses any request carrying the session
    # cookie (the design system's P16 rule), so the origin never marks one
    # public.  Other cookies, such as a CSRF cookie, do not identify a user.
    if settings.SESSION_COOKIE_NAME in request.COOKIES:
        return True
    # ``{% csrf_token %}`` sets this flag; a marked view that renders a form
    # must not serve a public header even though the cookie is added by the
    # CSRF middleware after the view returns.
    if request.META.get("CSRF_COOKIE_NEEDS_UPDATE"):
        return True
    if request.headers.get("HX-Request") == "true":
        return True
    messages = getattr(request, "_messages", None)
    if messages is not None and len(messages) > 0:
        return True
    return request.path.startswith(_NEVER_PUBLIC_PREFIXES)
