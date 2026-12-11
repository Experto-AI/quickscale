"""Host checks for the generated-page PNG lane.

These tests need neither Docker nor a browser.  They prove that every
committed page reference detects a seeded pixel drift, that the reference set
covers the rendered page list, that the fixture's footer year is stable, and
that regeneration is refused outside the pinned image.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from tests.kit_png_snapshots import (
    MAX_DIFF_PIXEL_RATIO,
    PINNED_IMAGE_FILE,
    SnapshotUpdateRefused,
    compare_pngs,
    ensure_pinned_environment,
    read_pinned_image,
)
from tests.theme_page_snapshots import (
    PAGE_SNAPSHOT_DIR,
    PAGE_SNAPSHOT_NAMES,
    THEME_PAGES,
    expected_page_references,
    page_reference_path,
)
from tests.visual.capture_pages import main as capture_pages_main


def _seed_drift(source: Path, destination: Path) -> None:
    """Repaint an eighth of the image in the inverse colour of its centre."""
    with Image.open(source) as image:
        mutated = image.convert("RGBA")
    width, height = mutated.size
    block_width = max(1, width // 8)
    block_height = max(1, height // 8)
    left = (width - block_width) // 2
    top = (height - block_height) // 2
    centre = mutated.getpixel((width // 2, height // 2))
    replacement = tuple(255 - channel for channel in centre[:3]) + (255,)
    for x in range(left, left + block_width):
        for y in range(top, top + block_height):
            mutated.putpixel((x, y), replacement)
    mutated.save(destination)


def test_page_reference_set_matches_the_manifest() -> None:
    on_disk = {path.name for path in PAGE_SNAPSHOT_DIR.glob("*.png")}
    assert on_disk == set(expected_page_references())


def test_every_page_reference_detects_a_seeded_drift(tmp_path: Path) -> None:
    for reference in sorted(PAGE_SNAPSHOT_DIR.glob("*.png")):
        mutated = tmp_path / reference.name
        _seed_drift(reference, mutated)
        result = compare_pngs(reference, mutated)
        assert not result.matches, reference.name
        assert result.differing_ratio > MAX_DIFF_PIXEL_RATIO, reference.name


def test_every_page_has_a_reference_in_both_modes() -> None:
    assert PAGE_SNAPSHOT_NAMES == {page.name for page in THEME_PAGES}
    for page in THEME_PAGES:
        for mode in ("light", "dark"):
            assert page_reference_path(page.name, mode).is_file(), page.name


def test_every_page_renders_from_a_theme_template() -> None:
    for page in THEME_PAGES:
        assert page.source_template.is_file(), page.source_template


def test_enabled_social_fixtures_supply_provider_urls() -> None:
    """The enabled layouts must exercise their provider link, not a button."""
    from tests.render_theme_snapshot_pages import _social_fixture

    links = _social_fixture("links").links
    assert [link.url for link in links] == [
        "https://example.com/source",
        "https://example.com/updates",
    ]
    embeds = _social_fixture("embeds").embeds
    assert [embed.url for embed in embeds] == ["https://example.com/watch"]
    assert [embed.embed_url for embed in embeds] == [
        "https://www.youtube-nocookie.com/embed/example"
    ]


def test_footer_year_is_stable() -> None:
    from tests.render_theme_snapshot_pages import _stabilize_footer_year

    assert (
        _stabilize_footer_year("&copy; 2030 quickscale_snapshot")
        == "&copy; 2026 quickscale_snapshot"
    )
    assert (
        _stabilize_footer_year("© 2031 quickscale_snapshot")
        == "© 2026 quickscale_snapshot"
    )
    assert _stabilize_footer_year("no year here") == "no year here"


def test_page_update_is_refused_outside_the_pinned_image(tmp_path: Path) -> None:
    pinned_image = read_pinned_image()
    with pytest.raises(SnapshotUpdateRefused, match="make ui-snapshots-update"):
        ensure_pinned_environment(
            image_marker=None, pinned_image=pinned_image, update=True
        )
    with pytest.raises(SnapshotUpdateRefused, match="pinned Playwright image"):
        capture_pages_main(
            [
                "--pages-dir",
                str(tmp_path),
                "--css",
                str(tmp_path / "theme.css"),
                "--snapshots-dir",
                str(PAGE_SNAPSHOT_DIR),
                "--pinned-image-file",
                str(PINNED_IMAGE_FILE),
                "--mode",
                "update",
                "--image-marker",
                str(tmp_path / "missing-image-marker"),
            ]
        )
