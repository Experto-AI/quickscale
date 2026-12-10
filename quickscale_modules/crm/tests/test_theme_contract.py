"""Theme-to-API contract test for the CRM dashboard's stat cards.

The CRM dashboard template renders the organization's contact, company and
deal totals, and ``crm/api/stats/`` returns the same totals plus the tag
count.  This test reads both sides and checks the expectation against the
endpoint's rendered DRF response, so a renamed or re-wrapped key fails here.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from django.urls import reverse
from rest_framework import status

import quickscale_core

THEME_CRM_DASHBOARD = (
    Path(quickscale_core.__file__).resolve().parent
    / "generator"
    / "templates"
    / "themes"
    / "showcase_react"
)

MODULE_CRM_DASHBOARD = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "quickscale_modules_crm"
    / "templates"
    / "quickscale_crm"
    / "dashboard.html"
)

#: The stats response carries the four organization totals.
EXPECTED_STATS_KEYS = {"contacts", "companies", "deals", "tags"}


@pytest.mark.django_db
class TestCrmStatsThemeContract:
    """The CRM dashboard and the rendered stats response agree on one shape."""

    def test_dashboard_renders_the_stat_cards(self) -> None:
        """The dashboard template renders the endpoint's contact/company/deal totals."""
        source = MODULE_CRM_DASHBOARD.read_text(encoding="utf-8")

        for key in ("contacts", "companies", "deals"):
            assert f'data-crm-stat="{key}"' in source, key
        assert reverse("quickscale_crm:stats") == "/crm/api/stats/"

    def test_dashboard_and_response_agree(self, viewer_client) -> None:
        """The rendered totals and the JSON response use the same keys."""
        source = MODULE_CRM_DASHBOARD.read_text(encoding="utf-8")
        response = viewer_client.get(reverse("quickscale_crm:stats"))

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert set(body) == EXPECTED_STATS_KEYS
        assert all(type(value) is int for value in body.values())

        for key in ("contacts", "companies", "deals"):
            assert f'data-crm-stat="{key}"' in source, key
            assert key in body

    def test_dashboard_view_is_the_module_page(self) -> None:
        """The module's own dashboard view serves /crm/dashboard/ on the kit."""
        from quickscale_modules_crm.views import CRMDashboardView

        assert CRMDashboardView.template_name == "quickscale_crm/dashboard.html"
        assert reverse("quickscale_crm:dashboard") == "/crm/dashboard/"
