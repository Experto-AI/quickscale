"""Remove command for removing embedded modules

Implements `quickscale remove <module>` - removes an embedded module from a project

The command stages a durable recovery record before the first live write and
compensates from it when the run is interrupted.  ``_remove_recovery`` owns the
store, the closed-schema record and the preimage hashes; this module owns the
removal plan, the mutation order and the operator-facing reports.

The read-only planning helpers live in ``_remove_plan``; this module keeps
the removal orchestration and the ``remove`` command surface.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import click

from quickscale_cli.cli_help import QuickScaleCommand
from quickscale_core.generator.analytics_assets import READER_OVERRIDES_RELATIVE_PATH
from quickscale_core.generator.island_entries import ISLAND_SHIM_DIRECTORY
from quickscale_core.generator.project_blocks import managed_region_paths
from quickscale_core.schema.config_schema import generate_yaml
from quickscale_core.schema.state_schema import StateManager
import quickscale_core.project_state_hashes as _project_state_hashes
from quickscale_cli.utils.module_wiring_manager import regenerate_managed_wiring
from quickscale_core.config.module_config import (
    load_config as load_legacy_module_config,
)
from quickscale_core.advisory_lock import (
    AdvisoryLock,
    AdvisoryLockContentionError,
)
from quickscale_cli.commands._remove_plan import (
    RemovalPlan,
    _build_updated_quickscale_config as _build_updated_quickscale_config,
    _build_updated_state as _build_updated_state,
    _check_module_exists as _check_module_exists,
    _discover_embedded_modules as _discover_embedded_modules,
    _enforce_remove_admission as _enforce_remove_admission,
    _latest_record as _latest_record,
    _load_quickscale_config as _load_quickscale_config,
    _load_state as _load_state,
    _pending_record as _pending_record,
    _precompute_state_documents as _precompute_state_documents,
    _publish_text as _publish_text,
    _record_regenerated_managed_hashes as _record_regenerated_managed_hashes,
    _remaining_modules_after_removal as _remaining_modules_after_removal,
    _resolve_project_package as _resolve_project_package,
    _resume as _resume,
    _update_state_for_removal as _update_state_for_removal,
    _validate_module_name as _validate_module_name,
    _validated_module_path as _validated_module_path,
    legacy_config_path as legacy_config_path,
    state_manager_path as state_manager_path,
)
from quickscale_cli.commands.remove_output import (
    _log_step_result,
    _show_module_not_found_error,
    _show_removal_warning,
    _show_success_message,
)
import quickscale_cli.commands._remove_dependency as _remove_dependency
import quickscale_cli.commands._remove_plan as _remove_plan
import quickscale_cli.commands._remove_recovery as _remove_recovery
import quickscale_cli.commands._remove_recovery_digest as _digest
import quickscale_cli.commands._remove_recovery_publish as _publish
import quickscale_cli.commands._remove_recovery_record as _record
import quickscale_cli.commands._remove_recovery_rollback as _rollback
import quickscale_cli.commands._remove_recovery_store as _store
import quickscale_cli.commands.interaction as _interaction
from quickscale_core.utils.theme_validation import (
    ThemeValidationError,
    validate_theme_preflight,
)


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
        # The user-owned analytics overrides file is not hash-tracked, but
        # wiring regeneration creates it when absent, so removal staging
        # must carry a newly created copy back to the live project.
        ("reader-overrides", READER_OVERRIDES_RELATIVE_PATH, "copy"),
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


def _build_removal_plan(
    project_path: Path,
    module_name: str,
    state_manager: StateManager,
) -> RemovalPlan:
    """Load all required state before mutating the project."""
    state = _remove_plan._load_state(project_path, state_manager)
    qs_config = _remove_plan._load_quickscale_config(project_path)
    legacy_modules = _load_legacy_tracking(project_path)

    project_package = _remove_plan._resolve_project_package(qs_config, state)
    package_dir = project_path / project_package
    if not package_dir.exists():
        raise click.ClickException(f"Python package directory not found: {package_dir}")

    updated_state, state_needs_update = _remove_plan._build_updated_state(
        state, module_name
    )
    updated_qs_config, config_needs_update = (
        _remove_plan._build_updated_quickscale_config(
            qs_config,
            module_name,
        )
    )
    remaining_modules = _remove_plan._remaining_modules_after_removal(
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
        record = _record.record_output(
            project_path,
            record,
            "quickscale.yml",
            _digest.digest_bytes(text.encode("utf-8")),
        )
        _remove_plan._publish_text(project_path, project_path / "quickscale.yml", text)
        record = _publish.record_output_paths(project_path, record, ["quickscale.yml"])
        _log_step_result(True, "Updated quickscale.yml", is_error=True)

    if plan.state_needs_update:
        record = _remove_plan._update_state_for_removal(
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

        record = _publish.precompute_and_publish(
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

    record = _rollback.move_module_tree(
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
    record = _publish.precompute_and_publish(
        project_path, record, regen_targets, apply=_regenerate
    )
    _log_step_result(True, "Regenerated managed module wiring files", is_error=True)

    record = _remove_plan._record_regenerated_managed_hashes(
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
            and _digest.digest_path(project_path / "pyproject.toml")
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
            record = _record.record_output(
                project_path,
                record,
                "poetry.lock",
                _digest.digest_bytes(payload),
            )
            _remove_dependency._publish_poetry_lock(project_path, payload)
        record = _publish.record_output_paths(project_path, record, ["poetry.lock"])

    return record


def _compensate_after_failure(
    project_path: Path,
    record: _remove_recovery.RemovalRecord,
    *,
    strict: bool,
) -> _remove_recovery.RemovalRecord:
    """Restore recorded preimages and clear the store."""
    record = _rollback.compensate(project_path, record, strict=strict)
    return _store.clear_rolled_back(project_path, record)


def _handle_recovery_interrupt(
    project_path: Path,
    fallback: _remove_recovery.RemovalRecord | None,
    module_name: str,
) -> None:
    """Settle an interrupted retry without overwriting unrecorded bytes."""
    try:
        current = _record.load_record(project_path) or fallback
    except _record.RemovalRecoveryError as error:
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
            _store.discard_prepared(project_path)
        except _record.RemovalRecoveryError as error:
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
            _rollback.finish_rolled_back(project_path, current)
        except _record.RemovalRecoveryError as error:
            click.secho(
                f"❌ Interrupted rollback cleanup failed: {error}",
                fg="red",
                err=True,
            )
        return
    try:
        changed = _rollback.ambiguous_paths(project_path, current)
    except _record.RemovalRecoveryError as error:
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
    except _record.RemovalRecoveryError as error:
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
                _store.discard_prepared(project_path)
            except _record.RemovalRecoveryError as cleanup_error:
                click.secho(
                    "❌ Interrupted staging could not be cleared: "
                    f"{cleanup_error}. Review .quickscale/remove-recovery.",
                    fg="red",
                    err=True,
                )
            raise click.exceptions.Exit(130)
        except _record.RemovalRecoveryError as error:
            raise click.ClickException(str(error)) from error

    try:
        record = _run_removal_steps(
            project_path, module_name, plan, state_manager, record
        )
        record = _record.set_phase(project_path, record, "finishing")
        record = _record.set_phase(
            project_path, record, "committed", publication="cleanup"
        )
    except KeyboardInterrupt:
        current = _remove_plan._latest_record(project_path, record)
        if current.phase == "rolled_back":
            try:
                _rollback.finish_rolled_back(project_path, current)
            except _record.RemovalRecoveryError as rollback_error:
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
        except _record.RemovalRecoveryError as rollback_error:
            click.secho(
                "❌ Interrupted removal rollback failed: "
                f"{rollback_error}. Review .quickscale/remove-recovery before "
                "another project operation.",
                fg="red",
                err=True,
            )
        raise click.exceptions.Exit(130)
    except Exception as error:
        current = _remove_plan._latest_record(project_path, record)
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
        except _record.RemovalRecoveryError as rollback_error:
            raise click.ClickException(
                f"Remove failed: {error}. Rollback also failed: {rollback_error}"
            ) from error
        _log_step_result(True, "Restored rollback snapshot", is_error=True)
        raise click.ClickException(f"Remove failed: {error}") from error
    except BaseException:
        current = _remove_plan._latest_record(project_path, record)
        if current.phase != "committed":
            try:
                _compensate_after_failure(project_path, current, strict=resumed)
            except _record.RemovalRecoveryError as rollback_error:
                click.secho(
                    f"❌ Removal compensation failed: {rollback_error}",
                    fg="red",
                    err=True,
                )
        raise

    try:
        return _store.clear_committed(project_path, record)
    except KeyboardInterrupt:
        click.secho(
            "ℹ️ The module was removed; the recovery store cleanup was "
            "interrupted. Re-run the removal to finish cleanup.",
            err=True,
        )
        raise click.exceptions.Exit(130)
    except _record.RemovalCleanupError as cleanup_error:
        click.secho(
            "⚠️  The module was removed, but the recovery store could not "
            f"be cleared: {cleanup_error}. A later removal retries it.",
            fg="yellow",
            err=True,
        )
        return record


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
    _remove_plan._validate_module_name(module_name)

    # An interrupted sibling mutation or this module's own record is settled
    # under the lock; the pre-lock read gives the operator the refusal before
    # the confirmation prompt.
    _remove_plan._enforce_remove_admission(project_path, module_name)
    pending = _remove_plan._pending_record(project_path)
    same_module_pending = pending is not None and pending.module == module_name
    store_present = os.path.lexists(_record.recovery_directory(project_path))

    state_manager = StateManager(project_path)
    plan = _build_removal_plan(project_path, module_name, state_manager)

    # Check if module exists
    module_in_state, _module_in_filesystem, state = _remove_plan._check_module_exists(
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
            outcome = _remove_plan._resume(project_path, module_name)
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
                reclaimed_orphan = _store.reclaim_orphaned_store(project_path)
            except _record.RemovalRecoveryError as error:
                raise click.ClickException(str(error)) from error

        _remove_plan._enforce_remove_admission(project_path, module_name)

        # Rebuild the removal plan after acquiring the lock so that state
        # reads and plan computations use fresh authoritative data, not a
        # stale pre-lock snapshot.
        plan = _build_removal_plan(project_path, module_name, state_manager)
        module_in_state, module_in_filesystem, state = (
            _remove_plan._check_module_exists(
                project_path,
                module_name,
                state_manager,
                plan.state,
            )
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
