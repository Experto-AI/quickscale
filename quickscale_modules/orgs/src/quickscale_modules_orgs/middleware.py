"""Tenant resolution middleware for QuickScale organizations.

Single-URL session-based middleware contract without slug fallback.

**Solo mode** — each authenticated user gets their personal org.

**Saas mode** — org is resolved from ``request.session[ACTIVE_ORG_SESSION_KEY]``:

* **Session org present and valid** — ``request.org`` and the ContextVar
  are populated from the session.  The middleware does NOT hold a
  request-long transaction or issue ``SET LOCAL``; callers that require
  DB-level RLS manage their own ``transaction.atomic()`` +
  ``tenant_context()``.
* **No session org** — the request is redirected to ``/orgs/``. Unknown org
  subpaths fail closed (go through org resolution) rather than bypassing.
  Paths a module declares through the ``non_tenant_paths`` capability are
  site-wide surface reading no tenant-scoped row: they pass without tenant
  resolution in either mode and their views own their guard.

Org-management paths (owned by the orgs module) pass through without
org resolution — the views own access control for those routes.

``RestoreMaintenanceMiddleware`` (registered before ``TenantMiddleware``)
serves a 503 maintenance page while a database restore's replay marker is
pending — and while the marker state cannot be read at all — so an
already-running process stops serving restored state until the restore's
purge re-application completes and the marker clears.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from typing import cast

from django.conf import settings
from django.db import DatabaseError, InterfaceError
from django.http import (
    HttpRequest,
    HttpResponse,
    HttpResponseForbidden,
)
from django.shortcuts import redirect
from django.urls import NoReverseMatch, get_script_prefix, reverse

from quickscale_core.runtime import collect_capabilities

from ._constants import ACTIVE_ORG_SESSION_KEY

from .current_org import (
    clear_current_org,
    reset_current_org_id,
    set_current_org,
    set_current_org_id,
)
from .models import (
    Organization,
    OrganizationMembership,
    OrganizationPurgeHistory,
)
from .permissions import is_platform_operator

logger = logging.getLogger(__name__)

EXEMPT_PATH_PREFIXES = ("/accounts/", "/admin/", "/healthcheck/", "/ready/")

#: Paths the restore-maintenance guard never intercepts.  Only liveness
#: bypasses: ``/healthcheck/`` stays independent of the database (D8), so it
#: must answer while a restore runs and must not pay for a marker read.
#: ``/ready/`` deliberately does not bypass — readiness answers 503 while
#: the replay marker is pending.  Every other path the guard sees (pages,
#: admin, accounts, APIs) receives the maintenance response.
MAINTENANCE_BYPASS_PATH_PREFIXES = ("/healthcheck/",)

MAINTENANCE_PAGE = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Maintenance in progress</title></head>
<body>
<h1>Maintenance in progress</h1>
<p>A database restore is in progress. This site will return to service
once the restore completes; please try again shortly.</p>
</body>
</html>
"""

GetResponse = Callable[[HttpRequest], HttpResponse]


def _restore_replay_pending() -> bool:
    """Return whether the restore-level replay marker row is still pending.

    One bounded existence read on the marker row's unique organization
    identity: the restore writes that reserved sentinel row — even when
    no purge row is known — and clears it only after re-applying every
    recorded purge, in the same transaction that flags and unflags the
    known rows.  The sentinel is therefore the authoritative
    restore-in-progress signal for serving, and the lookup stays a
    unique-index probe however long the retained purge history grows.
    (The deploy-blocking system check still reads every pending flag so
    it can name the affected organizations.)
    """
    from ._purge_history import REPLAY_PENDING_ORGANIZATION_ID

    return OrganizationPurgeHistory.objects.filter(
        organization_id=REPLAY_PENDING_ORGANIZATION_ID,
        replay_pending=True,
    ).exists()


def _maintenance_response() -> HttpResponse:
    return HttpResponse(MAINTENANCE_PAGE, status=503)


class RestoreMaintenanceMiddleware:
    """Serve 503 while a database restore's replay marker is pending.

    Registered before ``TenantMiddleware`` so no tenant resolution,
    redirect, or personal-org creation runs ahead of the guard.  The
    marker is re-read on every non-bypass request (one inexpensive
    existence query), never cached at startup: a process that was already
    running when the separate restore process set the marker starts
    answering 503 on its next request, and resumes serving on the next
    request after the marker clears.

    An absent marker (the read succeeds and finds nothing pending) passes
    the request through.  Unavailable evidence — the read itself fails,
    for example because the database is unreachable or the purge-history
    schema is not installed yet — is not treated as absent: the guard
    logs the failure and serves the maintenance response, fail-closed.
    """

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if self._is_bypass_path(request.path_info):
            return self.get_response(request)
        try:
            pending = _restore_replay_pending()
        except DatabaseError, InterfaceError:
            logger.warning(
                "Restore replay state unavailable; serving maintenance response",
                exc_info=True,
            )
            return _maintenance_response()
        if pending:
            return _maintenance_response()
        return self.get_response(request)

    @staticmethod
    def _is_bypass_path(path: str) -> bool:
        return any(
            path.startswith(prefix) for prefix in MAINTENANCE_BYPASS_PATH_PREFIXES
        )


def _path_info(reversed_url: str) -> str:
    """Return *reversed_url* in the same coordinate system as ``path_info``.

    ``reverse`` returns a script-prefixed URL, while the middleware receives
    ``request.path_info`` without the script prefix; a deployment under
    ``SCRIPT_NAME`` must strip that prefix before comparing paths.
    """
    script_prefix = get_script_prefix()
    if script_prefix != "/" and reversed_url.startswith(script_prefix):
        return "/" + reversed_url[len(script_prefix) :]
    return reversed_url


def _orgs_index_prefix() -> str | None:
    """Return the orgs module's index path reversed from its URL name.

    ``None`` when the orgs URLs are not mounted (the module is installed but
    switched off), so the middleware has no management or redirect surface.
    """
    try:
        return _path_info(reverse("quickscale_orgs:index"))
    except NoReverseMatch:
        return None


def _orgs_new_prefix() -> str | None:
    """Return the orgs creation path reversed from its URL name."""
    try:
        return _path_info(reverse("quickscale_orgs:new"))
    except NoReverseMatch:
        return None


def _orgs_api_prefix() -> str | None:
    """Return the orgs JSON API prefix reversed from its URL name."""
    try:
        return _path_info(reverse("quickscale_orgs:api_list_create"))
    except NoReverseMatch:
        return None


def _orgs_index_redirect() -> str | None:
    """Return the browser-facing orgs index URL for a redirect.

    Unlike the comparison prefixes, a redirect target must keep the script
    prefix: the browser resolves it against the deployment root.
    """
    try:
        return reverse("quickscale_orgs:index")
    except NoReverseMatch:
        return None


class OrganizationRequest(HttpRequest):
    """HttpRequest carrying the resolved organization for the request cycle."""

    org: Organization | None


class TenantMiddleware:
    """Attach request.org and set the ContextVar for org-scoped requests.

    Phase 3: the middleware sets ``request.org`` and the ContextVar but
    does NOT hold a request-long transaction or issue SET LOCAL.  Callers
    that need DB-level ``app.current_org_id`` (e.g. RLS-protected queries)
    must wrap their operations in ``transaction.atomic()`` +
    ``tenant_context()`` explicitly.

    **Solo mode** — each authenticated user gets their personal org.

    **Saas mode** — org is resolved from ``request.session[ACTIVE_ORG_SESSION_KEY]``:

    * **No active org** — redirect to ``/orgs/`` (declared ``non_tenant_paths``
      pass through without resolution).
    * **Valid member org** — ``request.org`` and the ContextVar are set.
    * **Non-member org in session** — the session key is cleared and a 403
      is returned.

    Orgs-module management paths (``/orgs/``, ``/orgs/new/``,
    ``/orgs/invitations/...``, ``/orgs/<slug>/``, ``/orgs/<slug>/members/...``,
    ``/orgs/<slug>/settings/``, ``/orgs/<slug>/select/``, and all
    ``/orgs/api/...``) pass through without org resolution — the views own
    membership and access control for those routes.

    All other paths under ``/orgs/<slug>/`` go through org resolution
    (fail-closed).  Unknown segments are not treated as management bypass.
    """

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response
        self._site_wide_prefixes: tuple[str, ...] | None = None

    def __call__(self, request: HttpRequest) -> HttpResponse:
        org_request = cast(OrganizationRequest, request)
        clear_current_org(org_request)
        reset_current_org_id()

        if self._is_exempt_path(org_request.path_info):
            return self.get_response(org_request)
        if not self._is_authenticated_user(org_request):
            return self.get_response(org_request)

        # VIEW-AS debug override: superuser-initiated debug session
        # takes priority over normal solo/saas resolution.  This runs
        # after the exempt-path and auth checks but before solo/saas
        # branching so that debug sessions work in both modes.
        debug_org = self._resolve_debug_org(org_request)
        if debug_org is not None:
            return self._call_with_org(org_request, debug_org)

        # Site-wide paths declared through the ``non_tenant_paths``
        # capability pass without tenant resolution in either mode: their
        # views own their guard and read no tenant-scoped row, so a refused
        # request must not resolve or create a tenant first.
        if self._is_non_tenant_path(org_request.path_info):
            return self.get_response(org_request)

        if self._is_saas_mode():
            return self._handle_saas_request(org_request)
        return self._handle_solo_request(org_request)

    # ------------------------------------------------------------------
    # Solo
    # ------------------------------------------------------------------

    def _handle_solo_request(self, request: OrganizationRequest) -> HttpResponse:
        organization = self._get_personal_org(request)
        return self._call_with_org(request, organization)

    # ------------------------------------------------------------------
    # Saas
    # ------------------------------------------------------------------

    def _handle_saas_request(self, request: OrganizationRequest) -> HttpResponse:
        # Orgs-module management paths pass through without org resolution.
        # All other paths resolve the org from the session (fail-closed).
        if self._is_org_management_path(request.path_info):
            return self.get_response(request)

        active_org_id = request.session.get(ACTIVE_ORG_SESSION_KEY)
        if active_org_id is not None:
            organization = self._resolve_session_org(active_org_id)
            if organization is not None:
                if not is_platform_operator(request.user) and not self._is_org_member(
                    request.user, organization
                ):
                    request.session.pop(ACTIVE_ORG_SESSION_KEY, None)
                    return HttpResponseForbidden()
                return self._call_with_org(request, organization)
            # Stale/invalid session org — clear and fall through to fallback.
            request.session.pop(ACTIVE_ORG_SESSION_KEY, None)

        # No session org — redirect to the orgs module's index route.
        index = _orgs_index_redirect()
        if index is None:
            return self.get_response(request)
        return redirect(index)

    def _is_non_tenant_path(self, path: str) -> bool:
        """Return whether *path* is declared site-wide surface."""
        return any(path.startswith(prefix) for prefix in self._non_tenant_prefixes())

    def _non_tenant_prefixes(self) -> tuple[str, ...]:
        """Return the declared site-wide prefixes in ``path_info`` terms."""
        if self._site_wide_prefixes is None:
            prefixes: list[str] = []
            for entry in collect_capabilities("non_tenant_paths"):
                if not isinstance(entry, str):
                    raise ValueError(
                        "Capability 'non_tenant_paths' entries must be path strings."
                    )
                prefixes.append(_path_info(entry))
            self._site_wide_prefixes = tuple(prefixes)
        return self._site_wide_prefixes

    @staticmethod
    def _resolve_session_org(org_id: object) -> Organization | None:
        """Look up an organization by the session-stored ID.

        Accepts ``str`` (JSON-serialized UUID) or raw ``uuid.UUID`` and
        returns ``None`` when the row does not exist or the ID is invalid.
        """
        if isinstance(org_id, str):
            try:
                org_id = uuid.UUID(org_id)
            except ValueError, AttributeError:
                return None
        if not isinstance(org_id, uuid.UUID):
            return None
        try:
            return Organization.objects.get(pk=org_id)
        except Organization.DoesNotExist:
            return None

    @staticmethod
    def _is_org_member(user: object, organization: Organization) -> bool:
        """Return ``True`` when *user* has a membership row for *organization*."""
        return OrganizationMembership.objects.filter(
            user=user,
            organization=organization,
        ).exists()

    # ------------------------------------------------------------------
    # Shared helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _get_personal_org(request: OrganizationRequest) -> Organization:
        return Organization.objects.create_personal_for(request.user)

    def _call_with_org(
        self,
        request: OrganizationRequest,
        organization: Organization,
    ) -> HttpResponse:
        set_current_org(request, organization)
        set_current_org_id(organization.pk)
        try:
            return self.get_response(request)
        finally:
            clear_current_org(request)
            reset_current_org_id()

    @staticmethod
    def _is_authenticated_user(request: HttpRequest) -> bool:
        user = getattr(request, "user", None)
        return bool(user is not None and user.is_authenticated)

    @staticmethod
    def _resolve_debug_org(request: OrganizationRequest) -> Organization | None:
        """Resolve a VIEW-AS debug session org, or return ``None``.

        Checks the ``DEBUG_AS_ORG_SESSION_KEY`` in the session.
        Returns the resolved ``Organization`` when the session key is
        present, the org exists, and the current user is a superuser.
        Stale/invalid keys and non-superuser sessions are cleared safely.

        Returns ``None`` when the request has no session attribute
        (e.g. bare ``RequestFactory`` requests or middleware-level tests).
        """
        session = getattr(request, "session", None)
        if session is None:
            return None
        from ._debug import get_debug_as_org

        return get_debug_as_org(request)

    @staticmethod
    def _is_exempt_path(path: str) -> bool:
        return any(path.startswith(prefix) for prefix in EXEMPT_PATH_PREFIXES)

    @staticmethod
    def _is_org_management_path(path: str) -> bool:
        """Return True for paths owned by the orgs module (bypass org resolution).

        Management paths skip middleware org resolution because the views
        own access control.  All other paths under the orgs index prefix go
        through org resolution (fail-closed).  The prefixes are reversed from
        the orgs module's own URL names (Module Conventions rule 41), so a
        mount change reaches this guard automatically.
        """
        index = _orgs_index_prefix()
        new = _orgs_new_prefix()
        api = _orgs_api_prefix()
        if index is None or new is None or api is None:
            # The orgs URLs are not mounted; nothing is orgs management.
            return False

        # The orgs index, the creation page, and invitations are management.
        invitations = f"{index}invitations/"
        if path == index or path.startswith(new) or path.startswith(invitations):
            return True

        # All orgs JSON API paths are orgs-module owned.
        if path.startswith(api):
            return True

        # The slugless banner exit is the one root debug route; admit only
        # its exact reversed path so an organization slug named ``debug``
        # keeps normal resolution.
        try:
            debug_exit = _path_info(reverse("quickscale_orgs:debug_exit_root"))
        except NoReverseMatch:
            debug_exit = None
        if debug_exit is not None and path == debug_exit:
            return True

        # For the org-scoped pages under the index prefix, inspect what
        # follows the mount, relative to the mount itself, so a nested mount
        # keeps the same classification.
        if path.startswith(index):
            remainder = path[len(index) :].strip("/")
            if not remainder:
                # The org dashboard path exactly — org dashboard (management)
                return True

            segments = remainder.split("/")
            if len(segments) < 2:
                # The slug with no sub-path — org dashboard (management)
                return True

            # segments[0] is the slug; segments[1] follows it.
            next_segment = segments[1]
            # Known management sub-paths.
            if next_segment in ("members", "settings", "select"):
                return True
            # VIEW-AS debug paths — bypass org resolution so the debug
            # views can activate/exit without an active session org.
            if next_segment == "debug" and len(segments) >= 3:
                return True
            # Unknown segment — fail closed: resolve org instead of bypassing.
            return False

        return False

    @staticmethod
    def _is_saas_mode() -> bool:
        # QS_ORGS_MODE is guaranteed by the boot guard in
        # QuickscaleOrgsConfig.ready() — direct access, no fallback.
        return settings.QS_ORGS_MODE == "saas"
