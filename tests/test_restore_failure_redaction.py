"""Restore failure output and the stored error keep subject values out."""

from __future__ import annotations

import json
import traceback
from io import StringIO
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from quickscale_core.dr_engine.primitives import (
    RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE,
    RAW_DIAGNOSTIC_WITHHELD_MESSAGE,
    BackupConfigurationError,
    BackupLookupError,
    BackupStageError,
)
from quickscale_core.dr_engine import _purge_replay
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
from quickscale_core.runtime import BackupError, PurgeAuthorityError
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
    failing = MagicMock(
        side_effect=BackupStageError(
            "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
        )
    )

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
def test_restore_failure_withholds_an_untrusted_exception() -> None:
    """An arbitrary exception's text and subject values never reach the surface."""
    failing = MagicMock(side_effect=BackupError(_SUBJECT_ERROR))

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"restore_backup": failing},
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_restore",
                "--file",
                "/tmp/sample-backup.dump",
                "--confirm",
                "sample-backup.dump",
                "--dry-run",
                stdout=StringIO(),
                stderr=StringIO(),
            )

    message = str(caught.value)
    assert RAW_DIAGNOSTIC_WITHHELD_MESSAGE in message
    assert "rowan" not in message
    assert "Recoverable" not in message


@pytest.mark.django_db
def test_restore_failure_withholds_a_prefixed_untrusted_suffix() -> None:
    """A safe-looking prefix never admits a raw exception suffix."""
    failing = MagicMock(
        side_effect=BackupError(
            "The database restore completed, but the source database purge "
            "history could not be re-read: DETAIL: Key (username)=(rowan) "
            "already exists."
        )
    )

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"restore_backup": failing},
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_restore",
                "--file",
                "/tmp/sample-backup.dump",
                "--confirm",
                "sample-backup.dump",
                "--dry-run",
                stdout=StringIO(),
                stderr=StringIO(),
            )

    message = str(caught.value)
    assert RAW_DIAGNOSTIC_WITHHELD_MESSAGE in message
    assert "rowan" not in message
    assert "DETAIL:" not in message


@pytest.mark.django_db
def test_dr_bridge_failure_redacts_subject_values() -> None:
    """The saved-report bridge withholds an arbitrary exception's text."""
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

    failing.assert_called_once()
    message = str(caught.value)
    assert RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE in message
    assert "rowan" not in message
    assert "Recoverable" not in message
    rendered = "".join(traceback.format_exception(caught.value))
    assert "rowan" not in rendered
    assert "Recoverable" not in rendered


@pytest.mark.django_db
def test_dr_bridge_failure_redacts_a_long_traceback() -> None:
    """The bridge withholds an untrusted long traceback whole."""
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
    assert RAW_BACKUP_DIAGNOSTIC_WITHHELD_MESSAGE in message
    assert "Post-restore forward migration failed" not in message
    assert "Traceback" not in message
    assert "DETAIL:" not in message
    assert "rowan" not in message


@pytest.mark.django_db
def test_dr_bridge_preserves_a_stage_summary() -> None:
    """The bridge keeps the trusted stage, exit status and target."""
    stage = BackupStageError(
        "Post-restore forward migration failed for target db (exit 1); "
        "raw diagnostics are withheld."
    )
    failing = MagicMock(side_effect=stage)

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

    assert str(stage) in str(caught.value)


_PREFLIGHT_ERRORS = [
    BackupConfigurationError(
        "Snapshot 'snapshot-1' is missing its authoritative restore file metadata."
    ),
    BackupConfigurationError(
        "Backup restore refused: QS_BACKUPS_DB_URL names database 'other_db', but "
        "the default connection names 'app_db'. The migration preflight and the "
        "dump must read the same database."
    ),
    BackupRestoreBlocked(
        "Restore blocked because the backup artifact was captured from database "
        "'production_db' but this restore targets 'staging_db'. Declare the source "
        "database's read-only connection in QS_BACKUPS_SOURCE_DB_URL so its current "
        "purge history can be read; without it a purge recorded after the capture "
        "could return. If the source database is permanently lost, acknowledge that "
        "explicitly instead."
    ),
    BackupRestoreBlocked(
        "Restore blocked because the source-lost acknowledgement does not match "
        "the source database the artifact records ('production_db'). Type the "
        "recorded source database name to acknowledge it is lost."
    ),
]


@pytest.mark.django_db
def test_dr_bridge_preserves_a_lookup_refusal() -> None:
    """A restore lookup refusal keeps its authored message on the bridge."""
    failing = MagicMock(side_effect=BackupLookupError("Backup artifact not found: 7"))

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"restore_backup": failing},
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_dr_adapter_call",
                "restore_backup",
                args_json=json.dumps(
                    {"artifact_id": 7, "confirmation": "sample.dump", "dry_run": True}
                ),
                stdout=StringIO(),
                stderr=StringIO(),
            )

    assert "Backup artifact not found: 7" in str(caught.value)


@pytest.mark.django_db
def test_dr_bridge_preserves_the_finalization_reconciliation_summary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real finalizer exception keeps its stage and report-first instruction."""
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    with patch(
        "quickscale_core.dr_engine._purge_replay.clear_purge_history_replay_pending",
        side_effect=PurgeAuthorityError("owner raw detail"),
    ):
        with pytest.raises(BackupError) as finalizer:
            _purge_replay.clear_replay_pending((), {})

    failing = MagicMock(side_effect=finalizer.value)
    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"execute_database_restore": failing},
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_dr_adapter_call",
                "execute_database_restore",
                args_json=json.dumps({"snapshot_report": {}}),
                stdout=StringIO(),
                stderr=StringIO(),
            )

    message = str(caught.value)
    assert "replay-pending marker could not be cleared" in message
    assert "quickscale_orgs_reconcile_restore" in message
    assert "owner raw detail" not in message


@pytest.mark.django_db
def test_saved_report_missing_metadata_omits_a_credential_locator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both bridge plan functions omit an unvalidated report locator."""
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    report = {"snapshot_id": "postgresql://backup:s3cr3t-snap@db/app"}

    for function_name in ("build_database_plan", "execute_database_restore"):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_dr_adapter_call",
                function_name,
                args_json=json.dumps({"snapshot_report": report}),
                stdout=StringIO(),
                stderr=StringIO(),
            )

        message = str(caught.value)
        assert "missing its authoritative restore file metadata" in message
        assert "s3cr3t-snap" not in message
        assert "postgresql://" not in message


@pytest.mark.django_db
def test_dr_bridge_lookup_refusal_uses_the_real_provider() -> None:
    """The real provider preserves a valid absent id and rejects a credential."""
    with pytest.raises(CommandError) as missing:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "fetch_snapshot_report",
            args_json=json.dumps({"snapshot_id": "snap-missing"}),
            stdout=StringIO(),
            stderr=StringIO(),
        )
    assert "Backup snapshot not found: snap-missing" in str(missing.value)

    credential = "postgresql://backup:s3cr3t-snap@db/app"
    with pytest.raises(CommandError) as invalid:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "fetch_snapshot_report",
            args_json=json.dumps({"snapshot_id": credential}),
            stdout=StringIO(),
            stderr=StringIO(),
        )
    message = str(invalid.value)
    assert "not a valid snapshot locator" in message
    assert "s3cr3t-snap" not in message
    assert "postgresql://" not in message


@pytest.mark.django_db
def test_dr_bridge_preserves_a_missing_snapshot_refusal() -> None:
    """A missing-snapshot lookup keeps its authored locator on the bridge."""
    failing = MagicMock(
        side_effect=BackupLookupError("Backup snapshot not found: snap-1")
    )

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"fetch_snapshot_report": failing},
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_dr_adapter_call",
                "fetch_snapshot_report",
                args_json=json.dumps({"snapshot_id": "snap-1"}),
                stdout=StringIO(),
                stderr=StringIO(),
            )

    assert "Backup snapshot not found: snap-1" in str(caught.value)


@pytest.mark.django_db
def test_dr_bridge_preserves_a_capture_preflight_refusal() -> None:
    """A capture preflight keeps its authored migration remediation."""
    failing = MagicMock(
        side_effect=BackupConfigurationError(
            "Backup capture refused during capture: the database has unapplied "
            "migrations: app.0001. Run 'quickscale manage migrate' locally or "
            "'./predeploy.sh' on a deployment, then capture again."
        )
    )

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {"capture_snapshot": failing},
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_dr_adapter_call",
                "capture_snapshot",
                args_json="{}",
                stdout=StringIO(),
                stderr=StringIO(),
            )

    message = str(caught.value)
    assert "unapplied migrations: app.0001" in message
    assert "quickscale manage migrate" in message


@pytest.mark.django_db
@pytest.mark.parametrize("refusal", _PREFLIGHT_ERRORS)
def test_dr_bridge_preserves_a_preflight_refusal(refusal: BaseException) -> None:
    """A preflight reason keeps its identifiers and instruction on the bridge."""
    failing = MagicMock(side_effect=refusal)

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

    assert str(refusal) in str(caught.value)
