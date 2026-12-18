"""Canonical catalog identity resolution for the backup-maintenance boundary."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import secrets
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from quickscale_core.dr_engine._errors import BackupConfigurationError

_POPEN = subprocess.Popen

_CATALOG_IDENTITY_ERROR = (
    "Backup maintenance refused: the default connection must name one "
    "canonical catalog database (a database engine, database name and single "
    "host); the catalog identity is missing or ambiguous."
)
_AMBIGUOUS_CATALOG_OPTION_KEYS = frozenset(
    {"host", "hostaddr", "port", "dbname", "database", "service"}
)
_LIFECYCLE_SESSION_MARKERS: dict[int, str] = {}
_LIFECYCLE_SESSION_MARKERS_LOCK = threading.Lock()


def _validate_catalog_target_shape(
    engine: str,
    host: Any,
    port: Any,
    options: Any,
) -> None:
    """Refuse port, ``OPTIONS`` and inherited-host ambiguity for one catalog."""
    from quickscale_core.dr_engine import _primitives

    if isinstance(port, bool) or (
        port is not None and not isinstance(port, (str, int))
    ):
        raise BackupConfigurationError(_CATALOG_IDENTITY_ERROR)
    if isinstance(options, Mapping):
        for option_name in _AMBIGUOUS_CATALOG_OPTION_KEYS:
            if str(options.get(option_name) or "").strip():
                raise BackupConfigurationError(_CATALOG_IDENTITY_ERROR)
    if (
        _primitives._database_engine_family(engine) == "postgresql"
        and not str(host or "").strip()
        and "," in str(os.environ.get("PGHOST") or "")
    ):
        raise BackupConfigurationError(_CATALOG_IDENTITY_ERROR)


def _canonical_catalog_identity(
    connection_settings: Mapping[str, Any],
) -> dict[str, str]:
    """Return the normalized catalog database identity or refuse.

    The catalog boundary is the default database that stores the backup
    catalog.  Its non-secret identity has the same shape as an artifact's
    recorded ``source_database_identity``: engine, lowercased host, defaulted
    port and database name.  A missing engine or database name, a host list
    or an ``OPTIONS`` override of the target database makes the identity
    missing or ambiguous, so the boundary refuses before any lock or change.
    A blank configured host inherits libpq's ``PGHOST``, so an inherited
    host list is ambiguous the same way.
    """
    from quickscale_core.dr_engine import _metadata

    if not isinstance(connection_settings, Mapping):
        raise BackupConfigurationError(_CATALOG_IDENTITY_ERROR)
    engine = connection_settings.get("ENGINE")
    name = connection_settings.get("NAME")
    host = connection_settings.get("HOST")
    port = connection_settings.get("PORT")
    if not isinstance(engine, str) or not engine.strip():
        raise BackupConfigurationError(_CATALOG_IDENTITY_ERROR)
    if not isinstance(name, (str, os.PathLike)) or not str(name).strip():
        raise BackupConfigurationError(_CATALOG_IDENTITY_ERROR)
    if host is not None and not isinstance(host, str):
        raise BackupConfigurationError(_CATALOG_IDENTITY_ERROR)
    if isinstance(host, str) and "," in host:
        raise BackupConfigurationError(_CATALOG_IDENTITY_ERROR)
    _validate_catalog_target_shape(
        engine,
        host,
        port,
        connection_settings.get("OPTIONS"),
    )
    identity = _metadata._source_database_identity(connection_settings)
    if not identity["engine"] or not identity["name"] or "," in identity["host"]:
        raise BackupConfigurationError(_CATALOG_IDENTITY_ERROR)
    return identity


def _default_catalog_connection_settings() -> Mapping[str, Any]:
    """Return Django's default connection settings for the catalog boundary."""
    try:
        import django

        return django.db.connections["default"].settings_dict
    except Exception:
        raise BackupConfigurationError(_CATALOG_IDENTITY_ERROR) from None


def _configured_catalog_base_dir() -> Path | None:
    """Return the configured project state root for the legacy file lease."""
    from quickscale_core.dr_engine._restore_preflight import _configured_base_dir

    return _configured_base_dir()


def _lifecycle_lock_identity(connection_settings: Mapping[str, Any]) -> str:
    """Return the legacy file-lease identity for the target database.

    This identity names the old ``BASE_DIR`` lease path, not the database
    advisory lock.  The advisory key deliberately ignores the host and role so
    two spellings of one database contend for the same lock.
    """
    identity = "\x1f".join(
        (
            str(connection_settings.get("ENGINE") or "").strip().lower(),
            str(connection_settings.get("HOST") or "").strip().lower(),
            str(connection_settings.get("PORT") or "").strip() or "5432",
            str(connection_settings.get("NAME") or "").strip(),
        )
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]


def _mark_lifecycle_session(database_connection: Any) -> str:
    """Give one lock session a private marker visible to a peer session."""
    marker = f"quickscale-lifecycle:{secrets.token_hex(12)}"
    try:
        with database_connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('application_name', %s, false)",
                (marker,),
            )
    except Exception as exc:
        raise BackupConfigurationError(
            "Unable to mark the lifecycle lock session for catalog-identity proof."
        ) from exc
    with _LIFECYCLE_SESSION_MARKERS_LOCK:
        _LIFECYCLE_SESSION_MARKERS[id(database_connection)] = marker
    return marker


def _take_lifecycle_session_marker(database_connection: Any) -> str:
    """Return and forget the marker recorded for one freshly opened session."""
    with _LIFECYCLE_SESSION_MARKERS_LOCK:
        return _LIFECYCLE_SESSION_MARKERS.pop(id(database_connection), "")


def _await_async_ready(connection: Any, deadline: float) -> bool:
    """Poll an async psycopg2 connection until ready or the deadline passes.

    The locked psycopg2 build has no socket-timeout setter, so the
    client-side deadline is enforced here: every wait is bounded by
    *deadline* and a stalled peer returns False.
    """
    import select
    import time

    import psycopg2.extensions

    while True:
        state = connection.poll()
        if state == psycopg2.extensions.POLL_OK:
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        try:
            fileno = connection.fileno()
        except Exception:
            return False
        if state == psycopg2.extensions.POLL_WRITE:
            _readable, writable, _x = select.select([], [fileno], [], remaining)
            if not writable:
                return False
        elif state == psycopg2.extensions.POLL_READ:
            readable, _writable, _x = select.select([fileno], [], [], remaining)
            if not readable:
                return False
        else:
            return False


_CATALOG_PROBE_SNIPPET = """\
import json
import os
from types import SimpleNamespace

payload = json.loads(os.environ["_QS_CATALOG_PROBE_PAYLOAD"])
held = SimpleNamespace(
    backend_pid=payload["backend_pid"],
    key=payload["key"],
    session_marker=payload["session_marker"],
)
from quickscale_core.dr_engine._catalog_boundary import (
    _lease_reaches_same_catalog_probe,
)

print("true" if _lease_reaches_same_catalog_probe(held, payload["settings"]) else "false")
"""


def _serialized_connection_settings(
    connection_settings: Mapping[str, Any],
) -> dict[str, Any]:
    serialized: dict[str, Any] = {}
    for key in ("ENGINE", "NAME", "USER", "PASSWORD", "HOST", "PORT"):
        value = connection_settings.get(key)
        if value is not None:
            serialized[key] = str(value)
    options = connection_settings.get("OPTIONS")
    if isinstance(options, Mapping):
        serialized["OPTIONS"] = {
            str(name): str(value)
            for name, value in options.items()
            if value not in (None, "")
        }
    return serialized


def _lease_reaches_same_catalog(
    held_lease: Any,
    connection_settings: Mapping[str, Any],
) -> bool:
    """Prove alias reuse in a deadline-bounded child process.

    The child hard-stops at 10 seconds including DNS resolution and
    connection startup, which a thread join cannot enforce while the
    driver holds the GIL inside libpq.  A timeout or spawn failure is
    never proof.
    """
    payload = {
        "backend_pid": getattr(held_lease, "backend_pid", None),
        "key": getattr(held_lease, "key", None),
        "session_marker": str(getattr(held_lease, "session_marker", "") or ""),
        "settings": _serialized_connection_settings(connection_settings),
    }
    environment = {
        **os.environ,
        "_QS_CATALOG_PROBE_PAYLOAD": json.dumps(payload),
    }
    import time

    deadline = time.monotonic() + 10
    try:
        process = _POPEN(  # noqa: S603 - fixed argv list, shell disabled
            [sys.executable, "-c", _CATALOG_PROBE_SNIPPET],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except Exception:
        return False
    try:
        stdout, _stderr = process.communicate(
            timeout=max(0.0, deadline - time.monotonic())
        )
    except Exception:
        try:
            process.kill()
            process.wait()
        except Exception:  # noqa: S110 - best-effort child cleanup
            pass
        return False
    if time.monotonic() >= deadline:
        return False
    if process.returncode != 0:
        return False
    lines = stdout.strip().splitlines()
    return bool(lines and lines[-1] == "true")


def _lease_reaches_same_catalog_probe(
    held_lease: Any,
    connection_settings: Mapping[str, Any],
) -> bool:
    """Prove a candidate endpoint reaches the held lease's physical catalog.

    The probe opens a fresh session with the candidate settings and looks for
    the held session's backend pid, advisory lock and private marker in that
    server's ``pg_stat_activity``/``pg_locks``.  A different server that happens
    to use the same database name and backend pid cannot present the marker.
    """
    marker = str(getattr(held_lease, "session_marker", "") or "")
    if not marker:
        return False
    try:
        import psycopg2

        from quickscale_core.dr_engine import _lock

        parameters = _lock._postgresql_connection_parameters(connection_settings)
        try:
            connect_timeout = int(parameters.get("connect_timeout") or 10)
        except TypeError, ValueError:
            connect_timeout = 10
        parameters["connect_timeout"] = (
            min(connect_timeout, 10) if connect_timeout > 0 else 10
        )
        source_connection = psycopg2.connect(async_=True, **parameters)
    except Exception:
        return False
    try:
        import time

        deadline = time.monotonic() + 10
        if not _await_async_ready(source_connection, deadline):
            return False
        key = held_lease.key
        cursor = source_connection.cursor()
        cursor.execute("SET statement_timeout = '10s'")
        if not _await_async_ready(source_connection, deadline):
            return False
        cursor.execute(
            "SELECT EXISTS ("
            "SELECT 1 FROM pg_catalog.pg_locks AS lock "
            "JOIN pg_catalog.pg_stat_activity AS activity "
            "ON activity.pid = lock.pid "
            "WHERE lock.locktype = 'advisory' "
            "AND lock.pid = %s "
            "AND lock.database = (SELECT oid FROM pg_catalog.pg_database "
            "WHERE datname = pg_catalog.current_database()) "
            "AND lock.mode = 'ExclusiveLock' AND lock.granted "
            "AND lock.objsubid = 1 "
            "AND lock.classid = %s::oid AND lock.objid = %s::oid "
            "AND activity.datname = pg_catalog.current_database() "
            "AND activity.application_name = %s)",
            (
                held_lease.backend_pid,
                (key >> 32) & 0xFFFFFFFF,
                key & 0xFFFFFFFF,
                marker,
            ),
        )
        if not _await_async_ready(source_connection, deadline):
            return False
        row = cursor.fetchone()
        return bool(row and row[0])
    except Exception:
        return False
    finally:
        try:
            source_connection.close()
        except Exception:  # noqa: S110 - best-effort close of the proof probe
            pass


def has_explicit_endpoint_identity(settings: Mapping[str, Any]) -> bool:
    """Return whether *settings* name every endpoint field explicitly.

    Blank fields fall back to libpq environment defaults (``PGHOST``,
    ``PGPORT`` and friends), which child processes inherit, so a
    normalized-identity match on blank fields cannot prove the effective
    endpoints are the same.  An ``OPTIONS`` target override can likewise
    redirect the connection, so it also disqualifies the shortcut.
    """
    options = settings.get("OPTIONS")
    if isinstance(options, Mapping) and any(
        str(options.get(name) or "").strip() for name in _AMBIGUOUS_CATALOG_OPTION_KEYS
    ):
        return False
    return all(
        str(settings.get(name) or "").strip()
        for name in ("ENGINE", "HOST", "PORT", "NAME")
    )


def _can_reuse_catalog_lease(
    held_signature: tuple[str, str, str, str, str],
    held_lease: Any,
    signature: tuple[str, str, str, str, str],
    connection_settings: Mapping[str, Any],
) -> bool:
    """Return whether *held_lease* already covers this alias endpoint.

    The signature is (engine, host, port, name, base_dir).  Host and port are
    deliberately left to the physical proof so a documented proxy on another
    endpoint can reuse the lease for the same server and database; a different
    engine, database name or state root can never share the lease.
    """
    held_engine, _held_host, _held_port, held_name, held_base = held_signature
    engine, _host, _port, name, base = signature
    if (held_engine, held_name, held_base) != (engine, name, base):
        return False
    return _lease_reaches_same_catalog(held_lease, connection_settings)
