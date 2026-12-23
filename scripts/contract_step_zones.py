#!/usr/bin/env python3
"""
Classify generated-project contract steps by ownership zone.

The report reads the shipped project-contract declaration and classifies
every active step (declared at or after the declaration's direct-upgrade
floor, minus ids an active step supersedes) into one zone:

- ``package``: a step in the ``package`` class, proved by the installed
  lockstep pin and carrying no content check;
- ``contract seam``: a manual step whose targets all check a seam — a structured
  manifest, dependency-pin or schema-key check, a contains/AST check that an
  installed package API is called, a verified ``package_call`` or sealed-module
  target, or a shipped UI-kit template-tag invocation;
- ``managed file or region``: a ``managed``/``region`` class step, hash-tracked
  managed files, marker-named region files, or a ``managed_region`` pair target;
- ``project-owned``: a manual step with at least one target that is
  QuickScale policy text in a generated project file, or text inside an
  embedded module tree;
- ``informational``: reported apart from the zones above.

Every project-owned policy target is listed with the seam that would
retire it: a package API call, a schema-validated key, a hash-tracked
managed seam file, a marker-paired managed region, or (for embedded
module source) delivery through ``quickscale update``. Managed-file and
region paths are derived from the ``quickscale_core`` constants that own
them, never copied here. Classification is path- and check-mode based:
a region-file target counts as region-owned only when its check names
the region markers, because a path carrying a region does not prove
its checked text sits inside the marker pair, and a package-API match
is the import, call or tag invocation the check asserts, so the
report is an inventory for retiring steps, not a gate. Paired
import/use is per-target name evidence: a check that also asserts
unrelated policy text beside an imported name counts as a seam, a
known heuristic limit no shipped target hits. The CLI classifies the
loader's ordered steps from ``load_project_contract_vintage`` — the
loader that owns the declaration schema and the resolved supersession
version keys. The CLI reparses the raw sources only to refuse malformed
content-check keys at its own boundary (see ``_validate_raw_check_keys``);
classification itself reads loader-parsed steps.

Exit codes: 0 — the report was printed; 2 — the declaration was
unreadable or malformed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

try:
    from _contract_step_zones_loader import _loader_step_dict
except ModuleNotFoundError:  # ``python -m scripts.contract_step_zones``
    from scripts._contract_step_zones_loader import _loader_step_dict

from quickscale_core.manifest.loader_errors import ManifestError

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_CONTRACT_PATH = (
    _REPO_ROOT / "quickscale_core" / "src" / "quickscale_core" / "data" / "project_contract.yml"
)

ZONE_PACKAGE = "package"
ZONE_CONTRACT_SEAM = "contract seam"
ZONE_MANAGED = "managed file or region"
ZONE_PROJECT_OWNED = "project-owned"
ZONE_INFORMATIONAL = "informational"
ZONE_ORDER = (
    ZONE_PACKAGE,
    ZONE_CONTRACT_SEAM,
    ZONE_MANAGED,
    ZONE_PROJECT_OWNED,
)

_STEP_CLASSES = frozenset({"manual", "package", "informational", "managed", "region"})
_SEAM_MODES = frozenset(
    {
        "manifest_dependency",
        "manifest_enabled_setting",
        "package_call",
        "toml_dependency",
        "toml_lockstep_dependency",
    }
)
_PACKAGE_API_RE = re.compile(r"quickscale_(?:core\.runtime|ui\.settings)\b")
_VERSION_RE = re.compile(r"^\d+(?:\.\d+)*$")
_NON_MODE_KEYS = frozenset({"path", "optional", "requires_modules"})
_LAUNCHER_PATHS = frozenset({"start.sh", "predeploy.sh", "gunicorn.conf.py"})


@dataclass(frozen=True)
class StepZone:
    """One active step and the zone it was classified into."""

    step_id: str
    step_class: str
    zone: str
    target_paths: tuple[str, ...]


@dataclass(frozen=True)
class PolicyTarget:
    """One policy target and the seam that would retire its check."""

    step_id: str
    path: str
    retiring_seam: str


@dataclass(frozen=True)
class ZoneReport:
    """The classification of every active step in one declaration."""

    floor: str
    declared_count: int
    superseded_count: int
    steps: tuple[StepZone, ...]
    policy_targets: tuple[PolicyTarget, ...]

    def zone_counts(self) -> dict[str, int]:
        """Return active step counts per zone, informational apart."""
        counts = Counter(step.zone for step in self.steps)
        return {zone: counts.get(zone, 0) for zone in ZONE_ORDER}

    def informational_ids(self) -> tuple[str, ...]:
        """Return the active informational step ids, in declaration order."""
        return tuple(step.step_id for step in self.steps if step.zone == ZONE_INFORMATIONAL)


def _version_tuple(value: Any, field: str) -> tuple[int, ...]:
    """Return a dotted version as an int tuple, failing on malformed input."""
    if not isinstance(value, str) or _VERSION_RE.fullmatch(value) is None:
        raise ValueError(f"{field} is not a dotted version: {value!r}")
    return tuple(int(part) for part in value.split("."))


def _managed_region_paths() -> tuple[frozenset[str], frozenset[str], tuple[str, ...]]:
    """Return managed paths, managed prefixes and region paths from core."""
    try:
        from quickscale_core.generator.island_entries import ISLAND_SHIM_DIRECTORY
        from quickscale_core.generator.project_blocks import managed_region_paths
        from quickscale_core.project_state_hashes import (
            DEFAULT_MANAGED_PROJECT_PATHS,
            DEFAULT_MANAGED_WIRING_PATHS,
            MANAGED_OUTPUT_DIRECTORY,
        )
    except ImportError as error:
        raise ValueError(f"managed path constants are unavailable: {error}") from error
    managed_paths = frozenset(DEFAULT_MANAGED_PROJECT_PATHS) | frozenset(
        f"{{package}}/{relative}" for relative in DEFAULT_MANAGED_WIRING_PATHS
    )
    managed_prefixes = (
        f"{{package}}/{MANAGED_OUTPUT_DIRECTORY}/",
        f"{ISLAND_SHIM_DIRECTORY}/",
    )
    return managed_paths, frozenset(managed_region_paths()), managed_prefixes


def _region_markers_by_path() -> dict[str, tuple[str, ...]]:
    """Return each region file's start and end markers, keyed by path."""
    try:
        from quickscale_core.generator.project_blocks import REGIONS
    except ImportError as error:
        raise ValueError(f"managed region declarations are unavailable: {error}") from error
    markers: dict[str, list[str]] = {}
    for region in REGIONS:
        markers.setdefault(region.relative_path, []).extend(
            (region.start_marker, region.end_marker)
        )
    return {path: tuple(values) for path, values in markers.items()}


def _kit_tag_names() -> frozenset[str]:
    """Return the UI kit's registered template-tag names from its library."""
    try:
        import quickscale_ui.templatetags.qs_ui as kit_library
    except ImportError as error:
        raise ValueError(f"UI kit tag library is unavailable: {error}") from error
    names = frozenset(kit_library.register.tags)
    if not names:
        raise ValueError("UI kit tag library registers no tags")
    return names


class _Classifier:
    """Classify steps against the managed and region paths core owns."""

    def __init__(self) -> None:
        """Load the authoritative managed-file and region path sets."""
        paths, regions, prefixes = _managed_region_paths()
        self._managed_paths = paths
        self._region_paths = regions
        self._managed_prefixes = prefixes
        self._region_markers = _region_markers_by_path()
        tag_alternation = "|".join(
            sorted((re.escape(name) for name in _kit_tag_names()), key=len, reverse=True)
        )
        self._kit_tag_re = re.compile(r"\{%-?\s*(?:" + tag_alternation + r")(?=[\s%]|$)")

    def _names_region_markers(self, target: dict[str, Any], path: str) -> bool:
        """Return whether a check value names a marker declared for its path."""
        values = (
            entry
            for value in target.values()
            for entry in (value if isinstance(value, list) else (value,))
            if isinstance(entry, str)
        )
        return any(
            marker in value for value in values for marker in self._region_markers.get(path, ())
        )

    @staticmethod
    def _target_texts(target: dict[str, Any]) -> tuple[str, ...]:
        """Return every text alternative one target can be satisfied by."""
        mode = _check_mode(target)
        if mode == "contains_any":
            value = target.get("contains_any")
            return (
                tuple(entry for entry in value if isinstance(entry, str))
                if isinstance(value, list)
                else ()
            )
        if mode in {"contains", "python_ast_contains"}:
            return (str(target.get(mode, "")),)
        return ()

    def _text_is_seam(self, value: str, imported_names: frozenset[str]) -> bool:
        """Return whether one alternative text names a package seam."""
        return (
            _PACKAGE_API_RE.search(value) is not None
            or self._kit_tag_re.search(value) is not None
            or any(re.search(rf"\b{re.escape(name)}\b", value) for name in imported_names)
        )

    def _is_seam_target(
        self, target: dict[str, Any], path: str, imported_names: frozenset[str] = frozenset()
    ) -> bool:
        """
        Return whether a target checks a seam instead of policy text.

        An alternatives target is a seam only while every alternative is:
        a project can satisfy it with the project-owned alternative alone,
        so the target keeps the weakest alternative's zone.
        """
        mode = _check_mode(target)
        if mode in _SEAM_MODES:
            return True
        if mode == "yaml_path" and path == "quickscale.yml":
            return True
        texts = self._target_texts(target)
        if mode == "contains_any":
            # Paired import evidence from another alternative (or target)
            # must not upgrade this one: a project can satisfy the check
            # with a single alternative carrying none of that evidence.
            return bool(texts) and all(self._text_is_seam(value, frozenset()) for value in texts)
        return bool(texts) and all(self._text_is_seam(value, imported_names) for value in texts)

    def _imported_package_names(self, targets: tuple[dict[str, Any], ...]) -> frozenset[str]:
        """Return names a step imports from an installed package API."""
        names: set[str] = set()
        for target in targets:
            # Only single-text targets feed paired import evidence: an
            # alternatives target can pass without its import alternative.
            if _check_mode(target) == "contains_any":
                continue
            for value in self._target_texts(target):
                if _PACKAGE_API_RE.search(value) is None:
                    continue
                for match in re.finditer(r"import\s+([^\n;]+)", value):
                    for part in match.group(1).replace("(", " ").replace(")", " ").split(","):
                        token = part.strip().split(" as ")[-1].strip().split(".")[-1].strip()
                        words = token.split()
                        if words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", words[0]):
                            names.add(words[0])
        return frozenset(names)

    def _target_kind(
        self,
        target: dict[str, Any],
        path: str,
        imported_names: frozenset[str] = frozenset(),
    ) -> str:
        """Return managed, region, seam, embedded or project-owned."""
        if path in self._managed_paths or path.startswith(self._managed_prefixes):
            return "managed"
        if _check_mode(target) == "managed_region":
            return "region"
        if path in self._region_paths:
            # An alternatives target is region-owned only while every
            # alternative names a region marker: one alternative outside
            # the marker pair can satisfy it as project-owned text.
            texts = self._target_texts(target)
            markers = self._region_markers.get(path, ())
            if texts and all(any(marker in text for marker in markers) for text in texts):
                return "region"
            if not texts and self._names_region_markers(target, path):
                return "region"
        if self._is_seam_target(target, path, imported_names):
            return "seam"
        if not _check_mode(target) and len(path.split("/")) >= 3 and path.startswith("modules/"):
            return "seam"
        if path.startswith("modules/"):
            return "embedded"
        return "project-owned"

    def retiring_seam(self, path: str, kind: str) -> str:
        """Return the seam that would retire one policy target."""
        if kind == "embedded":
            if path.endswith("module.yml"):
                return "schema-validated module manifest key"
            return "embedded module update through quickscale update"
        if path.startswith("{package}/settings/"):
            return "package API call in the installed runtime package"
        if path.startswith("{package}/"):
            return "package API call in the installed package"
        if path in self._region_paths:
            return "marker-paired managed region declared in project_blocks"
        if path == "pyproject.toml":
            return "structured lockstep pin check in pyproject.toml"
        if path in _LAUNCHER_PATHS:
            return "package API call invoked by the launcher"
        if path.startswith(("frontend/", "templates/")):
            return "hash-tracked managed seam file"
        return "a managed file, managed region, or package API seam owned by that surface"

    def classify_step(self, step: dict[str, Any]) -> tuple[StepZone, tuple[PolicyTarget, ...]]:
        """Return one step's zone and its policy targets, if any."""
        step_id, step_class = _step_identity(step)
        targets = _step_targets(step, step_id)
        paths = tuple(str(target["path"]) for target in targets)
        imported_names = self._imported_package_names(targets)
        kinds = [
            self._target_kind(target, str(target["path"]), imported_names) for target in targets
        ]
        zone, policy_kinds = _manual_zone(step_class, kinds)
        policy = tuple(
            PolicyTarget(step_id, path, self.retiring_seam(path, kind))
            for path, kind in dict.fromkeys(zip(paths, kinds, strict=True))
            if kind in policy_kinds
        )
        return StepZone(step_id, step_class, zone, paths), policy


def _step_identity(step: dict[str, Any]) -> tuple[str, str]:
    """Return a step's id and class, failing on a malformed entry."""
    step_id = step.get("id")
    step_class = step.get("class")
    if not isinstance(step_id, str) or not step_id:
        raise ValueError(f"contract step declares no id: {step!r}")
    if not isinstance(step_class, str) or step_class not in _STEP_CLASSES:
        raise ValueError(f"contract step {step_id} declares no valid class: {step_class!r}")
    return step_id, str(step_class)


_TARGET_KEYS = frozenset(
    {
        "path",
        "optional",
        "requires_modules",
        "contains",
        "contains_any",
        "sha256",
        "logging_handlers_require_filter",
        "manifest_enabled_setting",
        "manifest_dependency",
        "python_ast_contains",
        "toml_dependency",
        "toml_lockstep_dependency",
        "yaml_path",
        "yaml_equals",
    }
) | {"package_call", "managed_region", "managed_region_contains"}
_CHECK_KEYS = _TARGET_KEYS | {"targets"}


def _step_targets(step: dict[str, Any], step_id: str) -> tuple[dict[str, Any], ...]:
    """Return one step's check targets, failing on a malformed check."""
    check = step.get("content_check")
    if check is None:
        return ()
    if not isinstance(check, dict) or not set(check) <= _CHECK_KEYS:
        raise ValueError(f"contract step {step_id} declares a malformed content check")
    raw_targets = check.get("targets")
    if raw_targets is None:
        targets: tuple[Any, ...] = (check,)
    elif isinstance(raw_targets, list) and raw_targets:
        targets = tuple(raw_targets)
    else:
        raise ValueError(f"contract step {step_id} declares malformed check targets")
    for target in targets:
        if (
            not isinstance(target, dict)
            or not set(target) <= _TARGET_KEYS
            or not isinstance(target.get("path"), str)
        ):
            raise ValueError(f"contract step {step_id} declares a target with no path: {target!r}")
    return targets


def _check_mode(target: dict[str, Any]) -> str:
    """
    Return a target's check mode, or an empty string when it has none.

    A null-valued mode key declares nothing (the loader and vintage gate
    treat it as absent), so it never selects the mode.
    """
    modes = sorted(
        key for key, value in target.items() if key not in _NON_MODE_KEYS and value is not None
    )
    if "yaml_path" in modes:
        return "yaml_path"
    return modes[0] if modes else ""


def _manual_zone(step_class: str, kinds: list[str]) -> tuple[str, frozenset[str]]:
    """Return a step's zone and the target kinds that count as policy."""
    if step_class == ZONE_INFORMATIONAL:
        return ZONE_INFORMATIONAL, frozenset()
    if step_class == "package":
        return ZONE_PACKAGE, frozenset()
    if step_class in {"managed", "region"}:
        return ZONE_MANAGED, frozenset()
    if not kinds:
        raise ValueError("manual contract step declares no check targets")
    if any(kind in {"embedded", "project-owned"} for kind in kinds):
        return ZONE_PROJECT_OWNED, frozenset({"embedded", "project-owned"})
    if "seam" in kinds:
        return ZONE_CONTRACT_SEAM, frozenset()
    return ZONE_MANAGED, frozenset()


def _validate_supersedes_list(step_id: str, raw_step: dict[str, Any]) -> None:
    """
    Validate one step's ``supersedes`` list shape.

    A present ``supersedes`` is a non-empty list of distinct non-empty
    entries (the loader's list rule).  Whether an entry names the step
    itself is decided only after resolution in the graph validator: an
    authored spelling may match the step's own bare id while resolving
    by exact version key to a different step.
    """
    if "supersedes" not in raw_step:
        return
    replaced = raw_step.get("supersedes")
    if not isinstance(replaced, list) or not replaced:
        raise ValueError(f"contract step {step_id} declares malformed supersedes")
    seen_replaced: set[str] = set()
    for entry in replaced:
        if not isinstance(entry, str) or not entry or entry in seen_replaced:
            raise ValueError(f"contract step {step_id} declares malformed supersedes")
        seen_replaced.add(entry)


def _authored_version_keys(steps: list[dict[str, Any]]) -> dict[str, str]:
    """
    Return the authored ``<minimum>/<id>`` version key of each step by key.

    Keys keep the authored minimum spelling (a leading-zero component such
    as ``0.090.0`` stays ``0.090.0``); reconstructing them from parsed
    version tuples would invent spellings the loader never resolved.
    """
    keys: dict[str, str] = {}
    for step in steps:
        step_id, _step_class = _step_identity(step)
        keys[f"{step.get('minimum')}/{step_id}"] = step_id
    return keys


def _resolve_superseded_entry(
    entry: str,
    minimums: dict[str, tuple[int, ...]],
    version_keys: dict[str, str],
) -> str | None:
    """
    Return the bare step id one ``supersedes`` entry names, or None.

    An entry resolves first by exact version key ``<release>/<name>``,
    then by a bare legacy id, mirroring the loader's authored-spelling
    resolution for the split layout.
    """
    if entry in version_keys:
        return version_keys[entry]
    return entry if entry in minimums else None


def _validate_supersession_graph(
    raw_steps: list[dict[str, Any]], minimums: dict[str, tuple[int, ...]]
) -> None:
    """
    Validate supersession targets, uniqueness, order, and acyclicity.

    Every superseded id names a known step with an equal or earlier
    minimum, is superseded by at most one step, and forms no cycle
    (the loader's graph rule).
    """
    superseded_by: dict[str, str] = {}
    version_keys = _authored_version_keys(raw_steps)
    for raw_step in raw_steps:
        step_id, _step_class = _step_identity(raw_step)
        for entry in raw_step.get("supersedes") or ():
            target_id = _resolve_superseded_entry(str(entry), minimums, version_keys)
            if target_id is None:
                raise ValueError(f"contract step {step_id} supersedes unknown step {entry}")
            if target_id == step_id:
                raise ValueError(f"contract step {step_id} cannot supersede itself")
            if target_id in superseded_by:
                if superseded_by[target_id] == step_id:
                    raise ValueError(f"contract step {step_id} declares malformed supersedes")
                raise ValueError(f"contract step {target_id} is superseded by two steps")
            if minimums[step_id] < minimums[target_id]:
                raise ValueError(f"contract step {step_id} supersedes {target_id} too early")
            superseded_by[target_id] = step_id
    for target_id in superseded_by:
        seen: set[str] = set()
        current = target_id
        while current in superseded_by:
            if current in seen:
                raise ValueError(f"supersession cycle includes {current}")
            seen.add(current)
            current = superseded_by[current]


def _validate_step_entries(raw_steps: list[Any]) -> None:
    """
    Validate every step entry's shape before any filtering reads it.

    Entry rules mirror the declaration loader (``loader_sections``);
    supersession list and graph rules live in their own validators.
    """
    seen_ids: set[str] = set()
    minimums: dict[str, tuple[int, ...]] = {}
    for raw_step in raw_steps:
        if not isinstance(raw_step, dict):
            raise ValueError(f"contract step is not a mapping: {raw_step!r}")
        step_id, _step_class = _step_identity(raw_step)
        minimums[step_id] = _version_tuple(raw_step.get("minimum"), "minimum")
        if step_id in seen_ids:
            raise ValueError(f"contract declaration duplicates step id: {step_id}")
        seen_ids.add(step_id)
        _validate_supersedes_list(step_id, raw_step)
    _validate_supersession_graph(raw_steps, minimums)


def _superseded_ids(steps: list[dict[str, Any]], floor: tuple[int, ...]) -> set[str]:
    """Return ids superseded by an active step at or after the floor."""
    minimums: dict[str, tuple[int, ...]] = {}
    for step in steps:
        step_id, _step_class = _step_identity(step)
        minimums[step_id] = _version_tuple(step.get("minimum"), "minimum")
    superseded: set[str] = set()
    version_keys = _authored_version_keys(steps)
    for step in steps:
        if _version_tuple(step.get("minimum"), "minimum") < floor:
            continue
        replaced = step.get("supersedes") or ()
        if isinstance(replaced, str):
            replaced = (replaced,)
        for entry in replaced:
            resolved = _resolve_superseded_entry(str(entry), minimums, version_keys)
            if resolved is not None:
                superseded.add(resolved)
    return superseded


def _zone_report(
    entries: list[dict[str, Any]],
    floor: str,
    excluded_keys: set[str],
    entry_keys: list[str],
) -> ZoneReport:
    """
    Return the zone report for already-resolved step entries.

    ``excluded_keys`` and ``entry_keys`` are version keys in the caller's
    own resolution space (authored keys for raw dicts, loaded keys for
    loader steps); this builder performs no supersession resolution.
    """
    floor_tuple = _version_tuple(floor, "direct_upgrade_floor")
    classifier = _Classifier()
    zones: list[StepZone] = []
    policy: list[PolicyTarget] = []
    seen_policy: set[tuple[str, str, str]] = set()
    seen_ids: set[str] = set()
    for step, entry_key in zip(entries, entry_keys, strict=True):
        step_id, _step_class = _step_identity(step)
        if step_id in seen_ids:
            raise ValueError(f"contract declaration duplicates step id: {step_id}")
        seen_ids.add(step_id)
        if _version_tuple(step.get("minimum"), "minimum") < floor_tuple:
            continue
        if entry_key in excluded_keys:
            continue
        zone, step_policy = classifier.classify_step(step)
        zones.append(zone)
        for entry in step_policy:
            key = (entry.step_id, entry.path, entry.retiring_seam)
            if key not in seen_policy:
                seen_policy.add(key)
                policy.append(entry)
    return ZoneReport(floor, len(entries), len(excluded_keys), tuple(zones), tuple(policy))


def classify_steps(data: Any) -> ZoneReport:
    """Classify every active step of one parsed contract declaration."""
    if not isinstance(data, dict):
        raise ValueError("contract declaration is not a mapping")
    floor = str(data.get("direct_upgrade_floor", ""))
    floor_tuple = _version_tuple(data.get("direct_upgrade_floor"), "direct_upgrade_floor")
    raw_steps = data.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ValueError("'steps' must be a non-empty list in the contract declaration")
    _validate_step_entries(raw_steps)
    superseded = _superseded_ids(raw_steps, floor_tuple)
    minimum_by_id = {_step_identity(step)[0]: str(step.get("minimum")) for step in raw_steps}
    excluded_keys = {f"{minimum_by_id[step_id]}/{step_id}" for step_id in superseded}
    entry_keys = [f"{step.get('minimum')}/{_step_identity(step)[0]}" for step in raw_steps]
    return _zone_report(raw_steps, floor, excluded_keys, entry_keys)


def format_report(report: ZoneReport) -> str:
    """Return the human-readable zone report for one classification."""
    counts = report.zone_counts()
    lines = [
        "Contract step ownership zones",
        f"Floor: {report.floor}; declared steps: {report.declared_count}; "
        f"superseded ids excluded: {report.superseded_count}",
        f"Active steps: {len(report.steps)}",
        *(f"  {zone}: {counts[zone]}" for zone in ZONE_ORDER),
        f"  informational (reported apart): {len(report.informational_ids())}",
    ]
    informational = report.informational_ids()
    if informational:
        lines.append(f"Informational steps: {', '.join(informational)}")
    policy_steps = {entry.step_id for entry in report.policy_targets}
    lines.append(
        f"Policy-in-project-file steps: {len(policy_steps)} ({len(report.policy_targets)} targets)"
    )
    lines.extend(
        f"  {entry.step_id}: {entry.path} -> {entry.retiring_seam}"
        for entry in report.policy_targets
    )
    return "\n".join(lines) + "\n"


def report_as_dict(report: ZoneReport) -> dict[str, Any]:
    """Return one classification as a JSON-serializable mapping."""
    return {
        "direct_upgrade_floor": report.floor,
        "declared": report.declared_count,
        "active": len(report.steps),
        "superseded_excluded": report.superseded_count,
        "zones": report.zone_counts(),
        "informational": list(report.informational_ids()),
        "steps": [
            {
                "id": step.step_id,
                "class": step.step_class,
                "zone": step.zone,
                "targets": list(step.target_paths),
            }
            for step in report.steps
        ],
        "policy_targets": [
            {
                "step": entry.step_id,
                "path": entry.path,
                "retiring_seam": entry.retiring_seam,
            }
            for entry in report.policy_targets
        ],
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the classifier command line."""
    parser = argparse.ArgumentParser(description="Classify contract steps by ownership zone")
    parser.add_argument(
        "--contract",
        help="Path to project_contract.yml (default: the shipped declaration)",
        default=None,
        type=str,
    )
    parser.add_argument(
        "--json",
        help="Print the classification as JSON instead of text",
        action="store_true",
        dest="json_output",
    )
    return parser.parse_args(argv)


def classify_vintage(vintage: Any) -> ZoneReport:
    """
    Classify every active step of one loader-parsed declaration.

    Retirement derives directly from the loader's resolved data — each
    step's ``version_key`` against the active steps'
    ``supersedes_version_keys`` — with no re-resolution and no key
    reconstruction on this path; raw-dict validation stays separate in
    :func:`classify_steps`.
    """
    floor = str(vintage.direct_upgrade_floor)
    floor_tuple = _version_tuple(floor, "direct_upgrade_floor")
    entries = [_loader_step_dict(step) for step in vintage.steps]
    entry_keys: list[str] = []
    for step in vintage.steps:
        if not step.version_key:
            raise ValueError(f"loader step {step.id!r} carries no version_key")
        entry_keys.append(step.version_key)
    excluded_keys = {
        key
        for step in vintage.steps
        if _version_tuple(step.minimum, "minimum") >= floor_tuple
        for key in step.supersedes_version_keys
    }
    return _zone_report(entries, floor, excluded_keys, entry_keys)


def _validate_raw_check_keys(contract_path: Path) -> None:
    """
    Refuse raw content-check keys outside the zone vocabulary.

    The shared loader tolerates keys it does not read (legacy inline
    declarations parse as they always have), but this report has always
    refused a malformed check at its own boundary, so the raw sources are
    validated here for exactly the steps classification reaches: the
    active window (``minimum`` at or after the floor) minus steps an
    active step supersedes. Retired and superseded steps are not checked.
    """
    payload = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
    sources = [payload]
    if isinstance(payload, dict) and "steps" not in payload:
        releases = contract_path.parent / "contract_steps"
        if releases.is_dir():
            sources.extend(
                yaml.safe_load(release.read_text(encoding="utf-8"))
                for release in sorted(releases.glob("*.yml"))
                if release.is_file()
            )
    steps: list[dict[str, Any]] = []
    for source in sources:
        if isinstance(source, dict):
            steps.extend(
                step
                for step in source.get("steps") or []
                if isinstance(step, dict) and isinstance(step.get("id"), str)
            )
    if not isinstance(payload, dict):
        return
    floor = _version_tuple(payload.get("direct_upgrade_floor"), "direct_upgrade_floor")
    superseded = _superseded_ids(steps, floor)
    minimum_by_id = {step["id"]: step.get("minimum") for step in steps}
    excluded_keys = {f"{minimum_by_id[step_id]}/{step_id}" for step_id in superseded}
    for step in steps:
        if _version_tuple(step.get("minimum"), "minimum") < floor:
            continue
        if f"{step.get('minimum')}/{step['id']}" in excluded_keys:
            continue
        _step_targets(step, step["id"])


def main(argv: list[str] | None = None) -> int:
    """Print the ownership-zone classification for one declaration."""
    args = _parse_args(argv)
    contract_path = Path(args.contract) if args.contract else _DEFAULT_CONTRACT_PATH
    try:
        from quickscale_core.manifest.loader import load_project_contract_vintage

        vintage = load_project_contract_vintage(contract_path)
        _validate_raw_check_keys(contract_path)
        report = classify_vintage(vintage)
    except (OSError, ValueError, yaml.YAMLError, ManifestError) as error:
        lines = [line.strip() for line in str(error).splitlines() if line.strip()]
        message = lines[0] if lines else type(error).__name__
        print(f"ERROR: {message}", file=sys.stderr)
        return 2
    if args.json_output:
        print(json.dumps(report_as_dict(report), indent=2))
    else:
        print(format_report(report), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
