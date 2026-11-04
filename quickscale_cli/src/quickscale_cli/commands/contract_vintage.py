"""Shared project-contract vintage checks for CLI command boundaries.

SA207 declares generated-project contract changes once in the packaged
``quickscale_core`` declaration (``data/project_contract.yml``) instead of
copying adoption prose into every module manifest.  The project-level steps
and the remaining module-specific vintages are enforced together here.

Every declared step carries an ``id`` — the loader refuses a
``contract_vintage`` without one — and is satisfied only while the project
records that id in ``adopted_contract_steps``; adoption is the one mechanism.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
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
from quickscale_core.contracts.adoption_verification import (
    manual_content_failures as _manual_content_failures,
    recordable_manual_step_ids as _recordable_manual_step_ids,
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
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.state_schema import QuickScaleState


ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION = "--acknowledge-contract-vintage"
CONFIRM_CONTRACT_ADOPTION_OPTION = "--confirm-contract-adoption"


def load_declared_project_steps() -> tuple[ProjectContractStep, ...]:
    """Load the shipped generated-project contract declaration, failing hard."""
    try:
        return tuple(load_project_contract_vintage().steps)
    except Exception as error:
        raise click.ClickException(
            f"Unable to read the generated-project contract declaration: {error}"
        ) from error


def declared_project_vintage(steps: Sequence[ProjectContractStep]) -> str:
    """Return the highest declared step minimum — the recordable vintage."""
    if not steps:
        raise click.ClickException(
            "The generated-project contract declaration declares no steps; "
            "there is nothing to record."
        )
    return max(steps, key=lambda step: parse_version_tuple(step.minimum)).minimum


def declared_adoption_step_ids(module_names: Iterable[str] = ()) -> list[str]:
    """Every adoption step id the shipped declarations currently require.

    The project-level declaration contributes its steps; each shipped module
    manifest contributes its own id when it declares one.
    """
    step_ids = [step.id for step in load_declared_project_steps()]
    for manifest in load_shipped_contract_manifests(module_names).values():
        vintage = manifest.contract_vintage
        if vintage is not None and vintage.id:
            step_ids.append(vintage.id)
    return step_ids


def check_contract_vintage(
    project_contract: str | None,
    manifests: Mapping[str, ModuleManifest] | None,
    *,
    requirements: Mapping[str, ContractVintage] | None = None,
    project_steps: Sequence[ProjectContractStep] = (),
    adopted_steps: Sequence[str] | None = None,
) -> dict[str, object]:
    """Compare declared requirements with a project's recorded contract."""
    adopted = set(adopted_steps or ())

    declared: dict[str, ContractVintage] = {}
    for module_name, manifest in (manifests or {}).items():
        if manifest.contract_vintage is not None:
            declared[module_name] = manifest.contract_vintage
    declared.update(requirements or {})

    project_steps_behind: list[dict[str, object]] = []
    for step in project_steps:
        if step.id not in adopted:
            project_steps_behind.append(
                {
                    "id": step.id,
                    "class": step.step_class,
                    "minimum": step.minimum,
                    "package_minimum": step.package_minimum,
                    "title": step.title,
                    "manual_adoption_steps": list(step.manual_adoption_steps),
                }
            )

    consumers_behind: list[dict[str, object]] = []
    for consumer, vintage in declared.items():
        # Every declared vintage carries an id; it is satisfied only while
        # the project records that id.  An id-less vintage (refused by the
        # loader, constructible only by a caller) is never recorded and so
        # stays behind instead of passing on a version comparison.
        if vintage.id not in adopted:
            consumers_behind.append(
                {
                    "module": consumer,
                    "minimum": vintage.minimum,
                    "manual_adoption_steps": list(vintage.manual_adoption_steps),
                }
            )

    return {
        "project_contract": project_contract,
        "project_steps_behind": project_steps_behind,
        "project_step_count": len(project_steps),
        "project_steps_behind_count": len(project_steps_behind),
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


def recorded_step_content_failures(
    state: QuickScaleState | None,
    project_path: Path,
) -> tuple[ContentCheckResult, ...]:
    """Return recorded manual steps whose declared check no longer verifies.

    ``quickscale status`` calls this to report a step whose id is recorded
    while one of its declared targets is missing or no longer carries the
    change (SA336c1).  The report is read-only: the ledger keeps the id and
    the operator decides whether to restore the file or re-run the adoption.
    """
    if state is None:
        return ()
    return _recorded_content_check_failures(
        load_declared_project_steps(),
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=state.project.adopted_contract_steps or (),
    )


def _failure_lines(failures: Sequence[ContentCheckResult]) -> list[str]:
    """Name each failing manual step and its target."""
    lines: list[str] = []
    for failure in failures:
        target = failure.path or "<unresolved target>"
        lines.append(f"  • {failure.step_id}: {target}")
        lines.append(f"    - {failure.reason}")
    return lines


def _format_content_check_failures(
    failures: Sequence[ContentCheckResult],
) -> str:
    """Name every manual step whose target does not carry its declared change."""
    lines = [
        "Cannot record generated-project contract adoption: a manual step "
        "target does not carry the declared change.",
        *_failure_lines(failures),
        (
            "\nComplete every named adoption step, then retry. "
            f"{CONFIRM_CONTRACT_ADOPTION_OPTION} records only the steps whose "
            "check passes, proceeds for this invocation, and leaves these "
            f"steps unrecorded; {ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION} also "
            "proceeds for one invocation without recording."
        ),
    ]
    return "\n".join(lines)


def _format_adopted_check_failures(
    failures: Sequence[ContentCheckResult],
) -> str:
    """Name an already-recorded step whose safety check no longer verifies."""
    lines = [
        "Cannot continue: a recorded generated-project contract step no longer "
        "carries its declared safety contract.",
        *_failure_lines(failures),
        (
            "\nRestore every named target before retrying. A recorded step's "
            f"check is re-verified on every contract check; "
            f"{CONFIRM_CONTRACT_ADOPTION_OPTION} never records over a failing "
            "adopted check."
        ),
    ]
    return "\n".join(lines)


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
) -> None:
    """Refuse an operation when upgradable code outruns generated files.

    With *allow_mechanical_steps*, an unadopted mechanical step does not block
    an apply/update run: the command writes it and records it after the
    deterministic write succeeds.  *applied_mechanical_classes* narrows that
    set to the classes the project can actually write; a region step stays
    blocking while an existing region file lacks its marker pair, because the
    sync cannot refresh it.  A ``package`` step the installed lockstep pin
    satisfies never blocks, on any command (SA336c2).

    With *records_verified_steps*, the command will record every step it can
    prove with no flag (SA336c4): an ``informational`` step changes no
    runtime behavior and needs no check, and a ``manual`` step whose declared
    check passes is recorded.  Those steps therefore do not block, and a
    manual step whose target the pending deterministic write can satisfy is
    deferred to that write.  A manual step whose check still fails and that
    the write cannot satisfy blocks a plain run.

    With *confirming*, the one-invocation acknowledgement is honoured while a
    manual check fails: the run proceeds and records only the steps whose
    check passes, naming each failing file, and never records the rest
    (SA336c4).  An adopted module-scoped safety check is still re-verified and
    refuses a confirmation (SA336c).  *writes_managed_files* skips a check
    whose target is a managed file or marker-paired region, because this
    command rewrites it before the post-write recorder verifies it again.
    """
    if state is None:
        return

    declared_steps = (
        tuple(project_steps)
        if project_steps is not None
        else load_declared_project_steps()
    )
    diagnostics = check_contract_vintage(
        state.project.project_contract,
        manifests,
        requirements=requirements,
        project_steps=declared_steps,
        adopted_steps=state.project.adopted_contract_steps,
    )
    steps_behind = cast(list[dict[str, object]], diagnostics["project_steps_behind"])
    consumers_behind = cast(list[dict[str, object]], diagnostics["modules_behind"])
    if allow_mechanical_steps:
        applied_classes = applied_mechanical_classes or MECHANICAL_CONTRACT_STEP_CLASSES
        steps_behind = [
            entry for entry in steps_behind if entry.get("class") not in applied_classes
        ]
    # A package-only step is satisfied by the project's installed lockstep pin:
    # the change ships inside quickscale-core and no project file carries it
    # (SA336c2).  The installed pin is the record's proof, so it never blocks a
    # command; apply/update record it, and status still lists it until then.
    if project_path is not None:
        satisfied_package_steps = set(
            _satisfied_package_step_ids(declared_steps, project_path)
        )
        if satisfied_package_steps:
            steps_behind = [
                entry
                for entry in steps_behind
                if entry.get("id") not in satisfied_package_steps
            ]
    if records_verified_steps:
        automatic_steps = (
            _automatic_step_ids(
                declared_steps,
                state,
                project_path,
                writes_managed_files=writes_managed_files,
            )
            if project_path is not None
            else frozenset(
                step.id for step in declared_steps if step.step_class == "informational"
            )
        )
        steps_behind = [
            entry for entry in steps_behind if entry.get("id") not in automatic_steps
        ]
    if project_path is not None:
        failures = _manual_content_failures(
            state,
            declared_steps,
            project_path,
            writes_managed_files=writes_managed_files,
            include_unadopted=False,
            region_modules=(set(manifests) if manifests is not None else None),
        )
        adopted_steps = set(state.project.adopted_contract_steps or ())
        adopted_failures = tuple(
            failure for failure in failures if failure.step_id in adopted_steps
        )
        if adopted_failures and (confirming or not acknowledged):
            raise click.ClickException(_format_adopted_check_failures(adopted_failures))

    if not steps_behind and not consumers_behind:
        return

    if acknowledged:
        click.secho(
            f"⚠️  Contract-vintage gap explicitly acknowledged for {operation}.",
            fg="yellow",
            err=True,
        )
        return

    project_contract = state.project.project_contract or "unknown (legacy project)"
    click.secho(
        f"\n❌ Cannot run {operation}: project contract {project_contract} is behind.",
        fg="red",
        err=True,
        bold=True,
    )
    for entry in steps_behind:
        if entry.get("class") == "package":
            click.echo(
                f"  • generated project ({entry['id']}) requires quickscale-core"
                f" >= {entry['package_minimum']}",
                err=True,
            )
        else:
            click.echo(
                f"  • generated project ({entry['id']}) requires project_contract"
                f" >= {entry['minimum']}",
                err=True,
            )
        click.echo(f"    - {entry['title']}", err=True)
        for step in cast(list[str], entry["manual_adoption_steps"]):
            click.echo(f"    - {step}", err=True)
    for entry in consumers_behind:
        click.echo(
            f"  • {entry['module']} requires project_contract >= {entry['minimum']}",
            err=True,
        )
        adoption_steps = cast(list[str], entry["manual_adoption_steps"])
        for step in adoption_steps:
            click.echo(f"    - {step}", err=True)
    click.echo(
        "\nComplete every adoption step before retrying. If those files are already "
        f"updated, re-run with {CONFIRM_CONTRACT_ADOPTION_OPTION} to record the "
        f"verified adoption in .quickscale/state.yml and proceed, or with "
        f"{ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION} to acknowledge the compatibility "
        "boundary for this invocation only. A failing manual target stays "
        "unrecorded either way.",
        err=True,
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
    )


@dataclass(frozen=True)
class _ContractAdoption:
    """The in-memory adoption outcome, reported by the caller after its save."""

    target_contract: str | None
    adopted_steps: tuple[str, ...]
    recorded_steps: tuple[str, ...]
    already_recorded: bool
    automatic: bool = False
    outstanding_steps: tuple[str, ...] = ()
    failed_checks: tuple[ContentCheckResult, ...] = ()

    @property
    def complete(self) -> bool:
        """Return whether every declared project step is now recorded."""
        return not self.outstanding_steps


def applied_mechanical_step_classes(project_path: object) -> frozenset[str]:
    """Return the mechanical classes this project can actually write.

    A region file that exists without a complete marker pair cannot be
    refreshed by the sync, so a region step stays blocking until the operator
    adds the pair.  A missing file is ignored: the sync leaves it untouched,
    and a project may deliberately remove a user-owned root file.  Loose test
    doubles may pass a non-path object; the pessimistic full set keeps the
    helper callable without weakening production behavior.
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


def pending_mechanical_step_ids(
    state: QuickScaleState | None,
    *,
    project_steps: Sequence[ProjectContractStep] | None = None,
    step_classes: frozenset[str] | None = None,
) -> tuple[str, ...]:
    """Return the managed/region steps whose deterministic write is pending."""
    if not isinstance(state, QuickScaleState):
        return ()
    adopted = set(state.project.adopted_contract_steps or ())
    applied_classes = step_classes or MECHANICAL_CONTRACT_STEP_CLASSES
    steps = (
        tuple(project_steps)
        if project_steps is not None
        else load_declared_project_steps()
    )
    return tuple(
        step.id
        for step in steps
        if step.step_class in applied_classes and step.id not in adopted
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
    adopted = set(state.project.adopted_contract_steps or ())
    steps = (
        tuple(project_steps)
        if project_steps is not None
        else load_declared_project_steps()
    )
    return tuple(
        step_id
        for step_id in _satisfied_package_step_ids(steps, project_path)
        if step_id not in adopted
    )


def _unadopted_manual_failures(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    project_path: Path,
) -> tuple[ContentCheckResult, ...]:
    """Return the unrecorded manual steps whose declared check fails now."""
    return failed_content_checks(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=state.project.adopted_contract_steps or (),
    )


def _automatic_step_ids(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    project_path: Path,
    *,
    writes_managed_files: bool,
) -> frozenset[str]:
    """Return the unrecorded steps an automatic run records without a flag.

    An ``informational`` step changes no runtime behavior and records with no
    check; a ``manual`` step records only while every applicable target
    verifies, or while the pending deterministic write can install the target
    (SA336c4).  A package step is recorded separately from its pin proof.
    """
    adopted = set(state.project.adopted_contract_steps or ())
    recordable_manual = set(
        _recordable_manual_step_ids(
            state,
            steps,
            project_path,
            writes_managed_files=writes_managed_files,
        )
    )
    return frozenset(
        step.id
        for step in steps
        if step.id not in adopted
        and (step.step_class == "informational" or step.id in recordable_manual)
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
    steps = (
        tuple(project_steps)
        if project_steps is not None
        else load_declared_project_steps()
    )
    automatic = _automatic_step_ids(
        steps,
        state,
        project_path,
        writes_managed_files=True,
    )
    return tuple(step.id for step in steps if step.id in automatic)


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
    informational step, and every manual step whose declared check passes
    (SA336b, SA336c2, SA336c4).  A failing manual step stays unrecorded and is
    reported; the run itself decides whether that is fatal.
    """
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
            # strict verification sees the final content (SA336c4).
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
    newly_recorded = tuple(
        step_id for step_id in recorded_ids if step_id not in adopted_set
    )
    adopted = list(dict.fromkeys([*adopted_before, *recorded_ids]))
    outstanding = tuple(step.id for step in steps if step.id not in set(adopted))
    target_contract = _confirmed_target_contract(current, steps, not outstanding)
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
    """Return the project ids to record plus the module vintages when complete."""
    recorded_ids = [step.id for step in steps if step.id in selected_ids]
    if not complete:
        return recorded_ids
    # declared_adoption_step_ids includes the project steps; union keeps the
    # module vintages without duplicating a project id.
    return list(
        dict.fromkeys([*recorded_ids, *declared_adoption_step_ids(state.modules)])
    )


def _confirmed_target_contract(
    current: str | None,
    steps: Sequence[ProjectContractStep],
    complete: bool,
) -> str | None:
    """Return the vintage to record, never moving a newer one backwards."""
    if not complete:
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
    an unverified claim (SA336c4).  An adopted module-scoped safety check is
    still re-verified and refuses the confirmation (SA336c).
    """
    adopted_before = list(state.project.adopted_contract_steps or ())
    adopted_set = set(adopted_before)
    current = state.project.project_contract
    project_step_ids = {step.id for step in steps}
    failures = failed_content_checks(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=adopted_before,
        include_adopted_module_checks=True,
    )
    adopted_failures = tuple(
        failure for failure in failures if failure.step_id in adopted_set
    )
    if adopted_failures:
        raise click.ClickException(_format_adopted_check_failures(adopted_failures))
    failed_checks = tuple(
        failure for failure in failures if failure.step_id not in adopted_set
    )
    failed_step_ids = {failure.step_id for failure in failed_checks}

    applied_mechanical = (
        mechanical_classes
        if mechanical_classes is not None
        else MECHANICAL_CONTRACT_STEP_CLASSES
    )
    selected_ids = {
        step.id
        for step in steps
        if step.step_class == "informational" or step.step_class in applied_mechanical
    }
    # A manual step records only while every applicable target verifies; a
    # failing one stays outstanding even with the flag (SA336c4).
    selected_ids.update(
        step.id
        for step in steps
        if step.step_class == "manual" and step.id not in failed_step_ids
    )
    # A satisfied package-only step is recorded on the confirmation path too;
    # an unsatisfied one stays outstanding even with the flag, because the pin
    # is its proof and the project does not carry it (SA336c2).
    selected_ids.update(_satisfied_package_step_ids(steps, project_path))
    complete = project_step_ids <= adopted_set | selected_ids
    recorded_ids = _confirmed_recorded_ids(steps, state, selected_ids, complete)
    newly_recorded = tuple(
        step_id for step_id in recorded_ids if step_id not in adopted_set
    )
    # Union with the previously recorded ids: an older CLI confirming a newer
    # project's state must not discard ids it does not declare.
    adopted = list(dict.fromkeys([*adopted_before, *recorded_ids]))
    target_contract = _confirmed_target_contract(current, steps, complete)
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
    pin satisfies, with no confirmation flag (SA336b, SA336c2, SA336c4).  A
    manual step whose check fails stays unrecorded and is reported.  The path
    advances ``project_contract`` when it proves every declared step.

    Without *step_classes*, this is the explicit confirmation.  Each unadopted
    manual step's content/hash check is verified against *project_path*, and an
    adopted module-scoped safety check is re-verified.  The confirmation
    records only the steps whose check passes, every informational step, and
    any package step the installed pin satisfies, plus the mechanical steps
    this run actually wrote, named by *mechanical_classes*; a failing manual
    step stays unrecorded and is reported instead of blocking the run
    (SA336c4).  Callers that own the save report the result with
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
    and reports the same failures without recording them (SA336c4).
    """
    if state is None:
        return
    failures = failed_content_checks(
        load_declared_project_steps(),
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


def _report_failed_checks(failures: Sequence[ContentCheckResult]) -> None:
    """Name each manual step whose check failed and stayed unrecorded."""
    click.secho(
        "⚠️  These manual steps stay unrecorded:",
        fg="yellow",
        err=True,
    )
    for failure in failures:
        target = failure.path or "<unresolved target>"
        click.echo(f"  • {failure.step_id}: {target}", err=True)
        click.echo(f"    - {failure.reason}", err=True)


def report_contract_adoption(adoption: _ContractAdoption) -> str | None:
    """Print the outcome of an adoption applied to already-saved state."""
    if adoption.failed_checks:
        _report_failed_checks(adoption.failed_checks)

    if adoption.already_recorded:
        if adoption.automatic:
            return adoption.target_contract
        if adoption.complete:
            click.secho(
                f"✅ Project contract already recorded as {adoption.target_contract}.",
                fg="green",
            )
            return adoption.target_contract
        click.secho(
            "ℹ️  No new generated-project contract steps verified; the project "
            "is still behind.",
            fg="yellow",
        )
        click.echo(f"   Outstanding steps: {', '.join(adoption.outstanding_steps)}")
        return adoption.target_contract

    click.secho(
        "✅ Recorded generated-project contract steps: "
        + ", ".join(adoption.recorded_steps),
        fg="green",
    )
    if not adoption.complete:
        click.echo(f"   Outstanding steps: {', '.join(adoption.outstanding_steps)}")
    return adoption.target_contract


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
    with no flag, and advances the vintage when every declared step is proven
    (SA336b, SA336c2, SA336c4).

    Without *step_classes*, this is the explicit confirmation.  An adopted
    module-scoped safety check is re-verified and refuses the confirmation;
    every unadopted manual step's content/hash check is evaluated, and only
    the passing steps, the informational steps, and any package step the
    installed pin satisfies are recorded, plus the mechanical steps named by
    *mechanical_classes* (default: every mechanical class).  A failing manual
    step stays unrecorded and is named; the run proceeds for this invocation
    (SA336c4).  ``deploy`` passes an empty set because it does not rewrite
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
    verified manual target record on the same path (SA336c2, SA336c4).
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


def record_confirmed_adoption(project_path: Path, *, operation: str) -> str | None:
    """Reload current state under the advisory lock, then record adoption.

    Recording from a state object loaded before the command's own preflight
    could overwrite a concurrent locked change, so the write re-reads the
    authoritative state while holding the project lock.  ``deploy`` rewrites
    no managed file or region, so it records only the verified manual and
    informational steps; a mechanical step stays outstanding until an
    apply/update writes it.
    """
    lock = AdvisoryLock(project_path, operation=operation)
    try:
        lock.acquire()
    except AdvisoryLockContentionError as error:
        raise click.ClickException(
            f"Unable to acquire the project state lock to record the contract "
            f"adoption: {error}"
        ) from error
    try:
        state = ProjectStateManager(project_path).load_state()
        return record_contract_adoption(
            state, project_path, mechanical_classes=frozenset()
        )
    finally:
        lock.release()
