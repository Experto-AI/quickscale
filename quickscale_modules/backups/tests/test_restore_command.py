"""Tests for the quickscale_backups_restore management command."""

from __future__ import annotations

import subprocess
import traceback
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import override_settings

from quickscale_core.dr_engine.primitives import (
    RAW_DIAGNOSTIC_WITHHELD_MESSAGE,
    BackupStageError,
)
from quickscale_core.dr_engine._primitives import _missing_executable_backup_error
from quickscale_core.runtime import BackupError
from quickscale_modules_backups.management.commands.quickscale_backups_restore import (
    Command as RestoreCommand,
)
from quickscale_modules_backups.models import BackupArtifact

_CLAIMED_AT = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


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

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.READY
        assert postgresql_backup_artifact.restore_started_at is None
        assert postgresql_backup_artifact.restore_error == ""

    @override_settings(DEBUG=False)
    def test_command_records_the_gate_refusal_on_a_restoring_artifact(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A dispatched child that hits the gate records its authored refusal."""
        monkeypatch.delenv("QS_BACKUPS_ALLOW_RESTORE", raising=False)
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_started_at = _CLAIMED_AT
        postgresql_backup_artifact.restore_error = ""
        postgresql_backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )
        adapter = MagicMock()

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": adapter},
        ):
            with pytest.raises(
                CommandError,
                match="QS_BACKUPS_ALLOW_RESTORE=true",
            ) as caught:
                call_command(
                    "quickscale_backups_restore",
                    str(postgresql_backup_artifact.pk),
                    "--confirm",
                    postgresql_backup_artifact.filename,
                    "--claim-started-at",
                    _CLAIMED_AT.isoformat(),
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

        adapter.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.FAILED
        assert postgresql_backup_artifact.restore_started_at == _CLAIMED_AT
        assert postgresql_backup_artifact.restore_error == str(caught.value)

    @override_settings(DEBUG=False)
    def test_ordinary_cli_gate_refusal_leaves_claimed_artifact_unchanged(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An ordinary CLI call has no lifecycle ownership and records nothing."""
        monkeypatch.delenv("QS_BACKUPS_ALLOW_RESTORE", raising=False)
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_started_at = _CLAIMED_AT
        postgresql_backup_artifact.restore_error = "active claim error"
        postgresql_backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )
        adapter = MagicMock()

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": adapter},
        ):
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

        adapter.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_started_at == _CLAIMED_AT
        assert postgresql_backup_artifact.restore_error == "active claim error"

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

    def test_owned_child_records_start_transition_on_matching_claim(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The exact dispatched claim records start without changing the claim."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        old_updated_at = datetime(2026, 12, 14, 11, 0, tzinfo=timezone.utc)
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_started_at = _CLAIMED_AT
        postgresql_backup_artifact.restore_error = ""
        postgresql_backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )
        BackupArtifact.objects.filter(pk=postgresql_backup_artifact.pk).update(
            updated_at=old_updated_at
        )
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
                "--claim-started-at",
                _CLAIMED_AT.isoformat(),
                stdout=StringIO(),
                stderr=StringIO(),
            )

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_started_at == _CLAIMED_AT
        assert postgresql_backup_artifact.restore_error == ""
        assert postgresql_backup_artifact.updated_at > old_updated_at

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
        postgresql_backup_artifact.restore_started_at = _CLAIMED_AT
        postgresql_backup_artifact.restore_error = ""
        postgresql_backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )

        mock_restore = MagicMock(
            side_effect=BackupStageError(
                "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
            ),
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            with pytest.raises(CommandError, match="Command failed: pg_restore"):
                call_command(
                    "quickscale_backups_restore",
                    str(postgresql_backup_artifact.pk),
                    "--confirm",
                    postgresql_backup_artifact.filename,
                    "--claim-started-at",
                    _CLAIMED_AT.isoformat(),
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.FAILED
        assert postgresql_backup_artifact.restore_started_at == _CLAIMED_AT
        assert "raw diagnostics are withheld" in (
            postgresql_backup_artifact.restore_error
        )
        assert "disk full" not in postgresql_backup_artifact.restore_error

    def test_command_records_failed_on_generic_exception_for_restoring_artifact(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Any Exception on a Status.RESTORING artifact records Status.FAILED."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_started_at = _CLAIMED_AT
        postgresql_backup_artifact.restore_error = ""
        postgresql_backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )

        mock_restore = MagicMock(
            side_effect=ValueError("unexpected null in restore plan"),
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            with pytest.raises(CommandError) as caught:
                call_command(
                    "quickscale_backups_restore",
                    str(postgresql_backup_artifact.pk),
                    "--confirm",
                    postgresql_backup_artifact.filename,
                    "--claim-started-at",
                    _CLAIMED_AT.isoformat(),
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

        assert str(caught.value) == RAW_DIAGNOSTIC_WITHHELD_MESSAGE
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.FAILED
        assert postgresql_backup_artifact.restore_started_at == _CLAIMED_AT
        assert (
            postgresql_backup_artifact.restore_error == RAW_DIAGNOSTIC_WITHHELD_MESSAGE
        )
        assert "unexpected null" not in postgresql_backup_artifact.restore_error

    def test_ordinary_cli_adapter_failure_leaves_claimed_artifact_unchanged(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An ordinary CLI call on a claimed row records no lifecycle failure."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_started_at = _CLAIMED_AT
        postgresql_backup_artifact.restore_error = "active claim error"
        postgresql_backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )
        mock_restore = MagicMock(
            side_effect=BackupStageError(
                "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
            ),
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            with pytest.raises(CommandError, match="Command failed: pg_restore"):
                call_command(
                    "quickscale_backups_restore",
                    str(postgresql_backup_artifact.pk),
                    "--confirm",
                    postgresql_backup_artifact.filename,
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_started_at == _CLAIMED_AT
        assert postgresql_backup_artifact.restore_error == "active claim error"

    def test_owned_child_refuses_failure_write_when_row_claim_changed(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The failure transition never overwrites a changed claim identity."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        later_claim = datetime(2026, 12, 14, 12, 30, tzinfo=timezone.utc)
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_started_at = _CLAIMED_AT
        postgresql_backup_artifact.restore_error = ""
        postgresql_backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )

        def fail_after_claim_change(**kwargs: object) -> None:
            del kwargs
            BackupArtifact.objects.filter(pk=postgresql_backup_artifact.pk).update(
                restore_started_at=later_claim,
                restore_error="newer claim error",
            )
            raise BackupStageError(
                "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
            )

        mock_restore = MagicMock(side_effect=fail_after_claim_change)

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            with pytest.raises(CommandError, match="Command failed: pg_restore"):
                call_command(
                    "quickscale_backups_restore",
                    str(postgresql_backup_artifact.pk),
                    "--confirm",
                    postgresql_backup_artifact.filename,
                    "--claim-started-at",
                    _CLAIMED_AT.isoformat(),
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_started_at == later_claim
        assert postgresql_backup_artifact.restore_error == "newer claim error"

    def test_owned_child_refuses_when_claim_does_not_match_current_row(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A stale dispatch claim does not own or record the failure."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        later_claim = datetime(2026, 12, 14, 12, 30, tzinfo=timezone.utc)
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_started_at = later_claim
        postgresql_backup_artifact.restore_error = "newer claim error"
        postgresql_backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )
        mock_restore = MagicMock(
            side_effect=BackupStageError(
                "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
            ),
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
        ):
            with pytest.raises(CommandError, match="Command failed: pg_restore"):
                call_command(
                    "quickscale_backups_restore",
                    str(postgresql_backup_artifact.pk),
                    "--confirm",
                    postgresql_backup_artifact.filename,
                    "--claim-started-at",
                    _CLAIMED_AT.isoformat(),
                    stdout=StringIO(),
                    stderr=StringIO(),
                )

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_started_at == later_claim
        assert postgresql_backup_artifact.restore_error == "newer claim error"

    def test_owned_child_rejects_malformed_claim_argument(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """A malformed dispatch claim is a usage error before any write."""
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_started_at = _CLAIMED_AT
        postgresql_backup_artifact.save(
            update_fields=["status", "restore_started_at", "updated_at"]
        )

        with pytest.raises(CommandError, match="ISO-8601"):
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                "--claim-started-at",
                "not-a-timestamp",
                stdout=StringIO(),
                stderr=StringIO(),
            )

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_started_at == _CLAIMED_AT

    def test_command_preserves_the_target_identity_refusal(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A real preflight refusal keeps its database names and instruction."""
        settings_dict = connections["default"].settings_dict
        host = str(settings_dict.get("HOST") or "localhost")
        port = str(settings_dict.get("PORT") or "5432")
        monkeypatch.setenv(
            "QS_BACKUPS_DB_URL",
            f"postgresql://postgres@{host}:{port}/qs_other_database",
        )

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
        assert "Backup restore refused" in message
        assert "QS_BACKUPS_DB_URL" in message
        assert "qs_other_database" in message
        assert (
            "The migration preflight and the dump must read the same database."
            in message
        )
        assert "postgresql://" not in message

    def test_command_preserves_missing_executable_tooling_guidance(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """A row-backed restore keeps the client-tooling remediation."""
        mock_restore = MagicMock(
            side_effect=_missing_executable_backup_error("pg_restore"),
        )

        with patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": mock_restore},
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
        assert "Required executable 'pg_restore' is not installed" in message
        assert "postgresql-client-18" in message
        assert "raw diagnostics are withheld" not in message

    def test_command_records_a_safe_remote_materialization_failure(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The command keeps the redacted remote refusal and preserves the claim."""
        artifact = postgresql_backup_artifact
        artifact.status = BackupArtifact.Status.RESTORING
        artifact.restore_started_at = _CLAIMED_AT
        artifact.restore_error = "active claim error"
        artifact.storage_target = BackupArtifact.StorageTarget.PRIVATE_REMOTE
        artifact.remote_key = "private/backups/remote.dump"
        artifact.remote_bucket_name = "artifact-bucket"
        artifact.remote_endpoint_url = "https://artifact.example.invalid"
        artifact.remote_region_name = "artifact-region"
        artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "storage_target",
                "remote_key",
                "remote_bucket_name",
                "remote_endpoint_url",
                "remote_region_name",
                "updated_at",
            ]
        )
        Path(artifact.local_path).unlink()

        def failing_materializer(
            remote_key: str,
            policy: object,
            destination: Path,
        ) -> None:
            del remote_key, policy, destination
            raise RuntimeError("provider secret")

        monkeypatch.setattr(
            "quickscale_core.dr_engine._remote._materialize_private_remote_key",
            failing_materializer,
        )

        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_restore",
                str(artifact.pk),
                "--confirm",
                artifact.filename,
                "--dry-run",
                stdout=StringIO(),
                stderr=StringIO(),
            )

        message = str(caught.value)
        assert "private remote materialization failed" in message
        assert "check the configured private-remote" in message
        assert "provider secret" not in message
        artifact.refresh_from_db()
        assert artifact.status == BackupArtifact.Status.RESTORING
        assert artifact.restore_started_at == _CLAIMED_AT
        assert artifact.restore_error == "active claim error"
        assert "provider secret" not in artifact.restore_error

    def test_dry_run_success_leaves_claimed_artifact_unchanged(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """A dry run leaves every restore claim and lifecycle field unchanged."""
        artifact = postgresql_backup_artifact
        artifact.status = BackupArtifact.Status.RESTORING
        artifact.restore_started_at = _CLAIMED_AT
        artifact.restore_error = "active claim error"
        artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )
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
                str(artifact.pk),
                "--confirm",
                artifact.filename,
                "--claim-started-at",
                _CLAIMED_AT.isoformat(),
                "--dry-run",
                stdout=stdout,
                stderr=StringIO(),
            )

        assert "Restore validation completed successfully" in stdout.getvalue()
        artifact.refresh_from_db()
        assert artifact.status == BackupArtifact.Status.RESTORING
        assert artifact.restore_started_at == _CLAIMED_AT
        assert artifact.restore_error == "active claim error"

    def _fake_tooling_run(self, *, version: str, child_text: str = "") -> object:
        def _run(command: object, **kwargs: object) -> object:
            argv = list(command) if command is not None else []
            text = bool(kwargs.get("text"))
            payload = (
                f"{version}\n{child_text}"
                if text
                else f"{version}\n{child_text}".encode()
            )
            empty = "" if text else b""
            if argv[:2] == ["pg_restore", "--version"]:
                return subprocess.CompletedProcess(
                    args=argv,
                    returncode=0,
                    stdout=payload,
                    stderr=empty,
                )
            return subprocess.CompletedProcess(
                args=argv,
                returncode=0,
                stdout=empty,
                stderr=empty,
            )

        return _run

    def test_command_preserves_the_normal_tooling_version_refusal(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The normal guard keeps the PostgreSQL 18 remediation at the command."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        monkeypatch.setattr(
            "quickscale_core.dr_engine._metadata._get_database_server_version",
            lambda _: "18.3",
        )
        monkeypatch.setattr(
            "quickscale_core.dr_engine._primitives.subprocess.run",
            self._fake_tooling_run(
                version="pg_restore (PostgreSQL) 17.0",
                child_text="sensitive child version diagnostic",
            ),
        )

        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                stdout=StringIO(),
                stderr=StringIO(),
            )

        message = str(caught.value)
        assert "PostgreSQL restore requires PostgreSQL 18 pg_restore tooling" in message
        assert "found major version 17" in message
        assert "postgresql-client-18" in message
        assert "sensitive child version diagnostic" not in message

    def test_command_preserves_the_catalog_fallback_tooling_refusal(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The catalog fallback keeps the same remediation at the command."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        monkeypatch.setattr(
            "quickscale_core.dr_engine._archive_catalog._archive_table_rows",
            lambda *args, **kwargs: None,
        )
        monkeypatch.setattr(
            "quickscale_core.dr_engine._primitives.subprocess.run",
            self._fake_tooling_run(
                version="pg_restore (PostgreSQL) 17.0",
                child_text="sensitive child version diagnostic",
            ),
        )

        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                stdout=StringIO(),
                stderr=StringIO(),
            )

        message = str(caught.value)
        assert "PostgreSQL restore requires PostgreSQL 18 pg_restore tooling" in message
        assert "found major version 17" in message
        assert "postgresql-client-18" in message
        assert "sensitive child version diagnostic" not in message

    def test_command_preserves_the_primary_error_when_recording_fails(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A failed outcome write does not mask the safe primary error."""
        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_started_at = _CLAIMED_AT
        postgresql_backup_artifact.restore_error = ""
        postgresql_backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )
        failing = MagicMock(
            side_effect=BackupStageError(
                "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
            )
        )
        stderr = StringIO()

        with (
            patch.dict(
                "quickscale_core.runtime.ADAPTER_FUNCTIONS",
                {"restore_backup": failing},
            ),
            patch(
                "quickscale_modules_backups.management.commands."
                "quickscale_backups_restore._record_restore_failure",
                side_effect=RuntimeError("db disconnect"),
            ),
        ):
            with pytest.raises(CommandError) as caught:
                call_command(
                    "quickscale_backups_restore",
                    str(postgresql_backup_artifact.pk),
                    "--confirm",
                    postgresql_backup_artifact.filename,
                    "--claim-started-at",
                    _CLAIMED_AT.isoformat(),
                    stdout=StringIO(),
                    stderr=stderr,
                )

        message = str(caught.value)
        assert "Command failed: pg_restore" in message
        assert "db disconnect" not in message
        rendered = "".join(traceback.format_exception(caught.value))
        assert "db disconnect" not in rendered
        assert "failed status could not be recorded" in stderr.getvalue()

    def test_command_preserves_the_safe_primary_error_when_failure_write_fails(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A real failure-transition error keeps the safe primary error."""
        from django.db import DatabaseError
        from django.db.models.query import QuerySet

        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
        postgresql_backup_artifact.restore_started_at = _CLAIMED_AT
        postgresql_backup_artifact.restore_error = ""
        postgresql_backup_artifact.save(
            update_fields=[
                "status",
                "restore_started_at",
                "restore_error",
                "updated_at",
            ]
        )
        failing = MagicMock(
            side_effect=BackupStageError(
                "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
            )
        )
        stderr = StringIO()
        raw_error = "update exploded postgresql://backup:pa'ss-s3cr3t@db/app"
        real_update = QuerySet.update

        def failing_failure_update(
            queryset: QuerySet[BackupArtifact],
            **kwargs: object,
        ) -> int:
            if "restore_error" in kwargs:
                raise DatabaseError(raw_error)
            return real_update(queryset, **kwargs)

        with (
            patch.dict(
                "quickscale_core.runtime.ADAPTER_FUNCTIONS",
                {"restore_backup": failing},
            ),
            patch.object(QuerySet, "update", failing_failure_update),
        ):
            with pytest.raises(CommandError) as caught:
                call_command(
                    "quickscale_backups_restore",
                    str(postgresql_backup_artifact.pk),
                    "--confirm",
                    postgresql_backup_artifact.filename,
                    "--claim-started-at",
                    _CLAIMED_AT.isoformat(),
                    stdout=StringIO(),
                    stderr=stderr,
                )

        message = str(caught.value)
        assert "Command failed: pg_restore" in message
        assert "raw diagnostics are withheld" in message
        rendered = "".join(traceback.format_exception(caught.value))
        assert "update exploded" not in rendered
        assert "s3cr3t" not in rendered
        assert "failed status could not be recorded" in stderr.getvalue()
        assert "update exploded" not in stderr.getvalue()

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
            with pytest.raises(CommandError):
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
