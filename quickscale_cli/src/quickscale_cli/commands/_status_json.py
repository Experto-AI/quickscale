"""JSON rendering for the status command.

Implementation detail of :mod:`quickscale_cli.commands._status_display`;
that module imports these names so existing import paths and patch
targets keep working.
"""

from __future__ import annotations

import copy
from pathlib import Path

import click

from quickscale_core.manifest import ModuleManifest
from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_core.schema.state_schema import QuickScaleState

import quickscale_core.schema.delta as _delta
import quickscale_cli.commands._status_context as _status_context


def _gate_json_adoption_steps(drift_diagnostics: dict) -> dict:
    """Return JSON drift with shipped apply instructions withheld.

    Apply refuses ambiguous and stranded roots, so JSON consumers must
    not receive the contract-vintage adoption steps as instructions;
    the diagnostic step facts stay.
    """
    gated = copy.deepcopy(drift_diagnostics)
    vintage = gated.get("contract_vintage")
    if isinstance(vintage, dict):
        for key in ("project_steps_behind", "modules_behind"):
            for step in vintage.get(key) or []:
                if isinstance(step, dict):
                    step["manual_adoption_steps"] = []
    return gated


def _pending_changes_json(
    project_path: Path,
    config: QuickScaleConfig,
    state: QuickScaleState | None,
    manifests: dict[str, ModuleManifest] | None,
    ambiguous_roots: tuple[Path, Path] | None,
    ambiguous_paths: list[str] | None,
    symlinked_target: bool,
) -> tuple[dict, bool]:
    """Build the pending-changes JSON object and its package-conflict flag."""
    delta = _delta.compute_delta(config, state, manifests)
    recorded_slug = _status_context._effective_recorded_slug(project_path, state)
    slug_conflict = recorded_slug is not None and config.project.slug != recorded_slug
    recorded_package, package_conflict = _status_context._effective_package_conflict(
        project_path, state, config
    )
    pending: dict = {
        "has_changes": delta.has_changes
        or slug_conflict
        or package_conflict
        or ambiguous_roots is not None
        or symlinked_target,
        "slug_conflict": slug_conflict,
        "package_conflict": package_conflict,
        "recorded_package": recorded_package,
        "configuration_slug": config.project.slug,
        "recorded_slug": recorded_slug,
        "modules_to_add": delta.modules_to_add,
        "modules_to_remove": delta.modules_to_remove,
        "modules_unchanged": delta.modules_unchanged,
        "theme_changed": delta.theme_changed,
        "package_changed": delta.package_changed,
    }
    if ambiguous_paths:
        pending["ambiguous_project_roots"] = ambiguous_paths
    if symlinked_target:
        pending["symlinked_target"] = True
    return pending, package_conflict


def _build_json_output(
    project_path: Path,
    config_path: Path | None,
    state: QuickScaleState | None,
    config: QuickScaleConfig | None,
    manifests: dict[str, ModuleManifest] | None = None,
    drift_diagnostics: dict | None = None,
) -> dict:
    """Build JSON output for status command."""

    output: dict = {
        "project_path": str(project_path),
        "has_config": config_path is not None and config_path.exists(),
        "has_state": state is not None,
    }
    ambiguous_roots = _status_context._ambiguous_project_roots(
        project_path,
        config.project.slug
        if config is not None
        else (_status_context._raw_config_slug(config_path) if config_path else None),
    )
    ambiguous_paths = (
        [str(path) for path in ambiguous_roots] if ambiguous_roots else None
    )
    symlinked_target = (
        _status_context._symlinked_project_target(
            project_path,
            config.project.slug
            if config is not None
            else (
                _status_context._raw_config_slug(config_path) if config_path else None
            ),
        )
        is not None
    )

    if state:
        output["state"] = {
            "version": state.version,
            "project": {
                "slug": state.project.slug,
                "package": state.project.package,
                "theme": state.project.theme,
                "created_at": state.project.created_at,
                "last_applied": state.project.last_applied,
            },
            "modules": {
                name: {
                    "version": module.version,
                    "commit_sha": module.commit_sha,
                    "embedded_at": module.embedded_at,
                }
                for name, module in state.modules.items()
            },
        }

    package_conflict = False
    if config:
        output["config"] = {
            "version": config.version,
            "project": {
                "slug": config.project.slug,
                "package": config.project.package,
                "theme": config.project.theme,
            },
            "modules": list(config.modules.keys()),
            "docker": {
                "start": config.docker.start,
                "build": config.docker.build,
            },
        }

        pending, package_conflict = _pending_changes_json(
            project_path,
            config,
            state,
            manifests,
            ambiguous_roots,
            ambiguous_paths,
            symlinked_target,
        )
        output["pending_changes"] = pending

    docker_status = _status_context._get_docker_status(project_path)
    if docker_status:
        output["docker"] = docker_status
    _status_context._add_stranded_swap_backup(output, project_path)
    if ambiguous_paths:
        output["ambiguous_project_roots"] = ambiguous_paths

    if drift_diagnostics is not None:
        stranded = (
            _status_context._pending_stranded_swap_backup(project_path) is not None
        )
        if ambiguous_paths or stranded or symlinked_target or package_conflict:
            output["drift"] = _gate_json_adoption_steps(drift_diagnostics)
        else:
            output["drift"] = drift_diagnostics

    return output


def _display_package_conflict(
    project_path: Path,
    state: QuickScaleState | None,
    config: QuickScaleConfig | None,
) -> bool:
    """Display the package disagreement warning; return whether one exists."""
    if config is None:
        return False
    recorded_package = _status_context._effective_recorded_package(project_path, state)
    if recorded_package is None or config.project.package == recorded_package:
        return False
    click.secho(
        f"\n⚠️  Project package differs: configuration names "
        f"'{config.project.package}' but recorded state names "
        f"'{recorded_package}'; reconcile quickscale.yml or the recorded "
        "state before apply — apply refuses this package disagreement",
        fg="yellow",
    )
    return True
