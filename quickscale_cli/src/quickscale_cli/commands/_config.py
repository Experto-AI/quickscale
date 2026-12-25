"""Config loading, prerequisite validation, and immutable-change checks.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`;
collaborators are resolved through the sibling modules that define
them (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import click
import yaml


from quickscale_core.schema.config_schema import (
    QuickScaleConfig,
)
from quickscale_core.schema.delta import ConfigDelta
from quickscale_core.schema.state_schema import (
    QuickScaleState,
)
from quickscale_core.manifest import ModuleManifest
from quickscale_core.manifest.loader import ManifestError

# AF6 Phase 2 — core step bodies

import quickscale_core.contracts.module_catalog as _module_catalog
import quickscale_core.manifest.required_modules as _required_modules
import quickscale_core.schema.config_schema as _config_schema
import quickscale_cli.commands.apply_support as _apply_support
import quickscale_cli.commands._config_write as _config_write
import quickscale_core.contracts.resolvers as _resolvers
import quickscale_core.manifest.loader as _loader
import quickscale_core.contracts.module_options as _module_options
import quickscale_cli.commands._module_update_journal as _module_update_journal


def _abort_for_not_ready_modules(module_names: list[str], *, source: str) -> None:
    """Abort apply when non-public-ready modules appear in config or applied state."""
    not_ready = _module_catalog.find_not_ready_modules(module_names)
    if not not_ready:
        return

    click.secho(
        f"\n❌ {source} references modules that are not public-ready:",
        fg="red",
        err=True,
        bold=True,
    )
    for module_name in not_ready:
        reason = _module_catalog.get_module_readiness_reason(module_name)
        if reason is not None:
            click.echo(f"  • {reason}", err=True)

    click.echo(
        "\n💡 Remove these modules from quickscale.yml or the unsupported project "
        "state before running 'quickscale apply'.",
        err=True,
    )
    raise click.Abort()


def _abort_for_manifest_error(error: ManifestError, *, command_name: str) -> None:
    """Abort apply/status with an actionable manifest validation message."""
    click.secho(
        f"\n❌ Installed module manifest error during '{command_name}':",
        fg="red",
        err=True,
        bold=True,
    )
    click.echo(f"  • {error}", err=True)
    click.echo(
        "\n💡 Fix the embedded module.yml or remove and re-embed the affected "
        f"module before running 'quickscale {command_name}' again.",
        err=True,
    )
    raise click.Abort()


def _load_module_manifests(
    project_path: Path,
    module_names: list[str],
    *,
    strict: bool = False,
) -> dict[str, ModuleManifest]:
    """Load manifests for all installed modules"""
    manifests: dict[str, ModuleManifest] = {}
    for module_name in module_names:
        manifest = _loader.get_manifest_for_module(
            project_path, module_name, strict=strict
        )
        if manifest:
            manifests[module_name] = manifest
    return manifests


def _check_immutable_config_changes(delta: ConfigDelta) -> bool:
    """Check for immutable config changes and show errors

    Returns True if there are no immutable changes (safe to proceed)
    Returns False if there are immutable changes (should abort)

    """
    if not delta.has_immutable_config_changes:
        return True

    click.secho(
        "\n❌ Cannot apply: Immutable configuration changes detected!",
        fg="red",
        bold=True,
    )
    click.echo("\nThe following options cannot be changed after embed:\n")

    for module_name, change in delta.get_all_immutable_changes():
        click.echo(f"  ✗ {module_name}.{change.option_name}:")
        click.echo(f"    Current: {change.old_value}")
        click.echo(f"    Desired: {change.new_value}")

    click.secho(
        "\n⚠️  DATA LOSS WARNING: the only safe path is remove + re-add,",
        fg="yellow",
        bold=True,
    )
    click.echo(
        "   which drops the module's database tables/migrations and discards\n"
        "   any user edits inside the module's managed files."
    )

    click.echo("\n💡 To change immutable options:")
    modules_with_immutable = set(
        module_name for module_name, _ in delta.get_all_immutable_changes()
    )
    for module_name in modules_with_immutable:
        click.echo(f"   1. quickscale remove {module_name}")
        click.echo("   2. Update quickscale.yml with new options")
        click.echo("   3. quickscale apply")
        click.echo()

    click.echo(
        "   `quickscale remove` snapshots every mutable file (module dir,\n"
        "   managed settings/urls, quickscale.yml, .quickscale state) before\n"
        "   mutating and rolls back automatically if removal fails, so it is\n"
        "   the safe path for changing an immutable option."
    )

    return False


def _abort_for_config_driven_module_removals(delta: ConfigDelta) -> None:
    """Reject desired-state removals that must go through quickscale remove."""
    if not delta.modules_to_remove:
        return

    click.secho(
        "\n❌ Cannot apply: config-driven module removals are not supported.",
        fg="red",
        bold=True,
    )
    click.echo("\nThe following installed modules were removed from quickscale.yml:\n")
    for module_name in delta.modules_to_remove:
        click.echo(f"  ✗ {module_name}")

    click.secho(
        "\n⚠️  DATA LOSS WARNING: deleting a module from quickscale.yml and",
        fg="yellow",
        bold=True,
    )
    click.echo(
        "   applying will not run the explicit remove path, so you would lose\n"
        "   `quickscale remove`'s built-in snapshot/rollback safety for the\n"
        "   module dir, managed settings/urls, quickscale.yml, and .quickscale\n"
        "   state. The explicit remove workflow is the safe path."
    )

    click.echo("\n💡 Use the explicit remove workflow instead:")
    for module_name in delta.modules_to_remove:
        click.echo(f"   1. quickscale remove {module_name}")
    click.echo("   2. Re-run quickscale apply")
    click.echo(
        "   `quickscale remove` snapshots every mutable file before mutating\n"
        "   and rolls back automatically if removal fails."
    )
    click.echo(
        "\nApply will not partially remove installed modules from managed wiring "
        "without also updating authoritative module state."
    )
    raise click.Abort()


def _update_module_config_in_state(
    state: QuickScaleState,
    config: QuickScaleConfig,
    delta: ConfigDelta,
) -> None:
    """Update module options in state after mutable config changes"""
    del config
    config_deltas = getattr(delta, "config_deltas", {})
    if not isinstance(config_deltas, Mapping):
        return

    for module_name, module_delta in config_deltas.items():
        if module_delta.has_mutable_changes and module_name in state.modules:
            # Update options with new values. A removal (desired value
            # absent, read as ``None`` by the delta) drops the key instead
            # of persisting a null marker: a null entry would mismatch
            # desired state at every later drift check and block the update
            # that reconciles it, while absence resolves to the manifest
            # default everywhere else.
            current_options = state.modules[module_name].options or {}
            for change in module_delta.mutable_changes:
                if change.new_value is None:
                    current_options.pop(change.option_name, None)
                    continue
                current_options[change.option_name] = change.new_value
            state.modules[
                module_name
            ].options = _module_options.sanitize_module_options(
                module_name,
                current_options,
            )


def _sanitize_loaded_module_configs(qs_config: QuickScaleConfig) -> list[str]:
    """Normalize module configs so legacy keys never persist after apply."""
    sanitized_modules: list[str] = []
    for module_name, module_config in qs_config.modules.items():
        normalized = _module_options.sanitize_module_options(
            module_name, module_config.options or {}
        )
        if normalized == (module_config.options or {}):
            continue
        module_config.options = normalized
        sanitized_modules.append(module_name)
    return sanitized_modules


def _materialize_required_module_configs(qs_config: QuickScaleConfig) -> list[str]:
    """Add explicit module config blocks required by selected modules."""
    required_configs = _required_modules.resolve_required_modules(
        qs_config.modules.keys()
    )
    if not required_configs:
        return []

    for module_name, options in required_configs.items():
        qs_config.modules[module_name] = _config_schema.ModuleConfig(
            name=module_name,
            options=_module_options.sanitize_module_options(module_name, options),
        )

    return list(required_configs.keys())


def _normalize_desired_config(qs_config: QuickScaleConfig) -> None:
    """Normalize desired config in memory exactly as apply prepares its delta."""
    _sanitize_loaded_module_configs(qs_config)
    _materialize_required_module_configs(qs_config)


def _read_normalized_desired_config(config_path: Path) -> QuickScaleConfig | None:
    """Return the read-only normalized desired state, or ``None`` if unreadable.

    Mirrors the validation and normalization apply's context preparation runs
    before computing its delta, without writing config or printing diagnostics.
    A malformed or unreadable config returns ``None`` so the command path that
    owns the diagnostic reports it.
    """
    try:
        yaml_content = config_path.read_bytes().decode("utf-8")
        qs_config = _config_schema.validate_config(yaml_content)
        _normalize_desired_config(qs_config)
    except (
        _config_schema.ConfigValidationError,
        ManifestError,
        _required_modules.ImproperlyConfigured,
        OSError,
        UnicodeDecodeError,
    ):
        return None
    return qs_config


def _echo_refused_module_option_hint(yaml_content: str, module_name: str) -> None:
    """Render the remediation hint for a config-load module-option refusal.

    ``validate_config`` refuses an invalid option before the prerequisite
    checks run, so the refusal names the module and the raw desired values are
    read back from the same YAML text for the adapter-hook guidance.
    """
    modules = (yaml.safe_load(yaml_content) or {}).get("modules") or {}
    options = modules.get(module_name) if isinstance(modules, Mapping) else None
    _apply_support.echo_module_option_abort_hint(
        module_name, options if isinstance(options, Mapping) else None
    )


def _load_and_validate_config(
    config_path: Path,
    *,
    write_normalized: bool = True,
    source_text: str | None = None,
) -> QuickScaleConfig:
    """Load and validate configuration from file.

    Args:
        config_path: Desired-state YAML path.
        write_normalized: Write the normalized module section immediately.
            Apply reads the file before it holds the project admission lock,
            so it passes ``False`` and persists the normalized form later.
        source_text: Exact file text the caller already read.  Apply passes
            the pre-lock snapshot so the later write can detect a concurrent
            user edit.
    """
    if not config_path.exists():
        click.secho(
            f"❌ Configuration file not found: {config_path}", fg="red", err=True
        )
        click.echo(
            "\n💡 Create a configuration with: quickscale plan <project-slug>",
            err=True,
        )
        raise click.Abort()

    click.echo(f"\n📋 Reading configuration: {config_path}")
    try:
        yaml_content = (
            source_text
            if source_text is not None
            else config_path.read_bytes().decode("utf-8")
        )
        qs_config = _config_schema.validate_config(yaml_content)
        sanitized_modules = _sanitize_loaded_module_configs(qs_config)
        required_modules = _materialize_required_module_configs(qs_config)
        if write_normalized:
            original_data = yaml.safe_load(yaml_content) or {}
            original_modules = original_data.get("modules") or {}
            normalized_yaml = _config_schema.generate_yaml(qs_config)
            normalized_data = yaml.safe_load(normalized_yaml) or {}
            normalized_modules = normalized_data.get("modules") or {}
            if normalized_modules != original_modules:
                _config_write._write_desired_config(
                    config_path,
                    normalized_yaml,
                    expected_source=yaml_content,
                )
                if sanitized_modules:
                    click.secho(
                        "✅ Sanitized legacy module config keys in quickscale.yml",
                        fg="green",
                    )
                if required_modules:
                    click.secho(
                        "✅ Added required module config to quickscale.yml: "
                        + ", ".join(required_modules),
                        fg="green",
                    )
        _validate_module_prerequisites(qs_config)
        return qs_config
    except _config_schema.ConfigValidationError as e:
        click.secho(f"\n❌ Configuration error:\n{e}", fg="red", err=True)
        if e.module_name is not None:
            _echo_refused_module_option_hint(yaml_content, e.module_name)
        raise click.Abort()
    except Exception as e:
        click.secho(f"\n❌ Failed to read configuration: {e}", fg="red", err=True)
        raise click.Abort()


def _read_desired_config_after_lock(
    config_path: Path,
    expected_source: str,
    *,
    expected_identity: tuple[int, int] | None = None,
) -> str:
    """Reread the desired YAML under the project lock and refuse a change.

    The read is bound to one nonblocking descriptor, checked for a regular
    file before any read, and bracketed by the requested path's own link
    identity and the referent's identity.  An unchanged symlinked
    configuration is accepted: its link and its referent are each compared
    with their own inspected identity.  A replacement, a retarget or an
    in-place save during the read refuses instead of returning stale text.

    Raises:
        click.ClickException: When the file is removed, unreadable,
            non-regular, replaced, retargeted, edited during the read, or no
            longer matches the expected text or identity.
    """
    unreadable = click.ClickException(
        "The desired configuration could not be reread while apply "
        f"waited for the project lock: {config_path}. Re-run "
        "'quickscale apply'."
    )
    changed = click.ClickException(
        "The desired configuration changed while apply waited for the "
        f"project lock: {config_path}. Re-run 'quickscale apply'."
    )
    try:
        link_before = os.lstat(config_path)
        live, current = _config_write._read_regular_text(
            config_path, expected_identity=expected_identity
        )
    except _config_write._NonRegularDesiredFile as error:
        raise changed from error
    except _config_write._ChangedDesiredFile as error:
        raise changed from error
    except (_config_write._UndecodableDesiredFile, OSError) as error:
        raise unreadable from error
    try:
        after = os.lstat(config_path)
        referent = os.stat(config_path)
    except OSError as error:
        raise unreadable from error
    identity = (live.st_dev, live.st_ino)
    if (after.st_dev, after.st_ino) != (link_before.st_dev, link_before.st_ino):
        raise changed
    if (referent.st_dev, referent.st_ino) != identity:
        raise changed
    if (referent.st_size, referent.st_mtime_ns) != (live.st_size, live.st_mtime_ns):
        raise changed
    if current != expected_source:
        raise changed
    return current


def _verify_desired_config_unchanged(ctx: Any) -> None:
    """Refuse when the desired YAML changed since the pre-lock read.

    Call this under the shared project lock before binding recovery intent or
    rewriting desired state, so a refusal leaves no new apply ledger behind.
    """
    config_path = getattr(ctx, "config_path", None)
    expected_source = getattr(ctx, "original_config_text", None)
    identity = getattr(ctx, "original_config_identity", None)
    if not isinstance(config_path, Path) or not isinstance(expected_source, str):
        return
    _read_desired_config_after_lock(
        config_path,
        expected_source,
        expected_identity=identity if isinstance(identity, tuple) else None,
    )


def _normalization_pending(ctx: Any) -> bool:
    """Return whether *ctx* holds a normalized module block to persist.

    Read-only: compares the pre-lock YAML snapshot with the normalized
    rendering so the pre-lock no-op gate can route this case through the
    project lock instead of exiting before the write.
    """
    qs_config = getattr(ctx, "qs_config", None)
    source = getattr(ctx, "original_config_text", None)
    if not isinstance(qs_config, QuickScaleConfig) or not isinstance(source, str):
        return False
    try:
        current_data = yaml.safe_load(source) or {}
        normalized_data = yaml.safe_load(_config_schema.generate_yaml(qs_config)) or {}
    except yaml.YAMLError:
        return False
    if not isinstance(current_data, dict) or not isinstance(normalized_data, dict):
        return False
    return (current_data.get("modules") or {}) != (normalized_data.get("modules") or {})


def _normalize_before_generation(
    config_path: Path,
    qs_config: QuickScaleConfig,
    desired_source: str,
    *,
    has_project_record: bool,
    expected_identity: tuple[int, int] | None = None,
) -> _config_write._WrittenDesiredConfig | None:
    """Normalize a journal-free fresh target before its initial commit.

    Existing targets carry a project record, so their desired YAML is written
    only after admission under the shared lock.  A fresh target takes the
    BASE ordering instead: normalization precedes generation's initial commit,
    so the tree is clean for the pre-embed Git guard.

    Returns:
        The text and installed identity written, or ``None`` when the target
        must wait for admission or needed no normalization.
    """
    if has_project_record:
        return None
    return _persist_normalized_desired_config(
        config_path,
        qs_config,
        expected_source=desired_source,
        expected_identity=expected_identity,
    )


def _normalize_confirmed_fresh_context(
    ctx: Any,
) -> _config_write._WrittenDesiredConfig | None:
    """Normalize a confirmed fresh apply before its initial commit.

    Called by ``_prepare_apply_project`` after generation proves its
    prerequisites and before the initial commit: a declined prompt or a
    pre-generation refusal leaves the source untouched, while a successful
    fresh run commits normalized YAML without an amend.

    Returns:
        The text and installed identity written, or ``None`` when nothing was
        normalized.  The caller uses them to admit its own atomic replacement
        of the preserved configuration in generation's target snapshot.
    """
    config_path = getattr(ctx, "config_path", None)
    qs_config = getattr(ctx, "qs_config", None)
    source = getattr(ctx, "original_config_text", None)
    source_identity = getattr(ctx, "original_config_identity", None)
    output_path = getattr(ctx, "output_path", None)
    if not (
        isinstance(config_path, Path)
        and isinstance(qs_config, QuickScaleConfig)
        and isinstance(source, str)
        and isinstance(output_path, Path)
    ):
        return None
    has_project_record = bool(
        getattr(ctx, "existing_state", None) is not None
        or (
            getattr(ctx, "has_pending_post_embed_recovery", False) is True
            and getattr(ctx, "discard_recovery", False) is not True
        )
        or os.path.lexists(_module_update_journal._update_journal_path(output_path))
    )
    written = _normalize_before_generation(
        config_path,
        qs_config,
        source,
        has_project_record=has_project_record,
        expected_identity=(
            source_identity if isinstance(source_identity, tuple) else None
        ),
    )
    if written is not None:
        ctx.original_config_text = written.text
        ctx.original_config_identity = written.identity
    return written


def _persist_normalized_config_if_present(ctx: Any) -> bool:
    """Persist a context's normalized desired YAML when a real pair exists.

    On a write, the context's expected source text is advanced to the exact
    text this write produced, never a reread: a later under-lock check (for
    example the provenance repair gate) detects an operator edit made between
    the write and that check, and does not mistake QuickScale's own
    normalization for one.
    """
    config_path = getattr(ctx, "config_path", None)
    qs_config = getattr(ctx, "qs_config", None)
    if isinstance(config_path, Path) and isinstance(qs_config, QuickScaleConfig):
        identity = getattr(ctx, "original_config_identity", None)
        written = _persist_normalized_desired_config(
            config_path,
            qs_config,
            expected_source=getattr(ctx, "original_config_text", None),
            expected_identity=identity if isinstance(identity, tuple) else None,
        )
        if written is not None:
            ctx.original_config_text = written.text
            ctx.original_config_identity = written.identity
            return True
        return False
    return False


def _persist_normalized_desired_config(
    config_path: Path,
    qs_config: QuickScaleConfig,
    *,
    expected_source: str | None = None,
    expected_identity: tuple[int, int] | None = None,
) -> _config_write._WrittenDesiredConfig | None:
    """Write the normalized desired YAML for an admitted or fresh target.

    ``_load_and_validate_config`` is read-only before admission.  An
    existing-target write runs under the shared project lock, so a late
    sibling journal refuses the run before desired state is rewritten.  The
    fresh-target caller (``_normalize_confirmed_fresh_context``) runs under
    the destination's publication lock after generation proves its
    prerequisites and before the initial commit.  With *expected_source*, a
    file changed since the pre-lock read refuses instead of being overwritten.

    Returns:
        The text written with the installed target's identity, or ``None``
        when the file was already current or absent.  Callers keep the text
        as their expected snapshot so a later edit is detected instead of
        being reread, and the identity lets generation admit this exact
        replacement.
    """
    if expected_source is not None:
        current = _read_desired_config_after_lock(
            config_path,
            expected_source,
            expected_identity=expected_identity,
        )
    else:
        if not config_path.is_file():
            return None
        try:
            current = config_path.read_bytes().decode("utf-8")
        except (OSError, UnicodeError) as error:
            raise click.ClickException(
                f"Failed to normalize {config_path}: {error}"
            ) from error
    try:
        normalized = _config_schema.generate_yaml(qs_config)
    except OSError as error:
        raise click.ClickException(
            f"Failed to normalize {config_path}: {error}"
        ) from error
    try:
        current_data = yaml.safe_load(current) or {}
        normalized_data = yaml.safe_load(normalized) or {}
    except yaml.YAMLError as error:
        raise click.ClickException(
            f"Failed to normalize {config_path}: {error}"
        ) from error
    if not isinstance(current_data, dict) or not isinstance(normalized_data, dict):
        raise click.ClickException(
            f"Failed to normalize {config_path}: the desired YAML is not a mapping."
        )
    if (current_data.get("modules") or {}) == (normalized_data.get("modules") or {}):
        return None
    try:
        written = _config_write._write_desired_config(
            config_path,
            normalized,
            expected_source=current,
            expected_identity=expected_identity,
        )
    except OSError as error:
        raise click.ClickException(
            f"Failed to normalize {config_path}: {error}"
        ) from error
    click.secho("✅ Normalized quickscale.yml", fg="green")
    return written


def _abort_for_disabled_required_modules(qs_config: QuickScaleConfig) -> None:
    """Refuse a module switched off while an installed module requires it.

    Rule 1 (D3): ``apply`` refuses to switch a module off while an installed
    module lists it in ``required_modules``; wiring a dependent module against
    a switched-off foundation would leave its own URLs and runtime calls
    pointing at disabled surfaces.
    """
    installed_modules = set(qs_config.modules)
    offenders: list[tuple[str, str]] = []
    manifests: dict[str, Any] = {}
    for module_name in sorted(installed_modules):
        try:
            resolved = _resolved_module_options(
                module_name, qs_config.modules[module_name].options or {}
            )
        except _config_schema.ConfigValidationError:
            # A retired option key is refused by the existing prerequisite
            # checks with its authored message; this check only reads the
            # enabled flag.
            continue
        if bool(resolved.get("enabled", True)):
            continue
        for dependant in sorted(installed_modules - {module_name}):
            manifest = manifests.get(dependant)
            if manifest is None:
                manifest = _resolvers.load_module_manifest_with_fallback(dependant)
                manifests[dependant] = manifest
            if module_name in manifest.required_modules:
                offenders.append((module_name, dependant))

    if not offenders:
        return

    click.secho(
        "\n❌ Some configured modules are switched off while other installed "
        "modules require them:",
        fg="red",
        err=True,
    )
    for module_name, dependant in offenders:
        click.echo(
            f"  • '{module_name}' is switched off (enabled: false) but "
            f"'{dependant}' requires it.",
            err=True,
        )
    click.echo(
        "\n💡 Re-enable the switched-off module in quickscale.yml or remove "
        "the modules that require it.",
        err=True,
    )
    raise click.Abort()


def _abort_for_module_option_issues(
    module_name: str,
    options: Mapping[str, Any] | None,
) -> None:
    """Abort apply when a configured module's option values are incomplete."""
    issues = _apply_support.module_option_issues(module_name, options)
    if not issues:
        return
    click.secho(
        f"\n❌ {module_name.capitalize()} module configuration is incomplete "
        "for apply:",
        fg="red",
        err=True,
    )
    for issue in issues:
        click.echo(f"  • {issue}", err=True)
    _apply_support.echo_module_option_abort_hint(module_name, options)
    raise click.Abort()


def _validate_module_prerequisites(qs_config: QuickScaleConfig) -> None:
    """Validate actionable module-specific prerequisites before apply proceeds.

    A module's required modules were already materialized into the config, so
    the prerequisite checks here cover option values — every configured
    module's declared checks, through the one manifest validation engine —
    module readiness, and the rule-1 refusal of a module switched off while
    an installed module requires it.
    """
    _abort_for_disabled_required_modules(qs_config)

    _abort_for_not_ready_modules(
        list(qs_config.modules.keys()), source="quickscale.yml"
    )

    for module_name in sorted(qs_config.modules):
        _abort_for_module_option_issues(
            module_name,
            qs_config.modules[module_name].options,
        )


def _resolved_module_options(
    module_name: str,
    options: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Resolved option values with a blank string falling back to the default.

    Operator guidance names the conventional value when a configured string is
    blank, the same way the manifest default applies at apply time.
    """
    resolved = _resolvers.resolve_manifest_module_options(module_name, options)
    defaults = _resolvers.resolve_manifest_module_options(module_name)
    return {
        key: (defaults.get(key, value) if value in ("", None) else value)
        for key, value in resolved.items()
    }
