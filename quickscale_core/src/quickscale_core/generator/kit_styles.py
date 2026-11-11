"""Render the managed QuickScale UI kit stylesheet for a generated project.

SA367: ``frontend/src/quickscaleUi.css`` carries the kit's component classes
into the generated project.  The stylesheet itself is owned by the
``quickscale_ui`` package; its body is bundled with ``quickscale_core`` as
package data because generation and ``quickscale apply``/``update`` run from an
installed toolchain that does not carry the kit package.  A parity test keeps
the bundled copy identical to the kit source, and ``scripts/sync_kit_styles.py``
refreshes it.

The emitted file is managed: a local edit is managed-file drift, and the stamp
on its first line names the ``quickscale_ui`` version that rendered it (the kit
ships in lockstep with the other QuickScale packages).  SA389 makes that stamp
a checked contract: ``quickscale check`` parses it and fails when it differs
from the installed ``quickscale-ui`` distribution.
"""

from __future__ import annotations

import re
from pathlib import Path

from quickscale_core.version import __version__

#: Project-relative path of the managed kit component-class stylesheet.
KIT_STYLES_RELATIVE_PATH = "frontend/src/quickscaleUi.css"

#: The kit stylesheet bundled with the generator.  It carries no stamp; the
#: renderer prepends one so generation and apply/update agree byte for byte.
KIT_STYLES_SOURCE_PATH = Path(__file__).with_name("kit_styles.css")

#: Stamp line prefixed to every rendered managed stylesheet.  ``{version}`` is
#: the ``quickscale_ui`` distribution version (lockstep with
#: ``quickscale_core``); the text is fixed so a reader and the checker can
#: parse it without guessing.
KIT_STYLES_STAMP_TEMPLATE = (
    "/* QuickScale UI kit v{version} - rendered from quickscale-ui; do not edit. */"
)

#: Matches the one stamp line :func:`render_kit_styles` emits.
KIT_STYLES_STAMP_RE = re.compile(
    r"\A/\* QuickScale UI kit v(?P<version>[^\s*]+) - rendered from "
    r"quickscale-ui; do not edit\. \*/\n"
)


def render_kit_styles(version: str | None = None) -> str:
    """Return the stamped managed kit stylesheet for a generated project.

    Args:
        version: The ``quickscale_ui`` version to stamp.  Defaults to the
            running QuickScale version; the two ship in lockstep, and tests
            pass an explicit value when they need a known stamp.
    """
    stylesheet = KIT_STYLES_SOURCE_PATH.read_text(encoding="utf-8")
    stamp = KIT_STYLES_STAMP_TEMPLATE.format(version=version or __version__)
    return f"{stamp}\n{stylesheet}"


def parse_kit_styles_stamp(stylesheet: str) -> str | None:
    """Return the kit version stamped in *stylesheet*, or ``None``.

    ``None`` means the file does not start with the rendered stamp, so
    ``quickscale check`` can report an unstamped or hand-edited managed file
    instead of treating it as current.
    """
    match = KIT_STYLES_STAMP_RE.match(stylesheet)
    return match.group("version") if match else None


def kit_styles_are_stale(project_path: Path, version: str | None = None) -> bool:
    """Return whether the project's managed kit stylesheet needs re-rendering.

    A present stylesheet whose stamp differs from the version this release
    renders is stale, so a plain ``apply`` with no configuration delta must
    still rewrite it.  An absent file is not stale: a project that predates the
    managed stylesheet stays without one until its adoption step writes it.

    Args:
        project_path: Generated project root.
        version: Version the renderer would stamp; defaults to the running
            QuickScale version, which is what :func:`render_kit_styles` writes.
    """
    stylesheet_path = project_path / KIT_STYLES_RELATIVE_PATH
    try:
        stylesheet = stylesheet_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    except OSError, UnicodeDecodeError:
        # An unreadable or undecodable file cannot carry a current stamp; the
        # regeneration that follows reports the write failure if it persists.
        return True
    return parse_kit_styles_stamp(stylesheet) != (version or __version__)
