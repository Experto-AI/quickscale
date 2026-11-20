"""Fresh-generation and output-directory handling for apply.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`;
collaborators are resolved through the sibling modules that define
them (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, cast

import click


from quickscale_core.schema.config_schema import (
    QuickScaleConfig,
)
from quickscale_core.schema.state_schema import (
    QuickScaleState,
)

# AF6 Phase 2 — core step bodies

import quickscale_cli.commands._config as _config
import quickscale_cli.commands._git_ops as _git_ops
import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_cli.utils._dependency_sync_ops as _dependency_sync_ops
import quickscale_core.generator as _generator
from quickscale_core.generator.runtime_pins import QS_CORE_PIN, QS_UI_PIN


def _generate_project(config: QuickScaleConfig, output_path: Path) -> bool:
    """Generate project using ProjectGenerator

    Fresh-generation only. ``selected_modules`` is forwarded from
    ``config.modules.keys()`` so the React theme gating sees the same module
    selection the user declared in ``quickscale.yml``. Existing-project apply
    paths do not call this function, so the legacy ``selected_modules=None``
    behavior of :class:`ProjectGenerator` remains reachable for them.
    """
    try:
        click.echo(
            f"⏳ Generating project: {config.project.slug} "
            f"(package: {config.project.package})..."
        )

        generator = _generator.ProjectGenerator(
            theme=config.project.theme,
            selected_modules=list(config.modules.keys()),
        )
        # An available wheelhouse (explicit or staged beside an installed CLI)
        # is an acceptance input: apply's dependency step replaces the lockstep
        # pins with those candidate wheels and its post-generation step runs the
        # authoritative lock. Defer generation's own lock so it cannot chase
        # the unpublished release pins, and restore the caller's setting.
        wheelhouse = _dependency_io._resolve_wheelhouse_dir()
        if (
            wheelhouse is not None
            and not _dependency_sync_ops.lockstep_wheels_available(
                wheelhouse,
                {"quickscale-core": QS_CORE_PIN, "quickscale-ui": QS_UI_PIN},
            )
        ):
            # An explicit wheelhouse is a required candidate input; refuse it
            # before generation writes the scaffold. An incomplete, ambiguous
            # or incompatible implicit install wheelhouse falls back to the
            # ordinary lock path.
            if os.environ.get("QS_LOCAL_WHEELHOUSE"):
                raise _dependency_io.DependencySyncError(
                    "QS_LOCAL_WHEELHOUSE must contain exactly one version-"
                    "compatible quickscale-core wheel and one version-compatible "
                    f"quickscale-ui wheel; {wheelhouse} does not."
                )
            wheelhouse = None
        previous_skip = os.environ.get("QS_SKIP_POETRY_LOCK")
        if wheelhouse is not None:
            os.environ["QS_SKIP_POETRY_LOCK"] = "1"
        try:
            # mypy can resolve an older installed quickscale-core signature here.
            generate_project = cast(Any, generator.generate)
            generate_project(
                config.project.slug,
                output_path,
                package_name=config.project.package,
            )
        finally:
            if wheelhouse is not None:
                if previous_skip is None:
                    os.environ.pop("QS_SKIP_POETRY_LOCK", None)
                else:
                    os.environ["QS_SKIP_POETRY_LOCK"] = previous_skip

        click.secho(f"✅ Project generated: {output_path}", fg="green")
        return True
    except FileExistsError:
        click.secho(
            f"❌ Directory already exists: {output_path}",
            fg="red",
            err=True,
        )
        click.echo("   Use --force to overwrite or choose a different name", err=True)
        return False
    except ValueError as e:
        click.secho(f"❌ Invalid project configuration: {e}", fg="red", err=True)
        return False
    except Exception as e:
        click.secho(f"❌ Failed to generate project: {e}", fg="red", err=True)
        return False


def _determine_output_path(config_path: Path, project_slug: str) -> Path:
    """Determine output directory for project."""
    config_path = config_path.resolve()
    if config_path.parent.name == project_slug:
        return config_path.parent
    return Path.cwd() / project_slug


def _display_config_summary(qs_config: QuickScaleConfig) -> None:
    """Display configuration summary."""
    click.echo("\n🚀 Applying configuration:")
    click.echo(f"   Project slug: {qs_config.project.slug}")
    click.echo(f"   Python package: {qs_config.project.package}")
    click.echo(f"   Theme: {qs_config.project.theme}")
    if qs_config.modules:
        click.echo(f"   Modules: {', '.join(qs_config.modules.keys())}")
    else:
        click.echo("   Modules: (none)")
    click.echo(
        f"   Docker: start={qs_config.docker.start}, build={qs_config.docker.build}"
    )


def _check_output_directory(
    output_path: Path, existing_state: QuickScaleState | None, force: bool
) -> None:
    """Check if output directory is valid and handle existing content."""
    if not output_path.exists() or not any(output_path.iterdir()):
        click.echo(f"\n📁 Output directory: {output_path}")
        return

    if existing_state is not None:
        click.echo(f"\n📁 Existing project detected: {output_path}")
        click.echo("   Performing incremental apply (only changes will be made)")
        return

    existing_files = list(output_path.iterdir())
    if len(existing_files) == 1 and existing_files[0].name == "quickscale.yml":
        return

    if not force:
        click.secho(
            f"\n❌ Directory already exists and is not empty: {output_path}",
            fg="red",
            err=True,
        )
        click.echo(
            "   Use --force to overwrite or remove the directory first",
            err=True,
        )
        raise click.Abort()
    else:
        click.secho(
            f"\n⚠️  --force: Will overwrite existing content in {output_path}",
            fg="yellow",
        )


def _generate_new_project(
    qs_config: QuickScaleConfig, output_path: Path, force: bool
) -> None:
    """Generate project for new installations."""
    # ProjectGenerator refuses any existing output path.  An empty directory
    # carries nothing to preserve, so let generation target it directly.
    if output_path.exists() and not any(output_path.iterdir()):
        output_path.rmdir()

    if output_path.exists():
        quickscale_yml_path = output_path / "quickscale.yml"
        if quickscale_yml_path.exists():
            _generate_with_existing_config(
                qs_config, output_path, quickscale_yml_path, force
            )
        elif force:
            _swap_generated_project(qs_config, output_path, preserve_config=None)
        elif not _generate_project(qs_config, output_path):
            raise click.Abort()
    else:
        if not _generate_project(qs_config, output_path):
            raise click.Abort()


def _prepare_apply_project(ctx: Any, force: bool) -> bool:
    """Generate and initialize a new apply target, or report an existing one."""
    if ctx.existing_state is not None:
        click.echo("⏭️  Skipping project generation (project already exists)")
        return False
    _generate_new_project(ctx.qs_config, ctx.output_path, force)
    # Generation proved its prerequisites, so the confirmed fresh target now
    # normalizes before its initial commit.  A pre-generation refusal and a
    # declined prompt leave the source bytes untouched, and no amend is needed
    # to keep the pre-embed Git guard's tree clean.
    _config._normalize_confirmed_fresh_context(ctx)
    _git_ops._init_git_with_config(ctx.output_path)
    return True


def _generate_with_existing_config(
    qs_config: QuickScaleConfig,
    output_path: Path,
    quickscale_yml_path: Path,
    force: bool,
) -> None:
    """Generate project when quickscale.yml already exists in output path."""
    import shutil
    import tempfile

    if force:
        _swap_generated_project(
            qs_config,
            output_path,
            preserve_config=quickscale_yml_path,
        )
        return

    saved_config = quickscale_yml_path.read_text()

    temp_dir = Path(tempfile.mkdtemp(dir=str(output_path.parent)))
    temp_project = temp_dir / qs_config.project.slug

    if not _generate_project(qs_config, temp_project):
        shutil.rmtree(temp_dir)
        raise click.Abort()

    for item in temp_project.iterdir():
        dest = output_path / item.name
        if dest.exists():
            if dest.is_dir():
                shutil.rmtree(dest)
            else:
                dest.unlink()
        shutil.move(str(item), str(dest))

    shutil.rmtree(temp_dir)

    quickscale_yml_path.write_text(saved_config)
    click.secho(f"✅ Project generated: {output_path}", fg="green")


def _swap_generated_project(
    qs_config: QuickScaleConfig,
    output_path: Path,
    *,
    preserve_config: Path | None,
) -> None:
    """Stage a fresh generation, then swap it in with full rollback.

    The staged project and the backup live on the output path's filesystem so
    every swap is a rename.  *preserve_config* names a file whose text is
    restored after the swap (apply's user-owned ``quickscale.yml``); the
    backup excludes it so it is never moved.
    """
    import shutil
    import tempfile

    preserved_name = preserve_config.name if preserve_config is not None else None
    saved_config = preserve_config.read_text() if preserve_config is not None else None

    temp_dir = Path(tempfile.mkdtemp(dir=str(output_path.parent)))
    temp_project = temp_dir / qs_config.project.slug

    if not _generate_project(qs_config, temp_project):
        shutil.rmtree(temp_dir)
        raise click.Abort()

    backup_dir = Path(tempfile.mkdtemp(dir=str(output_path.parent)))
    try:
        for item in output_path.iterdir():
            if item.name != preserved_name:
                shutil.move(str(item), str(backup_dir / item.name))
    except Exception:
        # Backup phase failed — restore whatever was moved to backup.
        for item in backup_dir.iterdir():
            shutil.move(str(item), str(output_path / item.name))
        shutil.rmtree(backup_dir)
        shutil.rmtree(temp_dir)
        raise click.Abort()

    try:
        for item in temp_project.iterdir():
            shutil.move(str(item), str(output_path / item.name))
    except Exception:
        # Staging swap failed — remove partially-moved files, restore originals.
        for item in list(output_path.iterdir()):
            if item.name != preserved_name:
                if item.is_dir():
                    shutil.rmtree(item)
                else:
                    item.unlink()
        for item in backup_dir.iterdir():
            shutil.move(str(item), str(output_path / item.name))
        shutil.rmtree(backup_dir)
        shutil.rmtree(temp_dir)
        raise click.Abort()

    shutil.rmtree(backup_dir)
    shutil.rmtree(temp_dir)

    if preserve_config is not None and saved_config is not None:
        preserve_config.write_text(saved_config)
    click.secho(f"✅ Project generated: {output_path}", fg="green")
