"""Docker startup and migration step adapters for apply.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`; the
steps live beside their orchestrator so it stays below the source-size gate.

The startup step proves the live target before attachment: a fresh project must
own no existing volume, and a retry must match the persisted Compose, daemon,
volume and database evidence.  It then starts Docker without migrations and
records the full evidence.  The migration step re-verifies the same evidence
and remains the only apply schema owner.

A pending recovery also admits its recorded Compose namespace before any step
can rewrite the checkout a surviving Docker child mounts or replace its target
evidence; a checkpoint that completed the Docker stages re-proves that target
under the admission before deploy or finalization.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
import subprocess
from typing import Any

import click


from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_cli.commands._steps_recovery import (
    _StartupRefusal as _StartupRefusal,
    _hold_startup_namespace as _hold_startup_namespace,
    _resolve_startup_identity as _resolve_startup_identity,
)
from quickscale_cli.commands._types import ApplyContext, _FAILED_STEP
from quickscale_cli.utils._compose_identity import (
    DOCKER_RECOVERY_GUIDANCE,
    PENDING_OPERATION_GUIDANCE,
)

import quickscale_core.apply as _apply
import quickscale_cli.commands._finalize as _finalize
import quickscale_cli.commands._development_up as _development_up
import quickscale_cli.commands._runtime as _runtime
import quickscale_cli.commands.apply_support as _apply_support
import quickscale_cli.utils._compose_start_lock as _compose_start_lock
import quickscale_cli.utils._docker_evidence as _docker_evidence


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
    lock: ExitStack,
    saved_evidence: Mapping[str, Any] | None,
    startup_attempted: bool,
    admitted_namespace: str | None = None,
) -> _runtime.StaleVolumePreflight:
    """Verify saved ownership or prove vacancy under the namespace lock.

    *admitted_namespace* names a Compose project the caller already holds the
    namespace lock for; a matching target is not acquired twice.
    """
    if saved_evidence is not None:
        if not _docker_evidence.is_current_evidence(saved_evidence):
            raise _StartupRefusal("No current Docker target evidence is recorded")
        project_name = saved_evidence["compose"]["project"]
        # The verifier requires the resolved Compose project to match this key.
        if admitted_namespace != project_name:
            _hold_startup_namespace(lock, project_name)
        return _verify_saved_startup_target(ctx, saved_evidence)
    preflight = _resolve_startup_identity(ctx)
    assert preflight.identity is not None  # noqa: S101 - successfully resolved
    if admitted_namespace != preflight.identity.project_name:
        _hold_startup_namespace(lock, preflight.identity.project_name)
    if startup_attempted:
        raise _StartupRefusal(
            "Docker startup was already attempted without saved target evidence, "
            "so another attachment cannot be proven safe. Reconcile the Compose "
            "project and its volumes, then use 'quickscale apply "
            "--discard-recovery' to start a fresh plan."
        )
    conflict = _docker_evidence.first_start_volume_conflict(preflight.identity)
    if conflict is not None:
        raise _StartupRefusal(
            f"Cannot prove this apply can use the Docker target: {conflict}. "
            "The volumes were left untouched; inspect the existing Compose "
            "project or choose a separate namespace"
        )
    return preflight


@contextmanager
def _protect_docker_effect(project_name: str) -> Iterator[None]:
    """Record an uncertain outcome before sending a Docker mutation."""
    try:
        with _compose_start_lock.record_docker_effect(project_name):
            yield
    except OSError as error:
        raise _StartupRefusal("Cannot record or settle the Docker operation") from error


def _run_docker_startup_step(
    ctx: ApplyContext,
    *,
    post_embed_state: Any,
    checkpoint_tree_id: Any,
    should_auto_start_docker: bool,
    verbose_docker: bool,
    should_run: Callable[[int], bool],
    checkpoint_step: Callable[..., None],
    namespace_lock: ExitStack | None = None,
    saved_evidence: Mapping[str, Any] | None = None,
    startup_attempted: bool = False,
    mark_startup_attempted: Callable[[str], None] | None = None,
    admitted_namespace: str | None = None,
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
        with ExitStack() as local_lock:
            return _start_under_namespace(
                ctx,
                lock=namespace_lock if namespace_lock is not None else local_lock,
                saved_evidence=saved_evidence,
                startup_attempted=startup_attempted,
                verbose_docker=verbose_docker,
                checkpoint_tree_id=checkpoint_tree_id,
                checkpoint_step=checkpoint_step,
                mark_startup_attempted=mark_startup_attempted,
                admitted_namespace=admitted_namespace,
            )
    except _StartupRefusal as refusal:
        _finalize._abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step=_FAILED_STEP["docker startup"],
            reason=f"{refusal}. {DOCKER_RECOVERY_GUIDANCE}",
        )
        raise RuntimeError("Docker startup refusal returned unexpectedly")


def _start_under_namespace(
    ctx: ApplyContext,
    *,
    lock: ExitStack,
    saved_evidence: Mapping[str, Any] | None,
    startup_attempted: bool,
    verbose_docker: bool,
    checkpoint_tree_id: Any,
    checkpoint_step: Callable[..., None],
    mark_startup_attempted: Callable[[str], None] | None,
    admitted_namespace: str | None = None,
) -> tuple[bool, _runtime.StaleVolumePreflight]:
    """Prove admission and attach under the lock the runner holds through migration."""
    preflight = _startup_preflight(
        ctx,
        lock=lock,
        saved_evidence=saved_evidence,
        startup_attempted=startup_attempted,
        admitted_namespace=admitted_namespace,
    )
    return _start_and_record(
        ctx,
        preflight=preflight,
        saved_evidence=saved_evidence,
        first_start=saved_evidence is None,
        verbose_docker=verbose_docker,
        checkpoint_tree_id=checkpoint_tree_id,
        checkpoint_step=checkpoint_step,
        mark_startup_attempted=mark_startup_attempted,
    )


def _start_and_record(
    ctx: ApplyContext,
    *,
    preflight: _runtime.StaleVolumePreflight,
    saved_evidence: Mapping[str, Any] | None,
    first_start: bool,
    verbose_docker: bool,
    checkpoint_tree_id: Any,
    checkpoint_step: Callable[..., None],
    mark_startup_attempted: Callable[[str], None] | None,
) -> tuple[bool, _runtime.StaleVolumePreflight]:
    """Mark the attempt, start Docker, record the target and checkpoint it."""
    assert preflight.identity is not None  # noqa: S101 - resolved above
    if mark_startup_attempted is not None:
        mark_startup_attempted(preflight.identity.project_name)
    with _protect_docker_effect(preflight.identity.project_name):
        try:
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
                    reason=(
                        "Docker auto-start failed. Run 'quickscale logs' to inspect "
                        f"the failing service. {PENDING_OPERATION_GUIDANCE}"
                    ),
                )
                raise RuntimeError("Docker startup refusal returned unexpectedly")
        except KeyboardInterrupt:
            click.echo(f"\n{PENDING_OPERATION_GUIDANCE}", err=True)
            raise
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
    with _protect_docker_effect(evidence["compose"]["project"]):
        try:
            if not _runtime._run_migrations_in_docker(
                ctx.output_path,
                compose_fingerprint=check.identity.config_digest,
                compose_environment=environment,
                docker_evidence=evidence,
            ):
                raise _StartupRefusal(
                    "Migrations failed or Compose evidence changed. "
                    + PENDING_OPERATION_GUIDANCE.removesuffix(".")
                )
            _run_superuser_step(
                ctx,
                identity=check.identity,
                environment=environment,
                checkpoint_tree_id=checkpoint_tree_id,
            )
        except KeyboardInterrupt:
            click.echo(f"\n{PENDING_OPERATION_GUIDANCE}", err=True)
            raise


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
            apply_owned=True,
        )
    except _development_up.SuperuserStatusUnverified as error:
        _finalize._abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step=_FAILED_STEP["database migrations"],
            reason=(
                "Database migrations completed, but the superuser status probe "
                f"could not prove its outcome ({error}). "
                f"{PENDING_OPERATION_GUIDANCE} Re-run the original apply after "
                "settlement; do not create the superuser manually first."
            ),
        )
    except subprocess.CalledProcessError as error:
        _finalize._abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step=_FAILED_STEP["database migrations"],
            reason=(
                "Database migrations completed, but Django superuser creation "
                f"failed (exit code {error.returncode}). "
                f"{PENDING_OPERATION_GUIDANCE} Then fix the reported error and "
                "run 'quickscale manage createsuperuser'."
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
                    "No attachment was performed. Confirm earlier Docker operations "
                    "have settled and follow the Docker workflow guide's pending-operation "
                    f"procedure before any manual change. {DOCKER_RECOVERY_GUIDANCE}"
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
    namespace_lock: ExitStack | None = None,
    admitted_namespace: str | None = None,
) -> None:
    """Run step 13: database migrations in Docker or locally.

    A Docker migration runs only after the persisted evidence matches the live
    Compose target, daemon, volume identities and PostgreSQL connection.  The
    identity is carried to the migration child, which re-verifies it before it
    addresses a container.  *admitted_namespace* names a project the caller
    already holds the namespace lock for; the same target is not acquired
    twice.
    """
    if not should_run(13):
        return
    if should_auto_start_docker:
        evidence, environment = _migration_evidence(compose_preflight, saved_evidence)
        scope = namespace_lock if namespace_lock is not None else ExitStack()
        try:
            if docker_started is None and evidence is not None:
                if not _docker_evidence.is_current_evidence(evidence):
                    raise _StartupRefusal(
                        "No current Docker target evidence is recorded"
                    )
                project_name = evidence["compose"]["project"]
                if admitted_namespace != project_name:
                    _hold_startup_namespace(scope, project_name)
            _run_docker_migration(
                ctx,
                evidence=evidence,
                environment=environment,
                docker_started=docker_started,
                checkpoint_tree_id=checkpoint_tree_id,
            )
            checkpoint_step(_apply.APPLY_STEPS[12])  # step 13
            return
        except _StartupRefusal as refusal:
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["database migrations"],
                reason=f"{refusal}. {DOCKER_RECOVERY_GUIDANCE}",
            )
            raise RuntimeError("Migration refusal returned unexpectedly")
        finally:
            if namespace_lock is None:
                scope.close()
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
