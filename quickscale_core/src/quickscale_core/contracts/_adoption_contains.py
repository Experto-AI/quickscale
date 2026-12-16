"""Text containment checks for generated-project contract adoption.

This sibling owns the check outcomes, the per-target result, and the
``contains`` / ``contains_any`` evaluation, so :mod:`adoption_checks` stays
below the repository file-size ceiling and names no text-matching mechanism
of its own.  The facade re-exports these names; other modules import them
here through the defining sibling only where the split-facade seam allows.
"""

from __future__ import annotations

from dataclasses import dataclass

from quickscale_core.manifest.schema import ContentCheckTarget

#: Outcomes of one content check.
CHECK_PASSED = "passed"
CHECK_FAILED = "failed"
CHECK_NOT_APPLICABLE = "not_applicable"

_PACKAGE_PLACEHOLDER = "{package}"


@dataclass(frozen=True)
class ContentCheckResult:
    """One content-check target's outcome.

    ``contains`` is the declared text (after ``{package}`` substitution) or
    ``None`` for non-text modes; ``toml_dependency`` names the Poetry
    dependency a TOML/lockstep target checks.  Both let the preflight defer
    a failure its pending write or sync can satisfy.  ``contains_any``
    carries every resolved alternative of an alternatives failure (with
    ``contains`` holding the first for single-text callers), so preflight
    can defer when a pending sync renders any one of them.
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
