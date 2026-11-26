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
    backend_host_port,
    compose_project_present,
    effective_backend_port,
    expected_compose_config_digest,
    find_stale_project_volumes,
    is_docker_running,
    is_interactive,
    is_port_available,
    remove_volumes,
    require_expected_compose_config_digest,
    resolve_compose_identity,
    teardown_compose_environment,
    wait_for_port_release,
)
from quickscale_cli.utils._compose_identity import DOCKER_RECOVERY_GUIDANCE
import quickscale_cli.utils._docker_evidence as _docker_evidence
import quickscale_cli.utils._docker_ownership as _docker_ownership
import quickscale_cli.utils._compose_start_lock as _compose_start_lock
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
import quickscale_cli.commands._development_identity as _development_identity
from quickscale_cli.commands._development_identity import (
    _backend_compose_environment as _backend_compose_environment,
    _prove_compose_identity as _prove_compose_identity,
    _port_owned_by_running_project as _port_owned_by_running_project,
    _require_docker_compose_command as _require_docker_compose_command,
    _show_compose_v2_required_error as _show_compose_v2_required_error,
    _show_port_conflict_error as _show_port_conflict_error,
    _validate_theme_preflight_for_up as _validate_theme_preflight_for_up,
    _validated_verifier_compose_project as _validated_verifier_compose_project,
)
from quickscale_cli.commands._development_up import (
    _SUPERUSER_SENTINEL as _SUPERUSER_SENTINEL,
    _handle_superuser_after_up as _handle_superuser_after_up,
    _report_changed_dependencies as _report_changed_dependencies,
    _run_docker_exec_command as _run_docker_exec_command,
    _run_migrations_after_up as _run_migrations_after_up,
    _superuser_exists_in_backend as _superuser_exists_in_backend,
)

from quickscale_cli.commands._development_up_errors import (
    _command_contains as _command_contains,
    _handle_up_error as _handle_up_error,
    _handle_up_process_error as _handle_up_process_error,
    _is_inconsistent_migration_history as _is_inconsistent_migration_history,
    _report_manage_failure,
    _report_manage_interruption,
    _show_inconsistent_migration_history_help as _show_inconsistent_migration_history_help,
    _show_manage_recovery_hint,
)


def _validate_project_and_docker() -> bool:
    """Validate the project directory and Docker daemon with patchable seams."""
    return _development_identity.validate_project_and_docker(
        is_project=is_in_quickscale_project,
        docker_running=is_docker_running,
    )


def _run_docker_compose_up(
    compose_cmd: list,
    build: bool,
    no_cache: bool,
    *,
    environment: dict[str, str] | None = None,
    config_json: str | None = None,
    project_name: str | None = None,
) -> None:
    """Execute docker compose up with appropriate flags.

    When *config_json* is supplied, Compose reads that exact checked model from
    stdin instead of re-reading the project's mutable inputs.  *project_name*
    binds the launch namespace with the CLI flag, which outranks a dotenv
    ``COMPOSE_PROJECT_NAME`` without changing interpolation.
    """
    selected_project = project_name or _validated_verifier_compose_project()
    compose_prefix = compose_cmd + (
        ["--project-name", selected_project] if selected_project else []
    )
    if config_json:
        compose_prefix = [*compose_prefix, "-f", "-"]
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
            stdin_text=config_json,
        )
    _execute_compose_up(
        cmd,
        show_output=show_output,
        environment=environment,
        stdin_text=config_json,
    )

    click.secho("✅ Services started successfully!", fg="green", bold=True)
    click.echo("💡 Tip: Use 'quickscale logs' to view service logs")


def _execute_compose_up(
    cmd: list[str],
    *,
    show_output: bool,
    environment: dict[str, str] | None,
    stdin_text: str | None = None,
) -> None:
    """Run one prepared Compose command with the requested output policy.

    A frozen stdin model omits services behind inactive profiles, so Compose
    cannot distinguish them from removed services. This child never asks
    Compose to remove orphans, and it suppresses both default and explicitly
    selected dotenv reads so an explicit unset entry cannot be filled after
    the model was checked. Launch-only settings Compose does not serialize in
    its ``config`` output, such as ``DOCKER_DEFAULT_PLATFORM``, must come from
    the process environment; a value set only in a dotenv file is outside the
    frozen startup's checked contract.

    A service that declares a bare entry for one of those replay-control names
    (for example ``COMPOSE_DISABLE_ENV_FILE``) receives the control value; the
    names are QuickScale launch controls, not project settings.
    """
    child_environment = dict(environment or os.environ)
    if stdin_text is not None:
        child_environment["COMPOSE_DISABLE_ENV_FILE"] = "1"
        child_environment.pop("COMPOSE_REMOVE_ORPHANS", None)
        child_environment.pop("COMPOSE_ENV_FILES", None)
    if show_output:
        subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            cmd,
            check=True,
            text=True,
            env=child_environment,
            input=stdin_text,
        )
        return
    subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        cmd,
        check=True,
        capture_output=True,
        text=True,
        env=child_environment,
        input=stdin_text,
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
        _report_changed_dependencies(
            apply_owned=_docker_evidence.startup_migrations_skipped()
        )


def _run_up_services(
    config: QuickScaleConfig | None,
    should_build: bool,
    no_cache: bool,
    compose_environment: dict[str, str],
    identity: ComposeIdentity | None = None,
) -> None:
    """Start services and run the post-start Django commands.

    The apply startup child sets the skip flag and leaves schema work to the
    migration stage; standalone ``quickscale up`` keeps migrations and superuser.
    """
    skip_schema_work = _docker_evidence.startup_migrations_skipped()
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
        if identity is None:
            _run_docker_compose_up(
                compose_cmd,
                should_build,
                no_cache,
                environment=compose_environment,
            )
        else:
            _run_docker_compose_up(
                compose_cmd,
                should_build,
                no_cache,
                environment=compose_environment,
                project_name=identity.project_name,
                config_json=identity.config_json or None,
            )

        if should_build:
            _update_last_build_timestamp()

        if not skip_schema_work:
            _development_identity.verify_started_up_target(identity)
            _development_identity.record_started_up_target(identity)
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
    handed_evidence, compose_environment = _development_identity.up_environment(
        compose_environment,
        reader=_docker_evidence.evidence_from_environment,
    )
    _warn_about_changed_dependencies(should_build)

    # Resolve the effective Compose identity once and carry it through the
    # port preflight, the frozen startup model and the post-start actions.
    # The frozen model names the project, so no environment pin is injected;
    # a pin would change any `.env` value that interpolates the project name.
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
        # An inherited census digest requires a resolved matching model on
        # every path, including a project directory that changed underneath
        # the invocation.
        require_expected_compose_config_digest(
            identity,
            environment=compose_environment,
        )
        with _development_identity.standalone_up_admission(identity, handed_evidence):
            identity = _development_identity.verify_up_target(
                Path.cwd(),
                compose_environment,
                identity=identity,
                evidence=handed_evidence,
                resolver=resolve_compose_identity,
                verifier=_docker_evidence.verify_evidence,
                first_start_requested=_docker_evidence.first_start_requested,
                conflict=_docker_evidence.first_start_volume_conflict,
                established_conflict=_docker_ownership.established_target_conflict,
                guidance=DOCKER_RECOVERY_GUIDANCE,
            )
            port: int | None
            if identity is None:
                port = effective_backend_port(None, environment=compose_environment)
            else:
                port = backend_host_port(identity)
            startup_environment = dict(compose_environment)

            # Check the host port before Compose: this project's running
            # backend is reconcilable, another owner is refused.
            if port is not None and not is_port_available(port):
                if _port_owned_by_running_project(port, identity):
                    click.echo(
                        f"ℹ️  Port {port} is held by this project's running backend; "
                        "letting Docker Compose reconcile it."
                    )
                else:
                    _show_port_conflict_error(port)
                    sys.exit(1)

            _run_up_services(
                config, should_build, no_cache, startup_environment, identity
            )
    except ComposeIdentityUnavailableError as error:
        click.secho(f"❌ Error: {error}", fg="red", err=True)
        sys.exit(1)


@click.command(cls=QuickScaleCommand)
@click.option("--volumes", is_flag=True, help="Remove volumes as well")
def down(volumes: bool) -> None:
    """Stop Docker services."""
    _validate_project_and_docker()

    try:
        compose_cmd = _require_docker_compose_command()
        environment = _backend_compose_environment(require_image_inputs=False)
        identity = resolve_compose_identity(
            Path.cwd(),
            environment=environment,
        )
        _prove_compose_identity(
            identity,
            Path.cwd(),
            environment,
            resolver=resolve_compose_identity,
            require_volumes=volumes,
            require_teardown=True,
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

        # Teardown requires the effective model this invocation resolved.
        # Without it Compose would read whatever inputs are present now, which
        # is a name-only teardown of the project namespace: a changed or
        # unreadable model must not stop containers this invocation did not
        # inspect.
        if identity is None or not identity.config_json:
            click.secho(
                "❌ Error: Could not resolve this project's effective Compose "
                "model; refusing to run a name-only teardown.",
                fg="red",
                err=True,
            )
            click.echo(
                "💡 Run 'docker compose config' in the project directory, fix "
                "the reported error, and retry 'quickscale down'.",
                err=True,
            )
            sys.exit(1)

        port = backend_host_port(identity)
        cmd = list(compose_cmd)
        if identity.project_name:
            cmd.extend(["--project-name", identity.project_name])
        cmd.extend(["-f", "-", "down"])
        # A frozen model omits services behind inactive profiles.  Compose
        # cannot distinguish those from removed services, so teardown stops
        # only the model's declared services; `down` still removes the model's
        # networks.  Strip the selectors a caller could otherwise use to ask
        # Compose for a different model or a broader removal.
        down_environment = teardown_compose_environment(environment)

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
            text=True,
            env=down_environment,
            input=identity.config_json,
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
            _compose_start_lock.retire_namespace_database(
                volume_project, Path.cwd(), removed_volumes=removed
            )

        # Wait for the same port the resolved stack published.  The identity
        # is carried from before teardown so a concurrent `.env` edit cannot
        # switch the wait to another stack.  A stack with no fixed backend
        # host publication has no port to wait for.
        if port is not None:
            click.echo(f"⏳ Waiting for port {port} to be released...")
            if not wait_for_port_release(port, timeout=5.0):
                click.echo(
                    f"⚠️  Warning: Port {port} still in use after 5 seconds. "
                    f"Wait a moment before running 'quickscale up'.",
                    err=True,
                )
            else:
                click.echo(f"✅ Port {port} released")
        else:
            click.echo(
                "ℹ️  No fixed backend host port is published; skipping the port wait."
            )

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


def _resolve_manage_identity() -> ComposeIdentity | None:
    """Resolve the Compose identity an apply child must validate first.

    An ordinary interactive ``manage`` keeps its existing lookup; a migration
    child started by ``apply`` inherits the digest and evidence and refuses
    before addressing a container when either no longer matches.
    """
    return _development_identity.resolve_manage_identity(
        Path.cwd(),
        environment=dict(os.environ),
        resolver=resolve_compose_identity,
        verifier=_docker_evidence.verify_evidence,
        expected_digest=expected_compose_config_digest,
        require_digest=require_expected_compose_config_digest,
        reader=_docker_evidence.evidence_from_environment,
        guidance=DOCKER_RECOVERY_GUIDANCE,
    )


def _manage_backend_container() -> str:
    """Return the verified backend container, honoring an inherited apply census."""
    identity = _resolve_manage_identity()
    try:
        evidence = _docker_evidence.evidence_from_environment()
    except ValueError:
        evidence = None
    if evidence is not None and isinstance(evidence.get("database"), dict):
        backend_id = evidence["database"].get("backend_container_id")
        if isinstance(backend_id, str) and backend_id:
            return backend_id
    if identity is None:
        return get_backend_container_name()
    return get_backend_container_name(identity=identity)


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
            container_name = _manage_backend_container()
        except ProjectContainerNotFoundError as error:
            click.secho(f"❌ Error: {error}", fg="red", err=True)
            click.echo("💡 Tip: Start services with 'quickscale up' first", err=True)
            sys.exit(1)
        list_django_commands(_run_docker_exec_command, container_name)
        return

    try:
        try:
            container_name = _manage_backend_container()
        except ProjectContainerNotFoundError as error:
            click.secho(f"❌ Error: {error}", fg="red", err=True)
            _show_manage_recovery_hint()
            sys.exit(1)
        cmd_args = ["python", "manage.py"] + list(args)
        _run_docker_exec_command(
            container_name,
            cmd_args,
            capture=True,
            privileged_command=args[0] if args[0] in PRIVILEGED_COMMANDS else None,
        )

    except subprocess.CalledProcessError as e:
        _report_manage_failure(e)
        sys.exit(e.returncode)
    except KeyboardInterrupt:
        _report_manage_interruption()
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
        environment = _backend_compose_environment(require_image_inputs=False)
        identity = resolve_compose_identity(
            Path.cwd(),
            environment=environment,
        )
        _prove_compose_identity(
            identity,
            Path.cwd(),
            environment,
            resolver=resolve_compose_identity,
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
        environment = _backend_compose_environment(require_image_inputs=False)
        identity = resolve_compose_identity(
            Path.cwd(),
            environment=environment,
        )
        _prove_compose_identity(
            identity,
            Path.cwd(),
            environment,
            resolver=resolve_compose_identity,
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
