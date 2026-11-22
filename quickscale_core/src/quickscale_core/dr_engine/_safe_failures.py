"""Safe failure classification shared by DR operator and stored surfaces."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from quickscale_core.dr_engine._errors import (
    BackupConfigurationError,
    BackupError,
)


class BackupStageError(BackupError):
    """A backup stage failed with a QuickScale-authored safe summary.

    The message states the stage, exit status and target only.  It never
    contains raw child output or an untrusted exception suffix, so operator
    surfaces and the stored attempt may render it as it stands.
    """


class BackupLookupError(BackupError):
    """A requested backup record does not exist; the message is safe."""


#: Marks a classified bridge failure on the CLI transport.
SAFE_DR_ERROR_MARKER = "QS_SAFE_DR_ERROR/v1: "

#: Rendered for any untrusted restore exception.
RAW_DIAGNOSTIC_WITHHELD_MESSAGE = (
    "Restore failed; raw diagnostics are withheld. Run the documented "
    "read-only checks for the diagnosis."
)

#: Rendered for any untrusted non-restore backup exception.
RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE = (
    "Backup operation failed; raw diagnostics are withheld. Run the documented "
    "read-only checks for the diagnosis."
)

_SAFE_BACKUP_ERROR_TYPES = (
    BackupStageError,
    BackupConfigurationError,
    BackupLookupError,
)


def safe_restore_failure_message(error: BaseException) -> str:
    """Return the operator-safe message for a restore failure.

    Only QuickScale-authored stage, preflight, lookup, tooling and lease
    messages are returned; any other exception reveals no text, because its
    message may carry a restored row value, a SQL statement or a credential.
    Email addresses in a trusted message are replaced before it is returned.
    """
    from quickscale_core.dr_engine import primitives as _primitives
    from quickscale_core.dr_engine._lock import BackupLockError
    from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
    from quickscale_core.runtime.redaction import redact_addresses

    if isinstance(
        error,
        (*_SAFE_BACKUP_ERROR_TYPES, BackupRestoreBlocked, BackupLockError),
    ):
        return redact_addresses(
            _primitives._redact_database_connection_urls(str(error))
        )
    return RAW_DIAGNOSTIC_WITHHELD_MESSAGE


def safe_backup_failure_message(error: BaseException) -> str:
    """Return the operator-safe message for a non-restore backup operation."""
    from quickscale_core.dr_engine import primitives as _primitives
    from quickscale_core.dr_engine._lock import BackupLockError
    from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
    from quickscale_core.runtime.redaction import redact_addresses

    if isinstance(
        error,
        (*_SAFE_BACKUP_ERROR_TYPES, BackupRestoreBlocked, BackupLockError),
    ):
        return redact_addresses(
            _primitives._redact_database_connection_urls(str(error))
        )
    return RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE


def safe_restore_target_identity(
    connection_settings: Mapping[str, Any] | None,
) -> str:
    """Describe a restore target without exposing its credentials."""
    settings = connection_settings or {}
    engine = str(settings.get("ENGINE") or "unknown engine").strip()
    host = str(settings.get("HOST") or "").strip() or "local"
    port = str(settings.get("PORT") or "").strip()
    name = str(settings.get("NAME") or "").strip() or "default database"
    location = f"{host}:{port}" if port else host
    return f"{engine} {location}/{name}"
