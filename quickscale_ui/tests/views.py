"""Minimal views that exercise the kit's htmx helpers and middleware."""

from __future__ import annotations

from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.shortcuts import render
from django.template import engines
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from quickscale_ui.htmx import (
    fragment_response,
    htmx_redirect,
    invalid_form_response,
)

PAGE_TEMPLATE = "htmx/page.html"
PAGE_PARTIAL = "page_content"

#: Set by the browser CSRF test fixture to the generated starter base it serves.
GENERATED_SHELL_BASE: Path | None = None


def page(request: HttpRequest) -> HttpResponse:
    """Render the page URL as a full page or its fragment."""
    return fragment_response(
        request,
        PAGE_TEMPLATE,
        partial=PAGE_PARTIAL,
        context={"value": "page"},
    )


def fragment_url(request: HttpRequest) -> HttpResponse:
    """Render a fragment URL owned by the page."""
    return fragment_response(
        request,
        PAGE_TEMPLATE,
        partial=PAGE_PARTIAL,
        context={"value": "fragment"},
        parent_url="/htmx-page/",
    )


def invalid_form(request: HttpRequest) -> HttpResponse:
    """Re-render an invalid form fragment with 422."""
    return invalid_form_response(
        request,
        PAGE_TEMPLATE,
        partial=PAGE_PARTIAL,
        context={"value": "invalid"},
    )


def message_response(request: HttpRequest) -> HttpResponse:
    """Return a normal fragment response with a pending message."""
    messages.success(request, "Saved.")
    return HttpResponse('<div id="row">row</div>')


def redirect_response(request: HttpRequest) -> HttpResponse:
    """Complete a submit and leave its message for the next page."""
    messages.success(request, "Saved.")
    return htmx_redirect("/htmx-page/")


def messages_page(request: HttpRequest) -> HttpResponse:
    """Render the page that owns the message region."""
    return render(request, "htmx/messages_page.html")


def no_content(request: HttpRequest) -> HttpResponse:
    """Complete an inline action with 204; its message waits for a page."""
    messages.success(request, "Saved.")
    return HttpResponse(status=204)


def denied(request: HttpRequest) -> HttpResponse:
    """Answer a request with a 403."""
    return HttpResponseForbidden('<div id="row">denied</div>')


@login_required
def protected(request: HttpRequest) -> HttpResponse:
    """Redirect anonymous users to the configured login URL."""
    return HttpResponse('<div id="row">secret</div>')


def login(request: HttpRequest) -> HttpResponse:
    """Render the login destination."""
    return HttpResponse('<div id="login">login</div>')


def server_error(request: HttpRequest) -> HttpResponse:
    """Raise an error the global htmx handler owns."""
    raise RuntimeError("test server error")


@ensure_csrf_cookie
def csrf_page(request: HttpRequest) -> HttpResponse:
    """Render the page that loads the kit CSRF script.

    ``?meta=1`` renders the server-injected masked token; the default page
    renders no token, so its script run proves the cookie fallback.
    """
    context = {"render_meta_token": request.GET.get("meta") == "1"}
    return render(request, "htmx/csrf_page.html", context)


@require_POST
def csrf_post(request: HttpRequest) -> HttpResponse:
    """Answer a CSRF-protected POST the kit script enables."""
    return HttpResponse("csrf-ok")


def generated_shell(request: HttpRequest) -> HttpResponse:
    """Render the generated starter base for the shell CSRF browser test.

    Rendering it through a real request binds the shell's CSRF meta token to
    the response cookie the browser sends back with its POST.
    """
    if GENERATED_SHELL_BASE is None:
        raise RuntimeError("the generated shell base is not configured")
    template = engines["django"].from_string(
        GENERATED_SHELL_BASE.read_text(encoding="utf-8")
    )
    return HttpResponse(template.render({"enabled_modules": []}, request))
