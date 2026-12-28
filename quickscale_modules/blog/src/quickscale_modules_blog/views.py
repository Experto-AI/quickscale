"""Views for QuickScale blog module."""

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from html import unescape
from typing import Any
from urllib.parse import urlparse
from xml.etree.ElementTree import Element

from django.conf import settings
from django.db import IntegrityError
from django.db.models import Q
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseGone
from django.shortcuts import get_object_or_404, redirect
from django.utils.cache import patch_vary_headers
from django.views.generic import DetailView, ListView
from markdown import Markdown  # type: ignore[import-untyped]
from markdown.treeprocessors import Treeprocessor  # type: ignore[import-untyped]
from markdown.util import HTML_PLACEHOLDER_RE  # type: ignore[import-untyped]
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from quickscale_core.runtime import (
    QuickscaleSessionAuthentication,
    Seo,
    absolute_public_url,
    build_seo,
)
from quickscale_modules_orgs.models import OrgRole, Organization, OrganizationMembership
from quickscale_modules_orgs.permissions import HasOrgRole, user_has_org_role
from quickscale_modules_orgs.public_context import (
    PublicSystemOrgReadMixin,
    is_saas_mode,
)
from quickscale_modules_orgs.sanitization import sanitize_href
from quickscale_ui.cache import PublicCacheMixin  # type: ignore[import-untyped]
from quickscale_ui.htmx import HX_REQUEST  # type: ignore[import-untyped]

from . import _storage
from ._import import import_post
from .exceptions import (
    BlogMediaUploadValidationError,
    BlogPublishError,
    BlogPublishValidationError,
)
from .models import _ROUTABLE_SLUG_PATTERN, Category, Post, Tag
from .services import (
    create_blog_media_asset_from_request,
    create_published_post_from_payload,
)


logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Org-resolution helpers for the single-URL contract
# ---------------------------------------------------------------------------


def _resolve_api_org(request: Request | HttpRequest, author: Any) -> Organization:
    """Return the organization for authenticated API write operations.

    Solo writes target the System org. In SaaS, use the middleware org,
    falling back to the user's personal org or the System org.
    """
    if not is_saas_mode():
        return Organization.objects.get_system_org()
    org: Organization | None = getattr(request, "org", None)
    if org is not None:
        return org
    membership = OrganizationMembership.objects.filter(
        user=author, organization__is_personal=True
    ).first()
    return (
        membership.organization
        if membership is not None
        else Organization.objects.get_system_org()
    )


def _build_media_response_url(
    request: Request | HttpRequest, stored_reference: str
) -> str:
    """Build a public media URL through storage's services, with a local fallback.

    Storage's service resolves storage's own settings (rules 3, 4, and 34);
    while storage is switched off, the fallback uses only the project's
    ``MEDIA_URL`` and reads no storage setting.
    """
    services = _storage.storage_services()
    if services is not None:
        return services.build_public_media_url(stored_reference, request=request)

    reference = (stored_reference or "").strip()
    if not reference:
        return ""

    parsed = urlparse(reference)
    if parsed.scheme and parsed.netloc:
        return reference

    if reference.startswith("/"):
        return request.build_absolute_uri(reference)

    normalized_media_url = str(settings.MEDIA_URL).strip()
    if not normalized_media_url.startswith("/") and not normalized_media_url.startswith(
        "http"
    ):
        normalized_media_url = "/" + normalized_media_url
    if not normalized_media_url.endswith("/"):
        normalized_media_url += "/"

    return request.build_absolute_uri(f"{normalized_media_url}{reference.lstrip('/')}")


@contextmanager
def _blog_org_scope(request: Request | HttpRequest, author: Any) -> Iterator[Any]:
    """Resolve the API org for one write and restore the prior org afterwards.

    Resolution stamps ``set_current_org_id(org.pk)`` so tenant-scoped
    managers and the GUC priming wrapper see the correct org for the
    request's ORM operations.  The scope is wrapped in orgs'
    ``org_scope_restored()``, which restores the prior ContextVar and, when
    PostgreSQL is the backend and the caller sits inside an active
    ``transaction.atomic()`` block, the ``app.current_org_id`` GUC and the
    per-transaction priming memo on exit.
    """
    from quickscale_modules_orgs.current_org import (
        org_scope_restored,
        set_current_org_id,
    )

    with org_scope_restored():
        organization = _resolve_api_org(request, author)
        set_current_org_id(organization.pk)
        yield organization


class _HasBlogWriteRole(HasOrgRole):
    """Keep the SaaS guard and check the actual write destination in Solo."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        """Authorize a member of the destination org or a platform operator."""
        if is_saas_mode():
            return super().has_permission(request, view)
        if not request.user.is_authenticated:
            return False
        return user_has_org_role(
            request.user, _resolve_api_org(request, request.user), self.min_role
        )


class BlogApiBaseView(APIView):
    """Shared contract for the blog module's DRF automation API views.

    Session authentication only, through core's one session authentication
    class (Module Conventions rule 9): DRF enforces CSRF on unsafe methods.
    The endpoints require member role in the destination (System in Solo,
    active org in SaaS) or platform operator access. The throttle is
    attached by ``throttle_scope`` only, through the default scoped throttle
    core's class provides (rule 32): its rate is the module's
    ``api_rate_limit`` option, and the bucket follows the authenticated user.
    Every error goes through the one QuickScale exception handler the
    generated settings install, and the composed ``REST_FRAMEWORK`` defaults
    make the payload endpoints JSON-only (rule 9).
    """

    authentication_classes = [QuickscaleSessionAuthentication]
    permission_classes = [IsAuthenticated, _HasBlogWriteRole(OrgRole.MEMBER)]
    throttle_scope = "quickscale_blog_api"
    http_method_names = ["post"]


class MediaUploadAPIView(BlogApiBaseView):
    """Upload a blog image for later use in Markdown or as a featured image.

    The media asset is stamped with the write organization (System in Solo),
    resolved through :func:`_blog_org_scope`, which also
    restores the prior org context on exit.
    """

    # A file upload needs multipart parsing; the composed REST_FRAMEWORK
    # defaults are JSON-only, and rule 9 keeps a file upload's multipart
    # parser policy.
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        author = request.user
        try:
            with _blog_org_scope(request, author) as organization:
                asset = create_blog_media_asset_from_request(
                    request, author=author, organization=organization
                )
        except BlogMediaUploadValidationError as exc:
            raise ValidationError(exc.errors) from exc

        return Response(
            {
                "id": asset.pk,
                "url": _build_media_response_url(request, asset.file.name or ""),
                "alt": asset.alt,
                "kind": asset.kind,
                "width": asset.width,
                "height": asset.height,
            },
            status=201,
        )


class PostPublishAPIView(BlogApiBaseView):
    """Create and publish a blog post from a JSON payload.

    The post is stamped with the write organization (System in Solo).
    Referenced resources (category, tags, media asset) are validated to
    belong to the same organization.  The prior org context is restored on
    exit through :func:`_blog_org_scope`.
    """

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        payload = request.data
        if not isinstance(payload, Mapping):
            raise ValidationError("JSON object payload expected")

        author = request.user
        try:
            with _blog_org_scope(request, author) as organization:
                post = create_published_post_from_payload(
                    payload, author=author, organization=organization
                )
        except BlogPublishValidationError as exc:
            raise ValidationError(exc.errors) from exc
        except IntegrityError as exc:
            logger.exception("Unexpected integrity error while publishing post")
            raise BlogPublishError("Unable to publish post") from exc

        return Response(
            {
                "id": post.pk,
                "slug": post.slug,
                "url": post.get_absolute_url(),
                "status": post.status,
            },
            status=201,
        )


class PostImportAPIView(BlogApiBaseView):
    """Preview or upsert a Markdown post by its organization and source identity."""

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        payload = request.data
        if not isinstance(payload, Mapping):
            raise ValidationError("JSON object payload expected")

        with _blog_org_scope(request, request.user) as organization:
            result, status = import_post(
                payload, author=request.user, organization=organization
            )
        return Response(result, status=status)


class BlogPublicReadMixin(PublicSystemOrgReadMixin):
    """Mixin for blog public read views that resolves org context.

    Anonymous readers and signed-in Solo readers see System-org content.
    Signed-in SaaS readers see their active org via ``request.org``.

    Wraps ``dispatch()`` in ``org_scope()`` to prime both the Python
    ContextVar and the PostgreSQL GUC ``app.current_org_id``, so that
    tenant-scoped default managers auto-scope queries correctly and
    RLS policies see the correct org context.
    """

    request: HttpRequest

    def get_public_org(self) -> Any | None:  # type: ignore[override]
        """Use System for Solo and anonymous readers, active org for SaaS sessions."""
        user = getattr(self.request, "user", None)
        if user is not None and user.is_authenticated and is_saas_mode():
            return getattr(self.request, "org", None)
        return super().get_public_org()


def _post_json_ld(post: Post, seo: Seo) -> dict[str, Any]:
    """Build the detail page's ``BlogPosting`` JSON-LD payload."""
    payload: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": post.title,
        "url": seo["canonical"],
        "mainEntityOfPage": {"@type": "WebPage", "@id": seo["canonical"]},
        "dateModified": post.updated_at.isoformat(),
    }
    if seo["description"]:
        payload["description"] = seo["description"]
    if post.published_at is not None:
        payload["datePublished"] = post.published_at.isoformat()
    if post.author is not None:
        payload["author"] = {
            "@type": "Person",
            "name": post.author.get_full_name() or post.author.get_username(),
        }
    if seo["image"]:
        payload["image"] = seo["image"]
    return payload


def _page_number(context: Mapping[str, Any]) -> int:
    """Return the current page number for a paginated list context."""
    page_obj = context.get("page_obj")
    return page_obj.number if page_obj is not None else 1


def _list_seo(
    request: HttpRequest,
    title: str,
    *,
    description: str = "",
    noindex: bool = False,
) -> Seo:
    """Build a list page's SEO context with a canonical URL free of query state."""
    return build_seo(
        title,
        description=description,
        canonical=absolute_public_url(request.path, request),
        noindex=noindex,
    )


class BlogListCacheVaryMixin:
    """Vary list responses on ``HX-Request`` for the public-cache boundary.

    ``PublicCacheMixin`` answers an htmx request privately while an otherwise
    identical plain request may be publicly cached, so the two responses must
    never share an HTTP cache entry.  Every list response therefore varies
    on ``HX-Request``, even though all of them render the complete page.
    """

    request: HttpRequest

    def render_to_response(self, context: Any, **response_kwargs: Any) -> HttpResponse:
        """Render the complete page and mark the HX cache boundary."""
        response: HttpResponse = super().render_to_response(  # type: ignore[misc]
            context, **response_kwargs
        )
        patch_vary_headers(response, (HX_REQUEST,))
        return response


class PostListView(
    PublicCacheMixin, BlogListCacheVaryMixin, BlogPublicReadMixin, ListView
):
    """Display paginated list of published blog posts"""

    model = Post
    template_name = "quickscale_blog/post_list.html"
    context_object_name = "posts"

    def get_paginate_by(self, queryset):  # type: ignore[no-untyped-def]
        """Return the project's declared posts-per-page value (rule 3)."""
        del queryset
        return settings.QS_BLOG_POSTS_PER_PAGE

    def get_queryset(self):  # type: ignore[no-untyped-def]
        """Return published posts with a routable slug, by publish date"""
        return (
            Post.objects.filter(status="published", slug__regex=_ROUTABLE_SLUG_PATTERN)
            .select_related("author", "category")
            .prefetch_related("tags")
        )

    def get_context_data(self, **kwargs):  # type: ignore[no-untyped-def]
        """Add the SEO context, noindexing pages after the first."""
        context = super().get_context_data(**kwargs)
        context["seo"] = _list_seo(
            self.request,
            "Blog",
            noindex=_page_number(context) > 1,
        )
        return context


_URL_LEADING_CONTROLS = "".join(map(chr, range(33)))


class _PostMarkdownAttributes(Treeprocessor):  # type: ignore[misc]
    """Keep Markdown's fenced-code HTML out of attributes and check destinations."""

    def run(self, root: Element) -> None:
        """Check URL schemes on decoded values without re-encoding safe URLs."""
        for element in root.iter():
            for name, value in tuple(element.attrib.items()):
                # Fenced code is stored as HTML and expanded after serialization.
                value = HTML_PLACEHOLDER_RE.sub("", value)
                element.set(name, value)
                if name in {"href", "src"} and not sanitize_href(
                    unescape(value).lstrip(_URL_LEADING_CONTROLS)
                ):
                    if name == "src":
                        del element.attrib[name]
                    else:
                        element.set(name, "")


def _render_post_markdown(content: str) -> str:
    """Render public Blog Markdown without accepting authored HTML."""
    # Keep arbitrary editor extensions out of the public rendering boundary.
    parser = Markdown(extensions=["fenced_code", "tables", "toc"])
    parser.preprocessors.deregister("html_block")
    parser.inlinePatterns.deregister("html")
    parser.treeprocessors.register(
        _PostMarkdownAttributes(parser), "post_attributes", -1
    )
    # Preserve the detail page's existing apostrophe encoding. The stock
    # serializers above use double quotes for attribute delimiters.
    return str(parser.convert(content)).replace("'", "&#x27;")


class PostDetailView(PublicCacheMixin, BlogPublicReadMixin, DetailView):
    """Display single blog post"""

    model = Post
    template_name = "quickscale_blog/post_detail.html"
    context_object_name = "post"

    def get_queryset(self):  # type: ignore[no-untyped-def]
        """Return only published posts"""
        return (
            Post.objects.filter(status="published")
            .select_related("author", "category")
            .prefetch_related("tags")
        )

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """Serve the post, or the 410/301 answer a hidden or renamed slug earns."""
        slug = str(self.kwargs[self.slug_url_kwarg])
        post = self.get_queryset().filter(slug=slug).first()
        if post is not None:
            self.object = post
            context = self.get_context_data(object=post)
            return self.render_to_response(context)

        response = self._hidden_or_renamed_response(slug)
        if response is not None:
            return response
        raise Http404("No post matches the given query.")

    def _hidden_or_renamed_response(self, slug: str) -> HttpResponse | None:
        """Return 410 for hidden content and 301 for a renamed slug, else ``None``."""
        publication_evidence = Q(ever_published=True) | Q(
            source_id__isnull=True, published_at__isnull=False
        )
        hidden = (
            Post.objects.filter(slug=slug)
            .annotate(was_published=publication_evidence)
            .values_list("was_published", flat=True)
            .first()
        )
        if hidden is not None:
            return HttpResponseGone() if hidden else None

        renamed = Post.objects.filter(slug_history__contains=[slug])
        published = (
            renamed.filter(
                status=Post.Status.PUBLISHED, slug__regex=_ROUTABLE_SLUG_PATTERN
            )
            .only("pk", "slug")
            .order_by("-updated_at", "-pk")
            .first()
        )
        if published is not None:
            return redirect(published.get_absolute_url(), permanent=True)
        withdrawn = renamed.filter(publication_evidence).only("pk").first()
        if withdrawn is not None:
            return HttpResponseGone()
        return None

    def get_context_data(self, **kwargs):  # type: ignore[no-untyped-def]
        """Add rendered markdown content and the post SEO context."""
        context = super().get_context_data(**kwargs)
        context["rendered_content"] = _render_post_markdown(self.object.content)
        seo = self.object.get_seo()
        seo["canonical"] = absolute_public_url(seo["canonical"], self.request)
        if seo["image"]:
            seo["image"] = absolute_public_url(seo["image"], self.request)
        seo["json_ld"] = _post_json_ld(self.object, seo)
        context["seo"] = seo
        return context


class CategoryListView(
    PublicCacheMixin, BlogListCacheVaryMixin, BlogPublicReadMixin, ListView
):
    """Display posts filtered by category"""

    model = Post
    template_name = "quickscale_blog/category_list.html"
    context_object_name = "posts"

    def get_paginate_by(self, queryset):  # type: ignore[no-untyped-def]
        """Return the project's declared posts-per-page value (rule 3)."""
        del queryset
        return settings.QS_BLOG_POSTS_PER_PAGE

    def get_queryset(self):  # type: ignore[no-untyped-def]
        """Return published posts in the specified category"""
        self.category = get_object_or_404(
            Category.objects.all(),
            slug=self.kwargs["slug"],
        )
        return (
            Post.objects.filter(
                status="published",
                category=self.category,
                slug__regex=_ROUTABLE_SLUG_PATTERN,
            )
            .select_related("author", "category")
            .prefetch_related("tags")
        )

    def get_context_data(self, **kwargs):  # type: ignore[no-untyped-def]
        """Add the category and its SEO context."""
        context = super().get_context_data(**kwargs)
        context["category"] = self.category
        seo = self.category.get_seo()
        seo["canonical"] = absolute_public_url(seo["canonical"], self.request)
        seo["noindex"] = _page_number(context) > 1
        context["seo"] = seo
        return context


class TagListView(
    PublicCacheMixin, BlogListCacheVaryMixin, BlogPublicReadMixin, ListView
):
    """Display posts filtered by tag"""

    model = Post
    template_name = "quickscale_blog/tag_list.html"
    context_object_name = "posts"

    def get_paginate_by(self, queryset):  # type: ignore[no-untyped-def]
        """Return the project's declared posts-per-page value (rule 3)."""
        del queryset
        return settings.QS_BLOG_POSTS_PER_PAGE

    def get_queryset(self):  # type: ignore[no-untyped-def]
        """Return published posts with the specified tag"""
        self.tag = get_object_or_404(
            Tag.objects.all(),
            slug=self.kwargs["slug"],
        )
        return (
            Post.objects.filter(
                status="published",
                tags=self.tag,
                slug__regex=_ROUTABLE_SLUG_PATTERN,
            )
            .select_related("author", "category")
            .prefetch_related("tags")
        )

    def get_context_data(self, **kwargs):  # type: ignore[no-untyped-def]
        """Add the tag and its SEO context."""
        context = super().get_context_data(**kwargs)
        context["tag"] = self.tag
        seo = self.tag.get_seo()
        seo["canonical"] = absolute_public_url(seo["canonical"], self.request)
        seo["noindex"] = _page_number(context) > 1
        context["seo"] = seo
        return context
