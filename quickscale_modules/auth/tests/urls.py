"""URL configuration for testing

The module's mount lives in its manifest's ``url_includes`` entry (``accounts/``);
this harness mounts the same path.
"""

from django.http import HttpResponse
from django.shortcuts import render
from django.urls import include, path
from quickscale_core.runtime import build_seo


def home_view(request):
    """Public landing page for the shell metadata contract."""
    return render(
        request,
        "base.html",
        {
            "page_classification": "public",
            "seo": build_seo(
                "Test Project",
                description="The starter landing page.",
                canonical=request.build_absolute_uri("/"),
            ),
        },
    )


def dummy_password_change(request):
    """Dummy password change view for testing"""
    return HttpResponse("Change Password")


urlpatterns = [
    path("", home_view, name="home"),
    # Include allauth URLs for login, signup, etc.
    path("accounts/", include("allauth.urls")),
    # Add dummy URL for allauth password change (for template rendering in tests)
    path(
        "accounts/password/change/",
        dummy_password_change,
        name="account_change_password",
    ),
    # QuickScale auth URLs
    path(
        "accounts/",
        include(
            ("quickscale_modules_auth.urls", "quickscale_auth"),
            namespace="quickscale_auth",
        ),
    ),
]
