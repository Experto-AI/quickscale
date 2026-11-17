"""Remove command for removing embedded modules

Implements `quickscale remove <module>` - removes an embedded module from a project
"""

import copy
import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import click

from quickscale_cli.cli_help import QuickScaleCommand
from quickscale_core.generator.island_entries import ISLAND_SHIM_DIRECTORY
from quickscale_core.generator.project_blocks import managed_region_paths
from quickscale_core.schema.config_schema import (
    QuickScaleConfig,
    generate_yaml,
    validate_config,
)
from quickscale_core.schema.state_schema import (
    QuickScaleState,
    StateManager,
)
import quickscale_core.project_state_hashes as _project_state_hashes
from quickscale_cli.utils.module_wiring_manager import regenerate_managed_wiring
from quickscale_core.config.module_config import (
    load_config as load_legacy_module_config,
)
from quickscale_core.advisory_lock import (
    AdvisoryLock,
    AdvisoryLockContentionError,
)
import quickscale_core.utils.git_errors as _git_errors
import quickscale_core.utils.git_naming as _git_naming
from quickscale_cli.commands.remove_output import (
    _log_step_result,
    _show_module_not_found_error,
    _show_removal_warning,
    _show_success_message,
)
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._remove_dependency as _remove_dependency
import quickscale_cli.commands.interaction as _interaction
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.utils.theme_validation import (
    ThemeValidationError,
    validate_theme_preflight,
)


@dataclass(frozen=True)
class PathSnapshot:
    """Filesystem snapshot used to roll back remove mutations."""

    path: Path
    backup_path: Path | None
    existed: bool
    is_dir: bool


@dataclass(frozen=True)
class RemovalPlan:
    """Validated removal plan built before any mutation occurs."""

    state: QuickScaleState | None
    updated_state: QuickScaleState | None
    state_needs_update: bool
    qs_config: QuickScaleConfig | None
    updated_qs_config: QuickScaleConfig | None
    config_needs_update: bool
    legacy_tracking_needs_update: bool
    project_package: str
    remaining_modules: list[str]
    managed_dependency: _remove_dependency.ManagedModuleDependency | None


def _load_quickscale_config(project_path: Path) -> QuickScaleConfig | None:
    """Strictly load quickscale.yml when present."""
    config_path = project_path / "quickscale.yml"
    if not config_path.exists():
        return None

    try:
        return validate_config(config_path.read_text())
    except Exception as error:
        raise click.ClickException(f"Failed to load quickscale.yml: {error}") from error


def _load_state(
    project_path: Path, state_manager: StateManager
) -> QuickScaleState | None:
    """Load ``.quickscale/state.yml`` with legacy read-through import.

    Uses :meth:`ProjectStateManager.load_state` so that non-consolidated
    projects (pre-M2 state without ``prefix``/``branch``/``installed_at``
    tracking fields) have their surviving module metadata materialised
    from legacy ``config.yml`` before the removal save.  Without this,
    the post-remove ``flush_empty_consolidated_sections`` can write
    explicit empty consolidated markers that suppress the legacy
    read-through import on later loads, losing tracking for surviving
    modules and breaking subsequent ``update``/``push`` flows.
    """
    del state_manager
    try:
        return ProjectStateManager(project_path).load_state()
    except Exception as error:
        raise click.ClickException(
            f"Failed to load .quickscale/state.yml: {error}"
        ) from error


def _load_legacy_tracking(project_path: Path) -> set[str]:
    """Strictly load legacy module tracking when present."""
    # F-EXCEPTION: F12.2
    # Pre-M2 projects may still carry module-tracking metadata in legacy
    # .quickscale/config.yml. Remove keeps this bounded compatibility read so
    # rollback-safe planning can preserve that data until consolidated state is universal.
    try:
        legacy_config = load_legacy_module_config(project_path)
    except Exception as error:
        raise click.ClickException(
            f"Failed to load .quickscale/config.yml: {error}"
        ) from error

    return set(legacy_config.modules.keys())


def _resolve_project_package(
    qs_config: QuickScaleConfig | None,
    state: QuickScaleState | None,
) -> str:
    """Resolve the generated project package from strict preflight inputs."""
    if qs_config is not None:
        return qs_config.project.package

    if state is not None:
        return state.project.package

    raise click.ClickException(
        "Unable to resolve project identity. Expected quickscale.yml or "
        ".quickscale/state.yml with project.slug and project.package."
    )


def _build_updated_quickscale_config(
    qs_config: QuickScaleConfig | None,
    module_name: str,
) -> tuple[QuickScaleConfig | None, bool]:
    """Return the updated desired config plus whether a write is required."""
    if qs_config is None:
        return None, False

    updated_config = copy.deepcopy(qs_config)
    removed = updated_config.modules.pop(module_name, None) is not None
    return updated_config, removed


def _build_updated_state(
    state: QuickScaleState | None,
    module_name: str,
) -> tuple[QuickScaleState | None, bool]:
    """Return the updated applied state plus whether a write is required."""
    if state is None:
        return None, False

    updated_state = copy.deepcopy(state)
    removed = updated_state.modules.pop(module_name, None) is not None
    return updated_state, removed


def _validate_module_name(module_name: str) -> None:
    """Reject a name that is not a bare module slug.

    The same slug rule gates split refs and module directories, so a value
    that could traverse or escape ``modules/`` never reaches a path join.
    """
    try:
        _git_naming.validate_module_name(module_name)
    except _git_errors.GitError as error:
        raise click.BadParameter(
            f"invalid module name {module_name!r}: {error}",
            param_hint="MODULE_NAME",
        ) from error


def _validated_module_path(project_path: Path, module_name: str) -> Path:
    """Return ``<project>/modules/<name>`` after pattern and containment checks."""
    _validate_module_name(module_name)
    modules_root = (project_path / "modules").resolve()
    module_path = (modules_root / module_name).resolve()
    if module_path.parent != modules_root:
        raise click.BadParameter(
            f"module {module_name!r} resolves outside the project's modules directory",
            param_hint="MODULE_NAME",
        )
    return project_path / "modules" / module_name


def _discover_embedded_modules(project_path: Path) -> set[str]:
    """Discover embedded module directories present on disk."""
    modules_dir = project_path / "modules"
    if not modules_dir.exists():
        return set()

    return {
        path.name
        for path in modules_dir.iterdir()
        if path.is_dir() and not path.name.startswith(".")
    }


def _remaining_modules_after_removal(
    project_path: Path,
    state: QuickScaleState | None,
    removed_module: str,
) -> list[str]:
    """Compute remaining installed modules after removing a module."""
    remaining_modules: set[str] = set()
    if state is not None:
        remaining_modules.update(state.modules.keys())

    remaining_modules.update(_discover_embedded_modules(project_path))
    remaining_modules.discard(removed_module)
    return sorted(remaining_modules)


def _managed_wiring_paths(project_path: Path, project_package: str) -> list[Path]:
    """Return managed wiring artifacts that remove may mutate."""
    package_dir = project_path / project_package
    return [
        package_dir / "settings" / "modules.py",
        package_dir / "urls_modules.py",
        package_dir / "quickscale_managed",
        project_path / ISLAND_SHIM_DIRECTORY,
        *(
            project_path / relative
            for relative in _project_state_hashes.DEFAULT_MANAGED_PROJECT_PATHS
        ),
    ]


def _remove_path(path: Path) -> None:
    """Remove a file or directory if it exists."""
    if not path.exists():
        return

    if path.is_dir():
        shutil.rmtree(path)
        return

    path.unlink()


def _snapshot_path(path: Path, backup_root: Path, label: str) -> PathSnapshot:
    """Snapshot a file or directory before mutating it."""
    if not path.exists():
        return PathSnapshot(path=path, backup_path=None, existed=False, is_dir=False)

    backup_path = backup_root / label
    if path.is_dir():
        shutil.copytree(path, backup_path)
        return PathSnapshot(
            path=path, backup_path=backup_path, existed=True, is_dir=True
        )

    backup_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup_path)
    return PathSnapshot(path=path, backup_path=backup_path, existed=True, is_dir=False)


def _restore_snapshot(snapshot: PathSnapshot) -> None:
    """Restore a single file or directory snapshot."""
    if not snapshot.existed:
        _remove_path(snapshot.path)
        return

    if snapshot.backup_path is None:
        raise RuntimeError(f"Missing rollback payload for {snapshot.path}")

    _remove_path(snapshot.path)
    if snapshot.is_dir:
        shutil.copytree(snapshot.backup_path, snapshot.path)
        return

    snapshot.path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(snapshot.backup_path, snapshot.path)


def _restore_snapshots(snapshots: list[PathSnapshot]) -> None:
    """Restore all recorded snapshots in reverse mutation order."""
    for snapshot in reversed(snapshots):
        _restore_snapshot(snapshot)


def _record_mutation_snapshots(
    project_path: Path,
    module_name: str,
    plan: RemovalPlan,
    backup_root: Path,
) -> list[PathSnapshot]:
    """Snapshot every artifact this remove slice may mutate."""
    snapshot_targets: list[tuple[str, Path]] = [
        ("module-dir", _validated_module_path(project_path, module_name)),
        (
            "managed-settings-modules",
            project_path / plan.project_package / "settings" / "modules.py",
        ),
        (
            "managed-urls-modules",
            project_path / plan.project_package / "urls_modules.py",
        ),
        ("managed-package", project_path / plan.project_package / "quickscale_managed"),
        ("managed-island-shims", project_path / ISLAND_SHIM_DIRECTORY),
        *(
            (f"managed-project-{index}", project_path / relative)
            for index, relative in enumerate(
                _project_state_hashes.DEFAULT_MANAGED_PROJECT_PATHS
            )
        ),
        *(
            (f"module-region-{index}", project_path / relative)
            for index, relative in enumerate(managed_region_paths())
        ),
        ("pyproject-toml", project_path / "pyproject.toml"),
        ("poetry-lock", project_path / "poetry.lock"),
        ("dotenv", project_path / ".env"),
    ]

    if plan.config_needs_update:
        snapshot_targets.append(("quickscale-yml", project_path / "quickscale.yml"))
    if plan.state_needs_update:
        snapshot_targets.append(("state-yml", state_manager_path(project_path)))
    if plan.legacy_tracking_needs_update:
        # F-EXCEPTION: F12.2
        # While pre-M2 compatibility tracking still exists, keep a rollback
        # snapshot of legacy .quickscale/config.yml so remove does not strand
        # the compatibility ledger during the M2 sunset window.
        snapshot_targets.append(("legacy-config-yml", legacy_config_path(project_path)))

    return [
        _snapshot_path(path, backup_root, label) for label, path in snapshot_targets
    ]


def state_manager_path(project_path: Path) -> Path:
    """Return .quickscale/state.yml path."""
    return project_path / ".quickscale" / "state.yml"


def legacy_config_path(project_path: Path) -> Path:
    """Return .quickscale/config.yml path."""
    return project_path / ".quickscale" / "config.yml"


def _update_quickscale_yml(
    project_path: Path,
    updated_config: QuickScaleConfig | None,
) -> None:
    """Persist the updated desired configuration."""
    if updated_config is None:
        return

    config_path = project_path / "quickscale.yml"
    config_path.write_text(generate_yaml(updated_config))


def _refuse_pending_update_journal(project_path: Path) -> None:
    """Refuse removal while an interrupted update owns the module set.

    The next ``quickscale update`` restores the journal's pre-removal baseline,
    so a removal that ran while the journal was pending would be silently
    undone by that resume.

    Raises:
        click.ClickException: When an update journal is pending.
    """
    if _module_update_journal._update_journal_path(project_path).exists():
        raise click.ClickException(
            "An interrupted module update is pending. Run 'quickscale update' "
            "to restore the recorded module set before removing modules."
        )


def _remove_module_directory(project_path: Path, module_name: str) -> tuple[bool, str]:
    """Remove the module directory from the project"""
    module_path = _validated_module_path(project_path, module_name)

    if not module_path.exists():
        return True, f"Module directory not found (already removed): {module_path}"

    try:
        shutil.rmtree(module_path)
        return True, f"Removed module directory: {module_path}"
    except Exception as e:
        return False, f"Failed to remove module directory: {e}"


def _regenerate_managed_wiring_after_removal(
    project_path: Path,
    remaining_modules: list[str],
    project_package: str,
) -> tuple[bool, str]:
    """Regenerate managed module wiring from remaining modules."""
    success, message = regenerate_managed_wiring(
        project_path,
        module_names=remaining_modules,
        project_package=project_package,
    )
    if success:
        return True, "Regenerated managed module wiring files"
    return False, f"Failed to regenerate managed wiring files: {message}"


def _record_regenerated_managed_hashes(
    project_path: Path,
    project_package: str,
) -> None:
    """Record the regenerated managed files' hashes in applied state.

    ``remove`` rewrites the managed wiring files and the theme seam
    declaration; without refreshing their hash records, ``quickscale status``
    would report QuickScale's own regeneration as drift, and a managed file
    the project did not previously carry (the seam declaration in a project
    that predates it) would stay outside drift detection entirely.  The save
    is atomic and runs last in the removal transaction, so a failure leaves
    the prior state file intact.

    State is loaded through :class:`ProjectStateManager` so a pre-consolidation
    project's legacy tracking metadata and hash records are imported before
    this save materializes the consolidated sections, exactly as the removal
    plan's own state read does.
    """
    project_state_manager = ProjectStateManager(project_path)
    state = project_state_manager.load_state()
    if state is None:
        return

    _project_state_hashes.record_managed_file_hashes(
        state.managed_files,
        project_path,
        project_package,
        managed_regions=state.managed_regions,
    )
    project_state_manager.save_state(state)


def _check_module_exists(
    project_path: Path,
    module_name: str,
    state_manager: StateManager,
    state: QuickScaleState | None = None,
) -> tuple[bool, bool, QuickScaleState | None]:
    """Check if module exists in state or filesystem

    Returns:
        Tuple of (in_state, in_filesystem, state)
    """
    module_path = _validated_module_path(project_path, module_name)
    if state is None:
        state = state_manager.load()

    module_in_state = state is not None and module_name in state.modules
    module_in_filesystem = module_path.exists()

    return module_in_state, module_in_filesystem, state


def _update_state_for_removal(
    updated_state: QuickScaleState | None,
    state_manager: StateManager,
) -> None:
    """Persist the updated applied state.

    After saving, flush explicit empty consolidated sections (``modules: {}``,
    ``managed_files: []``) so that downstream ``ProjectStateManager.load_state()``
    calls can distinguish "M2 authoritatively records no modules" from
    "pre-M2 state that never had consolidated sections."  Without this,
    stale legacy ``config.yml`` entries could resurrect removed modules
    through the read-through import path.
    """
    if updated_state is None:
        return

    state_manager.save(updated_state)
    state_manager.flush_empty_consolidated_sections()


def _build_removal_plan(
    project_path: Path,
    module_name: str,
    state_manager: StateManager,
) -> RemovalPlan:
    """Load all required state before mutating the project."""
    state = _load_state(project_path, state_manager)
    qs_config = _load_quickscale_config(project_path)
    legacy_modules = _load_legacy_tracking(project_path)

    project_package = _resolve_project_package(qs_config, state)
    package_dir = project_path / project_package
    if not package_dir.exists():
        raise click.ClickException(f"Python package directory not found: {package_dir}")

    updated_state, state_needs_update = _build_updated_state(state, module_name)
    updated_qs_config, config_needs_update = _build_updated_quickscale_config(
        qs_config,
        module_name,
    )
    remaining_modules = _remaining_modules_after_removal(
        project_path,
        updated_state,
        module_name,
    )
    managed_dependency = _remove_dependency._resolve_managed_module_dependency(
        project_path, module_name
    )

    return RemovalPlan(
        state=state,
        updated_state=updated_state,
        state_needs_update=state_needs_update,
        qs_config=qs_config,
        updated_qs_config=updated_qs_config,
        config_needs_update=config_needs_update,
        legacy_tracking_needs_update=module_name in legacy_modules,
        project_package=project_package,
        remaining_modules=remaining_modules,
        managed_dependency=managed_dependency,
    )


def _rollback_failed_removal(
    snapshots: list[PathSnapshot],
    error: Exception,
) -> click.ClickException:
    """Restore all mutated artifacts after a failed removal attempt."""
    try:
        _restore_snapshots(snapshots)
    except Exception as rollback_error:
        return click.ClickException(
            f"Remove failed: {error}. Rollback also failed: {rollback_error}"
        )

    _log_step_result(True, "Restored rollback snapshot", is_error=True)
    return click.ClickException(f"Remove failed: {error}")


def _perform_removal_steps(
    project_path: Path,
    module_name: str,
    plan: RemovalPlan,
    state_manager: StateManager,
) -> None:
    """Execute the transactional removal steps."""
    click.echo("\n🔧 Removing module...")

    with TemporaryDirectory(prefix="quickscale-remove-") as temp_dir:
        snapshots = _record_mutation_snapshots(
            project_path,
            module_name,
            plan,
            Path(temp_dir),
        )

        dependency_removed = False
        try:
            if plan.config_needs_update:
                _update_quickscale_yml(project_path, plan.updated_qs_config)
                _log_step_result(True, "Updated quickscale.yml", is_error=True)

            if plan.state_needs_update:
                _update_state_for_removal(plan.updated_state, state_manager)
                _log_step_result(True, "Updated .quickscale/state.yml", is_error=True)

            if plan.managed_dependency is not None:
                dependency_removed = (
                    _remove_dependency._remove_managed_module_dependency(
                        project_path,
                        plan.managed_dependency,
                    )
                )
                if dependency_removed:
                    _log_step_result(
                        True,
                        "Removed the module's managed dependency from pyproject.toml",
                        is_error=True,
                    )

            success, message = _remove_module_directory(project_path, module_name)
            if not success:
                raise RuntimeError(message)
            _log_step_result(True, message, is_error=True)

            success, message = _regenerate_managed_wiring_after_removal(
                project_path,
                plan.remaining_modules,
                plan.project_package,
            )
            if not success:
                raise RuntimeError(message)
            _log_step_result(True, message, is_error=True)

            _record_regenerated_managed_hashes(project_path, plan.project_package)
            _log_step_result(
                True,
                "Recorded regenerated managed file hashes",
                is_error=True,
            )

            if dependency_removed and not _remove_dependency._refresh_poetry_lock(
                project_path
            ):
                raise RuntimeError(
                    "Failed to refresh poetry.lock after removing the module dependency"
                )
        except Exception as error:
            raise _rollback_failed_removal(snapshots, error) from error


@click.command(cls=QuickScaleCommand)
@click.argument("module_name")
@click.option(
    "--force",
    "-f",
    is_flag=True,
    help="Skip confirmation prompt",
)
@click.option(
    "--keep-data",
    is_flag=True,
    help="Keep database tables (don't run reverse migrations)",
)
@_interaction.non_interactive_option
def remove(
    module_name: str,
    force: bool,
    keep_data: bool,
    non_interactive: bool,
) -> None:
    """
    Remove an embedded module from the project.

    \b
    This command will:
      1. Remove the module directory from modules/
      2. Remove the module's managed path dependency from pyproject.toml
      3. Refresh poetry.lock
      4. Update .quickscale/state.yml
      5. Update quickscale.yml (if exists)
      6. Regenerate managed module wiring files

    \b
    ⚠️  WARNING: This may cause data loss!
    Module database tables and migrations will remain, but the module code
    will be removed. To change immutable configuration options, remove the
    module and re-embed with new options.
    """
    project_path = Path.cwd()

    # An interrupted update's resume restores the full pre-removal baseline;
    # refuse before the prompt so a removal never races that recovery.
    _refuse_pending_update_journal(project_path)

    # CR-SA94-REV-A-003: Run read-only theme preflight before any
    # state loading, filesystem probe, or mutation.  The shared
    # regenerate_managed_wiring guard also runs preflight internally.
    try:
        validate_theme_preflight(project_path)
    except ThemeValidationError as exc:
        click.secho(
            "\n❌ Theme validation failed for module removal:\n"
            + "\n".join(f"  • {line}" for line in str(exc).splitlines()),
            fg="red",
            err=True,
            bold=True,
        )
        click.echo(
            "\n💡 Update project.theme to 'showcase_react' in all present "
            "configuration files before removing modules.",
            err=True,
        )
        raise click.Abort()

    # Reject traversal or non-slug names before any state read or path join.
    _validate_module_name(module_name)

    state_manager = StateManager(project_path)
    plan = _build_removal_plan(project_path, module_name, state_manager)

    # Check if module exists
    module_in_state, _module_in_filesystem, state = _check_module_exists(
        project_path,
        module_name,
        state_manager,
        plan.state,
    )

    if not module_in_state:
        _show_module_not_found_error(module_name, state)
        raise click.Abort()

    # Show warning
    _show_removal_warning(module_name, keep_data)

    if not force:
        _interaction.confirm_or_cancel(
            f"\n❓ Remove module '{module_name}'?",
            default=False,
            non_interactive=non_interactive,
        )

    # Acquire advisory lock after confirmation but before mutation.
    lock = AdvisoryLock(project_path, operation="remove")
    try:
        lock.acquire()
    except AdvisoryLockContentionError as error:
        click.secho(f"❌ {error}", fg="red", err=True)
        raise click.Abort() from error

    try:
        # An update that started before this command acquired the shared lock
        # leaves a journal; re-check under the lock before rebuilding the plan.
        _refuse_pending_update_journal(project_path)

        # Rebuild the removal plan after acquiring the lock so that
        # state reads and plan computations use fresh authoritative
        # data, not a stale pre-lock snapshot.
        plan = _build_removal_plan(project_path, module_name, state_manager)

        # Remove module
        _perform_removal_steps(project_path, module_name, plan, state_manager)
    finally:
        lock.release()

    # Success
    _show_success_message(module_name, keep_data)
