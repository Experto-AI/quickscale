"""Apply managed-wiring regeneration and its step context.

Implementation detail of :mod:`quickscale_cli.commands._context`; split out so
the context-preparation module stays within the repository's file-size limit.
"""

from __future__ import annotations

import os
import traceback
from pathlib import Path
from typing import Any

import click

from quickscale_cli.commands._types import ApplyContext
from quickscale_core.apply.steps.types import StepContext

import quickscale_core.apply.steps as _steps
import quickscale_cli.utils.module_wiring_manager as _module_wiring_manager


def _unrecorded_embedded_modules(
    output_path: Path,
    effective_modules: list[str],
) -> list[str]:
    """Return module directories the effective set does not record.

    The project's discovery semantics report every present module directory as
    observed evidence; only an absent directory is a legitimate subset.  A
    directory the recorded set does not know about therefore refuses wiring
    regeneration instead of being silently dropped while its tree survives.
    """
    modules_dir = output_path / "modules"
    if not modules_dir.is_dir():
        return []
    recorded = set(effective_modules)
    return sorted(
        path.name
        for path in modules_dir.iterdir()
        if path.is_dir() and not path.name.startswith(".") and path.name not in recorded
    )


def _refuse_unrecorded_embedded_modules(
    ctx: ApplyContext,
    effective_modules: list[str],
) -> bool:
    """Report and refuse an applied set that contradicts embedded evidence."""
    output_path = getattr(ctx, "output_path", None)
    if not isinstance(output_path, Path):
        return False
    unrecorded = _unrecorded_embedded_modules(output_path, effective_modules)
    if not unrecorded:
        return False
    click.secho(
        "\n❌ Managed wiring regeneration failed: .quickscale/state.yml "
        "does not record embedded module(s): "
        + ", ".join(unrecorded)
        + ". Restore the applied state or remove the unrecorded module "
        "directory before apply rewrites wiring.",
        fg="red",
        err=True,
    )
    return True


def _regenerate_managed_wiring_for_apply(
    ctx: ApplyContext,
    effective_modules: list[str],
) -> bool:
    """Thin wrapper delegating to the core step body.

    ``effective_modules`` is the applied module set the project owns after this
    run's embedding decision: the modules recorded in applied state plus any
    module embedded now.  Wiring is derived from that set, never from the
    desired configuration, so a desired-only module that embedding skipped
    (``--no-modules``) stays out of the generated outputs and remains pending.
    Embedded evidence the recorded set does not account for refuses the
    regeneration instead of letting it erase that module's wiring.
    """
    if _refuse_unrecorded_embedded_modules(ctx, effective_modules):
        return False

    def _wiring_fn(
        output_path: Path,
        module_names: list[str],
        qs_config: Any,
        existing_state: Any | None,
        delta: Any | None,
    ) -> tuple[bool, str]:
        try:
            del delta
            selected = sorted(dict.fromkeys(module_names))
            options = {
                module_name: dict(module_config.options or {})
                for module_name, module_config in qs_config.modules.items()
                if module_name in selected
            }
            # The recorded package selects the wiring target when state
            # exists; the desired package is used only for fresh provision.
            # The apply delta gate refuses a desired/recorded disagreement
            # before this runs, so the two agree on every existing project.
            recorded_package = getattr(
                getattr(existing_state, "project", None), "package", None
            )
            project_package = (
                recorded_package
                if isinstance(recorded_package, str) and recorded_package
                else qs_config.project.package
            )
            return _module_wiring_manager.regenerate_managed_wiring(
                output_path,
                module_names=selected,
                option_overrides=options,
                project_package=project_package,
            )
        except Exception as exc:
            # Reducing the exception to str(exc) discards the traceback, which
            # is why installed-context failures like a managed-wiring NameError
            # have stayed undiagnosable across cycles. Surface the full
            # traceback to stderr when QS_DEBUG is set so the actual raising
            # frame can be captured; default behavior (and the returned
            # message) is unchanged.
            if os.environ.get("QS_DEBUG"):
                click.echo(traceback.format_exc(), err=True)
            return False, str(exc)

    step_ctx = _build_step_context(ctx, embedded_modules=effective_modules)
    outcome = _steps.step_regenerate_wiring(
        step_ctx,
        embedded_modules=effective_modules,
        regenerate_wiring_fn=_wiring_fn,
    )

    if outcome.success:
        if step_ctx.reporter:
            step_ctx.reporter("Managed module wiring regenerated", ok=True)
        return True

    click.secho(
        f"❌ Managed wiring regeneration failed: {outcome.message}", fg="red", err=True
    )
    return False


def _build_step_context(
    ctx: ApplyContext,
    *,
    state_snapshot: Any = None,
    embedded_modules: list[str] | None = None,
    no_docker: bool = False,
    verbose_docker: bool = False,
) -> StepContext:
    """Build a core-safe :class:`StepContext` from the CLI-level :class:`ApplyContext`."""
    return StepContext(
        output_path=ctx.output_path,
        qs_config=ctx.qs_config,
        existing_state=getattr(ctx, "existing_state", None),
        state_snapshot=state_snapshot,
        manifests=getattr(ctx, "manifests", {}),
        delta=getattr(ctx, "delta", None),
        embedded_modules=embedded_modules or [],
        no_docker=no_docker,
        verbose_docker=verbose_docker,
    )


__all__ = [
    "_build_step_context",
    "_regenerate_managed_wiring_for_apply",
]
