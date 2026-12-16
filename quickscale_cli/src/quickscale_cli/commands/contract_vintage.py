"""Shared project-contract vintage checks for CLI command boundaries.

The packaged ``quickscale_core`` declaration (``data/project_contract.yml``)
carries generated-project contract changes once instead of copying adoption
prose into every module manifest.  The project-level steps and the remaining
module-specific vintages are enforced together here.

Every declared step carries an ``id`` — the loader refuses a
``contract_vintage`` without one — and is satisfied only while the project
records that id in ``adopted_contract_steps``; adoption is the one mechanism.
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
    CHECK_FAILED,
    ContentCheckResult,
    failed_content_checks,
    package_proof_problems_by_id,
    recorded_package_proof_failures as _recorded_package_proof_failures,
    satisfied_package_step_ids as _satisfied_package_step_ids,
)
from quickscale_core.contracts.adoption_verification import (
    confirmed_content_failures as _confirmed_failures,
    recorded_lockstep_failures as _recorded_lockstep_failures,
)
from quickscale_cli.commands._contract_vintage_enforce import (
    _recorded_step_failures as _recorded_step_failures_impl,
    enforce_contract_vintage as _enforce_contract_vintage_impl,
    enforce_shipped_contract_vintage as _enforce_shipped_contract_vintage_impl,
)
from quickscale_core.manifest import (
    MECHANICAL_CONTRACT_STEP_CLASSES,
    ContractVintage,
    ModuleManifest,
    ProjectContractStep,
    parse_version_tuple,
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
    _ContractAdoption as _ContractAdoption,
    _automatic_step_ids as _automatic_step_ids,
    _confirmed_selected_ids as _confirmed_selected_ids,
    _failure_lines as _failure_lines,
    _filter_automatic_steps as _filter_automatic_steps,
    _filter_mechanical_steps as _filter_mechanical_steps,
    _filter_satisfied_package_steps as _filter_satisfied_package_steps,
    _format_adopted_check_failures as _format_adopted_check_failures,
    _format_content_check_failures as _format_content_check_failures,
    _print_below_direct_upgrade_floor as _print_below_direct_upgrade_floor,
    _print_behind_steps as _print_behind_steps,
    _raise_adopted_check_failures as _raise_adopted_check_failures,
    _report_failed_checks as _report_failed_checks,
    _unadopted_manual_failures as _unadopted_manual_failures,
    active_adoption_step_ids as active_adoption_step_ids,
    active_contract_steps as active_contract_steps,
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
from quickscale_core.utils.regular_file import (
    ProjectInputError as ProjectInputError,
    read_regular_bytes as read_regular_bytes,
)


def declared_adoption_step_ids(module_names: Iterable[str] = ()) -> list[str]:
    """Every adoption step id the shipped declarations currently require."""
    return _declared_adoption_step_ids(
        module_names, steps=load_declared_project_steps()
    )


def _active_recorded_steps(state: QuickScaleState) -> tuple[ProjectContractStep, ...]:
    """Return the active steps for recorded-failure reports, via facade seams."""
    return active_contract_steps(
        load_declared_project_steps(),
        state.project.project_contract,
        load_direct_upgrade_floor(),
    )


def recorded_step_content_failures(
    state: QuickScaleState | None,
    project_path: Path,
) -> tuple[ContentCheckResult, ...]:
    """Return recorded manual steps whose declared check no longer verifies."""
    if state is None:
        return ()
    return _recorded_step_failures_impl(
        state,
        project_path,
        package_proof=False,
        steps=_active_recorded_steps(state),
    )


def recorded_step_package_proof_failures(
    state: QuickScaleState | None,
    project_path: Path,
) -> tuple[ContentCheckResult, ...]:
    """Return recorded package steps whose effective pin proof no longer holds."""
    if state is None:
        return ()
    return _recorded_step_failures_impl(
        state,
        project_path,
        package_proof=True,
        steps=_active_recorded_steps(state),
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


def _unrecorded_package_failures(
    steps: Sequence[ProjectContractStep],
    project_path: Path | None,
    adopted: Iterable[str],
) -> tuple[ContentCheckResult, ...]:
    """Return unrecorded package steps' proof problems as failures to report."""
    if project_path is None:
        return ()
    adopted_set = set(adopted)
    unrecorded = [
        step
        for step in steps
        if step.step_class == "package" and step.id not in adopted_set
    ]
    return tuple(
        ContentCheckResult(
            step_id=step_id,
            path="poetry.lock",
            outcome=CHECK_FAILED,
            reason="; ".join(problems),
        )
        for step_id, problems in package_proof_problems_by_id(
            unrecorded, project_path
        ).items()
    )


def _raise_recorded_manual_lockstep_failures(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    project_path: Path,
    adopted_steps: Iterable[str],
) -> None:
    """Refuse recording when an adopted manual lockstep proof no longer verifies."""
    failures = _recorded_lockstep_failures(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=adopted_steps,
    )
    if failures:
        raise click.ClickException(_format_adopted_check_failures(failures))


def _automatic_recorded_ids(
    steps: Sequence[ProjectContractStep],
    step_classes: frozenset[str],
    automatic: frozenset[str],
    package_ids: set[str],
    adopted_before: list[str],
) -> tuple[list[str], list[str]]:
    """Return the ids an automatic run records and the resulting adopted list."""
    recorded_ids = [
        step.id
        for step in steps
        if step.step_class in step_classes
        or step.step_class == "informational"
        or step.id in automatic
        or step.id in package_ids
    ]
    return recorded_ids, list(dict.fromkeys([*adopted_before, *recorded_ids]))


def _package_failure_outstanding(
    steps: Sequence[ProjectContractStep],
    project_path: Path | None,
    adopted: Iterable[str],
) -> tuple[tuple[ContentCheckResult, ...], tuple[str, ...]]:
    """Return recorded package-proof failures and the resulting outstanding ids."""
    adopted_set = set(adopted)
    if project_path is None:
        failures: tuple[ContentCheckResult, ...] = ()
    else:
        failures = _recorded_package_proof_failures(
            steps, project_path, adopted_steps=adopted_set
        )
    failing_ids = {failure.step_id for failure in failures}
    outstanding = tuple(
        step.id
        for step in steps
        if step.id not in adopted_set or step.id in failing_ids
    )
    return failures, outstanding


def _automatic_adoption(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    *,
    project_path: Path | None,
    step_classes: frozenset[str],
) -> _ContractAdoption:
    """Record every step the project proves without a confirmation flag."""
    full_steps = tuple(steps)
    steps = active_contract_steps(
        full_steps, state.project.project_contract, load_direct_upgrade_floor()
    )
    adopted_before = list(state.project.adopted_contract_steps or ())
    adopted_set = set(adopted_before)
    current = state.project.project_contract
    automatic = (
        _automatic_step_ids(
            steps,
            state,
            project_path,
            # Recording is a claim about the tree as it is now: a check the
            # preflight deferred to a write is not proof until that write has
            # happened.  The recorder runs after the deterministic write, so
            # strict verification sees the final content.
            writes_managed_files=False,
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
        _unadopted_manual_failures(steps, state, project_path)
        if project_path is not None
        else ()
    )
    recorded_ids, adopted = _automatic_recorded_ids(
        steps, step_classes, automatic, package_ids, adopted_before
    )
    package_failures, outstanding = _package_failure_outstanding(
        steps, project_path, adopted
    )
    failed_checks = (
        failed_checks
        + package_failures
        + _unrecorded_package_failures(steps, project_path, adopted)
    )
    newly_recorded = tuple(
        step_id for step_id in recorded_ids if step_id not in adopted_set
    )
    target_contract = _confirmed_target_contract(current, steps, not outstanding)
    if project_path is not None:
        _raise_recorded_manual_lockstep_failures(steps, state, project_path, adopted)
    adoption = _ContractAdoption(
        target_contract=target_contract,
        adopted_steps=tuple(adopted),
        recorded_steps=newly_recorded,
        already_recorded=not newly_recorded and target_contract == current,
        automatic=True,
        outstanding_steps=outstanding,
        failed_checks=failed_checks,
    )
    if adopted != adopted_before:
        state.project.adopted_contract_steps = adopted
    if target_contract != current:
        state.project.project_contract = target_contract
    return adoption


def _confirmed_recorded_ids(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    selected_ids: set[str],
    complete: bool,
) -> list[str]:
    """Return the selected ids to record plus the module vintages when complete.

    A completed active set adds the module vintage ids, whose proof is
    the step record itself; retired pre-floor ids are never minted by
    completion — an id recorded before retirement stays recorded
    through the caller's union with the previously adopted set.
    """
    recorded_ids = [step.id for step in steps if step.id in selected_ids]
    if not complete:
        return recorded_ids
    project_ids = {step.id for step in steps}
    module_ids = [
        step_id
        for step_id in declared_adoption_step_ids(state.modules)
        if step_id not in project_ids
    ]
    return list(dict.fromkeys([*recorded_ids, *module_ids]))


def _confirmed_target_contract(
    current: str | None,
    steps: Sequence[ProjectContractStep],
    complete: bool,
) -> str | None:
    """Return the vintage to record, never moving a newer one backwards."""
    if not steps or not complete:
        return current
    recorded = declared_project_vintage(steps)
    if current is not None and parse_version_tuple(current) > parse_version_tuple(
        recorded
    ):
        return current
    return recorded


def _confirmed_adoption(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    *,
    project_path: Path,
    mechanical_classes: frozenset[str] | None,
) -> _ContractAdoption:
    """Verify each manual target, then record only the steps that pass.

    An unadopted manual step whose check fails stays unrecorded and is
    reported; the confirmation proceeds for this invocation but never records
    an unverified claim.  An adopted module-scoped safety check is still
    re-verified and refuses the confirmation.
    """
    full_steps = tuple(steps)
    steps = active_contract_steps(
        full_steps, state.project.project_contract, load_direct_upgrade_floor()
    )
    adopted_before = list(state.project.adopted_contract_steps or ())
    adopted_set = set(adopted_before)
    current = state.project.project_contract
    project_step_ids = {step.id for step in steps}
    failed_checks, adopted_failures = _confirmed_failures(steps, state, project_path)
    if adopted_failures:
        raise click.ClickException(_format_adopted_check_failures(adopted_failures))
    failed_step_ids = {failure.step_id for failure in failed_checks}

    applied_mechanical = (
        mechanical_classes
        if mechanical_classes is not None
        else MECHANICAL_CONTRACT_STEP_CLASSES
    )
    selected_ids = _confirmed_selected_ids(
        steps, failed_step_ids, applied_mechanical, project_path
    )
    # Current completion is decided before module vintage ids are minted:
    # a recorded package step whose proof broke blocks completion, so the
    # confirmation neither advances nor mints module ids until it is repaired.
    package_failures = _recorded_package_proof_failures(
        steps, project_path, adopted_steps=adopted_before
    )
    failed_checks = failed_checks + package_failures
    failing_package_ids = {failure.step_id for failure in package_failures}
    complete = (
        project_step_ids <= adopted_set | selected_ids and not failing_package_ids
    )
    recorded_ids = _confirmed_recorded_ids(full_steps, state, selected_ids, complete)
    newly_recorded = tuple(
        step_id for step_id in recorded_ids if step_id not in adopted_set
    )
    # Union with the previously recorded ids: an older CLI confirming a newer
    # project's state must not discard ids it does not declare.
    adopted = list(dict.fromkeys([*adopted_before, *recorded_ids]))
    target_contract = _confirmed_target_contract(current, steps, complete)
    _raise_recorded_manual_lockstep_failures(steps, state, project_path, adopted)
    outstanding = tuple(
        step.id
        for step in steps
        if step.id not in set(adopted) or step.id in failing_package_ids
    )
    if adopted != adopted_before:
        state.project.adopted_contract_steps = adopted
    if target_contract != current:
        state.project.project_contract = target_contract
    return _ContractAdoption(
        target_contract=target_contract,
        adopted_steps=tuple(adopted),
        recorded_steps=newly_recorded,
        already_recorded=not newly_recorded and target_contract == current,
        automatic=False,
        outstanding_steps=outstanding,
        failed_checks=failed_checks,
    )


def apply_contract_adoption(
    state: QuickScaleState | None,
    *,
    step_classes: frozenset[str] | None = None,
    project_path: Path | None = None,
    mechanical_classes: frozenset[str] | None = None,
) -> _ContractAdoption | None:
    """Apply the declared project vintage to in-memory state.

    With *step_classes*: the automatic path (records proven steps, advances
    the vintage when complete).  Without: the explicit confirmation (records
    only passing steps plus the mechanical steps this run wrote).  Callers
    that own the save report via :func:`report_contract_adoption`.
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
    """
    if state is None:
        return
    steps = active_contract_steps(
        load_declared_project_steps(),
        state.project.project_contract,
        load_direct_upgrade_floor(),
    )
    failures = failed_content_checks(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=state.project.adopted_contract_steps or (),
        include_adopted_module_checks=True,
    )
    adopted_steps = set(state.project.adopted_contract_steps or ())
    adopted_failures = tuple(
        failure for failure in failures if failure.step_id in adopted_steps
    ) + _recorded_package_proof_failures(
        steps, project_path, adopted_steps=adopted_steps
    )
    if adopted_failures:
        raise click.ClickException(_format_adopted_check_failures(adopted_failures))
    if failures:
        raise click.ClickException(_format_content_check_failures(failures))
    unrecorded_package_failures = _unrecorded_package_failures(
        steps, project_path, adopted_steps
    )
    if unrecorded_package_failures:
        raise click.ClickException(
            _format_content_check_failures(unrecorded_package_failures)
        )


def record_contract_adoption(
    state: QuickScaleState | None,
    project_path: Path,
    *,
    step_classes: frozenset[str] | None = None,
    mechanical_classes: frozenset[str] | None = None,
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
) -> _ContractAdoption | None:
    """Apply every step this project proves without the confirmation flag.

    The project path is forwarded so a satisfying package-only pin and each
    verified manual target record on the same path.
    """
    return apply_contract_adoption(
        state,
        step_classes=applied_mechanical_step_classes(project_path),
        project_path=project_path,
    )


def record_automatic_contract_adoption(
    state: QuickScaleState | None,
    project_path: Path,
) -> str | None:
    """Record the steps a plain apply/update proves without the flag."""
    return record_contract_adoption(
        state,
        project_path,
        step_classes=applied_mechanical_step_classes(project_path),
    )


def _state_bytes(project_path: Path) -> bytes | None:
    """Return the raw state file bytes, or ``None`` when the file is absent."""
    try:
        return read_regular_bytes(Path(project_path) / ".quickscale" / "state.yml")
    except ProjectInputError as error:
        raise click.ClickException(
            f"Unable to read .quickscale/state.yml: {error}"
        ) from error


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

    Re-reading under the lock prevents overwriting a concurrent locked
    change.  A supplied *lock* stays caller-owned; without one this
    function acquires its own.  With *verify_state_bytes* the admitted
    bytes bind the load and the save, and the result reports the bytes
    this invocation wrote.  With *admitted*, state is parsed from the
    caller's admitted bytes.  The save boundary re-proves lock ownership,
    and *verify_project* runs last, just before state.yml is replaced.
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
