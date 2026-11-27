"""Compose volume census and removal for the QuickScale CLI.

The physical and logical names come from Compose's effective model; ownership
requires both the project and logical-volume labels, so a same-named volume
from another project is never selected.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
import subprocess

from pathlib import Path

from ._compose_identity import (
    ComposeIdentity,
    DockerComposePluginRequiredError,
    get_docker_compose_command,
    teardown_compose_environment,
)


def _volume_ownership(volume_name: str) -> tuple[str, str] | None:
    """Return one volume's exact Compose project and logical labels.

    ``None`` means the volume is absent, unlabelled, malformed or Docker could
    not answer.  JSON inspection keeps label values byte-exact, including
    whitespace that a tab-separated listing would lose.
    """
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell never enabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "volume",
                "inspect",
                "--format",
                "{{json .}}",
                volume_name,
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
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
    if not isinstance(payload, dict) or payload.get("Name") != volume_name:
        return None
    labels = payload.get("Labels")
    if not isinstance(labels, dict):
        return None
    project = labels.get("com.docker.compose.project")
    logical_key = labels.get("com.docker.compose.volume")
    if not isinstance(project, str) or not project:
        return None
    if not isinstance(logical_key, str) or not logical_key:
        return None
    return project, logical_key


def _project_volume_pairs(project_name: str) -> list[tuple[str, str]] | None:
    """Return every Compose volume pair owned by exactly *project_name*.

    Each pair is ``(logical key, physical name)`` from the volume's exact
    labels.  ``None`` means Docker could not answer or returned malformed or
    inconsistent output.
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
                "{{.Name}}",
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
    for name in result.stdout.split("\n"):
        if name == "":
            continue
        ownership = _volume_ownership(name)
        if ownership is None:
            return None
        project, logical_key = ownership
        if project != project_name:
            return None
        pairs.append((logical_key, name))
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


_CONFIRMED_REJECTION_PHRASES = ("volume is in use", "no such volume")


def _confirmed_rejection(result: subprocess.CompletedProcess) -> bool:
    """Return whether Docker's answer proves how the removal ended.

    The Docker CLI exits nonzero for a daemon rejection, a gateway or transport
    failure, and a killed client.  Only an answer that proves the volume is
    still in use or already absent settles the outcome; a generic daemon error
    such as a gateway timeout may still be followed by the removal, so it stays
    unconfirmed.
    """
    if result.returncode <= 0:
        return False
    stderr = result.stderr if isinstance(result.stderr, str) else ""
    lowered = stderr.lower()
    return any(phrase in lowered for phrase in _CONFIRMED_REJECTION_PHRASES)


class VolumeRemovalUncertain(RuntimeError):
    """A volume-removal request did not report a confirmed outcome.

    A Docker client timeout or transport failure is not proof that the daemon
    stopped processing the request.  The caller must retain settlement evidence
    and refuse a same-namespace start until an operator confirms the removal is
    no longer in flight.
    """

    def __init__(
        self,
        *,
        removed: list[str],
        failed: list[str],
        uncertain: list[str],
    ) -> None:
        self.removed = removed
        self.failed = failed
        self.uncertain = uncertain
        super().__init__(
            "Docker did not confirm the removal outcome for: " + ", ".join(uncertain)
        )


def remove_volumes(
    project_name: str,
    pairs: list[tuple[str, str]],
) -> tuple[list[str], list[str]]:
    """Remove volumes whose exact project, key and physical name still match.

    The exact physical volume is inspected immediately before each removal,
    so a volume whose name or ownership labels no longer match is reported
    failed and left in place.  A same-named volume recreated with matching
    labels is outside this name-based check, and Docker's removal request
    carries only the physical name.  Returns ``(removed, failed)``
    physical-name lists for confirmed outcomes.

    A nonzero exit is a confirmed failure only when Docker's answer proves the
    volume is still in use or already absent; a client timeout, transport
    failure, gateway error or killed client leaves the outcome unconfirmed.
    :class:`VolumeRemovalUncertain` is
    raised after attempting every pair when at least one outcome is
    unconfirmed; its ``removed``, ``failed`` and ``uncertain`` lists report
    every attempted volume so the caller can keep settlement evidence.
    """
    unique_pairs = list(dict.fromkeys(pairs))
    removed: list[str] = []
    failed: list[str] = []
    uncertain: list[str] = []
    attempted: set[str] = set()
    for logical_key, physical_name in unique_pairs:
        if physical_name in attempted:
            continue
        ownership = _volume_ownership(physical_name)
        if ownership != (project_name, logical_key):
            failed.append(physical_name)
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
        except subprocess.SubprocessError:
            # A timeout or other client failure can happen after the request
            # reached the daemon, so the removal outcome is not confirmed.
            uncertain.append(physical_name)
            continue
        except OSError:
            # The client never started, so no removal request reached Docker.
            failed.append(physical_name)
            continue
        if result.returncode == 0:
            removed.append(physical_name)
        elif _confirmed_rejection(result):
            failed.append(physical_name)
        else:
            uncertain.append(physical_name)
    if uncertain:
        raise VolumeRemovalUncertain(
            removed=removed,
            failed=failed,
            uncertain=uncertain,
        )
    return removed, failed


def volume_ownership(volume_name: str) -> tuple[str, str] | None:
    """Return one volume's exact Compose project and logical labels."""
    return _volume_ownership(volume_name)


def compose_down(
    project_path: Path,
    *,
    identity: ComposeIdentity | None = None,
    environment: Mapping[str, str] | None = None,
) -> bool:
    """Stop this project's Compose containers (volumes untouched).

    Containers left behind by an earlier project of the same name keep its
    volumes attached, so they must be released before the volumes can be
    removed.  Teardown consumes the same resolved model the caller inspected:
    a missing model is refused instead of falling back to the ambient files,
    and the frozen model is replayed on stdin so only its declared services
    stop.  Returns True when Compose reports success.
    """
    if identity is None or not identity.config_json:
        return False
    try:
        compose_cmd = get_docker_compose_command()
    except DockerComposePluginRequiredError:
        return False

    command = list(compose_cmd)
    command.extend(["--project-name", identity.project_name, "-f", "-", "down"])
    child_environment = teardown_compose_environment(environment)

    try:
        result = subprocess.run(  # noqa: S603 - caller-supplied argv, shell never enabled
            command,
            cwd=project_path,
            env=child_environment,
            input=identity.config_json,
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
