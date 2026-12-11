"""Shared helpers for VIEW-AS debug mode (superuser-only org impersonation).

This module provides the session/audit primitives used by middleware, views,
admin affordances, and the debug banner to coordinate the VIEW-AS operator
debug runtime slice.  Every function enforces the superuser-only invariant
and logs activation/exit/resolved-use events through stdlib logging with
stable structured ``extra`` fields.
"""

from __future__ import annotations

import uuid

import logging

from django.http import HttpRequest

from ._audit import organization_audit_ref
from ._constants import DEBUG_AS_ORG_SESSION_KEY
from .models import Organization
from .permissions import is_platform_operator

# Module Conventions rule 46: a private file logs on its facade's channel.
logger = logging.getLogger("quickscale_modules_orgs.debug_views")


def _resolve_debug_org_id(org_id: object) -> uuid.UUID | None:
    """Safely parse a session-stored org ID to a UUID, or return None."""
    if isinstance(org_id, uuid.UUID):
        return org_id
    if isinstance(org_id, str):
        try:
            return uuid.UUID(org_id)
        except ValueError, AttributeError:
            return None
    return None


def get_debug_as_org(request: HttpRequest) -> Organization | None:
    """Return the active VIEW-AS organization, or ``None``.

    Looks up the org from the session key.  Returns ``None`` (and clears
    stale/invalid keys) when:
    * No debug session key is set.
    * The stored org UUID does not match an existing ``Organization`` row
      (the value is kept for the exit route's audit and never resolves).
    * The current user is not a superuser (defence-in-depth — clears the
      key and logs a warning).
    """
    session = getattr(request, "session", None)
    if session is None:
        return None
    raw_org_id = session.get(DEBUG_AS_ORG_SESSION_KEY)
    if raw_org_id is None:
        return None

    # Safely parse the session value to a UUID.
    parsed = _resolve_debug_org_id(raw_org_id)
    if parsed is None:
        request.session.pop(DEBUG_AS_ORG_SESSION_KEY, None)
        return None

    # Resolve the org row.  A missing row never resolves; keep the session
    # value so the operator's exit route can clear it and record the stable
    # organization reference.
    try:
        organization = Organization.objects.get(pk=parsed)
    except Organization.DoesNotExist:
        logger.warning(
            "VIEW-AS organization missing actor=%s organization_ref=%s path=%s",
            getattr(getattr(request, "user", None), "pk", None),
            organization_audit_ref(parsed),
            getattr(request, "path", "") or "",
            extra={
                "user_id": getattr(getattr(request, "user", None), "pk", None),
                "org_id": str(parsed),
                "organization_ref": organization_audit_ref(parsed),
                "path": getattr(request, "path", "") or "",
            },
        )
        return None

    # Superuser-only invariant.
    user = getattr(request, "user", None)
    if not is_platform_operator(user):
        request.session.pop(DEBUG_AS_ORG_SESSION_KEY, None)
        logger.warning(
            "Cleared debug-as session for non-superuser actor=%s organization=%s "
            "organization_ref=%s path=%s",
            getattr(user, "pk", None),
            organization.name,
            organization_audit_ref(organization.pk),
            getattr(request, "path", "") or "",
            extra={
                "user_id": getattr(user, "pk", None),
                "org_id": str(parsed),
                "org_name": organization.name,
                "organization_ref": organization_audit_ref(organization.pk),
                "path": getattr(request, "path", "") or "",
            },
        )
        return None

    logger.debug(
        "VIEW-AS resolved for request actor=%s organization=%s "
        "organization_ref=%s path=%s",
        getattr(user, "pk", None),
        organization.name,
        organization_audit_ref(organization.pk),
        getattr(request, "path", "") or "",
        extra={
            "user_id": getattr(user, "pk", None),
            "org_id": str(organization.pk),
            "org_name": organization.name,
            "org_slug": organization.slug,
            "organization_ref": organization_audit_ref(organization.pk),
            "path": getattr(request, "path", "") or "",
        },
    )
    return organization


def set_debug_as_org(request: HttpRequest, organization: Organization) -> None:
    """Activate VIEW-AS debug mode for *organization*.

    Stores the org PK in the session.  Logs an ``INFO`` event with
    stable structured ``extra`` fields.  The caller is responsible for
    the platform-operator check (views enforce it via ``is_platform_operator``).
    """
    request.session[DEBUG_AS_ORG_SESSION_KEY] = str(organization.pk)
    logger.info(
        "VIEW-AS debug mode activated actor=%s organization=%s "
        "organization_ref=%s path=%s",
        getattr(request.user, "pk", None),
        organization.name,
        organization_audit_ref(organization.pk),
        getattr(request, "path", "") or "",
        extra={
            "user_id": getattr(request.user, "pk", None),
            "org_id": str(organization.pk),
            "org_name": organization.name,
            "org_slug": organization.slug,
            "organization_ref": organization_audit_ref(organization.pk),
            "path": getattr(request, "path", "") or "",
        },
    )


def clear_debug_as_org(request: HttpRequest) -> None:
    """Deactivate VIEW-AS debug mode.

    Removes the session key and logs an ``INFO`` event when a debug
    session was active.
    """
    org_id = request.session.pop(DEBUG_AS_ORG_SESSION_KEY, None)
    if org_id is not None:
        parsed = _resolve_debug_org_id(org_id)
        organization = "-"
        organization_slug: str | None = None
        organization_ref = organization_audit_ref(parsed) if parsed is not None else "-"
        if parsed is not None:
            target = (
                Organization.objects.filter(pk=parsed).values("name", "slug").first()
            )
            if target is not None:
                organization = target["name"]
                organization_slug = target["slug"]
        logger.info(
            "VIEW-AS debug mode exited actor=%s organization=%s "
            "organization_ref=%s path=%s",
            getattr(request.user, "pk", None),
            organization,
            organization_ref,
            getattr(request, "path", "") or "",
            extra={
                "user_id": getattr(request.user, "pk", None),
                "org_id": str(parsed) if parsed is not None else None,
                "org_name": organization if organization != "-" else None,
                "org_slug": organization_slug,
                "organization_ref": (
                    organization_ref if organization_ref != "-" else None
                ),
                "path": getattr(request, "path", "") or "",
            },
        )


def is_debug_as_active(request: HttpRequest) -> bool:
    """Return ``True`` when a valid VIEW-AS debug session is active.

    Lightweight check — does not resolve the org row from the database.
    Callers that need the resolved org should use :func:`get_debug_as_org`.
    """
    org_id = request.session.get(DEBUG_AS_ORG_SESSION_KEY)
    if org_id is None:
        return False
    user = getattr(request, "user", None)
    return is_platform_operator(user)
