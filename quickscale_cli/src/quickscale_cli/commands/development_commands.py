"""Development lifecycle commands for QuickScale projects."""

import os
import subprocess
import sys
from pathlib import Path

import click

from quickscale_cli.cli_help import (
    PassThroughCommand,
    QuickScaleCommand,
    TAIL_LINES,
    list_django_commands,
    validate_compose_service,
)
from quickscale_core.runtime.privilege import PRIVILEGED_COMMANDS
from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_cli.utils.docker_utils import (
    COMPOSE_IDENTITY_REFUSAL,
    ComposeIdentity,
    ComposeIdentityUnavailableError,
    compose_project_present,
    effective_backend_port,
    find_stale_project_volumes,
    is_docker_running,
    is_interactive,
    is_port_available,
    remove_volumes,
    resolve_compose_identity,
    wait_for_port_release,
)
from quickscale_cli.utils.development_state import (
    _dependencies_changed_since_last_build,
    _get_build_state_file,  # noqa: F401 - preserve the historical private seam
    _update_last_build_timestamp,
)
from quickscale_cli.utils.project_manager import (
    get_backend_container_name,
    get_project_config,
    is_in_quickscale_project,
    ProjectConfigLoadError,
    ProjectContainerNotFoundError,
)
from quickscale_cli.commands._development_identity import (
    _backend_compose_environment as _backend_compose_environment,
    _port_owned_by_running_project as _port_owned_by_running_project,
    _require_docker_compose_command as _require_docker_compose_command,
    _show_compose_v2_required_error as _show_compose_v2_required_error,
    _show_port_conflict_error as _show_port_conflict_error,
    _validate_theme_preflight_for_up as _validate_theme_preflight_for_up,
    _validated_verifier_compose_project as _validated_verifier_compose_project,
)
from quickscale_cli.commands._development_up_errors import (
    _command_contains as _command_contains,
    _handle_up_error as _handle_up_error,
    _handle_up_process_error as _handle_up_process_error,
    _is_inconsistent_migration_history as _is_inconsistent_migration_history,
    _show_inconsistent_migration_history_help as _show_inconsistent_migration_history_help,
)


def _validate_project_and_docker() -> bool:
    """Validate that we're in a QuickScale project and Docker is running.

    Returns:
        True if validation passes, exits with code 1 otherwise.
    """
    if not is_in_quickscale_project():
        click.secho(
            "❌ Error: Not in a QuickScale project directory", fg="red", err=True
        )
        if (Path.cwd() / "quickscale.yml").exists():
            click.echo(
                "💡 Tip: Found quickscale.yml but project files are not generated yet. "
                "Run 'quickscale apply' first.",
                err=True,
            )
        else:
            click.echo(
                "💡 Tip: Navigate to a generated project directory "
                "(contains docker-compose.yml)",
                err=True,
            )
        sys.exit(1)

    if not is_docker_running():
        click.secho("❌ Error: Docker is not running", fg="red", err=True)
        click.echo("💡 Tip: Start Docker Desktop or the Docker daemon", err=True)
        sys.exit(1)

    return True


def _run_docker_compose_up(
    compose_cmd: list,
    build: bool,
    no_cache: bool,
    *,
    environment: dict[str, str] | None = None,
) -> None:
    """Execute docker compose up with appropriate flags."""
    project_name = _validated_verifier_compose_project()
    compose_prefix = compose_cmd + (
        ["--project-name", project_name] if project_name else []
    )
    if build or no_cache:
        cmd = compose_prefix + ["--progress", "plain", "up", "-d"]
    else:
        cmd = compose_prefix + ["up", "-d"]

    if build or no_cache:
        cmd.append("--build")

    click.echo("🚀 Starting Docker services...")

    show_output = build or no_cache
    if show_output:
        click.echo("📦 Building Docker images...")
        click.echo("")
    if no_cache:
        _execute_compose_up(
            [*compose_prefix, "--progress", "plain", "build", "--no-cache"],
            show_output=True,
            environment=environment,
        )
    _execute_compose_up(cmd, show_output=show_output, environment=environment)

    click.secho("✅ Services started successfully!", fg="green", bold=True)
    click.echo("💡 Tip: Use 'quickscale logs' to view service logs")


def _execute_compose_up(
    cmd: list[str],
    *,
    show_output: bool,
    environment: dict[str, str] | None,
) -> None:
    """Run one prepared Compose command with the requested output policy."""
    child_environment = dict(environment or os.environ)
    if show_output:
        subprocess.run(cmd, check=True, text=True, env=child_environment)  # noqa: S603 - fixed argv list, shell disabled
        return
    subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        cmd,
        check=True,
        capture_output=True,
        text=True,
        env=child_environment,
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


def _handle_superuser_after_up(
    config: QuickScaleConfig | None,
    identity: ComposeIdentity | None = None,
) -> None:
    """Create superuser if configured and one does not already exist"""
    if config is None or config.docker is None:
        return

    if not getattr(config.docker, "create_superuser", False):
        return

    try:
        container_name = get_backend_container_name(identity=identity)
    except ProjectContainerNotFoundError as error:
        click.secho(f"⚠️  {error}", fg="yellow")
        click.echo("   Run: quickscale manage createsuperuser")
        return
    superuser_exists = _superuser_exists_in_backend(container_name)
    interactive_session = is_interactive()

    if superuser_exists is True:
        click.echo("ℹ️  Superuser already exists. Skipping createsuperuser step.")
        return

    if superuser_exists is None:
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


def _load_up_config(build: bool) -> tuple[QuickScaleConfig | None, bool]:
    """Load the strict project config and resolve the requested build mode."""
    try:
        config = get_project_config(strict=True)
    except ProjectConfigLoadError as error:
        click.secho("❌ Error: quickscale.yml is invalid", fg="red", err=True)
        click.echo(str(error), err=True)
        click.echo(
            "💡 Tip: Fix quickscale.yml before running 'quickscale up'.",
            err=True,
        )
        sys.exit(1)

    should_build = build
    if not build and config and config.docker:
        should_build = config.docker.build
    return config, should_build


def _warn_about_changed_dependencies(should_build: bool) -> None:
    """Warn when dependencies changed and the selected mode will not rebuild."""
    if not should_build and _dependencies_changed_since_last_build():
        click.secho(
            "⚠️  Warning: Dependencies may have changed since last Docker build",
            fg="yellow",
            bold=True,
        )
        click.echo(
            "   This can happen after embedding modules or updating dependencies.\n"
            "   If you encounter import errors, rebuild the image:\n"
        )
        click.secho("   quickscale down && quickscale up --build\n", fg="cyan")


def _run_up_services(
    config: QuickScaleConfig | None,
    should_build: bool,
    no_cache: bool,
    compose_environment: dict[str, str],
    identity: ComposeIdentity | None = None,
) -> None:
    """Start services and run the post-start Django commands."""
    try:
        compose_cmd = _require_docker_compose_command()
        if identity is not None:
            current = resolve_compose_identity(
                Path.cwd(),
                environment=compose_environment,
            )
            if current is None or current.config_digest != identity.config_digest:
                click.secho(
                    "❌ Error: Compose inputs changed before startup.",
                    fg="red",
                    err=True,
                )
                sys.exit(1)
        _run_docker_compose_up(
            compose_cmd,
            should_build,
            no_cache,
            environment=compose_environment,
        )

        # Update build timestamp if build was performed
        if should_build:
            _update_last_build_timestamp()

        _run_migrations_after_up(identity)
        _handle_superuser_after_up(config, identity)

    except ProjectContainerNotFoundError as error:
        click.secho(f"❌ Error: {error}", fg="red", err=True)
        click.echo("💡 Start services with 'quickscale up' first.", err=True)
        sys.exit(1)
    except subprocess.CalledProcessError as error:
        _handle_up_process_error(error, identity=identity)
        sys.exit(1)
    except KeyboardInterrupt:
        click.echo("\n⚠️  Interrupted by user")
        sys.exit(130)


@click.command(cls=QuickScaleCommand)
@click.option("--build", is_flag=True, help="Rebuild containers before starting")
@click.option("--no-cache", is_flag=True, help="Build without using cache")
def up(build: bool, no_cache: bool) -> None:
    """Start Docker services for development."""
    # Run the read-only theme preflight before any Docker/compose/port probe.
    # It validates desired and applied state only; the recovery ledger carries
    # no applied state and is not a theme source.
    _validate_theme_preflight_for_up()

    _validate_project_and_docker()

    config, should_build = _load_up_config(build)
    # Compute the stable identity after strict configuration validation and
    # before the port probe or any Compose invocation.
    compose_environment = _backend_compose_environment()
    _warn_about_changed_dependencies(should_build)

    # Resolve the effective Compose identity once and carry it through the
    # port preflight, startup environment and post-start actions.  Pinning the
    # project name and port in the child environment binds the invocation even
    # if `.env` changes before Compose starts.
    try:
        if compose_project_present(Path.cwd(), environment=compose_environment):
            identity = resolve_compose_identity(
                Path.cwd(),
                environment=compose_environment,
            )
            if identity is None:
                _require_docker_compose_command()
                raise ComposeIdentityUnavailableError(COMPOSE_IDENTITY_REFUSAL)
        else:
            identity = None
    except ComposeIdentityUnavailableError as error:
        click.secho(f"❌ Error: {error}", fg="red", err=True)
        sys.exit(1)

    port = effective_backend_port(identity, environment=compose_environment)
    startup_environment = dict(compose_environment)
    if identity is not None:
        startup_environment.setdefault("COMPOSE_PROJECT_NAME", identity.project_name)

    # Check whether the required port is already published BEFORE calling
    # docker compose.  This project's own running backend is not a conflict:
    # Compose reconciles it by restarting or recreating the container.  Any
    # other owner keeps the explicit refusal.
    if not is_port_available(port):
        if _port_owned_by_running_project(port, identity):
            click.echo(
                f"ℹ️  Port {port} is held by this project's running backend; "
                "letting Docker Compose reconcile it."
            )
        else:
            _show_port_conflict_error(port)
            sys.exit(1)

    _run_up_services(config, should_build, no_cache, startup_environment, identity)


@click.command(cls=QuickScaleCommand)
@click.option("--volumes", is_flag=True, help="Remove volumes as well")
def down(volumes: bool) -> None:
    """Stop Docker services."""
    _validate_project_and_docker()

    try:
        compose_cmd = _require_docker_compose_command()
        environment = _backend_compose_environment()
        identity = resolve_compose_identity(
            Path.cwd(),
            environment=environment,
        )
        fingerprint = identity.config_digest if identity is not None else None
        volume_pairs: list[tuple[str, str]] = []
        volume_project: str | None = None
        if volumes:
            if identity is None:
                click.secho(
                    "❌ Error: Could not resolve this project's effective Compose "
                    "configuration; refusing to remove volumes.",
                    fg="red",
                    err=True,
                )
                sys.exit(1)
            inspected = find_stale_project_volumes(Path.cwd(), identity=identity)
            if inspected is None:
                click.secho(
                    "❌ Error: Could not inspect this project's Docker volumes; "
                    "refusing to remove volumes.",
                    fg="red",
                    err=True,
                )
                click.echo(
                    "💡 Make sure Docker is running, then re-run "
                    "'quickscale down --volumes'.",
                    err=True,
                )
                sys.exit(1)
            volume_pairs = inspected
            volume_project = identity.project_name

        port = effective_backend_port(identity)
        cmd = list(compose_cmd)
        compose_project = (
            identity.project_name
            if identity is not None
            else _validated_verifier_compose_project()
        )
        if compose_project:
            cmd.extend(["--project-name", compose_project])
        cmd.extend(["down", "--remove-orphans"])

        if volumes:
            current = resolve_compose_identity(
                Path.cwd(),
                environment=environment,
            )
            if (
                current is None
                or fingerprint is None
                or current.config_digest != fingerprint
            ):
                click.secho(
                    "❌ Error: Compose inputs changed before volume teardown.",
                    fg="red",
                    err=True,
                )
                click.echo(
                    "💡 Re-run 'quickscale down --volumes' so the inspected "
                    "model is the one removed.",
                    err=True,
                )
                sys.exit(1)

        click.echo("🛑 Stopping Docker services...")
        subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            cmd,
            check=True,
            env=environment,
        )  # noqa: S603 - fixed argv list, shell disabled

        if volume_project is not None:
            removed, failed = remove_volumes(volume_project, volume_pairs)
            for volume in removed:
                click.secho(f"🗑️  Removed volume: {volume}", fg="green")
            if failed:
                click.secho(
                    "❌ Error: Could not remove: " + ", ".join(failed),
                    fg="red",
                    err=True,
                )
                click.echo(
                    "💡 A volume still in use, or one no longer labelled for "
                    "this Compose project, cannot be removed.",
                    err=True,
                )
                sys.exit(1)

        # Wait for the same port the resolved stack published.  The identity
        # is carried from before teardown so a concurrent `.env` edit cannot
        # switch the wait to another stack.
        click.echo(f"⏳ Waiting for port {port} to be released...")
        if not wait_for_port_release(port, timeout=5.0):
            click.echo(
                f"⚠️  Warning: Port {port} still in use after 5 seconds. "
                f"Wait a moment before running 'quickscale up'.",
                err=True,
            )
        else:
            click.echo(f"✅ Port {port} released")

        click.secho("✅ Services stopped successfully!", fg="green")

    except subprocess.CalledProcessError as e:
        click.secho(
            f"❌ Error: Failed to stop services (exit code: {e.returncode})",
            fg="red",
            err=True,
        )
        sys.exit(1)
    except KeyboardInterrupt:
        click.echo("\n⚠️  Interrupted by user")
        sys.exit(130)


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


@click.command(cls=QuickScaleCommand)
@click.option(
    "-c", "--command", "cmd", help="Run a single command instead of interactive shell"
)
def shell(cmd: str | None) -> None:
    """Open an interactive bash shell in the backend container."""
    _validate_project_and_docker()

    try:
        try:
            container_name = get_backend_container_name()
        except ProjectContainerNotFoundError as error:
            click.secho(f"❌ Error: {error}", fg="red", err=True)
            click.echo("💡 Tip: Start services with 'quickscale up' first", err=True)
            sys.exit(1)

        if cmd:
            # Run single command (non-interactive)
            docker_cmd = ["docker", "exec", container_name, "bash", "-c", cmd]
            if is_interactive():
                subprocess.run(docker_cmd, check=True)  # noqa: S603 - fixed argv list, shell disabled
            else:
                result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                    docker_cmd, capture_output=True, text=True, check=True
                )
                if result.stdout:
                    click.echo(result.stdout, nl=False)
                if result.stderr:
                    click.echo(result.stderr, nl=False, err=True)
        else:
            _run_docker_exec_command(container_name, ["bash"])

    except subprocess.CalledProcessError as e:
        if e.returncode == 1:
            click.secho("❌ Error: Container not running", fg="red", err=True)
            click.echo("💡 Tip: Start services with 'quickscale up' first", err=True)
        else:
            click.secho(
                f"❌ Error: Command failed (exit code: {e.returncode})",
                fg="red",
                err=True,
            )
        sys.exit(e.returncode)
    except KeyboardInterrupt:
        click.echo("\n⚠️  Exited shell")
        sys.exit(0)


@click.command(
    cls=PassThroughCommand,
    context_settings={"ignore_unknown_options": True},
)
@click.argument("args", nargs=-1, type=click.UNPROCESSED)
def manage(args: tuple) -> None:
    """Run Django management commands in the backend container.

    With no command or --help, list the project's Django management commands,
    grouped by app, through manage.py help. Outside a project, --help shows
    this command's own help.
    """
    wants_help = not args or args in {("--help",), ("-h",)}
    if wants_help and args and not is_in_quickscale_project():
        ctx = click.get_current_context()
        click.echo(ctx.get_help())
        return

    _validate_project_and_docker()

    if wants_help:
        try:
            container_name = get_backend_container_name()
        except ProjectContainerNotFoundError as error:
            click.secho(f"❌ Error: {error}", fg="red", err=True)
            click.echo("💡 Tip: Start services with 'quickscale up' first", err=True)
            sys.exit(1)
        list_django_commands(_run_docker_exec_command, container_name)
        return

    try:
        try:
            container_name = get_backend_container_name()
        except ProjectContainerNotFoundError as error:
            click.secho(f"❌ Error: {error}", fg="red", err=True)
            click.echo("💡 Tip: Start services with 'quickscale up' first", err=True)
            sys.exit(1)
        cmd_args = ["python", "manage.py"] + list(args)
        _run_docker_exec_command(
            container_name,
            cmd_args,
            capture=True,
            privileged_command=args[0] if args[0] in PRIVILEGED_COMMANDS else None,
        )

    except subprocess.CalledProcessError as e:
        if e.returncode == 1:
            click.secho(
                "❌ Error: Container not running or command failed", fg="red", err=True
            )
            click.echo("💡 Tip: Start services with 'quickscale up' first", err=True)
        sys.exit(e.returncode)
    except KeyboardInterrupt:
        click.echo("\n⚠️  Interrupted by user")
        sys.exit(130)


@click.command(cls=QuickScaleCommand)
@click.argument("service", required=False)
@click.option("-f", "--follow", is_flag=True, help="Follow log output")
@click.option(
    "--tail",
    default=None,
    type=TAIL_LINES,
    help="Number of lines to show from the end of the logs, or 'all'",
)
@click.option("--timestamps", is_flag=True, help="Show timestamps")
def logs(service: str | None, follow: bool, tail: str | None, timestamps: bool) -> None:
    """View Docker service logs."""
    _validate_project_and_docker()

    try:
        compose_cmd = _require_docker_compose_command()
        environment = _backend_compose_environment()
        identity = resolve_compose_identity(
            Path.cwd(),
            environment=environment,
        )
        if service is not None:
            raw_file = Path("docker-compose.yml").exists()
            try:
                validate_compose_service(service)
                raw_declared = raw_file
            except click.BadParameter:
                raw_declared = False
            if identity is not None:
                accepted = service in identity.services
            else:
                accepted = raw_declared or not raw_file
            if not accepted:
                choices = (
                    ", ".join(sorted(identity.services))
                    if identity is not None
                    else "the project's Compose services"
                )
                raise click.BadParameter(
                    f"{service!r} is not declared by the effective Compose "
                    f"configuration; choose one of: {choices}",
                    param_hint="SERVICE",
                )
        cmd = list(compose_cmd)
        compose_project = (
            identity.project_name
            if identity is not None
            else _validated_verifier_compose_project()
        )
        if compose_project:
            cmd.extend(["--project-name", compose_project])
        cmd.append("logs")

        if follow:
            cmd.append("--follow")

        if tail:
            cmd.extend(["--tail", tail])

        if timestamps:
            cmd.append("--timestamps")

        if service:
            cmd.append(service)

        subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            cmd,
            check=True,
            env=environment,
        )  # noqa: S603 - fixed argv list, shell disabled

    except subprocess.CalledProcessError as e:
        click.secho(
            f"❌ Error: Failed to retrieve logs (exit code: {e.returncode})",
            fg="red",
            err=True,
        )
        sys.exit(1)
    except KeyboardInterrupt:
        click.echo("\n⚠️  Stopped following logs")
        sys.exit(0)


@click.command(cls=QuickScaleCommand)
def ps() -> None:
    """Show service status."""
    _validate_project_and_docker()

    try:
        compose_cmd = _require_docker_compose_command()
        environment = _backend_compose_environment()
        identity = resolve_compose_identity(
            Path.cwd(),
            environment=environment,
        )
        cmd = list(compose_cmd)
        compose_project = (
            identity.project_name
            if identity is not None
            else _validated_verifier_compose_project()
        )
        if compose_project:
            cmd.extend(["--project-name", compose_project])
        cmd.append("ps")
        subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            cmd,
            check=True,
            env=environment,
        )  # noqa: S603 - fixed argv list, shell disabled

    except subprocess.CalledProcessError as e:
        click.secho(
            f"❌ Error: Failed to get service status (exit code: {e.returncode})",
            fg="red",
            err=True,
        )
        sys.exit(1)
