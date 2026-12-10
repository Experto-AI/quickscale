"""Effective Docker Compose identity for the QuickScale CLI.

Compose owns the precedence for ``-p``/``--project-name``,
``COMPOSE_PROJECT_NAME``, the project ``.env``, ``COMPOSE_FILE``, a top-level
``name:`` and the normalized project directory.  This module asks Compose for
its effective ``config`` instead of reimplementing that precedence, and returns
the project name, resolved service container names, published host ports and
effective volume definitions.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


COMPOSE_PROJECT_ENV_VAR = "COMPOSE_PROJECT_NAME"
COMPOSE_FILE_ENV_VAR = "COMPOSE_FILE"
VERIFY_COMPOSE_PROJECT_ENV_VAR = "QS_VERIFY_COMPOSE_PROJECT"
COMPOSE_CONFIG_DIGEST_ENV_VAR = "_QS_COMPOSE_CONFIG_DIGEST"


class DockerComposePluginRequiredError(RuntimeError):
    """Raised when the Docker Compose v2 plugin is unavailable."""


_VERIFY_COMPOSE_PROJECT_PATTERN = re.compile(r"qs-sa117b-[0-9a-f]{32}\Z")
COMPOSE_IDENTITY_REFUSAL = (
    "Could not resolve the project's effective Compose configuration. "
    "Run 'docker compose config' in the project directory, fix the reported "
    "error, and retry."
)


@dataclass(frozen=True, slots=True)
class ComposeServiceIdentity:
    """One service exactly as Compose resolves it for a project directory."""

    name: str
    container_name: str | None
    host_ports: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ComposeVolumeIdentity:
    """One top-level volume exactly as Compose resolves it."""

    name: str
    external: bool = False


@dataclass(frozen=True, slots=True)
class ComposeIdentity:
    """The identity Compose resolves for a project directory.

    Compose owns the precedence for its flags, environment, interpolation and
    service names.  Asking Compose for its effective configuration keeps this
    module from reimplementing that precedence.
    """

    project_name: str
    project_dir: Path
    services: Mapping[str, ComposeServiceIdentity]
    volumes: Mapping[str, ComposeVolumeIdentity] = field(default_factory=dict)
    config_digest: str = ""
    config_json: str = ""

    def container_name(self, service: str) -> str | None:
        """Return the resolved container name for *service*, if declared."""
        resolved = self.services.get(service)
        return resolved.container_name if resolved is not None else None

    def host_ports(self, service: str) -> tuple[int, ...]:
        """Return the published host ports for *service*."""
        resolved = self.services.get(service)
        return resolved.host_ports if resolved is not None else ()


def get_docker_compose_command() -> list[str]:
    """Get the Docker Compose v2 command."""
    try:
        subprocess.run(  # noqa: S603 - fixed argv list, shell never enabled
            ["docker", "compose", "version"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            check=True,
            timeout=2,
        )
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ) as error:
        raise DockerComposePluginRequiredError(
            "Docker Compose v2 is required. Install or update Docker so the "
            "'docker compose' command is available."
        ) from error

    return ["docker", "compose"]


def compose_project_name(project_path: Path) -> str:
    """Return the Compose project name Compose derives from *project_path*.

    Mirrors Compose's normalization: lowercase, remove every character outside
    ``[a-z0-9_-]``, and drop leading separators.  Docker Compose removes an
    invalid character instead of replacing it, so ``my.project`` becomes
    ``myproject`` and not ``my_project``.
    """
    resolved_name: object = project_path.resolve().name
    # Keep this helper friendly to callers that provide a lightweight Path
    # double; real Path objects always take the resolved branch.
    if not isinstance(resolved_name, str):
        resolved_name = project_path.name
    normalized = re.sub(r"[^a-z0-9_-]", "", resolved_name.lower())
    return normalized.lstrip("_-")


def get_compose_project_name(
    project_path: Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> str:
    """Return the Compose project name Compose itself would use here.

    ``COMPOSE_PROJECT_NAME`` overrides the directory-derived name.  A
    verifier-owned ``--project-name`` is not an environment value; the caller
    that builds the Compose command supplies that identity separately.
    """
    source_environment = os.environ if environment is None else environment
    configured = source_environment.get(COMPOSE_PROJECT_ENV_VAR)
    if configured:
        return configured
    path = project_path if project_path is not None else Path.cwd()
    return compose_project_name(path)


def verifier_compose_project_name(
    environment: Mapping[str, str] | None = None,
) -> str | None:
    """Return the verifier-owned Compose project marker when it is exact."""
    source_environment = os.environ if environment is None else environment
    marker = source_environment.get(VERIFY_COMPOSE_PROJECT_ENV_VAR)
    if marker is None or _VERIFY_COMPOSE_PROJECT_PATTERN.fullmatch(marker) is None:
        return None
    return marker


def compose_project_present(
    project_path: Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> bool:
    """Return whether this directory can supply a Compose project to inspect."""
    root = project_path if project_path is not None else Path.cwd()
    if (root / "docker-compose.yml").is_file():
        return True
    source_environment = os.environ if environment is None else environment
    return bool(source_environment.get(COMPOSE_FILE_ENV_VAR))


def _compose_service_identity(
    service_name: str,
    payload: object,
) -> ComposeServiceIdentity | None:
    """Return one service's resolved identity from Compose's config output."""
    if not isinstance(payload, Mapping):
        return None
    container = payload.get("container_name")
    container_name = container if isinstance(container, str) and container else None
    host_ports: list[int] = []
    raw_ports = payload.get("ports")
    if isinstance(raw_ports, list):
        for entry in raw_ports:
            if not isinstance(entry, Mapping):
                continue
            published = entry.get("published")
            if isinstance(published, bool):
                continue
            if isinstance(published, int):
                published_port = published
            elif isinstance(published, str) and published.isdigit():
                published_port = int(published)
            else:
                continue
            # Compose reports a requested dynamic host port as 0.  That is not
            # a fixed publication, so it takes no part in a probe or wait and
            # must not mask a later fixed entry.
            if published_port > 0:
                host_ports.append(published_port)
    return ComposeServiceIdentity(service_name, container_name, tuple(host_ports))


def _compose_volume_identities(
    project_name: str,
    payload: object,
) -> dict[str, ComposeVolumeIdentity]:
    """Return every top-level volume Compose's effective model declares."""
    if not isinstance(payload, Mapping):
        return {}
    raw_volumes = payload.get("volumes")
    if not isinstance(raw_volumes, Mapping):
        return {}

    volumes: dict[str, ComposeVolumeIdentity] = {}
    for volume_name, volume_payload in raw_volumes.items():
        if not isinstance(volume_name, str):
            continue
        physical_name = f"{project_name}_{volume_name}"
        external = False
        if isinstance(volume_payload, Mapping):
            configured = volume_payload.get("name")
            if isinstance(configured, str) and configured:
                physical_name = configured
            external = bool(volume_payload.get("external"))
        volumes[volume_name] = ComposeVolumeIdentity(physical_name, external)
    return volumes


def _drop_inactive_dependencies(
    services: Mapping,
    active: set[str],
) -> bool | None:
    """Remove optional dependencies on services the frozen model omits.

    A disabled profile omits its service from the active model while an active
    service may still declare an optional ``depends_on`` entry for it.  Kept
    as-is, Compose rejects that snapshot as an undefined dependency.  ``True``
    means something was removed, ``False`` means nothing needed removal, and
    ``None`` means a required dependency on an omitted service was found — not
    a model the census could have resolved, so callers keep the raw text.
    """
    stripped = False
    for service in services.values():
        if not isinstance(service, dict):
            continue
        depends_on = service.get("depends_on")
        if isinstance(depends_on, dict):
            for dependency in list(depends_on):
                if dependency in active:
                    continue
                detail = depends_on[dependency]
                required = (
                    detail.get("required", True)
                    if isinstance(detail, Mapping)
                    else True
                )
                if required:
                    return None
                del depends_on[dependency]
                stripped = True
        elif isinstance(depends_on, list):
            for dependency in depends_on:
                if dependency not in active:
                    return None
    return stripped


def _frozen_config_text(payload: Mapping, raw: str) -> str:
    """Return a launchable model that keeps the inspected composition fixed.

    ``docker compose config`` records the active profile on each selected
    service but omits the inactive ones.  Removing the profile markers
    preserves the checked service set, and optional dependencies on omitted
    services are dropped so the snapshot remains valid.  ``null`` environment
    or build-argument entries stay as Compose's explicit-unset form; the
    launch disables the project ``.env`` so a later edit cannot fill them.
    """
    services = payload.get("services")
    if not isinstance(services, Mapping):
        return raw
    active = {name for name in services if isinstance(name, str)}
    stripped = False
    for service in services.values():
        if not isinstance(service, dict):
            continue
        if "profiles" in service:
            service.pop("profiles", None)
            stripped = True
    dependencies_stripped = _drop_inactive_dependencies(services, active)
    if dependencies_stripped is None:
        # An unexpected required dependency on an omitted service: keep the
        # raw model rather than emitting a snapshot Compose would reject for a
        # reason the census did not see.
        return raw
    return json.dumps(payload) if stripped or dependencies_stripped else raw


class ComposeIdentityUnavailableError(RuntimeError):
    """Raised when a project's effective Compose configuration is unreadable."""


DISCARD_DOCKER_RECOVERY = "--discard-recovery starts a fresh apply; it undoes nothing."
DOCKER_RECOVERY_GUIDANCE = f"Reconcile prior effects first. {DISCARD_DOCKER_RECOVERY}"
PENDING_OPERATION_GUIDANCE = (
    "Confirm earlier Docker operations in this Compose namespace have settled "
    "and follow the Docker workflow guide's pending-operation procedure before "
    "any manual change."
)
COMPOSE_CONFIG_DIGEST_REFUSAL = (
    f"Compose inputs changed after the volume check. {DOCKER_RECOVERY_GUIDANCE}"
)


def teardown_compose_environment(
    environment: Mapping[str, str] | None,
) -> dict[str, str]:
    """Return the child environment for a frozen-model teardown.

    The model is replayed on stdin and the checked project name is passed with
    ``--project-name``.  Disabling the default dotenv and removing every
    ambient selector keeps a failed model load from falling back to a
    name-only project derived from the caller's environment.
    """
    child = dict(os.environ if environment is None else environment)
    child["COMPOSE_DISABLE_ENV_FILE"] = "1"
    for name in (
        "COMPOSE_PROJECT_NAME",
        "COMPOSE_FILE",
        "COMPOSE_PROFILES",
        "COMPOSE_ENV_FILES",
        "COMPOSE_REMOVE_ORPHANS",
    ):
        child.pop(name, None)
    return child


def expected_compose_config_digest(
    environment: Mapping[str, str] | None = None,
) -> str | None:
    """Return the Compose digest an apply handoff requires this process to honor.

    The apply parent exports the digest of the effective model its volume
    census inspected.  A nested CLI process that inherits it must address the
    same model instead of resolving whatever the inputs have become since.
    """
    source_environment = os.environ if environment is None else environment
    configured = source_environment.get(COMPOSE_CONFIG_DIGEST_ENV_VAR)
    return configured or None


def require_expected_compose_config_digest(
    identity: ComposeIdentity | None,
    *,
    environment: Mapping[str, str] | None = None,
) -> None:
    """Refuse when the effective model is not the one the apply census inspected."""
    expected = expected_compose_config_digest(environment)
    if expected is None:
        return
    if identity is None or identity.config_digest != expected:
        raise ComposeIdentityUnavailableError(COMPOSE_CONFIG_DIGEST_REFUSAL)


def backend_host_port(identity: ComposeIdentity | None) -> int | None:
    """Return the backend's fixed published host port, or ``None``.

    ``None`` means either no identity was resolved or the effective model
    publishes no fixed backend host port (for example a bare container port
    that Docker assigns).  Callers use it to skip a port probe or wait that
    would otherwise invent the documented fallback port.
    """
    if identity is None:
        return None
    resolved_ports = identity.host_ports("backend")
    return resolved_ports[0] if resolved_ports else None


def effective_backend_port(
    identity: ComposeIdentity | None,
    *,
    environment: Mapping[str, str] | None = None,
) -> int:
    """Return Compose's resolved backend port or the documented fallback.

    A resolved identity supplies the exact fixed published port, including the
    project ``.env``.  Only when Compose resolves no fixed backend publication
    does the fallback use ``PORT`` from *environment* and then the
    Compose-aligned default (8000).  A present but non-numeric fallback is a
    configuration error and raises ``ValueError``.
    """
    resolved = backend_host_port(identity)
    if resolved is not None:
        return resolved

    source_environment = os.environ if environment is None else environment
    port_str = source_environment.get("PORT", "8000")
    try:
        return int(port_str)
    except (TypeError, ValueError) as error:
        raise ValueError(
            f"PORT environment variable must be an integer, got {port_str!r}"
        ) from error


def get_port_from_env(
    project_path: Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
    strict: bool = False,
) -> int:
    """Return the backend host port Compose resolves for this project.

    Compose evaluates ``.env``, the process environment and the Compose file
    together, so the published backend port is the value its next invocation
    will bind.  ``strict`` refuses to guess when a Compose project is present
    but cannot be resolved; otherwise the documented fallback applies.
    """
    identity = resolve_compose_identity(project_path, environment=environment)
    if identity is not None:
        resolved_ports = identity.host_ports("backend")
        if resolved_ports:
            return resolved_ports[0]

    if strict and compose_project_present(project_path, environment=environment):
        raise ComposeIdentityUnavailableError(COMPOSE_IDENTITY_REFUSAL)
    return effective_backend_port(None, environment=environment)


def resolve_compose_identity(
    project_path: Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> ComposeIdentity | None:
    """Return the identity Compose resolves for *project_path*, or ``None``.

    The resolver runs Compose with the same working directory and environment
    as the QuickScale command it serves, so a ``COMPOSE_FILE`` override, the
    project ``.env``, ``COMPOSE_PROJECT_NAME`` and the verifier-owned
    ``--project-name`` resolve exactly as the upcoming invocation will.  Any
    unreadable or failing invocation returns ``None`` so callers fail closed
    instead of guessing a namespace.
    """
    root = (project_path or Path.cwd()).resolve()
    source_environment = dict(os.environ if environment is None else environment)
    if not compose_project_present(root, environment=source_environment):
        return None

    command = ["docker", "compose"]
    project_name = verifier_compose_project_name(source_environment)
    if project_name is not None:
        command.extend(["--project-name", project_name])
    command.extend(["config", "--format", "json"])

    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell never enabled
            command,  # noqa: S607 - PATH-resolved executable by design
            cwd=root,
            env=source_environment,
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
    except OSError, subprocess.SubprocessError:
        return None
    try:
        payload = json.loads(result.stdout)
    except TypeError, json.JSONDecodeError:
        return None
    if not isinstance(payload, Mapping):
        return None

    resolved_name = payload.get("name")
    if not isinstance(resolved_name, str) or not resolved_name:
        return None
    raw_services = payload.get("services")
    if not isinstance(raw_services, Mapping):
        return None

    services: dict[str, ComposeServiceIdentity] = {}
    for service_name, service_payload in raw_services.items():
        if not isinstance(service_name, str):
            continue
        service_identity = _compose_service_identity(service_name, service_payload)
        if service_identity is not None:
            services[service_name] = service_identity
    return ComposeIdentity(
        resolved_name,
        root,
        services,
        _compose_volume_identities(resolved_name, payload),
        hashlib.sha256(result.stdout.encode("utf-8")).hexdigest(),
        _frozen_config_text(payload, result.stdout),
    )
