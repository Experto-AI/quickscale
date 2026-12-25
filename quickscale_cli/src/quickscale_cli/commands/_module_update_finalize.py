"""Finalization of the journaled module update set.

Implementation detail of :mod:`quickscale_cli.commands._module_update`; that
module re-exports the public entry point so existing patch targets keep
working.  Every tracked replacement records its exact intended image before it
publishes and its output after it, so a resume can prove either crash window.
The journal clears only through this process's set commit, a just-returned
no-op, or the resumed complete proof.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import click

from quickscale_cli.commands._contract_vintage_support import (
    adoption_window_steps,
    applied_mechanical_step_classes,
    load_declared_project_steps,
    report_contract_adoption,
)
from quickscale_cli.commands._contract_vintage_reporting import _RecordedEvidenceError
from quickscale_cli.commands._module_shared import _apply_state_module_version
from quickscale_cli.commands._module_update_helpers import (
    _MODULE_UPDATE_REMOTE,
    _UpdateOutcome,
)
from quickscale_cli.commands._module_update_journal import (
    PHASE_COMMITTED,
    PHASE_FINISHING,
    _ModuleUpdateTarget,
    _UpdateJournal,
    _UpdateJournalError,
)
from quickscale_cli.commands._module_update_target import (
    _SealedDeliveryProof,
    _fresh_transaction_seal_appendix,
    _prove_sealed_delivery,
    _record_update_intent,
    _record_update_outputs,
    _seal_divergence_details,
    _seal_proof_appendix,
    _unreadable_module_failure_guidance,
    _unreadable_refusal_message,
)
from quickscale_cli.commands._recorded_evidence import (
    _enforce_recorded_adoption_content_for_state,
    _partition_seal_read_failures,
)
from quickscale_cli.commands.contract_vintage import (
    apply_automatic_contract_adoption,
    apply_contract_adoption,
)

import quickscale_cli.commands._module_embed as _module_embed
import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._module_update_journal_model as _journal_model
import quickscale_cli.commands._module_update_journal_staging as _module_update_journal_staging
import quickscale_core.project_state_manager as _project_state_manager
from quickscale_core.contracts._adoption_applicability import sealed_step_module
from quickscale_core.manifest import parse_version_tuple
from quickscale_core.schema.state_schema import QuickScaleState


def _facade() -> Any:
    """Return the orchestration module so patched names resolve through it."""
    from quickscale_cli.commands import _module_update

    return _module_update


def _record_update_journal_state_intent(project_path: Path, digest: str) -> None:
    """Record the state writer's exact published bytes before its rename."""
    if not isinstance(
        digest, str
    ) or not _module_update_journal._DIGEST_PATTERN.fullmatch(digest):
        raise _module_update_journal._UpdateJournalError(
            f"The update journal cannot record the state image {digest!r}: it "
            "is not a blob256 or tree256 token."
        )
    journal = _module_update_journal._load_update_journal(project_path)
    if journal is None:
        return
    if journal.state_intent == digest:
        return
    _module_update_journal._save_update_journal(
        project_path, replace(journal, state_intent=digest)
    )


def _record_dependency_intent(project_path: Path, path: Path, content: bytes) -> None:
    """Record one dependency file's planned image before it publishes."""
    _record_update_intent(
        project_path,
        path.relative_to(project_path).as_posix(),
        content,
    )


def _record_dependency_published(
    project_path: Path, path: Path, content: bytes
) -> None:
    """Record a published dependency image so a later intent cannot erase it.

    The publish callback runs after the rename lands, so the journal keeps
    it as a publication receipt apart from outputs ownership history.
    """
    _module_update_journal._record_update_journal_publication(
        project_path,
        path.relative_to(project_path).as_posix(),
        _journal_model._digest_bytes(content),
    )


def _finalize_dependencies(
    project_path: Path,
    state: Any,
    targets: list[_ModuleUpdateTarget],
    staging_root: Path,
) -> bool:
    """Write the set's dependency entries from the transaction staging root."""
    all_modules_options: dict[str, dict[str, Any] | None] = {
        module_name: (module_state.options if module_state else {})
        for module_name, module_state in state.modules.items()
    }
    synced = _module_embed._sync_module_dependencies(
        project_path,
        all_modules_options,
        on_prepare=lambda path, content: _record_dependency_intent(
            project_path, path, content
        ),
        on_publish=lambda path, content: _record_dependency_published(
            project_path, path, content
        ),
        stage_dir=staging_root / "dependencies",
        retry_command="quickscale update",
    )
    _record_update_outputs(project_path, state, targets)
    return synced


def _finalize_lockfile(project_path: Path, staging_root: Path) -> bool:
    """Prepare the isolated lockfile, record its image, and publish it."""
    refreshed, payload = _module_update_io._prepare_update_lockfile(project_path)
    if refreshed and payload is not None:
        _record_update_intent(project_path, "poetry.lock", payload)
        _module_update_io._publish_update_bytes(
            project_path, staging_root, "poetry.lock", payload
        )
    return refreshed


def _finalize_contract_adoption(
    project_path: Path,
    state: Any,
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool = False,
    seal_proven_modules: Iterable[str] = (),
) -> Any:
    """Record the managed/region/package/verified steps the finalize proved."""
    if confirm_contract_adoption:
        return apply_contract_adoption(
            state,
            project_path=project_path,
            mechanical_classes=(applied_mechanical_step_classes(project_path)),
        )
    return apply_automatic_contract_adoption(
        state,
        project_path,
        acknowledged=acknowledge_contract_vintage,
        seal_proven_modules=seal_proven_modules,
    )


def _reconcile_required_cutover_options(project_path: Path, state: Any) -> None:
    """Persist guard-admitted required-cutover options into applied state.

    The pre-pull guard lets an update proceed when desired/applied drift is
    only retiring options and supplying newly required ones. Wiring already
    renders from desired options; without this step the saved applied
    state would keep the pre-cutover values and drift would persist after
    the update. Only ``required_when`` options present in desired state are
    copied, mirroring the guard's allowance exactly.
    """
    config_path = project_path / "quickscale.yml"
    if not config_path.is_file():
        return
    try:
        from quickscale_core.contracts.resolvers import (
            load_module_manifest_with_fallback,
        )
        from quickscale_core.schema.config_schema import validate_config

        desired = validate_config(config_path.read_text())
    except Exception:  # noqa: BLE001 - guard already validated; keep prior state
        return
    for module_name, module_state in (state.modules or {}).items():
        desired_module = desired.modules.get(module_name)
        if desired_module is None:
            continue
        manifest = None
        try:
            manifest = load_module_manifest_with_fallback(module_name)
        except Exception:  # noqa: BLE001 - unknown modules keep prior options
            manifest = None
        if manifest is None:
            continue
        required = {
            name
            for name, option in manifest.get_all_options().items()
            if option.validation.get("required_when")
        }
        if not required:
            continue
        options = dict(module_state.options or {})
        desired_options = desired_module.options or {}
        changed = False
        for name in required:
            if name in desired_options and options.get(name) != desired_options[name]:
                options[name] = desired_options[name]
                changed = True
            elif (
                desired_options.get("enabled") is False
                and name not in desired_options
                and name in options
            ):
                # Disabled cutover: the obsolete required value is cleared
                # from applied state along with its desired removal.  A
                # host still present in desired state is retained, matching
                # what the pre-pull guard compared it against.
                options.pop(name)
                changed = True
        if changed:
            module_state.options = options


def _finalize_state(project_path: Path, state: Any, journal: _UpdateJournal) -> None:
    """Save the set's single state write with its exact intended image."""

    def _record_state_intent(published: bytes) -> None:
        _record_update_journal_state_intent(
            project_path, _journal_model._digest_bytes(published)
        )

    _project_state_manager.ProjectStateManager(project_path).save_state(
        state,
        intent=_record_state_intent,
        stage_tag=journal.transaction_id,
    )


def _finalize_commit_and_clear(
    project_path: Path,
    state: Any,
    targets: list[_ModuleUpdateTarget],
    journal: _UpdateJournal,
    *,
    transaction_id: str,
    adoption: Any,
    confirm_contract_adoption: bool,
) -> None:
    """Commit the set once and clear only through a proved terminal state."""
    committed = _module_update_io._commit_module_update_set(
        [target.name for target in targets],
        state.project.package,
        transaction_id=transaction_id,
    )
    if adoption is not None and (
        confirm_contract_adoption
        or not adoption.already_recorded
        or adoption.failed_checks
    ):
        report_contract_adoption(adoption)
    if committed:
        _module_update_journal._set_update_journal_phase(project_path, PHASE_COMMITTED)
        _module_update_journal_staging._clear_update_journal_when_proven(
            project_path, journal, just_committed=True
        )
    else:
        _module_update_journal_staging._clear_update_journal_when_proven(
            project_path, journal, no_op=True
        )


def _interrupted_update_reset_restore() -> str:
    """Return the manual sequence that returns tracked files to the baseline.

    The sequence preserves pre-existing ignored files such as ``.env``
    even when an attempt rewrote them, and removes only files the attempt
    itself created that the baseline commit lacks.
    """
    return (
        "git reset --mixed <pre_update_head> (the commit recorded in "
        ".quickscale/update-journal.yml), git restore --staged "
        "--worktree -- . to return every tracked file to that "
        "baseline, remove the journal, .quickscale/update-staging/ "
        "and any file the attempt itself created that the baseline "
        "commit lacks (preserve pre-existing ignored files such as "
        ".env, even if the attempt rewrote them)"
    )


def _without_generic_retry_imperatives(message: str) -> str:
    """Drop generic retry imperatives a refusal header carries.

    Recorded-evidence reports end with an instruction to restore every
    named target before retrying, and their outstanding-module block
    with one to complete every named step, then re-run with
    ``--confirm-contract-adoption``.  Under a pending update journal
    either retry-first instruction skips this gate's ordered recovery
    (the restore would edit the pulled module tree, which resume
    ownership refuses; the re-run would retry before the repairs the
    guidance names), so update refusals replace both imperatives
    while keeping the failed-target and outstanding-module details.
    """
    message = message.replace(
        "Restore every named target before retrying. A recorded "
        "step's check is re-verified on every contract check; "
        "--confirm-contract-adoption never records over a failing "
        "adopted check.",
        "A recorded step's check is re-verified on every contract "
        "check; --confirm-contract-adoption never records over a "
        "failing adopted check.",
    )
    return message.replace(
        "Complete every named step, then re-run with "
        "--confirm-contract-adoption; neither the recorded marker "
        "nor the scalar on its own records an installed module.",
        "Complete every named step in the recovery sequence below; "
        "neither the recorded marker nor the scalar on its own "
        "records an installed module.",
    )


def _transaction_seal_proofs(
    project_path: Path,
    state: Any,
    targets: list[_ModuleUpdateTarget],
    journal: _UpdateJournal,
) -> tuple[_SealedDeliveryProof, ...]:
    """Prove each update target eligible for an active sealed step once.

    The remote resolves through the update facade — the same selected
    source the seal preflight and subtree pulls used — never through a
    second constant binding that could drift from it. A target below
    every applicable minimum cannot earn sealed credit, and stays
    pending under the ordinary adoption checks.
    """
    if not isinstance(state, QuickScaleState):
        return ()
    steps = adoption_window_steps(load_declared_project_steps(), state)
    minimums: dict[str, tuple[int, ...]] = {}
    for step in steps:
        if step.step_class != "manual" or (module := sealed_step_module(step)) is None:
            continue
        minimum = parse_version_tuple(step.minimum)
        minimums[module] = min(minimums.get(module, minimum), minimum)
    remote = getattr(_facade(), "_MODULE_UPDATE_REMOTE", _MODULE_UPDATE_REMOTE)
    return tuple(
        _prove_sealed_delivery(project_path, target, journal, remote=remote)
        for target in targets
        if target.name in minimums
        and parse_version_tuple(target.version) >= minimums[target.name]
    )


def _finalize_refusal_guidance(
    error: _RecordedEvidenceError,
    proofs: tuple[_SealedDeliveryProof, ...],
    confirm_contract_adoption: bool = False,
    acknowledge_contract_vintage: bool = False,
) -> str:
    """Return the ordered recovery guidance for a recorded-evidence refusal."""
    reset_restore = _interrupted_update_reset_restore()
    tail = (
        "Editing tracked files while the journal is pending is "
        "refused by resume ownership, so a plain retry over an "
        "uncommitted fix refuses again."
    )
    manual_ack = (
        "(acknowledgement does not bypass the repaired lockstep "
        "refusal, but retains its bypass for other gaps the "
        "original run admitted)"
    )
    manual = (
        f"reconcile manually: {reset_restore}, commit the tracked "
        "fix, then re-run 'quickscale update' with the same options "
        f"as the refused run {manual_ack}. {tail}"
    )
    manual_no_retry = (
        f"reconcile manually: {reset_restore}, commit the tracked "
        f"fix {manual_ack}. {tail}"
    )
    host_pin_repair = (
        "repair the host pin in the tracked host files, outside "
        f"the pulled module tree, and commit that tracked fix {manual_ack}"
    )
    sealed = (
        "failures naming targets under modules/ belong to the sealed "
        "candidate: do not edit or commit the pulled module tree — "
        "publish a corrected sealed candidate upstream and re-seal "
        "it first (recreate the seal tag before publication; ship a "
        "new version after the candidate version has published, "
        "with the matching CLI)"
    )
    sealed_sentence = sealed[:1].upper() + sealed[1:]
    failures, recorded_reads = _partition_seal_read_failures(error.failures)
    module_failures = [
        failure
        for failure in failures
        if failure.path == "modules" or failure.path.startswith("modules/")
    ]
    unproven = [proof for proof in proofs if not proof.proven]
    divergent_unproven = [
        proof
        for proof in unproven
        if not proof.seal_unreadable and not proof.local_unreadable
    ]
    if recorded_reads and not failures and not divergent_unproven:
        return _unreadable_module_failure_guidance(
            (*unproven, *recorded_reads),
            tail,
            confirm_contract_adoption,
            acknowledge_contract_vintage,
        )
    retry_after_unproven = False
    same_transaction_resume = False
    if module_failures and len(module_failures) == len(failures):
        # Every failed target sits in a sealed module tree: a local
        # edit committed there is drift the next update refuses, so
        # recovery is a corrected candidate, never a tracked fix.
        if divergent_unproven:
            # The appended divergence resolution must land before
            # any retry: a corrected seal alone does not remove a
            # surviving local customization, so no retry is offered
            # until after that append.
            guidance = (
                f"To recover this interrupted update, {sealed}; then "
                f"reconcile manually: {reset_restore}. Until then "
                "the journal stays retained and blocks apply, deploy and "
                f"remove. {tail}"
            )
            retry_after_unproven = True
        elif unproven:
            # Every proof failure is unreadable evidence, not established
            # divergence: the module failures may be exactly what the
            # proof settles once the evidence can be read, so the
            # recovery is restoring the read and resuming, never a reset.
            guidance = _unreadable_module_failure_guidance(
                unproven, tail, confirm_contract_adoption, acknowledge_contract_vintage
            )
            same_transaction_resume = True
        else:
            guidance = (
                f"To recover this interrupted update, {sealed}; then "
                f"reconcile manually: {reset_restore}; then re-run "
                "'quickscale update' with the same options as the refused "
                "run once the corrected candidate is sealed. Until then "
                "the journal stays retained and blocks apply, deploy and "
                f"remove. {tail}"
            )
            if not error.lockstep_failures:
                guidance += (
                    " An acknowledged resume publishes the recorded set "
                    "with these gaps outstanding where acknowledgement "
                    "applies."
                )
    elif error.lockstep_failures:
        # Acknowledgement never bypasses a recorded lockstep refusal,
        # so offering it here would send the operator into the same
        # refusal; only the manual path recovers a lockstep gap.
        if module_failures:
            # Mixed refusal: one ordered recovery.  The lockstep
            # half is repaired in the tracked host files and the
            # module half only upstream, so no retry with the
            # refused run's options may be prescribed before both
            # repairs land; the fresh update is the first retry
            # the message offers, on the matching CLI only for a
            # new version published after the candidate.  When the
            # seal independently diverges, even that fresh retry
            # waits for the appended divergence resolution.
            guidance = (
                "To recover this interrupted update, reconcile "
                f"manually: {reset_restore}; {host_pin_repair}. "
                f"{tail} {sealed_sentence}."
            )
            if unproven:
                retry_after_unproven = True
            else:
                guidance += (
                    " Then start a fresh update once the host repair "
                    "and the corrected seal are ready: a same-version "
                    "candidate re-sealed before publication verifies "
                    "the corrected seal now, and only a new version "
                    "shipped after publication starts with the matching "
                    "CLI for the newly published candidate."
                )
        else:
            if unproven:
                # The appended seal-divergence resolution must land
                # before any retry: the manual retry alone would
                # re-pull the divergent tree and refuse again.
                guidance = (
                    "To recover this interrupted update, reconcile "
                    f"manually: {reset_restore}; {host_pin_repair}. {tail}"
                )
                retry_after_unproven = True
            else:
                guidance = f"To recover this interrupted update, {manual}"
    else:
        if unproven or recorded_reads:
            # An acknowledged resume would refuse on the unproven
            # seal proof below, so offering it here would loop; the
            # manual path plus the seal recovery text is the offer,
            # with no retry prescribed until the divergence resolves.
            guidance = f"To recover this interrupted update, {manual_no_retry}"
            retry_after_unproven = True
        else:
            guidance = (
                "To recover this interrupted update, either resume with "  # noqa: S608 - operator diagnostic text, not SQL
                "'quickscale update --acknowledge-contract-vintage' to "
                "publish the recorded module set with this gap outstanding "
                f"(status keeps naming it), or {manual}"
            )
        if module_failures:
            guidance += f" {sealed_sentence}."
    guidance += _seal_proof_appendix(
        (*proofs, *recorded_reads),
        retry_after_unproven,
        same_transaction_resume=same_transaction_resume,
        confirm_contract_adoption=confirm_contract_adoption,
        acknowledge_contract_vintage=acknowledge_contract_vintage,
    )
    return guidance


def _raise_unproven_seal_refusal(
    proofs: Iterable[_SealedDeliveryProof],
    confirm_contract_adoption: bool = False,
    acknowledge_contract_vintage: bool = False,
) -> None:
    """Refuse publication when a seal proof stayed unproven.

    A divergent sealed delivery stays pending on every posture (the
    acknowledgement bypass covers witness and package gaps, never
    delivery integrity); an unreadable seal instead refuses toward
    resuming the same transaction once the remote is readable.
    """
    divergent = [
        proof
        for proof in proofs
        if not proof.proven and not proof.seal_unreadable and not proof.local_unreadable
    ]
    seal_unreadable = [
        proof for proof in proofs if not proof.proven and proof.seal_unreadable
    ]
    local_unreadable = [
        proof for proof in proofs if not proof.proven and proof.local_unreadable
    ]
    if divergent:
        appendix = _fresh_transaction_seal_appendix(
            seal_unreadable,
            local_unreadable,
            confirm_contract_adoption,
            acknowledge_contract_vintage,
        )
        raise click.ClickException(
            "Cannot publish the updated module set: the sealed-delivery "
            "proof did not prove the final module tree. "
            f"Sealed-delivery proof: {_seal_divergence_details(divergent)}. "
            "Publish a corrected sealed candidate upstream and re-seal "
            "it (recreate the seal tag before publication; ship a new "
            "version after the candidate version has published, with "
            "the matching CLI), or move the local customization into "
            "project-owned code outside the module tree; do not edit "
            "the pulled tree in place. To recover this interrupted "
            "update, reconcile "
            f"manually: {_interrupted_update_reset_restore()}; then "
            "re-run 'quickscale update' with the same options. A "
            "corrected sealed candidate publishes only on that fresh "
            "transaction: a resume still targets the recorded set the "
            "journal names. The journal stays retained and blocks "
            "apply, deploy and remove until the set resumes or the "
            "operator reconciles manually." + appendix
        )
    if seal_unreadable or local_unreadable:
        raise click.ClickException(
            _unreadable_refusal_message(
                seal_unreadable,
                local_unreadable,
                confirm_contract_adoption,
                acknowledge_contract_vintage,
            )
        )


def _enforce_finalize_adoption_gate(
    project_path: Path,
    state: Any,
    *,
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool = False,
    seal_proofs: Iterable[_SealedDeliveryProof] = (),
) -> None:
    """Recheck applicable installed targets before the locked publication.

    Runs after dependency sync, lockfile publication and wiring
    regeneration, before adoption is recorded or ``state.yml``
    publishes: a pulled target that broke a recorded witness, lockstep
    or package proof refuses here, so the journal stays ``finishing``
    with completion unadvanced.  Tracked witness repairs cannot ride a
    resume (journal ownership refuses them), so the operator either
    resumes acknowledged with the gap outstanding or reconciles
    manually and restarts from a fresh recorded set.  Confirmation and
    plain runs stop on recorded evidence; acknowledgement keeps its
    bypass for content and package gaps but not recorded lockstep.
    Unrecorded gaps stay outstanding for the recorder to report.

    A module whose seal proof passed has its tree proven equal
    to the sealed candidate, so its adopted module-target failures
    settle here and do not refuse; host-action failures outside the
    proven module keep their refusal, and the proof records no token.
    The settlement holds only at this gate and the automatic recorder:
    apply, deploy and status keep verifying the declared witness until
    successors recast it. An unproven sealed delivery refuses publication even
    when legacy witnesses pass, naming the divergence; acknowledgement
    never publishes a divergent sealed delivery. A proof that could
    not read the seal evidence refuses toward resuming the same
    transaction once the remote is readable, never toward discarding
    a resumable transaction.
    """
    if not isinstance(state, QuickScaleState):
        return
    proofs = tuple(seal_proofs)
    proven_modules = frozenset(proof.module for proof in proofs if proof.proven)
    try:
        if acknowledge_contract_vintage and not confirm_contract_adoption:
            _enforce_recorded_adoption_content_for_state(
                state, project_path, lockstep_only=True
            )
        else:
            # Confirming runs report every blocking witness: the
            # confirmed recorder still requires the declared witness, so
            # filtering it here would hide a refusal the recorder then
            # raises without the other failures named.  The seal filter
            # applies only to the plain publication judgement.
            _enforce_recorded_adoption_content_for_state(
                state,
                project_path,
                check_module_mint=confirm_contract_adoption,
                seal_proven_modules=() if confirm_contract_adoption else proven_modules,
            )
    except _RecordedEvidenceError as error:
        raise click.ClickException(
            f"{_without_generic_retry_imperatives(error.message)}\n{_finalize_refusal_guidance(error, proofs, confirm_contract_adoption, acknowledge_contract_vintage)}"  # noqa: S608 - operator diagnostic text, not SQL
        ) from error
    _raise_unproven_seal_refusal(
        proofs, confirm_contract_adoption, acknowledge_contract_vintage
    )


def _finalize_update_set(
    project_path: Path,
    state: Any,
    targets: list[_ModuleUpdateTarget],
    *,
    confirm_contract_adoption: bool,
    acknowledge_contract_vintage: bool = False,
    transaction_id: str | None = None,
) -> _UpdateOutcome:
    """Write the set's state once, commit it once, and clear the journal."""
    journal = _module_update_journal._load_update_journal(project_path)
    if journal is None:
        raise _UpdateJournalError(
            "Cannot finalize the module set: .quickscale/update-journal.yml is "
            "missing. Reconcile the module set and retry."
        )
    transaction_id = transaction_id or journal.transaction_id
    _module_update_journal._set_update_journal_phase(project_path, PHASE_FINISHING)
    staging_root = _module_update_journal_staging._journal_staging_root(
        project_path, journal
    )
    staging_root.mkdir(parents=True, exist_ok=True)
    for target in targets:
        _apply_state_module_version(
            state,
            target.name,
            target.version,
            commit_sha=target.commit_sha,
            branch=target.branch,
        )

    if not _finalize_dependencies(project_path, state, targets, staging_root):
        return _UpdateOutcome(
            [],
            [target.name for target in targets],
            False,
            False,
            "Failed to sync dependency entries for the updated module set",
        )
    if not _finalize_lockfile(project_path, staging_root):
        return _UpdateOutcome([], [target.name for target in targets], True, False)
    _record_update_outputs(project_path, state, targets)
    if not _facade()._regenerate_update_wiring(project_path, state):
        return _UpdateOutcome([], [target.name for target in targets], False, True)
    _record_update_outputs(project_path, state, targets)
    # The seal proof runs on every posture: acknowledgement bypasses
    # witness and package gaps, but a divergent sealed delivery must not
    # publish under sealed provenance on any path.  Dependency sync may
    # have recorded pin intents after the journal snapshot this finalize
    # loaded, so the proof judges against the durable transaction record
    # reloaded here, not the stale copy.
    current_journal = (
        _module_update_journal._load_update_journal(project_path) or journal
    )
    seal_proofs = _transaction_seal_proofs(
        project_path, state, targets, current_journal
    )
    _enforce_finalize_adoption_gate(
        project_path,
        state,
        confirm_contract_adoption=confirm_contract_adoption,
        acknowledge_contract_vintage=acknowledge_contract_vintage,
        seal_proofs=seal_proofs,
    )

    try:
        adoption = _finalize_contract_adoption(
            project_path,
            state,
            confirm_contract_adoption,
            acknowledge_contract_vintage,
            seal_proven_modules=frozenset(
                proof.module for proof in seal_proofs if proof.proven
            ),
        )
    except _RecordedEvidenceError as error:
        raise click.ClickException(
            f"{_without_generic_retry_imperatives(error.message)}\n{_finalize_refusal_guidance(error, seal_proofs, confirm_contract_adoption, acknowledge_contract_vintage)}"  # noqa: S608 - operator diagnostic text, not SQL
        ) from error
    except click.ClickException as error:
        if not confirm_contract_adoption:
            raise
        # Fallback for a confirming-recorder refusal at publication:
        # its generic restore-the-target advice would patch the pulled
        # tree under a pending journal, which resume ownership
        # refuses.  The confirming gate filters no seal-proven
        # failure, so this wrapper settles nothing; it only drops that
        # imperative (the failed-target details stay) and routes the
        # refusal through the update's own recovery instead.
        message = _without_generic_retry_imperatives(error.format_message())
        raise click.ClickException(
            f"{message}\n"
            "To recover this interrupted update, do not edit the pulled "
            "module tree while the journal is pending. Either re-run "
            "plain 'quickscale update' without "
            "--confirm-contract-adoption, where the seal proof settles "
            "legacy module witnesses at finalization, or reconcile "
            f"manually: {_interrupted_update_reset_restore()}; publish "
            "a corrected sealed candidate upstream whose tree carries "
            "the declared witness and re-seal it (recreate the seal tag "
            "before publication; ship a new version after the candidate "
            "version has published, with the matching CLI), then re-run "
            "'quickscale update --confirm-contract-adoption' on the "
            "fresh transaction."
        ) from error
    _reconcile_required_cutover_options(project_path, state)
    _finalize_state(project_path, state, journal)
    _record_update_outputs(project_path, state, targets)
    _finalize_commit_and_clear(
        project_path,
        state,
        targets,
        journal,
        transaction_id=transaction_id,
        adoption=adoption,
        confirm_contract_adoption=confirm_contract_adoption,
    )
    return _UpdateOutcome([], [target.name for target in targets], False, False)
