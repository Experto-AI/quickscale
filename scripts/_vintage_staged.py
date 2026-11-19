"""
Staged-index contract vintage checks for the SA267(d) split.

``--staged`` is the pre-commit path: there is no revision to execute, so the
emission-mapping comparison is unavailable and the index is the after side of
every check.  The facade imports these names from this defining sibling, never
through the facade (decisions.md, Split-Facade Seams).  Behavior is unchanged
from the pre-split module; SA316 added the staged runtime-watch controls and
SA412 added the staged per-step identity check.
"""

from __future__ import annotations

import subprocess

from _vintage_adoption import (
    _index_declares_runtime_adoption,
    _runtime_adoption_introduction,
)
from _vintage_classes import (
    _step_class_violations,
    region_changes_confined,
)
from _vintage_emission import (
    TEMPLATE_ROOT,
    _emitted_in_revisions,
    _revision_mappings_available,
    _runtime_contract_paths_staged,
    _template_contract_paths,
    _watched_template_paths,
)
from _vintage_git import (
    _file_at_commit,
    _file_in_index,
    _git,
    _path_exists_at,
    _path_exists_in_index,
    _staged_paths,
)
from _vintage_identity import (
    _staged_identity_checked,
    _staged_identity_violations,
)
from _vintage_manifest import (
    DECLARATION_PATH,
    Violation,
    _foreign_declared_step_ids,
    _historical_manifest_ids,
    _historical_step_ids,
    _index_declared_module_ids,
    _index_declared_step_bodies,
    _index_declared_step_ids,
    _index_new_declaration_step_ids,
    _introduction_commit,
    _is_module_manifest_path,
    _manifest_identity_violation,
    _manifest_module_name,
    _manifest_vintage_at,
    _module_vintage,
    _runtime_watch_introduction,
    _step_class_introduction,
)
from _vintage_module_runtime import (
    _module_runtime_contract_paths,
    _runtime_beyond_prose,
)


def _staged_manifest_violation(
    path: str,
    *,
    revisions: tuple[str, ...],
    foreign_extra: frozenset[str] = frozenset(),
) -> Violation | None:
    """Fail a staged manifest edit that does not give a changed step a new identity."""
    if not _path_exists_in_index(path):
        return None
    parents = [_manifest_vintage_at(revision, path) for revision in revisions]
    current = _module_vintage(_file_in_index(path), f"{path} in the index")
    if all(parent == current for parent in parents):
        return None
    historical: set[str] = set()
    foreign: frozenset[str] = frozenset()
    foreign |= foreign_extra
    for revision in revisions:
        historical |= _historical_manifest_ids(revision, path)
        foreign |= _foreign_declared_step_ids(revision, path)
    return _manifest_identity_violation(
        parents=parents,
        current=current,
        historical=historical,
        foreign=foreign,
        commit="index",
        subject="staged changes",
        paths=(path,),
    )


def _staged_merge_contract_violations(
    contract_paths: tuple[str, ...], merge_head_sha: str
) -> list[Violation]:
    """Return the missing-step violations for a staged merge's contract paths."""
    if not contract_paths:
        return []
    if not _path_exists_in_index(DECLARATION_PATH):
        return [
            Violation(
                "index",
                "staged changes",
                contract_paths,
                reason="the declaration is absent from the merge resolution",
            )
        ]
    historical = _historical_step_ids("HEAD") | _historical_step_ids(merge_head_sha)
    if not _index_declared_step_ids() - historical:
        return [
            Violation(
                "index",
                "staged changes",
                contract_paths,
                reason="no new adoption step id",
            )
        ]
    return []


def _staged_collision_violation(
    resolution_paths: tuple[str, ...], revisions: tuple[str, ...]
) -> Violation | None:
    """Return a staged declaration id collision, or ``None``."""
    if DECLARATION_PATH not in resolution_paths or not _path_exists_in_index(DECLARATION_PATH):
        return None
    historical = set()
    foreign = set(_index_declared_module_ids())
    for revision in revisions:
        historical |= _historical_step_ids(revision)
        foreign |= set(_foreign_declared_step_ids(revision, DECLARATION_PATH))
    if (_index_declared_step_ids() - historical) & foreign:
        return Violation(
            "index",
            "staged changes",
            (DECLARATION_PATH,),
            reason="step id collides with another declaration",
        )
    return None


def _staged_manifest_resolution_violations(
    resolution_paths: tuple[str, ...], revisions: tuple[str, ...]
) -> list[Violation]:
    """Return staged module-manifest identity violations."""
    violations: list[Violation] = []
    for path in resolution_paths:
        if not _is_module_manifest_path(path):
            continue
        violation = _staged_manifest_violation(
            path,
            revisions=revisions,
            foreign_extra=frozenset(_index_declared_step_ids())
            | _index_declared_module_ids(exclude_module=_manifest_module_name(path)),
        )
        if violation is not None:
            violations.append(violation)
    return violations


def _staged_class_violations(
    *,
    declaration_changed: bool,
    step_classes_checked: bool,
    template_paths: tuple[str, ...],
    runtime_paths: tuple[str, ...],
    module_runtime_paths: tuple[str, ...],
    runtime_adoption_checked: bool,
    revisions: tuple[str, ...],
) -> list[Violation]:
    """Return the staged class violations for a changed declaration."""
    if not step_classes_checked or not declaration_changed:
        return []
    return _step_class_violations(
        commit="index",
        subject="staged changes",
        steps=_index_declared_step_bodies(),
        new_ids=_index_new_declaration_step_ids(revisions),
        template_paths=template_paths,
        runtime_paths=runtime_paths,
        mapping_changed=False,
        revisions=revisions,
        module_runtime_paths=module_runtime_paths,
        runtime_adoption_checked=runtime_adoption_checked,
        region_confined=region_changes_confined(
            template_paths,
            revisions=revisions,
            before_text=lambda path: tuple(
                _file_at_commit(revision, path) for revision in revisions
            ),
            after_text=_file_in_index,
        ),
    )


def _staged_merge_violations(
    paths: tuple[str, ...],
    merge_head_sha: str,
    revisions: tuple[str, ...],
    runtime_watched: bool,
    step_classes_checked: bool,
    step_identity_checked: bool,
    runtime_adoption_checked: bool,
) -> list[Violation]:
    """Violations for a staged merge resolution, against both parents."""
    violations: list[Violation] = []

    # Only resolution edits matter: a path that differs from both parents.
    # A change inherited from one side is not this author's edit to declare.
    changed_vs_merge = set(
        _git("diff", "--cached", "--name-only", "--no-renames", merge_head_sha).splitlines()
    )
    resolution_paths = tuple(path for path in paths if path in changed_vs_merge)
    violations.extend(
        _staged_identity_violations(revisions, resolution_paths, step_identity_checked)
    )
    template_paths = _template_contract_paths(
        resolution_paths,
        emitted_before=lambda path: _emitted_in_revisions(path, revisions),
        emitted_after=lambda path: path in _watched_template_paths(),
        checked_out_fallback=any(path.startswith(TEMPLATE_ROOT) for path in resolution_paths)
        and not _revision_mappings_available(revisions),
    )
    runtime_paths = (
        _runtime_contract_paths_staged(resolution_paths, revisions) if runtime_watched else ()
    )
    runtime_paths = _runtime_beyond_prose(
        runtime_paths,
        before_text=lambda path: tuple(
            _file_at_commit(revision, path) if _path_exists_at(revision, path) else None
            for revision in revisions
        ),
        after_text=lambda path: _file_in_index(path) if _path_exists_in_index(path) else None,
    )
    module_runtime_paths = (
        _module_runtime_contract_paths(
            resolution_paths,
            before_text=lambda path: tuple(
                _file_at_commit(revision, path) if _path_exists_at(revision, path) else None
                for revision in revisions
            ),
            after_text=lambda path: _file_in_index(path) if _path_exists_in_index(path) else None,
        )
        if runtime_adoption_checked
        else ()
    )
    contract_paths = template_paths + runtime_paths + module_runtime_paths
    violations.extend(_staged_merge_contract_violations(contract_paths, merge_head_sha))
    collision = _staged_collision_violation(resolution_paths, revisions)
    if collision is not None:
        violations.append(collision)
    violations.extend(_staged_manifest_resolution_violations(resolution_paths, revisions))
    violations.extend(
        _staged_class_violations(
            declaration_changed=DECLARATION_PATH in resolution_paths,
            step_classes_checked=step_classes_checked,
            template_paths=template_paths,
            runtime_paths=runtime_paths,
            module_runtime_paths=module_runtime_paths,
            runtime_adoption_checked=runtime_adoption_checked,
            revisions=revisions,
        )
    )
    return violations


def _staged_ordinary_violations(
    paths: tuple[str, ...],
    revisions: tuple[str, ...],
    runtime_watched: bool,
    step_classes_checked: bool,
    step_identity_checked: bool,
    runtime_adoption_checked: bool,
) -> list[Violation]:
    """Violations for a staged index change against the working parents."""
    violations: list[Violation] = []
    violations.extend(_staged_identity_violations(revisions, paths, step_identity_checked))
    template_paths = _template_contract_paths(
        paths,
        emitted_before=lambda path: _emitted_in_revisions(path, revisions),
        emitted_after=lambda path: path in _watched_template_paths(),
        checked_out_fallback=any(path.startswith(TEMPLATE_ROOT) for path in paths)
        and not _revision_mappings_available(revisions),
    )
    runtime_paths = _runtime_contract_paths_staged(paths, revisions) if runtime_watched else ()
    runtime_paths = _runtime_beyond_prose(
        runtime_paths,
        before_text=lambda path: tuple(
            _file_at_commit(revision, path) if _path_exists_at(revision, path) else None
            for revision in revisions
        ),
        after_text=lambda path: _file_in_index(path) if _path_exists_in_index(path) else None,
    )
    module_runtime_paths = (
        _module_runtime_contract_paths(
            paths,
            before_text=lambda path: tuple(
                _file_at_commit(revision, path) if _path_exists_at(revision, path) else None
                for revision in revisions
            ),
            after_text=lambda path: _file_in_index(path) if _path_exists_in_index(path) else None,
        )
        if runtime_adoption_checked
        else ()
    )
    contract_paths = template_paths + runtime_paths + module_runtime_paths
    if contract_paths:
        if DECLARATION_PATH in paths:
            if not _path_exists_in_index(DECLARATION_PATH):
                violations.append(
                    Violation(
                        "index",
                        "staged changes",
                        contract_paths,
                        reason="the declaration is staged for deletion",
                    )
                )
            elif not _index_declared_step_ids() - _historical_step_ids("HEAD"):
                violations.append(
                    Violation(
                        "index",
                        "staged changes",
                        contract_paths,
                        reason="no new adoption step id",
                    )
                )
        else:
            violations.append(Violation("index", "staged changes", contract_paths))

    if DECLARATION_PATH in paths and _path_exists_in_index(DECLARATION_PATH):
        collision = (_index_declared_step_ids() - _historical_step_ids("HEAD")) & (
            set(_foreign_declared_step_ids("HEAD", DECLARATION_PATH))
            | set(_index_declared_module_ids())
        )
        if collision:
            violations.append(
                Violation(
                    "index",
                    "staged changes",
                    (DECLARATION_PATH,),
                    reason="step id collides with another declaration",
                )
            )

    for path in paths:
        if _is_module_manifest_path(path):
            violation = _staged_manifest_violation(
                path,
                revisions=revisions,
                foreign_extra=frozenset(_index_declared_step_ids())
                | _index_declared_module_ids(exclude_module=_manifest_module_name(path)),
            )
            if violation is not None:
                violations.append(violation)
    violations.extend(
        _staged_class_violations(
            declaration_changed=DECLARATION_PATH in paths,
            step_classes_checked=step_classes_checked,
            template_paths=template_paths,
            runtime_paths=runtime_paths,
            module_runtime_paths=module_runtime_paths,
            runtime_adoption_checked=runtime_adoption_checked,
            revisions=revisions,
        )
    )
    return violations


def _staged_violation() -> tuple[Violation, ...]:
    merge_head = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    merge_head_sha = merge_head.stdout.strip() if merge_head.returncode == 0 else None

    if _introduction_commit("HEAD") is None:
        # The history predates the declaration; the rule does not apply yet.
        return ()

    paths = _staged_paths()
    revisions = ("HEAD", merge_head_sha) if merge_head_sha is not None else ("HEAD",)
    runtime_watched = _runtime_watch_introduction("HEAD") is not None
    runtime_adoption_checked = _index_declares_runtime_adoption() or any(
        _runtime_adoption_introduction(revision) is not None for revision in revisions
    )
    step_classes_checked = _step_class_introduction("HEAD") is not None
    step_identity_checked = _staged_identity_checked(revisions)

    if merge_head_sha is not None:
        return tuple(
            _staged_merge_violations(
                paths,
                merge_head_sha,
                revisions,
                runtime_watched,
                step_classes_checked,
                step_identity_checked,
                runtime_adoption_checked,
            )
        )
    return tuple(
        _staged_ordinary_violations(
            paths,
            revisions,
            runtime_watched,
            step_classes_checked,
            step_identity_checked,
            runtime_adoption_checked,
        )
    )
