"""Presentation helpers for module-removal command output."""

from __future__ import annotations

from typing import TYPE_CHECKING

import click

if TYPE_CHECKING:
    from quickscale_core.schema.state_schema import QuickScaleState


def _show_module_not_found_error(
    module_name: str, state: QuickScaleState | None
) -> None:
    """Display error when module is not found"""
    click.secho(
        f"❌ Module '{module_name}' is not installed in this project",
        fg="red",
        err=True,
    )
    click.echo("\n💡 Installed modules:", err=True)
    if state and state.modules:
        for name in state.modules:
            click.echo(f"   - {name}", err=True)
    else:
        click.echo("   (none)", err=True)


def _show_removal_warning(module_name: str, keep_data: bool) -> None:
    """Display warning about module removal"""
    click.secho(
        f"\n⚠️  WARNING: You are about to remove the '{module_name}' module",
        fg="yellow",
        bold=True,
    )
    click.echo("\nThis action will:")
    click.echo(f"  • Remove modules/{module_name}/ directory")
    click.echo("  • Remove the module's managed path dependency from pyproject.toml")
    click.echo("  • Refresh poetry.lock")
    click.echo("  • Update .quickscale/state.yml")
    click.echo("  • Update .quickscale/config.yml")
    click.echo("  • Update quickscale.yml (if exists)")
    click.echo("  • Regenerate managed module wiring files")

    if not keep_data:
        click.secho(
            "\n🚨 DATABASE WARNING: This does NOT remove database tables!",
            fg="red",
            bold=True,
        )
        click.echo(
            "   The module's tables, their rows and its migration records remain."
        )
        click.echo("   Removal never runs reverse migrations and deletes the module's")
        click.echo(
            "   migration files. If this module has Django migrations, reverse them"
        )
        click.echo(
            "   BEFORE confirming this removal, while those files are still installed."
        )
        click.echo(
            "   Review the full plan first by appending --plan to the command below,"
        )
        click.echo(
            "   confirm its target database and every affected app, and take a backup;"
        )
        click.echo("   Django also reverses other apps' migrations that depend on it:")
        click.echo(
            '   QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" '
            f"python manage.py migrate quickscale_{module_name} zero"
        )

    click.echo("\n💡 To change immutable options, re-embed after removal:")
    click.echo(f"   quickscale plan --add {module_name}")
    click.echo("   quickscale apply")


def _log_step_result(success: bool, message: str, is_error: bool = False) -> None:
    """Log the result of a removal step"""
    if is_error:
        icon = "✅" if success else "❌"
        color = "green" if success else "red"
    else:
        icon = "✅" if success else "⚠️ "
        color = "green" if success else "yellow"
    click.secho(f"  {icon} {message}", fg=color)


def _show_success_message(module_name: str, keep_data: bool) -> None:
    """Display success message and next steps"""
    click.secho(
        f"\n✅ Module '{module_name}' removed successfully!", fg="green", bold=True
    )

    click.echo("\n📋 Next steps:")
    click.echo("  1. Review managed wiring files for expected module list")
    click.echo("  2. Run quickscale apply to reconcile any remaining config drift")
    if not keep_data:
        click.echo(
            f"  3. The {module_name} tables, rows and migration records remain; "
            "re-embed compatible module code before reviewing a reverse plan or "
            "dropping them"
        )
    click.echo("\n💡 To re-embed with different options:")
    click.echo(f"   quickscale plan --add {module_name}")
    click.echo("   quickscale apply")
