"""Project context assembly and fail-hard helpers for the status command.

Implementation detail of :mod:`quickscale_cli.commands.status_command`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations


from collections.abc import Mapping
from pathlib import Path

import click
import yaml

from quickscale_core.utils.regular_file import ProjectInputError, read_regular_bytes

from quickscale_core.contracts.module_discovery import ModulePresenceRecord
from quickscale_core.manifest import ModuleManifest
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_core.schema.state_schema import (
    QuickScaleState,
    StateManager,
)


import quickscale_cli.commands._generation_target as _generation_target
import quickscale_core.schema.config_schema as _config_schema
import quickscale_core.contracts.module_discovery as _module_discovery
import quickscale_core.contracts.module_catalog as _module_catalog
import quickscale_core.manifest.loader_errors as _loader_errors
import quickscale_core.schema.state_schema as _state_schema
import quickscale_core.project_state_manager as _project_state_manager
import quickscale_core.manifest.loader as _loader
import subprocess


def _get_docker_status(project_path: Path | None = None) -> dict[str, str] | None:
    """Get Docker container status if running

    The probe runs in the resolved project root, whose Compose file owns
    the containers, not in the directory status was invoked from.

    Returns:
        Dictionary with container names and status, or None if Docker not available

    """
    try:
        result = subprocess.run(
            ["docker", "compose", "ps", "--format", "{{.Name}}: {{.Status}}"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            check=False,
            cwd=str(project_path) if project_path is not None else None,
        )
        if result.returncode == 0 and result.stdout.strip():
            status = {}
            for line in result.stdout.strip().splitlines():
                if ": " in line:
                    name, state = line.split(": ", 1)
                    status[name] = state
            return status if status else None
    except FileNotFoundError:
        pass
    return None


def _format_datetime(iso_string: str) -> str:
    """Format ISO datetime string for display"""
    try:
        from datetime import datetime

        dt = datetime.fromisoformat(iso_string.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError, TypeError:
        return iso_string


def _detect_project_context() -> tuple[Path | None, Path | None, Path | None]:
    """Detect project context beside the selected configuration

    The selected configuration is the current directory's ``quickscale.yml``;
    the root selection is the one plan and apply share, so a project kept in
    a directory not named for its slug resolves to that directory here too.
    Status is read-only reporting, so it passes no slug: it selects the same
    root without refusing on identity drift it exists to report.

    Returns:
        Tuple of (project_path, config_path, state_path) - any may be None

    """
    cwd = Path.cwd()

    # Check for quickscale.yml in current directory
    config_path = cwd / "quickscale.yml"
    state_path = cwd / ".quickscale" / "state.yml"

    if config_path.exists() or state_path.exists():
        root = _generation_target._resolve_existing_project_root(config_path)
        if root is None:
            # No existing project beside the selected YAML: apply would
            # target the standalone child unless this directory is itself
            # slug-named (its precedence), so status reads that child's
            # state (retaining the selected YAML) instead of reporting no state.
            slug = _raw_config_slug(config_path)
            if slug and cwd.name != slug:
                child = cwd / slug
                if _generation_target._has_existing_project_identity(child):
                    root = child
        root = root or cwd
        resolved_state = root / ".quickscale" / "state.yml"
        return (
            root,
            config_path if config_path.exists() else None,
            resolved_state if resolved_state.exists() else None,
        )

    # Neither canonical input survived in this directory.  An interrupted
    # force swap can move both into its backup, so a stranded backup bound
    # to this directory still makes it the project root status reports on.
    if _pending_stranded_swap_backup(cwd) is not None:
        return cwd, None, None

    # Not in a QuickScale project
    return None, None, None


def _raw_config_slug(config_path: Path) -> str | None:
    """Return the slug a raw desired-YAML parse names, if readable."""
    try:
        raw_bytes = read_regular_bytes(config_path)
    except ProjectInputError, OSError:
        return None
    if raw_bytes is None:
        return None
    try:
        raw = yaml.safe_load(raw_bytes.decode("utf-8"))
    except UnicodeDecodeError, yaml.YAMLError:
        return None
    if not isinstance(raw, Mapping):
        return None
    project = raw.get("project")
    if not isinstance(project, Mapping):
        return None
    slug = project.get("slug")
    return slug if isinstance(slug, str) and slug else None


def _effective_recorded_slug(
    project_path: Path | None, state: QuickScaleState | None
) -> str | None:
    """Return the slug apply would read as recorded identity, if any.

    Authoritative state wins; a legacy recovery snapshot supplies the slug
    when ``state.yml`` is absent, matching the precedence apply validates.
    """
    if state is not None:
        return state.project.slug
    if project_path is None:
        return None
    recorded = _generation_target._recorded_project_slug(project_path)
    return recorded[0] if recorded is not None else None


def _effective_recorded_package(
    project_path: Path | None, state: QuickScaleState | None
) -> str | None:
    """Return the package apply would read as recorded identity, if any.

    Authoritative state wins; a legacy recovery snapshot supplies the
    package when ``state.yml`` is absent, matching the precedence apply
    validates for the slug.
    """
    if state is not None:
        return state.project.package
    if project_path is None:
        return None
    try:
        legacy_state = _generation_target._state._load_legacy_ledger_state(project_path)
    except _generation_target.LedgerError, OSError, UnicodeError:
        return None
    return legacy_state.project.package if legacy_state is not None else None


def _effective_package_conflict(
    project_path: Path | None,
    state: QuickScaleState | None,
    config: QuickScaleConfig,
) -> tuple[str | None, bool]:
    """Return the effective recorded package and whether desired disagrees."""
    recorded_package = _effective_recorded_package(project_path, state)
    return recorded_package, (
        recorded_package is not None and config.project.package != recorded_package
    )


def _pending_stranded_swap_backup(project_path: Path | None) -> Path | None:
    """Return the stranded swap backup apply would refuse on, if any."""
    if project_path is None:
        return None
    return _generation_target._stranded_swap_backup(project_path)


def _add_stranded_swap_backup(output: dict, project_path: Path) -> None:
    """Add the stranded swap backup to JSON output when one is pending."""
    stranded = _pending_stranded_swap_backup(project_path)
    if stranded is not None:
        output["stranded_swap_backup"] = str(stranded)


def _display_stranded_swap_guidance(project_path: Path) -> bool:
    """Display stranded-backup guidance if one is pending; return shown.

    Status cannot know the interrupted invocation's selected config, so
    it directs the operator to re-run that original command rather than
    substituting the YAML status happened to select.
    """
    stranded = _pending_stranded_swap_backup(project_path)
    if stranded is None:
        return False
    click.secho(
        f"   Interrupted apply backup at {stranded} is not settled beside {project_path}. "
        f"Recover manually before re-running apply: move the backup's `.git` directory "
        f"back into {project_path} when one is there, run `git status` in {project_path}, "
        f"then restore tracked files from the backup (moving the backed-up copies back "
        f"preserves uncommitted changes); leave tracked files still in place in "
        f"{project_path} untouched — preserved files there are live originals, including "
        f"uncommitted edits; when a backed-up path collides with live published output "
        f"at the same path, rename the live entry to a quarantine sibling name first "
        f"(preserve it — do not delete it) and move the backed-up original to its exact "
        f"path; use `git restore -- <path>` in {project_path} only for a "
        f"tracked path that `git status` shows deleted and that has no copy in the root "
        f"or the backup — never a blanket `git clean`; move "
        f"untracked and ignored files back too, and in a non-git project move every "
        f"backed-up file back from {stranded} into {project_path} (its .quickscale "
        f"records belong in {project_path}/.quickscale), verify the restored files, then "
        f"remove the marker and the backup from beside {project_path} and re-run the "
        f"original 'quickscale apply' command with its selected config, working directory, "
        f"and options (a restored stateless target needs --force); 'quickscale apply' "
        f"refuses this stranded root until then.",
        fg="yellow",
    )
    return True


def _display_missing_state_guidance(
    project_path: Path,
    slug_conflict: bool = False,
    ambiguous_roots: tuple[Path, Path] | None = None,
    symlinked_target: bool = False,
    package_conflict: bool = False,
) -> None:
    """Display the missing-state heading and its one correct next step."""
    click.secho("\n⚠️  No state file found (.quickscale/state.yml)", fg="yellow")
    if _display_stranded_swap_guidance(project_path):
        return
    if ambiguous_roots is not None:
        return
    if symlinked_target:
        click.secho(
            "   Project target is a symbolic link; reconcile the link before "
            "apply — apply refuses a symbolic-link target",
            fg="yellow",
        )
        return
    if package_conflict:
        click.secho(
            "   Project package differs; reconcile quickscale.yml or the "
            "recorded state before apply — apply refuses a package disagreement",
            fg="yellow",
        )
        return
    if not slug_conflict:
        click.echo("   Run 'quickscale apply' to initialize the project state.")


def _contract_vintage_no_state_message(
    project_path: Path | None,
    *,
    has_state: bool,
    slug_conflict: bool,
    ambiguous_roots: tuple[Path, Path] | None = None,
    symlinked_target: bool = False,
    package_conflict: bool = False,
) -> str:
    """Return the Contract Vintage message when no contract is recorded.

    A stranded swap backup takes the plain-apply advice away here too:
    apply refuses that root until its backed-up contents are restored
    or the backup is reconciled and removed.
    """
    if has_state:
        return "   Project contract: unknown (legacy project — pre-v0.87.0)"
    if _pending_stranded_swap_backup(project_path) is not None:
        return (
            "   Project contract: unknown (no state yet — restore, verify, and "
            "remove the stranded backup above before apply)"
        )
    if ambiguous_roots is not None:
        return (
            "   Project contract: unknown (no state yet — reconcile the "
            "ambiguous project roots above before apply)"
        )
    if symlinked_target:
        return (
            "   Project contract: unknown (no state yet — reconcile the "
            "symbolic-link project target above before apply)"
        )
    if slug_conflict:
        return (
            "   Project contract: unknown (no state yet — reconcile the "
            "recorded project slug before apply)"
        )
    if package_conflict:
        return (
            "   Project contract: unknown (no state yet — reconcile the "
            "recorded project package before apply)"
        )
    return "   Project contract: unknown (no state yet — run 'quickscale apply')"


def _apply_refusal_prefix(
    stranded_backup: bool,
    slug_conflict: bool,
    ambiguous_roots: tuple[Path, Path] | None = None,
    symlinked_target: bool = False,
    package_conflict: bool = False,
) -> str:
    """Return the prerequisite clause before any apply advice, if any."""
    if stranded_backup:
        return (
            "First restore, verify, and remove the stranded backup above "
            "(apply refuses it); then "
        )
    if ambiguous_roots is not None:
        return "First reconcile the ambiguous project roots above (apply refuses it); then "
    if symlinked_target:
        return (
            "First reconcile the symbolic-link project target above "
            "(apply refuses it); then "
        )
    if slug_conflict:
        return "First reconcile the recorded project slug (apply refuses it); then "
    if package_conflict:
        return "First reconcile the recorded project package (apply refuses it); then "
    return ""


def _package_proof_footer(
    stranded_backup: bool,
    slug_conflict: bool,
    symlinked_target: bool = False,
    package_conflict: bool = False,
) -> str:
    """Return package-proof guidance naming every apply prerequisite."""
    clauses = []
    if stranded_backup:
        clauses.append(
            "restore, verify, and remove the stranded backup above (apply refuses it)"
        )
    if symlinked_target:
        clauses.append(
            "reconcile the symbolic-link project target above (apply refuses it)"
        )
    if slug_conflict:
        clauses.append("reconcile the recorded project slug (apply refuses it)")
    if package_conflict:
        clauses.append("reconcile the recorded project package (apply refuses it)")
    restore = (
        "restore the declared lockstep bounds, lock resolution, and "
        "installed quickscale-core/quickscale-ui versions so they agree, "
        "then run 'quickscale apply' (or 'quickscale update') to re-prove "
        "the step. The recorded step id is kept either way."
    )
    if not clauses:
        return "     " + restore[0].upper() + restore[1:]
    prefix = "First " + "; then ".join(clauses) + "; then "
    return f"     {prefix}{restore}"


def _managed_file_drift_advice(
    stranded_backup: bool,
    slug_conflict: bool,
    ambiguous_roots: tuple[Path, Path] | None = None,
    symlinked_target: bool = False,
    package_conflict: bool = False,
) -> str:
    """Return managed-file drift guidance naming every apply prerequisite."""
    base = "   These managed files were modified after the last 'quickscale apply'. "
    if stranded_backup:
        return (
            base
            + "Restore, verify, and remove the stranded backup above first — apply "
            "refuses it — or commit your edits if they are intentional."
        )
    if ambiguous_roots is not None:
        return (
            base + "Reconcile the ambiguous project roots above first — apply "
            "refuses it — or commit your edits if they are intentional."
        )
    if symlinked_target:
        return (
            base + "Reconcile the symbolic-link project target above first — apply "
            "refuses it — or commit your edits if they are intentional."
        )
    if slug_conflict:
        return (
            base + "Reconcile the recorded project slug first — apply refuses it — "
            "or commit your edits if they are intentional."
        )
    if package_conflict:
        return (
            base + "Reconcile the recorded project package first — apply refuses it — "
            "or commit your edits if they are intentional."
        )
    return (
        base
        + "Re-run apply to restore them, or commit your edits if they are intentional."
    )


def _version_drift_advice(
    stranded_backup: bool,
    slug_conflict: bool,
    ambiguous_roots: tuple[Path, Path] | None = None,
    symlinked_target: bool = False,
    package_conflict: bool = False,
) -> str:
    """Return version-drift guidance naming every apply prerequisite."""
    if stranded_backup:
        return (
            "   First restore, verify, and remove the stranded backup above — apply "
            "refuses it; a later apply reconciles .quickscale/config.yml to "
            "the canonical state version."
        )
    if ambiguous_roots is not None:
        return (
            "   First reconcile the ambiguous project roots above — apply "
            "refuses it; a later apply reconciles .quickscale/config.yml to "
            "the canonical state version."
        )
    if symlinked_target:
        return (
            "   First reconcile the symbolic-link project target above — apply "
            "refuses it; a later apply reconciles .quickscale/config.yml to "
            "the canonical state version."
        )
    if slug_conflict:
        return (
            "   Reconcile the recorded project slug first — apply refuses "
            "it; a later apply reconciles .quickscale/config.yml to the "
            "canonical state version."
        )
    if package_conflict:
        return (
            "   Reconcile the recorded project package first — apply refuses "
            "it; a later apply reconciles .quickscale/config.yml to the "
            "canonical state version."
        )
    return (
        "   Apply will reconcile .quickscale/config.yml to the canonical state version."
    )


def _ambiguous_project_roots(
    root: Path | None, slug: str | None
) -> tuple[Path, Path] | None:
    """Return (selected root, standalone child) when both are projects.

    This is the ambiguity plan/apply refuse, computed read-only with
    status's selected root and slug so status can report it instead of
    an unqualified match.
    """
    if root is None or not slug:
        return None
    child = Path.cwd() / slug
    if _generation_target._same_path(child, root):
        return None
    if _generation_target._has_existing_project_identity(
        root
    ) and _generation_target._has_existing_project_identity(child):
        return root, child
    return None


def _display_ambiguous_roots_guidance(
    ambiguous_roots: tuple[Path, Path] | None,
) -> bool:
    """Display ambiguous-roots guidance if ambiguous; return shown."""
    if ambiguous_roots is None:
        return False
    click.secho(
        f"   Ambiguous project roots: existing project state is beside the "
        f"selected configuration at {ambiguous_roots[0]} and at the "
        f"standalone child path {ambiguous_roots[1]}. Reconcile the roots "
        "before apply — apply refuses this ambiguity.",
        fg="yellow",
    )
    return True


def _symlinked_project_target(
    project_path: Path | None, slug: str | None
) -> Path | None:
    """Return the symlinked apply target status must refuse to advise.

    The selected root itself, or the standalone child of the selected
    configuration's directory when that child is a link — regardless of
    whether the link's referent carries project identity, because apply
    refuses a symbolic-link target before identity matters.
    """
    if project_path is None:
        return None
    if project_path.is_symlink():
        return project_path
    if slug:
        standalone = Path.cwd() / slug
        if not standalone.is_symlink():
            return None
        # Apply selects an existing beside-config or slug-candidate root
        # before the standalone fallback, so a child link is the target
        # only when that shared selection found no existing root.
        try:
            selected = _generation_target._resolve_existing_project_root(
                Path.cwd() / "quickscale.yml", slug
            )
        except click.ClickException:
            return None
        if selected is None:
            return standalone
    return None


def _pending_changes_guidance(
    project_path: Path | None,
    config: QuickScaleConfig,
    state: QuickScaleState | None,
    has_changes: bool,
) -> tuple[bool, str]:
    """Return whether pending changes show, and the apply advice for them."""
    recorded_slug = _effective_recorded_slug(project_path, state)
    slug_conflict = recorded_slug is not None and config.project.slug != recorded_slug
    recorded_package, package_conflict = _effective_package_conflict(
        project_path, state, config
    )
    ambiguous_roots = _ambiguous_project_roots(project_path, config.project.slug)
    symlinked_target = (
        _symlinked_project_target(project_path, config.project.slug) is not None
    )
    advice = _pending_apply_advice(
        _pending_stranded_swap_backup(project_path) is not None,
        ambiguous_roots,
        slug_conflict,
        config.project.slug,
        recorded_slug,
        symlinked_target=symlinked_target,
        package_conflict=package_conflict,
        config_package=config.project.package,
        recorded_package=recorded_package,
    )
    return (
        bool(
            has_changes
            or slug_conflict
            or package_conflict
            or ambiguous_roots
            or symlinked_target
        ),
        advice,
    )


def _pending_apply_advice(
    stranded_backup: bool,
    ambiguous_roots: tuple[Path, Path] | None,
    slug_conflict: bool,
    config_slug: str,
    recorded_slug: str | None,
    symlinked_target: bool = False,
    package_conflict: bool = False,
    config_package: str | None = None,
    recorded_package: str | None = None,
) -> str:
    """Return pending-changes guidance naming every apply prerequisite."""
    if slug_conflict:
        return (
            f"   • Project slug differs: configuration names '{config_slug}' "
            f"but applied state records '{recorded_slug}'\n"
            "💡 Reconcile quickscale.yml or the recorded state before apply"
        )
    if package_conflict:
        return (
            f"   • Project package differs: configuration names '{config_package}' "
            f"but applied state records '{recorded_package}'\n"
            "💡 Reconcile quickscale.yml or the recorded state before apply"
        )
    if ambiguous_roots is not None:
        return "\n💡 Reconcile the ambiguous project roots above before apply"
    if stranded_backup:
        return "\n💡 Restore, verify, and remove the stranded backup above before apply"
    if symlinked_target:
        return "\n💡 Reconcile the symbolic-link project target above before apply"
    return "\n💡 Run 'quickscale apply' to apply these changes"


def _adoption_prerequisite(
    stranded_backup: bool,
    ambiguous_roots: tuple[Path, Path] | None,
    symlinked_target: bool = False,
    package_conflict: bool = False,
) -> str:
    """Return the Contract Vintage adoption prerequisite line, if any."""
    if stranded_backup:
        return (
            "   First restore, verify, and remove the stranded backup above "
            "(apply refuses it); complete the adoption guidance below only after that."
        )
    if ambiguous_roots is not None:
        return (
            "   First reconcile the ambiguous project roots above "
            "(apply refuses it); complete the adoption guidance below only after that."
        )
    if symlinked_target:
        return (
            "   First reconcile the symbolic-link project target above "
            "(apply refuses it); complete the adoption guidance below only after that."
        )
    if package_conflict:
        return (
            "   First reconcile the recorded project package above "
            "(apply refuses it); complete the adoption guidance below only after that."
        )
    return ""


def _load_config(config_path: Path) -> QuickScaleConfig | None:
    """Load and validate quickscale.yml"""
    yaml_content = config_path.read_text()
    return _config_schema.validate_config(yaml_content)


def _load_module_manifests(
    project_path: Path,
    module_names: list[str],
    *,
    strict: bool = False,
) -> dict[str, ModuleManifest]:
    """Load manifests for installed modules

    Args:
        project_path: Path to the project root
        module_names: List of module names to load manifests for

    Returns:
        Dictionary mapping module names to their manifests

    """
    manifests: dict[str, ModuleManifest] = {}
    for module_name in module_names:
        manifest = _loader.get_manifest_for_module(
            project_path, module_name, strict=strict
        )
        if manifest:
            manifests[module_name] = manifest
    return manifests


def _discover_project_module_presence(
    project_path: Path,
    module_names: list[str],
) -> list[ModulePresenceRecord]:
    """Capture typed filesystem presence for state-owned modules."""
    return _module_discovery.discover_module_presence(
        base_path=project_path / "modules",
        expected_names=module_names,
    )


def _abort_for_not_ready_modules(module_names: list[str], *, source: str) -> None:
    """Abort status when non-public-ready modules appear in config or applied state."""
    not_ready = _module_catalog.find_not_ready_modules(module_names)
    if not not_ready:
        return

    click.secho(
        f"\n❌ Unsupported non-public-ready module state detected in {source}:",
        fg="red",
        err=True,
        bold=True,
    )
    for module_name in not_ready:
        reason = _module_catalog.get_module_readiness_reason(module_name)
        if reason is not None:
            click.echo(f"  • {reason}", err=True)

    guidance = (
        "\n💡 Resolve the non-public-ready module state above before running "
        "'quickscale status' again."
    )

    click.echo(guidance, err=True)
    raise click.Abort()


def _abort_for_manifest_error(error: _loader_errors.ManifestError) -> None:
    """Abort status with an actionable manifest validation message."""
    click.secho(
        "\n❌ Installed module manifest error during 'status':",
        fg="red",
        err=True,
        bold=True,
    )
    click.echo(f"  • {error}", err=True)
    click.echo(
        "\n💡 Fix the embedded module.yml or remove and re-embed the affected "
        "module before running 'quickscale status' again.",
        err=True,
    )
    raise click.Abort()


def _load_status_state_and_config(
    project_path: Path,
    config_path: Path | None,
) -> tuple[
    StateManager, ProjectStateManager, QuickScaleState | None, QuickScaleConfig | None
]:
    """Load status inputs and apply the command's fail-hard module policy."""
    state_manager = _state_schema.StateManager(project_path)
    project_state_manager = _project_state_manager.ProjectStateManager(project_path)
    try:
        state = state_manager.load()
    except _state_schema.StateError as error:
        click.secho(
            f"❌ Failed to load .quickscale/state.yml: {error}", fg="red", err=True
        )
        raise click.Abort() from error

    try:
        config = _load_config(config_path) if config_path else None
    except _config_schema.ConfigValidationError as error:
        click.secho(f"❌ Invalid quickscale.yml:\n{error}", fg="red", err=True)
        raise click.Abort() from error
    except OSError as error:
        click.secho(f"❌ Failed to read quickscale.yml: {error}", fg="red", err=True)
        raise click.Abort() from error

    if config is not None:
        _abort_for_not_ready_modules(
            list(config.modules.keys()), source="quickscale.yml"
        )
    if state is not None:
        _abort_for_not_ready_modules(
            list(state.modules.keys()),
            source=".quickscale/state.yml",
        )
    return state_manager, project_state_manager, state, config


def _load_status_manifests(
    project_path: Path,
    state: QuickScaleState | None,
) -> tuple[dict[str, ModuleManifest] | None, list[ModulePresenceRecord]]:
    """Load active module manifests and preserve typed presence records."""
    manifests: dict[str, ModuleManifest] | None = None
    presence_records: list[ModulePresenceRecord] = []
    if not state or not state.modules:
        return manifests, presence_records

    presence_records = _discover_project_module_presence(
        project_path,
        list(state.modules.keys()),
    )
    active_module_names = [
        record.name
        for record in presence_records
        if record.state is _module_discovery.ModulePresenceState.ACTIVE
    ]
    try:
        manifests = _load_module_manifests(
            project_path,
            active_module_names,
            strict=True,
        )
    except _loader_errors.ManifestError as error:
        _abort_for_manifest_error(error)
    return manifests, presence_records
