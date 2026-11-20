"""Privileged database connection resolution for backup capture and restore.

The generated runtime role is deliberately restricted (``NOSUPERUSER`` and
``NOBYPASSRLS``).  It cannot dump a FORCE-RLS tenant table, because ``pg_dump``
turns ``row_security`` off, and it cannot restore objects owned by the migration
role.  Backup operations therefore resolve their own privileged connection for
the one command that needs it instead of reusing Django's serving connection.

Resolution order for a PostgreSQL project:

1. ``QS_BACKUPS_DB_URL`` — an optional dedicated backup role.
2. ``DATABASE_URL`` — the superuser connection the deployment already uses for
   migrations and other privileged commands.
3. Django's default connection — accepted for SQLite and for a PostgreSQL role
   that is already privileged.

The resolved URL never enters the serving process's Django ``DATABASES`` and is
never exported to serving workers: it reaches only child processes — the
``pg_dump``/``pg_restore`` command and, after a DR snapshot restore, the fresh
privileged migration child bound to the same target.

The process's privilege and credential scope belongs to
``quickscale_core.runtime.privilege``.  A process that declares itself the
serving web service (``QS_SERVING_PROCESS=1``) is refused before any credential
source is read: an inherited ``DATABASE_URL`` or a project ``.env`` file cannot
turn the web worker into a maintenance client.  Only a separate operator
process (which may label itself with ``QS_MAINTENANCE_JOB`` for diagnostics)
resolves the maintenance connection, and this module routes that decision
through the one runtime owner.

The retired ``QUICKSCALE_BACKUP_DATABASE_URL`` and ``QS_BACKUP_DATABASE_URL``
names are refused, not read: they differ from the backups family by one letter,
so a deployment left on an old name would otherwise fall through to
``DATABASE_URL`` under different credentials.  Rename it to
``QS_BACKUPS_DB_URL`` and delete the old name.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from django.conf import settings as _django_settings
from django.db import connections as _django_connections

import quickscale_core.dr_engine.primitives as _primitives
from quickscale_core.runtime.privilege import (
    MaintenanceCredentialError,
    require_maintenance_credentials,
)

_POSTGRESQL_ENGINE = "django.db.backends.postgresql"
_BACKUP_DB_URL_ENV_VAR = "QS_BACKUPS_DB_URL"
_RETIRED_BACKUP_DB_URL_ENV_VARS = (
    "QUICKSCALE_BACKUP_DATABASE_URL",
    "QS_BACKUP_DATABASE_URL",
)
_DB_URL_ENV_VAR = "DATABASE_URL"
_ALLOW_DB_HOST_ALIAS_ENV_VAR = "QS_BACKUPS_ALLOW_DB_HOST_ALIAS"
_TARGET_RUNTIME_DB_URL_ENV_VARS = (
    "QS_BACKUPS_DB_URL",
    "DATABASE_PUBLIC_URL",
    "DATABASE_URL",
)

#: The URL parameters that become Django connection ``OPTIONS``.  The one
#: translation table in ``primitives`` owns the libpq environment variable each
#: one becomes, so a URL and a Django connection share one TLS posture.
_URL_OPTION_PARAMETERS = frozenset(_primitives._LIBPQ_OPTION_ENVIRONMENT_VARIABLES)

_URL_PARAMETERS = frozenset(
    {"user", "password", "dbname", "host", "port", *_URL_OPTION_PARAMETERS}
)

_NOT_OWNED_TABLE_COUNT_SQL = """
SELECT count(*)
FROM pg_catalog.pg_class AS relation
JOIN pg_catalog.pg_namespace AS namespace
  ON namespace.oid = relation.relnamespace
WHERE relation.relkind IN ('r', 'p')
  AND namespace.nspname NOT IN ('pg_catalog', 'information_schema')
  AND relation.relowner <> (
      SELECT role.oid FROM pg_catalog.pg_roles AS role
      WHERE role.rolname = current_user
  )
"""


@dataclass(frozen=True)
class ResolvedBackupConnection:
    """One resolved dump/restore connection and where it came from."""

    settings: dict[str, Any]
    url: str | None
    source: str


def _resolve_backup_connection(
    default_settings: Mapping[str, Any],
) -> ResolvedBackupConnection:
    """Resolve the connection the DR engine uses for dump and restore.

    A non-PostgreSQL project keeps its default connection.  A PostgreSQL
    project prefers an explicit backup URL, then the superuser ``DATABASE_URL``;
    the caller's privilege check decides whether the default connection is an
    acceptable last resort.
    """
    engine = str(default_settings.get("ENGINE") or "").strip()
    if _primitives._database_engine_family(engine) != "postgresql":
        return ResolvedBackupConnection(dict(default_settings), None, "default")

    _refuse_retired_backup_db_url()

    for environment_variable in (
        _BACKUP_DB_URL_ENV_VAR,
        _DB_URL_ENV_VAR,
    ):
        database_url = _read_configuration_value(environment_variable)
        if database_url:
            return ResolvedBackupConnection(
                _postgresql_settings_from_url(
                    database_url,
                    environment_variable=environment_variable,
                ),
                database_url,
                environment_variable,
            )

    return ResolvedBackupConnection(dict(default_settings), None, "default")


def _parse_error_reason(exc: BaseException) -> str:
    """Describe a libpq parse failure without repeating its message.

    libpq quotes the offending URL fragment in its parse errors, so the raw
    message can contain the whole URL and its password.  Known error shapes map
    to one fixed phrase; an unknown shape keeps only the exception class so the
    diagnostic stays useful without echoing operator-supplied text.
    """
    message = str(exc).lower()
    if "percent" in message:
        return "invalid percent-encoded token"
    if "matching" in message and "ipv6" in message:
        return "unmatched IPv6 host bracket"
    if "key/value separator" in message:
        return "missing query-parameter separator"
    if 'missing "="' in message:
        return "missing parameter separator"
    if "query parameter" in message:
        return "invalid query parameter"
    return "parse error"


def _database_port(value: Any) -> str:
    """Return a comparable PostgreSQL port, defaulting an absent one to 5432."""
    text = str(value or "").strip()
    return text or "5432"


def _ensure_backup_connection_matches_default_database(
    connection: ResolvedBackupConnection,
    default_settings: Mapping[str, Any],
    *,
    operation: str,
) -> None:
    """Refuse a backup connection that names a different database target.

    The capture preflight reads Django's default connection, while the dump and
    restore child processes use the resolved privileged connection.  The two
    must name the same database or the artifact records one database's applied
    migrations as the schema of another.  A different database name always
    refuses.  A different host or port refuses unless the operator opts in with
    ``QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1`` for a documented proxy alias; the
    database name must still match.
    """
    if connection.url is None:
        return
    if (
        _primitives._database_engine_family(
            str(connection.settings.get("ENGINE") or "")
        )
        != "postgresql"
    ):
        return

    default_name = str(default_settings.get("NAME") or "").strip()
    resolved_name = str(connection.settings.get("NAME") or "").strip()
    if resolved_name != default_name:
        raise _primitives.BackupConfigurationError(
            f"Backup {operation} refused: {connection.source} names database "
            f"'{resolved_name}', but the default connection names "
            f"'{default_name}'. The migration preflight and the dump must read "
            "the same database."
        )

    if _read_configuration_value(_ALLOW_DB_HOST_ALIAS_ENV_VAR) == "1":
        return

    default_host = str(default_settings.get("HOST") or "").strip().lower()
    resolved_host = str(connection.settings.get("HOST") or "").strip().lower()
    default_port = _database_port(default_settings.get("PORT"))
    resolved_port = _database_port(connection.settings.get("PORT"))
    if resolved_host == default_host and resolved_port == default_port:
        return

    raise _primitives.BackupConfigurationError(
        f"Backup {operation} refused: {connection.source} names database "
        f"'{resolved_name}' at {resolved_host or 'a local socket'}:"
        f"{resolved_port}, but the default connection uses "
        f"{default_host or 'a local socket'}:{default_port}. Set "
        f"{_ALLOW_DB_HOST_ALIAS_ENV_VAR}=1 only when the backup host and port "
        "are documented proxy aliases of the default database; the database "
        "name must still match."
    )


def _postgresql_settings_from_url(
    database_url: str,
    *,
    environment_variable: str,
) -> dict[str, Any]:
    """Parse one libpq URL into the Django connection settings the tools use.

    ``psycopg2.extensions.parse_dsn`` is libpq's own parser, so a
    percent-encoded password, an IPv6 host, and ``?sslmode=require`` are read
    exactly as the application connection reads them.  A parameter the dump
    and restore commands cannot carry is refused rather than silently dropped.
    """
    try:
        from psycopg2 import ProgrammingError
        from psycopg2.extensions import parse_dsn
    except ImportError as exc:  # pragma: no cover - generated projects pin psycopg2
        raise _primitives.BackupConfigurationError(
            f"{environment_variable} requires psycopg2 to parse the connection URL."
        ) from exc

    try:
        parameters = parse_dsn(database_url)
    except (ProgrammingError, ValueError) as exc:
        raise _primitives.BackupConfigurationError(
            f"{environment_variable} is not a valid PostgreSQL connection URL "
            f"({type(exc).__name__}: {_parse_error_reason(exc)})."
        ) from None

    unsupported = sorted(set(parameters) - _URL_PARAMETERS)
    if unsupported:
        raise _primitives.BackupConfigurationError(
            f"{environment_variable} carries unsupported connection "
            "parameter(s): " + ", ".join(unsupported)
        )

    database_name = str(parameters.get("dbname") or "").strip()
    if not database_name:
        raise _primitives.BackupConfigurationError(
            f"{environment_variable} must name a database "
            "(postgresql://USER:PASSWORD@HOST:PORT/NAME)."
        )

    host = str(parameters.get("host") or "").strip()
    if "," in host:
        raise _primitives.BackupConfigurationError(
            f"{environment_variable} must name exactly one host; "
            f"pg_dump and pg_restore receive one --host value."
        )

    return {
        "ENGINE": _POSTGRESQL_ENGINE,
        "NAME": database_name,
        "USER": str(parameters.get("user") or "").strip(),
        "PASSWORD": str(parameters.get("password") or ""),
        "HOST": host,
        "PORT": str(parameters.get("port") or "").strip(),
        "OPTIONS": {
            parameter: parameters[parameter]
            for parameter in _URL_OPTION_PARAMETERS
            if parameter in parameters
        },
    }


def _ensure_backup_connection_is_privileged(
    connection: ResolvedBackupConnection,
    *,
    operation: str,
) -> None:
    """Refuse a dump or restore the resolved role cannot complete.

    ``operation`` is ``"capture"`` or ``"restore"``.  Both require
    ``SUPERUSER`` or ``BYPASSRLS``: backups never run under the restricted
    runtime role, which cannot dump a FORCE-RLS table because ``pg_dump``
    disables row security.  A restore additionally needs to own every table
    ``pg_restore --clean`` drops and recreates, or be a superuser.  The check
    runs before any snapshot row or destructive step.
    """
    if operation not in {"capture", "restore"}:
        raise ValueError(f"Unsupported backup connection operation {operation!r}")

    engine = str(connection.settings.get("ENGINE") or "").strip()
    if _primitives._database_engine_family(engine) != "postgresql":
        return

    with _open_connection(connection) as cursor:
        cursor.execute(
            "SELECT current_user, rolsuper, rolbypassrls "
            "FROM pg_catalog.pg_roles WHERE rolname = current_user"
        )
        role_row = cursor.fetchone()
        role_name = str(role_row[0]) if role_row else "the current role"
        is_superuser = bool(role_row and role_row[1])
        can_bypass_rls = bool(role_row and role_row[2])

        if not (is_superuser or can_bypass_rls):
            raise _primitives.BackupConfigurationError(
                f"Backup {operation} requires a PostgreSQL role with SUPERUSER "
                f"or BYPASSRLS; role '{role_name}' has neither. Backups never "
                "run under the restricted runtime role, which cannot dump a "
                "FORCE-RLS table or own the objects a restore recreates. Set "
                f"{_BACKUP_DB_URL_ENV_VAR} (preferred) or "
                f"{_DB_URL_ENV_VAR} to the privileged role's connection "
                "string."
            )

        if operation == "restore" and not is_superuser:
            cursor.execute(_NOT_OWNED_TABLE_COUNT_SQL)
            not_owned_count = int(cursor.fetchone()[0])
            if not_owned_count:
                raise _primitives.BackupConfigurationError(
                    "Backup restore requires a PostgreSQL superuser or the "
                    f"owner of every table it recreates; role '{role_name}' "
                    f"does not own {not_owned_count} table(s). Set "
                    f"{_BACKUP_DB_URL_ENV_VAR} (preferred) or "
                    f"{_DB_URL_ENV_VAR} to the migration role's "
                    "connection string."
                )


_SUPPORTED_OPERATIONS = frozenset({"capture", "restore", "lifecycle"})


def _require_maintenance_scope(operation: str) -> None:
    """Refuse maintenance-credential resolution from the serving process.

    The check runs before any credential source is read, so a process that
    declares itself the serving web service cannot discover an inherited
    ``DATABASE_URL``, ``QS_BACKUPS_DB_URL`` or dotenv value.  The DR engine's
    refusal reuses its one configuration-error boundary and never echoes a
    credential value.
    """
    try:
        require_maintenance_credentials(operation)
    except MaintenanceCredentialError as exc:
        raise _primitives.BackupConfigurationError(str(exc)) from None


def resolve_guarded_backup_connection(
    default_settings: Mapping[str, Any],
    *,
    operation: str,
    verify_role: bool = True,
) -> ResolvedBackupConnection:
    """Resolve the DR connection and apply the guards its operation requires.

    Every production caller resolves through this function; the bare
    ``_resolve_backup_connection`` name is private to it.  A process that
    declares itself the serving web service is refused before any credential
    source is read.  The identity guard
    always runs, because a capture, a restore and the lifecycle advisory lock
    must all name the database the project serves.  A dry-run restore passes
    *verify_role* ``False`` so it keeps its deliberate no-role-query variant
    while still refusing a mismatched target.  *operation* is ``"capture"``,
    ``"restore"`` or ``"lifecycle"``; the lifecycle lock skips the role guard
    because a purge or media sync needs a direct session, not the
    capture/restore role.
    """
    if operation not in _SUPPORTED_OPERATIONS:
        raise ValueError(f"Unsupported backup connection operation {operation!r}")
    _require_maintenance_scope(f"Backup {operation}")
    connection = _resolve_backup_connection(default_settings)
    _ensure_backup_connection_matches_default_database(
        connection,
        default_settings,
        operation=operation,
    )
    if verify_role and operation != "lifecycle":
        _ensure_backup_connection_is_privileged(connection, operation=operation)
    return connection


def resolve_target_runtime_connection(
    runtime_settings: Mapping[str, str],
) -> ResolvedBackupConnection | None:
    """Resolve a routed operation's target database from runtime variables.

    A ``quickscale dr`` media sync runs in the source process while writing into
    a target environment's media store.  Its lifecycle lock belongs in that
    target project's database, so the target runtime payload's database URL is
    parsed here.  The target database is intentionally not compared with the
    source default: the two environments name different databases.  A missing
    URL keeps the caller's source database; a malformed URL fails closed.  The
    serving process is refused first: the explicit target payload is another
    maintenance credential, so only a separate operator job reaches it.
    """
    _require_maintenance_scope("Backup target runtime connection")
    for environment_variable in _TARGET_RUNTIME_DB_URL_ENV_VARS:
        database_url = str(runtime_settings.get(environment_variable) or "").strip()
        if not database_url:
            continue
        settings = _postgresql_settings_from_url(
            database_url,
            environment_variable=environment_variable,
        )
        return ResolvedBackupConnection(
            settings=settings,
            url=database_url,
            source=f"target runtime {environment_variable}",
        )
    return None


def _refuse_retired_backup_db_url() -> None:
    """Refuse a retired backup URL instead of falling back to ``DATABASE_URL``.

    The retired name differs from the backups family by one letter, so a
    deployment that kept it would silently connect as the superuser instead of
    the dedicated backup role.  The read is fail-hard: the presence of a
    non-empty old value stops the operation and names the replacement.  A
    misspelling that matches no known name still falls back, as before, but a
    known retired name never does.
    """
    for environment_variable in _RETIRED_BACKUP_DB_URL_ENV_VARS:
        retired_database_url = _read_configuration_value(environment_variable)
        if retired_database_url:
            raise _primitives.BackupConfigurationError(
                f"{environment_variable} is retired and is no longer read. "
                f"Set {_BACKUP_DB_URL_ENV_VAR} to the same value and delete the "
                "old name; there is no fallback read."
            )


def _read_configuration_value(name: str) -> str:
    """Read one connection value the way generated settings read it.

    The process environment wins.  When it is absent, ``python-decouple`` reads
    the generated project's ``.env`` file, exactly as the local and production
    settings do, so a project launched by ``manage.py`` does not silently lose
    its privileged URL.  ``quickscale_core`` does not require decouple: a
    process without it keeps the environment-only behavior.
    """
    value = os.environ.get(name, "").strip()
    if value:
        return value

    try:
        from decouple import AutoConfig
    except ImportError:
        return ""

    try:
        search_path = str(_django_settings.BASE_DIR)
    except Exception:  # noqa: BLE001 - settings may be unconfigured outside Django
        search_path = os.getcwd()
    return str(AutoConfig(search_path=search_path)(name, default="") or "").strip()


@contextmanager
def _open_connection(connection: ResolvedBackupConnection) -> Iterator[Any]:
    """Yield a read-only cursor on the resolved connection, then close it."""
    if connection.url is None:
        with _django_connections["default"].cursor() as cursor:
            yield cursor
        return

    try:
        import psycopg2
    except ImportError as exc:  # pragma: no cover - generated projects pin psycopg2
        raise _primitives.BackupConfigurationError(
            f"{connection.source} requires psycopg2 to verify the connection role."
        ) from exc

    try:
        database_connection = psycopg2.connect(connection.url)
    except psycopg2.Error as exc:
        sqlstate = f", SQLSTATE {exc.pgcode}" if exc.pgcode else ""
        raise _primitives.BackupConfigurationError(
            f"Unable to open the privileged backup connection from "
            f"{connection.source} (psycopg2 {type(exc).__name__}{sqlstate}); "
            "check the host, port, database name and role."
        ) from None

    try:
        with database_connection.cursor() as cursor:
            yield cursor
    finally:
        database_connection.close()
