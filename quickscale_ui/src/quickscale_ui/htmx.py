"""Server-side helpers for the QuickScale htmx rulebook.

The rule text lives in ``docs/planning/shared-design-system.md`` § 7 and the
authoritative summary in ``docs/technical/design_system.md``.  Modules use
these helpers instead of inventing their own htmx conventions.

``django_htmx.middleware.HtmxMiddleware`` must be installed: the helpers read
``request.htmx`` and fail loudly when it is missing, rather than silently
treating a fragment request as a full page.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Final, cast

from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.loader import render_to_string
from django.utils.cache import patch_vary_headers
from django_htmx.middleware import HtmxDetails

from quickscale_ui.templatetags.qs_ui import serialize_messages

HX_REQUEST: Final[str] = "HX-Request"
HX_HISTORY_RESTORE_REQUEST: Final[str] = "HX-History-Restore-Request"
HX_CURRENT_URL: Final[str] = "HX-Current-URL"


def htmx_details(request: HttpRequest) -> HtmxDetails:
    """Return django-htmx's request details, or fail on a missing middleware."""
    details = getattr(request, "htmx", None)
    if details is None:
        raise ImproperlyConfigured(
            "request.htmx is missing; add django_htmx.middleware.HtmxMiddleware "
            "to MIDDLEWARE before using the quickscale_ui htmx helpers"
        )
    return cast(HtmxDetails, details)


def is_htmx_request(request: HttpRequest) -> bool:
    """Return whether htmx made the request."""
    return bool(htmx_details(request))


def is_history_restore_request(request: HttpRequest) -> bool:
    """Return whether htmx is restoring history and needs the full page."""
    return bool(htmx_details(request).history_restore_request)


def htmx_current_url(request: HttpRequest) -> str | None:
    """Return the page URL htmx sent; it is never the fragment URL."""
    return htmx_details(request).current_url


def htmx_redirect(to: str) -> HttpResponse:
    """Answer a completing submit with ``HX-Redirect`` (Post/Redirect/Get)."""
    response = HttpResponse(status=204)
    response["HX-Redirect"] = to
    return response


def fragment_response(
    request: HttpRequest,
    template_name: str,
    *,
    partial: str | None = None,
    context: Mapping[str, Any] | None = None,
    parent_url: str | None = None,
    status: int = 200,
) -> HttpResponse:
    """Render a fragment for htmx, or the page that owns it.

    A request to the page URL gets the full template unless htmx made it
    without ``HX-History-Restore-Request``, which gets ``template_name#partial``.
    ``parent_url`` marks a fragment URL: a non-htmx request, or a history
    restore, redirects to the parent page.  Every response varies on
    ``HX-Request`` and ``HX-History-Restore-Request`` — both fields that
    select the response — so a shared cache never serves a fragment where
    the restored full page belongs, or the reverse.
    """
    if not is_htmx_request(request) or is_history_restore_request(request):
        if parent_url is not None:
            response: HttpResponse = HttpResponseRedirect(parent_url)
        else:
            response = _render(template_name, context, request, status)
    elif partial is None:
        raise ValueError(
            "fragment_response: partial is required for an htmx fragment response"
        )
    else:
        response = _render(f"{template_name}#{partial}", context, request, status)
    patch_vary_headers(response, (HX_REQUEST, HX_HISTORY_RESTORE_REQUEST))
    return response


def invalid_form_response(
    request: HttpRequest,
    template_name: str,
    *,
    partial: str | None = None,
    context: Mapping[str, Any] | None = None,
    parent_url: str | None = None,
) -> HttpResponse:
    """Re-render an invalid form with HTTP 422, fragment or full page."""
    return fragment_response(
        request,
        template_name,
        partial=partial,
        context=context,
        parent_url=parent_url,
        status=422,
    )


def render_messages_region(messages: Iterable[Any], *, oob: bool = False) -> str:
    """Render the single ``#qs-messages`` region, optionally as an OOB swap."""
    return render_to_string(
        "qs_ui/messages.html",
        {"messages": serialize_messages(messages), "oob": oob},
    )


def _render(
    template_name: str,
    context: Mapping[str, Any] | None,
    request: HttpRequest,
    status: int,
) -> HttpResponse:
    return HttpResponse(
        render_to_string(template_name, dict(context or {}), request),
        status=status,
    )
