"""Recorded-evidence adoption gates for apply.

Implementation detail of :mod:`quickscale_cli.commands._context`; the
post-write and adoption-only gates judge recorded contract evidence
with the recorder's own applicability, and the flag accessors read the
bound invocation flags defensively for loose test doubles.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import quickscale_cli.commands._contract_vintage_support as _contract_vintage_support
from quickscale_cli.commands._contract_vintage_reporting import _RecordedEvidenceError
from quickscale_cli.commands._contract_vintage_support import lock_absent_by_skip
from quickscale_cli.commands._module_update_target import _SealedDeliveryProof
from quickscale_cli.commands._sealed_proof_provider import _sealed_proof_provider
from quickscale_cli.commands.contract_vintage import module_mint_refusal
from quickscale_core.contracts.adoption_checks import (
    ContentCheckResult,
    recorded_package_proof_failures,
)
from quickscale_core.contracts._adoption_contains import module_target_name
from quickscale_core.contracts._adoption_sealed import (
    without_sealed_delivery_failures,
)
from quickscale_core.contracts.adoption_verification import (
    confirmed_content_failures,
    recorded_lockstep_failures,
)
import quickscale_core.project_state_manager as _project_state_manager


def _partition_seal_read_failures(
    failures: Iterable[ContentCheckResult],
) -> tuple[tuple[ContentCheckResult, ...], tuple[_SealedDeliveryProof, ...]]:
    """Keep structured seal reads separate from actual witness failures."""
    remaining = []
    unreadable = {}
    for failure in failures:
        module = module_target_name(failure.path) if failure.seal_read_failure else None
        if module is None:
            remaining.append(failure)
            continue
        kind = failure.seal_read_failure
        unreadable[module, kind, failure.reason] = _SealedDeliveryProof(
            module,
            False,
            reason=failure.reason,
            seal_unreadable=kind == "seal",
            local_unreadable=kind == "local",
        )
    return tuple(remaining), tuple(unreadable.values())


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


def _enforce_recorded_adoption_content(
    ctx: Any, *, lockstep_only: bool = False, check_module_mint: bool = False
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
    _enforce_recorded_adoption_content_for_state(
        state,
        output_path,
        lockstep_only=lockstep_only,
        check_module_mint=check_module_mint,
        mechanical_classes=(
            _contract_vintage_support.applied_mechanical_step_classes(output_path)
            if check_module_mint
            else None
        ),
    )


def _enforce_recorded_adoption_content_for_state(
    state: Any,
    project_path: Path,
    *,
    lockstep_only: bool = False,
    check_module_mint: bool = False,
    mechanical_classes: frozenset[str] | None = None,
    seal_proven_modules: Iterable[str] = (),
) -> None:
    """Refuse recorded evidence *state* no longer proves, for *project_path*.

    The state-based core of :func:`_enforce_recorded_adoption_content` for
    callers that already hold the candidate state (the module update
    finalize): the same window, credit and recorder judges, without
    reloading the on-disk state the candidate is about to replace.
    *seal_proven_modules* names modules whose final installed tree the
    caller proved equal to its sealed tree; their adopted module-target
    failures settle at this gate and do not refuse here, while every
    other recorded failure keeps its refusal.
    """
    if state is None:
        return
    output_path = project_path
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
            window_steps,
            resolved,
            output_path,
            sealed_proof_provider=_sealed_proof_provider(output_path, state.modules),
        )
        adopted_failures = without_sealed_delivery_failures(
            adopted_failures, seal_proven_modules, steps=window_steps
        )
    lockstep_failures = recorded_lockstep_failures(
        window_steps,
        output_path,
        package=state.project.package,
        installed_modules=state.modules,
        adopted_steps=credited,
        sealed_proof_provider=_sealed_proof_provider(output_path, state.modules),
    )
    # The recorder's separate recorded lockstep proof (pin overlap) is not
    # rerun by the content readers above; recheck it here, after the
    # dependency sync had its chance to repair the declared pins.
    failures = (*adopted_failures, *lockstep_failures)
    outstanding = _contract_vintage_support._outstanding_modules(
        credit,
        _contract_vintage_support.shipped_declaration_vintage_entries(),
        state.modules,
    )
    if not lockstep_only and not lock_absent_by_skip(output_path):
        failures += recorded_package_proof_failures(
            window_steps, output_path, adopted_steps=credited
        )
    if failures:
        raise _RecordedEvidenceError(
            "\n".join(
                [
                    _contract_vintage_support._format_adopted_check_failures(failures),
                    *_contract_vintage_support._outstanding_module_lines(outstanding),
                ]
            ),
            lockstep_failures=tuple(lockstep_failures),
            failures=tuple(failures),
        )
    if check_module_mint and not lockstep_only:
        # The recorder's own mint eligibility decides: only a
        # confirmation that would mint an outstanding module here
        # stops on recorded witnesses the recorder would refuse, so
        # partial confirmations and plain runs keep their paths.
        refusal = module_mint_refusal(
            state, output_path, mechanical_classes=mechanical_classes
        )
        if refusal is not None:
            raise refusal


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
        _enforce_recorded_adoption_content(ctx, check_module_mint=True)
        return
    if _context_acknowledges_contract_vintage(ctx):
        _enforce_recorded_adoption_content(ctx, lockstep_only=True)
        return
    # A plain run defers only a missing lockstep declaration at the locked
    # gate while the dependency sync is pending; recheck the recorder's
    # recorded checks here (post-sync) before the full content gate runs.
    _enforce_recorded_adoption_content(ctx)
    # Resolved through _context at call time: that module defines the
    # plain-run content gate and its test seam.
    from quickscale_cli.commands._context import _enforce_adoption_content

    _enforce_adoption_content(ctx)
