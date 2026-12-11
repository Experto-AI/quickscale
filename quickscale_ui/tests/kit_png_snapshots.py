"""Pinned-Chromium PNG references for the QuickScale UI kit.

This module is intentionally free of Django and Playwright imports: the same
code runs in the host test suite (comparison and reference checks) and inside
the pinned Playwright image (capture and regeneration).

The 0.001 pixel-ratio tolerance is the P14 starting point
(``docs/planning/shared-design-system.md`` § 5 step 14).  The pinned image and
its fixed viewport, fonts and animations keep clean re-runs byte-identical, so
the value stays at the starting point; loosen it only after a recorded reason.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops

TESTS_DIR = Path(__file__).resolve().parent
SNAPSHOT_DIR = TESTS_DIR / "snapshots"
PINNED_IMAGE_FILE = TESTS_DIR / "visual" / "pinned_image.txt"

MAX_DIFF_PIXEL_RATIO = 0.001
"""P14 starting tolerance; clean pinned-image runs produce zero differing pixels."""

PNG_MODES = ("light", "dark")


@dataclass(frozen=True)
class PngSnapshot:
    """One fixture region captured in both colour modes.

    ``selector=None`` captures the viewport instead of an element; only the
    dismissed toast uses it, where the reference proves the toast is gone.
    """

    name: str
    selector: str | None


PNG_STATIC_NAMES = (
    "header",
    "card",
    "buttons",
    "badges",
    "alerts",
    "form-fields",
    "pagination",
    "messages",
    "table",
    "empty",
    "loading",
    "breadcrumb",
    "footer",
    "main",
    "avatars",
    "theme-toggle",
)

PNG_SNAPSHOTS = tuple(
    PngSnapshot(name, f'[data-snapshot="{name}"]') for name in PNG_STATIC_NAMES
) + (
    PngSnapshot("dialog-closed", '[data-snapshot="dialog"]'),
    PngSnapshot("dialog-open", "#snapshot-dialog"),
    PngSnapshot("dropdown-closed", '[data-snapshot="dropdown"]'),
    PngSnapshot("dropdown-open", "#snapshot-dropdown-menu"),
    PngSnapshot("dropdown-highlighted", "#snapshot-dropdown-menu"),
    PngSnapshot("tabs-profile", '[data-snapshot="tabs"]'),
    PngSnapshot("tabs-billing", '[data-snapshot="tabs"]'),
    PngSnapshot("tabs-security", '[data-snapshot="tabs"]'),
    PngSnapshot("toast-open", "#snapshot-toast"),
    PngSnapshot("toast-dismissed", None),
)

PNG_SNAPSHOT_NAMES = frozenset(snapshot.name for snapshot in PNG_SNAPSHOTS)


class PinnedImageError(RuntimeError):
    """The PNG lane is not running in the image this repository pins."""


class SnapshotUpdateRefused(PinnedImageError):
    """A reference update was attempted outside the pinned image."""


@dataclass(frozen=True)
class ComparisonResult:
    matches: bool
    differing_pixels: int
    total_pixels: int
    width: int
    height: int
    max_channel_delta: int

    @property
    def differing_ratio(self) -> float:
        if not self.total_pixels:
            return 0.0
        return self.differing_pixels / self.total_pixels


def read_pinned_image(path: Path = PINNED_IMAGE_FILE) -> str:
    """Return the single non-comment reference line in the pin file."""
    for line in path.read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if value and not value.startswith("#"):
            return value
    raise PinnedImageError(f"{path} does not name a pinned Playwright image.")


def parse_playwright_version(image: str) -> str:
    """Return the Playwright version encoded in an official image tag."""
    match = re.search(r":v(\d+\.\d+\.\d+)-", image)
    if match is None:
        raise PinnedImageError(
            f"{image!r} is not an official Playwright image tag (expected :vX.Y.Z-<distro>)."
        )
    return match.group(1)


def ensure_pinned_environment(
    *, image_marker: str | None, pinned_image: str, update: bool
) -> None:
    """Refuse to capture or rewrite references outside the pinned image.

    The image writes its ``FROM`` reference to ``/etc/qs-ui-snapshots-image``.
    A host Chromium has different fonts and rasterisation, so only a marker
    that matches the committed pin may produce a reference.
    """
    action = "update" if update else "check"
    if image_marker is None:
        raise SnapshotUpdateRefused(
            f"The kit PNG snapshot {action} must run in the pinned Playwright "
            "image; use `make ui-snapshots-update` to regenerate references or "
            "`make ui-snapshots` to compare."
        )
    marker = image_marker.strip()
    if marker != pinned_image:
        raise SnapshotUpdateRefused(
            f"The kit PNG snapshot image is {marker!r} but the repository pins "
            f"{pinned_image!r}; rebuild the lane image with "
            "`make ui-snapshots-update` (or `make ui-snapshots` for the check)."
        )


def reference_path(name: str, mode: str, snapshot_dir: Path = SNAPSHOT_DIR) -> Path:
    return snapshot_dir / f"{name}-{mode}.png"


def expected_png_references() -> dict[str, tuple[str, str]]:
    """Map every expected file name to its (snapshot name, colour mode)."""
    return {
        reference_path(snapshot.name, mode).name: (snapshot.name, mode)
        for snapshot in PNG_SNAPSHOTS
        for mode in PNG_MODES
    }


def compare_pngs(
    expected_path: Path,
    actual_path: Path,
    *,
    max_diff_pixel_ratio: float = MAX_DIFF_PIXEL_RATIO,
    artifact_dir: Path | None = None,
    artifact_stem: str | None = None,
) -> ComparisonResult:
    """Compare two PNGs, optionally writing an actual copy and a diff mask."""
    with Image.open(expected_path) as expected, Image.open(actual_path) as actual:
        left = expected.convert("RGBA")
        right = actual.convert("RGBA")
        width, height = left.size
        if left.size != right.size:
            result = ComparisonResult(
                matches=False,
                differing_pixels=width * height,
                total_pixels=width * height,
                width=width,
                height=height,
                max_channel_delta=255,
            )
            if artifact_dir is not None:
                artifact_dir.mkdir(parents=True, exist_ok=True)
                stem = artifact_stem or actual_path.stem
                shutil.copyfile(actual_path, artifact_dir / f"{stem}-actual.png")
                # A size mismatch differs everywhere; keep the artifact
                # contract the HTML report links against.
                Image.new("L", left.size, 255).save(artifact_dir / f"{stem}-diff.png")
            return result

        difference = ImageChops.difference(left, right)
        channels = difference.split()
        mask = None
        max_channel_delta = 0
        for channel in channels:
            _, channel_high = channel.getextrema()
            max_channel_delta = max(max_channel_delta, int(channel_high))
            changed = channel.point(lambda value: 255 if value else 0)
            mask = changed if mask is None else ImageChops.lighter(mask, changed)
        assert mask is not None
        differing_pixels = int(mask.histogram()[255])
        total_pixels = width * height
        ratio = differing_pixels / total_pixels if total_pixels else 0.0
        matches = ratio <= max_diff_pixel_ratio
        if artifact_dir is not None and not matches:
            artifact_dir.mkdir(parents=True, exist_ok=True)
            stem = artifact_stem or actual_path.stem
            shutil.copyfile(actual_path, artifact_dir / f"{stem}-actual.png")
            mask.save(artifact_dir / f"{stem}-diff.png")
        return ComparisonResult(
            matches=matches,
            differing_pixels=differing_pixels,
            total_pixels=total_pixels,
            width=width,
            height=height,
            max_channel_delta=max_channel_delta,
        )


def write_reference(actual_path: Path, reference: Path) -> None:
    reference.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(actual_path, reference)


def write_failure_report(
    failure_dir: Path,
    *,
    set_issues: list[str],
    failures: list[tuple[str, str, ComparisonResult]],
) -> None:
    """Write the HTML report CI uploads with the actual and diff PNGs."""
    failure_dir.mkdir(parents=True, exist_ok=True)
    issue_items = "".join(f"<li>{issue}</li>" for issue in set_issues)
    rows = []
    for name, mode, result in failures:
        rows.append(
            "<tr>"
            f"<td>{name}</td><td>{mode}</td>"
            f"<td>{result.differing_pixels}/{result.total_pixels} "
            f"({result.differing_ratio:.4%})</td>"
            f"<td><a href='{name}-{mode}-actual.png'>actual</a> | "
            f"<a href='{name}-{mode}-diff.png'>diff</a></td>"
            "</tr>"
        )
    html = (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        "<title>UI kit PNG snapshot failures</title></head><body>"
        "<h1>UI kit PNG snapshot failures</h1>"
        f"{'<ul>' + issue_items + '</ul>' if issue_items else ''}"
        "<table><thead><tr><th>Snapshot</th><th>Mode</th><th>Difference</th>"
        "<th>Artifacts</th></tr></thead><tbody>"
        f"{''.join(rows)}"
        "</tbody></table></body></html>\n"
    )
    (failure_dir / "index.html").write_text(html, encoding="utf-8")


def prune_stale_png_references(snapshot_dir: Path = SNAPSHOT_DIR) -> list[str]:
    """Delete PNG references the suite no longer produces; return their names."""
    expected = set(expected_png_references())
    removed: list[str] = []
    for path in sorted(snapshot_dir.glob("*.png")):
        if path.name not in expected:
            path.unlink()
            removed.append(path.name)
    return removed
