"""Focused view tests for the QuickScale organizations module."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlencode

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.handlers.wsgi import WSGIRequest
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import resolve_url
from django.test import Client, override_settings
from django.utils import timezone
from django.utils.crypto import get_random_string

from quickscale_modules_orgs import forms as org_forms
from quickscale_modules_orgs import services as org_services
from quickscale_modules_orgs import views as org_views
from quickscale_modules_orgs._constants import (
    PENDING_ORG_INVITATION_TOKEN_SESSION_KEY,
)
from quickscale_modules_orgs.models import (
    OrgRole,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
)


class DummyOrganizationContextView(org_views.OrganizationContextMixin):
    pass


@pytest.mark.django_db
def test_saas_org_create_post_creates_org_and_redirects_to_billing(
    client, settings, monkeypatch
) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="builder",
        email="builder@example.com",
        password="secret123",
    )
    client.force_login(user)
    monkeypatch.setattr(
        org_views,
        "_billing_pricing_path",
        lambda organization: f"/orgs/{organization.slug}/billing/pricing/",
    )

    response = client.post("/orgs/new/", {"name": "Acme Labs"})

    organization = Organization.objects.get(slug="acme-labs")
    membership = OrganizationMembership.objects.get(
        user=user,
        organization=organization,
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/orgs/acme-labs/billing/pricing/"
    assert membership.role == OrgRole.OWNER
    assert organization.is_personal is False


@pytest.mark.django_db
def test_saas_org_create_post_falls_back_to_org_dashboard_without_billing(
    client, settings, monkeypatch
) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="fallback-builder",
        email="fallback-builder@example.com",
        password="secret123",
    )
    client.force_login(user)
    monkeypatch.setattr(org_views, "_billing_pricing_path", lambda organization: None)

    response = client.post("/orgs/new/", {"name": "Fallback Labs"})

    organization = Organization.objects.get(slug="fallback-labs")
    assert response.status_code == 302
    assert response.headers["Location"] == f"/orgs/{organization.slug}/"


@pytest.mark.django_db
def test_saas_org_create_uses_suffixed_slug_when_name_is_taken(
    client, settings
) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="suffix-builder",
        email="suffix-builder@example.com",
        password="secret123",
    )
    Organization.objects.create(name="Acme Labs", slug="acme-labs")
    client.force_login(user)

    response = client.post("/orgs/new/", {"name": "Acme Labs"})

    assert response.status_code == 302
    assert Organization.objects.filter(slug="acme-labs-2").exists()


@pytest.mark.django_db
def test_saas_org_create_skips_the_reserved_api_slug(client, settings) -> None:
    """An organization named "API" must not take the slug the module's API owns."""
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="api-builder",
        email="api-builder@example.com",
        password="secret123",
    )
    client.force_login(user)

    response = client.post("/orgs/new/", {"name": "API"})

    assert response.status_code == 302
    assert Organization.objects.filter(slug="api-2").exists()
    assert not Organization.objects.filter(slug="api").exists()


@pytest.mark.django_db
def test_saas_org_create_skips_the_reserved_new_slug(client, settings) -> None:
    """An organization named "New" cannot shadow the /orgs/new/ create route."""
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="new-builder",
        email="new-builder@example.com",
        password="secret123",
    )
    client.force_login(user)

    response = client.post("/orgs/new/", {"name": "New"})

    organization = Organization.objects.get(name="New")
    assert response.status_code == 302
    assert organization.slug == "new-2"
    assert not Organization.objects.filter(slug="new").exists()
    # The generated fallback slug reaches the organization's own dashboard.
    dashboard_response = client.get(f"/orgs/{organization.slug}/")
    assert dashboard_response.status_code == 200


@pytest.mark.django_db
def test_saas_org_create_truncates_overlong_slug_and_reserves_suffix_room(
    client, settings
) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="long-builder",
        email="long-builder@example.com",
        password="secret123",
    )
    long_name = "A" * 200
    max_length = Organization._meta.get_field("slug").max_length or 150
    Organization.objects.create(name="Taken", slug="a" * max_length)
    client.force_login(user)

    response = client.post("/orgs/new/", {"name": long_name})

    organization = Organization.objects.get(name=long_name)
    assert response.status_code == 302
    assert len(organization.slug) == max_length
    assert organization.slug == f"{'a' * (max_length - 2)}-2"


@pytest.mark.django_db
def test_saas_org_create_retries_after_insert_collision(
    client, settings, monkeypatch
) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="race-builder",
        email="race-builder@example.com",
        password="secret123",
    )
    client.force_login(user)

    original_create = Organization.objects.create
    attempts = {"count": 0}

    def flaky_create(*args, **kwargs):
        if kwargs.get("slug") == "acme-labs" and attempts["count"] == 0:
            attempts["count"] += 1
            raise IntegrityError("duplicate key value violates unique constraint")
        return original_create(*args, **kwargs)

    monkeypatch.setattr(Organization.objects, "create", flaky_create)

    response = client.post("/orgs/new/", {"name": "Acme Labs"})

    organization = Organization.objects.get(name="Acme Labs")
    assert response.status_code == 302
    assert attempts["count"] == 1
    assert organization.slug == "acme-labs-2"


@pytest.mark.parametrize(
    "slugified_value",
    ["", "-"],
)
def test_generated_slug_candidates_reject_invalid_values(
    monkeypatch, slugified_value
) -> None:
    monkeypatch.setattr(org_services, "slugify", lambda value: slugified_value)

    with pytest.raises(org_services.OrgsValidationError):
        next(org_services.generated_slug_candidates("Acme"))


def test_generated_slug_candidates_increment_suffixes() -> None:
    candidates = org_services.generated_slug_candidates("Acme Labs")

    assert next(candidates) == "acme-labs"
    assert next(candidates) == "acme-labs-2"
    assert next(candidates) == "acme-labs-3"


def test_generated_slug_candidates_fail_when_suffix_wont_fit(monkeypatch) -> None:
    monkeypatch.setattr(
        Organization._meta,
        "get_field",
        lambda name: SimpleNamespace(max_length=1),
    )
    candidates = org_services.generated_slug_candidates("A")

    assert next(candidates) == "a"
    with pytest.raises(RuntimeError, match="max_length"):
        next(candidates)


def test_org_create_form_clean_name_rejects_blank_values() -> None:
    form = org_forms.OrgCreateForm()
    form.cleaned_data = {"name": "   "}

    with pytest.raises(ValidationError, match="This field is required"):
        form.clean_name()


def test_normalize_unique_slug_rejects_non_slugifiable_values() -> None:
    with pytest.raises(org_services.OrgsValidationError):
        org_services.normalize_unique_slug("!!!")


@pytest.mark.django_db
def test_org_settings_form_clean_name_rejects_blank_values() -> None:
    organization = Organization.objects.create(name="Delta", slug="delta")
    form = org_forms.OrgSettingsForm(instance=organization)
    form.cleaned_data = {"name": "   "}

    with pytest.raises(ValidationError, match="This field is required"):
        form.clean_name()


@pytest.mark.django_db
def test_invite_form_rejects_existing_members_by_normalized_email() -> None:
    organization = Organization.objects.create(name="Atlas", slug="atlas")
    owner = get_user_model().objects.create_user(
        username="atlas-owner",
        email="Owner@Example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    form = org_forms.InviteForm(
        {"email": "owner@example.com", "role": OrgRole.ADMIN},
        organization=organization,
        invited_by=owner,
        owner_like=True,
    )

    assert not form.is_valid()
    assert form.errors["email"] == ["This email already belongs to a current member."]


@pytest.mark.django_db
def test_invite_form_rejects_duplicate_pending_invites_by_normalized_email() -> None:
    organization = Organization.objects.create(name="Nebula", slug="nebula")
    owner = get_user_model().objects.create_user(
        username="nebula-owner",
        email="nebula-owner@example.com",
        password="secret123",
    )
    OrganizationInvitation.objects.create(
        organization=organization,
        email="Invitee@Example.com",
        role=OrgRole.MEMBER,
        invited_by=owner,
        expires_at=timezone.now() + timedelta(days=7),
    )
    form = org_forms.InviteForm(
        {"email": "invitee@example.com", "role": OrgRole.ADMIN},
        organization=organization,
        invited_by=owner,
        owner_like=True,
    )

    assert not form.is_valid()
    assert form.errors["email"] == ["This email already has a pending invitation."]


@pytest.mark.django_db
def test_invite_form_allows_reinviting_after_expiry() -> None:
    organization = Organization.objects.create(name="Comet", slug="comet")
    owner = get_user_model().objects.create_user(
        username="comet-owner",
        email="comet-owner@example.com",
        password="secret123",
    )
    expired_invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email="Invitee@Example.com",
        role=OrgRole.MEMBER,
        invited_by=owner,
        expires_at=timezone.now() - timedelta(minutes=1),
    )
    form = org_forms.InviteForm(
        {"email": "invitee@example.com", "role": OrgRole.ADMIN},
        organization=organization,
        invited_by=owner,
        owner_like=True,
    )

    assert form.is_valid(), form.errors

    invitation = form.save()

    assert invitation.pk != expired_invitation.pk
    assert invitation.email == "invitee@example.com"
    assert invitation.role == OrgRole.ADMIN
    assert invitation.expires_at > timezone.now()


@pytest.mark.django_db
def test_invite_form_save_rejects_duplicate_created_after_validation() -> None:
    organization = Organization.objects.create(name="Pioneer", slug="pioneer")
    owner = get_user_model().objects.create_user(
        username="pioneer-owner",
        email="pioneer-owner@example.com",
        password="secret123",
    )
    form = org_forms.InviteForm(
        {"email": "invitee@example.com", "role": OrgRole.ADMIN},
        organization=organization,
        invited_by=owner,
        owner_like=True,
    )

    assert form.is_valid(), form.errors

    OrganizationInvitation.objects.create(
        organization=organization,
        email="INVITEE@example.com",
        role=OrgRole.MEMBER,
        invited_by=owner,
        expires_at=timezone.now() + timedelta(days=7),
    )

    with pytest.raises(ValidationError) as exc_info:
        form.save()

    invitations = OrganizationInvitation.objects.filter(
        organization=organization,
        email__iexact="invitee@example.com",
        accepted_at__isnull=True,
    )

    assert exc_info.value.message_dict == {
        "email": ["This email already has a pending invitation."]
    }
    assert invitations.count() == 1
    assert invitations.get().role == OrgRole.MEMBER


@pytest.mark.django_db
def test_role_change_form_rejects_non_owner_transfer_to_owner() -> None:
    organization = Organization.objects.create(name="Atlas", slug="atlas")
    actor = get_user_model().objects.create_user(
        username="atlas-admin",
        email="atlas-admin@example.com",
        password="secret123",
    )
    target = get_user_model().objects.create_user(
        username="atlas-target",
        email="atlas-target@example.com",
        password="secret123",
    )
    acting_membership = OrganizationMembership.objects.create(
        user=actor,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    target_membership = OrganizationMembership.objects.create(
        user=target,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    form = org_forms.RoleChangeForm(
        {"role": OrgRole.OWNER},
        target_membership=target_membership,
        acting_membership=acting_membership,
    )

    form.cleaned_data = {"role": OrgRole.OWNER}

    with pytest.raises(ValidationError, match="Only an owner can transfer ownership"):
        form.clean_role()


@pytest.mark.django_db
def test_role_change_form_rejects_admin_changing_an_owner() -> None:
    """An ADMIN cannot change the role of a member ranked above them."""
    organization = Organization.objects.create(name="Atlas", slug="atlas")
    actor = get_user_model().objects.create_user(
        username="atlas-admin-owner-target",
        email="atlas-admin-owner-target@example.com",
        password="secret123",
    )
    target = get_user_model().objects.create_user(
        username="atlas-owner-target",
        email="atlas-owner-target@example.com",
        password="secret123",
    )
    other_owner = get_user_model().objects.create_user(
        username="atlas-other-owner",
        email="atlas-other-owner@example.com",
        password="secret123",
    )
    acting_membership = OrganizationMembership.objects.create(
        user=actor,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    target_membership = OrganizationMembership.objects.create(
        user=target,
        organization=organization,
        role=OrgRole.OWNER,
    )
    OrganizationMembership.objects.create(
        user=other_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )

    form = org_forms.RoleChangeForm(
        {"role": OrgRole.MEMBER},
        target_membership=target_membership,
        acting_membership=acting_membership,
    )

    assert not form.is_valid()
    assert form.errors["role"] == [OrganizationMembership.OWNER_MUTATION_MESSAGE]


@pytest.mark.django_db
def test_role_change_form_save_updates_membership() -> None:
    organization = Organization.objects.create(name="Comet", slug="comet")
    owner = get_user_model().objects.create_user(
        username="comet-owner",
        email="comet-owner@example.com",
        password="secret123",
    )
    member = get_user_model().objects.create_user(
        username="comet-member",
        email="comet-member@example.com",
        password="secret123",
    )
    owner_membership = OrganizationMembership.objects.create(
        user=owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    target_membership = OrganizationMembership.objects.create(
        user=member,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    form = org_forms.RoleChangeForm(
        {"role": OrgRole.ADMIN},
        target_membership=target_membership,
        acting_membership=owner_membership,
    )

    assert form.is_valid()
    saved_membership = form.save()

    target_membership.refresh_from_db()
    assert saved_membership.role == OrgRole.ADMIN
    assert target_membership.role == OrgRole.ADMIN


@pytest.mark.django_db
def test_organization_context_uses_org_slug_when_request_org_missing(rf) -> None:
    organization = Organization.objects.create(name="Fallback Org", slug="fallback-org")
    view = DummyOrganizationContextView()
    view.request = rf.get("/")
    view.kwargs = {"org_slug": organization.slug}

    assert view.get_organization() == organization
    assert str(organization) == "Fallback Org"


@pytest.mark.django_db
def test_organization_context_prefers_the_route_slug_over_request_org(rf) -> None:
    """A management route acts on its URL's organization, not the VIEW-AS org."""
    impersonated = Organization.objects.create(name="Impersonated", slug="impersonated")
    routed = Organization.objects.create(name="Routed", slug="routed")
    view = DummyOrganizationContextView()
    request = rf.get("/")
    request.org = impersonated
    view.request = request
    view.kwargs = {"org_slug": routed.slug}

    assert view.get_organization() == routed


def test_organization_context_requires_org_slug_or_request_org(rf) -> None:
    view = DummyOrganizationContextView()
    view.request = rf.get("/")
    view.kwargs = {}

    with pytest.raises(Http404, match="Organization not found"):
        view.get_organization()


@pytest.mark.django_db
def test_organization_context_superuser_has_no_acting_membership(rf) -> None:
    superuser = get_user_model().objects.create_superuser(
        username="orgs-superuser",
        email="orgs-superuser@example.com",
        password="secret123",
    )
    view = DummyOrganizationContextView()
    request = rf.get("/")
    request.user = superuser
    view.request = request
    view.kwargs = {"org_slug": "unused"}

    assert view.get_acting_membership() is None


@pytest.mark.django_db
def test_saas_org_create_rejects_non_slugifiable_name(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="invalid-builder",
        email="invalid-builder@example.com",
        password="secret123",
    )
    client.force_login(user)

    response = client.post("/orgs/new/", {"name": "!!!"})

    assert response.status_code == 200
    assert (
        "Enter a name that contains at least one letter or number."
        in response.content.decode()
    )
    assert not Organization.objects.filter(name="!!!").exists()


@pytest.mark.django_db
def test_member_list_requires_admin_role(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Northwind", slug="northwind")
    admin_user = get_user_model().objects.create_user(
        username="northwind-admin",
        email="northwind-admin@example.com",
        password="secret123",
    )
    member_user = get_user_model().objects.create_user(
        username="northwind-member",
        email="northwind-member@example.com",
        password="secret123",
    )
    admin_membership = OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    member_membership = OrganizationMembership.objects.create(
        user=member_user,
        organization=organization,
        role=OrgRole.MEMBER,
    )

    client.force_login(admin_user)
    admin_response = client.get(f"/orgs/{organization.slug}/members/")
    client.logout()

    client.force_login(member_user)
    member_response = client.get(f"/orgs/{organization.slug}/members/")

    assert admin_response.status_code == 200
    content = admin_response.content.decode()
    assert "Update role" in content
    visible = re.sub(r"<!--.*?-->", "", content, flags=re.DOTALL)
    assert visible.count('<main class="qs-main">') == 1
    main_start = visible.index('<main class="qs-main">')
    main_end = visible.index("</main>", main_start)
    forms = re.findall(r"<form\b[^>]*>.*?</form>", visible, re.DOTALL)
    for membership, username in (
        (admin_membership, admin_user.username),
        (member_membership, member_user.username),
    ):
        row_form = next(
            form
            for form in forms
            if f'name="membership_id" value="{membership.pk}"' in form
            and "<select" in form
        )
        role_select = re.search(r"<select\b[^>]*>", row_form)
        assert role_select is not None, membership.pk
        assert 'name="role"' in role_select.group(0)
        assert f'aria-label="Role for {username}"' in role_select.group(0)
        assert main_start < visible.index(row_form) < main_end
    assert member_response.status_code == 403


@pytest.mark.django_db
def test_member_list_renders_pending_invitations(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Northwind", slug="northwind")
    admin_user = get_user_model().objects.create_user(
        username="northwind-admin",
        email="northwind-admin@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    OrganizationInvitation.objects.create(
        organization=organization,
        email="invitee@example.com",
        role=OrgRole.MEMBER,
        invited_by=admin_user,
        expires_at=timezone.now() + timedelta(days=7),
    )
    client.force_login(admin_user)

    response = client.get(f"/orgs/{organization.slug}/members/")

    content = response.content.decode()
    assert response.status_code == 200
    assert "Pending invitations" in content
    assert "invitee@example.com" in content
    assert "Revoke invitation" in content


@pytest.mark.django_db
def test_invite_view_creates_invitation_and_dispatches_notification(
    client,
    settings,
    monkeypatch,
    django_capture_on_commit_callbacks,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Helios", slug="helios")
    admin_user = get_user_model().objects.create_user(
        username="helios-admin",
        email="helios-admin@example.com",
        password="secret123",
        first_name="Helios",
        last_name="Admin",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    captured_calls: list[dict[str, object]] = []

    def fake_sender(**kwargs: object) -> object:
        captured_calls.append(dict(kwargs))
        return SimpleNamespace()

    monkeypatch.setattr(
        org_views,
        "_load_invitation_notification_sender",
        lambda: fake_sender,
    )
    client.force_login(admin_user)

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(
            f"/orgs/{organization.slug}/members/invite/",
            {"email": "Invitee@Example.com", "role": OrgRole.ADMIN},
        )

    invitation = OrganizationInvitation.objects.get(organization=organization)
    assert response.status_code == 302
    assert response.headers["Location"] == f"/orgs/{organization.slug}/members/"
    assert invitation.email == "invitee@example.com"
    assert invitation.role == OrgRole.ADMIN
    assert len(captured_calls) == 1
    assert captured_calls[0]["template_key"] == "quickscale_orgs.invitation"
    assert captured_calls[0]["recipients"] == ["invitee@example.com"]
    assert captured_calls[0]["tags"] == ["auth"]
    assert captured_calls[0]["metadata"] == {"workflow": "org-invitation"}
    # Rule 50: the inviter link travels as the sender's about_users argument.
    assert captured_calls[0]["about_users"] == [admin_user]
    assert captured_calls[0]["context"] == {
        "organization_name": organization.name,
        "invitee_email": "invitee@example.com",
        "inviter_name": "Helios Admin",
        "role_display": "Admin",
        "accept_url": (
            f"http://testserver/orgs/invitations/{invitation.token}/accept/"
        ),
        "expires_at": invitation.expires_at.astimezone(timezone.UTC).isoformat(),
    }


@pytest.mark.django_db(transaction=True)
def test_rolled_back_invitation_sends_no_email(
    client,
    settings,
    monkeypatch,
) -> None:
    """Rule 21: an invitation email is sent only if the invitation commits."""
    from django.db import transaction

    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Helios", slug="helios")
    admin_user = get_user_model().objects.create_user(
        username="helios-rollback-admin",
        email="helios-rollback-admin@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    captured_calls: list[dict[str, object]] = []

    def fake_sender(**kwargs: object) -> object:
        captured_calls.append(dict(kwargs))
        return SimpleNamespace()

    monkeypatch.setattr(
        org_views,
        "_load_invitation_notification_sender",
        lambda: fake_sender,
    )
    client.force_login(admin_user)

    class _Rollback(Exception):
        pass

    with pytest.raises(_Rollback):
        with transaction.atomic():
            response = client.post(
                f"/orgs/{organization.slug}/members/invite/",
                {"email": "Invitee@Example.com", "role": OrgRole.ADMIN},
            )
            assert response.status_code == 302
            raise _Rollback

    assert captured_calls == [], (
        "a rolled-back invitation must not send the notification email"
    )
    assert not OrganizationInvitation.objects.filter(
        organization=organization
    ).exists(), "the rolled-back invitation row must not exist"

    # Positive control: the same request without a rollback dispatches once.
    response = client.post(
        f"/orgs/{organization.slug}/members/invite/",
        {"email": "Invitee@Example.com", "role": OrgRole.ADMIN},
    )
    assert response.status_code == 302
    assert len(captured_calls) == 1


@pytest.mark.django_db
def test_invite_view_rejects_existing_member_without_sending_notification(
    client,
    settings,
    monkeypatch,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Nova", slug="nova")
    admin_user = get_user_model().objects.create_user(
        username="nova-admin",
        email="nova-admin@example.com",
        password="secret123",
    )
    member_user = get_user_model().objects.create_user(
        username="nova-member",
        email="member@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    OrganizationMembership.objects.create(
        user=member_user,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    dispatched: list[dict[str, object]] = []

    monkeypatch.setattr(
        org_views,
        "_load_invitation_notification_sender",
        lambda: lambda **kwargs: dispatched.append(dict(kwargs)),
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/{organization.slug}/members/invite/",
        {"email": "MEMBER@example.com", "role": OrgRole.ADMIN},
    )

    assert response.status_code == 400
    assert OrganizationInvitation.objects.count() == 0
    assert dispatched == []
    assert "already belongs to a current member" in response.content.decode()


@pytest.mark.django_db
def test_invite_view_rejects_save_time_validation_without_sending_notification(
    client,
    settings,
    monkeypatch,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Pioneer", slug="pioneer")
    admin_user = get_user_model().objects.create_user(
        username="pioneer-admin",
        email="pioneer-admin@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    dispatched: list[dict[str, object]] = []

    monkeypatch.setattr(
        org_views,
        "_load_invitation_notification_sender",
        lambda: lambda **kwargs: dispatched.append(dict(kwargs)),
    )

    def rejecting_save(self: org_forms.InviteForm) -> OrganizationInvitation:
        raise ValidationError(
            {"email": ["This email already has a pending invitation."]}
        )

    monkeypatch.setattr(org_forms.InviteForm, "save", rejecting_save)
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/{organization.slug}/members/invite/",
        {"email": "invitee@example.com", "role": OrgRole.ADMIN},
    )

    assert response.status_code == 400
    assert OrganizationInvitation.objects.filter(organization=organization).count() == 0
    assert dispatched == []
    assert "already has a pending invitation" in response.content.decode()


@pytest.mark.django_db
def test_invitation_accept_view_redeems_matching_authenticated_user_and_clears_session(
    client,
    settings,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    inviter = get_user_model().objects.create_user(
        username="accept-inviter",
        email="accept-inviter@example.com",
        password="secret123",
    )
    invited_user = get_user_model().objects.create_user(
        username="accept-invitee",
        email="Invitee@Example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Aperture", slug="aperture")
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email="invitee@example.com",
        role=OrgRole.ADMIN,
        invited_by=inviter,
        expires_at=timezone.now() + timedelta(days=7),
    )
    client.force_login(invited_user)
    session = client.session
    session[PENDING_ORG_INVITATION_TOKEN_SESSION_KEY] = str(invitation.token)
    session.save()

    response = client.get(f"/orgs/invitations/{invitation.token}/accept/")

    invitation.refresh_from_db()
    membership = OrganizationMembership.objects.get(
        user=invited_user,
        organization=organization,
    )
    assert response.status_code == 302
    assert response.headers["Location"] == f"/orgs/{organization.slug}/"
    assert membership.role == OrgRole.ADMIN
    assert membership.invited_by == inviter
    assert invitation.accepted_at is not None
    assert PENDING_ORG_INVITATION_TOKEN_SESSION_KEY not in client.session


@pytest.mark.django_db
def test_invitation_accept_view_is_idempotent_for_existing_member_with_matching_email(
    client,
    settings,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    inviter = get_user_model().objects.create_user(
        username="idempotent-inviter",
        email="idempotent-inviter@example.com",
        password="secret123",
    )
    invited_user = get_user_model().objects.create_user(
        username="idempotent-invitee",
        email="invitee@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Atlas", slug="atlas")
    membership = OrganizationMembership.objects.create(
        user=invited_user,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email="INVITEE@example.com",
        role=OrgRole.ADMIN,
        invited_by=inviter,
        expires_at=timezone.now() + timedelta(days=7),
    )
    client.force_login(invited_user)
    session = client.session
    session[PENDING_ORG_INVITATION_TOKEN_SESSION_KEY] = str(invitation.token)
    session.save()

    response = client.get(f"/orgs/invitations/{invitation.token}/accept/")

    invitation.refresh_from_db()
    membership.refresh_from_db()
    assert response.status_code == 302
    assert response.headers["Location"] == f"/orgs/{organization.slug}/"
    assert (
        OrganizationMembership.objects.filter(
            user=invited_user,
            organization=organization,
        ).count()
        == 1
    )
    assert membership.role == OrgRole.MEMBER
    assert invitation.accepted_at is not None
    assert PENDING_ORG_INVITATION_TOKEN_SESSION_KEY not in client.session


@pytest.mark.django_db
def test_invitation_accept_view_redirects_anonymous_user_to_login_and_stores_session(
    client,
    settings,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    inviter = get_user_model().objects.create_user(
        username="anon-inviter",
        email="anon-inviter@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Beacon", slug="beacon")
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email="invitee@example.com",
        role=OrgRole.MEMBER,
        invited_by=inviter,
        expires_at=timezone.now() + timedelta(days=7),
    )

    response = client.get(f"/orgs/invitations/{invitation.token}/accept/")

    assert response.status_code == 302
    assert response.headers["Location"] == (
        f"{resolve_url(settings.LOGIN_URL)}"
        f"?next=/orgs/invitations/{invitation.token}/accept/"
    )
    assert client.session[PENDING_ORG_INVITATION_TOKEN_SESSION_KEY] == str(
        invitation.token
    )


@pytest.mark.django_db
def test_invitation_accept_view_rejects_authenticated_email_mismatch_and_clears_session(
    client,
    settings,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    inviter = get_user_model().objects.create_user(
        username="mismatch-inviter",
        email="mismatch-inviter@example.com",
        password="secret123",
    )
    invited_user = get_user_model().objects.create_user(
        username="mismatch-invitee",
        email="other@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Beacon", slug="beacon")
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email="invitee@example.com",
        role=OrgRole.MEMBER,
        invited_by=inviter,
        expires_at=timezone.now() + timedelta(days=7),
    )
    client.force_login(invited_user)
    session = client.session
    session[PENDING_ORG_INVITATION_TOKEN_SESSION_KEY] = str(invitation.token)
    session.save()

    response = client.get(f"/orgs/invitations/{invitation.token}/accept/")

    invitation.refresh_from_db()
    content = response.content.decode()
    assert response.status_code == 403
    assert not OrganizationMembership.objects.filter(
        user=invited_user,
        organization=organization,
    ).exists()
    assert invitation.accepted_at is None
    assert "Invitation email mismatch" in content
    assert "only be accepted by the invited email address" in content
    assert invited_user.email in content
    assert invitation.email in content
    assert PENDING_ORG_INVITATION_TOKEN_SESSION_KEY not in client.session


@pytest.mark.django_db
def test_invitation_accept_view_returns_410_and_clears_session_for_expired_invitation(
    client,
    settings,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    inviter = get_user_model().objects.create_user(
        username="expired-inviter",
        email="expired-inviter@example.com",
        password="secret123",
    )
    invited_user = get_user_model().objects.create_user(
        username="expired-invitee",
        email="expired-invitee@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Comet", slug="comet")
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email=invited_user.email,
        role=OrgRole.MEMBER,
        invited_by=inviter,
        expires_at=timezone.now() - timedelta(minutes=1),
    )
    client.force_login(invited_user)
    session = client.session
    session[PENDING_ORG_INVITATION_TOKEN_SESSION_KEY] = str(invitation.token)
    session.save()

    response = client.get(f"/orgs/invitations/{invitation.token}/accept/")

    invitation.refresh_from_db()
    content = response.content.decode()
    assert response.status_code == 410
    assert not OrganizationMembership.objects.filter(
        user=invited_user,
        organization=organization,
    ).exists()
    assert invitation.accepted_at is None
    assert "Invitation expired" in content
    assert "Ask an organization admin to send you a new invite" in content
    assert organization.name in content
    assert invitation.email in content
    assert PENDING_ORG_INVITATION_TOKEN_SESSION_KEY not in client.session


@pytest.mark.django_db
def test_invitation_accept_view_returns_410_and_clears_session_for_used_invitation(
    client,
    settings,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    inviter = get_user_model().objects.create_user(
        username="used-inviter",
        email="used-inviter@example.com",
        password="secret123",
    )
    invited_user = get_user_model().objects.create_user(
        username="used-invitee",
        email="used-invitee@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Delta", slug="delta")
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email=invited_user.email,
        role=OrgRole.MEMBER,
        invited_by=inviter,
        expires_at=timezone.now() + timedelta(days=7),
        accepted_at=timezone.now() - timedelta(minutes=1),
    )
    client.force_login(invited_user)
    session = client.session
    session[PENDING_ORG_INVITATION_TOKEN_SESSION_KEY] = str(invitation.token)
    session.save()

    response = client.get(f"/orgs/invitations/{invitation.token}/accept/")

    content = response.content.decode()
    assert response.status_code == 410
    assert not OrganizationMembership.objects.filter(
        user=invited_user,
        organization=organization,
    ).exists()
    assert "Invitation already used" in content
    assert "already been redeemed" in content
    assert organization.name in content
    assert PENDING_ORG_INVITATION_TOKEN_SESSION_KEY not in client.session


@pytest.mark.django_db
def test_invitation_accept_view_fails_closed_for_persisted_owner_invitation(
    client,
    settings,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    inviter = get_user_model().objects.create_user(
        username="owner-gap-inviter",
        email="owner-gap-inviter@example.com",
        password="secret123",
    )
    invited_user = get_user_model().objects.create_user(
        username="owner-gap-invitee",
        email="owner-gap-invitee@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Vertex", slug="vertex")
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email=invited_user.email,
        role=OrgRole.ADMIN,
        invited_by=inviter,
        expires_at=timezone.now() + timedelta(days=7),
    )
    OrganizationInvitation.objects.filter(pk=invitation.pk).update(role=OrgRole.OWNER)
    client.force_login(invited_user)
    session = client.session
    session[PENDING_ORG_INVITATION_TOKEN_SESSION_KEY] = str(invitation.token)
    session.save()

    response = client.get(f"/orgs/invitations/{invitation.token}/accept/")

    invitation.refresh_from_db()
    content = response.content.decode()
    assert response.status_code == 410
    assert not OrganizationMembership.objects.filter(
        user=invited_user,
        organization=organization,
    ).exists()
    assert invitation.accepted_at is None
    assert "Invitation unavailable" in content
    assert "owner invitations are not supported" in content
    assert (
        "Ask Vertex to send a new invitation to owner-gap-invitee@example.com "
        "for a supported role." in content
    )
    assert "to join as Owner" not in content
    assert PENDING_ORG_INVITATION_TOKEN_SESSION_KEY not in client.session


@pytest.mark.django_db
def test_invitation_accept_view_returns_404_and_clears_session_for_revoked_invitation(
    client,
    settings,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    inviter = get_user_model().objects.create_user(
        username="revoked-inviter",
        email="revoked-inviter@example.com",
        password="secret123",
    )
    invited_user = get_user_model().objects.create_user(
        username="revoked-invitee",
        email="revoked-invitee@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Echo", slug="echo")
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email=invited_user.email,
        role=OrgRole.MEMBER,
        invited_by=inviter,
        expires_at=timezone.now() + timedelta(days=7),
    )
    invitation_token = invitation.token
    invitation.delete()
    client.force_login(invited_user)
    session = client.session
    session[PENDING_ORG_INVITATION_TOKEN_SESSION_KEY] = str(invitation_token)
    session.save()

    response = client.get(f"/orgs/invitations/{invitation_token}/accept/")

    assert response.status_code == 404
    assert not OrganizationMembership.objects.filter(
        user=invited_user,
        organization=organization,
    ).exists()
    assert PENDING_ORG_INVITATION_TOKEN_SESSION_KEY not in client.session


@pytest.mark.django_db
def test_revoke_invitation_view_deletes_pending_invitation(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Summit", slug="summit")
    admin_user = get_user_model().objects.create_user(
        username="summit-admin",
        email="summit-admin@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email="invitee@example.com",
        role=OrgRole.MEMBER,
        invited_by=admin_user,
        expires_at=timezone.now() + timedelta(days=7),
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/{organization.slug}/members/invitations/{invitation.pk}/revoke/"
    )

    assert response.status_code == 302
    assert response.headers["Location"] == f"/orgs/{organization.slug}/members/"
    assert not OrganizationInvitation.objects.filter(pk=invitation.pk).exists()


@pytest.mark.django_db
def test_member_list_allows_superuser_without_membership(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Summit", slug="summit")
    owner = get_user_model().objects.create_user(
        username="summit-owner",
        email="summit-owner@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    superuser = get_user_model().objects.create_superuser(
        username="platform-owner",
        email="platform-owner@example.com",
        password="secret123",
    )
    client.force_login(superuser)

    response = client.get(f"/orgs/{organization.slug}/members/")

    assert response.status_code == 200
    assert "Update role" in response.content.decode()


@pytest.mark.django_db
def test_member_list_blocks_last_owner_demotion_but_allows_removal_when_sole_member(
    client, settings
) -> None:
    """Last-owner demotion is blocked (model-level invariant) but
    removal is now permitted when the owner is the sole member —
    nobody is stranded."""
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Orbit", slug="orbit")
    owner = get_user_model().objects.create_user(
        username="orbit-owner",
        email="orbit-owner@example.com",
        password="secret123",
    )
    membership = OrganizationMembership.objects.create(
        user=owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    client.force_login(owner)

    demote_response = client.post(
        f"/orgs/{organization.slug}/members/",
        {
            "action": "change-role",
            "membership_id": membership.pk,
            "role": OrgRole.ADMIN,
        },
    )

    # Demotion is blocked (last-owner invariant).
    assert demote_response.status_code == 400
    membership.refresh_from_db()
    assert membership.role == OrgRole.OWNER

    remove_response = client.post(
        f"/orgs/{organization.slug}/members/",
        {
            "action": "remove",
            "membership_id": membership.pk,
        },
    )

    # Removal succeeds — sole owner with no other members is not blocking.
    assert remove_response.status_code == 302
    assert not OrganizationMembership.objects.filter(pk=membership.pk).exists()


@pytest.mark.django_db
def test_member_list_blocks_last_owner_removal_when_other_members_exist(
    client, settings
) -> None:
    """Last-owner removal is blocked when other members would be
    stranded ownerless."""
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Vega", slug="vega")
    owner = get_user_model().objects.create_user(
        username="vega-owner",
        email="vega-owner@example.com",
        password="secret123",
    )
    other_member = get_user_model().objects.create_user(
        username="vega-member",
        email="vega-member@example.com",
        password="secret123",
    )
    owner_membership = OrganizationMembership.objects.create(
        user=owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    OrganizationMembership.objects.create(
        user=other_member,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    client.force_login(owner)

    remove_response = client.post(
        f"/orgs/{organization.slug}/members/",
        {
            "action": "remove",
            "membership_id": owner_membership.pk,
        },
    )

    assert remove_response.status_code == 400
    assert "You cannot remove the last owner" in remove_response.content.decode()
    assert OrganizationMembership.objects.filter(pk=owner_membership.pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("json_request", [False, True], ids=["html", "json"])
def test_admin_cannot_change_an_owner_role(client, settings, json_request) -> None:
    """An ADMIN's role change against an OWNER is refused on both surfaces."""
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Rigel", slug="rigel")
    admin_user = get_user_model().objects.create_user(
        username=f"rigel-admin-{json_request}",
        email=f"rigel-admin-{json_request}@example.com",
        password="secret123",
    )
    target_owner = get_user_model().objects.create_user(
        username=f"rigel-owner-{json_request}",
        email=f"rigel-owner-{json_request}@example.com",
        password="secret123",
    )
    other_owner = get_user_model().objects.create_user(
        username=f"rigel-other-{json_request}",
        email=f"rigel-other-{json_request}@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    target_membership = OrganizationMembership.objects.create(
        user=target_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    OrganizationMembership.objects.create(
        user=other_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    client.force_login(admin_user)

    if json_request:
        response = client.post(
            f"/orgs/api/{organization.slug}/members/{target_membership.pk}/role/",
            data=json.dumps({"role": OrgRole.MEMBER}),
            content_type="application/json",
        )
        assert response.status_code == 400
        assert response.json()["error"]["fields"] == {
            "role": [OrganizationMembership.OWNER_MUTATION_MESSAGE]
        }
    else:
        response = client.post(
            f"/orgs/{organization.slug}/members/",
            {
                "action": "change-role",
                "membership_id": target_membership.pk,
                "role": OrgRole.MEMBER,
            },
        )
        assert response.status_code == 400
        assert (
            OrganizationMembership.OWNER_MUTATION_MESSAGE in response.content.decode()
        )

    target_membership.refresh_from_db()
    assert target_membership.role == OrgRole.OWNER


@pytest.mark.django_db
@pytest.mark.parametrize("json_request", [False, True], ids=["html", "json"])
def test_admin_cannot_remove_an_owner(client, settings, json_request) -> None:
    """An ADMIN's removal of an OWNER is refused on both surfaces."""
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Saiph", slug="saiph")
    admin_user = get_user_model().objects.create_user(
        username=f"saiph-admin-{json_request}",
        email=f"saiph-admin-{json_request}@example.com",
        password="secret123",
    )
    target_owner = get_user_model().objects.create_user(
        username=f"saiph-owner-{json_request}",
        email=f"saiph-owner-{json_request}@example.com",
        password="secret123",
    )
    other_owner = get_user_model().objects.create_user(
        username=f"saiph-other-{json_request}",
        email=f"saiph-other-{json_request}@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    target_membership = OrganizationMembership.objects.create(
        user=target_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    OrganizationMembership.objects.create(
        user=other_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    client.force_login(admin_user)

    if json_request:
        response = client.post(
            f"/orgs/api/{organization.slug}/members/{target_membership.pk}/remove/",
            data=json.dumps({}),
            content_type="application/json",
        )
        assert response.status_code == 400
        assert response.json()["error"]["fields"] == {
            "non_field_errors": [OrganizationMembership.OWNER_MUTATION_MESSAGE]
        }
    else:
        response = client.post(
            f"/orgs/{organization.slug}/members/",
            {
                "action": "remove",
                "membership_id": target_membership.pk,
            },
        )
        assert response.status_code == 400
        assert (
            OrganizationMembership.OWNER_MUTATION_MESSAGE in response.content.decode()
        )

    assert OrganizationMembership.objects.filter(pk=target_membership.pk).exists()


@pytest.mark.django_db
def test_platform_operator_can_remove_an_owner(client, settings) -> None:
    """A platform operator keeps the cross-organization escape hatch."""
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Mizar", slug="mizar")
    target_owner = get_user_model().objects.create_user(
        username="mizar-owner",
        email="mizar-owner@example.com",
        password="secret123",
    )
    other_owner = get_user_model().objects.create_user(
        username="mizar-other-owner",
        email="mizar-other-owner@example.com",
        password="secret123",
    )
    target_membership = OrganizationMembership.objects.create(
        user=target_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    OrganizationMembership.objects.create(
        user=other_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    superuser = get_user_model().objects.create_superuser(
        username="mizar-operator",
        email="mizar-operator@example.com",
        password="secret123",
    )
    client.force_login(superuser)

    response = client.post(
        f"/orgs/{organization.slug}/members/",
        {
            "action": "remove",
            "membership_id": target_membership.pk,
        },
    )

    assert response.status_code == 302
    assert not OrganizationMembership.objects.filter(pk=target_membership.pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("json_request", [False, True], ids=["html", "json"])
def test_member_role_updates_translate_save_time_validation_errors(
    client,
    settings,
    monkeypatch,
    json_request,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Aster", slug="aster")
    acting_owner = get_user_model().objects.create_user(
        username=f"aster-acting-{json_request}",
        email=f"aster-acting-{json_request}@example.com",
        password="secret123",
    )
    target_owner = get_user_model().objects.create_user(
        username=f"aster-target-{json_request}",
        email=f"aster-target-{json_request}@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=acting_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    target_membership = OrganizationMembership.objects.create(
        user=target_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )

    def rejecting_save(self: org_forms.RoleChangeForm) -> OrganizationMembership:
        raise ValidationError(
            {"role": [OrganizationMembership.LAST_OWNER_DEMOTION_MESSAGE]}
        )

    monkeypatch.setattr(org_forms.RoleChangeForm, "save", rejecting_save)
    client.force_login(acting_owner)

    if json_request:
        response = client.post(
            f"/orgs/api/{organization.slug}/members/{target_membership.pk}/role/",
            data=json.dumps({"role": OrgRole.ADMIN}),
            content_type="application/json",
        )
        assert response.status_code == 400
        assert response.json() == {
            "error": {
                "code": "validation_error",
                "message": "Invalid input.",
                "fields": {
                    "role": [OrganizationMembership.LAST_OWNER_DEMOTION_MESSAGE]
                },
            }
        }
    else:
        response = client.post(
            f"/orgs/{organization.slug}/members/",
            {
                "action": "change-role",
                "membership_id": target_membership.pk,
                "role": OrgRole.ADMIN,
            },
        )
        assert response.status_code == 400
        assert (
            OrganizationMembership.LAST_OWNER_DEMOTION_MESSAGE
            in response.content.decode()
        )

    target_membership.refresh_from_db()
    assert target_membership.role == OrgRole.OWNER


@pytest.mark.django_db
def test_member_list_changes_role_and_redirects_on_success(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Helios", slug="helios")
    owner = get_user_model().objects.create_user(
        username="helios-owner",
        email="helios-owner@example.com",
        password="secret123",
    )
    member = get_user_model().objects.create_user(
        username="helios-member",
        email="helios-member@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    member_membership = OrganizationMembership.objects.create(
        user=member,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    client.force_login(owner)

    response = client.post(
        f"/orgs/{organization.slug}/members/",
        {
            "action": "change-role",
            "membership_id": member_membership.pk,
            "role": OrgRole.ADMIN,
        },
    )

    member_membership.refresh_from_db()
    assert response.status_code == 302
    assert response.headers["Location"] == f"/orgs/{organization.slug}/members/"
    assert member_membership.role == OrgRole.ADMIN


@pytest.mark.django_db
def test_member_list_removes_members_and_redirects_on_success(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Nova", slug="nova")
    admin_user = get_user_model().objects.create_user(
        username="nova-admin",
        email="nova-admin@example.com",
        password="secret123",
    )
    member_user = get_user_model().objects.create_user(
        username="nova-member",
        email="nova-member@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    membership = OrganizationMembership.objects.create(
        user=member_user,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/{organization.slug}/members/",
        {
            "action": "remove",
            "membership_id": membership.pk,
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"] == f"/orgs/{organization.slug}/members/"
    assert not OrganizationMembership.objects.filter(pk=membership.pk).exists()


@pytest.mark.django_db
def test_member_list_rejects_unknown_actions(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Quasar", slug="quasar")
    admin_user = get_user_model().objects.create_user(
        username="quasar-admin",
        email="quasar-admin@example.com",
        password="secret123",
    )
    membership = OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/{organization.slug}/members/",
        {
            "action": "archive",
            "membership_id": membership.pk,
        },
    )

    assert response.status_code == 400
    assert "Unknown member action." in response.content.decode()


@pytest.mark.django_db
def test_member_list_rejects_malformed_membership_id(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Nebula", slug="nebula")
    admin_user = get_user_model().objects.create_user(
        username="nebula-admin",
        email="nebula-admin@example.com",
        password="secret123",
    )
    membership = OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/{organization.slug}/members/",
        {
            "action": "remove",
            "membership_id": "not-a-number",
        },
    )

    assert response.status_code == 400
    assert "Invalid member selection." in response.content.decode()
    assert OrganizationMembership.objects.filter(pk=membership.pk).exists()


@pytest.mark.django_db
def test_member_list_rejects_oversized_numeric_membership_id(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Pulsar", slug="pulsar")
    admin_user = get_user_model().objects.create_user(
        username="pulsar-admin",
        email="pulsar-admin@example.com",
        password="secret123",
    )
    membership = OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/{organization.slug}/members/",
        {
            "action": "remove",
            "membership_id": "9" * 1000,
        },
    )

    assert response.status_code == 400
    assert "Invalid member selection." in response.content.decode()
    assert OrganizationMembership.objects.filter(pk=membership.pk).exists()


@pytest.mark.django_db
def test_member_list_rejects_negative_overflow_membership_id(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Zenith", slug="zenith")
    admin_user = get_user_model().objects.create_user(
        username="zenith-admin",
        email="zenith-admin@example.com",
        password="secret123",
    )
    membership = OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/{organization.slug}/members/",
        {
            "action": "remove",
            "membership_id": f"-{'9' * 1000}",
        },
    )

    assert response.status_code == 400
    assert "Invalid member selection." in response.content.decode()
    assert OrganizationMembership.objects.filter(pk=membership.pk).exists()


@pytest.mark.django_db
def test_member_list_blocks_second_owner_assignment_without_transfer(
    client, settings
) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Atlas", slug="atlas")
    owner = get_user_model().objects.create_user(
        username="atlas-owner",
        email="atlas-owner@example.com",
        password="secret123",
    )
    member = get_user_model().objects.create_user(
        username="atlas-member",
        email="atlas-member@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    member_membership = OrganizationMembership.objects.create(
        user=member,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    client.force_login(owner)

    response = client.post(
        f"/orgs/{organization.slug}/members/",
        {
            "action": "change-role",
            "membership_id": member_membership.pk,
            "role": OrgRole.OWNER,
        },
    )

    member_membership.refresh_from_db()
    assert response.status_code == 400
    assert member_membership.role == OrgRole.MEMBER


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("slug", "expected_error"),
    [
        ("!!!", "Enter a valid"),
        ("taken", "This slug is already in use."),
    ],
)
def test_org_settings_rejects_invalid_and_duplicate_slugs(
    client,
    settings,
    slug,
    expected_error,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Delta", slug="delta")
    Organization.objects.create(name="Taken", slug="taken")
    admin_user = get_user_model().objects.create_user(
        username="delta-admin",
        email="delta-admin@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/{organization.slug}/settings/",
        {"name": organization.name, "slug": slug},
    )

    organization.refresh_from_db()
    assert response.status_code == 200
    assert expected_error in response.content.decode()
    assert organization.slug == "delta"


@pytest.mark.django_db
def test_org_settings_requires_admin_and_updates_slug(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Beacon", slug="beacon")
    admin_user = get_user_model().objects.create_user(
        username="beacon-admin",
        email="beacon-admin@example.com",
        password="secret123",
    )
    member_user = get_user_model().objects.create_user(
        username="beacon-member",
        email="beacon-member@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    OrganizationMembership.objects.create(
        user=member_user,
        organization=organization,
        role=OrgRole.MEMBER,
    )

    client.force_login(member_user)
    forbidden_response = client.get(f"/orgs/{organization.slug}/settings/")
    client.logout()

    client.force_login(admin_user)
    update_response = client.post(
        f"/orgs/{organization.slug}/settings/",
        {"name": "Beacon Labs", "slug": "beacon-labs"},
    )

    organization.refresh_from_db()
    assert forbidden_response.status_code == 403
    assert update_response.status_code == 302
    assert update_response.headers["Location"] == "/orgs/beacon-labs/settings/"
    assert organization.name == "Beacon Labs"
    assert organization.slug == "beacon-labs"


@pytest.mark.django_db
@pytest.mark.parametrize("reserved_slug", ["api", "new"])
def test_org_settings_rejects_reserved_slugs(client, settings, reserved_slug) -> None:
    """Renaming an organization to a module URL slug is refused."""
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Beacon", slug="beacon")
    admin_user = get_user_model().objects.create_user(
        username="beacon-api-admin",
        email="beacon-api-admin@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/{organization.slug}/settings/",
        {"name": "Beacon", "slug": reserved_slug},
    )

    organization.refresh_from_db()
    assert response.status_code == 200
    assert "reserved for the module" in response.content.decode()
    assert organization.slug == "beacon"


@pytest.mark.django_db
# Both overrides ride the decorator: mutating the ``settings`` fixture while a
# decorator override is active leaks ROOT_URLCONF past the test (the fixture
# restores the decorator's holder after the decorator disabled it).
@override_settings(ROOT_URLCONF="tests.urls_pre_home", QS_ORGS_MODE="saas")
def test_saas_pre_home_root_redirects_to_org_index(client) -> None:
    user = get_user_model().objects.create_user(
        username="saas-owner",
        email="saas-owner@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Vertex", slug="vertex")
    OrganizationMembership.objects.create(
        user=user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    client.force_login(user)

    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"] == "/orgs/"


@pytest.mark.django_db
# Both overrides ride the decorator: mutating the ``settings`` fixture while a
# decorator override is active leaks ROOT_URLCONF past the test (the fixture
# restores the decorator's holder after the decorator disabled it).
@override_settings(ROOT_URLCONF="tests.urls_pre_home", QS_ORGS_MODE="solo")
def test_solo_pre_home_mount_keeps_project_root(client) -> None:
    user = get_user_model().objects.create_user(
        username="solo-owner",
        email="solo-owner@example.com",
        password="secret123",
    )
    client.force_login(user)

    response = client.get("/")

    assert response.status_code == 200
    assert "Organization dashboard" not in response.content.decode()
    assert resolve_url("quickscale_orgs:index") == "/orgs/"
    assert resolve_url("quickscale_orgs:detail", org_slug="acme") == "/orgs/acme/"
    assert Organization.objects.filter(
        is_personal=True,
        quickscale_orgs_memberships__user=user,
    ).exists()


@pytest.mark.django_db
def test_saas_org_api_create_requires_authentication(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"

    response = client.post(
        "/orgs/api/",
        data=json.dumps({"name": "Acme Labs"}),
        content_type="application/json",
    )

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "not_authenticated",
            "message": "Authentication required",
        }
    }


@pytest.mark.django_db
def test_saas_org_api_create_post_creates_org_and_returns_json(
    client, settings, monkeypatch
) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="api-builder",
        email="api-builder@example.com",
        password="secret123",
    )
    client.force_login(user)
    monkeypatch.setattr(
        org_views,
        "_billing_pricing_path",
        lambda organization: f"/orgs/{organization.slug}/billing/pricing/",
    )

    response = client.post(
        "/orgs/api/",
        data=json.dumps({"name": "Acme Labs"}),
        content_type="application/json",
    )

    organization = Organization.objects.get(slug="acme-labs")
    membership = OrganizationMembership.objects.get(
        user=user,
        organization=organization,
    )
    assert response.status_code == 201
    assert response.json() == {
        "organization": {
            "id": str(organization.id),
            "name": "Acme Labs",
            "slug": "acme-labs",
            "is_personal": False,
            "role": OrgRole.OWNER,
            "role_label": "Owner",
        },
        "next_url": "/orgs/acme-labs/billing/pricing/",
        "billing_pricing_url": "/orgs/acme-labs/billing/pricing/",
    }
    assert membership.role == OrgRole.OWNER
    assert organization.is_personal is False


@pytest.mark.django_db
def test_saas_org_api_create_falls_back_to_org_dashboard_without_billing(
    client, settings, monkeypatch
) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="api-fallback-builder",
        email="api-fallback-builder@example.com",
        password="secret123",
    )
    client.force_login(user)
    monkeypatch.setattr(org_views, "_billing_pricing_path", lambda organization: None)

    response = client.post(
        "/orgs/api/",
        data=json.dumps({"name": "Fallback Labs"}),
        content_type="application/json",
    )

    organization = Organization.objects.get(slug="fallback-labs")
    assert response.status_code == 201
    assert response.json()["next_url"] == f"/orgs/{organization.slug}/"
    assert response.json()["billing_pricing_url"] is None


@pytest.mark.django_db
def test_saas_org_api_list_returns_memberships(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="erin-api",
        email="erin-api@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Echo", slug="echo")
    OrganizationMembership.objects.create(
        user=user,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    client.force_login(user)

    response = client.get("/orgs/api/")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(organization.id),
            "name": "Echo",
            "slug": "echo",
            "is_personal": False,
            "role": OrgRole.MEMBER,
            "role_label": "Member",
        }
    ]


@pytest.mark.django_db
def test_saas_org_api_list_pages_deterministically_without_losing_memberships(
    client, settings
) -> None:
    """Pages are bounded, ordered, disjoint, and terminate with an empty page."""
    settings.QS_ORGS_MODE = "saas"
    settings.QS_ORGS_ORGANIZATIONS_PER_PAGE = 2
    user = get_user_model().objects.create_user(
        username="paginated-api",
        email="paginated-api@example.com",
        password="secret123",
    )
    organizations = [
        Organization.objects.create(name=name, slug=name.lower())
        for name in ("Echo", "Alpha", "Delta", "Charlie", "Bravo")
    ]
    for organization in organizations:
        OrganizationMembership.objects.create(
            user=user,
            organization=organization,
            role=OrgRole.MEMBER,
        )
    client.force_login(user)

    pages = [client.get("/orgs/api/", {"page": page}) for page in range(1, 5)]

    assert [response.status_code for response in pages] == [200, 200, 200, 200]
    page_names = [[entry["name"] for entry in response.json()] for response in pages]
    assert page_names == [
        ["Alpha", "Bravo"],
        ["Charlie", "Delta"],
        ["Echo"],
        [],
    ]
    page_slugs = [
        [entry["slug"] for entry in response.json()] for response in pages[:3]
    ]
    flattened = [slug for page in page_slugs for slug in page]
    assert len(flattened) == len(set(flattened)) == len(organizations)
    assert set(flattened) == {organization.slug for organization in organizations}


@pytest.mark.django_db
def test_saas_org_api_list_orders_equal_names_by_organization_id(
    client, settings
) -> None:
    """A name tie is broken by the organization id so page boundaries stay stable."""
    settings.QS_ORGS_MODE = "saas"
    settings.QS_ORGS_ORGANIZATIONS_PER_PAGE = 1
    user = get_user_model().objects.create_user(
        username="tiebreak-api",
        email="tiebreak-api@example.com",
        password="secret123",
    )
    organizations = [
        Organization.objects.create(name="Same Name", slug=f"same-name-{index}")
        for index in range(2)
    ]
    for organization in organizations:
        OrganizationMembership.objects.create(
            user=user,
            organization=organization,
            role=OrgRole.MEMBER,
        )
    client.force_login(user)

    first = client.get("/orgs/api/", {"page": 1}).json()
    second = client.get("/orgs/api/", {"page": 2}).json()

    expected_ids = [
        str(organization.id)
        for organization in sorted(
            organizations, key=lambda organization: organization.id
        )
    ]
    assert [first[0]["id"], second[0]["id"]] == expected_ids


@pytest.mark.django_db
def test_saas_org_api_list_ignores_a_client_page_size(client, settings) -> None:
    """The manifest-owned page size is the only size source (rule 9)."""
    settings.QS_ORGS_MODE = "saas"
    settings.QS_ORGS_ORGANIZATIONS_PER_PAGE = 2
    user = get_user_model().objects.create_user(
        username="page-size-api",
        email="page-size-api@example.com",
        password="secret123",
    )
    for index in range(3):
        organization = Organization.objects.create(
            name=f"Page Size {index}",
            slug=f"page-size-{index}",
        )
        OrganizationMembership.objects.create(
            user=user,
            organization=organization,
            role=OrgRole.MEMBER,
        )
    client.force_login(user)

    response = client.get("/orgs/api/", {"page": 1, "page_size": 100})

    assert response.status_code == 200
    assert len(response.json()) == 2


@pytest.mark.django_db
def test_saas_org_api_list_returns_empty_state_without_memberships(
    client, settings
) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="frank-api",
        email="frank-api@example.com",
        password="secret123",
    )
    client.force_login(user)

    response = client.get("/orgs/api/")

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.django_db
def test_saas_org_api_detail_returns_org_payload(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="harper-api",
        email="harper-api@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Harbor", slug="harbor")
    OrganizationMembership.objects.create(
        user=user,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    client.force_login(user)

    response = client.get(f"/orgs/api/{organization.slug}/")

    assert response.status_code == 200
    assert response.json() == {
        "organization": {
            "id": str(organization.id),
            "name": "Harbor",
            "slug": "harbor",
            "is_personal": False,
            "role": OrgRole.MEMBER,
            "role_label": "Member",
            "member_count": 1,
        },
        "actor": {
            "role": OrgRole.MEMBER,
            "is_owner_like": False,
        },
    }


@pytest.mark.django_db
def test_saas_org_api_detail_returns_403_for_non_member(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="harper-api-403",
        email="harper-api-403@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(name="Harbor", slug="harbor")
    client.force_login(user)

    response = client.get(f"/orgs/api/{organization.slug}/")

    assert response.status_code == 403


@pytest.mark.django_db
def test_org_api_members_returns_members_and_pending_invitations(
    client, settings
) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Northwind", slug="northwind")
    admin_user = get_user_model().objects.create_user(
        username="northwind-admin-api",
        email="northwind-admin-api@example.com",
        password="secret123",
    )
    member_user = get_user_model().objects.create_user(
        username="northwind-member-api",
        email="northwind-member-api@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    OrganizationMembership.objects.create(
        user=member_user,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email="invitee@example.com",
        role=OrgRole.MEMBER,
        invited_by=admin_user,
        expires_at=timezone.now() + timedelta(days=7),
    )
    client.force_login(admin_user)

    response = client.get(f"/orgs/api/{organization.slug}/members/")

    payload = response.json()
    member_payloads = {member["user"]["email"]: member for member in payload["members"]}
    assert response.status_code == 200
    assert payload["organization"] == {
        "id": str(organization.id),
        "name": organization.name,
        "slug": organization.slug,
        "is_personal": False,
    }
    assert payload["actor"] == {"role": OrgRole.ADMIN, "is_owner_like": False}
    assert set(member_payloads) == {
        admin_user.email,
        member_user.email,
    }
    assert member_payloads[admin_user.email]["role"] == OrgRole.ADMIN
    assert member_payloads[member_user.email]["role"] == OrgRole.MEMBER
    assert payload["pending_invitations"] == [
        {
            "id": str(invitation.pk),
            "email": "invitee@example.com",
            "role": OrgRole.MEMBER,
            "role_label": "Member",
            "expires_at": invitation.expires_at.astimezone(timezone.UTC).isoformat(),
        }
    ]
    assert payload["role_choices"] == [
        {"value": OrgRole.VIEWER, "label": "Viewer"},
        {"value": OrgRole.MEMBER, "label": "Member"},
        {"value": OrgRole.ADMIN, "label": "Admin"},
    ]


@pytest.mark.django_db
def test_org_api_invite_creates_invitation_and_dispatches_notification(
    client,
    settings,
    monkeypatch,
    django_capture_on_commit_callbacks,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Helios", slug="helios")
    admin_user = get_user_model().objects.create_user(
        username="helios-admin-api",
        email="helios-admin-api@example.com",
        password="secret123",
        first_name="Helios",
        last_name="Admin",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    captured_calls: list[dict[str, object]] = []

    def fake_sender(**kwargs: object) -> object:
        captured_calls.append(dict(kwargs))
        return SimpleNamespace()

    monkeypatch.setattr(
        org_views,
        "_load_invitation_notification_sender",
        lambda: fake_sender,
    )
    client.force_login(admin_user)

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(
            f"/orgs/api/{organization.slug}/members/invite/",
            data=json.dumps({"email": "Invitee@Example.com", "role": OrgRole.ADMIN}),
            content_type="application/json",
        )

    invitation = OrganizationInvitation.objects.get(organization=organization)
    assert response.status_code == 201
    assert response.json() == {
        "invitation": {
            "id": str(invitation.pk),
            "email": "invitee@example.com",
            "role": OrgRole.ADMIN,
            "role_label": "Admin",
            "expires_at": invitation.expires_at.astimezone(timezone.UTC).isoformat(),
        },
        "notification_status": "queued",
    }
    assert len(captured_calls) == 1
    assert captured_calls[0]["template_key"] == "quickscale_orgs.invitation"
    assert captured_calls[0]["recipients"] == ["invitee@example.com"]
    # Rule 50: the JSON invite path links the inviter the same way.
    assert captured_calls[0]["about_users"] == [admin_user]


@pytest.mark.django_db
def test_org_api_member_role_update_returns_json(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Helios", slug="helios")
    owner = get_user_model().objects.create_user(
        username="helios-owner-api",
        email="helios-owner-api@example.com",
        password="secret123",
    )
    member = get_user_model().objects.create_user(
        username="helios-member-api",
        email="helios-member-api@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    member_membership = OrganizationMembership.objects.create(
        user=member,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    client.force_login(owner)

    response = client.post(
        f"/orgs/api/{organization.slug}/members/{member_membership.pk}/role/",
        data=json.dumps({"role": OrgRole.ADMIN}),
        content_type="application/json",
    )

    member_membership.refresh_from_db()
    assert response.status_code == 200
    assert response.json()["member"]["id"] == member_membership.pk
    assert response.json()["member"]["role"] == OrgRole.ADMIN
    assert member_membership.role == OrgRole.ADMIN


@pytest.mark.django_db
def test_org_api_member_remove_returns_json(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Nova", slug="nova")
    admin_user = get_user_model().objects.create_user(
        username="nova-admin-api",
        email="nova-admin-api@example.com",
        password="secret123",
    )
    member_user = get_user_model().objects.create_user(
        username="nova-member-api",
        email="nova-member-api@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    membership = OrganizationMembership.objects.create(
        user=member_user,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/api/{organization.slug}/members/{membership.pk}/remove/",
        data=json.dumps({}),
        content_type="application/json",
    )

    assert response.status_code == 200
    assert response.json() == {"status": "removed", "member_id": membership.pk}
    assert not OrganizationMembership.objects.filter(pk=membership.pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("json_request", [False, True], ids=["html", "json"])
def test_member_removals_translate_delete_time_validation_errors(
    client,
    settings,
    monkeypatch,
    json_request,
) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Lyra", slug="lyra")
    acting_owner = get_user_model().objects.create_user(
        username=f"lyra-acting-{json_request}",
        email=f"lyra-acting-{json_request}@example.com",
        password="secret123",
    )
    target_owner = get_user_model().objects.create_user(
        username=f"lyra-target-{json_request}",
        email=f"lyra-target-{json_request}@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=acting_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    target_membership = OrganizationMembership.objects.create(
        user=target_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )

    def rejecting_delete(
        self: OrganizationMembership,
        *args: object,
        **kwargs: object,
    ) -> tuple[int, dict[str, int]]:
        del self, args, kwargs
        raise ValidationError(OrganizationMembership.LAST_OWNER_REMOVAL_MESSAGE)

    monkeypatch.setattr(OrganizationMembership, "delete", rejecting_delete)
    client.force_login(acting_owner)

    if json_request:
        response = client.post(
            f"/orgs/api/{organization.slug}/members/{target_membership.pk}/remove/",
            data=json.dumps({}),
            content_type="application/json",
        )
        assert response.status_code == 400
        assert response.json() == {
            "error": {
                "code": "validation_error",
                "message": "Invalid input.",
                "fields": {
                    "non_field_errors": [
                        OrganizationMembership.LAST_OWNER_REMOVAL_MESSAGE
                    ]
                },
            }
        }
    else:
        response = client.post(
            f"/orgs/{organization.slug}/members/",
            {
                "action": "remove",
                "membership_id": target_membership.pk,
            },
        )
        assert response.status_code == 400
        assert (
            OrganizationMembership.LAST_OWNER_REMOVAL_MESSAGE
            in response.content.decode()
        )

    assert OrganizationMembership.objects.filter(pk=target_membership.pk).exists()


@pytest.mark.django_db
def test_org_api_revoke_invitation_returns_json(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Summit", slug="summit")
    admin_user = get_user_model().objects.create_user(
        username="summit-admin-api",
        email="summit-admin-api@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email="invitee@example.com",
        role=OrgRole.MEMBER,
        invited_by=admin_user,
        expires_at=timezone.now() + timedelta(days=7),
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/api/{organization.slug}/members/invitations/{invitation.pk}/revoke/",
        data=json.dumps({}),
        content_type="application/json",
    )

    assert response.status_code == 200
    assert response.json() == {
        "status": "revoked",
        "invitation_id": str(invitation.pk),
    }
    assert not OrganizationInvitation.objects.filter(pk=invitation.pk).exists()


# ---------------------------------------------------------------------------
# bodyless JSON actions: absent body accepted, supplied body validated
# ---------------------------------------------------------------------------


def _bodyless_action_target(action: str, suffix: str) -> SimpleNamespace:
    """Create the admin, target and URL for a bodyless org JSON action."""
    organization = Organization.objects.create(
        name=f"Bodyless {suffix}", slug=f"bodyless-{suffix}"
    )
    admin_user = get_user_model().objects.create_user(
        username=f"bodyless-admin-{suffix}",
        email=f"bodyless-admin-{suffix}@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    if action == "member-remove":
        member_user = get_user_model().objects.create_user(
            username=f"bodyless-member-{suffix}",
            email=f"bodyless-member-{suffix}@example.com",
            password="secret123",
        )
        membership = OrganizationMembership.objects.create(
            user=member_user,
            organization=organization,
            role=OrgRole.MEMBER,
        )
        return SimpleNamespace(
            admin_user=admin_user,
            target_model=OrganizationMembership,
            target_pk=membership.pk,
            url=f"/orgs/api/{organization.slug}/members/{membership.pk}/remove/",
            expected_payload={"status": "removed", "member_id": membership.pk},
            view=org_views.OrgApiMemberRemoveView,
            org_slug=organization.slug,
            route_kwargs={"membership_id": membership.pk},
        )
    invitation = OrganizationInvitation.objects.create(
        organization=organization,
        email=f"bodyless-invitee-{suffix}@example.com",
        role=OrgRole.MEMBER,
        invited_by=admin_user,
        expires_at=timezone.now() + timedelta(days=7),
    )
    return SimpleNamespace(
        admin_user=admin_user,
        target_model=OrganizationInvitation,
        target_pk=invitation.pk,
        url=(
            f"/orgs/api/{organization.slug}/members/invitations/{invitation.pk}/revoke/"
        ),
        expected_payload={"status": "revoked", "invitation_id": str(invitation.pk)},
        view=org_views.OrgApiRevokeInvitationView,
        org_slug=organization.slug,
        route_kwargs={"invitation_id": invitation.pk},
    )


def _csrf_enforcing_client(user: Any) -> tuple[Client, str]:
    """Return a CSRF-enforcing client and a token matching its cookie."""
    token = get_random_string(64)
    client = Client(enforce_csrf_checks=True)
    client.force_login(user)
    client.cookies["csrftoken"] = token
    return client, token


def _dispatch_lengthless_action(
    rf: Any,
    target: Any,
    body: str,
    content_type: str,
) -> Any:
    """Run a bodyless action with the supplied bytes and no Content-Length.

    The raw WSGI request is built without the length header, as Gunicorn
    presents a chunked body: Django's own body stream is then empty and the
    supplied bytes stay on ``wsgi.input`` until the terminated stream is read.
    """
    base = rf.post(target.url, data=body, content_type=content_type)
    environ = base.META.copy()
    environ.pop("CONTENT_LENGTH", None)
    environ["wsgi.input"] = BytesIO(body.encode())
    environ["wsgi.input_terminated"] = True
    django_request = WSGIRequest(environ)
    django_request.user = target.admin_user
    django_request._dont_enforce_csrf_checks = True
    return target.view.as_view()(
        django_request,
        org_slug=target.org_slug,
        **target.route_kwargs,
    )


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["member-remove", "invitation-revoke"])
@pytest.mark.parametrize(
    ("content_type", "declared_type"),
    [
        ("", None),
        ("application/json", "application/json"),
        ("application/x-www-form-urlencoded", "application/x-www-form-urlencoded"),
    ],
    ids=["no-content-type", "json", "form"],
)
def test_org_api_bodyless_actions_accept_an_absent_body(
    client, settings, action, content_type, declared_type
) -> None:
    """An empty byte body is absent regardless of the declared media type."""
    settings.QS_ORGS_MODE = "saas"
    target = _bodyless_action_target(action, action.replace("-", ""))
    extra = {} if declared_type is None else {"CONTENT_TYPE": declared_type}

    client.force_login(target.admin_user)
    response = client.post(
        target.url,
        data=b"",
        content_type=content_type,
        **extra,
    )

    assert response.status_code == 200
    assert response.json() == target.expected_payload
    assert not target.target_model.objects.filter(pk=target.target_pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["member-remove", "invitation-revoke"])
@pytest.mark.parametrize(
    ("body", "content_type", "status_code", "error_code"),
    [
        (
            urlencode({"reason": "not json"}),
            "application/x-www-form-urlencoded",
            415,
            "unsupported_media_type",
        ),
        ("{", "application/json", 400, "parse_error"),
        ("   ", "application/json", 400, "parse_error"),
        ("null", "application/json", 400, "validation_error"),
        ("[]", "application/json", 400, "validation_error"),
        ('"text"', "application/json", 400, "validation_error"),
        ("1", "application/json", 400, "validation_error"),
    ],
    ids=["form", "malformed", "whitespace", "null", "array", "string", "number"],
)
def test_org_api_bodyless_actions_refuse_invalid_supplied_content(
    client, settings, action, body, content_type, status_code, error_code
) -> None:
    """Invalid supplied content is refused before the action mutates."""
    settings.QS_ORGS_MODE = "saas"
    target = _bodyless_action_target(action, action.replace("-", ""))

    client.force_login(target.admin_user)
    response = client.post(target.url, data=body, content_type=content_type)

    error = response.json()["error"]
    assert response.status_code == status_code
    assert error["code"] == error_code
    if error_code == "validation_error":
        assert error["fields"] == {"non_field_errors": ["JSON object payload expected"]}
    assert target.target_model.objects.filter(pk=target.target_pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["member-remove", "invitation-revoke"])
def test_org_api_bodyless_actions_authorize_before_content_checks(
    client, settings, action
) -> None:
    """An unauthorized caller gets its authorization answer before 415/400."""
    settings.QS_ORGS_MODE = "saas"
    target = _bodyless_action_target(action, action.replace("-", ""))
    outsider = get_user_model().objects.create_user(
        username=f"bodyless-outsider-{action}",
        email=f"bodyless-outsider-{action}@example.com",
        password="secret123",
    )

    client.force_login(outsider)
    response = client.post(
        target.url,
        data=urlencode({"reason": "not json"}),
        content_type="application/x-www-form-urlencoded",
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
    assert target.target_model.objects.filter(pk=target.target_pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["member-remove", "invitation-revoke"])
def test_org_api_bodyless_actions_require_a_session_before_content_checks(
    client, settings, action
) -> None:
    """An anonymous caller gets 401, not a content error, and nothing mutates."""
    settings.QS_ORGS_MODE = "saas"
    target = _bodyless_action_target(action, action.replace("-", ""))

    response = client.post(
        target.url,
        data=urlencode({"reason": "not json"}),
        content_type="application/x-www-form-urlencoded",
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"
    assert response["WWW-Authenticate"] == "Session"
    assert target.target_model.objects.filter(pk=target.target_pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["member-remove", "invitation-revoke"])
@pytest.mark.parametrize(
    ("body", "content_type", "status_code", "error_code"),
    [
        (
            urlencode({"reason": "not json"}),
            "application/x-www-form-urlencoded",
            415,
            "unsupported_media_type",
        ),
        ("{", "application/json", 400, "parse_error"),
    ],
    ids=["form", "malformed-json"],
)
def test_org_api_bodyless_actions_keep_role_denial_first_under_csrf(
    settings, action, body, content_type, status_code, error_code
) -> None:
    """With CSRF enforced, a non-member is denied before the body check."""
    settings.QS_ORGS_MODE = "saas"
    target = _bodyless_action_target(action, action.replace("-", ""))
    outsider = get_user_model().objects.create_user(
        username=f"bodyless-csrf-outsider-{action}",
        email=f"bodyless-csrf-outsider-{action}@example.com",
        password="secret123",
    )

    outsider_client, outsider_token = _csrf_enforcing_client(outsider)
    response = outsider_client.post(
        target.url,
        data=body,
        content_type=content_type,
        HTTP_X_CSRFTOKEN=outsider_token,
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
    assert target.target_model.objects.filter(pk=target.target_pk).exists()

    admin_client, admin_token = _csrf_enforcing_client(target.admin_user)
    admin_response = admin_client.post(
        target.url,
        data=body,
        content_type=content_type,
        HTTP_X_CSRFTOKEN=admin_token,
    )

    assert admin_response.status_code == status_code
    assert admin_response.json()["error"]["code"] == error_code
    assert target.target_model.objects.filter(pk=target.target_pk).exists()


@pytest.mark.django_db
def test_org_api_settings_keeps_parser_error_before_role_denial_under_csrf(
    settings,
) -> None:
    """Payload-consuming actions keep the parser error before the role gate."""
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Beacon CSRF", slug="beacon-csrf")
    outsider = get_user_model().objects.create_user(
        username="beacon-csrf-outsider",
        email="beacon-csrf-outsider@example.com",
        password="secret123",
    )

    client, token = _csrf_enforcing_client(outsider)
    response = client.post(
        f"/orgs/api/{organization.slug}/settings/",
        data=urlencode({"name": "Beacon Labs", "slug": "beacon-labs"}),
        content_type="application/x-www-form-urlencoded",
        HTTP_X_CSRFTOKEN=token,
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_media_type"
    organization.refresh_from_db()
    assert organization.name == "Beacon CSRF"


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["member-remove", "invitation-revoke"])
@pytest.mark.parametrize(
    ("body", "content_type", "status_code", "error_code"),
    [
        ("{", "application/json", 400, "parse_error"),
        (
            urlencode({"reason": "not json"}),
            "application/x-www-form-urlencoded",
            415,
            "unsupported_media_type",
        ),
    ],
    ids=["malformed-json", "form"],
)
def test_org_api_bodyless_actions_parse_a_lengthless_supplied_body(
    rf, settings, action, body, content_type, status_code, error_code
) -> None:
    """A supplied body is parsed even when Content-Length is absent."""
    settings.QS_ORGS_MODE = "saas"
    target = _bodyless_action_target(action, action.replace("-", ""))

    response = _dispatch_lengthless_action(rf, target, body, content_type)

    assert response.status_code == status_code
    assert response.data["error"]["code"] == error_code
    assert target.target_model.objects.filter(pk=target.target_pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["member-remove", "invitation-revoke"])
@override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=8, QS_ORGS_MODE="saas")
def test_org_api_bodyless_actions_share_the_error_shape_for_an_oversized_body(
    rf, action
) -> None:
    """An oversized supplied body gets the shared 413 envelope, not Django's page."""
    target = _bodyless_action_target(action, action.replace("-", ""))

    response = _dispatch_lengthless_action(
        rf,
        target,
        '{"reason": "oversized"}',
        "application/json",
    )
    response.render()

    assert response.status_code == 413
    assert json.loads(response.content) == {
        "error": {"code": "request_too_large", "message": "Request body too large."}
    }
    assert target.target_model.objects.filter(pk=target.target_pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["member-remove", "invitation-revoke"])
@override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=8, QS_ORGS_MODE="saas")
def test_org_api_bodyless_actions_share_the_error_shape_for_an_oversized_sized_body(
    client, action
) -> None:
    """A length-framed oversized body gets the same shared 413 envelope."""
    target = _bodyless_action_target(action, action.replace("-", ""))
    client.force_login(target.admin_user)

    response = client.post(
        target.url,
        data='{"reason": "oversized"}',
        content_type="application/json",
    )

    assert response.status_code == 413
    assert response.json() == {
        "error": {"code": "request_too_large", "message": "Request body too large."}
    }
    assert target.target_model.objects.filter(pk=target.target_pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["member-remove", "invitation-revoke"])
@override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=8, QS_ORGS_MODE="saas")
def test_org_api_bodyless_actions_share_the_oversized_error_under_csrf(
    action,
) -> None:
    """A CSRF-enforced oversized sized body uses the shared envelope."""
    target = _bodyless_action_target(action, action.replace("-", ""))
    admin_client, admin_token = _csrf_enforcing_client(target.admin_user)

    admin_response = admin_client.post(
        target.url,
        data='{"reason": "oversized"}',
        content_type="application/json",
        HTTP_X_CSRFTOKEN=admin_token,
    )

    assert admin_response.status_code == 413
    assert admin_response.json() == {
        "error": {"code": "request_too_large", "message": "Request body too large."}
    }
    assert target.target_model.objects.filter(pk=target.target_pk).exists()

    outsider = get_user_model().objects.create_user(
        username=f"bodyless-oversized-outsider-{action}",
        email=f"bodyless-oversized-outsider-{action}@example.com",
        password="secret123",
    )
    outsider_client, outsider_token = _csrf_enforcing_client(outsider)
    outsider_response = outsider_client.post(
        target.url,
        data='{"reason": "oversized"}',
        content_type="application/json",
        HTTP_X_CSRFTOKEN=outsider_token,
    )

    assert outsider_response.status_code == 403
    assert outsider_response.json()["error"]["code"] == "permission_denied"
    assert target.target_model.objects.filter(pk=target.target_pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["member-remove", "invitation-revoke"])
@pytest.mark.parametrize("framing", ["terminated", "sized", "csrf"])
@override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=8, QS_ORGS_MODE="saas")
def test_org_api_bodyless_actions_keep_unsupported_media_before_size(
    rf, client, action, framing
) -> None:
    """An oversized unsupported-media body keeps the 415 media answer."""
    target = _bodyless_action_target(action, action.replace("-", ""))
    body = urlencode({"reason": "oversized"})

    if framing == "terminated":
        response = _dispatch_lengthless_action(
            rf,
            target,
            body,
            "application/x-www-form-urlencoded",
        )
        response.render()
        payload = json.loads(response.content)
    elif framing == "csrf":
        csrf_client, token = _csrf_enforcing_client(target.admin_user)
        response = csrf_client.post(
            target.url,
            data=body,
            content_type="application/x-www-form-urlencoded",
            HTTP_X_CSRFTOKEN=token,
        )
        payload = response.json()
    else:
        client.force_login(target.admin_user)
        response = client.post(
            target.url,
            data=body,
            content_type="application/x-www-form-urlencoded",
        )
        payload = response.json()

    assert response.status_code == 415
    assert payload["error"]["code"] == "unsupported_media_type"
    assert target.target_model.objects.filter(pk=target.target_pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["member-remove", "invitation-revoke"])
def test_org_api_bodyless_actions_accept_a_lengthless_valid_object(
    rf, settings, action
) -> None:
    """A lengthless valid object still reaches the action and mutates."""
    settings.QS_ORGS_MODE = "saas"
    target = _bodyless_action_target(action, action.replace("-", ""))

    response = _dispatch_lengthless_action(
        rf,
        target,
        "{}",
        "application/json",
    )

    assert response.status_code == 200
    assert response.data == target.expected_payload
    assert not target.target_model.objects.filter(pk=target.target_pk).exists()


@pytest.mark.django_db
def test_org_api_settings_updates_slug_and_returns_json(client, settings) -> None:
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Beacon", slug="beacon")
    admin_user = get_user_model().objects.create_user(
        username="beacon-admin-api",
        email="beacon-admin-api@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/api/{organization.slug}/settings/",
        data=json.dumps({"name": "Beacon Labs", "slug": "beacon-labs"}),
        content_type="application/json",
    )

    organization.refresh_from_db()
    assert response.status_code == 200
    assert response.json() == {
        "organization": {
            "id": str(organization.id),
            "name": "Beacon Labs",
            "slug": "beacon-labs",
            "is_personal": False,
        }
    }
    assert organization.name == "Beacon Labs"
    assert organization.slug == "beacon-labs"


@pytest.mark.django_db
def test_org_api_settings_refuses_a_form_encoded_body(client, settings) -> None:
    """The composed JSON parser default refuses a form-encoded body with 415."""
    settings.QS_ORGS_MODE = "saas"
    organization = Organization.objects.create(name="Beacon Form", slug="beacon-form")
    admin_user = get_user_model().objects.create_user(
        username="beacon-form-admin",
        email="beacon-form-admin@example.com",
        password="secret123",
    )
    OrganizationMembership.objects.create(
        user=admin_user,
        organization=organization,
        role=OrgRole.ADMIN,
    )
    client.force_login(admin_user)

    response = client.post(
        f"/orgs/api/{organization.slug}/settings/",
        data=urlencode({"name": "Beacon Labs", "slug": "beacon-labs"}),
        content_type="application/x-www-form-urlencoded",
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_media_type"


@pytest.mark.django_db
def test_org_api_refuses_an_html_preference(client, settings) -> None:
    """An HTML-preferring client gets the one error shape, not a browser page."""
    settings.QS_ORGS_MODE = "saas"

    response = client.post(
        "/orgs/api/beacon/settings/",
        data=json.dumps({}),
        content_type="application/json",
        HTTP_ACCEPT="text/html",
    )

    assert response.status_code == 406
    assert response.json()["error"]["code"] == "not_acceptable"


# ---------------------------------------------------------------------------
# missing-slug vs unauthorized-slug parity on role-scoped OrgApi views
# ---------------------------------------------------------------------------


_MISSING_SLUG_403_RESPONSE = {
    "error": {"code": "permission_denied", "message": "Forbidden"}
}


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path",
    [
        # OrgApiDetailView (VIEWER): GET /orgs/api/<slug>/
        "/orgs/api/nonexistent-slug/",
        # OrgApiMembersView (ADMIN): GET /orgs/api/<slug>/members/
        "/orgs/api/nonexistent-slug/members/",
        # OrgApiSettingsView (ADMIN): POST /orgs/api/<slug>/settings/
        "/orgs/api/nonexistent-slug/settings/",
    ],
)
def test_org_api_missing_slug_returns_403_not_404(client, settings, path) -> None:
    """Missing org slug on role-scoped OrgApi endpoints returns 403 (no oracle).

    Previously returned 404, which created an org-slug existence oracle:
    missing slug -> 404, unauthorized access to existing org -> 403.
    Both now return 403, matching the HTML view's 403 gate.
    """
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="missing-slug-test",
        email="missing-slug@example.com",
        password="secret123",
    )
    client.force_login(user)

    if "settings" in path:
        response = client.post(
            path, data=json.dumps({}), content_type="application/json"
        )
    else:
        response = client.get(path)

    assert response.status_code == 403
    assert response.json() == _MISSING_SLUG_403_RESPONSE


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("org_slug", "path_pattern"),
    [
        # OrgApiDetailView (VIEWER)
        ("parity-org", "/orgs/api/{slug}/"),
        # OrgApiMembersView (ADMIN)
        ("parity-org", "/orgs/api/{slug}/members/"),
        # OrgApiSettingsView (ADMIN) — POST
        ("parity-org", "/orgs/api/{slug}/settings/"),
    ],
)
def test_org_api_unauthorized_slug_and_missing_slug_return_same_403(
    client, settings, org_slug, path_pattern
) -> None:
    """Unauthorized (non-member on existing org) and missing-slug return
    identical 403 responses — no way to distinguish them from the response."""
    settings.QS_ORGS_MODE = "saas"
    user = get_user_model().objects.create_user(
        username="parity-test-user",
        email="parity@example.com",
        password="secret123",
    )
    Organization.objects.create(name="ParityOrg", slug=org_slug)
    client.force_login(user)

    # Unauthorized: user exists but has no membership on the org
    if "settings" in path_pattern:
        unauthorized_response = client.post(
            path_pattern.format(slug=org_slug),
            data=json.dumps({}),
            content_type="application/json",
        )
    else:
        unauthorized_response = client.get(path_pattern.format(slug=org_slug))

    assert unauthorized_response.status_code == 403
    assert unauthorized_response.json() == _MISSING_SLUG_403_RESPONSE

    # Missing slug: same path, non-existent slug
    missing_path = path_pattern.format(slug="completely-unknown-slug")
    if "settings" in missing_path:
        missing_response = client.post(
            missing_path,
            data=json.dumps({}),
            content_type="application/json",
        )
    else:
        missing_response = client.get(missing_path)

    assert missing_response.status_code == 403
    assert missing_response.json() == _MISSING_SLUG_403_RESPONSE
