"""Commit-boundary regressions for background restore dispatch."""

from __future__ import annotations

import logging
import sys
from unittest.mock import patch

import pytest
from django.db import transaction

import quickscale_modules_backups.services as backup_services
from quickscale_modules_backups.models import BackupArtifact
from quickscale_modules_backups.services import BackupError

pytestmark = pytest.mark.django_db(transaction=True)


def _dispatch(artifact: BackupArtifact) -> None:
    """Dispatch *artifact* with its filename as the confirmation value."""
    backup_services.dispatch_background_restore(
        artifact,
        confirmation=artifact.filename,
    )


class TestRestoreDispatchCommitBoundary:
    """The child launch is bound to the outermost commit, not the claim."""

    def test_outer_rollback_launches_no_child(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """An outer rollback discards the deferred child launch."""
        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(backup_services.subprocess, "Popen") as popen,
        ):
            with pytest.raises(RuntimeError, match="rollback"):
                with transaction.atomic():
                    _dispatch(postgresql_backup_artifact)
                    raise RuntimeError("rollback")

        popen.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status != BackupArtifact.Status.RESTORING

    def test_nested_savepoint_rollback_launches_no_child(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """A rolled-back savepoint discards its callback; the outer commit runs none."""
        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(backup_services.subprocess, "Popen") as popen,
        ):
            with transaction.atomic():
                with pytest.raises(RuntimeError, match="rollback"):
                    with transaction.atomic():
                        _dispatch(postgresql_backup_artifact)
                        raise RuntimeError("rollback")

        popen.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status != BackupArtifact.Status.RESTORING

    def test_outer_commit_launches_exactly_one_child(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """The outermost commit launches the child exactly once, with the gate argv."""
        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(backup_services.subprocess, "Popen") as popen,
        ):
            with transaction.atomic():
                _dispatch(postgresql_backup_artifact)
                assert not popen.called

        popen.assert_called_once()
        argv = popen.call_args.args[0]
        assert argv[0] == sys.executable
        assert argv[1] == "/tmp/manage.py"
        assert argv[2] == "quickscale_backups_restore"
        assert argv[3] == str(postgresql_backup_artifact.pk)
        assert argv[4:6] == ["--confirm", postgresql_backup_artifact.filename]
        assert argv[6] == "--local-only"

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING
        claimed_at = postgresql_backup_artifact.restore_started_at
        assert claimed_at is not None
        assert argv[7:9] == ["--claim-started-at", claimed_at.isoformat()]

    def test_spawn_failure_leaves_a_recoverable_claim_and_logs_the_failure(
        self,
        postgresql_backup_artifact: BackupArtifact,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A spawn failure leaves a claimable artifact, prior metadata and a log."""
        prior_error = "previous restore failure"
        postgresql_backup_artifact.restore_error = prior_error
        postgresql_backup_artifact.save(update_fields=["restore_error", "updated_at"])
        caplog.set_level(
            logging.ERROR,
            logger="quickscale_modules_backups.services",
        )
        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(
                backup_services.subprocess,
                "Popen",
                side_effect=OSError("spawn failed"),
            ),
        ):
            with pytest.raises(BackupError, match="spawn failed"):
                with transaction.atomic():
                    _dispatch(postgresql_backup_artifact)

        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.READY
        assert postgresql_backup_artifact.restore_started_at is None
        assert postgresql_backup_artifact.restore_error == prior_error
        assert "Failed to dispatch background restore" in caplog.text
        assert "spawn failed" in caplog.text

        # The rolled-back claim is recoverable: a retry dispatches one child.
        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(backup_services.subprocess, "Popen") as popen,
        ):
            with transaction.atomic():
                _dispatch(postgresql_backup_artifact)

        popen.assert_called_once()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_error == ""
