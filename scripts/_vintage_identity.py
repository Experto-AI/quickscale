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
semantic projection.  The structured-evidence marker is part of that
projection too, so adding, removing, or changing it needs a new id and
``prose_only`` cannot excuse it.  The rule applies when either compared declaration
carries ``step_identity_since``, mirroring the runtime-watch and step-class
boundaries.

The facade imports these names from this defining sibling, never through the
facade (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from pathlib import Path

from _vintage_declaration import (
    DECLARATION_PATH,
    _any_declaration_path,
    _declaration_exists_in_index,
    _declaration_paths_at,
)
from _vintage_manifest import (
    DIRECT_UPGRADE_FLOOR_FIELD,
    DeclaredStep,
    Violation,
    _cached_tag_commit,
    _declared_step_bodies_at,
    _dotted_version,
    _effective_floor,
    _index_declared_step_bodies,
    _published_tag_steps,
    _release_of_step,
    _step_minimum,
    _superseded_bare_ids,
)
from _vintage_module_runtime import _content_check_target_entries

#: Declaration key that activates the per-step identity rule.
STEP_IDENTITY_FIELD = "step_identity_since"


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
    list, the structured-evidence marker, and — for a lockstep dependency
    witness — the ``minimum`` release that witness enforces.  Other prose
    fields (title, adoption steps, minimum) stay outside it: they describe
    the change but do not decide what an adopting project must carry.  An
    absent marker and an explicit ``false`` digest identically, mirroring
    the loader's historical unmarked reading.
    """
    projection: dict[str, object] = {
        "class": step.step_class,
        "content_check": step.content_check,
        "package_minimum": step.package_minimum,
        "supersedes": step.supersedes,
        "structured_evidence": step.structured_evidence is True,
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
    targets, optionality, package minimum, supersession, structured-evidence
    marker, or a lockstep witness's release threshold — needs a new id.  A prose-only change may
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
                    "optionality, or its structured-evidence marker, "
                    "without a new step id"
                ),
            )
        )
    return violations


def _minimum_version_tuple(step: DeclaredStep) -> tuple[int, ...] | None:
    """Return one step's minimum as a dotted tuple, ignoring any suffix."""
    raw = _step_minimum(step)
    if not isinstance(raw, str) or not raw:
        return None
    return _dotted_version(raw.split("-")[0])


def _declares_supersedes(step: DeclaredStep) -> bool:
    """Return whether *step*'s body carries a ``supersedes`` entry at all."""
    return isinstance(step.body, dict) and "supersedes" in step.body


def _valid_supersedes_entries(step: DeclaredStep) -> list[str] | None:
    """Return *step*'s supersedes entries, or ``None`` when malformed."""
    raw = step.supersedes
    if raw is None or not isinstance(raw, list) or not raw:
        return None
    if any(not isinstance(entry, str) or not entry for entry in raw):
        return None
    return raw


def _resolved_supersession_targets(
    step_id: str,
    raw: list[str],
    *,
    minimums: Mapping[str, tuple[int, ...] | None],
    claimed: dict[str, str],
    violations: list[Violation],
    violation: Callable[[str], Violation],
    resolve: Callable[[str], str | None],
) -> tuple[str, ...]:
    """Resolve one step's supersedes entries, claiming each accepted target."""
    authored_seen: set[str] = set()
    resolved: list[str] = []
    for entry in raw:
        if entry in authored_seen:
            violations.append(violation(f"new step {step_id} supersedes repeats {entry!r}"))
            continue
        authored_seen.add(entry)
        target = resolve(entry)
        if target is None:
            violations.append(violation(f"new step {step_id} supersedes unknown step {entry!r}"))
            continue
        if target == step_id:
            violations.append(violation(f"new step {step_id} cannot supersede itself"))
            continue
        if target in resolved:
            violations.append(violation(f"new step {step_id} supersedes repeats {entry!r}"))
            continue
        if target in claimed and claimed[target] != step_id:
            violations.append(
                violation(
                    f"step {target!r} is superseded by both {claimed[target]!r} and {step_id!r}"
                )
            )
            continue
        own = minimums.get(step_id)
        theirs = minimums.get(target)
        if own is not None and theirs is not None and own < theirs:
            violations.append(violation(f"new step {step_id} supersedes {entry!r} too early"))
            continue
        claimed[target] = step_id
        resolved.append(target)
    return tuple(resolved)


def _supersession_cycle_violations(
    graph: Mapping[str, tuple[str, ...]],
    violation: Callable[[str], Violation],
) -> list[Violation]:
    """Report each distinct supersession cycle once, in sorted-start order."""
    violations: list[Violation] = []
    reported_cycles: set[frozenset[str]] = set()
    finished: set[str] = set()
    for start in sorted(step_id for step_id, edges in graph.items() if edges):
        stack: list[tuple[str, int]] = [(start, 0)]
        path: list[str] = []
        while stack:
            node, child_index = stack[-1]
            if child_index == 0:
                if node in path:
                    cycle = frozenset(path[path.index(node) :])
                    if cycle not in reported_cycles:
                        reported_cycles.add(cycle)
                        violations.append(violation(f"supersession cycle includes {node!r}"))
                    stack.pop()
                    continue
                if node in finished:
                    stack.pop()
                    continue
                path.append(node)
            edges = graph.get(node, ())
            if child_index < len(edges):
                stack[-1] = (node, child_index + 1)
                stack.append((edges[child_index], 0))
                continue
            finished.add(node)
            path.pop()
            stack.pop()
    return violations


def _supersession_violations(
    *,
    commit: str,
    subject: str,
    steps: Mapping[str, DeclaredStep],
) -> list[Violation]:
    """
    Reject malformed supersession lists in the compared declaration.

    Mirrors the loader's supersession graph (unknown, self, duplicate,
    double-superseded, too-early, and cyclic entries refuse) so the
    gate and the runtime reader refuse the same declarations in range
    and staged modes alike, inherited declarations included.  Entries
    resolve first by exact ``<minimum>/<id>`` version key, then by bare
    legacy id, and double supersession is tracked in declaration order,
    so the second superseder refuses whichever side authors it.  A
    successor issued with no ``supersedes`` entry at all is not
    malformed; it simply leaves its predecessor active alongside it,
    which the reader's pending derivation shows.
    """
    minimums = {step_id: _minimum_version_tuple(step) for step_id, step in steps.items()}
    version_keys: dict[str, str] = {}
    for step_id, step in steps.items():
        minimum = _step_minimum(step)
        if isinstance(minimum, str) and minimum:
            version_keys[f"{minimum}/{step_id}"] = step_id

    def resolve(entry: str) -> str | None:
        if entry in version_keys:
            return version_keys[entry]
        return entry if entry in steps else None

    def violation(reason: str) -> Violation:
        return Violation(commit, subject, (DECLARATION_PATH,), reason=reason)

    violations: list[Violation] = []
    claimed: dict[str, str] = {}
    graph: dict[str, tuple[str, ...]] = {}
    for step_id, step in steps.items():
        if not _declares_supersedes(step):
            graph[step_id] = ()
            continue
        raw = _valid_supersedes_entries(step)
        if raw is None:
            violations.append(violation(f"new step {step_id} declares malformed supersedes"))
            graph[step_id] = ()
            continue
        graph[step_id] = _resolved_supersession_targets(
            step_id,
            raw,
            minimums=minimums,
            claimed=claimed,
            violations=violations,
            violation=violation,
            resolve=resolve,
        )
    violations.extend(_supersession_cycle_violations(graph, violation))
    return violations


def _published_at_head(stem: str, head_rev: str | tuple[str, ...] | None) -> bool:
    """Return whether ``stem``'s tag is published at any of ``head_rev``."""
    tag = _cached_tag_commit(stem)
    if tag is None:
        return False
    if head_rev is None:
        return True
    from _vintage_git import _is_ancestor  # noqa: PLC0415

    heads = (head_rev,) if isinstance(head_rev, str) else head_rev
    return any(_is_ancestor(tag, rev) for rev in heads)


#: Obligations filed into a published release before that release had a
#: split file; they stay declared and are not retroactive violations.
_GRANDFATHERED_PUBLISHED_APPENDS = frozenset({("0.90.0", "starter-rendering-readme-guidance")})


def _published_tag_violations(
    commit: str,
    subject: str,
    after: dict[str, DeclaredStep],
    *,
    identity_since: object = None,
    floor: object = None,
    head_rev: str | tuple[str, ...] | None = None,
    before_ids: set[str] | None = None,
    tracked_stems: set[str] | None = None,
) -> list[Violation]:
    """
    Return violations against published tag snapshots.

    Every step a tagged release shipped keeps its release key: removing it
    without a superseding step, or moving it under another release, is a
    released edit.  Semantic identity compares against the tag snapshot for
    releases at or after ``identity_since``.
    """
    snapshot = _published_tag_steps(floor, identity_since, head_rev)
    if not snapshot:
        return []
    superseded = _superseded_bare_ids(after)
    violations: list[Violation] = []
    for (stem, bare), _tag_step in sorted(snapshot.items()):
        head_step = after.get(bare)
        if head_step is None:
            if bare not in superseded:
                violations.append(
                    Violation(
                        commit,
                        subject,
                        (DECLARATION_PATH,),
                        reason=f"published step {stem}/{bare} removed without a superseding step",
                    )
                )
            continue
        if _release_of_step(head_step) != stem:
            violations.append(
                Violation(
                    commit,
                    subject,
                    (DECLARATION_PATH,),
                    reason=(
                        f"published step {stem}/{bare} moved to "
                        f"{_release_of_step(head_step)}/{bare}"
                    ),
                )
            )
    if before_ids is not None and tracked_stems:
        for bare, step in sorted(after.items()):
            stem = _release_of_step(step)
            if (
                bare not in before_ids
                and stem is not None
                and stem in tracked_stems
                and (stem, bare) not in _GRANDFATHERED_PUBLISHED_APPENDS
                and _published_at_head(stem, head_rev)
                and _cached_tag_commit(stem) != head_rev
            ):
                violations.append(
                    Violation(
                        commit,
                        subject,
                        (DECLARATION_PATH,),
                        reason=f"new step {stem}/{bare} filed in a published release",
                    )
                )
    since = _dotted_version(identity_since)
    if since is not None:
        before_bodies = {
            bare: step
            for (stem, bare), step in snapshot.items()
            if (_dotted_version(stem) or ()) >= since
        }
        if before_bodies:
            violations.extend(
                _step_identity_violations(
                    commit=commit, subject=subject, before=(before_bodies,), after=after
                )
            )
    return violations


def _staged_identity_checked(revisions: tuple[str, ...]) -> bool:
    """Return whether either compared revision's index declaration carries the rule."""
    from _vintage_manifest import _declaration_field_at  # noqa: PLC0415

    return any(_declaration_field_at(revision, STEP_IDENTITY_FIELD) for revision in revisions)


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
    before_bodies = tuple(_declared_step_bodies_at(revision) for revision in revisions)
    after_bodies = _index_declared_step_bodies()
    violations = _step_identity_violations(
        commit="index",
        subject="staged changes",
        before=before_bodies,
        after=after_bodies,
    )
    from _vintage_manifest import _declaration_value_at, _index_declaration_value  # noqa: PLC0415

    since_values = [_index_declaration_value(STEP_IDENTITY_FIELD)]
    since_values.extend(
        _declaration_value_at(revision, STEP_IDENTITY_FIELD) for revision in revisions
    )
    identity_since = next((value for value in since_values if value is not None), None)
    violations.extend(
        _published_tag_violations(
            "index",
            "staged changes",
            after_bodies,
            identity_since=identity_since,
            head_rev=revisions,
            before_ids=set().union(*(set(b) for b in before_bodies)) if before_bodies else set(),
            tracked_stems={
                Path(path).stem
                for revision in revisions
                for path in _declaration_paths_at(revision)
            }
            | ({_effective_floor("HEAD")} if _effective_floor("HEAD") else set()),
            floor=_effective_floor("HEAD") or _index_declaration_value(DIRECT_UPGRADE_FLOOR_FIELD),
        )
    )
    return violations
