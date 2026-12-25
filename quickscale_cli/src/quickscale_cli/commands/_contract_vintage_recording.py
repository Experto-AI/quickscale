"""Adoption recording for generated-project contract vintages.

Leaf implementation of :mod:`quickscale_cli.commands.contract_vintage`:
the automatic and confirmed adoption passes and the module-mint refusal
live here, keeping the facade (enforcement dispatch and lock-bound
persistence) under the file-size limit without changing its import
surface.  The facade resolves the declaration steps and the
direct-upgrade floor through its own seams and passes them in, so both
patch points keep working exactly as before the split.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path


from quickscale_core.contracts._adoption_sealed import (
    without_sealed_delivery_failures as _without_sealed_delivery_failures,
)
from quickscale_core.contracts.adoption_checks import (
    ContentCheckResult,
    recorded_content_check_failures as _recorded_content_check_failures,
    recorded_package_proof_failures as _recorded_package_proof_failures,
    satisfied_package_step_ids as _satisfied_package_step_ids,
)
from quickscale_core.contracts.adoption_verification import (
    applicable_project_steps,
    confirmed_content_failures as _confirmed_failures,
)
from quickscale_core.manifest import (
    MECHANICAL_CONTRACT_STEP_CLASSES,
    ContractVintage,
    ProjectContractStep,
)
from quickscale_core.schema.state_schema import QuickScaleState

from quickscale_cli.commands._contract_vintage_reporting import (
    _ContractAdoption as _ContractAdoption,
    _RecordedEvidenceError,
    _format_adopted_check_failures as _format_adopted_check_failures,
    _outstanding_module_lines as _outstanding_module_lines,
)
from quickscale_cli.commands._contract_vintage_selection import (
    _automatic_step_ids as _automatic_step_ids,
    _confirmed_selected_ids as _confirmed_selected_ids,
    _outstanding_modules as _outstanding_modules,
    _pending_module_recovery_lines as _pending_module_recovery_lines,
    _unadopted_manual_failures as _unadopted_manual_failures,
)
from quickscale_cli.commands._contract_vintage_support import (
    declared_adoption_step_ids as _declared_adoption_step_ids,
    _package_failure_outstanding as _package_failure_outstanding,
    _raise_recorded_manual_lockstep_failures as _raise_recorded_manual_lockstep_failures,
    _unrecorded_package_failures as _unrecorded_package_failures,
    uses_floor_completion_window as _uses_floor_completion_window,
    adoption_window_steps,
)
from quickscale_cli.commands._sealed_proof_provider import _sealed_proof_provider
from quickscale_cli.commands._contract_vintage_tokens import (
    ContractTokenCredit,
    adoption_version_keys as _adoption_version_keys,
    automatic_recorded_ids as _automatic_recorded_ids,
    confirmed_target_contract as _confirmed_target_contract,
    contract_completion_recorded as _contract_completion_recorded,
    contract_token_credit,
    credited_step_ids,
    module_ids_credited_by as _module_ids_credited_by,
    module_vintage_minting_allowed as _module_vintage_minting_allowed,
    record_contract_version as _record_contract_version,
    shipped_declaration_vintage_entries as _shipped_declaration_vintage_entries,
    state_with_resolved_adoption as _state_with_resolved_adoption,
    union_recorded_tokens as _union_recorded_tokens,
)


def _newly_confirmed_recorded_ids(
    full_steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    selected_ids: set[str],
    include_module_vintages: bool,
    credit: ContractTokenCredit,
    declaration_vintages: Sequence[tuple[str, ContractVintage]],
    credited_ids: frozenset[str],
) -> list[str]:
    """Return confirmed candidate ids not already credited by recorded tokens."""
    candidate_ids = _confirmed_recorded_ids(
        full_steps, state, selected_ids, include_module_vintages
    )
    full_project_ids = {step.id for step in full_steps}
    module_ids = [
        step_id for step_id in candidate_ids if step_id not in full_project_ids
    ]
    credited_module_ids = _module_ids_credited_by(
        credit, declaration_vintages, state.modules, module_ids
    )
    already_credited = credited_ids | credited_module_ids
    return [step_id for step_id in candidate_ids if step_id not in already_credited]


def _with_module_recovery(
    message: str, credit: ContractTokenCredit, state: QuickScaleState
) -> str:
    """Return *message* plus recovery lines for uncredited installed modules."""
    return "\n".join([message, *_pending_module_recovery_lines(credit, state.modules)])


def module_mint_refusal(
    state: QuickScaleState,
    project_path: Path,
    *,
    mechanical_classes: frozenset[str] | None,
    declared_steps: Sequence[ProjectContractStep],
    direct_upgrade_floor: str | None,
) -> _RecordedEvidenceError | None:
    """Return the refusal when recorded witnesses block a module mint.

    This is the recorder's own mint eligibility: a completed
    confirmation (every applicable project step credited or verified
    on this run, no failing recorded package proof) whose minting the
    marker/scalar gate allows, with an uncredited installed module
    pending. Minting is a new write, so recorded project witnesses
    must currently verify before it, including host-only targets the
    confirmation check does not re-verify for adopted steps. Without
    current proof the module credit is refused with the failed
    targets and the module's declared recovery named, and no token
    or scalar advances. Returns ``None`` whenever this run would not
    mint, so partial confirmations and plain runs keep their paths.
    """
    full_steps = tuple(declared_steps)
    steps = adoption_window_steps(full_steps, state)
    if not steps:
        return None
    declaration_vintages = _shipped_declaration_vintage_entries()
    credit = contract_token_credit(
        state.project.adopted_contract_steps, full_steps, declaration_vintages
    )
    credited_ids = credited_step_ids(steps, credit)
    failed_checks, adopted_failures = _confirmed_failures(
        steps,
        _state_with_resolved_adoption(state, credited_ids),
        project_path,
        sealed_proof_provider=_sealed_proof_provider(project_path, state.modules),
    )
    if adopted_failures:
        return None
    applied_mechanical = (
        mechanical_classes
        if mechanical_classes is not None
        else MECHANICAL_CONTRACT_STEP_CLASSES
    )
    selected_ids = _confirmed_selected_ids(
        steps,
        {failure.step_id for failure in failed_checks},
        applied_mechanical,
        project_path,
        installed_modules=state.modules,
    )
    package_failures = _recorded_package_proof_failures(
        steps, project_path, adopted_steps=credited_ids
    )
    complete = {
        step.id for step in applicable_project_steps(steps, state.modules)
    } <= credited_ids | selected_ids and (not package_failures)
    if not complete:
        return None
    candidates = _outstanding_modules(credit, declaration_vintages, state.modules)
    if not candidates:
        return None
    target_contract = _confirmed_target_contract(
        state.project.project_contract,
        applicable_project_steps(steps, state.modules),
        complete,
    )
    if not _module_vintage_minting_allowed(
        state,
        state.project.project_contract,
        target_contract,
        complete,
        direct_upgrade_floor,
    ):
        return None
    failures = _recorded_content_check_failures(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=credited_ids,
        sealed_proof_provider=_sealed_proof_provider(project_path, state.modules),
    )
    if not failures:
        return None
    return _RecordedEvidenceError(
        "\n".join(
            [
                _format_adopted_check_failures(failures),
                *_outstanding_module_lines(candidates),
            ]
        ),
        failures=tuple(failures),
    )


def _seal_excused_adopted_failures(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    project_path: Path | None,
    credited_ids: frozenset[str],
    acknowledged: bool,
    seal_proven_modules: Iterable[str],
    credit: ContractTokenCredit,
) -> tuple[tuple[ContentCheckResult, ...], bool]:
    """Return adopted failures and whether a seal proof excused publication.

    A sealed-delivery proof excuses only this publication refusal.  The
    unfiltered failures still subtract from the recorded set, report as
    failed checks and block completion in the caller, so the proof
    advances no token through failing evidence; when the exception was
    actually used, the caller skips its scalar write entirely.  Only a
    non-acknowledged publication depends on the exception:
    acknowledgement bypasses the refusal on its own, so an acknowledged
    run keeps its ordinary scalar derivation (its delivery integrity is
    already enforced by the seal proof).
    """
    if project_path is None:
        return (), False
    _, adopted_failures = _confirmed_failures(
        steps,
        _state_with_resolved_adoption(state, credited_ids),
        project_path,
        sealed_proof_provider=_sealed_proof_provider(project_path, state.modules),
    )
    seal_settled = _without_sealed_delivery_failures(
        adopted_failures, seal_proven_modules, steps=steps
    )
    seal_excused = not acknowledged and len(seal_settled) < len(adopted_failures)
    if seal_settled and not acknowledged:
        raise _RecordedEvidenceError(
            _with_module_recovery(
                _format_adopted_check_failures(adopted_failures), credit, state
            ),
            failures=seal_settled,
        )
    return adopted_failures, seal_excused


def _automatic_adoption(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    *,
    project_path: Path | None,
    step_classes: frozenset[str],
    acknowledged: bool = False,
    seal_proven_modules: Iterable[str] = (),
    direct_upgrade_floor: str | None,
) -> _ContractAdoption:
    """Record every step the project proves without a confirmation flag."""
    full_steps = tuple(steps)
    steps = adoption_window_steps(full_steps, state)
    applicable_steps = applicable_project_steps(steps, state.modules)
    adopted_before = list(state.project.adopted_contract_steps or ())
    current = state.project.project_contract
    declaration_vintages = _shipped_declaration_vintage_entries()
    credit = contract_token_credit(
        adopted_before,
        full_steps,
        declaration_vintages,
    )
    credited_ids = credited_step_ids(steps, credit)
    adopted_failures, seal_excused = _seal_excused_adopted_failures(
        steps,
        state,
        project_path,
        credited_ids,
        acknowledged,
        seal_proven_modules,
        credit,
    )
    automatic = (
        _automatic_step_ids(
            steps,
            state,
            project_path,
            # Recording claims the tree after the deterministic write.
            writes_managed_files=False,
            credit=credit,
        )
        if project_path is not None
        else frozenset()
    )
    package_ids = (
        set(_satisfied_package_step_ids(steps, project_path))
        if project_path is not None
        else set()
    )
    failed_checks = (
        _unadopted_manual_failures(steps, state, project_path, credit=credit)
        if project_path is not None
        else ()
    )
    recorded_ids, adopted = _automatic_recorded_ids(
        applicable_steps,
        step_classes,
        automatic,
        package_ids,
        adopted_before,
        credited_ids,
    )
    recorded_set = set(credited_ids) | set(recorded_ids)
    recorded_set -= {failure.step_id for failure in adopted_failures}
    package_failures, outstanding = _package_failure_outstanding(
        applicable_steps, project_path, recorded_set
    )
    failed_checks = (
        failed_checks
        + adopted_failures
        + package_failures
        + _unrecorded_package_failures(steps, project_path, recorded_set)
    )
    complete = not outstanding
    target_contract = _confirmed_target_contract(current, applicable_steps, complete)
    if project_path is not None:
        _raise_recorded_manual_lockstep_failures(
            steps, state, project_path, recorded_set, credit
        )
    completion_recorded = _contract_completion_recorded(state, target_contract)
    advance_contract = (
        not completion_recorded
        and target_contract != current
        and not (_uses_floor_completion_window(state) and not complete)
    )
    # When publication depended on the seal exception, the stored scalar
    # stays unchanged: deriving even an earlier complete release here
    # would advance completion through evidence that still fails.
    if seal_excused:
        scalar_changed = False
    else:
        scalar_changed = _record_contract_version(
            state,
            full_steps,
            adopted,
            direct_upgrade_floor=direct_upgrade_floor,
            failed_step_ids={
                failure.step_id for failure in (*package_failures, *adopted_failures)
            },
            unresolved_step_ids={failure.step_id for failure in failed_checks},
        )
    already_recorded = not recorded_ids and not advance_contract and not scalar_changed
    adoption = _ContractAdoption(
        target_contract=target_contract,
        adopted_steps=tuple(adopted),
        recorded_steps=tuple(recorded_ids),
        already_recorded=already_recorded,
        automatic=True,
        outstanding_steps=outstanding,
        outstanding_modules=_outstanding_modules(
            credit, declaration_vintages, state.modules
        ),
        failed_checks=failed_checks,
        marker_changed=advance_contract,
        scalar_changed=scalar_changed,
    )
    if adopted != adopted_before:
        state.project.adopted_contract_steps = adopted
    if advance_contract:
        state.project.project_contract = target_contract
    return adoption


def _confirmed_recorded_ids(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    selected_ids: set[str],
    include_module_vintages: bool,
) -> list[str]:
    """Return the selected ids to record plus module vintages when included.

    A completed active set includes the module vintage ids once allowed,
    whose proof is the record itself; retired pre-floor ids stay recorded
    only through the caller's union, never newly minted.
    """
    recorded_ids = [step.id for step in steps if step.id in selected_ids]
    if not include_module_vintages:
        return recorded_ids
    project_ids = {step.id for step in steps}
    module_ids = [
        step_id
        for step_id in _declared_adoption_step_ids(state.modules, steps=steps)
        if step_id not in project_ids
    ]
    return list(dict.fromkeys([*recorded_ids, *module_ids]))


def _confirmed_adoption(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    *,
    project_path: Path,
    mechanical_classes: frozenset[str] | None,
    direct_upgrade_floor: str | None,
) -> _ContractAdoption:
    """Verify each manual target, then record only the steps that pass."""
    full_steps = tuple(steps)
    steps = adoption_window_steps(full_steps, state)
    applicable_steps = applicable_project_steps(steps, state.modules)
    adopted_before = list(state.project.adopted_contract_steps or ())
    current = state.project.project_contract
    declaration_vintages = _shipped_declaration_vintage_entries()
    credit = contract_token_credit(adopted_before, full_steps, declaration_vintages)
    credited_ids = credited_step_ids(steps, credit)
    failed_checks, adopted_failures = _confirmed_failures(
        steps,
        _state_with_resolved_adoption(state, credited_ids),
        project_path,
        sealed_proof_provider=_sealed_proof_provider(project_path, state.modules),
    )
    if adopted_failures:
        raise _RecordedEvidenceError(
            _with_module_recovery(
                _format_adopted_check_failures(adopted_failures), credit, state
            ),
            failures=tuple(adopted_failures),
        )
    failed_step_ids = {failure.step_id for failure in failed_checks}

    applied_mechanical = (
        mechanical_classes
        if mechanical_classes is not None
        else MECHANICAL_CONTRACT_STEP_CLASSES
    )
    selected_ids = _confirmed_selected_ids(
        steps,
        failed_step_ids,
        applied_mechanical,
        project_path,
        installed_modules=state.modules,
    )
    # A broken recorded package proof blocks completion and module minting until repaired.
    package_failures = _recorded_package_proof_failures(
        steps, project_path, adopted_steps=credited_ids
    )
    failed_checks = failed_checks + package_failures
    failing_package_ids = {failure.step_id for failure in package_failures}
    applicable_ids = {step.id for step in applicable_steps}
    complete = applicable_ids <= credited_ids | selected_ids and not failing_package_ids
    target_contract = _confirmed_target_contract(current, applicable_steps, complete)
    completion_recorded = _contract_completion_recorded(state, target_contract)
    include_module_vintages = _module_vintage_minting_allowed(
        state, current, target_contract, complete, direct_upgrade_floor
    )
    recorded_ids = _newly_confirmed_recorded_ids(
        full_steps,
        state,
        selected_ids,
        include_module_vintages,
        credit,
        declaration_vintages,
        credited_ids,
    )
    # Union keeps previously recorded ids an older CLI does not declare.
    recorded_tokens = _adoption_version_keys(
        recorded_ids, full_steps, declaration_vintages
    )
    adopted = _union_recorded_tokens(adopted_before, recorded_tokens)
    recorded_set = set(credited_ids) | set(recorded_ids)
    _raise_recorded_manual_lockstep_failures(
        steps, state, project_path, recorded_set, credit
    )
    outstanding = tuple(
        step.id
        for step in applicable_steps
        if step.id not in recorded_set or step.id in failing_package_ids
    )
    advance_contract = (
        not completion_recorded
        and target_contract != current
        and not (_uses_floor_completion_window(state) and not complete)
    )
    refusal = module_mint_refusal(
        state,
        project_path,
        mechanical_classes=applied_mechanical,
        declared_steps=full_steps,
        direct_upgrade_floor=direct_upgrade_floor,
    )
    if refusal is not None:
        raise refusal
    scalar_changed = _record_contract_version(
        state,
        full_steps,
        adopted,
        direct_upgrade_floor=direct_upgrade_floor,
        failed_step_ids=failing_package_ids,
        unresolved_step_ids={failure.step_id for failure in failed_checks},
    )
    already_recorded = not recorded_ids and not advance_contract and not scalar_changed
    if adopted != adopted_before:
        state.project.adopted_contract_steps = adopted
    if advance_contract:
        state.project.project_contract = target_contract
    return _ContractAdoption(
        target_contract=target_contract,
        adopted_steps=tuple(adopted),
        recorded_steps=tuple(recorded_ids),
        already_recorded=already_recorded,
        automatic=False,
        outstanding_steps=outstanding,
        outstanding_modules=_outstanding_modules(
            credit, declaration_vintages, state.modules, recorded_ids
        ),
        failed_checks=failed_checks,
        marker_changed=advance_contract,
        scalar_changed=scalar_changed,
    )
