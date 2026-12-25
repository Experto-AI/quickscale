"""Planning and admission helpers for ``quickscale remove``.

Implementation detail of :mod:`quickscale_cli.commands.remove_command`.
The read-only loading, plan-building inputs, state publication and
admission helpers live beside the command surface in their own module, so
the command module stays below the source-size gate.
"""

from __future__ import annotations

import copy
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

import click
import yaml

import quickscale_core.project_state_hashes as _project_state_hashes
import quickscale_core.utils.git_errors as _git_errors
import quickscale_core.utils.git_naming as _git_naming
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.config_schema import (
    QuickScaleConfig,
    validate_config,
)
from quickscale_core.schema.state_schema import (
    QuickScaleState,
    StateManager,
    build_state_payload,
)

import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._remove_dependency as _remove_dependency
import quickscale_cli.commands._remove_recovery as _remove_recovery
import quickscale_cli.commands._remove_recovery_digest as _digest
import quickscale_cli.commands._remove_recovery_publish as _publish
import quickscale_cli.commands._remove_recovery_record as _record
from quickscale_cli.commands._remove_recovery_record import (
    RemovalRecord,
    RemovalRecoveryError,
    ResumeOutcome,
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


def _resolve_project_package(
    qs_config: QuickScaleConfig | None,
    state: QuickScaleState | None,
) -> str:
    """Resolve the generated project package from strict preflight inputs.

    When both desired and recorded identities exist they must agree: a
    package-only edit in ``quickscale.yml`` is a rename this command does
    not support, so it refuses before any removal write instead of
    silently preferring the desired package over the recorded one.
    """
    if qs_config is not None and state is not None:
        if qs_config.project.package != state.project.package:
            raise click.ClickException(
                "quickscale.yml names project package "
                f"'{qs_config.project.package}', but .quickscale/state.yml "
                f"records '{state.project.package}'. Package renames are "
                "not supported after generation; reconcile quickscale.yml "
                "with the recorded package (or restore the recorded "
                "state) and re-run the command. No files were changed."
            )
        return qs_config.project.package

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
    record: RemovalRecord,
) -> RemovalRecord:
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
    record = _record.record_output(
        project_path,
        record,
        ".quickscale/state.yml",
        _digest.digest_bytes(first),
    )
    record = _record.record_output(
        project_path,
        record,
        ".quickscale/state.yml",
        _digest.digest_bytes(final),
    )
    published = state_manager.save(updated_state)
    if _digest.digest_bytes(published) not in record.outputs.get(
        ".quickscale/state.yml", ()
    ):
        record = _record.record_output(
            project_path,
            record,
            ".quickscale/state.yml",
            _digest.digest_bytes(published),
        )
    state_manager.flush_empty_consolidated_sections()
    return _publish.record_output_paths(project_path, record, [".quickscale/state.yml"])


def _record_regenerated_managed_hashes(
    project_path: Path,
    project_package: str,
    record: RemovalRecord,
) -> RemovalRecord:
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
    record = _record.record_output(
        project_path,
        record,
        ".quickscale/state.yml",
        _digest.digest_bytes(text.encode("utf-8")),
    )
    published = project_state_manager.save_state(state)
    if _digest.digest_bytes(published) not in record.outputs.get(
        ".quickscale/state.yml", ()
    ):
        record = _record.record_output(
            project_path,
            record,
            ".quickscale/state.yml",
            _digest.digest_bytes(published),
        )
    return _publish.record_output_paths(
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
    fallback: RemovalRecord,
) -> RemovalRecord:
    """Prefer the durable record, which may carry outputs newer than *fallback*."""
    try:
        current = _record.load_record(project_path)
    except RemovalRecoveryError:
        return fallback
    if current is not None and current.transaction_id == fallback.transaction_id:
        return current
    return fallback


def _pending_record(project_path: Path) -> RemovalRecord | None:
    """Load the pending removal record, converting refusals to Click errors."""
    try:
        return _record.load_record(project_path)
    except RemovalRecoveryError as error:
        raise click.ClickException(str(error)) from error


def _resume(project_path: Path, module_name: str) -> ResumeOutcome:
    """Resume or settle a pending removal record for *module_name*."""
    try:
        return _remove_recovery.resume(project_path, module=module_name)
    except RemovalRecoveryError as error:
        raise click.ClickException(str(error)) from error


def _enforce_remove_admission(project_path: Path, module_name: str) -> None:
    """Refuse a sibling's unfinished work or another module's removal."""
    try:
        _operation_admission.enforce_project_admission(
            project_path,
            operation="remove",
            module=module_name,
        )
    except RemovalRecoveryError as error:
        raise click.ClickException(str(error)) from error
