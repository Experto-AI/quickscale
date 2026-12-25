"""Snapshot and archive primitives — Django-free DR engine foundation.

These functions are the platform-level snapshot/archive layer defined in
docs/technical/decisions-recovery.md § Disaster Recovery Engine Boundary Contract
(F5 / M10), phase F5.2a. They have no Django dependency and may be imported
by the CLI layer, the embeddable backups module, or any future consumer.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from quickscale_core.dr_engine._errors import (
    BackupConfigurationError as BackupConfigurationError,
    BackupError as BackupError,
)
from quickscale_core.dr_engine._safe_failures import (
    RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE as RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE,
    RAW_DIAGNOSTIC_WITHHELD_MESSAGE as RAW_DIAGNOSTIC_WITHHELD_MESSAGE,
    SAFE_DR_ERROR_MARKER as SAFE_DR_ERROR_MARKER,
    BackupLookupError as BackupLookupError,
    BackupStageError as BackupStageError,
    safe_backup_failure_message as safe_backup_failure_message,
    safe_restore_failure_message as safe_restore_failure_message,
)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_REQUIRED_POSTGRESQL_MAJOR: int = 18
_LEADING_MAJOR_VERSION_PATTERN = re.compile(r"^\s*(\d+)")
_ANY_MAJOR_VERSION_PATTERN = re.compile(r"(\d+)")
_POSTGRESQL_CUSTOM_ARCHIVE_MAGIC = b"PGDMP"
_PG_RESTORE_BINARY = "pg_restore"
_ARCHIVE_SCHEMA_OBJECT_TOC_LINE = re.compile(
    r"^\d+;\s+\d+\s+\d+\s+"
    r"(?P<kind>"
    r"MATERIALIZED VIEW(?! DATA)|FOREIGN TABLE|VIEW|"
    r"TABLE(?! (?:DATA|ATTACH))|SEQUENCE(?! (?:SET|OWNED BY))|TYPE|DOMAIN"
    r")(?P<rest>.*)$"
)
_ARCHIVE_SCHEMA_OBJECT_KINDS: dict[str, str] = {
    "TABLE": "table",
    "VIEW": "view",
    "MATERIALIZED VIEW": "materialized view",
    "SEQUENCE": "sequence",
    "FOREIGN TABLE": "foreign table",
    "TYPE": "type",
    "DOMAIN": "domain",
}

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
# One capture attempt ends in exactly one owned outcome: a complete full
# snapshot, a preserved dump-only result after a failed full snapshot, or a
# failure with no readable dump.
_CAPTURE_OUTCOME_FULL = "full"
_CAPTURE_OUTCOME_DUMP_ONLY = "dump-only"
_CAPTURE_OUTCOME_FAILED = "failed"
_PRIVATE_DIRECTORY_MODE: int = 0o700
_PRIVATE_FILE_MODE: int = 0o600


# ---------------------------------------------------------------------------
# Error classes
# ---------------------------------------------------------------------------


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


def _missing_executable_backup_error(executable: str) -> BackupConfigurationError:
    """Build a consistent missing-executable error for shell-backed operations."""
    hint = ""
    if executable in {"pg_dump", "pg_restore"}:
        hint = _postgresql_18_client_tooling_guidance()
    return BackupConfigurationError(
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
        raise BackupStageError(
            f"Command failed: {command[0]} (exit {result.returncode}); "
            "raw diagnostics are withheld."
        )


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
    except OSError as exc:
        raise BackupConfigurationError(
            f"Unable to execute {executable}; check the runtime's PostgreSQL "
            "client installation." + guidance
        ) from exc

    if result.returncode != 0:
        raise BackupConfigurationError(
            f"Unable to determine the {executable} version; the version probe "
            "exited nonzero. Check the installed PostgreSQL client tooling." + guidance
        )

    output = result.stdout.strip() or result.stderr.strip()
    if not output:
        raise BackupConfigurationError(
            f"Unable to determine the {executable} version; the version probe "
            "returned no output. Check the installed PostgreSQL client tooling."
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
_LIBPQ_ENVIRONMENT_KEYWORDS: dict[str, str] = {
    "PGPASSWORD": "password",
    "PGSSLMODE": "sslmode",
    "PGSSLROOTCERT": "sslrootcert",
    "PGSSLCERT": "sslcert",
    "PGSSLKEY": "sslkey",
    "PGCONNECT_TIMEOUT": "connect_timeout",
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


def _postgres_connection_kwargs(
    connection_settings: Mapping[str, Any],
) -> dict[str, str]:
    """Return psycopg2 kwargs naming the same target as ``pg_dump``/``pg_restore``.

    The restore's inventory query must read the database the child command will
    write.  A Django default connection can carry an ``OPTIONS`` host the
    command argv does not, so this resolves the command's own libpq parameters
    instead of opening Django's default connection.  Secrets stay in the
    keyword arguments, never in argv.
    """
    parameters = _resolve_postgres_connection_parameters(connection_settings)
    kwargs: dict[str, str] = {"dbname": parameters.database_name}
    for keyword, value in (
        ("host", parameters.host),
        ("port", parameters.port),
        ("user", parameters.user),
    ):
        if value:
            kwargs[keyword] = value
    for environment_name, value in (parameters.environment or {}).items():
        keyword_name = _LIBPQ_ENVIRONMENT_KEYWORDS.get(environment_name)
        if keyword_name and value:
            kwargs[keyword_name] = value
    return kwargs


# ---------------------------------------------------------------------------
# PostgreSQL dump/restore command building
# ---------------------------------------------------------------------------


def _dump_excluded_table_names() -> frozenset[str]:
    """Return every table a DR dump excludes and leaves on the target.

    Purge-history tables and control-plane evidence tables are preserved by
    design across a restore, so they are never target-only relations.
    """
    from quickscale_core.purge_authority import (
        registered_dump_excluded_tables,
        registered_purge_history_tables,
    )

    return frozenset(registered_purge_history_tables()) | frozenset(
        registered_dump_excluded_tables()
    )


def _build_pg_dump_command(
    local_path: Path,
    connection_settings: dict[str, Any],
    *,
    excluded_tables: Sequence[str] | None = None,
) -> tuple[list[str], dict[str, str] | None]:
    parameters = _resolve_postgres_connection_parameters(connection_settings)
    command = ["pg_dump", "--format=c", "--file", str(local_path)]
    tables = set(_dump_excluded_table_names())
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
    does not recreate).  It reuses the exact-identity TOC parser, so a row whose
    fields are not unambiguously delimited, or a schema or table name containing
    a dot that the joined probe key cannot distinguish, makes the probe
    unsupported rather than matching a prefix.  A missing client, an unreadable
    archive, or a TOC with no table definition returns ``None``; the owner then
    records that the probe is unsupported instead of treating a surviving row as
    proof.
    """
    objects = _archive_schema_object_names(local_path)
    if objects is None:
        return None
    table_identities = [
        (schema_name, object_name)
        for kind, schema_name, object_name in objects
        if kind == "table"
    ]
    if any(
        "." in schema_name or "." in object_name
        for schema_name, object_name in table_identities
    ):
        # A dot inside either field cannot be represented unambiguously in
        # the joined probe key, so the probe is unsupported.
        return None
    table_names = {
        f"{schema_name}.{object_name}" for schema_name, object_name in table_identities
    }
    return frozenset(table_names) if table_names else None


def _archive_schema_object_names(
    local_path: Path,
) -> frozenset[tuple[str, str, str]] | None:
    """Return the archive's ``(kind, schema, name)`` objects, or ``None``.

    A forward restore rolls the migration recorder back to the archive and then
    reapplies newer migrations.  ``pg_restore --clean`` removes only the objects
    the archive defines, so a target-only table, view, sequence or enum/domain
    type survives and the migration that created it fails when reapplied.  The
    TOC is the archive's schema evidence; ``TABLE DATA``, partition-attachment
    and sequence-state entries are not definitions.  The TOC separates fields
    with exactly one space and does not escape a space inside an identifier, so
    any other boundary, a tab, a quoted identifier, or a row split on a Unicode
    line separator returns ``None`` rather than a possibly colliding prefix.
    A missing client, an unreadable archive or an empty TOC also returns
    ``None``.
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
    objects: set[tuple[str, str, str]] = set()
    for line in result.stdout.split("\n"):
        line = line.rstrip("\r")
        match = _ARCHIVE_SCHEMA_OBJECT_TOC_LINE.match(line)
        if match is None:
            continue
        remainder = match.group("rest")
        if (
            not remainder.startswith(" ")
            or remainder.startswith("  ")
            or "\t" in remainder
        ):
            return None
        payload = remainder[1:]
        if payload.startswith(" ") or payload.endswith(" ") or "\t" in payload:
            return None
        tokens = payload.split(" ")
        if len(tokens) != 3 or not all(tokens):
            return None
        schema_name, object_name, _owner = tokens
        if '"' in schema_name or '"' in object_name:
            return None
        objects.add(
            (
                _ARCHIVE_SCHEMA_OBJECT_KINDS[match.group("kind")],
                schema_name,
                object_name,
            )
        )
    return frozenset(objects) if objects else None


def _forward_restore_target_issues(
    archive_objects: frozenset[tuple[str, str, str]] | None,
    target_objects: frozenset[tuple[str, str, str]],
    *,
    excluded_tables: frozenset[str] = frozenset(),
    sequence_owners: Mapping[tuple[str, str, str], tuple[str, str]] | None = None,
) -> list[str]:
    """Return refusal issues for an in-place forward-restore target.

    A forward restore replaces the target with the archive and then applies the
    installed migrations.  ``pg_restore --clean`` removes only objects the
    archive defines, so a schema object that exists only on the target survives
    while the migration recorder is rolled back to the recovery point; the
    migration that created that object then runs again and fails after the
    database was replaced.  The archive's TOC is the schema evidence the restore
    itself uses, so comparing it with the target proves compatibility.  Tables
    every capture deliberately excludes, and identity sequences those tables
    own, are preserved by design and do not count.  An empty target, or a
    target whose objects all appear in the archive, is compatible.  When the
    archive inventory cannot be read, only an empty target can be proved
    compatible; a populated target refuses.
    """
    excluded_names = {table.rsplit(".", 1)[-1] for table in excluded_tables}
    owners = sequence_owners or {}
    target_relations: set[tuple[str, str, str]] = set()
    for obj in target_objects:
        kind, _schema_name, object_name = obj
        if kind == "table" and object_name in excluded_names:
            continue
        owner = owners.get(obj)
        if owner is not None and owner[1] in excluded_names:
            continue
        target_relations.add(obj)
    if not target_relations:
        return []
    if archive_objects is None:
        return [
            "the target has schema objects and the archive's schema inventory "
            "could not be read, so an in-place forward restore cannot prove the "
            "target is compatible; use a replacement target whose objects the "
            "archive defines, or verify the archive and the PostgreSQL client "
            "tooling"
        ]
    target_only = sorted(target_relations - archive_objects)
    if not target_only:
        return []
    return [
        "the target has schema object(s) the archive does not define: "
        + ", ".join(
            f"{kind} {schema_name}.{object_name}"
            for kind, schema_name, object_name in target_only
        )
        + ". A forward restore keeps them while it rolls the migration recorder "
        "back to the archive, so the migration that created them would fail "
        "after the database was replaced; after review, remove these target-only "
        "objects and their migration-recorder rows, then retry — the forward "
        "migration recreates them. A replacement target is compatible only "
        "while its objects are all defined by the archive"
    ]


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
    """Publish a JSON payload atomically with deterministic formatting and private modes.

    The payload is serialized first, staged in an exclusive same-directory
    temporary file, flushed to disk under private modes, and only then
    renamed over the destination.  Any handled failure before the rename
    leaves the previous file byte-identical and removes the staging file;
    hard process death (for example SIGKILL) can leave the staging file
    behind beside the destination, where it is inert and never published.
    """
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    _ensure_private_directory(path.parent)
    staging_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".part",
            delete=False,
        ) as handle:
            staging_path = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(staging_path, _PRIVATE_FILE_MODE)
        staging_path.replace(path)
    except BaseException:
        if staging_path is not None:
            staging_path.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------------------
# Integrity
# ---------------------------------------------------------------------------


def _compute_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 64), b""):
            digest.update(chunk)
    return digest.hexdigest()
