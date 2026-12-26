"""Top-level apply step execution and recovery checkpointing.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from typing import Any

import click
from quickscale_core.apply import (
    ApplyStep,
)

# AF6 Phase 2 — core step bodies
from quickscale_cli.commands._types import (
    ApplyContext,
    EmbedModulesResult,
    _FAILED_STEP,
)
from quickscale_cli.commands._steps_docker import (
    _run_docker_startup_step as _run_docker_startup_step,
    _run_migration_step as _run_migration_step,
)
from quickscale_cli.commands._steps_recovery import (
    _resume_first_unsatisfied_step as _resume_first_unsatisfied_step,
)
from quickscale_cli.commands._steps_stages import (
    _checkpoint_post_embed_steps as _checkpoint_post_embed_steps,
    _resume_post_embed_state as _resume_post_embed_state,
    _run_dependency_setup_step as _run_dependency_setup_step,
    _run_env_example_sync_steps as _run_env_example_sync_steps,
    _run_final_apply_steps as _run_final_apply_steps,
    _run_managed_artifact_steps as _run_managed_artifact_steps,
    _run_module_dependency_steps as _run_module_dependency_steps,
)

import quickscale_cli.commands._apply_intent as _apply_intent
import quickscale_cli.commands._apply_lock as _apply_lock
import quickscale_cli.commands._context as _context
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._state as _state
import quickscale_core.apply as _apply
import quickscale_core.generator.analytics_assets as _analytics_assets
import quickscale_cli.commands._finalize as _finalize
import quickscale_cli.commands._generation as _generation
import quickscale_cli.commands._git_ops as _git_ops
import quickscale_cli.commands._steps_lock as _steps_lock
import quickscale_cli.commands._steps_recovery as _steps_recovery
import quickscale_cli.commands._embedding as _embedding
import quickscale_cli.utils.module_checkpoints as _module_checkpoints
from quickscale_cli.utils._compose_identity import (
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

    # A pending Docker effect may still have a live child that mounts this
    # checkout.  Refuse before regeneration or any gate write can replace the
    # recovery evidence or rewrite those inputs.
    _steps_recovery._refuse_unsettled_recovery(ctx)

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
            # Re-prove the prepared root under this lock before admission,
            # snapshot refresh, cleanup or generation can write.
            _generation._verify_resolved_root_after_lock(ctx)
            _operation_admission.enforce_project_admission(
                ctx.output_path, operation="apply"
            )
            _state._refresh_regeneration_snapshot(ctx)
            # The pre-lock probe cannot see a binding a concurrent startup
            # writes afterwards.  Admit the re-read namespace under this
            # project lock before regeneration, normalization or discard can
            # replace the record or a surviving child's mounted inputs.
            namespace_scope = ExitStack()
            try:
                admitted_namespace = (
                    _steps_recovery._admit_recovery_before_regeneration(
                        ctx, namespace_scope
                    )
                )
                _apply_intent.enforce_pending_recovery_before_regeneration(ctx)
                _generation._verify_publication_lock(lock, ctx.output_path)
                _generation._prepare_apply_project(
                    ctx,
                    force,
                    apply_lock=lock,
                    require_empty=prelock_publishable_empty,
                    no_modules=no_modules,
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
                    namespace_lock=namespace_scope,
                    admitted_namespace=admitted_namespace,
                )
            finally:
                namespace_scope.close()
        finally:
            lock.release()
        return

    # An empty or never-created target cannot carry a sibling journal, so it
    # may generate first.  Publication acquires the destination lock before
    # its staged move and returns that held lock; this run adopts it so the
    # same ownership covers Git initialization and the step runner.
    lock = None
    namespace_scope = ExitStack()
    try:
        admitted_namespace = _steps_recovery._admit_recovery_before_regeneration(
            ctx, namespace_scope
        )
        _generation._prepare_apply_project(
            ctx,
            force,
            require_empty=prelock_publishable_empty,
            no_modules=no_modules,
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
            namespace_lock=namespace_scope,
            admitted_namespace=admitted_namespace,
        )
    finally:
        namespace_scope.close()
        if lock is not None:
            lock.release()
        elif isinstance(ctx, ApplyContext):
            pending = getattr(ctx, "late_apply_lock", None)
            if pending is not None:
                pending.release()
                ctx.late_apply_lock = None


def _split_scheduled_embeds(
    output_path: Path,
    modules: list[str],
) -> tuple[list[str], dict[str, str]]:
    """Split scheduled modules into pending embeds and verified completions.

    Classification runs before the pre-embed dirty-tree gate: a module whose
    local checkpoint, subtree trailer and worktree all prove completion is
    carried into state without re-adding it, while any other existing prefix
    refuses as ambiguous before a subtree operation can touch it.
    """
    states = {
        module_name: _module_checkpoints.classify_embed_checkpoint(
            output_path, module_name
        )
        for module_name in modules
    }
    ambiguous = {
        module_name: state
        for module_name, state in states.items()
        if state.status is _module_checkpoints.EmbedCheckpointStatus.AMBIGUOUS
    }
    if ambiguous:
        click.secho(
            "\n❌ Cannot continue module embedding: an existing module path "
            "cannot be proven a completed QuickScale embed:",
            fg="red",
            err=True,
        )
        for module_name in sorted(ambiguous):
            reason = ambiguous[module_name].reason or (
                "the module path cannot be verified"
            )
            click.echo(f"  • {module_name}: {reason}", err=True)
        click.echo(
            "\nThe completed module checkpoints stay in local history. Repair "
            "or remove the named module path(s) and re-run 'quickscale apply'.",
            err=True,
        )
        raise click.Abort()

    completed = {
        module_name: state.commit_sha
        for module_name, state in states.items()
        if state.status is _module_checkpoints.EmbedCheckpointStatus.COMPLETED
        and state.commit_sha is not None
    }
    pending = [
        module_name
        for module_name in modules
        if states[module_name].status
        is _module_checkpoints.EmbedCheckpointStatus.ABSENT
    ]
    return pending, completed


def _with_verified_embeds(
    result: EmbedModulesResult,
    completed: dict[str, str],
) -> EmbedModulesResult:
    """Carry a retry's verified completed embeds into the step result.

    The modules were embedded before the interruption; leaving them out
    would drop their refs from the post-embed snapshot, while re-adding them
    would collide with the existing subtree prefix.  Their verified split
    refs travel with the newly embedded modules' provenance into state.yml.
    """
    if not completed:
        return result
    embedded_modules = [
        *completed,
        *(
            module_name
            for module_name in result.embedded_modules
            if module_name not in completed
        ),
    ]
    verified = {**completed, **(result.verified_commit_shas or {})}
    return replace(
        result,
        embedded_modules=embedded_modules,
        verified_commit_shas=verified,
    )


def _embed_modules_for_apply(
    ctx: ApplyContext,
    *,
    no_modules: bool,
    split_ref_overrides: Mapping[str, str] | None,
) -> Any:
    """Run step 1 and fail closed with the partial-embed summary on error."""
    scheduled_modules = (
        ctx.delta.modules_to_add
        if ctx.existing_state
        else list(ctx.qs_config.modules.keys())
    )
    pending_modules = scheduled_modules
    completed_commit_shas: dict[str, str] = {}
    if not no_modules and scheduled_modules:
        retry_verification = _module_checkpoints.first_provision_retry_verification(ctx)
        if ctx.existing_state is not None:
            # An existing project restarts by classifying its scheduled
            # prefixes against local checkpoint evidence.
            pending_modules, completed_commit_shas = _split_scheduled_embeds(
                ctx.output_path, scheduled_modules
            )
        elif retry_verification is not None:
            # The preflight verified every prefix on this stateless retry
            # under the project lock; carry its completed refs without a
            # second classification.  Any other stateless target with module
            # paths was refused before generation could be skipped.
            completed_commit_shas = dict(retry_verification.module_shas)
            pending_modules = [
                module_name
                for module_name in scheduled_modules
                if module_name not in completed_commit_shas
            ]

    # For existing projects, commit any pending QuickScale config changes
    # (e.g. quickscale.yml updated by `quickscale plan`) before embedding
    # modules, so git subtree has a clean working directory to operate on.
    if ctx.existing_state is not None and scheduled_modules:
        _git_ops._commit_pending_config_changes(ctx.output_path)

    operation_token = getattr(ctx, "apply_operation_token", None)
    digest_kwargs: dict[str, Any] = (
        {"operation_token": operation_token} if isinstance(operation_token, str) else {}
    )
    # Embeds are seeded with the options this invocation admitted from its
    # selected configuration file, which may not be the default
    # ``quickscale.yml`` path.
    configured_modules = getattr(ctx.qs_config, "modules", None) or {}
    module_options: dict[str, dict[str, Any]] = {
        module_name: dict(getattr(module_config, "options", {}) or {})
        for module_name, module_config in configured_modules.items()
    }
    if split_ref_overrides:
        embed_result = _embedding._embed_modules_step(
            ctx.output_path,
            pending_modules,
            no_modules,
            ctx.existing_state,
            split_ref_overrides,
            module_options=module_options,
            **digest_kwargs,
        )
    else:
        embed_result = _embedding._embed_modules_step(
            ctx.output_path,
            pending_modules,
            no_modules,
            ctx.existing_state,
            module_options=module_options,
            **digest_kwargs,
        )
    embed_result = _with_verified_embeds(embed_result, completed_commit_shas)

    if embed_result.success:
        return embed_result

    if embed_result.commit_failure is True:
        observed_reason = embed_result.failure_message or (
            "QuickScale could not create a module checkpoint commit"
        )
    else:
        observed_reason = (
            f"required module '{embed_result.failed_module}' failed to embed"
        )

    # Persist successful partial embeds (explicit no-rollback contract).  A
    # checkpoint-commit failure keeps the modules whose checkpoints landed and
    # the verified provenance collected before the stop.  Only verified embed
    # references are recorded: previous options stay until a later wiring
    # step succeeds, so the next delta still computes the unapplied change
    # once the operator removes only the failed request.
    if not _state._save_project_state(
        ctx.output_path,
        ctx.qs_config,
        ctx.existing_state,
        embed_result.embedded_modules,
        ctx.delta,
        provenance_payloads=embed_result.provenance_payloads,
        verified_commit_shas=embed_result.verified_commit_shas,
        preserve_existing_options=True,
    ):
        _finalize._print_apply_failure_summary(
            failed_step=_FAILED_STEP["authoritative state persistence"],
            reason=(
                f"{observed_reason.rstrip('.')}, and QuickScale could not save "
                "partial authoritative state to .quickscale/state.yml."
            ),
        )
        raise click.Abort()
    _state._finish_partial_embed_recovery(ctx.output_path, ctx.qs_config)
    _finalize._print_apply_failure_summary(
        failed_step=_FAILED_STEP["module embedding"],
        reason=observed_reason,
    )
    raise click.Abort()


def _refresh_analytics_currency_before_gate(
    ctx: ApplyContext,
    *,
    post_embed_state: Any,
    checkpoint_tree_id: Any,
) -> None:
    """Keep analytics hashes current before the post-write gate records.

    A staged ``apply`` interrupted after wiring or after capture resumes
    past those steps, so the operator's hand adoption between runs lands
    at candidate bytes with no hash record. Re-running capture here —
    before the gate and the final recorder — persists the adopted
    shim/pair hashes first, so a token can never record ahead of its
    hash. When the shim still carries refused bytes, the gate below
    refuses; rolling the resume cursor back to the wiring stage makes
    the adoption rerun re-run wiring and capture instead of resuming
    past them.
    """
    output_path = getattr(ctx, "output_path", None)
    managed_files = getattr(post_embed_state, "managed_files", None)
    if not isinstance(output_path, Path) or not isinstance(managed_files, dict):
        return
    if _analytics_assets.analytics_currency_pending(output_path, managed_files):
        outcome = _state._capture_managed_file_hashes_after_apply(
            output_path, ctx.qs_config, post_embed_state
        )
        if not outcome.success:
            raise click.ClickException(
                "Managed analytics capture failed before the adoption "
                f"gate: {outcome.message}"
            )
        if not _state._persist_state_snapshot(output_path, post_embed_state):
            raise click.ClickException(
                "Managed analytics hashes were captured but "
                ".quickscale/state.yml could not be saved; fix the state "
                "file and re-run 'quickscale apply'."
            )
    shim_path = output_path / _analytics_assets.READER_SHIM_RELATIVE_PATH
    if shim_path.is_file() and not _analytics_assets.analytics_path_at_candidate_bytes(
        output_path, _analytics_assets.READER_SHIM_RELATIVE_PATH
    ):
        marked = _state._mark_apply_in_progress(
            output_path,
            checkpoint_tree_id=(
                checkpoint_tree_id if isinstance(checkpoint_tree_id, str) else "pending"
            ),
            resume_step_id="managed module wiring generation",
        )
        if not marked:
            raise click.ClickException(
                "The apply could not roll its resume cursor back to the "
                "managed wiring stage in .quickscale/apply-recovery.yml; "
                "fix or clear the recovery ledger and re-run "
                "'quickscale apply'."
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
    namespace_lock: ExitStack | None = None,
    admitted_namespace: str | None = None,
) -> None:
    """Execute the apply steps while holding the advisory lock.

    AF5 Phase 2: When *has_pending_post_embed_recovery* is ``True``, the
    function uses :class:`ApplyExecutor` to determine the first unsatisfied
    step from the recovery ledger's ``resume_checkpoint`` and skips
    already-completed non-destructive steps.  After each step executes, a
    checkpoint is written to the recovery ledger.

    A pending Docker recovery admits its recorded Compose namespace before any
    step can rewrite the checkout, and a checkpoint that already completed the
    Docker stages re-proves the live target before deploy or finalization
    trusts it.  *namespace_lock* and *admitted_namespace* carry the locked
    gate sequence's held admission into the Docker steps.
    """
    executor = _apply.ApplyExecutor(ctx.output_path)
    mutable_config = _apply.step_by_id("apply mutable config")
    auto_docker, local_migrations = _dependency_setup_flags(ctx, no_docker=no_docker)
    first_step: ApplyStep | None = None
    docker_ledger: _apply.RecoveryLedger | None = None
    if auto_docker or has_pending_post_embed_recovery:
        try:
            docker_ledger = executor.load_ledger()
        except _apply.LedgerError as error:
            raise click.ClickException(
                "Failed to read .quickscale/apply-recovery.yml: "
                f"{error}. Fix or clear the ledger and re-run 'quickscale apply'."
            ) from error
    if has_pending_post_embed_recovery:
        first_step = _resume_first_unsatisfied_step(
            executor,
            require_record=getattr(ctx, "has_pending_post_embed_recovery", None)
            is True,
            auto_docker=auto_docker,
        )
        if local_migrations and docker_ledger is not None:
            local_migrations = docker_ledger.first_provision is not True
    namespace_lock, admitted_namespace = _steps_recovery._admit_recovery_before_steps(
        ctx,
        docker_ledger,
        first_step,
        namespace_lock=namespace_lock,
        admitted_namespace=admitted_namespace,
        auto_docker=auto_docker,
    )

    first_index = (
        _apply.step_index(first_step.step_id) if first_step is not None else None
    )

    def _should_run(step_id: str) -> bool:
        """Return ``True`` when the named step should execute.

        A step executes when it is not before the recovery checkpoint's
        first unsatisfied step in registry order.
        """
        if first_index is None:
            return True
        return _apply.step_index(step_id) >= first_index

    def _mark_startup_attempted(project_name: str) -> None:
        """Persist the pre-start marker and its namespace before attachment."""
        try:
            executor.mark_docker_startup_attempted(project_name)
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

    post_embed_state, checkpoint_tree_id = _resume_post_embed_state(
        ctx, executor, embed_result, should_run=_should_run
    )

    # Narrow the optional types: the adapter raises click.Abort on failure,
    # so these are always populated past this point.
    assert post_embed_state is not None  # noqa: S101 - internal invariant guaranteed by the caller
    assert checkpoint_tree_id is not None  # noqa: S101 - internal invariant guaranteed by the caller

    # The post-embed snapshot is the first applied-state transition.  Record a
    # durable unfinished-apply marker before advancing state.yml, then persist
    # the snapshot.  A crash in between therefore leaves a pending ledger, and
    # the next apply resumes instead of treating the saved state as complete.
    if _should_run("post-embed state snapshot"):
        if not _state._mark_apply_in_progress(
            ctx.output_path,
            checkpoint_tree_id=checkpoint_tree_id,
            resume_step_id="post-embed state snapshot",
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
        should_run=_should_run,
        checkpoint_step=_checkpoint_step,
    )
    _run_managed_artifact_steps(
        ctx,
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

    _refresh_analytics_currency_before_gate(
        ctx,
        post_embed_state=post_embed_state,
        checkpoint_tree_id=checkpoint_tree_id,
    )

    # A deferred manual check must be satisfied by the writes above before
    # any destructive or remote operation runs.  A confirmation run
    # proceeds past unrecorded gaps by design (and records only passing
    # steps) but stops on recorded failures; a plain run stops here as
    # well, while --acknowledge-contract-vintage keeps its
    # one-invocation bypass for content/package gaps (not for a broken
    # recorded lockstep proof).  The final recorder verifies again after
    # the run.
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
        railway_target=(
            getattr(ctx, "railway_deploy_target", None)
            if getattr(ctx, "railway_deploy_requested", None) is True
            else None
        ),
    )

    _run_mutable_config_step(
        ctx, should_run=_should_run, checkpoint_step=_checkpoint_step
    )
    saved_evidence = (
        docker_ledger.docker_evidence if docker_ledger is not None else None
    )
    startup_attempted = (
        docker_ledger.docker_startup_attempted if docker_ledger is not None else False
    )
    with ExitStack() as docker_scope:
        # A caller-held admission covers the Docker stages; without one the
        # startup's acquisition lives here through migration.
        docker_namespace = (
            namespace_lock if namespace_lock is not None else docker_scope
        )
        docker_started, docker_preflight = _run_docker_startup_step(
            ctx,
            post_embed_state=post_embed_state,
            checkpoint_tree_id=checkpoint_tree_id,
            should_auto_start_docker=auto_docker,
            verbose_docker=verbose_docker,
            should_run=_should_run,
            checkpoint_step=_checkpoint_step,
            namespace_lock=docker_namespace,
            saved_evidence=saved_evidence,
            startup_attempted=startup_attempted,
            mark_startup_attempted=_mark_startup_attempted,
            admitted_namespace=admitted_namespace,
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
            namespace_lock=docker_namespace,
            admitted_namespace=admitted_namespace,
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
