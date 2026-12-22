"""Bounded provenance repair for no-op apply runs.

Implementation detail of :mod:`quickscale_cli.commands._context`; split out so
the context-preparation module stays within the repository's file-size limit.
"""

from __future__ import annotations

from datetime import datetime

import click

from quickscale_cli.commands._types import ApplyContext

import quickscale_cli.commands._config as _config
import quickscale_cli.utils.module_provenance as _module_provenance
import quickscale_core.config as _config_2
import quickscale_core.manifest.loader as _loader
import quickscale_core.schema.delta as _delta
import quickscale_core.schema.state_schema as _state_schema


def _provenance_repair_might_be_needed(ctx: ApplyContext) -> bool:
    """Check whether any installed module has a missing commit_sha.

    This is a cheap pre-lock probe used to decide whether the no-op gate
    should defer to the locked provenance-repair path instead of aborting
    immediately.  It does NOT perform the repair or write state.
    """
    if ctx.existing_state is None:
        return False
    if ctx.delta.has_changes:
        return False
    return any(
        module_state.commit_sha is None
        for module_state in ctx.existing_state.modules.values()
    )


def _attempt_provenance_repair_if_needed(
    ctx: ApplyContext, *, defer_save: bool = False
) -> None:
    """Phase 3: Attempt bounded provenance repair for no-op scenarios.

    When delta.has_changes is False but some installed modules have missing
    commit_sha, recover the ref from the newest local
    ``git-subtree-split``/``git-subtree-dir`` pair for that module.  A mutable
    branch tip is never consulted.  If a module has no local witness, warn and
    preserve no-op behavior.  A successful repair writes authoritative state
    once.

    .. note::
       This function writes to ``.quickscale/state.yml`` and MUST only be
       called while the advisory lock is held (see :func:`_execute_apply_steps`).
    """
    if ctx.existing_state is None:
        return

    # Only attempt repair when this would otherwise be a no-op
    if ctx.delta.has_changes:
        return

    # Check if any installed modules have missing commit_sha
    modules_needing_repair = [
        module_name
        for module_name, module_state in ctx.existing_state.modules.items()
        if module_state.commit_sha is None
    ]

    if not modules_needing_repair:
        return

    click.echo(
        "\n🔧 Attempting provenance repair for modules with missing commit_sha..."
    )

    repaired_any = False
    repair_timestamp = datetime.now().isoformat()
    for module_name in modules_needing_repair:
        module_state = ctx.existing_state.modules[module_name]
        local_sha, refusal = _module_provenance.find_local_module_ref(
            ctx.output_path, module_name
        )
        if local_sha is None:
            click.secho(
                f"⚠️  Cannot repair {module_name}: {refusal}",
                fg="yellow",
            )
            continue

        try:
            manifest = _loader.get_manifest_for_module(ctx.output_path, module_name)
            repaired_version = module_state.version
            if manifest is not None:
                normalized_version = _config_2.normalize_installed_version(
                    manifest.version
                )
                if normalized_version is not None:
                    repaired_version = normalized_version
            # Commit the complete repair only after every lookup succeeds.
            # An incomplete embedded module must not leave partially repaired
            # state that can later be persisted.
            module_state.commit_sha = local_sha
            module_state.embedded_at = repair_timestamp
            module_state.version = repaired_version
            repaired_any = True
            click.secho(
                f"✅ Repaired {module_name}: {local_sha[:8]} (local subtree evidence)",
                fg="green",
            )
        except Exception as e:
            click.secho(
                f"⚠️  Could not repair {module_name}: {e}",
                fg="yellow",
            )

    if repaired_any:
        # The desired YAML must still be the snapshot this invocation began
        # with before the repair's state write; a lookup-time edit refuses
        # without touching applied state.
        _config._verify_desired_config_unchanged(ctx)
        if defer_save:
            # A confirming adoption-only run flushes the repair only
            # after its mint gate passes, so a refusal on that gate
            # leaves applied state byte-identical.
            ctx._deferred_provenance_repair = True  # type: ignore[attr-defined]
            return
        # Write authoritative state once with repaired commit_sha
        # Do NOT create recovery file — this is a best-effort repair
        try:
            state_manager = _state_schema.StateManager(ctx.output_path)
            state_manager.save(ctx.existing_state)
            click.secho(
                "✅ Updated .quickscale/state.yml with repaired provenance",
                fg="green",
            )
            # Refresh the delta so the next check sees no changes
            ctx.delta = _delta.compute_delta(
                ctx.qs_config, ctx.existing_state, ctx.manifests
            )
        except Exception as e:
            click.secho(
                f"⚠️  Failed to save repaired state: {e}",
                fg="yellow",
            )
    else:
        click.secho(
            "⚠️  Provenance repair could not resolve any modules. "
            "State remains unchanged.",
            fg="yellow",
        )


def _flush_deferred_provenance_repair(ctx: ApplyContext) -> None:
    """Publish a deferred provenance repair once the mint gate passed."""
    if not getattr(ctx, "_deferred_provenance_repair", False):
        return
    ctx._deferred_provenance_repair = False  # type: ignore[attr-defined]
    if ctx.existing_state is None:
        return
    try:
        _state_schema.StateManager(ctx.output_path).save(ctx.existing_state)
        click.secho(
            "✅ Updated .quickscale/state.yml with repaired provenance",
            fg="green",
        )
    except Exception as e:
        click.secho(
            f"⚠️  Failed to save repaired state: {e}",
            fg="yellow",
        )
