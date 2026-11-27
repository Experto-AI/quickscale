"""Read-only checks for the database volume in a resolved Compose model."""

from __future__ import annotations

from collections.abc import Mapping
import json
from posixpath import normpath
import re
import shlex
from typing import Any

_OFFICIAL_POSTGRES_MAJOR_PATTERN = re.compile(r"(\d+)(?:[.\-]|$)")


def _declared_environment(service: Mapping[str, Any]) -> dict[str, str]:
    """Return one resolved service's environment as a mapping."""
    raw = service.get("environment")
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


def stock_data_directory(image: object) -> str | None:
    """Return the official PostgreSQL image's effective data directory.

    PostgreSQL 18 moved the stock data directory under a major-version
    directory; earlier supported majors keep the historical path.  An image
    reference whose layout is not proved returns ``None`` and the caller
    refuses instead of guessing.
    """
    if not isinstance(image, str):
        return None
    name, separator, tag = image.partition(":")
    if not separator or name != "postgres" or not tag:
        return None
    match = _OFFICIAL_POSTGRES_MAJOR_PATTERN.match(tag)
    if match is None:
        return None
    major = int(match.group(1))
    if major >= 18:
        return f"/var/lib/postgresql/{major}/docker"
    if 10 <= major < 18:
        return "/var/lib/postgresql/data"
    return None


def equivalent_data_directory(left: object, right: object) -> bool:
    """Return whether two data-directory names resolve to the same path.

    PostgreSQL reports the configured ``PGDATA`` and Compose declarations may
    carry a trailing slash or a repeated separator.  Admission compares the
    normalized paths so an equivalent spelling is not mistaken for a changed
    target; an empty or non-string value stays unproved.
    """
    return (
        isinstance(left, str)
        and isinstance(right, str)
        and bool(left)
        and bool(right)
        and normpath(left) == normpath(right)
    )


def _command_tokens(value: object) -> list[str] | None:
    """Return one service command or entrypoint as tokens, or ``None``."""
    if isinstance(value, list):
        return [str(token) for token in value if isinstance(token, (str, int, float))]
    if isinstance(value, str):
        try:
            return shlex.split(value)
        except ValueError:
            return None
    return []


def _command_data_override(service: Mapping[str, Any]) -> str | None:
    """Refuse a PostgreSQL command that selects its own data directory."""
    arguments: list[str] = []
    for key in ("entrypoint", "command"):
        raw = service.get(key)
        if raw is None:
            continue
        parsed = _command_tokens(raw)
        if parsed is None:
            return f"the PostgreSQL {key} cannot be parsed"
        arguments.extend(parsed)
    for index, argument in enumerate(arguments):
        if argument == "-D" or argument == "--data-directory":
            return "the PostgreSQL command overrides the data directory"
        if argument.startswith("--data-directory="):
            return "the PostgreSQL command overrides the data directory"
        if argument.startswith("-D") and argument != "-D":
            return "the PostgreSQL command overrides the data directory"
        if argument == "-c" and index + 1 < len(arguments):
            configuration = arguments[index + 1]
            if configuration.startswith("data_directory="):
                return "the PostgreSQL command overrides the data directory"
        if argument.startswith("-c") and "data_directory=" in argument:
            return "the PostgreSQL command overrides the data directory"
    return None


def _data_directory_conflict(service: Mapping[str, Any], target: str) -> str | None:
    """Prove the image's data directory lives under the named volume."""
    override = _command_data_override(service)
    if override is not None:
        return override
    declared = _declared_environment(service).get("PGDATA")
    if declared is None:
        declared = stock_data_directory(service.get("image"))
        if declared is None:
            return (
                "the PostgreSQL image's data directory cannot be proved; "
                "declare PGDATA explicitly"
            )
    path = normpath(declared)
    if not declared.startswith("/"):
        return f"the PostgreSQL data directory {declared!r} is not an absolute path"
    if path == target or path.startswith(f"{target}/"):
        return None
    return f"the PostgreSQL data directory {declared!r} is outside the named volume"


def _volume_declaration_conflict(compose_json: str, volume_name: str) -> str | None:
    """Require one ordinary local declaration for the named volume."""
    try:
        volumes = json.loads(compose_json).get("volumes")
    except TypeError, json.JSONDecodeError:
        return "the Compose volume model is unreadable"
    if not isinstance(volumes, dict):
        return "the PostgreSQL named volume declaration is missing"
    matching = [
        item
        for item in volumes.values()
        if isinstance(item, dict) and item.get("name") == volume_name
    ]
    if len(matching) != 1 or (
        matching[0].get("driver") not in (None, "local")
        or matching[0].get("driver_opts")
    ):
        return f"the PostgreSQL volume {volume_name!r} is not ordinary local storage"
    return None


def _mount_overlap_conflict(service: Mapping[str, Any], target: str) -> str | None:
    """Require the target volume mount and reject overlapping mounts."""
    if any(service.get(key) for key in ("volumes_from", "tmpfs")):
        return "the PostgreSQL service has additional unresolved storage mounts"
    mounts = service.get("volumes")
    if not isinstance(mounts, list):
        return "the PostgreSQL service has no inspectable mounts"
    for mount in mounts:
        if not isinstance(mount, dict) or not isinstance(mount.get("target"), str):
            return "the PostgreSQL service has an uninspectable mount"
        path = normpath(mount["target"])
        if path == target and mount.get("type") == "volume":
            options = mount.get("volume") or {}
            if not isinstance(options, dict) or options.get("subpath"):
                return f"the PostgreSQL volume mount at {path!r} uses a subpath"
            continue
        if (
            path in ("/", target)
            or path.startswith(f"{target}/")
            or target.startswith(f"{path}/")
        ):
            return f"a PostgreSQL mount at {path!r} overlaps the named volume"
    return None


def database_storage_conflict(
    compose_json: str, service: Mapping[str, Any], target: str, volume_name: str
) -> str | None:
    """Require an ordinary local PostgreSQL volume with no overlapping mounts."""
    target = normpath(target)
    if target != "/var/lib/postgresql":
        return "the PostgreSQL named volume does not cover the supported storage path"
    conflict = _volume_declaration_conflict(compose_json, volume_name)
    if conflict is not None:
        return conflict
    conflict = _mount_overlap_conflict(service, target)
    if conflict is not None:
        return conflict
    return _data_directory_conflict(service, target)
