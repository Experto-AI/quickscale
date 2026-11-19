"""Tests for the quickscale_backups_restore management command."""

from __future__ import annotations

from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from quickscale_core.runtime import BackupError
from quickscale_modules_backups.management.commands.quickscale_backups_restore import (
    Command as RestoreCommand,
)
from quickscale_modules_backups.models import BackupArtifact


@pytest.mark.django_db
class TestBackupsRestoreCommand:
    """Command-surface tests for restore source selection."""

    def test_command_requires_one_restore_source(self) -> None:
        with pytest.raises(
            CommandError,
            match="Provide either an artifact_id or --snapshot-id",
        ):
            call_command(
                "quickscale_backups_restore",
                "--confirm",
                "sample-backup.dump",
                stdout=StringIO(),
                stderr=StringIO(),
            )

    def test_help_and_usage_errors_agree_that_file_restores_are_refused(self) -> None:
        """The help no longer offers --file as an accepted restore source."""
        help_text = " ".join(
            RestoreCommand()
            .create_parser("manage.py", "quickscale_backups_restore")
            .format_help()
            .split()
        )
        assert (
            "A file restore records no migration content identity and is always refused"
            in help_text
        )
        assert "--file PATH" not in help_text
        assert "--source-lost SOURCE_DATABASE" in help_text
        assert "newest readable retained capture" in help_text
        assert "strictly newer than the restored capture" in help_text
        assert RestoreCommand.help == (
            "Validate or execute a guarded restore for a backup artifact or snapshot"
        )

    def test_command_rejects_multiple_restore_sources(
        self,
        postgresql_backup_artifact: BackupArtifact,
        postgresql_artifact_file: Path,
    ) -> None:
        with pytest.raises(
            CommandError,
            match="Choose exactly one restore source",
        ):
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--file",
                str(postgresql_artifact_file),
                "--confirm",
                postgresql_backup_artifact.filename,
                stdout=StringIO(),
                stderr=StringIO(),
            )

    def test_command_routes_file_mode_through_shared_restore_service(
        self,
        postgresql_artifact_file: Path,
    ) -> None:
        stdout = StringIO()
        mock_restore = MagicMock(
            return_value={
                "message": "Restore validation completed successfully (dry run).",
                "warnings": [],
            }
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            call_command(
                "quickscale_backups_restore",
                "--file",
                str(postgresql_artifact_file),
                "--confirm",
                postgresql_artifact_file.name,
                "--dry-run",
                stdout=stdout,
                stderr=StringIO(),
            )

        mock_restore.assert_called_once_with(
            artifact_id=None,
            snapshot_id=None,
            file_path=str(postgresql_artifact_file),
            confirmation=postgresql_artifact_file.name,
            dry_run=True,
            allow_production=False,
            allow_restore=False,
            resolution_mode=None,
            source_lost_confirmation=None,
        )
        assert "Restore validation completed successfully" in stdout.getvalue()

    def test_command_routes_snapshot_id_through_shared_restore_service(self) -> None:
        stdout = StringIO()
        mock_restore = MagicMock(
            return_value={
                "message": "Restore validation completed successfully (dry run).",
                "warnings": [],
            }
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            call_command(
                "quickscale_backups_restore",
                "--snapshot-id",
                "snap-restore-123",
                "--confirm",
                "sample-backup.dump",
                "--dry-run",
                stdout=stdout,
                stderr=StringIO(),
            )

        mock_restore.assert_called_once_with(
            artifact_id=None,
            snapshot_id="snap-restore-123",
            file_path=None,
            confirmation="sample-backup.dump",
            dry_run=True,
            allow_production=False,
            allow_restore=False,
            resolution_mode=None,
            source_lost_confirmation=None,
        )
        assert "Restore validation completed successfully" in stdout.getvalue()

    def test_command_renders_structured_restore_warnings_without_erroring(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        stdout = StringIO()
        stderr = StringIO()
        mock_restore = MagicMock(
            return_value={
                "message": (
                    f"Restore executed for {postgresql_backup_artifact.filename}."
                ),
                "warnings": [
                    {
                        "code": "admin_restore_upload_cleanup_failed",
                        "message": (
                            "Restore completed, but the staged admin upload directory "
                            "could not be cleaned up automatically."
                        ),
                    },
                ],
            }
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                stdout=stdout,
                stderr=stderr,
            )

        mock_restore.assert_called_once_with(
            artifact_id=postgresql_backup_artifact.pk,
            snapshot_id=None,
            file_path=None,
            confirmation=postgresql_backup_artifact.filename,
            dry_run=False,
            allow_production=False,
            allow_restore=True,
            resolution_mode=None,
            source_lost_confirmation=None,
        )
        assert stdout.getvalue() == (
            f"Restore executed for {postgresql_backup_artifact.filename}.\n"
            "Warning [admin_restore_upload_cleanup_failed]: Restore completed, but the staged admin upload directory could not be cleaned up automatically.\n"
        )
        assert stderr.getvalue() == ""

    def test_command_passes_the_source_lost_acknowledgement(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        stdout = StringIO()
        mock_restore = MagicMock(
            return_value={
                "message": "Restore validation completed successfully (dry run).",
                "warnings": [],
            }
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                "--source-lost",
                "production_db",
                "--dry-run",
                stdout=stdout,
                stderr=StringIO(),
            )

        assert (
            mock_restore.call_args.kwargs["source_lost_confirmation"] == "production_db"
        )

    # ------------------------------------------------------------------
    # --local-only passes resolution_mode to the adapter
    # ------------------------------------------------------------------

    def test_command_passes_local_only_resolution_mode(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """``--local-only`` maps to ``resolution_mode="local_only"``."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        stdout = StringIO()
        mock_restore = MagicMock(
            return_value={
                "message": "Restore executed.",
                "warnings": [],
            }
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                "--local-only",
                stdout=stdout,
                stderr=StringIO(),
            )

        mock_restore.assert_called_once()
        _call_kwargs = mock_restore.call_args[1]
        assert _call_kwargs.get("resolution_mode") == "local_only"

    def test_command_omits_local_only_by_default(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Without ``--local-only``, resolution_mode is ``None`` (REMOTE_FALLBACK)."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        stdout = StringIO()
        mock_restore = MagicMock(
            return_value={
                "message": "Restore executed.",
                "warnings": [],
            }
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                stdout=stdout,
                stderr=StringIO(),
            )

        mock_restore.assert_called_once()
        _call_kwargs = mock_restore.call_args[1]
        assert _call_kwargs.get("resolution_mode") is None

    # ------------------------------------------------------------------
    # Operator restore gate
    # ------------------------------------------------------------------

    @override_settings(DEBUG=False)
    def test_command_refuses_without_the_environment_gate(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.delenv("QS_BACKUPS_ALLOW_RESTORE", raising=False)

        with pytest.raises(
            CommandError,
            match="QS_BACKUPS_ALLOW_RESTORE=true",
        ):
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                stdout=StringIO(),
                stderr=StringIO(),
            )

    @override_settings(DEBUG=False)
    def test_command_passes_the_environment_gate_to_the_adapter(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        mock_restore = MagicMock(
            return_value={"message": "Restore executed.", "warnings": []}
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                stdout=StringIO(),
                stderr=StringIO(),
            )

        assert mock_restore.call_args.kwargs["allow_restore"] is True

    @override_settings(DEBUG=True)
    def test_command_allows_execution_under_local_debug(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """``DEBUG`` bypasses the environment gate without setting it."""
        monkeypatch.delenv("QS_BACKUPS_ALLOW_RESTORE", raising=False)
        mock_restore = MagicMock(
            return_value={"message": "Restore executed.", "warnings": []}
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                stdout=StringIO(),
                stderr=StringIO(),
            )

        assert mock_restore.call_args.kwargs["allow_restore"] is False

    # ------------------------------------------------------------------
    # Failure recording for Status.RESTORING artifacts
    # ------------------------------------------------------------------

    def test_command_records_failed_on_backup_error_for_restoring_artifact(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """BackupError on a Status.RESTORING artifact records Status.FAILED."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_error = ""
        postgresql_backup_artifact.save(
            update_fields=["status", "restore_error", "updated_at"]
        )

        mock_restore = MagicMock(
            side_effect=BackupError("pg_restore crashed: disk full"),
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            with pytest.raises(CommandError, match="pg_restore crashed: disk full"):
                call_command(
                    "quickscale_backups_restore",
                    str(postgresql_backup_artifact.pk),
                    "--confirm",
                    postgresql_backup_artifact.filename,
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.FAILED
        assert "disk full" in postgresql_backup_artifact.restore_error

    def test_command_records_failed_on_generic_exception_for_restoring_artifact(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Any Exception on a Status.RESTORING artifact records Status.FAILED."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_error = ""
        postgresql_backup_artifact.save(
            update_fields=["status", "restore_error", "updated_at"]
        )

        mock_restore = MagicMock(
            side_effect=ValueError("unexpected null in restore plan"),
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            with pytest.raises(CommandError, match="unexpected null"):
                call_command(
                    "quickscale_backups_restore",
                    str(postgresql_backup_artifact.pk),
                    "--confirm",
                    postgresql_backup_artifact.filename,
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.FAILED
        assert "unexpected null" in postgresql_backup_artifact.restore_error

    def test_command_keeps_restore_warnings_alongside_the_lifecycle_warning(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A completed result keeps its warnings when only the lock release fails."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORED
        postgresql_backup_artifact.restore_error = ""
        postgresql_backup_artifact.save(
            update_fields=["status", "restore_error", "updated_at"]
        )
        stdout = StringIO()
        mock_restore = MagicMock(
            return_value={
                "message": (
                    f"Restore executed for {postgresql_backup_artifact.filename}."
                ),
                "warnings": [
                    {
                        "code": "source_lost_purges_not_reapplied",
                        "message": (
                            "The source database was acknowledged lost; verify "
                            "its later purges before serving."
                        ),
                    },
                    {
                        "code": "lifecycle_lock_release_failed",
                        "message": (
                            "The restore completed and the database was replaced, "
                            "but its lifecycle lock could not be released: session "
                            "lost. Do not re-run the restore."
                        ),
                    },
                ],
            }
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                stdout=stdout,
                stderr=StringIO(),
            )

        output = stdout.getvalue()
        assert f"Restore executed for {postgresql_backup_artifact.filename}." in output
        assert "Warning [source_lost_purges_not_reapplied]:" in output
        assert "Warning [lifecycle_lock_release_failed]:" in output
        assert "Do not re-run the restore." in output
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORED
        assert postgresql_backup_artifact.restore_error == ""

    def test_command_does_not_record_failed_for_non_restoring_artifact(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Artifacts not in Status.RESTORING are left untouched on failure."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        postgresql_backup_artifact.status = BackupArtifact.Status.READY
        postgresql_backup_artifact.restore_error = ""
        postgresql_backup_artifact.save(
            update_fields=["status", "restore_error", "updated_at"]
        )

        mock_restore = MagicMock(
            side_effect=BackupError("pg_restore crashed: disk full"),
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            with pytest.raises(CommandError, match="pg_restore crashed: disk full"):
                call_command(
                    "quickscale_backups_restore",
                    str(postgresql_backup_artifact.pk),
                    "--confirm",
                    postgresql_backup_artifact.filename,
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

        postgresql_backup_artifact.refresh_from_db()
        # Status must NOT have changed from READY to FAILED
        assert postgresql_backup_artifact.status == BackupArtifact.Status.READY
        assert postgresql_backup_artifact.restore_error == ""
