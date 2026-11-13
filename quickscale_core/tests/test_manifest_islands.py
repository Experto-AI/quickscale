"""Tests for the manifest's ``islands`` section (SA391).

The section declares one custom-element island per entry: the tag the module
defines and the module-relative entry file that registers it.  The loader
validates the closed shape and the tag's ownership; ``quickscale check`` later
proves the entry file resolves inside the installed module.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from quickscale_core.manifest.loader import load_manifest, load_manifest_from_path
from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.manifest.schema import IslandDeclaration

_BASE = "name: blog\nversion: '1.0.0'\n"


def _load(islands: str):
    return load_manifest(_BASE + islands, "blog")


def test_absent_section_declares_no_islands() -> None:
    assert _load("").islands == ()


def test_valid_declaration_loads_in_order() -> None:
    manifest = _load(
        """
islands:
  - tag: qs-blog-plan-picker
    entry: islands/plan_picker.tsx
  - tag: qs-blog-reading-list
    entry: islands/reading_list.tsx
"""
    )

    assert manifest.islands == (
        IslandDeclaration(tag="qs-blog-plan-picker", entry="islands/plan_picker.tsx"),
        IslandDeclaration(tag="qs-blog-reading-list", entry="islands/reading_list.tsx"),
    )


def test_section_must_be_a_list() -> None:
    with pytest.raises(ManifestError, match="'islands' must be a list"):
        _load("islands:\n  tag: qs-blog-feed\n  entry: islands/feed.tsx\n")


def test_empty_section_is_refused() -> None:
    with pytest.raises(ManifestError, match="at least one island"):
        _load("islands: []\n")


def test_entry_must_be_a_mapping() -> None:
    with pytest.raises(ManifestError, match=r"islands\[0\] must be a mapping"):
        _load("islands:\n  - qs-blog-feed\n")


def test_unknown_key_is_refused() -> None:
    with pytest.raises(ManifestError, match="unknown key 'props'"):
        _load(
            """
islands:
  - tag: qs-blog-feed
    entry: islands/feed.tsx
    props:
      plan: pro
"""
        )


def test_missing_tag_is_refused() -> None:
    with pytest.raises(ManifestError, match="tag must be a non-empty"):
        _load("islands:\n  - entry: islands/feed.tsx\n")


@pytest.mark.parametrize(
    "tag",
    [
        "qsblogfeed",  # no hyphen: the browser never upgrades it
        "qs-Blog-feed",  # uppercase
        "qs-blog-",  # empty purpose after the module stem
    ],
)
def test_bad_tag_is_refused(tag: str) -> None:
    with pytest.raises(
        ManifestError, match="custom-element name|must start with|must name a purpose"
    ):
        _load(f"islands:\n  - tag: {tag}\n    entry: islands/feed.tsx\n")


def test_tag_must_carry_the_manifest_module_stem() -> None:
    with pytest.raises(ManifestError, match="must start with 'qs-blog-'"):
        _load("islands:\n  - tag: qs-crm-feed\n    entry: islands/feed.tsx\n")


def test_tag_stem_uses_the_declared_name_not_the_diagnostic_label() -> None:
    yaml_content = (
        "name: blog\nversion: '1.0.0'\n"
        "islands:\n  - tag: qs-crm-feed\n    entry: islands/feed.tsx\n"
    )

    with pytest.raises(ManifestError, match="must start with 'qs-blog-'"):
        load_manifest(yaml_content, "other-label")


def test_duplicate_tag_is_refused() -> None:
    with pytest.raises(ManifestError, match="duplicate tag 'qs-blog-feed'"):
        _load(
            """
islands:
  - tag: qs-blog-feed
    entry: islands/feed.tsx
  - tag: qs-blog-feed
    entry: islands/other.tsx
"""
        )


def test_missing_entry_is_refused() -> None:
    with pytest.raises(ManifestError, match="entry must be a non-empty"):
        _load("islands:\n  - tag: qs-blog-feed\n")


def test_absent_entry_file_is_not_refused_at_load() -> None:
    """The loader cannot know an installed module's file layout."""
    manifest = _load(
        "islands:\n  - tag: qs-blog-feed\n    entry: islands/missing.tsx\n"
    )

    assert manifest.islands[0].entry == "islands/missing.tsx"


def test_absolute_entry_is_refused() -> None:
    with pytest.raises(ManifestError, match="no leading slash"):
        _load("islands:\n  - tag: qs-blog-feed\n    entry: /islands/feed.tsx\n")


@pytest.mark.parametrize(
    "entry",
    [
        "../feed.tsx",
        "islands/../feed.tsx",
        "islands//feed.tsx",
        "islands/feed.tsx/",
        "islands/feed.tsx?raw",
        "islands/feed.tsx#top",
        "islands\\feed.tsx",
    ],
)
def test_escaping_or_malformed_entry_is_refused(entry: str) -> None:
    with pytest.raises(ManifestError):
        _load(f"islands:\n  - tag: qs-blog-feed\n    entry: {entry}\n")


def test_shipped_manifest_without_islands_still_loads() -> None:
    repo_root = Path(__file__).resolve().parent.parent.parent
    manifest = load_manifest_from_path(
        repo_root / "quickscale_modules" / "listings" / "module.yml"
    )

    assert manifest.islands == ()
