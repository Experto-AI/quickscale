"""Cleanup census helpers for the website-migration verification Compose project.

The lifecycle in :mod:`services` owns startup and teardown. This module owns
the read-only network census used after ``docker compose down``, keeping the
teardown path small enough for the quality gate's function-complexity ceiling.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
import subprocess

from .constants import RECIPIENT_SERVICES_VOLUME_TIMEOUT_SECONDS
from .verification_environment import (
    COMPOSE_PROJECT_LABEL,
    VerificationComposeIdentity,
)


def expected_network_names(identity: VerificationComposeIdentity) -> tuple[str, ...]:
    """Return the network names the frozen Compose model declares."""
    names = {f"{identity.project_name}_default"}
    try:
        payload = json.loads(identity.config_json)
    except json.JSONDecodeError:
        return tuple(names)
    networks = payload.get("networks") if isinstance(payload, dict) else None
    if isinstance(networks, dict):
        for key, declaration in networks.items():
            if not isinstance(key, str) or not key:
                continue
            configured = (
                declaration.get("name") if isinstance(declaration, dict) else None
            )
            names.add(
                configured
                if isinstance(configured, str) and configured
                else f"{identity.project_name}_{key}"
            )
    return tuple(sorted(names))


def project_network_names(
    identity: VerificationComposeIdentity,
) -> list[str] | None:
    """Return the physical network names Docker labels with this project."""
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "docker",
                "network",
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


def owned_verification_networks(
    identity: VerificationComposeIdentity,
) -> list[str] | None:
    """Return the run-owned networks that remain under the frozen model."""
    names = project_network_names(identity)
    if names is None:
        return None
    expected = set(expected_network_names(identity))
    return [name for name in names if name in expected]


def tail(text: str, limit: int = 400) -> str:
    """Collapse whitespace and keep the trailing diagnostic text."""
    cleaned = " ".join(text.split())
    return cleaned[-limit:] if len(cleaned) > limit else cleaned


def inspect_container(
    identity: VerificationComposeIdentity,
    environment: Mapping[str, str],
    container: str,
    inspect_format: str,
) -> object:
    """Return one container inspect value as parsed JSON."""
    inspect_argv = ["docker", "inspect", "--format", inspect_format, container]
    try:
        probe = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            inspect_argv,
            cwd=identity.project_dir,
            env=dict(environment),
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        raise ValueError(
            f"Unable to inspect the recipient database container {container}: {exc}"
        ) from exc
    if probe.returncode != 0:
        raise ValueError(
            f"Unable to inspect the recipient database container {container}: "
            f"{tail(probe.stderr or probe.stdout) or '(no output)'}"
        )
    try:
        return json.loads(probe.stdout or "null")
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Unexpected inspect output for the recipient database container "
            f"{container}: {tail(probe.stdout)}"
        ) from exc
