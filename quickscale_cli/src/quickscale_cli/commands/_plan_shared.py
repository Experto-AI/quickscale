"""Shared planner helpers for module selection and configuration assembly.

Implementation detail of :mod:`quickscale_cli.commands.plan_command`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

import os
import shlex
import stat
from pathlib import Path
from typing import Any, NamedTuple


from quickscale_core.schema.config_schema import ModuleConfig, QuickScaleConfig

import quickscale_core.manifest.required_modules as _required_modules
import quickscale_core.schema.state_schema as _state_schema
import quickscale_core.contracts.module_options as _module_options
import quickscale_core.schema.config_schema as _config_schema
import click
import quickscale_cli.commands._config_write as _config_write
import quickscale_cli.commands.interaction as _interaction
import quickscale_cli.commands.module_config as _module_config


def _format_apply_command(config_path: Path, *, from_dir: Path | None = None) -> str:
    """Format a POSIX shell invocation for the config just saved."""
    if config_path.absolute() == (from_dir or Path.cwd()) / "quickscale.yml":
        return "quickscale apply"
    argument = str(config_path)
    separator = "-- " if argument.startswith("-") else ""
    return f"quickscale apply {separator}{shlex.quote(argument)}"


class _ConfigSourceSnapshot(NamedTuple):
    """Desired-config source inspected before a plan write.

    *source* and *identity* describe the bytes and referent the planner
    inspected; *absent* records that no path entry existed.  *link* carries
    the inspected symlink (identity, link text and resolved referent) so a
    later write refuses a link retargeted during the wizard.
    """

    source: str | None
    identity: tuple[int, int] | None
    absent: bool
    link: _config_write._LinkBinding | None = None

    @property
    def desired_absent(self) -> bool:
        """Whether the desired config has no readable referent to validate."""
        return self.absent or (
            self.source is None and self.link is not None and self.link.referent_absent
        )


def _snapshot_config_source(config_path: Path) -> _ConfigSourceSnapshot:
    """Capture the desired-config source before a prompt or preview is built.

    The read is nonblocking and its descriptor is checked for a regular file
    before any read, so a FIFO or device never blocks the planner; a path that
    changes type after the check is refused without reading.  An undecodable
    existing file keeps its identity so the overwrite still detects a
    concurrent replacement, while the confirmed overwrite keeps working.  A
    symlink records its own identity and referent so a retarget during the
    wizard refuses at the write.
    """
    try:
        link_info = os.lstat(config_path)
    except FileNotFoundError:
        return _ConfigSourceSnapshot(None, None, True)
    except OSError as error:
        raise click.ClickException(
            "The desired configuration could not be inspected: "
            f"{config_path}. Re-run the command."
        ) from error
    link = _inspect_link(config_path, link_info)
    if stat.S_ISLNK(link_info.st_mode) and link is None:
        raise click.ClickException(
            "The desired configuration link could not be inspected: "
            f"{config_path}. Re-run the command."
        )
    inspected_identity = _inspected_identity(config_path, link_info)
    try:
        info, source = _config_write._read_regular_text(config_path)
    except FileNotFoundError:
        # The open observed the path absent.  A dangling symlink keeps its link
        # binding; a plain entry that vanished binds absence so a file recreated
        # during the wizard is never overwritten without a prompt.
        if link is None:
            return _ConfigSourceSnapshot(None, None, True)
        if not link.referent_absent:
            link = link._replace(referent_absent=True)
        return _ConfigSourceSnapshot(None, None, False, link)
    except _config_write._UndecodableDesiredFile as error:
        return _ConfigSourceSnapshot(
            None,
            (error.info.st_dev, error.info.st_ino),
            False,
            link,
        )
    except _config_write._NonRegularDesiredFile, OSError:
        if inspected_identity is None and link is None:
            raise click.ClickException(
                "The desired configuration could not be inspected: "
                f"{config_path}. Re-run the command."
            ) from None
        return _ConfigSourceSnapshot(None, inspected_identity, False, link)
    return _ConfigSourceSnapshot(source, (info.st_dev, info.st_ino), False, link)


def _inspected_identity(
    config_path: Path, link_info: os.stat_result
) -> tuple[int, int] | None:
    """Bind the entry identity inspected before the read is attempted.

    A regular destination's lstat identity is used directly, so a replacement
    after a failed read is never mistaken for the inspected file.  A symlink
    uses its referent that was stat'ed before the read.
    """
    if not stat.S_ISLNK(link_info.st_mode):
        return link_info.st_dev, link_info.st_ino
    try:
        referent = os.stat(config_path)
    except OSError:
        return None
    return referent.st_dev, referent.st_ino


def _inspect_link(
    config_path: Path, link_info: os.stat_result
) -> _config_write._LinkBinding | None:
    """Capture a symlink's identity, link text, referent and its absence."""
    if not stat.S_ISLNK(link_info.st_mode):
        return None
    try:
        referent = config_path.resolve()
        try:
            os.stat(config_path)
        except FileNotFoundError:
            referent_absent = True
        else:
            referent_absent = False
        return _config_write._LinkBinding(
            (link_info.st_dev, link_info.st_ino),
            os.readlink(config_path),
            referent,
            referent_absent,
        )
    except OSError, RuntimeError:
        return None


def _copy_module_options(
    options: dict[str, Any] | None,
    *,
    module_name: str | None = None,
) -> dict[str, Any]:
    """Return a shallow copy of module options after pruning legacy keys."""
    copied = dict(options or {})
    if module_name is not None:
        copied = _module_options.sanitize_module_options(module_name, copied)
    return copied


def _merge_module_names(*module_groups: list[str]) -> list[str]:
    """Merge module names while preserving first-seen order."""
    merged: list[str] = []
    for group in module_groups:
        for module_name in group:
            if module_name not in merged:
                merged.append(module_name)
    return merged


def _materialize_required_module_configs(
    module_names: list[str],
    module_options: dict[str, dict[str, Any]],
) -> tuple[list[str], dict[str, dict[str, Any]], list[str]]:
    """Add explicit config blocks for modules required by the selection."""
    present_module_names = _merge_module_names(
        module_names, list(module_options.keys())
    )
    required_configs = _required_modules.resolve_required_modules(present_module_names)
    if not required_configs:
        return present_module_names, module_options, []

    merged_module_names = _merge_module_names(
        present_module_names,
        list(required_configs.keys()),
    )
    merged_module_options = dict(module_options)
    for module_name, options in required_configs.items():
        merged_module_options[module_name] = _copy_module_options(
            options,
            module_name=module_name,
        )

    return merged_module_names, merged_module_options, list(required_configs.keys())


def _get_existing_module_options(
    project_path: Path,
    existing_config: QuickScaleConfig | None,
) -> dict[str, dict[str, Any]]:
    """Collect existing module option dictionaries from config and applied state."""
    options: dict[str, dict[str, Any]] = {}

    if existing_config is not None:
        for module_name, module_config in existing_config.modules.items():
            options[module_name] = _copy_module_options(
                module_config.options,
                module_name=module_name,
            )

    state = _state_schema.StateManager(project_path).load()
    if state is not None:
        for module_name, module_state in state.modules.items():
            options.setdefault(
                module_name,
                _copy_module_options(module_state.options, module_name=module_name),
            )

    return options


def _build_module_configs(
    module_names: list[str],
    module_options: dict[str, dict[str, Any]],
) -> dict[str, ModuleConfig]:
    """Build `ModuleConfig` objects while preserving known option dictionaries."""
    return {
        module_name: _config_schema.ModuleConfig(
            name=module_name,
            options=_copy_module_options(
                module_options.get(module_name),
                module_name=module_name,
            ),
        )
        for module_name in module_names
    }


def _configure_selected_modules(
    module_names: list[str],
    existing_options: dict[str, dict[str, Any]],
    *,
    new_modules: set[str] | None = None,
    allow_reconfigure_existing: bool = False,
    non_interactive: bool = False,
) -> dict[str, dict[str, Any]]:
    """Interactively configure selected modules that expose configurators."""
    configured: dict[str, dict[str, Any]] = {}
    target_new_modules: set[str] = (
        set(module_names) if new_modules is None else new_modules
    )

    if not module_names:
        return configured

    if not non_interactive:
        click.echo("\n⚙️  Interactive module configuration enabled")

    for module_name in module_names:
        current_options = _copy_module_options(
            existing_options.get(module_name),
            module_name=module_name,
        )
        configured[module_name] = current_options

        configurator_entry = _module_config.MODULE_CONFIGURATOR_REGISTRY.get(
            module_name
        )
        if configurator_entry is None:
            continue

        should_configure = module_name in target_new_modules
        if not should_configure and allow_reconfigure_existing:
            should_configure = _interaction.confirm(
                f"Reconfigure {module_name} module options?",
                default=False,
                non_interactive=non_interactive,
            )

        if not should_configure:
            continue

        configured[module_name] = configurator_entry.configure(
            existing_config=current_options,
            non_interactive=non_interactive,
        )

    return configured


def _get_applied_modules(project_path: Path) -> list[str]:
    """Get list of modules already applied to the project

    Returns:
        List of module names that have been applied

    """
    state_manager = _state_schema.StateManager(project_path)
    state = state_manager.load()

    if state is None:
        return []

    return list(state.modules.keys())


def _collect_existing_modules(
    project_path: Path, existing_config: QuickScaleConfig | None
) -> list[str]:
    """Collect all existing modules from state and config."""
    applied_modules = _get_applied_modules(project_path)
    config_modules = list(existing_config.modules.keys()) if existing_config else []
    return list(set(applied_modules + config_modules))
