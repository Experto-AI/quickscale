"""Authorized organization-scope resolution for the orgs Django admin.

Private sibling of :mod:`quickscale_modules_orgs.admin`.  It owns the one
authorized selector behind every org-scoped admin view — VIEW-AS debug
session, explicit request selection, retained session selection and the
platform-operator default — the helpers that deny, clear and persist those
selections, and the ``_org_db_context`` wrapper that enters the validated
scope.  Section ``Generalized org-scoped admin base`` keeps the resolution
policy in one place: tenant admins get automatic org-scoped querysets and
view wrappers that resolve the active org through that selector:

  1. VIEW-AS debug session (superuser override)
  2. Explicit request selection (POST form field or GET list filter)
  3. Session persistence (ACTIVE_ORG_SESSION_KEY)

A SaaS-mode selection is owner-only: only the platform operator (an
authenticated superuser) may resolve an organization scope.  Outside SaaS, an
existing permitted staff path also requires membership in the selected
organization.  A denied explicit selection fails closed without replacing the
retained scope.  A nonexistent or malformed retained selection is cleared; a
valid SaaS workspace selection stays available to the tenant routes even while
the admin refuses its use.  Successful switches and denials are recorded with
the actor, organization, a redaction-safe reference and the request path.

When those sources resolve no org, a platform operator falls back to the
System organization, or to the sole non-personal organization, and sees an
"organization not selected" notice.  Every other unresolved case keeps the
admin fail-closed (empty queryset).

``admin.py`` re-exports every name this module defines, so the public admin
import path and behavior stay unchanged.  The audit recorder it calls stays
defined in the facade because the shipped admin-scope content check reads its
log message there.
"""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import Iterator
from typing import Any

from django.conf import settings
from django.contrib import messages

from ._constants import ACTIVE_ORG_SESSION_KEY
from ._debug import get_debug_as_org
from .current_org import org_scope
from .models import Organization, OrganizationMembership
from .permissions import is_platform_operator


def _is_saas_mode() -> bool:
    """Return whether the orgs runtime is in SaaS mode."""
    return settings.QS_ORGS_MODE == "saas"


def _malformed_changelist_org_filter(request: Any) -> bool:
    """Return whether the changelist carries a malformed org filter value.

    The changelist filter can repeat ``organization__id__exact``; every
    present value must be a non-empty UUID.  This runs before the authorized
    selector so a malformed value cannot be dropped by Django's related-field
    filter or preceded by a VIEW-AS/session write.
    """
    for raw in request.GET.getlist("organization__id__exact"):
        if raw is None or str(raw).strip() == "":
            return True
        try:
            uuid.UUID(str(raw))
        except ValueError, AttributeError, TypeError:
            return True
    return False


def _admin_org_scope_denial_reason(
    request: Any,
    org_id: uuid.UUID,
) -> str | None:
    """Return why the request actor may not use *org_id*, or ``None``.

    In SaaS mode the owner-only boundary applies: only the platform operator
    (an authenticated superuser) may select or retain an organization scope.
    Outside SaaS an existing permitted staff path must also hold a membership
    in the selected organization.  A platform operator's selection must name
    an existing organization.  Anything else fails closed.
    """
    user = getattr(request, "user", None)
    if not Organization.objects.filter(pk=org_id).exists():
        return "organization-not-found"
    if is_platform_operator(user):
        return None
    if _is_saas_mode():
        return "saas-owner-only"
    if not bool(getattr(user, "is_authenticated", False)):
        return "unauthenticated"
    if getattr(user, "pk", None) is None:
        return "actor-without-pk"
    if OrganizationMembership.objects.filter(
        user=user,
        organization_id=org_id,
    ).exists():
        return None
    return "membership-required"


def _clear_admin_session_org(request: Any) -> None:
    """Remove a retained admin selection that can no longer be used."""
    try:
        request.session.pop(ACTIVE_ORG_SESSION_KEY, None)
    except AttributeError, TypeError, RuntimeError:
        pass


def _explicit_org_selection(request: Any) -> tuple[bool, uuid.UUID | None]:
    """Return whether an explicit org selection is present, and its UUID.

    Consults:
    * ``request.POST['organization']`` — add/change form submission.
    * ``request.GET['organization__id__exact']`` — changelist list filter.

    The first non-empty value decides the request: a malformed value is a
    present-but-invalid selection, not an absent one, so the caller can refuse
    it instead of falling back to a retained or default scope.
    """
    missing = object()
    candidates: tuple[Any, ...] = (
        request.POST.get("organization", missing),
        request.GET.get("organization__id__exact", missing),
    )
    for raw in candidates:
        if raw is missing:
            continue
        if raw is None or str(raw).strip() == "":
            return True, None
        try:
            return True, uuid.UUID(str(raw))
        except ValueError, AttributeError, TypeError:
            return True, None
    return False, None


def _explicit_org_from_request(request: Any) -> uuid.UUID | None:
    """Return the parsed explicit org selection, or ``None``.

    The first non-empty value decides the request; empty sources are skipped.
    """
    present, parsed = _explicit_org_selection(request)
    del present
    return parsed


def _persist_org_to_session(request: Any, org_id: uuid.UUID) -> None:
    """Persist *org_id* to the session so subsequent requests remember it."""
    try:
        request.session[ACTIVE_ORG_SESSION_KEY] = str(org_id)
        if callable(getattr(request.session, "save", None)):
            request.session.save()
    except AttributeError, TypeError, RuntimeError:
        pass


def _resolve_active_org_id(request: Any) -> uuid.UUID | None:
    """Return the authorized org UUID for the current request.

    Priority:
    1. **VIEW-AS debug session** — superuser override (resolved via
       :func:`~._debug.get_debug_as_org`, which enforces the superuser
       boundary itself).
    2. **Explicit request selection** — GET filter or POST form field
       (see :func:`_explicit_org_from_request`).  The selection is
       authorized before it is persisted to the session.
    3. **Session persistence** — ``ACTIVE_ORG_SESSION_KEY`` from a prior
       explicit selection, authorized again on every request.

    SaaS mode is owner-only: only the platform operator may resolve a
    scope.  Outside SaaS a non-operator must hold a membership in the
    selected organization.  A denied selection returns ``None`` and fails
    closed.  A nonexistent or malformed retained selection is cleared; a valid
    SaaS workspace selection remains available to the tenant routes even while
    the admin refuses its use.  Successful switches and denied requests are
    recorded with the actor, organization, a redaction-safe reference and the
    request path.
    """
    # The recorder stays defined in the public admin module because the shipped
    # content check reads its log message there; resolve it at call time so the
    # facade re-export stays one-way.
    from .admin import _record_admin_org_scope

    request._admin_org_scope_denied = False  # type: ignore[attr-defined]
    request._admin_org_scope_malformed = False  # type: ignore[attr-defined]

    # Priority 1: VIEW-AS debug session (superuser override).  Its activation
    # and non-superuser refusal are audited by the debug helpers.
    debug_org = get_debug_as_org(request)
    if debug_org is not None:
        return debug_org.pk

    # Priority 2: explicit request selection.
    present, explicit = _explicit_org_selection(request)
    if present:
        if explicit is None:
            request._admin_org_scope_denied = True  # type: ignore[attr-defined]
            request._admin_org_scope_malformed = True  # type: ignore[attr-defined]
            _record_admin_org_scope(
                request,
                None,
                allowed=False,
                reason="malformed-selection",
            )
            return None
        denial = _admin_org_scope_denial_reason(request, explicit)
        if denial is None:
            _persist_org_to_session(request, explicit)
            _record_admin_org_scope(request, explicit, allowed=True)
            return explicit
        request._admin_org_scope_denied = True  # type: ignore[attr-defined]
        _record_admin_org_scope(
            request,
            explicit,
            allowed=False,
            reason=denial,
        )
        return None

    # Priority 3: session persistence.
    missing = object()
    raw = request.session.get(ACTIVE_ORG_SESSION_KEY, missing)
    if raw is missing:
        return None
    if raw is None or str(raw).strip() == "":
        request._admin_org_scope_denied = True  # type: ignore[attr-defined]
        request._admin_org_scope_malformed = True  # type: ignore[attr-defined]
        _clear_admin_session_org(request)
        _record_admin_org_scope(
            request,
            None,
            allowed=False,
            reason="malformed-selection",
        )
        return None
    try:
        org_id = uuid.UUID(str(raw))
    except ValueError, AttributeError, TypeError:
        request._admin_org_scope_denied = True  # type: ignore[attr-defined]
        request._admin_org_scope_malformed = True  # type: ignore[attr-defined]
        _clear_admin_session_org(request)
        _record_admin_org_scope(
            request,
            None,
            allowed=False,
            reason="malformed-selection",
        )
        return None
    denial = _admin_org_scope_denial_reason(request, org_id)
    if denial is None:
        return org_id

    # SaaS keeps the session key because it is the tenant-facing workspace
    # selection, which the tenant middleware owns and a valid member still
    # needs outside the admin.  Outside SaaS the key is admin-only, and a
    # nonexistent organization is invalid in either mode, so those stale
    # selections are cleared.
    request._admin_org_scope_denied = True  # type: ignore[attr-defined]
    if not _is_saas_mode() or denial == "organization-not-found":
        _clear_admin_session_org(request)
    _record_admin_org_scope(
        request,
        org_id,
        allowed=False,
        reason=denial,
    )
    return None


DEFAULT_ADMIN_ORG_NOTICE = "Organization not selected"


def _default_org_for_platform_operator(request: Any) -> Organization | None:
    """Return a platform operator's fallback org, or ``None``.

    A platform operator is a superuser (:func:`is_platform_operator`); a fresh
    admin session starts without VIEW-AS, an explicit filter, or a session
    selection.  Such a session defaults to the System organization when it
    exists, otherwise to the only non-personal organization.  Two or more
    non-personal organizations without System resolve to ``None``, and a
    non-operator always resolves to ``None``; both cases keep the admin
    fail-closed.
    """
    if not is_platform_operator(getattr(request, "user", None)):
        return None

    system_org = Organization.objects.filter(is_system=True).first()
    if system_org is not None:
        return system_org

    candidates = list(Organization.objects.filter(is_personal=False)[:2])
    if len(candidates) == 1:
        return candidates[0]
    return None


def _queue_org_selection_notice(
    request: Any,
    default_org: Organization | None,
) -> None:
    """Tell a platform operator that no organization was explicitly selected.

    The notice is operator-only, matching the default itself.  Messages need
    the message middleware; a request built without it (unit tests calling
    :func:`_org_db_context` directly) simply gets no notice.
    """
    if not is_platform_operator(getattr(request, "user", None)):
        return
    if getattr(request, "_messages", None) is None:
        return
    if default_org is None:
        messages.warning(
            request,
            f"{DEFAULT_ADMIN_ORG_NOTICE}; choose an organization to view its records.",
        )
        return
    messages.info(
        request,
        f"{DEFAULT_ADMIN_ORG_NOTICE}; using the {default_org.name} organization.",
    )


@contextlib.contextmanager
def _org_db_context(request: Any) -> Iterator[None]:
    """Context manager setting ContextVar and DB ``app.current_org_id``.

    Resolves the active org for *request* via :func:`_resolve_active_org_id`
    and, when that resolves nothing, the platform-operator default from
    :func:`_default_org_for_platform_operator`.  It then delegates to
    :func:`~quickscale_modules_orgs.current_org.org_scope` (the blessed public
    API for entering org context).  ``org_scope`` internally wraps in
    ``transaction.atomic()`` and handles both the ContextVar and
    ``SET LOCAL app.current_org_id`` so that RLS-protected tables are visible.

    A platform operator with no resolved org sees an "organization not
    selected" notice beside the default.  A denied or stale selection is not
    "no selection": it skips the operator default and stays unscoped for that
    request.  On the fail-closed path (no resolvable org, or a non-operator)
    it delegates to ``org_scope(None)``.

    Stores the validated org result (``uuid.UUID | None``) on
    *request._validated_org_id* so downstream consumers such as
    :meth:`TenantModelAdmin.get_queryset` can read the same validated
    result instead of re-resolving.
    """
    org_id = _resolve_active_org_id(request)
    if org_id is None:
        if getattr(request, "_admin_org_scope_denied", False):
            request._validated_org_id = None  # type: ignore[attr-defined]
            with org_scope(None):
                yield
            return
        default_org = _default_org_for_platform_operator(request)
        _queue_org_selection_notice(request, default_org)
        if default_org is not None:
            request._validated_org_id = default_org.pk  # type: ignore[attr-defined]
            with org_scope(default_org):
                yield
            return
        request._validated_org_id = None  # type: ignore[attr-defined]
        with org_scope(None):
            yield
        return

    # Fetch the Organization instance so we can use org_scope(instance),
    # which accesses ``.pk`` internally.  If the org no longer exists,
    # fail closed via org_scope(None).
    try:
        org = Organization.objects.get(pk=org_id)
    except Organization.DoesNotExist:
        request._validated_org_id = None  # type: ignore[attr-defined]
        with org_scope(None):
            yield
        return

    request._validated_org_id = org.pk  # type: ignore[attr-defined]
    with org_scope(org):
        yield
