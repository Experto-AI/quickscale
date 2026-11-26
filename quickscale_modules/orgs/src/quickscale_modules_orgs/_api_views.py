"""Session-authenticated JSON API views for the orgs module.

``views.py`` re-exports these views (Module Conventions rule 28).  The
create and invite endpoints, whose helper call sites carry the pricing and
notification-sender patch seams, stay on the facade.
"""

from __future__ import annotations

from collections.abc import Mapping
from io import BytesIO
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user
from django.core.exceptions import RequestDataTooBig, ValidationError
from django.http import Http404
from rest_framework.exceptions import (
    APIException,
    NotAuthenticated,
    NotFound,
    ParseError,
    PermissionDenied,
    UnsupportedMediaType,
    ValidationError as DRFValidationError,
)
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from quickscale_core.runtime import QuickscaleSessionAuthentication
from quickscale_modules_orgs._view_context import (
    OrganizationContextMixin,
    _is_saas_mode,
)
from quickscale_modules_orgs._view_org_management import MemberManagementContextMixin
from quickscale_modules_orgs._view_serialization import (
    _form_error_data,
    _serialize_invitation,
    _serialize_membership,
    _serialize_organization,
    _serialize_role_choices,
    _validation_error_data,
)
from quickscale_modules_orgs.exceptions import (
    InvitationNotFoundError,
    MembershipNotFoundError,
    OrgsValidationError,
)
from quickscale_modules_orgs.forms import OrgSettingsForm, RoleChangeForm
from quickscale_modules_orgs.models import OrgRole
from quickscale_modules_orgs.permissions import (
    is_platform_operator,
    user_has_org_role,
)
from quickscale_modules_orgs.services import (
    organization_member_count,
    remove_member,
    revoke_invitation,
)


class _RequestBodyTooLarge(APIException):
    """A supplied body exceeded the shared in-memory request limit."""

    status_code = 413
    default_code = "request_too_large"
    default_detail = "Request body too large."


class OrgApiBaseView(OrganizationContextMixin, APIView):
    """Base view for all OrgApi* JSON endpoints.

    A DRF ``APIView`` with session authentication only, so DRF enforces CSRF
    on unsafe methods and every error goes through the one QuickScale
    exception handler the generated settings install (Module Conventions rule
    9).  ``AllowAny`` is deliberate: this base performs its own
    authentication and org-role checks below (the sanctioned pattern for a
    view that does), so its answers do not depend on the project's default
    DRF permissions.  The composed ``REST_FRAMEWORK`` defaults make the
    endpoints JSON-only (rule 9).  SaaS-mode gating, authentication, request
    parsing, and optional org-role access control keep their behaviour: solo
    mode hides the routes with a 404, an anonymous caller answers 401, and a
    caller below ``min_org_role`` answers 403.  The org-role logic stays here,
    on the sanctioned ``OrgApiBaseView``, not rewritten as a permission class.
    Bodyless actions call ``validate_optional_json_payload`` so an absent body
    is accepted while a supplied one still passes the JSON-only media-type and
    parser checks.

    Subclasses set ``min_org_role`` to an OrgRole value to enable
    org-scoped access gating. When ``min_org_role`` is None (the default),
    the view handles all orgs the user belongs to without scoping.
    """

    authentication_classes = [QuickscaleSessionAuthentication]
    permission_classes = [AllowAny]

    min_org_role: OrgRole | None = None

    #: Whether a role denial answers before a supplied-content parser error
    #: raised during session CSRF.  Bodyless actions, whose identifier comes
    #: from the URL, keep authorization first; payload-consuming actions keep
    #: the parser's standard 400/415 answer.
    role_check_precedes_content_errors = False

    def initial(self, request: Request, *args: Any, **kwargs: Any) -> None:
        """Run the module's access gates before the HTTP method handler."""
        if not _is_saas_mode():
            raise Http404("Org routes are hidden in solo mode.")

        try:
            super().initial(request, *args, **kwargs)
        except ParseError, UnsupportedMediaType:
            # Session authentication's CSRF check reads the body before this
            # base's role gate, and DRF resets the request user when an
            # authenticator raises.  Read the session user again for the role
            # precedence: a caller without the role still gets the role
            # denial, while an authorized caller keeps the parser's standard
            # 400/415 answer.
            if self.role_check_precedes_content_errors:
                session_user = get_user(request._request)
                if bool(session_user is not None and session_user.is_authenticated):
                    self._check_org_role(request, session_user)
            raise
        except RequestDataTooBig as error:
            if not self.role_check_precedes_content_errors:
                raise
            session_user = get_user(request._request)
            if bool(session_user is not None and session_user.is_authenticated):
                self._check_org_role(request, session_user)
            raise _RequestBodyTooLarge from error

        user = getattr(request, "user", None)
        if not bool(user is not None and getattr(user, "is_authenticated", False)):
            raise NotAuthenticated("Authentication required")

        self._check_org_role(request, user)

    def _check_org_role(self, request: Request, user: Any) -> None:
        """Attach the routed organization and enforce the role minimum."""
        if self.min_org_role is None:
            return

        try:
            organization = self.get_organization()
        except Http404 as error:
            raise PermissionDenied("Forbidden") from error

        request.org = organization
        if not user_has_org_role(user, organization, self.min_org_role):
            raise PermissionDenied("Forbidden")

    def _require_json_object(self, payload: Any) -> Mapping[str, Any]:
        """Return a JSON object payload or raise the shared shape error."""
        if not isinstance(payload, Mapping):
            raise DRFValidationError(
                {"non_field_errors": ["JSON object payload expected"]}
            )
        return payload

    def get_json_payload(self, request: Request) -> Mapping[str, Any]:
        """Return the request's JSON object payload or fail validation."""
        return self._require_json_object(request.data)

    def _supplied_body(self, request: Request) -> tuple[bytes, bool]:
        """Return the supplied body bytes and whether they exceed the limit.

        Django sizes its WSGI body stream from ``Content-Length``; Gunicorn
        exposes a chunked body as a terminated stream without that header, so
        ``request.body`` is empty while the server's stream holds the bytes.
        Read the terminated stream so a supplied body is not mistaken for an
        absent one, bounded by the same memory limit ``request.body`` uses; a
        project that sets ``DATA_UPLOAD_MAX_MEMORY_SIZE`` to ``None`` disables
        that bound, matching Django's own body handling.
        """
        try:
            body = request.body
        except RequestDataTooBig:
            return b"", True
        if body:
            return body, False

        meta = request._request.META
        try:
            content_length = int(meta.get("CONTENT_LENGTH") or 0)
        except TypeError, ValueError:
            content_length = 0
        if content_length or not meta.get("wsgi.input_terminated"):
            return b"", False

        stream = meta.get("wsgi.input")
        if stream is None:
            return b"", False

        max_size = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
        if max_size is None:
            return stream.read(), False
        supplied = stream.read(max_size + 1)
        return supplied, len(supplied) > max_size

    def validate_optional_json_payload(self, request: Request) -> None:
        """Validate a supplied body under the shared JSON-only policy.

        A bodyless action takes its identifier from the URL, so an empty byte
        body is valid input.  Any nonempty body, whitespace included, goes
        through the composed media-type and parser checks from the effective
        request boundary: an unsupported form body answers ``415``, malformed
        or non-object JSON answers ``400``, and an oversized JSON body answers
        the shared ``413`` before the handler mutates.  Reading the supplied
        bytes rather than ``request.data`` keeps the check independent of the
        transport's framing.
        """
        body, too_large = self._supplied_body(request)
        if not body and not too_large:
            return
        parser = request.negotiator.select_parser(request, request.parsers)
        if parser is None:
            raise UnsupportedMediaType(request.content_type)
        if too_large:
            raise _RequestBodyTooLarge
        payload = parser.parse(
            BytesIO(body),
            request.content_type,
            request.parser_context,
        )
        self._require_json_object(payload)


class OrgApiDetailView(OrgApiBaseView):
    """Return JSON metadata for the active organization."""

    min_org_role = OrgRole.VIEWER

    def get(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        del request, args, kwargs
        organization = self.get_organization()
        acting_membership = self.get_acting_membership()
        return Response(
            {
                "organization": _serialize_organization(
                    organization,
                    role=(
                        None if acting_membership is None else acting_membership.role
                    ),
                    member_count=organization_member_count(
                        organization=organization,
                    ),
                ),
                "actor": {
                    "role": (
                        None if acting_membership is None else acting_membership.role
                    ),
                    "is_owner_like": self.acting_user_is_owner_like(),
                },
            }
        )


class OrgApiMembersView(OrgApiBaseView, MemberManagementContextMixin):
    """Return JSON members and pending invitations for org admins."""

    min_org_role = OrgRole.ADMIN

    def get(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        del request, args, kwargs
        owner_like = self.acting_user_is_owner_like()
        acting_membership = self.get_acting_membership()
        return Response(
            {
                "organization": _serialize_organization(self.get_organization()),
                "actor": {
                    "role": (
                        None if acting_membership is None else acting_membership.role
                    ),
                    "is_owner_like": owner_like,
                },
                "members": [
                    _serialize_membership(membership)
                    for membership in self.get_memberships()
                ],
                "pending_invitations": [
                    _serialize_invitation(invitation)
                    for invitation in self.get_pending_invitations()
                ],
                "role_choices": _serialize_role_choices(
                    RoleChangeForm.available_role_choices(owner_like=owner_like)
                ),
            }
        )


class OrgApiMemberRoleView(OrgApiBaseView, MemberManagementContextMixin):
    """Update a member role from a JSON payload."""

    min_org_role = OrgRole.ADMIN

    def post(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        del args
        payload = self.get_json_payload(request)

        try:
            membership = self.get_membership_for_action(kwargs["membership_id"])
        except ValidationError as error:
            raise DRFValidationError(_validation_error_data(error)) from error
        except Http404 as error:
            raise NotFound("Member not found") from error

        form = RoleChangeForm(
            payload,
            target_membership=membership,
            acting_membership=self.get_acting_membership(),
            acting_user_is_superuser=is_platform_operator(request.user),
        )
        if not form.is_valid():
            raise DRFValidationError(_form_error_data(form))

        try:
            updated_membership = form.save()
        except ValidationError as error:
            raise DRFValidationError(_validation_error_data(error)) from error
        return Response({"member": _serialize_membership(updated_membership)})


class OrgApiMemberRemoveView(OrgApiBaseView, MemberManagementContextMixin):
    """Remove an organization member.

    The member comes from the URL; an absent body is accepted and a supplied
    body must pass the shared JSON policy before the removal runs.
    """

    min_org_role = OrgRole.ADMIN
    role_check_precedes_content_errors = True

    def post(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        del args
        self.validate_optional_json_payload(request)
        try:
            membership = self.get_membership_for_action(kwargs["membership_id"])
        except ValidationError as error:
            raise DRFValidationError(_validation_error_data(error)) from error
        except Http404 as error:
            raise NotFound("Member not found") from error

        acting_membership = self.get_acting_membership()
        removed_member_id = membership.pk
        try:
            remove_member(
                organization=self.get_organization(),
                membership=membership,
                actor_role=(
                    acting_membership.role if acting_membership is not None else None
                ),
                actor_is_operator=is_platform_operator(request.user),
            )
        except MembershipNotFoundError as error:
            raise NotFound("Member not found") from error
        except OrgsValidationError as error:
            raise DRFValidationError(error.errors) from error
        return Response({"status": "removed", "member_id": removed_member_id})


class OrgApiRevokeInvitationView(OrgApiBaseView, MemberManagementContextMixin):
    """Revoke an active pending organization invitation.

    The invitation comes from the URL; an absent body is accepted and a
    supplied body must pass the shared JSON policy before the revoke runs.
    """

    min_org_role = OrgRole.ADMIN
    role_check_precedes_content_errors = True

    def post(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        del args
        self.validate_optional_json_payload(request)
        try:
            revoked_id = revoke_invitation(
                organization=self.get_organization(),
                invitation_id=kwargs["invitation_id"],
            )
        except InvitationNotFoundError as error:
            raise NotFound("Not found.") from error
        return Response({"status": "revoked", "invitation_id": revoked_id})


class OrgApiSettingsView(OrgApiBaseView):
    """Update the active organization's display name and slug from JSON."""

    min_org_role = OrgRole.ADMIN

    def post(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        del args, kwargs
        payload = self.get_json_payload(request)

        form = OrgSettingsForm(payload, instance=self.get_organization())
        if not form.is_valid():
            raise DRFValidationError(_form_error_data(form))

        organization = form.save()
        return Response({"organization": _serialize_organization(organization)})
