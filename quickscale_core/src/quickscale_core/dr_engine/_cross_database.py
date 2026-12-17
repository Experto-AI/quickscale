"""Cross-database restore history from capture metadata and a declared source.

A restore into a different database must not undo a purge that the source
recorded after the artifact's capture.  This module reads the non-secret
``source_database_identity`` and ``source_purge_history`` capture metadata,
detects a database change against the target's default connection, and reads
the source database's current history over the operator-declared read-only
``QS_BACKUPS_SOURCE_DB_URL`` connection.  It also reads every retained snapshot
report whose recorded source identity matches the restored artifact, so a purge
recorded only in a newer capture survives a restore of an older point.  The
caller unions the target, the restored artifact, the retained reports and the
source reads and re-applies the result inside the guarded restore.

The source connection opens in a read-only session and only reads the
registered history tables.  A missing, malformed, unreachable or unreadable
source history refuses the restore before any destructive step, unless the
request explicitly acknowledges that the source database is permanently lost
by typing its recorded name.  That acknowledgement skips the source read,
applies the captured history of every retained report of that source, and is
carried on the returned history so the caller reports the unrecoverable window.
The newest retained report whose capture time is readable is returned too, so
the caller can name the narrower retained-catalog window only when readable,
matching evidence proves it; without one the window starts at the restored
capture.  A retained report that cannot supply readable capture metadata refuses
for the same reason.  An artifact with neither capture key keeps the in-place
behavior when no source is declared; a source declared for it refuses, because
the artifact cannot prove which recorded purges its recovery point predates.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from quickscale_core._purge_authority_types import PurgeAuthorityError
from quickscale_core.dr_engine import _catalog_boundary
from quickscale_core.dr_engine import _connection
from quickscale_core.dr_engine import _metadata
from quickscale_core.dr_engine import _purge_replay
from quickscale_core.dr_engine._source_history import (
    SOURCE_DB_URL_ENV_VAR,
    _parse_completed_at,
    _parse_optional_completed_at,
    _parse_uuid,
    _read_source_purge_history,
    read_purge_history_over_connection,
    read_recorded_purges_over_connection,
)
from quickscale_core.dr_engine import _primitives as _primitives
from quickscale_core.dr_engine._safe_failures import (
    SOURCE_IDENTITY_WITHHELD,
    declared_source_mismatch_message,
    missing_source_declaration_message,
    safe_report_label,
    safe_source_identity_description,
    source_lost_mismatch_message,
)
from quickscale_core.dr_engine.recovery import BackupRestoreBlocked
from quickscale_core.purge_authority import PurgeHistoryRecord
from quickscale_core.purge_authority import _validate_purge_history_record


_IDENTITY_KEYS = ("engine", "host", "port", "name")

#: One retained report's label and its capture metadata.
RetainedSourceReport = tuple[str, Mapping[str, Any]]


@dataclass(frozen=True)
class RetainedCapture:
    """One same-source retained report with a readable capture time.

    *captured_at* is the capture start the report recorded.  The caller
    compares it with the restored recovery point to name the window a lost
    source's later purges could have completed in.  *report_label* identifies
    the retained report that supplies the narrowing evidence.
    """

    captured_at: datetime
    report_label: str


@dataclass(frozen=True)
class CrossDatabaseHistory:
    """One restore's captured/source history and how to refresh the source read.

    *source_lost_database* names the recorded source database that the request
    explicitly acknowledged as lost.  Its presence selects the captured history
    of every retained report of that source and a source-free refresh.
    *newest_retained_capture* is the newest same-source retained report whose
    capture time is readable, so the caller can tell whether the retained
    catalog proves a narrower window than the restored capture.  It is ``None``
    when no retained report supplies readable matching evidence.
    """

    history: tuple[PurgeHistoryRecord, ...]
    cross_database: bool
    refresh: Callable[[], tuple[PurgeHistoryRecord, ...]]
    source_lost_database: str | None = None
    newest_retained_capture: RetainedCapture | None = None


def _empty_history() -> tuple[PurgeHistoryRecord, ...]:
    """Return no external history for an in-place restore without capture keys."""
    return ()


def _acknowledged_source_lost(confirmation: str | None) -> str | None:
    """Return the acknowledged lost-source database name, or ``None``.

    The acknowledgement is the recorded source database name typed by the
    operator.  An empty value refuses; ``resolve_cross_database_history``
    compares the name with the artifact's recorded identity.
    """
    if confirmation is None:
        return None
    if not confirmation.strip():
        raise BackupRestoreBlocked(
            "Restore blocked because the source-lost acknowledgement is empty; "
            "type the recorded source database name to proceed."
        )
    return confirmation


def _metadata_document(
    artifact: Any,
    recorded_metadata: Mapping[str, Any] | None = None,
) -> Mapping[str, Any] | None:
    """Return the artifact or report metadata mapping, or ``None`` when absent."""
    metadata = (
        getattr(artifact, "metadata_json", None) if artifact is not None else None
    )
    if isinstance(metadata, Mapping):
        return metadata
    if isinstance(recorded_metadata, Mapping):
        return recorded_metadata
    return None


def _recorded_identity(
    artifact: Any,
    recorded_metadata: Mapping[str, Any] | None = None,
) -> dict[str, str] | None:
    """Return the artifact's recorded source identity, or ``None`` when absent."""
    metadata = _metadata_document(artifact, recorded_metadata)
    if metadata is None or _metadata.SOURCE_DATABASE_IDENTITY_KEY not in metadata:
        return None
    raw = metadata[_metadata.SOURCE_DATABASE_IDENTITY_KEY]
    if not isinstance(raw, Mapping):
        raise BackupRestoreBlocked(
            "Restore blocked because the backup artifact records a malformed "
            "source database identity; capture a fresh recovery point."
        )
    identity: dict[str, str] = {}
    for name in _IDENTITY_KEYS:
        value = raw.get(name)
        if not isinstance(value, str):
            raise BackupRestoreBlocked(
                "Restore blocked because the backup artifact's source database "
                f"identity has no string {name!r} component; capture a fresh "
                "recovery point."
            )
        identity[name] = value.strip()
    identity["host"] = identity["host"].lower()
    identity["port"] = _connection._database_port(identity["port"])
    if not identity["engine"] or not identity["name"]:
        raise BackupRestoreBlocked(
            "Restore blocked because the backup artifact's source database "
            "identity names no engine or database; capture a fresh recovery "
            "point."
        )
    return identity


def _recorded_history(
    artifact: Any,
    recorded_metadata: Mapping[str, Any] | None = None,
) -> tuple[PurgeHistoryRecord, ...] | None:
    """Return the artifact's captured purge history, or ``None`` when absent."""
    metadata = _metadata_document(artifact, recorded_metadata)
    if metadata is None or _metadata.SOURCE_PURGE_HISTORY_KEY not in metadata:
        return None
    raw_records = metadata[_metadata.SOURCE_PURGE_HISTORY_KEY]
    if not isinstance(raw_records, list):
        raise BackupRestoreBlocked(
            "Restore blocked because the backup artifact records a malformed "
            "captured purge history; capture a fresh recovery point."
        )
    records: list[PurgeHistoryRecord] = []
    for raw_record in raw_records:
        if not isinstance(raw_record, Mapping):
            raise BackupRestoreBlocked(
                "Restore blocked because the backup artifact's captured purge "
                "history contains a non-record entry; capture a fresh recovery "
                "point."
            )
        table_name = str(raw_record.get("table_name") or "").strip()
        organization_id = _parse_uuid(raw_record.get("organization_id"))
        purge_id = _parse_uuid(raw_record.get("purge_id"))
        completed_at = _parse_completed_at(raw_record.get("completed_at"))
        effects_completed_at = _parse_optional_completed_at(
            raw_record.get("effects_completed_at")
        )
        record = PurgeHistoryRecord(
            table_name=table_name,
            organization_id=organization_id,
            purge_id=purge_id,
            completed_at=completed_at,
            effects_completed_at=effects_completed_at,
        )
        try:
            records.append(
                _validate_purge_history_record(record, table_name=table_name)
            )
        except PurgeAuthorityError as exc:
            raise BackupRestoreBlocked(
                "Restore blocked because the backup artifact's captured purge "
                "history is malformed; recover or corroborate the retained "
                "record before restoring, or keep the restore blocked and "
                "escalate."
            ) from exc
    return _purge_replay.merge_purge_history(records)


def _retained_history(
    recorded_identity: Mapping[str, str],
    reports: Sequence[RetainedSourceReport],
) -> tuple[tuple[PurgeHistoryRecord, ...], RetainedCapture | None]:
    """Return every same-source retained report's history and newest capture.

    Each report's source identity is parsed first.  A report whose readable
    identity conclusively names another database is excluded before its purge
    history is read, so an unrelated source cannot block the restore.  Every
    other report is parsed with the same strict reader as the restored
    artifact; one that cannot supply both its source identity and its captured
    history refuses, because a partial catalog could omit a recorded purge.  A
    report with neither capture key predates the metadata and contributes
    nothing.  The newest capture is returned only when the contributing report
    records a readable, timezone-aware capture time; a missing or malformed
    time never narrows the caller's window.
    """
    histories: list[Sequence[PurgeHistoryRecord]] = []
    newest_capture: RetainedCapture | None = None
    for label, metadata in reports:
        try:
            identity = _recorded_identity(None, metadata)
        except BackupRestoreBlocked as exc:
            raise BackupRestoreBlocked(
                "Restore blocked because retained snapshot report "
                f"{safe_report_label(label)} records unreadable capture "
                "metadata; recover or corroborate the retained record before "
                "restoring, or keep the restore blocked and escalate."
            ) from exc
        if identity is not None and not _same_database(identity, recorded_identity):
            continue
        try:
            history = _recorded_history(None, metadata)
        except BackupRestoreBlocked as exc:
            raise BackupRestoreBlocked(
                "Restore blocked because retained snapshot report "
                f"{safe_report_label(label)} records unreadable capture "
                "metadata; recover or corroborate the retained record before "
                "restoring, or keep the restore blocked and escalate."
            ) from exc
        if identity is None and history is None:
            continue
        if identity is None or history is None:
            raise BackupRestoreBlocked(
                "Restore blocked because retained snapshot report "
                f"{safe_report_label(label)} records only one of its source "
                "database identity and captured purge history; recover or "
                "corroborate the retained record before restoring, or keep the "
                "restore blocked and escalate."
            )
        histories.append(history)
        captured_at = _metadata._recorded_capture_time(metadata)
        if captured_at is not None and (
            newest_capture is None or captured_at > newest_capture.captured_at
        ):
            newest_capture = RetainedCapture(captured_at, label)
    return _purge_replay.merge_purge_history(*histories), newest_capture


def _same_database(
    recorded: Mapping[str, str],
    current: Mapping[str, str],
    *,
    allow_host_alias: bool = False,
) -> bool:
    """Return whether two identities name the same database.

    The database name is always strict.  A host or port difference is a
    different database unless the caller explicitly allows a documented proxy
    alias; the target comparison never allows one, because a production
    artifact and a same-named staging database are still different databases.
    """
    if recorded.get("name") != current.get("name"):
        return False
    if allow_host_alias:
        return True
    return recorded.get("host") == current.get("host") and _connection._database_port(
        recorded.get("port")
    ) == _connection._database_port(current.get("port"))


def _proven_same_database(
    recorded: Mapping[str, str],
    current_identity: Mapping[str, str],
    current_settings: Mapping[str, Any],
) -> bool:
    """Return whether normalized equality proves the same physical catalog.

    Recorded identities are lossy: capture lowercases the host and records
    the effective port (the settings port, else ``PGPORT``, else 5432).
    For TCP hosts that normalization is sound, and an omitted configured
    port proves the same way capture recorded it, because the effective
    port is re-derived identically here.  A Unix-socket directory path is
    case-sensitive and a blank target host can resolve through inherited
    libpq defaults to another endpoint, so either ambiguity must not
    prove source ownership.  The caller then falls through to acquiring
    the real source boundary (or refusing) instead of treating the
    catalogs as one.
    """
    if not _same_database(recorded, current_identity):
        return False
    if not recorded.get("host") or not recorded.get("port"):
        return False
    if not _has_explicit_endpoint_identity_without_port(current_settings):
        return False
    current_host = str(current_settings.get("HOST") or "").strip()
    if "/" in str(recorded.get("host") or "") or "/" in current_host:
        return False
    return True


def _has_inherited_endpoint_redirection() -> bool:
    """Return whether inherited libpq settings can redirect the endpoint.

    A service definition or inherited host address can move the actual
    connection to another host or port while every configured setting
    still matches the recorded identity, so no computed-identity proof
    (alias or not) may treat the endpoint as proven under either.
    """
    return any(
        str(os.environ.get(name) or "").strip() for name in ("PGHOSTADDR", "PGSERVICE")
    )


def _has_explicit_endpoint_identity_without_port(
    current_settings: Mapping[str, Any],
) -> bool:
    """Return whether every endpoint field except port is explicit.

    The port may be blank because the effective port is derived exactly
    as capture records it (settings port, else ``PGPORT``, else 5432) and
    ``_same_database`` already compared it.  A blank engine, host or name
    can still resolve through libpq environment defaults, an inherited
    ``PGSERVICE``/``PGHOSTADDR`` can redirect the endpoint the computed
    identity never sees, and an ``OPTIONS`` target override can likewise
    redirect the connection, so any of them disqualifies the shortcut.
    """
    if _has_inherited_endpoint_redirection():
        return False
    options = current_settings.get("OPTIONS")
    if isinstance(options, Mapping) and any(
        str(options.get(name) or "").strip()
        for name in _catalog_boundary._AMBIGUOUS_CATALOG_OPTION_KEYS
    ):
        return False
    return all(
        str(current_settings.get(name) or "").strip()
        for name in ("ENGINE", "HOST", "NAME")
    )


def _declared_source_url() -> str:
    """Return the operator's declared source connection URL, or an empty string."""
    return _connection._read_configuration_value(SOURCE_DB_URL_ENV_VAR)


def _allow_host_alias() -> bool:
    """Return whether the operator declared a documented proxy host alias."""
    return (
        _connection._read_configuration_value(_connection._ALLOW_DB_HOST_ALIAS_ENV_VAR)
        == "1"
    )


def _resolve_source_connection(
    source_url: str,
    recorded_identity: Mapping[str, str],
    *,
    allow_host_alias: bool,
) -> _connection.ResolvedBackupConnection:
    """Resolve and validate the declared read-only source connection."""
    settings = _connection._postgresql_settings_from_url(
        source_url,
        environment_variable=SOURCE_DB_URL_ENV_VAR,
    )
    current_identity = _metadata._source_database_identity(settings)
    if allow_host_alias:
        proven_same = not _has_inherited_endpoint_redirection() and _same_database(
            recorded_identity,
            current_identity,
            allow_host_alias=True,
        )
    else:
        proven_same = _proven_same_database(
            recorded_identity,
            current_identity,
            settings,
        )
    if not proven_same:
        raise BackupRestoreBlocked(
            declared_source_mismatch_message(
                environment_variable=SOURCE_DB_URL_ENV_VAR,
                current_identity=current_identity,
                recorded_identity=recorded_identity,
            )
        )
    return _connection.ResolvedBackupConnection(
        settings=settings,
        url=source_url,
        source=SOURCE_DB_URL_ENV_VAR,
    )


def resolve_cross_database_history(
    *,
    artifact: Any,
    target_settings: Mapping[str, Any],
    recorded_metadata: Mapping[str, Any] | None = None,
    source_lost_confirmation: str | None = None,
    retained_reports_loader: (
        Callable[[], Sequence[RetainedSourceReport]] | None
    ) = None,
) -> CrossDatabaseHistory:
    """Resolve one restore's captured/source history against the target database.

    *recorded_metadata* supplies the artifact's capture keys for a restore
    source that has no artifact row, such as a snapshot report restored by
    file path.  *retained_reports_loader* returns the label and capture
    metadata of every retained snapshot report; it is called only after the
    restored source proves both capture keys, and each report from the same
    recorded source contributes its captured history.  An unreadable report
    refuses.  *source_lost_confirmation* is the operator's explicit, typed
    acknowledgement that the recorded source database is permanently lost; it
    must name that database exactly, it is never implied by another flag, and
    it skips the source read (a declared source connection is ignored) while
    keeping the captured history of every retained report.  Returns no external
    history for a non-PostgreSQL target or for a pre-feature artifact restored
    with no declared source.  An artifact that carries only one capture key is
    refused.  An artifact captured from the same database contributes its
    captured history, and one captured from a different database requires
    either the read-only source declaration or the source-lost
    acknowledgement.
    """
    target_engine = str(target_settings.get("ENGINE") or "").strip()
    if _primitives._database_engine_family(target_engine) != "postgresql":
        return CrossDatabaseHistory((), False, _empty_history)

    # The declared source connection is another maintenance credential.  Refuse
    # the serving process before the declaration or a project dotenv file is
    # read, so only an explicitly scoped operator job can reach the source read.
    _connection._require_maintenance_scope("Backup source history read")

    recorded_identity = _recorded_identity(artifact, recorded_metadata)
    captured_history = _recorded_history(artifact, recorded_metadata)
    source_lost_name = _acknowledged_source_lost(source_lost_confirmation)
    declared_url = _declared_source_url()

    if recorded_identity is None and captured_history is None:
        if source_lost_name is not None:
            raise BackupRestoreBlocked(
                "Restore blocked because the source-lost acknowledgement cannot "
                "be verified: the backup artifact records no source database "
                "identity or captured purge history. Capture a fresh recovery "
                "point before restoring without the source."
            )
        if declared_url:
            raise BackupRestoreBlocked(
                "Restore blocked because a read-only source connection is "
                f"declared ({SOURCE_DB_URL_ENV_VAR}) but the backup artifact "
                "records no source database identity or captured purge history, "
                "so its recovery point cannot prove which recorded purges it "
                "predates; capture a fresh recovery point before copying a "
                "database."
            )
        return CrossDatabaseHistory((), False, _empty_history)

    if recorded_identity is None or captured_history is None:
        raise BackupRestoreBlocked(
            "Restore blocked because the backup artifact records only one of "
            "its source database identity and captured purge history; capture a "
            "fresh recovery point before restoring."
        )

    retained_history: tuple[PurgeHistoryRecord, ...] = ()
    newest_retained_capture: RetainedCapture | None = None
    if retained_reports_loader is not None:
        retained_history, newest_retained_capture = _retained_history(
            recorded_identity,
            retained_reports_loader(),
        )
    captured_and_retained = _purge_replay.merge_purge_history(
        captured_history,
        retained_history,
    )

    target_identity = _metadata._source_database_identity(target_settings)
    allow_host_alias = _allow_host_alias()
    if _proven_same_database(recorded_identity, target_identity, target_settings):
        # The target's live history is authoritative for the same database;
        # including the captured and retained records keeps the decision's
        # union rule even when a history row was lost locally.  The host-alias
        # declaration is deliberately not used here: it describes the
        # privileged backup connection's proxy alias, not the artifact's
        # captured source.
        if source_lost_name is not None:
            raise BackupRestoreBlocked(
                "Restore blocked because the source-lost acknowledgement does "
                "not apply: the artifact was captured from the database being "
                "restored, so the source is not a different database. Remove "
                "the acknowledgement."
            )
        return CrossDatabaseHistory(
            captured_and_retained,
            False,
            lambda: captured_and_retained,
            newest_retained_capture=newest_retained_capture,
        )

    if source_lost_name is not None:
        # An operator may still carry the old read-only declaration when the
        # source is gone; the explicit acknowledgement is the authority for
        # this restore and the declared connection is never opened.
        if source_lost_name != recorded_identity["name"]:
            raise BackupRestoreBlocked(source_lost_mismatch_message(recorded_identity))
        return CrossDatabaseHistory(
            captured_and_retained,
            True,
            lambda: captured_and_retained,
            # The exact-name acknowledgement is checked above.  The display
            # value follows the same whole-identity rule as the refusals, so a
            # plain name beside an unsafe host or engine is withheld too.
            source_lost_database=(
                recorded_identity["name"]
                if safe_source_identity_description(recorded_identity) is not None
                else SOURCE_IDENTITY_WITHHELD
            ),
            newest_retained_capture=newest_retained_capture,
        )

    if not declared_url:
        raise BackupRestoreBlocked(
            missing_source_declaration_message(
                environment_variable=SOURCE_DB_URL_ENV_VAR,
                recorded_identity=recorded_identity,
                target_identity=target_identity,
            )
        )

    source_connection = _resolve_source_connection(
        declared_url,
        recorded_identity,
        allow_host_alias=allow_host_alias,
    )
    source_history = _read_source_purge_history(source_connection, captured_history)
    return CrossDatabaseHistory(
        _purge_replay.merge_purge_history(captured_and_retained, source_history),
        True,
        lambda: _purge_replay.merge_purge_history(
            captured_and_retained,
            _read_source_purge_history(source_connection, captured_history),
        ),
        newest_retained_capture=newest_retained_capture,
    )


__all__ = [
    "CrossDatabaseHistory",
    "RetainedCapture",
    "SOURCE_DB_URL_ENV_VAR",
    "read_purge_history_over_connection",
    "read_recorded_purges_over_connection",
    "resolve_cross_database_history",
]
