"""Restore-hook failure tests for the database purge-history registry."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import datetime, timezone

import pytest

from quickscale_core import purge_authority
from quickscale_core.purge_authority import (
    PurgeAuthorityError,
    PurgeHistoryRecord,
    RestoreAttempt,
)

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)
NAIVE = datetime(2026, 11, 17, 12, 0)  # noqa: DTZ001 - deliberately naive


def _record(
    table_name: str = "history",
    *,
    organization_id: object | None = None,
    purge_id: object | None = None,
    completed_at: datetime = NOW,
    effects_completed_at: datetime | None = None,
) -> PurgeHistoryRecord:
    return PurgeHistoryRecord(
        table_name=table_name,
        organization_id=organization_id or uuid.uuid4(),  # type: ignore[arg-type]
        purge_id=purge_id or uuid.uuid4(),  # type: ignore[arg-type]
        completed_at=completed_at,
        effects_completed_at=effects_completed_at,
    )


def _attempt() -> RestoreAttempt:
    return RestoreAttempt(
        attempt_id=uuid.uuid4(),
        started_at=NOW,
        source="source-database",
        target_database="target-database",
    )


def _read() -> tuple[PurgeHistoryRecord, ...]:
    return ()


def _reapply(_records: object) -> None:
    return None


def _marker(_records: object) -> object:
    return "generation-token"


def _clearer(_token: object, _attempt_id: uuid.UUID | None) -> None:
    return None


@pytest.fixture(autouse=True)
def _isolated_registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep one test's registration out of every other test's dump command."""
    monkeypatch.setattr(purge_authority, "_PURGE_HISTORY_TABLES", set())
    monkeypatch.setattr(purge_authority, "_PURGE_HISTORY_SOURCES", {})
    monkeypatch.setattr(purge_authority, "_DUMP_EXCLUDED_TABLES", set())
    yield


def test_dump_excluded_table_validation() -> None:
    """A dump exclusion needs a non-empty string name like every other table."""
    with pytest.raises(TypeError, match="dump-excluded table name must be a string"):
        purge_authority.register_dump_excluded_table(42)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="must not be empty"):
        purge_authority.register_dump_excluded_table("   ")

    purge_authority.register_dump_excluded_table("  control_evidence  ")

    assert purge_authority.registered_dump_excluded_tables() == ("control_evidence",)


def test_history_record_must_be_bound_to_its_table() -> None:
    """A reader may not return a record owned by another table."""
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (_record("other_history"),),
        reapply=_reapply,
    )

    with pytest.raises(PurgeAuthorityError, match="bound to"):
        purge_authority.read_purge_history()


def test_history_record_must_name_an_organization_uuid() -> None:
    """A record without an organization UUID cannot scope a purge."""
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (_record(organization_id="not-a-uuid"),),
        reapply=_reapply,
    )

    with pytest.raises(PurgeAuthorityError, match="no organization UUID"):
        purge_authority.read_purge_history()


def test_history_record_must_name_a_purge_uuid() -> None:
    """A record without a purge UUID cannot identify the completed purge."""
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (_record(purge_id="not-a-uuid"),),
        reapply=_reapply,
    )

    with pytest.raises(PurgeAuthorityError, match="no purge UUID"):
        purge_authority.read_purge_history()


def test_history_record_effects_time_must_be_aware() -> None:
    """A naive effects completion cannot prove a media deletion time."""
    purge_authority.register_purge_history_table(
        "history",
        read=lambda: (_record(effects_completed_at=NAIVE),),
        reapply=_reapply,
    )

    with pytest.raises(PurgeAuthorityError, match="effects completion time"):
        purge_authority.read_purge_history()


def test_prepare_restore_reraises_the_owners_safe_error() -> None:
    """An owner's own safe failure is not wrapped as a driver diagnostic."""

    def _refuse() -> None:
        raise PurgeAuthorityError("owner refused the reconcile")

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        prepare_restore=_refuse,
    )

    with pytest.raises(PurgeAuthorityError, match="owner refused the reconcile"):
        purge_authority.prepare_purge_history_restore()


def test_attempt_hooks_are_skipped_when_not_declared() -> None:
    """A source without evidence hooks ignores the attempt callbacks."""
    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
    )

    purge_authority.begin_restore_attempt(_attempt())
    purge_authority.finish_restore_attempt(_attempt(), "failed")
    purge_authority.complete_restore_attempt(_attempt())


def test_begin_attempt_reraises_the_owners_safe_error() -> None:
    """A begin hook's own safe failure is not wrapped."""

    def _began(_attempt: RestoreAttempt) -> None:
        raise PurgeAuthorityError("evidence table unavailable")

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        begin_restore_attempt=_began,
        finish_restore_attempt=lambda attempt, detail: None,
    )

    with pytest.raises(PurgeAuthorityError, match="evidence table unavailable"):
        purge_authority.begin_restore_attempt(_attempt())


def test_begin_attempt_wraps_an_unclassified_failure() -> None:
    """A driver failure is reported without its raw diagnostics."""

    def _began(_attempt: RestoreAttempt) -> None:
        raise RuntimeError("connection string leaked")

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        begin_restore_attempt=_began,
        finish_restore_attempt=lambda attempt, detail: None,
    )

    with pytest.raises(PurgeAuthorityError, match="could not be recorded") as excinfo:
        purge_authority.begin_restore_attempt(_attempt())

    assert "connection string leaked" not in str(excinfo.value)


def test_finish_attempt_reraises_and_wraps() -> None:
    """A finisher's safe failure passes through; an unclassified one is wrapped."""

    def _refuse(_attempt: RestoreAttempt, _detail: str) -> None:
        raise PurgeAuthorityError("owner recording refused")

    def _break(_attempt: RestoreAttempt, _detail: str) -> None:
        raise RuntimeError("driver fault")

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        begin_restore_attempt=lambda attempt: None,
        finish_restore_attempt=_refuse,
    )
    with pytest.raises(PurgeAuthorityError, match="owner recording refused"):
        purge_authority.finish_restore_attempt(_attempt(), "failed")

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        begin_restore_attempt=lambda attempt: None,
        finish_restore_attempt=_break,
    )
    with pytest.raises(PurgeAuthorityError, match="could not be recorded"):
        purge_authority.finish_restore_attempt(_attempt(), "failed")


def test_complete_attempt_reraises_and_wraps() -> None:
    """A completion's safe failure passes through; an unclassified one is wrapped."""

    def _refuse(_attempt: RestoreAttempt) -> None:
        raise PurgeAuthorityError("owner completion refused")

    def _break(_attempt: RestoreAttempt) -> None:
        raise RuntimeError("driver fault")

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        begin_restore_attempt=lambda attempt: None,
        finish_restore_attempt=lambda attempt, detail: None,
        complete_restore_attempt=_refuse,
    )
    with pytest.raises(PurgeAuthorityError, match="owner completion refused"):
        purge_authority.complete_restore_attempt(_attempt())

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        begin_restore_attempt=lambda attempt: None,
        finish_restore_attempt=lambda attempt, detail: None,
        complete_restore_attempt=_break,
    )
    with pytest.raises(PurgeAuthorityError, match="could not be recorded"):
        purge_authority.complete_restore_attempt(_attempt())


def test_reapply_reraises_the_owners_safe_error() -> None:
    """A replayer's own safe failure is not wrapped."""

    def _refuse(_records: object) -> None:
        raise PurgeAuthorityError("owner reapply refused")

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_refuse,
    )

    with pytest.raises(PurgeAuthorityError, match="owner reapply refused"):
        purge_authority.reapply_purge_history((_record(),))


def test_marker_without_lease_hooks_cannot_finalize_on_the_lease() -> None:
    """A marker writer that has no lease path refuses a lease-bound restore."""
    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        mark_replay_pending=_marker,
        clear_replay_pending=_clearer,
    )

    with pytest.raises(PurgeAuthorityError, match="cannot finalize on the restore"):
        purge_authority.mark_purge_history_replay_pending(
            (), lease_cursor=object(), attempt=_attempt()
        )


def test_marker_records_the_lease_generation_token() -> None:
    """A lease-bound marker returns the generation the clearer later receives."""
    calls: list[tuple[object, RestoreAttempt]] = []

    def _mark_on_lease(cursor: object, attempt: RestoreAttempt) -> object:
        calls.append((cursor, attempt))
        return "lease-token"

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        mark_replay_pending=_marker,
        clear_replay_pending=_clearer,
        mark_on_lease=_mark_on_lease,
        clear_on_lease=lambda cursor, token, attempt_id: None,
    )
    attempt = _attempt()

    tokens = purge_authority.mark_purge_history_replay_pending(
        (), lease_cursor=object(), attempt=attempt
    )

    assert tokens == {"history": "lease-token"}
    assert calls[0][1] is attempt


def test_marker_reraises_the_lease_writers_safe_error() -> None:
    """A lease writer's own safe failure is not wrapped."""

    def _refuse(_cursor: object, _attempt: RestoreAttempt) -> object:
        raise PurgeAuthorityError("lease marker refused")

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        mark_replay_pending=_marker,
        clear_replay_pending=_clearer,
        mark_on_lease=_refuse,
        clear_on_lease=lambda cursor, token, attempt_id: None,
    )

    with pytest.raises(PurgeAuthorityError, match="lease marker refused"):
        purge_authority.mark_purge_history_replay_pending(
            (), lease_cursor=object(), attempt=_attempt()
        )


def test_clear_refuses_an_unregistered_table() -> None:
    """A record whose table is no longer registered cannot be cleared."""
    with pytest.raises(PurgeAuthorityError, match="no longer registered"):
        purge_authority.clear_purge_history_replay_pending(
            (_record("gone_history"),), {}
        )


def test_clear_refuses_a_table_without_a_clearer() -> None:
    """Known records require a clearer so an interrupted restore stays visible."""
    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
    )

    with pytest.raises(PurgeAuthorityError, match="declares no replay-pending clearer"):
        purge_authority.clear_purge_history_replay_pending((_record(),), {})


def test_clear_uses_the_lease_clearer() -> None:
    """A lease-bound clear receives the cursor, generation and attempt id."""
    calls: list[tuple[object, object | None, uuid.UUID | None]] = []

    def _clear_on_lease(
        cursor: object, token: object | None, attempt_id: uuid.UUID | None
    ) -> None:
        calls.append((cursor, token, attempt_id))

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        mark_replay_pending=_marker,
        clear_replay_pending=_clearer,
        mark_on_lease=lambda cursor, attempt: "lease-token",
        clear_on_lease=_clear_on_lease,
    )
    cursor = object()
    attempt_id = uuid.uuid4()

    purge_authority.clear_purge_history_replay_pending(
        (),
        {"history": "lease-token"},
        attempt_id,
        lease_cursor=cursor,
    )

    assert calls == [(cursor, "lease-token", attempt_id)]


def test_clear_without_a_lease_clearer_cannot_finalize_on_the_lease() -> None:
    """A source that declares no lease clearer refuses the lease-bound clear."""
    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        mark_replay_pending=_marker,
        clear_replay_pending=_clearer,
    )

    with pytest.raises(PurgeAuthorityError, match="cannot finalize on the restore"):
        purge_authority.clear_purge_history_replay_pending(
            (), {"history": "token"}, uuid.uuid4(), lease_cursor=object()
        )


def test_clear_reraises_and_wraps_clearer_failures() -> None:
    """A clearer's safe failure passes through; an unclassified one is wrapped."""

    def _refuse(_token: object, _attempt_id: uuid.UUID | None) -> None:
        raise PurgeAuthorityError("owner clear refused")

    def _break(_token: object, _attempt_id: uuid.UUID | None) -> None:
        raise RuntimeError("driver fault")

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        mark_replay_pending=_marker,
        clear_replay_pending=_refuse,
    )
    with pytest.raises(PurgeAuthorityError, match="owner clear refused"):
        purge_authority.clear_purge_history_replay_pending((), {})

    purge_authority.register_purge_history_table(
        "history",
        read=_read,
        reapply=_reapply,
        mark_replay_pending=_marker,
        clear_replay_pending=_break,
    )
    with pytest.raises(PurgeAuthorityError, match="could not be cleared"):
        purge_authority.clear_purge_history_replay_pending((), {})
