"""Bounded Docker container queries used by apply target evidence.

Implementation detail of :mod:`quickscale_cli.utils._docker_evidence`.  The
helpers keep the container inspection separate from the evidence schema so the
latter stays below the source-size gate.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any

from quickscale_cli.utils._compose_identity import ComposeIdentity

_DOCKER_TIMEOUT = 15


def _run_docker(
    command: list[str],
    *,
    timeout: int = _DOCKER_TIMEOUT,
) -> subprocess.CompletedProcess[str] | None:
    """Run one bounded Docker query; ``None`` means it could not be answered."""
    try:
        return subprocess.run(  # noqa: S603 - fixed argv lists, shell disabled
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return None


def namespace_volume_conflict(identity: ComposeIdentity) -> str | None:
    """Refuse a namespace holding any volume Compose labels for this project."""
    result = _run_docker(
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
    if result is None or result.returncode != 0:
        return "the Compose namespace volumes could not be inspected"
    occupied = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if occupied:
        return (
            "the Compose namespace already contains volumes that this apply "
            "cannot prove it owns"
        )
    return None


def namespace_container_conflict(identity: ComposeIdentity) -> str | None:
    """Refuse a namespace holding any container Compose labels for this project."""
    result = _run_docker(
        [
            "docker",
            "ps",
            "--all",
            "--quiet",
            "--filter",
            f"label=com.docker.compose.project={identity.project_name}",
        ]
    )
    if result is None or result.returncode != 0:
        return "the Compose namespace could not be inspected"
    if result.stdout.strip():
        return "the Compose namespace already contains containers"
    return None


def _running_service_container(
    identity: ComposeIdentity,
    service: str,
) -> str | None:
    """Return the one running container for this project and service."""
    result = _run_docker(
        [
            "docker",
            "ps",
            "--filter",
            f"label=com.docker.compose.project={identity.project_name}",
            "--filter",
            f"label=com.docker.compose.service={service}",
            "--filter",
            "label=com.docker.compose.oneoff=False",
            "--format",
            "{{.Names}}",
        ],
    )
    if result is None or result.returncode != 0:
        return None
    names = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if len(names) != 1:
        return None
    return names[0]


def backend_container(identity: ComposeIdentity) -> str | None:
    """Return the verified project's running backend container, or ``None``."""
    return _running_service_container(identity, "backend")


def _container_details(container: str) -> dict[str, Any] | None:
    """Return one exact container's inspect payload."""
    result = _run_docker(["docker", "inspect", "--type", "container", container])
    if result is None or result.returncode != 0:
        return None
    try:
        payload = json.loads(result.stdout)
    except TypeError, json.JSONDecodeError:
        return None
    if not isinstance(payload, list) or len(payload) != 1:
        return None
    entry = payload[0]
    return entry if isinstance(entry, dict) else None


def _container_id(container: str) -> str | None:
    """Return one exact container's immutable ID, or ``None``."""
    entry = _container_details(container)
    if entry is None:
        return None
    container_id = entry.get("Id")
    return container_id if isinstance(container_id, str) and container_id else None


def _container_network_addresses(container: str) -> set[str]:
    """Return one exact container's IPv4 addresses."""
    entry = _container_details(container)
    if entry is None:
        return set()
    network_settings = entry.get("NetworkSettings")
    if not isinstance(network_settings, dict):
        return set()
    networks = network_settings.get("Networks")
    if not isinstance(networks, dict):
        return set()
    addresses: set[str] = set()
    for network in networks.values():
        if isinstance(network, dict):
            address = network.get("IPAddress")
            if isinstance(address, str):
                addresses.add(address)
    return addresses


def _deepest_mount_for_path(container: str, path: str) -> dict[str, Any] | None:
    """Return the deepest mount whose destination contains *path*.

    A bind or another volume nested at the data directory shadows the parent
    volume, so the caller can refuse storage that is not provably the owned
    volume.
    """
    entry = _container_details(container)
    if entry is None:
        return None
    mounts = entry.get("Mounts")
    if not isinstance(mounts, list):
        return None
    best: dict[str, Any] | None = None
    normalized = path.rstrip("/")
    for mount in mounts:
        if not isinstance(mount, dict):
            continue
        destination = mount.get("Destination")
        if not isinstance(destination, str) or not destination:
            continue
        normalized_destination = destination.rstrip("/")
        if normalized == normalized_destination or normalized.startswith(
            f"{normalized_destination}/"
        ):
            if best is None or len(normalized_destination) > len(
                str(best.get("Destination", "")).rstrip("/")
            ):
                best = mount
    return best


def _container_mounts_volume(container: str, volume_name: str, target: str) -> bool:
    """Return whether one exact container mounts *volume_name* at *target*."""
    entry = _container_details(container)
    if entry is None:
        return False
    if str(entry.get("Name", "")).lstrip("/") != container:
        return False
    mounts = entry.get("Mounts")
    if not isinstance(mounts, list):
        return False
    return any(
        isinstance(mount, dict)
        and mount.get("Type") == "volume"
        and mount.get("Name") == volume_name
        and mount.get("Destination") == target
        for mount in mounts
    )
