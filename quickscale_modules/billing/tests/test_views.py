"""Tests for billing checkout and webhook views."""

from __future__ import annotations

from datetime import timedelta
import json
from typing import Any
from urllib.parse import urlencode

import pytest
from django.conf import settings
from django.test import Client, RequestFactory, override_settings
from django.shortcuts import resolve_url
from django.urls import reverse
from django.utils import timezone

import quickscale_modules_billing.views as billing_views
from quickscale_modules_billing.models import (
    CreditBalance,
    CreditTransaction,
    Plan,
    Subscription,
)
from quickscale_modules_billing.exceptions import (
    BillingConfigurationError,
    BillingDisabledError,
    BillingValidationError,
    BillingWebhookError,
    BillingWebhookSignatureError,
)
from quickscale_modules_billing._settings import StripeWebhookResult
from quickscale_modules_billing.views import (
    BillingPortalReturnView,
    CreateCheckoutSessionView,
    PricingPageView,
)
from quickscale_modules_orgs.current_org import org_scope
from quickscale_modules_orgs.middleware import TenantMiddleware
from quickscale_modules_orgs.models import Organization


def _create_one_time_plan(
    *,
    slug: str = "credits-pack",
    price_id: str = "price_credits_pack",
    credits: int = 250,
    price_cents: int = 4900,
) -> Plan:
    return Plan.objects.create(
        name="Credits Pack",
        slug=slug,
        stripe_price_id=price_id,
        credits_per_period=credits,
        price_cents=price_cents,
        currency="usd",
        billing_interval=Plan.BillingInterval.ONE_TIME,
        is_active=True,
    )


def _create_recurring_plan(
    *,
    slug: str = "starter-monthly",
    price_id: str = "price_starter_monthly",
    credits: int = 100,
    price_cents: int = 1900,
    currency: str = "usd",
    interval: str = Plan.BillingInterval.MONTHLY,
    is_active: bool = True,
    name: str = "Starter Monthly",
) -> Plan:
    return Plan.objects.create(
        name=name,
        slug=slug,
        stripe_price_id=price_id,
        credits_per_period=credits,
        price_cents=price_cents,
        currency=currency,
        billing_interval=interval,
        is_active=is_active,
    )


def _create_credit_transaction(
    *,
    user: Any,
    amount: int,
    balance_after: int,
    description: str,
    organization: Any | None = None,
) -> CreditTransaction:
    return CreditTransaction.all_objects.create(
        user=user,
        organization=organization,
        amount=amount,
        transaction_type=CreditTransaction.TransactionType.PURCHASE,
        description=description,
        balance_after=balance_after,
    )


@pytest.fixture
def mock_org_resolution(monkeypatch, organization):
    """Resolve the test organization for the guard and the view body.

    The DRF permission guard resolves through
    ``quickscale_modules_orgs.permissions`` and the view body through
    billing's own import, so both must see the same organization without
    middleware.
    """

    def resolve(request, route_kwargs=None):
        return organization

    monkeypatch.setattr(
        "quickscale_modules_orgs.permissions.resolve_request_org", resolve
    )
    monkeypatch.setattr(billing_views, "resolve_request_org", resolve)


@pytest.fixture
def request_with_org(organization):
    """Return a RequestFactory and set request.org for direct view calls."""

    def _make_request(method: str = "get", path: str = "/") -> Any:
        from django.test import RequestFactory as RF

        request = RF().get(path) if method == "get" else RF().post(path)
        request.org = organization
        return request

    return _make_request


def test_checkout_view_returns_json_401_for_anonymous_requests() -> None:
    csrf_client = Client(enforce_csrf_checks=True)

    response = csrf_client.post(
        reverse("quickscale_billing:purchase_checkout"),
        data=json.dumps({"plan_slug": "credits-pack"}),
        content_type="application/json",
    )

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "not_authenticated",
            "message": "Authentication credentials were not provided.",
        }
    }


def test_checkout_view_refuses_an_html_preference(client: Client) -> None:
    """An HTML-preferring client gets the one error shape, not a browser page."""
    response = client.post(
        reverse("quickscale_billing:purchase_checkout"),
        data=json.dumps({"plan_slug": "credits-pack"}),
        content_type="application/json",
        HTTP_ACCEPT="text/html",
    )

    assert response.status_code == 406
    assert response.json()["error"]["code"] == "not_acceptable"


@pytest.mark.django_db
def test_checkout_view_refuses_a_form_encoded_body(
    client: Client, user, mock_org_resolution
) -> None:
    """The composed JSON parser default refuses a form-encoded body with 415."""
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:purchase_checkout"),
        data=urlencode({"plan_slug": "credits-pack"}),
        content_type="application/x-www-form-urlencoded",
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_media_type"


@pytest.mark.django_db
def test_checkout_view_refuses_missing_or_unauthorized_organization(
    client: Client,
    user,
    organization,
    django_user_model,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The guard answers the shared 403 for a missing or unauthorized organization.

    An authenticated caller without an organization context and a member
    below the owner role both answer the shared ``403`` shape.
    """
    route = reverse("quickscale_billing:purchase_checkout")

    client.force_login(user)
    response = client.post(route, data=json.dumps({}), content_type="application/json")
    assert response.status_code == 403
    assert response.json() == {
        "error": {
            "code": "permission_denied",
            "message": "You do not have permission to perform this action.",
        }
    }

    from quickscale_modules_orgs.models import (
        OrgRole,
        OrganizationMembership,
    )

    member = django_user_model.objects.create_user(
        username="billing-member",
        email="billing-member@example.com",
        password="billingpass123",
    )
    OrganizationMembership.objects.create(
        user=member, organization=organization, role=OrgRole.MEMBER
    )
    monkeypatch.setattr(
        "quickscale_modules_orgs.permissions.resolve_request_org",
        lambda request, route_kwargs=None: organization,
    )
    monkeypatch.setattr(
        billing_views,
        "resolve_request_org",
        lambda request, route_kwargs=None: organization,
    )
    client.force_login(member)
    response = client.post(route, data=json.dumps({}), content_type="application/json")
    assert response.status_code == 403
    assert response.json() == {
        "error": {
            "code": "permission_denied",
            "message": "You do not have permission to perform this action.",
        }
    }


@pytest.mark.django_db
def test_checkout_view_answers_org_selection_required_for_superuser_without_org(
    client: Client,
    django_user_model,
) -> None:
    """A superuser without organization context answers the module's 409.

    The superuser passes the role guard without organization context, so the
    view body raises ``OrgSelectionRequiredError``; a regular member never
    reaches it (the guard refuses first).
    """
    superuser = django_user_model.objects.create_superuser(
        username="billing-superuser",
        email="billing-superuser@example.com",
        password="billingpass123",
    )
    client.force_login(superuser)

    response = client.post(
        reverse("quickscale_billing:purchase_checkout"),
        data=json.dumps({}),
        content_type="application/json",
    )

    assert response.status_code == 409
    assert response.json() == {
        "error": {
            "code": "org_selection_required",
            "message": "Organization selection required.",
        }
    }


@pytest.mark.django_db
def test_checkout_view_answers_disabled_runtime_with_module_off_404(
    client: Client,
    user,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    """A disabled billing runtime answers 404, as the Stripe webhook does."""
    _create_one_time_plan(slug="credits-pack")

    def raise_disabled(*args: Any, **kwargs: Any) -> str:
        raise BillingDisabledError("Billing module is disabled.")

    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_checkout_session",
        raise_disabled,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:purchase_checkout"),
        data=json.dumps({"plan_slug": "credits-pack"}),
        content_type="application/json",
    )

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "not_found", "message": "Billing module is disabled."}
    }


@pytest.mark.django_db
def test_checkout_view_answers_provider_failure_as_server_error(
    client: Client,
    user,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    """A webhook-scoped provider failure is a server error on this endpoint."""
    _create_one_time_plan(slug="credits-pack")

    def raise_provider_failure(*args: Any, **kwargs: Any) -> str:
        raise BillingWebhookError("Stripe customer creation did not return an id.")

    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_checkout_session",
        raise_provider_failure,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:purchase_checkout"),
        data=json.dumps({"plan_slug": "credits-pack"}),
        content_type="application/json",
    )

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "billing_error",
            "message": "Stripe customer creation did not return an id.",
        }
    }


def test_subscription_checkout_view_returns_json_401_for_anonymous_requests() -> None:
    csrf_client = Client(enforce_csrf_checks=True)

    response = csrf_client.post(
        reverse("quickscale_billing:subscription_checkout"),
        data=json.dumps({"plan_slug": "starter-monthly"}),
        content_type="application/json",
    )

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "not_authenticated",
            "message": "Authentication credentials were not provided.",
        }
    }


def test_cancel_subscription_view_returns_json_401_for_anonymous_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    csrf_client = Client(enforce_csrf_checks=True)
    called = False

    def fake_cancel_current_subscription(
        auth_user,
        *,
        organization: Any | None = None,
    ) -> None:
        del auth_user, organization
        nonlocal called
        called = True

    monkeypatch.setattr(
        "quickscale_modules_billing.views.cancel_current_subscription",
        fake_cancel_current_subscription,
    )

    response = csrf_client.post(
        reverse("quickscale_billing:subscription_cancel_current"),
        data=json.dumps({}),
        content_type="application/json",
    )

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "not_authenticated",
            "message": "Authentication credentials were not provided.",
        }
    }
    assert called is False


def test_billing_portal_session_view_returns_json_401_for_anonymous_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    csrf_client = Client(enforce_csrf_checks=True)
    called = False

    def fake_create_billing_portal_session(
        auth_user,
        return_url: str,
        *,
        organization: Any | None = None,
    ) -> str:
        del auth_user, return_url, organization
        nonlocal called
        called = True
        return "https://billing.example.com/portal-session"

    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_billing_portal_session",
        fake_create_billing_portal_session,
    )

    response = csrf_client.post(
        reverse("quickscale_billing:portal_session"),
        data=json.dumps({}),
        content_type="application/json",
    )

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "not_authenticated",
            "message": "Authentication credentials were not provided.",
        }
    }
    assert called is False


@pytest.mark.parametrize(
    "route_name",
    [
        "config",
        "credit_balance",
        "credit_transactions",
        "subscription_detail",
    ],
)
def test_billing_read_views_return_json_401_for_anonymous_requests(
    client: Client,
    route_name: str,
) -> None:
    response = client.get(reverse(f"quickscale_billing:{route_name}"))

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "not_authenticated",
            "message": "Authentication credentials were not provided.",
        }
    }


@pytest.mark.django_db
def test_plan_list_view_is_public_and_returns_only_active_recurring_plans(
    client: Client,
) -> None:
    monthly_plan = _create_recurring_plan(
        slug="starter-monthly",
        price_id="price_starter_monthly",
        name="Starter Monthly",
    )
    yearly_plan = _create_recurring_plan(
        slug="starter-yearly",
        price_id="price_starter_yearly",
        price_cents=19000,
        credits=1200,
        interval=Plan.BillingInterval.YEARLY,
        name="Starter Yearly",
    )
    _create_one_time_plan(slug="credits-pack", price_id="price_credits_pack")
    _create_recurring_plan(
        slug="starter-inactive",
        price_id="price_starter_inactive",
        is_active=False,
        name="Starter Inactive",
    )

    response = client.get(reverse("quickscale_billing:subscription_plans"))

    assert response.status_code == 200
    assert response.json() == [
        {
            "name": monthly_plan.name,
            "slug": monthly_plan.slug,
            "credits_per_period": monthly_plan.credits_per_period,
            "price_cents": monthly_plan.price_cents,
            "currency": monthly_plan.currency,
            "billing_interval": monthly_plan.billing_interval,
        },
        {
            "name": yearly_plan.name,
            "slug": yearly_plan.slug,
            "credits_per_period": yearly_plan.credits_per_period,
            "price_cents": yearly_plan.price_cents,
            "currency": yearly_plan.currency,
            "billing_interval": yearly_plan.billing_interval,
        },
    ]


@pytest.mark.django_db
@override_settings(QS_BILLING_PLANS_PER_PAGE=1)
def test_plan_list_view_reads_plans_per_page_setting(client: Client) -> None:
    """PlanListView pages by QS_BILLING_PLANS_PER_PAGE (rule 9)."""
    _create_recurring_plan(
        slug="starter-monthly",
        price_id="price_starter_monthly",
        name="Starter Monthly",
    )
    _create_recurring_plan(
        slug="starter-yearly",
        price_id="price_starter_yearly",
        price_cents=19000,
        credits=1200,
        interval=Plan.BillingInterval.YEARLY,
        name="Starter Yearly",
    )

    first_page_response = client.get(reverse("quickscale_billing:subscription_plans"))
    second_page_response = client.get(
        reverse("quickscale_billing:subscription_plans"),
        {"page": 2},
    )

    assert first_page_response.status_code == 200
    assert second_page_response.status_code == 200
    assert [item["slug"] for item in first_page_response.json()] == ["starter-monthly"]
    assert [item["slug"] for item in second_page_response.json()] == ["starter-yearly"]


def test_billing_dashboard_view_redirects_anonymous_users_to_login(
    client: Client,
) -> None:
    dashboard_url = reverse("quickscale_billing:dashboard")

    response = client.get(dashboard_url)

    assert response.status_code == 302
    assert (
        response["Location"]
        == f"{resolve_url(settings.LOGIN_URL)}?next={dashboard_url}"
    )


@pytest.mark.django_db
def test_billing_dashboard_view_renders_for_authenticated_users(
    user,
    organization,
    org_context,
) -> None:
    from quickscale_modules_orgs.models import (
        OrgRole,
        OrganizationMembership,
    )

    OrganizationMembership.objects.update_or_create(
        user=user, organization=organization, role=OrgRole.OWNER
    )
    plan = _create_recurring_plan(
        slug="growth-monthly-dashboard-view",
        price_id="price_growth_monthly_dashboard_view",
        name="Growth Monthly",
    )
    current_period_start = timezone.now()
    CreditBalance.all_objects.create(organization=organization, user=user, balance=275)
    Subscription.all_objects.create(
        user=user,
        organization=organization,
        plan=plan,
        status=Subscription.Status.ACTIVE,
        current_period_start=current_period_start,
        current_period_end=current_period_start + timedelta(days=30),
    )
    for index in range(11):
        _create_credit_transaction(
            user=user,
            organization=organization,
            amount=25,
            balance_after=25 * (index + 1),
            description=f"Dashboard entry {index + 1:02d}",
        )

    request = RequestFactory().get("/billing/dashboard/")
    request.user = user
    request.org = organization

    response = billing_views.BillingDashboardView.as_view()(request)
    response.render()
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert "Billing dashboard" in content
    assert "Credit balance" in content
    assert "275" in content
    assert "available credits" in content
    assert "Growth Monthly" in content
    assert "Active" in content
    assert "Manage via Stripe portal" in content
    assert "Cancel subscription" in content
    assert "Recent transactions" in content
    assert "Dashboard entry 11" in content
    assert "Dashboard entry 01" not in content
    assert 'id="billing-root"' in content
    assert 'data-view="dashboard"' in content
    assert 'class="qs-card"' in content
    assert "qs-btn-primary" in content
    assert "quickscale_billing/css/billing.css" not in content


@pytest.mark.django_db
def test_billing_dashboard_view_without_subscription_links_every_plans_cta_to_pricing(
    user,
    organization,
) -> None:
    from quickscale_modules_orgs.models import (
        OrgRole,
        OrganizationMembership,
    )

    OrganizationMembership.objects.update_or_create(
        user=user, organization=organization, role=OrgRole.OWNER
    )
    request = RequestFactory().get("/billing/dashboard/")
    request.user = user
    request.org = organization

    response = billing_views.BillingDashboardView.as_view()(request)
    response.render()
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert "No active subscription" in content
    assert "{{" not in content
    assert content.count('href="/billing/pricing/"') == 2


@pytest.mark.django_db
def test_pricing_page_view_is_public_and_render(client: Client) -> None:
    _create_recurring_plan(
        slug="growth-monthly",
        price_id="price_growth_monthly",
        name="Growth Monthly",
        price_cents=2900,
        credits=200,
    )
    _create_recurring_plan(
        slug="scale-yearly",
        price_id="price_scale_yearly",
        name="Scale Yearly",
        price_cents=24900,
        credits=3000,
        currency="eur",
        interval=Plan.BillingInterval.YEARLY,
    )
    _create_one_time_plan(
        slug="credits-pack-pricing-page",
        price_id="price_credits_pack_pricing_page",
        credits=500,
        price_cents=9900,
    )

    response = client.get(reverse("quickscale_billing:pricing_page"))
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert 'class="site-nav"' in content
    assert "Choose a billing plan" in content
    assert 'id="billing-root"' in content
    assert 'data-view="pricing"' in content
    assert "Monthly plans" in content
    assert "Yearly plans" in content
    assert "One-time credits" in content
    assert "Growth Monthly" in content
    assert "$29.00" in content
    assert "Scale Yearly" in content
    assert "EUR 249.00" in content
    assert "500 credits" in content
    assert "Sign in to purchase" in content
    assert f'href="{resolve_url(settings.LOGIN_URL)}?next=/billing/pricing/"' in content
    assert 'class="qs-card"' in content
    assert "qs-btn-primary" in content
    assert "quickscale_billing/css/billing.css" not in content


@pytest.mark.django_db
def test_pricing_page_view_shows_dashboard_cta_for_authenticated_users(
    client: Client,
    user,
) -> None:
    _create_recurring_plan(
        slug="starter-authenticated",
        price_id="price_starter_authenticated",
        name="Starter Monthly",
    )
    client.force_login(user)

    response = client.get(reverse("quickscale_billing:pricing_page"))
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert "Go to dashboard" in content
    assert 'href="/billing/dashboard/"' in content
    assert "Sign in to purchase" not in content


@pytest.mark.django_db
def test_pricing_page_view_keeps_flat_dashboard_cta_for_authenticated_solo_request_org(
    user,
) -> None:
    _create_recurring_plan(
        slug="starter-authenticated-solo-request-org",
        price_id="price_starter_authenticated_solo_request_org",
        name="Starter Monthly",
    )
    request = RequestFactory().get("/billing/pricing/")
    request.user = user

    response = TenantMiddleware(PricingPageView.as_view())(request)
    response.render()
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert "Go to dashboard" in content
    assert 'href="/billing/dashboard/"' in content


@pytest.mark.django_db
def test_pricing_page_view_formats_supported_zero_decimal_currency_without_fractional_division(
    client: Client,
) -> None:
    _create_recurring_plan(
        slug="jpy-monthly",
        price_id="price_jpy_monthly",
        name="Japan Monthly",
        price_cents=4900,
        credits=300,
        currency="jpy",
    )

    response = client.get(reverse("quickscale_billing:pricing_page"))
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert "Japan Monthly" in content
    assert "JPY 4,900" in content
    assert "JPY 49.00" not in content


@pytest.mark.django_db
def test_pricing_page_view_renders_empty_state_when_no_active_plans(
    client: Client,
) -> None:
    response = client.get(reverse("quickscale_billing:pricing_page"))
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert "No billing plans are active right now." in content
    assert 'class="qs-empty"' in content


@pytest.mark.django_db
def test_billing_config_view_returns_publishable_key_without_secret_key(
    user,
    organization,
    monkeypatch: pytest.MonkeyPatch,
    settings,
) -> None:
    monkeypatch.setattr(settings, "QS_BILLING_PUBLISHABLE_KEY", "pk_test_phase_6a")
    monkeypatch.setattr(settings, "QS_BILLING_SECRET_KEY", "sk_test_phase_6a")

    request = RequestFactory().get("/billing/api/config/")
    request.user = user
    request.org = organization

    response = billing_views.StripePublishableKeyView.as_view()(request)

    assert response.status_code == 200
    assert response.data == {"publishable_key": "pk_test_phase_6a"}
    assert "secret_key" not in response.data
    assert "sk_test_phase_6a" not in response.rendered_content.decode("utf-8")


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("publishable_key_value",),
    [(None,), ("   ",)],
    ids=["missing", "blank"],
)
def test_billing_config_view_returns_500_for_missing_or_blank_publishable_key(
    user,
    monkeypatch: pytest.MonkeyPatch,
    settings,
    publishable_key_value: str | None,
    organization,
) -> None:
    monkeypatch.setattr(settings, "QS_BILLING_SECRET_KEY", "sk_test_phase_6a")
    if publishable_key_value is None:
        monkeypatch.setattr(settings, "QS_BILLING_PUBLISHABLE_KEY", "")
    else:
        monkeypatch.setattr(
            settings, "QS_BILLING_PUBLISHABLE_KEY", publishable_key_value
        )

    request = RequestFactory().get("/billing/api/config/")
    request.user = user
    request.org = organization

    response = billing_views.StripePublishableKeyView.as_view()(request)

    assert response.status_code == 500
    assert response.data == {
        "error": {
            "code": "configuration_error",
            "message": (
                "Stripe publishable key is not configured in the runtime settings."
            ),
        }
    }


def test_checkout_view_missing_csrf_returns_403(user, mock_org_resolution) -> None:
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(user)

    response = csrf_client.post(
        reverse("quickscale_billing:purchase_checkout"),
        data=json.dumps({"plan_slug": "credits-pack"}),
        content_type="application/json",
    )

    assert response.status_code == 403


def test_subscription_checkout_view_missing_csrf_returns_403(
    user, mock_org_resolution
) -> None:
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(user)

    response = csrf_client.post(
        reverse("quickscale_billing:subscription_checkout"),
        data=json.dumps({"plan_slug": "starter-monthly"}),
        content_type="application/json",
    )

    assert response.status_code == 403


def test_cancel_subscription_view_missing_csrf_returns_403_without_calling_service(
    user,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(user)
    called = False

    def fake_cancel_current_subscription(
        auth_user,
        *,
        organization: Any | None = None,
    ) -> None:
        del auth_user, organization
        nonlocal called
        called = True

    monkeypatch.setattr(
        "quickscale_modules_billing.views.cancel_current_subscription",
        fake_cancel_current_subscription,
    )

    response = csrf_client.post(
        reverse("quickscale_billing:subscription_cancel_current"),
        data=json.dumps({}),
        content_type="application/json",
    )

    assert response.status_code == 403
    assert called is False


def test_billing_portal_session_view_missing_csrf_returns_403_without_calling_service(
    user,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(user)
    called = False

    def fake_create_billing_portal_session(
        auth_user,
        return_url: str,
        *,
        organization: Any | None = None,
    ) -> str:
        del auth_user, return_url, organization
        nonlocal called
        called = True
        return "https://billing.example.com/portal-session"

    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_billing_portal_session",
        fake_create_billing_portal_session,
    )

    response = csrf_client.post(
        reverse("quickscale_billing:portal_session"),
        data=json.dumps({}),
        content_type="application/json",
    )

    assert response.status_code == 403
    assert called is False


@pytest.mark.django_db
def test_credit_balance_view_returns_zero_without_creating_balance(
    client: Client,
    user,
    organization,
    org_context,
    mock_org_resolution,
) -> None:
    client.force_login(user)

    response = client.get(reverse("quickscale_billing:credit_balance"))

    assert response.status_code == 200
    assert response.json()["balance"] == 0
    assert response.json()["updated_at"] is None
    assert not CreditBalance.all_objects.filter(organization=organization).exists()


@pytest.mark.django_db
def test_credit_balance_view_returns_only_authenticated_users_balance(
    client: Client,
    user,
    organization,
    org_context,
    django_user_model,
    mock_org_resolution,
) -> None:
    other_user = django_user_model.objects.create_user(
        username="other-balance-user",
        email="other-balance@example.com",
        password="password123",
    )
    other_org = Organization.objects.create(name="OtherOrg", slug="other-org")
    CreditBalance.all_objects.create(organization=organization, user=user, balance=125)
    with org_scope(other_org):
        CreditBalance.all_objects.create(
            organization=other_org, user=other_user, balance=900
        )
    client.force_login(user)

    response = client.get(reverse("quickscale_billing:credit_balance"))

    assert response.status_code == 200
    assert response.json()["balance"] == 125


@pytest.mark.django_db
def test_checkout_view_rejects_caller_supplied_redirect_fields(
    client: Client,
    user,
    mock_org_resolution,
) -> None:
    plan = _create_one_time_plan(slug="credits-redirect-view")
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:purchase_checkout"),
        data=json.dumps(
            {
                "plan_slug": plan.slug,
                "success_url": "https://app.example.com/custom/success",
                "cancel_url": "https://app.example.com/custom/cancel",
            }
        ),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "validation_error",
            "message": "Invalid input.",
            "fields": {
                "cancel_url": ["This field is not allowed."],
                "success_url": ["This field is not allowed."],
            },
        }
    }


@pytest.mark.django_db
def test_subscription_checkout_view_rejects_caller_supplied_redirect_fields(
    client: Client,
    user,
    mock_org_resolution,
) -> None:
    plan = _create_recurring_plan(slug="starter-redirect-view")
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:subscription_checkout"),
        data=json.dumps(
            {
                "plan_slug": plan.slug,
                "success_url": "https://app.example.com/custom/subscription/success",
                "cancel_url": "https://app.example.com/custom/subscription/cancel",
            }
        ),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "validation_error",
            "message": "Invalid input.",
            "fields": {
                "cancel_url": ["This field is not allowed."],
                "success_url": ["This field is not allowed."],
            },
        }
    }


@pytest.mark.django_db
def test_cancel_subscription_view_rejects_caller_supplied_return_url_without_calling_service(
    client: Client,
    user,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    called = False

    def fake_cancel_current_subscription(
        auth_user,
        *,
        organization: Any | None = None,
    ) -> None:
        del auth_user, organization
        nonlocal called
        called = True

    monkeypatch.setattr(
        "quickscale_modules_billing.views.cancel_current_subscription",
        fake_cancel_current_subscription,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:subscription_cancel_current"),
        data=json.dumps({"return_url": "https://app.example.com/custom/return"}),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "validation_error",
            "message": "Invalid input.",
            "fields": {
                "return_url": ["This field is not allowed."],
            },
        }
    }
    assert called is False


@pytest.mark.django_db
def test_billing_portal_session_view_rejects_caller_supplied_return_url_without_calling_service(
    client: Client,
    user,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    called = False

    def fake_create_billing_portal_session(
        auth_user,
        return_url: str,
        *,
        organization: Any | None = None,
    ) -> str:
        del auth_user, return_url, organization
        nonlocal called
        called = True
        return "https://billing.example.com/portal-session"

    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_billing_portal_session",
        fake_create_billing_portal_session,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:portal_session"),
        data=json.dumps({"return_url": "https://app.example.com/custom/return"}),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "validation_error",
            "message": "Invalid input.",
            "fields": {
                "return_url": ["This field is not allowed."],
            },
        }
    }
    assert called is False


@pytest.mark.django_db
def test_credit_transactions_view_returns_only_authenticated_users_transactions(
    client: Client,
    user,
    organization,
    org_context,
    django_user_model,
    mock_org_resolution,
) -> None:
    other_user = django_user_model.objects.create_user(
        username="other-transactions-user",
        email="other-transactions@example.com",
        password="password123",
    )
    other_org = Organization.objects.create(name="OtherOrg", slug="other-org")
    user_transaction = _create_credit_transaction(
        user=user,
        organization=organization,
        amount=125,
        balance_after=125,
        description="Current user purchase",
    )
    with org_scope(other_org):
        _create_credit_transaction(
            user=other_user,
            organization=other_org,
            amount=900,
            balance_after=900,
            description="Other user purchase",
        )
    client.force_login(user)

    response = client.get(reverse("quickscale_billing:credit_transactions"))

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": user_transaction.pk,
            "amount": 125,
            "transaction_type": CreditTransaction.TransactionType.PURCHASE,
            "description": "Current user purchase",
            "balance_after": 125,
            "created_at": user_transaction.created_at.isoformat().replace(
                "+00:00", "Z"
            ),
        }
    ]


@pytest.mark.django_db
def test_credit_transactions_view_uses_fixed_page_size_without_client_override(
    client: Client,
    user,
    organization,
    org_context,
    mock_org_resolution,
) -> None:
    for index in range(30):
        _create_credit_transaction(
            user=user,
            organization=organization,
            amount=index + 1,
            balance_after=index + 1,
            description=f"Purchase {index + 1}",
        )
    client.force_login(user)

    first_page_response = client.get(
        reverse("quickscale_billing:credit_transactions"),
        {"page_size": 5},
    )
    second_page_response = client.get(
        reverse("quickscale_billing:credit_transactions"),
        {"page": 2, "page_size": 5},
    )

    assert first_page_response.status_code == 200
    assert isinstance(first_page_response.json(), list)
    assert len(first_page_response.json()) == 25
    assert second_page_response.status_code == 200
    assert len(second_page_response.json()) == 5


@pytest.mark.django_db
@override_settings(QS_BILLING_TRANSACTIONS_PER_PAGE=2)
def test_credit_transactions_view_reads_transactions_per_page_setting(
    client: Client,
    user,
    organization,
    org_context,
    mock_org_resolution,
) -> None:
    """The ledger list pages by QS_BILLING_TRANSACTIONS_PER_PAGE."""
    for index in range(5):
        _create_credit_transaction(
            user=user,
            organization=organization,
            amount=index + 1,
            balance_after=index + 1,
            description=f"Purchase {index + 1}",
        )
    client.force_login(user)

    first_page_response = client.get(reverse("quickscale_billing:credit_transactions"))
    second_page_response = client.get(
        reverse("quickscale_billing:credit_transactions"),
        {"page": 2},
    )

    assert first_page_response.status_code == 200
    assert len(first_page_response.json()) == 2
    assert second_page_response.status_code == 200
    assert len(second_page_response.json()) == 2


@pytest.mark.django_db
def test_credit_transactions_view_breaks_same_timestamp_ties_by_descending_id(
    client: Client,
    user,
    organization,
    org_context,
    mock_org_resolution,
) -> None:
    created_transactions = [
        _create_credit_transaction(
            user=user,
            organization=organization,
            amount=index + 1,
            balance_after=index + 1,
            description=f"Purchase {index + 1}",
        )
        for index in range(26)
    ]
    shared_timestamp = timezone.now()
    CreditTransaction.all_objects.filter(
        pk__in=[transaction_row.pk for transaction_row in created_transactions]
    ).update(created_at=shared_timestamp)
    expected_ids = sorted(
        (transaction_row.pk for transaction_row in created_transactions),
        reverse=True,
    )
    client.force_login(user)

    first_page_response = client.get(reverse("quickscale_billing:credit_transactions"))
    second_page_response = client.get(
        reverse("quickscale_billing:credit_transactions"),
        {"page": 2},
    )

    assert first_page_response.status_code == 200
    assert second_page_response.status_code == 200
    assert [item["id"] for item in first_page_response.json()] == expected_ids[:25]
    assert [item["id"] for item in second_page_response.json()] == expected_ids[25:]


@pytest.mark.django_db
def test_checkout_view_creates_session_with_server_owned_redirect_urls(
    client: Client,
    user,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    plan = _create_one_time_plan(slug="credits-checkout-view")
    captured_call: dict[str, Any] = {}

    def fake_create_checkout_session(
        auth_user,
        *,
        plan: Any,
        success_url: str,
        cancel_url: str,
        organization: Any | None = None,
    ) -> str:
        captured_call["user"] = auth_user
        captured_call["plan"] = plan
        captured_call["success_url"] = success_url
        captured_call["cancel_url"] = cancel_url
        captured_call["organization"] = organization
        return "https://checkout.stripe.test/session/view"

    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_checkout_session",
        fake_create_checkout_session,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:purchase_checkout"),
        data=json.dumps({"plan_slug": plan.slug}),
        content_type="application/json",
    )

    assert response.status_code == 200
    assert response.json() == {
        "checkout_url": "https://checkout.stripe.test/session/view"
    }
    assert captured_call["user"] == user
    assert captured_call["plan"] == plan
    assert captured_call["success_url"] == "http://testserver/billing/purchase/success/"
    assert captured_call["cancel_url"] == "http://testserver/billing/purchase/cancel/"
    assert captured_call["organization"] is not None


@pytest.mark.django_db
def test_checkout_view_keeps_flat_redirect_urls_for_authenticated_solo_request_org(
    user,
    organization,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _create_one_time_plan(slug="credits-checkout-solo-request-org")
    captured_call: dict[str, Any] = {}

    def fake_create_checkout_session(
        auth_user,
        *,
        plan: Any,
        success_url: str,
        cancel_url: str,
        organization: Any | None = None,
    ) -> str:
        captured_call["user"] = auth_user
        captured_call["plan"] = plan
        captured_call["success_url"] = success_url
        captured_call["cancel_url"] = cancel_url
        captured_call["organization"] = organization
        return "https://checkout.stripe.test/session/solo-request-org"

    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_checkout_session",
        fake_create_checkout_session,
    )

    request = RequestFactory().post(
        "/billing/purchase/checkout/",
        data=json.dumps({"plan_slug": plan.slug}),
        content_type="application/json",
    )
    request.user = user
    request._dont_enforce_csrf_checks = True

    response = TenantMiddleware(CreateCheckoutSessionView.as_view())(request)

    assert response.status_code == 200
    assert json.loads(response.content) == {
        "checkout_url": "https://checkout.stripe.test/session/solo-request-org"
    }
    assert captured_call["user"] == user
    assert captured_call["plan"] == plan
    assert captured_call["success_url"] == "http://testserver/billing/purchase/success/"
    assert captured_call["cancel_url"] == "http://testserver/billing/purchase/cancel/"
    assert captured_call["organization"] is not None


@pytest.mark.django_db
def test_subscription_checkout_view_creates_session_with_server_owned_redirect_urls(
    client: Client,
    user,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    plan = _create_recurring_plan(slug="starter-checkout-view")
    captured_call: dict[str, Any] = {}

    def fake_create_subscription_checkout_session(
        auth_user,
        *,
        plan: Any,
        success_url: str,
        cancel_url: str,
        organization: Any | None = None,
    ) -> str:
        captured_call["user"] = auth_user
        captured_call["plan"] = plan
        captured_call["success_url"] = success_url
        captured_call["cancel_url"] = cancel_url
        captured_call["organization"] = organization
        return "https://checkout.stripe.test/subscription/view"

    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_subscription_checkout_session",
        fake_create_subscription_checkout_session,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:subscription_checkout"),
        data=json.dumps({"plan_slug": plan.slug}),
        content_type="application/json",
    )

    assert response.status_code == 200
    assert response.json() == {
        "checkout_url": "https://checkout.stripe.test/subscription/view"
    }
    assert captured_call["user"] == user
    assert captured_call["plan"] == plan
    assert captured_call["success_url"] == (
        "http://testserver/billing/subscription/success/"
    )
    assert captured_call["cancel_url"] == (
        "http://testserver/billing/subscription/cancel/"
    )
    assert captured_call["organization"] is not None


@pytest.mark.django_db
def test_subscription_checkout_view_blocks_while_current_subscription_exists(
    client: Client,
    user,
    organization,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    plan = _create_recurring_plan(slug="starter-existing-view")
    Subscription.all_objects.create(
        user=user,
        organization=organization,
        plan=plan,
        status=Subscription.Status.ACTIVE,
    )

    def fake_create_subscription_checkout_session(
        auth_user,
        *,
        plan: Any,
        success_url: str,
        cancel_url: str,
        organization: Any | None = None,
    ) -> str:
        del plan, success_url, cancel_url
        assert organization is not None
        assert Subscription.all_objects.filter(
            Subscription.current_status_q(),
            organization=organization,
        ).exists()
        raise BillingValidationError(
            "User already has a current recurring subscription."
        )

    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_subscription_checkout_session",
        fake_create_subscription_checkout_session,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:subscription_checkout"),
        data=json.dumps({"plan_slug": plan.slug}),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "validation_error",
            "message": "User already has a current recurring subscription.",
        }
    }


@pytest.mark.django_db
def test_cancel_subscription_view_returns_204_and_calls_service(
    client: Client,
    user,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    captured_user: Any | None = None
    captured_organization: Any | None = None

    def fake_cancel_current_subscription(
        auth_user,
        *,
        organization: Any | None = None,
    ) -> None:
        nonlocal captured_user
        nonlocal captured_organization
        captured_user = auth_user
        captured_organization = organization

    monkeypatch.setattr(
        "quickscale_modules_billing.views.cancel_current_subscription",
        fake_cancel_current_subscription,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:subscription_cancel_current"),
        data=json.dumps({}),
        content_type="application/json",
    )

    assert response.status_code == 204
    assert response.content == b""
    assert captured_user == user
    assert captured_organization is not None


@pytest.mark.django_db
def test_cancel_subscription_view_preserves_concurrent_provider_replacement(
    client: Client,
    user,
    organization,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    """The default view path fails loud instead of writing A over newer B."""
    from quickscale_modules_billing._subscription_mutations import (
        cancel_current_subscription,
    )

    plan = _create_recurring_plan(price_id="price_view_cancel_identity")
    subscription = Subscription.all_objects.create(
        user=user,
        organization=organization,
        plan=plan,
        stripe_subscription_id="sub_view_cancel_identity_a",
        status=Subscription.Status.ACTIVE,
    )

    class IdentityDriftStripeClient:
        def cancel_subscription(self, *, stripe_subscription_id: str) -> dict[str, str]:
            assert stripe_subscription_id == "sub_view_cancel_identity_a"
            Subscription.all_objects.filter(pk=subscription.pk).update(
                stripe_subscription_id="sub_view_cancel_identity_b"
            )
            return {
                "id": stripe_subscription_id,
                "status": Subscription.Status.ACTIVE,
            }

    stripe_client = IdentityDriftStripeClient()

    def cancel_through_real_service(auth_user, *, organization):
        return cancel_current_subscription(
            auth_user,
            organization=organization,
            stripe_client=stripe_client,
        )

    monkeypatch.setattr(
        billing_views,
        "cancel_current_subscription",
        cancel_through_real_service,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:subscription_cancel_current"),
        data=json.dumps({}),
        content_type="application/json",
    )

    subscription.refresh_from_db()
    body = response.json()
    assert response.status_code == 500
    assert body["error"]["code"] == "billing_error"
    assert "captured subscription changed" in body["error"]["message"]
    assert subscription.stripe_subscription_id == "sub_view_cancel_identity_b"


@pytest.mark.django_db
def test_billing_portal_session_view_returns_server_owned_return_url(
    client: Client,
    user,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    captured_call: dict[str, Any] = {}

    def fake_create_billing_portal_session(
        auth_user,
        return_url: str,
        *,
        organization: Any | None = None,
    ) -> str:
        captured_call["user"] = auth_user
        captured_call["return_url"] = return_url
        captured_call["organization"] = organization
        return "https://billing.example.com/portal-session"

    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_billing_portal_session",
        fake_create_billing_portal_session,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:portal_session"),
        data=json.dumps({}),
        content_type="application/json",
    )

    assert response.status_code == 200
    assert response.json() == {
        "portal_url": "https://billing.example.com/portal-session"
    }
    assert captured_call["user"] == user
    assert captured_call["return_url"] == "http://testserver/billing/portal/return/"
    assert captured_call["organization"] is not None


@pytest.mark.django_db
@override_settings(QS_SITE_BASE_URL="https://canonical.example")
def test_functional_billing_urls_stay_on_request_host_under_configured_origin(
    client: Client,
    user,
    monkeypatch: pytest.MonkeyPatch,
    mock_org_resolution,
) -> None:
    """Checkout and portal return URLs keep the request host with an origin set."""
    purchase_plan = _create_one_time_plan(slug="credits-checkout-origin")
    subscription_plan = _create_recurring_plan(slug="starter-checkout-origin")
    captured: dict[str, Any] = {}

    def fake_create_checkout_session(
        auth_user,
        *,
        plan: Any,
        success_url: str,
        cancel_url: str,
        organization: Any | None = None,
    ) -> str:
        captured["purchase_success_url"] = success_url
        captured["purchase_cancel_url"] = cancel_url
        return "https://checkout.stripe.test/session/origin"

    def fake_create_subscription_checkout_session(
        auth_user,
        *,
        plan: Any,
        success_url: str,
        cancel_url: str,
        organization: Any | None = None,
    ) -> str:
        captured["subscription_success_url"] = success_url
        captured["subscription_cancel_url"] = cancel_url
        return "https://checkout.stripe.test/subscription/origin"

    def fake_create_billing_portal_session(
        auth_user,
        return_url: str,
        *,
        organization: Any | None = None,
    ) -> str:
        captured["portal_return_url"] = return_url
        return "https://billing.example.com/portal-session"

    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_checkout_session",
        fake_create_checkout_session,
    )
    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_subscription_checkout_session",
        fake_create_subscription_checkout_session,
    )
    monkeypatch.setattr(
        "quickscale_modules_billing.views.create_billing_portal_session",
        fake_create_billing_portal_session,
    )
    client.force_login(user)

    purchase_response = client.post(
        reverse("quickscale_billing:purchase_checkout"),
        data=json.dumps({"plan_slug": purchase_plan.slug}),
        content_type="application/json",
    )
    subscription_response = client.post(
        reverse("quickscale_billing:subscription_checkout"),
        data=json.dumps({"plan_slug": subscription_plan.slug}),
        content_type="application/json",
    )
    portal_response = client.post(
        reverse("quickscale_billing:portal_session"),
        data=json.dumps({}),
        content_type="application/json",
    )

    assert purchase_response.status_code == 200
    assert subscription_response.status_code == 200
    assert portal_response.status_code == 200
    assert captured == {
        "purchase_success_url": "http://testserver/billing/purchase/success/",
        "purchase_cancel_url": "http://testserver/billing/purchase/cancel/",
        "subscription_success_url": ("http://testserver/billing/subscription/success/"),
        "subscription_cancel_url": "http://testserver/billing/subscription/cancel/",
        "portal_return_url": "http://testserver/billing/portal/return/",
    }


@pytest.mark.django_db
def test_subscription_detail_view_returns_current_subscription(
    client: Client,
    user,
    organization,
    org_context,
    mock_org_resolution,
) -> None:
    plan = _create_recurring_plan(slug="starter-current-detail")
    period_start = timezone.now()
    period_end = period_start + timedelta(days=30)
    Subscription.all_objects.create(
        user=user,
        organization=organization,
        plan=plan,
        status=Subscription.Status.ACTIVE,
        current_period_start=period_start,
        current_period_end=period_end,
    )
    client.force_login(user)

    response = client.get(reverse("quickscale_billing:subscription_detail"))

    assert response.status_code == 200
    assert response.json() == {
        "plan": {
            "name": plan.name,
            "slug": plan.slug,
            "credits_per_period": plan.credits_per_period,
            "price_cents": plan.price_cents,
            "currency": plan.currency,
            "billing_interval": plan.billing_interval,
        },
        "status": Subscription.Status.ACTIVE,
        "checkout_expires_at": None,
        "current_period_start": period_start.isoformat().replace("+00:00", "Z"),
        "current_period_end": period_end.isoformat().replace("+00:00", "Z"),
    }


@pytest.mark.django_db
def test_subscription_detail_view_returns_404_when_current_subscription_is_missing(
    client: Client,
    user,
    organization,
    org_context,
    mock_org_resolution,
) -> None:
    plan = _create_recurring_plan(slug="starter-missing-detail")
    Subscription.all_objects.create(
        user=user,
        organization=organization,
        plan=plan,
        status=Subscription.Status.CANCELED,
    )
    client.force_login(user)

    response = client.get(reverse("quickscale_billing:subscription_detail"))

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "not_found", "message": "Current subscription not found."}
    }


def test_webhook_view_passes_raw_body_and_signature_header(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_call: dict[str, Any] = {}

    def fake_handle_stripe_event(*, body: bytes, signature: str) -> StripeWebhookResult:
        captured_call["body"] = body
        captured_call["signature"] = signature
        return StripeWebhookResult(
            duplicate=False,
            event_type="invoice.paid",
            status="processed",
        )

    monkeypatch.setattr(
        "quickscale_modules_billing.views.handle_stripe_event",
        fake_handle_stripe_event,
    )
    body = b'{"id":"evt_view"}'

    response = client.post(
        reverse("quickscale_billing:stripe_webhook"),
        data=body,
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE="t=1,v1=view-signature",
    )

    assert response.status_code == 200
    assert response.json() == {"status": "accepted", "duplicate": False}
    assert captured_call == {
        "body": body,
        "signature": "t=1,v1=view-signature",
    }


@pytest.mark.parametrize(
    ("route_name", "expected_text", "expected_purchase_status"),
    [
        ("purchase_success", "Purchase complete", "success"),
        ("purchase_cancel", "Purchase canceled", "cancel"),
    ],
)
def test_purchase_return_views_are_public_and_render(
    client: Client,
    route_name: str,
    expected_text: str,
    expected_purchase_status: str,
) -> None:
    response = client.get(reverse(f"quickscale_billing:{route_name}"))
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert expected_text in content
    assert 'id="billing-purchase-root"' in content
    assert 'id="billing-subscription-root"' not in content
    assert f'data-purchase-status="{expected_purchase_status}"' in content
    assert 'class="qs-card"' in content
    assert "quickscale_billing/css/billing.css" not in content


@pytest.mark.parametrize(
    (
        "route_name",
        "expected_text",
        "expected_subscription_status",
        "expected_primary_action",
    ),
    [
        (
            "subscription_success",
            "Subscription started",
            "success",
            "Go to dashboard",
        ),
        (
            "subscription_cancel",
            "Subscription not started",
            "cancel",
            "View plans",
        ),
    ],
)
def test_subscription_return_views_are_public_and_render(
    client: Client,
    route_name: str,
    expected_text: str,
    expected_subscription_status: str,
    expected_primary_action: str,
) -> None:
    response = client.get(reverse(f"quickscale_billing:{route_name}"))
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert expected_text in content
    assert expected_primary_action in content
    assert "Back to app" in content
    assert 'id="billing-subscription-root"' in content
    assert 'id="billing-purchase-root"' not in content
    assert f'data-subscription-status="{expected_subscription_status}"' in content
    assert 'class="qs-card"' in content
    assert "quickscale_billing/css/billing.css" not in content


def test_billing_portal_return_view_is_public_and_render(client: Client) -> None:
    response = client.get(reverse("quickscale_billing:portal_return"))
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert "Back from billing portal" in content
    assert "Go to dashboard" in content
    assert "Back to app" in content
    assert 'id="billing-portal-root"' in content
    assert 'data-portal-status="return"' in content
    assert 'id="billing-purchase-root"' not in content
    assert 'id="billing-subscription-root"' not in content
    assert 'class="qs-card"' in content
    assert "quickscale_billing/css/billing.css" not in content


@pytest.mark.django_db
def test_billing_portal_return_view_keeps_flat_dashboard_link_for_authenticated_solo_request_org(
    user,
) -> None:
    request = RequestFactory().get("/billing/portal/return/")
    request.user = user

    response = TenantMiddleware(BillingPortalReturnView.as_view())(request)
    response.render()
    content = response.content.decode("utf-8")

    assert response.status_code == 200
    assert 'href="/billing/dashboard/"' in content


def test_webhook_view_maps_signature_errors_to_400(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "quickscale_modules_billing.views.handle_stripe_event",
        lambda **kwargs: (_ for _ in ()).throw(
            BillingWebhookSignatureError("Webhook signature is invalid.")
        ),
    )

    response = client.post(
        reverse("quickscale_billing:stripe_webhook"),
        data=b"{}",
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE="t=1,v1=invalid",
    )

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "webhook_signature_invalid",
            "message": "Webhook signature is invalid.",
        }
    }


def test_webhook_view_maps_disabled_runtime_to_404(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "quickscale_modules_billing.views.handle_stripe_event",
        lambda **kwargs: (_ for _ in ()).throw(
            BillingDisabledError("Billing module is disabled.")
        ),
    )

    response = client.post(
        reverse("quickscale_billing:stripe_webhook"),
        data=b"{}",
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE="t=1,v1=disabled",
    )

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "not_found",
            "message": "Billing module is disabled.",
        }
    }


def test_webhook_view_maps_processing_errors_to_400(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "quickscale_modules_billing.views.handle_stripe_event",
        lambda **kwargs: (_ for _ in ()).throw(
            BillingWebhookError("Stripe invoice payload is missing an id.")
        ),
    )

    response = client.post(
        reverse("quickscale_billing:stripe_webhook"),
        data=b"{}",
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE="t=1,v1=broken",
    )

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "webhook_payload_invalid",
            "message": "Stripe invoice payload is missing an id.",
        }
    }


def test_webhook_view_maps_configuration_errors_to_500(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "quickscale_modules_billing.views.handle_stripe_event",
        lambda **kwargs: (_ for _ in ()).throw(
            BillingConfigurationError(
                "Stripe webhook secret is not configured in the runtime settings."
            )
        ),
    )

    response = client.post(
        reverse("quickscale_billing:stripe_webhook"),
        data=b"{}",
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE="t=1,v1=config",
    )

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "configuration_error",
            "message": (
                "Stripe webhook secret is not configured in the runtime settings."
            ),
        }
    }


_DRF_AUTH_ONLY_SETTINGS = {
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
}


class TestBillingDrfDefaultCallerParity:
    """Caller-parity coverage for billing routes under the generated-project DRF baseline.

    Verify billing views preserve their intended behavior
    when ``REST_FRAMEWORK.DEFAULT_PERMISSION_CLASSES`` is set to
    ``IsAuthenticated`` (matching the generated-project template).

    Note: ``@override_settings`` is applied per-method (not at class level)
    because Django's class-level override_settings only works on
    ``SimpleTestCase`` subclasses.
    """

    @pytest.mark.django_db
    @override_settings(REST_FRAMEWORK=_DRF_AUTH_ONLY_SETTINGS)
    def test_plan_list_view_remains_public_under_drf_default(
        self,
        client: Client,
    ) -> None:
        """PlanListView must remain publicly accessible even under IsAuthenticated default."""
        from quickscale_modules_billing.models import Plan

        Plan.objects.create(
            name="Starter Monthly",
            slug="starter-monthly",
            stripe_price_id="price_starter_monthly",
            credits_per_period=100,
            price_cents=1900,
            currency="usd",
            billing_interval=Plan.BillingInterval.MONTHLY,
            is_active=True,
        )
        Plan.objects.create(
            name="Starter Yearly",
            slug="starter-yearly",
            stripe_price_id="price_starter_yearly",
            price_cents=19000,
            credits_per_period=1200,
            currency="usd",
            billing_interval=Plan.BillingInterval.YEARLY,
            is_active=True,
        )

        response = client.get(reverse("quickscale_billing:subscription_plans"))

        assert response.status_code == 200
        assert len(response.json()) == 2

    @pytest.mark.django_db
    @override_settings(REST_FRAMEWORK=_DRF_AUTH_ONLY_SETTINGS)
    @pytest.mark.parametrize(
        "route_name",
        [
            "pricing_page",
            "purchase_success",
            "purchase_cancel",
            "subscription_success",
            "subscription_cancel",
            "portal_return",
        ],
    )
    def test_public_template_views_remain_public_under_drf_default(
        self,
        client: Client,
        route_name: str,
    ) -> None:
        """Public template views must remain accessible under IsAuthenticated default."""
        response = client.get(reverse(f"quickscale_billing:{route_name}"))

        assert response.status_code == 200

    @override_settings(REST_FRAMEWORK=_DRF_AUTH_ONLY_SETTINGS)
    @pytest.mark.parametrize(
        "route_name",
        [
            "config",
            "credit_balance",
            "credit_transactions",
            "subscription_detail",
        ],
    )
    def test_auth_required_views_still_return_401_for_anonymous(
        self,
        client: Client,
        route_name: str,
    ) -> None:
        """Explicit guards keep answering 401 for anonymous under a DRF default.

        These views declare ``IsAuthenticated`` plus ``HasOrgRole`` on
        themselves; the explicit guard overrides a global default and the
        session authentication challenge renders the shared 401 shape.
        """
        response = client.get(reverse(f"quickscale_billing:{route_name}"))

        assert response.status_code == 401
