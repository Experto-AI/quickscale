"""Removal-side dependency cleanup for embedded modules.

The remove transaction resolves the module's Poetry package name and install
path before deleting its tree, prunes only the managed path dependency, and
refreshes ``poetry.lock`` inside the same rollback boundary.  The lock refresh
reuses the module-update helper so both commands report the same diagnostics.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import quickscale_cli.commands._module_update_io as _module_update_io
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


def _refresh_poetry_lock(project_path: Path) -> bool:
    """Refresh ``poetry.lock`` with the update path's diagnostics."""
    return _module_update_io._refresh_update_lockfile(project_path)
