"""AF5 Phase 2/4: Per-step satisfaction/apply executor with post-step checkpoint flow.

The :class:`ApplyExecutor` reads the recovery ledger, determines which steps
are already satisfied, executes unsatisfied steps through injected callbacks,
and writes checkpoint progress after each step.

Design invariants
-----------------
* **Satisfaction is driven by the ResumeCheckpoint.**  When the ledger carries
  a ``resume_checkpoint``, the executor begins at that step.  When the ledger
  is absent or the checkpoint is ``None``, the executor begins at step 1.
* **Step progress is diagnostic-only.**  The executor writes ``StepProgress``
  entries for observability, but resume gating is on ``ResumeCheckpoint``
  alone — matching the Phase 1 invariant.
* **All 16 steps are checkpointed (AF5 Phase 4).**  Phase 4 extended
  checkpointing from the original non-destructive subset (steps 1-10) to
  cover the full destructive/remote tail (steps 11-16) including Docker
  startup, database migrations, Railway deploy, and finalization.
* **Checkpoint writes are atomic.**  Each call to :meth:`checkpoint_step`
  reads-modifies-writes the ledger file atomically via
  :class:`~quickscale_core.apply.ledger.LedgerManager`.
* **The ledger is not a state owner.**  Checkpoints record progress, the
  resume pointer and the optional apply-intent identity only; applied state is
  read from ``.quickscale/state.yml`` on every resume.
* **Intent survives checkpoints.**  When the loaded ledger carries an
  :class:`~quickscale_core.apply.intent.ApplyIntentRecord`, every checkpoint
  rewrite carries it forward unchanged, so a crash cannot silently unbind the
  completed prefix from the desired configuration.

No imports from ``quickscale_cli`` are permitted here; this module is pure
``quickscale_core`` domain code.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Callable

from quickscale_core.apply.ledger import (
    LedgerError,
    LedgerManager,
    RecoveryLedger,
    ResumeCheckpoint,
    StepProgress,
)
from quickscale_core.apply.step import (
    ApplyStep,
    first_step,
    step_by_id,
    steps_from,
    successor_step,
)


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------


def resolve_resume_step(
    resume_checkpoint: ResumeCheckpoint | None,
) -> ApplyStep:
    """Return the first step that needs execution given an optional checkpoint.

    When *resume_checkpoint* is present, returns the step at its
    ``resume_step_id``.  When absent, returns the first step in the registry
    (step 1 — ``"module embedding"``).

    Args:
        resume_checkpoint: The checkpoint from the recovery ledger, or
            ``None`` when no checkpoint exists.

    Returns:
        The :class:`~quickscale_core.apply.step.ApplyStep` to start from.

    Raises:
        LedgerError: If the checkpoint references an unknown step id.
    """
    if resume_checkpoint is not None:
        try:
            return step_by_id(resume_checkpoint.resume_step_id)
        except KeyError as exc:
            raise LedgerError(
                f"Resume checkpoint references unknown step_id="
                f"{resume_checkpoint.resume_step_id!r}"
            ) from exc
    return first_step()


def advance_resume_checkpoint(
    current: ResumeCheckpoint | None,
    *,
    completed_step_id: str,
    next_step_id: str | None = None,
    checkpoint_tree_id: str | None = None,
) -> ResumeCheckpoint:
    """Build a :class:`ResumeCheckpoint` that advances past a completed step.

    When *next_step_id* is provided, the returned checkpoint resumes from
    that step.  When omitted, the checkpoint advances one step forward in
    the ordered :data:`~quickscale_core.apply.step.APPLY_STEPS` registry.

    Args:
        current: The existing checkpoint (may be ``None`` for first-time
            checkpoint writes).
        completed_step_id: The step that just completed.
        next_step_id: Optional explicit next step id.  If ``None``, advances
            to the next step in the registry order.
        checkpoint_tree_id: Optional git tree id to capture in the
            checkpoint.

    Returns:
        A new :class:`ResumeCheckpoint` pointing to the next step.
    """
    # Preserve suspend_after from the existing checkpoint when advancing.
    suspend_after = current.suspend_after_step_id if current else None

    if next_step_id is not None:
        resume_id = next_step_id
    else:
        # Advance to the next step in registry order, resolved by name.
        successor = successor_step(completed_step_id)
        if successor is not None:
            resume_id = successor.step_id
        else:
            # Already on the last step — stay on the same step.
            resume_id = completed_step_id

    return ResumeCheckpoint(
        resume_step_id=resume_id,
        suspend_after_step_id=suspend_after,
        checkpoint_tree_id=checkpoint_tree_id,
    )


def _resolve_checkpoint_next_step_id(
    step: ApplyStep,
    next_step: ApplyStep | None,
) -> str | None:
    """Return the explicit or successor step id after *step*, if any."""
    if next_step is not None:
        return next_step.step_id
    successor = successor_step(step.step_id)
    if successor is not None:
        return successor.step_id
    return None


def _resolve_git_index_checkpoint(
    checkpoint_tree_id: str | None,
    existing: RecoveryLedger | None,
) -> str:
    """Return the explicit, carried-forward, or pending checkpoint id.

    A ledger created before the post-embed checkpoint has no real tree
    id yet, so the ``"pending"`` sentinel keeps the required field
    non-empty until it is captured.
    """
    git_index_checkpoint = checkpoint_tree_id
    if not git_index_checkpoint and existing is not None:
        git_index_checkpoint = existing.git_index_checkpoint
    if not git_index_checkpoint:
        git_index_checkpoint = "pending"
    return git_index_checkpoint


# ---------------------------------------------------------------------------
# ApplyExecutor
# ---------------------------------------------------------------------------


StepExecutorFn = Callable[[ApplyStep], bool]
"""Signature for a step execution callback.

Takes the :class:`~quickscale_core.apply.step.ApplyStep` to execute and
returns ``True`` on success.
"""


class ApplyExecutor:
    """AF5 per-step executor that manages satisfaction and checkpoint state.

    The executor reads the recovery ledger to determine which steps to run,
    delegates execution to injected callbacks, and writes checkpoint progress
    after each step.

    Typical usage::

        executor = ApplyExecutor(project_path)
        checkpoint = executor.get_checkpoint()
        first_step = executor.find_first_unsatisfied_step(checkpoint)
        executor.execute_remaining_steps(first_step, my_step_fn)
    """

    def __init__(self, project_path: Path) -> None:
        self._ledger_manager = LedgerManager(project_path)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_checkpoint(self) -> ResumeCheckpoint | None:
        """Load the current resume checkpoint from the recovery ledger.

        Returns:
            The :class:`ResumeCheckpoint` from the ledger, or ``None`` if
            the ledger is absent or carries no checkpoint.

        Raises:
            LedgerError: If the ledger file exists but is malformed.
        """
        ledger = self._ledger_manager.load()
        if ledger is None:
            return None
        return ledger.resume_checkpoint

    def load_ledger(self) -> RecoveryLedger | None:
        """Load the full recovery ledger.

        Returns:
            The :class:`RecoveryLedger` if the file exists, or ``None``.
        """
        return self._ledger_manager.load()

    def find_first_unsatisfied_step(
        self,
        resume_checkpoint: ResumeCheckpoint | None = None,
    ) -> ApplyStep:
        """Return the first step that needs execution.

        Args:
            resume_checkpoint: Optional checkpoint.  When ``None``, reads
                the checkpoint from the recovery ledger.

        Returns:
            The :class:`ApplyStep` to start from.
        """
        if resume_checkpoint is None:
            resume_checkpoint = self.get_checkpoint()
        return resolve_resume_step(resume_checkpoint)

    def checkpoint_step(
        self,
        step: ApplyStep,
        *,
        status: str = "completed",
        detail: str | None = None,
        next_step: ApplyStep | None = None,
        checkpoint_tree_id: str | None = None,
        docker_evidence: dict | None = None,
        first_provision: bool | None = None,
        docker_startup_attempted: bool | None = None,
    ) -> RecoveryLedger:
        """Write a checkpoint for a completed step.

        This reads the current recovery ledger, adds a
        :class:`StepProgress` entry for *step*, advances the
        :class:`ResumeCheckpoint` to the next step, and saves atomically.
        The ledger's apply-intent record, first-provision marker and Docker
        evidence, when present, are carried forward unchanged unless this
        checkpoint supplies replacement values.  Applied state stays in
        ``.quickscale/state.yml``; the ledger only records where execution
        stopped and what it was applying.

        Args:
            step: The step that just completed.
            status: Progress status (default ``"completed"``).
            detail: Optional human-readable detail for the progress entry.
            next_step: Optional explicit next step.  When ``None``, advances
                one step forward in the registry.
            checkpoint_tree_id: Optional git tree id.  When provided,
                updates the ledger's ``git_index_checkpoint`` (overriding
                any carried-forward value).
            docker_evidence: Optional versioned evidence identifying the
                live Docker target reached by this step.
            first_provision: Optional first-provision marker.  ``None``
                carries the existing value forward.

        Returns:
            The saved :class:`RecoveryLedger`.

        Raises:
            LedgerError: If the ledger cannot be saved.
        """
        existing = self._ledger_manager.load()

        # Build step progress entry for the completed step.
        progress_entry = StepProgress(
            step_id=step.step_id,
            status=status,
            detail=detail,
        )

        # Compute the next step for the resume checkpoint.
        next_step_id = _resolve_checkpoint_next_step_id(step, next_step)

        new_checkpoint = advance_resume_checkpoint(
            existing.resume_checkpoint if existing else None,
            completed_step_id=step.step_id,
            next_step_id=next_step_id,
            checkpoint_tree_id=checkpoint_tree_id,
        )

        # Merge progress with any existing progress entries.
        merged_progress: dict[str, StepProgress] = {}
        if existing is not None and existing.step_progress is not None:
            merged_progress.update(existing.step_progress)
        merged_progress[step.step_id] = progress_entry

        gic = _resolve_git_index_checkpoint(checkpoint_tree_id, existing)

        ledger = RecoveryLedger(
            resume_checkpoint=new_checkpoint,
            step_progress=merged_progress,
            intent=existing.intent if existing is not None else None,
            first_provision=(
                first_provision
                if first_provision is not None
                else (existing.first_provision if existing is not None else None)
            ),
            docker_startup_attempted=(
                docker_startup_attempted
                if docker_startup_attempted is not None
                else (
                    existing.docker_startup_attempted if existing is not None else False
                )
            ),
            docker_evidence=docker_evidence
            if docker_evidence is not None
            else (existing.docker_evidence if existing is not None else None),
            docker_namespace=(
                existing.docker_namespace if existing is not None else None
            ),
            railway_deploy_submitted_at=(
                None
                if step.step_id == "railway deploy"
                else (
                    existing.railway_deploy_submitted_at
                    if existing is not None
                    else None
                )
            ),
            railway_deploy_tracking_format=(
                existing.railway_deploy_tracking_format if existing is not None else 0
            ),
            operation_token=existing.operation_token if existing is not None else None,
            confirm_contract_adoption=(
                existing.confirm_contract_adoption if existing is not None else None
            ),
            acknowledge_contract_vintage=(
                existing.acknowledge_contract_vintage if existing is not None else None
            ),
            git_index_checkpoint=gic,
        )

        self._ledger_manager.save(ledger)
        return ledger

    def mark_docker_startup_attempted(
        self, docker_namespace: str | None = None
    ) -> RecoveryLedger:
        """Record that Docker startup is about to be called.

        The marker survives a crash before the startup-evidence checkpoint, so
        a resume can distinguish an untouched pre-start checkpoint from a
        possibly executed startup.  *docker_namespace* binds that attempt to
        the Compose project whose settlement marker gates a retry, even when
        the retry resolves a different namespace from its own environment; a
        missing value carries the existing binding forward.  It refuses when
        the recovery ledger is absent.
        """
        existing = self._ledger_manager.load()
        if existing is None:
            raise LedgerError(
                "Cannot record a Docker startup attempt without a recovery ledger."
            )
        ledger = RecoveryLedger(
            resume_checkpoint=existing.resume_checkpoint,
            step_progress=existing.step_progress,
            intent=existing.intent,
            first_provision=existing.first_provision,
            docker_startup_attempted=True,
            docker_evidence=existing.docker_evidence,
            docker_namespace=docker_namespace or existing.docker_namespace,
            railway_deploy_submitted_at=existing.railway_deploy_submitted_at,
            railway_deploy_tracking_format=existing.railway_deploy_tracking_format,
            operation_token=existing.operation_token,
            confirm_contract_adoption=existing.confirm_contract_adoption,
            acknowledge_contract_vintage=existing.acknowledge_contract_vintage,
            git_index_checkpoint=existing.git_index_checkpoint,
        )
        self._ledger_manager.save(ledger)
        return ledger

    def mark_railway_deploy_submitted(self, submitted_at: str) -> RecoveryLedger:
        """Record that a detached Railway deploy is about to be submitted.

        The marker is written *before* the submission call and survives a
        crash between Railway accepting it and the step-14 checkpoint, so a
        retry can tell an ambiguous submission from one that never happened.
        When no recovery ledger exists yet, one is created with the pending
        git checkpoint placeholder — the same fallback the recovery-state
        save uses — so the submission is never dispatched without a durable
        marker.
        """
        if not submitted_at:
            raise LedgerError(
                "Cannot record a Railway deploy submission without a timestamp."
            )
        existing = self._ledger_manager.load()
        if existing is None:
            ledger = RecoveryLedger(
                git_index_checkpoint="pending",
                railway_deploy_submitted_at=submitted_at,
                railway_deploy_tracking_format=1,
            )
            self._ledger_manager.save(ledger)
            return ledger
        ledger = replace(
            existing,
            railway_deploy_submitted_at=submitted_at,
        )
        self._ledger_manager.save(ledger)
        return ledger

    def clear_railway_deploy_submitted(self) -> RecoveryLedger:
        """Clear the Railway deploy submission marker after a proved outcome.

        Used only when the command was proved never to have been dispatched
        (for example the Railway CLI is missing), never for a mere failed
        exit, so a retry may submit again.  It refuses when the recovery
        ledger is absent.
        """
        existing = self._ledger_manager.load()
        if existing is None:
            raise LedgerError(
                "Cannot clear a Railway deploy submission without a recovery ledger."
            )
        ledger = replace(
            existing,
            railway_deploy_submitted_at=None,
        )
        self._ledger_manager.save(ledger)
        return ledger

    def execute_remaining_steps(
        self,
        from_step: ApplyStep,
        step_fn: StepExecutorFn,
        *,
        suspend_after: str | None = None,
        checkpoint_each: bool = True,
    ) -> tuple[list[ApplyStep], list[ApplyStep]]:
        """Execute remaining steps from *from_step* through the registry.

        Each step is executed via *step_fn*.  When *checkpoint_each* is
        ``True``, a checkpoint is written after each successful step.

        Args:
            from_step: The first step to execute.
            step_fn: Callback that executes a single step and returns
                ``True`` on success.
            suspend_after: Optional step id at which to stop after
                completion.
            checkpoint_each: Whether to write a checkpoint after each
                successful step.

        Returns:
            A ``(completed, failed)`` tuple of step lists.  *completed*
            contains steps that ran successfully; *failed* contains the
            first step that failed (empty on full success).
        """
        completed: list[ApplyStep] = []
        failed: list[ApplyStep] = []

        for step in steps_from(from_step.step_id):
            success = step_fn(step)

            if not success:
                failed.append(step)
                break

            completed.append(step)

            if checkpoint_each:
                self.checkpoint_step(step)

            if suspend_after and step.step_id == suspend_after:
                break

        return completed, failed


__all__ = [
    "ApplyExecutor",
    "StepExecutorFn",
    "advance_resume_checkpoint",
    "resolve_resume_step",
]
