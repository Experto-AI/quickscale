"""Atomic publication helpers for the journaled module update.

Implementation detail of :mod:`quickscale_cli.commands._module_update_io`.
Every tracked replacement is prepared as a complete stage under the owning
transaction's staging root, its intended image is recorded by the caller, and
the verified bytes replace the live path atomically.  A directory swap moves the
old tree into the transaction's discard area before the staged tree moves in, so
an interruption leaves the baseline, a recorded image or an absent path rather
than a half-written tree.
"""

from __future__ import annotations

import os
import secrets
import shutil
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

import quickscale_cli.commands._module_update_ownership as _module_update_ownership
from quickscale_core.generator.analytics_assets import (
    READER_MANAGED_RELATIVE_PATHS,
    READER_OVERRIDES_RELATIVE_PATH,
    candidate_analytics_bytes,
    known_analytics_bytes,
)
from quickscale_core.generator.island_entries import ISLAND_SHIM_DIRECTORY
from quickscale_core.generator.project_blocks import managed_region_paths
import quickscale_core.project_state_hashes as _project_state_hashes

_READER_INPUT_PATHS = (*READER_MANAGED_RELATIVE_PATHS, READER_OVERRIDES_RELATIVE_PATH)

#: Build output, VCS data and the update transaction's own transient data are
#: not regeneration inputs.  The supported local-wheel cache stays visible to
#: Poetry, and ``frontend/`` stays because the managed Vite files live there.
_WIRING_REFRESH_HEAVY_NAMES = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        "node_modules",
        "htmlcov",
        ".pytest_cache",
        "static",
        "media",
        "dist",
        "build",
    }
)


def _remove_update_path(path: Path) -> None:
    """Remove a file or directory if it exists."""
    if path.is_symlink():
        path.unlink()
        return
    if not path.exists():
        return

    if path.is_dir():
        shutil.rmtree(path)
        return

    path.unlink()


def _wiring_refresh_ignore(
    project_path: Path,
) -> Callable[[str, list[str]], set[str]]:
    """Ignore build output and the transaction's own transient state in a copy."""
    state_root = (project_path / ".quickscale").resolve()

    def ignore(directory: str, names: list[str]) -> set[str]:
        base = Path(directory)
        ignored = {name for name in names if name in _WIRING_REFRESH_HEAVY_NAMES}
        try:
            is_state_root = base.resolve() == state_root
        except OSError:
            is_state_root = False
        if is_state_root:
            # Keep the applied state, the desired state and the supported
            # local-wheel cache; every other child is transient transaction
            # data, a backup cache or a lock.
            ignored.update(
                name
                for name in names
                if name not in {"state.yml", "config.yml", "wheels"}
            )
        return ignored

    return ignore


def _wiring_publication_paths(project_package: str) -> list[str]:
    """Return every project-relative path managed-wiring regeneration writes."""
    package_root = Path(project_package)
    paths = [
        (package_root / "settings" / "modules.py").as_posix(),
        (package_root / "urls_modules.py").as_posix(),
        (package_root / "quickscale_managed").as_posix(),
        ISLAND_SHIM_DIRECTORY,
        *_project_state_hashes.DEFAULT_MANAGED_PROJECT_PATHS,
        # The user-owned overrides file joins neither managed hash set, but
        # wiring regeneration creates it when absent, so publication must
        # carry a newly created copy back to the live project.
        READER_OVERRIDES_RELATIVE_PATH,
        *managed_region_paths(),
        ".env",
    ]
    return list(dict.fromkeys(paths))


def _unchanged_linked_analytics_path(live: Path, staged: Path, relative: str) -> bool:
    """Keep live analytics links unless regeneration needs new referent bytes."""
    if relative not in _READER_INPUT_PATHS or not live.is_symlink():
        return False
    if live.is_file() and staged.is_file() and live.read_bytes() == staged.read_bytes():
        return True
    raise _linked_analytics_error(relative)


def _linked_analytics_error(relative: str) -> ValueError:
    return ValueError(
        f"Cannot regenerate linked analytics file {relative!r} in a module update. "
        "Replace the link with a regular file containing the intended bytes "
        "or remove the dangling link, then retry."
    )


def _validate_linked_analytics_inputs(project_path: Path) -> None:
    """Refuse linked inputs needing writes before a module update is journaled."""
    root = project_path.resolve()
    candidates = candidate_analytics_bytes()
    for relative in _READER_INPUT_PATHS:
        source = project_path / relative
        if not source.is_symlink():
            continue
        if not source.is_file() or not source.resolve().is_relative_to(root):
            raise _linked_analytics_error(relative)
        if relative in candidates:
            data = source.read_bytes()
            if data != candidates[relative] and data in known_analytics_bytes(relative):
                raise _linked_analytics_error(relative)


def _seed_omitted_analytics_inputs(project_path: Path, source: Path) -> None:
    """Keep ignored link referent bytes visible to the isolated renderer."""
    for relative in _READER_INPUT_PATHS:
        live, staged = project_path / relative, source / relative
        if not live.is_symlink() or staged.is_file():
            continue
        if not staged.parent.resolve().is_relative_to(source.resolve()):
            raise _linked_analytics_error(relative)
        # Materialize only the isolated input. The publication check
        # compares its rendered bytes to the live input and never replaces
        # the live link or writes to its omitted referent.
        staged.parent.mkdir(parents=True, exist_ok=True)
        staged.unlink(missing_ok=True)
        shutil.copy2(live, staged)


def _publish_update_bytes(
    project_path: Path,
    staging_root: Path | None,
    relative: str,
    payload: bytes,
) -> None:
    """Publish *payload* at *relative* with one atomic replacement."""
    target = project_path / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if staging_root is not None:
        publication = staging_root / "publish"
        publication.mkdir(parents=True, exist_ok=True)
        temp = publication / f"{secrets.token_hex(8)}-{target.name}"
    else:
        temp = target.parent / f".{target.name}.{secrets.token_hex(8)}.tmp"
    try:
        mode = target.stat().st_mode & 0o777
    except FileNotFoundError:
        mode = None
    try:
        with temp.open("wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            # Preserve the user-owned file's mode (including an executable bit)
            # across the atomic replacement.
            os.chmod(temp, mode)
        os.replace(temp, target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _discard_wiring_path(live: Path, staging_root: Path | None) -> None:
    """Remove a live path, moving a directory aside before deleting it."""
    if not live.is_dir() or live.is_symlink():
        live.unlink(missing_ok=True)
        return
    if staging_root is not None:
        discard_root = staging_root / "discard"
        discard_root.mkdir(parents=True, exist_ok=True)
        discarded = discard_root / secrets.token_hex(8)
    else:
        discarded = live.parent / f".{live.name}.{secrets.token_hex(8)}.discard"
    os.replace(live, discarded)
    _remove_update_path(discarded)


def _publish_wiring_path(
    project_path: Path,
    staging_root: Path | None,
    relative: str,
    staged: Path,
) -> None:
    """Publish one staged wiring file or tree, or its intended absence."""
    live = project_path / relative
    if not staged.exists() and not staged.is_symlink():
        if relative != ".env":
            _discard_wiring_path(live, staging_root)
        return
    if staged.is_dir() and not staged.is_symlink():
        live.parent.mkdir(parents=True, exist_ok=True)
        if live.exists() or live.is_symlink():
            _discard_wiring_path(live, staging_root)
        try:
            os.replace(staged, live)
        except OSError:
            if staging_root is not None:
                # A journaled publication never falls back to a live copy: the
                # live path is absent and the transaction stage still holds the
                # complete tree for the next retry.
                raise
            # A direct caller without a transaction stage can run the copy on
            # another filesystem; publish the prepared tree as a unit.
            shutil.copytree(staged, live, symlinks=True)
            shutil.rmtree(staged)
        return
    live.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(staged, live)
        return
    except OSError:
        if staged.is_symlink():
            raise
        _publish_update_bytes(project_path, staging_root, relative, staged.read_bytes())


def _prepare_wiring_source_root(
    staging_root: Path | None,
) -> tuple[Path, TemporaryDirectory | None]:
    """Return the isolated regeneration source root and its tempdir owner."""
    if staging_root is not None:
        staging_root.mkdir(parents=True, exist_ok=True)
        source = staging_root / "source"
        if source.exists():
            shutil.rmtree(source)
        source.parent.mkdir(parents=True, exist_ok=True)
        return source, None
    source_dir = TemporaryDirectory(prefix="quickscale-update-wiring-source-")
    return Path(source_dir.name) / "project", source_dir


def _collect_wiring_publications(
    project_path: Path,
    source: Path,
    paths: list[str],
) -> list[tuple[str, Path, str]]:
    """Return the staged wiring paths whose digest differs from the live path."""
    publications: list[tuple[str, Path, str]] = []
    for relative in paths:
        staged = source / relative
        live = project_path / relative
        if relative == ".env" and not staged.exists():
            continue
        if _unchanged_linked_analytics_path(live, staged, relative):
            continue
        staged_digest = _module_update_ownership._path_digest(staged)
        live_digest = _module_update_ownership._path_digest(live)
        if staged_digest == live_digest:
            continue
        publications.append((relative, staged, staged_digest))
    return publications
