"""DRF ViewSets and views for CRM module"""

from typing import Any, cast

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import (
    Case,
    CharField,
    Count,
    Exists,
    F,
    OuterRef,
    Q,
    QuerySet,
    Sum,
    Value,
    When,
)
from django.http import Http404, HttpRequest, HttpResponse
from django.urls import reverse
from django.views.generic import TemplateView
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated, SAFE_METHODS
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.routers import APIRootView
from rest_framework.views import APIView

from quickscale_core.runtime import (
    PlainListPagination,
    QuickscaleSessionAuthentication,
)
from quickscale_modules_orgs.models import OrgRole, OrganizationMembership
from quickscale_modules_orgs.permissions import HasOrgRole, OrgRoleMixin

from .models import Company, Contact, ContactNote, Deal, DealNote, Stage, Tag
from .serializers import (
    BulkMarkSerializer,
    BulkUpdateStageSerializer,
    CompanySerializer,
    ContactDetailSerializer,
    ContactListSerializer,
    ContactNoteSerializer,
    DealDetailSerializer,
    DealListSerializer,
    DealNoteSerializer,
    StageSerializer,
    TagSerializer,
)


def _resolve_active_org(request: Request | HttpRequest) -> Any:
    """Return the active organization for the current request.

    Flat-route contract: the active org is resolved strictly from
    ``request.org`` (set by ``TenantMiddleware``).  No personal-org fallback
    or warm-on-read stage-seeding side effect is performed — stages are
    seeded once at org-creation time via the ``organization_created`` signal.

    Raises ``PermissionDenied`` when no org context is available.
    """
    from quickscale_modules_orgs.current_org import set_current_org_id

    org = getattr(request, "org", None)
    if org is not None:
        set_current_org_id(org.id)
        return org

    raise PermissionDenied("Organization context is required for this route.")


def _get_bulk_deal_queryset(
    request: Request | HttpRequest, deal_ids: list[int]
) -> QuerySet:
    """Return the deal queryset for bulk actions, scoped to the active org."""
    org = _resolve_active_org(request)
    return Deal.all_objects.filter(organization_id=org.id, id__in=deal_ids)


_TERMINAL_STAGE_DEFAULTS: dict[str, tuple[str, int]] = {
    Stage.TerminalSemantic.WON: ("Closed-Won", 3),
    Stage.TerminalSemantic.LOST: ("Closed-Lost", 4),
}


def _resolve_terminal_stage(
    terminal_semantic: str, organization_id: int
) -> Stage | None:
    """Return the terminal stage for a semantic, scoped to the active org.

    Phase 2 post-0006 contract — strictly same-org resolution:
    1. Prefer a same-org row with a matching ``terminal_semantic``.
    2. Fall back to a same-org row with the canonical stage name.
    3. Return ``None`` (safe no-op) when no same-org target exists.
    No NULL-owned or foreign-org fallback is used.
    """
    org_filter = Q(organization_id=organization_id)

    # Step 1: same-org terminal stage by semantic.
    terminal_stage = (
        Stage.objects.filter(
            org_filter,
            terminal_semantic=terminal_semantic,
        )
        .order_by("order", "id")
        .first()
    )
    if terminal_stage is not None:
        return terminal_stage

    # Step 2: same-org canonical stage name (no terminal_semantic required).
    stage_name = _TERMINAL_STAGE_DEFAULTS[terminal_semantic][0]
    terminal_stage = (
        Stage.objects.filter(
            org_filter,
            name=stage_name,
        )
        .order_by("order", "id")
        .first()
    )
    if terminal_stage is not None:
        return terminal_stage

    # Step 3: safe no-op — no same-org target available.
    return None


class CRMDashboardView(LoginRequiredMixin, OrgRoleMixin, TemplateView):
    """Dashboard view for CRM module showing summary statistics.

    Anonymous visitors are redirected to login; an authenticated user below
    the organization's viewer role is refused (Module Conventions rule 19).
    """

    template_name = "quickscale_crm/dashboard.html"
    min_org_role = OrgRole.VIEWER

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """Require login first, then the viewer org role."""
        return cast(HttpResponse, super().dispatch(request, *args, **kwargs))

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)

        # Flat /crm route contract — always use solo-style URLs.
        context["crm_dashboard_url"] = reverse("quickscale_crm:dashboard")
        context["crm_api_root_url"] = "/crm/api/"
        context["crm_api_prefix"] = "/crm/api/"

        # Resolve active org.
        org_for_read = _resolve_active_org(self.request)

        # Base querysets — scoped to the active org.
        contact_qs = Contact.all_objects.filter(organization_id=org_for_read.id)
        company_qs = Company.all_objects.filter(organization_id=org_for_read.id)
        deal_qs = Deal.all_objects.filter(organization_id=org_for_read.id)
        stage_qs = Stage.all_objects.filter(organization_id=org_for_read.id)

        # Summary statistics
        context["total_contacts"] = contact_qs.count()
        context["total_companies"] = company_qs.count()
        context["total_deals"] = deal_qs.count()

        # Deal statistics — scoped to the active org.
        deal_count_filter = Q(deals__organization_id=org_for_read.id)

        context["deals_by_stage"] = (
            stage_qs.annotate(
                deal_count=Count("deals", filter=deal_count_filter),
            )
            .values("name", "deal_count")
            .order_by("order")
        )

        # Total deal value
        deal_totals = deal_qs.aggregate(
            total_value=Sum("amount"),
        )
        context["total_deal_value"] = deal_totals["total_value"] or 0

        # Recent contacts — annotate a safe company display name.
        context["recent_contacts"] = contact_qs.annotate(
            display_company_name=Case(
                When(
                    Q(company__organization_id=org_for_read.id),
                    then=F("company__name"),
                ),
                default=Value("-"),
                output_field=CharField(),
            )
        ).order_by("-created_at")[:5]

        # Recent deals — annotate a safe stage display name.
        context["recent_deals"] = deal_qs.annotate(
            display_stage_name=Case(
                When(
                    Q(stage__organization_id=org_for_read.id),
                    then=F("stage__name"),
                ),
                default=Value("-"),
                output_field=CharField(),
            )
        ).order_by("-created_at")[:5]

        return context


class CRMApiEnabledMixin:
    """Hide CRM API endpoints when the module-level API toggle is disabled."""

    def initial(self, request: Request, *args: Any, **kwargs: Any) -> None:
        # Rule 3: the startup check has validated the declared value, so the
        # view reads it directly (and is never reached while it is missing).
        if not settings.QUICKSCALE_CRM_API_ENABLED:
            raise Http404
        APIView.initial(self, request, *args, **kwargs)


class ContactPagination(PlainListPagination):
    """Contact page size driven by QUICKSCALE_CRM_CONTACTS_PER_PAGE."""

    page_size_setting = "QUICKSCALE_CRM_CONTACTS_PER_PAGE"


class DealPagination(PlainListPagination):
    """Deal page size driven by QUICKSCALE_CRM_DEALS_PER_PAGE."""

    page_size_setting = "QUICKSCALE_CRM_DEALS_PER_PAGE"


class TagPagination(PlainListPagination):
    """Tag page size driven by QUICKSCALE_CRM_TAGS_PER_PAGE."""

    page_size_setting = "QUICKSCALE_CRM_TAGS_PER_PAGE"


class CompanyPagination(PlainListPagination):
    """Company page size driven by QUICKSCALE_CRM_COMPANIES_PER_PAGE."""

    page_size_setting = "QUICKSCALE_CRM_COMPANIES_PER_PAGE"


class StagePagination(PlainListPagination):
    """Stage page size driven by QUICKSCALE_CRM_STAGES_PER_PAGE."""

    page_size_setting = "QUICKSCALE_CRM_STAGES_PER_PAGE"


class ContactNotePagination(PlainListPagination):
    """Contact note page size driven by QUICKSCALE_CRM_CONTACT_NOTES_PER_PAGE."""

    page_size_setting = "QUICKSCALE_CRM_CONTACT_NOTES_PER_PAGE"


class DealNotePagination(PlainListPagination):
    """Deal note page size driven by QUICKSCALE_CRM_DEAL_NOTES_PER_PAGE."""

    page_size_setting = "QUICKSCALE_CRM_DEAL_NOTES_PER_PAGE"


class CRMModelViewSet(CRMApiEnabledMixin, viewsets.ModelViewSet):
    """Shared org-role auth policy for CRM API endpoints (rule 19).

    Reads require the organization's viewer role; writes require its member
    role.  Every request is scoped to the active organization by
    ``OrgScopedReadMixin``.
    """

    authentication_classes = [QuickscaleSessionAuthentication]

    def get_permissions(self) -> list[Any]:
        """Require viewer for safe methods and member for writes (rule 19)."""
        min_role = (
            OrgRole.VIEWER if self.request.method in SAFE_METHODS else OrgRole.MEMBER
        )
        return [IsAuthenticated(), HasOrgRole(min_role)]


class OrgScopedReadMixin(CRMModelViewSet):
    """Read-scoping seam for CRM primary resource querysets.

    Flat-route contract: querysets are scoped to the active organization
    via the unified ``_resolve_active_org`` seam.  No NULL/global fallback.

    Subclasses set ``_org_scope_field`` to the FK field used for filtering:
    - ``"organization"`` for direct-org models (Tag, Company, Contact, Stage, Deal, ContactNote, DealNote)
    """

    _org_scope_field: str = "organization"

    def get_queryset(self) -> QuerySet:  # type: ignore[override]
        """Return the queryset, scoped to the active org.

        Clones the viewset's declared queryset (built from ``all_objects``)
        so its full ``select_related``/``prefetch_related`` plan survives
        scoping; the explicit tenant filter is the boundary.
        """
        organization = _resolve_active_org(self.request)
        scope_filter = {f"{self._org_scope_field}_id": organization.id}
        return self.queryset.all().filter(**scope_filter)


class CRMApiRootView(CRMApiEnabledMixin, APIRootView):
    """Org-role API root for the CRM router."""

    authentication_classes = [QuickscaleSessionAuthentication]
    permission_classes = [IsAuthenticated, HasOrgRole(OrgRole.VIEWER)]


class CRMStatsView(CRMApiEnabledMixin, APIView):
    """Organization totals for the CRM workspace's stat cards.

    One count endpoint beside the bare-list resources (rule 9): every list
    keeps its page-shaped bare array, and the theme reads the four
    organization-wide totals here instead of inferring them from one page.
    """

    authentication_classes = [QuickscaleSessionAuthentication]
    permission_classes = [IsAuthenticated, HasOrgRole(OrgRole.VIEWER)]

    def get(self, request: Request) -> Response:
        """Return the active organization's row count per CRM resource."""
        organization_id = _resolve_active_org(request).id
        return Response(
            {
                "contacts": Contact.all_objects.filter(
                    organization_id=organization_id
                ).count(),
                "companies": Company.all_objects.filter(
                    organization_id=organization_id
                ).count(),
                "deals": Deal.all_objects.filter(
                    organization_id=organization_id
                ).count(),
                "tags": Tag.all_objects.filter(organization_id=organization_id).count(),
            }
        )


class TagViewSet(OrgScopedReadMixin):
    """ViewSet for Tag model"""

    queryset = Tag.all_objects.all()
    serializer_class = TagSerializer
    pagination_class = TagPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["name"]
    ordering_fields = ["name", "created_at"]
    ordering = ["name"]


class CompanyViewSet(OrgScopedReadMixin):
    """ViewSet for Company model"""

    queryset = Company.all_objects.all()
    serializer_class = CompanySerializer
    pagination_class = CompanyPagination
    filter_backends = [SearchFilter, DjangoFilterBackend, OrderingFilter]
    search_fields = ["name", "industry"]
    filterset_fields = ["industry"]
    ordering_fields = ["name", "created_at"]
    ordering = ["name"]

    def get_queryset(self) -> QuerySet:  # type: ignore[override]
        """Scope companies and annotate their same-org contact counts."""
        organization_id = _resolve_active_org(self.request).id
        queryset = super().get_queryset()
        return queryset.annotate(
            contact_count=Count(
                "contacts",
                filter=Q(contacts__organization_id=organization_id),
            )
        )


class ContactViewSet(OrgScopedReadMixin):
    """ViewSet for Contact model with nested notes"""

    queryset = Contact.all_objects.select_related("company").prefetch_related("tags")
    pagination_class = ContactPagination
    filter_backends = [SearchFilter, DjangoFilterBackend, OrderingFilter]
    search_fields = ["first_name", "last_name", "email", "company__name"]
    filterset_fields = ["status", "company", "tags"]
    ordering_fields = ["last_name", "first_name", "created_at", "last_contacted_at"]
    ordering = ["last_name", "first_name"]

    def get_queryset(self) -> QuerySet:  # type: ignore[override]
        """Scope contacts and annotate their same-org deal count on detail."""
        queryset = super().get_queryset()
        if getattr(self, "action", None) != "retrieve":
            return queryset
        organization_id = _resolve_active_org(self.request).id
        return queryset.annotate(
            deal_count=Count(
                "deals",
                filter=Q(deals__organization_id=organization_id),
            )
        )

    def get_serializer_class(self):
        """Use different serializers for list vs detail views"""
        if self.action == "list":
            return ContactListSerializer
        return ContactDetailSerializer

    @action(detail=True, methods=["get", "post"])  # type: ignore
    def notes(self, request: Request, pk: int | None = None, **kwargs: Any) -> Response:
        """List or create notes for a contact"""
        contact = self.get_object()

        if request.method in SAFE_METHODS:
            notes = contact.notes.all()
            paginator = ContactNotePagination()
            page = paginator.paginate_queryset(notes, request, view=self)
            serializer = ContactNoteSerializer(page, many=True)
            return paginator.get_paginated_response(serializer.data)

        # POST - create note
        serializer = ContactNoteSerializer(
            data={**request.data, "contact": contact.id},
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class StageViewSet(OrgScopedReadMixin):
    """ViewSet for Stage model"""

    queryset = Stage.all_objects.all()
    serializer_class = StageSerializer
    pagination_class = StagePagination
    filter_backends = [OrderingFilter]
    ordering_fields = ["order", "name"]
    ordering = ["order"]

    def get_queryset(self) -> QuerySet:  # type: ignore[override]
        """Scope stages and annotate their same-org deal counts."""
        organization_id = _resolve_active_org(self.request).id
        queryset = super().get_queryset()
        return queryset.annotate(
            deal_count=Count(
                "deals",
                filter=Q(deals__organization_id=organization_id),
            )
        )


class DealViewSet(OrgScopedReadMixin):
    """ViewSet for Deal model with nested notes and bulk operations"""

    queryset = Deal.all_objects.select_related(
        "contact", "contact__company", "stage", "owner"
    ).prefetch_related("tags")
    pagination_class = DealPagination
    filter_backends = [SearchFilter, DjangoFilterBackend, OrderingFilter]
    search_fields = ["title", "contact__first_name", "contact__last_name"]
    filterset_fields = ["stage", "owner", "tags", "contact__company"]
    ordering_fields = ["title", "amount", "created_at", "expected_close_date"]
    ordering = ["-created_at"]

    def get_queryset(self) -> QuerySet:  # type: ignore[override]
        """Scope deals and annotate same-org owner membership for lists."""
        queryset = super().get_queryset()
        if getattr(self, "action", None) != "list":
            return queryset
        organization_id = _resolve_active_org(self.request).id
        return queryset.annotate(
            owner_is_member=Exists(
                OrganizationMembership.objects.filter(
                    organization_id=organization_id,
                    user=OuterRef("owner"),
                )
            )
        )

    def get_serializer_class(self):
        """Use different serializers for list vs detail views"""
        if self.action == "list":
            return DealListSerializer
        return DealDetailSerializer

    @action(detail=True, methods=["get", "post"])  # type: ignore
    def notes(self, request: Request, pk: int | None = None, **kwargs: Any) -> Response:
        """List or create notes for a deal"""
        deal = self.get_object()

        if request.method in SAFE_METHODS:
            notes = deal.notes.all()
            paginator = DealNotePagination()
            page = paginator.paginate_queryset(notes, request, view=self)
            serializer = DealNoteSerializer(page, many=True)
            return paginator.get_paginated_response(serializer.data)

        # POST - create note
        serializer = DealNoteSerializer(
            data={**request.data, "deal": deal.id},
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(  # type: ignore
        detail=False,
        methods=["post"],
        url_path="bulk-update-stage",
        url_name="bulk_update_stage",
    )
    def bulk_update_stage(self, request: Request, **kwargs: Any) -> Response:
        """Bulk update stage for multiple deals"""
        serializer = BulkUpdateStageSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)

        deal_ids = serializer.validated_data["deal_ids"]
        stage = serializer.validated_data["stage_id"]

        scoped_qs = _get_bulk_deal_queryset(request, deal_ids)
        updated = scoped_qs.update(stage=stage)

        return Response(
            {"updated": updated, "stage": stage.name},
            status=status.HTTP_200_OK,
        )

    @action(  # type: ignore
        detail=False,
        methods=["post"],
        url_path="mark-won",
        url_name="mark_won",
    )
    def mark_won(self, request: Request, **kwargs: Any) -> Response:
        """Mark multiple deals as won using the terminal won stage."""
        serializer = BulkMarkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        deal_ids = serializer.validated_data["deal_ids"]

        org = _resolve_active_org(request)
        won_stage = _resolve_terminal_stage(Stage.TerminalSemantic.WON, org.id)
        if won_stage is None:
            return Response({"updated": 0}, status=status.HTTP_200_OK)

        scoped_qs = _get_bulk_deal_queryset(request, deal_ids)
        updated = scoped_qs.update(stage=won_stage, probability=100)

        return Response({"updated": updated}, status=status.HTTP_200_OK)

    @action(  # type: ignore
        detail=False,
        methods=["post"],
        url_path="mark-lost",
        url_name="mark_lost",
    )
    def mark_lost(self, request: Request, **kwargs: Any) -> Response:
        """Mark multiple deals as lost using the terminal lost stage."""
        serializer = BulkMarkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        deal_ids = serializer.validated_data["deal_ids"]

        org = _resolve_active_org(request)
        lost_stage = _resolve_terminal_stage(Stage.TerminalSemantic.LOST, org.id)
        if lost_stage is None:
            return Response({"updated": 0}, status=status.HTTP_200_OK)

        scoped_qs = _get_bulk_deal_queryset(request, deal_ids)
        updated = scoped_qs.update(stage=lost_stage, probability=0)

        return Response({"updated": updated}, status=status.HTTP_200_OK)


class ContactNoteViewSet(OrgScopedReadMixin):
    """Standalone ViewSet for ContactNote model"""

    _org_scope_field = "organization"

    queryset = ContactNote.all_objects.select_related("contact", "created_by")
    serializer_class = ContactNoteSerializer
    pagination_class = ContactNotePagination
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_fields = ["contact"]
    ordering_fields = ["created_at"]
    ordering = ["-created_at"]


class DealNoteViewSet(OrgScopedReadMixin):
    """Standalone ViewSet for DealNote model"""

    _org_scope_field = "organization"

    queryset = DealNote.all_objects.select_related("deal", "created_by")
    serializer_class = DealNoteSerializer
    pagination_class = DealNotePagination
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_fields = ["deal"]
    ordering_fields = ["created_at"]
    ordering = ["-created_at"]
