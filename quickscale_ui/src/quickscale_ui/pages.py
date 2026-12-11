"""Page metadata classification for the generated page shell.

The shell calls one package-owned policy hook,
``{% qs_page_metadata %}``, before it renders a title or the SEO head.  A view
classifies its page so the policy can tell a public, indexable page from a
deliberately excluded one: a public page must supply the shared ``seo`` object,
while a noindex page is excluded without pretending its missing metadata is an
accidental title-only document.

Project-owned pages classify themselves the same way: use ``PublicPageMixin``
and pass a ``seo`` object built by ``quickscale_core.runtime.build_seo``, or use
``NoIndexPageMixin`` (or pass ``page_classification`` directly) when the page
should not be indexed.  A page with neither a classification nor a usable
``seo`` object renders the explicit noindex policy until its owner adopts one;
a page that supplies a non-empty ``seo`` object keeps the existing public
behavior as a compatibility path.
"""

from __future__ import annotations

from typing import Any

#: A public page that must carry the shared ``seo`` context object.
PUBLIC_PAGE = "public"

#: A page that is deliberately excluded from search indexing.
NOINDEX_PAGE = "noindex"


class PageClassificationMixin:
    """Add a view's page classification to the template context.

    Subclasses set ``page_classification`` to :data:`PUBLIC_PAGE` or
    :data:`NOINDEX_PAGE`; a view may also pass the same context key directly.
    Put the mixin first in the view's bases so its ``get_context_data`` runs
    before the generic view builds the rest of the context.
    """

    page_classification = ""

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Add the classification unless the view already supplied one."""
        context: dict[str, Any] = super().get_context_data(**kwargs)  # type: ignore[misc]
        if self.page_classification:
            context.setdefault("page_classification", self.page_classification)
        return context


class PublicPageMixin(PageClassificationMixin):
    """Classify a page as public: it must supply the shared ``seo`` object."""

    page_classification = PUBLIC_PAGE


class NoIndexPageMixin(PageClassificationMixin):
    """Classify a page as deliberately excluded from search indexing."""

    page_classification = NOINDEX_PAGE
