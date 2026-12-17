"""
Per-step project-contract identity for the step-identity rule.

An adopted project step's id certifies the evidence it declared: its class, its
content/hash check (every target and its optionality), a package step's
minimum pin, and a lockstep dependency witness's minimum release threshold.
This sibling owns the digests and the identity violations.  The facade and the
staged walkers hand it the compared declaration bodies, so a changed evidence
body cannot keep its id and a project that already recorded the old id is
asked to adopt the new evidence.

A prose-only edit (title, adoption steps, or any other minimum) keeps its id
only with the step's explicit ``prose_only: true`` marker, the reviewed claim
that the edit changes no evidence.  The marker never excuses a change to the
semantic projection.  The rule is bounded by the declaration's
``step_identity_since`` field, mirroring the runtime-watch and step-class
boundaries: history reviewed under the earlier id-only and class rules stays
exempt.

The facade imports these names from this defining sibling, never through the
facade (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping

import yaml
from _vintage_declaration import (
    DECLARATION_PATH,
    _any_declaration_path,
    _declaration_exists_in_index,
)
from _vintage_git import (
    VintageError,
    _file_at_commit,
    _git,
)
from _vintage_manifest import (
    DeclaredStep,
    Violation,
    _declared_step_bodies_at,
    _index_declared_step_bodies,
)
from _vintage_module_runtime import _content_check_target_entries

#: Declaration key that activates the per-step identity rule.
STEP_IDENTITY_FIELD = "step_identity_since"
_STEP_IDENTITY_BASELINES: dict[str, str | None] = {}


def _canonical_digest(value: object) -> str:
    """Return a stable digest of one parsed declaration value."""
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _lockstep_release_threshold(step: DeclaredStep) -> object:
    """Return the release threshold a lockstep witness reads from ``minimum``."""
    check = step.content_check
    if not isinstance(check, dict):
        return None
    if not any(
        isinstance(target, dict) and target.get("toml_lockstep_dependency") is not None
        for target in _content_check_target_entries(check)
    ):
        return None
    if not isinstance(step.body, dict):
        return None
    return step.body.get("minimum")


def _semantic_step_digest(step: DeclaredStep) -> str:
    """
    Return the digest of the evidence a step id certifies.

    The semantic projection is the class, the content/hash check with every
    target and its optionality, a package step's minimum pin, any supersession
    list, and — for a lockstep dependency witness — the ``minimum`` release
    that witness enforces.  Other prose fields (title, adoption steps,
    minimum) stay outside it: they describe the change but do not decide what
    an adopting project must carry.
    """
    projection: dict[str, object] = {
        "class": step.step_class,
        "content_check": step.content_check,
        "package_minimum": step.package_minimum,
        "supersedes": step.supersedes,
    }
    lockstep_release = _lockstep_release_threshold(step)
    if lockstep_release is not None:
        projection["lockstep_release"] = lockstep_release
    return _canonical_digest(projection)


def _step_body_digest(step: DeclaredStep) -> str:
    """
    Return the digest of the whole step body except the prose-only marker.

    ``body`` already excludes ``order``, so relocating a step into its
    release file (which adds ``order``) does not read as an edit.
    """
    return _canonical_digest(step.body)


def _step_identity_violations(
    *,
    commit: str,
    subject: str,
    before: tuple[Mapping[str, DeclaredStep], ...],
    after: Mapping[str, DeclaredStep],
) -> list[Violation]:
    """
    Fail an existing step whose body changed without a new identity.

    A step is compared only against the compared revisions that declare the
    same id; a body inherited unchanged from one of them is not authored here
    (merge resolutions).  A change to the semantic projection — class, check,
    targets, optionality, package minimum, supersession, or a lockstep
    witness's release threshold — needs a new id.  A prose-only change may
    keep its id only with the step's explicit ``prose_only: true`` marker,
    which is the reviewed claim that the edit changes no evidence.
    """
    parent_ids: set[str] = set()
    for steps in before:
        parent_ids.update(steps)
    violations: list[Violation] = []
    for step_id in sorted(parent_ids & set(after)):
        current = after[step_id]
        parents = [steps[step_id] for steps in before if step_id in steps]
        if any(_step_body_digest(parent) == _step_body_digest(current) for parent in parents):
            # Unchanged from a compared revision: inherited, not authored here.
            continue
        if any(
            _semantic_step_digest(parent) == _semantic_step_digest(current) for parent in parents
        ):
            if current.prose_only is True:
                continue
            violations.append(
                Violation(
                    commit,
                    subject,
                    (DECLARATION_PATH,),
                    reason=(
                        f"step {step_id} edited without a new step id or the prose_only marker"
                    ),
                )
            )
            continue
        violations.append(
            Violation(
                commit,
                subject,
                (DECLARATION_PATH,),
                reason=(
                    f"step {step_id} changed its class, check, targets, or "
                    "optionality without a new step id"
                ),
            )
        )
    return violations


def _identity_subject(commit: str) -> str:
    """Return the subject line used in an identity violation."""
    return _git("show", "-s", "--format=%s", commit).strip()


def _ordinary_commit_identity_violations(
    commit: str,
    parent: str | None,
    paths: tuple[str, ...],
    enabled: bool,
) -> list[Violation]:
    """Return identity violations for one non-merge commit."""
    if not enabled or not _any_declaration_path(paths):
        return []
    return _step_identity_violations(
        commit=commit,
        subject=_identity_subject(commit),
        before=((_declared_step_bodies_at(parent),) if parent is not None else ()),
        after=_declared_step_bodies_at(commit),
    )


def _merge_commit_identity_violations(
    commit: str,
    parents: tuple[str, ...],
    resolution_paths: tuple[str, ...],
    enabled: bool,
) -> list[Violation]:
    """Return identity violations for one merge resolution."""
    if not enabled or not _any_declaration_path(resolution_paths):
        return []
    return _step_identity_violations(
        commit=commit,
        subject=_identity_subject(commit),
        before=tuple(_declared_step_bodies_at(parent) for parent in parents),
        after=_declared_step_bodies_at(commit),
    )


def _staged_identity_checked(revisions: tuple[str, ...]) -> bool:
    """Return whether either compared revision's history carries the rule."""
    return any(_step_identity_introduction(revision) is not None for revision in revisions)


def _staged_identity_violations(
    revisions: tuple[str, ...],
    changed_paths: tuple[str, ...],
    enabled: bool,
) -> list[Violation]:
    """Return identity violations for the staged index."""
    if (
        not enabled
        or not _any_declaration_path(changed_paths)
        or not _declaration_exists_in_index()
    ):
        return []
    return _step_identity_violations(
        commit="index",
        subject="staged changes",
        before=tuple(_declared_step_bodies_at(revision) for revision in revisions),
        after=_index_declared_step_bodies(),
    )


def _declares_step_identity(commit: str) -> bool:
    """Return whether the declaration at ``commit`` activates the identity rule."""
    content = _file_at_commit(commit, DECLARATION_PATH)
    if not content:
        return False
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as error:
        raise VintageError(f"cannot parse {DECLARATION_PATH} at {commit[:12]}: {error}") from None
    if not isinstance(data, dict):
        raise VintageError(f"{DECLARATION_PATH} at {commit[:12]} must be a mapping")
    return STEP_IDENTITY_FIELD in data


def _step_identity_introduction(head: str) -> str | None:
    """
    Earliest commit reachable from ``head`` whose declaration carries the identity rule.

    The rule is not retroactive: history reviewed under the id-only and class
    rules stays exempt, so a release range can still pass.  The field is read
    from the declaration bytes, so deleting it later cannot silence
    enforcement.
    """
    cached = _STEP_IDENTITY_BASELINES.get(head)
    if cached is not None or head in _STEP_IDENTITY_BASELINES:
        return cached
    output = _git(
        "log",
        "--reverse",
        "--full-history",
        "--format=%H",
        head,
        "--",
        DECLARATION_PATH,
    )
    baseline: str | None = None
    for sha in output.splitlines():
        if sha and _declares_step_identity(sha):
            baseline = sha
            break
    _STEP_IDENTITY_BASELINES[head] = baseline
    return baseline
