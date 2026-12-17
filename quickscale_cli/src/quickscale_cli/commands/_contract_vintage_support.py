"""Leaf helpers for the generated-project contract-vintage checks.

The public entry points stay in :mod:`quickscale_cli.commands.contract_vintage`,
which re-exports these names.  Keeping the declaration comparison, formatting,
and adoption-result helpers here keeps the facade under the repository's
file-size limit without changing its import surface.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import cast

import click

from quickscale_core.contracts.adoption_checks import (
    ContentCheckResult,
    failed_content_checks,
    package_proof_problems_by_id as _package_proof_problems_by_id,
    satisfied_declared_package_step_ids as _satisfied_declared_package_step_ids,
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
from quickscale_core.schema.state_schema import QuickScaleState


ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION = "--acknowledge-contract-vintage"
CONFIRM_CONTRACT_ADOPTION_OPTION = "--confirm-contract-adoption"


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
    contract stays on the id-based enforcement that already stops it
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
    superseded_keys = {key for step in at_floor for key in step.supersedes_version_keys}
    superseded = {old_id for step in at_floor for old_id in step.supersedes} | {
        step.id for step in at_floor if step.version_key in superseded_keys
    }
    return tuple(step for step in at_floor if step.id not in superseded)


def _print_below_direct_upgrade_floor(
    project_contract: str,
    direct_upgrade_floor: str,
    operation: str,
) -> None:
    """Print the intermediate-path instruction for a pre-floor project."""
    click.secho(
        f"\n❌ Cannot run {operation}: project contract {project_contract} is "
        f"below the direct-upgrade floor {direct_upgrade_floor}.",
        fg="red",
        err=True,
        bold=True,
    )
    click.echo(
        "Direct upgrades are supported only from the migrated "
        f"{direct_upgrade_floor} baseline. Reach that baseline first: "
        f"adopt the {direct_upgrade_floor} release's generated-project "
        "contract steps with that release (see its release notes; if "
        "the canonical module splits have advanced past it, update "
        "through a local mirror reset to that release's sealed tags "
        "via a project git URL rewrite — see the user manual), "
        "or take the maintainer migration route for an older donor, then "
        "re-run this command to upgrade directly. No flag on this "
        f"release — plain, {ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION}, or "
        f"{CONFIRM_CONTRACT_ADOPTION_OPTION} — carries a pre-baseline "
        "project into it directly.",
        err=True,
    )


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
    """Return the adoption ids a fresh ledger records at *project_contract*.

    Active project steps at the recorded version plus each shipped
    module's vintage id.  Retired pre-floor project steps are not
    stamped on a fresh ledger; an existing ledger keeps ids it already
    recorded.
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
) -> dict[str, object]:
    """Compare declared requirements with a project's recorded contract.

    With *direct_upgrade_floor*, a project recorded at or after it is
    judged only against steps whose ``minimum`` reaches the floor:
    retired pre-floor steps are neither behind nor counted.  A project
    below the floor keeps the full behind list for display and carries
    ``below_direct_upgrade_floor`` so callers can substitute the
    intermediate-path instruction for the step list.
    """
    adopted = set(adopted_steps or ())
    below_floor = direct_upgrade_floor_below(project_contract, direct_upgrade_floor)
    active_steps = active_contract_steps(
        project_steps, project_contract, direct_upgrade_floor
    )

    declared: dict[str, ContractVintage] = {}
    for module_name, manifest in (manifests or {}).items():
        if manifest.contract_vintage is not None:
            declared[module_name] = manifest.contract_vintage
    declared.update(requirements or {})

    project_steps_behind: list[dict[str, object]] = []
    for step in active_steps:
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
        # Satisfied only while the project records the vintage id; an
        # id-less vintage is never recorded and so stays behind.
        if vintage.id not in adopted:
            consumers_behind.append(
                {
                    "module": consumer,
                    "id": vintage.id,
                    "minimum": vintage.minimum,
                    "manual_adoption_steps": list(vintage.manual_adoption_steps),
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
        "Cannot record generated-project contract adoption: a step "
        "target or package proof does not carry the declared change.",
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
    pending_dependencies: Iterable[str] = (),
) -> frozenset[str]:
    """Return unrecorded informational/verified-manual steps a plain run records."""
    adopted = set(state.project.adopted_contract_steps or ())
    recordable_manual = set(
        _recordable_manual_step_ids(
            state,
            steps,
            project_path,
            writes_managed_files=writes_managed_files,
            pending_dependencies=pending_dependencies,
        )
    )
    return frozenset(
        step.id
        for step in steps
        if step.id not in adopted
        and (step.step_class == "informational" or step.id in recordable_manual)
    )


def _filter_mechanical_steps(
    steps_behind: list[dict[str, object]],
    allow_mechanical_steps: bool,
    applied_mechanical_classes: frozenset[str] | None,
) -> list[dict[str, object]]:
    """Drop the mechanical steps a plain apply/update writes itself."""
    if not allow_mechanical_steps:
        return steps_behind
    applied_classes = applied_mechanical_classes or MECHANICAL_CONTRACT_STEP_CLASSES
    return [
        entry for entry in steps_behind if entry.get("class") not in applied_classes
    ]


def _filter_satisfied_package_steps(
    steps_behind: list[dict[str, object]],
    declared_steps: Sequence[ProjectContractStep],
    project_path: Path | None,
    pending_dependencies: Iterable[str] = (),
    *,
    package_sync_pending: bool = False,
) -> list[dict[str, object]]:
    """Drop package steps this run can prove or will establish, naming the rest.

    A step drops when its effective pin state already proves it.  When
    *package_sync_pending* the run will sync and install, so a step whose
    declared bounds admit its minimum (including a pin the pending sync
    will add) also drops; recording after that work re-proves it.  On a
    path that cannot establish the effective state (no-delta apply,
    deploy) the step stays and carries its proof problems for the
    refusal message.
    """
    if project_path is None:
        return steps_behind
    package_entries = [
        entry for entry in steps_behind if entry.get("class") == "package"
    ]
    if not package_entries:
        return steps_behind
    dropped = set(_satisfied_package_step_ids(declared_steps, project_path))
    if package_sync_pending:
        dropped |= set(
            _satisfied_declared_package_step_ids(
                declared_steps,
                project_path,
                pending_dependencies=pending_dependencies,
            )
        )
    remaining_ids = {entry["id"] for entry in package_entries} - dropped
    problems_by_id = (
        _package_proof_problems_by_id(
            [step for step in declared_steps if step.id in remaining_ids],
            project_path,
        )
        if remaining_ids
        else {}
    )
    filtered: list[dict[str, object]] = []
    for entry in steps_behind:
        if entry.get("id") in dropped:
            continue
        problems = problems_by_id.get(str(entry.get("id")), ())
        if entry.get("class") == "package" and problems:
            entry = {**entry, "proof_problems": list(problems)}
        filtered.append(entry)
    return filtered


def _filter_automatic_steps(
    steps_behind: list[dict[str, object]],
    declared_steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    project_path: Path | None,
    *,
    writes_managed_files: bool,
    records_verified_steps: bool,
    pending_dependencies: Iterable[str] = (),
) -> list[dict[str, object]]:
    """Drop steps the run records automatically without a flag."""
    if not records_verified_steps:
        return steps_behind
    automatic_steps = (
        _automatic_step_ids(
            declared_steps,
            state,
            project_path,
            writes_managed_files=writes_managed_files,
            pending_dependencies=pending_dependencies,
        )
        if project_path is not None
        else frozenset(
            step.id for step in declared_steps if step.step_class == "informational"
        )
    )
    return [entry for entry in steps_behind if entry.get("id") not in automatic_steps]


def _raise_adopted_check_failures(
    state: QuickScaleState,
    declared_steps: Sequence[ProjectContractStep],
    project_path: Path | None,
    manifests: Mapping[str, ModuleManifest] | None,
    *,
    confirming: bool,
    acknowledged: bool,
    writes_managed_files: bool,
) -> None:
    """Refuse a recorded step whose declared safety check no longer verifies."""
    if project_path is None:
        return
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


def _print_behind_steps(
    steps_behind: list[dict[str, object]],
    consumers_behind: list[dict[str, object]],
    operation: str,
) -> None:
    """Print the contract-vintage gap that blocks *operation*."""
    click.secho(
        f"\n❌ Cannot run {operation}: unadopted contract requirements remain.",
        fg="red",
        err=True,
        bold=True,
    )
    for entry in steps_behind:
        if entry.get("class") == "package":
            click.echo(
                f"  • generated project ({entry['id']}) requires quickscale-core"
                f" and quickscale-ui >= {entry['package_minimum']}",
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
        for problem in cast(list[str], entry.get("proof_problems", [])):
            click.echo(f"    - {problem}", err=True)
    for entry in consumers_behind:
        detail = (
            f"adoption step {entry['id']} (introduced in {entry['minimum']})"
            " is not recorded"
            if entry.get("id")
            else f"requires project_contract >= {entry['minimum']}"
        )
        click.echo(f"  • {entry['module']} {detail}", err=True)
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


def _report_failed_checks(failures: Sequence[ContentCheckResult]) -> None:
    """Name each step that did not verify and stayed unrecorded."""
    click.secho(
        "⚠️  These steps did not verify:",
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


def _confirmed_selected_ids(
    steps: Sequence[ProjectContractStep],
    failed_step_ids: set[str],
    applied_mechanical: frozenset[str],
    project_path: Path,
) -> set[str]:
    """Return the step ids a confirmation records."""
    selected_ids = {
        step.id
        for step in steps
        if step.step_class == "informational" or step.step_class in applied_mechanical
    }
    # Manual steps record only while verified; package steps only while the
    # effective pin state proves them. Failures stay outstanding with the flag.
    selected_ids.update(
        step.id
        for step in steps
        if step.step_class == "manual" and step.id not in failed_step_ids
    )
    selected_ids.update(_satisfied_package_step_ids(steps, project_path))
    return selected_ids


def declared_check_target_paths(
    package: str | None,
    project_contract: str | None = None,
) -> tuple[str, ...]:
    """Return the declared contract-check targets that stay inside the project.

    Deploy admits these bytes with its other inputs; unsafe or retired-only
    targets are skipped so they cannot refuse a supported deployment.
    """
    vintage = load_project_contract_vintage()
    paths: list[str] = []
    for step in active_contract_steps(
        vintage.steps, project_contract, vintage.direct_upgrade_floor
    ):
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


def _active_declared_steps(
    state: QuickScaleState,
    project_steps: Sequence[ProjectContractStep] | None,
) -> tuple[ProjectContractStep, ...]:
    """Return the active declared steps; an explicit set is used as given."""
    if project_steps is not None:
        return tuple(project_steps)
    vintage = load_project_contract_vintage()
    return active_contract_steps(
        vintage.steps,
        state.project.project_contract,
        vintage.direct_upgrade_floor,
    )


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
    steps = _active_declared_steps(state, project_steps)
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
    steps = _active_declared_steps(state, project_steps)
    return tuple(
        step_id
        for step_id in _satisfied_package_step_ids(steps, project_path)
        if step_id not in adopted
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
    steps = _active_declared_steps(state, project_steps)
    automatic = _automatic_step_ids(
        steps,
        state,
        project_path,
        writes_managed_files=True,
    )
    return tuple(step.id for step in steps if step.id in automatic)
