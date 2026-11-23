"""Compose volume census and removal for the QuickScale CLI.

The physical and logical names come from Compose's effective model; ownership
requires both the project and logical-volume labels, so a same-named volume
from another project is never selected.
"""

from __future__ import annotations

from collections.abc import Mapping
import subprocess

from pathlib import Path

from ._compose_identity import (
    ComposeIdentity,
    DockerComposePluginRequiredError,
    get_docker_compose_command,
)


def _project_volume_pairs(project_name: str) -> list[tuple[str, str]] | None:
    """Return every Compose volume pair owned by exactly *project_name*.

    Each pair is ``(logical key, physical name)`` from the container labels.
    ``None`` means Docker could not answer or returned malformed output.
    """
    if not project_name:
        return []
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell never enabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "volume",
                "ls",
                "--filter",
                f"label=com.docker.compose.project={project_name}",
                "--format",
                '{{.Name}}\t{{.Label "com.docker.compose.volume"}}',
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return None

    pairs: list[tuple[str, str]] = []
    for row in result.stdout.splitlines():
        if not row.strip():
            continue
        name, separator, logical_key = row.partition("\t")
        if separator != "\t" or not logical_key.strip() or not name.strip():
            return None
        pairs.append((logical_key.strip(), name.strip()))
    return pairs


def list_project_volumes(
    project_name: str,
    volumes: Mapping[str, str],
) -> list[tuple[str, str]] | None:
    """Return the exact (logical key, physical name) pairs this project owns.

    ``volumes`` maps each eligible logical volume key to its effective
    physical name.  Compose labels every volume it creates with both
    ``com.docker.compose.project`` and ``com.docker.compose.volume``; both
    labels must match the requested pair.  ``None`` means Docker could not
    answer or returned malformed output.
    """
    if not volumes or not project_name:
        return []
    pairs = _project_volume_pairs(project_name)
    if pairs is None:
        return None
    return [
        (logical_key, physical_name)
        for logical_key, physical_name in pairs
        if volumes.get(logical_key) == physical_name
    ]


def remove_volumes(
    project_name: str,
    pairs: list[tuple[str, str]],
) -> tuple[list[str], list[str]]:
    """Remove volumes whose exact project, key and physical name still match.

    Ownership is rechecked at the deletion boundary.  A pair whose project or
    logical-volume label changed is reported failed and left in place.
    Returns ``(removed, failed)`` physical-name lists.
    """
    unique_pairs = list(dict.fromkeys(pairs))
    owned = _project_volume_pairs(project_name)
    if owned is None:
        return [], list(dict.fromkeys(name for _, name in unique_pairs))
    owned_set = set(owned)
    removed: list[str] = []
    failed: list[str] = []
    attempted: set[str] = set()
    for logical_key, physical_name in unique_pairs:
        if (logical_key, physical_name) not in owned_set:
            failed.append(physical_name)
            continue
        if physical_name in attempted:
            continue
        attempted.add(physical_name)
        try:
            result = subprocess.run(  # noqa: S603 - caller-supplied argv, shell never enabled
                ["docker", "volume", "rm", physical_name],  # noqa: S607 - PATH-resolved executable by design
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
        except (
            subprocess.SubprocessError,
            FileNotFoundError,
            subprocess.TimeoutExpired,
        ):
            failed.append(physical_name)
            continue
        if result.returncode == 0:
            removed.append(physical_name)
        else:
            failed.append(physical_name)
    return removed, failed


def compose_down(
    project_path: Path,
    *,
    identity: ComposeIdentity | None = None,
    environment: Mapping[str, str] | None = None,
) -> bool:
    """Stop and remove this project's Compose containers (volumes untouched).

    Containers left behind by an earlier project of the same name keep its
    volumes attached, so they must be released before the volumes can be
    removed.  When *identity* is supplied, ``--project-name`` pins the
    teardown to the same Compose project the caller resolved.  Returns True
    when Compose reports success.
    """
    try:
        compose_cmd = get_docker_compose_command()
    except DockerComposePluginRequiredError:
        return False

    command = list(compose_cmd)
    if identity is not None:
        command.extend(["--project-name", identity.project_name])
    command.extend(["down", "--remove-orphans"])

    try:
        result = subprocess.run(  # noqa: S603 - caller-supplied argv, shell never enabled
            command,
            cwd=project_path,
            env=dict(environment) if environment is not None else None,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return False
    return result.returncode == 0
