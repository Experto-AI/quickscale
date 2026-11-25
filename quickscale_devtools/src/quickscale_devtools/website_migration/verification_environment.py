"""Verification-environment parity and Compose identity for website migration.

The verification environment carries the recipient project's declared CI and
runtime-role entries. The verification Compose project is tool-owned: every run
gets a unique project name, and its effective container and volume identities
are resolved from Compose's own ``config`` output so startup, inspection and
cleanup all use the same frozen model. This package is intentionally decoupled
from ``quickscale_cli``, so the resolver asks Compose for that model rather than
importing the CLI's Docker helpers; Compose remains the single owner of its
name, service and volume precedence.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
import uuid


from .constants import (
    RECIPIENT_SERVICES_COMPOSE_CONFIG_TIMEOUT_SECONDS,
    RECIPIENT_SERVICES_COMPOSE_PROJECT_PREFIX,
    RECIPIENT_SERVICES_VOLUME_TIMEOUT_SECONDS,
)


_VERIFICATION_COMPOSE_PROJECT_PATTERN = re.compile(
    rf"{re.escape(RECIPIENT_SERVICES_COMPOSE_PROJECT_PREFIX)}[0-9a-f]{{32}}\Z"
)

COMPOSE_PROJECT_LABEL = "com.docker.compose.project"
_COMPOSE_VOLUME_LABEL = "com.docker.compose.volume"

_AMBIENT_COMPOSE_SELECTORS = (
    "COMPOSE_PROJECT_NAME",
    "COMPOSE_FILE",
    "COMPOSE_PROFILES",
    "COMPOSE_ENV_FILES",
    "COMPOSE_REMOVE_ORPHANS",
)


@dataclass(frozen=True, slots=True)
class VerificationComposeService:
    """One service exactly as the verification Compose model resolves it."""

    name: str
    container_name: str | None
    mounts: tuple[Mapping[str, object], ...] = ()
    depends_on: tuple[str, ...] = ()
    volumes_from: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class VerificationComposeVolume:
    """One top-level volume exactly as the verification Compose model resolves it."""

    key: str
    physical_name: str
    external: bool = False
    driver: str | None = None
    driver_options: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class VerificationComposeIdentity:
    """The run-owned Compose project and the model it resolves to."""

    project_name: str
    project_dir: Path
    environment: Mapping[str, str]
    services: Mapping[str, VerificationComposeService]
    volumes: Mapping[str, VerificationComposeVolume]
    config_json: str

    def container_name(self, service: str) -> str | None:
        """Return the resolved container name for *service*, if declared."""
        resolved = self.services.get(service)
        return resolved.container_name if resolved is not None else None


def verification_compose_project_name() -> str:
    """Return a new, unique, tool-owned Compose project name for one run."""
    return f"{RECIPIENT_SERVICES_COMPOSE_PROJECT_PREFIX}{uuid.uuid4().hex}"


def _validate_verification_compose_project_name(project_name: str) -> str:
    """Refuse a project name this tool did not mint."""
    if _VERIFICATION_COMPOSE_PROJECT_PATTERN.fullmatch(project_name) is None:
        raise ValueError(
            f"Verification Compose project name {project_name!r} is not tool-owned."
        )
    return project_name


def verification_compose_environment(environment: Mapping[str, str]) -> dict[str, str]:
    """Return a child environment with ambient Compose selectors removed.

    The verification lifecycle supplies its own project name, Compose files and
    working directory. Removing an inherited selector keeps a caller's
    ``COMPOSE_PROJECT_NAME`` or ``COMPOSE_FILE`` from changing the namespace or
    model this run starts and later tears down.
    """
    child = dict(environment)
    for name in _AMBIENT_COMPOSE_SELECTORS:
        child.pop(name, None)
    return child


def verification_teardown_environment(environment: Mapping[str, str]) -> dict[str, str]:
    """Return the child environment for a frozen-model lifecycle call.

    The model is replayed on stdin, so the project ``.env`` is disabled and
    every ambient selector is removed; a failed replay cannot fall back to a
    name-only teardown derived from the caller's environment.
    """
    child = verification_compose_environment(environment)
    child["COMPOSE_DISABLE_ENV_FILE"] = "1"
    return child


def _compose_config_failure(project_name: str, detail: str) -> ValueError:
    """Return the refusal for an unresolvable verification Compose model."""
    return ValueError(
        f"Could not resolve the verification Compose project {project_name}: {detail}"
    )


def _run_compose_config(
    project_dir: Path,
    project_name: str,
    compose_arguments: tuple[str, ...],
    environment: Mapping[str, str],
) -> dict[str, object]:
    """Ask Compose for the effective JSON model of the run-owned project."""
    command = [
        "docker",
        "compose",
        "--project-name",
        project_name,
        *compose_arguments,
        "config",
        "--format",
        "json",
    ]
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            command,
            cwd=project_dir,
            env=dict(environment),
            capture_output=True,
            text=True,
            check=False,
            timeout=RECIPIENT_SERVICES_COMPOSE_CONFIG_TIMEOUT_SECONDS,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise _compose_config_failure(project_name, str(exc)) from exc
    if result.returncode != 0:
        detail = " ".join((result.stderr or result.stdout).split())
        raise _compose_config_failure(
            project_name,
            f"`docker compose config` failed with exit code "
            f"{result.returncode}: {detail or '(no output)'}",
        )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise _compose_config_failure(
            project_name, f"`docker compose config` did not return JSON: {exc}"
        ) from exc
    if not isinstance(payload, dict):
        raise _compose_config_failure(
            project_name, "`docker compose config` did not return a mapping."
        )
    if payload.get("name") != project_name:
        raise _compose_config_failure(
            project_name,
            f"Compose resolved project name {payload.get('name')!r}, not the "
            f"run-owned name {project_name!r}.",
        )
    return payload


def _parse_compose_service(
    service_name: str, payload: object
) -> VerificationComposeService:
    """Return one validated service from Compose's config output."""
    if not isinstance(service_name, str) or not isinstance(payload, Mapping):
        raise ValueError("`docker compose config` returned a malformed service.")
    container_name = payload.get("container_name")
    if container_name is not None and (
        not isinstance(container_name, str) or not container_name
    ):
        raise ValueError(
            f"Service {service_name!r} declares a malformed container_name."
        )
    raw_mounts = payload.get("volumes", [])
    if not isinstance(raw_mounts, list):
        raise ValueError(f"Service {service_name!r} declares malformed volumes.")
    mounts: list[Mapping[str, object]] = []
    for mount in raw_mounts:
        if not isinstance(mount, Mapping):
            raise ValueError(f"Service {service_name!r} declares a malformed mount.")
        mounts.append(mount)
    raw_depends_on = payload.get("depends_on", {})
    if isinstance(raw_depends_on, Mapping):
        depends_on = tuple(name for name in raw_depends_on if isinstance(name, str))
    elif isinstance(raw_depends_on, list):
        if not all(isinstance(name, str) for name in raw_depends_on):
            raise ValueError(
                f"Service {service_name!r} declares malformed dependencies."
            )
        depends_on = tuple(raw_depends_on)
    else:
        raise ValueError(
            f"Service {service_name!r} declares a malformed depends_on value."
        )
    raw_volumes_from = payload.get("volumes_from", [])
    if not isinstance(raw_volumes_from, list) or not all(
        isinstance(entry, str) for entry in raw_volumes_from
    ):
        raise ValueError(
            f"Service {service_name!r} declares malformed volumes_from entries."
        )
    return VerificationComposeService(
        name=service_name,
        container_name=container_name,
        mounts=tuple(mounts),
        depends_on=depends_on,
        volumes_from=tuple(raw_volumes_from),
    )


def _parse_compose_volume(
    volume_key: object, payload: object, project_name: str
) -> VerificationComposeVolume:
    """Return one validated top-level volume from Compose's config output."""
    if not isinstance(volume_key, str) or not volume_key:
        raise ValueError("`docker compose config` returned a malformed volume key.")
    if payload is None:
        payload = {}
    if not isinstance(payload, Mapping):
        raise ValueError(
            f"Volume {volume_key!r} has a malformed effective declaration."
        )
    configured_name = payload.get("name")
    physical_name = (
        configured_name
        if isinstance(configured_name, str) and configured_name
        else f"{project_name}_{volume_key}"
    )
    driver = payload.get("driver")
    if driver is not None and not isinstance(driver, str):
        raise ValueError(f"Volume {volume_key!r} declares a malformed driver.")
    raw_options = payload.get("driver_opts", {})
    if raw_options is None:
        raw_options = {}
    if not isinstance(raw_options, Mapping):
        raise ValueError(f"Volume {volume_key!r} declares malformed driver options.")
    driver_options: list[tuple[str, str]] = []
    for option_name, option_value in raw_options.items():
        if not isinstance(option_name, str) or not isinstance(
            option_value, (str, int, float, bool)
        ):
            raise ValueError(
                f"Volume {volume_key!r} declares a malformed driver option."
            )
        driver_options.append((option_name, str(option_value)))
    return VerificationComposeVolume(
        key=volume_key,
        physical_name=physical_name,
        external=bool(payload.get("external")),
        driver=driver,
        driver_options=tuple(sorted(driver_options)),
    )


def _parse_compose_services(
    raw_services: object,
) -> dict[str, VerificationComposeService]:
    """Return every validated service from Compose's config output."""
    if not isinstance(raw_services, Mapping):
        raise ValueError("`docker compose config` returned no services mapping.")
    return {
        service_name: _parse_compose_service(service_name, service_payload)
        for service_name, service_payload in raw_services.items()
    }


def _parse_compose_volumes(
    raw_volumes: object, project_name: str
) -> dict[str, VerificationComposeVolume]:
    """Return every validated top-level volume from Compose's config output."""
    if not isinstance(raw_volumes, Mapping):
        raise ValueError(
            "`docker compose config` returned a malformed volumes mapping."
        )
    return {
        volume_key: _parse_compose_volume(volume_key, volume_payload, project_name)
        for volume_key, volume_payload in raw_volumes.items()
    }


def _freeze_compose_model(payload: dict[str, object]) -> str:
    """Return a replayable model that keeps the inspected composition fixed.

    ``docker compose config`` records the active profile on each selected
    service but omits the inactive ones. Removing the profile markers preserves
    the checked service set, and optional dependencies on omitted services are
    dropped so the frozen model remains valid. A required dependency on an
    omitted service is refused instead of producing a model Compose rejects.
    """
    services = payload.get("services")
    if not isinstance(services, Mapping):
        raise ValueError("`docker compose config` returned no services mapping.")
    active = {name for name in services if isinstance(name, str)}
    for service in services.values():
        if not isinstance(service, dict):
            raise ValueError("`docker compose config` returned a malformed service.")
        service.pop("profiles", None)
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
                    raise ValueError(
                        "The verification Compose model requires the omitted "
                        f"service {dependency!r}; refusing a non-replayable model."
                    )
                del depends_on[dependency]
        elif isinstance(depends_on, list):
            for dependency in depends_on:
                if dependency not in active:
                    raise ValueError(
                        "The verification Compose model requires the omitted "
                        f"service {dependency!r}; refusing a non-replayable model."
                    )
    return json.dumps(payload)


def _validate_service_mounts(
    service: VerificationComposeService,
    volumes: Mapping[str, VerificationComposeVolume],
    physical_names: set[str],
    resolved_project_dir: Path,
) -> None:
    """Refuse a service mount that can reach storage outside the run."""
    if service.volumes_from:
        raise ValueError(
            f"Verification service {service.name!r} inherits mounts through "
            f"volumes_from {list(service.volumes_from)!r}; refusing storage this "
            "run cannot prove it owns."
        )
    for mount in service.mounts:
        mount_type = mount.get("type")
        source = mount.get("source")
        if mount_type == "volume":
            if not isinstance(source, str) or (
                source not in volumes and source not in physical_names
            ):
                raise ValueError(
                    f"Verification service {service.name!r} mount {source!r} "
                    "is not a project-scoped volume of the run-owned model."
                )
            continue
        if mount_type == "bind":
            if not isinstance(source, str) or not source:
                raise ValueError(
                    f"Verification service {service.name!r} declares a malformed bind."
                )
            if not Path(source).resolve().is_relative_to(resolved_project_dir):
                raise ValueError(
                    f"Verification service {service.name!r} bind {source!r} is "
                    "outside the recipient; refusing a shared path."
                )
            continue
        if mount_type == "tmpfs":
            continue
        raise ValueError(
            f"Verification service {service.name!r} declares unsupported mount "
            f"type {mount_type!r}; refusing unproven storage."
        )


def _validate_verification_isolation(
    project_name: str,
    project_dir: Path,
    services: Mapping[str, VerificationComposeService],
    volumes: Mapping[str, VerificationComposeVolume],
) -> None:
    """Refuse shared storage this run cannot own or clean up.

    The verification database and every service Compose can start with it may
    use only project-scoped named volumes and bind mounts inside the recipient.
    An external, fixed-name or driver-backed volume, or a bind outside the
    recipient, could belong to another checkout or deployment; starting the
    database on it would write into foreign data before any cleanup check
    could run.
    """
    physical_names: set[str] = set()
    for volume in volumes.values():
        if volume.external:
            raise ValueError(
                f"Verification project {project_name} declares external volume "
                f"{volume.key!r}; refusing shared storage."
            )
        if not volume.physical_name.startswith(f"{project_name}_"):
            raise ValueError(
                f"Verification project {project_name} volume {volume.key!r} "
                f"resolves to the fixed name {volume.physical_name!r}; refusing "
                "a storage name this run cannot own."
            )
        if volume.driver not in (None, "local"):
            raise ValueError(
                f"Verification project {project_name} volume {volume.key!r} uses "
                f"driver {volume.driver!r}; refusing unproven storage backing."
            )
        if volume.driver_options:
            raise ValueError(
                f"Verification project {project_name} volume {volume.key!r} "
                "declares driver options that can bind external storage; refusing "
                "storage this run cannot own."
            )
        physical_names.add(volume.physical_name)

    database = services.get("db")
    if database is None:
        raise ValueError(f"Verification project {project_name} declares no db service.")
    if database.container_name is None:
        raise ValueError(
            "The recipient's db service declares no resolved container name; "
            "verification cannot prove which container it owns."
        )
    resolved_project_dir = project_dir.resolve()
    pending = ["db"]
    validated: set[str] = set()
    while pending:
        service_name = pending.pop()
        if service_name in validated:
            continue
        validated.add(service_name)
        service = services.get(service_name)
        if service is None:
            raise ValueError(
                f"Verification project {project_name} requires the omitted "
                f"service {service_name!r}."
            )
        _validate_service_mounts(service, volumes, physical_names, resolved_project_dir)
        pending.extend(
            dependency
            for dependency in service.depends_on
            if dependency not in validated
        )


def resolve_verification_compose_identity(
    project_dir: Path,
    *,
    project_name: str,
    compose_arguments: tuple[str, ...],
    environment: Mapping[str, str],
) -> VerificationComposeIdentity:
    """Return the effective identity Compose resolves for the run-owned project.

    The resolver asks Compose for its own ``config`` output under the same
    working directory, files and environment the lifecycle will use, freezes a
    replayable model, and refuses shared storage before any container starts.
    Startup, inspection and cleanup all consume this one model; any failed or
    malformed resolution raises ``ValueError`` instead of guessing a namespace.
    """
    _validate_verification_compose_project_name(project_name)
    payload = _run_compose_config(
        project_dir, project_name, compose_arguments, environment
    )
    config_json = _freeze_compose_model(payload)
    services = _parse_compose_services(payload.get("services"))
    volumes = _parse_compose_volumes(payload.get("volumes", {}), project_name)
    _validate_verification_isolation(project_name, project_dir, services, volumes)
    return VerificationComposeIdentity(
        project_name=project_name,
        project_dir=project_dir,
        environment=dict(environment),
        services=services,
        volumes=volumes,
        config_json=config_json,
    )


def _volume_ownership(
    identity: VerificationComposeIdentity, volume_name: str
) -> tuple[str | None, str | None] | None:
    """Return one volume's observed Compose project and logical labels.

    ``None`` means the volume is absent, Docker could not answer or the payload
    is malformed. A present volume returns ``None`` for a label Docker omits or
    leaves empty, so the caller can report the observed value beside the
    expected one instead of losing the physical volume. JSON inspection keeps
    label values byte-exact.
    """
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "volume",
                "inspect",
                "--format",
                "{{json .}}",
                volume_name,
            ],
            cwd=identity.project_dir,
            env=dict(identity.environment),
            capture_output=True,
            text=True,
            check=False,
            timeout=RECIPIENT_SERVICES_VOLUME_TIMEOUT_SECONDS,
        )
    except subprocess.SubprocessError, OSError:
        return None
    if result.returncode != 0:
        return None
    try:
        payload = json.loads(result.stdout)
    except TypeError, json.JSONDecodeError:
        return None
    if not isinstance(payload, dict) or payload.get("Name") != volume_name:
        return None
    labels = payload.get("Labels")
    if not isinstance(labels, dict):
        labels = {}
    project = labels.get(COMPOSE_PROJECT_LABEL)
    volume_key = labels.get(_COMPOSE_VOLUME_LABEL)
    return (
        project if isinstance(project, str) else None,
        volume_key if isinstance(volume_key, str) else None,
    )


def _project_volume_names(identity: VerificationComposeIdentity) -> list[str] | None:
    """Return the physical volume names Docker labels with this project."""
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "volume",
                "ls",
                "--filter",
                f"label={COMPOSE_PROJECT_LABEL}={identity.project_name}",
                "--format",
                "{{.Name}}",
            ],
            cwd=identity.project_dir,
            env=dict(identity.environment),
            capture_output=True,
            text=True,
            check=False,
            timeout=RECIPIENT_SERVICES_VOLUME_TIMEOUT_SECONDS,
        )
    except subprocess.SubprocessError, OSError:
        return None
    if result.returncode != 0:
        return None
    return [name for name in result.stdout.splitlines() if name]


def _volume_exists(
    identity: VerificationComposeIdentity, volume_name: str
) -> bool | None:
    """Return whether Docker lists the exact physical volume name.

    ``None`` means Docker could not answer, so the caller must refuse rather
    than treat the volume as absent. A name the daemon does not list is an
    absence; a listed name whose inspect then fails is unproven ownership.
    """
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "volume",
                "ls",
                "--filter",
                f"name={volume_name}",
                "--format",
                "{{.Name}}",
            ],
            cwd=identity.project_dir,
            env=dict(identity.environment),
            capture_output=True,
            text=True,
            check=False,
            timeout=RECIPIENT_SERVICES_VOLUME_TIMEOUT_SECONDS,
        )
    except subprocess.SubprocessError, OSError:
        return None
    if result.returncode != 0:
        return None
    return volume_name in result.stdout.splitlines()


def owned_verification_volumes(
    identity: VerificationComposeIdentity,
    *,
    explain_conflict: bool = False,
) -> list[tuple[str, str]] | None:
    """Return the (logical key, physical name) pairs this run's project owns.

    Only volumes whose project label and logical-volume label match the
    resolved model are returned. Expected physical names are checked directly
    as well, so a volume that still exists with an absent or empty project
    label cannot hide behind the label filter. ``None`` means Docker could not
    prove the ownership of a listed volume, so the caller must refuse to
    remove anything.
    """
    expected = {
        volume.key: volume.physical_name for volume in identity.volumes.values()
    }
    if not expected:
        return []
    expected_names = set(expected.values())
    names = _project_volume_names(identity)
    if names is None:
        return None
    candidates = list(names)
    for physical_name in expected.values():
        if physical_name in candidates:
            continue
        exists = _volume_exists(identity, physical_name)
        if exists is None:
            return None
        if exists:
            candidates.append(physical_name)
    pairs: list[tuple[str, str]] = []
    for name in candidates:
        ownership = _volume_ownership(identity, name)
        if ownership is None:
            return None
        project, volume_key = ownership
        if (
            project not in (None, "")
            and project != identity.project_name
            and name not in expected_names
        ):
            # An unrelated project's volume at an unrelated name is not this
            # run's to remove; a mismatch at an expected name is a conflict.
            continue
        if (
            project != identity.project_name
            or volume_key is None
            or expected.get(volume_key) != name
        ):
            # A listed volume whose project or logical label is missing, empty
            # or different from the resolved model is an ownership conflict.
            if explain_conflict:
                expected_keys = [
                    key for key, physical in expected.items() if physical == name
                ]
                raise ValueError(
                    f"Volume {name!r} has conflicting ownership labels: expected "
                    f"project={identity.project_name!r}, logical key="
                    f"{expected_keys or 'no volume with this physical name'!r}; "
                    f"observed project={project!r}, logical key={volume_key!r}"
                )
            return None
        pairs.append((volume_key, name))
    return pairs


def remove_owned_verification_volumes(
    identity: VerificationComposeIdentity,
    pairs: list[tuple[str, str]],
) -> tuple[list[str], list[str]]:
    """Remove volumes whose exact project, key and physical name still match.

    The exact physical volume is inspected immediately before each removal, so
    a volume whose ownership labels no longer match is reported failed and
    left in place. Returns removed names and failure descriptions.
    """
    removed: list[str] = []
    failed: list[str] = []
    attempted: set[str] = set()
    for volume_key, physical_name in dict.fromkeys(pairs):
        if physical_name in attempted:
            continue
        ownership = _volume_ownership(identity, physical_name)
        if ownership != (identity.project_name, volume_key):
            failed.append(
                f"{physical_name!r} expected project={identity.project_name!r}, "
                f"logical key={volume_key!r}; observed "
                f"project={ownership[0]!r}, logical key={ownership[1]!r}"
                if ownership is not None
                else f"{physical_name!r}: ownership labels unavailable"
            )
            continue
        attempted.add(physical_name)
        try:
            result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                [  # noqa: S607 - PATH-resolved executable by design
                    "docker",
                    "volume",
                    "rm",
                    physical_name,
                ],
                cwd=identity.project_dir,
                env=dict(identity.environment),
                capture_output=True,
                text=True,
                check=False,
                timeout=RECIPIENT_SERVICES_VOLUME_TIMEOUT_SECONDS,
            )
        except subprocess.SubprocessError, OSError:
            failed.append(physical_name)
            continue
        if result.returncode == 0:
            removed.append(physical_name)
        else:
            failed.append(physical_name)
    return removed, failed
