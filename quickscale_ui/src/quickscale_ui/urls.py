"""URL patterns for the QuickScale UI kit's failure-report endpoint."""

from __future__ import annotations

from django.urls import path

from quickscale_ui import reporting

app_name = "quickscale_ui"

urlpatterns = [
    path("csp-report/", reporting.csp_report, name="csp_report"),
]
