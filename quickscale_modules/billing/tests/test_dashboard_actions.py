"""Tests for the billing dashboard's portal and cancellation actions."""

from __future__ import annotations

from datetime import timedelta
import json
import re
from typing import Any
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.shortcuts import resolve_url
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from quickscale_core.runtime import QuickscaleScopedRateThrottle

import quickscale_modules_billing.views as billing_views
from quickscale_modules_billing.exceptions import (
    BillingError,
    BillingValidationError,
)
from quickscale_modules_billing.models import Plan, Subscription
from quickscale_modules_orgs.models import OrgRole, OrganizationMembership

CONFIRMATION_VALUE = "cancel-subscription"
PORTAL_URL = "https://billing.stripe.example/portal-session"


def _create_recurring_plan(*, slug: str = "growth-monthly") -> Plan:
    return Plan.objects.create(
        name="Growth Monthly",
        slug=slug,
        stripe_price_id=f"price_{slug}",
        credits_per_period=200,
        price_cents=2900,
        currency="usd",
        billing_interval=Plan.BillingInterval.MONTHLY,
        is_active=True,
    )


def _create_subscription(
    *,
    user: Any,
    organization: Any,
    status: str = Subscription.Status.ACTIVE,
    slug: str = "growth-monthly",
) -> Subscription:
    plan = _create_recurring_plan(slug=slug)
    current_period_start = timezone.now()
    return Subscription.all_objects.create(
        user=user,
        organization=organization,
        plan=plan,
        stripe_subscription_id=f"sub_{slug}",
        status=status,
        current_period_start=current_period_start,
        current_period_end=current_period_start + timedelta(days=30),
    )


@pytest.fixture
def page_org(monkeypatch: pytest.MonkeyPatch, organization):
    """Resolve the active page organization for HTML view requests."""

    def resolve(request: Any, route_kwargs: Any = None) -> Any:
        del route_kwargs
        request.org = organization
        return organization

    monkeypatch.setattr(
        "quickscale_modules_orgs.permissions.resolve_request_org", resolve
    )
    monkeypatch.setattr(billing_views, "resolve_request_org", resolve)
    return organization


def _messages(response: Any) -> list[str]:
    return [str(message) for message in get_messages(response.wsgi_request)]


def _rendered_form(response: Any, marker: str) -> tuple[str, dict[str, str]]:
    content = response.content.decode("utf-8")
    forms = re.findall(r"<form\b([^>]*)>(.*?)</form>", content, flags=re.DOTALL)
    matches = [
        (attrs, body) for attrs, body in forms if f'data-action="{marker}"' in attrs
    ]
    assert len(matches) == 1
    attrs, body = matches[0]
    assert re.search(r'\bmethod="post"', attrs, flags=re.IGNORECASE)
    action = re.search(r'\baction="([^"]+)"', attrs)
    assert action is not None
    fields: dict[str, str] = {}
    for input_tag in re.findall(r"<input\b[^>]*>", body):
        name = re.search(r'\bname="([^"]+)"', input_tag)
        value = re.search(r'\bvalue="([^"]*)"', input_tag)
        if (
            name is not None
            and value is not None
            and re.search(r'\btype="hidden"', input_tag)
        ):
            fields[name.group(1)] = value.group(1)
    assert "csrfmiddlewaretoken" in fields
    return action.group(1), fields


@pytest.mark.django_db
def test_dashboard_wires_portal_form_and_cancel_confirmation(
    client: Client,
    user,
    page_org,
    org_context,
) -> None:
    _create_subscription(user=user, organization=page_org)
    client.force_login(user)

    dashboard = client.get(reverse("quickscale_billing:dashboard"))
    content = dashboard.content.decode("utf-8")

    assert dashboard.status_code == 200
    assert 'action="/billing/dashboard/portal/"' in content
    assert 'data-action="billing-portal"' in content
    assert 'name="csrfmiddlewaretoken"' in content
    assert "Manage via Stripe portal" in content
    assert 'href="/billing/dashboard/cancel/"' in content
    assert 'data-action="cancel-subscription"' in content
    assert "Cancel subscription" in content

    confirmation = client.get(reverse("quickscale_billing:dashboard_cancel"))
    confirmation_content = confirmation.content.decode("utf-8")

    assert confirmation.status_code == 200
    assert "Growth Monthly" in confirmation_content
    assert 'action="/billing/dashboard/cancel/"' in confirmation_content
    assert 'name="csrfmiddlewaretoken"' in confirmation_content
    assert f'name="confirm" value="{CONFIRMATION_VALUE}"' in confirmation_content
    assert "Confirm cancellation" in confirmation_content
    assert 'href="/billing/dashboard/"' in confirmation_content


@pytest.mark.django_db
def test_dashboard_portal_action_redirects_subscribed_owner(
    client: Client,
    user,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _create_subscription(user=user, organization=page_org)
    captured: dict[str, Any] = {}

    def fake_create_billing_portal_session(
        auth_user: Any,
        return_url: str,
        *,
        organization: Any,
    ) -> str:
        captured["user"] = auth_user
        captured["return_url"] = return_url
        captured["organization"] = organization
        return PORTAL_URL

    monkeypatch.setattr(
        billing_views,
        "create_billing_portal_session",
        fake_create_billing_portal_session,
    )
    client.force_login(user)

    response = client.post(reverse("quickscale_billing:dashboard_portal"))

    assert response.status_code == 303
    assert response["Location"] == reverse(
        "quickscale_billing:dashboard_portal_continue"
    )
    assert captured == {
        "user": user,
        "return_url": "http://testserver/billing/portal/return/",
        "organization": page_org,
    }

    continuation = client.get(response["Location"])
    content = continuation.content.decode("utf-8")

    assert continuation.status_code == 200
    assert 'id="billing-portal-continue-root"' in content
    assert 'data-view="portal-continue"' in content
    assert f'href="{PORTAL_URL}"' in content
    assert "Open Stripe billing portal" in content
    assert 'href="/billing/dashboard/"' in content

    consumed = client.get(response["Location"])

    assert consumed.status_code == 302
    assert consumed["Location"] == reverse("quickscale_billing:dashboard")


@pytest.mark.django_db
def test_dashboard_cancel_action_cancels_after_confirmation(
    client: Client,
    user,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _create_subscription(user=user, organization=page_org)
    captured: list[tuple[Any, Any]] = []

    def fake_cancel_current_subscription(
        auth_user: Any,
        *,
        organization: Any,
    ) -> None:
        captured.append((auth_user, organization))

    monkeypatch.setattr(
        billing_views,
        "cancel_current_subscription",
        fake_cancel_current_subscription,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:dashboard_cancel"),
        {"confirm": CONFIRMATION_VALUE},
    )

    assert response.status_code == 303
    assert response["Location"] == reverse("quickscale_billing:dashboard")
    assert captured == [(user, page_org)]
    assert any("cancel" in message for message in _messages(response))


@pytest.mark.django_db
@pytest.mark.parametrize("payload", [{}, {"confirm": "no"}])
def test_dashboard_cancel_action_requires_explicit_confirmation(
    client: Client,
    user,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
    payload: dict[str, str],
) -> None:
    _create_subscription(user=user, organization=page_org)
    service_called = False

    def fake_cancel_current_subscription(*args: Any, **kwargs: Any) -> None:
        nonlocal service_called
        service_called = True

    monkeypatch.setattr(
        billing_views,
        "cancel_current_subscription",
        fake_cancel_current_subscription,
    )
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:dashboard_cancel"),
        payload,
    )

    assert response.status_code == 400
    assert service_called is False
    assert "Confirm the cancellation to continue." in response.content.decode("utf-8")


@pytest.mark.django_db
def test_dashboard_portal_action_is_post_only(
    client: Client,
    user,
    page_org,
) -> None:
    client.force_login(user)

    response = client.get(reverse("quickscale_billing:dashboard_portal"))

    assert response.status_code == 405


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("url_name", "payload"),
    [
        ("dashboard_portal", {}),
        ("dashboard_cancel", {"confirm": CONFIRMATION_VALUE}),
    ],
)
def test_dashboard_actions_enforce_csrf(
    user,
    page_org,
    monkeypatch: pytest.MonkeyPatch,
    url_name: str,
    payload: dict[str, str],
) -> None:
    calls: list[str] = []

    def fake_portal(*args: Any, **kwargs: Any) -> str:
        calls.append("portal")
        return PORTAL_URL

    def fake_cancel(*args: Any, **kwargs: Any) -> None:
        calls.append("cancel")

    monkeypatch.setattr(billing_views, "create_billing_portal_session", fake_portal)
    monkeypatch.setattr(billing_views, "cancel_current_subscription", fake_cancel)
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(user)

    response = csrf_client.post(reverse(f"quickscale_billing:{url_name}"), payload)

    assert response.status_code == 403
    assert calls == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    "role",
    [OrgRole.ADMIN, OrgRole.MEMBER, OrgRole.VIEWER],
)
def test_dashboard_actions_deny_non_owner_roles(
    client: Client,
    user,
    django_user_model,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
    role: str,
) -> None:
    _create_subscription(user=user, organization=page_org)
    calls: list[str] = []

    def fake_portal(*args: Any, **kwargs: Any) -> str:
        calls.append("portal")
        return PORTAL_URL

    def fake_cancel(*args: Any, **kwargs: Any) -> None:
        calls.append("cancel")

    monkeypatch.setattr(billing_views, "create_billing_portal_session", fake_portal)
    monkeypatch.setattr(billing_views, "cancel_current_subscription", fake_cancel)
    member = django_user_model.objects.create_user(
        username=f"billing-{role}",
        email=f"billing-{role}@example.com",
        password="billingpass123",
    )
    OrganizationMembership.objects.create(
        user=member,
        organization=page_org,
        role=role,
    )
    client.force_login(member)

    assert client.get(reverse("quickscale_billing:dashboard")).status_code == 403
    assert client.get(reverse("quickscale_billing:dashboard_cancel")).status_code == 403
    assert (
        client.post(reverse("quickscale_billing:dashboard_portal")).status_code == 403
    )
    assert (
        client.post(
            reverse("quickscale_billing:dashboard_cancel"),
            {"confirm": CONFIRMATION_VALUE},
        ).status_code
        == 403
    )
    assert calls == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("method", "url_name"),
    [
        ("get", "dashboard"),
        ("get", "dashboard_cancel"),
        ("post", "dashboard_portal"),
        ("post", "dashboard_cancel"),
    ],
)
def test_dashboard_actions_redirect_anonymous_users_to_login(
    client: Client,
    method: str,
    url_name: str,
) -> None:
    url = reverse(f"quickscale_billing:{url_name}")

    response = getattr(client, method)(url)

    assert response.status_code == 302
    assert response["Location"] == f"{resolve_url(settings.LOGIN_URL)}?next={url}"


@pytest.mark.django_db
def test_dashboard_unsubscribed_view_hides_subscription_actions(
    client: Client,
    user,
    page_org,
    org_context,
) -> None:
    client.force_login(user)

    dashboard = client.get(reverse("quickscale_billing:dashboard"))
    content = dashboard.content.decode("utf-8")

    assert dashboard.status_code == 200
    assert "No active subscription" in content
    assert "Manage via Stripe portal" not in content
    assert "Cancel subscription" not in content
    assert 'action="/billing/dashboard/portal/"' not in content
    assert 'href="/billing/dashboard/cancel/"' not in content
    assert content.count('href="/billing/pricing/"') == 2

    confirmation = client.get(reverse("quickscale_billing:dashboard_cancel"))

    assert confirmation.status_code == 302
    assert confirmation["Location"] == reverse("quickscale_billing:dashboard")


@pytest.mark.django_db
def test_dashboard_cancel_action_without_subscription_redirects_without_cancelling(
    client: Client,
    user,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def fake_cancel(*args: Any, **kwargs: Any) -> None:
        calls.append("cancel")

    monkeypatch.setattr(billing_views, "cancel_current_subscription", fake_cancel)
    client.force_login(user)

    response = client.post(reverse("quickscale_billing:dashboard_cancel"), {})

    assert response.status_code == 302
    assert response["Location"] == reverse("quickscale_billing:dashboard")
    assert calls == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    "hosted_url",
    ["javascript:alert(1)", "http://[broken"],
)
def test_dashboard_portal_action_refuses_unusable_hosted_url(
    client: Client,
    user,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
    hosted_url: str,
) -> None:
    _create_subscription(user=user, organization=page_org)
    monkeypatch.setattr(
        billing_views,
        "create_billing_portal_session",
        lambda *args, **kwargs: hosted_url,
    )
    client.force_login(user)

    response = client.post(reverse("quickscale_billing:dashboard_portal"))

    assert response.status_code == 303
    assert response["Location"] == reverse("quickscale_billing:dashboard")
    assert any("usable hosted URL" in message for message in _messages(response))

    continuation = client.get(reverse("quickscale_billing:dashboard_portal_continue"))
    assert continuation.status_code == 302
    assert continuation["Location"] == reverse("quickscale_billing:dashboard")


@pytest.mark.django_db
def test_dashboard_portal_form_submits_rendered_markup_with_csrf(
    user,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _create_subscription(user=user, organization=page_org)
    calls: list[str] = []

    def fake_portal(*args: Any, **kwargs: Any) -> str:
        calls.append("portal")
        return PORTAL_URL

    monkeypatch.setattr(billing_views, "create_billing_portal_session", fake_portal)
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(user)
    dashboard = csrf_client.get(reverse("quickscale_billing:dashboard"))
    action, fields = _rendered_form(dashboard, "billing-portal")

    response = csrf_client.post(action, fields)

    assert response.status_code == 303
    assert response["Location"] == reverse(
        "quickscale_billing:dashboard_portal_continue"
    )
    assert calls == ["portal"]


@pytest.mark.django_db
def test_dashboard_cancel_form_submits_rendered_markup_with_csrf(
    user,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _create_subscription(user=user, organization=page_org)
    calls: list[tuple[Any, Any]] = []

    def fake_cancel(auth_user: Any, *, organization: Any) -> None:
        calls.append((auth_user, organization))

    monkeypatch.setattr(billing_views, "cancel_current_subscription", fake_cancel)
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(user)
    page = csrf_client.get(reverse("quickscale_billing:dashboard_cancel"))
    action, fields = _rendered_form(page, "cancel-subscription")
    assert "confirm" in fields

    response = csrf_client.post(action, fields)

    assert response.status_code == 303
    assert response["Location"] == reverse("quickscale_billing:dashboard")
    assert calls == [(user, page_org)]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("url_name", "payload"),
    [
        ("dashboard_portal", {}),
        ("dashboard_cancel", {"confirm": CONFIRMATION_VALUE}),
    ],
)
def test_dashboard_actions_throttle_before_calling_services(
    client: Client,
    user,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
    url_name: str,
    payload: dict[str, str],
) -> None:
    cache.clear()
    _create_subscription(user=user, organization=page_org)
    calls: list[str] = []

    def fake_portal(*args: Any, **kwargs: Any) -> str:
        calls.append("portal")
        return PORTAL_URL

    def fake_cancel(*args: Any, **kwargs: Any) -> None:
        calls.append("cancel")

    monkeypatch.setattr(billing_views, "create_billing_portal_session", fake_portal)
    monkeypatch.setattr(billing_views, "cancel_current_subscription", fake_cancel)
    rates = {"quickscale_billing_portal": "1/hour"}
    client.force_login(user)
    url = reverse(f"quickscale_billing:{url_name}")

    with (
        override_settings(REST_FRAMEWORK={"DEFAULT_THROTTLE_RATES": rates}),
        patch.object(QuickscaleScopedRateThrottle, "THROTTLE_RATES", rates),
    ):
        first = client.post(url, payload)
        second = client.post(url, payload)

    assert first.status_code == 303
    assert second.status_code == 429
    assert "Too many billing requests" in second.content.decode("utf-8")
    assert calls == ["portal" if url_name == "dashboard_portal" else "cancel"]
    cache.clear()


@pytest.mark.django_db
def test_dashboard_portal_action_shares_budget_with_json_portal_endpoint(
    client: Client,
    user,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache.clear()
    calls: list[str] = []

    def fake_portal(*args: Any, **kwargs: Any) -> str:
        calls.append("portal")
        return PORTAL_URL

    monkeypatch.setattr(billing_views, "create_billing_portal_session", fake_portal)
    rates = {"quickscale_billing_portal": "1/hour"}
    client.force_login(user)

    with (
        override_settings(REST_FRAMEWORK={"DEFAULT_THROTTLE_RATES": rates}),
        patch.object(
            billing_views.CreateBillingPortalSessionView,
            "throttle_classes",
            [QuickscaleScopedRateThrottle],
        ),
        patch.object(QuickscaleScopedRateThrottle, "THROTTLE_RATES", rates),
    ):
        api_response = client.post(
            reverse("quickscale_billing:portal_session"),
            data=json.dumps({}),
            content_type="application/json",
        )
        html_response = client.post(reverse("quickscale_billing:dashboard_portal"))

    assert api_response.status_code == 200
    assert api_response.json() == {"portal_url": PORTAL_URL}
    assert html_response.status_code == 429
    assert calls == ["portal"]
    cache.clear()


@pytest.mark.django_db
def test_dashboard_portal_action_reports_service_error(
    client: Client,
    user,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_error(*args: Any, **kwargs: Any) -> str:
        raise BillingError("Stripe billing portal session creation failed.")

    monkeypatch.setattr(billing_views, "create_billing_portal_session", raise_error)
    client.force_login(user)

    response = client.post(reverse("quickscale_billing:dashboard_portal"))

    assert response.status_code == 303
    assert response["Location"] == reverse("quickscale_billing:dashboard")
    assert "Stripe billing portal session creation failed." in _messages(response)


@pytest.mark.django_db
def test_dashboard_cancel_action_reports_service_error(
    client: Client,
    user,
    page_org,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _create_subscription(user=user, organization=page_org)

    def raise_error(*args: Any, **kwargs: Any) -> None:
        raise BillingValidationError(
            "Organization does not have a current recurring subscription."
        )

    monkeypatch.setattr(billing_views, "cancel_current_subscription", raise_error)
    client.force_login(user)

    response = client.post(
        reverse("quickscale_billing:dashboard_cancel"),
        {"confirm": CONFIRMATION_VALUE},
    )

    assert response.status_code == 303
    assert response["Location"] == reverse("quickscale_billing:dashboard")
    assert "Organization does not have a current recurring subscription." in _messages(
        response
    )
