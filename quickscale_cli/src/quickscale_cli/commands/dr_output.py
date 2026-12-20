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


def _echo_execute_summary(execute_payload: dict[str, Any]) -> None:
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
