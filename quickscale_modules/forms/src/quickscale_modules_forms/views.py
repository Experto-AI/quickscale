"""Views for QuickScale Forms module

Single flat route tree (D1/D5). Route-sniffing and per-org scoping
via URL kwargs are removed.  Public schema/submit endpoints resolve the
System org (D2) for every request, signed in or not; superuser admin views
use the operator path (``all_objects``) for cross-tenant visibility.

Every view is a thin adapter: it validates the request shape, calls one of
:mod:`quickscale_modules_forms.services`, and renders the result.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from django.conf import settings
from django.db.models import Count, Prefetch
from django.http import Http404, StreamingHttpResponse
from django.views.generic import TemplateView
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.generics import (
    CreateAPIView,
    ListAPIView,
    RetrieveAPIView,
    RetrieveUpdateAPIView,
)
from rest_framework.permissions import AllowAny, IsAuthenticated, SAFE_METHODS
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from quickscale_core.runtime import (
    PlainListPagination,
    QuickscaleSessionAuthentication,
)
from quickscale_modules_forms import services
from quickscale_modules_forms.exceptions import FormsValidationError
from quickscale_modules_forms.models import FormFieldValue
from quickscale_modules_forms.serializers import (
    AdminFormListSerializer,
    FormSchemaSerializer,
    FormSubmissionAdminSerializer,
    FormSubmissionCreateSerializer,
)
from quickscale_modules_orgs.models import OrgRole
from quickscale_modules_orgs.permissions import HasOrgRole
from quickscale_modules_orgs.public_context import PublicReadPresentationMixin


class FormsAdminApiMixin:
    """Explicit org-role auth and enablement guard for forms admin API endpoints."""

    authentication_classes = [QuickscaleSessionAuthentication]
    # Set by APIView.dispatch on every concrete view that mixes this in.
    request: Request

    def get_permissions(self) -> list[Any]:
        """Require viewer for safe methods and member for writes (rule 19)."""
        min_role = (
            OrgRole.VIEWER if self.request.method in SAFE_METHODS else OrgRole.MEMBER
        )
        return [IsAuthenticated(), HasOrgRole(min_role)]

    def initial(self, request: Request, *args: Any, **kwargs: Any) -> None:
        # Rule 3: the startup check has validated the declared value, so the
        # view reads it directly (and is never reached while it is missing).
        if not settings.QUICKSCALE_FORMS_API_ENABLED:
            raise Http404
        APIView.initial(self, request, *args, **kwargs)


class FormsSubmissionPagination(PlainListPagination):
    """Paginate admin submission lists without changing their list response shape."""

    page_size_setting = "QUICKSCALE_FORMS_SUBMISSIONS_PER_PAGE"


class FormListPagination(PlainListPagination):
    """Paginate the admin form list without changing its list response shape."""

    page_size_setting = "QUICKSCALE_FORMS_PER_PAGE"


class FormSchemaAPIView(RetrieveAPIView):
    """Return the public schema for an active form by slug.

    Public requests resolve the System org (D2) regardless of the session's
    active org.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = FormSchemaSerializer

    def retrieve(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Render the service-resolved public form inside its organization scope."""
        with services.public_form_scope(slug=self.kwargs.get("slug")) as form:
            return Response(self.get_serializer(form).data)


class FormSubmitAPIView(CreateAPIView):
    """Accept and persist a form submission; honeypot spam check; send notification

    Public requests resolve the System org (D2) regardless of the session's
    active org.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    # Rule 32: the throttle is attached by scope only, through the default
    # scoped throttle core's class provides; its rate is the module's
    # ``rate_limit`` option and the public endpoint's bucket is the client IP.
    throttle_scope = "quickscale_forms_submit"
    # DRF's metadata handler reads this class; the create flow itself calls
    # the service, which validates through the same field rules.
    serializer_class = FormSubmissionCreateSerializer

    def get_serializer(self, *args: Any, **kwargs: Any) -> Any:
        """Resolve the public form before DRF metadata inspects the serializer.

        The previous endpoint resolved the slug inside ``get_serializer``, so
        an OPTIONS request for a missing or inactive form received the shared
        404.  Keeping that resolution here preserves the baseline behavior
        while the POST flow resolves the form itself.
        """
        form = services.public_form(slug=self.kwargs.get("slug"))
        kwargs["context"] = self.get_serializer_context()
        kwargs["context"]["form"] = form
        return super().get_serializer(*args, **kwargs)

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Resolve the form, submit through the service, render its result.

        The form resolves before ``request.data`` is evaluated, so a missing
        or inactive slug answers not-found even when the body is unparseable
        or uses an unsupported media type.
        """
        form = services.public_form(slug=self.kwargs.get("slug"))
        try:
            result = services.submit_public_form(
                form=form,
                data=request.data,
                request=request,
            )
        except FormsValidationError as exc:
            # The shared exception handler renders the one QuickScale error
            # shape ({"error": {"code", "message", "fields"}}); the view builds
            # no error body itself (Module Conventions rule 9).
            raise ValidationError(exc.errors) from exc

        return Response(result.as_payload(), status=status.HTTP_201_CREATED)


class AdminFormListAPIView(FormsAdminApiMixin, ListAPIView):
    """Viewer-role: list all forms with submission counts.

    retained-role behavior:
    * Superuser: cross-tenant read via ``operator_read`` (audited).
    * Regular member with active org: scoped to that org via RLS.
    * Regular member without org: refused by the permission (403).
    """

    serializer_class = AdminFormListSerializer
    pagination_class = FormListPagination

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        with services.operator_read(
            user=request.user,
            reason=f"{self.__class__.__name__}: superuser {request.user.pk}",
        ):
            return super().list(request, *args, **kwargs)

    def get_queryset(self) -> Any:
        return (
            services.admin_forms(user=self.request.user)
            .annotate(submission_count=Count("submissions"))
            .order_by("title")
        )


class AdminSubmissionListAPIView(FormsAdminApiMixin, ListAPIView):
    """Viewer-role: paginated list of submissions for a given form.

    retained-role behavior:
    * Superuser: cross-tenant read via ``operator_read`` (audited).
    * Regular member with active org: scoped to that org via RLS.
    * Regular member without org: refused by the permission (403).

    Child ``FormFieldValue`` prefetch continues to use ``all_objects``
    (invariant) regardless of user role.
    """

    pagination_class = FormsSubmissionPagination
    serializer_class = FormSubmissionAdminSerializer

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        with services.operator_read(
            user=request.user,
            reason=f"{self.__class__.__name__}: superuser {request.user.pk}",
        ):
            return super().list(request, *args, **kwargs)

    def get_queryset(self) -> Any:
        form_pk = self.kwargs.get("pk")
        qs = (
            services.admin_submissions(user=self.request.user)
            .filter(form_id=form_pk)
            .select_related("form")
            .prefetch_related(
                Prefetch(
                    "values",
                    queryset=FormFieldValue.all_objects.all(),
                )
            )
        )

        status_filter = self.request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        is_spam = self.request.query_params.get("is_spam")
        if is_spam is not None:
            qs = qs.filter(is_spam=is_spam.lower() in ("true", "1", "yes"))

        date_gte = self.request.query_params.get("submitted_at__date__gte")
        if date_gte:
            qs = qs.filter(submitted_at__date__gte=date_gte)

        date_lte = self.request.query_params.get("submitted_at__date__lte")
        if date_lte:
            qs = qs.filter(submitted_at__date__lte=date_lte)

        return qs


class AdminSubmissionDetailAPIView(FormsAdminApiMixin, RetrieveUpdateAPIView):
    """Viewer-role GET / member-role PATCH for a single submission (status / is_spam only).

    retained-role behavior:
    * **GET**: Superuser may read cross-tenant via ``operator_read`` (audited).
      A regular member is scoped to the active org or fail-closed.
    * **PATCH**: Target identified through allowed read elevation; the actual
      save runs in the service inside ``org_scope(submission.organization)`` so
      the write respects the target tenant boundary even when the read used a
      cross-tenant path.
    """

    serializer_class = FormSubmissionAdminSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def retrieve(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        with services.operator_read(
            user=request.user,
            reason=f"{self.__class__.__name__}: superuser {request.user.pk}",
        ):
            return super().retrieve(request, *args, **kwargs)

    def get_object(self) -> Any:
        return services.admin_submission(
            form_id=self.kwargs.get("pk"),
            submission_id=self.kwargs.get("sub_pk"),
            user=self.request.user,
        )

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        with services.operator_read(
            user=request.user,
            reason=f"{self.__class__.__name__}: superuser {request.user.pk}",
        ):
            instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = services.update_submission(
            submission=instance,
            changes=dict(serializer.validated_data),
        )
        return Response(self.get_serializer(updated).data)


class AdminSubmissionExportView(FormsAdminApiMixin, APIView):
    """Viewer-role: stream all submissions for a form as a CSV file.

    retained-role behavior:
    * Superuser: cross-tenant read via ``operator_read`` (audited).
    * Regular member with active org: scoped to that org via RLS.
    * Regular member without org: refused by the permission (403).

    The row generator reads submissions in fixed-size chunks with
    ``iterator()`` so the request holds one chunk of values, not the form's
    whole value table.  ``StreamingHttpResponse`` is iterated after the
    view returns, so the service's generator re-establishes the operator or
    tenant context itself; the form lookup and the 404 stay synchronous.

    Child ``FormField`` / ``FormFieldValue`` queries continue to use
    ``all_objects`` (invariants).
    """

    def get(
        self, request: Request, pk: int, *args: Any, **kwargs: Any
    ) -> StreamingHttpResponse:
        reason = f"{self.__class__.__name__}: superuser {request.user.pk}"
        with services.operator_read(user=request.user, reason=reason):
            form = services.admin_form(pk=pk, user=request.user)

        response = StreamingHttpResponse(
            services.export_rows(form=form, user=request.user, reason=reason),
            content_type="text/csv",
        )
        filename = f"submissions_{pk}_{date.today().isoformat()}.csv"
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


class FormPagePublicReadMixin(PublicReadPresentationMixin):
    """Explicit public-read declaration for the public form page (rule 19).

    The page renders the React mount point from the URL slug and reads no
    tenant-scoped row, so the mixin declares orgs' no-DB presentation marker
    rather than priming tenant context.
    """


class FormPageView(FormPagePublicReadMixin, TemplateView):
    """Optional server-side entry point — renders a React mount point div.

    The page is public by design: it only renders the React mount point for
    the published form, so it declares the public-read mixin (rule 19).
    """

    template_name = "quickscale_forms/form_page.html"

    def get_context_data(self, **kwargs: Any) -> dict:
        context = super().get_context_data(**kwargs)
        context["slug"] = self.kwargs.get("slug", "")
        return context
