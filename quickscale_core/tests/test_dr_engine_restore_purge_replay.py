"""Hermetic tests for carrying the purge history across an in-place restore."""

from __future__ import annotations

import uuid
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest

import quickscale_core.dr_engine._purge_replay as _purge_replay
import quickscale_core.dr_engine._restore as _restore
from quickscale_core.dr_engine._purge_replay import (
    merge_purge_history,
    prepare_recorded_purge_history,
    purge_replay_warnings,
    reapply_recorded_purges,
)
from quickscale_core.dr_engine.primitives import BackupError, BackupStageError
from quickscale_core.dr_engine.purge_barrier import (
    PurgeReplayPlan,
    PurgeRestoreBarrierDecision,
)
from quickscale_core.dr_engine.recovery import (
    BackupRestoreBlocked,
    ResolvedRestoreSource,
    RestoreResult,
)
from quickscale_core.purge_authority import (
    PurgeAuthorityError,
    PurgeHistoryRecord,
)
from quickscale_core.runtime import BackupLockError, lifecycle_lease

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)
_CATALOG_SETTINGS = {"ENGINE": "pg", "NAME": "test"}


def _record(
    *,
    table_name: str = "quickscale_orgs_purgehistory",
    organization_id: uuid.UUID | None = None,
    completed_at: datetime = NOW,
) -> PurgeHistoryRecord:
    return PurgeHistoryRecord(
        table_name=table_name,
        organization_id=organization_id or uuid.uuid4(),
        purge_id=uuid.uuid4(),
        completed_at=completed_at,
    )


def _decision(
    history: tuple[PurgeHistoryRecord, ...],
) -> PurgeRestoreBarrierDecision:
    return PurgeRestoreBarrierDecision(
        plan=PurgeReplayPlan(recovery_point=NOW),
        replay_allowed=True,
        replay_history=history,
    )


def test_merge_keeps_the_latest_completion_per_organization() -> None:
    organization = uuid.uuid4()
    older = _record(organization_id=organization)
    newer = _record(organization_id=organization, completed_at=NOW + timedelta(hours=1))

    assert merge_purge_history((older,), (newer,)) == (newer,)


def test_merge_keeps_records_from_the_first_read_the_second_lost() -> None:
    first = _record()
    second = _record()

    assert merge_purge_history((first,), (second,)) == tuple(
        sorted(
            (first, second),
            key=lambda record: (record.table_name, str(record.organization_id)),
        )
    )


def test_reapply_routes_the_records_through_the_registry() -> None:
    history = (_record(),)

    with patch(
        "quickscale_core.dr_engine._purge_replay.reapply_purge_history"
    ) as reapply:
        reapply_recorded_purges(history)

    reapply.assert_called_once_with(history)


def test_reapply_failure_is_a_backup_error() -> None:
    with patch(
        "quickscale_core.dr_engine._purge_replay.reapply_purge_history",
        side_effect=PurgeAuthorityError("table unavailable"),
    ):
        with pytest.raises(BackupError, match="may contain a purged organization"):
            reapply_recorded_purges((_record(),))


def test_reapply_without_history_does_nothing() -> None:
    with patch(
        "quickscale_core.dr_engine._purge_replay.reapply_purge_history"
    ) as reapply:
        reapply_recorded_purges(())

    reapply.assert_not_called()


def test_replay_warnings_name_the_scope_and_tense() -> None:
    history = (_record(), _record())
    executed = purge_replay_warnings(history, executed=True)[0]
    planned = purge_replay_warnings(history, executed=False)[0]

    assert executed.code == "purge_history_reapplied"
    assert "re-applied 2 recorded organization purges" in executed.message
    assert planned.code == "purge_history_replay_planned"
    assert "will re-apply 2 recorded organization purges" in planned.message
    assert purge_replay_warnings((), executed=True) == ()


def test_replay_warning_marks_a_lost_source_as_unread() -> None:
    warning = purge_replay_warnings(
        (_record(),),
        executed=True,
        cross_database=True,
        source_lost=True,
    )[0]

    assert "source database was acknowledged lost" in warning.message
    assert "could not be read" in warning.message


def _restore_source(tmp_path: Path) -> ResolvedRestoreSource:
    dump = tmp_path / "dump"
    dump.write_bytes(b"PGDMP" + b"\x00" * 16)
    return ResolvedRestoreSource(
        confirmation_value="dump",
        local_path=dump,
        backup_format="pg_dump_custom",
        artifact=None,
    )


def _file_restore_source(tmp_path: Path) -> ResolvedRestoreSource:
    """Return a file-backed custom archive the real restore command accepts."""
    dump = tmp_path / "dump"
    dump.write_bytes(b"PGDMP" + b"\x00" * 16)
    return ResolvedRestoreSource(
        confirmation_value="dump",
        local_path=dump,
        backup_format="pg_dump_custom",
        artifact=None,
    )


def _default_restore_executor(result: RestoreResult) -> MagicMock:
    """Run the marker callback the way the real executor does."""

    def execute(*_args: object, **kwargs: object) -> RestoreResult:
        before_restore = kwargs.get("before_restore")
        if callable(before_restore):
            before_restore()
        return result

    return MagicMock(side_effect=execute)


@contextmanager
def _patched_restore(
    tmp_path: Path,
    *,
    decisions: list[PurgeRestoreBarrierDecision],
    result: RestoreResult,
    reapply: MagicMock | None = None,
    marker: MagicMock | None = None,
    clearer: MagicMock | None = None,
    execute: MagicMock | None = None,
    module_hashes: dict[str, dict[str, str]] | None = None,
    project_hashes: dict[str, dict[str, str]] | None = None,
    connection_settings: dict[str, object] | None = None,
    patch_executor: bool = True,
) -> Iterator[MagicMock]:
    reapply = reapply or MagicMock()
    marker = marker or MagicMock()
    clearer = clearer or MagicMock()
    module_hashes = module_hashes if module_hashes is not None else {}
    project_hashes = project_hashes if project_hashes is not None else {}
    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "django.db",
                SimpleNamespace(
                    connections={"default": SimpleNamespace(settings_dict={})}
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
            patch(
                "quickscale_core.dr_engine._restore._purge_barrier"
                "._require_restore_purge_barrier",
                side_effect=decisions,
            )
        )
        stack.enter_context(
            patch(
                "quickscale_core.dr_engine._restore._lock.catalog_maintenance_lease",
                side_effect=lambda *_args, **_kwargs: lifecycle_lease(
                    tmp_path, _CATALOG_SETTINGS
                ),
            )
        )
        stack.enter_context(
            patch(
                "quickscale_core.dr_engine._restore._connection"
                ".resolve_guarded_backup_connection",
                return_value=SimpleNamespace(settings=connection_settings or {}),
            )
        )
        if patch_executor:
            stack.enter_context(
                patch(
                    "quickscale_core.dr_engine._restore"
                    "._core_execute_restore_for_resolved_source",
                    execute or _default_restore_executor(result),
                )
            )
        stack.enter_context(
            patch(
                "quickscale_core.dr_engine._restore._persist_restore_artifact_metadata",
                return_value=(),
            )
        )
        stack.enter_context(
            patch(
                "quickscale_core.dr_engine._metadata._collect_module_migration_hashes",
                return_value=module_hashes,
            )
        )
        stack.enter_context(
            patch(
                "quickscale_core.dr_engine._metadata._collect_project_migration_hashes",
                return_value=project_hashes,
            )
        )
        stack.enter_context(
            patch(
                "quickscale_core.dr_engine._restore._purge_replay"
                ".reapply_recorded_purges",
                reapply,
            )
        )
        stack.enter_context(
            patch(
                "quickscale_core.dr_engine._restore._purge_replay.mark_replay_pending",
                marker,
            )
        )
        stack.enter_context(
            patch(
                "quickscale_core.dr_engine._restore._purge_replay.clear_replay_pending",
                clearer,
            )
        )
        yield reapply


def test_execute_restore_reapplies_the_recorded_purges_after_pg_restore(
    tmp_path: Path,
) -> None:
    history = (_record(),)
    reapply = MagicMock()
    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=reapply,
    ):
        result = _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
        )

    reapply.assert_called_once_with(history)
    assert result.executed is True
    assert "purge_history_reapplied" in {warning.code for warning in result.warnings}


def test_replay_failure_after_replacement_never_claims_reapplied(
    tmp_path: Path,
) -> None:
    """A failed re-applier binds the typed error without success evidence.

    The replacement happened, so the error is the typed
    post-replacement type; but the replay it describes never
    succeeded, so no ``purge_history_reapplied`` warning rides the
    result, and the arbitrary exception text stays on the chain only.
    """
    history = (_record(),)
    reapply = MagicMock(
        side_effect=ValueError("sentinel row secret@example.com detail")
    )
    with (
        _patched_restore(
            tmp_path,
            decisions=[_decision(history), _decision(history)],
            result=RestoreResult(executed=True, dry_run=False, message="done"),
            reapply=reapply,
        ),
        pytest.raises(_restore._RestorePostReplacementError) as raised,
    ):
        _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
        )

    assert "sentinel" not in str(raised.value)
    assert raised.value.result.executed is True
    assert "purge_history_reapplied" not in {
        warning.code for warning in raised.value.result.warnings
    }
    assert isinstance(raised.value.__cause__, ValueError)


def test_execute_restore_merges_both_history_reads(tmp_path: Path) -> None:
    first = _record()
    second = _record()
    merged = merge_purge_history((first,), (second,))
    reapply = MagicMock()
    with _patched_restore(
        tmp_path,
        decisions=[_decision((first,)), _decision((second,))],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=reapply,
    ):
        _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
        )

    reapply.assert_called_once_with(merged)


def test_dry_run_plans_the_replay_without_touching_the_database(
    tmp_path: Path,
) -> None:
    history = (_record(),)
    reapply = MagicMock()
    with _patched_restore(
        tmp_path,
        decisions=[_decision(history)],
        result=RestoreResult(executed=False, dry_run=True, message="validated"),
        reapply=reapply,
    ):
        result = _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=True,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
        )

    reapply.assert_not_called()
    assert "purge_history_replay_planned" in {
        warning.code for warning in result.warnings
    }


def test_restore_without_recorded_history_clears_the_restore_level_marker(
    tmp_path: Path,
) -> None:
    reapply = MagicMock()
    clearer = MagicMock()
    with _patched_restore(
        tmp_path,
        decisions=[_decision(()), _decision(())],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=reapply,
        clearer=clearer,
    ):
        result = _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
        )

    reapply.assert_not_called()
    assert clearer.call_args.args[0] == ()
    assert all(
        warning.code not in {"purge_history_reapplied", "purge_history_replay_planned"}
        for warning in result.warnings
    )


def test_replay_failure_fails_the_restore(tmp_path: Path) -> None:
    reapply = MagicMock(side_effect=BackupError("re-application failed"))
    with _patched_restore(
        tmp_path,
        decisions=[_decision((_record(),)), _decision((_record(),))],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=reapply,
    ):
        with pytest.raises(BackupError, match="re-application failed"):
            _restore._execute_restore_for_resolved_source(
                _restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
            )


def test_post_restore_schema_step_runs_before_the_replay(tmp_path: Path) -> None:
    """A forward restore advances the schema before current-model purge logic."""
    order: list[str] = []

    def post_restore() -> None:
        order.append("migrate")

    reapply = MagicMock(side_effect=lambda history: order.append("replay"))
    with _patched_restore(
        tmp_path,
        decisions=[_decision((_record(),)), _decision((_record(),))],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=reapply,
    ):
        _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
            post_restore=post_restore,
        )

    assert order == ["migrate", "replay"]


def test_post_restore_step_does_not_run_for_a_dry_run(tmp_path: Path) -> None:
    post_restore = MagicMock()
    with _patched_restore(
        tmp_path,
        decisions=[_decision((_record(),))],
        result=RestoreResult(executed=False, dry_run=True, message="validated"),
    ):
        _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=True,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
            post_restore=post_restore,
        )

    post_restore.assert_not_called()


def test_forward_restore_without_a_schema_step_refuses_before_replay(
    tmp_path: Path,
) -> None:
    reapply = MagicMock()
    with _patched_restore(
        tmp_path,
        decisions=[_decision((_record(),))],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=reapply,
    ):
        with pytest.raises(
            BackupRestoreBlocked,
            match="forward database restore must advance",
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

    reapply.assert_not_called()


def test_forward_restore_refuses_a_purge_first_seen_in_the_lease(
    tmp_path: Path,
) -> None:
    """The schema-step guard is rechecked against the in-lease history union."""
    reapply = MagicMock()
    with _patched_restore(
        tmp_path,
        decisions=[_decision(()), _decision((_record(),))],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=reapply,
    ):
        with patch(
            "quickscale_core.dr_engine._restore"
            "._core_execute_restore_for_resolved_source"
        ) as execute:
            with pytest.raises(
                BackupRestoreBlocked,
                match="forward database restore must advance",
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
    reapply.assert_not_called()


def test_prepare_history_failure_is_a_backup_error() -> None:
    with patch(
        "quickscale_core.dr_engine._purge_replay.prepare_purge_history_restore",
        side_effect=PurgeAuthorityError("migration state unavailable"),
    ):
        with pytest.raises(BackupError, match="could not be reconciled"):
            prepare_recorded_purge_history()


def test_history_reconciliation_runs_before_the_schema_step_and_replay(
    tmp_path: Path,
) -> None:
    order: list[str] = []
    with _patched_restore(
        tmp_path,
        decisions=[_decision((_record(),)), _decision((_record(),))],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
    ):
        with (
            patch(
                "quickscale_core.dr_engine._restore._purge_replay"
                ".prepare_recorded_purge_history",
                side_effect=lambda: order.append("prepare"),
            ),
            patch(
                "quickscale_core.dr_engine._restore._purge_replay"
                ".reapply_recorded_purges",
                side_effect=lambda history: order.append("replay"),
            ),
        ):
            _restore._execute_restore_for_resolved_source(
                _restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
                post_restore=lambda: order.append("migrate"),
            )

    assert order == ["prepare", "migrate", "replay"]


def test_history_reconciliation_does_not_run_for_a_dry_run(tmp_path: Path) -> None:
    with _patched_restore(
        tmp_path,
        decisions=[_decision((_record(),))],
        result=RestoreResult(executed=False, dry_run=True, message="validated"),
    ):
        with patch(
            "quickscale_core.dr_engine._restore._purge_replay"
            ".prepare_recorded_purge_history"
        ) as prepare:
            _restore._execute_restore_for_resolved_source(
                _restore_source(tmp_path),
                confirmation="dump",
                dry_run=True,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
            )

    prepare.assert_not_called()


def test_marker_is_recorded_before_pg_restore(tmp_path: Path) -> None:
    """The durable marker exists before the database is replaced."""
    history = (_record(),)
    marker = MagicMock()
    result = RestoreResult(executed=True, dry_run=False, message="done")

    def execute(*_args: object, **kwargs: object) -> RestoreResult:
        before_restore = kwargs["before_restore"]
        assert callable(before_restore)
        before_restore()
        return result

    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=result,
        marker=marker,
        execute=MagicMock(side_effect=execute),
    ):
        _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
        )

    marker.assert_called_once()
    assert marker.call_args.args == (history,)
    assert marker.call_args.kwargs["attempt"].history == history
    assert marker.call_args.kwargs["lease_cursor"] is not None


def test_pg_restore_failure_after_the_marker_keeps_it_set(tmp_path: Path) -> None:
    """The real runner sees the marker first; its failure leaves the marker set."""
    history = (_record(),)
    order: list[str] = []
    restore_commands: list[list[str]] = []
    marker = MagicMock(side_effect=lambda *_args, **_kwargs: order.append("marker"))
    clearer = MagicMock()
    reapply = MagicMock()

    def runner(command: list[str], *, env: dict[str, str] | None = None) -> None:
        del env
        if "--list" in command:
            order.append("list")
            return
        # The durable marker must exist before the destructive command starts.
        assert marker.call_count == 1
        restore_commands.append(command)
        order.append("restore")
        raise BackupStageError(
            "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
        )

    module_hashes = {"mod": {"0001_initial": "digest"}}
    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=RestoreResult(executed=True, dry_run=False, message="unused"),
        marker=marker,
        clearer=clearer,
        reapply=reapply,
        module_hashes=module_hashes,
        connection_settings={"NAME": "target"},
        patch_executor=False,
    ):
        with pytest.raises(BackupError, match="Command failed: pg_restore"):
            _restore._execute_restore_for_resolved_source(
                _file_restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=runner,
                recorded_migration_hashes=module_hashes,
                recorded_manifest_version=2,
                recorded_project_migration_hashes={},
                recovery_point=NOW,
            )

    assert order == ["list", "marker", "restore"]
    assert len(restore_commands) == 1
    assert "--single-transaction" in restore_commands[0]
    marker.assert_called_once()
    assert marker.call_args.args == (history,)
    reapply.assert_not_called()
    clearer.assert_not_called()


def test_attempt_identity_is_recorded_with_the_lease_marker(tmp_path: Path) -> None:
    """The lease marker receives the attempt built for the destructive step."""
    history = (_record(),)
    marker = MagicMock()
    result = RestoreResult(executed=True, dry_run=False, message="done")

    def execute(*_args: object, **kwargs: object) -> RestoreResult:
        kwargs["before_restore"]()
        return result

    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=result,
        marker=marker,
        execute=MagicMock(side_effect=execute),
    ):
        _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
        )

    marker.assert_called_once()
    assert marker.call_args.args == (history,)
    assert marker.call_args.kwargs["attempt"].history == history
    assert marker.call_args.kwargs["lease_cursor"] is not None


def test_failed_runner_records_the_attempt_outcome(tmp_path: Path) -> None:
    """A runner failure hands the lease attempt and error to the evidence owner."""
    history = (_record(),)
    marker = MagicMock()
    finish = MagicMock(return_value=None)

    def runner(command: list[str], *, env: dict[str, str] | None = None) -> None:
        del env
        if "--list" in command:
            return
        raise BackupStageError(
            "Command failed: pg_restore (exit 1); raw diagnostics are withheld."
        )

    module_hashes = {"mod": {"0001_initial": "digest"}}
    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=RestoreResult(executed=True, dry_run=False, message="unused"),
        marker=marker,
        module_hashes=module_hashes,
        connection_settings={"NAME": "target"},
        patch_executor=False,
    ):
        with patch(
            "quickscale_core.dr_engine._restore._purge_replay.finish_restore_attempt",
            finish,
        ):
            with pytest.raises(BackupError, match="Command failed"):
                _restore._execute_restore_for_resolved_source(
                    _file_restore_source(tmp_path),
                    confirmation="dump",
                    dry_run=False,
                    allow_production=False,
                    shell_runner=runner,
                    recorded_migration_hashes=module_hashes,
                    recorded_manifest_version=2,
                    recorded_project_migration_hashes={},
                    recovery_point=NOW,
                )

    marker.assert_called_once()
    finish.assert_called_once()
    assert finish.call_args.args[0] is marker.call_args.kwargs["attempt"]
    assert isinstance(finish.call_args.args[1], BackupError)


def test_successful_restore_does_not_finish_the_attempt(tmp_path: Path) -> None:
    """A completed restore clears the marker instead of recording an outcome."""
    history = (_record(),)
    marker = MagicMock()
    finish = MagicMock(return_value=None)
    result = RestoreResult(executed=True, dry_run=False, message="done")

    def execute(*_args: object, **kwargs: object) -> RestoreResult:
        kwargs["before_restore"]()
        return result

    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=result,
        marker=marker,
        execute=MagicMock(side_effect=execute),
    ):
        with patch(
            "quickscale_core.dr_engine._restore._purge_replay.finish_restore_attempt",
            finish,
        ):
            _restore._execute_restore_for_resolved_source(
                _restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
            )

    marker.assert_called_once()
    finish.assert_not_called()


def test_dry_run_passes_no_marker_hook(tmp_path: Path) -> None:
    result = RestoreResult(executed=False, dry_run=True, message="validated")
    execute = MagicMock(return_value=result)
    with _patched_restore(
        tmp_path,
        decisions=[_decision((_record(),))],
        result=result,
        execute=execute,
    ):
        _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=True,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
        )

    assert execute.call_args.kwargs["before_restore"] is None


def test_successful_replay_clears_the_marker(tmp_path: Path) -> None:
    history = (_record(),)
    order: list[str] = []
    result = RestoreResult(executed=True, dry_run=False, message="done")

    def execute(*_args: object, **kwargs: object) -> RestoreResult:
        kwargs["before_restore"]()
        return result

    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=result,
        reapply=MagicMock(side_effect=lambda _history: order.append("reapply")),
        marker=MagicMock(side_effect=lambda *_args, **_kwargs: order.append("mark")),
        clearer=MagicMock(side_effect=lambda *_args, **_kwargs: order.append("clear")),
        execute=MagicMock(side_effect=execute),
    ):
        _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
        )

    assert order == ["mark", "reapply", "clear"]


def test_marker_failure_refuses_before_pg_restore(tmp_path: Path) -> None:
    history = (_record(),)
    marker = MagicMock(side_effect=BackupError("marker unavailable"))
    result = RestoreResult(executed=True, dry_run=False, message="done")

    def execute(*_args: object, **kwargs: object) -> RestoreResult:
        kwargs["before_restore"]()
        raise AssertionError("pg_restore must not run without the marker")

    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=result,
        marker=marker,
        execute=MagicMock(side_effect=execute),
    ):
        with pytest.raises(BackupError, match="marker unavailable"):
            _restore._execute_restore_for_resolved_source(
                _restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
            )

    marker.assert_called_once()
    assert marker.call_args.args == (history,)


def test_lease_marker_failure_refuses_before_pg_restore(tmp_path: Path) -> None:
    """An unrecordable attempt or marker never reaches the destructive command."""
    history = (_record(),)
    marker = MagicMock(side_effect=BackupError("evidence unavailable"))
    runner = MagicMock()
    module_hashes = {"mod": {"0001_initial": "digest"}}

    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=RestoreResult(executed=True, dry_run=False, message="unused"),
        marker=marker,
        module_hashes=module_hashes,
        connection_settings={"NAME": "target"},
        patch_executor=False,
    ):
        with pytest.raises(BackupError, match="evidence unavailable"):
            _restore._execute_restore_for_resolved_source(
                _file_restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=runner,
                recorded_migration_hashes=module_hashes,
                recorded_manifest_version=2,
                recorded_project_migration_hashes={},
                recovery_point=NOW,
            )

    marker.assert_called_once()
    assert runner.call_count == 1
    assert "--list" in runner.call_args.args[0]


def test_restore_executes_a_private_copy_of_the_archive(tmp_path: Path) -> None:
    """The TOC proof and the destructive command read the same stable bytes."""
    history = (_record(),)
    module_hashes = {"mod": {"0001_initial": "digest"}}
    seen: list[list[str]] = []
    toc_paths: list[Path] = []

    def runner(command: list[str], *, env: dict[str, str] | None = None) -> None:
        del env
        seen.append(command)

    def capture_toc(local_path: Path) -> frozenset[str] | None:
        toc_paths.append(local_path)
        return None

    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        module_hashes=module_hashes,
        connection_settings={"NAME": "target"},
        patch_executor=False,
    ):
        with patch(
            "quickscale_core.dr_engine._primitives._archive_table_names",
            side_effect=capture_toc,
        ):
            _restore._execute_restore_for_resolved_source(
                _file_restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=runner,
                recorded_migration_hashes=module_hashes,
                recorded_manifest_version=2,
                recorded_project_migration_hashes={},
                recovery_point=NOW,
            )

    assert len(seen) == 2
    assert len(toc_paths) == 1
    listed_path = seen[0][seen[0].index("--list") + 1]
    restored_path = seen[-1][-1]
    assert str(toc_paths[0]) == restored_path
    assert listed_path == restored_path
    assert listed_path != str(tmp_path / "dump")
    assert not Path(listed_path).exists()


def test_prepare_failure_reapplies_known_history_before_raising(
    tmp_path: Path,
) -> None:
    history = (_record(),)
    reapply = MagicMock()
    clearer = MagicMock()
    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=reapply,
        clearer=clearer,
    ):
        with patch(
            "quickscale_core.dr_engine._restore._purge_replay"
            ".prepare_recorded_purge_history",
            side_effect=BackupError("history reconciliation failed"),
        ):
            with pytest.raises(BackupError, match="reconciliation failed"):
                _restore._execute_restore_for_resolved_source(
                    _restore_source(tmp_path),
                    confirmation="dump",
                    dry_run=False,
                    allow_production=False,
                    shell_runner=None,
                    recovery_point=NOW,
                )

    reapply.assert_called_once_with(history)
    clearer.assert_not_called()


def test_forward_migration_failure_reapplies_known_history_before_raising(
    tmp_path: Path,
) -> None:
    history = (_record(),)
    reapply = MagicMock()
    clearer = MagicMock()

    def post_restore() -> None:
        raise BackupError("forward migration failed")

    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=reapply,
        clearer=clearer,
    ):
        with pytest.raises(BackupError, match="forward migration failed"):
            _restore._execute_restore_for_resolved_source(
                _restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
                post_restore=post_restore,
            )

    reapply.assert_called_once_with(history)
    clearer.assert_not_called()


def test_source_refresh_failure_reapplies_known_history_before_raising(
    tmp_path: Path,
) -> None:
    history = (_record(),)
    reapply = MagicMock()
    clearer = MagicMock()
    refresh_calls: list[str] = []

    def refresh() -> tuple[PurgeHistoryRecord, ...]:
        refresh_calls.append("refresh")
        if len(refresh_calls) == 1:
            return ()
        raise BackupRestoreBlocked("source unreachable")

    cross_database_history = SimpleNamespace(
        history=(),
        cross_database=True,
        refresh=refresh,
        source_lost_database=None,
        newest_retained_capture=None,
    )
    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=reapply,
        clearer=clearer,
    ):
        with patch(
            "quickscale_core.dr_engine._restore._cross_database"
            ".resolve_cross_database_history",
            return_value=cross_database_history,
        ):
            with pytest.raises(BackupError, match="could not be re-read"):
                _restore._execute_restore_for_resolved_source(
                    _restore_source(tmp_path),
                    confirmation="dump",
                    dry_run=False,
                    allow_production=False,
                    shell_runner=None,
                    recovery_point=NOW,
                )

    assert refresh_calls == ["refresh", "refresh"]
    reapply.assert_called_once_with(history)
    clearer.assert_not_called()


def _record_inside_lease(tmp_path: Path, order: list[str], name: str) -> None:
    """Prove the restore's lifecycle lease is held, then record the step."""
    with pytest.raises(BackupLockError):
        with lifecycle_lease(tmp_path, _CATALOG_SETTINGS):
            pass
    order.append(name)


def test_restore_steps_run_in_order_inside_the_lease(tmp_path: Path) -> None:
    """Trace marker, runner, reconciliation, migration, refresh, replay and clear."""
    order: list[str] = []
    history = (_record(),)

    def inside(name: str) -> None:
        _record_inside_lease(tmp_path, order, name)

    def runner(command: list[str], *, env: dict[str, str] | None = None) -> None:
        del env
        inside("list" if "--list" in command else "restore")

    def refresh() -> tuple[PurgeHistoryRecord, ...]:
        inside("refresh")
        return ()

    cross_database_history = SimpleNamespace(
        history=(),
        cross_database=True,
        refresh=refresh,
        source_lost_database=None,
        newest_retained_capture=None,
    )

    module_hashes = {"mod": {"0001_initial": "digest"}}
    with _patched_restore(
        tmp_path,
        decisions=[_decision(history), _decision(history)],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=MagicMock(side_effect=lambda _history: inside("replay")),
        marker=MagicMock(side_effect=lambda *_args, **_kwargs: inside("marker")),
        clearer=MagicMock(side_effect=lambda *_args, **_kwargs: inside("clear")),
        module_hashes=module_hashes,
        connection_settings={"NAME": "target"},
        patch_executor=False,
    ):
        with (
            patch(
                "quickscale_core.dr_engine._restore._cross_database"
                ".resolve_cross_database_history",
                return_value=cross_database_history,
            ),
            patch(
                "quickscale_core.dr_engine._restore._purge_replay"
                ".prepare_recorded_purge_history",
                side_effect=lambda: inside("prepare"),
            ),
        ):
            result = _restore._execute_restore_for_resolved_source(
                _file_restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=runner,
                recorded_migration_hashes=module_hashes,
                recorded_manifest_version=2,
                recorded_project_migration_hashes={},
                recovery_point=NOW,
                post_restore=lambda: inside("migrate"),
            )

    assert result.executed is True
    assert order == [
        "refresh",
        "list",
        "marker",
        "restore",
        "prepare",
        "migrate",
        "refresh",
        "replay",
        "clear",
    ]
    # The successful restore released the lease.
    with lifecycle_lease(tmp_path, _CATALOG_SETTINGS):
        pass


def test_reapply_failure_leaves_the_marker_set(tmp_path: Path) -> None:
    clearer = MagicMock()
    reapply = MagicMock(side_effect=BackupError("re-application failed"))
    with _patched_restore(
        tmp_path,
        decisions=[_decision((_record(),)), _decision((_record(),))],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        reapply=reapply,
        clearer=clearer,
    ):
        with pytest.raises(BackupError, match="re-application failed"):
            _restore._execute_restore_for_resolved_source(
                _restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
            )

    clearer.assert_not_called()


def test_marker_clear_failure_is_a_backup_error(tmp_path: Path) -> None:
    clearer = MagicMock(side_effect=BackupError("marker could not be cleared"))
    with _patched_restore(
        tmp_path,
        decisions=[_decision((_record(),)), _decision((_record(),))],
        result=RestoreResult(executed=True, dry_run=False, message="done"),
        clearer=clearer,
    ):
        with pytest.raises(BackupError, match="marker could not be cleared"):
            _restore._execute_restore_for_resolved_source(
                _restore_source(tmp_path),
                confirmation="dump",
                dry_run=False,
                allow_production=False,
                shell_runner=None,
                recovery_point=NOW,
            )


def test_marker_clear_failure_keeps_the_reconciliation_instruction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A finalizer failure keeps the stage and report instruction, not raw text."""
    monkeypatch.setattr(
        "quickscale_core.dr_engine._purge_replay.clear_purge_history_replay_pending",
        MagicMock(side_effect=PurgeAuthorityError("owner raw detail")),
    )

    with pytest.raises(BackupError) as caught:
        _purge_replay.clear_replay_pending((), {})

    message = str(caught.value)
    assert "replay-pending marker could not be cleared" in message
    assert "quickscale_orgs_reconcile_restore" in message
    assert "owner raw detail" not in message


def test_marker_is_recorded_when_no_history_is_known(tmp_path: Path) -> None:
    """A restore-level marker exists even when no purge row is known."""
    marker = MagicMock()
    result = RestoreResult(executed=True, dry_run=False, message="done")

    def execute(*_args: object, **kwargs: object) -> RestoreResult:
        kwargs["before_restore"]()
        return result

    with _patched_restore(
        tmp_path,
        decisions=[_decision(()), _decision(())],
        result=result,
        marker=marker,
        execute=MagicMock(side_effect=execute),
    ):
        _restore._execute_restore_for_resolved_source(
            _restore_source(tmp_path),
            confirmation="dump",
            dry_run=False,
            allow_production=False,
            shell_runner=None,
            recovery_point=NOW,
        )

    marker.assert_called_once()
    assert marker.call_args.args == ((),)
