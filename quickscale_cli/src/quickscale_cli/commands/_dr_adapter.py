"""Adapter bridge and live-variable loading for the DR command surface.

Implementation detail of :mod:`quickscale_cli.commands.dr_commands`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

import json
import re
import subprocess
from typing import Any

import click

from quickscale_cli.commands._dr_context import DisasterRecoveryContext

import quickscale_cli.utils.project_manager as _project_manager
import quickscale_core.dr_engine._primitives as _primitives
from quickscale_core.dr_engine._safe_failures import SAFE_DR_ERROR_MARKER

_DOCKER_TRANSPORT_PATTERN = re.compile(
    r"Error response from daemon: "
    r"(?:No such container: [A-Za-z0-9][A-Za-z0-9_.-]*|"
    r"container [A-Za-z0-9][A-Za-z0-9_.-]* is not running)"
)


def _no_duplicate_members(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Reject a JSON object that repeats a member name."""
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate JSON member")
    return dict(pairs)


class _PostReplacementAdapterFailure(click.ClickException):
    """A framed database failure reported after the replacement completed.

    Unlike a lost response, the core authored this failure knowing the
    target database was already replaced, so the CLI records proved
    do-not-rerun evidence rather than an unconfirmed outcome.
    """


class _UnconfirmedAdapterOutcome(click.ClickException):
    """A database restore dispatch whose outcome was never received.

    Raised only for an unframed ``execute_database_restore`` bridge
    failure: the child may have completed the replacement and died (or
    lost its response) before reporting, so the CLI must record
    uncertain do-not-rerun evidence instead of a retryable failure.  A
    framed failure keeps the plain ``ClickException`` path: the core
    authored and classified that refusal itself.
    """


class _CaptureFailureReport(click.ClickException):
    """A capture failure carrying the adapter-owned structured report."""

    def __init__(self, message: str, report: dict[str, Any]) -> None:
        super().__init__(message)
        self.report = report


def _parse_failure_payload(
    raw: str,
    *,
    allow_report: bool,
) -> tuple[str, dict[str, Any] | None] | None:
    """Return one complete v1 failure payload, or ``None`` for any other shape."""
    text = raw.strip()
    prefix = "CommandError: "
    if text.startswith(prefix):
        text = text[len(prefix) :]
    if not text.startswith(SAFE_DR_ERROR_MARKER):
        return None
    frame = text[len(SAFE_DR_ERROR_MARKER) :]
    try:
        payload = json.loads(frame, object_pairs_hook=_no_duplicate_members)
    except json.JSONDecodeError, ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    message = payload.get("message")
    if not isinstance(message, str) or not message.strip():
        return None
    keys = set(payload)
    if keys == {"message"}:
        return message.strip(), None
    if (
        allow_report
        and keys == {"message", "report"}
        and isinstance(payload.get("report"), dict)
        and str(payload["report"].get("capture_outcome", "")).strip() == "failed"
    ):
        return message.strip(), payload["report"]
    return None


def _parse_failure_frame(raw: str) -> str | None:
    """Return one complete v1 failure message, or ``None`` for any other shape."""
    parsed = _parse_failure_payload(raw, allow_report=False)
    return parsed[0] if parsed is not None else None


def _call_adapter(
    function_name: str,
    /,
    **kwargs: Any,
) -> dict[str, Any]:
    """Call a DR adapter function inside the backend container.

    The JSON payload is piped through stdin (``docker exec -i``) instead
    of passing ``--args-json`` on the command line, keeping secret values
    off process argv.
    """
    args_json = json.dumps(kwargs, default=str)
    try:
        container_name = _project_manager.get_backend_container_name()
    except _project_manager.ProjectContainerNotFoundError as error:
        raise click.ClickException(str(error)) from error
    docker_command = [
        "docker",
        "exec",
        "-i",
        container_name,
        "python",
        "manage.py",
        "quickscale_backups_dr_adapter_call",
        function_name,
    ]

    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        docker_command,
        input=args_json,
        capture_output=True,
        text=True,
        # Undecodable bytes become replacements the generic withheld
        # outcome below handles; classified frames are ASCII-safe JSON
        # and decode unchanged.
        errors="replace",
        check=False,
    )

    if result.returncode == 0:
        try:
            parsed: Any = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            # A zero exit with an unreadable completion is a lost
            # outcome for the destructive restore, not a proved
            # pre-dispatch refusal: the replacement may have happened.
            raise _unframed_adapter_failure(
                function_name,
                f"DR adapter '{function_name}' returned invalid JSON.",
            ) from exc
        if not isinstance(parsed, dict):
            raise _unframed_adapter_failure(
                function_name,
                f"DR adapter '{function_name}' returned invalid JSON.",
            )
        if (
            function_name == "execute_database_restore"
            and str(parsed.get("status") or "") != "completed"
        ):
            # A syntactically valid object with no database outcome
            # proves nothing about a dispatched replacement.
            raise _unframed_adapter_failure(
                function_name,
                f"DR adapter '{function_name}' returned invalid JSON.",
            )
        return parsed

    stdout = result.stdout.strip()
    stderr = result.stderr.strip()
    if stdout and stderr:
        raise _unframed_adapter_failure(
            function_name,
            f"DR adapter '{function_name}' call failed; raw diagnostics are withheld. "
            "Run the documented read-only checks for the diagnosis.",
        )
    raw_output = stderr or stdout
    frame_payload = _parse_failure_payload(
        raw_output,
        allow_report=function_name == "capture_snapshot",
    )
    if frame_payload is not None:
        frame_message, failure_report = frame_payload
        if failure_report is not None:
            raise _CaptureFailureReport(frame_message, failure_report)
        if function_name == "execute_database_restore" and (
            _database_failure_completed_effects(frame_message)
        ):
            raise _PostReplacementAdapterFailure(frame_message)
        if function_name == "execute_database_restore" and (
            _database_failure_uncertain_outcome(frame_message)
        ):
            raise _UnconfirmedAdapterOutcome(frame_message)
        raise click.ClickException(frame_message)
    if _DOCKER_TRANSPORT_PATTERN.fullmatch(raw_output):
        raise click.ClickException(
            "Backend container is not running. Start services with 'quickscale up' first."
        )
    raise _unframed_adapter_failure(
        function_name,
        f"DR adapter '{function_name}' call failed; raw diagnostics are withheld. "
        "Run the documented read-only checks for the diagnosis.",
    )


_POST_REPLACEMENT_FAILURE_PREFIXES = (
    "Post-restore forward migration failed",
    "Unable to launch the post-restore forward migration",
    "The database restore completed, but",
    "The database restore completed and re-applied",
    "Restore executed, but",
)

_UNCERTAIN_OUTCOME_FAILURE_PREFIXES = ("Database restore failed for target",)


def _database_failure_completed_effects(message: str) -> bool:
    """Return whether an authored database failure followed replacement.

    The bridge frame leads with the adapter name, so classification
    looks past that prefix at the core-authored message: only these
    post-replacement failures mean the target database was already
    replaced when the failure was reported.
    """
    core_text = (
        message.split(" failed: ", 1)[-1]
        if message.startswith("DR adapter '")
        else message
    )
    return core_text.startswith(_POST_REPLACEMENT_FAILURE_PREFIXES)


def _database_failure_uncertain_outcome(message: str) -> bool:
    """Return whether a framed database failure cannot prove its outcome.

    A nonzero ``pg_restore`` exit can mean rollback or an ambiguous
    commit whose acknowledgement was lost, so the replacement state is
    uncertain rather than proved either way.
    """
    core_text = (
        message.split(" failed: ", 1)[-1]
        if message.startswith("DR adapter '")
        else message
    )
    return core_text.startswith(_UNCERTAIN_OUTCOME_FAILURE_PREFIXES)


def _unframed_adapter_failure(function_name: str, message: str) -> click.ClickException:
    """Return the failure for a bridge call that produced no classified frame.

    Only the destructive database restore reads a lost response as an
    unconfirmed outcome; every other surface keeps the plain failure.
    """
    if function_name == "execute_database_restore":
        return _UnconfirmedAdapterOutcome(message)
    return click.ClickException(message)


# Sidecar payloads a plan/execute snapshot fetch requests, in order.
_SNAPSHOT_SIDECAR_PAYLOADS = (
    _primitives._ENV_VAR_MANIFEST_FILENAME,
    _primitives._PROMOTION_VERIFICATION_FILENAME,
    _primitives._RELEASE_METADATA_FILENAME,
)


def _fetch_snapshot_report(
    context: DisasterRecoveryContext,
    *,
    snapshot_id: str,
    sidecar_payloads: tuple[str, ...] = (),
) -> dict[str, Any]:
    return _call_adapter(
        "fetch_snapshot_report",
        snapshot_id=snapshot_id,
        sidecar_payloads=list(sidecar_payloads),
    )


def _capture_snapshot_report(
    context: DisasterRecoveryContext,
    *,
    resume_snapshot_id: str | None = None,
) -> dict[str, Any]:
    try:
        return _call_adapter(
            "capture_snapshot",
            trigger="manual",
            resume_snapshot_id=resume_snapshot_id,
        )
    except _CaptureFailureReport as failure:
        return failure.report


def _record_verification(
    context: DisasterRecoveryContext,
    *,
    snapshot_id: str,
    phase: str,
    status: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return _call_adapter(
        "record_verification",
        snapshot_id=snapshot_id,
        route=context.route.label,
        phase=phase,
        status=status,
        payload=payload,
    )


def _set_rollback_pin(
    context: DisasterRecoveryContext,
    *,
    snapshot_id: str,
    hours: int,
    reason: str,
) -> dict[str, Any]:
    return _call_adapter(
        "set_rollback_pin",
        snapshot_id=snapshot_id,
        hours=hours,
        reason=reason,
    )


_TARGET_RUNTIME_DB_URL_ENV_VARS = (
    "QS_BACKUPS_DB_URL",
    "DATABASE_PUBLIC_URL",
    "DATABASE_URL",
)


def _run_media_sync(
    context: DisasterRecoveryContext,
    *,
    snapshot_id: str,
    dry_run: bool,
) -> dict[str, Any]:
    """Run media sync via the adapter, carrying route kind for Railway-target guard."""
    target_settings = dict(context.target_runtime_variables)
    # Follow the engine resolver's selector order: the first applicable
    # (present, nonempty) target DB URL wins. A sealed value (None) on
    # that first applicable selector reads back as absent to the engine,
    # which would silently fall back to a lower-priority URL or the
    # source database for purge history and the lifecycle lock. Refuse
    # before any transfer when the first applicable selector is sealed.
    for db_name in _TARGET_RUNTIME_DB_URL_ENV_VARS:
        if db_name not in target_settings:
            continue
        db_value = target_settings[db_name]
        if db_value is None:
            raise click.ClickException(
                "Cannot run media sync because the target database URL "
                f"({db_name}) is sealed and unreadable, so the target "
                "database cannot be resolved. Unseal the variable or set "
                "a readable target database URL, then retry."
            )
        if isinstance(db_value, str) and db_value.strip():
            break

    # Sealed storage selectors forward as JSON null, which the storage
    # selection would stringify into literal "None" credentials, bucket
    # or endpoint. Refuse by name before constructing a client; absent
    # selectors keep the engine's own refusal, readable ones proceed.
    def _sealed_setting(name: str) -> bool:
        return name in target_settings and target_settings[name] is None

    storage_backend = str(target_settings.get("QS_STORAGE_BACKEND") or "")
    storage_backend = storage_backend.strip().lower()
    if storage_backend in {"filesystem", "file"}:
        storage_backend = "local"
    required_storage_settings: tuple[str, ...] = ()
    if storage_backend in {"s3", "r2"}:
        required_storage_settings = (
            "AWS_STORAGE_BUCKET_NAME",
            "AWS_S3_ENDPOINT_URL",
            "AWS_S3_REGION_NAME",
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
        )
    elif storage_backend == "local":
        required_storage_settings = ("MEDIA_ROOT",)
    sealed_storage_settings = [
        name
        for name in ("QS_STORAGE_BACKEND", *required_storage_settings)
        if _sealed_setting(name)
    ]
    if sealed_storage_settings:
        raise click.ClickException(
            "Cannot run media sync because required target storage "
            f"setting(s) {', '.join(sealed_storage_settings)} are sealed "
            "and unreadable. Unseal them or set readable values, then retry."
        )
    target_settings["ROUTE_KIND"] = context.route.target_kind
    return _call_adapter(
        "sync_media",
        snapshot_id=snapshot_id,
        dry_run=dry_run,
        target_runtime_settings=target_settings,
    )


def _build_database_plan(
    context: DisasterRecoveryContext,
    snapshot_report: dict[str, Any],
) -> dict[str, Any]:
    return _call_adapter(
        "build_database_plan",
        snapshot_report=snapshot_report,
    )


def _execute_database_restore(
    context: DisasterRecoveryContext,
    snapshot_report: dict[str, Any],
    *,
    source_lost_confirmation: str | None = None,
) -> dict[str, Any]:
    allow_production = context.route.target_environment == "railway-production"
    return _call_adapter(
        "execute_database_restore",
        snapshot_report=snapshot_report,
        allow_production=allow_production,
        source_lost_confirmation=source_lost_confirmation,
    )


def _load_source_live_variables(
    context: DisasterRecoveryContext,
) -> dict[str, str | None]:
    if context.route.source_kind == "railway":
        return context.source_runtime_variables

    try:
        container_name = _project_manager.get_backend_container_name()
    except _project_manager.ProjectContainerNotFoundError as ownership_error:
        raise click.ClickException(str(ownership_error)) from ownership_error
    docker_command = [
        "docker",
        "exec",
        container_name,
        "env",
    ]
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        docker_command,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        error = (result.stderr or result.stdout or "unknown error").strip()
        raise click.ClickException(
            f"Unable to read source environment variables: {error}"
        )
    environment: dict[str, str | None] = {}
    for line in result.stdout.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        environment[key] = value
    return environment
