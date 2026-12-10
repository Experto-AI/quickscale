"""Recipient Docker Compose lifecycle for website-migration verification."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import socket
import subprocess
import time
from urllib.parse import quote

from .constants import (
    RECIPIENT_SERVICES_COMPOSE_DB_UP_ARGV,
    RECIPIENT_SERVICES_COMPOSE_DOWN_ARGV,
    RECIPIENT_SERVICES_CONTAINER_DATABASE_PORT,
    RECIPIENT_SERVICES_MARKER_REMOVAL_FAILURE,
    RECIPIENT_SERVICES_PREFIX_ENV,
    RECIPIENT_SERVICES_PROJECT_ENV,
    RECIPIENT_SERVICES_READY_TIMEOUT_SECONDS,
    RECIPIENT_SERVICES_STOP_TIMEOUT_SECONDS,
    RECIPIENT_SERVICES_TIMEOUT_SECONDS,
    RECIPIENT_SERVICES_VOLUME_TIMEOUT_SECONDS,
)
from .model import (
    RecipientServicesTeardown,
    VerificationCommandSpec,
    WebsiteMigrationReport,
)
from .project_environment import merge_project_verification_environment
from ._verification_cleanup import (
    inspect_container,
    owned_verification_networks,
    tail as _tail,
)
from .verification_environment import (
    VerificationComposeIdentity,
    owned_verification_volumes,
    remove_owned_verification_volumes,
    resolve_verification_compose_identity,
    verification_compose_environment,
    verification_compose_project_name,
    verification_teardown_environment,
)


@dataclass
class RecipientServicesRun:
    """One verification run's owned Compose project and resolved identity."""

    project_name: str
    environment: dict[str, str]
    override_path: Path | None = None
    identity: VerificationComposeIdentity | None = None
    resources_may_exist: bool = False
    database_started: bool = False
    start_unproven: bool = False
    database_volume_names: list[str] | None = None
    database_volume_error: str | None = None
    database_port: str | None = None


def _recipient_services_environment(
    recipient_path: Path, project_name: str
) -> dict[str, str]:
    """Return the ambient environment plus the run-owned Compose identity.

    Inherited Compose selectors are removed before the run-owned project name
    and resource prefix are exported, so a caller's ``COMPOSE_PROJECT_NAME`` or
    ``COMPOSE_FILE`` cannot select another namespace. The project's declared
    verification entries are merged in so both the Compose interpolation at
    service start and the verification commands that run the project's startup
    checks can satisfy an enabled module's vendor secret requirement and use
    the declared runtime role URL.
    """
    environment = verification_compose_environment(dict(os.environ))
    environment[RECIPIENT_SERVICES_PROJECT_ENV] = project_name
    environment[RECIPIENT_SERVICES_PREFIX_ENV] = project_name
    return merge_project_verification_environment(environment, recipient_path)


def _spec_needs_recipient_services(spec: VerificationCommandSpec) -> bool:
    """Return whether a verification command needs the recipient database up."""
    return spec.requires_recipient_database


def _reserve_free_host_ports(count: int) -> tuple[str, ...]:
    """Reserve free loopback ports for the throwaway stack's host publications."""
    sockets: list[socket.socket] = []
    try:
        ports: list[str] = []
        for _ in range(count):
            probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            probe.bind(("127.0.0.1", 0))
            sockets.append(probe)
            ports.append(str(probe.getsockname()[1]))
        return tuple(ports)
    finally:
        for probe in sockets:
            probe.close()


def _database_override_path(recipient_path: Path, project_name: str) -> Path:
    """Return this run's database publication override beside the recipient.

    The project name keeps an interrupted run's recovery marker distinct from a
    later run against the same recipient. The basename is bounded by the
    run-owned project name rather than the recipient basename, so a long
    recipient directory cannot exceed the filesystem's name limit.
    """
    return recipient_path.parent / f".{project_name}.verification.yml"


def _write_database_override(
    recipient_path: Path, project_name: str
) -> tuple[Path, str]:
    """Publish the recipient database on a reserved loopback port.

    The override replaces every database port publication the recipient
    declares, so the effective model exposes exactly this run's loopback
    binding instead of adding a second, externally reachable publication. It
    lives outside the recipient so the project's own Compose file stays
    untouched, and it exists only for the duration of one verification run. Its
    comment names the run-owned project so an interrupted run's leftover
    resources remain identifiable.
    """
    port = _reserve_free_host_ports(1)[0]
    override_path = _database_override_path(recipient_path, project_name)
    override_path.write_text(
        f"# QuickScale verification project: {project_name}\n"
        f"# Recipient: {recipient_path}\n"
        "services:\n"
        "  db:\n"
        "    ports: !override\n"
        f'      - "127.0.0.1:{port}:{RECIPIENT_SERVICES_CONTAINER_DATABASE_PORT}"\n'
    )
    return override_path, port


def _compose_file_arguments(
    recipient_path: Path, override_path: Path | None = None
) -> tuple[str, ...]:
    """Return the resolved Compose file arguments for one lifecycle call."""
    arguments: tuple[str, ...] = (
        "-f",
        str(recipient_path / "docker-compose.yml"),
    )
    if override_path is not None:
        arguments = (*arguments, "-f", str(override_path))
    return arguments


def _run_compose_command(
    argv: tuple[str, ...],
    working_dir: Path,
    environment: dict[str, str],
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    """Run one fixed-argv Docker Compose command in the recipient."""
    return subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        list(argv),
        cwd=working_dir,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


def _run_compose_model_command(
    identity: VerificationComposeIdentity,
    tail: tuple[str, ...],
    environment: dict[str, str],
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    """Run one Compose command from the frozen model on stdin.

    The model is replayed with ``-f -`` and the checked project name, so a
    later edit to the recipient's files or dotenv cannot change the resource
    set between resolution, startup and teardown.
    """
    argv = (
        "docker",
        "compose",
        "--project-name",
        identity.project_name,
        "-f",
        "-",
        *tail,
    )
    return subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        list(argv),
        cwd=identity.project_dir,
        env=verification_teardown_environment(environment),
        input=identity.config_json,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


def _run_compose_teardown(
    identity: VerificationComposeIdentity,
    environment: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    """Stop the run-owned project from its frozen Compose model."""
    return _run_compose_model_command(
        identity,
        RECIPIENT_SERVICES_COMPOSE_DOWN_ARGV,
        environment,
        RECIPIENT_SERVICES_STOP_TIMEOUT_SECONDS,
    )


def _wait_for_database_container(container: str, run: RecipientServicesRun) -> None:
    """Wait until the run-owned Compose database container reports healthy."""
    if run.identity is None:
        raise ValueError("The recipient Compose identity is unavailable.")
    inspect_argv = (
        "docker",
        "inspect",
        "--format",
        "{{.State.Health.Status}}",
        container,
    )
    deadline = time.monotonic() + RECIPIENT_SERVICES_READY_TIMEOUT_SECONDS
    last_detail = ""
    while True:
        try:
            probe = _run_compose_command(
                inspect_argv, run.identity.project_dir, run.environment, 30
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            last_detail = str(exc)
        else:
            state = probe.stdout.strip()
            if probe.returncode == 0 and state == "healthy":
                return
            if probe.returncode == 0 and state == "unhealthy":
                raise ValueError(
                    f"the recipient database container {container} reported an "
                    "unhealthy state."
                )
            last_detail = _tail(probe.stderr or probe.stdout)
        if time.monotonic() >= deadline:
            raise ValueError(
                f"the recipient database container {container} did not become "
                f"healthy within {RECIPIENT_SERVICES_READY_TIMEOUT_SECONDS}s: "
                f"{last_detail}"
            )
        time.sleep(2)


def _inspect_container(
    run: RecipientServicesRun, container: str, inspect_format: str
) -> object:
    """Return one container inspect value as parsed JSON."""
    if run.identity is None:
        raise ValueError("The recipient Compose identity is unavailable.")
    return inspect_container(run.identity, run.environment, container, inspect_format)


def _assert_owned_container(run: RecipientServicesRun, container: str) -> None:
    """Refuse a database container Compose did not label with this run's project."""
    if run.identity is None:
        raise ValueError("The recipient Compose identity is unavailable.")
    labels = _inspect_container(run, container, "{{json .Config.Labels}}")
    if not isinstance(labels, dict):
        raise ValueError(
            f"The recipient database container {container} did not report its "
            "Compose labels."
        )
    project = labels.get("com.docker.compose.project")
    service = labels.get("com.docker.compose.service")
    if project != run.project_name or service != "db":
        raise ValueError(
            f"The recipient database container {container} is not owned by "
            f"verification project {run.project_name} "
            f"(labels: project={project!r}, service={service!r})."
        )


def _recipient_database_url(run: RecipientServicesRun) -> str:
    """Return the host URL of the run-owned recipient database service.

    The database name, user, and password come from the container's own
    environment, and the host is the reserved loopback publication this run
    resolved in the Compose model. The container's inspected publication must
    still report that exact binding, so the database-backed verification
    command connects to this run's database and never to a broader publication.
    """
    if run.identity is None:
        raise ValueError("The recipient Compose identity is unavailable.")
    if not run.database_port:
        raise ValueError(
            "The verification run has no reserved database port; refusing a "
            "database URL this run cannot verify."
        )
    container = run.identity.container_name("db")
    if container is None:
        raise ValueError(
            "The recipient's db service declares no resolved container name; "
            "verification cannot prove which container it owns."
        )
    entries: dict[str, str] = {}
    container_environment = _inspect_container(run, container, "{{json .Config.Env}}")
    if isinstance(container_environment, list):
        for entry in container_environment:
            if not isinstance(entry, str):
                continue
            name, separator, value = entry.partition("=")
            if separator:
                entries[name] = value
    ports = _inspect_container(run, container, "{{json .NetworkSettings.Ports}}")
    publications: list[dict[str, object]] = []
    if isinstance(ports, dict):
        candidate = ports.get(f"{RECIPIENT_SERVICES_CONTAINER_DATABASE_PORT}/tcp")
        if isinstance(candidate, list):
            publications = [item for item in candidate if isinstance(item, dict)]
    database = entries.get("POSTGRES_DB")
    user = entries.get("POSTGRES_USER")
    if not database or not user or not publications:
        raise ValueError(
            f"The recipient database container {container} does not publish a "
            f"database on a host port with the Compose service credentials."
        )
    if len(publications) != 1:
        raise ValueError(
            f"The recipient database container {container} publishes "
            f"{len(publications)} database ports; expected the single reserved "
            f"loopback binding 127.0.0.1:{run.database_port}."
        )
    publication = publications[0]
    host = publication.get("HostIp")
    host_port = publication.get("HostPort")
    if host != "127.0.0.1" or host_port != run.database_port:
        raise ValueError(
            f"The recipient database container {container} publishes "
            f"{host!r}:{host_port!r}; expected the reserved loopback binding "
            f"'127.0.0.1':{run.database_port!r}."
        )
    credentials = quote(user, safe="")
    password = entries.get("POSTGRES_PASSWORD")
    if password:
        credentials += f":{quote(password, safe='')}"
    return f"postgresql://{credentials}@127.0.0.1:{run.database_port}/{database}"


def _new_recipient_services_run(report: WebsiteMigrationReport) -> RecipientServicesRun:
    """Create the run-owned Compose project the verification stack will start."""
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")
    project_name = verification_compose_project_name()
    return RecipientServicesRun(
        project_name=project_name,
        environment=_recipient_services_environment(
            report.recipient.path, project_name
        ),
    )


def _start_recipient_services(
    report: WebsiteMigrationReport, run: RecipientServicesRun
) -> str:
    """Start the run-owned Compose database service with a host-published port.

    The project's generated production image compiles the frontend sources in
    its build, and those sources are pre-port manual work, so the migration
    verification runs in the recipient's own Poetry environment against the
    Compose database service instead of a backend container. The database
    starts from a clean state under a unique tool-owned project and must report
    healthy and carry that project's Compose labels; failures raise
    ``ValueError`` so the workflow fails closed instead of running the
    database-backed verification against nothing or another checkout's stack.
    """
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")
    recipient_path = report.recipient.path
    override_path, port = _write_database_override(recipient_path, run.project_name)
    run.override_path = override_path
    run.database_port = port

    # Resolve the effective model once, before any container starts. The same
    # model supplies the container names, volume identities, reserved loopback
    # publication and frozen teardown config for the rest of this run.
    run.identity = resolve_verification_compose_identity(
        recipient_path,
        project_name=run.project_name,
        compose_arguments=_compose_file_arguments(recipient_path, override_path),
        environment=run.environment,
        database_port=port,
    )
    db_container = run.identity.container_name("db")
    if db_container is None:
        raise ValueError(
            "The recipient's db service declares no resolved container name; "
            "verification cannot prove container ownership."
        )

    run.resources_may_exist = True
    try:
        db_result = _run_compose_model_command(
            run.identity,
            RECIPIENT_SERVICES_COMPOSE_DB_UP_ARGV,
            run.environment,
            RECIPIENT_SERVICES_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        run.start_unproven = True
        raise ValueError(
            f"`docker compose up -d db` timed out after "
            f"{RECIPIENT_SERVICES_TIMEOUT_SECONDS}s in {recipient_path}."
        ) from exc
    except FileNotFoundError as exc:
        # A missing executable is a confirmed process-creation failure.
        run.resources_may_exist = False
        raise ValueError(
            f"Docker Compose is required to verify the recipient's database-backed "
            f"commands: {exc}"
        ) from exc
    except OSError as exc:
        # Any other I/O error may follow process creation; keep conservative
        # teardown because the child may already have created resources.
        run.start_unproven = True
        raise ValueError(
            f"Docker Compose failed while starting the recipient's database-backed "
            f"commands: {exc}"
        ) from exc
    if db_result.returncode != 0:
        run.start_unproven = True
        detail = _tail(db_result.stderr) or _tail(db_result.stdout) or "(no output)"
        raise ValueError(
            f"`docker compose up -d db` failed with exit code "
            f"{db_result.returncode} in {recipient_path}: {detail}"
        )
    run.start_unproven = True
    _assert_owned_container(run, db_container)
    run.database_started = True
    run.start_unproven = False
    run.database_volume_names, run.database_volume_error = _anonymous_database_volumes(
        run
    )
    _wait_for_database_container(db_container, run)
    return (
        f"Started the recipient Docker Compose database service under "
        f"verification project {run.project_name} (container {db_container}, "
        f"host port {port}) for the database-backed verification commands."
    )


_KNOWN_MOUNT_TYPES = frozenset({"volume", "bind", "tmpfs"})


@dataclass(frozen=True)
class _DockerTeardown:
    """Result of stopping the model and censusing what it left behind."""

    detail_parts: tuple[str, ...] = ()
    networks_retained: tuple[str, ...] = ()
    volumes_retained: tuple[str, ...] = ()
    cleanup_failed: bool = False
    ownership_unproven: bool = False
    preserved_container: bool = False

    @property
    def may_remain(self) -> bool:
        """Return whether a Docker resource may remain after the teardown."""
        return bool(
            self.networks_retained
            or self.volumes_retained
            or self.cleanup_failed
            or self.ownership_unproven
        )


def _anonymous_database_volumes(
    run: RecipientServicesRun,
) -> tuple[list[str], str | None]:
    """Return image volume names mounted in the run-owned db container.

    The container's mount table is the ownership evidence; a malformed or
    failed inspection is unproven.
    """
    if run.identity is None:
        return [], "the recipient Compose identity is unavailable"
    container = run.identity.container_name("db")
    if container is None:
        return [], "the recipient db service declares no resolved container name"
    try:
        mounts = _inspect_container(run, container, "{{json .Mounts}}")
    except ValueError as exc:
        return [], f"Docker could not inspect the database container's mounts: {exc}"
    if not isinstance(mounts, list):
        return [], "Docker returned malformed database container mounts"
    expected = {volume.physical_name for volume in run.identity.volumes.values()}
    names: list[str] = []
    seen: set[str] = set()
    for mount in mounts:
        if not isinstance(mount, dict):
            return [], "Docker returned a malformed database container mount"
        mount_type = mount.get("Type")
        if not isinstance(mount_type, str) or mount_type not in _KNOWN_MOUNT_TYPES:
            return [], "Docker returned a database mount without a recognized type"
        if mount_type != "volume":
            continue
        name = mount.get("Name")
        if not isinstance(name, str) or not name:
            return [], "Docker returned a database volume mount without a name"
        if name not in expected and name not in seen:
            seen.add(name)
            names.append(name)
    return names, None


def _remove_run_anonymous_volumes(
    run: RecipientServicesRun, names: list[str]
) -> tuple[list[str], list[str]]:
    """Remove image-declared database volumes the run's own container mounted."""
    if run.identity is None:
        return [], list(names)
    removed: list[str] = []
    failed: list[str] = []
    for name in names:
        try:
            result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                [  # noqa: S607 - PATH-resolved executable by design
                    "docker",
                    "volume",
                    "rm",
                    name,
                ],
                cwd=run.identity.project_dir,
                env=dict(run.environment),
                capture_output=True,
                text=True,
                check=False,
                timeout=RECIPIENT_SERVICES_VOLUME_TIMEOUT_SECONDS,
            )
        except subprocess.SubprocessError, OSError:
            failed.append(name)
            continue
        (removed if result.returncode == 0 else failed).append(name)
    return removed, failed


def _container_absent(detail: str) -> bool:
    """Return whether an inspect error says the container does not exist."""
    lowered = detail.lower()
    return "no such object" in lowered or "no such container" in lowered


def _partial_start_volume_evidence(
    run: RecipientServicesRun,
) -> tuple[list[str], str | None]:
    """Return image volume names from a container Compose may have created.

    Only a container whose Compose labels prove this run owns it is inspected;
    absence is not an error, but an unreadable or foreign container is unproven.
    """
    if run.identity is None:
        return [], None
    container = run.identity.container_name("db")
    if container is None:
        return [], None
    try:
        labels = _inspect_container(run, container, "{{json .Config.Labels}}")
    except ValueError as exc:
        if _container_absent(str(exc)):
            return [], None
        return [], f"Docker could not inspect the database container's labels: {exc}"
    if not isinstance(labels, dict):
        return [], "Docker returned malformed database container labels"
    if (
        labels.get("com.docker.compose.project") != run.project_name
        or labels.get("com.docker.compose.service") != "db"
    ):
        return [], (
            f"the database container {container} is not owned by verification "
            f"project {run.project_name}"
        )
    return _anonymous_database_volumes(run)


def _retained_networks(
    identity: VerificationComposeIdentity, detail_parts: list[str]
) -> tuple[tuple[str, ...], bool]:
    """Census the run-owned networks and append their disposition."""
    network_names = owned_verification_networks(identity)
    if network_names is None:
        detail_parts.append(
            "Docker could not prove the run-owned network cleanup; "
            "left the verification project's networks in place"
        )
        return (), True
    if network_names:
        detail_parts.append(
            f"{len(network_names)} run-owned network(s) remained after "
            "`docker compose down` and were left in place: " + ", ".join(network_names)
        )
        return tuple(network_names), False
    return (), False


def _retained_named_volumes(
    identity: VerificationComposeIdentity,
    detail_parts: list[str],
    retained_volumes: list[str],
) -> bool:
    """Remove the model-labelled volumes and append their disposition."""
    try:
        pairs = owned_verification_volumes(identity, explain_conflict=True)
    except ValueError as exc:
        pairs = None
        retained_volumes.append(str(exc))
        detail_parts.append(f"{exc}; left the verification project's volumes in place")
    if pairs is None:
        if retained_volumes:
            return False
        detail_parts.append(
            "Docker could not prove the run-owned volume ownership; "
            "left the verification project's volumes in place"
        )
        return True
    _removed, failed = remove_owned_verification_volumes(identity, pairs)
    if failed:
        retained_volumes.extend(failed)
        detail_parts.append(
            f"{len(failed)} verification project volume(s) could not be "
            "proven run-owned and were left in place: " + ", ".join(failed)
        )
    return False


def _remove_anonymous_volumes(
    run: RecipientServicesRun,
    names: list[str],
    detail_parts: list[str],
    retained_volumes: list[str],
) -> None:
    """Remove image-declared volumes after a successful teardown."""
    if not names:
        return
    removed, failed = _remove_run_anonymous_volumes(run, names)
    if removed:
        detail_parts.append(
            f"removed {len(removed)} image-declared database volume(s): "
            + ", ".join(removed)
        )
    if failed:
        retained_volumes.extend(failed)
        detail_parts.append(
            f"{len(failed)} image-declared database volume(s) could not be "
            "removed and were left in place: " + ", ".join(failed)
        )


def _teardown_docker_resources(
    run: RecipientServicesRun, identity: VerificationComposeIdentity
) -> _DockerTeardown:
    """Stop the run-owned project and census the resources it left behind."""
    detail_parts: list[str] = []
    retained_volumes: list[str] = []
    anonymous_volumes: list[str] = []
    ownership_unproven = False
    if run.database_started:
        anonymous_volumes = run.database_volume_names or []
        evidence_error = run.database_volume_error
    elif run.start_unproven:
        anonymous_volumes, evidence_error = _partial_start_volume_evidence(run)
    else:
        evidence_error = None
    if evidence_error is not None:
        ownership_unproven = True
        detail_parts.append(
            f"{evidence_error}; refusing to claim complete volume cleanup"
        )
        container = identity.container_name("db") or "<unresolved>"
        detail_parts.append(
            "left the run-owned project and its database container "
            f"{container} in place for inspection because the container's "
            "volume ownership could not be proven"
        )
        return _DockerTeardown(
            detail_parts=tuple(detail_parts),
            ownership_unproven=True,
            preserved_container=True,
        )
    try:
        result = _run_compose_teardown(identity, run.environment)
    except subprocess.TimeoutExpired:
        detail_parts.append(
            f"`docker compose down` timed out after "
            f"{RECIPIENT_SERVICES_STOP_TIMEOUT_SECONDS}s"
        )
        cleanup_failed = True
    except OSError as exc:
        detail_parts.append(f"Docker Compose is unavailable: {exc}")
        cleanup_failed = True
    else:
        if result.returncode != 0:
            detail_parts.append(
                f"`docker compose down` failed with exit code "
                f"{result.returncode}: "
                f"{_tail(result.stderr) or _tail(result.stdout) or '(no output)'}"
            )
            cleanup_failed = True
        else:
            networks_retained, network_unproven = _retained_networks(
                identity, detail_parts
            )
            volume_unproven = _retained_named_volumes(
                identity, detail_parts, retained_volumes
            )
            _remove_anonymous_volumes(
                run, anonymous_volumes, detail_parts, retained_volumes
            )
            return _DockerTeardown(
                detail_parts=tuple(detail_parts),
                networks_retained=networks_retained,
                volumes_retained=tuple(retained_volumes),
                ownership_unproven=(
                    ownership_unproven or network_unproven or volume_unproven
                ),
            )
    if anonymous_volumes:
        retained_volumes.extend(anonymous_volumes)
        detail_parts.append(
            f"{len(anonymous_volumes)} image-declared database volume(s) may "
            "remain because `docker compose down` did not complete: "
            + ", ".join(anonymous_volumes)
        )
    return _DockerTeardown(
        detail_parts=tuple(detail_parts),
        volumes_retained=tuple(retained_volumes),
        cleanup_failed=cleanup_failed,
        ownership_unproven=ownership_unproven,
    )


def _stop_recipient_services(run: RecipientServicesRun) -> RecipientServicesTeardown:
    """Stop the run-owned services and report exactly what cleanup left behind.

    A run-owned network that remains keeps the marker so a later recovery can
    identify the run. Volumes are removed one by one only while their project
    and logical-volume labels still match the resolved model; an unreadable,
    absent or changed label leaves the volume in place and is reported with its
    expected and observed values. Image-declared volumes the run-owned database
    container mounted carry no Compose project label, so they are removed from
    that container's own mount evidence instead. The structured outcome selects
    the report's pending action without parsing detail text.
    """
    if run.identity is not None and run.resources_may_exist:
        docker = _teardown_docker_resources(run, run.identity)
    else:
        docker = _DockerTeardown()
    model_volume_names: tuple[str, ...] = ()
    if run.identity is not None:
        model_volume_names = tuple(
            sorted(volume.physical_name for volume in run.identity.volumes.values())
        )
    detail_parts = list(docker.detail_parts)
    marker_path: str | None = None
    marker_removal_failed = False
    if run.override_path is not None:
        if docker.may_remain:
            marker_path = str(run.override_path)
            detail_parts.append(
                f"the database port override remains at {run.override_path}"
            )
        else:
            try:
                run.override_path.unlink(missing_ok=True)
            except OSError as exc:
                marker_removal_failed = True
                marker_path = str(run.override_path)
                outcome = (
                    "Docker cleanup completed; "
                    if run.resources_may_exist
                    else "no Docker resource was started; "
                )
                detail_parts.append(
                    f"{RECIPIENT_SERVICES_MARKER_REMOVAL_FAILURE} at "
                    f"{run.override_path}: {outcome}{exc}"
                )
            run.override_path = None
    return RecipientServicesTeardown(
        resources_may_exist=run.resources_may_exist,
        detail="; ".join(detail_parts),
        networks_retained=docker.networks_retained,
        volumes_retained=docker.volumes_retained,
        docker_cleanup_failed=docker.cleanup_failed,
        ownership_unproven=docker.ownership_unproven,
        preserved_container=docker.preserved_container,
        model_volume_names=model_volume_names,
        marker_path=marker_path,
        marker_removal_failed=marker_removal_failed,
    )
