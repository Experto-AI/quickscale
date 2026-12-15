"""Stripe webhook ingress failure classification and retry behavior."""

from __future__ import annotations

from typing import Any

import pytest
import stripe
from django.conf import settings
from django.test import Client
from django.urls import reverse

from quickscale_modules_billing.exceptions import (
    BillingError,
    BillingWebhookError,
    BillingWebhookSignatureError,
)
from quickscale_modules_billing.models import (
    Plan,
    Subscription,
    WebhookEvent,
)
from quickscale_modules_billing.services import handle_stripe_event

from tests._stripe_payloads import (
    invoice_event,
    subscription_event,
    subscription_object,
)


def _create_plan(*, price_id: str) -> Plan:
    return Plan.objects.create(
        name="Starter",
        slug=f"starter-{price_id}",
        stripe_price_id=price_id,
        credits_per_period=100,
        price_cents=1900,
        currency="usd",
        billing_interval=Plan.BillingInterval.MONTHLY,
    )


def _user_reference(user: Any) -> str:
    return f"{user._meta.label_lower}:{user.pk}"


def _organization_reference(organization: Any) -> str:
    return f"{organization._meta.label_lower}:{organization.pk}"


class _FakeStripeClient:
    """Signed-event fake with a configurable provider subscription read."""

    def __init__(
        self,
        event: dict[str, Any],
        *,
        subscription_payload: dict[str, Any] | None = None,
        subscription_error: Exception | None = None,
        construct_error: Exception | None = None,
    ) -> None:
        self.event = event
        self.subscription_payload = subscription_payload
        self.subscription_error = subscription_error
        self.construct_error = construct_error
        self.retrieved_subscription_ids: list[str] = []

    def construct_event(
        self,
        *,
        body: bytes,
        signature: str,
        webhook_secret: str,
    ) -> dict[str, Any]:
        del body, signature, webhook_secret
        if self.construct_error is not None:
            raise self.construct_error
        return self.event

    def retrieve_subscription(self, *, stripe_subscription_id: str) -> dict[str, Any]:
        self.retrieved_subscription_ids.append(stripe_subscription_id)
        if self.subscription_error is not None:
            raise self.subscription_error
        if self.subscription_payload is None:
            raise AssertionError("Unexpected Stripe subscription retrieval.")
        return self.subscription_payload


class _NoRetrievalStripeClient:
    """Signed-event fake without a provider subscription read capability."""

    def __init__(self, event: dict[str, Any]) -> None:
        self.event = event

    def construct_event(
        self,
        *,
        body: bytes,
        signature: str,
        webhook_secret: str,
    ) -> dict[str, Any]:
        del body, signature, webhook_secret
        return self.event


def _subscription_updated_event(
    *,
    user: Any,
    organization: Any,
    plan: Plan,
    event_id: str,
    subscription_id: str = "sub_failure",
    customer_id: str = "cus_failure",
) -> dict[str, Any]:
    event = subscription_event(
        event_id=event_id,
        event_type="customer.subscription.updated",
        subscription_id=subscription_id,
        customer_id=customer_id,
        price_id=plan.stripe_price_id,
        status="active",
        user_reference=_user_reference(user),
    )
    event["data"]["object"]["metadata"]["quickscale_org_reference"] = (
        _organization_reference(organization)
    )
    return event


def _provider_subscription(
    *,
    user: Any,
    organization: Any,
    plan: Plan,
    subscription_id: str = "sub_failure",
    customer_id: str = "cus_failure",
) -> dict[str, Any]:
    return subscription_object(
        subscription_id=subscription_id,
        customer_id=customer_id,
        price_id=plan.stripe_price_id,
        status="active",
        metadata={
            "quickscale_org_reference": _organization_reference(organization),
            "quickscale_user_reference": _user_reference(user),
            "stripe_price_id": plan.stripe_price_id,
        },
        item_periods=[(1_700_000_000, 1_700_086_400)],
    )


def _set_webhook_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        settings,
        "QS_BILLING_WEBHOOK_SECRET",
        "whsec_webhook_failure_classification",
    )


def _post_webhook(client: Client, *, event_id: str) -> Any:
    return client.post(
        reverse("quickscale_billing:stripe_webhook"),
        data=f'{{"id":"{event_id}"}}'.encode(),
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE="t=1,v1=test-signature",
    )


@pytest.mark.django_db
def test_subscription_provider_failure_keeps_server_classification_and_receipt(
    user,
    organization,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _create_plan(price_id="price_subscription_provider_failure")
    event = _subscription_updated_event(
        user=user,
        organization=organization,
        plan=plan,
        event_id="evt_subscription_provider_failure",
    )
    fake_client = _FakeStripeClient(
        event,
        subscription_error=stripe.StripeError("network down"),
    )
    _set_webhook_secret(monkeypatch)

    with pytest.raises(BillingError) as excinfo:
        handle_stripe_event(
            body=b'{"id":"evt_subscription_provider_failure"}',
            signature="t=1,v1=test-signature",
            stripe_client=fake_client,
        )

    assert not isinstance(excinfo.value, BillingWebhookError)
    assert excinfo.value.status_code == 500
    assert excinfo.value.default_code == "billing_error"
    receipt = WebhookEvent.objects.get(
        stripe_event_id="evt_subscription_provider_failure"
    )
    assert receipt.processed is False
    assert receipt.processing_error == "Stripe webhook handling failed."
    assert fake_client.retrieved_subscription_ids == ["sub_failure"]
    assert Subscription.all_objects.filter(organization=organization).count() == 0


@pytest.mark.django_db
def test_webhook_retry_after_provider_failure_processes_once_and_deduplicates(
    user,
    organization,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _create_plan(price_id="price_subscription_retry")
    event = _subscription_updated_event(
        user=user,
        organization=organization,
        plan=plan,
        event_id="evt_subscription_provider_retry",
    )
    fake_client = _FakeStripeClient(
        event,
        subscription_error=stripe.StripeError("network down"),
    )
    _set_webhook_secret(monkeypatch)
    body = b'{"id":"evt_subscription_provider_retry"}'

    with pytest.raises(BillingError):
        handle_stripe_event(
            body=body,
            signature="t=1,v1=test-signature",
            stripe_client=fake_client,
        )
    receipt = WebhookEvent.objects.get(
        stripe_event_id="evt_subscription_provider_retry"
    )
    assert receipt.processed is False

    fake_client.subscription_error = None
    fake_client.subscription_payload = _provider_subscription(
        user=user,
        organization=organization,
        plan=plan,
    )
    result = handle_stripe_event(
        body=body,
        signature="t=1,v1=test-signature",
        stripe_client=fake_client,
    )

    assert result.duplicate is False
    assert result.status == "processed"
    receipt.refresh_from_db()
    assert receipt.processed is True
    assert receipt.processing_error == ""
    subscription = Subscription.all_objects.get(organization=organization)
    assert subscription.plan == plan
    assert subscription.status == Subscription.Status.ACTIVE
    assert subscription.stripe_subscription_id == "sub_failure"
    assert fake_client.retrieved_subscription_ids == ["sub_failure", "sub_failure"]

    duplicate_result = handle_stripe_event(
        body=body,
        signature="t=1,v1=test-signature",
        stripe_client=fake_client,
    )

    assert duplicate_result.duplicate is True
    assert duplicate_result.status == "duplicate"
    assert fake_client.retrieved_subscription_ids == ["sub_failure", "sub_failure"]
    assert Subscription.all_objects.filter(organization=organization).count() == 1


@pytest.mark.django_db
def test_invoice_provider_failure_keeps_server_classification_and_receipt(
    user,
    organization,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _create_plan(price_id="price_invoice_provider_failure")
    event = invoice_event(
        event_id="evt_invoice_provider_failure",
        event_type="invoice.paid",
        invoice_id="in_provider_failure",
        customer_id="cus_invoice_failure",
        price_id=plan.stripe_price_id,
        subscription_id="sub_invoice_failure",
    )
    fake_client = _FakeStripeClient(
        event,
        subscription_error=stripe.StripeError("network down"),
    )
    _set_webhook_secret(monkeypatch)

    with pytest.raises(BillingError) as excinfo:
        handle_stripe_event(
            body=b'{"id":"evt_invoice_provider_failure"}',
            signature="t=1,v1=test-signature",
            stripe_client=fake_client,
        )

    assert not isinstance(excinfo.value, BillingWebhookError)
    assert excinfo.value.status_code == 500
    assert excinfo.value.default_code == "billing_error"
    receipt = WebhookEvent.objects.get(stripe_event_id="evt_invoice_provider_failure")
    assert receipt.processed is False
    assert receipt.processing_error == "Stripe webhook handling failed."
    assert fake_client.retrieved_subscription_ids == ["sub_invoice_failure"]


@pytest.mark.django_db
def test_webhook_unavailable_provider_retrieval_keeps_server_classification(
    user,
    organization,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _create_plan(price_id="price_retrieval_unavailable")
    event = _subscription_updated_event(
        user=user,
        organization=organization,
        plan=plan,
        event_id="evt_retrieval_unavailable",
    )
    fake_client = _NoRetrievalStripeClient(event)
    _set_webhook_secret(monkeypatch)

    with pytest.raises(BillingError) as excinfo:
        handle_stripe_event(
            body=b'{"id":"evt_retrieval_unavailable"}',
            signature="t=1,v1=test-signature",
            stripe_client=fake_client,
        )

    assert not isinstance(excinfo.value, BillingWebhookError)
    assert excinfo.value.status_code == 500
    assert excinfo.value.default_code == "billing_error"
    receipt = WebhookEvent.objects.get(stripe_event_id="evt_retrieval_unavailable")
    assert receipt.processed is False
    assert (
        receipt.processing_error
        == "Stripe subscription retrieval is unavailable for webhook ordering."
    )


@pytest.mark.django_db
def test_webhook_malformed_required_field_keeps_payload_invalid_classification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    event = invoice_event(
        event_id="evt_malformed_payload",
        event_type="invoice.paid",
        invoice_id="in_malformed",
        customer_id="cus_malformed",
        price_id="price_unused",
    )
    event["data"]["object"].pop("id")
    fake_client = _FakeStripeClient(event)
    _set_webhook_secret(monkeypatch)

    with pytest.raises(BillingWebhookError) as excinfo:
        handle_stripe_event(
            body=b'{"id":"evt_malformed_payload"}',
            signature="t=1,v1=test-signature",
            stripe_client=fake_client,
        )

    assert excinfo.value.status_code == 400
    assert excinfo.value.default_code == "webhook_payload_invalid"
    receipt = WebhookEvent.objects.get(stripe_event_id="evt_malformed_payload")
    assert receipt.processed is False
    assert receipt.processing_error == "Stripe invoice payload is missing an id."
    assert fake_client.retrieved_subscription_ids == []


@pytest.mark.django_db
def test_webhook_view_maps_provider_failure_to_500_server_error(
    client: Client,
    user,
    organization,
    org_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _create_plan(price_id="price_view_provider_failure")
    event = _subscription_updated_event(
        user=user,
        organization=organization,
        plan=plan,
        event_id="evt_view_provider_failure",
    )
    fake_client = _FakeStripeClient(
        event,
        subscription_error=stripe.StripeError("network down"),
    )
    _set_webhook_secret(monkeypatch)
    monkeypatch.setattr(
        "quickscale_modules_billing._stripe_client.get_stripe_client",
        lambda **kwargs: fake_client,
    )

    response = _post_webhook(client, event_id="evt_view_provider_failure")

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "billing_error",
            "message": "Stripe webhook handling failed.",
        }
    }
    receipt = WebhookEvent.objects.get(stripe_event_id="evt_view_provider_failure")
    assert receipt.processed is False
    assert receipt.processing_error == "Stripe webhook handling failed."


@pytest.mark.django_db
def test_webhook_view_maps_malformed_payload_to_400(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    event = invoice_event(
        event_id="evt_view_malformed_payload",
        event_type="invoice.paid",
        invoice_id="in_view_malformed",
        customer_id="cus_view_malformed",
        price_id="price_unused",
    )
    event["data"]["object"].pop("id")
    fake_client = _FakeStripeClient(event)
    _set_webhook_secret(monkeypatch)
    monkeypatch.setattr(
        "quickscale_modules_billing._stripe_client.get_stripe_client",
        lambda **kwargs: fake_client,
    )

    response = _post_webhook(client, event_id="evt_view_malformed_payload")

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "webhook_payload_invalid",
            "message": "Stripe invoice payload is missing an id.",
        }
    }
    receipt = WebhookEvent.objects.get(stripe_event_id="evt_view_malformed_payload")
    assert receipt.processed is False


@pytest.mark.django_db
def test_webhook_view_keeps_signature_error_classification(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = _FakeStripeClient(
        {},
        construct_error=BillingWebhookSignatureError("Webhook signature is invalid."),
    )
    _set_webhook_secret(monkeypatch)
    monkeypatch.setattr(
        "quickscale_modules_billing._stripe_client.get_stripe_client",
        lambda **kwargs: fake_client,
    )

    response = _post_webhook(client, event_id="evt_view_invalid_signature")

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "webhook_signature_invalid",
            "message": "Webhook signature is invalid.",
        }
    }
    assert not WebhookEvent.objects.exists()
