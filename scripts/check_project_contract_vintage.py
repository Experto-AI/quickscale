#!/usr/bin/env python3
"""
Require an adoption step for generated-project contract changes.

The gate compares two trees — the selected base revision and the head
revision (or, with ``--staged``, ``HEAD`` and the index) — never the commits
between them.  A template the generator emits (the watched set derives from
the generator's authoritative emission mapping, evaluated with each
revision's own generator package), a public ``quickscale_core.runtime``
module, or a shipped module's runtime tree that differs between the trees
is a contract change; a generator change that alters the emitted file set
is one too, as is a change to a core-rendered frontend region body
(Dockerfile or Compose) in ``project_blocks.py``.  Such a change requires
the head declaration to declare a step id the base declaration's sweep
never declared, classified for the changed
surfaces (managed destinations regenerate, region destinations sync inside
their marker pair, user-owned destinations are ``manual`` with a
content/hash check, runtime-only changes may be ``package``, and a changed
shipped module binds its embedded evidence in ``modules/<name>/``).

Per-step identity, module vintages, and alias collisions use the same
endpoint comparison: an existing step whose semantic body (class, check
and targets, package minimum, supersession, structured-evidence marker,
lockstep threshold) changed keeps its id only for a prose edit carrying
the ``prose_only: true`` marker; a module vintage that changed text, lost its id, or was removed
without retiring its module needs a new id; a new legacy id that another
declaration declares (within the sweep from the direct-upgrade floor's
published tag) collides.  A byte-equivalent move between a manifest block
and its release-file entry is neither a removal nor a new step.

A check target declaring zero or multiple modes, or a malformed mode
value, refuses at the compared head revision whatever the step's age:
the shape rule covers every declared step, not only newly declared ids.
The staged index is held to the same rule, inherited merge declarations
included.

The rule applies when the declaration exists at the base tree: a range
starting before the declaration was introduced is exempt, and deleting
the declaration later cannot switch enforcement off.  The ``*_since``
declaration fields activate the runtime watch, step classes, runtime
adoption, and step identity at the compared trees.  The range base is
selected, in order, from ``--base-ref``, ``PROJECT_VINTAGE_BASE_REF``, the
GitHub event payload, ``GITHUB_BASE_REF``, the last release tag ancestral
to the head, or the head's root commit.  ``--head-ref`` defaults to
``HEAD``.  ``--staged`` checks the index instead of a commit range for
pre-commit; it covers the same rules but does not compare the emission
mapping (a staged tree has no revision to execute).

Exit codes: 0 - the diff declares a fresh adoption step where required;
1 - a contract change lacks one; 2 - Git or input failure (fail closed).
"""

# ruff: noqa: E402 — the sys.path bootstrap must precede the sibling imports.

from __future__ import annotations

import argparse as argparse
import sys
from pathlib import Path

# Ensure the private siblings are importable whether this file is executed
# directly (``sys.path[0]`` is ``scripts/``) or imported with only the
# repository root on ``sys.path`` (``scripts.check_project_contract_vintage``).
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from _vintage_check_modes import _step_check_shape_violations as _step_check_shape_violations
from _vintage_classes import _step_class_violations as _step_class_violations
from _vintage_classes import region_changes_confined as region_changes_confined
from _vintage_declaration import DECLARATION_PATH as DECLARATION_PATH
from _vintage_declaration import DECLARATION_RELEASES_PATH as DECLARATION_RELEASES_PATH
from _vintage_declaration import _any_declaration_path as _any_declaration_path
from _vintage_declaration import _declaration_paths_at as _declaration_paths_at
from _vintage_declaration import _is_declaration_path as _is_declaration_path
from _vintage_declaration import _report as _report
from _vintage_emission import COMPOSE_TEMPLATE_PATH as COMPOSE_TEMPLATE_PATH
from _vintage_emission import DOCKERFILE_TEMPLATE_PATH as DOCKERFILE_TEMPLATE_PATH
from _vintage_emission import GENERATOR_PACKAGE_ROOT as GENERATOR_PACKAGE_ROOT
from _vintage_emission import PACKAGE_ROOT as PACKAGE_ROOT
from _vintage_emission import PROJECT_BLOCKS_PATH as PROJECT_BLOCKS_PATH
from _vintage_emission import RUNTIME_PACKAGE_ROOT as RUNTIME_PACKAGE_ROOT
from _vintage_emission import TEMPLATE_ROOT as TEMPLATE_ROOT
from _vintage_emission import _core_region_body_contract_paths as _core_region_body_contract_paths
from _vintage_emission import _dockerfile_body_contract_paths as _dockerfile_body_contract_paths
from _vintage_emission import _generator_paths as _generator_paths
from _vintage_emission import (
    _revision_emission_mapping_changed as _revision_emission_mapping_changed,
)
from _vintage_emission import _revision_emitted_sources as _revision_emitted_sources
from _vintage_emission import _revision_mappings_available as _revision_mappings_available
from _vintage_emission import _runtime_contract_paths_between as _runtime_contract_paths_between
from _vintage_emission import _template_contract_paths as _template_contract_paths
from _vintage_git import REPO_ROOT as REPO_ROOT
from _vintage_git import ZERO_SHA_RE as ZERO_SHA_RE
from _vintage_git import VintageError as VintageError
from _vintage_git import _diff_paths as _diff_paths
from _vintage_git import _file_at_commit as _file_at_commit
from _vintage_git import _git as _git
from _vintage_git import _is_ancestor as _is_ancestor
from _vintage_git import _path_exists_at as _path_exists_at
from _vintage_git import _range_base as _range_base
from _vintage_git import _resolve_commit as _resolve_commit
from _vintage_git import _select_base_ref as _select_base_ref
from _vintage_git import _tag_commit as _tag_commit
from _vintage_identity import STEP_IDENTITY_FIELD as STEP_IDENTITY_FIELD
from _vintage_identity import _published_tag_violations as _published_tag_violations
from _vintage_identity import _step_identity_violations as _step_identity_violations
from _vintage_identity import _supersession_violations as _supersession_violations
from _vintage_manifest import DIRECT_UPGRADE_FLOOR_FIELD as DIRECT_UPGRADE_FLOOR_FIELD
from _vintage_manifest import MODULE_MANIFEST_FILENAME as MODULE_MANIFEST_FILENAME
from _vintage_manifest import MODULE_MANIFEST_ROOTS as MODULE_MANIFEST_ROOTS
from _vintage_manifest import RUNTIME_ADOPTION_FIELD as RUNTIME_ADOPTION_FIELD
from _vintage_manifest import RUNTIME_WATCH_FIELD as RUNTIME_WATCH_FIELD
from _vintage_manifest import STEP_CLASSES_FIELD as STEP_CLASSES_FIELD
from _vintage_manifest import ModuleVintage as ModuleVintage
from _vintage_manifest import Violation as Violation
from _vintage_manifest import _declaration_exists_at as _declaration_exists_at
from _vintage_manifest import _declaration_field_at as _declaration_field_at
from _vintage_manifest import _declaration_value_at as _declaration_value_at
from _vintage_manifest import _declared_step_bodies_at as _declared_step_bodies_at
from _vintage_manifest import _declared_step_ids as _declared_step_ids
from _vintage_manifest import _declared_step_ids_at as _declared_step_ids_at
from _vintage_manifest import _effective_floor as _effective_floor
from _vintage_manifest import _eligible_step_ids as _eligible_step_ids
from _vintage_manifest import _ever_step_ids as _ever_step_ids
from _vintage_manifest import _foreign_declared_step_ids as _foreign_declared_step_ids
from _vintage_manifest import _is_module_manifest_path as _is_module_manifest_path
from _vintage_manifest import _module_vintage as _module_vintage
from _vintage_manifest import _source_reference_path as _source_reference_path
from _vintage_manifest import _superseded_bare_ids as _superseded_bare_ids
from _vintage_manifest import _sweep_start as _sweep_start
from _vintage_module_runtime import (
    _module_runtime_contract_paths as _module_runtime_contract_paths,
)
from _vintage_module_runtime import _runtime_beyond_prose as _runtime_beyond_prose
from _vintage_module_vintages import _ever_module_map as _ever_module_map
from _vintage_module_vintages import _module_vintages_violations as _module_vintages_violations
from _vintage_module_vintages import (
    _published_module_violations as _published_module_violations,
)
from _vintage_module_vintages import _tree_manifest_modules_at as _tree_manifest_modules_at
from _vintage_module_vintages import _tree_module_vintages_at as _tree_module_vintages_at
from _vintage_module_vintages import _tree_release_modules_at as _tree_release_modules_at
from _vintage_staged import _staged_violation as _staged_violation

#: Every name the facade re-exports.  Per decisions.md § Split-Facade Seams a
#: facade re-exports public names only: incidental imported bindings stay
#: module attributes but are deliberately not part of the wildcard surface.
__all__ = [
    "DECLARATION_PATH",
    "DECLARATION_RELEASES_PATH",
    "GENERATOR_PACKAGE_ROOT",
    "MODULE_MANIFEST_FILENAME",
    "MODULE_MANIFEST_ROOTS",
    "ModuleVintage",
    "PACKAGE_ROOT",
    "REPO_ROOT",
    "RUNTIME_PACKAGE_ROOT",
    "TEMPLATE_ROOT",
    "VintageError",
    "Violation",
    "ZERO_SHA_RE",
    "main",
]


def _field_on(base: str, head: str, field: str) -> bool:
    """Return whether either endpoint's declaration activates ``field``."""
    return _declaration_field_at(base, field) or _declaration_field_at(head, field)


def _diff_contract_paths(
    base: str, head: str, paths: tuple[str, ...]
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], bool, bool]:
    """Return template, runtime, and module-runtime contract paths for the diff."""
    template_candidates = any(path.startswith(TEMPLATE_ROOT) for path in paths)
    template_paths = _template_contract_paths(
        paths,
        emitted_before=lambda path: path in _revision_emitted_sources(base),
        emitted_after=lambda path: path in _revision_emitted_sources(head),
        checked_out_fallback=template_candidates and not _revision_mappings_available((base, head)),
    )
    if PROJECT_BLOCKS_PATH in paths:
        emitted_sources = _revision_emitted_sources(base) | _revision_emitted_sources(head)
        body_paths = _core_region_body_contract_paths(
            paths,
            before_texts=(
                _file_at_commit(base, PROJECT_BLOCKS_PATH)
                if _path_exists_at(base, PROJECT_BLOCKS_PATH)
                else None,
            ),
            after_text=(
                _file_at_commit(head, PROJECT_BLOCKS_PATH)
                if _path_exists_at(head, PROJECT_BLOCKS_PATH)
                else None
            ),
            emitted_paths={
                path
                for path in (COMPOSE_TEMPLATE_PATH, DOCKERFILE_TEMPLATE_PATH)
                if path in emitted_sources
            },
        )
        template_paths = tuple(dict.fromkeys([*template_paths, *body_paths]))
    runtime_paths = (
        _runtime_contract_paths_between(paths, before=(base,), after=head)
        if _field_on(base, head, RUNTIME_WATCH_FIELD)
        else ()
    )
    runtime_paths = _runtime_beyond_prose(
        runtime_paths,
        before_text=lambda path: (
            (_file_at_commit(base, path),) if _path_exists_at(base, path) else ()
        ),
        after_text=lambda path: (
            _file_at_commit(head, path) if _path_exists_at(head, path) else None
        ),
    )
    runtime_adoption_checked = _field_on(base, head, RUNTIME_ADOPTION_FIELD)
    module_runtime_paths = (
        _module_runtime_contract_paths(
            paths,
            before_text=lambda path: (
                (_file_at_commit(base, path),) if _path_exists_at(base, path) else ()
            ),
            after_text=lambda path: (
                _file_at_commit(head, path) if _path_exists_at(head, path) else None
            ),
        )
        if runtime_adoption_checked
        else ()
    )
    mapping_changed = bool(_generator_paths(paths)) and _revision_emission_mapping_changed(
        base, head
    )
    return (
        template_paths,
        runtime_paths,
        module_runtime_paths,
        mapping_changed,
        runtime_adoption_checked,
    )


def _declared_surface_violations(
    base: str,
    head: str,
    subject: str,
    start: str | None,
    paths: tuple[str, ...],
    *,
    declaration_changed: bool,
    new_ids: set[str],
    template_paths: tuple[str, ...],
    runtime_paths: tuple[str, ...],
    module_runtime_paths: tuple[str, ...],
    mapping_changed: bool,
    runtime_adoption_checked: bool,
) -> list[Violation]:
    """Return check-shape, identity, module-vintage, and step-class violations for the diff."""
    violations: list[Violation] = []
    if _declaration_exists_at(head):
        head_bodies = _declared_step_bodies_at(head)
        violations.extend(
            _step_check_shape_violations(
                commit=head,
                subject=subject,
                steps=head_bodies,
            )
        )
        violations.extend(
            _supersession_violations(
                commit=head,
                subject=subject,
                steps=head_bodies,
            )
        )
    if declaration_changed:
        before_bodies = _declared_step_bodies_at(base)
        after_bodies = _declared_step_bodies_at(head)
        if _field_on(base, head, STEP_IDENTITY_FIELD):
            violations.extend(
                _step_identity_violations(
                    commit=head,
                    subject=subject,
                    before=(before_bodies,),
                    after=after_bodies,
                )
            )
        violations.extend(
            _published_tag_violations(
                head,
                subject,
                after_bodies,
                identity_since=(
                    _declaration_value_at(head, STEP_IDENTITY_FIELD)
                    if _field_on(base, head, STEP_IDENTITY_FIELD)
                    else None
                ),
                floor=_effective_floor(head),
                head_rev=head,
                before_ids=set(before_bodies),
                tracked_stems={Path(path).stem for path in _declaration_paths_at(base)}
                | ({_effective_floor(head)} if _effective_floor(head) else set()),
            )
        )
    if any(_is_module_manifest_path(path) or _is_declaration_path(path) for path in paths):
        violations.extend(
            _module_vintages_violations(
                parent_maps=[_tree_module_vintages_at(base)],
                current_map=_tree_module_vintages_at(head),
                changed_paths=paths,
                commit=head,
                subject=subject,
                historical_for=lambda module: _ever_module_map(base, start).get(
                    module, frozenset()
                ),
                foreign_for=lambda module: _foreign_declared_step_ids(
                    head, _source_reference_path(module), start
                ),
                current_manifest_modules=_tree_manifest_modules_at(head),
                parent_release_modules=_tree_release_modules_at(base),
            )
        )
    if any(_is_module_manifest_path(path) or _is_declaration_path(path) for path in paths):
        violations.extend(
            _published_module_violations(
                head,
                subject,
                _tree_module_vintages_at(head),
                _tree_manifest_modules_at(head),
                floor=_effective_floor(head),
                identity_since=_declaration_value_at(head, STEP_IDENTITY_FIELD),
                head_rev=head,
            )
        )
    if (
        _field_on(base, head, STEP_CLASSES_FIELD)
        and declaration_changed
        and _declaration_exists_at(head)
    ):
        violations.extend(
            _step_class_violations(
                commit=head,
                subject=subject,
                steps=_declared_step_bodies_at(head),
                new_ids=new_ids,
                template_paths=template_paths,
                runtime_paths=runtime_paths,
                mapping_changed=mapping_changed,
                revisions=(base, head),
                module_runtime_paths=module_runtime_paths,
                runtime_adoption_checked=runtime_adoption_checked,
                region_confined=region_changes_confined(
                    template_paths,
                    revisions=(base, head),
                    before_text=lambda path: (_file_at_commit(base, path),),
                    after_text=lambda path: _file_at_commit(head, path),
                ),
            )
        )
    return violations


def _enforce_floor(base: str, head: str) -> None:
    """
    Refuse a range whose base predates the direct-upgrade floor tag.

    The gate reads nothing before the floor release.  A head that predates
    the literal 0.90.0 tag is refused from ref ancestry alone, before any
    declaration content is read.  Otherwise the declared floor (or the
    literal boundary) governs: a base that is not its tag or a descendant
    fails closed with guidance, and a declared floor whose tag is
    unavailable refuses as well.  Without any resolvable floor (legacy
    fixtures) the comparison is unbounded by design.
    """
    literal_tag = _tag_commit("0.90.0")
    if literal_tag is not None and not _is_ancestor(literal_tag, head):
        raise VintageError(
            f"head {head[:12]} predates the direct-upgrade floor 0.90.0; "
            "check a head at or after the 0.90.0 tag"
        )
    declared = _declaration_value_at(head, DIRECT_UPGRADE_FLOOR_FIELD)
    floor = _effective_floor(head)
    if floor is None:
        return
    tag = _tag_commit(floor)
    if tag is None:
        if isinstance(declared, str) and declared:
            raise VintageError(
                f"direct-upgrade floor tag {floor} is unavailable; fetch release tags "
                f"(git fetch --tags) or pass --base-ref {floor} from a full checkout"
            )
        return
    if not _is_ancestor(tag, base):
        raise VintageError(
            f"base {base[:12]} predates the direct-upgrade floor {floor}; "
            f"use --base-ref {floor} or a descendant of it"
        )


def _contract_credit(
    base: str,
    head: str,
    subject: str,
    start: str | None,
    paths: tuple[str, ...],
    *,
    declaration_changed: bool,
    contract_paths: tuple[str, ...],
    mapping_changed: bool,
) -> tuple[Violation | None, set[str], set[str]]:
    """Return the missing-step violation (if any) and the new/eligible id sets."""
    new_ids: set[str] = set()
    raw_new_ids: set[str] = set()
    if contract_paths or mapping_changed or declaration_changed:
        if _declaration_exists_at(head) or _declaration_paths_at(head):
            head_bodies = _declared_step_bodies_at(head)
            raw_new_ids = set(head_bodies) - _ever_step_ids(base, start)
            version = _file_at_commit(head, "VERSION").strip() or None
            eligible = _eligible_step_ids(
                head_bodies,
                version=version,
                floor=_declaration_value_at(head, DIRECT_UPGRADE_FLOOR_FIELD),
                present_stems={Path(path).stem for path in _declaration_paths_at(head)},
                head_rev=head,
            )
            new_ids = raw_new_ids & eligible
    violation: Violation | None = None
    if contract_paths or mapping_changed:
        if not (_declaration_exists_at(head) and new_ids):
            if raw_new_ids and _declaration_exists_at(head):
                reason = "no eligible current-release adoption step id"
            elif declaration_changed and _declaration_exists_at(head):
                reason = "no new adoption step id"
            elif mapping_changed and not contract_paths:
                reason = "generator emission mapping changed without a new adoption step id"
            else:
                reason = ""
            violation = Violation(
                head, subject, contract_paths or _generator_paths(paths), reason=reason
            )
    return violation, new_ids, raw_new_ids


def _violations(base: str, head: str) -> tuple[Violation, ...]:
    """Violations for the endpoint diff ``base``..``head`` (one tree comparison)."""
    _enforce_floor(base, head)
    if not _declaration_exists_at(base):
        # The base tree predates the declaration: the range is the period the
        # rule was reviewed without, so it stays exempt.
        return ()
    paths = _diff_paths(base, head)
    subject = _git("show", "-s", "--format=%s", head).strip()
    start = _sweep_start(base, head)
    declaration_changed = _any_declaration_path(paths)
    template_paths, runtime_paths, module_runtime_paths, mapping_changed, adoption = (
        _diff_contract_paths(base, head, paths)
    )
    contract_paths = template_paths + runtime_paths + module_runtime_paths
    violations: list[Violation] = []

    credit_violation, new_ids, raw_new_ids = _contract_credit(
        base,
        head,
        subject,
        start,
        paths,
        declaration_changed=declaration_changed,
        contract_paths=contract_paths,
        mapping_changed=mapping_changed,
    )
    if credit_violation is not None:
        violations.append(credit_violation)

    if declaration_changed and _declaration_exists_at(head):
        if raw_new_ids & _foreign_declared_step_ids(head, DECLARATION_PATH, start):
            violations.append(
                Violation(
                    head,
                    subject,
                    (DECLARATION_PATH,),
                    reason="step id collides with another declaration",
                )
            )

    violations.extend(
        _declared_surface_violations(
            base,
            head,
            subject,
            start,
            paths,
            declaration_changed=declaration_changed,
            new_ids=new_ids,
            template_paths=template_paths,
            runtime_paths=runtime_paths,
            module_runtime_paths=module_runtime_paths,
            mapping_changed=mapping_changed,
            runtime_adoption_checked=adoption,
        )
    )
    return tuple(violations)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Fail when a generated-project contract template, a public "
            "runtime module (a comment/docstring-only edit is exempt), a "
            "shipped module runtime tree (a comment/docstring-only Python "
            "edit is exempt), or a module adoption step (a manifest block "
            "or a release-file module entry) changes without a new step id."
        )
    )
    parser.add_argument("--base-ref", help="Commit or ref to diff from")
    parser.add_argument("--head-ref", default="HEAD", help="Commit or ref to diff to")
    parser.add_argument(
        "--staged",
        action="store_true",
        help="Check the staged index instead of a commit range (pre-commit)",
    )
    args = parser.parse_args(argv)

    try:
        if args.staged:
            violations = _staged_violation()
        else:
            base = _resolve_commit(_select_base_ref(args.base_ref, head_ref=args.head_ref))
            head = _resolve_commit(args.head_ref)
            violations = _violations(_range_base(base, head), head)
    except VintageError as error:
        print(f"ERROR: [PROJECT_CONTRACT_VINTAGE] {error}", file=sys.stderr)
        return 2

    if not violations:
        return 0
    _report(violations)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
