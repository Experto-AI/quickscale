"""Header, footer, main and interactive widget tags for ``qs_ui``."""

from __future__ import annotations

import itertools
from functools import wraps
from inspect import getfullargspec, unwrap
from typing import Any

from django.template import TemplateSyntaxError
from django.template.library import SimpleBlockNode, parse_bits
from django.utils.inspect import lazy_annotations
from django.utils.safestring import SafeString, mark_safe

from quickscale_ui.templatetags._core import (
    BUTTON_SIZES,
    DROPDOWN_ALIGNMENTS,
    TOAST_ROLES,
    _ID,
    _attribute_markup,
    _choice,
    _classes,
    _non_negative_int,
    _nonempty,
    _render,
    _render_part,
    _required_content,
    _truthy,
    _validated_id,
    _variant,
    register,
)

_DROPDOWN_IDS = itertools.count(1)
_DIALOG_IDS = itertools.count(1)


class _BlockVisibilityNode(SimpleBlockNode):
    """A block tag whose nested blocks template inheritance can discover.

    Django's ``SimpleBlockNode`` hides its nodelist from
    ``ExtendsNode.get_nodes_by_type``, so a ``{% block %}`` nested inside a
    component tag cannot be overridden with ``{{ block.super }}``.  The layout
    tags opt in to traversal so ``base.html`` can nest the nav and content
    blocks inside them while a child template still extends the parent block.
    """

    child_nodelists = ("nodelist",)


def _layout_block_tag(func: Any) -> Any:
    """Register a layout block tag that exposes its inner blocks to inheritance."""
    with lazy_annotations():
        (
            params,
            varargs,
            varkw,
            defaults,
            kwonly,
            kwonly_defaults,
            _,
        ) = getfullargspec(unwrap(func))
    function_name = func.__name__
    end_name = f"end{function_name}"

    @wraps(func)
    def compile_func(parser: Any, token: Any) -> _BlockVisibilityNode:
        tag_params = params.copy()
        if not tag_params or tag_params[0] != "content":
            raise TemplateSyntaxError(
                f"'{function_name}' must have a first argument of 'content'"
            )
        del tag_params[0]

        bits = token.split_contents()[1:]
        target_var = None
        if len(bits) >= 2 and bits[-2] == "as":
            target_var = bits[-1]
            bits = bits[:-2]

        nodelist = parser.parse((end_name,))
        parser.delete_first_token()

        args, kwargs = parse_bits(
            parser,
            bits,
            tag_params,
            varargs,
            varkw,
            defaults,
            kwonly,
            kwonly_defaults,
            False,
            function_name,
        )
        return _BlockVisibilityNode(nodelist, func, False, args, kwargs, target_var)

    register.tag(function_name, compile_func)
    return func


@_layout_block_tag
def qs_header(content: str, attrs: str = "") -> SafeString:
    """Render the page header landmark and its inner layout row."""
    return _render(
        "qs_ui/header.html",
        content=content,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_header_brand(content: str, href: str = "", attrs: str = "") -> SafeString:
    """Render the header brand as a link when ``href`` is given."""
    return _render(
        "qs_ui/header_brand.html",
        content=content,
        href=href,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_header_nav(content: str, label: str = "Main", attrs: str = "") -> SafeString:
    """Render the header navigation landmark."""
    label = _nonempty(label, tag="qs_header_nav", parameter="label")
    return _render(
        "qs_ui/header_nav.html",
        content=content,
        label=label,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_header_link(
    content: str,
    href: str = "",
    current: Any = False,
    attrs: str = "",
) -> SafeString:
    """Render one header navigation link."""
    href = _nonempty(href, tag="qs_header_link", parameter="href")
    return _render(
        "qs_ui/header_link.html",
        content=content,
        href=href,
        current=_truthy(current),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_header_actions(content: str, attrs: str = "") -> SafeString:
    """Render the header's trailing actions."""
    return _render(
        "qs_ui/header_actions.html",
        content=content,
        attributes=_attribute_markup(attrs),
    )


@_layout_block_tag
def qs_footer(content: str, attrs: str = "") -> SafeString:
    """Render the page footer landmark and its inner layout row."""
    return _render(
        "qs_ui/footer.html",
        content=content,
        attributes=_attribute_markup(attrs),
    )


@_layout_block_tag
def qs_main(content: str, id: str = "", attrs: str = "") -> SafeString:
    """Render the page's main landmark."""
    return _render(
        "qs_ui/main.html",
        content=content,
        id=_validated_id(id, tag="qs_main"),
        attributes=_attribute_markup(attrs),
    )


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
    variant = _variant(variant, "button", tag="qs_dropdown")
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


@register.simple_block_tag
def qs_dialog(
    content: str,
    trigger: str = "",
    title: str = "",
    description: str = "",
    id: str = "",
    trigger_variant: str = "outline",
    trigger_size: str = "default",
    close_label: str = "Close",
    attrs: str = "",
) -> SafeString:
    """Render a modal native ``<dialog>`` and the button that opens it.

    ``showModal`` supplies the modal focus trap; the ``qsDialog`` Alpine
    component keeps the trigger's ``aria-expanded``/``data-state`` and the
    dialog's ``data-state`` in step and restores focus to the trigger on close.
    The title and description render inside the dialog, so
    ``aria-labelledby`` and ``aria-describedby`` always point at real nodes.
    """
    trigger = _nonempty(trigger, tag="qs_dialog", parameter="trigger")
    title = _nonempty(title, tag="qs_dialog", parameter="title")
    close_label = _nonempty(close_label, tag="qs_dialog", parameter="close_label")
    variant = _variant(trigger_variant, "button", tag="qs_dialog")
    size = _choice(
        trigger_size, BUTTON_SIZES, tag="qs_dialog", parameter="trigger_size"
    )
    dialog_id = _validated_id(id, tag="qs_dialog")
    if not dialog_id:
        dialog_id = f"qs-dialog-{next(_DIALOG_IDS)}"
    trigger_classes = ["qs-btn", f"qs-btn-{variant}", "qs-dialog-trigger"]
    if size != "default":
        trigger_classes.append(f"qs-btn-{size}")
    return _render(
        "qs_ui/dialog.html",
        content=content,
        attributes=_attribute_markup(attrs),
        dialog_id=dialog_id,
        trigger=trigger,
        trigger_classes=_classes(*trigger_classes),
        title=title,
        description=description,
        close_label=close_label,
    )


@register.simple_block_tag
def qs_dialog_body(content: str, attrs: str = "") -> SafeString:
    """Render the dialog's content region."""
    return _render_part("qs_ui/dialog_body.html", "qs-dialog-body", content, attrs)


@register.simple_block_tag
def qs_dialog_footer(content: str, attrs: str = "") -> SafeString:
    """Render the dialog's action row."""
    return _render_part("qs_ui/dialog_footer.html", "qs-dialog-footer", content, attrs)


@register.simple_block_tag
def qs_tabs(content: str, id: str = "", attrs: str = "") -> SafeString:
    """Render a tab set; nested triggers and panels name it through ``for_id``.

    One trigger and its matching panel pass ``selected=True``; the ``qsTabs``
    Alpine component enforces the roving tabindex afterwards.
    """
    tabs_id = _nonempty(id, tag="qs_tabs", parameter="id")
    tabs_id = _validated_id(tabs_id, tag="qs_tabs")
    return _render(
        "qs_ui/tabs.html",
        content=content,
        tabs_id=tabs_id,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_tabs_list(content: str, label: str = "Tabs", attrs: str = "") -> SafeString:
    """Render a tab set's ``role="tablist"`` container."""
    label = _nonempty(label, tag="qs_tabs_list", parameter="label")
    return _render(
        "qs_ui/tabs_list.html",
        content=content,
        label=label,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_tabs_trigger(
    content: str,
    for_id: str = "",
    target: str = "",
    selected: Any = False,
    attrs: str = "",
) -> SafeString:
    """Render one tab button for the tab set named by ``for_id``."""
    tabset_id = _validated_id(
        _nonempty(for_id, tag="qs_tabs_trigger", parameter="for_id"),
        tag="qs_tabs_trigger",
    )
    tab_target = _validated_id(
        _nonempty(target, tag="qs_tabs_trigger", parameter="target"),
        tag="qs_tabs_trigger",
    )
    return _render(
        "qs_ui/tabs_trigger.html",
        content=_required_content(content, tag="qs_tabs_trigger"),
        tab_id=f"{tabset_id}-{tab_target}-tab",
        panel_id=f"{tabset_id}-{tab_target}-panel",
        target=tab_target,
        selected=_truthy(selected),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_tabs_content(
    content: str,
    for_id: str = "",
    target: str = "",
    selected: Any = False,
    attrs: str = "",
) -> SafeString:
    """Render one ``role="tabpanel"`` for the tab set named by ``for_id``."""
    tabset_id = _validated_id(
        _nonempty(for_id, tag="qs_tabs_content", parameter="for_id"),
        tag="qs_tabs_content",
    )
    tab_target = _validated_id(
        _nonempty(target, tag="qs_tabs_content", parameter="target"),
        tag="qs_tabs_content",
    )
    return _render(
        "qs_ui/tabs_content.html",
        content=content,
        tab_id=f"{tabset_id}-{tab_target}-tab",
        panel_id=f"{tabset_id}-{tab_target}-panel",
        selected=_truthy(selected),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_toast_region(
    content: str,
    label: str = "Notifications",
    attrs: str = "",
) -> SafeString:
    """Render the fixed region that holds toast notifications."""
    label = _nonempty(label, tag="qs_toast_region", parameter="label")
    return _render(
        "qs_ui/toast_region.html",
        content=content,
        label=label,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_toast(
    content: str,
    title: str = "",
    description: str = "",
    role: str = "status",
    duration: Any = 5000,
    close_label: str = "Dismiss",
    id: str = "",
    attrs: str = "",
) -> SafeString:
    """Render one toast with a live role, a dismiss button and a timeout.

    ``duration`` is milliseconds before the toast dismisses itself; ``0`` keeps
    it until the reader dismisses it.  The ``qsToast`` Alpine component pauses
    the countdown while the toast has pointer or keyboard focus.
    """
    title = _nonempty(title, tag="qs_toast", parameter="title")
    close_label = _nonempty(close_label, tag="qs_toast", parameter="close_label")
    role_name = _choice(role, TOAST_ROLES, tag="qs_toast", parameter="role")
    duration_value = _non_negative_int(duration, tag="qs_toast", parameter="duration")
    return _render(
        "qs_ui/toast.html",
        content=content,
        attributes=_attribute_markup(attrs),
        toast_id=_validated_id(id, tag="qs_toast"),
        title=title,
        description=description,
        role=role_name,
        duration=duration_value,
        close_label=close_label,
    )
