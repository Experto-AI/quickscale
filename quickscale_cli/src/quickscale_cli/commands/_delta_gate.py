"""Apply delta display and abort conditions for existing projects."""

from __future__ import annotations

from pathlib import Path

import click

from quickscale_core.schema.delta import ConfigDelta
from quickscale_core.schema.state_schema import QuickScaleState

import quickscale_cli.commands._config as _config
import quickscale_cli.commands.interaction as _interaction
import quickscale_core.schema.delta as _delta


def _handle_delta_and_existing_state(
    delta: ConfigDelta,
    existing_state: QuickScaleState | None,
    *,
    has_pending_post_embed_recovery: bool = False,
    has_pending_provenance_repair: bool = False,
    has_pending_adoption: bool = False,
    has_pending_normalization: bool = False,
    non_interactive: bool = False,
    config_path: Path | None = None,
) -> None:
    """Handle delta display and abort conditions for existing state.

    *has_pending_normalization* keeps a normalization-only change from
    exiting at the no-op gate: the write runs under the project lock.
    """
    if existing_state is None:
        return

    click.echo("\n📊 Change Detection:")
    click.echo(_delta.format_delta(delta))

    if getattr(delta, "package_changed", False) is True:
        config_label = str(config_path) if config_path is not None else "quickscale.yml"
        retry = (
            "re-run your original 'quickscale apply' invocation"
            if config_path is not None
            else "re-run 'quickscale apply'"
        )
        raise click.ClickException(
            f"{config_label} names project package "
            f"'{delta.new_package}', but the recorded state records "
            f"'{delta.old_package}'. Package renames are not supported "
            f"after generation; reconcile {config_label} with the recorded "
            f"package (or restore the recorded state) and {retry}. "
            "No project files were changed."
        )

    if not delta.has_changes:
        if has_pending_post_embed_recovery:
            click.echo(
                "\n♻️  Pending post-embed apply recovery detected. "
                "Checking it against the current intent before running the "
                "remaining steps."
            )
            return
        if has_pending_provenance_repair:
            click.echo(
                "\n🔧 Provenance repair needed. "
                "Continuing under advisory lock to repair state."
            )
            return
        if has_pending_adoption:
            click.echo(
                "\n🧩 Contract adoption needed. Continuing under the advisory lock."
            )
            return
        if has_pending_normalization:
            click.echo("\n📝 Normalizing quickscale.yml under the project lock.")
            return
        click.secho(
            "\n✅ Nothing to do. Configuration matches applied state.", fg="green"
        )
        raise _interaction.NoChangesRequired()

    _config._abort_for_config_driven_module_removals(delta)

    if not _config._check_immutable_config_changes(delta):
        raise click.Abort()

    if delta.theme_changed:
        click.secho(
            "\n⚠️  WARNING: Theme changes are not supported after initial project generation!",
            fg="red",
            bold=True,
        )
        click.echo(
            "   Theme changes require regenerating the entire project from scratch.",
        )
        _interaction.confirm_or_cancel(
            "Continue anyway?",
            default=False,
            non_interactive=non_interactive,
        )
