"""Reconfigure flow for the plan command.

Implementation detail of :mod:`quickscale_cli.commands.plan_command`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from pathlib import Path


from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_core.schema.state_schema import QuickScaleState

import quickscale_core.utils.theme_validation as _theme_validation
import quickscale_core.schema.state_schema as _state_schema
import quickscale_cli.commands.interaction as _interaction
import quickscale_cli.commands._plan_shared as _plan_shared
import quickscale_cli.commands._config_write as _config_write
import quickscale_cli.commands._plan_new_project as _plan_new_project
import quickscale_core.schema.config_schema as _config_schema
import quickscale_cli.commands._plan_validation as _plan_validation
import click
import quickscale_cli.commands._plan_add as _plan_add
import pathlib as _pathlib


def _get_project_info_for_reconfig(
    state: QuickScaleState | None,
    existing_config: QuickScaleConfig | None,
    project_path: Path,
) -> tuple[str, str, str]:
    """Get project slug, package, and theme for reconfiguration.

    Returns:
        Tuple of (project_slug, package_name, current_theme)
    """
    if state:
        return state.project.slug, state.project.package, state.project.theme
    if existing_config:
        return (
            existing_config.project.slug,
            existing_config.project.package,
            existing_config.project.theme,
        )
    project_slug = project_path.name
    return project_slug, project_slug.replace("-", "_"), "showcase_react"


def _display_reconfig_modules_status(
    all_existing: list[str], applied_modules: list[str]
) -> None:
    """Display currently configured modules."""
    click.echo("\n📦 Module Configuration:")
    if all_existing:
        click.echo("   Currently configured modules:")
        for module in all_existing:
            status = "(applied)" if module in applied_modules else "(pending)"
            click.secho(f"   ✓ {module} {status}", fg="green")


def _handle_reconfigure(
    project_path: Path,
    existing_config: QuickScaleConfig | None,
    *,
    include_experimental: bool = False,
    configure_modules: bool = False,
    non_interactive: bool = False,
    expected_source: str | None = None,
    expected_identity: tuple[int, int] | None = None,
    expected_link: _config_write._LinkBinding | None = None,
    inspected_desired: _theme_validation.InspectedDesiredSource | None = None,
    expect_absent: bool = False,
    desired_config_path: Path | None = None,
) -> None:
    """Handle --reconfigure flag: reconfigure existing project

    Args:
        project_path: Path to the project directory
        existing_config: Current configuration if available

    """
    # Run read-only theme preflight before any mutation.  The existing-project
    # command flow already inspected and validated the desired source from its
    # snapshot, so it is not reopened here.
    try:
        _theme_validation.validate_theme_preflight(
            project_path,
            inspected_desired=inspected_desired,
        )
    except _theme_validation.ThemeValidationError as exc:
        click.secho(
            "\n❌ Theme validation failed before reconfigure:",
            fg="red",
            err=True,
            bold=True,
        )
        for line in str(exc).splitlines():
            click.echo(f"  • {line}", err=True)
        click.echo(
            "\n💡 Only 'showcase_react' is supported. "
            "Update project.theme in quickscale.yml to 'showcase_react'.",
            err=True,
        )
        raise click.Abort()

    click.echo("\n🔧 Reconfiguring existing project")
    click.echo(f"   Project: {project_path}")

    # Load state for project info
    state_manager = _state_schema.StateManager(project_path)
    state = state_manager.load()

    if state is None and existing_config is None:
        click.secho(
            "\n❌ Cannot reconfigure: No configuration or state found",
            fg="red",
            err=True,
        )
        raise click.Abort()

    # Get current project info
    project_slug, project_package, current_theme = _get_project_info_for_reconfig(
        state, existing_config, project_path
    )

    click.echo(f"\n📁 Project: {project_slug}")
    click.echo(f"   Package: {project_package}")
    click.secho(f"   Theme: {current_theme} (locked after creation)", fg="cyan")

    # Get applied modules
    applied_modules = _plan_shared._get_applied_modules(project_path)
    all_existing = _plan_shared._collect_existing_modules(project_path, existing_config)
    _display_reconfig_modules_status(all_existing, applied_modules)

    # Ask if user wants to add more modules
    if _interaction.confirm(
        "\n   Add more modules?",
        default=False,
        non_interactive=non_interactive,
    ):
        new_modules = _plan_add._select_modules_to_add(
            all_existing,
            include_experimental=include_experimental,
            non_interactive=non_interactive,
        )
        all_modules = _plan_shared._merge_module_names(all_existing, new_modules)
    else:
        new_modules = []
        all_modules = all_existing

    module_options = _plan_shared._get_existing_module_options(
        project_path, existing_config
    )
    if configure_modules:
        module_options.update(
            _plan_shared._configure_selected_modules(
                all_modules,
                module_options,
                new_modules=set(new_modules),
                allow_reconfigure_existing=True,
                non_interactive=non_interactive,
            )
        )

    all_modules, module_options, required_modules = (
        _plan_shared._materialize_required_module_configs(
            all_modules,
            module_options,
        )
    )
    # Run required modules through registry-backed configurators so that
    # reconfigure flows invoke configurators for required notifications/orgs
    # in the same planning pass.
    if configure_modules and required_modules:
        module_options.update(
            _plan_shared._configure_selected_modules(
                required_modules,
                module_options,
                new_modules=set(required_modules),
                non_interactive=non_interactive,
            )
        )

    # Configure Docker
    docker_start, docker_build, docker_create_superuser = (
        _plan_new_project._configure_docker(non_interactive=non_interactive)
    )

    # Build configuration
    modules = _plan_shared._build_module_configs(all_modules, module_options)

    config = _config_schema.QuickScaleConfig(
        version="1",
        project=_config_schema.ProjectConfig(
            slug=project_slug,
            package=project_package,
            theme=current_theme,
        ),
        modules=modules,
        docker=_config_schema.DockerConfig(
            start=docker_start,
            build=docker_build,
            create_superuser=docker_create_superuser,
        ),
    )

    # Validate the assembled configuration and generate YAML
    yaml_content = _plan_validation._validate_existing_project_config_or_abort(config)

    # Preview configuration
    click.echo("\n" + "=" * 50)
    click.echo("📋 Updated Configuration:")
    click.echo("=" * 50)
    click.echo(yaml_content)
    click.echo("=" * 50)

    # Confirm save
    _interaction.confirm_or_cancel(
        "\n💾 Save configuration?",
        default=True,
        non_interactive=non_interactive,
    )

    # Save configuration: the selected desired YAML stays the write
    # target even when state reads resolved to an applied child root.
    config_path = desired_config_path or project_path / "quickscale.yml"
    _config_write._write_desired_config(
        config_path,
        yaml_content,
        expected_source=expected_source,
        expected_identity=expected_identity,
        expected_link=expected_link,
        expect_absent=expect_absent,
    )

    click.secho(f"\n✅ Configuration saved: {config_path}", fg="green", bold=True)

    # Next steps
    click.echo("\n📋 Next steps:")
    command = _plan_shared._format_apply_command(config_path)
    click.echo(f"  {command}     # Apply configuration changes")


def _handle_existing_project_mode(
    add_modules: bool,
    reconfigure: bool,
    *,
    include_experimental: bool = False,
    configure_modules: bool = False,
    non_interactive: bool = False,
    add_module_name: str | None = None,
) -> bool:
    """Handle --add and --reconfigure flags for existing projects.

    Returns:
        True if handled (should return from plan), False to continue with new project
    """
    if not add_modules and not reconfigure:
        return False

    if add_modules and reconfigure:
        raise click.UsageError(
            "--add and --reconfigure cannot be used together: pass "
            "'quickscale plan --add <module>' to add a module, "
            "'quickscale plan --add' to pick modules, or "
            "'quickscale plan --reconfigure' to reconfigure."
        )

    source_snapshot = _plan_shared._snapshot_config_source(
        _pathlib.Path.cwd() / "quickscale.yml"
    )
    try:
        project_path, existing_config = _plan_validation._detect_existing_project(
            strict_config_validation=True,
            source_snapshot=source_snapshot,
        )
    except _config_schema.ConfigValidationError as error:
        _plan_validation._abort_for_invalid_existing_config(
            _pathlib.Path.cwd() / "quickscale.yml", error
        )
    except Exception as error:
        _plan_validation._abort_for_invalid_existing_config(
            _pathlib.Path.cwd() / "quickscale.yml", error
        )

    if project_path is None:
        click.secho(
            "\n❌ Not in a QuickScale project directory",
            fg="red",
            err=True,
        )
        click.echo(
            "   Run this command from a directory with quickscale.yml or .quickscale/state.yml",
            err=True,
        )
        raise click.Abort()

    if add_modules:
        _plan_add._handle_add_modules(
            project_path,
            existing_config,
            include_experimental=include_experimental,
            configure_modules=configure_modules,
            non_interactive=non_interactive,
            add_module_name=add_module_name,
            expected_source=source_snapshot.source,
            expected_identity=source_snapshot.identity,
            expected_link=source_snapshot.link,
            inspected_desired=_theme_validation.InspectedDesiredSource(
                source_snapshot.source, source_snapshot.desired_absent
            ),
            expect_absent=source_snapshot.absent,
            desired_config_path=_pathlib.Path.cwd() / "quickscale.yml",
        )
    else:
        _handle_reconfigure(
            project_path,
            existing_config,
            include_experimental=include_experimental,
            configure_modules=configure_modules,
            non_interactive=non_interactive,
            expected_source=source_snapshot.source,
            expected_identity=source_snapshot.identity,
            expected_link=source_snapshot.link,
            inspected_desired=_theme_validation.InspectedDesiredSource(
                source_snapshot.source, source_snapshot.desired_absent
            ),
            expect_absent=source_snapshot.absent,
            desired_config_path=_pathlib.Path.cwd() / "quickscale.yml",
        )

    return True
