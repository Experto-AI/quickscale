"""
Merge-resolution walkers for the project-contract vintage gate.

A merge resolution can introduce contract bytes that no non-merge commit
carries, so it is compared against every parent: a template or runtime change
needs a new adoption step, a reintroduced or shared id collides, a manifest
step keeps its identity, and an existing project step's evidence keeps its id.
The facade imports these names from this defining sibling, never through the
facade (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

from _vintage_classes import (
    _step_class_violations,
    region_changes_confined,
)
from _vintage_declaration import (
    DECLARATION_PATH,
    _any_declaration_path,
    _declaration_paths_at,
)
from _vintage_emission import (
    TEMPLATE_ROOT,
    _generator_paths,
    _revision_emission_mapping_changed,
    _revision_emitted_sources,
    _revision_mappings_available,
    _runtime_contract_paths_between,
    _template_contract_paths,
)
from _vintage_git import (
    _file_at_commit,
    _git,
    _merge_resolution_paths,
    _path_exists_at,
)
from _vintage_identity import _merge_commit_identity_violations
from _vintage_manifest import (
    Violation,
    _declared_step_bodies_at,
    _declared_step_ids_at,
    _foreign_declared_step_ids,
    _manifest_paths_present_at,
    _merge_combined_id_violations,
    _merge_declaration_id_collision,
    _merge_declares_new_step,
    _merge_new_declaration_step_ids,
    _source_reference_path,
    _tree_declared_module_ids_at,
)
from _vintage_module_runtime import (
    _module_runtime_contract_paths,
    _runtime_beyond_prose,
)
from _vintage_module_vintages import (
    _historical_module_ids,
    _module_vintages_violations,
    _tree_manifest_modules_at,
    _tree_module_vintages_at,
    _tree_release_modules_at,
)


def _merge_contract_paths(
    commit: str,
    parents: tuple[str, ...],
    runtime_watched: bool,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], bool]:
    """Return resolution paths, template/runtime contract paths, and mapping flag."""
    # A merge resolution can introduce contract bytes that no
    # non-merge commit carries; inherited changes are not resolutions.
    resolution_paths = _merge_resolution_paths(commit)
    template_candidates = any(path.startswith(TEMPLATE_ROOT) for path in resolution_paths)
    template_paths = _template_contract_paths(
        resolution_paths,
        emitted_before=lambda path: any(
            path in _revision_emitted_sources(parent) for parent in parents
        ),
        emitted_after=lambda path: path in _revision_emitted_sources(commit),
        checked_out_fallback=template_candidates
        and not _revision_mappings_available((*parents, commit)),
    )
    mapping_changed = bool(_generator_paths(resolution_paths)) and (
        _revision_emission_mapping_changed(commit)
    )
    runtime_paths = (
        _runtime_contract_paths_between(resolution_paths, before=parents, after=commit)
        if runtime_watched
        else ()
    )
    return resolution_paths, template_paths, runtime_paths, mapping_changed


def _merge_contract_violation(
    commit: str,
    parents: tuple[str, ...],
    resolution_paths: tuple[str, ...],
    contract_paths: tuple[str, ...],
    mapping_changed: bool,
    pre_baseline: bool,
) -> Violation | None:
    """Return the missing-adoption-step violation for one merge resolution."""
    if pre_baseline or not (contract_paths or mapping_changed):
        return None
    if _merge_declares_new_step(commit, parents):
        return None
    subject = _git("show", "-s", "--format=%s", commit).strip()
    return Violation(
        commit,
        subject,
        contract_paths or _generator_paths(resolution_paths),
        reason="merge resolution with no new adoption step id",
    )


def _merge_collision_violation(
    commit: str,
    parents: tuple[str, ...],
    resolution_paths: tuple[str, ...],
    pre_baseline: bool,
) -> Violation | None:
    """Return the id-collision violation for one merge resolution."""
    if pre_baseline or not _any_declaration_path(resolution_paths):
        return None
    if not _merge_declaration_id_collision(commit, parents):
        return None
    subject = _git("show", "-s", "--format=%s", commit).strip()
    return Violation(
        commit,
        subject,
        (DECLARATION_PATH,),
        reason="step id collides with another declaration",
    )


def _merge_manifest_violations(
    commit: str,
    parents: tuple[str, ...],
    resolution_paths: tuple[str, ...],
    pre_baseline: bool,
) -> list[Violation]:
    """
    Return module-vintage identity violations for a merge's whole tree.

    The comparison runs against every parent's aggregate even when no
    single file differs from both parents: a resolution can take one
    parent's manifest and the other's release tree, dropping a vintage
    both parents declared while no path is a combined-diff resolution.
    A module whose aggregate equals any parent's is inherited and passes.
    """
    if pre_baseline:
        return []

    def historical_for(module: str) -> set[str]:
        ids: set[str] = set()
        for parent in parents:
            ids |= _historical_module_ids(parent, module)
        return ids

    def foreign_for(module: str) -> frozenset[str]:
        foreign = _tree_declared_module_ids_at(commit, exclude_module=module)
        foreign |= frozenset(_declared_step_ids_at(commit))
        for parent in parents:
            foreign |= _foreign_declared_step_ids(parent, _source_reference_path(module))
        return foreign

    current_paths = (
        tuple(_manifest_paths_present_at(commit))
        + _declaration_paths_at(commit)
        + (DECLARATION_PATH,)
    )
    return _module_vintages_violations(
        parent_maps=[_tree_module_vintages_at(parent) for parent in parents],
        current_map=_tree_module_vintages_at(commit),
        changed_paths=tuple(dict.fromkeys((*resolution_paths, *current_paths))),
        commit=commit,
        subject=_git("show", "-s", "--format=%s", commit).strip(),
        historical_for=historical_for,
        foreign_for=foreign_for,
        current_manifest_modules=_tree_manifest_modules_at(commit),
        parent_release_modules=set().union(
            *(_tree_release_modules_at(parent) for parent in parents)
        )
        if parents
        else set(),
    )


def _merge_step_class_violations(
    commit: str,
    parents: tuple[str, ...],
    resolution_paths: tuple[str, ...],
    template_paths: tuple[str, ...],
    runtime_paths: tuple[str, ...],
    mapping_changed: bool,
    step_classes_checked: bool,
    module_runtime_paths: tuple[str, ...],
    runtime_adoption_checked: bool,
) -> list[Violation]:
    """Return step-class violations for one merge resolution."""
    if not step_classes_checked or not _any_declaration_path(resolution_paths):
        return []
    return _step_class_violations(
        commit=commit,
        subject=_git("show", "-s", "--format=%s", commit).strip(),
        steps=_declared_step_bodies_at(commit),
        new_ids=_merge_new_declaration_step_ids(commit, parents),
        template_paths=template_paths,
        runtime_paths=runtime_paths,
        mapping_changed=mapping_changed,
        revisions=(*parents, commit),
        module_runtime_paths=module_runtime_paths,
        runtime_adoption_checked=runtime_adoption_checked,
        region_confined=region_changes_confined(
            template_paths,
            revisions=(*parents, commit),
            before_text=lambda path: tuple(_file_at_commit(parent, path) for parent in parents),
            after_text=lambda path: _file_at_commit(commit, path),
        ),
    )


def _merge_commit_violations(
    commit: str,
    parents: tuple[str, ...],
    pre_baseline: bool,
    runtime_watched: bool,
    step_classes_checked: bool,
    step_identity_checked: bool,
    runtime_adoption_checked: bool,
) -> list[Violation]:
    """Violations for one merge commit, against every parent."""
    resolution_paths, template_paths, runtime_paths, mapping_changed = _merge_contract_paths(
        commit, parents, runtime_watched
    )
    runtime_paths = _runtime_beyond_prose(
        runtime_paths,
        before_text=lambda path: tuple(
            _file_at_commit(parent, path) if _path_exists_at(parent, path) else None
            for parent in parents
        ),
        after_text=lambda path: (
            _file_at_commit(commit, path) if _path_exists_at(commit, path) else None
        ),
    )
    module_runtime_paths = (
        _module_runtime_contract_paths(
            resolution_paths,
            before_text=lambda path: tuple(
                _file_at_commit(parent, path) if _path_exists_at(parent, path) else None
                for parent in parents
            ),
            after_text=lambda path: (
                _file_at_commit(commit, path) if _path_exists_at(commit, path) else None
            ),
        )
        if runtime_adoption_checked
        else ()
    )
    contract_paths = template_paths + runtime_paths + module_runtime_paths
    violations: list[Violation] = []
    violations.extend(
        _merge_commit_identity_violations(commit, parents, resolution_paths, step_identity_checked)
    )
    contract_violation = _merge_contract_violation(
        commit,
        parents,
        resolution_paths,
        contract_paths,
        mapping_changed,
        pre_baseline,
    )
    if contract_violation is not None:
        violations.append(contract_violation)
    if not pre_baseline:
        violations.extend(_merge_combined_id_violations(commit, parents))
    collision_violation = _merge_collision_violation(
        commit, parents, resolution_paths, pre_baseline
    )
    if collision_violation is not None:
        violations.append(collision_violation)
    violations.extend(_merge_manifest_violations(commit, parents, resolution_paths, pre_baseline))
    violations.extend(
        _merge_step_class_violations(
            commit,
            parents,
            resolution_paths,
            template_paths,
            runtime_paths,
            mapping_changed,
            step_classes_checked,
            module_runtime_paths,
            runtime_adoption_checked,
        )
    )
    return violations
