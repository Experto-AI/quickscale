"""Small support helpers for the apply and plan commands.

The command modules keep the public Click surface and orchestration flow;
helpers that only prepare subprocess context, or that both command flows use
to judge and explain module option values, live here to keep those
coordinators focused and easy to audit.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import click
import yaml

from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback
from quickscale_core.manifest.option_validation import validate_module_options
from quickscale_core.schema.config_schema import ConfigValidationError

import quickscale_cli.commands.interaction as _interaction


def _build_quickscale_env() -> dict[str, str]:
    """Build the environment used by nested QuickScale CLI subprocesses.

    Source-tree entries on ``sys.path`` are propagated only to nested
    ``quickscale_cli.main`` calls.  Foreign subprocesses continue to inherit
    their normal environment from the caller.
    """
    extra_paths: list[str] = []
    for path in sys.path:
        if not path or path == ".":
            continue
        path_obj = Path(path)
        if not path_obj.is_dir():
            continue
        if (path_obj / "quickscale_core").is_dir() or (
            path_obj / "quickscale_cli"
        ).is_dir():
            extra_paths.append(path)

    if not extra_paths:
        return os.environ.copy()

    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    combined = os.pathsep.join(extra_paths)
    if existing:
        combined = existing + os.pathsep + combined
    env["PYTHONPATH"] = combined
    return env


def _resolve_apply_raw_root(config_path: Path) -> Path:
    """Resolve the output root from a best-effort raw config parse.

    The parsed apply shares this same beside-config resolution, so raw
    preflight and parsed preparation cannot select different roots.  The
    root is the directory holding the selected config, not the config
    link's own target: a symlinked config inside a project still names that
    project.  Without a readable slug the existing-project resolution runs
    slug-less and the config's parent stays the preflight fallback; parsed
    preparation owns the invalid-config refusal.
    """
    from quickscale_cli.commands import _generation_target

    parent = config_path.parent.resolve()
    try:
        raw_config = yaml.safe_load(config_path.read_text())
    except Exception:
        return _generation_target._resolve_existing_project_root(config_path) or parent

    if not isinstance(raw_config, Mapping):
        return _generation_target._resolve_existing_project_root(config_path) or parent
    project_raw = raw_config.get("project")
    if not isinstance(project_raw, Mapping):
        return _generation_target._resolve_existing_project_root(config_path) or parent

    slug = str(project_raw.get("slug") or "")
    if not slug:
        return _generation_target._resolve_existing_project_root(config_path) or parent
    return _generation_target._determine_output_path(config_path, slug)


def _report_theme_preflight_error(error: ValueError) -> None:
    """Render the stable CLI error for a failed theme preflight."""
    click.secho("\n❌ Theme validation failed:", fg="red", err=True, bold=True)
    for line in str(error).splitlines():
        click.echo(f"  • {line}", err=True)
    click.echo(
        "\n💡 Update project.theme to 'showcase_react' in all present "
        "configuration files before running 'quickscale apply'.",
        err=True,
    )


def module_option_issues(
    module_name: str, options: Mapping[str, Any] | None
) -> list[str]:
    """Return one configured module's manifest-declared option issues.

    Every module's values are judged by the checks authored next to the
    option in its ``module.yml`` ``validation`` block, through the same
    engine the generated project's startup check uses, so the CLI holds no
    per-module validation copy and the refusal works in bundled-only
    installations where no module source exists yet.
    """
    return validate_module_options(
        load_module_manifest_with_fallback(module_name), options or {}
    )


def module_adapter_module(module_name: str) -> Any | None:
    """Return a managed module's adapter module, or ``None`` when unreachable.

    Module-owned predicates and guidance are adapter code (Module Conventions
    rule 12).  A context with no importable module source (a bundled-only
    install) cannot load the adapter; callers then render generic guidance
    instead of failing, while the option-validation engine still owns the
    abort.
    """
    try:
        from quickscale_core.contracts.module_discovery import (
            ImproperlyConfigured,
        )
        from quickscale_core.manifest.entry_point import (
            load_managed_adapter_module,
        )
    except ImportError:  # pragma: no cover - core always ships with the CLI
        return None
    try:
        return load_managed_adapter_module(module_name)
    except ImproperlyConfigured:
        return None


#: The generic adapter hook a module's adapter module may implement: the CLI
#: calls it with the module's supplied option values when the manifest's
#: declared checks refuse them, and it returns the module's operator
#: remediation text, or ``None`` to accept the shared hint (Module
#: Conventions rule 37).
_OPTION_VALIDATION_GUIDANCE_HOOK = "option_validation_guidance"


def module_option_guidance(
    module_name: str, options: Mapping[str, Any] | None
) -> str | None:
    """Return the module adapter's remediation text for refused options.

    The CLI reaches module-specific behaviour through this one generic
    adapter hook (Module Conventions rule 37): the adapter module optionally
    defines ``option_validation_guidance(options)``.  ``None`` — a module
    whose adapter defines no hook, an unreachable adapter, or values the hook
    cannot resolve — defers to the shared hint.
    """
    adapter = module_adapter_module(module_name)
    if adapter is None:
        return None
    hook = getattr(adapter, _OPTION_VALIDATION_GUIDANCE_HOOK, None)
    if not callable(hook):
        return None
    try:
        guidance = hook(options or {})
    except ConfigValidationError:
        # The hook is called exactly with values the checks refused, which can
        # include a retired key its resolver refuses in turn; the option
        # refusal owns the abort, so guidance degrades to the shared hint.
        return None
    return str(guidance) if guidance else None


def echo_module_option_abort_hint(
    module_name: str, options: Mapping[str, Any] | None
) -> None:
    """Print the remediation hint for a module's refused option values.

    A module adapter's generic guidance, when present, replaces the shared
    hint: the module owns what its operator must do next.
    """
    guidance = module_option_guidance(module_name, options)
    if guidance is not None:
        click.echo(f"\n💡 {guidance}", err=True)
        return
    click.echo(
        f"\n💡 Re-run 'quickscale plan --reconfigure --configure-modules' or "
        f"edit quickscale.yml to correct the {module_name} option values.",
        err=True,
    )


def _confirm_apply(
    ctx: Any,
    *,
    no_docker: bool,
    verbose_docker: bool,
    non_interactive: bool = False,
) -> bool:
    """Collect confirmation choices without mutating the project."""
    show_docker_output = verbose_docker
    if (
        not no_docker
        and ctx.qs_config.docker.start
        and ctx.qs_config.docker.build
        and not verbose_docker
    ):
        show_docker_output = _interaction.confirm(
            "\n🐳 Show Docker build output? (useful for debugging build issues)",
            default=False,
            non_interactive=non_interactive,
        )

    _interaction.confirm_or_cancel(
        "\n❓ Proceed with apply?",
        default=True,
        non_interactive=non_interactive,
    )
    return show_docker_output


def _verify_resolved_root_after_lock(ctx: Any, *, record_proof: bool = False) -> None:
    """Re-prove the beside-config root resolution under the project lock.

    The locked paths call this before admission, cleanup, normalization or
    publication writes: the prepared output directory must still be the
    directory preparation resolved (same device and inode), and
    re-resolving the selected configuration must still name it.  Contexts
    without a captured identity tuple carry no proof obligation and skip
    the recheck; production contexts always carry one.

    A proof recorded at the post-render boundary (``record_proof``) is
    preserved through apply-owned evidence moves such as the force-swap
    backup: later calls still verify the directory identity against the
    captured inode, but do not mistake the backup's own move of the sole
    identity record for an external root change.
    """
    from quickscale_cli.commands import _generation_files, _generation_target

    captured = getattr(ctx, "output_path_identity", None)
    if not isinstance(captured, tuple) or len(captured) != 2:
        return
    if captured != (0, 0):
        try:
            current_identity = _generation_files._directory_identity(ctx.output_path)
        except OSError:
            current_identity = None
        if current_identity != captured:
            raise click.ClickException(
                "The apply target changed while apply waited for the lock: "
                f"{ctx.output_path}. Re-run 'quickscale apply'."
            )
    proved_root = getattr(ctx, "proved_root_path", None)
    if isinstance(proved_root, Path) and _generation_target._same_path(
        proved_root, ctx.output_path
    ):
        return
    slug = getattr(
        getattr(getattr(ctx, "qs_config", None), "project", None), "slug", None
    )
    if not isinstance(slug, str) or not slug:
        return
    config_path = getattr(ctx, "config_path", None)
    if not isinstance(config_path, Path):
        return
    resolved = _generation_target._determine_output_path(config_path, slug)
    if resolved != ctx.output_path:
        raise click.ClickException(
            "The selected configuration's project root changed while apply "
            f"waited for the lock: {config_path} now resolves to "
            f"{resolved}, not {ctx.output_path}. Re-run 'quickscale apply'."
        )
    if record_proof:
        try:
            ctx.proved_root_path = resolved
        except AttributeError, TypeError:
            pass
