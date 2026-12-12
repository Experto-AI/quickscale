"""Remove command for removing embedded modules

Implements `quickscale remove <module>` - removes an embedded module from a project

The command stages a durable recovery record before the first live write and
compensates from it when the run is interrupted.  ``_remove_recovery`` owns the
store, the closed-schema record and the preimage hashes; this module owns the
removal plan, the mutation order and the operator-facing reports.
"""

import copy
import os
import secrets
import shutil
from dataclasses import dataclass
from pathlib import Path

import click
import yaml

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
    build_state_payload,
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
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._remove_dependency as _remove_dependency
import quickscale_cli.commands._remove_recovery as _remove_recovery
import quickscale_cli.commands.interaction as _interaction
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.utils.theme_validation import (
    ThemeValidationError,
    validate_theme_preflight,
)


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


def _publish_text(project_path: Path, path: Path, text: str) -> None:
    """Publish *text* with one atomic replacement staged in the recovery store."""
    publication = project_path / ".quickscale" / "remove-recovery" / "publication"
    publication.mkdir(parents=True, exist_ok=True)
    temp_path = publication / f"{secrets.token_hex(8)}-file"
    try:
        temp_path.write_text(text, encoding="utf-8")
        os.replace(temp_path, path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise


def state_manager_path(project_path: Path) -> Path:
    """Return .quickscale/state.yml path."""
    return project_path / ".quickscale" / "state.yml"


def legacy_config_path(project_path: Path) -> Path:
    """Return .quickscale/config.yml path."""
    return project_path / ".quickscale" / "config.yml"


def _removal_targets(
    module_name: str,
    project_package: str,
) -> list[tuple[str, str, str]]:
    """Return every path the removal may mutate and how it is staged.

    ``move`` names the module tree, which is renamed into the store instead of
    copied and deleted; every other target keeps a verified copy.  Desired and
    applied state are always recorded, because the post-removal hash refresh
    rewrites state even when the removed module was already absent from it.
    """
    package_dir = Path(project_package)
    targets: list[tuple[str, str, str]] = [
        ("module-dir", f"modules/{module_name}", "move"),
        (
            "managed-settings-modules",
            (package_dir / "settings" / "modules.py").as_posix(),
            "copy",
        ),
        ("managed-urls-modules", (package_dir / "urls_modules.py").as_posix(), "copy"),
        (
            "managed-package",
            (package_dir / "quickscale_managed").as_posix(),
            "copy",
        ),
        ("managed-island-shims", ISLAND_SHIM_DIRECTORY, "copy"),
        *(
            (f"managed-project-{index}", str(relative), "copy")
            for index, relative in enumerate(
                _project_state_hashes.DEFAULT_MANAGED_PROJECT_PATHS
            )
        ),
        *(
            (f"module-region-{index}", relative, "copy")
            for index, relative in enumerate(managed_region_paths())
        ),
        ("pyproject-toml", "pyproject.toml", "copy"),
        ("poetry-lock", "poetry.lock", "copy"),
        ("dotenv", ".env", "copy"),
        ("quickscale-yml", "quickscale.yml", "copy"),
        ("state-yml", ".quickscale/state.yml", "copy"),
        # F-EXCEPTION: F12.2
        # Pre-M2 projects keep a rollback preimage of the legacy config.yml
        # until the consolidated state format is universal.
        ("legacy-config-yml", ".quickscale/config.yml", "copy"),
    ]
    seen: set[str] = set()
    deduplicated: list[tuple[str, str, str]] = []
    for label, relative, kind in targets:
        if relative in seen:
            continue
        seen.add(relative)
        deduplicated.append((label, relative, kind))
    return deduplicated


def _precompute_state_documents(updated_state: QuickScaleState) -> tuple[bytes, bytes]:
    """Return the bytes of the first state save and the flushed final save."""
    payload = build_state_payload(updated_state)
    first = yaml.dump(payload, default_flow_style=False, sort_keys=False).encode(
        "utf-8"
    )
    final_payload = dict(payload)
    if "modules" not in final_payload:
        final_payload["modules"] = {}
    if "managed_files" not in final_payload:
        final_payload["managed_files"] = []
    final = yaml.dump(final_payload, default_flow_style=False, sort_keys=False).encode(
        "utf-8"
    )
    return first, final


def _update_state_for_removal(
    project_path: Path,
    updated_state: QuickScaleState | None,
    state_manager: StateManager,
    record: _remove_recovery.RemovalRecord,
) -> _remove_recovery.RemovalRecord:
    """Publish the updated applied state with both exact outputs recorded first.

    After saving, flush explicit empty consolidated sections (``modules: {}``,
    ``managed_files: []``) so that downstream ``ProjectStateManager.load_state()``
    calls can distinguish "M2 authoritatively records no modules" from
    "pre-M2 state that never had consolidated sections."  Without this,
    stale legacy ``config.yml`` entries could resurrect removed modules
    through the read-through import path.
    """
    if updated_state is None:
        return record

    first, final = _precompute_state_documents(updated_state)
    record = _remove_recovery.record_output(
        project_path,
        record,
        ".quickscale/state.yml",
        _remove_recovery.digest_bytes(first),
    )
    record = _remove_recovery.record_output(
        project_path,
        record,
        ".quickscale/state.yml",
        _remove_recovery.digest_bytes(final),
    )
    published = state_manager.save(updated_state)
    if _remove_recovery.digest_bytes(published) not in record.outputs.get(
        ".quickscale/state.yml", ()
    ):
        record = _remove_recovery.record_output(
            project_path,
            record,
            ".quickscale/state.yml",
            _remove_recovery.digest_bytes(published),
        )
    state_manager.flush_empty_consolidated_sections()
    return _remove_recovery.record_output_paths(
        project_path, record, [".quickscale/state.yml"]
    )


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
    record: _remove_recovery.RemovalRecord,
) -> _remove_recovery.RemovalRecord:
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
        return record

    _project_state_hashes.record_managed_file_hashes(
        state.managed_files,
        project_path,
        project_package,
        managed_regions=state.managed_regions,
    )
    payload = build_state_payload(state)
    text = yaml.dump(payload, default_flow_style=False, sort_keys=False)
    record = _remove_recovery.record_output(
        project_path,
        record,
        ".quickscale/state.yml",
        _remove_recovery.digest_bytes(text.encode("utf-8")),
    )
    published = project_state_manager.save_state(state)
    if _remove_recovery.digest_bytes(published) not in record.outputs.get(
        ".quickscale/state.yml", ()
    ):
        record = _remove_recovery.record_output(
            project_path,
            record,
            ".quickscale/state.yml",
            _remove_recovery.digest_bytes(published),
        )
    return _remove_recovery.record_output_paths(
        project_path,
        record,
        [".quickscale/state.yml"],
    )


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


def _latest_record(
    project_path: Path,
    fallback: _remove_recovery.RemovalRecord,
) -> _remove_recovery.RemovalRecord:
    """Prefer the durable record, which may carry outputs newer than *fallback*."""
    try:
        current = _remove_recovery.load_record(project_path)
    except _remove_recovery.RemovalRecoveryError:
        return fallback
    if current is not None and current.transaction_id == fallback.transaction_id:
        return current
    return fallback


def _run_removal_steps(
    project_path: Path,
    module_name: str,
    plan: RemovalPlan,
    state_manager: StateManager,
    record: _remove_recovery.RemovalRecord,
) -> _remove_recovery.RemovalRecord:
    """Execute the removal steps, recording each output before it is published."""
    click.echo("\n🔧 Removing module...")
    targets = _removal_targets(module_name, plan.project_package)

    if plan.config_needs_update:
        updated_qs_config = plan.updated_qs_config
        assert updated_qs_config is not None  # noqa: S101 - guarded by config_needs_update
        text = generate_yaml(updated_qs_config)
        record = _remove_recovery.record_output(
            project_path,
            record,
            "quickscale.yml",
            _remove_recovery.digest_bytes(text.encode("utf-8")),
        )
        _publish_text(project_path, project_path / "quickscale.yml", text)
        record = _remove_recovery.record_output_paths(
            project_path, record, ["quickscale.yml"]
        )
        _log_step_result(True, "Updated quickscale.yml", is_error=True)

    if plan.state_needs_update:
        record = _update_state_for_removal(
            project_path, plan.updated_state, state_manager, record
        )
        _log_step_result(True, "Updated .quickscale/state.yml", is_error=True)

    dependency_removed = False
    if plan.managed_dependency is not None:
        managed_dependency = plan.managed_dependency

        def _prune(copy_path: Path) -> None:
            nonlocal dependency_removed
            live_module = project_path / "modules" / module_name
            copy_module = copy_path / "modules" / module_name
            if copy_module.is_symlink():
                copy_module.unlink()
            elif copy_module.is_dir():
                shutil.rmtree(copy_module)
            # The copy's removed module resolves to the live tree (even when
            # the tree is already gone) so an absolute or relative declaration
            # matches the same owner.
            copy_module.parent.mkdir(parents=True, exist_ok=True)
            copy_module.symlink_to(live_module, target_is_directory=True)
            copy_dependency = _remove_dependency.ManagedModuleDependency(
                package_name=managed_dependency.package_name,
                install_path=live_module,
            )
            dependency_removed = _remove_dependency._remove_managed_module_dependency(
                copy_path, copy_dependency
            )

        record = _remove_recovery.precompute_and_publish(
            project_path,
            record,
            [("pyproject-toml", "pyproject.toml", "copy")],
            apply=_prune,
        )
        if dependency_removed:
            _log_step_result(
                True,
                "Removed the module's managed dependency from pyproject.toml",
                is_error=True,
            )

    record = _remove_recovery.move_module_tree(
        project_path,
        record,
        f"modules/{module_name}",
    )
    _log_step_result(
        True,
        f"Removed module directory: {project_path / 'modules' / module_name}",
        is_error=True,
    )

    def _regenerate(copy_path: Path) -> None:
        success, message = _regenerate_managed_wiring_after_removal(
            copy_path,
            plan.remaining_modules,
            plan.project_package,
        )
        if not success:
            raise RuntimeError(message)

    regen_targets = [
        target
        for target in targets
        if target[1]
        not in {
            "quickscale.yml",
            ".quickscale/state.yml",
            "pyproject.toml",
            "poetry.lock",
        }
    ]
    record = _remove_recovery.precompute_and_publish(
        project_path, record, regen_targets, apply=_regenerate
    )
    _log_step_result(True, "Regenerated managed module wiring files", is_error=True)

    record = _record_regenerated_managed_hashes(
        project_path, plan.project_package, record
    )
    _log_step_result(
        True,
        "Recorded regenerated managed file hashes",
        is_error=True,
    )

    needs_lock_refresh = dependency_removed
    if not needs_lock_refresh:
        pyproject_preimage = next(
            (
                preimage
                for preimage in record.preimages
                if preimage.path == "pyproject.toml"
            ),
            None,
        )
        if (
            pyproject_preimage is not None
            and pyproject_preimage.existed
            and _remove_recovery.digest_path(project_path / "pyproject.toml")
            != pyproject_preimage.digest
        ):
            # A resumed run sees the dependency already pruned, so the prune
            # helper cannot report it.  A pyproject that no longer matches its
            # preimage still needs the lock refreshed before the removal
            # commits.
            needs_lock_refresh = True

    if needs_lock_refresh:
        success, payload = _remove_dependency._refresh_poetry_lock(project_path)
        if not success:
            raise RuntimeError(
                "Failed to refresh poetry.lock after removing the module dependency"
            )
        if payload is not None:
            record = _remove_recovery.record_output(
                project_path,
                record,
                "poetry.lock",
                _remove_recovery.digest_bytes(payload),
            )
            _remove_dependency._publish_poetry_lock(project_path, payload)
        record = _remove_recovery.record_output_paths(
            project_path, record, ["poetry.lock"]
        )

    return record


def _compensate_after_failure(
    project_path: Path,
    record: _remove_recovery.RemovalRecord,
    *,
    strict: bool,
) -> _remove_recovery.RemovalRecord:
    """Restore recorded preimages and clear the store."""
    record = _remove_recovery.compensate(project_path, record, strict=strict)
    return _remove_recovery.clear_rolled_back(project_path, record)


def _handle_recovery_interrupt(
    project_path: Path,
    fallback: _remove_recovery.RemovalRecord | None,
    module_name: str,
) -> None:
    """Settle an interrupted retry without overwriting unrecorded bytes."""
    try:
        current = _remove_recovery.load_record(project_path) or fallback
    except _remove_recovery.RemovalRecoveryError as error:
        click.secho(
            f"❌ Interrupted recovery could not be read: {error}",
            fg="red",
            err=True,
        )
        return
    if current is None:
        return
    if current.module != module_name:
        click.secho(
            f"⚠️  An interrupted removal of module {current.module!r} is "
            "pending. No file was changed; finish or reconcile it before "
            f"removing {module_name!r}.",
            fg="yellow",
            err=True,
        )
        return
    if current.phase == "prepared":
        try:
            _remove_recovery.discard_prepared(project_path)
        except _remove_recovery.RemovalRecoveryError as error:
            click.secho(
                f"❌ Interrupted staging could not be cleared: {error}",
                fg="red",
                err=True,
            )
        return
    if current.phase == "committed":
        return
    if current.phase == "rolled_back":
        try:
            _remove_recovery.finish_rolled_back(project_path, current)
        except _remove_recovery.RemovalRecoveryError as error:
            click.secho(
                f"❌ Interrupted rollback cleanup failed: {error}",
                fg="red",
                err=True,
            )
        return
    try:
        changed = _remove_recovery.ambiguous_paths(project_path, current)
    except _remove_recovery.RemovalRecoveryError as error:
        click.secho(
            f"❌ Interrupted recovery could not be classified: {error}",
            fg="red",
            err=True,
        )
        return
    if changed:
        click.secho(
            "⚠️  An interrupted recovery found paths it cannot prove it wrote: "
            f"{', '.join(changed)}. No file was restored; review "
            ".quickscale/remove-recovery before another project operation.",
            fg="yellow",
            err=True,
        )
        return
    try:
        _compensate_after_failure(project_path, current, strict=True)
    except _remove_recovery.RemovalRecoveryError as error:
        click.secho(
            "❌ Interrupted recovery rollback failed: "
            f"{error}. Review .quickscale/remove-recovery.",
            fg="red",
            err=True,
        )


def _perform_removal_steps(
    project_path: Path,
    module_name: str,
    plan: RemovalPlan,
    state_manager: StateManager,
    record: _remove_recovery.RemovalRecord | None,
) -> _remove_recovery.RemovalRecord:
    """Run the removal transaction and settle its recovery record."""
    resumed = record is not None
    if record is None:
        try:
            record = _remove_recovery.begin(
                project_path,
                module=module_name,
                project_package=plan.project_package,
                targets=_removal_targets(module_name, plan.project_package),
            )
        except KeyboardInterrupt:
            try:
                _remove_recovery.discard_prepared(project_path)
            except _remove_recovery.RemovalRecoveryError as cleanup_error:
                click.secho(
                    "❌ Interrupted staging could not be cleared: "
                    f"{cleanup_error}. Review .quickscale/remove-recovery.",
                    fg="red",
                    err=True,
                )
            raise click.exceptions.Exit(130)
        except _remove_recovery.RemovalRecoveryError as error:
            raise click.ClickException(str(error)) from error

    try:
        record = _run_removal_steps(
            project_path, module_name, plan, state_manager, record
        )
        record = _remove_recovery.set_phase(project_path, record, "finishing")
        record = _remove_recovery.set_phase(
            project_path, record, "committed", publication="cleanup"
        )
    except KeyboardInterrupt:
        current = _latest_record(project_path, record)
        if current.phase == "rolled_back":
            try:
                _remove_recovery.finish_rolled_back(project_path, current)
            except _remove_recovery.RemovalRecoveryError as rollback_error:
                click.secho(
                    f"❌ Interrupted rollback cleanup failed: {rollback_error}",
                    fg="red",
                    err=True,
                )
            raise click.exceptions.Exit(130)
        if current.phase == "committed":
            click.secho(
                "ℹ️ The module was removed; the recovery store cleanup was "
                "interrupted. Re-run the removal to finish cleanup.",
                err=True,
            )
            raise click.exceptions.Exit(130)
        try:
            _compensate_after_failure(project_path, current, strict=resumed)
        except _remove_recovery.RemovalRecoveryError as rollback_error:
            click.secho(
                "❌ Interrupted removal rollback failed: "
                f"{rollback_error}. Review .quickscale/remove-recovery before "
                "another project operation.",
                fg="red",
                err=True,
            )
        raise click.exceptions.Exit(130)
    except Exception as error:
        current = _latest_record(project_path, record)
        if current.phase == "committed":
            click.secho(
                "⚠️  The module was removed, but the recovery store could not "
                f"be cleared: {error}. A later removal retries it.",
                fg="yellow",
                err=True,
            )
            return current
        try:
            _compensate_after_failure(project_path, current, strict=resumed)
        except _remove_recovery.RemovalRecoveryError as rollback_error:
            raise click.ClickException(
                f"Remove failed: {error}. Rollback also failed: {rollback_error}"
            ) from error
        _log_step_result(True, "Restored rollback snapshot", is_error=True)
        raise click.ClickException(f"Remove failed: {error}") from error
    except BaseException:
        current = _latest_record(project_path, record)
        if current.phase != "committed":
            try:
                _compensate_after_failure(project_path, current, strict=resumed)
            except _remove_recovery.RemovalRecoveryError as rollback_error:
                click.secho(
                    f"❌ Removal compensation failed: {rollback_error}",
                    fg="red",
                    err=True,
                )
        raise

    try:
        return _remove_recovery.clear_committed(project_path, record)
    except KeyboardInterrupt:
        click.secho(
            "ℹ️ The module was removed; the recovery store cleanup was "
            "interrupted. Re-run the removal to finish cleanup.",
            err=True,
        )
        raise click.exceptions.Exit(130)
    except _remove_recovery.RemovalCleanupError as cleanup_error:
        click.secho(
            "⚠️  The module was removed, but the recovery store could not "
            f"be cleared: {cleanup_error}. A later removal retries it.",
            fg="yellow",
            err=True,
        )
        return record


def _pending_record(project_path: Path) -> _remove_recovery.RemovalRecord | None:
    """Load the pending removal record, converting refusals to Click errors."""
    try:
        return _remove_recovery.load_record(project_path)
    except _remove_recovery.RemovalRecoveryError as error:
        raise click.ClickException(str(error)) from error


def _resume(project_path: Path, module_name: str) -> _remove_recovery.ResumeOutcome:
    """Resume or settle a pending removal record for *module_name*."""
    try:
        return _remove_recovery.resume(project_path, module=module_name)
    except _remove_recovery.RemovalRecoveryError as error:
        raise click.ClickException(str(error)) from error


def _enforce_remove_admission(project_path: Path, module_name: str) -> None:
    """Refuse a sibling's unfinished work or another module's removal."""
    try:
        _operation_admission.enforce_project_admission(
            project_path,
            operation="remove",
            module=module_name,
        )
    except _remove_recovery.RemovalRecoveryError as error:
        raise click.ClickException(str(error)) from error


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
    help=(
        "Hide the retained-data guidance; removal never runs reverse "
        "migrations or drops tables"
    ),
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
    Database tables, their rows and the module's migration records remain.
    Removal never runs reverse migrations or drops tables, and it removes the
    module's migration files with its code, so if the module has Django
    migrations, run reverse migrations BEFORE removal when the data must go.
    Django also reverses migrations in other apps that depend on the module;
    inspect the full plan with --plan, confirm the target database and affected
    apps, and take a backup first. --keep-data only hides this retained-data
    guidance; it does not change what removal does.

    \b
    To change immutable configuration options, remove the module and re-embed
    with new options.
    """
    project_path = Path.cwd()

    # Run read-only theme preflight before any state loading, filesystem probe,
    # or mutation.  The shared regenerate_managed_wiring guard also runs
    # preflight internally.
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

    # An interrupted sibling mutation or this module's own record is settled
    # under the lock; the pre-lock read gives the operator the refusal before
    # the confirmation prompt.
    _enforce_remove_admission(project_path, module_name)
    pending = _pending_record(project_path)
    same_module_pending = pending is not None and pending.module == module_name
    store_present = os.path.lexists(_remove_recovery.recovery_directory(project_path))

    state_manager = StateManager(project_path)
    plan = _build_removal_plan(project_path, module_name, state_manager)

    # Check if module exists
    module_in_state, _module_in_filesystem, state = _check_module_exists(
        project_path,
        module_name,
        state_manager,
        plan.state,
    )

    if not module_in_state and not same_module_pending and not store_present:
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
        # Re-check under the lock so a sibling record created after the
        # pre-lock read cannot pass, and settle this module's own record.
        try:
            outcome = _resume(project_path, module_name)
        except KeyboardInterrupt:
            _handle_recovery_interrupt(project_path, None, module_name)
            raise click.exceptions.Exit(130)
        if outcome.cleanup_error is not None:
            click.secho(
                f"⚠️  {outcome.cleanup_error}",
                fg="yellow",
                err=True,
            )
            if outcome.completed:
                _show_success_message(module_name, keep_data)
                return
            raise click.ClickException(outcome.cleanup_error)
        if outcome.completed:
            _show_success_message(module_name, keep_data)
            return

        # A recordless store is the last debris of a committed cleanup; the
        # classification and reclaim run under the shared lock so a competing
        # removal cannot publish a record between the observation and the
        # deletion.
        reclaimed_orphan = False
        if outcome.record is None:
            try:
                reclaimed_orphan = _remove_recovery.reclaim_orphaned_store(project_path)
            except _remove_recovery.RemovalRecoveryError as error:
                raise click.ClickException(str(error)) from error

        _enforce_remove_admission(project_path, module_name)

        # Rebuild the removal plan after acquiring the lock so that state
        # reads and plan computations use fresh authoritative data, not a
        # stale pre-lock snapshot.
        plan = _build_removal_plan(project_path, module_name, state_manager)
        module_in_state, module_in_filesystem, state = _check_module_exists(
            project_path,
            module_name,
            state_manager,
            plan.state,
        )
        if not module_in_state and outcome.record is None:
            if reclaimed_orphan and not module_in_filesystem:
                # The prior removal committed and its receipt was removed
                # before the remaining store cleanup; the requested end state
                # holds.
                _show_success_message(module_name, keep_data)
                return
            _show_module_not_found_error(module_name, state)
            raise click.Abort()
        _perform_removal_steps(
            project_path,
            module_name,
            plan,
            state_manager,
            outcome.record,
        )
    except KeyboardInterrupt:
        _handle_recovery_interrupt(project_path, None, module_name)
        raise click.exceptions.Exit(130)
    finally:
        lock.release()

    # Success
    _show_success_message(module_name, keep_data)
