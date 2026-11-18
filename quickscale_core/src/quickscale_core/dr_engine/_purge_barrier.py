"""Django-backed discovery for the durable purge-authority restore preflight.

The Django-free decision and plan live in ``purge_barrier``.  This module adds
the three project facts that module cannot know without Django: where the
project keeps its state area, which ``DELETE_FILE`` obligations the installed
apps declare, and which purges the live database still records as tombstones.

The tombstone corroboration is deliberately fail-closed: a purge recorded in
the live database whose organization has no independent journal or legacy
history cannot be proven to survive the recovery, so the preflight refuses it.
The lookup is optional by design — a project without the organizations module
installs no tombstone model and therefore records no such history.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Sequence
from datetime import datetime

import django.apps as _django_apps
import django.conf as _conf
from django.core.exceptions import AppRegistryNotReady, ImproperlyConfigured

from quickscale_core.dr_engine import _purge_replay
from quickscale_core.dr_engine import purge_barrier as _barrier
from quickscale_core._purge_authority_journal import get_purge_authority
from quickscale_core._purge_authority_types import (
    PurgeAuthorityError,
    PurgeAuthorityPort,
)
from quickscale_core.purge_authority import (
    PurgeHistoryRecord,
    read_purge_history,
)
from quickscale_core.runtime.purge_authority import (
    configured_purge_authority_directory,
    ensure_purge_authority_store,
)

_ORGANIZATION_TOMBSTONE_APP_LABEL = "quickscale_orgs"
_ORGANIZATION_TOMBSTONE_MODEL_NAME = "OrganizationTombstone"
_DELETE_FILE_ACTION = "delete-file"


def _resolve_purge_authority() -> PurgeAuthorityPort | None:
    """Return the project's authority port, or ``None`` for an unconfigured process.

    A process whose Django settings are not configured is not a recovery
    process; it reports no authority and the core evaluator lets its unit
    harness proceed.  A configured project must declare ``BASE_DIR`` and carry
    an existing (possibly empty) store: the first capture creates it, so a
    missing store in a configured project means unavailable authority rather
    than a fresh state.  A production process must also declare its journal
    directory; the settings-aware resolver refuses an undeclared or
    container-local path.
    """
    try:
        base_dir = getattr(_conf.settings, "BASE_DIR", None)
    except ImproperlyConfigured:
        return None
    if base_dir is None or not str(base_dir).strip():
        raise PurgeAuthorityError(
            "the project declares no BASE_DIR, so the durable purge-authority "
            "store cannot be located"
        )
    directory = configured_purge_authority_directory()
    try:
        directory_stat = os.stat(directory, follow_symlinks=False)
    except FileNotFoundError:
        raise PurgeAuthorityError(
            f"the durable purge-authority store is missing at {directory}; "
            "establish it from a captured recovery point before continuing"
        ) from None
    except OSError as exc:
        raise PurgeAuthorityError(
            f"the durable purge-authority store at {directory} is unavailable: {exc}"
        ) from exc
    if stat.S_ISLNK(directory_stat.st_mode) or not stat.S_ISDIR(directory_stat.st_mode):
        raise PurgeAuthorityError(
            f"the durable purge-authority path {directory} is not a directory"
        )
    return get_purge_authority(base_dir, journal_directory=directory)


def _require_purge_authority_store() -> None:
    """Refuse a resumed capture when the configured store is missing.

    A resumed capture already holds a recovery point, so it must never create
    the store or continue without one; the read-only resolver enforces the
    production declaration and the existing directory.
    """
    if _resolve_purge_authority() is None:
        raise PurgeAuthorityError(
            "the durable purge-authority store cannot be located in an "
            "unconfigured process"
        )


def _ensure_purge_authority_store(
    *,
    retained_recovery_points_provider: Callable[[], bool],
) -> None:
    """Create the empty authority store only for a project with no history.

    A project can restore only a recovery point it captured, so the first
    capture may make the independent store explicitly known-empty.  A store
    that is missing while any retained recovery point exists is not fresh
    history: it is unavailable authority, and creating it would clear the
    preflight's refusal for those older points.  The provider asks the
    persistence seam, so the answer does not depend on the current backup
    directory or remote target.
    """
    try:
        base_dir = getattr(_conf.settings, "BASE_DIR", None)
    except ImproperlyConfigured:
        return
    if base_dir is None or not str(base_dir).strip():
        # A project with no state area cannot capture a restore point, and the
        # restore preflight refuses it; the capture itself has nothing to
        # establish here.
        return
    ensure_purge_authority_store(
        retained_recovery_points=retained_recovery_points_provider()
    )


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
    require_effects_proof: bool = False,
    replay_allowed: bool = False,
    external_history: Sequence[PurgeHistoryRecord] = (),
) -> _barrier.PurgeRestoreBarrierDecision:
    """Return the preflight decision for *recovery_point* in this project.

    With *replay_allowed* the target's database purge history is read as part
    of the preflight and returned on the decision, so the caller can re-apply
    it after ``pg_restore``.  *external_history* adds history the target cannot
    hold: the artifact's captured records and, for a cross-database restore,
    the source database's current records.  The union decides which recorded
    purges the recovery point predates and which are re-applied.  An unreadable
    or missing reader fails closed as a blocking issue, before any destructive
    primitive.
    """
    try:
        authority = _resolve_purge_authority()
        recorded_purges = _collect_recorded_purges()
        history: tuple[PurgeHistoryRecord, ...] = (
            read_purge_history() if replay_allowed and authority is not None else ()
        )
        if external_history:
            history = _purge_replay.merge_purge_history(history, external_history)
        if authority is None:
            return _barrier.evaluate_restore_purge_barrier(
                None,
                recovery_point=recovery_point,
                recorded_purges=recorded_purges,
                require_effects_proof=require_effects_proof,
                replay_allowed=replay_allowed,
                durable_history=history,
            )
        preliminary = _barrier.build_restore_purge_plan(
            authority,
            recovery_point=recovery_point,
            recorded_purges=recorded_purges,
            require_effects_proof=require_effects_proof,
        )
        obligations = _collect_replay_obligations() if preliminary.organizations else ()
    except PurgeAuthorityError as exc:
        return _barrier.PurgeRestoreBarrierDecision(
            plan=_barrier.PurgeReplayPlan(recovery_point=recovery_point),
            blocking_issues=(str(exc),),
            replay_allowed=replay_allowed,
        )
    return _barrier.evaluate_restore_purge_barrier(
        authority,
        recovery_point=recovery_point,
        recorded_purges=recorded_purges,
        obligations=obligations,
        require_effects_proof=require_effects_proof,
        replay_allowed=replay_allowed,
        durable_history=history,
    )


def _require_restore_purge_barrier(
    *,
    recovery_point: datetime | None,
    operation: str,
    require_effects_proof: bool = False,
    replay_allowed: bool = False,
    external_history: Sequence[PurgeHistoryRecord] = (),
) -> _barrier.PurgeRestoreBarrierDecision:
    """Refuse *operation* when the purge-authority preflight blocks it."""
    decision = _build_restore_purge_barrier_decision(
        recovery_point=recovery_point,
        require_effects_proof=require_effects_proof,
        replay_allowed=replay_allowed,
        external_history=external_history,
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
