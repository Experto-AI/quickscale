"""The ``qs_ui`` template tag library.

Every component is rendered through a tag, never by writing the component
classes in a module template.  Tags validate variant and size names and fail
loudly, so a typo is a template error instead of an unstyled control.

The tag API is deliberately small for the spike: button, badge, card (with its
nested parts) and dropdown.  The remaining kit follows the same pattern.
"""

from __future__ import annotations

import itertools
import re
import shlex
from html import escape
from typing import Any, Final

from django import template
from django.template import TemplateSyntaxError
from django.template.loader import render_to_string
from django.utils.safestring import SafeString, mark_safe

register = template.Library()

BUTTON_VARIANTS: Final[tuple[str, ...]] = (
    "primary",
    "secondary",
    "destructive",
    "outline",
    "ghost",
    "link",
)
BUTTON_SIZES: Final[tuple[str, ...]] = ("default", "sm", "lg", "icon")
BADGE_VARIANTS: Final[tuple[str, ...]] = (
    "primary",
    "secondary",
    "destructive",
    "outline",
)
DROPDOWN_ALIGNMENTS: Final[tuple[str, ...]] = ("start", "end")
BUTTON_TYPES: Final[tuple[str, ...]] = ("button", "submit", "reset")

_ATTRIBUTE_NAME = re.compile(r"^(?:hx|x)-[A-Za-z0-9_.:-]+$")
_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
_DROPDOWN_IDS = itertools.count(1)


def _choice(value: Any, allowed: tuple[str, ...], *, tag: str, parameter: str) -> str:
    """Return a validated tag argument, or raise a template syntax error."""
    text = str(value)
    if text not in allowed:
        raise TemplateSyntaxError(
            f"{tag}: unknown {parameter} {text!r}; expected one of {', '.join(allowed)}"
        )
    return text


def _truthy(value: Any) -> bool:
    """Interpret a template boolean, including the bare ``disabled`` spelling."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() not in {"", "0", "false", "none"}


def _attribute_markup(attrs: str) -> SafeString:
    """Render the shared ``attrs`` pass-through for ``hx-*`` and ``x-*`` names.

    The name grammar is closed, so an attribute cannot smuggle a different
    handler or an unescaped quote into the element.  Values are HTML-escaped.
    """
    if not attrs:
        return mark_safe("")
    try:
        tokens = shlex.split(attrs)
    except ValueError as exc:
        raise TemplateSyntaxError(f"invalid attrs: {exc}") from exc
    rendered: list[str] = []
    for token in tokens:
        name, separator, value = token.partition("=")
        if not separator or not value:
            raise TemplateSyntaxError(
                f"invalid attrs entry {token!r}; expected name=value"
            )
        if not _ATTRIBUTE_NAME.fullmatch(name):
            raise TemplateSyntaxError(
                f"unsupported attribute {name!r}; only hx-* and x-* attributes "
                "pass through attrs"
            )
        rendered.append(f'{name}="{escape(value, quote=True)}"')
    return mark_safe(" " + " ".join(rendered))  # noqa: S308 - names validated, values escaped


def _classes(*names: str) -> str:
    """Join validated component class names."""
    return " ".join(names)


def _render(template_name: str, **context: Any) -> SafeString:
    """Render a kit partial around already validated context."""
    return mark_safe(render_to_string(template_name, context))  # noqa: S308 - autoescaped template


@register.simple_block_tag
def qs_button(
    content: str,
    variant: str = "primary",
    size: str = "default",
    href: str = "",
    type: str = "button",
    disabled: Any = False,
    attrs: str = "",
) -> SafeString:
    """Render a button, or an anchor when ``href`` is given.

    ``variant`` maps shadcn's ``default`` variant to the kit's ``primary``
    name; the other variants keep shadcn's names.  A disabled link is refused:
    use a button when the control is not a link.
    """
    variant = _choice(variant, BUTTON_VARIANTS, tag="qs_button", parameter="variant")
    size = _choice(size, BUTTON_SIZES, tag="qs_button", parameter="size")
    classes = ["qs-btn", f"qs-btn-{variant}"]
    if size != "default":
        classes.append(f"qs-btn-{size}")
    attributes = _attribute_markup(attrs)

    if href and _truthy(disabled):
        raise TemplateSyntaxError(
            "qs_button: disabled is not supported on an href; render a "
            "disabled button instead"
        )

    is_disabled = _truthy(disabled)
    if href:
        return _render(
            "qs_ui/button.html",
            content=content,
            classes=_classes(*classes),
            attributes=attributes,
            href=href,
            button_type="",
            disabled=False,
        )

    button_type = _choice(type, BUTTON_TYPES, tag="qs_button", parameter="type")
    return _render(
        "qs_ui/button.html",
        content=content,
        classes=_classes(*classes),
        attributes=attributes,
        href="",
        button_type=button_type,
        disabled=is_disabled,
    )


@register.simple_block_tag
def qs_badge(
    content: str,
    variant: str = "primary",
    attrs: str = "",
) -> SafeString:
    """Render a badge as an inline ``span``."""
    variant = _choice(variant, BADGE_VARIANTS, tag="qs_badge", parameter="variant")
    return _render(
        "qs_ui/badge.html",
        content=content,
        classes=_classes("qs-badge", f"qs-badge-{variant}"),
        attributes=_attribute_markup(attrs),
    )


def _render_card_part(
    template_name: str,
    class_name: str,
    content: str,
    attrs: str,
) -> SafeString:
    """Render one card part around its block content."""
    return _render(
        template_name,
        content=content,
        class_name=class_name,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_card(content: str, attrs: str = "") -> SafeString:
    """Render a card container."""
    return _render_card_part("qs_ui/card.html", "qs-card", content, attrs)


@register.simple_block_tag
def qs_card_header(content: str, attrs: str = "") -> SafeString:
    """Render a card header."""
    return _render_card_part("qs_ui/card_header.html", "qs-card-header", content, attrs)


@register.simple_block_tag
def qs_card_title(content: str, attrs: str = "") -> SafeString:
    """Render a card title."""
    return _render_card_part("qs_ui/card_title.html", "qs-card-title", content, attrs)


@register.simple_block_tag
def qs_card_description(content: str, attrs: str = "") -> SafeString:
    """Render a card description."""
    return _render_card_part(
        "qs_ui/card_description.html", "qs-card-description", content, attrs
    )


@register.simple_block_tag
def qs_card_content(content: str, attrs: str = "") -> SafeString:
    """Render a card content block."""
    return _render_card_part(
        "qs_ui/card_content.html", "qs-card-content", content, attrs
    )


@register.simple_block_tag
def qs_card_footer(content: str, attrs: str = "") -> SafeString:
    """Render a card footer."""
    return _render_card_part("qs_ui/card_footer.html", "qs-card-footer", content, attrs)


@register.simple_block_tag
def qs_dropdown(
    content: str,
    label: str = "Actions",
    variant: str = "outline",
    size: str = "default",
    align: str = "end",
    id: str = "",
    attrs: str = "",
) -> SafeString:
    """Render an Alpine dropdown menu following the WAI-ARIA menu button pattern.

    State is expressed through the same attributes Radix uses: the trigger
    carries ``aria-expanded`` and ``data-state`` and the menu carries
    ``data-state``.  Keyboard behavior lives in the kit's ``qsDropdown``
    Alpine component.
    """
    variant = _choice(variant, BUTTON_VARIANTS, tag="qs_dropdown", parameter="variant")
    size = _choice(size, BUTTON_SIZES, tag="qs_dropdown", parameter="size")
    align = _choice(align, DROPDOWN_ALIGNMENTS, tag="qs_dropdown", parameter="align")
    if id:
        if not _ID.fullmatch(id):
            raise TemplateSyntaxError(
                f"qs_dropdown: invalid id {id!r}; use letters, digits, '-' or '_'"
            )
        dropdown_id = id
    else:
        dropdown_id = f"qs-dropdown-{next(_DROPDOWN_IDS)}"

    trigger_classes = ["qs-btn", f"qs-btn-{variant}", "qs-dropdown-trigger"]
    if size != "default":
        trigger_classes.append(f"qs-btn-{size}")
    menu_classes = ["qs-dropdown-content", f"qs-dropdown-content-{align}"]

    return _render(
        "qs_ui/dropdown.html",
        attributes=_attribute_markup(attrs),
        trigger_classes=_classes(*trigger_classes),
        menu_classes=_classes(*menu_classes),
        dropdown_id=dropdown_id,
        label=label,
        content=content,
    )


@register.simple_block_tag
def qs_dropdown_item(
    content: str,
    href: str = "",
    disabled: Any = False,
    attrs: str = "",
) -> SafeString:
    """Render one dropdown menu item.

    A button item performs an in-page action; an ``href`` renders a link.  A
    disabled item keeps Radix's ``data-disabled`` attribute so focus navigation
    and styling share one contract.
    """
    attributes = _attribute_markup(attrs)
    disabled_flag = _truthy(disabled)
    disabled_markup = mark_safe(' aria-disabled="true" data-disabled="true"')
    if disabled_flag:
        attributes = mark_safe(  # noqa: S308 - both parts are already safe
            f"{attributes}{disabled_markup}"
        )

    return _render(
        "qs_ui/dropdown_item.html",
        content=content,
        href=href,
        disabled=disabled_flag,
        attributes=attributes,
    )
