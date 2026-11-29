"""Removal-side dependency cleanup for embedded modules.

The remove transaction resolves the module's Poetry package name and install
path before deleting its tree, prunes only the managed path dependency, and
refreshes ``poetry.lock`` inside the same rollback boundary.  The lock refresh
reuses the module-update helper so both commands report the same diagnostics,
but it runs against an isolated copy of the project: a hard-killed parent can
leave the Poetry child alive, and that child must only ever write the copy.
The verified lockfile is published into the live project afterwards, under the
project lock.
"""

from __future__ import annotations

import os
import secrets
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import click

import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._remove_recovery as _remove_recovery
import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_cli.utils._dependency_write as _dependency_write


@dataclass(frozen=True)
class ManagedModuleDependency:
    """The Poetry package identity of an embedded module before deletion.

    ``package_name`` is ``None`` when the module tree is already absent; the
    former module root is then the only identity left for a path match.
    """

    package_name: str | None
    install_path: Path


# Build output, VCS data and the recovery store never participate in Poetry's
# resolution, and copying them would make the isolated refresh slow or recurse
# into the removal transaction's own staged tree.  The supported local-wheel
# cache under ``.quickscale/wheels/`` is a resolution input and stays in the
# copy.
_LOCK_REFRESH_HEAVY_NAMES = frozenset(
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
        "frontend",
    }
)
_LOCK_REFRESH_STATE_SKIPS = frozenset(
    {
        "remove-recovery",
        "backups",
        "apply-recovery.yml",
        "update-journal.yml",
        "update-journal.yml.tmp",
    }
)


def _lock_refresh_ignore(project_path: Path) -> Callable[[str, list[str]], set[str]]:
    """Ignore build output and recovery debris, keeping the wheel cache."""
    state_root = (project_path / ".quickscale").resolve()

    def ignore(directory: str, names: list[str]) -> set[str]:
        base = Path(directory)
        ignored = {name for name in names if name in _LOCK_REFRESH_HEAVY_NAMES}
        try:
            is_state_root = base.resolve() == state_root
        except OSError:
            is_state_root = False
        if is_state_root:
            ignored.update(
                name
                for name in names
                if name in _LOCK_REFRESH_STATE_SKIPS or name.endswith(".lock")
            )
        return ignored

    return ignore


def _resolve_managed_module_dependency(
    project_path: Path, module_name: str
) -> ManagedModuleDependency:
    """Resolve the module's package name and managed install path.

    A tree that already disappeared still resolves to its conventional module
    root, and an unreadable module ``pyproject.toml`` keeps the same root
    identity: either way, a dependency path inside the removed tree is still
    pruned while a user replacement elsewhere survives.
    """
    module_root = project_path / "modules" / module_name
    try:
        identity = _dependency_io.resolve_embedded_module_dependency_identity(
            project_path, module_name
        )
    except _dependency_io.DependencySyncError:
        return ManagedModuleDependency(
            package_name=None,
            install_path=module_root,
        )
    if identity is None:
        return ManagedModuleDependency(
            package_name=None,
            install_path=module_root,
        )

    package_name, install_path = identity
    return ManagedModuleDependency(
        package_name=package_name,
        install_path=install_path,
    )


def _remove_managed_module_dependency(
    project_path: Path,
    dependency: ManagedModuleDependency,
) -> bool:
    """Remove the module's managed path dependency from ``pyproject.toml``."""
    return _dependency_write._remove_managed_module_path_dependency(
        project_path,
        dependency.package_name,
        dependency.install_path,
    )


def _refresh_poetry_lock(project_path: Path) -> tuple[bool, bytes | None]:
    """Refresh ``poetry.lock`` in an isolated copy and return changed bytes.

    The copy contains the project metadata, package directory and embedded
    modules; build output, VCS data and the removal store are excluded.  The
    returned payload is the verified lockfile to publish, or ``None`` when the
    lock did not change (or the project has no ``pyproject.toml``).
    """
    pyproject_path = project_path / "pyproject.toml"
    if not pyproject_path.exists():
        click.echo("  • No pyproject.toml detected; skipping poetry.lock refresh.")
        return True, None
    lock_path = project_path / "poetry.lock"
    if lock_path.is_symlink():
        click.secho(
            "❌ poetry.lock is a symbolic link. Replace it with a regular file "
            "before removing modules.",
            fg="red",
            err=True,
        )
        return False, None

    click.echo("\n📦 Refreshing poetry.lock in an isolated copy...")
    try:
        with TemporaryDirectory(prefix="quickscale-remove-lock-") as temp_dir:
            isolated = Path(temp_dir) / "project"
            shutil.copytree(
                project_path,
                isolated,
                ignore=_lock_refresh_ignore(project_path),
                symlinks=True,
            )
            _remove_recovery.relocate_internal_symlinks(isolated, project_path)
            if not _module_update_io._refresh_update_lockfile(isolated):
                return False, None
            isolated_lock = isolated / "poetry.lock"
            if not isolated_lock.exists():
                return True, None
            payload = isolated_lock.read_bytes()
    except (OSError, shutil.Error) as error:
        click.secho(
            f"❌ Failed to prepare the isolated poetry.lock refresh: {error}",
            fg="red",
            err=True,
        )
        click.echo(
            "💡 Resolve the filesystem error, then run 'poetry lock' in the project.",
            err=True,
        )
        return False, None

    live_lock = lock_path
    try:
        if live_lock.exists() and live_lock.read_bytes() == payload:
            click.secho("  ✅ poetry.lock unchanged", fg="green")
            return True, None
    except OSError as error:
        click.secho(f"❌ Failed to read poetry.lock: {error}", fg="red", err=True)
        return False, None
    return True, payload


def _publish_poetry_lock(project_path: Path, payload: bytes) -> None:
    """Publish the verified isolated lockfile with one atomic replacement."""
    path = project_path / "poetry.lock"
    publication = project_path / ".quickscale" / "remove-recovery" / "publication"
    publication.mkdir(parents=True, exist_ok=True)
    temp_path = publication / f"{secrets.token_hex(8)}-file"
    try:
        temp_path.write_bytes(payload)
        os.replace(temp_path, path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
