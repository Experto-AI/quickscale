"""Pre-apply generated-project contract enforcement."""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from pathlib import Path

import click

import quickscale_cli.commands._apply_evidence as _apply_evidence
import quickscale_cli.commands._config as _config
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._state as _state
import quickscale_core.apply as _apply
import quickscale_core.manifest.required_modules as _required_modules
import quickscale_core.project_state_manager as _project_state_manager
import quickscale_core.schema.delta as _delta
import quickscale_core.schema.state_schema as _state_schema
from quickscale_cli.commands._contract_vintage_support import (
    applied_mechanical_step_classes,
    declared_manifest_dependencies,
    load_shipped_contract_manifests,
)
from quickscale_cli.commands.contract_vintage import enforce_shipped_contract_vintage
from quickscale_core.manifest.schema import ModuleManifest


def _dependency_sync_pending(
    delta_has_changes: bool,
    recovery_ledger: _apply.RecoveryLedger | None,
) -> bool:
    """Return whether this apply invocation will reach dependency sync."""
    if recovery_ledger is None:
        return delta_has_changes
    first_step = _apply.resolve_resume_step(recovery_ledger.resume_checkpoint)
    return _apply.step_index(first_step.step_id) <= _apply.step_index(
        "module dependency sync"
    )


def dependency_sync_pending(
    project_path: Path,
    *,
    delta_has_changes: bool,
    has_pending_recovery: bool,
    discard_recovery: bool,
) -> bool:
    """Return whether apply will run dependency sync at the pending checkpoint."""
    if has_pending_recovery is not True:
        return bool(delta_has_changes)
    try:
        recovery_ledger = _state._load_apply_recovery_ledger(project_path)
    except _state_schema.StateError:
        return False
    if recovery_ledger is None:
        return bool(delta_has_changes)
    if discard_recovery is True:
        return True
    return _dependency_sync_pending(delta_has_changes, recovery_ledger)


def package_install_pending(
    project_path: Path,
    *,
    delta_has_changes: bool,
    has_pending_recovery: bool,
    discard_recovery: bool = False,
) -> bool:
    """Return whether this apply invocation will run the lock/install step.

    The install step (``post-generation dependency and migration setup``)
    follows module dependency-entry sync, so a recovery resuming at or
    before it will still refresh the lock and install the declared pins;
    a resume past it will not.
    """
    if has_pending_recovery is not True:
        return bool(delta_has_changes)
    try:
        recovery_ledger = _state._load_apply_recovery_ledger(project_path)
    except _state_schema.StateError:
        return False
    if recovery_ledger is None:
        return bool(delta_has_changes)
    if discard_recovery is True:
        return True
    first_step = _apply.resolve_resume_step(recovery_ledger.resume_checkpoint)
    return _apply.step_index(first_step.step_id) <= _apply.step_index(
        "post-generation dependency and migration setup"
    )


def apply_pending_dependencies(
    project_path: Path,
    *,
    shipped_manifests: Mapping[str, ModuleManifest],
    delta_has_changes: bool,
    has_pending_recovery: bool,
    discard_recovery: bool = False,
) -> frozenset[str]:
    """Return the declared dependencies a pending apply sync may add.

    The preflight defers a missing root dependency check to dependency sync via
    the shipped module declarations alone, gated only by whether this
    invocation reaches that sync.  Over-prediction is safe: a refusing sync
    aborts with the apply recovery resume pointer, and the post-write adoption
    gate stops a plain run before the destructive phase, recording nothing.
    """
    if not dependency_sync_pending(
        project_path,
        delta_has_changes=delta_has_changes,
        has_pending_recovery=has_pending_recovery,
        discard_recovery=discard_recovery,
    ):
        return frozenset()
    return declared_manifest_dependencies(shipped_manifests)


def verified_first_install_modules(
    output_path: Path,
    present: Iterable[str],
    raw_module_names: Iterable[str],
    module_names: Iterable[str],
) -> set[str]:
    """Return read-through-only modules this operation's embed installed."""
    return _apply_evidence.verified_first_install_modules(
        output_path, present, raw_module_names, module_names
    )


def apply_enforcement_state(
    existing_state: _state_schema.QuickScaleState | None,
    output_path: Path,
    has_pending_recovery: bool,
    apply_modules: Iterable[str],
    manifests: Mapping[str, ModuleManifest] | None,
) -> _state_schema.QuickScaleState | None:
    """Return the state copy the second apply vintage gate should judge."""
    if existing_state is None:
        return None
    try:
        raw_state = _state_schema.StateManager(output_path).load()
        raw_module_names = set(raw_state.modules) if raw_state is not None else set()
    except _state_schema.StateError:
        # Fail closed: without the raw persisted set, no read-through
        # module counts as a first install.
        raw_module_names = set(existing_state.modules)
    verified: set[str] = set()
    if has_pending_recovery is True:
        verified = verified_first_install_modules(
            output_path,
            set(existing_state.modules),
            raw_module_names,
            apply_modules,
        )
    return state_with_first_install_adoption(
        existing_state,
        apply_modules,
        manifests,
        verified_first_installs=verified,
    )


def state_with_first_install_adoption(
    state: _state_schema.QuickScaleState,
    module_names: Iterable[str],
    manifests: Mapping[str, ModuleManifest] | None = None,
    *,
    verified_first_installs: Iterable[str] | None = None,
) -> _state_schema.QuickScaleState:
    """Copy *state* with first-install vintage tokens recorded for a gate.

    Carries the tokens the install snapshot will persist, without mutating
    the caller's state before the module is embedded.
    """
    copied = copy.deepcopy(state)
    adopted = list(copied.project.adopted_contract_steps or ())
    for step_id in _apply_evidence.first_install_adoption_step_ids(
        state,
        module_names,
        manifests,
        verified_first_installs=verified_first_installs,
    ):
        if step_id not in adopted:
            adopted.append(step_id)
    copied.project.adopted_contract_steps = adopted
    return copied


def _enforce_apply_contract_vintage_preflight(
    config_path: Path,
    output_path: Path,
    *,
    acknowledged: bool,
    confirmed: bool = False,
    discard_recovery: bool = False,
) -> None:
    """Refuse incompatible existing projects before config normalization writes."""
    if not output_path.exists():
        return

    # An update journal means a module-set transaction was interrupted.  Apply
    # would finalize state over the mixed set and the next update would then
    # undo it by restoring the journal's pre-update content, so recover first.
    # The same check runs again under the apply lock before any state write.
    try:
        _operation_admission.enforce_project_admission(output_path, operation="apply")
    except click.ClickException as error:
        click.secho(
            f"\n❌ {error}",
            fg="red",
            bold=True,
            err=True,
        )
        raise click.Abort() from error

    try:
        existing_state = _project_state_manager.ProjectStateManager(
            output_path
        ).load_state()
        raw_state = _state_schema.StateManager(output_path).load()
        # Validate the ledger too: a malformed resume pointer must fail before
        # any mutation even though it owns no applied state.
        recovery_ledger = _state._load_apply_recovery_ledger(output_path)
        legacy_state = (
            _state._load_legacy_ledger_state(output_path)
            if recovery_ledger is not None
            else None
        )
    except _state_schema.StateError as error:
        click.secho(
            f"\n❌ Failed to load existing project state: {error}",
            fg="red",
            err=True,
        )
        raise click.Abort() from error
    existing_state = _state._merge_legacy_recovery_state(
        existing_state, legacy_state, project_path=output_path
    )
    if existing_state is None:
        return

    raw_module_names = set(raw_state.modules) if raw_state is not None else set()
    module_names = set(existing_state.modules)
    preflight_config = _config._read_normalized_desired_config(config_path)
    if preflight_config is None:
        return
    configured_modules = set(preflight_config.modules)
    module_names.update(configured_modules)
    module_names.update(_required_modules.resolve_required_modules(configured_modules))
    delta = _delta.compute_delta(preflight_config, existing_state)
    if getattr(delta, "package_changed", False) is True:
        raise click.ClickException(
            f"{config_path} names project package "
            f"'{delta.new_package}', but the recorded state records "
            f"'{delta.old_package}'. Package renames are not supported "
            f"after generation; reconcile {config_path} with the recorded "
            "package (or restore the recorded state) and re-run your "
            "original 'quickscale apply' invocation. "
            "No project files were changed."
        )
    shipped_manifests = load_shipped_contract_manifests(module_names)
    pending_dependencies = apply_pending_dependencies(
        output_path,
        shipped_manifests=shipped_manifests,
        delta_has_changes=delta.has_changes,
        has_pending_recovery=recovery_ledger is not None,
        discard_recovery=discard_recovery,
    )

    verified_first_installs: set[str] = set()
    if recovery_ledger is not None:
        verified_first_installs = verified_first_install_modules(
            output_path,
            set(existing_state.modules),
            raw_module_names,
            module_names,
        )
    enforce_shipped_contract_vintage(
        state_with_first_install_adoption(
            existing_state,
            module_names,
            shipped_manifests,
            verified_first_installs=verified_first_installs,
        ),
        module_names,
        operation="'quickscale apply'",
        acknowledged=acknowledged or confirmed,
        allow_mechanical_steps=True,
        applied_mechanical_classes=applied_mechanical_step_classes(output_path),
        confirming=confirmed,
        project_path=output_path,
        writes_managed_files=True,
        records_verified_steps=True,
        pending_dependencies=pending_dependencies,
        package_sync_pending=package_install_pending(
            output_path,
            delta_has_changes=delta.has_changes,
            has_pending_recovery=recovery_ledger is not None,
            discard_recovery=discard_recovery,
        ),
        check_recorded_package_proof=True,
    )
