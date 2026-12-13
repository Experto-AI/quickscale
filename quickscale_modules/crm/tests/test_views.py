"""Unit tests for CRM module API views"""

import json
import re
from pathlib import Path

import pytest
from django.conf import settings
from django.test import override_settings
from django.urls import reverse
from django.shortcuts import resolve_url
from rest_framework import status

from quickscale_core.runtime.settings import compose_rest_framework
from quickscale_modules_crm.models import Deal, Stage
from quickscale_modules_orgs._constants import ACTIVE_ORG_SESSION_KEY
from quickscale_modules_orgs.current_org import org_scope


DASHBOARD_TEST_MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
]

DASHBOARD_SAAS_TEST_MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "quickscale_modules_orgs.middleware.TenantMiddleware",
]

DASHBOARD_TEST_TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [Path(__file__).resolve().parents[3] / "tests_shared" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]


def _activate_org_in_session(client, organization):
    """Set the active org in the client session for TenantMiddleware."""
    session = client.session
    session[ACTIVE_ORG_SESSION_KEY] = str(organization.id)
    session.save()


def _generated_rest_framework() -> dict[str, object]:
    """Return the ``REST_FRAMEWORK`` a generated project composes here."""
    return compose_rest_framework(
        settings.REST_FRAMEWORK,
        use_x_forwarded_for=False,
        trusted_proxy_count=0,
    )


def _perform_api_request(client, method, url, data=None):
    """Dispatch a CRM API request for the given method."""
    if method == "get":
        return client.get(url)
    return getattr(client, method)(url, data or {}, format="json")


def _assert_org_role_route(
    api_client,
    orgless_authenticated_client,
    authenticated_client,
    method,
    url,
    expected_status,
    data=None,
):
    """Assert a route refuses anonymous (401) and orgless (403) callers and admits a role holder."""
    anonymous_response = _perform_api_request(api_client, method, url, data)
    assert anonymous_response.status_code == status.HTTP_401_UNAUTHORIZED

    orgless_response = _perform_api_request(
        orgless_authenticated_client, method, url, data
    )
    assert orgless_response.status_code == status.HTTP_403_FORBIDDEN

    member_response = _perform_api_request(authenticated_client, method, url, data)
    assert member_response.status_code == expected_status


def _assert_api_hidden_for_all_callers(
    api_client,
    orgless_authenticated_client,
    authenticated_client,
    method,
    url,
    data=None,
):
    """Assert the CRM API route stays hidden when the module API toggle is off."""
    for client in (
        api_client,
        orgless_authenticated_client,
        authenticated_client,
    ):
        response = _perform_api_request(client, method, url, data)
        assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
class TestCRMDashboardView:
    """Tests for the CRM HTML dashboard access contract."""

    @override_settings(
        MIDDLEWARE=DASHBOARD_TEST_MIDDLEWARE,
        TEMPLATES=DASHBOARD_TEST_TEMPLATES,
    )
    def test_dashboard_redirects_anonymous_users_to_login(self, client):
        """Anonymous users should enter the configured auth flow before dashboard access."""
        dashboard_url = reverse("quickscale_crm:dashboard")

        response = client.get(dashboard_url)

        assert response.status_code == status.HTTP_302_FOUND
        assert response["Location"] == (
            f"{resolve_url(settings.LOGIN_URL)}?next={dashboard_url}"
        )

    @override_settings(
        MIDDLEWARE=DASHBOARD_TEST_MIDDLEWARE,
        TEMPLATES=DASHBOARD_TEST_TEMPLATES,
    )
    def test_dashboard_returns_403_for_authenticated_user_without_org_context(
        self, client, user
    ):
        """An authenticated user with no organization context is refused."""
        client.force_login(user)

        response = client.get(reverse("quickscale_crm:dashboard"))

        assert response.status_code == status.HTTP_403_FORBIDDEN

    @override_settings(
        MIDDLEWARE=DASHBOARD_SAAS_TEST_MIDDLEWARE,
        TEMPLATES=DASHBOARD_TEST_TEMPLATES,
    )
    def test_dashboard_returns_200_for_org_viewer(self, client, user, contact, deal):
        """A viewer-role org member can render the dashboard."""
        from quickscale_modules_orgs.models import (
            OrgRole,
            Organization,
            OrganizationMembership,
        )

        personal_org = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=user
        )
        OrganizationMembership.objects.filter(
            user=user, organization=personal_org
        ).update(role=OrgRole.VIEWER)
        client.force_login(user)
        _activate_org_in_session(client, personal_org)

        response = client.get(reverse("quickscale_crm:dashboard"))

        assert response.status_code == status.HTTP_200_OK
        content = response.content.decode("utf-8")
        assert "{{" not in content
        assert 'class="qs-card"' in content
        assert 'class="qs-empty"' in content
        assert "list-disc" in content
        assert "quickscale_crm/css/crm.css" not in content
        for heading in (
            "Deals by Stage",
            "Recent Contacts",
            "Recent Deals",
            "API Endpoints",
        ):
            assert re.search(rf"<h2>\s*{re.escape(heading)}\s*</h2>", content), heading


@pytest.mark.django_db
class TestCRMAPIPermissions:
    """Organization-role permission matrix tests for the CRM API."""

    def test_api_root_denies_anonymous_and_orgless_callers(
        self,
        api_client,
        orgless_authenticated_client,
        authenticated_client,
    ):
        """The CRM API root refuses anonymous and orgless callers."""
        url = reverse("quickscale_crm:api_root")

        _assert_org_role_route(
            api_client,
            orgless_authenticated_client,
            authenticated_client,
            "get",
            url,
            status.HTTP_200_OK,
        )

    def test_viewer_reads_but_cannot_write(
        self,
        viewer_client,
        member_client,
    ):
        """A viewer reads the API while a member writes; the viewer's write is refused."""
        url = reverse("quickscale_crm:tag_list")

        viewer_read = viewer_client.get(url)
        assert viewer_read.status_code == status.HTTP_200_OK

        viewer_write = viewer_client.post(url, {"name": "Viewer Tag"}, format="json")
        assert viewer_write.status_code == status.HTTP_403_FORBIDDEN

        member_write = member_client.post(url, {"name": "Member Tag"}, format="json")
        assert member_write.status_code == status.HTTP_201_CREATED

    def test_viewer_is_refused_deal_writes(self, viewer_client):
        """A viewer is refused a deal write before any object lookup."""
        response = viewer_client.post(
            reverse("quickscale_crm:deal_bulk_update_stage"),
            {"deal_ids": [1], "stage_id": 1},
            format="json",
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_viewer_head_on_contact_notes_does_not_create(self, viewer_client):
        """A viewer HEAD on nested contact notes lists, never creates (rule 19)."""
        from quickscale_modules_crm.models import Company, Contact, ContactNote
        from quickscale_modules_orgs.current_org import org_scope

        organization = viewer_client._personal_org
        with org_scope(organization):
            company = Company.objects.create(
                name="Viewer Head Co", organization=organization
            )
            contact = Contact.objects.create(
                first_name="View",
                last_name="Only",
                email="viewer-head@example.com",
                company=company,
                organization=organization,
            )
            before = ContactNote.objects.count()

        response = viewer_client.head(
            reverse("quickscale_crm:contact_notes", args=[contact.id]),
            data={"text": "head note"},
            content_type="application/json",
        )

        assert response.status_code == status.HTTP_200_OK
        with org_scope(organization):
            assert ContactNote.objects.count() == before

    def test_viewer_head_on_deal_notes_does_not_create(self, viewer_client):
        """A viewer HEAD on nested deal notes lists, never creates (rule 19)."""
        from decimal import Decimal

        from quickscale_modules_crm.models import (
            Company,
            Contact,
            Deal,
            DealNote,
            Stage,
        )
        from quickscale_modules_orgs.current_org import org_scope

        organization = viewer_client._personal_org
        with org_scope(organization):
            company = Company.objects.create(
                name="Viewer Head Deals", organization=organization
            )
            contact = Contact.objects.create(
                first_name="Deal",
                last_name="Viewer",
                email="viewer-head-deal@example.com",
                company=company,
                organization=organization,
            )
            stage = Stage.objects.create(
                name="Viewer Head Stage", order=1, organization=organization
            )
            deal = Deal.objects.create(
                title="Viewer Head Deal",
                contact=contact,
                amount=Decimal("1.00"),
                stage=stage,
                organization=organization,
            )
            before = DealNote.objects.count()

        response = viewer_client.head(
            reverse("quickscale_crm:deal_notes", args=[deal.id]),
            data={"text": "head note"},
            content_type="application/json",
        )

        assert response.status_code == status.HTTP_200_OK
        with org_scope(organization):
            assert DealNote.objects.count() == before

    @override_settings(QS_CRM_API_ENABLED=False, REST_FRAMEWORK={})
    def test_api_root_returns_404_when_api_disabled(
        self,
        api_client,
        orgless_authenticated_client,
        authenticated_client,
    ):
        """The CRM API root should stay hidden when the API toggle is off."""
        url = reverse("quickscale_crm:api_root")

        _assert_api_hidden_for_all_callers(
            api_client,
            orgless_authenticated_client,
            authenticated_client,
            "get",
            url,
        )

    @pytest.mark.parametrize(
        "route_name",
        [
            "tag_list",
            "company_list",
            "contact_list",
            "stage_list",
            "deal_list",
            "contact_note_list",
            "deal_note_list",
        ],
    )
    def test_primary_resource_routes_deny_anonymous_and_orgless_callers(
        self,
        api_client,
        orgless_authenticated_client,
        authenticated_client,
        route_name,
    ):
        """Primary CRM resource routes refuse anonymous and orgless callers."""
        url = reverse(f"quickscale_crm:{route_name}")

        _assert_org_role_route(
            api_client,
            orgless_authenticated_client,
            authenticated_client,
            "get",
            url,
            status.HTTP_200_OK,
        )

    @pytest.mark.parametrize(
        ("route_name", "method", "payload", "expected_status"),
        [
            pytest.param(
                "contact_notes",
                "get",
                None,
                status.HTTP_200_OK,
                id="contact_notes-list",
            ),
            pytest.param(
                "contact_notes",
                "post",
                {"text": "Staff contact note"},
                status.HTTP_201_CREATED,
                id="contact_notes-create",
            ),
            pytest.param(
                "deal_notes",
                "get",
                None,
                status.HTTP_200_OK,
                id="deal_notes-list",
            ),
            pytest.param(
                "deal_notes",
                "post",
                {"text": "Staff deal note"},
                status.HTTP_201_CREATED,
                id="deal_notes-create",
            ),
        ],
    )
    def test_nested_note_actions_deny_anonymous_and_orgless_callers(
        self,
        api_client,
        orgless_authenticated_client,
        authenticated_client,
        contact,
        deal,
        route_name,
        method,
        payload,
        expected_status,
    ):
        """Nested CRM note actions refuse anonymous and orgless callers."""
        object_id = contact.id if route_name == "contact_notes" else deal.id
        url = reverse(f"quickscale_crm:{route_name}", args=[object_id])

        _assert_org_role_route(
            api_client,
            orgless_authenticated_client,
            authenticated_client,
            method,
            url,
            expected_status,
            payload,
        )

    @pytest.mark.parametrize(
        ("route_name", "payload_factory"),
        [
            pytest.param(
                "deal_bulk_update_stage",
                lambda deal, closed_won_stage: {
                    "deal_ids": [deal.id],
                    "stage_id": closed_won_stage.id,
                },
                id="bulk-update-stage",
            ),
            pytest.param(
                "deal_mark_won",
                lambda deal, closed_won_stage: {"deal_ids": [deal.id]},
                id="mark-won",
            ),
            pytest.param(
                "deal_mark_lost",
                lambda deal, closed_won_stage: {"deal_ids": [deal.id]},
                id="mark-lost",
            ),
        ],
    )
    def test_deal_bulk_actions_deny_anonymous_and_orgless_callers(
        self,
        api_client,
        orgless_authenticated_client,
        authenticated_client,
        deal,
        closed_won_stage,
        route_name,
        payload_factory,
    ):
        """Deal bulk actions refuse anonymous and orgless callers."""
        url = reverse(f"quickscale_crm:{route_name}")
        payload = payload_factory(deal, closed_won_stage)

        _assert_org_role_route(
            api_client,
            orgless_authenticated_client,
            authenticated_client,
            "post",
            url,
            status.HTTP_200_OK,
            payload,
        )

    @override_settings(QS_CRM_API_ENABLED=False, REST_FRAMEWORK={})
    @pytest.mark.parametrize(
        "route_name",
        [
            "tag_list",
            "company_list",
            "contact_list",
            "stage_list",
            "deal_list",
            "contact_note_list",
            "deal_note_list",
        ],
    )
    def test_primary_resource_routes_return_404_when_api_disabled(
        self,
        api_client,
        orgless_authenticated_client,
        authenticated_client,
        route_name,
    ):
        """Primary CRM resource routes should stay hidden when the API toggle is off."""
        url = reverse(f"quickscale_crm:{route_name}")

        _assert_api_hidden_for_all_callers(
            api_client,
            orgless_authenticated_client,
            authenticated_client,
            "get",
            url,
        )

    @override_settings(QS_CRM_API_ENABLED=False, REST_FRAMEWORK={})
    @pytest.mark.parametrize(
        ("route_name", "method", "payload"),
        [
            pytest.param("contact_notes", "get", None, id="contact_notes-list"),
            pytest.param(
                "contact_notes",
                "post",
                {"text": "Hidden contact note"},
                id="contact_notes-create",
            ),
            pytest.param("deal_notes", "get", None, id="deal_notes-list"),
            pytest.param(
                "deal_notes",
                "post",
                {"text": "Hidden deal note"},
                id="deal_notes-create",
            ),
        ],
    )
    def test_nested_note_actions_return_404_when_api_disabled(
        self,
        api_client,
        orgless_authenticated_client,
        authenticated_client,
        contact,
        deal,
        route_name,
        method,
        payload,
    ):
        """Nested note actions should stay hidden when the API toggle is off."""
        object_id = contact.id if route_name == "contact_notes" else deal.id
        url = reverse(f"quickscale_crm:{route_name}", args=[object_id])

        _assert_api_hidden_for_all_callers(
            api_client,
            orgless_authenticated_client,
            authenticated_client,
            method,
            url,
            payload,
        )

    @override_settings(QS_CRM_API_ENABLED=False, REST_FRAMEWORK={})
    @pytest.mark.parametrize(
        ("route_name", "payload_factory"),
        [
            pytest.param(
                "deal_bulk_update_stage",
                lambda deal, closed_won_stage: {
                    "deal_ids": [deal.id],
                    "stage_id": closed_won_stage.id,
                },
                id="bulk-update-stage",
            ),
            pytest.param(
                "deal_mark_won",
                lambda deal, closed_won_stage: {"deal_ids": [deal.id]},
                id="mark-won",
            ),
            pytest.param(
                "deal_mark_lost",
                lambda deal, closed_won_stage: {"deal_ids": [deal.id]},
                id="mark-lost",
            ),
        ],
    )
    def test_deal_bulk_actions_return_404_when_api_disabled(
        self,
        api_client,
        orgless_authenticated_client,
        authenticated_client,
        deal,
        closed_won_stage,
        route_name,
        payload_factory,
    ):
        """Deal bulk actions should stay hidden when the API toggle is off."""
        url = reverse(f"quickscale_crm:{route_name}")
        payload = payload_factory(deal, closed_won_stage)

        _assert_api_hidden_for_all_callers(
            api_client,
            orgless_authenticated_client,
            authenticated_client,
            "post",
            url,
            payload,
        )

    @override_settings(QS_CRM_API_ENABLED=False)
    @override_settings(
        MIDDLEWARE=DASHBOARD_SAAS_TEST_MIDDLEWARE,
        TEMPLATES=DASHBOARD_TEST_TEMPLATES,
    )
    def test_dashboard_stays_available_to_org_members_when_api_is_disabled(
        self, client, user, contact, deal
    ):
        """Disabling the API should not disable the separate org-role HTML dashboard."""
        from quickscale_modules_orgs.models import Organization

        client.force_login(user)
        personal_org = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=user
        )
        _activate_org_in_session(client, personal_org)

        response = client.get(reverse("quickscale_crm:dashboard"))

        assert response.status_code == status.HTTP_200_OK


@pytest.mark.django_db
class TestTagViewSet:
    """Tests for TagViewSet"""

    def test_list_tags(self, authenticated_client, tag):
        """Test listing tags"""
        response = authenticated_client.get(reverse("quickscale_crm:tag_list"))
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) >= 1

    def test_create_tag(self, authenticated_client):
        """Test creating a tag"""
        response = authenticated_client.post(
            reverse("quickscale_crm:tag_list"), {"name": "New Tag"}
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["name"] == "New Tag"

    def test_create_duplicate_tag_returns_4xx(self, authenticated_client, tag):
        """Creating a duplicate tag name returns a controlled 4xx, not a 500."""
        response = authenticated_client.post(
            reverse("quickscale_crm:tag_list"), {"name": "VIP"}
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "name" in response.data

    def test_update_tag_rename_to_duplicate_returns_4xx(
        self, authenticated_client, tag, staff_personal_org
    ):
        """Renaming a tag to an existing duplicate name returns a controlled 4xx."""
        from quickscale_modules_crm.models import Tag

        Tag.objects.create(name="Hot Lead", organization=staff_personal_org)
        response = authenticated_client.patch(
            reverse("quickscale_crm:tag_detail", args=[tag.id]),
            {"name": "Hot Lead"},
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "name" in response.data

    def test_update_tag_same_name_is_valid(self, authenticated_client, tag):
        """Updating a tag without changing its name succeeds (self-exclusion)."""
        response = authenticated_client.patch(
            reverse("quickscale_crm:tag_detail", args=[tag.id]),
            {"name": "VIP"},
        )
        assert response.status_code == status.HTTP_200_OK

    def test_delete_tag(self, authenticated_client, tag):
        """Test deleting a tag"""
        response = authenticated_client.delete(
            reverse("quickscale_crm:tag_detail", args=[tag.id])
        )
        assert response.status_code == status.HTTP_204_NO_CONTENT


@pytest.mark.django_db
class TestCompanyViewSet:
    """Tests for CompanyViewSet"""

    def test_list_companies(self, authenticated_client, company):
        """Test listing companies"""
        response = authenticated_client.get(reverse("quickscale_crm:company_list"))
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) >= 1

    def test_create_company(self, authenticated_client):
        """Test creating a company"""
        data = {
            "name": "New Corp",
            "industry": "Finance",
            "website": "https://newcorp.com",
        }
        response = authenticated_client.post(
            reverse("quickscale_crm:company_list"), data
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["name"] == "New Corp"

    def test_search_companies(self, authenticated_client, company):
        """Test searching companies by name"""
        response = authenticated_client.get(
            f"{reverse('quickscale_crm:company_list')}?search=Acme"
        )
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) >= 1


@pytest.mark.django_db
class TestContactViewSet:
    """Tests for ContactViewSet"""

    def test_list_contacts(self, authenticated_client, contact):
        """Test listing contacts"""
        response = authenticated_client.get(reverse("quickscale_crm:contact_list"))
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) >= 1

    def test_create_contact(self, authenticated_client, company):
        """Test creating a contact"""
        data = {
            "first_name": "Jane",
            "last_name": "Smith",
            "email": "jane@example.com",
            "company_id": company.id,
        }
        response = authenticated_client.post(
            reverse("quickscale_crm:contact_list"), data
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["first_name"] == "Jane"

    def test_retrieve_contact(self, authenticated_client, contact):
        """Test retrieving a contact"""
        response = authenticated_client.get(
            reverse("quickscale_crm:contact_detail", args=[contact.id])
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["first_name"] == "John"

    def test_filter_contacts_by_status(self, authenticated_client, contact):
        """Test filtering contacts by status"""
        response = authenticated_client.get(
            f"{reverse('quickscale_crm:contact_list')}?status=new"
        )
        assert response.status_code == status.HTTP_200_OK

    def test_contact_notes_endpoint(self, authenticated_client, contact):
        """Test listing contact notes"""
        response = authenticated_client.get(
            reverse("quickscale_crm:contact_notes", args=[contact.id])
        )
        assert response.status_code == status.HTTP_200_OK

    def test_create_contact_note_via_nested(self, authenticated_client, contact):
        """Test creating a contact note via nested endpoint"""
        response = authenticated_client.post(
            reverse("quickscale_crm:contact_notes", args=[contact.id]),
            {"text": "New note"},
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["text"] == "New note"

    @override_settings(REST_FRAMEWORK={})
    def test_contact_list_requires_authentication_without_host_defaults(
        self, api_client
    ):
        """Explicit module auth should not depend on host DRF defaults."""
        response = api_client.get(reverse("quickscale_crm:contact_list"))

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @override_settings(REST_FRAMEWORK={})
    def test_contact_list_returns_403_for_orgless_user_without_host_defaults(
        self, orgless_authenticated_client, contact
    ):
        """Explicit CRM auth should still reject an authenticated caller with no org context without global DRF settings."""
        response = orgless_authenticated_client.get(
            reverse("quickscale_crm:contact_list")
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN

    @override_settings(REST_FRAMEWORK={})
    def test_contact_list_allows_org_member_without_host_defaults(
        self, authenticated_client, contact
    ):
        """CRM access should remain available to an org member without global DRF settings."""
        response = authenticated_client.get(reverse("quickscale_crm:contact_list"))

        assert response.status_code == status.HTTP_200_OK

    @override_settings(QS_CRM_API_ENABLED=False, REST_FRAMEWORK={})
    def test_contact_list_returns_404_when_api_disabled(
        self, authenticated_client, contact
    ):
        """Disabling the CRM API should hide the router endpoints."""
        response = authenticated_client.get(reverse("quickscale_crm:contact_list"))

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_create_contact_note_updates_last_contacted_at(
        self, authenticated_client, contact
    ):
        """Logging a contact note should refresh the contact's last-contacted timestamp."""
        assert contact.last_contacted_at is None

        response = authenticated_client.post(
            reverse("quickscale_crm:contact_notes", args=[contact.id]),
            {"text": "Followed up about the proposal"},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED

        with org_scope(contact.organization):
            contact.refresh_from_db()
            assert contact.last_contacted_at is not None


@pytest.mark.django_db
class TestStageViewSet:
    """Tests for StageViewSet"""

    def test_list_stages(self, authenticated_client, stage):
        """Test listing stages"""
        response = authenticated_client.get(reverse("quickscale_crm:stage_list"))
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) >= 1

    def test_create_stage(self, authenticated_client):
        """Test creating a stage"""
        data = {"name": "Proposal", "order": 2}
        response = authenticated_client.post(reverse("quickscale_crm:stage_list"), data)
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["name"] == "Proposal"

    def test_delete_stage_with_deals_answers_409(
        self, authenticated_client, stage, deal
    ):
        """A protected stage delete is a declared conflict, not a 500."""
        with override_settings(REST_FRAMEWORK=_generated_rest_framework()):
            response = authenticated_client.delete(
                reverse("quickscale_crm:stage_detail", args=[stage.id])
            )

        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.data["error"] == {
            "code": "crm_conflict",
            "message": "The record is still referenced and cannot be deleted.",
        }
        with org_scope(stage.organization):
            assert Stage.all_objects.filter(pk=stage.pk).exists()


@pytest.mark.django_db
class TestDealViewSet:
    """Tests for DealViewSet"""

    def test_list_deals(self, authenticated_client, deal):
        """Test listing deals"""
        response = authenticated_client.get(reverse("quickscale_crm:deal_list"))
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) >= 1

    def test_create_deal(self, authenticated_client, contact, stage):
        """Test creating a deal"""
        data = {
            "title": "New Deal",
            "contact_id": contact.id,
            "stage_id": stage.id,
            "amount": "25000.00",
            "probability": 50,
        }
        response = authenticated_client.post(reverse("quickscale_crm:deal_list"), data)
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["title"] == "New Deal"

    def test_create_deal_rejects_foreign_org_owner(
        self, authenticated_client, contact, stage, user
    ):
        """A deal owner outside the active organization is a 400, never saved."""
        data = {
            "title": "Foreign Owner Deal",
            "contact_id": contact.id,
            "stage_id": stage.id,
            "amount": "25000.00",
            "owner": user.id,
        }
        response = authenticated_client.post(
            reverse("quickscale_crm:deal_list"), data, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "owner" in response.data

    def test_retrieve_deal(self, authenticated_client, deal):
        """Test retrieving a deal"""
        response = authenticated_client.get(
            reverse("quickscale_crm:deal_detail", args=[deal.id])
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["title"] == "Enterprise Deal"

    def test_filter_deals_by_stage(self, authenticated_client, deal, stage):
        """Test filtering deals by stage"""
        response = authenticated_client.get(
            f"{reverse('quickscale_crm:deal_list')}?stage={stage.id}"
        )
        assert response.status_code == status.HTTP_200_OK

    def test_deal_notes_endpoint(self, authenticated_client, deal):
        """Test listing deal notes"""
        response = authenticated_client.get(
            reverse("quickscale_crm:deal_notes", args=[deal.id])
        )
        assert response.status_code == status.HTTP_200_OK

    def test_create_deal_note_via_nested(self, authenticated_client, deal):
        """Test creating a deal note via nested endpoint"""
        response = authenticated_client.post(
            reverse("quickscale_crm:deal_notes", args=[deal.id]),
            {"text": "New deal note"},
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["text"] == "New deal note"

    def test_bulk_update_stage(self, authenticated_client, deal, closed_won_stage):
        """Test bulk updating deal stages"""
        data = {
            "deal_ids": [deal.id],
            "stage_id": closed_won_stage.id,
        }
        response = authenticated_client.post(
            reverse("quickscale_crm:deal_bulk_update_stage"), data
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["updated"] == 1

        # Verify stage was updated
        with org_scope(deal.organization):
            deal.refresh_from_db()
            assert deal.stage == closed_won_stage

    def test_mark_won_prefers_terminal_semantic_over_exact_name(
        self, authenticated_client, contact, user, staff_personal_org
    ):
        """Mark-won should target the semantic stage even when names drift."""
        Stage.objects.all().delete()
        exact_name_stage = Stage.objects.create(
            name="Closed-Won", order=3, organization=staff_personal_org
        )
        semantic_stage = Stage.objects.create(
            name="Deal Signed",
            order=9,
            terminal_semantic=Stage.TerminalSemantic.WON,
            organization=staff_personal_org,
        )
        deal = Deal.objects.create(
            title="Enterprise Deal",
            contact=contact,
            amount="50000.00",
            stage=exact_name_stage,
            probability=75,
            owner=user,
            organization=staff_personal_org,
        )

        data = {"deal_ids": [deal.id]}
        response = authenticated_client.post(
            reverse("quickscale_crm:deal_mark_won"), data, format="json"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["updated"] == 1

        # Verify deal was marked won
        with org_scope(staff_personal_org):
            deal.refresh_from_db()
            assert deal.stage == semantic_stage
            assert deal.probability == 100

    def test_mark_lost_prefers_terminal_semantic_over_exact_name(
        self, authenticated_client, contact, user, staff_personal_org
    ):
        """Mark-lost should target the semantic stage even when names drift."""
        Stage.objects.all().delete()
        Stage.objects.create(
            name="Closed-Lost", order=4, organization=staff_personal_org
        )
        semantic_stage = Stage.objects.create(
            name="No Decision",
            order=10,
            terminal_semantic=Stage.TerminalSemantic.LOST,
            organization=staff_personal_org,
        )
        open_stage = Stage.objects.create(
            name="Prospecting", order=1, organization=staff_personal_org
        )
        deal = Deal.objects.create(
            title="Enterprise Deal",
            contact=contact,
            amount="50000.00",
            stage=open_stage,
            probability=75,
            owner=user,
            organization=staff_personal_org,
        )

        data = {"deal_ids": [deal.id]}
        response = authenticated_client.post(
            reverse("quickscale_crm:deal_mark_lost"), data, format="json"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["updated"] == 1

        # Verify deal was marked lost
        with org_scope(staff_personal_org):
            deal.refresh_from_db()
            assert deal.stage == semantic_stage
            assert deal.probability == 0

    def test_mark_won_self_heals_missing_terminal_semantic_with_canonical_stage(
        self, authenticated_client, contact, user, staff_personal_org
    ):
        """Missing semantic rows should self-heal by finding the canonical won stage name."""
        Stage.objects.all().delete()
        # Create a canonical "Closed-Won" stage without terminal_semantic.
        canonical_stage = Stage.objects.create(
            name="Closed-Won", order=3, organization=staff_personal_org
        )
        open_stage = Stage.objects.create(
            name="Prospecting", order=1, organization=staff_personal_org
        )
        deal = Deal.objects.create(
            title="Enterprise Deal",
            contact=contact,
            amount="50000.00",
            stage=open_stage,
            probability=75,
            owner=user,
            organization=staff_personal_org,
        )

        response = authenticated_client.post(
            reverse("quickscale_crm:deal_mark_won"),
            {"deal_ids": [deal.id]},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        with org_scope(staff_personal_org):
            deal.refresh_from_db()
            # Phase 2: mark_won finds the canonical "Closed-Won" stage by name.
            assert deal.stage == canonical_stage
            assert deal.probability == 100

    def test_mark_lost_self_heals_missing_terminal_semantic_with_canonical_stage(
        self, authenticated_client, contact, user, staff_personal_org
    ):
        """Missing semantic rows should self-heal by finding the canonical lost stage name."""
        Stage.objects.all().delete()
        # Create a canonical "Closed-Lost" stage without terminal_semantic.
        canonical_stage = Stage.objects.create(
            name="Closed-Lost", order=4, organization=staff_personal_org
        )
        open_stage = Stage.objects.create(
            name="Prospecting", order=1, organization=staff_personal_org
        )
        deal = Deal.objects.create(
            title="Enterprise Deal",
            contact=contact,
            amount="50000.00",
            stage=open_stage,
            probability=75,
            owner=user,
            organization=staff_personal_org,
        )

        response = authenticated_client.post(
            reverse("quickscale_crm:deal_mark_lost"),
            {"deal_ids": [deal.id]},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        with org_scope(staff_personal_org):
            deal.refresh_from_db()
            # Phase 2: mark_lost finds the canonical "Closed-Lost" stage by name.
            assert deal.stage == canonical_stage
            assert deal.probability == 0


@pytest.mark.django_db
class TestNestedNoteObjectValidation:
    """A non-object body on a nested note route is a validation error, never a 500."""

    @pytest.mark.parametrize(
        "route_name",
        [
            pytest.param("contact_notes", id="contact"),
            pytest.param("deal_notes", id="deal"),
        ],
    )
    @pytest.mark.parametrize(
        "payload",
        [
            pytest.param([], id="array"),
            pytest.param("plain text", id="string"),
            pytest.param(123, id="number"),
            pytest.param(True, id="boolean"),
            pytest.param(None, id="null"),
        ],
    )
    def test_non_object_body_is_a_validation_error_and_writes_nothing(
        self, authenticated_client, contact, deal, route_name, payload
    ):
        """Both nested actions refuse a non-object body through the normal 400 response."""
        from quickscale_modules_crm.models import ContactNote, DealNote

        parent = contact if route_name == "contact_notes" else deal
        note_model = ContactNote if route_name == "contact_notes" else DealNote
        with org_scope(parent.organization):
            before = note_model.all_objects.count()

        response = authenticated_client.post(
            reverse(f"quickscale_crm:{route_name}", args=[parent.id]),
            data=json.dumps(payload),
            content_type="application/json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["non_field_errors"] == ["JSON object payload expected"]
        with org_scope(parent.organization):
            assert note_model.all_objects.count() == before

    @pytest.mark.parametrize(
        "route_name",
        [
            pytest.param("contact_notes", id="contact"),
            pytest.param("deal_notes", id="deal"),
        ],
    )
    def test_non_object_body_uses_generated_validation_envelope(
        self, authenticated_client, contact, deal, route_name
    ):
        """Under generated-project settings the refusal keeps the shared error envelope."""
        from quickscale_modules_crm.models import ContactNote, DealNote

        parent = contact if route_name == "contact_notes" else deal
        note_model = ContactNote if route_name == "contact_notes" else DealNote
        with org_scope(parent.organization):
            before = note_model.all_objects.count()

        with override_settings(REST_FRAMEWORK=_generated_rest_framework()):
            response = authenticated_client.post(
                reverse(f"quickscale_crm:{route_name}", args=[parent.id]),
                data=json.dumps([]),
                content_type="application/json",
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["error"]["code"] == "validation_error"
        assert response.data["error"]["fields"] == {
            "non_field_errors": ["JSON object payload expected"]
        }
        with org_scope(parent.organization):
            assert note_model.all_objects.count() == before

    @pytest.mark.parametrize(
        "route_name",
        [
            pytest.param("contact_notes", id="contact"),
            pytest.param("deal_notes", id="deal"),
        ],
    )
    def test_url_parent_overrides_body_parent(
        self, authenticated_client, contact, deal, route_name
    ):
        """The URL parent stays authoritative over a parent key supplied in the body."""
        from quickscale_modules_crm.models import ContactNote, DealNote

        parent = contact if route_name == "contact_notes" else deal
        parent_key = "contact" if route_name == "contact_notes" else "deal"
        note_model = ContactNote if route_name == "contact_notes" else DealNote

        response = authenticated_client.post(
            reverse(f"quickscale_crm:{route_name}", args=[parent.id]),
            {"text": "URL parent wins", parent_key: 999999},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        with org_scope(parent.organization):
            created = note_model.all_objects.get(pk=response.data["id"])
        assert getattr(created, f"{parent_key}_id") == parent.id
        assert created.organization_id == parent.organization_id

    def test_non_object_body_for_a_foreign_parent_stays_404(
        self, authenticated_client, user
    ):
        """Tenant scoping still resolves the parent first: a foreign parent is 404, not 400."""
        from quickscale_modules_crm.models import Company, Contact
        from quickscale_modules_orgs.models import Organization

        foreign_org = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=user
        )
        with org_scope(foreign_org):
            company = Company.objects.create(
                name="Foreign Notes Co", organization=foreign_org
            )
            foreign_contact = Contact.objects.create(
                first_name="Foreign",
                last_name="NotesTarget",
                email="foreign-notes-target@example.com",
                company=company,
                organization=foreign_org,
            )

        response = authenticated_client.post(
            reverse("quickscale_crm:contact_notes", args=[foreign_contact.id]),
            data=json.dumps([]),
            content_type="application/json",
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
class TestCRMPageSizeSettings:
    """Tests for CRM module-owned page size settings."""

    @override_settings(QS_CRM_CONTACTS_PER_PAGE=1, REST_FRAMEWORK={})
    def test_contact_list_respects_contacts_per_page_setting(
        self, authenticated_client, company, staff_personal_org
    ):
        """Contact pagination should use the module setting instead of global DRF config."""
        from quickscale_modules_crm.models import Contact

        Contact.objects.create(
            first_name="Alice",
            last_name="Able",
            email="alice@example.com",
            company=company,
            organization=staff_personal_org,
        )
        Contact.objects.create(
            first_name="Bob",
            last_name="Baker",
            email="bob@example.com",
            company=company,
            organization=staff_personal_org,
        )

        response = authenticated_client.get(reverse("quickscale_crm:contact_list"))

        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) == 1

    @override_settings(QS_CRM_DEALS_PER_PAGE=1, REST_FRAMEWORK={})
    def test_deal_list_respects_deals_per_page_setting(
        self, authenticated_client, contact, stage, user, staff_personal_org
    ):
        """Deal pagination should use the module setting instead of global DRF config."""
        from quickscale_modules_crm.models import Deal

        Deal.objects.create(
            title="First Deal",
            contact=contact,
            amount="1000.00",
            stage=stage,
            owner=user,
            organization=staff_personal_org,
        )
        Deal.objects.create(
            title="Second Deal",
            contact=contact,
            amount="2000.00",
            stage=stage,
            owner=user,
            organization=staff_personal_org,
        )

        response = authenticated_client.get(reverse("quickscale_crm:deal_list"))

        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) == 1


class TestCRMPageSizeReadsDeclaredSetting:
    """The paginators read the declared settings directly (rule 3).

    A missing or malformed page size is refused by the generic startup check
    before a request runs, so the paginators carry no validation of their own.
    """

    @override_settings(QS_CRM_CONTACTS_PER_PAGE=33)
    def test_contact_page_size_reads_the_setting(self) -> None:
        from quickscale_modules_crm.views import ContactPagination

        assert ContactPagination().get_page_size(None) == 33

    @override_settings(QS_CRM_DEALS_PER_PAGE=44)
    def test_deal_page_size_reads_the_setting(self) -> None:
        from quickscale_modules_crm.views import DealPagination

        assert DealPagination().get_page_size(None) == 44

    @override_settings(QS_CRM_TAGS_PER_PAGE=11)
    def test_tag_page_size_reads_the_setting(self) -> None:
        from quickscale_modules_crm.views import TagPagination

        assert TagPagination().get_page_size(None) == 11

    @override_settings(QS_CRM_COMPANIES_PER_PAGE=12)
    def test_company_page_size_reads_the_setting(self) -> None:
        from quickscale_modules_crm.views import CompanyPagination

        assert CompanyPagination().get_page_size(None) == 12

    @override_settings(QS_CRM_STAGES_PER_PAGE=13)
    def test_stage_page_size_reads_the_setting(self) -> None:
        from quickscale_modules_crm.views import StagePagination

        assert StagePagination().get_page_size(None) == 13

    @override_settings(QS_CRM_CONTACT_NOTES_PER_PAGE=14)
    def test_contact_note_page_size_reads_the_setting(self) -> None:
        from quickscale_modules_crm.views import ContactNotePagination

        assert ContactNotePagination().get_page_size(None) == 14

    @override_settings(QS_CRM_DEAL_NOTES_PER_PAGE=15)
    def test_deal_note_page_size_reads_the_setting(self) -> None:
        from quickscale_modules_crm.views import DealNotePagination

        assert DealNotePagination().get_page_size(None) == 15


@pytest.mark.django_db
class TestCRMSecondaryListPagination:
    """Every CRM list pages through core's paginator (rule 9)."""

    @override_settings(QS_CRM_TAGS_PER_PAGE=1)
    def test_tag_list_respects_tags_per_page_setting(
        self, authenticated_client, staff_personal_org
    ):
        from quickscale_modules_crm.models import Tag

        with org_scope(staff_personal_org):
            Tag.objects.create(name="First", organization=staff_personal_org)
            Tag.objects.create(name="Second", organization=staff_personal_org)

        response = authenticated_client.get(reverse("quickscale_crm:tag_list"))

        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) == 1

    @override_settings(QS_CRM_CONTACT_NOTES_PER_PAGE=1)
    def test_contact_notes_action_respects_contact_notes_per_page_setting(
        self, authenticated_client, contact, staff_user, staff_personal_org
    ):
        from quickscale_modules_crm.models import ContactNote

        with org_scope(staff_personal_org):
            ContactNote.objects.create(
                contact=contact,
                created_by=staff_user,
                text="First note",
                organization=staff_personal_org,
            )
            ContactNote.objects.create(
                contact=contact,
                created_by=staff_user,
                text="Second note",
                organization=staff_personal_org,
            )

        response = authenticated_client.get(
            reverse("quickscale_crm:contact_notes", kwargs={"pk": contact.pk})
        )

        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) == 1


@pytest.mark.django_db
class TestCRMStableCollectionOrdering:
    """Tied sort values page once, in primary-key order."""

    @override_settings(QS_CRM_CONTACTS_PER_PAGE=2)
    def test_contact_default_ordering_pages_tied_names_once(
        self, authenticated_client, company, staff_personal_org
    ):
        """Contacts sharing both names page in pk order without repeats."""
        from quickscale_modules_crm.models import Contact

        with org_scope(staff_personal_org):
            created = [
                Contact.objects.create(
                    first_name="Same",
                    last_name="Tied",
                    email=f"tied-{index}@example.com",
                    company=company,
                    organization=staff_personal_org,
                )
                for index in range(5)
            ]
        expected = sorted(contact.pk for contact in created)

        seen: list[int] = []
        for page in (1, 2, 3):
            response = authenticated_client.get(
                reverse("quickscale_crm:contact_list"), {"page": page}
            )
            assert response.status_code == status.HTTP_200_OK
            seen.extend(row["id"] for row in response.data)

        assert seen == expected

    @override_settings(QS_CRM_COMPANIES_PER_PAGE=2)
    def test_client_ordering_pages_tied_timestamps_once(
        self, authenticated_client, staff_personal_org
    ):
        """A client-selected non-unique sort still ends on the primary key."""
        from django.utils import timezone

        from quickscale_modules_crm.models import Company

        tied_at = timezone.now()
        with org_scope(staff_personal_org):
            created = [
                Company.objects.create(
                    name=f"Tied Company {index}",
                    organization=staff_personal_org,
                )
                for index in range(5)
            ]
            Company.all_objects.filter(
                pk__in=[company.pk for company in created]
            ).update(created_at=tied_at)
        expected = sorted(company.pk for company in created)

        for ordering in ("created_at", "-created_at"):
            seen: list[int] = []
            for page in (1, 2, 3):
                response = authenticated_client.get(
                    reverse("quickscale_crm:company_list"),
                    {"ordering": ordering, "page": page},
                )
                assert response.status_code == status.HTTP_200_OK
                seen.extend(row["id"] for row in response.data)

            assert seen == expected, f"ordering={ordering}"


@pytest.mark.django_db
class TestFlatRouteCreateStamping:
    """Flat-route create stamps the active organization."""

    @override_settings(
        MIDDLEWARE=DASHBOARD_SAAS_TEST_MIDDLEWARE,
        TEMPLATES=DASHBOARD_TEST_TEMPLATES,
    )
    def test_org_member_create_tag_stamps_session_org(self, client, org_a, org_a_admin):
        """An org member POST to /crm/api/tags/ stamps the session org."""
        from quickscale_modules_crm.models import Tag

        client.force_login(org_a_admin)
        _activate_org_in_session(client, org_a)

        # Scope the pre-request count explicitly to org_a so that FORCE RLS
        # allows the TenantManager-scoped query.
        with org_scope(org_a):
            before = Tag.objects.count()
        response = client.post(
            "/crm/api/tags/",
            data={"name": "Flat-Route Tag"},
            content_type="application/json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        with org_scope(org_a):
            created = Tag.all_objects.get(pk=response.data["id"])
        assert created.organization_id == org_a.id
        with org_scope(org_a):
            assert Tag.all_objects.count() == before + 1


@pytest.mark.django_db
class TestF1110SoloDashboardNullOwnedCoverage:
    """Solo dashboard coverage for personal-org data (Phase 3, post-0006).

    These tests verify that the solo CRM dashboard includes only personal-org
    data in its aggregates, stage breakdowns, and recent-item displays.
    Legacy NULL-owned data can no longer exist post-0006.
    """

    @override_settings(
        MIDDLEWARE=DASHBOARD_SAAS_TEST_MIDDLEWARE,
        TEMPLATES=DASHBOARD_TEST_TEMPLATES,
    )
    @override_settings(QS_ORGS_MODE="solo")
    def test_solo_dashboard_deals_by_stage_shows_only_personal_org_deals(
        self, client, staff_user, org_a
    ):
        """Solo dashboard deals_by_stage shows only personal-org deals."""
        from decimal import Decimal

        from quickscale_modules_crm.models import (
            Company,
            Contact,
            Deal,
            Stage,
        )
        from quickscale_modules_orgs.models import Organization

        personal_org = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=staff_user
        )

        # Personal-org stage.
        stage = Stage.objects.create(
            name="Prospecting", order=1, organization=personal_org
        )

        # Personal-org deal on personal-org stage.
        company_personal = Company.objects.create(
            name="Personal Corp", organization=personal_org
        )
        contact_personal = Contact.objects.create(
            first_name="Personal",
            last_name="Contact",
            email="personal-deal@example.com",
            company=company_personal,
            organization=personal_org,
        )
        Deal.objects.create(
            title="Personal Deal",
            contact=contact_personal,
            amount=Decimal("1000.00"),
            stage=stage,
            organization=personal_org,
        )

        client.force_login(staff_user)
        response = client.get("/crm/dashboard/")

        assert response.status_code == status.HTTP_200_OK
        content = response.content.decode("utf-8")

        # total_deals should include only the personal deal.
        deals_match = re.search(
            r'data-crm-stat="deals"[^>]*>\s*(?P<value>\d+)\s*<', content
        )
        assert deals_match is not None, "dashboard must render the deals total"
        assert deals_match.group("value") == "1"

        # total_deal_value should include the personal amount.
        assert "1,000" in content or "1000" in content

    @override_settings(
        MIDDLEWARE=DASHBOARD_SAAS_TEST_MIDDLEWARE,
        TEMPLATES=DASHBOARD_TEST_TEMPLATES,
    )
    @override_settings(QS_ORGS_MODE="solo")
    def test_solo_dashboard_recent_contacts_shows_personal_org_company_name(
        self, client, staff_user
    ):
        """Solo dashboard recent_contacts shows company name for personal-org company."""
        from quickscale_modules_crm.models import Company, Contact
        from quickscale_modules_orgs.models import Organization

        personal_org = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=staff_user
        )

        # A personal-org contact with personal-org company.
        personal_company = Company.objects.create(
            name="Personal Corp", organization=personal_org
        )
        Contact.objects.create(
            first_name="Personal",
            last_name="Contact",
            email="personal-recent@example.com",
            company=personal_company,
            organization=personal_org,
        )

        client.force_login(staff_user)
        response = client.get("/crm/dashboard/")

        assert response.status_code == status.HTTP_200_OK
        content = response.content.decode("utf-8")

        # Personal-org company name should appear in the rendered content.
        assert "Personal Corp" in content


@pytest.mark.django_db
class TestF1110Phase1SoloRoutePersonalOrgTerminalStageResolution:
    """F11.10 Phase 1 — Prove solo route personal-org-backed terminal stage resolution.

    When the TenantMiddleware attaches a personal org to ``request.org`` on a
    solo route, terminal stage resolution uses that personal org (same-org
    resolution) instead of legacy global resolution.
    """

    @override_settings(
        MIDDLEWARE=DASHBOARD_SAAS_TEST_MIDDLEWARE,
        TEMPLATES=DASHBOARD_TEST_TEMPLATES,
    )
    def test_solo_route_mark_won_uses_personal_org_terminal_stage(
        self, client, staff_user
    ):
        """Solo route mark_won uses the personal org for terminal stage resolution."""
        from decimal import Decimal

        from quickscale_modules_crm.models import (
            Company,
            Contact,
            Deal,
            Stage,
        )
        from quickscale_modules_orgs.models import (
            Organization,
        )

        # Clear any terminal_semantic stages.
        Stage.objects.filter(terminal_semantic__isnull=False).delete()

        # Use the personal org that the staff_user fixture already created
        # (the fixture calls create_personal_for, so there is exactly one).
        personal_org = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=staff_user
        )

        # Create a personal-org terminal won stage.
        personal_won_stage = Stage.objects.create(
            name="Personal Closed-Won",
            order=3,
            terminal_semantic=Stage.TerminalSemantic.WON,
            organization=personal_org,
        )

        # Create org-scoped deal data.
        company = Company.objects.create(
            name="Personal Corp", organization=personal_org
        )
        contact = Contact.objects.create(
            first_name="Personal",
            last_name="Contact",
            email="personal@example.com",
            company=company,
            organization=personal_org,
        )
        stage = Stage.objects.create(
            name="Personal Stage", order=1, organization=personal_org
        )
        deal = Deal.objects.create(
            title="Personal Deal",
            contact=contact,
            amount=Decimal("1000.00"),
            stage=stage,
            organization=personal_org,
        )

        client.force_login(staff_user)
        _activate_org_in_session(client, personal_org)

        # Solo route request — TenantMiddleware attaches personal_org.
        response = client.post(
            "/crm/api/deals/mark-won/",
            data={"deal_ids": [deal.id]},
            content_type="application/json",
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.data["updated"] == 1
        with org_scope(personal_org):
            deal.refresh_from_db()
            assert deal.stage == personal_won_stage
            assert deal.probability == 100


@pytest.mark.django_db
class TestF1110StandaloneNoteSoloParentValidation:
    """CR-F11.10-002 — Solo standalone note POSTs enforce parent org ownership.

    These tests verify that standalone ContactNote and DealNote POSTs on
    solo routes (/crm/api/contact-notes/, /crm/api/deal-notes/) validate
    the parent's organization membership using the caller's personal org:
    - Foreign-org parents are rejected with 400.
    - Same-org parents are accepted with 201.
    """

    # -- ContactNote: foreign-org contact rejected ----------------------------

    def test_solo_contact_note_post_rejects_foreign_contact(
        self, client, staff_user, user
    ):
        """Solo ContactNote POST with a foreign-org contact is rejected with 400."""
        from quickscale_modules_crm.models import Company, Contact, ContactNote
        from quickscale_modules_orgs.models import Organization

        personal_org_user = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=user
        )

        # Create a contact in the user's personal org (foreign to staff_user).
        with org_scope(personal_org_user):
            company = Company.objects.create(
                name="User Corp", organization=personal_org_user
            )
            foreign_contact = Contact.objects.create(
                first_name="Foreign",
                last_name="SoloContact",
                email="foreign-solo-contact@example.com",
                company=company,
                organization=personal_org_user,
            )

        client.force_login(staff_user)

        staff_personal_org = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=staff_user
        )
        _activate_org_in_session(client, staff_personal_org)

        with org_scope(staff_personal_org):
            before = ContactNote.all_objects.count()

        response = client.post(
            "/crm/api/contact-notes/",
            data={
                "contact": foreign_contact.id,
                "text": "Foreign contact note attempt on solo route",
            },
            content_type="application/json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "contact" in response.data
        # Verify no ContactNote was created in either implicated org
        # (check each org separately).
        with org_scope(staff_personal_org):
            assert ContactNote.all_objects.count() == before
        with org_scope(personal_org_user):
            assert ContactNote.all_objects.count() == 0

    # -- ContactNote: same-org contact accepted -------------------------------

    def test_solo_contact_note_post_accepts_same_org_contact(self, client, staff_user):
        """Solo ContactNote POST with a same-org contact succeeds with 201."""
        from quickscale_modules_crm.models import Company, Contact, ContactNote
        from quickscale_modules_orgs.models import Organization

        personal_org = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=staff_user
        )

        with org_scope(personal_org):
            company = Company.objects.create(
                name="Staff Corp", organization=personal_org
            )
            contact = Contact.objects.create(
                first_name="Same",
                last_name="SoloOrg",
                email="same-org-solo@example.com",
                company=company,
                organization=personal_org,
            )

        client.force_login(staff_user)
        _activate_org_in_session(client, personal_org)

        response = client.post(
            "/crm/api/contact-notes/",
            data={
                "contact": contact.id,
                "text": "Same-org solo note",
            },
            content_type="application/json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["text"] == "Same-org solo note"
        with org_scope(personal_org):
            created = ContactNote.all_objects.get(pk=response.data["id"])
        assert created.contact_id == contact.id

    # -- DealNote: foreign-org deal rejected ----------------------------------

    def test_solo_deal_note_post_rejects_foreign_deal(self, client, staff_user, user):
        """Solo DealNote POST with a foreign-org deal is rejected with 400."""
        from decimal import Decimal

        from quickscale_modules_crm.models import (
            Company,
            Contact,
            Deal,
            DealNote,
            Stage,
        )
        from quickscale_modules_orgs.models import Organization

        personal_org_user = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=user
        )

        # Create a deal in the user's personal org (foreign to staff_user).
        with org_scope(personal_org_user):
            company = Company.objects.create(
                name="User Corp", organization=personal_org_user
            )
            contact = Contact.objects.create(
                first_name="User",
                last_name="DealContact",
                email="user-deal-solo@example.com",
                company=company,
                organization=personal_org_user,
            )
            stage = Stage.objects.create(
                name="User Stage", order=1, organization=personal_org_user
            )
            foreign_deal = Deal.objects.create(
                title="User Deal",
                contact=contact,
                amount=Decimal("1000.00"),
                stage=stage,
                organization=personal_org_user,
            )

        client.force_login(staff_user)

        staff_personal_org = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=staff_user
        )
        _activate_org_in_session(client, staff_personal_org)

        with org_scope(staff_personal_org):
            before = DealNote.all_objects.count()

        response = client.post(
            "/crm/api/deal-notes/",
            data={
                "deal": foreign_deal.id,
                "text": "Foreign deal note attempt on solo route",
            },
            content_type="application/json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "deal" in response.data
        # Verify no DealNote was created in either implicated org
        # (check each org separately).
        with org_scope(staff_personal_org):
            assert DealNote.all_objects.count() == before
        with org_scope(personal_org_user):
            assert DealNote.all_objects.count() == 0

    # -- DealNote: same-org deal accepted -------------------------------------

    def test_solo_deal_note_post_accepts_same_org_deal(self, client, staff_user):
        """Solo DealNote POST with a same-org deal succeeds with 201."""
        from decimal import Decimal

        from quickscale_modules_crm.models import (
            Company,
            Contact,
            Deal,
            DealNote,
            Stage,
        )
        from quickscale_modules_orgs.models import Organization

        personal_org = Organization.objects.get(
            is_personal=True, quickscale_orgs_memberships__user=staff_user
        )

        with org_scope(personal_org):
            company = Company.objects.create(
                name="Staff Corp", organization=personal_org
            )
            contact = Contact.objects.create(
                first_name="Staff",
                last_name="DealContact",
                email="staff-deal-solo@example.com",
                company=company,
                organization=personal_org,
            )
            stage = Stage.objects.create(
                name="Staff Stage", order=1, organization=personal_org
            )
            deal = Deal.objects.create(
                title="Staff Deal",
                contact=contact,
                amount=Decimal("5000.00"),
                stage=stage,
                organization=personal_org,
            )

        client.force_login(staff_user)
        _activate_org_in_session(client, personal_org)

        response = client.post(
            "/crm/api/deal-notes/",
            data={
                "deal": deal.id,
                "text": "Same-org solo deal note",
            },
            content_type="application/json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["text"] == "Same-org solo deal note"
        with org_scope(personal_org):
            created = DealNote.all_objects.get(pk=response.data["id"])
        assert created.deal_id == deal.id


@pytest.mark.django_db
class TestCRMStatsView:
    """Tests for the CRM stats count endpoint (the theme's stat-card totals)."""

    def test_stats_denies_anonymous_and_orgless_callers(
        self,
        api_client,
        orgless_authenticated_client,
        authenticated_client,
    ):
        """The stats endpoint refuses anonymous and orgless callers."""
        _assert_org_role_route(
            api_client,
            orgless_authenticated_client,
            authenticated_client,
            "get",
            reverse("quickscale_crm:stats"),
            status.HTTP_200_OK,
        )

    @override_settings(QS_CRM_API_ENABLED=False, REST_FRAMEWORK={})
    def test_stats_returns_404_when_api_disabled(
        self,
        api_client,
        orgless_authenticated_client,
        authenticated_client,
    ):
        """The stats endpoint stays hidden when the API toggle is off."""
        _assert_api_hidden_for_all_callers(
            api_client,
            orgless_authenticated_client,
            authenticated_client,
            "get",
            reverse("quickscale_crm:stats"),
        )

    def test_stats_answers_the_four_totals_to_a_viewer(self, viewer_client):
        """A viewer-role caller reads exactly the four org totals."""
        response = viewer_client.get(reverse("quickscale_crm:stats"))

        assert response.status_code == status.HTTP_200_OK
        assert set(response.json()) == {"contacts", "companies", "deals", "tags"}
        assert all(type(value) is int for value in response.json().values())

    def test_stats_counts_only_the_active_organization(self, viewer_client, org_a):
        """The endpoint counts the viewer's organization, never another tenant's."""
        from quickscale_modules_crm.models import Company, Contact, Deal, Stage, Tag

        viewer_org = viewer_client._personal_org
        with org_scope(viewer_org):
            company = Company.objects.create(name="Viewer Co", organization=viewer_org)
            contact = Contact.objects.create(
                first_name="Viewer",
                last_name="Owner",
                email="viewer-stats@example.com",
                company=company,
                organization=viewer_org,
            )
            Contact.objects.create(
                first_name="Second",
                last_name="Viewer",
                email="viewer-stats-2@example.com",
                company=company,
                organization=viewer_org,
            )
            stage = Stage.objects.create(
                name="Viewer Stage", order=1, organization=viewer_org
            )
            Deal.objects.create(
                title="Viewer Deal",
                contact=contact,
                amount="1000.00",
                stage=stage,
                organization=viewer_org,
            )
            Tag.objects.create(name="Viewer One", organization=viewer_org)
            Tag.objects.create(name="Viewer Two", organization=viewer_org)
            Tag.objects.create(name="Viewer Three", organization=viewer_org)

        with org_scope(org_a):
            foreign_company = Company.objects.create(
                name="Foreign Co", organization=org_a
            )
            foreign_contact = Contact.objects.create(
                first_name="Foreign",
                last_name="Contact",
                email="foreign-stats@example.com",
                company=foreign_company,
                organization=org_a,
            )
            foreign_stage = Stage.objects.create(
                name="Foreign Stage", order=1, organization=org_a
            )
            Deal.objects.create(
                title="Foreign Deal",
                contact=foreign_contact,
                amount="2000.00",
                stage=foreign_stage,
                organization=org_a,
            )
            Tag.objects.create(name="Foreign Tag", organization=org_a)

        response = viewer_client.get(reverse("quickscale_crm:stats"))

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {
            "contacts": 2,
            "companies": 1,
            "deals": 1,
            "tags": 3,
        }
