"""Check command for validating a project's installed module wiring.

Implements `quickscale check` — its first rule fails when two installed
modules declare overlapping URL prefixes (Module Conventions rule 41).

The implementation lives in the private sibling module ``_check_context``;
this module owns the public command surface and resolves collaborators
through the sibling module that defines them (decisions.md, Split-Facade
Seams).
"""

from __future__ import annotations

import click as click

from quickscale_cli.cli_help import QuickScaleCommand
from quickscale_core.manifest.loader import ManifestError
from quickscale_core.url_prefixes import (
    declared_url_includes,
    find_url_prefix_overlaps,
)
import quickscale_cli.commands._check_context as _check_context


@click.command(cls=QuickScaleCommand)
def check() -> None:
    """Check the project's installed module wiring for URL prefix overlaps.

    Reads every embedded module manifest under ``modules/`` and fails when a
    module adds an include target under another module's URL prefix, or when
    one module's prefix is nested inside another module's prefix.
    """
    project_path = _check_context._detect_project_root()
    if project_path is None:
        click.secho(
            "❌ Not in a QuickScale project directory",
            fg="red",
            err=True,
        )
        click.echo("\n💡 Run this command from a directory containing:", err=True)
        click.echo("   - quickscale.yml (configuration file), or", err=True)
        click.echo("   - .quickscale/state.yml (state file)", err=True)
        raise click.Abort()

    try:
        manifests = _check_context._load_installed_manifests(project_path)
    except ManifestError as error:
        click.secho(
            "\n❌ Installed module manifest error during 'check':",
            fg="red",
            err=True,
            bold=True,
        )
        click.echo(f"  • {error}", err=True)
        click.echo(
            "\n💡 Fix the embedded module.yml or remove and re-embed the affected "
            "module before running 'quickscale check' again.",
            err=True,
        )
        raise click.Abort() from error

    declared = {
        module_name: declared_url_includes(manifest)
        for module_name, manifest in manifests.items()
    }
    overlaps = find_url_prefix_overlaps(declared)
    if overlaps:
        click.secho(
            "\n❌ Module URL prefix overlap detected:",
            fg="red",
            err=True,
            bold=True,
        )
        for overlap in overlaps:
            click.echo(f"  • {overlap.describe()}.", err=True)
        click.echo(
            "\n💡 A URL prefix belongs to one module; rename one module's mount in "
            "its module.yml, then run 'quickscale check' again.",
            err=True,
        )
        raise click.Abort()

    if manifests:
        noun = "module" if len(manifests) == 1 else "modules"
        click.secho(
            f"✅ Checked {len(manifests)} installed {noun}: URL prefixes do not overlap.",
            fg="green",
        )
        return
    click.secho("✅ No installed modules declare URL prefixes.", fg="green")
