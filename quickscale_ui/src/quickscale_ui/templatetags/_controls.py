"""Button, badge, card, alert, form-control and pagination tags for ``qs_ui``."""

from __future__ import annotations

from typing import Any

from django.template import TemplateSyntaxError
from django.utils.safestring import SafeString

from quickscale_ui.templatetags._core import (
    ALERT_ROLES,
    BUTTON_SIZES,
    BUTTON_TYPES,
    INPUT_TYPES,
    _attribute_markup,
    _choice,
    _classes,
    _non_negative_int,
    _nonempty,
    _optional_text,
    _render,
    _render_part,
    _truthy,
    _validated_id,
    _variant,
    register,
)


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
    variant = _variant(variant, "button", tag="qs_button")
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
    variant = _variant(variant, "badge", tag="qs_badge")
    return _render(
        "qs_ui/badge.html",
        content=content,
        classes=_classes("qs-badge", f"qs-badge-{variant}"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_card(content: str, attrs: str = "") -> SafeString:
    """Render a card container."""
    return _render_part("qs_ui/card.html", "qs-card", content, attrs)


@register.simple_block_tag
def qs_card_header(content: str, attrs: str = "") -> SafeString:
    """Render a card header."""
    return _render_part("qs_ui/card_header.html", "qs-card-header", content, attrs)


@register.simple_block_tag
def qs_card_title(content: str, attrs: str = "") -> SafeString:
    """Render a card title."""
    return _render_part("qs_ui/card_title.html", "qs-card-title", content, attrs)


@register.simple_block_tag
def qs_card_description(content: str, attrs: str = "") -> SafeString:
    """Render a card description."""
    return _render_part(
        "qs_ui/card_description.html", "qs-card-description", content, attrs
    )


@register.simple_block_tag
def qs_card_content(content: str, attrs: str = "") -> SafeString:
    """Render a card content block."""
    return _render_part("qs_ui/card_content.html", "qs-card-content", content, attrs)


@register.simple_block_tag
def qs_card_footer(content: str, attrs: str = "") -> SafeString:
    """Render a card footer."""
    return _render_part("qs_ui/card_footer.html", "qs-card-footer", content, attrs)


@register.simple_block_tag
def qs_alert(
    content: str,
    variant: str = "default",
    role: str = "alert",
    attrs: str = "",
) -> SafeString:
    """Render an alert on the kit classes.

    The ``role`` argument is ``alert`` for a static message, ``status`` for a
    polite announcement, or ``none`` when an enclosing live region (the flash
    messages region) already announces the content.
    """
    variant = _variant(variant, "alert", tag="qs_alert")
    role_name = _choice(role, ALERT_ROLES, tag="qs_alert", parameter="role")
    return _render(
        "qs_ui/alert.html",
        content=content,
        variant=variant,
        role="" if role_name == "none" else role_name,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_alert_title(content: str, attrs: str = "") -> SafeString:
    """Render an alert title."""
    return _render_part("qs_ui/alert_title.html", "qs-alert-title", content, attrs)


@register.simple_block_tag
def qs_alert_description(content: str, attrs: str = "") -> SafeString:
    """Render an alert description."""
    return _render_part(
        "qs_ui/alert_description.html", "qs-alert-description", content, attrs
    )


@register.simple_block_tag
def qs_label(content: str, for_id: str = "", attrs: str = "") -> SafeString:
    """Render a form label bound to ``for_id``."""
    return _render(
        "qs_ui/label.html",
        content=content,
        for_id=_validated_id(for_id, tag="qs_label"),
        attributes=_attribute_markup(attrs),
    )


def _describedby_ids(value: Any, *, tag: str) -> str:
    """Return a validated ``aria-describedby`` value of space-separated ids.

    Each token must be an id the kit's id grammar accepts, so the value
    cannot break out of the attribute; duplicates collapse in order.
    """
    if value is None or value is False:
        return ""
    validated: list[str] = []
    for token in str(value).split():
        try:
            _validated_id(token, tag=tag)
        except TemplateSyntaxError as exc:
            raise TemplateSyntaxError(
                f"{tag}: invalid describedby {token!r}; use space-separated element ids"
            ) from exc
        validated.append(token)
    return " ".join(dict.fromkeys(validated))


@register.simple_tag
def qs_input(
    type: str = "text",
    name: str = "",
    id: str = "",
    value: str = "",
    placeholder: str = "",
    autocomplete: str = "",
    min: str = "",
    max: str = "",
    step: str = "",
    pattern: str = "",
    maxlength: Any = "",
    minlength: Any = "",
    inputmode: str = "",
    required: Any = False,
    disabled: Any = False,
    readonly: Any = False,
    invalid: Any = False,
    attrs: str = "",
    describedby: Any = "",
) -> SafeString:
    """Render a native input on the kit classes.

    The type is a closed set of text-like inputs; checkbox, radio, select and
    textarea have their own tags.  ``invalid`` renders ``aria-invalid`` for the
    kit's error styling, and ``describedby`` names the help/error elements
    describing the control, matching the Django form renderer's attributes.
    """
    input_type = _choice(type, INPUT_TYPES, tag="qs_input", parameter="type")
    if input_type == "file" and value:
        raise TemplateSyntaxError("qs_input: a file input does not take a value")
    return _render(
        "qs_ui/input.html",
        input_type=input_type,
        name=name,
        id=_validated_id(id, tag="qs_input"),
        value=_optional_text(value),
        placeholder=placeholder,
        autocomplete=autocomplete,
        min=_optional_text(min),
        max=_optional_text(max),
        step=_optional_text(step),
        pattern=_optional_text(pattern),
        maxlength=_non_negative_int(maxlength, tag="qs_input", parameter="maxlength"),
        minlength=_non_negative_int(minlength, tag="qs_input", parameter="minlength"),
        inputmode=inputmode,
        required=_truthy(required),
        disabled=_truthy(disabled),
        readonly=_truthy(readonly),
        invalid=_truthy(invalid),
        describedby=_describedby_ids(describedby, tag="qs_input"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_textarea(
    content: str,
    name: str = "",
    id: str = "",
    placeholder: str = "",
    rows: Any = "",
    cols: Any = "",
    maxlength: Any = "",
    required: Any = False,
    disabled: Any = False,
    readonly: Any = False,
    invalid: Any = False,
    attrs: str = "",
    describedby: Any = "",
) -> SafeString:
    """Render a textarea on the kit classes."""
    return _render(
        "qs_ui/textarea.html",
        content=content,
        name=name,
        id=_validated_id(id, tag="qs_textarea"),
        placeholder=placeholder,
        rows=_non_negative_int(rows, tag="qs_textarea", parameter="rows"),
        cols=_non_negative_int(cols, tag="qs_textarea", parameter="cols"),
        maxlength=_non_negative_int(
            maxlength, tag="qs_textarea", parameter="maxlength"
        ),
        required=_truthy(required),
        disabled=_truthy(disabled),
        readonly=_truthy(readonly),
        invalid=_truthy(invalid),
        describedby=_describedby_ids(describedby, tag="qs_textarea"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_select(
    content: str,
    name: str = "",
    id: str = "",
    multiple: Any = False,
    size: Any = "",
    required: Any = False,
    disabled: Any = False,
    invalid: Any = False,
    attrs: str = "",
    aria_label: str = "",
    describedby: Any = "",
) -> SafeString:
    """Render a native select; the block content supplies the options.

    ``aria_label`` names the control when no visible label is bound to its
    ``id``, as in a row-scoped control; it renders as the native
    ``aria-label`` attribute.
    """
    return _render(
        "qs_ui/select.html",
        content=content,
        name=name,
        id=_validated_id(id, tag="qs_select"),
        multiple=_truthy(multiple),
        size=_non_negative_int(size, tag="qs_select", parameter="size"),
        required=_truthy(required),
        disabled=_truthy(disabled),
        invalid=_truthy(invalid),
        describedby=_describedby_ids(describedby, tag="qs_select"),
        attributes=_attribute_markup(attrs),
        aria_label=_optional_text(aria_label),
    )


def _required_choice_label(content: str, *, tag: str) -> str:
    """Require the label text that names a checkbox or radio control."""
    if not str(content).strip():
        raise TemplateSyntaxError(f"{tag}: label content is required")
    return content


@register.simple_block_tag
def qs_field_help(
    content: str,
    id: str = "",
    attrs: str = "",
) -> SafeString:
    """Render a field's help text under its stable id.

    ``id`` is the element the control's ``describedby`` names, matching the
    ``{field_id}_helptext`` element the Django form renderer emits.
    """
    return _render(
        "qs_ui/field_help.html",
        content=content,
        id=_validated_id(id, tag="qs_field_help"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_field_errors(
    content: str,
    id: str = "",
    attrs: str = "",
) -> SafeString:
    """Render a field's errors as the kit error alert under its stable id.

    The block content supplies one ``qs_alert_description`` per message;
    ``id`` is the ``{field_id}_error`` element the control's (or its
    group's fieldset's) ``describedby`` names.
    """
    return _render(
        "qs_ui/field_errors.html",
        content=content,
        id=_validated_id(id, tag="qs_field_errors"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_checkbox(
    content: str,
    name: str = "",
    id: str = "",
    value: str = "",
    checked: Any = False,
    required: Any = False,
    disabled: Any = False,
    attrs: str = "",
    invalid: Any = False,
    describedby: Any = "",
) -> SafeString:
    """Render a native checkbox and its label.

    The native input keeps its keyboard behavior; the kit's ``:checked``
    selectors show the same indicator the island checkbox renders from Radix's
    ``data-state`` attributes.  ``invalid`` and ``describedby`` carry the
    same field feedback attributes as the other scalar controls.
    """
    return _render(
        "qs_ui/checkbox.html",
        content=_required_choice_label(content, tag="qs_checkbox"),
        name=name,
        id=_validated_id(id, tag="qs_checkbox"),
        value=_optional_text(value),
        checked=_truthy(checked),
        required=_truthy(required),
        disabled=_truthy(disabled),
        invalid=_truthy(invalid),
        describedby=_describedby_ids(describedby, tag="qs_checkbox"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_radio_group(
    content: str,
    legend: str = "",
    attrs: str = "",
    describedby: Any = "",
) -> SafeString:
    """Render a radio group as a fieldset with its accessible legend.

    ``describedby`` names the group's help/error elements on the fieldset,
    the named-group association the Django form renderer emits.
    """
    legend = _nonempty(legend, tag="qs_radio_group", parameter="legend")
    return _render(
        "qs_ui/radio_group.html",
        content=content,
        legend=legend,
        describedby=_describedby_ids(describedby, tag="qs_radio_group"),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_radio(
    content: str,
    name: str = "",
    id: str = "",
    value: str = "",
    checked: Any = False,
    required: Any = False,
    disabled: Any = False,
    attrs: str = "",
    invalid: Any = False,
) -> SafeString:
    """Render one native radio and its label inside a ``qs_radio_group``."""
    name = _nonempty(name, tag="qs_radio", parameter="name")
    return _render(
        "qs_ui/radio.html",
        content=_required_choice_label(content, tag="qs_radio"),
        name=name,
        id=_validated_id(id, tag="qs_radio"),
        value=_optional_text(value),
        checked=_truthy(checked),
        required=_truthy(required),
        disabled=_truthy(disabled),
        invalid=_truthy(invalid),
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_pagination(
    content: str,
    label: str = "Pagination",
    attrs: str = "",
) -> SafeString:
    """Render a pagination landmark around its links."""
    label = _nonempty(label, tag="qs_pagination", parameter="label")
    return _render(
        "qs_ui/pagination.html",
        content=content,
        label=label,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_pagination_link(
    content: str,
    href: str = "",
    current: Any = False,
    disabled: Any = False,
    attrs: str = "",
) -> SafeString:
    """Render one pagination item.

    A disabled item renders a span with ``aria-disabled``; a current item
    carries ``aria-current="page"``; any other item is a link.
    """
    is_current = _truthy(current)
    is_disabled = _truthy(disabled)
    if is_disabled:
        href = ""
    if not href and not is_current and not is_disabled:
        raise TemplateSyntaxError(
            "qs_pagination_link: pass href, current=True or disabled=True"
        )
    return _render(
        "qs_ui/pagination_link.html",
        content=content,
        href=href,
        current=is_current,
        disabled=is_disabled,
        attributes=_attribute_markup(attrs),
    )


@register.simple_tag
def qs_pagination_ellipsis(attrs: str = "") -> SafeString:
    """Render the decorative gap between pagination ranges."""
    return _render(
        "qs_ui/pagination_ellipsis.html",
        attributes=_attribute_markup(attrs),
    )
