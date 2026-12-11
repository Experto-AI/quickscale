"""Registration validation for the purge-history registry.

The validation lives beside the registry so a malformed declaration fails at
``AppConfig.ready`` time instead of producing a dump exclusion or a marker hook
that cannot match the table it is meant to protect.
"""

from __future__ import annotations

import inspect
import uuid
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from quickscale_core.purge_authority import PurgeHistoryRecord, RestoreAttempt


def _validated_purge_history_registration(
    table_name: str,
    *,
    read: Callable[[], Sequence[PurgeHistoryRecord]] | None,
    reapply: Callable[[Sequence[PurgeHistoryRecord]], None] | None,
    prepare_restore: Callable[[], None] | None,
    mark_replay_pending: (
        Callable[[Sequence[PurgeHistoryRecord]], object | None] | None
    ),
    clear_replay_pending: (Callable[[object | None, uuid.UUID | None], None] | None),
    begin_restore_attempt: Callable[[RestoreAttempt], None] | None,
    finish_restore_attempt: Callable[[RestoreAttempt, str], None] | None,
    complete_restore_attempt: Callable[[RestoreAttempt], None] | None,
    mark_on_lease: Callable[..., object] | None,
    clear_on_lease: Callable[..., None] | None,
) -> str:
    """Return the normalized table name or refuse a malformed registration."""
    normalized = _validated_table_name(table_name)
    _validate_source_hooks(read=read, reapply=reapply)
    if prepare_restore is not None and not callable(prepare_restore):
        raise TypeError("a purge-history restore preparer must be callable")
    _validate_marker_hooks(
        mark_replay_pending,
        clear_replay_pending,
        read=read,
        reapply=reapply,
    )
    _validate_attempt_hooks(
        begin_restore_attempt,
        finish_restore_attempt,
        complete_restore_attempt,
        read=read,
        reapply=reapply,
    )
    if mark_on_lease is not None or clear_on_lease is not None:
        if (
            mark_replay_pending is None
            or mark_on_lease is None
            or clear_on_lease is None
        ):
            raise TypeError(
                "lease-bound restore hooks require a complete marker and clearer pair"
            )
        for callback, count in ((mark_on_lease, 2), (clear_on_lease, 3)):
            try:
                inspect.signature(callback).bind(*([None] * count))
            except (TypeError, ValueError) as exc:
                raise TypeError(
                    "lease-bound restore hook has an invalid signature"
                ) from exc
    return normalized


def _validated_table_name(table_name: str) -> str:
    """Return the normalized registered table name or refuse it."""
    if not isinstance(table_name, str):
        raise TypeError("a purge-history table name must be a string")
    normalized = table_name.strip()
    if not normalized:
        raise ValueError("a purge-history table name must not be empty")
    return normalized


def _validate_source_hooks(
    *,
    read: Callable[[], Sequence[PurgeHistoryRecord]] | None,
    reapply: Callable[[Sequence[PurgeHistoryRecord]], None] | None,
) -> None:
    """Validate the reader/replayer pair."""
    if (read is None) != (reapply is None):
        raise TypeError(
            "a purge-history table declares both its read and reapply hooks, or neither"
        )
    if read is not None and not callable(read):
        raise TypeError("a purge-history reader must be callable")
    if reapply is not None and not callable(reapply):
        raise TypeError("a purge-history replayer must be callable")


def _validate_marker_hooks(
    mark_replay_pending: (
        Callable[[Sequence[PurgeHistoryRecord]], object | None] | None
    ),
    clear_replay_pending: (Callable[[object | None, uuid.UUID | None], None] | None),
    *,
    read: Callable[[], Sequence[PurgeHistoryRecord]] | None,
    reapply: Callable[[Sequence[PurgeHistoryRecord]], None] | None,
) -> None:
    """Validate the replay-pending marker hook pair."""
    if (mark_replay_pending is None) != (clear_replay_pending is None):
        raise TypeError(
            "a purge-history table declares both its replay-pending marker hooks, "
            "or neither"
        )
    if mark_replay_pending is not None and (read is None or reapply is None):
        raise TypeError(
            "a purge-history table declares replay-pending marker hooks only "
            "with its read and reapply hooks"
        )
    if mark_replay_pending is not None and not callable(mark_replay_pending):
        raise TypeError("a purge-history replay-pending marker must be callable")
    if clear_replay_pending is not None and not callable(clear_replay_pending):
        raise TypeError("a purge-history replay-pending clearer must be callable")
    if clear_replay_pending is not None and not _accepts_clear_arguments(
        clear_replay_pending
    ):
        raise TypeError(
            "a purge-history replay-pending clearer must accept the generation "
            "token and the completing attempt id"
        )


def _accepts_clear_arguments(callback: Callable[..., None]) -> bool:
    """Return whether a callback accepts the token and attempt-id call.

    An unreadable signature is accepted here and fails when the host calls it,
    as before.  A callable that cannot bind exactly two positional values is
    rejected at registration, before any destructive execution.
    """
    try:
        signature = inspect.signature(callback)
    except TypeError, ValueError:
        return True
    try:
        signature.bind(None, None)
    except TypeError:
        return False
    return True


def _validate_attempt_hooks(
    begin_restore_attempt: Callable[[RestoreAttempt], None] | None,
    finish_restore_attempt: Callable[[RestoreAttempt, str], None] | None,
    complete_restore_attempt: Callable[[RestoreAttempt], None] | None,
    *,
    read: Callable[[], Sequence[PurgeHistoryRecord]] | None,
    reapply: Callable[[Sequence[PurgeHistoryRecord]], None] | None,
) -> None:
    """Validate the restore-attempt evidence hook set."""
    if (begin_restore_attempt is None) != (finish_restore_attempt is None):
        raise TypeError(
            "a purge-history table declares both restore-attempt hooks, or neither"
        )
    if begin_restore_attempt is not None and (read is None or reapply is None):
        raise TypeError(
            "a purge-history table declares restore-attempt hooks only with its "
            "read and reapply hooks"
        )
    if begin_restore_attempt is not None and not callable(begin_restore_attempt):
        raise TypeError("a purge-history restore-attempt recorder must be callable")
    if finish_restore_attempt is not None and not callable(finish_restore_attempt):
        raise TypeError("a purge-history restore-attempt finisher must be callable")
    if complete_restore_attempt is not None and begin_restore_attempt is None:
        raise TypeError(
            "a purge-history table declares a restore-attempt completion only "
            "with its begin hook"
        )
    if complete_restore_attempt is not None and not callable(complete_restore_attempt):
        raise TypeError("a purge-history restore-attempt completion must be callable")
