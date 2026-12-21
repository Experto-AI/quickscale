"""htmx response middleware for the QuickScale UI kit.

Implements the design-system htmx rulebook
(``docs/planning/shared-design-system.md`` § 7):

* pending Django messages are attached to an htmx response as an out-of-band
  swap of the single ``#qs-messages`` region, except on a redirect or a
  bodyless response, where they wait for the next page;
* an anonymous login redirect on an htmx request becomes ``HX-Redirect`` to
  login with ``?next=`` from htmx's ``HX-Current-URL`` header; a request that
  omits the header is rejected instead of guessing a target;
* a 403 sends ``HX-Reswap: none`` and an out-of-band permission message, so
  nothing swaps into the target, and ``HX-Push-Url: false`` so the denied
  request does not push its URL into history either.

Place ``QuickScaleHtmxMiddleware`` after
``django_htmx.middleware.HtmxMiddleware`` (``request.htmx``) and after
``django.contrib.messages.middleware.MessageMiddleware`` (pending messages).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.contrib.messages import get_messages
from django.http import (
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseBase,
)
from django.shortcuts import resolve_url
from django.utils.cache import patch_vary_headers

from quickscale_ui.htmx import (
    HX_CURRENT_URL,
    HX_HISTORY_RESTORE_REQUEST,
    HX_REQUEST,
    htmx_current_url,
    htmx_redirect,
    is_history_restore_request,
    is_htmx_request,
    render_messages_region,
)

_REDIRECT_STATUSES: Final[frozenset[int]] = frozenset({301, 302, 307, 308})
_BODYLESS_STATUSES: Final[frozenset[int]] = frozenset({204, 205, 304})
_PERMISSION_MESSAGE: Final[str] = "You don't have permission."


@dataclass(frozen=True)
class _SyntheticMessage:
    """A message the middleware adds without storing it in the framework."""

    tags: str
    text: str

    def __str__(self) -> str:
        return self.text


class QuickScaleHtmxMiddleware:
    """Apply the kit's htmx response rules to htmx requests."""

    sync_capable = True
    async_capable = False

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        response = self.get_response(request)
        if not is_htmx_request(request):
            return response

        login_response = self._login_redirect(request, response)
        if login_response is not None:
            return login_response

        if not isinstance(response, HttpResponse):
            return response
        if not response.get("Content-Type", "").lower().startswith("text/html"):
            return response
        if response.has_header("HX-Redirect"):
            return response

        extra: tuple[_SyntheticMessage, ...] = ()
        if response.status_code == 403:
            response["HX-Reswap"] = "none"
            # A denied request swaps only the permission message out of band;
            # it must not push the requested URL into history either.
            response["HX-Push-Url"] = "false"
            extra = (_SyntheticMessage(tags="error", text=_PERMISSION_MESSAGE),)

        if response.status_code in _BODYLESS_STATUSES:
            # The server removes this body, so a message attached here would be
            # consumed without reaching the page; it waits for the next one.
            return response
        if is_history_restore_request(request) and not extra:
            # htmx asked for the full page; its template renders the region.
            # The omitted OOB markup is itself a variant, so this unchanged
            # response varies on the restore header too.
            patch_vary_headers(response, (HX_REQUEST, HX_HISTORY_RESTORE_REQUEST))
            return response
        if 300 <= response.status_code < 400:
            # The browser follows the redirect and discards this body, so
            # attaching the messages here would lose them.
            return response

        return self._attach_messages(response, request, extra)

    def _login_redirect(
        self, request: HttpRequest, response: HttpResponseBase
    ) -> HttpResponse | None:
        """Turn an anonymous login redirect into ``HX-Redirect``."""
        if response.status_code not in _REDIRECT_STATUSES:
            return None
        location = response.headers.get("Location")
        if not location:
            return None
        login_url = resolve_url(settings.LOGIN_URL)
        if urlsplit(location).path != urlsplit(login_url).path:
            return None
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            return None
        target = htmx_current_url(request)
        if target is None:
            rejected = HttpResponseBadRequest(
                "HX-Current-URL is required to build the login redirect for an "
                "htmx request; the page URL cannot be inferred from the request."
            )
            patch_vary_headers(rejected, (HX_REQUEST, HX_CURRENT_URL))
            return rejected
        redirected = htmx_redirect(_with_next(login_url, target))
        patch_vary_headers(redirected, (HX_REQUEST, HX_CURRENT_URL))
        return redirected

    def _attach_messages(
        self,
        response: HttpResponse,
        request: HttpRequest,
        extra: tuple[_SyntheticMessage, ...],
    ) -> HttpResponse:
        pending = list(get_messages(request))
        if not pending and not extra:
            patch_vary_headers(response, (HX_REQUEST, HX_HISTORY_RESTORE_REQUEST))
            return response
        markup = render_messages_region([*pending, *extra], oob=True)
        response.content += markup.encode(response.charset or "utf-8")
        patch_vary_headers(response, (HX_REQUEST, HX_HISTORY_RESTORE_REQUEST))
        return response


def _with_next(url: str, next_url: str) -> str:
    """Return ``url`` with its ``next`` query parameter replaced."""
    parts = urlsplit(url)
    query = [(key, value) for key, value in parse_qsl(parts.query) if key != "next"]
    query.append(("next", next_url))
    return urlunsplit(parts._replace(query=urlencode(query)))
