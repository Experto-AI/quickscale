"""Shared Docker/Compose identity helpers for development commands.

These helpers are re-exported by :mod:`quickscale_cli.commands.development_commands`
so existing command and test patch targets keep working.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

import click

from quickscale_cli.commands._development_up_errors import _show_port_recovery_guidance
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
from quickscale_cli.utils._docker_evidence import (
    EvidenceCheck,
    daemon_identity,
    first_start_requested,
    startup_migrations_skipped,
)
import quickscale_cli.utils._compose_start_lock as _compose_start_lock
import quickscale_cli.utils._docker_ownership as _docker_ownership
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
    _show_port_recovery_guidance(port)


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


def _refuse_up(reason: str) -> None:
    """Report one standalone ownership refusal and stop before Compose."""
    click.secho(
        f"❌ Error: {reason}. Docker resources were left untouched; inspect "
        "the existing Compose project before retrying.",
        fg="red",
        err=True,
    )
    sys.exit(1)


def _verify_owner_record(
    project_path: Path,
    identity: ComposeIdentity,
) -> tuple[bool, Mapping[str, object] | None]:
    """Verify the owner and recorded target; return the reset decision unapplied.

    A vacant reset is only *decided* here: the caller must finish the namespace
    witness and established-target proofs before retiring the old record, so a
    refusal in either proof leaves the recorded bytes untouched.
    """
    owner_conflict = _compose_start_lock.namespace_owner_conflict(
        identity.project_name, project_path
    )
    if owner_conflict is not None:
        _refuse_up(
            f"{owner_conflict}. Run the project from its owning checkout or "
            "remove the namespace owner record after confirming no other "
            "checkout uses it"
        )
    recorded_database = _compose_start_lock.namespace_owner_database(
        identity.project_name
    )
    if recorded_database is None:
        return False, None
    daemon_conflict = _docker_ownership.owner_daemon_conflict(
        _compose_start_lock.namespace_owner_daemon(identity.project_name)
    )
    if daemon_conflict is not None:
        _refuse_up(daemon_conflict)
    reset, reset_conflict = _docker_ownership.reset_admission(
        identity, recorded_database
    )
    replacement, replacement_conflict = _docker_ownership.replacement_admission(
        identity, recorded_database
    )
    if replacement_conflict is not None:
        _refuse_up(replacement_conflict)
    if reset_conflict is not None and not replacement:
        _refuse_up(reset_conflict)
    if reset or replacement:
        return True, recorded_database
    declared = _docker_ownership.declared_database_directory(identity)
    recorded_directory = recorded_database.get("data_directory")
    if not _docker_ownership.equivalent_data_directory(declared, recorded_directory):
        _refuse_up(
            "The declared PostgreSQL data directory no longer matches this "
            "namespace's recorded target. Restore the original PGDATA or back "
            "up and recreate the database"
        )
    return False, recorded_database


def _verify_up_witness(
    project_path: Path,
    identity: ComposeIdentity,
) -> Mapping[str, object] | None:
    """Verify an unclaimed namespace's independent checkout witness."""
    witness_conflict, observed_database = _docker_ownership.namespace_witness(
        identity, project_path
    )
    if witness_conflict is not None:
        _refuse_up(witness_conflict)
    return observed_database


def _verify_established_up(
    identity: ComposeIdentity,
    recorded_database: Mapping[str, object] | None,
    established_conflict: Callable[..., str | None],
) -> None:
    """Verify the established target's live or recorded database identity."""
    conflict_reason = established_conflict(
        identity, recorded_database=recorded_database
    )
    if conflict_reason is not None:
        _refuse_up(conflict_reason)


def claim_up_namespace(
    project_path: Path,
    identity: ComposeIdentity,
    database: Mapping[str, object] | None,
) -> None:
    """Claim an unclaimed namespace after its pre-dispatch proofs passed."""
    if _compose_start_lock.namespace_owner_recorded(identity.project_name):
        return
    daemon = daemon_identity()
    if database is not None and daemon is None:
        _refuse_up(
            "The Docker daemon cannot be queried, so this namespace's database "
            "target cannot be recorded"
        )
    try:
        _compose_start_lock.claim_namespace_owner(
            identity.project_name,
            project_path,
            database=database,
            daemon=daemon,
        )
    except OSError as error:
        click.secho(f"❌ Error: {error}", fg="red", err=True)
        sys.exit(1)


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
    established_conflict: Callable[..., str | None] | None = None,
    guidance: str,
) -> tuple[
    ComposeIdentity | None, bool, tuple[bool, Mapping[str, object] | None] | None
]:
    """Verify handed evidence, first-start vacancy, or established ownership.

    Returns the verified identity, whether a vacant reset was admitted, and a
    pending checkout claim for the caller to publish only after its last
    pre-dispatch refusals pass.  A reset is not applied here: the caller starts
    Compose, then records the started target before migrations, so every
    refusal before dispatch keeps the owner record byte-identical.
    """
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
            _refuse_up(
                "This first start cannot prove Compose target ownership: "
                f"{conflict_reason}"
            )
    if identity is None:
        return identity, False, None
    reset, pending_claim = _admit_up_target(
        project_path,
        identity,
        evidence=evidence,
        first_start=first_start_requested(),
        established_conflict=established_conflict,
    )
    return identity, reset, pending_claim


def _admit_up_target(
    project_path: Path,
    identity: ComposeIdentity,
    *,
    evidence: Mapping | None,
    first_start: bool,
    established_conflict: Callable[..., str | None] | None,
) -> tuple[bool, tuple[bool, Mapping[str, object] | None] | None]:
    """Apply the owner, witness and established-target proofs for one up."""
    state_present = (project_path / ".quickscale" / "state.yml").is_file()
    reset, recorded_database = _verify_owner_record(project_path, identity)
    # Handed evidence owns an apply retry: only a standalone admission may
    # retire a recorded target under the vacant-reset rule.
    reset = reset and evidence is None
    observed_database: Mapping[str, object] | None = None
    if evidence is None and not first_start and (recorded_database is None or reset):
        observed_database = _verify_up_witness(project_path, identity)
    proves_target = state_present or _docker_ownership.has_declared_database(identity)
    if (
        evidence is None
        and not first_start
        and established_conflict is not None
        and proves_target
    ):
        _verify_established_up(
            identity,
            None if reset else recorded_database,
            established_conflict,
        )
    pending_claim: tuple[bool, Mapping[str, object] | None] | None = None
    if not _compose_start_lock.namespace_owner_recorded(identity.project_name):
        pending_claim = (
            True,
            None if reset else (observed_database or recorded_database),
        )
    return reset, pending_claim


def _require_declared_database(identity: ComposeIdentity) -> bool:
    """Return whether the identity declares a database with a proved directory."""
    if not _docker_ownership.has_declared_database(identity):
        return False
    if _docker_ownership.declared_database_directory(identity) is None:
        _refuse_up(
            "The PostgreSQL image's data directory cannot be proved; declare "
            "PGDATA explicitly"
        )
    return True


@contextmanager
def standalone_up_admission(
    identity: ComposeIdentity | None,
    evidence: Mapping | None,
) -> Iterator[None]:
    """Hold the apply namespace lock around a standalone up admission."""
    if (
        identity is None
        or evidence is not None
        or first_start_requested()
        or startup_migrations_skipped()
    ):
        yield
        return
    try:
        with _compose_start_lock.first_start_lock(
            identity.project_name, blocking=False
        ):
            yield
    except _compose_start_lock.NamespaceBusy as error:
        click.secho(
            f"❌ Error: {error}. Docker resources were left untouched; wait for "
            "the other apply to settle before retrying.",
            fg="red",
            err=True,
        )
        sys.exit(1)


@contextmanager
def volume_teardown_admission(project_name: str) -> Iterator[None]:
    """Serialize a volume teardown with startup admission for the namespace."""
    try:
        with _compose_start_lock.first_start_lock(project_name):
            yield
    except _compose_start_lock.NamespaceBusy as error:
        click.secho(
            f"❌ Error: {error}. No Docker resources were changed; wait for the "
            "other operation to settle before retrying.",
            fg="red",
            err=True,
        )
        sys.exit(1)


@contextmanager
def volume_teardown_mutation(project_name: str) -> Iterator[None]:
    """Leave settlement evidence if a teardown Docker mutation is uncertain."""
    try:
        with _compose_start_lock.record_docker_effect(project_name):
            yield
    except OSError as error:
        click.secho(
            f"❌ Error: {error}. Docker resources were left untouched; confirm "
            "earlier operations have settled before retrying.",
            fg="red",
            err=True,
        )
        sys.exit(1)


def verify_started_up_target(
    identity: ComposeIdentity | None, *, reset: bool = False
) -> None:
    """Refuse a standalone migration when the started cluster changed."""
    if identity is None or not _require_declared_database(identity):
        return
    if reset:
        # The admitted reset replaces the recorded target after this start;
        # comparing the new cluster with the old target would refuse it.
        return
    recorded = _compose_start_lock.namespace_owner_database(identity.project_name)
    if recorded is None:
        return
    reason = _docker_ownership.started_database_conflict(identity, recorded)
    if reason is not None:
        click.secho(
            f"❌ Error: {reason}. Migrations did not run; restore the recorded "
            "database or back up and recreate it before retrying.",
            fg="red",
            err=True,
        )
        sys.exit(1)


def record_started_up_target(
    identity: ComposeIdentity | None, *, reset: bool = False
) -> None:
    """Persist the started cluster as the namespace's database target."""
    if identity is None or not _require_declared_database(identity):
        return
    recorded = _compose_start_lock.namespace_owner_database(identity.project_name)
    database = _docker_ownership.started_database_record(identity)
    if database is None:
        if recorded is None or reset:
            click.secho(
                "❌ Error: The started database target cannot be recorded. "
                "Migrations did not run; restore a readable PostgreSQL probe "
                "and retry.",
                fg="red",
                err=True,
            )
            sys.exit(1)
        return
    daemon = daemon_identity()
    if daemon is None and reset:
        # The admitted reset already proved this same daemon; a transient
        # query failure must not wedge the recovery retry.
        daemon = _compose_start_lock.namespace_owner_daemon(identity.project_name)
    if daemon is None:
        click.secho(
            "❌ Error: The started target's Docker daemon cannot be queried. "
            "Migrations did not run; restore Docker and retry.",
            fg="red",
            err=True,
        )
        sys.exit(1)
    database = dict(database)
    volume_name = database.get("storage_volume")
    created_at = (
        _docker_ownership.storage_volume_created_at(volume_name)
        if isinstance(volume_name, str)
        else None
    )
    if created_at is not None:
        database["volume_created_at"] = created_at
    try:
        _compose_start_lock.claim_namespace_owner(
            identity.project_name,
            Path.cwd(),
            database=database,
            daemon=daemon,
        )
    except OSError as error:
        click.secho(f"❌ Error: {error}", fg="red", err=True)
        sys.exit(1)


def owner_retirement_snapshot(project_name: str) -> tuple[dict | None, str | None]:
    """Capture the recorded target and the daemon serving this removal."""
    return (
        _compose_start_lock.namespace_owner_database(project_name),
        daemon_identity(),
    )


def retire_removed_owner_target(
    project_name: str,
    project_dir: Path,
    removed: list[str],
    recorded: tuple[dict | None, str | None] | None,
) -> None:
    """Retire only the target observed before a volume removal on this daemon."""
    if recorded is None:
        return
    database, daemon = recorded
    _compose_start_lock.retire_namespace_database(
        project_name,
        project_dir,
        removed_volumes=removed,
        expected_database=database,
        expected_daemon=daemon,
        bound=True,
        lock_held=True,
    )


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
