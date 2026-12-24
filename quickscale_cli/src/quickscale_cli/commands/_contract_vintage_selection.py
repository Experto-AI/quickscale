"""Step selection for generated-project contract-vintage checks.

Split out of :mod:`quickscale_cli.commands._contract_vintage_support` so
the support helpers stay under the repository's file-size limit without
changing any import path: the automatic and unadopted failure selection,
the behind-step filters, the outstanding-module computation and the
confirmed-selection rule live here as leaf helpers over the core checks,
the token credit and the reporting formatters.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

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
    step_applies_to_installed_modules,
)
from quickscale_core.manifest import (
    MECHANICAL_CONTRACT_STEP_CLASSES,
    ContractVintage,
    ModuleManifest,
    ProjectContractStep,
)
from quickscale_core.schema.state_schema import QuickScaleState

from quickscale_cli.commands._contract_vintage_reporting import (
    _OutstandingModule as _OutstandingModule,
    _format_adopted_check_failures as _format_adopted_check_failures,
    _outstanding_module_lines as _outstanding_module_lines,
)
from quickscale_cli.commands._contract_vintage_tokens import (
    ContractTokenCredit,
    contract_token_credit,
    credited_step_ids,
    declared_module_vintage_entries,
    shipped_declaration_vintage_entries,
    state_with_resolved_adoption,
)
from quickscale_cli.commands._sealed_proof_provider import _sealed_proof_provider


def _unadopted_manual_failures(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    project_path: Path,
    *,
    credit: ContractTokenCredit | None = None,
) -> tuple[ContentCheckResult, ...]:
    """Return unrecorded manual steps whose declared check fails now."""
    if credit is None:
        credit = contract_token_credit(
            state.project.adopted_contract_steps,
            tuple(steps),
            shipped_declaration_vintage_entries(),
        )
    return failed_content_checks(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=credited_step_ids(steps, credit),
        sealed_proof_provider=_sealed_proof_provider(project_path, state.modules),
    )


def _automatic_step_ids(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    project_path: Path,
    *,
    writes_managed_files: bool,
    pending_dependencies: Iterable[str] = (),
    credit: ContractTokenCredit | None = None,
) -> frozenset[str]:
    """Return unrecorded informational/verified-manual steps a plain run records."""
    if credit is None:
        credit = contract_token_credit(
            state.project.adopted_contract_steps,
            tuple(steps),
            shipped_declaration_vintage_entries(),
        )
    recordable_manual = set(
        _recordable_manual_step_ids(
            state_with_resolved_adoption(state, credited_step_ids(steps, credit)),
            steps,
            project_path,
            writes_managed_files=writes_managed_files,
            pending_dependencies=pending_dependencies,
            sealed_proof_provider=_sealed_proof_provider(project_path, state.modules),
        )
    )
    return frozenset(
        step.id
        for step in steps
        if not credit.credits_step(step)
        and step_applies_to_installed_modules(step, state.modules)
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
    credit: ContractTokenCredit | None = None,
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
            credit=credit,
        )
        if project_path is not None
        else frozenset(
            step.id for step in declared_steps if step.step_class == "informational"
        )
    )
    return [entry for entry in steps_behind if entry.get("id") not in automatic_steps]


def _outstanding_modules(
    credit: ContractTokenCredit,
    declaration_vintages: Sequence[tuple[str, ContractVintage]],
    installed_modules: Iterable[str],
    minted_ids: Iterable[str] = (),
) -> tuple[_OutstandingModule, ...]:
    """Return installed modules no recorded or newly minted token credits."""
    minted = set(minted_ids)
    installed = set(installed_modules)
    return tuple(
        _OutstandingModule(
            module=module_name,
            vintage_id=vintage.id,
            adoption_steps=tuple(vintage.manual_adoption_steps),
        )
        for module_name, vintage in declaration_vintages
        if module_name in installed
        and vintage.id
        and vintage.id not in minted
        and not credit.credits_vintage(module_name, vintage)
    )


def _pending_module_recovery_lines(
    credit: ContractTokenCredit,
    installed_modules: Iterable[str],
) -> list[str]:
    """Return recovery lines for installed modules no recorded token credits."""
    return _outstanding_module_lines(
        _outstanding_modules(
            credit, shipped_declaration_vintage_entries(), installed_modules
        )
    )


def _raise_adopted_check_failures(
    state: QuickScaleState,
    declared_steps: Sequence[ProjectContractStep],
    project_path: Path | None,
    manifests: Mapping[str, ModuleManifest] | None,
    *,
    confirming: bool,
    acknowledged: bool,
    writes_managed_files: bool,
    credit: ContractTokenCredit | None = None,
) -> None:
    """Refuse a recorded step whose declared safety check no longer verifies."""
    if project_path is None:
        return
    if credit is None:
        credit = contract_token_credit(
            state.project.adopted_contract_steps,
            tuple(declared_steps),
            tuple(declared_module_vintage_entries(manifests).items()),
        )
    adopted_steps = credited_step_ids(declared_steps, credit)
    failures = _manual_content_failures(
        state_with_resolved_adoption(state, adopted_steps),
        declared_steps,
        project_path,
        writes_managed_files=writes_managed_files,
        include_unadopted=False,
        region_modules=(set(manifests) if manifests is not None else None),
        sealed_proof_provider=_sealed_proof_provider(project_path, state.modules),
    )
    adopted_failures = tuple(
        failure for failure in failures if failure.step_id in adopted_steps
    )
    if adopted_failures and (confirming or not acknowledged):
        raise click.ClickException(
            "\n".join(
                [
                    _format_adopted_check_failures(adopted_failures),
                    *_pending_module_recovery_lines(credit, state.modules),
                ]
            )
        )


def _confirmed_selected_ids(
    steps: Sequence[ProjectContractStep],
    failed_step_ids: set[str],
    applied_mechanical: frozenset[str],
    project_path: Path,
    installed_modules: Iterable[str] | None = None,
) -> set[str]:
    """Return the step ids a confirmation records.

    A step whose module is absent is inapplicable and never selected,
    even when its check reports not-applicable instead of failing.
    """

    applicable_steps = [
        step
        for step in steps
        if installed_modules is None
        or step_applies_to_installed_modules(step, installed_modules)
    ]
    selected_ids = {
        step.id
        for step in applicable_steps
        if step.step_class == "informational" or step.step_class in applied_mechanical
    }
    # Manual steps record only while verified; package steps only while the
    # effective pin state proves them. Failures stay outstanding with the flag.
    selected_ids.update(
        step.id
        for step in applicable_steps
        if step.step_class == "manual" and step.id not in failed_step_ids
    )
    selected_ids.update(_satisfied_package_step_ids(applicable_steps, project_path))
    return selected_ids
