"""Content-check verification for generated-project contract adoption.

The helpers here decide which unadopted manual checks a writing command may
defer until after its deterministic write, and which ones must refuse before
mutation.  They combine the core contract declaration, the managed-file path
set, and the region renderer, so the CLI adoption facade stays small and names
no verification mechanism of its own.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from quickscale_core.contracts._adoption_applicability import (
    applicable_project_steps as applicable_project_steps,
    step_applies_to_installed_modules as step_applies_to_installed_modules,
)
from quickscale_core.contracts._adoption_derivation import (
    derive_contract_version as derive_contract_version,
    effective_contract_version as effective_contract_version,
    merged_contract_version as merged_contract_version,
    pending_contract_steps as pending_contract_steps,
    qualifying_legacy_aliases as qualifying_legacy_aliases,
    recorded_token_credits as recorded_token_credits,
)
from quickscale_core.contracts.adoption_checks import (
    CHECK_FAILED,
    ContentCheckResult,
    check_contract_content,
    failed_content_checks,
    package_proof_problems_by_id,
)
from quickscale_core.contracts._adoption_modes import (
    SealedModuleProofProvider,
    _dependency_range,
    _shared_range_has_version,
    _version_tuple,
)
from quickscale_core.generator.project_blocks import (
    REGION_MARKERS_PRESENT,
    REGIONS,
    inspect_project_block_regions,
    render_project_block_content,
)
from quickscale_core.manifest import ProjectContractStep
from quickscale_core.project_state_hashes import resolve_managed_file_paths
from quickscale_core.schema.state_schema import QuickScaleState


def recorded_lockstep_failures(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
    adopted_steps: Iterable[str] = (),
    sealed_proof_provider: SealedModuleProofProvider | None = None,
) -> tuple[ContentCheckResult, ...]:
    """Return recorded lockstep dependency proofs that no longer verify."""
    adopted = set(adopted_steps)
    failures: list[ContentCheckResult] = []
    for step in steps:
        if (
            step.step_class != "manual"
            or step.id not in adopted
            or step.content_check is None
        ):
            continue
        for target in step.content_check.targets:
            if target.toml_lockstep_dependency is None:
                continue
            lockstep_step = replace(
                step,
                content_check=replace(step.content_check, targets=(target,)),
            )
            failures.extend(
                result
                for result in check_contract_content(
                    lockstep_step,
                    project_path,
                    package=package,
                    installed_modules=installed_modules,
                    sealed_proof_provider=sealed_proof_provider,
                )
                if not result.passed
            )
    return tuple(failures)


def lockstep_pair_satisfies(
    core_value: object,
    dependency_value: object,
    *,
    required_release: str | None = None,
) -> bool:
    """Return whether a candidate lockstep pair satisfies the recorder proof.

    Both entries must carry usable declared version ranges, the ranges must
    overlap, and when *required_release* is given a shared version must admit
    it — the same adjudication ``toml_lockstep_dependency_problem`` applies to
    a declared declaration, applied to one candidate value before it is
    written.  Malformed or versionless entries fail closed.
    """
    core_range, core_problem = _dependency_range(core_value)
    dependency_range, dependency_problem = _dependency_range(dependency_value)
    if (
        core_problem is not None
        or dependency_problem is not None
        or core_range is None
        or dependency_range is None
    ):
        return False
    if not _shared_range_has_version(core_range, dependency_range):
        return False
    if required_release is None:
        return True
    release = _version_tuple(required_release)
    return release is not None and _shared_range_has_version(
        core_range, dependency_range, release
    )


def rewritten_region_texts(
    state: QuickScaleState,
    *,
    module_names: Iterable[str] | None = None,
) -> dict[tuple[str, str], str]:
    """Return the region body text an apply/update sync writes per region.

    The region sync replaces only the marker-delimited bodies; the lines
    around them stay user-owned.  Rendering the same content the sync will
    write lets the preflight defer a check only when the pending write can
    actually satisfy it.  *module_names* covers the configured set an apply is
    adding before it is recorded in state.
    """
    names = sorted(
        set(module_names) if module_names is not None else set(state.modules)
    )
    options = {
        name: dict(module.options) if isinstance(module.options, Mapping) else {}
        for name, module in state.modules.items()
        if name in names
    }
    content = render_project_block_content(
        names,
        options,
        package_name=state.project.package,
    )
    return {
        (region.relative_path, region.title): getattr(
            content, region.content_attribute, ""
        )
        for region in REGIONS
    }


def present_region_markers(project_path: Path) -> frozenset[tuple[str, str]]:
    """Return the regions whose marker pair the sync can refresh."""
    return frozenset(
        (inspection.relative_path, inspection.title)
        for inspection in inspect_project_block_regions(project_path)
        if inspection.state == REGION_MARKERS_PRESENT
    )


def _repairable_by_region(
    failure: ContentCheckResult,
    *,
    rendered_regions: Mapping[tuple[str, str], str],
    present_regions: frozenset[tuple[str, str]],
) -> bool:
    """Return whether a pending region sync restores *failure*'s target text."""
    alternatives = failure.contains_any or (
        (failure.contains,) if failure.contains is not None else ()
    )
    if not alternatives:
        return False
    return any(
        region.relative_path == failure.path
        and (region.relative_path, region.title) in present_regions
        and any(
            alternative in rendered_regions[(region.relative_path, region.title)]
            for alternative in alternatives
        )
        for region in REGIONS
    )


def _deferred_by_deterministic_write(
    failure: ContentCheckResult,
    *,
    managed_paths: frozenset[str],
    rendered_regions: Mapping[tuple[str, str], str],
    present_regions: frozenset[tuple[str, str]],
    pending_dependencies: frozenset[str] = frozenset(),
) -> bool:
    """Return whether the pending apply/update write can satisfy *failure*.

    An embedded module's source is installed by the update, a managed file is
    rewritten wholesale, and a region target is deferred only while its
    declared text falls inside a region body whose marker pair exists and the
    sync therefore refreshes; a ``managed_region`` failure declares no text
    alternative and is never deferred to a region sync.  A missing root Poetry dependency is deferred
    when the caller's shipped declaration for the pending dependency sync
    names that dependency, because the sync adds it before the recorder
    re-verifies the step; the post-write gate refuses a run whose sync did not
    actually satisfy the check.  A check on the user-owned lines around a
    region, or on a region whose markers are absent, is not deferred: the
    pending write cannot install it, so the preflight must refuse before
    mutation.  Each target is decided on its own, so a deferred target never
    masks another that the write cannot satisfy.
    """
    if failure.path.startswith("modules/"):
        return True
    if failure.path in managed_paths:
        return True
    if (
        failure.path == "pyproject.toml"
        and failure.toml_dependency is not None
        and failure.toml_dependency in pending_dependencies
    ):
        return True
    return _repairable_by_region(
        failure,
        rendered_regions=rendered_regions,
        present_regions=present_regions,
    )


def _without_deferred_failures(
    failures: tuple[ContentCheckResult, ...],
    state: QuickScaleState,
    project_path: Path,
    *,
    region_modules: Iterable[str] | None,
    adopted_steps: Iterable[str] = (),
    pending_dependencies: Iterable[str] = (),
) -> tuple[ContentCheckResult, ...]:
    """Drop the failures the pending deterministic write satisfies.

    An embedded module's own source is deferred for every step: an update
    pulls it after the preflight, and the recorder verifies it after that
    pull.  An unadopted managed-file or region target is deferred because the
    command writes it.  An **adopted** safety check is deferred only when a
    present region's rendered body demonstrably carries the required text: the
    region sync restores exactly that content, and the post-write check
    re-verifies it strictly.  An adopted managed file or a region whose render
    does not supply the text stays refusing, because the command's write
    cannot be assumed to restore it.
    """
    if not failures:
        return failures
    adopted = set(adopted_steps)
    pending_dependency_set = frozenset(pending_dependencies)
    managed_paths = frozenset(
        resolve_managed_file_paths(state.project.package, project_path)
    )
    rendered_regions = rewritten_region_texts(state, module_names=region_modules)
    present_regions = present_region_markers(project_path)

    def _deferred(failure: ContentCheckResult) -> bool:
        if failure.path.startswith("modules/"):
            return True
        if failure.step_id in adopted:
            return _repairable_by_region(
                failure,
                rendered_regions=rendered_regions,
                present_regions=present_regions,
            )
        return _deferred_by_deterministic_write(
            failure,
            managed_paths=managed_paths,
            rendered_regions=rendered_regions,
            present_regions=present_regions,
            pending_dependencies=pending_dependency_set,
        )

    return tuple(failure for failure in failures if not _deferred(failure))


def manual_content_failures(
    state: QuickScaleState,
    project_steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    writes_managed_files: bool,
    include_unadopted: bool,
    region_modules: Iterable[str] | None = None,
    sealed_proof_provider: SealedModuleProofProvider | None = None,
) -> tuple[ContentCheckResult, ...]:
    """Return the content checks a command boundary must refuse.

    An adopted step whose check declares ``requires_modules`` or names a
    target under ``modules/`` is always verified: a module-scoped contract
    can change with the installed module set while the id is recorded.
    Unadopted checks are returned only with *include_unadopted*, so a
    non-confirming run keeps the vintage-gap message instead of a
    content-check message.

    *writes_managed_files* drops a failure whose target the calling apply or
    update run is about to rewrite: a managed file, a present region body, or
    an embedded module's own source.  The recorder verifies those after the
    deterministic write, and an update's pull installs the module source
    whether or not the step is recorded.  An adopted module-scoped check is
    kept when its target is a managed file, or a region whose rendered body
    cannot supply the required text: the command's write cannot be assumed to
    restore those.  An adopted region check whose present body render does
    supply the text is deferred to that sync and re-verified afterwards.
    """
    steps = tuple(project_steps)
    adopted = set(state.project.adopted_contract_steps or ())
    failures = failed_content_checks(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=adopted,
        include_adopted_module_checks=True,
        sealed_proof_provider=sealed_proof_provider,
    )
    if not include_unadopted:
        failures = tuple(failure for failure in failures if failure.step_id in adopted)
    if writes_managed_files and failures:
        failures = _without_deferred_failures(
            failures,
            state,
            project_path,
            region_modules=region_modules,
            adopted_steps=adopted,
        )
    return failures


def recordable_manual_step_ids(
    state: QuickScaleState,
    project_steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    writes_managed_files: bool,
    region_modules: Iterable[str] | None = None,
    pending_dependencies: Iterable[str] = (),
    sealed_proof_provider: SealedModuleProofProvider | None = None,
) -> tuple[str, ...]:
    """Return unadopted manual steps an automatic run can record.

    A step is recordable when every applicable target already verifies, or
    when the pending deterministic write can install a failing target: an
    update's embedded-module pull, the apply/update managed-file and region
    sync, or a root dependency the pending dependency sync supplies.  A step
    whose target the run cannot rewrite stays out, so the automatic path
    records a claim only when the project carries it.  A well-formed
    sealed-module step whose module is absent is inapplicable and never
    recordable, even though its check reports not-applicable rather
    than failing.
    """
    steps = tuple(project_steps)
    adopted = set(state.project.adopted_contract_steps or ())
    failures = failed_content_checks(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=adopted,
        sealed_proof_provider=sealed_proof_provider,
    )
    if writes_managed_files and failures:
        failures = _without_deferred_failures(
            failures,
            state,
            project_path,
            region_modules=region_modules,
            pending_dependencies=pending_dependencies,
        )
    failed_step_ids = {failure.step_id for failure in failures}
    return tuple(
        step.id
        for step in steps
        if step.step_class == "manual"
        and step.id not in adopted
        and step.id not in failed_step_ids
        and step_applies_to_installed_modules(step, state.modules)
    )


def confirmed_content_failures(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    project_path: Path,
    *,
    sealed_proof_provider: SealedModuleProofProvider | None = None,
) -> tuple[tuple[ContentCheckResult, ...], tuple[ContentCheckResult, ...]]:
    """Return (unadopted failures, adopted failures) for a confirmation.

    Unadopted package steps report their proof problems as failures
    without being recorded; adopted package proof is distinguished at
    completion by the caller, not refused here.
    """
    adopted_set = set(state.project.adopted_contract_steps or ())
    failures = failed_content_checks(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=list(state.project.adopted_contract_steps or ()),
        include_adopted_module_checks=True,
        sealed_proof_provider=sealed_proof_provider,
    )
    adopted_failures = tuple(
        failure for failure in failures if failure.step_id in adopted_set
    )
    failed_checks = tuple(
        failure for failure in failures if failure.step_id not in adopted_set
    )
    unrecorded_package = [
        step
        for step in steps
        if step.step_class == "package" and step.id not in adopted_set
    ]
    failed_checks += tuple(
        ContentCheckResult(
            step_id=step_id,
            path="poetry.lock",
            outcome=CHECK_FAILED,
            reason="; ".join(problems),
        )
        for step_id, problems in package_proof_problems_by_id(
            unrecorded_package, project_path
        ).items()
    )
    return failed_checks, adopted_failures
