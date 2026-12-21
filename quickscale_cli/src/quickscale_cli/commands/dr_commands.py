"""Disaster-recovery and environment-migration command surface.

F5.3: All DR operations now call the explicit typed adapter
(``quickscale_core.dr_engine.adapter``) through the thin
``quickscale_backups_dr_adapter_call`` management command bridge, replacing the previous
docker-exec/management-command/env-var/stdout-JSON protocol.

The implementation lives in private sibling modules grouped by concern
(``_dr_context``, ``_dr_adapter``, ``_dr_env_sync``, ``_dr_report``); this module owns the public command surface, re-exports public names for
unchanged import paths, and resolves collaborators through the sibling modules
that define them (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

from typing import Any

import click as click

from quickscale_cli.cli_help import QuickScaleGroup
from quickscale_core.contracts.module_options import (
    get_env_var_portability as get_env_var_portability,
)
from quickscale_core.utils.theme_validation import (
    ThemeValidationError as ThemeValidationError,
    validate_theme_preflight as validate_theme_preflight,
)
from quickscale_core.utils.project_identity import (
    ProjectIdentity as ProjectIdentity,
    resolve_project_identity as resolve_project_identity,
)
from quickscale_cli.utils.project_manager import (
    get_backend_container_name as get_backend_container_name,
)
from quickscale_cli.utils.railway_utils import (
    get_railway_variables as get_railway_variables,
    set_railway_variables_batch as set_railway_variables_batch,
)
from quickscale_cli.commands._dr_context import (
    DisasterRecoveryContext as DisasterRecoveryContext,
    DrRouteSpec as DrRouteSpec,
)
import quickscale_cli.commands.dr_output as _dr_output
from quickscale_core.dr_engine._capture_outcome import _sanitize_capture_report
import quickscale_core.dr_engine._primitives as _primitives
from quickscale_core.dr_engine._safe_failures import (
    safe_backup_failure_message,
)
import quickscale_cli.commands._dr_context as _dr_context
import quickscale_cli.commands._dr_adapter as _dr_adapter
import quickscale_cli.commands._dr_env_sync as _dr_env_sync
import quickscale_cli.commands._dr_report as _dr_report

# Sidecar filename constant used by env-sync planning (maps to
# _ENV_VAR_MANIFEST_FILENAME in primitives.py).
_ENV_MANIFEST_FILENAME = _primitives._ENV_VAR_MANIFEST_FILENAME


@click.group(cls=QuickScaleGroup)
def dr() -> None:
    """Disaster-recovery and environment-migration workflows."""


@dr.command()
@click.option(
    "--route",
    type=_dr_context._ROUTE_CHOICE,
    required=True,
    help="DR route label for the source and target environments.",
)
@click.option(
    "--source-service",
    help="Railway service to capture from (required for Railway-source routes).",
)
@click.option(
    "--source-railway-environment",
    help="Railway environment to capture from; defaults to the linked Railway environment.",
)
@click.option(
    "--resume",
    "resume_snapshot_id",
    help="Stored snapshot ID to resume instead of capturing a new one.",
)
@click.option("--json", "as_json", is_flag=True, help="Print the JSON payload.")
def capture(
    route: str,
    source_service: str | None,
    source_railway_environment: str | None,
    resume_snapshot_id: str | None,
    as_json: bool,
) -> None:
    """Capture a stored snapshot for one DR route source."""
    context = _dr_context._build_context(
        route,
        source_service=source_service,
        target_service=None,
        source_railway_environment=source_railway_environment,
        target_railway_environment=None,
        include_target=False,
    )
    snapshot_report = _dr_adapter._capture_snapshot_report(
        context,
        resume_snapshot_id=str(resume_snapshot_id or "").strip() or None,
    )
    outcome = str(snapshot_report.get("capture_outcome") or "").strip()
    if not outcome:
        raise click.ClickException(
            "Snapshot capture report is missing its capture_outcome."
        )
    snapshot_report = _sanitize_capture_report(snapshot_report)
    if as_json:
        _dr_report._echo_json(
            {"route": context.route.label, "snapshot": snapshot_report}
        )
    else:
        _dr_output._echo_capture_summary(context, snapshot_report)
    if (
        outcome != _primitives._CAPTURE_OUTCOME_FULL
        or str(snapshot_report.get("capture_failure") or "").strip()
    ):
        raise click.exceptions.Exit(1)


@dr.command()
@click.option(
    "--route",
    type=_dr_context._ROUTE_CHOICE,
    required=True,
    help="DR route label for the source and target environments.",
)
@click.option("--snapshot-id", required=True, help="Stored snapshot ID to plan.")
@click.option(
    "--source-service",
    help="Railway source service (required for Railway-source routes).",
)
@click.option(
    "--target-service",
    help="Railway target service (required for Railway-target routes).",
)
@click.option(
    "--source-railway-environment",
    help="Railway source environment; defaults to the linked Railway environment.",
)
@click.option(
    "--target-railway-environment",
    help="Railway target environment; defaults to the linked Railway environment.",
)
@click.option("--json", "as_json", is_flag=True, help="Print the JSON payload.")
def plan(
    route: str,
    snapshot_id: str,
    source_service: str | None,
    target_service: str | None,
    source_railway_environment: str | None,
    target_railway_environment: str | None,
    as_json: bool,
) -> None:
    """Build and persist a dry-run DR plan for one stored snapshot."""
    context = _dr_context._build_context(
        route,
        source_service=source_service,
        target_service=target_service,
        source_railway_environment=source_railway_environment,
        target_railway_environment=target_railway_environment,
        include_target=True,
    )
    snapshot_report = _dr_adapter._fetch_snapshot_report(
        context,
        snapshot_id=snapshot_id,
        sidecar_payloads=(
            _ENV_MANIFEST_FILENAME,
            _primitives._PROMOTION_VERIFICATION_FILENAME,
            _primitives._RELEASE_METADATA_FILENAME,
        ),
    )
    database_plan = _dr_adapter._build_database_plan(context, snapshot_report)
    media_plan = _dr_adapter._run_media_sync(
        context, snapshot_id=snapshot_id, dry_run=True
    )
    env_sync_plan = _dr_env_sync._build_env_sync_plan(context, snapshot_report)
    plan_payload = _dr_report._build_plan_payload(
        context,
        snapshot_report,
        database_plan=database_plan,
        media_plan=media_plan,
        env_sync_plan=env_sync_plan,
    )
    _dr_adapter._record_verification(
        context,
        snapshot_id=snapshot_id,
        phase="plan",
        status=plan_payload["status"],
        payload=plan_payload,
    )
    if as_json:
        _dr_report._echo_json(plan_payload)
        return
    _dr_output._echo_plan_summary(plan_payload)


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


def _execute_one_surface(
    context: Any,
    surface_name: str,
    *,
    snapshot_id: str,
    snapshot_report: dict[str, Any],
    env_sync_plan: dict[str, Any],
    source_lost_confirmation: str | None,
) -> dict[str, Any]:
    """Run one selected DR surface and return its result payload."""
    if surface_name == "env_vars":
        return _dr_env_sync._execute_portable_env_sync(context, env_sync_plan)
    if surface_name == "database":
        return _dr_adapter._execute_database_restore(
            context,
            snapshot_report,
            source_lost_confirmation=source_lost_confirmation,
        )
    return _dr_adapter._run_media_sync(
        context,
        snapshot_id=snapshot_id,
        dry_run=False,
    )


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
            surface_payload = _execute_one_surface(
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
        except _dr_adapter._PostReplacementAdapterFailure as exc:
            # The core reported this failure after the replacement
            # completed: proved do-not-rerun evidence with the authored
            # message preserved, never a retryable failure.
            execute_payload[surface_name] = {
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
            surface_failure = True
            abort_remaining = True
        except _dr_adapter._UnconfirmedAdapterOutcome as exc:
            # The restore was dispatched but its outcome was never
            # received: the replacement may already have happened.
            # Record uncertain do-not-rerun evidence, never a retryable
            # failure a bare resume would dispatch again.
            execute_payload[surface_name] = {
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
            surface_failure = True
            abort_remaining = True
        except click.ClickException as exc:
            # The bridge already classified its child output; the redaction is
            # a defence-in-depth pass for a CLI-authored message.
            if surface_name == "database" and (
                _dr_adapter._database_failure_uncertain_outcome(str(exc))
            ):
                # pg_restore reported failure without proving commit or
                # rollback: the replacement state is uncertain, so the
                # surface is do-not-rerun manual evidence.
                execute_payload[surface_name] = {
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
                execute_payload[surface_name] = {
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
                execute_payload[surface_name] = {
                    "status": "failed",
                    "error": _primitives._redact_database_connection_urls(str(exc)),
                    "error_type": exc.__class__.__name__,
                }
            surface_failure = True
            abort_remaining = True
        except KeyboardInterrupt:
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
            execute_payload[surface_name] = interrupted_payload
            surface_failure = True
            abort_remaining = True
        except Exception as exc:
            # An arbitrary exception is untrusted: withhold it whole instead
            # of echoing a URL-shaped fragment of its text.
            execute_payload[surface_name] = {
                "status": "failed",
                "error": safe_backup_failure_message(exc),
                "error_type": exc.__class__.__name__,
            }
            surface_failure = True
            abort_remaining = True
    return surface_failure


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


@dr.command()
@click.option(
    "--route",
    type=_dr_context._ROUTE_CHOICE,
    required=True,
    help="DR route label for the source and target environments.",
)
@click.option("--snapshot-id", required=True, help="Stored snapshot ID to execute.")
@click.option(
    "--source-service",
    help="Railway source service (required for Railway-source routes).",
)
@click.option(
    "--target-service",
    help="Railway target service (required for Railway-target routes).",
)
@click.option(
    "--source-railway-environment",
    help="Railway source environment; defaults to the linked Railway environment.",
)
@click.option(
    "--target-railway-environment",
    help="Railway target environment; defaults to the linked Railway environment.",
)
@click.option("--database", is_flag=True, help="Restore the database surface.")
@click.option("--media", is_flag=True, help="Synchronize the media surface.")
@click.option(
    "--env-vars", is_flag=True, help="Synchronize portable environment variables."
)
@click.option(
    "--rollback-pin-hours",
    type=int,
    help="Hours the rollback pin stays active for production routes.",
)
@click.option("--rollback-pin-reason", help="Reason recorded with the rollback pin.")
@click.option(
    "--resume",
    is_flag=True,
    help="Resume the latest execute record and skip completed surfaces.",
)
@click.option(
    "--source-lost",
    "source_lost_confirmation",
    metavar="SOURCE_DATABASE",
    help=(
        "Acknowledge the recorded source database is permanently lost by typing "
        "its exact recorded name. Requires --database; skips the source read and "
        "warns that later source purges cannot be re-applied. Never implied by "
        "another flag."
    ),
)
@click.option("--json", "as_json", is_flag=True, help="Print the JSON payload.")
def execute(
    route: str,
    snapshot_id: str,
    source_service: str | None,
    target_service: str | None,
    source_railway_environment: str | None,
    target_railway_environment: str | None,
    database: bool,
    media: bool,
    env_vars: bool,
    rollback_pin_hours: int | None,
    rollback_pin_reason: str | None,
    resume: bool,
    source_lost_confirmation: str | None,
    as_json: bool,
) -> None:
    """Execute selected DR surfaces for one stored snapshot."""
    _require_execute_surface_selection(
        database=database, media=media, env_vars=env_vars, resume=resume
    )

    context = _dr_context._build_context(
        route,
        source_service=source_service,
        target_service=target_service,
        source_railway_environment=source_railway_environment,
        target_railway_environment=target_railway_environment,
        include_target=True,
    )
    _require_production_rollback_pin(
        context,
        hours=rollback_pin_hours,
        reason=rollback_pin_reason,
        resume=resume,
    )

    snapshot_report = _dr_adapter._fetch_snapshot_report(
        context,
        snapshot_id=snapshot_id,
        sidecar_payloads=(
            _ENV_MANIFEST_FILENAME,
            _primitives._PROMOTION_VERIFICATION_FILENAME,
            _primitives._RELEASE_METADATA_FILENAME,
        ),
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
    if resume and latest_execute_record is not None:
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

    if resume and latest_execute_record is not None and "database" in selected_surfaces:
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

    rollback_pin_payload = snapshot_report.get("rollback_pin")
    existing_rollback_pin = (
        rollback_pin_payload if isinstance(rollback_pin_payload, dict) else None
    )
    _require_resume_rollback_pin(
        context,
        existing_rollback_pin,
        hours=rollback_pin_hours,
        reason=rollback_pin_reason,
        resume=resume,
    )

    env_sync_plan = _dr_env_sync._build_env_sync_plan(context, snapshot_report)

    rollback_pin: dict[str, Any] | None = existing_rollback_pin
    if rollback_pin_hours is not None and str(rollback_pin_reason or "").strip():
        rollback_report = _dr_adapter._set_rollback_pin(
            context,
            snapshot_id=snapshot_id,
            hours=rollback_pin_hours,
            reason=str(rollback_pin_reason),
        )
        rollback_pin = rollback_report.get("rollback_pin")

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

    seeded_database_payload = execute_payload.get("database")

    surface_failure = _execute_selected_surfaces(
        context,
        snapshot_id=snapshot_id,
        snapshot_report=snapshot_report,
        selected_surfaces=selected_surfaces,
        latest_execute_record=latest_execute_record,
        env_sync_plan=env_sync_plan,
        resume=resume,
        execute_payload=execute_payload,
        source_lost_confirmation=source_lost_confirmation,
    )
    _mark_partial_execute_payload(execute_payload)
    database_evidence_carried = (
        resume or carry_database_evidence
    ) and "database" not in selected_surfaces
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
        database_evidence_carried = True
        _mark_partial_execute_payload(execute_payload)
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
    if (
        database_evidence_carried or unresolved_database_stop
    ) and latest_execute_record is not None:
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
    # The media surface reports its effective destination verbatim; the
    # receipt stores only the normalized nonsecret proof, in both the
    # surface payload and the top-level destination field.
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
        if _core_text.startswith(_proved_prefixes) and (
            "has not produced a database dump yet" in _core_text
            or "does not have an authoritative dump" in _core_text
            or "does not have an authoritative database dump" in _core_text
        ):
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
        elif str(database_surface.get("status") or "").strip() == "completed" and (
            isinstance(database_surface.get("warnings"), list)
            and any(
                isinstance(warning, dict)
                and warning.get("code") == "restore_post_replacement_failed"
                for warning in database_surface["warnings"]
            )
        ):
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
    media_historical = _dr_output._media_guidance_is_historical(
        resume=resume,
        selected_surfaces=selected_surfaces,
        media_payload=execute_payload.get("media"),
    )
    if as_json:
        _dr_report._echo_json(execute_payload)
        # Guidance rides stderr so stdout stays the one parseable report.
        _dr_output._echo_partial_media_json_guidance(
            execute_payload.get("media"), historical=media_historical
        )
    else:
        _dr_output._echo_execute_summary(
            execute_payload, media_historical=media_historical
        )
        if record_error:
            if record_unconfirmed:
                click.echo(
                    f"Verification record outcome is unconfirmed: {record_error}"
                )
            else:
                click.echo(f"Verification record was not stored: {record_error}")
        manual_reconciliation = execute_payload.get("manual_reconciliation")
        if isinstance(manual_reconciliation, str) and manual_reconciliation:
            click.echo(manual_reconciliation)
    if (
        surface_failure
        or record_error
        or stale_database_stop
        or unresolved_database_stop
    ):
        raise click.exceptions.Exit(1)


@dr.command()
@click.option(
    "--route",
    type=_dr_context._ROUTE_CHOICE,
    required=True,
    help="DR route label for the source and target environments.",
)
@click.option("--snapshot-id", required=True, help="Stored snapshot ID to report on.")
@click.option(
    "--source-service",
    help="Railway source service (required for Railway-source routes).",
)
@click.option(
    "--source-railway-environment",
    help="Railway source environment; defaults to the linked Railway environment.",
)
@click.option("--json", "as_json", is_flag=True, help="Print the JSON payload.")
def report(
    route: str,
    snapshot_id: str,
    source_service: str | None,
    source_railway_environment: str | None,
    as_json: bool,
) -> None:
    """Show the stored plan/execute report state for one route and snapshot."""
    context = _dr_context._build_context(
        route,
        source_service=source_service,
        target_service=None,
        source_railway_environment=source_railway_environment,
        target_railway_environment=None,
        include_target=False,
    )
    snapshot_report = _dr_adapter._fetch_snapshot_report(
        context,
        snapshot_id=snapshot_id,
        sidecar_payloads=(_primitives._PROMOTION_VERIFICATION_FILENAME,),
    )
    route_report = _dr_report._build_route_report(
        snapshot_report, route=context.route.label
    )
    if as_json:
        _dr_report._echo_json(route_report)
        return
    _dr_output._echo_report_summary(route_report)
