"""Tests for declared module island tags and their project-wide rules."""

from __future__ import annotations

from pathlib import Path

from quickscale_core.islands import (
    IslandTagConflict,
    MissingIslandEntry,
    declared_islands,
    find_island_tag_conflicts,
    missing_island_entries,
)
from quickscale_core.manifest.schema import IslandDeclaration, ModuleManifest


def _manifest(name: str, *tags: str) -> ModuleManifest:
    """Build a manifest carrying one island per tag."""
    return ModuleManifest(
        name=name,
        version="0.90.0",
        islands=tuple(
            IslandDeclaration(tag=tag, entry=f"islands/{tag}.tsx") for tag in tags
        ),
    )


class TestDeclaredIslands:
    """A manifest's island tags are returned in declaration order."""

    def test_tags_keep_declaration_order(self) -> None:
        manifest = _manifest("blog", "qs-blog-feed", "qs-blog-calendar")

        assert declared_islands(manifest) == ("qs-blog-feed", "qs-blog-calendar")

    def test_absent_islands_yield_no_tags(self) -> None:
        assert declared_islands(ModuleManifest(name="blog", version="0.90.0")) == ()


class TestIslandTagConflicts:
    """One tag may be declared by only one installed module."""

    def test_one_module_each_passes(self) -> None:
        declared = {
            "blog": ["qs-blog-feed"],
            "crm": ["qs-crm-stats"],
        }

        assert find_island_tag_conflicts(declared) == []

    def test_two_modules_declaring_one_tag_conflict(self) -> None:
        declared = {
            "blog-a": ["qs-blog-feed"],
            "blog-b": ["qs-blog-feed"],
        }

        assert find_island_tag_conflicts(declared) == [
            IslandTagConflict("qs-blog-feed", "blog-a", "blog-b")
        ]

    def test_conflict_names_the_first_declarer_once_for_a_third_module(self) -> None:
        declared = {
            "blog-a": ["qs-blog-feed"],
            "blog-b": ["qs-blog-feed"],
            "blog-c": ["qs-blog-feed"],
        }

        conflicts = find_island_tag_conflicts(declared)

        assert [conflict.describe() for conflict in conflicts] == [
            "modules 'blog-a' and 'blog-b' both declare island tag 'qs-blog-feed'",
            "modules 'blog-a' and 'blog-c' both declare island tag 'qs-blog-feed'",
        ]


class TestMissingIslandEntries:
    """A declared entry must resolve to a file inside the installed module."""

    def test_present_entry_is_accepted(self, tmp_path: Path) -> None:
        entry = tmp_path / "modules" / "blog" / "islands" / "qs-blog-feed.tsx"
        entry.parent.mkdir(parents=True)
        entry.write_text("export {};\n")
        manifests = {"blog": _manifest("blog", "qs-blog-feed")}

        assert missing_island_entries(tmp_path, manifests) == []

    def test_absent_entry_is_reported(self, tmp_path: Path) -> None:
        (tmp_path / "modules" / "blog").mkdir(parents=True)
        manifests = {"blog": _manifest("blog", "qs-blog-feed")}

        assert missing_island_entries(tmp_path, manifests) == [
            MissingIslandEntry(
                module="blog",
                tag="qs-blog-feed",
                entry="islands/qs-blog-feed.tsx",
            )
        ]

    def test_entry_symlink_outside_the_module_is_reported(self, tmp_path: Path) -> None:
        module_path = tmp_path / "modules" / "blog"
        module_path.mkdir(parents=True)
        outside = tmp_path / "qs-blog-feed.tsx"
        outside.write_text("export {};\n")
        (module_path / "islands").symlink_to(tmp_path)
        manifests = {"blog": _manifest("blog", "qs-blog-feed")}

        missing = missing_island_entries(tmp_path, manifests)

        assert [entry.tag for entry in missing] == ["qs-blog-feed"]
        assert "does not resolve to a file inside the module" in missing[0].describe()
