"""Pre-effect apply-intent binding and resume refusal (SA347b).

The recovery ledger records *where* an interrupted apply stopped.  This module
owns the *what*: the canonical intent gate that binds a fresh invocation before
its first effect and refuses to reuse progress recorded for a different
desired configuration or execution choice.

Design invariants
-----------------
* **One gate.**  :func:`enforce_apply_intent` runs once per apply, under the
  advisory lock, after the post-lock context refresh and split-ref expansion,
  and before module embedding, provenance repair, step skipping, or
  finalization.
* **Bind before effect.**  A fresh invocation with work to do writes its
  canonical intent to ``.quickscale/apply-recovery.yml`` before step 1, so a
  crash at any later boundary keeps the completed prefix bound to those
  inputs.
* **Fail closed.**  A changed digest, a legacy ledger without an identity, or
  an unreadable/downgraded intent refuses the run before any step effect.
* **No automatic reset.**  The explicit ``--discard-recovery`` path replaces
  the recovery pointer with one bound to the current invocation and runs a
  fresh apply from step 1; it never rolls back local or remote effects.
* **Applied state stays owned by ``state.yml``.**  This module writes recovery
  metadata only.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import NoReturn

import click

import quickscale_cli.commands._state as _state
import quickscale_core.apply as _apply
from quickscale_cli.commands._types import ApplyContext
from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.schema.config_schema import (
    ConfigValidationError,
    QuickScaleConfig,
)

#: Value for the required ``git_index_checkpoint`` field before the post-embed
#: boundary captures a real tree id.  The ledger schema only requires a
#: non-empty string, and the next checkpoint replaces it.
_BOUND_INTENT_CHECKPOINT = "pending"


def enforce_apply_intent(
    ctx: ApplyContext,
    *,
    no_modules: bool,
    no_docker: bool,
    split_ref_overrides: Mapping[str, str] | None,
) -> None:
    """Bind the current invocation's intent or refuse an incompatible resume.

    A ledger without an intent is a pre-SA347 cursor and cannot be verified;
    a ledger with a different digest recorded a different desired
    configuration or execution choice.  Both refuse before any effect unless
    the operator explicitly discards the recovery.

    A missing ledger with pending work binds the current intent immediately;
    a missing ledger with no pending work leaves no recovery artifact behind
    for the normal no-op gate to strand.

    Args:
        ctx: The apply context carrying the desired config, rendered project
            path, loaded manifests, delta and recovery flags.
        no_modules: Whether ``--no-modules`` disables module embedding.
        no_docker: Whether ``--no-docker`` disables Docker handling.
        split_ref_overrides: The resolved per-module embed references.

    Raises:
        click.Abort: If the intent cannot be built, the recorded intent does
            not match, a legacy ledger carries no identity, or the recovery
            pointer cannot be written.
    """
    intent = _build_invocation_intent(
        ctx,
        no_modules=no_modules,
        no_docker=no_docker,
        split_ref_overrides=split_ref_overrides,
    )
    if intent is None:
        # Loose test doubles and non-apply callers do not carry a real desired
        # config; production always supplies one before this gate runs.
        return

    try:
        ledger = _state._load_apply_recovery_ledger(ctx.output_path)
    except _apply.LedgerError as error:
        _abort(
            "Failed to load .quickscale/apply-recovery.yml",
            f"{error}. Fix or clear the recovery ledger before applying.",
        )

    if ledger is None:
        if _delta_has_changes(ctx):
            _bind_fresh_intent(ctx, intent)
        return

    match = _apply.classify_intent(ledger.intent, intent)
    if match is _apply.IntentMatch.SAME and not _discards_recovery(ctx):
        return

    if _discards_recovery(ctx):
        _discard_and_rebind(ctx, intent)
        return

    _refuse(match)


def _build_invocation_intent(
    ctx: ApplyContext,
    *,
    no_modules: bool,
    no_docker: bool,
    split_ref_overrides: Mapping[str, str] | None,
) -> _apply.ApplyIntent | None:
    """Return the current invocation's canonical intent, or ``None``.

    ``None`` means the context does not carry the real desired-state and
    rendered-path objects a production apply supplies (loose test doubles).
    """
    if not _carries_real_apply_inputs(ctx):
        return None

    config = ctx.qs_config
    output_path = ctx.output_path
    manifests = ctx.manifests if isinstance(ctx.manifests, Mapping) else None

    try:
        return _apply.build_apply_intent(
            config,
            manifests=manifests,
            modules_enabled=not no_modules,
            docker_enabled=not no_docker,
            split_refs=dict(split_ref_overrides or {}),
            deploy_requested=(output_path / ".railway").is_dir(),
        )
    except (
        _apply.ApplyIntentError,
        ConfigValidationError,
        ManifestError,
    ) as error:
        _abort(
            "Cannot prepare the apply intent",
            f"{error}. No apply step ran; fix the configuration or module "
            "manifest and re-run 'quickscale apply'.",
        )


def _carries_real_apply_inputs(ctx: ApplyContext) -> bool:
    """Return whether the context carries the production desired inputs.

    Loose test doubles pass arbitrary objects through the apply entry point;
    the gate must not try to canonicalize them.  A production context always
    carries the validated config and a ``Path``.
    """
    return isinstance(ctx.qs_config, QuickScaleConfig) and isinstance(
        ctx.output_path, Path
    )


def _delta_has_changes(ctx: ApplyContext) -> bool:
    """Return whether the refreshed delta has work to apply."""
    return ctx.delta.has_changes is True


def _discards_recovery(ctx: ApplyContext) -> bool:
    """Return whether the operator passed ``--discard-recovery``."""
    return ctx.discard_recovery is True


def _bind_fresh_intent(ctx: ApplyContext, intent: _apply.ApplyIntent) -> None:
    """Write a fresh recovery ledger bound to *intent* before step 1.

    The write is atomic and replaces any prior pointer.  It carries no resume
    checkpoint or progress: if the process stops immediately afterwards, the
    next run starts from step 1 under the same intent.
    """
    if not _state._bind_apply_intent(ctx.output_path, intent.to_record()):
        _abort(
            "Failed to record the apply intent",
            "QuickScale could not write .quickscale/apply-recovery.yml. "
            "No apply step ran; fix the project path or permissions and re-run "
            "'quickscale apply'.",
        )


def _discard_and_rebind(ctx: ApplyContext, intent: _apply.ApplyIntent) -> None:
    """Replace the recovery pointer and force a fresh apply from step 1.

    Replacing the file drops any resume checkpoint and progress.  Nothing in
    the project is rolled back: the operator explicitly chose a full
    re-verification over reusing uncertain completed work.
    """
    _bind_fresh_intent(ctx, intent)
    click.secho(
        "\n⚠️  Discarding the recorded apply recovery; running a fresh apply "
        "from the first step. No local or remote effect is rolled back.",
        fg="yellow",
    )
    # A fresh ledger has no checkpoint, so this flag makes the resumed path
    # start at step 1 and keeps the no-op gate from skipping the re-verification.
    ctx.has_pending_post_embed_recovery = True


def _refuse(match: _apply.IntentMatch) -> None:
    """Print the recovery guidance for a changed or unidentified intent."""
    if match is _apply.IntentMatch.LEGACY:
        _abort(
            "Cannot resume this apply: the recovery record does not identify "
            "the configuration it was applying.",
            "QuickScale cannot verify that the completed steps belong to the "
            "current desired configuration or invocation options. If this is "
            "the configuration the interrupted run used, start a checked fresh "
            "plan: review the project, then run 'quickscale apply "
            "--discard-recovery'. That removes only the recovery pointer and "
            "rolls back no local or remote effect. Otherwise restore the "
            "original quickscale.yml content and invocation options first.",
        )

    _abort(
        "Cannot resume this apply: the current configuration or invocation "
        "options differ from the interrupted run.",
        "The recovery ledger records completed steps for a different desired "
        "configuration or execution choice; reusing that progress would skip "
        "work the current configuration needs. Choose one: restore the "
        "original quickscale.yml content and invocation options and re-run "
        "'quickscale apply'; or review the project and run 'quickscale apply "
        "--discard-recovery' to remove only the recovery pointer and start a "
        "checked fresh plan. No local or remote effect is rolled back.",
    )


def _abort(title: str, detail: str) -> NoReturn:
    """Print a fail-closed recovery refusal and abort the command."""
    click.secho(f"\n❌ {title}", fg="red", bold=True, err=True)
    click.echo(f"{detail}", err=True)
    raise click.Abort()


__all__ = ["enforce_apply_intent"]
