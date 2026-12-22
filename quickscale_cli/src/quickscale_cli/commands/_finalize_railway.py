"""Step 14 (Railway deploy) adapter and ambiguous-submission recovery.

Extracted from ``_finalize`` so each file stays within the size gate;
``_finalize`` re-exports these names, so existing patch surfaces on
that module keep resolving.  The post-embed abort helper stays defined
in ``_finalize`` (its other callers live there) and is resolved through
that sibling here, which also keeps test patches on it effective.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn

import click

import quickscale_cli.commands._context as _context
import quickscale_core.apply as _apply
import quickscale_core.apply.steps as _steps
import quickscale_cli.utils._railway_api as _railway_api
import quickscale_cli.utils._railway_cli as _railway_cli
import quickscale_cli.utils._railway_project as _railway_project
from quickscale_cli.commands._types import ApplyContext
from quickscale_core.schema.state_schema import QuickScaleState


def _abort_after_post_embed_failure(
    ctx: ApplyContext,
    *,
    checkpoint_tree_id: str,
    failed_step: str,
    reason: str,
) -> NoReturn:
    """Delegate to the defining sibling module's abort helper."""
    from quickscale_cli.commands._finalize import (
        _abort_after_post_embed_failure as _abort,
    )

    _abort(
        ctx,
        checkpoint_tree_id=checkpoint_tree_id,
        failed_step=failed_step,
        reason=reason,
    )


def _clear_railway_deploy_marker(executor: _apply.ApplyExecutor) -> None:
    """Best-effort marker clear after a proved-negative submission outcome.

    A failed clear leaves the marker in place, so the next retry refuses
    instead of submitting blindly.
    """
    try:
        executor.clear_railway_deploy_submitted()
    except _apply.LedgerError as error:
        click.secho(
            f"⚠️  Could not clear the Railway deploy submission marker: {error}",
            fg="yellow",
        )


def _legacy_railway_guidance() -> str:
    """Return the manual-reconciliation guidance for a pre-tracking ledger."""
    return (
        "Check the service's deployments in the Railway "
        "dashboard for a deployment created by the interrupted "
        "apply — an empty or unchanged listing alone is not "
        "proof it never submitted. If the dashboard shows such "
        "a deployment, set railway_deploy_tracking_format to 3 "
        "in .quickscale/apply-recovery.yml (leave "
        "resume_checkpoint unchanged), then re-run "
        "'quickscale apply'. Only if the dashboard proves no "
        "such deployment exists, set "
        "railway_deploy_tracking_format to 2 and re-run to "
        "submit the deploy."
    )


def _refuse_legacy_railway_ambiguity(
    ctx: ApplyContext,
    executor: _apply.ApplyExecutor,
    *,
    checkpoint_tree_id: str,
    link_state: _railway_cli.RailwayLinkState | None,
) -> None:
    """Refuse step 14 while a pre-tracking ledger leaves submission unresolved.

    Recovery and execution share one decision: the effective state is the
    state recovery already read for this invocation when it cached one, so
    an inconclusive read cannot release the ledger here and a later linked
    read submit under it.  A confirmed-unlinked effective state releases
    the legacy ledger (nothing could have been submitted to a project the
    provider confirms is not linked now and was not marked then); every
    other state — linked, unknown, or a flip from the cached unlinked read
    to linked now — refuses.
    """
    try:
        ledger = executor.load_ledger()
    except _apply.LedgerError as error:
        _refuse_ambiguous_railway_deploy(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            service_name=_railway_project.get_app_service_name(
                ctx.qs_config.project.slug
            ),
            submitted_at="an unknown time",
            detail=f"the recovery ledger could not be read: {error}",
        )
        return
    if ledger is None or ledger.railway_deploy_tracking_format >= 1:
        return
    cached = getattr(ctx, "railway_link_state", None)
    effective = (
        cached if isinstance(cached, _railway_cli.RailwayLinkState) else link_state
    )
    flipped = (
        isinstance(cached, _railway_cli.RailwayLinkState)
        and cached is _railway_cli.RailwayLinkState.UNLINKED
        and link_state is _railway_cli.RailwayLinkState.LINKED
    )
    if (
        _railway_project.has_railway_link_marker(ctx.output_path)
        or effective is not _railway_cli.RailwayLinkState.UNLINKED
        or flipped
    ):
        _refuse_ambiguous_railway_deploy(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            service_name=_railway_project.get_app_service_name(
                ctx.qs_config.project.slug
            ),
            submitted_at="an unknown time",
            detail=(
                "the pending recovery ledger predates Railway "
                "submission tracking, so an earlier submission cannot "
                "be ruled out"
            ),
            recovery_guidance=_legacy_railway_guidance(),
        )


def _exec_step_railway_deploy(
    ctx: ApplyContext,
    post_embed_state: QuickScaleState,
    *,
    checkpoint_tree_id: str,
) -> None:
    """Adapter for step 14 (Railway deploy).

    Records the submission marker before dispatching ``up --detach`` so an
    interruption after Railway accepts it, or a timeout that loses the
    acknowledgement, is distinguishable on retry from a submission that
    never happened.  Only a missing CLI proves no dispatch occurred and
    clears the marker; every other outcome — a time-out, a non-zero exit, a
    signalled child — keeps it, because none proves Railway did not accept
    the submission.

    Whether a deploy is requested is revalidated against the live provider
    link state at the output path before anything is submitted: a stale
    local marker never authorizes a submission, a state that changed since
    the intent bound its request stops instead of deploying to a target the
    operator did not approve, and an unknown state stops without submitting.
    Only a context with no recorded request (a loose caller that never ran
    the intent gate) is decided by the fresh provider read alone.

    Raises ``click.Abort`` on failure via ``_abort_after_post_embed_failure``.
    """
    # An IaC-carrying project deploys only through the guarded deploy
    # sequence; apply never uploads it unverified, legacy entry or not, and
    # never reads the provider state for it.
    is_iac_project = _railway_project.has_railway_iac_file(ctx.output_path)
    executor = _apply.ApplyExecutor(ctx.output_path)
    link_state = (
        None if is_iac_project else _railway_cli.get_railway_link_state(ctx.output_path)
    )
    recorded_request = getattr(ctx, "railway_deploy_requested", None)
    if not isinstance(recorded_request, bool):
        recorded_request = None
    if link_state is _railway_cli.RailwayLinkState.UNKNOWN:
        _abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step="railway deploy",
            reason=(
                "QuickScale could not confirm whether "
                f"{ctx.output_path} is linked to a Railway project, so no "
                "deploy was submitted; a local .railway marker alone never "
                "authorizes one. Check the Railway CLI is installed and "
                "logged in and the connection to Railway, then re-run "
                "'quickscale apply'."
            ),
        )
    if (
        recorded_request is True
        and link_state is _railway_cli.RailwayLinkState.UNLINKED
    ):
        _abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step="railway deploy",
            reason=(
                "The project was linked to Railway when this apply's "
                "intent was bound, but the live provider state at "
                f"{ctx.output_path} now reports no linked project, so the "
                "target changed after approval. No deploy was submitted. "
                "Reconcile the Railway link for this project, then re-run "
                "'quickscale apply'."
            ),
        )
    if recorded_request is False and link_state is _railway_cli.RailwayLinkState.LINKED:
        _abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step="railway deploy",
            reason=(
                "The live provider state at "
                f"{ctx.output_path} now reports a linked Railway project, "
                "but this apply's bound intent requested no Railway "
                "deploy, so the target changed after approval. No deploy "
                "was submitted. Confirm the linked project is the intended "
                "target, then re-run 'quickscale apply --discard-recovery' "
                "so a fresh intent binds it."
            ),
        )
    if not is_iac_project:
        _refuse_legacy_railway_ambiguity(
            ctx,
            executor,
            checkpoint_tree_id=checkpoint_tree_id,
            link_state=link_state,
        )
    proved_target: _railway_api.RailwayLink | None = None
    if link_state is _railway_cli.RailwayLinkState.LINKED:
        # Pin the submission to the proved project/environment/service: a
        # boolean link cannot tell staging from production, so re-prove the
        # target now and refuse when it differs from the intent-bound one.
        try:
            proved_target = _railway_api.prove_railway_deploy_target(
                _railway_project.get_app_service_name(ctx.qs_config.project.slug),
                ctx.output_path,
            )
        except _railway_api.RailwayApiError as error:
            _abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step="railway deploy",
                reason=(
                    "QuickScale confirmed a Railway link at "
                    f"{ctx.output_path} but could not prove its project, "
                    f"environment and service ({error}), so no deploy was "
                    "submitted. Check the Railway CLI is installed and "
                    "logged in and the connection to Railway, then re-run "
                    "'quickscale apply'."
                ),
            )
        bound_target = getattr(ctx, "railway_deploy_target", None)
        if isinstance(bound_target, _railway_api.RailwayLink) and (
            bound_target.project_id,
            bound_target.environment_id,
            bound_target.service_id,
        ) != (
            proved_target.project_id,
            proved_target.environment_id,
            proved_target.service_id,
        ):
            _abort_after_post_embed_failure(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                failed_step="railway deploy",
                reason=(
                    "The linked Railway target changed since this apply's "
                    "intent was bound: it now resolves to a different "
                    "project, environment or service than the approved "
                    "one. No deploy was submitted. Confirm the intended "
                    "Railway project and environment, then re-run "
                    "'quickscale apply --discard-recovery' so a fresh "
                    "intent binds the target."
                ),
            )
    is_railway_linked = link_state is _railway_cli.RailwayLinkState.LINKED

    def _deploy_fn(
        project_path: Path,
        service_name: str,
    ) -> Any:
        executor.mark_railway_deploy_submitted(datetime.now(timezone.utc).isoformat())
        try:
            return _railway_cli.deploy_railway_service(
                project_path=project_path,
                service_name=service_name,
                project_id=proved_target.project_id if proved_target else None,
                environment_id=proved_target.environment_id if proved_target else None,
                service_id=proved_target.service_id if proved_target else None,
            )
        except FileNotFoundError:
            _clear_railway_deploy_marker(executor)
            raise

    step_ctx = _context._build_step_context(ctx, state_snapshot=post_embed_state)

    try:
        outcome = _steps.step_railway_deploy(
            step_ctx,
            is_railway_linked=is_railway_linked,
            deploy_railway_fn=_deploy_fn,
            get_service_name_fn=_railway_project.get_app_service_name,
            is_iac_project=is_iac_project,
        )
    except _apply.LedgerError as error:
        _abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step="railway deploy",
            reason=(
                "QuickScale could not record the Railway deploy submission "
                f"in .quickscale/apply-recovery.yml, so no deploy was submitted. {error}"
            ),
        )

    if not outcome.success:
        _abort_after_post_embed_failure(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            failed_step="railway deploy",
            reason=str(outcome.message),
        )

    if "Railway IaC project" in outcome.message:
        click.echo(f"ℹ️  {outcome.message}")


def _refuse_ambiguous_railway_deploy(
    ctx: ApplyContext,
    *,
    checkpoint_tree_id: str,
    service_name: str,
    submitted_at: str,
    detail: str,
    recovery_guidance: str | None = None,
) -> None:
    """Abort a retry whose earlier submission outcome cannot be proved."""
    guidance = recovery_guidance or (
        "Keep the railway_deploy_* marker fields in "
        ".quickscale/apply-recovery.yml in place until the Railway "
        "dashboard itself proves the outcome — an empty or unchanged "
        "deployment list may lag an accepted submission and is not "
        "proof. If the dashboard shows a deployment created by the "
        "interrupted apply, remove only the "
        "railway_deploy_submitted_at field, set "
        "railway_deploy_tracking_format to 3 (leave "
        "resume_checkpoint unchanged), and re-run 'quickscale apply'. "
        "Only if the dashboard proves no such deployment exists, remove "
        "only the railway_deploy_submitted_at field (set "
        "railway_deploy_tracking_format to 2) and re-run to submit the deploy."
    )
    _abort_after_post_embed_failure(
        ctx,
        checkpoint_tree_id=checkpoint_tree_id,
        failed_step="railway deploy",
        reason=(
            f"An earlier apply may have submitted an ambiguous Railway "
            f"deployment for service {service_name!r} at {submitted_at}, and "
            f"its outcome could not be proved ({detail}). No second deploy "
            f"was submitted. {guidance}"
        ),
    )


def _reconcile_ambiguous_railway_deploy(
    ctx: ApplyContext,
    post_embed_state: QuickScaleState,
    *,
    checkpoint_tree_id: str,
) -> bool:
    """Reconcile a recorded step-14 submission before any second submit.

    Returns ``False`` only when no submission is outstanding, so the
    caller submits normally.  No readback outcome is treated as proof,
    so a recorded marker always aborts with a refusal naming the
    ambiguous deployment and submits nothing.  The one exception is the
    operator's own positive-proof stamp (tracking format 3 with the
    marker cleared): dashboard proof recorded by the operator, never a
    readback, so the caller checkpoints step 14 without submitting
    again and no step is jumped to reach it.  The operator reconciles
    the outcome in the Railway dashboard (see the refusal guidance)
    before any marker is removed or pointer advanced.

    The ledger is read before any link evidence: a recorded submission on a
    markerless linked project is ambiguous evidence exactly like one beside
    a local marker, so neither provider state nor the marker can waive it.
    """
    service_name = _railway_project.get_app_service_name(ctx.qs_config.project.slug)
    executor = _apply.ApplyExecutor(ctx.output_path)
    try:
        ledger = executor.load_ledger()
    except _apply.LedgerError as error:
        _refuse_ambiguous_railway_deploy(
            ctx,
            checkpoint_tree_id=checkpoint_tree_id,
            service_name=service_name,
            submitted_at="an unknown time",
            detail=f"the recovery ledger could not be read: {error}",
        )
        return False

    submitted_at_raw = (
        ledger.railway_deploy_submitted_at if ledger is not None else None
    )
    if not submitted_at_raw:
        if ledger is not None and ledger.railway_deploy_tracking_format >= 3:
            return True
        # One cached read decides legacy ambiguity for this invocation:
        # execution reuses it, so an inconclusive read cannot release the
        # ledger here and a later linked read submit under it.
        cached_state = getattr(ctx, "railway_link_state", None)
        if isinstance(cached_state, _railway_cli.RailwayLinkState):
            legacy_state = cached_state
        elif (
            ledger is not None
            and ledger.railway_deploy_tracking_format < 1
            and not _railway_project.has_railway_iac_file(ctx.output_path)
            and not _railway_project.has_railway_link_marker(ctx.output_path)
        ):
            legacy_state = _railway_cli.get_railway_link_state(ctx.output_path)
            ctx.railway_link_state = legacy_state
        else:
            legacy_state = _railway_cli.RailwayLinkState.UNLINKED
        if (
            ledger is not None
            and ledger.railway_deploy_tracking_format < 1
            and not _railway_project.has_railway_iac_file(ctx.output_path)
            and (
                _railway_project.has_railway_link_marker(ctx.output_path)
                or legacy_state is not _railway_cli.RailwayLinkState.UNLINKED
            )
        ):
            # A ledger written before submission tracking existed cannot
            # prove step 14 never dispatched: the earlier CLI recorded no
            # marker, so its absence here is not evidence, whatever cursor
            # it carries (a failed best-effort checkpoint can leave the
            # cursor before step 14 even though the old CLI dispatched).
            # Only a fresh bind under a tracking CLI stamps the format, so
            # every pre-tracking ledger reaching step 14 lands here.  An
            # IaC checkout is exempt above: apply never submits there, so
            # its legacy link entry carries no submission to reconcile.
            _refuse_ambiguous_railway_deploy(
                ctx,
                checkpoint_tree_id=checkpoint_tree_id,
                service_name=service_name,
                submitted_at="an unknown time",
                detail=(
                    "the pending recovery ledger predates Railway "
                    "submission tracking, so an earlier submission cannot "
                    "be ruled out"
                ),
                recovery_guidance=_legacy_railway_guidance(),
            )
            return False
        return False

    # A deployment listing cannot distinguish a deployment that predates
    # this attempt (but was invisible to an earlier snapshot) from the
    # attempt itself, and may lag an accepted submission altogether.  No
    # readback outcome therefore proves the recorded submission, so the
    # retry refuses for manual reconciliation instead of submitting again
    # or checkpointing on a guess.
    _refuse_ambiguous_railway_deploy(
        ctx,
        checkpoint_tree_id=checkpoint_tree_id,
        service_name=service_name,
        submitted_at=submitted_at_raw,
        detail=(
            "the recorded submission was never checkpointed by the "
            "interrupted apply, and no deployment listing can prove "
            "which submission created a deployment"
        ),
    )
    return False
