"""Presentation helpers for disaster-recovery command output."""

from __future__ import annotations

import click

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from quickscale_cli.commands.dr_commands import DisasterRecoveryContext


def _echo_capture_summary(
    context: DisasterRecoveryContext,
    snapshot_report: dict[str, Any],
) -> None:
    click.echo(f"Route: {context.route.label}")
    click.echo(f"Snapshot id: {snapshot_report['snapshot_id']}")
    click.echo(f"Source environment: {snapshot_report['source_environment']}")
    if context.source_service:
        click.echo(f"Source service: {context.source_service}")
    click.echo(f"Snapshot status: {snapshot_report['status']}")
    click.echo(f"Capture outcome: {snapshot_report['capture_outcome']}")
    authoritative_dump = snapshot_report.get("authoritative_dump") or {}
    click.echo(f"Database artifact: {authoritative_dump.get('filename', 'unknown')}")
    click.echo(f"Local path: {authoritative_dump.get('local_path', '')}")
    failure_summary = str(snapshot_report.get("capture_failure") or "").strip()
    if not failure_summary and snapshot_report.get("capture_outcome") != "full":
        failure_summary = (
            "Full snapshot capture failed; raw diagnostics are withheld. Run the "
            "documented read-only checks for the diagnosis."
        )
    if failure_summary:
        click.echo(f"Snapshot warning: {failure_summary}")


def _echo_surface_warnings(surface_payload: Any) -> None:
    """Print every warning carried by one DR surface result."""
    if not isinstance(surface_payload, dict):
        return
    warnings = surface_payload.get("warnings", [])
    if not isinstance(warnings, list):
        return
    for warning in warnings:
        if isinstance(warning, dict) and warning.get("message"):
            click.echo(
                f"Warning [{warning.get('code', 'warning')}]: {warning['message']}"
            )


def _echo_plan_summary(plan_payload: dict[str, Any]) -> None:
    click.echo(f"Route: {plan_payload['route']}")
    click.echo(f"Snapshot id: {plan_payload['snapshot_id']}")
    click.echo(f"Plan status: {plan_payload['status']}")
    click.echo(f"Database: {plan_payload['database']['status']}")
    click.echo(f"Media: {plan_payload['media']['status']}")
    click.echo(f"Env vars: {plan_payload['env_vars']['status']}")
    _echo_surface_warnings(plan_payload.get("database"))
    _echo_surface_warnings(plan_payload.get("media"))
    _echo_surface_warnings(plan_payload.get("env_vars"))
    env_vars_payload = plan_payload.get("env_vars")
    if (
        isinstance(env_vars_payload, dict)
        and str(env_vars_payload.get("status") or "").strip() == "unavailable"
    ):
        reason = str(env_vars_payload.get("reason") or "").strip()
        if reason:
            click.echo(f"Env vars unavailable: {reason}")
    manual_actions = plan_payload.get("manual_actions", [])
    if manual_actions:
        click.echo("Manual actions:")
        for name in manual_actions:
            click.echo(f"  - {name}")


def _echo_execute_summary(
    execute_payload: dict[str, Any], *, media_historical: bool = False
) -> None:
    click.echo(f"Route: {execute_payload['route']}")
    click.echo(f"Snapshot id: {execute_payload['snapshot_id']}")
    click.echo(f"Execution status: {execute_payload['status']}")
    if execute_payload.get("rollback_pin"):
        rollback_pin = execute_payload["rollback_pin"]
        click.echo(
            f"Rollback pin expires at: {rollback_pin.get('expires_at') or 'none'}"
        )
    for surface_name in ("env_vars", "database", "media"):
        surface_payload = execute_payload.get(surface_name)
        if not isinstance(surface_payload, dict):
            continue
        click.echo(
            f"{surface_name.replace('_', ' ').title()}: {surface_payload['status']}"
        )
        _echo_surface_warnings(surface_payload)
        error_message = surface_payload.get("error")
        if isinstance(error_message, str) and error_message.strip():
            click.echo(f"  Error: {error_message.strip()}")
        _echo_media_followup(surface_name, surface_payload, historical=media_historical)
        if surface_name == "env_vars":
            unresolved_entries = list(
                surface_payload.get("manual_requirements") or []
            ) + list(surface_payload.get("portable_conflicts") or [])
            unresolved = {
                str(item["name"])
                for item in unresolved_entries
                if isinstance(item, dict) and item.get("name")
            } | {
                str(name)
                for name in (surface_payload.get("failed") or [])
                if isinstance(name, str) and name
            }
            if unresolved:
                click.echo(f"Unresolved env vars: {', '.join(sorted(unresolved))}")


def _partial_media_guidance(
    media_payload: dict[str, Any], *, historical: bool = False
) -> str:
    """Name where the already copied files of a partial sync can be inspected."""
    missing_paths = media_payload.get("missing_paths")
    missing = (
        ", ".join(str(path) for path in missing_paths)
        if isinstance(missing_paths, list) and missing_paths
        else "unknown paths"
    )
    destination = media_payload.get("target_destination")
    where = "at the target destination in the report"
    if isinstance(destination, dict):
        backend = str(destination.get("backend") or "").strip().lower()
        if backend in {"local", "filesystem", "file"}:
            media_root = str(destination.get("media_root") or "").strip()
            if media_root:
                where = f"under {media_root}"
        elif backend in {"s3", "r2"}:
            bucket = str(destination.get("bucket_name") or "").strip()
            # The location is the exact object-key prefix core reports,
            # trailing whitespace included; quote it verbatim so the
            # instruction names the prefix the copies actually used.
            location = str(destination.get("location") or "")
            if bucket:
                where = f"in bucket {bucket}"
                if location:
                    where += f" under the '{location}' object-key prefix"
    copied_count = media_payload.get("copied_count")
    planned_count = media_payload.get("planned_count")
    counts = (
        f"copied {copied_count} of {planned_count} file(s); "
        if isinstance(copied_count, int) and isinstance(planned_count, int)
        else ""
    )
    snapshot_id = str(media_payload.get("snapshot_id") or "<snapshot_id>")
    if historical:
        lead = (
            "Media was partial in an earlier receipt and was not retried in this run: "
        )
        action = f"To inspect the files that earlier copy already placed {where}, read"
    else:
        lead = "Media was partial: "
        action = f"Inspect the already copied files {where} before retrying: read"
    return (
        f"{lead}{counts}missing: {missing}. "
        f"{action} the planned inventory from media-sync-manifest.json with "
        f"`python manage.py quickscale_backups_report {snapshot_id} "
        "--sidecar-payload media-sync-manifest.json --json` inside the backend "
        f"and compare it with missing_paths at {where} in the transfer's "
        "normalized form (trimming surrounding whitespace, converting "
        "backslashes to forward slashes, removing leading slashes, and "
        "collapsing repeated slashes): inventory entries with no match "
        "in missing_paths are the files already copied."
    )


def _media_guidance_is_historical(
    *, resume: bool, selected_surfaces: Any, media_payload: Any
) -> bool:
    """Whether a partial media result was carried forward, not run now."""
    return bool(
        resume
        and "media" not in (selected_surfaces or ())
        and isinstance(media_payload, dict)
        and str(media_payload.get("status") or "").strip() == "partial"
    )


def _echo_partial_media_guidance(
    media_payload: dict[str, Any], *, historical: bool = False
) -> None:
    click.echo(f"  {_partial_media_guidance(media_payload, historical=historical)}")


def _echo_partial_media_json_guidance(
    media_payload: Any, *, historical: bool = False
) -> None:
    """Echo partial-media guidance on stderr for a JSON execute report."""
    if not isinstance(media_payload, dict):
        return
    if str(media_payload.get("status") or "").strip() != "partial":
        return
    click.echo(_partial_media_guidance(media_payload, historical=historical), err=True)


def _echo_media_followup(
    surface_name: str, surface_payload: dict[str, Any], *, historical: bool = False
) -> None:
    """Print partial-media inspection guidance for the media surface only."""
    if surface_name != "media":
        return
    if str(surface_payload.get("status") or "").strip() != "partial":
        return
    _echo_partial_media_guidance(surface_payload, historical=historical)


def _echo_report_summary(route_report: dict[str, Any]) -> None:
    click.echo(f"Route: {route_report['route']}")
    click.echo(f"Snapshot id: {route_report['snapshot_id']}")
    click.echo(f"Snapshot status: {route_report['snapshot_status']}")
    latest_records = route_report.get("latest_records", {})
    if not latest_records:
        click.echo("No plan or execute records are stored for this route yet.")
        return
    for phase in ("plan", "execute"):
        record = latest_records.get(phase)
        if not isinstance(record, dict):
            continue
        click.echo(f"{phase.title()} status: {record.get('status', 'unknown')}")
