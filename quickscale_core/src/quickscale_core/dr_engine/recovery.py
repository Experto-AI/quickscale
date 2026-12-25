"""Restore/orchestration contracts and helpers — Django-free DR engine foundation.

These are the platform-level restore contracts and orchestration helpers defined
in docs/technical/decisions-recovery.md § Disaster Recovery Engine Boundary Contract
(F5 / M10), phase F5.2b. They have no Django dependency and may be imported
by the CLI layer, the embeddable backups module, or any future consumer.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Callable, Iterator, Mapping

from quickscale_core.dr_engine._safe_failures import (
    BackupStageError,
    safe_restore_target_identity,
)
from quickscale_core.dr_engine.primitives import (
    BackupError,
    ShellCommandRunner,
)
import quickscale_core.dr_engine._primitives as _primitives
from quickscale_core.dr_engine._primitives import (
    _POSTGRESQL_CUSTOM_ARCHIVE_MAGIC,
    _REQUIRED_POSTGRESQL_MAJOR,
)
from quickscale_core.dr_engine._recovery_compatibility import (
    ArtifactLike as ArtifactLike,
    RemoteMaterializer as RemoteMaterializer,
    ResolvedRestoreSource as ResolvedRestoreSource,
    RestoreResult as RestoreResult,
    RestoreSourceResolutionMode as RestoreSourceResolutionMode,
    RestoreWarning as RestoreWarning,
    _collect_artifact_manifest_version as _collect_artifact_manifest_version,
    _collect_artifact_migration_hashes as _collect_artifact_migration_hashes,
    _collect_artifact_project_migration_hashes as _collect_artifact_project_migration_hashes,
    _collect_metadata_migration_hashes as _collect_metadata_migration_hashes,
    _get_manifest_identity_issues as _get_manifest_identity_issues,
    _get_migration_content_issues as _get_migration_content_issues,
    _get_project_migration_content_issues as _get_project_migration_content_issues,
    _get_restore_source_migration_issues as _get_restore_source_migration_issues,
)


# ---------------------------------------------------------------------------
# Error classes
# ---------------------------------------------------------------------------


class BackupRestoreBlocked(BackupError):
    """Raised when destructive restore execution is intentionally blocked."""


# ---------------------------------------------------------------------------
# Protocols
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------


def _normalize_restore_file_path(file_path: str | Path) -> Path:
    """Resolve operator-supplied restore file paths relative to the current cwd."""
    resolved_path = Path(file_path).expanduser()
    if not resolved_path.is_absolute():
        resolved_path = Path.cwd() / resolved_path
    return resolved_path


def _detect_restore_file_format(file_path: Path) -> str:
    """Infer the operator-supplied restore input format from the file name."""
    if file_path.suffix.lower() == ".json":
        return "json"
    return "pg_dump_custom"


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def _collect_local_backup_validation_issues(
    local_path: Path | None,
    *,
    backup_format: str,
    expected_checksum: str | None = None,
    expected_size: int | None = None,
) -> list[str]:
    """Validate one local backup file without mutating artifact state."""
    issues: list[str] = []

    if local_path is None or not local_path.exists():
        issues.append("local backup artifact is missing")
        return issues

    if expected_checksum is not None:
        calculated_checksum = _primitives._compute_sha256(local_path)
        if calculated_checksum != expected_checksum:
            issues.append("checksum mismatch detected")

    if expected_size is not None:
        actual_size = local_path.stat().st_size
        if actual_size != expected_size:
            issues.append("size mismatch detected")

    if backup_format == "json":
        try:
            json.loads(local_path.read_text(encoding="utf-8"))
        except UnicodeDecodeError:
            issues.append("json backup payload is not valid JSON")
        except json.JSONDecodeError:
            issues.append("json backup payload is not valid JSON")

    return issues


def _get_restore_source_validation_issues(
    restore_source: ResolvedRestoreSource,
) -> list[str]:
    """Return validation issues for the resolved restore source."""
    if restore_source.artifact is not None:
        return _collect_local_backup_validation_issues(
            restore_source.local_path,
            backup_format=restore_source.artifact.backup_format,
            expected_checksum=restore_source.artifact.checksum_sha256,
            expected_size=restore_source.artifact.size_bytes,
        )

    if not restore_source.local_path.exists():
        return [f"restore file not found: {restore_source.local_path}"]
    if not restore_source.local_path.is_file():
        return [f"restore file is not a regular file: {restore_source.local_path}"]
    return []


# ---------------------------------------------------------------------------
# Compatibility helpers
# ---------------------------------------------------------------------------


def _get_restore_compatibility_issues(
    artifact: ArtifactLike,
    current_engine: str,
    *,
    installed_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    installed_project_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    allow_forward: bool = False,
) -> list[str]:
    """Return restore guardrail issues for current database engine compatibility.

    With *installed_migration_hashes* the recorded migration content identity
    must be able to advance under it; a changed, missing, or unrecorded entry
    is refused.  *installed_project_migration_hashes* enables the manifest
    version and project-app identity gate the same way.  The Django-backed
    restore path always supplies both.
    """
    issues: list[str] = []
    current_engine_family = _primitives._database_engine_family(current_engine)
    artifact_engine_family = _primitives._database_engine_family(
        artifact.database_engine
    )

    if artifact_engine_family != current_engine_family:
        issues.append(
            "artifact database engine "
            f"'{artifact.database_engine}' is incompatible with current database "
            f"engine '{current_engine}'"
        )

    expected_format = _primitives._expected_backup_format_for_engine(current_engine)
    if artifact.backup_format != expected_format:
        issues.append(
            "artifact backup format "
            f"'{artifact.backup_format}' is incompatible with current database "
            f"engine '{current_engine}' (expected '{expected_format}')"
        )

    if (
        artifact_engine_family == "postgresql"
        and artifact.backup_format == "pg_dump_custom"
    ):
        if (
            artifact.database_server_major is not None
            and artifact.database_server_major != _REQUIRED_POSTGRESQL_MAJOR
        ):
            issues.append(
                "artifact database server major "
                f"'{artifact.database_server_major}' is incompatible with the "
                f"PostgreSQL {_REQUIRED_POSTGRESQL_MAJOR} restore contract"
            )
        if (
            artifact.dump_client_major is not None
            and artifact.dump_client_major != _REQUIRED_POSTGRESQL_MAJOR
        ):
            issues.append(
                "artifact dump client major "
                f"'{artifact.dump_client_major}' is incompatible with the "
                f"PostgreSQL {_REQUIRED_POSTGRESQL_MAJOR} restore contract"
            )

    if installed_migration_hashes is not None:
        issues.extend(
            _get_migration_content_issues(
                _collect_artifact_migration_hashes(artifact),
                installed_migration_hashes,
                allow_forward=allow_forward,
            )
        )
    if installed_project_migration_hashes is not None:
        issues.extend(
            _get_manifest_identity_issues(
                _collect_artifact_manifest_version(artifact),
                _collect_artifact_project_migration_hashes(artifact),
                installed_project_migration_hashes,
                allow_forward=allow_forward,
            )
        )

    return issues


def _get_restore_source_compatibility_issues(
    restore_source: ResolvedRestoreSource,
    current_engine: str,
    *,
    installed_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    installed_project_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_manifest_version: int | None = None,
    recorded_project_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    allow_forward: bool = False,
) -> list[str]:
    """Return compatibility issues for artifact and operator-supplied sources.

    With *installed_migration_hashes* the source's recorded migration content
    identity must be able to advance under it; *recorded_migration_hashes*
    carries that identity for a source that has no artifact row.
    *installed_project_migration_hashes* enables the manifest version and
    project-app identity gate, using the artifact's recorded manifest or the
    caller-supplied *recorded_manifest_version* and
    *recorded_project_migration_hashes* for a file source.
    """
    issues: list[str] = []
    if restore_source.artifact is not None:
        issues.extend(
            _get_restore_compatibility_issues(restore_source.artifact, current_engine)
        )
    elif _primitives._database_engine_family(current_engine) != "postgresql":
        issues.append(
            "operator-supplied restore files require a PostgreSQL target database"
        )

    if installed_migration_hashes is not None:
        issues.extend(
            _get_restore_source_migration_issues(
                restore_source,
                installed_migration_hashes,
                recorded_migration_hashes=recorded_migration_hashes,
                allow_forward=allow_forward,
            )
        )
    if installed_project_migration_hashes is not None:
        artifact = restore_source.artifact
        project_hashes: Mapping[str, Mapping[str, str]] | None
        if artifact is not None:
            manifest_version = _collect_artifact_manifest_version(artifact)
            project_hashes = _collect_artifact_project_migration_hashes(artifact)
        else:
            manifest_version = recorded_manifest_version
            project_hashes = recorded_project_migration_hashes
        issues.extend(
            _get_manifest_identity_issues(
                manifest_version,
                project_hashes,
                installed_project_migration_hashes,
                allow_forward=allow_forward,
            )
        )
    return issues


# ---------------------------------------------------------------------------
# Operator-supplied custom archive validation
# ---------------------------------------------------------------------------


def _ensure_operator_supplied_custom_archive_valid(
    restore_source: ResolvedRestoreSource,
    *,
    shell_runner: ShellCommandRunner | None = None,
) -> None:
    """Require file-mode restore inputs to be real PostgreSQL custom archives."""
    if (
        restore_source.artifact is not None
        or restore_source.backup_format != "pg_dump_custom"
    ):
        return

    try:
        with restore_source.local_path.open("rb") as handle:
            archive_magic = handle.read(len(_POSTGRESQL_CUSTOM_ARCHIVE_MAGIC))
    except OSError as exc:
        raise BackupRestoreBlocked(
            "Restore blocked because the operator-supplied file could not be "
            f"inspected: {exc}"
        ) from exc

    if archive_magic != _POSTGRESQL_CUSTOM_ARCHIVE_MAGIC:
        raise BackupRestoreBlocked(
            "Restore blocked because operator-supplied file is not a valid "
            "PostgreSQL custom archive."
        )

    runner = shell_runner or _primitives._run_shell_command
    try:
        runner(["pg_restore", "--list", str(restore_source.local_path)], env=None)
    except BackupError as exc:
        raise BackupRestoreBlocked(
            "Restore blocked because operator-supplied file is not a valid "
            f"PostgreSQL custom archive: {exc}"
        ) from exc


# ---------------------------------------------------------------------------
# PostgreSQL 18 restore runtime enforcement
# ---------------------------------------------------------------------------


def _ensure_postgresql_18_restore_runtime(
    current_engine: str,
    *,
    require_contract: Callable[[str, str, str], tuple[str, int, str, int]]
    | None = None,
) -> None:
    """Require the current restore runtime to satisfy the PostgreSQL 18 contract.

    When *require_contract* is provided (the Django-backed checker from the
    backups module), the full server+tools version check runs.  When it is
    *None* the non-PostgreSQL engine check is still enforced but the version
    contract check is deferred to the caller.
    """
    if _primitives._database_engine_family(current_engine) != "postgresql":
        return

    if require_contract is not None:
        try:
            require_contract(
                current_engine,
                "pg_restore",
                "restore",
            )
        except BackupError as exc:
            raise BackupRestoreBlocked(str(exc)) from exc


# ---------------------------------------------------------------------------
# Restore execution gate
# ---------------------------------------------------------------------------


def _restore_execution_allowed(
    *, is_debug: bool = False, allow_restore: bool = False
) -> bool:
    """Return whether destructive restore execution is permitted.

    When *is_debug* is *True* (the Django ``settings.DEBUG`` equivalent),
    execution is always allowed.  Otherwise the restore request must carry
    *allow_restore*, the owning module's destructive-restore decision.  The
    engine never reads the module's environment variable itself; a request
    that omits the parameter refuses.
    """
    return is_debug or allow_restore


# ---------------------------------------------------------------------------
# Restore source resolution
# ---------------------------------------------------------------------------


@contextmanager
def _resolve_restore_source(
    *,
    artifact: ArtifactLike | None = None,
    file_path: str | Path | None = None,
    snapshot_id: str | None = None,
    resolution_mode: RestoreSourceResolutionMode = RestoreSourceResolutionMode.REMOTE_FALLBACK,
    remote_materializer: RemoteMaterializer | None = None,
    snapshot_resolver: Callable[[str], ArtifactLike] | None = None,
    policy_resolver: Callable[[ArtifactLike], Any] | None = None,
) -> Iterator[ResolvedRestoreSource]:
    """Resolve one restore source into a local file path for the guarded pipeline.

    Parameters
    ----------
    artifact:
        A resolved artifact (or artifact-like) instance.
    file_path:
        Operator-supplied file path for direct restore.
    snapshot_id:
        Snapshot identifier, resolved via *snapshot_resolver*.
    resolution_mode:
        Whether remote materialization is allowed as a fallback.
    remote_materializer:
        Callable that materialises a remote key to a local path.
    snapshot_resolver:
        Callable that resolves a *snapshot_id* to an ``ArtifactLike``.
    policy_resolver:
        Callable that resolves the remote-storage policy for an artifact.

    Exactly one of *artifact*, *file_path*, or *snapshot_id* must be
    provided.
    """
    provided_source_count = sum(
        source is not None for source in (artifact, file_path, snapshot_id)
    )
    if provided_source_count != 1:
        raise BackupRestoreBlocked(
            "Choose exactly one restore source: an artifact id, "
            "--snapshot-id, or --file PATH."
        )

    # File path branch — pure path resolution, no Django needed.
    if file_path is not None:
        resolved_path = _normalize_restore_file_path(file_path)
        yield ResolvedRestoreSource(
            confirmation_value=resolved_path.name,
            local_path=resolved_path,
            backup_format=_detect_restore_file_format(resolved_path),
        )
        return

    if snapshot_id is not None:
        if snapshot_resolver is None:
            raise BackupRestoreBlocked(
                "Restore blocked because snapshot resolution is not available "
                "in this context."
            )
        artifact = snapshot_resolver(snapshot_id)

    # Artifact branch — local path or remote materialization.
    assert artifact is not None  # noqa: S101 - internal invariant guaranteed by the caller
    local_path = Path(artifact.local_path) if artifact.local_path else None
    if local_path is not None and local_path.exists():
        yield ResolvedRestoreSource(
            confirmation_value=artifact.filename,
            local_path=local_path,
            backup_format=artifact.backup_format,
            artifact=artifact,
        )
        return

    if resolution_mode == RestoreSourceResolutionMode.LOCAL_ONLY:
        raise BackupRestoreBlocked(
            "Restore blocked because the local backup artifact is missing and "
            "this restore source resolution mode does not allow private remote "
            "materialization."
        )

    if not artifact.remote_key:
        raise BackupRestoreBlocked(
            "Restore blocked because the local backup artifact is missing and no "
            "private remote artifact is available."
        )

    if remote_materializer is None:
        raise BackupRestoreBlocked(
            "Restore blocked because private remote materialization is not "
            "available in this context."
        )

    policy: Any = None
    if policy_resolver is not None:
        policy = policy_resolver(artifact)

    with TemporaryDirectory(prefix="quickscale-backups-restore-") as temp_dir:
        materialized_path = Path(temp_dir) / artifact.filename
        try:
            remote_materializer(artifact.remote_key, policy, materialized_path)
        except Exception:
            raise BackupRestoreBlocked(
                "Restore blocked because private remote materialization failed for "
                f"{artifact.filename}; check the configured private-remote "
                "credentials, bucket and network."
            ) from None

        if not materialized_path.exists():
            raise BackupRestoreBlocked(
                "Restore blocked because private remote materialization did not "
                f"produce a local file for {artifact.filename}."
            )

        yield ResolvedRestoreSource(
            confirmation_value=artifact.filename,
            local_path=materialized_path,
            backup_format=artifact.backup_format,
            artifact=artifact,
        )


# ---------------------------------------------------------------------------
# Restore execution pipeline
# ---------------------------------------------------------------------------


def _require_restore_source_confirmation(
    restore_source: ResolvedRestoreSource, confirmation: str
) -> None:
    """Refuse a mismatched confirmation or an export-only source."""
    if confirmation.strip() != restore_source.confirmation_value:
        raise BackupRestoreBlocked(
            "Confirmation must exactly match the backup filename."
        )

    if not restore_source.is_export_only():
        return
    if restore_source.artifact is None:
        raise BackupRestoreBlocked(
            "Restore blocked because JSON file inputs are not a supported "
            "restore input."
        )
    raise BackupRestoreBlocked(
        "Restore blocked because export_only artifacts are not a supported "
        "restore input."
    )


def _restore_source_compatibility_failures(
    restore_source: ResolvedRestoreSource,
    resolved_engine: str,
    *,
    installed_migration_hashes: Mapping[str, Mapping[str, str]] | None,
    installed_project_migration_hashes: Mapping[str, Mapping[str, str]] | None,
    recorded_migration_hashes: Mapping[str, Mapping[str, str]] | None,
    recorded_manifest_version: int | None,
    recorded_project_migration_hashes: Mapping[str, Mapping[str, str]] | None,
    allow_forward: bool,
) -> list[str]:
    """Return compatibility issues for the resolved source and installed code."""
    if resolved_engine:
        return _get_restore_source_compatibility_issues(
            restore_source,
            resolved_engine,
            installed_migration_hashes=installed_migration_hashes,
            installed_project_migration_hashes=installed_project_migration_hashes,
            recorded_migration_hashes=recorded_migration_hashes,
            recorded_manifest_version=recorded_manifest_version,
            recorded_project_migration_hashes=recorded_project_migration_hashes,
            allow_forward=allow_forward,
        )
    if installed_migration_hashes is None:
        return []
    issues = _get_restore_source_migration_issues(
        restore_source,
        installed_migration_hashes,
        recorded_migration_hashes=recorded_migration_hashes,
        allow_forward=allow_forward,
    )
    if installed_project_migration_hashes is not None:
        artifact = restore_source.artifact
        issues.extend(
            _get_manifest_identity_issues(
                (
                    _collect_artifact_manifest_version(artifact)
                    if artifact is not None
                    else recorded_manifest_version
                ),
                (
                    _collect_artifact_project_migration_hashes(artifact)
                    if artifact is not None
                    else recorded_project_migration_hashes
                ),
                installed_project_migration_hashes,
                allow_forward=allow_forward,
            )
        )
    return issues


def _raise_restore_compatibility_failure(
    restore_source: ResolvedRestoreSource, issues: list[str]
) -> None:
    """Raise the compatibility refusal for a resolved source."""
    prefix = (
        "Restore blocked because artifact compatibility validation failed: "
        if restore_source.artifact is not None
        else "Restore blocked because restore compatibility validation failed: "
    )
    raise BackupRestoreBlocked(prefix + "; ".join(issues))


def _run_restore_command(
    restore_source: ResolvedRestoreSource,
    *,
    resolved_engine: str,
    connection_settings: dict[str, Any] | None,
    shell_runner: ShellCommandRunner | None,
    pg_contract_checker: Callable[..., Any] | None,
    before_restore: Callable[[], None] | None = None,
) -> None:
    """Enforce the restore runtime, build the command, and execute it.

    *before_restore* runs after every validation has passed and immediately
    before the ``pg_restore`` process starts, so a caller can record durable
    state that must exist if the process dies at the destructive step.
    """
    if resolved_engine:
        _ensure_postgresql_18_restore_runtime(
            resolved_engine,
            require_contract=pg_contract_checker,
        )
    _ensure_operator_supplied_custom_archive_valid(
        restore_source,
        shell_runner=shell_runner,
    )
    command, env = _primitives._build_pg_restore_command(
        restore_source.local_path,
        connection_settings or {},
    )
    if before_restore is not None:
        before_restore()
    runner = shell_runner or _primitives._run_shell_command
    target = safe_restore_target_identity(connection_settings)
    recovery_point = restore_source.confirmation_value
    try:
        runner(command, env=env)
    except BackupStageError as exc:
        raise BackupStageError(
            f"Database restore failed for target {target} from recovery point "
            f"{recovery_point}: {exc}"
        ) from exc
    except BackupError:
        raise BackupStageError(
            f"Database restore failed for target {target} from recovery point "
            f"{recovery_point}; raw diagnostics are withheld."
        ) from None


def _execute_restore_for_resolved_source(
    restore_source: ResolvedRestoreSource,
    *,
    confirmation: str,
    dry_run: bool,
    allow_production: bool,
    shell_runner: ShellCommandRunner | None = None,
    current_engine: str | None = None,
    connection_settings: dict[str, Any] | None = None,
    is_debug: bool = False,
    allow_restore: bool = False,
    pg_contract_checker: Callable[..., Any] | None = None,
    installed_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    installed_project_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    recorded_manifest_version: int | None = None,
    recorded_project_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    allow_forward: bool = False,
    before_restore: Callable[[], None] | None = None,
) -> RestoreResult:
    """Run the guarded restore pipeline for one resolved restore source.

    This is the Django-free core that combines validation, compatibility
    checks, the execution gate, and the ``pg_restore`` call.

    Parameters
    ----------
    restore_source:
        Resolved restore source from ``_resolve_restore_source``.
    confirmation:
        Operator-supplied confirmation value that must match the source name.
    dry_run:
        When *True* run validation checks only without executing restore.
    allow_production:
        When *True* record explicit destructive-restore intent (the request
        gate still applies outside ``DEBUG`` mode).
    shell_runner:
        Optional shell command runner override.
    current_engine:
        The current database engine string (e.g.
        ``"django.db.backends.postgresql"``).  Pass *None* to skip
        engine-specific compatibility and runtime checks.
    connection_settings:
        Database connection parameters for ``pg_restore`` (e.g. ``HOST``,
        ``PORT``, ``USER``, ``NAME``, ``PASSWORD``).  Required when
        *dry_run* is *False* and a PostgreSQL restore must execute.
    is_debug:
        When *True* bypass the destructive-restore request gate (callers
        should pass ``True`` only in local development contexts).
    allow_restore:
        Destructive-restore permission for this request, supplied by the
        owning module's operator gate.  A request that omits it is refused
        outside *is_debug*.  The engine never reads the module's environment
        variable itself.
    pg_contract_checker:
        Optional callable that enforces the PostgreSQL 18 server and client
        tooling contract.  When *None* only the engine-family check runs; the
        Django-backed caller should provide
        ``_require_postgresql_18_contract`` to enforce full version
        requirements.
    installed_migration_hashes:
        Migration content identity of the running code, per module.  When
        provided, an artifact whose recorded migration hashes cannot advance
        under it — or that records none — is refused before any destructive
        step.  The Django-backed restore path always supplies it.
    installed_project_migration_hashes:
        Migration content identity of the running code, per project-owned app.
        When provided, the artifact manifest's format version and recorded
        project identity are enforced the same way as the module identity.
    recorded_migration_hashes:
        Migration content identity recorded for a source that has no artifact
        row, such as a snapshot report restored by file path; a bare file that
        records none is refused.  Ignored for artifact-backed sources.
    recorded_manifest_version:
        Manifest format version recorded for a source that has no artifact row.
    recorded_project_migration_hashes:
        Project-app migration identity recorded for a source that has no
        artifact row.
    allow_forward:
        When *True* the caller completes the forward migration after the
        restore (the DR snapshot route); *False* requires exact content.
    before_restore:
        Optional callback invoked after every pre-execution validation and
        immediately before ``pg_restore`` starts.  The Django-backed restore
        uses it to record the durable purge replay-pending marker, so a crash
        at the destructive step leaves that state behind.  It is not invoked
        for a dry run, and a callback failure refuses the restore before the
        database is replaced.
    """
    _require_restore_source_confirmation(restore_source, confirmation)

    source_issues = _get_restore_source_validation_issues(restore_source)
    if source_issues:
        raise BackupRestoreBlocked(
            "Restore blocked because backup validation failed: "
            + "; ".join(source_issues)
        )

    resolved_engine = (current_engine or "").strip()
    compatibility_issues = _restore_source_compatibility_failures(
        restore_source,
        resolved_engine,
        installed_migration_hashes=installed_migration_hashes,
        installed_project_migration_hashes=installed_project_migration_hashes,
        recorded_migration_hashes=recorded_migration_hashes,
        recorded_manifest_version=recorded_manifest_version,
        recorded_project_migration_hashes=recorded_project_migration_hashes,
        allow_forward=allow_forward,
    )
    if compatibility_issues:
        _raise_restore_compatibility_failure(restore_source, compatibility_issues)

    if dry_run:
        if resolved_engine:
            _ensure_postgresql_18_restore_runtime(
                resolved_engine,
                require_contract=pg_contract_checker,
            )
        _ensure_operator_supplied_custom_archive_valid(
            restore_source,
            shell_runner=shell_runner,
        )
        return RestoreResult(
            executed=False,
            dry_run=True,
            message="Restore validation completed successfully (dry run).",
        )

    if not _restore_execution_allowed(is_debug=is_debug, allow_restore=allow_restore):
        message = (
            "Restore execution is blocked because the restore request does "
            "not carry destructive-restore permission."
        )
        if allow_production:
            message += " --allow-production does not bypass this request gate."
        raise BackupRestoreBlocked(message)

    if restore_source.backup_format != "pg_dump_custom":
        raise BackupRestoreBlocked(
            "Executable restore is only supported for PostgreSQL custom-format "
            "artifacts. Use --dry-run for JSON fallback backups."
        )

    _run_restore_command(
        restore_source,
        resolved_engine=resolved_engine,
        connection_settings=connection_settings,
        shell_runner=shell_runner,
        pg_contract_checker=pg_contract_checker,
        before_restore=before_restore,
    )

    return RestoreResult(
        executed=True,
        dry_run=False,
        message=f"Restore executed for {restore_source.confirmation_value}.",
    )
