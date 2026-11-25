"""Docker startup and migration step adapters for apply.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`.  The
startup and migration steps live beside the orchestration that calls them but
in their own module, so the orchestrator stays below the source-size gate.

The startup step proves the live target before attachment: a fresh project must
own no existing volume, and a retry must match the persisted Compose, daemon,
volume and database evidence.  It then starts Docker without migrations and
records the full evidence.  The migration step re-verifies the same evidence
and remains the only apply schema owner.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import subprocess
from typing import Any

from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_cli.commands._types import ApplyContext, _FAILED_STEP
from quickscale_cli.utils._compose_identity import (
    DOCKER_RECOVERY_GUIDANCE,
    resolve_compose_identity,
)
from quickscale_cli.utils.docker_utils import build_backend_compose_environment

import quickscale_core.apply as _apply
import quickscale_cli.commands._finalize as _finalize
import quickscale_cli.commands._development_up as _development_up
import quickscale_cli.commands._runtime as _runtime
import quickscale_cli.commands.apply_support as _apply_support
import quickscale_cli.utils._compose_start_lock as _compose_start_lock
import quickscale_cli.utils._docker_evidence as _docker_evidence


def _resolve_startup_identity(ctx: ApplyContext) -> _runtime.StaleVolumePreflight:
    """Resolve the Compose target, aborting when it cannot be proven."""
    resolution_failure = (
        "Cannot resolve the Compose target. Fix Docker configuration first."
    )
    try:
        environment = build_backend_compose_environment(
            ctx.output_path,
            base_environment=_apply_support._build_quickscale_env(),
        )
        _docker_evidence.mark_generated_prefix(environment)
        identity = resolve_compose_identity(ctx.output_path, environment=environment)
    except ValueError as error:
        resolution_failure = f"Could not build this project's Docker identity: {error}"
        identity = None
    if identity is None:
        raise _StartupRefusal(resolution_failure)
    return _runtime.StaleVolumePreflight(
        True, identity, identity.config_digest, environment
    )


class _StartupRefusal(RuntimeError):
    """Internal signal carrying the startup refusal reason."""


def _verify_saved_startup_target(
    ctx: ApplyContext,
    saved_evidence: Mapping[str, Any],
) -> _runtime.StaleVolumePreflight:
    """Verify a retry's persisted Compose/daemon/volume target."""
    check = _docker_evidence.verify_evidence(
        saved_evidence,
        ctx.output_path,
        base_environment=_apply_support._build_quickscale_env(),
        require_database=False,
    )
    if not check.ok:
        raise _StartupRefusal(
            f"The saved Docker target cannot be verified: {check.reason}"
        )
    assert check.identity is not None  # noqa: S101 - a verified target has one
    return _runtime.StaleVolumePreflight(
        True,
        check.identity,
        check.identity.config_digest,
        check.environment,
        dict(saved_evidence),
    )


def _startup_preflight(
    ctx: ApplyContext,
    *,
    saved_evidence: Mapping[str, Any] | None,
    first_provision: bool | None,
    resumed: bool,
    non_interactive: bool,
    discarded: bool,
    startup_attempted: bool,
) -> tuple[_runtime.StaleVolumePreflight, bool]:
    """Return the startup preflight and whether this is a first start."""
    if saved_evidence is not None:
        return _verify_saved_startup_target(ctx, saved_evidence), False
    if resumed and saved_evidence is None and startup_attempted:
        raise _StartupRefusal(
            "Docker startup was already attempted without saved target evidence, "
            "so another attachment cannot be proven safe. Reconcile the Compose "
            "project and its volumes, then use 'quickscale apply "
            "--discard-recovery' to start a fresh plan."
        )
    if (resumed or discarded) and first_provision is not False:
        restarted = _resolve_startup_identity(ctx)
        assert restarted.identity is not None  # noqa: S101 - resolved above
        conflict = _docker_evidence.first_start_volume_conflict(restarted.identity)
        if conflict is not None:
            if discarded:
                raise _StartupRefusal(
                    "Discarding a recovery record does not prove volume ownership. "
                    f"The volumes were left untouched ({conflict}). Review the "
                    "Compose project and reconcile existing resources separately."
                )
            raise _StartupRefusal(
                "This interrupted first start has no recorded Docker target "
                "evidence, so its volumes cannot be proven to belong to it. "
                f"The volumes were left untouched ({conflict}). Inspect them, "
                "then use 'quickscale apply --discard-recovery' only after "
                "reconciling any prior effects."
            )
        return restarted, True
    needs_first_start_guard = (
        _runtime._should_check_stale_volumes(ctx) or first_provision is True
    )
    preflight = _runtime.StaleVolumePreflight(True)
    if needs_first_start_guard:
        preflight = _runtime._preflight_stale_docker_volumes(
            ctx.output_path,
            non_interactive=non_interactive,
        )
        if not preflight.safe:
            raise _StartupRefusal(
                "Leftover Docker volumes from an earlier project of the same "
                "name would corrupt this project's migration history."
            )
    if preflight.fingerprint is None:
        preflight = _resolve_startup_identity(ctx)
    if needs_first_start_guard:
        assert preflight.identity is not None  # noqa: S101 - resolved above
        conflict = _docker_evidence.first_start_volume_conflict(preflight.identity)
        if conflict is not None:
            raise _StartupRefusal(
                f"This first start cannot prove volume ownership: {conflict}. "
                "Remove the conflicting volume only after confirming it is not "
                "needed."
            )
    return preflight, needs_first_start_guard


def _run_docker_startup_step(
    ctx: ApplyContext,
    *,
    post_embed_state: Any,
    checkpoint_tree_id: Any,
    should_auto_start_docker: bool,
    verbose_docker: bool,
    should_run: Callable[[int], bool],
    checkpoint_step: Callable[..., None],
    non_interactive: bool = False,
    saved_evidence: Mapping[str, Any] | None = None,
    first_provision: bool | None = None,
    resumed: bool = False,
    discarded: bool = False,
    startup_attempted: bool = False,
    mark_startup_attempted: Callable[[], None] | None = None,
) -> tuple[bool | None, _runtime.StaleVolumePreflight]:
    """Run step 12: optional Docker startup; return whether Docker started.

    The returned preflight carries the exact Compose model the startup
    inspected and the full evidence recorded for it, so step 13 can validate
    the same target before its migration child runs.
    """
    if not should_run(12):
        return None, _runtime.StaleVolumePreflight(True)
    if not should_auto_start_docker:
        checkpoint_step(_apply.APPLY_STEPS[11])  # step 12
        return None, _runtime.StaleVolumePreflight(True)
    try:
        preflight, first_start = _startup_preflight(
            ctx,
            saved_evidence=saved_evidence,
            first_provision=first_provision,
            resumed=resumed,
            non_interactive=non_interactive,
            discarded=discarded,
            startup_attempted=startup_attempted,
        )
        if first_start:
            assert preflight.identity is not None  # noqa: S101 - resolved above
            with _compose_start_lock.first_start_lock(preflight.identity.project_name):
                conflict = _docker_evidence.first_start_volume_conflict(
                    preflight.identity
                )
                if conflict is not None:
                    raise _StartupRefusal(
                        "This first start cannot prove volume ownership: "
                        f"{conflict}. Remove the conflicting volume only after "
                        "confirming it is not needed."
                    )
                return _start_and_record(
                    ctx,
                    preflight=preflight,
                    saved_evidence=saved_evidence,
                    first_start=True,
                    verbose_docker=verbose_docker,
                    checkpoint_tree_id=checkpoint_tree_id,
                    checkpoint_step=checkpoint_step,
                    mark_startup_attempted=mark_startup_attempted,
                )
        return _start_and_record(
            ctx,
            preflight=preflight,
            saved_evidence=saved_evidence,
            first_start=False,
            verbose_docker=verbose_docker,
            checkpoint_tree_id=checkpoint_tree_id,
            checkpoint_step=checkpoint_step,
            mark_startup_attempted=mark_startup_attempted,
        )
    except _StartupRefusal as refusal:
        _finalize._abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step=_FAILED_STEP["docker startup"],
            reason=f"{refusal}. {DOCKER_RECOVERY_GUIDANCE}",
        )
        raise RuntimeError("Docker startup refusal returned unexpectedly")


def _start_and_record(
    ctx: ApplyContext,
    *,
    preflight: _runtime.StaleVolumePreflight,
    saved_evidence: Mapping[str, Any] | None,
    first_start: bool,
    verbose_docker: bool,
    checkpoint_tree_id: Any,
    checkpoint_step: Callable[..., None],
    mark_startup_attempted: Callable[[], None] | None,
) -> tuple[bool, _runtime.StaleVolumePreflight]:
    """Mark the attempt, start Docker, record the target and checkpoint it."""
    if mark_startup_attempted is not None:
        mark_startup_attempted()
    if not _runtime._start_docker(
        ctx.output_path,
        ctx.qs_config.docker.build,
        verbose_docker,
        compose_fingerprint=preflight.fingerprint,
        compose_environment=preflight.environment,
        docker_evidence=saved_evidence,
        skip_migrations=True,
        first_start=first_start,
    ):
        _finalize._abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step=_FAILED_STEP["docker startup"],
            reason="Docker auto-start failed. Run 'quickscale logs' to inspect the failing service.",
        )
        raise RuntimeError("Docker startup refusal returned unexpectedly")
    assert preflight.identity is not None  # noqa: S101 - resolved above
    evidence = _docker_evidence.build_evidence(
        preflight.identity,
        environment=preflight.environment,
        include_database=True,
    )
    if evidence is None:
        _finalize._abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step=_FAILED_STEP["docker startup"],
            reason=(
                "Could not record the live Docker target after startup, so "
                f"migrations did not run. {DOCKER_RECOVERY_GUIDANCE}"
            ),
        )
        raise RuntimeError("Docker startup refusal returned unexpectedly")
    recorded = _runtime.StaleVolumePreflight(
        True,
        preflight.identity,
        preflight.fingerprint,
        preflight.environment,
        evidence,
    )
    checkpoint_step(
        _apply.APPLY_STEPS[11],
        docker_evidence=evidence,
        first_provision=False,
        docker_startup_attempted=False,
    )
    return True, recorded


def _migration_evidence(
    compose_preflight: _runtime.StaleVolumePreflight | None,
    saved_evidence: Mapping[str, Any] | None,
) -> tuple[dict[str, Any] | None, Mapping[str, str] | None]:
    """Return the evidence and environment carried into the migration stage."""
    evidence = (
        dict(compose_preflight.evidence)
        if compose_preflight is not None and compose_preflight.evidence is not None
        else (dict(saved_evidence) if saved_evidence is not None else None)
    )
    environment = (
        compose_preflight.environment if compose_preflight is not None else None
    )
    return evidence, environment


def _run_migrations(
    ctx: ApplyContext,
    *,
    evidence: dict[str, Any],
    environment: Mapping[str, str] | None,
    checkpoint_tree_id: Any,
) -> None:
    """Verify the full target and run the migration child."""
    base_environment = environment or _apply_support._build_quickscale_env()
    check = _docker_evidence.verify_evidence(
        evidence,
        ctx.output_path,
        base_environment=base_environment,
        require_database=True,
    )
    if not check.ok or check.identity is None:
        _finalize._abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step=_FAILED_STEP["database migrations"],
            reason=(
                f"The live Docker target is unproved: {check.reason}. "
                f"{DOCKER_RECOVERY_GUIDANCE}"
            ),
        )
        raise RuntimeError("Migration refusal returned unexpectedly")
    if not _runtime._run_migrations_in_docker(
        ctx.output_path,
        compose_fingerprint=check.identity.config_digest,
        compose_environment=environment,
        docker_evidence=evidence,
    ):
        _finalize._abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step=_FAILED_STEP["database migrations"],
            reason=f"Migrations failed or Compose evidence changed. {DOCKER_RECOVERY_GUIDANCE}",
        )
    _run_superuser_step(
        ctx,
        identity=check.identity,
        environment=environment,
        checkpoint_tree_id=checkpoint_tree_id,
    )


def _run_superuser_step(
    ctx: ApplyContext,
    *,
    identity: Any,
    environment: Mapping[str, str] | None,
    checkpoint_tree_id: Any,
) -> None:
    """Create the configured superuser after the schema is current."""
    config = getattr(ctx, "qs_config", None)
    if not isinstance(config, QuickScaleConfig):
        return
    try:
        _development_up._handle_superuser_after_up(
            config,
            identity=identity,
            project_path=ctx.output_path,
            environment=environment,
        )
    except subprocess.CalledProcessError as error:
        _finalize._abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step=_FAILED_STEP["database migrations"],
            reason=(
                "Database migrations completed, but Django superuser creation "
                f"failed (exit code {error.returncode}). Run "
                "'quickscale manage createsuperuser' after fixing the reported "
                "error."
            ),
        )


def _run_docker_migration(
    ctx: ApplyContext,
    *,
    evidence: dict[str, Any] | None,
    environment: Mapping[str, str] | None,
    docker_started: bool | None,
    checkpoint_tree_id: Any,
) -> None:
    """Run the Docker migration stage after proving its full target."""
    if evidence is None or not isinstance(evidence.get("database"), dict):
        _finalize._abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step=_FAILED_STEP["database migrations"],
            reason=(
                "No database target evidence is recorded for this apply, so "
                f"migrations did not run. {DOCKER_RECOVERY_GUIDANCE}"
            ),
        )
        raise RuntimeError("Migration refusal returned unexpectedly")
    if docker_started is None:
        pre_attachment = _docker_evidence.verify_evidence(
            evidence,
            ctx.output_path,
            base_environment=environment or _apply_support._build_quickscale_env(),
            require_database=False,
        )
        if not pre_attachment.ok:
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["database migrations"],
                reason=(
                    f"The live Docker target is unproved: "
                    f"{pre_attachment.reason}. {DOCKER_RECOVERY_GUIDANCE}"
                ),
            )
            raise RuntimeError("Migration refusal returned unexpectedly")
        live_target = _docker_evidence.verify_evidence(
            evidence,
            ctx.output_path,
            base_environment=environment or _apply_support._build_quickscale_env(),
            require_database=True,
            database_attempts=1,
        )
        if live_target.ok:
            environment = live_target.environment
            docker_started = True
        else:
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["database migrations"],
                reason=(
                    f"The live Docker target is unproved: {live_target.reason}. "
                    "Start the existing stopped containers without recreating them "
                    "(for example 'docker compose start' in the generated project) "
                    f"and re-run apply; no attachment was performed. {DOCKER_RECOVERY_GUIDANCE}"
                ),
            )
            raise RuntimeError("Migration refusal returned unexpectedly")
    if not docker_started:
        _finalize._abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step=_FAILED_STEP["database migrations"],
            reason=f"The live Docker target is unproved. {DOCKER_RECOVERY_GUIDANCE}",
        )
        raise RuntimeError("Migration refusal returned unexpectedly")
    _run_migrations(
        ctx,
        evidence=evidence,
        environment=environment,
        checkpoint_tree_id=checkpoint_tree_id,
    )


def _run_migration_step(
    ctx: ApplyContext,
    *,
    post_embed_state: Any,
    checkpoint_tree_id: Any,
    should_auto_start_docker: bool,
    docker_started: bool | None,
    should_run_local_migrations: bool,
    should_run: Callable[[int], bool],
    checkpoint_step: Callable[..., None],
    compose_preflight: _runtime.StaleVolumePreflight | None = None,
    saved_evidence: Mapping[str, Any] | None = None,
) -> None:
    """Run step 13: database migrations in Docker or locally.

    A Docker migration runs only after the persisted evidence matches the live
    Compose target, daemon, volume identities and PostgreSQL connection.  The
    identity is carried to the migration child, which re-verifies it before it
    addresses a container.
    """
    if not should_run(13):
        return
    if should_auto_start_docker:
        evidence, environment = _migration_evidence(compose_preflight, saved_evidence)
        _run_docker_migration(
            ctx,
            evidence=evidence,
            environment=environment,
            docker_started=docker_started,
            checkpoint_tree_id=checkpoint_tree_id,
        )
    elif should_run_local_migrations:
        if not _runtime._run_local_migrations(ctx.output_path):
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["database migrations"],
                reason=(
                    "Local database schema bootstrap (migrations or cache "
                    "table) failed. Inspect the child command output above "
                    "and re-run the failing command under the one-shot "
                    "privileged mode ('QS_PRIVILEGED_COMMAND=migrate' or "
                    "'QS_PRIVILEGED_COMMAND=createcachetable', with "
                    'QS_RUNTIME_DB_URL="").'
                ),
            )
    checkpoint_step(_apply.APPLY_STEPS[12])  # step 13
