"""The ``qs_ui`` template tag library.

Every component is rendered through a tag, never by writing the component
classes in a module template.  Tags validate variant and size names and fail
loudly, so a typo is a template error instead of an unstyled control.

The library covers the kit v1 component set: button, badge, card, alert,
input, select, textarea, checkbox, radio, pagination, header, footer and the
flash-message region; the interactive widgets (dialog, dropdown, tabs, toast);
and the app set (table, empty state, loading indicator, avatar, breadcrumb).
It also inlines the vendored Lucide icon set through ``{% qs_icon %}`` and
renders the document head through ``{% qs_head %}``.
Widgets express state through Radix's attributes (``data-state``,
``aria-selected``, …); their keyboard behavior lives in the kit's Alpine
components.
"""

from __future__ import annotations

import itertools
import json
import re
import shlex
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from html import escape
from pathlib import Path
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
TOAST_ROLES: Final[tuple[str, ...]] = ("status", "alert")
TABLE_SCOPES: Final[tuple[str, ...]] = ("col", "row")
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
    ComponentContract("field", "field", parts=("help",)),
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
    ComponentContract(
        "dialog",
        "dialog",
        parts=(
            "trigger",
            "header",
            "title",
            "description",
            "body",
            "footer",
            "close",
        ),
    ),
    ComponentContract("tabs", "tabs", parts=("list", "trigger", "content")),
    ComponentContract(
        "toast", "toast", parts=("region", "title", "description", "close")
    ),
    ComponentContract(
        "table",
        "table",
        parts=(
            "wrap",
            "caption",
            "header",
            "body",
            "footer",
            "row",
            "head",
            "cell",
        ),
    ),
    ComponentContract(
        "empty", "empty", parts=("icon", "title", "description", "actions")
    ),
    ComponentContract("loading", "loading", parts=("spinner",)),
    ComponentContract("avatar", "avatar", parts=("image", "fallback")),
    ComponentContract(
        "breadcrumb",
        "breadcrumb",
        parts=("list", "item", "link", "page", "separator"),
    ),
)

_CONTRACTS_BY_COMPONENT: Final[dict[str, ComponentContract]] = {
    contract.component: contract for contract in COMPONENT_CONTRACTS
}
_VARIANT_NAME = re.compile(r"^[a-z][a-z0-9-]*$")
_ATTRIBUTE_NAME = re.compile(r"^(?:hx|x)-[A-Za-z0-9_.:-]+$")
_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
_ICON_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_ICON_BODY = re.compile(r"<svg\b[^>]*>(?P<body>.*)</svg>", re.DOTALL)
_ICON_VIEWBOX = re.compile(r'viewBox="([^"]*)"')
ICON_DIR: Final[Path] = Path(__file__).resolve().parent.parent / "icons"
_DROPDOWN_IDS = itertools.count(1)
_DIALOG_IDS = itertools.count(1)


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


def _positive_int(value: Any, *, tag: str, parameter: str) -> str:
    """Render an optional positive integer attribute such as ``colspan``."""
    rendered = _non_negative_int(value, tag=tag, parameter=parameter)
    if rendered == "0":
        raise TemplateSyntaxError(f"{tag}: {parameter} must be positive")
    return rendered


def _required_content(content: str, *, tag: str) -> str:
    """Require block content that carries the component's meaning or name."""
    if not str(content).strip():
        raise TemplateSyntaxError(f"{tag}: content is required")
    return content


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


def _json_ld_payload(value: Any) -> SafeString:
    """Serialize a JSON-LD block for an inline data script.

    ``<``, ``>`` and ``&`` become JSON unicode escapes, so stored content can
    never close the surrounding ``</script>`` while the payload stays valid
    JSON.  A value that is not an object or a list of objects is a template
    error instead of an unreadable block.
    """
    if not value:
        return mark_safe("")
    is_object = isinstance(value, Mapping)
    is_object_list = isinstance(value, list) and all(
        isinstance(item, Mapping) for item in value
    )
    if not is_object and not is_object_list:
        raise TemplateSyntaxError(
            "qs_head: json_ld must be a mapping or a list of mappings"
        )
    try:
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise TemplateSyntaxError("qs_head: json_ld is not JSON-serializable") from exc
    payload = (
        payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    )
    return mark_safe(payload)  # noqa: S308 - serialized JSON, markup delimiters escaped


@register.simple_tag(takes_context=True)
def qs_head(context: Context) -> SafeString:
    """Render the document head from the page's ``seo`` context object.

    The object is built by ``quickscale_core.runtime.seo.build_seo``: title,
    description, canonical URL, image, an optional JSON-LD block, a noindex
    flag and the Open Graph type.  A public page rendered without one is a
    template error in every environment; a noindex page may omit the title.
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
