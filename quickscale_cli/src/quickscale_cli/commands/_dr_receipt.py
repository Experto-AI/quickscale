"""Carried evidence, receipt recording, and failure wording for DR execute.

Implementation detail of :mod:`quickscale_cli.commands.dr_commands`;
the facade resolves collaborators through the modules that define them,
so existing test patch targets keep working.
"""

from __future__ import annotations

from typing import Any

import click

import quickscale_cli.commands._dr_adapter as _dr_adapter
import quickscale_cli.commands._dr_report as _dr_report


def _mark_partial_execute_payload(execute_payload: dict[str, Any]) -> None:
    """Mark the execute payload partial when a surface needs follow-up."""
    database_payload = execute_payload["database"]
    if any(
        _dr_report._surface_result_requires_follow_up(surface)
        for surface in (
            execute_payload["env_vars"],
            execute_payload["database"],
            execute_payload["media"],
        )
        if isinstance(surface, dict)
    ) or (
        isinstance(database_payload, dict)
        and _dr_report._surface_result_completed_with_failure_warning(database_payload)
    ):
        execute_payload["status"] = "partial"


def _restore_carried_database_after_abort(
    execute_payload: dict[str, Any],
    *,
    carried_database_payload: Any,
    latest_execute_record: dict[str, Any] | None,
    snapshot_report: dict[str, Any],
) -> bool:
    """Restore carried database evidence over an aborted-run marker."""
    current_database = execute_payload.get("database")
    carried_status = (
        str(carried_database_payload.get("status") or "").strip()
        if isinstance(carried_database_payload, dict)
        else ""
    )
    current_dump = snapshot_report.get("authoritative_dump")
    catalog_proves_replacement = isinstance(current_dump, dict) and (
        _dr_report._parse_receipt_timestamp(current_dump.get("restored_at")) is not None
        or str(current_dump.get("status") or "").strip() == "restored"
    )
    # No carried database payload (omitted surface, identity-mismatched
    # record, or no prior receipt at all) plus a catalog-proved
    # replacement: an abort before dispatch must not store a retryable
    # marker a later resume would dispatch against.
    omitted_database_evidence = (
        carried_database_payload is None and catalog_proves_replacement
    )
    if (
        (
            carried_database_payload is not None
            and (
                carried_status != "skipped"
                or _dr_report._stale_database_receipt(
                    latest_execute_record, snapshot_report
                )
            )
        )
        or omitted_database_evidence
    ) and (
        isinstance(current_database, dict)
        and str(current_database.get("status") or "").strip() == "incomplete"
        and str(current_database.get("reason") or "").startswith("not attempted")
    ):
        # A skipped marker normally proves no effects: keep the
        # incomplete selection pending for resume.  But when the
        # current catalog already proves this dump restored, the
        # skipped marker is the stale evidence itself — restoring it
        # (below) preserves the refusal a bare resume must honor.
        # The database was selected but an earlier surface aborted the
        # run before dispatch: no new database evidence exists, so the
        # carried payload (and its original age) stands instead of an
        # incomplete marker that a later bare resume would retry.  An
        # omitted or absent database surface is the same no-evidence
        # marker: its synthetic skipped payload preserves the stop.
        execute_payload["database"] = (
            carried_database_payload
            if carried_database_payload is not None
            else {"status": "skipped"}
        )
        _mark_partial_execute_payload(execute_payload)
        return True
    return False


def _apply_stale_database_stop(
    execute_payload: dict[str, Any],
    *,
    database_evidence_carried: bool,
    latest_execute_record: dict[str, Any] | None,
    snapshot_report: dict[str, Any],
) -> bool:
    """Flag a stale carried database stop and name its manual step."""
    stale_database_stop = False
    if database_evidence_carried and latest_execute_record is not None:
        carried_database_now = execute_payload.get("database")
        carried_status_now = (
            str(carried_database_now.get("status") or "").strip()
            if isinstance(carried_database_now, dict)
            else ""
        )
        is_do_not_rerun_evidence = (
            carried_status_now == "manual_required"
            and isinstance(carried_database_now, dict)
            and carried_database_now.get("do_not_rerun") is True
        )
        if (
            isinstance(carried_database_now, dict)
            and (
                carried_status_now in {"skipped", "completed"}
                or is_do_not_rerun_evidence
            )
            and _dr_report._stale_database_receipt(
                latest_execute_record, snapshot_report
            )
        ):
            # A stale skipped marker, a completed receipt that predates
            # the catalog's proved replacement, or stale do-not-rerun
            # manual evidence (which resume selection treats as
            # completed) republishes without a database attempt: the
            # aggregate must keep the manual stop visible instead of
            # publishing a plain completed skip, recrediting the
            # earlier completion, or repeating the old diagnosis as a
            # successful bare resume.
            stale_database_stop = True
            execute_payload["status"] = "partial"
            execute_payload["manual_reconciliation"] = (
                "The database surface was not run in this execution, "
                "and the current catalog proves this snapshot's dump "
                "was already restored outside the latest record's "
                "database evidence. Reconcile the current target state "
                "by hand before any fresh database execute; do not "
                "re-run the restore blindly."
            )
    return stale_database_stop


def _apply_unresolved_database_stop(
    execute_payload: dict[str, Any],
    *,
    seeded_database_payload: Any,
    carried_database_payload: Any,
    stale_database_stop: bool,
    resume: bool,
    database: bool,
    media: bool,
    env_vars: bool,
) -> bool:
    """Flag an unresolved carried do-not-rerun database stop."""
    unresolved_database_stop = False
    carried_database_current = execute_payload.get("database")
    # Genuinely carried evidence is still the seeded payload object (or
    # the abort-preserve restoration of the carried payload) after the
    # loop; a dispatched attempt replaces it with a fresh payload.
    database_genuinely_carried = carried_database_current is not None and any(
        carried_database_current is candidate
        for candidate in (seeded_database_payload, carried_database_payload)
        if isinstance(candidate, dict)
    )
    database_resume_requested = resume and (
        database or not (database or media or env_vars)
    )
    if (
        database_resume_requested
        and database_genuinely_carried
        and not stale_database_stop
        and isinstance(carried_database_current, dict)
        and str(carried_database_current.get("status") or "").strip()
        == "manual_required"
        and carried_database_current.get("do_not_rerun") is True
    ):
        # Current (not stale) do-not-rerun evidence is never dispatched
        # on resume, but its database outcome is still unresolved: a
        # database resume or bare resume that does no database work
        # must not read as success while that outcome is outstanding.
        # A media-only resume does not request the database surface and
        # keeps its ordinary follow-up reporting.
        unresolved_database_stop = True
        execute_payload["status"] = "partial"
        if _dr_report._do_not_rerun_replacement_proved(carried_database_current):
            execute_payload["manual_reconciliation"] = (
                "The database surface was not run in this execution "
                "because its latest record carries do-not-rerun "
                "evidence from a restore that already replaced the "
                "target. Reconcile the current target state by hand "
                "before any fresh database execute; do not re-run the "
                "restore blindly."
            )
        else:
            execute_payload["manual_reconciliation"] = (
                "The database surface was not run in this execution "
                "because its latest record carries unresolved do-not-rerun "
                "evidence: the restore outcome is unconfirmed and may "
                "already have replaced the target. Reconcile the current "
                "target state by hand before any fresh database execute; "
                "do not re-run the restore blindly."
            )
    return unresolved_database_stop


def _stamp_carried_database_evidence(
    execute_payload: dict[str, Any],
    *,
    database_evidence_carried: bool,
    unresolved_database_stop: bool,
    latest_execute_record: dict[str, Any] | None,
) -> None:
    """Stamp carried evidence with its original recorded time."""
    if not (
        (database_evidence_carried or unresolved_database_stop)
        and latest_execute_record is not None
    ):
        return
    # This run republishes the carried database surface without new
    # database evidence.  Stamp it with the original receipt's
    # recorded time so the stale-receipt guard compares the dump's
    # restored_at against the evidence age, not this append's time.
    carried_database = execute_payload.get("database")
    evidence_recorded_at = latest_execute_record.get("recorded_at")
    if (
        isinstance(carried_database, dict)
        and isinstance(evidence_recorded_at, str)
        and evidence_recorded_at.strip()
    ):
        # Preserve-first: a second carry must keep the original
        # evidence time already stamped on the surface, never the
        # fresher append time of the receipt that carried it here.
        carried_database.setdefault("_evidence_recorded_at", evidence_recorded_at)


def _finalize_media_destination(execute_payload: dict[str, Any]) -> None:
    """Normalize the media destination in the payload and its top field."""
    media_surface = execute_payload.get("media")
    if isinstance(media_surface, dict) and "target_destination" in media_surface:
        media_surface = {
            **media_surface,
            "target_destination": _dr_report._normalize_media_destination(
                media_surface.get("target_destination")
            ),
        }
        execute_payload["media"] = media_surface
    execute_payload["media_destination"] = _dr_report._media_destination_from_surface(
        execute_payload.get("media")
    )


def _is_proved_unlinked_snapshot_refusal(exc: BaseException) -> bool:
    """True only for pre-write refusals that prove nothing was stored."""
    _record_text = str(exc) if isinstance(exc, click.ClickException) else ""
    _core_text = (
        _record_text.split(" failed: ", 1)[-1]
        if _record_text.startswith("DR adapter '")
        else _record_text
    )
    _proved_prefixes = (
        "Cannot record verification for snapshot '",
        "Restore blocked because the requested snapshot does not have "
        "an authoritative database dump artifact",
        "Backup snapshot '",
    )
    return _core_text.startswith(_proved_prefixes) and (
        "has not produced a database dump yet" in _core_text
        or "does not have an authoritative dump" in _core_text
        or "does not have an authoritative database dump" in _core_text
    )


def _record_execute_verification(
    context: Any,
    *,
    snapshot_id: str,
    execute_payload: dict[str, Any],
) -> tuple[str | None, bool]:
    """Record the execute receipt; return its error and unconfirmed flag."""
    record_error: str | None = None
    record_unconfirmed = False
    try:
        _dr_adapter._record_verification(
            context,
            snapshot_id=snapshot_id,
            phase="execute",
            status=execute_payload["status"],
            payload=execute_payload,
        )
    except KeyboardInterrupt:
        # A second interruption while recording leaves storage
        # unconfirmed; the aggregate below is still echoed so completed
        # or uncertain effects stay visible instead of vanishing with
        # the interrupt.
        record_error = (
            "Interrupted while recording the verification receipt; "
            "whether it was stored is unconfirmed."
        )
        record_unconfirmed = True
        execute_payload["verification_record_error"] = record_error
        execute_payload["verification_record_unconfirmed"] = True
    except UnicodeDecodeError:
        # Undecodable bridge output is withheld whole: storage stays
        # unconfirmed and the aggregate below still prints with its
        # manual stop instead of escaping with no output at all.
        record_error = "verification response could not be decoded"
        record_unconfirmed = True
        execute_payload["verification_record_error"] = record_error
        execute_payload["verification_record_unconfirmed"] = True
    except (click.ClickException, OSError) as exc:
        # The aggregate is echoed below in every case: a completed
        # database replacement whose receipt append fails must stay
        # visible (with its surfaces and manual next step) instead of
        # being masked by the record failure, and a surface refusal
        # already recorded in the payload (for example a
        # present-but-unlinked snapshot whose verification append
        # refuses for the same reason) likewise.  Only the classified
        # unlinked-snapshot refusal proves nothing was stored; any
        # other failure (a publication error after the local write, or
        # a transport launch error whose request may never have
        # arrived) leaves storage unconfirmed and is signalled as such.
        # Proved non-storage is only the identifiable pre-write refusals
        # (verification append, restore admission, rollback pin), whose
        # authored messages lead the classified bridge frame.  Incidental
        # diagnostic text carrying the same phrases stays unconfirmed.
        if _is_proved_unlinked_snapshot_refusal(exc):
            record_error = str(exc)
        elif isinstance(exc, click.ClickException):
            record_error = str(exc)
            record_unconfirmed = True
        else:
            record_error = "verification transport failed"
            record_unconfirmed = True
        execute_payload["verification_record_error"] = record_error
        if record_unconfirmed:
            execute_payload["verification_record_unconfirmed"] = True
    return record_error, record_unconfirmed


def _completed_with_post_replacement_warning(surface: dict[str, Any]) -> bool:
    """True for a completed surface carrying a post-replacement warning."""
    return str(surface.get("status") or "").strip() == "completed" and (
        isinstance(surface.get("warnings"), list)
        and any(
            isinstance(warning, dict)
            and warning.get("code") == "restore_post_replacement_failed"
            for warning in surface["warnings"]
        )
    )


def _apply_record_failure_database_stop(
    execute_payload: dict[str, Any],
    *,
    record_error: str | None,
    stale_database_stop: bool,
    unresolved_database_stop: bool,
) -> None:
    """Downgrade the aggregate and name the stop after a record failure."""
    if record_error:
        # A receipt that was not (provably) stored is never a completed
        # aggregate, whatever the surfaces did: the printed payload must
        # not claim a completion no record proves.
        execute_payload["status"] = "partial"
    database_surface = execute_payload.get("database")
    if (
        record_error
        and isinstance(database_surface, dict)
        and (
            str(database_surface.get("status") or "").strip() == "completed"
            or database_surface.get("do_not_rerun") is True
        )
    ):
        # The replacement already happened (or may have), so the missing
        # receipt must never read as permission for a fresh execute:
        # name the manual stop in the payload itself, where JSON readers
        # see it, and in text output below.  Completed and uncertain
        # effects keep different words: only a completed surface may be
        # called completed.  A stale or unresolved no-dispatch stop
        # already named its diagnosis above; retain it and let the
        # verification_record_error fields report the publication
        # failure separately instead of overwriting the stop.
        if stale_database_stop or unresolved_database_stop:
            pass
        elif _completed_with_post_replacement_warning(database_surface):
            execute_payload["manual_reconciliation"] = (
                "The database restore already replaced the target "
                "before the verification record failed, but the "
                "restore did not finalize. Keep deployment blocked and "
                "reconcile the current target state by hand before any "
                "fresh execute; do not re-run the restore blindly."
            )
        elif str(database_surface.get("status") or "").strip() == "completed":
            execute_payload["manual_reconciliation"] = (
                "The database restore already completed before the "
                "verification record failed. Keep deployment blocked and "
                "reconcile the current target state by hand before any "
                "fresh execute; do not re-run the restore blindly."
            )
        elif _dr_report._do_not_rerun_replacement_proved(database_surface):
            execute_payload["manual_reconciliation"] = (
                "The database restore already replaced the target "
                "before the verification record failed. Keep deployment "
                "blocked and reconcile the current target state by hand "
                "before any fresh execute; do not re-run the restore "
                "blindly."
            )
        else:
            execute_payload["manual_reconciliation"] = (
                "The database restore may already have completed before "
                "the verification record failed; treat its effects as "
                "uncertain. Keep deployment blocked and reconcile the "
                "current target state by hand before any fresh execute; "
                "do not re-run the restore blindly."
            )
