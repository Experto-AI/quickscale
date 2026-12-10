"""Capture and compare generated-page PNG references in the pinned image.

The caller is ``scripts/ui_snapshots.sh``; run it through ``make ui-snapshots``
or ``make ui-snapshots-update`` so the pinned Playwright image is always the
producer.  The rendered page HTML and compiled stylesheet are produced on the
host by ``render_theme_snapshot_pages.py``; this module only needs Playwright
and Pillow, both present in the pinned image.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import tempfile
from pathlib import Path

from tests.kit_png_snapshots import (
    ComparisonResult,
    compare_pngs,
    ensure_pinned_environment,
    parse_playwright_version,
    read_pinned_image,
    write_failure_report,
    write_reference,
)
from tests.theme_page_snapshots import (
    PAGE_MODES,
    THEME_PAGES,
    expected_page_references,
    page_reference_path,
)

from playwright.sync_api import sync_playwright

IMAGE_MARKER = Path("/etc/qs-ui-snapshots-image")
DEVICE_SCALE_FACTOR = 1


def _wait_for_paint(page) -> None:
    page.evaluate(
        "async () => {"
        "  await document.fonts.ready;"
        "  await new Promise(requestAnimationFrame);"
        "  await new Promise(requestAnimationFrame);"
        "}"
    )


def _prepare_page(page, html_path: Path, css_path: Path) -> None:
    """Load one rendered page, blocking the generated project's asset URLs.

    The fixture markup still carries the generated project's script and
    stylesheet tags.  Those assets are not materialized in this lane; the
    compiled stylesheet is injected directly, and the inline dark-mode
    bootstrap runs normally.
    """
    page.route("**/*", lambda route: route.abort())
    page.set_content(html_path.read_text(encoding="utf-8"))
    page.add_style_tag(path=str(css_path))
    page.add_style_tag(
        content=(
            "*, *::before, *::after {"
            " transition: none !important; animation: none !important;"
            "}"
        )
    )
    _wait_for_paint(page)


def _set_mode(page, mode: str) -> None:
    if mode == "dark":
        page.evaluate(
            "document.documentElement.classList.add('dark');"
            "document.documentElement.style.colorScheme = 'dark';"
        )
    else:
        page.evaluate(
            "document.documentElement.classList.remove('dark');"
            "document.documentElement.style.colorScheme = 'light';"
        )
    _wait_for_paint(page)


def _capture(page, html_path: Path, css_path: Path, mode: str, path: Path) -> None:
    _prepare_page(page, html_path, css_path)
    _set_mode(page, mode)
    page.screenshot(path=str(path), full_page=True, animations="disabled")


def _report_failure(
    name: str,
    mode: str,
    result: ComparisonResult,
    reference: Path,
    artifact_dir: Path | None,
) -> None:
    print(
        f"  ✗ {name} ({mode}): "
        f"{result.differing_pixels}/{result.total_pixels} pixels differ "
        f"({result.differing_ratio:.4%}), max channel delta "
        f"{result.max_channel_delta}"
    )
    print(f"    reference: {reference}")
    if artifact_dir is not None:
        print(
            f"    actual: {artifact_dir / f'{name}-{mode}-actual.png'}"
            f"  diff: {artifact_dir / f'{name}-{mode}-diff.png'}"
        )


def _reference_set_issues(snapshots_dir: Path) -> list[str]:
    expected = expected_page_references()
    on_disk = {path.name for path in snapshots_dir.glob("*.png")}
    issues: list[str] = []
    missing = sorted(set(expected) - on_disk)
    stale = sorted(on_disk - set(expected))
    if missing:
        issues.append(f"missing: {', '.join(missing)}")
    if stale:
        issues.append(f"unused: {', '.join(stale)}")
    return issues


def _check(output_dir: Path, snapshots_dir: Path, failure_dir: Path | None) -> int:
    issues = _reference_set_issues(snapshots_dir)
    if issues:
        print("The generated-page PNG reference set does not match the suite:")
        for issue in issues:
            print(f"  {issue}")
        print("Run `make ui-snapshots-update` to regenerate the references.")

    failures: list[tuple[str, str, ComparisonResult]] = []
    for page in THEME_PAGES:
        for mode in PAGE_MODES:
            reference = page_reference_path(page.name, mode, snapshots_dir)
            actual = output_dir / f"{page.name}-{mode}.png"
            if not reference.is_file() or not actual.is_file():
                continue
            result = compare_pngs(
                reference,
                actual,
                artifact_dir=failure_dir,
                artifact_stem=f"{page.name}-{mode}",
            )
            if not result.matches:
                failures.append((page.name, mode, result))
                _report_failure(page.name, mode, result, reference, failure_dir)

    if issues or failures:
        if failure_dir is not None:
            write_failure_report(failure_dir, set_issues=issues, failures=failures)
        print(
            "Generated-page PNG snapshot drift: the committed references differ "
            "from the pinned image. Review the rendered change, then run "
            "`make ui-snapshots-update` inside the repository and commit the "
            "regenerated references."
        )
        return 1
    print(
        f"✓ {len(THEME_PAGES) * len(PAGE_MODES)} generated-page PNG references match."
    )
    return 0


def _update(output_dir: Path, snapshots_dir: Path) -> int:
    expected = expected_page_references()
    written = 0
    for page in THEME_PAGES:
        for mode in PAGE_MODES:
            actual = output_dir / f"{page.name}-{mode}.png"
            if not actual.is_file():
                raise SystemExit(f"Capture did not produce {actual.name}.")
            write_reference(actual, page_reference_path(page.name, mode, snapshots_dir))
            written += 1
    for path in sorted(snapshots_dir.glob("*.png")):
        if path.name not in expected:
            path.unlink()
    print(f"✓ Wrote {written} generated-page PNG references under {snapshots_dir}.")
    if written != len(expected):
        raise SystemExit(f"Expected {len(expected)} references, wrote {written}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages-dir", required=True, type=Path)
    parser.add_argument("--css", required=True, type=Path)
    parser.add_argument("--snapshots-dir", required=True, type=Path)
    parser.add_argument("--pinned-image-file", required=True, type=Path)
    parser.add_argument("--mode", choices=("check", "update"), default="check")
    parser.add_argument("--failure-dir", type=Path)
    parser.add_argument("--image-marker", type=Path, default=IMAGE_MARKER)
    args = parser.parse_args(argv)

    pinned_image = read_pinned_image(args.pinned_image_file)
    marker = (
        args.image_marker.read_text(encoding="utf-8")
        if args.image_marker.is_file()
        else None
    )
    ensure_pinned_environment(
        image_marker=marker,
        pinned_image=pinned_image,
        update=args.mode == "update",
    )
    expected_version = parse_playwright_version(pinned_image)
    installed_version = importlib.metadata.version("playwright")
    if installed_version != expected_version:
        raise SystemExit(
            f"The pinned image carries Playwright {installed_version}, but its "
            f"reference says {expected_version}; rebuild the lane image."
        )

    args.snapshots_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="qs-page-png-") as temp_dir:
        output_dir = Path(temp_dir)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                for page in THEME_PAGES:
                    html_path = args.pages_dir / f"{page.name}.html"
                    if not html_path.is_file():
                        raise SystemExit(
                            f"Rendered page fixture not found: {html_path}"
                        )
                    viewport = {"width": page.viewport[0], "height": page.viewport[1]}
                    for mode in PAGE_MODES:
                        browser_page = browser.new_page(
                            viewport=viewport,
                            device_scale_factor=DEVICE_SCALE_FACTOR,
                            color_scheme="light",
                            reduced_motion="reduce",
                        )
                        try:
                            _capture(
                                browser_page,
                                html_path,
                                args.css,
                                mode,
                                output_dir / f"{page.name}-{mode}.png",
                            )
                        finally:
                            browser_page.close()
            finally:
                browser.close()

        if args.mode == "update":
            return _update(output_dir, args.snapshots_dir)
        return _check(output_dir, args.snapshots_dir, args.failure_dir)


if __name__ == "__main__":
    raise SystemExit(main())
