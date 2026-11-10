"""Tests for forms' public service surface (Module Conventions rules 4, 23).

The moved rules are exercised directly: public-form resolution, the dynamic
field validation, the submission write flow and its side effects, the
organization-scoped admin boundary, the submission update, and the CSV
export.
"""

from __future__ import annotations

import csv
import io
from unittest.mock import Mock

import pytest
from django.core import mail
from django.test import RequestFactory, override_settings

from quickscale_modules_forms import services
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
)
from quickscale_modules_forms.services import FORMS_SUBMITTED_EVENT
from quickscale_modules_orgs.current_org import (
    get_current_org_id,
    org_scope,
    reset_current_org_id,
    set_current_org_id,
)

pytestmark = pytest.mark.django_db

#: Exactly the names rule 23 makes the module's public service surface.
SERVICE_SURFACE = [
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


def _submit_request(**meta):
    """Build the request object the public submit service reads."""
    return RequestFactory().post("/forms/api/test-contact/submit/", **meta)


def test_services_publishes_exactly_the_declared_surface() -> None:
    """``__all__`` is the module's public surface, and nothing else is public."""
    assert services.__all__ == SERVICE_SURFACE
    for name in SERVICE_SURFACE:
        assert hasattr(services, name), f"{name} is missing from services.py"


def test_services_names_the_forms_submitted_event() -> None:
    """Rule 22: the sending module owns its analytics event name."""
    assert FORMS_SUBMITTED_EVENT == "quickscale_forms_submitted"


def test_error_hierarchy_derives_from_the_module_base() -> None:
    """Rule 10: one ``FormsError`` base and a shaped 404 not-found error."""
    assert issubclass(FormsValidationError, FormsError)
    assert issubclass(FormNotFoundError, FormsError)
    assert FormNotFoundError.status_code == 404
    assert FormNotFoundError.default_code == "not_found"


def test_is_enabled_reads_the_module_enabled_setting() -> None:
    """Rule 1: ``is_enabled()`` reports ``QUICKSCALE_FORMS_ENABLED`` both ways."""
    with override_settings(QUICKSCALE_FORMS_ENABLED=True):
        assert services.is_enabled() is True
    with override_settings(QUICKSCALE_FORMS_ENABLED=False):
        assert services.is_enabled() is False


class TestPublicFormScope:
    """The flat public route resolves the System org (D2), not the session org."""

    def test_public_form_returns_the_active_system_form(self, form):
        assert services.public_form(slug="test-contact").pk == form.pk

    def test_returns_the_active_system_form_and_restores_context(self, form):
        with services.public_form_scope(slug="test-contact") as resolved:
            assert resolved.pk == form.pk
        assert get_current_org_id() is None

    def test_unknown_slug_raises_not_found(self):
        with pytest.raises(FormNotFoundError):
            with services.public_form_scope(slug="does-not-exist"):
                pass

    def test_inactive_form_raises_not_found(self, inactive_form):
        with pytest.raises(FormNotFoundError):
            with services.public_form_scope(slug="inactive"):
                pass

    def test_a_session_org_form_with_the_same_slug_does_not_shadow_system(
        self, form, org
    ):
        with org_scope(org):
            Form.all_objects.create(
                organization=org,
                title="Session Contact",
                slug=form.slug,
                is_active=True,
            )

        with services.public_form_scope(slug=form.slug) as resolved:
            assert resolved.pk == form.pk
            assert resolved.organization_id == form.organization_id


class TestSubmissionErrors:
    """The dynamic field rules the serializer and the submit service share."""

    def test_valid_payload_has_no_errors(self, form, form_field, email_field):
        with org_scope(form.organization):
            errors = services.submission_errors(
                form=form,
                data={"full_name": "Alice", "email": "alice@example.com"},
            )
        assert errors == {}

    def test_required_field_is_reported(self, form, form_field, email_field):
        with org_scope(form.organization):
            errors = services.submission_errors(form=form, data={"full_name": "Alice"})
        assert errors == {"email": ["This field is required."]}

    def test_unknown_key_is_reported(self, form, form_field, email_field):
        with org_scope(form.organization):
            errors = services.submission_errors(
                form=form,
                data={
                    "full_name": "Alice",
                    "email": "alice@example.com",
                    "unexpected": "x",
                },
            )
        assert errors == {"unexpected": ["Unknown field."]}

    def test_non_string_value_is_reported_as_text_only(self, form, form_field):
        with org_scope(form.organization):
            errors = services.submission_errors(
                form=form, data={"full_name": ["Alice"]}
            )
        assert errors == {"full_name": ["This field must be text."]}

    def test_malformed_email_is_reported(self, form, email_field):
        with org_scope(form.organization):
            errors = services.submission_errors(
                form=form, data={"email": "not-an-email"}
            )
        assert errors == {"email": ["Enter a valid email address."]}

    def test_missing_optional_field_and_null_are_accepted(
        self, form, form_field, optional_field
    ):
        with org_scope(form.organization):
            omitted = services.submission_errors(form=form, data={"full_name": "Alice"})
            null = services.submission_errors(
                form=form, data={"full_name": "Alice", "company": None}
            )
        assert omitted == {}
        assert null == {}

    def test_choice_outside_declared_options_is_reported(self, form):
        with org_scope(form.organization):
            FormField.all_objects.create(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.SELECT,
                label="Choice",
                name="choice",
                required=True,
                order=1,
                options=[
                    {"value": "low", "label": "Low"},
                    {"value": "high", "label": "High"},
                ],
            )
            errors = services.submission_errors(form=form, data={"choice": "medium"})
            accepted = services.submission_errors(form=form, data={"choice": "low"})
        assert "choice" in errors
        assert "valid choice" in errors["choice"][0]
        assert accepted == {}

    def test_optionless_checkbox_accepts_the_shipped_boolean_values(self, form):
        with org_scope(form.organization):
            FormField.all_objects.create(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.CHECKBOX,
                label="Subscribe",
                name="subscribe",
                required=True,
                order=1,
            )
            for value in ("true", "false"):
                assert (
                    services.submission_errors(form=form, data={"subscribe": value})
                    == {}
                )
            errors = services.submission_errors(form=form, data={"subscribe": "yes"})
        assert "subscribe" in errors


class TestSubmitPublicForm:
    """The whole public submission flow, from spam screening to side effects."""

    def test_creates_submission_and_field_value_snapshots(
        self, form, form_field, email_field, optional_field
    ):
        result = services.submit_public_form(
            form=form,
            data={
                "full_name": "Alice",
                "email": "alice@example.com",
                "company": None,
            },
            request=_submit_request(REMOTE_ADDR="10.0.0.1"),
        )

        assert result.message == form.success_message
        assert result.redirect_url is None
        assert result.notification_status == "queued"

        with org_scope(form.organization):
            submission = FormSubmission.all_objects.get(form=form)
            values = {
                value.field_name: value.value
                for value in FormFieldValue.all_objects.filter(submission=submission)
            }
        assert submission.is_spam is False
        assert values == {
            "full_name": "Alice",
            "email": "alice@example.com",
            "company": "",
        }

    def test_honeypot_persists_spam_and_omits_notification_status(
        self, form, form_field, email_field
    ):
        result = services.submit_public_form(
            form=form,
            data={
                "full_name": "Bot",
                "email": "bot@spam.example",
                "_hp_name": "I am a bot",
            },
            request=_submit_request(REMOTE_ADDR="10.0.0.2"),
        )

        assert result.notification_status is None
        assert result.as_payload() == {
            "message": form.success_message,
            "redirect_url": None,
        }
        with org_scope(form.organization):
            submission = FormSubmission.all_objects.get(form=form)
        assert submission.is_spam is True

    @override_settings(QUICKSCALE_FORMS_SPAM_PROTECTION_ENABLED=False)
    def test_honeypot_is_ignored_when_the_global_switch_is_off(
        self, form, form_field, email_field
    ):
        result = services.submit_public_form(
            form=form,
            data={
                "full_name": "Alice",
                "email": "alice@example.com",
                "_hp_name": "bot",
            },
            request=_submit_request(REMOTE_ADDR="10.0.0.3"),
        )

        assert result.notification_status == "queued"
        with org_scope(form.organization):
            submission = FormSubmission.all_objects.get(form=form)
        assert submission.is_spam is False

    def test_invalid_payload_raises_the_field_map_and_writes_nothing(
        self, form, form_field, email_field
    ):
        with pytest.raises(FormsValidationError) as exc_info:
            services.submit_public_form(
                form=form,
                data={"full_name": "Alice"},
                request=_submit_request(REMOTE_ADDR="10.0.0.4"),
            )

        assert exc_info.value.errors == {"email": ["This field is required."]}
        with org_scope(form.organization):
            assert not FormSubmission.all_objects.filter(form=form).exists()

    def test_non_object_payload_raises_the_shared_field_error(self, form):
        with pytest.raises(FormsValidationError) as exc_info:
            services.submit_public_form(
                form=form,
                data=[1, 2, 3],
                request=_submit_request(REMOTE_ADDR="10.0.0.9"),
            )

        assert exc_info.value.errors == {
            "non_field_errors": ["Request body must be a JSON object."]
        }

    def test_unknown_form_raises_not_found(self):
        with pytest.raises(FormNotFoundError):
            services.public_form(slug="does-not-exist")

    def test_redirect_url_and_custom_message_are_returned(
        self, form, form_field, email_field
    ):
        form.redirect_url = "/thank-you"
        form.success_message = "Thanks!"
        with org_scope(form.organization):
            form.save(update_fields=["redirect_url", "success_message"])

        result = services.submit_public_form(
            form=form,
            data={"full_name": "Alice", "email": "alice@example.com"},
            request=_submit_request(REMOTE_ADDR="10.0.0.6"),
        )

        assert result.as_payload() == {
            "message": "Thanks!",
            "redirect_url": "/thank-you",
            "notification_status": "queued",
        }

    def test_notification_and_analytics_are_scheduled_on_commit(
        self,
        form,
        form_field,
        email_field,
        monkeypatch,
        django_capture_on_commit_callbacks,
    ):
        capture_event = Mock()
        monkeypatch.setattr(
            "quickscale_modules_analytics.services.is_enabled",
            Mock(return_value=True),
        )
        monkeypatch.setattr(
            "quickscale_modules_analytics.services.get_distinct_id",
            Mock(return_value="session:visitor"),
        )
        monkeypatch.setattr(
            "quickscale_modules_analytics.services.capture_event",
            capture_event,
        )

        sent_before = len(mail.outbox)
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            services.submit_public_form(
                form=form,
                data={"full_name": "Alice", "email": "alice@example.com"},
                request=_submit_request(REMOTE_ADDR="10.0.0.7"),
            )
            assert len(mail.outbox) == sent_before

        assert len(callbacks) >= 1
        assert len(mail.outbox) == sent_before + 1
        capture_event.assert_called_once()
        assert capture_event.call_args.kwargs["event"] == FORMS_SUBMITTED_EVENT

    def test_disabled_analytics_never_captures(
        self, form, form_field, email_field, monkeypatch
    ):
        capture_event = Mock()
        monkeypatch.setattr(
            "quickscale_modules_analytics.services.is_enabled",
            Mock(return_value=False),
        )
        monkeypatch.setattr(
            "quickscale_modules_analytics.services.capture_event",
            capture_event,
        )

        services.submit_public_form(
            form=form,
            data={"full_name": "Alice", "email": "alice@example.com"},
            request=_submit_request(REMOTE_ADDR="10.0.0.8"),
        )

        capture_event.assert_not_called()


class TestAdminBoundary:
    """The organization-scoped read boundary and the mutable-field rule."""

    def test_operator_read_exposes_cross_tenant_rows(self, superuser, form, org_form):
        with services.operator_read(user=superuser, reason="test: operator read"):
            slugs = set(
                services.admin_forms(user=superuser).values_list("slug", flat=True)
            )
        assert {form.slug, org_form.slug} <= slugs

    def test_staff_without_org_context_is_fail_closed(self, staff_user):
        queryset = services.admin_forms(user=staff_user)
        assert queryset.query.is_empty()
        assert list(queryset) == []

    def test_staff_with_an_active_org_gets_a_scoped_queryset(self, staff_user, org):
        set_current_org_id(org.pk)
        try:
            queryset = services.admin_forms(user=staff_user)
            assert not queryset.query.is_empty()
            assert queryset.model is Form
        finally:
            reset_current_org_id()

    def test_admin_form_and_submission_raise_not_found(self, superuser, form):
        with pytest.raises(FormNotFoundError):
            services.admin_form(pk=99999, user=superuser)
        with pytest.raises(FormNotFoundError):
            services.admin_submission(
                form_id=form.pk,
                submission_id=99999,
                user=superuser,
            )

    def test_admin_submission_returns_the_field_value_snapshots(
        self, superuser, form, submission, field_value
    ):
        with services.operator_read(user=superuser, reason="test: operator read"):
            found = services.admin_submission(
                form_id=form.pk,
                submission_id=submission.pk,
                user=superuser,
            )
            assert found.pk == submission.pk
            assert [value.field_name for value in found.values.all()] == ["full_name"]

    def test_update_submission_applies_only_mutable_fields(
        self, form, submission, field_value
    ):
        updated = services.update_submission(
            submission=submission,
            changes={
                "status": FormSubmission.Status.READ,
                "is_spam": True,
                "ip_address": "203.0.113.9",
            },
        )

        assert updated.status == FormSubmission.Status.READ
        assert updated.is_spam is True
        with org_scope(form.organization):
            submission.refresh_from_db()
        assert submission.status == FormSubmission.Status.READ
        assert submission.ip_address == "127.0.0.1"

    def test_operator_read_is_a_pass_through_for_members(self, staff_user):
        with services.operator_read(user=staff_user, reason="test: member read"):
            assert get_current_org_id() is None


class TestExportRows:
    """The CSV export rules that used to live in the export view."""

    def test_operator_export_streams_a_neutralized_header_and_row(
        self, superuser, form, submission, field_value
    ):
        with org_scope(submission.organization):
            field_value.field_name = "=2+2"
            field_value.value = "  +SUM(A1:A2)"
            field_value.save(update_fields=["field_name", "value"])

        chunks = list(
            services.export_rows(
                form=form,
                user=superuser,
                reason="test: export",
            )
        )

        assert len(chunks) >= 2
        rows = list(csv.reader(io.StringIO("".join(chunks))))
        assert rows[0][0] == "id"
        assert rows[0][-1] == "'=2+2"
        assert rows[1][-1] == "'  +SUM(A1:A2)"

    def test_non_operator_export_runs_under_the_form_organization_scope(
        self, user, form, submission, field_value
    ):
        chunks = list(
            services.export_rows(
                form=form,
                user=user,
                reason="test: export",
            )
        )
        body = "".join(chunks)
        assert "full_name" in body
        assert "Alice" in body
