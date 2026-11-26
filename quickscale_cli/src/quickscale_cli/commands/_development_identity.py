"""Shared Docker/Compose identity helpers for development commands.

These helpers are re-exported by :mod:`quickscale_cli.commands.development_commands`
so existing command and test patch targets keep working.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

import click

from quickscale_core.utils.theme_validation import (
    ThemeValidationError,
    validate_theme_preflight,
)
from quickscale_cli.utils._compose_identity import (
    ComposeIdentity,
    ComposeIdentityUnavailableError,
    DockerComposePluginRequiredError,
    get_compose_project_name,
    get_docker_compose_command,
    verifier_compose_project_name,
)
from quickscale_cli.utils._docker_evidence import EvidenceCheck
from quickscale_cli.utils.docker_utils import (
    IMAGE_DIGEST_ENV_VAR,
    IMAGE_REFERENCE_ENV_VAR,
    BackendImageIdentityError,
    build_backend_compose_environment,
    port_published_by_compose_project,
)


IMAGE_INPUTS_UNREADABLE_ENV_VAR = "_QS_IMAGE_INPUTS_UNREADABLE"


def _validated_verifier_compose_project() -> str | None:
    """Return the exact verifier-owned Compose identity, if present."""
    return verifier_compose_project_name()


def _prove_compose_identity(
    identity: ComposeIdentity | None,
    project_path: Path,
    environment: Mapping[str, str],
    *,
    resolver: Callable[..., ComposeIdentity | None],
    require_volumes: bool = False,
    require_teardown: bool = False,
) -> None:
    """Report and exit when an unreadable-input target cannot be proven."""
    try:
        _require_proven_compose_identity(
            identity,
            project_path,
            environment,
            resolver=resolver,
            require_volumes=require_volumes,
            require_teardown=require_teardown,
        )
    except ComposeIdentityUnavailableError as error:
        click.secho(f"❌ Error: {error}", fg="red", err=True)
        sys.exit(1)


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


def _backend_compose_environment(
    project_path: Path | None = None,
    *,
    require_image_inputs: bool = True,
) -> dict[str, str]:
    """Build the isolated Compose environment for a generated project.

    ``require_image_inputs=False`` serves teardown and inspection commands:
    they address the effective Compose project and never build an image, so
    an unreadable Dockerfile, lockfile or module manifest must not block them.
    """
    root = project_path or Path.cwd()
    try:
        return build_backend_compose_environment(root)
    except BackendImageIdentityError as error:
        if require_image_inputs:
            click.secho(
                "❌ Error: Backend image identity is invalid", fg="red", err=True
            )
            click.echo(str(error), err=True)
            sys.exit(1)
        # The build inputs cannot be read, but teardown and inspection address
        # the effective Compose project only, so they use the prefix without
        # the image values the strict environment would have supplied.
        try:
            environment = build_backend_compose_environment(
                root,
                require_image_identity=False,
            )
        except ValueError as prefix_error:
            click.secho(
                "❌ Error: Docker resource prefix is invalid", fg="red", err=True
            )
            click.echo(str(prefix_error), err=True)
            sys.exit(1)
        environment[IMAGE_INPUTS_UNREADABLE_ENV_VAR] = "1"
        return environment
    except ValueError as error:
        click.secho("❌ Error: Docker resource prefix is invalid", fg="red", err=True)
        click.echo(str(error), err=True)
        sys.exit(1)


_PROBE_IMAGE_VALUES = (
    ("quickscale-probe-image-a", "a" * 64),
    ("quickscale-probe-image-b", "b" * 64),
)


def _probe_compose_identities(
    identity: ComposeIdentity | None,
    project_path: Path,
    environment: Mapping[str, str],
    *,
    resolver: Callable[..., ComposeIdentity | None],
) -> list[ComposeIdentity] | None:
    """Resolve the same sources under two different image values.

    Compose owns the project-name, volume and interpolation precedence, so ask
    Compose twice with two different synthetic image values.  Agreement
    between those resolutions and the fallback identity checks the sampled
    values only; a custom source that selects its model from the real image
    digest remains outside this check.  A different or unresolvable result
    stays unproven.
    """
    if identity is None:
        return None
    probes: list[ComposeIdentity] = []
    for reference, digest in _PROBE_IMAGE_VALUES:
        probe_environment = dict(environment)
        probe_environment[IMAGE_REFERENCE_ENV_VAR] = reference
        probe_environment[IMAGE_DIGEST_ENV_VAR] = digest
        probe_identity = resolver(
            project_path,
            environment=probe_environment,
        )
        if probe_identity is None:
            return None
        probes.append(probe_identity)
    if any(probe.project_name != identity.project_name for probe in probes):
        return None
    return probes


def _volume_signature(identity: ComposeIdentity) -> dict[str, tuple[str, bool]]:
    """Return the logical-to-physical volume map that removal would trust."""
    return {
        logical_key: (volume.name, volume.external)
        for logical_key, volume in identity.volumes.items()
    }


def _teardown_signature(identity: ComposeIdentity) -> tuple[object, ...]:
    """Return the service and network targets a teardown would address.

    The full network model is compared, so an external network cannot become
    removable between the fallback and the probes.  A custom Compose source
    that derives its targets from the real image digest, rather than the two
    synthetic values, remains outside this proof; restore the image inputs
    before teardown.
    """
    try:
        payload = json.loads(identity.config_json)
    except TypeError, json.JSONDecodeError:
        return ()
    if not isinstance(payload, Mapping):
        return ()
    services = payload.get("services")
    networks = payload.get("networks")
    service_names = (
        tuple(sorted(str(name) for name in services))
        if isinstance(services, Mapping)
        else ()
    )
    network_model = (
        json.dumps(networks, sort_keys=True, default=str)
        if isinstance(networks, Mapping)
        else ""
    )
    return service_names, network_model


def _require_proven_compose_identity(
    identity: ComposeIdentity | None,
    project_path: Path,
    environment: Mapping[str, str],
    *,
    resolver: Callable[..., ComposeIdentity | None],
    require_volumes: bool = False,
    require_teardown: bool = False,
) -> None:
    """Refuse an inspection target the unreadable image inputs cannot prove."""
    if environment.get(IMAGE_INPUTS_UNREADABLE_ENV_VAR) != "1":
        return
    probes = _probe_compose_identities(
        identity,
        project_path,
        environment,
        resolver=resolver,
    )
    if probes is None:
        raise ComposeIdentityUnavailableError(
            "Could not prove this project's Compose namespace because the "
            "image-build inputs cannot be read. Restore them or set "
            "COMPOSE_PROJECT_NAME explicitly."
        )
    if require_teardown and identity is not None:
        teardown_fallback = _teardown_signature(identity)
        if any(_teardown_signature(probe) != teardown_fallback for probe in probes):
            raise ComposeIdentityUnavailableError(
                "Could not prove this project's Compose service or network "
                "targets because the image-build inputs cannot be read. "
                "Restore the image inputs before teardown; pinning "
                "COMPOSE_PROJECT_NAME does not prove those targets."
            )
    if require_volumes and identity is not None:
        volume_fallback = _volume_signature(identity)
        if any(_volume_signature(probe) != volume_fallback for probe in probes):
            raise ComposeIdentityUnavailableError(
                "Could not prove this project's Compose volume model because "
                "the image-build inputs cannot be read. Restore them before "
                "removing volumes."
            )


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


def validate_project_and_docker(
    *, is_project: Callable[[], bool], docker_running: Callable[[], bool]
) -> bool:
    """Validate that we're in a QuickScale project and Docker is running.

    Returns:
        True if validation passes, exits with code 1 otherwise.
    """
    if not is_project():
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

    if not docker_running():
        click.secho("❌ Error: Docker is not running", fg="red", err=True)
        click.echo("💡 Tip: Start Docker Desktop or the Docker daemon", err=True)
        sys.exit(1)

    return True


def up_environment(
    compose_environment: Mapping[str, str],
    *,
    reader: Callable[[], dict | None],
) -> tuple[dict | None, dict[str, str]]:
    """Read and merge the apply evidence a startup child was handed."""
    import quickscale_cli.utils._docker_evidence as _docker_evidence

    try:
        evidence = reader()
    except ValueError as error:
        click.secho(f"❌ Error: {error}", fg="red", err=True)
        sys.exit(1)
    if evidence is None:
        return None, dict(compose_environment)
    return evidence, _docker_evidence.merge_evidence_environment(
        compose_environment, evidence
    )


def verify_up_target(
    project_path: Path,
    compose_environment: Mapping[str, str],
    *,
    identity: ComposeIdentity | None,
    evidence: Mapping | None,
    resolver: Callable[..., ComposeIdentity | None],
    verifier: Callable[..., EvidenceCheck],
    first_start_requested: Callable[[], bool],
    conflict: Callable[[ComposeIdentity], str | None],
    guidance: str,
) -> ComposeIdentity | None:
    """Verify the apply evidence and first-start ownership before Compose."""
    if evidence is not None:
        check = verifier(
            evidence,
            project_path,
            base_environment=compose_environment,
            require_database=False,
        )
        if not check.ok:
            click.secho(f"❌ Error: {check.reason}. {guidance}", fg="red", err=True)
            sys.exit(1)
        identity = check.identity
        compose_environment = check.environment or compose_environment
    if first_start_requested() and identity is not None:
        conflict_reason = conflict(identity)
        if conflict_reason is not None:
            click.secho(
                "❌ Error: This first start cannot prove Compose target ownership: "
                f"{conflict_reason}. Docker resources were left untouched; "
                "inspect the configuration and namespace before retrying.",
                fg="red",
                err=True,
            )
            sys.exit(1)
    return identity


def resolve_manage_identity(
    project_path: Path,
    *,
    environment: Mapping[str, str],
    resolver: Callable[..., ComposeIdentity | None],
    verifier: Callable[..., EvidenceCheck],
    expected_digest: Callable[..., str | None],
    require_digest: Callable[..., None],
    reader: Callable[[Mapping[str, str]], dict | None],
    guidance: str,
) -> ComposeIdentity | None:
    """Resolve the identity an apply child must validate before addressing a container."""
    import quickscale_cli.utils._docker_evidence as _docker_evidence

    try:
        evidence = reader(environment)
    except ValueError as error:
        click.secho(f"❌ Error: {error}", fg="red", err=True)
        sys.exit(1)
    if expected_digest(environment) is None and evidence is None:
        return None
    merged = dict(environment)
    if evidence is not None:
        merged = _docker_evidence.merge_evidence_environment(merged, evidence)
    identity = resolver(project_path, environment=merged)
    try:
        require_digest(identity, environment=merged)
    except ComposeIdentityUnavailableError as error:
        click.secho(f"❌ Error: {error}", fg="red", err=True)
        sys.exit(1)
    if evidence is not None:
        check = verifier(
            evidence,
            project_path,
            base_environment=merged,
            require_database=True,
        )
        if not check.ok:
            click.secho(f"❌ Error: {check.reason}. {guidance}", fg="red", err=True)
            sys.exit(1)
        identity = check.identity
    return identity
