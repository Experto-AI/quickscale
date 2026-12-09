"""Django admin configuration for the QuickScale organizations module."""

from __future__ import annotations

import logging
import uuid
from typing import Any, cast

from django import forms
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

from ._admin_scope import (
    DEFAULT_ADMIN_ORG_NOTICE as DEFAULT_ADMIN_ORG_NOTICE,
    _admin_org_scope_denial_reason as _admin_org_scope_denial_reason,
    _clear_admin_session_org as _clear_admin_session_org,
    _default_org_for_platform_operator as _default_org_for_platform_operator,
    _explicit_org_from_request as _explicit_org_from_request,
    _explicit_org_selection as _explicit_org_selection,
    _is_saas_mode as _is_saas_mode,
    _malformed_changelist_org_filter as _malformed_changelist_org_filter,
    _org_db_context as _org_db_context,
    _persist_org_to_session as _persist_org_to_session,
    _queue_org_selection_notice as _queue_org_selection_notice,
    _resolve_active_org_id as _resolve_active_org_id,
)
from ._audit import organization_audit_ref as organization_audit_ref
from ._debug import clear_debug_as_org, get_debug_as_org, set_debug_as_org
from ._org_aware_admin import (
    OrgAwareAdminMixin as OrgAwareAdminMixin,
    make_same_org_validated_form as make_same_org_validated_form,
)
from .current_org import set_current_org_id
from .models import (
    OrgRole,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
)
from .permissions import is_platform_operator

logger = logging.getLogger(__name__)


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
