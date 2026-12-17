"""Kit-owned page-shell fragments for ``qs_ui``.

The theme's user-owned ``base.html`` used to carry the kit's executable wiring
as literal copies: the fixed pre-paint theme bootstrap, the failure detector
and the ordered kit script tags.  A kit release could not change any of them
without a hand edit in every existing project.  The shell now renders them
through two tags, so the user file keeps one-line references and the wiring
ships with the lockstep kit.

``qs_page_metadata`` applies the page classification policy: a public page
must supply the ``seo`` object, while a noindex page, or one with no usable
metadata, renders the explicit noindex tag instead of an accidentally
indexable head.  A non-empty ``seo`` object without a classification keeps its
own public metadata.
``qs_shell_head`` renders the head wiring: the bootstrap on pages without an
SEO head (pages with one receive the same fixed text from ``{% qs_head %}``),
the CSRF meta token on pages a public cache may not serve, and the kit failure
detector on every page.  ``qs_shell_scripts`` renders the kit module tags in
their required order at the end of the body; the theme's own htmx build,
Alpine entry and analytics module stay in the user-owned theme.
``qs_shell_banner`` renders the orgs VIEW-AS warning once at the top of the
body; it emits nothing, and imports nothing from orgs, when that module is
not installed.  ``qs_public_config`` renders the public JSON config blocks
installed modules declare through the ``public_config_blocks`` capability,
one ``application/json`` script block per provider; it emits nothing when
no installed module declares a block.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from django.apps import apps
from django.middleware.csrf import get_token
from django.template import Context, TemplateSyntaxError
from django.template.loader import render_to_string
from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe

from quickscale_ui.cache import may_serve_public_cache
from quickscale_ui.pages import NOINDEX_PAGE, PUBLIC_PAGE
from quickscale_ui.templatetags._core import _render, _truthy, register
from quickscale_ui.theme import theme_bootstrap_script

_ORGS_APP = "quickscale_modules_orgs"
_VIEW_AS_BANNER_TEMPLATE = "quickscale_orgs/_debug_banner.html"


@register.simple_tag(takes_context=True)
def qs_page_metadata(context: Context) -> SafeString:
    """Apply the page classification policy for the document head.

    A page classified public must supply the ``seo`` object that
    ``{% qs_head %}`` renders; a page classified noindex, or one with no usable
    metadata, renders one explicit noindex tag instead.  A non-empty ``seo``
    object without a classification keeps the existing public behavior, so the
    Blog and Listings views remain indexable until they adopt a classification.
    A classification that contradicts the object's own ``noindex`` flag is a
    template error, so the head cannot claim two different intents.
    """
    seo = context.get("seo")
    classification = context.get("page_classification")
    if classification not in (None, PUBLIC_PAGE, NOINDEX_PAGE):
        raise TemplateSyntaxError(
            f"qs_page_metadata: unknown page classification {classification!r}"
        )
    if classification == PUBLIC_PAGE and not seo:
        raise TemplateSyntaxError(
            "qs_page_metadata: a public page must supply the seo context object"
        )
    if seo and isinstance(seo, Mapping):
        noindex = _truthy(seo.get("noindex", False))
        if classification == PUBLIC_PAGE and noindex:
            raise TemplateSyntaxError(
                "qs_page_metadata: a public page cannot carry a noindex seo object"
            )
        if classification == NOINDEX_PAGE and not noindex:
            raise TemplateSyntaxError(
                "qs_page_metadata: a noindex page must carry a noindex seo object"
            )
    if seo:
        return SafeString("")
    return SafeString('<meta name="robots" content="noindex">')


@register.simple_tag(takes_context=True)
def qs_shell_head(context: Context) -> SafeString:
    """Render the shell's head wiring.

    The fixed pre-paint bootstrap is emitted here on a page without an SEO
    head; a page that supplies one receives the same byte-identical script
    from ``{% qs_head %}``, so one CSP hash covers both and the script is
    never emitted twice.  The CSRF meta token binds htmx's header to the
    response cookie, but a response the public-cache helper may serve
    publicly carries no per-visitor value, so the token is omitted there.
    The kit failure detector loads on every page.
    """
    request = getattr(context, "request", None) or context.get("request")
    bootstrap = None if context.get("seo") else theme_bootstrap_script()
    token = (
        get_token(request)
        if request is not None and not may_serve_public_cache(request)
        else None
    )
    return _render(
        "qs_ui/shell_head.html",
        theme_bootstrap_script=bootstrap,
        csrf_token=token,
    )


@register.simple_tag
def qs_shell_scripts() -> SafeString:
    """Render the kit's module script tags in their required order."""
    return _render("qs_ui/shell_scripts.html")


@register.simple_tag(takes_context=True)
def qs_public_config(context: Context) -> SafeString:
    """Render installed modules' public JSON config blocks.

    Each provider declared through the ``public_config_blocks`` capability
    is called with the current request and returns ``(block_id, payload)``
    or ``None``; every returned pair renders one ``application/json``
    script block the provider's browser bundle parses.  The payload is
    the provider's script-safe JSON text.  A project with no declaring
    module installed renders nothing, so the generated shell compiles and
    serves before any module is embedded and after one is removed.
    """
    if not apps.ready:
        return mark_safe("")
    try:
        from quickscale_core.runtime import collect_capabilities
    except ImportError:
        # A kit-only installation has no core capability registry and
        # therefore no declaring module; the tag is inert there.
        return mark_safe("")

    request = getattr(context, "request", None) or context.get("request")
    blocks: list[str] = []
    seen_ids: set[str] = set()
    for provider in collect_capabilities("public_config_blocks"):
        block = provider(request)
        if block is None:
            continue
        if (
            not isinstance(block, tuple)
            or len(block) != 2
            or not isinstance(block[0], str)
            or not block[0]
            or not isinstance(block[1], str)
        ):
            raise TemplateSyntaxError(
                "qs_public_config: provider "
                f"{getattr(provider, '__qualname__', repr(provider))} must return "
                "None or a (block_id, payload) pair of strings"
            )
        block_id, payload = block
        if block_id in seen_ids:
            raise TemplateSyntaxError(
                f"qs_public_config: duplicate block id {block_id!r}"
            )
        seen_ids.add(block_id)
        blocks.append(
            f'<script type="application/json" id="{escape(block_id)}">'
            f"{payload}</script>"
        )
    return mark_safe("\n".join(blocks))  # noqa: S308 - ids escaped, payloads are providers' script-safe JSON


@register.simple_tag(takes_context=True)
def qs_shell_banner(context: Context) -> SafeString:
    """Render the orgs VIEW-AS warning once, or nothing without orgs.

    The orgs module owns the banner partial and its session predicate; the
    page shell owns where the warning appears.  The generated theme calls this
    tag once at the top of the body, so every page that extends the shell
    shows the banner and no module base duplicates the include.  A project
    without the orgs module renders nothing and imports nothing from it, and a
    fragment rendered outside a request is inert as well.
    """
    if not apps.ready or not apps.is_installed(_ORGS_APP):
        return mark_safe("")
    request = getattr(context, "request", None) or context.get("request")
    if request is None:
        return mark_safe("")
    return mark_safe(  # noqa: S308 - the orgs partial is autoescaped
        render_to_string(
            _VIEW_AS_BANNER_TEMPLATE,
            context=cast("dict[str, Any]", context.flatten()),
            request=request,
        )
    )
