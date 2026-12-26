"""Views for QuickScale listings module

Single-URL contract (D1/D5). All views use the flat route tree.
Org scoping is ambient via the ContextVar set by ``TenantMiddleware``;
the publish write passes the request's organization to its service
explicitly and fails closed when the request has none.
Public/anonymous reads resolve the System org (D2).
"""

import logging
from collections.abc import Mapping
from typing import Any

from django.conf import settings
from django.db import IntegrityError
from django.db.models import Q, QuerySet
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseGone
from django.shortcuts import redirect
from django.utils.cache import patch_vary_headers
from django.utils.html import escape
from django.views.generic import DetailView, ListView
from markdownx.utils import markdownify
from rest_framework.exceptions import PermissionDenied, ValidationError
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
from quickscale_modules_orgs.models import OrgRole
from quickscale_modules_orgs.permissions import HasOrgRole
from quickscale_modules_orgs.public_context import PublicSystemOrgReadMixin
from quickscale_modules_orgs.sanitization import sanitize_rendered_html
from quickscale_ui.cache import PublicCacheMixin  # type: ignore[import-untyped]
from quickscale_ui.htmx import (  # type: ignore[import-untyped]
    HX_REQUEST,
    fragment_response,
    is_htmx_request,
)

from .exceptions import (
    ListingPublishError,
    ListingPublishValidationError,
)
from .filters import get_listing_filter
from .models import Listing, _ROUTABLE_SLUG_PATTERN
from .services import create_published_listing_from_payload


logger = logging.getLogger(__name__)

#: The template partial an htmx filter request receives instead of the page.
LIST_RESULTS_PARTIAL = "results"


class ListingPublishAPIView(APIView):
    """Create and publish a listing from a JSON payload.

    Session authentication only, through core's one session authentication
    class (Module Conventions rule 9): DRF enforces CSRF on unsafe methods.
    The endpoint writes the active organization's data, so it authorizes by
    org role through orgs' ``HasOrgRole`` (rule 19): any member may write,
    while a viewer is refused.  The publishing write attaches its throttle by
    ``throttle_scope`` only, through the default scoped throttle core's class
    provides (rule 32): its rate is the module's ``api_rate_limit`` option
    and the bucket follows the authenticated user.  Every error goes through
    the one QuickScale exception handler the generated settings install.  The
    composed ``REST_FRAMEWORK`` defaults make the endpoint JSON-only (rule 9),
    so an HTML-preferring client never receives DRF's browsable-API page
    instead of the one error shape.
    """

    authentication_classes = [QuickscaleSessionAuthentication]
    permission_classes = [IsAuthenticated, HasOrgRole(OrgRole.MEMBER)]
    throttle_scope = "quickscale_listings_api"
    http_method_names = ["post"]

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Create and publish a listing for the active organization."""
        del args, kwargs
        payload = request.data
        if not isinstance(payload, Mapping):
            raise ValidationError("JSON object payload expected")

        # The publish service takes its organization explicitly (rule 23).
        # ``TenantMiddleware`` sets ``request.org`` for an ordinary member and
        # the permission class refuses one without it; a platform operator
        # passes the role check without org context, so the view fails closed
        # here instead of letting the service resolve a System org.
        organization = getattr(request, "org", None)
        if organization is None:
            raise PermissionDenied("Organization context is required for this route.")

        try:
            listing = create_published_listing_from_payload(
                payload, organization=organization
            )
        except ListingPublishValidationError as exc:
            raise ValidationError(exc.errors) from exc
        except IntegrityError as exc:
            logger.exception("Unexpected integrity error while publishing listing")
            raise ListingPublishError("Unable to publish listing") from exc

        return Response(
            {
                "id": listing.pk,
                "slug": listing.slug,
                "url": listing.get_absolute_url(),
                "status": listing.status,
            },
            status=201,
        )


# ---------------------------------------------------------------------------
# Public listing views
# ---------------------------------------------------------------------------


class ListingsPublicReadMixin(PublicSystemOrgReadMixin):
    """Mixin for listings public read views that resolves org context.

    Anonymous/public readers see System-org content (D2).
    Authenticated readers see their active org via ``request.org``.

    Wraps ``dispatch()`` in ``org_scope()`` to prime both the Python
    ContextVar and the PostgreSQL GUC ``app.current_org_id``, so that
    tenant-scoped default managers auto-scope queries correctly and
    RLS policies see the correct org context.
    """

    request: HttpRequest

    def get_public_org(self) -> Any | None:  # type: ignore[override]
        """Return the organization for this request.

        Authenticated readers are scoped to their active org via
        ``request.org``.  Anonymous/public readers default to the
        System org singleton.
        """
        user = getattr(self.request, "user", None)
        if user is not None and user.is_authenticated:
            return getattr(self.request, "org", None)
        return super().get_public_org()


def _listing_json_ld(listing: Listing, seo: Seo) -> dict[str, Any]:
    """Build the detail page's ``Product`` JSON-LD payload."""
    payload: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": listing.title,
        "url": seo["canonical"],
    }
    if seo["description"]:
        payload["description"] = seo["description"]
    if seo["image"]:
        payload["image"] = seo["image"]
    if listing.has_price:
        payload["offers"] = {
            "@type": "Offer",
            "price": str(listing.price),
            "priceCurrency": "USD",
            "availability": "https://schema.org/InStock",
            "url": seo["canonical"],
        }
    return payload


class ListingListView(PublicCacheMixin, ListingsPublicReadMixin, ListView):
    """Display paginated list of published listings with filtering"""

    model = Listing
    template_name = "quickscale_listings/listing_list.html"
    context_object_name = "listings"
    filterset_class: type[Any] | None = None
    seo_title = "Listings"

    def get_paginate_by(self, queryset):  # type: ignore[no-untyped-def]
        """Return the project's declared page size.

        Rule 3: the value is read directly from Django settings, which the
        module's startup check has already validated against the manifest's
        schema, so there is no fallback here.
        """
        del queryset
        return settings.QS_LISTINGS_PER_PAGE

    def get_filterset_class(self) -> type[Any]:
        """Resolve the filterset class, defaulting to the shared factory."""
        if self.filterset_class is not None:
            return self.filterset_class
        return get_listing_filter(self.model)

    def get_queryset(self) -> QuerySet:
        """Return published listings scoped to the user's org or System for anonymous.

        The org context is already primed by ``ListingsPublicReadMixin.dispatch()``
        via ``org_scope()``, so the default tenant-scoped manager automatically
        filters to the correct organization.
        """
        queryset = self.model.objects.filter(
            status=self.model.Status.PUBLISHED,
            slug__regex=_ROUTABLE_SLUG_PATTERN,
        )
        filterset_class = self.get_filterset_class()
        self.filterset = filterset_class(
            data=self.request.GET or None,
            queryset=queryset,
        )
        return self.filterset.qs

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Add filter values and the SEO context to context.

        A filtered or page-2+ list is not indexable; its canonical points at
        the unfiltered first page, whose path carries no query state.
        """
        context = super().get_context_data(**kwargs)
        context["filter_params"] = {
            "price_min": self.request.GET.get("price_min", ""),
            "price_max": self.request.GET.get("price_max", ""),
            "location": self.request.GET.get("location", ""),
            "status": self.request.GET.get("status", ""),
        }
        page_obj = context.get("page_obj")
        page_number = page_obj.number if page_obj is not None else 1
        filterset = getattr(self, "filterset", None)
        filter_names = getattr(filterset, "filters", {})
        filtered = any(self.request.GET.get(name) for name in filter_names)
        context["seo"] = build_seo(
            self.seo_title,
            canonical=absolute_public_url(self.request.path, self.request),
            noindex=filtered or page_number > 1,
        )
        return context

    def render_to_response(  # type: ignore[override]
        self, context: Any, **response_kwargs: Any
    ) -> HttpResponse:
        """Answer htmx with the results partial, every request with the page.

        The design-system htmx rulebook serves a same-page fragment from the
        page URL (rule 6): an htmx filter request gets the ``results`` partial,
        while a plain GET or a history restore gets the full page so the
        filtered URL stays directly loadable.  Both branches vary on
        ``HX-Request``.  The partial needs ``request`` for ``{% querystring %}``;
        ``fragment_response`` renders it through a ``RequestContext``.
        """
        if is_htmx_request(self.request):
            return fragment_response(
                self.request,
                self.template_name,
                partial=LIST_RESULTS_PARTIAL,
                context=context,
            )
        response = super().render_to_response(context, **response_kwargs)
        patch_vary_headers(response, (HX_REQUEST,))
        return response


class ListingDetailView(PublicCacheMixin, ListingsPublicReadMixin, DetailView):
    """Display single listing detail"""

    model = Listing
    template_name = "quickscale_listings/listing_detail.html"
    context_object_name = "listing"
    slug_url_kwarg = "slug"

    def get_queryset(self) -> QuerySet:
        """Return published listings only, scoped to the user's org or System for anonymous.

        The org context is already primed by ``ListingsPublicReadMixin.dispatch()``
        via ``org_scope()``, so the default tenant-scoped manager automatically
        filters to the correct organization.
        """
        return self.model.objects.filter(status=self.model.Status.PUBLISHED)

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """Serve the listing, or the 410/301 answer a hidden or renamed slug earns."""
        slug = str(self.kwargs[self.slug_url_kwarg])
        listing = self.get_queryset().filter(slug=slug).first()
        if listing is not None:
            self.object = listing
            context = self.get_context_data(object=listing)
            return self.render_to_response(context)

        response = self._hidden_or_renamed_response(slug)
        if response is not None:
            return response
        raise Http404("No listing matches the given query.")

    def _hidden_or_renamed_response(self, slug: str) -> HttpResponse | None:
        """Return 410 for hidden content and 301 for a renamed slug, else ``None``."""
        hidden = (
            self.model.objects.filter(slug=slug)
            .only("pk", "ever_published", "published_at")
            .first()
        )
        if hidden is not None:
            was_published = hidden.ever_published or hidden.published_at is not None
            return HttpResponseGone() if was_published else None

        renamed = self.model.objects.filter(slug_history__contains=[slug])
        published = (
            renamed.filter(
                status=self.model.Status.PUBLISHED,
                slug__regex=_ROUTABLE_SLUG_PATTERN,
            )
            .only("pk", "slug")
            .order_by("-updated_at", "-pk")
            .first()
        )
        if published is not None:
            return redirect(published.get_absolute_url(), permanent=True)
        withdrawn = (
            renamed.filter(Q(ever_published=True) | Q(published_at__isnull=False))
            .only("pk")
            .first()
        )
        if withdrawn is not None:
            return HttpResponseGone()
        return None

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Add rendered markdown and the listing SEO context."""
        context = super().get_context_data(**kwargs)
        rendered = markdownify(escape(self.object.description or ""))
        context["rendered_description"] = sanitize_rendered_html(rendered)
        seo = self.object.get_seo()
        seo["canonical"] = absolute_public_url(seo["canonical"], self.request)
        if self.object.featured_image:
            seo["image"] = absolute_public_url(
                self.object.get_featured_image_url(), self.request
            )
        seo["json_ld"] = _listing_json_ld(self.object, seo)
        context["seo"] = seo
        return context
