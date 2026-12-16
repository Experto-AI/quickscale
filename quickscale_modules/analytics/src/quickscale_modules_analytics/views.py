"""HTTP views for the QuickScale analytics module."""

from __future__ import annotations

from typing import Any, cast

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.http import HttpRequest, HttpResponse
from django.urls import reverse_lazy
from django.views.generic import TemplateView

from quickscale_modules_analytics._settings import (
    get_analytics_runtime_settings,
)
from quickscale_modules_analytics.services import is_analytics_active


class AnalyticsDashboardView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """Module-owned analytics overview page.

    This is a site-wide page with no tenant-scoped data, so it requires a
    logged-in staff user: anonymous visitors are redirected to login, an
    authenticated non-staff user is refused, and staff reach the page
    whether or not any other module is installed.
    """

    template_name = "quickscale_analytics/dashboard.html"

    # The admin sign-in is the one login surface every generated project
    # mounts, including a project with analytics alone and no accounts
    # module; only staff accounts can proceed past it to this page.
    login_url = reverse_lazy("admin:login")

    def test_func(self) -> bool:
        """Allow only logged-in staff users (login itself runs first)."""
        return bool(getattr(self.request.user, "is_staff", False))

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """Require login first, then staff access."""
        return cast(HttpResponse, super().dispatch(request, *args, **kwargs))

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        snapshot = get_analytics_runtime_settings()
        context.update(
            {
                "analytics_active": is_analytics_active(),
                "analytics_provider": snapshot.provider,
                "analytics_enabled": snapshot.enabled,
                "posthog_host": snapshot.resolve_posthog_host(),
            }
        )
        return context
