"""Django admin configuration for the QuickScale organizations module."""

from __future__ import annotations

import contextlib
import logging
import uuid
from collections.abc import Iterator
from typing import Any, cast

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.http import (
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseForbidden,
)
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse
from django.utils.html import format_html

from ._constants import ACTIVE_ORG_SESSION_KEY
from .current_org import org_scope, set_current_org_id
from ._debug import clear_debug_as_org, get_debug_as_org, set_debug_as_org
from .models import (
    OrgRole,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
)
from .permissions import is_platform_operator
from ._audit import organization_audit_ref as organization_audit_ref
from ._org_aware_admin import (
    OrgAwareAdminMixin as OrgAwareAdminMixin,
    make_same_org_validated_form as make_same_org_validated_form,
)

logger = logging.getLogger(__name__)


def _is_saas_mode() -> bool:
    """Return whether the orgs runtime is in SaaS mode."""
    return settings.QS_ORGS_MODE == "saas"


def _record_admin_org_scope(
    request: Any,
    org_id: uuid.UUID | None,
    *,
    allowed: bool,
    reason: str = "",
) -> None:
    """Record an admin org-scope switch or a denied scope request.

    Every record carries the actor, the organization and the request path both
    as structured ``extra`` fields and in the message itself.  The message
    keeps the fields visible through the shipped production JSON formatter,
    which renders only a fixed record set and would otherwise drop the
    extras.  A denial additionally carries why the selector refused it.
    Successful VIEW-AS switches are recorded by ``_debug.set_debug_as_org``;
    this helper records the explicit and retained-selection paths.
    """
    actor_id = getattr(getattr(request, "user", None), "pk", None)
    organization = "-"
    organization_slug: str | None = None
    if org_id is not None:
        target = Organization.objects.filter(pk=org_id).values("name", "slug").first()
        if target is not None:
            organization = target["name"]
            organization_slug = target["slug"]
    organization_ref = organization_audit_ref(org_id) if org_id is not None else "-"
    path = getattr(request, "path", "") or ""
    extra: dict[str, object] = {
        "actor_id": actor_id,
        "organization_id": str(org_id) if org_id is not None else None,
        "organization_name": organization if organization != "-" else None,
        "organization_slug": organization_slug,
        "organization_ref": organization_ref if organization_ref != "-" else None,
        "path": path,
    }
    if allowed:
        logger.info(
            "admin organization scope switched actor=%s organization=%s "
            "organization_ref=%s path=%s",
            actor_id,
            organization,
            organization_ref,
            path,
            extra=extra,
        )
        return
    extra["reason"] = reason
    logger.warning(
        "admin organization scope denied actor=%s organization=%s "
        "organization_ref=%s path=%s reason=%s",
        actor_id,
        organization,
        organization_ref,
        path,
        reason,
        extra=extra,
    )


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


def _record_admin_view_as_denied(request: Any, org_slug: object) -> None:
    """Record a denied VIEW-AS attempt from the admin surface.

    VIEW-AS activation itself is audited by ``_debug.set_debug_as_org``.  The
    admin entry point can be reached by a staff account before that helper
    runs, so a refusal here also records the actor, the requested organization
    and the request path.
    """
    actor_id = getattr(getattr(request, "user", None), "pk", None)
    organization = "-"
    organization_ref = "-"
    if org_slug:
        target = Organization.objects.filter(slug=org_slug).values("pk", "name").first()
        if target is not None:
            organization = target["name"]
            organization_ref = organization_audit_ref(target["pk"])
    path = getattr(request, "path", "") or ""
    logger.warning(
        "admin VIEW-AS denied actor=%s organization=%s organization_ref=%s path=%s",
        actor_id,
        organization,
        organization_ref,
        path,
        extra={
            "actor_id": actor_id,
            "organization_slug": str(org_slug) if org_slug else None,
            "organization_name": organization if organization != "-" else None,
            "organization_ref": organization_ref if organization_ref != "-" else None,
            "path": path,
        },
    )


class OrganizationInvitationAdminForm(forms.ModelForm):
    """Admin form that preserves the non-owner invitation invariant."""

    class Meta:
        model = OrganizationInvitation
        fields = "__all__"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        role_field = cast(forms.ChoiceField, self.fields["role"])
        role_field.choices = OrganizationInvitation.supported_role_choices(
            include_unsupported_owner=(
                self.instance.pk is not None and self.instance.role == OrgRole.OWNER
            )
        )


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    """Admin configuration for organizations, including VIEW-AS debug affordances."""

    list_display = ["name", "slug", "is_personal", "created_at", "view_as_button"]
    list_filter = ["is_personal"]
    search_fields = ["name", "slug"]
    ordering = ["name"]
    change_list_template = "admin/quickscale_orgs/organization/change_list.html"

    # ------------------------------------------------------------------
    # VIEW-AS admin affordances — direct session set/clear
    # ------------------------------------------------------------------

    def _admin_view_as_view(
        self, request: HttpRequest, *args: Any, **kwargs: Any
    ) -> HttpResponse:
        """Admin entry point for VIEW-AS: directly set the debug session.

        Resolves the org from the URL slug, activates the VIEW-AS debug
        session, and redirects to the org dashboard so the operator
        immediately sees the app as that organization.
        """
        del args
        org_slug = kwargs.get("org_slug")
        if not org_slug or not is_platform_operator(request.user):
            _record_admin_view_as_denied(request, org_slug)
            self.message_user(
                request, "VIEW-AS is superuser-only.", level=messages.ERROR
            )
            return redirect("admin:quickscale_orgs_organization_changelist")

        organization = get_object_or_404(Organization, slug=org_slug)
        set_debug_as_org(request, organization)

        self.message_user(
            request,
            f"VIEW-AS activated for {organization.name}. You are now browsing"
            f" as this organization.",
            level=messages.SUCCESS,
        )
        return redirect(
            reverse("quickscale_orgs:detail", kwargs={"org_slug": org_slug})
        )

    def _admin_exit_debug_view(self, request: HttpRequest) -> HttpResponse:
        """Admin exit point for VIEW-AS: directly clear the debug session."""
        if not is_platform_operator(request.user):
            _record_admin_view_as_denied(request, None)
            self.message_user(
                request, "VIEW-AS is superuser-only.", level=messages.ERROR
            )
            return redirect("admin:quickscale_orgs_organization_changelist")

        clear_debug_as_org(request)
        self.message_user(request, "VIEW-AS debug mode exited.", level=messages.SUCCESS)
        return redirect("admin:quickscale_orgs_organization_changelist")

    # ------------------------------------------------------------------
    # VIEW-AS button column for the change list
    # ------------------------------------------------------------------

    @admin.display(description="VIEW-AS")
    def view_as_button(self, obj: Organization) -> str:
        """Render a VIEW-AS link button for each org row."""
        url = reverse(
            "admin:quickscale_orgs_organization_debug-view-as",
            kwargs={"org_slug": obj.slug},
        )
        return format_html(
            '<a class="button" href="{}">VIEW-AS</a>',
            url,
        )

    def get_urls(self) -> list[Any]:
        """Extend admin URLs with VIEW-AS entry/exit redirectors."""
        urls = super().get_urls()
        info = self.model._meta.app_label, self.model._meta.model_name
        admin_view_as = self.admin_site.admin_view(self._admin_view_as_view)
        admin_exit_debug = self.admin_site.admin_view(self._admin_exit_debug_view)
        custom_urls = [
            path(
                "<slug:org_slug>/debug/view-as/",
                admin_view_as,
                name="{}_{}_debug-view-as".format(*info),
            ),
            path(
                "debug/exit/",
                admin_exit_debug,
                name="{}_{}_debug-exit".format(*info),
            ),
        ]
        return custom_urls + urls


@admin.register(OrganizationMembership)
class OrganizationMembershipAdmin(admin.ModelAdmin):
    """Admin configuration for organization memberships."""

    list_display = ["user", "organization", "role", "joined_at"]
    list_filter = ["role", "organization"]
    search_fields = ["user__username", "user__email", "organization__name"]
    list_select_related = ["user", "organization"]
    ordering = ["organization__name", "user__username"]


@admin.register(OrganizationInvitation)
class OrganizationInvitationAdmin(admin.ModelAdmin):
    """Admin configuration for organization invitations."""

    form = OrganizationInvitationAdminForm
    list_display = ["email", "organization", "role", "expires_at", "accepted_at"]
    list_filter = ["organization"]
    search_fields = ["email", "organization__name", "invited_by__username"]
    list_select_related = ["organization", "invited_by"]
    ordering = ["organization__name", "email"]


# ---------------------------------------------------------------------------
# Generalized org-scoped admin base (Finding: operator-read-path-undefined)
# ---------------------------------------------------------------------------
# The helpers below generalise the pattern social/admin.py already proves
# works under RLS.  TenantModelAdmin subclasses get automatic org-scoped
# querysets and view wrappers, resolving the active org through one authorized
# selector:
#   1. VIEW-AS debug session (superuser override)
#   2. Explicit request selection (POST form field or GET list filter)
#   3. Session persistence (ACTIVE_ORG_SESSION_KEY)
#
# A SaaS-mode selection is owner-only: only the platform operator (an
# authenticated superuser) may resolve an organization scope.  Outside SaaS,
# an existing permitted staff path also requires membership in the selected
# organization.  A denied explicit selection fails closed without replacing the
# retained scope.  A nonexistent or malformed retained selection is cleared; a
# valid SaaS workspace selection stays available to the tenant routes even
# while the admin refuses its use.  Successful switches and denials are
# recorded with the actor, organization, a redaction-safe reference and the
# request path.
#
# When those sources resolve no org, a platform operator falls back to the
# System organization, or to the sole non-personal organization, and sees an
# "organization not selected" notice.  Every other unresolved case keeps the
# admin fail-closed (empty queryset).
# ---------------------------------------------------------------------------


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


def _render_in_scope(response: Any) -> Any:
    """Render a lazy ``TemplateResponse`` while the caller's org scope is open.

    Django renders a ``TemplateResponse`` after the view returns, which for
    :class:`TenantModelAdmin` is after ``_org_db_context`` has exited and its
    ``SET LOCAL app.current_org_id`` transaction has ended.  Any query the
    template triggers would then run unscoped and, under FORCE RLS, see no
    tenant rows.
    """
    if callable(getattr(response, "render", None)) and not getattr(
        response, "is_rendered", True
    ):
        response.render()
    return response


class TenantModelAdmin(admin.ModelAdmin):
    """Base admin class that auto-scopes all views to the request's org.

    Subclasses automatically get org-scoped querysets (fail-closed) and
    view wrappers that prime both the Python ContextVar and the DB-level
    ``app.current_org_id`` GUC inside a ``transaction.atomic()`` block,
    so RLS-protected tables are visible under the restricted runtime role.

    Organization resolution priority
    --------------------------------
    1. VIEW-AS debug session (superuser override — see
       :func:`~._debug.get_debug_as_org`).
    2. Explicit request selection (POST form field ``organization`` or
       GET list filter ``organization__id__exact``), authorized before it
       is persisted.
    3. Session persistence (``ACTIVE_ORG_SESSION_KEY``), authorized again
       on every request.  A nonexistent or malformed retained selection is
       cleared; a valid SaaS workspace selection remains available to the
       tenant routes even while the admin refuses its use.
    4. Platform-operator default: the System organization when it exists,
       otherwise the only non-personal organization, with an
       "organization not selected" notice.

    In SaaS mode only the platform operator may resolve an organization
    scope; outside SaaS a non-operator must hold a membership in the
    selected organization.  A denied or stale selection keeps the
    fail-closed behavior (empty queryset).  This is the generalization of
    the original per-org admin pattern that ``social/admin.py`` used before
    it adopted this base.
    """

    # ------------------------------------------------------------------
    # Queryset scoping (Django-level via TenantManager)
    # ------------------------------------------------------------------

    def get_queryset(self, request: Any) -> Any:  # type: ignore[override]
        """Scope queryset to the request org.

        Consumes the validated org result stored on *request* by
        :func:`_org_db_context` (``request._validated_org_id``),
        which is either a verified ``Organization`` PK or ``None``
        (fail-closed).

        When called outside the view wrappers (no prior ``_org_db_context``),
        ``_validated_org_id`` is absent and the queryset safely returns
        empty (fail-closed).
        """
        org_id = getattr(request, "_validated_org_id", None)
        if org_id is None:
            return self.model.objects.none()
        set_current_org_id(org_id)
        return self.model.objects.all()

    # ------------------------------------------------------------------
    # Form customisation — org-field locking under VIEW-AS
    # ------------------------------------------------------------------

    def get_form(  # type: ignore[override]
        self,
        request: Any,
        obj: Any = None,
        **kwargs: Any,
    ) -> Any:
        """Return a form class for the admin.

        When VIEW-AS is active, the ``organization`` field is locked
        (``disabled=True``) so that add/change POST submissions cannot
        write a different org than the active VIEW-AS debug org.
        The disabled-field logic ignores any POST-supplied value and
        uses the initial value (add forms) or the instance value
        (change forms) instead.
        """
        form = super().get_form(request, obj=obj, **kwargs)

        if "organization" in form.base_fields:
            debug_org = get_debug_as_org(request)
            if debug_org is not None:
                form.base_fields["organization"].disabled = True
                # Add forms (obj is None): prefill with the VIEW-AS org.
                # Change forms: the instance value is used automatically.
                if obj is None:
                    form.base_fields["organization"].initial = debug_org.pk

        return form

    # ------------------------------------------------------------------
    # View wrappers — each wraps the super call in _org_db_context
    # so that query evaluation inside the view has both ContextVar and
    # DB ``app.current_org_id`` set.  The context manager restores the
    # prior ContextVar on exit, so each wrapper renders its response
    # before leaving the scope: admin views return a lazy TemplateResponse,
    # and template-time queries (inline ``__str__`` following a tenant FK,
    # for example) would otherwise run with no org and see no RLS rows.
    # ------------------------------------------------------------------

    def changelist_view(self, request: Any, extra_context: Any = None) -> Any:  # type: ignore[override]
        if _malformed_changelist_org_filter(request):
            _record_admin_org_scope(
                request,
                None,
                allowed=False,
                reason="malformed-selection",
            )
            return HttpResponseBadRequest("The organization filter is not valid.")
        with _org_db_context(request):
            if getattr(request, "_admin_org_scope_malformed", False):
                return HttpResponseBadRequest("The organization filter is not valid.")
            return _render_in_scope(
                super().changelist_view(  # type: ignore[misc]
                    request, extra_context=extra_context
                )
            )

    def add_view(  # type: ignore[override]
        self,
        request: Any,
        form_url: str = "",
        extra_context: Any = None,
    ) -> Any:
        with _org_db_context(request):
            if getattr(request, "_admin_org_scope_denied", False):
                return HttpResponseForbidden(
                    "You cannot add records for the selected organization."
                )
            return _render_in_scope(
                super().add_view(  # type: ignore[misc]
                    request, form_url=form_url, extra_context=extra_context
                )
            )

    def change_view(  # type: ignore[override]
        self,
        request: Any,
        object_id: str,
        form_url: str = "",
        extra_context: Any = None,
    ) -> Any:
        with _org_db_context(request):
            return _render_in_scope(
                super().change_view(  # type: ignore[misc]
                    request,
                    object_id,
                    form_url=form_url,
                    extra_context=extra_context,
                )
            )

    def delete_view(  # type: ignore[override]
        self,
        request: Any,
        object_id: str,
        extra_context: Any = None,
    ) -> Any:
        with _org_db_context(request):
            return _render_in_scope(
                super().delete_view(request, object_id, extra_context=extra_context)
            )

    def history_view(  # type: ignore[override]
        self,
        request: Any,
        object_id: str,
        extra_context: Any = None,
    ) -> Any:
        with _org_db_context(request):
            return _render_in_scope(
                super().history_view(request, object_id, extra_context=extra_context)
            )
