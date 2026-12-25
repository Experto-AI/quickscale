"""Dual-read recorded-token resolution for generated-project contract steps.

A recorded adoption token is either a step's legacy id or its release-keyed
version key.  A legacy id credits an obligation only while it is unique
across the declaration; a version key names exactly one obligation.  Token
resolution stays pure over loaded declarations and state values, while the
completion predicate also reads project proof.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

import click

from quickscale_core.contracts.adoption_checks import recorded_package_proof_failures
from quickscale_core.contracts.adoption_verification import (
    confirmed_content_failures,
    derive_contract_version,
    merged_contract_version,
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
from quickscale_cli.commands._sealed_proof_provider import _sealed_proof_provider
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


def confirmed_target_contract(
    current: str | None,
    steps: Sequence[ProjectContractStep],
    complete: bool,
) -> str | None:
    """Return the vintage to record, never moving a newer one backwards."""
    if not steps or not complete:
        return current
    recorded = max(steps, key=lambda step: parse_version_tuple(step.minimum)).minimum
    if current is not None and parse_version_tuple(current) > parse_version_tuple(
        recorded
    ):
        return current
    return recorded


def module_vintage_minting_allowed(
    state: QuickScaleState,
    current: str | None,
    target_contract: str | None,
    complete: bool,
    direct_upgrade_floor: str | None,
) -> bool:
    """Return whether a completed confirmation may mint module vintages.

    Completion is the evidence: every applicable project step is credited
    or verified on this run, so a recorded marker or a covering scalar
    alone never mints — without completion minting stays off. A stored
    scalar that lags the declared vintage does not block minting once
    the marker is known, whether it advances on this confirmation or
    already sits at the target: a missing module token can cause the
    lag, and blocking on it would leave that module pending through
    every later confirmation.
    An unknown marker with a present, non-covering scalar at or above
    the floor still blocks: the project itself is not recorded yet, so
    this confirmation records the project steps first and a later
    confirmation mints the module independently.
    """
    if not complete:
        return False
    stored = state.project.contract_version
    if not isinstance(stored, str):
        return True
    if contract_completion_recorded(state, target_contract):
        return True
    below_floor = direct_upgrade_floor is not None and parse_version_tuple(
        stored
    ) < parse_version_tuple(direct_upgrade_floor)
    if below_floor:
        return True
    return isinstance(current, str)


def automatic_completion_advances(
    state: QuickScaleState,
    full_steps: Sequence[ProjectContractStep],
    window_steps: Sequence[ProjectContractStep],
    project_path: Path,
    credited_ids: Iterable[str],
    direct_upgrade_floor: str | None,
) -> bool:
    """Return whether the automatic recorder can advance marker or scalar."""
    resolved = state_with_resolved_adoption(state, credited_ids)
    _, adopted_failures = confirmed_content_failures(
        window_steps,
        resolved,
        project_path,
        sealed_proof_provider=_sealed_proof_provider(project_path, state.modules),
    )
    if adopted_failures or recorded_package_proof_failures(
        window_steps, project_path, adopted_steps=credited_ids
    ):
        return False
    current = state.project.project_contract
    target = confirmed_target_contract(current, window_steps, True)
    if not contract_completion_recorded(state, target) and target != current:
        return True
    entries = shipped_declaration_vintage_entries()
    tagged_vintages = tuple(
        replace(
            vintage,
            module=vintage.module or module_name,
            version_key=module_vintage_version_key(module_name, vintage),
        )
        for module_name, vintage in entries
    )
    derived = derive_contract_version(
        full_steps,
        tagged_vintages,
        recorded_steps=state.project.adopted_contract_steps or (),
        installed_modules=state.modules,
        direct_upgrade_floor=direct_upgrade_floor,
    )
    stored = state.project.contract_version
    merged = merged_contract_version(
        stored if isinstance(stored, str) else None, derived
    )
    return merged != stored


def adoption_version_keys(
    legacy_ids: Iterable[str],
    steps: Sequence[ProjectContractStep],
    module_vintages: Iterable[tuple[str, ContractVintage]] = (),
) -> list[str]:
    """Return release-keyed tokens for recorded legacy ids, preserving order."""
    step_keys = {step.id: project_step_version_key(step) for step in steps}
    module_keys = {
        vintage.id: module_vintage_version_key(module_name, vintage)
        for module_name, vintage in module_vintages
        if vintage.id
    }
    tokens: list[str] = []
    for legacy_id in legacy_ids:
        token = step_keys.get(legacy_id) or module_keys.get(legacy_id)
        if token is None:
            raise click.ClickException(
                f"Cannot resolve the release-keyed contract token for {legacy_id!r}."
            )
        tokens.append(token)
    return tokens


def record_contract_version(
    state: QuickScaleState,
    steps: Sequence[ProjectContractStep],
    recorded_tokens: Sequence[str],
    module_vintages: Sequence[tuple[str, ContractVintage]] | None = None,
    *,
    direct_upgrade_floor: str | None = None,
    failed_step_ids: Iterable[str] = (),
    unresolved_step_ids: Iterable[str] = (),
) -> bool:
    """Persist the monotonic completion scalar for recorded tokens; report change.

    *failed_step_ids* names obligations whose proof failed on this run; their
    recorded tokens stay in state but do not credit a release here, so the
    scalar never advances through an unverified applicable release.
    *unresolved_step_ids* names every step whose check failed on this run;
    while one of them sits below the direct-upgrade floor, advancing the
    scalar would retire it from the absent-marker enforcement window, so
    the scalar stays until the witness is repaired.
    """
    entries = (
        tuple(module_vintages)
        if module_vintages is not None
        else shipped_declaration_vintage_entries()
    )
    tagged_vintages = tuple(
        replace(
            vintage,
            module=vintage.module or module_name,
            version_key=module_vintage_version_key(module_name, vintage),
        )
        for module_name, vintage in entries
    )
    recorded_contract = getattr(state.project, "project_contract", None)
    if (
        isinstance(recorded_contract, str)
        and direct_upgrade_floor is not None
        and parse_version_tuple(recorded_contract)
        < parse_version_tuple(direct_upgrade_floor)
    ):
        return False
    failed = set(failed_step_ids)
    if failed:
        blocked_tokens = {
            token
            for step in steps
            if step.id in failed
            for token in (step.id, project_step_version_key(step))
        }
        recorded_tokens = [
            token for token in recorded_tokens if token not in blocked_tokens
        ]
    derived = derive_contract_version(
        steps,
        tagged_vintages,
        recorded_steps=recorded_tokens,
        installed_modules=state.modules,
        direct_upgrade_floor=direct_upgrade_floor,
    )
    stored = getattr(state.project, "contract_version", None)
    merged = merged_contract_version(
        stored if isinstance(stored, str) else None, derived
    )
    if merged == stored:
        return False
    unresolved = set(unresolved_step_ids)
    if unresolved and direct_upgrade_floor is not None:
        floor = parse_version_tuple(direct_upgrade_floor)
        if any(
            step.id in unresolved and parse_version_tuple(step.minimum) < floor
            for step in steps
        ):
            return False
    state.project.contract_version = merged
    return True


def automatic_recorded_ids(
    steps: Sequence[ProjectContractStep],
    step_classes: frozenset[str],
    automatic: frozenset[str],
    package_ids: set[str],
    adopted_before: list[str],
    credited_ids: Iterable[str] = (),
) -> tuple[list[str], list[str]]:
    """Return the new legacy ids and adopted tokens an automatic run records."""
    credited = set(credited_ids)
    new_steps = [
        step
        for step in steps
        if step.id not in credited
        and (
            step.step_class in step_classes
            or step.step_class == "informational"
            or step.id in automatic
            or step.id in package_ids
        )
    ]
    recorded_ids = [step.id for step in new_steps]
    recorded_tokens = [project_step_version_key(step) for step in new_steps]
    return recorded_ids, union_recorded_tokens(adopted_before, recorded_tokens)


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
