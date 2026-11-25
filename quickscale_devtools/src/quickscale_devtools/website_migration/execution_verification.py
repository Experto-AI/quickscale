"""Verification-command execution for website migration."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from quickscale_core.utils.poetry_env import build_isolated_poetry_env

from .constants import VERIFICATION_COMMAND_TIMEOUT_SECONDS
from .model import (
    CheckStatus,
    VerificationCommandResult,
    VerificationCommandSpec,
    WebsiteMigrationReport,
    _append_completed_step,
    _append_skipped_step,
)
from .preflight import _verification_command_specs_for
from .project_apps import _execute_carry_project_app_migrations
from .services import (
    RecipientServicesRun,
    _new_recipient_services_run,
    _recipient_database_url,
    _spec_needs_recipient_services,
    _start_recipient_services,
    _stop_recipient_services,
)
from .project_environment import merge_project_verification_environment


def _build_verification_subprocess_context(
    report: WebsiteMigrationReport,
    spec: VerificationCommandSpec,
    services_run: RecipientServicesRun | None,
) -> tuple[Path, dict[str, Any]]:
    """Build the working directory and subprocess kwargs for one command."""
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")

    working_dir = (
        report.recipient.path
        if spec.cwd_suffix == "."
        else report.recipient.path / spec.cwd_suffix
    )
    subprocess_kwargs: dict[str, Any] = {
        "cwd": working_dir,
        "capture_output": True,
        "text": True,
        "check": False,
        "timeout": VERIFICATION_COMMAND_TIMEOUT_SECONDS,
    }
    if spec.requires_recipient_database:
        # The migration runs against the run-owned Compose database service as
        # the sanctioned privileged command, so DDL runs through the superuser
        # DATABASE_URL while the runtime-role URL is blanked.
        if services_run is None:
            raise ValueError(
                "The recipient database-backed command has no verification run."
            )
        environment = merge_project_verification_environment(
            build_isolated_poetry_env(), report.recipient.path
        )
        environment["DATABASE_URL"] = _recipient_database_url(services_run)
        environment["QS_RUNTIME_DB_URL"] = ""
        environment["QS_PRIVILEGED_COMMAND"] = "migrate"
        subprocess_kwargs["env"] = environment
    elif (
        len(spec.argv) >= 2
        and spec.argv[0] == "poetry"
        and spec.argv[1] in {"lock", "install", "run"}
    ):
        environment = merge_project_verification_environment(
            build_isolated_poetry_env(), report.recipient.path
        )
        if spec.argv == ("poetry", "run", "pytest"):
            # The generated project's `make test-backend` grants this allowance
            # for the suite's privileged test connection; the tool's host-run
            # suite matches that entrypoint.
            environment["QS_ALLOW_BYPASSRLS"] = "1"
        subprocess_kwargs["env"] = environment
    return working_dir, subprocess_kwargs


def _append_verification_result(
    report: WebsiteMigrationReport,
    spec: VerificationCommandSpec,
    working_dir: Path,
    *,
    status: CheckStatus,
    return_code: int | None,
    stdout: str,
    stderr: str,
) -> None:
    """Append one captured verification result to the report."""
    report.verification_results.append(
        VerificationCommandResult(
            command=spec.display_command,
            cwd=str(working_dir),
            status=status,
            return_code=return_code,
            stdout=stdout,
            stderr=stderr,
            pre_port_surface=spec.pre_port_surface,
        )
    )


def _run_verification_command(
    report: WebsiteMigrationReport,
    spec: VerificationCommandSpec,
    services_run: RecipientServicesRun | None,
) -> None:
    """Run one verification command and record its success or failure."""
    working_dir, subprocess_kwargs = _build_verification_subprocess_context(
        report, spec, services_run
    )
    try:
        result = subprocess.run(list(spec.argv), **subprocess_kwargs)  # noqa: S603 - fixed argv list, shell disabled
    except subprocess.TimeoutExpired as exc:
        _append_verification_result(
            report,
            spec,
            working_dir,
            status="failed",
            return_code=None,
            stdout="",
            stderr=(
                f"Verification command timed out after "
                f"{VERIFICATION_COMMAND_TIMEOUT_SECONDS}s: {spec.display_command}"
            ),
        )
        raise ValueError(
            f"Verification command timed out after "
            f"{VERIFICATION_COMMAND_TIMEOUT_SECONDS}s: {spec.display_command} "
            f"in {working_dir}. "
            "Re-run the migration or increase VERIFICATION_COMMAND_TIMEOUT_SECONDS "
            "if the command is legitimately slow."
        ) from exc
    except OSError as exc:
        _append_verification_result(
            report,
            spec,
            working_dir,
            status="failed",
            return_code=None,
            stdout="",
            stderr=str(exc),
        )
        raise ValueError(
            f"Verification command failed to start: {spec.display_command}: {exc}"
        ) from exc

    verification_status: CheckStatus = "passed" if result.returncode == 0 else "failed"
    _append_verification_result(
        report,
        spec,
        working_dir,
        status=verification_status,
        return_code=result.returncode,
        stdout=result.stdout or "",
        stderr=result.stderr or "",
    )
    if result.returncode != 0:
        if spec.pre_port_surface:
            # The failure belongs to a donor application surface the migration
            # prompt assigns to the manual port; the report records it and the
            # handoff prompt names it instead of blocking the run. Timeouts and
            # launch failures above still block.
            return
        raise ValueError(
            f"Verification command failed with exit code {result.returncode}: {spec.display_command}"
        )


def _verification_command_specs(
    report: WebsiteMigrationReport,
) -> tuple[VerificationCommandSpec, ...]:
    """Return the app-aware verification stack for the report's donor.

    Planning renders its command list from the same builder, so the plan and
    the executed stack agree on the app migration regeneration command.
    """
    return _verification_command_specs_for(report.donor)


def _execute_verification_stack(report: WebsiteMigrationReport) -> None:
    """Execute the shared verification stack and capture subprocess output.

    The recipient's Compose database service is started lazily under a unique
    run-owned Compose project before the first database-backed command and
    stopped after the stack even when a command fails. After a successful
    teardown, the run removes the volumes whose labels prove that project
    created them plus image-declared volumes the run-owned database container
    mounted outside the model, and leaves no container behind; a failed or
    timed-out teardown keeps the marker and reports the resources it could not
    clean. When the mount evidence cannot be read, the run-owned project, the
    database container and the run marker are preserved for inspection, and
    the report carries the recovery action. A command marked ``pre_port_surface``
    records its non-zero
    exit as a remaining manual action and the stack continues with the next
    command; a non-zero exit from any other command still blocks.
    """
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")

    services_run: RecipientServicesRun | None = None
    services_started = False
    try:
        for spec in _verification_command_specs(report):
            if not services_started and _spec_needs_recipient_services(spec):
                # Flag before starting so a partially started stack is still
                # cleaned up by the finally block.
                services_run = _new_recipient_services_run(report)
                services_started = True
                _append_completed_step(
                    report,
                    step="start-recipient-services",
                    detail=_start_recipient_services(report, services_run),
                )
            _run_verification_command(report, spec, services_run)
            if "makemigrations" in spec.argv:
                # The regenerated initial migration exists now; append the carried
                # donor operations before the stack's migrate command runs.
                _execute_carry_project_app_migrations(report)
    finally:
        if services_started and services_run is not None:
            teardown = _stop_recipient_services(services_run)
            report.recipient_services_teardown = teardown
            if teardown.completed:
                detail = (
                    "No run-owned Compose resources were started; nothing to clean up."
                    if not services_run.resources_may_exist
                    else "Stopped the run-owned recipient Compose project and removed "
                    "its owned networks and volumes."
                )
                _append_completed_step(
                    report,
                    step="stop-recipient-services",
                    detail=detail,
                )
            else:
                _append_skipped_step(
                    report,
                    step="stop-recipient-services",
                    detail=(
                        "Recipient Docker Compose cleanup did not complete: "
                        f"{teardown.detail}"
                    ),
                )

    failed_pre_port = [
        result
        for result in report.verification_results
        if result.status == "failed" and result.pre_port_surface
    ]
    detail = f"Executed {len(report.verification_results)} verification commands."
    if failed_pre_port:
        detail += (
            " Recorded pre-port surface failures as remaining manual actions: "
            + ", ".join(result.command for result in failed_pre_port)
            + "."
        )
    else:
        detail += " Every command passed."
    _append_completed_step(report, step="run-verification-stack", detail=detail)
