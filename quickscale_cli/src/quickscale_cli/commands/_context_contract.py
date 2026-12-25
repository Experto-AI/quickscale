"""Pre-apply generated-project contract enforcement."""

from __future__ import annotations

import copy
import tomllib
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import click

import quickscale_cli.commands._apply_evidence as _apply_evidence
import quickscale_cli.commands._config as _config
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._state as _state
from quickscale_cli.commands._sync_prediction import predicted_sync_values
import quickscale_core.apply as _apply
from quickscale_core.contracts.adoption_checks import ContentCheckResult
import quickscale_core.manifest.required_modules as _required_modules
import quickscale_core.project_state_manager as _project_state_manager
import quickscale_core.schema.delta as _delta
import quickscale_core.schema.state_schema as _state_schema
from quickscale_cli.commands._contract_vintage_support import (
    _format_adopted_check_failures,
    _pending_module_recovery_lines,
    adoption_window_steps,
    applied_mechanical_step_classes,
    contract_token_credit,
    credited_step_ids,
    declared_manifest_dependencies,
    load_declared_project_steps,
    load_shipped_contract_manifests,
    lock_absent_by_skip,
    shipped_declaration_vintage_entries,
    state_with_resolved_adoption,
)
from quickscale_cli.commands._sealed_proof_provider import _sealed_proof_provider
from quickscale_cli.commands.contract_vintage import enforce_shipped_contract_vintage
from quickscale_core.contracts.adoption_checks import recorded_package_proof_failures
from quickscale_core.contracts.adoption_verification import (
    _repairable_by_region,
    confirmed_content_failures,
    lockstep_pair_satisfies,
    present_region_markers,
    recorded_lockstep_failures,
    rewritten_region_texts,
)
from quickscale_core.manifest.schema import ModuleManifest, ProjectContractStep


def _dependency_sync_pending(
    delta_has_changes: bool,
    recovery_ledger: _apply.RecoveryLedger | None,
) -> bool:
    """Return whether this apply invocation will reach dependency sync."""
    if recovery_ledger is None:
        return delta_has_changes
    first_step = _apply.resolve_resume_step(recovery_ledger.resume_checkpoint)
    return _apply.step_index(first_step.step_id) <= _apply.step_index(
        "module dependency sync"
    )


def dependency_sync_pending(
    project_path: Path,
    *,
    delta_has_changes: bool,
    has_pending_recovery: bool,
    discard_recovery: bool,
) -> bool:
    """Return whether apply will run dependency sync at the pending checkpoint."""
    if has_pending_recovery is not True:
        return bool(delta_has_changes)
    try:
        recovery_ledger = _state._load_apply_recovery_ledger(project_path)
    except _state_schema.StateError:
        return False
    if recovery_ledger is None:
        return bool(delta_has_changes)
    if discard_recovery is True:
        return True
    return _dependency_sync_pending(delta_has_changes, recovery_ledger)


def package_install_pending(
    project_path: Path,
    *,
    delta_has_changes: bool,
    has_pending_recovery: bool,
    discard_recovery: bool = False,
) -> bool:
    """Return whether this apply invocation will run the lock/install step.

    The install step (``post-generation dependency and migration setup``)
    follows module dependency-entry sync, so a recovery resuming at or
    before it will still refresh the lock and install the declared pins;
    a resume past it will not.
    """
    if has_pending_recovery is not True:
        return bool(delta_has_changes)
    try:
        recovery_ledger = _state._load_apply_recovery_ledger(project_path)
    except _state_schema.StateError:
        return False
    if recovery_ledger is None:
        return bool(delta_has_changes)
    if discard_recovery is True:
        return True
    first_step = _apply.resolve_resume_step(recovery_ledger.resume_checkpoint)
    return _apply.step_index(first_step.step_id) <= _apply.step_index(
        "post-generation dependency and migration setup"
    )


def apply_pending_dependencies(
    project_path: Path,
    *,
    shipped_manifests: Mapping[str, ModuleManifest],
    delta_has_changes: bool,
    has_pending_recovery: bool,
    discard_recovery: bool = False,
) -> frozenset[str]:
    """Return the declared dependencies a pending apply sync may add.

    The preflight defers a missing root dependency check to dependency sync via
    the shipped module declarations alone, gated only by whether this
    invocation reaches that sync.  Over-prediction is safe: a refusing sync
    aborts with the apply recovery resume pointer, and the post-write adoption
    gate stops a plain run before the destructive phase, recording nothing.
    """
    if not dependency_sync_pending(
        project_path,
        delta_has_changes=delta_has_changes,
        has_pending_recovery=has_pending_recovery,
        discard_recovery=discard_recovery,
    ):
        return frozenset()
    return declared_manifest_dependencies(shipped_manifests)


def verified_first_install_modules(
    output_path: Path,
    present: Iterable[str],
    raw_module_names: Iterable[str],
    module_names: Iterable[str],
) -> set[str]:
    """Return read-through-only modules this operation's embed installed."""
    return _apply_evidence.verified_first_install_modules(
        output_path, present, raw_module_names, module_names
    )


def apply_enforcement_state(
    existing_state: _state_schema.QuickScaleState | None,
    output_path: Path,
    has_pending_recovery: bool,
    apply_modules: Iterable[str],
    manifests: Mapping[str, ModuleManifest] | None,
) -> _state_schema.QuickScaleState | None:
    """Return the state copy the second apply vintage gate should judge."""
    if existing_state is None:
        return None
    try:
        raw_state = _state_schema.StateManager(output_path).load()
        raw_module_names = set(raw_state.modules) if raw_state is not None else set()
    except _state_schema.StateError:
        # Fail closed: without the raw persisted set, no read-through
        # module counts as a first install.
        raw_module_names = set(existing_state.modules)
    verified: set[str] = set()
    if has_pending_recovery is True:
        verified = verified_first_install_modules(
            output_path,
            set(existing_state.modules),
            raw_module_names,
            apply_modules,
        )
    return state_with_first_install_adoption(
        existing_state,
        apply_modules,
        manifests,
        verified_first_installs=verified,
    )


def state_with_first_install_adoption(
    state: _state_schema.QuickScaleState,
    module_names: Iterable[str],
    manifests: Mapping[str, ModuleManifest] | None = None,
    *,
    verified_first_installs: Iterable[str] | None = None,
) -> _state_schema.QuickScaleState:
    """Copy *state* with first-install vintage tokens recorded for a gate.

    Carries the tokens the install snapshot will persist, without mutating
    the caller's state before the module is embedded.
    """
    copied = copy.deepcopy(state)
    adopted = list(copied.project.adopted_contract_steps or ())
    for step_id in _apply_evidence.first_install_adoption_step_ids(
        state,
        module_names,
        manifests,
        verified_first_installs=verified_first_installs,
    ):
        if step_id not in adopted:
            adopted.append(step_id)
    copied.project.adopted_contract_steps = adopted
    return copied


def reenforce_apply_contract_vintage_after_refresh(
    existing_state: _state_schema.QuickScaleState | None,
    output_path: Path,
    *,
    configured_modules: Iterable[str],
    delta_has_changes: bool,
    has_pending_recovery: bool,
    discard_recovery: bool = False,
    acknowledged: bool = False,
    confirming: bool = False,
) -> None:
    """Re-run the apply vintage gate on state refreshed under the lock.

    The pre-lock gates judge the snapshot taken before the lock wait.  A
    staged recovery retry resumes steps whose evidence predates this
    invocation, and the under-lock refresh may have replaced that snapshot
    (a cooperating command completed meanwhile, or a legacy snapshot was
    migrated), so the refreshed state — with the same first-install
    augmentation and pending-dependency predictions the pre-lock second
    gate used — is judged again before any step effect or state write.
    A fresh delta invocation is judged from its first step with the sync
    schedule its delta implies, so a missing pin the pending sync cannot
    repair in proof-passing form refuses before the intent bind writes.
    Contexts without a real state object (loose test doubles) judge
    nothing, matching the pending predicates' guard.
    """
    if not isinstance(existing_state, _state_schema.QuickScaleState) or not isinstance(
        output_path, Path
    ):
        return
    module_names = set(configured_modules) | set(existing_state.modules)
    shipped_manifests = load_shipped_contract_manifests(module_names)
    pending_dependencies = apply_pending_dependencies(
        output_path,
        shipped_manifests=shipped_manifests,
        delta_has_changes=delta_has_changes,
        has_pending_recovery=has_pending_recovery,
        discard_recovery=discard_recovery,
    )
    install_pending = package_install_pending(
        output_path,
        delta_has_changes=delta_has_changes,
        has_pending_recovery=has_pending_recovery,
        discard_recovery=discard_recovery,
    )
    enforcement_state = apply_enforcement_state(
        existing_state,
        output_path,
        has_pending_recovery,
        module_names,
        shipped_manifests,
    )
    enforce_shipped_contract_vintage(
        enforcement_state,
        module_names,
        operation="'quickscale apply'",
        acknowledged=acknowledged or confirming,
        allow_mechanical_steps=True,
        applied_mechanical_classes=applied_mechanical_step_classes(output_path),
        confirming=confirming,
        project_path=output_path,
        writes_managed_files=True,
        records_verified_steps=True,
        pending_dependencies=pending_dependencies,
        package_sync_pending=install_pending,
        check_recorded_package_proof=True,
    )
    if enforcement_state is None:
        return
    _refuse_unrepaired_recorded_evidence(
        enforcement_state,
        output_path,
        configured_modules=configured_modules,
        install_pending=install_pending,
        discard_recovery=discard_recovery,
        acknowledged=acknowledged,
        confirming=confirming,
        dep_sync_pending=dependency_sync_pending(
            output_path,
            delta_has_changes=delta_has_changes,
            has_pending_recovery=has_pending_recovery,
            discard_recovery=discard_recovery,
        ),
        resume_from_start=has_pending_recovery is not True,
    )


def _resume_step_index(output_path: Path) -> int | None:
    """Return the registry index of the recorded resume step, if readable.

    An unreadable or absent ledger yields ``None`` (callers defer to the
    install-pending prediction's own handling); the gates elsewhere refuse
    a malformed ledger outright.
    """
    try:
        ledger = _state._load_apply_recovery_ledger(output_path)
    except _state_schema.StateError:
        return None
    if ledger is None:
        return None
    first_step = _apply.resolve_resume_step(ledger.resume_checkpoint)
    return _apply.step_index(first_step.step_id)


def _module_named_in_path(path: str) -> str:
    """Return the module segment of a ``modules/<name>/...`` target path."""
    parts = path.split("/")
    return parts[1] if len(parts) > 1 else ""


def _content_failure_still_repairable(
    failure: ContentCheckResult,
    *,
    resume_index: int | None,
    embed_delta_modules: frozenset[str],
    rendered_regions: Mapping[tuple[str, str], str],
    present_regions: frozenset[tuple[str, str]],
) -> bool:
    """Return whether a remaining step can still rewrite this failure's target.

    Module source is rewritten only by embedding a module this invocation
    still has to embed, before the embedding step; a region body only by
    the wiring sync, before its step, and only when the rendered body
    demonstrably carries the required text (the recorder's own
    repairability predicate).  Any other recorded target is user-owned
    text no remaining step writes.
    """
    if resume_index is None:
        return False
    if failure.path.startswith("modules/"):
        return (
            resume_index <= _apply.step_index("module embedding")
            and _module_named_in_path(failure.path) in embed_delta_modules
        )
    return resume_index <= _apply.step_index(
        "managed module wiring generation"
    ) and _repairable_by_region(
        failure,
        rendered_regions=rendered_regions,
        present_regions=present_regions,
    )


def _declared_poetry_dependencies(output_path: Path) -> Mapping[str, Any] | None:
    """Return the declared Poetry dependencies table, shape-checked.

    ``None`` means the declaration cannot be adjudicated here (missing
    file, malformed TOML, or a non-mapping table): the recorder's own
    diagnostic stands and no sync deferral applies.
    """
    try:
        document = tomllib.loads(
            (output_path / "pyproject.toml").read_text(encoding="utf-8")
        )
    except OSError, UnicodeDecodeError, tomllib.TOMLDecodeError:
        return None
    tool = document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    return dependencies if isinstance(dependencies, dict) else None


def _lockstep_failures_repairable_by_sync(
    failures: tuple[ContentCheckResult, ...],
    *,
    dep_sync_pending: bool,
    dependencies: Mapping[str, Any] | None,
    sync_added_specs: Mapping[str, Any],
    core_value: Any,
    required_releases: Mapping[str, str],
) -> tuple[ContentCheckResult, ...]:
    """Return the lockstep failures a pending dependency sync cannot repair.

    Only a missing declaration defers, and only when this invocation's
    embedded modules declare that dependency and the value the sync
    would add (declared spec or accepted wheel pin) satisfies the
    recorder's lockstep proof against the effective core entry at the
    failing step's release; the post-write backstop rechecks the
    written result.  A declared-but-disjoint or below-release bound is
    preserved by the sync, published or wheelhouse-repinned alike, and
    a missing pin no module declares (or whose added value is disjoint)
    is never added in proof-passing form, so those refuse at the gate
    before any write.
    """
    if not dep_sync_pending or dependencies is None:
        return failures
    if core_value is None:
        return failures

    def _deferred(failure: ContentCheckResult) -> bool:
        dependency_name = failure.toml_dependency
        if dependency_name is None or dependency_name in dependencies:
            return False
        if dependency_name not in sync_added_specs:
            return False
        required_release = required_releases.get(failure.step_id)
        if required_release is None:
            return False
        return lockstep_pair_satisfies(
            core_value,
            sync_added_specs[dependency_name],
            required_release=required_release,
        )

    return tuple(failure for failure in failures if not _deferred(failure))


def _recorded_lockstep_refusals(
    state: _state_schema.QuickScaleState,
    output_path: Path,
    *,
    window_steps: Iterable[ProjectContractStep],
    credited: Iterable[str],
    configured_modules: Iterable[str],
    dep_sync_pending: bool,
) -> tuple[ContentCheckResult, ...]:
    """Return recorded lockstep failures the pending sync cannot repair.

    Recorded lockstep proofs (pin overlap) are the recorder's separate
    manual check neither content reader reruns, and its refusal is hard
    under every flag posture.  Only a missing declaration whose
    sync-added value this invocation's modules declare and which passes
    the recorder proof against the effective core entry defers; every
    other missing pin, and declared-but-disjoint or below-release
    bounds (preserved or wheelhouse-repinned per pin) failing after
    sync alike, refuses at the gate before any write.  Whether the
    sync runs at all is the caller's schedule prediction, so a fresh
    delta invocation defers exactly when its sync will run.
    """
    recorded_failures = recorded_lockstep_failures(
        window_steps,
        output_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=credited,
        sealed_proof_provider=_sealed_proof_provider(output_path, state.modules),
    )
    dependencies = _declared_poetry_dependencies(output_path)
    sync_added_specs: dict[str, Any] = {}
    effective_core: Any = (
        dependencies.get("quickscale-core") if dependencies is not None else None
    )
    if dep_sync_pending and dependencies is not None and recorded_failures:
        candidate_modules = set(configured_modules) | set(state.modules)
        sync_added_specs, effective_core = predicted_sync_values(
            output_path,
            module_names=candidate_modules,
            module_options={
                name: (
                    dict(module.options) if isinstance(module.options, Mapping) else {}
                )
                for name, module in state.modules.items()
                if name in candidate_modules
            },
            root_dependencies=dependencies,
        )
    return _lockstep_failures_repairable_by_sync(
        recorded_failures,
        dep_sync_pending=dep_sync_pending,
        dependencies=dependencies,
        sync_added_specs=sync_added_specs,
        core_value=effective_core,
        required_releases={step.id: step.minimum for step in window_steps},
    )


def _refuse_unrepaired_recorded_evidence(
    state: _state_schema.QuickScaleState,
    output_path: Path,
    *,
    configured_modules: Iterable[str],
    install_pending: bool,
    discard_recovery: bool,
    acknowledged: bool,
    confirming: bool,
    dep_sync_pending: bool,
    resume_from_start: bool,
) -> None:
    """Refuse recorded evidence no remaining apply step can repair.

    Recorded failures are judged with the recorder's own applicability
    over the actionable adoption window — the same adopted failures and
    recorded package proof ``record_contract_adoption`` refuses on — not
    the diagnostic readers that rerun every recorded target.  The shared
    gate still defers module-source failures embedding may replace and
    package proof the install step may repair, and skips the package
    check while any adoption gap remains; on a retry resumed past the
    relevant step, or for a module this invocation does not embed, that
    deferral is wrong: migrations would run on evidence the recorder
    then refuses.  Unrecorded gaps keep confirmation behavior, and an
    acknowledgement-only invocation keeps the gate's bypass for content
    and package gaps — but not for the recorder's hard recorded-lockstep
    refusal, which no flag bypasses.
    """
    full_steps = load_declared_project_steps()
    window_steps = adoption_window_steps(full_steps, state)
    if not window_steps:
        return
    credit = contract_token_credit(
        state.project.adopted_contract_steps,
        full_steps,
        shipped_declaration_vintage_entries(),
    )
    credited = credited_step_ids(window_steps, credit)
    resolved = state_with_resolved_adoption(state, credited)
    # An explicit discard rebinds at the first step, and a fresh delta
    # invocation starts there too, so repairability is judged from the
    # first step rather than from a discarded or absent cursor.
    resume_index = (
        _apply.step_index("module embedding")
        if discard_recovery or resume_from_start
        else _resume_step_index(output_path)
    )
    lockstep_failures = _recorded_lockstep_refusals(
        state,
        output_path,
        window_steps=window_steps,
        credited=credited,
        configured_modules=configured_modules,
        dep_sync_pending=dep_sync_pending,
    )
    if lockstep_failures:
        raise click.ClickException(
            "\n".join(
                [
                    _format_adopted_check_failures(lockstep_failures),
                    *_pending_module_recovery_lines(credit, state.modules),
                ]
            )
        )
    if acknowledged and not confirming:
        return
    _unadopted_failures, failures = confirmed_content_failures(
        window_steps,
        resolved,
        output_path,
        sealed_proof_provider=_sealed_proof_provider(output_path, state.modules),
    )
    if install_pending:
        embed_delta_modules = frozenset(configured_modules) - frozenset(state.modules)
        rendered_regions = rewritten_region_texts(
            state,
            module_names=set(state.modules) | set(configured_modules),
        )
        present_regions = present_region_markers(output_path)
        failures = tuple(
            failure
            for failure in failures
            if not _content_failure_still_repairable(
                failure,
                resume_index=resume_index,
                embed_delta_modules=embed_delta_modules,
                rendered_regions=rendered_regions,
                present_regions=present_regions,
            )
        )
    if failures:
        raise click.ClickException(
            "\n".join(
                [
                    _format_adopted_check_failures(failures),
                    *_pending_module_recovery_lines(credit, state.modules),
                ]
            )
        )
    if not install_pending and not lock_absent_by_skip(output_path):
        package_failures = recorded_package_proof_failures(
            window_steps, output_path, adopted_steps=credited
        )
        if package_failures:
            raise click.ClickException(
                "\n".join(
                    [
                        _format_adopted_check_failures(package_failures),
                        *_pending_module_recovery_lines(credit, state.modules),
                    ]
                )
            )


def _enforce_apply_contract_vintage_preflight(
    config_path: Path,
    output_path: Path,
    *,
    acknowledged: bool,
    confirmed: bool = False,
    discard_recovery: bool = False,
) -> None:
    """Refuse incompatible existing projects before config normalization writes."""
    if not output_path.exists():
        return

    # An update journal means a module-set transaction was interrupted.  Apply
    # would finalize state over the mixed set and the next update would then
    # undo it by restoring the journal's pre-update content, so recover first.
    # The same check runs again under the apply lock before any state write.
    try:
        _operation_admission.enforce_project_admission(output_path, operation="apply")
    except click.ClickException as error:
        click.secho(
            f"\n❌ {error}",
            fg="red",
            bold=True,
            err=True,
        )
        raise click.Abort() from error

    try:
        existing_state = _project_state_manager.ProjectStateManager(
            output_path
        ).load_state()
        raw_state = _state_schema.StateManager(output_path).load()
        # Validate the ledger too: a malformed resume pointer must fail before
        # any mutation even though it owns no applied state.
        recovery_ledger = _state._load_apply_recovery_ledger(output_path)
        legacy_state = (
            _state._load_legacy_ledger_state(output_path)
            if recovery_ledger is not None
            else None
        )
    except _state_schema.StateError as error:
        click.secho(
            f"\n❌ Failed to load existing project state: {error}",
            fg="red",
            err=True,
        )
        raise click.Abort() from error
    existing_state = _state._merge_legacy_recovery_state(
        existing_state, legacy_state, project_path=output_path
    )
    if existing_state is None:
        return

    raw_module_names = set(raw_state.modules) if raw_state is not None else set()
    module_names = set(existing_state.modules)
    preflight_config = _config._read_normalized_desired_config(config_path)
    if preflight_config is None:
        return
    configured_modules = set(preflight_config.modules)
    module_names.update(configured_modules)
    module_names.update(_required_modules.resolve_required_modules(configured_modules))
    delta = _delta.compute_delta(preflight_config, existing_state)
    if getattr(delta, "package_changed", False) is True:
        raise click.ClickException(
            f"{config_path} names project package "
            f"'{delta.new_package}', but the recorded state records "
            f"'{delta.old_package}'. Package renames are not supported "
            f"after generation; reconcile {config_path} with the recorded "
            "package (or restore the recorded state) and re-run your "
            "original 'quickscale apply' invocation. "
            "No project files were changed."
        )
    shipped_manifests = load_shipped_contract_manifests(module_names)
    pending_dependencies = apply_pending_dependencies(
        output_path,
        shipped_manifests=shipped_manifests,
        delta_has_changes=delta.has_changes,
        has_pending_recovery=recovery_ledger is not None,
        discard_recovery=discard_recovery,
    )

    verified_first_installs: set[str] = set()
    if recovery_ledger is not None:
        verified_first_installs = verified_first_install_modules(
            output_path,
            set(existing_state.modules),
            raw_module_names,
            module_names,
        )
    enforce_shipped_contract_vintage(
        state_with_first_install_adoption(
            existing_state,
            module_names,
            shipped_manifests,
            verified_first_installs=verified_first_installs,
        ),
        module_names,
        operation="'quickscale apply'",
        acknowledged=acknowledged or confirmed,
        allow_mechanical_steps=True,
        applied_mechanical_classes=applied_mechanical_step_classes(output_path),
        confirming=confirmed,
        project_path=output_path,
        writes_managed_files=True,
        records_verified_steps=True,
        pending_dependencies=pending_dependencies,
        package_sync_pending=package_install_pending(
            output_path,
            delta_has_changes=delta.has_changes,
            has_pending_recovery=recovery_ledger is not None,
            discard_recovery=discard_recovery,
        ),
        check_recorded_package_proof=True,
    )
