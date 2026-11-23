"""Django-backed restore wrappers and the admin restore pipeline."""

from __future__ import annotations


from collections.abc import Callable
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from dataclasses import replace
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path
from quickscale_core.dr_engine._lock import StagedAdminRestoreUpload
from quickscale_core.dr_engine.primitives import BackupPolicySnapshot
from quickscale_core.dr_engine.primitives import ShellCommandRunner
from quickscale_core.dr_engine._recovery_compatibility import ArtifactLike
from quickscale_core.dr_engine._recovery_compatibility import RemoteMaterializer
from quickscale_core.dr_engine._recovery_compatibility import ResolvedRestoreSource
from quickscale_core.dr_engine._recovery_compatibility import RestoreResult
from quickscale_core.dr_engine._recovery_compatibility import (
    RestoreSourceResolutionMode,
)
from quickscale_core.dr_engine._recovery_compatibility import RestoreWarning
from typing import Any
from typing import Mapping
from typing import cast
import hashlib

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from quickscale_core.dr_engine.persistence import PersistedBackupArtifact


import quickscale_core.dr_engine._archive_catalog as _archive_catalog
import quickscale_core.dr_engine._connection as _connection
import quickscale_core.dr_engine._cross_database as _cross_database
from quickscale_core.dr_engine._safe_failures import (
    SOURCE_IDENTITY_WITHHELD,
    safe_report_label,
    safe_report_label_value,
    safe_source_identity_text,
)
from quickscale_core.dr_engine._recovery_compatibility import (
    _collect_artifact_manifest_version,
)
from quickscale_core.dr_engine.recovery import (
    BackupRestoreBlocked,
    _execute_restore_for_resolved_source as _core_execute_restore_for_resolved_source,
    _get_restore_compatibility_issues as _core_get_restore_compatibility_issues,
    _get_restore_source_validation_issues as _core_get_restore_source_validation_issues,
    _require_restore_source_confirmation as _core_require_restore_source_confirmation,
    _resolve_restore_source as _core_resolve_restore_source,
    _restore_execution_allowed as _core_restore_execution_allowed,
)
import quickscale_core.dr_engine._purge_barrier as _purge_barrier
import quickscale_core.dr_engine._purge_replay as _purge_replay
import quickscale_core.dr_engine._report as _report
import quickscale_core.dr_engine._state as _state
import quickscale_core.dr_engine._lock as _lock
import quickscale_core.dr_engine._media as _media
import quickscale_core.dr_engine.primitives as _primitives
import quickscale_core.dr_engine.persistence as _persistence
import quickscale_core.dr_engine._metadata as _metadata
import tempfile as _tempfile
import django.conf as _conf
import shutil
import quickscale_core.dr_engine._policy as _policy
import quickscale_core.dr_engine._remote as _remote
from quickscale_core.purge_authority import RestoreAttempt
import django
import django.core.exceptions as _django_exceptions
import django.utils.timezone as _django_timezone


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


def _collect_media_restore_warnings(
    artifact: Any,
    snapshot: Any,
    *,
    recorded_manifest_version: int | None = None,
) -> tuple[RestoreWarning, ...]:
    """Warn when a restore covers the database without a usable media set."""
    manifest_version = (
        _collect_artifact_manifest_version(artifact)
        if artifact is not None
        else recorded_manifest_version
    )
    if snapshot is None:
        if (
            manifest_version is not None
            and manifest_version >= _primitives._BACKUP_MANIFEST_VERSION_WITH_MEDIA
        ):
            message = (
                "The backup manifest records version "
                f"{manifest_version} but this restore source has no linked "
                "snapshot, so its captured media cannot be restored; this "
                "restore covers the database only."
            )
        elif manifest_version == 1:
            message = (
                "This backup predates captured media; this restore covers the "
                "database only and its media must come from another backup."
            )
        else:
            message = (
                "This restore source records no captured media identity; this "
                "restore covers the database only."
            )
        return (RestoreWarning(code="media_not_captured", message=message),)
    if not str(getattr(snapshot, "local_root_path", "") or "").strip():
        return ()

    capture = _media._get_snapshot_media_capture(snapshot)
    if capture is None:
        if (
            manifest_version is not None
            and manifest_version >= _primitives._BACKUP_MANIFEST_VERSION_WITH_MEDIA
        ):
            message = (
                "The backup manifest records version "
                f"{manifest_version} but no captured media set; this restore "
                "covers the database only."
            )
        else:
            message = (
                "This backup predates captured media; this restore covers the "
                "database only and its media must come from another backup."
            )
        return (RestoreWarning(code="media_not_captured", message=message),)

    issues = _media._collect_snapshot_media_capture_issues(
        snapshot,
        verify_checksums=False,
    )
    if not issues:
        return ()
    return (
        RestoreWarning(
            code="media_capture_incomplete",
            message=(
                "The captured media set is incomplete, so this restore covers "
                "the database only: " + "; ".join(issues)
            ),
            details={"issues": "; ".join(issues)},
        ),
    )


@dataclass(frozen=True)
class _RestoredCapture:
    """The restored dump's capture start and whether it is verified.

    *verified* is true only when the value comes from the restored artifact's
    capture metadata or a saved report's captured start.  A recovery point
    inferred from a snapshot row is a conservative fallback: it cannot prove
    that a retained report is newer than the dump itself.
    """

    started_at: datetime | None
    verified: bool


@dataclass(frozen=True)
class _SourceLostWindow:
    """The boundary after which a lost source's purges are unrecoverable.

    *basis* is ``newest_retained_capture`` only when a same-source retained
    report records a readable capture start that is strictly later than a
    verified restored capture; otherwise it is ``restored_capture`` and no
    narrower window is proved.  *retained_report_label* identifies the report
    whose readable, matching evidence supplied the narrower boundary.
    """

    started_at: datetime | None
    basis: str
    retained_report_label: str | None = None

    def describe(self) -> str:
        """Return the operator-facing boundary phrase."""
        if self.basis == "newest_retained_capture" and self.started_at is not None:
            return (
                "the newest retained capture of that source "
                f"({self.started_at.astimezone(timezone.utc).isoformat()}, "
                f"snapshot {safe_report_label(self.retained_report_label)})"
            )
        if self.started_at is not None:
            return (
                "the restored capture "
                f"({self.started_at.astimezone(timezone.utc).isoformat()})"
            )
        return "the restored recovery point"


def _source_lost_window(
    history: _cross_database.CrossDatabaseHistory,
    restored_capture: _RestoredCapture,
) -> _SourceLostWindow:
    """Return the lost-source window proved by the restored and retained captures.

    The newest capture the restore actually possessed starts the window.  A
    retained report narrows it only when the restored dump's capture start is
    verified, its identity matched, and its readable capture time is strictly
    later; otherwise the wider restored-capture window stands.  An unverified
    recovery point never borrows a retained time it cannot be compared with.
    """
    retained_capture = history.newest_retained_capture
    if (
        restored_capture.verified
        and retained_capture is not None
        and restored_capture.started_at is not None
        and retained_capture.captured_at > restored_capture.started_at
    ):
        return _SourceLostWindow(
            retained_capture.captured_at,
            "newest_retained_capture",
            retained_capture.report_label,
        )
    return _SourceLostWindow(restored_capture.started_at, "restored_capture")


def _lost_source_restore_capture(
    restore_source: ResolvedRestoreSource,
    resolved_recovery_point: datetime | None,
    recorded_source_metadata: Mapping[str, Any] | None,
) -> _RestoredCapture:
    """Return the restored dump's capture start for the lost-source window.

    A retained report records its own dump's capture start in its artifact
    metadata, so the restored dump must be compared on the same basis.  A
    resumed snapshot keeps its original snapshot row time but writes a new dump
    later; the artifact metadata, or the saved report's captured start, names
    that dump's capture.  The caller's recovery point is the fallback for a
    source that carries neither and is marked unverified, so it never supports
    a narrower claim.  Every value is screened for UTC representability so an
    unusable timestamp never breaks the warning.
    """
    artifact_capture = _metadata._utc_capture_time(
        _artifact_capture_recovery_point(restore_source.artifact)
    )
    if artifact_capture is not None:
        return _RestoredCapture(artifact_capture, True)
    recorded_capture = _metadata._recorded_capture_time(recorded_source_metadata)
    if recorded_capture is not None:
        return _RestoredCapture(recorded_capture, True)
    return _RestoredCapture(
        _metadata._utc_capture_time(resolved_recovery_point),
        False,
    )


def _collect_source_lost_restore_warnings(
    history: _cross_database.CrossDatabaseHistory,
    window: _SourceLostWindow,
) -> tuple[RestoreWarning, ...]:
    """Warn that a lost source's post-window purges cannot be re-applied."""
    if history.source_lost_database is None:
        return ()
    source_database = safe_source_identity_text(history.source_lost_database)
    source_label = (
        f"'{source_database}'"
        if source_database is not None
        else f"({SOURCE_IDENTITY_WITHHELD})"
    )
    details = {
        "source_database": (
            source_database if source_database is not None else SOURCE_IDENTITY_WITHHELD
        ),
        "window_basis": window.basis,
    }
    if window.started_at is not None:
        details["window_start"] = window.started_at.astimezone(timezone.utc).isoformat()
    if window.retained_report_label is not None:
        details["retained_report"] = (
            safe_report_label_value(window.retained_report_label)
            or SOURCE_IDENTITY_WITHHELD
        )
    return (
        RestoreWarning(
            code="source_lost_purges_not_reapplied",
            message=(
                f"The source database {source_label} was acknowledged lost; "
                f"purges completed on it after {window.describe()} cannot be "
                "re-applied, so verify them before serving the restored database."
            ),
            details=details,
        ),
    )


def _source_lost_restore_record(
    history: _cross_database.CrossDatabaseHistory,
    window: _SourceLostWindow,
    *,
    restored_at: datetime,
) -> dict[str, Any] | None:
    """Return the durable record for an acknowledged lost source, if any."""
    if history.source_lost_database is None:
        return None
    retained_capture = None
    if window.retained_report_label is not None and window.started_at is not None:
        retained_capture = {
            "snapshot_id": (
                safe_report_label_value(window.retained_report_label)
                or SOURCE_IDENTITY_WITHHELD
            ),
            "captured_at": window.started_at.astimezone(timezone.utc).isoformat(),
        }
    return {
        "source_lost_acknowledgement": {
            "source_database": (
                safe_source_identity_text(history.source_lost_database)
                or SOURCE_IDENTITY_WITHHELD
            ),
            "acknowledged_at": restored_at.isoformat(),
            "warning_code": "source_lost_purges_not_reapplied",
            "window_start": (
                window.started_at.astimezone(timezone.utc).isoformat()
                if window.started_at is not None
                else None
            ),
            "window_basis": window.basis,
            "newest_retained_capture": retained_capture,
            "unrecoverable_window": (
                "purges completed on the source database after "
                f"{window.describe()} cannot be re-applied"
            ),
        }
    }


def _get_restore_compatibility_issues(artifact: Any) -> list[str]:
    """Return restore guardrail issues — delegates to the core implementation."""
    current_engine = str(
        django.db.connections["default"].settings_dict.get("ENGINE") or ""
    ).strip()
    return _core_get_restore_compatibility_issues(
        artifact,
        current_engine,
        installed_migration_hashes=_metadata._collect_module_migration_hashes(),
    )


@contextmanager
def _resolve_restore_source(
    *,
    artifact: Any = None,
    file_path: str | Path | None = None,
    snapshot_id: str | None = None,
    resolution_mode: RestoreSourceResolutionMode = RestoreSourceResolutionMode.REMOTE_FALLBACK,
    policy: BackupPolicySnapshot | None = None,
    remote_materializer: RemoteMaterializer | None = None,
) -> Iterator[ResolvedRestoreSource]:
    """Resolve one restore source — Django-backed wrapper around core."""
    resolved_policy: BackupPolicySnapshot | None = policy

    def _policy_resolver(art: ArtifactLike) -> Any:
        nonlocal resolved_policy
        resolved_policy = _state._resolve_artifact_remote_policy(
            cast("Any", art),
            resolved_policy or _policy._load_active_policy_snapshot(),
        )
        return resolved_policy

    with _core_resolve_restore_source(
        artifact=artifact,
        file_path=file_path,
        snapshot_id=snapshot_id,
        resolution_mode=resolution_mode,
        remote_materializer=remote_materializer
        or _remote._materialize_private_remote_key,
        snapshot_resolver=_resolve_authoritative_snapshot_dump,
        policy_resolver=_policy_resolver,
    ) as restore_source:
        yield restore_source


def _resolve_authoritative_snapshot_dump(snapshot_id: str) -> Any:
    """Resolve a snapshot id to its authoritative database dump artifact."""
    snapshot = _state.get_backup_snapshot(snapshot_id)
    if snapshot.status == "deleted":
        raise BackupRestoreBlocked(
            f"Restore blocked because snapshot '{snapshot.snapshot_id}' has been deleted or pruned."
        )

    artifact = snapshot.authoritative_dump
    if artifact is None:
        raise BackupRestoreBlocked(
            "Restore blocked because the requested snapshot does not have an "
            "authoritative database dump artifact."
        )

    return artifact


def _ensure_postgresql_18_restore_runtime(current_engine: str) -> None:
    """Require the current restore runtime — delegates to core + Django-backed checker."""
    from quickscale_core.dr_engine.recovery import (
        _ensure_postgresql_18_restore_runtime as _core_ensure_runtime,
    )

    _core_ensure_runtime(
        current_engine,
        require_contract=_metadata._require_postgresql_18_contract,
    )


def _restore_execution_allowed(*, allow_restore: bool = False) -> bool:
    """Return whether destructive restore execution is permitted (Django-backed).

    *allow_restore* is the owning module's destructive-restore decision for
    this request; the engine itself never reads that module's environment.
    """
    return _core_restore_execution_allowed(
        is_debug=_conf.settings.DEBUG, allow_restore=allow_restore
    )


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


def _validated_restore_source(
    restore_source: ResolvedRestoreSource,
    confirmation: str,
) -> None:
    """Reject an unconfirmed or invalid source before the archive copy."""
    _core_require_restore_source_confirmation(restore_source, confirmation)
    source_issues = _core_get_restore_source_validation_issues(restore_source)
    if source_issues:
        raise BackupRestoreBlocked(
            "Restore blocked because backup validation failed: "
            + "; ".join(source_issues)
        )


def _run_with_attempt_evidence(
    run: Callable[[], RestoreResult],
    record_failure: Callable[[BaseException], None],
) -> RestoreResult:
    """Run the restore body, recording a failed attempt before re-raising.

    The evidence records whether ``pg_restore`` committed; it never clears the
    marker.  A process kill leaves the same probe and attempt row for the
    operator command to inspect.
    """
    try:
        return run()
    except BaseException as error:
        record_failure(error)
        raise


def _execute_restore_for_resolved_source(
    restore_source: ResolvedRestoreSource,
    *,
    confirmation: str,
    dry_run: bool,
    allow_production: bool,
    shell_runner: ShellCommandRunner | None,
    allow_restore: bool = False,
    recorded_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_manifest_version: int | None = None,
    recorded_project_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_source_metadata: Mapping[str, Any] | None = None,
    recovery_point: datetime | None = None,
    allow_forward: bool = False,
    source_lost_confirmation: str | None = None,
    policy: BackupPolicySnapshot | None = None,
    guarded_connection_observer: (
        Callable[[_connection.ResolvedBackupConnection], None] | None
    ) = None,
    post_restore: Callable[[], None] | None = None,
) -> RestoreResult:
    """Run the guarded restore pipeline — Django-backed wrapper around core.

    *recovery_point* is the moment the restore source was captured.  An
    artifact-backed source derives the earliest recorded capture moment from
    its linked snapshot or artifact metadata; a restored report passes the
    recorded database-dump capture time.  The durable purge-authority
    preflight runs before any destructive primitive and refuses an
    unreconciled recovery point, except that a database restore carries the
    target's database purge history across the operation: the preflight reads
    that history, and the restore re-applies every record inside the same
    lifecycle lease after ``pg_restore``.  A purge with no database history
    still refuses, and an unreadable history refuses before any destructive
    step.  Immediately before ``pg_restore`` the owners record a durable
    restore-level replay-pending marker for the known history (and even when
    that history is empty), and it is cleared only after every record is
    re-applied; a failure after ``pg_restore`` re-applies the already-known
    history before it is reported, while the marker keeps the incomplete
    outcome detectable if the process stops or the replay is incomplete.

    An artifact captured from a different database contributes its captured
    history and requires the operator's read-only source declaration
    (``QS_BACKUPS_SOURCE_DB_URL``); the source's current history joins the same
    union and is re-read inside the lease.  An unreachable or unreadable source
    refuses before the database is replaced, because a purge recorded after the
    capture could otherwise return.  Every retained snapshot report of the
    artifact's recorded source contributes its captured history too, so a
    restore of an older point keeps purges recorded only in a newer capture; an
    unreadable retained report refuses before any destructive step.
    *source_lost_confirmation* is the typed acknowledgement of that source
    database's name when it is permanently lost; it skips the source read,
    keeps the captured history of every retained report, emits a warning that
    names the unrecoverable window — the newest readable same-source retained
    capture when it is strictly later than the restored capture, otherwise the
    restored capture — and records that window and its basis on the restored
    artifact's metadata.  *recorded_source_metadata* supplies the same capture
    keys for a source with no artifact row, such as a snapshot report restored
    by file path.

    The restore resolves its target through
    :func:`resolve_guarded_backup_connection`, so the identity guard also
    covers a dry run and the privilege guard covers execution.
    *guarded_connection_observer* receives that resolved connection so a
    caller can bind its post-restore work to the same database target.
    *allow_restore* is the owning module's destructive-restore decision for
    this request; omitting it refuses execution outside local ``DEBUG``.
    *post_restore* runs inside the lease after ``pg_restore`` and before the
    recorded purges are re-applied; a forward restore passes its schema
    advancement there so current-model purge logic never runs against the
    recovery point's older schema.  A forward restore also proves, before any
    destructive step, that the target's schema objects are all defined by the
    archive or that the target is empty; a target-only object would survive
    ``pg_restore --clean`` while the migration recorder rolled back, and the
    migration that created it would then fail after the database was replaced.
    """
    _require_regular_artifact_file(restore_source)
    default_connection_settings = django.db.connections["default"].settings_dict

    restore_snapshot: Any = None
    if restore_source.artifact is not None:
        restore_snapshot = _persistence.get_authoritative_snapshot_for_artifact(
            cast("PersistedBackupArtifact", restore_source.artifact)
        )

    resolved_recovery_point = recovery_point
    if resolved_recovery_point is None:
        resolved_recovery_point = _purge_barrier._recovery_point_or_none(
            getattr(restore_snapshot, "created_at", None)
        )
    if resolved_recovery_point is None and restore_source.artifact is not None:
        resolved_recovery_point = _artifact_capture_recovery_point(
            restore_source.artifact
        )
    cross_database_history = _cross_database.resolve_cross_database_history(
        artifact=restore_source.artifact,
        target_settings=default_connection_settings,
        recorded_metadata=recorded_source_metadata,
        source_lost_confirmation=source_lost_confirmation,
        retained_reports_loader=_report.collect_retained_report_metadata,
    )
    source_lost_window = _source_lost_window(
        cross_database_history,
        _lost_source_restore_capture(
            restore_source,
            resolved_recovery_point,
            recorded_source_metadata,
        ),
    )
    first_decision = _purge_barrier._require_restore_purge_barrier(
        recovery_point=resolved_recovery_point,
        operation="Restore",
        replay_allowed=True,
        external_history=cross_database_history.history,
    )
    purge_history: tuple[Any, ...] = first_decision.replay_history
    if not dry_run and allow_forward and purge_history and post_restore is None:
        raise BackupRestoreBlocked(
            "A forward database restore must advance the restored schema before "
            "it re-applies the target's recorded purges; pass the forward "
            "migration step as *post_restore*."
        )

    current_engine = str(default_connection_settings.get("ENGINE") or "").strip()
    backup_connection = _connection.resolve_guarded_backup_connection(
        default_connection_settings,
        operation="restore",
        verify_role=not dry_run,
    )
    if guarded_connection_observer is not None:
        guarded_connection_observer(backup_connection)

    media_warnings = _collect_media_restore_warnings(
        restore_source.artifact,
        restore_snapshot,
        recorded_manifest_version=recorded_manifest_version,
    )
    source_lost_warnings = _collect_source_lost_restore_warnings(
        cross_database_history,
        source_lost_window,
    )

    attempt: RestoreAttempt | None = None
    marker_tokens: dict[str, object] = {}
    lease: _lock._PostgreSQLLease | None = None
    finalizing_on_lease = False

    def _record_replay_marker() -> None:
        """Record the attempt evidence and the durable marker before ``pg_restore``."""
        nonlocal attempt, marker_tokens
        candidate = _purge_replay.build_restore_attempt(
            source_label=str(restore_source.confirmation_value),
            target_database=str(backup_connection.settings.get("NAME") or ""),
            cross_database=cross_database_history.cross_database,
            forward=allow_forward,
            archive_tables=_primitives._archive_table_names(
                execution_source.local_path
            ),
            history=purge_history,
        )
        # The attempt evidence is fail-closed when its table exists: a write
        # failure refuses the restore before pg_restore.  A pre-0005 owner
        # returns without evidence and keeps the marker write below.
        if lease is not None:
            with lease.verified_transaction() as cursor:
                marker_tokens = _purge_replay.mark_replay_pending(
                    purge_history, lease_cursor=cursor, attempt=candidate
                )
            # Do not run the failure writer for an attempt never committed.
            attempt = candidate
        else:
            attempt = candidate
            _purge_replay.begin_restore_attempt(attempt)
            marker_tokens = _purge_replay.mark_replay_pending(purge_history)

    def _record_attempt_failure(error: BaseException) -> None:
        """Offer a failed attempt's outcome to the evidence owners."""
        if attempt is None or finalizing_on_lease:
            return
        note = _purge_replay.finish_restore_attempt(attempt, error)
        if note:
            error.add_note(f"The restore-attempt evidence was not recorded: {note}")

    def _run() -> RestoreResult:
        nonlocal purge_history, finalizing_on_lease
        _require_forward_restore_target_compatible(
            archive_path=execution_source.local_path,
            backup_format=execution_source.backup_format,
            connection=backup_connection,
            current_engine=current_engine,
            allow_forward=allow_forward,
        )
        _require_archive_catalog_identity(
            archive_path=execution_source.local_path,
            backup_format=execution_source.backup_format,
            current_engine=current_engine,
            artifact=execution_source.artifact,
        )
        result = _core_execute_restore_for_resolved_source(
            execution_source,
            confirmation=confirmation,
            dry_run=dry_run,
            allow_production=allow_production,
            shell_runner=shell_runner,
            current_engine=current_engine,
            connection_settings=backup_connection.settings,
            is_debug=_conf.settings.DEBUG,
            allow_restore=allow_restore,
            pg_contract_checker=_metadata._require_postgresql_18_contract,
            installed_migration_hashes=_metadata._collect_module_migration_hashes(),
            installed_project_migration_hashes=(
                _metadata._collect_project_migration_hashes()
            ),
            recorded_migration_hashes=recorded_migration_hashes,
            recorded_manifest_version=recorded_manifest_version,
            recorded_project_migration_hashes=recorded_project_migration_hashes,
            allow_forward=allow_forward,
            before_restore=None if dry_run else _record_replay_marker,
        )

        if result.executed:
            try:
                # The history table is preserved while the migration recorder is
                # restored from the archive; reconcile it before a forward
                # migration would try to recreate it.
                _purge_replay.prepare_recorded_purge_history()
                if post_restore is not None:
                    # A forward restore replaces the schema with the recovery
                    # point's older one.  Advance it before current-model purge
                    # logic or persistence touches tables that may not have
                    # caught up yet.
                    post_restore()
                # A purge can complete on the source while pg_restore runs; it is
                # not covered by the target's advisory lock.  Re-read the source
                # once the database is replaced, before re-applying the union, so
                # the latest recorded purge still wins.
                try:
                    purge_history = _purge_replay.merge_purge_history(
                        purge_history,
                        cross_database_history.refresh(),
                    )
                except BackupRestoreBlocked as exc:
                    raise _primitives.BackupStageError(
                        "The database restore completed, but the source database "
                        "purge history could not be re-read. Keep traffic off and "
                        "run `manage.py quickscale_orgs_reconcile_restore`; retry "
                        "only when its report names it."
                    ) from exc
            except Exception as exc:
                # A step after pg_restore failed.  The database may already
                # contain a purged organization, so re-apply every purge that
                # was known before the failure.  The durable marker stays set
                # even when that fallback replay succeeds: a failed source
                # re-read may have missed a purge, so only a complete retry
                # may clear it.
                if purge_history:
                    try:
                        _purge_replay.reapply_recorded_purges(purge_history)
                    except _primitives.BackupError as replay_exc:
                        replay_exc.add_note(
                            "An earlier post-restore step also failed; its raw "
                            "diagnostics are withheld."
                        )
                        raise replay_exc from exc
                raise
            if purge_history:
                # The restore replaced the database with the recovery point, so
                # a purge recorded after that point is no longer reflected in
                # it.  Re-apply every recorded purge before the restore is
                # reported complete.
                _purge_replay.reapply_recorded_purges(purge_history)
            if lease is not None:
                # A failed finalization leaves the pre-existing evidence intact:
                # do not run the separate failure writer on another connection.
                finalizing_on_lease = True
                if attempt is None:
                    raise _primitives.BackupError(
                        "Restore returned without recording its replay marker."
                    )
                with lease.verified_transaction() as cursor:
                    _purge_replay.clear_replay_pending(
                        purge_history,
                        marker_tokens,
                        attempt.attempt_id,
                        lease_cursor=cursor,
                    )
            else:
                # The non-PostgreSQL unit harness uses the legacy lease.
                if attempt is not None:
                    _purge_replay.complete_restore_attempt(attempt)
                _purge_replay.clear_replay_pending(
                    purge_history,
                    marker_tokens,
                    attempt.attempt_id if attempt is not None else None,
                )
        replay_warnings = _purge_replay.purge_replay_warnings(
            purge_history,
            executed=result.executed,
            cross_database=cross_database_history.cross_database,
            source_lost=cross_database_history.source_lost_database is not None,
        )
        if replay_warnings:
            result = replace(
                result,
                warnings=(*replay_warnings, *result.warnings),
            )

        if result.executed and restore_source.artifact is not None:
            restored_at = _django_timezone.now()
            restore_warnings = _persist_restore_artifact_metadata(
                restore_source.artifact,
                restored_at=restored_at,
                snapshot=restore_snapshot,
                metadata_updates=_source_lost_restore_record(
                    cross_database_history,
                    source_lost_window,
                    restored_at=restored_at,
                ),
            )
            if restore_warnings:
                result = replace(
                    result,
                    warnings=(*result.warnings, *restore_warnings),
                )
        return result

    result: RestoreResult | None = None
    # Validate after the purge preflight, so its refusal keeps precedence, and
    # before the private copy, so an unconfirmed source is never copied.
    _validated_restore_source(restore_source, confirmation)
    with _stable_archive(restore_source, dry_run=dry_run) as execution_source:
        if dry_run:
            result = _run()
        else:
            # The advisory lock follows the project's serving database, not the
            # privileged restore role: the org purge takes the same lock from its
            # default connection, and SA407 allows the privileged URL to use a
            # documented host alias for that same database.  The already-resolved
            # guarded connection carries the lock on one direct session.
            try:
                with _lock.lifecycle_lease(
                    _configured_base_dir(),
                    default_connection_settings,
                    resolved_connection=backup_connection,
                ) as lease:
                    _lock._require_restore_lease(current_engine, lease)
                    # A purge that completed after the first preflight must not be
                    # overwritten by this restore's recovery point.  The second read
                    # also carries any history the first read did not see into the
                    # re-application below.
                    second_decision = _purge_barrier._require_restore_purge_barrier(
                        recovery_point=resolved_recovery_point,
                        operation="Restore",
                        replay_allowed=True,
                        external_history=cross_database_history.refresh(),
                    )
                    purge_history = _purge_replay.merge_purge_history(
                        purge_history,
                        second_decision.replay_history,
                    )
                    if allow_forward and purge_history and post_restore is None:
                        # A purge that completed after the first read must not reach
                        # replay against the recovery point's older schema either.
                        raise BackupRestoreBlocked(
                            "A forward database restore must advance the restored "
                            "schema before it re-applies the target's recorded "
                            "purges; pass the forward migration step as "
                            "*post_restore*."
                        )
                    result = _run_with_attempt_evidence(
                        _run,
                        _record_attempt_failure,
                    )
            except _lock.BackupLockReleaseError as exc:
                # The lease raises this only after its body completed, so the
                # restore already replaced the database and its result exists.
                # Keep every warning that result carries instead of replacing the
                # operator's only success report with the lock error.
                assert result is not None  # noqa: S101 - raised only after the body
                result = replace(
                    result,
                    warnings=(
                        *result.warnings,
                        RestoreWarning(
                            code="lifecycle_lock_release_failed",
                            message=(
                                "The restore completed and the database was "
                                f"replaced, but its lifecycle lock could not be "
                                f"released: {exc} Do not re-run the restore."
                            ),
                        ),
                    ),
                )

    assert result is not None  # noqa: S101 - both branches assign a result
    if media_warnings:
        result = replace(result, warnings=(*media_warnings, *result.warnings))
    if source_lost_warnings:
        result = replace(result, warnings=(*source_lost_warnings, *result.warnings))
    return result


def restore_backup_source(
    *,
    artifact: Any = None,
    file_path: str | Path | None = None,
    snapshot_id: str | None = None,
    confirmation: str,
    dry_run: bool = False,
    allow_production: bool = False,
    allow_restore: bool = False,
    resolution_mode: RestoreSourceResolutionMode = (
        RestoreSourceResolutionMode.REMOTE_FALLBACK
    ),
    shell_runner: ShellCommandRunner | None = None,
    policy: BackupPolicySnapshot | None = None,
    remote_materializer: RemoteMaterializer | None = None,
    recorded_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_manifest_version: int | None = None,
    recorded_project_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_source_metadata: Mapping[str, Any] | None = None,
    recovery_point: datetime | None = None,
    allow_forward: bool = False,
    source_lost_confirmation: str | None = None,
    guarded_connection_observer: (
        Callable[[_connection.ResolvedBackupConnection], None] | None
    ) = None,
    post_restore: Callable[[], None] | None = None,
) -> RestoreResult:
    """Run guarded restore validation or execution for one restore source.

    *recorded_migration_hashes*, *recorded_manifest_version*, and
    *recorded_project_migration_hashes* carry the manifest identity for a
    source that has no artifact row, such as a snapshot report restored by
    file path; a bare file that records none is refused.  The Django-backed
    restore path compares the identity with the installed modules and
    project-owned apps.  *recovery_point* carries the capture time for a
    source that has no artifact row; an artifact-backed source derives it from
    the artifact.  *recorded_source_metadata* carries that source's captured
    identity and purge history for a report restored by file path.  An artifact
    captured from a different database reads that database's current purge
    history over the read-only connection declared in
    ``QS_BACKUPS_SOURCE_DB_URL`` and refuses when it is unreachable; every
    retained report of the same source contributes its captured history, and a
    request that types the recorded source database name in
    *source_lost_confirmation* skips the source read when the database is lost.  Pass
    *allow_forward* only when the caller completes the forward migration; pass
    that step as *post_restore* so it runs inside the lease before the recorded
    purges are re-applied and the artifact metadata is persisted.  A forward
    restore is refused before any destructive step when the target has schema
    objects the archive does not define and the target is not empty; after
    review, remove those objects and their migration-recorder rows, then retry
    so the forward migration recreates them.  The engine preflight accepts an
    empty target, but a caller that reads its own catalog before this call must
    prepare that catalog first.  A caller
    that runs post-restore work on the same target passes
    *guarded_connection_observer* to receive the guarded connection instead of
    resolving it again.  *allow_restore* is the owning module's
    destructive-restore decision for this request; omitting it refuses
    execution outside local ``DEBUG``.
    """
    with _resolve_restore_source(
        artifact=artifact,
        file_path=file_path,
        snapshot_id=snapshot_id,
        resolution_mode=resolution_mode,
        policy=policy,
        remote_materializer=remote_materializer,
    ) as restore_source:
        return _execute_restore_for_resolved_source(
            restore_source,
            confirmation=confirmation,
            dry_run=dry_run,
            allow_production=allow_production,
            allow_restore=allow_restore,
            shell_runner=shell_runner,
            recorded_migration_hashes=recorded_migration_hashes,
            recorded_manifest_version=recorded_manifest_version,
            recorded_project_migration_hashes=recorded_project_migration_hashes,
            recorded_source_metadata=recorded_source_metadata,
            recovery_point=recovery_point,
            allow_forward=allow_forward,
            source_lost_confirmation=source_lost_confirmation,
            policy=policy,
            guarded_connection_observer=guarded_connection_observer,
            post_restore=post_restore,
        )


def restore_backup_artifact(
    artifact: Any,
    *,
    confirmation: str,
    dry_run: bool = False,
    allow_production: bool = False,
    allow_restore: bool = False,
    resolution_mode: RestoreSourceResolutionMode = (
        RestoreSourceResolutionMode.REMOTE_FALLBACK
    ),
    shell_runner: ShellCommandRunner | None = None,
    policy: BackupPolicySnapshot | None = None,
    remote_materializer: RemoteMaterializer | None = None,
    source_lost_confirmation: str | None = None,
) -> RestoreResult:
    """Run guarded restore validation or execution for a backup artifact."""
    return restore_backup_source(
        artifact=artifact,
        confirmation=confirmation,
        dry_run=dry_run,
        allow_production=allow_production,
        allow_restore=allow_restore,
        resolution_mode=resolution_mode,
        shell_runner=shell_runner,
        policy=policy,
        remote_materializer=remote_materializer,
        source_lost_confirmation=source_lost_confirmation,
    )


def _stage_admin_restore_upload(
    uploaded_file: Any,
    *,
    staging_directory: Path,
) -> StagedAdminRestoreUpload:
    """Write one uploaded admin restore file into a quarantined staging directory."""
    original_name = str(getattr(uploaded_file, "name", "")).strip()
    staged_name = Path(original_name).name or "uploaded-backup.dump"
    staged_path = staging_directory / staged_name
    digest = hashlib.sha256()
    size_bytes = 0

    try:
        with staged_path.open("wb") as handle:
            for chunk in _iter_admin_restore_upload_chunks(uploaded_file):
                if not chunk:
                    continue
                digest.update(chunk)
                handle.write(chunk)
                size_bytes += len(chunk)
    except OSError as exc:
        raise _primitives.BackupError(
            f"Unable to stage uploaded backup file: {exc}"
        ) from exc

    if size_bytes < 1:
        raise BackupRestoreBlocked(
            "Restore blocked because the uploaded backup file is empty."
        )

    return _lock.StagedAdminRestoreUpload(
        local_path=staged_path,
        checksum_sha256=digest.hexdigest(),
        size_bytes=size_bytes,
    )


def _iter_admin_restore_upload_chunks(uploaded_file: Any) -> Iterator[bytes]:
    """Yield admin-uploaded restore bytes across Django upload implementations."""
    chunks_method = getattr(uploaded_file, "chunks", None)
    if callable(chunks_method):
        yielded_chunk = False
        for chunk in chunks_method():
            yielded_chunk = True
            if isinstance(chunk, bytes):
                yield chunk
            else:
                yield bytes(chunk)
        if yielded_chunk:
            return

    read_method = getattr(uploaded_file, "read", None)
    if not callable(read_method):
        raise _primitives.BackupError(
            "Uploaded backup file does not provide a readable stream."
        )

    payload = read_method()
    if isinstance(payload, str):
        yield payload.encode("utf-8")
        return
    if isinstance(payload, bytes):
        yield payload
        return
    raise _primitives.BackupError(
        "Uploaded backup file did not return bytes when read."
    )


def _cleanup_admin_restore_upload_directory(staging_directory: Path) -> str | None:
    """Delete one quarantined admin restore staging directory."""
    try:
        shutil.rmtree(staging_directory)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return str(exc)
    return None


def _resolve_admin_uploaded_restore_artifact(
    *,
    checksum_sha256: str,
    size_bytes: int,
) -> PersistedBackupArtifact:
    """Resolve an uploaded file to exactly one trusted authoritative artifact.

    Delegates the ORM query and trust resolution to the registered persistence
    provider through the typed core ``resolve_admin_uploaded_restore_artifact``
    seam in ``quickscale_core.dr_engine.persistence``.
    """
    return _persistence.resolve_admin_uploaded_restore_artifact(
        checksum_sha256=checksum_sha256, size_bytes=size_bytes
    )


def _persist_restore_artifact_metadata(
    artifact: Any,
    *,
    restored_at: datetime,
    snapshot: Any = None,
    metadata_updates: dict[str, Any] | None = None,
) -> tuple[RestoreWarning, ...]:
    """Persist the restored artifact and snapshot metadata.

    The provider recreates the artifact row the restored database no longer
    contains and relinks its snapshot.  *metadata_updates* records a
    request-specific restore decision on the recreated artifact.  A metadata
    failure raises; it is never reported as a warning on an otherwise
    successful restore.

    SA89b Phase 1: delegates to the persistence provider.
    """
    return _persistence.update_artifact_after_restore(
        artifact,
        restored_at=restored_at,
        snapshot=snapshot,
        metadata_updates=metadata_updates,
    )


def restore_admin_uploaded_backup(
    uploaded_file: Any,
    *,
    confirmation: str,
    dry_run: bool = False,
    allow_production: bool = False,
    allow_restore: bool = False,
    shell_runner: ShellCommandRunner | None = None,
    stale_threshold_minutes: int = 30,
) -> RestoreResult:
    """Restore one admin-uploaded backup after trusted snapshot-backed matching."""
    staging_directory = Path(
        _tempfile.mkdtemp(prefix="quickscale-backups-admin-upload-")
    )
    result: RestoreResult | None = None

    try:
        staged_upload = _stage_admin_restore_upload(
            uploaded_file,
            staging_directory=staging_directory,
        )
        trusted_artifact = _resolve_admin_uploaded_restore_artifact(
            checksum_sha256=staged_upload.checksum_sha256,
            size_bytes=staged_upload.size_bytes,
        )

        # CR-SA38-001: stale-aware RESTORING guard — parity with
        # prepare_admin_uploaded_restore_artifact (services.py) so the
        # uploaded-file dry-run path applies the same eligibility guard
        # and recovery guidance as the recorded-artifact branch.
        if trusted_artifact.status == "restoring":
            stale_threshold = _django_timezone.now() - timedelta(
                minutes=stale_threshold_minutes
            )
            if (
                trusted_artifact.restore_started_at is not None
                and trusted_artifact.restore_started_at < stale_threshold
            ):
                raise BackupRestoreBlocked(
                    "This backup artifact's restore appears stale "
                    f"(started at {trusted_artifact.restore_started_at:%Y-%m-%d %H:%M:%S} UTC) — "
                    "the child process likely died. Reset the artifact status "
                    "from the BackupArtifact admin list to retry."
                )
            raise BackupRestoreBlocked(
                "This backup artifact is currently being "
                "restored. Wait for the restore to "
                "complete before retrying."
            )

        result = _execute_restore_for_resolved_source(
            ResolvedRestoreSource(
                confirmation_value=trusted_artifact.filename,
                local_path=staged_upload.local_path,
                backup_format=trusted_artifact.backup_format,
                artifact=trusted_artifact,
            ),
            confirmation=confirmation,
            dry_run=dry_run,
            allow_production=allow_production,
            allow_restore=allow_restore,
            shell_runner=shell_runner,
        )
    except Exception as exc:
        cleanup_error = _cleanup_admin_restore_upload_directory(staging_directory)
        if cleanup_error is not None:
            exc.add_note(
                "Failed to clean up staged admin restore upload directory "
                f"'{staging_directory}': {cleanup_error}"
            )
        raise

    assert result is not None  # noqa: S101 - internal invariant guaranteed by the caller
    cleanup_error = _cleanup_admin_restore_upload_directory(staging_directory)
    if cleanup_error is None:
        return result

    return replace(
        result,
        warnings=(
            *result.warnings,
            RestoreWarning(
                code="admin_restore_upload_cleanup_failed",
                message=(
                    "Restore completed, but the staged admin upload directory "
                    "could not be cleaned up automatically."
                ),
                details={
                    "staging_directory": str(staging_directory),
                    "error": cleanup_error,
                },
            ),
        ),
    )
