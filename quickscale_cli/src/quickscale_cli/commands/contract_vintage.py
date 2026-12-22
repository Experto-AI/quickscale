"""Shared project-contract vintage checks for CLI command boundaries.

The packaged ``quickscale_core`` declaration (the ``data/project_contract.yml``
index plus its ``data/contract_steps/<release>.yml`` release files) carries
generated-project contract changes once instead of copying adoption prose into
every module manifest.  The project-level steps and the remaining
module-specific vintages are enforced together here.

Every declared step carries an ``id`` and a release-keyed
``version_key``, and is satisfied while the project records either that
version key or its legacy id when the id is unique across the
declaration; adoption is the one mechanism.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import click

from quickscale_core.advisory_lock import (
    AdvisoryLock,
    AdvisoryLockContentionError,
)
from quickscale_core.contracts.adoption_checks import (
    ContentCheckResult,
    failed_content_checks,
    recorded_content_check_failures as _recorded_content_check_failures,
    recorded_package_proof_failures as _recorded_package_proof_failures,
    satisfied_package_step_ids as _satisfied_package_step_ids,
)
from quickscale_core.contracts._adoption_sealed import (
    without_sealed_delivery_failures as _without_sealed_delivery_failures,
)
from quickscale_core.contracts.adoption_verification import (
    confirmed_content_failures as _confirmed_failures,
)
from quickscale_cli.commands._contract_vintage_enforce import (
    _recorded_step_failures as _recorded_step_failures_impl,
    enforce_contract_vintage as _enforce_contract_vintage_impl,
    enforce_shipped_contract_vintage as _enforce_shipped_contract_vintage_impl,
)
from quickscale_cli.commands._contract_vintage_tokens import (
    adoption_version_keys as _adoption_version_keys,
    confirmed_target_contract as _confirmed_target_contract,
    module_vintage_minting_allowed as _module_vintage_minting_allowed,
    record_contract_version as _record_contract_version,
)
from quickscale_core.manifest import (
    MECHANICAL_CONTRACT_STEP_CLASSES,
    ContractVintage,
    ModuleManifest,
    ProjectContractStep,
)
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.state_schema import (
    QuickScaleState,
    StateVerificationError,
    build_state_payload,
)

from quickscale_cli.commands._contract_vintage_support import (
    ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION as ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION,
    CONFIRM_CONTRACT_ADOPTION_OPTION as CONFIRM_CONTRACT_ADOPTION_OPTION,
    ContractTokenCredit as ContractTokenCredit,
    _ContractAdoption as _ContractAdoption,
    _automatic_step_ids as _automatic_step_ids,
    _confirmed_selected_ids as _confirmed_selected_ids,
    _failure_lines as _failure_lines,
    _filter_automatic_steps as _filter_automatic_steps,
    _filter_mechanical_steps as _filter_mechanical_steps,
    _filter_satisfied_package_steps as _filter_satisfied_package_steps,
    _format_adopted_check_failures as _format_adopted_check_failures,
    _format_content_check_failures as _format_content_check_failures,
    _outstanding_module_lines as _outstanding_module_lines,
    _outstanding_modules as _outstanding_modules,
    _package_failure_outstanding as _package_failure_outstanding,
    _pending_module_recovery_lines as _pending_module_recovery_lines,
    _print_below_direct_upgrade_floor as _print_below_direct_upgrade_floor,
    _print_behind_steps as _print_behind_steps,
    _raise_adopted_check_failures as _raise_adopted_check_failures,
    _raise_recorded_manual_lockstep_failures as _raise_recorded_manual_lockstep_failures,
    _report_failed_checks as _report_failed_checks,
    _state_bytes as _state_bytes,
    _unadopted_manual_failures as _unadopted_manual_failures,
    _unrecorded_package_failures as _unrecorded_package_failures,
    active_adoption_step_ids as active_adoption_step_ids,
    active_contract_steps as active_contract_steps,
    adoption_window_steps as adoption_window_steps,
    automatic_recorded_ids as _automatic_recorded_ids,
    contract_completion_recorded as _contract_completion_recorded,
    contract_token_credit as contract_token_credit,
    credited_step_ids as credited_step_ids,
    module_ids_credited_by as _module_ids_credited_by,
    shipped_declaration_vintage_entries as _shipped_declaration_vintage_entries,
    state_with_resolved_adoption as _state_with_resolved_adoption,
    union_recorded_tokens as _union_recorded_tokens,
    uses_floor_completion_window as _uses_floor_completion_window,
    lock_absent_by_skip as lock_absent_by_skip,
    applied_mechanical_step_classes as applied_mechanical_step_classes,
    check_contract_vintage as check_contract_vintage,
    declared_adoption_step_ids as _declared_adoption_step_ids,
    declared_check_target_paths as declared_check_target_paths,
    declared_project_vintage as declared_project_vintage,
    direct_upgrade_floor_below as direct_upgrade_floor_below,
    load_declared_project_steps as load_declared_project_steps,
    load_direct_upgrade_floor as load_direct_upgrade_floor,
    pending_automatic_step_ids as pending_automatic_step_ids,
    pending_mechanical_step_ids as pending_mechanical_step_ids,
    pending_package_step_ids as pending_package_step_ids,
    load_shipped_contract_manifests as load_shipped_contract_manifests,
    report_contract_adoption as report_contract_adoption,
)


def declared_adoption_step_ids(module_names: Iterable[str] = ()) -> list[str]:
    """Every adoption step id the shipped declarations currently require."""
    return _declared_adoption_step_ids(
        module_names, steps=load_declared_project_steps()
    )


def _declared_and_active_steps(
    state: QuickScaleState,
) -> tuple[tuple[ProjectContractStep, ...], tuple[ProjectContractStep, ...]]:
    """Return the full declaration and its active steps for recorded checks."""
    declared = tuple(load_declared_project_steps())
    return declared, active_contract_steps(
        declared, state.project.project_contract, load_direct_upgrade_floor()
    )


def recorded_step_content_failures(
    state: QuickScaleState | None,
    project_path: Path,
) -> tuple[ContentCheckResult, ...]:
    """Return recorded manual steps whose declared check no longer verifies."""
    if state is None:
        return ()
    declared, active = _declared_and_active_steps(state)
    return _recorded_step_failures_impl(
        state,
        project_path,
        package_proof=False,
        steps=active,
        declaration_steps=declared,
        module_vintages=_shipped_declaration_vintage_entries(),
    )


def recorded_step_package_proof_failures(
    state: QuickScaleState | None,
    project_path: Path,
) -> tuple[ContentCheckResult, ...]:
    """Return recorded package steps whose effective pin proof no longer holds."""
    if state is None:
        return ()
    declared, active = _declared_and_active_steps(state)
    return _recorded_step_failures_impl(
        state,
        project_path,
        package_proof=True,
        steps=active,
        declaration_steps=declared,
        module_vintages=_shipped_declaration_vintage_entries(),
    )


def enforce_contract_vintage(
    state: QuickScaleState | None,
    manifests: Mapping[str, ModuleManifest] | None,
    *,
    operation: str,
    acknowledged: bool,
    requirements: Mapping[str, ContractVintage] | None = None,
    project_steps: Sequence[ProjectContractStep] | None = None,
    allow_mechanical_steps: bool = False,
    applied_mechanical_classes: frozenset[str] | None = None,
    confirming: bool = False,
    project_path: Path | None = None,
    writes_managed_files: bool = False,
    records_verified_steps: bool = False,
    pending_dependencies: Iterable[str] = (),
    direct_upgrade_floor: str | None = None,
    package_sync_pending: bool = False,
    check_recorded_package_proof: bool = False,
) -> None:
    """Refuse an operation when upgradable code outruns generated files.

    Steps and floor resolve through this facade's declaration seams;
    enforcement itself lives in the leaf implementation.
    """
    resolved_steps = (
        project_steps if project_steps is not None else load_declared_project_steps()
    )
    resolved_floor = direct_upgrade_floor
    if resolved_floor is None and project_steps is None:
        resolved_floor = load_direct_upgrade_floor()
    _enforce_contract_vintage_impl(
        state,
        manifests,
        operation=operation,
        acknowledged=acknowledged,
        requirements=requirements,
        project_steps=resolved_steps,
        allow_mechanical_steps=allow_mechanical_steps,
        applied_mechanical_classes=applied_mechanical_classes,
        confirming=confirming,
        project_path=project_path,
        writes_managed_files=writes_managed_files,
        records_verified_steps=records_verified_steps,
        pending_dependencies=pending_dependencies,
        direct_upgrade_floor=resolved_floor,
        package_sync_pending=package_sync_pending,
        check_recorded_package_proof=check_recorded_package_proof,
    )


def enforce_shipped_contract_vintage(
    state: QuickScaleState | None,
    module_names: Iterable[str],
    *,
    operation: str,
    acknowledged: bool,
    project_steps: Sequence[ProjectContractStep] | None = None,
    allow_mechanical_steps: bool = False,
    applied_mechanical_classes: frozenset[str] | None = None,
    confirming: bool = False,
    project_path: Path | None = None,
    writes_managed_files: bool = False,
    records_verified_steps: bool = False,
    pending_dependencies: Iterable[str] = (),
    direct_upgrade_floor: str | None = None,
    package_sync_pending: bool = False,
    check_recorded_package_proof: bool = False,
) -> None:
    """Enforce current shipped requirements for an existing project."""
    resolved_steps = (
        project_steps if project_steps is not None else load_declared_project_steps()
    )
    resolved_floor = direct_upgrade_floor
    if resolved_floor is None and project_steps is None:
        resolved_floor = load_direct_upgrade_floor()
    _enforce_shipped_contract_vintage_impl(
        state,
        module_names,
        operation=operation,
        acknowledged=acknowledged,
        project_steps=resolved_steps,
        allow_mechanical_steps=allow_mechanical_steps,
        applied_mechanical_classes=applied_mechanical_classes,
        confirming=confirming,
        project_path=project_path,
        writes_managed_files=writes_managed_files,
        records_verified_steps=records_verified_steps,
        pending_dependencies=pending_dependencies,
        direct_upgrade_floor=resolved_floor,
        package_sync_pending=package_sync_pending,
        check_recorded_package_proof=check_recorded_package_proof,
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
    mechanical_classes: frozenset[str] | None = None,
) -> str | None:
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
    full_steps = tuple(load_declared_project_steps())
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
    )
    package_failures = _recorded_package_proof_failures(
        steps, project_path, adopted_steps=credited_ids
    )
    complete = {step.id for step in steps} <= credited_ids | selected_ids and (
        not package_failures
    )
    if not complete:
        return None
    candidates = _outstanding_modules(credit, declaration_vintages, state.modules)
    if not candidates:
        return None
    target_contract = _confirmed_target_contract(
        state.project.project_contract, steps, complete
    )
    if not _module_vintage_minting_allowed(
        state,
        state.project.project_contract,
        target_contract,
        complete,
        load_direct_upgrade_floor(),
    ):
        return None
    failures = _recorded_content_check_failures(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=credited_ids,
    )
    if not failures:
        return None
    return "\n".join(
        [
            _format_adopted_check_failures(failures),
            *_outstanding_module_lines(candidates),
        ]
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
        steps, _state_with_resolved_adoption(state, credited_ids), project_path
    )
    seal_settled = _without_sealed_delivery_failures(
        adopted_failures, seal_proven_modules
    )
    seal_excused = not acknowledged and len(seal_settled) < len(adopted_failures)
    if seal_settled and not acknowledged:
        raise click.ClickException(
            _with_module_recovery(
                _format_adopted_check_failures(adopted_failures), credit, state
            )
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
) -> _ContractAdoption:
    """Record every step the project proves without a confirmation flag."""
    full_steps = tuple(steps)
    steps = adoption_window_steps(full_steps, state)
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
        steps, step_classes, automatic, package_ids, adopted_before, credited_ids
    )
    recorded_set = set(credited_ids) | set(recorded_ids)
    recorded_set -= {failure.step_id for failure in adopted_failures}
    package_failures, outstanding = _package_failure_outstanding(
        steps, project_path, recorded_set
    )
    failed_checks = (
        failed_checks
        + adopted_failures
        + package_failures
        + _unrecorded_package_failures(steps, project_path, recorded_set)
    )
    complete = not outstanding
    target_contract = _confirmed_target_contract(current, steps, complete)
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
            direct_upgrade_floor=load_direct_upgrade_floor(),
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
        for step_id in declared_adoption_step_ids(state.modules)
        if step_id not in project_ids
    ]
    return list(dict.fromkeys([*recorded_ids, *module_ids]))


def _confirmed_adoption(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    *,
    project_path: Path,
    mechanical_classes: frozenset[str] | None,
) -> _ContractAdoption:
    """Verify each manual target, then record only the steps that pass."""
    full_steps = tuple(steps)
    steps = adoption_window_steps(full_steps, state)
    adopted_before = list(state.project.adopted_contract_steps or ())
    current = state.project.project_contract
    declaration_vintages = _shipped_declaration_vintage_entries()
    credit = contract_token_credit(adopted_before, full_steps, declaration_vintages)
    credited_ids = credited_step_ids(steps, credit)
    project_step_ids = {step.id for step in steps}
    failed_checks, adopted_failures = _confirmed_failures(
        steps,
        _state_with_resolved_adoption(state, credited_ids),
        project_path,
    )
    if adopted_failures:
        raise click.ClickException(
            _with_module_recovery(
                _format_adopted_check_failures(adopted_failures), credit, state
            )
        )
    failed_step_ids = {failure.step_id for failure in failed_checks}

    applied_mechanical = (
        mechanical_classes
        if mechanical_classes is not None
        else MECHANICAL_CONTRACT_STEP_CLASSES
    )
    selected_ids = _confirmed_selected_ids(
        steps, failed_step_ids, applied_mechanical, project_path
    )
    # A broken recorded package proof blocks completion and module minting until repaired.
    package_failures = _recorded_package_proof_failures(
        steps, project_path, adopted_steps=credited_ids
    )
    failed_checks = failed_checks + package_failures
    failing_package_ids = {failure.step_id for failure in package_failures}
    complete = (
        project_step_ids <= credited_ids | selected_ids and not failing_package_ids
    )
    target_contract = _confirmed_target_contract(current, steps, complete)
    completion_recorded = _contract_completion_recorded(state, target_contract)
    include_module_vintages = _module_vintage_minting_allowed(
        state, current, target_contract, complete, load_direct_upgrade_floor()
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
        for step in steps
        if step.id not in recorded_set or step.id in failing_package_ids
    )
    advance_contract = (
        not completion_recorded
        and target_contract != current
        and not (_uses_floor_completion_window(state) and not complete)
    )
    refusal = module_mint_refusal(
        state, project_path, mechanical_classes=applied_mechanical
    )
    if refusal is not None:
        raise click.ClickException(refusal)
    scalar_changed = _record_contract_version(
        state,
        full_steps,
        adopted,
        direct_upgrade_floor=load_direct_upgrade_floor(),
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


def apply_contract_adoption(
    state: QuickScaleState | None,
    *,
    step_classes: frozenset[str] | None = None,
    project_path: Path | None = None,
    mechanical_classes: frozenset[str] | None = None,
    acknowledged: bool = False,
    seal_proven_modules: Iterable[str] = (),
) -> _ContractAdoption | None:
    """Apply the declared project vintage to in-memory state.

    With *step_classes*: the automatic path records proven steps and advances
    the vintage when complete.  Without: the explicit confirmation records
    only passing steps plus the mechanical steps this run wrote.
    *seal_proven_modules* names modules whose sealed delivery this run
    proved; on the automatic path alone it excuses the publication
    refusal for their adopted module-target failures, while the failures
    still subtract from the recorded set and block completion.  The
    confirmed path ignores it: a seal proof never unlocks a confirmation
    recording or a module mint through evidence that would otherwise
    fail, and the proof mints no step by itself.
    """
    if not isinstance(state, QuickScaleState):
        return None
    steps = load_declared_project_steps()
    if step_classes is not None:
        return _automatic_adoption(
            steps,
            state,
            project_path=project_path,
            step_classes=step_classes,
            acknowledged=acknowledged,
            seal_proven_modules=seal_proven_modules,
        )
    if project_path is None:
        raise click.ClickException(
            "Cannot record generated-project contract adoption without the "
            "project path used to verify each manual step."
        )
    return _confirmed_adoption(
        steps,
        state,
        project_path=project_path,
        mechanical_classes=mechanical_classes,
    )


def enforce_adoption_content(
    state: QuickScaleState | None,
    project_path: Path,
) -> None:
    """Refuse a plain apply whose deferred checks or package proof still fail.

    Runs after the deterministic write, before the destructive/remote phase.
    An absent recorded contract whose completion scalar covers the floor
    window checks only that window, matching enforcement and pending readers;
    read-only diagnostics keep the all-steps window.
    """
    if state is None:
        return
    full_steps = tuple(load_declared_project_steps())
    steps = adoption_window_steps(full_steps, state)
    credit = contract_token_credit(
        state.project.adopted_contract_steps,
        full_steps,
        _shipped_declaration_vintage_entries(),
    )
    adopted_steps = credited_step_ids(steps, credit)
    failures = failed_content_checks(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=adopted_steps,
        include_adopted_module_checks=True,
    )
    # A skipped-lock generation has no lock to adjudicate; status and
    # recording still report its proof as unsatisfied.
    has_lock = not lock_absent_by_skip(project_path)
    adopted_failures = tuple(
        failure for failure in failures if failure.step_id in adopted_steps
    ) + (
        _recorded_package_proof_failures(
            steps, project_path, adopted_steps=adopted_steps
        )
        if has_lock
        else ()
    )
    if adopted_failures:
        raise click.ClickException(
            _with_module_recovery(
                _format_adopted_check_failures(adopted_failures), credit, state
            )
        )
    if failures:
        raise click.ClickException(
            _with_module_recovery(
                _format_content_check_failures(failures), credit, state
            )
        )
    unrecorded_package_failures = (
        _unrecorded_package_failures(steps, project_path, adopted_steps)
        if has_lock
        else ()
    )
    if unrecorded_package_failures:
        raise click.ClickException(
            _with_module_recovery(
                _format_content_check_failures(unrecorded_package_failures),
                credit,
                state,
            )
        )


def record_contract_adoption(
    state: QuickScaleState | None,
    project_path: Path,
    *,
    step_classes: frozenset[str] | None = None,
    mechanical_classes: frozenset[str] | None = None,
    acknowledged: bool = False,
) -> str | None:
    """Record the declared project vintage from the automatic or flag path.

    See :func:`apply_contract_adoption` for the two paths; ``deploy`` passes
    an empty mechanical set because it rewrites no managed file or region.
    """
    if state is None:
        return None
    adoption = apply_contract_adoption(
        state,
        step_classes=step_classes,
        project_path=project_path,
        mechanical_classes=mechanical_classes,
        acknowledged=acknowledged,
    )
    if adoption is None:
        return None
    if adoption.already_recorded:
        return report_contract_adoption(adoption)

    try:
        ProjectStateManager(project_path).save_state(state)
    except Exception as error:
        raise click.ClickException(
            f"Unable to record the project contract adoption: {error}"
        ) from error
    return report_contract_adoption(adoption)


def apply_automatic_contract_adoption(
    state: QuickScaleState | None,
    project_path: Path,
    *,
    acknowledged: bool = False,
    seal_proven_modules: Iterable[str] = (),
) -> _ContractAdoption | None:
    """Apply every step this project proves without the confirmation flag.

    The project path is forwarded so a satisfying package-only pin and each
    verified manual target record on the same path.
    """
    return apply_contract_adoption(
        state,
        step_classes=applied_mechanical_step_classes(project_path),
        project_path=project_path,
        acknowledged=acknowledged,
        seal_proven_modules=seal_proven_modules,
    )


def record_automatic_contract_adoption(
    state: QuickScaleState | None,
    project_path: Path,
    *,
    acknowledged: bool = False,
) -> str | None:
    """Record the steps a plain apply/update proves without the flag."""
    return record_contract_adoption(
        state,
        project_path,
        step_classes=applied_mechanical_step_classes(project_path),
        acknowledged=acknowledged,
    )


@dataclass(frozen=True)
class ConfirmedAdoptionResult:
    """The adoption report and, when this invocation wrote it, the saved bytes."""

    report: str | None
    state: QuickScaleState | None
    written_state_bytes: bytes | None


def record_confirmed_adoption(
    project_path: Path,
    *,
    operation: str,
    lock: AdvisoryLock | None = None,
    expected_state_bytes: bytes | None = None,
    verify_state_bytes: bool = False,
    verify_project: Callable[[], None] | None = None,
    admitted: bool = False,
    admitted_state_bytes: bytes | None = None,
    legacy_config_bytes: bytes | None = None,
    legacy_hashes_bytes: bytes | None = None,
) -> ConfirmedAdoptionResult:
    """Reload current state under the advisory lock, then record adoption.

    A supplied *lock* stays caller-owned.  *verify_state_bytes* binds the
    admitted bytes to the load and save; *verify_project* runs last, just
    before state.yml is replaced.
    """
    held = lock
    expected_lock_path = Path(project_path) / ".quickscale" / "state.lock"
    if held is not None:
        if not held.is_held_locally:
            raise click.ClickException(
                "Cannot record the contract adoption: the supplied project lock "
                "is not held."
            )
        if held.project_path != Path(project_path):
            raise click.ClickException(
                "Cannot record the contract adoption: the supplied project lock "
                "was acquired for a different project."
            )
        if held.lock_path != expected_lock_path:
            raise click.ClickException(
                "Cannot record the contract adoption: the supplied lock is not "
                "this project's shared state lock."
            )
        if not held.verify_ownership():
            raise click.ClickException(
                "Cannot record the contract adoption: the project lock no longer "
                "owns the acquisition. Re-run the command after checking for a "
                "competing project operation."
            )
    acquired_here = held is None
    if held is None:
        held = AdvisoryLock(project_path, operation=operation)
        try:
            held.acquire()
        except AdvisoryLockContentionError as error:
            raise click.ClickException(
                f"Unable to acquire the project state lock to record the contract "
                f"adoption: {error}"
            ) from error
    try:
        if verify_state_bytes and _state_bytes(project_path) != expected_state_bytes:
            raise click.ClickException(
                "The project state changed before the contract adoption was "
                "recorded. Re-run the command so it records adoption on the "
                "admitted state."
            )
        if admitted:
            state = ProjectStateManager(project_path).load_state(
                admitted=True,
                state_bytes=admitted_state_bytes,
                legacy_config_bytes=legacy_config_bytes,
                legacy_hashes_bytes=legacy_hashes_bytes,
            )
        else:
            state = ProjectStateManager(project_path).load_state()
        if state is None:
            return ConfirmedAdoptionResult(None, None, None)
        adoption = apply_contract_adoption(
            state, project_path=project_path, mechanical_classes=frozenset()
        )
        if adoption is None:
            return ConfirmedAdoptionResult(None, state, None)
        if adoption.already_recorded:
            return ConfirmedAdoptionResult(
                report_contract_adoption(adoption), state, None
            )

        def _verify_publication_boundary() -> None:
            """Re-prove the admitted state and lock at the save boundary."""
            if (
                verify_state_bytes
                and _state_bytes(project_path) != expected_state_bytes
            ):
                raise click.ClickException(
                    "The project state changed before the contract adoption was "
                    "saved. Re-run the command so it records adoption on the "
                    "admitted state."
                )
            if not held.verify_ownership():
                raise click.ClickException(
                    "Cannot record the contract adoption: the project lock no longer "
                    "owns the acquisition. Re-run the command after checking for a "
                    "competing project operation."
                )
            if verify_project is not None:
                verify_project()

        try:
            published = ProjectStateManager(project_path).save_state(
                state,
                payload=build_state_payload(state),
                verify=_verify_publication_boundary,
            )
        except StateVerificationError as error:
            raise click.ClickException(str(error)) from error
        except Exception as error:
            raise click.ClickException(
                f"Unable to record the project contract adoption: {error}"
            ) from error
        # Report only after the save succeeds: a refused or failed write must
        # not print the recorded-success message.
        return ConfirmedAdoptionResult(
            report_contract_adoption(adoption), state, published
        )
    finally:
        if acquired_here:
            held.release()
