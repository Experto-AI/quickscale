"""Render data for the invitation notification email."""

from __future__ import annotations

from datetime import UTC
from typing import Any

from django.urls import reverse

from ._constants import ORG_INVITATION_ACCEPT_URL_NAME
from .models import OrgRole, OrganizationInvitation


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
