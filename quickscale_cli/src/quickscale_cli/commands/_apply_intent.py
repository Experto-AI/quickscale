"""Pre-effect apply-intent binding and resume refusal.

The recovery ledger records *where* an interrupted apply stopped.  This module
owns the *what*: the canonical intent gate that binds a fresh invocation before
its first effect and refuses to reuse progress recorded for a different
desired configuration or execution choice.

Design invariants
-----------------
* **One gate.**  :func:`enforce_apply_intent` runs once per apply, under the
  advisory lock, after the post-lock context refresh and split-ref expansion,
  after the desired-source reread and the refreshed-delta gate, and before
  module embedding, step skipping, or finalization.  A read-only
  :func:`enforce_recorded_apply_intent` check runs before provenance repair so
  a mismatched recorded ledger refuses before that state write.  Two narrow
  preflights run earlier: one keeps regeneration from destroying a recovery
  record that has no authoritative state, and one keeps a legacy snapshot
  migration from writing before the intent decision.
* **Bind before effect.**  A fresh invocation with work to do writes its
  canonical intent to ``.quickscale/apply-recovery.yml`` before step 1, so a
  crash at any later boundary keeps the completed prefix bound to those
  inputs.  Desired-state normalization and its source reread happen before
  that bind, so a source-change refusal cannot leave a new pointer.
* **Stable execution choices.**  Bulk ``--split-refs-from-branches`` intent is
  derived from the full desired module set, not the remaining embed delta, so
  the identical command keeps its identity after embedding completes.  Explicit
  ``--split-ref`` values are the operator's stable invocation input.
* **Contract-adoption flags ride beside the intent.**  ``--confirm-contract-adoption``
  and ``--acknowledge-contract-vintage`` stay out of the intent digest, but a
  fresh bind records them on the ledger; a retry that drops a recorded flag
  refuses as stale intent before any write, while adding a flag on retry is
  allowed and becomes binding for later retries.  Ledgers written before the
  markers carry ``None`` and stay permissive.
* **Fail closed.**  A changed digest, a legacy ledger without an identity, or
  an unreadable/downgraded intent refuses the run before any step effect.
* **No automatic reset.**  The explicit ``--discard-recovery`` path replaces
  the recovery pointer with one bound to the current invocation and runs a
  fresh apply from step 1; it never rolls back local or remote effects.
* **Applied state stays owned by ``state.yml``.**  This module writes recovery
  metadata only.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import NoReturn

import click

import quickscale_cli.commands._state as _state
import quickscale_cli.utils._railway_api as _railway_api
import quickscale_cli.utils._railway_cli as _railway_cli
import quickscale_cli.utils._railway_project as _railway_project
import quickscale_cli.utils.module_checkpoints as _module_checkpoints
import quickscale_core.apply as _apply
import quickscale_core.utils.git_errors as _git_errors
import quickscale_core.utils.git_naming as _git_naming
from quickscale_cli.commands._types import ApplyContext
from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.schema.config_schema import (
    ConfigValidationError,
    QuickScaleConfig,
)


def enforce_apply_intent(
    ctx: ApplyContext,
    *,
    no_modules: bool,
    no_docker: bool,
    split_ref_overrides: Mapping[str, str] | None,
    split_refs_from_branches: bool = False,
) -> None:
    """Bind the current invocation's intent or refuse an incompatible resume.

    A ledger without an intent cannot be verified;
    a ledger with a different digest recorded a different desired
    configuration or execution choice.  Both refuse before any effect unless
    the operator explicitly discards the recovery.

    A missing ledger with pending work binds the current intent immediately;
    a missing ledger with no pending work leaves no recovery artifact behind
    for the normal no-op gate to strand.

    Args:
        ctx: The apply context carrying the desired config, rendered project
            path, loaded manifests, delta and recovery flags.
        no_modules: Whether ``--no-modules`` disables module embedding.
        no_docker: Whether ``--no-docker`` disables Docker handling.
        split_ref_overrides: The explicit per-module embed references for this
            invocation.  Bulk ``--split-refs-from-branches`` identity is
            derived from the desired module set instead.
        split_refs_from_branches: Whether the invocation used the bulk
            ``--split-refs-from-branches`` form.

    Raises:
        click.Abort: If the intent cannot be built, the recorded intent does
            not match, a legacy ledger carries no identity, or the recovery
            pointer cannot be written.
    """
    if not _carries_real_apply_inputs(ctx):
        # Loose test doubles and non-apply callers do not carry a real desired
        # config; production always supplies one before this gate runs.
        return

    ledger = _load_ledger(ctx)
    if ledger is None and not _delta_has_changes(ctx):
        # Nothing to bind and no recorded intent to compare: leave no
        # recovery artifact for the no-op gate to strand, and do not read
        # provider state for an invocation that will not run steps.
        return

    intent = _build_invocation_intent(
        ctx,
        no_modules=no_modules,
        no_docker=no_docker,
        split_refs=split_ref_overrides,
        split_refs_from_branches=split_refs_from_branches,
    )
    if intent is None:
        return

    if ledger is None:
        _bind_fresh_intent(ctx, intent)
        return

    match = _apply.classify_intent(ledger.intent, intent)
    if match is _apply.IntentMatch.SAME and not _discards_recovery(ctx):
        _refuse_dropped_adoption_flags(ctx, ledger)
        _persist_added_adoption_flags(ctx, ledger)
        ctx.apply_operation_token = ledger.operation_token
        return

    if (
        match is _apply.IntentMatch.MISMATCHED
        and not _discards_recovery(ctx)
        and _is_reconciled_legacy_resume(ledger, intent)
    ):
        # The operator reconciled the old submission on the dashboard and
        # edited this ledger to finish it (cursor past step 14, tracking
        # format 1, no timestamp): the only digest difference is the
        # deploy-target keys this release adds, so the resume finishes the
        # old operation instead of refusing — and never submits again.
        _refuse_dropped_adoption_flags(ctx, ledger)
        _persist_added_adoption_flags(ctx, ledger)
        if _cursor_at_or_before_deploy(ledger):
            _persist_bound_intent(ctx, ledger, intent)
        ctx.apply_operation_token = ledger.operation_token
        return

    if _discards_recovery(ctx):
        _refuse_changed_intent_carry(ctx, match)
        _discard_and_rebind(
            ctx,
            intent,
            previous=ledger,
            preserve_operation_token=match is _apply.IntentMatch.SAME,
        )
        return

    if (
        match is _apply.IntentMatch.LEGACY
        and _has_reconciled_legacy_shape(ledger)
        and not _delta_has_changes(ctx)
    ):
        # An unidentified ledger proves nothing about the desired
        # configuration, so it may only finish when there is no desired
        # work left to misreport: with changes pending, step skipping
        # would publish the old snapshot and claim completion over work
        # that never ran.  Changed work goes through --discard-recovery.
        if _cursor_at_or_before_deploy(ledger):
            _persist_bound_intent(ctx, ledger, intent)
        ctx.apply_operation_token = ledger.operation_token
        return

    _refuse(match)


def _refuse_changed_intent_carry(
    ctx: ApplyContext,
    match: _apply.IntentMatch,
) -> None:
    """Refuse a changed intent while completed embeds would be carried.

    The runner carries a locally verified completed prefix into state with
    the split ref its checkpoint recorded.  Neither a first-provision retry
    nor an incremental retry can prove that a changed desired configuration
    or split-ref selection names that content, and rebinding the recovery
    pointer or writing state first would make the mismatch durable.  The
    same-intent path keeps its offline reuse; every changed-intent discard
    refuses before the recovery pointer is replaced.
    """
    if match is _apply.IntentMatch.SAME:
        return
    carried = getattr(ctx, "scheduled_embed_carries", None)
    has_prefixes = getattr(ctx, "scheduled_embed_has_prefixes", False) is True
    if not has_prefixes and not _module_checkpoints.first_provision_retry_verified(ctx):
        return
    completed = (
        ", ".join(sorted(carried)) if isinstance(carried, dict) and carried else ""
    )
    evidence = (
        f"completed module embeds ({completed})"
        if completed
        else "a generated project scaffold or an unproven module prefix"
    )
    _abort(
        "Cannot change the apply intent while discarding recovery with "
        "existing project evidence",
        "The interrupted apply already left "
        + evidence
        + " that this invocation would reuse or must reconcile. "
        "--discard-recovery with a changed desired configuration or split-ref "
        "selection cannot prove the current selection matches it before "
        "applied state is written. Re-run with the original desired "
        "configuration and refs, or reconcile and remove the scaffold or "
        "module prefix before changing its selection.",
    )


def enforce_recorded_apply_intent(
    ctx: ApplyContext,
    *,
    no_modules: bool,
    no_docker: bool,
    split_ref_overrides: Mapping[str, str] | None,
    split_refs_from_branches: bool = False,
) -> None:
    """Refuse a mismatched recorded intent without binding a new ledger.

    Callers run this before they rewrite desired state or bind a fresh
    ledger: the adoption-only apply path, and the main apply path after its
    first source reread and before the refreshed-delta gate and the YAML
    write.  A pending operation recorded for a different configuration or
    invocation must still refuse those writes.

    With no recorded ledger there is nothing to compare, so this check
    returns before building an intent (or reading provider state): the
    adoption-only path, which never reaches step 14, stays a purely local
    operation.  A legacy ledger without an identity refuses on the same
    terms the main gate applies, without building either.
    """
    if not _carries_real_apply_inputs(ctx):
        return
    ledger = _load_ledger(ctx)
    if ledger is None:
        return
    if ledger.intent is None:
        if _discards_recovery(ctx):
            # A pre-tracking legacy ledger is unresolved ambiguity under an
            # unidentified intent: refuse a changed-intent discard here,
            # while this gate is still read-only and before the locked
            # sequence can publish the legacy snapshot into state.yml.
            legacy_intent = _build_invocation_intent(
                ctx,
                no_modules=no_modules,
                no_docker=no_docker,
                split_refs=split_ref_overrides,
                split_refs_from_branches=split_refs_from_branches,
            )
            if legacy_intent is not None:
                _refuse_changed_intent_ambiguous_carry(ledger, legacy_intent)
            _refuse_changed_intent_carry(ctx, _apply.IntentMatch.LEGACY)
            return
        if _has_reconciled_legacy_shape(ledger) and not _delta_has_changes(ctx):
            return
        _refuse(_apply.IntentMatch.LEGACY)
    intent = _build_invocation_intent(
        ctx,
        no_modules=no_modules,
        no_docker=no_docker,
        split_refs=split_ref_overrides,
        split_refs_from_branches=split_refs_from_branches,
    )
    if intent is None:
        return
    match = _apply.classify_intent(ledger.intent, intent)
    if match is _apply.IntentMatch.SAME:
        if not _discards_recovery(ctx):
            _refuse_dropped_adoption_flags(ctx, ledger)
        ctx.apply_operation_token = ledger.operation_token
        return
    if _discards_recovery(ctx):
        # Refuse before the delta gate or provenance repair can write state.
        # The ambiguity refusal runs here too, while this gate is still
        # read-only: the locked sequence publishes a deferred legacy
        # snapshot only after this check, so a refused discard leaves
        # state.yml byte-identical instead of publishing first.
        _refuse_changed_intent_ambiguous_carry(ledger, intent)
        _refuse_changed_intent_carry(ctx, match)
        return
    if _is_reconciled_legacy_resume(ledger, intent):
        _refuse_dropped_adoption_flags(ctx, ledger)
        ctx.apply_operation_token = ledger.operation_token
        return
    _refuse(match)


def enforce_pending_recovery_before_regeneration(ctx: ApplyContext) -> None:
    """Refuse regeneration while a recovery record has no authoritative state.

    A first apply can stop after binding its intent (or after step 1) but
    before the post-embed snapshot writes ``state.yml``.  ``--force``
    regeneration moves the existing project aside and deletes it, which would
    destroy the recovery record and any local edits before the intent gate can
    decide.  A target whose pending ledger carries an intent and whose module
    prefixes are all verified completed embeds is admitted instead: it was
    already generated and partly embedded, so generation is skipped rather
    than repeated.  The operator must restore any other interrupted state or
    explicitly discard the recovery.
    """
    if ctx.existing_state is not None:
        return
    if _module_checkpoints.first_provision_retry_verified(ctx):
        return
    if getattr(ctx, "has_pending_post_embed_recovery", False) is not True:
        return
    if _discards_recovery(ctx):
        return

    _abort(
        "A pending apply recovery exists, but .quickscale/state.yml is missing.",
        "QuickScale cannot resume this apply without authoritative state, and "
        "regenerating the project would delete the recovery record and any "
        "local edits. Review the project. Then restore the interrupted run's "
        ".quickscale/state.yml and re-run 'quickscale apply', or re-run with "
        "'quickscale apply --discard-recovery --force' to discard the recovery "
        "and regenerate.",
    )


def enforce_legacy_recovery_before_refresh(ctx: ApplyContext) -> None:
    """Refuse an unidentified legacy ledger before its snapshot migration.

    The post-lock refresh materializes a legacy ledger snapshot into
    ``state.yml``.  A legacy ledger has no intent to check, so the authoritative
    gate cannot authorize that write; this read-only preflight refuses it
    before the refresh and leaves applied state byte-identical.  With an
    explicit ``--discard-recovery`` the refresh retains its compatibility
    migration and the main gate replaces the pointer afterwards.
    """
    if _discards_recovery(ctx):
        return

    ledger = _load_ledger(ctx)
    if ledger is not None and ledger.intent is None:
        if _has_reconciled_legacy_shape(ledger) and not _delta_has_changes(ctx):
            # The operator reconciled this unidentified ledger on the
            # dashboard and edited it to finish: the snapshot migration
            # and finish are the old operation's own effects, not reused
            # configuration progress, and step 14 is never re-submitted
            # for a proved deployment (its cursor is past the deploy).
            return
        _refuse(_apply.IntentMatch.LEGACY)


def _build_invocation_intent(
    ctx: ApplyContext,
    *,
    no_modules: bool,
    no_docker: bool,
    split_refs: Mapping[str, str] | None,
    split_refs_from_branches: bool,
) -> _apply.ApplyIntent | None:
    """Return the current invocation's canonical intent, or ``None``.

    ``None`` means the context does not carry the real desired-state and
    rendered-path objects a production apply supplies (loose test doubles).
    """
    if not _carries_real_apply_inputs(ctx):
        return None

    config = ctx.qs_config
    output_path = ctx.output_path
    manifests = ctx.manifests if isinstance(ctx.manifests, Mapping) else None

    try:
        deploy_requested = _railway_deploy_requested(ctx, output_path)
        proved_target = getattr(ctx, "railway_deploy_target", None)
        deploy_target = (
            (
                proved_target.project_id,
                proved_target.environment_id,
                proved_target.service_id,
            )
            if isinstance(proved_target, _railway_api.RailwayLink)
            else None
        )
        return _apply.build_apply_intent(
            config,
            manifests=manifests,
            modules_enabled=not no_modules,
            docker_enabled=not no_docker,
            split_refs=_intent_split_refs(
                ctx,
                split_refs=split_refs,
                split_refs_from_branches=split_refs_from_branches,
            ),
            deploy_requested=deploy_requested,
            deploy_target=deploy_target,
        )
    except (
        _apply.ApplyIntentError,
        ConfigValidationError,
        ManifestError,
        _git_errors.GitError,
    ) as error:
        _abort(
            "Cannot prepare the apply intent",
            f"{error}. No apply step ran; fix the configuration or module "
            "manifest and re-run 'quickscale apply'.",
        )


def _railway_deploy_requested(ctx: ApplyContext, output_path: Path) -> bool:
    """Decide and record whether this invocation requests a Railway deploy.

    The decision is the live provider link state at *output_path* — the same
    read execution and recovery share — never a local ``.railway`` marker:
    Railway CLI 5.x stores the link in user configuration, so a linked
    project may carry no marker, and a stale marker proves no live link.  An
    IaC-carrying project deploys only through the guarded deploy sequence,
    so apply never requests an unverified upload for it and does not even
    read the provider state.  A confirmed-unlinked project requests no
    deploy.  An unknown state (the read timed out, failed without an
    unlinked report, or returned unreadable output, the CLI is
    unauthenticated, or the CLI is missing beside a legacy marker) refuses
    before any effect: binding an intent
    that guesses would either skip a requested deploy silently or authorize
    one the provider never confirmed.  The decided value is recorded on the
    context so step 14 revalidates against the approved request instead of
    re-deriving it from the marker.
    """
    if _railway_project.has_railway_iac_file(output_path):
        ctx.railway_deploy_requested = False
        ctx.railway_deploy_target = None
        return False
    cached = getattr(ctx, "railway_link_state", None)
    if isinstance(cached, _railway_cli.RailwayLinkState):
        state = cached
    else:
        state = _railway_cli.get_railway_link_state(output_path)
        ctx.railway_link_state = state
    if state is _railway_cli.RailwayLinkState.UNKNOWN:
        _abort(
            "Cannot determine the Railway link state for this project",
            f"QuickScale could not confirm whether {output_path} is linked "
            "to a Railway project, so it cannot tell whether this apply "
            "should submit a Railway deploy; a local .railway marker alone "
            "never authorizes one. No apply step ran. Check the Railway CLI "
            "is installed and logged in and the connection to Railway, then "
            "re-run 'quickscale apply'.",
        )
    requested = state is _railway_cli.RailwayLinkState.LINKED
    if requested and not isinstance(
        getattr(ctx, "railway_deploy_target", None), _railway_api.RailwayLink
    ):
        # A boolean cannot distinguish staging from production: bind the
        # proved project/environment/service into this invocation's intent
        # identity so a relink is a changed intent on resume, and so step
        # 14 can dispatch with the verified selectors.
        ctx.railway_deploy_target = _prove_deploy_target_or_abort(ctx, output_path)
    ctx.railway_deploy_requested = requested
    return requested


def _prove_deploy_target_or_abort(
    ctx: ApplyContext, output_path: Path
) -> _railway_api.RailwayLink:
    """Prove the linked Railway target or refuse before any apply effect."""
    try:
        return _railway_api.prove_railway_deploy_target(
            _railway_project.get_app_service_name(ctx.qs_config.project.slug),
            output_path,
        )
    except _railway_api.RailwayApiError as error:
        _abort(
            "Cannot prove the linked Railway target",
            f"QuickScale confirmed a Railway link at {output_path} but "
            f"could not prove its project, environment and service "
            f"({error}), so it cannot bind this apply's deploy to the "
            "approved target. No apply step ran. Check the Railway CLI is "
            "installed and logged in and the connection to Railway, then "
            "re-run 'quickscale apply'.",
        )


def _intent_split_refs(
    ctx: ApplyContext,
    *,
    split_refs: Mapping[str, str] | None,
    split_refs_from_branches: bool,
) -> dict[str, str]:
    """Return the stable split-ref map covered by the intent.

    Bulk ``--split-refs-from-branches`` references every desired module, even
    after some modules have already been embedded and disappeared from the
    current delta.  Explicit references are the operator's own map.
    """
    if not split_refs_from_branches:
        return dict(split_refs or {})
    return {
        module_name: _git_naming.resolve_split_branch(module_name)
        for module_name in sorted(ctx.qs_config.modules)
    }


def _carries_real_apply_inputs(ctx: ApplyContext) -> bool:
    """Return whether the context carries the production desired inputs.

    Loose test doubles pass arbitrary objects through the apply entry point;
    the gate must not try to canonicalize them.  A production context always
    carries the validated config and a ``Path``.
    """
    return isinstance(ctx.qs_config, QuickScaleConfig) and isinstance(
        ctx.output_path, Path
    )


def _load_ledger(ctx: ApplyContext) -> _apply.RecoveryLedger | None:
    """Load the recovery ledger, aborting cleanly when it cannot be read."""
    try:
        return _state._load_apply_recovery_ledger(ctx.output_path)
    except _apply.LedgerError as error:
        _abort(
            "Failed to load .quickscale/apply-recovery.yml",
            f"{error}. Fix or clear the recovery ledger before applying.",
        )


def _delta_has_changes(ctx: ApplyContext) -> bool:
    """Return whether the refreshed delta has work to apply."""
    return ctx.delta.has_changes is True


def _discards_recovery(ctx: ApplyContext) -> bool:
    """Return whether the operator passed ``--discard-recovery``.

    Loose test doubles expose arbitrary attributes; only a real boolean true
    from the production context authorizes the fresh-plan path.
    """
    return getattr(ctx, "discard_recovery", False) is True


def _confirms_contract_adoption(ctx: ApplyContext) -> bool:
    """Return whether this invocation confirms contract adoption."""
    return getattr(ctx, "confirm_contract_adoption", False) is True


def _acknowledges_contract_vintage(ctx: ApplyContext) -> bool:
    """Return whether this invocation acknowledges the contract vintage."""
    return getattr(ctx, "acknowledge_contract_vintage", False) is True


def _refuse_dropped_adoption_flags(
    ctx: ApplyContext, ledger: _apply.RecoveryLedger
) -> None:
    """Refuse a same-intent retry that drops a recorded adoption flag.

    The flags change how adoption is recorded and whether the post-write
    gate stops a plain run, so losing one mid-recovery would silently
    resume as a different kind of run.  Adding a flag the bound run did
    not pass stays allowed, and a ledger without the markers (``None``)
    predates them and grants no refusal.
    """
    dropped: list[str] = []
    if ledger.confirm_contract_adoption is True and not _confirms_contract_adoption(
        ctx
    ):
        dropped.append("--confirm-contract-adoption")
    if (
        ledger.acknowledge_contract_vintage is True
        and not _acknowledges_contract_vintage(ctx)
    ):
        dropped.append("--acknowledge-contract-vintage")
    if not dropped:
        return
    flags = " and ".join(dropped)
    _abort(
        "Cannot resume this apply: the interrupted run passed "
        f"{flags}, which this invocation drops.",
        "The recovery ledger records the contract-adoption flag(s) the "
        "interrupted run relied on; resuming without them would lose the "
        "confirmation and could stop or record adoption differently. "
        f"Re-run 'quickscale apply' with {flags} (and the original "
        "configuration and options), or reconcile prior effects before "
        "running 'quickscale apply --discard-recovery' to start a fresh "
        "plan. No project state was changed.",
    )


def _persist_added_adoption_flags(
    ctx: ApplyContext, ledger: _apply.RecoveryLedger
) -> None:
    """Persist flags this admitted retry adds beyond the bound invocation.

    A flag first supplied on retry becomes binding once this invocation
    advances recovery: the ledger rewrite preserves the checkpoint,
    progress, digest and operation token, and only raises a recorded
    ``False``/absent marker to ``True``.  Dropping a recorded flag is
    refused by the caller before this runs.
    """
    confirm = ledger.confirm_contract_adoption
    acknowledge = ledger.acknowledge_contract_vintage
    new_confirm = True if _confirms_contract_adoption(ctx) else confirm
    new_acknowledge = True if _acknowledges_contract_vintage(ctx) else acknowledge
    if new_confirm == confirm and new_acknowledge == acknowledge:
        return
    updated = replace(
        ledger,
        confirm_contract_adoption=new_confirm,
        acknowledge_contract_vintage=new_acknowledge,
    )
    try:
        _state._get_apply_recovery_manager(ctx.output_path).save(updated)
    except _apply.LedgerError, OSError:
        _abort(
            "Failed to record the apply intent",
            "QuickScale could not write .quickscale/apply-recovery.yml. "
            "No apply step ran; fix the project path or permissions and re-run "
            "'quickscale apply'.",
        )


def _bind_fresh_intent(
    ctx: ApplyContext,
    intent: _apply.ApplyIntent,
    *,
    first_provision: bool | None = None,
    railway_deploy_submitted_at: str | None = None,
    railway_deploy_tracking_format: int | None = None,
    operation_token: str | None = None,
) -> None:
    """Write a fresh recovery ledger bound to *intent* before step 1.

    The write is atomic and replaces any prior pointer.  It carries no resume
    checkpoint or progress: if the process stops immediately afterwards, the
    next run starts from step 1 under the same intent.  When the invocation
    started without authoritative state, the ledger records first-provision
    intent so a later resume keeps the first-start Docker volume guard.  An
    explicit ``--discard-recovery`` carries the previous ledger's marker
    forward: discarding the pointer does not complete the first provisioning.
    An unresolved Railway deploy submission marker likewise survives a
    discard rebind, so the fresh run reconciles it before step 14 can
    submit again.
    """
    if first_provision is None:
        first_provision = getattr(ctx, "had_existing_state", False) is not True
    # A same-intent discard preserves the previous operation token until
    # the verified first-install stamp it proves is durable; a fresh
    # operation mints its own.
    operation_token = operation_token or uuid.uuid4().hex
    ctx.apply_operation_token = operation_token
    if not _state._bind_apply_intent(
        ctx.output_path,
        intent.to_record(),
        first_provision=first_provision,
        railway_deploy_submitted_at=railway_deploy_submitted_at,
        railway_deploy_tracking_format=(
            1
            if railway_deploy_tracking_format is None
            else railway_deploy_tracking_format
        ),
        operation_token=operation_token,
        confirm_contract_adoption=_confirms_contract_adoption(ctx),
        acknowledge_contract_vintage=_acknowledges_contract_vintage(ctx),
    ):
        _abort(
            "Failed to record the apply intent",
            "QuickScale could not write .quickscale/apply-recovery.yml. "
            "No apply step ran; fix the project path or permissions and re-run "
            "'quickscale apply'.",
        )


def _has_reconciled_legacy_shape(ledger: _apply.RecoveryLedger) -> bool:
    """Return whether *ledger* carries the operator's dashboard reconciliation.

    The prescribed edit stamps the tracking format and removes any
    submission timestamp, leaving the cursor wherever the interrupted run
    stopped (at or before the deploy step for a proved-negative retry that
    may still submit, past it for a proved deployment that only finishes).
    That shape — and only that shape — is distinguishable from an untouched
    pre-tracking ledger, whose ambiguity must still refuse.
    """
    if ledger.railway_deploy_submitted_at is not None:
        return False
    if ledger.railway_deploy_tracking_format < 1:
        return False
    checkpoint = ledger.resume_checkpoint
    if checkpoint is None:
        return False
    try:
        return checkpoint.resume_step_id in _RECONCILED_CURSOR_STEP_IDS
    except KeyError:
        return False


# Cursor positions an operator reconciliation edit can legitimately leave:
# every step up to and including authoritative state persistence.  A cursor
# past that point names no resumable work, and an unknown step id proves
# nothing about where the interrupted run stopped.
_RECONCILED_CURSOR_STEP_IDS = frozenset(
    step.step_id
    for step in _apply.APPLY_STEPS
    if step.order <= _apply.step_by_id("authoritative state persistence").order
)


def _persist_bound_intent(
    ctx: ApplyContext,
    ledger: _apply.RecoveryLedger,
    intent: _apply.ApplyIntent,
) -> None:
    """Record *intent* on the reconciled ledger before any new submission.

    A reconciled retry that still owes step 14 must durably bind the exact
    target it is about to submit to: the submission marker written at
    dispatch then belongs to this intent, so dashboard proof recorded
    against it can never finish a later, differently-targeted retry.
    """
    try:
        _state._get_apply_recovery_manager(ctx.output_path).save(
            replace(ledger, intent=intent.to_record())
        )
    except _apply.LedgerError, OSError:
        _abort(
            "Failed to record the apply intent",
            "QuickScale could not write .quickscale/apply-recovery.yml. "
            "No apply step ran; fix the project path or permissions and "
            "re-run 'quickscale apply'.",
        )


def _cursor_at_or_before_deploy(ledger: _apply.RecoveryLedger) -> bool:
    """Return whether the ledger cursor still owes the Railway deploy step."""
    checkpoint = ledger.resume_checkpoint
    if checkpoint is None:
        return True
    try:
        return (
            _apply.step_by_id(checkpoint.resume_step_id).order
            <= _apply.step_by_id("railway deploy").order
        )
    except KeyError:
        return True


def _is_reconciled_legacy_resume(
    ledger: _apply.RecoveryLedger,
    intent: _apply.ApplyIntent,
) -> bool:
    """Return whether *ledger* is an operator-reconciled pre-target-binding resume.

    The operator followed the step-14 guidance after dashboard proof: the
    tracking format is stamped and no submission timestamp remains, with
    the cursor at the deploy step (proved no deployment — the retry may
    submit) or past it (proved deployment — the retry only finishes).  The
    recorded digest predates the
    deploy-target keys, so it matches the current intent with those keys
    removed and nothing else changed.  Only that shape may finish: a
    reconciled cursor under any other mismatch still refuses, so proof
    about one operation never advances a different configuration.
    """
    if not _has_reconciled_legacy_shape(ledger):
        return False
    payload = intent.to_payload()
    execution = dict(payload["execution"])
    for key in ("deploy_project_id", "deploy_environment_id", "deploy_service_id"):
        execution.pop(key, None)
    without_target = _apply.ApplyIntent(
        desired_inputs=payload["desired"],
        execution_choices=execution,
    )
    return (
        _apply.classify_intent(ledger.intent, without_target) is _apply.IntentMatch.SAME
    )


def _refuse_changed_intent_ambiguous_carry(
    previous: _apply.RecoveryLedger | None,
    intent: _apply.ApplyIntent,
) -> None:
    """Refuse rebinding an unresolved submission onto a different intent.

    A recorded submission marker — and, for a pre-tracking ledger, the
    ambiguity its missing marker leaves — belongs to the *previous*
    intent, including its proved Railway target.  Carrying either onto a
    changed intent would let dashboard proof about the old target advance
    the new intent's recovery cursor past step 14 without ever submitting
    to the new target.  The operator reconciles the old submission in the
    Railway dashboard first and edits the marker fields on the current
    ledger; only then may a changed intent discard and rebind.  A
    same-intent discard keeps carrying the ambiguity under the intent it
    belongs to.
    """
    if previous is None:
        return
    unresolved = (
        previous.railway_deploy_submitted_at is not None
        or previous.railway_deploy_tracking_format < 1
    )
    if not unresolved:
        return
    if previous.intent is not None and previous.intent.digest == intent.digest:
        return
    _abort(
        "Cannot discard recovery while an earlier Railway submission "
        "is unresolved under a different intent",
        "The recovery ledger records a Railway deploy submission (or a "
        "pre-tracking ledger that cannot prove none happened) made "
        "under the interrupted run's intent, and this invocation's "
        "intent differs — including a relinked project, environment "
        "or service. Reconciling that submission's outcome must not "
        "advance this new intent past its deploy step. Check the "
        "service's deployments in the Railway dashboard for a "
        "deployment created by the interrupted apply, then edit "
        ".quickscale/apply-recovery.yml on the current ledger: on "
        "dashboard proof a deployment exists, advance "
        "resume_checkpoint.resume_step_id to 'authoritative state "
        "persistence', remove only railway_deploy_submitted_at if "
        "present, and set railway_deploy_tracking_format to 1; on "
        "proof none exists, remove only the timestamp if present and "
        "set the format to 1. Then re-run 'quickscale apply' without "
        "--discard-recovery to finish the reconciled operation without "
        "submitting again; do not relink to a different project or "
        "environment before that retry. No project state was changed.",
    )


def _discard_and_rebind(
    ctx: ApplyContext,
    intent: _apply.ApplyIntent,
    *,
    previous: _apply.RecoveryLedger | None = None,
    preserve_operation_token: bool = False,
) -> None:
    """Replace the recovery pointer and force a fresh apply from step 1.

    Replacing the file drops any resume checkpoint and progress.  Nothing in
    the project is rolled back: the operator explicitly chose a full
    re-verification over reusing uncertain completed work.  A first-provision
    marker survives the discard, and a legacy record without one takes the
    guarded first-provision path: an applied snapshot alone does not prove
    Docker provisioning completed.  An unresolved Railway deploy submission
    marker also survives, so the fresh run proves or refuses that submission
    before step 14 submits anything.
    """
    _refuse_changed_intent_ambiguous_carry(previous, intent)
    _bind_fresh_intent(
        ctx,
        intent,
        operation_token=(
            previous.operation_token
            if preserve_operation_token and previous is not None
            else None
        ),
        first_provision=(previous.first_provision is not False)
        if previous is not None
        else None,
        railway_deploy_submitted_at=(
            previous.railway_deploy_submitted_at if previous is not None else None
        ),
        railway_deploy_tracking_format=(
            previous.railway_deploy_tracking_format if previous is not None else None
        ),
    )
    click.secho(
        "\n⚠️  Discarding the recorded apply recovery; running a fresh apply "
        "from the first step. No local or remote effect is rolled back.",
        fg="yellow",
    )
    # A fresh ledger has no checkpoint, so this flag makes the resumed path
    # start at step 1 and keeps the no-op gate from skipping the re-verification.
    ctx.has_pending_post_embed_recovery = True


def _refuse(match: _apply.IntentMatch) -> None:
    """Print the recovery guidance for a changed or unidentified intent."""
    if match is _apply.IntentMatch.LEGACY:
        _abort(
            "Cannot resume this apply: the recovery record does not identify "
            "the configuration it was applying.",
            "QuickScale cannot verify that the completed steps belong to the "
            "current desired configuration or invocation options. If this is "
            "the configuration the interrupted run used, start a checked fresh "
            "plan: review the project, then run 'quickscale apply "
            "--discard-recovery'. That removes only the recovery pointer and "
            "rolls back no local or remote effect. Otherwise restore the "
            "original quickscale.yml content and invocation options first.",
        )

    _abort(
        "Cannot resume this apply: the current configuration or invocation "
        "options differ from the interrupted run.",
        "The recovery ledger records completed steps for a different desired "
        "configuration or execution choice; reusing that progress would skip "
        "work the current configuration needs. If the interrupted run did not "
        "use Docker auto-start, restore its original configuration and options "
        "to resume. A Docker-enabled run can resume only while its recorded "
        "Compose, daemon, volume and database evidence still matches the live "
        "target. Reconcile prior effects before running 'quickscale apply "
        "--discard-recovery' to start a fresh plan. No local or remote effect "
        "is rolled back.",
    )


def _abort(title: str, detail: str) -> NoReturn:
    """Print a fail-closed recovery refusal and abort the command."""
    click.secho(f"\n❌ {title}", fg="red", bold=True, err=True)
    click.echo(f"{detail}", err=True)
    raise click.Abort()


__all__ = [
    "enforce_apply_intent",
    "enforce_recorded_apply_intent",
    "enforce_legacy_recovery_before_refresh",
    "enforce_pending_recovery_before_regeneration",
]
