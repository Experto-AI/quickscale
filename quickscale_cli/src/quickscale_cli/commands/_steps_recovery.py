"""Recovery admission and live-target verification for apply.

Implementation detail of :mod:`quickscale_cli.commands._steps_docker`.  A
pending Docker attempt binds its Compose namespace before dispatch and admits
it under the project lock before any write can replace the checkout's mounted
inputs or recovery evidence.  A checkpoint that already completed the Docker
stages re-proves the recorded target, within a short elapsed-time budget,
before deploy or finalization.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import ExitStack
from pathlib import Path
from typing import Any, NoReturn

import click

from quickscale_cli.commands._types import ApplyContext, _FAILED_STEP
import quickscale_cli.utils._compose_identity as _compose_identity
from quickscale_cli.utils._compose_identity import (
    DISCARD_DOCKER_RECOVERY,
    DOCKER_RECOVERY_GUIDANCE,
)
import quickscale_core.apply as _apply
import quickscale_cli.commands._finalize as _finalize
import quickscale_cli.commands._runtime as _runtime
import quickscale_cli.commands.apply_support as _apply_support
import quickscale_cli.utils._compose_start_lock as _compose_start_lock
import quickscale_cli.utils._docker_evidence as _docker_evidence


def _record_volume_created_at(
    database: dict[str, Any], evidence: Mapping[str, Any]
) -> None:
    """Carry the declared volume's creation stamp into the owner target."""
    storage_volume = database.get("storage_volume")
    volumes = evidence.get("volumes")
    if not isinstance(storage_volume, str) or not isinstance(volumes, list):
        return
    for volume in volumes:
        if not isinstance(volume, Mapping) or volume.get("name") != storage_volume:
            continue
        created_at = volume.get("created_at")
        if isinstance(created_at, str) and created_at:
            database["volume_created_at"] = created_at
        return


def _verified_owner_publication(
    evidence: Mapping[str, Any],
) -> tuple[str, dict[str, Any], str] | None:
    """Return the project, database and daemon a verified evidence names."""
    database_model = evidence.get("database")
    if not isinstance(database_model, Mapping):
        return None
    database = dict(database_model)
    _record_volume_created_at(database, evidence)
    compose = evidence.get("compose")
    project_name = compose.get("project") if isinstance(compose, Mapping) else None
    if not isinstance(project_name, str) or not project_name:
        return None
    daemon_model = evidence.get("daemon")
    daemon_id = daemon_model.get("id") if isinstance(daemon_model, Mapping) else None
    if not isinstance(daemon_id, str) or not daemon_id:
        return None
    return project_name, database, daemon_id


def publish_verified_owner(project_path: Path, evidence: Mapping[str, Any]) -> None:
    """Publish the verified daemon and database target before schema work."""
    publication = _verified_owner_publication(evidence)
    if publication is None:
        # Current evidence always names its daemon; an older or synthetic
        # record cannot bind a database target, so leave the record unchanged.
        return
    project_name, database, daemon = publication
    # The owning checkout is checked before the matching-record fast path:
    # identical evidence in a different checkout must not inherit the target.
    owner_conflict = _compose_start_lock.namespace_owner_conflict(
        project_name, project_path
    )
    if owner_conflict is not None:
        raise _StartupRefusal(
            f"Cannot record the verified Docker target: {owner_conflict}"
        )
    if (
        _compose_start_lock.namespace_owner_database(project_name) == database
        and _compose_start_lock.namespace_owner_daemon(project_name) == daemon
    ):
        return
    try:
        _compose_start_lock.claim_namespace_owner(
            project_name,
            project_path,
            database=database,
            daemon=daemon,
        )
    except OSError as error:
        raise _StartupRefusal(str(error)) from error


def _resolve_startup_identity(ctx: ApplyContext) -> _runtime.StaleVolumePreflight:
    """Resolve the Compose target, aborting when it cannot be proven."""
    resolution_failure = (
        "Cannot resolve the Compose target. Fix Docker configuration first."
    )
    try:
        from quickscale_cli.utils.docker_utils import (
            build_backend_compose_environment,
        )

        environment = build_backend_compose_environment(
            ctx.output_path,
            base_environment=_apply_support._build_quickscale_env(),
        )
        _docker_evidence.mark_generated_prefix(environment)
        identity = _compose_identity.resolve_compose_identity(
            ctx.output_path, environment=environment
        )
    except ValueError as error:
        resolution_failure = f"Could not build this project's Docker identity: {error}"
        identity = None
    if identity is None:
        raise _StartupRefusal(resolution_failure)
    return _runtime.StaleVolumePreflight(
        True, identity, identity.config_digest, environment
    )


class _StartupRefusal(RuntimeError):
    """Internal signal carrying the startup refusal reason."""


class _UnidentifiedAttempt(_StartupRefusal):
    """A startup attempt predates namespace binding and cannot be located."""


def _resume_first_unsatisfied_step(
    executor: _apply.ApplyExecutor,
    *,
    require_record: bool = True,
    auto_docker: bool = False,
) -> _apply.ApplyStep:
    """Return the recovery checkpoint's first unsatisfied step.

    A valid ledger with no checkpoint starts from step 1.  A ledger that
    cannot be read or parsed refuses before any step runs instead of being
    mistaken for a missing checkpoint.  *require_record* is false only for
    loose test doubles that simulate a pending recovery without a real file.

    A Docker-enabled resume past startup must carry current evidence that
    identifies the live target; the legacy ``{fingerprint, environment}``
    record and a missing record both refuse here.  The full live match happens
    in the Docker steps, or in :func:`_require_resumed_live_target` when the
    checkpoint already completed them.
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
            if _apply.step_index(first_step.step_id) > _apply.step_index(
                "docker startup"
            ):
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


def _recorded_recovery_namespace(
    ctx: ApplyContext,
    ledger: _apply.RecoveryLedger | None,
) -> str | None:
    """Return the Compose namespace a pending recovery's Docker effect used.

    A recorded binding or current evidence names the project directly.  Legacy
    evidence alone predates the settlement marker, so it cannot identify a
    pending effect and does not resolve.  An attempt without a binding cannot
    be tied to its original namespace and refuses instead of guessing from the
    retry's environment; a record with neither predates every Docker effect, so
    no settlement can be pending.
    """
    if ledger is None:
        return None
    if ledger.docker_namespace:
        return ledger.docker_namespace
    evidence = ledger.docker_evidence
    if _docker_evidence.is_current_evidence(evidence):
        assert isinstance(evidence, dict)  # noqa: S101 - narrowed above
        return str(evidence["compose"]["project"])
    if not ledger.docker_startup_attempted:
        # Legacy evidence predates the settlement marker, so it cannot bind a
        # live effect.  Refusing here would also block an explicit discard
        # when the checkout's current Compose model no longer renders.
        return None
    raise _UnidentifiedAttempt(
        "This recovery record proves a Docker startup was attempted but does "
        "not record which Compose namespace it used, so no settlement marker "
        "can be checked. Confirm the earlier Docker operations have stopped, "
        "delete .quickscale/apply-recovery.yml, and re-run 'quickscale apply'"
    )


def _admit_pending_recovery_namespace(
    ctx: ApplyContext,
    ledger: _apply.RecoveryLedger | None,
    lock: ExitStack,
) -> str | None:
    """Hold the pending recovery's namespace before a write can touch it.

    Returns the admitted Compose project, or ``None`` when the recovery
    predates every Docker effect.  Raises :class:`_StartupRefusal` while
    another apply or an unsettled Docker effect owns the namespace, so no
    recovery evidence or mounted input is rewritten first.
    """
    project_name = _recorded_recovery_namespace(ctx, ledger)
    if project_name is None:
        return None
    _hold_startup_namespace(lock, project_name)
    return project_name


def _refuse_unsettled_recovery(ctx: ApplyContext) -> None:
    """Refuse before regeneration while a pending Docker effect is unsettled.

    This runs before the project lock and any generation.  A retry must not
    delete or rewrite the checkout a surviving Docker child mounts, and must
    not replace the recovery evidence that identifies its target.
    """
    if getattr(ctx, "has_pending_post_embed_recovery", False) is not True:
        return
    try:
        ledger = _apply.ApplyExecutor(ctx.output_path).load_ledger()
    except _apply.LedgerError:
        # The later ledger gate reports an unreadable record before writing.
        return
    try:
        project_name = _recorded_recovery_namespace(ctx, ledger)
    except _StartupRefusal as refusal:
        _abort_unsettled_recovery(str(refusal))
    if project_name is None:
        return
    marker = _compose_start_lock.pending_settlement(project_name)
    if marker is None:
        return
    _abort_unsettled_recovery(
        "An earlier apply may still be changing Docker, or an interrupted "
        "'quickscale down --volumes' may still be finishing a volume teardown. "
        f"Keep {marker} until an operator confirms the earlier Docker "
        "operations have stopped"
    )


def _require_resumed_live_target(
    ctx: ApplyContext,
    ledger: _apply.RecoveryLedger | None,
    first_step: _apply.ApplyStep | None,
) -> None:
    """Re-prove the live target before a resume trusts completed migrations.

    A checkpoint past the migration step skips the Docker stages that would
    otherwise verify the target.  The resumed deploy and finalization run only
    while the recorded Compose, daemon, volume and database evidence still
    matches the live target; the caller holds the namespace admission.
    """
    if first_step is None or ledger is None:
        return
    if _apply.step_index(first_step.step_id) <= _apply.step_index(
        "database migrations"
    ):
        return
    try:
        with _compose_start_lock.verification_deadline(
            _compose_start_lock.VERIFICATION_BUDGET_SECONDS
        ):
            check = _docker_evidence.verify_evidence(
                ledger.docker_evidence,
                ctx.output_path,
                base_environment=_apply_support._build_quickscale_env(),
                require_database=True,
                database_attempts=1,
            )
    except _compose_start_lock.VerificationTimeout:
        reason = "the live-target verification budget expired"
        check = _docker_evidence.EvidenceCheck(False, reason)
    if check.ok:
        return
    _finalize._print_apply_failure_summary(
        failed_step=_FAILED_STEP["database migrations"],
        reason=(
            "The live Docker target cannot be proven for this completed "
            f"migration: {check.reason}. Finalization and deploy did not run. "
            f"{DOCKER_RECOVERY_GUIDANCE}"
        ),
    )
    raise click.Abort()


def _abort_unsettled_recovery(reason: str) -> NoReturn:
    """Report a pending settlement and stop without changing anything."""
    _finalize._print_apply_failure_summary(
        failed_step="Docker recovery admission",
        reason=(
            f"{reason}. The project files and the apply recovery record were "
            "not changed. Confirm the earlier Docker operations have stopped, "
            "settle any cache settlement marker, and re-run 'quickscale apply'."
        ),
    )
    raise click.Abort()


def _admit_recovery_before_steps(
    ctx: ApplyContext,
    ledger: _apply.RecoveryLedger | None,
    first_step: _apply.ApplyStep | None,
    *,
    namespace_lock: ExitStack | None,
    admitted_namespace: str | None,
    auto_docker: bool,
) -> tuple[ExitStack | None, str | None]:
    """Admit and verify a pending recovery before any step can rewrite it.

    A caller-held scope keeps its admission for the Docker stages that follow.
    With no caller scope the admission lives only through the check, and each
    Docker stage re-acquires the namespace it needs.
    """
    if ledger is None:
        return namespace_lock, admitted_namespace
    if namespace_lock is None:
        with ExitStack() as verification_scope:
            try:
                _admit_pending_recovery_namespace(ctx, ledger, verification_scope)
            except _StartupRefusal as refusal:
                _abort_unsettled_recovery(str(refusal))
            if auto_docker:
                _require_resumed_live_target(ctx, ledger, first_step)
        return None, None
    if admitted_namespace is None:
        try:
            admitted_namespace = _admit_pending_recovery_namespace(
                ctx, ledger, namespace_lock
            )
        except _StartupRefusal as refusal:
            _abort_unsettled_recovery(str(refusal))
    if auto_docker:
        _require_resumed_live_target(ctx, ledger, first_step)
    return namespace_lock, admitted_namespace


def _admit_recovery_before_regeneration(
    ctx: ApplyContext,
    lock: ExitStack,
) -> str | None:
    """Admit the pending recovery's namespace under the project lock.

    The ledger is re-read under the lock so the admission uses the binding a
    concurrent startup may have written after the pre-lock probe.  The caller
    must run this before regeneration, normalization or discard can replace
    the checkout's inputs or its recovery record.
    """
    try:
        ledger = _apply.ApplyExecutor(ctx.output_path).load_ledger()
    except _apply.LedgerError as error:
        raise click.ClickException(
            "Failed to read .quickscale/apply-recovery.yml: "
            f"{error}. Fix or clear the ledger and re-run 'quickscale apply'."
        ) from error
    try:
        return _admit_pending_recovery_namespace(ctx, ledger, lock)
    except _StartupRefusal as refusal:
        _abort_unsettled_recovery(str(refusal))


def _hold_startup_namespace(lock: ExitStack, project_name: str) -> None:
    """Acquire exclusion for this startup and its following migration."""
    try:
        lock.enter_context(
            _compose_start_lock.first_start_lock(project_name, blocking=False)
        )
    except _compose_start_lock.NamespaceBusy as error:
        raise _StartupRefusal(str(error)) from error
    except OSError as error:
        raise _StartupRefusal("Cannot lock the effective Compose namespace") from error
