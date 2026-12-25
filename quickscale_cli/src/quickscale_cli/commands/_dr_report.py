"""Plan payloads, execute selection, and report assembly for DR commands.

Implementation detail of :mod:`quickscale_cli.commands.dr_commands`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import json
from typing import Any
from urllib.parse import urlparse

import click

from quickscale_cli.commands._dr_context import DisasterRecoveryContext

import quickscale_core.dr_engine._primitives as _primitives

_DR_EXECUTE_SURFACES = ("env_vars", "database", "media")
_DR_EXECUTE_RETRYABLE_STATUSES = {
    "failed",
    "incomplete",
    "manual_required",
    "partial",
}
_DR_EXECUTE_FAILURE_STATUSES = frozenset({"failed", "partial"})


def _build_plan_payload(
    context: DisasterRecoveryContext,
    snapshot_report: dict[str, Any],
    *,
    database_plan: dict[str, Any],
    media_plan: dict[str, Any],
    env_sync_plan: dict[str, Any],
) -> dict[str, Any]:
    # A missing destination proof is as unprovable as an invalid one: a
    # pre-change backend that reports no destination cannot make the
    # plan ready. The two cases stay distinct so the plan can name the
    # one it found.
    if "target_destination" not in media_plan:
        media_destination_unprovable_reason = "missing"
        media_plan = {**media_plan, "target_destination": None}
    else:
        # Plan receipts persist the media surface too: store only the
        # normalized nonsecret destination proof there as well. A media
        # destination the transfer cannot resolve (normalizes to None)
        # can never make the plan ready, even when the dry run itself
        # reported ready without uploading.
        normalized_destination = _normalize_media_destination(
            media_plan.get("target_destination")
        )
        media_destination_unprovable_reason = (
            "unresolvable" if normalized_destination is None else ""
        )
        media_plan = {
            **media_plan,
            "target_destination": normalized_destination,
        }
    media_destination_unprovable = bool(media_destination_unprovable_reason)
    sidecar_payloads = snapshot_report.get("sidecar_payloads") or {}
    release_metadata = sidecar_payloads.get(_primitives._RELEASE_METADATA_FILENAME, {})
    manual_actions = [
        item["name"] for item in env_sync_plan.get("manual_requirements", [])
    ] + [item["name"] for item in env_sync_plan.get("portable_conflicts", [])]
    blocking_surface_status = next(
        (
            surface_status
            for surface_status in (
                str(database_plan.get("status") or "").strip(),
                str(media_plan.get("status") or "").strip(),
            )
            if surface_status in {"failed", "partial", "unavailable"}
        ),
        "",
    )
    if str(env_sync_plan.get("status") or "").strip() == "unavailable":
        # An unavailable env manifest has empty conflict/manual lists, so
        # deriving readiness from those lists alone would read ready while
        # execution of the same plan fails the surface.
        status = "unavailable"
    elif blocking_surface_status:
        status = blocking_surface_status
    elif manual_actions:
        status = "manual_required"
    elif media_destination_unprovable:
        status = "partial"
    else:
        status = "ready"

    if media_destination_unprovable:
        # The aggregate status above keeps its precedence, but the media
        # surface itself must not read ready without destination proof:
        # mark it partial (unless it already failed harder) and carry a
        # nonsecret warning naming the case that was found. The warning
        # rides the payload, so text, JSON and the stored record agree.
        media_status = str(media_plan.get("status") or "").strip()
        if media_status not in {"failed", "partial", "unavailable"}:
            media_plan = {**media_plan, "status": "partial"}
        existing_warnings = media_plan.get("warnings")
        media_plan = {
            **media_plan,
            "warnings": [
                *(existing_warnings if isinstance(existing_warnings, list) else []),
                {
                    "code": "media_destination_unprovable",
                    "message": (
                        "Media destination proof is missing from the dry-run "
                        "result, so the media surface is not ready."
                        if media_destination_unprovable_reason == "missing"
                        else "Media destination proof cannot be resolved from "
                        "the dry-run result, so the media surface is not ready."
                    ),
                },
            ],
        }

    return {
        "status": status,
        "snapshot_id": snapshot_report["snapshot_id"],
        "route": context.route.label,
        "source": {
            "environment": context.route.source_environment,
            "service": context.source_service,
            "railway_environment": context.source_railway_environment,
            "endpoint": context.source_endpoint,
        },
        "target": {
            "environment": context.route.target_environment,
            "service": context.target_service,
            "railway_environment": context.target_railway_environment,
            "endpoint": context.target_endpoint,
        },
        "database": database_plan,
        "media": media_plan,
        "env_vars": env_sync_plan,
        "release_metadata": {
            "app_version": release_metadata.get("app_version"),
            "git_sha": release_metadata.get("git_sha"),
            "module_versions": release_metadata.get("module_versions", {}),
        },
        "manual_actions": sorted(set(manual_actions)),
    }


def _latest_route_phase_record(
    snapshot_report: dict[str, Any],
    *,
    route: str,
    phase: str,
) -> dict[str, Any] | None:
    """Return the latest stored route record for one verification phase."""
    route_report = _build_route_report(snapshot_report, route=route)
    latest_records = route_report.get("latest_records", {})
    if not isinstance(latest_records, dict):
        return None

    record = latest_records.get(phase)
    return record if isinstance(record, dict) else None


def _env_completion_contradicted(surface_payload: dict[str, Any]) -> bool:
    """Whether a ``completed`` env receipt still lists unresolved keys.

    Receipts recorded before successful copies stopped reading
    ``completed`` can carry conflicts or manual requirements beside that
    status. The status string alone is not completion evidence for such
    a receipt: selection, skipping and carried output must all treat it
    as follow-up work instead of crediting the surface as done.
    """
    if str(surface_payload.get("status") or "").strip() != "completed":
        return False
    return bool(
        surface_payload.get("manual_requirements")
        or surface_payload.get("portable_conflicts")
    )


def _latest_execute_surface_statuses(
    latest_execute_record: dict[str, Any] | None,
) -> dict[str, str]:
    """Extract the last recorded execute status for each operational surface."""
    if latest_execute_record is None:
        return {}

    payload = latest_execute_record.get("payload")
    if not isinstance(payload, dict):
        return {}

    statuses: dict[str, str] = {}
    for surface_name in _DR_EXECUTE_SURFACES:
        surface_payload = payload.get(surface_name)
        if not isinstance(surface_payload, dict):
            continue
        if surface_name == "env_vars" and _env_completion_contradicted(surface_payload):
            statuses[surface_name] = "manual_required"
            continue
        if (
            surface_name == "database"
            and str(surface_payload.get("status") or "").strip() == "manual_required"
            and surface_payload.get("do_not_rerun") is True
        ):
            # An interrupted database restore whose effects are uncertain
            # is do-not-rerun evidence: resume must skip the replacement
            # exactly as it skips a completed surface, while the carried
            # payload keeps its manual_required status for follow-up.
            statuses[surface_name] = "completed"
            continue
        statuses[surface_name] = str(surface_payload.get("status") or "").strip()
    return statuses


def _latest_execute_surface_payloads(
    latest_execute_record: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    """Return deep-copied surface payloads from the latest execute record."""
    if latest_execute_record is None:
        return {}

    payload = latest_execute_record.get("payload")
    if not isinstance(payload, dict):
        return {}

    carried_payloads: dict[str, dict[str, Any]] = {}
    for surface_name in _DR_EXECUTE_SURFACES:
        surface_payload = payload.get(surface_name)
        if isinstance(surface_payload, dict):
            carried = deepcopy(surface_payload)
            if surface_name == "env_vars" and _env_completion_contradicted(carried):
                carried["status"] = "manual_required"
            carried_payloads[surface_name] = carried
    return carried_payloads


def _normalized_media_endpoint(endpoint_raw: str) -> str | None:
    """Reduce a resolved HTTP endpoint while refusing ambiguous forms."""
    try:
        parsed = urlparse(endpoint_raw.strip())
        hostname = parsed.hostname
        port = parsed.port
        has_credentials_form = bool(
            parsed.query or parsed.fragment or parsed.username or parsed.password
        )
    except ValueError:
        return None
    if has_credentials_form:
        # A query/fragment/userinfo-bearing endpoint is a form the S3
        # client cannot resolve for uploads; stripping it would invent
        # proof for a different destination than the configured one.
        return None
    if not hostname:
        return None
    scheme = (parsed.scheme or "https").lower()
    if scheme not in {"http", "https"}:
        # The S3 client resolves http/https endpoints only; any other
        # scheme proves no destination the transfer can write to.
        return None
    port_part = f":{port}" if port else ""
    path_part = parsed.path.rstrip("/")
    host_part = f"[{hostname.lower()}]" if ":" in hostname else hostname.lower()
    return f"{scheme}://{host_part}{port_part}{path_part}"


def _normalize_media_destination(raw: Any) -> dict[str, str] | None:
    """Reduce a transfer-reported media destination to its nonsecret proof.

    The destination comes from the transfer's own resolved storage
    (endpoint and key location as the constructed client reports them),
    never from settings re-derived here. The endpoint is reduced to
    scheme, host, port and path; a reported endpoint carrying userinfo,
    a query or a fragment, or a scheme other than http/https, proves no
    destination at all, because the transfer cannot resolve that form.
    The location passes through
    exactly as reported: core owns the object-key prefix rule, so this
    reduction never re-normalizes it.
    """
    if not isinstance(raw, dict):
        return None
    backend = str(raw.get("backend") or "").strip().lower()
    if backend in {"filesystem", "file"}:
        backend = "local"
    if backend == "local":
        media_root = str(raw.get("media_root") or "").strip()
        if not media_root:
            return None
        return {"backend": "local", "media_root": media_root}
    if backend not in {"s3", "r2"}:
        return None
    bucket_name = str(raw.get("bucket_name") or "").strip()
    endpoint_raw = raw.get("endpoint_url")
    if not bucket_name or not isinstance(endpoint_raw, str) or not endpoint_raw.strip():
        return None
    endpoint = _normalized_media_endpoint(endpoint_raw)
    if endpoint is None:
        return None
    return {
        "backend": backend,
        "bucket_name": bucket_name,
        "endpoint_url": endpoint,
        "location": str(raw.get("location") or ""),
    }


def _media_destination_from_surface(media_payload: Any) -> dict[str, str] | None:
    """Return the destination a media surface result recorded, verbatim.

    Recorded destinations were reduced once when their receipt was
    written; comparing them verbatim keeps the core-reported prefix the
    single normalization the value ever receives.
    """
    if not isinstance(media_payload, dict):
        return None
    destination = media_payload.get("target_destination")
    return dict(destination) if isinstance(destination, dict) else None


def _endpoint_form_unresolvable(configured_endpoint: object) -> bool:
    """Whether a configured endpoint has a form the S3 client cannot resolve.

    Query, fragment and userinfo components, and any scheme other than
    http/https, make the transfer's endpoint resolution fail, even
    though a dry run that never uploads can report ready. Such a
    configuration proves no destination for resume.
    """
    if not isinstance(configured_endpoint, str) or not configured_endpoint.strip():
        return False
    try:
        parsed = urlparse(configured_endpoint.strip())
        scheme = (parsed.scheme or "https").lower()
        return bool(
            parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or scheme not in {"http", "https"}
        )
    except ValueError:
        return True


def _require_media_destination_match(
    latest_execute_record: dict[str, Any],
    current_destination_raw: Any,
) -> None:
    """Refuse carried media completion the current destination cannot prove.

    ``current_destination_raw`` is the destination a fresh dry-run media
    sync just resolved through the transfer's own storage selection, so
    both sides of the comparison are observed by the transfer itself.
    The recorded side compares verbatim as stored; only the fresh side
    is reduced, once, from what the dry run just reported.
    """
    payload = latest_execute_record.get("payload")
    recorded = (
        _media_destination_from_surface(payload.get("media"))
        if isinstance(payload, dict)
        else None
    )
    current = _normalize_media_destination(current_destination_raw)
    if recorded is None or current is None or recorded != current:
        raise click.ClickException(
            "Cannot resume execute because the latest execute record's "
            "media_destination does not match this run; refusing to carry "
            "its results over. Reconcile the current target state by hand "
            "first, then start a fresh execute without --resume for "
            "deliberately selected surfaces; never repeat a completed "
            "database restore from a refused receipt."
        )


def _require_execute_record_identity(
    context: DisasterRecoveryContext,
    latest_execute_record: dict[str, Any],
    *,
    snapshot_id: str,
) -> None:
    """Refuse resume when the stored receipt does not prove this run's identity.

    A carried execute result is evidence about the snapshot, route, source
    and target it was recorded against. Resuming under a different snapshot
    or destination must refuse before any effect instead of crediting the
    earlier run's completed surfaces to the new destination, and a receipt
    that omits its identity proves nothing about this run.
    """
    payload = latest_execute_record.get("payload")
    if not isinstance(payload, dict):
        raise click.ClickException(
            "Cannot resume execute because the latest execute record does not "
            "contain a structured payload."
        )

    def _refuse(field: str) -> click.ClickException:
        return click.ClickException(
            f"Cannot resume execute because the latest execute record's {field} "
            "does not match this run; refusing to carry its results over. "
            "Reconcile the current target state by hand first, then start a "
            "fresh execute without --resume for deliberately selected "
            "surfaces; never repeat a completed database restore from a "
            "refused receipt."
        )

    if payload.get("snapshot_id") != snapshot_id:
        raise _refuse("snapshot_id")
    if payload.get("route") != context.route.label:
        raise _refuse("route")
    expected_source = {
        "environment": context.route.source_environment,
        "service": context.source_service,
        "railway_environment": context.source_railway_environment,
        "endpoint": context.source_endpoint,
    }
    if payload.get("source") != expected_source:
        raise _refuse("source")
    expected_target = {
        "environment": context.route.target_environment,
        "service": context.target_service,
        "railway_environment": context.target_railway_environment,
        "endpoint": context.target_endpoint,
    }
    if payload.get("target") != expected_target:
        raise _refuse("target")
    if not any(
        isinstance(payload.get(surface_name), dict)
        for surface_name in _DR_EXECUTE_SURFACES
    ):
        raise click.ClickException(
            "Cannot resume execute because the latest execute record does not "
            "contain any surface results."
        )


def _resolve_execute_surface_selection(
    *,
    latest_execute_record: dict[str, Any] | None,
    database: bool,
    media: bool,
    env_vars: bool,
    resume: bool,
) -> tuple[str, ...]:
    """Resolve which DR surfaces should run for this execute invocation."""
    explicit_selection = tuple(
        surface_name
        for selected, surface_name in (
            (env_vars, "env_vars"),
            (database, "database"),
            (media, "media"),
        )
        if selected
    )
    if explicit_selection:
        return explicit_selection

    if not resume:
        raise click.ClickException(
            "Choose at least one operational surface: --database, --media, or --env-vars."
        )

    if latest_execute_record is None:
        raise click.ClickException(
            "Cannot resume execute because no prior execute record is stored for this route and snapshot."
        )

    payload = latest_execute_record.get("payload")
    if not isinstance(payload, dict):
        raise click.ClickException(
            "Cannot resume execute because the latest execute record does not contain a structured payload."
        )

    def _effective_status(surface_name: str) -> str:
        surface_payload = payload.get(surface_name)
        if not isinstance(surface_payload, dict):
            return ""
        if surface_name == "env_vars" and _env_completion_contradicted(surface_payload):
            return "manual_required"
        if (
            surface_name == "database"
            and str(surface_payload.get("status") or "").strip() == "manual_required"
            and surface_payload.get("do_not_rerun") is True
        ):
            # Do-not-rerun manual evidence is never a bare-resume retry:
            # repeating the replacement could destroy the restored state.
            return "completed"
        return str(surface_payload.get("status") or "").strip()

    return tuple(
        surface_name
        for surface_name in _DR_EXECUTE_SURFACES
        if _effective_status(surface_name) in _DR_EXECUTE_RETRYABLE_STATUSES
    )


def _surface_result_requires_follow_up(surface_payload: dict[str, Any]) -> bool:
    """Return whether one execute surface still needs additional work."""
    return (
        str(surface_payload.get("status") or "").strip()
        in _DR_EXECUTE_RETRYABLE_STATUSES
    )


def _surface_result_failed(surface_payload: dict[str, Any]) -> bool:
    """Return whether one executed surface ended in failure or partial failure.

    ``manual_required`` is not a failure: the surface reported a follow-up for
    the operator rather than a failed execution. ``incomplete`` is synthesized
    only after an earlier failure in the same run, so the earlier result already
    carries the failure.
    """
    return (
        str(surface_payload.get("status") or "").strip() in _DR_EXECUTE_FAILURE_STATUSES
    )


_COMPLETED_WITH_FAILURE_WARNING_CODES = frozenset(
    {
        "post_restore_check_failed",
        "restore_relink_failed",
        "restore_post_replacement_failed",
    }
)


def _surface_result_completed_with_failure_warning(
    surface_payload: dict[str, Any],
) -> bool:
    """Return whether a completed surface carries a completed-effects failure.

    The database surface completes (and finalizes) before its system
    check runs, and the checked relink runs after the catalog rewind
    before completion can be proved, so either failure there is a
    completed result with a warning, never a failed surface: the saved
    completed status is the do-not-rerun evidence resume relies on.
    The execute loop still treats it as a run failure (nonzero exit,
    remaining surfaces stop) without rewriting the surface.
    """
    if str(surface_payload.get("status") or "").strip() != "completed":
        return False
    warnings = surface_payload.get("warnings")
    if not isinstance(warnings, list):
        return False
    return any(
        isinstance(warning, dict)
        and warning.get("code") in _COMPLETED_WITH_FAILURE_WARNING_CODES
        for warning in warnings
    )


def _surface_result_check_failed(surface_payload: dict[str, Any]) -> bool:
    """Return whether a completed surface carries a post-check failure."""
    if str(surface_payload.get("status") or "").strip() != "completed":
        return False
    warnings = surface_payload.get("warnings")
    if not isinstance(warnings, list):
        return False
    return any(
        isinstance(warning, dict) and warning.get("code") == "post_restore_check_failed"
        for warning in warnings
    )


def _do_not_rerun_replacement_proved(surface_payload: dict[str, Any]) -> bool:
    """Return whether do-not-rerun evidence proves the target was replaced.

    Post-replacement failures record proved replacement (typed
    ``PostReplacementAdapterFailure`` or the authored already-replaced
    error); lost-response and uncertain failures record an unconfirmed
    outcome instead.  Guidance must keep those words distinct.
    """
    if surface_payload.get("error_type") == "PostReplacementAdapterFailure":
        return True
    return str(surface_payload.get("error") or "").startswith(
        "The database restore already replaced"
    )


def _parse_receipt_timestamp(value: object) -> datetime | None:
    """Return one aware receipt/dump timestamp, or ``None`` when unprovable."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _stale_database_receipt(
    latest_execute_record: dict[str, Any] | None,
    snapshot_report: dict[str, Any],
) -> bool:
    """Return whether the latest receipt predates a proved database replacement.

    A resumed attempt whose replacement completed but whose receipt
    append failed leaves the previous receipt latest.  The current
    catalog proves the replacement when the snapshot dump's
    ``restored_at`` is later than that receipt's ``recorded_at`` — an
    artifact validation afterwards changes the dump status but never
    rewrites ``restored_at``, and the older receipt need not have
    selected the database surface at all.  A completed receipt is
    stale on the same terms: a newer deliberate restore whose receipt
    append failed must not let a bare resume recredit the earlier
    completion as the newer replacement's outcome.  A receipt recorded
    after the restore (a proved pre-effect failure on a later attempt)
    keeps its retry.  Legacy receipts without either timestamp fall
    back to a retryable database status against an already-restored
    dump.
    """
    if latest_execute_record is None:
        return False
    payload = latest_execute_record.get("payload")
    if not isinstance(payload, dict):
        return False
    database_payload = payload.get("database")
    database_status = (
        str(database_payload.get("status") or "").strip()
        if isinstance(database_payload, dict)
        else ""
    )
    current_dump = snapshot_report.get("authoritative_dump")
    if not isinstance(current_dump, dict):
        return False
    restored_at = _parse_receipt_timestamp(current_dump.get("restored_at"))
    if database_status in {"skipped", ""} and restored_at is not None:
        # An omitted database surface proves no more than a skipped
        # one: neither selected the database, so neither can supersede
        # the catalog's restored_at evidence by being recorded later.
        # A receipt that never selected the database surface proves
        # nothing about a replacement that happened since; the dump's
        # restore time is the only database evidence it can be judged
        # against, and a fresh execute's skipped receipt must not
        # supersede it merely by being newer.
        return True
    if (
        "restored_at" in current_dump
        and restored_at is None
        and str(current_dump.get("status") or "").strip() != "restored"
    ):
        # The current report proves the dump was never restored;
        # validation alone is not replacement evidence.  A restored
        # status with a null timestamp (a legacy/unset restore time)
        # still proves replacement through the fallback below.
        return False
    # A carried database surface keeps the age of its original evidence
    # (see the stamp execute() applies on republication): an unrelated
    # surface resume must not launder a pre-replacement failure into a
    # fresh receipt timestamp.
    evidence_recorded_at = _parse_receipt_timestamp(
        database_payload.get("_evidence_recorded_at")
        if isinstance(database_payload, dict)
        else None
    ) or _parse_receipt_timestamp(latest_execute_record.get("recorded_at"))
    if restored_at is not None and evidence_recorded_at is not None:
        return restored_at > evidence_recorded_at
    return (
        database_status in _DR_EXECUTE_RETRYABLE_STATUSES | {"skipped", ""}
        and str(current_dump.get("status") or "").strip() == "restored"
    )


def _build_route_report(
    snapshot_report: dict[str, Any],
    *,
    route: str,
) -> dict[str, Any]:
    payloads = snapshot_report.get("sidecar_payloads") or {}
    if not isinstance(payloads, dict):
        raise click.ClickException(
            "Stored verification history for this snapshot is malformed: "
            "the sidecar payloads are not a structured mapping. "
            "Reconcile the stored verification evidence by hand before "
            "executing, resuming, or reporting; the stored evidence is "
            "preserved unchanged."
        )
    verification_filename = _primitives._PROMOTION_VERIFICATION_FILENAME
    payload_errors = snapshot_report.get("sidecar_payload_errors")
    if isinstance(payload_errors, dict) and (verification_filename in payload_errors):
        raise click.ClickException(
            "Stored verification history for this snapshot is malformed: "
            f"the '{verification_filename}' sidecar could not be loaded: "
            f"{payload_errors[verification_filename]} Reconcile the "
            "stored verification evidence by hand before executing, "
            "resuming, or reporting; the stored evidence is preserved "
            "unchanged."
        )
    if payload_errors is not None and not isinstance(payload_errors, dict):
        raise click.ClickException(
            "Stored verification history for this snapshot is malformed: "
            "the sidecar load errors are not a structured mapping. "
            "Reconcile the stored verification evidence by hand before "
            "executing, resuming, or reporting; the stored evidence is "
            "preserved unchanged."
        )
    if verification_filename not in payloads:
        # Genuinely absent history: no sidecar payload and no load error
        # for it, so there are no stored records to carry or report.
        records: list[Any] = []
    else:
        verification_payload = payloads[verification_filename]
        if not isinstance(verification_payload, dict):
            raise click.ClickException(
                "Stored verification history for this snapshot is malformed: "
                f"the '{verification_filename}' sidecar "
                "is not a structured mapping. Reconcile the stored "
                "verification evidence by hand before executing, resuming, "
                "or reporting; the stored evidence is preserved unchanged."
            )
        if "reports" not in verification_payload:
            raise click.ClickException(
                "Stored verification history for this snapshot is malformed: "
                f"the '{verification_filename}' sidecar has no 'reports' "
                "evidence. Reconcile the stored verification evidence by "
                "hand before executing, resuming, or reporting; the "
                "stored evidence is preserved unchanged."
            )
        records = verification_payload["reports"]
        if not isinstance(records, list):
            raise click.ClickException(
                "Stored verification history for this snapshot is malformed: "
                f"the '{verification_filename}' sidecar's "
                "'reports' is not a list. Reconcile the stored verification "
                "evidence by hand before executing, resuming, or reporting; "
                "the stored evidence is preserved unchanged."
            )
    route_records = [
        record
        for record in records
        if isinstance(record, dict) and record.get("route") == route
    ]
    latest_records: dict[str, dict[str, Any]] = {}
    for record in route_records:
        phase = str(record.get("phase") or "").strip()
        if phase:
            latest_records[phase] = record

    return {
        "snapshot_id": snapshot_report["snapshot_id"],
        "route": route,
        "source_environment": snapshot_report.get("source_environment"),
        "snapshot_status": snapshot_report.get("status"),
        "verification_records": route_records,
        "latest_records": latest_records,
    }


def _echo_json(payload: dict[str, Any]) -> None:
    click.echo(json.dumps(payload, indent=2, sort_keys=True))
