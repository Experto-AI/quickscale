"""HTTP views for the QuickScale billing module."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any, cast
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import resolve_url
from django.urls import reverse
from django.views import View
from django.views.generic import TemplateView
from rest_framework.exceptions import (
    NotFound,
    ValidationError,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from quickscale_core.runtime import (
    PlainListPagination,
    QuickscaleScopedRateThrottle,
    QuickscaleSessionAuthentication,
    absolute_public_url,
    build_seo,
)
from quickscale_modules_billing.exceptions import (
    BillingError,
    BillingWebhookError,
    OrgSelectionRequiredError,
)
from quickscale_modules_billing.models import (
    CreditBalance,
    CreditTransaction,
    Plan,
    Subscription,
)
from quickscale_modules_billing.serializers import (
    CancelSubscriptionSerializer,
    CreateCheckoutSessionSerializer,
    CreateBillingPortalSessionSerializer,
    CreateSubscriptionCheckoutSerializer,
    CreditBalanceSerializer,
    CreditTransactionSerializer,
    PlanSerializer,
    SubscriptionSerializer,
)
from quickscale_modules_billing.services import (
    BillingSettingsSnapshot,
    cancel_current_subscription,
    create_checkout_session,
    create_billing_portal_session,
    create_subscription_checkout_session,
    handle_stripe_event,
)
from quickscale_modules_orgs.models import OrgRole
from quickscale_modules_orgs.permissions import (
    HasOrgRole,
    OrgRoleMixin,
    resolve_request_org,
)
from quickscale_modules_orgs.public_context import PublicReadPresentationMixin
from quickscale_ui.cache import PublicCacheMixin  # type: ignore[import-untyped]
from quickscale_ui.pages import PublicPageMixin


def _request_organization(request: Request) -> Any:
    """Return the request's organization, refusing a caller without one.

    The view's ``IsAuthenticated``/``HasOrgRole`` guard has authorized the
    caller (Module Conventions rule 19), so this only resolves the
    organization the handler attributes its work to.  A superuser passes
    ``HasOrgRole`` without organization context, so the missing-selection
    case still answers the module's ``org_selection_required`` error.
    Billing's routes are flat, so there is no ``org_slug`` route kwarg; the
    organization comes from the middleware-populated ``request.org``.
    """
    organization = resolve_request_org(request._request, {})
    if organization is None:
        raise OrgSelectionRequiredError()
    return organization


def _json_object_payload(request: Request) -> Mapping[str, Any]:
    """Return the request's JSON object payload or fail validation."""
    payload = request.data
    if not isinstance(payload, Mapping):
        raise ValidationError({"non_field_errors": ["JSON object payload expected"]})
    return payload


def _page_organization(request: HttpRequest) -> Any:
    """Return the request's organization after the page guard admitted it."""
    organization = resolve_request_org(request, {})
    if organization is None:
        raise PermissionDenied("Organization context is required for billing actions.")
    return organization


def _create_portal_session(user: Any, *, request: Any, organization: Any) -> str:
    """Open the organization-scoped billing portal session for one request."""
    return create_billing_portal_session(
        user,
        return_url=request.build_absolute_uri(
            reverse("quickscale_billing:portal_return")
        ),
        organization=organization,
    )


def _cancel_subscription_for_request(user: Any, *, organization: Any) -> None:
    """Schedule cancellation through the module's existing cancellation flow."""
    cancel_current_subscription(user, organization=organization)


def _current_subscription(organization: Any) -> Subscription | None:
    return (
        Subscription.all_objects.select_related("plan")
        .filter(organization=organization)
        .filter(Subscription.current_status_q())
        .order_by("-id")
        .first()
    )


def _subscription_can_cancel(subscription: Subscription | None) -> bool:
    return subscription is not None and subscription.status in {
        Subscription.Status.ACTIVE,
        Subscription.Status.TRIALING,
    }


def _redirect_after_post(url: str) -> HttpResponse:
    """Answer a completed HTML POST with a 303 See Other redirect."""
    return HttpResponseRedirect(url, status=303)


def _http_url(value: Any) -> str | None:
    """Return an absolute HTTP(S) URL, or ``None`` for an unusable value."""
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return candidate


def _portal_session_throttled(request: HttpRequest, view: Any) -> bool:
    """Apply the shared billing portal scope before a Stripe-calling action."""
    throttle = QuickscaleScopedRateThrottle()
    drf_request = Request(
        request,
        authenticators=[QuickscaleSessionAuthentication()],
    )
    return not throttle.allow_request(drf_request, view)


def _throttled_response() -> HttpResponse:
    return HttpResponse(
        "Too many billing requests. Try again later.",
        status=429,
        content_type="text/plain",
    )


def _pop_portal_continue_url(session: Any, organization: Any) -> str | None:
    """Return and consume the pending portal URL bound to this organization."""
    payload = session.pop(_PORTAL_CONTINUE_SESSION_KEY, None)
    if not isinstance(payload, dict):
        return None
    if payload.get("organization_id") != str(getattr(organization, "pk", organization)):
        return None
    return _http_url(payload.get("portal_url"))


def _dashboard_url(*, organization: Any | None) -> str:
    return reverse("quickscale_billing:dashboard")


def _pricing_url(*, organization: Any | None) -> str:
    return reverse("quickscale_billing:pricing_page")


_ZERO_DECIMAL_PRICE_CURRENCIES = frozenset({"jpy"})
_PORTAL_CONTINUE_SESSION_KEY = "quickscale_billing:portal-continue"


def _format_price_cents(cents: int, currency: str) -> str:
    normalized_currency = currency.strip().lower()
    if not normalized_currency:
        raise ValueError("Plan currency is required.")
    decimal_places = 0 if normalized_currency in _ZERO_DECIMAL_PRICE_CURRENCIES else 2
    amount = Decimal(cents) / (Decimal(10) ** decimal_places)
    amount_format = ",.0f" if decimal_places == 0 else ",.2f"
    formatted_amount = format(amount, amount_format)
    if normalized_currency == "usd":
        return f"${formatted_amount}"
    return f"{normalized_currency.upper()} {formatted_amount}"


class _TransactionPagination(PlainListPagination):
    """Transactions page size driven by QS_BILLING_TRANSACTIONS_PER_PAGE."""

    page_size_setting = "QS_BILLING_TRANSACTIONS_PER_PAGE"


class _PlanPagination(PlainListPagination):
    """Plan catalog page size driven by QS_BILLING_PLANS_PER_PAGE."""

    page_size_setting = "QS_BILLING_PLANS_PER_PAGE"


class _BillingAPIView(APIView):
    """Shared DRF wiring for billing's JSON endpoints.

    Session authentication only, through core's one session authentication
    class (DRF enforces CSRF on unsafe methods), and billing data is
    owner-only: the default guard is ``IsAuthenticated`` plus orgs'
    ``HasOrgRole(OrgRole.OWNER)``, and a public endpoint states its
    ``[AllowAny]`` guard on the view (Module Conventions rule 19).
    The composed ``REST_FRAMEWORK`` defaults make the endpoints JSON-only
    (Module Conventions rule 9), so an HTML-preferring client never receives
    DRF's browsable-API page instead of the one QuickScale error shape; the
    view declares no renderer or parser of its own.
    """

    authentication_classes = [QuickscaleSessionAuthentication]
    permission_classes = [IsAuthenticated, HasOrgRole(OrgRole.OWNER)]

    def handle_exception(self, exc: Exception) -> Response:
        """Classify a webhook-scoped provider failure as a server error here.

        ``BillingWebhookError`` carries 400 for the signature-verified webhook
        transport (Module Conventions rule 26); on a customer-facing endpoint
        the same provider anomaly is a server-side failure, so it answers the
        base error's 500 instead.
        """
        if isinstance(exc, BillingWebhookError):
            exc = BillingError(str(exc))
        return super().handle_exception(exc)


class _RenderedAPIView(_BillingAPIView):
    """APIView variant that renders the response during dispatch.

    DRF 3.16+ defers response rendering to the WSGI handler layer, so
    calling ``as_view()(request)`` directly (outside the middleware
    stack) leaves ``response.content`` inaccessible.  This mixin renders
    the response at the end of ``dispatch()`` so that the content is
    available immediately — preserving the pre-existing behavior for
    direct view invocations.
    """

    def dispatch(self, *args: Any, **kwargs: Any) -> HttpResponse:
        response = super().dispatch(*args, **kwargs)
        if isinstance(response, Response):
            response.render()
        return response


class PlanListView(_BillingAPIView):
    """Return the public recurring billing catalog."""

    http_method_names = ["get"]
    # The catalog is the module's one public JSON endpoint, so it states its
    # own AllowAny guard instead of the base's owner-only default (rule 19).
    permission_classes = [AllowAny]
    pagination_class = _PlanPagination

    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        queryset = Plan.objects.filter(
            is_active=True,
            billing_interval__in=[
                Plan.BillingInterval.MONTHLY,
                Plan.BillingInterval.YEARLY,
            ],
        ).order_by("name", "pk")
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = PlanSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


class CreateCheckoutSessionView(_RenderedAPIView):
    """Create a hosted Stripe checkout session for a one-time credit purchase."""

    http_method_names = ["post"]
    # Tighter than the generated user/anon defaults; the rate for this scope
    # is contributed by the billing wiring spec.
    throttle_scope = "quickscale_billing_checkout"

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        organization = _request_organization(request)

        payload = _json_object_payload(request)
        serializer = CreateCheckoutSessionSerializer(data=payload)
        if not serializer.is_valid():
            raise ValidationError(serializer.errors)

        checkout_url = create_checkout_session(
            request.user,
            plan=serializer.validated_data["plan"],
            success_url=request.build_absolute_uri(
                reverse("quickscale_billing:purchase_success")
            ),
            cancel_url=request.build_absolute_uri(
                reverse("quickscale_billing:purchase_cancel")
            ),
            organization=organization,
        )
        return Response({"checkout_url": checkout_url})


class CreateSubscriptionCheckoutView(_RenderedAPIView):
    """Create a hosted Stripe checkout session for a recurring subscription."""

    http_method_names = ["post"]
    # Tighter than the generated user/anon defaults; the rate for this scope
    # is contributed by the billing wiring spec.
    throttle_scope = "quickscale_billing_checkout"

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        organization = _request_organization(request)

        payload = _json_object_payload(request)
        serializer = CreateSubscriptionCheckoutSerializer(data=payload)
        if not serializer.is_valid():
            raise ValidationError(serializer.errors)

        checkout_url = create_subscription_checkout_session(
            request.user,
            plan=serializer.validated_data["plan"],
            success_url=request.build_absolute_uri(
                reverse("quickscale_billing:subscription_success")
            ),
            cancel_url=request.build_absolute_uri(
                reverse("quickscale_billing:subscription_cancel")
            ),
            organization=organization,
        )
        return Response({"checkout_url": checkout_url})


class CancelSubscriptionView(_RenderedAPIView):
    """Cancel the authenticated organization's current recurring subscription."""

    http_method_names = ["post"]
    # Stripe-calling session endpoint; the rate for this scope is contributed
    # by the billing wiring spec.
    throttle_scope = "quickscale_billing_portal"

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        organization = _request_organization(request)

        payload = _json_object_payload(request)
        serializer = CancelSubscriptionSerializer(data=payload)
        if not serializer.is_valid():
            raise ValidationError(serializer.errors)

        _cancel_subscription_for_request(request.user, organization=organization)
        return Response(status=204)


class CreateBillingPortalSessionView(_RenderedAPIView):
    """Create a hosted Stripe billing portal session for the current organization."""

    http_method_names = ["post"]
    # Stripe-calling session endpoint; the rate for this scope is contributed
    # by the billing wiring spec.
    throttle_scope = "quickscale_billing_portal"

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        organization = _request_organization(request)

        payload = _json_object_payload(request)
        serializer = CreateBillingPortalSessionSerializer(data=payload)
        if not serializer.is_valid():
            raise ValidationError(serializer.errors)

        portal_url = _create_portal_session(
            request.user,
            request=request,
            organization=organization,
        )
        return Response({"portal_url": portal_url})


class CreditBalanceView(_BillingAPIView):
    """Return the authenticated organization's current credit balance snapshot."""

    http_method_names = ["get"]

    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        organization = _request_organization(request)

        balance = CreditBalance.all_objects.filter(organization=organization).first()
        if balance is None:
            balance = CreditBalance(organization=organization, balance=0)
        serializer = CreditBalanceSerializer(balance)
        return Response(serializer.data)


class CreditTransactionListView(_BillingAPIView):
    """Return the authenticated organization's paginated credit transaction history."""

    http_method_names = ["get"]
    pagination_class = _TransactionPagination

    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        organization = _request_organization(request)

        queryset = CreditTransaction.all_objects.filter(organization=organization)
        queryset = queryset.order_by("-created_at", "-id")
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = CreditTransactionSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


class SubscriptionDetailView(_BillingAPIView):
    """Return the authenticated organization's current recurring subscription."""

    http_method_names = ["get"]

    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        organization = _request_organization(request)

        subscription = (
            Subscription.all_objects.select_related("plan")
            .filter(organization=organization)
            .filter(Subscription.current_status_q())
            .order_by("-id")
            .first()
        )
        if subscription is None:
            raise NotFound("Current subscription not found.")

        serializer = SubscriptionSerializer(subscription)
        return Response(serializer.data)


class StripePublishableKeyView(_BillingAPIView):
    """Return the authenticated Stripe publishable key for billing UI clients."""

    http_method_names = ["get"]

    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        _request_organization(request)

        snapshot = BillingSettingsSnapshot.from_settings()
        return Response({"publishable_key": snapshot.resolve_publishable_key()})


class _BillingOwnerPageMixin(LoginRequiredMixin, OrgRoleMixin):
    """Require login and the active organization's owner role for a page."""

    min_org_role = OrgRole.OWNER

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """Require login first, then the owner org role."""
        return cast(HttpResponse, super().dispatch(request, *args, **kwargs))


class BillingDashboardView(_BillingOwnerPageMixin, TemplateView):
    """Module-owned billing dashboard mount page."""

    template_name = "quickscale_billing/dashboard.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        organization = getattr(self.request, "org", None)
        if organization is None:
            return context

        balance = CreditBalance.all_objects.filter(organization=organization).first()
        if balance is None:
            balance = CreditBalance(organization=organization, balance=0)
        recent_transactions = list(
            CreditTransaction.all_objects.filter(organization=organization).order_by(
                "-created_at",
                "-id",
            )[:10]
        )
        subscription = _current_subscription(organization)
        context.update(
            {
                "balance": balance,
                "can_cancel_subscription": _subscription_can_cancel(subscription),
                "cancel_confirmation_url": reverse(
                    "quickscale_billing:dashboard_cancel"
                ),
                "portal_action_url": reverse("quickscale_billing:dashboard_portal"),
                "pricing_url": _pricing_url(organization=organization),
                "recent_transactions": recent_transactions,
                "subscription": subscription,
            }
        )
        return context


class BillingPortalActionView(_BillingOwnerPageMixin, View):
    """Create a Stripe billing portal session for the owner's organization."""

    throttle_scope = "quickscale_billing_portal"

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        del args, kwargs
        if _portal_session_throttled(request, self):
            return _throttled_response()
        organization = _page_organization(request)
        try:
            raw_portal_url = _create_portal_session(
                request.user,
                request=request,
                organization=organization,
            )
        except BillingError as error:
            messages.error(request, str(error))
            return _redirect_after_post(_dashboard_url(organization=organization))
        portal_url = _http_url(raw_portal_url)
        if portal_url is None:
            messages.error(
                request,
                "Stripe billing portal session creation did not return a usable hosted URL.",
            )
            return _redirect_after_post(_dashboard_url(organization=organization))
        request.session[_PORTAL_CONTINUE_SESSION_KEY] = {
            "organization_id": str(getattr(organization, "pk", organization)),
            "portal_url": portal_url,
        }
        return _redirect_after_post(
            reverse("quickscale_billing:dashboard_portal_continue")
        )


class BillingPortalContinueView(_BillingOwnerPageMixin, TemplateView):
    """Link to the pending portal session from a same-origin continuation page.

    The generated Content Security Policy restricts ``form-action`` to self,
    so a form POST cannot redirect straight to Stripe; this page gives the
    owner an explicit link instead.
    """

    template_name = "quickscale_billing/portal_continue.html"

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        del args, kwargs
        organization = _page_organization(request)
        portal_url = _pop_portal_continue_url(request.session, organization)
        if portal_url is None:
            messages.error(
                request,
                "Open the billing portal from the billing dashboard to start a new session.",
            )
            return HttpResponseRedirect(_dashboard_url(organization=organization))
        context = self.get_context_data()
        context.update(
            {
                "dashboard_url": _dashboard_url(organization=organization),
                "portal_url": portal_url,
            }
        )
        return self.render_to_response(context)


class SubscriptionCancelConfirmView(_BillingOwnerPageMixin, TemplateView):
    """Confirm and process the owner's recurring subscription cancellation.

    GET renders the confirmation page for a cancellable current subscription;
    POST requires the explicit confirmation value, schedules cancellation at
    period end through the shared billing service, and redirects to the
    dashboard.
    """

    template_name = "quickscale_billing/subscription_cancel_confirm.html"
    throttle_scope = "quickscale_billing_portal"
    confirmation_value = "cancel-subscription"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        organization = _page_organization(self.request)
        subscription = kwargs.get("subscription")
        if subscription is None:
            subscription = _current_subscription(organization)
        context.update(
            {
                "cancel_action_url": reverse("quickscale_billing:dashboard_cancel"),
                "confirmation_error": kwargs.get("confirmation_error"),
                "confirmation_value": self.confirmation_value,
                "dashboard_url": _dashboard_url(organization=organization),
                "subscription": subscription,
            }
        )
        return context

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        organization = _page_organization(request)
        subscription = _current_subscription(organization)
        if not _subscription_can_cancel(subscription):
            return HttpResponseRedirect(_dashboard_url(organization=organization))
        kwargs["subscription"] = subscription
        return super().get(request, *args, **kwargs)

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        del args, kwargs
        if _portal_session_throttled(request, self):
            return _throttled_response()
        organization = _page_organization(request)
        if request.POST.get("confirm") != self.confirmation_value:
            subscription = _current_subscription(organization)
            if not _subscription_can_cancel(subscription):
                return HttpResponseRedirect(_dashboard_url(organization=organization))
            return self.render_to_response(
                self.get_context_data(
                    subscription=subscription,
                    confirmation_error="Confirm the cancellation to continue.",
                ),
                status=400,
            )
        try:
            _cancel_subscription_for_request(request.user, organization=organization)
        except BillingError as error:
            messages.error(request, str(error))
            return _redirect_after_post(_dashboard_url(organization=organization))
        messages.success(
            request,
            "Your subscription will cancel at the end of the current billing period.",
        )
        return _redirect_after_post(_dashboard_url(organization=organization))


class BillingPublicReadMixin(PublicReadPresentationMixin):
    """Explicit public-read declaration for billing's unauthenticated pages.

    The pricing page and the Stripe return pages are public by design; the
    named mixin states that guard decision on each view (Module Conventions
    rule 19), so no page carries an unstated or hand-written guard.  No page
    reads a tenant-scoped row — the pricing page reads the global plan
    catalog and the return pages build named URLs — so the mixin declares
    orgs' no-DB presentation marker rather than priming tenant context.
    """


class PricingPageView(
    PublicCacheMixin, PublicPageMixin, BillingPublicReadMixin, TemplateView
):
    """Public billing pricing mount page."""

    template_name = "quickscale_billing/pricing.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        plans = list(
            Plan.objects.filter(is_active=True).order_by(
                "billing_interval",
                "price_cents",
                "pk",
            )
        )
        for plan in plans:
            plan.price_display = _format_price_cents(plan.price_cents, plan.currency)

        pricing_url = _pricing_url(organization=None)
        context.update(
            {
                "seo": build_seo(
                    "Choose a billing plan",
                    description=(
                        "Compare one-time credit packs and recurring subscriptions."
                    ),
                    canonical=absolute_public_url(self.request.path, self.request),
                ),
                "plans": plans,
                "billing_url": (
                    _dashboard_url(organization=None)
                    if self.request.user.is_authenticated
                    else pricing_url
                ),
                "billing_destination_kind": "dashboard",
                "pricing_login_url": (
                    f"{resolve_url(settings.LOGIN_URL)}?next={pricing_url}"
                ),
                "viewer_is_authenticated": self.request.user.is_authenticated,
            }
        )
        return context


class BillingPortalReturnView(BillingPublicReadMixin, TemplateView):
    """Public return page for hosted Stripe billing portal sessions."""

    template_name = "quickscale_billing/portal_return.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["dashboard_url"] = _dashboard_url(
            organization=getattr(self.request, "org", None),
        )
        return context


class PurchaseSuccessView(BillingPublicReadMixin, TemplateView):
    """Public success landing page for hosted checkout returns."""

    template_name = "quickscale_billing/purchase_success.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["dashboard_url"] = _dashboard_url(
            organization=getattr(self.request, "org", None),
        )
        return context


class PurchaseCancelView(BillingPublicReadMixin, TemplateView):
    """Public cancel landing page for hosted checkout returns."""

    template_name = "quickscale_billing/purchase_cancel.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["pricing_url"] = _pricing_url(
            organization=getattr(self.request, "org", None),
        )
        return context


class SubscriptionSuccessView(BillingPublicReadMixin, TemplateView):
    """Public success landing page for recurring checkout returns."""

    template_name = "quickscale_billing/subscription_success.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["dashboard_url"] = _dashboard_url(
            organization=getattr(self.request, "org", None),
        )
        return context


class SubscriptionCancelView(BillingPublicReadMixin, TemplateView):
    """Public cancel landing page for recurring checkout returns."""

    template_name = "quickscale_billing/subscription_cancel.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["pricing_url"] = _pricing_url(
            organization=getattr(self.request, "org", None),
        )
        return context


class StripeWebhookView(APIView):
    """Transport-only Stripe webhook endpoint for billing.

    The signature header is the authentication (Module Conventions rule 26),
    so the view declares no authentication, permission, or throttle classes
    and passes the raw body and signature to one ``services.py`` function.
    """

    authentication_classes = []
    permission_classes = []
    throttle_classes = []
    http_method_names = ["post"]

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        result = handle_stripe_event(
            body=request.body,
            signature=request.headers.get("Stripe-Signature", ""),
        )
        return Response({"status": "accepted", "duplicate": result.duplicate})
