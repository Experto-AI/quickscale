"""Database purge-history restore preflight and dry-run replay plan.

A destructive database restore or media sync can rewind the restorable state
past a completed organization purge.  The database purge-history table is the
sole authority: every dump excludes it, every capture carries its rows in the
artifact metadata, and a cross-database restore reads the source database's
current rows.  This module reconciles that history with one recovery point
before either operation starts.

The preflight deletes nothing.  It refuses a recovery point whose completed
purge history the snapshot does not already reflect when the operation cannot
re-apply it, a live purge record with no database history, or a history that
cannot be read.  A refusal also carries a dry-run replay plan: the affected
organizations, the owner-scoped media prefix each replay would own, and every
discovered ``DELETE_FILE`` obligation that participates.  Every other
organization is excluded by construction because the plan names only the
organizations whose purge the recovery point does not already reflect.

A database restore passes *replay_allowed*: a completed purge at or after the
recovery point no longer blocks when the database history records the
organization, because the restore re-applies every recorded purge inside the
same guarded operation.  A purge with no database history still blocks, as does
an unknown recovery point whose organizations have no database record.  A media
sync keeps the refusal: it does not re-apply recorded purges.

This module is Django-free.  The Django-backed discovery of installed-app
obligations, live purge tombstones, and the database history rows lives in
``_purge_barrier``.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from quickscale_core._purge_authority_types import PurgeAuthorityError
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
from quickscale_core.purge_authority import PurgeHistoryRecord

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
    """One purge the live database records as a tombstone."""

    organization_id: uuid.UUID
    purged_at: datetime


@dataclass(frozen=True)
class PurgeReplayOrganization:
    """One organization whose purge the recovery point does not reflect."""

    organization_id: uuid.UUID
    purge_ids: tuple[uuid.UUID, ...]
    completed_at: datetime
    effects_completed_at: datetime | None
    scope_prefix: str
    obligations: tuple[PurgeReplayObligation, ...]


@dataclass(frozen=True)
class PurgeReplayPlan:
    """The dry-run replay scope for one restore or media-sync recovery point.

    ``organizations`` names only the organizations whose recorded purge the
    recovery point cannot reconcile.  ``excluded_organization_ids`` names
    organizations whose purge completed before the recovery point, so this
    recovery already reflects it and replay must not touch them.  Every
    organization with no recorded purge is excluded from the plan as well.
    """

    recovery_point: datetime | None
    organizations: tuple[PurgeReplayOrganization, ...] = ()
    excluded_organization_ids: tuple[uuid.UUID, ...] = ()
    missing_organization_ids: tuple[uuid.UUID, ...] = ()
    unproven_effects_organization_ids: tuple[uuid.UUID, ...] = ()

    @property
    def included_scope_prefixes(self) -> tuple[str, ...]:
        """Return the media owner prefixes the replay plan includes."""
        return tuple(organization.scope_prefix for organization in self.organizations)


@dataclass(frozen=True)
class PurgeRestoreBarrierDecision:
    """The purge-history preflight decision for one recovery point."""

    plan: PurgeReplayPlan
    blocking_issues: tuple[str, ...] = ()
    replay_allowed: bool = False
    replay_history: tuple[PurgeHistoryRecord, ...] = ()

    @property
    def allowed(self) -> bool:
        """Return whether the recovery may proceed past the preflight."""
        return not self.blocking_issues


def _missing_organization_ids(
    recorded_purges: Sequence[RecordedPurge],
    grouped: Mapping[uuid.UUID, Sequence[PurgeHistoryRecord]],
    recovery_point: datetime | None,
    require_effects_proof: bool,
) -> tuple[uuid.UUID, ...]:
    """Return recorded purges with no database history.

    A media sync cannot prove a captured set free of a tombstoned
    organization's objects without a history row, so every live tombstone is
    missing there regardless of its purge time.  A database restore only needs
    a history row for a purge at or after the recovery point; an older purge is
    already reflected by the recovery point.
    """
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
    history: Sequence[PurgeHistoryRecord],
    *,
    recovery_point: datetime | None,
    recorded_purges: Sequence[RecordedPurge] = (),
    obligations: Sequence[PurgeReplayObligation] = (),
    require_effects_proof: bool = False,
) -> PurgeReplayPlan:
    """Build the dry-run replay plan for one recovery point.

    Groups the database history by organization and keeps only the
    organizations whose latest completed purge happened at or after the
    recovery point, or whose recovery point is unknown.  With
    *require_effects_proof* (media sync), an organization whose deferred file
    effects completed at or after the recovery point is also kept, and a purge
    with no effects completion is reported as unproven: the captured set cannot
    be proven free of its objects.  A live tombstone with no history is
    reported separately as a missing history.
    """
    _require_aware(recovery_point, label="recovery point")
    for recorded in recorded_purges:
        _require_aware(recorded.purged_at, label="recorded purge timestamp")

    grouped: dict[uuid.UUID, list[PurgeHistoryRecord]] = {}
    for record in history:
        grouped.setdefault(record.organization_id, []).append(record)
    ordered_obligations = tuple(
        sorted(obligations, key=lambda item: (item.name, item.action))
    )

    organizations: list[PurgeReplayOrganization] = []
    excluded: list[uuid.UUID] = []
    unproven_effects: list[uuid.UUID] = []
    for organization_id in sorted(grouped, key=str):
        records = grouped[organization_id]
        latest = max(records, key=lambda record: record.completed_at)
        effects_times = tuple(
            record.effects_completed_at
            for record in records
            if record.effects_completed_at is not None
        )
        effects_completed_at = max(effects_times) if effects_times else None
        unproven = require_effects_proof and effects_completed_at is None
        effects_unreflected = (
            require_effects_proof
            and effects_completed_at is not None
            and recovery_point is not None
            and effects_completed_at >= recovery_point
        )
        purge_unreflected = (
            recovery_point is None or latest.completed_at >= recovery_point
        )
        if not (purge_unreflected or effects_unreflected or unproven):
            excluded.append(organization_id)
            continue
        if unproven:
            unproven_effects.append(organization_id)
        organizations.append(
            PurgeReplayOrganization(
                organization_id=organization_id,
                purge_ids=tuple(
                    sorted({record.purge_id for record in records}, key=str)
                ),
                completed_at=latest.completed_at,
                effects_completed_at=effects_completed_at,
                scope_prefix=_organization_scope_prefix(organization_id),
                obligations=ordered_obligations,
            )
        )
    organizations.sort(key=lambda item: (item.completed_at, str(item.organization_id)))

    missing = _missing_organization_ids(
        recorded_purges,
        grouped,
        recovery_point,
        require_effects_proof,
    )
    return PurgeReplayPlan(
        recovery_point=recovery_point,
        organizations=tuple(organizations),
        excluded_organization_ids=tuple(sorted(excluded, key=str)),
        missing_organization_ids=missing,
        unproven_effects_organization_ids=tuple(sorted(unproven_effects, key=str)),
    )


def evaluate_restore_purge_barrier(
    history: Sequence[PurgeHistoryRecord],
    *,
    recovery_point: datetime | None,
    recorded_purges: Sequence[RecordedPurge] = (),
    obligations: Sequence[PurgeReplayObligation] = (),
    replay_allowed: bool = False,
    require_effects_proof: bool = False,
) -> PurgeRestoreBarrierDecision:
    """Return the preflight decision for one recovery point.

    A recorded purge with no database history always blocks.  With
    *replay_allowed* (a database restore), a recovery point at or before a
    completed purge does not block because the caller re-applies every recorded
    purge afterwards.  Without it (a media sync), such a recovery point blocks
    because the operation does not re-apply recorded purges; *require_effects_proof*
    additionally refuses a purge whose deferred file deletion completed at or
    after the recovery point, or has no recorded completion, because the
    captured set cannot be proven free of its objects.
    """
    resolved_history = tuple(history)
    try:
        plan = build_restore_purge_plan(
            resolved_history,
            recovery_point=recovery_point,
            recorded_purges=recorded_purges,
            obligations=obligations,
            require_effects_proof=require_effects_proof,
        )
    except PurgeAuthorityError as exc:
        return PurgeRestoreBarrierDecision(
            plan=PurgeReplayPlan(recovery_point=recovery_point),
            blocking_issues=(str(exc),),
            replay_allowed=replay_allowed,
        )
    return PurgeRestoreBarrierDecision(
        plan=plan,
        blocking_issues=_plan_blocking_issues(
            plan,
            replay_allowed=replay_allowed,
            require_effects_proof=require_effects_proof,
        ),
        replay_allowed=replay_allowed,
        replay_history=resolved_history if replay_allowed else (),
    )


def format_purge_replay_plan(plan: PurgeReplayPlan) -> str:
    """Render one dry-run replay plan for an operator-facing refusal."""
    if not plan.organizations and not plan.missing_organization_ids:
        return ""

    pieces: list[str] = []
    for organization in plan.organizations:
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
            f"{organization.organization_id}; completed "
            f"{organization.completed_at.isoformat()}; effects "
            + (
                organization.effects_completed_at.isoformat()
                if organization.effects_completed_at is not None
                else "unproven"
            )
            + "; purges: "
            + ", ".join(str(item) for item in organization.purge_ids)
            + f"; obligations: {obligations})"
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
    message = f"{operation} blocked by the durable purge-history preflight: {detail}"
    if plan:
        message = f"{message} {plan}"
    raise BackupRestoreBlocked(message)


def _plan_blocking_issues(
    plan: PurgeReplayPlan,
    *,
    replay_allowed: bool,
    require_effects_proof: bool = False,
) -> tuple[str, ...]:
    issues: list[str] = []
    if require_effects_proof and plan.unproven_effects_organization_ids:
        issues.append(
            "the captured media cannot be proven free of purged objects "
            "because the deferred file effects are unrecorded for "
            "organization(s): "
            + ", ".join(str(item) for item in plan.unproven_effects_organization_ids)
        )
    if plan.missing_organization_ids:
        issues.append(
            "the live database records completed purge(s) with no durable "
            "purge-history row for organization(s): "
            + ", ".join(str(item) for item in plan.missing_organization_ids)
        )
    if plan.organizations and not replay_allowed:
        if plan.recovery_point is None:
            issues.append(
                "the restore source records no recovery point, so recorded purge "
                "history cannot be reconciled"
            )
        else:
            issues.append(
                "the recovery point is at or before completed purge(s) or their "
                "file effects for organization(s): "
                + ", ".join(str(item.organization_id) for item in plan.organizations)
                + "; this operation does not re-apply recorded purges"
            )
    return tuple(issues)
