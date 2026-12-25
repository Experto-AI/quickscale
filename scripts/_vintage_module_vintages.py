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

from _vintage_declaration import (
    DECLARATION_PATH,
    DECLARATION_RELEASES_PATH,
    _declaration_contents_at,
    _declaration_contents_in_index,
    _declaration_paths_at,
    _is_declaration_path,
)
from _vintage_git import (
    VintageError,
    _file_at_commit,
    _file_in_index,
    _staged_paths,
)
from _vintage_manifest import (
    MODULE_MANIFEST_ROOTS,
    ModuleVintage,
    Violation,
    _cached,
    _ever_revisions,
    _is_module_manifest_path,
    _manifest_module_name,
    _manifest_paths_present_at,
    _manifest_vintage_at,
    _module_vintage,
    _optional_id,
    _optional_string,
    _parse_mapping,
    _source_reference_path,
    _string_steps,
)

#: Per-revision aggregate caches: a revision's tree never changes, and the
#: sweep revisits the same revisions from several roots.
_TREE_MODULE_VINTAGES_AT: dict[str, dict[str, tuple[ModuleVintage, ...]]] = {}
_RELEASE_MODULE_VINTAGES_AT: dict[str, dict[str, tuple[ModuleVintage, ...]]] = {}
_EVER_MODULE_MAP: dict[tuple[str | None, str], dict[str, frozenset[str]]] = {}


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
    data = _parse_mapping(content, path)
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
    field = f"{path} module_steps"
    minimum = _optional_string(entry.get("minimum", _release_stem(path)), f"{field}.minimum")
    step_id = _optional_id(entry.get("id"), f"{field}.id")
    steps = _string_steps(entry.get("manual_adoption_steps", []), f"{field}.manual_adoption_steps")
    return module, ModuleVintage(id=step_id, minimum=minimum, text=steps)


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


def _manifests_by_module(
    paths: Iterable[str],
    vintage_for: Callable[[str], ModuleVintage | None],
) -> dict[str, set[ModuleVintage]]:
    """Group the vintages ``vintage_for`` reads at ``paths`` by module."""
    grouped: dict[str, set[ModuleVintage]] = {}
    for path in paths:
        vintage = vintage_for(path)
        if vintage is not None:
            grouped.setdefault(_manifest_module_name(path), set()).add(vintage)
    return grouped


def _sweep_module_vintages_at(
    sha: str,
) -> dict[str, tuple[ModuleVintage, ...]]:
    """Return one revision's module vintages without split-declaration validation."""
    manifests = _manifests_by_module(
        _manifest_paths_present_at(sha), lambda path: _manifest_vintage_at(sha, path)
    )
    contents = [(path, _file_at_commit(sha, path)) for path in _declaration_paths_at(sha)]
    return _aggregate_module_vintages(manifests, contents)


def _tree_module_vintages_at(commit: str) -> dict[str, tuple[ModuleVintage, ...]]:
    """Every module's logical vintages declared in one revision's tree."""

    def produce() -> dict[str, tuple[ModuleVintage, ...]]:
        manifests = _manifests_by_module(
            _manifest_paths_present_at(commit), lambda path: _manifest_vintage_at(commit, path)
        )
        return _aggregate_module_vintages(manifests, _declaration_contents_at(commit))

    return _cached(_TREE_MODULE_VINTAGES_AT, commit, produce)


def _index_manifest_paths() -> tuple[str, ...]:
    """Return the manifest paths the index view reads (HEAD's tree plus staged adds)."""
    paths = set(_manifest_paths_present_at("HEAD")) | {
        path for path in _staged_paths() if _is_module_manifest_path(path)
    }
    return tuple(sorted(paths))


def _index_module_vintages() -> dict[str, tuple[ModuleVintage, ...]]:
    """Every module's logical vintages declared in the index."""
    manifests = _manifests_by_module(
        _index_manifest_paths(),
        lambda path: _module_vintage(_file_in_index(path), f"{path} in the index"),
    )
    return _aggregate_module_vintages(manifests, _declaration_contents_in_index())


def _release_module_vintages_at(commit: str) -> dict[str, tuple[ModuleVintage, ...]]:
    """One revision's release-file module entries, by module."""
    return _cached(
        _RELEASE_MODULE_VINTAGES_AT,
        commit,
        lambda: _aggregate_module_vintages({}, _declaration_contents_at(commit)),
    )


def _ever_module_map(rev: str, start: str | None) -> dict[str, frozenset[str]]:
    """
    Return every module id declared at ``rev`` or in ``start..rev`` by module.

    The sweep walks only manifest/release-touching revisions in the bounded
    range, mirroring ``_ever_step_ids`` for project steps, so ids of modules
    retired inside the range stay in the alias namespace.
    """

    def produce() -> dict[str, frozenset[str]]:
        grouped: dict[str, set[str]] = {}
        paths = (*MODULE_MANIFEST_ROOTS, DECLARATION_RELEASES_PATH)
        for sha, _is_seed in _ever_revisions(rev, start, paths):
            for module, vintages in _sweep_module_vintages_at(sha).items():
                grouped.setdefault(module, set()).update(
                    vintage.id for vintage in vintages if vintage.id is not None
                )
        return {module: frozenset(ids) for module, ids in grouped.items()}

    return _cached(_EVER_MODULE_MAP, (start, rev), produce)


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


def _published_module_violations(
    commit: str,
    subject: str,
    current_map: dict[str, tuple[ModuleVintage, ...]],
    current_manifest_modules: set[str],
    *,
    floor: object = None,
    identity_since: object = None,
    head_rev: str | tuple[str, ...] | None = None,
) -> list[Violation]:
    """
    Return violations for published module vintages missing at the head.

    A module vintage shipped by an eligible tag keeps its exact tuple
    (id, minimum, text) across manifest and release-file sources: replacing
    it in place, even under a fresh id, edits a released obligation.  A
    module retired wholesale (no manifest and no entry) is exempt.
    """
    from _vintage_manifest import _eligible_tag_stems  # noqa: PLC0415

    violations: list[Violation] = []
    for stem, tag_commit in _eligible_tag_stems(floor, identity_since, head_rev):
        for module, vintages in sorted(_tree_module_vintages_at(tag_commit).items()):
            if module not in current_manifest_modules and module not in current_map:
                continue
            current = current_map.get(module, ())
            for vintage in vintages:
                if vintage not in current:
                    violations.append(
                        Violation(
                            commit,
                            subject,
                            (_source_reference_path(module),),
                            reason=(
                                f"published module vintage {stem}/{module}/{vintage.id} "
                                "removed or replaced in a released declaration"
                            ),
                        )
                    )
    return violations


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
