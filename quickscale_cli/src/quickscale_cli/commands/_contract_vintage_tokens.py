"""Dual-read recorded-token resolution for generated-project contract steps.

A recorded adoption token is either a step's legacy id or its release-keyed
version key.  A legacy id credits an obligation only while it is unique
across the declaration; a version key names exactly one obligation.  The
helpers stay pure over loaded declarations and state values.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import cast

import click

from quickscale_core.contracts.adoption_verification import (
    qualifying_legacy_aliases,
    recorded_token_credits,
)
from quickscale_core.manifest import (
    ContractVintage,
    ModuleManifest,
    ProjectContractStep,
    load_project_contract_vintage,
    parse_version_tuple,
)
from quickscale_core.schema.state_schema import QuickScaleState


def project_step_version_key(step: ProjectContractStep) -> str:
    """Return the step's version key, deriving it for constructed steps."""
    return step.version_key or f"{step.minimum}/{step.id}"


def module_vintage_version_key(module: str | None, vintage: ContractVintage) -> str:
    """Return a module vintage's version key, deriving it for manifest copies."""
    if vintage.version_key:
        return vintage.version_key
    module_name = vintage.module or module
    if module_name and vintage.id:
        return f"{vintage.minimum}/{module_name}/{vintage.id}"
    return ""


@dataclass(frozen=True)
class ContractTokenCredit:
    """Recorded-token credit decisions for a declaration's obligations."""

    tokens: frozenset[str]
    aliases: frozenset[str]

    def credits_step(self, step: ProjectContractStep) -> bool:
        """Return whether a recorded token credits *step*."""
        return recorded_token_credits(
            project_step_version_key(step),
            step.id,
            self.tokens,
            self.aliases,
        )

    def credits_vintage(self, module: str, vintage: ContractVintage) -> bool:
        """Return whether a recorded token credits a module vintage entry."""
        return recorded_token_credits(
            module_vintage_version_key(module, vintage),
            vintage.id or "",
            self.tokens,
            self.aliases,
        )


def contract_token_credit(
    recorded_tokens: Iterable[str] | None,
    steps: Sequence[ProjectContractStep],
    module_vintages: Iterable[tuple[str, ContractVintage]] = (),
) -> ContractTokenCredit:
    """Resolve recorded adoption tokens against the declaration's identities.

    *steps* is the full declaration, retired and superseded steps included;
    *module_vintages* pairs each module vintage with its module name so a
    manifest-synthesized copy derives the same version key as the loader.
    """
    tokens = frozenset(recorded_tokens or ())
    vintages = tuple(
        replace(
            vintage,
            module=vintage.module or module_name,
            version_key=module_vintage_version_key(module_name, vintage),
        )
        for module_name, vintage in module_vintages
    )
    try:
        aliases = qualifying_legacy_aliases(steps, vintages)
    except ValueError as error:
        raise click.ClickException(
            f"Unable to resolve the recorded generated-project contract steps: {error}"
        ) from error
    return ContractTokenCredit(tokens=tokens, aliases=aliases)


def declared_module_vintage_entries(
    manifests: Mapping[str, ModuleManifest] | None = None,
    requirements: Mapping[str, ContractVintage] | None = None,
) -> dict[str, ContractVintage]:
    """Return module vintages keyed by module from manifests and requirements."""
    entries: dict[str, ContractVintage] = {}
    for module_name, manifest in (manifests or {}).items():
        if manifest.contract_vintage is not None:
            entries[module_name] = manifest.contract_vintage
    entries.update(requirements or {})
    return entries


def shipped_declaration_vintage_entries() -> tuple[tuple[str, ContractVintage], ...]:
    """Return the shipped declaration's module-vintage entries."""
    try:
        vintage = load_project_contract_vintage()
    except Exception as error:
        raise click.ClickException(
            f"Unable to read the generated-project contract declaration: {error}"
        ) from error
    return tuple((entry.module or "", entry) for entry in vintage.module_vintages)


def credited_step_ids(
    steps: Iterable[ProjectContractStep],
    credit: ContractTokenCredit,
) -> frozenset[str]:
    """Return the legacy ids of steps a recorded token credits."""
    return frozenset(step.id for step in steps if credit.credits_step(step))


class _ResolvedProjectView:
    """Project view that overrides only the resolved adopted-step list."""

    def __init__(self, project: object, adopted_step_ids: list[str]) -> None:
        self._project = project
        self._adopted_step_ids = adopted_step_ids

    def __getattr__(self, name: str) -> object:
        if name == "adopted_contract_steps":
            return self._adopted_step_ids
        return getattr(self._project, name)


class _ResolvedStateView:
    """State view delegating every attribute but its resolved project view."""

    def __init__(self, state: object, adopted_step_ids: list[str]) -> None:
        self._state = state
        self.project = _ResolvedProjectView(getattr(state, "project"), adopted_step_ids)

    def __getattr__(self, name: str) -> object:
        return getattr(self._state, name)


def state_with_resolved_adoption(
    state: object,
    adopted_step_ids: Iterable[str],
) -> QuickScaleState:
    """Return a read-only view of *state* with resolved legacy adopted ids.

    Core check helpers compare legacy ids.  Dataclass states are copied;
    duck-typed test doubles delegate everything except the project's adopted
    list, so the caller's stored tokens stay unchanged.
    """
    adopted = list(adopted_step_ids)
    if isinstance(state, QuickScaleState):
        return replace(
            state,
            project=replace(
                state.project,
                adopted_contract_steps=adopted,
            ),
        )
    return cast(QuickScaleState, _ResolvedStateView(state, adopted))


def contract_completion_recorded(
    state: QuickScaleState,
    target_contract: str | None,
) -> bool:
    """Return whether the completion scalar already records *target_contract*."""
    completed = getattr(state.project, "contract_version", None)
    if not isinstance(completed, str) or target_contract is None:
        return False
    return parse_version_tuple(completed) >= parse_version_tuple(target_contract)


def union_recorded_tokens(
    adopted_before: Sequence[str],
    recorded_ids: Sequence[str],
) -> list[str]:
    """Union newly recorded ids onto existing tokens without reordering them."""
    if not recorded_ids:
        return list(adopted_before)
    return list(dict.fromkeys([*adopted_before, *recorded_ids]))


def automatic_recorded_ids(
    steps: Sequence[ProjectContractStep],
    step_classes: frozenset[str],
    automatic: frozenset[str],
    package_ids: set[str],
    adopted_before: list[str],
    credited_ids: Iterable[str] = (),
) -> tuple[list[str], list[str]]:
    """Return the new ids an automatic run records and the adopted list."""
    credited = set(credited_ids)
    recorded_ids = [
        step.id
        for step in steps
        if step.id not in credited
        and (
            step.step_class in step_classes
            or step.step_class == "informational"
            or step.id in automatic
            or step.id in package_ids
        )
    ]
    return recorded_ids, union_recorded_tokens(adopted_before, recorded_ids)


def module_ids_credited_by(
    credit: ContractTokenCredit,
    declaration_entries: Iterable[tuple[str, ContractVintage]],
    installed_modules: Iterable[str],
    module_ids: Iterable[str],
) -> frozenset[str]:
    """Return module vintage ids the recorded tokens credit."""
    installed = frozenset(installed_modules)
    by_id = {
        entry.id: (module_name, entry)
        for module_name, entry in declaration_entries
        if module_name in installed and entry.id
    }
    return frozenset(
        module_id
        for module_id in module_ids
        if module_id in by_id and credit.credits_vintage(*by_id[module_id])
    )
