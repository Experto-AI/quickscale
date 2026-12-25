"""Receipt-lineage evidence for the sealed-module proof.

Implementation detail of
:mod:`quickscale_cli.commands._module_update_seal`; the seal proof
derives the receipt's installation lineage and the root-wheel
pins selected when each installed distribution pin was introduced
from recorded Git history, without writing to the project.
"""

from __future__ import annotations

import subprocess

from collections.abc import Iterable
from pathlib import Path
from typing import Any, NamedTuple


from quickscale_core.contracts._adoption_sealed import toml_literal
from quickscale_cli.commands._module_update_lineage_state import (
    _installation_identity,
    _lineage_rows,
    _pin_values_at,
    _pin_values_of,
    _receipt_entry_matches,
    _receipt_matches_at,
    _recorded_entry_below_absence,
    _root_wheel_paths,
    _segment_pyproject_commits,
    _identity_seen_below,
    _state_entry_at,
)

import quickscale_cli.commands._module_update_ownership as _module_update_ownership


class _MergeSelection(NamedTuple):
    """How one matching merge commit resolves in a segment scan."""

    action: str
    selected: str | None
    restart_from: str | None
    restart_merge: str | None
    restart_identity: dict[str, Any] | None


class _ReceiptSegmentScan(NamedTuple):
    """The outcome of scanning one first-parent segment for the receipt."""

    candidate: str | None
    candidate_parents: tuple[str, ...]
    candidate_selected: str | None
    candidate_entry: dict[str, Any] | None
    restart_from: str | None
    restart_merge: str | None
    restart_identity: dict[str, Any] | None
    identity_boundary: bool
    refused: bool


def _selected_parent(
    project_path: Path,
    sha: str,
    parents: tuple[str, ...],
    entry: dict[str, Any] | None,
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
) -> str | None:
    """Return the carrying parent lineage *sha*'s record selects."""
    carrying = [
        parent
        for parent in parents
        if _receipt_matches_at(
            project_path,
            parent,
            module,
            receipt_version,
            receipt_commit_sha,
            receipt_branch,
        )
    ]
    pool = [
        parent
        for parent in carrying
        if _installation_identity(_state_entry_at(project_path, parent, module))
        == _installation_identity(entry)
    ]
    if pool:
        return pool[0]
    merge_identity = _installation_identity(entry)
    for parent in parents:
        if _state_entry_at(project_path, parent, module) is not None:
            continue
        below = _recorded_entry_below_absence(project_path, parent, module)
        if below is not None and _installation_identity(below[1]) == merge_identity:
            return parent
    return None


def _resolve_absence(
    entry: dict[str, Any],
    candidate_entry: dict[str, Any] | None,
    expected_identity: dict[str, Any] | None,
) -> tuple[str, dict[str, Any] | None]:
    """Return ``(action, expected_identity)`` for the first entry after a gap.

    Restoring the identical entry is transparent; an identity change is
    a ``boundary`` with a candidate and ``refused`` without one.
    """
    if candidate_entry is None:
        if _installation_identity(entry) != expected_identity:
            return "refused", expected_identity
        return "proceed", None
    if _installation_identity(entry) != _installation_identity(candidate_entry):
        return "boundary", expected_identity
    return "proceed", expected_identity


def _merge_selection(
    project_path: Path,
    sha: str,
    parents: tuple[str, ...],
    entry: dict[str, Any] | None,
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
) -> _MergeSelection:
    """Return how the matching commit *sha* resolves in a segment scan."""
    if len(parents) <= 1:
        return _MergeSelection("proceed", None, None, None, None)
    selected = _selected_parent(
        project_path,
        sha,
        parents,
        entry,
        module,
        receipt_version,
        receipt_commit_sha,
        receipt_branch,
    )
    if selected is None:
        return _MergeSelection("refused", None, None, None, None)
    if selected != parents[0]:
        return _MergeSelection(
            "restart", selected, selected, sha, _installation_identity(entry)
        )
    return _MergeSelection("proceed", selected, None, None, None)


def _state_history_rows(project_path: Path, current: str) -> list[str]:
    """Return first-parent state-history rows from *current*, newest first."""
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "log",
            "--first-parent",
            "--format=%H %P",
            current,
            "--",
            ".quickscale/state.yml",
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise OSError(
            f"cannot read state history for the seal receipt: {result.stderr.strip()}"
        )
    return result.stdout.splitlines()


def _scan_receipt_segment(
    project_path: Path,
    rows: list[str],
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
    expected_identity: dict[str, Any] | None,
) -> _ReceiptSegmentScan:
    """Scan one segment's rows for the oldest matching receipt entry."""
    candidate: str | None = None
    candidate_parents: tuple[str, ...] = ()
    candidate_selected: str | None = None
    candidate_entry: dict[str, Any] | None = None
    restart_from: str | None = None
    restart_merge: str | None = None
    restart_identity: dict[str, Any] | None = None
    absence_pending = False
    identity_boundary = False
    for line in rows:
        fields = line.split()
        if not fields:
            continue
        sha = fields[0]
        entry = _state_entry_at(project_path, sha, module)
        if entry is None:
            if candidate is None and expected_identity is None:
                break
            absence_pending = True
            continue
        if absence_pending:
            action, expected_identity = _resolve_absence(
                entry, candidate_entry, expected_identity
            )
            if action != "proceed":
                return _ReceiptSegmentScan(
                    candidate,
                    candidate_parents,
                    candidate_selected,
                    candidate_entry,
                    restart_from,
                    restart_merge,
                    restart_identity,
                    action == "boundary",
                    action == "refused",
                )
        absence_pending = False
        if not _receipt_entry_matches(
            entry, receipt_version, receipt_commit_sha, receipt_branch
        ):
            break
        parents = tuple(fields[1:])
        selection = _merge_selection(
            project_path,
            sha,
            parents,
            entry,
            module,
            receipt_version,
            receipt_commit_sha,
            receipt_branch,
        )
        if selection.action != "proceed":
            return _ReceiptSegmentScan(
                candidate,
                candidate_parents,
                candidate_selected,
                candidate_entry,
                selection.restart_from,
                selection.restart_merge,
                selection.restart_identity,
                identity_boundary,
                selection.action == "refused",
            )
        candidate = sha
        candidate_parents = parents
        candidate_selected = selection.selected
        candidate_entry = entry
    return _ReceiptSegmentScan(
        candidate,
        candidate_parents,
        candidate_selected,
        candidate_entry,
        restart_from,
        restart_merge,
        restart_identity,
        identity_boundary,
        False,
    )


def _receipt_introduction_commit(
    project_path: Path,
    start: str,
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
) -> tuple[str | None, list[tuple[str, str | None]]]:
    """Return the receipt introduction commit and its lineage segments.

    The walk follows the first-parent state history from *start* to the
    oldest commit recording the full receipt, stopping at the first
    older commit recording a removal or a different receipt; a
    temporary readable absence is crossed transparently only on
    matching identity (below) and is a boundary otherwise; a state
    entry Git cannot read raises
    ``OSError`` instead.  A temporary readable absence is transparent
    when the entry restored after it has the same installation
    identity as the entry before it (the walk continues to the
    original introduction), and a boundary when the identity
    changes: the post-gap commit is the introduction only when its
    identity is new below the gap (a fresh installation), so a
    restoration of a previous installation's state never earns
    fresh preservation for the module image it happens to carry.
    A merge
    commit is never itself the
    introduction when a parent already carries the receipt: the walk
    descends the carrying parent whose installation identity (see
    ``_installation_identity``) equals the merge record's identity,
    to the introducing commit there, so a merge importing the
    receipt cannot authorize a pin edited after the actual
    installation, and a merge keeping one branch's installation
    identity still proves by that branch's introduction even when its
    options or pin came from the other branch.  A merge whose no
    parent carries the receipt, or whose identity no carrying parent
    matches, conjured its record in resolution and yields no
    introduction, unless a parent sits inside a temporary absence:
    the walk restarts there and only the first recorded entry below
    the gap, carrying the merge's identity, resumes it.  Identity-tied
    carrying parents share one installation identity and bind to the
    first such parent.

    Segments are ``(segment start, excluded stop)`` first-parent
    chains: each restart at a selected parent closes the segment
    above its merge, and the final segment ends at the introduction
    commit inclusive.  Root-wheel evidence is scanned only on these
    segments, so a later merge cannot supply it retroactively.
    """
    current = start
    segments: list[tuple[str, str | None]] = []
    expected_identity: dict[str, Any] | None = None
    while True:
        segment_start = current
        rows = _state_history_rows(project_path, current)
        scan = _scan_receipt_segment(
            project_path,
            rows,
            module,
            receipt_version,
            receipt_commit_sha,
            receipt_branch,
            expected_identity,
        )
        if scan.refused:
            return None, segments
        restart_from = scan.restart_from
        if restart_from is not None:
            segments.append((segment_start, scan.restart_merge))
            current = restart_from
            expected_identity = scan.restart_identity
            continue
        candidate = scan.candidate
        if candidate is None:
            return None, segments
        if len(scan.candidate_parents) <= 1:
            if scan.identity_boundary and _identity_seen_below(
                project_path,
                candidate,
                module,
                _installation_identity(scan.candidate_entry),
            ):
                return None, segments
            segments.append((segment_start, None))
            return candidate, segments
        # The oldest matching commit is a merge whose first parent
        # carries the receipt: descend the selected lineage for the
        # true introduction instead of blessing the merge commit.
        segments.append((segment_start, candidate))
        expected_identity = _installation_identity(scan.candidate_entry)
        current = scan.candidate_selected or scan.candidate_parents[0]


def _root_wheels_at(project_path: Path, sha: str) -> dict[str, Path]:
    """Return the root wheels selected by *sha*'s root pyproject.

    A readably absent root pyproject yields no wheels; a recorded
    root pyproject whose blob cannot be read raises ``OSError`` so
    the proof classifies the history local-unreadable instead of
    treating the historical selection as absent.
    """
    listing = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "ls-tree",
            "-z",
            sha,
            "--",
            "pyproject.toml",
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if listing.returncode != 0:
        raise OSError(
            f"cannot read recorded root pyproject at {sha} for the seal receipt: "
            f"{listing.stderr.strip()}"
        )
    if not listing.stdout.strip("\0"):
        return {}
    document_bytes = _module_update_ownership._commit_path_bytes(
        project_path, sha, "pyproject.toml"
    )
    if document_bytes is None:
        raise OSError(
            f"cannot read recorded root pyproject at {sha} for the seal receipt"
        )
    return _root_wheel_paths(document_bytes, project_path)


_PIN_MISSING: Any = object()


def _identity_supplying_parent(
    project_path: Path,
    merge_sha: str,
    parents: tuple[str, ...],
    module: str,
    prefix: str,
    pyproject_rel: str,
    distribution: str,
    target_value: object,
    values_cache: dict[str, dict[str, Any]],
) -> str | None:
    """Return the parent supplying *target_value* for *distribution*.

    A parent supplies the pin when its tree's parsed value for
    *distribution* equals the installed value.  When several
    parents supply it, the merge record's installation identity
    (every recorded field except ``options``) selects among them,
    mirroring ``_receipt_introduction_commit``'s selected-parent
    rule; a merge whose identity no supplying parent carries
    conjured its pin in resolution and selects none, unless a
    supplying parent's state is temporarily absent: an absent
    supplier is selected only when the first recorded entry
    below its gap carries the merge identity, mirroring
    ``_selected_parent``, and the descent verifies the candidate
    identity again before its evidence can supply provenance.  A
    merge with no recorded entry selects the first supplying
    parent in parent order.
    """
    supplying = [
        parent
        for parent in parents
        if _pin_values_at(
            project_path, parent, prefix, pyproject_rel, values_cache
        ).get(distribution, _PIN_MISSING)
        == target_value
    ]
    if not supplying:
        return None
    merge_entry = _state_entry_at(project_path, merge_sha, module)
    if merge_entry is None:
        return supplying[0]
    merge_identity = _installation_identity(merge_entry)
    absent_suppliers: list[str] = []
    for parent in supplying:
        parent_entry = _state_entry_at(project_path, parent, module)
        if parent_entry is None:
            absent_suppliers.append(parent)
            continue
        if _installation_identity(parent_entry) == merge_identity:
            return parent
    for parent in absent_suppliers:
        below = _recorded_entry_below_absence(project_path, parent, module)
        if below is not None and _installation_identity(below[1]) == merge_identity:
            return parent
    return None


def _resume_supplying_lineage(
    project_path: Path,
    parent: str,
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
    prefix: str,
    pyproject_rel: str,
    selected_identity: dict[str, Any],
) -> tuple[str, list[tuple[str, ...]]] | None:
    """Return the supplier's lineage resumed below its state gap, or ``None``.

    The first recorded entry below the supplying parent's leading
    absence is the identity immediately before the gap: it must
    equal the selected installation identity, or the gap is
    unverified or another installation's and supplies nothing.
    Receipt discovery resumes at that entry, so its segments —
    receipt-switch boundaries included — stay the descent's
    lineage, preceded by the gap region's own pyproject rows
    between the resume point and the supplying parent.
    """
    below = _recorded_entry_below_absence(project_path, parent, module)
    if below is None:
        return None
    resume_start, resume_entry = below
    if (
        not selected_identity
        or _installation_identity(resume_entry) != selected_identity
    ):
        return None
    introduction, segments = _receipt_introduction_commit(
        project_path,
        resume_start,
        module,
        receipt_version,
        receipt_commit_sha,
        receipt_branch,
    )
    if introduction is None:
        return None
    pyproject_path = f"{prefix}/{pyproject_rel}"
    gap_rows = _segment_pyproject_commits(
        project_path, parent, resume_start, introduction, pyproject_path
    )
    segment_rows = _lineage_rows(
        project_path, segments, introduction, prefix, pyproject_rel
    )
    return introduction, [*gap_rows, *segment_rows]


def _merge_pin_introduction(
    project_path: Path,
    merge_sha: str,
    parents: tuple[str, ...],
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
    prefix: str,
    pyproject_rel: str,
    distribution: str,
    target_value: object,
    introduction: str,
    cache: dict[tuple[str, str, str], tuple[str, str | None]],
    values_cache: dict[str, dict[str, Any]],
) -> tuple[str, str | None]:
    """Return ``(kind, sha)`` for the commit a merge supplies a pin value from.

    Kinds: ``supplied`` with the introduction commit on the
    identity-supplying parent's lineage; ``terminal`` when the
    merge originates the occurrence with no eligible supplier
    (no parent carries the value, identity conjured, or only a
    pre-receipt carrier exists), deciding the whole run.

    The descent follows the identity-supplying parent's own
    receipt-selected lineage — its segments and retained
    boundaries, bounded by its receipt introduction — to the
    oldest carrier of the current uninterrupted occurrence of
    the exact pin value; nested merges on that chain descend
    the same way, so identity-selected switches with no
    module-file diff are preserved rather than flattened to a
    plain first-parent scan.  When receipt discovery from the
    supplying parent finds no introduction because that parent
    sits inside a temporary state absence, the descent resumes
    the parent's receipt-selected segments below the gap (see
    ``_resume_supplying_lineage``): provenance continues on the
    actual supplying parent across the shared gap, and the
    candidate's recorded receipt still decides eligibility.  Only a
    candidate whose recorded state carries the full receipt
    counts, so a branch sharing the receipt supplies genuine
    writer-reuse evidence while a pin conjured in merge
    resolution, a pin paired with another branch's root
    selection, or a pre-receipt carrier supplies none.
    Unreadable history raises ``OSError``.
    """
    key = (merge_sha, distribution, toml_literal(target_value))
    if key in cache:
        return cache[key]
    cache[key] = ("terminal", None)
    parent = _identity_supplying_parent(
        project_path,
        merge_sha,
        parents,
        module,
        prefix,
        pyproject_rel,
        distribution,
        target_value,
        values_cache,
    )
    if parent is None:
        return "terminal", None
    supplying_introduction, supplying_segments = _receipt_introduction_commit(
        project_path,
        parent,
        module,
        receipt_version,
        receipt_commit_sha,
        receipt_branch,
    )
    if supplying_introduction is None:
        selected_identity = _installation_identity(
            _state_entry_at(project_path, introduction, module)
        )
        resumed = _resume_supplying_lineage(
            project_path,
            parent,
            module,
            receipt_version,
            receipt_commit_sha,
            receipt_branch,
            prefix,
            pyproject_rel,
            selected_identity,
        )
        if resumed is None:
            return "terminal", None
        chain_introduction, chain_rows = resumed
    else:
        chain_introduction = supplying_introduction
        chain_rows = _lineage_rows(
            project_path,
            supplying_segments,
            supplying_introduction,
            prefix,
            pyproject_rel,
        )
    candidate: str | None = None
    seen_occurrence = False
    for fields in chain_rows:
        sha = fields[0]
        if (
            _pin_values_at(project_path, sha, prefix, pyproject_rel, values_cache).get(
                distribution, _PIN_MISSING
            )
            != target_value
        ):
            # The current uninterrupted occurrence ends at the
            # first intervening different value; an older identical
            # value from a superseded occurrence is not its
            # introduction.  Encountering the value at all marks
            # the occurrence, even when no eligible introduction
            # exists (a merge conjuring the pin in resolution).
            if seen_occurrence:
                break
            continue
        seen_occurrence = True
        if len(fields) > 2:
            kind, supplied = _merge_pin_introduction(
                project_path,
                sha,
                tuple(fields[1:]),
                module,
                receipt_version,
                receipt_commit_sha,
                receipt_branch,
                prefix,
                pyproject_rel,
                distribution,
                target_value,
                chain_introduction,
                cache,
                values_cache,
            )
            if kind == "terminal":
                # A merge originating this occurrence with no
                # supplying parent decides the whole run: no
                # introduction exists, whatever later same-value
                # commits provisionally carried.
                candidate = None
                break
            candidate = supplied
        else:
            candidate = sha
    if candidate is None or not _receipt_matches_at(
        project_path,
        candidate,
        module,
        receipt_version,
        receipt_commit_sha,
        receipt_branch,
    ):
        return "terminal", None
    # The receipt fields alone do not prove continuity: the
    # candidate must carry the selected installation identity
    # recorded at the caller's introduction, on every path, or
    # another installation's evidence would prove this receipt —
    # whether the supplying parent's own receipt discovery
    # succeeded (a distinct installation supplying across the
    # caller's gap) or resumed below the supplying parent's gap.
    selected_identity = _installation_identity(
        _state_entry_at(project_path, introduction, module)
    )
    candidate_identity = _installation_identity(
        _state_entry_at(project_path, candidate, module)
    )
    if not selected_identity or candidate_identity != selected_identity:
        return "terminal", None
    cache[key] = ("supplied", candidate)
    return "supplied", candidate


def _lineage_root_wheels(
    project_path: Path,
    segments: list[tuple[str, str | None]],
    introduction: str,
    prefix: str,
    pyproject_rel: str,
    installed_entries: Iterable[tuple[str, str]],
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
) -> dict[str, dict[str, tuple[Path, ...]]]:
    """Return root wheels per distribution and pin value introduced on the lineage.

    Provenance binds per distribution to the parsed pin value: for
    each installed lockstep pin value, its introduction commit is
    the oldest commit of the current uninterrupted occurrence of
    that value on the selected installation lineage (the walk's
    first-parent segments, bounded by explicit ranges), and only
    that distribution's root wheel in the introduction commit's
    tree supplies reuse evidence for it, keyed by that exact
    value so another installed value's evidence never excuses it.  An unrelated pin rewrite or
    an LF/CRLF-only conversion therefore neither grants nor
    discards another pin's evidence.  A root selection arriving
    later — by merge, by an unrelated edit, or retired before the
    introduction — never authorizes the pin, while a genuine
    writer-reuse commit (which emits the module pin under the root
    pin already selecting the wheel) does.  A merge on the lineage
    introduces nothing by its own combined tree: when its tree
    carries the pin value, the introduction is the oldest carrier
    on the identity-supplying parent's bounded chain (see
    ``_merge_pin_introduction``), so a genuine writer reuse merged
    unchanged from a receipt-sharing branch proves while pairing
    one branch's pin with another branch's root selection, in
    either merge direction, still refuses.
    """
    lineage = _lineage_rows(project_path, segments, introduction, prefix, pyproject_rel)
    targets: list[tuple[str, Any]] = []
    for entry in installed_entries:
        blob = _module_update_ownership._blob_bytes(project_path, entry[1])
        if blob is None:
            raise OSError(
                "cannot read the installed module pyproject for the seal receipt"
            )
        for distribution, value in _pin_values_of(blob).items():
            if not any(
                known_distribution == distribution and known_value == value
                for known_distribution, known_value in targets
            ):
                targets.append((distribution, value))
    values_cache: dict[str, dict[str, Any]] = {}
    merge_cache: dict[tuple[str, str, str], tuple[str, str | None]] = {}
    found: dict[str, dict[str, set[Path]]] = {}
    for distribution, value in targets:
        introduction_sha: str | None = None
        seen_occurrence = False
        for fields in lineage:
            sha = fields[0]
            if (
                _pin_values_at(
                    project_path, sha, prefix, pyproject_rel, values_cache
                ).get(distribution, _PIN_MISSING)
                != value
            ):
                # Stop at the current uninterrupted occurrence: an
                # older identical value separated by a different
                # pin was superseded and cannot introduce this one.
                # Encountering the value marks the occurrence even
                # when a merge conjured it with no supplying parent
                # and therefore no eligible introduction exists.
                if seen_occurrence:
                    break
                continue
            seen_occurrence = True
            if len(fields) > 2:
                kind, supplied = _merge_pin_introduction(
                    project_path,
                    sha,
                    tuple(fields[1:]),
                    module,
                    receipt_version,
                    receipt_commit_sha,
                    receipt_branch,
                    prefix,
                    pyproject_rel,
                    distribution,
                    value,
                    introduction,
                    merge_cache,
                    values_cache,
                )
                if kind == "terminal":
                    # The occurrence began at this merge with no
                    # supplying parent: it contributes no
                    # introduction, even when later same-value
                    # commits provisionally carried the pin.
                    introduction_sha = None
                    break
                introduction_sha = supplied
            else:
                introduction_sha = sha
        if introduction_sha is None:
            continue
        wheels = _root_wheels_at(project_path, introduction_sha)
        if distribution in wheels:
            found.setdefault(distribution, {}).setdefault(
                toml_literal(value), set()
            ).add(wheels[distribution])
    return {
        distribution: {
            value_key: tuple(sorted(paths, key=str))
            for value_key, paths in by_value.items()
        }
        for distribution, by_value in found.items()
    }
