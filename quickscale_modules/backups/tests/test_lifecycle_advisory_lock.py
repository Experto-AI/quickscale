"""PostgreSQL integration tests for the lifecycle advisory lock.

These tests use the backups suite's disposable PostgreSQL database.  They prove
the property the file lease could not: one direct session's lifecycle lock
blocks another session to the same database even when the two connections spell
the host differently, and the lock is released with its session.
"""

from __future__ import annotations

import os
import select
import socket
import socketserver
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg2
import pytest
from django.db import connection

from quickscale_core.dr_engine._connection import ResolvedBackupConnection
from quickscale_core.dr_engine._lock import (
    BackupLockError,
    _LIFECYCLE_LOCK_FILENAME,
    _acquire_backup_lock,
    _lifecycle_advisory_lock_key,
    _release_backup_lock,
    catalog_maintenance_lease,
    lifecycle_lease,
    lifecycle_lease_directory,
)
from quickscale_core.dr_engine._restore_boundary import restore_admission

pytestmark = pytest.mark.django_db(transaction=True)


def _alternate_host(host: str) -> str:
    """Return a different spelling of *host* that reaches the same server."""
    normalized = host or "localhost"
    if normalized == "localhost":
        return "127.0.0.1"
    if normalized == "127.0.0.1":
        return "localhost"
    if normalized.upper() != normalized:
        return normalized.upper()
    if normalized.lower() != normalized:
        return normalized.lower()
    return normalized


def _resolved(host: str) -> ResolvedBackupConnection:
    settings = dict(connection.settings_dict)
    settings["HOST"] = host
    return ResolvedBackupConnection(settings=settings, url=None, source="test")


class _ForwardHandler(socketserver.BaseRequestHandler):
    """Tunnel one PostgreSQL client connection to the real server."""

    def handle(self) -> None:
        target_host, target_port = self.server.target  # type: ignore[attr-defined]
        try:
            upstream = socket.create_connection((target_host, target_port), timeout=10)
        except OSError:
            return
        try:
            sockets = [self.request, upstream]
            while True:
                readable, _, _ = select.select(sockets, [], [], 30)
                if not readable:
                    return
                for source in readable:
                    destination = upstream if source is self.request else self.request
                    data = source.recv(65536)
                    if not data:
                        return
                    destination.sendall(data)
        except OSError:
            return
        finally:
            upstream.close()
            try:
                self.request.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


@contextmanager
def _tcp_proxy(host: str, port: int) -> Iterator[int]:
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _ForwardHandler)
    server.daemon_threads = True
    server.target = (host, port)  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield int(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@contextmanager
def _secondary_same_name_url(admin_url: str, database_name: str) -> Iterator[str]:
    from psycopg2.extensions import parse_dsn
    from psycopg2 import sql

    parsed = parse_dsn(admin_url)
    if str(parsed.get("dbname") or "") == database_name:
        yield admin_url
        return
    admin_connection = psycopg2.connect(admin_url)
    admin_connection.autocommit = True
    try:
        with admin_connection.cursor() as cursor:
            cursor.execute(
                sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name))
            )
        parts = urlsplit(admin_url)
        same_name_url = urlunsplit(
            (parts.scheme, parts.netloc, database_name, parts.query, parts.fragment)
        )
        try:
            yield same_name_url
        finally:
            with admin_connection.cursor() as cursor:
                cursor.execute(
                    sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
                        sql.Identifier(database_name)
                    )
                )
    finally:
        admin_connection.close()


def _source_url(
    settings: dict[str, object],
    *,
    host: str,
    port: str,
) -> str:
    database_name = str(settings["NAME"])
    user = quote(str(settings.get("USER") or ""), safe="")
    password = quote(str(settings.get("PASSWORD") or ""), safe="")
    return (
        f"postgresql://{user}:{password}@{host}:{port}/{quote(database_name, safe='')}"
    )


def test_two_host_spellings_of_one_database_take_one_lock(tmp_path: Path) -> None:
    settings = dict(connection.settings_dict)
    original_host = str(settings.get("HOST") or "localhost")
    alternate_host = _alternate_host(original_host)
    first = _resolved(original_host)
    second = _resolved(alternate_host)

    assert _lifecycle_advisory_lock_key(settings) == _lifecycle_advisory_lock_key(
        {**settings, "HOST": alternate_host}
    )

    with lifecycle_lease(tmp_path, settings, resolved_connection=first):
        with pytest.raises(BackupLockError, match="already in progress"):
            with lifecycle_lease(tmp_path, settings, resolved_connection=second):
                pass  # pragma: no cover - the second session must be refused

    # The first session released the lock, so the other spelling can take it.
    with lifecycle_lease(tmp_path, settings, resolved_connection=second):
        pass


def test_catalog_maintenance_lease_contends_with_lifecycle_lease_across_hosts(
    tmp_path: Path,
) -> None:
    settings = dict(connection.settings_dict)
    original_host = str(settings.get("HOST") or "localhost")
    alternate_host = _alternate_host(original_host)
    alternate = {**settings, "HOST": alternate_host}
    second = _resolved(alternate_host)

    with catalog_maintenance_lease(tmp_path, settings):
        with pytest.raises(
            BackupLockError,
            match="backup maintenance operation is already in progress",
        ):
            with lifecycle_lease(tmp_path, alternate, resolved_connection=second):
                pass  # pragma: no cover - the competing session must be refused

    with lifecycle_lease(tmp_path, alternate, resolved_connection=second):
        pass


def test_catalog_maintenance_lease_reuses_its_own_alias_session(
    tmp_path: Path,
) -> None:
    settings = dict(connection.settings_dict)
    original_host = str(settings.get("HOST") or "localhost")
    alternate_host = _alternate_host(original_host)
    alternate = {**settings, "HOST": alternate_host}

    with catalog_maintenance_lease(tmp_path, settings) as outer:
        with catalog_maintenance_lease(tmp_path, alternate) as inner:
            assert inner is outer
        with pytest.raises(
            BackupLockError,
            match="backup maintenance operation is already in progress",
        ):
            with lifecycle_lease(
                tmp_path,
                alternate,
                resolved_connection=_resolved(alternate_host),
            ):
                pass  # pragma: no cover - the held outer lease still excludes others

    with lifecycle_lease(
        tmp_path,
        alternate,
        resolved_connection=_resolved(alternate_host),
    ):
        pass


def test_restore_admission_reuses_target_lease_for_same_catalog_source_alias(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = dict(connection.settings_dict)
    original_host = str(settings.get("HOST") or "localhost")
    alternate_host = _alternate_host(original_host)
    database_name = str(settings["NAME"])
    port = str(settings.get("PORT") or "5432")
    user = quote(str(settings.get("USER") or ""), safe="")
    password = quote(str(settings.get("PASSWORD") or ""), safe="")
    authority = f"{user}:{password}@{alternate_host}:{port}"
    source_url = f"postgresql://{authority}/{quote(database_name, safe='')}"
    monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", source_url)
    monkeypatch.delenv("QS_BACKUPS_ALLOW_DB_HOST_ALIAS", raising=False)
    artifact = SimpleNamespace(
        metadata_json={
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": alternate_host,
                "port": port,
                "name": database_name,
            },
            "source_purge_history": [],
        }
    )

    with restore_admission(artifact=artifact, dry_run=False) as (lease, admitted):
        assert lease is not None
        assert admitted is artifact


def test_restore_admission_reuses_target_lease_for_same_server_port_alias(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = dict(connection.settings_dict)
    original_host = str(settings.get("HOST") or "localhost")
    original_port = str(settings.get("PORT") or "5432")
    database_name = str(settings["NAME"])
    with _tcp_proxy(original_host, int(original_port)) as proxy_port:
        source_url = _source_url(
            settings,
            host="127.0.0.1",
            port=str(proxy_port),
        )
        monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", source_url)
        monkeypatch.delenv("QS_BACKUPS_ALLOW_DB_HOST_ALIAS", raising=False)
        artifact = SimpleNamespace(
            metadata_json={
                "source_database_identity": {
                    "engine": "django.db.backends.postgresql",
                    "host": "127.0.0.1",
                    "port": str(proxy_port),
                    "name": database_name,
                },
                "source_purge_history": [],
            }
        )
        target_settings = {
            **settings,
            "HOST": "127.0.0.1",
            "PORT": original_port,
        }

        with restore_admission(
            artifact=artifact,
            target_settings=target_settings,
            dry_run=False,
        ) as (lease, admitted):
            assert lease is not None
            assert admitted is artifact


def test_restore_admission_does_not_reuse_lease_for_independent_server(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secondary_admin_url = os.environ.get("_QS_TEST_SECONDARY_POSTGRES_URL", "").strip()
    if not secondary_admin_url:
        pytest.skip("requires _QS_TEST_SECONDARY_POSTGRES_URL independent server")
    from psycopg2.extensions import parse_dsn

    settings = dict(connection.settings_dict)
    database_name = str(settings["NAME"])
    with _secondary_same_name_url(
        secondary_admin_url,
        database_name,
    ) as secondary_url:
        parsed = parse_dsn(secondary_url)
        secondary_host = str(parsed.get("host") or "localhost").lower()
        secondary_port = str(parsed.get("port") or "5432")
        monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", secondary_url)
        monkeypatch.delenv("QS_BACKUPS_ALLOW_DB_HOST_ALIAS", raising=False)
        artifact = SimpleNamespace(
            metadata_json={
                "source_database_identity": {
                    "engine": "django.db.backends.postgresql",
                    "host": secondary_host,
                    "port": secondary_port,
                    "name": database_name,
                },
                "source_purge_history": [],
            }
        )
        secondary_settings = {
            **settings,
            "HOST": secondary_host,
            "PORT": secondary_port,
        }
        competing = psycopg2.connect(secondary_url)
        competing.autocommit = True
        try:
            with competing.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_try_advisory_lock(%s)",
                    (_lifecycle_advisory_lock_key(secondary_settings),),
                )
                assert cursor.fetchone()[0] is True
            with pytest.raises(
                BackupLockError,
                match="backup maintenance operation is already in progress",
            ):
                with restore_admission(artifact=artifact, dry_run=False):
                    pass  # pragma: no cover - independent server must not reuse target lease
        finally:
            competing.close()


def test_restore_admission_requires_physical_proof_before_reusing_alias(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = dict(connection.settings_dict)
    original_host = str(settings.get("HOST") or "localhost")
    alternate_host = _alternate_host(original_host)
    database_name = str(settings["NAME"])
    port = str(settings.get("PORT") or "5432")
    user = quote(str(settings.get("USER") or ""), safe="")
    password = quote(str(settings.get("PASSWORD") or ""), safe="")
    source_url = (
        f"postgresql://{user}:{password}@{alternate_host}:{port}/"
        f"{quote(database_name, safe='')}"
    )
    monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", source_url)
    monkeypatch.delenv("QS_BACKUPS_ALLOW_DB_HOST_ALIAS", raising=False)
    artifact = SimpleNamespace(
        metadata_json={
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": alternate_host,
                "port": port,
                "name": database_name,
            },
            "source_purge_history": [],
        }
    )

    with (
        catalog_maintenance_lease(tmp_path, settings),
        patch(
            "quickscale_core.dr_engine._catalog_boundary._lease_reaches_same_catalog",
            return_value=False,
        ),
        pytest.raises(
            BackupLockError,
            match="backup maintenance operation is already in progress",
        ),
    ):
        with restore_admission(artifact=artifact, dry_run=False):
            pass  # pragma: no cover - an unproven alias must not reuse the lease


class _StallHandler(socketserver.BaseRequestHandler):
    """Accept one connection, then stay silent without forwarding it."""

    def handle(self) -> None:
        try:
            while True:
                readable, _, _ = select.select([self.request], [], [], 30)
                if not readable:
                    return
                if not self.request.recv(65536):
                    return
        except OSError:
            return


@contextmanager
def _stalled_proxy() -> Iterator[int]:
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _StallHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield int(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_alias_probe_stalled_proxy_times_out_without_reuse() -> None:
    import time

    from quickscale_core.dr_engine import _catalog_boundary

    settings = dict(connection.settings_dict)
    with _stalled_proxy() as stall_port:
        candidate = {**settings, "HOST": "127.0.0.1", "PORT": str(stall_port)}
        with catalog_maintenance_lease() as held_lease:
            started = time.monotonic()
            result = _catalog_boundary._lease_reaches_same_catalog(
                held_lease, candidate
            )
            elapsed = time.monotonic() - started

    assert result is False
    assert elapsed < 20


class _ForwardThenStallHandler(socketserver.BaseRequestHandler):
    """Forward PostgreSQL startup, then stop relaying server bytes."""

    def handle(self) -> None:
        target_host, target_port = self.server.target  # type: ignore[attr-defined]
        try:
            upstream = socket.create_connection((target_host, target_port), timeout=10)
        except OSError:
            return
        client_buffer = b""
        expect_one_byte_reply = False
        one_byte_consumed = False
        framed_started = False
        buffer = b""
        stalled = False
        try:
            self.server.ready_forwarded = False  # type: ignore[attr-defined]
            sockets = [self.request, upstream]
            while True:
                readable, _, _ = select.select(sockets, [], [], 30)
                if not readable:
                    return
                for source in readable:
                    data = source.recv(65536)
                    if not data:
                        return
                    if source is self.request:
                        if not framed_started and len(client_buffer) < 8:
                            client_buffer += data
                            if len(client_buffer) >= 8:
                                code = int.from_bytes(client_buffer[4:8], "big")
                                expect_one_byte_reply = code in (80877103, 80877104)
                        upstream.sendall(data)
                        continue
                    buffer += data
                    if expect_one_byte_reply and not one_byte_consumed:
                        if not buffer:
                            continue
                        if not stalled:
                            self.request.sendall(buffer[:1])
                        buffer = buffer[1:]
                        one_byte_consumed = True
                    framed_started = True
                    while len(buffer) >= 5:
                        message_length = int.from_bytes(buffer[1:5], "big")
                        total = 1 + message_length
                        if len(buffer) < total:
                            break
                        chunk, buffer = buffer[:total], buffer[total:]
                        if not stalled:
                            self.request.sendall(chunk)
                            if chunk[:1] == b"Z":
                                self.server.ready_forwarded = True  # type: ignore[attr-defined]
                                stalled = True
        except OSError:
            return
        finally:
            upstream.close()


@contextmanager
def _forward_then_stall_proxy(host: str, port: int) -> Iterator[tuple[int, Any]]:
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _ForwardThenStallHandler)
    server.daemon_threads = True
    server.target = (host, port)  # type: ignore[attr-defined]
    server.ready_forwarded = False  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield int(server.server_address[1]), server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_alias_probe_post_startup_stall_times_out_without_reuse() -> None:
    import time

    from quickscale_core.dr_engine import _catalog_boundary

    settings = dict(connection.settings_dict)
    original_host = str(settings.get("HOST") or "localhost")
    original_port = int(settings.get("PORT") or 5432)
    with _forward_then_stall_proxy(original_host, original_port) as (
        stall_port,
        proxy_server,
    ):
        candidate = {**settings, "HOST": "127.0.0.1", "PORT": str(stall_port)}
        with catalog_maintenance_lease() as held_lease:
            started = time.monotonic()
            result = _catalog_boundary._lease_reaches_same_catalog(
                held_lease, candidate
            )
            elapsed = time.monotonic() - started

    assert result is False
    assert elapsed < 20
    assert proxy_server.ready_forwarded is True


def test_live_legacy_file_lease_blocks_the_database_lock(tmp_path: Path) -> None:
    settings = dict(connection.settings_dict)
    legacy_path = _acquire_backup_lock(
        lifecycle_lease_directory(tmp_path, settings),
        lock_filename=_LIFECYCLE_LOCK_FILENAME,
    )
    try:
        with pytest.raises(BackupLockError, match="already in progress"):
            with lifecycle_lease(tmp_path, settings):
                pass  # pragma: no cover - the old holder must still block
    finally:
        _release_backup_lock(legacy_path)
