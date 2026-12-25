"""Under-lock apply admission, source verification, gates, and intent binding.

Implementation detail of :mod:`quickscale_cli.commands._steps`; the caller
holds the shared project lock for the whole sequence.  A pending Docker
recovery admits its recorded namespace before the first gate write.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import click

from quickscale_cli.commands._types import ApplyContext

import quickscale_cli.commands._apply_evidence as _apply_evidence
import quickscale_cli.commands._apply_intent as _apply_intent
import quickscale_cli.commands._config as _config
import quickscale_cli.commands._context as _context
import quickscale_cli.commands._context_contract as _context_contract
import quickscale_cli.commands._context_provenance as _context_provenance
import quickscale_cli.commands.apply_support as _apply_support
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._split_refs as _split_refs
import quickscale_cli.commands._state as _state
import quickscale_cli.commands._steps_recovery as _steps_recovery
import quickscale_core.apply as _apply
import quickscale_core.project_state_manager as _project_state_manager
from quickscale_cli.commands._contract_vintage_support import (
    applied_mechanical_step_classes,
)
from quickscale_cli.commands.contract_vintage import (
    record_automatic_contract_adoption,
    record_contract_adoption,
)


def _reenforce_vintage_after_refresh(
    ctx: ApplyContext,
    verify_lock: Callable[[], None] | None,
) -> None:
    """Re-run the vintage gate on refreshed state for a recovery retry."""
    if verify_lock is not None:
        verify_lock()
    configured_modules = getattr(getattr(ctx, "qs_config", None), "modules", None)
    _context_contract.reenforce_apply_contract_vintage_after_refresh(
        ctx.existing_state,
        ctx.output_path,
        configured_modules=(
            set(configured_modules)
            if isinstance(configured_modules, Mapping)
            else set()
        ),
        delta_has_changes=ctx.delta.has_changes,
        has_pending_recovery=getattr(ctx, "has_pending_post_embed_recovery", False)
        is True,
        discard_recovery=getattr(ctx, "discard_recovery", False) is True,
        acknowledged=_context._context_acknowledges_contract_vintage(ctx),
        confirming=_context._context_confirms_contract_adoption(ctx),
    )


def _locked_vintage_recheck_needed(ctx: ApplyContext) -> bool:
    """Return whether the refreshed vintage recheck must run under the lock.

    The fresh-delta branch requires a real context, matching the
    recheck's own loose-test-double guard: production apply always
    carries an ``ApplyContext``, while loose doubles keep their prior
    path into the locked runner.
    """
    if ctx.has_pending_post_embed_recovery is True:
        return True
    return (
        isinstance(ctx, ApplyContext)
        and ctx.existing_state is not None
        and ctx.delta.has_changes
    )


def _admit_pending_recovery_namespace(
    ctx: ApplyContext,
    *,
    namespace_lock: ExitStack | None,
    admitted_namespace: str | None,
) -> str | None:
    """Admit a pending Docker recovery's namespace before any gate write.

    A pending Docker recovery may still have a live child that mounts this
    checkout, so its namespace is admitted before this gate group rewrites
    desired state, migrates a recovery snapshot, or replaces the recovery
    evidence.
    """
    if (
        admitted_namespace is None
        and namespace_lock is not None
        and getattr(ctx, "has_pending_post_embed_recovery", False) is True
    ):
        try:
            pending_ledger = _state._load_apply_recovery_ledger(ctx.output_path)
        except _apply.LedgerError as error:
            raise click.ClickException(
                "Failed to read .quickscale/apply-recovery.yml: "
                f"{error}. Fix or clear the ledger and re-run 'quickscale apply'."
            ) from error
        try:
            admitted_namespace = _steps_recovery._admit_pending_recovery_namespace(
                ctx, pending_ledger, namespace_lock
            )
        except _steps_recovery._StartupRefusal as refusal:
            _steps_recovery._abort_unsettled_recovery(str(refusal))
    return admitted_namespace


def _refresh_locked_apply_context(
    ctx: ApplyContext,
    *,
    no_modules: bool,
    no_docker: bool,
    split_ref_overrides: Mapping[str, str] | None,
    split_refs_from_branches: bool,
) -> Mapping[str, str] | None:
    """Refresh state under the lock and check the recorded intent.

    Re-reads authoritative state and recomputes the delta after acquiring
    the lock so planning uses fresh state, not a stale pre-lock snapshot.
    Captures verified first installs against the refreshed state before any
    adoption predicate judges it, re-derives the embed set's split-ref
    overrides, and checks a recorded ledger read-only before any write, so
    neither a mismatched intent nor a source refusal can leave a stray
    recovery pointer behind.
    """
    _context._refresh_context_after_lock_or_refuse(ctx, defer_legacy_publish=True)
    ctx.first_install_modules = _apply_evidence.capture_first_install_modules(ctx)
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

    # A recorded ledger is checked read-only before any write, so a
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
    return split_ref_overrides


def _enforce_refreshed_delta_gate(
    ctx: ApplyContext,
    *,
    non_interactive: bool,
    verify_lock: Callable[[], None] | None,
) -> bool:
    """Re-run the vintage and delta gates on the refreshed state.

    Returns whether the refreshed project needs contract adoption.
    Admission accepted the merged snapshot before the deferred legacy
    migration may publish it, so a refusal before that publication leaves
    state.yml byte-identical; a refusal after it leaves the published
    snapshot in place.
    """
    # A staged recovery retry resumes completed steps on evidence that
    # predates this invocation, and the refresh may have replaced the
    # snapshot the pre-lock gates judged.  Re-run the vintage gate on the
    # refreshed state before the delta gate or any write below.  A fresh
    # delta invocation on an existing project gets the same recheck from
    # its first step, so a missing pin its pending sync cannot repair in
    # proof-passing form refuses before the intent bind or any write.
    if _locked_vintage_recheck_needed(ctx):
        _reenforce_vintage_after_refresh(ctx, verify_lock)
    # Admission accepted the merged snapshot; only now may the deferred
    # legacy migration publish it, so a refusal above leaves state.yml
    # byte-identical.
    _context._publish_pending_legacy_snapshot(ctx)

    # Re-run top-level gate decisions with the refreshed state so that stale
    # pre-lock no-op / immutable-change / config-removal decisions cannot
    # continue mutating under the lock if another apply won the race between
    # the initial read and lock acquisition (CR-002).  This runs before the
    # desired-state write and intent binding: a refreshed delta that cannot be
    # applied leaves both untouched.  Provenance repair and adoption are
    # recognized so a no-delta project continues into those paths.
    needs_adoption = _context._context_needs_adoption_refresh(ctx)
    writes_without_steps = _config._normalization_pending(
        ctx
    ) or _context_provenance._provenance_repair_might_be_needed(ctx)
    if (
        (needs_adoption or writes_without_steps)
        and not ctx.delta.has_changes
        and not ctx.has_pending_post_embed_recovery
    ):
        # No-delta write paths (adoption-only, normalization-only, and
        # provenance repair) cannot reach dependency sync, so a recorded
        # lockstep failure refuses here, before normalization,
        # regeneration, hash, or provenance writes below.
        _context._enforce_recorded_adoption_content(ctx, lockstep_only=True)
    _context._handle_delta_and_existing_state(
        ctx.delta,
        ctx.existing_state,
        has_pending_post_embed_recovery=ctx.has_pending_post_embed_recovery,
        has_pending_provenance_repair=(
            _context_provenance._provenance_repair_might_be_needed(ctx)
        ),
        has_pending_adoption=needs_adoption,
        has_pending_normalization=_config._normalization_pending(ctx),
        non_interactive=non_interactive,
        config_path=getattr(ctx, "config_path", None),
    )
    return needs_adoption


def _persist_desired_and_repair_provenance(
    ctx: ApplyContext,
    *,
    needs_adoption: bool,
    verify_lock: Callable[[], None] | None,
) -> None:
    """Persist the normalized desired config and repair provenance.

    The desired YAML was read and normalized in memory before the lock, so
    it is persisted only after the source reread under the lock and the
    delta gate; a refusal here leaves no new recovery pointer behind.
    Provenance repair writes applied state, so it runs only after that
    last desired-source check: a source refusal can no longer leave a
    repaired SHA on disk.  Each write re-proves the lock immediately
    before it.
    """
    if verify_lock is not None:
        verify_lock()
    _config._persist_normalized_config_if_present(ctx)

    if verify_lock is not None:
        verify_lock()
    _context_provenance._attempt_provenance_repair_if_needed(
        ctx,
        defer_save=(
            needs_adoption
            and _context._context_confirms_contract_adoption(ctx)
            and not ctx.delta.has_changes
            and not ctx.has_pending_post_embed_recovery
        ),
    )


def _finish_locked_apply_gates(
    ctx: ApplyContext,
    *,
    no_modules: bool,
    no_docker: bool,
    non_interactive: bool,
    split_ref_overrides: Mapping[str, str] | None,
    split_refs_from_branches: bool,
    admitted_namespace: str | None,
    needs_adoption: bool,
    verify_lock: Callable[[], None] | None,
) -> tuple[bool, Mapping[str, str] | None, str | None]:
    """Persist desired state, repair provenance, and bind the intent.

    Each write stage re-proves the lock immediately before it.  A confirmed
    adoption on a project with nothing else to apply records here and ends
    the run, as does a normalization-only no-op.
    """
    _persist_desired_and_repair_provenance(
        ctx,
        needs_adoption=needs_adoption,
        verify_lock=verify_lock,
    )

    # Bind this invocation's intent, or refuse progress recorded for a
    # different/unidentified one, after all source checks and before step 1.
    # Binding last means a source refusal cannot replace the prior ledger.
    if verify_lock is not None:
        verify_lock()
    _apply_intent.enforce_apply_intent(
        ctx,
        no_modules=no_modules,
        no_docker=no_docker,
        split_ref_overrides=split_ref_overrides,
        split_refs_from_branches=split_refs_from_branches,
    )

    # A confirmed adoption on a project with nothing else to apply is recorded
    # here, under the lock, after its desired state and provenance are settled,
    # so it is not discarded as a no-op.  The same path runs when the project
    # can prove a step with no flag: a managed/region class, a pin-proven
    # package step, a verified manual or informational step, or a present
    # managed region whose body drifted.  The managed wiring is regenerated
    # first so the adoption carries the release's settings schema; a failed
    # regeneration records nothing.
    confirms_adoption = _context._context_confirms_contract_adoption(ctx)
    if (
        needs_adoption
        and not ctx.delta.has_changes
        and not ctx.has_pending_post_embed_recovery
    ):
        if verify_lock is not None:
            verify_lock()
        if not _context._regenerate_and_record_adoption(
            ctx, automatic=not confirms_adoption
        ):
            raise click.Abort()
        click.secho(
            "\n✅ Nothing else to do. Configuration matches applied state.",
            fg="green",
        )
        return False, split_ref_overrides, admitted_namespace

    if not ctx.delta.has_changes and not ctx.has_pending_post_embed_recovery:
        # A normalization-only run wrote its desired state above and has no
        # steps left; report the no-op instead of re-running the plan.
        click.secho(
            "\n✅ Nothing else to do. Configuration matches applied state.",
            fg="green",
        )
        return False, split_ref_overrides, admitted_namespace

    return True, split_ref_overrides, admitted_namespace


def _run_locked_apply_gates(
    ctx: ApplyContext,
    *,
    no_modules: bool,
    no_docker: bool,
    split_ref_overrides: Mapping[str, str] | None,
    split_refs_from_branches: bool,
    non_interactive: bool,
    verify_lock: Callable[[], None] | None = None,
    namespace_lock: ExitStack | None = None,
    admitted_namespace: str | None = None,
) -> tuple[bool, Mapping[str, str] | None, str | None]:
    """Run the under-lock admission and planning gates.

    *verify_lock* re-proves the caller still owns the admitted destination
    immediately before each gate that writes.  *namespace_lock* receives the
    pending Docker recovery's namespace admission before the first gate write.
    Returns ``(True, effective_split_refs, admitted_namespace)`` when the apply
    steps should run, or ``(False, effective_split_refs, admitted_namespace)``
    when the run ends as an adoption or a settling no-op.
    """
    if verify_lock is not None:
        verify_lock()

    # The beside-config root preparation resolved must still be the locked
    # root; a changed identity refuses before admission reads any journal.
    _apply_support._verify_resolved_root_after_lock(ctx)

    # The pre-lock preflight cannot see a journal another command created
    # while this apply waited for the lock; re-read it under the lock.
    _operation_admission.enforce_project_admission(ctx.output_path, operation="apply")

    admitted_namespace = _admit_pending_recovery_namespace(
        ctx,
        namespace_lock=namespace_lock,
        admitted_namespace=admitted_namespace,
    )

    # Reread the desired YAML before the intent gate can bind a recovery
    # ledger, so a source edit made while apply waited for the lock refuses
    # without leaving a stray ledger behind.
    _config._verify_desired_config_unchanged(ctx)

    # A legacy ledger has no intent, so the authoritative gate cannot
    # authorize the refresh's snapshot migration.  Refuse it here before any
    # state write; an explicit discard keeps the compatibility path.
    _apply_intent.enforce_legacy_recovery_before_refresh(ctx)

    split_ref_overrides = _refresh_locked_apply_context(
        ctx,
        no_modules=no_modules,
        no_docker=no_docker,
        split_ref_overrides=split_ref_overrides,
        split_refs_from_branches=split_refs_from_branches,
    )
    needs_adoption = _enforce_refreshed_delta_gate(
        ctx,
        non_interactive=non_interactive,
        verify_lock=verify_lock,
    )
    return _finish_locked_apply_gates(
        ctx,
        no_modules=no_modules,
        no_docker=no_docker,
        non_interactive=non_interactive,
        split_ref_overrides=split_ref_overrides,
        split_refs_from_branches=split_refs_from_branches,
        admitted_namespace=admitted_namespace,
        needs_adoption=needs_adoption,
        verify_lock=verify_lock,
    )


def _apply_target_has_content(output_path: Any) -> bool:
    """Return whether the destination already holds entries to preserve.

    A path that is not a directory is reported as content so publication can
    refuse it explicitly instead of generation trying to write through it.
    """
    try:
        if output_path.is_symlink():
            raise click.ClickException(
                f"The apply target is a symbolic link: {output_path}"
            )
        if not output_path.exists():
            return False
        if not output_path.is_dir():
            return True
        return any(output_path.iterdir())
    except OSError as error:
        raise click.ClickException(
            f"Failed to inspect the apply target {output_path}: {error}"
        ) from error


def _run_locked_apply_sequence(
    ctx: ApplyContext,
    force: bool,
    no_docker: bool,
    no_modules: bool,
    verbose_docker: bool,
    *,
    split_ref_overrides: Mapping[str, str] | None,
    split_refs_from_branches: bool,
    non_interactive: bool,
    locked_runner: Callable[..., None],
    verify_lock: Callable[[], None] | None = None,
    namespace_lock: ExitStack | None = None,
    admitted_namespace: str | None = None,
) -> None:
    """Run the admission gates, steps and adoption under one held lock.

    A caller that already admitted the pending recovery under the project lock
    passes its scope and project name, so regeneration and the gates share one
    acquisition.  Without one, this sequence owns the namespace scope.
    """
    owned_namespace: ExitStack | None = None
    if namespace_lock is None:
        owned_namespace = ExitStack()
        namespace_lock = owned_namespace
    try:
        proceed, split_ref_overrides, admitted_namespace = _run_locked_apply_gates(
            ctx,
            no_modules=no_modules,
            no_docker=no_docker,
            split_ref_overrides=split_ref_overrides,
            split_refs_from_branches=split_refs_from_branches,
            non_interactive=non_interactive,
            verify_lock=verify_lock,
            namespace_lock=namespace_lock,
            admitted_namespace=admitted_namespace,
        )
        if not proceed:
            return

        if verify_lock is not None:
            verify_lock()
        # Keep the flag-bearing recovery ledger until adoption recording
        # below is durable: the finalize step must not clear the only
        # durable copy of the bound invocation's flags before it.
        ctx.defer_recovery_clear = True
        locked_runner(
            ctx,
            force,
            no_docker,
            no_modules,
            verbose_docker,
            has_pending_post_embed_recovery=ctx.has_pending_post_embed_recovery,
            split_ref_overrides=split_ref_overrides,
            non_interactive=non_interactive,
            namespace_lock=namespace_lock,
            admitted_namespace=admitted_namespace,
        )
    finally:
        if owned_namespace is not None:
            owned_namespace.close()

    # Record the adoption after apply's own final state write, still under
    # the lock, so the outer command never re-acquires it.  A confirmation
    # records the verified steps and reports any failing target; without it,
    # record every step the project proves with no flag.
    if verify_lock is not None:
        verify_lock()
    if _context._context_needs_adoption_refresh(ctx):
        current_state = _project_state_manager.ProjectStateManager(
            ctx.output_path
        ).load_state()
        if _context._context_confirms_contract_adoption(ctx):
            record_contract_adoption(
                current_state,
                ctx.output_path,
                mechanical_classes=(applied_mechanical_step_classes(ctx.output_path)),
            )
        else:
            record_automatic_contract_adoption(
                current_state,
                ctx.output_path,
                acknowledged=_context._context_acknowledges_contract_vintage(ctx),
            )

    # Adoption is durable (or nothing needed recording): the recovery
    # ledger the finalize step deferred clearing can now go.  A runner or
    # recording failure propagates above with the ledger retained, so the
    # retry resumes at the finalize step with its flags intact.
    if getattr(ctx, "recovery_clear_deferred", False) is True and isinstance(
        getattr(ctx, "output_path", None), Path
    ):
        _state._clear_apply_recovery_state(ctx.output_path)
