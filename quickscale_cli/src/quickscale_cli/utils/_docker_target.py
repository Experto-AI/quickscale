"""Live PostgreSQL target observations for the Docker ownership proof.

This module owns the container and database observations the ownership proof
needs: the resolved database target, the container state, the recorded or live
data directory, the read-only ``psql`` probe and the started-target comparison.
It never writes recovery evidence or ownership records; callers decide what to
refuse or persist.
"""

from __future__ import annotations

from collections.abc import Mapping
from posixpath import normpath
from typing import Any

from quickscale_cli.utils._compose_identity import ComposeIdentity
from quickscale_cli.utils._docker_containers import _container_details, _run_docker
from quickscale_cli.utils._docker_evidence import (
    _compose_services,
    _database_storage_volume,
    _database_url,
    _postgres_service,
    _service_environment,
)
from quickscale_cli.utils._docker_storage import (
    equivalent_data_directory,
    stock_data_directory,
)


#: Database fields that identify the target, excluding per-restart containers.
DATABASE_TARGET_FIELDS = (
    "service",
    "database",
    "user",
    "system_identifier",
    "database_oid",
    "storage_volume",
    "storage_target",
    "data_directory",
)

_PROBE_TIMEOUT = 15
_PROBE_SQL = (
    "SELECT current_database(), current_user, "
    "(SELECT system_identifier FROM pg_control_system()), "
    "(SELECT oid FROM pg_database WHERE datname = current_database()), "
    "current_setting('data_directory')"
)
_STOPPED_STATES = {"exited", "created"}


def _database_target(identity: ComposeIdentity) -> tuple[str, str, str] | None:
    """Return the declared PostgreSQL service, volume and mount target."""
    url = _database_url(identity)
    if url is None:
        return None
    service = _postgres_service(identity, url["host"])
    if service is None:
        return None
    storage = _database_storage_volume(identity, service)
    if storage is None:
        return None
    return service, storage[0], storage[1]


def has_declared_database(identity: ComposeIdentity) -> bool:
    """Return whether the effective model declares a PostgreSQL target."""
    return _database_target(identity) is not None


def _database_image(identity: ComposeIdentity, service: str) -> object:
    services = _compose_services(identity)
    model = services.get(service) if services is not None else None
    return model.get("image") if isinstance(model, dict) else None


def _declared_model_data_directory(
    identity: ComposeIdentity, service: str
) -> str | None:
    """Return the Compose-declared PGDATA, or the supported image default."""
    declared = _service_environment(identity, service).get("PGDATA")
    if declared:
        return declared
    return stock_data_directory(_database_image(identity, service))


def declared_database_directory(identity: ComposeIdentity) -> str | None:
    """Return the declared PostgreSQL data directory, or ``None`` when unproved."""
    target = _database_target(identity)
    if target is None:
        return None
    return _declared_model_data_directory(identity, target[0])


def _database_field_changed(field: str, recorded: object, live: object) -> bool:
    """Return whether one recorded database field differs from the live value."""
    if field == "data_directory" and equivalent_data_directory(recorded, live):
        return False
    return live != recorded


def _compare_database_target(
    recorded: Mapping[str, object],
    live: Mapping[str, object],
) -> str | None:
    """Return a reason when the live database target differs from *recorded*."""
    for field in DATABASE_TARGET_FIELDS:
        if _database_field_changed(field, recorded.get(field), live.get(field)):
            return "the database target changed since this apply started"
    return None


def _compare_observed_target(
    recorded: Mapping[str, object],
    observed: Mapping[str, object],
) -> str | None:
    """Compare only the fields both observations prove."""
    for field in DATABASE_TARGET_FIELDS:
        if field not in recorded or field not in observed:
            continue
        if _database_field_changed(field, recorded[field], observed[field]):
            return "the database target changed since this apply started"
    return None


def _container_state(identity: ComposeIdentity, service: str) -> tuple[str, str | None]:
    """Return ``(state, container)`` for one service without guessing on errors.

    ``state`` is ``absent`` when the namespace provably holds no such
    container, ``running`` or ``stopped`` when exactly one is found, and
    ``indeterminate`` for an unreadable or unsupported state.
    """
    result = _run_docker(
        [
            "docker",
            "ps",
            "--all",
            "--filter",
            f"label=com.docker.compose.project={identity.project_name}",
            "--filter",
            f"label=com.docker.compose.service={service}",
            "--filter",
            "label=com.docker.compose.oneoff=False",
            "--format",
            "{{.Names}}\t{{.State}}",
        ]
    )
    if result is None or result.returncode != 0:
        return "indeterminate", None
    entries = [line for line in result.stdout.splitlines() if line.strip()]
    if not entries:
        return "absent", None
    if len(entries) != 1:
        return "indeterminate", None
    parts = entries[0].split("\t", 1)
    if len(parts) != 2 or not parts[0]:
        return "indeterminate", None
    container, state = parts
    if state == "running":
        return "running", container
    if state in _STOPPED_STATES:
        return "stopped", container
    return "indeterminate", None


def _container_environment(entry: Mapping[str, Any]) -> dict[str, str]:
    """Return one inspected container's effective environment."""
    config = entry.get("Config")
    raw = config.get("Env") if isinstance(config, Mapping) else None
    if not isinstance(raw, list):
        return {}
    environment: dict[str, str] = {}
    for item in raw:
        if isinstance(item, str) and "=" in item:
            key, value = item.split("=", 1)
            environment[key] = value
    return environment


def _container_working_directory(entry: Mapping[str, Any]) -> str | None:
    config = entry.get("Config")
    labels = config.get("Labels") if isinstance(config, Mapping) else None
    if not isinstance(labels, Mapping):
        return None
    working_dir = labels.get("com.docker.compose.project.working_dir")
    return working_dir if isinstance(working_dir, str) and working_dir else None


def _container_pgdata(
    entry: Mapping[str, Any],
    identity: ComposeIdentity,
    service: str,
) -> tuple[str | None, str | None]:
    """Return the container's effective PGDATA and any declaration mismatch."""
    stored = _container_environment(entry).get("PGDATA")
    declared = _declared_model_data_directory(identity, service)
    if declared is None:
        return None, "the image's data directory cannot be proved"
    if stored and not equivalent_data_directory(stored, declared):
        return (
            None,
            "the PostgreSQL container was created with a different PGDATA "
            "than the current declaration",
        )
    return stored or declared, None


def _mounts(entry: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = entry.get("Mounts")
    if not isinstance(raw, list):
        return []
    return [mount for mount in raw if isinstance(mount, dict)]


def _volume_mount_at(
    mounts: list[dict[str, Any]], volume_name: str, target: str
) -> bool:
    """Return whether the exact volume is mounted at the exact target."""
    return any(
        mount.get("Type") == "volume"
        and mount.get("Name") == volume_name
        and mount.get("Destination") == target
        for mount in mounts
    )


def _deepest_mount(mounts: list[dict[str, Any]], path: str) -> dict[str, Any] | None:
    """Return the deepest mount whose destination contains *path*."""
    best: dict[str, Any] | None = None
    normalized = normpath(path)
    for mount in mounts:
        destination = mount.get("Destination")
        if not isinstance(destination, str) or not destination:
            continue
        normalized_destination = normpath(destination)
        if normalized == normalized_destination or normalized.startswith(
            f"{normalized_destination}/"
        ):
            if best is None or len(normalized_destination) > len(
                normpath(str(best.get("Destination", "")))
            ):
                best = mount
    return best


def _probe_mount_conflict(
    mount_list: list[dict[str, Any]],
    storage_volume: str,
    storage_target: str,
    data_directory: str,
) -> str | None:
    """Prove the live data directory sits on the recorded named volume."""
    if not _volume_mount_at(mount_list, storage_volume, storage_target):
        return f"the database container does not mount {storage_volume!r}"
    deepest = _deepest_mount(mount_list, data_directory)
    if (
        deepest is None
        or deepest.get("Type") != "volume"
        or deepest.get("Name") != storage_volume
        or deepest.get("Destination") != storage_target
    ):
        return (
            f"the live data directory {data_directory!r} is not backed by "
            f"{storage_volume!r}"
        )
    normalized_target = normpath(storage_target)
    normalized_data = normpath(data_directory)
    if normalized_data != normalized_target and not normalized_data.startswith(
        f"{normalized_target}/"
    ):
        return (
            f"the live data directory {data_directory!r} is outside {storage_target!r}"
        )
    return None


def _declared_data_conflict(declared: str, live: str) -> str | None:
    """Refuse a live or stored data directory different from the declaration."""
    if equivalent_data_directory(declared, live):
        return None
    return (
        f"the PostgreSQL data directory {live!r} differs from the declared "
        f"directory {declared!r}"
    )


def _psql_probe(container: str, database: str, user: str) -> dict[str, str] | None:
    """Read the live cluster identity through the database container itself.

    The probe uses the official image's local socket so it never depends on the
    application image or on newly applied Django wiring.  A failed or
    unreadable probe returns ``None`` and the caller refuses instead of
    attaching.
    """
    result = _run_docker(
        [
            "docker",
            "exec",
            container,
            "psql",
            "-U",
            user,
            "-d",
            database,
            "-At",
            "-F",
            "\t",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            _PROBE_SQL,
        ],
        timeout=_PROBE_TIMEOUT,
    )
    if result is None or result.returncode != 0:
        return None
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        return None
    fields = lines[-1].split("\t")
    if len(fields) != 5:
        return None
    live_database, live_user, system_identifier, database_oid, data_directory = fields
    if (
        not live_database
        or not live_user
        or not system_identifier.isdigit()
        or not database_oid.isdigit()
        or not data_directory.startswith("/")
    ):
        return None
    return {
        "database": live_database,
        "user": live_user,
        "system_identifier": system_identifier,
        "database_oid": database_oid,
        "data_directory": data_directory,
    }


def _observed_database(
    identity: ComposeIdentity,
    *,
    service: str,
    storage_volume: str,
    storage_target: str,
    container: str,
    state: str,
) -> tuple[dict[str, str] | None, str | None]:
    """Return one database target observed from a running or stopped container."""
    url = _database_url(identity)
    if url is None:
        return None, "the declared database connection is unproved"
    entry = _container_details(container)
    if entry is None:
        return None, "the PostgreSQL container cannot be inspected"
    effective, reason = _container_pgdata(entry, identity, service)
    if reason is not None or effective is None:
        return None, reason
    if state == "running":
        probe = _psql_probe(container, url["database"], url["user"])
        if probe is None:
            return None, "the running PostgreSQL cluster cannot be queried safely"
        mismatch = _declared_data_conflict(effective, probe["data_directory"])
        if mismatch is not None:
            return None, mismatch
        mount_conflict = _probe_mount_conflict(
            _mounts(entry), storage_volume, storage_target, probe["data_directory"]
        )
        if mount_conflict is not None:
            return None, mount_conflict
        return (
            {
                **probe,
                "service": service,
                "storage_volume": storage_volume,
                "storage_target": storage_target,
            },
            None,
        )
    environment = _container_environment(entry)
    stored_database = environment.get("POSTGRES_DB")
    stored_user = environment.get("POSTGRES_USER")
    if stored_database is None or stored_user is None:
        return None, "the stored PostgreSQL container does not declare its database"
    mount_conflict = _probe_mount_conflict(
        _mounts(entry), storage_volume, storage_target, effective
    )
    if mount_conflict is not None:
        return None, mount_conflict
    return (
        {
            "service": service,
            "database": stored_database,
            "user": stored_user,
            "storage_volume": storage_volume,
            "storage_target": storage_target,
            "data_directory": effective,
        },
        None,
    )


def _database_container_conflict(
    identity: ComposeIdentity,
    *,
    service: str,
    storage_volume: str,
    storage_target: str,
    expected: Mapping[str, object] | None,
) -> str | None:
    """Prove the database container's live or stored identity before startup."""
    state, container = _container_state(identity, service)
    if state == "indeterminate":
        return "the PostgreSQL container state cannot be inspected"
    if state == "absent":
        return None
    assert container is not None  # noqa: S101 - a found state carries the name
    observed, reason = _observed_database(
        identity,
        service=service,
        storage_volume=storage_volume,
        storage_target=storage_target,
        container=container,
        state=state,
    )
    if reason is not None:
        return reason
    assert observed is not None  # noqa: S101 - a reason accompanies a missing value
    if expected is not None:
        return _compare_observed_target(expected, observed)
    url = _database_url(identity)
    if url is None:
        return "the declared database connection is unproved"
    if observed["database"] != url["database"] or observed["user"] != url["user"]:
        return "the database does not match the declared connection"
    return None


def started_database_record(identity: ComposeIdentity) -> dict[str, str] | None:
    """Return the running database target observed after a standalone start."""
    target = _database_target(identity)
    if target is None:
        return None
    service, storage_volume, storage_target = target
    state, container = _container_state(identity, service)
    if state != "running" or container is None:
        return None
    observed, reason = _observed_database(
        identity,
        service=service,
        storage_volume=storage_volume,
        storage_target=storage_target,
        container=container,
        state="running",
    )
    return observed if reason is None else None


def started_database_conflict(
    identity: ComposeIdentity,
    recorded_database: Mapping[str, object],
) -> str | None:
    """Compare the post-start cluster with the namespace's recorded target."""
    observed = started_database_record(identity)
    if observed is None:
        return "the started database target cannot be observed"
    return _compare_observed_target(recorded_database, observed)
