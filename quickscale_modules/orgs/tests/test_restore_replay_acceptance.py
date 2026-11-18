"""Isolated backup → purge → restore/media-sync replay acceptance.

The organizations suite installs every first-party module plus the test-only
``tests.media_obligation_app``, so the restore preflight's plan discovers blog,
listings and a newly installed app's ``DELETE_FILE`` executors without a
hand-list.  An in-place database restore now reads the target's database purge
history and re-applies every recorded purge inside the same lifecycle lease;
the media-sync path still refuses an unreconciled recovery point.  The harness
in ``quickscale_core.testing.purge_replay`` remains test support for the
isolated media replay scenario, against disposable local storage and a
temporary ``BASE_DIR``.

The acceptance is deliberately split into the refusal scenario, the isolated
replay/crash scenario, the unavailable-history scenario, and the in-place
restore re-application.  Each uses its own temporary project, media root and
backup directory, and the real organization purge command with the suite's
local default storage.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator, cast
from unittest.mock import MagicMock, patch

import psycopg2
import pytest
from psycopg2 import sql
from django.core.management import call_command
from django.db import connections
from django.test import override_settings
from django.utils import timezone

from quickscale_core.dr_engine import _media, _purge_barrier
from quickscale_core.dr_engine._restore import restore_backup_artifact
from quickscale_core.dr_engine.orchestration import create_backup
from quickscale_core.dr_engine.persistence import (
    get_authoritative_snapshot_for_artifact,
)
from quickscale_core.dr_engine.primitives import (
    BackupPolicySnapshot,
    ShellCommandRunner,
)
from quickscale_core.dr_engine.purge_barrier import format_purge_replay_plan
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked, RestoreResult
from quickscale_core.purge_authority import (
    get_purge_authority,
    get_purge_authority_directory,
)
from quickscale_core.testing.purge_replay import (
    PurgeReplayExecutor,
    discover_delete_file_executors,
    run_purge_replay,
)
from quickscale_modules_orgs._purge_history import (
    _PURGE_HISTORY_MIGRATIONS,
    prepare_organization_purge_history_restore,
    read_organization_purge_history,
    reapply_organization_purges,
)
from quickscale_modules_orgs.models import (
    Organization,
    OrganizationPurgeHistory,
    OrganizationTombstone,
)
from quickscale_modules_storage.exceptions import StorageError
from tests.media_obligation_app.apps import (
    MEDIA_OBLIGATION_NAME,
    MEDIA_OBLIGATION_SEGMENT,
)

pytestmark = pytest.mark.django_db(transaction=True)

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
def _source_database() -> Iterator[tuple[str, str]]:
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
                sql.SQL("CREATE DATABASE {} OWNER postgres").format(
                    sql.Identifier(database_name)
                )
            )
        yield database_name, f"postgresql://postgres@{host}:{port}/{database_name}"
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
) -> None:
    """Write one organization purge-history row into the scratch source."""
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
) -> tuple[Any, Any]:
    """Capture a real local recovery point and return its artifact and snapshot."""
    artifact = create_backup(
        initiated_by=superuser,
        trigger="manual",
        policy=_backup_policy(backup_directory),
        shell_runner=cast(ShellCommandRunner, _successful_dump_runner),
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


def _restore_media_after_purge(
    media_root: Path,
    organization: Organization,
) -> dict[str, Path]:
    """Recreate objects a pre-purge recovery point would bring back."""
    return {
        "blog": _write_media(
            media_root,
            organization.pk,
            "blog/uploads/restored.png",
        ),
        "listings": _write_media(
            media_root,
            organization.pk,
            "listings/images/restored.png",
        ),
        "obligation": _write_media(
            media_root,
            organization.pk,
            f"{MEDIA_OBLIGATION_SEGMENT}/restored.bin",
        ),
    }


def test_guarded_restore_replays_a_pre_purge_capture_and_media_sync_refuses_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """The database restore re-applies the purge; media sync still refuses."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        base_dir,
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

        authority = get_purge_authority(base_dir)
        terminal = tuple(
            state
            for state in authority.read_terminal()
            if state.intent.organization_id == organization.pk
        )
        assert len(terminal) == 1
        assert terminal[0].terminal is not None
        assert terminal[0].effects is not None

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
            require_effects_proof=True,
        )
        assert restored.allowed
        assert second_snapshot.authoritative_dump_id == second_artifact.pk


def test_isolated_replay_is_idempotent_and_resumes_after_a_crash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A crash leaves the replay pending; a retry reconciles it idempotently."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        base_dir,
        media_root,
        backup_directory,
    ):
        organization, unrelated, _, unrelated_media = _seed_organizations_and_media(
            media_root
        )
        capture_time = timezone.now()
        _, snapshot = _capture(backup_directory, superuser, now=capture_time)
        _purge(organization)

        decision = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=snapshot.created_at,
        )
        plan = decision.plan
        assert not decision.allowed

        discovered = discover_delete_file_executors()
        assert {
            MEDIA_OBLIGATION_NAME,
            _BLOG_OBLIGATION,
            _LISTINGS_OBLIGATION,
        } <= {executor.name for executor in discovered}

        restored = _restore_media_after_purge(media_root, organization)
        authority = get_purge_authority(base_dir)

        def crash(organization_id: object) -> None:
            assert organization_id == organization.pk
            raise StorageError("simulated replay crash")

        crashing_executors = tuple(
            PurgeReplayExecutor(
                name=executor.name,
                execute=crash
                if executor.name == _BLOG_OBLIGATION
                else executor.execute,
            )
            for executor in discovered
        )
        crash_time = timezone.now() + timedelta(seconds=1)
        with pytest.raises(StorageError, match="simulated replay crash"):
            run_purge_replay(
                plan,
                authority=authority,
                executors=crashing_executors,
                now=crash_time,
            )

        assert not restored["obligation"].exists()
        assert restored["blog"].exists()
        assert restored["listings"].exists()
        pending = authority.read_pending()
        assert len(pending) == 1
        assert pending[0].terminal is None
        assert pending[0].effects is None
        assert pending[0].intent.recorded_at == crash_time

        retry_time = crash_time + timedelta(seconds=1)
        attempts = run_purge_replay(plan, authority=authority, now=retry_time)

        assert len(attempts) == 1
        assert attempts[0].organization_id == organization.pk
        assert attempts[0].obligations == (
            MEDIA_OBLIGATION_NAME,
            _BLOG_OBLIGATION,
            _LISTINGS_OBLIGATION,
        )
        assert all(not path.exists() for path in restored.values())
        assert all(path.exists() for path in unrelated_media.values())
        assert len(authority.read_pending()) == 1
        retry_states = tuple(
            state
            for state in authority.read_terminal()
            if state.intent.intent_id == attempts[0].intent_id
        )
        assert len(retry_states) == 1
        assert retry_states[0].effects is not None

        reconciled = _purge_barrier._build_restore_purge_barrier_decision(
            recovery_point=retry_time + timedelta(seconds=1),
        )
        assert reconciled.allowed
        assert reconciled.plan.organizations == ()
        assert reconciled.plan.pending_organization_ids == ()


def test_in_place_restore_reapplies_the_database_purge_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A pre-purge backup restored in place does not resurrect the organization."""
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

        history = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        purge_id = history.purge_id
        completed_at = history.completed_at

        def simulate_restore(*_args: object, **_kwargs: object) -> RestoreResult:
            """Bring back the rows a pre-purge recovery point contains."""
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
        exists = get_purge_authority_directory(base_dir).exists()
        assert exists


def test_cross_database_restore_applies_the_source_purge_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    superuser: object,
) -> None:
    """A copy whose target lost the history row still reconciles the source purge."""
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

        record = OrganizationPurgeHistory.objects.get(
            organization_id=organization.pk,
        )
        with _source_database() as (source_name, source_url):
            _seed_source_purge_history(source_name, record)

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
        assert get_purge_authority_directory(base_dir).exists()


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
    """A live purge with no independent history refuses both recovery paths."""
    with _isolated_environment(tmp_path, monkeypatch) as (
        base_dir,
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

        empty_base = tmp_path / "empty-authority"
        empty_base.mkdir()
        get_purge_authority_directory(empty_base).mkdir(parents=True)

        with override_settings(BASE_DIR=empty_base):
            decision = _purge_barrier._build_restore_purge_barrier_decision(
                recovery_point=snapshot.created_at,
            )
            assert not decision.allowed
            assert decision.plan.missing_organization_ids == (organization.pk,)
            assert any(
                "no durable purge-authority history" in issue
                for issue in decision.blocking_issues
            )

            with pytest.raises(
                BackupRestoreBlocked,
                match="no durable purge-authority history",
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
                    match="no durable purge-authority history",
                ),
            ):
                _media.sync_backup_snapshot_media(
                    snapshot.snapshot_id,
                    dry_run=True,
                    target_runtime_settings={},
                )
            copier.assert_not_called()

        assert restored.exists()

        missing_base = tmp_path / "missing-authority"
        missing_base.mkdir()
        with override_settings(BASE_DIR=missing_base):
            missing = _purge_barrier._build_restore_purge_barrier_decision(
                recovery_point=snapshot.created_at,
            )
            assert not missing.allowed
            assert any("store is missing" in issue for issue in missing.blocking_issues)
            with pytest.raises(BackupRestoreBlocked, match="store is missing"):
                restore_backup_artifact(
                    artifact,
                    confirmation=artifact.filename,
                    dry_run=True,
                    shell_runner=MagicMock(),
                )

        assert restored.exists()
        assert base_dir.exists()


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


def _migration_touches_purge_history(source: str) -> bool:
    """Return whether migration source references the history model.

    Django's writer emits AddField/AlterField with the lowercase model name
    (``model_name='organizationpurgehistory'``), so the check is
    case-insensitive.  An operation that builds the model name dynamically is
    outside this bounded guard; the reconciliation list's comment requires the
    author to add such a migration deliberately.
    """
    return "organizationpurgehistory" in source.lower()


def test_history_migration_list_covers_every_table_migration() -> None:
    """A future migration that touches the table joins the reconciliation list."""
    import quickscale_modules_orgs

    migrations_directory = (
        Path(quickscale_modules_orgs.__file__).resolve().parent / "migrations"
    )
    touching = {
        path.stem
        for path in migrations_directory.glob("0*.py")
        if _migration_touches_purge_history(path.read_text(encoding="utf-8"))
    }
    assert touching == {name for _app_label, name in _PURGE_HISTORY_MIGRATIONS}


def test_history_migration_guard_detects_lowercase_model_names() -> None:
    """Django's writer uses the lowercase model name in field operations."""
    assert _migration_touches_purge_history(
        "migrations.AddField(model_name='organizationpurgehistory', name='x')"
    )
    assert not _migration_touches_purge_history(
        "migrations.AddField(model_name='post', name='x')"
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
