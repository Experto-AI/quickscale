"""New-project planner flow for the plan command.

Implementation detail of :mod:`quickscale_cli.commands.plan_command`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from pathlib import Path
from shlex import quote
from typing import Any


from quickscale_core.schema.config_schema import QuickScaleConfig

import quickscale_core.utils.file_utils as _file_utils
import quickscale_cli.commands._generation_target as _generation_target
import quickscale_cli.commands.interaction as _interaction
import quickscale_cli.commands._plan_shared as _plan_shared
import quickscale_cli.commands._config_write as _config_write
import quickscale_core.schema.config_schema as _config_schema
import click
import pathlib as _pathlib
import quickscale_core.utils.theme_validation as _theme_validation


def _configure_docker(*, non_interactive: bool = False) -> tuple[bool, bool, bool]:
    """Interactive Docker configuration"""
    click.echo("\n🐳 Docker Configuration:")
    start = _interaction.confirm(
        "  Start Docker services after apply?",
        default=True,
        non_interactive=non_interactive,
    )
    build = (
        _interaction.confirm(
            "  Build Docker images?",
            default=True,
            non_interactive=non_interactive,
        )
        if start
        else False
    )
    create_superuser = (
        _interaction.confirm(
            "  Create Django superuser on first startup?",
            default=False,
            non_interactive=non_interactive,
        )
        if start
        else False
    )
    return start, build, create_superuser


def _validate_new_project_slug(slug: str | None) -> str:
    """Validate project slug for new projects.

    Returns:
        Validated project slug

    Raises:
        click.UsageError: If the slug is missing or invalid
    """
    if not slug:
        click.secho(
            "\n❌ Error: PROJECT_SLUG is required for new projects",
            fg="red",
            err=True,
        )
        click.echo("\n💡 Usage examples:", err=True)
        click.echo(
            "   quickscale plan myapp              # Create new project", err=True
        )
        click.echo(
            "   quickscale plan --add              # Add modules to existing", err=True
        )
        click.echo(
            "   quickscale plan --reconfigure      # Reconfigure existing", err=True
        )
        raise click.UsageError("PROJECT_SLUG is required for new projects")

    is_valid, error_message = _file_utils.validate_project_name(slug)
    if not is_valid:
        click.secho(
            f"\n❌ Error: '{slug}' is not a valid project slug",
            fg="red",
            err=True,
        )
        click.echo(f"   {error_message}", err=True)
        raise click.UsageError(f"invalid project slug: {slug!r}")

    return slug


def _validate_package_name(package_name: str) -> None:
    """Validate an explicit package value with the shared package-name rule."""
    is_valid, package_error = _file_utils.validate_package_name(package_name)
    if not is_valid:
        raise ValueError(package_error)


def _resolve_project_package(
    slug: str,
    explicit_package: str | None,
    *,
    non_interactive: bool = False,
) -> str:
    """Resolve package from option or prompt."""
    default_package = slug.replace("-", "_")
    package_name = explicit_package
    if package_name is None:
        package_name = _interaction.prompt_value(
            "\nPython package name",
            default=default_package,
            non_interactive=non_interactive,
            show_default=True,
        )

    try:
        _validate_package_name(package_name)
    except ValueError as e:
        # An explicit --package is an invocation argument, so an invalid value
        # is a usage error.  A value typed at the prompt is a command input;
        # it keeps the ordinary failure path.
        if explicit_package is not None:
            raise click.BadParameter(str(e), param_hint="--package") from e
        click.secho(f"\n❌ Error: {e}", fg="red", err=True)
        raise click.Abort() from e
    return package_name


def _determine_output_path_for_plan(slug: str, output: str | None) -> Path:
    """Determine output path for configuration file."""
    if output:
        return _pathlib.Path(output)
    return _pathlib.Path.cwd() / slug / "quickscale.yml"


def _check_output_path_exists(
    output_path: Path,
    *,
    non_interactive: bool = False,
) -> _plan_shared._ConfigSourceSnapshot:
    """Check if output path exists, confirm overwrite, and snapshot its source."""
    snapshot = _plan_shared._snapshot_config_source(output_path)
    if not output_path.exists():
        return snapshot

    click.secho(
        f"\n⚠️  Configuration file already exists: {output_path}",
        fg="yellow",
    )
    _interaction.confirm_or_cancel(
        "Overwrite?",
        default=False,
        non_interactive=non_interactive,
    )
    return snapshot


def _save_config_with_validation(
    yaml_content: str,
    output_path: Path,
    *,
    expected_source: str | None = None,
    expected_identity: tuple[int, int] | None = None,
    expected_link: _config_write._LinkBinding | None = None,
    expect_absent: bool = False,
) -> None:
    """Validate and save configuration."""
    try:
        _config_schema.validate_config(yaml_content)
    except Exception as e:
        click.secho(f"\n❌ Configuration validation failed: {e}", fg="red", err=True)
        raise click.Abort()

    output_path.parent.mkdir(parents=True, exist_ok=True)

    _config_write._write_desired_config(
        output_path,
        yaml_content,
        expected_source=expected_source,
        expected_identity=expected_identity,
        expected_link=expected_link,
        expect_absent=expect_absent,
    )


def _build_new_project_config(
    validated_slug: str,
    resolved_package: str,
    theme: str,
    selected_modules: list[str],
    docker_start: bool,
    docker_build: bool,
    docker_create_superuser: bool,
    *,
    configure_modules: bool,
    non_interactive: bool = False,
) -> QuickScaleConfig:
    """Assemble a new-project configuration after interactive selection."""
    module_options: dict[str, dict[str, Any]] = {
        module_name: {} for module_name in selected_modules
    }
    if configure_modules:
        module_options.update(
            _plan_shared._configure_selected_modules(
                selected_modules,
                module_options,
                new_modules=set(selected_modules),
                non_interactive=non_interactive,
            )
        )

    selected_modules, module_options, required_modules = (
        _plan_shared._materialize_required_module_configs(
            selected_modules,
            module_options,
        )
    )
    # Run required modules through registry-backed configurators so that
    # new-project flows invoke configurators for required notifications/orgs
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

    return _config_schema.QuickScaleConfig(
        version="1",
        project=_config_schema.ProjectConfig(
            slug=validated_slug,
            package=resolved_package,
            theme=theme,
        ),
        modules=_plan_shared._build_module_configs(selected_modules, module_options),
        docker=_config_schema.DockerConfig(
            start=docker_start,
            build=docker_build,
            create_superuser=docker_create_superuser,
        ),
    )


def _preview_and_save_new_config(
    output_path: Path,
    validated_slug: str,
    yaml_content: str,
    *,
    non_interactive: bool = False,
    expected_source: str | None = None,
    expected_identity: tuple[int, int] | None = None,
    expected_link: _config_write._LinkBinding | None = None,
    expect_absent: bool = False,
) -> None:
    """Preview, preflight, and save a new-project configuration."""
    click.echo("\n" + "=" * 50)
    click.echo("📋 Configuration Preview:")
    click.echo("=" * 50)
    click.echo(yaml_content)
    click.echo("=" * 50)

    _interaction.confirm_or_cancel(
        "\n💾 Save configuration?",
        default=True,
        non_interactive=non_interactive,
    )

    # Run the read-only theme preflight before saving: it validates the
    # inspected existing desired source when that is the file being written,
    # and the applied state; recovery files only decide whether it runs.
    project_root = output_path.parent
    state_path = project_root / ".quickscale" / "state.yml"
    recovery_path = project_root / ".quickscale" / "apply-recovery.yml"
    if state_path.exists() or recovery_path.exists():
        canonical = project_root / "quickscale.yml"
        try:
            same_desired = output_path == canonical or (
                output_path.resolve() == canonical.resolve()
            )
        except OSError, RuntimeError:
            same_desired = output_path == canonical
        inspected_desired = None
        if same_desired:
            inspected_desired = _theme_validation.InspectedDesiredSource(
                expected_source,
                expect_absent
                or (expected_link is not None and expected_link.referent_absent),
            )
        try:
            _theme_validation.validate_theme_preflight(
                project_root,
                inspected_desired=inspected_desired,
            )
        except _theme_validation.ThemeValidationError as exc:
            click.secho(
                "\n❌ Theme validation failed before saving configuration:",
                fg="red",
                err=True,
                bold=True,
            )
            for line in str(exc).splitlines():
                click.echo(f"  • {line}", err=True)
            raise click.Abort()

    # A new-project save must not record an identity the advertised apply
    # would refuse: validate the proposed slug with the same target
    # decision apply makes for this output, including beside-config state
    # and the standalone fallback child's recorded identity.  The default
    # output advertises a directory change before apply, so validate from
    # that directory; a custom output validates from the current directory.
    # Genuine standalone creation at a vacant target saves as before.
    _is_default_output = (
        output_path.absolute()
        == _pathlib.Path.cwd() / validated_slug / "quickscale.yml"
    )
    # Resolve the advertised directory itself, retaining quickscale.yml as
    # the selected leaf: a symlinked YAML still names the project beside
    # the link, exactly as the printed bare-apply command resolves it.
    if _is_default_output:
        _validation_parent = output_path.parent.resolve()
        _validation_path = _validation_parent / output_path.name
    else:
        _validation_parent = None
        _validation_path = output_path
    _generation_target._determine_output_path(
        _validation_path,
        validated_slug,
        cwd=_validation_parent,
    )

    _save_config_with_validation(
        yaml_content,
        output_path,
        expected_source=expected_source,
        expected_identity=expected_identity,
        expected_link=expected_link,
        expect_absent=expect_absent,
    )

    click.secho(f"\n✅ Configuration saved to {output_path}", fg="green", bold=True)

    click.echo("\n📋 Next steps:")
    default_dir = _pathlib.Path.cwd() / validated_slug
    if output_path.absolute() == default_dir / "quickscale.yml":
        command = _plan_shared._format_apply_command(output_path, from_dir=default_dir)
        click.echo(f"  cd {quote(f'./{validated_slug}')} && {command}")
    else:
        click.echo(f"  {_plan_shared._format_apply_command(output_path)}")
