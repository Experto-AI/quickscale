"""Read-only checks for the database volume in a resolved Compose model."""

from __future__ import annotations

from collections.abc import Mapping
import json
from posixpath import normpath
from typing import Any


def database_storage_conflict(
    compose_json: str, service: Mapping[str, Any], target: str, volume_name: str
) -> str | None:
    """Require an ordinary local PostgreSQL volume with no overlapping mounts."""
    target = normpath(target)
    if target != "/var/lib/postgresql":
        return "the PostgreSQL named volume does not cover the supported storage path"
    volumes = json.loads(compose_json).get("volumes")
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
    if any(service.get(key) for key in ("volumes_from", "tmpfs")):
        return "the PostgreSQL service has additional unresolved storage mounts"
    for mount in service["volumes"]:
        if not isinstance(mount, dict) or not isinstance(mount.get("target"), str):
            return "the PostgreSQL service has an uninspectable mount"
        path = normpath(mount["target"])
        if path == target and mount.get("type") == "volume":
            options = mount.get("volume") or {}
            if not isinstance(options, dict) or options.get("subpath"):
                return f"the PostgreSQL volume {volume_name!r} uses a subpath"
            continue
        if (
            path in ("/", target)
            or path.startswith(f"{target}/")
            or target.startswith(f"{path}/")
        ):
            return f"a PostgreSQL mount at {path!r} overlaps the named volume"
    return None
