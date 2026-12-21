"""Apply admission evidence derived from local checkpoint state."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

import quickscale_cli.utils.module_checkpoints as _module_checkpoints
from quickscale_cli.commands._contract_vintage_support import (
    load_shipped_contract_manifests,
)
from quickscale_cli.commands._contract_vintage_tokens import (
    module_vintage_version_key,
)
from quickscale_cli.commands._types import ApplyContext
from quickscale_cli.utils.module_provenance import _run_git
from quickscale_core.apply import LedgerManager, RecoveryLedger
from quickscale_core.manifest.schema import ModuleManifest
from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_core.schema.state_schema import QuickScaleState, StateManager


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


def _known_embed_modules(ctx: ApplyContext, output_path: Path) -> set[str]:
    """Return membership known to applied state and its pending legacy publication."""
    # A prefix left by the interrupted operation but omitted from the retry's
    # desired configuration is still unresolved evidence: rebinding recovery
    # around it would strand it and make restoring the original intent fail.
    # Read-through-only modules are unresolved too: the raw persisted state
    # (not the merged view) names what applied state actually recorded.
    existing = getattr(ctx, "existing_state", None)
    try:
        raw_state = StateManager(output_path).load()
    except Exception:  # noqa: S112 - fall back to the merged view below
        raw_state = None
    if raw_state is not None:
        known = set(raw_state.modules)
        if isinstance(
            getattr(ctx, "pending_legacy_snapshot", None), QuickScaleState
        ) and isinstance(existing, QuickScaleState):
            # Publication of the merged legacy snapshot is deferred
            # until admission passes; modules it records are known
            # exactly as if already published, while prefixes recorded
            # in neither raw nor merged state stay unresolved.
            known |= set(existing.modules)
    else:
        known = (
            set(existing.modules) if isinstance(existing, QuickScaleState) else set()
        )
    return known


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

    known = _known_embed_modules(ctx, output_path)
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


def _pending_operation_token(output_path: Path) -> str | None:
    """Return the pending ledger's operation token, or None when absent."""
    try:
        ledger = LedgerManager(output_path).load()
    except Exception:  # noqa: S112 - unreadable ledger grants no exemption
        return None
    if ledger is None:
        return None
    return ledger.operation_token


def _checkpoint_operation_token(output_path: Path, commit_sha: str) -> str | None:
    result = _run_git(output_path, ["show", "-s", "--format=%b", commit_sha])
    if result.returncode != 0:
        return None
    for line in result.stdout.decode("utf-8", errors="replace").splitlines():
        if line.startswith("QuickScale-Operation:"):
            return line.split(":", 1)[1].strip() or None
    return None


def token_verified_modules(
    output_path: Path,
    module_names: Iterable[str],
) -> set[str]:
    """Return modules whose completed checkpoint carries the pending token.

    The pending ledger's operation token is the admitted operation's
    identity; a checkpoint trailer minted by any other operation (same
    intent or not) does not match it.
    """
    token = _pending_operation_token(output_path)
    if token is None:
        return set()
    verified: set[str] = set()
    for module_name in set(module_names):
        if not (output_path / "modules" / module_name).is_dir():
            continue
        checkpoint = _module_checkpoints.classify_embed_checkpoint(
            output_path, module_name
        )
        if checkpoint.status is not _module_checkpoints.EmbedCheckpointStatus.COMPLETED:
            continue
        if checkpoint.checkpoint_commit_sha is None:
            continue
        trailer = _checkpoint_operation_token(
            output_path, checkpoint.checkpoint_commit_sha
        )
        if trailer == token:
            verified.add(module_name)
    return verified


def verified_first_install_modules(
    output_path: Path,
    present: Iterable[str],
    raw_module_names: Iterable[str],
    module_names: Iterable[str],
) -> set[str]:
    """Return read-through-only modules this operation's embed installed.

    A module the raw persisted state lacks but legacy read-through
    supplies counts as a first install only when its completed local
    ``Add module`` checkpoint carries the pending operation's token
    trailer: that durable trailer binds the embed to the specific
    operation instance across every later ledger rewrite, unlike the
    intent digest (identical across separate operations with identical
    inputs), the ledger mtime (rewritten at the snapshot marker), or a
    merely intact historical checkpoint.  The checkpoint proof itself
    is the same evidence embed scheduling trusts to carry a module.
    """
    present_set = set(present)
    raw_set = set(raw_module_names)
    return {
        module_name
        for module_name in token_verified_modules(output_path, module_names)
        if module_name in present_set and module_name not in raw_set
    }


def capture_first_install_modules(ctx: ApplyContext) -> frozenset[str]:
    """Stamp verified first-install tokens onto the in-memory state once.

    Called under the apply lock before provenance repair or any other
    authoritative write can consolidate legacy read-through state: the
    raw persisted state still names which modules this operation
    embedded.  Stamping the in-memory adopted list makes every later
    write in this invocation (repair, snapshot, finalize) carry the token.
    """
    existing = getattr(ctx, "existing_state", None)
    output_path = getattr(ctx, "output_path", None)
    config_modules = getattr(getattr(ctx, "qs_config", None), "modules", None)
    if (
        not isinstance(existing, QuickScaleState)
        or not isinstance(output_path, Path)
        or not isinstance(config_modules, dict)
        or getattr(ctx, "has_pending_post_embed_recovery", False) is not True
    ):
        return frozenset()
    try:
        raw_state = StateManager(output_path).load()
    except Exception:  # noqa: S112 - unreadable raw state grants no exemption
        return frozenset()
    raw_modules = set(raw_state.modules) if raw_state is not None else set()
    verified = verified_first_install_modules(
        output_path,
        set(existing.modules),
        raw_modules,
        list(config_modules),
    )
    if not verified:
        return frozenset()
    adopted = list(existing.project.adopted_contract_steps or ())
    for token in first_install_adoption_step_ids(
        existing, verified, verified_first_installs=verified
    ):
        if token not in adopted:
            adopted.append(token)
    existing.project.adopted_contract_steps = adopted
    return frozenset(verified)


def first_install_adoption_step_ids(
    state: QuickScaleState,
    module_names: Iterable[str],
    manifests: Mapping[str, ModuleManifest] | None = None,
    *,
    verified_first_installs: Iterable[str] | None = None,
) -> list[str]:
    """Return release-keyed vintage tokens for first-install modules.

    Absent from *state*, plus *verified_first_installs* (see
    ``verified_first_install_modules``).  A first install carries
    current code, so its token records at install.
    """
    absent = sorted(
        (set(module_names) - set(state.modules)) | set(verified_first_installs or ())
    )
    if not absent:
        return []
    shipped = (
        manifests if manifests is not None else load_shipped_contract_manifests(absent)
    )
    tokens: list[str] = []
    for module_name in absent:
        manifest = shipped.get(module_name)
        vintage = manifest.contract_vintage if manifest is not None else None
        if vintage is not None and vintage.id:
            token = module_vintage_version_key(module_name, vintage)
            if token and token not in tokens:
                tokens.append(token)
    return tokens


def stamp_first_install_adoptions(
    new_state: QuickScaleState,
    existing_state: QuickScaleState,
    embedded_modules: list[str],
    qs_config: QuickScaleConfig,
    verified_commit_shas: dict[str, str] | None,
    output_path: Path,
) -> None:
    """Record first-install contract adoptions on an existing-state snapshot.

    A first embedded module records its vintage version key at install; an
    already-installed module is never stamped by this snapshot.
    Verified interrupted first installs were already stamped onto
    the in-memory state at locked admission (see
    ``capture_first_install_modules``), so the caller's deepcopy carries
    them into every write this invocation makes.  Modules this run
    actually embedded stamp directly; modules merely carried from
    checkpoint evidence stamp only when their checkpoint carries this
    operation's token (a historical carry from another operation is not
    this operation's first install).
    """
    embedded_candidates = [
        name for name in embedded_modules if name in qs_config.modules
    ]
    carried = set(verified_commit_shas or {})
    stamp_candidates = [name for name in embedded_candidates if name not in carried]
    if carried & set(embedded_candidates):
        stamp_candidates += sorted(
            token_verified_modules(output_path, carried & set(embedded_candidates))
        )
    stamp_ids = first_install_adoption_step_ids(
        existing_state,
        stamp_candidates,
    )
    if stamp_ids:
        adopted = list(new_state.project.adopted_contract_steps or ())
        for step_id in stamp_ids:
            if step_id not in adopted:
                adopted.append(step_id)
        new_state.project.adopted_contract_steps = adopted
