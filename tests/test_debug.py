"""Focused tests for VIEW-AS debug mode: session activation, superuser guard,
middleware override, route ordering, banner rendering, and audit logging.
"""

from __future__ import annotations

import logging
import re
from uuid import UUID

import pytest
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from django.urls import URLResolver, get_resolver

from quickscale_modules_orgs._constants import (
    ACTIVE_ORG_SESSION_KEY,
    DEBUG_AS_ORG_SESSION_KEY,
)
from quickscale_modules_orgs._debug import (
    clear_debug_as_org,
    get_debug_as_org,
    is_debug_as_active,
    set_debug_as_org,
)
from quickscale_modules_orgs.middleware import TenantMiddleware
from quickscale_modules_orgs.models import (
    OrgRole,
    Organization,
    OrganizationMembership,
)
from quickscale_modules_orgs.permissions import OrgRoleMixin
from tests.urls import home_view


# ---------------------------------------------------------------------------
# _debug — session activation / deactivation
# ---------------------------------------------------------------------------


class TestSetDebugAsOrg:
    """set_debug_as_org stores the org PK in the session and logs activation."""

    @pytest.mark.django_db
    def test_sets_session_key(self, rf: RequestFactory) -> None:
        organization = Organization.objects.create(name="Debug", slug="debug")
        user = get_user_model().objects.create_superuser(
            username="super-debug",
            email="super-debug@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {}

        set_debug_as_org(request, organization)

        assert request.session[DEBUG_AS_ORG_SESSION_KEY] == str(organization.pk)

    @pytest.mark.django_db
    def test_logs_activation(
        self, rf: RequestFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        organization = Organization.objects.create(name="LogTest", slug="log-test")
        user = get_user_model().objects.create_superuser(
            username="super-log",
            email="super-log@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {}

        caplog.set_level(logging.INFO)
        set_debug_as_org(request, organization)

        assert any(
            "VIEW-AS debug mode activated" in record.message
            for record in caplog.records
        )
        assert any(
            getattr(record, "org_slug", None) == "log-test" for record in caplog.records
        )
        assert any(getattr(record, "path", None) == "/" for record in caplog.records)

    @pytest.mark.django_db
    def test_activation_keeps_the_name_when_the_slug_is_token_shaped(
        self, rf: RequestFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The formatted activation record keeps the organization name."""
        from quickscale_core.runtime.settings import JsonFormatter

        organization = Organization.objects.create(
            name="North-Atlantic-Labs-2026",
            slug="north-atlantic-labs-2026",
        )
        user = get_user_model().objects.create_superuser(
            username="super-redacted-slug",
            email="super-redacted-slug@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {}

        caplog.set_level(logging.INFO)
        set_debug_as_org(request, organization)

        record = next(
            record
            for record in caplog.records
            if "VIEW-AS debug mode activated" in record.message
        )
        output = JsonFormatter().format(record)

        assert f"organization_ref={str(organization.pk)[:18]}" in output


class TestClearDebugAsOrg:
    """clear_debug_as_org removes the session key and logs exit."""

    @pytest.mark.django_db
    def test_clears_session_key(self, rf: RequestFactory) -> None:
        organization = Organization.objects.create(name="Clear", slug="clear")
        user = get_user_model().objects.create_superuser(
            username="super-clear",
            email="super-clear@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(organization.pk)}

        clear_debug_as_org(request)

        assert DEBUG_AS_ORG_SESSION_KEY not in request.session

    @pytest.mark.django_db
    def test_logs_exit(
        self, rf: RequestFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        organization = Organization.objects.create(name="ExitLog", slug="exit-log")
        user = get_user_model().objects.create_superuser(
            username="super-exit-log",
            email="super-exit-log@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(organization.pk)}

        caplog.set_level(logging.INFO)
        clear_debug_as_org(request)

        assert any(
            "VIEW-AS debug mode exited" in record.message for record in caplog.records
        )

    def test_noop_when_not_active(self, rf: RequestFactory) -> None:
        request = rf.get("/")
        request.session = {}

        # Should not raise.
        clear_debug_as_org(request)

    @pytest.mark.django_db
    def test_banner_exit_logs_the_ref_after_the_organization_is_missing(
        self, client, settings, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The banner exit route still records the stable ref for a missing org."""
        import uuid

        from django.urls import reverse

        from quickscale_core.runtime.settings import JsonFormatter

        settings.QS_ORGS_MODE = "saas"
        org_id = uuid.uuid4()
        user = get_user_model().objects.create_superuser(
            username="super-banner-exit",
            email="super-banner-exit@example.com",
            password="secret123",
        )
        client.force_login(user)
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(org_id)
        session.save()

        caplog.set_level(logging.INFO)
        response = client.post(reverse("quickscale_orgs:debug_exit_root"))

        assert response.status_code == 302
        assert DEBUG_AS_ORG_SESSION_KEY not in client.session
        record = next(
            record
            for record in caplog.records
            if "VIEW-AS debug mode exited" in record.message
        )
        output = JsonFormatter().format(record)
        assert f"organization_ref={str(org_id)[:18]}" in output

    @pytest.mark.django_db
    def test_banner_renders_the_exit_without_an_active_org(
        self, rf: RequestFactory
    ) -> None:
        """The stale VIEW-AS banner still offers the slugless exit control."""
        import uuid

        from django.template.loader import render_to_string
        from django.urls import reverse

        user = get_user_model().objects.create_superuser(
            username="super-banner-render",
            email="super-banner-render@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(uuid.uuid4())}

        rendered = render_to_string(
            "quickscale_orgs/_debug_banner.html",
            request=request,
        )

        assert "Exit debug mode" in rendered
        assert reverse("quickscale_orgs:debug_exit_root") in rendered

    @pytest.mark.django_db
    def test_exit_keeps_the_ref_when_the_organization_is_missing(
        self, rf: RequestFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The parsed session UUID yields the stable ref even without a row."""
        import uuid

        from quickscale_core.runtime.settings import JsonFormatter

        org_id = uuid.uuid4()
        user = get_user_model().objects.create_superuser(
            username="super-exit-missing",
            email="super-exit-missing@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(org_id)}

        caplog.set_level(logging.INFO)
        clear_debug_as_org(request)

        record = next(
            record
            for record in caplog.records
            if "VIEW-AS debug mode exited" in record.message
        )
        output = JsonFormatter().format(record)

        assert DEBUG_AS_ORG_SESSION_KEY not in request.session
        assert f"organization_ref={str(org_id)[:18]}" in output

    def test_malformed_session_value_clears_without_error(
        self, rf: RequestFactory
    ) -> None:
        """A malformed retained VIEW-AS value is cleared, not sent to the UUID field."""
        request = rf.get("/")
        request.session = {DEBUG_AS_ORG_SESSION_KEY: "not-a-uuid"}
        request.user = type("FakeUser", (), {"pk": 1})()

        clear_debug_as_org(request)

        assert DEBUG_AS_ORG_SESSION_KEY not in request.session


# ---------------------------------------------------------------------------
# _debug — get_debug_as_org
# ---------------------------------------------------------------------------


class TestGetDebugAsOrg:
    """get_debug_as_org resolves the debug org or returns None."""

    @pytest.mark.django_db
    def test_returns_org_when_valid(self, rf: RequestFactory) -> None:
        organization = Organization.objects.create(name="Valid", slug="valid")
        user = get_user_model().objects.create_superuser(
            username="super-valid",
            email="super-valid@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(organization.pk)}

        result = get_debug_as_org(request)
        assert result is not None
        assert result.pk == organization.pk

    @pytest.mark.django_db
    def test_returns_none_when_not_set(self, rf: RequestFactory) -> None:
        user = get_user_model().objects.create_superuser(
            username="super-none",
            email="super-none@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {}

        assert get_debug_as_org(request) is None

    @pytest.mark.django_db
    def test_returns_none_for_non_superuser(self, rf: RequestFactory) -> None:
        organization = Organization.objects.create(name="NonSuper", slug="non-super")
        user = get_user_model().objects.create_user(
            username="regular",
            email="regular@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(organization.pk)}

        assert get_debug_as_org(request) is None
        assert DEBUG_AS_ORG_SESSION_KEY not in request.session

    @pytest.mark.django_db
    def test_keeps_a_missing_org_for_the_exit_audit(self, rf: RequestFactory) -> None:
        user = get_user_model().objects.create_superuser(
            username="super-stale",
            email="super-stale@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {
            DEBUG_AS_ORG_SESSION_KEY: "00000000-0000-0000-0000-000000000000"
        }

        assert get_debug_as_org(request) is None
        assert (
            request.session[DEBUG_AS_ORG_SESSION_KEY]
            == "00000000-0000-0000-0000-000000000000"
        )

    @pytest.mark.django_db
    def test_clears_non_uuid_value(self, rf: RequestFactory) -> None:
        user = get_user_model().objects.create_superuser(
            username="super-badval",
            email="super-badval@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: "not-a-uuid"}

        assert get_debug_as_org(request) is None
        assert DEBUG_AS_ORG_SESSION_KEY not in request.session


# ---------------------------------------------------------------------------
# _debug — is_debug_as_active
# ---------------------------------------------------------------------------


class TestIsDebugAsActive:
    """is_debug_as_active returns True only when a valid debug session exists."""

    @pytest.mark.django_db
    def test_true_for_active_session(self, rf: RequestFactory) -> None:
        organization = Organization.objects.create(
            name="ActiveCheck", slug="active-check"
        )
        user = get_user_model().objects.create_superuser(
            username="super-active",
            email="super-active@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(organization.pk)}

        assert is_debug_as_active(request) is True

    @pytest.mark.django_db
    def test_false_without_session(self, rf: RequestFactory) -> None:
        user = get_user_model().objects.create_superuser(
            username="super-inactive",
            email="super-inactive@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {}

        assert is_debug_as_active(request) is False

    @pytest.mark.django_db
    def test_false_for_non_superuser(self, rf: RequestFactory) -> None:
        organization = Organization.objects.create(
            name="NonSuperActive", slug="non-super-active"
        )
        user = get_user_model().objects.create_user(
            username="regular-active",
            email="regular-active@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(organization.pk)}

        assert is_debug_as_active(request) is False


# ---------------------------------------------------------------------------
# Middleware — debug override precedence
# ---------------------------------------------------------------------------


class TestMiddlewareDebugOverride:
    """Middleware debug override must take priority over solo/saas resolution."""

    @pytest.mark.django_db
    def test_debug_org_overrides_saas_session(self, settings) -> None:
        """When debug-as is set, it takes priority over the normal session org."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-mw",
            email="super-mw@example.com",
            password="secret123",
        )
        debug_org = Organization.objects.create(
            name="DebugOverride", slug="debug-override"
        )
        other_org = Organization.objects.create(name="OtherOrg", slug="other-org")
        OrganizationMembership.objects.create(
            user=user, organization=other_org, role=OrgRole.MEMBER
        )

        request = RequestFactory().get("/")
        request.user = user
        request.session = {
            DEBUG_AS_ORG_SESSION_KEY: str(debug_org.pk),
            ACTIVE_ORG_SESSION_KEY: str(other_org.pk),
        }

        response = TenantMiddleware(home_view)(request)

        assert response.status_code == 200
        content = response.content.decode()
        assert debug_org.slug in content

    @pytest.mark.django_db
    def test_debug_org_works_in_solo_mode(self, settings) -> None:
        """Debug override works even in solo mode."""
        settings.QS_ORGS_MODE = "solo"
        user = get_user_model().objects.create_superuser(
            username="super-solo-debug",
            email="super-solo-debug@example.com",
            password="secret123",
        )
        debug_org = Organization.objects.create(name="SoloDebug", slug="solo-debug")

        request = RequestFactory().get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(debug_org.pk)}

        response = TenantMiddleware(home_view)(request)

        assert response.status_code == 200
        content = response.content.decode()
        assert debug_org.slug in content

    @pytest.mark.django_db
    def test_non_superuser_debug_session_is_ignored(self, settings) -> None:
        """Non-superuser debug session is cleared and normal flow applies."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_user(
            username="regular-mw",
            email="regular-mw@example.com",
            password="secret123",
        )
        debug_org = Organization.objects.create(
            name="IgnoredDebug", slug="ignored-debug"
        )

        request = RequestFactory().get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(debug_org.pk)}

        response = TenantMiddleware(home_view)(request)

        assert response.status_code == 302
        assert response.headers["Location"] == "/orgs/"
        assert DEBUG_AS_ORG_SESSION_KEY not in request.session

    @pytest.mark.django_db
    def test_admin_path_stays_exempt_with_debug_session(self, settings) -> None:
        """/admin/ must remain exempt even when a debug session exists."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-admin-exempt",
            email="super-admin-exempt@example.com",
            password="secret123",
        )
        debug_org = Organization.objects.create(name="AdminExempt", slug="admin-exempt")

        request = RequestFactory().get("/admin/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(debug_org.pk)}

        response = TenantMiddleware(home_view)(request)

        assert response.status_code == 200
        assert request.org is None

    @pytest.mark.django_db
    def test_debug_org_bypasses_membership_check(self, settings) -> None:
        """Superuser with debug-as bypasses the normal membership check."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-no-membership",
            email="super-no-membership@example.com",
            password="secret123",
        )
        debug_org = Organization.objects.create(name="NoMember", slug="no-member")

        request = RequestFactory().get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(debug_org.pk)}

        response = TenantMiddleware(home_view)(request)

        assert response.status_code == 200
        content = response.content.decode()
        assert debug_org.slug in content


# ---------------------------------------------------------------------------
# Views — DebugAsOrgView and ExitDebugModeView
# ---------------------------------------------------------------------------


class TestDebugAsOrgView:
    """DebugAsOrgView activates debug mode for superusers only."""

    @pytest.mark.django_db
    def test_activates_debug_for_superuser(self, client, settings) -> None:
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-view-as",
            email="super-view-as@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="ViewAsTarget", slug="view-as-target"
        )
        client.force_login(user)

        response = client.post(
            f"/orgs/{organization.slug}/debug/view-as/",
        )

        assert response.status_code == 302
        assert client.session[DEBUG_AS_ORG_SESSION_KEY] == str(organization.pk)

    @pytest.mark.django_db
    def test_returns_404_for_non_superuser(self, client, settings) -> None:
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_user(
            username="regular-view-as",
            email="regular-view-as@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(name="Blocked", slug="blocked")
        client.force_login(user)

        response = client.post(
            f"/orgs/{organization.slug}/debug/view-as/",
        )

        assert response.status_code == 404

    @pytest.mark.django_db
    def test_returns_404_for_missing_org(self, client, settings) -> None:
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-missing",
            email="super-missing@example.com",
            password="secret123",
        )
        client.force_login(user)

        response = client.post(
            "/orgs/nonexistent/debug/view-as/",
        )

        assert response.status_code == 404

    @pytest.mark.django_db
    def test_get_returns_405(self, client, settings) -> None:
        """DebugAsOrgView is POST-only."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-get",
            email="super-get@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="GetBlocked", slug="get-blocked"
        )
        client.force_login(user)

        response = client.get(
            f"/orgs/{organization.slug}/debug/view-as/",
        )

        assert response.status_code == 405

    @pytest.mark.django_db
    def test_with_valid_next_redirects_to_next(self, client, settings) -> None:
        """A valid same-host next parameter is followed."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-next-valid",
            email="super-next-valid@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(name="NextValid", slug="next-valid")
        client.force_login(user)

        response = client.post(
            f"/orgs/{organization.slug}/debug/view-as/",
            {"next": "http://testserver/some/path/"},
        )

        assert response.status_code == 302
        assert response.headers["Location"] == "http://testserver/some/path/"
        assert client.session[DEBUG_AS_ORG_SESSION_KEY] == str(organization.pk)

    @pytest.mark.django_db
    def test_with_off_site_next_falls_back_to_org_detail(
        self, client, settings
    ) -> None:
        """An off-site next parameter falls back to the org detail redirect."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-next-offsite",
            email="super-next-offsite@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="NextOffSite", slug="next-offsite"
        )
        client.force_login(user)

        response = client.post(
            f"/orgs/{organization.slug}/debug/view-as/",
            {"next": "http://evil.com/phish"},
        )

        assert response.status_code == 302
        assert response.headers["Location"] == f"/orgs/{organization.slug}/"
        assert client.session[DEBUG_AS_ORG_SESSION_KEY] == str(organization.pk)

    @pytest.mark.django_db
    def test_with_disallowed_scheme_next_falls_back(self, client, settings) -> None:
        """A disallowed-scheme next parameter falls back to the org detail."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-next-scheme",
            email="super-next-scheme@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="NextScheme", slug="next-scheme"
        )
        client.force_login(user)

        response = client.post(
            f"/orgs/{organization.slug}/debug/view-as/",
            {"next": "javascript:alert(1)"},
        )

        assert response.status_code == 302
        assert response.headers["Location"] == f"/orgs/{organization.slug}/"
        assert client.session[DEBUG_AS_ORG_SESSION_KEY] == str(organization.pk)


class TestExitDebugModeView:
    """ExitDebugModeView deactivates debug mode for superusers only."""

    @pytest.mark.django_db
    def test_exits_debug_for_superuser(self, client, settings) -> None:
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-exit",
            email="super-exit@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="ExitTarget", slug="exit-target"
        )
        client.force_login(user)
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = client.post(f"/orgs/{organization.slug}/debug/exit/")

        assert response.status_code == 302
        assert DEBUG_AS_ORG_SESSION_KEY not in client.session

    @pytest.mark.django_db
    def test_returns_404_for_non_superuser(self, client, settings) -> None:
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_user(
            username="regular-exit",
            email="regular-exit@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(name="ExitBlock", slug="exit-block")
        client.force_login(user)

        response = client.post(f"/orgs/{organization.slug}/debug/exit/")

        assert response.status_code == 404

    @pytest.mark.django_db
    def test_get_returns_405(self, client, settings) -> None:
        """ExitDebugModeView is POST-only."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-exit-get",
            email="super-exit-get@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="ExitGetBlock", slug="exit-get-block"
        )
        client.force_login(user)

        response = client.get(f"/orgs/{organization.slug}/debug/exit/")

        assert response.status_code == 405

    @pytest.mark.django_db
    def test_with_valid_next_redirects_to_next(self, client, settings) -> None:
        """A valid same-host next parameter is followed on exit."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-exit-next",
            email="super-exit-next@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(name="ExitNext", slug="exit-next")
        client.force_login(user)
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = client.post(
            f"/orgs/{organization.slug}/debug/exit/",
            {"next": "/some/path/"},
        )

        assert response.status_code == 302
        assert response.headers["Location"] == "/some/path/"
        assert DEBUG_AS_ORG_SESSION_KEY not in client.session

    @pytest.mark.django_db
    def test_with_off_site_next_falls_back_to_admin(self, client, settings) -> None:
        """An off-site next parameter falls back to /admin/ on exit."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-exit-offsite",
            email="super-exit-offsite@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="ExitOffSite", slug="exit-offsite"
        )
        client.force_login(user)
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = client.post(
            f"/orgs/{organization.slug}/debug/exit/",
            {"next": "http://evil.com/phish"},
        )

        assert response.status_code == 302
        assert response.headers["Location"] == "/admin/"
        assert DEBUG_AS_ORG_SESSION_KEY not in client.session

    @pytest.mark.django_db
    def test_with_disallowed_scheme_next_falls_back(self, client, settings) -> None:
        """A disallowed-scheme next parameter falls back to /admin/ on exit."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-exit-scheme",
            email="super-exit-scheme@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="ExitScheme", slug="exit-scheme"
        )
        client.force_login(user)
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = client.post(
            f"/orgs/{organization.slug}/debug/exit/",
            {"next": "javascript:alert(1)"},
        )

        assert response.status_code == 302
        assert response.headers["Location"] == "/admin/"
        assert DEBUG_AS_ORG_SESSION_KEY not in client.session


# ---------------------------------------------------------------------------
# Route ordering — debug routes before slug-capturing routes
# ---------------------------------------------------------------------------


class TestDebugRouteOrdering:
    """Debug routes must be matched before the catch-all org slug route."""

    @pytest.mark.django_db
    def test_debug_view_as_route_matches_before_org_dashboard(
        self, client, settings
    ) -> None:
        """A POST to /orgs/<slug>/debug/view-as/ hits the debug view."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-route",
            email="super-route@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(name="RouteTest", slug="route-test")
        OrganizationMembership.objects.create(
            user=user, organization=organization, role=OrgRole.OWNER
        )
        client.force_login(user)

        # Set up the session so that the middleware resolves the debug org
        # if the route match happens to call the dashboard view.
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = client.post(f"/orgs/{organization.slug}/debug/view-as/")

        # If the route hits the dashboard instead of the debug view,
        # the response would be 200 (GET on dashboard) or 405 (POST on dashboard).
        # The debug view returns 302 on success.
        assert response.status_code == 302, (
            "Expected 302 redirect from debug view-as, not 200/405 from dashboard."
        )
        assert client.session[DEBUG_AS_ORG_SESSION_KEY] == str(organization.pk)

    @pytest.mark.django_db
    def test_debug_exit_route_matches_before_org_dashboard(
        self, client, settings
    ) -> None:
        """A POST to /orgs/<slug>/debug/exit/ hits the exit view."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-exit-route",
            email="super-exit-route@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(name="ExitRoute", slug="exit-route")
        OrganizationMembership.objects.create(
            user=user, organization=organization, role=OrgRole.MEMBER
        )
        client.force_login(user)
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = client.post(f"/orgs/{organization.slug}/debug/exit/")

        assert response.status_code == 302, (
            "Expected 302 redirect from exit debug, not 200/405 from dashboard."
        )
        assert DEBUG_AS_ORG_SESSION_KEY not in client.session

    @pytest.mark.django_db
    def test_org_dashboard_still_reachable_via_membership(
        self, client, settings
    ) -> None:
        """Org dashboard remains reachable through its own route."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-dashboard",
            email="super-dashboard@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(name="DashRoute", slug="dash-route")
        OrganizationMembership.objects.create(
            user=user, organization=organization, role=OrgRole.MEMBER
        )
        client.force_login(user)

        response = client.get(f"/orgs/{organization.slug}/")

        assert response.status_code == 200
        assert "Organization dashboard" in response.content.decode()


# ---------------------------------------------------------------------------
# Banner rendering
# ---------------------------------------------------------------------------

_CONVERTER = re.compile(r"<(?:(?P<converter>[a-zA-Z_]\w*):)?(?P<name>[a-zA-Z_]\w*)>")


def _org_scoped_pages(
    prefix: str = "/", resolver: URLResolver | None = None
) -> list[tuple[str, type[object]]]:
    """Return every URL whose view class inherits ``OrgRoleMixin``.

    The walk covers the whole resolver tree, so a newly mounted module page is
    covered without editing this test.  A route that also names another object
    id is still returned: the caller fills it with a placeholder.
    """
    current = resolver or get_resolver()
    pages: list[tuple[str, type]] = []
    for pattern in current.url_patterns:
        route = f"{prefix}{pattern.pattern}"
        if isinstance(pattern, URLResolver):
            pages.extend(_org_scoped_pages(route, pattern))
            continue
        view_class = getattr(pattern.callback, "view_class", None)
        if view_class is not None and issubclass(view_class, OrgRoleMixin):
            pages.append((route, view_class))
    return pages


def _sample_path(route: str, org_slug: str) -> str:
    """Fill a resolver route with values so it can be requested as a real URL."""

    def replace(match: re.Match[str]) -> str:
        converter = match.group("converter") or "str"
        if match.group("name") == "org_slug":
            return org_slug
        if converter == "int":
            return "1"
        if converter == "uuid":
            return str(UUID(int=1))
        return "sample"

    path = _CONVERTER.sub(replace, route)
    return path if path.startswith("/") else f"/{path}"


class TestDebugBanner:
    """The debug banner renders when debug mode is active."""

    @pytest.mark.django_db
    def test_banner_present_when_debug_active(self, client, settings) -> None:
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-banner",
            email="super-banner@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(name="BannerOrg", slug="banner-org")
        OrganizationMembership.objects.create(
            user=user, organization=organization, role=OrgRole.MEMBER
        )
        client.force_login(user)

        # Set debug session
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = client.get(f"/orgs/{organization.slug}/")

        content = response.content.decode()
        assert content.count("VIEW-AS DEBUG MODE") == 1
        assert content.count("Exit debug mode") == 1
        assert organization.name in content

    @pytest.mark.django_db
    def test_discovered_org_scoped_pages_render_the_banner_once(
        self, client, settings
    ) -> None:
        """Every resolver-discovered ``OrgRoleMixin`` page shows one banner.

        The walk replaces the old hard-coded CRM/blog/listings list: the
        module bases no longer include the partial, so a page that renders
        without the shell banner (billing, a theme page) is a failure, and a
        page that kept a module-local include shows two.
        """
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-discovery",
            email="super-discovery@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="DiscoveryOrg", slug="discovery-org"
        )
        OrganizationMembership.objects.create(
            user=user, organization=organization, role=OrgRole.OWNER
        )
        client.force_login(user)
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        pages = _org_scoped_pages()
        discovered = {view_class.__name__ for _, view_class in pages}
        # AnalyticsDashboardView is a site-wide staff-only page, not an
        # org-scoped page, so it carries no banner inventory expectation.
        assert {
            "BillingDashboardView",
            "CRMDashboardView",
            "MemberListView",
            "OrgDashboardView",
            "OrgSettingsView",
        } <= discovered, discovered

        rendered = 0
        for route, view_class in pages:
            response = client.get(_sample_path(route, organization.slug), follow=True)
            content = response.content.decode()
            is_page = (
                response.get("Content-Type", "").startswith("text/html")
                and "<body" in content
            )
            if response.status_code == 405 or not is_page:
                # A POST-only object route or a plain-text harness probe is not
                # a rendered page shell.
                assert "VIEW-AS DEBUG MODE" not in content, route
                continue
            assert response.status_code == 200, (
                f"{route} ({view_class.__name__}) returned {response.status_code}"
            )
            assert content.count("VIEW-AS DEBUG MODE") == 1, (
                f"{route} ({view_class.__name__}) must render the banner exactly once"
            )
            assert content.count("Exit debug mode") == 1, route
            rendered += 1
        assert rendered >= 6

    @pytest.mark.django_db
    def test_banner_absent_when_debug_inactive(self, client, settings) -> None:
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-no-banner",
            email="super-no-banner@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(name="NoBanner", slug="no-banner")
        OrganizationMembership.objects.create(
            user=user, organization=organization, role=OrgRole.MEMBER
        )
        client.force_login(user)

        response = client.get(f"/orgs/{organization.slug}/")

        content = response.content.decode()
        assert content.count("VIEW-AS DEBUG MODE") == 0

    @pytest.mark.django_db
    def test_banner_absent_on_anonymous_public_page(self, client, settings) -> None:
        """An anonymous public page never carries the operator warning."""
        settings.QS_ORGS_MODE = "saas"

        response = client.get("/blog/")

        assert response.status_code == 200
        assert response.content.decode().count("VIEW-AS DEBUG MODE") == 0

    @pytest.mark.django_db
    def test_banner_uses_kit_controls_and_keeps_the_authorized_post_form(
        self, client, settings
    ) -> None:
        """The shell banner renders through the kit and posts to the exit route."""
        from django.urls import reverse

        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-kit-banner",
            email="super-kit-banner@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="KitBannerOrg", slug="kit-banner-org"
        )
        OrganizationMembership.objects.create(
            user=user, organization=organization, role=OrgRole.MEMBER
        )
        client.force_login(user)
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = client.get(f"/orgs/{organization.slug}/")
        content = response.content.decode()

        exit_url = reverse("quickscale_orgs:debug_exit_root")
        assert 'class="qs-alert qs-alert-destructive"' in content
        assert 'class="qs-alert qs-alert-destructive" role="alert"' in content
        assert 'class="qs-alert-title">VIEW-AS DEBUG MODE</div>' in content
        assert 'class="qs-alert-description"' in content
        assert organization.name in content
        assert 'class="qs-btn qs-btn-secondary qs-btn-sm"' in content
        assert f'<form method="post" action="{exit_url}"' in content
        assert 'name="csrfmiddlewaretoken"' in content
        assert "style=" not in content
        button_match = re.search(r"<button\b[^>]*>Exit debug mode</button>", content)
        assert button_match is not None
        assert 'type="submit"' in button_match.group(0)
        assert "tabindex=" not in button_match.group(0)
        assert "onclick=" not in button_match.group(0)

        response = client.post(exit_url)
        assert response.status_code == 302
        assert DEBUG_AS_ORG_SESSION_KEY not in client.session

    @pytest.mark.django_db
    def test_banner_is_unavailable_to_a_non_superuser_with_a_debug_session(
        self, rf: RequestFactory
    ) -> None:
        """A non-superuser session key does not render the operator banner."""
        from django.template.loader import render_to_string

        organization = Organization.objects.create(
            name="RoleBannerOrg", slug="role-banner-org"
        )
        user = get_user_model().objects.create_user(
            username="regular-banner-role",
            email="regular-banner-role@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(organization.pk)}

        rendered = render_to_string(
            "quickscale_orgs/_debug_banner.html", request=request
        )

        assert rendered.strip() == ""
        assert "Exit debug mode" not in rendered


# ---------------------------------------------------------------------------
# Audit logging — middleware resolution logs
# ---------------------------------------------------------------------------


class TestDebugAuditLogging:
    """Audit logging emits structured logs for VIEW-AS resolution."""

    @pytest.mark.django_db
    def test_get_debug_as_org_logs_resolution(
        self, rf: RequestFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        organization = Organization.objects.create(name="AuditOrg", slug="audit-org")
        user = get_user_model().objects.create_superuser(
            username="super-audit",
            email="super-audit@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(organization.pk)}

        caplog.set_level(logging.DEBUG)
        result = get_debug_as_org(request)

        assert result is not None
        assert any(
            "VIEW-AS resolved for request" in record.message
            for record in caplog.records
        )

    @pytest.mark.django_db
    def test_non_superuser_clear_logs_warning(
        self, rf: RequestFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        organization = Organization.objects.create(name="WarnOrg", slug="warn-org")
        user = get_user_model().objects.create_user(
            username="regular-warn",
            email="regular-warn@example.com",
            password="secret123",
        )
        request = rf.get("/")
        request.user = user
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(organization.pk)}

        caplog.set_level(logging.WARNING)
        get_debug_as_org(request)

        assert any(
            "Cleared debug-as session for non-superuser" in record.message
            for record in caplog.records
        )


# ---------------------------------------------------------------------------
# Admin affordances
# ---------------------------------------------------------------------------


class TestAdminAffordances:
    """Admin VIEW-AS affordances — direct session set/clear and end-to-end flow."""

    @pytest.mark.django_db
    def test_admin_view_as_sets_session_and_redirects_to_org_dashboard(
        self, admin_client, settings
    ) -> None:
        """The admin view-as URL sets the debug session and redirects to the org dashboard."""
        settings.QS_ORGS_MODE = "saas"
        organization = Organization.objects.create(
            name="AdminViewAs", slug="admin-view-as"
        )

        response = admin_client.post(
            f"/admin/quickscale_orgs/organization/{organization.slug}/debug/view-as/",
        )

        # The admin view now sets the session directly and redirects to the org detail.
        assert response.status_code == 302
        assert response.headers["Location"] == f"/orgs/{organization.slug}/"
        assert admin_client.session[DEBUG_AS_ORG_SESSION_KEY] == str(organization.pk)

    @pytest.mark.django_db
    def test_admin_exit_debug_clears_session(self, admin_client, settings) -> None:
        """The admin exit-debug URL clears the debug session and redirects to the admin."""
        settings.QS_ORGS_MODE = "saas"
        organization = Organization.objects.create(name="AdminExit", slug="admin-exit")

        # First set debug session
        session = admin_client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = admin_client.post("/admin/quickscale_orgs/organization/debug/exit/")

        assert response.status_code == 302
        assert response.headers["Location"] == ("/admin/quickscale_orgs/organization/")
        assert DEBUG_AS_ORG_SESSION_KEY not in admin_client.session

    @pytest.mark.django_db
    def test_admin_changelist_shows_admin_warning_and_exit_form_when_active(
        self, admin_client, settings
    ) -> None:
        """The admin change list keeps its own warning and POST exit control."""
        from django.urls import reverse

        settings.QS_ORGS_MODE = "saas"
        organization = Organization.objects.create(
            name="AdminBannerOrg", slug="admin-banner-org"
        )
        session = admin_client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = admin_client.get(
            reverse("admin:quickscale_orgs_organization_changelist")
        )
        content = response.content.decode()

        assert response.status_code == 200
        assert '<ul class="messagelist">' in content
        assert '<li class="warning">' in content
        assert "VIEW-AS DEBUG MODE" in content
        assert "Exit VIEW-AS" in content
        assert "Exit debug mode" not in content
        assert 'class="addlink"' in content
        assert 'style="background: #dc2626' not in content
        exit_url = reverse("admin:quickscale_orgs_organization_debug-exit")
        assert f'<form method="post" action="{exit_url}">' in content
        assert '<button type="submit" class="button">Exit VIEW-AS</button>' in content

    @pytest.mark.django_db
    def test_admin_changelist_omits_view_as_warning_when_inactive(
        self, admin_client, settings
    ) -> None:
        """Without an active debug session the admin change list is unchanged."""
        from django.urls import reverse

        settings.QS_ORGS_MODE = "saas"
        response = admin_client.get(
            reverse("admin:quickscale_orgs_organization_changelist")
        )
        content = response.content.decode()

        assert response.status_code == 200
        assert "VIEW-AS DEBUG MODE" not in content
        assert "Exit VIEW-AS" not in content

    @pytest.mark.django_db
    def test_admin_changelist_omits_view_as_controls_for_non_superuser_staff(
        self, client, settings
    ) -> None:
        """A staff viewer with a stale debug key sees no operator controls."""
        from django.contrib.auth.models import Permission
        from django.urls import reverse

        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_user(
            username="staff-view-debug",
            email="staff-view-debug@example.com",
            password="secret123",
            is_staff=True,
        )
        user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label=Organization._meta.app_label,
                codename="view_organization",
            )
        )
        organization = Organization.objects.create(
            name="StaffBannerOrg", slug="staff-banner-org"
        )
        client.force_login(user)
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = client.get(reverse("admin:quickscale_orgs_organization_changelist"))
        content = response.content.decode()

        assert response.status_code == 200
        assert "VIEW-AS DEBUG MODE" not in content
        assert "Exit VIEW-AS" not in content

    @pytest.mark.django_db
    def test_admin_view_as_blocks_non_superuser(self, client, settings) -> None:
        """Non-superusers get an error and are redirected back to the change list."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_user(
            username="regular-admin-as",
            email="regular-admin-as@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="RegularBlock", slug="regular-block"
        )
        client.force_login(user)

        response = client.post(
            f"/admin/quickscale_orgs/organization/{organization.slug}/debug/view-as/",
        )

        assert response.status_code == 302
        assert DEBUG_AS_ORG_SESSION_KEY not in client.session

    @pytest.mark.django_db
    def test_admin_exit_debug_blocks_non_superuser(self, client, settings) -> None:
        """Non-superusers get an error on exit too."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_user(
            username="regular-admin-exit",
            email="regular-admin-exit@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(
            name="RegularExitBlock", slug="regular-exit-block"
        )
        client.force_login(user)
        # Set a stale debug session
        session = client.session
        session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        response = client.post("/admin/quickscale_orgs/organization/debug/exit/")

        assert response.status_code == 302
        # Session should still be set (exit is blocked for non-superuser)
        assert DEBUG_AS_ORG_SESSION_KEY in client.session

    @pytest.mark.django_db
    def test_admin_view_as_end_to_end_flow(self, client, settings) -> None:
        """Full end-to-end flow: activate VIEW-AS from admin → dashboard banner → exit."""
        settings.QS_ORGS_MODE = "saas"
        user = get_user_model().objects.create_superuser(
            username="super-e2e",
            email="super-e2e@example.com",
            password="secret123",
        )
        organization = Organization.objects.create(name="E2E Org", slug="e2e-org")
        client.force_login(user)

        # Step 1: Activate VIEW-AS via admin (GET-based button link).
        response = client.get(
            f"/admin/quickscale_orgs/organization/{organization.slug}/debug/view-as/",
        )
        assert response.status_code == 302
        assert response.headers["Location"] == f"/orgs/{organization.slug}/"
        assert client.session[DEBUG_AS_ORG_SESSION_KEY] == str(organization.pk)

        # Step 2: Follow the redirect to the org dashboard and check the banner.
        response = client.get(f"/orgs/{organization.slug}/")
        assert response.status_code == 200
        content = response.content.decode()
        assert "VIEW-AS DEBUG MODE" in content
        assert "E2E Org" in content
        assert "Exit debug mode" in content

        # Step 3: Exit VIEW-AS from the banner's slugless action.
        response = client.post("/orgs/debug/exit/")
        assert response.status_code == 302
        assert DEBUG_AS_ORG_SESSION_KEY not in client.session

        # Step 4: Verify banner is gone.
        response = client.get(f"/orgs/{organization.slug}/")
        assert response.status_code == 200
        content = response.content.decode()
        assert "VIEW-AS DEBUG MODE" not in content


# ---------------------------------------------------------------------------
# VIEW-AS — management pages resolve the organization from the URL
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_view_as_management_page_acts_on_the_url_organization(client, settings) -> None:
    """A superuser editing /orgs/<B>/settings/ under VIEW-AS changes B, not A."""
    settings.QS_ORGS_MODE = "saas"
    superuser = get_user_model().objects.create_superuser(
        username="super-scope",
        email="super-scope@example.com",
        password="secret123",
    )
    impersonated = Organization.objects.create(name="Impersonated", slug="impersonated")
    routed = Organization.objects.create(name="Routed", slug="routed")
    client.force_login(superuser)
    session = client.session
    session[DEBUG_AS_ORG_SESSION_KEY] = str(impersonated.pk)
    session.save()

    response = client.get(f"/orgs/{routed.slug}/settings/")

    assert response.status_code == 200
    assert response.context["organization"] == routed

    response = client.post(
        f"/orgs/{routed.slug}/settings/",
        {"name": "Routed Renamed", "slug": routed.slug},
    )

    assert response.status_code == 302
    routed.refresh_from_db()
    impersonated.refresh_from_db()
    assert routed.name == "Routed Renamed"
    assert impersonated.name == "Impersonated"
