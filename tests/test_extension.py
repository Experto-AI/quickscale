"""Tests for the notifications behavior extension class."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import pytest
from django.test import override_settings

from quickscale_core.manifest import load_module_manifest
from quickscale_core.runtime import get_extension
from quickscale_modules_notifications import _delivery
from quickscale_modules_notifications.extension import NotificationsExtension
from quickscale_modules_notifications.models import NotificationDelivery
from quickscale_modules_notifications.services import (
    dispatch_notification_message,
    send_notification,
)

if TYPE_CHECKING:
    from django.core.mail import EmailMultiAlternatives

    from quickscale_modules_notifications._delivery import DeliveryMailer


class RecordingExtension(NotificationsExtension):
    """A project subclass that replaces the provider-swap backend."""

    received: ClassVar[list[str]] = []

    def get_backend(self) -> DeliveryMailer:
        def record(message: EmailMultiAlternatives) -> str:
            type(self).received.append(message.to[0])
            return f"subclass::{message.to[0]}"

        return record


def test_manifest_declares_the_extension_setting() -> None:
    """The manifest owns the default class the runtime resolves."""
    option = load_module_manifest("notifications").mutable_options["extension"]

    assert option.django_setting == "QS_NOTIFICATIONS_EXTENSION"
    assert (
        option.default
        == "quickscale_modules_notifications.extension.NotificationsExtension"
    )


def test_default_extension_resolves_the_manifest_class() -> None:
    assert type(get_extension("notifications")) is NotificationsExtension


def test_default_backend_is_the_module_sender() -> None:
    assert get_extension("notifications").get_backend() is _delivery._send_email_message


@pytest.mark.django_db
def test_subclass_backend_receives_the_send(
    notification_settings_row,
    django_capture_on_commit_callbacks,
) -> None:
    """A project subclass overriding ``get_backend()`` delivers the message."""
    del notification_settings_row
    RecordingExtension.received.clear()

    with override_settings(QS_NOTIFICATIONS_EXTENSION=f"{__name__}.RecordingExtension"):
        with django_capture_on_commit_callbacks(execute=True):
            message = send_notification(
                template_key="quickscale_notifications.generic",
                recipients=["Alpha@example.com"],
                context={"headline": "Extension", "body": "Body"},
                about_users=[],
            )

    message.refresh_from_db()
    delivery = message.deliveries.get()

    assert RecordingExtension.received == ["alpha@example.com"]
    assert delivery.status == NotificationDelivery.Status.SENT
    assert delivery.provider_message_id == "subclass::alpha@example.com"


@pytest.mark.django_db
def test_explicit_mailer_still_wins_over_the_extension(queued_message) -> None:
    """A caller-supplied mailer bypasses the extension backend unchanged."""
    RecordingExtension.received.clear()

    with override_settings(QS_NOTIFICATIONS_EXTENSION=f"{__name__}.RecordingExtension"):
        dispatch_notification_message(
            queued_message.pk,
            mailer=lambda message: f"explicit::{message.to[0]}",
        )

    queued_message.refresh_from_db()
    deliveries = list(queued_message.deliveries.order_by("recipient_email"))

    assert RecordingExtension.received == []
    assert [delivery.provider_message_id for delivery in deliveries] == [
        "explicit::alpha@example.com",
        "explicit::beta@example.com",
    ]
