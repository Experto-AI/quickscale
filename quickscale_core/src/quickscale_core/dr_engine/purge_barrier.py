"""Durable purge-authority restore preflight and dry-run replay plan.

A destructive database restore or media sync can rewind the restorable state
past a completed organization purge.  The independent purge-authority journal
(:mod:`quickscale_core.purge_authority`) survives that rewind, so this module
reconciles the journal with one recovery point before either operation starts.

The preflight deletes nothing.  It refuses a recovery point whose completed
purge history the snapshot does not already reflect, a pending or provisional
intent that cannot be proven complete, a recorded live purge with no durable
history, or an authority that cannot be read.  A refusal also carries a
dry-run replay plan: the affected organizations, the owner-scoped media prefix
each replay would own, and every discovered ``DELETE_FILE`` obligation that
participates.  Every other organization is excluded by construction because the
plan names only the organizations whose purge the recovery point does not
already reflect.

A database restore passes *replay_allowed*: a completed purge at or after the
recovery point no longer blocks when the target's database purge history
records the organization, because the restore reads that history and re-applies
every recorded purge inside the same guarded operation.  A purge with no
database history still blocks, as do a pending intent, a live tombstone with no
durable history, and an unknown recovery point whose organizations have no
database record.  A media sync keeps the refusal: it does not re-apply recorded
purges.

A tombstone heal keeps the original purge completion as its terminal time and
records its later effects completion.  The terminal therefore decides a
database recovery point, while the effects completion decides media proof: a
snapshot captured between the purge and the heal is restorable, but its media
still needs the heal's effects completion.

This module is Django-free.  The Django-backed discovery of installed-app
obligations, live purge tombstones, the database history rows, and the
authority root lives in ``_purge_barrier``.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
from quickscale_core.purge_authority import PurgeHistoryRecord
from quickscale_core._purge_authority_types import (
    PurgeAuthorityError,
    PurgeAuthorityPort,
    PurgeIntentState,
)

#: The storage owner prefix every purge replay target is scoped to.
_ORGANIZATION_SCOPE_ROOT = "org"


def _organization_scope_prefix(organization_id: uuid.UUID) -> str:
    """Return the owner-scoped media prefix one organization owns."""
    return f"{_ORGANIZATION_SCOPE_ROOT}/{organization_id.hex}/"


def _require_aware(value: datetime | None, *, label: str) -> None:
    if value is None:
        return
    if not isinstance(value, datetime):
        raise PurgeAuthorityError(f"{label} must be a datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise PurgeAuthorityError(f"{label} must be timezone-aware")


@dataclass(frozen=True)
class PurgeReplayObligation:
    """One discovered app obligation that participates in a purge replay."""

    name: str
    action: str
    executor_declared: bool


@dataclass(frozen=True)
class RecordedPurge:
    """One purge the live database records without its independent history."""

    organization_id: uuid.UUID
    purged_at: datetime


@dataclass(frozen=True)
class PurgeReplayOrganization:
    """One organization whose purge the recovery point does not reflect."""

    organization_id: uuid.UUID
    intent_ids: tuple[uuid.UUID, ...]
    recorded_at: datetime
    completed_at: datetime | None
    effects_completed_at: datetime | None
    pending: bool
    legacy: bool
    scope_prefix: str
    obligations: tuple[PurgeReplayObligation, ...]


@dataclass(frozen=True)
class PurgeReplayPlan:
    """The dry-run replay scope for one restore or media-sync recovery point.

    ``organizations`` names only the organizations whose recorded purge the
    recovery point cannot reconcile.  ``excluded_organization_ids``
    names organizations whose purge completed before the recovery point, so
    this recovery already reflects it and replay must not touch them.  Every
    organization with no recorded purge is excluded from the plan as well.
    """

    recovery_point: datetime | None
    organizations: tuple[PurgeReplayOrganization, ...] = ()
    excluded_organization_ids: tuple[uuid.UUID, ...] = ()
    pending_organization_ids: tuple[uuid.UUID, ...] = ()
    missing_organization_ids: tuple[uuid.UUID, ...] = ()
    unproven_effects_organization_ids: tuple[uuid.UUID, ...] = ()

    @property
    def included_scope_prefixes(self) -> tuple[str, ...]:
        """Return the media owner prefixes the replay plan includes."""
        return tuple(organization.scope_prefix for organization in self.organizations)


@dataclass(frozen=True)
class PurgeRestoreBarrierDecision:
    """The purge-authority preflight decision for one recovery point."""

    plan: PurgeReplayPlan
    blocking_issues: tuple[str, ...] = ()
    replay_allowed: bool = False
    replay_history: tuple[PurgeHistoryRecord, ...] = ()

    @property
    def allowed(self) -> bool:
        """Return whether the recovery may proceed past the preflight."""
        return not self.blocking_issues


@dataclass(frozen=True)
class _OrganizationTerms:
    """The replay terms one organization's journal states produce."""

    requires_replay: bool
    pending: bool
    unproven: bool
    terminal_times: tuple[datetime, ...]
    effects_times: tuple[datetime, ...]
    latest_terminal: datetime | None


def _organization_terms(
    organization_states: Sequence[Any],
    recovery_point: datetime | None,
    require_effects_proof: bool,
) -> _OrganizationTerms:
    """Return the replay terms for one organization's journal states."""
    terminal_times = tuple(
        state.terminal.completed_at
        for state in organization_states
        if state.terminal is not None
    )
    effects_times = tuple(
        state.effects.completed_at
        for state in organization_states
        if state.effects is not None
    )
    latest_terminal = max(terminal_times) if terminal_times else None
    # A pending attempt is superseded by a later terminal outcome for the
    # same organization: the retry re-ran the same idempotent effects, so
    # the later terminal proves them complete.  A pending attempt with no
    # later terminal remains unreconciled.
    pending = any(
        state.is_pending
        and (latest_terminal is None or latest_terminal < state.intent.recorded_at)
        for state in organization_states
    )
    completion_times = terminal_times + (effects_times if require_effects_proof else ())
    # A media recovery must also prove the captured set postdates the
    # deferred file effects; a terminal alone is not that proof.  A tombstone
    # heal backdates its terminal to the original purge and keeps its later
    # effects time, so the terminal bounds a database recovery point while the
    # effects bound the media capture.
    unproven = require_effects_proof and not effects_times and bool(terminal_times)
    requires_replay = (
        pending
        or unproven
        or recovery_point is None
        or any(moment >= recovery_point for moment in completion_times)
    )
    return _OrganizationTerms(
        requires_replay=requires_replay,
        pending=pending,
        unproven=unproven,
        terminal_times=terminal_times,
        effects_times=effects_times,
        latest_terminal=latest_terminal,
    )


def _plan_organization(
    organization_id: uuid.UUID,
    organization_states: Sequence[Any],
    terms: _OrganizationTerms,
    obligations: tuple[PurgeReplayObligation, ...],
) -> PurgeReplayOrganization:
    """Build one organization's replay-plan row."""
    return PurgeReplayOrganization(
        organization_id=organization_id,
        intent_ids=tuple(state.intent.intent_id for state in organization_states),
        recorded_at=min(state.intent.recorded_at for state in organization_states),
        completed_at=terms.latest_terminal,
        effects_completed_at=(
            max(terms.effects_times) if terms.effects_times else None
        ),
        pending=terms.pending,
        legacy=any(state.legacy for state in organization_states),
        scope_prefix=_organization_scope_prefix(organization_id),
        obligations=obligations,
    )


def _missing_organization_ids(
    recorded_purges: Sequence[RecordedPurge],
    grouped: Mapping[uuid.UUID, Any],
    recovery_point: datetime | None,
    require_effects_proof: bool,
) -> tuple[uuid.UUID, ...]:
    """Return recorded purges with no independent journal history."""
    return tuple(
        sorted(
            {
                recorded.organization_id
                for recorded in recorded_purges
                if recorded.organization_id not in grouped
                and (
                    require_effects_proof
                    or recovery_point is None
                    or recorded.purged_at >= recovery_point
                )
            },
            key=str,
        )
    )


def build_restore_purge_plan(
    authority: PurgeAuthorityPort,
    *,
    recovery_point: datetime | None,
    recorded_purges: Sequence[RecordedPurge] = (),
    obligations: Sequence[PurgeReplayObligation] = (),
    require_effects_proof: bool = False,
) -> PurgeReplayPlan:
    """Build the dry-run replay plan for one recovery point.

    Reads the journal's pending, terminal, effects, and legacy history, groups
    it by organization, and keeps only the organizations whose completed purge
    happened at or after the recovery point, whose intent is still pending or
    provisional, or whose recovery point is unknown.  A pending attempt with a
    later terminal outcome for the same organization is superseded by that
    terminal, because the retry re-ran the same idempotent effects.

    With *require_effects_proof* (media sync), an organization with a recorded
    purge but no durable file-effects completion is also kept: the captured
    media cannot be proven free of its objects even when the terminal predates
    the recovery point.  A healed terminal keeps the original purge completion
    and its later effects completion, so a database plan treats the purge as
    predating the recovery point while a media plan still refuses a capture
    that predates the heal.  Raises :class:`PurgeAuthorityError` when the
    authority cannot be read.
    """
    _require_aware(recovery_point, label="recovery point")
    for recorded in recorded_purges:
        _require_aware(recorded.purged_at, label="recorded purge timestamp")

    states = (
        *authority.read_pending(),
        *authority.read_terminal(),
        *authority.read_legacy_terminal(),
        *authority.read_legacy_provisional(),
    )
    grouped = _group_states(states)
    ordered_obligations = tuple(
        sorted(obligations, key=lambda item: (item.name, item.action))
    )

    organizations: list[PurgeReplayOrganization] = []
    excluded: list[uuid.UUID] = []
    pending: list[uuid.UUID] = []
    unproven_effects: list[uuid.UUID] = []
    for organization_id in sorted(
        grouped, key=lambda value: _organization_sort_key(grouped, value)
    ):
        organization_states = grouped[organization_id]
        terms = _organization_terms(
            organization_states, recovery_point, require_effects_proof
        )
        if terms.pending:
            pending.append(organization_id)
        if terms.unproven:
            unproven_effects.append(organization_id)
        if not terms.requires_replay:
            excluded.append(organization_id)
            continue
        organizations.append(
            _plan_organization(
                organization_id,
                organization_states,
                terms,
                ordered_obligations,
            )
        )

    missing = _missing_organization_ids(
        recorded_purges, grouped, recovery_point, require_effects_proof
    )
    return PurgeReplayPlan(
        recovery_point=recovery_point,
        organizations=tuple(organizations),
        excluded_organization_ids=tuple(sorted(excluded, key=str)),
        pending_organization_ids=tuple(sorted(pending, key=str)),
        missing_organization_ids=missing,
        unproven_effects_organization_ids=tuple(sorted(unproven_effects, key=str)),
    )


def evaluate_restore_purge_barrier(
    authority: PurgeAuthorityPort | None,
    *,
    recovery_point: datetime | None,
    recorded_purges: Sequence[RecordedPurge] = (),
    obligations: Sequence[PurgeReplayObligation] = (),
    require_effects_proof: bool = False,
    replay_allowed: bool = False,
    durable_history: Sequence[PurgeHistoryRecord] = (),
) -> PurgeRestoreBarrierDecision:
    """Return the preflight decision for one recovery point.

    A ``None`` authority is the unconfigured-process sentinel, not a configured
    project with a missing store; the Django-backed caller refuses that state
    before reaching this function.  An unreadable authority, a pending or
    provisional intent with no later terminal, a recorded purge with no
    independent history, or a recovery point at or before a completed purge all
    produce a blocking issue.

    With *replay_allowed* (a database restore), a recovery point at or before a
    completed purge no longer blocks when *durable_history* records the
    organization: the caller reads that history before ``pg_restore`` and
    re-applies every record afterwards.  A purge with no durable history still
    blocks, so a legacy journal-only purge cannot be silently resurrected.
    """
    durable_history = tuple(durable_history)
    if authority is None:
        missing = tuple(
            sorted(
                {
                    recorded.organization_id
                    for recorded in recorded_purges
                    if recovery_point is None or recorded.purged_at >= recovery_point
                },
                key=str,
            )
        )
        issues: tuple[str, ...] = ()
        if missing:
            issues = (
                "the durable purge authority is unavailable or unknown: the "
                "live database records completed purge(s) with no independent "
                "history for organization(s): "
                + ", ".join(str(item) for item in missing),
            )
        return PurgeRestoreBarrierDecision(
            plan=PurgeReplayPlan(
                recovery_point=recovery_point,
                missing_organization_ids=missing,
            ),
            blocking_issues=issues,
            replay_allowed=replay_allowed,
            replay_history=durable_history if replay_allowed else (),
        )
    try:
        plan = build_restore_purge_plan(
            authority,
            recovery_point=recovery_point,
            recorded_purges=recorded_purges,
            obligations=obligations,
            require_effects_proof=require_effects_proof,
        )
    except PurgeAuthorityError as exc:
        return PurgeRestoreBarrierDecision(
            plan=PurgeReplayPlan(recovery_point=recovery_point),
            blocking_issues=(
                f"the durable purge authority is unavailable or unknown: {exc}",
            ),
            replay_allowed=replay_allowed,
            replay_history=durable_history if replay_allowed else (),
        )
    return PurgeRestoreBarrierDecision(
        plan=plan,
        blocking_issues=_plan_blocking_issues(
            plan,
            require_effects_proof=require_effects_proof,
            replay_allowed=replay_allowed,
            durable_history=durable_history,
        ),
        replay_allowed=replay_allowed,
        replay_history=durable_history if replay_allowed else (),
    )


def format_purge_replay_plan(plan: PurgeReplayPlan) -> str:
    """Render one dry-run replay plan for an operator-facing refusal."""
    if not plan.organizations and not plan.missing_organization_ids:
        return ""

    pieces: list[str] = []
    for organization in plan.organizations:
        state = "pending" if organization.pending else "completed"
        if organization.effects_completed_at is None:
            effects_state = "effects unproven"
        else:
            effects_state = (
                f"effects completed {organization.effects_completed_at.isoformat()}"
            )
        obligations = (
            ", ".join(
                (
                    f"{item.name} ({item.action}; "
                    f"{'executor declared' if item.executor_declared else 'no executor'})"
                )
                for item in organization.obligations
            )
            or "no discovered DELETE_FILE obligation"
        )
        pieces.append(
            f"{organization.scope_prefix} (organization "
            f"{organization.organization_id}; {state}; {effects_state}; "
            f"obligations: {obligations})"
        )
    if plan.excluded_organization_ids:
        pieces.append(
            "excluded organization(s) whose purge the recovery point already "
            "reflects: "
            + ", ".join(str(item) for item in plan.excluded_organization_ids)
        )
    if plan.missing_organization_ids:
        pieces.append(
            "organization(s) with no durable purge history: "
            + ", ".join(str(item) for item in plan.missing_organization_ids)
        )
    return (
        "Dry-run purge replay plan: "
        + "; ".join(pieces)
        + ". Every organization outside the listed owner prefixes is excluded."
    )


def require_restore_purge_barrier(
    decision: PurgeRestoreBarrierDecision,
    *,
    operation: str,
) -> PurgeRestoreBarrierDecision:
    """Raise when the preflight blocks *operation*; otherwise return it."""
    if decision.allowed:
        return decision
    detail = " ".join(decision.blocking_issues)
    plan = format_purge_replay_plan(decision.plan)
    message = f"{operation} blocked by the durable purge-authority preflight: {detail}"
    if plan:
        message = f"{message} {plan}"
    raise BackupRestoreBlocked(message)


def _group_states(
    states: Sequence[PurgeIntentState],
) -> dict[uuid.UUID, tuple[PurgeIntentState, ...]]:
    grouped: dict[uuid.UUID, list[PurgeIntentState]] = {}
    for state in states:
        grouped.setdefault(state.intent.organization_id, []).append(state)
    return {
        organization_id: tuple(values) for organization_id, values in grouped.items()
    }


def _organization_sort_key(
    grouped: dict[uuid.UUID, tuple[PurgeIntentState, ...]],
    organization_id: uuid.UUID,
) -> tuple[datetime, str]:
    return (
        min(state.intent.recorded_at for state in grouped[organization_id]),
        str(organization_id),
    )


def _plan_blocking_issues(
    plan: PurgeReplayPlan,
    *,
    require_effects_proof: bool = False,
    replay_allowed: bool = False,
    durable_history: Sequence[PurgeHistoryRecord] = (),
) -> tuple[str, ...]:
    issues: list[str] = []
    if require_effects_proof and plan.unproven_effects_organization_ids:
        issues.append(
            "the captured media cannot be proven free of purged objects "
            "because the deferred file effects are unrecorded for "
            "organization(s): "
            + ", ".join(str(item) for item in plan.unproven_effects_organization_ids)
        )
    if plan.pending_organization_ids:
        issues.append(
            "pending or provisional purge intent(s) remain unreconciled for "
            "organization(s): "
            + ", ".join(str(item) for item in plan.pending_organization_ids)
        )
    if plan.missing_organization_ids:
        issues.append(
            "the live database records completed purge(s) with no durable "
            "purge-authority history for organization(s): "
            + ", ".join(str(item) for item in plan.missing_organization_ids)
        )
    durable_history_ids = {record.organization_id for record in durable_history}
    if plan.recovery_point is None and plan.organizations:
        unreplayable = tuple(
            organization.organization_id
            for organization in plan.organizations
            if organization.organization_id not in durable_history_ids
        )
        if replay_allowed:
            if unreplayable:
                issues.append(
                    "the restore source records no recovery point and the "
                    "target's database purge history does not record "
                    "organization(s): "
                    + ", ".join(str(item) for item in unreplayable)
                    + ", so their purges cannot be re-applied"
                )
        else:
            issues.append(
                "the restore source records no recovery point, so recorded purge "
                "history cannot be reconciled"
            )
    else:
        predated = tuple(
            organization.organization_id
            for organization in plan.organizations
            if plan.recovery_point is not None
            and (
                (
                    organization.completed_at is not None
                    and organization.completed_at >= plan.recovery_point
                )
                or (
                    require_effects_proof
                    and organization.effects_completed_at is not None
                    and organization.effects_completed_at >= plan.recovery_point
                )
            )
        )
        if replay_allowed:
            unreplayable = tuple(
                organization_id
                for organization_id in predated
                if organization_id not in durable_history_ids
            )
            if unreplayable:
                issues.append(
                    "the recovery point is at or before completed purge(s) or "
                    "their file effects for organization(s): "
                    + ", ".join(str(item) for item in unreplayable)
                    + "; the target's database purge history does not record "
                    "them, so they cannot be re-applied"
                )
        elif predated:
            issues.append(
                "the recovery point is at or before completed purge(s) or "
                "their file effects for organization(s): "
                + ", ".join(str(item) for item in predated)
                + "; this operation does not re-apply recorded purges"
            )
    return tuple(issues)
