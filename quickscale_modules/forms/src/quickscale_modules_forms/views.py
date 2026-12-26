"""Views for QuickScale Forms module

Single flat route tree (D1/D5). Route-sniffing and per-org scoping
via URL kwargs are removed.  Public schema/submit endpoints resolve the
System org (D2) for every request, signed in or not; superuser admin views
use the operator path (``all_objects``) for cross-tenant visibility.

Every view is a thin adapter: it validates the request shape, calls one of
:mod:`quickscale_modules_forms.services`, and renders the result.
"""

from __future__ import annotations

import json
from datetime import date
from secrets import token_hex
from typing import Any

from django.conf import settings
from django.db.models import Count, Prefetch
from django.http import (
    Http404,
    HttpResponse,
    HttpResponseRedirect,
    StreamingHttpResponse,
)
from django.utils.cache import add_never_cache_headers
from django.utils.decorators import method_decorator
from django.utils.http import escape_leading_slashes
from django.views.decorators.cache import never_cache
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
from rest_framework.request import Request, Request as DRFRequest
from rest_framework.response import Response
from rest_framework.views import APIView

from quickscale_core.runtime import (
    PlainListPagination,
    QuickscaleScopedRateThrottle,
    QuickscaleSessionAuthentication,
    absolute_public_url,
    build_seo,
)
from quickscale_modules_forms import services
from quickscale_modules_forms.exceptions import FormNotFoundError, FormsValidationError
from quickscale_modules_forms.models import (
    HONEYPOT_FIELD_NAME,
    TIME_TOKEN_FIELD_NAME,
    Form,
    FormField,
    FormFieldValue,
    is_form_signed_time_token_enabled,
    is_form_spam_protection_enabled,
    issue_signed_time_token,
)
from quickscale_modules_forms.serializers import (
    AdminFormListSerializer,
    FormSchemaSerializer,
    FormSubmissionAdminSerializer,
    FormSubmissionCreateSerializer,
)
from quickscale_modules_orgs.models import OrgRole
from quickscale_modules_orgs.permissions import HasOrgRole
from quickscale_modules_orgs.public_context import PublicReadPresentationMixin
from quickscale_ui.pages import PublicPageMixin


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
        if not settings.QS_FORMS_API_ENABLED:
            raise Http404
        APIView.initial(self, request, *args, **kwargs)


class FormsSubmissionPagination(PlainListPagination):
    """Paginate admin submission lists without changing their list response shape."""

    page_size_setting = "QS_FORMS_SUBMISSIONS_PER_PAGE"


class FormListPagination(PlainListPagination):
    """Paginate the admin form list without changing its list response shape."""

    page_size_setting = "QS_FORMS_PER_PAGE"


class PublicFormsApiEnabledMixin:
    """Gate the public schema/submit adapters behind ``QS_FORMS_API_ENABLED``.

    The server-rendered form page calls the same service directly, so the
    public JSON adapters are opt-in and off in a standard project.
    """

    def initial(self, request: Any, *args: Any, **kwargs: Any) -> None:
        if not settings.QS_FORMS_API_ENABLED:
            raise Http404
        super().initial(request, *args, **kwargs)  # type: ignore[misc]


class FormSchemaAPIView(PublicFormsApiEnabledMixin, RetrieveAPIView):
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


def _raw_json_duplicate_key(request: Request) -> str | None:
    """Return the first field a raw JSON body submits more than once.

    The JSON parser collapses a repeated object member to its last
    value before the service can see it, so duplicate answers must be
    refused here, at the adapter, from the raw body, decoded with the
    same encoding DRF negotiated for this request.  A malformed body
    has already failed DRF parsing by the time this runs.
    """
    content_type = getattr(request, "content_type", "") or ""
    if "json" not in content_type.lower():
        return None
    encoding = getattr(request._request, "encoding", None) or "utf-8"
    try:
        raw_text = request._request.body.decode(encoding)
    except (AttributeError, LookupError, UnicodeDecodeError) as exc:
        # DRF already accepted this body under the same encoding
        # contract, so a decoding failure here fails closed instead of
        # skipping the duplicate check.
        raise FormsValidationError(
            {"non_field_errors": ["Request body must be valid JSON."]}
        ) from exc
    duplicates: list[str] = []

    def _without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        resolved: dict[str, Any] = {}
        for key, value in pairs:
            if key in resolved and key not in duplicates:
                duplicates.append(key)
            resolved[key] = value
        return resolved

    try:
        json.loads(raw_text, object_pairs_hook=_without_duplicates)
    except ValueError:
        return None
    return duplicates[0] if duplicates else None


class FormSubmitAPIView(PublicFormsApiEnabledMixin, CreateAPIView):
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
            data = request.data
            duplicate_key = _raw_json_duplicate_key(request)
            if duplicate_key is not None:
                raise FormsValidationError(
                    {
                        "non_field_errors": [
                            f"Submit the field `{duplicate_key}` only once."
                        ]
                    }
                )
            result = services.submit_public_form(
                form=form,
                data=data,
                request=request,
            )
        except FormsValidationError as exc:
            # The shared exception handler renders the one QuickScale error
            # shape ({"error": {"code", "message", "fields"}}); the view builds
            # no error body itself (Module Conventions rule 9).
            raise ValidationError(exc.errors) from exc

        return Response(result.as_payload(), status=status.HTTP_201_CREATED)


def _parse_query_date(value: str, parameter: str) -> date:
    """Parse an ISO date query parameter, refusing an invalid one with a 400."""
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError({parameter: ["Enter a valid date."]}) from exc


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
            .order_by("title", "pk")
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
            qs = qs.filter(
                submitted_at__date__gte=_parse_query_date(
                    date_gte, "submitted_at__date__gte"
                )
            )

        date_lte = self.request.query_params.get("submitted_at__date__lte")
        if date_lte:
            qs = qs.filter(
                submitted_at__date__lte=_parse_query_date(
                    date_lte, "submitted_at__date__lte"
                )
            )

        # The model default sorts only by the submission timestamp; tied
        # timestamps would let PostgreSQL order the page differently on each
        # request, so the primary key closes the ordering.
        return qs.order_by("-submitted_at", "pk")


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

    The page resolves the active public form and reads its field definitions
    inside the form's organization scope, so the mixin declares orgs'
    no-DB presentation marker rather than priming tenant context.
    """


#: Browser input type per declared field type; the remaining fields use a
#: dedicated widget (textarea, select, radio, checkbox, hidden).
_INPUT_TYPES = {
    FormField.FieldType.TEXT: "text",
    FormField.FieldType.EMAIL: "email",
    FormField.FieldType.URL: "url",
    FormField.FieldType.TEL: "tel",
    FormField.FieldType.NUMBER: "number",
    FormField.FieldType.DATE: "date",
}


def _field_rows(
    form: Form,
    *,
    submitted: Any = None,
    errors: dict[str, list[str]] | None = None,
) -> list[dict[str, Any]]:
    """Build the template rows for the form's active field definitions.

    Each row carries the definition, the submitted value (on a re-render),
    the declared options with their checked/selected state, and the service's
    field errors.  The service's validation is the only validator; this
    function only presents its result.
    """
    submitted_values = submitted if submitted is not None else {}
    field_errors = errors or {}
    fields = list(form.fields.filter(is_active=True).order_by("order"))
    # Reserve every control id first: a field named ``email_helptext``
    # owns the control id ``id_email_helptext``, which must not double as
    # the ``email`` field's help element id.
    reserved_ids = {f"id_{field.name}" for field in fields}
    allocated_ids: set[str] = set()

    def feedback_id(base: str) -> str:
        candidate = base
        suffix = 2
        while candidate in reserved_ids or candidate in allocated_ids:
            candidate = f"{base}_{suffix}"
            suffix += 1
        allocated_ids.add(candidate)
        return candidate

    rows: list[dict[str, Any]] = []
    for field in fields:
        raw_value = submitted_values.get(field.name, "")
        value = raw_value if isinstance(raw_value, str) else ""
        options = []
        for option in field.options if isinstance(field.options, list) else []:
            if not isinstance(option, dict) or "value" not in option:
                continue
            option_value = str(option["value"])
            options.append(
                {
                    "value": option_value,
                    "label": str(option.get("label", option_value)),
                    "selected": option_value == value,
                }
            )
        errors_for_field = field_errors.get(field.name, [])
        row_id = f"id_{field.name}"
        # The kit renderer's stable feedback ids: help first, then errors,
        # joined once here so every control branch names the same elements.
        # Allocation skips any id another control already owns.
        help_id = feedback_id(f"{row_id}_helptext") if field.help_text else ""
        error_id = feedback_id(f"{row_id}_error") if errors_for_field else ""
        rows.append(
            {
                "field": field,
                "id": row_id,
                "help_id": help_id,
                "error_id": error_id,
                "describedby": " ".join(part for part in (help_id, error_id) if part),
                "value": value,
                "input_type": _INPUT_TYPES.get(field.field_type, "text"),
                # The submission service accepts any decimal precision for
                # a number field, so its browser control must not impose
                # the HTML default whole-number step.  Other input types
                # render no step attribute.
                "step": (
                    "any" if field.field_type == FormField.FieldType.NUMBER else ""
                ),
                "options": options,
                "errors": errors_for_field,
                "invalid": bool(errors_for_field),
            }
        )
    return rows


def _has_usable_options(field: FormField) -> bool:
    """Return whether *field* declares any option carrying a value.

    Rendering, submission normalization, and service validation all
    classify an option-backed choice field by usable options: a declared
    entry without a ``value`` cannot be submitted, so a checkbox carrying
    only such entries stays the boolean control everywhere.
    """
    options = field.options if isinstance(field.options, list) else []
    return any(isinstance(option, dict) and "value" in option for option in options)


def _submitted_payload(
    request: Any, form: Form, fields: list[FormField]
) -> dict[str, Any]:
    """Map the browser form body onto the service's submitted payload.

    A checkbox without declared options is the shipped boolean control: its
    checked state becomes the literal ``"true"`` and its unchecked state
    ``"false"``; its shipped checked-plus-hidden pair is the one legitimate
    multi-value submission, and any other repeated shape is forwarded as
    a list for the service to reject.  Every other field is scalar-backed, so a
    repeated parameter arrives as the list of values and the service
    rejects the over-cardinality submission instead of silently keeping
    the first or last one.  Unknown keys are ignored here; the public API
    keeps its strict unknown-field refusal.  The time-token input is
    forwarded only while screening is enabled for the form and no
    configured field owns its name, so a field defined before the
    reservation keeps its normalized answer and a stale hidden input on a
    page rendered under screening is ignored once screening is off; the
    honeypot input keeps its shipped extraction unchanged.
    """
    payload: dict[str, Any] = {}
    for field in fields:
        values = request.POST.getlist(field.name)
        if field.field_type == FormField.FieldType.CHECKBOX and not _has_usable_options(
            field
        ):
            if len(values) > 1 and values != ["true", "false"]:
                payload[field.name] = values
            else:
                payload[field.name] = "true" if "true" in values else "false"
        elif len(values) > 1:
            payload[field.name] = values
        else:
            payload[field.name] = values[0] if values else ""
    if HONEYPOT_FIELD_NAME in request.POST:
        payload[HONEYPOT_FIELD_NAME] = request.POST.get(HONEYPOT_FIELD_NAME, "")
    field_names = {field.name for field in fields}
    if (
        TIME_TOKEN_FIELD_NAME in request.POST
        and TIME_TOKEN_FIELD_NAME not in field_names
        and is_form_signed_time_token_enabled(form)
    ):
        payload[TIME_TOKEN_FIELD_NAME] = request.POST.get(TIME_TOKEN_FIELD_NAME, "")
    return payload


def _signed_time_token_for_page(form: Form, submitted: Any) -> str:
    """Return the token the page hands out for *form*, or "" when disabled.

    A validation re-render hands back the token the submitter sent, so its
    age still counts from the original issue rather than restarting at
    the error; a fresh render issues a new token.
    """
    if not is_form_signed_time_token_enabled(form):
        return ""
    candidate = (
        submitted.get(TIME_TOKEN_FIELD_NAME, "") if submitted is not None else ""
    )
    if isinstance(candidate, str) and candidate:
        return candidate
    return issue_signed_time_token(form)


class _SubmissionThrottleView:
    """The form page's submission scope, matching the JSON submit endpoint."""

    throttle_scope = "quickscale_forms_submit"


def _submission_throttled(request: Any) -> bool:
    """Return whether the request exceeds the shared submission budget."""
    throttle = QuickscaleScopedRateThrottle()
    return not throttle.allow_request(DRFRequest(request), _SubmissionThrottleView)


class FormPageView(PublicPageMixin, FormPagePublicReadMixin, TemplateView):
    """Public server-rendered form page.

    GET renders the active form's fields on the kit; POST validates through
    the same service the JSON adapter uses, re-renders with HTTP 422 on a
    field error, and redirects on acceptance.
    The page is public by design, so it declares the public-read mixin
    (rule 19) and the kit's public page classification: only an active
    public form renders, and it supplies canonical seo metadata built from
    the form's title and description with the canonical built through
    ``absolute_public_url`` from the request path.
    """

    template_name = "quickscale_forms/form_page.html"

    _confirmation_max_age = 120

    @method_decorator(never_cache)
    def get(self, request: Any, *args: Any, **kwargs: Any) -> HttpResponse:
        context = self.get_context_data(**kwargs)
        receipt = request.GET.get("receipt", "")
        cookie = f"qs_forms_confirmation_{receipt}"
        confirmed = (
            request.method == "GET"
            and len(receipt) == 32
            and all(char in "0123456789abcdef" for char in receipt)
            and request.get_signed_cookie(
                cookie, default="", max_age=self._confirmation_max_age
            )
            == str(context["form_definition"].pk)
        )
        if confirmed:
            context.update(
                submission_saved=True,
                success_message=context["form_definition"].success_message,
            )
        response = self.render_to_response(context)
        if confirmed:
            response.delete_cookie(cookie, samesite="Lax")
        return response

    def get_context_data(self, **kwargs: Any) -> dict:
        submitted = kwargs.pop("submitted", None)
        context = super().get_context_data(**kwargs)
        slug = self.kwargs.get("slug", "")
        try:
            with services.public_form_scope(slug=slug) as form:
                if submitted is None and self.request.method == "POST":
                    submitted = self.request.POST
                context.update(
                    {
                        "seo": build_seo(
                            form.title,
                            description=form.description,
                            canonical=absolute_public_url(
                                self.request.path, self.request
                            ),
                        ),
                        "slug": slug,
                        "form_definition": form,
                        "fields": _field_rows(
                            form,
                            submitted=submitted,
                            errors=kwargs.get("form_errors"),
                        ),
                        "form_errors": kwargs.get("form_errors") or {},
                        "success_message": kwargs.get("success_message", ""),
                        "submission_saved": kwargs.get("submission_saved", False),
                        "honeypot_name": (
                            HONEYPOT_FIELD_NAME
                            if is_form_spam_protection_enabled(form)
                            else ""
                        ),
                        "time_token_name": (
                            TIME_TOKEN_FIELD_NAME
                            if is_form_signed_time_token_enabled(form)
                            else ""
                        ),
                        "signed_time_token": _signed_time_token_for_page(
                            form, submitted
                        ),
                    }
                )
        except FormNotFoundError as exc:
            raise Http404 from exc
        return context

    def post(self, request: Any, *args: Any, **kwargs: Any) -> Any:
        if _submission_throttled(request):
            return HttpResponse(
                "Too many submissions. Try again later.",
                status=429,
                content_type="text/plain",
            )
        slug = self.kwargs.get("slug", "")
        try:
            with services.public_form_scope(slug=slug) as form:
                fields = list(form.fields.filter(is_active=True).order_by("order"))
                payload = _submitted_payload(request, form, fields)
                result = services.submit_public_form(
                    form=form,
                    data=payload,
                    request=request,
                )
        except FormNotFoundError as exc:
            raise Http404 from exc
        except FormsValidationError as exc:
            return self.render_to_response(
                self.get_context_data(form_errors=exc.errors, submitted=payload),
                status=422,
            )
        if result.redirect_url:
            return HttpResponseRedirect(result.redirect_url)
        path = escape_leading_slashes(request.get_full_path().partition("?")[0])
        receipt = token_hex(16)
        response = HttpResponseRedirect(f"{path}?receipt={receipt}", status=303)
        # Each POST has its own receipt: overlapping responses do not
        # rewrite a shared session record or carry submitted values in a URL.
        response.set_signed_cookie(
            f"qs_forms_confirmation_{receipt}",
            str(form.pk),
            max_age=self._confirmation_max_age,
            httponly=True,
            secure=request.is_secure() or settings.SESSION_COOKIE_SECURE,
            samesite="Lax",
        )
        add_never_cache_headers(response)
        return response
