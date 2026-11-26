"""Live Docker target evidence for verified apply retries.

A Docker-enabled ``quickscale apply`` records the target it actually started:
the effective Compose identity, the Docker daemon identity, the exact Compose
volume identities and, once the database is reachable, the PostgreSQL
connection the migration stage will use.  A retry verifies that evidence
against the live target before it attaches a volume or runs the idempotent
migration, so a reachable daemon or a matching Compose digest alone never
authorizes a resume.

The database witness is taken through the backend's own privileged Django
connection and is bound to the effective Compose model: ``DATABASE_URL`` must
name the model's PostgreSQL service and database, the backend probe must
report the same database, user and cluster identity, and the database
container must still mount the recorded volume.

The child ``up`` and ``manage`` processes also verify the handed-off evidence.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess  # noqa: F401 - shared patch seam for container helpers
import time
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

from quickscale_core.apply import (
    DOCKER_EVIDENCE_VERSION,
    LedgerError,
    validate_docker_evidence,
)
from quickscale_cli.utils._compose_identity import (
    COMPOSE_CONFIG_DIGEST_ENV_VAR,
    ComposeIdentity,
    resolve_compose_identity,
)
from quickscale_cli.utils._docker_containers import (
    _container_id,
    _container_mounts_volume,
    _container_network_addresses,
    _deepest_mount_for_path,
    _run_docker,
    _running_service_container,
    backend_container,
)
from quickscale_cli.utils._docker_storage import database_storage_conflict
from quickscale_cli.utils.docker_utils import (
    GENERATED_RESOURCE_PREFIX_ENV_VAR,
    IMAGE_DIGEST_ENV_VAR,
    IMAGE_REFERENCE_ENV_VAR,
    RESOURCE_PREFIX_ENV_VAR,
)

#: The parent hands the verified evidence to a nested CLI through this name.
DOCKER_EVIDENCE_ENV_VAR = "_QS_DOCKER_EVIDENCE"

#: Apply's startup child sets this so standalone ``up`` keeps migrating while
#: the apply migration stage remains the only schema owner.
SKIP_STARTUP_MIGRATIONS_ENV_VAR = "_QS_SKIP_STARTUP_MIGRATIONS"

#: A first-provision apply asks the startup child to prove volume absence
#: again immediately before Compose attaches them.
FIRST_START_ENV_VAR = "_QS_FIRST_START"

#: The bounded interpolation values the parent carries to the child.
EVIDENCE_ENVIRONMENT_KEYS = (
    IMAGE_REFERENCE_ENV_VAR,
    IMAGE_DIGEST_ENV_VAR,
    RESOURCE_PREFIX_ENV_VAR,
)

_DATABASE_PROBE_TIMEOUT = 30
_DATABASE_PROBE_ATTEMPTS = 120
_DATABASE_PROBE_DELAY = 0.5
_DJANGO_DATABASE_SCRIPT = (
    "from django.db import connection\n"
    "with connection.cursor() as cursor:\n"
    "    cursor.execute('SELECT current_database()')\n"
    "    database = cursor.fetchone()[0]\n"
    "    cursor.execute('SELECT current_user')\n"
    "    user = cursor.fetchone()[0]\n"
    "    cursor.execute('SELECT system_identifier FROM pg_control_system()')\n"
    "    system_identifier = cursor.fetchone()[0]\n"
    "    cursor.execute('SELECT oid FROM pg_database WHERE datname = current_database()')\n"
    "    database_oid = cursor.fetchone()[0]\n"
    "    cursor.execute('SELECT inet_server_addr()::text')\n"
    "    server_address = cursor.fetchone()[0]\n"
    "    cursor.execute(\"SELECT current_setting('data_directory')\")\n"
    "    data_directory = cursor.fetchone()[0]\n"
    "print(f'QSDATABASE={database}')\n"
    "print(f'QSUSER={user}')\n"
    "print(f'QSSYSTEM={system_identifier}')\n"
    "print(f'QSDBOID={database_oid}')\n"
    "print(f'QSSERVER={server_address}')\n"
    "print(f'QSDATADIR={data_directory}')\n"
)


@dataclass(frozen=True, slots=True)
class EvidenceCheck:
    """Result of matching persisted evidence to the live Docker target."""

    ok: bool
    reason: str | None = None
    identity: ComposeIdentity | None = None
    environment: dict[str, str] | None = None


@dataclass(frozen=True, slots=True)
class VolumeObservation:
    """One volume inspection result, including unproven outcomes."""

    state: Literal["absent", "present", "indeterminate"]
    payload: dict[str, Any] | None = None


def is_current_evidence(evidence: object) -> bool:
    """Return whether *evidence* is a valid version-2 Docker evidence record.

    The legacy ``{fingerprint, environment}`` record stays readable so an older
    interrupted run can be discarded, but it never authorizes a retry.
    """
    try:
        validated = validate_docker_evidence(evidence)
    except LedgerError:
        return False
    return validated.get("version") == DOCKER_EVIDENCE_VERSION


def merge_evidence_environment(
    base_environment: Mapping[str, str] | None,
    evidence: Mapping[str, Any],
) -> dict[str, str]:
    """Return *base_environment* plus the interpolation values the run used."""
    environment = dict(os.environ if base_environment is None else base_environment)
    recorded = evidence.get("environment")
    if isinstance(recorded, Mapping):
        for key in EVIDENCE_ENVIRONMENT_KEYS:
            value = recorded.get(key)
            if isinstance(value, str):
                environment[key] = value
    return environment


def serialize_evidence(evidence: Mapping[str, Any]) -> str:
    """Return the bounded child-environment form of *evidence*."""
    return json.dumps(evidence, sort_keys=True, separators=(",", ":"))


def evidence_from_environment(
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any] | None:
    """Return evidence handed over by a parent CLI, or ``None``.

    Raises:
        ValueError: If the variable is present but is not a JSON object.
    """
    source = os.environ if environment is None else environment
    raw = source.get(DOCKER_EVIDENCE_ENV_VAR)
    if raw is None:
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as error:
        raise ValueError(
            f"{DOCKER_EVIDENCE_ENV_VAR} is not valid JSON: {error}"
        ) from error
    if not isinstance(parsed, dict):
        raise ValueError(f"{DOCKER_EVIDENCE_ENV_VAR} must be a JSON object")
    return parsed


def startup_migrations_skipped(
    environment: Mapping[str, str] | None = None,
) -> bool:
    """Return whether this ``up`` child must leave schema work to its parent."""
    source = os.environ if environment is None else environment
    return source.get(SKIP_STARTUP_MIGRATIONS_ENV_VAR) == "1"


def first_start_requested(
    environment: Mapping[str, str] | None = None,
) -> bool:
    """Return whether this ``up`` child must re-prove first-start ownership."""
    source = os.environ if environment is None else environment
    return source.get(FIRST_START_ENV_VAR) == "1"


def carry_census_environment(
    child_environment: dict[str, str],
    compose_environment: Mapping[str, str],
) -> None:
    """Copy the census's Compose values into a nested CLI environment."""
    for key in EVIDENCE_ENVIRONMENT_KEYS:
        value = compose_environment.get(key)
        if value is not None:
            child_environment[key] = value


def mark_generated_prefix(child_environment: dict[str, str]) -> None:
    """Mark a checkout-derived resource prefix for the child's own lookup."""
    if (
        os.environ.get(GENERATED_RESOURCE_PREFIX_ENV_VAR) == "1"
        or os.environ.get(RESOURCE_PREFIX_ENV_VAR) is None
    ):
        child_environment[GENERATED_RESOURCE_PREFIX_ENV_VAR] = "1"
    else:
        child_environment.pop(GENERATED_RESOURCE_PREFIX_ENV_VAR, None)


def pin_census_digest(
    child_environment: dict[str, str],
    fingerprint: str | None,
) -> None:
    """Hand the census digest to a child CLI without changing interpolation."""
    child_environment.pop(COMPOSE_CONFIG_DIGEST_ENV_VAR, None)
    if fingerprint is not None:
        child_environment[COMPOSE_CONFIG_DIGEST_ENV_VAR] = fingerprint


def daemon_identity() -> str | None:
    """Return the exact Docker daemon identity, or ``None`` when unproven."""
    result = _run_docker(
        ["docker", "info", "--format", "{{.ID}}"],  # noqa: S607 - PATH-resolved by design
    )
    if result is None or result.returncode != 0:
        return None
    daemon_id = result.stdout.strip()
    return daemon_id or None


def _volume_observation(volume_name: str) -> VolumeObservation:
    """Classify one volume query without treating an error as absence."""
    result = _run_docker(
        [
            "docker",
            "volume",
            "inspect",
            "--format",
            "{{json .}}",
            volume_name,
        ],
    )
    if result is None:
        return VolumeObservation("indeterminate")
    if result.returncode != 0:
        if "no such volume" in (result.stderr or "").lower():
            return VolumeObservation("absent")
        return VolumeObservation("indeterminate")
    try:
        payload = json.loads(result.stdout)
    except TypeError, json.JSONDecodeError:
        return VolumeObservation("indeterminate")
    if not isinstance(payload, dict) or payload.get("Name") != volume_name:
        return VolumeObservation("indeterminate")
    return VolumeObservation("present", payload)


def capture_volumes(
    identity: ComposeIdentity,
) -> list[dict[str, str]] | None:
    """Read driver and creation time for every exactly labelled owned volume."""
    entries: list[dict[str, str]] = []
    for key, volume in sorted(identity.volumes.items()):
        if volume.external:
            return None
        observation = _volume_observation(volume.name)
        if observation.state != "present" or observation.payload is None:
            return None
        labels = observation.payload.get("Labels")
        if not isinstance(labels, dict):
            return None
        if (
            labels.get("com.docker.compose.project") != identity.project_name
            or labels.get("com.docker.compose.volume") != key
        ):
            return None
        created_at = observation.payload.get("CreatedAt")
        driver = observation.payload.get("Driver")
        if not isinstance(created_at, str) or not created_at:
            return None
        if not isinstance(driver, str) or not driver:
            return None
        entries.append(
            {
                "key": key,
                "name": volume.name,
                "created_at": created_at,
                "driver": driver,
            }
        )
    return entries


def first_start_volume_conflict(identity: ComposeIdentity) -> str | None:
    """Require absent, non-external volumes and no incumbent Compose containers."""
    if daemon_identity() is None:
        return "the Docker daemon cannot be queried"
    for key, volume in sorted(identity.volumes.items()):
        if volume.external:
            return f"volume {volume.name!r} is external"
        observation = _volume_observation(volume.name)
        if observation.state == "present":
            return (
                f"volume {volume.name!r} (Compose key {key!r}) already exists "
                "and this apply has no evidence that it owns it"
            )
        if observation.state == "indeterminate":
            return (
                f"volume {volume.name!r} (Compose key {key!r}) could not be "
                "inspected, so its absence is unproven"
            )
    containers = _run_docker(
        [
            "docker",
            "ps",
            "--all",
            "--quiet",
            "--filter",
            f"label=com.docker.compose.project={identity.project_name}",
        ]
    )
    if containers is None or containers.returncode != 0:
        return "the Compose namespace could not be inspected"
    if containers.stdout.strip():
        return "the Compose namespace already contains containers"
    url = _database_url(identity)
    service = _postgres_service(identity, url["host"]) if url else None
    storage = _database_storage_volume(identity, service) if service else None
    if not service or not storage:
        return "the declared PostgreSQL storage target is unproved"
    return database_storage_conflict(
        identity.config_json,
        (_compose_services(identity) or {})[service],
        storage[1],
        storage[0],
    )


def _compose_services(identity: ComposeIdentity) -> dict[str, Any] | None:
    """Return the resolved model's service mapping, or ``None``."""
    try:
        payload = json.loads(identity.config_json)
    except TypeError, json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    services = payload.get("services")
    return services if isinstance(services, dict) else None


def _service_environment(
    identity: ComposeIdentity,
    service: str,
) -> dict[str, str]:
    """Return one resolved service's environment as a mapping."""
    services = _compose_services(identity)
    if services is None:
        return {}
    payload = services.get(service)
    if not isinstance(payload, dict):
        return {}
    raw = payload.get("environment")
    if isinstance(raw, dict):
        return {str(key): str(value) for key, value in raw.items() if value is not None}
    if isinstance(raw, list):
        environment: dict[str, str] = {}
        for entry in raw:
            if isinstance(entry, str) and "=" in entry:
                key, value = entry.split("=", 1)
                environment[key] = value
        return environment
    return {}


def _backend_service(identity: ComposeIdentity) -> str | None:
    """Return the Django backend service declared by the model."""
    services = _compose_services(identity)
    if services is not None and "backend" in services:
        return "backend"
    return None


def _postgres_service(
    identity: ComposeIdentity,
    host: str,
) -> str | None:
    """Return the PostgreSQL service named by *host*, or ``None``."""
    services = _compose_services(identity)
    if services is None or host not in services:
        return None
    payload = services.get(host)
    if not isinstance(payload, dict):
        return None
    image = payload.get("image")
    if not isinstance(image, str):
        return None
    if image.split(":", 1)[0].rsplit("/", 1)[-1] != "postgres":
        return None
    return host


def _database_url(identity: ComposeIdentity) -> dict[str, str] | None:
    """Return the backend's declared PostgreSQL connection, or ``None``."""
    backend = _backend_service(identity)
    if backend is None:
        return None
    environment = _service_environment(identity, backend)
    raw_url = environment.get("DATABASE_URL")
    if not raw_url:
        return None
    try:
        parsed = urlsplit(raw_url)
    except ValueError:
        return None
    if parsed.scheme not in {"postgres", "postgresql"}:
        return None
    if not parsed.hostname or not parsed.username or not parsed.path:
        return None
    database = unquote(parsed.path.lstrip("/"))
    if not database or "/" in database:
        return None
    return {
        "host": parsed.hostname,
        "database": database,
        "user": unquote(parsed.username),
    }


def _database_storage_volume(
    identity: ComposeIdentity,
    service: str,
) -> tuple[str, str] | None:
    """Return the physical volume and destination the database mounts."""
    services = _compose_services(identity)
    if services is None:
        return None
    payload = services.get(service)
    if not isinstance(payload, dict):
        return None
    mounts = payload.get("volumes")
    if not isinstance(mounts, list):
        return None
    physical: list[tuple[str, str]] = []
    for entry in mounts:
        if not isinstance(entry, dict) or entry.get("type") != "volume":
            continue
        logical_key = entry.get("source")
        target = entry.get("target")
        if not isinstance(logical_key, str) or not isinstance(target, str):
            continue
        volume = identity.volumes.get(logical_key)
        if volume is not None and target:
            physical.append((volume.name, target))
    if len(physical) != 1:
        return None
    return physical[0]


def _probe_django_database(container: str) -> dict[str, str] | None:
    """Return the live database, cluster, OID and data directory."""
    result = _run_docker(
        [
            "docker",
            "exec",
            "-e",
            "QS_RUNTIME_DB_URL=",
            "-e",
            "QS_PRIVILEGED_COMMAND=migrate",
            container,
            "python",
            "manage.py",
            "shell",
            "-c",
            _DJANGO_DATABASE_SCRIPT,
        ],
        timeout=_DATABASE_PROBE_TIMEOUT,
    )
    if result is None or result.returncode != 0:
        return None
    values: dict[str, str] = {}
    for line in result.stdout.splitlines():
        stripped = line.strip()
        for key, prefix in (
            ("database", "QSDATABASE="),
            ("user", "QSUSER="),
            ("system_identifier", "QSSYSTEM="),
            ("database_oid", "QSDBOID="),
            ("server_address", "QSSERVER="),
            ("data_directory", "QSDATADIR="),
        ):
            if stripped.startswith(prefix):
                values[key] = stripped.split("=", 1)[1]
    if set(values) != {
        "database",
        "user",
        "system_identifier",
        "database_oid",
        "server_address",
        "data_directory",
    }:
        return None
    if (
        not values["system_identifier"].isdigit()
        or not values["database_oid"].isdigit()
    ):
        return None
    if not values["server_address"] or not values["data_directory"]:
        return None
    values["server_address"] = values["server_address"].split("/", 1)[0]
    return values


def _data_directory_is_on_target(data_directory: str, target: str) -> bool:
    """Return whether PostgreSQL's data directory lives under the mount."""
    normalized_target = target.rstrip("/")
    return data_directory == normalized_target or data_directory.startswith(
        f"{normalized_target}/"
    )


def _database_observation(
    identity: ComposeIdentity,
    *,
    url: Mapping[str, str],
    service: str,
    storage_volume: str,
    storage_target: str,
) -> dict[str, str] | None:
    """Return one complete live database observation, or ``None``."""
    backend = backend_container(identity)
    database_container = _running_service_container(identity, service)
    if backend is None or database_container is None:
        return None
    backend_id = _container_id(backend)
    if backend_id is None or not _container_mounts_volume(
        database_container, storage_volume, storage_target
    ):
        return None
    probe = _probe_django_database(backend)
    if probe is None:
        return None
    deepest = _deepest_mount_for_path(database_container, probe["data_directory"])
    if probe["database"] != url["database"] or probe["user"] != url["user"]:
        return None
    if probe["server_address"] not in _container_network_addresses(database_container):
        return None
    if not _data_directory_is_on_target(probe["data_directory"], storage_target):
        return None
    if (
        deepest is None
        or deepest.get("Type") != "volume"
        or deepest.get("Name") != storage_volume
        or deepest.get("Destination") != storage_target
    ):
        return None
    return {
        "service": service,
        "container": database_container,
        "backend_container": backend,
        "backend_container_id": backend_id,
        "database": probe["database"],
        "system_identifier": probe["system_identifier"],
        "database_oid": probe["database_oid"],
        "user": probe["user"],
        "storage_volume": storage_volume,
        "storage_target": storage_target,
        "data_directory": probe["data_directory"],
    }


def capture_database(
    identity: ComposeIdentity,
    *,
    attempts: int | None = None,
) -> dict[str, str] | None:
    """Return the migration connection's PostgreSQL identity, or ``None``.

    The backend's privileged Django connection must name the model's
    PostgreSQL service and database, report the same user, database OID,
    cluster identifier and data directory, and the database container must
    still mount the recorded volume at the recorded destination with no
    nested mount shadowing it.  The probe is bounded so a slow container start
    does not wedge apply, and it never guesses a target.
    """
    url = _database_url(identity)
    if url is None:
        return None
    service = _postgres_service(identity, url["host"])
    if service is None:
        return None
    storage = _database_storage_volume(identity, service)
    if storage is None:
        return None
    storage_volume, storage_target = storage
    probe_attempts = _DATABASE_PROBE_ATTEMPTS if attempts is None else attempts
    for attempt in range(probe_attempts):
        observed = _database_observation(
            identity,
            url=url,
            service=service,
            storage_volume=storage_volume,
            storage_target=storage_target,
        )
        if observed is not None:
            return observed
        if attempt + 1 < probe_attempts:
            time.sleep(_DATABASE_PROBE_DELAY)
    return None


def build_evidence(
    identity: ComposeIdentity,
    *,
    environment: Mapping[str, str] | None,
    include_database: bool,
) -> dict[str, Any] | None:
    """Build current-format evidence for the live Docker target.

    Returns ``None`` when any component cannot be proven; a caller reports
    that refusal instead of recording partial evidence.
    """
    if not identity.config_digest:
        return None
    daemon_id = daemon_identity()
    if daemon_id is None:
        return None
    volumes = capture_volumes(identity)
    if volumes is None:
        return None
    recorded_environment = {
        key: value
        for key in EVIDENCE_ENVIRONMENT_KEYS
        if isinstance(value := (environment or {}).get(key), str)
    }
    evidence: dict[str, Any] = {
        "version": DOCKER_EVIDENCE_VERSION,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "compose": {
            "project": identity.project_name,
            "digest": identity.config_digest,
        },
        "daemon": {"id": daemon_id},
        "volumes": volumes,
        "environment": recorded_environment,
    }
    if include_database:
        database = capture_database(identity)
        if database is None:
            return None
        evidence["database"] = database
    return evidence


def _verify_compose_and_daemon(
    evidence: dict[str, Any],
    identity: ComposeIdentity,
) -> str | None:
    """Return a reason when Compose or daemon evidence no longer matches."""
    compose = evidence["compose"]
    if (
        compose["project"] != identity.project_name
        or compose["digest"] != identity.config_digest
    ):
        return "the effective Compose target changed since this apply started"
    live_daemon = daemon_identity()
    if live_daemon is None:
        return "the Docker daemon cannot be queried"
    if live_daemon != evidence["daemon"]["id"]:
        return "the Docker daemon changed since this apply started"
    return None


def _verify_volume_identities(
    evidence: dict[str, Any],
    identity: ComposeIdentity,
) -> str | None:
    """Return a reason when the recorded volume identities no longer match."""
    if any(volume.external for volume in identity.volumes.values()):
        return "an external volume is not an owned apply target"
    live_volumes = capture_volumes(identity)
    if live_volumes is None:
        return "a recorded volume is missing or owned by another target"
    fields = ("key", "name", "created_at", "driver")
    recorded = {
        tuple(volume[field] for field in fields) for volume in evidence["volumes"]
    }
    live = {tuple(volume[field] for field in fields) for volume in live_volumes}
    if live != recorded:
        return "the Compose volumes changed since this apply started"
    try:
        captured_at = datetime.fromisoformat(str(evidence["captured_at"]))
    except TypeError, ValueError:
        return "the recorded volume capture time is unreadable"
    for volume in live_volumes:
        try:
            created_at = datetime.fromisoformat(volume["created_at"])
        except ValueError:
            return "a live volume creation time is unreadable"
        if created_at.timestamp() > captured_at.timestamp() + 1:
            return "a volume was recreated after this apply recorded it"
    return None


def _verify_database(
    evidence: dict[str, Any],
    identity: ComposeIdentity,
    *,
    attempts: int | None = None,
) -> str | None:
    """Return a reason when the recorded database target no longer matches."""
    database = evidence.get("database")
    if not isinstance(database, dict):
        return "no database evidence is recorded for this apply"
    live_database = capture_database(identity, attempts=attempts)
    if live_database is None:
        return "the database target cannot be queried"
    for field in (
        "service",
        "database",
        "user",
        "system_identifier",
        "database_oid",
        "storage_volume",
        "storage_target",
        "data_directory",
        "backend_container_id",
    ):
        if live_database[field] != database[field]:
            return "the database target changed since this apply started"
    return None


def verify_evidence(
    evidence: object,
    project_path: Path,
    *,
    base_environment: Mapping[str, str] | None = None,
    require_database: bool,
    database_attempts: int | None = None,
) -> EvidenceCheck:
    """Match persisted evidence to the live Docker target.

    Args:
        evidence: The recorded evidence object.
        project_path: The generated project directory.
        base_environment: The caller's environment before the evidence's
            bounded overlay is applied.
        require_database: Whether the database identity must already be
            recorded and match.  A pre-attachment check passes ``False``.
    """
    if not is_current_evidence(evidence):
        return EvidenceCheck(False, "no current Docker evidence is recorded")
    assert isinstance(evidence, dict)  # noqa: S101 - narrowed by is_current_evidence
    environment = merge_evidence_environment(base_environment, evidence)
    identity = resolve_compose_identity(project_path, environment=environment)
    if identity is None:
        return EvidenceCheck(False, "the effective Compose model cannot be resolved")
    for check in (_verify_compose_and_daemon, _verify_volume_identities):
        reason = check(evidence, identity)
        if reason is not None:
            return EvidenceCheck(False, reason)
    if require_database:
        reason = _verify_database(evidence, identity, attempts=database_attempts)
        if reason is not None:
            return EvidenceCheck(False, reason)
    return EvidenceCheck(True, identity=identity, environment=environment)


__all__ = [
    "DOCKER_EVIDENCE_ENV_VAR",
    "EVIDENCE_ENVIRONMENT_KEYS",
    "EvidenceCheck",
    "FIRST_START_ENV_VAR",
    "SKIP_STARTUP_MIGRATIONS_ENV_VAR",
    "VolumeObservation",
    "backend_container",
    "build_evidence",
    "capture_database",
    "capture_volumes",
    "carry_census_environment",
    "daemon_identity",
    "evidence_from_environment",
    "first_start_requested",
    "first_start_volume_conflict",
    "is_current_evidence",
    "mark_generated_prefix",
    "merge_evidence_environment",
    "pin_census_digest",
    "serialize_evidence",
    "startup_migrations_skipped",
    "verify_evidence",
]
