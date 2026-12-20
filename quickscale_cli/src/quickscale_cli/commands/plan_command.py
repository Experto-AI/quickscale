"""Plan command for interactive project configuration

Implements `quickscale plan <name>` - interactive wizard that creates quickscale.yml
Also supports `--add` and `--reconfigure` flags for existing projects.

The implementation lives in private sibling modules grouped by concern
(``_plan_shared``, ``_plan_validation``, ``_plan_new_project``, ``_plan_add``,
``_plan_reconfigure``); this module owns the public command surface, re-exports public names for
unchanged import paths, and resolves collaborators through the sibling modules
that define them (decisions.md, Split-Facade Seams).
"""

import click as click

from quickscale_cli.cli_help import QuickScaleCommand
from quickscale_core.contracts.module_options import (
    sanitize_module_options as sanitize_module_options,
)
from quickscale_core.contracts.resolvers import (
    load_module_manifest_with_fallback as load_module_manifest_with_fallback,
)
from quickscale_core.manifest.option_validation import (
    validate_module_options as validate_module_options,
)
from quickscale_cli.commands.module_config import (
    MODULE_CONFIGURATOR_REGISTRY as MODULE_CONFIGURATOR_REGISTRY,
)
from quickscale_cli.commands.plan_selection import (
    AVAILABLE_THEMES as AVAILABLE_THEMES,
)
from quickscale_core.contracts.module_catalog import (
    ModuleCatalogEntry as ModuleCatalogEntry,
    get_module_readiness_reason as get_module_readiness_reason,
)
from quickscale_core.manifest.required_modules import (
    resolve_required_modules as resolve_required_modules,
)
from quickscale_core.schema.config_schema import (
    ConfigValidationError as ConfigValidationError,
    DockerConfig as DockerConfig,
    ModuleConfig as ModuleConfig,
    ProjectConfig as ProjectConfig,
    QuickScaleConfig as QuickScaleConfig,
    generate_yaml as generate_yaml,
    validate_config as validate_config,
)
from quickscale_core.schema.state_schema import (
    QuickScaleState as QuickScaleState,
    StateManager as StateManager,
)
from quickscale_core.utils.file_utils import (
    validate_project_name as validate_project_name,
)
from quickscale_core.utils.theme_validation import (
    ThemeValidationError as ThemeValidationError,
    validate_theme_preflight as validate_theme_preflight,
)
import quickscale_cli.commands.plan_selection as _plan_selection
import quickscale_cli.commands.interaction as _interaction
import quickscale_core.schema.config_schema as _config_schema
import quickscale_cli.commands._plan_new_project as _plan_new_project
import quickscale_cli.commands._plan_reconfigure as _plan_reconfigure


@click.command(cls=QuickScaleCommand)
@click.argument("project_slug", required=False)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    help="Output path for quickscale.yml (default: <slug>/quickscale.yml)",
)
@click.option(
    "--package",
    type=str,
    help="Explicit Python package name (default: slug with '-' replaced by '_')",
)
@click.option(
    "--add",
    "add_modules",
    is_flag=True,
    help="Add the positional-named module to an existing project, or pick modules when no name is given",
)
@click.option(
    "--reconfigure",
    is_flag=True,
    help="Reconfigure existing project options",
)
@click.option(
    "--include-experimental",
    is_flag=True,
    help="Show non-public module inventory entries in the picker",
)
@click.option(
    "--configure-modules",
    is_flag=True,
    help="Interactively configure supported module options during planning",
)
@_interaction.non_interactive_option
def plan(
    project_slug: str | None,
    output: str | None,
    package: str | None,
    add_modules: bool,
    reconfigure: bool,
    include_experimental: bool,
    configure_modules: bool,
    non_interactive: bool,
) -> None:
    """
    Create or update a project configuration via the interactive wizard.

    Follow the printed apply command to generate or update the project.
    Bare 'quickscale apply' uses quickscale.yml in the current directory;
    pass the saved path explicitly for a custom output file.
    Pass --yes/--non-interactive to accept every prompt's declared default
    without asking.

    \b
    New project wizard:
      - Theme selection (showcase_react)
      - Module selection (auth, blog, listings, etc.)
      - Docker configuration (start, build, create superuser)

    \b
    Existing project modes:
      --add          Add the positional module name, or pick modules when omitted
      --reconfigure  Modify Docker options and add modules
    """
    if add_modules and reconfigure:
        raise click.UsageError(
            "--add and --reconfigure cannot be used together: pass "
            "'quickscale plan --add <module>' to add a module, "
            "'quickscale plan --add' to pick modules, or "
            "'quickscale plan --reconfigure' to reconfigure."
        )

    # A positional beside --reconfigure would otherwise be silently ignored:
    # the slug belongs to the new-project wizard, and with --add the same
    # positional instead names the one module to add.
    if reconfigure and project_slug is not None:
        raise click.UsageError(
            "PROJECT_SLUG conflicts with --reconfigure: run inside the existing "
            "project as 'quickscale plan --reconfigure'; a slug is only for "
            "new projects, e.g. 'quickscale plan myapp'."
        )

    # Handle --add or --reconfigure flags.  Bare --add keeps the picker; a
    # positional with --add binds one module name, and an explicit empty
    # name reaches the resolver to fail as invalid.
    if _plan_reconfigure._handle_existing_project_mode(
        add_modules,
        reconfigure,
        include_experimental=include_experimental,
        configure_modules=configure_modules,
        non_interactive=non_interactive,
        add_module_name=project_slug if add_modules else None,
    ):
        return

    # Validate and prepare for new project
    validated_slug = _plan_new_project._validate_new_project_slug(project_slug)
    resolved_package = _plan_new_project._resolve_project_package(
        validated_slug,
        package,
        non_interactive=non_interactive,
    )

    click.echo("\n🚀 QuickScale Project Planner")
    click.echo(f"   Creating configuration for: {validated_slug}")
    click.echo(f"   Package: {resolved_package}")

    output_path = _plan_new_project._determine_output_path_for_plan(
        validated_slug, output
    )
    source_snapshot = _plan_new_project._check_output_path_exists(
        output_path,
        non_interactive=non_interactive,
    )

    # Interactive wizard
    theme = _plan_selection._select_theme(non_interactive=non_interactive)
    selected_modules = _plan_selection._select_modules(
        include_experimental=include_experimental,
        non_interactive=non_interactive,
    )
    docker_start, docker_build, docker_create_superuser = (
        _plan_new_project._configure_docker(non_interactive=non_interactive)
    )

    config = _plan_new_project._build_new_project_config(
        validated_slug,
        resolved_package,
        theme,
        selected_modules,
        docker_start,
        docker_build,
        docker_create_superuser,
        configure_modules=configure_modules,
        non_interactive=non_interactive,
    )

    yaml_content = _config_schema.generate_yaml(config)
    _plan_new_project._preview_and_save_new_config(
        output_path,
        validated_slug,
        yaml_content,
        non_interactive=non_interactive,
        expected_source=source_snapshot.source,
        expected_identity=source_snapshot.identity,
        expected_link=source_snapshot.link,
        expect_absent=source_snapshot.absent,
    )
