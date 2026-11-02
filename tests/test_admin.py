"""Tests for billing module admin configuration."""

from __future__ import annotations

from typing import cast
from unittest.mock import patch

import pytest
from django.contrib import admin
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse

from quickscale_core.runtime import ReadOnlyAdminMixin
from quickscale_modules_billing.admin import (
    CreditBalanceAdmin,
    CreditTransactionAdmin,
    PlanAdmin,
    PurchaseCheckoutAdmin,
    SubscriptionAdmin,
    WebhookEventAdmin,
)
from quickscale_modules_billing.models import (
    CreditBalance,
    CreditTransaction,
    Plan,
    PurchaseCheckout,
    Subscription,
    WebhookEvent,
)

from django.contrib.auth import get_user_model
from django.contrib.sessions.middleware import SessionMiddleware

from quickscale_modules_orgs._constants import ACTIVE_ORG_SESSION_KEY
from quickscale_modules_orgs.current_org import org_scope
from quickscale_modules_orgs.models import Organization

User = get_user_model()


def _add_session(request):
    """Add session support to a RequestFactory-generated request."""
    middleware = SessionMiddleware(lambda r: None)
    middleware.process_request(request)
    request.session.save()
    return request


def _plan_admin() -> PlanAdmin:
    return cast(PlanAdmin, admin.site._registry[Plan])


def _credit_balance_admin() -> CreditBalanceAdmin:
    return cast(CreditBalanceAdmin, admin.site._registry[CreditBalance])


def _credit_transaction_admin() -> CreditTransactionAdmin:
    return cast(CreditTransactionAdmin, admin.site._registry[CreditTransaction])


def _webhook_event_admin() -> WebhookEventAdmin:
    return cast(WebhookEventAdmin, admin.site._registry[WebhookEvent])


def _purchase_checkout_admin() -> PurchaseCheckoutAdmin:
    return cast(PurchaseCheckoutAdmin, admin.site._registry[PurchaseCheckout])


def _fieldset_field_names(admin_object, request, obj) -> list[str]:
    """Return every field name a read-only admin exposes in its fieldsets."""
    names: list[str] = []
    for _name, options in admin_object.get_fieldsets(request, obj):
        names.extend(options.get("fields", ()))
    return names


def _change_url(obj) -> str:
    return reverse(
        f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change",
        args=[obj.pk],
    )


@pytest.mark.django_db
class TestAdminRegistration:
    def test_models_are_registered(self) -> None:
        assert admin.site.is_registered(Plan)
        assert admin.site.is_registered(CreditBalance)
        assert admin.site.is_registered(CreditTransaction)
        assert admin.site.is_registered(PurchaseCheckout)
        assert admin.site.is_registered(Subscription)
        assert admin.site.is_registered(WebhookEvent)


@pytest.mark.django_db
class TestReadOnlyAdminModels:
    def test_credit_balance_admin_is_read_only(self, superuser) -> None:
        balance_admin = _credit_balance_admin()
        request = RequestFactory().get("/admin/")
        request.user = superuser

        readonly_fields = balance_admin.get_readonly_fields(request)
        model_field_names = [field.name for field in CreditBalance._meta.fields]

        assert balance_admin.has_add_permission(request) is False
        assert balance_admin.has_delete_permission(request) is False
        assert set(model_field_names).issubset(set(readonly_fields))

    def test_credit_balance_admin_change_view_hides_mutation_actions(
        self,
        superuser,
    ) -> None:
        balance_admin = _credit_balance_admin()
        request = _add_session(RequestFactory().get("/admin/"))
        request.user = superuser

        with patch.object(
            admin.ModelAdmin,
            "change_view",
            autospec=True,
            return_value=HttpResponse("ok"),
        ) as mock_change_view:
            response = balance_admin.change_view(
                request,
                object_id="1",
                extra_context={"existing": True},
            )

        assert response.content == b"ok"
        extra_context = mock_change_view.call_args.kwargs["extra_context"]
        assert extra_context == {
            "existing": True,
            "show_delete": False,
            "show_save": False,
            "show_save_and_add_another": False,
            "show_save_and_continue": False,
        }

    def test_credit_transaction_admin_is_read_only(self, superuser) -> None:
        transaction_admin = _credit_transaction_admin()
        request = RequestFactory().get("/admin/")
        request.user = superuser

        assert transaction_admin.has_add_permission(request) is False

    def test_webhook_event_admin_is_read_only(self, superuser) -> None:
        webhook_admin = _webhook_event_admin()
        request = RequestFactory().get("/admin/")
        request.user = superuser

        readonly_fields = webhook_admin.get_readonly_fields(request)
        model_field_names = [field.name for field in WebhookEvent._meta.fields]

        assert webhook_admin.has_add_permission(request) is False
        assert set(model_field_names).issubset(set(readonly_fields))

    def test_purchase_checkout_admin_is_read_only(self, superuser) -> None:
        checkout_admin = _purchase_checkout_admin()
        request = RequestFactory().get("/admin/")
        request.user = superuser

        readonly_fields = checkout_admin.get_readonly_fields(request)
        model_field_names = [field.name for field in PurchaseCheckout._meta.fields]

        assert checkout_admin.has_add_permission(request) is False
        assert checkout_admin.has_delete_permission(request) is False
        assert set(model_field_names).issubset(set(readonly_fields))


@pytest.mark.django_db
class TestPlanAdmin:
    def test_plan_admin_allows_add(self, superuser) -> None:
        plan_admin = _plan_admin()
        request = RequestFactory().get("/admin/")
        request.user = superuser

        assert plan_admin.has_add_permission(request) is True


@pytest.mark.django_db
class TestBillingAdminTenantScopedQueryset:
    """Verify billing TenantModelAdmin querysets scope to org context."""

    def test_credit_balance_admin_fail_closed_without_org(self):
        """CreditBalanceAdmin.get_queryset returns empty when no org context."""
        from django.contrib.admin.sites import AdminSite

        site = AdminSite()
        admin_instance = CreditBalanceAdmin(CreditBalance, site)
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            "cb-admin", "cb@example.com", "adminpass"
        )
        qs = admin_instance.get_queryset(request)
        assert qs.count() == 0

    def test_credit_transaction_admin_fail_closed_without_org(self):
        """CreditTransactionAdmin.get_queryset returns empty when no org context."""
        from django.contrib.admin.sites import AdminSite

        site = AdminSite()
        admin_instance = CreditTransactionAdmin(CreditTransaction, site)
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            "ct-admin", "ct@example.com", "adminpass"
        )
        qs = admin_instance.get_queryset(request)
        assert qs.count() == 0

    def test_subscription_admin_fail_closed_without_org(self):
        """SubscriptionAdmin.get_queryset returns empty when no org context."""
        from django.contrib.admin.sites import AdminSite

        site = AdminSite()
        admin_instance = SubscriptionAdmin(Subscription, site)
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            "sub-admin", "sub@example.com", "adminpass"
        )
        qs = admin_instance.get_queryset(request)
        assert qs.count() == 0

    def test_subscription_admin_scopes_to_org(self, organization, org_context):
        """SubscriptionAdmin.get_queryset returns only subscriptions from the scoped org."""
        from django.contrib.admin.sites import AdminSite

        org_b = Organization.objects.create(name="Org B", slug="org-b")

        plan = Plan.objects.create(
            name="Test Plan",
            slug="test-plan",
            stripe_price_id="price_test",
            credits_per_period=100,
            price_cents=1000,
        )

        # Create subscriptions in different orgs using all_objects
        Subscription.all_objects.create(
            organization=organization,
            plan=plan,
            status=Subscription.Status.ACTIVE,
        )
        with org_scope(org_b):
            Subscription.all_objects.create(
                organization=org_b,
                plan=plan,
                status=Subscription.Status.ACTIVE,
            )

        site = AdminSite()
        admin_instance = SubscriptionAdmin(Subscription, site)
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            "scope-admin", "scope@example.com", "adminpass"
        )
        request._validated_org_id = organization.pk

        qs = admin_instance.get_queryset(request)
        # With TenantManager, only the scoped org's subscription should appear
        assert qs.count() == 1

    def test_subscription_admin_is_read_only(
        self,
        organization,
        org_context,
        superuser,
    ) -> None:
        """Provider state cannot be made terminal through local admin edits."""
        from django.contrib.admin.sites import AdminSite

        plan = Plan.objects.create(
            name="Admin Lock Plan",
            slug="admin-lock-plan",
            stripe_price_id="price_admin_lock",
            credits_per_period=100,
            price_cents=1000,
        )
        subscription = Subscription.all_objects.create(
            organization=organization,
            plan=plan,
            status=Subscription.Status.ACTIVE,
        )
        request = RequestFactory().get("/admin/")
        request.user = superuser
        admin_instance = SubscriptionAdmin(Subscription, AdminSite())
        readonly_fields = admin_instance.get_readonly_fields(request, subscription)
        model_field_names = [field.name for field in Subscription._meta.fields]

        assert admin_instance.has_add_permission(request) is False
        assert admin_instance.has_delete_permission(request, subscription) is False
        assert set(model_field_names).issubset(set(readonly_fields))
        assert "status" in readonly_fields
        assert "stripe_subscription_id" in readonly_fields

    def test_subscription_admin_forbids_delete_and_org_reassignment(
        self,
        organization,
        org_context,
        superuser,
    ) -> None:
        plan = Plan.objects.create(
            name="Admin Immutable Org Plan",
            slug="admin-immutable-org-plan",
            stripe_price_id="price_admin_immutable_org",
            credits_per_period=100,
            price_cents=1000,
        )
        subscription = Subscription.all_objects.create(
            organization=organization,
            plan=plan,
            status=Subscription.Status.ACTIVE,
        )
        request = RequestFactory().get("/admin/")
        request.user = superuser
        admin_instance = SubscriptionAdmin(Subscription, admin.site)

        assert admin_instance.has_delete_permission(request, subscription) is False
        assert "organization" in admin_instance.get_readonly_fields(
            request,
            subscription,
        )


@pytest.mark.django_db
class TestTenantAdminOrganizationFilter:
    """Every billing tenant admin exposes the organization column and filter."""

    @pytest.mark.parametrize(
        "admin_class",
        [
            CreditBalanceAdmin,
            CreditTransactionAdmin,
            SubscriptionAdmin,
            PurchaseCheckoutAdmin,
        ],
    )
    def test_tenant_admin_exposes_the_organization_column_and_filter(
        self,
        admin_class: type,
    ) -> None:
        assert "organization" in admin_class.list_display
        assert "organization" in admin_class.list_filter


@pytest.mark.django_db
class TestReadOnlyAdminChangeViewConformance:
    """Every ReadOnlyAdminMixin subscriber renders a read-only change view."""

    def test_every_subscriber_change_view_returns_200(
        self,
        admin_client,
        organization,
        superuser,
        user,
    ) -> None:
        plan = Plan.objects.create(
            name="Admin Conformance Plan",
            slug="admin-conformance-plan",
            stripe_price_id="price_admin_conformance",
            credits_per_period=100,
            price_cents=1000,
        )
        with org_scope(organization):
            balance = CreditBalance.all_objects.create(
                organization=organization,
                user=user,
                balance=10,
            )
            transaction = CreditTransaction.all_objects.create(
                organization=organization,
                user=user,
                amount=10,
                transaction_type=CreditTransaction.TransactionType.ADJUSTMENT,
                balance_after=10,
            )
            subscription = Subscription.all_objects.create(
                organization=organization,
                user=user,
                plan=plan,
                status=Subscription.Status.ACTIVE,
            )
            checkout = PurchaseCheckout.all_objects.create(
                organization=organization,
                user=user,
                plan=plan,
                status=PurchaseCheckout.Status.OPEN,
            )
        webhook_event = WebhookEvent.objects.create(
            stripe_event_id="evt-admin-conformance",
            event_type="charge.succeeded",
        )

        session = admin_client.session
        session[ACTIVE_ORG_SESSION_KEY] = str(organization.pk)
        session.save()

        request = RequestFactory().get("/admin/")
        request.user = superuser
        cases = [balance, transaction, subscription, checkout, webhook_event]
        subscribers = {
            admin_object.model
            for admin_object in admin.site._registry.values()
            if isinstance(admin_object, ReadOnlyAdminMixin)
        }
        assert subscribers == {type(obj) for obj in cases}

        for obj in cases:
            admin_object = admin.site._registry[type(obj)]
            readonly = admin_object.get_readonly_fields(request, obj)
            fieldset_fields = _fieldset_field_names(admin_object, request, obj)
            assert set(fieldset_fields) <= set(readonly), type(obj).__name__

            response = admin_client.get(_change_url(obj))
            assert response.status_code == 200, type(obj).__name__
