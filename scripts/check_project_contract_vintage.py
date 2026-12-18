#!/usr/bin/env python3
"""
Require an adoption step for generated-project contract changes.

The watched template set is derived from the generator's authoritative emission
mapping (:func:`quickscale_core.generator.get_generator_emission_mapping`), not
from a hand-listed path set, so every template the generator emits into a
generated project — settings templates, ``pyproject.toml.j2``,
``OPERATIONS.md.j2``, ``start.sh.j2``, ``Dockerfile.j2``, theme files — joins
the rule without a second edit here.  A deleted emitted template stays watched
while it is gone, because removing a generated file is also a contract change.

The watched runtime set is the public module tree of
``quickscale_core.runtime``, read from each compared revision's own tree.  A
change to a public runtime module changes behavior that every generated project
imports through the versioned lockstep pin, so it joins the emitted-template
rule: a change shaped like the JSON-only DRF defaults in ``runtime/settings.py``
cannot ship without its adoption step.  A private (``_``-prefixed) runtime
module's refactor stays outside the contract boundary, because generated
projects do not import it.  The runtime watch is not retroactive: it applies
from the commit that introduces ``runtime_watch_since`` in the declaration
onward, so a release pull request carrying historical runtime changes still
passes under the rule those commits were reviewed against.

Every non-merge commit in the selected range that changes a watched template or
public runtime module must also change the project contract declaration — the
``quickscale_core/src/quickscale_core/data/project_contract.yml`` index or one
of its append-only ``data/contract_steps/<release>.yml`` files — and declare a
step id the parent did not declare, so a contract change can never ship without
a fresh adoption step (editing existing prose, or the declaration alone, would
leave already-adopted projects passing enforcement).  A commit that changes the
generator package is evaluated with that revision's own generator code, so a
code change that starts, stops, or reroutes an emitted file is a watched
contract change even when no template path changed.

A commit that changes a module vintage — a manifest's ``contract_vintage``
block (``quickscale_modules/<name>/module.yml`` and its bundled snapshot under
``quickscale_core/src/.../data/manifests/``) or the module's ``module_steps``
entry in a release file — must give the changed step a new id: the same id
with changed text (or a removed id) is a violation, while a fresh id is a new
identity, and a byte-equivalent move between the two declarations is neither.
A
new legacy id must also be unused by every other declaration while legacy ids
stay readable aliases in applied state, so a colliding legacy id would let a
project that adopted the other step pass the new text.  Merge resolutions are
compared against every parent.

The step-class rule also classifies each new step.  A changed emitted template is mapped to
the generated destination it produces, and the destination decides the
acceptable class (managed, region, manual, informational, or package); a
change that maps to a user-owned destination requires ``manual``, and a new
manual step must declare its content/hash check.  Test, docs, CI-pin, and
lockfile-only changes are ``informational``.  The step-class rule admits ``package`` only
for a runtime-only change and requires its ``package_minimum``, because the
installed lockstep pin proves that release and nothing about a project file.
The rule applies from ``step_classes_since`` onward, so historical commits
reviewed under the id-only rule stay exempt.

The step-identity rule binds each existing step id to the evidence it certifies.  A commit that
changes an adopted step's semantic body — class, content/hash check and its
targets, optionality, a package step's minimum pin, or a lockstep witness's
minimum release threshold — must give the changed step a new id; the same id
under changed evidence would let a project that already recorded it pass work
it never did.  A prose-only edit (title, adoption steps, or any other
minimum) stays on the same id only when the step carries the explicit
``prose_only: true`` reviewed marker.  The rule applies from
``step_identity_since`` onward, so history reviewed under the earlier rules
stays exempt, and it is checked on ordinary commits, merge resolutions, and
the staged index.

The rule applies from the commit that introduces the declaration onward: the
introduction is a monotonic baseline, so a commit that predates it is exempt
(historical template changes do not block a release pull request) and deleting
the declaration later cannot switch enforcement back off.  Merge commits are
checked where the resolution changed a template against every parent, so a
change inherited from one side is not blamed on the merge author; a
reintroduced id never counts as new.  Every merge is also checked for ids the
merged tree declares in two sources, because a clean merge can combine a
collision that neither branch introduced on its own.

The range base is selected, in order, from ``--base-ref``,
``PROJECT_VINTAGE_BASE_REF``, the GitHub event payload, ``GITHUB_BASE_REF``,
the last release tag (the highest-version release tag strictly ancestral
to the requested head), or that head's root commit when no release tag is
eligible.  ``--head-ref`` defaults to ``HEAD``.
``--staged`` checks the index instead of a commit range, for pre-commit; it
covers the same template, runtime, and manifest rules but does not compare the
emission mapping (a staged tree has no revision to execute), so the range check
is the binding one for generator-code changes.

A documented exception may name one exact commit in the checked repository's
``scripts/project_contract_vintage_exceptions.json``; that commit is left out of
the reviewed range.  The ledger exists for a superseded WIP checkpoint whose
later reviewed closure cannot rewrite history: it names the commit, a reason and
a decision reference, never a rule or path, and a malformed entry fails the gate
closed.

Exit codes:
    0 - every relevant commit declares a fresh adoption step id where required
    1 - a generated-project contract change lacks a fresh step id (the project
        declaration for emitted templates, public runtime modules, and
        emission-mapping changes, or the changed module manifest for a module
        step)
    2 - Git or input failure; the gate fails closed
"""

# The implementation lives in private ``_vintage_*`` siblings:
# ``_vintage_declaration`` (declaration paths, split-layout sources, and the failure report),
# ``_vintage_git`` (git plumbing, ref selection, and ancestry),
# ``_vintage_emission`` (the emission mapping, watched-template, and runtime
# derivations), ``_vintage_identity`` (the per-step identity digests, boundary,
# and violations), ``_vintage_manifest`` (manifest vintages, declaration ids,
# the manifest identity rules), ``_vintage_module_vintages`` (module vintages
# aggregated across manifests and release-file entries), ``_vintage_merge``
# (the merge-resolution walkers), and ``_vintage_staged`` (the staged-index
# walkers).  This module owns the CLI and the ordinary-commit walker, and
# re-exports the pre-split surface for unchanged import paths, so a test's
# seam is the sibling that defines the name (decisions.md, Split-Facade Seams).

# ruff: noqa: E402 — the sys.path bootstrap must precede the sibling imports.

from __future__ import annotations

import argparse as argparse
import io as io
import json as json
import os as os
import re as re
import subprocess as subprocess
import sys
import tarfile as tarfile
import tempfile as tempfile
from collections.abc import Callable as Callable
from dataclasses import dataclass as dataclass
from pathlib import Path

import yaml as yaml

# Ensure the private siblings are importable whether this file is executed
# directly (``sys.path[0]`` is ``scripts/``) or imported with only the
# repository root on ``sys.path`` (``scripts.check_project_contract_vintage``).
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from _vintage_adoption import (
    _runtime_adoption_applies as _runtime_adoption_applies,
)
from _vintage_adoption import (
    _runtime_adoption_introduction as _runtime_adoption_introduction,
)
from _vintage_classes import (
    _step_class_violations as _step_class_violations,
)
from _vintage_classes import (
    region_changes_confined as region_changes_confined,
)
from _vintage_declaration import (
    DECLARATION_PATH as DECLARATION_PATH,
)
from _vintage_declaration import (
    DECLARATION_RELEASES_PATH as DECLARATION_RELEASES_PATH,
)
from _vintage_declaration import (
    _any_declaration_path as _any_declaration_path,
)
from _vintage_declaration import (
    _declaration_exists_in_index as _declaration_exists_in_index,
)
from _vintage_declaration import (
    _is_declaration_path as _is_declaration_path,
)
from _vintage_declaration import (
    _report as _report,
)
from _vintage_emission import (
    _EMIT_SOURCES_SNIPPET as _EMIT_SOURCES_SNIPPET,
)
from _vintage_emission import (
    _EMITTED_TEMPLATE_SOURCES_AT as _EMITTED_TEMPLATE_SOURCES_AT,
)
from _vintage_emission import (
    _REVISION_EMISSION_MAPPINGS as _REVISION_EMISSION_MAPPINGS,
)
from _vintage_emission import (
    _WATCHED_TEMPLATE_PATHS as _WATCHED_TEMPLATE_PATHS,
)
from _vintage_emission import (
    GENERATOR_PACKAGE_ROOT as GENERATOR_PACKAGE_ROOT,
)
from _vintage_emission import (
    PACKAGE_ROOT as PACKAGE_ROOT,
)
from _vintage_emission import (
    RUNTIME_PACKAGE_ROOT as RUNTIME_PACKAGE_ROOT,
)
from _vintage_emission import (
    TEMPLATE_ROOT as TEMPLATE_ROOT,
)
from _vintage_emission import (
    _emitted_in_revisions as _emitted_in_revisions,
)
from _vintage_emission import (
    _emitted_sources_from_mapping as _emitted_sources_from_mapping,
)
from _vintage_emission import (
    _emitted_template_sources_at as _emitted_template_sources_at,
)
from _vintage_emission import (
    _generator_emission_mapping as _generator_emission_mapping,
)
from _vintage_emission import (
    _generator_paths as _generator_paths,
)
from _vintage_emission import (
    _revision_emission_mapping as _revision_emission_mapping,
)
from _vintage_emission import (
    _revision_emission_mapping_changed as _revision_emission_mapping_changed,
)
from _vintage_emission import (
    _revision_emitted_sources as _revision_emitted_sources,
)
from _vintage_emission import (
    _revision_mappings_available as _revision_mappings_available,
)
from _vintage_emission import (
    _runtime_contract_paths as _runtime_contract_paths,
)
from _vintage_emission import (
    _runtime_contract_paths_between as _runtime_contract_paths_between,
)
from _vintage_emission import (
    _runtime_contract_paths_staged as _runtime_contract_paths_staged,
)
from _vintage_emission import (
    _runtime_public_paths_at as _runtime_public_paths_at,
)
from _vintage_emission import (
    _template_contract_paths as _template_contract_paths,
)
from _vintage_emission import (
    _watched_template_paths as _watched_template_paths,
)
from _vintage_exceptions import (
    _load_commit_exceptions as _load_commit_exceptions,
)
from _vintage_git import (
    _FILES_AT_COMMIT as _FILES_AT_COMMIT,
)
from _vintage_git import (
    REPO_ROOT as REPO_ROOT,
)
from _vintage_git import (
    ZERO_SHA_RE as ZERO_SHA_RE,
)
from _vintage_git import (
    VintageError as VintageError,
)
from _vintage_git import (
    _commit_paths as _commit_paths,
)
from _vintage_git import (
    _event_base_ref as _event_base_ref,
)
from _vintage_git import (
    _file_at_commit as _file_at_commit,
)
from _vintage_git import (
    _file_in_index as _file_in_index,
)
from _vintage_git import (
    _first_parent as _first_parent,
)
from _vintage_git import (
    _git as _git,
)
from _vintage_git import (
    _git_bytes as _git_bytes,
)
from _vintage_git import (
    _is_ancestor as _is_ancestor,
)
from _vintage_git import (
    _parents as _parents,
)
from _vintage_git import (
    _path_exists_at as _path_exists_at,
)
from _vintage_git import (
    _path_exists_in_index as _path_exists_in_index,
)
from _vintage_git import (
    _range_base as _range_base,
)
from _vintage_git import (
    _resolve_commit as _resolve_commit,
)
from _vintage_git import (
    _select_base_ref as _select_base_ref,
)
from _vintage_git import (
    _staged_paths as _staged_paths,
)
from _vintage_git import (
    _tree_entry_exists as _tree_entry_exists,
)
from _vintage_identity import (
    _ordinary_commit_identity_violations as _ordinary_commit_identity_violations,
)
from _vintage_identity import (
    _step_identity_introduction as _step_identity_introduction,
)
from _vintage_manifest import (
    _DECLARATION_IDS_AT as _DECLARATION_IDS_AT,
)
from _vintage_manifest import (
    _EVER_PRESENT_MANIFEST_PATHS as _EVER_PRESENT_MANIFEST_PATHS,
)
from _vintage_manifest import (
    _MANIFEST_DECLARED_IDS_AT as _MANIFEST_DECLARED_IDS_AT,
)
from _vintage_manifest import (
    _MANIFEST_PATHS_AT as _MANIFEST_PATHS_AT,
)
from _vintage_manifest import (
    _MANIFEST_VINTAGES_AT as _MANIFEST_VINTAGES_AT,
)
from _vintage_manifest import (
    MODULE_MANIFEST_FILENAME as MODULE_MANIFEST_FILENAME,
)
from _vintage_manifest import (
    MODULE_MANIFEST_ROOTS as MODULE_MANIFEST_ROOTS,
)
from _vintage_manifest import (
    ModuleVintage as ModuleVintage,
)
from _vintage_manifest import (
    Violation as Violation,
)
from _vintage_manifest import (
    _declaration_id_collision as _declaration_id_collision,
)
from _vintage_manifest import (
    _declaration_ids_at as _declaration_ids_at,
)
from _vintage_manifest import (
    _declared_step_bodies_at as _declared_step_bodies_at,
)
from _vintage_manifest import (
    _declared_step_ids as _declared_step_ids,
)
from _vintage_manifest import (
    _declared_step_ids_at as _declared_step_ids_at,
)
from _vintage_manifest import (
    _declares_new_step as _declares_new_step,
)
from _vintage_manifest import (
    _declares_vintage as _declares_vintage,
)
from _vintage_manifest import (
    _foreign_declared_step_ids as _foreign_declared_step_ids,
)
from _vintage_manifest import (
    _historical_manifest_ids as _historical_manifest_ids,
)
from _vintage_manifest import (
    _historical_step_ids as _historical_step_ids,
)
from _vintage_manifest import (
    _index_declared_module_ids as _index_declared_module_ids,
)
from _vintage_manifest import (
    _index_declared_step_ids as _index_declared_step_ids,
)
from _vintage_manifest import (
    _introduction_commit as _introduction_commit,
)
from _vintage_manifest import (
    _is_module_manifest_path as _is_module_manifest_path,
)
from _vintage_manifest import (
    _manifest_ids_at as _manifest_ids_at,
)
from _vintage_manifest import (
    _manifest_module_name as _manifest_module_name,
)
from _vintage_manifest import (
    _manifest_paths_at as _manifest_paths_at,
)
from _vintage_manifest import (
    _manifest_paths_present_at as _manifest_paths_present_at,
)
from _vintage_manifest import (
    _manifest_vintage_at as _manifest_vintage_at,
)
from _vintage_manifest import (
    _merged_tree_declared_ids as _merged_tree_declared_ids,
)
from _vintage_manifest import (
    _module_declared_ids_at as _module_declared_ids_at,
)
from _vintage_manifest import (
    _module_vintage as _module_vintage,
)
from _vintage_manifest import (
    _new_declaration_step_ids as _new_declaration_step_ids,
)
from _vintage_manifest import (
    _runtime_watch_introduction as _runtime_watch_introduction,
)
from _vintage_manifest import (
    _source_reference_path as _source_reference_path,
)
from _vintage_manifest import (
    _step_class_introduction as _step_class_introduction,
)
from _vintage_manifest import (
    _tree_declared_module_ids_at as _tree_declared_module_ids_at,
)
from _vintage_merge import (
    _merge_commit_violations as _merge_commit_violations,
)
from _vintage_module_runtime import (
    _module_runtime_contract_paths as _module_runtime_contract_paths,
)
from _vintage_module_runtime import (
    _runtime_beyond_prose as _runtime_beyond_prose,
)
from _vintage_module_vintages import (
    _historical_module_ids as _historical_module_ids,
)
from _vintage_module_vintages import (
    _module_vintages_violations as _module_vintages_violations,
)
from _vintage_module_vintages import (
    _tree_manifest_modules_at as _tree_manifest_modules_at,
)
from _vintage_module_vintages import (
    _tree_module_vintages_at as _tree_module_vintages_at,
)
from _vintage_module_vintages import (
    _tree_release_modules_at as _tree_release_modules_at,
)
from _vintage_staged import (
    _staged_merge_violations as _staged_merge_violations,
)
from _vintage_staged import (
    _staged_ordinary_violations as _staged_ordinary_violations,
)
from _vintage_staged import (
    _staged_violation as _staged_violation,
)

#: Every name the facade re-exports.  Per decisions.md § Split-Facade Seams a
#: facade re-exports public names only: incidental imported bindings
#: (``argparse``, ``io``, ``Path``, ...) stay module attributes but are
#: deliberately not part of the wildcard surface.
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


def _contract_change_violation(
    commit: str,
    paths: tuple[str, ...],
    contract_paths: tuple[str, ...],
    mapping_changed: bool,
    pre_baseline: bool,
) -> Violation | None:
    """Return the missing-adoption-step violation for one changed contract commit."""
    if not (contract_paths or mapping_changed):
        return None
    declared = _declares_vintage(commit, paths)
    if declared and _declares_new_step(commit):
        return None
    if pre_baseline:
        return None
    # Editing the declaration is not enough: a changed contract must declare a
    # new step id, or projects that already recorded the old ids would keep
    # passing enforcement.
    reported = contract_paths or _generator_paths(paths)
    if declared:
        reason = "no new adoption step id"
    elif mapping_changed and not contract_paths:
        reason = "generator emission mapping changed without a new adoption step id"
    else:
        reason = ""
    subject = _git("show", "-s", "--format=%s", commit).strip()
    return Violation(commit, subject, reported, reason=reason)


def _declaration_collision_violation(
    commit: str, paths: tuple[str, ...], pre_baseline: bool
) -> Violation | None:
    """Return the id-collision violation for a commit that edits the declaration."""
    if pre_baseline or not _any_declaration_path(paths):
        return None
    if not _declaration_id_collision(commit):
        return None
    subject = _git("show", "-s", "--format=%s", commit).strip()
    return Violation(
        commit,
        subject,
        (DECLARATION_PATH,),
        reason="step id collides with another declaration",
    )


def _manifest_path_violations(
    commit: str, paths: tuple[str, ...], pre_baseline: bool
) -> list[Violation]:
    """Return the module-vintage identity violations among a commit's paths."""
    if pre_baseline:
        return []
    if not any(_is_module_manifest_path(path) or _is_declaration_path(path) for path in paths):
        return []
    parent = _first_parent(commit)
    if parent is None:
        return []
    return _module_vintages_violations(
        parent_maps=[_tree_module_vintages_at(parent)],
        current_map=_tree_module_vintages_at(commit),
        changed_paths=paths,
        commit=commit,
        subject=_git("show", "-s", "--format=%s", commit).strip(),
        historical_for=lambda module: _historical_module_ids(parent, module),
        foreign_for=lambda module: _foreign_declared_step_ids(
            commit, _source_reference_path(module)
        ),
        current_manifest_modules=_tree_manifest_modules_at(commit),
        parent_release_modules=_tree_release_modules_at(parent),
    )


def _ordinary_commit_violations(
    commit: str,
    parent: str | None,
    pre_baseline: bool,
    runtime_watched: bool,
    step_classes_checked: bool,
    step_identity_checked: bool,
    runtime_adoption_checked: bool,
) -> list[Violation]:
    """Violations for one non-merge commit, against its first parent."""
    violations: list[Violation] = []
    paths = _commit_paths(commit)
    violations.extend(
        _ordinary_commit_identity_violations(commit, parent, paths, step_identity_checked)
    )
    template_candidates = any(path.startswith(TEMPLATE_ROOT) for path in paths)
    template_paths = _template_contract_paths(
        paths,
        emitted_before=lambda path: (
            parent is not None and path in _revision_emitted_sources(parent)
        ),
        emitted_after=lambda path: path in _revision_emitted_sources(commit),
        checked_out_fallback=template_candidates
        and not _revision_mappings_available((parent, commit)),
    )
    runtime_paths = (
        _runtime_contract_paths_between(
            paths,
            before=() if parent is None else (parent,),
            after=commit,
        )
        if runtime_watched
        else ()
    )
    runtime_paths = _runtime_beyond_prose(
        runtime_paths,
        before_text=lambda path: (
            (_file_at_commit(parent, path),)
            if parent is not None and _path_exists_at(parent, path)
            else ()
        ),
        after_text=lambda path: (
            _file_at_commit(commit, path) if _path_exists_at(commit, path) else None
        ),
    )
    module_runtime_paths = (
        _module_runtime_contract_paths(
            paths,
            before_text=lambda path: (
                (_file_at_commit(parent, path),)
                if parent is not None and _path_exists_at(parent, path)
                else ()
            ),
            after_text=lambda path: (
                _file_at_commit(commit, path) if _path_exists_at(commit, path) else None
            ),
        )
        if runtime_adoption_checked
        else ()
    )
    mapping_changed = bool(_generator_paths(paths)) and _revision_emission_mapping_changed(commit)
    contract_violation = _contract_change_violation(
        commit,
        paths,
        template_paths + runtime_paths + module_runtime_paths,
        mapping_changed,
        pre_baseline,
    )
    if contract_violation is not None:
        violations.append(contract_violation)
    collision_violation = _declaration_collision_violation(commit, paths, pre_baseline)
    if collision_violation is not None:
        violations.append(collision_violation)
    violations.extend(_manifest_path_violations(commit, paths, pre_baseline))
    if step_classes_checked and _any_declaration_path(paths):
        violations.extend(
            _step_class_violations(
                commit=commit,
                subject=_git("show", "-s", "--format=%s", commit).strip(),
                steps=_declared_step_bodies_at(commit),
                new_ids=_new_declaration_step_ids(commit),
                template_paths=template_paths,
                runtime_paths=runtime_paths,
                mapping_changed=mapping_changed,
                revisions=(parent, commit),
                module_runtime_paths=module_runtime_paths,
                runtime_adoption_checked=runtime_adoption_checked,
                region_confined=region_changes_confined(
                    template_paths,
                    revisions=(parent, commit),
                    before_text=(
                        lambda path: (_file_at_commit(parent, path),) if parent is not None else ()
                    ),
                    after_text=lambda path: _file_at_commit(commit, path),
                ),
            )
        )
    return violations


def _violations(base: str, head: str) -> tuple[Violation, ...]:
    commits = tuple(
        line for line in _git("rev-list", "--reverse", f"{base}..{head}").splitlines() if line
    )
    exceptions = _load_commit_exceptions()
    baseline = _introduction_commit(head)
    runtime_baseline = _runtime_watch_introduction(head)
    runtime_adoption_baseline = _runtime_adoption_introduction(head)
    class_baseline = _step_class_introduction(head)
    identity_baseline = _step_identity_introduction(head)
    violations: list[Violation] = []
    for commit in commits:
        exception = exceptions.get(commit)
        if exception is not None:
            print(
                f"range exception: {commit[:12]} {exception['reason']}",
                file=sys.stdout,
            )
            continue
        pre_baseline = baseline is None or _is_ancestor(commit, baseline)
        runtime_watched = runtime_baseline is not None and not _is_ancestor(
            commit, runtime_baseline
        )
        runtime_adoption_checked = _runtime_adoption_applies(commit, runtime_adoption_baseline)
        step_classes_checked = class_baseline is not None and not _is_ancestor(
            commit, class_baseline
        )
        step_identity_checked = identity_baseline is not None and not _is_ancestor(
            commit, identity_baseline
        )
        parents = _parents(commit)
        if len(parents) > 1:
            violations.extend(
                _merge_commit_violations(
                    commit,
                    parents,
                    pre_baseline,
                    runtime_watched,
                    step_classes_checked,
                    step_identity_checked,
                    runtime_adoption_checked,
                )
            )
        else:
            parent = _first_parent(commit)
            violations.extend(
                _ordinary_commit_violations(
                    commit,
                    parent,
                    pre_baseline,
                    runtime_watched,
                    step_classes_checked,
                    step_identity_checked,
                    runtime_adoption_checked,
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
