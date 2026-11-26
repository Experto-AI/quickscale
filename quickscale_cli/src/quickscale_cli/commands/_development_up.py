"""Post-start and container execution helpers for development commands.

Implementation detail of :mod:`quickscale_cli.commands.development_commands`.
The helpers live beside the command surface but in their own module, so the
command module stays below the source-size gate.
"""

from __future__ import annotations

from collections.abc import Mapping
import subprocess
from pathlib import Path

import click

from quickscale_core.runtime.privilege import PRIVILEGED_COMMANDS
from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_cli.utils._compose_identity import ComposeIdentity
from quickscale_cli.utils.docker_utils import is_interactive
from quickscale_cli.utils.project_manager import (
    ProjectContainerNotFoundError,
    get_backend_container_name,
)


def _run_migrations_after_up(identity: ComposeIdentity | None = None) -> None:
    """Run Django migrations in backend container after services start"""
    click.echo("⏳ Applying database migrations...")
    container_name = get_backend_container_name(identity=identity)
    _run_docker_exec_command(
        container_name,
        ["python", "manage.py", "migrate"],
        capture=True,
        privileged_command="migrate",
    )
    click.secho("✅ Database migrations applied", fg="green")


_SUPERUSER_SENTINEL = "QS_SUPERUSER="


class SuperuserStatusUnverified(RuntimeError):
    """The superuser status probe could not prove whether one exists."""


def _superuser_exists_in_backend(container_name: str) -> bool | None:
    """Check whether a Django superuser already exists.

    The probe prints an explicit ``QS_SUPERUSER=1`` or ``=0`` sentinel
    to stdout so that the reader can determine the result without relying on
    exit codes or stream emptiness (Django 5.2+ emits an auto-import banner to
    stdout on every ``manage.py shell`` invocation).

    Returns:
        True when at least one superuser exists
        False when no superuser exists
        None when status cannot be verified reliably
    """
    check_cmd = [
        "docker",
        "exec",
        container_name,
        "python",
        "manage.py",
        "shell",
        "-c",
        (
            "from django.contrib.auth import get_user_model; "
            "import sys; "
            "exists = get_user_model().objects.filter(is_superuser=True).exists(); "
            "print(f'QS_SUPERUSER={int(exists)}'); "
            "sys.exit(0)"
        ),
    ]
    result = subprocess.run(check_cmd, capture_output=True, text=True)  # noqa: S603 - fixed argv list, shell disabled
    if result.returncode != 0:
        return None

    for line in reversed((result.stdout or "").splitlines()):
        stripped = line.strip()
        if stripped.startswith(_SUPERUSER_SENTINEL):
            value = stripped[len(_SUPERUSER_SENTINEL) :]
            if value == "1":
                return True
            if value == "0":
                return False
            return None
    return None


def _report_changed_dependencies(*, apply_owned: bool) -> None:
    """Warn that the selected build may be stale.

    An apply-owned startup is inside the pending-operation boundary, so it
    offers no standalone rebuild command; the apply reports a startup failure
    with the settlement procedure instead.
    """
    click.secho(
        "⚠️  Warning: Dependencies may have changed since last Docker build",
        fg="yellow",
        bold=True,
    )
    if apply_owned:
        click.echo(
            "   This apply owns the startup; if it fails, settle the pending "
            "operation before any manual rebuild."
        )
        return
    click.echo(
        "   This can happen after embedding modules or updating dependencies.\n"
        "   If you encounter import errors, rebuild the image:\n"
    )
    click.secho("   quickscale down && quickscale up --build\n", fg="cyan")


def _handle_superuser_after_up(
    config: QuickScaleConfig | None,
    identity: ComposeIdentity | None = None,
    *,
    project_path: Path | None = None,
    environment: Mapping[str, str] | None = None,
    apply_owned: bool = False,
) -> None:
    """Create superuser if configured and one does not already exist.

    The apply parent passes its verified project path and Compose environment
    so an out-of-project invocation still addresses the container that the
    migration child used.  *apply_owned* raises
    :class:`SuperuserStatusUnverified` instead of advising a manual command
    when the status probe has no proven outcome, so apply can preserve its
    pending-operation record and stop before a second Docker exec.
    """
    if config is None or config.docker is None:
        return

    if not getattr(config.docker, "create_superuser", False):
        return

    try:
        container_name = get_backend_container_name(
            identity=identity,
            project_path=project_path,
            environment=environment,
        )
    except ProjectContainerNotFoundError as error:
        if apply_owned:
            raise SuperuserStatusUnverified(str(error)) from error
        click.secho(f"⚠️  {error}", fg="yellow")
        click.echo("   Run: quickscale manage createsuperuser")
        return
    superuser_exists = _superuser_exists_in_backend(container_name)
    interactive_session = is_interactive()

    if superuser_exists is True:
        click.echo("ℹ️  Superuser already exists. Skipping createsuperuser step.")
        return

    if superuser_exists is None:
        if apply_owned:
            raise SuperuserStatusUnverified(
                "the Docker status probe did not report an outcome"
            )
        click.secho("⚠️  Could not verify superuser status.", fg="yellow")
        if not interactive_session:
            click.echo("   Run: quickscale manage createsuperuser")
            return
        click.echo("   Proceeding with interactive superuser creation.")
    elif not interactive_session:
        click.secho(
            "⚠️  Superuser creation is enabled but requires interactive input.",
            fg="yellow",
        )
        click.echo("   Run: quickscale manage createsuperuser")
        return

    click.echo("👤 Creating Django superuser...")
    _run_docker_exec_command(
        container_name,
        ["python", "manage.py", "createsuperuser"],
        capture=False,
    )


def _run_docker_exec_command(
    container_name: str,
    cmd_args: list[str],
    capture: bool = False,
    privileged_command: str | None = None,
) -> None:
    """Run a command in a docker container with appropriate TTY handling.

    Args:
        container_name: Name of the target container.
        cmd_args: Command and arguments to execute inside the container.
        capture: When True, capture and echo output instead of streaming.
        privileged_command: A sanctioned privileged Django command from the
            runtime-owned ``PRIVILEGED_COMMANDS`` set.  Only then is
            ``QS_RUNTIME_DB_URL`` cleared, so the command runs under the
            superuser ``DATABASE_URL`` with the matching
            ``QS_PRIVILEGED_COMMAND`` exemption.  Every other command
            keeps the restricted runtime role: the orgs BYPASSRLS boot guard
            rejects a superuser connection for anything outside that set.
    """
    docker_cmd = ["docker", "exec"]
    if privileged_command is not None:
        if privileged_command not in PRIVILEGED_COMMANDS:
            raise ValueError(f"Not a privileged Django command: {privileged_command!r}")
        docker_cmd.extend(
            [
                "-e",
                "QS_RUNTIME_DB_URL=",
                "-e",
                f"QS_PRIVILEGED_COMMAND={privileged_command}",
            ]
        )
    if is_interactive():
        docker_cmd.append("-it")
    docker_cmd.extend([container_name] + cmd_args)

    if is_interactive() or not capture:
        subprocess.run(docker_cmd, check=True)  # noqa: S603 - fixed argv list, shell disabled
    else:
        result = subprocess.run(docker_cmd, capture_output=True, text=True, check=True)  # noqa: S603 - fixed argv list, shell disabled
        if result.stdout:
            click.echo(result.stdout, nl=False)
        if result.stderr:
            click.echo(result.stderr, nl=False, err=True)
