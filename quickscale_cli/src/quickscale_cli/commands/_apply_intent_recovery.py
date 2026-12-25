"""Reconciled-ledger recovery guidance for apply-intent refusal paths.

Extracted from ``_apply_intent`` so each file stays within the size
gate; ``_apply_intent`` imports these helpers back, so its gate order
and refusal surfaces are unchanged.
"""

from __future__ import annotations

from dataclasses import replace
from typing import NoReturn

import click

import quickscale_cli.commands._state as _state
import quickscale_core.apply as _apply
import quickscale_cli.utils._railway_project as _railway_project
from quickscale_cli.commands._types import ApplyContext


def _has_reconciled_legacy_shape(ledger: _apply.RecoveryLedger) -> bool:
    """Return whether *ledger* carries the operator's dashboard reconciliation.

    The prescribed edit stamps the tracking format and removes any
    submission timestamp, leaving the cursor wherever the interrupted run
    stopped (at or before the deploy step for a proved-negative retry that
    may still submit, past it for a proved deployment that only finishes).
    A cursorless ledger carries the shape only under the format-2
    reconciliation stamp: a fresh bind stamps format 1, so an unstamped
    cursorless ledger proves nothing.  Admission that may submit also
    requires that stamp; see :func:`_reconciled_shape_admits`.
    """
    if ledger.railway_deploy_submitted_at is not None:
        return False
    if ledger.railway_deploy_tracking_format < 1:
        return False
    checkpoint = ledger.resume_checkpoint
    if checkpoint is None:
        return ledger.railway_deploy_tracking_format >= 2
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


def _reconciled_shape_admits(ledger: _apply.RecoveryLedger) -> bool:
    """Return whether the reconciled shape may admit this retry.

    Finishing past deploy submits nothing, so the shape alone admits.
    A shape that still owes deploy may submit only under the format-2
    reconciliation stamp the operator sets after dashboard proof: an
    untouched format-1 ledger (the stamp every fresh bind writes) must
    never silently rebind a legacy intent to a changed target.
    """
    if not _has_reconciled_legacy_shape(ledger):
        return False
    if (
        _cursor_at_or_before_deploy(ledger)
        and ledger.railway_deploy_tracking_format < 2
    ):
        return False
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
    if not _reconciled_shape_admits(ledger):
        return False
    return _matches_without_deploy_targets(ledger.intent, intent)


def _matches_without_deploy_targets(
    recorded: _apply.ApplyIntentRecord | None,
    intent: _apply.ApplyIntent,
) -> bool:
    """Return whether *recorded* matches *intent* ignoring deploy-target keys."""
    if recorded is None or not isinstance(intent, _apply.ApplyIntent):
        return False
    payload = intent.to_payload()
    execution = dict(payload["execution"])
    for key in ("deploy_project_id", "deploy_environment_id", "deploy_service_id"):
        execution.pop(key, None)
    without_target = _apply.ApplyIntent(
        desired_inputs=payload["desired"],
        execution_choices=execution,
    )
    return _apply.classify_intent(recorded, without_target) is _apply.IntentMatch.SAME


def _abort_unresolved_railway_submission(
    ledger: _apply.RecoveryLedger,
) -> None:
    """Refuse a plain retry while its recorded submission is unresolved.

    A recorded marker can only be settled by the operator's dashboard
    proof and ledger edit; naming that procedure here keeps generic
    intent or connectivity diagnostics from masking it, and submits
    nothing either way.
    """
    submitted_at = ledger.railway_deploy_submitted_at
    if submitted_at is None:
        return
    edit_clause = (
        "remove only railway_deploy_submitted_at if present and set "
        "railway_deploy_tracking_format to 3, leaving "
        "resume_checkpoint unchanged"
    )
    _abort(
        "Cannot resume this apply: an earlier Railway submission is unresolved",
        f"The recovery ledger records a Railway deploy submission at "
        f"{submitted_at} that the interrupted apply never checkpointed, "
        "so its outcome cannot be proved here and no second deploy will "
        "be submitted. Check the service's deployments in the Railway "
        "dashboard for a deployment created by the interrupted apply, "
        "then edit .quickscale/apply-recovery.yml on the current "
        f"ledger: on dashboard proof a deployment exists, {edit_clause}; "
        "on proof none exists, remove only the timestamp if present "
        "and set the format to 2. Then re-run 'quickscale apply': when "
        "the recorded intent already binds the current target "
        "unchanged, on positive proof it finishes without submitting "
        "again, and on negative proof it submits once to that target. "
        "When it predates deploy-target binding and otherwise matches "
        "this configuration, first verify the current link is still "
        "the project and environment the interrupted submission "
        "targeted: on positive proof the retry finishes that old "
        "operation past deploy without submitting to whatever is "
        "linked now, and on negative proof it re-binds the proved "
        "current target and submits once to it; an intentional relink "
        "instead discards after the edit. In every other case — the "
        "recorded intent already binds a target that has changed, or "
        "the configuration itself changed — re-run with "
        "--discard-recovery after the edit instead, so the fresh plan "
        "runs from current provider state, submitting only to a "
        "proved, currently linked target, without advancing past "
        "deploy on the old checkpoint. An empty or unchanged "
        "deployment listing is not proof either way. Do not relink to "
        "a different project or environment before that retry. No "
        "project state was changed.",
    )


def _plain_retry_after_reconciliation(
    ctx: ApplyContext,
    previous: _apply.RecoveryLedger,
    intent: _apply.ApplyIntent,
) -> bool:
    """Return whether a plain retry can finish once the operator edits.

    After the prescribed dashboard edit, the reconciled shape resumes
    only when the ledger identifies the interrupted intent and it
    matches this invocation exactly or apart from the deploy-target
    keys, or when the ledger is unidentified and no desired work
    remains.  Every other shape must discard after reconciliation
    instead.
    """
    if previous.intent is None:
        delta = getattr(ctx, "delta", None)
        return delta is not None and getattr(delta, "has_changes", None) is False
    if previous.intent.digest == getattr(intent, "digest", None):
        return True
    return _matches_without_deploy_targets(previous.intent, intent)


def _refuse_changed_intent_ambiguous_carry(
    ctx: ApplyContext,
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
    # An IaC checkout never submits through apply, so a pre-tracking
    # ledger with no recorded marker carries no submission to
    # reconcile there; a recorded marker still refuses below.
    is_iac_project = _railway_project.has_railway_iac_file(ctx.output_path)
    unresolved = previous.railway_deploy_submitted_at is not None or (
        previous.railway_deploy_tracking_format < 1 and not is_iac_project
    )
    if not unresolved:
        return
    if previous.intent is not None and previous.intent.digest == intent.digest:
        return
    if _plain_retry_after_reconciliation(ctx, previous, intent):
        rerun = (
            "Then re-run 'quickscale apply' without --discard-recovery: "
            "first verify the current link is still the project and "
            "environment the interrupted submission targeted; on proof "
            "a deployment exists it finishes the reconciled operation "
            "past deploy without submitting again, and on proof none "
            "exists it re-binds the proved current target and submits "
            "once to it; do not relink to a different project or "
            "environment before that retry."
        )
    else:
        why = (
            "the ledger does not identify the interrupted configuration "
            "and desired work remains"
            if previous.intent is None
            else "its intent differs from this invocation beyond the deploy target"
        )
        rerun = (
            f"Then re-run 'quickscale apply --discard-recovery' after "
            f"that edit, so the reconciled outcome is carried into a "
            f"fresh plan from current provider state, submitting only "
            f"to a proved, currently linked target: a plain retry "
            f"would still refuse because {why}. Do not relink to "
            f"a different project or environment before that retry."
        )
    edit_clause = (
        "remove only railway_deploy_submitted_at if present and set "
        "railway_deploy_tracking_format to 3, leaving "
        "resume_checkpoint unchanged"
    )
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
        f"dashboard proof a deployment exists, {edit_clause}; on proof "
        "none exists, remove only the timestamp if present and set the "
        "format to 2. "
        f"{rerun} No project state was changed.",
    )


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


def _abort(title: str, detail: str) -> NoReturn:
    """Print a fail-closed recovery refusal and abort the command."""
    click.secho(f"\n❌ {title}", fg="red", bold=True, err=True)
    click.echo(f"{detail}", err=True)
    raise click.Abort()
