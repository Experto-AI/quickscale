"""Island custom-element tag for ``qs_ui`` (SA391).

Templates render an island through ``{% qs_island %}``: the tag writes the
custom element with its JSON ``data-qs-props`` payload and the ``x-ignore``
marker that keeps Alpine out of the island's subtree.  The kit's P10 script
gives the element a visible failure state when its mount throws.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

from django.template import TemplateSyntaxError
from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe

from quickscale_ui.templatetags._core import _attribute_markup, _render, register

#: A custom-element name: lowercase ASCII with a hyphen.  A browser only
#: upgrades such a name, so any other spelling would render an inert element.
_CUSTOM_ELEMENT_NAME = re.compile(r"[a-z][a-z0-9._-]*-[a-z0-9._-]*\Z")


def _validated_island_tag(value: Any) -> str:
    """Return an island's custom-element name, or raise a template error."""
    tag = str(value)
    if not tag or _CUSTOM_ELEMENT_NAME.fullmatch(tag) is None:
        raise TemplateSyntaxError(
            f"qs_island: {tag!r} is not a custom-element name; use lowercase "
            "ASCII with a hyphen (e.g. 'qs-blog-plan-picker')"
        )
    return tag


def _props_attribute(props: Any) -> SafeString:
    """Serialize island props into a JSON ``data-qs-props`` attribute.

    The value is HTML-escaped, so quotes, angle brackets and ampersands in
    stored content cannot leave the attribute; the browser decodes it back to
    the JSON string the island's mount helper parses.
    """
    if props is None:
        return mark_safe("")
    if not isinstance(props, Mapping):
        raise TemplateSyntaxError(
            "qs_island: props must be a mapping of JSON-serializable data"
        )
    try:
        payload = json.dumps(props, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise TemplateSyntaxError("qs_island: props is not JSON-serializable") from exc
    return mark_safe(  # noqa: S308 - escaped JSON attribute value
        f' data-qs-props="{escape(payload)}"'
    )


@register.simple_tag
def qs_island(tag: str, props: Any = None, attrs: str = "") -> SafeString:
    """Render an island's custom element.

    Args:
        tag: The custom-element name the island defines; it must be lowercase
            ASCII with a hyphen, because a browser only upgrades that form.
        props: Optional plain data mapping rendered as the element's JSON
            ``data-qs-props`` attribute.  The manifest carries no per-island
            options, so props travel on the element.
        attrs: The shared ``hx-*``/``x-*`` pass-through attributes.

    The element carries ``x-ignore`` so Alpine leaves its subtree to React.
    When the island's mount throws, the kit's P10 script's ``islandFailed``
    sets ``data-state="error"`` and replaces the element's children with the
    visible kit alert.
    """
    element = _validated_island_tag(tag)
    return _render(
        "qs_ui/island.html",
        tag=element,
        props_attribute=_props_attribute(props),
        attributes=_attribute_markup(attrs),
    )
