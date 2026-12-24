"""Sealed-module proof provider for CLI contract content checks.

Core's ``sealed_module`` adoption check accepts a proof provider but
supplies no evidence itself; this factory binds the delivered
journal-independent installed proof (``_prove_sealed_installation``,
which reads the receipt from ``ModuleState`` and needs no update
journal) to the provider shape core expects, so every CLI admission,
recording and recorded-evidence route adjudicates a sealed embed
through the same proof.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from quickscale_cli.commands._module_update_helpers import _MODULE_UPDATE_REMOTE
from quickscale_cli.commands._module_update_target import (
    _SealedDeliveryProof,
    _prove_sealed_installation,
)
from quickscale_core.contracts._adoption_modes import SealedModuleProofProvider


def _sealed_proof_provider(
    project_path: Path,
    modules: Mapping[str, Any],
    *,
    remote: str | None = None,
) -> SealedModuleProofProvider:
    """Return the sealed-proof provider for one project's installed modules.

    *modules* is the state's module mapping: the receipt fields the
    proof reads (``name``/``version``/``commit_sha``/``branch``) live on
    its values.  A module the project does not install reads as
    unproven rather than raising, so the core reader fails closed for
    it exactly as it does for unreadable seal evidence.  The remote
    resolves through the update facade — the same selected source the
    seal preflight and subtree pulls used — never through a second
    constant binding that could drift from it.
    """
    if remote is None:
        from quickscale_cli.commands import _module_update

        remote = getattr(_module_update, "_MODULE_UPDATE_REMOTE", _MODULE_UPDATE_REMOTE)

    def _prove(module: str, minimum_version: str) -> _SealedDeliveryProof:
        module_state = modules.get(module)
        if module_state is None:
            return _SealedDeliveryProof(
                module,
                False,
                reason="module is not installed in this project",
            )
        return _prove_sealed_installation(
            project_path,
            module_state,
            remote=remote,
            minimum_version=minimum_version,
        )

    # The frozen proof carries exactly the protocol's verdict fields;
    # the cast bridges its read-only fields to the mutable protocol.
    return cast(SealedModuleProofProvider, _prove)
