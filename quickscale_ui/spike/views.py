"""Views for the scratch UI kit comparison page."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render


def comparison(request: HttpRequest) -> HttpResponse:
    """Render the kit-versus-shadcn comparison page."""
    return render(
        request,
        "spike/comparison.html",
        {"spike_assets": True},
    )
