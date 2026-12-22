"""Text containment checks for generated-project contract adoption.

This sibling owns the check outcomes, the per-target result, and the
``contains`` / ``contains_any`` evaluation, so :mod:`adoption_checks` stays
below the repository file-size ceiling and names no text-matching mechanism
of its own.  The facade re-exports these names; other modules import them
here through the defining sibling only where the split-facade seam allows.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from string import Formatter

from quickscale_core.contracts._adoption_modes import (
    SealedModuleProofProvider,
    managed_region_problem,
    sealed_module_problem,
    sealed_module_shape_problem,
)
from quickscale_core.manifest.schema import ContentCheckTarget

#: Outcomes of one content check.
CHECK_PASSED = "passed"
CHECK_FAILED = "failed"
CHECK_NOT_APPLICABLE = "not_applicable"

_PACKAGE_PLACEHOLDER = "{package}"

_ALLOWED_PLACEHOLDERS = frozenset({"package"})


@dataclass(frozen=True)
class ContentCheckResult:
    """One content-check target's outcome.

    ``contains`` is the declared text (after ``{package}`` substitution) or
    ``None`` for non-text modes; ``toml_dependency`` names the Poetry
    dependency a TOML/lockstep target checks.  Both let the preflight defer
    a failure its pending write or sync can satisfy.  ``contains_any``
    carries every resolved alternative of an alternatives failure (with
    ``contains`` holding the first for single-text callers), so preflight
    can defer when a pending sync renders any one of them.  A
    ``managed_region`` failure carries neither field and is never
    deferred to a region sync.
    """

    step_id: str
    path: str
    outcome: str
    reason: str = ""
    contains: str | None = None
    toml_dependency: str | None = None
    contains_any: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        """Return whether the check passed or does not apply."""
        return self.outcome != CHECK_FAILED

    @property
    def applicable(self) -> bool:
        """Return whether the project was required to carry the check."""
        return self.outcome != CHECK_NOT_APPLICABLE


def expand_contains(contains: str | None, package: str | None) -> str | None:
    """Return the expected text with ``{package}`` substituted, or ``None``."""
    if contains is None:
        return None
    if _PACKAGE_PLACEHOLDER not in contains:
        return contains
    if not isinstance(package, str) or not package:
        return None
    return contains.replace(_PACKAGE_PLACEHOLDER, package)


def expand_contains_any(
    alternatives: tuple[str, ...] | None, package: str | None
) -> tuple[str, ...] | None:
    """Return the resolvable alternatives with ``{package}`` substituted.

    An alternative that names ``{package}`` cannot resolve without a
    package; it drops out rather than failing the alternatives that can
    resolve, and ``None`` means no alternative could resolve.
    """
    if alternatives is None:
        return None
    expanded: list[str] = []
    for alternative in alternatives:
        text = expand_contains(alternative, package)
        if text is not None:
            expanded.append(text)
    return tuple(expanded) or None


def contains_result(
    step_id: str,
    target: ContentCheckTarget,
    data: bytes,
    relative_path: str,
    contains: str | None,
    contains_any: tuple[str, ...] | None = None,
) -> ContentCheckResult | None:
    """Return the failure when no declared text alternative is present."""
    if target.contains is None and target.contains_any is None:
        return None
    alternatives = contains_any if target.contains_any is not None else None
    if alternatives is not None:
        if not alternatives:
            return ContentCheckResult(
                step_id=step_id,
                path=relative_path,
                outcome=CHECK_FAILED,
                reason="declared text cannot be resolved for this project",
            )
        expected: tuple[str, ...] = alternatives
    elif contains is None:
        return ContentCheckResult(
            step_id=step_id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason="declared text cannot be resolved for this project",
        )
    else:
        expected = (contains,)
    text = data.decode("utf-8", errors="replace")
    # A user-owned file may be checked out with CRLF endings; normalize the
    # pair.  A bare CR is not a line separator to Docker or Git, so it must
    # not manufacture a rule boundary the file's readers do not see.
    text = text.replace("\r\n", "\n")
    if not any(alternative in text for alternative in expected):
        return ContentCheckResult(
            step_id=step_id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason=(
                "target does not contain any of the declared texts"
                if len(expected) > 1
                else "target does not contain the declared text"
            ),
            contains=expected[0],
            contains_any=expected if target.contains_any is not None else (),
        )
    return None


def expand_check_path(check_path: str, package: str | None) -> str | None:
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


def module_target_name(path: str) -> str | None:
    """Return the installed module a ``modules/<name>/...`` target names."""
    parts = path.split("/")
    return parts[1] if len(parts) >= 3 and parts[:1] == ["modules"] else None


def declares_other_mode(target: ContentCheckTarget) -> bool:
    """Return whether *target* declares any mode other than sealed-module."""
    return any(
        mode is not None
        for mode in (
            target.contains,
            target.contains_any,
            target.sha256,
            target.logging_handlers_require_filter,
            target.manifest_enabled_setting,
            target.manifest_dependency,
            target.python_ast_contains,
            target.package_call,
            target.managed_region,
            target.managed_region_contains,
            target.toml_dependency,
            target.toml_lockstep_dependency,
            target.yaml_path,
            target.yaml_equals,
        )
    )


def sealed_module_shape_failure(
    step_id: str,
    target: ContentCheckTarget,
    relative_path: str,
    *,
    required_modules: Sequence[str],
) -> ContentCheckResult | None:
    """Return the shape refusal for a malformed sealed-module target.

    ``None`` means the target declares another mode (its own reading
    applies) or its sealed shape is well-formed.  Shape failures are
    adjudicated before applicability, so a wrongly required or optional
    sealed target fails even when its declared modules are absent.
    """
    if declares_other_mode(target):
        return None
    problem = sealed_module_shape_problem(
        path=relative_path,
        required_modules=required_modules,
        optional=target.optional,
    )
    if problem is None:
        return None
    return ContentCheckResult(
        step_id=step_id, path=target.path, outcome=CHECK_FAILED, reason=problem
    )


def malformed_sealed_results(
    step_id: str,
    targets: Iterable[ContentCheckTarget],
    *,
    package: str | None,
    required_modules: Sequence[str],
) -> tuple[ContentCheckResult, ...]:
    """Return shape failures for malformed sealed-module targets, in order.

    A well-formed sealed step whose module is absent stays
    not-applicable; only a malformed shape (optional, or required by
    anything other than exactly its target module) fails here, before
    the applicability short-circuit can report it passing.
    """
    failures: list[ContentCheckResult] = []
    for target in targets:
        relative_path = expand_check_path(target.path, package)
        if relative_path is None or module_target_name(relative_path) is None:
            continue
        failure = sealed_module_shape_failure(
            step_id,
            target,
            relative_path,
            required_modules=required_modules,
        )
        if failure is not None:
            failures.append(failure)
    return tuple(failures)


def sealed_module_result(
    step_id: str,
    target: ContentCheckTarget,
    relative_path: str,
    *,
    required_modules: Sequence[str],
    minimum_version: str,
    prove: SealedModuleProofProvider | None,
) -> ContentCheckResult:
    """Return the sealed-module verdict for one modaless module target.

    The proof decides the whole installed tree, so the verdict never
    depends on the named file's own text: an unchanged sealed tree
    proves delivery after an upstream helper rename, while a stale,
    edited, wrongly required, optional or older-sealed target fails.
    """
    problem = sealed_module_problem(
        path=relative_path,
        required_modules=required_modules,
        optional=target.optional,
        minimum_version=minimum_version,
        prove=prove,
    )
    if problem is None:
        return ContentCheckResult(
            step_id=step_id, path=relative_path, outcome=CHECK_PASSED
        )
    return ContentCheckResult(
        step_id=step_id,
        path=relative_path,
        outcome=CHECK_FAILED,
        reason=problem,
    )


def managed_region_result(
    step_id: str,
    target: ContentCheckTarget,
    data: bytes,
    relative_path: str,
    package: str | None,
) -> ContentCheckResult | None:
    """Return the managed-region verdict for one target, or ``None``.

    The failure carries no ``contains``/``contains_any`` alternatives, so
    preflight never defers it to a pending region sync.
    """
    if target.managed_region is None and target.managed_region_contains is None:
        return None
    if target.managed_region is None or target.managed_region_contains is None:
        return ContentCheckResult(
            step_id=step_id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason=(
                "'managed_region' and 'managed_region_contains' must be "
                "declared together"
            ),
        )
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return ContentCheckResult(
            step_id=step_id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason="target is not valid UTF-8",
        )
    expected = expand_contains(target.managed_region_contains, package)
    if expected is None:
        return ContentCheckResult(
            step_id=step_id,
            path=relative_path,
            outcome=CHECK_FAILED,
            reason="declared managed-region text cannot be resolved for this project",
        )
    problem = managed_region_problem(text, target.managed_region, expected)
    if problem is None:
        return ContentCheckResult(
            step_id=step_id, path=relative_path, outcome=CHECK_PASSED
        )
    return ContentCheckResult(
        step_id=step_id,
        path=relative_path,
        outcome=CHECK_FAILED,
        reason=problem,
    )
