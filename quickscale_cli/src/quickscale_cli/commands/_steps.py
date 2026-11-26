"""Top-level apply step execution and recovery checkpointing.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import ExitStack
from typing import Any

import click
from quickscale_core.apply import (
    ApplyStep,
)

# AF6 Phase 2 — core step bodies
from quickscale_cli.commands._types import ApplyContext, _FAILED_STEP
from quickscale_cli.commands._steps_docker import (
    _run_docker_startup_step as _run_docker_startup_step,
    _run_migration_step as _run_migration_step,
)

import quickscale_cli.commands._apply_intent as _apply_intent
import quickscale_cli.commands._apply_lock as _apply_lock
import quickscale_cli.commands._context as _context
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._state as _state
import quickscale_core.apply as _apply
import quickscale_cli.commands._finalize as _finalize
import quickscale_cli.commands._generation as _generation
import quickscale_cli.commands._git_ops as _git_ops
import quickscale_cli.commands._steps_lock as _steps_lock
import quickscale_cli.commands._embedding as _embedding
import quickscale_cli.commands._runtime as _runtime
import quickscale_cli.utils._docker_evidence as _docker_evidence
from quickscale_cli.utils._compose_identity import (
    DISCARD_DOCKER_RECOVERY,
    DOCKER_RECOVERY_GUIDANCE,
)
from quickscale_cli.commands._steps_helpers import (
    _dependency_setup_flags as _dependency_setup_flags,
    _run_mutable_config_step as _run_mutable_config_step,
)


def _execute_apply_steps(
    ctx: ApplyContext,
    force: bool,
    no_docker: bool,
    no_modules: bool,
    verbose_docker: bool = False,
    split_ref_overrides: Mapping[str, str] | None = None,
    *,
    split_refs_from_branches: bool = False,
    non_interactive: bool = False,
) -> None:
    """Execute the apply steps after confirmation."""
    click.echo("\n" + "=" * 50)
    click.echo("🔧 Starting apply process...")
    click.echo("=" * 50)

    # A pending recovery without authoritative state must be explicitly
    # discarded before regeneration can delete its record and local edits.
    _apply_intent.enforce_pending_recovery_before_regeneration(ctx)

    # Surface module version drift between state and legacy config early.
    # Drift is non-fatal: apply reconciles the two at finalize time.
    _state._warn_version_drift_for_apply(ctx.output_path, ctx.qs_config)

    lock: Any = None
    target_has_content = _steps_lock._apply_target_has_content(ctx.output_path)
    prelock_publishable_empty = getattr(ctx, "expected_publishable_empty", None)
    if not isinstance(prelock_publishable_empty, bool):
        prelock_publishable_empty = not target_has_content or (
            _generation._target_is_publishable_empty(ctx.output_path)
        )
    if target_has_content:
        # An existing target can carry a sibling journal or a recovery record
        # that a forced regeneration would replace before the locked admission
        # check.  Take the one apply lock first, then admit and refresh under
        # it, and keep that acquisition through generation, Git initialization
        # and the step runner.
        owned_lock = _apply_lock._advisory_lock.AdvisoryLock(
            ctx.output_path, operation="apply"
        )
        try:
            lock = _apply_lock._acquire_apply_lock(ctx.output_path, owned_lock)
        except BaseException:
            owned_lock.release()
            raise
        try:
            _operation_admission.enforce_project_admission(
                ctx.output_path, operation="apply"
            )
            _state._refresh_regeneration_snapshot(ctx)
            _apply_intent.enforce_pending_recovery_before_regeneration(ctx)
            _generation._verify_publication_lock(lock, ctx.output_path)
            _generation._prepare_apply_project(
                ctx,
                force,
                apply_lock=lock,
                require_empty=prelock_publishable_empty,
            )
            _steps_lock._run_locked_apply_sequence(
                ctx,
                force,
                no_docker,
                no_modules,
                verbose_docker,
                split_ref_overrides=split_ref_overrides,
                split_refs_from_branches=split_refs_from_branches,
                non_interactive=non_interactive,
                locked_runner=_execute_apply_steps_locked,
                verify_lock=lambda: _generation._verify_publication_lock(
                    lock, ctx.output_path
                ),
            )
        finally:
            lock.release()
        return

    # An empty or never-created target cannot carry a sibling journal, so it
    # may generate first.  Publication acquires the destination lock before
    # its staged move and returns that held lock; this run adopts it so the
    # same ownership covers Git initialization and the step runner.
    lock = None
    try:
        _generation._prepare_apply_project(
            ctx, force, require_empty=prelock_publishable_empty
        )
        late_lock = (
            getattr(ctx, "late_apply_lock", None)
            if isinstance(ctx, ApplyContext)
            else None
        )
        # Adopt the acquisition into a local owner before clearing the
        # context: a cancellation between the two still leaves exactly one
        # reachable owner for the finally below to release.
        lock = late_lock
        if late_lock is not None:
            ctx.late_apply_lock = None
        if lock is None:
            owned_lock = _apply_lock._advisory_lock.AdvisoryLock(
                ctx.output_path, operation="apply"
            )
            try:
                lock = _apply_lock._acquire_apply_lock(ctx.output_path, owned_lock)
            except BaseException:
                owned_lock.release()
                raise
        _generation._verify_publication_lock(lock, ctx.output_path)
        _steps_lock._run_locked_apply_sequence(
            ctx,
            force,
            no_docker,
            no_modules,
            verbose_docker,
            split_ref_overrides=split_ref_overrides,
            split_refs_from_branches=split_refs_from_branches,
            non_interactive=non_interactive,
            locked_runner=_execute_apply_steps_locked,
            verify_lock=lambda: _generation._verify_publication_lock(
                lock, ctx.output_path
            ),
        )
    finally:
        if lock is not None:
            lock.release()
        elif isinstance(ctx, ApplyContext):
            pending = getattr(ctx, "late_apply_lock", None)
            if pending is not None:
                pending.release()
                ctx.late_apply_lock = None


def _resume_first_unsatisfied_step(
    executor: _apply.ApplyExecutor,
    *,
    require_record: bool = True,
    auto_docker: bool = False,
) -> ApplyStep:
    """Return the recovery checkpoint's first unsatisfied step.

    A valid ledger with no checkpoint starts from step 1.  A ledger that
    cannot be read or parsed refuses before any step runs instead of being
    mistaken for a missing checkpoint.  *require_record* is false only for
    loose test doubles that simulate a pending recovery without a real file.

    A Docker-enabled resume past startup must carry current evidence that
    identifies the live target; the legacy ``{fingerprint, environment}``
    record and a missing record both refuse here.  The full live match happens
    in the Docker steps, before attachment or migration.
    """
    try:
        ledger = executor.load_ledger()
        if ledger is None:
            if require_record:
                raise click.ClickException(
                    "The apply recovery ledger .quickscale/apply-recovery.yml "
                    "disappeared while apply waited for the lock. Re-run "
                    "'quickscale apply'."
                )
            return _apply.resolve_resume_step(None)
        first_step = _apply.resolve_resume_step(ledger.resume_checkpoint)
        if auto_docker and ledger.resume_checkpoint is not None:
            if first_step.order > _apply.APPLY_STEPS[11].order:
                if not _docker_evidence.is_current_evidence(ledger.docker_evidence):
                    raise click.ClickException(
                        "The live Docker migration target cannot be proven from "
                        "this checkpoint: it records no verifiable Compose, "
                        "daemon, volume and database evidence. Reconcile the "
                        f"Compose project and its volumes first. {DISCARD_DOCKER_RECOVERY}"
                    )
            elif ledger.first_provision is None and ledger.docker_evidence is None:
                raise click.ClickException(
                    "This recovery record predates the durable first-provision "
                    "and Docker-target evidence, so QuickScale cannot prove what "
                    "the interrupted Docker startup did. Review the Compose "
                    "project and its volumes, then use 'quickscale apply "
                    "--discard-recovery' to start a fresh plan. It rolls back "
                    "nothing."
                )
        return first_step
    except _apply.LedgerError as error:
        raise click.ClickException(
            "Failed to read .quickscale/apply-recovery.yml: "
            f"{error}. Fix or clear the ledger and re-run 'quickscale apply'."
        ) from error


def _embed_modules_for_apply(
    ctx: ApplyContext,
    *,
    no_modules: bool,
    split_ref_overrides: Mapping[str, str] | None,
) -> Any:
    """Run step 1 and fail closed with the partial-embed summary on error."""
    modules_to_embed = (
        ctx.delta.modules_to_add
        if ctx.existing_state
        else list(ctx.qs_config.modules.keys())
    )

    # For existing projects, commit any pending QuickScale config changes
    # (e.g. quickscale.yml updated by `quickscale plan`) before embedding
    # modules, so git subtree has a clean working directory to operate on.
    if ctx.existing_state is not None and modules_to_embed:
        _git_ops._commit_pending_config_changes(ctx.output_path)

    if split_ref_overrides:
        embed_result = _embedding._embed_modules_step(
            ctx.output_path,
            modules_to_embed,
            no_modules,
            ctx.existing_state,
            split_ref_overrides,
        )
    else:
        embed_result = _embedding._embed_modules_step(
            ctx.output_path,
            modules_to_embed,
            no_modules,
            ctx.existing_state,
        )

    if embed_result.success:
        return embed_result

    # Persist successful partial embeds (explicit no-rollback contract).
    if not _state._save_project_state(
        ctx.output_path,
        ctx.qs_config,
        ctx.existing_state,
        embed_result.embedded_modules,
        ctx.delta,
        provenance_payloads=embed_result.provenance_payloads,
    ):
        _finalize._print_apply_failure_summary(
            failed_step=_FAILED_STEP["authoritative state persistence"],
            reason=(
                f"required module '{embed_result.failed_module}' failed to embed, "
                "and QuickScale could not save partial authoritative state to "
                ".quickscale/state.yml."
            ),
        )
        raise click.Abort()
    _state._finish_partial_embed_recovery(ctx.output_path, ctx.qs_config)
    _finalize._print_apply_failure_summary(
        failed_step=_FAILED_STEP["module embedding"],
        reason=f"required module '{embed_result.failed_module}' failed to embed",
    )
    raise click.Abort()


def _resume_post_embed_state(
    ctx: ApplyContext,
    executor: _apply.ApplyExecutor,
    embed_result: Any,
    *,
    should_run: bool,
) -> tuple[Any, Any]:
    """Return the post-embed state snapshot and its checkpoint tree id.

    A fresh post-embed snapshot is built when step 2 is about to run.  When
    resuming past step 2, the authoritative ``state.yml`` is the source of
    applied state; the ledger contributes only its git index checkpoint.
    """
    if should_run:
        return _finalize._exec_step_post_embed_snapshot(
            ctx,
            embed_result.embedded_modules,
            embed_result.provenance_payloads,
        )
    recovery_ledger = executor.load_ledger()
    if ctx.existing_state is None:
        raise click.ClickException(
            "Apply recovery records a completed post-embed step, but "
            ".quickscale/state.yml is missing. Remove "
            ".quickscale/apply-recovery.yml and re-run 'quickscale apply'."
        )
    checkpoint_tree_id = (
        recovery_ledger.git_index_checkpoint
        if recovery_ledger is not None
        else "pending"
    )
    return ctx.existing_state, checkpoint_tree_id


def _checkpoint_post_embed_steps(
    embed_result: Any,
    *,
    checkpoint_tree_id: Any,
    should_run: bool,
    checkpoint_step: Callable[..., None],
) -> None:
    """Write the step 1 and step 2 recovery checkpoints after the snapshot.

    Step 2 is always checkpointed when it ran, even when no new module was
    embedded, so every later checkpoint has an authoritative post-embed state
    in ``state.yml`` to resume from.  The ledger carries the checkpoint only.
    """
    if not should_run:
        return
    if _embedding._embed_modules_ran_successfully(embed_result):
        checkpoint_step(
            _apply.APPLY_STEPS[0],
            checkpoint_tree_id=checkpoint_tree_id,
        )  # step 1 — embed modules
    checkpoint_step(
        _apply.APPLY_STEPS[1],
        checkpoint_tree_id=checkpoint_tree_id,
    )  # step 2 — post-embed snapshot


def _run_managed_artifact_steps(
    ctx: ApplyContext,
    *,
    embedded_modules: Any,
    post_embed_state: Any,
    checkpoint_tree_id: Any,
    should_run: Callable[[int], bool],
    checkpoint_step: Callable[..., None],
) -> None:
    """Run steps 3 and 4: managed wiring and managed-file hash capture."""
    if should_run(3):
        if not _context._regenerate_managed_wiring_for_apply(ctx, embedded_modules):
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["managed module wiring generation"],
                reason="unable to render managed settings, URL, and integration files",
            )
        checkpoint_step(_apply.APPLY_STEPS[2])  # step 3

    if should_run(4):
        step4_outcome = _state._capture_managed_file_hashes_after_apply(
            ctx.output_path, ctx.qs_config, post_embed_state
        )
        if not step4_outcome.success:
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["capture managed file hashes"],
                reason=str(step4_outcome.message),
            )
        if not _state._persist_state_snapshot(ctx.output_path, post_embed_state):
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step="authoritative state persistence",
                reason=(
                    "managed file hashes were captured but QuickScale could not "
                    "save .quickscale/state.yml"
                ),
            )
        checkpoint_step(_apply.APPLY_STEPS[3])  # step 4


def _run_env_example_sync_steps(
    ctx: ApplyContext,
    *,
    post_embed_state: Any,
    checkpoint_tree_id: Any,
    should_run: Callable[[int], bool],
    checkpoint_step: Callable[..., None],
) -> None:
    """Run steps 5-7: gitignore hardening and env-example synchronization."""
    if should_run(5):
        if not _runtime._ensure_backups_gitignore_rules(ctx.output_path, ctx.qs_config):
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["backups gitignore hardening"],
                reason="Unable to update .gitignore with the configured private backups directory.",
            )
        checkpoint_step(_apply.APPLY_STEPS[4])  # step 5

    if should_run(6):
        if not _runtime._sync_notifications_env_example(ctx.output_path, ctx.qs_config):
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["notifications env example sync"],
                reason="Unable to update .env.example with the configured notifications env-var names.",
            )
        checkpoint_step(_apply.APPLY_STEPS[5])  # step 6

    if should_run(7):
        if not _runtime._sync_analytics_env_example(ctx.output_path, ctx.qs_config):
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["analytics env example sync"],
                reason="Unable to update .env.example with the configured analytics env-var names.",
            )
        checkpoint_step(_apply.APPLY_STEPS[6])  # step 7


def _run_module_dependency_steps(
    ctx: ApplyContext,
    *,
    post_embed_state: Any,
    checkpoint_tree_id: Any,
    should_run: Callable[[int], bool],
    checkpoint_step: Callable[..., None],
) -> None:
    """Run steps 8 and 9: billing env example and module dependency sync."""
    if should_run(8):
        if not _runtime._sync_billing_env_example(ctx.output_path, ctx.qs_config):
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["billing env example sync"],
                reason="Unable to update .env.example with the configured billing env-var names.",
            )
        checkpoint_step(_apply.APPLY_STEPS[7])  # step 8

    if should_run(9):
        if not _runtime._sync_project_module_dependencies_for_apply(
            ctx.output_path,
            ctx.qs_config,
        ):
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP["module dependency sync"],
                reason="Unable to reconcile embedded-module Poetry dependency entries in pyproject.toml.",
            )
        checkpoint_step(_apply.APPLY_STEPS[8])  # step 9


def _run_dependency_setup_step(
    ctx: ApplyContext,
    *,
    post_embed_state: Any,
    checkpoint_tree_id: Any,
    should_run: Callable[[int], bool],
    checkpoint_step: Callable[..., None],
) -> None:
    """Run step 10: poetry lock and dependency installation (no migrations)."""
    if should_run(10):
        if not _runtime._run_post_generation_steps(
            ctx.output_path,
        ):
            _finalize._abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step=_FAILED_STEP[
                    "post-generation dependency and migration setup"
                ],
                reason="Poetry lock refresh or dependency installation failed after module dependency sync.",
            )
        checkpoint_step(_apply.APPLY_STEPS[9])  # step 10


def _run_final_apply_steps(
    ctx: ApplyContext,
    *,
    post_embed_state: Any,
    checkpoint_tree_id: Any,
    no_docker: bool,
    docker_started: bool | None,
    should_run: Callable[[int], bool],
    checkpoint_step: Callable[..., None],
) -> None:
    """Run steps 14-16: Railway deploy, finalize, and next-steps display.

    No checkpoint follows finalize or display: those steps clear the recovery
    ledger, and writing another would recreate a stale one (AF5-CR-001).
    """
    if should_run(14):
        _finalize._exec_step_railway_deploy(
            ctx,
            post_embed_state,
            checkpoint_tree_id=checkpoint_tree_id,
        )
        checkpoint_step(_apply.APPLY_STEPS[13])  # step 14

    if should_run(15):
        _finalize._finalize_apply_state(
            ctx,
            post_embed_state,
            checkpoint_tree_id=checkpoint_tree_id,
        )

    if should_run(16):
        _finalize._display_next_steps(
            ctx.output_path,
            ctx.qs_config,
            no_docker,
            docker_started,
            existing_project=ctx.existing_state is not None,
        )


def _execute_apply_steps_locked(
    ctx: ApplyContext,
    force: bool,
    no_docker: bool,
    no_modules: bool,
    verbose_docker: bool = False,
    *,
    has_pending_post_embed_recovery: bool = False,
    split_ref_overrides: Mapping[str, str] | None = None,
    non_interactive: bool = False,
) -> None:
    """Execute the apply steps while holding the advisory lock.

    AF5 Phase 2: When *has_pending_post_embed_recovery* is ``True``, the
    function uses :class:`ApplyExecutor` to determine the first unsatisfied
    step from the recovery ledger's ``resume_checkpoint`` and skips
    already-completed non-destructive steps.  After each step executes, a
    checkpoint is written to the recovery ledger.
    """
    executor = _apply.ApplyExecutor(ctx.output_path)
    mutable_config = _apply.APPLY_STEPS[10]
    auto_docker, local_migrations = _dependency_setup_flags(ctx, no_docker=no_docker)
    first_step: ApplyStep | None = None
    if has_pending_post_embed_recovery:
        first_step = _resume_first_unsatisfied_step(
            executor,
            require_record=getattr(ctx, "has_pending_post_embed_recovery", None)
            is True,
            auto_docker=auto_docker,
        )
        if local_migrations and (ledger := executor.load_ledger()) is not None:
            local_migrations = ledger.first_provision is not True

    def _should_run(step_order: int) -> bool:
        """Return ``True`` when the step at *step_order* should execute
        (not be skipped by the recovery checkpoint)."""
        if first_step is None:
            return True
        return step_order >= first_step.order

    def _mark_startup_attempted() -> None:
        """Persist the pre-start marker before any Docker attachment."""
        try:
            executor.mark_docker_startup_attempted()
        except _apply.LedgerError as error:
            raise click.ClickException(
                "Could not record the Docker startup attempt in "
                ".quickscale/apply-recovery.yml; Docker was not started. "
                "Check that QuickScale can write the recovery file and directory."
            ) from error

    def _checkpoint_step(
        step: ApplyStep,
        *,
        checkpoint_tree_id: str | None = None,
        docker_evidence: dict[str, Any] | None = None,
        first_provision: bool | None = None,
        docker_startup_attempted: bool | None = None,
    ) -> None:
        """Write checkpoint progress for a completed step.

        Args:
            step: The step that just completed.
            checkpoint_tree_id: Optional git tree id to seed the
                recovery ledger with the real post-embed checkpoint
                instead of a placeholder (AF5-CR-002).
            docker_evidence: Optional versioned evidence identifying the
                live Docker target reached by this step.
            first_provision: Optional first-provision marker.  The Docker
                startup checkpoint clears it once the target is confirmed.
        """
        try:
            executor.checkpoint_step(
                step,
                checkpoint_tree_id=checkpoint_tree_id,
                docker_evidence=docker_evidence,
                first_provision=first_provision,
                docker_startup_attempted=docker_startup_attempted,
            )
        except _apply.LedgerError as error:
            if docker_evidence is not None:
                raise click.ClickException(
                    "Could not save Docker startup evidence in "
                    ".quickscale/apply-recovery.yml; apply stopped. "
                    "Check that QuickScale can write the recovery file and directory. "
                    f"{DOCKER_RECOVERY_GUIDANCE}"
                ) from error
            if step == mutable_config and auto_docker:
                raise click.ClickException(
                    "Could not save the checkpoint before Docker startup; "
                    "Docker was not started. Check that QuickScale can write "
                    ".quickscale/apply-recovery.yml and its directory."
                ) from error
            click.secho(
                f"⚠️  Could not write apply checkpoint for step "
                f"'{step.step_id}'. Continuing anyway.",
                fg="yellow",
            )

    embed_result = _embed_modules_for_apply(
        ctx, no_modules=no_modules, split_ref_overrides=split_ref_overrides
    )
    embedded_modules = embed_result.embedded_modules

    post_embed_state, checkpoint_tree_id = _resume_post_embed_state(
        ctx, executor, embed_result, should_run=_should_run(2)
    )

    # Narrow the optional types: the adapter raises click.Abort on failure,
    # so these are always populated past this point.
    assert post_embed_state is not None  # noqa: S101 - internal invariant guaranteed by the caller
    assert checkpoint_tree_id is not None  # noqa: S101 - internal invariant guaranteed by the caller

    # The post-embed snapshot is the first applied-state transition.  Record a
    # durable unfinished-apply marker before advancing state.yml, then persist
    # the snapshot.  A crash in between therefore leaves a pending ledger, and
    # the next apply resumes instead of treating the saved state as complete.
    if _should_run(2):
        if not _state._mark_apply_in_progress(
            ctx.output_path,
            checkpoint_tree_id=checkpoint_tree_id,
            resume_step_id=_apply.APPLY_STEPS[1].step_id,
        ):
            _finalize._print_apply_failure_summary(
                failed_step="authoritative state persistence",
                reason=(
                    "unable to record the unfinished apply in "
                    ".quickscale/apply-recovery.yml"
                ),
            )
            raise click.Abort()
        if not _state._persist_state_snapshot(ctx.output_path, post_embed_state):
            # Keep the marker: the state file is unchanged (the save is
            # atomic), and dropping the only unfinished-apply evidence could
            # turn the next run into a false no-op.
            _finalize._print_apply_failure_summary(
                failed_step="authoritative state persistence",
                reason=(
                    "unable to save the post-embed snapshot to .quickscale/state.yml"
                ),
            )
            raise click.Abort()

    _checkpoint_post_embed_steps(
        embed_result,
        checkpoint_tree_id=checkpoint_tree_id,
        should_run=_should_run(2),
        checkpoint_step=_checkpoint_step,
    )
    _run_managed_artifact_steps(
        ctx,
        embedded_modules=embedded_modules,
        post_embed_state=post_embed_state,
        checkpoint_tree_id=checkpoint_tree_id,
        should_run=_should_run,
        checkpoint_step=_checkpoint_step,
    )
    _run_env_example_sync_steps(
        ctx,
        post_embed_state=post_embed_state,
        checkpoint_tree_id=checkpoint_tree_id,
        should_run=_should_run,
        checkpoint_step=_checkpoint_step,
    )
    _run_module_dependency_steps(
        ctx,
        post_embed_state=post_embed_state,
        checkpoint_tree_id=checkpoint_tree_id,
        should_run=_should_run,
        checkpoint_step=_checkpoint_step,
    )
    _run_dependency_setup_step(
        ctx,
        post_embed_state=post_embed_state,
        checkpoint_tree_id=checkpoint_tree_id,
        should_run=_should_run,
        checkpoint_step=_checkpoint_step,
    )

    # A deferred manual check must be satisfied by the writes above before
    # any destructive or remote operation runs (SA336c).  A confirmation run
    # proceeds by design and reports the failure without recording it; a
    # plain run stops here, while --acknowledge-contract-vintage keeps its
    # one-invocation preflight bypass (SA336c4).  The final recorder verifies
    # again after the run.
    _context._enforce_post_write_adoption(ctx)

    # Late confirmation gate — destructive/remote phase (steps 11-16)
    # AF5 Phase 4: All destructive and remote operations — Docker startup,
    # database migrations (local and Docker), Railway deploy — are grouped
    # into this separately-confirmable phase so the operator can inspect
    # the non-destructive results of steps 1-10 before committing to
    # operations that touch the database, Docker, or external services.
    _finalize._confirm_destructive_remote_phase(
        should_auto_start_docker=auto_docker,
        should_run_local_migrations=local_migrations,
        non_interactive=non_interactive,
    )

    _run_mutable_config_step(
        ctx, should_run=_should_run, checkpoint_step=_checkpoint_step
    )
    docker_ledger = None
    if auto_docker:
        try:
            docker_ledger = executor.load_ledger()
        except _apply.LedgerError as error:
            raise click.ClickException(
                "Failed to read .quickscale/apply-recovery.yml: "
                f"{error}. Fix or clear the ledger and re-run 'quickscale apply'."
            ) from error
    saved_evidence = (
        docker_ledger.docker_evidence if docker_ledger is not None else None
    )
    first_provision = (
        docker_ledger.first_provision if docker_ledger is not None else None
    )
    startup_attempted = (
        docker_ledger.docker_startup_attempted if docker_ledger is not None else False
    )
    discarded = getattr(ctx, "discard_recovery", False) is True
    with ExitStack() as namespace_lock:
        docker_started, docker_preflight = _run_docker_startup_step(
            ctx,
            post_embed_state=post_embed_state,
            checkpoint_tree_id=checkpoint_tree_id,
            should_auto_start_docker=auto_docker,
            verbose_docker=verbose_docker,
            should_run=_should_run,
            checkpoint_step=_checkpoint_step,
            namespace_lock=namespace_lock,
            saved_evidence=saved_evidence,
            first_provision=first_provision,
            startup_attempted=startup_attempted,
            mark_startup_attempted=_mark_startup_attempted,
            resumed=has_pending_post_embed_recovery is True and not discarded,
            discarded=discarded,
        )
        _run_migration_step(
            ctx,
            post_embed_state=post_embed_state,
            checkpoint_tree_id=checkpoint_tree_id,
            should_auto_start_docker=auto_docker,
            docker_started=docker_started,
            should_run_local_migrations=local_migrations,
            should_run=_should_run,
            checkpoint_step=_checkpoint_step,
            compose_preflight=docker_preflight,
            saved_evidence=saved_evidence,
        )
    _run_final_apply_steps(
        ctx,
        post_embed_state=post_embed_state,
        checkpoint_tree_id=checkpoint_tree_id,
        no_docker=no_docker,
        docker_started=docker_started,
        should_run=_should_run,
        checkpoint_step=_checkpoint_step,
    )
