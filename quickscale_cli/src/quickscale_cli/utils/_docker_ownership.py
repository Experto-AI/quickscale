"""Ownership proof for an established Docker target without a pending ledger.

A pending apply attempt records its Compose, daemon, volume and database
evidence in ``.quickscale/apply-recovery.yml``, and that evidence owns a retry.
An established project has no such ledger.  Its durable ownership witnesses are
the effective Compose model, the exact labels Compose wrote on the volumes it
created, and the namespace owner record the CLI writes for this checkout.  This
module reads those live and never writes recovery evidence; the apply startup
checkpoint remains the only evidence writer.

A present volume that is external, unreadable, missing this project's exact
labels, or backed by storage that does not contain the PostgreSQL data directory
is refused before attachment.  An absent volume carries no data to attach, so
Compose may create it.  An occupied namespace without a container witness, or
without a recorded database target, refuses instead of guessing which checkout
created it.  The PostgreSQL container is inspected without booting the newly
wired Django project: a running cluster answers a read-only ``psql`` probe, and
a stopped container still exposes its recorded environment and mounts.  An
inconclusive container query refuses instead of passing as stopped.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from quickscale_cli.utils._compose_identity import ComposeIdentity
from quickscale_cli.utils._docker_containers import _container_details, _run_docker
from quickscale_cli.utils._docker_evidence import (
    _compose_services,
    _database_url,
    _volume_observation,
    daemon_identity,
)
from quickscale_cli.utils._docker_storage import database_storage_conflict
from quickscale_cli.utils._docker_target import (
    DATABASE_TARGET_FIELDS,
    _compare_database_target,
    _compare_observed_target,
    _container_state,
    _container_working_directory,
    _database_container_conflict,
    _database_target,
    _observed_database,
    declared_database_directory,
    equivalent_data_directory,
    has_declared_database,
    started_database_conflict,
    started_database_record,
)


def _volume_ownership_conflict(identity: ComposeIdentity) -> str | None:
    """Prove every present declared volume was created by this project."""
    for key, volume in sorted(identity.volumes.items()):
        if volume.external:
            return f"volume {volume.name!r} is external"
        observation = _volume_observation(volume.name)
        if observation.state == "absent":
            continue
        if observation.state != "present" or observation.payload is None:
            return f"volume {volume.name!r} could not be inspected"
        labels = observation.payload.get("Labels")
        if (
            not isinstance(labels, dict)
            or labels.get("com.docker.compose.project") != identity.project_name
            or labels.get("com.docker.compose.volume") != key
        ):
            return (
                f"volume {volume.name!r} (Compose key {key!r}) was not created "
                "by this Compose project"
            )
    return None


def _live_storage_conflict(identity: ComposeIdentity) -> str | None:
    """Prove the live PostgreSQL volume uses ordinary local storage."""
    target = _database_target(identity)
    if target is None:
        return "the declared PostgreSQL storage target is unproved"
    _service, storage_volume, _storage_target = target
    observation = _volume_observation(storage_volume)
    if observation.state == "absent":
        return None
    if observation.state != "present" or observation.payload is None:
        return f"volume {storage_volume!r} could not be inspected"
    payload = observation.payload
    if payload.get("Driver") != "local" or payload.get("Options"):
        return f"volume {storage_volume!r} is not ordinary local storage"
    return None


def _storage_conflict(identity: ComposeIdentity) -> str | None:
    """Prove the declared PostgreSQL mount and data directory are backed."""
    target = _database_target(identity)
    if target is None:
        return "the declared PostgreSQL storage target is unproved"
    service, storage_volume, storage_target = target
    services = _compose_services(identity)
    service_model = services.get(service) if services is not None else None
    if not isinstance(service_model, dict):
        return "the declared PostgreSQL service is unproved"
    return database_storage_conflict(
        identity.config_json, service_model, storage_target, storage_volume
    )


def _present_volume(identity: ComposeIdentity) -> bool:
    """Return whether any declared volume already exists."""
    return any(
        _volume_observation(volume.name).state != "absent"
        for volume in identity.volumes.values()
    )


def owner_daemon_conflict(recorded_daemon: object) -> str | None:
    """Refuse a recorded database target observed on another Docker daemon."""
    if recorded_daemon is None:
        return None
    live = daemon_identity()
    if live is None:
        return "the Docker daemon cannot be queried"
    if live != recorded_daemon:
        return (
            "the Docker daemon changed since this namespace's database target "
            "was recorded"
        )
    return None


def reset_admission(
    identity: ComposeIdentity,
    recorded_database: Mapping[str, object] | None,
) -> tuple[bool, str | None]:
    """Decide whether a vacant reset is provable for the recorded storage.

    A reset requires the recorded PostgreSQL volume and the currently declared
    one to be absent.  A declared volume that differs while the recorded volume
    still exists is a storage change, not a reset, and refuses before dispatch.
    """
    target = _database_target(identity)
    if target is None:
        return False, "the declared PostgreSQL storage target is unproved"
    _service, storage_volume, _storage_target = target
    current = _volume_observation(storage_volume).state
    recorded_volume = (
        recorded_database.get("storage_volume")
        if isinstance(recorded_database, Mapping)
        else None
    )
    if not isinstance(recorded_volume, str) or not recorded_volume:
        return current == "absent", None
    recorded = _volume_observation(recorded_volume).state
    if recorded_volume == storage_volume:
        return current == "absent", None
    if recorded != "absent":
        return (
            False,
            "the declared database volume changed while the recorded volume "
            "still exists",
        )
    if current != "absent":
        return (
            False,
            "the recorded database volume is absent but the declared volume exists",
        )
    return True, None


def storage_volume_created_at(volume_name: str) -> str | None:
    """Return one present volume's creation stamp, or ``None`` if unproved."""
    observation = _volume_observation(volume_name)
    if observation.state != "present" or observation.payload is None:
        return None
    created_at = observation.payload.get("CreatedAt")
    return created_at if isinstance(created_at, str) and created_at else None


def replacement_admission(
    identity: ComposeIdentity,
    recorded_database: Mapping[str, object] | None,
) -> tuple[bool, str | None]:
    """Admit a reset whose replacement cluster is already live and provable.

    A reset interrupted after Compose created the replacement leaves the old
    owner record in place.  The replacement is admissible only when the
    recorded target is gone (or, for the same volume name, its creation stamp
    changed), the serving daemon is proved, and the live cluster is this
    project's declared target with its own volume labels, storage and database
    identity.
    """
    target = _database_target(identity)
    if target is None or recorded_database is None:
        return False, None
    service, storage_volume, storage_target = target
    recorded_volume = recorded_database.get("storage_volume")
    if not isinstance(recorded_volume, str) or not recorded_volume:
        return False, None
    current_state = _volume_observation(storage_volume).state
    if current_state != "present":
        return False, None
    if recorded_volume == storage_volume:
        recorded_created = recorded_database.get("volume_created_at")
        current_created = storage_volume_created_at(storage_volume)
        if (
            not isinstance(recorded_created, str)
            or not recorded_created
            or not isinstance(current_created, str)
            or not current_created
            or current_created == recorded_created
        ):
            return False, None
    elif _volume_observation(recorded_volume).state != "absent":
        return False, None
    if daemon_identity() is None:
        return False, "the Docker daemon cannot be queried"
    for check in (
        _volume_ownership_conflict,
        _live_storage_conflict,
        _storage_conflict,
    ):
        conflict = check(identity)
        if conflict is not None:
            return False, conflict
    reason, observed = _database_witness(identity)
    if reason is not None:
        return False, reason
    if observed is None:
        return False, "the replacement database target cannot be observed"
    conflict = _database_container_conflict(
        identity,
        service=service,
        storage_volume=storage_volume,
        storage_target=storage_target,
        expected=None,
    )
    if conflict is not None:
        return False, conflict
    return True, None


def _namespace_census(
    identity: ComposeIdentity,
) -> tuple[str | None, list[str], list[str]]:
    """Return the namespace's containers and volumes, or a refusal reason."""
    if daemon_identity() is None:
        return "the Docker daemon cannot be queried", [], []
    volume_result = _run_docker(
        [
            "docker",
            "volume",
            "ls",
            "--filter",
            f"label=com.docker.compose.project={identity.project_name}",
            "--format",
            "{{.Name}}",
        ]
    )
    if volume_result is None or volume_result.returncode != 0:
        return "the Compose namespace volumes cannot be inspected", [], []
    namespace_volumes = [
        line.strip() for line in volume_result.stdout.splitlines() if line.strip()
    ]
    result = _run_docker(
        [
            "docker",
            "ps",
            "--all",
            "--filter",
            f"label=com.docker.compose.project={identity.project_name}",
            "--format",
            "{{.Names}}",
        ]
    )
    if result is None or result.returncode != 0:
        return "the Compose namespace containers cannot be inspected", [], []
    containers = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return None, containers, namespace_volumes


def _container_witness_conflict(
    containers: list[str],
    project_dir: Path,
) -> str | None:
    """Prove every incumbent container records this checkout."""
    try:
        current_dir = Path(project_dir).resolve()
    except OSError as error:
        return f"the checkout path cannot be resolved: {error}"
    for candidate in containers:
        entry = _container_details(candidate)
        if entry is None:
            return f"container {candidate!r} cannot be inspected"
        working_dir = _container_working_directory(entry)
        if working_dir is None:
            return (
                f"container {candidate!r} does not record the checkout that created it"
            )
        try:
            recorded_dir = Path(working_dir).resolve()
        except OSError as error:
            return f"container {candidate!r} has an unreadable checkout path: {error}"
        if recorded_dir != current_dir:
            return (
                f"the Compose namespace is held by the checkout at {recorded_dir}; "
                f"this checkout is {current_dir}"
            )
    return None


def _database_witness(
    identity: ComposeIdentity,
) -> tuple[str | None, dict[str, str] | None]:
    """Return the PostgreSQL container's observed target or a refusal."""
    target = _database_target(identity)
    if target is None:
        return "the declared PostgreSQL storage target is unproved", None
    service, storage_volume, storage_target = target
    state, container = _container_state(identity, service)
    if state == "indeterminate":
        return "the PostgreSQL container state cannot be inspected", None
    if state == "absent" or container is None:
        return (
            "the PostgreSQL container is absent. Start the existing container "
            "only when the original checkout, daemon and retained volume are "
            "independently identified; do not create a replacement container "
            "to prove ownership. Otherwise keep the refusal or use a separate "
            "Compose namespace.",
            None,
        )
    observed, reason = _observed_database(
        identity,
        service=service,
        storage_volume=storage_volume,
        storage_target=storage_target,
        container=container,
        state=state,
    )
    if reason is not None:
        return reason, None
    return None, observed


def namespace_witness(
    identity: ComposeIdentity,
    project_dir: Path,
) -> tuple[str | None, dict[str, str] | None]:
    """Prove an unclaimed occupied namespace belongs to this checkout.

    The container's Compose working-directory label is the independent
    checkout witness when no owner record exists.  The PostgreSQL container
    must also supply its stored database target so the record this call
    enables carries a real data-directory continuity value.
    """
    reason, containers, namespace_volumes = _namespace_census(identity)
    if reason is not None:
        return reason, None
    if not containers and not namespace_volumes:
        return None, None
    if not containers:
        return (
            "the namespace holds occupied volumes but no container records the "
            "checkout that created them",
            None,
        )
    conflict = _container_witness_conflict(containers, project_dir)
    if conflict is not None:
        return conflict, None
    return _database_witness(identity)


def established_target_conflict(
    identity: ComposeIdentity,
    *,
    recorded_database: Mapping[str, object] | None = None,
) -> str | None:
    """Return why an established target is not provably this project's, or None."""
    if daemon_identity() is None:
        return "the Docker daemon cannot be queried"
    for check in (
        _volume_ownership_conflict,
        _live_storage_conflict,
        _storage_conflict,
    ):
        conflict = check(identity)
        if conflict is not None:
            return conflict
    if recorded_database is not None:
        target = _database_target(identity)
        if target is None:
            return "the declared PostgreSQL storage target is unproved"
        service, storage_volume, storage_target = target
        recorded_service = recorded_database.get("service")
        if isinstance(recorded_service, str) and recorded_service != service:
            return (
                "the declared PostgreSQL service changed since this target was recorded"
            )
        recorded_volume = recorded_database.get("storage_volume")
        recorded_target = recorded_database.get("storage_target")
        if recorded_volume is not None and (
            recorded_volume != storage_volume or recorded_target != storage_target
        ):
            return (
                "the declared database storage changed since this target was recorded"
            )
        url = _database_url(identity)
        if url is None:
            return "the declared database connection is unproved"
        if url["database"] != recorded_database.get("database") or url[
            "user"
        ] != recorded_database.get("user"):
            return (
                "the declared database connection changed since this target "
                "was recorded"
            )
        declared = declared_database_directory(identity)
        if declared is None:
            return "the PostgreSQL image's data directory cannot be proved"
        recorded = recorded_database.get("data_directory")
        if not equivalent_data_directory(declared, recorded):
            return (
                "the declared PostgreSQL data directory changed since this "
                "target was recorded"
            )
    target = _database_target(identity)
    if target is None:
        return "the declared PostgreSQL storage target is unproved"
    service, storage_volume, storage_target = target
    return _database_container_conflict(
        identity,
        service=service,
        storage_volume=storage_volume,
        storage_target=storage_target,
        expected=recorded_database,
    )


def recorded_database_conflict(
    evidence: Mapping[str, object],
    identity: ComposeIdentity,
) -> str | None:
    """Refuse a changed database before a saved attempt starts Docker."""
    recorded = evidence.get("database")
    if not isinstance(recorded, Mapping):
        return "no database target is recorded for this apply"
    target = _database_target(identity)
    if target is None:
        return "the declared PostgreSQL storage target is unproved"
    service, storage_volume, storage_target = target
    for field, value in (
        ("service", service),
        ("storage_volume", storage_volume),
        ("storage_target", storage_target),
    ):
        if recorded.get(field) != value:
            return "the declared database target changed since this apply started"
    return _database_container_conflict(
        identity,
        service=service,
        storage_volume=storage_volume,
        storage_target=storage_target,
        expected=recorded,
    )


def database_record_conflict(
    recorded_database: Mapping[str, object],
    live: Mapping[str, object],
) -> str | None:
    """Compare a possibly partial owner-record database target with evidence."""
    live_database = live.get("database")
    if not isinstance(live_database, Mapping):
        return "the live database target was not captured"
    return _compare_observed_target(recorded_database, live_database)


def database_evidence_conflict(
    recorded: Mapping[str, object],
    live: Mapping[str, object],
) -> str | None:
    """Refuse new evidence whose database identity differs from the record."""
    recorded_database = recorded.get("database")
    live_database = live.get("database")
    if not isinstance(recorded_database, Mapping):
        return "no database target is recorded for this apply"
    if not isinstance(live_database, Mapping):
        return "the live database target was not captured"
    return _compare_database_target(recorded_database, live_database)


__all__ = [
    "DATABASE_TARGET_FIELDS",
    "database_evidence_conflict",
    "database_record_conflict",
    "declared_database_directory",
    "equivalent_data_directory",
    "started_database_conflict",
    "started_database_record",
    "established_target_conflict",
    "has_declared_database",
    "namespace_witness",
    "owner_daemon_conflict",
    "recorded_database_conflict",
    "replacement_admission",
    "reset_admission",
    "storage_volume_created_at",
]
