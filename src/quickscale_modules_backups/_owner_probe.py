"""Child-side owner-liveness probe for the backups persistence provider.

The snippet runs in the bounded child process the provider spawns; it
imports the provider from ``persistence`` at child runtime and calls its
``_owner_point_is_live_probe`` delegate, which forwards back to
:func:`owner_point_is_live_probe` in this module.
"""

from __future__ import annotations

from typing import Any

from quickscale_core.runtime import _await_async_ready


_OWNER_PROBE_SNIPPET = """\
import json
import os
import sys

if len(sys.argv) > 1 and sys.argv[1] != "-":
    os.environ["DJANGO_SETTINGS_MODULE"] = sys.argv[1]
import django

django.setup()
from quickscale_modules_backups.persistence import (
    _BackupArtifactPersistenceProvider,
)

payload = json.loads(sys.stdin.read())
provider = _BackupArtifactPersistenceProvider()
print(
    "true"
    if provider._owner_point_is_live_probe(
        connection_settings=payload["connection_settings"],
        snapshot_id=payload["snapshot_id"],
        filename=payload["filename"],
        checksum_sha256=payload["checksum_sha256"],
    )
    else "false"
)
"""


def _probe_parameters(connection_settings: Any) -> dict[str, Any]:
    """Return psycopg2 connect parameters bounded to a 10-second timeout."""
    parameters: dict[str, Any] = {"connect_timeout": 10}
    for key, param in (
        ("NAME", "dbname"),
        ("USER", "user"),
        ("PASSWORD", "password"),
        ("HOST", "host"),
        ("PORT", "port"),
    ):
        value = str(connection_settings.get(key) or "")
        if value:
            parameters[param] = value
    options = connection_settings.get("OPTIONS")
    if isinstance(options, dict):
        parameters.update({k: v for k, v in options.items() if v not in (None, "")})
    try:
        requested_timeout = int(parameters.get("connect_timeout") or 10)
    except TypeError, ValueError:
        requested_timeout = 10
    parameters["connect_timeout"] = (
        min(requested_timeout, 10) if requested_timeout > 0 else 10
    )
    return parameters


def _execute_probe_query(
    cursor: Any,
    probe: Any,
    deadline: float,
    statement: str,
    parameters: Any = None,
) -> bool:
    """Execute one probe statement and await readiness within the deadline."""
    if parameters is None:
        cursor.execute(statement)
    else:
        cursor.execute(statement, parameters)
    return bool(_await_async_ready(probe, deadline))


def _snapshot_point_is_live(
    cursor: Any,
    probe: Any,
    deadline: float,
    snapshot_id: str | None,
) -> bool:
    """Return whether one snapshot locator names a live point."""
    from quickscale_modules_backups.models import BackupArtifact, BackupSnapshot

    if not _execute_probe_query(
        cursor,
        probe,
        deadline,
        f"SELECT status, authoritative_dump_id FROM {BackupSnapshot._meta.db_table} "  # noqa: S608
        "WHERE snapshot_id = %s",
        [snapshot_id],
    ):
        return False
    for status, dump_id in cursor.fetchall():
        if str(status or "") == "deleted" or dump_id is None:
            continue
        if not _execute_probe_query(
            cursor,
            probe,
            deadline,
            f"SELECT status, deleted_at FROM {BackupArtifact._meta.db_table} "  # noqa: S608
            "WHERE id = %s",
            [dump_id],
        ):
            return False
        row = cursor.fetchone()
        if row is not None and str(row[0] or "") != "deleted" and row[1] is None:
            return True
    return False


def _artifact_point_is_live(
    cursor: Any,
    probe: Any,
    deadline: float,
    filename: str | None,
    checksum_sha256: str | None,
) -> bool:
    """Return whether one filename+checksum locator names a live point."""
    from quickscale_modules_backups.models import BackupArtifact, BackupSnapshot

    if not _execute_probe_query(
        cursor,
        probe,
        deadline,
        f"SELECT id, status, deleted_at FROM {BackupArtifact._meta.db_table} "  # noqa: S608
        "WHERE filename = %s AND checksum_sha256 = %s",
        [filename, checksum_sha256],
    ):
        return False
    for artifact_id, status, deleted_at in cursor.fetchall():
        if str(status or "") == "deleted" or deleted_at is not None:
            continue
        if not _execute_probe_query(
            cursor,
            probe,
            deadline,
            f"SELECT status FROM {BackupSnapshot._meta.db_table} "  # noqa: S608
            "WHERE authoritative_dump_id = %s",
            [artifact_id],
        ):
            return False
        if any(str(row[0] or "") == "deleted" for row in cursor.fetchall()):
            continue
        return True
    return False


def owner_point_is_live_probe(
    *,
    connection_settings: Any,
    snapshot_id: str | None,
    filename: str | None,
    checksum_sha256: str | None,
) -> bool:
    """Return whether the matching point is live in the owning catalog.

    Opens one read-only session to the owning catalog named by
    *connection_settings* under a single 10-second client-side
    deadline (async poll; the locked psycopg2 build has no
    socket-timeout setter).  A snapshot locator matches that
    snapshot and its authoritative dump; an artifact locator
    matches filename+checksum and requires no deleted linked
    snapshot.
    """
    import psycopg2

    probe = psycopg2.connect(async_=True, **_probe_parameters(connection_settings))
    try:
        import time

        deadline = time.monotonic() + 10
        if not _await_async_ready(probe, deadline):
            return False
        cursor = probe.cursor()
        if not _execute_probe_query(
            cursor, probe, deadline, "SET statement_timeout = '10s'"
        ):
            return False
        if snapshot_id:
            return _snapshot_point_is_live(cursor, probe, deadline, snapshot_id)
        return _artifact_point_is_live(
            cursor, probe, deadline, filename, checksum_sha256
        )
    finally:
        try:
            probe.close()
        except Exception:  # noqa: S110 - best-effort close of the proof probe
            pass
