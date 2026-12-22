"""Receipt-lineage evidence for the sealed-module proof.

Implementation detail of
:mod:`quickscale_cli.commands._module_update_seal`; the seal proof
derives the receipt's installation lineage and the root-wheel
pins selected when each installed distribution pin was introduced
from recorded Git history, without writing to the project.
"""

from __future__ import annotations

import subprocess
import tomllib

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from quickscale_core.contracts._adoption_sealed import toml_literal
from quickscale_core.generator.runtime_pins import LOCKSTEP_DISTRIBUTIONS

import quickscale_cli.commands._module_update_index as _module_update_index
import quickscale_cli.commands._module_update_ownership as _module_update_ownership


def _lockstep_dependencies(document: object) -> dict[str, object]:
    """Return one pyproject document's poetry dependencies, or ``{}``."""
    if not isinstance(document, dict):
        return {}
    tool = document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    return dependencies if isinstance(dependencies, dict) else {}


def _root_wheel_paths(
    document_bytes: bytes | None, project_path: Path
) -> dict[str, Path]:
    """Return resolved root-pinned wheel paths from one root pyproject."""
    if document_bytes is None:
        return {}
    try:
        dependencies = _lockstep_dependencies(
            tomllib.loads(document_bytes.decode("utf-8"))
        )
    except UnicodeDecodeError, tomllib.TOMLDecodeError:
        return {}
    wheels: dict[str, Path] = {}
    for distribution in LOCKSTEP_DISTRIBUTIONS:
        value = dependencies.get(distribution)
        if isinstance(value, dict) and isinstance(value.get("path"), str):
            wheels[distribution] = (project_path / value["path"]).resolve()
    return wheels


def _tree_entry_at(
    project_path: Path, commit: str, prefix: str, pyproject_rel: str
) -> tuple[str, str] | None:
    """Return the (mode, blob) entry at *prefix/pyproject_rel* in *commit*.

    A readably absent or non-tree module subtree yields ``None`` (no
    preserved evidence); a subtree object Git cannot read raises
    ``OSError`` so the proof classifies the history local-unreadable
    instead of treating the preserved pin as a proved edit.
    """
    status, tree = _module_update_index._tree_entry_status(project_path, commit, prefix)
    if status == "unreadable":
        raise OSError(
            f"cannot read recorded module tree at {commit} for the seal receipt"
        )
    if status != "present" or tree is None:
        return None
    return _module_update_index._tree_entry_map(project_path, tree).get(pyproject_rel)


def _state_entry_at(project_path: Path, sha: str, module: str) -> dict[str, Any] | None:
    """Return *sha*'s recorded ``ModuleState`` entry for *module*, if any.

    A commit with no recorded state (or no entry for *module*) yields
    ``None``.  A recorded state that cannot be listed or read raises
    ``OSError`` so the proof classifies the history local-unreadable
    instead of crossing the gap.
    """
    listing = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "ls-tree",
            "-z",
            sha,
            "--",
            ".quickscale/state.yml",
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if listing.returncode != 0:
        raise OSError(
            f"cannot read recorded state at {sha} for the seal receipt: "
            f"{listing.stderr.strip()}"
        )
    if not listing.stdout.strip("\0"):
        return None
    state_bytes = _module_update_ownership._commit_path_bytes(
        project_path, sha, ".quickscale/state.yml"
    )
    if state_bytes is None:
        raise OSError(f"cannot read recorded state at {sha} for the seal receipt")
    try:
        document = yaml.safe_load(state_bytes.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as error:
        raise OSError(
            f"cannot parse recorded state at {sha} for the seal receipt: {error}"
        ) from error
    modules = document.get("modules") if isinstance(document, dict) else None
    entry = modules.get(module) if isinstance(modules, dict) else None
    return entry if isinstance(entry, dict) else None


def _receipt_entry_matches(
    entry: dict[str, Any] | None,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
) -> bool:
    """Return whether one recorded state entry carries the full receipt."""
    if entry is None:
        return False
    if entry.get("version") != receipt_version:
        return False
    if entry.get("commit_sha") != receipt_commit_sha:
        return False
    return receipt_branch is None or entry.get("branch") == receipt_branch


def _receipt_matches_at(
    project_path: Path,
    sha: str,
    module: str,
    receipt_version: str,
    receipt_commit_sha: str,
    receipt_branch: str | None,
) -> bool:
    """Return whether *sha* records the full receipt in its state entry."""
    return _receipt_entry_matches(
        _state_entry_at(project_path, sha, module),
        receipt_version,
        receipt_commit_sha,
        receipt_branch,
    )


def _installation_identity(entry: dict[str, Any] | None) -> dict[str, Any]:
    """Return the installation-identity fields of one recorded state entry.

    Identity is every recorded field except the mutable ``options``:
    the receipt fields plus the installation timestamps and prefix.
    The pin under proof is never part of selection, so a merge whose
    record hybridizes one branch's identity with another branch's
    options and pin still binds to the identity's installation.
    """
    if entry is None:
        return {}
    return {key: value for key, value in entry.items() if key != "options"}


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
    older commit recording a removal, a readably absent state, or a
    different receipt; a state entry Git cannot read raises
    ``OSError`` instead.  A temporary readable absence is transparent
    when the entry restored after it has the same installation
    identity as the entry before it (the walk continues to the
    original introduction), and a boundary when the identity
    changes, so a state-only restoration of the same receipt never
    earns fresh preservation for the module image it happens to
    carry.  A merge commit is never itself the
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
    introduction.  Identity-tied carrying parents share one
    installation identity and bind to the first such parent.

    Segments are ``(segment start, excluded stop)`` first-parent
    chains: each restart at a selected parent closes the segment
    above its merge, and the final segment ends at the introduction
    commit inclusive.  Root-wheel evidence is scanned only on these
    segments, so a later merge cannot supply it retroactively.
    """
    current = start
    segments: list[tuple[str, str | None]] = []
    while True:
        segment_start = current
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

        def _selected_parent(
            sha: str,
            parents: tuple[str, ...],
            entry: dict[str, Any] | None,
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
            if not carrying:
                return None
            pool = [
                parent
                for parent in carrying
                if _installation_identity(_state_entry_at(project_path, parent, module))
                == _installation_identity(entry)
            ]
            if not pool:
                return None
            return pool[0]

        candidate: str | None = None
        candidate_parents: tuple[str, ...] = ()
        candidate_selected: str | None = None
        candidate_entry: dict[str, Any] | None = None
        restart_from: str | None = None
        restart_merge: str | None = None
        absence_pending = False
        for line in result.stdout.splitlines():
            fields = line.split()
            if not fields:
                continue
            sha = fields[0]
            entry = _state_entry_at(project_path, sha, module)
            if entry is None:
                # Readable absence (state or module entry deleted) is
                # a boundary only when the installation identity
                # changes across it.  Restoring the identical entry
                # after a temporary absence is transparent: the walk
                # continues to the original introduction instead of
                # blessing the restoration commit's module image.
                if candidate is None:
                    break
                absence_pending = True
                continue
            if absence_pending and _installation_identity(
                entry
            ) != _installation_identity(candidate_entry):
                break
            absence_pending = False
            if not _receipt_entry_matches(
                entry, receipt_version, receipt_commit_sha, receipt_branch
            ):
                break
            parents = tuple(fields[1:])
            selected: str | None = None
            if len(parents) > 1:
                selected = _selected_parent(sha, parents, entry)
                if selected is None:
                    return None, segments
                if selected != parents[0]:
                    restart_from = selected
                    restart_merge = sha
                    break
            candidate = sha
            candidate_parents = parents
            candidate_selected = selected
            candidate_entry = entry
        if restart_from is not None:
            segments.append((segment_start, restart_merge))
            current = restart_from
            continue
        if candidate is None:
            return None, segments
        if len(candidate_parents) <= 1:
            segments.append((segment_start, None))
            return candidate, segments
        # The oldest matching commit is a merge whose first parent
        # carries the receipt: descend the selected lineage for the
        # true introduction instead of blessing the merge commit.
        segments.append((segment_start, candidate))
        current = candidate_selected or candidate_parents[0]


def _segment_pyproject_commits(
    project_path: Path,
    start: str,
    stop: str | None,
    introduction: str,
    pyproject_path: str,
) -> list[tuple[str, ...]]:
    """Return one lineage segment's pyproject-touching commits, newest first.

    The range is explicit per segment (``stop..start`` for a segment
    above a restart merge, ``introduction^..start`` for the final
    segment) so a boundary commit that never touched the pyproject
    still bounds the scan, and commits from the unselected
    first-parent side below a restart merge never enter it.
    """
    if stop is not None:
        range_spec = f"{stop}..{start}"
    else:
        parents = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [  # noqa: S607 - PATH-resolved executable by design
                "git",
                "rev-list",
                "--parents",
                "-1",
                introduction,
            ],
            cwd=project_path,
            capture_output=True,
            text=True,
            check=False,
        )
        if parents.returncode != 0:
            raise OSError(
                "cannot read root pin history for the seal receipt: "
                f"{parents.stderr.strip()}"
            )
        range_spec = (
            f"{introduction}^..{start}" if len(parents.stdout.split()) > 1 else start
        )
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "log",
            "--first-parent",
            "--format=%H %P",
            range_spec,
            "--",
            pyproject_path,
        ],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise OSError(
            "cannot read root pin history for the seal receipt: "
            f"{result.stderr.strip()}"
        )
    return [tuple(line.split()) for line in result.stdout.splitlines() if line.strip()]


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


def _pin_values_of(blob: bytes) -> dict[str, Any]:
    """Return one module pyproject blob's lockstep pin values by distribution.

    Only the lockstep distributions' parsed values are provenance:
    an unrelated pin rewrite or an LF/CRLF-only conversion changes
    the blob without changing another distribution's value, so
    value identity — never whole-blob identity — decides which
    commit introduced a pin.  An unreadable or non-TOML blob
    carries no pins.
    """
    try:
        document = tomllib.loads(blob.decode("utf-8"))
    except UnicodeDecodeError, tomllib.TOMLDecodeError:
        return {}
    dependencies = _lockstep_dependencies(document)
    return {
        distribution: dependencies[distribution]
        for distribution in LOCKSTEP_DISTRIBUTIONS
        if distribution in dependencies
    }


def _pin_values_at(
    project_path: Path,
    sha: str,
    prefix: str,
    pyproject_rel: str,
    cache: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Return *sha*'s lockstep pin values, cached per commit.

    A readably absent module pyproject carries no pins; a recorded
    blob Git cannot read raises ``OSError`` so the proof classifies
    the history local-unreadable.
    """
    if sha not in cache:
        entry = _tree_entry_at(project_path, sha, prefix, pyproject_rel)
        if entry is None:
            cache[sha] = {}
        else:
            blob = _module_update_ownership._blob_bytes(project_path, entry[1])
            if blob is None:
                raise OSError(
                    f"cannot read recorded module pyproject at {sha} "
                    "for the seal receipt"
                )
            cache[sha] = _pin_values_of(blob)
    return cache[sha]


def _lineage_rows(
    project_path: Path,
    segments: list[tuple[str, str | None]],
    introduction: str,
    prefix: str,
    pyproject_rel: str,
) -> list[tuple[str, ...]]:
    """Return the unified pin walk for *segments*, boundaries retained.

    Each segment contributes its first-parent pyproject commits;
    the merge closing a segment (a receipt-switching stop the
    segment range excludes) is retained between segments with its
    parents, so the walk evaluates every boundary merge instead
    of skipping into a provisional carrier on either side of it.
    """
    lineage: list[tuple[str, ...]] = []
    for start, stop in segments:
        lineage.extend(
            _segment_pyproject_commits(
                project_path, start, stop, introduction, f"{prefix}/{pyproject_rel}"
            )
        )
        if stop is not None:
            parents = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                ["git", "rev-list", "--parents", "-1", stop],  # noqa: S607
                cwd=project_path,
                capture_output=True,
                text=True,
                check=False,
            )
            if parents.returncode != 0:
                raise OSError(
                    "cannot read segment boundary parents for the seal receipt: "
                    f"{parents.stderr.strip()}"
                )
            lineage.append(tuple(parents.stdout.split()))
    return lineage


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
    conjured its pin in resolution and selects none.  A merge with
    no recorded entry selects the first supplying parent in parent
    order.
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
    for parent in supplying:
        parent_entry = _state_entry_at(project_path, parent, module)
        if (
            parent_entry is not None
            and _installation_identity(parent_entry) == merge_identity
        ):
            return parent
    return None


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
    sits inside a temporary state absence, the descent instead
    walks the parent's own first-parent chain bounded by the
    caller's introduction: provenance continues on the actual
    supplying parent across the shared gap, and the candidate's
    recorded receipt still decides eligibility.  Only a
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
    fallback = supplying_introduction is None
    if fallback:
        chain_introduction = introduction
        chain_rows = _segment_pyproject_commits(
            project_path, parent, None, introduction, f"{prefix}/{pyproject_rel}"
        )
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
    if fallback:
        # Across an absence the receipt fields alone do not prove
        # continuity: the candidate must carry the selected
        # installation identity recorded at the caller's
        # introduction, or another installation's evidence would
        # prove this receipt.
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
) -> dict[str, tuple[Path, ...]]:
    """Return root wheels per distribution pin introduced on the lineage.

    Provenance binds per distribution to the parsed pin value: for
    each installed lockstep pin value, its introduction commit is
    the oldest commit of the current uninterrupted occurrence of
    that value on the selected installation lineage (the walk's
    first-parent segments, bounded by explicit ranges), and only
    that distribution's root wheel in the introduction commit's
    tree supplies reuse evidence for it.  An unrelated pin rewrite or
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
    found: dict[str, set[Path]] = {}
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
            found.setdefault(distribution, set()).add(wheels[distribution])
    return {
        distribution: tuple(sorted(paths, key=str))
        for distribution, paths in found.items()
    }
