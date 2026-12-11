"""Tests for notifications module admin configuration."""

from __future__ import annotations

from typing import Any, cast

import pytest
from django.contrib import admin
from django.http import HttpRequest
from django.test import Client, RequestFactory
from django.urls import reverse

from quickscale_core.runtime import ReadOnlyAdminMixin
from quickscale_modules_notifications.admin import (
    NotificationDeliveryAdmin,
    NotificationMessageAdmin,
    NotificationSettingsAdmin,
)
from quickscale_modules_notifications.models import (
    NotificationDelivery,
    NotificationMessage,
    NotificationSettings,
)


def _settings_admin() -> NotificationSettingsAdmin:
    return cast(NotificationSettingsAdmin, admin.site._registry[NotificationSettings])


def _message_admin() -> NotificationMessageAdmin:
    return cast(NotificationMessageAdmin, admin.site._registry[NotificationMessage])


def _delivery_admin() -> NotificationDeliveryAdmin:
    return cast(NotificationDeliveryAdmin, admin.site._registry[NotificationDelivery])


def _fieldset_field_names(
    admin_object: Any,
    request: HttpRequest,
    obj: Any,
) -> list[str]:
    """Return every field name a read-only admin exposes in its fieldsets."""
    names: list[str] = []
    for _name, options in admin_object.get_fieldsets(request, obj):
        names.extend(options.get("fields", ()))
    return names


def _change_url(obj: Any) -> str:
    return reverse(
        f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change",
        args=[obj.pk],
    )


@pytest.mark.django_db
class TestAdminRegistration:
    def test_models_are_registered(self) -> None:
        assert admin.site.is_registered(NotificationSettings)
        assert admin.site.is_registered(NotificationMessage)
        assert admin.site.is_registered(NotificationDelivery)


@pytest.mark.django_db
class TestNotificationSettingsAdmin:
    def test_has_add_permission_is_disabled(
        self,
        superuser,
    ) -> None:
        settings_admin = _settings_admin()
        request = RequestFactory().get("/admin/")
        request.user = superuser

        assert settings_admin.has_add_permission(request) is False

    def test_snapshot_fields_are_all_read_only(
        self,
        notification_settings_row,
        superuser,
    ) -> None:
        settings_admin = _settings_admin()
        request = RequestFactory().get("/admin/")
        request.user = superuser

        readonly_fields = settings_admin.get_readonly_fields(
            request,
            notification_settings_row,
        )
        model_field_names = [field.name for field in NotificationSettings._meta.fields]

        assert set(model_field_names).issubset(set(readonly_fields))
        assert "authoritative_source_notice" in readonly_fields
        assert "secret_storage_notice" in readonly_fields
        assert "webhook_notice" in readonly_fields

    def test_change_view_is_read_only_and_explains_authoritative_source(
        self,
        admin_client: Client,
        notification_settings_row,
    ) -> None:
        response = admin_client.get(
            reverse(
                "admin:quickscale_notifications_notificationsettings_change",
                args=[notification_settings_row.pk],
            )
        )

        content = response.content.decode("utf-8")

        assert response.status_code == 200
        assert "quickscale apply" in content
        assert "operator visibility only" in content
        assert 'name="_save"' not in content
        assert 'class="deletelink"' not in content


@pytest.mark.django_db
class TestNotificationMessageAdmin:
    def test_recipient_count_uses_delivery_rows(
        self,
        queued_message,
        superuser,
    ) -> None:
        message_admin = _message_admin()
        request: HttpRequest = RequestFactory().get("/admin/")
        request.user = superuser

        del request
        assert message_admin.recipient_count(queued_message) == 2


@pytest.mark.django_db
class TestReadOnlyAdminConformance:
    """Every ReadOnlyAdminMixin subscriber exposes only read-only fields."""

    def test_every_subscriber_returns_its_fieldset_fields_read_only(
        self,
        superuser,
        notification_settings_row,
        queued_message,
    ) -> None:
        request = RequestFactory().get("/admin/")
        request.user = superuser
        delivery = queued_message.deliveries.first()
        assert delivery is not None
        cases = [
            (_settings_admin(), notification_settings_row),
            (_message_admin(), queued_message),
            (_delivery_admin(), delivery),
        ]
        subscribers = {
            admin_object.model
            for admin_object in admin.site._registry.values()
            if isinstance(admin_object, ReadOnlyAdminMixin)
        }
        assert subscribers == {type(obj) for _, obj in cases}

        for admin_object, obj in cases:
            readonly = admin_object.get_readonly_fields(request, obj)
            fieldset_fields = _fieldset_field_names(admin_object, request, obj)
            assert set(fieldset_fields) <= set(readonly), type(obj).__name__

    def test_every_subscriber_change_view_returns_200(
        self,
        admin_client: Client,
        notification_settings_row,
        queued_message,
    ) -> None:
        delivery = queued_message.deliveries.first()
        assert delivery is not None

        for obj in (notification_settings_row, queued_message, delivery):
            response = admin_client.get(_change_url(obj))
            assert response.status_code == 200, type(obj).__name__

    def test_message_change_view_renders_recipient_count_read_only(
        self,
        admin_client: Client,
        queued_message,
    ) -> None:
        response = admin_client.get(_change_url(queued_message))
        content = response.content.decode("utf-8")

        assert response.status_code == 200
        assert "Recipients" in content
        assert '<div class="readonly">2</div>' in content
        assert 'name="recipient_count"' not in content
