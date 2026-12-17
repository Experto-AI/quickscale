"""Restore failure output and the stored error keep subject values out."""

from __future__ import annotations

import json
import re
import subprocess
import traceback
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import psycopg2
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
from quickscale_core.dr_engine import _cross_database, _purge_replay, _source_history
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
from quickscale_core.runtime import (
    SAFE_DR_ERROR_MARKER,
    BackupError,
    PurgeAuthorityError,
)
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
def test_restore_dry_run_failure_redacts_subject_values_without_mutating_claim(
    postgresql_backup_artifact: BackupArtifact,
) -> None:
    """A dry-run failure keeps redacted output and leaves the claimed row alone."""
    claimed_at = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
    postgresql_backup_artifact.restore_started_at = claimed_at
    postgresql_backup_artifact.restore_error = "active claim error"
    postgresql_backup_artifact.save(
        update_fields=[
            "status",
            "restore_started_at",
            "restore_error",
            "updated_at",
        ]
    )
    failing = MagicMock(side_effect=BackupError(_SUBJECT_ERROR))

    with (
        patch.dict(
            "quickscale_core.runtime.ADAPTER_FUNCTIONS",
            {"restore_backup": failing},
        ),
        patch(
            "quickscale_modules_backups.management.commands."
            "quickscale_backups_restore._mark_restore_started"
        ) as mark_started,
        patch(
            "quickscale_modules_backups.management.commands."
            "quickscale_backups_restore._record_failed_restore"
        ) as record_failed,
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_restore",
                str(postgresql_backup_artifact.pk),
                "--confirm",
                postgresql_backup_artifact.filename,
                "--claim-started-at",
                claimed_at.isoformat(),
                "--dry-run",
                stdout=StringIO(),
                stderr=StringIO(),
            )

    mark_started.assert_not_called()
    record_failed.assert_not_called()
    message = str(caught.value)
    assert RAW_DIAGNOSTIC_WITHHELD_MESSAGE in message
    assert "rowan" not in message
    assert "Recoverable" not in message
    rendered = "".join(traceback.format_exception(caught.value))
    assert "rowan" not in rendered
    assert "Recoverable" not in rendered

    postgresql_backup_artifact.refresh_from_db()
    assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING
    assert postgresql_backup_artifact.restore_started_at == claimed_at
    assert postgresql_backup_artifact.restore_error == "active claim error"


@pytest.mark.django_db
def test_owned_restore_failure_persists_redacted_error(
    postgresql_backup_artifact: BackupArtifact,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An owned non-dry-run failure persists only the redacted error."""
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    claimed_at = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    postgresql_backup_artifact.status = BackupArtifact.Status.RESTORING
    postgresql_backup_artifact.restore_started_at = claimed_at
    postgresql_backup_artifact.restore_error = ""
    postgresql_backup_artifact.save(
        update_fields=[
            "status",
            "restore_started_at",
            "restore_error",
            "updated_at",
        ]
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
                "--claim-started-at",
                claimed_at.isoformat(),
                stdout=StringIO(),
                stderr=StringIO(),
            )

    assert RAW_DIAGNOSTIC_WITHHELD_MESSAGE in str(caught.value)
    postgresql_backup_artifact.refresh_from_db()
    assert postgresql_backup_artifact.status == BackupArtifact.Status.FAILED
    assert postgresql_backup_artifact.restore_started_at == claimed_at
    assert postgresql_backup_artifact.restore_error == RAW_DIAGNOSTIC_WITHHELD_MESSAGE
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


_UNSAFE_SOURCE_IDENTITIES = (
    "postgresql://backup:plain-s3cr3t@prod.example/app",
    "postgresql://backup:pa'ss-s3cr3t@prod.example/app",
)
_UNSAFE_IDENTITY_FRAGMENTS = (
    "postgresql://",
    "backup:",
    "plain-s3cr3t",
    "pa'ss-s3cr3t",
    "prod.example/app",
)


def _real_unsafe_identity_refusal(credential_url: str) -> BackupRestoreBlocked:
    """Return the real cross-database refusal for a credential-shaped identity."""
    artifact = SimpleNamespace(
        metadata_json={
            "created_at": "2026-11-18T10:00:00+00:00",
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": "prod.example",
                "port": "5432",
                "name": credential_url,
            },
            "source_purge_history": [],
        }
    )
    with pytest.raises(BackupRestoreBlocked) as caught:
        _cross_database.resolve_cross_database_history(
            artifact=artifact,
            target_settings={
                "ENGINE": "django.db.backends.postgresql",
                "HOST": "db.example",
                "PORT": "5432",
                "NAME": "target_db",
            },
        )
    return caught.value


@pytest.mark.django_db
@pytest.mark.parametrize("credential_url", _UNSAFE_SOURCE_IDENTITIES)
@pytest.mark.parametrize(
    "function_name",
    ("build_database_plan", "execute_database_restore"),
)
def test_saved_report_credential_identity_is_withheld_by_both_bridge_plans(
    function_name: str,
    credential_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both bridge plan functions withhold an unsafe saved-report identity."""
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
    failing = MagicMock(side_effect=_real_unsafe_identity_refusal(credential_url))

    with patch.dict(
        "quickscale_core.runtime.ADAPTER_FUNCTIONS",
        {function_name: failing},
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_dr_adapter_call",
                function_name,
                args_json=json.dumps({"snapshot_report": {"snapshot_id": "snap-1"}}),
                stdout=StringIO(),
                stderr=StringIO(),
            )

    message = str(caught.value)
    assert "identity withheld" in message
    assert "raw diagnostics are withheld" not in message
    rendered = "".join(traceback.format_exception(caught.value))
    for fragment in _UNSAFE_IDENTITY_FRAGMENTS:
        assert fragment not in message
        assert fragment not in rendered


def _bridge_snapshot_report(credential_url: str) -> dict[str, object]:
    """Return a saved report whose identity is a credential URL."""
    return {
        "snapshot_id": "snap-1",
        "authoritative_dump": {
            "local_path": "/tmp/snap-1.dump",
            "restore_scope": "full",
            "restore_scope_label": "Full database",
            "source_database_identity": {
                "engine": "django.db.backends.postgresql",
                "host": "prod.example",
                "port": "5432",
                "name": credential_url,
            },
            "source_purge_history": [],
            "capture_started_at": "2026-11-18T10:00:00+00:00",
        },
        "confirmation_value": "snap-1",
        "full_backup": {
            "provenance": {
                "authoritative_dump": {
                    "module_versions": {},
                    "migration_hashes": {},
                    "manifest_version": 1,
                    "project_migration_hashes": {},
                }
            }
        },
    }


@pytest.mark.django_db
@pytest.mark.parametrize("credential_url", _UNSAFE_SOURCE_IDENTITIES)
@pytest.mark.parametrize(
    "function_name",
    ("build_database_plan", "execute_database_restore"),
)
def test_real_adapter_report_path_withholds_an_unsafe_identity(
    function_name: str,
    credential_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real adapter functions carry the withheld identity into the frame."""
    monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
    monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
    report = _bridge_snapshot_report(credential_url)
    forwarded_identity = report["authoritative_dump"]["source_database_identity"]

    def refuse(**kwargs: object) -> None:
        metadata = kwargs["recorded_source_metadata"]
        assert isinstance(metadata, dict)
        assert metadata["source_database_identity"] == forwarded_identity
        raise _real_unsafe_identity_refusal(credential_url)

    failing = MagicMock(side_effect=refuse)

    with patch(
        "quickscale_core.dr_engine.orchestration.restore_backup_source",
        failing,
    ):
        with pytest.raises(CommandError) as caught:
            call_command(
                "quickscale_backups_dr_adapter_call",
                function_name,
                args_json=json.dumps({"snapshot_report": report}),
                stdout=StringIO(),
                stderr=StringIO(),
            )

    if function_name == "build_database_plan":
        failing.assert_called_once()
    else:
        # execute refuses at saved-report admission (missing source
        # declaration) before restore_backup_source is reached; the
        # withheld-identity assertions below still pin the frame.
        assert failing.call_count == 0
    frame = str(caught.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    payload = json.loads(frame[len(SAFE_DR_ERROR_MARKER) :])
    message = payload["message"]
    assert "identity withheld" in message
    assert "Traceback" not in message
    for fragment in _UNSAFE_IDENTITY_FRAGMENTS:
        assert fragment not in message

    dr_adapter = pytest.importorskip("quickscale_cli.commands._dr_adapter")
    click = pytest.importorskip("click")
    completed = subprocess.CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=f"CommandError: {frame}",
    )
    with (
        patch(
            "quickscale_cli.commands._dr_adapter.subprocess.run",
            return_value=completed,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._project_manager"
            ".get_backend_container_name",
            return_value="backend",
        ),
        pytest.raises(click.ClickException) as routed,
    ):
        dr_adapter._call_adapter(function_name)

    routed_message = str(routed.value)
    assert "identity withheld" in routed_message
    for fragment in _UNSAFE_IDENTITY_FRAGMENTS:
        assert fragment not in routed_message


@pytest.mark.django_db
def test_real_capture_bridge_preserves_the_migration_remediation(
    backup_policy: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real capture path keeps its classified preflight remediation."""
    monkeypatch.setattr(
        "quickscale_core.dr_engine._metadata._pending_migration_labels",
        lambda _connection: ["app.0001"],
    )

    with pytest.raises(CommandError) as caught:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json="{}",
            stdout=StringIO(),
            stderr=StringIO(),
        )

    frame = str(caught.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    payload = json.loads(frame[len(SAFE_DR_ERROR_MARKER) :])
    assert "unapplied migrations: app.0001" in payload["message"]
    assert "quickscale manage migrate" in payload["message"]


def _real_unverified_table_refusal() -> BackupRestoreBlocked:
    """Return the real read refusal for an unregistered history table name."""
    cursor = MagicMock()
    cursor.execute.side_effect = psycopg2.errors.UndefinedTable("relation missing")
    with pytest.raises(BackupRestoreBlocked) as caught:
        _source_history._read_source_table(cursor, "rowan_account")
    return caught.value


@pytest.mark.django_db
def test_unverified_history_table_name_is_withheld_from_the_bridge_frame() -> None:
    """The bridge frame withholds an unregistered captured table name."""
    failing = MagicMock(side_effect=_real_unverified_table_refusal())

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

    frame = str(caught.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    payload = json.loads(frame[len(SAFE_DR_ERROR_MARKER) :])
    message = payload["message"]
    assert "unverified purge-history table" in message
    assert "rowan_account" not in message

    dr_adapter = pytest.importorskip("quickscale_cli.commands._dr_adapter")
    click = pytest.importorskip("click")
    completed = subprocess.CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=f"CommandError: {frame}",
    )
    with (
        patch(
            "quickscale_cli.commands._dr_adapter.subprocess.run",
            return_value=completed,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._project_manager"
            ".get_backend_container_name",
            return_value="backend",
        ),
        pytest.raises(click.ClickException) as routed,
    ):
        dr_adapter._call_adapter("build_database_plan")

    routed_message = str(routed.value)
    assert "unverified purge-history table" in routed_message
    assert "rowan_account" not in routed_message


@pytest.mark.django_db
def test_real_capture_bridge_keeps_the_stage_status_and_snapshot_id(
    backup_policy: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A classified dump failure keeps its stage, status and snapshot id."""
    stage = BackupStageError(
        "Command failed: pg_dump (exit 1); raw diagnostics are withheld."
    )

    def fail_dump(*args: object, **kwargs: object) -> None:
        raise stage

    monkeypatch.setattr(
        "quickscale_core.dr_engine._metadata._create_database_dump",
        fail_dump,
    )

    with pytest.raises(CommandError) as caught:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json="{}",
            stdout=StringIO(),
            stderr=StringIO(),
        )

    frame = str(caught.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    payload = json.loads(frame[len(SAFE_DR_ERROR_MARKER) :])
    message = payload["message"]
    assert "pg_dump" in message
    assert "(exit 1)" in message
    assert "raw diagnostics are withheld" in message
    assert re.search(r"snapshot '[^']+'", message)


@pytest.mark.django_db
def test_real_capture_bridge_keeps_the_already_complete_refusal(
    backup_policy: object,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The real capture bridge keeps the authored resume-complete refusal."""
    from quickscale_modules_backups.models import BackupSnapshot

    BackupSnapshot.objects.create(
        snapshot_id="snap-ready",
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path),
        child_descriptors_json={},
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._paths._build_snapshot_capture_resume_policy",
        lambda snapshot, policy: policy,
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._paths._snapshot_capture_is_complete",
        lambda snapshot: True,
    )

    with pytest.raises(CommandError) as caught:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json=json.dumps({"resume_snapshot_id": "snap-ready"}),
            stdout=StringIO(),
            stderr=StringIO(),
        )

    frame = str(caught.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    payload = json.loads(frame[len(SAFE_DR_ERROR_MARKER) :])
    message = payload["message"]
    assert "already complete; resume is not needed" in message
    assert "snap-ready" in message

    dr_adapter = pytest.importorskip("quickscale_cli.commands._dr_adapter")
    click = pytest.importorskip("click")
    completed = subprocess.CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=f"CommandError: {frame}",
    )
    with (
        patch(
            "quickscale_cli.commands._dr_adapter.subprocess.run",
            return_value=completed,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._project_manager"
            ".get_backend_container_name",
            return_value="backend",
        ),
        pytest.raises(click.ClickException) as routed,
    ):
        dr_adapter._call_adapter("capture_snapshot")

    routed_message = str(routed.value)
    assert "already complete; resume is not needed" in routed_message
    assert "snap-ready" in routed_message


def _route_bridge_frame(frame: str, function_name: str) -> str:
    """Feed one actual bridge frame through the routed CLI consumer."""
    dr_adapter = pytest.importorskip("quickscale_cli.commands._dr_adapter")
    click = pytest.importorskip("click")
    completed = subprocess.CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr=f"CommandError: {frame}",
    )
    with (
        patch(
            "quickscale_cli.commands._dr_adapter.subprocess.run",
            return_value=completed,
        ),
        patch(
            "quickscale_cli.commands._dr_adapter._project_manager"
            ".get_backend_container_name",
            return_value="backend",
        ),
        pytest.raises(click.ClickException) as routed,
    ):
        dr_adapter._call_adapter(function_name)
    return str(routed.value)


@pytest.mark.django_db
def test_real_capture_bridge_withholds_an_unsafe_environment(
    backup_policy: object,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A resume refusal withholds an unsafe stored environment value."""
    from quickscale_modules_backups.models import BackupSnapshot

    BackupSnapshot.objects.create(
        snapshot_id="snap-env",
        status=BackupSnapshot.Status.READY,
        source_environment="production rowan",
        local_root_path=str(tmp_path),
        child_descriptors_json={},
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._paths._build_snapshot_capture_resume_policy",
        lambda snapshot, policy: policy,
    )

    with pytest.raises(CommandError) as caught:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json=json.dumps({"resume_snapshot_id": "snap-env"}),
            stdout=StringIO(),
            stderr=StringIO(),
        )

    frame = str(caught.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    payload = json.loads(frame[len(SAFE_DR_ERROR_MARKER) :])
    message = payload["message"]
    assert "does not match the active environment" in message
    assert "rowan" not in message
    routed_message = _route_bridge_frame(frame, "capture_snapshot")
    assert "does not match the active environment" in routed_message
    assert "rowan" not in routed_message


@pytest.mark.django_db
def test_real_capture_bridge_withholds_media_inventory_details(
    backup_policy: object,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A resume refusal keeps the media reason but drops inventory details."""
    from quickscale_modules_backups.models import BackupSnapshot

    BackupSnapshot.objects.create(
        snapshot_id="snap-media",
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path),
        child_descriptors_json={},
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._paths._build_snapshot_capture_resume_policy",
        lambda snapshot, policy: policy,
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._capture._get_resume_media_issue",
        lambda snapshot: "its captured media set is incomplete (customer-secret.jpg)",
    )

    with pytest.raises(CommandError) as caught:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json=json.dumps({"resume_snapshot_id": "snap-media"}),
            stdout=StringIO(),
            stderr=StringIO(),
        )

    frame = str(caught.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    payload = json.loads(frame[len(SAFE_DR_ERROR_MARKER) :])
    message = payload["message"]
    assert "its captured media set is incomplete" in message
    assert "customer-secret" not in message
    routed_message = _route_bridge_frame(frame, "capture_snapshot")
    assert "its captured media set is incomplete" in routed_message
    assert "customer-secret" not in routed_message


@pytest.mark.django_db
def test_real_capture_bridge_keeps_the_deleted_snapshot_refusal(
    backup_policy: object,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A resume of a deleted snapshot keeps its authored refusal."""
    from quickscale_modules_backups.models import BackupSnapshot

    BackupSnapshot.objects.create(
        snapshot_id="snap-deleted",
        status=BackupSnapshot.Status.DELETED,
        source_environment="local",
        local_root_path=str(tmp_path),
        child_descriptors_json={},
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._paths._build_snapshot_capture_resume_policy",
        lambda snapshot, policy: policy,
    )

    with pytest.raises(CommandError) as caught:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json=json.dumps({"resume_snapshot_id": "snap-deleted"}),
            stdout=StringIO(),
            stderr=StringIO(),
        )

    frame = str(caught.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    payload = json.loads(frame[len(SAFE_DR_ERROR_MARKER) :])
    message = payload["message"]
    assert "already been deleted" in message
    assert "snap-deleted" in message
    routed_message = _route_bridge_frame(frame, "capture_snapshot")
    assert "already been deleted" in routed_message
    assert "snap-deleted" in routed_message


@pytest.mark.django_db
def test_real_capture_bridge_keeps_the_missing_remote_root_refusal(
    backup_policy: object,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A resume without its private remote root keeps the authored refusal."""
    from quickscale_modules_backups.models import BackupSnapshot

    BackupSnapshot.objects.create(
        snapshot_id="snap-remote",
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path),
        child_descriptors_json={},
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._paths._build_snapshot_capture_resume_policy",
        lambda snapshot, policy: policy,
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._paths._snapshot_uses_private_remote",
        lambda snapshot: True,
    )

    with pytest.raises(CommandError) as caught:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json=json.dumps({"resume_snapshot_id": "snap-remote"}),
            stdout=StringIO(),
            stderr=StringIO(),
        )

    frame = str(caught.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    payload = json.loads(frame[len(SAFE_DR_ERROR_MARKER) :])
    message = payload["message"]
    assert "private remote root is missing" in message
    assert "snap-remote" in message
    routed_message = _route_bridge_frame(frame, "capture_snapshot")
    assert "private remote root is missing" in routed_message
    assert "snap-remote" in routed_message


@pytest.mark.django_db
def test_real_capture_bridge_keeps_the_resume_dump_identity(
    backup_policy: object,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A classified resume dump failure keeps its snapshot id and exit status."""
    from quickscale_modules_backups.models import BackupSnapshot

    (tmp_path / "database").mkdir()
    BackupSnapshot.objects.create(
        snapshot_id="snap-resume",
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path),
        child_descriptors_json={"database": {"status": "missing"}},
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._paths._build_snapshot_capture_resume_policy",
        lambda snapshot, policy: policy,
    )
    monkeypatch.setattr(
        "quickscale_core.dr_engine._paths._snapshot_capture_is_complete",
        lambda snapshot: False,
    )

    def fail_dump(*args: object, **kwargs: object) -> None:
        raise BackupStageError(
            "Command failed: pg_dump (exit 1); raw diagnostics are withheld."
        )

    monkeypatch.setattr(
        "quickscale_core.dr_engine._metadata._create_database_dump",
        fail_dump,
    )

    with pytest.raises(CommandError) as caught:
        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json=json.dumps({"resume_snapshot_id": "snap-resume"}),
            stdout=StringIO(),
            stderr=StringIO(),
        )

    frame = str(caught.value)
    assert frame.startswith(SAFE_DR_ERROR_MARKER)
    payload = json.loads(frame[len(SAFE_DR_ERROR_MARKER) :])
    message = payload["message"]
    assert "Snapshot resume failed for snapshot 'snap-resume'" in message
    assert "pg_dump" in message
    assert "(exit 1)" in message
    routed_message = _route_bridge_frame(frame, "capture_snapshot")
    assert "Snapshot resume failed for snapshot 'snap-resume'" in routed_message
    assert "(exit 1)" in routed_message


@pytest.mark.django_db
def test_model_class_check_keeps_the_verified_model_label() -> None:
    """A standard Django model-class check keeps its verified model label."""
    from django.db import models
    from django.test.utils import isolate_apps

    from quickscale_core.dr_engine.adapter import _format_post_restore_check_message

    with isolate_apps():

        class ProbeModel(models.Model):
            class Meta:
                app_label = "probe"
                ordering = ["missing_field"]

        issues = ProbeModel.check()

    ordering_issue = next(issue for issue in issues if issue.id == "models.E015")
    assert _format_post_restore_check_message(ordering_issue) == (
        "probe.ProbeModel: (models.E015) see the documented read-only check "
        "output for the reason."
    )
