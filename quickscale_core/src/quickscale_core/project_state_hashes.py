"""Managed-file hashing and legacy ledger I/O for project state.

Owns the managed-file path constants, the SHA-256 helpers, and the
``file_hashes.yml`` compatibility ledger that the unified
:class:`~quickscale_core.project_state.ProjectStateManager` reads and writes.
The unified owner stays importable from ``quickscale_core.project_state``.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from quickscale_core.generator.analytics_assets import (
    READER_DECLARATION_RELATIVE_PATH,
    READER_IMPLEMENTATION_RELATIVE_PATH,
    READER_MANAGED_RELATIVE_PATHS,
    READER_SHIM_RELATIVE_PATH,
    analytics_path_at_candidate_bytes,
)
from quickscale_core.generator.ci_environment import CI_ENVIRONMENT_RELATIVE_PATH
from quickscale_core.generator.dev_proxy_routes import DEV_PROXY_ROUTES_RELATIVE_PATH
from quickscale_core.generator.island_entries import (
    ISLAND_ENTRIES_RELATIVE_PATH,
    ISLAND_SHIM_DIRECTORY,
)
from quickscale_core.generator.kit_styles import KIT_STYLES_RELATIVE_PATH
from quickscale_core.generator.operations_page import OPERATIONS_PAGE_RELATIVE_PATH
from quickscale_core.generator.tailwind_sources import TAILWIND_SOURCES_RELATIVE_PATH
from quickscale_core.generator.project_blocks import (
    REGION_MARKERS_PRESENT,
    REGIONS,
    ProjectBlockRegionError,
    inspect_project_block_regions,
    region_body_from_text,
)
from quickscale_core.project_state_records import ManagedFileHash
from quickscale_core.schema.state_schema import (
    ManagedFileRecord,
    ManagedRegionRecord,
    StateError,
)
from quickscale_core.utils.regular_file import (
    ProjectInputError,
    read_regular_bytes,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, MutableMapping

# File name for the separate managed-file hash ledger.
# Lives under .quickscale/ alongside state.yml and config.yml.
FILE_HASHES_FILENAME = "file_hashes.yml"

# Chunk size used when hashing managed files. 64 KiB keeps memory low and
# matches the I/O pattern of the small wiring files this writes to.
_HASH_CHUNK_SIZE = 65536

# Default managed wiring files produced by ``quickscale apply`` that we
# track for drift. Paths are repo-relative (forward slashes) to match the
# canonical layout emitted by ``write_managed_wiring``.
DEFAULT_MANAGED_WIRING_PATHS: tuple[str, ...] = (
    "settings/modules.py",
    "urls_modules.py",
)

#: Managed project files removed with the SPA.  A project
#: generated before the change still carries their hash records; the first
#: capture after adoption drops them so ``quickscale status`` stops reporting
#: drift for files that regeneration can never recreate.
RETIRED_MANAGED_PROJECT_PATHS: tuple[str, ...] = (
    "frontend/src/quickscaleSeam.d.ts",
    "frontend/src/quickscaleSeam.keys.ts",
    "frontend/src/quickscaleSeam.hooks.ts",
)

#: Package-relative directory holding module-declared managed outputs.
#: ``write_managed_wiring`` regenerates the whole directory, so every file in
#: it is QuickScale-managed: a local edit is drift, never an unmanaged extra.
MANAGED_OUTPUT_DIRECTORY = "quickscale_managed"

#: Byte-compiled caches are interpreter artifacts, not managed outputs.
_PYCACHE_DIRECTORY = "__pycache__"

# Default managed project files that ``quickscale apply`` regenerates outside
# the Python package, so they resolve against the project root rather than the
# package directory.  The CI environment file renders from each installed
# module's declared CI placeholders and the operations page from each installed
# module's declared operations text.  The Tailwind source list renders from
# the embedded module set, the UI kit stylesheet from the installed QuickScale
# version, and the dev-proxy route list from each installed module's declared
# URL mount.
DEFAULT_MANAGED_PROJECT_PATHS: tuple[str, ...] = (
    CI_ENVIRONMENT_RELATIVE_PATH,
    OPERATIONS_PAGE_RELATIVE_PATH,
    TAILWIND_SOURCES_RELATIVE_PATH,
    KIT_STYLES_RELATIVE_PATH,
    ISLAND_ENTRIES_RELATIVE_PATH,
    DEV_PROXY_ROUTES_RELATIVE_PATH,
    READER_IMPLEMENTATION_RELATIVE_PATH,
    READER_DECLARATION_RELATIVE_PATH,
    READER_SHIM_RELATIVE_PATH,
)


def _is_managed_output_file(path: Path, managed_root: Path) -> bool:
    """Return whether a file under the managed root is a generated output."""
    relative = path.relative_to(managed_root)
    if any(
        part == _PYCACHE_DIRECTORY or part.startswith(".") for part in relative.parts
    ):
        return False
    return path.suffix not in {".pyc", ".pyo"}


def resolve_managed_file_paths(package_name: str, project_path: Path) -> list[str]:
    """Return the repo-relative managed file paths of a generated project.

    The managed wiring files are package-relative; the managed project files
    are rooted at the project itself.  Every file a module wrote under
    ``<package>/quickscale_managed/`` is also resolved here: that directory is
    regenerated wholesale by ``write_managed_wiring``, so a file left in it is
    a QuickScale-managed output and a local edit must surface as drift.
    Byte-compiled caches and dot files are interpreter/tooling artifacts, not
    generated outputs.
    """
    paths = [
        f"{package_name}/{relative}" for relative in DEFAULT_MANAGED_WIRING_PATHS
    ] + list(DEFAULT_MANAGED_PROJECT_PATHS)
    managed_root = Path(project_path) / package_name / MANAGED_OUTPUT_DIRECTORY
    if managed_root.is_dir():
        paths.extend(
            path.relative_to(project_path).as_posix()
            for path in sorted(managed_root.rglob("*"))
            if path.is_file() and _is_managed_output_file(path, managed_root)
        )
    shim_root = Path(project_path) / ISLAND_SHIM_DIRECTORY
    if shim_root.is_dir():
        paths.extend(
            path.relative_to(project_path).as_posix()
            for path in sorted(shim_root.glob("*.ts"))
            if path.is_file()
        )
    return list(dict.fromkeys(paths))


def prune_retired_managed_records(
    managed_files: MutableMapping[str, ManagedFileRecord],
) -> None:
    """Drop hash records for the files the SPA retirement removed."""
    for retired in RETIRED_MANAGED_PROJECT_PATHS:
        managed_files.pop(retired, None)


def prune_stale_managed_output_records(
    managed_files: MutableMapping[str, ManagedFileRecord],
    project_path: Path,
    package_name: str,
) -> None:
    """Drop records for module outputs the regenerated directory no longer holds.

    ``quickscale_managed/`` is rewritten wholesale, so a removed module leaves
    hash records for files that are gone.  A missing recorded file would read
    as drift forever; the capture sites run this only after regeneration, when
    every remaining output is on disk.
    """
    prefixes = (
        f"{package_name}/{MANAGED_OUTPUT_DIRECTORY}/",
        f"{ISLAND_SHIM_DIRECTORY}/",
    )
    for path in [
        recorded
        for recorded in managed_files
        if recorded.startswith(prefixes)
        and not (Path(project_path) / recorded).is_file()
    ]:
        del managed_files[path]


def _region_key(relative_path: str, title: str) -> str:
    """Return the state mapping key for one managed region."""
    return f"{relative_path}::{title}"


def _region_body_digest(body: str) -> str:
    """Return the SHA-256 hex digest of one region body."""
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def record_managed_region_hashes(
    managed_regions: MutableMapping[str, ManagedRegionRecord],
    project_path: Path,
) -> dict[str, str]:
    """Record the current managed-region body hashes in applied state.

    Only the bytes between a region's marker pair are managed, so the record
    hashes the body rather than the whole user-owned file.  A file without a
    pair is left out of the record set: its one-time adoption is reported by
    ``quickscale status`` as a missing marker pair, and a record that can
    never match would read as drift forever.  A malformed pair is likewise
    left out; the region sync raises on it before capture runs, and the status
    surface reports it as ``markers_malformed``.
    """
    inspections = inspect_project_block_regions(project_path)
    present = {
        (inspection.relative_path, inspection.title)
        for inspection in inspections
        if inspection.state == REGION_MARKERS_PRESENT
    }
    fresh: dict[str, ManagedRegionRecord] = {}
    for region in REGIONS:
        if (region.relative_path, region.title) not in present:
            continue
        text = (Path(project_path) / region.relative_path).read_text(encoding="utf-8")
        body = region_body_from_text(text, region)
        if body is None:
            continue
        record = ManagedRegionRecord(
            path=region.relative_path,
            region=region.title,
            hash=_region_body_digest(body),
        )
        prior = managed_regions.get(record.key)
        if prior is not None and prior.hash == record.hash:
            # Unchanged body: keep the prior record (and its timestamp) so a
            # repeat capture over unchanged wiring is byte-identical.
            record = prior
        fresh[record.key] = record
    managed_regions.clear()
    managed_regions.update(fresh)
    return {record.key: record.hash for record in fresh.values()}


@dataclass(frozen=True)
class ManagedRegionDrift:
    """One managed region whose managed content no longer matches its record."""

    relative_path: str
    title: str
    state: str
    expected_hash: str | None = None


def detect_managed_region_drift(
    project_path: Path,
    managed_regions: MutableMapping[str, ManagedRegionRecord],
) -> list[ManagedRegionDrift]:
    """Return the managed regions that drifted since the last capture.

    A region is drifted when its file exists and:

    * the marker pair is absent (the file predates the region contract, so the
      sync cannot refresh it),
    * the marker pair is malformed (a half, duplicate, or out-of-order pair),
    * the current body hash differs from the recorded hash, or
    * the file cannot be read.

    A missing file, a user edit outside the markers, and a region with no
    record are not reported: the surrounding file is user-owned, and an
    absent file may be a deliberate removal.
    """
    base = Path(project_path)
    drifted: list[ManagedRegionDrift] = []
    for region in REGIONS:
        path = base / region.relative_path
        if not path.is_file():
            continue
        record = managed_regions.get(_region_key(region.relative_path, region.title))
        expected_hash = record.hash if record is not None else None
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            drifted.append(
                ManagedRegionDrift(
                    relative_path=region.relative_path,
                    title=region.title,
                    state="unreadable",
                    expected_hash=expected_hash,
                )
            )
            continue
        try:
            body = region_body_from_text(text, region)
        except ProjectBlockRegionError:
            drifted.append(
                ManagedRegionDrift(
                    relative_path=region.relative_path,
                    title=region.title,
                    state="markers_malformed",
                    expected_hash=expected_hash,
                )
            )
            continue
        if body is None:
            drifted.append(
                ManagedRegionDrift(
                    relative_path=region.relative_path,
                    title=region.title,
                    state="markers_missing",
                    expected_hash=expected_hash,
                )
            )
            continue
        if record is not None and _region_body_digest(body) != record.hash:
            drifted.append(
                ManagedRegionDrift(
                    relative_path=region.relative_path,
                    title=region.title,
                    state="modified",
                    expected_hash=record.hash,
                )
            )
    return drifted


def region_refresh_pending(
    project_path: Path,
    managed_regions: MutableMapping[str, ManagedRegionRecord],
) -> bool:
    """Return whether a present managed region needs the sync to refresh it.

    The caller is a no-delta ``quickscale apply`` deciding whether a plain run
    has region work to do.  A region is pending when its file has a
    complete marker pair and either no recorded body hash yet (a project
    generated before region capture, or a marker pair the operator just
    added) or a body that differs from the recorded hash.  A file without a
    pair is not pending: the sync cannot refresh it, and ``quickscale status``
    already reports the one-time marker-pair adoption.  A malformed pair is
    likewise left to the sync's explicit failure.
    """
    base = Path(project_path)
    for region in REGIONS:
        path = base / region.relative_path
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        try:
            body = region_body_from_text(text, region)
        except ProjectBlockRegionError:
            continue
        if body is None:
            continue
        record = managed_regions.get(_region_key(region.relative_path, region.title))
        if record is None or _region_body_digest(body) != record.hash:
            return True
    return False


def refused_analytics_paths(project_path: Path) -> tuple[str, ...]:
    """Return existing analytics files whose bytes differ from the candidate."""
    project_path = Path(project_path)
    return tuple(
        relative
        for relative in READER_MANAGED_RELATIVE_PATHS
        if (project_path / relative).is_file()
        and not analytics_path_at_candidate_bytes(project_path, relative)
    )


def pop_refused_analytics_records(
    managed_files: MutableMapping[str, ManagedFileRecord],
    project_path: Path,
    hashes: dict[str, str] | None = None,
) -> None:
    """Exclude refused analytics paths from capture and pop their records.

    A managed analytics path present at bytes other than the candidate
    shipped bytes was refused by the writer (or never adopted); neither
    the fresh hash nor any prior record may stand for it, so refused
    bytes gain no hash entry and no drift baseline. Absent files keep
    any record, so a deleted managed file still reports as drift.
    """
    for relative_path in refused_analytics_paths(project_path):
        if hashes is not None:
            hashes.pop(relative_path, None)
        managed_files.pop(relative_path, None)


def record_managed_file_hashes(
    managed_files: MutableMapping[str, ManagedFileRecord],
    project_path: Path,
    package_name: str,
    *,
    managed_regions: MutableMapping[str, ManagedRegionRecord] | None = None,
) -> dict[str, str]:
    """Record the current managed-file hashes in applied state.

    Apply, update, remove, and contract adoption all funnel through this
    function, so every path that rewrites the managed files refreshes the same
    record set under the same rules.  Stale module outputs are pruned before
    the new records land, so a removal does not leave a permanent drift
    warning for a file the regeneration just deleted.  When *managed_regions*
    is supplied, the same funnel refreshes every marker-paired region body's
    hash record.
    """
    hashes = compute_file_hashes(
        project_path, resolve_managed_file_paths(package_name, project_path)
    )
    # Refusal-safe analytics cutover: a managed analytics path whose
    # on-disk bytes are not the candidate shipped bytes was refused by
    # the writer (or never adopted), so capture excludes it and pops any
    # prior record — refused bytes never gain a hash entry or a drift
    # baseline. Byte equality re-derives the refusal at every capture
    # site, including a staged resume that skipped the wiring write.
    pop_refused_analytics_records(managed_files, project_path, hashes)
    prune_stale_managed_output_records(managed_files, project_path, package_name)
    prune_retired_managed_records(managed_files)
    for path, digest in hashes.items():
        prior = managed_files.get(path)
        if prior is not None and prior.hash == digest:
            # Unchanged content: keep the prior record (and its timestamp)
            # so a repeat capture over unchanged wiring is byte-identical.
            continue
        managed_files[path] = ManagedFileRecord(path=path, hash=digest)
    if managed_regions is not None:
        record_managed_region_hashes(managed_regions, project_path)
    return hashes


def hash_managed_file(file_path: Path) -> str:
    """Return the SHA-256 hex digest of a single managed file.

    Args:
        file_path: Absolute path to the file to hash.

    Returns:
        Hex digest string.

    Raises:
        FileNotFoundError: If the file does not exist.
        OSError: For any other I/O error reading the file.

    """
    sha = hashlib.sha256()
    with open(file_path, "rb") as handle:
        for chunk in iter(lambda: handle.read(_HASH_CHUNK_SIZE), b""):
            sha.update(chunk)
    return sha.hexdigest()


def compute_file_hashes(
    project_path: Path,
    file_paths: Iterable[str],
) -> dict[str, str]:
    """Compute SHA-256 hashes for the given managed files.

    Args:
        project_path: Root of the generated project.
        file_paths: Iterable of repo-relative paths to managed files.

    Returns:
        Mapping of repo-relative path to hex digest. Paths whose files do
        not exist are simply omitted from the result (callers should
        treat missing managed files as drift).

    """
    hashes: dict[str, str] = {}
    base = Path(project_path)
    for raw_path in file_paths:
        # Normalize to forward-slash repo-relative form for stable keys.
        normalized = str(raw_path).replace("\\", "/").lstrip("/")
        if not normalized:
            continue
        candidate = base / normalized
        if not candidate.is_file():
            continue
        hashes[normalized] = hash_managed_file(candidate)
    return hashes


def _read_managed_file_hashes(project_path: Path) -> dict[str, ManagedFileHash]:
    """Load the managed-file hash ledger from disk, if present."""
    hashes_path = Path(project_path) / ".quickscale" / FILE_HASHES_FILENAME
    try:
        payload = read_regular_bytes(hashes_path)
    except ProjectInputError as error:
        raise StateError(f"Unable to read {FILE_HASHES_FILENAME}: {error}") from error
    if payload is None:
        return {}

    return parse_managed_file_hashes(payload)


def parse_managed_file_hashes(payload: bytes) -> dict[str, ManagedFileHash]:
    """Parse the managed-file hash ledger from already-read bytes."""
    try:
        data = yaml.safe_load(payload.decode("utf-8")) or {}
    except yaml.YAMLError as error:
        raise StateError(f"Failed to parse {FILE_HASHES_FILENAME}: {error}") from error

    if not isinstance(data, dict):
        return {}

    files_section = data.get("files")
    if not isinstance(files_section, list):
        return {}

    hashes: dict[str, ManagedFileHash] = {}
    for entry in files_section:
        if not isinstance(entry, dict):
            continue
        try:
            record = ManagedFileHash.from_dict(entry)
        except KeyError, TypeError, ValueError:
            continue
        hashes[record.path] = record
    return hashes


def _write_managed_file_hashes(
    project_path: Path,
    hashes: dict[str, ManagedFileHash],
) -> None:
    """Persist the managed-file hash ledger to disk atomically."""
    base = Path(project_path)
    target_dir = base / ".quickscale"
    target_path = target_dir / FILE_HASHES_FILENAME

    payload = {
        "version": "1",
        "files": [record.to_dict() for record in hashes.values()],
    }

    target_dir.mkdir(parents=True, exist_ok=True)
    temp_path = target_path.with_suffix(".tmp")
    try:
        with open(temp_path, "w") as handle:
            yaml.dump(payload, handle, default_flow_style=False, sort_keys=False)
        temp_path.replace(target_path)
    except Exception:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass
        raise
