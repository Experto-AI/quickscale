"""Shared apply-command types, constants, and pre-embed path predicates.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`;
collaborators are resolved through the sibling modules that define
them (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any


from quickscale_cli.commands._module_shared import ModuleEmbedProvenance
from quickscale_cli.utils._railway_api import RailwayLink
from quickscale_cli.utils._railway_cli import RailwayLinkState
from quickscale_cli.utils.module_checkpoints import FirstProvisionVerification
from quickscale_core.schema.config_schema import (
    QuickScaleConfig,
)
from quickscale_core.schema.delta import ConfigDelta
from quickscale_core.schema.state_schema import (
    QuickScaleState,
    StateManager,
)
from quickscale_core.manifest import ModuleManifest

# AF6 Phase 2 — core step bodies

import quickscale_core.apply as _apply


@dataclass
class ApplyContext:
    """Context object for the apply command execution."""

    config_path: Path
    qs_config: QuickScaleConfig
    output_path: Path
    state_manager: StateManager
    existing_state: QuickScaleState | None
    manifests: dict[str, ModuleManifest]
    delta: ConfigDelta
    has_pending_post_embed_recovery: bool = False
    had_existing_state: bool = False
    confirm_contract_adoption: bool = False
    acknowledge_contract_vintage: bool = False
    discard_recovery: bool = False
    original_config_text: str | None = None
    original_config_identity: tuple[int, int] | None = None
    # Captured before the operator confirmation: an absent or publishable-empty
    # destination keeps that publication mode under the later project lock.
    expected_publishable_empty: bool = False
    # Root identity captured at preparation: (st_dev, st_ino) for an existing
    # output directory, (0, 0) when it was absent, None in contexts built
    # outside _prepare_apply_context.  The under-lock refresh re-proves the
    # beside-config resolution and this identity before any write.
    output_path_identity: tuple[int, int] | None = None
    # Root proved at the post-render publication boundary.  Later proofs
    # preserve it through apply-owned evidence moves (the force-swap
    # backup) while still verifying the captured directory identity.
    proved_root_path: Path | None = None
    # The apply lock acquired during publication of a fresh target.  The step
    # runner adopts this one acquisition instead of taking a second lock, so
    # publication, Git initialization and every step share one ownership scope.
    late_apply_lock: Any = None
    first_provision: bool | None = None
    docker_namespace: str | None = None
    # Local evidence that admits a first-provision retry whose state.yml is
    # missing: the pending ledger carries an intent and every present module
    # prefix is a completed embed.  Recomputed under the project lock.
    first_provision_retry: FirstProvisionVerification | None = None
    # Completed embeds this run will carry into state without re-adding:
    # the verified first-provision map, or an existing project's scheduled
    # modules classified under the lock.  None means not computed yet.
    scheduled_embed_carries: dict[str, str] | None = None
    # Whether a generated stateless scaffold or any scheduled module prefix
    # exists.  A changed-intent discard must not replace the recovery pointer
    # while this evidence would otherwise be reused or refused.
    scheduled_embed_has_prefixes: bool = False
    # Verified first installs captured under the lock before any state
    # write consolidates legacy read-through state.
    first_install_modules: frozenset[str] = frozenset()
    apply_operation_token: str | None = None
    # Whether the bound intent requests a Railway deploy, decided from the
    # live provider link state at the output path when the intent is built.
    # ``None`` means no intent gate ran in this context (loose callers); the
    # step-14 adapter then decides from a fresh provider read alone.
    railway_deploy_requested: bool | None = None
    # The provider link state read while binding this invocation's intent,
    # reused by the second intent build in the same invocation so both gates
    # decide from one read; step 14 always re-reads the provider state.
    railway_link_state: RailwayLinkState | None = None
    # The proved Railway project/environment/service this invocation's
    # intent is bound to, set when the intent gate proves a linked target;
    # step 14 re-proves and compares before submitting with those selectors.
    railway_deploy_target: RailwayLink | None = None
    # Set by the locked apply sequence so the finalize step leaves the
    # flag-bearing recovery ledger in place until adoption recording is
    # durable; an interruption in between stays a resumable retry.
    defer_recovery_clear: bool = False
    # Set by the finalize step when it honored a deferred clear, so the
    # locked sequence clears only a ledger finalization actually deferred.
    recovery_clear_deferred: bool = False
    # Legacy ledger snapshot merged during the under-lock refresh whose
    # publication into state.yml is deferred until admission passes, so
    # a refusal leaves the authoritative bytes untouched.
    pending_legacy_snapshot: QuickScaleState | None = None
    # Set by the refresh wrapper when legacy publication is deferred
    # until locked admission passes (see pending_legacy_snapshot).
    defer_legacy_publish: bool = False


@dataclass
class EmbedModulesResult:
    """Result for module embedding step."""

    success: bool
    embedded_modules: list[str]
    failed_module: str | None = None
    provenance_payloads: dict[str, ModuleEmbedProvenance] | None = None
    # Split refs proved completed by local checkpoint evidence on this run.
    # A retry carries these into state.yml without re-adding the module.
    verified_commit_shas: dict[str, str] | None = None
    commit_failure: bool = False
    failure_message: str | None = None


@dataclass(frozen=True)
class _GitIndexTreeSnapshot:
    """Captured git index tree used to restore apply-owned staging."""

    tree_id: str


_UNSAFE_GITIGNORE_LEADING_CHARACTERS = frozenset({"!", "#"})


_UNSAFE_GITIGNORE_GLOB_CHARACTERS = frozenset({"*", "?", "["})


_APPLY_RECOVERY_FILENAME = "apply-recovery.yml"


_APPLY_RECOVERY_STEM = PurePosixPath(_APPLY_RECOVERY_FILENAME).stem


_AF5_DESTRUCTIVE_CONFIRM_BYPASS: bool = False


_PRE_EMBED_AUTHORITATIVE_GIT_PATHS = (
    "quickscale.yml",
    ".quickscale/state.yml",
    ".quickscale/config.yml",
)


_FAILED_STEP = {
    step.step_id: step.failed_step_label
    for step in _apply.APPLY_STEPS
    if step.failed_step_label is not None
}


def _is_pre_embed_authoritative_path(path: str) -> bool:
    """Return whether a path belongs to authoritative QuickScale config state."""
    return path in _PRE_EMBED_AUTHORITATIVE_GIT_PATHS


def _is_transient_apply_recovery_path(path: str) -> bool:
    """Return whether a path is a transient apply-recovery artifact."""
    relative_path = PurePosixPath(path)
    return relative_path.parent == PurePosixPath(
        ".quickscale"
    ) and relative_path.name.startswith(_APPLY_RECOVERY_STEM)


def _is_pre_embed_allowed_dirty_path(path: str) -> bool:
    """Return whether a dirty path is apply-owned and safe to ignore or checkpoint."""
    return _is_pre_embed_authoritative_path(path) or _is_transient_apply_recovery_path(
        path
    )


def _get_pre_embed_checkpoint_paths(paths: list[str]) -> list[str]:
    """Return authoritative paths that belong in the synthetic pre-embed commit."""
    path_set = set(paths)
    return [path for path in _PRE_EMBED_AUTHORITATIVE_GIT_PATHS if path in path_set]


def _get_module_checkpoint_paths(module_name: str) -> list[str]:
    """Return the owned paths for one module's embed checkpoint commit.

    The set is the authoritative QuickScale files plus that module's subtree.
    Transient apply-recovery files and every unrelated staged edit stay out of
    the commit, so a recovery ledger that existed before the embed cannot enter
    project history.
    """
    return [*_PRE_EMBED_AUTHORITATIVE_GIT_PATHS, f"modules/{module_name}"]
