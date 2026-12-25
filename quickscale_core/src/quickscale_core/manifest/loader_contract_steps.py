"""Split generated-project contract declaration parsing.

Split out of :mod:`quickscale_core.manifest.loader_sections` (which owns
the inline legacy declaration path and the step-body parser this module
assembles) so neither file breaches the repository size/complexity gate.
This module owns the split ``contract_steps/<release>.yml`` assembly, the
shared direct-upgrade-floor parse, supersession resolution and its
``supersedes`` list parser, the structured-evidence marker parser, and
structured-evidence boundary parsing and validation; the
loader facade re-exports the split entry point so
``load_project_contract_vintage`` keeps one import surface.

The split functions import the step-body parsers from
``loader_sections`` function-locally: ``loader_sections`` imports the
floor/supersession helpers from here at module level, so a top-level
import in either direction alone would be circular.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.manifest.loader_railway import _parse_railway_service_settings
from quickscale_core.manifest.schema import (
    ContractVintage,
    ProjectContractStep,
    ProjectContractVintage,
    parse_version_tuple,
)


def _canonical_release_version(value: str, label: str) -> str:
    """Validate a split declaration's release-file stem.

    A release file is named for the release that ships its steps, so the
    stem must be the canonical ``<major.minor.patch>`` triple: exactly
    three ASCII-decimal components with no leading zeros or padding.
    """
    parts = value.split(".")
    if (
        len(parts) != 3
        or any(not part or not part.isascii() or not part.isdigit() for part in parts)
        or value != ".".join(str(int(part)) for part in parts)
    ):
        raise ManifestError(
            f"{label} must be a canonical '<major.minor.patch>' release "
            f"version (got {value!r})"
        )
    return value


def _parse_declared_order_value(value: Any, label: str) -> int:
    """Validate one declared split-layout ``order`` integer."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ManifestError(f"'{label}.order' must be a non-negative integer")
    return value


def _parse_direct_upgrade_floor(data: dict[str, Any]) -> str | None:
    """Parse the declaration's optional direct-upgrade floor."""
    from quickscale_core.manifest.loader_sections import (  # noqa: PLC0415
        _validate_declared_minimum,
    )

    floor_raw = data.get("direct_upgrade_floor")
    return (
        _validate_declared_minimum(floor_raw, "'direct_upgrade_floor'")
        if "direct_upgrade_floor" in data
        else None
    )


def _parse_structured_evidence_marker(raw_step: dict[str, Any], label: str) -> bool:
    """Parse one step's optional structured-evidence marker.

    Absent declares the historical unmarked reading; a present value
    must be a boolean, because a truthy string or number would silently
    claim the new contract for a step that never declared it.
    """
    if "structured_evidence" not in raw_step:
        return False
    value = raw_step.get("structured_evidence")
    if not isinstance(value, bool):
        raise ManifestError(f"'{label}.structured_evidence' must be a boolean")
    return value


def _parse_structured_evidence_boundary(
    data: dict[str, Any],
) -> tuple[str | None, tuple[str, ...]]:
    """Parse the declaration's structured-evidence introduction boundary.

    The index declares the introduction release and the fixed set of
    grandfathered unmarked step ids.  Neither field declared leaves the
    unmarked historical reading untouched (a marked step refuses at
    validation when no introduction is declared); a grandfathered set without the
    introduction release is incomplete and refuses, as is a malformed
    release, a non-list or empty set, a malformed entry, or a repeated
    entry.  An introduction with no declared set grandfathers nothing.
    """
    from quickscale_core.manifest.loader_sections import (  # noqa: PLC0415
        _validate_declared_minimum,
    )

    since = (
        _validate_declared_minimum(
            data.get("structured_evidence_since"), "'structured_evidence_since'"
        )
        if "structured_evidence_since" in data
        else None
    )
    if "structured_evidence_grandfathered_ids" not in data:
        return since, ()
    if since is None:
        raise ManifestError(
            "'structured_evidence_grandfathered_ids' requires "
            "'structured_evidence_since' in the declaration index"
        )
    raw_ids = data.get("structured_evidence_grandfathered_ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        raise ManifestError(
            "'structured_evidence_grandfathered_ids' must be a non-empty list"
        )
    grandfathered_ids: list[str] = []
    for index, entry in enumerate(raw_ids):
        if not isinstance(entry, str) or not entry:
            raise ManifestError(
                f"'structured_evidence_grandfathered_ids[{index}]' must be a "
                "non-empty string"
            )
        if entry in grandfathered_ids:
            raise ManifestError(
                f"'structured_evidence_grandfathered_ids' repeats {entry!r}"
            )
        grandfathered_ids.append(entry)
    return since, tuple(grandfathered_ids)


def _validate_structured_evidence_boundary(
    steps: Sequence[ProjectContractStep],
    *,
    since: str | None,
    grandfathered_ids: tuple[str, ...],
) -> None:
    """Refuse an assembled step outside the declared evidence boundary.

    With no introduction declared an unmarked historical declaration
    loads unchanged and a marked step refuses.  Once declared, every assembled step must carry the
    marker or sit in the fixed grandfathered set, and every set entry
    must name an assembled unmarked step: the set is the enumerated
    then-existing unmarked ids, validated against the assembled ids,
    never derived from a comparison base.
    """
    if since is None:
        for step in steps:
            if step.structured_evidence:
                raise ManifestError(
                    f"step {step.id!r} is marked 'structured_evidence' but "
                    "the declaration declares no 'structured_evidence_since'"
                )
        return
    by_id = {step.id: step for step in steps}
    grandfathered = set(grandfathered_ids)
    for step_id in grandfathered_ids:
        assembled = by_id.get(step_id)
        if assembled is None:
            raise ManifestError(
                f"'structured_evidence_grandfathered_ids' names unknown "
                f"step {step_id!r}"
            )
        if assembled.structured_evidence:
            raise ManifestError(
                f"'structured_evidence_grandfathered_ids' names marked step {step_id!r}"
            )
    for step in steps:
        if not step.structured_evidence and step.id not in grandfathered:
            raise ManifestError(
                f"step {step.id!r} is neither marked 'structured_evidence' "
                "nor in 'structured_evidence_grandfathered_ids'"
            )


def _parse_step_supersedes(raw_step: dict[str, Any], label: str) -> tuple[str, ...]:
    """Parse one step's optional ``supersedes`` list of replaced step ids."""
    if "supersedes" not in raw_step:
        return ()
    raw = raw_step.get("supersedes")
    if not isinstance(raw, list) or not raw:
        raise ManifestError(f"'{label}.supersedes' must be a non-empty list")
    supersedes: list[str] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, str) or not entry:
            raise ManifestError(
                f"'{label}.supersedes[{index}]' must be a non-empty string"
            )
        if entry in supersedes:
            raise ManifestError(f"'{label}.supersedes' repeats {entry!r}")
        supersedes.append(entry)
    return tuple(supersedes)


def _validate_supersession(steps: list[ProjectContractStep]) -> None:
    """Resolve and refuse supersessions that name no step, itself, or cycles.

    Each authored ``supersedes`` entry resolves first by exact version
    key, then by a legacy id unique across the declaration (the loader
    refuses duplicate legacy ids, so a bare name can only ever credit
    the one step it names).  The resolved targets are recorded on each
    step's ``supersedes_version_keys`` while the authored legacy values
    stay byte-identical for existing readers.  Until the slice-C readers
    land, a reader comparing authored strings to legacy ids retires a
    step only for a legacy-form reference, so shipped declarations keep
    ``supersedes`` in legacy form.
    """
    by_version_key: dict[str, ProjectContractStep] = {}
    by_legacy_id: dict[str, ProjectContractStep] = {}
    for step in steps:
        if step.version_key in by_version_key:
            raise ManifestError(f"step version key {step.version_key!r} is duplicated")
        if step.id in by_legacy_id:
            raise ManifestError(f"step {step.id!r} is duplicated")
        by_version_key[step.version_key] = step
        by_legacy_id[step.id] = step

    # Target version key -> the step that supersedes it.
    superseded_by: dict[str, ProjectContractStep] = {}
    for step in steps:
        resolved_keys: list[str] = []
        for target_ref in step.supersedes:
            target = by_version_key.get(target_ref)
            if target is None:
                target = by_legacy_id.get(target_ref)
            if target is None:
                raise ManifestError(
                    f"step {step.id!r} supersedes unknown step {target_ref!r}"
                )
            if target is step:
                raise ManifestError(f"step {step.id!r} cannot supersede itself")
            if target.version_key in resolved_keys:
                raise ManifestError(f"'{step.id}.supersedes' repeats {target_ref!r}")
            if target.version_key in superseded_by:
                raise ManifestError(
                    f"step {target.id!r} is superseded by both "
                    f"{superseded_by[target.version_key].id!r} and {step.id!r}"
                )
            if parse_version_tuple(step.minimum) < parse_version_tuple(target.minimum):
                raise ManifestError(
                    f"step {step.id!r} supersedes {target_ref!r} before its "
                    f"minimum {target.minimum!r}"
                )
            superseded_by[target.version_key] = step
            resolved_keys.append(target.version_key)
        step.supersedes_version_keys = tuple(resolved_keys)

    for target_key in superseded_by:
        seen: set[str] = set()
        current = target_key
        while current in superseded_by:
            if current in seen:
                raise ManifestError(f"supersession cycle includes {current!r}")
            seen.add(current)
            current = superseded_by[current].version_key


def _declared_structured_evidence_boundary(
    steps: Sequence[ProjectContractStep], data: dict[str, Any]
) -> tuple[str | None, tuple[str, ...]]:
    """Parse the index boundary and validate assembled steps against it."""
    since, grandfathered_ids = _parse_structured_evidence_boundary(data)
    _validate_structured_evidence_boundary(
        steps, since=since, grandfathered_ids=grandfathered_ids
    )
    return since, grandfathered_ids


#: The keys one split release file's ``module_steps`` entry may declare.
_RELEASE_MODULE_STEP_KEYS = frozenset(
    {"module", "id", "minimum", "manual_adoption_steps"}
)

#: The keys one split release file may declare.
_RELEASE_FILE_KEYS = frozenset({"steps", "module_steps"})


def _parse_release_module_vintages(
    raw_entries: Any, *, release: str
) -> list[ContractVintage]:
    """Parse one release file's module-tagged vintage entries.

    An entry keeps its manifest ``contract_vintage`` semantics (legacy
    ``id``, ``minimum``, ``manual_adoption_steps``) under its ``module``
    tag, validated by the existing contract-vintage parser; it is never
    converted into a project step.  ``minimum`` defaults to the file's
    release and, when declared, must equal it.
    """
    from quickscale_core.manifest.loader_sections import (  # noqa: PLC0415
        _parse_contract_vintage,
        _validate_declared_minimum,
    )

    label = f"contract_steps/{release}.yml"
    if raw_entries is None:
        return []
    if not isinstance(raw_entries, list):
        raise ManifestError(f"'{label}.module_steps' must be a list")

    vintages: list[ContractVintage] = []
    seen: set[tuple[str, str | None]] = set()
    for i, raw_entry in enumerate(raw_entries):
        entry_label = f"{label}:module_steps[{i}]"
        if not isinstance(raw_entry, dict):
            raise ManifestError(f"'{entry_label}' must be a mapping")
        unknown_keys = [
            key for key in raw_entry if key not in _RELEASE_MODULE_STEP_KEYS
        ]
        if unknown_keys:
            allowed = ", ".join(sorted(_RELEASE_MODULE_STEP_KEYS))
            raise ManifestError(
                f"'{entry_label}' declares unknown key '{unknown_keys[0]}' "
                f"(allowed: {allowed})"
            )
        module = raw_entry.get("module")
        if not isinstance(module, str) or not module:
            raise ManifestError(f"'{entry_label}.module' must be a non-empty string")
        minimum = _validate_declared_minimum(
            raw_entry.get("minimum", release),
            f"'{entry_label}.minimum'",
            module,
        )
        if minimum != release:
            raise ManifestError(
                f"'{entry_label}.minimum' must equal its release file "
                f"release {release!r} (got {minimum!r})"
            )
        vintage = _parse_contract_vintage(
            {"contract_vintage": {**raw_entry, "minimum": minimum}},
            module,
        )
        if vintage is None:  # pragma: no cover - a present entry always parses
            raise ManifestError(f"'{entry_label}' must declare a contract vintage")
        logical = (module, vintage.id)
        if logical in seen:
            raise ManifestError(
                f"'{entry_label}' duplicates module vintage {module!r}/{vintage.id!r}"
            )
        seen.add(logical)
        vintage.module = module
        vintage.version_key = f"{release}/{module}/{vintage.id}"
        vintages.append(vintage)
    return vintages


def _validate_release_payloads(
    release_payloads: Sequence[tuple[str, dict[str, Any]]],
) -> list[tuple[str, dict[str, Any]]]:
    """Canonicalize release stems and sort payloads ascending by release."""
    validated: list[tuple[str, dict[str, Any]]] = []
    seen_releases: set[str] = set()
    for release, payload in release_payloads:
        canonical = _canonical_release_version(
            release, f"'contract_steps/{release}.yml'"
        )
        if canonical in seen_releases:
            raise ManifestError(f"'contract_steps/{canonical}.yml' is duplicated")
        seen_releases.add(canonical)
        if not isinstance(payload, dict):
            raise ManifestError(f"'contract_steps/{canonical}.yml' must be a mapping")
        validated.append((canonical, payload))
    validated.sort(key=lambda item: parse_version_tuple(item[0]))
    return validated


def _collect_release_steps(
    steps_raw: list[Any],
    *,
    release: str,
    seen_ids: set[str],
    seen_orders: dict[int, str],
) -> list[tuple[int, ProjectContractStep]]:
    """Parse one release file's project steps with their declared order."""
    from quickscale_core.manifest.loader_sections import (  # noqa: PLC0415
        _parse_project_contract_step_body,
        _validate_project_contract_step_id,
    )

    file_label = f"contract_steps/{release}.yml"
    collected: list[tuple[int, ProjectContractStep]] = []
    for i, raw_step in enumerate(steps_raw):
        label = f"{file_label}:steps[{i}]"
        if not isinstance(raw_step, dict):
            raise ManifestError(f"'{label}' must be a mapping")
        if "order" not in raw_step:
            raise ManifestError(
                f"'{label}.order' is required in a split contract declaration"
            )
        order = _parse_declared_order_value(raw_step.get("order"), label)
        if order in seen_orders:
            raise ManifestError(
                f"'{label}.order' duplicates {order} already declared "
                f"by {seen_orders[order]}"
            )
        seen_orders[order] = label

        step_id = _validate_project_contract_step_id(raw_step, label)
        if step_id in seen_ids:
            raise ManifestError(f"'{label}.id' duplicates {step_id!r}")
        seen_ids.add(step_id)

        step = _parse_project_contract_step_body(raw_step, label, step_id)
        if step.minimum != release:
            raise ManifestError(
                f"'{label}.minimum' must equal its release file "
                f"release {release!r} (got {step.minimum!r})"
            )
        step.order = order
        step.version_key = f"{release}/{step.id}"
        collected.append((order, step))
    return collected


def _collect_split_entries(
    validated: Sequence[tuple[str, dict[str, Any]]],
) -> tuple[list[tuple[int, ProjectContractStep]], list[ContractVintage]]:
    """Collect every release file's project steps and module vintages."""
    ordered_steps: list[tuple[int, ProjectContractStep]] = []
    seen_ids: set[str] = set()
    seen_orders: dict[int, str] = {}
    module_vintages: list[ContractVintage] = []
    seen_module_logical: set[tuple[str, str | None]] = set()
    for release, payload in validated:
        file_label = f"contract_steps/{release}.yml"
        unknown_keys = [key for key in payload if key not in _RELEASE_FILE_KEYS]
        if unknown_keys:
            allowed = ", ".join(sorted(_RELEASE_FILE_KEYS))
            raise ManifestError(
                f"'{file_label}' declares unknown key '{unknown_keys[0]}' "
                f"(allowed: {allowed})"
            )
        steps_raw = payload.get("steps")
        if steps_raw is None:
            steps_raw = []
        if not isinstance(steps_raw, list):
            raise ManifestError(f"'{file_label}.steps' must be a list")
        ordered_steps.extend(
            _collect_release_steps(
                steps_raw,
                release=release,
                seen_ids=seen_ids,
                seen_orders=seen_orders,
            )
        )

        for vintage in _parse_release_module_vintages(
            payload.get("module_steps"), release=release
        ):
            logical = (vintage.module or "", vintage.id)
            if logical in seen_module_logical:
                raise ManifestError(
                    f"'{file_label}.module_steps' duplicates module vintage "
                    f"{vintage.module!r}/{vintage.id!r}"
                )
            seen_module_logical.add(logical)
            module_vintages.append(vintage)
    return ordered_steps, module_vintages


def _check_legacy_id_uniqueness(
    steps: Sequence[ProjectContractStep],
    module_vintages: Sequence[ContractVintage],
) -> None:
    """Refuse one legacy id shared by any two split obligations.

    Project steps and module vintages share the one adopted-step
    namespace: C writers record release-keyed tokens, but qualifying
    legacy aliases remain readable through the retained gate, so the
    split loader refuses duplicate legacy names across both entry kinds
    and modules, regardless of release or derived version key.
    """
    seen: set[str] = set()
    legacy_ids = [step.id for step in steps] + [
        vintage.id for vintage in module_vintages if vintage.id is not None
    ]
    for legacy_id in legacy_ids:
        if legacy_id in seen:
            raise ManifestError(
                f"split contract steps duplicate legacy id {legacy_id!r}"
            )
        seen.add(legacy_id)


def _check_version_key_collisions(
    steps: Sequence[ProjectContractStep],
    module_vintages: Sequence[ContractVintage],
) -> None:
    """Refuse a version key derived more than once across either namespace.

    A slash-bearing project id can spell a module key
    (``0.90.0/orgs/boundary`` from project id ``orgs/boundary`` and from
    module ``orgs`` with vintage id ``boundary``), and two module
    entries can spell one key the same way (``orgs`` + ``sub/boundary``
    and ``orgs/sub`` + ``boundary``); no two obligations may mint the
    same key.
    """
    module_keys: set[str] = set()
    for vintage in module_vintages:
        if vintage.version_key in module_keys:
            raise ManifestError(
                f"split contract steps derive duplicate version key "
                f"{vintage.version_key!r}"
            )
        module_keys.add(vintage.version_key)
    project_keys = {step.version_key for step in steps}
    collisions = sorted(project_keys & module_keys)
    if collisions:
        raise ManifestError(
            f"split contract steps derive duplicate version key {collisions[0]!r}"
        )


def _parse_split_project_contract_vintage(
    index_data: dict[str, Any],
    release_payloads: Sequence[tuple[str, dict[str, Any]]],
) -> ProjectContractVintage:
    """Assemble a split declaration from its index and release files.

    ``release_payloads`` carries each ``contract_steps/<release>.yml``
    file's parsed mapping beside its filename release.  Project steps
    load sorted by their declared ``order`` (storage is release-grouped,
    loaded order is today's), each step's ``minimum`` must equal its
    file's release, and module entries are exposed after the project
    steps sorted by (release, module).  The index file supplies only
    ``direct_upgrade_floor``, ``railway`` and the structured-evidence
    introduction boundary.
    """
    if not release_payloads:
        raise ManifestError(
            "'steps' must be a non-empty list in the project contract "
            "declaration (the index declares no inline steps and no "
            "contract_steps/*.yml release files were found)"
        )

    validated = _validate_release_payloads(release_payloads)
    ordered_steps, module_vintages = _collect_split_entries(validated)
    if not ordered_steps:
        raise ManifestError(
            "'steps' must be a non-empty list in the project contract "
            "declaration (no project steps in contract_steps/*.yml)"
        )

    ordered_steps.sort(key=lambda item: item[0])
    steps = [step for _, step in ordered_steps]
    _validate_supersession(steps)
    module_vintages.sort(
        key=lambda vintage: (
            parse_version_tuple(vintage.minimum),
            vintage.module or "",
        )
    )
    _check_legacy_id_uniqueness(steps, module_vintages)
    _check_version_key_collisions(steps, module_vintages)
    evidence_since, grandfathered_ids = _declared_structured_evidence_boundary(
        steps, index_data
    )

    return ProjectContractVintage(
        steps=steps,
        railway=_parse_railway_service_settings(index_data),
        direct_upgrade_floor=_parse_direct_upgrade_floor(index_data),
        module_vintages=tuple(module_vintages),
        structured_evidence_since=evidence_since,
        structured_evidence_grandfathered_ids=grandfathered_ids,
    )
