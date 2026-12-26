"""Server-rendered public pages for the QuickScale social module.

The theme owns the page templates (``social/link_tree.html`` and
``social/embeds.html``); this module owns the view that resolves the public
tenant context and passes the managed payload those templates render.  The
manifest mounts :mod:`quickscale_modules_social.urls` at ``social/`` ahead of
the theme's inactive fallback routes, so an installed and enabled module wins
the public paths and a switched-off or absent module keeps the fallback.

Each page view also classifies its page for the kit's metadata policy from
the payload's ``enabled`` flag: an enabled surface is public and supplies the
shared ``seo`` object, while a paused or errored surface is explicitly
noindex.  The inactive fallback pages belong to the theme runtime URLconf;
they supply no ``seo`` object, so the shell renders the same explicit
noindex for them.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest
from django.views.generic import TemplateView

from quickscale_core.runtime import absolute_public_url, build_seo
from quickscale_modules_orgs.public_context import PublicSystemOrgReadMixin
from quickscale_ui.cache import PublicCacheMixin  # type: ignore[import-untyped]
from quickscale_ui.pages import NOINDEX_PAGE, PUBLIC_PAGE

from quickscale_modules_social.services import (
    build_social_embeds_payload,
    build_social_link_tree_payload,
)


class SocialPublicReadMixin(PublicSystemOrgReadMixin):
    """Resolve the tenant context for a public social page.

    The managed payload views scope a request to ``request.org`` when the
    middleware resolved one and to the System org otherwise; the page views
    keep that same contract.  The base mixin wraps the whole dispatch in
    ``org_scope`` and renders the template response inside the scope, so the
    payload query runs with the tenant ContextVar and PostgreSQL GUC primed.
    """

    request: HttpRequest

    def get_public_org(self) -> Any | None:  # type: ignore[override]
        org = getattr(self.request, "org", None)
        if org is not None:
            return org
        return super().get_public_org()


def _page_metadata_context(
    request: HttpRequest,
    payload: dict[str, object],
    *,
    title: str,
    description: str,
) -> dict[str, Any]:
    """Classify one public social page from its payload's enabled flag.

    An enabled surface (published content or the empty state) is a public
    page and must supply the shared ``seo`` object; a paused or errored
    surface is deliberately excluded from indexing and carries the explicit
    noindex classification with no ``seo`` object, so the shell keeps the
    template's block title and emits the robots tag.
    """
    if payload["enabled"]:
        return {
            "page_classification": PUBLIC_PAGE,
            "seo": build_seo(
                title,
                description=description,
                canonical=absolute_public_url(request.path, request),
            ),
        }
    return {"page_classification": NOINDEX_PAGE}


class SocialLinkTreePageView(PublicCacheMixin, SocialPublicReadMixin, TemplateView):
    """Render the public link tree from the module's server-side payload."""

    template_name = "social/link_tree.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Return the theme context carrying the managed link-tree payload."""
        context = super().get_context_data(**kwargs)
        payload = build_social_link_tree_payload()
        context["social"] = payload
        context.update(
            _page_metadata_context(
                self.request,
                payload,
                title="Social",
                description="Follow the project across the places it publishes.",
            )
        )
        return context


class SocialEmbedsPageView(PublicCacheMixin, SocialPublicReadMixin, TemplateView):
    """Render the public embed gallery from the module's server-side payload."""

    template_name = "social/embeds.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Return the theme context carrying the managed embeds payload."""
        context = super().get_context_data(**kwargs)
        payload = build_social_embeds_payload()
        context["social"] = payload
        context.update(
            _page_metadata_context(
                self.request,
                payload,
                title="Social Embeds",
                description=(
                    "Preview the curated clips and open each one on its provider."
                ),
            )
        )
        return context
