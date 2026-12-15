"""The backups admin and operator surfaces respect the credential boundary."""

from __future__ import annotations

import json
import os
from io import StringIO
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from django.contrib import admin
from django.template.loader import render_to_string
from django.test import Client, RequestFactory
from django.urls import reverse

from quickscale_core.runtime import (
    MAINTENANCE_JOB_ENV_VAR,
    SERVING_PROCESS_ENV_VAR,
)
from quickscale_modules_backups.management.commands import (
    quickscale_backups_create as create_command,
    quickscale_backups_dr_adapter_call as bridge_command,
)
from quickscale_modules_backups.models import BackupArtifact, BackupPolicy
from quickscale_modules_backups.services import (
    BackupError,
    dispatch_background_create,
    dispatch_background_prune,
    dispatch_background_restore,
    prepare_admin_uploaded_restore_artifact,
)


@pytest.fixture(autouse=True)
def _clear_credential_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test's process scope independent of the caller's shell."""
    # ``delenv`` records no undo for an absent key, so set an empty value: it
    # records the caller's original value and restores it after direct writes.
    for name in (SERVING_PROCESS_ENV_VAR, MAINTENANCE_JOB_ENV_VAR):
        monkeypatch.setenv(name, "")


def _serving_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")


def _scoped_job(monkeypatch: pytest.MonkeyPatch, job: str = "operator") -> None:
    monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
    monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, job)


@pytest.mark.django_db
class TestAdminDispatchBoundary:
    def test_create_dispatch_refuses_in_the_serving_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _serving_process(monkeypatch)
        with patch(
            "quickscale_modules_backups.services.subprocess.Popen"
        ) as mocked_popen:
            with pytest.raises(BackupError, match="serving web service"):
                dispatch_background_create(trigger="admin")

        mocked_popen.assert_not_called()

    def test_uploaded_restore_preparation_refuses_before_staging(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from django.core.files.uploadedfile import SimpleUploadedFile

        _serving_process(monkeypatch)
        uploaded = SimpleUploadedFile("restore.dump", b"dump-bytes")
        with patch(
            "quickscale_modules_backups.services._stage_and_resolve_admin_upload"
        ) as mocked_stage:
            with pytest.raises(BackupError, match="serving web service"):
                prepare_admin_uploaded_restore_artifact(
                    uploaded,
                    confirmation="restore.dump",
                )

        mocked_stage.assert_not_called()

    def test_restore_dispatch_refuses_before_claiming(
        self,
        monkeypatch: pytest.MonkeyPatch,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        _serving_process(monkeypatch)
        with (
            patch(
                "quickscale_modules_backups.services._get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch(
                "quickscale_modules_backups.services.subprocess.Popen"
            ) as mocked_popen,
        ):
            with pytest.raises(BackupError, match="serving web service"):
                dispatch_background_restore(
                    postgresql_backup_artifact,
                    confirmation=postgresql_backup_artifact.filename,
                )

        mocked_popen.assert_not_called()
        postgresql_backup_artifact.refresh_from_db()
        assert postgresql_backup_artifact.status != BackupArtifact.Status.RESTORING

    def test_a_serving_process_is_refused_even_with_an_inherited_job_label(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _scoped_job(monkeypatch, "backups-create")
        with patch(
            "quickscale_modules_backups.services.subprocess.Popen"
        ) as mocked_popen:
            with pytest.raises(BackupError, match="serving web service"):
                dispatch_background_create(trigger="admin")

        mocked_popen.assert_not_called()

    def test_a_separate_operator_process_still_dispatches(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, "backups-create")
        with (
            patch(
                "quickscale_modules_backups.services._get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch(
                "quickscale_modules_backups.services.subprocess.Popen",
                return_value=MagicMock(),
            ) as mocked_popen,
        ):
            dispatch_background_create(trigger="admin")

        mocked_popen.assert_called_once()

    def test_pruning_needs_no_maintenance_credential(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _serving_process(monkeypatch)
        with (
            patch(
                "quickscale_modules_backups.services._get_manage_py",
                return_value="/tmp/manage.py",
            ),
            patch(
                "quickscale_modules_backups.services.subprocess.Popen",
                return_value=MagicMock(),
            ) as mocked_popen,
        ):
            dispatch_background_prune(trigger="admin")

        mocked_popen.assert_called_once()


@pytest.mark.django_db
class TestAdminControlBoundary:
    def test_changelist_hides_create_and_restore_in_the_serving_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
        backup_policy: BackupPolicy,
    ) -> None:
        del backup_policy
        _serving_process(monkeypatch)

        response = admin_client.get(
            reverse("admin:quickscale_backups_backuppolicy_changelist")
        )

        assert response.status_code == 200
        assert response.context["show_create_control"] is False
        assert response.context["show_restore_control"] is False
        assert response.context["show_prune_control"] is True

    def test_a_serving_process_hides_create_and_restore_with_a_job_label(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
        backup_policy: BackupPolicy,
    ) -> None:
        del backup_policy
        _scoped_job(monkeypatch, "operator")

        response = admin_client.get(
            reverse("admin:quickscale_backups_backuppolicy_changelist")
        )

        assert response.context["show_create_control"] is False
        assert response.context["show_restore_control"] is False
        assert response.context["show_prune_control"] is True

    def test_a_separate_operator_process_sees_every_control(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
        backup_policy: BackupPolicy,
    ) -> None:
        del backup_policy
        monkeypatch.setenv(MAINTENANCE_JOB_ENV_VAR, "operator")

        response = admin_client.get(
            reverse("admin:quickscale_backups_backuppolicy_changelist")
        )

        assert response.context["show_create_control"] is True
        assert response.context["show_restore_control"] is True
        assert response.context["show_prune_control"] is True

    def test_artifact_changelist_hides_create_in_the_serving_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
    ) -> None:
        _serving_process(monkeypatch)

        response = admin_client.get(
            reverse("admin:quickscale_backups_backupartifact_changelist")
        )

        assert response.status_code == 200
        assert response.context["show_create_backup_control"] is False

    def test_artifact_changelist_shows_create_outside_the_serving_process(
        self,
        admin_client: Client,
    ) -> None:
        response = admin_client.get(
            reverse("admin:quickscale_backups_backupartifact_changelist")
        )

        assert response.context["show_create_backup_control"] is True

    def test_policy_actions_hide_create_in_the_serving_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
        superuser: Any,
    ) -> None:
        policy_admin = admin.site._registry[BackupPolicy]
        request = RequestFactory().get("/admin/")
        request.user = superuser
        _serving_process(monkeypatch)

        actions = policy_admin.get_actions(request)

        assert "create_backup_now" not in actions
        assert "prune_expired_backups_now" in actions

    def test_policy_actions_show_create_outside_the_serving_process(
        self,
        superuser: Any,
    ) -> None:
        policy_admin = admin.site._registry[BackupPolicy]
        request = RequestFactory().get("/admin/")
        request.user = superuser

        actions = policy_admin.get_actions(request)

        assert "create_backup_now" in actions
        assert "prune_expired_backups_now" in actions

    def test_app_index_shortcut_hides_create_in_the_serving_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _serving_process(monkeypatch)
        request = RequestFactory().get("/admin/")

        rendered = render_to_string(
            "admin/quickscale_backups/quickscale_shortcut.html",
            {"quickscale_admin_page": "app_index"},
            request=request,
        )

        assert "Create backup now" not in rendered
        assert "Open backup ops" in rendered

    def test_app_index_shortcut_shows_create_outside_the_serving_process(
        self,
    ) -> None:
        request = RequestFactory().get("/admin/")

        rendered = render_to_string(
            "admin/quickscale_backups/quickscale_shortcut.html",
            {"quickscale_admin_page": "app_index"},
            request=request,
        )

        assert "Create backup now" in rendered
        assert "Open backup ops" in rendered

    def test_create_endpoint_reports_the_boundary(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
        backup_policy: BackupPolicy,
    ) -> None:
        del backup_policy
        _serving_process(monkeypatch)

        with patch(
            "quickscale_modules_backups.services.subprocess.Popen"
        ) as mocked_popen:
            response = admin_client.post(
                reverse("admin:quickscale_backups_backuppolicy_create"),
                follow=True,
            )

        mocked_popen.assert_not_called()
        messages = [message.message for message in response.context["messages"]]
        assert any("serving web service" in message for message in messages), messages

    def test_restore_dry_run_reports_the_boundary(
        self,
        monkeypatch: pytest.MonkeyPatch,
        admin_client: Client,
        backup_policy: BackupPolicy,
        postgresql_backup_artifact: BackupArtifact,
    ) -> None:
        del backup_policy
        _serving_process(monkeypatch)

        response = admin_client.post(
            reverse("admin:quickscale_backups_backuppolicy_restore"),
            {
                "artifact_id": str(postgresql_backup_artifact.pk),
                "confirmation": postgresql_backup_artifact.filename,
                "operation": "dry_run",
            },
        )

        content = response.content.decode("utf-8")
        assert response.status_code == 200
        assert "serving web service" in content


class TestOperatorCommandScoping:
    def test_create_command_labels_itself(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        called: list[dict[str, Any]] = []

        def capture(**kwargs: Any) -> dict[str, Any]:
            called.append(kwargs)
            return {
                "snapshot_id": "snapshot-1",
                "status": "ready",
                "local_root_path": "/tmp/backup",
                "authoritative_dump": {
                    "filename": "backup.dump",
                    "artifact_id": 1,
                    "local_path": "/tmp/backup/backup.dump",
                },
                "failure_note": "",
                "capture_outcome": "full",
            }

        monkeypatch.setattr(
            create_command,
            "ADAPTER_FUNCTIONS",
            {"capture_snapshot": capture},
        )
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")

        from django.core.management import call_command

        call_command("quickscale_backups_create", stdout=StringIO())

        assert called == [{"trigger": "manual"}]
        assert os.environ[MAINTENANCE_JOB_ENV_VAR] == "backups-create"

    def test_cli_bridge_labels_itself(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        called: list[dict[str, Any]] = []

        def capture(**kwargs: Any) -> dict[str, Any]:
            called.append(kwargs)
            return {"ok": True}

        monkeypatch.setattr(
            bridge_command,
            "ADAPTER_FUNCTIONS",
            {"capture_snapshot": capture},
        )
        monkeypatch.setenv(SERVING_PROCESS_ENV_VAR, "1")
        stdout = StringIO()

        from django.core.management import call_command

        call_command(
            "quickscale_backups_dr_adapter_call",
            "capture_snapshot",
            args_json=json.dumps({"trigger": "manual"}),
            stdout=stdout,
        )

        assert called == [{"trigger": "manual"}]
        assert os.environ[MAINTENANCE_JOB_ENV_VAR] == "dr-adapter-bridge"
