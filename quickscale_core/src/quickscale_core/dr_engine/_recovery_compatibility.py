"""Restore data contracts and pure compatibility helpers.

Implementation detail of :mod:`quickscale_core.dr_engine.recovery`; that module
re-exports these names so existing import paths keep working.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Mapping, Protocol

from quickscale_core.dr_engine._primitives import _SUPPORTED_BACKUP_MANIFEST_VERSIONS


class ArtifactLike(Protocol):
    """Minimal protocol for the subset of BackupArtifact needed by recovery.

    Any Django-free or Django-backed artifact that provides these fields
    satisfies this protocol.
    """

    backup_format: str
    database_engine: str
    checksum_sha256: str
    size_bytes: int | None
    filename: str
    local_path: str | None
    remote_key: str
    database_server_major: int | None
    dump_client_major: int | None
    metadata_json: dict[str, Any]

    def is_export_only(self) -> bool: ...


class RemoteMaterializer(Protocol):
    """Protocol used for temporary private remote restore materialization."""

    def __call__(
        self,
        remote_key: str,
        policy: Any,
        destination: Path,
    ) -> None: ...


# ---------------------------------------------------------------------------
# Data contracts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RestoreWarning:
    """Structured non-fatal warning emitted after restore execution."""

    code: str
    message: str
    details: dict[str, str] | None = None


class RestoreSourceResolutionMode(StrEnum):
    """How restore source resolution may use private remote artifacts."""

    REMOTE_FALLBACK = "remote_fallback"
    LOCAL_ONLY = "local_only"


@dataclass(frozen=True)
class RestoreResult:
    """Return value for guarded restore execution."""

    executed: bool
    dry_run: bool
    message: str
    warnings: tuple[RestoreWarning, ...] = ()


@dataclass(frozen=True)
class ResolvedRestoreSource:
    """Resolved local restore input used by the guarded restore pipeline."""

    confirmation_value: str
    local_path: Path
    backup_format: str
    artifact: ArtifactLike | None = None

    def is_export_only(self) -> bool:
        """Return whether this resolved source is blocked as export-only."""
        if self.artifact is None:
            return self.backup_format == "json"
        return self.artifact.is_export_only()


def _collect_metadata_migration_hashes(
    metadata: Any,
    key: str,
    *,
    allow_empty: bool = False,
) -> dict[str, dict[str, str]] | None:
    """Return one recorded migration content identity from capture metadata.

    Absent or malformed metadata returns ``None`` so the restore guard fails
    closed.  An empty mapping is refused unless *allow_empty* is set, which a
    project identity uses to record a capture with no project-owned apps.
    """
    recorded_hashes = metadata.get(key) if isinstance(metadata, dict) else None
    if not isinstance(recorded_hashes, dict):
        return None
    if not recorded_hashes and not allow_empty:
        return None
    if any(not isinstance(files, dict) for files in recorded_hashes.values()):
        return None
    return {
        str(name): {str(filename): str(digest) for filename, digest in files.items()}
        for name, files in recorded_hashes.items()
    }


def _collect_artifact_migration_hashes(
    artifact: ArtifactLike,
) -> dict[str, dict[str, str]] | None:
    """Return the artifact's recorded module migration content identity, if any.

    Absent, empty, or malformed capture metadata returns ``None`` so the
    restore guard fails closed on a version label alone.
    """
    return _collect_metadata_migration_hashes(
        getattr(artifact, "metadata_json", None),
        "migration_hashes",
    )


def _collect_artifact_project_migration_hashes(
    artifact: ArtifactLike,
) -> dict[str, dict[str, str]] | None:
    """Return the artifact's recorded project-app migration identity, if any."""
    return _collect_metadata_migration_hashes(
        getattr(artifact, "metadata_json", None),
        "project_migration_hashes",
        allow_empty=True,
    )


def _collect_artifact_manifest_version(artifact: ArtifactLike) -> int | None:
    """Return the artifact's recorded format version, if it is well formed."""
    metadata = getattr(artifact, "metadata_json", None)
    version = metadata.get("manifest_version") if isinstance(metadata, dict) else None
    if isinstance(version, bool) or not isinstance(version, int):
        return None
    return version


def _get_migration_content_issues(
    recorded_migration_hashes: Mapping[str, Mapping[str, str]] | None,
    installed_migration_hashes: Mapping[str, Mapping[str, str]],
    *,
    allow_forward: bool = False,
) -> list[str]:
    """Return refusal issues for a recorded migration content identity.

    Every recorded migration file must still be installed byte-identical;
    installed modules may carry newer migrations for ``migrate`` to apply,
    which only a caller passing *allow_forward* may accept.  An identity
    holding no file hashes at all is always refused.
    """
    if not recorded_migration_hashes or not any(recorded_migration_hashes.values()):
        return ["backup records no migration content identity"]

    differences: list[str] = []
    forward_differences: list[str] = []
    module_names = set(recorded_migration_hashes) | set(installed_migration_hashes)
    for module_name in sorted(module_names):
        recorded_files = recorded_migration_hashes.get(module_name, {})
        installed_files = installed_migration_hashes.get(module_name, {})
        for filename in sorted(set(recorded_files) | set(installed_files)):
            recorded_digest = recorded_files.get(filename)
            installed_digest = installed_files.get(filename)
            if recorded_digest is None:
                forward_differences.append(
                    f"{module_name} installed migration '{filename}' is newer"
                )
            elif installed_digest is None:
                differences.append(
                    f"{module_name} recorded migration '{filename}' is not installed"
                )
            elif installed_digest != recorded_digest:
                differences.append(f"{module_name} migration '{filename}' changed")
    if differences:
        return ["backup migration content cannot advance: " + "; ".join(differences)]
    if forward_differences and not allow_forward:
        return [
            "backup migration content is behind the installed modules and this"
            " restore does not complete the forward migration: "
            + "; ".join(forward_differences)
        ]
    return []


def _get_project_migration_content_issues(
    recorded_migration_hashes: Mapping[str, Mapping[str, str]],
    installed_migration_hashes: Mapping[str, Mapping[str, str]],
    *,
    allow_forward: bool = False,
) -> list[str]:
    """Return refusal issues for a recorded project-app migration identity.

    An empty recorded mapping is a valid capture with no project-owned apps;
    an app added after capture is a forward difference.  Every recorded
    migration file must still be installed byte-identical.
    """
    differences: list[str] = []
    forward_differences: list[str] = []
    app_labels = set(recorded_migration_hashes) | set(installed_migration_hashes)
    for app_label in sorted(app_labels):
        recorded_files = recorded_migration_hashes.get(app_label, {})
        installed_files = installed_migration_hashes.get(app_label, {})
        for filename in sorted(set(recorded_files) | set(installed_files)):
            recorded_digest = recorded_files.get(filename)
            installed_digest = installed_files.get(filename)
            if recorded_digest is None:
                forward_differences.append(
                    f"{app_label} installed migration '{filename}' is newer"
                )
            elif installed_digest is None:
                differences.append(
                    f"{app_label} recorded migration '{filename}' is not installed"
                )
            elif installed_digest != recorded_digest:
                differences.append(f"{app_label} migration '{filename}' changed")
    if differences:
        return [
            "backup project migration content cannot advance: " + "; ".join(differences)
        ]
    if forward_differences and not allow_forward:
        return [
            "backup project migration content is behind the installed project apps"
            " and this restore does not complete the forward migration: "
            + "; ".join(forward_differences)
        ]
    return []


def _get_manifest_identity_issues(
    recorded_manifest_version: int | None,
    recorded_project_migration_hashes: Mapping[str, Mapping[str, str]] | None,
    installed_project_migration_hashes: Mapping[str, Mapping[str, str]],
    *,
    allow_forward: bool = False,
) -> list[str]:
    """Return refusal issues for the artifact manifest identity.

    Unknown or missing format versions fail closed, and so does a manifest
    that records no project identity at all.
    """
    if recorded_manifest_version is None:
        return ["backup manifest records no format version"]
    if recorded_manifest_version not in _SUPPORTED_BACKUP_MANIFEST_VERSIONS:
        return [
            f"backup manifest version '{recorded_manifest_version}' is not supported"
        ]
    if recorded_project_migration_hashes is None:
        return ["backup manifest records no project migration content identity"]
    return _get_project_migration_content_issues(
        recorded_project_migration_hashes,
        installed_project_migration_hashes,
        allow_forward=allow_forward,
    )


def _get_restore_source_migration_issues(
    restore_source: ResolvedRestoreSource,
    installed_migration_hashes: Mapping[str, Mapping[str, str]],
    *,
    recorded_migration_hashes: Mapping[str, Mapping[str, str]] | None = None,
    allow_forward: bool = False,
) -> list[str]:
    """Return migration-content refusal issues for the resolved restore source.

    Artifact-backed sources compare the artifact's recorded capture metadata; a
    source with no artifact row is compared only when the caller carries the
    recorded hashes in — a bare file that records none is refused.
    """
    if restore_source.artifact is not None:
        recorded_migration_hashes = _collect_artifact_migration_hashes(
            restore_source.artifact
        )
    return _get_migration_content_issues(
        recorded_migration_hashes,
        installed_migration_hashes,
        allow_forward=allow_forward,
    )
