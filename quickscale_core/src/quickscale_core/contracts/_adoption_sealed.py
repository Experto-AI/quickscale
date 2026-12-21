"""Sealed-delivery failure filtering for contract adoption.

A caller that proved a module's final installed tree equal to its
sealed tree filters that module's adopted content failures through
``without_sealed_delivery_failures`` at the boundary that ran the
proof; every other reader keeps verifying the declared witness.
"""

from __future__ import annotations

from collections.abc import Iterable

from quickscale_core.contracts.adoption_checks import ContentCheckResult


def without_sealed_delivery_failures(
    failures: Iterable[ContentCheckResult],
    proven_modules: Iterable[str],
) -> tuple[ContentCheckResult, ...]:
    """Drop failures a sealed-delivery proof already settled.

    A failure under ``modules/<name>/`` for a module whose final installed
    tree the caller proved equal to its sealed tree is delivery evidence,
    not a stale-copy witness: an upstream helper rename inside that tree
    must not keep the step outstanding at the boundary that ran the
    proof.  Failures outside a proven module — host actions in
    project-owned files, other modules, pin and package proofs — stay
    exactly as they were, so the proof never settles more than the module
    delivery it compared.  Callers use this only where a proof was
    computed for the current run (update finalization); other readers
    keep verifying the declared witness.
    """
    prefixes = tuple(f"modules/{name}/" for name in proven_modules)
    if not prefixes:
        return tuple(failures)
    return tuple(
        failure
        for failure in failures
        if not any(failure.path.startswith(prefix) for prefix in prefixes)
    )
