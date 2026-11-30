"""Durable per-attempt evidence and commit probes for an interrupted restore.

Each restore attempt writes one dump-excluded evidence row and, when the host
verified the archive carries a definition for the exact recorder relation, one
probe row in Django's migration recorder table.  ``pg_restore --clean`` drops
and recreates the recorder table inside its transaction, so a surviving probe
proves a rollback while a missing probe proves (or cannot exclude) a commit.
The evidence row keeps the chain a later retry must reconcile.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from django.db import DatabaseError, connection, connections
from django.db.migrations.recorder import MigrationRecorder
from django.utils import timezone as django_timezone

from quickscale_core.runtime import RestoreAttempt

from quickscale_modules_orgs._purge_history import (
    REPLAY_PENDING_ORGANIZATION_ID,
    RESTORE_PROBE_APP,
)
from quickscale_modules_orgs.models import (
    OrganizationPurgeHistory,
    OrganizationRestoreAttempt,
    RESTORE_ATTEMPT_OUTCOME_COMMITTED,
    RESTORE_ATTEMPT_OUTCOME_COMPLETED,
    RESTORE_ATTEMPT_OUTCOME_NOT_STARTED,
    RESTORE_ATTEMPT_OUTCOME_PREPARING,
    RESTORE_ATTEMPT_OUTCOME_ROLLED_BACK,
    RESTORE_ATTEMPT_OUTCOME_STARTED,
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
