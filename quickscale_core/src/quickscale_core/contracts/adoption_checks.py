"""Content/hash verification for generated-project contract adoption (SA336c).

A ``manual`` project-contract step names user-owned generated files the
operator edits.  Its declared ``content_check`` says how a verifier can prove
that the project actually carries the change: each target path plus text it
must contain or its SHA-256 digest.  A step may name several targets
(SA336c1), so a check that spans a lane — the tenant-isolation tests, the
Makefile target, the CI job, and the production settings — passes only when
every applicable target verifies.  The CLI adoption recorder evaluates these
checks before it records a step, so a project cannot claim a manual adoption
while a target is unchanged, missing, or absent.

A check may declare ``requires_modules``: it applies only while the project
installs every named module.  The orgs tenant-isolation lane uses this, so a
project without orgs is not asked to carry the lane while a project with orgs
must carry it.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from string import Formatter

from quickscale_core.manifest.schema import (
    ContentCheckTarget,
    ContractContentCheck,
    ProjectContractStep,
)

#: Outcomes of one content check.
CHECK_PASSED = "passed"
CHECK_FAILED = "failed"
CHECK_NOT_APPLICABLE = "not_applicable"

_PACKAGE_PLACEHOLDER = "{package}"
_ALLOWED_PLACEHOLDERS = frozenset({"package"})


@dataclass(frozen=True)
class ContentCheckResult:
    """The outcome of applying one target of a step's content check.

    Attributes:
        step_id: The declared step the check belongs to.
        path: The project-relative target, or the declared path when it could
            not be resolved.
        outcome: :data:`CHECK_PASSED`, :data:`CHECK_FAILED`, or
            :data:`CHECK_NOT_APPLICABLE`.
        reason: Human-readable failure detail; empty when the check passed or
            did not apply.
        contains: The declared text the target must contain, after
            ``{package}`` substitution; ``None`` for a digest target or an
            unresolvable placeholder.  The preflight uses it to defer a
            failing region check only when the rendered region body actually
            carries the required text.
    """

    step_id: str
    path: str
    outcome: str
    reason: str = ""
    contains: str | None = None

    @property
    def passed(self) -> bool:
        """Return whether the check passed or does not apply."""
        return self.outcome != CHECK_FAILED

    @property
    def applicable(self) -> bool:
        """Return whether the project was required to carry the check."""
        return self.outcome != CHECK_NOT_APPLICABLE


def _expand_check_path(check_path: str, package: str | None) -> str | None:
    """Return the project-relative target, or ``None`` when it cannot resolve.

    ``{package}`` is the only supported placeholder.  Any other place is
    refused rather than silently compared as literal text.
    """
    placeholders = {
        field
        for _, field, _, _ in Formatter().parse(check_path)
        if field is not None and field != ""
    }
    if not placeholders <= _ALLOWED_PLACEHOLDERS:
        return None
    if _PACKAGE_PLACEHOLDER in check_path:
        if not isinstance(package, str) or not package:
            return None
        return check_path.replace(_PACKAGE_PLACEHOLDER, package)
    return check_path


def _expand_contains(contains: str | None, package: str | None) -> str | None:
    """Return the expected text with ``{package}`` substituted, or ``None``."""
    if contains is None:
        return None
    if _PACKAGE_PLACEHOLDER not in contains:
        return contains
    if not isinstance(package, str) or not package:
        return None
    return contains.replace(_PACKAGE_PLACEHOLDER, package)


def _safe_project_target(project_path: Path, relative_path: str) -> Path | None:
    """Return the target under *project_path*, or ``None`` when it escapes it."""
    candidate = PurePosixPath(relative_path)
    if candidate.is_absolute():
        return None
    if any(part in {"", ".", ".."} for part in candidate.parts):
        return None
    if "\\" in relative_path:
        return None
    root = project_path.resolve()
    target = (root / Path(*candidate.parts)).resolve()
    if target != root and root not in target.parents:
        return None
    return target


def check_applies(
    check: ContractContentCheck, installed_modules: Iterable[str]
) -> bool:
    """Return whether *check* applies to a project with these modules."""
    if not check.requires_modules:
        return True
    return set(check.requires_modules) <= set(installed_modules)


def _check_target(
    step: ProjectContractStep,
    target: ContentCheckTarget,
    project_path: Path,
    *,
    package: str | None,
) -> ContentCheckResult:
    """Apply one declared target to the project."""
    declared_path = target.path
    relative_path = _expand_check_path(declared_path, package)
    if relative_path is None:
        return ContentCheckResult(
            step_id=step.id,
            path=declared_path,
            outcome=CHECK_FAILED,
            reason="target path cannot be resolved for this project",
            contains=_expand_contains(target.contains, package),
        )

    resolved = _safe_project_target(project_path, relative_path)
    if resolved is None:
        return ContentCheckResult(
            step_id=step.id,
            path=declared_path,
            outcome=CHECK_FAILED,
            reason="target path leaves the project",
            contains=_expand_contains(target.contains, package),
        )

    contains = _expand_contains(target.contains, package)
    try:
        data = resolved.read_bytes()
    except FileNotFoundError:
        return ContentCheckResult(
            step_id=step.id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason="target is missing",
            contains=contains,
        )
    except OSError as error:
        return ContentCheckResult(
            step_id=step.id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason=f"target could not be read: {error}",
            contains=contains,
        )

    if target.sha256 is not None:
        digest = hashlib.sha256(data).hexdigest()
        if digest != target.sha256.lower():
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="target digest does not match the declared sha256",
            )
        return ContentCheckResult(
            step_id=step.id, path=relative_path, outcome=CHECK_PASSED
        )

    if target.contains is not None:
        if contains is None:
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="declared text cannot be resolved for this project",
            )
        text = data.decode("utf-8", errors="replace")
        if contains not in text:
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="target does not contain the declared text",
                contains=contains,
            )

    return ContentCheckResult(
        step_id=step.id,
        path=relative_path,
        outcome=CHECK_PASSED,
        contains=contains,
    )


def check_contract_content(
    step: ProjectContractStep,
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
) -> tuple[ContentCheckResult, ...]:
    """Evaluate every target of one step's content check against *project_path*.

    Returns one result per declared target, in declaration order, so a
    multi-target check reports each file that still fails.  A step without a
    check fails with one result, and a check whose ``requires_modules`` are
    not installed returns one not-applicable result instead of failing.
    """
    check = step.content_check
    if check is None or not check.targets:
        return (
            ContentCheckResult(
                step_id=step.id,
                path="",
                outcome=CHECK_FAILED,
                reason="declares no content/hash check",
            ),
        )

    if not check_applies(check, installed_modules):
        return (
            ContentCheckResult(
                step_id=step.id,
                path=check.targets[0].path,
                outcome=CHECK_NOT_APPLICABLE,
            ),
        )

    return tuple(
        _check_target(step, target, project_path, package=package)
        for target in check.targets
    )


def check_manual_step_contents(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
    adopted_steps: Iterable[str] = (),
    include_adopted_module_checks: bool = False,
) -> tuple[ContentCheckResult, ...]:
    """Evaluate every unadopted manual step's content check.

    The adopted set is skipped: once a step is recorded, a later edit to its
    target is ordinary drift, not an adoption gap.  With
    *include_adopted_module_checks*, an adopted step whose check declares
    ``requires_modules`` is evaluated anyway: a module-scoped check guards a
    safety contract that can be absent while the id is recorded, such as the
    orgs tenant-isolation lane.  Informational and mechanical steps have no
    content check and are ignored.
    """
    adopted = set(adopted_steps)
    return tuple(
        result
        for step in steps
        if step.step_class == "manual"
        and (
            step.id not in adopted
            or (
                include_adopted_module_checks
                and step.content_check is not None
                and bool(step.content_check.requires_modules)
            )
        )
        for result in check_contract_content(
            step,
            project_path,
            package=package,
            installed_modules=installed_modules,
        )
    )


def failed_content_checks(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
    adopted_steps: Iterable[str] = (),
    include_adopted_module_checks: bool = False,
) -> tuple[ContentCheckResult, ...]:
    """Return only the checks that failed for the project."""
    return tuple(
        result
        for result in check_manual_step_contents(
            steps,
            project_path,
            package=package,
            installed_modules=installed_modules,
            adopted_steps=adopted_steps,
            include_adopted_module_checks=include_adopted_module_checks,
        )
        if not result.passed
    )


def recorded_content_check_failures(
    steps: Iterable[ProjectContractStep],
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
    adopted_steps: Iterable[str] = (),
) -> tuple[ContentCheckResult, ...]:
    """Return adopted manual steps whose content check no longer verifies.

    ``quickscale status`` uses this to report a recorded step whose targets
    changed after its adoption (SA336c1).  The step stays recorded; the
    report makes the drift visible instead of treating ledger membership as
    proof.  A check whose ``requires_modules`` are not installed does not
    apply and is not reported.
    """
    adopted = set(adopted_steps)
    return tuple(
        result
        for step in steps
        if step.step_class == "manual" and step.id in adopted
        for result in check_contract_content(
            step,
            project_path,
            package=package,
            installed_modules=installed_modules,
        )
        if not result.passed
    )
