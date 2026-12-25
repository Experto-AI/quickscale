"""Installed-module applicability for sealed-module contract steps.

These helpers are the shared rule the CLI admission, pending,
automatic and confirmed-recording consumers consult through
:mod:`quickscale_core.contracts.adoption_verification`, which
re-exports them so the facade import surface is unchanged.
"""

from __future__ import annotations

from collections.abc import Iterable

from quickscale_core.contracts._adoption_contains import (
    declares_other_mode,
    module_target_name,
)
from quickscale_core.contracts._adoption_modes import sealed_module_shape_problem
from quickscale_core.contracts.adoption_checks import check_applies
from quickscale_core.manifest import ProjectContractStep


def sealed_step_module(step: ProjectContractStep) -> str | None:
    """Return the module named by a well-formed sealed-module step.

    Every target under ``modules/<module>/`` must be a well-formed
    sealed target: no other mode, not optional, requiring exactly its
    module.  One malformed sibling keeps the whole step applicable, so
    its shape failure still refuses at every revision, installed or
    absent, before applicability — matching the check layer, which
    adjudicates malformed shapes first.
    """
    check = step.content_check
    if check is None or len(check.requires_modules) != 1:
        return None
    module_targets = [
        target
        for target in check.targets
        if module_target_name(target.path) is not None
    ]
    if not module_targets or not all(
        not declares_other_mode(target)
        and sealed_module_shape_problem(
            path=target.path,
            required_modules=check.requires_modules,
            optional=target.optional,
        )
        is None
        for target in module_targets
    ):
        return None
    return check.requires_modules[0]


def _is_well_formed_sealed_step(step: ProjectContractStep) -> bool:
    """Return whether the shared sealed shape recognizes this step."""
    return sealed_step_module(step) is not None


def step_applies_to_installed_modules(
    step: ProjectContractStep,
    installed_modules: Iterable[str],
) -> bool:
    """Return whether *step* applies to a project with *installed_modules*.

    A step with no content check always applies, as does a checked step
    while every module its check names in ``requires_modules`` is
    installed.  With a required module absent, only a well-formed
    sealed-module step becomes inapplicable: it is neither recordable
    nor pending-blocking until its module is embedded, when it becomes
    pending until proved.  Every other checked step keeps its existing
    reading — a host-target check reports not-applicable while its
    module is absent and still records — because its target is
    project-owned, not the absent module's sealed tree.
    """
    check = step.content_check
    if check is None or check_applies(check, installed_modules):
        return True
    return not _is_well_formed_sealed_step(step)


def applicable_project_steps(
    steps: Iterable[ProjectContractStep],
    installed_modules: Iterable[str],
) -> tuple[ProjectContractStep, ...]:
    """Return the steps applicable to a project with *installed_modules*."""
    installed = frozenset(installed_modules)
    return tuple(
        step for step in steps if step_applies_to_installed_modules(step, installed)
    )
