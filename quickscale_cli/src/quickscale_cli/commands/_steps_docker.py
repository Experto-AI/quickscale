"""Docker startup and migration step adapters for apply.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`.  The
startup and migration steps live beside the orchestration that calls them but
in their own module, so the orchestrator stays below the source-size gate.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from quickscale_cli.commands._types import ApplyContext, _FAILED_STEP
from quickscale_cli.utils._compose_identity import (
    DOCKER_RECOVERY_GUIDANCE,
    resolve_compose_identity,
)
from quickscale_cli.utils.docker_utils import build_backend_compose_environment

import quickscale_core.apply as _apply
import quickscale_cli.commands._finalize as _finalize
import quickscale_cli.commands._runtime as _runtime
import quickscale_cli.commands.apply_support as _apply_support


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
) -> tuple[bool | None, _runtime.StaleVolumePreflight]:
    """Run step 12: optional Docker startup; return whether Docker started.

    The returned preflight also carries the exact Compose model the volume
    census inspected, so step 13 can validate the same model before its
    migration child runs.
    """
    docker_started: bool | None = None
    preflight = _runtime.StaleVolumePreflight(True)
    if should_run(12):
        if should_auto_start_docker:
            if _runtime._should_check_stale_volumes(ctx):
                preflight = _runtime._preflight_stale_docker_volumes(
                    ctx.output_path,
                    non_interactive=non_interactive,
                )
                if not preflight.safe:
                    _finalize._abort_after_post_embed_failure(
                        ctx,
                        checkpoint_tree_id=checkpoint_tree_id,
                        failed_step=_FAILED_STEP["docker startup"],
                        reason=(
                            "Leftover Docker volumes from an earlier project of "
                            "the same name would corrupt this project's migration "
                            "history."
                        ),
                    )
            if preflight.fingerprint is None:
                resolution_failure = (
                    "Cannot resolve the Compose target. Fix Docker configuration first."
                )
                try:
                    environment = build_backend_compose_environment(
                        ctx.output_path,
                        base_environment=_apply_support._build_quickscale_env(),
                    )
                    _runtime._mark_generated_prefix(environment)
                    identity = resolve_compose_identity(
                        ctx.output_path, environment=environment
                    )
                except ValueError as error:
                    resolution_failure = (
                        f"Could not build this project's Docker identity: {error}"
                    )
                    identity = None
                if identity is None:
                    _finalize._abort_after_post_embed_failure(
                        ctx,
                        checkpoint_tree_id=checkpoint_tree_id,
                        failed_step=_FAILED_STEP["docker startup"],
                        reason=f"{resolution_failure} {DOCKER_RECOVERY_GUIDANCE}",
                    )
                    raise RuntimeError("Docker startup refusal returned unexpectedly")
                preflight = _runtime.StaleVolumePreflight(
                    True, identity, identity.config_digest, environment
                )
            docker_started = _runtime._start_docker(
                ctx.output_path,
                ctx.qs_config.docker.build,
                verbose_docker,
                compose_fingerprint=preflight.fingerprint,
                compose_environment=preflight.environment,
            )
            if not docker_started:
                _finalize._abort_after_post_embed_failure(
                    ctx,
                    checkpoint_tree_id=checkpoint_tree_id,
                    failed_step=_FAILED_STEP["docker startup"],
                    reason="Docker auto-start failed. Run 'quickscale logs' to inspect the failing service.",
                )
        if should_auto_start_docker and preflight.fingerprint is not None:
            environment = {}
            _runtime._carry_census_environment(environment, preflight.environment or {})
            checkpoint_step(
                _apply.APPLY_STEPS[11],
                docker_evidence={
                    "fingerprint": preflight.fingerprint,
                    "environment": environment,
                },
            )
        else:
            checkpoint_step(_apply.APPLY_STEPS[11])  # step 12
    return docker_started, preflight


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
) -> None:
    """Run step 13: database migrations in Docker or locally."""
    if should_run(13):
        if should_auto_start_docker and docker_started is None:
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["database migrations"],
                reason=f"The live Docker target is unproved. {DOCKER_RECOVERY_GUIDANCE}",
            )
            raise RuntimeError("Migration refusal returned unexpectedly")
        if should_auto_start_docker and docker_started:
            run_kwargs: dict[str, Any] = {}
            if (
                compose_preflight is not None
                and compose_preflight.fingerprint is not None
            ):
                run_kwargs = {
                    "compose_fingerprint": compose_preflight.fingerprint,
                    "compose_environment": compose_preflight.environment,
                }
            if not _runtime._run_migrations_in_docker(ctx.output_path, **run_kwargs):
                _finalize._abort_after_post_embed_failure(
                    ctx,
                    checkpoint_tree_id=checkpoint_tree_id,
                    failed_step=_FAILED_STEP["database migrations"],
                    reason=f"Migrations failed or Compose evidence changed. {DOCKER_RECOVERY_GUIDANCE}",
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
