"""URL configuration for analytics tests with orgs installed.

Mirrors a generated project with both modules mounted, so the tenant
middleware sees the real orgs URL surface beside the dashboard.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("orgs/", include("quickscale_modules_orgs.urls")),
    path("analytics/", include("quickscale_modules_analytics.urls")),
]
