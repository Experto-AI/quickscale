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
from typing import cast

import click

from quickscale_core.advisory_lock import (
    AdvisoryLock,
    AdvisoryLockContentionError,
)
from quickscale_core.contracts.adoption_checks import (
    ContentCheckResult,
    failed_content_checks,
    recorded_content_check_failures as _recorded_content_check_failures,
    satisfied_package_step_ids as _satisfied_package_step_ids,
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
    _confirmed_failures as _confirmed_failures,
    _confirmed_selected_ids as _confirmed_selected_ids,
    _raise_recorded_lockstep_failures as _raise_recorded_lockstep_failures,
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


def recorded_step_content_failures(
    state: QuickScaleState | None,
    project_path: Path,
) -> tuple[ContentCheckResult, ...]:
    """Return recorded manual steps whose declared check no longer verifies.

    ``quickscale status`` calls this to report a step whose id is recorded
    while one of its declared targets is missing or no longer carries the
    change.  The report is read-only: the ledger keeps the id and
    the operator decides whether to restore the file or re-run the adoption.
    Retired pre-floor steps and steps replaced through a successor's
    ``supersedes`` list are excluded for a project at or after the floor, so
    a superseded check raises no false drift.
    """
    if state is None:
        return ()
    return _recorded_content_check_failures(
        active_contract_steps(
            load_declared_project_steps(),
            state.project.project_contract,
            load_direct_upgrade_floor(),
        ),
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=state.project.adopted_contract_steps or (),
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
) -> None:
    """Refuse an operation when upgradable code outruns generated files.

    With *allow_mechanical_steps*, an unadopted mechanical step does not block
    an apply/update run: the command writes it and records it after the
    deterministic write succeeds.  *applied_mechanical_classes* narrows that
    set to the classes the project can actually write; a region step stays
    blocking while an existing region file lacks its marker pair, because the
    sync cannot refresh it.  A ``package`` step the installed lockstep pin
    satisfies never blocks, on any command.

    With *records_verified_steps*, the command will record every step it can
    prove with no flag: an ``informational`` step changes no runtime behavior
    and needs no check, and a ``manual`` step whose declared check passes is
    recorded.  Those steps therefore do not block, and a manual step whose
    target the pending deterministic write can satisfy is deferred to that
    write.  A manual step whose check still fails and that the write cannot
    satisfy blocks a plain run.

    With *confirming*, the one-invocation acknowledgement is honoured while a
    manual check fails: the run proceeds and records only the steps whose
    check passes, naming each failing file, and never records the rest.  An
    adopted module-scoped safety check is still re-verified and refuses a
    confirmation.  *writes_managed_files* skips a check
    whose target is a managed file or marker-paired region, because this
    command rewrites it before the post-write recorder verifies it again.

    A project recorded below the declaration's direct-upgrade floor is
    refused before any of those paths with the intermediate-path
    instruction on every flag form, confirming included: this release
    does not carry a pre-baseline project directly. At or after the
    floor, steps below the floor and steps named by an active successor's
    ``supersedes`` list are retired and judged by neither path, while their
    declarations and recorded ids stay readable.
    """
    if state is None:
        return

    declared_steps = (
        tuple(project_steps)
        if project_steps is not None
        else load_declared_project_steps()
    )
    # The floor comes from the shipped declaration unless the caller
    # supplies one with its own step set.  A project recorded below it
    # stops here with the intermediate-path instruction on every flag
    # form: this release does not carry a pre-baseline project directly,
    # confirmed or not — the baseline is reached with its own release
    # or the migration procedure first.
    resolved_floor = direct_upgrade_floor
    if resolved_floor is None and project_steps is None:
        resolved_floor = load_direct_upgrade_floor()
    if direct_upgrade_floor_below(state.project.project_contract, resolved_floor):
        _print_below_direct_upgrade_floor(
            state.project.project_contract or "unknown (legacy project)",
            cast(str, resolved_floor),
            operation,
        )
        raise click.Abort()
    declared_steps = active_contract_steps(
        declared_steps, state.project.project_contract, resolved_floor
    )
    diagnostics = check_contract_vintage(
        state.project.project_contract,
        manifests,
        requirements=requirements,
        project_steps=declared_steps,
        adopted_steps=state.project.adopted_contract_steps,
        direct_upgrade_floor=resolved_floor,
    )
    steps_behind = cast(list[dict[str, object]], diagnostics["project_steps_behind"])
    consumers_behind = cast(list[dict[str, object]], diagnostics["modules_behind"])
    steps_behind = _filter_mechanical_steps(
        steps_behind, allow_mechanical_steps, applied_mechanical_classes
    )
    # A package-only step is satisfied by the project's installed lockstep pin:
    # the change ships inside quickscale-core and no project file carries it.
    # The installed pin is the record's proof, so it never blocks a command;
    # apply/update record it, and status still lists it until then.
    steps_behind = _filter_satisfied_package_steps(
        steps_behind, declared_steps, project_path
    )
    steps_behind = _filter_automatic_steps(
        steps_behind,
        declared_steps,
        state,
        project_path,
        writes_managed_files=writes_managed_files,
        records_verified_steps=records_verified_steps,
        pending_dependencies=pending_dependencies,
    )
    _raise_adopted_check_failures(
        state,
        declared_steps,
        project_path,
        manifests,
        confirming=confirming,
        acknowledged=acknowledged,
        writes_managed_files=writes_managed_files,
    )

    if not steps_behind and not consumers_behind:
        return

    if acknowledged:
        click.secho(
            f"⚠️  Contract-vintage gap explicitly acknowledged for {operation}.",
            fg="yellow",
            err=True,
        )
        return

    _print_behind_steps(
        steps_behind,
        consumers_behind,
        state.project.project_contract or "unknown (legacy project)",
        operation,
    )
    raise click.Abort()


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
) -> None:
    """Enforce current shipped requirements for an existing project."""
    if state is None:
        return
    enforce_contract_vintage(
        state,
        load_shipped_contract_manifests(module_names),
        operation=operation,
        acknowledged=acknowledged,
        project_steps=project_steps,
        allow_mechanical_steps=allow_mechanical_steps,
        applied_mechanical_classes=applied_mechanical_classes,
        confirming=confirming,
        project_path=project_path,
        writes_managed_files=writes_managed_files,
        records_verified_steps=records_verified_steps,
        pending_dependencies=pending_dependencies,
        direct_upgrade_floor=direct_upgrade_floor,
    )


def _automatic_adoption(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    *,
    project_path: Path | None,
    step_classes: frozenset[str],
) -> _ContractAdoption:
    """Record every step the project proves without a confirmation flag.

    The automatic path records the mechanical classes a deterministic write
    applied, any package-only step whose installed pin proves it, every
    informational step, and every manual step whose declared check passes.  A
    failing manual step stays unrecorded and is reported; the run itself
    decides whether that is fatal.
    """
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
    recorded_ids = [
        step.id
        for step in steps
        if step.step_class in step_classes
        or step.step_class == "informational"
        or step.id in automatic
        or step.id in package_ids
    ]
    adopted = list(dict.fromkeys([*adopted_before, *recorded_ids]))
    outstanding = tuple(step.id for step in steps if step.id not in set(adopted))
    newly_recorded = tuple(
        step_id for step_id in recorded_ids if step_id not in adopted_set
    )
    target_contract = _confirmed_target_contract(current, steps, not outstanding)
    if project_path is not None and target_contract != current:
        _raise_recorded_lockstep_failures(steps, state, project_path, adopted)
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
    complete = project_step_ids <= adopted_set | selected_ids
    recorded_ids = _confirmed_recorded_ids(full_steps, state, selected_ids, complete)
    newly_recorded = tuple(
        step_id for step_id in recorded_ids if step_id not in adopted_set
    )
    # Union with the previously recorded ids: an older CLI confirming a newer
    # project's state must not discard ids it does not declare.
    adopted = list(dict.fromkeys([*adopted_before, *recorded_ids]))
    target_contract = _confirmed_target_contract(current, steps, complete)
    if target_contract != current:
        _raise_recorded_lockstep_failures(steps, state, project_path, adopted)
    outstanding = tuple(step.id for step in steps if step.id not in set(adopted))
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

    With *step_classes*, this is the automatic path: it records the declared
    project steps of those classes, every informational step, every manual
    step whose declared check passes, and any package-only step the installed
    pin satisfies, with no confirmation flag.  A manual step whose check fails
    stays unrecorded and is reported.  The path advances ``project_contract``
    when it proves every declared step.

    Without *step_classes*, this is the explicit confirmation.  Each unadopted
    manual step's content/hash check is verified against *project_path*, and an
    adopted module-scoped safety check is re-verified.  The confirmation
    records only the steps whose check passes, every informational step, and
    any package step the installed pin satisfies, plus the mechanical steps
    this run actually wrote, named by *mechanical_classes*; a failing manual
    step stays unrecorded and is reported instead of blocking the run.
    Callers that own the save report the result with
    :func:`report_contract_adoption`.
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
    """Refuse a plain apply whose manual targets still fail after its writes.

    The preflight defers a check the managed-file or region sync is about to
    write.  This runs after that sync and before the destructive/remote phase,
    so a deferred check the sync could not satisfy stops a plain run before
    Docker, migrations, or deployment.  A confirmation run proceeds by design
    and reports the same failures without recording them.
    """
    if state is None:
        return
    failures = failed_content_checks(
        active_contract_steps(
            load_declared_project_steps(),
            state.project.project_contract,
            load_direct_upgrade_floor(),
        ),
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=state.project.adopted_contract_steps or (),
        include_adopted_module_checks=True,
    )
    adopted_steps = set(state.project.adopted_contract_steps or ())
    adopted_failures = tuple(
        failure for failure in failures if failure.step_id in adopted_steps
    )
    if adopted_failures:
        raise click.ClickException(_format_adopted_check_failures(adopted_failures))
    if failures:
        raise click.ClickException(_format_content_check_failures(failures))


def record_contract_adoption(
    state: QuickScaleState | None,
    project_path: Path,
    *,
    step_classes: frozenset[str] | None = None,
    mechanical_classes: frozenset[str] | None = None,
) -> str | None:
    """Record the declared project vintage from the automatic or flag path.

    With *step_classes*, this is the automatic path: it records those
    mechanical steps, every informational step, every manual step whose
    declared check passes, and any package step the installed pin satisfies,
    with no flag, and advances the vintage when every declared step is proven.

    Without *step_classes*, this is the explicit confirmation.  An adopted
    module-scoped safety check is re-verified and refuses the confirmation;
    every unadopted manual step's content/hash check is evaluated, and only
    the passing steps, the informational steps, and any package step the
    installed pin satisfies are recorded, plus the mechanical steps named by
    *mechanical_classes* (default: every mechanical class).  A failing manual
    step stays unrecorded and is named; the run proceeds for this invocation.
    ``deploy`` passes an empty set because it does not rewrite
    managed files or regions.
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

    Recording from a state object loaded before the command's own preflight
    could overwrite a concurrent locked change, so the write re-reads the
    authoritative state while holding the project lock.  ``deploy`` rewrites
    no managed file or region, so it records only the verified manual and
    informational steps; a mechanical step stays outstanding until an
    apply/update writes it.

    *lock*, when supplied, is the caller's shared ``state.lock`` acquisition
    for this project (``deploy`` keeps one admission acquisition across its
    preflight, adoption write and remote effects).  The caller keeps
    ownership, so this function neither acquires nor releases it.  Without
    *lock*, this function acquires and releases its own acquisition.

    With *verify_state_bytes*, *expected_state_bytes* binds the write to the
    state the caller admitted.  The check runs before the load and again at
    the save boundary; the result reports the bytes this invocation actually
    wrote, so a caller never treats a fresh disk read after return as its own.
    With *admitted*, the state and legacy read-through are parsed from the
    caller's admitted bytes (``None`` means admitted absent) instead of
    reopening the live paths; the pre-load byte check still refuses a live
    state that differs from them.  The
    save boundary also re-proves the supplied lock acquisition, and
    *verify_project* runs last, after the payload is staged and immediately
    before state.yml is replaced, so a caller can refuse a write whose
    admitted inputs changed while checks ran.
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
