"""Content/hash verification for generated-project contract adoption (SA336c).

A ``manual`` project-contract step names a user-owned generated file the
operator edits.  Its declared ``content_check`` says how a verifier can prove
that the project actually carries the change: the target path plus text it
must contain or its SHA-256 digest.  The CLI adoption recorder evaluates these
checks before it records a step, so a project cannot claim a manual adoption
while the file is unchanged or the target is absent.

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

from quickscale_core.manifest.schema import ContractContentCheck, ProjectContractStep

#: Outcomes of one content check.
CHECK_PASSED = "passed"
CHECK_FAILED = "failed"
CHECK_NOT_APPLICABLE = "not_applicable"

_PACKAGE_PLACEHOLDER = "{package}"
_ALLOWED_PLACEHOLDERS = frozenset({"package"})


@dataclass(frozen=True)
class ContentCheckResult:
    """The outcome of applying one step's content check to a project.

    Attributes:
        step_id: The declared step the check belongs to.
        path: The project-relative target, or the declared path when it could
            not be resolved.
        outcome: :data:`CHECK_PASSED`, :data:`CHECK_FAILED`, or
            :data:`CHECK_NOT_APPLICABLE`.
        reason: Human-readable failure detail; empty when the check passed or
            did not apply.
    """

    step_id: str
    path: str
    outcome: str
    reason: str = ""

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


def check_contract_content(
    step: ProjectContractStep,
    project_path: Path,
    *,
    package: str | None,
    installed_modules: Iterable[str] = (),
) -> ContentCheckResult:
    """Evaluate one step's content check against *project_path*.

    A step without a check fails: a manual adoption is only meaningful when
    its target can be verified.  A check whose ``requires_modules`` are not
    installed does not apply and is reported as such instead of failing.
    """
    check = step.content_check
    if check is None:
        return ContentCheckResult(
            step_id=step.id,
            path="",
            outcome=CHECK_FAILED,
            reason="declares no content/hash check",
        )

    declared_path = check.path
    if not check_applies(check, installed_modules):
        return ContentCheckResult(
            step_id=step.id,
            path=declared_path,
            outcome=CHECK_NOT_APPLICABLE,
        )

    relative_path = _expand_check_path(check.path, package)
    if relative_path is None:
        return ContentCheckResult(
            step_id=step.id,
            path=declared_path,
            outcome=CHECK_FAILED,
            reason="target path cannot be resolved for this project",
        )

    target = _safe_project_target(project_path, relative_path)
    if target is None:
        return ContentCheckResult(
            step_id=step.id,
            path=declared_path,
            outcome=CHECK_FAILED,
            reason="target path leaves the project",
        )

    try:
        data = target.read_bytes()
    except FileNotFoundError:
        return ContentCheckResult(
            step_id=step.id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason="target is missing",
        )
    except OSError as error:
        return ContentCheckResult(
            step_id=step.id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason=f"target could not be read: {error}",
        )

    if check.sha256 is not None:
        digest = hashlib.sha256(data).hexdigest()
        if digest != check.sha256.lower():
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="target digest does not match the declared sha256",
            )
    elif check.contains is not None:
        contains = check.contains
        if _PACKAGE_PLACEHOLDER in contains:
            if not isinstance(package, str) or not package:
                return ContentCheckResult(
                    step_id=step.id,
                    path=relative_path,
                    outcome=CHECK_FAILED,
                    reason="declared text cannot be resolved for this project",
                )
            contains = contains.replace(_PACKAGE_PLACEHOLDER, package)
        text = data.decode("utf-8", errors="replace")
        if contains not in text:
            return ContentCheckResult(
                step_id=step.id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="target does not contain the declared text",
            )

    return ContentCheckResult(step_id=step.id, path=relative_path, outcome=CHECK_PASSED)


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
        check_contract_content(
            step,
            project_path,
            package=package,
            installed_modules=installed_modules,
        )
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
