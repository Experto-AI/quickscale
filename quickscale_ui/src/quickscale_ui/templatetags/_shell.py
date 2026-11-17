"""Kit-owned page-shell fragments for ``qs_ui`` (SA415).

The theme's user-owned ``base.html`` used to carry the kit's executable wiring
as literal copies: the fixed pre-paint theme bootstrap, the failure detector
and the ordered kit script tags.  A kit release could not change any of them
without a hand edit in every existing project.  The shell now renders them
through two tags, so the user file keeps one-line references and the wiring
ships with the lockstep kit.

``qs_shell_head`` renders the head wiring: the bootstrap on pages without an
SEO head (pages with one receive the same fixed text from ``{% qs_head %}``),
the CSRF meta token on pages a public cache may not serve, and the kit failure
detector on every page.  ``qs_shell_scripts`` renders the kit module tags in
their required order at the end of the body; the theme's own htmx build,
Alpine entry and analytics module stay in the user-owned theme.
"""

from __future__ import annotations

from django.middleware.csrf import get_token
from django.template import Context
from django.utils.safestring import SafeString

from quickscale_ui.cache import may_serve_public_cache
from quickscale_ui.templatetags._core import _render, register
from quickscale_ui.theme import theme_bootstrap_script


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
