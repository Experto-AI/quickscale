"""Public facade for the DR engine's snapshot and archive primitives.

The implementations live in :mod:`quickscale_core.dr_engine._primitives`, the
private sibling that defines them.  This module keeps the supported public
import paths; private helpers are imported from the defining module.
"""

from __future__ import annotations

from quickscale_core.dr_engine._primitives import (
    BackupConfigurationError as BackupConfigurationError,
    BackupError as BackupError,
    BackupLookupError as BackupLookupError,
    BackupPolicySnapshot as BackupPolicySnapshot,
    BackupStageError as BackupStageError,
    PostgresConnectionParameters as PostgresConnectionParameters,
    RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE as RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE,
    RAW_DIAGNOSTIC_WITHHELD_MESSAGE as RAW_DIAGNOSTIC_WITHHELD_MESSAGE,
    SAFE_DR_ERROR_MARKER as SAFE_DR_ERROR_MARKER,
    ShellCommandRunner as ShellCommandRunner,
    safe_backup_failure_message as safe_backup_failure_message,
    safe_restore_failure_message as safe_restore_failure_message,
)
