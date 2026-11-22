"""Output-target admission checks for apply generation.

Implementation detail of :mod:`quickscale_cli.commands._generation`; these
helpers decide whether an existing destination is apply's own bookkeeping or
belongs to another writer.
"""

from __future__ import annotations

from pathlib import Path

import click

import quickscale_cli.commands._generation_files as _files
from quickscale_core.schema.state_schema import (
    QuickScaleState,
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

    if _target_is_publishable_empty(output_path, allow_config=True):
        click.echo(f"\n📁 Output directory: {output_path}")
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


def _target_is_publishable_empty(
    output_path: Path,
    *,
    allow_config: bool = False,
) -> bool:
    """Return whether the target holds only apply's own bookkeeping.

    Allowed: ``.quickscale`` (state lock only), apply-owned stale probe and
    staging entries (including a rollback-copy stage), and with
    *allow_config* the user-owned YAML.
    """
    try:
        entries = list(output_path.iterdir())
    except OSError:
        return False
    for entry in entries:
        if allow_config and entry.name == "quickscale.yml":
            if entry.is_file() and not entry.is_symlink():
                continue
            return False
        if entry.name == ".quickscale" and entry.is_dir() and not entry.is_symlink():
            try:
                children = list(entry.iterdir())
            except OSError:
                return False
            if any(child.name != "state.lock" for child in children):
                return False
            continue
        if _files._stale_apply_entry(entry) is not None:
            continue
        return False
    return True
