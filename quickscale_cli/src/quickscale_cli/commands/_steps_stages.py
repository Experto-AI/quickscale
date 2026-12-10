"""Post-embed apply step bodies and their recovery checkpoints."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import click

import quickscale_core.apply as _apply
from quickscale_cli.commands._types import ApplyContext, _FAILED_STEP

import quickscale_cli.commands._context as _context
import quickscale_cli.commands._embedding as _embedding
import quickscale_cli.commands._finalize as _finalize
import quickscale_cli.commands._runtime as _runtime
import quickscale_cli.commands._state as _state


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
            verified_commit_shas=embed_result.verified_commit_shas,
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
    post_embed_state: Any,
    checkpoint_tree_id: Any,
    should_run: Callable[[int], bool],
    checkpoint_step: Callable[..., None],
) -> None:
    """Run steps 3 and 4: managed wiring and managed-file hash capture."""
    if should_run(3):
        # Step 3 wires the applied set the post-embed snapshot just recorded,
        # not the desired configuration: a module that embedding skipped
        # (--no-modules) stays out of managed wiring until a later apply
        # embeds it, while existing applied modules still regenerate.
        effective_modules = sorted(post_embed_state.modules)
        if not _context._regenerate_managed_wiring_for_apply(ctx, effective_modules):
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
