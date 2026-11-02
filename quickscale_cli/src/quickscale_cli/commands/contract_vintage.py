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
) -> None:
    """Refuse an operation when upgradable code outruns generated files.

    With *allow_mechanical_steps*, an unadopted mechanical step does not block
    an apply/update run: the command writes it and records it after the
    deterministic write succeeds.  *applied_mechanical_classes* narrows that
    set to the classes the project can actually write; a region step stays
    blocking while an existing region file lacks its marker pair, because the
    sync cannot refresh it.  A ``manual`` or ``informational`` step still
    blocks, as does every module vintage requirement.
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
        f"adoption in .quickscale/state.yml, or with "
        f"{ACKNOWLEDGE_CONTRACT_VINTAGE_OPTION} to acknowledge the compatibility "
        "boundary for this invocation only.",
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
    )


@dataclass(frozen=True)
class _ContractAdoption:
    """The in-memory adoption outcome, reported by the caller after its save."""

    target_contract: str | None
    adopted_steps: tuple[str, ...]
    recorded_steps: tuple[str, ...]
    already_recorded: bool
    mechanical_only: bool = False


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


def apply_contract_adoption(
    state: QuickScaleState | None,
    *,
    step_classes: frozenset[str] | None = None,
) -> _ContractAdoption | None:
    """Apply the declared project vintage to in-memory state.

    Without *step_classes*, this is the explicit confirmation: it records every
    declared project step id and every installed module's vintage id, and
    advances ``project_contract`` to the highest declared minimum.  With
    *step_classes*, it records only the declared project steps of those classes
    and leaves the vintage unchanged, because the remaining manual and
    informational steps are still behind.  Callers that own the save report
    the result with :func:`report_contract_adoption`.
    """
    if not isinstance(state, QuickScaleState):
        return None

    steps = load_declared_project_steps()
    selected_project_steps = [
        step
        for step in steps
        if step_classes is None or step.step_class in step_classes
    ]
    recorded_ids = (
        declared_adoption_step_ids(state.modules)
        if step_classes is None
        else [step.id for step in selected_project_steps]
    )
    adopted_before = list(state.project.adopted_contract_steps or ())
    adopted_set = set(adopted_before)
    newly_recorded = tuple(
        step_id for step_id in recorded_ids if step_id not in adopted_set
    )
    # Union with the previously recorded ids: an older CLI confirming a newer
    # project's state must not discard ids it does not declare.
    adopted = list(dict.fromkeys([*adopted_before, *recorded_ids]))
    current = state.project.project_contract
    target_contract: str | None

    if step_classes is None:
        recorded = declared_project_vintage(steps)
        target_contract = recorded
        # Never move a recorded vintage backwards: a newer state read by an
        # older CLI keeps its greater contract while still recording the ids.
        if current is not None and parse_version_tuple(current) > parse_version_tuple(
            recorded
        ):
            target_contract = current
        already_recorded = (
            not newly_recorded
            and current is not None
            and parse_version_tuple(current) >= parse_version_tuple(recorded)
        )
    else:
        target_contract = current
        already_recorded = not newly_recorded

    if already_recorded:
        return _ContractAdoption(
            target_contract=target_contract,
            adopted_steps=tuple(adopted),
            recorded_steps=(),
            already_recorded=True,
            mechanical_only=step_classes is not None,
        )

    if step_classes is None:
        state.project.project_contract = target_contract
    state.project.adopted_contract_steps = adopted
    return _ContractAdoption(
        target_contract=target_contract,
        adopted_steps=tuple(adopted),
        recorded_steps=newly_recorded,
        already_recorded=False,
        mechanical_only=step_classes is not None,
    )


def report_contract_adoption(adoption: _ContractAdoption) -> str | None:
    """Print the outcome of an adoption applied to already-saved state."""
    if adoption.already_recorded:
        if adoption.mechanical_only:
            return adoption.target_contract
        click.secho(
            f"✅ Project contract already recorded as {adoption.target_contract}.",
            fg="green",
        )
        return adoption.target_contract

    if adoption.mechanical_only:
        click.secho(
            "✅ Applied generated-project contract steps: "
            + ", ".join(adoption.recorded_steps),
            fg="green",
        )
        return adoption.target_contract

    click.secho(
        f"✅ Recorded generated-project contract adoption: {adoption.target_contract}",
        fg="green",
    )
    click.echo(f"   Adopted steps: {', '.join(adoption.adopted_steps)}")
    return adoption.target_contract


def record_contract_adoption(
    state: QuickScaleState | None,
    project_path: Path,
    *,
    step_classes: frozenset[str] | None = None,
) -> str | None:
    """Record the declared project vintage after the user confirms adoption.

    Advances ``project_contract`` in ``.quickscale/state.yml`` and records
    every declared adoption step id, so a project that has adopted every step
    no longer needs the per-invocation acknowledgement flag and a project
    generated before a step existed cannot pass on a shared version alone.
    With *step_classes*, only those mechanical steps are recorded and the
    vintage is left unchanged (SA336b).
    """
    if state is None:
        return None
    adoption = apply_contract_adoption(state, step_classes=step_classes)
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


def apply_mechanical_contract_adoption(
    state: QuickScaleState | None,
    project_path: Path,
) -> _ContractAdoption | None:
    """Apply only the mechanical steps this project's write actually covered."""
    return apply_contract_adoption(
        state,
        step_classes=applied_mechanical_step_classes(project_path),
    )


def record_mechanical_contract_adoption(
    state: QuickScaleState | None,
    project_path: Path,
) -> str | None:
    """Record only the mechanical steps the deterministic write applied."""
    return record_contract_adoption(
        state,
        project_path,
        step_classes=applied_mechanical_step_classes(project_path),
    )


def record_confirmed_adoption(project_path: Path, *, operation: str) -> str | None:
    """Reload current state under the advisory lock, then record adoption.

    Recording from a state object loaded before the command's own preflight
    could overwrite a concurrent locked change, so the write re-reads the
    authoritative state while holding the project lock.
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
        return record_contract_adoption(state, project_path)
    finally:
        lock.release()
