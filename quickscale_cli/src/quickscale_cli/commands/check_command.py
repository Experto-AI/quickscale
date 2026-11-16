"""Check command for validating a project's installed module wiring.

Implements `quickscale check`: module URL prefixes must not overlap (Module
Conventions rule 41); two installed modules must not declare the same island
tag and every declared island entry must resolve inside its module (SA391);
and the managed kit stylesheet's stamp must name the ``quickscale-ui``
version installed in the project's environment (SA389, SA425).

The implementation lives in the private sibling module ``_check_context``;
this module owns the public command surface and resolves collaborators
through the sibling module that defines them (decisions.md, Split-Facade
Seams).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import click as click

from quickscale_cli.cli_help import QuickScaleCommand
from quickscale_core.generator.kit_styles import (
    KIT_STYLES_RELATIVE_PATH,
    parse_kit_styles_stamp,
)
from quickscale_core.islands import (
    declared_islands,
    find_island_tag_conflicts,
    missing_island_entries,
)
from quickscale_core.manifest.loader import ManifestError
from quickscale_core.url_prefixes import (
    declared_url_includes,
    find_url_prefix_overlaps,
)
import quickscale_cli.commands._check_context as _check_context


def _isolated_project_env() -> dict[str, str]:
    """Return an environment that cannot leak the CLI's active virtualenv.

    Poetry gives an active ``VIRTUAL_ENV`` precedence over the project's own
    environment, and ``POETRY_ACTIVE`` marks the caller's Poetry shell.  Both
    are scrubbed for the lookup; ``PYTHONPATH`` is scrubbed for the version
    query so the caller's import path cannot shadow the project's packages.
    """
    env = os.environ.copy()
    ambient = env.pop("VIRTUAL_ENV", None)
    env.pop("POETRY_ACTIVE", None)
    env.pop("PYTHONPATH", None)
    if ambient:
        ambient_bin = str(Path(ambient) / "bin")
        env["PATH"] = os.pathsep.join(
            entry
            for entry in env.get("PATH", "").split(os.pathsep)
            if entry != ambient_bin
        )
    return env


def _project_python(project_path: Path) -> Path | None:
    """Return the project environment's interpreter, or ``None`` when absent.

    A project-local ``.venv`` wins.  Otherwise Poetry is asked for the
    project's environment path, so the check reads the environment the project
    actually runs, never the CLI's own interpreter.
    """
    for relative in (".venv/bin/python", ".venv/Scripts/python.exe"):
        candidate = project_path / relative
        if candidate.is_file():
            return candidate
    poetry = shutil.which("poetry")
    if poetry is None:
        return None
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [poetry, "env", "info", "--path"],
            cwd=project_path,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            env=_isolated_project_env(),
        )
    except OSError, subprocess.TimeoutExpired:
        return None
    if result.returncode != 0:
        return None
    environment = Path(result.stdout.strip())
    if not environment.is_dir():
        return None
    for relative in ("bin/python", "Scripts/python.exe"):
        candidate = environment / relative
        if candidate.is_file():
            return candidate
    return None


def _installed_kit_version(project_path: Path) -> str | None:
    """Return the ``quickscale-ui`` version installed in the project environment.

    ``None`` when the project has no measurable environment or the distribution
    is absent from it: the check cannot compare a stamp with a package that is
    not installed, and the kit dependency's own adoption step reports that
    state.  A broken interpreter is reported instead of silently skipped.
    """
    python = _project_python(project_path)
    if python is None:
        return None
    script = (
        "import importlib.metadata as metadata\n"
        "try:\n"
        "    print(metadata.version('quickscale-ui'))\n"
        "except metadata.PackageNotFoundError:\n"
        "    raise SystemExit(3)\n"
    )
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [str(python), "-c", script],
            cwd=project_path,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            env=_isolated_project_env(),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise click.ClickException(
            f"Unable to query the project environment for quickscale-ui: {error}"
        ) from error
    if result.returncode == 3:
        return None
    if result.returncode != 0:
        detail = result.stderr.strip() or f"exit {result.returncode}"
        raise click.ClickException(
            f"Unable to query the project environment for quickscale-ui: {detail}"
        )
    version = result.stdout.strip()
    return version or None


def _verify_kit_stylesheet(project_path: Path) -> str | None:
    """Fail when the managed kit stylesheet is not stamped with the kit version.

    Returns the installed kit version when the stylesheet was checked, or
    ``None`` when the project carries no managed stylesheet or the kit is not
    installed.  A stale or unstamped file would otherwise let a project render
    kit classes from an older component contract without notice.
    """
    stylesheet_path = project_path / KIT_STYLES_RELATIVE_PATH
    if not stylesheet_path.is_file():
        return None
    installed = _installed_kit_version(project_path)
    if installed is None:
        return None
    try:
        stylesheet = stylesheet_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        click.secho(
            "\n❌ Unable to read the managed UI kit stylesheet:",
            fg="red",
            err=True,
            bold=True,
        )
        click.echo(f"  • {KIT_STYLES_RELATIVE_PATH}: {error}", err=True)
        raise click.Abort() from error
    stamped = parse_kit_styles_stamp(stylesheet)
    if stamped == installed:
        return installed

    found = "carries no version stamp" if stamped is None else f"is stamped v{stamped}"
    click.secho(
        "\n❌ The managed UI kit stylesheet is out of date:",
        fg="red",
        err=True,
        bold=True,
    )
    click.echo(
        f"  • {KIT_STYLES_RELATIVE_PATH} {found}; the installed quickscale-ui "
        f"is v{installed}.",
        err=True,
    )
    click.echo(
        "\n💡 Run 'quickscale apply' (or 'quickscale update' when the project "
        "embeds modules) so the managed stylesheet is regenerated, then run "
        "'quickscale check' again.",
        err=True,
    )
    raise click.Abort()


@click.command(cls=QuickScaleCommand)
def check() -> None:
    """Check installed module wiring and the managed UI kit stylesheet.

    Reads every embedded module manifest under ``modules/`` and fails when a
    module adds an include target under another module's URL prefix, or when
    one module's prefix is nested inside another module's prefix.  Fails when
    two installed modules declare the same island tag, or when a declared
    island entry does not resolve to a file inside its module.  Fails when
    ``frontend/src/quickscaleUi.css`` is stamped with a different
    ``quickscale-ui`` version than the one installed in the project's own
    environment.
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

    kit_version = _verify_kit_stylesheet(project_path)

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

    island_tags = {
        module_name: declared_islands(manifest)
        for module_name, manifest in manifests.items()
    }
    island_conflicts = find_island_tag_conflicts(island_tags)
    if island_conflicts:
        click.secho(
            "\n❌ Module island tag conflict detected:",
            fg="red",
            err=True,
            bold=True,
        )
        for conflict in island_conflicts:
            click.echo(f"  • {conflict.describe()}.", err=True)
        click.echo(
            "\n💡 An island tag names one entry across installed modules; rename "
            "one module's tag in its module.yml, then run 'quickscale check' again.",
            err=True,
        )
        raise click.Abort()

    missing_entries = missing_island_entries(project_path, manifests)
    if missing_entries:
        click.secho(
            "\n❌ Island entry file not found:",
            fg="red",
            err=True,
            bold=True,
        )
        for missing in missing_entries:
            click.echo(f"  • {missing.describe()}.", err=True)
        click.echo(
            "\n💡 Add the declared entry file under the module directory, then "
            "run 'quickscale check' again.",
            err=True,
        )
        raise click.Abort()

    island_count = sum(len(manifest.islands) for manifest in manifests.values())

    if kit_version is not None:
        click.secho(
            f"✅ UI kit stylesheet stamp matches quickscale-ui v{kit_version}.",
            fg="green",
        )
    if manifests:
        noun = "module" if len(manifests) == 1 else "modules"
        click.secho(
            f"✅ Checked {len(manifests)} installed {noun}: URL prefixes do not overlap.",
            fg="green",
        )
        if island_count:
            island_noun = "island" if island_count == 1 else "islands"
            click.secho(
                f"✅ Checked {island_count} declared {island_noun}: tags are "
                "unique and entry files resolve.",
                fg="green",
            )
        return
    click.secho("✅ No installed modules declare URL prefixes.", fg="green")
