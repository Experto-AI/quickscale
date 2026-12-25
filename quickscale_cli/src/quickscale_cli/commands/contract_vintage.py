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
    recorded_package_proof_failures as _recorded_package_proof_failures,
)
from quickscale_cli.commands._contract_vintage_enforce import (
    _recorded_step_failures as _recorded_step_failures_impl,
    enforce_contract_vintage as _enforce_contract_vintage_impl,
    enforce_shipped_contract_vintage as _enforce_shipped_contract_vintage_impl,
)
from quickscale_cli.commands._contract_vintage_recording import (
    _automatic_adoption as _automatic_adoption,
    _confirmed_adoption as _confirmed_adoption,
    _confirmed_recorded_ids as _confirmed_recorded_ids,
    _newly_confirmed_recorded_ids as _newly_confirmed_recorded_ids,
    _seal_excused_adopted_failures as _seal_excused_adopted_failures,
    _with_module_recovery as _with_module_recovery,
    module_mint_refusal as _module_mint_refusal_impl,
)
from quickscale_cli.commands._contract_vintage_reporting import _RecordedEvidenceError
from quickscale_cli.commands._sealed_proof_provider import _sealed_proof_provider
from quickscale_core.manifest import (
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
    contract_token_credit as contract_token_credit,
    credited_step_ids as credited_step_ids,
    shipped_declaration_vintage_entries as _shipped_declaration_vintage_entries,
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


def module_mint_refusal(
    state: QuickScaleState,
    project_path: Path,
    *,
    mechanical_classes: frozenset[str] | None = None,
) -> _RecordedEvidenceError | None:
    """Return the refusal when recorded witnesses block a module mint.

    The declaration steps and floor resolve through this facade's seams;
    the refusal itself lives in the recording leaf.
    """
    return _module_mint_refusal_impl(
        state,
        project_path,
        mechanical_classes=mechanical_classes,
        declared_steps=load_declared_project_steps(),
        direct_upgrade_floor=load_direct_upgrade_floor(),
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
    confirmed path ignores it: that excuse never unlocks a confirmation
    recording or a module mint through evidence that would otherwise
    fail, and the excuse mints no step by itself.  A ``sealed_module``
    check is different: its declared witness is the installed-proof
    provider both paths supply, so it passes or fails on that proof
    alone, with no text witness and no excuse.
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
            direct_upgrade_floor=load_direct_upgrade_floor(),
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
        direct_upgrade_floor=load_direct_upgrade_floor(),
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
        sealed_proof_provider=_sealed_proof_provider(project_path, state.modules),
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
