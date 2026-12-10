"""Tracked submission notifications for the Forms module (rules 20-21).

Forms sends every email through notifications' ``send_notification``; the
module declares ``notifications`` in ``required_modules`` and carries no
fallback sender.  The send is scheduled with ``transaction.on_commit`` so a
rolled-back submission sends nothing.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import TYPE_CHECKING, Any

from django.db import transaction

from quickscale_modules_notifications.services import (
    NotificationsError,
    is_enabled,
    send_notification,
)

if TYPE_CHECKING:
    from quickscale_modules_forms.models import FormSubmission

# Module Conventions rule 46: a private file logs on its facade's channel.
logger = logging.getLogger("quickscale_modules_forms.views")

_TRACKED_SUBMISSION_TEMPLATE_KEY = "quickscale_forms.submission"

#: ``NotificationMessage.Status`` values that report a failed dispatch.
#: Notifications persists a provider failure on its own message row and returns
#: normally, so the refreshed status is the only synchronous signal.
_FAILED_MESSAGE_STATUSES = frozenset({"failed", "partial"})


def notify_submission(submission: "FormSubmission") -> str:
    """Prepare the tracked notification for a new non-spam submission.

    A preparation failure never affects the form submission response; once the
    send runs — on commit, or immediately outside a transaction — only
    notifications' own ``NotificationsError`` is tolerated (rules 21 and 43),
    so a configuration or programming error stays visible.  Returns a status
    string: "queued", "no_recipients", "skipped_spam", "skipped", or
    "enqueue_error"; a skipped email never reports "queued".

    The returned value describes the scheduled send workflow, not delivery: a
    ``NotificationsError`` raised after commit and a provider failure persisted
    on the returned message are both logged without recipient addresses and
    leave the value at "queued" (the recorded public forms exception in
    ``decisions.md``).
    """
    if submission.is_spam:
        return "skipped_spam"

    if not is_enabled():
        # Rules 20/43: the sender asks the required module before sending and
        # reports a skipped send as skipped instead of queued; the question
        # stays outside the preparation catch so a failing question is never
        # swallowed as "enqueue_error".
        logger.warning(
            "Notifications module is disabled — notification for submission #%s skipped",
            submission.pk,
        )
        return "skipped"

    try:
        status, dispatch = _prepare_submission_notification(submission)
    except Exception:
        logger.warning(
            "Unexpected error preparing notification for submission #%s",
            submission.pk,
            exc_info=True,
        )
        return "enqueue_error"
    if dispatch is not None:
        # Rule 21: the effect belongs to the write's commit, not to the caller.
        transaction.on_commit(dispatch)
    return status


def _prepare_submission_notification(
    submission: "FormSubmission",
) -> tuple[str, Callable[[], None] | None]:
    # dereference submission.form inside org_scope so
    # that lazy FK traversal finds the related Form under the correct
    # RLS context.  Extract the fields we need before the scope exits.
    from quickscale_modules_orgs.current_org import org_scope

    with org_scope(submission.organization):
        form = submission.form
        notify_emails_raw = form.notify_emails if form else ""
        form_slug = form.slug if form else "unknown"
        form_pk = form.pk if form else None

    recipients = [
        email.strip() for email in notify_emails_raw.split(",") if email.strip()
    ]
    if not recipients:
        logger.warning(
            "No notify_emails configured for form '%s' (pk=%s) — notification skipped",
            form_slug,
            form_pk,
        )
        return "no_recipients", None

    # CR-P3-006: materialize notification context inside a short org scope
    # so FORCE RLS allows reading committed FormFieldValue rows via the
    # DB-level app.current_org_id GUC.  The scope exits before the actual
    # delivery so we never hold a live transaction for remote calls.
    with org_scope(submission.organization):
        notification_context = _build_submission_notification_context(submission)

    def _dispatch() -> None:
        try:
            message = send_notification(
                template_key=_TRACKED_SUBMISSION_TEMPLATE_KEY,
                recipients=recipients,
                context=notification_context,
                # Rule 50: a public submission is about no platform user; the
                # submitter's address is still covered by the fallback when
                # they hold an account.
                about_users=[],
                tags=["forms"],
                metadata={"workflow": "form-submission"},
            )
        except NotificationsError:
            # Best-effort: a notification failure never blocks submission
            # processing, and any other error (rule 43) stays visible.
            logger.warning(
                "Failed to send notification email for submission #%s (form: %s)",
                submission.pk,
                form_slug,
                exc_info=True,
            )
            return

        # A provider failure is persisted on the message and returned without
        # raising.  Refresh the status so the failure reaches operator logs
        # without recipient addresses (the recorded forms exception).
        status = getattr(message, "status", None)
        if status is not None and hasattr(message, "refresh_from_db"):
            try:
                message.refresh_from_db(fields=["status"])
                status = getattr(message, "status", None)
            except Exception:
                # The send already happened; a status read that fails must not
                # turn a successful submission into an error (rule 21).
                logger.warning(
                    "Could not read notification status for submission #%s (form: %s)",
                    submission.pk,
                    form_slug,
                    exc_info=True,
                )
                return
        if status in _FAILED_MESSAGE_STATUSES:
            logger.warning(
                "Notification delivery failed for submission #%s (form: %s)",
                submission.pk,
                form_slug,
            )

    logger.warning(
        "Queueing notification for submission #%s (form: %s) to %d recipient(s)",
        submission.pk,
        form_slug,
        len(recipients),
    )
    return "queued", _dispatch


def _build_submission_notification_context(
    submission: "FormSubmission",
) -> dict[str, Any]:
    form = submission.form
    # CR-P3-006: use all_objects to bypass TenantManager scoping.
    # This function can be called after tenant_context() exits (post-commit),
    # so the ContextVar may be None — the TenantManager would return zero
    # rows, causing notification emails to lose field values.
    from quickscale_modules_forms.models import FormFieldValue

    field_pairs = [
        [fv.field_label, fv.value]
        for fv in FormFieldValue.all_objects.filter(submission=submission).order_by(
            "field__order", "field_name"
        )
    ]
    submitter_name = next(
        (value for label, value in field_pairs if "name" in label.lower()),
        None,
    )

    return {
        "form_title": form.title,
        "submitted_at": str(submission.submitted_at),
        "fields": field_pairs,
        "ip_address": submission.ip_address or "unknown",
        "status": submission.status,
        "submitter_name": submitter_name or "",
    }
