"""Applied-state snapshots, recovery ledgers, and managed-file hashes.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`;
collaborators are resolved through the sibling modules that define
them (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import copy
import os
import stat
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import click
import yaml


from quickscale_cli.commands._module_shared import ModuleEmbedProvenance
from quickscale_core.schema.config_schema import (
    QuickScaleConfig,
)
from quickscale_core.schema.delta import ConfigDelta
from quickscale_core.schema.state_schema import (
    QuickScaleState,
)
from quickscale_core.apply import (
    LedgerManager,
)
from quickscale_core.contracts.adoption_verification import merged_contract_version
from quickscale_core.manifest import load_project_contract_vintage
from quickscale_core.project_state import (
    VersionDriftWarning,
)

# AF6 Phase 2 — core step bodies
from quickscale_core.apply.steps.types import StepOutcome
from quickscale_cli.commands._types import _APPLY_RECOVERY_FILENAME

import quickscale_cli.utils._railway_cli as _railway_cli
import quickscale_cli.utils._railway_project as _railway_project
import quickscale_cli.utils.module_checkpoints as _module_checkpoints
import quickscale_core.project_state_manager as _project_state_manager
import quickscale_core.project_state_drift as _project_state_drift
import quickscale_core.apply.steps.types as _types
import quickscale_core.apply.steps as _steps
import quickscale_cli.commands._apply_evidence as _apply_evidence
import quickscale_cli.commands._config as _config
import quickscale_core.apply as _apply
import quickscale_core.project_state_hashes as _project_state_hashes
import quickscale_core.schema.state_schema as _state_schema
import quickscale_core.config as _config_2
import quickscale_core.manifest.loader as _loader
import quickscale_core.contracts.module_options as _module_options
import quickscale_core as _quickscale_core
from quickscale_cli.commands._contract_vintage_support import (
    active_adoption_step_ids,
)
from quickscale_cli.commands._contract_vintage_tokens import (
    adoption_version_keys,
    union_recorded_tokens,
)


def _resolve_managed_wiring_paths(
    qs_config: QuickScaleConfig,
    project_path: Path,
) -> list[str]:
    """Return the managed file paths that apply should track.

    Paths are repo-relative (forward slashes) so they match the keys
    written by :func:`compute_file_hashes`. The returned list always
    includes the default managed wiring files, the managed project files
    outside the package, and every file a module wrote under
    ``<package>/quickscale_managed/`` — that directory is regenerated
    wholesale, so a local edit is drift, not an unmanaged extra.
    """
    return _project_state_hashes.resolve_managed_file_paths(
        qs_config.project.package, project_path
    )


def _warn_version_drift_for_apply(
    project_path: Path,
    qs_config: QuickScaleConfig,
) -> list[VersionDriftWarning]:
    """Surface module version drift between state and legacy config.

    Called near the start of apply so users can see drift before any
    mutation. Drift between state and config is non-fatal.  The legacy
    ``config.yml`` is a compatibility input only; apply does not rewrite it,
    so the warnings exist to let operations and status surface the gap until
    the legacy file is retired.
    """
    state_manager = _project_state_manager.ProjectStateManager(project_path)
    try:
        state = state_manager.load_state()
        config = state_manager.load_config()
    except (_state_schema.StateError, _config_2.ConfigError) as error:
        click.secho(
            f"⚠️  Could not read managed state files for drift check: {error}",
            fg="yellow",
        )
        return []

    drift = _project_state_drift.check_version_drift(state, config)
    if not drift:
        return []

    del qs_config
    click.secho(
        "\n⚠️  Module version drift between .quickscale/state.yml and "
        ".quickscale/config.yml:",
        fg="yellow",
        bold=True,
    )
    for warning in drift:
        click.echo(f"  • {warning.message}")
    click.echo(
        "\n💡 .quickscale/config.yml is a legacy compatibility input and is not "
        "rewritten by apply. The drift is informational and not fatal; remove "
        "the legacy file once consolidated state is authoritative.",
    )
    return drift


def _capture_managed_file_hashes_after_apply(
    project_path: Path,
    qs_config: QuickScaleConfig,
    state: QuickScaleState,
) -> StepOutcome:
    """Thin wrapper delegating to core step body (AF6 Phase 2).

    Returns the :class:`StepOutcome` from the core step body.
    This is a fail-hard step — `quickscale apply` will abort
    when the outcome carries ``success=False``.
    """

    def _resolve_paths() -> list[str]:
        return _resolve_managed_wiring_paths(qs_config, project_path)

    def _compute_hashes(path: Path, paths: list[str]) -> dict[str, str]:
        return _project_state_hashes.compute_file_hashes(path, paths)

    def _record_hash(path_str: str, digest: str) -> None:
        prior = state.managed_files.get(path_str)
        if prior is not None and prior.hash == digest:
            # Unchanged content: keep the prior record (and its timestamp)
            # so a repeat capture over unchanged wiring is byte-identical.
            return
        state.managed_files[path_str] = _state_schema.ManagedFileRecord(
            path=path_str, hash=digest
        )

    def _reporter(message: str, *, ok: bool = True) -> None:
        if ok:
            click.echo(message)
        else:
            click.secho(message, fg="yellow")

    step_ctx = _types.StepContext(
        output_path=project_path,
        qs_config=qs_config,
        reporter=_reporter,
    )
    outcome = _steps.step_capture_hashes(
        step_ctx,
        compute_file_hashes_fn=_compute_hashes,
        resolve_managed_wiring_paths_fn=_resolve_paths,
        record_hash_fn=_record_hash,
    )
    if outcome.success:
        # The wiring step regenerated ``quickscale_managed/`` before this
        # capture, so a record whose file is gone belongs to an output this
        # project no longer carries; keep it out of drift detection.
        _project_state_hashes.prune_stale_managed_output_records(
            state.managed_files, project_path, qs_config.project.package
        )
        _project_state_hashes.prune_retired_managed_records(state.managed_files)
        _project_state_hashes.record_managed_region_hashes(
            state.managed_regions, project_path
        )
    return outcome


def _populate_consolidated_tracking_from_legacy(
    project_path: Path,
    state: QuickScaleState,
) -> None:
    """Merge consolidated tracking fields from legacy config.yml into state.

    After ``embed_module`` runs, the legacy ``config.yml`` carries
    ``prefix``, ``branch``, and ``installed_at`` for each embedded module.
    This helper reads those values and populates the corresponding
    :class:`ModuleState` fields so that ``state.yml`` is self-contained
    after apply.  Modules already carrying consolidated tracking are
    left untouched.

    F12.2: fail-closed — ``ConfigError`` / ``OSError`` propagate instead
    of being silently swallowed.  ``load_config`` returns a default empty
    config when the file does not exist, so this is a no-op for
    config-only / non-consolidated projects.
    """
    from quickscale_core.config import load_config as _load_legacy_config

    # load_config returns an empty default ModuleConfig when the file does
    # not exist, so a missing config.yml is a safe no-op.  Malformed or
    # unreadable legacy config propagates as ConfigError / OSError
    # (fail-close per F12.2).
    legacy_config = _load_legacy_config(project_path)

    for module_name, module_info in legacy_config.modules.items():
        module_state = state.modules.get(module_name)
        if module_state is None:
            continue
        if module_state.prefix is None:
            module_state.prefix = module_info.prefix
        if module_state.branch is None:
            module_state.branch = module_info.branch
        if module_state.installed_at is None:
            module_state.installed_at = module_info.installed_at


def _fresh_adoption_tokens(
    embedded_modules: list[str], project_contract: str
) -> list[str]:
    """Return release-keyed adoption tokens for a fresh project ledger."""
    declaration = load_project_contract_vintage()
    return adoption_version_keys(
        active_adoption_step_ids(embedded_modules, project_contract),
        declaration.steps,
        [(entry.module or "", entry) for entry in declaration.module_vintages],
    )


def _build_project_state_snapshot(
    output_path: Path,
    qs_config: QuickScaleConfig,
    existing_state: QuickScaleState | None,
    embedded_modules: list[str],
    delta: ConfigDelta,
    *,
    provenance_payloads: dict[str, ModuleEmbedProvenance] | None = None,
    verified_commit_shas: dict[str, str] | None = None,
    preserve_existing_options: bool = False,
) -> QuickScaleState:
    """Build the state snapshot used for success or retry recovery.

    *verified_commit_shas* supplies refs proved from local checkpoint evidence
    for a module a retry carried instead of re-adding; a provenance payload
    still takes precedence because it records the same resolved ref.

    With *preserve_existing_options* (the partial-embed failure save), modules
    that already have applied state keep their previous options and the
    desired mutable delta is not applied: wiring has not run, so advancing
    options would make the next delta report convergence over values the
    project never received.  A newly verified embed has no previous options:
    its immutable options are embed-time facts recorded with the verified
    reference, while its mutable options stay absent until wiring succeeds,
    so the retry delta computes them as a mutable change — neither a false
    convergence nor an immutable-change refusal.  A verified embed that omits
    mutable options from desired configuration records no option delta for
    them; a later apply reaches its wiring only when another change carries
    the run past the delta gate, the pre-existing delta-driven limit this
    mode leaves unchanged.
    """
    timestamp = datetime.now().isoformat()

    if existing_state is None:
        new_state = _state_schema.QuickScaleState(
            version="1",
            project=_state_schema.ProjectState(
                slug=qs_config.project.slug,
                package=qs_config.project.package,
                theme=qs_config.project.theme,
                project_contract=_quickscale_core.__version__,
                contract_version=_quickscale_core.__version__,
                # A fresh generation carries the current templates, so it has
                # adopted every active declared step; retired pre-floor
                # steps are not stamped on a fresh ledger.
                adopted_contract_steps=_fresh_adoption_tokens(
                    embedded_modules, _quickscale_core.__version__
                ),
                created_at=timestamp,
                last_applied=timestamp,
            ),
            modules={},
        )
    else:
        new_state = copy.deepcopy(existing_state)
        new_state.project.last_applied = timestamp
        _apply_evidence.stamp_first_install_adoptions(
            new_state,
            existing_state,
            embedded_modules,
            qs_config,
            verified_commit_shas,
            output_path,
        )
        # project_contract records generation-vintage evidence.
        # Fresh states set it from the current version (above).
        # Existing states preserve whatever they already have — legacy
        # projects written before that field existed keep None (unknown
        # vintage) so a later adoption check can distinguish "already on
        # this contract" from "unknown — needs manual adoption review".

    for module_name in embedded_modules:
        if module_name not in qs_config.modules:
            continue

        existing_module_state = new_state.modules.get(module_name)
        # Phase 2: populate commit_sha from the provenance payload when
        # available.  The provenance source_ref is the exact commit SHA
        # resolved once during apply embed (Phase 1 seam).
        provenance = (provenance_payloads or {}).get(module_name)
        commit_sha: str | None = None
        if provenance is not None:
            commit_sha = provenance.source_ref
        elif verified_commit_shas:
            commit_sha = verified_commit_shas.get(module_name)
        if commit_sha is None and existing_module_state is not None:
            commit_sha = existing_module_state.commit_sha
        if preserve_existing_options and existing_module_state is not None:
            recorded_options = copy.deepcopy(existing_module_state.options)
        elif preserve_existing_options:
            # Brand-new verified embed: record only the immutable
            # (embed-time) options alongside the verified reference.
            # Mutable options have no previous applied value and wiring
            # has not run, so they stay absent for the retry delta to
            # compute as a mutable change.
            sanitized_options = _module_options.sanitize_module_options(
                module_name,
                qs_config.modules[module_name].options,
            )
            embedded_manifest = _loader.get_manifest_for_module(
                output_path, module_name
            )
            if embedded_manifest is None:
                recorded_options = sanitized_options
            else:
                recorded_options = {
                    option_name: option_value
                    for option_name, option_value in sanitized_options.items()
                    if not embedded_manifest.is_option_mutable(option_name)
                }
        else:
            recorded_options = _module_options.sanitize_module_options(
                module_name,
                qs_config.modules[module_name].options,
            )
        new_state.modules[module_name] = _state_schema.ModuleState(
            name=module_name,
            version=existing_module_state.version if existing_module_state else None,
            commit_sha=commit_sha,
            embedded_at=(
                existing_module_state.embedded_at
                if existing_module_state is not None
                else timestamp
            ),
            options=recorded_options,
        )

    if not preserve_existing_options:
        _config._update_module_config_in_state(new_state, qs_config, delta)

    for module_name, module_state in new_state.modules.items():
        manifest = _loader.get_manifest_for_module(output_path, module_name)
        if manifest is None:
            continue

        normalized_version = _config_2.normalize_installed_version(manifest.version)
        if normalized_version is not None:
            module_state.version = normalized_version

    # Populate consolidated module-tracking fields (prefix, branch,
    # installed_at) from the legacy config.yml that embed_module wrote
    # during this apply pass.  This ensures state.yml is self-contained
    # after apply so that fresh push/update/status work from state alone.
    _populate_consolidated_tracking_from_legacy(output_path, new_state)

    return new_state


def _get_apply_recovery_manager(project_path: Path) -> LedgerManager:
    """Return a LedgerManager bound to the recovery ledger file."""
    return _apply.LedgerManager(project_path)


def _load_apply_recovery_ledger(project_path: Path) -> _apply.RecoveryLedger | None:
    """Load the pending apply recovery ledger.

    The ledger carries the resume checkpoint and diagnostic progress only;
    applied state comes from ``.quickscale/state.yml``.  Returns ``None`` when
    the file does not exist.  Malformed content raises
    :class:`~quickscale_core.apply.LedgerError`, which propagates as a
    ``StateError`` to existing callers.
    """
    return _get_apply_recovery_manager(project_path).load()


def _refresh_regeneration_snapshot(ctx: Any) -> None:
    """Re-read state and recovery presence under the apply lock.

    The pre-lock guard cannot see a state file or recovery record another
    process created while apply waited for the lock.  Refresh both before
    deciding whether regeneration may replace the target, and refuse a record
    that exists but cannot be read rather than treating it as absent.

    Raises:
        click.ClickException: When state or the recovery ledger exists but
            cannot be read.
    """
    try:
        loaded_state = _project_state_manager.ProjectStateManager(
            ctx.output_path
        ).load_state()
    except _state_schema.StateError as error:
        raise click.ClickException(
            f"Failed to load .quickscale/state.yml: {error}. Fix or restore "
            "it and re-run 'quickscale apply'."
        ) from error
    try:
        recovery_ledger = _load_apply_recovery_ledger(ctx.output_path)
    except (_apply.LedgerError, OSError, UnicodeError) as error:
        raise click.ClickException(
            f"Failed to load .quickscale/{_APPLY_RECOVERY_FILENAME}: {error}. "
            "Fix or clear the recovery ledger and re-run 'quickscale apply'."
        ) from error
    had_pending = getattr(ctx, "has_pending_post_embed_recovery", False) is True
    if (
        had_pending
        and recovery_ledger is None
        and loaded_state is None
        and getattr(ctx, "discard_recovery", False) is not True
    ):
        # The pre-lock context saw a recovery record.  If that record vanished
        # before the lock and no authoritative state.yml is available under
        # the lock, the preflight state came only from the ledger; continuing
        # would resume from a snapshot that no longer exists.  A concurrent
        # completion that wrote state.yml before clearing the ledger is valid.
        raise click.ClickException(
            "The apply recovery ledger .quickscale/"
            f"{_APPLY_RECOVERY_FILENAME} disappeared while apply waited for "
            "the lock, and no authoritative .quickscale/state.yml exists. "
            "Restore the ledger and re-run 'quickscale apply'."
        )
    if loaded_state is not None:
        ctx.existing_state = loaded_state
    ctx.has_pending_post_embed_recovery = recovery_ledger is not None
    ctx.first_provision_retry = None
    if (
        loaded_state is None
        and recovery_ledger is not None
        and recovery_ledger.intent is not None
        and isinstance(getattr(ctx, "qs_config", None), QuickScaleConfig)
        and isinstance(getattr(ctx, "output_path", None), Path)
    ):
        # Re-prove the admission under the project lock: the preflight ran
        # before the lock, and the module prefixes must still be the ones it
        # classified before generation can be skipped.
        ctx.first_provision_retry = _module_checkpoints.verify_first_provision_embeds(
            ctx.output_path, list(ctx.qs_config.modules)
        )


def _load_legacy_ledger_state(project_path: Path) -> QuickScaleState | None:
    """Read a legacy ledger's embedded applied-state section, if present.

    New ledgers carry no state.  This compatibility read exists once to
    migrate an apply that was interrupted by a previous release into
    ``state.yml``; the snapshot is never written back to the ledger.

    Raises:
        LedgerError: When the ledger path is unreadable or not a regular file
            (the compatibility reader must not block on a special file).
    """
    mgr = _get_apply_recovery_manager(project_path)
    try:
        mode = mgr.ledger_file.lstat().st_mode
    except FileNotFoundError:
        return None
    except OSError as error:
        raise _apply.LedgerError(
            f"Failed to inspect legacy apply recovery ledger {mgr.ledger_file}: {error}"
        ) from error
    if not stat.S_ISREG(mode):
        raise _apply.LedgerError(
            f"The apply recovery ledger {mgr.ledger_file} is not a regular "
            "file. Fix or clear it before running 'quickscale apply'."
        )
    # Open non-blocking so a path swapped after the lstat cannot hang the
    # reader, then validate the opened file and parse that one read.  Handing
    # the path back to StateManager.load would reopen it.
    try:
        descriptor = os.open(
            mgr.ledger_file,
            os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW,
        )
    except OSError as error:
        # The lstat already observed a present record, so a failed open
        # (including a swapped symlink or a vanished path) is a refusal.
        raise _apply.LedgerError(
            f"Failed to read legacy apply recovery ledger {mgr.ledger_file}: {error}"
        ) from error
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise _apply.LedgerError(
                f"The apply recovery ledger {mgr.ledger_file} changed to a "
                "non-regular file. Fix or clear it before running "
                "'quickscale apply'."
            )
        with os.fdopen(descriptor, "r", encoding="utf-8") as handle:
            descriptor = -1
            raw = yaml.safe_load(handle)
    except _apply.LedgerError:
        raise
    except (OSError, UnicodeError) as error:
        raise _apply.LedgerError(
            f"Failed to read legacy apply recovery ledger {mgr.ledger_file}: {error}"
        ) from error
    except yaml.YAMLError:
        return None
    finally:
        if descriptor != -1:
            os.close(descriptor)

    if not isinstance(raw, dict) or "project" not in raw:
        return None
    try:
        return _state_schema.parse_state_document(raw)
    except Exception as error:
        # The direct parser bypasses StateManager.load's translation; keep
        # the same typed boundary and name the record for the operator.
        raise _apply.LedgerError(
            f"Failed to load legacy apply recovery ledger {mgr.ledger_file}: {error}"
        ) from error


def _merge_legacy_recovery_state(
    existing_state: QuickScaleState | None,
    legacy_state: QuickScaleState | None,
    *,
    project_path: Path | None = None,
) -> QuickScaleState | None:
    """Overlay a legacy ledger snapshot onto authoritative state once.

    Only legacy ledgers reach this path.  The merged state is materialized
    into ``state.yml`` under the lock, after which the ledger is a pointer.
    A module whose directory no longer exists is not resurrected from the
    legacy snapshot (for example after ``quickscale remove``).
    """
    if legacy_state is None:
        return existing_state

    legacy_state = copy.deepcopy(legacy_state)
    if project_path is not None:
        legacy_state.modules = {
            module_name: module_state
            for module_name, module_state in legacy_state.modules.items()
            if (project_path / "modules" / module_name).is_dir()
        }

    if existing_state is None:
        return legacy_state

    merged_state = copy.deepcopy(existing_state)
    merged_state.project.last_applied = legacy_state.project.last_applied
    for module_name, module_state in legacy_state.modules.items():
        merged_state.modules[module_name] = copy.deepcopy(module_state)

    # Keep the newer record per path: an interrupted legacy run may have
    # captured hashes after the last state.yml write, while a remove/apply may
    # have refreshed records after the legacy snapshot.
    for path, record in legacy_state.managed_files.items():
        current = merged_state.managed_files.get(path)
        if current is None or record.applied_at >= current.applied_at:
            merged_state.managed_files[path] = copy.deepcopy(record)
    for key, region_record in legacy_state.managed_regions.items():
        current_region = merged_state.managed_regions.get(key)
        if (
            current_region is None
            or region_record.applied_at >= current_region.applied_at
        ):
            merged_state.managed_regions[key] = copy.deepcopy(region_record)
    legacy_tokens = list(legacy_state.project.adopted_contract_steps or ())
    if legacy_tokens:
        merged_state.project.adopted_contract_steps = union_recorded_tokens(
            list(merged_state.project.adopted_contract_steps or ()), legacy_tokens
        )
    if legacy_state.project.contract_version is not None:
        merged_state.project.contract_version = merged_contract_version(
            merged_state.project.contract_version, legacy_state.project.contract_version
        )
    return merged_state


def _bind_apply_intent(
    output_path: Path,
    intent: _apply.ApplyIntentRecord,
    *,
    first_provision: bool = False,
    railway_deploy_submitted_at: str | None = None,
    railway_deploy_tracking_format: int = 1,
    operation_token: str | None = None,
    confirm_contract_adoption: bool | None = None,
    acknowledge_contract_vintage: bool | None = None,
) -> bool:
    """Write a fresh recovery ledger bound to *intent*.

    Called before step 1 so a crash at any later boundary keeps the completed
    prefix bound to the desired inputs and execution choices that produced it.
    The ledger carries no resume checkpoint or progress; a stop immediately
    after this write re-runs the workflow from the first step under the same
    intent.  *first_provision* records that this run started without
    authoritative state, so a later resume keeps the first-start volume guard
    even after the post-embed snapshot writes ``state.yml``.  The optional
    Railway deploy marker fields carry an unresolved ambiguous submission
    across a ``--discard-recovery`` rebind, so discarding the resume pointer
    never erases the evidence a retry must reconcile before submitting again.
    The contract-adoption flags record the bound invocation's
    ``--confirm-contract-adoption`` / ``--acknowledge-contract-vintage``
    choices beside the intent (never inside its digest), so a staged
    recovery retry must retain a recorded flag instead of silently
    resuming as a plain run.
    """
    try:
        mgr = _get_apply_recovery_manager(output_path)
        mgr.save(
            _apply.RecoveryLedger(
                git_index_checkpoint="pending",
                intent=intent,
                first_provision=first_provision,
                railway_deploy_submitted_at=railway_deploy_submitted_at,
                railway_deploy_tracking_format=railway_deploy_tracking_format,
                operation_token=operation_token,
                confirm_contract_adoption=confirm_contract_adoption,
                acknowledge_contract_vintage=acknowledge_contract_vintage,
            )
        )
        return True
    except (_apply.LedgerError, OSError) as e:
        click.secho(f"❌ Failed to record the apply intent: {e}", fg="red", err=True)
        return False
    except Exception as e:
        click.secho(f"❌ Failed to record the apply intent: {e}", fg="red", err=True)
        return False


def _save_apply_recovery_state(
    output_path: Path,
    *,
    checkpoint_tree_id: str,
) -> bool:
    """Persist the resume pointer for a failed apply.

    The *checkpoint_tree_id* is the exact git tree id captured at the post-embed
    checkpoint so the recovery ledger records the authoritative index state
    rather than a later tree re-captured at save time.  It is **required** —
    the F12.1e contract fails hard when the checkpoint reference is unavailable.

    The ledger never carries applied state; ``state.yml`` is the single owner.
    Existing resume-checkpoint, step-progress and apply-intent metadata are
    carried forward so a recovery rewrite does not discard where execution
    stopped or the desired configuration it was applying.
    """
    try:
        mgr = _get_apply_recovery_manager(output_path)

        # Carry forward the on-disk pointer/progress so AF5 metadata is
        # preserved across recovery rewrites.
        normalized_tree_id = checkpoint_tree_id or "pending"
        ledger = replace(
            mgr.load() or _apply.RecoveryLedger(git_index_checkpoint="pending"),
            git_index_checkpoint=normalized_tree_id,
        )
        mgr.save(ledger)
        click.secho(
            f"✅ Apply recovery saved to .quickscale/{_APPLY_RECOVERY_FILENAME}",
            fg="green",
        )
        return True
    except (_apply.LedgerError, OSError) as e:
        click.secho(
            f"❌ Failed to save apply recovery state: {e}",
            fg="red",
            err=True,
        )
        return False
    except Exception as e:
        click.secho(
            f"❌ Failed to save apply recovery state: {e}",
            fg="red",
            err=True,
        )
        return False


def _mark_apply_in_progress(
    output_path: Path,
    *,
    checkpoint_tree_id: str,
    resume_step_id: str,
) -> bool:
    """Write a durable unfinished-apply marker before advancing state.yml.

    The marker is the ordinary recovery ledger, pointing at the step whose
    snapshot is about to be saved.  It ensures a crash between the state save
    and the first checkpoint cannot make the next apply look like a no-op.
    """
    try:
        mgr = _get_apply_recovery_manager(output_path)
        normalized_tree_id = checkpoint_tree_id or "pending"
        ledger = replace(
            mgr.load() or _apply.RecoveryLedger(git_index_checkpoint="pending"),
            resume_checkpoint=_apply.ResumeCheckpoint(
                resume_step_id=resume_step_id,
                checkpoint_tree_id=normalized_tree_id,
            ),
            git_index_checkpoint=normalized_tree_id,
        )
        mgr.save(ledger)
        return True
    except (_apply.LedgerError, OSError) as e:
        click.secho(
            f"❌ Failed to mark apply in progress: {e}",
            fg="red",
            err=True,
        )
        return False
    except Exception as e:
        click.secho(
            f"❌ Failed to mark apply in progress: {e}",
            fg="red",
            err=True,
        )
        return False


def _persist_state_snapshot(output_path: Path, state: QuickScaleState) -> bool:
    """Write the live applied-state snapshot to ``state.yml``.

    Apply calls this at every checkpoint that changes applied state (the
    post-embed snapshot and the managed-file hash capture) so an interrupted
    run always leaves the authoritative store current.  The write is quiet on
    success; finalization keeps its own success message.
    """
    try:
        _state_schema.StateManager(output_path).save(state)
        return True
    except Exception as e:
        click.secho(f"❌ Failed to save state: {e}", fg="red", err=True)
        return False


def _clear_apply_recovery_state(output_path: Path) -> None:
    """Remove any stale post-embed recovery snapshot."""
    mgr = _get_apply_recovery_manager(output_path)
    if not mgr.ledger_file.exists():
        return

    try:
        mgr.ledger_file.unlink()
    except OSError as e:
        click.secho(f"⚠️  Failed to clear apply recovery state: {e}", fg="yellow")


def _legacy_railway_evidence_retains(output_path: Path) -> bool:
    """Return whether pre-tracking submission ambiguity must retain the ledger.

    A legacy marker retains it, as before.  Without a marker, the live
    provider state at *output_path* decides: linked or unknown retains it,
    because neither proves the earlier CLI never submitted, while a
    confirmed-unlinked state releases it.  An IaC project was never
    submitted by apply, so its provider state retains nothing.
    """
    if _railway_project.has_railway_link_marker(output_path):
        return True
    if _railway_project.has_railway_iac_file(output_path):
        return False
    return (
        _railway_cli.get_railway_link_state(output_path)
        is not _railway_cli.RailwayLinkState.UNLINKED
    )


def _finish_partial_embed_recovery(output_path: Path, config: QuickScaleConfig) -> None:
    """Clear a failed embed's cursor only if first provisioning is not pending.

    An unresolved Railway ambiguity retains the ledger: a recorded
    submission timestamp, or a pre-tracking (format 0) ledger on a
    Railway-linked project, whose missing timestamp cannot prove the
    earlier CLI never submitted.  Clearing either would erase the evidence
    a later retry needs to refuse a second step-14 submission.
    """
    # Like the intent binder, this distinguishes real applies from loose mocks.
    ledger = (
        _load_apply_recovery_ledger(output_path)
        if isinstance(config, QuickScaleConfig)
        else None
    )
    if ledger is not None and (
        ledger.railway_deploy_submitted_at is not None
        or (
            ledger.railway_deploy_tracking_format < 1
            and _legacy_railway_evidence_retains(output_path)
        )
    ):
        return
    if ledger is None or ledger.first_provision is False:
        _clear_apply_recovery_state(output_path)


def _save_project_state(
    output_path: Path,
    qs_config: QuickScaleConfig,
    existing_state: QuickScaleState | None,
    embedded_modules: list[str],
    delta: ConfigDelta,
    *,
    state_snapshot: QuickScaleState | None = None,
    provenance_payloads: dict[str, ModuleEmbedProvenance] | None = None,
    verified_commit_shas: dict[str, str] | None = None,
    preserve_existing_options: bool = False,
) -> bool:
    """Save project state to .quickscale/state.yml.

    F12.2: helper-level fail-open (catches all exceptions, returns
    ``False``).  This is a deliberate pattern so that callers can decide
    the correct recovery action.  All direct callers handle the ``False``
    return by persisting recovery state and/or aborting with a clear
    message — the effective behavior is fail-closed.
    """
    try:
        state_manager = _state_schema.StateManager(output_path)
        new_state = state_snapshot or _build_project_state_snapshot(
            output_path,
            qs_config,
            existing_state,
            embedded_modules,
            delta,
            provenance_payloads=provenance_payloads,
            verified_commit_shas=verified_commit_shas,
            preserve_existing_options=preserve_existing_options,
        )

        state_manager.save(new_state)
        click.secho("✅ State saved to .quickscale/state.yml", fg="green")
        return True
    except Exception as e:
        click.secho(f"❌ Failed to save state: {e}", fg="red", err=True)
        return False
