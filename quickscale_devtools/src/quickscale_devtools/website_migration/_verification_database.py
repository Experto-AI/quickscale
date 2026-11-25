"""Database-startup guards for the verification Compose model.

The resolver in :mod:`verification_environment` owns the model and its
ownership checks. This module owns the rules that decide whether the model's
``db`` service can start without foreign storage: one reserved loopback
publication, only init-script binds, and no anonymous volume declaration. The
rules are kept separate so the environment module stays within the quality
gate's file-size limit.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
import posixpath

from .constants import RECIPIENT_SERVICES_CONTAINER_DATABASE_PORT


_INIT_SCRIPT_DIRECTORY = "/docker-entrypoint-initdb.d"


@dataclass(frozen=True, slots=True)
class VerificationComposePort:
    """One host publication exactly as the verification Compose model resolves it."""

    target: int
    published: str | None = None
    host_ip: str | None = None
    protocol: str = "tcp"


def parse_compose_port(service_name: str, payload: object) -> VerificationComposePort:
    """Return one validated host publication from Compose's config output.

    Compose omits ``published`` for a dynamically assigned host port (for
    example ``ports: ["8000"]``). That form is valid on unrelated services and
    is parsed here; the database publication check requires its exact value.
    """
    if not isinstance(payload, Mapping):
        raise ValueError(f"Service {service_name!r} declares a malformed port.")
    target = payload.get("target")
    if isinstance(target, bool) or not isinstance(target, int):
        raise ValueError(f"Service {service_name!r} declares a malformed port target.")
    published = payload.get("published")
    if isinstance(published, int) and not isinstance(published, bool):
        published = str(published)
    if published is not None and (not isinstance(published, str) or not published):
        raise ValueError(
            f"Service {service_name!r} declares a malformed published port."
        )
    host_ip = payload.get("host_ip")
    if host_ip is not None and not isinstance(host_ip, str):
        raise ValueError(f"Service {service_name!r} declares a malformed host IP.")
    protocol = payload.get("protocol", "tcp")
    if not isinstance(protocol, str) or not protocol:
        raise ValueError(f"Service {service_name!r} declares a malformed protocol.")
    return VerificationComposePort(
        target=target,
        published=published,
        host_ip=host_ip,
        protocol=protocol,
    )


def is_database_init_script_target(target: object) -> bool:
    """Return whether *target* is the init-script directory or a file in it."""
    if not isinstance(target, str) or not target:
        return False
    normalized = posixpath.normpath(target)
    return normalized == _INIT_SCRIPT_DIRECTORY or normalized.startswith(
        f"{_INIT_SCRIPT_DIRECTORY}/"
    )


def validate_service_mounts(
    service_name: str,
    mounts: Sequence[Mapping[str, object]],
    volumes_from: Sequence[str],
    volume_keys: set[str],
    physical_names: set[str],
    resolved_project_dir: Path,
    *,
    database: bool = False,
) -> None:
    """Refuse a service mount that can reach storage outside the run."""
    if volumes_from:
        raise ValueError(
            f"Verification service {service_name!r} inherits mounts through "
            f"volumes_from {list(volumes_from)!r}; refusing storage this run "
            "cannot prove it owns."
        )
    for mount in mounts:
        mount_type = mount.get("type")
        source = mount.get("source")
        target = mount.get("target")
        if mount_type == "volume":
            if not isinstance(source, str) or not source:
                raise ValueError(
                    f"Verification service {service_name!r} declares an anonymous "
                    f"volume at {target!r}; refusing storage this run cannot name "
                    "or clean up."
                )
            if source not in volume_keys and source not in physical_names:
                raise ValueError(
                    f"Verification service {service_name!r} mount {source!r} "
                    "is not a project-scoped volume of the run-owned model."
                )
            continue
        if mount_type == "bind":
            if not isinstance(source, str) or not source:
                raise ValueError(
                    f"Verification service {service_name!r} declares a malformed bind."
                )
            if not Path(source).resolve().is_relative_to(resolved_project_dir):
                raise ValueError(
                    f"Verification service {service_name!r} bind {source!r} is "
                    "outside the recipient; refusing a shared path."
                )
            if database and not is_database_init_script_target(target):
                raise ValueError(
                    f"Verification service {service_name!r} bind {source!r} at "
                    f"{target!r} is not the generated init-script mount; refusing "
                    "persistent database storage."
                )
            if database and not Path(source).is_file():
                raise ValueError(
                    f"Verification service {service_name!r} bind {source!r} at "
                    f"{target!r} is not a file; refusing an init-script directory "
                    "that could hold database storage."
                )
            continue
        if mount_type == "tmpfs":
            continue
        raise ValueError(
            f"Verification service {service_name!r} declares unsupported mount "
            f"type {mount_type!r}; refusing unproven storage."
        )


def validate_database_port_publication(
    project_name: str,
    ports: Sequence[VerificationComposePort],
    database_port: str,
) -> None:
    """Refuse host publications other than the run's reserved loopback binding."""
    expected = (
        f"127.0.0.1:{database_port} -> {RECIPIENT_SERVICES_CONTAINER_DATABASE_PORT}/tcp"
    )
    if len(ports) != 1:
        raise ValueError(
            f"Verification project {project_name} db service resolves to "
            f"{len(ports)} host port publications; refusing a database port "
            f"that is not the single reserved loopback binding {expected}."
        )
    publication = ports[0]
    if (
        publication.host_ip != "127.0.0.1"
        or publication.published != database_port
        or publication.target != RECIPIENT_SERVICES_CONTAINER_DATABASE_PORT
        or publication.protocol != "tcp"
    ):
        observed_host = (
            publication.host_ip if publication.host_ip is not None else "<unset>"
        )
        raise ValueError(
            f"Verification project {project_name} db service publishes "
            f"{observed_host}:{publication.published} -> "
            f"{publication.target}/{publication.protocol}; refusing a database "
            f"port that is not the reserved loopback binding {expected}."
        )
