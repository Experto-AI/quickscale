"""Content-check verification for generated-project contract adoption.

The helpers here decide which unadopted manual checks a writing command may
defer until after its deterministic write, and which ones must refuse before
mutation.  They combine the core contract declaration, the managed-file path
set, and the region renderer, so the CLI adoption facade stays small and names
no verification mechanism of its own.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from quickscale_core.contracts.adoption_checks import (
    CHECK_FAILED,
    ContentCheckResult,
    check_contract_content,
    failed_content_checks,
    package_proof_problems_by_id,
)
from quickscale_core.contracts._adoption_modes import (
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
from quickscale_core.manifest import (
    ContractVintage,
    ProjectContractStep,
    parse_version_tuple,
)
from quickscale_core.project_state_hashes import resolve_managed_file_paths
from quickscale_core.schema.state_schema import QuickScaleState


def recorded_lockstep_failures(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
    adopted_steps: Iterable[str] = (),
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
    sync therefore refreshes.  A missing root Poetry dependency is deferred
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


def without_sealed_delivery_failures(
    failures: Iterable[ContentCheckResult],
    proven_modules: Iterable[str],
) -> tuple[ContentCheckResult, ...]:
    """Drop failures a sealed-delivery proof already settled.

    A failure under ``modules/<name>/`` for a module whose final installed
    tree the caller proved equal to its sealed tree is delivery evidence,
    not a stale-copy witness: an upstream helper rename inside that tree
    must not keep the step outstanding at the boundary that ran the
    proof.  Failures outside a proven module — host actions in
    project-owned files, other modules, pin and package proofs — stay
    exactly as they were, so the proof never settles more than the module
    delivery it compared.  Callers use this only where a proof was
    computed for the current run (update finalization); other readers
    keep verifying the declared witness.
    """
    prefixes = tuple(f"modules/{name}/" for name in proven_modules)
    if not prefixes:
        return tuple(failures)
    return tuple(
        failure
        for failure in failures
        if not any(failure.path.startswith(prefix) for prefix in prefixes)
    )


def manual_content_failures(
    state: QuickScaleState,
    project_steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    writes_managed_files: bool,
    include_unadopted: bool,
    region_modules: Iterable[str] | None = None,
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
) -> tuple[str, ...]:
    """Return unadopted manual steps an automatic run can record.

    A step is recordable when every applicable target already verifies, or
    when the pending deterministic write can install a failing target: an
    update's embedded-module pull, the apply/update managed-file and region
    sync, or a root dependency the pending dependency sync supplies.  A step
    whose target the run cannot rewrite stays out, so the automatic path
    records a claim only when the project carries it.
    """
    steps = tuple(project_steps)
    adopted = set(state.project.adopted_contract_steps or ())
    failures = failed_content_checks(
        steps,
        project_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=adopted,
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
    )


def confirmed_content_failures(
    steps: Sequence[ProjectContractStep],
    state: QuickScaleState,
    project_path: Path,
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


# ---------------------------------------------------------------------------
# Contract version: recorded-token crediting, derivation, and pending steps
#
# The helpers below are pure functions of the loaded declaration, the
# installed module set, the recorded adoption tokens, and the caller's
# installed version.  They never read ``project_contract``: that scalar
# stays the independent direct-upgrade-floor discriminator (callers keep
# today's below-floor refusal and diagnostic window), while derivation
# here uses the at-floor applicable window.  Nothing here writes state;
# persistence happens only when a later locked write stores the scalar a
# caller derives through ``effective_contract_version``.


@dataclass(frozen=True)
class _ContractObligation:
    """One applicable step a recorded token can credit."""

    version_key: str
    legacy_id: str
    minimum: str
    subject: ProjectContractStep | ContractVintage


def _project_step_version_key(step: ProjectContractStep) -> str:
    """Return the step's version key, deriving it for constructed steps."""
    return step.version_key or f"{step.minimum}/{step.id}"


def _module_vintage_version_key(vintage: ContractVintage) -> str:
    """Return the module entry's version key, deriving it when unset."""
    if vintage.version_key:
        return vintage.version_key
    if vintage.module and vintage.id:
        return f"{vintage.minimum}/{vintage.module}/{vintage.id}"
    return ""


def _duplicate_names(names: Iterable[str]) -> list[str]:
    """Return the sorted names occurring more than once in *names*."""
    counts: dict[str, int] = {}
    for name in names:
        counts[name] = counts.get(name, 0) + 1
    return sorted(name for name, count in counts.items() if count > 1)


def _declared_version_keys(
    pairs: list[tuple[str, str]],
    vintages: list[ContractVintage],
) -> list[str]:
    """Return every declared version key, ID-less vintages included."""
    keys = [key for _name, key in pairs if key]
    for vintage in vintages:
        if not vintage.id:
            key = _module_vintage_version_key(vintage)
            if key:
                keys.append(key)
    return keys


def _legacy_ids_colliding_with_version_keys(
    pairs: list[tuple[str, str]],
    version_keys: set[str],
) -> list[str]:
    """Return legacy ids that are also another obligation's version key."""
    return sorted({name for name, key in pairs if name in version_keys and name != key})


def qualifying_legacy_aliases(
    steps: Iterable[ProjectContractStep],
    module_vintages: Iterable[ContractVintage] = (),
) -> frozenset[str]:
    """Return bare legacy ids that credit exactly one declared step.

    A legacy name qualifies as an alias only when it is unique across
    every declared project step and module entry.  A duplicate bare id
    refuses here, mirroring the loader's load-time refusal, so a legacy
    recorded token can never credit a step by first match.  A bare id
    that is also another obligation's version key refuses as well: one
    token there is both a version key and a bare alias, and letting the
    alias reading credit its namesake would credit two obligations
    from a single recorded history entry.  Resolution therefore always
    sees the full declaration, retired steps included, before any
    applicable-window filtering.  Two obligations deriving the same
    version key (only reachable with directly constructed inputs; the
    loader refuses the shape) likewise refuse.  Duplicate-key counting
    covers every module vintage's key, including an ID-less entry
    carrying an explicit version key, so one recorded token can never
    credit two vintages through a shared key.  An ID-less vintage with
    no derivable key is never credited by any token: it stays pending
    and blocks derivation at its release instead of passing silently.

    Raises:
        ValueError: When a bare legacy id is ambiguous.
    """
    vintages = list(module_vintages)
    pairs: list[tuple[str, str]] = [
        (step.id, _project_step_version_key(step)) for step in steps
    ]
    pairs.extend(
        (vintage.id, _module_vintage_version_key(vintage))
        for vintage in vintages
        if vintage.id
    )
    duplicates = _duplicate_names(name for name, _key in pairs)
    if duplicates:
        raise ValueError(
            "Ambiguous legacy contract step id(s): " + ", ".join(duplicates)
        )
    version_keys = _declared_version_keys(pairs, vintages)
    collisions = _legacy_ids_colliding_with_version_keys(pairs, set(version_keys))
    if collisions:
        raise ValueError(
            "Ambiguous legacy contract step id(s) collide with a version key: "
            + ", ".join(collisions)
        )
    duplicate_keys = _duplicate_names(version_keys)
    if duplicate_keys:
        raise ValueError(
            "Duplicate contract version key(s): " + ", ".join(duplicate_keys)
        )
    return frozenset(name for name, _key in pairs)


def recorded_token_credits(
    version_key: str,
    legacy_id: str,
    recorded_tokens: Iterable[str],
    qualifying_aliases: Iterable[str],
) -> bool:
    """Return whether a recorded token credits one obligation.

    A step is credited when a recorded token is its version key, or its
    bare legacy id and that id is a qualifying (unique) alias.
    """
    tokens = frozenset(recorded_tokens)
    if version_key and version_key in tokens:
        return True
    return (
        bool(legacy_id)
        and legacy_id in tokens
        and legacy_id in frozenset(qualifying_aliases)
    )


def _active_project_steps(
    declared: list[ProjectContractStep],
    direct_upgrade_floor: str | None,
) -> list[ProjectContractStep]:
    """Return the at-floor active project steps in loaded order.

    Steps below the floor retire, as do steps an active step
    supersedes (resolved version keys first, the legacy ``supersedes``
    values as fallback for steps carrying no resolved keys — exactly
    today's reader logic).  With no floor every declared step is
    active.
    """
    if direct_upgrade_floor is None:
        return declared
    floor = parse_version_tuple(direct_upgrade_floor)
    at_floor = [step for step in declared if parse_version_tuple(step.minimum) >= floor]
    superseded_keys = {key for step in at_floor for key in step.supersedes_version_keys}
    retired = {
        step.id
        for step in at_floor
        if _project_step_version_key(step) in superseded_keys
    }
    retired.update(
        old
        for step in at_floor
        if not step.supersedes_version_keys
        for old in step.supersedes
    )
    return [step for step in at_floor if step.id not in retired]


def _module_obligations(
    module_vintages: Iterable[ContractVintage],
    installed_modules: Iterable[str],
) -> list[_ContractObligation]:
    """Return installed modules' vintage obligations, (release, module) order.

    Entries must be declaration entries tagged with their module; an
    untagged manifest-synthesized vintage refuses rather than silently
    dropping the obligation.  Module entries are never floor-retired.
    """
    vintages = list(module_vintages)
    if any(vintage.module is None for vintage in vintages):
        raise ValueError(
            "Module contract vintages must be declaration entries tagged "
            "with their module; a manifest-synthesized vintage carries "
            "no module and cannot be matched to installed modules"
        )
    installed = frozenset(installed_modules)
    applicable = [vintage for vintage in vintages if vintage.module in installed]
    applicable.sort(
        key=lambda vintage: (
            parse_version_tuple(vintage.minimum),
            vintage.module or "",
        )
    )
    return [
        _ContractObligation(
            version_key=_module_vintage_version_key(vintage),
            legacy_id=vintage.id or "",
            minimum=vintage.minimum,
            subject=vintage,
        )
        for vintage in applicable
    ]


def _applicable_obligations(
    steps: Iterable[ProjectContractStep],
    module_vintages: Iterable[ContractVintage],
    *,
    installed_modules: Iterable[str],
    direct_upgrade_floor: str | None,
) -> tuple[_ContractObligation, ...]:
    """Return the applicable obligations in loaded order."""
    active = _active_project_steps(list(steps), direct_upgrade_floor)
    obligations = [
        _ContractObligation(
            version_key=_project_step_version_key(step),
            legacy_id=step.id,
            minimum=step.minimum,
            subject=step,
        )
        for step in active
    ]
    obligations.extend(_module_obligations(module_vintages, installed_modules))
    return tuple(obligations)


def _credited_version_keys(
    obligations: Iterable[_ContractObligation],
    recorded_tokens: Iterable[str],
    qualifying_aliases: Iterable[str],
) -> frozenset[str]:
    """Return the version keys of obligations a recorded token credits."""
    tokens = frozenset(recorded_tokens)
    aliases = frozenset(qualifying_aliases)
    return frozenset(
        obligation.version_key
        for obligation in obligations
        if recorded_token_credits(
            obligation.version_key, obligation.legacy_id, tokens, aliases
        )
    )


def derive_contract_version(
    steps: Iterable[ProjectContractStep],
    module_vintages: Iterable[ContractVintage] = (),
    *,
    recorded_steps: Iterable[str] = (),
    installed_modules: Iterable[str] = (),
    direct_upgrade_floor: str | None = None,
) -> str | None:
    """Derive the contract version a recorded-token set has completed.

    Every applicable release is walked ascending.  Project steps enter
    the walk at the direct-upgrade floor (pre-floor project steps are
    retired there); an installed module's vintage enters at its own
    release wherever it lies, even below the floor, so an uncredited
    applicable vintage stops the walk before the scalar can advance
    past it.  A release is fully recorded only when every applicable
    obligation in it is credited; the derivation stops at the first
    incomplete release and returns the last contiguous fully recorded
    release, or ``None`` when the first applicable release is
    incomplete.  Completeness at a later release never hides a gap at
    an earlier one, and a membership change that surfaces an older
    vintage never lowers an already stored scalar (see
    ``merged_contract_version``).  When no obligation is applicable at
    all, the floor itself is returned.  The installed pin plays no
    part: only recorded tokens advance the derivation.
    """
    declared = list(steps)
    vintages = list(module_vintages)
    aliases = qualifying_legacy_aliases(declared, vintages)
    obligations = _applicable_obligations(
        declared,
        vintages,
        installed_modules=installed_modules,
        direct_upgrade_floor=direct_upgrade_floor,
    )
    credited = _credited_version_keys(obligations, recorded_steps, aliases)
    releases: dict[tuple[int, ...], list[_ContractObligation]] = {}
    labels: dict[tuple[int, ...], str] = {}
    for obligation in obligations:
        release = parse_version_tuple(obligation.minimum)
        releases.setdefault(release, []).append(obligation)
        labels.setdefault(release, obligation.minimum)
    if not releases:
        return direct_upgrade_floor
    derived: str | None = None
    for release in sorted(releases):
        if all(obligation.version_key in credited for obligation in releases[release]):
            derived = labels[release]
        else:
            break
    return derived


def pending_contract_steps(
    steps: Iterable[ProjectContractStep],
    module_vintages: Iterable[ContractVintage] = (),
    *,
    recorded_steps: Iterable[str] = (),
    installed_modules: Iterable[str] = (),
    direct_upgrade_floor: str | None = None,
    installed_version: str,
) -> tuple[ProjectContractStep | ContractVintage, ...]:
    """Return applicable, uncredited obligations up to the installed version.

    Pending is never only the releases after the derived contract
    version: every applicable obligation at or below the installed
    version that no recorded token credits is pending, on either side
    of the scalar — including module vintages for currently installed
    modules whose release was passed before the module joined.  Project
    steps keep loaded order; module entries follow, sorted by
    (release, module) as the loader exposes them.  That module order
    is this helper's contract, not today's CLI diagnostic order
    (which follows the shipped-manifest mapping): a reader that
    reproduces today's status/refusal sequence must re-order module
    entries at its own boundary.
    """
    declared = list(steps)
    vintages = list(module_vintages)
    aliases = qualifying_legacy_aliases(declared, vintages)
    obligations = _applicable_obligations(
        declared,
        vintages,
        installed_modules=installed_modules,
        direct_upgrade_floor=direct_upgrade_floor,
    )
    credited = _credited_version_keys(obligations, recorded_steps, aliases)
    cap = parse_version_tuple(installed_version)
    return tuple(
        obligation.subject
        for obligation in obligations
        if parse_version_tuple(obligation.minimum) <= cap
        and obligation.version_key not in credited
    )


def merged_contract_version(stored: str | None, derived: str | None) -> str | None:
    """Return the higher of the stored and derived contract versions.

    The stored value never decreases on a write: a derivation lowered
    by a membership change or a partly adopted release leaves the
    stored scalar untouched, and only a strictly higher fully recorded
    contiguous release advances it.
    """
    if stored is None:
        return derived
    if derived is None:
        return stored
    return (
        stored
        if parse_version_tuple(stored) >= parse_version_tuple(derived)
        else derived
    )


def effective_contract_version(
    state: QuickScaleState,
    steps: Iterable[ProjectContractStep],
    module_vintages: Iterable[ContractVintage] = (),
    *,
    direct_upgrade_floor: str | None = None,
) -> str | None:
    """Return the contract version a locked write may persist for *state*.

    Derives the completed release from the state's recorded tokens and
    installed modules, then merges it monotonically with the stored
    scalar.  Pure: it reads no files and writes nothing, so a reader
    that only derives leaves state bytes unchanged until the next
    locked write persists the result.
    """
    derived = derive_contract_version(
        steps,
        module_vintages,
        recorded_steps=state.project.adopted_contract_steps or (),
        installed_modules=state.modules,
        direct_upgrade_floor=direct_upgrade_floor,
    )
    return merged_contract_version(state.project.contract_version, derived)
