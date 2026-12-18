"""Base DR error classes shared by the engine and its safe-failure helpers."""

from __future__ import annotations


class BackupError(Exception):
    """Base error for backup operations."""


class BackupConfigurationError(BackupError):
    """Raised when backup policy settings are invalid for the requested operation."""


class BackupSidecarNotFoundError(BackupError):
    """Raised when a snapshot sidecar is absent, distinct from unreadable evidence."""
