#!/usr/bin/env python3
"""
Materialize the UI kit stylesheet bundled with ``quickscale_core``.

The canonical component classes live in ``quickscale_ui``.  ``quickscale_core``
ships a bundled copy because generation and ``quickscale apply``/``update``
must render the managed ``frontend/src/quickscaleUi.css`` from an installed
toolchain that does not install the kit package.  This script is the only
writer of that copy:

    python scripts/sync_kit_styles.py           # refresh the bundled copy
    python scripts/sync_kit_styles.py --check   # fail when it is stale
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT_STYLESHEET = (
    ROOT
    / "quickscale_ui"
    / "src"
    / "quickscale_ui"
    / "static"
    / "quickscale_ui"
    / "css"
    / "quickscale_ui.css"
)
BUNDLED_STYLESHEET = (
    ROOT / "quickscale_core" / "src" / "quickscale_core" / "generator" / "kit_styles.css"
)


def bundled_content() -> str:
    """Return the exact bytes the bundled stylesheet must hold."""
    return KIT_STYLESHEET.read_text(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """Refresh the bundled copy, or report whether it is current."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="report a stale bundled copy without writing it",
    )
    args = parser.parse_args(argv)

    expected = bundled_content()
    current = BUNDLED_STYLESHEET.read_text(encoding="utf-8") if BUNDLED_STYLESHEET.is_file() else ""
    if args.check:
        if current != expected:
            print(
                "stale kit stylesheet bundle: run "
                "`python scripts/sync_kit_styles.py` and commit the result",
                file=sys.stderr,
            )
            return 1
        print("kit stylesheet bundle is current")
        return 0

    BUNDLED_STYLESHEET.write_text(expected, encoding="utf-8")
    print(f"wrote {BUNDLED_STYLESHEET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
