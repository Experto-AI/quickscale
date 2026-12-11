"""Admin contract tests for the QuickScale organizations module."""

import uuid
from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib import admin
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone

from quickscale_modules_orgs.admin import (
    OrganizationAdmin,
    OrganizationInvitationAdmin,
    OrganizationInvitationAdminForm,
    OrganizationMembershipAdmin,
    TenantModelAdmin,
    _default_org_for_platform_operator,
    _explicit_org_from_request,
    _org_db_context,
    _persist_org_to_session,
    _resolve_active_org_id,
)
from quickscale_modules_orgs._constants import (
    ACTIVE_ORG_SESSION_KEY,
    DEBUG_AS_ORG_SESSION_KEY,
)
from quickscale_modules_orgs.current_org import (
    get_current_org_id,
    org_scope,
    reset_current_org_id,
    set_current_org_id,
)
from quickscale_modules_orgs.models import (
    OrgRole,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
)


def test_organization_models_are_registered_in_admin() -> None:
    """The org models should be registered on the default admin site."""
    assert isinstance(admin.site._registry[Organization], OrganizationAdmin)
    assert isinstance(
        admin.site._registry[OrganizationMembership],
        OrganizationMembershipAdmin,
    )
    assert isinstance(
        admin.site._registry[OrganizationInvitation],
        OrganizationInvitationAdmin,
    )


def test_admin_columns_and_filters_match_phase_one_contract() -> None:
    """Admin list displays and filters should match the roadmap contract."""
    organization_admin = admin.site._registry[Organization]
    membership_admin = admin.site._registry[OrganizationMembership]
    invitation_admin = admin.site._registry[OrganizationInvitation]

    assert organization_admin.list_display == [
        "name",
        "slug",
        "is_personal",
        "created_at",
        "view_as_button",
    ]
    assert organization_admin.list_filter == ["is_personal"]

    assert membership_admin.list_display == [
        "user",
        "organization",
        "role",
        "joined_at",
    ]
    assert membership_admin.list_filter == ["role", "organization"]

    assert invitation_admin.list_display == [
        "email",
        "organization",
        "role",
        "expires_at",
        "accepted_at",
    ]
    assert invitation_admin.list_filter == ["organization"]


def test_org_scope_resolution_helpers_keep_the_admin_facade_bindings() -> None:
    """The scope split keeps every moved helper re-exported by ``admin``."""
    from quickscale_modules_orgs import _admin_scope
    from quickscale_modules_orgs import admin as admin_module

    for name in (
        "DEFAULT_ADMIN_ORG_NOTICE",
        "_admin_org_scope_denial_reason",
        "_clear_admin_session_org",
        "_default_org_for_platform_operator",
        "_explicit_org_from_request",
        "_explicit_org_selection",
        "_is_saas_mode",
        "_malformed_changelist_org_filter",
        "_org_db_context",
        "_persist_org_to_session",
        "_queue_org_selection_notice",
        "_resolve_active_org_id",
    ):
        assert getattr(admin_module, name) is getattr(_admin_scope, name), name


@pytest.mark.django_db
def test_invitation_admin_form_rejects_duplicate_active_email() -> None:
    """The admin form should surface shared duplicate active invite validation."""

    organization = Organization.objects.create(name="Atlas", slug="atlas")
    inviter = get_user_model().objects.create_user(
        username="atlas-owner",
        email="atlas-owner@example.com",
        password="secret123",
    )
    OrganizationInvitation.objects.create(
        organization=organization,
        email="invitee@example.com",
        role=OrgRole.ADMIN,
        invited_by=inviter,
        expires_at=timezone.now() + timezone.timedelta(days=1),
    )

    form = OrganizationInvitationAdminForm(
        data={
            "organization": str(organization.pk),
            "email": "INVITEE@example.com",
            "role": OrgRole.MEMBER,
            "invited_by": str(inviter.pk),
            "expires_at": (timezone.now() + timezone.timedelta(days=1)).strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
        }
    )

    assert not form.is_valid()
    assert form.errors["email"] == [
        OrganizationInvitation.DUPLICATE_ACTIVE_INVITATION_MESSAGE
    ]


@pytest.mark.django_db
def test_invitation_admin_form_save_revalidates_after_is_valid() -> None:
    """Admin saves should reject duplicates created after the form was validated."""

    organization = Organization.objects.create(name="Atlas", slug="atlas")
    inviter = get_user_model().objects.create_user(
        username="atlas-owner",
        email="atlas-owner@example.com",
        password="secret123",
    )
    form = OrganizationInvitationAdminForm(
        data={
            "organization": str(organization.pk),
            "email": "INVITEE@example.com",
            "role": OrgRole.MEMBER,
            "invited_by": str(inviter.pk),
            "expires_at": (timezone.now() + timezone.timedelta(days=1)).strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
        }
    )

    assert form.is_valid(), form.errors

    OrganizationInvitation.objects.create(
        organization=organization,
        email="invitee@example.com",
        role=OrgRole.ADMIN,
        invited_by=inviter,
        expires_at=timezone.now() + timezone.timedelta(days=1),
    )

    with pytest.raises(ValidationError) as exc_info:
        form.save()

    assert exc_info.value.message_dict == {
        "email": [OrganizationInvitation.DUPLICATE_ACTIVE_INVITATION_MESSAGE]
    }
    assert OrganizationInvitation.objects.count() == 1


@pytest.fixture
def test_tenant_model_tables() -> Iterator[None]:
    """Give the test-only tenant models tables for the length of one test.

    ``test_models`` registers ``ConcreteTenantResource`` and ``ForwardFKChild``
    on the orgs app to exercise ``TenantManager``; deleting an ``Organization``
    makes Django's collector traverse every reverse relation, so the collector
    reaches those models even though the test creates no rows.  The surrogate
    tables keep the deletion path usable and stay empty.
    """
    from django.apps import apps
    from django.db import connection

    models = []
    for label in ("ConcreteTenantResource", "ForwardFKChild"):
        try:
            models.append(apps.get_model("quickscale_orgs", label))
        except LookupError:
            continue
    if not models:
        yield
        return

    with connection.schema_editor() as schema_editor:
        for model in models:
            schema_editor.create_model(model)
    try:
        yield
    finally:
        with connection.schema_editor() as schema_editor:
            for model in reversed(models):
                schema_editor.delete_model(model)


@pytest.mark.django_db
@pytest.mark.parametrize("delete_kind", ["instance", "queryset"])
@pytest.mark.usefixtures("test_tenant_model_tables")
def test_admin_deletes_an_organization_with_a_sole_owner_and_another_member(
    admin_client: Client,
    delete_kind: str,
) -> None:
    """The documented admin delete removes the org instead of blocking itself.

    The cascaded membership rows belong to the organization being deleted, so
    the last-owner receiver must exempt them.  Both admin deletion paths are
    covered: the change form deletes one instance, and the delete-selected
    action deletes through a queryset.
    """
    owner = get_user_model().objects.create_user(
        username=f"org-delete-owner-{delete_kind}",
        email=f"org-delete-owner-{delete_kind}@example.com",
        password="secret123",
    )
    member = get_user_model().objects.create_user(
        username=f"org-delete-member-{delete_kind}",
        email=f"org-delete-member-{delete_kind}@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(
        name=f"Admin Delete {delete_kind}",
        slug=f"admin-delete-{delete_kind}",
    )
    OrganizationMembership.objects.create(
        user=owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    OrganizationMembership.objects.create(
        user=member,
        organization=organization,
        role=OrgRole.MEMBER,
    )
    if delete_kind == "instance":
        response = admin_client.post(
            reverse(
                "admin:quickscale_orgs_organization_delete",
                args=[organization.pk],
            ),
            {"post": "yes"},
        )
    else:
        response = admin_client.post(
            reverse("admin:quickscale_orgs_organization_changelist"),
            {
                "action": "delete_selected",
                "_selected_action": [str(organization.pk)],
                "post": "yes",
            },
        )

    assert response.status_code == 302
    assert not Organization.objects.filter(pk=organization.pk).exists()
    assert not OrganizationMembership.objects.filter(
        organization_id=organization.pk
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_admin_bulk_delete_of_co_owners_is_refused_and_rolled_back(
    admin_client: Client,
) -> None:
    """The admin's delete-selected action cannot strand an organization's members."""
    first_owner = get_user_model().objects.create_user(
        username="bulk-admin-first-owner",
        email="bulk-admin-first-owner@example.com",
        password="secret123",
    )
    second_owner = get_user_model().objects.create_user(
        username="bulk-admin-second-owner",
        email="bulk-admin-second-owner@example.com",
        password="secret123",
    )
    member = get_user_model().objects.create_user(
        username="bulk-admin-member",
        email="bulk-admin-member@example.com",
        password="secret123",
    )
    organization = Organization.objects.create(
        name="Bulk Admin",
        slug="bulk-admin",
    )
    first_membership = OrganizationMembership.objects.create(
        user=first_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    second_membership = OrganizationMembership.objects.create(
        user=second_owner,
        organization=organization,
        role=OrgRole.OWNER,
    )
    OrganizationMembership.objects.create(
        user=member,
        organization=organization,
        role=OrgRole.MEMBER,
    )

    with pytest.raises(ValidationError):
        admin_client.post(
            reverse("admin:quickscale_orgs_organizationmembership_changelist"),
            {
                "action": "delete_selected",
                "_selected_action": [
                    str(first_membership.pk),
                    str(second_membership.pk),
                ],
                "post": "yes",
            },
        )

    assert (
        OrganizationMembership.objects.filter(
            organization=organization,
            role=OrgRole.OWNER,
        ).count()
        == 2
    )
    assert (
        OrganizationMembership.objects.filter(
            organization=organization,
            role=OrgRole.MEMBER,
        ).count()
        == 1
    )


# ---------------------------------------------------------------------------
# TenantModelAdmin helper tests
# ---------------------------------------------------------------------------
# These tests exercise the org-resolving helper functions and the
# TenantModelAdmin base class that generalises the per-org admin pattern
# social/admin.py already proves works under RLS.
#
# The orgs test settings include quickscale_modules_social in INSTALLED_APPS,
# so tenant-scoped models such as SocialLink are available for end-to-end
# admin queryset integration tests.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Helpers for test request fixtures
# ---------------------------------------------------------------------------


def _request_with_session(
    rf: RequestFactory,
    **session_data: object,
) -> Any:
    """Build a request with a dict-based ``session`` attribute."""
    request = rf.get("/admin/")
    request.session = {}  # type: ignore[assignment]
    for key, value in session_data.items():
        request.session[key] = value
    return request


def _actor(*, superuser: bool, user_id: int = 1) -> Any:
    """Build a minimal request actor for the authorization branches."""
    return type(
        "FakeUser",
        (),
        {
            "is_superuser": superuser,
            "is_authenticated": True,
            "pk": user_id,
        },
    )()


def _create_non_operator(username: str) -> Any:
    """Create a real non-superuser account for membership checks."""
    return get_user_model().objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password="secret123",
    )


def _add_membership(
    user: Any,
    organization: Organization,
    role: OrgRole = OrgRole.MEMBER,
) -> OrganizationMembership:
    """Give *user* a membership in *organization*."""
    return OrganizationMembership.objects.create(
        user=user,
        organization=organization,
        role=role,
    )


# ---------------------------------------------------------------------------
# _explicit_org_from_request
# ---------------------------------------------------------------------------


class TestExplicitOrgFromRequest:
    """Unit tests for ``_explicit_org_from_request``."""

    def test_from_post(self, rf: RequestFactory, org: Organization) -> None:
        """A posted ``organization`` field should be detected."""
        request = rf.post("/admin/", {"organization": str(org.pk)})
        result = _explicit_org_from_request(request)
        assert result == org.pk

    def test_from_get_filter(self, rf: RequestFactory, org: Organization) -> None:
        """A GET ``organization__id__exact`` param should be detected."""
        request = rf.get("/admin/", {"organization__id__exact": str(org.pk)})
        result = _explicit_org_from_request(request)
        assert result == org.pk

    def test_prefers_post_over_get(
        self, rf: RequestFactory, org_a: Organization, org_b: Organization
    ) -> None:
        """POST takes priority when both sources carry an org UUID."""
        request = rf.post(
            "/admin/",
            {"organization": str(org_a.pk)},
            QUERY_STRING=f"organization__id__exact={org_b.pk}",
        )
        result = _explicit_org_from_request(request)
        assert result == org_a.pk

    def test_returns_none_when_both_missing(self, rf: RequestFactory) -> None:
        """No explicit selection anywhere yields ``None``."""
        request = rf.get("/admin/")
        assert _explicit_org_from_request(request) is None

    def test_returns_none_for_invalid_uuid(self, rf: RequestFactory) -> None:
        """An invalid UUID in POST or GET is silently skipped."""
        request = rf.post("/admin/", {"organization": "not-a-uuid"})
        assert _explicit_org_from_request(request) is None


# ---------------------------------------------------------------------------
# _persist_org_to_session
# ---------------------------------------------------------------------------


class TestPersistOrgToSession:
    """Unit tests for ``_persist_org_to_session``."""

    def test_sets_key(self, rf: RequestFactory, org: Organization) -> None:
        """After persisting, the session should contain the org UUID."""
        request = _request_with_session(rf)
        _persist_org_to_session(request, org.pk)
        assert request.session[ACTIVE_ORG_SESSION_KEY] == str(org.pk)

    def test_does_not_raise_on_no_session(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """Persisting without a session attribute should silently succeed."""
        request = rf.get("/admin/")
        _persist_org_to_session(request, org.pk)


# ---------------------------------------------------------------------------
# _resolve_active_org_id
# ---------------------------------------------------------------------------


class TestResolveActiveOrgId:
    """Unit tests for ``_resolve_active_org_id``."""

    def test_uses_explicit_post_first(
        self, rf: RequestFactory, org_a: Organization, org_b: Organization
    ) -> None:
        """Explicit POST takes priority over session."""
        request = rf.post(
            "/admin/",
            {"organization": str(org_a.pk)},
        )
        request.session = {ACTIVE_ORG_SESSION_KEY: str(org_b.pk)}  # type: ignore[assignment]
        request.user = _actor(superuser=True)
        result = _resolve_active_org_id(request)
        assert result == org_a.pk

    def test_uses_explicit_get_filter_first(
        self, rf: RequestFactory, org_a: Organization, org_b: Organization
    ) -> None:
        """Explicit GET filter takes priority over session."""
        request = rf.get(
            "/admin/",
            {"organization__id__exact": str(org_a.pk)},
        )
        request.session = {ACTIVE_ORG_SESSION_KEY: str(org_b.pk)}  # type: ignore[assignment]
        request.user = _actor(superuser=True)
        result = _resolve_active_org_id(request)
        assert result == org_a.pk

    def test_falls_back_to_session(self, rf: RequestFactory, org: Organization) -> None:
        """Session value is used when no explicit selection is present."""
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org.pk)})
        request.user = _actor(superuser=True)
        result = _resolve_active_org_id(request)
        assert result == org.pk

    def test_returns_none_when_both_missing(self, rf: RequestFactory) -> None:
        """Fail-closed: no org at all yields ``None``."""
        request = _request_with_session(rf)
        assert _resolve_active_org_id(request) is None

    def test_returns_none_when_session_has_invalid_uuid(
        self, rf: RequestFactory
    ) -> None:
        """Invalid UUID in session produces ``None``."""
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: "bad-uuid"})
        request.user = _actor(superuser=True)
        assert _resolve_active_org_id(request) is None

    def test_explicit_selection_persists_to_session(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """When an explicit selection is found, it is persisted to the session."""
        request = rf.post(
            "/admin/",
            {"organization": str(org.pk)},
        )
        request.session = {}  # type: ignore[assignment]
        request.user = _actor(superuser=True)
        _resolve_active_org_id(request)
        assert request.session.get(ACTIVE_ORG_SESSION_KEY) == str(org.pk)

    # ------------------------------------------------------------------
    # VIEW-AS priority over session
    # ------------------------------------------------------------------

    def test_view_as_takes_priority_over_session(
        self, rf: RequestFactory, org_a: Organization, org_b: Organization
    ) -> None:
        """VIEW-AS debug session takes priority over regular session."""
        request = rf.get("/admin/")
        request.session = {
            ACTIVE_ORG_SESSION_KEY: str(org_b.pk),
            DEBUG_AS_ORG_SESSION_KEY: str(org_a.pk),
        }  # type: ignore[assignment]
        # The request needs a user attribute for the superuser check.
        request.user = type("FakeUser", (), {"is_superuser": True})()
        result = _resolve_active_org_id(request)
        assert result == org_a.pk

    def test_view_as_ignored_for_non_superuser(
        self, rf: RequestFactory, org_a: Organization, org_b: Organization
    ) -> None:
        """VIEW-AS debug session is ignored for non-superusers."""
        request = rf.get("/admin/")
        request.session = {
            ACTIVE_ORG_SESSION_KEY: str(org_b.pk),
            DEBUG_AS_ORG_SESSION_KEY: str(org_a.pk),
        }  # type: ignore[assignment]
        user = _create_non_operator("view-as-fallthrough")
        _add_membership(user, org_b)
        request.user = user
        result = _resolve_active_org_id(request)
        # Should fall through to the authorized session persistence.
        assert result == org_b.pk

    def test_view_as_ignored_when_not_set(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """When VIEW-AS is not active, falls through to other sources."""
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org.pk)})
        request.user = _actor(superuser=True)
        result = _resolve_active_org_id(request)
        assert result == org.pk


# ---------------------------------------------------------------------------
# Authorized admin org selector
# ---------------------------------------------------------------------------


class TestAuthorizedAdminOrgScope:
    """Explicit and retained admin scope pass one authorized selector."""

    def test_member_explicit_selection_is_allowed_outside_saas(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A non-operator member may select their own organization outside SaaS."""
        user = _create_non_operator("member-explicit")
        _add_membership(user, org)
        request = rf.post("/admin/", {"organization": str(org.pk)})
        request.session = {}  # type: ignore[assignment]
        request.user = user

        assert _resolve_active_org_id(request) == org.pk
        assert request.session[ACTIVE_ORG_SESSION_KEY] == str(org.pk)

    def test_non_member_explicit_selection_is_denied_outside_saas(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A non-operator without membership is refused outside SaaS."""
        user = _create_non_operator("non-member-explicit")
        request = rf.post("/admin/", {"organization": str(org.pk)})
        request.session = {}  # type: ignore[assignment]
        request.user = user

        assert _resolve_active_org_id(request) is None
        assert ACTIVE_ORG_SESSION_KEY not in request.session

    def test_member_session_scope_is_allowed_outside_saas(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A retained selection is re-authorized for a member outside SaaS."""
        user = _create_non_operator("member-session")
        _add_membership(user, org)
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org.pk)})
        request.user = user

        assert _resolve_active_org_id(request) == org.pk
        assert request.session[ACTIVE_ORG_SESSION_KEY] == str(org.pk)

    def test_non_member_session_scope_is_cleared_outside_saas(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A stale retained selection is cleared for a non-member."""
        user = _create_non_operator("non-member-session")
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org.pk)})
        request.user = user

        assert _resolve_active_org_id(request) is None
        assert ACTIVE_ORG_SESSION_KEY not in request.session

    @override_settings(QS_ORGS_MODE="saas")
    def test_saas_non_operator_member_selection_is_denied(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """SaaS is owner-only even when the non-operator is a member."""
        user = _create_non_operator("saas-member-explicit")
        _add_membership(user, org)
        request = rf.post("/admin/", {"organization": str(org.pk)})
        request.session = {}  # type: ignore[assignment]
        request.user = user

        assert _resolve_active_org_id(request) is None
        assert ACTIVE_ORG_SESSION_KEY not in request.session

    @override_settings(QS_ORGS_MODE="saas")
    def test_saas_non_operator_session_scope_is_preserved_for_the_tenant(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A SaaS denial leaves the tenant-facing workspace selection intact."""
        user = _create_non_operator("saas-member-session")
        _add_membership(user, org)
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org.pk)})
        request.user = user

        assert _resolve_active_org_id(request) is None
        assert request.session[ACTIVE_ORG_SESSION_KEY] == str(org.pk)

    def test_refused_foreign_selection_preserves_a_valid_prior_scope(
        self, rf: RequestFactory, org_a: Organization, org_b: Organization
    ) -> None:
        """A denied explicit selection does not replace the retained scope."""
        user = _create_non_operator("prior-scope")
        _add_membership(user, org_a)
        request = rf.post("/admin/", {"organization": str(org_b.pk)})
        request.session = {ACTIVE_ORG_SESSION_KEY: str(org_a.pk)}  # type: ignore[assignment]
        request.user = user

        assert _resolve_active_org_id(request) is None
        assert request.session[ACTIVE_ORG_SESSION_KEY] == str(org_a.pk)
        # A later request with no explicit selection still resolves org A.
        follow_up = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org_a.pk)})
        follow_up.user = user
        assert _resolve_active_org_id(follow_up) == org_a.pk

    def test_malformed_explicit_selection_is_denied_not_fallen_back(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A present malformed selection is refused instead of using a fallback."""
        user = _create_non_operator("malformed-explicit")
        _add_membership(user, org)
        request = rf.post("/admin/", {"organization": "not-a-uuid"})
        request.session = {ACTIVE_ORG_SESSION_KEY: str(org.pk)}  # type: ignore[assignment]
        request.user = user

        with patch("quickscale_modules_orgs.admin.logger") as mock_logger:
            assert _resolve_active_org_id(request) is None

        assert request.session[ACTIVE_ORG_SESSION_KEY] == str(org.pk)
        mock_logger.warning.assert_called_once()
        _, kwargs = mock_logger.warning.call_args
        assert kwargs["extra"]["reason"] == "malformed-selection"
        assert "not-a-uuid" not in str(mock_logger.warning.call_args)

    def test_blank_explicit_selection_is_denied_not_fallen_back(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A present blank selection is refused instead of using a fallback."""
        user = _create_non_operator("blank-explicit")
        _add_membership(user, org)
        request = rf.post("/admin/", {"organization": ""})
        request.session = {ACTIVE_ORG_SESSION_KEY: str(org.pk)}  # type: ignore[assignment]
        request.user = user

        with patch("quickscale_modules_orgs.admin.logger") as mock_logger:
            assert _resolve_active_org_id(request) is None

        assert request.session[ACTIVE_ORG_SESSION_KEY] == str(org.pk)
        mock_logger.warning.assert_called_once()
        _, kwargs = mock_logger.warning.call_args
        assert kwargs["extra"]["reason"] == "malformed-selection"

    def test_blank_retained_selection_is_denied_and_logged(
        self, rf: RequestFactory
    ) -> None:
        """A present blank retained value is cleared and denied with a record."""
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: ""})
        request.user = _actor(superuser=True)

        with patch("quickscale_modules_orgs.admin.logger") as mock_logger:
            assert _resolve_active_org_id(request) is None

        assert ACTIVE_ORG_SESSION_KEY not in request.session
        mock_logger.warning.assert_called_once()
        _, kwargs = mock_logger.warning.call_args
        assert kwargs["extra"]["reason"] == "malformed-selection"

    def test_malformed_retained_selection_is_denied_and_logged(
        self, rf: RequestFactory
    ) -> None:
        """A malformed retained selection is cleared and denied with a record."""
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: "bad-uuid"})
        request.user = _actor(superuser=True)

        with patch("quickscale_modules_orgs.admin.logger") as mock_logger:
            assert _resolve_active_org_id(request) is None

        assert ACTIVE_ORG_SESSION_KEY not in request.session
        mock_logger.warning.assert_called_once()
        _, kwargs = mock_logger.warning.call_args
        assert kwargs["extra"]["reason"] == "malformed-selection"

    def test_nonexistent_explicit_selection_is_denied_without_replacing_the_session(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A deleted organization's UUID is not persisted or logged as a switch."""
        missing = uuid.uuid4()
        request = rf.post("/admin/", {"organization": str(missing)})
        request.session = {ACTIVE_ORG_SESSION_KEY: str(org.pk)}  # type: ignore[assignment]
        request.user = _actor(superuser=True)

        with patch("quickscale_modules_orgs.admin.logger") as mock_logger:
            assert _resolve_active_org_id(request) is None

        assert request.session[ACTIVE_ORG_SESSION_KEY] == str(org.pk)
        mock_logger.warning.assert_called_once()
        _, kwargs = mock_logger.warning.call_args
        assert kwargs["extra"] == {
            "actor_id": 1,
            "organization_id": str(missing),
            "organization_name": None,
            "organization_slug": None,
            "organization_ref": str(missing)[:18],
            "path": "/admin/",
            "reason": "organization-not-found",
        }
        mock_logger.info.assert_not_called()

    def test_successful_switch_is_logged_with_actor_org_and_path(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A successful explicit switch records actor, organization and path."""
        request = rf.post("/admin/", {"organization": str(org.pk)})
        request.session = {}  # type: ignore[assignment]
        request.user = _actor(superuser=True, user_id=41)

        with patch("quickscale_modules_orgs.admin.logger") as mock_logger:
            assert _resolve_active_org_id(request) == org.pk

        mock_logger.info.assert_called_once()
        _, kwargs = mock_logger.info.call_args
        assert kwargs["extra"] == {
            "actor_id": 41,
            "organization_id": str(org.pk),
            "organization_name": org.name,
            "organization_slug": org.slug,
            "organization_ref": str(org.pk)[:18],
            "path": "/admin/",
        }

    def test_unauthenticated_actor_is_denied(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """An unauthenticated actor cannot select a scope."""
        request = rf.post("/admin/", {"organization": str(org.pk)})
        request.session = {}  # type: ignore[assignment]
        request.user = type(
            "Anonymous",
            (),
            {"is_superuser": False, "is_authenticated": False, "pk": None},
        )()

        assert _resolve_active_org_id(request) is None

    def test_authenticated_actor_without_a_pk_is_denied(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """An actor without a primary key fails closed before the membership read."""
        request = rf.post("/admin/", {"organization": str(org.pk)})
        request.session = {}  # type: ignore[assignment]
        request.user = type(
            "NoPk",
            (),
            {"is_superuser": False, "is_authenticated": True, "pk": None},
        )()

        assert _resolve_active_org_id(request) is None

    @override_settings(QS_ORGS_MODE="saas")
    def test_denied_scope_is_logged_with_actor_org_path_and_reason(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A denied scope request records actor, organization, path and reason."""
        user = _create_non_operator("denied-log")
        request = rf.post("/admin/", {"organization": str(org.pk)})
        request.session = {}  # type: ignore[assignment]
        request.user = user

        with patch("quickscale_modules_orgs.admin.logger") as mock_logger:
            assert _resolve_active_org_id(request) is None

        mock_logger.warning.assert_called_once()
        _, kwargs = mock_logger.warning.call_args
        assert kwargs["extra"] == {
            "actor_id": user.pk,
            "organization_id": str(org.pk),
            "organization_name": org.name,
            "organization_slug": org.slug,
            "organization_ref": str(org.pk)[:18],
            "path": "/admin/",
            "reason": "saas-owner-only",
        }

    @pytest.mark.django_db
    def test_admin_view_as_denial_is_logged_with_actor_org_and_path(
        self, rf: RequestFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A non-operator VIEW-AS attempt records who asked for which org and where."""
        import logging

        from quickscale_core.runtime.settings import JsonFormatter

        organization = Organization.objects.create(
            name="North-Atlantic-Labs-2026",
            slug="north-atlantic-labs-2026",
        )
        admin_instance = OrganizationAdmin(Organization, AdminSite())
        request = rf.get(
            f"/admin/quickscale_orgs/organization/{organization.slug}/debug/view-as/"
        )
        request.user = _actor(superuser=False, user_id=77)

        with (
            patch.object(admin_instance, "message_user"),
            caplog.at_level(logging.WARNING, logger="quickscale_modules_orgs.admin"),
        ):
            response = admin_instance._admin_view_as_view(
                request, org_slug=organization.slug
            )

        assert response.status_code == 302
        record = caplog.records[-1]
        assert getattr(record, "actor_id") == 77
        assert getattr(record, "organization_slug") == organization.slug
        assert getattr(record, "organization_name") == organization.name
        assert getattr(record, "organization_ref") == str(organization.pk)[:18]
        assert getattr(record, "path") == (
            f"/admin/quickscale_orgs/organization/{organization.slug}/debug/view-as/"
        )
        output = JsonFormatter().format(record)
        assert f"organization_ref={str(organization.pk)[:18]}" in output

    @override_settings(QS_ORGS_MODE="saas")
    def test_audit_record_survives_the_shipped_json_formatter(
        self,
        rf: RequestFactory,
        org: Organization,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The shipped formatter retains the actor, organization, path and reason."""
        import logging

        from quickscale_core.runtime.settings import JsonFormatter

        user = _create_non_operator("formatter-proof")
        request = rf.post("/admin/", {"organization": str(org.pk)})
        request.session = {}  # type: ignore[assignment]
        request.user = user

        with caplog.at_level(logging.WARNING, logger="quickscale_modules_orgs.admin"):
            assert _resolve_active_org_id(request) is None

        record = caplog.records[-1]
        output = JsonFormatter().format(record)

        assert f"organization={org.name}" in output
        assert "/admin/" in output
        assert "reason=saas-owner-only" in output
        assert str(user.pk) in output

    @pytest.mark.django_db
    @override_settings(QS_ORGS_MODE="saas")
    def test_audit_ref_survives_a_redacted_name_and_slug(
        self, rf: RequestFactory, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A stable, redaction-safe identifier survives a token-shaped name/slug."""
        import logging

        from quickscale_core.runtime.settings import JsonFormatter

        organization = Organization.objects.create(
            name="North-Atlantic-Labs-2026",
            slug="north-atlantic-labs-2026",
        )
        user = _create_non_operator("redacted-name-proof")
        request = rf.post("/admin/", {"organization": str(organization.pk)})
        request.session = {}  # type: ignore[assignment]
        request.user = user

        with caplog.at_level(logging.WARNING, logger="quickscale_modules_orgs.admin"):
            assert _resolve_active_org_id(request) is None

        output = JsonFormatter().format(caplog.records[-1])

        assert f"organization_ref={str(organization.pk)[:18]}" in output
        assert "reason=saas-owner-only" in output


# ---------------------------------------------------------------------------
# _org_db_context
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestOrgDbContext:
    """Unit tests for the ``_org_db_context`` context manager."""

    def test_sets_contextvar(self, rf: RequestFactory, org: Organization) -> None:
        """Inside the context manager, the ContextVar should be set."""
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org.id)})
        request.user = _actor(superuser=True)
        with _org_db_context(request):
            assert get_current_org_id() == org.id

    def test_restores_previous_contextvar(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """After the context manager exits, the prior ContextVar is restored."""
        prior = uuid.uuid4()
        set_current_org_id(prior)
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org.id)})
        request.user = _actor(superuser=True)
        with _org_db_context(request):
            assert get_current_org_id() == org.id
        assert get_current_org_id() == prior

    def test_without_org_clears_contextvar(self, rf: RequestFactory) -> None:
        """When no session org is present, the context clears the ContextVar."""
        prior = uuid.uuid4()
        set_current_org_id(prior)
        request = _request_with_session(rf)
        request.user = _actor(superuser=False)
        with _org_db_context(request):
            assert get_current_org_id() is None
        assert get_current_org_id() == prior

    def test_allows_queries_inside(self, rf: RequestFactory, org: Organization) -> None:
        """Queries executed inside the context should see the scoped org."""
        from quickscale_modules_social.models import SocialLink

        set_current_org_id(org.pk)
        try:
            SocialLink.objects.create(
                title="Test Link",
                url="https://www.linkedin.com/company/test/",
                organization=org,
            )
        finally:
            reset_current_org_id()
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org.id)})
        request.user = _actor(superuser=True)
        with _org_db_context(request):
            titles = list(SocialLink.objects.all().values_list("title", flat=True))
            assert titles == ["Test Link"]

    def test_restores_contextvar_on_exception(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """Even on exception, the prior ContextVar is restored."""
        prior = uuid.uuid4()
        set_current_org_id(prior)
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org.id)})
        request.user = _actor(superuser=True)
        with pytest.raises(RuntimeError):
            with _org_db_context(request):
                raise RuntimeError("simulated error")
        assert get_current_org_id() == prior

    def test_stores_validated_org_id(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """The validated org ID should be stored on the request."""
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org.id)})
        request.user = _actor(superuser=True)
        with _org_db_context(request):
            assert request._validated_org_id == org.id

    def test_nonexistent_org_fails_closed(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A valid UUID that does not resolve should fail closed."""
        # Use a non-existent UUID
        bogus = uuid.uuid4()
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(bogus)})
        request.user = _actor(superuser=True)
        with _org_db_context(request):
            assert get_current_org_id() is None
            assert request._validated_org_id is None
        assert ACTIVE_ORG_SESSION_KEY not in request.session

    def test_denied_scope_skips_the_operator_default(
        self, rf: RequestFactory, org: Organization
    ) -> None:
        """A denied selection stays unscoped instead of opening the default org."""
        Organization.objects.get_system_org()
        missing = uuid.uuid4()
        request = rf.post("/admin/", {"organization": str(missing)})
        request.session = {}  # type: ignore[assignment]
        request.user = _actor(superuser=True)

        with _org_db_context(request):
            assert get_current_org_id() is None
            assert request._validated_org_id is None

    def test_normal_flow_sets_validated_org_id_to_none_for_empty(
        self, rf: RequestFactory
    ) -> None:
        """When no org context exists, validated_org_id is None."""
        request = _request_with_session(rf)
        request.user = _actor(superuser=False)
        with _org_db_context(request):
            assert request._validated_org_id is None


# ---------------------------------------------------------------------------
# TenantModelAdmin — get_queryset
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestTenantModelAdminGetQueryset:
    """TenantModelAdmin ``get_queryset`` — org scoping and fail-closed."""

    def test_without_org_returns_none(self, rf: RequestFactory) -> None:
        """TenantModelAdmin.get_queryset returns empty when no validated org."""
        from quickscale_modules_social.models import SocialLink

        site = AdminSite()
        admin_instance = TenantModelAdmin(SocialLink, site)
        request = _request_with_session(rf)
        assert list(admin_instance.get_queryset(request)) == []

    def test_scopes_to_validated_org(
        self, rf: RequestFactory, org_a: Organization, org_b: Organization
    ) -> None:
        """TenantModelAdmin.get_queryset returns only items for the validated org."""
        from quickscale_modules_social.models import SocialLink

        set_current_org_id(org_a.pk)
        try:
            SocialLink.objects.create(
                title="Org A Link",
                url="https://www.linkedin.com/company/org-a/",
                organization=org_a,
            )
        finally:
            reset_current_org_id()
        set_current_org_id(org_b.pk)
        try:
            SocialLink.objects.create(
                title="Org B Link",
                url="https://www.linkedin.com/company/org-b/",
                organization=org_b,
            )
        finally:
            reset_current_org_id()

        request = _request_with_session(rf)
        request._validated_org_id = org_a.id
        admin_instance = TenantModelAdmin(SocialLink, AdminSite())
        titles = list(
            admin_instance.get_queryset(request).values_list("title", flat=True)
        )
        assert titles == ["Org A Link"]

    def test_cross_org_rejected(
        self, rf: RequestFactory, org_a: Organization, org_b: Organization
    ) -> None:
        """Org A's admin must not see Org B's links (cross-org rejection)."""
        from quickscale_modules_social.models import SocialLink

        set_current_org_id(org_a.pk)
        try:
            SocialLink.objects.create(
                title="Org A Link",
                url="https://www.linkedin.com/company/org-a/",
                organization=org_a,
            )
        finally:
            reset_current_org_id()
        set_current_org_id(org_b.pk)
        try:
            SocialLink.objects.create(
                title="Org B Link",
                url="https://www.linkedin.com/company/org-b/",
                organization=org_b,
            )
        finally:
            reset_current_org_id()

        admin_instance = TenantModelAdmin(SocialLink, AdminSite())

        # Request validated to Org A — Org B link must not appear.
        request_a = _request_with_session(rf)
        request_a._validated_org_id = org_a.id
        titles_a = list(
            admin_instance.get_queryset(request_a).values_list("title", flat=True)
        )
        assert "Org A Link" in titles_a
        assert "Org B Link" not in titles_a

        # Request validated to Org B — Org A link must not appear.
        request_b = _request_with_session(rf)
        request_b._validated_org_id = org_b.id
        titles_b = list(
            admin_instance.get_queryset(request_b).values_list("title", flat=True)
        )
        assert "Org B Link" in titles_b
        assert "Org A Link" not in titles_b


# ---------------------------------------------------------------------------
# TenantModelAdmin — responses render inside the org scope
# ---------------------------------------------------------------------------


class _OrgProbe:
    """Template value that records the org scope active when it renders."""

    def __init__(self) -> None:
        self.seen: list[uuid.UUID | None] = []

    def __str__(self) -> str:
        self.seen.append(get_current_org_id())
        return "probe"


_WRAPPED_VIEW_CALLS: dict[str, tuple[Any, ...]] = {
    "changelist_view": (),
    "add_view": (),
    "change_view": ("1",),
    "delete_view": ("1",),
    "history_view": ("1",),
}


@pytest.mark.django_db
class TestTenantModelAdminRendersInScope:
    """Wrapped admin views render their TemplateResponse inside the org scope.

    Django renders a ``TemplateResponse`` after the view returns.  When that
    happened outside ``_org_db_context``, template-time queries ran with no
    org and, under FORCE RLS, found no rows: the Forms change page crashed
    with ``Form.DoesNotExist`` from ``FormField.__str__`` in the inline.  The
    probe records the org seen at render time; the test transaction keeps the
    ``SET LOCAL`` GUC alive, so the ContextVar is the reliable signal here.
    """

    @pytest.mark.parametrize("view_name", sorted(_WRAPPED_VIEW_CALLS))
    def test_template_renders_with_request_org_scope(
        self, rf: RequestFactory, org: Organization, view_name: str
    ) -> None:
        from django.template import engines
        from django.template.response import TemplateResponse
        from quickscale_modules_social.models import SocialLink

        probe = _OrgProbe()
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org.id)})
        request.user = _actor(superuser=True)

        def _lazy_response(*_args: Any, **_kwargs: Any) -> TemplateResponse:
            template = engines["django"].from_string("{{ probe }}")
            return TemplateResponse(request, template, {"probe": probe})

        admin_instance = TenantModelAdmin(SocialLink, AdminSite())
        with patch.object(admin.ModelAdmin, view_name, _lazy_response):
            response = getattr(admin_instance, view_name)(
                request, *_WRAPPED_VIEW_CALLS[view_name]
            )

        assert response.is_rendered
        assert response.content == b"probe"
        assert probe.seen == [org.id]
        assert get_current_org_id() != org.id


# ---------------------------------------------------------------------------
# TenantModelAdmin — end-to-end HTTP tests
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestTenantModelAdminEndToEnd:
    """End-to-end HTTP test of TenantModelAdmin through the admin site.

    Uses SocialLink as the tenant-scoped model (already registered under
    its own PerOrgAdminMixin; for TenantModelAdmin contract verification
    we test through the overall admin session-org behavior which is
    functionally equivalent).
    """

    def _set_session_org(self, client: Client, org_id: uuid.UUID) -> None:
        """Set the active org in the test client session."""
        session = client.session
        session[ACTIVE_ORG_SESSION_KEY] = str(org_id)
        session.save()

    def _clear_session_org(self, client: Client) -> None:
        """Remove the active org from the test client session."""
        session = client.session
        session.pop(ACTIVE_ORG_SESSION_KEY, None)
        session.save()

    def test_changelist_shows_only_session_org_links(
        self, admin_client: Client, org_a: Organization, org_b: Organization
    ) -> None:
        """The changelist should show only links for the session org."""
        from quickscale_modules_social.models import SocialLink

        set_current_org_id(org_a.pk)
        try:
            SocialLink.objects.create(
                title="Org A Link",
                url="https://www.linkedin.com/company/org-a/",
                organization=org_a,
            )
        finally:
            reset_current_org_id()
        set_current_org_id(org_b.pk)
        try:
            SocialLink.objects.create(
                title="Org B Link",
                url="https://www.linkedin.com/company/org-b/",
                organization=org_b,
            )
        finally:
            reset_current_org_id()

        self._set_session_org(admin_client, org_a.id)
        from django.urls import reverse

        response = admin_client.get(
            reverse("admin:quickscale_social_sociallink_changelist")
        )
        content = response.content.decode("utf-8")

        assert "Org A Link" in content
        assert "Org B Link" not in content

    def test_changelist_shows_empty_when_no_default_org(
        self,
        admin_client: Client,
        org_a: Organization,
        org_b: Organization,
    ) -> None:
        """Multiple non-personal orgs without System leave no operator
        default, so the changelist stays empty and shows the notice."""
        from quickscale_modules_social.models import SocialLink

        _retire_seeded_system_org(slug="atlas", name="Atlas")
        for organization, title in (
            (org_a, "Org A Link"),
            (org_b, "Org B Link"),
        ):
            set_current_org_id(organization.pk)
            try:
                SocialLink.objects.create(
                    title=title,
                    url=f"https://www.linkedin.com/company/{organization.slug}/",
                    organization=organization,
                )
            finally:
                reset_current_org_id()
        self._clear_session_org(admin_client)
        from django.urls import reverse

        response = admin_client.get(
            reverse("admin:quickscale_social_sociallink_changelist")
        )
        content = response.content.decode("utf-8")
        assert response.status_code == 200
        assert "Org A Link" not in content
        assert "Org B Link" not in content
        assert "Organization not selected" in content

    def test_change_view_loads_when_org_matches(
        self, admin_client: Client, org: Organization
    ) -> None:
        """The change view loads when the object belongs to the session org."""
        from quickscale_modules_social.models import SocialLink

        set_current_org_id(org.pk)
        try:
            link = SocialLink.objects.create(
                title="Test Link",
                url="https://www.linkedin.com/company/test/",
                organization=org,
            )
        finally:
            reset_current_org_id()
        self._set_session_org(admin_client, org.id)
        from django.urls import reverse

        response = admin_client.get(
            reverse(
                "admin:quickscale_social_sociallink_change",
                args=[link.pk],
            )
        )
        assert response.status_code == 200
        assert "Test Link" in response.content.decode("utf-8")

    def _staff_member_client(
        self,
        username: str,
        organization: Organization,
        *,
        codename: str = "view_sociallink",
    ) -> Client:
        """Return a signed-in non-superuser staff client that is a member."""
        from django.contrib.auth.models import Permission

        user = get_user_model().objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password="secret123",
            is_staff=True,
        )
        user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="quickscale_social",
                codename=codename,
            )
        )
        OrganizationMembership.objects.create(
            user=user,
            organization=organization,
            role=OrgRole.MEMBER,
        )
        client = Client()
        client.force_login(user)
        return client

    @override_settings(QS_ORGS_MODE="saas")
    def test_saas_staff_filter_cannot_scope_to_a_member_org(
        self, org: Organization
    ) -> None:
        """SaaS is owner-only, so a non-operator member's filter is refused."""
        from quickscale_modules_social.models import SocialLink

        set_current_org_id(org.pk)
        try:
            SocialLink.objects.create(
                title="SaaS Scoped Link",
                url="https://www.linkedin.com/company/saas-scoped/",
                organization=org,
            )
        finally:
            reset_current_org_id()

        client = self._staff_member_client("saas-scope-staff", org)
        response = client.get(
            reverse("admin:quickscale_social_sociallink_changelist"),
            {"organization__id__exact": str(org.pk)},
        )
        content = response.content.decode("utf-8")

        assert response.status_code == 200
        assert "SaaS Scoped Link" not in content

    @override_settings(QS_ORGS_MODE="saas")
    def test_saas_staff_retained_session_scope_is_preserved(
        self, org: Organization
    ) -> None:
        """A valid retained SaaS workspace selection is preserved on admin denial."""
        from quickscale_modules_social.models import SocialLink

        set_current_org_id(org.pk)
        try:
            SocialLink.objects.create(
                title="SaaS Session Link",
                url="https://www.linkedin.com/company/saas-session/",
                organization=org,
            )
        finally:
            reset_current_org_id()

        client = self._staff_member_client("saas-session-staff", org)
        self._set_session_org(client, org.id)
        response = client.get(reverse("admin:quickscale_social_sociallink_changelist"))

        assert response.status_code == 200
        assert "SaaS Session Link" not in response.content.decode("utf-8")
        assert client.session[ACTIVE_ORG_SESSION_KEY] == str(org.pk)

    @pytest.mark.parametrize("raw_filter", ["", "not-a-uuid"])
    def test_malformed_social_filter_is_refused_without_redirect(
        self, admin_client: Client, org: Organization, raw_filter: str
    ) -> None:
        """A stock related-field changelist returns 400, not a scope redirect."""
        session = admin_client.session
        session[ACTIVE_ORG_SESSION_KEY] = str(org.pk)
        session.save()
        response = admin_client.get(
            reverse("admin:quickscale_social_sociallink_changelist"),
            {"organization__id__exact": raw_filter},
        )

        assert response.status_code == 400
        assert admin_client.session[ACTIVE_ORG_SESSION_KEY] == str(org.pk)

    def test_repeated_malformed_social_filter_is_refused(
        self,
        admin_client: Client,
        org_a: Organization,
        org_b: Organization,
    ) -> None:
        """A repeated filter is refused without changing either session value."""
        session = admin_client.session
        session[ACTIVE_ORG_SESSION_KEY] = str(org_a.pk)
        session[DEBUG_AS_ORG_SESSION_KEY] = str(org_b.pk)
        session.save()
        url = reverse("admin:quickscale_social_sociallink_changelist")

        response = admin_client.get(
            f"{url}?organization__id__exact=not-a-uuid"
            f"&organization__id__exact={org_b.pk}"
        )

        assert response.status_code == 400
        assert admin_client.session[ACTIVE_ORG_SESSION_KEY] == str(org_a.pk)
        assert admin_client.session[DEBUG_AS_ORG_SESSION_KEY] == str(org_b.pk)

    @override_settings(QS_ORGS_MODE="saas")
    def test_malformed_filter_is_refused_under_a_live_view_as(
        self,
        admin_client: Client,
        org_a: Organization,
        org_b: Organization,
    ) -> None:
        """A malformed filter is refused before a live VIEW-AS can take over."""
        session = admin_client.session
        session[ACTIVE_ORG_SESSION_KEY] = str(org_a.pk)
        session[DEBUG_AS_ORG_SESSION_KEY] = str(org_b.pk)
        session.save()
        response = admin_client.get(
            reverse("admin:quickscale_social_sociallink_changelist"),
            {"organization__id__exact": "not-a-uuid"},
        )

        assert response.status_code == 400
        assert admin_client.session[ACTIVE_ORG_SESSION_KEY] == str(org_a.pk)
        assert admin_client.session[DEBUG_AS_ORG_SESSION_KEY] == str(org_b.pk)

    def test_malformed_social_filter_records_an_audit_denial(
        self, admin_client: Client
    ) -> None:
        """The early filter rejection still records the denial without raw input."""
        with patch("quickscale_modules_orgs.admin.logger") as mock_logger:
            response = admin_client.get(
                reverse("admin:quickscale_social_sociallink_changelist"),
                {"organization__id__exact": "not-a-uuid"},
            )

        assert response.status_code == 400
        mock_logger.warning.assert_called_once()
        _, kwargs = mock_logger.warning.call_args
        assert kwargs["extra"]["reason"] == "malformed-selection"
        assert "not-a-uuid" not in str(mock_logger.warning.call_args)

    @override_settings(QS_ORGS_MODE="saas")
    def test_saas_owner_can_select_a_tenant(
        self, admin_client: Client, org: Organization
    ) -> None:
        """The platform owner keeps the explicit tenant selection in SaaS mode."""
        from quickscale_modules_social.models import SocialLink

        set_current_org_id(org.pk)
        try:
            SocialLink.objects.create(
                title="SaaS Owner Link",
                url="https://www.linkedin.com/company/saas-owner/",
                organization=org,
            )
        finally:
            reset_current_org_id()

        response = admin_client.get(
            reverse("admin:quickscale_social_sociallink_changelist"),
            {"organization__id__exact": str(org.pk)},
        )

        assert response.status_code == 200
        assert "SaaS Owner Link" in response.content.decode("utf-8")
        assert admin_client.session[ACTIVE_ORG_SESSION_KEY] == str(org.pk)

    def test_denied_add_is_refused_before_save(
        self, org_a: Organization, org_b: Organization
    ) -> None:
        """A non-member cannot write a row for an organization they do not belong to."""
        from quickscale_modules_social.models import SocialLink

        client = self._staff_member_client(
            "denied-add-staff",
            org_a,
            codename="add_sociallink",
        )
        response = client.post(
            reverse("admin:quickscale_social_sociallink_add"),
            {
                "title": "Denied Add",
                "description": "",
                "organization": str(org_b.pk),
                "provider_name": "",
                "url": "https://www.linkedin.com/company/denied-add/",
                "display_order": "0",
                "is_published": "on",
            },
        )

        assert response.status_code == 403
        for organization in (org_a, org_b):
            with org_scope(organization):
                assert not SocialLink.objects.filter(title="Denied Add").exists()

    @override_settings(QS_ORGS_MODE="saas")
    def test_saas_staff_add_denial_terminates_and_preserves_the_workspace(
        self, org_a: Organization
    ) -> None:
        """A SaaS non-operator's add denial is terminal and keeps the tenant session."""
        from quickscale_modules_social.models import SocialLink

        client = self._staff_member_client(
            "saas-denied-add-staff",
            org_a,
            codename="add_sociallink",
        )
        self._set_session_org(client, org_a.id)

        response = client.get(reverse("admin:quickscale_social_sociallink_add"))

        assert response.status_code == 403
        assert client.session[ACTIVE_ORG_SESSION_KEY] == str(org_a.pk)
        with org_scope(org_a):
            assert SocialLink.objects.filter(organization=org_a).count() == 0

    def test_member_add_for_own_org_succeeds(self, org_a: Organization) -> None:
        """A member's add for their own organization keeps working."""
        from quickscale_modules_social.models import SocialLink

        client = self._staff_member_client(
            "allowed-add-staff",
            org_a,
            codename="add_sociallink",
        )
        response = client.post(
            reverse("admin:quickscale_social_sociallink_add"),
            {
                "title": "Allowed Add",
                "description": "",
                "organization": str(org_a.pk),
                "provider_name": "",
                "url": "https://www.linkedin.com/company/allowed-add/",
                "display_order": "0",
                "is_published": "on",
            },
        )

        assert response.status_code == 302
        with org_scope(org_a):
            assert SocialLink.objects.filter(title="Allowed Add").exists()

    def test_non_saas_member_staff_filter_can_scope(self, org: Organization) -> None:
        """Outside SaaS an existing permitted member path keeps its access."""
        from quickscale_modules_social.models import SocialLink

        set_current_org_id(org.pk)
        try:
            SocialLink.objects.create(
                title="Solo Scoped Link",
                url="https://www.linkedin.com/company/solo-scoped/",
                organization=org,
            )
        finally:
            reset_current_org_id()

        client = self._staff_member_client("solo-scope-staff", org)
        response = client.get(
            reverse("admin:quickscale_social_sociallink_changelist"),
            {"organization__id__exact": str(org.pk)},
        )

        assert response.status_code == 200
        assert "Solo Scoped Link" in response.content.decode("utf-8")


# ---------------------------------------------------------------------------
# TenantModelAdmin — platform-operator default organization
# ---------------------------------------------------------------------------


def _retire_seeded_system_org(
    *,
    slug: str,
    name: str,
    is_personal: bool = False,
) -> Organization:
    """Turn the forms-migration System seed into a normal org for a test.

    The orgs suite installs forms, whose initial migration seeds the System
    org.  Tests for the "no System" branches retire that seed instead of
    deleting it, because the seeded preset forms keep a protected reference
    to it.  A suite without the seed gets an equivalent fresh org.
    """
    retired = Organization.objects.filter(is_system=True).update(
        is_system=False,
        slug=slug,
        name=name,
        is_personal=is_personal,
    )
    if retired:
        return Organization.objects.get(slug=slug)
    return Organization.objects.create(name=name, slug=slug, is_personal=is_personal)


def _create_system_form_and_submission() -> tuple[Any, Any]:
    """Create one System-owned Form and FormSubmission for admin read tests."""
    from quickscale_modules_forms.models import Form, FormSubmission

    system_org = Organization.objects.get_system_org()
    with org_scope(system_org):
        form = Form.all_objects.create(
            organization=system_org,
            title="System Contact",
            slug="system-contact",
        )
        submission = FormSubmission.all_objects.create(
            organization=system_org,
            form=form,
        )
    return form, submission


@pytest.mark.django_db
class TestTenantModelAdminDefaultOrg:
    """A platform operator with no selected org gets a default and a notice."""

    def test_fresh_superuser_lists_system_forms_and_submissions(
        self, admin_client: Client
    ) -> None:
        """A fresh superuser session lists System forms and submissions and
        sees the "organization not selected" notice on both changelists."""
        form, _submission = _create_system_form_and_submission()

        form_response = admin_client.get(
            reverse("admin:quickscale_forms_form_changelist")
        )
        submission_response = admin_client.get(
            reverse("admin:quickscale_forms_formsubmission_changelist")
        )
        form_content = form_response.content.decode("utf-8")
        submission_content = submission_response.content.decode("utf-8")

        assert form_response.status_code == 200
        assert form.title in form_content
        assert "Organization not selected" in form_content
        assert submission_response.status_code == 200
        assert form.title in submission_content
        assert "Organization not selected" in submission_content

    def test_operator_defaults_to_the_only_non_personal_org(
        self, admin_client: Client
    ) -> None:
        """Without a System org, the only non-personal org is the default."""
        from quickscale_modules_forms.models import Form

        organization = _retire_seeded_system_org(slug="atlas", name="Atlas")
        with org_scope(organization):
            form = Form.all_objects.create(
                organization=organization,
                title="Atlas Contact",
                slug="atlas-contact",
            )

        response = admin_client.get(reverse("admin:quickscale_forms_form_changelist"))
        content = response.content.decode("utf-8")

        assert response.status_code == 200
        assert form.title in content
        assert "Organization not selected" in content

    def test_operator_prefers_system_over_other_organizations(
        self, admin_client: Client, org_a: Organization
    ) -> None:
        """The System default wins when other non-personal orgs also exist."""
        from quickscale_modules_forms.models import Form

        system_form, _submission = _create_system_form_and_submission()
        with org_scope(org_a):
            org_form = Form.all_objects.create(
                organization=org_a,
                title="Org A Form",
                slug="org-a-form",
            )

        response = admin_client.get(reverse("admin:quickscale_forms_form_changelist"))
        content = response.content.decode("utf-8")

        assert response.status_code == 200
        assert system_form.title in content
        assert org_form.title not in content

    @pytest.mark.parametrize("raw_filter", ["", "not-a-uuid"])
    def test_malformed_explicit_filter_does_not_fall_back_to_system(
        self, admin_client: Client, raw_filter: str
    ) -> None:
        """A malformed filter refuses the request instead of showing System rows."""
        from quickscale_modules_orgs.models import Organization

        form, _submission = _create_system_form_and_submission()
        system_org = Organization.objects.get_system_org()
        session = admin_client.session
        session[ACTIVE_ORG_SESSION_KEY] = str(system_org.pk)
        session.save()

        response = admin_client.get(
            reverse("admin:quickscale_forms_form_changelist"),
            {"organization__id__exact": raw_filter},
        )

        assert response.status_code == 400
        assert form.title not in response.content.decode("utf-8")
        assert admin_client.session[ACTIVE_ORG_SESSION_KEY] == str(system_org.pk)

    def test_forms_repeated_filter_under_view_as_is_refused(
        self,
        admin_client: Client,
        org_a: Organization,
        org_b: Organization,
    ) -> None:
        """Forms refuses repeated malformed filters without changing either key."""
        session = admin_client.session
        session[ACTIVE_ORG_SESSION_KEY] = str(org_a.pk)
        session[DEBUG_AS_ORG_SESSION_KEY] = str(org_b.pk)
        session.save()
        url = reverse("admin:quickscale_forms_form_changelist")

        response = admin_client.get(
            f"{url}?organization__id__exact=not-a-uuid"
            f"&organization__id__exact={org_b.pk}"
        )

        assert response.status_code == 400
        assert admin_client.session[ACTIVE_ORG_SESSION_KEY] == str(org_a.pk)
        assert admin_client.session[DEBUG_AS_ORG_SESSION_KEY] == str(org_b.pk)

    def test_operator_fails_closed_when_no_default_is_available(
        self,
        admin_client: Client,
        org_a: Organization,
        org_b: Organization,
    ) -> None:
        """Multiple non-personal orgs without System leave the admin fail-closed."""
        from quickscale_modules_social.models import SocialLink

        _retire_seeded_system_org(slug="atlas", name="Atlas")
        set_current_org_id(org_a.pk)
        try:
            SocialLink.objects.create(
                title="Org A Link",
                url="https://www.linkedin.com/company/org-a/",
                organization=org_a,
            )
        finally:
            reset_current_org_id()

        response = admin_client.get(
            reverse("admin:quickscale_social_sociallink_changelist")
        )
        content = response.content.decode("utf-8")

        assert response.status_code == 200
        assert "Org A Link" not in content
        assert "Organization not selected" in content

    def test_session_org_takes_priority_over_the_operator_default(
        self, rf: RequestFactory, superuser: Any, org_a: Organization
    ) -> None:
        """An existing session selection is never replaced by the default."""
        Organization.objects.get_system_org()
        request = _request_with_session(rf, **{ACTIVE_ORG_SESSION_KEY: str(org_a.pk)})
        request.user = superuser

        with _org_db_context(request):
            assert request._validated_org_id == org_a.pk

    def test_default_helper_returns_none_when_no_eligible_organization(
        self, rf: RequestFactory, superuser: Any
    ) -> None:
        """A personal-only population resolves no default."""
        _retire_seeded_system_org(
            slug="personal-seed", name="Personal Seed", is_personal=True
        )
        request = _request_with_session(rf)
        request.user = superuser

        assert _default_org_for_platform_operator(request) is None

    def test_default_helper_ignores_personal_organizations(
        self, rf: RequestFactory, superuser: Any
    ) -> None:
        """A personal org is not a default candidate."""
        _retire_seeded_system_org(
            slug="personal-seed", name="Personal Seed", is_personal=True
        )
        team = Organization.objects.create(name="Team", slug="team")
        request = _request_with_session(rf)
        request.user = superuser

        assert _default_org_for_platform_operator(request) == team

    def test_non_operator_has_no_default(self, rf: RequestFactory) -> None:
        """A non-superuser never receives the operator default."""
        request = _request_with_session(rf)
        request.user = type("FakeUser", (), {"is_superuser": False})()

        assert _default_org_for_platform_operator(request) is None

    def test_non_operator_changelist_stays_empty(self, org_a: Organization) -> None:
        """A staff user without superuser stays fail-closed and gets no notice."""
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Permission

        from quickscale_modules_forms.models import Form

        with org_scope(org_a):
            form = Form.all_objects.create(
                organization=org_a,
                title="Staff Hidden Form",
                slug="staff-hidden-form",
            )
        staff = get_user_model().objects.create_user(
            username="form-viewer",
            email="form-viewer@example.com",
            password="secret123",
            is_staff=True,
        )
        staff.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="quickscale_forms",
                codename="view_form",
            )
        )
        client = Client()
        client.force_login(staff)

        response = client.get(reverse("admin:quickscale_forms_form_changelist"))
        content = response.content.decode("utf-8")

        assert response.status_code == 200
        assert form.title not in content
        assert "Organization not selected" not in content


# ---------------------------------------------------------------------------
# VIEW-AS org locking
# ---------------------------------------------------------------------------
# Under VIEW-AS, TenantModelAdmin.get_form disables the organization field
# so add/change POST submissions cannot write a different org than the
# active VIEW-AS debug org.  The disabled-field logic ignores any
# POST-supplied value and uses the initial value (add) or the instance
# value (change) instead.
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestTenantModelAdminViewAsOrgLock:
    """VIEW-AS org locking in ``TenantModelAdmin``.

    Every test that exercises ``get_form`` must simulate the request
    with the VIEW-AS session key and a superuser, because
    ``get_debug_as_org`` enforces the superuser-only invariant.
    """

    def _view_as_request(
        self, rf: Any, org_id: uuid.UUID, *, method: str = "get"
    ) -> Any:
        """Build a GET/POST request with VIEW-AS session + superuser.

        The returned request carries a dict-based session so the
        form's ``get_form`` path can read ``request.session``
        directly.
        """
        request = getattr(rf, method)("/admin/")
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(org_id)}  # type: ignore[assignment]
        request.user = type("FakeUser", (), {"is_superuser": True})()
        return request

    def test_get_form_disables_org_under_view_as_add(
        self, rf: Any, org: Organization
    ) -> None:
        """``get_form`` returns add form with disabled+prefilled org under VIEW-AS."""
        from quickscale_modules_social.models import SocialLink

        request = self._view_as_request(rf, org.pk)
        admin_instance = TenantModelAdmin(SocialLink, AdminSite())
        form_class = admin_instance.get_form(request, obj=None)
        form = form_class()

        assert form.base_fields["organization"].disabled is True
        assert form.base_fields["organization"].initial == org.pk

    def test_get_form_disables_org_under_view_as_change(
        self, rf: Any, org: Organization
    ) -> None:
        """``get_form`` returns change form with disabled org under VIEW-AS."""
        from quickscale_modules_social.models import SocialLink

        set_current_org_id(org.pk)
        try:
            link = SocialLink.objects.create(
                title="Change Test Link",
                url="https://www.linkedin.com/company/change-test/",
                organization=org,
            )
        finally:
            reset_current_org_id()

        request = self._view_as_request(rf, org.pk)
        admin_instance = TenantModelAdmin(SocialLink, AdminSite())
        form_class = admin_instance.get_form(request, obj=link)
        form = form_class(instance=link)

        assert form.base_fields["organization"].disabled is True
        # Change forms use the instance value, not initial
        assert form["organization"].value() == org.pk

    def test_get_form_not_disabled_without_view_as(
        self, rf: Any, org: Organization
    ) -> None:
        """Without VIEW-AS, the organization field is not disabled."""
        from quickscale_modules_social.models import SocialLink

        request = rf.get("/admin/")
        request.session = {ACTIVE_ORG_SESSION_KEY: str(org.pk)}  # type: ignore[assignment]
        request.user = type("FakeUser", (), {"is_superuser": True})()
        admin_instance = TenantModelAdmin(SocialLink, AdminSite())
        form_class = admin_instance.get_form(request, obj=None)

        assert "organization" in form_class.base_fields
        assert form_class.base_fields["organization"].disabled is False

    def test_get_form_disabled_for_non_superuser_ignored(
        self, rf: Any, org: Organization
    ) -> None:
        """A non-superuser with a VIEW-AS session key is ignored
        (``get_debug_as_org`` clears the key for non-superusers)."""
        from quickscale_modules_social.models import SocialLink

        request = rf.get("/admin/")
        request.session = {DEBUG_AS_ORG_SESSION_KEY: str(org.pk)}  # type: ignore[assignment]
        request.user = type("FakeUser", (), {"is_superuser": False})()
        admin_instance = TenantModelAdmin(SocialLink, AdminSite())
        form_class = admin_instance.get_form(request, obj=None)

        assert form_class.base_fields["organization"].disabled is False

    # ------------------------------------------------------------------
    # Form-save tests — exercise the actual save path through
    # TenantModelAdmin.get_form under VIEW-AS.  These tests create the
    # form from the get_form result (which applies the disabled lock)
    # and verify that the saved instance uses the VIEW-AS org even when
    # POST data specifies a different org.  The disabled field logic
    # ignores the submitted value and uses initial (add) or instance
    # (change) instead.
    # ------------------------------------------------------------------

    def test_view_as_add_form_saves_with_debug_org(
        self, rf: Any, org_a: Organization, org_b: Organization
    ) -> None:
        """Form from ``get_form`` under VIEW-AS saves with the debug org."""
        from quickscale_modules_social.models import SocialLink

        request = self._view_as_request(rf, org_a.pk)
        admin_instance = TenantModelAdmin(SocialLink, AdminSite())
        form_class = admin_instance.get_form(request, obj=None)

        form = form_class(
            data={
                "title": "View As Add Form",
                "url": "https://www.linkedin.com/company/view-as-add-form/",
                "organization": str(org_b.pk),  # Try to create in org_b
                "display_order": 0,
            },
        )

        assert form.is_valid(), form.errors
        set_current_org_id(org_a.pk)
        try:
            instance = form.save()
        finally:
            reset_current_org_id()
        assert instance.organization_id == org_a.pk, (
            f"Saved instance should have org_a ({org_a.pk}), "
            f"but got org_id={instance.organization_id}"
        )

    def test_view_as_change_form_preserves_org(
        self, rf: Any, org_a: Organization, org_b: Organization
    ) -> None:
        """Form from ``get_form`` under VIEW-AS preserves the instance org."""
        from quickscale_modules_social.models import SocialLink

        set_current_org_id(org_a.pk)
        try:
            link = SocialLink.objects.create(
                title="View As Change Form",
                url="https://www.linkedin.com/company/view-as-change-form/",
                organization=org_a,
            )
        finally:
            reset_current_org_id()

        request = self._view_as_request(rf, org_a.pk)
        admin_instance = TenantModelAdmin(SocialLink, AdminSite())
        form_class = admin_instance.get_form(request, obj=link)

        form = form_class(
            data={
                "title": "Updated Form Title",
                "url": "https://www.linkedin.com/company/updated-form-title/",
                "organization": str(org_b.pk),  # Try to move to org_b
                "display_order": 0,
            },
            instance=link,
        )

        assert form.is_valid(), form.errors
        instance = form.save()
        assert instance.organization_id == org_a.pk, (
            f"Instance org should remain org_a ({org_a.pk}), "
            f"but changed to org_id={instance.organization_id}"
        )
        assert instance.title == "Updated Form Title", (
            "Non-org fields should still update"
        )
        assert instance.url == "https://www.linkedin.com/company/updated-form-title/", (
            "Non-org fields should still update"
        )
