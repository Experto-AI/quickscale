"""Commit-boundary regressions for background restore dispatch."""

from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import psycopg2
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.db.models import QuerySet

from quickscale_core.dr_engine import _lock
from quickscale_core.dr_engine._lock import (
    BackupLockReleaseError,
    catalog_maintenance_lease,
)
import quickscale_modules_backups.services as backup_services
from quickscale_modules_backups.models import BackupArtifact
from quickscale_modules_backups.services import BackupError, StagedAdminRestoreUpload

pytestmark = pytest.mark.django_db(transaction=True)


def _dispatch(artifact: BackupArtifact) -> None:
    """Dispatch *artifact* with its filename as the confirmation value."""
    backup_services.dispatch_background_restore(
        artifact,
        confirmation=artifact.filename,
    )


class TestRestoreDispatchCommitBoundary:
    """The child launch is bound to the outermost commit, not the claim."""

    def test_outer_transaction_dispatch_refuses_before_claim(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """Dispatch inside an enclosing transaction refuses before any claim.

        The claim would stay invisible until the outer commit while the
        catalog boundary has already released, leaving a prune window a
        committed claim cannot close; autocommit dispatch keeps the
        launch-after-claim contract (see the boundary-release probe).
        """
        before_updated_at = postgresql_backup_artifact.updated_at
        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(backup_services.subprocess, "Popen") as popen,
        ):
            with (
                transaction.atomic(),
                pytest.raises(
                    backup_services.BackupRestoreBlocked,
                    match="enclosing transaction",
                ),
            ):
                _dispatch(postgresql_backup_artifact)

        popen.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status != BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_started_at is None
        assert postgresql_backup_artifact.updated_at == before_updated_at

    def test_nested_savepoint_dispatch_refuses_before_claim(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """A nested savepoint is still an enclosing transaction for dispatch."""
        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(backup_services.subprocess, "Popen") as popen,
        ):
            with transaction.atomic():
                with (
                    transaction.atomic(),
                    pytest.raises(
                        backup_services.BackupRestoreBlocked,
                        match="enclosing transaction",
                    ),
                ):
                    _dispatch(postgresql_backup_artifact)

        popen.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status != BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_started_at is None

    def test_child_launch_runs_after_the_parent_boundary_is_released(
        self,
        postgresql_backup_artifact: BackupArtifact,
        tmp_path: Path,
    ) -> None:
        """The parent releases its lease before starting the child process."""
        observed: list[bool] = []

        def probe(*_args: object, **_kwargs: object) -> None:
            with catalog_maintenance_lease(
                tmp_path,
                dict(connection.settings_dict),
            ):
                observed.append(True)

        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(
                backup_services.subprocess,
                "Popen",
                side_effect=probe,
            ),
        ):
            _dispatch(postgresql_backup_artifact)

        assert observed == [True]
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING

    def test_busy_child_handoff_restores_the_parent_pre_claim_state(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """A child that loses admission rolls back only the parent's claim."""
        before = (
            postgresql_backup_artifact.status,
            postgresql_backup_artifact.restore_started_at,
            postgresql_backup_artifact.restore_error,
            postgresql_backup_artifact.updated_at,
        )

        def simulated_busy_child(argv: list[str], **kwargs: object) -> None:
            del kwargs
            pre_claim = argv[argv.index("--dispatch-pre-claim") + 1]
            assert isinstance(pre_claim, str) and pre_claim
            settings = dict(connection.settings_dict)
            lock_connection = psycopg2.connect(
                **_lock._postgresql_connection_parameters(settings)
            )
            lock_connection.autocommit = True
            try:
                with lock_connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_try_advisory_lock(%s)",
                        (_lock._lifecycle_advisory_lock_key(settings),),
                    )
                    assert cursor.fetchone()[0] is True
                child_environment = {
                    str(key): str(value) for key, value in os.environ.items()
                }
                child_environment["QS_BACKUPS_ALLOW_RESTORE"] = "true"
                with patch.dict(os.environ, child_environment, clear=True):
                    with pytest.raises(CommandError, match="already in progress"):
                        call_command(
                            "quickscale_backups_restore",
                            argv[3],
                            "--confirm",
                            argv[5],
                            "--local-only",
                            "--claim-started-at",
                            argv[argv.index("--claim-started-at") + 1],
                            "--dispatch-pre-claim",
                            pre_claim,
                            stdout=StringIO(),
                            stderr=StringIO(),
                        )
            finally:
                lock_connection.close()

        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(
                backup_services.subprocess,
                "Popen",
                side_effect=simulated_busy_child,
            ),
        ):
            _dispatch(postgresql_backup_artifact)

        postgresql_backup_artifact.refresh_from_db()
        assert (
            postgresql_backup_artifact.status,
            postgresql_backup_artifact.restore_started_at,
            postgresql_backup_artifact.restore_error,
            postgresql_backup_artifact.updated_at,
        ) == before

    def test_recorded_release_failure_rolls_back_the_claim(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """A release-only failure after claim still makes the artifact retryable."""
        before = (
            postgresql_backup_artifact.status,
            postgresql_backup_artifact.restore_started_at,
            postgresql_backup_artifact.restore_error,
            postgresql_backup_artifact.updated_at,
        )

        @contextmanager
        def releasing(*_args: object, **_kwargs: object) -> object:
            yield object()
            raise BackupLockReleaseError("release failed after claim")

        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch(
                "quickscale_core.dr_engine._lock.catalog_maintenance_lease",
                releasing,
            ),
            patch.object(backup_services.subprocess, "Popen") as popen,
        ):
            with pytest.raises(BackupLockReleaseError, match="release failed"):
                _dispatch(postgresql_backup_artifact)

        popen.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert (
            postgresql_backup_artifact.status,
            postgresql_backup_artifact.restore_started_at,
            postgresql_backup_artifact.restore_error,
            postgresql_backup_artifact.updated_at,
        ) == before

    def test_release_failure_preserves_validation_committed_before_claim(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """Compensation restores the exact before-image the claim transitioned."""
        BackupArtifact.objects.filter(pk=postgresql_backup_artifact.pk).update(
            status=BackupArtifact.Status.FAILED,
            restore_error="checksum mismatch",
        )

        @contextmanager
        def releasing(*_args: object, **_kwargs: object) -> object:
            yield object()
            raise BackupLockReleaseError("release failed after claim")

        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch(
                "quickscale_core.dr_engine._lock.catalog_maintenance_lease",
                releasing,
            ),
            patch.object(backup_services.subprocess, "Popen") as popen,
        ):
            with pytest.raises(BackupLockReleaseError, match="release failed"):
                _dispatch(postgresql_backup_artifact)

        popen.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.FAILED
        assert postgresql_backup_artifact.restore_started_at is None
        assert postgresql_backup_artifact.restore_error == "checksum mismatch"

    def test_claim_refuses_when_validation_writes_between_read_and_update(
        self,
        postgresql_backup_artifact: BackupArtifact,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A validation write after the claim read makes the claim lose its CAS.

        The before-image timestamp is in the claim predicate, so a
        same-status validation that advances ``updated_at`` between the
        claim's read and its update is never rewound by compensation.
        """
        claimed_at = datetime(2026, 12, 14, 11, 0, tzinfo=timezone.utc)
        validated_at = claimed_at + timedelta(hours=1)
        BackupArtifact.objects.filter(pk=postgresql_backup_artifact.pk).update(
            status=BackupArtifact.Status.VALIDATED,
            updated_at=claimed_at,
        )
        postgresql_backup_artifact.refresh_from_db()
        original_update = QuerySet.update
        interposed = False

        def interposing_update(self: QuerySet, **kwargs: object) -> int:
            nonlocal interposed
            if (
                not interposed
                and self.model is BackupArtifact
                and kwargs.get("status") == BackupArtifact.Status.RESTORING
            ):
                interposed = True
                BackupArtifact.objects.filter(pk=postgresql_backup_artifact.pk).update(
                    validated_at=validated_at, updated_at=validated_at
                )
            return original_update(self, **kwargs)

        monkeypatch.setattr(QuerySet, "update", interposing_update)

        assert (
            backup_services._atomic_claim_restore(postgresql_backup_artifact) is False
        )

        assert interposed is True
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.VALIDATED
        assert postgresql_backup_artifact.updated_at == validated_at
        assert postgresql_backup_artifact.restore_started_at is None

    def test_uploaded_release_failure_rolls_back_the_claim(
        self,
        postgresql_backup_artifact: BackupArtifact,
        tmp_path: Path,
    ) -> None:
        """An uploaded dispatch release failure leaves the exact claim retryable."""
        before = (
            postgresql_backup_artifact.status,
            postgresql_backup_artifact.restore_started_at,
            postgresql_backup_artifact.restore_error,
            postgresql_backup_artifact.updated_at,
        )
        staging = tmp_path / "upload-staging"
        staging.mkdir()
        staged = StagedAdminRestoreUpload(
            local_path=tmp_path / "staged.dump",
            checksum_sha256=postgresql_backup_artifact.checksum_sha256,
            size_bytes=postgresql_backup_artifact.size_bytes,
        )

        @contextmanager
        def releasing(*_args: object, **_kwargs: object) -> object:
            yield object()
            raise BackupLockReleaseError("release failed after claim")

        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(
                backup_services,
                "_stage_admin_upload",
                return_value=(staging, staged),
            ),
            patch.object(
                backup_services,
                "_resolve_admin_uploaded_restore_artifact",
                return_value=postgresql_backup_artifact,
            ),
            patch(
                "quickscale_modules_backups._restore_dispatch."
                "persist_trusted_admin_upload"
            ),
            patch(
                "quickscale_core.dr_engine._lock.catalog_maintenance_lease",
                releasing,
            ),
            patch.object(backup_services.subprocess, "Popen") as popen,
        ):
            with pytest.raises(BackupLockReleaseError, match="release failed"):
                backup_services._dispatch_admin_uploaded_restore(
                    SimpleUploadedFile(
                        postgresql_backup_artifact.filename,
                        b"upload",
                    ),
                    confirmation=postgresql_backup_artifact.filename,
                )

        popen.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert (
            postgresql_backup_artifact.status,
            postgresql_backup_artifact.restore_started_at,
            postgresql_backup_artifact.restore_error,
            postgresql_backup_artifact.updated_at,
        ) == before

    def test_uploaded_child_launch_can_acquire_the_target_lock(
        self,
        postgresql_backup_artifact: BackupArtifact,
        tmp_path: Path,
    ) -> None:
        """A successful uploaded dispatch releases the boundary before launch."""
        staging = tmp_path / "upload-staging"
        staging.mkdir()
        staged = StagedAdminRestoreUpload(
            local_path=tmp_path / "staged.dump",
            checksum_sha256=postgresql_backup_artifact.checksum_sha256,
            size_bytes=postgresql_backup_artifact.size_bytes,
        )
        observed: list[bool] = []

        def probe(*_args: object, **_kwargs: object) -> None:
            with catalog_maintenance_lease(
                tmp_path,
                dict(connection.settings_dict),
            ):
                observed.append(True)

        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch.object(
                backup_services,
                "_stage_admin_upload",
                return_value=(staging, staged),
            ),
            patch.object(
                backup_services,
                "_resolve_admin_uploaded_restore_artifact",
                return_value=postgresql_backup_artifact,
            ),
            patch(
                "quickscale_modules_backups._restore_dispatch."
                "persist_trusted_admin_upload"
            ),
            patch.object(
                backup_services.subprocess,
                "Popen",
                side_effect=probe,
            ),
        ):
            backup_services._dispatch_admin_uploaded_restore(
                SimpleUploadedFile(
                    postgresql_backup_artifact.filename,
                    b"upload",
                ),
                confirmation=postgresql_backup_artifact.filename,
            )

        assert observed == [True]
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING

    def test_release_failure_does_not_touch_a_successor_claim(
        self,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        """Claim compensation is CAS-bound to the dispatch's own claim."""
        successor_at = datetime(2026, 12, 14, 13, 0, tzinfo=timezone.utc)

        @contextmanager
        def replacing(*_args: object, **_kwargs: object) -> object:
            yield object()
            BackupArtifact.objects.filter(pk=postgresql_backup_artifact.pk).update(
                restore_started_at=successor_at,
                restore_error="successor claim",
            )
            raise BackupLockReleaseError("release failed after claim")

        with (
            patch.object(
                backup_services,
                "_get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch(
                "quickscale_core.dr_engine._lock.catalog_maintenance_lease",
                replacing,
            ),
            patch.object(backup_services.subprocess, "Popen") as popen,
        ):
            with pytest.raises(BackupLockReleaseError, match="release failed"):
                _dispatch(postgresql_backup_artifact)

        popen.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_started_at == successor_at
        assert postgresql_backup_artifact.restore_error == "successor claim"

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
            _dispatch(postgresql_backup_artifact)

        popen.assert_called_once()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status == BackupArtifact.Status.RESTORING
        assert postgresql_backup_artifact.restore_error == ""
