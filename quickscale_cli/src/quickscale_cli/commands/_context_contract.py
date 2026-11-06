"""Pre-apply generated-project contract enforcement."""

from __future__ import annotations

from pathlib import Path

import click

import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._state as _state
import quickscale_core.manifest.required_modules as _required_modules
import quickscale_core.project_state_manager as _project_state_manager
import quickscale_core.schema.config_schema as _config_schema
import quickscale_core.schema.state_schema as _state_schema
from quickscale_cli.commands._contract_vintage_support import (
    applied_mechanical_step_classes,
)
from quickscale_cli.commands.contract_vintage import enforce_shipped_contract_vintage


def _enforce_apply_contract_vintage_preflight(
    config_path: Path,
    output_path: Path,
    *,
    acknowledged: bool,
    confirmed: bool = False,
) -> None:
    """Refuse incompatible existing projects before config normalization writes."""
    if not output_path.exists():
        return

    # An update journal means a module-set transaction was interrupted.  Apply
    # would finalize state over the mixed set and the next update would then
    # undo it by restoring the journal's pre-update content, so recover first.
    if _module_update_journal._update_journal_path(output_path).exists():
        click.secho(
            "\n❌ An interrupted module update is pending.",
            fg="red",
            bold=True,
            err=True,
        )
        click.echo(
            "💡 Run 'quickscale update' to restore or finish the recorded module "
            "set before applying.",
            err=True,
        )
        raise click.Abort()

    try:
        existing_state = _project_state_manager.ProjectStateManager(
            output_path
        ).load_state()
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

    module_names = set(existing_state.modules)
    try:
        preflight_config = _config_schema.validate_config(config_path.read_text())
    except _config_schema.ConfigValidationError, OSError:
        return
    configured_modules = set(preflight_config.modules)
    module_names.update(configured_modules)
    module_names.update(_required_modules.resolve_required_modules(configured_modules))

    enforce_shipped_contract_vintage(
        existing_state,
        module_names,
        operation="'quickscale apply'",
        acknowledged=acknowledged or confirmed,
        allow_mechanical_steps=True,
        applied_mechanical_classes=applied_mechanical_step_classes(output_path),
        confirming=confirmed,
        project_path=output_path,
        writes_managed_files=True,
        records_verified_steps=True,
    )
