"""Apply admission evidence derived from local checkpoint state."""

from __future__ import annotations

from pathlib import Path

import quickscale_cli.utils.module_checkpoints as _module_checkpoints
from quickscale_cli.commands._types import ApplyContext
from quickscale_core.apply import RecoveryLedger
from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_core.schema.state_schema import QuickScaleState


def first_provision_retry_evidence(
    output_path: object,
    qs_config: object,
    state: QuickScaleState | None,
    ledger: RecoveryLedger | None,
) -> _module_checkpoints.FirstProvisionVerification | None:
    """Return local evidence admitting a retry whose authoritative state is missing.

    Generation and its initial commit precede the intent binding, so a
    pending ledger with an intent plus completed module prefixes proves the
    target was already produced.  The verification is recomputed under the
    project lock before anything skips regeneration.
    """
    if state is not None or ledger is None or ledger.intent is None:
        return None
    if not isinstance(qs_config, QuickScaleConfig) or not isinstance(output_path, Path):
        return None
    return _module_checkpoints.verify_first_provision_embeds(
        output_path, list(qs_config.modules)
    )


def scheduled_embed_evidence(ctx: ApplyContext) -> tuple[dict[str, str], bool]:
    """Return an existing project's scheduled carries and prefix presence.

    The intent gate refuses a changed-intent discard while any scheduled
    module prefix exists: a completed prefix would be carried with its old
    ref, and an ambiguous one must settle before the recovery pointer is
    replaced.  Loose doubles have no real path or delta, so they yield no
    evidence.
    """
    output_path = getattr(ctx, "output_path", None)
    if not isinstance(output_path, Path):
        return {}, False
    delta = getattr(ctx, "delta", None)
    modules = getattr(delta, "modules_to_add", None)
    if not isinstance(modules, list):
        modules = []
    carries: dict[str, str] = {}
    has_prefixes = False
    for module_name in modules:
        state = _module_checkpoints.classify_embed_checkpoint(output_path, module_name)
        if state.status is not _module_checkpoints.EmbedCheckpointStatus.ABSENT:
            has_prefixes = True
        if (
            state.status is _module_checkpoints.EmbedCheckpointStatus.COMPLETED
            and state.commit_sha is not None
        ):
            carries[module_name] = state.commit_sha

    # A prefix left by the interrupted operation but omitted from the retry's
    # desired configuration is still unresolved evidence: rebinding recovery
    # around it would strand it and make restoring the original intent fail.
    existing = getattr(ctx, "existing_state", None)
    known = set(existing.modules) if isinstance(existing, QuickScaleState) else set()
    tracked = _module_checkpoints.tracked_module_names(output_path)
    if tracked is None:
        return carries, True
    if any(module_name not in known for module_name in tracked):
        has_prefixes = True
    modules_dir = output_path / "modules"
    if modules_dir.is_dir():
        try:
            entries = list(modules_dir.iterdir())
        except OSError:
            return carries, True
        if any(
            not entry.name.startswith(".")
            and entry.is_dir()
            and entry.name not in known
            for entry in entries
        ):
            has_prefixes = True
    return carries, has_prefixes
