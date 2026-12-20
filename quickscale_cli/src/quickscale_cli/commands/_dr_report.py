"""Plan payloads, execute selection, and report assembly for DR commands.

Implementation detail of :mod:`quickscale_cli.commands.dr_commands`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

from copy import deepcopy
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
    return {
        "backend": backend,
        "bucket_name": bucket_name,
        "endpoint_url": f"{scheme}://{host_part}{port_part}{path_part}",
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


def _surface_result_check_failed(surface_payload: dict[str, Any]) -> bool:
    """Return whether a completed surface carries a post-check failure.

    The database surface completes (and finalizes) before its system
    check runs, so a check failure there is a completed result with a
    ``post_restore_check_failed`` warning, never a failed surface: the
    saved completed status is the do-not-rerun evidence resume relies
    on.  The execute loop still treats it as a run failure (nonzero
    exit, remaining surfaces stop) without rewriting the surface.
    """
    if str(surface_payload.get("status") or "").strip() != "completed":
        return False
    warnings = surface_payload.get("warnings")
    if not isinstance(warnings, list):
        return False
    return any(
        isinstance(warning, dict) and warning.get("code") == "post_restore_check_failed"
        for warning in warnings
    )


def _build_route_report(
    snapshot_report: dict[str, Any],
    *,
    route: str,
) -> dict[str, Any]:
    payloads = snapshot_report.get("sidecar_payloads") or {}
    verification_payload = payloads.get(
        _primitives._PROMOTION_VERIFICATION_FILENAME, {}
    )
    records = verification_payload.get("reports", [])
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
