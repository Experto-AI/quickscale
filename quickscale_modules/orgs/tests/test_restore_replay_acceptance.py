"""Isolated backup → purge → restore/media-sync replay acceptance.

The organizations suite installs every first-party module plus the test-only
``tests.media_obligation_app``, so the restore preflight's plan discovers blog,
listings and a newly installed app's ``DELETE_FILE`` executors without a
hand-list.  An in-place database restore reads the target's database purge
history and re-applies every recorded purge inside the same lifecycle lease;
the media-sync path still refuses an unreconciled recovery point.  The file
journal is retired and the database history is the sole authority.

The acceptance is deliberately split into the refusal scenario, the
unavailable-history scenario, the in-place restore re-application, and the
account-data reversion that accompanies a replayed purge.  Each uses its own
temporary project, media root and backup directory, and the real organization
purge command with the suite's local default storage.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
import uuid
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator, cast
from unittest.mock import MagicMock, patch

import psycopg2
import pytest
from psycopg2 import sql
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connections, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.test import override_settings
from django.utils import timezone

from quickscale_core.dr_engine import _lock, _media, _purge_barrier
from quickscale_core.dr_engine._connection import ResolvedBackupConnection
from quickscale_core.dr_engine._report import build_backup_snapshot_report
from quickscale_core.dr_engine._restore import restore_backup_artifact
from quickscale_core.dr_engine.adapter import execute_database_restore
from quickscale_core.dr_engine.orchestration import create_backup
from quickscale_core.dr_engine.persistence import (
    get_authoritative_snapshot_for_artifact,
)
from quickscale_core.dr_engine.primitives import (
    BackupError,
    BackupPolicySnapshot,
    BackupStageError,
    ShellCommandRunner,
)
from quickscale_core.dr_engine.purge_barrier import format_purge_replay_plan
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked, RestoreResult
from quickscale_core.purge_authority import (
    PurgeHistoryRecord,
    _PURGE_HISTORY_SOURCES,
    registered_dump_excluded_tables,
    registered_purge_history_tables,
)
from quickscale_core.runtime import (
    BackupLockError,
    PurgeAuthorityError,
    lifecycle_lease,
    mark_safe_restore_detail,
)
from quickscale_modules_auth._anonymization import anonymize_account
from quickscale_modules_orgs._purge_history import (
    _PRESERVED_TABLE_MIGRATIONS,
    _PURGE_HISTORY_MIGRATIONS,
    REPLAY_PENDING_ORGANIZATION_ID,
    RESTORE_PROBE_APP,
    clear_organization_purge_replay_pending,
    mark_organization_purge_replay_pending,
    prepare_organization_purge_history_restore,
    read_organization_purge_history,
    reapply_organization_purges,
)
from quickscale_modules_orgs._reconciliation_clear import (
    clear_reconciled_replay_marker,
)
from quickscale_modules_orgs._restore_reconciliation import (
    current_attempt,
    read_attempts,
)
from quickscale_modules_orgs.checks import check_purge_history_reconciled
from quickscale_modules_orgs.models import (
    Organization,
    OrganizationPurgeHistory,
    OrganizationRestoreAttempt,
    OrganizationTombstone,
)
from tests.media_obligation_app.apps import (
    MEDIA_OBLIGATION_NAME,
    MEDIA_OBLIGATION_SEGMENT,
)

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _stub_archive_catalog_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """The placeholder artifact bytes are not a real custom archive."""
    monkeypatch.setattr(
        "quickscale_core.dr_engine._archive_catalog._archive_table_rows",
        lambda *args, **kwargs: (),
    )


_BLOG_OBLIGATION = "quickscale_blog:organization-media"
_LISTINGS_OBLIGATION = "quickscale_listings:organization-media"


def _local_storage(media_root: Path) -> dict[str, Any]:
    """Point Django's default storage at the disposable media root."""
    return {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": str(media_root)},
        }
    }


def _write_media(
    media_root: Path,
    organization_id: uuid.UUID,
    relative: str,
) -> Path:
    """Create one stored object under an organization's owner prefix."""
    path = media_root / "org" / organization_id.hex / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"media")
    return path


def _backup_policy(backup_directory: Path) -> BackupPolicySnapshot:
    """Return the local backup policy the acceptance capture runs under."""
    return BackupPolicySnapshot(
        retention_days=14,
        naming_prefix="db",
        target_mode="local",
        local_directory=str(backup_directory),
        remote_bucket_name="",
        remote_prefix="backups/private",
        remote_endpoint_url="",
        remote_region_name="",
        remote_access_key_id_env_var="",
        remote_secret_access_key_env_var="",
        automation_enabled=False,
        schedule="0 2 * * *",
    )


def _successful_dump_runner(
    command: list[str],
    *,
    env: dict[str, str] | None = None,
) -> None:
    """Write the dump bytes the capture expects without a live pg_dump."""
    del env
    Path(command[command.index("--file") + 1]).write_bytes(
        b"pg_dump_custom_isolated_acceptance"
    )


def _real_dump_runner(
    command: list[str],
    *,
    env: dict[str, str] | None = None,
) -> None:
    """Run the real pg_dump command so the capture stores a real archive."""
    subprocess.run(
        command,
        env={**os.environ, **(env or {})},
        check=True,
        capture_output=True,
    )


def _set_privileged_backup_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the capture's role check at the suite's PostgreSQL superuser.

    The orgs suite connects as the restricted runtime role, and capture refuses
    that role by design.  The integration harness provisions the ``postgres``
    superuser beside it with trust authentication, exactly as the backups
    module's restore drills assume.
    """
    settings_dict = connections["default"].settings_dict
    host = str(settings_dict.get("HOST") or "localhost")
    port = str(settings_dict.get("PORT") or "5432")
    database = str(settings_dict.get("NAME") or "")
    monkeypatch.setenv(
        "QS_BACKUPS_DB_URL",
        f"postgresql://postgres@{host}:{port}/{database}",
    )
    monkeypatch.delenv("QUICKSCALE_BACKUP_DATABASE_URL", raising=False)
    monkeypatch.delenv("QS_BACKUP_DATABASE_URL", raising=False)


def _connection_parameters() -> tuple[str, str]:
    """Return the suite's PostgreSQL host and port."""
    settings_dict = connections["default"].settings_dict
    return (
        str(settings_dict.get("HOST") or "localhost"),
        str(settings_dict.get("PORT") or "5432"),
    )


@contextmanager
def _source_database(*, owner: str = "postgres") -> Iterator[tuple[str, str]]:
    """Create and drop a scratch source database beside the suite's database."""
    host, port = _connection_parameters()
    database_name = f"qs_cross_source_{uuid.uuid4().hex[:12]}"
    admin = psycopg2.connect(
        host=host,
        port=port,
        user="postgres",
        dbname="postgres",
    )
    admin.autocommit = True
    try:
        with admin.cursor() as cursor:
            cursor.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(database_name), sql.Identifier(owner)
                )
            )
        yield database_name, f"postgresql://{owner}@{host}:{port}/{database_name}"
    finally:
        with admin.cursor() as cursor:
            cursor.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(database_name)
                )
            )
        admin.close()


def _source_database_identity(database_name: str) -> dict[str, str]:
    """Build the artifact identity a capture from the scratch source records."""
    settings_dict = connections["default"].settings_dict
    host, port = _connection_parameters()
    return {
        "engine": str(settings_dict.get("ENGINE") or ""),
        "host": host.lower(),
        "port": port,
        "name": database_name,
    }


def _seed_source_purge_history(
    database_name: str,
    record: object,
    artifact: object | None = None,
) -> None:
    """Write one organization purge-history row into the scratch source.

    When *artifact* is given, also seed the owning catalog's live backup
    point rows so cross-catalog admission can prove the point live in
    the source database.
    """
    from quickscale_modules_orgs.models import OrganizationPurgeHistory

    host, port = _connection_parameters()
    connection = psycopg2.connect(
        host=host,
        port=port,
        user="postgres",
        dbname=database_name,
    )
    connection.autocommit = True
    try:
        table_name = OrganizationPurgeHistory._meta.db_table
        with connection.cursor() as cursor:
            cursor.execute(
                sql.SQL(
                    "CREATE TABLE {} ("
                    "id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, "
                    "purge_id uuid NOT NULL UNIQUE, "
                    "organization_id uuid NOT NULL UNIQUE, "
                    "completed_at timestamptz NOT NULL)"
                ).format(sql.Identifier(table_name))
            )
            cursor.execute(
                sql.SQL(
                    "INSERT INTO {} (purge_id, organization_id, completed_at) "
                    "VALUES (%s, %s, %s)"
                ).format(sql.Identifier(table_name)),
                (
                    record.purge_id,  # type: ignore[attr-defined]
                    record.organization_id,  # type: ignore[attr-defined]
                    record.completed_at,  # type: ignore[attr-defined]
                ),
            )
            if artifact is not None:
                from quickscale_modules_backups.models import (
                    BackupArtifact,
                    BackupSnapshot,
                )

                snapshot = BackupSnapshot.objects.filter(
                    authoritative_dump=artifact
                ).first()
                cursor.execute(
                    sql.SQL(
                        "CREATE TABLE {} ("
                        "id bigint PRIMARY KEY, filename text NOT NULL, "
                        "checksum_sha256 text NOT NULL, status text NOT NULL, "
                        "deleted_at timestamptz)"
                    ).format(sql.Identifier(BackupArtifact._meta.db_table))
                )
                cursor.execute(
                    sql.SQL(
                        "CREATE TABLE {} ("
                        "id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, "
                        "snapshot_id text NOT NULL UNIQUE, status text NOT NULL, "
                        "authoritative_dump_id bigint)"
                    ).format(sql.Identifier(BackupSnapshot._meta.db_table))
                )
                cursor.execute(
                    sql.SQL(
                        "INSERT INTO {} (id, filename, checksum_sha256, status, deleted_at) "
                        "VALUES (%s, %s, %s, 'ready', NULL)"
                    ).format(sql.Identifier(BackupArtifact._meta.db_table)),
                    (
                        artifact.pk,  # type: ignore[attr-defined]
                        artifact.filename,  # type: ignore[attr-defined]
                        artifact.checksum_sha256,  # type: ignore[attr-defined]
                    ),
                )
                if snapshot is not None:
                    cursor.execute(
                        sql.SQL(
                            "INSERT INTO {} (snapshot_id, status, authoritative_dump_id) "
                            "VALUES (%s, 'ready', %s)"
                        ).format(sql.Identifier(BackupSnapshot._meta.db_table)),
                        (snapshot.snapshot_id, artifact.pk),  # type: ignore[attr-defined]
                    )
    finally:
        connection.close()


@contextmanager
def _isolated_environment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[Path, Path, Path]]:
    """Yield a disposable project BASE_DIR, media root and backup directory."""
    base_dir = tmp_path / "project"
    media_root = tmp_path / "media"
    backup_directory = tmp_path / "backups"
    for directory in (base_dir, media_root, backup_directory):
        directory.mkdir()
    _set_privileged_backup_url(monkeypatch)
    with override_settings(
        BASE_DIR=base_dir,
        MEDIA_ROOT=media_root,
        QS_BACKUPS_LOCAL_DIRECTORY=str(backup_directory),
        QS_BACKUPS_TARGET_MODE="local",
        STORAGES=_local_storage(media_root),
    ):
        yield base_dir, media_root, backup_directory


def _capture(
    backup_directory: Path,
    superuser: object,
    *,
    now: datetime,
    shell_runner: ShellCommandRunner = _successful_dump_runner,
) -> tuple[Any, Any]:
    """Capture a real local recovery point and return its artifact and snapshot."""
    artifact = create_backup(
        initiated_by=superuser,
        trigger="manual",
        policy=_backup_policy(backup_directory),
        shell_runner=cast(ShellCommandRunner, shell_runner),
        now=now,
    )
    snapshot = get_authoritative_snapshot_for_artifact(artifact)
    assert snapshot is not None
    return artifact, snapshot


def _purge(organization: Organization) -> None:
    """Run the real organization purge command for *organization*."""
    call_command(
        "quickscale_orgs_purge_organization",
        organization_id=str(organization.pk),
        confirm=str(organization.pk),
        stdout=StringIO(),
        stderr=StringIO(),
        verbosity=0,
    )


def _seed_organizations_and_media(
    media_root: Path,
) -> tuple[Organization, Organization, dict[str, Path], dict[str, Path]]:
    """Create the purged organization, an unrelated one, and their media."""
    organization = Organization.objects.create(
        name="Replay Acceptance A",
        slug="replay-acceptance-a",
    )
    unrelated = Organization.objects.create(
        name="Replay Acceptance B",
        slug="replay-acceptance-b",
    )
    organization_media = {
        "blog": _write_media(
            media_root,
            organization.pk,
            "blog/uploads/2026/11/a.png",
        ),
        "listings": _write_media(
            media_root,
            organization.pk,
            "listings/images/2026/11/a.png",
        ),
        "obligation": _write_media(
            media_root,
            organization.pk,
            f"{MEDIA_OBLIGATION_SEGMENT}/a.bin",
        ),
    }
    unrelated_media = {
        "blog": _write_media(
            media_root,
            unrelated.pk,
            "blog/uploads/2026/11/b.png",
        ),
        "listings": _write_media(
            media_root,
            unrelated.pk,
            "listings/images/2026/11/b.png",
        ),
        "obligation": _write_media(
            media_root,
            unrelated.pk,
            f"{MEDIA_OBLIGATION_SEGMENT}/b.bin",
        ),
    }
    return organization, unrelated, organization_media, unrelated_media


def test_guarded_restore_replays_a_pre_purge_capture_and_media_sync_refuses_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """The database restore re-applies the purge; media sync still refuses."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, organization_media, unrelated_media = (
            _seed_organizations_and_media(media_root)
        )
        capture_time = timezone.now()
        artifact, snapshot = _capture(backup_directory, superuser, now=capture_time)
        _purge(organization)

        assert not Organization.objects.filter(pk=organization.pk).exists()
        assert Organization.objects.filter(pk=unrelated.pk).exists()
        assert OrganizationTombstone.objects.filter(
            organization_id=organization.pk
        ).exists()
        assert all(not path.exists() for path in organization_media.values())
        assert all(path.exists() for path in unrelated_media.values())

        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=snapshot.created_at,
            replay_allowed=True,
        )
        assert decision.allowed
        assert [item.organization_id for item in decision.plan.organizations] == [
            organization.pk
        ]
        assert [record.organization_id for record in decision.replay_history] == [
            organization.pk
        ]
        plan_names = {item.name for item in decision.plan.organizations[0].obligations}
        assert {
            MEDIA_OBLIGATION_NAME,
            _BLOG_OBLIGATION,
            _LISTINGS_OBLIGATION,
        } <= plan_names
        rendered = format_purge_replay_plan(decision.plan)
        assert f"org/{organization.pk.hex}/" in rendered
        assert "Every organization outside the listed owner prefixes is excluded." in (
            rendered
        )

        runner = MagicMock()
        restored = restore_backup_artifact(
            artifact,
            confirmation=artifact.filename,
            dry_run=True,
            shell_runner=runner,
        )
        runner.assert_not_called()
        assert "purge_history_replay_planned" in {
            warning.code for warning in restored.warnings
        }

        with (
            patch(
                "quickscale_core.dr_engine._media._resolve_media_runtime"
            ) as resolve_runtime,
            patch("quickscale_core.dr_engine._media._copy_media_item") as copier,
            pytest.raises(BackupRestoreBlocked, match="preflight"),
        ):
            _media.sync_backup_snapshot_media(
                snapshot.snapshot_id,
                dry_run=True,
                target_runtime_settings={},
            )
        resolve_runtime.assert_not_called()
        copier.assert_not_called()

        second_capture_time = timezone.now() + timedelta(seconds=1)
        second_artifact, second_snapshot = _capture(
            backup_directory,
            superuser,
            now=second_capture_time,
        )
        after_purge = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=second_snapshot.created_at,
        )
        assert after_purge.allowed
        assert after_purge.plan.organizations == ()

        media_result = _media.sync_backup_snapshot_media(
            second_snapshot.snapshot_id,
            dry_run=True,
            target_runtime_settings={
                "QS_STORAGE_BACKEND": "local",
                "MEDIA_ROOT": str(media_root),
            },
        )
        assert media_result["status"] == "ready"
        assert media_result["copied_count"] == 0

        restored = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=second_snapshot.created_at,
        )
        assert restored.allowed
        assert second_snapshot.authoritative_dump_id == second_artifact.pk


def test_in_place_restore_reapplies_the_database_purge_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A pre-purge backup restored in place does not resurrect the organization."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, _, unrelated_media = _seed_organizations_and_media(
            media_root
        )
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)

        history = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        purge_id = history.purge_id
        completed_at = history.completed_at

        def simulate_restore(*_args: object, **_kwargs: object) -> RestoreResult:
            """Bring back the rows a pre-purge recovery point contains."""
            cast(Any, _kwargs["before_restore"])()
            OrganizationTombstone.objects.filter(
                organization_id=organization.pk
            ).delete()
            Organization.objects.create(
                pk=organization.pk,
                name="Restored replay acceptance A",
                slug="restored-replay-acceptance-a",
            )
            return RestoreResult(executed=True, dry_run=False, message="restored")

        with (
            patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=simulate_restore,
            ),
            patch(
                "quickscale_core.dr_engine._restore._connection"
                ".resolve_guarded_backup_connection",
                return_value=SimpleNamespace(
                    settings=dict(connections["default"].settings_dict)
                ),
            ),
            patch(
                "quickscale_core.dr_engine._restore._persist_restore_artifact_metadata",
                return_value=(),
            ),
        ):
            result = restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,
                allow_restore=True,
            )

        assert result.executed is True
        assert "purge_history_reapplied" in {
            warning.code for warning in result.warnings
        }
        assert not Organization.objects.filter(pk=organization.pk).exists()
        assert OrganizationTombstone.objects.filter(
            organization_id=organization.pk
        ).exists()
        restored_history = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        assert restored_history.purge_id == purge_id
        assert restored_history.completed_at == completed_at
        assert Organization.objects.filter(pk=unrelated.pk).exists()
        assert all(path.exists() for path in unrelated_media.values())


def test_in_place_restore_replays_the_purge_but_restores_backup_account_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A pre-anonymization capture restores the account while the purge replays.

    The account tables are dump-included and the purge-history table is
    dump-excluded, so a restore replaces the anonymized account with the
    backup's row and then re-applies the recorded organization purge. The
    simulated executor writes exactly the rows that asymmetry preserves.
    """
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, _, _ = _seed_organizations_and_media(media_root)
        user_model = get_user_model()
        subject = user_model.objects.create_user(
            username="restore-account-rowan",
            email="rowan.recoverable@example.com",
            password="RecoverablePass123!",
            first_name="Rowan",
            last_name="Recoverable",
        )
        subject.last_login = timezone.now() - timedelta(days=1)
        subject.save(update_fields=["last_login"])
        captured = {
            "username": subject.username,
            "email": subject.email,
            "first_name": subject.first_name,
            "last_name": subject.last_name,
            "is_active": subject.is_active,
            "password": subject.password,
            "last_login": subject.last_login,
        }
        preserved_tables = set(registered_purge_history_tables()) | set(
            registered_dump_excluded_tables()
        )
        assert OrganizationPurgeHistory._meta.db_table in preserved_tables
        assert user_model._meta.db_table not in preserved_tables

        artifact, snapshot = _capture(
            backup_directory,
            superuser,
            now=timezone.now(),
            shell_runner=_real_dump_runner,
        )
        archive_path = Path(snapshot.local_root_path) / "database" / artifact.filename
        listing = subprocess.run(
            ["pg_restore", "--list", str(archive_path)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        assert user_model._meta.db_table in listing
        assert OrganizationPurgeHistory._meta.db_table not in listing

        restored_target: dict[str, Any] = {}

        anonymize_account(
            subject,
            captured["email"],
            f"{captured['first_name']} {captured['last_name']}",
            captured["username"],
            email_verified=True,
        )
        subject.refresh_from_db()
        assert subject.email != captured["email"]
        assert subject.is_active is False

        _purge(organization)
        history = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        purge_id = history.purge_id
        completed_at = history.completed_at

        def archive_runner(
            command: list[str],
            *,
            env: dict[str, str] | None = None,
        ) -> None:
            """Run the emitted pg_restore against a disposable target.

            The command is the shipped engine's exact argv, rewritten only to
            point at the scratch target.  The account row is read back from that
            target, so an omitted table, a wrong archive, a table filter or a
            schema-only command fails here.
            """
            rewritten = list(command)
            forbidden_short = {"-t", "-T", "-s", "-n", "-a"}
            assert not any(
                flag in forbidden_short
                or flag.startswith(
                    ("--schema", "--table", "--exclude-table", "--data-only")
                )
                for flag in rewritten
            )
            local_archive = Path(rewritten[-1])
            assert hashlib.sha256(local_archive.read_bytes()).hexdigest() == (
                hashlib.sha256(archive_path.read_bytes()).hexdigest()
            )
            dbname_index = rewritten.index("--dbname")
            rewritten[dbname_index + 1] = scratch_database_name
            subprocess.run(
                rewritten,
                env={**os.environ, **(env or {})},
                check=True,
                capture_output=True,
            )
            with psycopg2.connect(scratch_database_url) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        sql.SQL(
                            "SELECT username, email, first_name, last_name, "
                            "is_active, password, last_login FROM {} WHERE id = %s"
                        ).format(sql.Identifier(user_model._meta.db_table)),
                        (subject.pk,),
                    )
                    archived_row = cursor.fetchone()
                    cursor.execute(
                        sql.SQL("SELECT id, name, slug FROM {} WHERE id = %s").format(
                            sql.Identifier(Organization._meta.db_table)
                        ),
                        (organization.pk,),
                    )
                    archived_organization = cursor.fetchone()
                    cursor.execute(
                        "SELECT to_regclass(%s)",
                        (OrganizationPurgeHistory._meta.db_table,),
                    )
                    assert cursor.fetchone() == (None,)
            assert archived_row is not None
            assert archived_organization is not None
            assert archived_organization[0] == organization.pk
            archived_account = dict(
                zip(
                    (
                        "username",
                        "email",
                        "first_name",
                        "last_name",
                        "is_active",
                        "password",
                        "last_login",
                    ),
                    archived_row,
                    strict=True,
                )
            )
            assert archived_account == captured
            restored_target["account"] = archived_account
            OrganizationTombstone.objects.filter(
                organization_id=organization.pk
            ).delete()
            Organization.objects.create(
                pk=archived_organization[0],
                name=archived_organization[1],
                slug=archived_organization[2],
            )
            user_model.objects.filter(pk=subject.pk).update(**archived_account)

        with _source_database(
            owner=str(connections["default"].settings_dict["USER"])
        ) as (scratch_database_name, scratch_database_url):
            with _patched_restore_target() as persist, caplog.at_level(logging.INFO):
                result = restore_backup_artifact(
                    artifact,
                    confirmation=artifact.filename,
                    allow_restore=True,
                    shell_runner=archive_runner,
                )

        archived_account = restored_target["account"]
        assert result.executed is True
        persist.assert_called_once()
        assert "purge_history_reapplied" in {
            warning.code for warning in result.warnings
        }
        assert not Organization.objects.filter(pk=organization.pk).exists()
        assert OrganizationTombstone.objects.filter(
            organization_id=organization.pk
        ).exists()
        restored_history = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        assert restored_history.purge_id == purge_id
        assert restored_history.completed_at == completed_at
        assert Organization.objects.filter(pk=unrelated.pk).exists()

        subject.refresh_from_db()
        for field, value in archived_account.items():
            assert getattr(subject, field) == value, field

        operator_output = "\n".join(
            [
                result.message,
                *(warning.message for warning in result.warnings),
                *(str(warning.details) for warning in result.warnings),
                caplog.text,
                _reconcile_command(),
            ]
        )
        for identifier in (
            captured["email"],
            captured["username"],
            f"{captured['first_name']} {captured['last_name']}",
        ):
            assert identifier not in operator_output


def test_failed_restore_report_redacts_subject_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """The persisted attempt detail and its report carry no subject values."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)

        def failing_runner(
            command: list[str],
            *,
            env: dict[str, str] | None = None,
        ) -> None:
            del command, env
            raise BackupError(
                "Command failed: pg_restore --single-transaction :: "
                "DETAIL: Key (username)=(rowan) already exists. "
                "Contact rowan@example.com. "
                'COPY quickscale_auth_user, line 1, column last_name: "Recoverable"'
            )

        with _patched_restore_target():
            with pytest.raises(BackupError) as caught:
                restore_backup_artifact(
                    artifact,
                    confirmation=artifact.filename,
                    allow_restore=True,
                    shell_runner=failing_runner,
                )

        assert "raw diagnostics are withheld" in str(caught.value)
        report = _reconcile_command()
        assert "Detail: Database restore failed for target" in report
        assert "raw diagnostics are withheld" in report
        assert "Key (username)" not in report
        assert "Command failed" not in report
        assert "rowan" not in report
        assert "Recoverable" not in report


def test_cross_database_restore_applies_the_source_purge_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A copy whose target lost the history row still reconciles the source purge."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, _, unrelated_media = _seed_organizations_and_media(
            media_root
        )
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)

        record = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        with _source_database() as (source_name, source_url):
            _seed_source_purge_history(source_name, record, artifact=artifact)

            # The target is a different database: it has neither the source's
            # history row nor a record of the purge.  The artifact was captured
            # before the purge, so only the source read can prove the purge.
            OrganizationPurgeHistory.objects.all().delete()
            assert OrganizationTombstone.objects.filter(
                organization_id=organization.pk
            ).exists()

            artifact.metadata_json = {
                **artifact.metadata_json,
                "source_database_identity": _source_database_identity(source_name),
                "source_purge_history": [],
            }
            artifact.save(update_fields=["metadata_json"])
            monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", source_url)

            def simulate_restore(*_args: object, **_kwargs: object) -> RestoreResult:
                """Bring back the rows the pre-purge recovery point contains."""
                cast(Any, _kwargs["before_restore"])()
                OrganizationTombstone.objects.filter(
                    organization_id=organization.pk
                ).delete()
                Organization.objects.create(
                    pk=organization.pk,
                    name="Restored cross-database copy",
                    slug="restored-cross-database-copy",
                )
                return RestoreResult(
                    executed=True,
                    dry_run=False,
                    message="restored",
                )

            with (
                patch(
                    "quickscale_core.dr_engine._restore"
                    "._core_execute_restore_for_resolved_source",
                    side_effect=simulate_restore,
                ),
                patch(
                    "quickscale_core.dr_engine._restore._connection"
                    ".resolve_guarded_backup_connection",
                    return_value=SimpleNamespace(
                        settings=dict(connections["default"].settings_dict)
                    ),
                ),
                patch(
                    "quickscale_core.dr_engine._restore"
                    "._persist_restore_artifact_metadata",
                    return_value=(),
                ),
            ):
                result = restore_backup_artifact(
                    artifact,
                    confirmation=artifact.filename,
                    allow_restore=True,
                )

        purge_warning = next(
            warning
            for warning in result.warnings
            if warning.code == "purge_history_reapplied"
        )
        assert "source database's purge history" in purge_warning.message
        assert not Organization.objects.filter(pk=organization.pk).exists()
        assert OrganizationTombstone.objects.filter(
            organization_id=organization.pk
        ).exists()
        restored_history = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        assert restored_history.purge_id == record.purge_id
        assert restored_history.completed_at == record.completed_at
        assert Organization.objects.filter(pk=unrelated.pk).exists()
        assert all(path.exists() for path in unrelated_media.values())


def test_restore_of_older_report_uses_every_retained_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A purge recorded only in the newer report survives the older restore.

    The target starts without the history row or live tombstone, and the source
    is acknowledged lost, so the newer retained report is the only proof of the
    purge.  Restoring the older report must still keep the organization absent.
    """
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, _, unrelated_media = _seed_organizations_and_media(
            media_root
        )
        older_artifact, older_snapshot = _capture(
            backup_directory,
            superuser,
            now=timezone.now(),
        )
        _purge(organization)
        record = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        newer_artifact, newer_snapshot = _capture(
            backup_directory,
            superuser,
            now=timezone.now() + timedelta(seconds=1),
        )

        # The target is empty of purge evidence: no history row, no tombstone.
        OrganizationPurgeHistory.objects.all().delete()
        OrganizationTombstone.objects.filter(organization_id=organization.pk).delete()

        lost_identity = _source_database_identity("lost_source_db")
        older_artifact.metadata_json = {
            **older_artifact.metadata_json,
            "source_database_identity": lost_identity,
            "source_purge_history": [],
        }
        older_artifact.save(update_fields=["metadata_json"])
        newer_capture = newer_artifact.metadata_json["source_purge_history"]
        assert any(
            entry["organization_id"] == str(organization.pk) for entry in newer_capture
        )
        newer_artifact.metadata_json = {
            **newer_artifact.metadata_json,
            "source_database_identity": lost_identity,
        }
        newer_artifact.save(update_fields=["metadata_json"])

        def simulate_restore(*_args: object, **_kwargs: object) -> RestoreResult:
            """Bring back the rows the pre-purge older recovery point contains."""
            cast(Any, _kwargs["before_restore"])()
            Organization.objects.create(
                pk=organization.pk,
                name="Restored retained-report copy",
                slug="restored-retained-report-copy",
            )
            return RestoreResult(executed=True, dry_run=False, message="restored")

        with (
            patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=simulate_restore,
            ),
            patch(
                "quickscale_core.dr_engine._restore._connection"
                ".resolve_guarded_backup_connection",
                return_value=SimpleNamespace(
                    settings=dict(connections["default"].settings_dict)
                ),
            ),
            patch(
                "quickscale_core.dr_engine._restore._persist_restore_artifact_metadata",
                return_value=(),
            ),
            patch(
                "quickscale_core.dr_engine._cross_database._read_source_purge_history"
            ) as source_reader,
        ):
            result = restore_backup_artifact(
                older_artifact,
                confirmation=older_artifact.filename,
                allow_restore=True,
                source_lost_confirmation="lost_source_db",
            )

        source_reader.assert_not_called()
        assert older_snapshot.created_at < record.completed_at
        purge_warning = next(
            warning
            for warning in result.warnings
            if warning.code == "purge_history_reapplied"
        )
        assert "retained backup reports" in purge_warning.message
        source_lost_warning = next(
            warning
            for warning in result.warnings
            if warning.code == "source_lost_purges_not_reapplied"
        )
        assert source_lost_warning.details["window_basis"] == "newest_retained_capture"
        assert (
            source_lost_warning.details["window_start"]
            == newer_artifact.metadata_json["created_at"]
        )
        assert (
            source_lost_warning.details["retained_report"] == newer_snapshot.snapshot_id
        )
        assert not Organization.objects.filter(pk=organization.pk).exists()
        assert OrganizationTombstone.objects.filter(
            organization_id=organization.pk
        ).exists()
        restored_history = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        assert restored_history.purge_id == record.purge_id
        assert restored_history.completed_at == record.completed_at
        assert Organization.objects.filter(pk=unrelated.pk).exists()
        assert all(path.exists() for path in unrelated_media.values())


def test_empty_catalog_restore_names_the_restored_capture_window(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A replacement target with no catalog restores at the documented limit.

    The purge completed after the only capture and no retained report records
    it, so the restore cannot re-apply it.  The warning and the durable record
    must name the restored capture as the start of that unrecoverable window.
    """
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, _, unrelated_media = _seed_organizations_and_media(
            media_root
        )
        artifact, snapshot = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)

        # A replacement target has neither the purge evidence nor a retained
        # catalog entry that records it.
        OrganizationPurgeHistory.objects.all().delete()
        OrganizationTombstone.objects.filter(organization_id=organization.pk).delete()

        lost_identity = _source_database_identity("lost_source_db")
        artifact.metadata_json = {
            **artifact.metadata_json,
            "source_database_identity": lost_identity,
            "source_purge_history": [],
        }
        artifact.save(update_fields=["metadata_json"])

        def simulate_restore(*_args: object, **_kwargs: object) -> RestoreResult:
            """Bring back the rows the pre-purge recovery point contains."""
            cast(Any, _kwargs["before_restore"])()
            Organization.objects.create(
                pk=organization.pk,
                name="Restored without a catalog",
                slug="restored-without-a-catalog",
            )
            return RestoreResult(executed=True, dry_run=False, message="restored")

        persist = MagicMock(return_value=())
        with (
            patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=simulate_restore,
            ),
            patch(
                "quickscale_core.dr_engine._restore._connection"
                ".resolve_guarded_backup_connection",
                return_value=SimpleNamespace(
                    settings=dict(connections["default"].settings_dict)
                ),
            ),
            patch(
                "quickscale_core.dr_engine._restore._persist_restore_artifact_metadata",
                persist,
            ),
            patch(
                "quickscale_core.dr_engine._restore._report"
                ".collect_retained_report_metadata",
                return_value=(),
            ),
        ):
            result = restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,
                allow_restore=True,
                source_lost_confirmation="lost_source_db",
            )

        expected_window_start = artifact.metadata_json["created_at"]
        source_lost_warning = next(
            warning
            for warning in result.warnings
            if warning.code == "source_lost_purges_not_reapplied"
        )
        assert source_lost_warning.details["window_basis"] == "restored_capture"
        assert source_lost_warning.details["window_start"] == expected_window_start
        assert "restored capture" in source_lost_warning.message
        record = persist.call_args.kwargs["metadata_updates"][
            "source_lost_acknowledgement"
        ]
        assert record["window_basis"] == "restored_capture"
        assert record["window_start"] == expected_window_start
        assert record["newest_retained_capture"] is None
        # The verified limit: no retained evidence re-applies the later purge.
        assert Organization.objects.filter(pk=organization.pk).exists()
        assert Organization.objects.filter(pk=unrelated.pk).exists()
        assert all(path.exists() for path in unrelated_media.values())


def test_reapplication_keeps_history_an_archive_omitted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """The restore writes the pre-restore row back when the archive dropped it."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)

        record = read_organization_purge_history()[0]
        OrganizationPurgeHistory.objects.all().delete()
        OrganizationTombstone.objects.filter(organization_id=organization.pk).delete()

        reapply_organization_purges((record,))

        assert not Organization.objects.filter(pk=organization.pk).exists()
        restored = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        assert restored.purge_id == record.purge_id
        assert restored.completed_at == record.completed_at
        assert OrganizationTombstone.objects.filter(
            organization_id=organization.pk
        ).exists()


def test_restore_refuses_when_the_database_purge_history_is_unreadable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """An unreadable history refuses before any destructive primitive."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)

        runner = MagicMock()
        with patch.object(
            OrganizationPurgeHistory.objects,
            "values_list",
            side_effect=RuntimeError("history unavailable"),
        ):
            with pytest.raises(
                BackupRestoreBlocked,
                match="Could not read the organization database purge history",
            ):
                restore_backup_artifact(
                    artifact,
                    confirmation=artifact.filename,
                    dry_run=True,
                    shell_runner=runner,
                )
        runner.assert_not_called()


def test_unavailable_history_refuses_before_any_replay_or_copy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A live tombstone with no database history refuses both recovery paths."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        capture_time = timezone.now()
        artifact, snapshot = _capture(backup_directory, superuser, now=capture_time)
        _purge(organization)
        restored = _write_media(
            media_root,
            organization.pk,
            "blog/uploads/would-be-replayed.png",
        )
        OrganizationPurgeHistory.objects.all().delete()

        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=snapshot.created_at,
        )
        assert not decision.allowed
        assert decision.plan.missing_organization_ids == (organization.pk,)
        assert any(
            "no durable purge-history row" in issue
            for issue in decision.blocking_issues
        )

        with pytest.raises(
            BackupRestoreBlocked,
            match="no durable purge-history row",
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,
                dry_run=True,
                shell_runner=MagicMock(),
            )

        with (
            patch("quickscale_core.dr_engine._media._copy_media_item") as copier,
            pytest.raises(
                BackupRestoreBlocked,
                match="no durable purge-history row",
            ),
        ):
            _media.sync_backup_snapshot_media(
                snapshot.snapshot_id,
                dry_run=True,
                target_runtime_settings={},
            )
        copier.assert_not_called()

        assert restored.exists()


def test_preserved_history_table_is_reconciled_with_an_older_archive() -> None:
    """A preserved table is recorded as applied before the forward migration."""
    from django.db.migrations.recorder import MigrationRecorder

    app_label, migration_name = _PURGE_HISTORY_MIGRATIONS[0]
    recorder = MigrationRecorder.Migration.objects
    recorder.filter(app=app_label, name=migration_name).delete()

    prepare_organization_purge_history_restore()

    assert recorder.filter(app=app_label, name=migration_name).exists()
    # Idempotent: a normal restore finds the row already there.
    prepare_organization_purge_history_restore()
    assert recorder.filter(app=app_label, name=migration_name).count() == 1


def _migration_touches_model(source: str, model_name: str) -> bool:
    """Return whether migration *operations* reference one model.

    Django's writer emits AddField/AlterField with the lowercase model name, so
    the check is case-insensitive.  The dependency chain is excluded: every
    later migration names its predecessor, and a migration that depends on a
    preserved-table migration without changing that table must not join the
    reconciliation list.  An operation that builds the model name dynamically
    is outside this bounded guard; the reconciliation list's comment requires
    the author to add such a migration deliberately.
    """
    _, separator, operations = source.partition("operations =")
    operation_source = operations if separator else source
    return model_name.lower() in operation_source.lower()


def _migration_sources() -> dict[str, str]:
    """Return every orgs migration source by stem."""
    import quickscale_modules_orgs

    migrations_directory = (
        Path(quickscale_modules_orgs.__file__).resolve().parent / "migrations"
    )
    return {
        path.stem: path.read_text(encoding="utf-8")
        for path in migrations_directory.glob("0*.py")
    }


def _preserved_table_models() -> dict[str, str]:
    """Map every registered preserved table to its model's lowercase name."""
    registered = set(registered_purge_history_tables()) | set(
        registered_dump_excluded_tables()
    )
    models = {
        model._meta.db_table: model._meta.model_name
        for model in apps.get_models()
        if model._meta.db_table in registered
    }
    assert set(models) == registered
    return models


def _unreconciled_preserved_migrations(
    sources: dict[str, str],
) -> dict[str, tuple[str, ...]]:
    """Return the migrations that disagree with each preserved table's hand list."""
    unreconciled: dict[str, tuple[str, ...]] = {}
    for table, model_name in _preserved_table_models().items():
        declared = {
            name for _app_label, name in _PRESERVED_TABLE_MIGRATIONS.get(table, ())
        }
        touching = {
            name
            for name, source in sources.items()
            if _migration_touches_model(source, model_name)
        }
        if touching != declared:
            unreconciled[table] = tuple(sorted(touching ^ declared))
    return unreconciled


def test_preserved_table_migration_scan_covers_every_registered_model() -> None:
    """Every preserved table declares exactly the migrations that touch its model.

    The scan is a list-membership guard.  It does not prove the preparer's
    two-way rule is column-aware for a future altering migration; that
    migration needs the column predicate its entry's comment requires.
    """
    assert set(_PRESERVED_TABLE_MIGRATIONS) == set(_preserved_table_models())
    assert _unreconciled_preserved_migrations(_migration_sources()) == {}


def test_preserved_table_migration_scan_fails_a_synthetic_restore_attempt_change() -> (
    None
):
    """A migration altering OrganizationRestoreAttempt without a rule fails."""
    sources = _migration_sources()
    sources["0006_organizationrestoreattempt_synthetic"] = (
        "operations = [\n"
        "    migrations.AddField(\n"
        "        model_name='organizationrestoreattempt',\n"
        "        name='synthetic',\n"
        "        field=models.TextField(default=''),\n"
        "    ),\n"
        "]"
    )
    assert _unreconciled_preserved_migrations(sources) == {
        OrganizationRestoreAttempt._meta.db_table: (
            "0006_organizationrestoreattempt_synthetic",
        )
    }


def test_migration_scan_detects_lowercase_model_names() -> None:
    """Django's writer uses the lowercase model name in field operations."""
    assert _migration_touches_model(
        "operations = [migrations.AddField(model_name='organizationpurgehistory', "
        "name='x')]",
        "organizationpurgehistory",
    )
    assert not _migration_touches_model(
        "operations = [migrations.AddField(model_name='post', name='x')]",
        "organizationpurgehistory",
    )
    assert not _migration_touches_model(
        "dependencies = [('quickscale_orgs', "
        "'0004_organizationpurgehistory_replay_pending')]\n"
        "operations = [migrations.CreateModel("
        "name='OrganizationRestoreAttempt')]",
        "organizationpurgehistory",
    )


def test_migrate_skips_a_preserved_history_table_after_reconciliation() -> None:
    """A missing recorder row no longer makes migrate recreate the table."""
    from django.db.migrations.recorder import MigrationRecorder

    app_label, migration_name = _PURGE_HISTORY_MIGRATIONS[0]
    recorder = MigrationRecorder.Migration.objects
    recorder.filter(app=app_label, name=migration_name).delete()

    prepare_organization_purge_history_restore()
    call_command(
        "migrate",
        app_label,
        verbosity=0,
        stdout=StringIO(),
        stderr=StringIO(),
    )

    assert recorder.filter(app=app_label, name=migration_name).exists()


@pytest.mark.django_db(transaction=True)
def test_interrupted_restore_marker_blocks_the_check_until_a_retry_clears_it() -> None:
    """A crash after pg_restore leaves a deploy-blocking marker a retry clears."""
    from quickscale_core.purge_authority import PurgeHistoryRecord
    from quickscale_modules_orgs._purge_history import (
        clear_organization_purge_replay_pending,
        mark_organization_purge_replay_pending,
        reapply_organization_purges,
    )
    from quickscale_modules_orgs.checks import check_purge_history_reconciled

    record = PurgeHistoryRecord(
        table_name=OrganizationPurgeHistory._meta.db_table,
        organization_id=uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=timezone.now(),
    )

    # The restore wrote its durable marker and then stopped before re-applying.
    mark_organization_purge_replay_pending((record,))
    pending_messages = check_purge_history_reconciled(app_configs=None)

    assert [message.id for message in pending_messages] == ["quickscale_orgs.E005"]

    # A retry re-applies the known purge and clears the marker.
    reapply_organization_purges((record,))
    clear_organization_purge_replay_pending()

    assert check_purge_history_reconciled(app_configs=None) == []


# ---------------------------------------------------------------------------
# Interrupted restore outcomes
#
# A restore writes its replay-pending marker immediately before `pg_restore`.
# These tests establish the durable evidence each failure outcome leaves: what
# a rolled-back attempt, a committed-but-acknowledgement-lost attempt and a
# committed-but-unreplayed attempt share, and what still blocks a deploy.
# ---------------------------------------------------------------------------


def _pending_organization_ids() -> tuple[uuid.UUID, ...]:
    """Return every organization UUID whose replay-pending flag is set."""
    return tuple(
        OrganizationPurgeHistory.objects.filter(replay_pending=True)
        .order_by("organization_id")
        .values_list("organization_id", flat=True)
    )


def _restore_check_ids() -> tuple[str, ...]:
    """Return the ids of the orgs checks that currently fail."""
    return tuple(
        message.id for message in check_purge_history_reconciled(app_configs=None)
    )


@pytest.fixture(autouse=True)
def _clean_restore_probe_rows() -> Iterator[None]:
    """Remove a test's commit probe, which the migration recorder preserves."""
    yield
    MigrationRecorder.Migration.objects.filter(app=RESTORE_PROBE_APP).delete()


def _suite_connection() -> SimpleNamespace:
    """Return the guarded connection the patched restore and leases resolve."""
    return SimpleNamespace(settings=dict(connections["default"].settings_dict))


@contextmanager
def _patched_restore_target() -> Iterator[Any]:
    """Bind the restore to the suite database and capture metadata writes."""
    persist = MagicMock(return_value=())
    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "quickscale_core.dr_engine._restore._connection"
                ".resolve_guarded_backup_connection",
                return_value=_suite_connection(),
            )
        )
        stack.enter_context(
            patch(
                "quickscale_core.dr_engine._restore._persist_restore_artifact_metadata",
                persist,
            )
        )
        yield persist


def _probe_rows() -> tuple[str, ...]:
    """Return every restore commit probe in the migration recorder."""
    return tuple(
        MigrationRecorder.Migration.objects.filter(app=RESTORE_PROBE_APP)
        .order_by("name")
        .values_list("name", flat=True)
    )


@pytest.mark.parametrize(
    "failure", [None, "before", "during", "competitor", "before-marker"]
)
def test_restore_finalizes_only_in_its_live_lease_transaction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
    failure: str | None,
) -> None:
    """A terminated session cannot commit either the marker or attempt change."""
    opened: list[Any] = []
    opener = _lock._open_lifecycle_connection
    verified_transaction = _lock._PostgreSQLLease.verified_transaction
    verifying_clear = False

    def open_session(target: Any) -> Any:
        db = opener(target)
        opened.append(db)
        return db

    def terminate_original() -> None:
        with connections["default"].cursor() as cursor:
            cursor.execute(
                "SELECT pg_terminate_backend(%s, 5000)", [opened[0].get_backend_pid()]
            )
            assert cursor.fetchone() == (True,)

    @contextmanager
    def kill_before_commit(lease: Any) -> Iterator[Any]:
        with verified_transaction(lease) as cursor:
            yield cursor
            if not verifying_clear:
                return
            # Both writes have executed but are still invisible to Django.
            assert cursor.connection is opened[0]
            for model in (OrganizationPurgeHistory, OrganizationRestoreAttempt):
                cursor.execute(
                    sql.SQL("SELECT count(*) FROM {}").format(
                        sql.Identifier(model._meta.db_table)
                    )
                )
                assert cursor.fetchone() == (0,)
                assert model.objects.count() == 1
            terminate_original()

    with _isolated_environment(tmp_path, monkeypatch) as (base_dir, _, backup_dir):
        artifact, _ = _capture(backup_dir, superuser, now=timezone.now())
        monkeypatch.setattr(_lock, "_open_lifecycle_connection", open_session)
        if failure == "during":
            monkeypatch.setattr(
                _lock._PostgreSQLLease, "verified_transaction", kill_before_commit
            )
        expected: list[Any] = []
        with ExitStack() as stack, _patched_restore_target() as persist:

            def simulate_restore(*_args: Any, **kwargs: Any) -> RestoreResult:
                nonlocal verifying_clear
                if failure != "before-marker":
                    kwargs["before_restore"]()
                if failure in {"before", "competitor", "before-marker"}:
                    terminate_original()
                if failure in {"competitor", "before-marker"}:
                    stack.enter_context(
                        lifecycle_lease(
                            base_dir,
                            connections["default"].settings_dict,
                            resolved_connection=_suite_connection(),
                        )
                    )
                    OrganizationRestoreAttempt.objects.create(
                        attempt_id=uuid.uuid4(),
                        started_at=timezone.now(),
                        outcome="started",
                    )
                    mark_organization_purge_replay_pending(())
                expected.extend(
                    (
                        read_attempts(),
                        OrganizationPurgeHistory.objects.get().completed_at,
                    )
                )
                assert _restore_check_ids() == ("quickscale_orgs.E005",)
                if failure == "before-marker":
                    kwargs["before_restore"]()
                verifying_clear = True
                return RestoreResult(executed=True, dry_run=False, message="restored")

            stack.enter_context(
                patch(
                    "quickscale_core.dr_engine._restore._core_execute_restore_for_resolved_source",
                    side_effect=simulate_restore,
                )
            )
            if failure is not None:
                stack.enter_context(
                    pytest.raises(BackupError, match="lease transaction failed")
                )
            restore_backup_artifact(
                artifact, confirmation=artifact.filename, allow_restore=True
            )

        if failure is None:
            assert _restore_check_ids() == ()
            assert read_attempts() == ()
            persist.assert_called_once()
        else:
            assert _restore_check_ids() == ("quickscale_orgs.E005",)
            assert read_attempts() == expected[0]
            assert OrganizationPurgeHistory.objects.get().completed_at == expected[1]
            persist.assert_not_called()


def _probe_archive_tables() -> frozenset[str] | None:
    """Return the schema-qualified recorder relation the suite resolves."""
    with connections["default"].cursor() as cursor:
        cursor.execute(
            "SELECT n.nspname || '.' || c.relname "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.oid = to_regclass('django_migrations')"
        )
        row = cursor.fetchone()
    return frozenset({row[0]}) if row is not None else None


def test_restore_rejects_legacy_hooks_before_recording_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, superuser: object
) -> None:
    """A mismatched embedded module cannot leave an unstarted restore wedged."""
    with _isolated_environment(tmp_path, monkeypatch) as (_, _, backup_dir):
        artifact, _ = _capture(backup_dir, superuser, now=timezone.now())
        table = OrganizationPurgeHistory._meta.db_table
        monkeypatch.setitem(
            _PURGE_HISTORY_SOURCES,
            table,
            replace(
                _PURGE_HISTORY_SOURCES[table], clear_on_lease=None, mark_on_lease=None
            ),
        )
        runner = MagicMock()
        with (
            _patched_restore_target(),
            pytest.raises(BackupError, match="update the embedded module first"),
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,
                allow_restore=True,
                shell_runner=runner,
            )
        runner.assert_not_called()
        assert read_attempts() == ()
        assert _probe_rows() == ()
        assert not OrganizationPurgeHistory.objects.exists()


def _run_failed_restore_with_probe(
    artifact: Any,
    *,
    commit: bool = False,
    supported: bool = True,
    failure: str = "Command failed: pg_restore (exit 1); raw diagnostics are withheld.",
) -> None:
    """Run a real restore that fails at the runner and leaves its probe."""
    MigrationRecorder.Migration.objects.filter(app=RESTORE_PROBE_APP).delete()
    archive_tables = _probe_archive_tables() if supported else None

    def failing_runner(
        command: list[str],
        *,
        env: dict[str, str] | None = None,
    ) -> None:
        del command, env
        if commit:
            # A committed --single-transaction restore replaces the migration
            # recorder table, which removes the attempt's probe row.
            MigrationRecorder.Migration.objects.filter(
                app=RESTORE_PROBE_APP,
            ).delete()
        raise BackupStageError(failure)

    with patch(
        "quickscale_core.dr_engine._primitives._archive_table_names",
        return_value=archive_tables,
    ):
        with _patched_restore_target() as persist:
            with pytest.raises(BackupError, match="Command failed: pg_restore"):
                restore_backup_artifact(
                    artifact,
                    confirmation=artifact.filename,
                    allow_restore=True,
                    shell_runner=failing_runner,
                )
    persist.assert_not_called()


def _reconcile_command(*args: str) -> str:
    """Run the reconciliation command and return its standard output."""
    output = StringIO()
    call_command(
        "quickscale_orgs_reconcile_restore",
        *args,
        stdout=output,
        stderr=StringIO(),
        verbosity=0,
    )
    return output.getvalue()


def test_failed_pg_restore_after_the_marker_stays_blocked_and_releases_the_lease(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A non-zero pg_restore leaves the marker set even though the target is intact."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, _, unrelated_media = _seed_organizations_and_media(
            media_root
        )
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)

        lease_probes: list[str] = []
        commands: list[list[str]] = []

        def failing_runner(
            command: list[str],
            *,
            env: dict[str, str] | None = None,
        ) -> None:
            """Fail where the child process runs, after the real path wrote the marker."""
            del env
            commands.append(command)
            assert _pending_organization_ids() == (
                REPLAY_PENDING_ORGANIZATION_ID,
                organization.pk,
            )
            with pytest.raises(BackupLockError):
                with lifecycle_lease(
                    base_dir,
                    connections["default"].settings_dict,
                    resolved_connection=_suite_connection(),
                ):
                    pass
            lease_probes.append("held")
            raise BackupStageError(
                "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
            )

        with _patched_restore_target() as persist:
            with pytest.raises(BackupError, match="Command failed: pg_restore"):
                restore_backup_artifact(
                    artifact,
                    confirmation=artifact.filename,
                    allow_restore=True,
                    shell_runner=failing_runner,
                )

        assert lease_probes == ["held"]
        assert len(commands) == 1
        assert "--single-transaction" in commands[0]
        # The runner failed before the archive was applied, so the target is intact;
        # the applied-then-rolled-back case is the transaction control below.
        assert not Organization.objects.filter(pk=organization.pk).exists()
        assert Organization.objects.filter(pk=unrelated.pk).exists()
        assert all(path.exists() for path in unrelated_media.values())
        # The marker and the known row are pending, and the deploy check is red.
        assert _pending_organization_ids() == (
            REPLAY_PENDING_ORGANIZATION_ID,
            organization.pk,
        )
        assert _restore_check_ids() == ("quickscale_orgs.E005",)
        # No completion metadata was written, so the failure leaves no success record.
        persist.assert_not_called()
        artifact.refresh_from_db()
        assert artifact.restored_at is None
        # The failed attempt released the lease, so the required retry can run.
        with lifecycle_lease(
            base_dir,
            connections["default"].settings_dict,
            resolved_connection=_suite_connection(),
        ):
            pass


def test_rolled_back_and_committed_restores_leave_the_same_durable_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A rolled-back write and a committed write leave the same marker state."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, _, _ = _seed_organizations_and_media(media_root)
        # The capture records this name; the live target moves past it afterwards.
        unrelated.name = "Captured name"
        unrelated.save(update_fields=["name"])
        _purge(organization)
        artifact, _ = _capture(
            backup_directory,
            superuser,
            now=timezone.now() + timedelta(seconds=1),
        )
        artifact_pk = artifact.pk
        unrelated.name = "Current name"
        unrelated.save(update_fields=["name"])
        failure = "Command failed: pg_restore (exit 1); raw diagnostics are withheld."

        def rolled_back_restore(*_args: object, **kwargs: object) -> RestoreResult:
            """Write the marker, then abort the replace's transaction."""
            kwargs["before_restore"]()
            try:
                with transaction.atomic():
                    updated = Organization.objects.filter(pk=unrelated.pk).update(
                        name="Captured name"
                    )
                    # The write must take effect inside the transaction before it aborts.
                    assert updated == 1
                    raise BackupStageError(failure)
            except BackupError:
                raise

        with _patched_restore_target() as persist:
            with patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=rolled_back_restore,
            ):
                with pytest.raises(BackupError, match="Command failed: pg_restore"):
                    restore_backup_artifact(
                        artifact,
                        confirmation=artifact.filename,
                        allow_restore=True,
                    )

        artifact.refresh_from_db()
        rolled_back = (
            _pending_organization_ids(),
            _restore_check_ids(),
            persist.call_count,
        )
        # A fresh read proves the replace's write rolled back with its transaction.
        assert Organization.objects.get(pk=unrelated.pk).name == "Current name"
        assert artifact.restored_at is None
        assert rolled_back == (
            (REPLAY_PENDING_ORGANIZATION_ID, organization.pk),
            ("quickscale_orgs.E005",),
            0,
        )

        # Reset only the marker so the next attempt starts from the same
        # pre-attempt state; the rolled-back attempt changed no target data.
        with lifecycle_lease(
            base_dir,
            connections["default"].settings_dict,
            resolved_connection=_suite_connection(),
        ):
            clear_organization_purge_replay_pending()

        def committed_restore(*_args: object, **kwargs: object) -> RestoreResult:
            """Write the marker, commit the same replace, then lose the ack."""
            kwargs["before_restore"]()
            updated = Organization.objects.filter(pk=unrelated.pk).update(
                name="Captured name"
            )
            assert updated == 1
            # A real commit of this dump removes its own catalog row.
            type(artifact).objects.filter(pk=artifact_pk).delete()
            raise BackupStageError(failure)

        with _patched_restore_target() as persist:
            with patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=committed_restore,
            ):
                with pytest.raises(BackupError, match="Command failed: pg_restore"):
                    restore_backup_artifact(
                        artifact,
                        confirmation=artifact.filename,
                        allow_restore=True,
                    )

        committed = (
            _pending_organization_ids(),
            _restore_check_ids(),
            persist.call_count,
        )
        # A fresh read proves the second attempt committed the capture's value,
        # and the commit removed the catalog row a completion write would recreate.
        assert Organization.objects.get(pk=unrelated.pk).name == "Captured name"
        assert not type(artifact).objects.filter(pk=artifact_pk).exists()
        # Same marker, same checks, no completion record: the durable evidence
        # that matters is identical even though one target is unchanged, the
        # other replaced, and its catalog row removed.
        assert committed == rolled_back
        assert "quickscale_orgs.E006" not in committed[1]


def test_committed_but_unreplayed_restore_replays_before_reporting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A post-restore failure still replays the known purge before it raises."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, _, unrelated_media = _seed_organizations_and_media(
            media_root
        )
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        record = read_organization_purge_history()[0]

        def committed_restore(*_args: object, **kwargs: object) -> RestoreResult:
            """Replace the database, then return as a completed pg_restore does."""
            kwargs["before_restore"]()
            OrganizationTombstone.objects.filter(
                organization_id=organization.pk
            ).delete()
            Organization.objects.create(
                pk=organization.pk,
                name="Restored committed copy",
                slug="restored-committed-copy",
            )
            return RestoreResult(executed=True, dry_run=False, message="restored")

        with _patched_restore_target() as persist:
            with (
                patch(
                    "quickscale_core.dr_engine._restore"
                    "._core_execute_restore_for_resolved_source",
                    side_effect=committed_restore,
                ),
                patch(
                    "quickscale_core.dr_engine._restore._purge_replay"
                    ".prepare_recorded_purge_history",
                    side_effect=BackupError("history reconciliation failed"),
                ),
            ):
                with pytest.raises(BackupError, match="history reconciliation failed"):
                    restore_backup_artifact(
                        artifact,
                        confirmation=artifact.filename,
                        allow_restore=True,
                    )

        persist.assert_not_called()
        # The fallback replay removed the restored organization and kept its history.
        assert not Organization.objects.filter(pk=organization.pk).exists()
        restored = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        assert restored.purge_id == record.purge_id
        # The marker remains set after the fallback replay: only a complete retry clears it.
        assert _pending_organization_ids() == (
            REPLAY_PENDING_ORGANIZATION_ID,
            organization.pk,
        )
        assert _restore_check_ids() == ("quickscale_orgs.E005",)

        with lifecycle_lease(
            base_dir,
            connections["default"].settings_dict,
            resolved_connection=_suite_connection(),
        ):
            clear_organization_purge_replay_pending()
        assert _restore_check_ids() == ()
        assert Organization.objects.filter(pk=unrelated.pk).exists()
        assert all(path.exists() for path in unrelated_media.values())


def test_process_stop_after_commit_bypasses_fallback_replay_and_stays_blocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A process stop after the commit leaves the restored purge live and marked."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        artifact_pk = artifact.pk
        _purge(organization)

        def committed_restore(*_args: object, **kwargs: object) -> RestoreResult:
            """Replace the database, then return as a completed pg_restore does."""
            kwargs["before_restore"]()
            OrganizationTombstone.objects.filter(
                organization_id=organization.pk
            ).delete()
            Organization.objects.create(
                pk=organization.pk,
                name="Restored committed copy",
                slug="restored-committed-copy",
            )
            # The dump predates its own catalog row, so a committed restore
            # removes that row until a completed restore recreates it.
            type(artifact).objects.filter(pk=artifact_pk).delete()
            return RestoreResult(executed=True, dry_run=False, message="restored")

        with _patched_restore_target() as persist:
            with (
                patch(
                    "quickscale_core.dr_engine._restore"
                    "._core_execute_restore_for_resolved_source",
                    side_effect=committed_restore,
                ),
                patch(
                    "quickscale_core.dr_engine._restore._purge_replay"
                    ".prepare_recorded_purge_history",
                    side_effect=SystemExit("restore process stopped"),
                ),
            ):
                with pytest.raises(SystemExit, match="restore process stopped"):
                    restore_backup_artifact(
                        artifact,
                        confirmation=artifact.filename,
                        allow_restore=True,
                    )

        persist.assert_not_called()
        # The stopped restore neither recreated the catalog row nor wrote completion metadata.
        assert not type(artifact).objects.filter(pk=artifact_pk).exists()
        # The process stopped before the fallback replay, so the restored
        # organization is live and both deploy checks block.
        assert Organization.objects.filter(pk=organization.pk).exists()
        assert _pending_organization_ids() == (
            REPLAY_PENDING_ORGANIZATION_ID,
            organization.pk,
        )
        assert _restore_check_ids() == (
            "quickscale_orgs.E005",
            "quickscale_orgs.E006",
        )


def test_committed_but_unacknowledged_restore_stays_blocked_until_replay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A restored live purge is cleared only by replaying it, not by the marker."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, _, unrelated_media = _seed_organizations_and_media(
            media_root
        )
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        record = read_organization_purge_history()[0]

        def commit_then_stop(*_args: object, **kwargs: object) -> RestoreResult:
            """Replace the database with a pre-purge capture, then stop before replay."""
            kwargs["before_restore"]()
            OrganizationTombstone.objects.filter(
                organization_id=organization.pk
            ).delete()
            Organization.objects.create(
                pk=organization.pk,
                name="Restored committed copy",
                slug="restored-committed-copy",
            )
            raise BackupStageError("The connection was lost after pg_restore committed")

        with _patched_restore_target() as persist:
            with patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=commit_then_stop,
            ):
                with pytest.raises(BackupError, match="after pg_restore committed"):
                    restore_backup_artifact(
                        artifact,
                        confirmation=artifact.filename,
                        allow_restore=True,
                    )

        persist.assert_not_called()
        assert Organization.objects.filter(pk=organization.pk).exists()
        assert _restore_check_ids() == (
            "quickscale_orgs.E005",
            "quickscale_orgs.E006",
        )

        # Clearing the marker alone removes E005 but not the substantive invariant.
        with lifecycle_lease(
            base_dir,
            connections["default"].settings_dict,
            resolved_connection=_suite_connection(),
        ):
            clear_organization_purge_replay_pending()
        assert _restore_check_ids() == ("quickscale_orgs.E006",)

        # Re-applying the recorded purge reconciles the committed outcome.
        with lifecycle_lease(
            base_dir,
            connections["default"].settings_dict,
            resolved_connection=_suite_connection(),
        ):
            reapply_organization_purges((record,))
            clear_organization_purge_replay_pending()
        assert _restore_check_ids() == ()
        assert not Organization.objects.filter(pk=organization.pk).exists()
        assert Organization.objects.filter(pk=unrelated.pk).exists()
        assert all(path.exists() for path in unrelated_media.values())


def test_failed_cross_database_restore_raises_e006_from_source_history_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A failed copy restore raises E006 for a live target organization."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        base_dir,
        media_root,
        backup_directory,
    ):
        live = Organization.objects.create(
            name="Live Target Organization",
            slug="live-target-organization",
        )
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        source_record = PurgeHistoryRecord(
            table_name=OrganizationPurgeHistory._meta.db_table,
            organization_id=live.pk,
            purge_id=uuid.uuid4(),
            completed_at=timezone.now() + timedelta(seconds=1),
        )

        with _source_database() as (source_name, source_url):
            _seed_source_purge_history(source_name, source_record, artifact=artifact)
            artifact.metadata_json = {
                **artifact.metadata_json,
                "source_database_identity": _source_database_identity(source_name),
                "source_purge_history": [],
            }
            artifact.save(update_fields=["metadata_json"])
            monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", source_url)

            def fail_inside_pg_restore(
                *_args: object, **kwargs: object
            ) -> RestoreResult:
                kwargs["before_restore"]()
                raise BackupStageError(
                    "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
                )

            with _patched_restore_target():
                with patch(
                    "quickscale_core.dr_engine._restore"
                    "._core_execute_restore_for_resolved_source",
                    side_effect=fail_inside_pg_restore,
                ):
                    with pytest.raises(BackupError, match="Command failed: pg_restore"):
                        restore_backup_artifact(
                            artifact,
                            confirmation=artifact.filename,
                            allow_restore=True,
                        )

        # The target was never replaced, yet the marker writer imported the
        # source's history row for an organization that was already live.
        assert Organization.objects.get(pk=live.pk).name == "Live Target Organization"
        restored = OrganizationPurgeHistory.objects.get(organization_id=live.pk)
        assert restored.replay_pending is True
        assert restored.purge_id == source_record.purge_id
        assert _restore_check_ids() == (
            "quickscale_orgs.E005",
            "quickscale_orgs.E006",
        )


def test_reconcile_restore_clears_a_proved_rollback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """The diagnostic writes nothing and an explicit clear removes a proved probe."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        _run_failed_restore_with_probe(artifact)
        attempt = current_attempt(read_attempts())
        assert attempt is not None
        assert attempt.outcome == "rolled_back"
        assert _probe_rows() == (attempt.probe_name,)
        assert _restore_check_ids() == ("quickscale_orgs.E005",)

        before = (
            OrganizationPurgeHistory.objects.filter(replay_pending=True).count(),
            OrganizationPurgeHistory.objects.count(),
            _probe_rows(),
        )
        report = _reconcile_command()
        assert "Replay marker: PENDING" in report
        assert "Commit probe: present" in report
        assert "Safe to clear: yes" in report
        assert str(attempt.attempt_id) in report
        assert (
            OrganizationPurgeHistory.objects.filter(replay_pending=True).count(),
            OrganizationPurgeHistory.objects.count(),
            _probe_rows(),
        ) == before

        cleared = _reconcile_command(
            "--clear",
            "--attempt-id",
            str(attempt.attempt_id),
        )
        assert "were cleared" in cleared
        assert _restore_check_ids() == ()
        assert _probe_rows() == ()
        assert OrganizationRestoreAttempt.objects.count() == 0
        assert not OrganizationPurgeHistory.objects.filter(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID
        ).exists()
        assert not Organization.objects.filter(pk=organization.pk).exists()

        again = _reconcile_command(
            "--clear",
            "--attempt-id",
            str(attempt.attempt_id),
        )
        assert "nothing needed reconciling" in again


def test_reconcile_restore_refuses_a_committed_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A missing probe keeps the marker and the preserved purge record."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        _run_failed_restore_with_probe(artifact, commit=True)
        attempt = current_attempt(read_attempts())
        assert attempt is not None
        assert attempt.outcome == "committed"
        assert _probe_rows() == ()

        with pytest.raises(CommandError, match="may have committed"):
            _reconcile_command("--clear", "--attempt-id", str(attempt.attempt_id))

        assert _restore_check_ids() == ("quickscale_orgs.E005",)
        restored = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        assert restored.replay_pending is True
        assert restored.purge_id is not None


def test_reconcile_restore_refuses_a_stale_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """Evidence that finished before the marker was written cannot clear it."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        _run_failed_restore_with_probe(artifact)
        attempt = current_attempt(read_attempts())
        assert attempt is not None
        marker = OrganizationPurgeHistory.objects.get(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID,
        )
        OrganizationRestoreAttempt.objects.filter(
            attempt_id=attempt.attempt_id,
        ).update(finished_at=marker.completed_at - timedelta(seconds=1))

        with pytest.raises(CommandError, match="stale"):
            _reconcile_command("--clear", "--attempt-id", str(attempt.attempt_id))

        assert _restore_check_ids() == ("quickscale_orgs.E005",)


def test_reconcile_restore_refuses_lease_contention(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A running lifecycle operation refuses the clear without losing evidence."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        _run_failed_restore_with_probe(artifact)
        attempt = current_attempt(read_attempts())
        assert attempt is not None

        with lifecycle_lease(
            base_dir,
            connections["default"].settings_dict,
            resolved_connection=_suite_connection(),
        ):
            # The read-only report takes no lease, so it runs while one is held.
            report = _reconcile_command()
            assert "Replay marker: PENDING" in report
            with pytest.raises(CommandError, match="already in progress"):
                _reconcile_command(
                    "--clear",
                    "--attempt-id",
                    str(attempt.attempt_id),
                )

        assert _restore_check_ids() == ("quickscale_orgs.E005",)
        assert _probe_rows() == (attempt.probe_name,)


def test_reconcile_restore_refuses_a_live_purged_organization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """E006 blocks a clear even when the attempt itself proved a rollback."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        _run_failed_restore_with_probe(artifact)
        attempt = current_attempt(read_attempts())
        assert attempt is not None
        Organization.objects.create(
            pk=organization.pk,
            name="Restored Live Copy",
            slug="restored-live-copy",
        )

        with pytest.raises(CommandError, match="E006"):
            _reconcile_command("--clear", "--attempt-id", str(attempt.attempt_id))

        assert _restore_check_ids() == (
            "quickscale_orgs.E005",
            "quickscale_orgs.E006",
        )
        assert _probe_rows() == (attempt.probe_name,)


def test_reconcile_restore_refuses_unreconciled_cross_database_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A failed copy restore keeps the marker until a retry reconciles it."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        source_record = PurgeHistoryRecord(
            table_name=OrganizationPurgeHistory._meta.db_table,
            organization_id=uuid.uuid4(),
            purge_id=uuid.uuid4(),
            completed_at=timezone.now() + timedelta(seconds=1),
        )
        with _source_database() as (source_name, source_url):
            _seed_source_purge_history(source_name, source_record, artifact=artifact)
            artifact.metadata_json = {
                **artifact.metadata_json,
                "source_database_identity": _source_database_identity(source_name),
                "source_purge_history": [],
            }
            artifact.save(update_fields=["metadata_json"])
            monkeypatch.setenv("QS_BACKUPS_SOURCE_DB_URL", source_url)
            _run_failed_restore_with_probe(artifact)
            # A later in-place retry must not discharge the copy's imported
            # source-history obligation.
            artifact.metadata_json = {
                key: value
                for key, value in artifact.metadata_json.items()
                if key not in {"source_database_identity", "source_purge_history"}
            }
            artifact.save(update_fields=["metadata_json"])
            monkeypatch.delenv("QS_BACKUPS_SOURCE_DB_URL", raising=False)
            _run_failed_restore_with_probe(artifact)

        attempts = read_attempts()
        assert [attempt.cross_database for attempt in attempts] == [True, False]
        assert OrganizationPurgeHistory.objects.filter(
            organization_id=source_record.organization_id,
            replay_pending=True,
        ).exists()
        attempt = current_attempt(attempts)
        assert attempt is not None

        with pytest.raises(CommandError, match="cross-database"):
            _reconcile_command("--clear", "--attempt-id", str(attempt.attempt_id))

        assert _restore_check_ids() == ("quickscale_orgs.E005",)


def test_reconcile_restore_refuses_an_unverified_archive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """Without a verified migration recorder, a surviving probe proves nothing."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        _run_failed_restore_with_probe(artifact, supported=False)
        attempt = current_attempt(read_attempts())
        assert attempt is not None
        assert attempt.probe_supported is False
        assert _probe_rows() == ()

        with pytest.raises(CommandError, match="could not be verified"):
            _reconcile_command("--clear", "--attempt-id", str(attempt.attempt_id))

        assert _restore_check_ids() == ("quickscale_orgs.E005",)


def test_reconcile_restore_refuses_a_retry_chain_after_a_committed_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A later rollback never erases an earlier committed attempt's obligation."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        _run_failed_restore_with_probe(artifact, commit=True)
        _run_failed_restore_with_probe(artifact)
        attempts = read_attempts()
        assert len(attempts) == 2
        assert [attempt.outcome for attempt in attempts] == [
            "committed",
            "rolled_back",
        ]
        current = current_attempt(attempts)
        assert current is not None
        assert _probe_rows() == (current.probe_name,)

        report = _reconcile_command()
        assert "Earlier restore attempt(s) did not prove a rollback" in report
        with pytest.raises(CommandError, match="Earlier restore attempt"):
            _reconcile_command("--clear", "--attempt-id", str(current.attempt_id))

        assert _restore_check_ids() == ("quickscale_orgs.E005",)
        assert OrganizationRestoreAttempt.objects.count() == 2


def test_reconciliation_report_withholds_a_legacy_attempt_detail_wholly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """An attempt stored by an earlier build cannot expose any of its detail."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        _run_failed_restore_with_probe(artifact)
        attempt = current_attempt(read_attempts())
        assert attempt is not None
        long_detail = (
            "Post-restore forward migration failed for target db (exit 1). Output:\n"
            "Traceback (most recent call last):\n"
            + "".join(
                f'  File "task_{index}.py", line {index}, in step\n'
                for index in range(300)
            )
            + 'django.db.utils.IntegrityError: duplicate key value violates unique constraint "auth_user_username_key"\n'
            "DETAIL: Key (username)=(rowan) already exists.\n"
            'Command was: ALTER TABLE auth_user ADD CONSTRAINT "auth_user_username_key" UNIQUE (username);\n'
        )
        OrganizationRestoreAttempt.objects.filter(
            attempt_id=attempt.attempt_id,
        ).update(detail=long_detail)

        report = _reconcile_command()

        assert "Detail: withheld" in report
        assert "Post-restore forward migration failed" not in report
        assert "Traceback" not in report
        assert 'File "' not in report
        assert "DETAIL:" not in report
        assert "rowan" not in report


_RAW_POST_RESTORE_MIGRATION_FAILURE = (
    "Traceback (most recent call last):\n"
    + "".join(
        f'  File "task_{index}.py", line {index}, in step\n' for index in range(300)
    )
    + 'django.db.utils.IntegrityError: duplicate key value violates unique constraint "auth_user_username_key"\n'
    "DETAIL: Key (username)=(rowan) already exists.\n"
    'Command was: ALTER TABLE auth_user ADD CONSTRAINT "auth_user_username_key" UNIQUE (username);\n'
)


def test_real_long_post_restore_migration_failure_is_safe_on_every_surface(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """The real adapter's >2,000-character failure stays safe on every surface.

    The routed adapter returns the completed replacement with the safe
    diagnostic carried as a ``restore_post_replacement_failed`` warning
    (the engine itself keeps raising), so routed resume never repeats
    the replacement; the stored attempt and reconcile report keep the
    same bounded detail.
    """
    try:
        from quickscale_cli.commands import _dr_adapter
    except ImportError:
        # The routed rendering lane owns the CLI dependency; this module's
        # declared environment keeps the direct, stored and report assertions.
        _dr_adapter = None
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        _media_root,
        backup_directory,
    ):
        artifact, snapshot = _capture(backup_directory, superuser, now=timezone.now())
        report = build_backup_snapshot_report(snapshot)
        target = ResolvedBackupConnection(
            settings=dict(connections["default"].settings_dict),
            url=None,
            source="default",
        )
        completed = subprocess.CompletedProcess(
            args=[],
            returncode=1,
            stdout="",
            stderr=_RAW_POST_RESTORE_MIGRATION_FAILURE,
        )

        def simulate_restore(*_args: object, **kwargs: object) -> RestoreResult:
            cast(Any, kwargs["before_restore"])()
            return RestoreResult(executed=True, dry_run=False, message="restored")

        with (
            patch(
                "quickscale_core.dr_engine._restore._connection"
                ".resolve_guarded_backup_connection",
                return_value=target,
            ),
            patch(
                "quickscale_core.dr_engine._restore._persist_restore_artifact_metadata",
                return_value=(),
            ),
            patch(
                "quickscale_core.dr_engine._restore_preflight._target_schema_object_names",
                return_value=(frozenset(), {}),
            ),
            patch(
                "quickscale_core.dr_engine._primitives._archive_schema_object_names",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=simulate_restore,
            ),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=completed,
            ),
        ):
            result = execute_database_restore(report, allow_restore=True)

        settings_dict = connections["default"].settings_dict
        engine = str(settings_dict.get("ENGINE") or "unknown engine").strip()
        host = str(settings_dict.get("HOST") or "").strip() or "local"
        port = str(settings_dict.get("PORT") or "").strip()
        name = str(settings_dict.get("NAME") or "").strip() or "default database"
        location = f"{host}:{port}" if port else host
        expected = (
            f"Post-restore forward migration failed for target "
            f"{engine} {location}/{name} (exit 1); raw diagnostics are withheld."
        )
        assert result["status"] == "completed"
        assert result["warnings"][0]["code"] == "restore_post_replacement_failed"
        assert "restore_post_replacement_failed" in [
            w["code"] for w in result["warnings"]
        ]
        message = result["warnings"][0]["message"]
        assert expected in message
        assert "Do not re-run the restore." in message
        assert len(expected) < 2000

        attempt = current_attempt(read_attempts())
        assert attempt is not None
        assert attempt.detail == mark_safe_restore_detail(expected)
        assert len(attempt.detail) <= 2000

        report_text = _reconcile_command()
        assert f"Detail: {expected}" in report_text

        monkeypatch.setenv("QS_BACKUPS_ALLOW_RESTORE", "true")
        OrganizationRestoreAttempt.objects.all().delete()
        OrganizationPurgeHistory.objects.all().delete()

        with (
            patch(
                "quickscale_core.dr_engine._restore._connection"
                ".resolve_guarded_backup_connection",
                return_value=target,
            ),
            patch(
                "quickscale_core.dr_engine._restore._persist_restore_artifact_metadata",
                return_value=(),
            ),
            patch(
                "quickscale_core.dr_engine._restore_preflight._target_schema_object_names",
                return_value=(frozenset(), {}),
            ),
            patch(
                "quickscale_core.dr_engine._primitives._archive_schema_object_names",
                return_value=None,
            ),
            patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=simulate_restore,
            ),
            patch(
                "quickscale_core.dr_engine.adapter.subprocess.run",
                return_value=completed,
            ),
        ):
            bridge_stdout = StringIO()
            call_command(
                "quickscale_backups_dr_adapter_call",
                "execute_database_restore",
                args_json=json.dumps({"snapshot_report": report}),
                stdout=bridge_stdout,
                stderr=StringIO(),
            )
        direct_payload = json.loads(bridge_stdout.getvalue())
        assert direct_payload["status"] == "completed"
        assert direct_payload["warnings"][0]["code"] == (
            "restore_post_replacement_failed"
        )
        assert "restore_post_replacement_failed" in [
            w["code"] for w in direct_payload["warnings"]
        ]
        assert expected in direct_payload["warnings"][0]["message"]
        direct_text = direct_payload["warnings"][0]["message"]
        second_attempt = current_attempt(read_attempts())
        assert second_attempt is not None
        assert second_attempt.detail == mark_safe_restore_detail(expected)
        assert f"Detail: {expected}" in _reconcile_command()

        routed_message = ""
        if _dr_adapter is not None:
            # The routed consumer parses the actual bridge response: a
            # completed payload whose warning carries the safe detail.
            with (
                patch(
                    "quickscale_cli.commands._dr_adapter.subprocess.run",
                    return_value=subprocess.CompletedProcess(
                        args=[],
                        returncode=0,
                        stdout=bridge_stdout.getvalue(),
                        stderr="",
                    ),
                ),
                patch(
                    "quickscale_cli.commands._dr_adapter._project_manager"
                    ".get_backend_container_name",
                    return_value="backend",
                ),
            ):
                routed_payload = _dr_adapter._call_adapter("execute_database_restore")
            assert routed_payload["status"] == "completed"
            assert expected in routed_payload["warnings"][0]["message"]
            routed_message = json.dumps(routed_payload)

        for text in (
            message,
            attempt.detail,
            report_text,
            direct_text,
            routed_message,
        ):
            assert "Traceback" not in text
            assert "IntegrityError" not in text
            assert "ALTER TABLE" not in text
            assert "auth_user_username_key" not in text
            assert "DETAIL:" not in text
            assert "rowan" not in text


@contextmanager
def _recording_restore_attempts() -> Iterator[list[Any]]:
    """Record every restore attempt the DR engine mints during a restore."""
    from quickscale_core.dr_engine._purge_replay import build_restore_attempt

    attempts: list[Any] = []

    def build(**kwargs: Any) -> Any:
        attempt = build_restore_attempt(**kwargs)
        attempts.append(attempt)
        return attempt

    with patch(
        "quickscale_core.dr_engine._restore._purge_replay.build_restore_attempt",
        side_effect=build,
    ):
        yield attempts


def _successful_retry_simulation(organization: Organization) -> Any:
    """Return a restore simulation that replaces the pre-purge rows and succeeds."""

    def simulate_restore(*_args: object, **kwargs: object) -> RestoreResult:
        kwargs["before_restore"]()
        OrganizationTombstone.objects.filter(organization_id=organization.pk).delete()
        Organization.objects.create(
            pk=organization.pk,
            name="Restored by the successful retry",
            slug="restored-by-the-successful-retry",
        )
        return RestoreResult(executed=True, dry_run=False, message="restored")

    return simulate_restore


def test_successful_retry_supersedes_a_committed_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A completed retry records the earlier committed attempt superseded."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        _run_failed_restore_with_probe(artifact, commit=True)
        prior = current_attempt(read_attempts())
        assert prior is not None
        assert prior.outcome == "committed"
        assert _restore_check_ids() == ("quickscale_orgs.E005",)

        with (
            _patched_restore_target() as persist,
            _recording_restore_attempts() as built,
            patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=_successful_retry_simulation(organization),
            ),
        ):
            result = restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,
                allow_restore=True,
            )

        assert result.executed is True
        assert len(built) == 1
        persist.assert_called_once()
        assert _restore_check_ids() == ()
        assert not Organization.objects.filter(pk=organization.pk).exists()
        assert not OrganizationPurgeHistory.objects.filter(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID,
        ).exists()
        superseded = OrganizationRestoreAttempt.objects.get(
            attempt_id=prior.attempt_id,
        )
        assert superseded.outcome == "superseded"
        assert f"superseded by {built[0].attempt_id}" in superseded.detail
        assert not OrganizationRestoreAttempt.objects.filter(
            attempt_id=built[0].attempt_id,
        ).exists()


def test_successful_retry_keeps_an_unfinished_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """An unfinished attempt may still be writing, so E005 stays set."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        prior_id = uuid.uuid4()
        OrganizationRestoreAttempt.objects.create(
            attempt_id=prior_id,
            started_at=timezone.now() - timedelta(minutes=1),
            outcome="started",
        )
        mark_organization_purge_replay_pending(())
        assert _restore_check_ids() == ("quickscale_orgs.E005",)

        with (
            _patched_restore_target() as persist,
            patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=_successful_retry_simulation(organization),
            ),
            pytest.raises(BackupError, match="has not finished"),
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,
                allow_restore=True,
            )

        persist.assert_not_called()
        prior = OrganizationRestoreAttempt.objects.get(attempt_id=prior_id)
        assert prior.outcome == "started"
        assert prior.finished_at is None
        assert OrganizationRestoreAttempt.objects.count() == 1
        assert _restore_check_ids() == ("quickscale_orgs.E005",)
        assert OrganizationPurgeHistory.objects.filter(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID,
            replay_pending=True,
        ).exists()


def test_successful_retry_keeps_an_unresolved_copy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """An in-place retry cannot discharge a copy's unreconciled source history."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        prior_id = uuid.uuid4()
        OrganizationRestoreAttempt.objects.create(
            attempt_id=prior_id,
            started_at=timezone.now() - timedelta(minutes=1),
            finished_at=timezone.now() - timedelta(seconds=30),
            outcome="committed",
            cross_database=True,
        )
        mark_organization_purge_replay_pending(())

        with (
            _patched_restore_target() as persist,
            patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=_successful_retry_simulation(organization),
            ),
            pytest.raises(BackupError, match="cross-database"),
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,
                allow_restore=True,
            )

        persist.assert_not_called()
        prior = OrganizationRestoreAttempt.objects.get(attempt_id=prior_id)
        assert prior.outcome == "committed"
        assert OrganizationRestoreAttempt.objects.count() == 1
        assert _restore_check_ids() == ("quickscale_orgs.E005",)
        assert OrganizationPurgeHistory.objects.filter(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID,
            replay_pending=True,
        ).exists()


def test_successful_retry_keeps_a_future_resolved_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A resolved row that sorts ahead still refuses before the runner."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        prior_id = uuid.uuid4()
        OrganizationRestoreAttempt.objects.create(
            attempt_id=prior_id,
            started_at=timezone.now() + timedelta(hours=1),
            finished_at=timezone.now() + timedelta(hours=2),
            outcome="rolled_back",
        )
        mark_organization_purge_replay_pending(())

        with (
            _patched_restore_target() as persist,
            patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=_successful_retry_simulation(organization),
            ),
            pytest.raises(
                BackupError,
                match="did not start before this restore",
            ),
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,
                allow_restore=True,
            )

        persist.assert_not_called()
        prior = OrganizationRestoreAttempt.objects.get(attempt_id=prior_id)
        assert prior.outcome == "rolled_back"
        assert OrganizationRestoreAttempt.objects.count() == 1
        assert _restore_check_ids() == ("quickscale_orgs.E005",)


def test_successful_retry_keeps_a_late_finisher(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """An earlier attempt that finished after this retry started keeps E005."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        prior_id = uuid.uuid4()
        OrganizationRestoreAttempt.objects.create(
            attempt_id=prior_id,
            started_at=timezone.now() - timedelta(minutes=1),
            finished_at=timezone.now() + timedelta(hours=1),
            outcome="committed",
        )
        mark_organization_purge_replay_pending(())

        with (
            _patched_restore_target() as persist,
            patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=_successful_retry_simulation(organization),
            ),
            pytest.raises(
                BackupError,
                match="finished after this restore started",
            ),
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,
                allow_restore=True,
            )

        persist.assert_not_called()
        prior = OrganizationRestoreAttempt.objects.get(attempt_id=prior_id)
        assert prior.outcome == "committed"
        assert OrganizationRestoreAttempt.objects.count() == 1
        assert _restore_check_ids() == ("quickscale_orgs.E005",)


def test_successful_retry_keeps_a_late_skewed_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A row ordered ahead of the completing attempt keeps its evidence."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        skewed = OrganizationRestoreAttempt.objects.create(
            attempt_id=uuid.uuid4(),
            started_at=timezone.now() + timedelta(hours=1),
            finished_at=timezone.now() + timedelta(hours=1, seconds=1),
            outcome="unknown",
            detail="clock skew",
        )
        mark_organization_purge_replay_pending(())

        with (
            _patched_restore_target() as persist,
            patch(
                "quickscale_core.dr_engine._restore"
                "._core_execute_restore_for_resolved_source",
                side_effect=_successful_retry_simulation(organization),
            ),
            pytest.raises(
                BackupError,
                match="did not start before this restore",
            ) as caught,
        ):
            restore_backup_artifact(
                artifact,
                confirmation=artifact.filename,
                allow_restore=True,
            )

        assert "refused before pg_restore" in str(caught.value)
        assert "Retry the restore" not in str(caught.value)
        persist.assert_not_called()
        skewed.refresh_from_db()
        assert skewed.outcome == "unknown"
        assert skewed.detail == "clock skew"
        assert _restore_check_ids() == ("quickscale_orgs.E005",)
        assert OrganizationPurgeHistory.objects.filter(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID,
            replay_pending=True,
        ).exists()
        report = _reconcile_command()
        assert "Keep the deploy blocked and escalate" in report
        assert "Next step: retry the restore" not in report


@pytest.mark.parametrize("failure", ["during", "competitor"])
def test_supersede_requires_the_retry_live_lease(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
    failure: str,
) -> None:
    """A lost lease or a competing restore keeps the earlier attempt unchanged."""
    opened: list[Any] = []
    opener = _lock._open_lifecycle_connection
    verified_transaction = _lock._PostgreSQLLease.verified_transaction
    verifying_clear = False
    competitor_attempt_id = uuid.uuid4()

    def open_session(target: Any) -> Any:
        db = opener(target)
        opened.append(db)
        return db

    def terminate_original() -> None:
        with connections["default"].cursor() as cursor:
            cursor.execute(
                "SELECT pg_terminate_backend(%s, 5000)",
                [opened[0].get_backend_pid()],
            )
            assert cursor.fetchone() == (True,)

    @contextmanager
    def kill_before_commit(lease: Any) -> Iterator[Any]:
        with verified_transaction(lease) as cursor:
            yield cursor
            if not verifying_clear:
                return
            # The supersede UPDATE has executed but is not committed yet.
            cursor.execute(
                sql.SQL("SELECT outcome FROM {} WHERE attempt_id = %s::uuid").format(
                    sql.Identifier(OrganizationRestoreAttempt._meta.db_table)
                ),
                (str(prior_id),),
            )
            assert cursor.fetchone() == ("superseded",)
            terminate_original()

    with _isolated_environment(tmp_path, monkeypatch) as (
        base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        prior_id = uuid.uuid4()
        OrganizationRestoreAttempt.objects.create(
            attempt_id=prior_id,
            started_at=timezone.now() - timedelta(minutes=1),
            finished_at=timezone.now() - timedelta(seconds=30),
            outcome="committed",
            detail="prior commit",
        )
        mark_organization_purge_replay_pending(())
        monkeypatch.setattr(_lock, "_open_lifecycle_connection", open_session)
        if failure == "during":
            monkeypatch.setattr(
                _lock._PostgreSQLLease,
                "verified_transaction",
                kill_before_commit,
            )
        competitor_marker: Any = None
        with ExitStack() as stack, _patched_restore_target() as persist:

            def simulate_restore(*_args: object, **kwargs: object) -> RestoreResult:
                nonlocal verifying_clear, competitor_marker
                kwargs["before_restore"]()
                if failure == "competitor":
                    terminate_original()
                    stack.enter_context(
                        lifecycle_lease(
                            base_dir,
                            connections["default"].settings_dict,
                            resolved_connection=_suite_connection(),
                        )
                    )
                    OrganizationRestoreAttempt.objects.create(
                        attempt_id=competitor_attempt_id,
                        started_at=timezone.now(),
                        outcome="started",
                    )
                    competitor_marker = mark_organization_purge_replay_pending(())
                OrganizationTombstone.objects.filter(
                    organization_id=organization.pk
                ).delete()
                Organization.objects.create(
                    pk=organization.pk,
                    name="Restored without a live lease",
                    slug="restored-without-a-live-lease",
                )
                verifying_clear = True
                return RestoreResult(executed=True, dry_run=False, message="restored")

            stack.enter_context(
                patch(
                    "quickscale_core.dr_engine._restore"
                    "._core_execute_restore_for_resolved_source",
                    side_effect=simulate_restore,
                )
            )
            with pytest.raises(BackupError, match="lease"):
                restore_backup_artifact(
                    artifact,
                    confirmation=artifact.filename,
                    allow_restore=True,
                )

        persist.assert_not_called()
        prior = OrganizationRestoreAttempt.objects.get(attempt_id=prior_id)
        assert prior.outcome == "committed"
        assert prior.detail == "prior commit"
        assert _restore_check_ids() == ("quickscale_orgs.E005",)
        marker = OrganizationPurgeHistory.objects.get(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID,
        )
        assert marker.replay_pending is True
        if failure == "competitor":
            assert OrganizationRestoreAttempt.objects.filter(
                attempt_id=competitor_attempt_id,
                outcome="started",
            ).exists()
            assert marker.completed_at == competitor_marker


def test_reconcile_restore_reports_e006_without_a_marker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A live organization with a purge row blocks deployment on its own."""
    with _isolated_environment(tmp_path, monkeypatch):
        organization = Organization.objects.create(
            name="Live Without Marker",
            slug="live-without-marker",
        )
        OrganizationPurgeHistory.objects.create(
            purge_id=uuid.uuid4(),
            organization_id=organization.pk,
            completed_at=timezone.now(),
        )

        report = _reconcile_command()
        assert "Replay marker: none" in report
        assert "quickscale_orgs.E006" in report
        assert "Deployment blocked" in report
        assert "Safe to clear: yes" not in report
        assert Organization.objects.filter(pk=organization.pk).exists()


def test_e006_defers_to_the_report_when_the_marker_is_pending(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E005 and E006 together must not tell the operator to retry unconditionally."""
    with _isolated_environment(tmp_path, monkeypatch):
        organization = Organization.objects.create(
            name="Live E006",
            slug="live-e006",
        )
        OrganizationPurgeHistory.objects.create(
            purge_id=uuid.uuid4(),
            organization_id=organization.pk,
            completed_at=timezone.now(),
        )
        mark_organization_purge_replay_pending(())
        messages = check_purge_history_reconciled(app_configs=None)
        assert {message.id for message in messages} == {
            "quickscale_orgs.E005",
            "quickscale_orgs.E006",
        }
        e006 = next(
            message for message in messages if message.id == "quickscale_orgs.E006"
        )
        assert "quickscale_orgs_reconcile_restore" in e006.msg
        assert "retry the restore before" not in e006.msg.lower()


def test_e006_without_a_marker_gives_a_safe_next_step(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A markerless E006 must not promise a report step that cannot apply."""
    with _isolated_environment(tmp_path, monkeypatch):
        organization = Organization.objects.create(
            name="Live E006 only",
            slug="live-e006-only",
        )
        OrganizationPurgeHistory.objects.create(
            purge_id=uuid.uuid4(),
            organization_id=organization.pk,
            completed_at=timezone.now(),
        )
        messages = check_purge_history_reconciled(app_configs=None)
        assert {message.id for message in messages} == {"quickscale_orgs.E006"}
        e006 = next(
            message for message in messages if message.id == "quickscale_orgs.E006"
        )
        assert "escalate the purge-history inconsistency" in e006.msg
        assert "follow its next-step guidance" not in e006.msg


def test_post_restore_check_preserves_a_real_django_check_payload() -> None:
    """A real registered check keeps only verified object labels and codes."""
    from django.core.checks import Error
    from django.core.checks.registry import registry

    from quickscale_core.dr_engine.adapter import _run_post_restore_check

    subject = get_user_model().objects.create_user(
        username="rowan-object",
        email="rowan-object@example.com",
        password="RecoverablePass123!",
    )
    email_field = subject._meta.get_field("email")

    class _AttributeObject:
        model = subject
        name = "rowan-attribute"

    def _probe(app_configs: object = None, **kwargs: object) -> list[Error]:
        del app_configs, kwargs
        return [
            Error(
                "field is too long",
                hint="shorten the field.",
                obj=email_field,
                id="fields.E120",
            ),
            Error(
                "restored username rowan appears here",
                obj="accounts.Profile",
                id="checkprobe.E900",
            ),
            Error(
                "duplicate account",
                obj=subject,
                id="fields.E120",
            ),
            Error(
                "attribute-shaped",
                obj=_AttributeObject(),
                id="fields.E120",
            ),
        ]

    registry.register(_probe, "database")
    try:
        with pytest.raises(BackupError) as caught:
            _run_post_restore_check(target_identity="db")
    finally:
        registry.registered_checks.discard(_probe)

    model_label = f"{subject._meta.app_label}.{subject._meta.object_name}"
    message = str(caught.value)
    assert "Post-restore system check failed for target db." in message
    assert f"{model_label}.email: (fields.E120)" in message
    assert f"{model_label}: (fields.E120)" in message
    assert "(checkprobe.E900)" in message
    assert "see the documented read-only check output for the reason." in message
    assert "field is too long" not in message
    assert "shorten the field" not in message
    assert "duplicate account" not in message
    assert "accounts.Profile" not in message
    assert "rowan" not in message


def test_post_restore_check_success_drops_warning_text() -> None:
    """A warning-only success returns a fixed summary, not its free text."""
    from unittest.mock import patch

    from quickscale_core.dr_engine.adapter import _run_post_restore_check

    def _warning_check(*args: object, **kwargs: object) -> None:
        del args
        stderr = kwargs.get("stderr")
        if stderr is not None:
            stderr.write("restored username rowan-warning")  # type: ignore[attr-defined]

    with patch(
        "django.core.management.call_command",
        side_effect=_warning_check,
    ):
        result = _run_post_restore_check(target_identity="db")

    assert "rowan-warning" not in result
    assert "run `manage.py check` for any warnings" in result


def test_restore_probe_survives_a_rolled_back_archive() -> None:
    """A real archive proves the probe's commit/rollback behavior."""
    if not shutil.which("pg_dump") or not shutil.which("pg_restore"):
        pytest.skip("PostgreSQL client tools are not installed")
    archive_directory = Path(tempfile.mkdtemp(prefix="qs-probe-archive-"))
    archive = archive_directory / "probe.dump"
    try:
        with _source_database() as (_database_name, database_url):
            with psycopg2.connect(database_url) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "CREATE TABLE django_migrations ("
                        "id serial PRIMARY KEY, "
                        "app varchar(255) NOT NULL, "
                        "name varchar(255) NOT NULL, "
                        "applied timestamptz NOT NULL)"
                    )
            dump = subprocess.run(
                [
                    "pg_dump",
                    "--format=c",
                    "--file",
                    str(archive),
                    database_url,
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            assert dump.returncode == 0, dump.stderr
            with psycopg2.connect(database_url) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO django_migrations (app, name, applied) "
                        "VALUES ('quickscale_restore_probe', %s, now())",
                        ("qs-restore-real",),
                    )
                    cursor.execute(
                        "CREATE VIEW restore_probe_guard AS "
                        "SELECT * FROM django_migrations"
                    )
            restore = [
                "pg_restore",
                "--clean",
                "--if-exists",
                "--single-transaction",
                "--dbname",
                database_url,
                str(archive),
            ]
            rolled_back = subprocess.run(
                restore,
                capture_output=True,
                text=True,
                check=False,
            )
            assert rolled_back.returncode != 0, rolled_back.stdout
            with psycopg2.connect(database_url) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT count(*) FROM django_migrations "
                        "WHERE app = 'quickscale_restore_probe'"
                    )
                    assert cursor.fetchone()[0] == 1
                    cursor.execute("DROP VIEW restore_probe_guard")
            committed = subprocess.run(
                restore,
                capture_output=True,
                text=True,
                check=False,
            )
            assert committed.returncode == 0, committed.stderr
            with psycopg2.connect(database_url) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT count(*) FROM django_migrations "
                        "WHERE app = 'quickscale_restore_probe'"
                    )
                    assert cursor.fetchone()[0] == 0
    finally:
        shutil.rmtree(archive_directory, ignore_errors=True)


def test_reconciled_clear_refuses_a_changed_marker_generation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """Losing the lease after validation cannot clear a newer marker."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        _base_dir,
        media_root,
        backup_directory,
    ):
        organization, _, _, _ = _seed_organizations_and_media(media_root)
        artifact, _ = _capture(backup_directory, superuser, now=timezone.now())
        _purge(organization)
        _run_failed_restore_with_probe(artifact)
        attempt = current_attempt(read_attempts())
        assert attempt is not None
        marker = OrganizationPurgeHistory.objects.get(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID,
        )
        inspected_at = marker.completed_at
        # A retry wrote a newer marker after the report was read.
        marker.completed_at = inspected_at + timedelta(seconds=1)
        marker.save(update_fields=["completed_at"])

        with pytest.raises(PurgeAuthorityError, match="changed after it was inspected"):
            clear_reconciled_replay_marker(
                marker_recorded_at=inspected_at,
                attempt_ids=(attempt.attempt_id,),
                probe_names=(attempt.probe_name,),
            )

        marker.refresh_from_db()
        assert marker.replay_pending is True
        assert _probe_rows() == (attempt.probe_name,)
        assert OrganizationRestoreAttempt.objects.filter(
            attempt_id=attempt.attempt_id,
        ).exists()


def test_reconcile_restore_does_not_call_unavailable_evidence_a_deploy_blocker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A clean pre-0005 target reports the evidence gap without a false block."""
    with _isolated_environment(tmp_path, monkeypatch):
        with patch(
            "quickscale_modules_orgs._restore_reconciliation.read_attempts",
            side_effect=DatabaseError("missing evidence table"),
        ):
            report = _reconcile_command()

        assert "Replay marker: none" in report
        assert "Deployment blocked" not in report
        assert "Restore-attempt evidence: unavailable" in report
