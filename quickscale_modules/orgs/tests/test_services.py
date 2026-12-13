"""Tests for orgs' public service surface (Module Conventions rules 4, 23)."""

from __future__ import annotations

import concurrent.futures
import logging
import threading
import time
from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connections
from django.test import RequestFactory, override_settings
from django.utils import timezone

from quickscale_modules_orgs import services
from quickscale_modules_orgs.exceptions import (
    CurrentOrgError,
    InvitationNotFoundError,
    InvitationThrottledError,
    MembershipNotFoundError,
    OrgsError,
    OrgsValidationError,
)
from quickscale_modules_orgs.models import (
    OrgRole,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
)

#: Exactly the names rule 23 makes the module's public service surface.
SERVICE_SURFACE = [
    "CurrentOrgError",
    "EXISTING_ORGANIZATION_ERROR",
    "INVITATION_NOTIFICATION_FAILED",
    "INVITATION_NOTIFICATION_QUEUED",
    "InvitationAcceptance",
    "InvitationNotFoundError",
    "InvitationNotification",
    "InvitationThrottledError",
    "MembershipNotFoundError",
    "OrgsError",
    "OrgsValidationError",
    "UNAVAILABLE_ACCOUNT_ERROR",
    "accept_invitation",
    "acting_membership",
    "can_manage_member",
    "change_member_role",
    "create_invitation",
    "create_organization",
    "generated_slug_candidates",
    "invitation_email_error",
    "invitation_state",
    "is_enabled",
    "is_owner_like",
    "normalize_email",
    "normalize_unique_slug",
    "organization_member",
    "organization_member_count",
    "organization_members",
    "owner_like",
    "pending_invitation",
    "pending_invitations",
    "remove_member",
    "revoke_invitation",
    "role_change_error",
    "save_invitation_with_notification",
    "update_organization_settings",
    "user_organization_memberships",
    "user_organizations",
]


def _user(username: str, *, email: str | None = None, **extra: Any) -> Any:
    return get_user_model().objects.create_user(
        username=username,
        email=email or f"{username}@example.com",
        password="secret123",
        **extra,
    )


def _membership(
    organization: Organization,
    user: Any,
    role: str = OrgRole.MEMBER,
) -> OrganizationMembership:
    return OrganizationMembership.objects.create(
        user=user,
        organization=organization,
        role=role,
    )


def _invitation(
    organization: Organization,
    invited_by: Any,
    *,
    email: str = "invitee@example.com",
    role: str = OrgRole.MEMBER,
    expires_at: Any = None,
    accepted_at: Any = None,
) -> OrganizationInvitation:
    invitation = OrganizationInvitation(
        organization=organization,
        email=email,
        role=role,
        invited_by=invited_by,
        expires_at=expires_at or timezone.now() + timedelta(days=7),
        accepted_at=accepted_at,
    )
    if role == OrgRole.OWNER:
        # The model refuses a new owner invitation; a persisted legacy row is
        # the state the accept page must still fail closed on.
        OrganizationInvitation.objects.bulk_create([invitation])
        return invitation
    return OrganizationInvitation.objects.create(
        organization=organization,
        email=email,
        role=role,
        invited_by=invited_by,
        expires_at=expires_at or timezone.now() + timedelta(days=7),
        accepted_at=accepted_at,
    )


def test_services_publishes_exactly_the_declared_surface() -> None:
    """``__all__`` is the module's public surface, and nothing else is public."""
    assert services.__all__ == SERVICE_SURFACE
    for name in SERVICE_SURFACE:
        assert hasattr(services, name), f"{name} is missing from services.py"


def test_services_reexports_the_module_error_bases() -> None:
    """Rule 10: ``services.py`` re-exports the one ``OrgsError`` base."""
    assert services.OrgsError is OrgsError
    assert services.CurrentOrgError is CurrentOrgError
    assert issubclass(CurrentOrgError, OrgsError)
    assert issubclass(OrgsValidationError, OrgsError)
    assert issubclass(InvitationNotFoundError, OrgsError)
    assert issubclass(MembershipNotFoundError, OrgsError)
    assert issubclass(InvitationThrottledError, OrgsError)


def test_is_enabled_reads_the_module_enabled_setting() -> None:
    """Rule 1: ``is_enabled()`` reports ``QS_ORGS_ENABLED`` both ways."""
    with override_settings(QS_ORGS_ENABLED=True):
        assert services.is_enabled() is True
    with override_settings(QS_ORGS_ENABLED=False):
        assert services.is_enabled() is False


def test_normalize_email_trims_and_lowercases() -> None:
    assert services.normalize_email("  Invitee@Example.COM ") == "invitee@example.com"
    assert services.normalize_email(None) == ""


@pytest.mark.django_db
def test_create_organization_creates_the_owner_membership(
    mock_org_created_signal: None,
) -> None:
    user = _user("create-org")

    organization = services.create_organization(name="Acme Labs", user=user)

    assert organization.slug == "acme-labs"
    membership = OrganizationMembership.objects.get(
        organization=organization,
        user=user,
    )
    assert membership.role == OrgRole.OWNER


@pytest.mark.django_db
def test_create_organization_refuses_a_second_organization(
    org: Organization,
    mock_org_created_signal: None,
) -> None:
    user = _user("create-org-second")
    _membership(org, user)

    with pytest.raises(OrgsValidationError) as error:
        services.create_organization(name="Another", user=user)

    assert error.value.errors == {
        "non_field_errors": [services.EXISTING_ORGANIZATION_ERROR]
    }


@pytest.mark.django_db
def test_create_organization_refuses_an_unavailable_user(
    mock_org_created_signal: None,
) -> None:
    with pytest.raises(OrgsValidationError) as error:
        services.create_organization(
            name="Ghost",
            user=SimpleNamespace(pk=999999),
        )

    assert error.value.errors == {
        "non_field_errors": [services.UNAVAILABLE_ACCOUNT_ERROR]
    }


def test_generated_slug_candidates_skip_reserved_slugs() -> None:
    candidates = services.generated_slug_candidates("API")

    assert next(candidates) == "api-2"


@pytest.mark.django_db
def test_normalize_unique_slug_refuses_a_taken_slug(org: Organization) -> None:
    with pytest.raises(OrgsValidationError) as error:
        services.normalize_unique_slug(org.slug)

    assert error.value.first_message(fallback="") == "This slug is already in use."
    assert services.normalize_unique_slug(org.slug, exclude_org=org) == org.slug


@pytest.mark.django_db
def test_user_organizations_returns_the_users_organizations_ordered(
    org_a: Organization,
    org_b: Organization,
) -> None:
    user = _user("list-orgs")
    _membership(org_b, user)
    _membership(org_a, user)
    Organization.objects.create(name="Not Mine", slug="not-mine")

    assert list(services.user_organizations(user=user)) == [org_a, org_b]


@pytest.mark.django_db
def test_user_organization_memberships_orders_by_organization_name_and_id(
    org_a: Organization,
    org_b: Organization,
) -> None:
    user = _user("list-memberships")
    membership_b = _membership(org_b, user, OrgRole.ADMIN)
    membership_a = _membership(org_a, user)

    assert list(services.user_organization_memberships(user=user)) == [
        membership_a,
        membership_b,
    ]


@pytest.mark.django_db
def test_organization_members_are_org_scoped_and_ordered(org: Organization) -> None:
    first = _user("member-a")
    second = _user("member-b")
    _membership(org, second)
    _membership(org, first)
    other = Organization.objects.create(name="Other", slug="other")
    _membership(other, _user("member-c"))

    assert [
        membership.user
        for membership in services.organization_members(organization=org)
    ] == [first, second]


@pytest.mark.django_db
def test_pending_invitations_excludes_expired_and_accepted_rows(
    org: Organization,
) -> None:
    inviter = _user("inviter")
    active = _invitation(org, inviter, email="active@example.com")
    _invitation(
        org,
        inviter,
        email="expired@example.com",
        expires_at=timezone.now() - timedelta(minutes=1),
    )
    _invitation(
        org,
        inviter,
        email="accepted@example.com",
        accepted_at=timezone.now(),
    )

    assert list(services.pending_invitations(organization=org)) == [active]


@pytest.mark.django_db
def test_organization_member_count_counts_only_that_org(org: Organization) -> None:
    _membership(org, _user("count-a"))
    _membership(org, _user("count-b"))
    other = Organization.objects.create(name="Other", slug="other")
    _membership(other, _user("count-c"))

    assert services.organization_member_count(organization=org) == 2


@pytest.mark.django_db
def test_organization_member_is_org_scoped_and_raises_not_found(
    org: Organization,
    org_b: Organization,
) -> None:
    membership = _membership(org, _user("lookup-member"))

    assert (
        services.organization_member(organization=org, membership_id=membership.pk)
        == membership
    )
    with pytest.raises(MembershipNotFoundError):
        services.organization_member(
            organization=org_b,
            membership_id=membership.pk,
        )


@pytest.mark.django_db
def test_pending_invitation_is_active_and_org_scoped(org: Organization) -> None:
    inviter = _user("lookup-inviter")
    active = _invitation(org, inviter)
    expired = _invitation(
        org,
        inviter,
        email="expired@example.com",
        expires_at=timezone.now() - timedelta(minutes=1),
    )

    assert (
        services.pending_invitation(organization=org, invitation_id=active.pk) == active
    )
    for invitation in (expired,):
        with pytest.raises(InvitationNotFoundError):
            services.pending_invitation(
                organization=org,
                invitation_id=invitation.pk,
            )


@pytest.mark.django_db
def test_acting_membership_resolves_members_and_operators(org: Organization) -> None:
    member = _user("acting-member")
    membership = _membership(org, member, OrgRole.ADMIN)
    outsider = _user("acting-outsider")
    operator = get_user_model().objects.create_superuser(
        username="acting-operator",
        email="acting-operator@example.com",
        password="secret123",
    )

    assert services.acting_membership(organization=org, user=member) == membership
    assert services.acting_membership(organization=org, user=outsider) is None
    assert services.acting_membership(organization=org, user=operator) is None


@pytest.mark.django_db
def test_is_owner_like_reads_the_actor_and_membership(org: Organization) -> None:
    owner = _user("owner-like")
    owner_membership = _membership(org, owner, OrgRole.OWNER)
    admin = _user("admin-like")
    admin_membership = _membership(org, admin, OrgRole.ADMIN)
    operator = get_user_model().objects.create_superuser(
        username="owner-like-operator",
        email="owner-like-operator@example.com",
        password="secret123",
    )

    assert services.is_owner_like(user=owner, membership=owner_membership) is True
    assert services.is_owner_like(user=admin, membership=admin_membership) is False
    assert services.is_owner_like(user=operator, membership=None) is True


def test_owner_like_reads_membership_and_operator_flag() -> None:
    assert services.owner_like(membership=None, is_operator=True) is True
    assert services.owner_like(membership=None, is_operator=False) is False


@pytest.mark.django_db
def test_role_change_error_reports_rank_transfer_and_last_owner(
    org: Organization,
    org_b: Organization,
) -> None:
    owner = _user("role-owner")
    owner_membership = _membership(org, owner, OrgRole.OWNER)
    admin = _user("role-admin")
    admin_membership = _membership(org, admin, OrgRole.ADMIN)
    member = _user("role-member")
    member_membership = _membership(org, member)
    target_owner = _membership(org, _user("role-target-owner"), OrgRole.OWNER)
    sole_owner = _membership(org_b, _user("role-sole-owner"), OrgRole.OWNER)

    assert (
        services.role_change_error(
            target_membership=target_owner,
            acting_membership=admin_membership,
            acting_user_is_superuser=False,
            role=OrgRole.MEMBER,
        )
        == OrganizationMembership.OWNER_MUTATION_MESSAGE
    )
    assert (
        services.role_change_error(
            target_membership=member_membership,
            acting_membership=admin_membership,
            acting_user_is_superuser=False,
            role=OrgRole.OWNER,
        )
        == "Only an owner can transfer ownership."
    )
    assert (
        services.role_change_error(
            target_membership=member_membership,
            acting_membership=owner_membership,
            acting_user_is_superuser=False,
            role=OrgRole.OWNER,
        )
        == "Ownership transfer is not available until a transfer flow exists."
    )
    assert (
        services.role_change_error(
            target_membership=sole_owner,
            acting_membership=sole_owner,
            acting_user_is_superuser=False,
            role=OrgRole.MEMBER,
        )
        == "You cannot demote the last owner."
    )
    assert (
        services.role_change_error(
            target_membership=member_membership,
            acting_membership=owner_membership,
            acting_user_is_superuser=False,
            role=OrgRole.ADMIN,
        )
        is None
    )


def test_can_manage_member_is_rank_bound_and_operator_exempt() -> None:
    assert (
        services.can_manage_member(
            target_role=OrgRole.OWNER,
            actor_role=OrgRole.ADMIN,
            actor_is_operator=False,
        )
        is False
    )
    assert (
        services.can_manage_member(
            target_role=OrgRole.ADMIN,
            actor_role=OrgRole.ADMIN,
            actor_is_operator=False,
        )
        is True
    )
    assert (
        services.can_manage_member(
            target_role=OrgRole.OWNER,
            actor_role=None,
            actor_is_operator=True,
        )
        is True
    )


@pytest.mark.django_db
def test_change_member_role_persists_a_validated_change(org: Organization) -> None:
    owner = _user("change-owner")
    owner_membership = _membership(org, owner, OrgRole.OWNER)
    target = _membership(org, _user("change-target"), OrgRole.MEMBER)

    services.change_member_role(
        organization=org,
        membership=target,
        role=OrgRole.ADMIN,
        acting_membership=owner_membership,
    )

    target.refresh_from_db()
    assert target.role == OrgRole.ADMIN


@pytest.mark.django_db
def test_change_member_role_refuses_a_ranked_owner(org: Organization) -> None:
    admin = _user("change-ranked-admin")
    admin_membership = _membership(org, admin, OrgRole.ADMIN)
    target = _membership(org, _user("change-ranked-owner"), OrgRole.OWNER)

    with pytest.raises(OrgsValidationError) as error:
        services.change_member_role(
            organization=org,
            membership=target,
            role=OrgRole.MEMBER,
            acting_membership=admin_membership,
        )

    assert error.value.errors == {
        "role": [OrganizationMembership.OWNER_MUTATION_MESSAGE]
    }
    target.refresh_from_db()
    assert target.role == OrgRole.OWNER


@pytest.mark.django_db
def test_change_member_role_refuses_a_membership_from_another_org(
    org: Organization,
    org_b: Organization,
) -> None:
    membership = _membership(org_b, _user("change-foreign"))

    with pytest.raises(MembershipNotFoundError):
        services.change_member_role(
            organization=org,
            membership=membership,
            role=OrgRole.ADMIN,
        )


@pytest.mark.django_db
def test_remove_member_deletes_an_authorized_membership(org: Organization) -> None:
    owner = _user("remove-owner")
    _membership(org, owner, OrgRole.OWNER)
    target = _membership(org, _user("remove-target"))

    services.remove_member(
        organization=org,
        membership=target,
        actor_role=OrgRole.OWNER,
        actor_is_operator=False,
    )

    assert not OrganizationMembership.objects.filter(pk=target.pk).exists()


@pytest.mark.django_db
def test_remove_member_refuses_a_ranked_owner(org: Organization) -> None:
    target = _membership(org, _user("remove-ranked-owner"), OrgRole.OWNER)
    _membership(org, _user("remove-ranked-admin"), OrgRole.ADMIN)

    with pytest.raises(OrgsValidationError) as error:
        services.remove_member(
            organization=org,
            membership=target,
            actor_role=OrgRole.ADMIN,
            actor_is_operator=False,
        )

    assert error.value.errors == {
        "non_field_errors": [OrganizationMembership.OWNER_MUTATION_MESSAGE]
    }
    assert OrganizationMembership.objects.filter(pk=target.pk).exists()


@pytest.mark.django_db
def test_remove_member_refuses_the_last_owner_with_other_members(
    org: Organization,
) -> None:
    target = _membership(org, _user("remove-last-owner"), OrgRole.OWNER)
    _membership(org, _user("remove-other-member"))

    with pytest.raises(OrgsValidationError) as error:
        services.remove_member(
            organization=org,
            membership=target,
            actor_role=OrgRole.OWNER,
            actor_is_operator=False,
        )

    assert error.value.errors == {
        "non_field_errors": [OrganizationMembership.LAST_OWNER_REMOVAL_MESSAGE]
    }
    assert OrganizationMembership.objects.filter(pk=target.pk).exists()


@pytest.mark.django_db
def test_remove_member_translates_delete_time_validation(
    org: Organization,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = _membership(org, _user("remove-validation"), OrgRole.MEMBER)

    def rejecting_delete(
        self: OrganizationMembership, *args: Any, **kwargs: Any
    ) -> None:
        del self, args, kwargs
        raise ValidationError("Cannot remove this member.")

    monkeypatch.setattr(OrganizationMembership, "delete", rejecting_delete)

    with pytest.raises(OrgsValidationError) as error:
        services.remove_member(
            organization=org,
            membership=target,
            actor_role=OrgRole.OWNER,
            actor_is_operator=False,
        )

    assert error.value.first_message(fallback="fallback") == (
        "Cannot remove this member."
    )
    assert OrganizationMembership.objects.filter(pk=target.pk).exists()


@pytest.mark.django_db
def test_invitation_email_error_reports_members_and_pending_invites(
    org: Organization,
) -> None:
    member = _user("invite-member", email="Member@Example.com")
    _membership(org, member)
    inviter = _user("invite-inviter")
    _invitation(org, inviter, email="Pending@Example.com")

    assert services.invitation_email_error(
        organization=org, email="member@example.com"
    ) == ("This email already belongs to a current member.")
    assert services.invitation_email_error(
        organization=org, email="pending@example.com"
    ) == ("This email already has a pending invitation.")
    assert (
        services.invitation_email_error(organization=org, email="free@example.com")
        is None
    )


@pytest.mark.django_db
def test_create_invitation_normalizes_and_persists(org: Organization) -> None:
    inviter = _user("create-inviter")

    invitation = services.create_invitation(
        organization=org,
        email="  Invitee@Example.COM ",
        role=OrgRole.ADMIN,
        invited_by=inviter,
    )

    assert invitation.email == "invitee@example.com"
    assert invitation.role == OrgRole.ADMIN
    assert invitation.invited_by == inviter
    assert invitation.expires_at > timezone.now()


@pytest.mark.django_db
def test_create_invitation_refuses_a_duplicate_after_validation(
    org: Organization,
) -> None:
    inviter = _user("create-duplicate-inviter")
    _invitation(org, inviter, email="invitee@example.com")

    with pytest.raises(OrgsValidationError) as error:
        services.create_invitation(
            organization=org,
            email="INVITEE@example.com",
            role=OrgRole.MEMBER,
            invited_by=inviter,
        )

    assert error.value.errors == {
        "email": ["This email already has a pending invitation."]
    }
    assert OrganizationInvitation.objects.filter(organization=org).count() == 1


@pytest.mark.django_db
def test_create_invitation_refuses_the_pending_cap(org: Organization) -> None:
    inviter = _user("create-cap-inviter")
    _invitation(org, inviter, email="first@example.com")

    with override_settings(QS_ORGS_PENDING_INVITATION_LIMIT=1):
        with pytest.raises(OrgsValidationError) as error:
            services.create_invitation(
                organization=org,
                email="second@example.com",
                role=OrgRole.MEMBER,
                invited_by=inviter,
            )

    assert "non_field_errors" in error.value.errors
    assert OrganizationInvitation.objects.filter(organization=org).count() == 1


@pytest.mark.django_db
def test_create_invitation_translates_model_validation(org: Organization) -> None:
    with pytest.raises(OrgsValidationError) as error:
        services.create_invitation(
            organization=org,
            email="owner@example.com",
            role=OrgRole.OWNER,
            invited_by=_user("create-owner-inviter"),
        )

    assert error.value.errors == {
        "role": [OrganizationInvitation.INVALID_OWNER_ROLE_MESSAGE]
    }
    assert not OrganizationInvitation.objects.filter(organization=org).exists()


@pytest.mark.django_db
def test_revoke_invitation_deletes_a_pending_row(org: Organization) -> None:
    invitation = _invitation(org, _user("revoke-inviter"))

    revoked_id = services.revoke_invitation(
        organization=org,
        invitation_id=invitation.pk,
    )

    assert revoked_id == str(invitation.pk)
    assert not OrganizationInvitation.objects.filter(pk=invitation.pk).exists()


@pytest.mark.django_db
def test_revoke_invitation_refuses_a_missing_row(org: Organization) -> None:
    with pytest.raises(InvitationNotFoundError):
        services.revoke_invitation(
            organization=org,
            invitation_id="00000000-0000-0000-0000-000000000000",
        )


@pytest.mark.django_db
def test_revoke_invitation_refuses_an_accepted_row(org: Organization) -> None:
    """An accepted invitation is terminal: revoking it changes nothing."""
    invitation = _invitation(
        org,
        _user("revoke-accepted-inviter"),
        accepted_at=timezone.now(),
    )

    with pytest.raises(InvitationNotFoundError):
        services.revoke_invitation(
            organization=org,
            invitation_id=invitation.pk,
        )

    invitation.refresh_from_db()
    assert invitation.accepted_at is not None


@pytest.mark.django_db
def test_revoke_invitation_refuses_an_expired_row(org: Organization) -> None:
    """An expired invitation is not pending, so revoking it changes nothing."""
    invitation = _invitation(
        org,
        _user("revoke-expired-inviter"),
        expires_at=timezone.now() - timedelta(minutes=1),
    )

    with pytest.raises(InvitationNotFoundError):
        services.revoke_invitation(
            organization=org,
            invitation_id=invitation.pk,
        )

    assert OrganizationInvitation.objects.filter(pk=invitation.pk).exists()


@pytest.mark.django_db
def test_invitation_state_reports_each_terminal_state(org: Organization) -> None:
    inviter = _user("state-inviter")
    active = _invitation(org, inviter)
    owner = _invitation(org, inviter, email="owner@example.com", role=OrgRole.OWNER)
    accepted = _invitation(
        org,
        inviter,
        email="accepted@example.com",
        accepted_at=timezone.now(),
    )
    expired = _invitation(
        org,
        inviter,
        email="expired@example.com",
        expires_at=timezone.now() - timedelta(minutes=1),
    )

    assert services.invitation_state(active) is None
    assert services.invitation_state(owner) == "invalid_role"
    assert services.invitation_state(accepted) == "accepted_before"
    assert services.invitation_state(expired) == "expired"


@pytest.mark.django_db
def test_accept_invitation_creates_the_membership_and_marks_it_accepted(
    org: Organization,
) -> None:
    inviter = _user("accept-inviter")
    invitation = _invitation(org, inviter, role=OrgRole.ADMIN)
    invitee = _user("accept-invitee", email=invitation.email)

    acceptance = services.accept_invitation(
        token=invitation.token,
        user=invitee,
    )

    invitation.refresh_from_db()
    membership = OrganizationMembership.objects.get(
        organization=org,
        user=invitee,
    )
    assert acceptance.outcome == "accepted"
    assert acceptance.invitation.pk == invitation.pk
    assert membership.role == OrgRole.ADMIN
    assert membership.invited_by == inviter
    assert invitation.accepted_at is not None


@pytest.mark.django_db
def test_accept_invitation_is_idempotent_for_an_existing_member(
    org: Organization,
) -> None:
    inviter = _user("accept-idempotent-inviter")
    invitation = _invitation(org, inviter)
    invitee = _user("accept-idempotent-invitee", email=invitation.email)
    _membership(org, invitee, OrgRole.MEMBER)

    acceptance = services.accept_invitation(
        token=invitation.token,
        user=invitee,
    )

    invitation.refresh_from_db()
    membership = OrganizationMembership.objects.get(
        organization=org,
        user=invitee,
    )
    assert acceptance.outcome == "accepted"
    assert membership.role == OrgRole.MEMBER
    assert invitation.accepted_at is not None


@pytest.mark.django_db
def test_accept_invitation_reports_a_mismatched_email(org: Organization) -> None:
    invitation = _invitation(org, _user("accept-mismatch-inviter"))
    invitee = _user("accept-mismatch-invitee", email="someone-else@example.com")

    acceptance = services.accept_invitation(
        token=invitation.token,
        user=invitee,
    )

    invitation.refresh_from_db()
    assert acceptance.outcome == "email_mismatch"
    assert not OrganizationMembership.objects.filter(
        organization=org,
        user=invitee,
    ).exists()
    assert invitation.accepted_at is None


@pytest.mark.django_db
def test_accept_invitation_reports_expired_and_owner_invitations(
    org: Organization,
) -> None:
    inviter = _user("accept-terminal-inviter")
    expired = _invitation(
        org,
        inviter,
        email="accept-expired@example.com",
        expires_at=timezone.now() - timedelta(minutes=1),
    )
    owner = _invitation(
        org,
        inviter,
        email="accept-owner@example.com",
        role=OrgRole.OWNER,
    )

    assert (
        services.accept_invitation(
            token=expired.token,
            user=_user("accept-expired-user", email=expired.email),
        ).outcome
        == "expired"
    )
    assert (
        services.accept_invitation(
            token=owner.token,
            user=_user("accept-owner-user", email=owner.email),
        ).outcome
        == "invalid_role"
    )


@pytest.mark.django_db
def test_accept_invitation_reports_an_already_accepted_row(org: Organization) -> None:
    invitation = _invitation(
        org,
        _user("accept-used-inviter"),
        accepted_at=timezone.now(),
    )

    acceptance = services.accept_invitation(
        token=invitation.token,
        user=_user("accept-used-user", email=invitation.email),
    )

    assert acceptance.outcome == "accepted_before"


@pytest.mark.django_db
def test_accept_invitation_refuses_an_unknown_token(org: Organization) -> None:
    with pytest.raises(InvitationNotFoundError):
        services.accept_invitation(
            token="00000000-0000-0000-0000-000000000000",
            user=_user("accept-missing-user"),
        )


def _backend_pid() -> int:
    """Return this thread's PostgreSQL backend pid on its Django connection."""
    with connections["default"].cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        return int(cursor.fetchone()[0])


def _wait_for_blocked_writer(*, blocked_pid: int, blocking_pid: int) -> None:
    """Wait until the losing worker's session waits on the winner's lock.

    Both workers record their backend pid before calling the service; joining
    lock waits to lock grants then proves the losing transition blocked on
    the winning one, rather than merely observing some lock wait nearby.
    """
    deadline = time.monotonic() + 30
    while True:
        with connections["default"].cursor() as cursor:
            # The loser waits either on the winner's transaction id or
            # directly on a lock granted by the winner's backend; accept
            # either wait, but only between these two recorded backends.
            cursor.execute(
                """
                SELECT count(*)
                FROM pg_locks AS waiting
                WHERE waiting.pid = %s
                  AND NOT waiting.granted
                  AND (
                    (waiting.locktype = 'transactionid' AND waiting.transactionid =
                        (SELECT backend_xid FROM pg_stat_activity WHERE pid = %s))
                    OR EXISTS (
                        SELECT 1 FROM pg_locks AS granted
                        WHERE granted.pid = %s
                          AND granted.granted
                          AND granted.locktype = waiting.locktype
                          AND granted.relation IS NOT DISTINCT FROM waiting.relation
                          AND granted.page = waiting.page
                          AND granted.tuple = waiting.tuple
                    )
                  )
                """,
                [blocked_pid, blocking_pid, blocking_pid],
            )
            blocked = cursor.fetchone()[0]
        if blocked:
            return
        if time.monotonic() >= deadline:
            raise AssertionError("losing writer never blocked on the winning lock")
        time.sleep(0.05)


@pytest.mark.django_db(transaction=True)
def test_acceptance_winning_the_revoke_race_keeps_the_accepted_row(
    org: Organization,
) -> None:
    """Acceptance pauses under the invitation lock; the racing revoke waits,
    then loses with not-found and the accepted row and membership stand."""
    invitation = _invitation(org, _user("race-accept-inviter"))
    invitee = _user("race-accept-invitee", email=invitation.email)
    invitation_pk, token = invitation.pk, invitation.token
    invitee_pk, organization_pk = invitee.pk, org.pk
    first_entered = threading.Event()
    release_first = threading.Event()
    second_started = threading.Event()
    backend_pids: dict[str, int] = {}

    original_save = OrganizationInvitation.save

    def paused_save(self: OrganizationInvitation, *args: Any, **kwargs: Any) -> Any:
        first_entered.set()
        if not release_first.wait(timeout=30):
            raise AssertionError("timed out waiting to release the acceptance")
        return original_save(self, *args, **kwargs)

    def accept() -> str:
        close_old_connections()
        try:
            actor = get_user_model().objects.get(pk=invitee_pk)
            backend_pids["accept"] = _backend_pid()
            return services.accept_invitation(token=token, user=actor).outcome
        except InvitationNotFoundError:
            return "not_found"
        finally:
            connections.close_all()

    def revoke() -> str:
        close_old_connections()
        try:
            organization = Organization.objects.get(pk=organization_pk)
            backend_pids["revoke"] = _backend_pid()
            second_started.set()
            services.revoke_invitation(
                organization=organization,
                invitation_id=invitation_pk,
            )
            return "revoked"
        except InvitationNotFoundError:
            return "not_found"
        finally:
            connections.close_all()

    with patch.object(OrganizationInvitation, "save", paused_save):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            accept_future = executor.submit(accept)
            assert first_entered.wait(timeout=30), "the acceptance never locked"
            revoke_future = executor.submit(revoke)
            assert second_started.wait(timeout=30), "the revoke never started"
            _wait_for_blocked_writer(
                blocked_pid=backend_pids["revoke"],
                blocking_pid=backend_pids["accept"],
            )
            with pytest.raises(concurrent.futures.TimeoutError):
                revoke_future.result(timeout=0)
            release_first.set()
            assert accept_future.result(timeout=30) == "accepted"
            assert revoke_future.result(timeout=30) == "not_found"

    invitation.refresh_from_db()
    assert invitation.accepted_at is not None
    assert OrganizationMembership.objects.filter(
        organization=org,
        user=invitee,
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_revoke_winning_the_acceptance_race_leaves_no_membership(
    org: Organization,
) -> None:
    """Revocation pauses under the invitation lock; the racing acceptance
    waits, then loses with not-found and no membership is created."""
    invitation = _invitation(org, _user("race-revoke-inviter"))
    invitee = _user("race-revoke-invitee", email=invitation.email)
    invitation_pk, token = invitation.pk, invitation.token
    invitee_pk, organization_pk = invitee.pk, org.pk
    first_entered = threading.Event()
    release_first = threading.Event()
    second_started = threading.Event()
    backend_pids: dict[str, int] = {}

    original_delete = OrganizationInvitation.delete

    def paused_delete(self: OrganizationInvitation, *args: Any, **kwargs: Any) -> Any:
        first_entered.set()
        if not release_first.wait(timeout=30):
            raise AssertionError("timed out waiting to release the revoke")
        return original_delete(self, *args, **kwargs)

    def revoke() -> str:
        close_old_connections()
        try:
            organization = Organization.objects.get(pk=organization_pk)
            backend_pids["revoke"] = _backend_pid()
            services.revoke_invitation(
                organization=organization,
                invitation_id=invitation_pk,
            )
            return "revoked"
        except InvitationNotFoundError:
            return "not_found"
        finally:
            connections.close_all()

    def accept() -> str:
        close_old_connections()
        try:
            actor = get_user_model().objects.get(pk=invitee_pk)
            backend_pids["accept"] = _backend_pid()
            second_started.set()
            return services.accept_invitation(token=token, user=actor).outcome
        except InvitationNotFoundError:
            return "not_found"
        finally:
            connections.close_all()

    with patch.object(OrganizationInvitation, "delete", paused_delete):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            revoke_future = executor.submit(revoke)
            assert first_entered.wait(timeout=30), "the revoke never locked"
            accept_future = executor.submit(accept)
            assert second_started.wait(timeout=30), "the acceptance never started"
            _wait_for_blocked_writer(
                blocked_pid=backend_pids["accept"],
                blocking_pid=backend_pids["revoke"],
            )
            with pytest.raises(concurrent.futures.TimeoutError):
                accept_future.result(timeout=0)
            release_first.set()
            assert revoke_future.result(timeout=30) == "revoked"
            assert accept_future.result(timeout=30) == "not_found"

    assert not OrganizationInvitation.objects.filter(pk=invitation_pk).exists()
    assert not OrganizationMembership.objects.filter(
        organization=org,
        user=invitee,
    ).exists()


@pytest.mark.django_db
def test_update_organization_settings_persists_name_and_slug(
    org: Organization,
) -> None:
    services.update_organization_settings(
        organization=org,
        name="Renamed Org",
        slug="renamed-org",
    )

    org.refresh_from_db()
    assert org.name == "Renamed Org"
    assert org.slug == "renamed-org"


@pytest.mark.django_db
def test_update_organization_settings_translates_model_validation(
    org: Organization,
) -> None:
    with pytest.raises(OrgsValidationError) as error:
        services.update_organization_settings(
            organization=org,
            name=org.name,
            slug="api",
        )

    assert "slug" in error.value.errors
    org.refresh_from_db()
    assert org.slug == "test-org"


@pytest.mark.django_db(transaction=True)
def test_save_invitation_with_notification_dispatches_after_commit(
    org: Organization,
) -> None:
    inviter = _user("notify-inviter")
    captured: list[dict[str, Any]] = []

    def sender(**kwargs: Any) -> Any:
        captured.append(kwargs)
        return SimpleNamespace(status="sent")

    request = RequestFactory().get("/")
    request.user = inviter

    delivery = services.save_invitation_with_notification(
        create=lambda: services.create_invitation(
            organization=org,
            email="notify@example.com",
            role=OrgRole.MEMBER,
            invited_by=inviter,
        ),
        sender=sender,
        request=request,
        inviter_name="Inviter Name",
    )

    assert delivery.status == services.INVITATION_NOTIFICATION_QUEUED
    assert delivery.invitation.email == "notify@example.com"
    assert len(captured) == 1
    assert captured[0]["template_key"] == "quickscale_orgs.invitation"
    assert captured[0]["recipients"] == ["notify@example.com"]
    assert captured[0]["context"]["organization_name"] == org.name
    assert captured[0]["context"]["inviter_name"] == "Inviter Name"
    assert captured[0]["context"]["invitee_email"] == "notify@example.com"
    assert captured[0]["about_users"] == [inviter]


@pytest.mark.django_db(transaction=True)
def test_save_invitation_with_notification_surfaces_a_failed_dispatch(
    org: Organization,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from quickscale_modules_notifications.services import NotificationsError

    inviter = _user("notify-failure-inviter")

    def sender(**kwargs: Any) -> Any:
        del kwargs
        raise NotificationsError("notifications are disabled")

    request = RequestFactory().get("/")
    request.user = inviter

    with caplog.at_level(logging.WARNING, logger="quickscale_modules_orgs.views"):
        delivery = services.save_invitation_with_notification(
            create=lambda: services.create_invitation(
                organization=org,
                email="notify-failure@example.com",
                role=OrgRole.MEMBER,
                invited_by=inviter,
            ),
            sender=sender,
            request=request,
            inviter_name="Inviter Name",
        )

    assert delivery.failed is True
    assert delivery.status == services.INVITATION_NOTIFICATION_FAILED
    assert OrganizationInvitation.objects.filter(
        organization=org,
        email="notify-failure@example.com",
    ).exists()
    assert any(
        "Failed to send the invitation email" in record.getMessage()
        for record in caplog.records
    )


@pytest.mark.django_db(transaction=True)
def test_save_invitation_with_notification_rolls_back_on_throttle(
    org: Organization,
) -> None:
    inviter = _user("notify-throttle-inviter")
    sent: list[dict[str, Any]] = []

    def sender(**kwargs: Any) -> Any:
        sent.append(kwargs)
        return SimpleNamespace(status="sent")

    request = RequestFactory().get("/")
    request.user = inviter

    with pytest.raises(InvitationThrottledError):
        services.save_invitation_with_notification(
            create=lambda: services.create_invitation(
                organization=org,
                email="notify-throttle@example.com",
                role=OrgRole.MEMBER,
                invited_by=inviter,
            ),
            sender=sender,
            request=request,
            inviter_name="Inviter Name",
            charge=lambda: False,
        )

    assert not OrganizationInvitation.objects.filter(
        organization=org,
        email="notify-throttle@example.com",
    ).exists()
    assert sent == []
