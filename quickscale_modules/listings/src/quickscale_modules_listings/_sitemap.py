"""The listings module's XML sitemap view.

The sitemap is a Django view, per the public-pages decision, and it reuses the
public-read mixin so the same organization scope serves both the page and the
sitemap.  ``model`` and ``index_url_name`` stay class attributes, like the
list and detail views, so a project with a concrete listing model and its own
list path can subclass this view.
"""

from __future__ import annotations

from datetime import datetime
from io import StringIO
from typing import Any
from xml.sax.xmlreader import AttributesImpl

from django.http import HttpRequest, HttpResponse
from django.urls import reverse
from django.utils.xmlutils import SimplerXMLGenerator
from django.views import View

from quickscale_core.runtime import absolute_public_url

from .models import Listing, _ROUTABLE_SLUG_PATTERN
from .views import ListingsPublicReadMixin

SITEMAP_NAMESPACE = "http://www.sitemaps.org/schemas/sitemap/0.9"


class ListingSitemapView(ListingsPublicReadMixin, View):
    """Serve the listings index and every published listing URL."""

    model = Listing
    index_url_name = "quickscale_listings:listing_list"

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        del args, kwargs
        output = StringIO()
        xml = SimplerXMLGenerator(output, "utf-8")
        xml.startDocument()
        xml.startElement("urlset", AttributesImpl({"xmlns": SITEMAP_NAMESPACE}))

        self._add_url(xml, request, reverse(self.index_url_name))

        listings = self.model.objects.filter(
            status=self.model.Status.PUBLISHED,
            slug__regex=_ROUTABLE_SLUG_PATTERN,
        )
        for listing in listings:
            self._add_url(
                xml,
                request,
                listing.get_seo()["canonical"],
                lastmod=listing.updated_at,
            )

        xml.endElement("urlset")
        xml.endDocument()
        return HttpResponse(output.getvalue(), content_type="application/xml")

    @staticmethod
    def _add_url(
        xml: SimplerXMLGenerator,
        request: HttpRequest,
        location: str,
        *,
        lastmod: datetime | None = None,
    ) -> None:
        """Write one ``<url>`` entry with an absolute location."""
        xml.startElement("url", AttributesImpl({}))
        xml.addQuickElement("loc", absolute_public_url(location, request))
        if lastmod is not None:
            xml.addQuickElement("lastmod", lastmod.isoformat())
        xml.endElement("url")
