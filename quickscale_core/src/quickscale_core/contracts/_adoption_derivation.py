"""Contract-version derivation over recorded adoption tokens.

Pure derivation helpers split out of
:mod:`quickscale_core.contracts.adoption_verification` so that file
stays under the repository size ceiling; the facade re-exports every
public name here, keeping the import surface unchanged.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from quickscale_core.contracts._adoption_applicability import (
    applicable_project_steps,
)
from quickscale_core.manifest import (
    ContractVintage,
    ProjectContractStep,
    parse_version_tuple,
)
from quickscale_core.schema.state_schema import QuickScaleState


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
    """Return the applicable obligations in loaded order.

    A well-formed sealed-module step whose module the project does not
    install is inapplicable: it is excluded from pending and completion
    derivation until the module is embedded, when it becomes pending
    until proved.  Derivation therefore never waits on an absent sealed
    module, and a persisted scalar already recorded is never lowered
    when the module later appears unproved
    (``merged_contract_version``).
    """
    active = applicable_project_steps(
        _active_project_steps(list(steps), direct_upgrade_floor),
        installed_modules,
    )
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
