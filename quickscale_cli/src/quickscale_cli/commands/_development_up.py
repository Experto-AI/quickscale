"""Post-start and container execution helpers for development commands.

Implementation detail of :mod:`quickscale_cli.commands.development_commands`.
The helpers live beside the command surface but in their own module, so the
command module stays below the source-size gate.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
import os
import subprocess
from pathlib import Path

import click

from quickscale_core.runtime.privilege import PRIVILEGED_COMMANDS
from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_cli.commands._development_identity import (
    _validated_verifier_compose_project,
)
from quickscale_cli.utils._compose_identity import ComposeIdentity
from quickscale_cli.utils.docker_utils import is_interactive
from quickscale_cli.utils.project_manager import (
    ProjectContainerNotFoundError,
    get_backend_container_name,
)


def _has_ci_entry(environment: object) -> bool:
    """Return whether a resolved Compose environment already carries `CI`."""
    if isinstance(environment, dict):
        return "CI" in environment
    if isinstance(environment, list):
        return any(
            entry == "CI" or entry.startswith("CI=")
            if isinstance(entry, str)
            else isinstance(entry, dict) and "CI" in entry
            for entry in environment
        )
    return False


def _command_confirms_purge(command: object) -> bool:
    """Return whether a Compose command already confirms pnpm's purge.

    Only the supported ``--config.<name>=false`` flag forms count, so a
    command that merely mentions the setting name still receives the launch
    override. Confirmations the command text cannot show — a project
    ``.npmrc`` or workspace setting, an inline environment prefix — are not
    detected; injecting `CI=true` beside them is harmless because the
    install confirms the purge either way.
    """
    if isinstance(command, str):
        text = command
    elif isinstance(command, list):
        text = " ".join(str(part) for part in command)
    else:
        return False
    return (
        "--config.confirm-modules-purge=false" in text
        or "--config.confirmModulesPurge=false" in text
    )


def _with_frontend_pnpm_purge_confirmation(config_json: str) -> str:
    """Return the frozen model with non-interactive pnpm purge for `frontend`.

    A host-installed frontend `node_modules` bind-mounted into the frontend
    container records the host pnpm store in `.modules.yaml`, while the
    container's own store differs, so pnpm purges and reinstalls it — and
    aborts with ERR_PNPM_ABORTED_REMOVE_MODULES_DIR_NO_TTY because no TTY
    confirms the removal. pnpm treats `CI=true` as that confirmation, and
    the resolved model's frontend environment is the one place the launch
    can carry it without rewriting the project's Compose file. A frontend
    service that already sets `CI`, or whose command already passes a
    purge-confirmation flag, keeps its model unchanged, as does a model
    with no frontend service; an unparseable model is returned unchanged
    so Compose itself stays the error source for the invalid launch.
    """
    try:
        model = json.loads(config_json)
    except json.JSONDecodeError:
        return config_json
    if not isinstance(model, dict):
        return config_json
    services = model.get("services")
    if not isinstance(services, dict):
        return config_json
    frontend = services.get("frontend")
    if not isinstance(frontend, dict):
        return config_json
    environment = frontend.get("environment")
    if _has_ci_entry(environment) or _command_confirms_purge(frontend.get("command")):
        return config_json
    if isinstance(environment, dict):
        environment["CI"] = "true"
    elif isinstance(environment, list):
        environment.append("CI=true")
    elif environment is None:
        frontend["environment"] = {"CI": "true"}
    else:
        return config_json
    # ensure_ascii=False keeps supplementary Unicode literal: the escaped
    # surrogate-pair form is invalid input for Compose's YAML parser.
    return json.dumps(model, ensure_ascii=False)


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

    When *config_json* is supplied, Compose reads the checked source model
    from stdin instead of re-reading the project's mutable inputs, with the
    narrowly scoped frontend launch override of
    :func:`_with_frontend_pnpm_purge_confirmation` applied; the source
    digest verification upstream is unaffected because it proves the source
    model, not the launch stdin.  *project_name* binds the launch namespace
    with the CLI flag, which outranks a dotenv ``COMPOSE_PROJECT_NAME``
    without changing interpolation.
    """
    selected_project = project_name or _validated_verifier_compose_project()
    compose_prefix = compose_cmd + (
        ["--project-name", selected_project] if selected_project else []
    )
    if config_json:
        compose_prefix = [*compose_prefix, "-f", "-"]
    launch_model = (
        _with_frontend_pnpm_purge_confirmation(config_json)
        if config_json
        else config_json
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
            stdin_text=launch_model,
        )
    _execute_compose_up(
        cmd,
        show_output=show_output,
        environment=environment,
        stdin_text=launch_model,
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
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            docker_cmd,
            capture_output=True,
            text=True,
            errors="replace",
            check=True,
        )
        if result.stdout:
            click.echo(result.stdout, nl=False)
        if result.stderr:
            click.echo(result.stderr, nl=False, err=True)
