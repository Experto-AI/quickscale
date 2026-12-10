"""Restore preflight: stable archives, target inventory and identity guards."""

from __future__ import annotations

import shutil
import tempfile as _tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import django.conf as _conf
import django.core.exceptions as _django_exceptions

import quickscale_core.dr_engine._archive_catalog as _archive_catalog
import quickscale_core.dr_engine._connection as _connection
import quickscale_core.dr_engine._primitives as _primitives
from quickscale_core.dr_engine._recovery_compatibility import ResolvedRestoreSource
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked


#: Schema objects on the restore target, excluding extension-owned objects.
#: A forward restore compares this inventory with the archive's TOC before
#: replacing the database.
_TARGET_SCHEMA_OBJECT_SQL = """
SELECT CASE relation.relkind
         WHEN 'v' THEN 'view'
         WHEN 'm' THEN 'materialized view'
         WHEN 'S' THEN 'sequence'
         WHEN 'f' THEN 'foreign table'
         ELSE 'table'
       END AS object_kind,
       namespace.nspname,
       relation.relname,
       sequence_owner.owner_schema,
       sequence_owner.owner_name
FROM pg_catalog.pg_class AS relation
JOIN pg_catalog.pg_namespace AS namespace
  ON namespace.oid = relation.relnamespace
LEFT JOIN LATERAL (
    SELECT owner_namespace.nspname AS owner_schema,
           owner.relname AS owner_name
    FROM pg_catalog.pg_depend AS ownership
    JOIN pg_catalog.pg_class AS owner
      ON owner.oid = ownership.refobjid
    JOIN pg_catalog.pg_namespace AS owner_namespace
      ON owner_namespace.oid = owner.relnamespace
    WHERE ownership.classid = 'pg_catalog.pg_class'::pg_catalog.regclass
      AND ownership.objid = relation.oid
      AND ownership.deptype IN ('a', 'i')
    LIMIT 1
) AS sequence_owner ON true
WHERE relation.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
  AND namespace.nspname NOT IN ('pg_catalog', 'information_schema')
  AND NOT EXISTS (
      SELECT 1
      FROM pg_catalog.pg_depend AS dependency
      WHERE dependency.classid = 'pg_catalog.pg_class'::pg_catalog.regclass
        AND dependency.objid = relation.oid
        AND dependency.deptype = 'e'
  )
UNION ALL
SELECT CASE user_type.typtype WHEN 'd' THEN 'domain' ELSE 'type' END AS object_kind,
       namespace.nspname,
       user_type.typname,
       NULL AS owner_schema,
       NULL AS owner_name
FROM pg_catalog.pg_type AS user_type
JOIN pg_catalog.pg_namespace AS namespace
  ON namespace.oid = user_type.typnamespace
WHERE user_type.typtype IN ('e', 'd')
  AND namespace.nspname NOT IN ('pg_catalog', 'information_schema')
  AND NOT EXISTS (
      SELECT 1
      FROM pg_catalog.pg_depend AS dependency
      WHERE dependency.classid = 'pg_catalog.pg_type'::pg_catalog.regclass
        AND dependency.objid = user_type.oid
        AND dependency.deptype = 'e'
  )
"""


#: The backup catalog table every PostgreSQL dump carries.  A restore compares
#: the archive's rows with the trusted artifact's immutable identity before
#: ``pg_restore`` so a divergent catalog overlap never rewrites an unrelated row.
_ARCHIVE_CATALOG_SCHEMA = "public"
_ARCHIVE_CATALOG_TABLE = "quickscale_backups_backupartifact"
_ARCHIVE_CATALOG_IDENTITY_COLUMNS = ("id", "filename", "checksum_sha256")


def _configured_base_dir() -> Path | None:
    """Return the project state root, or ``None`` for an unconfigured process."""
    try:
        base_dir = getattr(_conf.settings, "BASE_DIR", None)
    except _django_exceptions.ImproperlyConfigured:
        return None
    if base_dir is None or not str(base_dir).strip():
        return None
    return Path(base_dir)


def _artifact_capture_recovery_point(artifact: Any) -> datetime | None:
    """Return the capture-start time recorded in one artifact's metadata.

    The artifact row is created after its dump file is written, so its own
    ``created_at`` cannot bound the captured database state.  Only the capture
    time recorded in the artifact metadata (or a linked snapshot, which the
    caller uses first) is conservative enough; an artifact that records
    neither leaves the recovery point unknown and the preflight fails closed
    when the project has purge history.
    """
    metadata = getattr(artifact, "metadata_json", None)
    if not isinstance(metadata, dict):
        return None
    recorded = metadata.get("created_at")
    if not isinstance(recorded, str) or not recorded.strip():
        return None
    try:
        parsed = datetime.fromisoformat(recorded)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _private_archive_copy(
    restore_source: ResolvedRestoreSource,
) -> tuple[ResolvedRestoreSource, Path]:
    """Copy the archive to a private path bound to this execution.

    The table-of-contents proof and the destructive command must read the same
    bytes.  A saved-report download replaced at its published path after the
    TOC read could otherwise commit an archive the probe never covered.
    """
    directory = Path(_tempfile.mkdtemp(prefix="quickscale-restore-archive-"))
    copy_path = directory / Path(restore_source.local_path).name
    try:
        shutil.copyfile(restore_source.local_path, copy_path)
        copy_path.chmod(0o600)
    except OSError as exc:
        shutil.rmtree(directory, ignore_errors=True)
        raise BackupRestoreBlocked(
            "Restore blocked because the archive could not be copied to a "
            "stable private path; check the archive path and permissions."
        ) from exc
    return replace(restore_source, local_path=copy_path), directory


@contextmanager
def _stable_archive(
    restore_source: ResolvedRestoreSource,
    *,
    dry_run: bool,
) -> Iterator[ResolvedRestoreSource]:
    """Yield an archive path bound to this execution, then remove the copy."""
    if dry_run:
        yield restore_source
        return
    execution_source, archive_directory = _private_archive_copy(restore_source)
    try:
        yield execution_source
    finally:
        shutil.rmtree(archive_directory, ignore_errors=True)


def _require_regular_artifact_file(restore_source: ResolvedRestoreSource) -> None:
    """Reject a non-regular artifact path before any database access."""
    if restore_source.artifact is not None:
        artifact_path = Path(restore_source.local_path)
        if not artifact_path.is_file():
            raise BackupRestoreBlocked(
                "Restore blocked because backup validation failed: local "
                f"backup artifact is not a regular file: {artifact_path}"
            )


@contextmanager
def _target_cursor(connection_settings: Mapping[str, Any]) -> Iterator[Any]:
    """Open a cursor on the database the restore command will write.

    The inventory uses the same libpq parameters as the ``pg_restore`` child,
    not Django's default connection, because a Django ``OPTIONS`` host can
    differ from the command argv and would let the guard inspect another
    server.  The connection is read-only in practice: it executes one catalog
    query and is closed.
    """
    import psycopg2

    database_connection = psycopg2.connect(
        **_primitives._postgres_connection_kwargs(connection_settings)
    )
    try:
        with database_connection.cursor() as cursor:
            yield cursor
    finally:
        database_connection.close()


def _target_schema_object_names(
    connection: _connection.ResolvedBackupConnection,
) -> tuple[
    frozenset[tuple[str, str, str]],
    dict[tuple[str, str, str], tuple[str, str]],
]:
    """Return the target's schema objects and each sequence's owning table."""
    objects: set[tuple[str, str, str]] = set()
    sequence_owners: dict[tuple[str, str, str], tuple[str, str]] = {}
    with _target_cursor(connection.settings) as cursor:
        cursor.execute(_TARGET_SCHEMA_OBJECT_SQL)
        for kind, schema, name, owner_schema, owner_name in cursor.fetchall():
            object_name = (str(kind), str(schema), str(name))
            objects.add(object_name)
            if kind == "sequence" and owner_schema and owner_name:
                sequence_owners[object_name] = (
                    str(owner_schema),
                    str(owner_name),
                )
    return frozenset(objects), sequence_owners


def _require_forward_restore_target_compatible(
    *,
    archive_path: Path,
    backup_format: str,
    connection: _connection.ResolvedBackupConnection,
    current_engine: str,
    allow_forward: bool,
) -> None:
    """Refuse an in-place forward restore whose target the archive cannot cover.

    The check reads only catalogs on the restore's own target endpoint, so a
    refusal precedes every destructive step.  A non-forward restore needs no
    target inventory: it may only restore an exact migration identity, so it
    cannot plan to recreate a target-only object.
    """
    if not allow_forward or backup_format != "pg_dump_custom":
        return
    if _primitives._database_engine_family(current_engine) != "postgresql":
        return
    database_name = str(connection.settings.get("NAME") or "").strip()
    if "=" in database_name or "://" in database_name:
        raise BackupRestoreBlocked(
            "Restore blocked because the target database name contains "
            "characters the PostgreSQL restore command reinterprets as "
            "connection information; use a literal database name."
        )
    archive_objects = _primitives._archive_schema_object_names(archive_path)
    try:
        target_objects, sequence_owners = _target_schema_object_names(connection)
    except Exception as exc:  # noqa: BLE001 - any connection failure must refuse
        raise BackupRestoreBlocked(
            "Restore blocked because the forward-restore target's schema "
            "inventory could not be read; check the target connection, or use a "
            "replacement target whose objects the archive defines instead of an "
            "in-place forward restore."
        ) from exc
    issues = _primitives._forward_restore_target_issues(
        archive_objects,
        target_objects,
        excluded_tables=_primitives._dump_excluded_table_names(),
        sequence_owners=sequence_owners,
    )
    if issues:
        raise BackupRestoreBlocked(
            "Restore blocked because the in-place forward-restore target is "
            "not compatible with the archive: " + "; ".join(issues)
        )


def _require_restore_client_tooling() -> None:
    """Raise the actionable client diagnostic when pg_restore cannot be used.

    An unreadable ``pg_restore --list`` can mean either a malformed archive or
    an absent or incompatible client.  The version check keeps the existing
    installation and version guidance instead of masking it as unreadable
    archive data.
    """
    tool_version = _primitives._get_postgresql_tool_version(
        _primitives._PG_RESTORE_BINARY
    )
    tool_major = _primitives._extract_any_major_version(tool_version)
    if tool_major is None:
        raise _primitives.BackupConfigurationError(
            "PostgreSQL restore requires PostgreSQL "
            f"{_primitives._REQUIRED_POSTGRESQL_MAJOR} "
            f"{_primitives._PG_RESTORE_BINARY} tooling, but the installed tool "
            "version could not be determined."
            + _primitives._postgresql_18_client_tooling_guidance()
        )
    if tool_major != _primitives._REQUIRED_POSTGRESQL_MAJOR:
        raise _primitives.BackupConfigurationError(
            "PostgreSQL restore requires PostgreSQL "
            f"{_primitives._REQUIRED_POSTGRESQL_MAJOR} "
            f"{_primitives._PG_RESTORE_BINARY} tooling, found major version "
            f"{tool_major}." + _primitives._postgresql_18_client_tooling_guidance()
        )


def _require_archive_catalog_identity(
    *,
    archive_path: Path,
    backup_format: str,
    current_engine: str,
    artifact: Any,
) -> None:
    """Refuse a restore whose archive catalog would overwrite another capture.

    ``pg_restore`` replaces the target database with the archive, including
    the backup catalog rows the dump carried.  The post-restore metadata write
    then selects the trusted artifact's row by primary key.  When the archive
    carries a different capture at that key, or the artifact's filename under
    another key, that write would rewrite an unrelated row after the data
    restore had already committed.  This preflight reads the archive's own
    catalog rows before the replay marker and ``pg_restore`` and refuses an
    ambiguous overlap.  A file-backed restore has no trusted artifact row, so
    it rewrites no catalog row and skips the check.  An archive whose rows
    cannot be read refuses, because the collision cannot be ruled out.
    """
    if artifact is None:
        return
    if backup_format != "pg_dump_custom":
        return
    if _primitives._database_engine_family(current_engine) != "postgresql":
        return
    rows = _archive_catalog._archive_table_rows(
        archive_path,
        _ARCHIVE_CATALOG_SCHEMA,
        _ARCHIVE_CATALOG_TABLE,
        _ARCHIVE_CATALOG_IDENTITY_COLUMNS,
    )
    if rows is None:
        _require_restore_client_tooling()
        raise BackupRestoreBlocked(
            "Restore blocked because the archive's backup catalog could not be "
            "read, so an identity collision with the recorded artifact cannot be "
            "ruled out."
        )
    artifact_pk = getattr(artifact, "pk", None)
    artifact_filename = str(getattr(artifact, "filename", "") or "")
    artifact_checksum = str(getattr(artifact, "checksum_sha256", "") or "")
    for row in rows:
        try:
            row_pk = int(str(row.get("id")).strip())
        except (TypeError, ValueError) as error:
            raise BackupRestoreBlocked(
                "Restore blocked because the archive's backup catalog contains a "
                "row whose primary key cannot be read, so an identity collision "
                "with the recorded artifact cannot be ruled out."
            ) from error
        row_filename = row.get("filename")
        row_checksum = row.get("checksum_sha256")
        if artifact_pk is not None and row_pk == artifact_pk:
            if row_filename != artifact_filename or row_checksum != artifact_checksum:
                raise BackupRestoreBlocked(
                    "Restore blocked because the archive's backup catalog row "
                    f"{row_pk} records a different capture than the artifact being "
                    f"restored: the archive has filename {row_filename!r} with "
                    f"checksum {row_checksum!r}, while the artifact is "
                    f"{artifact_filename!r} with checksum {artifact_checksum!r}. "
                    "Restoring it would overwrite an unrelated catalog row."
                )
            continue
        if row_filename is not None and row_filename == artifact_filename:
            raise BackupRestoreBlocked(
                "Restore blocked because the archive's backup catalog row "
                f"{row_pk} already uses the artifact filename "
                f"{artifact_filename!r} under a different primary key. Restoring "
                "it would collide with an unrelated catalog row."
            )
