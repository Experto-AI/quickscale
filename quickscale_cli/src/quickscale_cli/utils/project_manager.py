"""Project state detection and management utilities."""

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from quickscale_core.schema.config_schema import QuickScaleConfig, validate_config
from .docker_utils import (
    RESOURCE_PREFIX_ENV_VAR,
    ComposeIdentity,
    BackendImageIdentityError,
    build_backend_compose_environment,
    container_compose_ownership,
    find_docker_compose,
    get_compose_project_name,
    get_resource_prefix,
    get_running_containers,
    resolve_compose_identity,
    running_compose_service_containers,
)


class ProjectConfigLoadError(ValueError):
    """Raised when a strict quickscale.yml read must fail explicitly."""


class ProjectContainerNotFoundError(RuntimeError):
    """Raised when no running container can be proven for this Compose service."""


def get_project_config(*, strict: bool = False) -> QuickScaleConfig | None:
    """Load and validate quickscale.yml from current directory if it exists."""
    config_path = Path.cwd() / "quickscale.yml"
    if not config_path.exists():
        return None
    try:
        return validate_config(config_path.read_text())
    except Exception as error:
        if strict:
            raise ProjectConfigLoadError(f"Invalid quickscale.yml: {error}") from error
        return None


def get_project_state() -> dict[str, Any]:
    """Get comprehensive project state including directory and containers."""
    try:
        current_dir = Path.cwd()
    except OSError:
        return {
            "has_project": False,
            "project_dir": None,
            "project_name": None,
            "containers": [],
        }

    compose_file = find_docker_compose()
    has_project = compose_file is not None
    containers = get_running_containers() if has_project else []

    return {
        "has_project": has_project,
        "project_dir": current_dir if has_project else None,
        "project_name": current_dir.name if has_project else None,
        "containers": containers,
        "compose_file": compose_file,
    }


def is_in_quickscale_project() -> bool:
    """Check if current directory is a QuickScale project."""
    return find_docker_compose() is not None


def _container_name_candidates(prefix: str, service: str) -> tuple[str, ...]:
    """Return only complete, known Compose naming forms for one service."""
    return (
        f"{prefix}_{service}",
        f"{prefix}-{service}-1",
        f"{prefix}_{service}_1",
    )


def _owned_service_container(
    identity: ComposeIdentity,
    service: str,
    containers: list[str],
) -> str | None:
    """Return a proven owned container for *service*, or ``None``."""
    resolved_name = identity.container_name(service)
    owned = running_compose_service_containers(identity.project_name, service)
    if len(owned) == 1:
        return owned[0]
    if resolved_name is not None and resolved_name in owned:
        return resolved_name
    if owned:
        return owned[0]
    if resolved_name is not None and resolved_name in containers:
        raise ProjectContainerNotFoundError(
            f"The running {resolved_name!r} container does not belong to "
            f"Compose project {identity.project_name!r} service {service!r}."
        )
    return None


def _candidate_service_container(
    candidates: tuple[str, ...],
    expected_project: str,
    service: str,
    containers: list[str],
) -> str | None:
    """Return a candidate whose Compose labels prove ownership, or ``None``."""
    for candidate in candidates:
        if candidate not in containers:
            continue
        ownership = container_compose_ownership(candidate)
        if ownership == (expected_project, service):
            return candidate
        raise ProjectContainerNotFoundError(
            f"The running {candidate!r} container does not belong to "
            f"Compose project {expected_project!r} service {service!r}."
        )
    return None


def _get_service_container_name(
    service: str,
    *,
    project_path: Path | None = None,
    environment: Mapping[str, str] | None = None,
    identity: ComposeIdentity | None = None,
) -> str:
    """Resolve one service without substring or cross-project matching.

    The running container is selected by its Compose project and service
    labels, so another checkout's same-named stack is never chosen.  The
    Compose-declared container name wins within that project when several
    candidates exist, and the resource-prefix candidates remain the fallback
    for stacks the CLI started with its managed prefix.
    """
    root = project_path if project_path is not None else Path.cwd()
    if environment is None:
        try:
            environment = build_backend_compose_environment(root)
        except BackendImageIdentityError, ValueError:
            environment = None
    source_environment = os.environ if environment is None else environment
    containers = get_running_containers()
    resolved_identity = (
        identity
        if identity is not None
        else resolve_compose_identity(root, environment=environment)
    )

    if resolved_identity is not None:
        owned = _owned_service_container(resolved_identity, service, containers)
        if owned is not None:
            return owned

    explicit_prefix = source_environment.get(RESOURCE_PREFIX_ENV_VAR)
    prefix = get_resource_prefix(root, environment=source_environment)
    candidates = _container_name_candidates(prefix, service)
    expected_project = (
        resolved_identity.project_name
        if resolved_identity is not None
        else get_compose_project_name(root, environment=source_environment)
    )
    candidate = _candidate_service_container(
        candidates,
        expected_project,
        service,
        containers,
    )
    if candidate is not None:
        return candidate

    if resolved_identity is not None:
        fallback = (
            resolved_identity.container_name(service)
            or f"{resolved_identity.project_name}-{service}-1"
        )
        if fallback in containers:
            raise ProjectContainerNotFoundError(
                f"The running {fallback!r} container does not belong to "
                f"Compose project {resolved_identity.project_name!r} service "
                f"{service!r}."
            )
        return fallback

    # An explicit run prefix is authoritative.  Do not fall back to a
    # similarly named container from the ordinary project namespace.
    if explicit_prefix is not None:
        return candidates[0]

    # Preserve the historical ordinary-project fallback and its hyphenated
    # Compose form, while keeping the lookup itself exact.
    return candidates[1]


def get_backend_container_name(
    *,
    project_path: Path | None = None,
    environment: Mapping[str, str] | None = None,
    identity: ComposeIdentity | None = None,
) -> str:
    """Get the exact backend container for this project."""
    return _get_service_container_name(
        "backend",
        project_path=project_path,
        environment=environment,
        identity=identity,
    )


def get_db_container_name(
    *,
    project_path: Path | None = None,
    environment: Mapping[str, str] | None = None,
    identity: ComposeIdentity | None = None,
) -> str:
    """Get the exact database container for this project."""
    return _get_service_container_name(
        "db",
        project_path=project_path,
        environment=environment,
        identity=identity,
    )
