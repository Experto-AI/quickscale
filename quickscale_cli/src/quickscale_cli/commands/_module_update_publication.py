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

from quickscale_core.generator.island_entries import ISLAND_SHIM_DIRECTORY
from quickscale_core.generator.project_blocks import managed_region_paths
import quickscale_core.project_state_hashes as _project_state_hashes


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
        *managed_region_paths(),
        ".env",
    ]
    return list(dict.fromkeys(paths))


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
    if not staged.exists():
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
        _publish_update_bytes(project_path, staging_root, relative, staged.read_bytes())
