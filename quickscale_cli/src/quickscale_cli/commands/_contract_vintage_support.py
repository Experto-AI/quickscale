"""Leaf helpers for the generated-project contract-vintage checks.

The public entry points stay in :mod:`quickscale_cli.commands.contract_vintage`,
which re-exports these names.  Keeping the declaration comparison, formatting,
and adoption-result helpers here keeps the facade under the repository's
file-size limit without changing its import surface.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path, PurePosixPath

import click

from quickscale_core.contracts.adoption_checks import (
    CHECK_FAILED,
    ContentCheckResult,
    package_proof_problems_by_id as _package_proof_problems_by_id,
    recorded_package_proof_failures as _recorded_package_proof_failures,
    satisfied_package_step_ids as _satisfied_package_step_ids,
)
from quickscale_core.contracts.adoption_verification import (
    applicable_project_steps,
    recorded_lockstep_failures as _recorded_lockstep_failures,
    step_applies_to_installed_modules,
)
from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback
from quickscale_core.generator.project_blocks import (
    REGION_FILE_MISSING,
    REGION_MARKERS_PRESENT,
    inspect_project_block_regions,
)
from quickscale_core.manifest import (
    MECHANICAL_CONTRACT_STEP_CLASSES,
    ContractVintage,
    ModuleManifest,
    ProjectContractStep,
    load_project_contract_vintage,
    parse_version_tuple,
)
from quickscale_core.schema.state_schema import QuickScaleState
from quickscale_core.utils.regular_file import (
    ProjectInputError,
    read_regular_bytes,
)

from quickscale_cli.commands._contract_vintage_reporting import (
    ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION as ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION,
    CONFIRM_CONTRACT_ADOPTION_OPTION as CONFIRM_CONTRACT_ADOPTION_OPTION,
    VARIABLE_REMOVAL_GATE_NOTE as _VARIABLE_REMOVAL_GATE_NOTE,
    _directs_railway_variable_removal as _directs_railway_variable_removal,
    _ContractAdoption as _ContractAdoption,
    _OutstandingModule as _OutstandingModule,
    _failure_lines as _failure_lines,
    _outstanding_module_lines as _outstanding_module_lines,
    _format_adopted_check_failures as _format_adopted_check_failures,
    _format_content_check_failures as _format_content_check_failures,
    _print_behind_steps as _print_behind_steps,
    _print_below_direct_upgrade_floor as _print_below_direct_upgrade_floor,
    _report_failed_checks as _report_failed_checks,
    report_contract_adoption as report_contract_adoption,
)
from quickscale_cli.commands._contract_vintage_tokens import (
    ContractTokenCredit,
    contract_completion_recorded as contract_completion_recorded,
    contract_token_credit,
    credited_step_ids,
    declared_module_vintage_entries,
    automatic_completion_advances,
    automatic_recorded_ids as automatic_recorded_ids,
    module_ids_credited_by as module_ids_credited_by,
    shipped_declaration_vintage_entries,
    state_with_resolved_adoption as state_with_resolved_adoption,
    union_recorded_tokens as union_recorded_tokens,
)
from quickscale_cli.commands._sealed_proof_provider import _sealed_proof_provider
from quickscale_cli.commands._contract_vintage_selection import (
    _automatic_step_ids as _automatic_step_ids,
    _confirmed_selected_ids as _confirmed_selected_ids,
    _filter_automatic_steps as _filter_automatic_steps,
    _filter_mechanical_steps as _filter_mechanical_steps,
    _filter_satisfied_package_steps as _filter_satisfied_package_steps,
    _outstanding_modules as _outstanding_modules,
    _pending_module_recovery_lines as _pending_module_recovery_lines,
    _raise_adopted_check_failures as _raise_adopted_check_failures,
    _unadopted_manual_failures as _unadopted_manual_failures,
)


def declared_project_vintage(steps: Sequence[ProjectContractStep]) -> str:
    """Return the highest declared step minimum — the recordable vintage."""
    if not steps:
        raise click.ClickException(
            "The generated-project contract declaration declares no steps; "
            "there is nothing to record."
        )
    return max(steps, key=lambda step: parse_version_tuple(step.minimum)).minimum


def declared_manifest_dependencies(
    manifests: Mapping[str, ModuleManifest] | None,
) -> frozenset[str]:
    """Return every dependency the declared module manifests list."""
    return frozenset(
        dependency
        for manifest in (manifests or {}).values()
        for dependency in manifest.dependencies
    )


def direct_upgrade_floor_below(
    project_contract: str | None,
    direct_upgrade_floor: str | None,
) -> bool:
    """Return whether *project_contract* sits below the declared floor.

    No floor (a declaration that predates it) never refuses, and neither
    does an unknown recorded version: a legacy project with no recorded
    contract stays on the recorded-token enforcement that already stops it
    unless every step is adopted.  The floor compares recorded
    versions it can place.
    """
    if direct_upgrade_floor is None or project_contract is None:
        return False
    return parse_version_tuple(project_contract) < parse_version_tuple(
        direct_upgrade_floor
    )


def active_contract_steps(
    steps: Sequence[ProjectContractStep],
    project_contract: str | None,
    direct_upgrade_floor: str | None,
) -> tuple[ProjectContractStep, ...]:
    """Return the steps active for a project recorded at *project_contract*.

    At or after the floor, steps whose ``minimum`` is below it are
    retired as active predicates and drop out, and a step named by an
    active step's ``supersedes`` list is replaced by its successor and
    drops out too; all declarations stay in the full set callers load,
    so recorded ids remain readable.  Below the floor (enforcement
    refuses separately), for an unknown recorded version, and without a
    floor, every declared step stays active.
    """
    if (
        direct_upgrade_floor is None
        or project_contract is None
        or direct_upgrade_floor_below(project_contract, direct_upgrade_floor)
    ):
        return tuple(steps)
    floor = parse_version_tuple(direct_upgrade_floor)
    at_floor = tuple(
        step for step in steps if parse_version_tuple(step.minimum) >= floor
    )
    keys = {key for step in at_floor for key in step.supersedes_version_keys}
    superseded = {s.id for s in at_floor if s.version_key in keys} | {
        old for s in at_floor if not s.supersedes_version_keys for old in s.supersedes
    }
    return tuple(step for step in at_floor if step.id not in superseded)


def uses_floor_completion_window(state: QuickScaleState) -> bool:
    """Return whether an absent floor scalar records completion at the floor window."""
    project = getattr(state, "project", None)
    recorded = getattr(project, "project_contract", None)
    return not isinstance(recorded, str) and isinstance(
        getattr(project, "contract_version", None), str
    )


def adoption_floor_window_steps(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    direct_upgrade_floor: str | None,
) -> tuple[ProjectContractStep, ...]:
    """Return the actionable steps for an adoption operation at *direct_upgrade_floor*.

    An unknown recorded contract uses the direct-upgrade-floor window once
    a stored completion scalar covers that window's declared vintage;
    otherwise it keeps the legacy all-steps window, matching pending
    readers and diagnostics.
    """
    if uses_floor_completion_window(state) and direct_upgrade_floor is not None:
        floor_steps = active_contract_steps(
            steps, direct_upgrade_floor, direct_upgrade_floor
        )
        if floor_steps and contract_completion_recorded(
            state, declared_project_vintage(floor_steps)
        ):
            return floor_steps
    recorded = getattr(getattr(state, "project", None), "project_contract", None)
    return active_contract_steps(
        steps, recorded if isinstance(recorded, str) else None, direct_upgrade_floor
    )


def adoption_window_steps(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
) -> tuple[ProjectContractStep, ...]:
    """Return the actionable steps using the shipped direct-upgrade floor."""
    return adoption_floor_window_steps(steps, state, load_direct_upgrade_floor())


def load_declared_project_steps() -> tuple[ProjectContractStep, ...]:
    """Load the shipped generated-project contract declaration, failing hard."""
    try:
        return tuple(load_project_contract_vintage().steps)
    except Exception as error:
        raise click.ClickException(
            f"Unable to read the generated-project contract declaration: {error}"
        ) from error


def load_direct_upgrade_floor() -> str | None:
    """Load the declaration's direct-upgrade floor, failing hard like the steps."""
    try:
        return load_project_contract_vintage().direct_upgrade_floor
    except Exception as error:
        raise click.ClickException(
            f"Unable to read the generated-project contract declaration: {error}"
        ) from error


def active_adoption_step_ids(
    module_names: Iterable[str],
    project_contract: str | None,
) -> list[str]:
    """Return intermediate legacy ids for a fresh ledger's active adoption.

    Active project steps at the recorded version plus each shipped module's
    vintage id; the snapshot maps these identifiers to release-keyed tokens
    before saving.  Retired pre-floor project steps are not stamped on a fresh
    ledger; an existing ledger keeps ids it already recorded.
    """
    vintage = load_project_contract_vintage()
    step_ids = [
        step.id
        for step in active_contract_steps(
            vintage.steps, project_contract, vintage.direct_upgrade_floor
        )
    ]
    step_ids.extend(declared_adoption_step_ids(module_names, steps=[]))
    return step_ids


def check_contract_vintage(
    project_contract: str | None,
    manifests: Mapping[str, ModuleManifest] | None,
    *,
    requirements: Mapping[str, ContractVintage] | None = None,
    project_steps: Sequence[ProjectContractStep] = (),
    adopted_steps: Sequence[str] | None = None,
    direct_upgrade_floor: str | None = None,
    installed_modules: Iterable[str] | None = None,
) -> dict[str, object]:
    """Compare declared requirements with a project's recorded contract.

    With *direct_upgrade_floor*, a project recorded at or after it is
    judged only against steps whose ``minimum`` reaches the floor:
    retired pre-floor steps are neither behind nor counted.  A project
    below the floor keeps the full behind list for display and carries
    ``below_direct_upgrade_floor`` so callers can substitute the
    intermediate-path instruction for the step list.

    *project_steps* is the full declaration (retired steps included) so
    legacy-alias qualification sees every declared identity.  A recorded
    token credits a step or module vintage when it is that obligation's
    version key or a unique legacy alias; *manifests* and *requirements*
    supply module vintages with their module name for key derivation.

    *installed_modules* names the modules the project installs; a step
    or module vintage for a module outside that set is inapplicable and
    never behind.  Without it, a presented *manifests*/*requirements*
    mapping names the installed set; with neither, every declared
    obligation is judged.
    """
    below_floor = direct_upgrade_floor_below(project_contract, direct_upgrade_floor)
    active_steps = active_contract_steps(
        project_steps, project_contract, direct_upgrade_floor
    )
    declared = declared_module_vintage_entries(manifests, requirements)
    if installed_modules is not None:
        installed: frozenset[str] | None = frozenset(installed_modules)
    elif manifests is not None or requirements is not None:
        installed = frozenset({**(manifests or {}), **(requirements or {})})
    else:
        installed = None
    credit = contract_token_credit(
        adopted_steps,
        project_steps,
        tuple(declared.items()),
    )

    def gated_steps(steps: Sequence[str], step_id: str = "") -> list[str]:
        """Append the removal gate when adoption prose directs a variable removal."""
        rendered = list(steps)
        if _directs_railway_variable_removal(rendered, step_id) and not any(
            "STOP before deleting retired Railway variables" in step
            for step in rendered
        ):
            rendered.append(_VARIABLE_REMOVAL_GATE_NOTE)
        return rendered

    project_steps_behind: list[dict[str, object]] = []
    for step in active_steps:
        if installed is not None and not step_applies_to_installed_modules(
            step, installed
        ):
            continue
        if not credit.credits_step(step):
            project_steps_behind.append(
                {
                    "id": step.id,
                    "class": step.step_class,
                    "minimum": step.minimum,
                    "package_minimum": step.package_minimum,
                    "title": step.title,
                    "manual_adoption_steps": gated_steps(
                        step.manual_adoption_steps, step.id
                    ),
                }
            )

    consumers_behind: list[dict[str, object]] = []
    for consumer, vintage in declared.items():
        if installed is not None and consumer not in installed:
            continue
        # Satisfied while the project credits the vintage; only an
        # id-less vintage with no usable version key stays uncredited.
        if not credit.credits_vintage(consumer, vintage):
            consumers_behind.append(
                {
                    "module": consumer,
                    "id": vintage.id,
                    "minimum": vintage.minimum,
                    "manual_adoption_steps": gated_steps(
                        vintage.manual_adoption_steps, vintage.id or ""
                    ),
                }
            )

    return {
        "project_contract": project_contract,
        "project_steps_behind": project_steps_behind,
        "project_step_count": len(active_steps),
        "project_steps_behind_count": len(project_steps_behind),
        "direct_upgrade_floor": direct_upgrade_floor,
        "below_direct_upgrade_floor": below_floor,
        "modules_behind": consumers_behind,
        "module_count": len(declared),
        "modules_behind_count": len(consumers_behind),
    }


def load_shipped_contract_manifests(
    module_names: Iterable[str],
) -> dict[str, ModuleManifest]:
    """Load current shipped manifests rather than a project's older copies."""
    manifests: dict[str, ModuleManifest] = {}
    for module_name in sorted(set(module_names)):
        try:
            manifests[module_name] = load_module_manifest_with_fallback(module_name)
        except Exception as error:
            raise click.ClickException(
                f"Unable to check the contract vintage for module {module_name!r}: "
                f"{error}"
            ) from error
    return manifests


def declared_adoption_step_ids(
    module_names: Iterable[str] = (),
    *,
    steps: Sequence[ProjectContractStep] | None = None,
) -> list[str]:
    """Every adoption step id the shipped declarations currently require.

    The project-level declaration contributes its steps; each shipped module
    manifest contributes its own id when it declares one.
    """
    project_steps = steps if steps is not None else load_declared_project_steps()
    step_ids = [step.id for step in project_steps]
    for manifest in load_shipped_contract_manifests(module_names).values():
        vintage = manifest.contract_vintage
        if vintage is not None and vintage.id:
            step_ids.append(vintage.id)
    return step_ids


POETRY_LOCK_SKIPPED_MARKER = Path(".quickscale") / "poetry-lock-skipped.lock"


def record_poetry_lock_skipped(project_path: Path) -> None:
    """Record a lock-skipped generation for *project_path* (see below)."""
    marker = project_path / POETRY_LOCK_SKIPPED_MARKER
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("", encoding="utf-8")


def clear_poetry_lock_skipped(project_path: Path) -> None:
    """Remove the generation-skip marker once a lockfile exists."""
    (project_path / POETRY_LOCK_SKIPPED_MARKER).unlink(missing_ok=True)


def lock_absent_by_skip(project_path: Path) -> bool:
    """Return whether generation skipped *project_path*'s lockfile.

    Only a marker-recorded skipped generation proceeds lockless; an
    ordinary missing lock refuses whatever flag the shell carries.
    The ``.lock`` name matches generated ignores (out of Git
    history); lock steps clear it. Limit: an externally
    made-and-deleted lock after a skipped generation keeps it.
    """
    lock = project_path / "poetry.lock"
    marker = project_path / POETRY_LOCK_SKIPPED_MARKER
    return not lock.is_file() and marker.is_file()


def applied_mechanical_step_classes(project_path: object) -> frozenset[str]:
    """Return the mechanical classes this project can actually write.

    A region file without a complete marker pair stays blocking; a missing
    file is ignored (the sync leaves it untouched).
    """
    if not isinstance(project_path, (str, Path)):
        return MECHANICAL_CONTRACT_STEP_CLASSES
    missing = any(
        inspection.state not in {REGION_FILE_MISSING, REGION_MARKERS_PRESENT}
        for inspection in inspect_project_block_regions(project_path)
    )
    if missing:
        return frozenset({"managed"})
    return MECHANICAL_CONTRACT_STEP_CLASSES


def declared_check_target_paths(
    package: str | None,
    project_contract: str | None = None,
    *,
    state: QuickScaleState | None = None,
) -> tuple[str, ...]:
    """Return declared contract-check targets that stay inside the project.

    Deploy admits these bytes with its other inputs; *state* applies the
    covering-scalar floor window like enforcement and pending readers.
    """
    vintage = load_project_contract_vintage()
    steps = (
        adoption_floor_window_steps(vintage.steps, state, vintage.direct_upgrade_floor)
        if state is not None
        else active_contract_steps(
            vintage.steps, project_contract, vintage.direct_upgrade_floor
        )
    )
    if state is not None:
        modules = getattr(state, "modules", None)
        if modules is not None:
            steps = applicable_project_steps(steps, modules)
    paths: list[str] = []
    for step in steps:
        check = step.content_check
        if check is None:
            continue
        for target in check.targets:
            if "{package}" in target.path:
                if package is None:
                    continue
                expanded = target.path.replace("{package}", package)
            else:
                expanded = target.path
            if "{" in expanded or "}" in expanded:
                continue
            candidate = PurePosixPath(expanded)
            if candidate.is_absolute() or ".." in candidate.parts:
                continue
            paths.append(expanded)
    return tuple(dict.fromkeys(paths))


def _active_declared_steps_and_credit(
    state: QuickScaleState,
    project_steps: Sequence[ProjectContractStep] | None,
) -> tuple[tuple[ProjectContractStep, ...], ContractTokenCredit]:
    """Return active steps and the dual-read credit of the recorded tokens."""
    if project_steps is not None:
        declared = tuple(project_steps)
        active = declared
        vintages: tuple[tuple[str, ContractVintage], ...] = ()
    else:
        vintage = load_project_contract_vintage()
        declared = tuple(vintage.steps)
        active = adoption_floor_window_steps(
            declared, state, vintage.direct_upgrade_floor
        )
        vintages = tuple(
            (entry.module or "", entry) for entry in vintage.module_vintages
        )
    credit = contract_token_credit(
        state.project.adopted_contract_steps, declared, vintages
    )
    modules = getattr(state, "modules", None)
    if modules is None:
        return active, credit
    return applicable_project_steps(active, modules), credit


def pending_mechanical_step_ids(
    state: QuickScaleState | None,
    *,
    project_steps: Sequence[ProjectContractStep] | None = None,
    step_classes: frozenset[str] | None = None,
) -> tuple[str, ...]:
    """Return the managed/region steps whose deterministic write is pending."""
    if not isinstance(state, QuickScaleState):
        return ()
    applied_classes = step_classes or MECHANICAL_CONTRACT_STEP_CLASSES
    steps, credit = _active_declared_steps_and_credit(state, project_steps)
    return tuple(
        step.id
        for step in steps
        if step.step_class in applied_classes and not credit.credits_step(step)
    )


def pending_package_step_ids(
    state: QuickScaleState | None,
    project_path: Path | None,
    *,
    project_steps: Sequence[ProjectContractStep] | None = None,
) -> tuple[str, ...]:
    """Return the pin-proven package steps the project has not recorded."""
    if not isinstance(state, QuickScaleState) or project_path is None:
        return ()
    steps, credit = _active_declared_steps_and_credit(state, project_steps)
    satisfied = set(_satisfied_package_step_ids(steps, project_path))
    return tuple(
        step.id
        for step in steps
        if step.id in satisfied and not credit.credits_step(step)
    )


def pending_automatic_step_ids(
    state: QuickScaleState | None,
    project_path: Path | None,
    *,
    project_steps: Sequence[ProjectContractStep] | None = None,
) -> tuple[str, ...]:
    """Return the unrecorded steps a plain apply/update records with no flag."""
    if not isinstance(state, QuickScaleState) or project_path is None:
        return ()
    steps, credit = _active_declared_steps_and_credit(state, project_steps)
    automatic = _automatic_step_ids(
        steps,
        state,
        project_path,
        writes_managed_files=True,
        credit=credit,
    )
    return tuple(step.id for step in steps if step.id in automatic)


def _state_bytes(project_path: Path) -> bytes | None:
    """Return the raw state file bytes, or ``None`` when the file is absent."""
    try:
        return read_regular_bytes(Path(project_path) / ".quickscale" / "state.yml")
    except ProjectInputError as error:
        raise click.ClickException(
            f"Unable to read .quickscale/state.yml: {error}"
        ) from error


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
        for step_id, problems in _package_proof_problems_by_id(
            unrecorded, project_path
        ).items()
    )


def _raise_recorded_manual_lockstep_failures(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    project_path: Path,
    adopted_steps: Iterable[str],
    credit: ContractTokenCredit | None = None,
) -> None:
    """Refuse recording when an adopted manual lockstep proof no longer verifies."""
    failures = _recorded_lockstep_failures(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=adopted_steps,
        sealed_proof_provider=_sealed_proof_provider(project_path, state.modules),
    )
    if failures:
        lines = _pending_module_recovery_lines(credit, state.modules) if credit else []
        raise click.ClickException(
            "\n".join([_format_adopted_check_failures(failures), *lines])
        )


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


def vintage_completion_pending(state: QuickScaleState, output_path: Path) -> bool:
    """Return whether every active step is credited but completion lags.

    A repaired package proof after an earlier refusal leaves nothing
    pending to record, yet the declared vintage or completion scalar is
    still behind: only the automatic adoption pass can advance it, so a
    plain no-delta retry must take the adoption path to complete it.
    """
    full_steps = load_declared_project_steps()
    floor = load_direct_upgrade_floor()
    steps = active_contract_steps(
        full_steps,
        state.project.project_contract,
        floor,
    )
    modules = getattr(state, "modules", None)
    if modules is not None:
        steps = applicable_project_steps(steps, modules)
    if not steps:
        return False
    credit = contract_token_credit(
        state.project.adopted_contract_steps,
        full_steps,
        shipped_declaration_vintage_entries(),
    )
    credited = credited_step_ids(steps, credit)
    if any(step.id not in credited for step in steps):
        return False
    declared = declared_project_vintage(steps)
    if contract_completion_recorded(state, declared):
        return False
    return automatic_completion_advances(
        state, full_steps, steps, output_path, credited, floor
    )
