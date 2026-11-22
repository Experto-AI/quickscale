"""Restore failure output and the stored error keep subject values out."""

from __future__ import annotations

import traceback
from io import StringIO
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from quickscale_core.runtime import BackupError
from quickscale_modules_backups.models import BackupArtifact

_SUBJECT_ERROR = (
    "Command failed: pg_restore --single-transaction :: "
    "DETAIL: Key (username)=(rowan) already exists. "
    "Contact rowan@example.com. "
    'COPY quickscale_auth_user, line 1, column last_name: "Recoverable"'
)

_LONG_FAILED_MIGRATION = (
    "Post-restore forward migration failed for target db (exit 1). Output:\n"
    "Traceback (most recent call last):\n"
    + "".join(
        f'  File "task_{index}.py", line {index}, in step\n' for index in range(300)
    )
    + 'django.db.utils.IntegrityError: duplicate key value violates unique constraint "auth_user_username_key"\n'
    "DETAIL: Key (username)=(rowan) already exists.\n"
    'Command was: ALTER TABLE auth_user ADD CONSTRAINT "auth_user_username_key" UNIQUE (username);\n'
)


@pytest.mark.django_db
def test_restore_failure_redacts_subject_values_from_output_and_storage(
    postgresql_backup_artifact: BackupArtifact,
) -> None:
    """The command error and the persisted restore_error keep no subject value."""
    postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
    postgresql_backup_artifact.restore_error = ""
    postgresql_backup_artifact.save(
        update_fields=["status", "restore_error", "updated_at"]
    )
    failing = MagicMock(side_effect=BackupError(_SUBJECT_ERROR))

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"restore_backup": failing},
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                "--dry-run",
                stdout=StringIO(),
                stderr=StringIO(),
            )

    message = str(caught.value)
    assert "Command failed" in message
    assert "rowan" not in message
    assert "Recoverable" not in message
    rendered = "".join(traceback.format_exception(caught.value))
    assert "Command failed" in rendered
    assert "rowan" not in rendered
    assert "Recoverable" not in rendered

    postgresql_backup_artifact.refresh_from_db()
    assert postgresql_backup_artifact.status == BackupArtifact.Status.FAILED
    assert postgresql_backup_artifact.restore_error is not None
    assert "Command failed" in postgresql_backup_artifact.restore_error
    assert "rowan" not in postgresql_backup_artifact.restore_error
    assert "Recoverable" not in postgresql_backup_artifact.restore_error


@pytest.mark.django_db
def test_dr_bridge_failure_redacts_subject_values() -> None:
    """The saved-report bridge sanitizes its error and suppresses the cause."""
    failing = MagicMock(side_effect=BackupError(_SUBJECT_ERROR))

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"build_database_plan": failing},
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_dr_adapter_call",
                "build_database_plan",
                args_json="{}",
                stdout=StringIO(),
                stderr=StringIO(),
            )

    message = str(caught.value)
    assert "Command failed" in message
    assert "rowan" not in message
    assert "Recoverable" not in message
    rendered = "".join(traceback.format_exception(caught.value))
    assert "rowan" not in rendered
    assert "Recoverable" not in rendered


@pytest.mark.django_db
def test_dr_bridge_failure_redacts_a_long_traceback() -> None:
    """The bridge keeps the stage and constraint, not the frames or values."""
    failing = MagicMock(side_effect=BackupError(_LONG_FAILED_MIGRATION))

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"build_database_plan": failing},
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_dr_adapter_call",
                "build_database_plan",
                args_json="{}",
                stdout=StringIO(),
                stderr=StringIO(),
            )

    message = str(caught.value)
    assert "Post-restore forward migration failed" in message
    assert "Traceback" not in message
    assert "rowan" not in message


@pytest.mark.django_db
def test_dr_bridge_preserves_a_preflight_refusal() -> None:
    """A non-database preflight reason survives the bridge."""
    failing = MagicMock(
        side_effect=BackupError(
            "Snapshot 'snapshot-1' is missing its authoritative restore file metadata."
        )
    )

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"build_database_plan": failing},
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_dr_adapter_call",
                "build_database_plan",
                args_json="{}",
                stdout=StringIO(),
                stderr=StringIO(),
            )

    message = str(caught.value)
    assert "Snapshot" in message
    assert "missing its authoritative restore file metadata" in message
