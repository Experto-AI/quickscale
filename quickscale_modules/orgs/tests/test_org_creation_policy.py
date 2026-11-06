"""First-organization-only creation policy for the ordinary SaaS boundary.

Both ordinary creation transports call ``OrgCreateForm.save``.  These tests
pin the refusal there, its shaped HTML/JSON answers, the per-user lock that
serializes concurrent first creations, and the sanctioned paths that stay
outside the ordinary boundary: invitation acceptance and operator membership
add.
"""

from __future__ import annotations

import concurrent.futures
import json
import threading
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connections
from django.urls import reverse
from django.utils import timezone

from quickscale_modules_orgs._constants import ACTIVE_ORG_SESSION_KEY
from quickscale_modules_orgs.forms import OrgCreateForm
from quickscale_modules_orgs.models import (
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    OrgRole,
)
from quickscale_modules_orgs.signals import organization_created


def _create_user(name: str):
    return get_user_model().objects.create_user(
        username=name,
        email=f"{name}@example.com",
        password="secret123",
    )


@pytest.mark.django_db
def test_html_second_creation_is_refused_without_rows_or_session_change(
    client, settings
) -> None:
    """An existing member's HTML create re-renders the form with a refusal."""
    settings.QUICKSCALE_ORGS_MODE = "saas"
    user = _create_user("existing-html")
    organization = Organization.objects.create(name="Existing", slug="existing")
    OrganizationMembership.objects.create(
        user=user,
        organization=organization,
        role=OrgRole.OWNER,
    )
    client.force_login(user)
    session = client.session
    session[ACTIVE_ORG_SESSION_KEY] = str(organization.pk)
    session.save()

    with patch.object(organization_created, "send") as send:
        response = client.post("/orgs/new/", {"name": "Second Org"})

    assert response.status_code == 200
    assert OrgCreateForm.EXISTING_ORGANIZATION_ERROR in response.content.decode()
    assert not Organization.objects.filter(slug="second-org").exists()
    assert OrganizationMembership.objects.filter(user=user).count() == 1
    assert client.session[ACTIVE_ORG_SESSION_KEY] == str(organization.pk)
    send.assert_not_called()


@pytest.mark.django_db
def test_json_second_creation_is_refused_without_rows_or_session_change(
    client, settings
) -> None:
    """The JSON transport returns a 400 field map and leaves no session key."""
    settings.QUICKSCALE_ORGS_MODE = "saas"
    user = _create_user("existing-json")
    organization = Organization.objects.create(
        name="Existing Json", slug="existing-json"
    )
    OrganizationMembership.objects.create(
        user=user,
        organization=organization,
        role=OrgRole.OWNER,
    )
    client.force_login(user)
    assert ACTIVE_ORG_SESSION_KEY not in client.session

    response = client.post(
        "/orgs/api/",
        data=json.dumps({"name": "Second Json Org"}),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["fields"] == {
        "non_field_errors": [OrgCreateForm.EXISTING_ORGANIZATION_ERROR]
    }
    assert not Organization.objects.filter(slug="second-json-org").exists()
    assert OrganizationMembership.objects.filter(user=user).count() == 1
    assert ACTIVE_ORG_SESSION_KEY not in client.session


@pytest.mark.django_db(transaction=True)
def test_concurrent_first_creations_settle_to_one_membership() -> None:
    """The user-row lock admits one first creation and refuses the racing one."""
    user = _create_user("concurrent-creator")
    user_pk = user.pk
    organizations_before = Organization.objects.count()
    first_entered = threading.Event()
    release_first = threading.Event()
    second_started = threading.Event()

    original_create = Organization.objects.create
    creation_count = 0
    creation_count_lock = threading.Lock()

    def paused_create(*args, **kwargs):
        nonlocal creation_count
        with creation_count_lock:
            creation_count += 1
            creation_number = creation_count
        if creation_number == 1:
            first_entered.set()
            if not release_first.wait(timeout=30):
                raise AssertionError("timed out waiting to release the first create")
        return original_create(*args, **kwargs)

    def create_organization(name: str) -> str:
        close_old_connections()
        try:
            actor = get_user_model().objects.get(pk=user_pk)
            form = OrgCreateForm(data={"name": name})
            assert form.is_valid(), form.errors
            if name == "Second Labs":
                second_started.set()
            form.save(user=actor)
            return "created"
        except ValidationError as error:
            return f"refused: {error.messages[0]}"
        finally:
            connections.close_all()

    with patch.object(Organization.objects, "create", side_effect=paused_create):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            first_future = executor.submit(create_organization, "First Labs")
            assert first_entered.wait(timeout=30), "the first create never locked"
            second_future = executor.submit(create_organization, "Second Labs")
            assert second_started.wait(timeout=30), "the second create never started"
            with pytest.raises(concurrent.futures.TimeoutError):
                second_future.result(timeout=0.5)
            release_first.set()
            outcomes = [
                first_future.result(timeout=30),
                second_future.result(timeout=30),
            ]

    assert sorted(outcomes) == [
        "created",
        f"refused: {OrgCreateForm.EXISTING_ORGANIZATION_ERROR}",
    ]
    assert Organization.objects.count() == organizations_before + 1
    assert OrganizationMembership.objects.filter(user_id=user_pk).count() == 1


@pytest.mark.django_db
def test_invitation_acceptance_can_add_a_membership_in_another_organization(
    client, settings
) -> None:
    """Invitation acceptance remains a sanctioned second-membership path."""
    settings.QUICKSCALE_ORGS_MODE = "saas"
    inviter = _create_user("invite-owner")
    invited_user = _create_user("cross-org-invitee")
    existing_organization = Organization.objects.create(
        name="First Membership",
        slug="first-membership",
    )
    OrganizationMembership.objects.create(
        user=invited_user,
        organization=existing_organization,
        role=OrgRole.MEMBER,
    )
    invited_organization = Organization.objects.create(
        name="Invited Membership",
        slug="invited-membership",
    )
    invitation = OrganizationInvitation.objects.create(
        organization=invited_organization,
        email=invited_user.email,
        role=OrgRole.ADMIN,
        invited_by=inviter,
        expires_at=timezone.now() + timedelta(days=7),
    )
    client.force_login(invited_user)

    response = client.get(f"/orgs/invitations/{invitation.token}/accept/")

    assert response.status_code == 302
    assert response.headers["Location"] == f"/orgs/{invited_organization.slug}/"
    assert OrganizationMembership.objects.filter(user=invited_user).count() == 2
    assert OrganizationMembership.objects.filter(
        user=invited_user,
        organization=invited_organization,
        role=OrgRole.ADMIN,
    ).exists()


@pytest.mark.django_db
def test_admin_membership_add_remains_a_sanctioned_operator_path(
    admin_client,
) -> None:
    """The admin can add a second membership for an existing ordinary member."""
    member = _create_user("operator-added-member")
    first_organization = Organization.objects.create(
        name="Operator First",
        slug="operator-first",
    )
    OrganizationMembership.objects.create(
        user=member,
        organization=first_organization,
        role=OrgRole.MEMBER,
    )
    second_organization = Organization.objects.create(
        name="Operator Second",
        slug="operator-second",
    )

    response = admin_client.post(
        reverse("admin:quickscale_orgs_organizationmembership_add"),
        {
            "user": member.pk,
            "organization": second_organization.pk,
            "role": OrgRole.MEMBER,
            "_save": "Save",
        },
    )

    assert response.status_code == 302
    assert OrganizationMembership.objects.filter(user=member).count() == 2
    assert OrganizationMembership.objects.filter(
        user=member,
        organization=second_organization,
        role=OrgRole.MEMBER,
    ).exists()
