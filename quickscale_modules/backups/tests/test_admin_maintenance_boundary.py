"""Admin artifact deletion holds the shared catalog boundary through commit."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch
from urllib.parse import quote

import psycopg2
import pytest
from django.contrib import admin as django_admin
from django.contrib.admin.actions import delete_selected as django_delete_selected
from django.contrib.admin.models import DELETION, LogEntry
from django.contrib import messages as django_messages
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections, transaction
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone as django_timezone

from quickscale_core.dr_engine import _lock
from quickscale_core.runtime import (
    BackupLockError,
    BackupLockReleaseError,
    BackupRestoreBlocked,
    restore_admin_uploaded_backup,
)
from quickscale_modules_backups._settings import build_policy_snapshot_from_settings
from quickscale_modules_backups.admin import BackupArtifactAdmin
from quickscale_modules_backups.models import BackupArtifact
from quickscale_modules_backups.services import prune_expired_backups

pytestmark = pytest.mark.django_db(transaction=True)


def _artifact_admin() -> BackupArtifactAdmin:
    return cast(BackupArtifactAdmin, django_admin.site._registry[BackupArtifact])


def _request(method: str = "post") -> Any:
    request = RequestFactory().generic(method, "/admin/")
    request.user = get_user_model().objects.create_superuser(
        username=f"admin-{method}",
        email="admin@example.com",
        password="pass",
    )
    return request


def _second_artifact(tmp_path: Path, user: Any) -> tuple[BackupArtifact, Path]:
    path = tmp_path / "second-backup.dump"
    path.write_bytes(b"second dump")
    artifact = BackupArtifact.objects.create(
        filename="second-backup.dump",
        local_path=str(path),
        checksum_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        size_bytes=path.stat().st_size,
        backup_format="pg_dump_custom",
        database_engine="django.db.backends.postgresql",
        database_name="test",
        metadata_json={},
        initiated_by=user,
    )
    return artifact, path


def _second_connection() -> Any:
    return psycopg2.connect(
        **_lock._postgresql_connection_parameters(connections["default"].settings_dict)
    )


def _alias_source_url() -> tuple[str, str, str]:
    settings = dict(connections["default"].settings_dict)
    host = str(settings.get("HOST") or "localhost")
    if host == "localhost":
        alternate_host = "127.0.0.1"
    elif host == "127.0.0.1":
        alternate_host = "localhost"
    else:
        alternate_host = host.upper() if host.upper() != host else host.lower()
    database_name = str(settings["NAME"])
    port = str(settings.get("PORT") or "5432")
    user = quote(str(settings.get("USER") or ""), safe="")
    password = quote(str(settings.get("PASSWORD") or ""), safe="")
    source_url = (
        f"postgresql://{user}:{password}@{alternate_host}:{port}/"
        f"{quote(database_name, safe='')}"
    )
    return alternate_host, port, source_url


def _mark_artifact_foreign_source(artifact: BackupArtifact) -> None:
    alternate_host, port, _source_url = _alias_source_url()
    artifact.metadata_json = {
        **artifact.metadata_json,
        "source_database_identity": {
            "engine": "django.db.backends.postgresql",
            "host": alternate_host,
            "port": port,
            "name": str(connections["default"].settings_dict["NAME"]),
        },
        "source_purge_history": [],
    }
    artifact.save(update_fields=["metadata_json", "updated_at"])


def _changelist_url() -> str:
    return reverse("admin:quickscale_backups_backupartifact_changelist")


def _bulk_delete_data(artifact: BackupArtifact) -> dict[str, Any]:
    return {
        "action": "delete_selected",
        "select_across": "0",
        "index": "0",
        "_selected_action": [str(artifact.pk)],
        "post": "yes",
    }


def _client(user: Any) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _table_count(connection: Any, table: str, artifact_id: int | None = None) -> int:
    with connection.cursor() as cursor:
        if artifact_id is None:
            cursor.execute(f"SELECT count(*) FROM {table}")  # noqa: S608 - fixed table
        else:
            cursor.execute(
                f"SELECT count(*) FROM {table} WHERE id = %s",  # noqa: S608
                (artifact_id,),
            )
        row = cursor.fetchone()
    return int(row[0]) if row else 0


def test_refused_batch_delete_changes_no_rows_or_files(
    backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
) -> None:
    second, second_path = _second_artifact(tmp_path, superuser)
    first_path = Path(backup_artifact.local_path)
    request = _request()

    def busy(*_args: Any, **_kwargs: Any) -> Any:
        raise BackupLockError("backup maintenance operation is already in progress")

    with patch(
        "quickscale_modules_backups._admin_artifact.catalog_maintenance_lease",
        busy,
    ):
        with pytest.raises(BackupLockError, match="already in progress"):
            _artifact_admin().delete_queryset(
                request,
                BackupArtifact.objects.filter(pk__in=[backup_artifact.pk, second.pk]),
            )

    assert (
        BackupArtifact.objects.filter(pk__in=[backup_artifact.pk, second.pk]).count()
        == 2
    )
    assert first_path.exists()
    assert second_path.exists()
    backup_artifact.refresh_from_db()
    second.refresh_from_db()
    assert backup_artifact.status == BackupArtifact.Status.READY
    assert second.status == BackupArtifact.Status.READY
    assert "storage_cleanup_pending" not in (backup_artifact.metadata_json or {})
    assert "storage_cleanup_pending" not in (second.metadata_json or {})


def test_refused_delete_model_changes_no_row_or_file(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)

    def busy(*_args: Any, **_kwargs: Any) -> Any:
        raise BackupLockError("backup maintenance operation is already in progress")

    with patch(
        "quickscale_modules_backups._admin_artifact.catalog_maintenance_lease",
        busy,
    ):
        with pytest.raises(BackupLockError, match="already in progress"):
            _artifact_admin().delete_model(_request(), backup_artifact)

    assert BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()
    assert local_path.exists()
    backup_artifact.refresh_from_db()
    assert backup_artifact.status == BackupArtifact.Status.READY
    assert "storage_cleanup_pending" not in (backup_artifact.metadata_json or {})


def test_delete_queryset_holds_the_boundary_through_row_deletion(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    request = _request()
    observed: list[tuple[bool, bool]] = []
    original = BackupArtifactAdmin._delete_artifact_files

    def tracking_cleanup(self: Any, artifact: BackupArtifact) -> None:
        observed.append(
            (
                bool(_lock._active_catalog_leases.get()),
                BackupArtifact.objects.filter(pk=artifact.pk).exists(),
            )
        )
        return original(self, artifact)

    with patch.object(BackupArtifactAdmin, "_delete_artifact_files", tracking_cleanup):
        _artifact_admin().delete_queryset(
            request,
            BackupArtifact.objects.filter(pk=backup_artifact.pk),
        )

    assert observed == [(True, True)]
    assert not BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()
    assert not local_path.exists()
    assert _lock._active_catalog_leases.get() == ()


def test_delete_model_holds_the_boundary_through_row_deletion(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    request = _request()
    observed: list[tuple[bool, bool]] = []
    original = BackupArtifactAdmin._delete_artifact_files

    def tracking_cleanup(self: Any, artifact: BackupArtifact) -> None:
        observed.append(
            (
                bool(_lock._active_catalog_leases.get()),
                BackupArtifact.objects.filter(pk=artifact.pk).exists(),
            )
        )
        return original(self, artifact)

    with patch.object(BackupArtifactAdmin, "_delete_artifact_files", tracking_cleanup):
        _artifact_admin().delete_model(request, backup_artifact)

    assert observed == [(True, True)]
    assert not BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()
    assert not local_path.exists()
    assert _lock._active_catalog_leases.get() == ()


def test_delete_view_holds_the_boundary_only_for_post() -> None:
    artifact_admin = _artifact_admin()
    post_request = _request("post")
    get_request = _request("get")
    observed: list[bool] = []

    def tracking_delete_view(
        self: Any, request: Any, object_id: Any, extra_context: Any = None
    ) -> Any:
        del self, object_id, extra_context
        observed.append(bool(_lock._active_catalog_leases.get()))
        return "deleted"

    with patch.object(django_admin.ModelAdmin, "delete_view", tracking_delete_view):
        assert artifact_admin.delete_view(post_request, "1") == "deleted"
        assert artifact_admin.delete_view(get_request, "1") == "deleted"

    assert observed == [True, False]
    assert _lock._active_catalog_leases.get() == ()


def test_busy_bulk_admin_post_leaves_files_rows_and_deletion_log_unchanged(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    def busy(*_args: Any, **_kwargs: Any) -> Any:
        raise BackupLockError("backup maintenance operation is already in progress")

    with patch(
        "quickscale_modules_backups._admin_artifact.catalog_maintenance_lease",
        busy,
    ):
        response = client.post(
            _changelist_url(),
            _bulk_delete_data(backup_artifact),
        )

    assert response.status_code == 302
    assert BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()
    assert local_path.exists()
    assert LogEntry.objects.count() == before_logs
    messages = [message.message for message in response.wsgi_request._messages]
    assert any("already in progress" in message for message in messages)


def test_bulk_admin_delete_cleanup_runs_under_the_held_boundary(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    artifact_id = backup_artifact.pk
    client = _client(superuser)
    key = _lock._lifecycle_advisory_lock_key(connections["default"].settings_dict)
    observed: dict[str, Any] = {}
    original = BackupArtifactAdmin._delete_artifact_files

    def tracking_cleanup(self: Any, artifact: BackupArtifact) -> None:
        observed["inside_lease"] = bool(_lock._active_catalog_leases.get())
        observed["file_present_at_cleanup"] = local_path.exists()
        second = _second_connection()
        try:
            observed["rows_visible_at_cleanup"] = _table_count(
                second,
                "quickscale_backups_backupartifact",
                artifact_id,
            )
            observed["deletions_visible_at_cleanup"] = _table_count(
                second,
                "django_admin_log",
            )
        finally:
            second.close()
        probe = _second_connection()
        probe.autocommit = True
        try:
            observed["lock_available_while_cleanup"] = _lock._try_advisory_lock(
                probe, key=key
            )
        finally:
            probe.close()
        return original(self, artifact)

    with patch.object(BackupArtifactAdmin, "_delete_artifact_files", tracking_cleanup):
        response = client.post(
            _changelist_url(),
            _bulk_delete_data(backup_artifact),
        )

    assert response.status_code == 302
    assert observed == {
        "inside_lease": True,
        "file_present_at_cleanup": True,
        "rows_visible_at_cleanup": 1,
        "deletions_visible_at_cleanup": 1,
        "lock_available_while_cleanup": False,
    }
    assert not BackupArtifact.objects.filter(pk=artifact_id).exists()
    assert not local_path.exists()
    assert LogEntry.objects.filter(action_flag=DELETION).count() == 1

    after = _second_connection()
    after.autocommit = True
    try:
        assert (
            _table_count(after, "quickscale_backups_backupartifact", artifact_id) == 0
        )
        assert _table_count(after, "django_admin_log") == 1
        assert _lock._try_advisory_lock(after, key=key) is True
    finally:
        after.close()


def test_admin_delete_routes_remain_available_in_the_serving_process(
    backup_artifact: BackupArtifact,
    superuser: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QS_SERVING_PROCESS", "1")
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)

    response = client.post(
        _changelist_url(),
        _bulk_delete_data(backup_artifact),
    )

    assert response.status_code == 302
    assert not BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()
    assert not local_path.exists()


def test_admin_restore_dispatch_busy_leaves_claim_fields_unchanged(
    admin_client: Client,
    backup_policy: Any,
    postgresql_backup_artifact: BackupArtifact,
) -> None:
    del backup_policy
    before = (
        postgresql_backup_artifact.status,
        postgresql_backup_artifact.restore_started_at,
        postgresql_backup_artifact.restore_error,
        postgresql_backup_artifact.updated_at,
    )

    def busy(*_args: Any, **_kwargs: Any) -> Any:
        raise BackupLockError("backup maintenance operation is already in progress")

    with (
        patch(
            "quickscale_modules_backups.services._get_manage_py",
            return_value="/tmp/manage.py",
        ),
        patch(
            "quickscale_core.dr_engine._lock.catalog_maintenance_lease",
            side_effect=busy,
        ),
        patch("quickscale_modules_backups.services.subprocess.Popen") as mocked_popen,
    ):
        response = admin_client.post(
            reverse("admin:quickscale_backups_backuppolicy_restore"),
            {
                "artifact_id": str(postgresql_backup_artifact.pk),
                "confirmation": postgresql_backup_artifact.filename,
                "operation": "restore",
            },
        )

    assert response.status_code == 200
    content = response.content.decode("utf-8")
    assert "Failed to initiate background restore" in content
    assert "already in progress" in content
    mocked_popen.assert_not_called()
    postgresql_backup_artifact.refresh_from_db()
    assert (
        postgresql_backup_artifact.status,
        postgresql_backup_artifact.restore_started_at,
        postgresql_backup_artifact.restore_error,
        postgresql_backup_artifact.updated_at,
    ) == before


def test_admin_upload_dispatch_busy_leaves_authoritative_file_unchanged(
    admin_client: Client,
    backup_policy: Any,
    postgresql_backup_artifact: BackupArtifact,
    postgresql_artifact_file: Path,
    local_backup_settings: Path,
) -> None:
    del backup_policy
    authoritative_path = local_backup_settings / postgresql_backup_artifact.filename
    before = (
        postgresql_backup_artifact.status,
        postgresql_backup_artifact.restore_started_at,
        postgresql_backup_artifact.restore_error,
        postgresql_backup_artifact.local_path,
        postgresql_backup_artifact.updated_at,
    )
    uploaded = SimpleUploadedFile(
        postgresql_backup_artifact.filename,
        postgresql_artifact_file.read_bytes(),
    )

    def busy(*_args: Any, **_kwargs: Any) -> Any:
        raise BackupLockError("backup maintenance operation is already in progress")

    with (
        patch(
            "quickscale_modules_backups.services._get_manage_py",
            return_value="/tmp/manage.py",
        ),
        patch(
            "quickscale_modules_backups.services."
            "_resolve_admin_uploaded_restore_artifact",
            return_value=postgresql_backup_artifact,
        ),
        patch(
            "quickscale_core.dr_engine._lock.catalog_maintenance_lease",
            side_effect=busy,
        ),
        patch("quickscale_modules_backups.services.subprocess.Popen") as mocked_popen,
    ):
        response = admin_client.post(
            reverse("admin:quickscale_backups_backuppolicy_restore"),
            {
                "source_mode": "uploaded_file",
                "confirmation": postgresql_backup_artifact.filename,
                "operation": "restore",
                "uploaded_file": uploaded,
            },
        )

    assert response.status_code == 200
    content = response.content.decode("utf-8")
    assert "Failed to initiate background restore" in content
    assert "already in progress" in content
    mocked_popen.assert_not_called()
    assert not authoritative_path.exists()
    postgresql_backup_artifact.refresh_from_db()
    assert (
        postgresql_backup_artifact.status,
        postgresql_backup_artifact.restore_started_at,
        postgresql_backup_artifact.restore_error,
        postgresql_backup_artifact.local_path,
        postgresql_backup_artifact.updated_at,
    ) == before


def test_mixed_bulk_delete_in_serving_process_refuses_foreign_without_credentials(
    backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    second, second_path = _second_artifact(tmp_path, superuser)
    _mark_artifact_foreign_source(second)
    monkeypatch.setenv("QS_SERVING_PROCESS", "1")
    monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
    first_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    response = client.post(
        _changelist_url(),
        {
            "action": "delete_selected",
            "select_across": "0",
            "index": "0",
            "_selected_action": [str(backup_artifact.pk), str(second.pk)],
            "post": "yes",
        },
    )

    assert response.status_code == 302
    _assert_artifact_untombstoned(backup_artifact, first_path)
    _assert_artifact_untombstoned(second, second_path)
    assert LogEntry.objects.count() == before_logs
    messages = [message.message for message in response.wsgi_request._messages]
    assert any("owned by another catalog" in message for message in messages)


def test_bulk_delete_freezes_the_admitted_selection(
    backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
) -> None:
    client = _client(superuser)
    concurrent_path = tmp_path / "concurrent-backup.dump"
    concurrent: dict[str, BackupArtifact] = {}

    def insert_then_delete(modeladmin: Any, request: Any, queryset: Any) -> Any:
        concurrent_path.write_bytes(b"concurrent dump")
        concurrent["artifact"] = BackupArtifact.objects.create(
            filename=concurrent_path.name,
            local_path=str(concurrent_path),
            checksum_sha256=hashlib.sha256(concurrent_path.read_bytes()).hexdigest(),
            size_bytes=concurrent_path.stat().st_size,
            backup_format="pg_dump_custom",
            database_engine="django.db.backends.postgresql",
            database_name="test",
            metadata_json={},
            initiated_by=superuser,
        )
        return django_delete_selected(modeladmin, request, queryset)

    with patch(
        "quickscale_modules_backups._admin_artifact._delete_selected",
        side_effect=insert_then_delete,
    ):
        response = client.post(
            _changelist_url(),
            {
                "action": "delete_selected",
                "select_across": "1",
                "index": "0",
                "_selected_action": [str(backup_artifact.pk)],
                "post": "yes",
            },
        )

    assert response.status_code == 302
    assert not BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()
    inserted = concurrent["artifact"]
    assert BackupArtifact.objects.filter(pk=inserted.pk).exists()
    assert concurrent_path.is_file()
    logs = LogEntry.objects.filter(action_flag=DELETION)
    assert logs.count() == 1
    assert logs.get().object_id == str(backup_artifact.pk)


def test_bulk_delete_drops_mutable_filter_predicates_after_admission(
    backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
) -> None:
    backup_artifact.status = BackupArtifact.Status.READY
    backup_artifact.save(update_fields=["status", "updated_at"])
    other, other_path = _second_artifact(tmp_path, superuser)
    other.status = BackupArtifact.Status.VALIDATED
    other.save(update_fields=["status", "updated_at"])
    initial_path = Path(backup_artifact.local_path)
    client = _client(superuser)

    def validate_then_delete(modeladmin: Any, request: Any, queryset: Any) -> Any:
        BackupArtifact.objects.filter(pk=backup_artifact.pk).update(
            status=BackupArtifact.Status.VALIDATED
        )
        return django_delete_selected(modeladmin, request, queryset)

    with patch(
        "quickscale_modules_backups._admin_artifact._delete_selected",
        side_effect=validate_then_delete,
    ):
        response = client.post(
            f"{_changelist_url()}?status__exact=ready",
            {
                "action": "delete_selected",
                "select_across": "1",
                "index": "0",
                "_selected_action": [str(backup_artifact.pk)],
                "post": "yes",
            },
        )

    assert response.status_code == 302
    assert not BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()
    assert not initial_path.exists()
    assert BackupArtifact.objects.filter(pk=other.pk).exists()
    assert other_path.exists()
    logs = LogEntry.objects.filter(action_flag=DELETION)
    assert logs.count() == 1
    assert logs.get().object_id == str(backup_artifact.pk)


def test_admin_upload_refuses_after_prune_removes_the_artifact_after_staging(
    admin_client: Client,
    backup_policy: Any,
    postgresql_backup_artifact: BackupArtifact,
    postgresql_artifact_file: Path,
    local_backup_settings: Path,
) -> None:
    from quickscale_modules_backups import services as backup_services

    del backup_policy
    authoritative_path = local_backup_settings / postgresql_backup_artifact.filename
    original_stage = backup_services._stage_admin_restore_upload
    original_resolve = backup_services._resolve_admin_uploaded_restore_artifact
    observed = {"resolver_held_lease": False}

    def stage_then_prune(
        uploaded_file: Any,
        *,
        staging_directory: Path,
    ) -> Any:
        staged = original_stage(uploaded_file, staging_directory=staging_directory)
        BackupArtifact.objects.filter(pk=postgresql_backup_artifact.pk).delete()
        return staged

    def checked_resolve(**kwargs: Any) -> Any:
        observed["resolver_held_lease"] = bool(_lock._active_catalog_leases.get())
        return original_resolve(**kwargs)

    uploaded = SimpleUploadedFile(
        postgresql_backup_artifact.filename,
        postgresql_artifact_file.read_bytes(),
    )
    with (
        patch(
            "quickscale_modules_backups.services._stage_admin_restore_upload",
            side_effect=stage_then_prune,
        ),
        patch(
            "quickscale_modules_backups.services."
            "_resolve_admin_uploaded_restore_artifact",
            side_effect=checked_resolve,
        ),
        patch("quickscale_modules_backups.services.subprocess.Popen") as mocked_popen,
    ):
        response = admin_client.post(
            reverse("admin:quickscale_backups_backuppolicy_restore"),
            {
                "source_mode": "uploaded_file",
                "confirmation": postgresql_backup_artifact.filename,
                "operation": "restore",
                "uploaded_file": uploaded,
            },
        )

    assert response.status_code == 200
    assert observed["resolver_held_lease"] is True
    content = response.content.decode("utf-8")
    assert "Failed to initiate background restore" in content
    assert "does not match any recorded authoritative backup artifact" in content
    mocked_popen.assert_not_called()
    assert not BackupArtifact.objects.filter(pk=postgresql_backup_artifact.pk).exists()
    assert not authoritative_path.exists()


def test_direct_admin_upload_revalidates_foreign_trust_under_source_lease(
    postgresql_backup_artifact: BackupArtifact,
    postgresql_artifact_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mark_artifact_foreign_source(postgresql_backup_artifact)
    _host, _port, source_url = _alias_source_url()
    monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", source_url)
    calls = 0
    lease_counts: list[int] = []

    def resolve(**_kwargs: Any) -> BackupArtifact:
        nonlocal calls
        calls += 1
        lease_counts.append(len(_lock._active_catalog_leases.get()))
        if calls == 1:
            return postgresql_backup_artifact
        raise BackupRestoreBlocked(
            "matching authoritative snapshot has been deleted or pruned"
        )

    with (
        patch(
            "quickscale_core.dr_engine._restore_admin."
            "_resolve_admin_uploaded_restore_artifact",
            side_effect=resolve,
        ),
        patch(
            "quickscale_core.dr_engine._restore._execute_restore_for_resolved_source"
        ) as execute,
    ):
        with pytest.raises(BackupRestoreBlocked, match="deleted or pruned"):
            restore_admin_uploaded_backup(
                SimpleUploadedFile(
                    postgresql_backup_artifact.filename,
                    postgresql_artifact_file.read_bytes(),
                ),
                confirmation=postgresql_backup_artifact.filename,
            )

    assert calls == 2
    assert lease_counts == [1, 2]
    execute.assert_not_called()
    before = BackupArtifact.objects.get(pk=postgresql_backup_artifact.pk)
    assert before.status == postgresql_backup_artifact.status
    assert before.local_path == postgresql_backup_artifact.local_path


def test_background_admin_upload_revalidates_foreign_trust_under_source_lease(
    admin_client: Client,
    backup_policy: Any,
    postgresql_backup_artifact: BackupArtifact,
    postgresql_artifact_file: Path,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del backup_policy
    artifact = postgresql_backup_artifact
    _mark_artifact_foreign_source(artifact)
    _host, _port, source_url = _alias_source_url()
    monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", source_url)
    authoritative_path = local_backup_settings / artifact.filename
    before = (
        artifact.status,
        artifact.restore_started_at,
        artifact.restore_error,
        artifact.local_path,
        artifact.updated_at,
    )
    calls = 0
    lease_counts: list[int] = []

    def resolve(**_kwargs: Any) -> BackupArtifact:
        nonlocal calls
        calls += 1
        lease_counts.append(len(_lock._active_catalog_leases.get()))
        if calls == 1:
            return artifact
        raise BackupRestoreBlocked(
            "matching authoritative snapshot has been deleted or pruned"
        )

    uploaded = SimpleUploadedFile(
        artifact.filename,
        postgresql_artifact_file.read_bytes(),
    )
    with (
        patch(
            "quickscale_modules_backups.services._get_manage_py",
            return_value="/tmp/manage.py",
        ),
        patch(
            "quickscale_modules_backups.services."
            "_resolve_admin_uploaded_restore_artifact",
            side_effect=resolve,
        ),
        patch("quickscale_modules_backups.services.subprocess.Popen") as mocked_popen,
    ):
        response = admin_client.post(
            reverse("admin:quickscale_backups_backuppolicy_restore"),
            {
                "source_mode": "uploaded_file",
                "confirmation": artifact.filename,
                "operation": "restore",
                "uploaded_file": uploaded,
            },
        )

    assert response.status_code == 200
    assert "deleted or pruned" in response.content.decode("utf-8")
    assert calls == 2
    assert lease_counts == [1, 2]
    mocked_popen.assert_not_called()
    assert not authoritative_path.exists()
    artifact.refresh_from_db()
    assert (
        artifact.status,
        artifact.restore_started_at,
        artifact.restore_error,
        artifact.local_path,
        artifact.updated_at,
    ) == before


def test_admin_restore_claim_conflict_after_validation_write_is_retryable(
    admin_client: Client,
    backup_policy: Any,
    postgresql_backup_artifact: BackupArtifact,
) -> None:
    del backup_policy
    artifact = postgresql_backup_artifact
    before_started_at = artifact.restore_started_at
    real_now = django_timezone.now()

    class _CompetingValidationTimezone:
        """Land one validation write between the claim read and its CAS update."""

        def __init__(self) -> None:
            self.fired = False

        def now(self) -> Any:
            if not self.fired:
                self.fired = True
                BackupArtifact.objects.filter(pk=artifact.pk).update(
                    status=BackupArtifact.Status.VALIDATED,
                    restore_error="concurrent validation",
                    validated_at=real_now,
                )
            return real_now

    competitor = _CompetingValidationTimezone()
    with (
        patch(
            "quickscale_modules_backups.services._get_manage_py",
            return_value="/tmp/manage.py",
        ),
        patch(
            "quickscale_modules_backups.services.django_timezone",
            competitor,
        ),
        patch("quickscale_modules_backups.services.subprocess.Popen") as mocked_popen,
    ):
        response = admin_client.post(
            reverse("admin:quickscale_backups_backuppolicy_restore"),
            {
                "artifact_id": str(artifact.pk),
                "confirmation": artifact.filename,
                "operation": "restore",
            },
        )

    assert competitor.fired
    assert response.status_code == 200
    content = response.content.decode("utf-8")
    assert "Failed to initiate background restore" in content
    assert "retry the restore" in content
    assert "currently being restored" not in content
    mocked_popen.assert_not_called()
    artifact.refresh_from_db()
    assert artifact.status == BackupArtifact.Status.VALIDATED
    assert artifact.restore_error == "concurrent validation"
    assert artifact.restore_started_at == before_started_at
    assert artifact.validated_at == real_now


def test_prepare_admin_uploaded_restore_revalidates_foreign_trust(
    postgresql_backup_artifact: BackupArtifact,
    postgresql_artifact_file: Path,
    local_backup_settings: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quickscale_modules_backups import services as backup_services

    artifact = postgresql_backup_artifact
    _mark_artifact_foreign_source(artifact)
    _host, _port, source_url = _alias_source_url()
    monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", source_url)
    before_local_path = artifact.local_path
    calls = 0
    lease_counts: list[int] = []

    def resolve(**_kwargs: Any) -> BackupArtifact:
        nonlocal calls
        calls += 1
        lease_counts.append(len(_lock._active_catalog_leases.get()))
        if calls == 1:
            return artifact
        raise BackupRestoreBlocked(
            "matching authoritative snapshot has been deleted or pruned"
        )

    with patch(
        "quickscale_modules_backups.services._resolve_admin_uploaded_restore_artifact",
        side_effect=resolve,
    ):
        with pytest.raises(BackupRestoreBlocked, match="deleted or pruned"):
            backup_services.prepare_admin_uploaded_restore_artifact(
                SimpleUploadedFile(
                    artifact.filename,
                    postgresql_artifact_file.read_bytes(),
                ),
                confirmation=artifact.filename,
            )

    assert calls == 2
    assert lease_counts == [1, 2]
    assert not (local_backup_settings / artifact.filename).exists()
    artifact.refresh_from_db()
    assert artifact.local_path == before_local_path


def test_delete_view_without_delete_permission_leaves_rows_untombstoned(
    backup_artifact: BackupArtifact,
    tmp_path: Path,
) -> None:
    from django.contrib.auth.models import Permission

    from quickscale_modules_backups.models import BackupSnapshot

    snapshot = BackupSnapshot.objects.create(
        snapshot_id="snap-permission-denied",
        authoritative_dump=backup_artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path / "snap-permission-denied"),
        child_descriptors_json={},
    )
    viewer = get_user_model().objects.create_user(
        username="delete-viewer",
        email="viewer@example.com",
        password="pass",
    )
    viewer.is_staff = True
    viewer.save(update_fields=["is_staff"])
    viewer.user_permissions.add(Permission.objects.get(codename="view_backupartifact"))
    client = Client()
    client.force_login(viewer)
    local_path = Path(backup_artifact.local_path)
    before_logs = LogEntry.objects.count()

    response = client.post(
        reverse(
            "admin:quickscale_backups_backupartifact_delete",
            args=[backup_artifact.pk],
        ),
        {"post": "yes"},
    )

    assert response.status_code == 403

    backup_artifact.refresh_from_db()
    snapshot.refresh_from_db()
    assert backup_artifact.status == BackupArtifact.Status.READY
    assert backup_artifact.deleted_at is None
    assert "storage_cleanup_pending" not in (backup_artifact.metadata_json or {})
    assert snapshot.status == BackupSnapshot.Status.READY
    assert local_path.exists()
    assert LogEntry.objects.count() == before_logs


def test_admin_delete_routes_refuse_an_enclosing_transaction(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    with transaction.atomic():
        bulk_response = client.post(
            _changelist_url(),
            _bulk_delete_data(backup_artifact),
        )
        single_response = client.post(
            reverse(
                "admin:quickscale_backups_backupartifact_delete",
                args=[backup_artifact.pk],
            ),
            {"post": "yes"},
        )

    assert bulk_response.status_code == 403
    assert single_response.status_code == 403
    assert BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()
    assert local_path.exists()
    assert LogEntry.objects.count() == before_logs


def _assert_artifact_untombstoned(artifact: BackupArtifact, path: Path) -> None:
    artifact.refresh_from_db()
    assert artifact.status == BackupArtifact.Status.READY
    assert artifact.deleted_at is None
    assert "storage_cleanup_pending" not in (artifact.metadata_json or {})
    assert path.exists()


def test_single_admin_delete_refuses_foreign_owned_artifact(
    backup_artifact: BackupArtifact,
    superuser: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mark_artifact_foreign_source(backup_artifact)
    _host, _port, source_url = _alias_source_url()
    monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", source_url)
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    response = client.post(
        reverse(
            "admin:quickscale_backups_backupartifact_delete",
            args=[backup_artifact.pk],
        ),
        {"post": "yes"},
    )

    assert response.status_code == 302
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs
    messages = [message.message for message in response.wsgi_request._messages]
    assert any("owned by another catalog" in message for message in messages)


def test_mixed_bulk_admin_delete_refuses_foreign_artifact_with_owner_lease_available(
    backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    second, second_path = _second_artifact(tmp_path, superuser)
    _mark_artifact_foreign_source(second)
    _host, _port, source_url = _alias_source_url()
    monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", source_url)
    first_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    response = client.post(
        _changelist_url(),
        {
            "action": "delete_selected",
            "select_across": "0",
            "index": "0",
            "_selected_action": [str(backup_artifact.pk), str(second.pk)],
            "post": "yes",
        },
    )

    assert response.status_code == 302
    _assert_artifact_untombstoned(backup_artifact, first_path)
    _assert_artifact_untombstoned(second, second_path)
    assert LogEntry.objects.count() == before_logs
    messages = [message.message for message in response.wsgi_request._messages]
    assert any("owned by another catalog" in message for message in messages)


def test_single_admin_delete_with_invalid_target_leaves_artifact_unchanged(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    response = client.post(
        reverse(
            "admin:quickscale_backups_backupartifact_delete",
            args=["not-a-backup-artifact"],
        ),
        {"post": "yes"},
    )

    # Django refuses the malformed target before the delete hooks (a
    # redirect for a missing object); the admitted artifact is untouched.
    assert response.status_code == 302
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs


def test_unconfirmed_admin_deletes_leave_rows_storage_and_audit_unchanged(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()
    delete_url = reverse(
        "admin:quickscale_backups_backupartifact_delete",
        args=[backup_artifact.pk],
    )

    get_response = client.get(delete_url)
    bulk_response = client.post(
        _changelist_url(),
        {
            "action": "delete_selected",
            "select_across": "0",
            "index": "0",
            "_selected_action": [str(backup_artifact.pk)],
        },
    )

    assert get_response.status_code == 200
    assert bulk_response.status_code == 200
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs


def test_bulk_admin_delete_without_delete_permission_leaves_artifact_unchanged(
    backup_artifact: BackupArtifact,
) -> None:
    from django.contrib.auth.models import Permission

    viewer = get_user_model().objects.create_user(
        username="bulk-delete-viewer",
        email="bulk-viewer@example.com",
        password="pass",
    )
    viewer.is_staff = True
    viewer.save(update_fields=["is_staff"])
    viewer.user_permissions.add(Permission.objects.get(codename="view_backupartifact"))
    client = Client()
    client.force_login(viewer)
    local_path = Path(backup_artifact.local_path)
    before_logs = LogEntry.objects.count()

    response = client.post(_changelist_url(), _bulk_delete_data(backup_artifact))

    assert response.status_code != 302
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs


def test_single_admin_delete_refused_by_protected_objects_leaves_no_tombstone(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    def protected_deleted_objects(
        self: Any, objs: Any, request: Any, using: Any = None
    ) -> Any:
        del self, objs, request, using
        return ([], {}, set(), ["protected linked object"])

    with patch.object(
        django_admin.ModelAdmin, "get_deleted_objects", protected_deleted_objects
    ):
        response = client.post(
            reverse(
                "admin:quickscale_backups_backupartifact_delete",
                args=[backup_artifact.pk],
            ),
            {"post": "yes"},
        )

    assert response.status_code == 200
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs


def test_single_admin_delete_refused_by_missing_permissions_leaves_no_tombstone(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    def perms_needed_deleted_objects(
        self: Any, objs: Any, request: Any, using: Any = None
    ) -> Any:
        del self, objs, request, using
        return ([], {}, {"backupartifact.delete_backupartifact"}, [])

    with patch.object(
        django_admin.ModelAdmin, "get_deleted_objects", perms_needed_deleted_objects
    ):
        response = client.post(
            reverse(
                "admin:quickscale_backups_backupartifact_delete",
                args=[backup_artifact.pk],
            ),
            {"post": "yes"},
        )

    assert response.status_code == 403
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs


def test_bulk_admin_delete_cleanup_failure_leaves_tombstone_for_prune_retry(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_deletions = LogEntry.objects.filter(action_flag=DELETION).count()

    def failing_cleanup(self: Any, artifact: BackupArtifact) -> None:
        del self, artifact
        raise OSError("simulated storage deletion failure")

    with patch.object(BackupArtifactAdmin, "_delete_artifact_files", failing_cleanup):
        with pytest.raises(OSError, match="simulated storage deletion failure"):
            client.post(_changelist_url(), _bulk_delete_data(backup_artifact))

    backup_artifact.refresh_from_db()
    assert backup_artifact.status == BackupArtifact.Status.DELETED
    assert backup_artifact.deleted_at is not None
    assert backup_artifact.metadata_json["storage_cleanup_pending"] is True
    assert local_path.exists()
    assert LogEntry.objects.filter(action_flag=DELETION).count() == before_deletions + 1

    deleted_count = prune_expired_backups(
        policy=build_policy_snapshot_from_settings(),
        now=django_timezone.now(),
    )

    assert deleted_count == 1
    assert not local_path.exists()
    backup_artifact.refresh_from_db()
    assert backup_artifact.metadata_json.get("storage_cleanup_pending") is not True


def _mark_artifact_history_without_identity(artifact: BackupArtifact) -> None:
    artifact.metadata_json = {"source_purge_history": []}
    artifact.save(update_fields=["metadata_json", "updated_at"])


def _mark_artifact_malformed_history_with_local_identity(
    artifact: BackupArtifact,
) -> None:
    settings = connections["default"].settings_dict
    artifact.metadata_json = {
        "source_database_identity": {
            "engine": str(settings.get("ENGINE") or ""),
            "host": str(settings.get("HOST") or "localhost"),
            "port": str(settings.get("PORT") or "5432"),
            "name": str(settings["NAME"]),
        },
        "source_purge_history": "malformed-history",
    }
    artifact.save(update_fields=["metadata_json", "updated_at"])


def test_single_admin_delete_refuses_history_without_identity_before_commit(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    _mark_artifact_history_without_identity(backup_artifact)
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    response = client.post(
        reverse(
            "admin:quickscale_backups_backupartifact_delete",
            args=[backup_artifact.pk],
        ),
        {"post": "yes"},
    )

    assert response.status_code == 302
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs
    messages = [message.message for message in response.wsgi_request._messages]
    assert any(
        "captured purge history without a source database identity" in message
        for message in messages
    )


def test_bulk_admin_delete_refuses_history_without_identity_before_commit(
    backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
) -> None:
    second, second_path = _second_artifact(tmp_path, superuser)
    _mark_artifact_history_without_identity(second)
    first_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    response = client.post(
        _changelist_url(),
        {
            "action": "delete_selected",
            "select_across": "0",
            "index": "0",
            "_selected_action": [str(backup_artifact.pk), str(second.pk)],
            "post": "yes",
        },
    )

    assert response.status_code == 302
    _assert_artifact_untombstoned(backup_artifact, first_path)
    _assert_artifact_untombstoned(second, second_path)
    assert LogEntry.objects.count() == before_logs
    messages = [message.message for message in response.wsgi_request._messages]
    assert any(
        "captured purge history without a source database identity" in message
        for message in messages
    )


def test_single_admin_delete_with_disallowed_to_field_leaves_artifact_unchanged(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    response = client.post(
        reverse(
            "admin:quickscale_backups_backupartifact_delete",
            args=[backup_artifact.pk],
        ),
        {"post": "yes", "_to_field": "filename"},
    )

    assert response.status_code == 400
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs


def test_admin_deletes_without_csrf_token_leave_artifact_unchanged(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    client = Client(enforce_csrf_checks=True)
    client.force_login(superuser)
    before_logs = LogEntry.objects.count()

    single_response = client.post(
        reverse(
            "admin:quickscale_backups_backupartifact_delete",
            args=[backup_artifact.pk],
        ),
        {"post": "yes"},
    )
    bulk_response = client.post(_changelist_url(), _bulk_delete_data(backup_artifact))

    assert single_response.status_code == 403
    assert bulk_response.status_code == 403
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs


def test_bulk_admin_delete_refused_by_protected_objects_leaves_no_tombstone(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    def protected_deleted_objects(
        self: Any, objs: Any, request: Any, using: Any = None
    ) -> Any:
        del self, objs, request, using
        return ([], {}, set(), ["protected linked object"])

    with patch.object(
        django_admin.ModelAdmin, "get_deleted_objects", protected_deleted_objects
    ):
        response = client.post(_changelist_url(), _bulk_delete_data(backup_artifact))

    assert response.status_code == 200
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs


def test_bulk_admin_delete_refused_by_missing_permissions_leaves_no_tombstone(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    def perms_needed_deleted_objects(
        self: Any, objs: Any, request: Any, using: Any = None
    ) -> Any:
        del self, objs, request, using
        return ([], {}, {"backupartifact.delete_backupartifact"}, [])

    with patch.object(
        django_admin.ModelAdmin, "get_deleted_objects", perms_needed_deleted_objects
    ):
        response = client.post(_changelist_url(), _bulk_delete_data(backup_artifact))

    assert response.status_code == 403
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs


def test_single_admin_delete_refuses_malformed_history_before_commit(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    _mark_artifact_malformed_history_with_local_identity(backup_artifact)
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    response = client.post(
        reverse(
            "admin:quickscale_backups_backupartifact_delete",
            args=[backup_artifact.pk],
        ),
        {"post": "yes"},
    )

    assert response.status_code == 302
    _assert_artifact_untombstoned(backup_artifact, local_path)
    assert LogEntry.objects.count() == before_logs
    messages = [message.message for message in response.wsgi_request._messages]
    assert any("malformed captured purge history" in message for message in messages)


def test_mixed_bulk_admin_delete_refuses_malformed_history_before_commit(
    backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
) -> None:
    second, second_path = _second_artifact(tmp_path, superuser)
    _mark_artifact_malformed_history_with_local_identity(second)
    first_path = Path(backup_artifact.local_path)
    client = _client(superuser)
    before_logs = LogEntry.objects.count()

    response = client.post(
        _changelist_url(),
        {
            "action": "delete_selected",
            "select_across": "0",
            "index": "0",
            "_selected_action": [str(backup_artifact.pk), str(second.pk)],
            "post": "yes",
        },
    )

    assert response.status_code == 302
    _assert_artifact_untombstoned(backup_artifact, first_path)
    _assert_artifact_untombstoned(second, second_path)
    assert LogEntry.objects.count() == before_logs
    messages = [message.message for message in response.wsgi_request._messages]
    assert any("malformed captured purge history" in message for message in messages)


def test_bulk_admin_delete_cleanup_failure_reports_pending_without_success(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    def failing_cleanup(self: Any, artifact: BackupArtifact) -> None:
        del self, artifact
        raise OSError("simulated storage deletion failure")

    client = Client(raise_request_exception=False)
    client.force_login(superuser)
    with patch.object(BackupArtifactAdmin, "_delete_artifact_files", failing_cleanup):
        response = client.post(_changelist_url(), _bulk_delete_data(backup_artifact))

    stored = list(response.wsgi_request._messages)
    texts = [str(message.message) for message in stored]
    assert django_messages.SUCCESS not in [message.level for message in stored]
    assert not any("deleted successfully" in text for text in texts)
    assert any("cleanup is pending" in text for text in texts)
    backup_artifact.refresh_from_db()
    assert backup_artifact.status == BackupArtifact.Status.DELETED
    assert backup_artifact.metadata_json["storage_cleanup_pending"] is True


def test_single_admin_delete_cleanup_failure_reports_pending_without_success(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    def failing_cleanup(self: Any, artifact: BackupArtifact) -> None:
        del self, artifact
        raise OSError("simulated storage deletion failure")

    client = Client(raise_request_exception=False)
    client.force_login(superuser)
    with patch.object(BackupArtifactAdmin, "_delete_artifact_files", failing_cleanup):
        response = client.post(
            reverse(
                "admin:quickscale_backups_backupartifact_delete",
                args=[backup_artifact.pk],
            ),
            {"post": "yes"},
        )

    stored = list(response.wsgi_request._messages)
    texts = [str(message.message) for message in stored]
    assert django_messages.SUCCESS not in [message.level for message in stored]
    assert not any("deleted successfully" in text for text in texts)
    assert any("cleanup is pending" in text for text in texts)
    backup_artifact.refresh_from_db()
    assert backup_artifact.status == BackupArtifact.Status.DELETED
    assert backup_artifact.metadata_json["storage_cleanup_pending"] is True


def test_bulk_admin_delete_success_message_follows_cleanup(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    client = _client(superuser)

    response = client.post(_changelist_url(), _bulk_delete_data(backup_artifact))

    assert response.status_code == 302
    stored = list(response.wsgi_request._messages)
    assert sum(message.level == django_messages.SUCCESS for message in stored) == 1
    assert not BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()


class _OutermostReleaseFailLease:
    """Lease stand-in whose outermost exit fails to release."""

    depth = 0

    def __enter__(self) -> object:
        type(self).depth += 1
        return object()

    def __exit__(self, *_args: Any) -> bool:
        type(self).depth -= 1
        if type(self).depth == 0:
            raise BackupLockReleaseError(
                "The lifecycle advisory lock could not be released after "
                "the operation completed: simulated release failure"
            )
        return False


def test_single_admin_delete_release_failure_preserves_completion(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    _OutermostReleaseFailLease.depth = 0
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)

    with patch(
        "quickscale_modules_backups._admin_artifact.catalog_maintenance_lease",
        _OutermostReleaseFailLease,
    ):
        response = client.post(
            reverse(
                "admin:quickscale_backups_backupartifact_delete",
                args=[backup_artifact.pk],
            ),
            {"post": "yes"},
        )

    assert response.status_code == 302
    assert not BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()
    assert not local_path.exists()
    assert LogEntry.objects.filter(action_flag=DELETION).count() >= 1
    stored = list(response.wsgi_request._messages)
    texts = [str(message.message) for message in stored]
    assert any("deleted successfully" in text for text in texts)
    assert any("could not be released" in text for text in texts)


def test_bulk_admin_delete_release_failure_preserves_completion(
    backup_artifact: BackupArtifact,
    superuser: Any,
) -> None:
    _OutermostReleaseFailLease.depth = 0
    local_path = Path(backup_artifact.local_path)
    client = _client(superuser)

    with patch(
        "quickscale_modules_backups._admin_artifact.catalog_maintenance_lease",
        _OutermostReleaseFailLease,
    ):
        response = client.post(_changelist_url(), _bulk_delete_data(backup_artifact))

    assert response.status_code in (200, 302)
    assert not BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()
    assert not local_path.exists()
    stored = list(response.wsgi_request._messages)
    texts = [str(message.message) for message in stored]
    assert any("deleted successfully" in text for text in texts)
    assert any("could not be released" in text for text in texts)


def _create_linked_snapshot(
    artifact: BackupArtifact,
    tmp_path: Path,
    snapshot_id: str,
) -> Any:
    from quickscale_modules_backups.models import BackupSnapshot

    return BackupSnapshot.objects.create(
        snapshot_id=snapshot_id,
        authoritative_dump=artifact,
        status=BackupSnapshot.Status.READY,
        source_environment="local",
        local_root_path=str(tmp_path / snapshot_id),
        child_descriptors_json={},
    )


def test_single_admin_delete_of_linked_snapshot_completes_without_pending_tombstone(
    backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
) -> None:
    from quickscale_modules_backups.models import BackupSnapshot
    from quickscale_modules_backups.persistence import (
        _BackupArtifactPersistenceProvider,
    )

    snapshot = _create_linked_snapshot(
        backup_artifact, tmp_path, "snap-linked-admin-delete"
    )
    since = django_timezone.now()
    client = _client(superuser)

    response = client.post(
        reverse(
            "admin:quickscale_backups_backupartifact_delete",
            args=[backup_artifact.pk],
        ),
        {"post": "yes"},
    )

    assert response.status_code == 302
    assert not BackupArtifact.objects.filter(pk=backup_artifact.pk).exists()
    snapshot.refresh_from_db()
    assert snapshot.status == BackupSnapshot.Status.DELETED
    assert snapshot.authoritative_dump is None
    provider = _BackupArtifactPersistenceProvider()
    assert provider.has_pending_tombstone(since=since) is False
    assert provider.has_pending_tombstone(since=None) is False


def test_single_admin_delete_of_linked_snapshot_cleanup_failure_stays_pending(
    backup_artifact: BackupArtifact,
    superuser: Any,
    tmp_path: Path,
) -> None:
    from quickscale_modules_backups.models import BackupSnapshot
    from quickscale_modules_backups.persistence import (
        _BackupArtifactPersistenceProvider,
    )

    def failing_cleanup(self: Any, artifact: BackupArtifact) -> None:
        del self, artifact
        raise OSError("simulated storage deletion failure")

    snapshot = _create_linked_snapshot(
        backup_artifact, tmp_path, "snap-linked-admin-delete-failure"
    )
    since = django_timezone.now()
    client = Client(raise_request_exception=False)
    client.force_login(superuser)
    with patch.object(BackupArtifactAdmin, "_delete_artifact_files", failing_cleanup):
        response = client.post(
            reverse(
                "admin:quickscale_backups_backupartifact_delete",
                args=[backup_artifact.pk],
            ),
            {"post": "yes"},
        )

    stored = list(response.wsgi_request._messages)
    texts = [str(message.message) for message in stored]
    assert any("cleanup is pending" in text for text in texts)
    snapshot.refresh_from_db()
    assert snapshot.status == BackupSnapshot.Status.DELETED
    assert snapshot.authoritative_dump_id == backup_artifact.pk
    provider = _BackupArtifactPersistenceProvider()
    assert provider.has_pending_tombstone(since=since) is True
