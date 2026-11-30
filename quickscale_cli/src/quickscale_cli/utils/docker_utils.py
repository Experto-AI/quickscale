"""Docker interaction utilities for QuickScale CLI."""

from dataclasses import dataclass
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from . import _compose_volumes
from ._compose_identity import (
    COMPOSE_CONFIG_DIGEST_ENV_VAR as COMPOSE_CONFIG_DIGEST_ENV_VAR,
    COMPOSE_IDENTITY_REFUSAL as COMPOSE_IDENTITY_REFUSAL,
    COMPOSE_PROJECT_ENV_VAR as COMPOSE_PROJECT_ENV_VAR,
    VERIFY_COMPOSE_PROJECT_ENV_VAR as VERIFY_COMPOSE_PROJECT_ENV_VAR,
    ComposeIdentity as ComposeIdentity,
    ComposeIdentityUnavailableError as ComposeIdentityUnavailableError,
    ComposeServiceIdentity as ComposeServiceIdentity,
    ComposeVolumeIdentity as ComposeVolumeIdentity,
    DockerComposePluginRequiredError as DockerComposePluginRequiredError,
    backend_host_port as backend_host_port,
    effective_backend_port as effective_backend_port,
    expected_compose_config_digest as expected_compose_config_digest,
    compose_project_name as compose_project_name,
    compose_project_present as compose_project_present,
    get_compose_project_name as get_compose_project_name,
    get_docker_compose_command as get_docker_compose_command,
    get_port_from_env as get_port_from_env,
    require_expected_compose_config_digest as require_expected_compose_config_digest,
    resolve_compose_identity as resolve_compose_identity,
    teardown_compose_environment as teardown_compose_environment,
    verifier_compose_project_name as verifier_compose_project_name,
)
from ._compose_media_owner import resolve_launch_media_owner
from ._compose_volumes import (
    VolumeRemovalUncertain as VolumeRemovalUncertain,
    compose_down as compose_down,
    list_project_volumes as list_project_volumes,
)


class BackendImageIdentityError(ValueError):
    """Raised when the inputs for the development backend image are invalid."""


class DockerContainerStatusError(RuntimeError):
    """Raised when Docker cannot provide one valid container status result."""


@dataclass(frozen=True, slots=True)
class ContainerStatus:
    """Structured state returned for one exact-name Docker container query."""

    state: Literal["absent", "created", "running", "exited"]
    exit_code: int | None = None
    display_status: str | None = None

    def __post_init__(self) -> None:
        if self.state not in {"absent", "created", "running", "exited"}:
            raise ValueError(f"unknown container state: {self.state!r}")
        if self.state == "exited" and not isinstance(self.exit_code, int):
            raise ValueError("exited container status requires an integer exit code")
        if self.state != "exited" and self.exit_code is not None:
            raise ValueError("only exited container status may have an exit code")


@dataclass(frozen=True)
class BackendImageIdentity:
    """The stable development backend image contract.

    ``manifest`` is retained for diagnostics and tests.  The Docker tag uses
    the complete SHA-256 digest rather than a truncated prefix so two distinct
    manifests cannot silently address the same local image.
    """

    reference: str
    digest: str
    manifest: bytes

    @property
    def image_reference(self) -> str:
        """Backward-compatible descriptive name for :attr:`reference`."""
        return self.reference


IMAGE_REFERENCE_ENV_VAR = "QS_BACKEND_IMAGE"
IMAGE_DIGEST_ENV_VAR = "QS_BACKEND_IMAGE_DIGEST"
RESOURCE_PREFIX_ENV_VAR = "QS_RESOURCE_PREFIX"
GENERATED_RESOURCE_PREFIX_ENV_VAR = "_QS_GENERATED_RESOURCE_PREFIX"
_IMAGE_CONTRACT_VERSION = b"quickscale-backend-image-v1"
_MISSING_LOCK_MARKER = b"<missing-poetry-lock>"
_DEFAULT_BUILD_ARGS = {"INSTALL_DEV": "true"}
_RESOURCE_PREFIX_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}\Z")


def _read_required_bytes(path: Path, label: str) -> bytes:
    """Read a required identity input without normalising its bytes."""
    try:
        return path.read_bytes()
    except OSError as error:
        raise BackendImageIdentityError(
            f"Unable to read required backend image input {label}: {path}"
        ) from error


def _read_project_metadata(path: Path, label: str) -> dict:
    """Read and validate one TOML metadata file."""
    raw = _read_required_bytes(path, label)
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise BackendImageIdentityError(
            f"Malformed backend image input {label}: {path}"
        ) from error
    if not isinstance(data, dict):
        raise BackendImageIdentityError(
            f"Malformed backend image input {label}: {path}"
        )
    return data


def _metadata_value(data: dict, field: str, label: str) -> str:
    """Return a non-empty package metadata value from PEP 621 or Poetry."""
    project = data.get("project")
    poetry = (
        data.get("tool", {}).get("poetry")
        if isinstance(data.get("tool"), dict)
        else None
    )
    value = project.get(field) if isinstance(project, dict) else None
    if value is None and isinstance(poetry, dict):
        value = poetry.get(field)
    if not isinstance(value, str) or not value:
        raise BackendImageIdentityError(
            f"Missing or invalid {field} in embedded package metadata: {label}"
        )
    return value


def _python_constraint(data: dict, path: Path) -> str:
    """Extract the generated project's authoritative Python constraint."""
    project = data.get("project")
    value = project.get("requires-python") if isinstance(project, dict) else None
    if value is None:
        poetry = (
            data.get("tool", {}).get("poetry")
            if isinstance(data.get("tool"), dict)
            else None
        )
        dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
        value = dependencies.get("python") if isinstance(dependencies, dict) else None
    if not isinstance(value, str) or not value:
        raise BackendImageIdentityError(
            f"Missing or invalid generated Python constraint: {path}"
        )
    return value


def _frame_field(name: str, value: bytes) -> bytes:
    """Frame one manifest field with explicit UTF-8 name/value lengths."""
    name_bytes = name.encode("ascii")
    return (
        len(name_bytes).to_bytes(4, "big")
        + name_bytes
        + len(value).to_bytes(8, "big")
        + value
    )


def _frame_named_pairs(pairs: list[tuple[str, str]], label: str) -> bytes:
    """Frame ordered name/value records without delimiter ambiguity."""
    return b"".join(
        _frame_field(
            label,
            _frame_field("name", name.encode("utf-8"))
            + _frame_field("version", value.encode("utf-8")),
        )
        for name, value in pairs
    )


def validate_resource_prefix(prefix: str) -> str:
    """Validate and return a Docker-safe resource prefix."""
    if (
        not isinstance(prefix, str)
        or _RESOURCE_PREFIX_PATTERN.fullmatch(prefix) is None
    ):
        raise ValueError(
            "QS_RESOURCE_PREFIX must start with a lowercase ASCII letter or "
            "digit and contain only lowercase letters, digits, '_' or '-'"
        )
    return prefix


def get_resource_prefix(
    project_path: Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> str:
    """Return the validated explicit resource prefix or ordinary project name."""
    source_environment = os.environ if environment is None else environment
    configured = source_environment.get(RESOURCE_PREFIX_ENV_VAR)
    if configured is not None:
        return validate_resource_prefix(configured)
    path = project_path if project_path is not None else Path.cwd()
    return validate_resource_prefix(compose_project_name(path))


def _embedded_module_versions(modules_root: Path) -> list[tuple[str, str]]:
    """Return sorted embedded package name/version pairs for the manifest."""
    if not modules_root.exists():
        return []
    if not modules_root.is_dir():
        raise BackendImageIdentityError(
            f"Embedded modules path is not a directory: {modules_root}"
        )
    try:
        module_paths = sorted(path for path in modules_root.iterdir() if path.is_dir())
    except OSError as error:
        raise BackendImageIdentityError(
            f"Unable to inspect embedded modules: {modules_root}"
        ) from error

    modules: list[tuple[str, str]] = []
    for module_path in module_paths:
        metadata_path = module_path / "pyproject.toml"
        if not metadata_path.exists():
            raise BackendImageIdentityError(
                f"Missing embedded package metadata: {metadata_path}"
            )
        metadata = _read_project_metadata(metadata_path, f"module {module_path.name}")
        modules.append(
            (
                _metadata_value(metadata, "name", module_path.name),
                _metadata_value(metadata, "version", module_path.name),
            )
        )
    return modules


def _validated_build_args(
    build_args: Mapping[str, str] | None,
) -> dict[str, str]:
    """Return manifest build arguments after strict string validation."""
    selected_args = dict(_DEFAULT_BUILD_ARGS if build_args is None else build_args)
    invalid = any(
        not isinstance(name, str) or not name or not isinstance(value, str)
        for name, value in selected_args.items()
    )
    if invalid:
        raise BackendImageIdentityError(
            "Backend image build arguments must be non-empty strings"
        )
    return selected_args


def build_backend_image_identity(
    project_path: Path | None = None,
    *,
    build_args: Mapping[str, str] | None = None,
) -> BackendImageIdentity:
    """Build the deterministic full-digest backend image identity.

    The project path is used only to locate generated files.  It is never
    included in the manifest, which makes identical generated inputs produce
    the same reference in different directories.
    """
    root = (project_path or Path.cwd()).resolve()
    dockerfile_path = root / "Dockerfile"
    pyproject_path = root / "pyproject.toml"
    dockerfile = _read_required_bytes(dockerfile_path, "Dockerfile")
    pyproject_content = _read_required_bytes(pyproject_path, "generated pyproject.toml")
    pyproject = _read_project_metadata(pyproject_path, "generated pyproject.toml")
    python_constraint = _python_constraint(pyproject, pyproject_path)

    lock_path = root / "poetry.lock"
    lock = (
        _MISSING_LOCK_MARKER
        if not lock_path.exists()
        else _read_required_bytes(lock_path, "poetry.lock")
    )

    modules = _embedded_module_versions(root / "modules")
    selected_args = _validated_build_args(build_args)

    fields = [
        ("contract", _IMAGE_CONTRACT_VERSION),
        ("dockerfile", dockerfile),
        ("pyproject", pyproject_content),
        ("python-constraint", python_constraint.encode("utf-8")),
        ("poetry-lock", lock),
        (
            "embedded-modules",
            _frame_named_pairs(sorted(modules), "module"),
        ),
        (
            "build-args",
            _frame_named_pairs(sorted(selected_args.items()), "arg"),
        ),
    ]
    manifest = b"".join(_frame_field(name, value) for name, value in fields)
    digest = hashlib.sha256(manifest).hexdigest()
    return BackendImageIdentity(
        reference=f"quickscale-backend:sha256-{digest}",
        digest=digest,
        manifest=manifest,
    )


# Descriptive alias used by callers that treat the digest as a calculation.
calculate_backend_image_identity = build_backend_image_identity


def build_backend_child_environment(
    identity: BackendImageIdentity,
    *,
    base_environment: Mapping[str, str] | None = None,
    project_path: Path | None = None,
) -> dict[str, str]:
    """Return a copied child environment containing P1 Compose values.

    The CLI injects the checkout-derived resource prefix unless the caller
    supplied an explicit one.  The same environment is used for the volume
    census, the child ``up`` invocation and teardown, so the effective physical
    volume and container names are identical across those consumers.
    """
    environment = dict(os.environ if base_environment is None else base_environment)
    environment[IMAGE_REFERENCE_ENV_VAR] = identity.reference
    environment[IMAGE_DIGEST_ENV_VAR] = identity.digest
    environment[RESOURCE_PREFIX_ENV_VAR] = get_resource_prefix(
        project_path,
        environment=environment,
    )
    return environment


def build_backend_compose_environment(
    project_path: Path | None = None,
    *,
    base_environment: Mapping[str, str] | None = None,
    require_image_identity: bool = True,
) -> dict[str, str]:
    """Return the Compose environment the CLI will use for this project.

    The apply preflight, the child ``up`` invocation, teardown and the
    post-start commands all consume this one environment so they resolve the
    same project, containers, ports and volumes.  Raises
    ``BackendImageIdentityError`` or ``ValueError`` when an identity input is
    invalid; callers report those before any Docker mutation.

    ``require_image_identity=False`` supplies only the values that address the
    effective Compose project.  Teardown and inspection commands (``down``,
    ``logs`` and ``ps``) use it so an unreadable Dockerfile, lockfile or
    embedded module manifest cannot block them; they never build an image.
    """
    root = project_path or Path.cwd()
    environment = dict(os.environ if base_environment is None else base_environment)
    if not ((root / "Dockerfile").exists() or (root / "docker-compose.yml").exists()):
        return environment
    if not require_image_identity:
        environment[RESOURCE_PREFIX_ENV_VAR] = get_resource_prefix(
            root,
            environment=environment,
        )
        return environment
    # Validate the image inputs before asking Compose for a model: callers
    # with unreadable inputs must refuse before any subprocess runs.
    build_backend_image_identity(root, build_args=_DEFAULT_BUILD_ARGS)
    try:
        docker_uid, docker_gid = resolve_launch_media_owner(
            root,
            environment=environment,
        )
    except ValueError as error:
        raise BackendImageIdentityError(str(error)) from error
    environment["_QS_BACKEND_MEDIA_OWNER"] = f"{docker_uid}:{docker_gid}"
    identity = build_backend_image_identity(
        root,
        build_args={
            **_DEFAULT_BUILD_ARGS,
            "DOCKER_UID": docker_uid,
            "DOCKER_GID": docker_gid,
        },
    )
    return build_backend_child_environment(
        identity,
        base_environment=environment,
        project_path=root,
    )


def is_interactive() -> bool:
    """Check if running in an interactive terminal (has TTY)."""
    return sys.stdout.isatty() and sys.stdin.isatty()


def is_docker_running() -> bool:
    """Check if Docker daemon is running."""
    try:
        subprocess.run(["docker", "info"], capture_output=True, check=True, timeout=5)  # noqa: S607 - PATH-resolved executable by design
        return True
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return False


def find_docker_compose() -> Path | None:
    """Locate docker-compose.yml in current directory."""
    compose_file = Path("docker-compose.yml")
    return compose_file if compose_file.exists() else None


def _parse_container_status(container_name: str, output: str) -> ContainerStatus:
    """Parse one exact-name Docker status row into the structured contract."""
    rows = output.splitlines()
    if len(rows) != 1:
        raise DockerContainerStatusError(
            f"Docker status query for {container_name!r} returned {len(rows)} rows; "
            "expected exactly one result"
        )

    fields = rows[0].split("\t")
    if len(fields) != 3 or fields[0] != container_name:
        raise DockerContainerStatusError(
            f"Docker status query for {container_name!r} returned malformed output: "
            f"{rows[0]!r}"
        )

    state = fields[1].lower()
    display_status = fields[2]
    if state not in {"created", "running", "exited"}:
        raise DockerContainerStatusError(
            f"Docker status query for {container_name!r} returned unknown state "
            f"{fields[1]!r}"
        )
    if state == "exited":
        match = re.fullmatch(r"Exited \((-?\d+)\)(?: .*)?", display_status)
        if match is None:
            raise DockerContainerStatusError(
                f"Docker status query for {container_name!r} returned malformed "
                f"exited status: {display_status!r}"
            )
        return ContainerStatus(
            state="exited",
            exit_code=int(match.group(1)),
            display_status=display_status,
        )
    if state == "created":
        return ContainerStatus(state="created", display_status=display_status)
    return ContainerStatus(state="running", display_status=display_status)


def get_container_status(container_name: str) -> ContainerStatus:
    """Get one exact-name container's structured state.

    Empty output is the only successful ``absent`` result. Docker invocation
    failures and ambiguous or malformed output raise instead of masquerading as
    an absent container.
    """
    try:
        result = subprocess.run(  # noqa: S603 - caller-supplied argv, shell never enabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "ps",
                "-a",
                "--filter",
                f"name=^/{re.escape(container_name)}$",
                "--format",
                "{{.Names}}\t{{.State}}\t{{.Status}}",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        output = result.stdout.strip()
        if not output:
            return ContainerStatus(state="absent")
        return _parse_container_status(container_name, output)
    except (subprocess.SubprocessError, FileNotFoundError) as error:
        raise DockerContainerStatusError(
            f"Docker status query failed for container {container_name!r}: {error}"
        ) from error


def exec_in_container(
    container_name: str, command: list[str], interactive: bool = False
) -> int:
    """Execute command in a container."""
    cmd = ["docker", "exec"]
    if interactive:
        cmd.append("-it")
    cmd.append(container_name)
    cmd.extend(command)

    try:
        result = subprocess.run(cmd)  # noqa: S603 - caller-supplied argv, shell never enabled
        return result.returncode
    except subprocess.SubprocessError:
        return 1


def get_running_containers() -> list[str]:
    """Get list of running QuickScale containers."""
    try:
        result = subprocess.run(
            ["docker", "ps", "--format", "{{.Names}}"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        containers = [c for c in result.stdout.strip().split("\n") if c]
        return containers
    except subprocess.SubprocessError, subprocess.TimeoutExpired:
        return []


def running_compose_service_containers(
    project_name: str,
    service: str,
) -> list[str] | None:
    """Return running container names for exactly one Compose project service.

    The Compose project and service labels are the ownership proof.  A
    same-named container from another checkout's project, a container for
    another service, and a one-off ``compose run`` container are never
    returned.  ``None`` means Docker could not answer, which callers must
    treat as an unproven lookup rather than an empty result.
    """
    if not project_name or not service:
        return []
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell never enabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "ps",
                "--filter",
                f"label=com.docker.compose.project={project_name}",
                "--filter",
                f"label=com.docker.compose.service={service}",
                "--filter",
                "label=com.docker.compose.oneoff=False",
                "--format",
                "{{.Names}}",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return None
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def container_compose_ownership(
    container_name: str,
) -> tuple[str, str] | None:
    """Return one exact container's Compose project and service labels.

    One-off ``compose run`` containers are excluded, so they can never stand
    in for a persistent service.  ``None`` means the container is absent,
    ambiguous, unlabelled, a one-off, or Docker could not answer.  A caller
    must not treat a name-only match as ownership.  JSON inspection keeps
    label values exact, including surrounding whitespace.
    """
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell never enabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "inspect",
                "--type",
                "container",
                container_name,
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return None
    if result.returncode != 0:
        return None
    try:
        payload = json.loads(result.stdout)
    except TypeError, json.JSONDecodeError:
        return None
    if not isinstance(payload, list) or len(payload) != 1:
        return None
    entry = payload[0]
    if not isinstance(entry, dict):
        return None
    config = entry.get("Config")
    labels = config.get("Labels") if isinstance(config, dict) else None
    if not isinstance(labels, dict):
        return None
    project = labels.get("com.docker.compose.project")
    service = labels.get("com.docker.compose.service")
    oneoff = labels.get("com.docker.compose.oneoff")
    if oneoff != "False":
        return None
    if not isinstance(project, str) or not project:
        return None
    if not isinstance(service, str) or not service:
        return None
    return project, service


def is_port_available(port: int, host: str = "0.0.0.0") -> bool:  # noqa: S104 - default host for a local port probe
    """Check if a port is available for binding.

    This is more accurate than checking for listening processes because it
    actually attempts to bind to the port, which is what Docker will do.

    Args:
        port: Port number to check
        host: Host address (default: 0.0.0.0 to match Docker behavior)

    Returns:
        True if port is available, False if already in use
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    try:
        sock.bind((host, port))
        sock.close()
        return True
    except OSError:
        # Port is already in use
        sock.close()
        return False


def _publishes_host_port(ports: str, port: int) -> bool:
    """Return whether one ``docker ps`` Ports cell publishes *port* on the host."""
    for binding in ports.split(", "):
        if "->" not in binding:
            continue
        host_side = binding.split("->", 1)[0]
        if host_side.rpartition(":")[2] == str(port):
            return True
    return False


def port_published_by_compose_project(
    port: int,
    project_name: str,
    *,
    timeout: float = 5.0,
) -> bool:
    """Return whether *project_name*'s running container publishes *port*.

    Only a running container whose Compose project label equals
    *project_name* proves that the upcoming Compose invocation owns the port.
    A QuickScale resource-scope label is not Compose ownership and never
    authorizes a different project's container.  Invocation failures,
    timeouts, malformed output and every other project's containers report
    ``False``, so the caller keeps its explicit conflict refusal instead of
    silently starting a duplicate.
    """
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell never enabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "ps",
                "--filter",
                f"publish={port}",
                "--format",
                ('{{.Names}}\t{{.Label "com.docker.compose.project"}}\t{{.Ports}}'),
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=timeout,
        )
    except subprocess.SubprocessError, FileNotFoundError:
        return False

    rows = result.stdout.splitlines()
    if not rows:
        return False
    owned = False
    for row in rows:
        fields = row.split("\t")
        if len(fields) != 3 or not fields[0]:
            return False
        _name, compose_project, ports = fields
        if compose_project == project_name and _publishes_host_port(ports, port):
            owned = True
    return owned


def wait_for_port_release(
    port: int, timeout: float = 5.0, interval: float = 0.2
) -> bool:
    """Wait for a port to become available.

    Docker's proxy process may take a few seconds to fully release ports
    after containers are stopped, especially on slower systems.

    Args:
        port: Port number to wait for
        timeout: Maximum time to wait in seconds (default: 5.0 for docker-proxy cleanup)
        interval: Time between checks in seconds

    Returns:
        True if port became available, False if timeout
    """
    elapsed = 0.0
    while elapsed < timeout:
        if is_port_available(port):
            return True
        time.sleep(interval)
        elapsed += interval
    return False


# ---------------------------------------------------------------------------
# Stale Compose volume detection
# ---------------------------------------------------------------------------
# Compose prefixes every named volume with its effective project name.  A
# freshly generated project that resolves to a previously-used project name
# therefore silently reattaches to the old database, and Django then fails
# with an opaque ``InconsistentMigrationHistory`` because the leftover schema
# predates the modules embedded this time.  The effective name may come from
# ``-p``, ``COMPOSE_PROJECT_NAME``, the project ``.env``, a top-level
# ``name:`` or the directory, so cleanup always asks Compose and never
# guesses from the directory alone.


def find_stale_project_volumes(
    project_path: Path,
    *,
    identity: ComposeIdentity | None = None,
) -> list[tuple[str, str]] | None:
    """Return pre-existing volumes owned by this project's Compose namespace.

    Each result is an exact ``(logical key, physical name)`` pair from the
    effective model.  A physical name declared ``external`` by any entry is
    never eligible, and an unreadable identity or Docker query returns
    ``None`` so cleanup refuses instead of treating a failed census as empty.
    An explicit identity stands on its own, including a ``COMPOSE_FILE``
    project without a local ``docker-compose.yml``.  The effective model
    covers Compose's active profile set; an external alias declared only by
    a disabled profile is outside this census.
    """
    if identity is None:
        if not compose_project_present(project_path):
            return []
        resolved = resolve_compose_identity(project_path)
    else:
        resolved = identity
    if resolved is None:
        return None

    external_names = {
        volume.name for volume in resolved.volumes.values() if volume.external
    }
    eligible = {
        logical_key: volume.name
        for logical_key, volume in resolved.volumes.items()
        if not volume.external and volume.name not in external_names
    }
    return _compose_volumes.list_project_volumes(resolved.project_name, eligible)


def remove_volumes(
    project_name: str,
    pairs: list[tuple[str, str]],
) -> tuple[list[str], list[str]]:
    """Remove volumes whose exact project, key and physical name still match.

    Raises :class:`VolumeRemovalUncertain` when Docker did not confirm a
    removal outcome, so the caller keeps its settlement evidence.
    """
    return _compose_volumes.remove_volumes(project_name, pairs)
