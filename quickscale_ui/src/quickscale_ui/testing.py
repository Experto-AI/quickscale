"""Test helpers for projects and modules that exercise the kit's htmx rules.

``django_htmx.middleware.HtmxMiddleware`` reads its request headers, so a test
client request is only an htmx request when those headers are present.  Modules
use ``htmx_request`` rather than restating the header names.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpResponse
from django.test import Client


def htmx_request(
    client: Client,
    method: str,
    path: str,
    *,
    current_url: str | None = None,
    history_restore: bool = False,
    target: str | None = None,
    **kwargs: Any,
) -> HttpResponse:
    """Issue a request carrying the headers a browser's htmx sends."""
    headers: dict[str, str] = {"HX-Request": "true"}
    if current_url is not None:
        headers["HX-Current-URL"] = current_url
    if history_restore:
        headers["HX-History-Restore-Request"] = "true"
    if target is not None:
        headers["HX-Target"] = target
    response: HttpResponse = getattr(client, method)(path, headers=headers, **kwargs)
    return response
