"""Django-free DR persistence contracts and registration boundary.

This module defines the core persistence seams used to decouple DR contracts
from Django-backed implementations.  Callers register concrete persistence
implementations during bootstrap and then call the module-level getters to
resolve artifacts, snapshots, or policy snapshots.

The two-provider registry covers artifact CRUD, snapshot CRUD, and policy
introspection without direct backups-model ORM access.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from datetime import datetime
from inspect import Parameter, signature
from typing import Any, Protocol, cast

from quickscale_core.dr_engine.primitives import (
    BackupConfigurationError,
    BackupPolicySnapshot,
)
from quickscale_core.dr_engine.recovery import (
    ArtifactLike,
    RestoreWarning,
)

__all__ = [
    "BackupArtifactPersistence",
    "BackupPolicyPersistence",
    "PersistedBackupArtifact",
    "PersistedBackupPolicy",
    "PersistedBackupSnapshot",
    "create_artifact",
    "create_snapshot",
    "ensure_default_policy",
    "get_backup_artifact",
    "get_backup_artifact_by_local_path",
    "get_authoritative_snapshot_for_artifact",
    "get_backup_snapshot",
    "get_newest_live_artifact",
    "get_newest_live_snapshot",
    "capture_rollback_pins",
    "has_any_policy",
    "has_pending_tombstone",
    "reapply_rollback_pins",
    "iter_expired_snapshots",
    "iter_expired_unlinked_artifacts",
    "iter_retained_snapshots",
    "load_default_policy",
    "owner_point_is_live",
    "record_artifact_validation",
    "refresh_snapshot",
    "register_backup_persistence",
    "resolve_admin_uploaded_restore_artifact",
    "save_artifact",
    "save_default_policy",
    "save_snapshot",
    "settings_policy_snapshot",
    "update_artifact_after_restore",
]


# ---------------------------------------------------------------------------
# Protocols — persisted shapes
# ---------------------------------------------------------------------------


class PersistedBackupArtifact(ArtifactLike, Protocol):
    """Protocol for a persisted artifact known to the DR persistence layer.

    The protocol adds restore-state metadata and the common fields accessed
    by DR engine orchestration and adapters.
    """

    pk: int
    status: str
    filename: str
    local_path: str | None
    remote_key: str
    checksum_sha256: str
    size_bytes: int
    backup_format: str
    database_engine: str
    database_name: str
    database_server_major: int | None
    dump_client_major: int | None
    metadata_json: dict[str, Any]
    validation_notes: str
    validated_at: datetime | None
    remote_bucket_name: str
    remote_endpoint_url: str
    remote_region_name: str
    storage_target: str
    restore_started_at: datetime | None
    deleted_at: datetime | None
    restored_at: datetime | None
    initiated_by: Any
    trigger: str
    created_at: datetime
    updated_at: datetime

    def effective_restore_scope(self) -> str: ...
    def restore_scope_label(self) -> str: ...
    def is_export_only(self) -> bool: ...


class PersistedBackupSnapshot(Protocol):
    """Protocol for a persisted snapshot known to the DR persistence layer."""

    pk: int
    snapshot_id: str
    status: str
    source_environment: str
    local_root_path: str
    remote_root_key: str
    child_descriptors_json: dict[str, Any] | str
    authoritative_dump: PersistedBackupArtifact | None
    authoritative_dump_id: int | None
    failure_note: str
    created_at: datetime
    updated_at: datetime
    rollback_pin_expires_at: datetime | None
    rollback_pin_reason: str

    def has_active_rollback_pin(self, now: datetime | None = None) -> bool: ...


class PersistedBackupPolicy(Protocol):
    """Protocol for a persisted backup policy database record.

    Structural protocol for the ``ensure_default_policy`` return contract.
    The backups module's
    ``BackupPolicy`` model satisfies this protocol structurally.
    """

    pk: int
    key: str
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
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Provider protocols
# ---------------------------------------------------------------------------


class BackupArtifactPersistence(Protocol):
    """Persistence contract for backup artifact and snapshot CRUD.

    Covers artifact and snapshot ORM lifecycle operations.
    """

    # --- Artifact operations ---

    def get_backup_artifact(self, artifact_id: int) -> PersistedBackupArtifact: ...

    def get_backup_artifact_by_local_path(
        self, local_path: str
    ) -> PersistedBackupArtifact | None:
        """Return the newest artifact recorded at an exact local path.

        A file-backed restore carries no artifact row, so admission uses
        this lookup to learn whether the catalog already owns (and may
        have retired) the exact file it is about to consume.  ``None``
        means no catalog row claims that path.
        """
        ...

    def resolve_admin_uploaded_restore_artifact(
        self,
        checksum_sha256: str,
        size_bytes: int,
    ) -> PersistedBackupArtifact: ...

    def create_artifact(self, **kwargs: Any) -> PersistedBackupArtifact: ...

    def record_artifact_validation(
        self,
        artifact: PersistedBackupArtifact,
        *,
        status: str,
        validated_at: datetime,
        validation_notes: str,
        expected_status: str,
        expected_restore_started_at: datetime | None,
    ) -> None:
        """Record one checked artifact validation outcome.

        Allowed validation metadata is ``validated_at`` and
        ``validation_notes``.  The provider guards one conditional update on
        the pre-check ``expected_status`` and the observed restore claim
        identity ``expected_restore_started_at``, moving ``status`` to
        ``validated`` or ``failed`` only while the row still matches both and
        ``expected_status`` is an eligible pre-validation status (ready,
        validated, failed or restored).  An active ``restoring`` claim's
        ``status``, ``restore_started_at`` and ``restore_error`` are never
        changed, and an intervening claim's terminal outcome is preserved.  A
        status outcome that loses the race refreshes the artifact, records only
        the permitted validation metadata with the claim fields preserved, and
        refuses the stale status write with ``BackupError``.
        """
        ...

    def save_artifact(
        self,
        artifact: PersistedBackupArtifact,
        update_fields: list[str],
    ) -> None: ...

    def update_artifact_after_restore(
        self,
        artifact: PersistedBackupArtifact,
        restored_at: datetime,
        *,
        snapshot: PersistedBackupSnapshot | None = None,
        metadata_updates: dict[str, Any] | None = None,
    ) -> tuple[RestoreWarning, ...]: ...

    def iter_expired_unlinked_artifacts(
        self,
        cutoff: datetime,
    ) -> Iterator[PersistedBackupArtifact]: ...

    def get_newest_live_artifact(
        self,
        artifact_predicate: Callable[[Any], bool] | None = None,
    ) -> PersistedBackupArtifact | None:
        """Return the newest artifact that still counts as a recovery point.

        Candidates failing *artifact_predicate* are skipped, newest first.
        """
        ...

    def owner_point_is_live(
        self,
        *,
        connection_settings: Mapping[str, Any],
        snapshot_id: str | None,
        filename: str | None,
        checksum_sha256: str | None,
    ) -> bool:
        """Return whether the matching point is live in the owning catalog.

        The provider reads the owning catalog named by
        *connection_settings* (never the local ORM connection): a
        snapshot locator matches that snapshot and its authoritative
        dump, an artifact locator matches filename+checksum and its
        linked snapshot.  A retired (deleted) point returns False.
        """
        ...

    # --- Snapshot operations ---

    def get_authoritative_snapshot_for_artifact(
        self,
        artifact: PersistedBackupArtifact,
    ) -> PersistedBackupSnapshot | None: ...

    def has_pending_tombstone(self, *, since: datetime | None) -> bool:
        """Return whether a post-*since* deletion tombstone is still pending.

        Pending means the tombstone committed but storage cleanup has
        not finished: a deleted snapshot whose dump is not yet deleted,
        or an artifact still carrying ``storage_cleanup_pending``.  A
        completed tombstone (cleanup finished) is not pending and does
        not block a restore, because the archive's rewound live row
        would only be re-examined by the next prune pass.
        """
        ...

    def capture_rollback_pins(self) -> dict[str, tuple[datetime, str] | None]:
        """Return every snapshot's pin state by snapshot id.

        A restore replaces the catalog with capture-time rows, so pin
        changes after the recovery point (sets and clears alike) would
        be rewound unless the restore captures the state beforehand
        and reapplies it afterwards.
        """
        ...

    def reapply_rollback_pins(
        self, pins: dict[str, tuple[datetime, str] | None]
    ) -> None:
        """Restore previously captured rollback pins onto present snapshots."""
        ...

    def get_backup_snapshot(self, snapshot_id: str) -> PersistedBackupSnapshot: ...

    def create_snapshot(self, **kwargs: Any) -> PersistedBackupSnapshot: ...

    def save_snapshot(
        self,
        snapshot: PersistedBackupSnapshot,
        update_fields: list[str],
    ) -> None: ...

    def refresh_snapshot(
        self,
        snapshot: PersistedBackupSnapshot,
    ) -> None: ...

    def iter_expired_snapshots(
        self,
        cutoff: datetime,
    ) -> Iterator[PersistedBackupSnapshot]: ...

    def iter_retained_snapshots(self) -> Iterator[PersistedBackupSnapshot]:
        """Yield every snapshot whose report is retained in the catalog.

        A retained snapshot is not deleted and still carries a non-deleted
        authoritative dump.  A pending or failed capture without a dump is not
        a report and is skipped; a ready snapshot without its dump is yielded
        so the report reader can refuse the unreadable report.
        """
        ...

    def get_newest_live_snapshot(
        self,
        snapshot_predicate: Callable[[Any], bool] | None = None,
    ) -> PersistedBackupSnapshot | None:
        """Return the newest complete snapshot that counts as a recovery point.

        Candidates failing *snapshot_predicate* are skipped, newest first.
        """
        ...


class BackupPolicyPersistence(Protocol):
    """Persistence contract for backup-policy configuration snapshots.

    Supports policy introspection without direct ORM access.
    """

    def load_default_policy(self) -> BackupPolicySnapshot: ...

    def settings_policy_snapshot(self) -> BackupPolicySnapshot:
        """Return the active policy snapshot built from the module's own settings.

        The module's managed settings are authoritative over any persisted
        policy row, so the engine asks the provider for this snapshot instead
        of reading the module's settings by name itself.
        """
        ...

    def save_default_policy(self, policy: BackupPolicySnapshot) -> None: ...

    def has_any_policy(self) -> bool: ...

    def ensure_default_policy(self) -> PersistedBackupPolicy: ...


_artifact_persistence: BackupArtifactPersistence | None = None
_policy_persistence: BackupPolicyPersistence | None = None


def _get_artifact_persistence() -> BackupArtifactPersistence:
    if _artifact_persistence is None:
        raise BackupConfigurationError(
            "Backup artifact persistence is not configured. "
            "Call register_backup_persistence() during bootstrap."
        )
    return _artifact_persistence


def _get_policy_persistence() -> BackupPolicyPersistence:
    if _policy_persistence is None:
        raise BackupConfigurationError(
            "Backup policy persistence is not configured. "
            "Call register_backup_persistence() during bootstrap."
        )
    return _policy_persistence


def register_backup_persistence(
    artifacts: BackupArtifactPersistence,
    policies: BackupPolicyPersistence,
) -> None:
    """Register persistence implementations for backup artifacts and policy.

    Registration is atomic: both implementations are stored together.

    * Re-registering with the same provider *instances* is idempotent.
    * Re-registering with different provider instances fails hard.
    """

    global _artifact_persistence, _policy_persistence

    if _artifact_persistence is None and _policy_persistence is None:
        _artifact_persistence = artifacts
        _policy_persistence = policies
        return

    if _artifact_persistence is artifacts and _policy_persistence is policies:
        return

    raise BackupConfigurationError(
        "Backup persistence is already configured with a different provider "
        "instance and cannot be reconfigured at runtime."
    )


# ---------------------------------------------------------------------------
# Artifact module-level wrappers
# ---------------------------------------------------------------------------


def resolve_admin_uploaded_restore_artifact(
    checksum_sha256: str,
    size_bytes: int,
) -> PersistedBackupArtifact:
    """Resolve one upload fingerprint to a trusted persisted backup artifact."""

    persistence = _get_artifact_persistence()
    return persistence.resolve_admin_uploaded_restore_artifact(
        checksum_sha256=checksum_sha256,
        size_bytes=size_bytes,
    )


def get_backup_artifact(artifact_id: int) -> PersistedBackupArtifact:
    """Return one persisted backup artifact by primary key.

    Raises
    ------
    BackupError
        When no artifact exists for the given id.
    """
    return _get_artifact_persistence().get_backup_artifact(artifact_id)


def get_backup_artifact_by_local_path(
    local_path: str,
) -> PersistedBackupArtifact | None:
    """Return the newest artifact recorded at an exact local path, or ``None``.

    An unconfigured provider, or one predating this lookup, claims no
    catalog row for the path, so a genuinely detached file keeps its
    existing admission path.  A configured provider's lookup errors
    propagate fail-closed to the caller.
    """
    try:
        persistence = _get_artifact_persistence()
    except BackupConfigurationError:
        return None
    lookup = getattr(persistence, "get_backup_artifact_by_local_path", None)
    if lookup is None:
        return None
    artifact: PersistedBackupArtifact | None = lookup(local_path)
    return artifact


def create_artifact(**kwargs: Any) -> PersistedBackupArtifact:
    """Create and return a new persisted backup artifact.

    All keyword arguments are passed through to the underlying provider.
    """
    return _get_artifact_persistence().create_artifact(**kwargs)


def record_artifact_validation(
    artifact: PersistedBackupArtifact,
    *,
    status: str,
    validated_at: datetime,
    validation_notes: str,
    expected_status: str,
    expected_restore_started_at: datetime | None,
) -> None:
    """Record one checked validation outcome through configured persistence.

    The only validation metadata this write records is ``validated_at`` and
    ``validation_notes``.  The provider conditionally transitions ``status`` to
    ``validated`` or ``failed`` only while the row still matches the pre-check
    ``expected_status`` and the observed restore claim identity
    ``expected_restore_started_at``, preserving an active ``restoring`` claim
    and any intervening claim's terminal outcome; a stale status outcome that
    loses the race raises ``BackupError`` after refreshing the artifact and
    recording only the permitted validation metadata.
    """
    _get_artifact_persistence().record_artifact_validation(
        artifact,
        status=status,
        validated_at=validated_at,
        validation_notes=validation_notes,
        expected_status=expected_status,
        expected_restore_started_at=expected_restore_started_at,
    )


def save_artifact(
    artifact: PersistedBackupArtifact,
    update_fields: list[str],
) -> None:
    """Save changes to an existing persisted backup artifact."""
    _get_artifact_persistence().save_artifact(artifact, update_fields)


def update_artifact_after_restore(
    artifact: PersistedBackupArtifact,
    restored_at: datetime,
    *,
    snapshot: PersistedBackupSnapshot | None = None,
    metadata_updates: dict[str, Any] | None = None,
) -> tuple[RestoreWarning, ...]:
    """Persist restore metadata after a successful restore execution.

    *metadata_updates* are merged into the restored artifact's capture
    metadata, so a request-specific restore decision (such as a source-lost
    acknowledgement) is recorded on the artifact rather than only printed.
    """
    return _get_artifact_persistence().update_artifact_after_restore(
        artifact,
        restored_at=restored_at,
        snapshot=snapshot,
        metadata_updates=metadata_updates,
    )


def iter_expired_unlinked_artifacts(
    cutoff: datetime,
) -> Iterator[PersistedBackupArtifact]:
    """Yield expired artifacts that have no linked authoritative snapshot."""
    return _get_artifact_persistence().iter_expired_unlinked_artifacts(cutoff)


def _provider_accepts_predicate(method: Callable[..., Any]) -> bool:
    """Return whether one provider method can apply a candidate predicate."""
    try:
        parameters = signature(method).parameters.values()
    except TypeError, ValueError:
        return False
    return any(
        parameter.kind
        in (
            Parameter.POSITIONAL_ONLY,
            Parameter.POSITIONAL_OR_KEYWORD,
            Parameter.VAR_POSITIONAL,
        )
        for parameter in parameters
    )


def _call_newest_with_predicate(
    method: Callable[..., Any],
    predicate: Callable[[Any], bool] | None,
) -> Any:
    """Call one newest-live provider method without breaking older providers.

    An embedded provider predating predicate filtering accepts no
    argument; calling it with one would crash maintenance (or, called
    without one, silently ignore the boundary the predicate enforces).
    Refuse that mixed-version pairing with upgrade guidance instead.
    """
    if predicate is None:
        return method()
    if not _provider_accepts_predicate(method):
        raise BackupConfigurationError(
            "Backup maintenance refused because the embedded backups "
            "persistence provider predates predicate-filtered newest-live "
            "selection; update the backups module to the matching version "
            "before running maintenance."
        )
    return method(predicate)


def get_newest_live_artifact(
    artifact_predicate: Callable[[Any], bool] | None = None,
) -> PersistedBackupArtifact | None:
    """Return the newest artifact that still counts as a recovery point."""
    provider = _get_artifact_persistence()
    return cast(
        "PersistedBackupArtifact | None",
        _call_newest_with_predicate(
            provider.get_newest_live_artifact, artifact_predicate
        ),
    )


def owner_point_is_live(
    *,
    connection_settings: Mapping[str, Any],
    snapshot_id: str | None,
    filename: str | None,
    checksum_sha256: str | None,
) -> bool:
    """Return whether the matching point is live in the owning catalog."""
    return _get_artifact_persistence().owner_point_is_live(
        connection_settings=connection_settings,
        snapshot_id=snapshot_id,
        filename=filename,
        checksum_sha256=checksum_sha256,
    )


# ---------------------------------------------------------------------------
# Snapshot module-level wrappers
# ---------------------------------------------------------------------------


def get_authoritative_snapshot_for_artifact(
    artifact: PersistedBackupArtifact,
) -> PersistedBackupSnapshot | None:
    """Return the linked snapshot for a dump artifact if one exists."""
    return _get_artifact_persistence().get_authoritative_snapshot_for_artifact(artifact)


def has_pending_tombstone(*, since: datetime | None) -> bool:
    """Return whether a post-*since* deletion tombstone is still pending.

    An unconfigured provider, or one predating this lookup, records no
    pending tombstone, preserving the pre-guard behavior for stubbed
    providers; the shipped provider implements the full check.
    """
    try:
        persistence = _get_artifact_persistence()
    except BackupConfigurationError:
        return False
    lookup = getattr(persistence, "has_pending_tombstone", None)
    if lookup is None:
        return False
    result: bool = lookup(since=since)
    return result


def capture_rollback_pins() -> dict[str, tuple[datetime, str] | None]:
    """Return every snapshot's pin state by snapshot id, or an empty mapping."""
    try:
        persistence = _get_artifact_persistence()
    except BackupConfigurationError:
        return {}
    lookup = getattr(persistence, "capture_rollback_pins", None)
    if lookup is None:
        return {}
    result: dict[str, tuple[datetime, str] | None] = lookup()
    return result


def reapply_rollback_pins(pins: dict[str, tuple[datetime, str] | None]) -> None:
    """Reapply previously captured rollback pins through the provider."""
    try:
        persistence = _get_artifact_persistence()
    except BackupConfigurationError:
        return
    lookup = getattr(persistence, "reapply_rollback_pins", None)
    if lookup is not None:
        lookup(pins)


def get_backup_snapshot(snapshot_id: str) -> PersistedBackupSnapshot:
    """Return one stored snapshot addressed by the public snapshot locator.

    Raises
    ------
    BackupError
        When no snapshot exists for the given id.
    """
    return _get_artifact_persistence().get_backup_snapshot(snapshot_id)


def create_snapshot(**kwargs: Any) -> PersistedBackupSnapshot:
    """Create and return a new persisted backup snapshot.

    All keyword arguments are passed through to the underlying provider.
    """
    return _get_artifact_persistence().create_snapshot(**kwargs)


def save_snapshot(
    snapshot: PersistedBackupSnapshot,
    update_fields: list[str],
) -> None:
    """Save changes to an existing persisted backup snapshot."""
    _get_artifact_persistence().save_snapshot(snapshot, update_fields)


def refresh_snapshot(snapshot: PersistedBackupSnapshot) -> None:
    """Refresh a snapshot instance from the database."""
    _get_artifact_persistence().refresh_snapshot(snapshot)


def iter_expired_snapshots(
    cutoff: datetime,
) -> Iterator[PersistedBackupSnapshot]:
    """Yield expired snapshots that have not yet been deleted."""
    return _get_artifact_persistence().iter_expired_snapshots(cutoff)


def iter_retained_snapshots() -> Iterator[PersistedBackupSnapshot]:
    """Yield every snapshot whose report is retained in the catalog.

    The restore decision reads the capture metadata of every retained report
    of the same source, so this listing is the catalog input to that union.
    Deleted snapshots and deleted authoritative dumps are excluded; a pending
    or failed capture without a dump is not a report and is skipped; a ready
    snapshot whose dump is missing is yielded so the reader can refuse it.
    """
    return _get_artifact_persistence().iter_retained_snapshots()


def get_newest_live_snapshot(
    snapshot_predicate: Callable[[Any], bool] | None = None,
) -> PersistedBackupSnapshot | None:
    """Return the newest complete snapshot that counts as a recovery point."""
    provider = _get_artifact_persistence()
    return cast(
        "PersistedBackupSnapshot | None",
        _call_newest_with_predicate(
            provider.get_newest_live_snapshot, snapshot_predicate
        ),
    )


# ---------------------------------------------------------------------------
# Policy module-level wrappers
# ---------------------------------------------------------------------------


def load_default_policy() -> BackupPolicySnapshot:
    """Load the default policy snapshot from configured persistence."""

    persistence = _get_policy_persistence()
    return persistence.load_default_policy()


def settings_policy_snapshot() -> BackupPolicySnapshot:
    """Load the active policy snapshot from the module's own settings.

    The provider owns reading the module's settings, so core names none of
    them; the managed settings are authoritative over any persisted row.
    """

    persistence = _get_policy_persistence()
    return persistence.settings_policy_snapshot()


def save_default_policy(policy: BackupPolicySnapshot) -> None:
    """Persist the default policy snapshot through configured persistence."""

    persistence = _get_policy_persistence()
    persistence.save_default_policy(policy)


def has_any_policy() -> bool:
    """Return whether at least one policy record exists in persistence."""
    return _get_policy_persistence().has_any_policy()


def ensure_default_policy() -> PersistedBackupPolicy:
    """Ensure a default policy row exists, creating one from settings if needed.

    Returns the persisted policy record through the injected provider contract.
    """
    return _get_policy_persistence().ensure_default_policy()


def _reset_backup_persistence_for_tests() -> None:
    """Reset registered providers for test isolation.

    This is intentionally private and should not be exported via runtime
    ``quickscale_core.runtime``.
    """

    global _artifact_persistence, _policy_persistence
    _artifact_persistence = None
    _policy_persistence = None
