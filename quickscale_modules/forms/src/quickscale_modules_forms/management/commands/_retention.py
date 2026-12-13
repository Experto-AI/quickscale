"""Retention anonymization behind ``quickscale_forms_anonymize_submissions``.

The retention operation lives beside the command that invokes it because it
enters through orgs' command-only ``operator_access_for_command`` (Module
Conventions rule 44 keeps that entry inside ``management/commands/``), and it
owns the run's ``transaction.atomic()`` so the command module opens no
transaction of its own (rule 17).
"""

from __future__ import annotations

# Submissions read and updated per batch.  Mirrors the bounded-chunk
# precedent of the Forms CSV export iterator (chunk_size=200) so an expired
# backlog never materializes as one Python list or one SQL IN list.
_BATCH_SIZE = 200


def anonymize_expired_submissions(*, dry_run: bool = False) -> list[tuple[str, int]]:
    """Anonymize each form's submissions older than its retention window.

    Rule 17: the retention operation owns its ``transaction.atomic()``, so
    the command module opens no transaction of its own.  Every form is
    visited regardless of which organization the current GUC names, and each
    update runs in its form's own organization scope so FORCE RLS's
    write-path policy admits it.  Eligible submissions are processed in
    ``_BATCH_SIZE`` batches by ascending pk, so neither the dry run nor a
    real run loads the whole backlog into memory.

    Args:
        dry_run: Count what a real run would anonymize without writing.

    Returns:
        One ``(form slug, affected submission count)`` pair per form that has
        submissions past its retention window, in form order.
    """
    from datetime import timedelta

    from django.db import transaction
    from django.db.models import Q
    from django.utils import timezone

    from quickscale_modules_forms.models import Form, FormSubmission
    from quickscale_modules_orgs.current_org import (
        operator_access_for_command,
        org_scope,
    )

    results: list[tuple[str, int]] = []
    now = timezone.now()

    # A row still carries personal data while its IP or its user agent is
    # stored, so a submission that arrived without an IP (but with a user
    # agent) stays in scope; an already-anonymized row matches neither arm.
    needs_anonymization = Q(ip_address__isnull=False) | ~Q(user_agent="")

    with transaction.atomic():
        # Phase 1 — Read form inventory with operator_access_for_command
        # (SELECT-only cross-tenant read).  Ensures every form is visited
        # regardless of which org the GUC is set to; the command variant
        # records this command's name in the audit log.
        with operator_access_for_command(
            command="quickscale_forms_anonymize_submissions",
            reason="forms_anonymize: read form inventory",
        ):
            forms = list(Form.all_objects.all())

        for form in forms:
            if form.data_retention_days == 0:
                # 0 = keep forever
                continue

            cutoff = now - timedelta(days=form.data_retention_days)

            eligible = FormSubmission.all_objects.filter(
                form=form,
                submitted_at__lt=cutoff,
            ).filter(needs_anonymization)

            # Phase 2 — Read eligible submission PKs in bounded batches
            # within the form's org via the command operator scope.  The
            # dry run counts the same scoped predicate; a real run walks
            # it by ascending pk so each bounded update — which drops its
            # rows out of the predicate — cannot disturb the rows still
            # to read, and the loop ends exactly at the backlog's end.
            # The updates themselves run under org_scope so FORCE RLS
            # write-path policy allows them.
            with operator_access_for_command(
                command="quickscale_forms_anonymize_submissions",
                reason="forms_anonymize: read old submission PKs",
            ):
                if dry_run:
                    count = eligible.count()
                    if count:
                        results.append((form.slug, count))
                    continue

                anonymized = 0
                visited = False
                last_pk: int | None = None
                while True:
                    batch = eligible.order_by("pk")
                    if last_pk is not None:
                        batch = batch.filter(pk__gt=last_pk)
                    batch_pks = list(batch.values_list("pk", flat=True)[:_BATCH_SIZE])
                    if not batch_pks:
                        break
                    visited = True
                    last_pk = batch_pks[-1]

                    # Phase 3 — Update this batch inside the form's
                    # owning org scope.  Every write uses the public
                    # ``objects`` manager under ``org_scope`` so FORCE
                    # RLS sees the correct ``app.current_org_id``
                    # (write-path policy), and the needs-anonymization
                    # predicate alone is re-applied so a row anonymized
                    # since it was read is not counted again.  The cutoff
                    # is not rechecked: a concurrent edit moving
                    # submitted_at inside the window is outside this
                    # run's actors and remains a known limit.
                    with org_scope(form.organization):
                        anonymized += (
                            FormSubmission.objects.filter(pk__in=batch_pks)
                            .filter(needs_anonymization)
                            .update(ip_address=None, user_agent="")
                        )
                if visited:
                    results.append((form.slug, anonymized))

    return results
