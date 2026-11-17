"""Isolated purge-replay acceptance harness (test support, not runtime).

No runtime module imports this module: an in-place DR restore re-applies the
target's database purge history through each owning module's registered
replayer, and media sync still refuses an unreconciled recovery point.  Test
suites use this harness to connect the installed apps' module-owned idempotent
``DELETE_FILE`` executors to the durable purge-authority port inside disposable
fixtures, proving the ordering a media replay decision depends on.

One replay attempt records a new intent before running any executor, runs each
planned obligation's executor once, and appends the deferred-file-effects
completion and terminal outcome only after every executor succeeds.  A crash
therefore leaves the attempt pending; a retry records a new intent and re-runs
the same idempotent executors, and the restore preflight reconciles the pending
attempt through the later terminal.  The harness never deletes rows and never
runs from a production path.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from quickscale_core.dr_engine.purge_barrier import PurgeReplayPlan
from quickscale_core.purge_authority import PurgeAuthorityPort, PurgeIntent
from quickscale_core.runtime.conventions import collect_capabilities

_DELETE_FILE_ACTION = "delete-file"


class PurgeReplayError(RuntimeError):
    """Raised when an isolated purge replay cannot bind or run its executors."""


@dataclass(frozen=True)
class PurgeReplayExecutor:
    """One installed app's idempotent ``DELETE_FILE`` executor."""

    name: str
    execute: Callable[[object], None]


@dataclass(frozen=True)
class PurgeReplayAttempt:
    """One completed replay attempt for one organization."""

    organization_id: uuid.UUID
    intent_id: uuid.UUID
    recorded_at: datetime
    completed_at: datetime
    obligations: tuple[str, ...]


def discover_delete_file_executors() -> tuple[PurgeReplayExecutor, ...]:
    """Return every installed app's ``DELETE_FILE`` executor, sorted by name.

    Discovery reads the same ``removal_obligations`` capability the purge
    boundary reads, so a newly installed app joins the isolated replay without
    a hand-list.  A declaration without a name or a callable executor fails
    closed instead of producing a partial binding.
    """
    try:
        entries = collect_capabilities("removal_obligations")
    except Exception as exc:
        raise PurgeReplayError(
            f"Could not discover the installed apps' purge executors: {exc}"
        ) from exc
    executors: list[PurgeReplayExecutor] = []
    for entry in entries:
        action = getattr(entry, "purge_action", None)
        if getattr(action, "value", None) != _DELETE_FILE_ACTION:
            continue
        name = str(getattr(entry, "name", "") or "").strip()
        if not name:
            raise PurgeReplayError(
                "An installed app declares a DELETE_FILE removal obligation "
                "without a name"
            )
        executor = getattr(entry, "purge_executor", None)
        if not callable(executor):
            raise PurgeReplayError(
                f"Removal obligation {name!r} declares file deletion without a "
                "callable purge_executor"
            )
        executors.append(PurgeReplayExecutor(name=name, execute=executor))
    return tuple(sorted(executors, key=lambda item: item.name))


def run_purge_replay(
    plan: PurgeReplayPlan,
    *,
    authority: PurgeAuthorityPort,
    executors: Sequence[PurgeReplayExecutor] | None = None,
    now: datetime | None = None,
) -> tuple[PurgeReplayAttempt, ...]:
    """Run one isolated replay of *plan* through *authority*.

    ``executors`` defaults to every installed app's discovered ``DELETE_FILE``
    executor.  A plan obligation with no bound executor fails before the first
    intent is recorded, so a partial replay never starts from an incomplete
    binding.  *now* is both the intent's record time and the completion time;
    pass a later value for a retry.  An executor failure propagates after the
    pending intent is recorded, and the caller may retry with a later *now*.
    """
    replay_time = _resolved_now(now)
    resolved_executors = (
        tuple(executors) if executors is not None else discover_delete_file_executors()
    )
    by_name = {executor.name: executor for executor in resolved_executors}
    if len(by_name) != len(resolved_executors):
        raise PurgeReplayError(
            "Isolated purge replay executors declare a duplicate obligation name"
        )

    planned_names = tuple(
        dict.fromkeys(
            obligation.name
            for organization in plan.organizations
            for obligation in organization.obligations
        )
    )
    missing = tuple(name for name in planned_names if name not in by_name)
    if missing:
        raise PurgeReplayError(
            "The replay plan names DELETE_FILE obligations with no discovered "
            "executor: " + ", ".join(missing)
        )

    attempts: list[PurgeReplayAttempt] = []
    for organization in plan.organizations:
        organization_names = tuple(
            obligation.name for obligation in organization.obligations
        )
        if not organization_names:
            raise PurgeReplayError(
                f"Replay plan organization {organization.organization_id} has no "
                "DELETE_FILE obligation; the isolated harness replays file effects "
                "only"
            )
        intent = PurgeIntent(
            intent_id=uuid.uuid4(),
            organization_id=organization.organization_id,
            recorded_at=replay_time,
        )
        authority.record_intent(intent)
        for name in organization_names:
            by_name[name].execute(organization.organization_id)
        authority.mark_effects_complete(intent, completed_at=replay_time)
        authority.mark_terminal(intent, completed_at=replay_time)
        attempts.append(
            PurgeReplayAttempt(
                organization_id=organization.organization_id,
                intent_id=intent.intent_id,
                recorded_at=replay_time,
                completed_at=replay_time,
                obligations=organization_names,
            )
        )
    return tuple(attempts)


def _resolved_now(value: datetime | None) -> datetime:
    """Return an aware replay time, refusing a naive or unrelated value."""
    if value is None:
        return datetime.now(timezone.utc)
    if not isinstance(value, datetime):
        raise PurgeReplayError(
            f"replay time must be a datetime, got {type(value).__name__}"
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise PurgeReplayError("replay time must be timezone-aware")
    return value
