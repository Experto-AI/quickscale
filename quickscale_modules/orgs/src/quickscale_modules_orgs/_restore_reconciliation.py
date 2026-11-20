"""Reconcile an interrupted restore's replay marker from per-attempt evidence.

A restore writes the restore-level replay-pending row immediately before
``pg_restore`` and clears it only after every recorded purge is re-applied.  A
runner failure leaves that row set, so the orgs system check reports
``quickscale_orgs.E005`` and the pre-deploy ``migrate`` refuses to run.  A
non-zero ``pg_restore`` exit does not prove a rollback: the transaction may have
committed while its acknowledgement was lost, and a completed attempt can
leave the identical marker state.

This module records additive evidence for each attempt and a target-database
commit probe.  The probe is a row in Django's migration recorder table, which
every QuickScale dump carries; ``pg_restore --clean --single-transaction``
drops and recreates that table inside its transaction, so a surviving probe
proves the transaction did not commit, while a missing probe proves (or cannot
exclude) a commit.  The host verifies that the archive carries a table
*definition* for the exact schema-qualified recorder relation first; otherwise
the evidence says the probe is unsupported and an operator cannot clear the
marker from it.

Every attempt is a row in a dump-excluded table, so a retry never erases an
earlier unresolved attempt.  A fully successful retry under the target lifecycle
lease discharges those earlier attempts instead: it records each one that
started before it as ``superseded`` by the completing attempt.  The recorder
and finisher hooks are called by the DR engine around ``pg_restore``.  They
never clear the marker.  An operator command reads the chain, and its explicit
clear action takes the target lifecycle lease, rechecks the current attempt,
every earlier attempt's outcome, the full recorded history and the
live-organization (E006) invariant, and clears the marker and probes atomically
only when the latest attempt is a proved rollback with a surviving current
probe and every earlier attempt is resolved.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any

from django.db import DatabaseError, connection, connections
from django.db.migrations.recorder import MigrationRecorder
from django.utils import timezone as django_timezone

from quickscale_core.runtime import PurgeAuthorityError, RestoreAttempt

from quickscale_modules_orgs._lifecycle import lifecycle_operation_lease
from quickscale_modules_orgs._purge_history import (
    REPLAY_PENDING_ORGANIZATION_ID,
    RESTORE_PROBE_APP,
    _configured_base_dir,
)
from quickscale_modules_orgs._reconciliation_clear import (
    clear_reconciled_replay_marker,
)
from quickscale_modules_orgs.models import (
    Organization,
    OrganizationPurgeHistory,
    OrganizationRestoreAttempt,
    RESOLVED_RESTORE_ATTEMPT_OUTCOMES,
    RESTORE_ATTEMPT_OUTCOME_COMMITTED,
    RESTORE_ATTEMPT_OUTCOME_COMPLETED,
    RESTORE_ATTEMPT_OUTCOME_NOT_STARTED,
    RESTORE_ATTEMPT_OUTCOME_PREPARING,
    RESTORE_ATTEMPT_OUTCOME_ROLLED_BACK,
    RESTORE_ATTEMPT_OUTCOME_STARTED,
    RESTORE_ATTEMPT_OUTCOME_SUPERSEDED,
    RESTORE_ATTEMPT_OUTCOME_UNKNOWN,
    TERMINAL_RESTORE_ATTEMPT_OUTCOMES,
)


#: The migration recorder table every QuickScale dump carries and
#: ``pg_restore --clean`` replaces inside its single transaction.
RESTORE_PROBE_TABLE = "django_migrations"

_TERMINAL_ROLLBACK = RESTORE_ATTEMPT_OUTCOME_ROLLED_BACK
_DETAIL_LIMIT = 2000


@dataclass(frozen=True)
class RestoreHistoryEntry:
    """One recorded purge the attempt's marker is about to write.

    All four authoritative fields are kept: a journal import can change either
    completion time without changing the organization or purge identity, and
    the clear must refuse that drift.
    """

    organization_id: uuid.UUID
    purge_id: uuid.UUID
    completed_at: datetime
    effects_completed_at: datetime | None

    def as_payload(self) -> dict[str, Any]:
        """Return the JSON payload stored on the attempt row."""
        return {
            "organization_id": str(self.organization_id),
            "purge_id": str(self.purge_id),
            "completed_at": self.completed_at.astimezone(timezone.utc).isoformat(),
            "effects_completed_at": (
                self.effects_completed_at.astimezone(timezone.utc).isoformat()
                if self.effects_completed_at is not None
                else None
            ),
        }

    @classmethod
    def from_payload(cls, entry: object) -> RestoreHistoryEntry | None:
        """Parse one stored history entry, or return ``None`` when malformed."""
        if not isinstance(entry, Mapping):
            return None
        try:
            completed_at = _parse_datetime(
                entry["completed_at"],
                allow_none=False,
            )
            return cls(
                organization_id=uuid.UUID(str(entry["organization_id"])),
                purge_id=uuid.UUID(str(entry["purge_id"])),
                completed_at=_require_datetime(completed_at),
                effects_completed_at=_parse_datetime(
                    entry["effects_completed_at"],
                    allow_none=True,
                ),
            )
        except KeyError, TypeError, ValueError:
            return None


@dataclass(frozen=True)
class RestoreAttemptEvidence:
    """The durable evidence one restore attempt recorded for its target.

    ``probe_supported`` says the host verified the archive carried a definition
    for the exact recorder relation; ``probe_name`` identifies the probe row.
    ``outcome`` is ``preparing`` before the probe is written, ``started`` once
    both the evidence and probe are durable, ``rolled_back``/``committed`` when
    the finisher could read the probe, ``unknown`` when it could not,
    ``completed`` after a successful restore, and ``superseded`` when a later
    successful restore discharged it.  ``completed`` and ``superseded`` are
    terminal for the evidence writers.
    ``legacy_marker`` says the first attempt of this chain began on a marker
    that predated the evidence table, so its earlier outcome is unproved.
    """

    attempt_id: uuid.UUID
    started_at: datetime
    finished_at: datetime | None
    source: str
    target_database: str
    cross_database: bool
    forward: bool
    probe_supported: bool
    probe_name: str
    outcome: str
    detail: str
    probe_found: bool | None
    legacy_marker: bool
    history: tuple[RestoreHistoryEntry, ...]

    @classmethod
    def from_model(cls, row: OrganizationRestoreAttempt) -> RestoreAttemptEvidence:
        """Return the evidence a stored attempt row carries."""
        history: list[RestoreHistoryEntry] = []
        for entry in row.history or []:
            parsed = RestoreHistoryEntry.from_payload(entry)
            if parsed is None:
                raise ValueError(
                    f"restore attempt {row.attempt_id} carries an unreadable "
                    "history snapshot"
                )
            history.append(parsed)
        return cls(
            attempt_id=row.attempt_id,
            started_at=row.started_at,
            finished_at=row.finished_at,
            source=row.source,
            target_database=row.target_database,
            cross_database=row.cross_database,
            forward=row.forward,
            probe_supported=row.probe_supported,
            probe_name=row.probe_name,
            outcome=row.outcome,
            detail=row.detail,
            probe_found=row.probe_found,
            legacy_marker=row.legacy_marker,
            history=tuple(history),
        )


def _supersede_problem(
    *,
    started_at: datetime,
    finished_at: datetime | None,
    outcome: str,
    cross_database: bool,
    retry_started_at: datetime,
) -> str | None:
    """Return why an existing attempt blocks a retry, or ``None``.

    The preflight, the finalizer and the reconciliation report share this one
    predicate so their advice cannot disagree.  A row that started at or after
    the retry would sort ahead of it; a resolved row is otherwise harmless; an
    unfinished row may still be writing because the lease does not fence the
    runner; an unresolved copy has no verified source binding; and a row that
    finished after the retry started could have written later.
    """
    if started_at >= retry_started_at:
        return (
            "An earlier restore attempt did not start before this restore; "
            "its marker and evidence were kept."
        )
    if outcome in RESOLVED_RESTORE_ATTEMPT_OUTCOMES:
        return None
    if finished_at is None or outcome not in {
        RESTORE_ATTEMPT_OUTCOME_COMMITTED,
        RESTORE_ATTEMPT_OUTCOME_UNKNOWN,
    }:
        return (
            "An earlier restore attempt has not finished; its marker and "
            "evidence were kept."
        )
    if cross_database:
        return (
            "An earlier cross-database restore attempt's source history is "
            "not reconciled; its marker and evidence were kept."
        )
    if finished_at >= retry_started_at:
        return (
            "An earlier restore attempt finished after this restore started; "
            "its marker and evidence were kept."
        )
    return None


def _attempt_probe_supported(attempt: RestoreAttempt) -> bool:
    """Return whether the archive replaces the exact recorder relation."""
    relation = _probe_relation()
    return bool(
        attempt.archive_tables is not None
        and relation is not None
        and relation in attempt.archive_tables
    )


def _attempt_history(attempt: RestoreAttempt) -> tuple[RestoreHistoryEntry, ...]:
    """Return this table's authoritative history snapshot in stable order."""
    table_name = OrganizationPurgeHistory._meta.db_table
    return tuple(
        sorted(
            (
                RestoreHistoryEntry(
                    organization_id=record.organization_id,
                    purge_id=record.purge_id,
                    completed_at=record.completed_at,
                    effects_completed_at=record.effects_completed_at,
                )
                for record in attempt.history
                if record.table_name == table_name
            ),
            key=lambda entry: (str(entry.organization_id), str(entry.purge_id)),
        )
    )


def begin_restore_attempt(attempt: RestoreAttempt) -> None:
    """Record the attempt and its commit probe immediately before the marker.

    When the evidence table exists this is fail-closed: a write failure reaches
    the DR engine and refuses the restore before ``pg_restore``, because an
    unrecorded committed attempt could never be reconciled.  A target still at
    migration 0004 has no table; the hook returns without evidence so the
    marker write and the successful-restore clear keep the retry path working,
    and the report says the evidence is unavailable until the next ``migrate``.
    The table is dump-excluded, so a restore never replaces it and a retry
    keeps every earlier attempt in the chain.  The probe is written only when
    the archive carries a definition for the exact recorder relation.
    """
    alias = OrganizationPurgeHistory.objects.db
    if (
        OrganizationRestoreAttempt._meta.db_table
        not in connections[alias].introspection.table_names()
    ):
        return
    marker_row = OrganizationPurgeHistory.objects.filter(
        organization_id=REPLAY_PENDING_ORGANIZATION_ID
    ).first()
    marker_pending = marker_row is not None and marker_row.replay_pending
    existing_attempts = OrganizationRestoreAttempt.objects.exists()
    legacy_marker = marker_pending and not existing_attempts
    probe_supported = _attempt_probe_supported(attempt)
    probe_name = f"qs-restore-{attempt.attempt_id.hex}"
    history = _attempt_history(attempt)
    row = OrganizationRestoreAttempt.objects.create(
        attempt_id=attempt.attempt_id,
        started_at=attempt.started_at,
        source=attempt.source,
        target_database=attempt.target_database,
        cross_database=attempt.cross_database,
        forward=attempt.forward,
        probe_supported=probe_supported,
        probe_name=probe_name if probe_supported else "",
        outcome=RESTORE_ATTEMPT_OUTCOME_PREPARING,
        legacy_marker=legacy_marker,
        history=[entry.as_payload() for entry in history],
    )
    if probe_supported:
        _write_probe(probe_name)
    row.outcome = RESTORE_ATTEMPT_OUTCOME_STARTED
    row.save(update_fields=["outcome"])


def finish_restore_attempt(attempt: RestoreAttempt, detail: str) -> None:
    """Record the attempt's outcome from the target's commit probe.

    A missing probe row means the archive was applied (or that it cannot be
    excluded); a surviving probe means the transaction rolled back.  An attempt
    whose probe write was not confirmed is recorded ``not_started`` because
    ``pg_restore`` never ran.  An established completion is preserved when a
    later clear fails.  The record never clears the marker, and a missing
    attempt row is a no-op.
    """
    alias = OrganizationPurgeHistory.objects.db
    row = (
        OrganizationRestoreAttempt.objects.using(alias)
        .filter(attempt_id=attempt.attempt_id)
        .first()
    )
    if row is None or row.outcome in TERMINAL_RESTORE_ATTEMPT_OUTCOMES:
        return
    probe_found: bool | None = None
    if (
        row.outcome != RESTORE_ATTEMPT_OUTCOME_PREPARING
        and row.probe_supported
        and row.probe_name
    ):
        probe_found = _probe_exists(row.probe_name)
    if row.outcome == RESTORE_ATTEMPT_OUTCOME_PREPARING:
        outcome = RESTORE_ATTEMPT_OUTCOME_NOT_STARTED
    elif probe_found is True:
        outcome = _TERMINAL_ROLLBACK
    elif probe_found is False:
        outcome = RESTORE_ATTEMPT_OUTCOME_COMMITTED
    else:
        outcome = RESTORE_ATTEMPT_OUTCOME_UNKNOWN
    # A retry on another connection may have completed or superseded this row
    # while this process computed its own outcome.  The conditional update is
    # the write boundary that keeps terminal evidence terminal.
    OrganizationRestoreAttempt.objects.using(alias).filter(
        attempt_id=attempt.attempt_id,
    ).exclude(outcome__in=TERMINAL_RESTORE_ATTEMPT_OUTCOMES).update(
        outcome=outcome,
        finished_at=django_timezone.now(),
        detail=detail[:_DETAIL_LIMIT],
        probe_found=probe_found,
    )


def complete_restore_attempt(attempt: RestoreAttempt) -> None:
    """Mark the attempt completed after a successful restore and replay.

    A pre-0005 target has no evidence table and returns; the marker token still
    protects its clear.  The host calls this before the clear so an overlapping
    attempt's clear does not treat this finished attempt as in flight.
    """
    alias = OrganizationPurgeHistory.objects.db
    if (
        OrganizationRestoreAttempt._meta.db_table
        not in connections[alias].introspection.table_names()
    ):
        return
    # A missing or already terminal row is a no-op; a concurrent clear may
    # have superseded this attempt while its restore finished.
    OrganizationRestoreAttempt.objects.using(alias).filter(
        attempt_id=attempt.attempt_id,
    ).exclude(outcome__in=TERMINAL_RESTORE_ATTEMPT_OUTCOMES).update(
        outcome=RESTORE_ATTEMPT_OUTCOME_COMPLETED,
        finished_at=django_timezone.now(),
        detail="",
    )


def read_attempts() -> tuple[RestoreAttemptEvidence, ...]:
    """Return the recorded attempts in chronological order, or raise."""
    return tuple(
        RestoreAttemptEvidence.from_model(row)
        for row in OrganizationRestoreAttempt.objects.order_by(
            "started_at",
            "attempt_id",
        )
    )


def current_attempt(
    attempts: Sequence[RestoreAttemptEvidence],
) -> RestoreAttemptEvidence | None:
    """Return the attempt that governs the current marker, if any."""
    if not attempts:
        return None
    return max(attempts, key=lambda item: (item.started_at, str(item.attempt_id)))


def probe_found_for(
    evidence: RestoreAttemptEvidence | None,
) -> bool | None:
    """Return whether *evidence*'s commit probe survives, or ``None``."""
    if (
        evidence is None
        or not evidence.probe_supported
        or not evidence.probe_name
        or evidence.outcome == RESTORE_ATTEMPT_OUTCOME_PREPARING
    ):
        return None
    return _probe_exists(evidence.probe_name)


@dataclass(frozen=True)
class RestoreReconciliationReport:
    """What the reconciliation command found and whether it could clear."""

    target_database: str
    marker_present: bool
    marker_recorded_at: datetime | None
    pending_organization_ids: tuple[uuid.UUID, ...]
    attempts: tuple[RestoreAttemptEvidence, ...]
    current: RestoreAttemptEvidence | None
    attempt_current: bool
    probe_status: str
    evidence_readable: bool
    live_purged_organization_ids: tuple[uuid.UUID, ...]
    history_rows_expected: int
    history_rows_found: int
    blockers: tuple[str, ...]
    clearable: bool
    retry_eligible: bool = True
    cleared: bool = False


def evaluate_restore_reconciliation(
    *,
    target_database: str,
    marker_recorded_at: datetime | None,
    pending_organization_ids: Sequence[uuid.UUID],
    attempts: Sequence[RestoreAttemptEvidence],
    probe_found: bool | None,
    live_purged_organization_ids: Sequence[uuid.UUID],
    current_history: Sequence[RestoreHistoryEntry],
    requested_attempt_id: uuid.UUID | None = None,
    evidence_readable: bool = True,
    marker_present: bool | None = None,
    now: datetime | None = None,
) -> RestoreReconciliationReport:
    """Return the diagnosis for one marker and its attempt chain.

    The decision is pure so every refusal path can be tested without a
    database.  A marker is clearable only when the evidence table is readable,
    the latest attempt belongs to this target, its timestamps bracket the
    marker, the latest attempt is a proved rollback, every earlier attempt is
    resolved (``rolled_back``, ``completed``, ``not_started`` or a retry's
    ``superseded``), the current probe survives, the recorded history is
    exactly the history the current attempt marked (all authoritative fields),
    no purged organization is live, and the current attempt is not a
    cross-database restore.  *requested_attempt_id* must match the current
    attempt for a clear action; a ``None`` request is the read-only diagnosis.
    ``retry_eligible`` says a fully successful retry can discharge the state;
    only evidence recorded for another target withholds that advice.
    """
    resolved_marker_present = (
        marker_recorded_at is not None if marker_present is None else marker_present
    )
    current = current_attempt(attempts)
    expected_rows = len(current.history) if current is not None else 0
    found_rows = len(current_history)
    blockers: list[str] = []
    attempt_current = False
    probe_status = "none"

    if resolved_marker_present and marker_recorded_at is None:
        blockers.append(
            "The replay state has pending history rows but no restore-level "
            "marker generation; a new restore writes a new generation."
        )
    if resolved_marker_present and not evidence_readable:
        blockers.append(
            "The replay marker's restore-attempt evidence could not be read; "
            "retry the restore against the same target."
        )
    elif resolved_marker_present and current is None:
        blockers.append(
            "The replay marker has no restore-attempt evidence: it predates "
            "the evidence table or the write failed."
        )
    elif resolved_marker_present:
        assert current is not None  # noqa: S101 - previous branch handles None
        current_blockers, attempt_current, probe_status = _current_attempt_diagnosis(
            current,
            target_database=target_database,
            marker_recorded_at=marker_recorded_at,
            attempts=attempts,
            probe_found=probe_found,
            current_history=current_history,
            requested_attempt_id=requested_attempt_id,
        )
        blockers.extend(current_blockers)

    if live_purged_organization_ids:
        blockers.append(
            "Live organization(s) still have a completed purge-history row "
            "(quickscale_orgs.E006); re-apply the recorded purges before "
            "clearing."
        )

    retry_eligible = True
    if current is not None:
        # The retry advice follows the same chain predicate as the lease
        # preflight: a future-started row, an unfinished attempt, an unresolved
        # copy, or a row that finished after the prospective retry all withhold
        # the advice.  The target check is separate because it is about this
        # database, not the chain.
        retry_at = now or django_timezone.now()
        if current.target_database and current.target_database != target_database:
            retry_eligible = False
        if any(
            _supersede_problem(
                started_at=attempt.started_at,
                finished_at=attempt.finished_at,
                outcome=attempt.outcome,
                cross_database=attempt.cross_database,
                retry_started_at=retry_at,
            )
            is not None
            for attempt in attempts
        ):
            retry_eligible = False
    clearable = (
        resolved_marker_present
        and current is not None
        and attempt_current
        and not blockers
    )
    return RestoreReconciliationReport(
        target_database=target_database,
        marker_present=resolved_marker_present,
        marker_recorded_at=marker_recorded_at,
        pending_organization_ids=tuple(pending_organization_ids),
        attempts=tuple(attempts),
        current=current,
        attempt_current=attempt_current,
        probe_status=probe_status,
        evidence_readable=evidence_readable,
        live_purged_organization_ids=tuple(live_purged_organization_ids),
        history_rows_expected=expected_rows,
        history_rows_found=found_rows,
        blockers=tuple(blockers),
        clearable=clearable,
        retry_eligible=retry_eligible,
    )


def _current_attempt_diagnosis(
    current: RestoreAttemptEvidence,
    *,
    target_database: str,
    marker_recorded_at: datetime | None,
    attempts: Sequence[RestoreAttemptEvidence],
    probe_found: bool | None,
    current_history: Sequence[RestoreHistoryEntry],
    requested_attempt_id: uuid.UUID | None,
) -> tuple[list[str], bool, str]:
    """Return the blockers, currency and probe status for the latest attempt."""
    blockers: list[str] = []
    target_blocker = _target_blocker(current, target_database)
    timestamp_blocker = _timestamp_blocker(current, marker_recorded_at)
    outcome_blocker = _outcome_blocker(current)
    blockers.extend(
        blocker
        for blocker in (target_blocker, timestamp_blocker, outcome_blocker)
        if blocker is not None
    )
    attempt_current = (
        target_blocker is None and timestamp_blocker is None and outcome_blocker is None
    )
    blockers.extend(_chain_blockers(attempts, current))
    probe_status = _probe_status(current, probe_found)
    probe_blocker = _probe_blocker(probe_status)
    if probe_blocker is not None:
        blockers.append(probe_blocker)
    if _history_changed(current, current_history):
        blockers.append(
            "The purge history changed after the attempt "
            f"(expected {len(current.history)} row(s), "
            f"found {len(current_history)})."
        )
    if requested_attempt_id is not None and current.attempt_id != requested_attempt_id:
        blockers.append(
            "The supplied attempt id does not match the latest attempt; "
            "inspect the current attempt and re-run with its id."
        )
    return blockers, attempt_current, probe_status


def _history_changed(
    current: RestoreAttemptEvidence,
    current_history: Sequence[RestoreHistoryEntry],
) -> bool:
    """Return whether the recorded history differs in any authoritative field."""
    return len(current_history) != len(current.history) or set(current_history) != set(
        current.history
    )


def _target_blocker(
    attempt: RestoreAttemptEvidence,
    target_database: str,
) -> str | None:
    """Return the blocker for an attempt recorded against another target."""
    if not attempt.target_database or attempt.target_database == target_database:
        return None
    return (
        f"The attempt targeted database '{attempt.target_database}', not the "
        f"connected database '{target_database}'."
    )


def _timestamp_blocker(
    attempt: RestoreAttemptEvidence,
    marker_recorded_at: datetime | None,
) -> str | None:
    """Return the blocker when the attempt does not bracket the marker."""
    if (
        marker_recorded_at is not None
        and attempt.started_at <= marker_recorded_at
        and (attempt.finished_at is None or attempt.finished_at >= marker_recorded_at)
    ):
        return None
    return (
        "The latest attempt's evidence does not bracket the current marker "
        "(stale attempt)."
    )


def _outcome_blocker(attempt: RestoreAttemptEvidence) -> str | None:
    """Return the blocker unless the latest attempt is a terminal rollback."""
    if attempt.outcome == _TERMINAL_ROLLBACK:
        return None
    if attempt.outcome in {
        RESTORE_ATTEMPT_OUTCOME_PREPARING,
        RESTORE_ATTEMPT_OUTCOME_NOT_STARTED,
        "",
    }:
        detail = "did not reach the destructive step"
    else:
        detail = f"finished as {attempt.outcome or 'unknown'}"
    return f"The latest attempt {detail}, so it is not a proved rollback."


def _chain_blockers(
    attempts: Sequence[RestoreAttemptEvidence],
    current: RestoreAttemptEvidence,
) -> list[str]:
    """Return the blockers every earlier attempt in the retry chain adds."""
    blockers: list[str] = []
    prior = tuple(
        attempt for attempt in attempts if attempt.attempt_id != current.attempt_id
    )
    unresolved = tuple(
        attempt
        for attempt in prior
        if attempt.outcome not in RESOLVED_RESTORE_ATTEMPT_OUTCOMES
    )
    if unresolved:
        blockers.append(
            "Earlier restore attempt(s) did not prove a rollback: "
            + ", ".join(
                f"{attempt.attempt_id} ({attempt.outcome or 'unknown'})"
                for attempt in unresolved
            )
            + "."
        )
    # A superseded row is historical evidence: a fully successful retry already
    # discharged it, so its old copy or legacy-marker flag does not block a
    # later, separate reconciliation.
    active = tuple(
        attempt
        for attempt in attempts
        if attempt.outcome != RESTORE_ATTEMPT_OUTCOME_SUPERSEDED
    )
    if any(attempt.cross_database for attempt in active):
        blockers.append(
            "A cross-database restore attempt's imported source history is not "
            "reconciled."
        )
    if any(attempt.legacy_marker for attempt in active):
        blockers.append(
            "The marker predates the restore-attempt evidence, so an earlier "
            "attempt's outcome is unproved."
        )
    return blockers


def _probe_blocker(status: str) -> str | None:
    """Return the blocker for a probe state, or ``None`` when it is present."""
    return {
        "unsupported": (
            "The archive's migration recorder could not be verified, so a "
            "rollback cannot be proved."
        ),
        "unconfirmed": (
            "The latest attempt did not confirm that its commit probe was "
            "written, so the outcome is unproved."
        ),
        "unreadable": (
            "The restore commit probe could not be read, so the outcome is unproved."
        ),
        "absent": (
            "The latest attempt may have committed (its commit replaced the probe)."
        ),
    }.get(status)


def reconcile_restore(
    *,
    clear: bool,
    attempt_id: uuid.UUID | None,
) -> RestoreReconciliationReport:
    """Inspect the replay marker, and with *clear* reconcile a proved rollback.

    The read-only report takes no lease and changes no database or filesystem
    state, not even a stale legacy lock file.  A clear holds the target
    lifecycle lease, re-reads the chain under it, and refuses every unproved or
    stale state; the write then re-asserts the inspected marker generation in
    the database, so losing the lease session cannot let it clear a newer
    marker.  The action is idempotent because a marker another clear already
    removed reports as nothing to reconcile.
    """
    if not clear:
        return _read_report(attempt_id=attempt_id)
    with lifecycle_operation_lease(
        _configured_base_dir(),
        connection.settings_dict,
        operation="replay-marker reconciliation",
    ):
        report = _read_report(attempt_id=attempt_id)
        if not report.marker_present:
            return report
        if not report.clearable:
            advice = (
                "Retry the restore against the same target."
                if report.retry_eligible
                else "Keep the deploy blocked and escalate; a retry cannot "
                "clear this state."
            )
            raise PurgeAuthorityError(
                "The replay marker was not cleared: "
                + " ".join(report.blockers)
                + " "
                + advice
            )
        marker_recorded_at = report.marker_recorded_at
        assert marker_recorded_at is not None  # noqa: S101 - marker is present
        clear_reconciled_replay_marker(
            marker_recorded_at=marker_recorded_at,
            attempt_ids=tuple(attempt.attempt_id for attempt in report.attempts),
            probe_names=tuple(
                attempt.probe_name
                for attempt in report.attempts
                if attempt.probe_supported and attempt.probe_name
            ),
        )
        return replace(report, cleared=True)


def _read_report(*, attempt_id: uuid.UUID | None) -> RestoreReconciliationReport:
    """Read the marker, evidence chain, probe, history and live state."""
    target_database = str(connection.settings_dict.get("NAME") or "")
    try:
        marker_row = OrganizationPurgeHistory.objects.filter(
            organization_id=REPLAY_PENDING_ORGANIZATION_ID
        ).first()
        sentinel_pending = marker_row is not None and marker_row.replay_pending
        marker_recorded_at = (
            marker_row.completed_at
            if marker_row is not None and sentinel_pending
            else None
        )
        pending = tuple(
            OrganizationPurgeHistory.objects.filter(replay_pending=True)
            .exclude(organization_id=REPLAY_PENDING_ORGANIZATION_ID)
            .order_by("organization_id")
            .values_list("organization_id", flat=True)
        )
        current_history = tuple(
            RestoreHistoryEntry(
                organization_id=row[0],
                purge_id=row[1],
                completed_at=row[2],
                effects_completed_at=row[3],
            )
            for row in OrganizationPurgeHistory.objects.exclude(
                organization_id=REPLAY_PENDING_ORGANIZATION_ID
            )
            .order_by("organization_id")
            .values_list(
                "organization_id",
                "purge_id",
                "completed_at",
                "effects_completed_at",
            )
        )
        live = tuple(
            Organization.objects.filter(
                pk__in=[entry.organization_id for entry in current_history]
            )
            .order_by("pk")
            .values_list("pk", flat=True)
        )
    except DatabaseError as exc:
        raise PurgeAuthorityError(
            f"The restore reconciliation state could not be read: {exc}"
        ) from exc
    evidence_readable = True
    try:
        attempts = read_attempts()
    except DatabaseError, ValueError:
        attempts = ()
        evidence_readable = False
    current = current_attempt(attempts)
    probe_found: bool | None = None
    if current is not None:
        try:
            probe_found = probe_found_for(current)
        except DatabaseError:
            probe_found = None
    return evaluate_restore_reconciliation(
        target_database=target_database,
        marker_recorded_at=marker_recorded_at,
        pending_organization_ids=pending,
        attempts=attempts,
        probe_found=probe_found,
        live_purged_organization_ids=live,
        current_history=current_history,
        requested_attempt_id=attempt_id,
        evidence_readable=evidence_readable,
        marker_present=sentinel_pending or bool(pending),
    )


def _probe_status(
    attempt: RestoreAttemptEvidence,
    probe_found: bool | None,
) -> str:
    """Return the probe state the report and decision use."""
    if not attempt.probe_supported:
        return "unsupported"
    if attempt.outcome == RESTORE_ATTEMPT_OUTCOME_PREPARING:
        return "unconfirmed"
    if probe_found is None:
        return "unreadable"
    if probe_found:
        return "present"
    return "absent"


def _probe_relation() -> str | None:
    """Return the schema-qualified relation that holds the probe, if present."""
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT n.nspname || '.' || c.relname "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE c.oid = to_regclass(%s)",
                [RESTORE_PROBE_TABLE],
            )
            row = cursor.fetchone()
    except DatabaseError:
        return None
    return str(row[0]) if row is not None else None


def _write_probe(probe_name: str) -> None:
    """Write one attempt's probe into the target's migration recorder table."""
    MigrationRecorder.Migration.objects.using(
        OrganizationPurgeHistory.objects.db
    ).get_or_create(app=RESTORE_PROBE_APP, name=probe_name)


def _probe_exists(probe_name: str) -> bool:
    """Return whether one attempt's probe survives in the target database."""
    return (
        MigrationRecorder.Migration.objects.using(OrganizationPurgeHistory.objects.db)
        .filter(app=RESTORE_PROBE_APP, name=probe_name)
        .exists()
    )


def _parse_datetime(value: object, *, allow_none: bool) -> datetime | None:
    """Parse one timezone-aware ISO timestamp, or raise ``ValueError``."""
    if value is None and allow_none:
        return None
    if not isinstance(value, str):
        raise ValueError("not a datetime string")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("datetime is not timezone-aware")
    return parsed


def _require_datetime(value: datetime | None) -> datetime:
    """Return a required parsed timestamp or raise ``ValueError``."""
    if value is None:
        raise ValueError("a required datetime is missing")
    return value
