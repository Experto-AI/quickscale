"""Django-backed discovery for the database purge-history restore preflight.

The Django-free decision and plan live in ``purge_barrier``.  This module adds
the three project facts that module cannot know without Django: the registered
database purge-history rows, which ``DELETE_FILE`` obligations the installed
apps declare, and which purges the live database still records as tombstones.

The tombstone corroboration is deliberately fail-closed: a purge recorded in the
live database whose organization has no registered database history cannot be
proven to survive the recovery, so the preflight refuses it.  The lookup is
optional by design — a project without the organizations module installs no
tombstone model and therefore records no such history.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import django.apps as _django_apps
import django.conf as _conf
from django.core.exceptions import AppRegistryNotReady, ImproperlyConfigured

from quickscale_core._purge_authority_types import PurgeAuthorityError
from quickscale_core.dr_engine import _purge_replay
from quickscale_core.dr_engine import purge_barrier as _barrier
from quickscale_core.purge_authority import PurgeHistoryRecord

_ORGANIZATION_TOMBSTONE_APP_LABEL = "quickscale_orgs"
_ORGANIZATION_TOMBSTONE_MODEL_NAME = "OrganizationTombstone"
_DELETE_FILE_ACTION = "delete-file"


def _collect_history() -> tuple[PurgeHistoryRecord, ...]:
    """Return every registered database purge-history row, or refuse.

    A process whose Django settings are not configured is not a recovery
    process, so it reports no history and the core evaluator lets its unit
    harness proceed.  A configured project reads every registered table; an
    unreadable or missing reader raises :class:`PurgeAuthorityError`, so the
    preflight refuses before any destructive step instead of reading a partial
    history as a complete one.
    """
    try:
        configured = bool(getattr(_conf.settings, "configured", False))
    except ImproperlyConfigured:
        return ()
    if not configured:
        return ()
    from quickscale_core.purge_authority import read_purge_history

    return read_purge_history()


def _collect_recorded_purges() -> tuple[_barrier.RecordedPurge, ...]:
    """Return every purge the live database records as a tombstone.

    A missing organizations module or model means the project records no live
    purge tombstones.  A present model that cannot be read fails closed: the
    preflight cannot prove what must survive the recovery.
    """
    try:
        model = _django_apps.apps.get_model(
            _ORGANIZATION_TOMBSTONE_APP_LABEL,
            _ORGANIZATION_TOMBSTONE_MODEL_NAME,
        )
    except LookupError, AppRegistryNotReady:
        return ()
    try:
        rows = tuple(model.objects.values_list("organization_id", "purged_at"))
    except Exception as exc:
        raise PurgeAuthorityError(
            f"Could not read the live recorded purge history: {exc}"
        ) from exc
    return tuple(
        _barrier.RecordedPurge(
            organization_id=organization_id,
            purged_at=purged_at,
        )
        for organization_id, purged_at in rows
    )


def _collect_replay_obligations() -> tuple[_barrier.PurgeReplayObligation, ...]:
    """Discover the installed apps' ``DELETE_FILE`` replay obligations.

    The declarations arrive through the shared core capability helper, so a
    newly installed app participates without a hand-list.  A malformed or
    unreadable declaration fails closed instead of producing a partial plan.
    """
    from quickscale_core.runtime.conventions import collect_capabilities

    try:
        entries = collect_capabilities("removal_obligations")
    except Exception as exc:
        raise PurgeAuthorityError(
            f"Could not discover purge replay obligations: {exc}"
        ) from exc
    obligations: list[_barrier.PurgeReplayObligation] = []
    for entry in entries:
        action = getattr(entry, "purge_action", None)
        action_value = getattr(action, "value", None)
        if action_value != _DELETE_FILE_ACTION:
            continue
        name = str(getattr(entry, "name", "") or "").strip()
        if not name:
            raise PurgeAuthorityError(
                "A DELETE_FILE removal obligation declares no name"
            )
        obligations.append(
            _barrier.PurgeReplayObligation(
                name=name,
                action=_DELETE_FILE_ACTION,
                executor_declared=callable(getattr(entry, "purge_executor", None)),
            )
        )
    return tuple(sorted(obligations, key=lambda item: item.name))


def _build_restore_purge_barrier_decision(
    *,
    recovery_point: datetime | None,
    replay_allowed: bool = False,
    require_effects_proof: bool = False,
    external_history: Sequence[PurgeHistoryRecord] = (),
    external_recorded_purges: Sequence[_barrier.RecordedPurge] = (),
) -> _barrier.PurgeRestoreBarrierDecision:
    """Return the preflight decision for *recovery_point* in this project.

    The registered database history is the authority.  *external_history* adds
    history the target cannot hold: the artifact's captured records and, for a
    cross-database restore, the source database's current records.  The union
    decides which recorded purges the recovery point predates and which are
    re-applied.  An unreadable or missing reader fails closed as a blocking
    issue, before any destructive primitive.
    """
    try:
        history = _collect_history()
        recorded_purges = (
            *_collect_recorded_purges(),
            *external_recorded_purges,
        )
        if external_history:
            history = _purge_replay.merge_purge_history(history, external_history)
        obligations = _collect_replay_obligations() if history else ()
    except PurgeAuthorityError as exc:
        return _barrier.PurgeRestoreBarrierDecision(
            plan=_barrier.PurgeReplayPlan(recovery_point=recovery_point),
            blocking_issues=(
                f"the durable purge-history authority is unavailable or unknown: {exc}",
            ),
            replay_allowed=replay_allowed,
        )
    return _barrier.evaluate_restore_purge_barrier(
        history,
        recovery_point=recovery_point,
        recorded_purges=recorded_purges,
        obligations=obligations,
        replay_allowed=replay_allowed,
        require_effects_proof=require_effects_proof,
    )


def _require_restore_purge_barrier(
    *,
    recovery_point: datetime | None,
    operation: str,
    replay_allowed: bool = False,
    require_effects_proof: bool = False,
    external_history: Sequence[PurgeHistoryRecord] = (),
    external_recorded_purges: Sequence[_barrier.RecordedPurge] = (),
) -> _barrier.PurgeRestoreBarrierDecision:
    """Refuse *operation* when the purge-history preflight blocks it."""
    decision = _build_restore_purge_barrier_decision(
        recovery_point=recovery_point,
        replay_allowed=replay_allowed,
        require_effects_proof=require_effects_proof,
        external_history=external_history,
        external_recorded_purges=external_recorded_purges,
    )
    return _barrier.require_restore_purge_barrier(decision, operation=operation)


def _recovery_point_or_none(value: object) -> datetime | None:
    """Return an aware datetime unchanged, else ``None``.

    A capture time from a persisted record or report is only usable for the
    preflight when it is timezone-aware; an unknown value stays unknown so the
    barrier refuses a project with recorded purge history.
    """
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value
    return None
