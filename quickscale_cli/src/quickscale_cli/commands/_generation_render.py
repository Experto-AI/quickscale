"""Render a fresh QuickScale project into a staging path.

Implementation detail of :mod:`quickscale_cli.commands._generation`; split out
so the publication and swap helpers stay in their own module.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, cast

import click

from quickscale_core.schema.config_schema import (
    QuickScaleConfig,
)

from quickscale_cli.commands._contract_vintage_support import (
    record_poetry_lock_skipped,
)

import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_cli.utils._dependency_sync_ops as _dependency_sync_ops
import quickscale_core.generator as _generator
from quickscale_core.generator.runtime_pins import QS_CORE_PIN, QS_UI_PIN


def _generate_project(
    config: QuickScaleConfig,
    output_path: Path,
    *,
    selected_modules: list[str] | None = None,
) -> bool:
    """Generate project using ProjectGenerator

    Fresh-generation only. ``selected_modules`` defaults to
    ``config.modules.keys()`` so the React theme gating sees the module
    selection the user declared in ``quickscale.yml``.  The apply boundary
    passes an explicit selection when its embedding decision is already known:
    a fresh ``--no-modules`` run generates no module surfaces because none will
    be embedded.  Existing-project apply paths do not call this function, so the
    legacy ``selected_modules=None`` behavior of :class:`ProjectGenerator`
    remains reachable for them.
    """
    try:
        click.echo(
            f"⏳ Generating project: {config.project.slug} "
            f"(package: {config.project.package})..."
        )

        chosen_modules = (
            list(config.modules.keys())
            if selected_modules is None
            else list(selected_modules)
        )
        generator = _generator.ProjectGenerator(
            theme=config.project.theme,
            selected_modules=chosen_modules,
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
        generation_skipped_lock = os.environ.get("QS_SKIP_POETRY_LOCK") == "1"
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
        if generation_skipped_lock and not (output_path / "poetry.lock").is_file():
            record_poetry_lock_skipped(output_path)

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


__all__ = ["_generate_project"]
