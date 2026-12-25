"""Pre-home URL configuration used to validate the orgs mount contract.

With the orgs module mounted at ``orgs/`` before the project's home route, the
module's own URLs resolve under ``/orgs/`` while the project root stays with
the project (Module Conventions rule 7).
"""

from __future__ import annotations

from django.contrib import admin
from django.urls import include, path

from tests.urls import (
    AdminOnlyMixinView,
    accounts_profile_view,
    api_org_context_view,
    admin_only_view,
    current_org_id_view,
    feature_view,
    healthcheck_view,
    home_view,
    owner_only_view,
)


urlpatterns = [
    path("orgs/", include("quickscale_modules_orgs.urls")),
    path("", home_view, name="home"),
    path("healthcheck/", healthcheck_view, name="healthcheck"),
    path("accounts/profile/", accounts_profile_view, name="accounts-profile"),
    path(
        "orgs/api/<slug:org_slug>/context/",
        api_org_context_view,
        name="api-org-context",
    ),
    path(
        "orgs/<slug:org_slug>/current-org-id/",
        current_org_id_view,
        name="current-org-id",
    ),
    path(
        "orgs/<slug:org_slug>/admin-only/",
        admin_only_view,
        name="admin-only",
    ),
    path(
        "orgs/<slug:org_slug>/owner-only/",
        owner_only_view,
        name="owner-only",
    ),
    path(
        "orgs/<slug:org_slug>/admin-mixin/",
        AdminOnlyMixinView.as_view(),
        name="admin-mixin",
    ),
    path(
        "orgs/<slug:org_slug>/feature/",
        feature_view,
        name="feature-view",
    ),
    # Direct allauth mount, as generated projects mount it, so global account
    # routes (account_login) resolve in this harness.
    path("accounts/", include("allauth.urls")),
    # Include auth URLs so the quickscale_auth namespace is registered
    # in all URL configurations used by the orgs test harness.
    path("accounts/", include("quickscale_modules_auth.urls")),
    path("admin/", admin.site.urls),
]
