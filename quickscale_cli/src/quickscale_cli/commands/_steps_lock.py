"""Under-lock apply admission, source verification, gates, and intent binding.

Implementation detail of :mod:`quickscale_cli.commands._steps`; the caller
holds the shared project lock for the whole sequence.
"""

from __future__ import annotations

from collections.abc import Mapping

import click

from quickscale_cli.commands._types import ApplyContext

import quickscale_cli.commands._apply_intent as _apply_intent
import quickscale_cli.commands._config as _config
import quickscale_cli.commands._context as _context
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._split_refs as _split_refs


def _run_locked_apply_gates(
    ctx: ApplyContext,
    *,
    no_modules: bool,
    no_docker: bool,
    split_ref_overrides: Mapping[str, str] | None,
    split_refs_from_branches: bool,
    non_interactive: bool,
) -> tuple[bool, Mapping[str, str] | None]:
    """Run the under-lock admission and planning gates.

    Returns:
        ``(True, effective_split_refs)`` when the apply steps should run, or
        ``(False, effective_split_refs)`` when the run ends as an adoption or
        a settling no-op.
    """
    # The pre-lock preflight cannot see a journal another command created
    # while this apply waited for the lock; re-read it under the lock.
    _operation_admission.enforce_project_admission(ctx.output_path, operation="apply")

    # Reread the desired YAML before the intent gate can bind a recovery
    # ledger, so a source edit made while apply waited for the lock refuses
    # without leaving a stray ledger behind.
    _config._verify_desired_config_unchanged(ctx)

    # A legacy ledger has no intent, so the authoritative gate cannot
    # authorize the refresh's snapshot migration.  Refuse it here before any
    # state write; an explicit discard keeps the compatibility path.
    _apply_intent.enforce_legacy_recovery_before_refresh(ctx)

    # Re-read authoritative state and recompute delta after acquiring the
    # lock so that planning uses fresh state, not a stale pre-lock snapshot.
    _context._refresh_context_after_lock_or_refuse(ctx)
    # The embed set can change under the lock, so a set derived before it
    # would no longer cover exactly the modules being embedded.  Re-derive
    # rather than re-validating a stale map.
    if split_refs_from_branches:
        split_ref_overrides = _split_refs._expand_split_refs_from_branches(ctx)
    _split_refs._validate_split_ref_override_coverage(
        ctx,
        split_ref_overrides,
        no_modules=no_modules,
    )

    # SA347b: a recorded ledger is checked read-only before any write, so a
    # mismatched intent still refuses before desired state is rewritten.
    # Binding a new ledger waits until the source reread and delta gate below
    # pass, so neither refusal can leave a stray recovery pointer.
    _apply_intent.enforce_recorded_apply_intent(
        ctx,
        no_modules=no_modules,
        no_docker=no_docker,
        split_ref_overrides=split_ref_overrides,
        split_refs_from_branches=split_refs_from_branches,
    )

    # Re-run top-level gate decisions with the refreshed state so that stale
    # pre-lock no-op / immutable-change / config-removal decisions cannot
    # continue mutating under the lock if another apply won the race between
    # the initial read and lock acquisition (CR-002).  This runs before the
    # desired-state write and intent binding: a refreshed delta that cannot be
    # applied leaves both untouched.  Provenance repair and adoption are
    # recognized so a no-delta project continues into those paths.
    needs_adoption = _context._context_needs_adoption_refresh(ctx)
    _context._handle_delta_and_existing_state(
        ctx.delta,
        ctx.existing_state,
        has_pending_post_embed_recovery=ctx.has_pending_post_embed_recovery,
        has_pending_provenance_repair=(
            _context._provenance_repair_might_be_needed(ctx)
        ),
        has_pending_adoption=needs_adoption,
        has_pending_normalization=_config._normalization_pending(ctx),
        non_interactive=non_interactive,
    )

    # The desired YAML was read and normalized in memory before the lock.
    # Persist it only after the source reread under the lock and the delta
    # gate; a refusal here leaves no new recovery pointer behind.
    _config._persist_normalized_config_if_present(ctx)

    # Provenance repair writes applied state, so it runs only after the last
    # desired-source check above: a source refusal can no longer leave a
    # repaired SHA on disk.
    _context._attempt_provenance_repair_if_needed(ctx)

    # SA347b: bind this invocation's intent, or refuse progress recorded for a
    # different/unidentified one, after all source checks and before step 1.
    # Binding last means a source refusal cannot replace the prior ledger.
    _apply_intent.enforce_apply_intent(
        ctx,
        no_modules=no_modules,
        no_docker=no_docker,
        split_ref_overrides=split_ref_overrides,
        split_refs_from_branches=split_refs_from_branches,
    )

    # A confirmed adoption on a project with nothing else to apply is recorded
    # here, under the lock, after its desired state and provenance are settled,
    # so it is not discarded as a no-op (SA207).  The same path runs when the
    # project can prove a step with no flag: a managed/region class (SA336b), a
    # pin-proven package step (SA336c2), a verified manual or informational
    # step, or a present managed region whose body drifted (SA336c4).  The
    # managed wiring is regenerated first so the adoption carries the release's
    # settings schema; a failed regeneration records nothing.
    confirms_adoption = _context._context_confirms_contract_adoption(ctx)
    if (
        needs_adoption
        and not ctx.delta.has_changes
        and not ctx.has_pending_post_embed_recovery
    ):
        if not _context._regenerate_and_record_adoption(
            ctx, automatic=not confirms_adoption
        ):
            raise click.Abort()
        click.secho(
            "\n✅ Nothing else to do. Configuration matches applied state.",
            fg="green",
        )
        return False, split_ref_overrides

    if not ctx.delta.has_changes and not ctx.has_pending_post_embed_recovery:
        # A normalization-only run wrote its desired state above and has no
        # steps left; report the no-op instead of re-running the plan.
        click.secho(
            "\n✅ Nothing else to do. Configuration matches applied state.",
            fg="green",
        )
        return False, split_ref_overrides

    return True, split_ref_overrides
