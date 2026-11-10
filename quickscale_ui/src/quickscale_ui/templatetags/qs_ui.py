"""The ``qs_ui`` template tag library.

Every component is rendered through a tag, never by writing the component
classes in a module template.  Tags validate variant and size names and fail
loudly, so a typo is a template error instead of an unstyled control.

The library covers the kit v1 static components: button, badge, card, alert,
input, select, textarea, checkbox, radio, pagination, header, footer and the
flash-message region, plus the spike's dropdown.  The remaining interactive
widgets (dialog, tabs, toast, table, empty state, loading indicator, avatar,
breadcrumb) follow the same pattern in the next step.
"""

from __future__ import annotations

import itertools
import re
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape
from typing import Any, Final

from django import template
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.template import Context, TemplateSyntaxError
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
ALERT_VARIANTS: Final[tuple[str, ...]] = (
    "default",
    "info",
    "success",
    "warning",
    "destructive",
    "error",
)
ALERT_ROLES: Final[tuple[str, ...]] = ("alert", "status", "none")
DROPDOWN_ALIGNMENTS: Final[tuple[str, ...]] = ("start", "end")
BUTTON_TYPES: Final[tuple[str, ...]] = ("button", "submit", "reset")
INPUT_TYPES: Final[tuple[str, ...]] = (
    "text",
    "email",
    "password",
    "url",
    "tel",
    "search",
    "number",
    "date",
    "time",
    "datetime-local",
    "month",
    "week",
    "file",
)

#: The button size classes other than the implicit default size.
BUTTON_MODIFIERS: Final[tuple[str, ...]] = tuple(
    size for size in BUTTON_SIZES if size != "default"
)


@dataclass(frozen=True)
class ComponentContract:
    """One kit component's class suffixes, checked by the variant sync test.

    ``variants`` are the values a tag accepts for its ``variant`` argument,
    ``modifiers`` are the separately declared size classes, and ``parts`` are
    the nested component classes a partial may render.  The sync test compares
    ``.qs-<stem>-<suffix>`` selectors in the kit and project stylesheets with
    this declaration, so a forgotten or invented class fails the suite.
    """

    component: str
    stem: str
    variants: tuple[str, ...] = ()
    modifiers: tuple[str, ...] = ()
    parts: tuple[str, ...] = ()


COMPONENT_CONTRACTS: Final[tuple[ComponentContract, ...]] = (
    ComponentContract("button", "btn", BUTTON_VARIANTS, BUTTON_MODIFIERS),
    ComponentContract("badge", "badge", BADGE_VARIANTS),
    ComponentContract(
        "card",
        "card",
        parts=("header", "title", "description", "content", "footer"),
    ),
    ComponentContract(
        "dropdown",
        "dropdown",
        parts=("trigger", "chevron", "content", "content-start", "content-end", "item"),
    ),
    ComponentContract(
        "alert",
        "alert",
        ALERT_VARIANTS,
        parts=("title", "description"),
    ),
    ComponentContract("input", "input"),
    ComponentContract("label", "label"),
    ComponentContract("select", "select"),
    ComponentContract("textarea", "textarea"),
    ComponentContract(
        "checkbox",
        "checkbox",
        parts=("field", "control", "indicator"),
    ),
    ComponentContract(
        "radio",
        "radio",
        parts=("field", "control", "group", "indicator", "dot"),
    ),
    ComponentContract("pagination", "pagination", parts=("link", "ellipsis")),
    ComponentContract(
        "header",
        "header",
        parts=("inner", "brand", "nav", "link", "actions"),
    ),
    ComponentContract("footer", "footer", parts=("inner",)),
    ComponentContract("main", "main"),
    ComponentContract("messages", "messages"),
)

_CONTRACTS_BY_COMPONENT: Final[dict[str, ComponentContract]] = {
    contract.component: contract for contract in COMPONENT_CONTRACTS
}
_VARIANT_NAME = re.compile(r"^[a-z][a-z0-9-]*$")
_ATTRIBUTE_NAME = re.compile(r"^(?:hx|x)-[A-Za-z0-9_.:-]+$")
_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
_DROPDOWN_IDS = itertools.count(1)


def configured_extra_variants() -> dict[str, tuple[str, ...]]:
    """Return and validate the project-declared extra variants (P8).

    ``QS_UI_EXTRA_VARIANTS`` maps a component name to the additional variant
    names the project styles in its own CSS layer.  A key that names no
    variant-bearing component, or a name that shadows a declared variant or
    size modifier, is a configuration error rather than a silent no-op.
    """
    configured = getattr(settings, "QS_UI_EXTRA_VARIANTS", {})
    if not configured:
        return {}
    if not isinstance(configured, Mapping):
        raise ImproperlyConfigured(
            "QS_UI_EXTRA_VARIANTS must be a mapping of component names to "
            "variant name sequences"
        )

    resolved: dict[str, tuple[str, ...]] = {}
    for component, raw_variants in configured.items():
        contract = _CONTRACTS_BY_COMPONENT.get(component)
        if contract is None or not contract.variants:
            raise ImproperlyConfigured(
                f"QS_UI_EXTRA_VARIANTS: {component!r} names no variant-bearing "
                "kit component"
            )
        if isinstance(raw_variants, (str, bytes)) or not isinstance(
            raw_variants, Sequence
        ):
            raise ImproperlyConfigured(
                f"QS_UI_EXTRA_VARIANTS[{component!r}] must be a sequence of "
                "variant names"
            )
        _validate_extra_variant_names(component, contract, raw_variants)
        resolved[component] = tuple(raw_variants)
    return resolved


def _validate_extra_variant_names(
    component: str,
    contract: ComponentContract,
    raw_variants: Sequence[str],
) -> None:
    """Reject extra variants that cannot become a safe, unambiguous class."""
    seen: set[str] = set()
    for value in raw_variants:
        if not isinstance(value, str) or not _VARIANT_NAME.fullmatch(value):
            raise ImproperlyConfigured(
                f"QS_UI_EXTRA_VARIANTS[{component!r}]: {value!r} is not a "
                "lowercase class-name suffix"
            )
        if value in seen:
            raise ImproperlyConfigured(
                f"QS_UI_EXTRA_VARIANTS[{component!r}]: duplicate variant {value!r}"
            )
        if (
            value in contract.variants
            or value in contract.modifiers
            or value in contract.parts
        ):
            raise ImproperlyConfigured(
                f"QS_UI_EXTRA_VARIANTS[{component!r}]: {value!r} shadows a "
                "declared variant, modifier or part"
            )
        seen.add(value)


def extra_variants(component: str) -> tuple[str, ...]:
    """Return the project-declared extra variants for one component."""
    return configured_extra_variants().get(component, ())


def _variant(value: Any, component: str, *, tag: str) -> str:
    """Return a validated variant, accepting the project's declared extras."""
    allowed = _CONTRACTS_BY_COMPONENT[component].variants + extra_variants(component)
    text = str(value)
    if text not in allowed:
        raise TemplateSyntaxError(
            f"{tag}: unknown variant {text!r}; expected one of {', '.join(allowed)}"
        )
    return text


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


def _nonempty(value: Any, *, tag: str, parameter: str) -> str:
    """Return a required text argument, or raise a template syntax error."""
    text = str(value)
    if not text.strip():
        raise TemplateSyntaxError(f"{tag}: {parameter} is required")
    return text


def _validated_id(value: str, *, tag: str) -> str:
    """Return an id argument that cannot break out of the attribute."""
    if value and not _ID.fullmatch(value):
        raise TemplateSyntaxError(
            f"{tag}: invalid id {value!r}; use letters, digits, '-' or '_'"
        )
    return value


def _optional_text(value: Any) -> str:
    """Render an optional textual attribute, preserving a numeric zero."""
    if value is None or value is False or value == "":
        return ""
    return str(value)


def _non_negative_int(value: Any, *, tag: str, parameter: str) -> str:
    """Render an optional non-negative integer attribute, preserving zero."""
    if value is None or value is False or value == "":
        return ""
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise TemplateSyntaxError(f"{tag}: {parameter} must be an integer") from exc
    if number < 0:
        raise TemplateSyntaxError(f"{tag}: {parameter} must not be negative")
    return str(number)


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


def _render_part(
    template_name: str,
    class_name: str,
    content: str,
    attrs: str,
) -> SafeString:
    """Render one component part around its block content."""
    return _render(
        template_name,
        content=content,
        class_name=class_name,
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
) -> SafeString:
    """Render a native input on the kit classes.

    The type is a closed set of text-like inputs; checkbox, radio, select and
    textarea have their own tags.  ``invalid`` renders ``aria-invalid`` for the
    kit's error styling.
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
) -> SafeString:
    """Render a native select; the block content supplies the options."""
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
        attributes=_attribute_markup(attrs),
    )


def _required_choice_label(content: str, *, tag: str) -> str:
    """Require the label text that names a checkbox or radio control."""
    if not str(content).strip():
        raise TemplateSyntaxError(f"{tag}: label content is required")
    return content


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
) -> SafeString:
    """Render a native checkbox and its label.

    The native input keeps its keyboard behavior; the kit's ``:checked``
    selectors show the same indicator the island checkbox renders from Radix's
    ``data-state`` attributes.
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
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
def qs_radio_group(
    content: str,
    legend: str = "",
    attrs: str = "",
) -> SafeString:
    """Render a radio group as a fieldset with its accessible legend."""
    legend = _nonempty(legend, tag="qs_radio_group", parameter="legend")
    return _render(
        "qs_ui/radio_group.html",
        content=content,
        legend=legend,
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


@register.simple_block_tag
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


@register.simple_block_tag
def qs_footer(content: str, attrs: str = "") -> SafeString:
    """Render the page footer landmark and its inner layout row."""
    return _render(
        "qs_ui/footer.html",
        content=content,
        attributes=_attribute_markup(attrs),
    )


@register.simple_block_tag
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
def qs_messages(context: Context) -> dict[str, list[dict[str, str]]]:
    """Render Django's pending messages into the ``#qs-messages`` region.

    The region is always present, empty or not, so an htmx out-of-band swap can
    replace it.  Individual alerts suppress their own role because the region
    announces once.
    """
    pending = context.get("messages") or ()
    rendered = [
        {
            "variant": _message_variant(str(getattr(message, "tags", "")).split()),
            "text": str(message),
        }
        for message in pending
    ]
    return {"messages": rendered}
