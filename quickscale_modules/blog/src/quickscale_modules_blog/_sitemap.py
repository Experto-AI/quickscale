"""The blog module's XML sitemap view.

The sitemap is a Django view, per the public-pages decision, and it reuses the
public-read mixin so the same organization scope serves both the page and the
sitemap.  Locations come from each model's ``get_seo()``, so a post's page and
its sitemap entry cannot drift apart.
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

from ._publication_slug import _ROUTABLE_SLUG_PATTERN
from .models import Category, Post, Tag
from .views import BlogPublicReadMixin

SITEMAP_NAMESPACE = "http://www.sitemaps.org/schemas/sitemap/0.9"


class BlogSitemapView(BlogPublicReadMixin, View):
    """Serve the blog index, category, tag and published-post URLs."""

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        del args, kwargs
        output = StringIO()
        xml = SimplerXMLGenerator(output, "utf-8")
        xml.startDocument()
        xml.startElement("urlset", AttributesImpl({"xmlns": SITEMAP_NAMESPACE}))

        self._add_url(xml, request, reverse("quickscale_blog:post_list"))

        for category in Category.objects.filter(slug__regex=_ROUTABLE_SLUG_PATTERN):
            self._add_url(xml, request, category.get_seo()["canonical"])

        for tag in Tag.objects.filter(slug__regex=_ROUTABLE_SLUG_PATTERN):
            self._add_url(xml, request, tag.get_seo()["canonical"])

        posts = Post.objects.filter(
            status=Post.Status.PUBLISHED, slug__regex=_ROUTABLE_SLUG_PATTERN
        ).order_by("-published_at", "-created_at")
        for post in posts:
            self._add_url(
                xml,
                request,
                post.get_seo()["canonical"],
                lastmod=post.updated_at,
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
