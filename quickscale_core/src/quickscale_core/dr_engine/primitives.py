"""Snapshot and archive primitives — Django-free DR engine foundation.

These functions are the platform-level snapshot/archive layer defined in
docs/technical/decisions.md § Disaster Recovery Engine Boundary Contract
(F5 / M10), phase F5.2a. They have no Django dependency and may be imported
by the CLI layer, the embeddable backups module, or any future consumer.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from quickscale_core.purge_authority import (
    registered_dump_excluded_tables,
    registered_purge_history_tables,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_REQUIRED_POSTGRESQL_MAJOR: int = 18
_LEADING_MAJOR_VERSION_PATTERN = re.compile(r"^\s*(\d+)")
_ANY_MAJOR_VERSION_PATTERN = re.compile(r"(\d+)")
_POSTGRESQL_CUSTOM_ARCHIVE_MAGIC = b"PGDMP"
_PG_RESTORE_BINARY = "pg_restore"
_ARCHIVE_TABLE_TOC_LINE = re.compile(
    r"^\d+;\s+\d+\s+\d+\s+TABLE\s+(?!DATA\s)(\S+)\s+(\S+)"
)

_SNAPSHOTS_DIRECTORY_NAME = "snapshots"
_SNAPSHOT_DB_DIRECTORY_NAME = "database"
_SNAPSHOT_MEDIA_DIRECTORY_NAME = "media"
_MEDIA_SYNC_MANIFEST_FILENAME = "media-sync-manifest.json"
_ENV_VAR_MANIFEST_FILENAME = "env-var-manifest.json"
_RELEASE_METADATA_FILENAME = "release-metadata.json"
_PROMOTION_VERIFICATION_FILENAME = "promotion-verification.json"
_REQUIRED_SNAPSHOT_SIDECAR_FILENAMES = (
    _MEDIA_SYNC_MANIFEST_FILENAME,
    _ENV_VAR_MANIFEST_FILENAME,
    _RELEASE_METADATA_FILENAME,
    _PROMOTION_VERIFICATION_FILENAME,
)
# Version 2 adds the captured media set under ``media/`` and records it in
# ``media-sync-manifest.json``; version 1 snapshots stay restorable as
# database-only recovery points.
_BACKUP_MANIFEST_VERSION: int = 2
_BACKUP_MANIFEST_VERSION_WITH_MEDIA: int = 2
_SUPPORTED_BACKUP_MANIFEST_VERSIONS: frozenset[int] = frozenset({1, 2})
_PRIVATE_DIRECTORY_MODE: int = 0o700
_PRIVATE_FILE_MODE: int = 0o600

# ---------------------------------------------------------------------------
# Error classes
# ---------------------------------------------------------------------------


class BackupError(Exception):
    """Base error for backup operations."""


class BackupConfigurationError(BackupError):
    """Raised when backup policy settings are invalid for the requested operation."""


_DATABASE_CONNECTION_URL_PATTERN = re.compile(
    r"\b(?:postgresql|postgres)(?:\+[A-Za-z0-9.]+)?://[^\s\"'<>]+",
    re.IGNORECASE,
)


def _redact_database_connection_urls(text: str) -> str:
    """Replace every database connection URL in free-form *text*.

    DR error text and verification sidecars can carry an exception message
    from any layer.  A PostgreSQL URL in that text names a role and may carry
    its password, so the DR surface replaces the whole URL rather than trying
    to strip the userinfo.  The parser's own diagnostics never reach output;
    this is the defense-in-depth pass for messages the DR engine does not
    format itself.
    """
    return _DATABASE_CONNECTION_URL_PATTERN.sub("<redacted-database-url>", text)


# ---------------------------------------------------------------------------
# Protocols
# ---------------------------------------------------------------------------


class ShellCommandRunner(Protocol):
    """Protocol for shell-based backup and restore runners."""

    def __call__(
        self,
        command: Sequence[str],
        *,
        env: dict[str, str] | None = None,
    ) -> None: ...


# ---------------------------------------------------------------------------
# Shared dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BackupPolicySnapshot:
    """Immutable view of the active backup policy."""

    retention_days: int
    naming_prefix: str
    target_mode: str
    local_directory: str
    remote_bucket_name: str
    remote_prefix: str
    remote_endpoint_url: str
    remote_region_name: str
    remote_access_key_id_env_var: str
    remote_secret_access_key_env_var: str
    automation_enabled: bool
    schedule: str

    def resolve_remote_access_key_id(self) -> str:
        """Return the runtime private-remote access key id from the environment.

        The environment-variable name is the declared setting's value; the
        manifest default is the only default (Module Conventions rule 3).
        """
        return os.getenv(self.remote_access_key_id_env_var.strip(), "").strip()

    def resolve_remote_secret_access_key(self) -> str:
        """Return the runtime private-remote secret access key from the environment.

        The environment-variable name is the declared setting's value; the
        manifest default is the only default (Module Conventions rule 3).
        """
        return os.getenv(self.remote_secret_access_key_env_var.strip(), "").strip()


# ---------------------------------------------------------------------------
# PostgreSQL guidance text
# ---------------------------------------------------------------------------


def _postgresql_18_client_tooling_guidance() -> str:
    """Return operator guidance for the PostgreSQL 18 client-tooling contract."""
    return (
        " Install PostgreSQL 18 client tooling via the PGDG apt repository plus "
        "'postgresql-client-18' in Docker/CI runtimes, or run the command in an "
        "environment that already provides PostgreSQL 18 pg_dump/pg_restore. "
        "Existing generated projects must adopt those Docker/CI/E2E file changes "
        "manually because quickscale apply does not rewrite user-owned files."
    )


# ---------------------------------------------------------------------------
# Shell execution
# ---------------------------------------------------------------------------


def _missing_executable_backup_error(executable: str) -> BackupError:
    """Build a consistent missing-executable error for shell-backed operations."""
    hint = ""
    if executable in {"pg_dump", "pg_restore"}:
        hint = _postgresql_18_client_tooling_guidance()
    return BackupError(
        f"Required executable '{executable}' is not installed in this runtime.{hint}"
    )


def _run_shell_command(
    command: Sequence[str],
    *,
    env: dict[str, str] | None = None,
) -> None:
    command_env = os.environ.copy()
    if env:
        command_env.update(env)

    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            list(command),
            capture_output=True,
            check=False,
            text=True,
            env=command_env,
        )
    except FileNotFoundError as exc:
        executable = str(command[0]).strip() if command else "command"
        raise _missing_executable_backup_error(executable) from exc
    if result.returncode != 0:
        stderr = result.stderr.strip() or result.stdout.strip() or "unknown error"
        raise BackupError(f"Command failed: {' '.join(command)} :: {stderr}")


# ---------------------------------------------------------------------------
# Version extraction helpers
# ---------------------------------------------------------------------------


def _extract_leading_major_version(version_text: str | None) -> int | None:
    """Return the leading major version number from a server version string."""
    if not version_text:
        return None

    match = _LEADING_MAJOR_VERSION_PATTERN.match(version_text)
    if match is None:
        return None

    major = int(match.group(1))
    return major if major > 0 else None


def _extract_any_major_version(version_text: str | None) -> int | None:
    """Return the first major version number found in a tool version string."""
    if not version_text:
        return None

    match = _ANY_MAJOR_VERSION_PATTERN.search(version_text)
    if match is None:
        return None

    major = int(match.group(1))
    return major if major > 0 else None


def _get_postgresql_tool_version(executable: str) -> str:
    """Return the installed PostgreSQL client-tool version string."""
    guidance = (
        _postgresql_18_client_tooling_guidance()
        if executable in {"pg_dump", "pg_restore"}
        else ""
    )
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [executable, "--version"],
            capture_output=True,
            check=False,
            text=True,
            env=os.environ.copy(),
        )
    except FileNotFoundError as exc:
        raise _missing_executable_backup_error(executable) from exc

    if result.returncode != 0:
        stderr = result.stderr.strip() or result.stdout.strip() or "unknown error"
        raise BackupError(
            f"Unable to determine {executable} version: {stderr}{guidance}"
        )

    output = result.stdout.strip() or result.stderr.strip()
    if not output:
        raise BackupError(
            f"Unable to determine {executable} version: command returned no output."
            + guidance
        )
    return output


# ---------------------------------------------------------------------------
# Database engine helpers
# ---------------------------------------------------------------------------


def _database_engine_family(engine: str) -> str:
    """Normalize database engines into restore compatibility families."""
    normalized_engine = engine.strip().lower()
    if "postgresql" in normalized_engine:
        return "postgresql"
    if "sqlite" in normalized_engine:
        return "sqlite"
    return normalized_engine


def _expected_backup_format_for_engine(engine: str) -> str:
    """Return the backup format QuickScale expects for the current engine."""
    if _database_engine_family(engine) == "postgresql":
        return "pg_dump_custom"
    return "json"


# ---------------------------------------------------------------------------
# PostgreSQL connection parameters
# ---------------------------------------------------------------------------

# The one translation table from Django connection ``OPTIONS`` keys to the
# libpq environment variables that carry them.  Every value travels in the
# child process environment, never on argv, so no password, certificate, or
# key path reaches the process table.
_LIBPQ_OPTION_ENVIRONMENT_VARIABLES: dict[str, str] = {
    "sslmode": "PGSSLMODE",
    "sslrootcert": "PGSSLROOTCERT",
    "sslcert": "PGSSLCERT",
    "sslkey": "PGSSLKEY",
    "connect_timeout": "PGCONNECT_TIMEOUT",
}


@dataclass(frozen=True)
class PostgresConnectionParameters:
    """Resolved libpq parameters for one Django database settings dict."""

    host: str
    port: str
    user: str
    database_name: str
    environment: dict[str, str] | None


def _resolve_postgres_connection_parameters(
    connection_settings: Mapping[str, Any],
) -> PostgresConnectionParameters:
    """Resolve one Django connection settings dict into libpq parameters.

    This is the single owner of how the pg_dump/pg_restore commands connect.
    ``HOST``/``PORT``/``USER``/``NAME`` become command arguments, while
    ``PASSWORD`` and the connection ``OPTIONS`` keys libpq understands become
    environment variables, so the command tools run under the same TLS
    posture as the application's own connections.

    ``PASSWORD`` is copied exactly: a PostgreSQL role password may legitimately
    begin or end with whitespace, and stripping it would make the child process
    authenticate with a different value than Django.  Only the non-secret
    fields are normalized.
    """
    database_name = str(connection_settings.get("NAME") or "").strip()
    if not database_name:
        raise BackupConfigurationError("DATABASES['default']['NAME'] is required")

    environment: dict[str, str] = {}
    password = str(connection_settings.get("PASSWORD") or "")
    if password:
        environment["PGPASSWORD"] = password

    options = connection_settings.get("OPTIONS")
    if isinstance(options, dict):
        for (
            option_key,
            environment_variable,
        ) in _LIBPQ_OPTION_ENVIRONMENT_VARIABLES.items():
            option_value = options.get(option_key)
            if option_value is None:
                continue
            option_text = str(option_value).strip()
            if option_text:
                environment[environment_variable] = option_text

    return PostgresConnectionParameters(
        host=str(connection_settings.get("HOST") or "").strip(),
        port=str(connection_settings.get("PORT") or "").strip(),
        user=str(connection_settings.get("USER") or "").strip(),
        database_name=database_name,
        environment=environment or None,
    )


# ---------------------------------------------------------------------------
# PostgreSQL dump/restore command building
# ---------------------------------------------------------------------------


def _build_pg_dump_command(
    local_path: Path,
    connection_settings: dict[str, Any],
    *,
    excluded_tables: Sequence[str] | None = None,
) -> tuple[list[str], dict[str, str] | None]:
    parameters = _resolve_postgres_connection_parameters(connection_settings)
    command = ["pg_dump", "--format=c", "--file", str(local_path)]
    tables = set(registered_purge_history_tables())
    tables.update(registered_dump_excluded_tables())
    if excluded_tables is not None:
        tables.update(excluded_tables)
    for table in sorted(tables):
        command.append(f"--exclude-table={table}")
    if parameters.host:
        command.extend(["--host", parameters.host])
    if parameters.port:
        command.extend(["--port", parameters.port])
    if parameters.user:
        command.extend(["--username", parameters.user])
    command.append(parameters.database_name)
    return command, parameters.environment


def _build_pg_restore_command(
    local_path: Path,
    connection_settings: dict[str, Any],
) -> tuple[list[str], dict[str, str] | None]:
    parameters = _resolve_postgres_connection_parameters(connection_settings)
    command = [
        "pg_restore",
        "--clean",
        "--if-exists",
        "--no-owner",
        "--single-transaction",
    ]
    if parameters.host:
        command.extend(["--host", parameters.host])
    if parameters.port:
        command.extend(["--port", parameters.port])
    if parameters.user:
        command.extend(["--username", parameters.user])

    command.extend(["--dbname", parameters.database_name, str(local_path)])
    return command, parameters.environment


def _archive_table_names(local_path: Path) -> frozenset[str] | None:
    """Return an archive's schema-qualified table definitions, or ``None``.

    A restore owner records a target-database commit probe immediately before
    ``pg_restore``: the probe row lives in an application table that
    ``pg_restore --clean --single-transaction`` drops and recreates from the
    archive, so a surviving probe proves the transaction did not commit.  That
    proof is valid only when the archive carries a **table definition** for the
    exact relation that holds the probe, so the result keeps the schema and
    ignores ``TABLE DATA`` entries (which carry rows for an object the archive
    does not recreate).  A missing client, an unreadable archive, or a TOC with
    no table definition returns ``None``; the owner then records that the probe
    is unsupported instead of treating a surviving row as proof.
    """
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [_PG_RESTORE_BINARY, "--list", str(local_path)],
            capture_output=True,
            check=False,
            text=True,
        )
    except OSError, subprocess.SubprocessError:
        return None
    if result.returncode != 0:
        return None
    table_names = {
        f"{match.group(1)}.{match.group(2)}"
        for line in result.stdout.splitlines()
        if (match := _ARCHIVE_TABLE_TOC_LINE.match(line))
    }
    return frozenset(table_names) if table_names else None


def _dump_postgresql_database(
    local_path: Path,
    connection_settings: dict[str, Any],
    *,
    shell_runner: ShellCommandRunner | None = None,
    excluded_tables: Sequence[str] | None = None,
) -> None:
    command, env = _build_pg_dump_command(
        local_path,
        connection_settings,
        excluded_tables=excluded_tables,
    )
    runner = shell_runner or _run_shell_command
    runner(command, env=env)


# ---------------------------------------------------------------------------
# Snapshot structure
# ---------------------------------------------------------------------------


def _mint_snapshot_id() -> str:
    """Return an opaque stable identifier for one stored snapshot."""
    return uuid4().hex


def _relative_snapshot_child_path(snapshot_root: Path, child_path: Path) -> str:
    """Return a stable snapshot-relative path for one child file."""
    return child_path.relative_to(snapshot_root).as_posix()


def _build_snapshot_child_descriptor(
    *,
    kind: str,
    status: str,
    relative_path: str,
    local_path: Path | None = None,
    remote_key: str = "",
    error: str = "",
    size_bytes: int | None = None,
    checksum_sha256: str = "",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build JSON metadata describing one child stored under a snapshot root."""
    descriptor: dict[str, Any] = {
        "kind": kind,
        "status": status,
        "relative_path": relative_path,
        "local_path": str(local_path) if local_path is not None else "",
    }
    if remote_key:
        descriptor["remote_key"] = remote_key
    if error:
        descriptor["error"] = error
    if size_bytes is not None:
        descriptor["size_bytes"] = size_bytes
    if checksum_sha256:
        descriptor["checksum_sha256"] = checksum_sha256
    if metadata:
        descriptor["metadata"] = metadata
    return descriptor


def _ensure_private_directory(directory: Path) -> Path:
    """Create one directory readable and writable only by its owner."""
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, _PRIVATE_DIRECTORY_MODE)
    return directory


def _ensure_private_file(path: Path) -> Path:
    """Restrict one existing file to owner read and write."""
    os.chmod(path, _PRIVATE_FILE_MODE)
    return path


def _write_json_file(path: Path, payload: dict[str, Any]) -> None:
    """Write a JSON payload with deterministic formatting and private modes."""
    _ensure_private_directory(path.parent)
    descriptor = os.open(
        path,
        os.O_CREAT | os.O_WRONLY | os.O_TRUNC,
        _PRIVATE_FILE_MODE,
    )
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    _ensure_private_file(path)


# ---------------------------------------------------------------------------
# Integrity
# ---------------------------------------------------------------------------


def _compute_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 64), b""):
            digest.update(chunk)
    return digest.hexdigest()
