"""Render the managed QuickScale UI kit stylesheet for a generated project.

SA367: ``frontend/src/quickscaleUi.css`` carries the kit's component classes
into the generated project.  The stylesheet itself is owned by the
``quickscale_ui`` package; its body is bundled with ``quickscale_core`` as
package data because generation and ``quickscale apply``/``update`` run from an
installed toolchain that does not carry the kit package.  A parity test keeps
the bundled copy identical to the kit source, and ``scripts/sync_kit_styles.py``
refreshes it.

The emitted file is managed: a local edit is managed-file drift, and the stamp
on its first line names the QuickScale version that rendered it (the kit ships
in lockstep with the other QuickScale packages).
"""

from __future__ import annotations

from pathlib import Path

from quickscale_core.version import __version__

#: Project-relative path of the managed kit component-class stylesheet.
KIT_STYLES_RELATIVE_PATH = "frontend/src/quickscaleUi.css"

#: The kit stylesheet bundled with the generator.  It carries no stamp; the
#: renderer prepends one so generation and apply/update agree byte for byte.
KIT_STYLES_SOURCE_PATH = Path(__file__).with_name("kit_styles.css")


def render_kit_styles() -> str:
    """Return the stamped managed kit stylesheet for a generated project."""
    stylesheet = KIT_STYLES_SOURCE_PATH.read_text(encoding="utf-8")
    stamp = (
        f"/* QuickScale UI kit v{__version__} - rendered from quickscale-ui; "
        "do not edit. */\n"
    )
    return stamp + stylesheet
