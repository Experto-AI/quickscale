"""Tests for the QuickScale analytics module-owned page."""

from __future__ import annotations

import re

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse

DASHBOARD_TEST_MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
]


def _dashboard_url() -> str:
    return reverse("quickscale_analytics:dashboard")


def _user(username: str):
    return get_user_model().objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password="password123",
    )


def _staff_user(username: str = "analytics-staff"):
    """Create a staff user who is also a superuser.

    The superuser half keeps the same tests green under the
    with-orgs settings variant, where the tenant middleware admits
    only the platform operator ahead of the dashboard guard.
    """
    return get_user_model().objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password="password123",
        is_staff=True,
        is_superuser=True,
    )


@pytest.mark.django_db
def test_analytics_dashboard_redirects_anonymous_users_to_login(client) -> None:
    """Anonymous visitors enter the configured auth flow before the page."""
    dashboard_url = _dashboard_url()

    response = client.get(dashboard_url)

    assert response.status_code == 302
    assert response["Location"] == f"/admin/login/?next={dashboard_url}"


@pytest.mark.django_db
def test_analytics_dashboard_staff_signs_in_through_admin(client) -> None:
    """A staff visitor signs in at the admin login and returns to the page."""
    staff = _staff_user("analytics-signin")
    dashboard_url = _dashboard_url()

    response = client.post(
        f"/admin/login/?next={dashboard_url}",
        {"username": staff.username, "password": "password123", "next": dashboard_url},
    )

    assert response.status_code == 302
    assert response["Location"] == dashboard_url

    response = client.get(dashboard_url)
    assert response.status_code == 200


@pytest.mark.django_db
@pytest.mark.skipif(
    "quickscale_modules_orgs" not in settings.INSTALLED_APPS,
    reason="orgs-installed settings variant only",
)
def test_analytics_dashboard_refuses_org_viewer_with_active_org(client) -> None:
    """An org viewer with an active org is refused by the staff guard."""
    from quickscale_modules_orgs._constants import ACTIVE_ORG_SESSION_KEY
    from quickscale_modules_orgs.models import (
        OrgRole,
        Organization,
        OrganizationMembership,
    )

    user = _user("analytics-org-viewer")
    organization = Organization.objects.create_personal_for(user)
    OrganizationMembership.objects.filter(user=user, organization=organization).update(
        role=OrgRole.VIEWER
    )
    client.force_login(user)
    session = client.session
    session[ACTIVE_ORG_SESSION_KEY] = str(organization.id)
    session.save()

    response = client.get(_dashboard_url())

    assert response.status_code == 403


@pytest.mark.django_db
@pytest.mark.skipif(
    "quickscale_modules_orgs" not in settings.INSTALLED_APPS,
    reason="orgs-installed settings variant only",
)
@override_settings(QS_ORGS_MODE="solo")
def test_analytics_dashboard_solo_refusal_creates_no_personal_org(client) -> None:
    """Solo mode: a refused dashboard request creates no personal org."""
    from quickscale_modules_orgs.models import Organization, OrganizationMembership

    user = _user("analytics-solo-outsider")
    client.force_login(user)
    organizations_before = Organization.objects.count()

    response = client.get(_dashboard_url())

    assert response.status_code == 403
    assert Organization.objects.count() == organizations_before
    assert not OrganizationMembership.objects.filter(user=user).exists()


@pytest.mark.django_db
@override_settings(MIDDLEWARE=DASHBOARD_TEST_MIDDLEWARE)
def test_analytics_dashboard_refuses_authenticated_non_staff_user(client) -> None:
    """An authenticated user without staff access is refused (403)."""
    client.force_login(_user("analytics-non-staff"))

    response = client.get(_dashboard_url())

    assert response.status_code == 403


@pytest.mark.django_db
def test_analytics_dashboard_returns_200_for_staff(client) -> None:
    """A logged-in staff user renders the analytics overview page."""
    user = _staff_user()
    client.force_login(user)

    response = client.get(_dashboard_url())

    content = response.content.decode()
    assert response.status_code == 200
    assert "Analytics" in content
    visible = re.sub(r"<!--.*?-->", "", content, flags=re.DOTALL)
    assert visible.count('<main class="qs-main">') == 1
    main_start = visible.index('<main class="qs-main">')
    main_end = visible.index("</main>", main_start)
    assert main_start < visible.index('id="analytics-root"') < main_end


@pytest.mark.django_db
@override_settings(QS_ANALYTICS_ENABLED=False)
def test_analytics_dashboard_reports_disabled(client) -> None:
    """The analytics dashboard indicates when analytics is disabled."""
    user = _staff_user("analytics-staff-disabled")
    client.force_login(user)

    response = client.get(_dashboard_url())

    assert response.status_code == 200
    assert "disabled" in response.content.decode().lower()
