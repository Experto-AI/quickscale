"""Admission, preparation, and surface dispatch for DR execute.

Implementation detail of :mod:`quickscale_cli.commands.dr_commands`;
the facade resolves collaborators through the modules that define them,
so existing test patch targets keep working.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import click

import quickscale_cli.commands._dr_adapter as _dr_adapter
import quickscale_cli.commands._dr_report as _dr_report
import quickscale_core.dr_engine._primitives as _primitives
from quickscale_core.dr_engine._safe_failures import (
    safe_backup_failure_message,
)


def _require_execute_surface_selection(
    *, database: bool, media: bool, env_vars: bool, resume: bool
) -> None:
    """Reject an execute invocation that selects no operational surface."""
    if not any((database, media, env_vars)) and not resume:
        raise click.ClickException(
            "Choose at least one operational surface: --database, --media, or --env-vars."
        )


def _require_production_rollback_pin(
    context: Any, *, hours: int | None, reason: str | None, resume: bool
) -> None:
    """Require a rollback pin before executing against a production route."""
    if resume or not context.route.involves_production():
        return
    if hours is not None and str(reason or "").strip():
        return
    raise click.ClickException(
        "Routes involving Railway production require --rollback-pin-hours and --rollback-pin-reason before execution."
    )


def _require_resume_rollback_pin(
    context: Any,
    existing_rollback_pin: dict[str, Any] | None,
    *,
    hours: int | None,
    reason: str | None,
    resume: bool,
) -> None:
    """Require a rollback pin (or an active stored one) when resuming production."""
    if not (context.route.involves_production() and resume):
        return
    if hours is not None and str(reason or "").strip():
        return
    if existing_rollback_pin is not None and existing_rollback_pin.get("active"):
        return
    raise click.ClickException(
        "Routes involving Railway production require --rollback-pin-hours and --rollback-pin-reason before execution."
    )


def _fetch_latest_execute_record(
    context: Any,
    *,
    snapshot_id: str,
    resume: bool,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Fetch the snapshot report and latest execute record for this run."""
    snapshot_report = _dr_adapter._fetch_snapshot_report(
        context,
        snapshot_id=snapshot_id,
        sidecar_payloads=_dr_adapter._SNAPSHOT_SIDECAR_PAYLOADS,
    )
    latest_execute_record = _dr_report._latest_route_phase_record(
        snapshot_report,
        route=context.route.label,
        phase="execute",
    )
    if resume and latest_execute_record is None:
        raise click.ClickException(
            "Cannot resume execute because no prior execute record is stored for this route and snapshot. "
            "If a database restore may already have completed without a stored record, "
            "reconcile the current target state by hand first instead of a fresh execute."
        )
    return snapshot_report, latest_execute_record


def _require_resume_identity_and_media_proof(
    context: Any,
    *,
    snapshot_id: str,
    resume: bool,
    latest_execute_record: dict[str, Any] | None,
) -> None:
    """Bind a resumed record's identity and carried media destination."""
    if not (resume and latest_execute_record is not None):
        return
    # Bind carried results to this run's snapshot/route/source/target
    # before surface selection, the rollback-pin write, or execution.
    _dr_report._require_execute_record_identity(
        context,
        latest_execute_record,
        snapshot_id=snapshot_id,
    )
    # A carried completed media surface is evidence about the object
    # store it copied into. Prove that store still resolves to the
    # recorded destination through a read-only dry-run sync before
    # any effect; a dry run that cannot resolve its destination
    # refuses here with the adapter's own diagnostic.
    latest_payload = latest_execute_record.get("payload")
    carried_media = (
        latest_payload.get("media") if isinstance(latest_payload, dict) else None
    )
    if (
        isinstance(carried_media, dict)
        and str(carried_media.get("status") or "").strip() == "completed"
    ):
        if _dr_report._endpoint_form_unresolvable(
            context.target_runtime_variables.get("AWS_S3_ENDPOINT_URL")
        ):
            raise click.ClickException(
                "Cannot resume execute because the latest execute record's "
                "media_destination does not match this run; refusing to carry "
                "its results over. Reconcile the current target state by hand "
                "first, then start a fresh execute without --resume for "
                "deliberately selected surfaces; never repeat a completed "
                "database restore from a refused receipt."
            )
        dry_run_result = _dr_adapter._run_media_sync(
            context,
            snapshot_id=snapshot_id,
            dry_run=True,
        )
        _dr_report._require_media_destination_match(
            latest_execute_record,
            dry_run_result.get("target_destination")
            if isinstance(dry_run_result, dict)
            else None,
        )


def _resolve_execute_selection(
    context: Any,
    *,
    snapshot_id: str,
    database: bool,
    media: bool,
    env_vars: bool,
    resume: bool,
    latest_execute_record: dict[str, Any] | None,
    source_lost_confirmation: str | None,
) -> tuple[Any, bool, bool]:
    """Resolve selected surfaces and the fresh-carry database probe."""
    selected_surfaces = _dr_report._resolve_execute_surface_selection(
        latest_execute_record=latest_execute_record,
        database=database,
        media=media,
        env_vars=env_vars,
        resume=resume,
    )
    if source_lost_confirmation is not None and "database" not in selected_surfaces:
        raise click.ClickException("--source-lost requires the --database surface.")

    carry_database_evidence = False
    latest_identity_ok = False
    if not resume and latest_execute_record is not None:
        # A fresh execute must not supersede prior database evidence for
        # this identity with a newer receipt: when the database surface
        # does not run below, its carried payload (stamped) is recorded
        # instead.  An identity-mismatched record carries nothing and
        # blocks nothing — the fresh run records only its own surfaces.
        try:
            _dr_report._require_execute_record_identity(
                context,
                latest_execute_record,
                snapshot_id=snapshot_id,
            )
        except click.ClickException:
            latest_identity_ok = False
        else:
            latest_identity_ok = True
            carry_database_evidence = "database" not in selected_surfaces
    return selected_surfaces, carry_database_evidence, latest_identity_ok


def _require_not_stale_database_receipt(
    *,
    snapshot_report: dict[str, Any],
    selected_surfaces: Any,
    latest_execute_record: dict[str, Any] | None,
    resume: bool,
) -> None:
    """Refuse a database resume whose receipt predates a proved restore."""
    if not (
        resume and latest_execute_record is not None and "database" in selected_surfaces
    ):
        return
    # A receipt-storing failure on an earlier resumed attempt leaves
    # the previous receipt latest: it can read ``failed`` (or even
    # ``skipped``) while the replacement it would retry actually
    # completed and relinked in that attempt.  The dump's restored
    # timestamp in the current catalog proves that case regardless
    # of a later artifact validation, so refuse instead of letting
    # the stale receipt dispatch the replacement again.
    if _dr_report._stale_database_receipt(latest_execute_record, snapshot_report):
        raise click.ClickException(
            "Cannot resume the database surface because the current "
            "catalog proves this snapshot's dump was already restored "
            "and the latest record's database evidence predates that "
            "restore, never selected the database surface, or is not "
            "proved current against the restored dump; refusing "
            "to repeat the replacement from that stale receipt. "
            "Reconcile the current target state by hand first; never "
            "repeat a completed database restore from a refused receipt."
        )


def _existing_rollback_pin(
    context: Any,
    *,
    snapshot_report: dict[str, Any],
    hours: int | None,
    reason: str | None,
    resume: bool,
) -> dict[str, Any] | None:
    """Return the stored rollback pin after the resume pin check."""
    rollback_pin_payload = snapshot_report.get("rollback_pin")
    existing_rollback_pin = (
        rollback_pin_payload if isinstance(rollback_pin_payload, dict) else None
    )
    _require_resume_rollback_pin(
        context,
        existing_rollback_pin,
        hours=hours,
        reason=reason,
        resume=resume,
    )
    return existing_rollback_pin


def _apply_requested_rollback_pin(
    context: Any,
    *,
    snapshot_id: str,
    existing_rollback_pin: dict[str, Any] | None,
    hours: int | None,
    reason: str | None,
) -> dict[str, Any] | None:
    """Record a newly requested rollback pin, else keep the existing one."""
    rollback_pin: dict[str, Any] | None = existing_rollback_pin
    if hours is not None and str(reason or "").strip():
        rollback_report = _dr_adapter._set_rollback_pin(
            context,
            snapshot_id=snapshot_id,
            hours=hours,
            reason=str(reason),
        )
        rollback_pin = rollback_report.get("rollback_pin")
    return rollback_pin


def _build_execute_payload(
    context: Any,
    *,
    snapshot_id: str,
    rollback_pin: dict[str, Any] | None,
    resume: bool,
    latest_execute_record: dict[str, Any] | None,
    carry_database_evidence: bool,
    latest_identity_ok: bool,
) -> tuple[dict[str, Any], Any]:
    """Seed the execute payload and read the carried database payload."""
    execute_payload: dict[str, Any] = {
        "status": "completed",
        "snapshot_id": snapshot_id,
        "route": context.route.label,
        "source": {
            "environment": context.route.source_environment,
            "service": context.source_service,
            "railway_environment": context.source_railway_environment,
            "endpoint": context.source_endpoint,
        },
        "target": {
            "environment": context.route.target_environment,
            "service": context.target_service,
            "railway_environment": context.target_railway_environment,
            "endpoint": context.target_endpoint,
        },
        "rollback_pin": rollback_pin,
        "media_destination": None,
        "env_vars": {"status": "skipped"},
        "database": {"status": "skipped"},
        "media": {"status": "skipped"},
    }
    if resume:
        execute_payload.update(
            _dr_report._latest_execute_surface_payloads(latest_execute_record)
        )
    elif carry_database_evidence:
        carried_payloads = _dr_report._latest_execute_surface_payloads(
            latest_execute_record
        )
        if "database" in carried_payloads:
            execute_payload["database"] = carried_payloads["database"]

    carried_database_payload = None
    if latest_execute_record is not None and (resume or latest_identity_ok):
        carried_database_payload = _dr_report._latest_execute_surface_payloads(
            latest_execute_record
        ).get("database")
    return execute_payload, carried_database_payload


def _classify_surface_failure(exc: BaseException, surface_name: str) -> dict[str, Any]:
    """Return the recorded payload for one failed surface attempt."""
    if isinstance(exc, _dr_adapter._PostReplacementAdapterFailure):
        # The core reported this failure after the replacement
        # completed: proved do-not-rerun evidence with the authored
        # message preserved, never a retryable failure.
        return {
            "status": "manual_required",
            "error": (
                "The database restore already replaced the target "
                "database before this failure. Do not re-run the "
                "restore: reconcile the current target state by "
                "hand first (with the orgs module: "
                "`quickscale_orgs_reconcile_restore`; without it: "
                "keep deployment blocked and escalate to the "
                f"rollback owner). {_primitives._redact_database_connection_urls(str(exc))}"
            ),
            "error_type": "PostReplacementAdapterFailure",
            "do_not_rerun": True,
        }
    elif isinstance(exc, _dr_adapter._UnconfirmedAdapterOutcome):
        # The restore was dispatched but its outcome was never
        # received: the replacement may already have happened.
        # Record uncertain do-not-rerun evidence, never a retryable
        # failure a bare resume would dispatch again.
        return {
            "status": "manual_required",
            "error": (
                "The database restore outcome is unconfirmed: the "
                "adapter response was lost after dispatch, so the "
                "restore may already have replaced the target "
                "database. Do not re-run the restore: reconcile the "
                "current target state by hand first (with the orgs "
                "module: `quickscale_orgs_reconcile_restore`; "
                "without it: keep deployment blocked and escalate "
                "to the rollback owner). "
                f"Bridge outcome: {exc}"
            ),
            "error_type": "UnconfirmedAdapterOutcome",
            "do_not_rerun": True,
        }
    elif isinstance(exc, click.ClickException):
        # The bridge already classified its child output; the redaction is
        # a defence-in-depth pass for a CLI-authored message.
        if surface_name == "database" and (
            _dr_adapter._database_failure_uncertain_outcome(str(exc))
        ):
            # pg_restore reported failure without proving commit or
            # rollback: the replacement state is uncertain, so the
            # surface is do-not-rerun manual evidence.
            return {
                "status": "manual_required",
                "error": (
                    "The database restore outcome is unconfirmed: "
                    "pg_restore reported failure without proving "
                    "whether the target was replaced. Do not re-run "
                    "the restore: reconcile the current target "
                    "state by hand first (with the orgs module: "
                    "`quickscale_orgs_reconcile_restore`; without "
                    "it: keep deployment blocked and escalate to "
                    f"the rollback owner). {_primitives._redact_database_connection_urls(str(exc))}"
                ),
                "error_type": exc.__class__.__name__,
                "do_not_rerun": True,
            }
        elif surface_name == "database" and (
            _dr_adapter._database_failure_completed_effects(str(exc))
        ):
            # A framed post-replacement failure (for example the
            # forward migration after pg_restore): the target was
            # already replaced, so record do-not-rerun manual
            # evidence instead of a retryable failure.
            return {
                "status": "manual_required",
                "error": (
                    "The database restore already replaced the "
                    "target database before this failure. Do not "
                    "re-run the restore: reconcile the current "
                    "target state by hand first (with the orgs "
                    "module: `quickscale_orgs_reconcile_restore`; "
                    "without it: keep deployment blocked and "
                    f"escalate to the rollback owner). {_primitives._redact_database_connection_urls(str(exc))}"
                ),
                "error_type": exc.__class__.__name__,
                "do_not_rerun": True,
            }
        else:
            return {
                "status": "failed",
                "error": _primitives._redact_database_connection_urls(str(exc)),
                "error_type": exc.__class__.__name__,
            }
    elif isinstance(exc, KeyboardInterrupt):
        # An interrupted surface may already have changed the target
        # (a database restore may have replaced it).  Record the
        # uncertainty as manual evidence instead of losing the run:
        # for the database surface the payload is do-not-rerun, so a
        # later resume can never repeat the replacement blindly.
        interrupted_payload: dict[str, Any] = {
            "status": "manual_required",
            "error": (
                f"Interrupted during the {surface_name} surface. "
                "Reconcile the current target state by hand before "
                "any retry; never report this surface as completed "
                "or suggest blind replay."
            ),
            "error_type": "KeyboardInterrupt",
        }
        if surface_name == "database":
            interrupted_payload["do_not_rerun"] = True
            interrupted_payload["error"] = (
                "Interrupted during the database surface; the "
                "restore may already have replaced the target "
                "database. Do not re-run the restore: reconcile the "
                "current target state by hand first (with the orgs "
                "module: `quickscale_orgs_reconcile_restore`; "
                "without it: keep deployment blocked and escalate "
                "to the rollback owner)."
            )
        return interrupted_payload
    else:
        # An arbitrary exception is untrusted: withhold it whole instead
        # of echoing a URL-shaped fragment of its text.
        return {
            "status": "failed",
            "error": safe_backup_failure_message(exc),
            "error_type": exc.__class__.__name__,
        }


def _execute_selected_surfaces(
    context: Any,
    *,
    snapshot_id: str,
    snapshot_report: dict[str, Any],
    selected_surfaces: Any,
    latest_execute_record: dict[str, Any] | None,
    env_sync_plan: dict[str, Any],
    resume: bool,
    execute_payload: dict[str, Any],
    source_lost_confirmation: str | None,
    run_one_surface: Callable[..., dict[str, Any]],
) -> bool:
    """Run each selected surface in order; True when a selected surface failed."""
    latest_surface_statuses = _dr_report._latest_execute_surface_statuses(
        latest_execute_record
    )
    surface_failure = False
    abort_remaining = False
    for surface_name in _dr_report._DR_EXECUTE_SURFACES:
        if surface_name not in selected_surfaces:
            continue

        if resume and latest_surface_statuses.get(surface_name) == "completed":
            # Keep the carried-forward completed payload (seeded into
            # execute_payload from the latest record) untouched: it is
            # durable do-not-rerun evidence a later resume must still
            # recognize, warnings included.  Overwriting it with a
            # skipped marker would lose that evidence on re-record.
            continue

        if abort_remaining:
            execute_payload[surface_name] = {
                "status": "incomplete",
                "reason": "not attempted because an earlier selected surface failed",
            }
            continue

        try:
            surface_payload = run_one_surface(
                context,
                surface_name,
                snapshot_id=snapshot_id,
                snapshot_report=snapshot_report,
                env_sync_plan=env_sync_plan,
                source_lost_confirmation=source_lost_confirmation,
            )
            execute_payload[surface_name] = surface_payload
            if _dr_report._surface_result_failed(surface_payload):
                surface_failure = True
            elif surface_name == "database" and (
                _dr_report._surface_result_completed_with_failure_warning(
                    surface_payload
                )
            ):
                # The database was already replaced and finalized, so
                # the saved completed surface must stand (resume skips
                # it); the run still fails nonzero and stops the
                # remaining surfaces for this invocation.
                surface_failure = True
                abort_remaining = True
        except KeyboardInterrupt as exc:
            execute_payload[surface_name] = _classify_surface_failure(exc, surface_name)
            surface_failure = True
            abort_remaining = True
        except Exception as exc:
            execute_payload[surface_name] = _classify_surface_failure(exc, surface_name)
            surface_failure = True
            abort_remaining = True
    return surface_failure
