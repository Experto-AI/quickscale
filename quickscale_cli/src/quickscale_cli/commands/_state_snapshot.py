"""Applied-state snapshot assembly for ``quickscale apply``.

Implementation detail of :mod:`quickscale_cli.commands._state`; collaborators
are resolved through the sibling modules that define them (decisions.md,
Split-Facade Seams).  ``_state`` re-exports the names defined here so existing
import paths keep working.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from quickscale_cli.commands._module_shared import ModuleEmbedProvenance
from quickscale_core.schema.config_schema import (
    QuickScaleConfig,
)
from quickscale_core.schema.delta import ConfigDelta

import quickscale_core as _quickscale_core
import quickscale_core.config as _config_2
import quickscale_core.contracts._adoption_applicability as _adoption_applicability
import quickscale_core.contracts.adoption_verification as _adoption_verification
import quickscale_core.contracts.module_options as _module_options
import quickscale_core.manifest as _core_manifest
import quickscale_core.manifest.loader as _loader
import quickscale_core.schema.state_schema as _state_schema
import quickscale_cli.commands._apply_evidence as _apply_evidence
import quickscale_cli.commands._config as _config
import quickscale_cli.commands._contract_vintage_support as _contract_vintage_support
import quickscale_cli.commands._contract_vintage_tokens as _contract_vintage_tokens


def _populate_consolidated_tracking_from_legacy(
    project_path: Path,
    state: _state_schema.QuickScaleState,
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


def _fresh_adoption_ledger(
    embedded_modules: list[str], project_contract: str
) -> tuple[list[str], str | None]:
    """Return the tokens and completion scalar a fresh ledger earns.

    Sealed-module steps stay uncredited: a fresh generation has not
    evaluated the adopted proof for the sealed tree, so their tokens
    are withheld until a later recording write proves them.  Every
    other active step keeps fresh stamping, and the scalar keeps the
    generation release unless a withheld applicable sealed step holds
    derived completion below that release.
    """
    declaration = _core_manifest.load_project_contract_vintage()
    active_ids = _contract_vintage_support.active_adoption_step_ids(
        embedded_modules, project_contract
    )
    sealed_ids = {
        step.id
        for step in declaration.steps
        if _adoption_applicability._is_well_formed_sealed_step(step)
    }
    active_id_set = set(active_ids)
    applicable_sealed_withheld = any(
        step.id in active_id_set
        and step.id in sealed_ids
        and _adoption_verification.step_applies_to_installed_modules(
            step, embedded_modules
        )
        for step in declaration.steps
    )
    stamped_ids = [step_id for step_id in active_ids if step_id not in sealed_ids]
    module_entries = [
        (entry.module or "", entry) for entry in declaration.module_vintages
    ]
    tokens = _contract_vintage_tokens.adoption_version_keys(
        stamped_ids,
        declaration.steps,
        module_entries,
    )
    if not applicable_sealed_withheld:
        return tokens, project_contract
    tagged_vintages = tuple(
        replace(
            vintage,
            module=vintage.module or module_name,
            version_key=_contract_vintage_tokens.module_vintage_version_key(
                module_name, vintage
            ),
        )
        for module_name, vintage in module_entries
    )
    derived = _adoption_verification.derive_contract_version(
        declaration.steps,
        tagged_vintages,
        recorded_steps=tokens,
        installed_modules=embedded_modules,
        direct_upgrade_floor=declaration.direct_upgrade_floor,
    )
    return tokens, derived


def _fresh_adoption_tokens(
    embedded_modules: list[str], project_contract: str
) -> list[str]:
    """Return release-keyed adoption tokens for a fresh project ledger."""
    tokens, _contract_version = _fresh_adoption_ledger(
        embedded_modules, project_contract
    )
    return tokens


def _initial_snapshot_state(
    output_path: Path,
    qs_config: QuickScaleConfig,
    existing_state: _state_schema.QuickScaleState | None,
    embedded_modules: list[str],
    verified_commit_shas: dict[str, str] | None,
    timestamp: str,
) -> _state_schema.QuickScaleState:
    """Return the base state the embedded-module records are written onto."""
    if existing_state is None:
        generation_version = _quickscale_core.__version__
        adopted_tokens, contract_version = _fresh_adoption_ledger(
            embedded_modules, generation_version
        )
        return _state_schema.QuickScaleState(
            version="1",
            project=_state_schema.ProjectState(
                slug=qs_config.project.slug,
                package=qs_config.project.package,
                theme=qs_config.project.theme,
                project_contract=generation_version,
                contract_version=contract_version,
                # A fresh generation carries the current templates, so it has
                # adopted every active declared step except sealed-module
                # steps, whose adopted proof has not evaluated them yet;
                # retired pre-floor steps are not stamped on a fresh ledger.
                adopted_contract_steps=adopted_tokens,
                created_at=timestamp,
                last_applied=timestamp,
            ),
            modules={},
        )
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
    return new_state


def _resolve_module_commit_sha(
    module_name: str,
    *,
    provenance_payloads: dict[str, ModuleEmbedProvenance] | None,
    verified_commit_shas: dict[str, str] | None,
    existing_module_state: _state_schema.ModuleState | None,
) -> str | None:
    """Return the commit SHA recorded for one embedded module.

    Phase 2: the provenance payload records the exact commit SHA resolved
    once during apply embed and takes precedence; verified checkpoint
    evidence supplies a retry-carried ref; a previously applied module
    keeps its recorded SHA.
    """
    provenance = (provenance_payloads or {}).get(module_name)
    commit_sha: str | None = None
    if provenance is not None:
        commit_sha = provenance.source_ref
    elif verified_commit_shas:
        commit_sha = verified_commit_shas.get(module_name)
    if commit_sha is None and existing_module_state is not None:
        commit_sha = existing_module_state.commit_sha
    return commit_sha


def _recorded_module_options(
    module_name: str,
    *,
    qs_config: QuickScaleConfig,
    output_path: Path,
    existing_module_state: _state_schema.ModuleState | None,
    preserve_existing_options: bool,
) -> dict[str, Any]:
    """Return the options recorded for one embedded module.

    With *preserve_existing_options* (a partial-embed failure save), a
    module with applied state keeps its previous options; a brand-new
    verified embed records only its immutable (embed-time) options, so
    its mutable options stay absent until wiring succeeds.
    """
    if preserve_existing_options and existing_module_state is not None:
        return copy.deepcopy(existing_module_state.options)
    sanitized_options = _module_options.sanitize_module_options(
        module_name,
        qs_config.modules[module_name].options,
    )
    if not preserve_existing_options:
        return sanitized_options
    embedded_manifest = _loader.get_manifest_for_module(output_path, module_name)
    if embedded_manifest is None:
        return sanitized_options
    return {
        option_name: option_value
        for option_name, option_value in sanitized_options.items()
        if not embedded_manifest.is_option_mutable(option_name)
    }


def _embedded_module_state(
    module_name: str,
    *,
    qs_config: QuickScaleConfig,
    output_path: Path,
    existing_module_state: _state_schema.ModuleState | None,
    provenance_payloads: dict[str, ModuleEmbedProvenance] | None,
    verified_commit_shas: dict[str, str] | None,
    preserve_existing_options: bool,
    timestamp: str,
) -> _state_schema.ModuleState:
    """Return the module record written into the snapshot for one embed."""
    return _state_schema.ModuleState(
        name=module_name,
        version=existing_module_state.version if existing_module_state else None,
        commit_sha=_resolve_module_commit_sha(
            module_name,
            provenance_payloads=provenance_payloads,
            verified_commit_shas=verified_commit_shas,
            existing_module_state=existing_module_state,
        ),
        embedded_at=(
            existing_module_state.embedded_at
            if existing_module_state is not None
            else timestamp
        ),
        options=_recorded_module_options(
            module_name,
            qs_config=qs_config,
            output_path=output_path,
            existing_module_state=existing_module_state,
            preserve_existing_options=preserve_existing_options,
        ),
    )


def _normalize_module_versions(
    new_state: _state_schema.QuickScaleState,
    output_path: Path,
) -> None:
    """Stamp each module record with its embedded manifest version."""
    for module_name, module_state in new_state.modules.items():
        manifest = _loader.get_manifest_for_module(output_path, module_name)
        if manifest is None:
            continue

        normalized_version = _config_2.normalize_installed_version(manifest.version)
        if normalized_version is not None:
            module_state.version = normalized_version


def _build_project_state_snapshot(
    output_path: Path,
    qs_config: QuickScaleConfig,
    existing_state: _state_schema.QuickScaleState | None,
    embedded_modules: list[str],
    delta: ConfigDelta,
    *,
    provenance_payloads: dict[str, ModuleEmbedProvenance] | None = None,
    verified_commit_shas: dict[str, str] | None = None,
    preserve_existing_options: bool = False,
) -> _state_schema.QuickScaleState:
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

    new_state = _initial_snapshot_state(
        output_path,
        qs_config,
        existing_state,
        embedded_modules,
        verified_commit_shas,
        timestamp,
    )

    for module_name in embedded_modules:
        if module_name not in qs_config.modules:
            continue

        new_state.modules[module_name] = _embedded_module_state(
            module_name,
            qs_config=qs_config,
            output_path=output_path,
            existing_module_state=new_state.modules.get(module_name),
            provenance_payloads=provenance_payloads,
            verified_commit_shas=verified_commit_shas,
            preserve_existing_options=preserve_existing_options,
            timestamp=timestamp,
        )

    if not preserve_existing_options:
        _config._update_module_config_in_state(new_state, qs_config, delta)

    _normalize_module_versions(new_state, output_path)

    # Populate consolidated module-tracking fields (prefix, branch,
    # installed_at) from the legacy config.yml that embed_module wrote
    # during this apply pass.  This ensures state.yml is self-contained
    # after apply so that fresh push/update/status work from state alone.
    _populate_consolidated_tracking_from_legacy(output_path, new_state)

    return new_state
