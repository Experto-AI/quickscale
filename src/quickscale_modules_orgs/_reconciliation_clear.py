"""Exact-generation clear for an operator-validated restore marker."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from django.db import connections, transaction
from django.db.migrations.recorder import MigrationRecorder

from quickscale_core.runtime import PurgeAuthorityError

from quickscale_modules_orgs._purge_history import (
    REPLAY_PENDING_ORGANIZATION_ID,
    RESTORE_PROBE_APP,
)
from quickscale_modules_orgs.models import (
    OrganizationPurgeHistory,
    OrganizationRestoreAttempt,
)


def clear_reconciled_replay_marker(
    *,
    marker_recorded_at: datetime,
    attempt_ids: Sequence[uuid.UUID],
    probe_names: Sequence[str],
) -> None:
    """Clear exactly the marker generation an operator validated.

    The lifecycle lease is a separate session from this write, so the clear
    re-asserts the generation in the database: the restore-level row must still
    carry the inspected ``completed_at`` and be pending.  A retry that wrote a
    newer marker makes the conditional delete match nothing and the whole
    transaction rolls back.  Only the validated attempt rows and probe names
    are removed, so a retry that started after validation keeps its evidence.
    """
    alias = OrganizationPurgeHistory.objects.db
    try:
        with transaction.atomic():
            if probe_names:
                MigrationRecorder.Migration.objects.using(alias).filter(
                    app=RESTORE_PROBE_APP,
                    name__in=tuple(probe_names),
                ).delete()
            # The generation predicate is applied at mutation time: the row is
            # locked and re-checked by this DELETE, not by a collection query
            # whose primary-key delete could hit a newer marker.
            table_name = OrganizationPurgeHistory._meta.db_table
            with connections[alias].cursor() as cursor:
                cursor.execute(
                    # The table name is the model's constant metadata; every
                    # value is a bound parameter.
                    f'DELETE FROM "{table_name}" '  # noqa: S608
                    "WHERE organization_id = %s "
                    "AND replay_pending "
                    "AND completed_at = %s",
                    [REPLAY_PENDING_ORGANIZATION_ID, marker_recorded_at],
                )
                if cursor.rowcount != 1:
                    raise PurgeAuthorityError(
                        "The replay marker changed after it was inspected; no "
                        "state was cleared. Re-run the report and retry."
                    )
            OrganizationRestoreAttempt.objects.filter(
                attempt_id__in=tuple(attempt_ids),
            ).delete()
            OrganizationPurgeHistory.objects.update(replay_pending=False)
    except PurgeAuthorityError:
        raise
    except Exception as exc:
        raise PurgeAuthorityError(
            f"The replay marker could not be cleared: {exc}"
        ) from exc
