"""Preflight refusal for in-place forward restores with target-only objects."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, nullcontext
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import quickscale_core.dr_engine._restore as _restore
import quickscale_core.dr_engine._restore_preflight as _restore_preflight
from quickscale_core.dr_engine import _primitives as _primitives
from quickscale_core.dr_engine._cross_database import CrossDatabaseHistory
from quickscale_core.dr_engine.purge_barrier import (
    PurgeReplayPlan,
    PurgeRestoreBarrierDecision,
)
from quickscale_core.dr_engine.recovery import (
    BackupRestoreBlocked,
    ResolvedRestoreSource,
    RestoreResult,
)

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
POSTGRES = "django.db.backends.postgresql"
TARGET_SETTINGS = {"ENGINE": POSTGRES, "NAME": "target_db"}


def _decision() -> PurgeRestoreBarrierDecision:
    return PurgeRestoreBarrierDecision(
        plan=PurgeReplayPlan(recovery_point=NOW),
        replay_allowed=True,
        replay_history=(),
    )


def _restore_source(tmp_path: Path) -> ResolvedRestoreSource:
    dump = tmp_path / "dump"
    dump.write_bytes(b"PGDMP" + b"\x00" * 16)
    return ResolvedRestoreSource(
        confirmation_value="dump",
        local_path=dump,
        backup_format="pg_dump_custom",
        artifact=None,
    )


def test_empty_target_is_compatible_without_archive_inventory() -> None:
    assert _primitives._forward_restore_target_issues(None, frozenset()) == []


def test_target_objects_all_covered_by_the_archive_are_compatible() -> None:
    archive = frozenset(
        {
            ("table", "public", "django_migrations"),
            ("table", "public", "quickscale_orgs_organization"),
        }
    )
    target = frozenset({("table", "public", "django_migrations")})

    assert _primitives._forward_restore_target_issues(archive, target) == []


def test_target_only_view_refuses_and_names_the_object() -> None:
    archive = frozenset({("table", "public", "django_migrations")})
    target = frozenset(
        {
            ("table", "public", "django_migrations"),
            ("materialized view", "public", "report"),
        }
    )

    issues = _primitives._forward_restore_target_issues(archive, target)

    assert len(issues) == 1
    assert "materialized view public.report" in issues[0]
    assert "migration-recorder rows" in issues[0]


def test_dump_excluded_table_is_not_a_target_only_object() -> None:
    archive = frozenset({("table", "public", "django_migrations")})
    target = frozenset(
        {
            ("table", "public", "django_migrations"),
            ("table", "public", "quickscale_orgs_purgehistory"),
        }
    )

    issues = _primitives._forward_restore_target_issues(
        archive,
        target,
        excluded_tables=frozenset({"quickscale_orgs_purgehistory"}),
    )

    assert issues == []


def test_dump_excluded_table_identity_sequence_is_not_target_only() -> None:
    archive = frozenset({("table", "public", "django_migrations")})
    history_table = ("table", "public", "quickscale_orgs_purgehistory")
    history_sequence = (
        "sequence",
        "public",
        "quickscale_orgs_purgehistory_id_seq",
    )
    target = frozenset(
        {("table", "public", "django_migrations"), history_table, history_sequence}
    )

    issues = _primitives._forward_restore_target_issues(
        archive,
        target,
        excluded_tables=frozenset({"quickscale_orgs_purgehistory"}),
        sequence_owners={history_sequence: ("public", "quickscale_orgs_purgehistory")},
    )

    assert issues == []


def test_target_only_sequence_with_an_unexcluded_owner_refuses() -> None:
    archive = frozenset({("table", "public", "django_migrations")})
    sequence = ("sequence", "public", "quickscale_newer_id_seq")
    target = frozenset({("table", "public", "django_migrations"), sequence})

    issues = _primitives._forward_restore_target_issues(
        archive,
        target,
        sequence_owners={sequence: ("public", "quickscale_newer_table")},
    )

    assert len(issues) == 1
    assert "quickscale_newer_id_seq" in issues[0]


def test_schema_and_name_dots_do_not_collide() -> None:
    archive = frozenset({("table", "a", "b.c")})
    target = frozenset({("table", "a.b", "c")})

    issues = _primitives._forward_restore_target_issues(archive, target)

    assert len(issues) == 1
    assert "a.b.c" in issues[0]


def test_populated_target_refuses_when_the_archive_inventory_is_unreadable() -> None:
    issues = _primitives._forward_restore_target_issues(
        None, frozenset({("table", "public", "django_migrations")})
    )

    assert len(issues) == 1
    assert "inventory could not be read" in issues[0]


def test_target_schema_object_names_qualifies_kind_schema_and_name() -> None:
    cursor = MagicMock()
    cursor.fetchall.return_value = [
        ("table", "public", "django_migrations", None, None),
        ("view", "public", "report", None, None),
        ("sequence", "public", "entries_id_seq", "public", "entries"),
    ]

    @contextmanager
    def fake_cursor(settings: object) -> Iterator[MagicMock]:
        yield cursor

    with patch.object(_restore_preflight, "_target_cursor", fake_cursor):
        objects, sequence_owners = _restore._target_schema_object_names(
            SimpleNamespace(settings=dict(TARGET_SETTINGS), url=None)
        )

    assert objects == frozenset(
        {
            ("table", "public", "django_migrations"),
            ("view", "public", "report"),
            ("sequence", "public", "entries_id_seq"),
        }
    )
    assert sequence_owners == {
        ("sequence", "public", "entries_id_seq"): ("public", "entries")
    }
    cursor.execute.assert_called_once_with(_restore._TARGET_SCHEMA_OBJECT_SQL)


def test_archive_schema_object_names_reads_kinds_and_skips_non_definitions() -> None:
    completed = SimpleNamespace(
        returncode=0,
        stdout=(
            "220; 1259 16397 TABLE public t postgres\n"
            "224; 1259 16415 MATERIALIZED VIEW public mv postgres\n"
            "225; 1259 16430 SEQUENCE public seq postgres\n"
            "3508; 0 0 SEQUENCE OWNED BY public seq postgres\n"
            "3509; 0 0 SEQUENCE SET public seq postgres\n"
            "223; 1259 16411 VIEW public v postgres\n"
            "3497; 0 16397 TABLE DATA public t postgres\n"
            "3500; 0 16415 MATERIALIZED VIEW DATA public mv postgres\n"
            "870; 1247 16423 TYPE public mood postgres\n"
            "873; 1247 16428 DOMAIN public posint postgres\n"
            "3501; 0 0 TABLE ATTACH public child postgres\n"
        ),
    )

    with patch.object(_primitives.subprocess, "run", return_value=completed):
        names = _primitives._archive_schema_object_names(Path("dump"))

    assert names == frozenset(
        {
            ("table", "public", "t"),
            ("materialized view", "public", "mv"),
            ("sequence", "public", "seq"),
            ("view", "public", "v"),
            ("type", "public", "mood"),
            ("domain", "public", "posint"),
        }
    )


@pytest.mark.parametrize(
    "line",
    [
        "224; 1259 16415 MATERIALIZED VIEW public report old postgres\n",
        "224; 1259 16415 MATERIALIZED VIEW public report  postgres\n",
        "224; 1259 16415 MATERIALIZED VIEW public  report postgres\n",
        "224; 1259 16415 MATERIALIZED VIEW public report postgres \n",
        "224; 1259 16415 MATERIALIZED VIEW  reporting report postgres\n",
        ("224; 1259 16415 MATERIALIZED VIEW public report old\u2028suffix postgres\n"),
    ],
)
def test_archive_schema_object_names_refuses_an_ambiguous_identity(line: str) -> None:
    completed = SimpleNamespace(returncode=0, stdout=line)

    with patch.object(_primitives.subprocess, "run", return_value=completed):
        names = _primitives._archive_schema_object_names(Path("dump"))

    assert names is None


def test_postgres_kwargs_match_the_restore_command_parameters() -> None:
    kwargs = _primitives._postgres_connection_kwargs(
        {
            "NAME": "target_db",
            "HOST": "db.example",
            "PORT": "5432",
            "USER": "backup",
            "PASSWORD": "secret",
            "OPTIONS": {"sslmode": "require", "connect_timeout": "5"},
        }
    )

    assert kwargs == {
        "dbname": "target_db",
        "host": "db.example",
        "port": "5432",
        "user": "backup",
        "password": "secret",
        "sslmode": "require",
        "connect_timeout": "5",
    }


@contextmanager
def _patched_forward_restore(
    tmp_path: Path,
    *,
    archive_objects: frozenset[tuple[str, str, str]] | None,
    target_objects: frozenset[tuple[str, str, str]] | Exception,
    execute: MagicMock,
    dry_run: bool,
    allow_forward: bool = True,
    excluded_tables: frozenset[str] = frozenset(),
    patch_archive: bool = True,
) -> Iterator[dict[str, MagicMock]]:
    """Patch the restore wrapper down to the target compatibility preflight."""
    target_inventory = MagicMock()
    if isinstance(target_objects, Exception):
        target_inventory.side_effect = target_objects
    else:
        target_inventory.return_value = (target_objects, {})
    marker = MagicMock()
    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "django.db",
                SimpleNamespace(
                    connections={
                        "default": SimpleNamespace(settings_dict=TARGET_SETTINGS)
                    }
                ),
            )
        )
        stack.enter_context(
            patch(
                "django.conf.settings",
                SimpleNamespace(DEBUG=True, BASE_DIR=tmp_path),
            )
        )
        stack.enter_context(
            patch.object(
                _restore._cross_database,
                "resolve_cross_database_history",
                return_value=CrossDatabaseHistory((), False, lambda: ()),
            )
        )
        stack.enter_context(
            patch.object(
                _restore._purge_barrier,
                "_require_restore_purge_barrier",
                return_value=_decision(),
            )
        )
        stack.enter_context(
            patch.object(
                _restore._connection,
                "resolve_guarded_backup_connection",
                return_value=SimpleNamespace(settings=TARGET_SETTINGS, url=None),
            )
        )
        stack.enter_context(
            patch.object(
                _restore,
                "_core_execute_restore_for_resolved_source",
                execute,
            )
        )
        stack.enter_context(
            patch.object(
                _restore_preflight,
                "_target_schema_object_names",
                target_inventory,
            )
        )
        if patch_archive:
            stack.enter_context(
                patch.object(
                    _primitives,
                    "_archive_schema_object_names",
                    return_value=archive_objects,
                )
            )
        stack.enter_context(
            patch.object(
                _primitives,
                "_dump_excluded_table_names",
                return_value=excluded_tables,
            )
        )
        stack.enter_context(
            patch.object(
                _restore._metadata,
                "_collect_module_migration_hashes",
                return_value={},
            )
        )
        stack.enter_context(
            patch.object(
                _restore._metadata,
                "_collect_project_migration_hashes",
                return_value={},
            )
        )
        stack.enter_context(
            patch.object(_restore._purge_replay, "mark_replay_pending", marker)
        )
        if not dry_run:
            stack.enter_context(
                patch.object(
                    _restore._lock,
                    "lifecycle_lease",
                    return_value=nullcontext(
                        SimpleNamespace(
                            verified_transaction=lambda: nullcontext(object())
                        )
                    ),
                )
            )
            stack.enter_context(patch.object(_restore._lock, "_require_restore_lease"))
        yield {
            "execute": execute,
            "target_inventory": target_inventory,
            "marker": marker,
        }


def test_forward_restore_allows_a_compatible_target(tmp_path: Path) -> None:
    execute = MagicMock(
        return_value=RestoreResult(executed=False, dry_run=True, message="validated")
    )
    with _patched_forward_restore(
        tmp_path,
        archive_objects=frozenset({("table", "public", "django_migrations")}),
        target_objects=frozenset({("table", "public", "django_migrations")}),
        execute=execute,
        dry_run=True,
    ):
        result = _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=True,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
            allow_forward=True,
        )

    assert result.dry_run is True
    execute.assert_called_once()


def test_forward_restore_allows_an_empty_target(tmp_path: Path) -> None:
    execute = MagicMock(
        return_value=RestoreResult(executed=False, dry_run=True, message="validated")
    )
    with _patched_forward_restore(
        tmp_path,
        archive_objects=None,
        target_objects=frozenset(),
        execute=execute,
        dry_run=True,
    ):
        _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=True,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
            allow_forward=True,
        )

    execute.assert_called_once()


def test_forward_restore_refuses_a_target_only_object_before_the_restore(
    tmp_path: Path,
) -> None:
    execute = MagicMock()
    with _patched_forward_restore(
        tmp_path,
        archive_objects=frozenset({("table", "public", "django_migrations")}),
        target_objects=frozenset(
            {
                ("table", "public", "django_migrations"),
                ("view", "public", "quickscale_newer_view"),
            }
        ),
        execute=execute,
        dry_run=False,
    ) as mocks:
        with pytest.raises(BackupRestoreBlocked, match="quickscale_newer_view"):
            _restore._execute_restore_for_resolved_source(
                _restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
                allow_forward=True,
            )

    execute.assert_not_called()
    mocks["marker"].assert_not_called()


def test_forward_restore_refuses_an_unreadable_archive_on_a_populated_target(
    tmp_path: Path,
) -> None:
    execute = MagicMock()
    with _patched_forward_restore(
        tmp_path,
        archive_objects=None,
        target_objects=frozenset({("table", "public", "django_migrations")}),
        execute=execute,
        dry_run=True,
    ):
        with pytest.raises(BackupRestoreBlocked, match="inventory could not be read"):
            _restore._execute_restore_for_resolved_source(
                _restore_source(tmp_path),
                confirmation="dump",
                dry_run=True,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
                allow_forward=True,
            )

    execute.assert_not_called()


def test_forward_restore_refuses_an_ambiguous_archive_before_the_restore(
    tmp_path: Path,
) -> None:
    """The real parser feeds the restore path, not just a stubbed inventory."""
    execute = MagicMock()
    toc = SimpleNamespace(
        returncode=0,
        stdout=(
            "220; 1259 16397 TABLE public t postgres\n"
            "224; 1259 16415 MATERIALIZED VIEW  reporting report postgres\n"
        ),
    )
    with patch.object(_primitives.subprocess, "run", return_value=toc):
        with _patched_forward_restore(
            tmp_path,
            archive_objects=None,
            target_objects=frozenset({("table", "public", "t")}),
            execute=execute,
            dry_run=False,
            patch_archive=False,
        ) as mocks:
            with pytest.raises(
                BackupRestoreBlocked, match="inventory could not be read"
            ):
                _restore._execute_restore_for_resolved_source(
                    _restore_source(tmp_path),
                    confirmation="dump",
                    dry_run=False,
                    allow_production=False,
                    shell_runner=None,
                    recovery_point=NOW,
                    allow_forward=True,
                )

    execute.assert_not_called()
    mocks["marker"].assert_not_called()


def test_forward_restore_refuses_when_the_target_inventory_cannot_be_read(
    tmp_path: Path,
) -> None:
    execute = MagicMock()
    with _patched_forward_restore(
        tmp_path,
        archive_objects=frozenset({("table", "public", "django_migrations")}),
        target_objects=OSError("permission denied"),
        execute=execute,
        dry_run=True,
    ):
        with pytest.raises(BackupRestoreBlocked, match="inventory could not be read"):
            _restore._execute_restore_for_resolved_source(
                _restore_source(tmp_path),
                confirmation="dump",
                dry_run=True,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
                allow_forward=True,
            )

    execute.assert_not_called()


def test_forward_restore_refuses_a_reinterpretable_database_name(
    tmp_path: Path,
) -> None:
    connection = SimpleNamespace(
        settings={"ENGINE": POSTGRES, "NAME": "target?host=other"},
        url=None,
    )

    with patch.object(_primitives, "_archive_schema_object_names") as archive_inventory:
        with pytest.raises(BackupRestoreBlocked, match="literal database name"):
            _restore._require_forward_restore_target_compatible(
                archive_path=tmp_path / "dump",
                backup_format="pg_dump_custom",
                connection=connection,
                current_engine=POSTGRES,
                allow_forward=True,
            )

    archive_inventory.assert_not_called()


def test_non_forward_restore_does_not_read_the_target_inventory(
    tmp_path: Path,
) -> None:
    execute = MagicMock(
        return_value=RestoreResult(executed=False, dry_run=True, message="validated")
    )
    with _patched_forward_restore(
        tmp_path,
        archive_objects=None,
        target_objects=frozenset({("table", "public", "django_migrations")}),
        execute=execute,
        dry_run=True,
        allow_forward=False,
    ) as mocks:
        _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=True,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
        )

    mocks["target_inventory"].assert_not_called()
    execute.assert_called_once()


@contextmanager
def _patched_pipeline(
    tmp_path: Path,
    *,
    connection: _restore._connection.ResolvedBackupConnection,
    execute: MagicMock,
    dry_run: bool,
) -> Iterator[dict[str, MagicMock]]:
    """Patch the wrapper while the real schema-object readers run."""
    marker = MagicMock()
    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "django.db",
                SimpleNamespace(
                    connections={
                        "default": SimpleNamespace(
                            settings_dict=dict(connection.settings)
                        )
                    }
                ),
            )
        )
        stack.enter_context(
            patch(
                "django.conf.settings",
                SimpleNamespace(DEBUG=True, BASE_DIR=tmp_path),
            )
        )
        stack.enter_context(
            patch.object(
                _restore._cross_database,
                "resolve_cross_database_history",
                return_value=CrossDatabaseHistory((), False, lambda: ()),
            )
        )
        stack.enter_context(
            patch.object(
                _restore._purge_barrier,
                "_require_restore_purge_barrier",
                return_value=_decision(),
            )
        )
        stack.enter_context(
            patch.object(
                _restore._connection,
                "resolve_guarded_backup_connection",
                return_value=connection,
            )
        )
        stack.enter_context(
            patch.object(
                _restore,
                "_core_execute_restore_for_resolved_source",
                execute,
            )
        )
        stack.enter_context(
            patch.object(
                _restore._metadata,
                "_collect_module_migration_hashes",
                return_value={},
            )
        )
        stack.enter_context(
            patch.object(
                _restore._metadata,
                "_collect_project_migration_hashes",
                return_value={},
            )
        )
        stack.enter_context(
            patch.object(_restore._purge_replay, "mark_replay_pending", marker)
        )
        if not dry_run:
            stack.enter_context(
                patch.object(
                    _restore._lock,
                    "lifecycle_lease",
                    return_value=nullcontext(
                        SimpleNamespace(
                            verified_transaction=lambda: nullcontext(object())
                        )
                    ),
                )
            )
            stack.enter_context(patch.object(_restore._lock, "_require_restore_lease"))
        yield {"execute": execute, "marker": marker}


@pytest.mark.integration
def test_real_forward_restore_inventory_refuses_a_target_only_object(
    tmp_path: Path,
    per_test_db: dict[str, object],
    postgres_url: str,
) -> None:
    """A real archive and target exercise the catalog and TOC readers (T21)."""
    import subprocess
    import uuid

    import psycopg2

    settings = {
        "ENGINE": POSTGRES,
        "NAME": str(per_test_db["database"]),
        "HOST": str(per_test_db["host"]),
        "PORT": str(per_test_db["port"]),
        "USER": str(per_test_db["user"]),
        "PASSWORD": str(per_test_db["password"]),
    }
    target = psycopg2.connect(
        host=settings["HOST"],
        port=settings["PORT"],
        user=settings["USER"],
        password=settings["PASSWORD"],
        dbname=settings["NAME"],
    )
    target.autocommit = True
    try:
        with target.cursor() as cursor:
            cursor.execute("CREATE TABLE public.older_table (id integer)")
            cursor.execute("CREATE TABLE public.django_migrations (id integer)")
        archive = tmp_path / "forward.dump"
        subprocess.run(
            ["pg_dump", "--format=c", "--file", str(archive), postgres_url],
            check=True,
            capture_output=True,
            text=True,
        )
        with target.cursor() as cursor:
            cursor.execute("CREATE TABLE public.newer_table (id integer)")
        source = ResolvedRestoreSource(
            confirmation_value=archive.name,
            local_path=archive,
            backup_format="pg_dump_custom",
        )
        connection = _restore._connection.ResolvedBackupConnection(
            settings=settings,
            url=postgres_url,
            source="test",
        )
        execute = MagicMock()
        with _patched_pipeline(
            tmp_path,
            connection=connection,
            execute=execute,
            dry_run=False,
        ) as mocks:
            with pytest.raises(BackupRestoreBlocked, match="public.newer_table"):
                _restore._execute_restore_for_resolved_source(
                    source,
                    confirmation=archive.name,
                    dry_run=False,
                    allow_production=False,
                    shell_runner=None,
                    recovery_point=NOW,
                    allow_forward=True,
                )
        execute.assert_not_called()
        mocks["marker"].assert_not_called()
        with target.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.newer_table')::text")
            assert cursor.fetchone()[0] in {"newer_table", "public.newer_table"}
        with target.cursor() as cursor:
            cursor.execute("DROP TABLE public.newer_table")
        dry_execute = MagicMock(
            return_value=RestoreResult(
                executed=False, dry_run=True, message="validated"
            )
        )
        with _patched_pipeline(
            tmp_path,
            connection=connection,
            execute=dry_execute,
            dry_run=True,
        ):
            _restore._execute_restore_for_resolved_source(
                source,
                confirmation=archive.name,
                dry_run=True,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
                allow_forward=True,
            )
        dry_execute.assert_called_once()

        with target.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE public.quickscale_orgs_organizationpurgehistory ("
                "id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, purge_id uuid)"
            )
        excluded_execute = MagicMock(
            return_value=RestoreResult(
                executed=False, dry_run=True, message="validated"
            )
        )
        with patch.object(
            _primitives,
            "_dump_excluded_table_names",
            return_value=frozenset({"quickscale_orgs_organizationpurgehistory"}),
        ):
            with _patched_pipeline(
                tmp_path,
                connection=connection,
                execute=excluded_execute,
                dry_run=True,
            ):
                _restore._execute_restore_for_resolved_source(
                    source,
                    confirmation=archive.name,
                    dry_run=True,
                    allow_production=False,
                    shell_runner=None,
                    recovery_point=NOW,
                    allow_forward=True,
                )
        excluded_execute.assert_called_once()

        with target.cursor() as cursor:
            cursor.execute("DROP TABLE public.quickscale_orgs_organizationpurgehistory")
            cursor.execute("CREATE SEQUENCE public.qs_target_only_seq")
        standalone_execute = MagicMock()
        with patch.object(
            _primitives,
            "_dump_excluded_table_names",
            return_value=frozenset({"quickscale_orgs_organizationpurgehistory"}),
        ):
            with _patched_pipeline(
                tmp_path,
                connection=connection,
                execute=standalone_execute,
                dry_run=True,
            ):
                with pytest.raises(BackupRestoreBlocked, match="qs_target_only_seq"):
                    _restore._execute_restore_for_resolved_source(
                        source,
                        confirmation=archive.name,
                        dry_run=True,
                        allow_production=False,
                        shell_runner=None,
                        recovery_point=NOW,
                        allow_forward=True,
                    )
        standalone_execute.assert_not_called()
        with target.cursor() as cursor:
            cursor.execute("DROP SEQUENCE public.qs_target_only_seq")

        admin = psycopg2.connect(
            host=settings["HOST"],
            port=settings["PORT"],
            user=settings["USER"],
            password=settings["PASSWORD"],
            dbname="postgres",
        )
        admin.autocommit = True
        empty_name = f"qs_empty_target_{uuid.uuid4().hex[:12]}"
        with admin.cursor() as cursor:
            cursor.execute(f'CREATE DATABASE "{empty_name}"')
        try:
            empty_execute = MagicMock(
                return_value=RestoreResult(
                    executed=False, dry_run=True, message="validated"
                )
            )
            with _patched_pipeline(
                tmp_path,
                connection=_restore._connection.ResolvedBackupConnection(
                    settings={**settings, "NAME": empty_name},
                    url=None,
                    source="test",
                ),
                execute=empty_execute,
                dry_run=True,
            ):
                _restore._execute_restore_for_resolved_source(
                    source,
                    confirmation=archive.name,
                    dry_run=True,
                    allow_production=False,
                    shell_runner=None,
                    recovery_point=NOW,
                    allow_forward=True,
                )
            empty_execute.assert_called_once()
        finally:
            with admin.cursor() as cursor:
                cursor.execute(f'DROP DATABASE IF EXISTS "{empty_name}"')
            admin.close()
    finally:
        target.close()
