"""Declared module URL mounts and their overlap rule.

``quickscale check`` reads a project's embedded module manifests and reports
two *different* modules whose declared URL mounts overlap.  Module Conventions
rule 7 makes the manifest's ``url_includes`` (and orgs' pre-home variant) the
only place a module declares a mount, and rule 41 makes a URL prefix the
property of one module: one module may chain several include targets under
one prefix, the identical ``(prefix, target)`` pair from two modules merges,
and a different module may repeat any pair the prefix's first declarer already
contributes.  A module conflicts when it adds a new target under another
module's prefix, or when one module's prefix is nested inside another
module's prefix, because a nested mount would be shadowed by the outer
module's URLconf.

The declaration forms covered here are the ones shipped manifests use: a
``static`` projection's value and every branch of a ``conditional`` one,
plus each projection's declared ``default``.  A ``direct`` or ``computed`` URL
projection contributes only its declared default, because its value comes
from a project's options rather than from the manifest.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from quickscale_core.manifest.derivation import (
    WiringProjection,
    build_schema_from_manifest,
)
from quickscale_core.manifest.schema import ModuleManifest


#: The wiring fields that mount a module at a path prefix, in URLconf order.
_PRE_HOME_FIELD = "pre_home_url_includes"
_POST_HOME_FIELD = "url_includes"


def _prefix_segments(prefix: str) -> tuple[str, ...]:
    """Split a declared mount into path segments for overlap comparison.

    A trailing slash is the Django path form, so ``blog/`` and ``blog`` name
    the same mount.  An empty mount yields no segments and therefore overlaps
    every other mount, as a project-root mount would.
    """
    return tuple(segment for segment in prefix.strip("/").split("/") if segment)


def _is_segment_prefix(first: tuple[str, ...], second: tuple[str, ...]) -> bool:
    """Return whether *first* is a path-segment prefix of *second*."""
    return len(first) <= len(second) and second[: len(first)] == first


@dataclass(frozen=True)
class UrlPrefixOverlap:
    """Two different modules whose declared URL mounts overlap."""

    first_module: str
    first_prefix: str
    second_module: str
    second_prefix: str

    @property
    def same_prefix(self) -> bool:
        """Return whether both modules declare the same mount."""
        return _prefix_segments(self.first_prefix) == _prefix_segments(
            self.second_prefix
        )

    def describe(self) -> str:
        """Return one actionable sentence naming both modules and mounts."""
        if self.same_prefix:
            return (
                f"modules '{self.first_module}' and '{self.second_module}' both "
                f"mount URL prefix '{self.first_prefix}' with different include "
                "targets"
            )
        return (
            f"modules '{self.first_module}' ('{self.first_prefix}') and "
            f"'{self.second_module}' ('{self.second_prefix}') declare "
            "overlapping URL prefixes"
        )


def _as_items(value: Any) -> list[Any]:
    """Return a projection contribution's items, or nothing for a non-list."""
    if isinstance(value, (list, tuple)):
        return list(value)
    return []


def _projection_url_pairs(projection: WiringProjection) -> list[tuple[str, str]]:
    """Return every ``(prefix, target)`` pair a URL projection can contribute."""
    contributions: list[Any] = []
    if projection.derivation_type == "static":
        contributions.extend(
            _as_items(projection.expression.get("value", projection.default))
        )
    elif projection.derivation_type == "conditional":
        branches = projection.expression.get("branches", {})
        if isinstance(branches, Mapping):
            for branch in branches.values():
                contributions.extend(_as_items(branch))
        contributions.extend(_as_items(projection.default))
    else:
        # ``direct`` and ``computed`` values come from a project's options; a
        # manifest still declares the contribution it falls back to.
        contributions.extend(_as_items(projection.default))

    pairs: list[tuple[str, str]] = []
    for item in contributions:
        # The manifest loader validates every URL contribution as a
        # ``[route, include]`` pair of strings before a manifest is returned.
        prefix, target = item
        pairs.append((str(prefix), str(target)))
    return pairs


def declared_url_includes(manifest: ModuleManifest) -> tuple[tuple[str, str], ...]:
    """Return the URL include pairs a manifest declares, in URLconf order.

    Pre-home includes come before post-home includes, matching the managed
    URLconf composition, and each field preserves its projection order.
    ``spa_routes`` are React shell route regexes, not path mounts, and are
    excluded.
    """
    schema = build_schema_from_manifest(
        manifest_name=manifest.name,
        wiring_projections=manifest.wiring_projections,
        derived_settings=manifest.derived_settings,
        option_derivations=manifest.option_derivations,
    )
    pre_home: list[tuple[str, str]] = []
    post_home: list[tuple[str, str]] = []
    for projection in schema.get_all_wiring_projections():
        if projection.wiring_field == _PRE_HOME_FIELD:
            pre_home.extend(_projection_url_pairs(projection))
        elif projection.wiring_field == _POST_HOME_FIELD:
            post_home.extend(_projection_url_pairs(projection))
    return tuple(pre_home + post_home)


def _same_prefix_conflicts(
    modules: list[str],
    includes: Mapping[str, tuple[tuple[str, str], ...]],
) -> list[UrlPrefixOverlap]:
    """Apply the managed URLconf's pair-level prefix ownership rule.

    Mirrors ``collect_url_wiring``: modules are visited in name order, the
    first module to declare a prefix owns it, an identical ``(prefix, target)``
    pair from a later module merges, and a later module's new target under an
    owned prefix conflicts with the owner.
    """
    owners: dict[str, str] = {}
    seen_pairs: set[tuple[str, str]] = set()
    conflicts: set[tuple[str, str, str]] = set()
    for module in modules:
        for prefix, target in includes[module]:
            pair = (prefix, target)
            owner = owners.get(prefix)
            if owner is None:
                owners[prefix] = module
            elif owner != module and pair not in seen_pairs:
                conflicts.add((owner, module, prefix))
            seen_pairs.add(pair)
    return [
        UrlPrefixOverlap(first, prefix, second, prefix)
        for first, second, prefix in sorted(conflicts)
    ]


def _nested_prefix_conflicts(
    modules: list[str],
    includes: Mapping[str, tuple[tuple[str, str], ...]],
) -> list[UrlPrefixOverlap]:
    """Return cross-module mounts where one prefix nests inside another's."""
    prefixes = {
        module: sorted({prefix for prefix, _ in includes[module]}) for module in modules
    }
    conflicts: set[tuple[str, str, str, str]] = set()
    for index, first_module in enumerate(modules):
        for second_module in modules[index + 1 :]:
            for first_prefix in prefixes[first_module]:
                first_segments = _prefix_segments(first_prefix)
                for second_prefix in prefixes[second_module]:
                    second_segments = _prefix_segments(second_prefix)
                    if first_segments == second_segments:
                        continue
                    if _is_segment_prefix(
                        first_segments, second_segments
                    ) or _is_segment_prefix(second_segments, first_segments):
                        conflicts.add(
                            (
                                first_module,
                                first_prefix,
                                second_module,
                                second_prefix,
                            )
                        )
    return [UrlPrefixOverlap(*conflict) for conflict in sorted(conflicts)]


def find_url_prefix_overlaps(
    declared: Mapping[str, Iterable[tuple[str, str]]],
) -> list[UrlPrefixOverlap]:
    """Return every overlap between two different modules' declared mounts.

    Same-prefix conflicts follow the managed URLconf's pair-level merge rule;
    nested-prefix conflicts follow the one-module-per-prefix rule.  The result
    is deterministic: same-prefix conflicts first, then nested conflicts, each
    ordered by module name and prefix.
    """
    modules = sorted(declared)
    includes = {
        module: tuple((str(prefix), str(target)) for prefix, target in declared[module])
        for module in modules
    }
    return _same_prefix_conflicts(modules, includes) + _nested_prefix_conflicts(
        modules, includes
    )


__all__ = [
    "UrlPrefixOverlap",
    "declared_url_includes",
    "find_url_prefix_overlaps",
]
