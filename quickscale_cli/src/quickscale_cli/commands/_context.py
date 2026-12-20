"""Apply context preparation, refresh, and provenance repair.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`;
collaborators are resolved through the sibling modules that define
them (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from collections.abc import Mapping
from typing import Any

import click


from quickscale_core.manifest import ModuleManifest

# Core step bodies shared with the apply executor.
from quickscale_cli.commands._types import ApplyContext, _APPLY_RECOVERY_FILENAME

import quickscale_cli.commands._apply_intent as _apply_intent
import quickscale_cli.commands._apply_evidence as _apply_evidence
import quickscale_cli.commands._config as _config
import quickscale_cli.commands._generation as _generation
import quickscale_cli.commands._generation_files as _generation_files
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_core.project_state_manager as _project_state_manager
import quickscale_core.schema.state_schema as _state_schema
import quickscale_cli.commands._state as _state
import quickscale_core.schema.delta as _delta
import quickscale_cli.commands._types as _types
import quickscale_cli.commands.apply_support as _apply_support
import quickscale_core.utils.theme_validation as _theme_validation
import quickscale_cli.commands._contract_vintage_support as _contract_vintage_support
from quickscale_cli.commands.contract_vintage import (
    enforce_adoption_content,
    lock_absent_by_skip,
    record_automatic_contract_adoption,
    record_contract_adoption,
)
from quickscale_core.contracts.adoption_checks import (
    ContentCheckResult,
    recorded_package_proof_failures,
)
from quickscale_core.contracts.adoption_verification import (
    confirmed_content_failures,
    recorded_lockstep_failures,
)
import quickscale_core.advisory_lock as _advisory_lock
import quickscale_core.manifest.loader_errors as _loader_errors
import quickscale_core.manifest.loader as _loader
import quickscale_cli.utils.module_provenance as _module_provenance
import quickscale_core.project_state_hashes as _project_state_hashes
import quickscale_core.generator.kit_styles as _kit_styles
import quickscale_core.config as _config_2
from quickscale_cli.commands._context_contract import (
    _enforce_apply_contract_vintage_preflight as _enforce_apply_contract_vintage_preflight,
)
from quickscale_cli.commands._delta_gate import (
    _handle_delta_and_existing_state as _handle_delta_and_existing_state,
)

from quickscale_cli.commands._context_wiring import (
    _build_step_context as _build_step_context,
    _regenerate_managed_wiring_for_apply as _regenerate_managed_wiring_for_apply,
)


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


def _attempt_provenance_repair_if_needed(ctx: ApplyContext) -> None:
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


def _prepare_apply_context(config_path: Path) -> ApplyContext:
    """Prepare all context needed for apply execution.

    Returns:
        ApplyContext with all loaded and computed data
    """
    # Read and validate configuration without writing.  Existing targets
    # persist normalization only after admission; the pre-lock text is kept so
    # the locked write can detect a concurrent user edit.
    try:
        with config_path.open(encoding="utf-8", newline="") as handle:
            desired_source = handle.read()
            desired_stat = os.fstat(handle.fileno())
    except OSError as error:
        click.secho(
            f"❌ Failed to read configuration: {error}",
            fg="red",
            err=True,
        )
        raise click.Abort() from error
    qs_config = _config._load_and_validate_config(
        config_path,
        write_normalized=False,
        source_text=desired_source,
    )

    # Determine output path
    output_path = _generation._determine_output_path(
        config_path, qs_config.project.slug
    )
    if output_path.exists():
        try:
            output_path_identity = _generation_files._directory_identity(output_path)
        except OSError:
            output_path_identity = None
    else:
        output_path_identity = (0, 0)

    # Load existing state if project exists.
    # Use ProjectStateManager.load_state() for read-through legacy
    # compatibility so that apply planning sees the same consolidated
    # state as the rest of M2 (CR-001).
    project_state_manager = _project_state_manager.ProjectStateManager(output_path)
    state_manager = _state_schema.StateManager(output_path)
    try:
        authoritative_state = (
            project_state_manager.load_state() if output_path.exists() else None
        )
    except _state_schema.StateError as error:
        click.secho(
            f"\n❌ Failed to load .quickscale/state.yml: {error}",
            fg="red",
            err=True,
        )
        raise click.Abort() from error

    try:
        recovery_ledger = (
            _state._load_apply_recovery_ledger(output_path)
            if output_path.exists()
            else None
        )
        legacy_state = (
            _state._load_legacy_ledger_state(output_path)
            if recovery_ledger is not None
            else None
        )
    except _state_schema.StateError as error:
        click.secho(
            f"\n❌ Failed to load .quickscale/{_APPLY_RECOVERY_FILENAME}: {error}",
            fg="red",
            err=True,
        )
        raise click.Abort() from error

    # state.yml is the single applied-state owner.  A legacy ledger's
    # embedded snapshot is read once for planning and materialized into
    # state.yml under the lock; the ledger itself stays a pointer.
    existing_state = _state._merge_legacy_recovery_state(
        authoritative_state, legacy_state, project_path=output_path
    )

    first_provision_retry = _apply_evidence.first_provision_retry_evidence(
        output_path, qs_config, existing_state, recovery_ledger
    )

    # Load manifests for modules (needed for config change detection)
    manifests: dict[str, ModuleManifest] = {}
    if existing_state and existing_state.modules:
        _config._abort_for_not_ready_modules(
            list(existing_state.modules.keys()),
            source=".quickscale/state.yml",
        )
        try:
            manifests = _config._load_module_manifests(
                output_path,
                list(existing_state.modules.keys()),
                strict=True,
            )
        except _loader_errors.ManifestError as error:
            _config._abort_for_manifest_error(error, command_name="apply")

    # Compute delta
    delta = _delta.compute_delta(qs_config, existing_state, manifests)

    publishable_empty = (
        not output_path.exists()
        or _generation._target_is_publishable_empty(output_path)
    )

    return _types.ApplyContext(
        config_path=config_path,
        qs_config=qs_config,
        output_path=output_path,
        state_manager=state_manager,
        existing_state=existing_state,
        manifests=manifests,
        delta=delta,
        has_pending_post_embed_recovery=recovery_ledger is not None,
        had_existing_state=authoritative_state is not None,
        first_provision=(
            recovery_ledger.first_provision if recovery_ledger is not None else None
        ),
        docker_namespace=(
            recovery_ledger.docker_namespace if recovery_ledger is not None else None
        ),
        first_provision_retry=first_provision_retry,
        original_config_text=desired_source,
        original_config_identity=(desired_stat.st_dev, desired_stat.st_ino),
        expected_publishable_empty=publishable_empty,
        output_path_identity=output_path_identity,
    )


def _context_had_existing_state(ctx: Any) -> bool:
    """Safely determine whether apply started from authoritative state."""
    value = getattr(ctx, "had_existing_state", False)
    if isinstance(value, bool):
        return value
    return getattr(ctx, "existing_state", None) is not None


def _context_confirms_contract_adoption(ctx: Any) -> bool:
    """Return the adoption flag only when it is a real bool.

    Loose test doubles expose arbitrary attributes as truthy mocks; the
    production context always carries a bool, so anything else means the
    operator did not confirm adoption.
    """
    value = getattr(ctx, "confirm_contract_adoption", False)
    return value if isinstance(value, bool) else False


def _context_acknowledges_contract_vintage(ctx: Any) -> bool:
    """Return the one-invocation acknowledgement flag only when it is a bool."""
    value = getattr(ctx, "acknowledge_contract_vintage", False)
    return value if isinstance(value, bool) else False


def _refresh_context_after_lock(ctx: ApplyContext) -> None:
    """Re-read authoritative state and recompute delta after lock acquisition.

    The pre-lock context loaded in :func:`_prepare_apply_context` may be
    stale if another concurrent apply finished between the initial read
    and lock acquisition.  Re-read state and recompute the delta so that
    the locked planning phase operates on fresh data.

    This is a no-op when the output path does not exist, has no
    authoritative state, or when the refresh would produce an inconsistent
    context (e.g. Mock objects in tests).
    """
    if (
        isinstance(ctx, _types.ApplyContext)
        and ctx.had_existing_state is True
        and not ctx.output_path.exists()
    ):
        raise click.ClickException(
            "The applied state .quickscale/state.yml disappeared while apply "
            "waited for the lock (the project directory is no longer present). "
            "Restore it and re-run 'quickscale apply'."
        )
    _generation._verify_resolved_root_after_lock(ctx)
    if not ctx.output_path.exists():
        return

    # Use ProjectStateManager.load_state() for read-through legacy
    # compatibility so the post-lock refresh sees the same consolidated
    # state as the rest of M2 (CR-001).
    project_state_manager = _project_state_manager.ProjectStateManager(ctx.output_path)
    try:
        authoritative_state = project_state_manager.load_state()
    except _state_schema.StateError as error:
        # A state file that became unreadable while apply waited for the lock
        # must refuse before any YAML write or intent binding; falling back to
        # the pre-lock snapshot would mutate from stale planning data.
        raise click.ClickException(
            f"Failed to load .quickscale/state.yml: {error}. Fix or restore "
            "it and re-run 'quickscale apply'."
        ) from error
    if (
        authoritative_state is None
        and isinstance(ctx, _types.ApplyContext)
        and ctx.had_existing_state is True
    ):
        raise click.ClickException(
            "The applied state .quickscale/state.yml disappeared while apply "
            "waited for the lock. Restore it and re-run 'quickscale apply'."
        )

    # F12.1d: malformed authoritative recovery ledger must fail hard rather
    # than being silently treated as absent.  LedgerError (subclass of
    # StateError) propagates; the CLI entry points translate it to a
    # path-specific refusal.
    recovery_ledger = _state._load_apply_recovery_ledger(ctx.output_path)
    legacy_state = (
        _state._load_legacy_ledger_state(ctx.output_path)
        if recovery_ledger is not None
        else None
    )

    # A legacy ledger's snapshot is migrated into state.yml once, under the
    # apply lock, so the ledger becomes a pointer from this point on.
    merged_state = _state._merge_legacy_recovery_state(
        authoritative_state, legacy_state, project_path=ctx.output_path
    )
    if merged_state is None:
        ctx.first_provision_retry = _apply_evidence.first_provision_retry_evidence(
            ctx.output_path, ctx.qs_config, None, recovery_ledger
        )
        if ctx.first_provision_retry is not None:
            ctx.scheduled_embed_carries = dict(ctx.first_provision_retry.module_shas)
            ctx.scheduled_embed_has_prefixes = True
        else:
            ctx.scheduled_embed_carries = {}
            ctx.scheduled_embed_has_prefixes = False
        return
    if legacy_state is not None:
        if not _state._persist_state_snapshot(ctx.output_path, merged_state):
            raise click.ClickException(
                "Unable to migrate a legacy apply recovery snapshot into "
                ".quickscale/state.yml. Remove .quickscale/"
                f"{_APPLY_RECOVERY_FILENAME} and re-run 'quickscale apply'."
            )
    authoritative_state = merged_state

    # Reload manifests for the refreshed authoritative state.  The ledger is
    # only a resume pointer; it never contributes applied state.
    manifests: dict[str, ModuleManifest] = {}
    if authoritative_state.modules:
        try:
            manifests = _config._load_module_manifests(
                ctx.output_path,
                list(authoritative_state.modules.keys()),
                strict=True,
            )
        except _loader_errors.ManifestError as error:
            _config._abort_for_manifest_error(error, command_name="apply")

    delta = _delta.compute_delta(ctx.qs_config, authoritative_state, manifests)

    ctx.existing_state = authoritative_state
    ctx.manifests = manifests
    ctx.delta = delta
    ctx.has_pending_post_embed_recovery = recovery_ledger is not None
    ctx.had_existing_state = True
    ctx.first_provision = (
        recovery_ledger.first_provision if recovery_ledger is not None else None
    )
    ctx.docker_namespace = (
        recovery_ledger.docker_namespace if recovery_ledger is not None else None
    )
    ctx.first_provision_retry = _apply_evidence.first_provision_retry_evidence(
        ctx.output_path, ctx.qs_config, authoritative_state, recovery_ledger
    )
    carries, has_prefixes = _apply_evidence.scheduled_embed_evidence(ctx)
    ctx.scheduled_embed_carries = carries
    ctx.scheduled_embed_has_prefixes = has_prefixes


def _refresh_context_after_lock_or_refuse(ctx: ApplyContext) -> None:
    """Refresh under the lock, translating a ledger failure to CLI refusal.

    A ledger that becomes malformed, unreadable or non-regular while apply
    waits for the lock refuses with its path instead of escaping as an
    uncaught ``StateError``.
    """
    try:
        _refresh_context_after_lock(ctx)
    except _state_schema.StateError as error:
        raise click.ClickException(
            f"Failed to load .quickscale/{_APPLY_RECOVERY_FILENAME}: {error} "
            "Fix or clear the recovery ledger and re-run 'quickscale apply'."
        ) from error


def _resolve_apply_preflight(config_path: Path) -> Path:
    """Validate themes before apply performs any operational mutation."""
    resolve_root = _apply_support._resolve_apply_raw_root(config_path)
    try:
        _theme_validation.validate_theme_preflight(
            resolve_root,
            config_path=config_path,
            defer_config_errors=True,
        )
    except _theme_validation.ThemeValidationError as exc:
        _apply_support._report_theme_preflight_error(exc)
        raise click.Abort() from exc
    return resolve_root


def _record_regenerated_wiring_hashes(ctx: ApplyContext) -> None:
    """Record the regenerated managed wiring's hashes in applied state.

    Loads through :class:`ProjectStateManager` so a pre-consolidation
    project's legacy module tracking and hash records are read-through
    imported and materialized rather than dropped when the consolidated
    sections are first written.  Without the hash records, ``quickscale
    status`` reports the adoption's own regeneration as managed-file drift.
    """
    state_manager = _project_state_manager.ProjectStateManager(ctx.output_path)
    state = state_manager.load_state()
    if state is None:
        return
    _project_state_hashes.record_managed_file_hashes(
        state.managed_files,
        ctx.output_path,
        state.project.package,
        managed_regions=state.managed_regions,
    )
    state_manager.save_state(state)


def _regenerate_and_record_adoption(
    ctx: ApplyContext,
    *,
    automatic: bool = False,
) -> bool:
    """Regenerate managed wiring, then record the adoption it applied.

    Adopting the current generation contract includes its managed wiring: an
    older ``settings/modules.py`` without the release's schema would leave
    every installed module refusing startup.  The regenerated files' and
    managed regions' hashes are recorded before the adoption so the project
    does not report QuickScale's own regeneration as drift.  Nothing is
    recorded when the regeneration fails, so a project can never acknowledge
    a contract it did not receive.  With *automatic*, every step the project
    proves is recorded with no flag (verified manual targets, informational
    steps, the mechanical classes the write applied, and pin-proven package
    steps); a deferred manual target that still fails after the write stops
    the plain run.  Without it, the confirmation records the same verified set
    and reports any failing target without recording it.
    """
    applied_modules = sorted(ctx.existing_state.modules) if ctx.existing_state else []
    if not _regenerate_managed_wiring_for_apply(ctx, applied_modules):
        click.secho(
            "\n❌ Contract adoption not recorded: managed wiring regeneration failed.",
            fg="red",
            err=True,
        )
        return False
    _record_regenerated_wiring_hashes(ctx)
    current_state = _project_state_manager.ProjectStateManager(
        ctx.output_path
    ).load_state()
    if automatic:
        record_automatic_contract_adoption(
            current_state,
            ctx.output_path,
            acknowledged=_context_acknowledges_contract_vintage(ctx),
        )
        # A plain run may defer a manual check to this write; if the write
        # could not satisfy it, stop before the destructive phase.  The
        # operator's one-invocation acknowledgement explicitly permits the
        # run, so it keeps the preflight's bypass.
        _enforce_post_write_adoption(ctx)
    else:
        # The confirmed adoption-only path records and reports success
        # without entering the staged runner, so the same hard recorded
        # policy applies here before anything is recorded.
        _enforce_recorded_adoption_content(ctx)
        record_contract_adoption(
            current_state,
            ctx.output_path,
            mechanical_classes=(
                _contract_vintage_support.applied_mechanical_step_classes(
                    ctx.output_path
                )
            ),
        )
    return True


def _enforce_adoption_content(ctx: Any) -> None:
    """Refuse a plain apply whose deferred manual checks still fail.

    Runs after the managed wiring and region sync and before the destructive
    and remote phase, so an adoption the write could not deliver stops the run
    before Docker, migrations, or deployment.  A confirmation run proceeds by
    design and reports the failures without recording them.
    """
    output_path = getattr(ctx, "output_path", None)
    if not isinstance(output_path, Path):
        return
    state = _project_state_manager.ProjectStateManager(output_path).load_state()
    enforce_adoption_content(state, output_path)


def _enforce_recorded_adoption_content(
    ctx: Any, *, lockstep_only: bool = False
) -> None:
    """Refuse recorded evidence the recorder would refuse, on confirming runs.

    Runs at the post-write gate, after the install step had its chance to
    repair pins and embedding/wiring rewrote their targets: a confirmation
    proceeds past unrecorded gaps by design, but a recorded step whose
    applicable witness or package proof still fails stops the run before
    destructive effects instead of only at the final recorder.  Judged
    with the recorder's own applicability over the adoption window.  With
    *lockstep_only* (acknowledgement-only runs) only the recorder's hard
    recorded-lockstep refusal applies; content and package gaps keep the
    acknowledgement bypass.
    """
    output_path = getattr(ctx, "output_path", None)
    if not isinstance(output_path, Path):
        return
    state = _project_state_manager.ProjectStateManager(output_path).load_state()
    if state is None:
        return
    full_steps = _contract_vintage_support.load_declared_project_steps()
    window_steps = _contract_vintage_support.adoption_window_steps(full_steps, state)
    if not window_steps:
        return
    credit = _contract_vintage_support.contract_token_credit(
        state.project.adopted_contract_steps,
        full_steps,
        _contract_vintage_support.shipped_declaration_vintage_entries(),
    )
    credited = _contract_vintage_support.credited_step_ids(window_steps, credit)
    resolved = _contract_vintage_support.state_with_resolved_adoption(state, credited)
    adopted_failures: tuple[ContentCheckResult, ...]
    if lockstep_only:
        adopted_failures = ()
    else:
        _unadopted_failures, adopted_failures = confirmed_content_failures(
            window_steps, resolved, output_path
        )
    failures: tuple[Any, ...] = tuple(adopted_failures)
    # The recorder's separate recorded lockstep proof (pin overlap) is not
    # rerun by the content readers above; recheck it here, after the
    # dependency sync had its chance to repair the declared pins.
    failures += recorded_lockstep_failures(
        window_steps,
        output_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=credited,
    )
    if not lockstep_only and not lock_absent_by_skip(output_path):
        failures += recorded_package_proof_failures(
            window_steps, output_path, adopted_steps=credited
        )
    if failures:
        raise click.ClickException(
            _contract_vintage_support._format_adopted_check_failures(failures)
        )


def _enforce_post_write_adoption(ctx: Any) -> None:
    """Run the post-write content gate unless the operator overrode it.

    A confirmation run proceeds past unrecorded gaps by design and records
    only passing steps, but recorded evidence the recorder would refuse
    still stops it here.  The one-invocation acknowledgement keeps its
    bypass for content and package gaps, but not for the recorder's hard
    recorded-lockstep refusal.  Any other run stops before the
    destructive phase when a deferred check still fails.
    """
    if _context_confirms_contract_adoption(ctx):
        _enforce_recorded_adoption_content(ctx)
        return
    if _context_acknowledges_contract_vintage(ctx):
        _enforce_recorded_adoption_content(ctx, lockstep_only=True)
        return
    # A plain run defers only a missing lockstep declaration at the locked
    # gate while the dependency sync is pending; recheck the recorder's
    # recorded checks here (post-sync) before the full content gate runs.
    _enforce_recorded_adoption_content(ctx)
    _enforce_adoption_content(ctx)


def _context_has_pending_mechanical_adoption(ctx: Any) -> bool:
    """Return whether a mechanical step awaits apply's deterministic write.

    Loose test doubles expose arbitrary attributes as truthy mocks; the
    production context always carries a real state object, so anything else
    means there is nothing to evaluate.
    """
    existing_state = getattr(ctx, "existing_state", None)
    if not isinstance(existing_state, _state_schema.QuickScaleState):
        return False
    output_path = getattr(ctx, "output_path", None)
    step_classes = (
        _contract_vintage_support.applied_mechanical_step_classes(output_path)
        if isinstance(output_path, Path)
        else None
    )
    return bool(
        _contract_vintage_support.pending_mechanical_step_ids(
            existing_state,
            step_classes=step_classes,
        )
    )


def _context_has_pending_package_adoption(ctx: Any) -> bool:
    """Return whether the installed pin proves an unrecorded package step."""
    existing_state = getattr(ctx, "existing_state", None)
    if not isinstance(existing_state, _state_schema.QuickScaleState):
        return False
    output_path = getattr(ctx, "output_path", None)
    if not isinstance(output_path, Path):
        return False
    return bool(
        _contract_vintage_support.pending_package_step_ids(existing_state, output_path)
    )


def _context_has_pending_automatic_adoption(ctx: Any) -> bool:
    """Return whether a plain run can record a verified or informational step."""
    existing_state = getattr(ctx, "existing_state", None)
    if not isinstance(existing_state, _state_schema.QuickScaleState):
        return False
    output_path = getattr(ctx, "output_path", None)
    if not isinstance(output_path, Path):
        return False
    return bool(
        _contract_vintage_support.pending_automatic_step_ids(
            existing_state, output_path
        )
    )


def _context_has_region_refresh(ctx: Any) -> bool:
    """Return whether a present managed region needs the sync to refresh it.

    A no-delta apply otherwise never reaches the region sync, so a modified
    body or a marker pair added since generation could only be repaired with
    the confirmation flag.
    """
    existing_state = getattr(ctx, "existing_state", None)
    if not isinstance(existing_state, _state_schema.QuickScaleState):
        return False
    output_path = getattr(ctx, "output_path", None)
    if not isinstance(output_path, Path):
        return False
    return _project_state_hashes.region_refresh_pending(
        output_path, existing_state.managed_regions
    )


def _context_has_stale_kit_styles(ctx: Any) -> bool:
    """Return whether the managed kit stylesheet needs re-rendering.

    A project upgraded to a new QuickScale release can keep a stylesheet
    stamped by the old one while its configuration matches applied state.  A
    plain ``apply`` would otherwise take its no-op path and never rewrite the
    managed file, leaving ``quickscale check`` failing with no repair the
    operator can reach.
    """
    output_path = getattr(ctx, "output_path", None)
    if not isinstance(output_path, Path):
        return False
    return _kit_styles.kit_styles_are_stale(output_path)


def _context_has_pending_vintage_completion(ctx: Any) -> bool:
    """Return whether every active step is credited but completion lags."""
    existing_state = getattr(ctx, "existing_state", None)
    output_path = getattr(ctx, "output_path", None)
    if not isinstance(existing_state, _state_schema.QuickScaleState) or not isinstance(
        output_path, Path
    ):
        return False
    return _contract_vintage_support.vintage_completion_pending(
        existing_state, output_path
    )


def _context_needs_adoption_refresh(ctx: Any) -> bool:
    """Return whether a no-delta apply has contract or region work to do.

    The confirmation flag always takes the path so it can verify and record
    even when nothing is pending; a plain run takes it when a managed,
    region, package, verified-manual, or informational step is pending, a
    present managed region needs refreshing, or the managed kit stylesheet is
    stamped with another QuickScale version.
    """
    return (
        _context_confirms_contract_adoption(ctx)
        or _context_has_pending_mechanical_adoption(ctx)
        or _context_has_pending_package_adoption(ctx)
        or _context_has_pending_automatic_adoption(ctx)
        or _context_has_pending_vintage_completion(ctx)
        or _context_has_region_refresh(ctx)
        or _context_has_stale_kit_styles(ctx)
    )


def _record_adoption(
    ctx: ApplyContext,
    *,
    automatic: bool = False,
    no_modules: bool = False,
    no_docker: bool = False,
    split_ref_overrides: Mapping[str, str] | None = None,
    split_refs_from_branches: bool = False,
) -> bool | None:
    """Record a contract adoption under the apply advisory lock.

    The locked section re-reads authoritative state and recomputes the delta
    before acting, so a concurrent apply that landed between the pre-lock
    read and the lock cannot be overwritten by a regeneration built from the
    stale context.  Returns ``None`` when the no-delta premise no longer
    holds; the caller aborts rather than acting on a stale desired snapshot.
    With *automatic*, every step the project proves is recorded with no flag;
    without it, the confirmation path runs.
    """
    lock = _advisory_lock.AdvisoryLock(ctx.output_path, operation="apply")
    try:
        lock.acquire()
    except _advisory_lock.AdvisoryLockContentionError as error:
        raise click.ClickException(
            "Unable to acquire the project state lock to record the contract "
            f"adoption: {error}"
        ) from error
    try:
        # The beside-config root preparation resolved must still be the
        # locked root; a changed identity refuses before admission writes.
        _generation._verify_resolved_root_after_lock(ctx)
        # The pre-lock preflight cannot see a journal another command created
        # while this apply waited for the lock.  Re-read it under the lock
        # before the refresh can migrate a legacy snapshot or record adoption.
        _operation_admission.enforce_project_admission(
            ctx.output_path, operation="apply"
        )
        _config._verify_desired_config_unchanged(ctx)
        _apply_intent.enforce_recorded_apply_intent(
            ctx,
            no_modules=no_modules,
            no_docker=no_docker,
            split_ref_overrides=split_ref_overrides,
            split_refs_from_branches=split_refs_from_branches,
        )
        _refresh_context_after_lock_or_refuse(ctx)
        if ctx.delta.has_changes or ctx.has_pending_post_embed_recovery:
            return None
        _config._persist_normalized_config_if_present(ctx)
        return _regenerate_and_record_adoption(ctx, automatic=automatic)
    finally:
        lock.release()
