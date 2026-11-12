"""Declared module island tags and their project-wide rules.

``quickscale check`` reads a project's embedded module manifests and fails when
two installed modules declare the same custom-element tag: one tag names one
Vite entry, so a duplicate would let one module's element resolve to another
module's code.  It also proves each declared entry resolves to a file inside
the installed module, so a manifest cannot point the bundle at another
module's file or a path outside the project.

The loader owns the per-module shape and the ``qs-<module>-`` prefix; this
module owns the cross-module checks and reads only the manifests' declarations.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from quickscale_core.manifest.schema import ModuleManifest


@dataclass(frozen=True)
class IslandTagConflict:
    """Two different modules that declare the same island tag."""

    tag: str
    first_module: str
    second_module: str

    def describe(self) -> str:
        """Return one actionable sentence naming both modules and the tag."""
        return (
            f"modules '{self.first_module}' and '{self.second_module}' both "
            f"declare island tag '{self.tag}'"
        )


@dataclass(frozen=True)
class MissingIslandEntry:
    """One declared island whose entry is not a file inside its module."""

    module: str
    tag: str
    entry: str

    @property
    def project_path(self) -> str:
        """Return the entry path as it appears under the project root."""
        return f"modules/{self.module}/{self.entry}"

    def describe(self) -> str:
        """Return one actionable sentence naming the module, tag and path."""
        return (
            f"{self.project_path} (tag '{self.tag}') does not resolve to a "
            "file inside the module"
        )


def declared_islands(manifest: ModuleManifest) -> tuple[str, ...]:
    """Return the island tags a manifest declares, in declaration order."""
    return tuple(island.tag for island in manifest.islands)


def find_island_tag_conflicts(
    declared: Mapping[str, Iterable[str]],
) -> list[IslandTagConflict]:
    """Return every tag that two different modules declare.

    Modules are visited in name order and a tag stays owned by its first
    declarer, so the result is deterministic and a third declarer conflicts
    with the owner without repeating the first pair.
    """
    owners: dict[str, str] = {}
    conflicts: list[IslandTagConflict] = []
    seen: set[tuple[str, str, str]] = set()
    for module in sorted(declared):
        for tag in declared[module]:
            owner = owners.get(tag)
            if owner is None:
                owners[tag] = module
                continue
            if owner == module:
                continue
            key = (tag, owner, module)
            if key in seen:
                continue
            seen.add(key)
            conflicts.append(IslandTagConflict(tag, owner, module))
    return conflicts


def missing_island_entries(
    project_path: Path, manifests: Mapping[str, ModuleManifest]
) -> list[MissingIslandEntry]:
    """Return every declared island whose entry does not resolve inside it.

    Modules are visited in name order so the report is deterministic.  A
    symlink that leaves the module directory is reported like an absent file:
    the Vite entry and the element would otherwise be owned by a file the
    module does not contain.
    """
    missing: list[MissingIslandEntry] = []
    for module_name in sorted(manifests):
        module_path = (project_path / "modules" / module_name).resolve()
        for island in manifests[module_name].islands:
            entry_path = (module_path / island.entry).resolve()
            if not entry_path.is_file() or not entry_path.is_relative_to(module_path):
                missing.append(
                    MissingIslandEntry(
                        module=module_name,
                        tag=island.tag,
                        entry=island.entry,
                    )
                )
    return missing


__all__ = [
    "IslandTagConflict",
    "MissingIslandEntry",
    "declared_islands",
    "find_island_tag_conflicts",
    "missing_island_entries",
]
