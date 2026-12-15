"""Create a backup artifact for the active project database."""

import json
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from quickscale_core.runtime import (
    ADAPTER_FUNCTIONS,
    BackupError,
    _CAPTURE_OUTCOME_DUMP_ONLY,
    _CAPTURE_OUTCOME_FULL,
    _sanitize_capture_report,
    mark_maintenance_job,
    require_scheduled_module_enabled,
)


_WITHHELD_CAPTURE_FAILURE_SUMMARY = (
    "Full snapshot capture failed; raw diagnostics are withheld. Run the "
    "documented read-only checks for the diagnosis."
)


def _resolve_backup_trigger(options: dict[str, Any]) -> str:
    """Resolve the trigger provenance from the explicit option."""
    return str(options.get("trigger") or "manual")


def _capture_action_label(outcome: str, *, resumed: bool) -> str:
    """Return the operator-facing action label for one capture outcome."""
    if outcome == _CAPTURE_OUTCOME_FULL:
        return "Resumed backup" if resumed else "Created backup"
    if outcome == _CAPTURE_OUTCOME_DUMP_ONLY:
        return "Resumed dump-only backup" if resumed else "Created dump-only backup"
    return "Failed backup"


def _capture_failure_detail(report: dict[str, Any], outcome: str) -> str:
    """Return the safe failure summary for a non-full capture outcome."""
    failure_summary = str(report.get("capture_failure") or "").strip()
    if failure_summary:
        return failure_summary
    if outcome == _CAPTURE_OUTCOME_FULL:
        return ""
    return _WITHHELD_CAPTURE_FAILURE_SUMMARY


def _capture_failure_message(report: dict[str, Any], outcome: str) -> str:
    """Return the command-error message after a failed capture result."""
    auth_dump = report.get("authoritative_dump") or {}
    if outcome == _CAPTURE_OUTCOME_FULL:
        message = (
            "Snapshot capture completed but post-capture persistence failed for "
            f"snapshot '{report['snapshot_id']}' (status: '{report.get('status', '')}')."
        )
    elif outcome == _CAPTURE_OUTCOME_DUMP_ONLY:
        message = (
            f"Full snapshot capture failed for snapshot '{report['snapshot_id']}'; "
            f"dump-only backup preserved '{auth_dump.get('filename', '')}' "
            f"(artifact id {auth_dump.get('artifact_id', '')}, "
            f"local path '{auth_dump.get('local_path', '')}')."
        )
    else:
        message = (
            f"Snapshot capture failed for snapshot '{report['snapshot_id']}' "
            f"(outcome: {outcome})."
        )
        if auth_dump.get("filename"):
            message += (
                f" Dump path: '{auth_dump.get('filename', '')}' at "
                f"'{auth_dump.get('local_path', '')}'."
            )
    failure_detail = _capture_failure_detail(report, outcome)
    if failure_detail:
        message += f" {failure_detail}"
    return message


def _write_capture_report(
    command: BaseCommand,
    report: dict[str, Any],
    resume_snapshot_id: str | None,
    as_json: bool,
) -> None:
    """Write the capture result as JSON or operator-facing lines."""
    if as_json:
        command.stdout.write(json.dumps(report, indent=2, sort_keys=True))
        return

    auth_dump = report.get("authoritative_dump") or {}
    outcome = str(report["capture_outcome"])
    action_label = _capture_action_label(outcome, resumed=bool(resume_snapshot_id))
    style = (
        command.style.SUCCESS
        if outcome == _CAPTURE_OUTCOME_FULL
        else command.style.WARNING
    )
    command.stdout.write(style(f"{action_label} {auth_dump.get('filename', '')}"))
    artifact_id = auth_dump.get("artifact_id")
    if artifact_id not in (None, ""):
        command.stdout.write(f"Artifact id: {artifact_id}")
    command.stdout.write(f"Snapshot id: {report['snapshot_id']}")
    command.stdout.write(f"Snapshot status: {report['status']}")
    command.stdout.write(f"Capture outcome: {outcome}")
    command.stdout.write(f"Snapshot root: {report['local_root_path']}")
    command.stdout.write(f"Local path: {auth_dump.get('local_path', '')}")
    if auth_dump.get("remote_key"):
        command.stdout.write(f"Remote key: {auth_dump['remote_key']}")
    failure_detail = _capture_failure_detail(report, outcome)
    if failure_detail:
        command.stdout.write(
            command.style.WARNING(f"Snapshot warning: {failure_detail}")
        )


class Command(BaseCommand):
    """Management command for on-demand backup creation."""

    help = "Create a private database backup artifact"

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument(
            "--trigger",
            choices=["manual", "scheduled", "admin"],
            default="manual",
            help=(
                "Invocation provenance (default: manual). A scheduled run is "
                "refused while the module is off; manual and admin runs stay."
            ),
        )
        parser.add_argument(
            "--resume",
            dest="resume_snapshot_id",
            help="Resume an existing snapshot capture by snapshot id.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            help="Emit structured snapshot capture output for automation.",
        )

    def handle(self, *args, **options) -> None:  # type: ignore[no-untyped-def]
        # This management command is the explicitly scoped operator job: it may
        # run inside a deployment whose web process declares itself serving.
        mark_maintenance_job("backups-create")
        trigger = _resolve_backup_trigger(options)
        require_scheduled_module_enabled(trigger, module_name="backups")
        resume_snapshot_id = (
            str(options.get("resume_snapshot_id") or "").strip() or None
        )
        kwargs: dict[str, str | None] = {"trigger": trigger}
        if resume_snapshot_id:
            kwargs["resume_snapshot_id"] = resume_snapshot_id

        try:
            report = ADAPTER_FUNCTIONS["capture_snapshot"](**kwargs)
        except BackupError as exc:
            raise CommandError(str(exc)) from exc

        outcome = str(report.get("capture_outcome") or "").strip()
        if not outcome:
            raise CommandError(
                "Snapshot capture report is missing its capture_outcome."
            )
        report = _sanitize_capture_report(report)
        _write_capture_report(
            self,
            report,
            resume_snapshot_id,
            bool(options["as_json"]),
        )
        if (
            outcome != _CAPTURE_OUTCOME_FULL
            or str(report.get("capture_failure") or "").strip()
        ):
            raise CommandError(_capture_failure_message(report, outcome))
