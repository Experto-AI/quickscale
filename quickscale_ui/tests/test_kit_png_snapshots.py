"""Host-side checks for the pinned-Chromium kit PNG lane.

These tests need neither Docker nor a browser.  They prove that every
committed PNG reference detects a seeded pixel drift, that the reference set
covers the fixture exactly, that regeneration is refused outside the pinned
image, and that the pinned image tracks the locked Playwright version.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from PIL import Image

from tests.kit_png_snapshots import (
    MAX_DIFF_PIXEL_RATIO,
    PINNED_IMAGE_FILE,
    PNG_SNAPSHOT_NAMES,
    SNAPSHOT_DIR,
    PinnedImageError,
    SnapshotUpdateRefused,
    compare_pngs,
    ensure_pinned_environment,
    expected_png_references,
    parse_playwright_version,
    read_pinned_image,
    write_failure_report,
)
from tests.kit_snapshot_fixtures import SNAPSHOT_NAMES

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = Path(__file__).resolve().parent / "visual" / "Dockerfile"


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


def test_png_snapshot_names_match_the_fixture() -> None:
    assert PNG_SNAPSHOT_NAMES == SNAPSHOT_NAMES - {"head"}


def test_png_references_cover_every_snapshot() -> None:
    on_disk = {path.name for path in SNAPSHOT_DIR.glob("*.png")}
    assert on_disk == set(expected_png_references())


def test_every_reference_detects_a_seeded_drift(tmp_path: Path) -> None:
    for reference in sorted(SNAPSHOT_DIR.glob("*.png")):
        mutated = tmp_path / reference.name
        _seed_drift(reference, mutated)
        result = compare_pngs(reference, mutated)
        assert not result.matches, reference.name
        assert result.differing_ratio > MAX_DIFF_PIXEL_RATIO, reference.name


def test_dimension_mismatch_writes_report_artifacts(tmp_path: Path) -> None:
    expected = tmp_path / "expected.png"
    actual = tmp_path / "actual.png"
    Image.new("RGB", (10, 10), (255, 255, 255)).save(expected)
    Image.new("RGB", (11, 10), (255, 255, 255)).save(actual)
    artifacts = tmp_path / "artifacts"

    result = compare_pngs(
        expected,
        actual,
        artifact_dir=artifacts,
        artifact_stem="card-light",
    )

    assert not result.matches
    assert (artifacts / "card-light-actual.png").is_file()
    assert (artifacts / "card-light-diff.png").is_file()
    write_failure_report(artifacts, set_issues=[], failures=[("card", "light", result)])
    report = (artifacts / "index.html").read_text(encoding="utf-8")
    assert "card-light-actual.png" in report
    assert "card-light-diff.png" in report


def test_identical_references_match() -> None:
    references = sorted(SNAPSHOT_DIR.glob("*.png"))
    assert references
    for reference in references:
        result = compare_pngs(reference, reference)
        assert result.matches, reference.name
        assert result.differing_pixels == 0, reference.name


def test_update_is_refused_outside_the_pinned_image() -> None:
    pinned_image = read_pinned_image()
    with pytest.raises(SnapshotUpdateRefused, match="make ui-snapshots-update"):
        ensure_pinned_environment(
            image_marker=None, pinned_image=pinned_image, update=True
        )
    with pytest.raises(SnapshotUpdateRefused, match="make ui-snapshots"):
        ensure_pinned_environment(
            image_marker="mcr.microsoft.com/playwright/python:v1.60.0-noble",
            pinned_image=pinned_image,
            update=False,
        )
    ensure_pinned_environment(
        image_marker=pinned_image, pinned_image=pinned_image, update=True
    )


def test_pinned_image_tracks_the_locked_playwright_version() -> None:
    pinned_image = read_pinned_image()
    assert pinned_image.startswith("mcr.microsoft.com/playwright/python:")
    locked = tomllib.loads((REPO_ROOT / "poetry.lock").read_text(encoding="utf-8"))
    versions = {
        package["version"]
        for package in locked["package"]
        if package["name"] == "playwright"
    }
    assert parse_playwright_version(pinned_image) in versions


def test_dockerfile_takes_the_base_from_the_pin() -> None:
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    assert "ARG BASE_IMAGE" in dockerfile
    assert "FROM ${BASE_IMAGE}" in dockerfile
    assert "/etc/qs-ui-snapshots-image" in dockerfile


def test_pinned_image_file_parses() -> None:
    assert PINNED_IMAGE_FILE.is_file()
    with pytest.raises(PinnedImageError):
        parse_playwright_version("mcr.microsoft.com/playwright/python:latest")
