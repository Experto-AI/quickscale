"""Recorded-evidence primitives for the seal receipt lineage.

Implementation detail of
:mod:`quickscale_cli.commands._module_update_lineage`: reads one
commit's recorded ``ModuleState`` entry (receipt match and
installation identity) and the per-segment pyproject history rows
the lineage walk decides on, without writing to the project.
"""

from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path
from typing import Any

import yaml

from quickscale_core.generator.runtime_pins import LOCKSTEP_DISTRIBUTIONS

import quickscale_cli.commands._module_update_index as _module_update_index
import quickscale_cli.commands._module_update_ownership as _module_update_ownership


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


def _recorded_entry_below_absence(
    project_path: Path, sha: str, module: str
) -> tuple[str, dict[str, Any]] | None:
    """Return the first recorded entry below *sha*'s leading state absence.

    ``None`` when *sha*'s first recorded entry has no readable
    absence above it, or no recorded entry exists below it.  The
    returned entry is the identity recorded immediately before
    the gap began.
    """
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "log",
            "--first-parent",
            "--format=%H %P",
            sha,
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
    saw_absence = False
    for line in result.stdout.splitlines():
        fields = line.split()
        if not fields:
            continue
        entry = _state_entry_at(project_path, fields[0], module)
        if entry is None:
            saw_absence = True
            continue
        return (fields[0], entry) if saw_absence else None
    return None


def _identity_seen_below(
    project_path: Path, sha: str, module: str, identity: dict[str, Any]
) -> bool:
    """Return whether *identity* is recorded below *sha* on any reachable chain.

    The candidate itself is skipped: a restoration of a previous
    installation repeats an identity recorded below the gap —
    including on a merged-away second parent that first-parent
    simplification would hide — while a fresh installation's
    identity appears only at and after its recording commit.
    """
    result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [  # noqa: S607 - PATH-resolved executable by design
            "git",
            "log",
            "--full-history",
            "--format=%H",
            sha,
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
    for line in result.stdout.splitlines():
        fields = line.split()
        if not fields or fields[0] == sha:
            continue
        entry = _state_entry_at(project_path, fields[0], module)
        if entry is not None and _installation_identity(entry) == identity:
            return True
    return False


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
