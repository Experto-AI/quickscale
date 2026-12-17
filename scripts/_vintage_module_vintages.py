"""
Module vintages aggregated across manifests and release-file entries.

A module vintage is declared in two places during the folding transition: a
manifest's own ``contract_vintage`` block (source manifest and bundled
snapshot alike) and a ``module_steps`` entry in a ``contract_steps/<release>.yml``
file.  The gate compares vintages by logical ``(module, legacy name)`` identity
aggregated across both sources at each revision, so moving a vintage from a
manifest block into its release file byte-for-byte is neither a removal nor a
new step, while dropping the logical tuple or changing its text under the same
legacy name fails the manifest-identity rules.  Release entries carry the raw
authored strings (adoption tokens unresolved), exactly as a manifest block
does, so a byte-equivalent move compares equal.  The facade imports these names
from this defining sibling, never through the facade (decisions.md,
Split-Facade Seams).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

import yaml
from _vintage_declaration import (
    DECLARATION_PATH,
    DECLARATION_RELEASES_PATH,
    _declaration_contents_at,
    _declaration_contents_in_index,
    _is_declaration_path,
    _safe_load,
)
from _vintage_git import VintageError, _file_in_index, _git, _staged_paths
from _vintage_manifest import (
    ModuleVintage,
    Violation,
    _is_module_manifest_path,
    _manifest_declared_ids_at,
    _manifest_module_name,
    _manifest_paths_at,
    _manifest_paths_present_at,
    _manifest_vintage_at,
    _module_vintage,
    _source_reference_path,
)

#: Per-revision aggregate caches: a revision's tree never changes, and the
#: range walk revisits the same revisions from several roots.
_TREE_MODULE_VINTAGES_AT: dict[str, dict[str, tuple[ModuleVintage, ...]]] = {}
_RELEASE_MODULE_VINTAGES_AT: dict[str, dict[str, tuple[ModuleVintage, ...]]] = {}
_HISTORICAL_MODULE_IDS: dict[tuple[str, str], frozenset[str]] = {}
_HISTORICAL_RELEASE_MODULES: dict[str, dict[str, frozenset[str]]] = {}


def _vintage_sort_key(vintage: ModuleVintage) -> tuple[str, str, tuple[str, ...]]:
    return (vintage.id or "", vintage.minimum or "", vintage.text)


def _release_module_vintages(content: str, path: str) -> dict[str, tuple[ModuleVintage, ...]]:
    """
    Parse one release file's raw ``module_steps`` entries by module.

    Malformed shapes fail closed, mirroring the manifest-block parser; the
    split declaration contents are already refused by the packaged loader
    for shape errors it owns (unknown keys, a ``minimum`` naming another
    release), so this parser stays raw to keep byte-equivalence with the
    block a move carried.
    """
    if not content or path == DECLARATION_PATH:
        return {}
    try:
        data = _safe_load(content)
    except yaml.YAMLError as error:
        raise VintageError(f"cannot parse {path}: {error}") from None
    if not isinstance(data, dict):
        raise VintageError(f"{path} must be a mapping")
    raw_entries = data.get("module_steps")
    if raw_entries is None:
        return {}
    if not isinstance(raw_entries, list):
        raise VintageError(f"{path} module_steps must be a list")
    grouped: dict[str, set[ModuleVintage]] = {}
    for entry in raw_entries:
        module, vintage = _release_module_vintage(entry, path)
        grouped.setdefault(module, set()).add(vintage)
    return {module: _sorted_vintages(vintages) for module, vintages in grouped.items()}


def _release_module_vintage(entry: object, path: str) -> tuple[str, ModuleVintage]:
    """Return one raw ``module_steps`` entry as its module and vintage."""
    if not isinstance(entry, dict):
        raise VintageError(f"{path} module_steps entries must be mappings")
    module = entry.get("module")
    if not isinstance(module, str) or not module:
        raise VintageError(f"{path} module_steps.module must be a non-empty string")
    minimum = entry.get("minimum", _release_stem(path))
    if minimum is not None and not isinstance(minimum, str):
        raise VintageError(f"{path} module_steps.minimum must be a string")
    step_id = entry.get("id")
    if step_id is not None and (not isinstance(step_id, str) or not step_id):
        raise VintageError(f"{path} module_steps.id must be a non-empty string")
    return module, ModuleVintage(
        id=step_id,
        minimum=minimum,
        text=_release_module_steps(entry.get("manual_adoption_steps", []), path),
    )


def _release_module_steps(steps_raw: object, path: str) -> tuple[str, ...]:
    """Return one entry's adoption steps, failing closed on a malformed list."""
    if steps_raw is None:
        steps_raw = []
    if not isinstance(steps_raw, list) or any(not isinstance(step, str) for step in steps_raw):
        raise VintageError(f"{path} module_steps.manual_adoption_steps must be a list of strings")
    return tuple(steps_raw)


def _release_stem(path: str) -> str:
    """Return the release stem of a ``contract_steps/<release>.yml`` path."""
    name = path.rsplit("/", 1)[-1]
    return name[:-4] if name.endswith(".yml") else name


def _sorted_vintages(
    vintages: Iterable[ModuleVintage],
) -> tuple[ModuleVintage, ...]:
    return tuple(sorted(set(vintages), key=_vintage_sort_key))


def _aggregate_module_vintages(
    manifests: dict[str, set[ModuleVintage]],
    contents: Iterable[tuple[str, str]],
) -> dict[str, tuple[ModuleVintage, ...]]:
    """Merge manifest-block vintages with release-file entries by module."""
    grouped: dict[str, set[ModuleVintage]] = {
        module: set(vintages) for module, vintages in manifests.items()
    }
    for path, content in contents:
        for module, vintages in _release_module_vintages(content, path).items():
            grouped.setdefault(module, set()).update(vintages)
    return {module: _sorted_vintages(vintages) for module, vintages in grouped.items() if vintages}


def _tree_module_vintages_at(commit: str) -> dict[str, tuple[ModuleVintage, ...]]:
    """Every module's logical vintages declared in one revision's tree."""
    cached = _TREE_MODULE_VINTAGES_AT.get(commit)
    if cached is None:
        manifests: dict[str, set[ModuleVintage]] = {}
        for path in _manifest_paths_present_at(commit):
            vintage = _manifest_vintage_at(commit, path)
            if vintage is not None:
                manifests.setdefault(_manifest_module_name(path), set()).add(vintage)
        cached = _aggregate_module_vintages(manifests, _declaration_contents_at(commit))
        _TREE_MODULE_VINTAGES_AT[commit] = cached
    return cached


def _index_manifest_paths() -> tuple[str, ...]:
    """Return the manifest paths the index view reads (HEAD's tree plus staged adds)."""
    paths = set(_manifest_paths_present_at("HEAD")) | {
        path for path in _staged_paths() if _is_module_manifest_path(path)
    }
    return tuple(sorted(paths))


def _index_module_vintages() -> dict[str, tuple[ModuleVintage, ...]]:
    """Every module's logical vintages declared in the index."""
    manifests: dict[str, set[ModuleVintage]] = {}
    for path in _index_manifest_paths():
        vintage = _module_vintage(_file_in_index(path), f"{path} in the index")
        if vintage is not None:
            manifests.setdefault(_manifest_module_name(path), set()).add(vintage)
    return _aggregate_module_vintages(manifests, _declaration_contents_in_index())


def _release_module_vintages_at(commit: str) -> dict[str, tuple[ModuleVintage, ...]]:
    """One revision's release-file module entries, by module."""
    cached = _RELEASE_MODULE_VINTAGES_AT.get(commit)
    if cached is None:
        cached = _aggregate_module_vintages({}, _declaration_contents_at(commit))
        _RELEASE_MODULE_VINTAGES_AT[commit] = cached
    return cached


def _historical_release_modules(commit: str) -> dict[str, frozenset[str]]:
    """Every id each module's release-file entries declared at or before ``commit``."""
    cached = _HISTORICAL_RELEASE_MODULES.get(commit)
    if cached is None:
        output = _git(
            "log",
            "--full-history",
            "--format=%H",
            commit,
            "--",
            DECLARATION_RELEASES_PATH,
        )
        grouped: dict[str, set[str]] = {}
        for sha in output.splitlines():
            if not sha:
                continue
            for module, vintages in _release_module_vintages_at(sha).items():
                grouped.setdefault(module, set()).update(
                    vintage.id for vintage in vintages if vintage.id is not None
                )
        cached = {module: frozenset(ids) for module, ids in grouped.items()}
        _HISTORICAL_RELEASE_MODULES[commit] = cached
    return cached


def _historical_module_ids(commit: str, module_name: str) -> frozenset[str]:
    """Every id a module declared at or before ``commit``, from either source."""
    key = (commit, module_name)
    cached = _HISTORICAL_MODULE_IDS.get(key)
    if cached is None:
        ids = set(_manifest_declared_ids_at(commit, module_name))
        ids |= _historical_release_modules(commit).get(module_name, frozenset())
        cached = frozenset(ids)
        _HISTORICAL_MODULE_IDS[key] = cached
    return cached


def _declared_module_names(commit: str) -> set[str]:
    """Every module that ever declared a vintage at or before ``commit``."""
    names = {_manifest_module_name(path) for path in _manifest_paths_at(commit)}
    names |= set(_historical_release_modules(commit))
    return names


def _tree_manifest_modules_at(commit: str) -> set[str]:
    """Return the modules whose manifests are present in one revision's tree."""
    return {_manifest_module_name(path) for path in _manifest_paths_present_at(commit)}


def _tree_release_modules_at(commit: str) -> set[str]:
    """Return the modules with a release-file entry in one revision's tree."""
    return set(_release_module_vintages_at(commit))


def _index_manifest_modules() -> set[str]:
    """Return the modules whose manifests the index view reads."""
    return {_manifest_module_name(path) for path in _index_manifest_paths()}


def _module_paths(changed_paths: tuple[str, ...], module: str) -> tuple[str, ...]:
    """Return the changed paths declaring ``module``'s vintage, in changed order."""
    paths = tuple(
        path
        for path in changed_paths
        if (_is_module_manifest_path(path) and _manifest_module_name(path) == module)
        or _is_declaration_path(path)
    )
    return paths


def _module_vintages_violations(
    *,
    parent_maps: list[dict[str, tuple[ModuleVintage, ...]]],
    current_map: dict[str, tuple[ModuleVintage, ...]],
    changed_paths: tuple[str, ...],
    commit: str,
    subject: str,
    historical_for: Callable[[str], frozenset[str] | set[str]],
    foreign_for: Callable[[str], frozenset[str] | set[str]],
    current_manifest_modules: set[str],
    parent_release_modules: set[str],
) -> list[Violation]:
    """
    Fail a module vintage edit that does not give the changed step a new identity.

    ``parent_maps`` is every revision the edit is compared against: the first
    parent for an ordinary commit, every parent for a merge resolution, the
    compared revisions for the staged index.  A module whose aggregate equals
    any parent's is inherited, not authored.  A module that vanished because
    its manifest file was deleted wholesale (and no release entry ever
    declared it) is a retirement, not a dropped step.
    """
    violations: list[Violation] = []
    modules = set(current_map)
    for parent_map in parent_maps:
        modules |= set(parent_map)
    for module in sorted(modules):
        current = current_map.get(module, ())
        parents = [parent_map.get(module, ()) for parent_map in parent_maps]
        if any(parent == current for parent in parents):
            continue
        paths = _module_paths(changed_paths, module) or (_source_reference_path(module),)
        violation = _module_identity_violation(
            parents=parents,
            current=current,
            historical=historical_for(module),
            foreign=foreign_for(module),
            retired=(
                module not in current_manifest_modules and module not in parent_release_modules
            ),
            commit=commit,
            subject=subject,
            paths=paths,
        )
        if violation is not None:
            violations.append(violation)
    return violations


def _module_identity_violation(
    *,
    parents: list[tuple[ModuleVintage, ...]],
    current: tuple[ModuleVintage, ...],
    historical: frozenset[str] | set[str],
    foreign: frozenset[str] | set[str],
    retired: bool,
    commit: str,
    subject: str,
    paths: tuple[str, ...],
) -> Violation | None:
    """Return the identity verdict for one module's aggregate vintage change."""
    if not current:
        if retired:
            return None
        return Violation(commit, subject, paths, reason="manifest contract_vintage removed")
    if len(current) > 1:
        return Violation(commit, subject, paths, reason="multiple module vintages for one module")
    parent_vintages = [vintage for parent in parents for vintage in parent]
    for vintage in current:
        if vintage in parent_vintages:
            continue
        if vintage.id is None:
            reason = (
                "manifest step id removed"
                if any(parent.id is not None for parent in parent_vintages)
                else "manifest steps changed without a step id"
            )
            return Violation(commit, subject, paths, reason=reason)
        if any(parent.id == vintage.id for parent in parent_vintages):
            return Violation(commit, subject, paths, reason="step text changed without a new id")
        if vintage.id in historical:
            return Violation(commit, subject, paths, reason="reintroduced step id")
        if vintage.id in foreign:
            return Violation(
                commit, subject, paths, reason="step id collides with another declaration"
            )
    return None
