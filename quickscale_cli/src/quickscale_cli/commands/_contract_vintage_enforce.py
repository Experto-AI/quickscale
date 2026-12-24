"""Enforcement entry points for generated-project contract vintages.

Leaf implementation of :mod:`quickscale_cli.commands.contract_vintage`:
the recorded-failure reports and the preflight enforcement the facade
re-exports, keeping the facade (adoption recording) under the file-size
limit without changing its import surface.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import cast

import click

from quickscale_core.contracts.adoption_checks import (
    ContentCheckResult,
    recorded_content_check_failures as _recorded_content_check_failures,
    recorded_package_proof_failures as _recorded_package_proof_failures,
)
from quickscale_core.manifest import (
    ContractVintage,
    ModuleManifest,
    ProjectContractStep,
)
from quickscale_core.schema.state_schema import QuickScaleState

from quickscale_cli.commands._contract_vintage_support import (
    _filter_automatic_steps,
    _filter_mechanical_steps,
    _filter_satisfied_package_steps,
    _format_adopted_check_failures,
    _print_behind_steps,
    _print_below_direct_upgrade_floor,
    _raise_adopted_check_failures,
    adoption_floor_window_steps,
    check_contract_vintage,
    lock_absent_by_skip,
    direct_upgrade_floor_below,
    load_declared_project_steps,
    load_direct_upgrade_floor,
    load_shipped_contract_manifests,
)
from quickscale_cli.commands._contract_vintage_tokens import (
    ContractTokenCredit,
    contract_token_credit,
    credited_step_ids,
    declared_module_vintage_entries,
)
from quickscale_cli.commands._sealed_proof_provider import _sealed_proof_provider


def _recorded_step_failures(
    state: QuickScaleState | None,
    project_path: Path,
    *,
    package_proof: bool,
    steps: Sequence[ProjectContractStep],
    declaration_steps: Sequence[ProjectContractStep] | None = None,
    module_vintages: Sequence[tuple[str, ContractVintage]] = (),
) -> tuple[ContentCheckResult, ...]:
    """Return recorded steps of one kind whose current check no longer verifies.

    *steps* are the caller's active steps; *declaration_steps* is its full
    declaration for unique-alias qualification; recorded ids are reported,
    never removed.
    """
    if state is None:
        return ()
    credit = contract_token_credit(
        state.project.adopted_contract_steps,
        tuple(declaration_steps) if declaration_steps is not None else tuple(steps),
        module_vintages,
    )
    adopted = credited_step_ids(steps, credit)
    if package_proof:
        return _recorded_package_proof_failures(
            steps, project_path, adopted_steps=adopted
        )
    return _recorded_content_check_failures(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=adopted,
        sealed_proof_provider=_sealed_proof_provider(project_path, state.modules),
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

    With *allow_mechanical_steps*, an unadopted mechanical step does not block
    an apply/update run: the command writes it and records it after the
    deterministic write succeeds.  *applied_mechanical_classes* narrows that
    set to the classes the project can actually write; a region step stays
    blocking while an existing region file lacks its marker pair, because the
    sync cannot refresh it.  A ``package`` step whose effective pin state
    proves it, or whose declared bounds admit it on a sync-pending run,
    never blocks.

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

    full_steps = (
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
    declared_steps = adoption_floor_window_steps(full_steps, state, resolved_floor)
    declared_vintages = declared_module_vintage_entries(manifests, requirements)
    credit: ContractTokenCredit = contract_token_credit(
        state.project.adopted_contract_steps,
        full_steps,
        tuple(declared_vintages.items()),
    )
    resolved_adopted = credited_step_ids(declared_steps, credit)
    diagnostics = check_contract_vintage(
        state.project.project_contract,
        manifests,
        requirements=requirements,
        project_steps=full_steps,
        adopted_steps=state.project.adopted_contract_steps,
        direct_upgrade_floor=resolved_floor,
        installed_modules=frozenset(state.modules),
    )
    allowed_step_ids = {step.id for step in declared_steps}
    steps_behind = [
        entry
        for entry in cast(list[dict[str, object]], diagnostics["project_steps_behind"])
        if entry.get("id") in allowed_step_ids
    ]
    consumers_behind = cast(list[dict[str, object]], diagnostics["modules_behind"])
    steps_behind = _filter_mechanical_steps(
        steps_behind, allow_mechanical_steps, applied_mechanical_classes
    )
    # A package-only step whose declared lockstep bounds admit its minimum
    # never blocks a command: the change ships inside the lockstep packages
    # and no project file carries it.  Recording after the command's sync
    # re-proves it from the resolved lock and installed distributions, and
    # status still lists it until then.
    steps_behind = _filter_satisfied_package_steps(
        steps_behind,
        declared_steps,
        project_path,
        pending_dependencies=pending_dependencies,
        package_sync_pending=package_sync_pending,
    )
    steps_behind = _filter_automatic_steps(
        steps_behind,
        declared_steps,
        state,
        project_path,
        writes_managed_files=writes_managed_files,
        records_verified_steps=records_verified_steps,
        pending_dependencies=pending_dependencies,
        credit=credit,
    )
    _raise_adopted_check_failures(
        state,
        declared_steps,
        project_path,
        manifests,
        confirming=confirming,
        acknowledged=acknowledged,
        writes_managed_files=writes_managed_files,
        credit=credit,
    )
    if not steps_behind and not consumers_behind:
        if (
            check_recorded_package_proof
            and project_path is not None
            and not package_sync_pending
            and not lock_absent_by_skip(project_path)
        ):
            # A path that cannot install cannot repair a recorded package
            # step, so its broken effective proof refuses here (flag policy
            # mirrors adopted manual checks); history stays recorded.
            package_failures = _recorded_package_proof_failures(
                declared_steps,
                project_path,
                adopted_steps=resolved_adopted,
            )
            if package_failures and (confirming or not acknowledged):
                raise click.ClickException(
                    _format_adopted_check_failures(package_failures)
                )
        return

    if acknowledged:
        click.secho(
            f"⚠️  Contract-vintage gap explicitly acknowledged for {operation}.",
            fg="yellow",
            err=True,
        )
        return

    _print_behind_steps(steps_behind, consumers_behind, operation)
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
    package_sync_pending: bool = False,
    check_recorded_package_proof: bool = False,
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
        package_sync_pending=package_sync_pending,
        check_recorded_package_proof=check_recorded_package_proof,
    )
