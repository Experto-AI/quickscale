"""Text and JSON rendering for the status command.
Implementation detail of :mod:`quickscale_cli.commands.status_command`; that module re-exports every name defined here (Module Conventions rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

import copy
from pathlib import Path

import click

from quickscale_core.manifest import ModuleManifest
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_core.schema.state_schema import (
    QuickScaleState,
    StateManager,
)


import quickscale_core.schema.delta as _delta
import quickscale_cli.commands._status_context as _status_context
import quickscale_core.project_state_drift as _project_state_drift
import quickscale_core.project_state_hashes as _project_state_hashes
import quickscale_core.config as _config
import quickscale_core.schema.state_schema as _state_schema


def _display_project_info(state: QuickScaleState) -> None:
    """Display project information from state"""
    click.echo("\n📁 Project Information:")
    click.echo(f"   Slug: {state.project.slug}")
    click.echo(f"   Package: {state.project.package}")
    click.echo(f"   Theme: {state.project.theme}")
    click.echo(
        f"   Created: {_status_context._format_datetime(state.project.created_at)}"
    )
    click.echo(
        f"   Last Applied: {_status_context._format_datetime(state.project.last_applied)}"
    )


def _display_modules(state: QuickScaleState) -> None:
    """Display applied modules from state"""
    click.echo("\n📦 Applied Modules:")
    if not state.modules:
        click.echo("   (none)")
        return

    for name, module in state.modules.items():
        version_str = f"v{module.version}" if module.version else "unknown"
        embedded_at = (
            _status_context._format_datetime(module.embedded_at)
            if module.embedded_at
            else "unknown"
        )
        click.echo(f"   • {name} ({version_str}) - embedded {embedded_at}")


def _display_pending_changes(
    config: QuickScaleConfig | None,
    state: QuickScaleState | None,
    manifests: dict[str, ModuleManifest] | None = None,
    *,
    project_path: Path | None = None,
) -> None:
    """Display pending changes between config and state"""
    if config is None:
        return

    delta = _delta.compute_delta(config, state, manifests)
    show_pending, advice = _status_context._pending_changes_guidance(
        project_path, config, state, delta.has_changes
    )
    if show_pending:
        click.echo("\n⚡ Pending Changes:")
        if delta.has_changes:
            change_summary = _delta.format_delta(delta)
            for line in change_summary.splitlines():
                click.echo(f"   {line}")
        click.echo(advice)
    else:
        click.secho("\n✅ Configuration matches applied state", fg="green")


def _display_docker_status(project_path: Path | None = None) -> None:
    status = _status_context._get_docker_status(project_path)

    if status is None:
        return

    click.echo("\n🐳 Docker Status:")
    for name, state in status.items():
        if "Up" in state or "running" in state.lower():
            color = "green"
        elif "Exited" in state or "stopped" in state.lower():
            color = "yellow"
        else:
            color = "white"
        click.secho(f"   • {name}: {state}", fg=color)


def _display_drift_warnings(state_manager: StateManager) -> None:
    """Display warnings about state/filesystem drift"""
    drift = state_manager.verify_filesystem()

    if drift["orphaned_modules"]:
        click.echo("\n⚠️  Orphaned Modules (in filesystem but not in state):")
        for module in drift["orphaned_modules"]:
            click.secho(f"   • {module}", fg="yellow")
        click.echo("   These modules may have been manually added.")

    if drift["missing_modules"]:
        click.echo("\n⚠️  Missing Modules (in state but not in filesystem):")
        for module in drift["missing_modules"]:
            click.secho(f"   • {module}", fg="red")
        click.echo("   These modules may have been manually removed.")


def _display_managed_file_drift_warnings(
    project_state_manager: ProjectStateManager,
    slug_conflict: bool = False,
    stranded_backup: bool = False,
    ambiguous_roots: tuple[Path, Path] | None = None,
    symlinked_target: bool = False,
) -> None:
    """Display warnings about managed wiring files that drifted since apply."""
    drifted = project_state_manager.detect_managed_file_drift()
    if not drifted:
        return

    click.echo("\n⚠️  Managed file drift detected (file changed since last apply):")
    for record in drifted:
        click.secho(
            f"   • {record.path} (expected hash {record.hash[:12]}…)",
            fg="yellow",
        )
    click.echo(
        _status_context._managed_file_drift_advice(
            stranded_backup,
            slug_conflict,
            ambiguous_roots,
            symlinked_target=symlinked_target,
        )
    )


def _display_version_drift_warnings(
    project_state_manager: ProjectStateManager,
    slug_conflict: bool = False,
    stranded_backup: bool = False,
    ambiguous_roots: tuple[Path, Path] | None = None,
    symlinked_target: bool = False,
) -> None:
    """Display warnings about module version drift between state and config."""
    try:
        state = project_state_manager.load_state()
        config = project_state_manager.load_config()
    except (
        _config.ConfigError,
        _state_schema.StateError,
        OSError,
    ) as error:
        click.echo(
            f"\n⚠️  Could not check version drift between .quickscale/state.yml "
            f"and .quickscale/config.yml: {error}"
        )
        return

    drift = _project_state_drift.check_version_drift(state, config)
    if not drift:
        return

    click.echo(
        "\n⚠️  Module version drift between .quickscale/state.yml and "
        ".quickscale/config.yml:"
    )
    for warning in drift:
        click.secho(f"   • {warning.message}", fg="yellow")
    click.echo(
        _status_context._version_drift_advice(
            stranded_backup,
            slug_conflict,
            ambiguous_roots,
            symlinked_target=symlinked_target,
        )
    )


def _display_state_consolidation(diagnostics: dict) -> None:
    """Display state-consolidation and legacy-file diagnostics."""
    if diagnostics["state_consolidated"]:
        click.secho("   State consolidation: ✅ consolidated", fg="green")
    else:
        click.secho(
            "   State consolidation: ⚠️  legacy mode (read-through import active)",
            fg="yellow",
        )

    legacy = diagnostics["legacy_files_present"]
    if legacy:
        if diagnostics["legacy_compat_active"]:
            click.secho(
                f"   Legacy files on disk: {', '.join(legacy)} (active compatibility inputs)",
                fg="yellow",
            )
        else:
            click.echo(
                f"   Legacy files on disk: {', '.join(legacy)} (ignored — consolidated)"
            )
    else:
        click.echo("   Legacy files on disk: none")


def _display_module_tracking(diagnostics: dict) -> None:
    """Display module tracking completeness."""
    mt = diagnostics["module_tracking"]
    if mt["total"] == 0:
        click.echo("   Module tracking: (no modules)")
    elif mt["needs_consolidation"]:
        click.secho(
            f"   Module tracking: {mt['consolidated']}/{mt['total']} consolidated"
            f" — needs consolidation: {', '.join(mt['needs_consolidation'])}",
            fg="yellow",
        )
    else:
        click.secho(
            f"   Module tracking: {mt['consolidated']}/{mt['total']} fully consolidated",
            fg="green",
        )


def _display_managed_files(diagnostics: dict) -> None:
    """Display managed-file consolidation status."""
    if diagnostics["managed_files_consolidated"]:
        click.secho("   Managed files: ✅ consolidated in state.yml", fg="green")
        return
    legacy_hashes_present = (
        _project_state_hashes.FILE_HASHES_FILENAME
        in diagnostics["legacy_files_present"]
    )
    if legacy_hashes_present and diagnostics["legacy_compat_active"]:
        click.secho(
            f"   Managed files: ⚠️  using legacy {_project_state_hashes.FILE_HASHES_FILENAME}",
            fg="yellow",
        )
    elif legacy_hashes_present:
        click.secho(
            f"   Managed files: no records (legacy "
            f"{_project_state_hashes.FILE_HASHES_FILENAME} ignored)",
            fg="yellow",
        )
    else:
        click.echo("   Managed files: no records")


def _display_filesystem_drift(diagnostics: dict) -> None:
    """Display typed filesystem drift diagnostics."""
    fs = diagnostics["filesystem_drift"]
    orphaned = fs["orphaned_modules"]
    missing = fs["missing_modules"]
    incomplete = fs.get("incomplete_modules", [])
    if not orphaned and not missing and not incomplete:
        click.secho("   Filesystem drift: ✅ clean", fg="green")
    else:
        parts: list[str] = []
        if orphaned:
            parts.append(f"{len(orphaned)} orphaned ({', '.join(orphaned)})")
        if missing:
            parts.append(f"{len(missing)} missing ({', '.join(missing)})")
        if incomplete:
            parts.append(f"{len(incomplete)} incomplete ({', '.join(incomplete)})")
        click.secho(f"   Filesystem drift: ⚠️  {'; '.join(parts)}", fg="yellow")

    if incomplete:
        click.echo(
            "\n⚠️  Incomplete Modules (directory present but module.yml missing):"
        )
        for module in incomplete:
            click.secho(f"   • {module}", fg="yellow")
        click.echo(
            "   These modules need a valid module.yml before they can be applied."
        )


def _display_managed_file_drift(diagnostics: dict) -> None:
    """Display managed-file content drift."""
    mf_drift = diagnostics["managed_file_drift"]
    if not mf_drift:
        click.secho("   Managed file drift: ✅ clean", fg="green")
    else:
        paths = ", ".join(r["path"] for r in mf_drift)
        click.secho(
            f"   Managed file drift: ⚠️  {len(mf_drift)} drifted ({paths})",
            fg="yellow",
        )


def _display_region_drift(
    diagnostics: dict,
    slug_conflict: bool = False,
    stranded_backup: bool = False,
    ambiguous_roots: tuple[Path, Path] | None = None,
    symlinked_target: bool = False,
) -> None:
    """Display managed-region marker and content drift."""
    entries = diagnostics.get("region_drift", [])
    if not entries:
        click.secho("   Region drift: ✅ clean", fg="green")
        return

    reconcile_first = _status_context._apply_refusal_prefix(
        stranded_backup,
        slug_conflict,
        ambiguous_roots,
        symlinked_target=symlinked_target,
    )
    labels = {
        "markers_missing": "missing marker pair",
        "markers_malformed": "malformed marker pair",
        "modified": "modified since last apply",
        "unreadable": "file unreadable",
    }
    missing = [entry for entry in entries if entry["state"] == "markers_missing"]
    click.secho(
        f"   Region drift: ⚠️  {len(entries)} region(s) drifted",
        fg="yellow",
    )
    for entry in entries:
        label = labels.get(str(entry["state"]), str(entry["state"]))
        click.echo(f"     {entry['path']} [{entry['region']}]: {label}")
    if missing:
        click.echo(
            reconcile_first
            + "     Add each missing marker pair, then run 'quickscale apply' "
            "(or 'quickscale update' when the project embeds modules) to "
            "refresh and record the region; no adoption flag is needed. A "
            "body modified since the last apply is refreshed by the same "
            "plain run, and 'quickscale status' lists any pending manual step "
            "that still needs your edit."
        )
    malformed = [entry for entry in entries if entry["state"] == "markers_malformed"]
    if malformed:
        click.echo(
            reconcile_first
            + "     Fix each malformed marker pair first: a region-bearing file "
            "must carry exactly one start marker and one end marker, in that "
            "order, and the sync refuses a malformed pair. Then run "
            "'quickscale apply' (or 'quickscale update' when the project "
            "embeds modules) to refresh and record the region."
        )
    unreadable = [entry for entry in entries if entry["state"] == "unreadable"]
    if unreadable:
        click.echo(
            reconcile_first
            + "     Make each unreadable region file readable, then run "
            "'quickscale apply' (or 'quickscale update' when the project "
            "embeds modules) to refresh and record the region."
        )
    refreshable = [entry for entry in entries if entry["state"] == "modified"]
    if refreshable:
        click.echo(
            reconcile_first
            + "     Run 'quickscale apply' (or 'quickscale update' when the "
            "project embeds modules) to refresh and record the region; no "
            "adoption flag is needed."
        )


def _display_module_content_drift(diagnostics: dict) -> None:
    """Display embedded module edits against each recorded commit tree."""
    entries = diagnostics.get("module_content_drift", [])
    changed = [entry for entry in entries if entry.get("changed_paths")]
    unverifiable = [entry for entry in entries if entry.get("unverifiable_reason")]

    if changed:
        modules = ", ".join(entry["module"] for entry in changed)
        click.secho(
            f"   Module content drift: ⚠️  {len(changed)} module(s) edited ({modules})",
            fg="yellow",
        )
        for entry in changed:
            click.echo(f"     {entry['module']}:")
            for path in entry["changed_paths"]:
                click.secho(f"       • {path}", fg="yellow")
        click.echo(
            "     Restore the recorded content or use "
            "'quickscale update --allow-local-changes' to proceed."
        )
    elif not unverifiable:
        click.secho("   Module content drift: ✅ clean", fg="green")

    if unverifiable:
        modules = ", ".join(entry["module"] for entry in unverifiable)
        click.secho(
            f"   Module content check: ⚠️  unverifiable for {modules}",
            fg="yellow",
        )
        for entry in unverifiable:
            click.echo(f"     {entry['module']}: {entry['unverifiable_reason']}")


def _display_template_overrides(diagnostics: dict) -> None:
    """Display module template overrides and likely misplaced copies."""
    entries = diagnostics.get("template_overrides") or {}
    overrides = entries.get("overrides", [])
    misplaced = entries.get("misplaced", [])
    if not overrides and not misplaced:
        return

    click.echo("\n🧩 Module Template Overrides:")
    for entry in overrides:
        suffix = (
            " — differs (this copy is behind the module template)"
            if entry.get("differs")
            else ""
        )
        click.echo(f"   • {entry['path']} (shadows {entry['module']}){suffix}")
    for entry in misplaced:
        kind = "folder" if entry.get("directory") else "file"
        click.secho(
            f"   • {entry['path']} (module {entry['module']}, {kind}) shadows no "
            "module template — likely misplaced",
            fg="yellow",
        )
    if misplaced:
        click.echo(
            "   Override at the module template's own relative path under "
            "templates/, not under the module's package name."
        )
    if overrides:
        click.echo(
            "   An override stops receiving the module's fixes; compare and port "
            "changes after an update, or delete the copy to take the module's "
            "current template."
        )


def _display_version_drift(diagnostics: dict) -> None:
    """Display module-version drift."""
    vd = diagnostics["version_drift"]
    if not vd:
        click.secho("   Version drift: ✅ clean", fg="green")
    else:
        modules_str = ", ".join(w["module"] for w in vd)
        click.secho(
            f"   Version drift: ⚠️  {len(vd)} disagreement(s) ({modules_str})",
            fg="yellow",
        )


def _display_behind_project_steps(project_steps_behind: list) -> None:
    """Name each unrecorded project step and what it requires."""
    for entry in project_steps_behind:
        if entry.get("class") == "package":
            requirement = (
                f"quickscale-core and quickscale-ui >= {entry.get('package_minimum')}"
            )
        else:
            requirement = f"project_contract >= {entry['minimum']}"
        click.secho(
            f"\n   • generated project ({entry['id']}) requires {requirement}",
            fg="yellow",
        )
        if entry.get("title"):
            click.echo(f"     {entry['title']}")
        for step in entry.get("manual_adoption_steps", []):
            click.echo(f"     {step}")
        for problem in entry.get("proof_problems", []):
            click.echo(f"     {problem}")


def _display_recorded_failures(
    failures: list, heading: str, *, footer: str | None = None
) -> None:
    """Name each recorded step a current recheck no longer proves."""
    if not failures:
        return
    click.secho(f"\n   {heading}: {len(failures)} ⚠️", fg="yellow")
    for entry in failures:
        click.secho(f"     • {entry['id']}", fg="yellow")
        for target in entry.get("targets", []):
            target_path = target.get("path") or "<unresolved target>"
            click.echo(f"       {target_path}: {target.get('reason', '')}")
    if footer is not None:
        click.echo(footer)


def _display_contract_vintage(
    diagnostics: dict,
    slug_conflict: bool = False,
    project_path: Path | None = None,
    stranded_backup: bool = False,
    ambiguous_roots: tuple[Path, Path] | None = None,
    symlinked_target: bool = False,
) -> None:
    """Display contract-vintage diagnostics."""
    cv = diagnostics.get("contract_vintage", {})
    module_count = cv.get("module_count", 0)
    behind_count = cv.get("modules_behind_count", 0)
    modules_behind = cv.get("modules_behind", [])
    project_step_count = cv.get("project_step_count", 0)
    project_steps_behind = cv.get("project_steps_behind", [])
    project_contract = cv.get("project_contract")
    package_failures = cv.get("package_proof_failures", [])

    click.echo("")
    click.secho("🏛️  Contract Vintage:", bold=True)
    symlinked_target = symlinked_target or (
        project_path is not None and project_path.is_symlink()
    )
    prerequisite = _status_context._adoption_prerequisite(
        stranded_backup, ambiguous_roots, symlinked_target=symlinked_target
    )
    if prerequisite:
        click.secho(prerequisite, fg="yellow")

    if project_contract is None:
        msg = _status_context._contract_vintage_no_state_message(
            project_path,
            has_state=cv.get("has_state", True),
            slug_conflict=slug_conflict,
            ambiguous_roots=ambiguous_roots,
            symlinked_target=symlinked_target,
        )
        click.secho(msg, fg="yellow")
    else:
        click.echo(f"   Project contract: {project_contract}")

    if cv.get("below_direct_upgrade_floor"):
        click.secho(
            f"   Direct-upgrade floor: {cv.get('direct_upgrade_floor')} — this "
            "project is below the floor; reach the migrated baseline first "
            "before a direct upgrade (see the user manual's contract-vintage "
            "section).",
            fg="yellow",
        )

    if project_step_count == 0:
        click.echo("   Generated-project contract steps: none declared")
    elif not project_steps_behind and not package_failures:
        click.secho(
            f"   Generated-project contract steps: {project_step_count}/"
            f"{project_step_count} satisfied ✅",
            fg="green",
        )
    elif not project_steps_behind:
        click.secho(
            f"   Generated-project contract steps: {project_step_count}/"
            f"{project_step_count} recorded — {len(package_failures)} recorded "
            "package step(s) failing effective pin proof ⚠️",
            fg="yellow",
        )
    else:
        satisfied_count = (
            project_step_count - len(project_steps_behind) - len(package_failures)
        )
        package_note = (
            f"; {len(package_failures)} recorded package step(s) failing "
            "effective pin proof"
            if package_failures
            else ""
        )
        click.secho(
            f"   Generated-project contract steps: "
            f"{satisfied_count}/{project_step_count}"
            f" satisfied — {len(project_steps_behind)} step(s) behind"
            f"{package_note} ⚠️",
            fg="yellow",
        )
        _display_behind_project_steps(project_steps_behind)

    _display_recorded_failures(
        cv.get("content_check_failures", []),
        "Recorded steps failing their content check",
    )
    _display_recorded_failures(
        package_failures,
        "Recorded package steps failing their effective pin proof",
        footer=_status_context._package_proof_footer(
            stranded_backup, slug_conflict, symlinked_target=symlinked_target
        ),
    )

    if module_count == 0:
        click.echo("   Module vintage requirements: none declared")
    elif behind_count == 0:
        click.secho(
            f"   Module vintage: {module_count}/{module_count} satisfied ✅",
            fg="green",
        )
    else:
        click.secho(
            f"   Module vintage: {module_count - behind_count}/{module_count}"
            f" satisfied — {behind_count} module(s) behind ⚠️",
            fg="yellow",
        )
        for entry in modules_behind:
            detail = (
                f"adoption step {entry['id']} (introduced in {entry['minimum']})"
                " is not recorded"
                if entry.get("id")
                else f"requires project_contract >= {entry['minimum']}"
            )
            click.secho(f"\n   • {entry['module']} {detail}", fg="yellow")
            steps = entry.get("manual_adoption_steps", [])
            for step in steps:
                click.echo(f"     {step}")


def _display_drift_diagnostics(
    diagnostics: dict,
    slug_conflict: bool = False,
    project_path: Path | None = None,
    stranded_backup: bool = False,
    ambiguous_roots: tuple[Path, Path] | None = None,
    symlinked_target: bool = False,
) -> None:
    """Display M2 drift and compatibility diagnostics in text format."""
    click.echo("\n🔍 M2 Drift & Compatibility:")
    _display_state_consolidation(diagnostics)
    _display_module_tracking(diagnostics)
    _display_managed_files(diagnostics)
    _display_filesystem_drift(diagnostics)
    _display_managed_file_drift(diagnostics)
    _display_region_drift(
        diagnostics,
        slug_conflict,
        stranded_backup,
        ambiguous_roots,
        symlinked_target=symlinked_target,
    )
    _display_module_content_drift(diagnostics)
    _display_version_drift(diagnostics)
    _display_contract_vintage(
        diagnostics,
        slug_conflict,
        project_path,
        stranded_backup,
        ambiguous_roots,
        symlinked_target=symlinked_target,
    )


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

        delta = _delta.compute_delta(config, state, manifests)
        recorded_slug = _status_context._effective_recorded_slug(project_path, state)
        slug_conflict = (
            recorded_slug is not None and config.project.slug != recorded_slug
        )
        output["pending_changes"] = {
            "has_changes": delta.has_changes
            or slug_conflict
            or ambiguous_roots is not None
            or symlinked_target,
            "slug_conflict": slug_conflict,
            "configuration_slug": config.project.slug,
            "recorded_slug": recorded_slug,
            "modules_to_add": delta.modules_to_add,
            "modules_to_remove": delta.modules_to_remove,
            "modules_unchanged": delta.modules_unchanged,
            "theme_changed": delta.theme_changed,
        }
        if ambiguous_paths:
            output["pending_changes"]["ambiguous_project_roots"] = ambiguous_paths
        if symlinked_target:
            output["pending_changes"]["symlinked_target"] = True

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
        if ambiguous_paths or stranded or symlinked_target:
            output["drift"] = _gate_json_adoption_steps(drift_diagnostics)
        else:
            output["drift"] = drift_diagnostics

    return output


def _display_text_status(
    project_path: Path,
    state: QuickScaleState | None,
    config: QuickScaleConfig | None,
    config_path: Path | None,
    state_path: Path | None,
    state_manager: StateManager,
    project_state_manager: ProjectStateManager,
    manifests: dict[str, ModuleManifest] | None = None,
    drift_diagnostics: dict | None = None,
) -> None:
    """Display status in text format."""
    click.echo("\n🔍 QuickScale Project Status")
    click.echo("=" * 40)

    if state is None and config is None:
        click.secho("\n⚠️  No state or configuration found", fg="yellow")
        click.echo("   This might be a new or corrupted project.")
        if config_path:
            click.echo(f"\n   Expected config: {config_path}")
        if state_path:
            click.echo(f"   Expected state: {state_path}")
        _status_context._display_stranded_swap_guidance(project_path)
        raise click.Abort()

    recorded_slug = _status_context._effective_recorded_slug(project_path, state)
    slug_conflict = (
        config is not None
        and recorded_slug is not None
        and config.project.slug != recorded_slug
    )

    if slug_conflict and config is not None:
        click.secho(
            f"\n⚠️  Project slug differs: configuration names "
            f"'{config.project.slug}' but recorded state names "
            f"'{recorded_slug}'; reconcile quickscale.yml or the recorded "
            "state before apply — apply refuses this identity",
            fg="yellow",
        )

    target_slug = (
        config.project.slug
        if config is not None
        else (_status_context._raw_config_slug(config_path) if config_path else None)
    )
    symlinked_path = _status_context._symlinked_project_target(
        project_path, target_slug
    )
    symlinked_target = symlinked_path is not None
    if symlinked_path is not None:
        click.secho(
            f"\n⚠️  Project target is a symbolic link: {symlinked_path}; "
            "reconcile the link before apply — apply refuses a symbolic-link target",
            fg="yellow",
        )

    ambiguous_roots = _status_context._ambiguous_project_roots(
        project_path,
        target_slug,
    )
    _status_context._display_ambiguous_roots_guidance(ambiguous_roots)
    stranded_backup = (
        _status_context._pending_stranded_swap_backup(project_path) is not None
    )
    if state is not None:
        _status_context._display_stranded_swap_guidance(project_path)
    if state:
        _display_project_info(state)
        _display_modules(state)
        _display_drift_warnings(state_manager)
        _display_managed_file_drift_warnings(
            project_state_manager,
            slug_conflict,
            stranded_backup,
            ambiguous_roots,
            symlinked_target=symlinked_target,
        )
        _display_version_drift_warnings(
            project_state_manager,
            slug_conflict,
            stranded_backup,
            ambiguous_roots,
            symlinked_target=symlinked_target,
        )
    else:
        _status_context._display_missing_state_guidance(
            project_path,
            slug_conflict,
            ambiguous_roots,
            symlinked_target=symlinked_target,
        )

    if drift_diagnostics is not None:
        _display_drift_diagnostics(
            drift_diagnostics,
            slug_conflict,
            project_path,
            stranded_backup,
            ambiguous_roots,
            symlinked_target=symlinked_target,
        )
        _display_template_overrides(drift_diagnostics)

    resolved_manifests = manifests
    if resolved_manifests is None and state and state.modules:
        resolved_manifests = _status_context._load_module_manifests(
            project_path,
            list(state.modules.keys()),
        )

    _display_pending_changes(
        config, state, resolved_manifests, project_path=project_path
    )

    _display_docker_status(project_path)

    click.echo("")  # Final newline
