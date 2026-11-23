"""Shared Docker/Compose identity helpers for development commands.

These helpers are re-exported by :mod:`quickscale_cli.commands.development_commands`
so existing command and test patch targets keep working.
"""

from __future__ import annotations

import sys
from pathlib import Path

import click

from quickscale_core.utils.theme_validation import (
    ThemeValidationError,
    validate_theme_preflight,
)
from quickscale_cli.utils.docker_utils import (
    BackendImageIdentityError,
    ComposeIdentity,
    DockerComposePluginRequiredError,
    build_backend_compose_environment,
    get_compose_project_name,
    get_docker_compose_command,
    port_published_by_compose_project,
    verifier_compose_project_name,
)


def _validated_verifier_compose_project() -> str | None:
    """Return the exact verifier-owned Compose identity, if present."""
    return verifier_compose_project_name()


def _show_port_conflict_error(port: int | str) -> None:
    """Display user-friendly error message for port conflicts."""
    click.secho(f"❌ Error: Port {port} is already in use", fg="red", err=True)
    click.echo(
        f"\n💡 To resolve this issue, try one of the following:\n"
        f"   1. If you just ran 'quickscale down': Wait 5-10 seconds for docker-proxy to release the port\n"
        f"   2. Stop and cleanup: quickscale down && sleep 5 && quickscale up\n"
        f"   3. Check for other containers: docker ps -a | grep {port}\n"
        f"   4. Find and kill the process using the port:\n"
        f"      • Check what's using it: sudo netstat -tulpn | grep :{port}\n"
        f"      • If it's docker-proxy: wait a few seconds and try again\n"
        f"      • If it's another process: sudo lsof -ti:{port} | xargs kill -9\n"
        f"   5. Change the port in .env file: PORT=8001",
        err=True,
    )


def _show_compose_v2_required_error() -> None:
    """Display a user-friendly error when Docker Compose v2 is unavailable."""
    click.secho(
        "❌ Error: Docker Compose v2 plugin is required",
        fg="red",
        err=True,
    )
    click.echo(
        "💡 Tip: Install or update Docker so the 'docker compose' command is "
        "available. QuickScale keeps the generated 'docker-compose.yml' file "
        "name, but the CLI uses the Docker Compose v2 plugin.",
        err=True,
    )


def _require_docker_compose_command() -> list[str]:
    """Return the Docker Compose v2 command or exit with remediation text."""
    try:
        return get_docker_compose_command()
    except DockerComposePluginRequiredError:
        _show_compose_v2_required_error()
        sys.exit(1)


def _validate_theme_preflight_for_up() -> None:
    """Run the read-only theme preflight and display its up remediation."""
    try:
        validate_theme_preflight(Path.cwd())
    except ThemeValidationError as exc:
        exc_text = str(exc)
        click.secho(
            "\n❌ Theme validation failed:",
            fg="red",
            err=True,
            bold=True,
        )
        for line in exc_text.splitlines():
            click.echo(f"  • {line}", err=True)
        click.echo(
            "\n💡 Update project.theme to 'showcase_react' in all present "
            "configuration files before running 'quickscale up'.",
            err=True,
        )
        sys.exit(1)


def _backend_compose_environment(project_path: Path | None = None) -> dict[str, str]:
    """Build the isolated Compose environment for a generated project."""
    root = project_path or Path.cwd()
    try:
        return build_backend_compose_environment(root)
    except BackendImageIdentityError as error:
        click.secho("❌ Error: Backend image identity is invalid", fg="red", err=True)
        click.echo(str(error), err=True)
        sys.exit(1)
    except ValueError as error:
        click.secho("❌ Error: Docker resource prefix is invalid", fg="red", err=True)
        click.echo(str(error), err=True)
        sys.exit(1)


def _port_owned_by_running_project(port: int, identity: ComposeIdentity | None) -> bool:
    """Return whether this project's running Compose stack publishes *port*.

    The caller resolves the Compose identity once for the command.  A project
    already running that identity and publishing the requested host port is
    reconcilable rather than a conflict.  Probe failures report ``False`` and
    keep the explicit port-conflict refusal.
    """
    project_name: str | None
    if identity is not None:
        project_name = identity.project_name
    else:
        project_name = _validated_verifier_compose_project()
        if project_name is None:
            project_name = get_compose_project_name()
    return port_published_by_compose_project(port, project_name)
