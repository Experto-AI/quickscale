"""Shared registry, contracts and rendering helpers for ``qs_ui``.

The public library lives in ``qs_ui.py``; this module owns the one
``template.Library`` instance every sibling registers tags on, the kit's
component declarations, and the helpers they share.  Splitting the library
keeps every source file under the quality gate's large-file limit.
"""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape
from typing import Any, Final

from django import template
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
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
