"""The generated project's managed URLconf and template URL resolution.

This module is the single declaration of the URL-facing seam between the
shipped modules and a generated project.  The user-owned
``<package>/urls.py`` holds one ``include()`` line pointing at the managed
``<package>/urls_modules.py`` file that ``apply`` regenerates; that file
carries the module-derived URL includes and calls
:func:`compose_managed_urlpatterns`, so the theme's host route table for
module surfaces (Module Conventions rule 41) and the rule's ordering ship
through the versioned ``quickscale-core`` lockstep pin instead of living in
user-owned generated files.

The retired React SPA owned the home, profile, settings, orgs and forms
paths.  Those are ordinary Django pages now: the project's own ``urls.py``
declares the theme's home/profile/settings routes, the orgs and forms modules
serve their own pages, and ``compose_managed_urlpatterns`` only orders the
module includes around the public social fallbacks: pre-home module
includes, public social pages, then post-home module includes.  The
``spa`` and shell-view parameters remain accepted for projects that have not
adopted the managed URLconf change yet; a fresh generated project passes
none of them.

:func:`installed_module_context` is the Django-template half of the same
seam: it resolves the template-visible URL of each route-table module from
the live settings and the URL resolver, so the generated
``<package>/context_processors.py`` names no module and no module route.

The module is Django-side runtime code: a process that never loads a URLconf
never imports it.  Its import path ``quickscale_core.runtime.urls`` is public
API; existing projects adopt the managed URLconf through a declared contract
step.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import HttpRequest
from django.urls import (
    URLPattern,
    URLResolver,
    NoReverseMatch,
    re_path,
    reverse,
)
from django.views.generic import RedirectView, TemplateView

from quickscale_core.runtime.seam import module_enabled_setting

__all__ = [
    "ManagedURLPattern",
    "compose_managed_urlpatterns",
    "installed_module_context",
]

ManagedURLPattern = URLPattern | URLResolver


def _social_urlpatterns() -> list[ManagedURLPattern]:
    """Return the theme's public social pages (rule 41's stated exception).

    The flat route names ``social-link-tree`` and ``social-embeds`` are the
    theme's public social fallbacks (rule 41); they are not a module mount,
    which stays the manifest-declared ``_quickscale/social/`` transport
    include.  The bare paths redirect to their trailing-slash variants, where
    an installed and enabled module's ``social/`` page mount renders the
    payload and an absent or switched-off module reaches the inactive
    fallback.
    """
    return [
        re_path(
            r"^social$",
            RedirectView.as_view(url="/social/", permanent=True),
        ),
        re_path(
            r"^social/?$",
            TemplateView.as_view(template_name="social/link_tree.html"),
            name="social-link-tree",
        ),
        re_path(
            r"^social/embeds$",
            RedirectView.as_view(url="/social/embeds/", permanent=True),
        ),
        re_path(
            r"^social/embeds/?$",
            TemplateView.as_view(template_name="social/embeds.html"),
            name="social-embeds",
        ),
    ]


def compose_managed_urlpatterns(
    *,
    pre_home: list[ManagedURLPattern],
    post_home: list[ManagedURLPattern],
    spa: list[ManagedURLPattern] | None = None,
    react_shell_view: Any = None,
    orgs_shell_view: Any = None,
) -> list[ManagedURLPattern]:
    """Compose the managed URLconf in the generated project's fixed order.

    ``pre_home`` carries the modules whose manifest says Django owns their
    path ahead of the public social fallbacks (orgs in solo mode), then the
    public social pages, then ``post_home``.  ``spa`` and the two shell-view
    arguments are the retired SPA's parameters: they stay accepted so a
    project still running an older generated ``urls_modules.py`` imports,
    and a fresh generated project passes neither.
    """
    # The retired SPA's parameters stay accepted so an older generated
    # ``urls_modules.py`` imports; a fresh project passes neither.
    _ = (react_shell_view, orgs_shell_view)
    patterns = [*pre_home, *_social_urlpatterns(), *post_home]
    if spa:
        patterns.extend(spa)
    return patterns


#: The template-visible route table: one entry per module whose named routes
#: the Django-rendered shell links, as ``(module, destinations)``.  Each
#: destination is ``(context key, anonymous route, authenticated route)``;
#: the authenticated route is ``None`` for a link that does not select by
#: authentication.  The module's manifest-declared enabled setting gates the
#: entry, and every route is reversed rather than written as a path, so an
#: absent, switched-off or partially mounted module yields only the
#: destinations it can actually serve (rule 41).  The routes are named, never
#: literal paths: the module owns its URLs (rule 37's listed exception for
#: this table).
_TEMPLATE_MODULE_URLS: tuple[
    tuple[str, tuple[tuple[str, str, str | None], ...]], ...
] = (
    (
        "billing",
        (
            (
                "url",
                "quickscale_billing:pricing_page",
                "quickscale_billing:dashboard",
            ),
        ),
    ),
    (
        "auth",
        (
            ("login", "account_login", None),
            ("signup", "account_signup", None),
            ("profile", "quickscale_auth:profile", None),
            ("password_change", "account_change_password", None),
            ("password_reset", "account_reset_password", None),
            ("account_delete", "quickscale_auth:account_delete", None),
        ),
    ),
)


def _template_route_url(
    module: str,
    anonymous_route: str,
    authenticated_route: str | None,
    request: HttpRequest,
) -> str | None:
    """Resolve one module destination, selecting by authentication when asked."""
    if not getattr(settings, module_enabled_setting(module), False):
        return None
    user = getattr(request, "user", None)
    if (
        authenticated_route is None
        or user is None
        or not getattr(user, "is_authenticated", False)
    ):
        route_name = anonymous_route
    else:
        route_name = authenticated_route
    try:
        return reverse(route_name)
    except NoReverseMatch:
        return None


def installed_module_context(
    request: HttpRequest,
) -> dict[str, dict[str, str | None]]:
    """Return the Django-template ``modules`` context for the installed set.

    ``auth`` carries the starter Profile's account destinations and
    ``billing`` its pricing or dashboard URL selected for the request.  Each
    destination is ``None`` while the module is absent, switched off, or its
    named route does not resolve.  The generated
    ``<package>/context_processors.py`` returns ``{"modules": ...}`` from this
    helper.
    """
    return {
        module: {
            key: _template_route_url(
                module,
                anonymous_route,
                authenticated_route,
                request,
            )
            for key, anonymous_route, authenticated_route in destinations
        }
        for module, destinations in _TEMPLATE_MODULE_URLS
    }
