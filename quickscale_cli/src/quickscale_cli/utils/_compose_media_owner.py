"""Resolve the media-owner identity the generated Compose backend runs as.

The generated Dockerfile chowns ``/app/media`` to the ``DOCKER_UID`` and
``DOCKER_GID`` build arguments, and Compose runs the backend as the matching
``${DOCKER_UID:-1000}:${DOCKER_GID:-1000}`` user.  The CLI hashes the same
effective values into the backend image identity so an image built for one
owner is never reused for another.  It does not mutate the launch environment;
Compose resolves the owner from the same environment and ``.env``, and the
launch model is checked against the hashed owner before dispatch.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path

from ._compose_identity import ComposeIdentity, resolve_compose_identity

_DEFAULT_MEDIA_OWNER = "1000"
_OWNER_ENV_VAR = "_QS_BACKEND_MEDIA_OWNER"


def _is_ascii_decimal(value: str) -> bool:
    """Return whether *value* is a non-empty ASCII decimal host id.

    ``str.isdigit`` also accepts non-ASCII decimal digits such as Arabic-Indic
    or fullwidth forms, which Docker does not resolve as a numeric host id.
    """
    return value.isascii() and value.isdigit()


def _dotenv_value(path: Path, key: str) -> str | None:
    """Return a simple KEY=VALUE entry from a generated project's .env file."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    prefix = f"{key}="
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[len("export ") :].lstrip()
        if stripped.startswith(prefix):
            value = stripped[len(prefix) :].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            return value or None
    return None


def resolve_compose_media_owner(
    project_path: Path,
    *,
    environment: Mapping[str, str],
) -> tuple[str, str]:
    """Return the effective numeric owner Compose uses for the backend media.

    A non-empty exported value wins over the generated ``.env`` value, matching
    Compose interpolation.  An empty export resolves to the template default,
    and the ``.env`` value is read only when the variable is absent, so the
    fallback matches Compose's ``${VAR:-default}`` interpolation.
    """
    docker_uid = environment.get("DOCKER_UID")
    if docker_uid is None:
        docker_uid = _dotenv_value(project_path / ".env", "DOCKER_UID")
    if not docker_uid:
        docker_uid = _DEFAULT_MEDIA_OWNER
    docker_gid = environment.get("DOCKER_GID")
    if docker_gid is None:
        docker_gid = _dotenv_value(project_path / ".env", "DOCKER_GID")
    if not docker_gid:
        docker_gid = _DEFAULT_MEDIA_OWNER
    if not _is_ascii_decimal(docker_uid) or not _is_ascii_decimal(docker_gid):
        raise ValueError(
            "DOCKER_UID and DOCKER_GID must be ASCII decimal host ids; the "
            "generated Compose backend and its media volume owner must agree."
        )
    return docker_uid, docker_gid


def resolve_launch_media_owner(
    project_path: Path,
    *,
    environment: Mapping[str, str],
) -> tuple[str, str]:
    """Return the media owner the launch will use for *project_path*.

    Compose's resolved model is authoritative when it is readable; the
    generated project's environment and ``.env`` are the fallback for callers
    that run before Docker is available.
    """
    identity = resolve_compose_identity(project_path, environment=environment)
    if identity is not None:
        resolved = media_owner_from_compose_config(identity.config_json)
        if resolved is not None:
            return resolved
        raise ValueError(
            "The readable Compose model does not declare DOCKER_UID/DOCKER_GID; "
            "adopt the generated media-ownership step or set them explicitly."
        )
    return resolve_compose_media_owner(project_path, environment=environment)


def verify_dispatched_media_owner(
    identity: ComposeIdentity | None,
    *,
    environment: Mapping[str, str],
) -> None:
    """Refuse a dispatch model whose backend owner differs from the image hash."""
    raw_owner = environment.get(_OWNER_ENV_VAR)
    if not raw_owner or identity is None:
        return
    hashed = tuple(raw_owner.split(":", 1))
    if len(hashed) != 2 or not all(_is_ascii_decimal(part) for part in hashed):
        raise ValueError(
            "The recorded backend media owner is malformed; recreate the "
            "Compose environment before starting."
        )
    dispatched = media_owner_from_compose_config(identity.config_json)
    if dispatched != hashed:
        raise ValueError(
            "The Compose model changes the backend media owner after QuickScale "
            "injects its launch values; set DOCKER_UID and DOCKER_GID explicitly "
            "or remove the owner interpolation from QuickScale-owned values."
        )


def media_owner_from_compose_config(config_json: str) -> tuple[str, str] | None:
    """Return the numeric media owner Compose resolved for the backend.

    Compose owns the interpolation of ``DOCKER_UID``/``DOCKER_GID`` and the
    backend ``user``.  Reading its resolved model keeps the image identity and
    the launched Compose configuration on the same owner even when a
    ``COMPOSE_FILE`` override or an exported variable changes them.

    Returns ``None`` when the backend build does not declare the owner build
    arguments (a custom or non-generated Compose model), so the caller can
    fall back to the generated project's environment.  Raises ``ValueError``
    when the numeric backend user disagrees with the owner build arguments:
    the image's ``/app/media`` owner and the runtime user would differ, and
    silently launching that pair leaves uploads unwritable.
    """
    try:
        payload = json.loads(config_json)
    except json.JSONDecodeError:
        return None
    services = payload.get("services") if isinstance(payload, Mapping) else None
    backend = services.get("backend") if isinstance(services, Mapping) else None
    if not isinstance(backend, Mapping):
        return None
    build = backend.get("build")
    args = build.get("args") if isinstance(build, Mapping) else None
    if not isinstance(args, Mapping):
        return None
    docker_uid = args.get("DOCKER_UID")
    docker_gid = args.get("DOCKER_GID")
    if not (
        isinstance(docker_uid, str)
        and docker_uid
        and isinstance(docker_gid, str)
        and docker_gid
    ):
        return None
    if not _is_ascii_decimal(docker_uid) or not _is_ascii_decimal(docker_gid):
        raise ValueError(
            "DOCKER_UID and DOCKER_GID must be ASCII decimal host ids; the "
            "generated Compose backend and its media volume owner must agree."
        )
    user = backend.get("user")
    if not isinstance(user, str) or user != f"{docker_uid}:{docker_gid}":
        raise ValueError(
            "The backend Compose user and the DOCKER_UID/DOCKER_GID build "
            "arguments disagree; set both from the same owner so the image's "
            "/app/media volume is writable."
        )
    return docker_uid, docker_gid
