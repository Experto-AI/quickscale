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
            elif surface_name == "database" and _dr_report._surface_result_check_failed(
                surface_payload
            ):
                # The database was already replaced and finalized, so
                # the saved completed surface must stand (resume skips
                # it); the run still fails nonzero and stops the
                # remaining surfaces for this invocation.
                surface_failure = True
                abort_remaining = True
        except click.ClickException as exc:
            # The bridge already classified its child output; the redaction is
            # a defence-in-depth pass for a CLI-authored message.
            execute_payload[surface_name] = {
                "status": "failed",
                "error": _primitives._redact_database_connection_urls(str(exc)),
                "error_type": exc.__class__.__name__,
            }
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
        and _dr_report._surface_result_check_failed(database_payload)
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
    latest_execute_record = (
        _dr_report._latest_route_phase_record(
            snapshot_report,
            route=context.route.label,
            phase="execute",
        )
        if resume
        else None
    )
    if resume and latest_execute_record is None:
        raise click.ClickException(
            "Cannot resume execute because no prior execute record is stored for this route and snapshot."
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
    execute_payload.update(
        _dr_report._latest_execute_surface_payloads(latest_execute_record)
    )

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
    except (click.ClickException, OSError) as exc:
        if not surface_failure:
            raise
        # The primary surface refusal is already recorded in the payload
        # (for example a present-but-unlinked snapshot another restore
        # rewound, whose verification append refuses for the same
        # reason).  Echo the payload below so that refusal and its
        # manual next step stay visible instead of being masked by the
        # record failure.  Only the classified unlinked-snapshot
        # refusal proves nothing was stored; any other failure (a
        # publication error after the local write, or a transport
        # launch error whose request may never have arrived) leaves
        # storage unconfirmed and is signalled as such.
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
    if surface_failure:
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
