"""Table, empty state, loading, avatar, breadcrumb and message tags for ``qs_ui``."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from django.template import Context, TemplateSyntaxError
from django.utils.safestring import SafeString

from quickscale_ui.templatetags._core import (
    TABLE_SCOPES,
    _attribute_markup,
    _choice,
    _classes,
    _nonempty,
    _positive_int,
    _render,
    _required_content,
    _truthy,
    register,
)


@register.simple_block_tag
def qs_table(content: str, caption: str = "", attrs: str = "") -> SafeString:
    """Render a table inside the kit's horizontal-scroll wrapper."""
    return _render(
        "qs_ui/table.html",
        content=content,
        caption=caption,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_table_header(content: str, attrs: str = "") -> SafeString:
    """Render a table head section."""
    return _render(
        "qs_ui/table_header.html",
        content=content,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_table_body(content: str, attrs: str = "") -> SafeString:
    """Render a table body section."""
    return _render(
        "qs_ui/table_body.html",
        content=content,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_table_footer(content: str, attrs: str = "") -> SafeString:
    """Render a table footer section."""
    return _render(
        "qs_ui/table_footer.html",
        content=content,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_table_row(
    content: str,
    selected: Any = False,
    attrs: str = "",
) -> SafeString:
    """Render one table row; ``selected`` sets Radix's selected state."""
    return _render(
        "qs_ui/table_row.html",
        content=content,
        selected=_truthy(selected),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_table_head(
    content: str,
    scope: str = "col",
    colspan: Any = "",
    rowspan: Any = "",
    attrs: str = "",
) -> SafeString:
    """Render one table header cell with its scope and optional spans."""
    scope_name = _choice(scope, TABLE_SCOPES, tag="qs_table_head", parameter="scope")
    return _render(
        "qs_ui/table_head.html",
        content=content,
        scope=scope_name,
        colspan=_positive_int(colspan, tag="qs_table_head", parameter="colspan"),
        rowspan=_positive_int(rowspan, tag="qs_table_head", parameter="rowspan"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_table_cell(
    content: str,
    colspan: Any = "",
    rowspan: Any = "",
    attrs: str = "",
) -> SafeString:
    """Render one table data cell with optional spans."""
    return _render(
        "qs_ui/table_cell.html",
        content=content,
        colspan=_positive_int(colspan, tag="qs_table_cell", parameter="colspan"),
        rowspan=_positive_int(rowspan, tag="qs_table_cell", parameter="rowspan"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_empty(content: str, attrs: str = "") -> SafeString:
    """Render an empty-state container."""
    return _render(
        "qs_ui/empty.html",
        content=content,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_empty_icon(content: str, attrs: str = "") -> SafeString:
    """Render the decorative icon circle in an empty state."""
    return _render(
        "qs_ui/empty_icon.html",
        content=content,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_empty_title(content: str, attrs: str = "") -> SafeString:
    """Render an empty state's title."""
    return _render(
        "qs_ui/empty_title.html",
        content=_required_content(content, tag="qs_empty_title"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_empty_description(content: str, attrs: str = "") -> SafeString:
    """Render an empty state's explanation."""
    return _render(
        "qs_ui/empty_description.html",
        content=_required_content(content, tag="qs_empty_description"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_empty_actions(content: str, attrs: str = "") -> SafeString:
    """Render an empty state's action row."""
    return _render(
        "qs_ui/empty_actions.html",
        content=content,
        attributes=_attribute_markup(attrs),
    )


@register.simple_tag
def qs_loading(
    label: str = "Loading",
    htmx: Any = False,
    attrs: str = "",
) -> SafeString:
    """Render a status spinner; ``htmx`` adds htmx's ``htmx-indicator`` hook."""
    label = _nonempty(label, tag="qs_loading", parameter="label")
    classes = ["qs-loading"]
    if _truthy(htmx):
        classes.append("htmx-indicator")
    return _render(
        "qs_ui/loading.html",
        label=label,
        classes=_classes(*classes),
        attributes=_attribute_markup(attrs),
    )


@register.simple_tag
def qs_avatar(
    src: str = "",
    alt: str = "",
    initials: str = "",
    label: str = "",
    attrs: str = "",
) -> SafeString:
    """Render an avatar image with an initials fallback.

    ``qsAvatar`` swaps in the fallback when the image fails to load.  When
    ``src`` is set, ``alt`` or ``label`` must name the image; the same name is
    carried on the avatar element, so it survives the image failure.  ``label``
    makes the whole avatar a single ``role="img"`` announcement.
    """
    initials = _nonempty(initials, tag="qs_avatar", parameter="initials")
    label = str(label).strip()
    alt = str(alt).strip()
    if src and not alt and not label:
        raise TemplateSyntaxError("qs_avatar: alt or label is required when src is set")
    return _render(
        "qs_ui/avatar.html",
        src=src,
        initials=initials,
        aria_label=label or alt,
        state="loaded" if src else "fallback",
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_breadcrumb(
    content: str,
    label: str = "Breadcrumb",
    attrs: str = "",
) -> SafeString:
    """Render a breadcrumb navigation landmark around its list."""
    label = _nonempty(label, tag="qs_breadcrumb", parameter="label")
    return _render(
        "qs_ui/breadcrumb.html",
        content=content,
        label=label,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_breadcrumb_link(
    content: str,
    href: str = "",
    attrs: str = "",
) -> SafeString:
    """Render one breadcrumb link item."""
    href = _nonempty(href, tag="qs_breadcrumb_link", parameter="href")
    return _render(
        "qs_ui/breadcrumb_link.html",
        content=_required_content(content, tag="qs_breadcrumb_link"),
        href=href,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_breadcrumb_page(content: str, attrs: str = "") -> SafeString:
    """Render the current page as the breadcrumb's ``aria-current`` item."""
    return _render(
        "qs_ui/breadcrumb_page.html",
        content=_required_content(content, tag="qs_breadcrumb_page"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_tag
def qs_breadcrumb_separator(attrs: str = "") -> SafeString:
    """Render the decorative separator between breadcrumb items."""
    return _render(
        "qs_ui/breadcrumb_separator.html",
        attributes=_attribute_markup(attrs),
    )


def _message_variant(tags: Sequence[str]) -> str:
    """Map Django's message tags to an alert variant."""
    if "error" in tags:
        return "error"
    if "warning" in tags:
        return "warning"
    if "success" in tags:
        return "success"
    if "info" in tags or "debug" in tags:
        return "info"
    return "default"


@register.inclusion_tag("qs_ui/messages.html", takes_context=True)
def qs_messages(context: Context) -> dict[str, object]:
    """Render Django's pending messages into the ``#qs-messages`` region.

    The region is always present, empty or not, so an htmx out-of-band swap can
    replace it.  Individual alerts suppress their own role because the region
    announces once.  ``oob`` adds the out-of-band attribute the middleware
    uses for its response attachment.
    """
    return {
        "messages": serialize_messages(context.get("messages") or ()),
        "oob": bool(context.get("qs_messages_oob", False)),
    }


def serialize_messages(messages: Iterable[Any]) -> list[dict[str, str]]:
    """Map Django messages to the alert-variant payload the region renders."""
    return [
        {
            "variant": _message_variant(str(getattr(message, "tags", "")).split()),
            "text": str(message),
        }
        for message in messages
    ]
