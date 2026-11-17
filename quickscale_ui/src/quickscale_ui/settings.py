"""Kit-owned fragments a generated project's settings import (SA415).

The kit's runtime wiring used to be copied into the user-owned
``settings/base.py``: its app list, its htmx middleware pair and the CSP source
for the fixed pre-paint bootstrap.  Those copies made every kit change a manual
edit in every existing project.  A generated project now imports the stable
names below instead, so the wiring ships with the kit through the lockstep pin
and a missing kit fails at startup rather than at first paint.

``KIT_APPS`` names the kit app plus the two runtime dependencies its shell
uses: the htmx build the shell loads and the Vite manifest loader the theme's
island entries resolve through.  ``KIT_MIDDLEWARE`` keeps the htmx pair in
order; the first entry imports ``django_htmx``, so a project that drops the
dependency fails at startup.  ``kit_csp_script_sources`` returns the CSP
``script-src`` entry for the shell's one fixed inline bootstrap.
"""

from __future__ import annotations

from typing import Final

from quickscale_ui.theme import theme_bootstrap_csp_sources

#: The kit's app set: the kit itself, its htmx build and django-vite.
KIT_APPS: Final[tuple[str, ...]] = (
    "quickscale_ui",
    "django_htmx",
    "django_vite",
)

#: The kit's htmx middleware pair, in the order the shell requires.
KIT_MIDDLEWARE: Final[tuple[str, ...]] = (
    "django_htmx.middleware.HtmxMiddleware",
    "quickscale_ui.middleware.QuickScaleHtmxMiddleware",
)


def kit_csp_script_sources() -> tuple[str, ...]:
    """Return the ``script-src`` sources the kit shell's bootstrap needs."""
    return theme_bootstrap_csp_sources()


__all__ = ["KIT_APPS", "KIT_MIDDLEWARE", "kit_csp_script_sources"]
