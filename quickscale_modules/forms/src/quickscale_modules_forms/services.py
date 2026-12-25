"""Public service surface for the Forms module.

Every forms write, the public-form resolution rule, the organization-scoped
admin read boundary, the CSV export rules, and the submission side effects
live here.  API views validate the request shape, call one of these
functions, and render its result; serializers validate input through the
same field rules.

The sending module owns its analytics event names (Module Conventions rule
22): forms emits ``quickscale_forms_submitted`` through analytics' generic
``capture_event``.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Final, cast

from django.conf import settings
from django.contrib.auth import get_user
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Min, Prefetch
from django.http import HttpRequest
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.request import Request

from quickscale_modules_forms._email import notify_submission
from quickscale_modules_forms.exceptions import (
    FormNotFoundError,
    FormsError,
    FormsValidationError,
)
from quickscale_modules_forms.models import (
    Form,
    FormField,
    FormFieldValue,
    FormSubmission,
    exempt_submission_keys,
    submission_is_spam,
)
from quickscale_modules_forms.validators import make_field_validator
from quickscale_modules_orgs.current_org import (
    get_client_ip,
    get_current_org_id,
    operator_access,
    org_scope,
)
from quickscale_modules_orgs.models import Organization
from quickscale_modules_orgs.permissions import is_platform_operator

# Rule 46 and the 0.89.0 release note: forms' submission logging keeps the
# shipped ``quickscale_modules_forms.views`` channel, so operator log filters
# continue to see both notification and analytics failures after this move.
logger = logging.getLogger("quickscale_modules_forms.views")

FORMS_SUBMITTED_EVENT: Final[str] = "quickscale_forms_submitted"

_OPTION_FIELD_TYPES = frozenset(
    {
        FormField.FieldType.SELECT,
        FormField.FieldType.RADIO,
        FormField.FieldType.CHECKBOX,
    }
)

#: the literal values the shipped React checkbox control submits
_BOOLEAN_CHECKBOX_VALUES = frozenset({"true", "false"})

#: the HTML floating-point syntax a browser number control submits
_NUMBER_PATTERN = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")

_URL_VALIDATOR = URLValidator()

_SPREADSHEET_FORMULA_PREFIXES = ("=", "+", "-", "@")

#: the only submission fields the admin PATCH surface may change
_MUTABLE_SUBMISSION_FIELDS = frozenset({"status", "is_spam"})


def is_enabled() -> bool:
    """Return whether the module is enabled by ``QS_FORMS_ENABLED``.

    Rule 4: the question a caller asks before using an optional module;
    rule 3: the declared setting is read directly, with no default.
    """
    enabled: bool = settings.QS_FORMS_ENABLED
    return enabled


@dataclass(frozen=True)
class FormSubmissionResult:
    """The accepted public submission's response data.

    ``message`` is the form's configured success message; the public HTML page
    shows it with a fixed plain confirmation, and the JSON payload carries it
    unchanged.

    ``notification_status`` describes the best-effort email to the form's
    configured recipients, not the submitter, and carries no delivery promise.
    The values describe the send workflow: ``"queued"`` once the post-commit
    send is scheduled (a raised sender error or a persisted provider failure
    is logged for operators and does not change the value), ``"no_recipients"``
    when the form names none, ``"skipped"`` when notifications is switched off,
    and ``"enqueue_error"`` when preparation failed.  It is ``None`` on the spam path
    (a filled honeypot or an invalid signed time token), whose response deliberately
    omits it (a bot gets no delivery clue); the helper reports ``"skipped_spam"`` for
    a submission already flagged as spam, which the public payload never carries.
    """

    message: str
    redirect_url: str | None
    notification_status: str | None = None

    def as_payload(self) -> dict[str, Any]:
        """Return the response body the public endpoint renders."""
        payload: dict[str, Any] = {
            "message": self.message,
            "redirect_url": self.redirect_url,
        }
        if self.notification_status is not None:
            payload["notification_status"] = self.notification_status
        return payload


__all__ = [
    "FORMS_SUBMITTED_EVENT",
    "FormNotFoundError",
    "FormSubmissionResult",
    "FormsError",
    "FormsValidationError",
    "admin_form",
    "admin_forms",
    "admin_submission",
    "admin_submissions",
    "export_rows",
    "is_enabled",
    "operator_read",
    "public_form",
    "public_form_scope",
    "submit_public_form",
    "submission_errors",
    "update_submission",
]


def public_form(*, slug: str) -> Form:
    """Return the active form the flat public route names (System org, D2).

    Public form access is session-independent: the flat public routes carry
    no org segment, so every schema and submit request resolves the System
    org (D2).  A signed-in session's active org — a solo-mode personal org or
    a SaaS organization selection — must not change which public form a URL
    names.
    """
    organization = Organization.objects.get_system_org()
    with org_scope(organization):
        return _active_public_form(slug=slug, organization=organization)


@contextmanager
def public_form_scope(*, slug: str) -> Iterator[Form]:
    """Yield the public form with its organization's DB scope active."""
    organization = Organization.objects.get_system_org()
    with org_scope(organization):
        yield _active_public_form(slug=slug, organization=organization)


def _active_public_form(*, slug: str, organization: Organization | None = None) -> Form:
    """Return the active form for *organization* (default: the System org)."""
    subject_org = organization or Organization.objects.get_system_org()
    form = Form.all_objects.filter(
        organization=subject_org,
        slug=slug,
        is_active=True,
    ).first()
    if form is None:
        raise FormNotFoundError
    return form


def submission_errors(*, form: Form, data: dict[str, Any]) -> dict[str, list[str]]:
    """Return the submitted payload's field errors, keyed by field name.

    The form's active field definitions are the whole vocabulary: a key the
    form does not declare is unknown, a declared field validates against its
    own type, required flag, options, and ``validation_rules``.  The honeypot
    key is never a field error; the time-token key is exempt only while
    screening is enabled for the form, when the flow handles it separately.
    """
    active_fields = list(form.fields.filter(is_active=True).order_by("order"))
    known_names = {field.name for field in active_fields}
    errors: dict[str, list[str]] = {}

    submitted_keys = {key for key in data if key not in exempt_submission_keys(form)}
    for key in submitted_keys - known_names:
        errors[key] = ["Unknown field."]

    for field in active_fields:
        field_errors = _submitted_field_errors(field, _data_value(data, field.name))
        if field_errors:
            errors[field.name] = field_errors

    return errors


def _data_value(data: dict[str, Any], name: str) -> Any:
    """Return one field's submitted value without collapsing repeats.

    A mapping with ``getlist`` (a ``QueryDict``) keeps every submitted
    value: more than one arrives at the validator as a list, so the
    scalar-field check rejects it instead of silently keeping the last
    value.  Plain mappings pass their stored value through unchanged.
    """
    getlist = getattr(data, "getlist", None)
    if callable(getlist):
        values = getlist(name)
        if len(values) > 1:
            return list(values)
        return values[0] if values else ""
    return data.get(name, "")


def submit_public_form(
    *,
    form: Form,
    data: Any,
    request: HttpRequest | Request,
) -> FormSubmissionResult:
    """Persist a resolved public form's submission and run its effects.

    The caller resolves the form first (:func:`public_form`), so a missing or
    inactive form answers not-found before the request body is parsed.  The
    spam branch (filled honeypot or invalid signed time token) skips
    validation, persists the payload marked spam, and returns the ordinary
    success message so a bot learns nothing.  A normal
    payload is validated against the form's field definitions before the
    write; ``FormsValidationError`` carries the field map the API adapter
    renders.  Notification and analytics are scheduled on the write's commit,
    so a rolled-back submission sends no email and fires no event.
    """
    notification_status: str | None = None
    with org_scope(form.organization):
        if not isinstance(data, dict):
            raise FormsValidationError(
                {"non_field_errors": ["Request body must be a JSON object."]}
            )

        ip_address = get_client_ip(request)
        user_agent = request.META.get("HTTP_USER_AGENT", "")[:500]

        if submission_is_spam(form, data):
            with transaction.atomic():
                submission = FormSubmission.objects.create(
                    form=form,
                    organization=form.organization,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    is_spam=True,
                )
                _create_field_values(submission, form, data)
            return FormSubmissionResult(
                message=form.success_message,
                redirect_url=form.redirect_url or None,
                notification_status=None,
            )

        errors = submission_errors(form=form, data=data)
        if errors:
            raise FormsValidationError(errors)

        with transaction.atomic():
            submission = FormSubmission.objects.create(
                form=form,
                organization=form.organization,
                ip_address=ip_address,
                user_agent=user_agent,
                is_spam=False,
            )
            _create_field_values(submission, form, data)

        notification_status = notify_submission(submission)
        _capture_submission_analytics(submission, request)

    return FormSubmissionResult(
        message=form.success_message,
        redirect_url=form.redirect_url or None,
        notification_status=notification_status,
    )


def admin_forms(*, user: Any) -> Any:
    """Return the requesting user's fail-closed form queryset for the admin API."""
    return _org_bound_queryset(Form, user=user)


def admin_submissions(*, user: Any) -> Any:
    """Return the requesting user's fail-closed submission queryset."""
    return _org_bound_queryset(FormSubmission, user=user)


def admin_form(*, pk: int, user: Any) -> Form:
    """Return one admin-visible form, or raise the shared not-found error."""
    form = admin_forms(user=user).select_related("organization").filter(pk=pk).first()
    if form is None:
        raise FormNotFoundError
    return form


def admin_submission(*, form_id: int, submission_id: int, user: Any) -> FormSubmission:
    """Return one admin-visible submission with its field-value snapshots."""
    submission = (
        admin_submissions(user=user)
        .filter(form_id=form_id, pk=submission_id)
        .select_related("form")
        .prefetch_related(Prefetch("values", queryset=FormFieldValue.all_objects.all()))
        .first()
    )
    if submission is None:
        raise FormNotFoundError
    return submission


@contextmanager
def operator_read(*, user: Any, reason: str) -> Iterator[None]:
    """Audit a platform operator's cross-tenant read; pass through others.

    ``operator_access`` requires an active ``transaction.atomic()`` block and
    checks the operator itself, so this wrapper owns both the transaction and
    the audit reason.  For a non-operator it is a no-op; the view's queryset
    stays RLS-scoped to the request's active organization.
    """
    if not is_platform_operator(user):
        yield
        return
    with transaction.atomic():
        with operator_access(user=user, reason=reason):
            yield


def update_submission(
    *, submission: FormSubmission, changes: dict[str, Any]
) -> FormSubmission:
    """Persist the admin-mutable submission fields under its organization.

    Only ``status`` and ``is_spam`` are writable through this surface; any
    other validated key is ignored.  The save runs inside the submission's
    own organization scope, so a cross-tenant operator read cannot write
    outside the target tenant.
    """
    applied = {
        field: value
        for field, value in changes.items()
        if field in _MUTABLE_SUBMISSION_FIELDS
    }
    if not applied:
        return submission
    for field, value in applied.items():
        setattr(submission, field, value)
    with org_scope(submission.organization):
        submission.save(update_fields=sorted(applied))
    return submission


def export_rows(*, form: Form, user: Any, reason: str) -> Iterator[str]:
    """Yield a form's submissions as CSV chunks under the needed context.

    ``StreamingHttpResponse`` iterates the generator after the view returns,
    so the generator re-establishes the operator or tenant context itself.
    The operator path bypasses RLS and is audited by ``operator_access``; the
    tenant path runs inside the form's organization scope.
    """
    if is_platform_operator(user):
        with transaction.atomic():
            with operator_access(user=user, reason=reason):
                yield from _csv_rows(form=form, as_operator=True)
        return

    with org_scope(form.organization):
        yield from _csv_rows(form=form, as_operator=False)


def _org_bound_queryset(model: Any, *, user: Any) -> Any:
    """Return a fail-closed base queryset for the requesting user's role.

    * **Superuser**: returns ``model.all_objects.all()`` — cross-tenant
      read access.  The view wraps evaluation in ``operator_read`` for audit
      logging.
    * **Regular member with active org**: returns ``model.objects.all()``
      which is RLS-scoped to the request's active org context.
    * **Regular member without active org**: returns ``model.objects.none()``
      — fail-closed: no org context, no data.
    """
    if is_platform_operator(user):
        return model.all_objects.all()
    if get_current_org_id() is None:
        return model.objects.none()
    return model.objects.all()


def _create_field_values(
    submission: FormSubmission, form: Form, data: dict[str, Any]
) -> None:
    """Persist field value snapshots for all active fields with submitted values.

    A JSON ``null`` for an optional field is the client's empty value, not a
    database value: ``FormFieldValue.value`` is non-null, so ``None`` is
    stored as the empty string.  The honeypot branch writes through this same
    helper without validation, so normalization lives here rather than in the
    serializer.
    """
    active_fields = form.fields.filter(is_active=True).order_by("order")
    for field in active_fields:
        submitted_value = data.get(field.name, "")
        if submitted_value is None:
            submitted_value = ""
        FormFieldValue.objects.create(
            submission=submission,
            organization=submission.organization,
            field=field,
            field_name=field.name,
            field_label=field.label,
            value=submitted_value,
        )


@dataclass(frozen=True)
class _AnalyticsPolicyContext:
    """The only request inputs the analytics policy reads: ``user``, ``session``.

    Analytics decides staff exclusion and authenticated identity linkage from
    ``user`` and mints the anonymous identifier in ``session`` (its rules 21
    and 22); nothing else on the request — body, headers, submitted data —
    reaches the on-commit analytics callback.
    """

    user: Any | None
    session: Any | None


def _session_actor(django_request: Any) -> Any | None:
    """Return the signed-in actor Django resolves from the request session.

    A missing session yields no actor. A session that is present but cannot
    be read raises: the caller treats an unknown actor as a skipped capture
    (fail-closed for exclusions) rather than mistaking the submitter for an
    anonymous one, and the persisted submission still answers normally.
    """
    if getattr(django_request, "session", None) is None:
        return None
    return get_user(django_request)


def _analytics_policy_context(
    request: HttpRequest | Request,
) -> _AnalyticsPolicyContext:
    """Snapshot the analytics policy inputs for one submission.

    The HTML page passes a plain Django request whose ``user`` the
    authentication middleware set from the session. The JSON adapter is a
    DRF view with no authenticators (``authentication_classes = []``,
    ``AllowAny`` — permission semantics unchanged), and DRF replaces the
    underlying request's user with an anonymous one on that path, so a
    signed-in submitter would look anonymous to analytics and configured
    staff exclusion would be bypassed. When the presented user is not
    authenticated, resolve the actor from the session the way Django does;
    the result feeds only the analytics policy read, never authorization.
    A session that cannot be read raises; the caller logs the failure and
    skips the capture instead of mistaking the submitter for an anonymous
    one.
    """
    django_request = getattr(request, "_request", request)
    presented_user = getattr(request, "user", None)
    if presented_user is not None and getattr(
        presented_user, "is_authenticated", False
    ):
        user = presented_user
    else:
        underlying_user = getattr(django_request, "user", None)
        if underlying_user is not None and getattr(
            underlying_user, "is_authenticated", False
        ):
            user = underlying_user
        else:
            user = _session_actor(django_request) or presented_user or underlying_user
    session = getattr(django_request, "session", None)
    if session is None:
        session = getattr(request, "session", None)
    return _AnalyticsPolicyContext(user=user, session=session)


def _capture_submission_analytics(
    submission: FormSubmission, request: HttpRequest | Request
) -> None:
    """Schedule the forms-submitted event on the write's commit (rule 21).

    Analytics is a required module (rule 43), so its services are imported
    directly and asked ``is_enabled()``: a switched-off analytics module
    registers no callback, and forms never probes the app registry for it.
    The callback receives only the analytics policy context snapshotted
    here, so both request adapters enforce the same configured exclusions.
    """
    from quickscale_modules_analytics.services import is_enabled as analytics_enabled

    if not analytics_enabled():
        return

    try:
        context = _analytics_policy_context(request)
    except Exception as exc:
        # No traceback: a backend error can carry actor-identifying text, and
        # the diagnostic must stay redaction-safe (rule 3.2).
        logger.warning(
            "Failed to resolve the analytics actor for submission #%s (form: %s, "
            "error: %s); skipping analytics capture.",
            submission.pk,
            submission.form.slug,
            type(exc).__name__,
        )
        return
    transaction.on_commit(lambda: _emit_submission_event(submission, context))


def _emit_submission_event(
    submission: FormSubmission, context: _AnalyticsPolicyContext
) -> None:
    """Best-effort emission of the forms-owned submission event (rule 22)."""
    # Lazy import — analytics is a required module, so these symbols resolve at
    # runtime, not at module load time.
    from quickscale_modules_analytics.services import capture_event, get_distinct_id

    try:
        # The policy context carries exactly the ``user``/``session`` inputs
        # ``get_distinct_id`` reads; the cast names that duck-typed seam.
        distinct_id = get_distinct_id(cast(HttpRequest, context))
        if not distinct_id.strip():
            return

        form_id = submission.form_id
        if form_id is None:
            return

        properties: dict[str, Any] = {"form_slug": submission.form.slug}
        properties.update(
            {
                "module": "forms",
                "form_id": str(form_id),
                "form_name": submission.form.title.strip(),
            }
        )
        capture_event(
            distinct_id=distinct_id,
            event=FORMS_SUBMITTED_EVENT,
            properties=properties,
        )
    except Exception:
        logger.warning(
            "Failed to capture analytics event for submission #%s (form: %s)",
            submission.pk,
            submission.form.slug,
            exc_info=True,
        )


def _declared_option_values(field: FormField) -> set[str]:
    """Return the field's declared option values as submitted-value strings."""
    options = field.options if isinstance(field.options, list) else []
    return {
        str(option["value"])
        for option in options
        if isinstance(option, dict) and "value" in option
    }


def _accepts_choice_value(field: FormField, value: str) -> bool:
    """Return whether *value* is a supported submission for a choice field.

    An option-backed select, radio, or checkbox accepts exactly its
    declared option values.  A checkbox with no declared options is the
    shipped React control's boolean toggle, whose renderer submits the
    literal strings ``"true"`` and ``"false"``; an optionless select or
    radio has no supported value.
    """
    declared_values = _declared_option_values(field)
    if declared_values:
        return value in declared_values
    return (
        field.field_type == FormField.FieldType.CHECKBOX
        and value in _BOOLEAN_CHECKBOX_VALUES
    )


def _choice_error(field: FormField, value: str) -> str | None:
    """Return the choice-validation error for *value*, if it is unsupported."""
    if field.field_type not in _OPTION_FIELD_TYPES:
        return None
    if _accepts_choice_value(field, value):
        return None
    return f"Select a valid choice. {value} is not one of the available options."


def _email_error(field: FormField, value: str) -> str | None:
    """Return the email-format error for *value*, if it is malformed."""
    if field.field_type != FormField.FieldType.EMAIL:
        return None
    email_pattern = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    if re.match(email_pattern, value):
        return None
    return "Enter a valid email address."


def _multiple_value_error(field: FormField) -> str | None:
    """Return the over-cardinality error for an option-backed choice field.

    A field backed by a scalar answer offers exclusive selection, so
    several submitted values are an explicit error, never a silent pick
    of the first or last.  Other scalar fields reject a list through the
    shared text check in :func:`_submitted_field_errors`.
    """
    if field.field_type in _OPTION_FIELD_TYPES and _declared_option_values(field):
        return "Choose only one option."
    return None


def _number_error(field: FormField, value: str) -> str | None:
    """Return the number-format or numeric-bound error for *value*."""
    if not _NUMBER_PATTERN.match(value):
        return "Enter a number."
    try:
        number = Decimal(value)
    except InvalidOperation:
        return "Enter a number."
    rules = field.validation_rules if isinstance(field.validation_rules, dict) else {}
    for rule_name, is_minimum in (("min", True), ("max", False)):
        if rule_name not in rules or rules[rule_name] is None:
            continue
        try:
            bound = Decimal(str(rules[rule_name]))
        except InvalidOperation:
            return f"Validation rule `{rule_name}` must be a number."
        if not bound.is_finite():
            return f"Validation rule `{rule_name}` must be a number."
        if is_minimum and number < bound:
            return f"This field must be at least {rules[rule_name]}."
        if not is_minimum and number > bound:
            return f"This field must be at most {rules[rule_name]}."
    return None


def _typed_value_error(field: FormField, value: str) -> str | None:
    """Return the type-format error for *value* on a typed field, if any.

    Number, date and URL values are checked here, in the common service
    both entry points share, instead of relying on browser controls.
    The submitted string is still stored verbatim.  Telephone values
    have no intrinsic format to check, so they stay text-shaped.
    """
    if field.field_type == FormField.FieldType.NUMBER:
        return _number_error(field, value)
    if field.field_type == FormField.FieldType.DATE:
        try:
            date.fromisoformat(value)
        except ValueError:
            return "Enter a valid date."
        return None
    if field.field_type == FormField.FieldType.URL:
        try:
            _URL_VALIDATOR(value)
        except DjangoValidationError:
            return "Enter a valid URL."
        return None
    return None


def _validator_errors(field: FormField, value: str) -> list[str]:
    """Return the field-validator errors for *value*, or an empty list."""
    try:
        make_field_validator(field)(value)
    except DRFValidationError as exc:
        detail = exc.detail
        if isinstance(detail, list):
            return list(detail)
        if isinstance(detail, tuple):
            return [str(error) for error in detail]
        return [str(detail)]
    return []


def _submitted_field_errors(field: FormField, submitted_value: Any) -> list[str]:
    """Return every validation error for one submitted value."""
    if submitted_value is None:
        return ["This field is required."] if field.required else []
    if isinstance(submitted_value, (list, tuple)):
        multiple_error = _multiple_value_error(field)
        if multiple_error is not None:
            return [multiple_error]
        return ["This field must be text."]
    if not isinstance(submitted_value, str):
        return ["This field must be text."]
    if field.required and not submitted_value:
        return ["This field is required."]
    if not submitted_value:
        return []
    choice_error = _choice_error(field, submitted_value)
    if choice_error is not None:
        return [choice_error]
    email_error = _email_error(field, submitted_value)
    if email_error is not None:
        return [email_error]
    typed_error = _typed_value_error(field, submitted_value)
    if typed_error is not None:
        return [typed_error]
    return _validator_errors(field, submitted_value)


def _neutralize_csv_cell(value: Any) -> str:
    """Prefix spreadsheet formula cells so exports stay inert when opened."""
    text = "" if value is None else str(value)
    stripped = text.lstrip()
    if stripped and stripped[0] in _SPREADSHEET_FORMULA_PREFIXES:
        return f"'{text}"
    return text


def _csv_rows(*, form: Form, as_operator: bool) -> Iterator[str]:
    """Yield the header and one chunk per submission, in CSV order."""
    # CSV column order follows form field definition order, not alphabetical
    # by field_name — preserves form-designer ordering.  Use all_objects on
    # the operator path to bypass RLS — a staff user with no org context or
    # a mismatched org must still see the correct columns.
    form_field_names: list[str] = list(
        FormField.all_objects.filter(form=form, is_active=True)
        .order_by("order")
        .values_list("name", flat=True)
    )
    extra_field_names: list[str] = list(
        FormFieldValue.all_objects.filter(submission__form=form)
        .exclude(field_name__in=form_field_names)
        .values("field_name")
        .annotate(first_pk=Min("pk"))
        .order_by("first_pk")
        .values_list("field_name", flat=True)
    )
    all_field_names = form_field_names + extra_field_names

    submission_queryset = (
        FormSubmission.all_objects if as_operator else FormSubmission.objects
    )
    submissions = (
        submission_queryset.filter(form=form)
        .order_by("-submitted_at")
        .prefetch_related(Prefetch("values", queryset=FormFieldValue.all_objects.all()))
        .iterator(chunk_size=200)
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)

    def _flush() -> str:
        data = buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)
        return data

    header = [
        "id",
        "submitted_at",
        "status",
        "is_spam",
        "ip_address",
    ] + all_field_names
    writer.writerow([_neutralize_csv_cell(cell) for cell in header])
    yield _flush()

    for submission in submissions:
        values_by_name = {
            value.field_name: value.value for value in submission.values.all()
        }
        row = [
            submission.pk,
            submission.submitted_at.isoformat(),
            submission.status,
            submission.is_spam,
            submission.ip_address or "",
        ] + [values_by_name.get(name, "") for name in all_field_names]
        writer.writerow([_neutralize_csv_cell(cell) for cell in row])
        yield _flush()
