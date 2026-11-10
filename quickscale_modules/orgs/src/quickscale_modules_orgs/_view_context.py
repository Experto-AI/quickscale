"""Shared SaaS-mode gating and organization-resolution mixins for org views.

``views.py`` re-exports these names (Module Conventions rule 28) so the prior
``quickscale_modules_orgs.views`` import paths keep resolving.
"""

from __future__ import annotations

from typing import Any, cast

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404

from quickscale_modules_orgs import services
from quickscale_modules_orgs.models import Organization, OrganizationMembership
from quickscale_modules_orgs.permissions import is_platform_operator


def _is_saas_mode() -> bool:
    # QUICKSCALE_ORGS_MODE is guaranteed by the boot guard in
    # QuickscaleOrgsConfig.ready() — direct access, no fallback.
    return settings.QUICKSCALE_ORGS_MODE == "saas"


class SaasModeRequiredMixin:
    """Return 404 when a SaaS-only page is requested in solo mode."""

    def dispatch(
        self,
        request: HttpRequest,
        *args: Any,
        **kwargs: Any,
    ) -> HttpResponse:
        if not _is_saas_mode():
            raise Http404("Org routes are hidden in solo mode.")
        next_dispatch = getattr(super(), "dispatch")
        return cast(HttpResponse, next_dispatch(request, *args, **kwargs))


class OrganizationContextMixin:
    """Resolve the active organization and acting membership for the current view."""

    request: HttpRequest
    kwargs: dict[str, Any]
    _organization: Organization | None = None
    _acting_membership: OrganizationMembership | None = None
    _acting_membership_loaded = False

    def get_organization(self) -> Organization:
        """Return the route's organization, falling back to the request's.

        A management route carries its organization in the URL, and that is
        the one the page acts on: during a VIEW-AS debug session the
        middleware also sets ``request.org`` to the impersonated organization,
        so preferring the request context would edit the wrong tenant
        (tech audit ``viewas-overrides-management-org``).  A route without a
        slug falls back to the middleware-resolved ``request.org``, and a
        route whose slug the request context already holds uses it without a
        second lookup.
        """
        if self._organization is not None:
            return self._organization

        organization = getattr(self.request, "org", None)
        org_slug = self.kwargs.get("org_slug")
        if org_slug:
            if isinstance(organization, Organization) and organization.slug == org_slug:
                self._organization = organization
                return organization
            self._organization = get_object_or_404(Organization, slug=org_slug)
            return self._organization

        if isinstance(organization, Organization):
            self._organization = organization
            return organization

        raise Http404("Organization not found.")

    def get_acting_membership(self) -> OrganizationMembership | None:
        if self._acting_membership_loaded:
            return self._acting_membership

        # A platform operator has no acting membership and must not resolve the
        # route organization just to learn that; a non-operator needs it.
        if is_platform_operator(self.request.user):
            self._acting_membership_loaded = True
            self._acting_membership = None
            return None

        self._acting_membership = services.acting_membership(
            organization=self.get_organization(),
            user=self.request.user,
        )
        self._acting_membership_loaded = True
        return self._acting_membership

    def acting_user_is_owner_like(self) -> bool:
        return services.is_owner_like(
            user=self.request.user,
            membership=self.get_acting_membership(),
        )
