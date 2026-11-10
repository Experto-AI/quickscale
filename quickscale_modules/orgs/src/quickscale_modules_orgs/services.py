"""Public service surface for the QuickScale organizations module.

Every organization, membership, invitation, and settings rule the HTML pages
and the JSON API expose lives here: the organization-scoped reads, the
permission-dependent decisions, the writes and their transactions, and the
post-commit invitation email.  The module's views and forms validate input,
call one of these functions, and render or serialize its result.

Module Conventions rule 4: another module uses orgs only through this file
plus the foundation extension bases the convention lists (models, managers,
admin, current_org, tenancy, removal, sanitization, public_context,
permissions, signals); rule 23: exactly ``__all__`` below is the module's
public service surface, and a service that cannot do what it was asked raises
:class:`OrgsError` (rule 10).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, timedelta
from typing import Any, cast

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from ._constants import ORG_INVITATION_ACCEPT_URL_NAME, RESERVED_ORG_SLUGS
from .exceptions import (
    CurrentOrgError,
    InvitationNotFoundError,
    InvitationThrottledError,
    MembershipNotFoundError,
    OrgsError,
    OrgsValidationError,
)
from .models import (
    OrgRole,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
)
from .permissions import is_platform_operator, role_outranks_actor
from .signals import organization_created

# Rule 46: the invitation delivery failure keeps the shipped
# ``quickscale_modules_orgs.views`` log channel, so operator log filters and
# the module's log assertions keep seeing it after the send moved here.
logger = logging.getLogger("quickscale_modules_orgs.views")

INVITATION_NOTIFICATION_QUEUED = "queued"
INVITATION_NOTIFICATION_FAILED = "failed"

#: ``NotificationMessage.Status`` values that report a failed dispatch.
#: Notifications persists a provider failure on the message and returns
#: normally, so the returned status is the only synchronous signal.
_INVITATION_NOTIFICATION_FAILED_STATUSES: frozenset[str] = frozenset(
    {"failed", "partial"}
)

_INVITATION_TEMPLATE_KEY = "quickscale_orgs.invitation"
_INVITATION_EXPIRY_DAYS = 7
_CURRENT_MEMBER_ERROR = "This email already belongs to a current member."
_PENDING_INVITATION_ERROR = "This email already has a pending invitation."
_PENDING_LIMIT_ERROR = (
    "This organization already holds the maximum number of pending "
    "invitations. Revoke or wait for one to expire before inviting again."
)
EXISTING_ORGANIZATION_ERROR = (
    "Your account already belongs to an organization. "
    "Each account can belong to one organization."
)
UNAVAILABLE_ACCOUNT_ERROR = (
    "Your account is no longer available. "
    "Sign in again before creating an organization."
)


def is_enabled() -> bool:
    """Return whether the module is enabled by ``QUICKSCALE_ORGS_ENABLED``.

    Rule 4: the question a caller asks before using an optional module;
    rule 3: the declared setting is read directly, with no default.
    """
    return bool(settings.QUICKSCALE_ORGS_ENABLED)


@dataclass(frozen=True)
class InvitationAcceptance:
    """The outcome of redeeming an invitation token.

    ``outcome`` is ``accepted`` on success, ``email_mismatch`` for a signed-in
    user whose address does not match, ``accepted_before`` for an already used
    invitation, ``invalid_role`` for a persisted owner invitation, or
    ``expired`` for a lapsed one.
    """

    outcome: str
    invitation: OrganizationInvitation


@dataclass
class InvitationNotification:
    """One invitation email scheduled on its write's commit (rule 21)."""

    sender: Any
    invitation: OrganizationInvitation
    notification_context: dict[str, str]
    about_users: list[Any]
    status: str = INVITATION_NOTIFICATION_QUEUED

    @property
    def failed(self) -> bool:
        """Return whether the post-commit delivery reported a failure."""
        return self.status == INVITATION_NOTIFICATION_FAILED

    def dispatch(self) -> None:
        """Send the invitation after commit under the recorded failure policy.

        Coherence proposal 15 and the Q2 default make a notifications failure
        best-effort: the committed invitation stays, the failure is logged and
        surfaced as a delivery status, and no exception escapes after the
        commit.  Any other error (rule 43) stays visible.

        Notifications raises for a refused send and persists a provider
        dispatch failure on the returned message without raising; both paths
        are failures to surface.
        """
        from quickscale_modules_notifications.services import NotificationsError

        try:
            message = self.sender(
                template_key=_INVITATION_TEMPLATE_KEY,
                recipients=[self.invitation.email],
                context=self.notification_context,
                about_users=self.about_users,
                tags=["auth"],
                metadata={"workflow": "org-invitation"},
            )
        except NotificationsError:
            self._record_failure(exc_info=True)
            return

        if getattr(message, "status", None) is not None and hasattr(
            message, "refresh_from_db"
        ):
            # Notifications persists the provider outcome on its own row after
            # dispatch; the returned instance predates that write.
            message.refresh_from_db(fields=["status"])
        if getattr(message, "status", None) in _INVITATION_NOTIFICATION_FAILED_STATUSES:
            self._record_failure()

    def _record_failure(self, *, exc_info: bool = False) -> None:
        """Mark the delivery failed and log it without recipient PII."""
        self.status = INVITATION_NOTIFICATION_FAILED
        logger.warning(
            "Failed to send the invitation email for invitation %s",
            self.invitation.pk,
            exc_info=exc_info,
        )


def normalize_email(value: Any) -> str:
    """Return the canonical persisted email representation."""
    return OrganizationInvitation.normalize_email(str(value or ""))


def generated_slug_candidates(name: str) -> Iterator[str]:
    """Yield slug candidates derived from the provided organization name."""
    base_slug = slugify(name.strip())
    if not base_slug:
        raise OrgsValidationError(
            {
                "non_field_errors": [
                    "Enter a name that contains at least one letter or number."
                ]
            }
        )

    slug_field = cast(Any, Organization._meta.get_field("slug"))
    max_length = cast(int | None, slug_field.max_length) or len(base_slug)
    truncated_base = base_slug[:max_length].strip("-")
    if not truncated_base:
        raise OrgsValidationError(
            {
                "non_field_errors": [
                    "Enter a name that contains at least one letter or number."
                ]
            }
        )

    if truncated_base not in RESERVED_ORG_SLUGS:
        yield truncated_base

    suffix = 2
    while True:
        suffix_text = f"-{suffix}"
        available_length = max_length - len(suffix_text)
        if available_length <= 0:
            raise RuntimeError("Organization slug max_length is too small.")
        suffixed_base = truncated_base[:available_length].rstrip("-")
        candidate = f"{suffixed_base}{suffix_text}"
        if candidate not in RESERVED_ORG_SLUGS:
            yield candidate
        suffix += 1


def normalize_unique_slug(
    value: str,
    *,
    exclude_org: Organization | None = None,
) -> str:
    """Return a normalized slug, raising a validation error when unavailable."""
    normalized = slugify(value.strip())
    if not normalized:
        raise OrgsValidationError(
            {"slug": ["Enter a slug that contains at least one letter or number."]}
        )
    if normalized in RESERVED_ORG_SLUGS:
        raise OrgsValidationError(
            {"slug": ["This slug is reserved for the module's URL space."]}
        )

    queryset = Organization.objects.all()
    if exclude_org is not None and exclude_org.pk is not None:
        queryset = queryset.exclude(pk=exclude_org.pk)
    if queryset.filter(slug=normalized).exists():
        raise OrgsValidationError({"slug": ["This slug is already in use."]})
    return normalized


def create_organization(*, name: str, user: Any) -> Organization:
    """Persist an organization and its owner membership for the acting user.

    The user row is locked for the whole transaction, so two concurrent first
    creations serialize: the second one observes the committed membership and
    is refused instead of minting another organization.
    """
    slug_candidates = generated_slug_candidates(name)
    with transaction.atomic():
        locked_user = (
            get_user_model()
            ._default_manager.select_for_update()
            .filter(pk=user.pk)
            .first()
        )
        if locked_user is None:
            raise OrgsValidationError({"non_field_errors": [UNAVAILABLE_ACCOUNT_ERROR]})
        if OrganizationMembership.objects.filter(user=user).exists():
            raise OrgsValidationError(
                {"non_field_errors": [EXISTING_ORGANIZATION_ERROR]}
            )

        while True:
            slug = next(slug_candidates)
            try:
                with transaction.atomic():
                    organization = Organization.objects.create(
                        name=name,
                        slug=slug,
                        is_personal=False,
                    )
            except IntegrityError:
                continue

            OrganizationMembership.objects.create(
                user=user,
                organization=organization,
                role=OrgRole.OWNER,
            )
            organization_created.send(
                sender=Organization,
                organization=organization,
            )
            return organization


def user_organizations(*, user: Any) -> QuerySet[Organization]:
    """Return the organizations the acting user belongs to, ordered by name."""
    return (
        Organization.objects.filter(quickscale_orgs_memberships__user=user)
        .distinct()
        .order_by("name")
    )


def user_organization_memberships(*, user: Any) -> QuerySet[OrganizationMembership]:
    """Return the acting user's memberships, ordered for stable paging."""
    return (
        OrganizationMembership.objects.select_related("organization")
        .filter(user=user)
        # Names are not unique, so the membership's organization id keeps
        # every page boundary stable over an unchanged dataset.
        .order_by("organization__name", "organization_id")
    )


def organization_members(
    *, organization: Organization
) -> QuerySet[OrganizationMembership]:
    """Return one organization's members with their user rows loaded."""
    return (
        OrganizationMembership.objects.select_related("user")
        .filter(organization=organization)
        .order_by("user__username", "user__email")
    )


def pending_invitations(
    *, organization: Organization
) -> QuerySet[OrganizationInvitation]:
    """Return one organization's active pending invitations."""
    return (
        OrganizationInvitation.objects.select_related("invited_by")
        .filter(
            organization=organization,
            accepted_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        .order_by("email", "expires_at")
    )


def organization_member_count(*, organization: Organization) -> int:
    """Return how many memberships one organization holds."""
    return OrganizationMembership.objects.filter(organization=organization).count()


def organization_member(
    *,
    organization: Organization,
    membership_id: Any,
) -> OrganizationMembership:
    """Return one organization-scoped membership or raise not-found.

    Rule 23: a service that cannot do what it was asked raises the module's
    error instead of returning a falsy value.
    """
    membership = (
        OrganizationMembership.objects.select_related("user")
        .filter(pk=membership_id, organization=organization)
        .first()
    )
    if membership is None:
        raise MembershipNotFoundError("Member not found.")
    return membership


def pending_invitation(
    *,
    organization: Organization,
    invitation_id: Any,
) -> OrganizationInvitation:
    """Return one organization-scoped active invitation or raise not-found."""
    invitation = (
        OrganizationInvitation.objects.select_related("invited_by")
        .filter(
            pk=invitation_id,
            organization=organization,
            accepted_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        .first()
    )
    if invitation is None:
        raise InvitationNotFoundError("Invitation not found.")
    return invitation


def acting_membership(
    *,
    organization: Organization,
    user: Any,
) -> OrganizationMembership | None:
    """Return the user's membership, or ``None`` for a platform operator.

    A platform operator acts across organizations without a membership; every
    other user is looked up inside the organization the page acts on.
    """
    if is_platform_operator(user):
        return None
    return OrganizationMembership.objects.filter(
        user=user,
        organization=organization,
    ).first()


def owner_like(*, membership: OrganizationMembership | None, is_operator: bool) -> bool:
    """Return whether a membership or operator flag carries owner authority."""
    return is_operator or bool(
        membership is not None and membership.role == OrgRole.OWNER
    )


def is_owner_like(*, user: Any, membership: OrganizationMembership | None) -> bool:
    """Return whether the actor has owner authority for the organization."""
    return owner_like(
        membership=membership,
        is_operator=is_platform_operator(user),
    )


def role_change_error(
    *,
    target_membership: OrganizationMembership,
    acting_membership: OrganizationMembership | None,
    acting_user_is_superuser: bool,
    role: str,
) -> str | None:
    """Return the refusal message for a requested role change, or ``None``.

    The rules are rank-bound: a caller cannot change a member whose current
    role outranks theirs; only an owner-like actor can transfer ownership; a
    second owner is refused until a transfer flow exists; the last owner cannot
    be demoted.
    """
    if not acting_user_is_superuser and role_outranks_actor(
        target_role=target_membership.role,
        actor_role=(acting_membership.role if acting_membership is not None else None),
    ):
        return OrganizationMembership.OWNER_MUTATION_MESSAGE

    actor_is_owner_like = owner_like(
        membership=acting_membership,
        is_operator=acting_user_is_superuser,
    )
    if role == OrgRole.OWNER and not actor_is_owner_like:
        return "Only an owner can transfer ownership."

    owners = OrganizationMembership.objects.filter(
        organization=target_membership.organization,
        role=OrgRole.OWNER,
    )
    if (
        role == OrgRole.OWNER
        and target_membership.role != OrgRole.OWNER
        and owners.exclude(pk=target_membership.pk).exists()
    ):
        return "Ownership transfer is not available until a transfer flow exists."

    if (
        target_membership.role == OrgRole.OWNER
        and role != OrgRole.OWNER
        and owners.count() <= 1
    ):
        return "You cannot demote the last owner."

    return None


def can_manage_member(
    *,
    target_role: OrgRole,
    actor_role: OrgRole | None,
    actor_is_operator: bool,
) -> bool:
    """Return whether the actor may change or remove a member with *target_role*.

    Member management is rank-bound: a caller cannot mutate a member whose
    current role outranks theirs.  Platform operators bypass the check.
    """
    if actor_is_operator:
        return True
    return not role_outranks_actor(target_role=target_role, actor_role=actor_role)


def change_member_role(
    *,
    organization: Organization,
    membership: OrganizationMembership,
    role: str,
    acting_membership: OrganizationMembership | None = None,
    acting_user_is_superuser: bool = False,
) -> OrganizationMembership:
    """Persist one validated role change for an organization-scoped member.

    The write rechecks the rank/transfer/last-owner policy through
    :func:`role_change_error`, so a direct caller cannot bypass the rules the
    form's field validation enforces.
    """
    if membership.organization_id != organization.pk:
        raise MembershipNotFoundError("Member not found.")
    policy_error = role_change_error(
        target_membership=membership,
        acting_membership=acting_membership,
        acting_user_is_superuser=acting_user_is_superuser,
        role=role,
    )
    if policy_error is not None:
        raise OrgsValidationError({"role": [policy_error]})
    membership.role = role
    try:
        membership.save(update_fields=["role"])
    except ValidationError as validation_error:
        raise OrgsValidationError(
            _validation_error_data(validation_error)
        ) from validation_error
    return membership


def remove_member(
    *,
    organization: Organization,
    membership: OrganizationMembership,
    actor_role: OrgRole | None,
    actor_is_operator: bool,
) -> None:
    """Remove one organization-scoped member under the rank and owner rules."""
    if membership.organization_id != organization.pk:
        raise MembershipNotFoundError("Member not found.")
    if not can_manage_member(
        target_role=membership.role,
        actor_role=actor_role,
        actor_is_operator=actor_is_operator,
    ):
        raise OrgsValidationError(
            {"non_field_errors": [OrganizationMembership.OWNER_MUTATION_MESSAGE]}
        )
    if OrganizationMembership.is_last_owner_with_members(
        user=membership.user,
        organization=organization,
    ):
        raise OrgsValidationError(
            {"non_field_errors": [OrganizationMembership.LAST_OWNER_REMOVAL_MESSAGE]}
        )
    try:
        membership.delete()
    except ValidationError as error:
        raise OrgsValidationError(_validation_error_data(error)) from error


def invitation_email_error(*, organization: Organization, email: str) -> str | None:
    """Return why *email* cannot be invited, or ``None`` when it can."""
    normalized = normalize_email(email)
    if OrganizationMembership.objects.filter(
        organization=organization,
        user__email__iexact=normalized,
    ).exists():
        return _CURRENT_MEMBER_ERROR
    if OrganizationInvitation.objects.filter(
        organization=organization,
        email__iexact=normalized,
        accepted_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).exists():
        return _PENDING_INVITATION_ERROR
    return None


def create_invitation(
    *,
    organization: Organization,
    email: str,
    role: str,
    invited_by: Any,
) -> OrganizationInvitation:
    """Persist a pending invitation under the organization's row lock.

    The duplicate recheck and the pending cap run inside one transaction with
    the organization row locked, so a concurrent pair of sends cannot both
    pass either guard.
    """
    normalized = normalize_email(email)

    with transaction.atomic():
        locked_organization = Organization.objects.select_for_update().get(
            pk=organization.pk
        )
        error_message = invitation_email_error(
            organization=locked_organization,
            email=normalized,
        )
        if error_message is not None:
            raise OrgsValidationError({"email": [error_message]})
        if (
            pending_invitations(organization=locked_organization).count()
            >= settings.QUICKSCALE_ORGS_PENDING_INVITATION_LIMIT
        ):
            raise OrgsValidationError({"non_field_errors": [_PENDING_LIMIT_ERROR]})

        try:
            return OrganizationInvitation.objects.create(
                organization=locked_organization,
                email=normalized,
                role=role,
                invited_by=invited_by,
                expires_at=timezone.now() + timedelta(days=_INVITATION_EXPIRY_DAYS),
            )
        except ValidationError as error:
            raise OrgsValidationError(_validation_error_data(error)) from error


def revoke_invitation(
    *,
    organization: Organization,
    invitation_id: Any,
) -> str:
    """Delete one active pending invitation and return its string id."""
    invitation = pending_invitation(
        organization=organization,
        invitation_id=invitation_id,
    )
    revoked_id = str(invitation.pk)
    invitation.delete()
    return revoked_id


def invitation_state(invitation: OrganizationInvitation) -> str | None:
    """Return the terminal page state of an invitation, or ``None`` when pending."""
    if invitation.role == OrgRole.OWNER:
        return "invalid_role"
    if invitation.accepted_at is not None:
        return "accepted_before"
    if invitation.expires_at <= timezone.now():
        return "expired"
    return None


def accept_invitation(*, token: Any, user: Any) -> InvitationAcceptance:
    """Redeem one invitation under its row lock and return the outcome.

    The terminal-state recheck, the email match, the membership write, and the
    ``accepted_at`` write share one transaction, so two concurrent acceptances
    cannot both create a membership or revive a terminal invitation.
    """
    try:
        with transaction.atomic():
            invitation = (
                OrganizationInvitation.objects.select_related(
                    "organization",
                    "invited_by",
                )
                .select_for_update()
                .get(token=token)
            )
            state = invitation_state(invitation)
            if state is not None:
                return InvitationAcceptance(outcome=state, invitation=invitation)
            if normalize_email(getattr(user, "email", "")) != normalize_email(
                invitation.email
            ):
                return InvitationAcceptance(
                    outcome="email_mismatch",
                    invitation=invitation,
                )

            OrganizationMembership.objects.get_or_create(
                user=user,
                organization=invitation.organization,
                defaults={
                    "role": invitation.role,
                    "invited_by": invitation.invited_by,
                },
            )
            invitation.accepted_at = timezone.now()
            invitation.save(update_fields=["accepted_at"])
    except OrganizationInvitation.DoesNotExist as error:
        raise InvitationNotFoundError("Invitation not found.") from error

    return InvitationAcceptance(outcome="accepted", invitation=invitation)


def save_invitation_with_notification(
    *,
    create: Callable[[], OrganizationInvitation],
    sender: Any,
    request: Any,
    inviter_name: str,
    charge: Callable[[], bool] | None = None,
) -> InvitationNotification:
    """Run the validated invitation write and schedule its email as one unit.

    ``create`` is the validated form's save, so a form-level refusal rolls the
    whole unit back.  The service owns the transaction, the post-commit send
    policy (rule 21), and the throttle rollback: a ``charge`` callback that
    refuses after the write raises :class:`InvitationThrottledError` inside the
    transaction, which discards both the invitation and its queued email.
    """
    with transaction.atomic():
        invitation = create()
        delivery = InvitationNotification(
            sender=sender,
            invitation=invitation,
            notification_context=_invitation_notification_context(
                invitation=invitation,
                request=request,
                inviter_name=inviter_name,
            ),
            about_users=[request.user],
        )
        transaction.on_commit(delivery.dispatch)
        if charge is not None and not charge():
            raise InvitationThrottledError("Invitation throttled.")
    return delivery


def update_organization_settings(
    *,
    organization: Organization,
    name: str,
    slug: str,
) -> Organization:
    """Persist a validated display-name and slug change."""
    organization.name = name
    organization.slug = slug
    try:
        organization.save(update_fields=["name", "slug"])
    except ValidationError as error:
        raise OrgsValidationError(_validation_error_data(error)) from error
    return organization


def _invitation_notification_context(
    *,
    invitation: OrganizationInvitation,
    request: Any,
    inviter_name: str,
) -> dict[str, str]:
    """Return the sender-chosen render data for one invitation email."""
    # The inviter link travels as the sender's ``about_users`` argument
    # (rule 50); the context carries render data only.  The sender chooses the
    # organization's and inviter's names, but each is bounded by its own stored
    # field (255 for the organization name, the account name fields for the
    # inviter) — never truncated here, so the stored spelling is the one
    # account anonymization matches — and the template's autoescaping escapes
    # it in the HTML body.
    return {
        "organization_name": invitation.organization.name,
        "invitee_email": invitation.email,
        "inviter_name": inviter_name,
        "role_display": str(OrgRole(invitation.role).label),
        "accept_url": request.build_absolute_uri(
            reverse(
                ORG_INVITATION_ACCEPT_URL_NAME,
                kwargs={"token": invitation.token},
            )
        ),
        "expires_at": invitation.expires_at.astimezone(UTC).isoformat(),
    }


def _validation_error_data(error: ValidationError) -> dict[str, list[str]]:
    """Return a Django validation error's field-shaped messages."""
    if hasattr(error, "message_dict"):
        return {
            ("non_field_errors" if field == "__all__" else str(field)): [
                str(message) for message in messages
            ]
            for field, messages in error.message_dict.items()
        }
    return {"non_field_errors": [str(message) for message in error.messages]}


__all__ = [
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
