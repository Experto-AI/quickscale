"""Render the kit snapshot fixture page for the pinned PNG lane.

``scripts/ui_snapshots.sh`` runs this on the host with the repository's Poetry
environment, then hands the static page to the pinned Playwright image.  The
image does the rendering-independent part: screenshots and pixel comparison.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

UI_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UI_ROOT))
sys.path.insert(0, str(UI_ROOT / "src"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
    import django

    django.setup()

    from django.template.loader import render_to_string

    from tests.kit_snapshot_fixtures import snapshot_context

    html = render_to_string("kit_snapshots.html", snapshot_context())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(html, encoding="utf-8")
    print(f"✓ Rendered kit snapshot fixture to {args.output} ({len(html)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
