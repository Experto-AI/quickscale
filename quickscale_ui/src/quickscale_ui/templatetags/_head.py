"""Document-head and vendored-icon tags for the ``qs_ui`` library."""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any, Final

from django.template import Context, TemplateSyntaxError
from django.utils.safestring import SafeString, mark_safe

from quickscale_ui.templatetags._core import (
    _json_ld_payload,
    _optional_text,
    _positive_int,
    _render,
    _truthy,
    register,
)
from quickscale_ui.theme import theme_bootstrap_script

_ICON_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_ICON_BODY = re.compile(r"<svg\b[^>]*>(?P<body>.*)</svg>", re.DOTALL)
_ICON_VIEWBOX = re.compile(r'viewBox="([^"]*)"')
ICON_DIR: Final[Path] = Path(__file__).resolve().parent.parent / "icons"


@register.simple_tag(takes_context=True)
def qs_head(context: Context) -> SafeString:
    """Render the document head from the page's ``seo`` context object.

    The object is built by ``quickscale_core.runtime.seo.build_seo``: title,
    description, canonical URL, image, an optional JSON-LD block, a noindex
    flag and the Open Graph type.  A public page rendered without one is a
    template error in every environment; a noindex page may omit the title.
    The head also carries the kit's pre-paint theme bootstrap script, whose
    CSP hash is :func:`quickscale_ui.theme.theme_bootstrap_hash`.
    """
    seo = context.get("seo")
    if seo is None:
        raise TemplateSyntaxError(
            "qs_head: the seo context object is required on a public page"
        )
    if not isinstance(seo, Mapping):
        raise TemplateSyntaxError("qs_head: seo must be a mapping")

    title = _optional_text(seo.get("title")).strip()
    noindex = _truthy(seo.get("noindex", False))
    if not title:
        if not noindex:
            raise TemplateSyntaxError("qs_head: seo.title is required")

    return _render(
        "qs_ui/head.html",
        title=title,
        description=_optional_text(seo.get("description")),
        canonical=_optional_text(seo.get("canonical")),
        image=_optional_text(seo.get("image")),
        og_type=_optional_text(seo.get("og_type")) or "website",
        noindex=noindex,
        json_ld=_json_ld_payload(seo.get("json_ld")),
        theme_bootstrap_script=theme_bootstrap_script(),
    )


@lru_cache(maxsize=1)
def vendored_icons() -> frozenset[str]:
    """Return the icon names vendored from ``lucide-static``."""
    return frozenset(path.stem for path in ICON_DIR.glob("*.svg"))


@register.simple_tag
def qs_icon(
    name: str,
    size: Any = 24,
    label: str = "",
    stroke_width: Any = 2,
) -> SafeString:
    """Inline one vendored Lucide icon on ``currentColor``.

    ``size`` sets both the width and the height, ``stroke_width`` the line
    weight, and ``label`` turns the icon into a named image; without a label
    the icon is decorative and hidden from assistive technology.  An unknown
    name is a template error, never an empty placeholder.
    """
    icon_name = str(name)
    if not _ICON_NAME.fullmatch(icon_name) or icon_name not in vendored_icons():
        raise TemplateSyntaxError(
            f"qs_icon: unknown icon {icon_name!r}; expected a vendored Lucide icon name"
        )
    icon_size = _positive_int(size, tag="qs_icon", parameter="size") or "24"
    stroke = _positive_int(stroke_width, tag="qs_icon", parameter="stroke_width") or "2"
    source = (ICON_DIR / f"{icon_name}.svg").read_text(encoding="utf-8")
    body = _ICON_BODY.search(source)
    view_box = _ICON_VIEWBOX.search(source)
    if body is None or view_box is None:
        raise TemplateSyntaxError(f"qs_icon: vendored icon {icon_name!r} is malformed")
    accessibility = (
        f'role="img" aria-label="{escape(str(label).strip(), quote=True)}"'
        if str(label).strip()
        else 'aria-hidden="true" focusable="false"'
    )
    markup = (
        f'<svg class="qs-icon" xmlns="http://www.w3.org/2000/svg" '
        f'width="{icon_size}" height="{icon_size}" '
        f'viewBox="{escape(view_box.group(1), quote=True)}" fill="none" '
        f'stroke="currentColor" stroke-width="{stroke}" '
        f'stroke-linecap="round" stroke-linejoin="round" {accessibility}>'
        f"{body.group('body').strip()}</svg>"
    )
    return mark_safe(markup)  # noqa: S308 - vendored file, values escaped
