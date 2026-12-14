"""Backend-specific controls for the kit's report throttle budget.

The generated production settings select Redis when ``REDIS_URL`` is set and
Django's database cache otherwise.  The database-cache controls run in
subprocesses with a temporary SQLite database (and, when
``_QS_UI_TEST_POSTGRES_ADMIN_URL`` and ``_QS_UI_TEST_POSTGRES_URL`` name an
owned PostgreSQL cluster and restricted serving role, a separate-owner
PostgreSQL control) so the kit's normal DB-free unit settings stay untouched.
The Redis control drives Django's real ``RedisCache`` backend against a
thread-safe in-memory client implementing Redis's atomic SET NX and INCR
contract.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import threading
import types
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlsplit, urlunsplit

import pytest
from django.core.cache import cache
from django.test import Client, override_settings

from quickscale_ui import reporting

REPORT_URL = "/csp-report/"
SHALLOW_REPORT = {"kind": "javascript-error", "message": "boom"}
STRUCTURED_REPORT = {
    "kind": "javascript-error",
    "message": {"nested": "value"},
}
EXPECTED_BUDGET = 60
EXPECTED_WINDOW_SECONDS = 60
BURST_REQUESTS = EXPECTED_BUDGET + 20
_POSTGRES_URL = os.environ.get("_QS_UI_TEST_POSTGRES_URL")
_POSTGRES_ADMIN_URL = os.environ.get("_QS_UI_TEST_POSTGRES_ADMIN_URL")

_DATABASE_PREAMBLE = """
import datetime
import json
import os
import types
from concurrent.futures import ThreadPoolExecutor

import django

os.environ["DJANGO_SETTINGS_MODULE"] = "reporting_backend_settings"
django.setup()

from django.core.cache import cache
from django.core.management import call_command
from django.test import Client
from quickscale_ui import reporting
from quickscale_ui.models import ClientReportBudget

call_command("migrate", verbosity=0, interactive=False)
call_command("createcachetable", verbosity=0)


def post(payload):
    return Client().post(
        "/csp-report/",
        data=json.dumps(payload),
        content_type="application/json",
    )
"""

_DATABASE_CONCURRENCY_BODY = """
clock = [1000.0]
reporting.time = types.SimpleNamespace(time=lambda: clock[0])
ClientReportBudget.objects.all().delete()

bad = post({"kind": "javascript-error", "message": {"nested": "value"}})
assert bad.status_code == 400, bad.status_code
shallow = post({"kind": "javascript-error", "message": "boom"})
assert shallow.status_code == 204, shallow.status_code
ClientReportBudget.objects.all().delete()

payload = {"kind": "javascript-error", "message": "boom"}


def send(_):
    return post(payload)


with ThreadPoolExecutor(max_workers=8) as pool:
    responses = list(pool.map(send, range(__REQUESTS__)))
statuses = [response.status_code for response in responses]
assert statuses.count(204) == __LIMIT__, (
    statuses.count(204),
    sorted(set(statuses)),
)
assert statuses.count(429) == __REQUESTS__ - __LIMIT__, (
    statuses.count(429),
    sorted(set(statuses)),
)
throttled = next(response for response in responses if response.status_code == 429)
assert throttled["Retry-After"] == "__WINDOW__"
assert throttled["Cache-Control"] == "no-store"
"""

_DATABASE_SQLITE_CONCURRENCY_SCRIPT = (
    _DATABASE_PREAMBLE
    + _DATABASE_CONCURRENCY_BODY
    + """
for index in range(12):
    cache.set(f"pressure:{index}", index, timeout=60)
assert cache.get("pressure:0") is None
assert post(payload).status_code == 429
print("database cache report budget ok")
"""
)

_OWNER_BOOTSTRAP_SCRIPT = """
import os

import django

os.environ["DJANGO_SETTINGS_MODULE"] = "reporting_backend_settings"
django.setup()

from django.core.management import call_command

call_command("migrate", verbosity=0, interactive=False)
call_command("createcachetable", verbosity=0)
print("owner bootstrap ok")
"""

_SERVING_PREAMBLE = """
import datetime
import json
import os
import types
from concurrent.futures import ThreadPoolExecutor

import django

os.environ["DJANGO_SETTINGS_MODULE"] = "reporting_backend_settings"
django.setup()

from django.db import connection
from django.test import Client
from quickscale_ui import reporting
from quickscale_ui.models import ClientReportBudget


def post(payload):
    return Client().post(
        "/csp-report/",
        data=json.dumps(payload),
        content_type="application/json",
    )


with connection.cursor() as cursor:
    cursor.execute(
        "SELECT tableowner FROM pg_tables "
        "WHERE tablename = 'quickscale_ui_clientreportbudget'"
    )
    assert cursor.fetchone() == ("__OWNER_ROLE__",)
    cursor.execute(
        "SELECT has_table_privilege(current_user, "
        "'quickscale_ui_clientreportbudget', "
        "'SELECT,INSERT,UPDATE,DELETE')"
    )
    assert cursor.fetchone() == (True,)
    cursor.execute(
        "SELECT current_user, rolsuper, rolbypassrls FROM pg_roles "
        "WHERE rolname = current_user"
    )
    current_user, is_super, bypass_rls = cursor.fetchone()
    assert current_user == "__SERVING_ROLE__", current_user
    assert is_super is False and bypass_rls is False
"""

_POSTGRES_SERVING_SCRIPT = (
    _SERVING_PREAMBLE
    + _DATABASE_CONCURRENCY_BODY
    + """
print("postgresql database cache report budget ok")
"""
)

_DATABASE_ROLLOVER_SCRIPT = (
    _DATABASE_PREAMBLE
    + """
clock = [1000.0]
reporting.time = types.SimpleNamespace(time=lambda: clock[0])
ClientReportBudget.objects.all().delete()
payload = {"kind": "javascript-error", "message": "boom"}
for _ in range(__LIMIT__):
    assert post(payload).status_code == 204
assert post(payload).status_code == 429
clock[0] += __WINDOW__
assert post(payload).status_code == 204
print("database cache rollover ok")
"""
)

_DATABASE_RETENTION_SCRIPT = (
    _DATABASE_PREAMBLE
    + """
state = {"now": datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)}
reporting.time = types.SimpleNamespace(
    time=lambda: state["now"].timestamp()
)
reporting.timezone = types.SimpleNamespace(now=lambda: state["now"])
ClientReportBudget.objects.all().delete()
payload = {"kind": "javascript-error", "message": "boom"}
for index in range(5):
    assert post(payload).status_code == 204
    if index < 4:
        state["now"] += datetime.timedelta(seconds=__WINDOW__)
assert ClientReportBudget.objects.count() == 2
assert not ClientReportBudget.objects.filter(
    expires_at__lte=state["now"]
).exists()
state["now"] += datetime.timedelta(seconds=__WINDOW__)
assert post(payload).status_code == 204
assert ClientReportBudget.objects.count() == 2
assert not ClientReportBudget.objects.filter(
    expires_at__lte=state["now"]
).exists()
live = ClientReportBudget.objects.get(
    budget_key=reporting._throttle_key(
        type("Request", (), {"user": None, "META": {"REMOTE_ADDR": "127.0.0.1"}})(),
        state["now"].timestamp(),
    )
)
assert live.report_count == 1
print("database cache retention ok")
"""
)


@pytest.fixture(autouse=True)
def clear_reporting_cache() -> None:
    cache.clear()
    yield
    cache.clear()


def _post_json(payload: Any) -> Any:
    return Client().post(
        REPORT_URL,
        data=json.dumps(payload),
        content_type="application/json",
    )


def _kit_source() -> Path:
    return Path(__file__).resolve().parents[1] / "src"


def _replace_script(script: str) -> str:
    return (
        script.replace("__LIMIT__", str(EXPECTED_BUDGET))
        .replace("__REQUESTS__", str(BURST_REQUESTS))
        .replace("__WINDOW__", str(EXPECTED_WINDOW_SECONDS))
    )


def _run_script(
    tmp_path: Path,
    script: str,
    settings_text: str,
    extra_environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "reporting_backend_settings.py").write_text(
        settings_text, encoding="utf-8"
    )
    environment = dict(os.environ)
    environment["DJANGO_SETTINGS_MODULE"] = "reporting_backend_settings"
    environment["PYTHONPATH"] = os.pathsep.join(
        [str(tmp_path), str(_kit_source()), environment.get("PYTHONPATH", "")]
    ).rstrip(os.pathsep)
    if extra_environment:
        environment.update(extra_environment)
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [sys.executable, "-c", _replace_script(script)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env=environment,
        timeout=300,
        check=False,
    )
    assert result.returncode == 0, (
        f"backend report budget failed:\nstdout: {result.stdout}\n"
        f"stderr: {result.stderr}"
    )
    return result


def _sqlite_settings(database: Path) -> str:
    return textwrap.dedent(
        f"""
        SECRET_KEY = "reporting-backend-test-secret"
        DEBUG = False
        ALLOWED_HOSTS = ["*"]
        USE_TZ = True
        DATABASES = {{
            "default": {{
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": {str(database)!r},
                "OPTIONS": {{"timeout": 30}},
            }}
        }}
        CACHES = {{
            "default": {{
                "BACKEND": "django.core.cache.backends.db.DatabaseCache",
                "LOCATION": "django_cache_table",
                "OPTIONS": {{"MAX_ENTRIES": 5, "CULL_FREQUENCY": 2}},
            }}
        }}
        INSTALLED_APPS = ["quickscale_ui"]
        MIDDLEWARE = []
        ROOT_URLCONF = "quickscale_ui.urls"
        """
    )


def _postgres_settings(url: str) -> str:
    parts = urlsplit(url)
    return textwrap.dedent(
        f"""
        SECRET_KEY = "reporting-backend-test-secret"
        DEBUG = False
        ALLOWED_HOSTS = ["*"]
        USE_TZ = True
        DATABASES = {{
            "default": {{
                "ENGINE": "django.db.backends.postgresql",
                "NAME": {unquote(parts.path.lstrip("/"))!r},
                "USER": {unquote(parts.username or "")!r},
                "PASSWORD": {unquote(parts.password or "")!r},
                "HOST": {parts.hostname or ""!r},
                "PORT": {str(parts.port or 5432)!r},
            }}
        }}
        CACHES = {{
            "default": {{
                "BACKEND": "django.core.cache.backends.db.DatabaseCache",
                "LOCATION": "django_cache_table",
            }}
        }}
        INSTALLED_APPS = ["quickscale_ui"]
        MIDDLEWARE = []
        ROOT_URLCONF = "quickscale_ui.urls"
        """
    )


def test_database_cache_concurrent_reports_stay_within_the_budget(
    tmp_path: Path,
) -> None:
    _run_script(
        tmp_path,
        _DATABASE_SQLITE_CONCURRENCY_SCRIPT,
        _sqlite_settings(tmp_path / "report_budget.sqlite3"),
    )


def test_database_cache_budget_rotates_with_the_window(tmp_path: Path) -> None:
    _run_script(
        tmp_path,
        _DATABASE_ROLLOVER_SCRIPT,
        _sqlite_settings(tmp_path / "report_rollover.sqlite3"),
    )


def test_database_cache_reclaims_expired_report_budgets(tmp_path: Path) -> None:
    _run_script(
        tmp_path,
        _DATABASE_RETENTION_SCRIPT,
        _sqlite_settings(tmp_path / "report_retention.sqlite3"),
    )


def _database_url(
    parts: Any,
    *,
    role: str,
    password: str,
    database: str,
) -> str:
    host = parts.hostname or "localhost"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = parts.port or 5432
    credentials = role if not password else f"{role}:{quote(password, safe='')}"
    return urlunsplit(
        ("postgresql", f"{credentials}@{host}:{port}", f"/{database}", "", "")
    )


@pytest.mark.skipif(
    not (_POSTGRES_URL and _POSTGRES_ADMIN_URL),
    reason=(
        "set _QS_UI_TEST_POSTGRES_ADMIN_URL and _QS_UI_TEST_POSTGRES_URL to "
        "an owned PostgreSQL cluster and restricted serving role"
    ),
)
def test_postgresql_database_cache_runs_with_owner_and_runtime_grants(
    tmp_path: Path,
) -> None:
    """Run as a separate restricted role granted the shipped runtime policy.

    Set ``_QS_UI_TEST_POSTGRES_ADMIN_URL`` to an owner-capable connection on
    the owned cluster and ``_QS_UI_TEST_POSTGRES_URL`` to the restricted
    serving role.  The shipped grant statements run as the DDL owner before
    migrations and the cache table, matching predeploy; the serving role must
    not own the budget table and a missing default table grant must deny it.
    """
    assert _POSTGRES_ADMIN_URL is not None
    assert _POSTGRES_URL is not None
    import psycopg2
    from psycopg2 import errors, sql

    from quickscale_core.generator.runtime_database import (
        render_runtime_db_grant_statements,
    )

    admin_parts = urlsplit(_POSTGRES_ADMIN_URL)
    serving_parts = urlsplit(_POSTGRES_URL)
    admin_user = unquote(admin_parts.username or "postgres")
    admin_password = unquote(admin_parts.password or "")
    serving_role = unquote(serving_parts.username or "")
    suffix = f"qs_ui_{uuid.uuid4().hex[:12]}"
    owner_role = f"{suffix}_owner"
    granted_database = f"{suffix}_granted"
    missing_grant_database = f"{suffix}_missing"
    admin_connection = psycopg2.connect(
        host=admin_parts.hostname or "localhost",
        port=admin_parts.port or 5432,
        user=admin_user,
        password=admin_password,
        dbname=unquote(admin_parts.path.lstrip("/")) or "postgres",
    )
    admin_connection.autocommit = True
    try:
        with admin_connection.cursor() as cursor:
            cursor.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT "
                    "NOCREATEDB NOCREATEROLE"
                ).format(sql.Identifier(owner_role))
            )
            for database in (granted_database, missing_grant_database):
                cursor.execute(
                    sql.SQL("CREATE DATABASE {} OWNER {}").format(
                        sql.Identifier(database), sql.Identifier(owner_role)
                    )
                )
        for database, include_default_table_grants in (
            (granted_database, True),
            (missing_grant_database, False),
        ):
            owner_connection = psycopg2.connect(
                host=admin_parts.hostname or "localhost",
                port=admin_parts.port or 5432,
                user=owner_role,
                password="",
                dbname=database,
            )
            owner_connection.autocommit = True
            try:
                with owner_connection.cursor() as cursor:
                    for statement in render_runtime_db_grant_statements(
                        role=serving_role, database=database
                    ):
                        if (
                            not include_default_table_grants
                            and "ALTER DEFAULT PRIVILEGES" in statement
                            and "ON TABLES" in statement
                        ):
                            continue
                        cursor.execute(statement)
            finally:
                owner_connection.close()
        serving_script = _POSTGRES_SERVING_SCRIPT.replace(
            "__OWNER_ROLE__", owner_role
        ).replace("__SERVING_ROLE__", serving_role)
        serving_password = unquote(serving_parts.password or "")
        _run_script(
            tmp_path / "granted_owner",
            _OWNER_BOOTSTRAP_SCRIPT,
            _postgres_settings(
                _database_url(
                    admin_parts,
                    role=owner_role,
                    password="",
                    database=granted_database,
                )
            ),
        )
        _run_script(
            tmp_path / "granted_serving",
            serving_script,
            _postgres_settings(
                _database_url(
                    serving_parts,
                    role=serving_role,
                    password=serving_password,
                    database=granted_database,
                )
            ),
        )
        _run_script(
            tmp_path / "missing_owner",
            _OWNER_BOOTSTRAP_SCRIPT,
            _postgres_settings(
                _database_url(
                    admin_parts,
                    role=owner_role,
                    password="",
                    database=missing_grant_database,
                )
            ),
        )
        missing_connection = psycopg2.connect(
            host=serving_parts.hostname or "localhost",
            port=serving_parts.port or 5432,
            user=serving_role,
            password=serving_password,
            dbname=missing_grant_database,
        )
        try:
            with missing_connection.cursor() as cursor:
                cursor.execute(
                    "SELECT has_table_privilege(current_user, "
                    "'quickscale_ui_clientreportbudget', 'INSERT')"
                )
                assert cursor.fetchone() == (False,)
            with pytest.raises(errors.InsufficientPrivilege):
                with missing_connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO quickscale_ui_clientreportbudget "
                        "(budget_key, report_count, expires_at) "
                        "VALUES (%s, 1, now())",
                        ["missing-grant-control"],
                    )
        finally:
            missing_connection.close()
    finally:
        try:
            with admin_connection.cursor() as cursor:
                for database in (granted_database, missing_grant_database):
                    cursor.execute(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = %s AND pid <> pg_backend_pid()",
                        [database],
                    )
                    cursor.execute(
                        sql.SQL("DROP DATABASE IF EXISTS {}").format(
                            sql.Identifier(database)
                        )
                    )
                cursor.execute(
                    sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(owner_role))
                )
        finally:
            admin_connection.close()


class _FakeConnectionPool:
    """Stand-in for the Redis connection pool the backend asks for."""

    @classmethod
    def from_url(cls, url: str, **options: Any) -> _FakeConnectionPool:
        del url, options
        return cls()


class _FakeRedisClient:
    """A thread-safe in-memory client for the Redis commands the cache uses."""

    def __init__(self, store: dict[Any, Any], lock: Any, **_: Any) -> None:
        self._store = store
        self._lock = lock

    def set(
        self,
        key: Any,
        value: Any,
        ex: int | None = None,
        nx: bool = False,
    ) -> bool | None:
        del ex
        with self._lock:
            if nx and key in self._store:
                return None
            self._store[key] = value
            return True

    def get(self, key: Any) -> Any:
        with self._lock:
            return self._store.get(key)

    def delete(self, *keys: Any) -> int:
        with self._lock:
            removed = 0
            for key in keys:
                if key in self._store:
                    del self._store[key]
                    removed += 1
            return removed

    def exists(self, key: Any) -> int:
        with self._lock:
            return int(key in self._store)

    def incr(self, key: Any, delta: int = 1) -> int:
        with self._lock:
            if key not in self._store:
                raise ValueError(f"Key {key!r} not found.")
            self._store[key] = int(self._store[key]) + int(delta)
            return self._store[key]

    def mget(self, keys: list[Any]) -> list[Any]:
        with self._lock:
            return [self._store.get(key) for key in keys]

    def expire(self, key: Any, timeout: int) -> int:
        del timeout
        with self._lock:
            return int(key in self._store)

    def persist(self, key: Any) -> int:
        with self._lock:
            return int(key in self._store)

    def flushdb(self) -> bool:
        with self._lock:
            self._store.clear()
            return True


def _fake_redis_module() -> tuple[types.ModuleType, types.ModuleType]:
    store: dict[Any, Any] = {}
    lock = threading.RLock()

    class FakeRedis(_FakeRedisClient):
        def __init__(self, connection_pool: Any = None, **options: Any) -> None:
            del connection_pool
            super().__init__(store, lock, **options)

    module = types.ModuleType("redis")
    module.Redis = FakeRedis  # type: ignore[attr-defined]
    module.ConnectionPool = _FakeConnectionPool  # type: ignore[attr-defined]
    connection = types.ModuleType("redis.connection")
    connection.DefaultParser = object  # type: ignore[attr-defined]
    module.connection = connection  # type: ignore[attr-defined]
    return module, connection


_REDIS_SETTINGS = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": "redis://localhost:6379/0",
    }
}


def _use_fake_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    module, connection = _fake_redis_module()
    monkeypatch.setitem(sys.modules, "redis", module)
    monkeypatch.setitem(sys.modules, "redis.connection", connection)


def test_redis_cache_concurrent_reports_stay_within_the_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use_fake_redis(monkeypatch)
    monkeypatch.setattr(reporting, "time", types.SimpleNamespace(time=lambda: 1000.0))
    with override_settings(CACHES=_REDIS_SETTINGS):
        cache.clear()
        assert _post_json(STRUCTURED_REPORT).status_code == 400
        assert _post_json(SHALLOW_REPORT).status_code == 204
        cache.clear()

        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(
                pool.map(
                    lambda _index: _post_json(SHALLOW_REPORT),
                    range(BURST_REQUESTS),
                )
            )
        statuses = [response.status_code for response in responses]
        assert statuses.count(204) == EXPECTED_BUDGET
        assert statuses.count(429) == BURST_REQUESTS - EXPECTED_BUDGET
        throttled = next(
            response for response in responses if response.status_code == 429
        )
        assert throttled["Retry-After"] == str(EXPECTED_WINDOW_SECONDS)
        assert throttled["Cache-Control"] == "no-store"


def test_redis_cache_budget_rotates_with_the_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use_fake_redis(monkeypatch)
    clock = [1000.0]
    monkeypatch.setattr(reporting, "time", types.SimpleNamespace(time=lambda: clock[0]))
    with override_settings(CACHES=_REDIS_SETTINGS):
        cache.clear()
        for _ in range(EXPECTED_BUDGET):
            assert _post_json(SHALLOW_REPORT).status_code == 204
        assert _post_json(SHALLOW_REPORT).status_code == 429
        clock[0] += EXPECTED_WINDOW_SECONDS
        assert _post_json(SHALLOW_REPORT).status_code == 204


def test_report_budget_constants_match_the_documented_limits() -> None:
    assert reporting.REPORT_RATE_LIMIT == EXPECTED_BUDGET
    assert reporting.REPORT_RATE_WINDOW_SECONDS == EXPECTED_WINDOW_SECONDS
