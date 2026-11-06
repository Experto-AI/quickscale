"""Query-count and cross-tenant regression tests for CRM list serialization."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from quickscale_modules_crm.models import Company, Contact, Deal, Stage, Tag
from quickscale_modules_orgs._constants import ACTIVE_ORG_SESSION_KEY
from quickscale_modules_orgs.current_org import org_scope


def _activate_org(client, organization) -> None:
    """Set the active org in the client session for TenantMiddleware."""
    session = client.session
    session[ACTIVE_ORG_SESSION_KEY] = str(organization.id)
    session.save()


@pytest.fixture
def org_client(client, org_a, org_a_admin):
    """A Django client authenticated as an Org A admin with Org A selected."""
    client.force_login(org_a_admin)
    _activate_org(client, org_a)
    return client


def _list_query_count(client, url: str) -> tuple[int, int]:
    """Return one successful list request's query count and row count.

    A warm-up request runs first so one-time session/auth initialization and
    the GUC priming memo do not skew the comparison between row counts.
    """
    warm_up = client.get(url)
    assert warm_up.status_code == 200, warm_up.content.decode()[:200]
    with CaptureQueriesContext(connection) as captured:
        response = client.get(url)
    assert response.status_code == 200, response.content.decode()[:200]
    return len(captured.captured_queries), len(response.json())


def _company_with_contact(organization, index: int) -> Company:
    """Create one company and one same-org contact inside the current scope."""
    company = Company.objects.create(
        name=f"Company {index:02d}", organization=organization
    )
    Contact.objects.create(
        first_name=f"Contact{index}",
        last_name="Person",
        email=f"contact-{index}@example.com",
        company=company,
        organization=organization,
    )
    return company


def _stage_with_deal(organization, contact: Contact, index: int) -> Stage:
    """Create one stage and one same-org deal inside the current scope."""
    stage = Stage.objects.create(
        name=f"Stage {index:02d}", order=index, organization=organization
    )
    Deal.objects.create(
        title=f"Deal {index:02d}",
        contact=contact,
        stage=stage,
        amount=Decimal("100.00"),
        organization=organization,
    )
    return stage


@pytest.mark.django_db
class TestCRMListQueryBounds:
    """List query counts must not grow with the number of serialized rows."""

    def test_company_contact_counts_stay_bounded(self, org_client, org_a):
        """Fifty companies serialize their contact counts without per-row queries."""
        with org_scope(org_a):
            _company_with_contact(org_a, 0)

        url = reverse("quickscale_crm:company_list")
        one_queries, one_rows = _list_query_count(org_client, url)

        with org_scope(org_a):
            for index in range(1, 50):
                _company_with_contact(org_a, index)

        fifty_queries, fifty_rows = _list_query_count(org_client, url)

        assert one_rows == 1
        assert fifty_rows == 50
        assert fifty_queries == one_queries
        assert fifty_queries <= 20

    def test_stage_deal_counts_stay_bounded(self, org_client, org_a):
        """Fifty stages serialize their deal counts without per-row queries."""
        with org_scope(org_a):
            company = Company.objects.create(name="Stage Co", organization=org_a)
            contact = Contact.objects.create(
                first_name="Stage",
                last_name="Owner",
                email="stage-owner@example.com",
                company=company,
                organization=org_a,
            )
            _stage_with_deal(org_a, contact, 0)

        url = reverse("quickscale_crm:stage_list")
        one_queries, one_rows = _list_query_count(org_client, url)

        with org_scope(org_a):
            for index in range(1, 50):
                _stage_with_deal(org_a, contact, index)

        fifty_queries, fifty_rows = _list_query_count(org_client, url)

        assert one_rows == 1
        assert fifty_rows == 50
        assert fifty_queries == one_queries
        assert fifty_queries <= 20

    def test_contact_tag_reads_stay_bounded(self, org_client, org_a):
        """Fifty contacts serialize their tags without per-row queries."""
        with org_scope(org_a):
            tags = [
                Tag.objects.create(name=f"Tag {index}", organization=org_a)
                for index in range(3)
            ]
            company = Company.objects.create(name="Contact Co", organization=org_a)
            contact = Contact.objects.create(
                first_name="Contact",
                last_name="Person",
                email="contact-bounds@example.com",
                company=company,
                organization=org_a,
            )
            contact.tags.add(*tags)

        url = reverse("quickscale_crm:contact_list")
        one_queries, one_rows = _list_query_count(org_client, url)

        with org_scope(org_a):
            for index in range(1, 50):
                contact = Contact.objects.create(
                    first_name=f"Contact{index}",
                    last_name="Person",
                    email=f"contact-bounds-{index}@example.com",
                    company=company,
                    organization=org_a,
                )
                contact.tags.add(*tags)

        fifty_queries, fifty_rows = _list_query_count(org_client, url)

        assert one_rows == 1
        assert fifty_rows == 50
        assert fifty_queries == one_queries
        assert fifty_queries <= 20

    def test_deal_owner_and_tag_reads_stay_bounded(
        self, org_client, org_a, org_a_admin, settings
    ):
        """Fifty deals serialize owner names and tags without per-row queries."""
        settings.QUICKSCALE_CRM_DEALS_PER_PAGE = 50
        with org_scope(org_a):
            tags = [
                Tag.objects.create(name=f"Deal Tag {index}", organization=org_a)
                for index in range(3)
            ]
            company = Company.objects.create(name="Deal Co", organization=org_a)
            contact = Contact.objects.create(
                first_name="Deal",
                last_name="Owner",
                email="deal-owner@example.com",
                company=company,
                organization=org_a,
            )
            stage = Stage.objects.create(name="Deal Stage", order=1, organization=org_a)
            deal = Deal.objects.create(
                title="Deal 00",
                contact=contact,
                stage=stage,
                amount=Decimal("100.00"),
                owner=org_a_admin,
                organization=org_a,
            )
            deal.tags.add(*tags)

        url = reverse("quickscale_crm:deal_list")
        one_queries, one_rows = _list_query_count(org_client, url)

        with org_scope(org_a):
            for index in range(1, 50):
                deal = Deal.objects.create(
                    title=f"Deal {index:02d}",
                    contact=contact,
                    stage=stage,
                    amount=Decimal("100.00"),
                    owner=org_a_admin,
                    organization=org_a,
                )
                deal.tags.add(*tags)

        fifty_queries, fifty_rows = _list_query_count(org_client, url)

        assert one_rows == 1
        assert fifty_rows == 50
        assert fifty_queries == one_queries
        assert fifty_queries <= 20


@pytest.mark.django_db
class TestCRMListScopedFields:
    """List annotations and cached tags keep the cross-tenant boundary."""

    def test_company_contact_count_counts_only_active_org_rows(
        self, org_client, org_a, org_b
    ):
        """The company list counts active-org contacts and hides other orgs."""
        with org_scope(org_a):
            own_company = Company.objects.create(name="Scoped Co", organization=org_a)
            for index in range(2):
                Contact.objects.create(
                    first_name=f"Own{index}",
                    last_name="Contact",
                    email=f"own-contact-{index}@example.com",
                    company=own_company,
                    organization=org_a,
                )
        with org_scope(org_b):
            foreign_company = Company.objects.create(
                name="Foreign Co", organization=org_b
            )
            for index in range(5):
                Contact.objects.create(
                    first_name=f"Foreign{index}",
                    last_name="Contact",
                    email=f"foreign-contact-{index}@example.com",
                    company=foreign_company,
                    organization=org_b,
                )

        response = org_client.get(reverse("quickscale_crm:company_list"))

        assert response.status_code == 200
        payload = {row["name"]: row for row in response.json()}
        assert set(payload) == {"Scoped Co"}
        assert payload["Scoped Co"]["contact_count"] == 2

    def test_stage_deal_count_counts_only_active_org_rows(
        self, org_client, org_a, org_b
    ):
        """The stage list counts active-org deals and hides other orgs."""
        with org_scope(org_a):
            company = Company.objects.create(name="Stage Scoped Co", organization=org_a)
            contact = Contact.objects.create(
                first_name="Own",
                last_name="Contact",
                email="own-stage@example.com",
                company=company,
                organization=org_a,
            )
            own_stage = Stage.objects.create(
                name="Scoped Stage", order=1, organization=org_a
            )
            for index in range(2):
                Deal.objects.create(
                    title=f"Own Deal {index}",
                    contact=contact,
                    stage=own_stage,
                    organization=org_a,
                )
        with org_scope(org_b):
            foreign_company = Company.objects.create(
                name="Foreign Co", organization=org_b
            )
            foreign_contact = Contact.objects.create(
                first_name="Foreign",
                last_name="Contact",
                email="foreign-stage@example.com",
                company=foreign_company,
                organization=org_b,
            )
            foreign_stage = Stage.objects.create(
                name="Foreign Stage", order=1, organization=org_b
            )
            for index in range(5):
                Deal.objects.create(
                    title=f"Foreign Deal {index}",
                    contact=foreign_contact,
                    stage=foreign_stage,
                    organization=org_b,
                )

        response = org_client.get(reverse("quickscale_crm:stage_list"))

        assert response.status_code == 200
        payload = {row["name"]: row for row in response.json()}
        assert set(payload) == {"Scoped Stage"}
        assert payload["Scoped Stage"]["deal_count"] == 2

    def test_contact_tag_names_exclude_foreign_org_tags(self, org_client, org_a, org_b):
        """A contact list reads only same-org tags from the prefetch cache."""
        with org_scope(org_a):
            company = Company.objects.create(name="Tag Scoped Co", organization=org_a)
            contact = Contact.objects.create(
                first_name="Own",
                last_name="Contact",
                email="own-tags@example.com",
                company=company,
                organization=org_a,
            )
            own_tag = Tag.objects.create(name="Own Tag", organization=org_a)
        with org_scope(org_b):
            foreign_tag = Tag.objects.create(name="Foreign Tag", organization=org_b)
        contact.tags.add(own_tag, foreign_tag)

        response = org_client.get(reverse("quickscale_crm:contact_list"))

        assert response.status_code == 200
        row = next(item for item in response.json() if item["id"] == contact.id)
        assert row["tag_names"] == ["Own Tag"]

    def test_deal_owner_name_and_tags_exclude_foreign_org(
        self, org_client, org_a, org_b, org_a_admin, org_b_admin
    ):
        """A deal list hides a foreign owner and foreign tags."""
        with org_scope(org_a):
            company = Company.objects.create(name="Deal Scoped Co", organization=org_a)
            contact = Contact.objects.create(
                first_name="Own",
                last_name="Contact",
                email="own-deal@example.com",
                company=company,
                organization=org_a,
            )
            stage = Stage.objects.create(
                name="Scoped Deal Stage", order=1, organization=org_a
            )
            own_deal = Deal.objects.create(
                title="Own Owner Deal",
                contact=contact,
                stage=stage,
                owner=org_a_admin,
                organization=org_a,
            )
            foreign_owner_deal = Deal.objects.create(
                title="Foreign Owner Deal",
                contact=contact,
                stage=stage,
                owner=org_b_admin,
                organization=org_a,
            )
            own_tag = Tag.objects.create(name="Own Deal Tag", organization=org_a)
        with org_scope(org_b):
            foreign_tag = Tag.objects.create(
                name="Foreign Deal Tag", organization=org_b
            )
        own_deal.tags.add(own_tag, foreign_tag)
        foreign_owner_deal.tags.add(own_tag, foreign_tag)

        response = org_client.get(reverse("quickscale_crm:deal_list"))

        assert response.status_code == 200
        payload = {row["title"]: row for row in response.json()}
        assert payload["Own Owner Deal"]["owner_name"] == str(org_a_admin)
        assert payload["Foreign Owner Deal"]["owner_name"] == ""
        assert payload["Own Owner Deal"]["tag_names"] == ["Own Deal Tag"]
        assert payload["Foreign Owner Deal"]["tag_names"] == ["Own Deal Tag"]
