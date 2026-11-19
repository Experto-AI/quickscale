"""
Runtime-adoption activation for the SA463 vintage rule.

The class rule's runtime clause is not retroactive: it governs the commit that
introduces ``runtime_adoption_since`` and its descendants, exempts ancestors,
and exempts a parallel commit whose committer timestamp predates the
activation so a release range that joins both lines still passes.  The staged
walker also reads the index declaration, because the index can introduce the
field before any commit carries it.  The facade imports these names from this
defining sibling, never through the facade (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import yaml
from _vintage_git import (
    VintageError,
    _file_at_commit,
    _file_in_index,
    _git,
    _is_ancestor,
)
from _vintage_manifest import DECLARATION_PATH

#: Declaration key that activates the runtime-adoption clause (SA463).
RUNTIME_ADOPTION_FIELD = "runtime_adoption_since"
_RUNTIME_ADOPTION_BASELINES: dict[str, str | None] = {}
_COMMIT_TIMESTAMPS: dict[str, int] = {}


def _declaration_data(content: str, label: str) -> dict[str, object]:
    """Parse a declaration and return it as a mapping, failing closed."""
    if not content:
        return {}
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as error:
        raise VintageError(f"cannot parse {DECLARATION_PATH} {label}: {error}") from None
    if not isinstance(data, dict):
        raise VintageError(f"{DECLARATION_PATH} {label} must be a mapping")
    return data


def _declares_runtime_adoption(commit: str) -> bool:
    """Return whether the declaration at ``commit`` activates the rule."""
    return RUNTIME_ADOPTION_FIELD in _declaration_data(
        _file_at_commit(commit, DECLARATION_PATH), f"at {commit[:12]}"
    )


def _index_declares_runtime_adoption() -> bool:
    """Return whether the staged declaration activates the rule."""
    return RUNTIME_ADOPTION_FIELD in _declaration_data(
        _file_in_index(DECLARATION_PATH), "in the index"
    )


def _runtime_adoption_introduction(head: str) -> str | None:
    """
    Earliest commit reachable from ``head`` whose declaration carries the boundary.

    The rule is not retroactive: commits before the boundary were reviewed
    under the earlier class rule and stay exempt.  The field is read from the
    declaration bytes, so a later deletion cannot move the boundary forward
    and silence enforcement.
    """
    cached = _RUNTIME_ADOPTION_BASELINES.get(head)
    if cached is not None or head in _RUNTIME_ADOPTION_BASELINES:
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
        if sha and _declares_runtime_adoption(sha):
            baseline = sha
            break
    _RUNTIME_ADOPTION_BASELINES[head] = baseline
    return baseline


def _committer_timestamp(commit: str) -> int:
    """Return a commit's committer timestamp, cached and fail-closed."""
    cached = _COMMIT_TIMESTAMPS.get(commit)
    if cached is not None:
        return cached
    output = _git("show", "-s", "--format=%ct", commit).strip()
    try:
        value = int(output)
    except ValueError:
        raise VintageError(f"cannot read the committer timestamp of {commit[:12]}") from None
    _COMMIT_TIMESTAMPS[commit] = value
    return value


def _runtime_adoption_applies(commit: str, baseline: str | None) -> bool:
    """
    Return whether the runtime-adoption clause governs ``commit``.

    The activation commit and its descendants are governed.  A commit merged
    from a parallel line is exempt while its committer timestamp predates the
    activation commit, so work reviewed under the earlier class rule stays
    exempt even when the lines join later; a parallel commit authored after
    the activation is checked.  The boundary commit itself is included, so a
    commit cannot introduce the rule and a watched runtime change together.
    """
    if baseline is None:
        return False
    if _is_ancestor(baseline, commit):
        return True
    if _is_ancestor(commit, baseline):
        return False
    return _committer_timestamp(commit) >= _committer_timestamp(baseline)
