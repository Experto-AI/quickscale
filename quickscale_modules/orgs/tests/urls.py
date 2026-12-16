"""URL configuration for QuickScale organizations module tests."""

from __future__ import annotations

from django.conf import settings
from django.contrib import admin
from django.db import Error as DatabaseError
from django.db import connections
from django.db.migrations.executor import MigrationExecutor
from django.http import HttpResponse
from django.urls import include, path
from django.views import View

from quickscale_core.runtime.settings import database_cache_table_missing

from quickscale_modules_billing._settings import require_org_feature
from quickscale_modules_orgs.models import OrgRole
from quickscale_modules_orgs.permissions import (
    OrgRoleMixin,
    require_org_role,
)
from quickscale_modules_orgs.views import OrgDashboardView


def _current_org_id() -> str:
    """Read the current org ID from the ContextVar.

    Phase 3: middleware no longer does SET LOCAL, so test views read
    the ContextVar instead of the DB-level current_setting. Callers
    that need DB-level RLS manage their own transaction.atomic() +
    tenant_context().
    """
    from quickscale_modules_orgs.current_org import get_current_org_id

    org_id = get_current_org_id()
    return str(org_id) if org_id is not None else "none"


def _current_org_slug(request) -> str:
    organization = getattr(request, "org", None)
    return organization.slug if organization is not None else "none"


def home_view(request):
    return HttpResponse(f"{_current_org_slug(request)}|{_current_org_id()}")


def healthcheck_view(request):
    return HttpResponse(f"{_current_org_slug(request)}|{_current_org_id()}")


def accounts_profile_view(request):
    return HttpResponse(f"{_current_org_slug(request)}|{_current_org_id()}")


def ready_view(request):
    """Mirror of the generated readiness endpoint's three checks.

    Kept in step with ``project_name/urls.py.j2`` so the live-server
    admission test exercises readiness through the same prerequisites
    (database reachable, no pending migration, database cache table
    present) that a generated project serves.
    """
    try:
        connection = connections["default"]
        connection.ensure_connection()
        executor = MigrationExecutor(connection)
        pending_plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
        cache_table_missing = database_cache_table_missing(connection, settings.CACHES)
    except DatabaseError:
        return HttpResponse("NOT READY", content_type="text/plain", status=503)
    if pending_plan or cache_table_missing:
        return HttpResponse("NOT READY", content_type="text/plain", status=503)
    return HttpResponse("OK", content_type="text/plain", status=200)


def current_org_id_view(request, org_slug: str):
    return HttpResponse(_current_org_id())


# ---------------------------------------------------------------------------
# autocommit GUC probe
# ---------------------------------------------------------------------------


def _guc_probe(request) -> str:
    """Return the current DB-level ``app.current_org_id`` GUC value.

    Issued via a direct ``cursor.execute()`` so the priming execute
    wrapper fires and sets the GUC from the ContextVar.  The GUC is
    read inside the same ``cursor.execute()`` call, proving that the
    priming and the tenant SQL share the same short atomic block.
    """
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('app.current_org_id', true)")
        (raw,) = cursor.fetchone()
    return raw if raw is not None else ""


def guc_probe_view(request):
    """Autocommit GUC probe: returns the GUC set by the execute wrapper.

    The execute wrapper issues ``SET LOCAL app.current_org_id``
    from the ContextVar before this view's ``SELECT current_setting``
    runs — inside the same short ``transaction.atomic()`` block.

    Expected response: the organization UUID as a string, or empty
    string when no org context is active.
    """
    return HttpResponse(_guc_probe(request))


def api_org_context_view(request, org_slug: str):
    return HttpResponse(f"{_current_org_slug(request)}|{_current_org_id()}")


@require_org_role(OrgRole.ADMIN)
def admin_only_view(request, org_slug: str):
    return HttpResponse(_current_org_slug(request))


@require_org_role(OrgRole.OWNER)
def owner_only_view(request, org_slug: str):
    return HttpResponse(_current_org_slug(request))


@require_org_feature("crm")
def feature_view(request, org_slug: str):
    return HttpResponse("crm")


class AdminOnlyMixinView(OrgRoleMixin, View):
    min_org_role = OrgRole.ADMIN

    def get(self, request, org_slug: str):
        return HttpResponse(_current_org_slug(request))


urlpatterns = [
    path("", home_view, name="home"),
    path("_guc-probe/", guc_probe_view, name="guc-probe"),
    path("healthcheck/", healthcheck_view, name="healthcheck"),
    path("ready/", ready_view, name="ready"),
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
    # benchmark path — non-management route that triggers middleware
    # session-org resolution (not a /orgs/<slug>/ management bypass).
    path(
        "bench/<slug:org_slug>/",
        OrgDashboardView.as_view(),
        name="bench-org-dashboard",
    ),
    path("orgs/", include("quickscale_modules_orgs.urls")),
    # Flat content routes the active-org selection must reach.  They use the
    # same middleware-resolved session authority as a generated project.
    path("blog/", include("quickscale_modules_blog.urls")),
    path("listings/", include("quickscale_modules_listings.urls")),
    path("crm/", include("quickscale_modules_crm.urls")),
    # The debug-banner discovery walk traverses this mount and correctly
    # skips it: the dashboard is site-wide staff-only, not org-scoped. The
    # module has no models and excludes DEBUG by default, so it needs no
    # service configuration beyond its own settings.
    path("analytics/", include("quickscale_modules_analytics.urls")),
    # The org-creation handoff resolves billing's declared pricing URL, so the
    # harness mounts billing with the same ``billing/`` prefix a generated
    # project uses.
    path("billing/", include("quickscale_modules_billing.urls")),
    # Direct allauth mount, as generated projects mount it, so the login
    # view's un-namespaced reversals (account_login) resolve in this
    # harness; the auth module's own routes keep their namespace below.
    path("accounts/", include("allauth.urls")),
    # AccountDeleteView needs auth URL routing in the test harness
    # so view-level survivor regression can reach it.
    # Use the same explicit namespace tuple pattern as the auth test harness
    # to ensure reverse("quickscale_auth:account_delete") resolves reliably.
    path(
        "accounts/",
        include(
            ("quickscale_modules_auth.urls", "quickscale_auth"),
            namespace="quickscale_auth",
        ),
    ),
    path("admin/", admin.site.urls),
]
