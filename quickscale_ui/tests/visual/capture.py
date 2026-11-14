"""Capture and compare the kit's PNG references inside the pinned image.

The caller is ``scripts/ui_snapshots.sh``; run it through ``make ui-snapshots``
or ``make ui-snapshots-update`` so the pinned Playwright image is always the
producer.  This module only needs Playwright and Pillow, both present in the
pinned image.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
UI_ROOT = REPO_ROOT / "quickscale_ui"
sys.path.insert(0, str(UI_ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402
from tests.kit_png_snapshots import (  # noqa: E402
    PNG_MODES,
    PNG_SNAPSHOTS,
    PNG_STATIC_NAMES,
    ComparisonResult,
    PngSnapshot,
    compare_pngs,
    ensure_pinned_environment,
    expected_png_references,
    parse_playwright_version,
    prune_stale_png_references,
    read_pinned_image,
    reference_path,
    write_failure_report,
    write_reference,
)

VIEWPORT = {"width": 1280, "height": 900}
DEVICE_SCALE_FACTOR = 1
IMAGE_MARKER = Path("/etc/qs-ui-snapshots-image")


def _ensure_assets(css: Path, js: Path) -> None:
    missing = [path for path in (css, js) if not path.is_file()]
    if missing:
        raise SystemExit(
            "UI kit snapshot assets are missing: "
            + ", ".join(str(path) for path in missing)
            + ". Run `cd quickscale_ui/spike && npm ci && npm run build`."
        )


def _wait_for_paint(page) -> None:
    page.evaluate(
        "async () => {"
        "  await document.fonts.ready;"
        "  await new Promise(requestAnimationFrame);"
        "  await new Promise(requestAnimationFrame);"
        "}"
    )


def _set_mode(page, mode: str) -> None:
    if mode == "dark":
        page.evaluate("document.documentElement.classList.add('dark')")
    else:
        page.evaluate("document.documentElement.classList.remove('dark')")


def _capture(page, target: PngSnapshot, path: Path) -> None:
    _wait_for_paint(page)
    if target.selector is None:
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=str(path), animations="disabled")
        return
    locator = page.locator(target.selector)
    locator.scroll_into_view_if_needed()
    locator.screenshot(path=str(path), animations="disabled")


def _capture_state(page, output_dir: Path, name: str, *, selector: str | None) -> None:
    target = PngSnapshot(name=name, selector=selector)
    for mode in PNG_MODES:
        _set_mode(page, mode)
        _capture(page, target, output_dir / f"{name}-{mode}.png")
    _set_mode(page, "light")


def _render_page(page, html: Path, css: Path, js: Path) -> None:
    page.set_content(html.read_text(encoding="utf-8"))
    page.add_style_tag(path=str(css))
    page.add_style_tag(
        content=(
            "*, *::before, *::after {"
            " transition: none !important; animation: none !important;"
            "}"
        )
    )
    page.add_script_tag(path=str(js))
    page.wait_for_function(
        "() => ['[data-qs-dialog]', '[data-qs-dropdown]', '[data-qs-tabs]']"
        ".every((selector) => document.querySelector(selector)?._x_dataStack)"
    )
    page.wait_for_function(
        '() => document.querySelector(\'[data-snapshot="avatars"] '
        '.qs-avatar[data-state="fallback"]\')'
    )


def _capture_all(page, output_dir: Path) -> None:
    # The toast region is fixed to the viewport bottom, so capture and dismiss
    # it first; otherwise it can cover the lower part of a scrolled component.
    _capture_state(page, output_dir, "toast-open", selector="#snapshot-toast")
    page.locator("#snapshot-toast .qs-toast-close").click()
    page.locator("#snapshot-toast").wait_for(state="hidden")
    _capture_state(page, output_dir, "toast-dismissed", selector=None)

    for name in PNG_STATIC_NAMES:
        _capture_state(page, output_dir, name, selector=f'[data-snapshot="{name}"]')

    _capture_state(
        page, output_dir, "dialog-closed", selector='[data-snapshot="dialog"]'
    )
    page.locator('[data-snapshot="dialog"] .qs-dialog-trigger').click()
    page.locator("#snapshot-dialog").wait_for(state="visible")
    _capture_state(page, output_dir, "dialog-open", selector="#snapshot-dialog")
    page.keyboard.press("Escape")
    page.locator("#snapshot-dialog").wait_for(state="hidden")

    _capture_state(
        page, output_dir, "dropdown-closed", selector='[data-snapshot="dropdown"]'
    )
    page.locator("#snapshot-dropdown-trigger").click()
    menu = page.locator("#snapshot-dropdown-menu")
    menu.locator('[role="menuitem"]').nth(0).wait_for(state="visible")
    _capture_state(
        page, output_dir, "dropdown-open", selector="#snapshot-dropdown-menu"
    )
    page.keyboard.press("ArrowDown")
    page.wait_for_function(
        "() => document.querySelectorAll('#snapshot-dropdown-menu [role=menuitem]')[1]"
        ".getAttribute('data-highlighted') === 'true'"
    )
    _capture_state(
        page, output_dir, "dropdown-highlighted", selector="#snapshot-dropdown-menu"
    )
    page.keyboard.press("Escape")

    _capture_state(page, output_dir, "tabs-profile", selector='[data-snapshot="tabs"]')
    page.locator("#snapshot-tabs-billing-tab").click()
    page.wait_for_function(
        "() => document.querySelector('#snapshot-tabs-billing-tab')"
        ".getAttribute('aria-selected') === 'true'"
    )
    _capture_state(page, output_dir, "tabs-billing", selector='[data-snapshot="tabs"]')
    page.keyboard.press("End")
    page.wait_for_function(
        "() => document.querySelector('#snapshot-tabs-security-tab')"
        ".getAttribute('aria-selected') === 'true'"
    )
    _capture_state(page, output_dir, "tabs-security", selector='[data-snapshot="tabs"]')


def _report_failure(
    target: PngSnapshot,
    mode: str,
    result: ComparisonResult,
    reference: Path,
    artifact_dir: Path | None,
) -> None:
    print(
        f"  ✗ {target.name} ({mode}): "
        f"{result.differing_pixels}/{result.total_pixels} pixels differ "
        f"({result.differing_ratio:.4%}), max channel delta "
        f"{result.max_channel_delta}"
    )
    print(f"    reference: {reference}")
    if artifact_dir is not None:
        print(
            f"    actual: {artifact_dir / f'{target.name}-{mode}-actual.png'}"
            f"  diff: {artifact_dir / f'{target.name}-{mode}-diff.png'}"
        )


def _check(output_dir: Path, snapshots_dir: Path, failure_dir: Path | None) -> int:
    expected = expected_png_references()
    on_disk = {path.name for path in snapshots_dir.glob("*.png")}
    missing = sorted(set(expected) - on_disk)
    stale = sorted(on_disk - set(expected))
    set_issues: list[str] = []
    if missing:
        set_issues.append(f"missing: {', '.join(missing)}")
    if stale:
        set_issues.append(f"unused: {', '.join(stale)}")
    failures: list[tuple[str, str, ComparisonResult]] = []
    if set_issues:
        print("The PNG reference set does not match the suite:")
        for issue in set_issues:
            print(f"  {issue}")
        print("Run `make ui-snapshots-update` to regenerate the references.")

    for snapshot in PNG_SNAPSHOTS:
        for mode in PNG_MODES:
            reference = reference_path(snapshot.name, mode, snapshots_dir)
            actual = output_dir / f"{snapshot.name}-{mode}.png"
            if not reference.is_file() or not actual.is_file():
                continue
            result = compare_pngs(
                reference,
                actual,
                artifact_dir=failure_dir,
                artifact_stem=f"{snapshot.name}-{mode}",
            )
            if not result.matches:
                failures.append((snapshot.name, mode, result))
                _report_failure(snapshot, mode, result, reference, failure_dir)
    if set_issues or failures:
        if failure_dir is not None:
            write_failure_report(failure_dir, set_issues=set_issues, failures=failures)
        print(
            "Kit PNG snapshot drift: the committed references differ from the "
            "pinned image. Review the rendered change, then run "
            "`make ui-snapshots-update` inside the repository and commit the "
            "regenerated references."
        )
        return 1
    print(f"✓ {len(PNG_SNAPSHOTS) * len(PNG_MODES)} kit PNG references match.")
    return 0


def _update(output_dir: Path, snapshots_dir: Path) -> int:
    expected = expected_png_references()
    written = 0
    for snapshot in PNG_SNAPSHOTS:
        for mode in PNG_MODES:
            actual = output_dir / f"{snapshot.name}-{mode}.png"
            if not actual.is_file():
                raise SystemExit(f"Capture did not produce {actual.name}.")
            write_reference(actual, reference_path(snapshot.name, mode, snapshots_dir))
            written += 1
    removed = prune_stale_png_references(snapshots_dir)
    print(f"✓ Wrote {written} kit PNG references under {snapshots_dir}.")
    if removed:
        print(f"  Removed stale references: {', '.join(removed)}")
    if written != len(expected):
        raise SystemExit(f"Expected {len(expected)} references, wrote {written}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", required=True, type=Path)
    parser.add_argument("--assets-css", required=True, type=Path)
    parser.add_argument("--assets-js", required=True, type=Path)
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
    if not args.html.is_file():
        raise SystemExit(f"Rendered fixture page not found: {args.html}")
    _ensure_assets(args.assets_css, args.assets_js)
    args.snapshots_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="qs-kit-png-") as temp_dir:
        output_dir = Path(temp_dir)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(
                viewport=VIEWPORT,
                device_scale_factor=DEVICE_SCALE_FACTOR,
                color_scheme="light",
                reduced_motion="reduce",
            )
            try:
                _render_page(page, args.html, args.assets_css, args.assets_js)
                _capture_all(page, output_dir)
            finally:
                browser.close()

        if args.mode == "update":
            return _update(output_dir, args.snapshots_dir)
        return _check(output_dir, args.snapshots_dir, args.failure_dir)


if __name__ == "__main__":
    raise SystemExit(main())
