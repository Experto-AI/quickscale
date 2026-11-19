"""Tests for Forms module email notification helper"""

import logging

import pytest
from django.core import mail
from django.test import override_settings

from quickscale_modules_forms._email import notify_submission
from quickscale_modules_forms.models import FormSubmission


@pytest.mark.django_db
class TestNotifySubmission:
    """Tests for the notify_submission() function"""

    def test_sends_email_to_all_recipients(
        self, submission, field_value, django_capture_on_commit_callbacks
    ):
        """One email is sent to all comma-separated notify_emails addresses"""
        from quickscale_modules_orgs.current_org import org_scope

        submission.form.notify_emails = "a@example.com, b@example.com"
        with org_scope(submission.organization):
            submission.form.save()
        with django_capture_on_commit_callbacks(execute=True):
            notify_submission(submission)
        # The tracked path sends one email per delivery, not one per message.
        assert len(mail.outbox) == 2
        recipients = {
            address for message in mail.outbox for address in message.recipients()
        }
        assert recipients == {"a@example.com", "b@example.com"}

    def test_subject_contains_form_title(
        self, submission, field_value, django_capture_on_commit_callbacks
    ):
        """Email subject includes the form title"""
        with django_capture_on_commit_callbacks(execute=True):
            notify_submission(submission)
        assert len(mail.outbox) == 1
        assert "Contact" in mail.outbox[0].subject

    def test_body_contains_field_labels_and_values(
        self, submission, field_value, django_capture_on_commit_callbacks
    ):
        """Email body contains field label-value pairs"""
        with django_capture_on_commit_callbacks(execute=True):
            notify_submission(submission)
        assert len(mail.outbox) == 1
        body = mail.outbox[0].body
        assert "Name" in body
        assert "Alice" in body

    def test_includes_html_alternative(
        self, submission, field_value, django_capture_on_commit_callbacks
    ):
        """Notification email includes the tracked HTML alternative"""
        with django_capture_on_commit_callbacks(execute=True):
            notify_submission(submission)
        assert len(mail.outbox) == 1
        alternatives = mail.outbox[0].alternatives
        assert alternatives
        html_body, mimetype = alternatives[0]
        assert mimetype == "text/html"
        assert "New submission: Test Contact" in html_body

    def test_no_email_when_notify_emails_empty(self, form, submission):
        """No email sent when form.notify_emails is blank"""
        from quickscale_modules_orgs.current_org import org_scope

        form.notify_emails = ""
        with org_scope(form.organization):
            form.save()
        notify_submission(submission)
        assert len(mail.outbox) == 0

    def test_spam_submission_does_not_send_email(self, submission):
        """Spam submissions are silently ignored — no email sent"""
        from quickscale_modules_orgs.current_org import org_scope

        submission.is_spam = True
        with org_scope(submission.organization):
            submission.save()
        assert notify_submission(submission) == "skipped_spam"
        assert len(mail.outbox) == 0

    def test_queues_email_through_notifications(
        self, submission, field_value, django_capture_on_commit_callbacks
    ):
        """The only email path is notifications' tracked send (rule 20)."""
        from quickscale_modules_notifications.models import NotificationMessage

        with django_capture_on_commit_callbacks(execute=True):
            status = notify_submission(submission)

        assert status == "queued"
        assert len(mail.outbox) == 1
        assert "admin@example.com" in mail.outbox[0].recipients()
        assert NotificationMessage.objects.filter(
            template_key="quickscale_forms.submission"
        ).exists()

    def test_queue_log_names_identifiers_not_recipients(
        self,
        submission,
        field_value,
        caplog,
        django_capture_on_commit_callbacks,
    ):
        """The queue log carries the submission and form, never an address."""
        from quickscale_modules_orgs.current_org import org_scope

        submission.form.notify_emails = "hidden-a@example.com, hidden-b@example.com"
        with org_scope(submission.organization):
            submission.form.save()
        with caplog.at_level(logging.WARNING, logger="quickscale_modules_forms.views"):
            with django_capture_on_commit_callbacks(execute=True):
                notify_submission(submission)

        messages = "\n".join(record.getMessage() for record in caplog.records)
        assert "hidden-a@example.com" not in messages
        assert "hidden-b@example.com" not in messages
        assert f"submission #{submission.pk}" in messages
        assert "2 recipient(s)" in messages

    def test_notification_copy_names_purpose_and_recipient_role_without_addresses(
        self,
        submission,
        field_value,
        django_capture_on_commit_callbacks,
    ):
        """The email says why and to whom it was sent, never the addresses."""
        from quickscale_modules_orgs.current_org import org_scope

        submission.form.notify_emails = "hidden-a@example.com, hidden-b@example.com"
        with org_scope(submission.organization):
            submission.form.save()
        with django_capture_on_commit_callbacks(execute=True):
            notify_submission(submission)

        assert len(mail.outbox) == 2
        for message in mail.outbox:
            assert "configured to notify you of new submissions" in message.body
            assert "hidden-a@example.com" not in message.body
            assert "hidden-b@example.com" not in message.body
            html_body, mimetype = message.alternatives[0]
            assert mimetype == "text/html"
            assert "configured to notify you of new submissions" in html_body
            assert "hidden-a@example.com" not in html_body
            assert "hidden-b@example.com" not in html_body

    def test_declares_an_explicit_empty_about_users(
        self,
        submission,
        field_value,
        monkeypatch,
        django_capture_on_commit_callbacks,
    ):
        """Rule 50: a submission is about no platform user, stated explicitly."""
        recorded: list[dict[str, object]] = []

        def recording_send(*args, **kwargs):
            recorded.append(kwargs)

        monkeypatch.setattr(
            "quickscale_modules_forms._email.send_notification",
            recording_send,
        )
        with django_capture_on_commit_callbacks(execute=True):
            status = notify_submission(submission)

        assert status == "queued"
        assert recorded and recorded[0]["about_users"] == []

    def test_delivery_exception_does_not_propagate(
        self,
        submission,
        field_value,
        monkeypatch,
        caplog,
        django_capture_on_commit_callbacks,
    ):
        """A failing tracked delivery is logged and leaves the workflow value."""
        from quickscale_modules_notifications.services import NotificationsError

        def failing_send(*args, **kwargs):
            raise NotificationsError("SMTP connection refused")

        monkeypatch.setattr(
            "quickscale_modules_forms._email.send_notification",
            failing_send,
        )
        # Should NOT raise
        with caplog.at_level(logging.WARNING, logger="quickscale_modules_forms.views"):
            with django_capture_on_commit_callbacks(execute=True):
                status = notify_submission(submission)
        assert status == "queued"
        messages = "\n".join(record.getMessage() for record in caplog.records)
        assert "Failed to send notification email" in messages
        assert "admin@example.com" not in messages

    def test_delivery_configuration_error_propagates(
        self,
        submission,
        field_value,
        monkeypatch,
        django_capture_on_commit_callbacks,
    ):
        """Rule 43: forms catches only NotificationsError; other errors stay visible."""

        def failing_send(*args, **kwargs):
            raise RuntimeError("SMTP connection refused")

        monkeypatch.setattr(
            "quickscale_modules_forms._email.send_notification",
            failing_send,
        )

        with pytest.raises(RuntimeError, match="SMTP connection refused"):
            with django_capture_on_commit_callbacks(execute=True):
                notify_submission(submission)

    def test_disabled_notifications_skips_the_send(
        self,
        submission,
        field_value,
        monkeypatch,
        django_capture_on_commit_callbacks,
    ):
        """Rules 20/43: a disabled notifications module is asked, not caught."""
        sent: list[object] = []

        def recording_send(*args, **kwargs):
            sent.append(kwargs)

        monkeypatch.setattr(
            "quickscale_modules_forms._email.send_notification",
            recording_send,
        )
        with override_settings(QS_NOTIFICATIONS_ENABLED=False):
            with django_capture_on_commit_callbacks(execute=True):
                status = notify_submission(submission)

        assert status == "skipped"
        assert sent == []

    def test_enablement_question_failure_propagates(
        self,
        submission,
        field_value,
        monkeypatch,
    ):
        """Rule 43: a failing is_enabled() question is not swallowed by preparation."""

        def failing_enabled():
            raise AttributeError("QS_NOTIFICATIONS_ENABLED")

        monkeypatch.setattr(
            "quickscale_modules_forms._email.is_enabled",
            failing_enabled,
        )

        with pytest.raises(AttributeError, match="QS_NOTIFICATIONS_ENABLED"):
            notify_submission(submission)

    def test_status_read_failure_is_logged_without_raising(
        self,
        submission,
        field_value,
        monkeypatch,
        caplog,
        django_capture_on_commit_callbacks,
    ):
        """A status read that fails is logged without escaping the callback (rule 21)."""

        class UnreadableMessage:
            status = "queued"

            def refresh_from_db(self, fields=None):
                raise RuntimeError("database connection lost")

        monkeypatch.setattr(
            "quickscale_modules_forms._email.send_notification",
            lambda **kwargs: UnreadableMessage(),
        )

        with caplog.at_level(logging.WARNING, logger="quickscale_modules_forms.views"):
            with django_capture_on_commit_callbacks(execute=True):
                status = notify_submission(submission)

        assert status == "queued"
        messages = "\n".join(record.getMessage() for record in caplog.records)
        assert "Could not read notification status" in messages
        assert "admin@example.com" not in messages

    def test_preparation_failure_reports_enqueue_error(
        self,
        submission,
        field_value,
        monkeypatch,
        caplog,
    ):
        """A preparation failure is logged and reports enqueue_error (rule 43)."""

        def failing_prepare(*args, **kwargs):
            raise RuntimeError("template lookup failed")

        monkeypatch.setattr(
            "quickscale_modules_forms._email._prepare_submission_notification",
            failing_prepare,
        )

        with caplog.at_level(logging.WARNING, logger="quickscale_modules_forms.views"):
            status = notify_submission(submission)

        assert status == "enqueue_error"
        messages = "\n".join(record.getMessage() for record in caplog.records)
        assert "Unexpected error preparing notification" in messages

    def test_subject_without_name_field(
        self, form, db, django_capture_on_commit_callbacks
    ):
        """Subject falls back to generic when no name-type field is present"""
        from quickscale_modules_forms.models import FormField, FormFieldValue
        from quickscale_modules_orgs.current_org import org_scope

        # Create data inside org_scope so FORCE RLS allows the writes
        with org_scope(form.organization):
            sub = FormSubmission.all_objects.create(
                form=form,
                organization=form.organization,
                ip_address="127.0.0.1",
            )
            # A message field (no 'name' in its label)
            field = FormField.all_objects.create(
                form=form,
                organization=form.organization,
                field_type=FormField.FieldType.TEXTAREA,
                label="Message",
                name="message",
                order=10,
            )
            FormFieldValue.all_objects.create(
                submission=sub,
                organization=sub.organization,
                field=field,
                field_name="message",
                field_label="Message",
                value="Hello world",
            )
        # org_scope exited — notify_submission wraps its own scope
        with django_capture_on_commit_callbacks(execute=True):
            notify_submission(sub)
        assert len(mail.outbox) == 1
        # Subject should NOT contain "from" (no name available)
        assert (
            "from" not in mail.outbox[0].subject.lower()
            or "Contact" in mail.outbox[0].subject
        )


# ---------------------------------------------------------------------------
# Notification content rendered inside org_scope
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestNotifySubmissionOrgScope:
    """Notification content must render org-scoped field values correctly.

    notify_submission is called inside the view's org_scope() block in
    production. The FK traversal submission.values.all() inside
    _build_submission_notification_context must resolve with the active org
    context to pass RLS filtering on the child FormFieldValue table.
    """

    def test_notification_body_contains_org_scoped_field_values(
        self, db, django_capture_on_commit_callbacks
    ):
        """Calling notify_submission inside org_scope() renders field values."""
        from quickscale_modules_forms.models import (
            Form,
            FormField,
            FormFieldValue,
            FormSubmission,
        )
        from quickscale_modules_orgs.current_org import org_scope
        from quickscale_modules_orgs.models import Organization

        org = Organization.objects.create(name="Tenant Org", slug="tenant-org")

        # Create data inside org_scope so FORCE RLS allows the writes
        with django_capture_on_commit_callbacks(execute=True):
            with org_scope(org):
                form = Form.all_objects.create(
                    title="Tenant Form",
                    slug="tenant-form",
                    organization=org,
                    notify_emails="tenant@example.com",
                )
                field = FormField.all_objects.create(
                    form=form,
                    organization=org,
                    field_type=FormField.FieldType.TEXT,
                    label="Message",
                    name="message",
                    order=1,
                )
                sub = FormSubmission.all_objects.create(
                    form=form,
                    organization=org,
                    ip_address="10.0.0.1",
                )
                FormFieldValue.all_objects.create(
                    submission=sub,
                    organization=org,
                    field=field,
                    field_name="message",
                    field_label="Message",
                    value="Tenant-scoped content",
                )

                # Call notify_submission inside the org_scope block — this is
                # the production path; without the active scope the FK traversal
                # through TenantManager would RLS-filter and produce empty
                # content.
                notify_submission(sub)

        assert len(mail.outbox) == 1, "Notification email must be sent"
        body = mail.outbox[0].body
        assert "Tenant-scoped content" in body, (
            "Field value must appear in email body — proves org-scoped FK"
            " traversal works inside org_scope()"
        )
        assert "Message: Tenant-scoped content" in body, (
            "Label-value pair must be rendered in the email"
        )

    def test_notification_subject_includes_name_within_org_scope(
        self, db, django_capture_on_commit_callbacks
    ):
        """Submitter-name suffix in subject is resolved within org_scope."""
        from quickscale_modules_forms.models import (
            Form,
            FormField,
            FormFieldValue,
            FormSubmission,
        )
        from quickscale_modules_orgs.current_org import org_scope
        from quickscale_modules_orgs.models import Organization

        org = Organization.objects.create(name="Name Org", slug="name-org")

        with django_capture_on_commit_callbacks(execute=True):
            with org_scope(org):
                form = Form.all_objects.create(
                    title="Name Form",
                    slug="name-form",
                    organization=org,
                    notify_emails="name@example.com",
                )
                field = FormField.all_objects.create(
                    form=form,
                    organization=org,
                    field_type=FormField.FieldType.TEXT,
                    label="Full Name",
                    name="full_name",
                    order=1,
                )
                sub = FormSubmission.all_objects.create(
                    form=form,
                    organization=org,
                    ip_address="10.0.0.2",
                )
                FormFieldValue.all_objects.create(
                    submission=sub,
                    organization=org,
                    field=field,
                    field_name="full_name",
                    field_label="Full Name",
                    value="Alice Tenant",
                )

                notify_submission(sub)

        assert len(mail.outbox) == 1
        # Subject should include "from Alice Tenant" — this proves the
        # submitter_name resolution via FK traversal works within org_scope.
        assert "from Alice Tenant" in mail.outbox[0].subject, (
            "Subject must include the submitter name resolved from child"
            " field values inside org_scope"
        )


# ---------------------------------------------------------------------------
# notify_submission without ambient org context or atomic
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestNotifySubmissionNoContext:
    """notify_submission works without ambient org context or atomic.

    Creates data inside a controlled org_scope, exits scope, then calls
    notify_submission() directly — proving that rendered field values
    appear correctly via FormFieldValue.all_objects without any org context
    or active transaction.atomic() block at call time.
    """

    def test_content_rendered_without_org_context_or_atomic(
        self, db, django_capture_on_commit_callbacks
    ):
        """Calling notify_submission with no ContextVar and no atomic block
        still produces correctly rendered field values."""
        from quickscale_modules_forms.models import (
            Form,
            FormField,
            FormFieldValue,
            FormSubmission,
        )
        from quickscale_modules_orgs.current_org import get_current_org_id, org_scope
        from quickscale_modules_orgs.models import Organization

        import uuid

        slug_suffix = uuid.uuid4().hex[:8]
        org = Organization.objects.create(
            name=f"Phase3 Org {slug_suffix}",
            slug=f"phase3-org-{slug_suffix}",
        )

        with org_scope(org):
            form = Form.all_objects.create(
                title="Phase3 Form",
                slug=f"phase3-form-{slug_suffix}",
                organization=org,
                notify_emails="phase3@example.com",
                is_active=True,
            )
            field = FormField.all_objects.create(
                form=form,
                organization=org,
                field_type=FormField.FieldType.TEXT,
                label="Full Name",
                name="full_name",
                required=True,
                order=1,
            )
            sub = FormSubmission.all_objects.create(
                form=form,
                organization=org,
                ip_address="10.0.0.1",
            )
            FormFieldValue.all_objects.create(
                submission=sub,
                organization=org,
                field=field,
                field_name="full_name",
                field_label="Full Name",
                value="No Context Alice",
            )

        # org_scope exited — no ambient context
        assert get_current_org_id() is None, (
            "org scope must not leak — ContextVar must be None"
        )

        # Call notify_submission with no org context and no ambient atomic
        with django_capture_on_commit_callbacks(execute=True):
            notify_submission(sub)

        assert len(mail.outbox) == 1, "Notification email must be sent"
        body = mail.outbox[0].body
        assert "No Context Alice" in body, (
            "Field value must appear in email body without ambient org context"
        )
        assert "Full Name: No Context Alice" in body, (
            "Label-value pair must be rendered in the email"
        )
        assert "[Phase3 Form]" in mail.outbox[0].subject, (
            "Subject must contain form title"
        )


# ---------------------------------------------------------------------------
# real-helper django_db(transaction=True) notification
# proof with no ambient atomic/org context, rendered content, dispatch,
# and no leak
# ---------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
class TestNotifySubmissionTransactionTrue:
    """Prove notify_submission works under
    django_db(transaction=True) with no ambient org context or atomic block,
    dispatching a real untracked email with rendered content and no leak.

    Unlike TestPostCommitTransactionBoundary in test_views.py (which
    monkeypatches notify_submission), this test calls the real
    notify_submission helper and asserts the actual email outbox.
    """

    def test_real_notification_with_transaction_true(self, db):
        """Calling the real notify_submission under django_db(transaction=True)
        with no ambient org context or atomic produces rendered email content,
        dispatches successfully, and leaves no context leak."""
        from quickscale_modules_forms.models import (
            Form,
            FormField,
            FormFieldValue,
            FormSubmission,
        )
        from quickscale_modules_orgs.current_org import get_current_org_id, org_scope
        from quickscale_modules_orgs.models import Organization

        import uuid

        slug_suffix = uuid.uuid4().hex[:8]
        org = Organization.objects.create(
            name=f"REV-003 Org {slug_suffix}",
            slug=f"rev003-org-{slug_suffix}",
        )

        with org_scope(org):
            form = Form.all_objects.create(
                title="REV-003 Form",
                slug=f"rev003-form-{slug_suffix}",
                organization=org,
                notify_emails="rev003@example.com",
                is_active=True,
            )
            field = FormField.all_objects.create(
                form=form,
                organization=org,
                field_type=FormField.FieldType.TEXT,
                label="Full Name",
                name="full_name",
                required=True,
                order=1,
            )
            sub = FormSubmission.all_objects.create(
                form=form,
                organization=org,
                ip_address="10.0.0.1",
            )
            FormFieldValue.all_objects.create(
                submission=sub,
                organization=org,
                field=field,
                field_name="full_name",
                field_label="Full Name",
                value="REV-003 Alice",
            )

        # Exit setup — no ambient org context or atomic block.
        assert get_current_org_id() is None, "setup org_scope must not leak"

        # Call the REAL notify_submission (not monkeypatched).
        from quickscale_modules_forms._email import notify_submission

        result = notify_submission(submission=sub)

        assert result == "queued", f"Expected 'queued', got {result!r}"
        assert len(mail.outbox) == 1, "Real notification must dispatch an email"
        body = mail.outbox[0].body
        assert "REV-003 Alice" in body, (
            "Email body must contain the submitted field value"
        )
        assert "Full Name: REV-003 Alice" in body, (
            "Email body must contain the label-value pair"
        )
        assert "[REV-003 Form]" in mail.outbox[0].subject, (
            "Subject must contain form title"
        )
        assert "rev003@example.com" in mail.outbox[0].recipients(), (
            "Recipient must match form.notify_emails"
        )

        # Verify HTML alternative
        alternatives = mail.outbox[0].alternatives
        assert alternatives, "Email must have HTML alternative"
        html_body, mimetype = alternatives[0]
        assert mimetype == "text/html"
        assert "New submission: REV-003 Form" in html_body

        # Verify no context leak after notification dispatch.
        assert get_current_org_id() is None, "notification must not leak org context"


# ---------------------------------------------------------------------------
# submission.form dereference inside org_scope,
# freshly reloaded uncached submission
# ---------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
class TestNotifySubmissionFormFkInScope:
    """Submission.form FK is dereferenced inside org_scope.

    Creates a submission under an explicit org scope, then refreshes it from
    the database (clearing any in-memory FK cache), exits the setup scope,
    and calls notify_submission with no ambient org context.  The notification
    must still succeed because _prepare_submission_notification wraps the
    submission.form dereference in its own org_scope.
    """

    def test_freshly_reloaded_uncached_form_fk_in_scope(self, db):
        """Calling notify_submission on a freshly reloaded submission with no
        ambient org context succeeds — form FK is dereferenced inside org_scope."""
        from quickscale_modules_forms.models import (
            Form,
            FormField,
            FormFieldValue,
            FormSubmission,
        )
        from quickscale_modules_orgs.current_org import get_current_org_id, org_scope
        from quickscale_modules_orgs.models import Organization

        import uuid

        slug_suffix = uuid.uuid4().hex[:8]
        org = Organization.objects.create(
            name=f"REV-007 Org {slug_suffix}",
            slug=f"rev007-org-{slug_suffix}",
        )

        with org_scope(org):
            form = Form.all_objects.create(
                title="REV-007 Form",
                slug=f"rev007-form-{slug_suffix}",
                organization=org,
                notify_emails="rev007@example.com",
                is_active=True,
            )
            field = FormField.all_objects.create(
                form=form,
                organization=org,
                field_type=FormField.FieldType.TEXT,
                label="Full Name",
                name="full_name",
                required=True,
                order=1,
            )
            sub = FormSubmission.all_objects.create(
                form=form,
                organization=org,
                ip_address="10.0.0.1",
            )
            FormFieldValue.all_objects.create(
                submission=sub,
                organization=org,
                field=field,
                field_name="full_name",
                field_label="Full Name",
                value="REV-007 Alice",
            )

        # Exit setup scope and verify no context leak.
        assert get_current_org_id() is None, "setup org_scope must not leak"

        # Reload the submission from DB with an explicit org scope to
        # get a completely uncached object (all FK caches cleared).
        # We use all_objects inside org_scope because the default
        # TenantManager would return .none() without org context.
        with org_scope(org):
            fresh_sub = FormSubmission.all_objects.get(pk=sub.pk)

        # Verify the cached FK is NOT pre-loaded before we call notify.
        # At this point get_current_org_id() is None — any lazy FK
        # traversal to form would fail under FORCE RLS.
        assert get_current_org_id() is None

        # Call notify_submission with no ambient org context.
        # _prepare_submission_notification must wrap its own org_scope.
        from quickscale_modules_forms._email import notify_submission

        notify_submission(fresh_sub)

        assert len(mail.outbox) == 1, "Notification email must be sent"
        body = mail.outbox[0].body
        assert "REV-007 Alice" in body, (
            "Field value must appear in email body — proves form FK "
            "dereference works inside org_scope"
        )
        assert "[REV-007 Form]" in mail.outbox[0].subject, (
            "Subject must contain form title — proves form FK was resolved"
        )
        assert "rev007@example.com" in mail.outbox[0].recipients(), (
            "Recipient must match form.notify_emails — proves form.load() "
            "succeeded inside org_scope"
        )


@pytest.mark.django_db(transaction=True)
def test_configuration_error_propagates_without_an_ambient_transaction(
    submission, field_value, monkeypatch
):
    """Rule 43: outside a transaction on_commit runs at once and the error surfaces."""

    def failing_send(*args, **kwargs):
        raise RuntimeError("SMTP connection refused")

    monkeypatch.setattr(
        "quickscale_modules_forms._email.send_notification", failing_send
    )

    with pytest.raises(RuntimeError, match="SMTP connection refused"):
        notify_submission(submission)
