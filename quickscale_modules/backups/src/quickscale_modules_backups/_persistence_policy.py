"""Django-backed policy persistence provider for the backups module."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from quickscale_core.runtime import PersistedBackupPolicy


class _BackupPolicyPersistenceProvider:
    """Django-backed policy persistence — reads/writes ``BackupPolicy``.

    The policy provider adds has_any_policy and ensure_default_policy for policy
    introspection without direct ORM access from dr_engine.
    """

    def load_default_policy(self) -> Any:
        """Load the default policy snapshot from the database or settings.

        Returns a ``BackupPolicySnapshot`` built from the default policy row.
        Falls back to backups' own declared settings when no row exists.
        """
        from quickscale_core.runtime import _build_policy_snapshot_from_model
        from quickscale_modules_backups.models import BackupPolicy
        from quickscale_modules_backups._settings import (
            build_policy_snapshot_from_settings,
        )

        policy = BackupPolicy.objects.filter(key="default").first()
        if policy is None:
            return build_policy_snapshot_from_settings()
        return _build_policy_snapshot_from_model(policy)

    def settings_policy_snapshot(self) -> Any:
        """Return the policy snapshot built from backups' own settings.

        The DR engine asks for this through the registered persistence seam,
        so it never names a backups setting or writes a backups default.
        """
        from quickscale_modules_backups._settings import (
            build_policy_snapshot_from_settings,
        )

        return build_policy_snapshot_from_settings()

    def save_default_policy(self, policy: Any) -> None:
        """Persist a policy snapshot to the default ``BackupPolicy`` row.

        Uses ``get_or_create`` to handle the first-save case, then updates
        changed fields.  ORM errors propagate to the caller.
        """
        from quickscale_modules_backups.models import BackupPolicy

        defaults = asdict(policy)
        obj, created = BackupPolicy.objects.get_or_create(
            key="default",
            defaults=defaults,
        )
        if not created:
            updated_fields = [
                field_name
                for field_name, value in defaults.items()
                if getattr(obj, field_name) != value
            ]
            if updated_fields:
                for field_name in updated_fields:
                    setattr(obj, field_name, defaults[field_name])
                obj.save(update_fields=[*updated_fields, "updated_at"])

    def has_any_policy(self) -> bool:
        """Return whether at least one BackupPolicy row exists."""
        from quickscale_modules_backups.models import BackupPolicy

        return BackupPolicy.objects.exists()

    def ensure_default_policy(self) -> PersistedBackupPolicy:
        """Ensure a default policy row exists, creating one from settings.

        Returns the persisted ``BackupPolicy`` row.
        """
        from quickscale_modules_backups.models import BackupPolicy
        from quickscale_modules_backups._settings import (
            build_policy_snapshot_from_settings,
        )

        snapshot = build_policy_snapshot_from_settings()
        defaults = asdict(snapshot)
        policy, _ = BackupPolicy.objects.get_or_create(key="default", defaults=defaults)
        updated_fields = [
            field_name
            for field_name, value in defaults.items()
            if getattr(policy, field_name) != value
        ]
        if updated_fields:
            for field_name in updated_fields:
                setattr(policy, field_name, defaults[field_name])
            policy.save(update_fields=[*updated_fields, "updated_at"])
        return policy
