"""Disaster-recovery and environment-migration command surface.

F5.3: All DR operations now call the explicit typed adapter
(``quickscale_core.dr_engine.adapter``) through the thin
``quickscale_backups_dr_adapter_call`` management command bridge, replacing the previous
docker-exec/management-command/env-var/stdout-JSON protocol.

The implementation lives in private sibling modules grouped by concern
(``_dr_context``, ``_dr_adapter``, ``_dr_env_sync``, ``_dr_report``,
``_dr_execute``, ``_dr_receipt``); this module owns the public command surface,
re-exports public names for unchanged import paths, and resolves collaborators
through the sibling modules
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
import quickscale_cli.commands._dr_context as _dr_context
import quickscale_cli.commands._dr_adapter as _dr_adapter
import quickscale_cli.commands._dr_env_sync as _dr_env_sync
import quickscale_cli.commands._dr_report as _dr_report
import quickscale_cli.commands._dr_execute as _dr_execute
import quickscale_cli.commands._dr_receipt as _dr_receipt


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
        sidecar_payloads=_dr_adapter._SNAPSHOT_SIDECAR_PAYLOADS,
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
    return _dr_execute._execute_selected_surfaces(
        context,
        snapshot_id=snapshot_id,
        snapshot_report=snapshot_report,
        selected_surfaces=selected_surfaces,
        latest_execute_record=latest_execute_record,
        env_sync_plan=env_sync_plan,
        resume=resume,
        execute_payload=execute_payload,
        source_lost_confirmation=source_lost_confirmation,
        run_one_surface=_execute_one_surface,
    )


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
    _dr_execute._require_execute_surface_selection(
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
    _dr_execute._require_production_rollback_pin(
        context,
        hours=rollback_pin_hours,
        reason=rollback_pin_reason,
        resume=resume,
    )

    snapshot_report, latest_execute_record = _dr_execute._fetch_latest_execute_record(
        context, snapshot_id=snapshot_id, resume=resume
    )
    _dr_execute._require_resume_identity_and_media_proof(
        context,
        snapshot_id=snapshot_id,
        resume=resume,
        latest_execute_record=latest_execute_record,
    )
    selected_surfaces, carry_database_evidence, latest_identity_ok = (
        _dr_execute._resolve_execute_selection(
            context,
            snapshot_id=snapshot_id,
            database=database,
            media=media,
            env_vars=env_vars,
            resume=resume,
            latest_execute_record=latest_execute_record,
            source_lost_confirmation=source_lost_confirmation,
        )
    )
    _dr_execute._require_not_stale_database_receipt(
        snapshot_report=snapshot_report,
        selected_surfaces=selected_surfaces,
        latest_execute_record=latest_execute_record,
        resume=resume,
    )
    existing_rollback_pin = _dr_execute._existing_rollback_pin(
        context,
        snapshot_report=snapshot_report,
        hours=rollback_pin_hours,
        reason=rollback_pin_reason,
        resume=resume,
    )
    env_sync_plan = _dr_env_sync._build_env_sync_plan(context, snapshot_report)
    rollback_pin = _dr_execute._apply_requested_rollback_pin(
        context,
        snapshot_id=snapshot_id,
        existing_rollback_pin=existing_rollback_pin,
        hours=rollback_pin_hours,
        reason=rollback_pin_reason,
    )
    execute_payload, carried_database_payload = _dr_execute._build_execute_payload(
        context,
        snapshot_id=snapshot_id,
        rollback_pin=rollback_pin,
        resume=resume,
        latest_execute_record=latest_execute_record,
        carry_database_evidence=carry_database_evidence,
        latest_identity_ok=latest_identity_ok,
    )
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
    _dr_receipt._mark_partial_execute_payload(execute_payload)
    database_evidence_carried = (resume or carry_database_evidence) and (
        "database" not in selected_surfaces
    )
    if _dr_receipt._restore_carried_database_after_abort(
        execute_payload,
        carried_database_payload=carried_database_payload,
        latest_execute_record=latest_execute_record,
        snapshot_report=snapshot_report,
    ):
        database_evidence_carried = True
    stale_database_stop = _dr_receipt._apply_stale_database_stop(
        execute_payload,
        database_evidence_carried=database_evidence_carried,
        latest_execute_record=latest_execute_record,
        snapshot_report=snapshot_report,
    )
    unresolved_database_stop = _dr_receipt._apply_unresolved_database_stop(
        execute_payload,
        seeded_database_payload=seeded_database_payload,
        carried_database_payload=carried_database_payload,
        stale_database_stop=stale_database_stop,
        resume=resume,
        database=database,
        media=media,
        env_vars=env_vars,
    )
    _dr_receipt._stamp_carried_database_evidence(
        execute_payload,
        database_evidence_carried=database_evidence_carried,
        unresolved_database_stop=unresolved_database_stop,
        latest_execute_record=latest_execute_record,
    )
    _dr_receipt._finalize_media_destination(execute_payload)
    record_error, record_unconfirmed = _dr_receipt._record_execute_verification(
        context, snapshot_id=snapshot_id, execute_payload=execute_payload
    )
    _dr_receipt._apply_record_failure_database_stop(
        execute_payload,
        record_error=record_error,
        stale_database_stop=stale_database_stop,
        unresolved_database_stop=unresolved_database_stop,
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
