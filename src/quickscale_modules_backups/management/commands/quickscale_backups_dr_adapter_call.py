"""Thin bridge to call DR adapter functions from within Docker context.

This is the *only* management command the CLI uses for DR operations —
it replaces the previous protocol of one management command per DR
operation.  The CLI passes the adapter function name and its keyword
arguments as JSON via stdin; this command dispatches to the
adapter and writes the JSON result to stdout.

Management commands for admin/manual use (``quickscale_backups_create``,
``quickscale_backups_report``, etc.) remain as thin Django-facing surfaces and
are *not* affected by this bridge.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from quickscale_core.runtime import (
    ADAPTER_FUNCTIONS,
    SAFE_DR_ERROR_MARKER,
    mark_maintenance_job,
    safe_backup_failure_message,
    safe_restore_failure_message,
)

from quickscale_modules_backups._restore_gate import (
    restore_execution_allowed,
    restore_gate_refusal,
)

_RESTORE_ADAPTER_FUNCTIONS = frozenset({"execute_database_restore", "restore_backup"})
"""Adapter functions that must carry the backups module's restore gate."""


def _error_frame(message: str) -> str:
    """Return one bounded JSON frame the CLI transport can parse or reject."""
    return SAFE_DR_ERROR_MARKER + json.dumps({"message": message}, ensure_ascii=False)  # type: ignore[no-any-return]


def _capture_error_frame(message: str, report: dict[str, Any]) -> str:
    """Return one capture failure frame carrying the adapter-owned report."""
    return SAFE_DR_ERROR_MARKER + json.dumps(  # type: ignore[no-any-return]
        {"message": message, "report": report},
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )


class Command(BaseCommand):
    """Call one DR adapter function and emit the JSON result on stdout."""

    help = "Call a DR adapter function (CLI bridge, not for admin use)"

    # The CLI's DR bridge is the supported retry route for an interrupted
    # restore, so it must run while the replay-pending check is red.  Ordinary
    # deployment commands (migrate, check) still run the check, and the
    # restore adapter's own gate and guards remain in force.
    requires_system_checks: list[str] = []

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "function_name",
            help="Registered adapter function name.",
        )
        parser.add_argument(
            "--args-json",
            required=False,
            default=None,
            help=(
                "JSON object of keyword arguments (deprecated — prefer stdin). "
                "When omitted, JSON is read from stdin."
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            dest="dry_run",
            help=(
                "Report the adapter call and its arguments without invoking the adapter."
            ),
        )

    def _read_kwargs(self, args_json: str | None) -> dict:
        """Read keyword arguments from ``--args-json`` or stdin."""
        if args_json is not None:
            try:
                kwargs = json.loads(args_json)
            except json.JSONDecodeError as exc:
                raise CommandError(f"--args-json must be valid JSON: {exc}") from exc
            if not isinstance(kwargs, dict):
                raise CommandError("--args-json must be a JSON object.")
            return kwargs

        # Read from stdin (transport)
        raw = sys.stdin.read()
        if not raw.strip():
            raise CommandError(
                "No JSON input provided. Pipe JSON via stdin or use --args-json."
            )
        try:
            kwargs = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CommandError(f"stdin input must be valid JSON: {exc}") from exc
        if not isinstance(kwargs, dict):
            raise CommandError("stdin input must be a JSON object.")
        return kwargs

    def handle(self, *args, **options) -> None:  # type: ignore[no-untyped-def]
        # The CLI bridge is an explicitly scoped operator job, so it still runs
        # when it is invoked inside a deployment's serving container.
        mark_maintenance_job("dr-adapter-bridge")
        function_name = options["function_name"]
        func = ADAPTER_FUNCTIONS.get(function_name)
        if func is None:
            raise CommandError(
                f"Unknown DR adapter function '{function_name}'. "
                f"Available: {', '.join(sorted(ADAPTER_FUNCTIONS))}"
            )

        kwargs = self._read_kwargs(options.get("args_json"))

        if function_name in _RESTORE_ADAPTER_FUNCTIONS:
            # The module's operator gate is authoritative: a caller-supplied
            # JSON value must never open a closed gate.
            kwargs["allow_restore"] = restore_execution_allowed()

        if options["dry_run"]:
            preview = {"dry_run": True, "function": function_name, "kwargs": kwargs}
            self.stdout.write(
                json.dumps(preview, indent=2, sort_keys=True, default=str)
            )
            return

        if (
            function_name in _RESTORE_ADAPTER_FUNCTIONS
            and not bool(kwargs.get("dry_run"))
            and not settings.DEBUG
            and not kwargs["allow_restore"]
        ):
            raise CommandError(
                _error_frame(
                    restore_gate_refusal(
                        allow_production=bool(kwargs.get("allow_production"))
                    )
                )
            )

        try:
            result = func(**kwargs)
        except Exception as exc:
            classifier = (
                safe_restore_failure_message
                if function_name in _RESTORE_ADAPTER_FUNCTIONS
                else safe_backup_failure_message
            )
            message = f"DR adapter '{function_name}' failed: {classifier(exc)}"
            raise CommandError(_error_frame(message)) from None

        if (
            function_name == "capture_snapshot"
            and isinstance(result, dict)
            and str(result.get("capture_outcome", "")).strip() == "failed"
        ):
            failure = str(result.get("capture_failure") or "").strip() or (
                "Snapshot capture failed; raw diagnostics are withheld."
            )
            raise CommandError(
                _capture_error_frame(
                    f"DR adapter '{function_name}' failed: {failure}",
                    result,
                )
            )

        self.stdout.write(json.dumps(result, indent=2, sort_keys=True, default=str))
