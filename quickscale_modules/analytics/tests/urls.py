"""URL configuration for analytics module tests."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("analytics/", include("quickscale_modules_analytics.urls")),
]
