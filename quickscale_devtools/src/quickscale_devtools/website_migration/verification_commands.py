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
)
from .project_environment import merge_project_verification_environment
from .services import (
    RecipientServicesRun,
    _recipient_database_url,
)


def _build_verification_subprocess_context(
    report: WebsiteMigrationReport,
    spec: VerificationCommandSpec,
    services_run: RecipientServicesRun | None,
    *,
    lock_fd: int | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Build the working directory and subprocess kwargs for one command.

    The fail-closed ``makemigrations`` spec (``stdin_devnull``) runs with stdin
    forced to ``DEVNULL`` — explicitly without Django's ``--no-input``, whose
    non-interactive questioner auto-answers manual decisions — and inherits
    the promotion lock descriptor in ``pass_fds`` so a parent-only kill cannot
    release the recipient while its writer child still writes.
    """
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
    if spec.stdin_devnull:
        subprocess_kwargs["stdin"] = subprocess.DEVNULL
        if lock_fd is not None:
            subprocess_kwargs["pass_fds"] = (lock_fd,)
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
    *,
    lock_fd: int | None = None,
) -> None:
    """Run one verification command and record its success or failure."""
    working_dir, subprocess_kwargs = _build_verification_subprocess_context(
        report, spec, services_run, lock_fd=lock_fd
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
            "Do not blindly re-run the migration: resume through the route "
            "this report proves, or increase "
            "VERIFICATION_COMMAND_TIMEOUT_SECONDS if the command is "
            "legitimately slow."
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
        if spec.stdin_devnull:
            output_tail = " ".join(
                ((result.stderr or "") + (result.stdout or "")).split()
            )[-500:]
            raise ValueError(
                f"makemigrations failed with stdin closed (exit {result.returncode}): "
                f"{spec.display_command} in {working_dir}. A delta needing a manual "
                "decision (rename or non-null field without default) fails closed "
                "before migrate; carry it by hand and record it in the ticket. "
                f"Captured output tail: {output_tail or '(none)'}"
            )
        if spec.pre_port_surface:
            # The failure belongs to a donor application surface the migration
            # prompt assigns to the manual port; the report records it and the
            # handoff prompt names it instead of blocking the run. Timeouts and
            # launch failures above still block.
            return
        raise ValueError(
            f"Verification command failed with exit code {result.returncode}: {spec.display_command}"
        )
