"""Public organization-invitation accept view.

``views.py`` re-exports this view (Module Conventions rule 28).  The
notification-sender seam it does not use stays on the facade; this module
renders the page and owns its session state, while ``services.accept_invitation``
owns the acceptance rules and their transaction.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import TemplateView

from quickscale_modules_orgs._view_context import (
    SaasModeRequiredMixin,
    _is_saas_mode,
)
from quickscale_modules_orgs._constants import PENDING_ORG_INVITATION_TOKEN_SESSION_KEY
from quickscale_modules_orgs.exceptions import InvitationNotFoundError
from quickscale_modules_orgs.models import OrganizationInvitation, OrgRole
from quickscale_modules_orgs.services import accept_invitation, invitation_state

_INVITATION_PAGE_COPY = {
    "accepted": {
        "title": "Invitation already used",
        "message": "This invitation link has already been redeemed and can no longer be used.",
    },
    "invalid_role": {
        "title": "Invitation unavailable",
        "message": "This invitation is no longer valid because owner invitations are not supported.",
    },
    "expired": {
        "title": "Invitation expired",
        "message": "This invitation link has expired. Ask an organization admin to send you a new invite.",
    },
    "email_mismatch": {
        "title": "Invitation email mismatch",
        "message": "This invitation can only be accepted by the invited email address.",
    },
}


def _page_state(outcome: str) -> str:
    """Map a service outcome to the invitation page-copy key."""
    return "accepted" if outcome == "accepted_before" else outcome


class OrgInvitationAcceptView(SaasModeRequiredMixin, LoginRequiredMixin, TemplateView):
    """Render the public org invitation accept page."""

    template_name = "quickscale_orgs/org_invitation_accept.html"
    request: HttpRequest
    kwargs: dict[str, Any]
    _invitation: OrganizationInvitation | None = None
    _invitation_page_state = "pending"

    def dispatch(
        self,
        request: HttpRequest,
        *args: Any,
        **kwargs: Any,
    ) -> HttpResponse:
        if not _is_saas_mode():
            raise Http404("Org routes are hidden in solo mode.")

        session = getattr(request, "session", None)
        try:
            invitation = self.get_invitation()
        except Http404:
            self._clear_pending_invitation_token(session)
            raise

        terminal_state = invitation_state(invitation)
        if terminal_state is not None:
            self._clear_pending_invitation_token(session)
            return self.render_invitation_page(
                invitation,
                page_state=_page_state(terminal_state),
                status=410,
            )

        if request.user.is_authenticated:
            try:
                acceptance = accept_invitation(
                    token=self.kwargs["token"],
                    user=request.user,
                )
            except InvitationNotFoundError:
                self._clear_pending_invitation_token(session)
                return HttpResponse(status=404)
            self._clear_pending_invitation_token(session)
            if acceptance.outcome == "accepted":
                return redirect(
                    reverse(
                        "quickscale_orgs:detail",
                        kwargs={"org_slug": acceptance.invitation.organization.slug},
                    )
                )
            return self.render_invitation_page(
                acceptance.invitation,
                page_state=_page_state(acceptance.outcome),
                status=403 if acceptance.outcome == "email_mismatch" else 410,
            )

        if session is not None:
            session[PENDING_ORG_INVITATION_TOKEN_SESSION_KEY] = str(invitation.token)
        return self.handle_no_permission()

    def get_invitation(self) -> OrganizationInvitation:
        if self._invitation is None:
            self._invitation = get_object_or_404(
                OrganizationInvitation.objects.select_related("organization"),
                token=self.kwargs["token"],
            )
        return self._invitation

    def render_invitation_page(
        self,
        invitation: OrganizationInvitation,
        *,
        page_state: str,
        status: int,
    ) -> HttpResponse:
        self._invitation = invitation
        self._invitation_page_state = page_state
        return self.render_to_response(self.get_context_data(), status=status)

    @staticmethod
    def _clear_pending_invitation_token(session: Any | None) -> None:
        if session is None:
            return
        session.pop(PENDING_ORG_INVITATION_TOKEN_SESSION_KEY, None)

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        invitation = self.get_invitation()
        page_copy = _INVITATION_PAGE_COPY.get(self._invitation_page_state)
        context.update(
            {
                "invitation": invitation,
                "organization": invitation.organization,
                "invitation_page_state": self._invitation_page_state,
                "invitation_page_title": (
                    page_copy["title"]
                    if page_copy is not None
                    else "Accept your organization invitation"
                ),
                "invitation_page_message": (
                    page_copy["message"]
                    if page_copy is not None
                    else (
                        f"{invitation.organization.name} invited {invitation.email} to join "
                        f"as {OrgRole(invitation.role).label}."
                    )
                ),
            }
        )
        return context
